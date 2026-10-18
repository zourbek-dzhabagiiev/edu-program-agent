import { useEffect, useState } from 'react';
import { api } from '../api';
import type { KitView, PartTarget, Project } from '../domain/types';
import { Badge, Button, Field, Note } from '../ui/kit';

interface Row {
  target: PartTarget;
  title: string;
  sub?: string;
}

const same = (a: PartTarget, b?: PartTarget | null) => !!b && a.kind === b.kind && a.id === b.id;

function rowsOf(project: Project, kit: KitView | null): Row[] {
  const rows: Row[] = [];
  for (const m of project.skeleton?.modules ?? []) {
    const k = kit?.modules.find((x) => x.moduleId === m.id);
    if (k && k.questions.length > 0) rows.push({ target: { kind: 'module_tests', id: m.id }, title: `Тесты модуля «${m.title}»`, sub: `${k.questions.length} вопросов` });
    for (const t of k?.tasks ?? []) rows.push({ target: { kind: 'task', id: t.id }, title: `Задание «${t.title}»`, sub: `Модуль «${m.title}»` });
    if (project.lectures?.[m.id]?.status === 'done') rows.push({ target: { kind: 'lectures', id: m.id }, title: `Лекции и слайды модуля «${m.title}»` });
  }
  return rows;
}

export function EditPartsCard({ project, reload }: { project: Project; reload: () => void }) {
  const [kit, setKit] = useState<KitView | null>(null);
  const [open, setOpen] = useState<PartTarget | null>(null);
  const [comment, setComment] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const regen = project.regen;
  const running = regen?.status === 'running';
  const canEdit = (project.stage === 'check' || project.stage === 'export') && !project.running && !running && !busy;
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
      <h2 className="t-title">Править часть комплекта</h2>
      <p className="t-caption t-secondary">
        Можно переделать одну часть, остальные не изменятся. Напишите, что исправить, и агент составит замену; прежняя версия сохранится.
        Каркас после утверждения не меняется: если нужен другой каркас, создайте новый проект.
      </p>
      <ul className="rows">
        {rows.map((r) => {
          const mine = same(r.target, regen);
          const edit = lastEdit(r.target);
          return (
            <li key={`${r.target.kind}:${r.target.id}`} className="rows__item rows__item--soft rows__item--stack">
              <div className="rows__line">
                <span className="rows__text">
                  <span className="t-strong">{r.title}</span>
                  <span className="t-caption t-secondary">
                    {mine && regen?.status === 'running' && 'Агент переделывает эту часть, остальной комплект доступен'}
                    {mine && regen?.status === 'error' && `Не получилось: ${regen.error}`}
                    {!mine && edit && (edit.op === 'revert' ? 'Возвращена прежняя версия' : `Переделано по вашему замечанию${edit.comment ? `: ${edit.comment}` : ''}`)}
                    {!mine && !edit && (r.sub ?? '')}
                  </span>
                </span>
                {mine && regen?.status === 'running' && <Badge state="running">Переделывается</Badge>}
                {mine && regen?.status === 'error' && <Badge state="error">Ошибка</Badge>}
              </div>
              {open && same(r.target, open) ? (
                <div className="rows__form">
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
                  <Button
                    disabled={!canEdit}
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
            </li>
          );
        })}
      </ul>
      <div aria-live="polite">{msg && <Note kind="err" title="Не получилось">{msg}</Note>}</div>
    </div>
  );
}
