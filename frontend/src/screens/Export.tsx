import { useEffect, useState } from 'react';
import { api } from '../api';
import type { ExportFormat } from '../api';
import { formatDuration, formatMinutes, formatNumber, qualityRows, savedRange } from '../domain/metrics';
import type { Metrics, Project } from '../domain/types';
import { TEMPLATE_NAMES } from '../domain/types';
import { saveBlob } from '../ui/download';
import { Badge, Button, Note } from '../ui/kit';

const FORMATS: { id: ExportFormat; ext: string; title: (p: Project) => string; note: (p: Project) => string }[] = [
  { id: 'docx', ext: '.docx', title: () => 'Программа', note: (p) => `По шаблону АЦР (${TEMPLATE_NAMES[p.template ?? 'dpp_pk']}). Реквизиты, ФИО и подписи пустые.` },
  { id: 'gift', ext: '.gift', title: () => 'Тесты для LMS: GIFT', note: () => 'Вопросы с ключами и привязкой к результатам.' },
  { id: 'moodle-xml', ext: '.xml', title: () => 'Тесты для LMS: Moodle XML', note: () => 'Тот же набор вопросов в формате Moodle.' },
  { id: 'csv', ext: '.csv', title: () => 'Тесты для LMS: таблица', note: () => 'Тот же набор вопросов в таблице.' },
  { id: 'json', ext: '.json', title: () => 'Данные проекта', note: () => 'Каркас, комплект, отчёт самопроверки, расход токенов.' },
];

interface Row {
  key: string;
  id: ExportFormat;
  ext: string;
  title: string;
  note: string;
  module?: string;
  disabled?: boolean;
}

/** Слайды выгружаются по одному модулю: строка на каждый готовый модуль или одна неактивная, если лекций ещё нет. */
function exportRows(project: Project): Row[] {
  const modules = project.skeleton?.modules ?? [];
  const ready = modules.filter((m) => project.lectures?.[m.id]?.status === 'done');
  const slides: Row[] = ready.length
    ? ready.map((m) => ({ key: `pptx-${m.id}`, id: 'pptx', ext: '.pptx', title: 'Слайды', note: `${m.title}. Содержание составлено ИИ, проверьте его перед занятием.`, module: m.id }))
    : [{ key: 'pptx', id: 'pptx', ext: '.pptx', title: 'Слайды', note: 'Лекции ещё не созданы: создайте их на шаге «Комплект».', disabled: true }];
  const base: Row[] = FORMATS.map((f) => ({ key: f.id, id: f.id, ext: f.ext, title: f.title(project), note: f.note(project) }));
  return [base[0], ...slides, ...base.slice(1)];
}

export function ExportScreen({ project }: { project: Project }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const sources = project.report?.sources ?? [];
  const unresolved = sources.filter((s) => s.status !== 'confirmed' && (!s.decision || s.decision === 'keep')).length;
  const excluded = sources.filter((s) => s.decision === 'exclude').length;

  const download = async (row: Row) => {
    setBusy(row.key);
    setMsg(null);
    try {
      const f = await api.exportFile(project.id, row.id, row.module);
      saveBlob(f.filename, f.blob);
      setMsg(`Скачан файл «${f.filename}».`);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : 'Не удалось скачать файл.');
    }
    setBusy(null);
  };

  return (
    <div className="work__grid">
      <section className="col">
        <div className="head">
          <h1 className="t-h2">Выгрузка</h1>
          <Badge state="done">Комплект готов</Badge>
        </div>
        <p className="t-secondary">
          Документ для методиста, слайды, тесты для системы обучения и все данные проекта. Неподтверждённые источники помечены в файлах.
        </p>
        <div className="card">
          <h2 className="t-title">Форматы выгрузки</h2>
          <ul className="rows">
            {exportRows(project).map((f) => (
              <li key={f.key} className="rows__item rows__item--soft">
                <span className="ext">{f.ext}</span>
                <span className="rows__text">
                  <span className="t-strong">{f.title}</span>
                  <span className="t-caption t-secondary">{f.note}</span>
                </span>
                {api.formats.includes(f.id) && !f.disabled ? (
                  <Button disabled={busy === f.key} onClick={() => download(f)} aria-label={`Скачать: ${f.title}`}>
                    Скачать
                  </Button>
                ) : (
                  <Button disabled title={f.disabled ? 'Сначала создайте лекции' : 'В этой версии не создаётся'} aria-label={`${f.title}: ${f.disabled ? 'ещё не создан' : 'не создаётся'}`}>
                    {f.disabled ? 'Не создан' : 'Не создаётся'}
                  </Button>
                )}
              </li>
            ))}
          </ul>
          <div aria-live="polite">{msg && <p className="t-caption t-secondary">{msg}</p>}</div>
        </div>
      </section>

      <aside className="aside">
        <h2 className="t-title">Перед выгрузкой</h2>
        {project.knownIssues.length === 0 ? (
          <Note kind="ok" title="Проверка пройдена">
            Часы сходятся, результаты покрыты, реквизиты пустые.
          </Note>
        ) : (
          <Note kind="err" title="Каркас утверждён с ошибками">
            {project.knownIssues.map((i, k) => (
              <p key={k}>{i.message}</p>
            ))}
          </Note>
        )}
        {unresolved > 0 && (
          <Note title={`В документе помечено «не подтверждён»: ${unresolved}`}>
            Эти источники выделены в программе. Сверьте их до использования: без проверки их нельзя считать существующими.
          </Note>
        )}
        {excluded > 0 && <Note title={`Убрано из литературы: ${excluded}`}>Решение принято вами на самопроверке.</Note>}
        <ProjectSummary project={project} />
        <div className="card">
          <Button variant="primary" block disabled={busy === 'zip' || !api.formats.includes('zip')} onClick={() => download({ key: 'zip', id: 'zip', ext: '.zip', title: 'Архив', note: '' })}>
            Скачать всё архивом
          </Button>
        </div>
      </aside>
    </div>
  );
}

