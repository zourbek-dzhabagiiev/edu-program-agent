import { useMemo, useState } from 'react';
import { api, DEMO } from '../api';
import type { Params, Project, Question } from '../domain/types';
import { TEMPLATE_FULL_NAMES, TEMPLATE_NAMES } from '../domain/types';
import { Badge, Button, Field, Note } from '../ui/kit';
import { Icon } from '../ui/Icon';
import { go } from '../hooks/useRoute';
import { NavSlot, RunningPanel } from './Layout';
import { plural } from '../domain/plural';

/** Вопрос, ответ на который заполняет поле параметров запроса. */
const QUESTION_TO_PARAM: Record<string, keyof Params> = {
  'q-volume': 'volume',
  'q-form': 'form',
  'q-att': 'attestation',
  'q-level': 'entryLevel',
};

const FIELDS: { key: keyof Params; label: string; hint: string }[] = [
  { key: 'volume', label: 'Объём, часов', hint: 'Целое число часов, не больше 2000' },
  { key: 'form', label: 'Форма обучения', hint: 'Очно, заочно или смешанная' },
  { key: 'attestation', label: 'Аттестация', hint: 'Как проверяем итог' },
  { key: 'audience', label: 'Аудитория', hint: 'Кто будет учиться' },
  { key: 'entryLevel', label: 'Входной уровень', hint: 'Что слушатели уже умеют' },
];

const volumeError = (v: string) => {
  const n = Number(v);
  return !Number.isInteger(n) || n < 1 || n > 2000 ? 'Нужно целое число часов, не больше 2000.' : null;
};

