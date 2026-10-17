import type { Project } from '../domain/types';
import { Badge } from '../ui/kit';
import { RunningPanel } from './Layout';

export function KitScreen({ project }: { project: Project }) {
  if (project.stage === 'kit') {
    return (
      <RunningPanel
        title="Комплект"
        lines={['Рабочие программы модулей', 'Тесты с ключами', 'Задания семинаров с критериями', 'Планы лекций и литература']}
      />
    );
  }
  const modules = project.skeleton?.modules.length ?? 0;
  const topics = project.skeleton?.modules.reduce((s, m) => s + m.topics.length, 0) ?? 0;
  const parts = [
    { title: 'Рабочие программы модулей', note: `${modules} по числу модулей каркаса` },
    { title: 'Тесты с ключами', note: 'Каждый вопрос привязан к результату обучения' },
    { title: 'Задания семинаров с критериями', note: `Для ${topics} тем каркаса` },
    { title: 'Планы лекций и слайды', note: 'Слайды для одного модуля' },
    { title: 'Литература', note: 'Источники проверяются на шаге «Проверка»' },
  ];
  return (
    <section className="col col--narrow">
      <div className="head">
        <h1 className="t-h2">Комплект</h1>
        <Badge state="done">Готово</Badge>
      </div>
      <p className="t-secondary">Содержание создано по утверждённому каркасу. Что именно получилось, видно в отчёте и в выгрузке.</p>
      <div className="card">
        <h2 className="t-title">Части комплекта</h2>
        <ul className="rows">
          {parts.map((p) => (
            <li key={p.title} className="rows__item">
              <span className="rows__text">
                <span className="t-strong">{p.title}</span>
                <span className="t-caption t-secondary">{p.note}</span>
              </span>
              <Badge state="done">Создано</Badge>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
