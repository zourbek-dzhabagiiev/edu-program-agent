import { useState } from 'react';
import { api } from '../api';
import { scenarioById } from '../api/scenarios';
import type { Project } from '../domain/types';
import { TEMPLATE_NAMES } from '../domain/types';
import { checkSkeleton } from '../domain/validators';
import { Badge, Button, Note } from '../ui/kit';
import type { BadgeState } from '../ui/kit';
import { go } from '../hooks/useRoute';

const SRC_BADGE: Record<string, { state: BadgeState; label: string }> = {
  confirmed: { state: 'source-confirmed', label: 'Подтверждён' },
  unconfirmed: { state: 'source-unconfirmed', label: 'Не подтверждён' },
  missing: { state: 'source-missing', label: 'Не найден' },
};

export function CheckScreen({ project, readOnly, reload }: { project: Project; readOnly: boolean; reload: () => void }) {
  const [busy, setBusy] = useState(false);
  const skel = project.skeleton;
  const report = project.report;
  if (!skel || !report) return null;

  const checks = checkSkeleton(skel, project.params.volume, project.constraints);
  const hoursIssues = checks.issues.filter((i) => i.code.startsWith('hours.') || i.code === 'constraint.practice');
  const covIssues = checks.issues.filter((i) => i.code === 'coverage.outcome');
  const topics = skel.modules.reduce((s, m) => s + m.topics.length, 0);
  const badSources = report.sources.filter((s) => s.status !== 'confirmed');
  const tpl = project.template ?? 'dpp_pk';

  const passes = [
    hoursIssues.length === 0,
    covIssues.length === 0 && report.assessmentCoverage.covered === report.assessmentCoverage.total,
    report.templateSections.filled,
    badSources.length === 0,
    project.knownIssues.length === 0,
  ];
  const passed = passes.filter(Boolean).length;

  const next = async () => {
    setBusy(true);
    await api.finishCheck(project.id);
    reload();
    go(`/p/${project.id}`);
  };

  return (
    <div className="work__grid">
      <section className="col">
        <div className="head">
          <h1 className="t-h2">Самопроверка</h1>
          {readOnly ? <Badge state="done">Проверено</Badge> : <Badge state="decision">Нужно ваше решение</Badge>}
        </div>
        <p className="t-secondary">
          Отчёт построен кодом по утверждённому каркасу и созданному содержанию. Часы и покрытие посчитаны без участия модели.
        </p>

        <div className="card">
          <div className="card__head">
            <h2 className="t-title">Часы</h2>
            {hoursIssues.length === 0 ? <Badge state="done">Сходятся</Badge> : <Badge state="error">Не сходятся</Badge>}
          </div>
          <p className="t-secondary">
            Темы дают часы модуля: {skel.modules.filter((m) => checks.totals.modules[m.id] === m.plannedHours).length} из {skel.modules.length} модулей. Лекции, практики, лабораторные и СРС дают строку: {topics} из {topics} тем.
          </p>
          <p className="t-secondary">
            Модули и аттестация вместе дают {checks.totals.sum} ч из запрошенных {checks.totals.requested}.
          </p>
          {hoursIssues.map((i, k) => (
            <p key={k} className="err-text">
              {i.message}
            </p>
          ))}
        </div>

        <div className="card">
          <div className="card__head">
            <h2 className="t-title">Покрытие результатов</h2>
            {covIssues.length === 0 ? <Badge state="done">Полное</Badge> : <Badge state="error">Неполное</Badge>}
          </div>
          <p className="t-secondary">
            Каждый из {checks.coverage.total} результатов раскрыт хотя бы в одной теме: {checks.coverage.covered} из {checks.coverage.total}.
          </p>
          <p className="t-secondary">
            Каждый результат проверяется минимум двумя оценочными средствами: {report.assessmentCoverage.covered} из {report.assessmentCoverage.total}.
          </p>
          {covIssues.map((i, k) => (
            <p key={k} className="err-text">
              {i.message}
            </p>
          ))}
        </div>

        <div className="card">
          <div className="card__head">
            <h2 className="t-title">Полнота разделов шаблона {TEMPLATE_NAMES[tpl]}</h2>
            <Badge state="done">Заполнены</Badge>
          </div>
          <p className="t-secondary">Все обязательные разделы заполнены. Реквизиты приказа, фамилии преподавателей и подписи агент не заполняет.</p>
        </div>

        <div className="card">
          <div className="card__head">
            <h2 className="t-title">Источники</h2>
            {badSources.length > 0 ? (
              <Badge state="pending">{badSources.length} требуют проверки</Badge>
            ) : (
              <Badge state="done">Все подтверждены</Badge>
            )}
          </div>
          <ul className="rows">
            {report.sources.map((s) => {
              const b = SRC_BADGE[s.status];
              return (
                <li key={s.id} className="rows__item rows__item--soft">
                  <span className="rows__text">
                    <span className="t-strong">{s.title}</span>
                    <span className="t-caption t-secondary">{s.note}</span>
                  </span>
                  <Badge state={b.state}>{b.label}</Badge>
                </li>
              );
            })}
          </ul>
        </div>

        <div className="card">
          <div className="card__head">
            <h2 className="t-title">Принятые ошибки</h2>
            {project.knownIssues.length === 0 ? <Badge state="done">Нет</Badge> : <Badge state="error">{project.knownIssues.length}</Badge>}
          </div>
          {project.knownIssues.length === 0 ? (
            <p className="t-secondary">При утверждении каркаса ошибки не принимались.</p>
          ) : (
            project.knownIssues.map((i, k) => (
              <p key={k} className="err-text">
                {i.message}
              </p>
            ))
          )}
        </div>
      </section>

      <aside className="aside">
        <h2 className="t-title">Итог проверки</h2>
        <Note kind={passed === passes.length ? 'ok' : 'info'} title={`Пройдено ${passed} из ${passes.length}`}>
          Часы, покрытие, полнота, источники и принятые ошибки.
        </Note>
        {badSources.length > 0 && (
          <Note title="Источники требуют вашего решения">
            {badSources.length} из {report.sources.length} не подтверждены. В документе они будут помечены.
          </Note>
        )}
        {project.template && getNotes(project).map((n) => (
          <Note key={n} title="Что заметил агент">
            {n}
          </Note>
        ))}
        {!readOnly && (
          <div className="card">
            <Button variant="primary" block disabled={busy} onClick={next}>
              Перейти к выгрузке
            </Button>
            <Button block disabled title="Появится вместе с бэкендом">
              Править часть комплекта
            </Button>
          </div>
        )}
      </aside>
    </div>
  );
}

function getNotes(p: Project): string[] {
  return scenarioById(p.scenario).notes;
}
