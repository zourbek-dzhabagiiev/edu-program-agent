import { useEffect, useRef, useState } from 'react';
import { api } from '../api';
import { EXAMPLES } from '../domain/examples';
import type { Project } from '../domain/types';
import { projectBadge, projectSubtitle } from '../domain/status';
import { Badge, Button, Dialog } from '../ui/kit';
import { Icon } from '../ui/Icon';
import type { IconName } from '../ui/Icon';
import { go } from '../hooks/useRoute';
import { PageShell } from './Layout';

const HOW: { icon: IconName; title: string; text: string }[] = [
  { icon: 'ProfileOutline', title: 'Вы описываете', text: 'Свободный запрос и референсы, если они есть.' },
  { icon: 'RobotOutline', title: 'Агент строит каркас', text: 'Цель, результаты обучения и план с часами.' },
  { icon: 'HandActionOutline', title: 'Вы утверждаете', text: 'Содержание создаётся только после вашего решения.' },
  { icon: 'Code', title: 'Код проверяет', text: 'Часы, покрытие и источники.' },
];

const MAX_FILES = 5;
const MAX_MB = 10;
const EXTENSIONS = ['.docx', '.pdf', '.txt', '.md'];

const size = (bytes: number) => (bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} КБ` : `${(bytes / 1024 / 1024).toFixed(1)} МБ`);

export function ProjectList({ projects, onDelete }: { projects: Project[]; onDelete?: (p: Project) => void }) {
  return (
    <ul className="plist">
      {projects.map((p) => {
        const b = projectBadge(p);
        return (
          <li key={p.id} className={onDelete ? 'plist__row' : undefined}>
            <a className="plist__item" href={`#/p/${p.id}`}>
              <span className="plist__text">
                <span className="t-strong">{p.title}</span>
                <span className="t-caption t-muted">{projectSubtitle(p)}</span>
              </span>
              <Badge state={b.state} quiet>
                {b.label}
              </Badge>
            </a>
            {onDelete && (
              <button type="button" className="plist__delete" aria-label={`Удалить «${p.title}»`} onClick={() => onDelete(p)}>
                <Icon name="TrashOutline" />
              </button>
            )}
          </li>
        );
      })}
    </ul>
  );
}

