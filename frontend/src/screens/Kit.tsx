import { useEffect, useState } from 'react';
import { api, demo, DEMO } from '../api';
import type { KitModule, ModuleLectures, Project, Provenance } from '../domain/types';
import { saveBlob } from '../ui/download';
import { AutoCheckBanner, Badge, Button, Note, TrustBadge } from '../ui/kit';
import { Icon } from '../ui/Icon';
import { SlideDeck } from '../ui/SlideDeck';
import { EditPartsCard } from './EditParts';
import { NavSlot, RunningPanel } from './Layout';
import { plural } from '../domain/plural';

function lecturesPart(project: Project): { title: string; note: string; done: boolean } {
  const modules = (project.skeleton?.modules ?? []).filter(hasLectures);
  const ready = modules.filter((m) => project.lectures?.[m.id]?.status === 'done').length;
  const title = 'Планы лекций и слайды';
  const note = DEMO
    ? `Есть для ${ready} из ${modules.length} модулей`
    : modules.length === 0
      ? 'В каркасе нет лекционных часов'
      : ready === 0
        ? 'Не созданы: создайте их ниже'
        : `Готовы для ${ready} из ${modules.length} модулей, остальные по кнопке ниже`;
  return { title, note, done: ready > 0 };
}

const hasLectures = (m: { topics: { hours: { lec: number } }[] }) => m.topics.some((t) => t.hours.lec > 0);

function LecturesCard({ project, reload }: { project: Project; reload: () => void }) {
  const modules = (project.skeleton?.modules ?? []).filter(hasLectures);
  const states = project.lectures ?? {};
  const signature = modules.map((m) => `${m.id}:${states[m.id]?.status ?? ''}`).join('|');
  const [plans, setPlans] = useState<ModuleLectures[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const canCreate = !DEMO && (project.stage === 'check' || project.stage === 'export') && !project.running;

  useEffect(() => {
    if (!Object.values(states).some((s) => s.status === 'done')) return;
    let alive = true;
    api
      .getLectures(project.id)
      .then((r) => alive && setPlans(r))
      .catch(() => alive && setPlans([]));
    return () => {
      alive = false;
    };
    // обновляем, когда меняется набор готовых модулей
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [project.id, signature]);

  const create = async (moduleId: string) => {
    setBusy(moduleId);
    setMsg(null);
    try {
      await api.createLectures(project.id, moduleId);
      reload();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : 'Не удалось запустить создание лекций.');
    }
    setBusy(null);
  };

  const download = async (moduleId: string) => {
    setBusy(moduleId);
    setMsg(null);
    try {
      const f = await api.exportFile(project.id, 'pptx', moduleId);
      saveBlob(f.filename, f.blob);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : 'Не удалось скачать файл.');
    }
    setBusy(null);
  };

  if (modules.length === 0) {
    return (
      <div className="card">
        <h2 className="t-title">Лекции и слайды</h2>
        <p className="t-secondary">В каркасе нет тем с лекционными часами, планы лекций не нужны.</p>
      </div>
    );
  }
  return (
    <div className="card">
      <h2 className="t-title">Лекции и слайды</h2>
      <p className="t-caption t-secondary">
        {DEMO
          ? 'Планы и слайды есть для первого модуля: его агент делает вместе с комплектом. Для остальных нужна модель, в демо она не вызывается.'
          : 'План и слайды создаются по одному модулю. Первый модуль агент делает вместе с комплектом, остальные по кнопке.'}{' '}
        Содержание составлено ИИ: перед занятием его проверяет методист.
      </p>
      <ul className="rows">
        {modules.map((m) => {
          const st = states[m.id];
          const plan = plans.find((p) => p.moduleId === m.id);
          return (
            <li key={m.id} className="rows__item rows__item--soft rows__item--stack">
              <div className="rows__line">
                <span className="rows__text">
                  <span className="t-strong">{m.title}</span>
                  <span className="t-caption t-secondary">
                    {st?.status === 'running' && (st.queued ? 'В очереди: другой комплект уже собирается' : 'Агент составляет планы лекций и слайды…')}
                    {st?.status === 'done' && `${st.topics} ${plural(st.topics ?? 0, 'лекция', 'лекции', 'лекций')}${st.slides === undefined ? '' : `, ${st.slides} ${plural(st.slides, 'слайд', 'слайда', 'слайдов')}`}${st.ok ? '' : `. Есть замечания проверки: ${st.error}`}`}
                    {st?.status === 'error' && `Не создано: ${st.error}`}
                    {!st && 'Не создано'}
                  </span>
                </span>
                {st?.status === 'running' ? (
                  <Badge state="running">{st.queued ? 'В очереди' : 'Создаются'}</Badge>
                ) : st?.status === 'done' ? (
                  <Badge state={st.ok ? 'done' : 'decision'} attention>{st.ok ? 'Готово' : 'Проверьте'}</Badge>
                ) : (
                  <Badge state={st ? 'error' : 'pending'}>{st ? 'Ошибка' : 'Нет'}</Badge>
                )}
              </div>
              <div className="rows__actions">
                {st?.status === 'done' && (
                  <Button disabled={busy === m.id} onClick={() => download(m.id)} aria-label={`Скачать слайды: ${m.title}`}>
                    Скачать .pptx
                  </Button>
                )}
                {st?.status !== 'running' && !(DEMO && st?.status === 'done') && (
                  <Button disabled={!canCreate || busy === m.id} onClick={() => create(m.id)} aria-label={`${st ? 'Создать заново' : 'Создать'}: ${m.title}`}>
                    {st?.status === 'done' ? 'Создать заново' : st ? 'Повторить' : 'Создать'}
                  </Button>
                )}
              </div>
              {plan && plan.lectures.length > 0 && (
                <details className="lecplan more">
                  <summary>
                    <Icon name="ChevronDown" />
                    План лекций по темам
                  </summary>
                  {plan.lectures.map((l) => (
                    <div key={l.topicId} className="lecplan__topic">
                      <p className="t-strong">
                        {l.title} <span className="t-caption t-secondary">({l.minutes} мин{l.slides.length > 0 && `, слайдов ${l.slides.length}`})</span>
                      </p>
                      <ol className="lecplan__stages">
                        {l.plan.map((s) => (
                          <li key={s.stage}>
                            <span className="t-strong">{s.stage}</span> <span className="t-caption t-secondary">{s.minutes} мин.</span> {s.content}
                          </li>
                        ))}
                      </ol>
                    </div>
                  ))}
                </details>
              )}
              {plan && plan.lectures.some((l) => l.slides.length > 0) && (
                <details className="lecplan more">
                  <summary>
                    <Icon name="ChevronDown" />
                    Слайды по темам
                  </summary>
                  {plan.lectures.map((l) => (
                    <div key={l.topicId} className="lecplan__topic">
                      <p className="t-strong">{l.title}</p>
                      <SlideDeck slides={l.slides} />
                    </div>
                  ))}
                </details>
              )}
            </li>
          );
        })}
      </ul>
      <div aria-live="polite">{msg && <Note kind="err" title="Не получилось">{msg}</Note>}</div>
    </div>
  );
}

