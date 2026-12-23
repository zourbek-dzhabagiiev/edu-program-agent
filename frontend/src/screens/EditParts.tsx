import { useEffect, useState } from 'react';
import { api, DEMO } from '../api';
import { moduleOutcomes } from '../domain/kitEdit';
import { plural } from '../domain/plural';
import type { KitItemAction, KitItemValue, KitView, ModuleLectures, PartTarget, Project } from '../domain/types';
import { Badge, Button, Field, Note } from '../ui/kit';
import { LecturesView, ModuleTestsView, TaskView } from './KitPartView';

interface Row {
  target: PartTarget;
  title: string;
  sub?: string;
}

const same = (a: PartTarget, b?: PartTarget | null) => !!b && a.kind === b.kind && a.id === b.id;
const moduleOf = (t: PartTarget) => (t.kind === 'task' ? t.id.split('-z')[0] : t.id);
const message = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback);

function rowsOf(project: Project, kit: KitView | null): Row[] {
  const rows: Row[] = [];
  for (const m of project.skeleton?.modules ?? []) {
    const k = kit?.modules.find((x) => x.moduleId === m.id);
    if (k && k.questions.length > 0) rows.push({ target: { kind: 'module_tests', id: m.id }, title: `Тесты модуля «${m.title}»`, sub: `${k.questions.length} ${plural(k.questions.length, 'вопрос', 'вопроса', 'вопросов')}` });
    for (const t of k?.tasks ?? []) rows.push({ target: { kind: 'task', id: t.id }, title: `Задание «${t.title}»`, sub: `Модуль «${m.title}»` });
    if (project.lectures?.[m.id]?.status === 'done') rows.push({ target: { kind: 'lectures', id: m.id }, title: `${DEMO ? 'Лекции' : 'Лекции и слайды'} модуля «${m.title}»` });
  }
  return rows;
}