export function ClarifyScreen({ project, readOnly, reload }: { project: Project; readOnly: boolean; reload: () => void }) {
  const questions = project.questions;
  const known = useMemo(
    () => FIELDS.filter((f) => (f.key === 'volume' ? project.params.volume > 0 : !!project.params[f.key])),
    [project],
  );
  const [params, setParams] = useState<Record<string, string>>(() =>
    Object.fromEntries(known.map((f) => [f.key, String(project.params[f.key])])),
  );
  const [answers, setAnswers] = useState<Record<string, string>>(project.answers);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  if (project.stage === 'request' && project.running) {
    return <RunningPanel title="Запрос" project={project} lines={['Разбираем текст запроса', 'Выбираем шаблон программы', 'Ищем, чего не хватает']} />;
  }

  const editRequest = () => {
    sessionStorage.setItem('agent.prefill', project.requestText);
    go('/');
  };

  const validate = (): boolean => {
    const next: Record<string, string> = {};
    for (const f of known) {
      if (f.key === 'volume') {
        const e = volumeError(params.volume ?? '');
        if (e) next.volume = e;
      } else if (!(params[f.key] ?? '').trim()) next[f.key] = 'Заполните поле.';
    }
    for (const q of questions) {
      const v = (answers[q.id] ?? '').trim();
      if (q.required && !v) next[q.id] = 'Ответьте на вопрос или пропустите вопросы.';
      if (q.id === 'q-volume' && v && volumeError(v)) next[q.id] = 'Нужно целое число часов, не больше 2000.';
    }
    setErrors(next);
    if (Object.keys(next).length > 0) setTimeout(() => document.querySelector<HTMLElement>('input[aria-invalid="true"]')?.focus(), 0);
    return Object.keys(next).length === 0;
  };

  const submit = async (skip: boolean) => {
    if (!skip && !validate()) return;
    setBusy(true);
    const out: Partial<Params> = {};
    for (const f of known) {
      const v = params[f.key] ?? '';
      if (f.key === 'volume') out.volume = Number(v);
      else out[f.key] = v.trim() as never;
    }
    if (!skip) {
      for (const q of questions) {
        const key = QUESTION_TO_PARAM[q.id];
        const v = (answers[q.id] ?? '').trim();
        if (!key || !v) continue;
        if (key === 'volume') out.volume = Number(v);
        else out[key] = v as never;
      }
    }
    await api.submitAnswers(project.id, { params: skip ? {} : out, answers, skip });
    reload();
    go(`/p/${project.id}`);
  };

  const qField = (q: Question) => (
    <Field
      key={q.id}
      label={q.label}
      hint={errors[q.id] ?? q.hint}
      required={q.required}
      error={!!errors[q.id]}
      disabled={readOnly}
      placeholder={q.placeholder}
      value={answers[q.id] ?? ''}
      onChange={(e) => {
        setAnswers({ ...answers, [q.id]: e.target.value });
        setErrors({ ...errors, [q.id]: '' });
      }}
    />
  );

  const fromFile = (key: string, hint: string) =>
    project.paramSources?.[key] ? `Из файла ${project.paramSources[key]}. Проверьте. ${hint}` : hint;

  const c = project.constraints;
  const schedule = [
    c.durationWeeks ? `срок ${c.durationWeeks} нед.` : '',
    c.sessionsPerWeek ? `занятий в неделю: ${c.sessionsPerWeek}` : '',
    c.sessionHours ? `по ${c.sessionHours} ч` : '',
  ].filter(Boolean).join(', ');

  const left = known.filter((f) => f.key !== 'audience' && f.key !== 'entryLevel');
  const right = known.filter((f) => f.key === 'audience' || f.key === 'entryLevel');

  return (
    <div className="work__grid">
    <section className="col col--clarify">
      <NavSlot />
      <div className="head">
        <h1 className="t-h2">{readOnly ? 'Запрос и уточнения' : 'Уточнения'}</h1>
        {readOnly && <Badge state="done">Готово</Badge>}
      </div>
      <p className="t-secondary">
        {readOnly
          ? 'Этот шаг пройден. Ответы нельзя изменить, не начав программу заново.'
          : questions.length > 0
            ? 'Агент разобрал запрос и выбрал шаблон. Не хватает данных, ответьте на вопросы, чтобы собрать каркас.'
            : 'Агент разобрал запрос и выбрал шаблон. Проверьте, как он вас понял, и собирайте каркас.'}
      </p>

      <div className="stack-20">
        <h2 className="t-title">Как агент понял запрос</h2>
        {(project.paramNotes ?? []).map((n) => (
          <Note key={n} title={n} />
        ))}
        <div className="grid2">
          <Field
            label="Шаблон"
            hint={project.template ? `${project.templateReason.replace(/\.+$/, '')}. В документе: ${TEMPLATE_FULL_NAMES[project.template]}` : project.templateReason}
            disabled
            value={project.template ? `${TEMPLATE_NAMES[project.template]} (выбран агентом)` : ''}
            readOnly
          />
          {schedule && <Field label="Расписание из запроса" hint="Календарный график будет построен по этим числам." disabled value={schedule} readOnly />}
          {left.map((f) => (
            <Field
              key={f.key}
              label={f.label}
              hint={errors[f.key] ?? fromFile(f.key, f.hint)}
              required
              error={!!errors[f.key]}
              disabled={readOnly || DEMO}
              inputMode={f.key === 'volume' ? 'numeric' : undefined}
              value={params[f.key] ?? ''}
              onChange={(e) => {
                setParams({ ...params, [f.key]: e.target.value });
                setErrors({ ...errors, [f.key]: '' });
              }}
            />
          ))}
          {right.map((f) => (
            <Field
              key={f.key}
              label={f.label}
              hint={errors[f.key] ?? fromFile(f.key, f.hint)}
              required
              error={!!errors[f.key]}
              disabled={readOnly || DEMO}
              value={params[f.key] ?? ''}
              onChange={(e) => {
                setParams({ ...params, [f.key]: e.target.value });
                setErrors({ ...errors, [f.key]: '' });
              }}
            />
          ))}
        </div>
      </div>

      {questions.length > 0 ? (
        <div className="stack-12">
          <div className="card__head">
            <h2 className="t-title">Вопросы агента</h2>
            <span className="t-caption t-muted">
              {questions.length} {plural(questions.length, 'вопрос', 'вопроса', 'вопросов')}, не больше пяти
            </span>
          </div>
          {!readOnly && (
            <Note title="Нужны уточнения">
              Ответы влияют на глубину тем и распределение часов. Можно пропустить, тогда агент примет типовые значения и покажет их в каркасе.
            </Note>
          )}
          {questions.map(qField)}
        </div>
      ) : DEMO ? (
        <Note title="Вопросы и ответы не записаны">От этого прогона сохранились только параметры программы, они показаны выше.</Note>
      ) : (
        !readOnly && (
          <Note kind="ok" title="Вопросов нет">
            В запросе есть всё нужное для каркаса.
          </Note>
        )
      )}

      {!readOnly && (
        <div className="actions">
          <Button variant="primary" disabled={busy} onClick={() => submit(false)}>
            Собрать каркас
          </Button>
          {questions.length > 0 && (
            <Button disabled={busy} onClick={() => submit(true)}>
              Пропустить вопросы
            </Button>
          )}
        </div>
      )}
    </section>
    <aside className="aside">
      <div className="card card--request">
        <h2 className="t-label t-muted">Ваш запрос</h2>
        <p>{project.requestText}</p>
        {project.references.length > 0 && (
          <div className="refs">
            <span className="t-caption t-muted">Референсы:</span>
            {project.references.map((r) => (
              <span key={r.name} className="fchip">
                <Icon name="Done" />
                <span className="fchip__name" title={r.name}>{r.name}</span>
                <span className="t-muted fchip__size">{r.chars > 0 ? `${r.chars} знаков` : 'не прочитан'}</span>
              </span>
            ))}
          </div>
        )}
        {project.references.some((r) => r.warnings.length > 0 || (r.mismatches?.length ?? 0) > 0) && (
          <Note kind="warn" title="Что агент заметил в файлах">
            {project.references.flatMap((r) => [
              ...r.warnings.map((w) => `${r.name}: ${w}`),
              ...(r.mismatches ?? []).map((m) => `${m} В каркас эти часы не переносятся.`),
            ]).join(' ')}
          </Note>
        )}
        {!readOnly && (
          <Button disabled={DEMO} onClick={editRequest}>
            Изменить запрос
          </Button>
        )}
        {!readOnly && DEMO && <p className="t-caption t-muted">В демо запрос один: для другого нужна модель.</p>}
      </div>
    </aside>
    </div>
  );
}
