import { NavSlot } from './Layout';
import { useEffect, useState } from 'react';
import { api, demo, DEMO } from '../api';
import type { ExportFormat } from '../api';
import { exportCheck } from '../domain/exportCheck';
import { formatDuration, formatMinutes, formatNumber, qualityRows, savedRange } from '../domain/metrics';
import type { Metrics, Project } from '../domain/types';
import { TEMPLATE_NAMES } from '../domain/types';
import { saveBlob } from '../ui/download';
import { Badge, Button, Note } from '../ui/kit';
import { Icon } from '../ui/Icon';

const LMS: { id: ExportFormat; label: string }[] = [
  { id: 'gift', label: 'GIFT' },
  { id: 'moodle-xml', label: 'Moodle XML' },
  { id: 'csv', label: 'CSV' },
];

interface Row {
  key: string;
  id: ExportFormat;
  ext: string;
  title: string;
  note: string;
  module?: string;
  disabled?: boolean;
  /** Несколько кнопок формата в одной строке (тесты для LMS). */
  group?: { id: ExportFormat; label: string }[];
}

/** Слайды выгружаются по одному модулю: строка на каждый готовый модуль или одна неактивная, если лекций ещё нет. */
function exportRows(project: Project): Row[] {
  const modules = project.skeleton?.modules ?? [];
  const ready = modules.filter((m) => project.lectures?.[m.id]?.status === 'done');
  const slides: Row[] = ready.length && !DEMO
    ? ready.map((m) => ({ key: `pptx-${m.id}`, id: 'pptx', ext: '.pptx', title: 'Слайды', note: `${m.title}. Содержание составлено ИИ, проверьте его перед занятием.`, module: m.id }))
    : [{ key: 'pptx', id: 'pptx', ext: '.pptx', title: 'Слайды', note: DEMO ? 'Слайды этого прогона не сохранились, в демо скачать их нельзя.' : 'Лекции ещё не созданы: создайте их на шаге «Комплект».', disabled: true }];
  return [
    { key: 'docx', id: 'docx', ext: '.docx', title: 'Программа', note: `По шаблону программы (${TEMPLATE_NAMES[project.template ?? 'dpp_pk']}). Реквизиты, ФИО и подписи пустые.` },
    ...slides,
    { key: 'lms', id: 'gift', ext: 'LMS', title: 'Тесты для LMS', note: 'Вопросы с ключами и привязкой к результатам, один набор в трёх форматах.', group: LMS },
    { key: 'json', id: 'json', ext: '.json', title: 'Данные проекта', note: DEMO ? 'Запрос, каркас, комплект, планы лекций и карта компетенций.' : 'Каркас, комплект, отчёт самопроверки, расход токенов.' },
  ];
}