export function EditPartsCard({ project, reload }: { project: Project; reload: () => void }) {
  const [kit, setKit] = useState<KitView | null>(null);
  const [open, setOpen] = useState<PartTarget | null>(null);
  const [comment, setComment] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [shown, setShown] = useState<PartTarget | null>(null);
  const [lectures, setLectures] = useState<ModuleLectures[] | null>(null);
  const regen = project.regen;
  const running = regen?.status === 'running';
  const canEdit = !DEMO && (project.stage === 'check' || project.stage === 'export') && !project.running && !running && !busy;
  const editsKey = project.edits?.length ?? 0;

  useEffect(() => {
    let alive = true;
    api
      .getKit(project.id)
      .then((k) => alive && setKit(k))
      .catch(() => alive && setKit(null));
    return () => {
      alive = false;
    };
  }, [project.id, editsKey, regen?.status]);

  const rows = rowsOf(project, kit);
  if (rows.length === 0) return null;
  const lastEdit = (t: PartTarget) => [...(project.edits ?? [])].reverse().find((e) => same(t, e));

  const toggle = (t: PartTarget) => {
    if (same(t, shown)) {
      setShown(null);
      return;
    }
    setShown(t);
    if (t.kind === 'lectures' && !lectures) api.getLectures(project.id).then(setLectures).catch(() => setLectures([]));
  };

  const save = async (t: PartTarget, action: KitItemAction, value?: KitItemValue) => {
    setBusy(true);
    try {
      await api.editItem(project.id, t, action, value);
      reload();
      return null;
    } catch (e) {
      return message(e, 'Не удалось сохранить правку.');
    } finally {
      setBusy(false);
    }
  };

  const undo = async (t: PartTarget, version: number) => {
    setBusy(true);
    try {
      await api.revert(project.id, t, version);
      reload();
      return null;
    } catch (e) {
      return message(e, 'Не удалось вернуть прежнюю версию.');
    } finally {
      setBusy(false);
    }
  };

  const ownEdits = (t: PartTarget) => {
    if (t.kind !== 'module_tests') return false;
    const m = kit?.modules.find((x) => x.moduleId === t.id);
    return !!m && [...m.questions, ...(m.quarantined ?? [])].some((q) => q.provenance === 'methodist' || q.excludedBy === 'methodist');
  };

  const send = async () => {
    if (!open) return;
    setBusy(true);
    setMsg(null);
    try {
      await api.regenerate(project.id, open, comment.trim());
      setOpen(null);
      setComment('');
      reload();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : 'Не удалось запустить переделку.');
    }
    setBusy(false);
  };

  const back = async (t: PartTarget, version: number) => {
    setBusy(true);
    setMsg(null);
    try {
      await api.revert(project.id, t, version);
      reload();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : 'Не удалось вернуть прежнюю версию.');
    }
    setBusy(false);
  };

  return (
    <div className="card" id="edit-parts">
      <h2 className="t-title">{DEMO ? 'Тесты, задания и лекции' : 'Править часть комплекта'}</h2>
      <p className="t-caption t-secondary">
        {DEMO
          ? 'Откройте часть кнопкой «Посмотреть». В демо комплект только для чтения: переделка требует модели, а записанные файлы не меняются.'
          : 'Откройте часть кнопкой «Посмотреть». Вопрос или задание можно поправить самому, а можно написать, что исправить, и агент составит замену. Остальные части не изменятся, прежняя версия сохранится. Каркас после утверждения не меняется: если нужен другой каркас, создайте новый проект.'}
      </p>
      <ul className="rows">
        {rows.map((r) => {
          const mine = same(r.target, regen);
          const edit = lastEdit(r.target);
          return (
            <li key={`${r.target.kind}:${r.target.id}`} className="rows__item rows__item--soft rows__item--inline">
              <div className="rows__line">
                <span className="rows__text">
                  <span className="t-strong">{r.title}</span>
                  <span className="t-caption t-secondary">
                    {mine && regen?.status === 'running' && 'Агент переделывает эту часть, остальной комплект доступен'}
                    {mine && regen?.status === 'error' && `Не получилось: ${regen.error}`}
                    {!mine && edit && (edit.op === 'revert' ? 'Возвращена прежняя версия' : edit.op === 'manual' ? 'Изменено вами' : `Переделано по вашему замечанию${edit.comment ? `: ${edit.comment}` : ''}`)}
                    {!mine && !edit && (r.sub ?? '')}
                  </span>
                </span>
                {mine && regen?.status === 'running' && <Badge state="running">Переделывается</Badge>}
                {mine && regen?.status === 'error' && <Badge state="error">Ошибка</Badge>}
              </div>
              {open && same(r.target, open) ? (
                <div className="rows__form">
                  {ownEdits(open) && (
                    <Note kind="warn" title="В этом модуле есть ваши правки">
                      Новые вопросы заменят их, в том числе исключённые вами вопросы вернутся к выбору агента. Прежнюю версию можно вернуть кнопкой «Вернуть прежнюю версию».
                    </Note>
                  )}
                  <Field
                    label="Что исправить"
                    multiline
                    maxLength={1000}
                    hint={`${comment.length} из 1000 знаков`}
                    value={comment}
                    onChange={(e) => setComment(e.target.value)}
                  />
                  <div className="rows__actions">
                    <Button variant="primary" disabled={!canEdit} onClick={send}>
                      Отправить
                    </Button>
                    <Button onClick={() => setOpen(null)}>Отмена</Button>
                  </div>
                </div>
              ) : (
                <div className="rows__actions">
                  <Button onClick={() => toggle(r.target)} aria-expanded={same(r.target, shown)} aria-label={`${same(r.target, shown) ? 'Скрыть' : 'Посмотреть'}: ${r.title}`}>
                    {same(r.target, shown) ? 'Скрыть' : 'Посмотреть'}
                  </Button>
                  <Button
                    disabled={!canEdit}
                    title={DEMO ? 'Нужна модель' : undefined}
                    onClick={() => {
                      setOpen(r.target);
                      setComment('');
                    }}
                    aria-label={`Переделать: ${r.title}`}
                  >
                    Переделать
                  </Button>
                  {edit && (
                    <Button disabled={!canEdit} onClick={() => back(r.target, edit.version)} aria-label={`Вернуть прежнюю версию: ${r.title}`}>
                      Вернуть прежнюю версию
                    </Button>
                  )}
                </div>
              )}
              {same(r.target, shown) && (
                <PartBody target={r.target} kit={kit} lectures={lectures} project={project} view={{ outcomes: moduleOutcomes(project.skeleton, moduleOf(r.target)), canEdit,
                  save, revert: undo, lastVersion: (t) => lastEdit(t)?.version ?? null }} />
              )}
            </li>
          );
        })}
      </ul>
      <div aria-live="polite">{msg && <Note kind="err" title="Не получилось">{msg}</Note>}</div>
    </div>
  );
}

function PartBody({ target, kit, lectures, view }: { target: PartTarget; kit: KitView | null; lectures: ModuleLectures[] | null; project: Project;
  view: Parameters<typeof ModuleTestsView>[0]['view'] }) {
  const module = kit?.modules.find((m) => m.moduleId === moduleOf(target));
  if (target.kind === 'lectures') return <LecturesView data={lectures?.find((l) => l.moduleId === target.id)} />;
  if (!module) return null;
  if (target.kind === 'task') {
    const task = module.tasks.find((t) => t.id === target.id);
    return task ? <TaskView task={task} view={view} /> : null;
  }
  return <ModuleTestsView kit={module} view={view} />;
}
