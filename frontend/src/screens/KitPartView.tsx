import { useState } from 'react';
import { DIFFICULTY_LABEL, previewPoints, questionErrors, taskErrors } from '../domain/kitEdit';
import type { QuestionDraft, TaskDraft } from '../domain/kitEdit';
import type { Difficulty, KitItemAction, KitItemValue, KitModule, KitQuestion, KitTask, ModuleLectures, Outcome, PartTarget } from '../domain/types';
import { Icon } from '../ui/Icon';
import { Button, Field, Note, TrustBadge } from '../ui/kit';
import { DEMO } from '../api';

type Save = (target: PartTarget, action: KitItemAction, value?: KitItemValue) => Promise<string | null>;

interface ViewProps {
  outcomes: Outcome[];
  canEdit: boolean;
  save: Save;
  lastVersion: (t: PartTarget) => number | null;
  revert: (t: PartTarget, version: number) => Promise<string | null>;
}

const LETTERS = 'АБВГ';

function FormErrors({ errors }: { errors: string[] }) {
  if (errors.length === 0) return null;
  return (
    <Note kind="err" title="Проверьте поля">
      {errors.join('. ')}.
    </Note>
  );
}

function QuestionText({ text }: { text: string }) {
  return <pre className={`kitq__text${text.includes('\n') ? ' kitq__text--code' : ''}`}>{text}</pre>;
}

function QuestionForm({ q, outcomes, onSave, onCancel }: { q: KitQuestion } & { outcomes: Outcome[]; onSave: (v: QuestionDraft) => void; onCancel: () => void }) {
  const [draft, setDraft] = useState<QuestionDraft>({ text: q.text, options: [...q.options], answer: q.answer, outcomeId: q.outcomeId, difficulty: q.difficulty });
  const [errors, setErrors] = useState<string[]>([]);
  const ids = outcomes.map((o) => o.id);
  const submit = () => {
    const e = questionErrors(draft, ids);
    setErrors(e);
    if (e.length === 0) onSave(draft);
  };
  return (
    <div className="rows__form">
      <Field label="Условие" multiline value={draft.text} onChange={(e) => setDraft({ ...draft, text: e.target.value })} />
      <fieldset className="kitq__opts">
        <legend className="field__label">Варианты ответа, верный отметьте слева</legend>
        {draft.options.map((o, i) => (
          <div className="kitq__optrow" key={i}>
            <input type="radio" name={`ans-${q.id}`} checked={draft.answer === i} onChange={() => setDraft({ ...draft, answer: i })} aria-label={`Верный вариант ${LETTERS[i]}`} />
            <input
              className="input"
              value={o}
              aria-label={`Вариант ${LETTERS[i]}`}
              onChange={(e) => setDraft({ ...draft, options: draft.options.map((x, j) => (j === i ? e.target.value : x)) })}
            />
          </div>
        ))}
      </fieldset>
      <div className="kitq__pair">
        <label className="field__label">
          Результат обучения
          <select className="comp__move" value={draft.outcomeId} onChange={(e) => setDraft({ ...draft, outcomeId: e.target.value })}>
            {outcomes.map((o) => (
              <option key={o.id} value={o.id}>
                {o.id}. {o.text}
              </option>
            ))}
          </select>
        </label>
        <label className="field__label">
          Сложность
          <select className="comp__move" value={draft.difficulty} onChange={(e) => setDraft({ ...draft, difficulty: e.target.value as Difficulty })}>
            {(Object.keys(DIFFICULTY_LABEL) as Difficulty[]).map((d) => (
              <option key={d} value={d}>
                {DIFFICULTY_LABEL[d]}
              </option>
            ))}
          </select>
        </label>
      </div>
      <FormErrors errors={errors} />
      <div className="rows__actions">
        <Button variant="primary" onClick={submit}>
          Сохранить
        </Button>
        <Button onClick={onCancel}>Отмена</Button>
      </div>
    </div>
  );
}