function ProjectSummary({ project }: { project: Project }) {
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let alive = true;
    api
      .getMetrics(project.id)
      .then((m) => alive && setMetrics(m))
      .catch(() => alive && setFailed(true));
    return () => {
      alive = false;
    };
  }, [project.id]);

  if (!metrics) {
    return (
      <div className="card">
        <h2 className="t-title">Итоги проекта</h2>
        <p className="t-caption t-secondary">{failed ? 'Итоги не удалось загрузить. Расход: ' + project.usage.rub.toLocaleString('ru-RU', { minimumFractionDigits: 2 }) + ' ₽.' : 'Считаем итоги…'}</p>
      </div>
    );
  }
  const g = metrics.generation;
  return (
    <div className="card">
      <h2 className="t-title">Итоги проекта</h2>
      <h3 className="t-strong">Время и стоимость</h3>
      <dl className="usage">
        <div>
          <dt>Агент работал</dt>
          <dd>{formatDuration(g.seconds)}</dd>
        </div>
        <div>
          <dt>Ваша проверка</dt>
          <dd>{formatMinutes(metrics.methodist.skeletonMinutes === null || metrics.methodist.kitMinutes === null ? null : metrics.methodist.skeletonMinutes + metrics.methodist.kitMinutes)}</dd>
        </div>
        <div>
          <dt>Токены (вход / выход)</dt>
          <dd>
            {g.tokensIn.toLocaleString('ru-RU')} / {g.tokensOut.toLocaleString('ru-RU')}
          </dd>
        </div>
        <div>
          <dt>Стоимость</dt>
          <dd>{g.rub.toLocaleString('ru-RU', { minimumFractionDigits: 2 })} ₽</dd>
        </div>
      </dl>
      {g.steps.length > 0 && (
        <details>
          <summary className="t-caption">По шагам</summary>
          <table className="steps-table t-caption">
            <thead>
              <tr>
                <th>Шаг</th>
                <th>Время</th>
                <th>Токены</th>
                <th>₽</th>
              </tr>
            </thead>
            <tbody>
              {g.steps.map((s, i) => (
                <tr key={`${s.step}-${i}`}>
                  <td>{s.label}</td>
                  <td>{formatDuration(s.seconds)}</td>
                  <td>{(s.tokensIn + s.tokensOut).toLocaleString('ru-RU')}</td>
                  <td>{s.rub.toLocaleString('ru-RU', { minimumFractionDigits: 2 })}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
      <h3 className="t-strong">Качество черновика</h3>
      <dl className="usage">
        {qualityRows(metrics.quality).map((r) => (
          <div key={r.label}>
            <dt>{r.label}</dt>
            <dd>{r.value}</dd>
          </div>
        ))}
      </dl>
      <h3 className="t-strong">Оценка эффекта</h3>
      <p className="t-h2">Экономия {savedRange(metrics.effect)}</p>
      <p className="t-caption t-secondary">
        Вручную: {formatNumber(metrics.effect.manualHoursMin)}–{formatNumber(metrics.effect.manualHoursMax)} ч, с агентом: {formatNumber(metrics.effect.agentHours)} ч.
      </p>
      <p className="t-caption t-muted">{metrics.effect.basis}</p>
    </div>
  );
}
