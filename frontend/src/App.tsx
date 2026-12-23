import { useEffect, useState } from 'react';
import { api, demo } from './api';
import { Button, Note } from './ui/kit';
import { go, useRoute } from './hooks/useRoute';
import { useProject } from './hooks/useProject';
import { STEPS } from './domain/types';
import type { StepId } from './domain/types';
import { Home, Loading, Projects } from './screens/Home';
import { PageShell, ProjectShell, screenOf } from './screens/Layout';
import { ClarifyScreen } from './screens/Clarify';
import { SkeletonScreen } from './screens/Skeleton';
import { KitScreen } from './screens/Kit';
import { CheckScreen } from './screens/Check';
import { ExportScreen } from './screens/Export';
import { Login } from './screens/Login';
import { DemoBar } from './screens/DemoBar';

const order = (s: StepId) => STEPS.findIndex((x) => x.id === s);

function FailedStep({ id, message, reload }: { id: string; message: string; reload: () => void }) {
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const retry = async () => {
    setBusy(true);
    setFailure(null);
    try {
      await api.retry(id);
      reload();
    } catch (e) {
      setFailure(e instanceof Error ? e.message : 'Не удалось повторить шаг.');
    }
    setBusy(false);
  };
  return (
    <section className="col col--narrow">
      <Note kind="err" role="alert" title="Шаг не выполнен">
        <p>{message}</p>
        {failure && <p>{failure}</p>}
      </Note>
      <div>
        <Button variant="primary" disabled={busy} onClick={retry}>
          Повторить шаг
        </Button>
      </div>
    </section>
  );
}

function ProjectPage({ id, step }: { id: string; step: StepId | null }) {
  const { project, error, reload } = useProject(id);
  if (error) {
    return (
      <PageShell>
        <main className="home home--top">
          <div className="home__col">
            <p className="err-text">{error}. <a href="#/projects">К списку программ</a></p>
          </div>
        </main>
      </PageShell>
    );
  }
  if (!project) {
    return (
      <PageShell>
        <main className="home home--top">
          <div className="home__col">
            <Loading page />
          </div>
        </main>
      </PageShell>
    );
  }

  const view = step && order(step) <= order(project.stage) ? step : project.stage;
  const screen = screenOf(view);
  const past = (s: StepId) => order(project.stage) > order(s);

  return (
    <ProjectShell project={project} view={view}>
      {project.error && !project.running && <FailedStep id={project.id} message={project.error} reload={() => void reload()} />}
      {!project.error && <>
      {screen === 'clarify' && <ClarifyScreen key={project.id + project.stage} project={project} readOnly={past('clarify')} reload={() => void reload()} />}
      {screen === 'skeleton' && <SkeletonScreen key={project.id} project={project} readOnly={past('approve')} reload={() => void reload()} />}
      {screen === 'kit' && <KitScreen project={project} reload={() => void reload()} />}
      {screen === 'check' && project.report && <CheckScreen key={project.stage} project={project} readOnly={past('check')} reload={() => void reload()} />}
      {screen === 'export' && <ExportScreen project={project} />}
      </>}
    </ProjectShell>
  );
}

export function App() {
  const route = useRoute();
  const [login, setLogin] = useState(false);
  const [epoch, setEpoch] = useState(0);

  useEffect(() => {
    const need = () => setLogin(true);
    window.addEventListener('auth-required', need);
    api.authStatus().then((s) => setLogin(s.required && !s.ok)).catch(() => undefined);
    return () => window.removeEventListener('auth-required', need);
  }, []);

  if (login) {
    return (
      <Login
        onDone={() => {
          setLogin(false);
          setEpoch((n) => n + 1);
        }}
      />
    );
  }
  return (
    <div key={epoch} style={{ display: 'contents' }}>
      {demo && (
        <DemoBar
          onReset={() => {
            demo?.reset();
            sessionStorage.removeItem('agent.prefill');
            go('/');
            setEpoch((n) => n + 1);
          }}
        />
      )}
      {route.name === 'projects' ? <Projects /> : route.name === 'project' ? <ProjectPage key={route.id} id={route.id} step={route.step} /> : <Home />}
    </div>
  );
}
