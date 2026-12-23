import { Fragment, useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { api, demo } from '../api';
import type { Checks, Competency, Hours, HoursField, Issue, Module, Outcome, OutcomeKind, ProfStandardView, Project, Skeleton } from '../domain/types';
import { checkSkeleton, errorsOf, rowTotal } from '../domain/validators';
import { createSaveQueue } from '../domain/saveQueue';
import type { SaveQueue, SaveState } from '../domain/saveQueue';
import { addModule, addOutcome, removeModule, removeOutcome, renameModule, topicsWithOutcome } from '../domain/skeletonEdit';
import { STEPS } from '../domain/types';
import { AutoCheckBanner, Badge, Button, CheckList, Dialog, Field, Note, TrustBadge } from '../ui/kit';
import { Icon } from '../ui/Icon';
import type { IconName } from '../ui/Icon';
import { go } from '../hooks/useRoute';
import { NavSlot, RunningPanel } from './Layout';
import { plural } from '../domain/plural';

const KIND_TITLE: Record<OutcomeKind, string> = { knowledge: 'Знания', ability: 'Умения', skill: 'Навыки' };
const HOURS_FIELDS: { key: HoursField; label: string; short: string }[] = [
  // Сокращения как в образце программы повышения квалификации (таблица учебного плана)
  { key: 'lec', label: 'Лекции', short: 'ЛК' },
  { key: 'pr', label: 'Практические занятия', short: 'ПР' },
  { key: 'lab', label: 'Лабораторные занятия', short: 'ЛБ' },
  { key: 'srs', label: 'Самостоятельная работа слушателей', short: 'СРС' },
];

function NumCell({
  value,
  label,
  onChange,
  invalid,
  disabled,
}: {
  value: number;
  label: string;
  onChange: (n: number) => void;
  invalid?: boolean;
  disabled?: boolean;
}) {
  return (
    <input
      className="cell cell--input"
      inputMode="numeric"
      aria-label={label}
      aria-invalid={invalid || undefined}
      disabled={disabled}
      value={value}
      onFocus={(e) => e.target.select()}
      onChange={(e) => {
        const n = parseInt(e.target.value.replace(/\D/g, ''), 10);
        onChange(Number.isNaN(n) ? 0 : Math.min(n, 999));
      }}
    />
  );
}

function OutcomePicker({
  outcomes,
  selected,
  onChange,
  disabled,
  label,
}: {
  outcomes: Outcome[];
  selected: string[];
  onChange: (ids: string[]) => void;
  disabled?: boolean;
  label: string;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const off = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false);
    document.addEventListener('mousedown', off);
    document.addEventListener('keydown', esc);
    return () => {
      document.removeEventListener('mousedown', off);
      document.removeEventListener('keydown', esc);
    };
  }, [open]);
  return (
    <div className="picker" ref={ref}>
      <button
        type="button"
        className={`picker__btn${selected.length === 0 ? ' picker__btn--empty' : ''}`}
        disabled={disabled}
        aria-expanded={open}
        aria-label={`Результаты темы «${label}»`}
        onClick={() => setOpen(!open)}
      >
        {selected.length ? selected.join(', ') : 'не выбраны'}
      </button>
      {open && (
        <div className="picker__pop" role="group" aria-label="Результаты обучения">
          {outcomes.map((o) => (
            <label key={o.id} className="picker__opt">
              <input
                type="checkbox"
                checked={selected.includes(o.id)}
                onChange={(e) => onChange(e.target.checked ? [...selected, o.id] : selected.filter((x) => x !== o.id))}
              />
              <span className="code">{o.id}</span>
              <span>{o.text}</span>
            </label>
          ))}
        </div>
      )}
    </div>
  );
}

/** Подтягивает с сервера только метки происхождения, чтобы не затереть текст, который методист печатает прямо сейчас. */
function withProvenance(local: Skeleton, server: Skeleton): Skeleton {
  const outcomes = new Map(server.outcomes.map((o) => [o.id, o.provenance]));
  const topics = new Map(server.modules.flatMap((m) => m.topics.map((t) => [t.id, t] as const)));
  const modules = new Map(server.modules.map((m) => [m.id, m.provenance]));
  return {
    ...local,
    goalProvenance: server.goalProvenance,
    attestation: { ...local.attestation, provenance: server.attestation.provenance },
    outcomes: local.outcomes.map((o) => ({ ...o, provenance: outcomes.get(o.id) ?? o.provenance })),
    competencies: local.competencies?.map((c) => ({ ...c, provenance: server.competencies?.find((x) => x.id === c.id)?.provenance ?? c.provenance })),
    modules: local.modules.map((m) => ({
      ...m,
      provenance: modules.get(m.id) ?? m.provenance,
      topics: m.topics.map((t) => ({ ...t, provenance: topics.get(t.id)?.provenance ?? t.provenance, hoursProvenance: topics.get(t.id)?.hoursProvenance ?? t.hoursProvenance })),
    })),
  };
}