function QuestionCard({ q, n, removed, view }: { q: KitQuestion; n: number; removed: boolean; view: ViewProps }) {
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const target: PartTarget = { kind: 'question', id: q.id };
  const version = view.lastVersion(target);
  const undo = async () => {
    setError(null);
    const err = version === null ? null : await view.revert(target, version);
    if (err) setError(err);
  };
  const run = async (action: KitItemAction, value?: KitItemValue) => {
    setError(null);
    const err = await view.save(target, action, value);
    if (err) setError(err);
    else setEditing(false);
  };
  return (
    <li className="kitq">
      <div className="kitq__head">
        <span className="code">{n}</span>
        <span className="t-caption t-secondary">
          {[q.outcomeId, DIFFICULTY_LABEL[q.difficulty]].filter(Boolean).join(' · ')}
        </span>
        <TrustBadge provenance={q.provenance} />
      </div>
      {editing ? (
        <QuestionForm q={q} outcomes={view.outcomes} onSave={(v) => run('edit', { ...v })} onCancel={() => setEditing(false)} />
      ) : (
        <>
          <QuestionText text={q.text} />
          <ul className="kitq__opts">
            {q.options.map((o, i) => (
              <li key={i} className={i === q.answer ? 'kitq__right' : undefined}>
                <span className="kitq__letter">{LETTERS[i]}.</span>
                <span className="kitq__opt">{o}</span>
                {i === q.answer && (
                  <span className="kitq__mark">
                    <Icon name="Done" /> верный
                  </span>
                )}
              </li>
            ))}
          </ul>
          {q.review && !removed && <Note kind="warn" title="Сомнение в ключе">{q.review}</Note>}
          {removed && (
            <p className="t-caption t-secondary">{q.excludedBy === 'methodist' ? 'Вы исключили этот вопрос.' : `Исключён агентом из-за сомнения в ключе${q.review ? `: ${q.review}` : ''}.`}</p>
          )}
          <div className="rows__actions" hidden={DEMO}>
            {removed ? (
              <Button disabled={!view.canEdit} onClick={() => run('restore')}>
                Вернуть в комплект
              </Button>
            ) : (
              <>
                <Button disabled={!view.canEdit} onClick={() => setEditing(true)} aria-label={`Изменить вопрос ${n}`}>
                  Изменить
                </Button>
                <Button disabled={!view.canEdit} onClick={() => run('exclude')} aria-label={`Исключить вопрос ${n}`}>
                  Исключить вопрос
                </Button>
              </>
            )}
            {version !== null && (
              <Button disabled={!view.canEdit} onClick={undo} aria-label={`Вернуть прежнюю версию вопроса ${n}`}>
                Вернуть прежнюю версию
              </Button>
            )}
          </div>
        </>
      )}
      {error && <Note kind="err" title="Не получилось">{error}</Note>}
    </li>
  );
}

