import { checkSkeleton, errorsOf } from '../domain/validators';
import type { Params, Project, ReferenceInfo, Report, StepId, Usage } from '../domain/types';
import type { Api, ExportFormat } from './api';
import { dataAnalysisSkeleton, pickScenario, scenarioById } from './scenarios';

const KEY = 'sunrise.demo.v1';
const SPEED = 1; // 0.2 для быстрых прогонов, 1 для живого вида

const PRICE_IN = 73.03 / 1_000_000;
const PRICE_OUT = 176.39 / 1_000_000;

const delay = (ms: number) => new Promise((r) => setTimeout(r, ms * SPEED));
const uid = () => Math.random().toString(36).slice(2, 8);

function addUsage(u: Usage, tokensIn: number, tokensOut: number): Usage {
  const nIn = u.tokensIn + tokensIn;
  const nOut = u.tokensOut + tokensOut;
  return { tokensIn: nIn, tokensOut: nOut, rub: Math.round((nIn * PRICE_IN + nOut * PRICE_OUT) * 100) / 100 };
}

function buildReport(p: Project): Report {
  const sc = scenarioById(p.scenario);
  const total = p.skeleton?.outcomes.length ?? 0;
  return {
    sources: sc.sources,
    assessmentCoverage: { covered: total, total },
    templateSections: { template: p.template ?? 'dpp_pk', filled: true },
  };
}

function blank(scenarioId: string, text: string, references: ReferenceInfo[]): Project {
  const sc = scenarioById(scenarioId);
  return {
    id: `p-${uid()}`,
    title: sc.title,
    createdAt: Date.now(),
    scenario: sc.id,
    requestText: text,
    references,
    template: null,
    templateReason: '',
    params: { ...sc.params },
    constraints: sc.constraints,
    questions: [],
    answers: {},
    clarifySkipped: false,
    skeleton: null,
    knownIssues: [],
    stage: 'request',
    running: false,
    runningUntil: 0,
    nextStage: null,
    report: null,
    usage: { tokensIn: 0, tokensOut: 0, rub: 0 },
  };
}

function startRunning(p: Project, next: StepId, ms: number): void {
  p.running = true;
  p.runningUntil = Date.now() + ms * SPEED;
  p.nextStage = next;
}

/** Переход шага, у которого вышло время «выполнения». Состояние живёт на диске, поэтому таймеров нет. */
function settle(p: Project): boolean {
  if (!p.running || Date.now() < p.runningUntil || !p.nextStage) return false;
  const sc = scenarioById(p.scenario);
  const from = p.stage;
  p.stage = p.nextStage;
  p.running = false;
  p.nextStage = null;
  if (from === 'request') {
    const asksType = sc.questions.some((q) => q.id === 'q-type');
    p.template = asksType ? null : sc.template;
    p.templateReason = asksType ? 'Шаблон выберет агент после вашего ответа о типе программы' : sc.templateReason;
    p.questions = sc.questions;
    p.usage = addUsage(p.usage, 900, 320);
  } else if (from === 'skeleton') {
    p.skeleton = sc.skeleton(p.params);
    p.usage = addUsage(p.usage, 5200, 2600);
  } else if (from === 'kit') {
    p.report = buildReport(p);
    const v = p.params.volume;
    p.usage = addUsage(p.usage, v * 340, v * 880);
  }
  return true;
}

function load(): Project[] {
  try {
    const raw = localStorage.getItem(KEY);
    if (raw) return JSON.parse(raw) as Project[];
  } catch {
    /* повреждённое хранилище: начинаем с демо-данных */
  }
  return seed();
}

function save(list: Project[]): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(list));
  } catch {
    /* хранилище недоступно: работаем в памяти */
  }
}

let cache: Project[] | null = null;
const all = (): Project[] => {
  if (!cache) cache = load();
  let changed = false;
  for (const p of cache) changed = settle(p) || changed;
  if (changed) save(cache);
  return cache;
};
const commit = () => save(cache ?? []);

function find(id: string): Project {
  const p = all().find((x) => x.id === id);
  if (!p) throw new Error(`Проект ${id} не найден`);
  return p;
}

function seed(): Project[] {
  const now = Date.now();
  const da = blank('data-analysis', scenarioById('data-analysis').example, [{ name: 'Образец_программы.docx', kind: 'docx', chars: 5200, pages: null, warnings: [], standards: [] }]);
  da.id = 'p-demo-data';
  da.createdAt = now - 3_600_000;
  da.template = 'dpp_pk';
  da.templateReason = scenarioById('data-analysis').templateReason;
  da.questions = scenarioById('data-analysis').questions;
  da.params.entryLevel = 'Работают в Excel, программировали мало';
  da.skeleton = dataAnalysisSkeleton(true);
  da.stage = 'approve';
  da.usage = { tokensIn: 7100, tokensOut: 3200, rub: 1.08 };

  const py = blank('python-school', scenarioById('python-school').example, []);
  py.id = 'p-demo-python';
  py.createdAt = now - 86_400_000;
  py.template = 'dop';
  py.templateReason = scenarioById('python-school').templateReason;
  py.skeleton = scenarioById('python-school').skeleton(py.params);
  py.report = buildReport(py);
  py.stage = 'export';
  py.usage = { tokensIn: 12100, tokensOut: 21300, rub: 4.64 };
  return [da, py];
}

