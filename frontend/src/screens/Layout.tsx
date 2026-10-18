import { useState } from 'react';
import type { ReactNode } from 'react';
import { api } from '../api';
import { Badge, Button, Dialog, Logo, Step } from '../ui/kit';
import { Icon } from '../ui/Icon';
import { STEPS } from '../domain/types';
import type { Project, StepId } from '../domain/types';
import { stepDetail, stepStates } from '../domain/status';
import { go } from '../hooks/useRoute';

export function Header() {
  return (
    <header className="topbar">
      <Logo />
      <div className="topbar__right">
        <Button className="topbar__projects" onClick={() => go('/projects')}>
          Мои программы
        </Button>
        <button type="button" className="topbar__menu" aria-label="Мои программы" onClick={() => go('/projects')}>
          <Icon name="Menu" />
        </button>
        <span className="user-pill">
          <Icon name="ProfileOutline" />
          <span className="user-pill__text">Методист</span>
        </span>
      </div>
    </header>
  );
}

export function Footer() {
  return (
    <footer className="footer">
      {api.demo
        ? 'Демонстрационный режим: данные и ответы агента подставляет заглушка, бэкенд ещё не подключён.'
        : 'Агент готовит черновик. Цель, результаты, ключи тестов, критерии и источники проверяет и утверждает методист.'}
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
          hasLine={i < STEPS.length - 1}
          current={view === s.id}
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
  const [menu, setMenu] = useState(false);
  const states = stepStates(project);
  const idx = STEPS.findIndex((s) => s.id === project.stage);
  const pick = (id: StepId) => {
    setMenu(false);
    go(`/p/${project.id}/${id}`);
  };
  const stateBadge =
    states[idx] === 'running' ? (
      <Badge state="running">Выполняется</Badge>
    ) : states[idx] === 'error' ? (
      <Badge state="error">Ошибка проверки</Badge>
    ) : states[idx] === 'decision' ? (
      <Badge state="decision">Нужно ваше решение</Badge>
    ) : (
      <Badge state="done">Готово</Badge>
    );

  return (
    <div className="page">
      <Header />
      <div className="pbody">
        <aside className="sidebar">
          <div className="project-card">
            <span className="t-caption t-muted">Проект</span>
            <span className="t-strong">
              {project.title}
              {project.params.volume ? `, ${project.params.volume} ч` : ''}
            </span>
          </div>
          <Ribbon project={project} view={view} onPick={pick} />
        </aside>

        <button type="button" className="stepcard" onClick={() => setMenu(true)} aria-label="Открыть список шагов">
          <span className="stepcard__text">
            <span className="t-caption t-muted">
              Шаг {idx + 1} из {STEPS.length}
            </span>
            <span className="t-strong">{STEPS[idx].title}</span>
          </span>
          {stateBadge}
          <Icon name="Menu" />
        </button>

        <main className="work">{children}</main>
      </div>
      <Footer />

      <Dialog
        open={menu}
        title={`${project.title}, ${project.params.volume} ч`}
        onClose={() => setMenu(false)}
        actions={<Button onClick={() => setMenu(false)}>Закрыть</Button>}
      >
        <Ribbon project={project} view={view} onPick={pick} />
      </Dialog>
    </div>
  );
}

export function RunningPanel({ title, lines, queued }: { title: string; lines: string[]; queued?: boolean }) {
  return (
    <section className="col">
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
        <p className="t-caption t-muted">Страница обновится сама, когда шаг закончится.</p>
      </div>
    </section>
  );
}