export function Home() {
  const [text, setText] = useState(() => {
    const pre = sessionStorage.getItem('sunrise.prefill');
    sessionStorage.removeItem('sunrise.prefill');
    return pre ?? '';
  });
  const [files, setFiles] = useState<File[]>([]);
  const [fileError, setFileError] = useState<string | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [busy, setBusy] = useState(false);
  const [empty, setEmpty] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const areaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    void api.listProjects().then((l) => setProjects(l.slice(0, 5)));
  }, []);

  const start = async () => {
    if (!text.trim()) {
      setEmpty(true);
      areaRef.current?.focus();
      return;
    }
    setBusy(true);
    setFailure(null);
    try {
      const p = await api.createProject({ text: text.trim(), files });
      go(`/p/${p.id}`);
    } catch (e) {
      setFailure(e instanceof Error ? e.message : 'Не удалось создать программу.');
      setBusy(false);
    }
  };

  return (
    <PageShell>
      <main className="home">
        <div className="home__col">
          <div className="home__intro">
            <h1 className="t-h1">Соберём образовательную программу</h1>
            <p className="t-secondary">
              Опишите программу своими словами. Агент выберет шаблон АЦР, задаст уточняющие вопросы и соберёт каркас, который вы утвердите.
            </p>
          </div>

          <div className={`composer${empty ? ' composer--error' : ''}`}>
            <label className="sr-only" htmlFor="req">
              Описание программы
            </label>
            <textarea
              id="req"
              ref={areaRef}
              className="composer__area"
              rows={4}
              value={text}
              aria-invalid={empty || undefined}
              placeholder="Например: программа повышения квалификации для банковских сотрудников по анализу данных на Python, 72 часа, очно-заочная форма, итог — защита проекта."
              onChange={(e) => {
                setText(e.target.value);
                setEmpty(false);
              }}
            />
            {empty && <p className="t-caption err-text">Опишите программу хотя бы одной фразой.</p>}
            {fileError && (
              <p className="t-caption err-text" role="alert">
                {fileError}
              </p>
            )}
            {failure && (
              <p className="t-caption err-text" role="alert">
                {failure}
              </p>
            )}
            {files.length > 0 && (
              <ul className="chips">
                {files.map((f) => (
                  <li key={f.name} className="fchip">
                    <Icon name="Clip" />
                    {f.name} <span className="t-muted">{size(f.size)}</span>
                    <button type="button" aria-label={`Убрать ${f.name}`} onClick={() => setFiles(files.filter((x) => x !== f))}>
                      <Icon name="Close" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <div className="composer__actions">
              <div className="composer__refs">
                <input
                  ref={fileRef}
                  type="file"
                  hidden
                  multiple
                  accept={EXTENSIONS.join(',')}
                  onChange={(e) => {
                    const next = [...files];
                    let problem: string | null = null;
                    for (const f of Array.from(e.target.files ?? [])) {
                      if (next.some((x) => x.name === f.name)) continue;
                      if (!EXTENSIONS.some((ext) => f.name.toLowerCase().endsWith(ext))) problem = `Файл «${f.name}» не подходит: нужен .docx, .pdf, .txt или .md.`;
                      else if (f.size > MAX_MB * 1024 * 1024) problem = `Файл «${f.name}» больше ${MAX_MB} МБ.`;
                      else if (next.length >= MAX_FILES) problem = `Можно приложить не больше ${MAX_FILES} файлов.`;
                      else next.push(f);
                    }
                    setFiles(next);
                    setFileError(problem);
                    e.target.value = '';
                  }}
                />
                <Button className="btn--m" icon="Clip" onClick={() => fileRef.current?.click()}>
                  Прикрепить референсы
                </Button>
                <span className="t-caption t-muted">.docx, .pdf, .txt, до {MAX_FILES} файлов по {MAX_MB} МБ. Сканы не распознаются</span>
              </div>
              <Button variant="primary" className="btn--m" onClick={start} disabled={busy}>
                Начать
              </Button>
            </div>
          </div>

          <div className="home__block">
            <p className="t-label t-muted">Попробуйте на примере</p>
            <ul className="chips">
              {EXAMPLES.map((c) => (
                <li key={c.id}>
                  <button
                    type="button"
                    className="example"
                    onClick={() => {
                      setText(c.text);
                      setEmpty(false);
                    }}
                  >
                    {c.label}
                  </button>
                </li>
              ))}
            </ul>
          </div>

          <section className="home__block">
            <h2 className="t-title">Как это работает</h2>
            <ul className="how">
              {HOW.map((h) => (
                <li key={h.title} className="how__item">
                  <span className="how__head">
                    <span className="how__icon">
                      <Icon name={h.icon} />
                    </span>
                    <span className="t-strong">{h.title}</span>
                  </span>
                  <span className="t-caption t-secondary">{h.text}</span>
                </li>
              ))}
            </ul>
          </section>

          {projects.length > 0 && (
            <section className="home__block">
              <h2 className="t-title">Недавние программы</h2>
              <ProjectList projects={projects} />
            </section>
          )}
        </div>
      </main>
    </PageShell>
  );
}

export function Loading() {
  return (
    <p className="loading t-secondary" role="status">
      <Icon name="InProgressOutline" className="icon--spin" />
      Загрузка…
    </p>
  );
}

export function Projects() {
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [removing, setRemoving] = useState<Project | null>(null);
  const [failure, setFailure] = useState('');
  const load = () => void api.listProjects().then(setProjects);
  useEffect(load, []);
  const remove = async (p: Project) => {
    setRemoving(null);
    setFailure('');
    try {
      await api.deleteProject(p.id);
    } catch (e) {
      setFailure(e instanceof Error ? e.message : 'Программу не удалось удалить.');
    }
    load();
  };
  return (
    <PageShell>
      <main className="home">
        <div className="home__col">
          <div className="head">
            <h1 className="t-h2">Мои программы</h1>
            <Button variant="primary" className="btn--m" onClick={() => go('/')}>
              Новая программа
            </Button>
          </div>
          {failure && (
            <p className="t-caption err-text" role="alert">
              {failure}
            </p>
          )}
          {projects && projects.length > 0 ? (
            <ProjectList projects={projects} onDelete={setRemoving} />
          ) : (
            projects ? (
            <p className="t-secondary">Программ пока нет.</p>
          ) : (
            <Loading />
          )
          )}
        </div>
      </main>
      <Dialog
        open={removing !== null}
        title="Удалить программу?"
        onClose={() => setRemoving(null)}
        actions={
          <>
            <Button variant="primary" onClick={() => removing && void remove(removing)}>
              Удалить
            </Button>
            <Button onClick={() => setRemoving(null)}>Отмена</Button>
          </>
        }
      >
        <p>
          Удалятся каркас, комплект, отчёт и история правок программы «{removing?.title}». Восстановить нельзя.
        </p>
      </Dialog>
    </PageShell>
  );
}
