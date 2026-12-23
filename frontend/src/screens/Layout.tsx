import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { AnimatePresence, m } from 'motion/react';
import { Progress } from '@/components/ui/progress';
import type { ReactNode } from 'react';
import { Badge, Logo, Step } from '../ui/kit';
import { Icon } from '../ui/Icon';
import { STEPS } from '../domain/types';
import type { Project, StepId } from '../domain/types';
import { stepDetail, stepStates } from '../domain/status';
import { elapsedLabel } from '../domain/liveMode';
import { go } from '../hooks/useRoute';
import { DEMO } from '../api';

export function Header({ crumb, here }: { crumb?: string; here?: 'projects' }) {
  return (
    <header className="topbar">
      <Logo />
      {crumb !== undefined && (
        <>
          <span className="topbar__div" aria-hidden="true" />
          <span className="topbar__title" title={crumb}>
            {crumb}
          </span>
        </>
      )}
      <span className="topbar__gap" />
      <a className="navpill" href="#/projects" aria-current={here === 'projects' ? 'page' : undefined} aria-label="Мои программы">
        <Icon name="DocumentOutline" />
        <span className="navpill__text">Мои программы</span>
      </a>
      <span className="user-pill">
        <Icon name="ProfileOutline" />
        <span className="user-pill__text">Методист</span>
      </span>
    </header>
  );
}

export function Footer() {
  return (
    <footer className="footer">
      Агент готовит черновик. Цель, результаты, ключи тестов, критерии и источники проверяет и утверждает методист.
    </footer>
  );
}

export function PageShell({ children, here }: { children: ReactNode; here?: 'projects' }) {
  return (
    <div className="page">
      <Header here={here} />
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

const HL_SPRING = { type: 'spring', duration: 0.55, bounce: 0 } as const;

/** Подсветка просматриваемого шага. Позиция считается относительно ленты, а не экрана: так прокрутка при смене шага её не сдвигает. */
function Ribbon({ project, view, onPick }: { project: Project; view: StepId; onPick: (id: StepId) => void; group?: string }) {
  const states = stepStates(project);
  const curIdx = STEPS.findIndex((s) => s.id === project.stage);
  const nav = useRef<HTMLElement>(null);
  const [hl, setHl] = useState<{ x: number; y: number; w: number; h: number } | null>(null);

  useLayoutEffect(() => {
    const el = nav.current;
    if (!el) return;
    const measure = () => {
      const row = el.querySelector<HTMLElement>('[aria-current="step"] .step__row');
      if (!row) return setHl(null);
      const a = el.getBoundingClientRect();
      const b = row.getBoundingClientRect();
      const next = { x: b.left - a.left, y: b.top - a.top, w: b.width, h: b.height };
      setHl((prev) => (prev && prev.x === next.x && prev.y === next.y && prev.w === next.w && prev.h === next.h ? prev : next));
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [view, project.stage, project.running]);

  return (
    <nav ref={nav} aria-label="Шаги конвейера" className="ribbon">
      {hl && (
        <m.span
          aria-hidden="true"
          className="ribbon__hl"
          initial={false}
          style={{ left: hl.x, width: hl.w }}
          animate={{ transform: `translateY(${hl.y}px)`, height: hl.h }}
          transition={HL_SPRING}
        />
      )}
      {STEPS.map((s, i) => (
        <Step
          last={i === STEPS.length - 1}
          filled={i < curIdx}
          key={s.id}
          number={i + 1}
          title={s.title}
          executor={s.executor}
          state={states[i]}
          detail={DEMO && s.id === 'clarify' && states[i] === 'decision' ? 'Проверьте параметры ниже.' : stepDetail(states[i], s.id)}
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
          <Ribbon project={project} view={view} onPick={pick} group="side" />
        </aside>

        <p className="projtitle">{crumb}</p>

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
          <AnimatePresence initial={false}>
            {open && (
              <m.div
                key="ribbon"
                className="ribbon-reveal"
                style={{ overflow: 'hidden' }}
                initial={{ height: 0, opacity: 0 }}
                animate={{ height: 'auto', opacity: 1 }}
                exit={{ height: 0, opacity: 0 }}
                transition={{ duration: 0.32, ease: [0.25, 0.1, 0.25, 1] }}
              >
                <div className="ribbon-reveal__inner">
                  <Ribbon project={project} view={view} onPick={pick} group="compact" />
                </div>
              </m.div>
            )}
          </AnimatePresence>
        </div>

        <main className="work">
          <NavCtx.Provider
            value={
              (prev || browsing) && (
            <div className="navbar">
              {prev ? (
                <button type="button" className="navbtn" onClick={() => pick(prev.id)}>
                  <Icon name="ChevronRight" className="icon--flip" />
                  <span className="navbtn__text">
                    <span className="navbtn__cap">Назад</span>
                    <span className="navbtn__title">{prev.title}</span>
                  </span>
                </button>
              ) : (
                <span />
              )}
              {browsing && (
                <button type="button" className="navbtn navbtn--dark" onClick={() => pick(project.stage)}>
                  <span className="navbtn__text">
                    <span className="navbtn__cap">К текущему этапу</span>
                    <span className="navbtn__title">{STEPS[curIdx].title}</span>
                  </span>
                  <Icon name="ChevronRight" />
                </button>
              )}
            </div>
              )
            }
          >
            <div key={screenOf(view)} className="screen-in">
              {children}
            </div>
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
      <div className="card run-card" role="status" aria-live="polite">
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
            <Progress value={(progress.done / Math.max(1, progress.total)) * 100} aria-label={progress.label} />
            <p className="t-caption t-muted">{progress.label}</p>
          </div>
        )}
        {startedAt && !queued && <p className="t-caption t-muted">Идёт {elapsedLabel(startedAt, now)}</p>}
        {DEMO ? (
          <p className="t-caption t-muted">В демо это короткая пауза: модель не вызывается, дальше покажется записанный результат.</p>
        ) : (
          <>
            <p className="t-caption t-muted">Страница обновится сама, когда шаг закончится.</p>
            <p className="t-caption t-muted">Можно закрыть вкладку: работа продолжится, программа будет в разделе «Мои программы».</p>
          </>
        )}
      </div>
    </section>
  );
}
