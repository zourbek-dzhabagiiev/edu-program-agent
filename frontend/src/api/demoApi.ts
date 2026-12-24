import checks from '../demo/checks.json';
import generation from '../demo/generation.json';
import kit from '../demo/kit.json';
import lectures from '../demo/lectures.json';
import project from '../demo/project.json';
import { EXAMPLES } from '../domain/examples';
import { STEPS } from '../domain/types';
import type { Checks, KitView, ModuleLectures, Project, Skeleton, SourceDecision, StepId } from '../domain/types';
import { checkSkeleton } from '../domain/validators';
import type { Api, ExportFormat } from './api';

export interface DemoApi extends Api {
  reset(): void;
  /** Отличается ли каркас от того, по которому записан комплект. */
  isEdited(skeleton: Skeleton): boolean;
  readonly totals: { minutes: number; rub: number; tokens: number };
}

export const DEMO_PAUSE_MS = 1500;
export const DEMO_REQUEST = EXAMPLES.find((e) => e.id === 'ai-teacher')!.text;

const STORAGE_KEY = 'agent.demo';
const recorded = project as unknown as Project;

const FILES: Partial<Record<ExportFormat, { path: string; filename: string }>> = {
  docx: { path: 'program.docx', filename: 'programma.docx' },
  gift: { path: 'gift.txt', filename: 'gift.txt' },
  'moodle-xml': { path: 'moodle.xml', filename: 'moodle.xml' },
  csv: { path: 'tests.csv', filename: 'tests.csv' },
  json: { path: 'project.json', filename: 'project.json' },
  zip: { path: 'komplekt.zip', filename: 'komplekt.zip' },
};

interface State {
  stage: StepId;
  /** Этап, который наступит после паузы; null, когда пауза не идёт. */
  next: StepId | null;
  startedAt: number;
  skeleton: Skeleton | null;
  decisions: Record<string, SourceDecision>;
}

interface Deps {
  storage: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;
  now: () => number;
  fetch: (url: string) => Promise<Response>;
}

const slidesFile = (moduleId: string) =>
  lectures.some((l) => l.moduleId === moduleId) ? { path: `slides-${moduleId}.pptx`, filename: `slides-${moduleId}.pptx` } : undefined;

const unavailable = () => Promise.reject(new Error('В демо это действие недоступно: модель не вызывается.'));
const order = (id: StepId) => STEPS.findIndex((s) => s.id === id);
const differs = (a: unknown, b: unknown) => JSON.stringify(a) !== JSON.stringify(b);
const content = (sk: Skeleton) => JSON.stringify(sk, (k, v) => (/provenance$/i.test(k) ? undefined : v));

/** То же правило, что в backend/app/provenance.py: всё изменённое или добавленное помечается «Изменено вами». */
function markEdits(edited: Skeleton): Skeleton {
  const sk = structuredClone(edited);
  const old = recorded.skeleton!;
  const topics = new Map(old.modules.flatMap((m) => m.topics.map((t) => [t.id, t] as const)));
  const mine = 'methodist' as const;

  sk.goalProvenance = sk.goal === old.goal ? old.goalProvenance : mine;
  const att = old.attestation;
  sk.attestation.provenance = differs([att.form, att.hours], [sk.attestation.form, sk.attestation.hours]) ? mine : att.provenance;
  for (const o of sk.outcomes) {
    const p = old.outcomes.find((x) => x.id === o.id);
    o.provenance = p && p.text === o.text && p.kind === o.kind ? p.provenance : mine;
  }
  for (const c of sk.competencies ?? []) {
    const p = old.competencies?.find((x) => x.id === c.id);
    const same = p && !differs([p.title, p.outcomeIds, p.laborFunctionNote], [c.title, c.outcomeIds, c.laborFunctionNote]);
    c.provenance = same ? p.provenance : mine;
  }
  for (const m of sk.modules) {
    const pm = old.modules.find((x) => x.id === m.id);
    m.provenance = pm && pm.title === m.title ? pm.provenance : mine;
    for (const t of m.topics) {
      const p = topics.get(t.id);
      t.provenance = p && !differs([p.title, p.outcomeIds], [t.title, t.outcomeIds]) ? p.provenance : mine;
      t.hoursProvenance = p && !differs(p.hours, t.hours) ? p.hoursProvenance : mine;
    }
  }
  return sk;
}

