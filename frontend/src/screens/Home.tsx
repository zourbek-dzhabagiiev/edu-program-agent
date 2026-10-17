import { useEffect, useRef, useState } from 'react';
import { api } from '../api';
import { SCENARIOS } from '../api/scenarios';
import type { Project } from '../domain/types';
import { projectBadge, projectSubtitle } from '../domain/status';
import { Badge, Button } from '../ui/kit';
import { Icon } from '../ui/Icon';
import type { IconName } from '../ui/Icon';
import { go } from '../hooks/useRoute';
import { PageShell } from './Layout';

const HOW: { icon: IconName; title: string; text: string }[] = [
  { icon: 'ProfileOutline', title: 'Вы описываете', text: 'Свободный запрос и референсы, если они есть.' },
  { icon: 'RobotOutline', title: 'Агент строит каркас', text: 'Цель, результаты обучения и план с часами.' },
  { icon: 'HandActionOutline', title: 'Вы утверждаете', text: 'Содержание создаётся только после вашего решения.' },
  { icon: 'Code', title: 'Агент проверяет', text: 'Часы, покрытие и источники проверяет код.' },
];

const CHIPS = [
  { label: 'Python для школьников, 16 ч', id: 'python-school' },
  { label: 'ИИ в работе учителя, 36 ч', id: 'ai-teacher' },
  { label: 'Кибербезопасность для колледжа', id: 'cyber' },
];

export function ProjectList({ projects }: { projects: Project[] }) {
  return (
    <ul className="plist">
      {projects.map((p) => {
        const b = projectBadge(p);
        return (
          <li key={p.id}>
            <a className="plist__item" href={`#/p/${p.id}`}>
              <span className="plist__text">
                <span className="t-strong">{p.title}</span>
                <span className="t-caption t-muted">{projectSubtitle(p)}</span>
              </span>
              <Badge state={b.state}>{b.label}</Badge>
            </a>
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
  const [files, setFiles] = useState<string[]>([]);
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
      const p = await api.createProject({ text: text.trim(), references: files });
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
            {failure && (
              <p className="t-caption err-text" role="alert">
                {failure}
              </p>
            )}
            {files.length > 0 && (
              <ul className="chips">
                {files.map((f) => (
                  <li key={f} className="fchip">
                    <Icon name="Clip" />
                    {f}
                    <button type="button" aria-label={`Убрать ${f}`} onClick={() => setFiles(files.filter((x) => x !== f))}>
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
                  accept=".docx,.pdf,.txt"
                  onChange={(e) => {
                    const names = Array.from(e.target.files ?? []).map((f) => f.name);
                    setFiles((cur) => [...cur, ...names.filter((n) => !cur.includes(n))]);
                    e.target.value = '';
                  }}
                />
                {api.demo ? (
                  <>
                    <Button icon="Clip" onClick={() => fileRef.current?.click()}>
                      Прикрепить референсы
                    </Button>
                    <span className="t-caption t-muted">DOCX, PDF, TXT</span>
                  </>
                ) : (
                  <span className="t-caption t-muted">Чтение файлов-образцов пока не поддерживается: опишите нужное текстом.</span>
                )}
              </div>
              <Button variant="primary" onClick={start} disabled={busy}>
                Начать
              </Button>
            </div>
          </div>

          <div className="home__block">
            <p className="t-label t-muted">Попробуйте на примере</p>
            <ul className="chips">
              {CHIPS.map((c) => (
                <li key={c.id}>
                  <button
                    type="button"
                    className="example"
                    onClick={() => {
                      setText(SCENARIOS.find((s) => s.id === c.id)!.example);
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
                  <span className="how__icon">
                    <Icon name={h.icon} />
                  </span>
                  <span className="t-strong">{h.title}</span>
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

export function Projects() {
  const [projects, setProjects] = useState<Project[] | null>(null);
  const load = () => void api.listProjects().then(setProjects);
  useEffect(load, []);
  return (
    <PageShell>
      <main className="home">
        <div className="home__col">
          <div className="head">
            <h1 className="t-h2">Мои программы</h1>
            <Button variant="primary" icon="Plus" onClick={() => go('/')}>
              Новая программа
            </Button>
          </div>
          {projects && projects.length > 0 ? (
            <ProjectList projects={projects} />
          ) : (
            <p className="t-secondary">{projects ? 'Программ пока нет.' : 'Загрузка…'}</p>
          )}
          {api.demo && (
            <div>
              <Button
                onClick={async () => {
                  await api.resetDemo();
                  load();
                }}
              >
                Сбросить демонстрационные данные
              </Button>
            </div>
          )}
        </div>
      </main>
    </PageShell>
  );
}