function FunctionBlock({ c, standards, readOnly, onNote }: { c: Competency; standards: ProfStandardView[]; readOnly: boolean; onNote: (v: string) => void }) {
  const std = standards.find((s) => s.code === c.standard);
  const chosen = std && (c.laborFunctions ?? []).length > 0;
  if (chosen) {
    return (
      <div className="comp__fn">
        <div className="comp__fn-head">
          <span className="t-caption t-muted">
            Профстандарт {std.code} «{std.title}»
          </span>
          <TrustBadge provenance={c.laborFunctionsSource === 'reference' ? 'reference' : 'registry'} />
        </div>
        {(c.laborFunctions ?? []).map((code) => (
          <div key={code} className="comp__fn-row">
            <span className="code">{code}</span>
            <span className="comp__text">{std.functions.find((f) => f.code === code)?.title}</span>
          </div>
        ))}
      </div>
    );
  }
  return (
    <div className="comp__fn">
      <div className="t-caption t-muted">Подходящая трудовая функция не найдена, укажите сами — не подтверждён.</div>
      <Field label="Трудовая функция (если не подобрана агентом)" value={c.laborFunctionNote ?? ''} disabled={readOnly} onChange={(e) => onNote(e.target.value)} />
    </div>
  );
}

const KIND_LABEL: Record<OutcomeKind, string> = { knowledge: 'Знание', ability: 'Умение', skill: 'Навык' };

function AddOutcome({ onAdd }: { onAdd: (kind: OutcomeKind) => void }) {
  const [kind, setKind] = useState<OutcomeKind>('knowledge');
  return (
    <div className="addoutcome">
      <select className="comp__move" aria-label="Вид нового результата" value={kind} onChange={(e) => setKind(e.target.value as OutcomeKind)}>
        {(Object.keys(KIND_LABEL) as OutcomeKind[]).map((k) => (
          <option key={k} value={k}>
            {KIND_LABEL[k]}
          </option>
        ))}
      </select>
      <button type="button" className="textbtn" onClick={() => onAdd(kind)}>
        <Icon name="Plus" />
        Добавить результат
      </button>
    </div>
  );
}

function CompetenciesCard({ skel, readOnly, withFunction, standards, change, onAdd }: { skel: Skeleton; readOnly: boolean; withFunction: boolean; standards: ProfStandardView[]; change: (s: Skeleton) => void; onAdd: (competencyId: string, kind: OutcomeKind) => void }) {
  const comps = skel.competencies ?? [];
  if (comps.length === 0) return null;
  const setComp = (id: string, patch: Partial<Competency>) =>
    change({ ...skel, competencies: comps.map((c) => (c.id === id ? { ...c, ...patch } : c)) });
  const move = (oid: string, to: string) =>
    change({ ...skel, competencies: comps.map((c) => ({ ...c, outcomeIds: c.id === to ? [...c.outcomeIds.filter((x) => x !== oid), oid] : c.outcomeIds.filter((x) => x !== oid) })) });
  return (
    <div className="card">
      <div className="card__head">
        <h2 className="t-title">Карта компетенций</h2>
        <TrustBadge provenance={comps.some((c) => c.provenance === 'methodist') ? 'methodist' : comps[0]?.provenance} />
        <span className="t-caption t-muted">{comps.length} {plural(comps.length, 'компетенция', 'компетенции', 'компетенций')}</span>
      </div>
      {!readOnly && (
        <p className="edit-hint">
          <Icon name="EditOutline" />
          Нажмите на текст, чтобы изменить. Правки сохраняются сразу.
        </p>
      )}
      <div className="comps">
        {comps.map((c) => (
          <div key={c.id} className="comp">
            <div className="comp__head">
              <span className="code">{c.id}</span>
              <textarea rows={1} className="ghost ghost--area" maxLength={300} aria-label={`Название компетенции ${c.id}`} disabled={readOnly} value={c.title} onChange={(e) => setComp(c.id, { title: e.target.value.replace(/\n/g, ' ') })} />
            </div>
            {c.provenance === 'methodist' && (
              <div className="comp__meta">
                <TrustBadge provenance="methodist" />
              </div>
            )}
            {withFunction && <FunctionBlock c={c} standards={standards} readOnly={readOnly} onNote={(v) => setComp(c.id, { laborFunctionNote: v })} />}
            {c.outcomeIds.map((oid) => {
              const o = skel.outcomes.find((x) => x.id === oid);
              return (
                <div key={oid} className="outcome">
                  <span className="code">{oid}</span>
                  <span className="comp__text">{o?.text || <span className="t-muted">формулировка не заполнена</span>}</span>
                  {!readOnly && (
                    <select className="comp__move" aria-label={`Компетенция для ${oid}`} value={c.id} onChange={(e) => move(oid, e.target.value)}>
                      {comps.map((x) => (
                        <option key={x.id} value={x.id}>
                          {x.id}
                        </option>
                      ))}
                    </select>
                  )}
                </div>
              );
            })}
            {!readOnly && <AddOutcome onAdd={(kind) => onAdd(c.id, kind)} />}
          </div>
        ))}
      </div>
    </div>
  );
}