function view(s: State): Project {
  const p = structuredClone(recorded);
  p.stage = s.stage;
  p.running = s.next !== null;
  p.nextStage = s.next;
  p.startedAt = s.startedAt;
  p.runningUntil = p.running ? s.startedAt + DEMO_PAUSE_MS : 0;
  p.skeleton = order(s.stage) >= order('approve') ? (s.skeleton ?? p.skeleton) : null;
  if (order(s.stage) < order('check')) {
    p.report = null;
    p.lectures = {};
    p.usage.rub = 0;
    return p;
  }
  for (const [moduleId, state] of Object.entries(p.lectures ?? {})) {
    const errors = lectures.find((l) => l.moduleId === moduleId)?.errors ?? [];
    if (errors.length) state.error = errors.join('; ');
  }
  for (const source of p.report!.sources) if (s.decisions[source.id]) source.decision = s.decisions[source.id];
  return p;
}

export function createDemoApi(deps: Deps): DemoApi {
  const save = (s: State) => deps.storage.setItem(STORAGE_KEY, JSON.stringify(s));

  const load = (): State | null => {
    const raw = deps.storage.getItem(STORAGE_KEY);
    if (!raw) return null;
    let s: State;
    try {
      s = JSON.parse(raw) as State;
    } catch {
      return null;
    }
    if (!STEPS.some((x) => x.id === s.stage)) return null;
    if (s.next && deps.now() >= s.startedAt + DEMO_PAUSE_MS) {
      s = { ...s, stage: s.next, next: null };
      save(s);
    }
    return s;
  };

  const stateOf = (id: string, stage?: StepId): State => {
    const s = id === recorded.id ? load() : null;
    if (!s) throw new Error('Программа не найдена');
    if (stage && (s.stage !== stage || s.next)) throw new Error('На этом шаге так сделать нельзя.');
    return s;
  };

  const update = async (id: string, stage: StepId, patch: Partial<State>): Promise<Project> => {
    const s = { ...stateOf(id, stage), ...patch };
    save(s);
    return view(s);
  };

  const checksOf = (sk: Skeleton): Checks => checkSkeleton(sk, recorded.params.volume, recorded.constraints);

  const patched = async (id: string, skeleton: Skeleton | null) => {
    const p = await update(id, 'approve', { skeleton });
    return { project: p, checks: checksOf(p.skeleton!) };
  };

  return {
    formats: [...Object.keys(FILES), 'pptx'] as ExportFormat[],
    totals: generation,
    reset: () => deps.storage.removeItem(STORAGE_KEY),
    isEdited: (sk) => content(sk) !== content(recorded.skeleton!),

    authStatus: async () => ({ required: false, ok: true }),
    login: async () => {},

    listProjects: async () => {
      const s = load();
      return s ? [view(s)] : [];
    },
    getProject: async (id) => view(stateOf(id)),
    deleteProject: async (id) => {
      stateOf(id);
      deps.storage.removeItem(STORAGE_KEY);
    },
    createProject: async ({ text, files }) => {
      if (text !== DEMO_REQUEST || files.length) throw new Error('В демо доступен только записанный запрос без файлов.');
      const s: State = { stage: 'request', next: 'clarify', startedAt: deps.now(), skeleton: null, decisions: {} };
      save(s);
      return view(s);
    },
    submitAnswers: (id) => update(id, 'clarify', { stage: 'skeleton', next: 'approve', startedAt: deps.now() }),
    patchSkeleton: (id, skeleton) => patched(id, markEdits(skeleton)),
    resetSkeleton: (id) => patched(id, null),
    getChecks: async (id) => {
      const sk = view(stateOf(id)).skeleton;
      return sk ? checksOf(sk) : (checks as Checks);
    },
    // комплект записан по исходному каркасу, поэтому правки дальше не идут
    approve: (id) => update(id, 'approve', { stage: 'kit', next: 'check', startedAt: deps.now(), skeleton: null }),
    finishCheck: (id) => update(id, 'check', { stage: 'export' }),
    retry: unavailable,
    setSourceDecision: async (id, sourceId, decision) => {
      const s = stateOf(id);
      if (decision) s.decisions[sourceId] = decision;
      else delete s.decisions[sourceId];
      save(s);
      return view(s);
    },

    createLectures: unavailable,
    getLectures: async () => structuredClone(lectures) as unknown as ModuleLectures[],
    getKit: async () => structuredClone(kit) as unknown as KitView,
    getMetrics: unavailable,
    regenerate: unavailable,
    editItem: unavailable,
    revert: unavailable,

    exportFile: async (_id, format, module) => {
      const file = format === 'pptx' ? slidesFile(module ?? '') : FILES[format];
      if (!file) throw new Error('Этого файла в демо нет.');
      const res = await deps.fetch(`${import.meta.env.BASE_URL}demo/${file.path}`);
      if (!res.ok) throw new Error('Не удалось скачать файл.');
      return { filename: file.filename, blob: await res.blob() };
    },
  };
}
