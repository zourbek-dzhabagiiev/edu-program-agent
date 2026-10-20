import { createContext, useContext, useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { Badge, Logo, Step } from '../ui/kit';
import { Icon } from '../ui/Icon';
import { STEPS } from '../domain/types';
import type { Project, StepId } from '../domain/types';
import { stepDetail, stepStates } from '../domain/status';
import { elapsedLabel } from '../domain/liveMode';
import { go } from '../hooks/useRoute';

export function Header({ crumb }: { crumb?: string }) {
  return (
    <header className="topbar">
      <Logo />
      {crumb !== undefined && (
        <>
          <span className="topbar__div" aria-hidden="true" />
          <Crumbs title={crumb} className="crumbs--header" />
        </>
      )}
      <span className="topbar__gap" />
      <span className="user-pill">
        <Icon name="ProfileOutline" />
        <span className="user-pill__text">Методист</span>
      </span>
    </header>
  );
}

function Crumbs({ title, className = '' }: { title: string; className?: string }) {
  return (
    <nav className={`crumbs ${className}`} aria-label="Путь">
      <a className="crumbs__link" href="#/projects">
        Мои программы
      </a>
      <Icon name="ChevronRight" />
      <span className="crumbs__current">{title}</span>
    </nav>
  );
}

export function Footer() {
  return (
    <footer className="footer">
      Агент готовит черновик. Цель, результаты, ключи тестов, критерии и источники проверяет и утверждает методист.
    </footer>
  );
}

export function PageShell({ children }: { children: ReactNode }) {
  return (
    <div className="page">
      <Header />
      {children}
      <Footer />
    </div>
  );
}

const NavCtx = createContext<ReactNode>(null);

/** Строка «Назад» и «К текущему этапу»: стоит первой в колонке экрана, как в макете. */
export function NavSlot() {
  return <>{useContext(NavCtx)}</>;
}

function Ribbon({ project, view, onPick }: { project: Project; view: StepId; onPick: (id: StepId) => void }) {
  const states = stepStates(project);
  return (
    <nav aria-label="Шаги конвейера" className="ribbon">
      {STEPS.map((s, i) => (
        <Step
          key={s.id}
          number={i + 1}
          title={s.title}
          executor={s.executor}
          state={states[i]}
          detail={stepDetail(states[i], s.id)}
          current={project.stage === s.id}
          viewing={view === s.id}
          onClick={() => onPick(s.id)}
        />
      ))}
    </nav>
  );
}

/** Какой экран показывает шаг: «Запрос» и «Уточнения» живут на одном экране, «Каркас» и «Утверждение» тоже. */
export function screenOf(step: StepId): 'clarify' | 'skeleton' | 'kit' | 'check' | 'export' {
  if (step === 'request' || step === 'clarify') return 'clarify';
  if (step === 'skeleton' || step === 'approve') return 'skeleton';
  return step;
}

export function ProjectShell({
  project,
  view,
  children,
}: {
  project: Project;
  view: StepId;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const viewIdx = STEPS.findIndex((s) => s.id === view);
  const curIdx = STEPS.findIndex((s) => s.id === project.stage);
  const pick = (id: StepId) => {
    setOpen(false);
    go(`/p/${project.id}/${id}`);
  };
  const crumb = `${project.title}${project.params.volume ? `, ${project.params.volume} ч` : ''}`;
  // «Запрос» и «Уточнения» живут на одном экране: назад с уточнений вести некуда
  const prev = viewIdx > 1 ? STEPS[viewIdx - 1] : null;
  const browsing = viewIdx < curIdx;

  return (
    <div className="page">
      <Header crumb={crumb} />
      <div className="pbody">
        <aside className="sidebar">
          <p className="t-caption">Ход работы</p>
          <Ribbon project={project} view={view} onPick={pick} />
        </aside>

        <Crumbs title={crumb} className="crumbs--page" />

        <div className="stepcompact">
          <button type="button" className="stepcard" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
            <span className="stepcard__text">
              <span className="t-caption t-muted">
                Шаг {viewIdx + 1} из {STEPS.length}
              </span>
              <span className="t-strong">{STEPS[viewIdx].title}</span>
            </span>
            <span className="stepcard__all">
              Все шаги
              <Icon name="ChevronDown" className={open ? 'icon--up' : ''} />
            </span>
          </button>
          {open && <Ribbon project={project} view={view} onPick={pick} />}
        </div>

        <main className="work">
          <NavCtx.Provider
            value={
              (prev || browsing) && (
            <div className="navbar">
              {prev ? (
                <button type="button" className="navbtn" onClick={() => pick(prev.id)}>
                  <Icon name="ChevronRight" className="icon--flip" />
                  Назад: {prev.title}
                </button>
              ) : (
                <span />
              )}
              {browsing && (
                <button type="button" className="navbtn navbtn--dark" onClick={() => pick(project.stage)}>
                  К текущему этапу: {STEPS[curIdx].title}
                  <Icon name="ChevronRight" />
                </button>
              )}
            </div>
              )
            }
          >
            {children}
          </NavCtx.Provider>
        </main>
      </div>
      <Footer />
    </div>
  );
}

export function RunningPanel({ title, lines, queued, project }: { title: string; lines: string[]; queued?: boolean; project?: Project }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const progress = project?.progress;
  const startedAt = project?.startedAt;
  return (
    <section className="col">
      <NavSlot />
      <div className="head">
        <h1 className="t-h2">{title}</h1>
        <Badge state="running">{queued ? 'В очереди' : 'Выполняется'}</Badge>
      </div>
      <div className="card" role="status" aria-live="polite">
        <p className="t-title">{queued ? 'В очереди: другой комплект уже собирается' : 'Агент работает'}</p>
        <ul className="running-list">
          {lines.map((l) => (
            <li key={l}>
              <Icon name="InProgressOutline" className="icon--spin" />
              {l}
            </li>
          ))}
        </ul>
        {progress && !queued && (
          <div className="run-progress">
            <progress value={progress.done} max={Math.max(1, progress.total)} aria-label={progress.label} />
            <p className="t-caption t-muted">{progress.label}</p>
          </div>
        )}
        {startedAt && !queued && <p className="t-caption t-muted">Идёт {elapsedLabel(startedAt, now)}</p>}
        <p className="t-caption t-muted">Страница обновится сама, когда шаг закончится.</p>
        <p className="t-caption t-muted">Можно закрыть вкладку: работа продолжится, программа будет в разделе «Мои программы».</p>
      </div>
    </section>
  );
}