const sum = (m: Module, f: HoursField) => m.topics.reduce((s, t) => s + t.hours[f], 0);

export function SkeletonScreen({ project, readOnly, reload }: { project: Project; readOnly: boolean; reload: () => void }) {
  const [skel, setSkel] = useState<Skeleton | null>(project.skeleton);
  const [checks, setChecks] = useState<Checks | null>(
    project.skeleton ? checkSkeleton(project.skeleton, project.params.volume, project.constraints) : null,
  );
  const [editGoal, setEditGoal] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [saveState, setSaveState] = useState<SaveState>('idle');
  const [saveError, setSaveError] = useState('');
  const [undoCount, setUndoCount] = useState(0);
  const [removing, setRemoving] = useState<{ id: string; topics: string[] } | null>(null);
  const [removingModule, setRemovingModule] = useState<Module | null>(null);
  const [confirmReset, setConfirmReset] = useState(false);
  const [focusId, setFocusId] = useState<string | null>(null);
  const planRef = useRef<HTMLDivElement>(null);
  const history = useRef<Skeleton[]>([]);
  const lastSnap = useRef(0);
  const queueRef = useRef<SaveQueue<Skeleton, { project: Project; checks: Checks }> | null>(null);
  if (!queueRef.current) queueRef.current = createSaveQueue((s: Skeleton) => api.patchSkeleton(project.id, s));
  const queue = queueRef.current;
  queue.onChange = () => {
    setSaveState(queue.state);
    setSaveError(queue.error);
  };
  queue.onResult = (r) => {
    setChecks(r.checks);
    if (r.project.skeleton) setSkel((cur) => (cur ? withProvenance(cur, r.project.skeleton!) : cur));
  };

  useEffect(() => {
    if (project.skeleton && !skel) {
      setSkel(project.skeleton);
      setChecks(checkSkeleton(project.skeleton, project.params.volume, project.constraints));
    }
  }, [project, skel]);

  useEffect(() => () => void queue.flush(), [queue]);

  useEffect(() => {
    if (!focusId) return;
    document.querySelector<HTMLElement>(`[aria-label="Формулировка ${focusId}"]`)?.focus();
    setFocusId(null);
  }, [focusId, skel]);

  if (project.stage === 'skeleton' || !skel || !checks) {
    return <RunningPanel title="Каркас программы" project={project} lines={['Формулируем цель и результаты обучения', 'Раскладываем часы по модулям и темам', 'Код проверяет суммы и покрытие']} />;
  }

  const snapshot = (force: boolean) => {
    const now = Date.now();
    if (!force && now - lastSnap.current < 1000) return;
    lastSnap.current = now;
    history.current = [...history.current.slice(-29), skel];
    setUndoCount(history.current.length);
  };
  const apply = (next: Skeleton) => {
    setSkel(next);
    setChecks(checkSkeleton(next, project.params.volume, project.constraints));
    queue.push(next);
  };
  const change = (next: Skeleton, structural = false) => {
    snapshot(structural);
    apply(next);
  };
  const undo = () => {
    const prev = history.current.pop();
    if (!prev) return;
    lastSnap.current = 0;
    setUndoCount(history.current.length);
    apply(prev);
  };
  const resetToAgent = async () => {
    setConfirmReset(false);
    await queue.flush();
    try {
      const r = await api.resetSkeleton(project.id);
      snapshot(true);
      if (r.project.skeleton) setSkel(r.project.skeleton);
      setChecks(r.checks);
    } catch (e) {
      setSaveError(e instanceof Error ? e.message : 'Не удалось вернуть вариант агента');
      setSaveState('error');
    }
  };
  const addOutcomeTo = (competencyId: string | undefined, kind: OutcomeKind) => {
    const next = addOutcome(skel, kind, competencyId);
    change(next, true);
    setFocusId(next.outcomes[next.outcomes.length - 1].id);
  };
  const askRemoveOutcome = (id: string) => {
    const topics = topicsWithOutcome(skel, id).map((t) => t.title);
    if (topics.length === 0) change(removeOutcome(skel, id), true);
    else setRemoving({ id, topics });
  };

  const setTopic = (mid: string, tid: string, patch: Partial<{ title: string; hours: Hours; outcomeIds: string[] }>) =>
    change({
      ...skel,
      modules: skel.modules.map((m) =>
        m.id !== mid ? m : { ...m, topics: m.topics.map((t) => (t.id !== tid ? t : { ...t, ...patch })) },
      ),
    });
  const setHours = (mid: string, tid: string, f: HoursField, n: number) => {
    const t = skel.modules.find((m) => m.id === mid)!.topics.find((x) => x.id === tid)!;
    setTopic(mid, tid, { hours: { ...t.hours, [f]: n } });
  };
  const addTopic = (mid: string) =>
    change({
      ...skel,
      modules: skel.modules.map((m) => {
        if (m.id !== mid) return m;
        const n = m.topics.length + 1;
        const num = m.title.match(/Модуль\s*(\d+)/)?.[1] ?? '';
        return {
          ...m,
          topics: [
            ...m.topics,
            { id: `t-${Math.random().toString(36).slice(2, 7)}`, title: `${num}.${n} Новая тема`, hours: { lec: 0, pr: 0, lab: 0, srs: 0 }, outcomeIds: [] },
          ],
        };
      }),
    }, true);
  const removeTopic = (mid: string, tid: string) =>
    change({ ...skel, modules: skel.modules.map((m) => (m.id !== mid ? m : { ...m, topics: m.topics.filter((t) => t.id !== tid) })) }, true);

  const errs = errorsOf(checks);
  const hoursIssues = checks.issues.filter((i) => i.code.startsWith('hours.'));
  const coverageIssues = checks.issues.filter((i) => i.code === 'coverage.outcome');
  const looseTopics = checks.issues.filter((i) => i.code === 'coverage.topic');
  const practiceIssue = checks.issues.find((i) => i.code === 'constraint.practice');
  const hasErrors = errs.length > 0;
  const totalErr = checks.issues.some((i) => (i.code === 'hours.total' || i.code === 'constraint.practice') && i.where.field === 'total');
  const modErr = (mid: string) => checks.issues.some((i) => i.where.moduleId === mid && i.where.field === 'total' && !i.where.topicId);
  const rowErr = (tid: string) => checks.issues.some((i) => i.where.topicId === tid && i.code === 'hours.empty-topic');

  // в демо комплект записан по исходному каркасу, о чём надо сказать до утверждения
  const edited = demo?.isEdited(skel) ?? false;
  const needsConfirm = demo ? edited : hasErrors;

  const approve = async (accept: boolean) => {
    setBusy(true);
    await queue.flush();
    if (queue.state === 'error') {
      setBusy(false);
      setConfirm(false);
      return;
    }
    await api.approve(project.id, { acceptIssues: accept });
    setConfirm(false);
    reload();
    go(`/p/${project.id}`);
  };
  const fixHours = () => {
    const el = planRef.current?.querySelector<HTMLElement>('[aria-invalid="true"], [data-err="true"]');
    (el?.closest('.plan__row') as HTMLElement | null)?.scrollIntoView({ block: 'center', behavior: 'smooth' });
    planRef.current?.querySelector<HTMLInputElement>('.plan__row--module [data-err="true"]') ?.focus();
  };

  const contactTotal = (f: HoursField) => skel.modules.reduce((s, m) => s + sum(m, f), 0);
  const statusBadge = readOnly ? (
    <Badge state="done">Утверждён</Badge>
  ) : hasErrors ? (
    <Badge state="error">Ошибка проверки</Badge>
  ) : (
    <Badge state="decision">Нужно ваше решение</Badge>
  );

  const practiceFailed = !!project.constraints.minPracticeHours && !!practiceIssue;
  const checkTotal = project.constraints.minPracticeHours ? 3 : 2;
  const checkFailed = [hoursIssues.length > 0, practiceFailed, coverageIssues.length > 0].filter(Boolean).length;

  const okItems: { icon: IconName; title: string; body: ReactNode }[] = [];
  if (hoursIssues.length === 0)
    okItems.push({ icon: 'Done', title: 'Часы сходятся', body: `Модули и аттестация вместе дают ${checks.totals.sum} ч из запрошенных ${checks.totals.requested}.` });
  if (project.constraints.minPracticeHours !== undefined && !practiceIssue)
    okItems.push({
      icon: 'Done',
      title: 'Условие запроса выполнено',
      body: `Практики и лабораторные дают ${checks.totals.practice} ч, нужно не меньше ${project.constraints.minPracticeHours} ч.`,
    });
  if (coverageIssues.length === 0)
    okItems.push({ icon: 'Done', title: 'Покрытие полное', body: `Каждый из ${checks.coverage.total} ${plural(checks.coverage.total, 'результата', 'результатов', 'результатов')} раскрыт хотя бы в одной теме.` });
  if (looseTopics.length > 0)
    okItems.push({ icon: 'InfoCircleOutline', title: 'Темы без результатов', body: looseTopics.map((i, k) => <p key={k}>{i.message}</p>) });
  okItems.push({ icon: 'InfoCircleOutline', title: 'Что ещё проверим позже', body: 'Оценочные средства и источники проверяются после создания содержания.' });

  const issueNotes: ReactNode = (
    <>
      {hoursIssues.length > 0 && (
        <Note kind="err" title="Часы не сходятся" role="alert">
          {hoursIssues.map((i: Issue, k) => (
            <p key={k}>{i.message}</p>
          ))}
        </Note>
      )}
      {practiceIssue && project.constraints.minPracticeHours !== undefined && (
        <Note kind="err" title="Не выполнено условие запроса" role="alert">
          <p>{practiceIssue.message}</p>
        </Note>
      )}
      {coverageIssues.length > 0 && (
        <Note kind="err" title="Покрытие неполное" role="alert">
          {coverageIssues.map((i, k) => (
            <p key={k}>{i.message}</p>
          ))}
        </Note>
      )}
      <CheckList items={okItems} />
    </>
  );

  const assumptions = project.clarifySkipped && (
    <Note title="Агент принял типовые значения">
      Вы пропустили вопросы. В каркасе: объём {project.params.volume} ч, форма «{project.params.form}», аттестация «{project.params.attestation}», входной уровень «{project.params.entryLevel}». Поправьте запрос, если это не так.
    </Note>
  );

  return (
    <div className="work__grid">
      <section className="col">
        <NavSlot />
        <div className="head">
          <h1 className="t-h2">Каркас программы</h1>
          {statusBadge}
        </div>
        <p className="t-secondary">
          {readOnly
            ? 'Каркас утверждён. Правки закрыты: содержание уже создано по этому каркасу.'
            : 'Проверьте цель, результаты обучения и часы. Правки пересчитываются сразу. Содержание программы создаётся только после утверждения.'}
        </p>
        {!readOnly && (
          <div className={`editbar${saveState === 'error' ? ' editbar--err' : ''}`}>
            <span className={`save-state save-state--${saveState}`} role="status" aria-live="polite">
              {saveState === 'pending' || saveState === 'saving'
                ? 'Сохраняется…'
                : saveState === 'error'
                  ? `Правка не сохранена: ${saveError}`
                  : 'Все правки сохранены'}
            </span>
            <span className="editbar__gap" />
            <div className="editbar__buttons">
              {saveState === 'error' && <Button onClick={() => void queue.retry()}>Сохранить ещё раз</Button>}
              <Button disabled={undoCount === 0} onClick={undo}>
                Отменить правку
              </Button>
              <Button onClick={() => setConfirmReset(true)}>Вернуть вариант агента</Button>
            </div>
          </div>
        )}
        {assumptions}

        <div className="card">
          <div className="card__head">
            <h2 className="t-title">Цель программы</h2>
            <TrustBadge provenance={skel.goalProvenance} />
            {!readOnly && <Button onClick={() => setEditGoal(!editGoal)}>{editGoal ? 'Готово' : 'Изменить'}</Button>}
          </div>
          {editGoal ? (
            <Field label="Цель программы" multiline maxLength={2000} value={skel.goal} onChange={(e) => change({ ...skel, goal: e.target.value })} />
          ) : (
            <p>{skel.goal}</p>
          )}
        </div>

        <div className="card">
          <div className="card__head">
            <h2 className="t-title">Результаты обучения</h2>
            <TrustBadge provenance={skel.outcomes.some((o) => o.provenance === 'methodist') ? 'methodist' : skel.outcomes[0]?.provenance} />
            <span className="t-caption t-muted">{skel.outcomes.length} {plural(skel.outcomes.length, 'результат', 'результата', 'результатов')}</span>
          </div>
          {!readOnly && (
            <p className="edit-hint">
              <Icon name="EditOutline" />
              Нажмите на текст, чтобы изменить. Правки сохраняются сразу.
            </p>
          )}
          <div className="outcomes">
            {(['knowledge', 'ability', 'skill'] as OutcomeKind[]).map((k) => (
              <div key={k} className="outcomes__col">
                <p className="t-caption t-muted outcomes__title">{KIND_TITLE[k]}</p>
                {skel.outcomes
                  .filter((o) => o.kind === k)
                  .map((o) => (
                    <div key={o.id} className="outcome">
                      <span className="code">{o.id}</span>
                      <textarea
                        className="ghost ghost--area"
                        rows={2}
                        aria-label={`Формулировка ${o.id}`}
                        placeholder="Сформулируйте результат"
                        maxLength={600}
                        disabled={readOnly}
                        value={o.text}
                        onChange={(e) => change({ ...skel, outcomes: skel.outcomes.map((x) => (x.id === o.id ? { ...x, text: e.target.value } : x)) })}
                      />
                      {!readOnly && (
                        <button type="button" className="iconbtn iconbtn--danger" aria-label={`Удалить результат ${o.id}`} onClick={() => askRemoveOutcome(o.id)}>
                          <Icon name="TrashOutline" />
                        </button>
                      )}
                    </div>
                  ))}
                {!readOnly && !(skel.competencies ?? []).length && (
                  <button type="button" className="textbtn" onClick={() => addOutcomeTo(undefined, k)}>
                    <Icon name="Plus" />
                    Добавить
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>

        <CompetenciesCard skel={skel} readOnly={readOnly} withFunction={project.template === 'dpp_pk'} standards={project.profstandards ?? []} change={change} onAdd={addOutcomeTo} />

        <div className={`card${hasErrors && !readOnly ? ' card--error' : ''}`} ref={planRef}>
          <div className="card__head">
            <h2 className="t-title">Учебно-тематический план</h2>
            <TrustBadge provenance="code" />
          </div>

          <p className="plan-hint t-caption t-muted">Таблица шире экрана, листайте вбок →</p>
          <div className="plan-scroll">
          <div className="plan" role="table" aria-label="Учебно-тематический план">
            <div className="plan__row plan__head" role="row">
              <span className="t-caption t-muted">Тема</span>
              {HOURS_FIELDS.map((f) => (
                <span key={f.key} className="plan__h" title={f.label}>
                  {f.short}
                </span>
              ))}
              <span className="plan__h plan__h--strong">Всего</span>
              <span className="plan__h" title="Сколько часов должно быть по плану">План</span>
              <span className="t-caption t-muted">Результаты</span>
              <span />
            </div>

            {skel.modules.map((m) => (
              <Fragment key={m.id}>
                <div className="plan__row plan__row--module" role="row">
                  {readOnly ? (
                    <span className="plan__title t-strong">{m.title}</span>
                  ) : (
                    <textarea
                      rows={1}
                      className="ghost ghost--area plan__title t-strong"
                      aria-label="Название модуля"
                      maxLength={300}
                      value={m.title}
                      onChange={(e) => change(renameModule(skel, m.id, e.target.value))}
                    />
                  )}
                  {HOURS_FIELDS.map((f) => (
                    <span key={f.key} className="cell cell--sum" data-label={f.short}>
                      {sum(m, f.key)}
                    </span>
                  ))}
                  <span className={`cell cell--sum cell--total${modErr(m.id) ? ' cell--err' : ''}`} data-label="Всего" data-err={modErr(m.id)}>
                    {checks.totals.modules[m.id]}
                  </span>
                  <span className="cellwrap" data-label="План">
                    <NumCell
                      label={`План модуля «${m.title}», часов`}
                      value={m.plannedHours}
                      disabled={readOnly}
                      invalid={modErr(m.id)}
                      onChange={(n) => change({ ...skel, modules: skel.modules.map((x) => (x.id === m.id ? { ...x, plannedHours: n } : x)) })}
                    />
                  </span>
                  <span />
                  {readOnly ? (
                    <span />
                  ) : (
                    <button type="button" className="iconbtn iconbtn--danger" aria-label={`Удалить модуль «${m.title}»`} onClick={() => setRemovingModule(m)}>
                      <Icon name="TrashOutline" />
                    </button>
                  )}
                </div>
                {m.topics.map((t) => (
                  <div key={t.id} className="plan__row" role="row">
                    <textarea
                      rows={1}
                      className="ghost ghost--area plan__title"
                      aria-label="Название темы"
                      maxLength={300}
                      disabled={readOnly}
                      value={t.title}
                      onChange={(e) => setTopic(m.id, t.id, { title: e.target.value })}
                    />
                    {HOURS_FIELDS.map((f) => (
                      <span key={f.key} className="cellwrap" data-label={f.short}>
                        <NumCell
                          label={`${f.label}, тема «${t.title}»`}
                          value={t.hours[f.key]}
                          disabled={readOnly}
                          invalid={rowErr(t.id)}
                          onChange={(n) => setHours(m.id, t.id, f.key, n)}
                        />
                      </span>
                    ))}
                    <span className="cell cell--sum" data-label="Всего">
                      {rowTotal(t.hours)}
                    </span>
                    <span className="plan__gap" />
                    <OutcomePicker
                      outcomes={skel.outcomes}
                      selected={t.outcomeIds}
                      disabled={readOnly}
                      label={t.title}
                      onChange={(ids) => setTopic(m.id, t.id, { outcomeIds: ids })}
                    />
                    {readOnly ? (
                      <span />
                    ) : (
                      <button type="button" className="iconbtn iconbtn--danger" aria-label={`Удалить тему «${t.title}»`} onClick={() => removeTopic(m.id, t.id)}>
                        <Icon name="TrashOutline" />
                      </button>
                    )}
                  </div>
                ))}
                {!readOnly && (
                  <div className="plan__add">
                    <button type="button" className="textbtn" onClick={() => addTopic(m.id)}>
                      <Icon name="Plus" />
                      Добавить тему
                    </button>
                  </div>
                )}
              </Fragment>
            ))}
            {!readOnly && (
              <div className="plan__add plan__add--module">
                <button type="button" className="addmodule" onClick={() => change(addModule(skel), true)}>
                  <Icon name="Plus" />
                  Добавить модуль
                </button>
              </div>
            )}

            <div className="plan__row" role="row">
              <span className="plan__title">Итоговая аттестация: {skel.attestation.form}</span>
              <span className="plan__gap" />
              <span className="plan__gap" />
              <span className="plan__gap" />
              <span className="plan__gap" />
              <span className="cellwrap" data-label="Всего">
                <NumCell
                  label="Часы итоговой аттестации"
                  value={skel.attestation.hours}
                  disabled={readOnly}
                  onChange={(n) => change({ ...skel, attestation: { ...skel.attestation, hours: n } })}
                />
              </span>
              <span className="plan__gap" />
              <span />
              <span />
            </div>

            <div className="plan__row plan__row--module plan__row--sum" role="row">
              <span className="plan__title t-strong">Итого</span>
              {HOURS_FIELDS.map((f) => (
                <span key={f.key} className="cell cell--sum" data-label={f.short}>
                  {contactTotal(f.key)}
                </span>
              ))}
              <span className={`cell cell--sum cell--total${totalErr ? ' cell--err' : ''}`} data-label="Всего" data-err={totalErr}>
                {checks.totals.sum}
              </span>
              <span className="cell cell--plan" data-label="План" title="Объём из запроса">
                {checks.totals.requested}
              </span>
              <span />
              <span />
            </div>
          </div>
          </div>
          <p className="plan-legend t-caption t-muted">
            {HOURS_FIELDS.map((f) => `${f.short} — ${f.label.toLowerCase()}`).join(', ')}.
          </p>
        </div>
      </section>

      <aside className="aside">
        {!readOnly && (
          <div className="card approve">
            <h2 className="t-title">Утверждение</h2>
            <p className="t-secondary">
              {demo
                ? 'Дальше в демо показан комплект, записанный по каркасу агента. Ваши правки на него и на файлы не влияют.'
                : hasErrors
                  ? 'Каркас можно утвердить с ошибкой: она попадёт в отчёт самопроверки.'
                  : 'Утверждение запускает создание содержания. После него каркас закрыт для правок.'}
            </p>
            <Button variant="primary" block className="btn--l" disabled={busy} onClick={() => (needsConfirm ? setConfirm(true) : approve(false))}>
              {hasErrors && !demo ? 'Утвердить с ошибкой' : 'Утвердить каркас'}
            </Button>
            {hasErrors && (
              <Button block className="btn--l" onClick={fixHours}>
                Исправить часы
              </Button>
            )}
          </div>
        )}
        <h2 className="t-title aside__title">Автопроверка</h2>
        <AutoCheckBanner total={checkTotal} failed={checkFailed} targetId="skeleton-checks" />
        <div id="skeleton-checks" className="aside__items">
          {issueNotes}
        </div>
        {readOnly && project.knownIssues.length > 0 && (
          <Note kind="err" title="Утверждено с ошибками">
            {project.knownIssues.map((i, k) => (
              <p key={k}>{i.message}</p>
            ))}
          </Note>
        )}
        {readOnly && <p className="t-caption t-muted">Шаг «{STEPS.find((s) => s.id === 'approve')!.title}» пройден.</p>}
      </aside>

      <Dialog
        open={removing !== null}
        title="Удалить результат?"
        onClose={() => setRemoving(null)}
        actions={
          <>
            <Button
              variant="primary"
              onClick={() => {
                if (removing) change(removeOutcome(skel, removing.id), true);
                setRemoving(null);
              }}
            >
              Удалить
            </Button>
            <Button onClick={() => setRemoving(null)}>Оставить</Button>
          </>
        }
      >
        <p>
          Результат {removing?.id} раскрыт в темах: {removing?.topics.join('; ')}. Удалить его и убрать из этих тем?
        </p>
      </Dialog>

      <Dialog
        open={removingModule !== null}
        title="Удалить модуль?"
        onClose={() => setRemovingModule(null)}
        actions={
          <>
            <Button
              variant="primary"
              onClick={() => {
                if (removingModule) change(removeModule(skel, removingModule.id), true);
                setRemovingModule(null);
              }}
            >
              Удалить модуль
            </Button>
            <Button onClick={() => setRemovingModule(null)}>Оставить</Button>
          </>
        }
      >
        <p>
          Модуль «{removingModule?.title}» и его темы ({removingModule?.topics.length}) будут удалены. Часы пересчитаются, проверьте сумму.
        </p>
      </Dialog>

      <Dialog
        open={confirmReset}
        title="Вернуть вариант агента?"
        onClose={() => setConfirmReset(false)}
        actions={
          <>
            <Button variant="primary" onClick={() => void resetToAgent()}>
              Вернуть вариант агента
            </Button>
            <Button onClick={() => setConfirmReset(false)}>Оставить мои правки</Button>
          </>
        }
      >
        <p>Все ваши правки каркаса пропадут.</p>
      </Dialog>

      <Dialog
        open={confirm}
        title={demo ? 'Дальше показан записанный результат' : 'Утвердить каркас с ошибками?'}
        onClose={() => setConfirm(false)}
        actions={
          <>
            <Button variant="primary" disabled={busy} onClick={() => approve(true)}>
              {demo ? 'Отменить правки и продолжить' : 'Утвердить с ошибками'}
            </Button>
            <Button onClick={() => setConfirm(false)}>Вернуться к правке</Button>
          </>
        }
      >
        {demo ? (
          <p>Комплект, отчёт и файлы записаны по каркасу агента, поэтому ваши правки будут отменены. С моделью агент собрал бы комплект по вашему каркасу.</p>
        ) : (
          <>
            <p>Эти ошибки попадут в отчёт самопроверки и в выгрузку:</p>
            <ul>
              {errs.map((e, k) => (
                <li key={k}>{e.message}</li>
              ))}
            </ul>
          </>
        )}
      </Dialog>
    </div>
  );
}
