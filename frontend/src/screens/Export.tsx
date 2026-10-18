import { useState } from 'react';
import { api } from '../api';
import type { ExportFormat } from '../api';
import type { Project } from '../domain/types';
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
      setMsg(f.stub ? `Скачана заглушка «${f.filename}»: сборка формата появится вместе с бэкендом.` : `Скачан файл «${f.filename}».`);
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
        <div className="card">
          <h2 className="t-title">Расход на проект</h2>
          <dl className="usage">
            <div>
              <dt>Токенов на вход</dt>
              <dd>{project.usage.tokensIn.toLocaleString('ru-RU')}</dd>
            </div>
            <div>
              <dt>Токенов на выход</dt>
              <dd>{project.usage.tokensOut.toLocaleString('ru-RU')}</dd>
            </div>
            <div>
              <dt>Стоимость</dt>
              <dd>{project.usage.rub.toLocaleString('ru-RU', { minimumFractionDigits: 2 })} ₽</dd>
            </div>
          </dl>
          <p className="t-caption t-muted">
            {api.demo ? 'Оценка заглушки по ценам GigaChat-3-Pro; настоящий расход считает бэкенд.' : 'Расход считает бэкенд по тарифам шлюза Cloud.ru.'}
          </p>
          <Button variant="primary" block disabled={busy === 'zip' || !api.formats.includes('zip') || api.demo} onClick={() => download({ key: 'zip', id: 'zip', ext: '.zip', title: 'Архив', note: '' })}
            title={api.demo ? 'В демонстрационном режиме архив не собирается' : undefined}>
            Скачать всё архивом
          </Button>
        </div>
      </aside>
    </div>
  );
}