export function ExportScreen({ project }: { project: Project }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const sources = project.report?.sources ?? [];
  const unresolved = sources.filter((s) => s.status !== 'confirmed' && (!s.decision || s.decision === 'keep')).length;
  const excluded = sources.filter((s) => s.decision === 'exclude').length;
  const check = exportCheck(project);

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

  const fileButton = (row: Row, id: ExportFormat, label: string) =>
    api.formats.includes(id) && !row.disabled ? (
      <Button key={id} disabled={busy === row.key} onClick={() => download({ ...row, id })} aria-label={`Скачать: ${row.title}${row.group ? `, ${label}` : ''}`}>
        {row.group ? label : 'Скачать'}
      </Button>
    ) : (
      <Button key={id} disabled title={DEMO ? 'В демо этого файла нет' : row.disabled ? 'Сначала создайте лекции' : 'В этой версии не создаётся'} aria-label={`${row.title}: ${DEMO ? 'в демо нет' : row.disabled ? 'ещё не создан' : 'не создаётся'}`}>
        {row.group ? label : DEMO ? 'В демо нет' : row.disabled ? 'Не создан' : 'Не создаётся'}
      </Button>
    );

  return (
    <div className="work__grid">
      <section className="col">
        <NavSlot />
        <div className="head">
          <h1 className="t-h2">Выгрузка</h1>
          <Badge state="done">Комплект готов</Badge>
        </div>
        <p className="t-secondary">
          Документ для методиста, {!DEMO && 'слайды, '}тесты для системы обучения и все данные проекта. Неподтверждённые источники помечены в
          файлах.
        </p>
        <div className="card">
          <h2 className="t-title">Форматы выгрузки</h2>
          <ul className="rows">
            {exportRows(project).map((f) => (
              <li key={f.key} className="rows__item rows__item--soft rows__item--export">
                <span className="ext">{f.ext}</span>
                <span className="rows__text">
                  <span className="t-strong">{f.title}</span>
                  <span className="t-caption t-secondary">{f.note}</span>
                </span>
                <span className="rows__actions">{(f.group ?? [{ id: f.id, label: '' }]).map((g) => fileButton(f, g.id, g.label))}</span>
              </li>
            ))}
          </ul>
          <div aria-live="polite">{msg && <p className="t-caption t-secondary">{msg}</p>}</div>
        </div>
      </section>

      <aside className="aside aside--export">
        <div className="card aside__zip">
          <Button variant="primary" block disabled={busy === 'zip' || !api.formats.includes('zip')} onClick={() => download({ key: 'zip', id: 'zip', ext: '.zip', title: 'Архив', note: '' })}>
            Скачать всё архивом
          </Button>
          {DEMO && <p className="t-caption t-muted">В демо архива нет: скачайте файлы по одному.</p>}
        </div>
        <div className="aside__notes">
        <h2 className="t-title">Перед выгрузкой</h2>
        {DEMO && <Note title="Файлы записаны при прогоне агента">Ваши правки каркаса и решения по источникам в них не попадают.</Note>}
        {check === 'passed' && (
          <Note kind="ok" title="Проверка пройдена">
            Часы сходятся, результаты покрыты, реквизиты пустые.
          </Note>
        )}
        {check === 'remarks' && (
          <Note kind="warn" title="В отчёте самопроверки есть замечания">
            Прочитайте их на шаге «Проверка» до использования файлов.
          </Note>
        )}
        {check === 'accepted' && (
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
        </div>
        {demo ? <DemoSummary totals={demo.totals} /> : <ProjectSummary project={project} />}
      </aside>
    </div>
  );
}

function DemoSummary({ totals }: { totals: { minutes: number; rub: number; tokens: number } }) {
  return (
    <div className="card summary">
      <h2 className="t-title">Расход прогона</h2>
      <dl className="metrics">
        <div>
          <dt>Время агента</dt>
          <dd>{formatMinutes(totals.minutes)}</dd>
        </div>
        <div>
          <dt>Стоимость генерации</dt>
          <dd>{totals.rub.toLocaleString('ru-RU', { minimumFractionDigits: 2 })} ₽</dd>
        </div>
        <div>
          <dt>Токены</dt>
          <dd>{totals.tokens.toLocaleString('ru-RU')}</dd>
        </div>
      </dl>
      <p className="t-caption t-muted">Разбивка по шагам не сохранилась.</p>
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
      <div className="card summary">
        <h2 className="t-title">Итоги проекта</h2>
        <p className="t-caption t-secondary">{failed ? 'Итоги не удалось загрузить. Расход: ' + project.usage.rub.toLocaleString('ru-RU', { minimumFractionDigits: 2 }) + ' ₽.' : 'Считаем итоги…'}</p>
      </div>
    );
  }
  const g = metrics.generation;
  const rub = (n: number) => `${n.toLocaleString('ru-RU', { minimumFractionDigits: 2 })} ₽`;
  const mine = metrics.methodist.skeletonMinutes === null || metrics.methodist.kitMinutes === null ? null : metrics.methodist.skeletonMinutes + metrics.methodist.kitMinutes;
  return (
    <div className="card summary">
      <h2 className="t-title">Итоги проекта</h2>
      <div className="saving">
        <p className="t-muted">Оценка эффекта</p>
        <p className="saving__value">Экономия {savedRange(metrics.effect)}</p>
        <p className="t-caption t-secondary">
          Вручную {formatNumber(metrics.effect.manualHoursMin)}–{formatNumber(metrics.effect.manualHoursMax)} ч, с агентом {formatNumber(metrics.effect.agentHours)} ч
        </p>
        <p className="t-caption t-muted">{metrics.effect.basis}</p>
      </div>
      <div className="tiles">
        <div className="tiles__row">
          <div className="tile">
            <span className="t-muted">Агент</span>
            <span className="t-strong">{formatDuration(g.seconds)}</span>
          </div>
          <div className="tile">
            <span className="t-muted">Вы</span>
            <span className="t-strong">{formatMinutes(mine)}</span>
          </div>
        </div>
        <div className="tile">
          <span className="t-muted">Стоимость</span>
          <span className="t-strong">{rub(g.rub)}</span>
        </div>
      </div>
      <h3 className="t-strong">Качество черновика</h3>
      <dl className="metrics">
        {qualityRows(metrics.quality).map((r) => (
          <div key={r.label}>
            <dt>{r.label}</dt>
            <dd>{r.value}</dd>
          </div>
        ))}
      </dl>
      <details className="more">
        <summary>
          <Icon name="ChevronDown" />
          Расход по шагам и токены
        </summary>
        <dl className="metrics">
          <div>
            <dt>Токены (вход / выход)</dt>
            <dd>
              {g.tokensIn.toLocaleString('ru-RU')} / {g.tokensOut.toLocaleString('ru-RU')}
            </dd>
          </div>
        </dl>
        {g.steps.length > 0 && (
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
        )}
      </details>
    </div>
  );
}