export function ModuleTestsView({ kit, view }: { kit: KitModule; view: ViewProps }) {
  const removed = kit.quarantined ?? [];
  return (
    <div className="kitpart">
      <ul className="kitq__items">
        {kit.questions.map((q, i) => (
          <QuestionCard key={q.id} q={q} n={i + 1} removed={false} view={view} />
        ))}
      </ul>
      {removed.length > 0 && (
        <details className="kitq__removed">
          <summary>Исключённые вопросы ({removed.length})</summary>
          <ul className="kitq__items">
            {removed.map((q, i) => (
              <QuestionCard key={q.id} q={q} n={i + 1} removed view={view} />
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

function TaskForm({ t, outcomes, onSave, onCancel }: { t: KitTask; outcomes: Outcome[]; onSave: (v: TaskDraft) => void; onCancel: () => void }) {
  const [draft, setDraft] = useState<TaskDraft>({
    title: t.title,
    description: t.description,
    materials: t.materials ?? '',
    outcomeIds: [...t.outcomeIds],
    criteria: t.criteria.map((c) => ({ text: c.text, weight: c.weight ?? 1 })),
  });
  const [errors, setErrors] = useState<string[]>([]);
  const submit = () => {
    const e = taskErrors(draft, outcomes.map((o) => o.id));
    setErrors(e);
    if (e.length === 0) onSave(draft);
  };
  const setCrit = (i: number, patch: Partial<TaskDraft['criteria'][number]>) =>
    setDraft({ ...draft, criteria: draft.criteria.map((c, j) => (j === i ? { ...c, ...patch } : c)) });
  const points = previewPoints(draft.criteria.map((c) => c.weight));
  return (
    <div className="rows__form">
      <Field label="Название" value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} />
      <Field label="Условие" multiline value={draft.description} onChange={(e) => setDraft({ ...draft, description: e.target.value })} />
      <Field label="Материалы" hint="Данные, файлы или шаблоны, которые нужны для задания. Можно оставить пустым." value={draft.materials} onChange={(e) => setDraft({ ...draft, materials: e.target.value })} />
      <fieldset className="kitq__opts">
        <legend className="field__label">Критерии и вес (от 1 до 5), баллы считаются так, чтобы в сумме было 100</legend>
        {draft.criteria.map((c, i) => (
          <div className="kitq__optrow" key={i}>
            <input className="input" value={c.text} aria-label={`Критерий ${i + 1}`} onChange={(e) => setCrit(i, { text: e.target.value })} />
            <select className="comp__move" aria-label={`Вес критерия ${i + 1}`} value={c.weight} onChange={(e) => setCrit(i, { weight: Number(e.target.value) })}>
              {[1, 2, 3, 4, 5].map((w) => (
                <option key={w} value={w}>
                  {w}
                </option>
              ))}
            </select>
            <span className="t-caption t-secondary kitq__pts">{points[i]} б.</span>
            {draft.criteria.length > 3 && (
              <button type="button" className="textbtn" aria-label={`Убрать критерий ${i + 1}`} onClick={() => setDraft({ ...draft, criteria: draft.criteria.filter((_, j) => j !== i) })}>
                Убрать
              </button>
            )}
          </div>
        ))}
        {draft.criteria.length < 5 && (
          <button type="button" className="textbtn" onClick={() => setDraft({ ...draft, criteria: [...draft.criteria, { text: '', weight: 1 }] })}>
            <Icon name="Plus" /> Добавить критерий
          </button>
        )}
      </fieldset>
      <fieldset className="kitq__opts">
        <legend className="field__label">Какие результаты проверяет</legend>
        {outcomes.map((o) => (
          <label className="kitq__check" key={o.id}>
            <input
              type="checkbox"
              checked={draft.outcomeIds.includes(o.id)}
              onChange={(e) => setDraft({ ...draft, outcomeIds: e.target.checked ? [...draft.outcomeIds, o.id] : draft.outcomeIds.filter((x) => x !== o.id) })}
            />
            <span>
              {o.id}. {o.text}
            </span>
          </label>
        ))}
      </fieldset>
      <FormErrors errors={errors} />
      <div className="rows__actions">
        <Button variant="primary" onClick={submit}>
          Сохранить
        </Button>
        <Button onClick={onCancel}>Отмена</Button>
      </div>
    </div>
  );
}

export function TaskView({ task, view }: { task: KitTask; view: ViewProps }) {
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (value: KitItemValue) => {
    setError(null);
    const err = await view.save({ kind: 'task', id: task.id }, 'edit', value);
    if (err) setError(err);
    else setEditing(false);
  };
  return (
    <div className="kitpart">
      <div className="kitq__head">
        <span className="t-caption t-secondary">Проверяет: {task.outcomeIds.join(', ')}</span>
        <TrustBadge provenance={task.provenance} />
      </div>
      {editing ? (
        <TaskForm t={task} outcomes={view.outcomes} onSave={(v) => run({ ...v })} onCancel={() => setEditing(false)} />
      ) : (
        <>
          <p className="kitq__plain">{task.description}</p>
          {task.materials && <p className="t-caption t-secondary">Материалы: {task.materials}</p>}
          <table className="kitt">
            <thead>
              <tr>
                <th>Критерий</th>
                <th>Вес</th>
                <th>Баллы</th>
              </tr>
            </thead>
            <tbody>
              {task.criteria.map((c, i) => (
                <tr key={i}>
                  <td>{c.text}</td>
                  <td>{c.weight ?? '—'}</td>
                  <td>{c.points}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {task.review && <Note kind="warn" title="Замечание проверки">{task.review}</Note>}
          <div className="rows__actions" hidden={DEMO}>
            <Button disabled={!view.canEdit} onClick={() => setEditing(true)} aria-label={`Изменить задание «${task.title}»`}>
              Изменить
            </Button>
          </div>
        </>
      )}
      {error && <Note kind="err" title="Не получилось">{error}</Note>}
    </div>
  );
}

export function LecturesView({ data }: { data: ModuleLectures | undefined }) {
  if (!data) return <p className="t-caption t-secondary">Загружаем лекции…</p>;
  return (
    <div className="kitpart">
      {data.lectures.map((l) => (
        <section key={l.topicId} className="kitl">
          <h3 className="t-strong">
            {l.title} <span className="t-caption t-secondary">· {l.minutes} мин</span>
          </h3>
          <ul className="kitl__plan">
            {l.plan.map((p, i) => (
              <li key={i}>
                <span className="t-strong">{p.stage}</span> <span className="t-caption t-secondary">({p.minutes} мин)</span>
                {p.content && <span>: {p.content}</span>}
              </li>
            ))}
          </ul>
          {l.slides.length > 0 && (
            <>
              <p className="t-caption t-secondary">Слайды:</p>
              <ol className="kitl__slides">
                {l.slides.map((s, i) => (
                  <li key={i}>{s.title}</li>
                ))}
              </ol>
            </>
          )}
        </section>
      ))}
    </div>
  );
}