const STUB_NOTE =
  'Файл-заглушка. Сборку этого формата выполняет бэкенд, его ещё нет. Демонстрационный интерфейс скачивает только JSON с настоящими данными проекта.';

export const mockApi: Api = {
  demo: true,
  formats: ['docx', 'pptx', 'gift', 'moodle-xml', 'csv', 'json', 'zip'],

  async retry(id) {
    return structuredClone(find(id));
  },

  async createLectures(id) {
    return structuredClone(find(id));
  },

  async getLectures() {
    return [];
  },

  async getKit() {
    return null;
  },

  async regenerate(id) {
    return structuredClone(find(id));
  },

  async revert(id) {
    return structuredClone(find(id));
  },

  async listProjects() {
    await delay(150);
    return [...all()].sort((a, b) => b.createdAt - a.createdAt).map((p) => structuredClone(p));
  },

  async getProject(id) {
    await delay(60);
    return structuredClone(find(id));
  },

  async createProject({ text, files }) {
    await delay(200);
    const sc = pickScenario(text);
    const refs: ReferenceInfo[] = files.map((f) => ({
      name: f.name,
      kind: f.name.split('.').pop() ?? '',
      chars: f.size,
      pages: null,
      warnings: [],
      standards: [],
    }));
    const p = blank(sc.id, text, refs);
    p.requestText = text;
    startRunning(p, 'clarify', 1400);
    all().unshift(p);
    commit();
    return structuredClone(p);
  },

  async submitAnswers(id, { params, answers, skip }) {
    await delay(150);
    const p = find(id);
    const sc = scenarioById(p.scenario);
    p.params = { ...p.params, ...(skip ? sc.defaults : params) };
    p.answers = skip ? {} : answers;
    p.clarifySkipped = skip;
    if (!p.template) {
      const dop = (answers['q-type'] ?? '').toLowerCase().includes('общеразв');
      p.template = dop ? 'dop' : 'dpp_pk';
      p.templateReason = skip
        ? 'Основание: допущение агента, тип программы не указан'
        : `Основание: ответ методиста, ${dop ? 'общеразвивающая программа' : 'повышение квалификации'}`;
    }
    p.stage = 'skeleton';
    startRunning(p, 'approve', 2600);
    commit();
    return structuredClone(p);
  },

  async patchSkeleton(id, skeleton) {
    const p = find(id);
    p.skeleton = skeleton;
    commit();
    return { project: structuredClone(p), checks: checkSkeleton(skeleton, p.params.volume, p.constraints) };
  },

  async getChecks(id) {
    const p = find(id);
    return p.skeleton ? checkSkeleton(p.skeleton, p.params.volume, p.constraints) : null;
  },

  async approve(id, { acceptIssues }) {
    await delay(150);
    const p = find(id);
    if (!p.skeleton) throw new Error('Каркаса ещё нет');
    const errors = errorsOf(checkSkeleton(p.skeleton, p.params.volume, p.constraints));
    if (errors.length > 0 && !acceptIssues) throw new Error('Есть ошибки: подтвердите, что принимаете их');
    p.knownIssues = errors;
    p.stage = 'kit';
    startRunning(p, 'check', 4200);
    commit();
    return structuredClone(p);
  },

  async setSourceDecision(id, sourceId, decision) {
    await delay(80);
    const p = find(id);
    const s = p.report?.sources.find((x) => x.id === sourceId);
    if (!s) throw new Error('Источник не найден');
    if (decision) s.decision = decision;
    else delete s.decision;
    commit();
    return structuredClone(p);
  },

  async finishCheck(id) {
    await delay(100);
    const p = find(id);
    p.stage = 'export';
    commit();
    return structuredClone(p);
  },

  async exportFile(id, format: ExportFormat) {
    await delay(300);
    const p = find(id);
    if (format === 'json') {
      return {
        filename: `programma-${p.id}.json`,
        blob: new Blob([JSON.stringify(p, null, 2)], { type: 'application/json' }),
        stub: false,
      };
    }
    return {
      filename: `programma-${p.id}.${format}.txt`,
      blob: new Blob([`${STUB_NOTE}\nПроект: ${p.title}\n`], { type: 'text/plain;charset=utf-8' }),
      stub: true,
    };
  },

  async resetDemo() {
    cache = seed();
    save(cache);
  },
};

export type { Params };