/** Модули, которые агент не смог создать: в демо это видно прямо на экране комплекта. */
function FailedModules({ project }: { project: Project }) {
  const [failed, setFailed] = useState<KitModule[]>([]);
  useEffect(() => {
    void api.getKit(project.id).then((k) => setFailed(k?.modules.filter((m) => m.errors?.length) ?? []));
  }, [project.id]);
  return failed.map((m) => (
    <Note key={m.moduleId} kind="err" title={`Без тестов и заданий: ${project.skeleton?.modules.find((x) => x.id === m.moduleId)?.title}`}>
      <p>{m.errors!.join(' ')}</p>
      <p>В демо переделать нельзя: нужна модель.</p>
    </Note>
  ));
}

export function KitScreen({ project, reload }: { project: Project; reload: () => void }) {
  if (project.stage === 'kit') {
    return (
      <RunningPanel
        title="Комплект"
        project={project}
        queued={project.queued}
        lines={['Тестовые вопросы с ключами', 'Задания семинаров с критериями', 'Второй проход: проверка ключей']}
      />
    );
  }
  const modules = project.skeleton?.modules.length ?? 0;
  const topics = project.skeleton?.modules.reduce((s, m) => s + m.topics.length, 0) ?? 0;
  const checklist = project.report?.fullReport?.checklist ?? [];
  const summary = (checklist.find((i) => i.number === 3)?.details.summary ?? null) as
    | { questions: number; tasks: number; quarantined: number; keyDoubts: number; attestationCriteria?: boolean; finalTest?: { size: number; requested: number } | null }
    | null;
  const extras = (checklist.find((i) => i.number === 3)?.details.extras ?? { workprograms: 0, literature: false }) as {
    workprograms: number;
    literature: boolean;
    errors?: { part: string; message: string }[];
  };
  const auto = project.report?.fullReport?.summary;
  if (summary) {
    const real = [
      { title: 'Тесты с ключами', note: `${summary.questions} ${plural(summary.questions, 'вопрос', 'вопроса', 'вопросов')}, каждый привязан к результату обучения`, done: true, trust: (summary.keyDoubts > 0 ? 'model' : 'model_reviewed') as Provenance },
      { title: 'Задания семинаров с критериями', note: `${summary.tasks} ${plural(summary.tasks, 'задание', 'задания', 'заданий')}, баллы критериев в сумме 100`, done: true, trust: 'model' as Provenance },
      ...(summary.finalTest
        ? [{ title: 'Итоговый тест', note: `${summary.finalTest.size} ${plural(summary.finalTest.size, 'вопрос', 'вопроса', 'вопросов')} из ${summary.finalTest.requested} запрошенных, собраны из проверенных`, done: summary.finalTest.size > 0, trust: 'code' as Provenance }]
        : []),
      { title: 'Критерии итоговой аттестации', note: summary.attestationCriteria ? 'Баллы критериев в сумме 100, порог зачёта задаёт методист' : 'Не сформированы, составьте их сами', done: !!summary.attestationCriteria, trust: summary.attestationCriteria ? ('model' as Provenance) : undefined },
      extras.workprograms > 0
        ? { title: 'Рабочие программы модулей', note: `Составлены для модулей: ${extras.workprograms}. Часы и оценочные средства подставлены кодом`, done: true, trust: 'model' as Provenance }
        : { title: 'Рабочие программы модулей', note: 'Не составлены: повторите шаг или заполните сами', done: false, trust: undefined },
      { ...lecturesPart(project), trust: 'model' as Provenance },
      extras.literature
        ? { title: 'Литература', note: 'Ссылки проверены на открытие, книги «не подтверждён»: проверьте издания', done: true, trust: 'model' as Provenance }
        : { title: 'Литература', note: 'Не подобрана, раздел помечен для методиста', done: false, trust: undefined },
    ];
    return (
      <div className="work__grid">
      <section className="col">
        <NavSlot />
        <div className="head">
          <h1 className="t-h2">Комплект</h1>
          <Badge state="done">Готово</Badge>
        </div>
        {demo && <FailedModules project={project} />}
        {(extras.errors ?? []).map((e) => (
          <Note key={e.part} kind="err" title="Часть комплекта не собрана">
            {e.message}
          </Note>
        ))}
        <p className="t-secondary">
          Тесты и задания созданы по утверждённому каркасу.
          {summary.quarantined > 0 && ` Вопросов, выведенных из комплекта из-за сомнения в ключе: ${summary.quarantined}.`}
          {summary.keyDoubts > 0 && ` Вопросов с сомнением в ключе: ${summary.keyDoubts}.`} Ключи составлены ИИ, их подтверждает методист.
        </p>
        <div className="card" id="kit-parts">
          <div className="card__head">
            <h2 className="t-title">Части комплекта</h2>
            <Badge state={real.every((p) => p.done) ? 'done' : 'pending'}>
              {real.filter((p) => p.done).length} из {real.length} создано
            </Badge>
          </div>
          <ul className="rows">
            {real.map((p) => (
              <li key={p.title} className="rows__item rows__item--soft rows__item--part">
                <Icon name={p.done ? 'Done' : 'ClockCircleOutline'} />
                <span className="rows__text">
                  <span className="t-strong">{p.title}</span>
                  <span className="t-caption t-secondary">{p.note}</span>
                  <TrustBadge provenance={p.trust} />
                </span>
              </li>
            ))}
          </ul>
        </div>
        <LecturesCard project={project} reload={reload} />
        <EditPartsCard project={project} reload={reload} />
      </section>
      <aside className="aside">
        {auto && <AutoCheckBanner total={auto.total} failed={auto.total - auto.ok} targetId="kit-parts" />}
      </aside>
      </div>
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
      <NavSlot />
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
