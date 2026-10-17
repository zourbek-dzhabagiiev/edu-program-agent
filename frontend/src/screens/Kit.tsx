import { api } from '../api';
import type { Project } from '../domain/types';
import { Badge } from '../ui/kit';
import { RunningPanel } from './Layout';

export function KitScreen({ project }: { project: Project }) {
  if (project.stage === 'kit') {
    return (
      <RunningPanel
        title="Комплект"
        lines={
          api.demo
            ? ['Рабочие программы модулей', 'Тесты с ключами', 'Задания семинаров с критериями', 'Планы лекций и литература']
            : ['Тестовые вопросы с ключами', 'Задания семинаров с критериями', 'Второй проход: проверка ключей']
        }
      />
    );
  }
  const modules = project.skeleton?.modules.length ?? 0;
  const topics = project.skeleton?.modules.reduce((s, m) => s + m.topics.length, 0) ?? 0;
  const checklist = project.report?.fullReport?.checklist ?? [];
  const summary = (checklist.find((i) => i.number === 3)?.details.summary ?? null) as
    | { questions: number; tasks: number; quarantined: number; keyDoubts: number; attestationCriteria?: boolean; finalTest?: { size: number; requested: number } | null }
    | null;
  if (!api.demo && summary) {
    const real = [
      { title: 'Тесты с ключами', note: `${summary.questions} вопросов, каждый привязан к результату обучения`, done: true },
      { title: 'Задания семинаров с критериями', note: `${summary.tasks} заданий, баллы критериев в сумме 100`, done: true },
      ...(summary.finalTest
        ? [{ title: 'Итоговый тест', note: `${summary.finalTest.size} вопросов из ${summary.finalTest.requested} запрошенных, собраны из проверенных`, done: summary.finalTest.size > 0 }]
        : []),
      { title: 'Критерии итоговой аттестации', note: summary.attestationCriteria ? 'Баллы критериев в сумме 100, порог зачёта задаёт методист' : 'Не сформированы, составьте их сами', done: !!summary.attestationCriteria },
      { title: 'Рабочие программы модулей', note: 'В этой версии не создаются', done: false },
      { title: 'Планы лекций и слайды', note: 'В этой версии не создаются', done: false },
      { title: 'Литература', note: 'Агент её не подбирает, раздел помечен для методиста', done: false },
    ];
    return (
      <section className="col col--narrow">
        <div className="head">
          <h1 className="t-h2">Комплект</h1>
          <Badge state="done">Готово</Badge>
        </div>
        <p className="t-secondary">
          Тесты и задания созданы по утверждённому каркасу.
          {summary.quarantined > 0 && ` Вопросов, выведенных из комплекта из-за сомнения в ключе: ${summary.quarantined}.`}
          {summary.keyDoubts > 0 && ` Вопросов с сомнением в ключе: ${summary.keyDoubts}.`} Ключи составлены ИИ, их подтверждает методист.
        </p>
        <div className="card">
          <h2 className="t-title">Части комплекта</h2>
          <ul className="rows">
            {real.map((p) => (
              <li key={p.title} className="rows__item">
                <span className="rows__text">
                  <span className="t-strong">{p.title}</span>
                  <span className="t-caption t-secondary">{p.note}</span>
                </span>
                <Badge state={p.done ? 'done' : 'pending'}>{p.done ? 'Создано' : 'Не создаётся'}</Badge>
              </li>
            ))}
          </ul>
        </div>
      </section>
    );
  }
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
