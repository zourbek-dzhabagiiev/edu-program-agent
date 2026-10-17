import { useRoute } from './hooks/useRoute';
import { useProject } from './hooks/useProject';
import { STEPS } from './domain/types';
import type { StepId } from './domain/types';
import { Home, Projects } from './screens/Home';
import { PageShell, ProjectShell, screenOf } from './screens/Layout';
import { ClarifyScreen } from './screens/Clarify';
import { SkeletonScreen } from './screens/Skeleton';
import { KitScreen } from './screens/Kit';
import { CheckScreen } from './screens/Check';
import { ExportScreen } from './screens/Export';

const order = (s: StepId) => STEPS.findIndex((x) => x.id === s);

function ProjectPage({ id, step }: { id: string; step: StepId | null }) {
  const { project, error, reload } = useProject(id);
  if (error) {
    return (
      <PageShell>
        <main className="home">
          <p className="err-text">{error}. <a href="#/projects">К списку программ</a></p>
        </main>
      </PageShell>
    );
  }
  if (!project) {
    return (
      <PageShell>
        <main className="home">
          <p className="t-secondary">Загрузка…</p>
        </main>
      </PageShell>
    );
  }

  const view = step && order(step) <= order(project.stage) ? step : project.stage;
  const screen = screenOf(view);
  const past = (s: StepId) => order(project.stage) > order(s);

  return (
    <ProjectShell project={project} view={view}>
      {screen === 'clarify' && <ClarifyScreen key={project.id + project.stage} project={project} readOnly={past('clarify')} reload={() => void reload()} />}
      {screen === 'skeleton' && <SkeletonScreen key={project.id} project={project} readOnly={past('approve')} reload={() => void reload()} />}
      {screen === 'kit' && <KitScreen project={project} />}
      {screen === 'check' && project.report && <CheckScreen key={project.stage} project={project} readOnly={past('check')} reload={() => void reload()} />}
      {screen === 'export' && <ExportScreen project={project} />}
    </ProjectShell>
  );
}

export function App() {
  const route = useRoute();
  if (route.name === 'projects') return <Projects />;
  if (route.name === 'project') return <ProjectPage key={route.id} id={route.id} step={route.step} />;
  return <Home />;
}
