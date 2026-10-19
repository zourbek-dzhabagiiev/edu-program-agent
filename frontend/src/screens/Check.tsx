import { Fragment, useState } from 'react';
import { api } from '../api';
import type { Project, SourceDecision } from '../domain/types';
import { PROVENANCE_LABELS, TEMPLATE_NAMES, pendingSources } from '../domain/types';
import type { Provenance } from '../domain/types';
import { checkSkeleton } from '../domain/validators';
import { AutoCheckBanner, Badge, Button, Note, TrustBadge } from '../ui/kit';
import type { BadgeState } from '../ui/kit';
import { go } from '../hooks/useRoute';

const SRC_BADGE: Record<string, { state: BadgeState; label: string }> = {
  confirmed: { state: 'source-confirmed', label: 'Подтверждён' },
  unconfirmed: { state: 'source-unconfirmed', label: 'Не подтверждён' },
  missing: { state: 'source-missing', label: 'Не найден' },
};

const DECISION_BADGE: Record<SourceDecision, { state: BadgeState; label: string }> = {
  verified: { state: 'source-confirmed', label: 'Проверен вами' },
  keep: { state: 'source-unconfirmed', label: 'Останется с пометкой' },
  exclude: { state: 'source-missing', label: 'Будет убран' },
};

const DECISION_ACTIONS: { id: SourceDecision; label: string; hint: string }[] = [
  { id: 'verified', label: 'Проверил сам', hint: 'Источник существует, пометка в документе не нужна' },
  { id: 'keep', label: 'Оставить с пометкой', hint: 'В документе будет стоять «не подтверждён»' },
  { id: 'exclude', label: 'Убрать', hint: 'Источник не попадёт в литературу программы' },
];

export function CheckScreen({ project, readOnly, reload }: { project: Project; readOnly: boolean; reload: () => void }) {
  const [busy, setBusy] = useState(false);
  const skel = project.skeleton;
  const report = project.report;
  if (!skel || !report) return null;

  const checks = checkSkeleton(skel, project.params.volume, project.constraints);
  const hoursIssues = checks.issues.filter((i) => i.code.startsWith('hours.') || i.code === 'constraint.practice');
  const covIssues = checks.issues.filter((i) => i.code === 'coverage.outcome');
  const topics = skel.modules.reduce((s, m) => s + m.topics.length, 0);
  const badSources = pendingSources(report.sources);
  const marked = report.sources.filter((s) => s.status !== 'confirmed' && s.decision === 'keep');
  const tpl = project.template ?? 'dpp_pk';
  const checklist = report.fullReport?.checklist ?? [];
  const sections = ((checklist.find((i) => i.number === 2)?.details.sections ?? []) as { number: string; title: string; status: string }[]);
  const sectionsFilled = sections.filter((s) => s.status === 'filled').length;
  const requirements = report.fullReport?.requirements ?? [];
  const originality = checklist.find((i) => i.number === 9);
  const copied = (originality?.details.flagged ?? []) as { id: string; share: number; status: string; fragments: string[] }[];
  const mentions = (checklist.find((i) => i.number === 4)?.details.mentions ?? []) as { id: string; fragment: string }[];
  const people = (checklist.find((i) => i.number === 5)?.details.found ?? []) as { id: string; fragment: string }[];
  const foreign = ((checklist.find((i) => i.number === 6)?.details.language as { flagged?: unknown[] } | undefined)?.flagged ?? []) as { id: string; sample: string }[];
  const textProblems = people.length + foreign.length;
  const testsSummary = (checklist.find((i) => i.number === 3)?.details.summary ?? null) as
    | { keyDoubts: number; quarantined: number; taskRemarks: number; unreviewedModules: string[] }
    | null;

  const passes = [
    hoursIssues.length === 0,
    covIssues.length === 0 && report.assessmentCoverage.covered === report.assessmentCoverage.total,
    report.templateSections.filled,
    badSources.length === 0 && marked.length === 0,
    project.knownIssues.length === 0,
  ];
  const passed = passes.filter(Boolean).length;
  const full = report.fullReport;
  const bannerTotal = full?.summary?.total ?? passes.length;
  const bannerFailed = full?.summary ? full.summary.total - full.summary.ok : passes.length - passed;
  const toConfirm = full?.toConfirm ?? [];

  const decide = async (sourceId: string, decision: SourceDecision | null) => {
    await api.setSourceDecision(project.id, sourceId, decision);
    reload();
  };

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
        <details className="legend">
          <summary>Что значат метки</summary>
          <ul>
            {(Object.keys(PROVENANCE_LABELS) as Provenance[]).map((k) => (
              <li key={k}>
                <TrustBadge provenance={k} />
              </li>
            ))}
          </ul>
        </details>

        <div className="card">
          <div className="card__head">
            <h2 className="t-title">Часы</h2>
            <TrustBadge provenance="code" />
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

        {report.competencyMap && report.competencyMap.competencies.length > 0 && (
          <div className="card">
            <div className="card__head">
              <h2 className="t-title">Карта компетенций</h2>
              <TrustBadge provenance="code" />
              <span className="t-caption t-muted">
                {report.competencyMap.summary.competencies} компетенций, {report.competencyMap.summary.outcomes} результатов
              </span>
            </div>
            <div className="cmap" role="table" aria-label="Карта компетенций">
              <div className="cmap__row cmap__head" role="row">
                <span className="t-caption t-muted">Компетенция / результат</span>
                <span className="t-caption t-muted">Темы</span>
                <span className="t-caption t-muted">Вопросы</span>
                <span className="t-caption t-muted">Задания</span>
                <span className="t-caption t-muted">Статус</span>
              </div>
              {report.competencyMap.competencies.map((c) => (
                <Fragment key={c.id}>
                  <div className="cmap__row cmap__comp" role="row">
                    <span>
                      {c.id}. {c.title}
                    </span>
                    {c.standard && (c.laborFunctionDetails ?? []).length > 0 && (
                      <span className="t-caption t-muted cmap__std">
                        Профстандарт {c.standard}{c.standardTitle ? ` «${c.standardTitle}»` : ''}, функции: {(c.laborFunctionDetails ?? []).map((f) => f.code).join(', ')}{' '}
                        <TrustBadge provenance={c.laborFunctionsSource === 'reference' ? 'reference' : 'registry'} />
                      </span>
                    )}
                  </div>
                  {c.outcomes.map((o) => (
                    <div key={o.id} className="cmap__row" role="row">
                      <span className="t-secondary">
                        {o.id}. {o.text}
                      </span>
                      <span>{o.topics.length}</span>
                      <span>{o.questions.length}</span>
                      <span>{o.tasks.length}</span>
                      <Badge state={o.status === 'ok' ? 'done' : o.status === 'error' ? 'error' : 'pending'} small>
                        {o.status === 'ok' ? 'Есть' : o.status === 'error' ? 'Пробел' : 'Ждёт комплект'}
                      </Badge>
                      {o.problems.length > 0 && <span className="err-text cmap__problems">{o.problems.join('; ')}</span>}
                    </div>
                  ))}
                </Fragment>
              ))}
            </div>
          </div>
        )}

        <div className="card">
          <div className="card__head">
            <h2 className="t-title">Покрытие результатов</h2>
            <TrustBadge provenance="code" />
            {covIssues.length === 0 && report.assessmentCoverage.covered === report.assessmentCoverage.total ? (
              <Badge state="done">Полное</Badge>
            ) : (
              <Badge state="error">Неполное</Badge>
            )}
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
          {testsSummary && (testsSummary.keyDoubts > 0 || testsSummary.quarantined > 0 || testsSummary.unreviewedModules.length > 0) && (
            <p className="t-secondary">
              Ключи составлены ИИ и проверены вторым проходом. Сомнений в ключах: {testsSummary.keyDoubts}, вопросов выведено из комплекта: {testsSummary.quarantined}, модулей без второго прохода: {testsSummary.unreviewedModules.length}. Проверьте их сами.
            </p>
          )}
          {testsSummary && testsSummary.taskRemarks > 0 && (
            <p className="t-secondary">Замечаний к условиям заданий: {testsSummary.taskRemarks}. Они указаны в документе.</p>
          )}
        </div>

        {originality && (
          <div className="card">
            <div className="card__head">
              <h2 className="t-title">Копирование материалов методиста</h2>
              {originality.status === 'ok' ? <Badge state="done">Не найдено</Badge> : <Badge state="error">Есть совпадения</Badge>}
            </div>
            <p className="t-secondary">{originality.message}</p>
            {copied.length > 0 && (
              <ul className="rows">
                {copied.map((c) => (
                  <li key={c.id} className="rows__item">
                    <p className={c.status === 'error' ? 'err-text' : 't-secondary'}>
                      {c.id}: совпадает {Math.round(c.share * 100)} %
                    </p>
                    {c.fragments.map((f, k) => (
                      <p key={k} className="t-secondary">«{f}»</p>
                    ))}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {textProblems > 0 && (
          <div className="card">
            <div className="card__head">
              <h2 className="t-title">Проверка текста комплекта</h2>
              <Badge state="decision">Проверьте</Badge>
            </div>
            <ul className="rows">
              {people.map((m, k) => (
                <li key={`p${k}`} className="rows__item">
                  <p className="t-secondary">{m.id}: похоже на ФИО или подпись «{m.fragment}». Проверьте, не попал ли в текст реальный человек.</p>
                </li>
              ))}
              {foreign.map((m, k) => (
                <li key={`f${k}`} className="rows__item">
                  <p className="t-secondary">{m.id}: текст не на русском: «{m.sample}».</p>
                </li>
              ))}
            </ul>
          </div>
        )}

        <div className="card">
          <div className="card__head">
            <h2 className="t-title">Полнота разделов шаблона «{TEMPLATE_NAMES[tpl]}»</h2>
            {report.templateSections.filled ? <Badge state="done">Заполнены</Badge> : <Badge state="decision">Заполнены не все</Badge>}
          </div>
          {report.templateSections.filled ? (
            <p className="t-secondary">Все обязательные разделы заполнены. Реквизиты приказа, фамилии преподавателей и подписи агент не заполняет.</p>
          ) : (
            <>
              <p className="t-secondary">
                Заполнено {sectionsFilled} из {sections.length} разделов. В документе остальные помечены для вас. Реквизиты приказа, фамилии преподавателей и подписи агент не заполняет.
              </p>
              <ul className="rows">
                {sections
                  .filter((s) => s.status !== 'filled')
                  .map((s) => (
                    <li key={s.number} className="rows__item">
                      <span className="rows__text">
                        <span className="t-strong">
                          {s.number}. {s.title}
                        </span>
                      </span>
                      <Badge state="pending">{SECTION_STATUS[s.status] ?? s.status}</Badge>
                    </li>
                  ))}
              </ul>
            </>
          )}
        </div>

        {requirements.length > 0 && (
          <div className="card">
            <div className="card__head">
              <h2 className="t-title">Пожелания из вашего запроса</h2>
              {requirements.every((r) => r.status === 'done') ? <Badge state="done">Все выполнены</Badge> : <Badge state="decision">Есть невыполненные</Badge>}
            </div>
            <ul className="rows">
              {requirements.map((r) => (
                <li key={r.text} className="rows__item">
                  <span className="rows__text">
                    <span className="t-strong">{r.text}</span>
                    <span className="t-caption t-secondary">{r.note}</span>
                  </span>
                  <Badge state={r.status === 'done' ? 'done' : r.status === 'manual' || r.status === 'partial' ? 'decision' : 'pending'}>
                    {REQUIREMENT_LABEL[r.status]}
                  </Badge>
                </li>
              ))}
            </ul>
          </div>
        )}

        <div className="card">
          <div className="card__head">
            <h2 className="t-title">Источники</h2>
            {badSources.length > 0 ? (
              <Badge state="decision">{badSources.length} ждут вашего решения</Badge>
            ) : marked.length > 0 ? (
              <Badge state="source-unconfirmed">{marked.length} с пометкой в документе</Badge>
            ) : (
              <Badge state="done">Все проверены</Badge>
            )}
          </div>
          {report.sources.some((s) => s.status !== 'confirmed') && (
            <p className="t-secondary">
              Агент не выдумывает источники и не может проверить их без доступа к справочникам. Всё, что он не нашёл, он помечает, а решение принимаете вы.
            </p>
          )}
          <ul className="rows">
            {report.sources.map((s) => {
              const b = s.decision ? DECISION_BADGE[s.decision] : SRC_BADGE[s.status];
              const open = s.status !== 'confirmed';
              return (
                <li key={s.id} className="rows__item rows__item--soft rows__item--stack">
                  <div className="rows__line">
                    <span className="rows__text">
                      <span className="t-strong">{s.title}</span>
                      <span className="t-caption t-secondary">{s.note}</span>
                    </span>
                    <Badge state={b.state}>{b.label}</Badge>
                  </div>
                  {open && !readOnly && (
                    <div className="rows__actions" role="group" aria-label={`Решение по источнику: ${s.title}`}>
                      {DECISION_ACTIONS.map((a) => (
                        <Button
                          key={a.id}
                          className={`btn--s${s.decision === a.id ? ' btn--picked' : ''}`}
                          aria-pressed={s.decision === a.id}
                          title={a.hint}
                          onClick={() => decide(s.id, s.decision === a.id ? null : a.id)}
                        >
                          {a.label}
                        </Button>
                      ))}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
          {mentions.length > 0 && (
            <>
              <p className="t-secondary">
                В тексте комплекта упомянуты акты, стандарты или ссылки, которых нет в подтверждённом списке. Проверьте их или уберите.
              </p>
              <ul className="rows">
                {mentions.map((m, k) => (
                  <li key={k} className="rows__item rows__item--soft">
                    <span className="rows__text">
                      <span className="t-strong">{m.fragment}</span>
                      <span className="t-caption t-secondary">{m.id}</span>
                    </span>
                    <Badge state="source-unconfirmed">Не подтверждён</Badge>
                  </li>
                ))}
              </ul>
            </>
          )}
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
        <AutoCheckBanner total={bannerTotal} failed={bannerFailed} targetId="check-confirm" />
        <Note kind={passed === passes.length ? 'ok' : 'info'} title={`Пройдено ${passed} из ${passes.length}`}>
          Часы, покрытие, полнота, источники и принятые ошибки.
        </Note>
        {badSources.length > 0 && (
          <Note title="Источники ждут вашего решения">
            {badSources.length} из {report.sources.length} агент не смог подтвердить. Проверьте их сами, оставьте с пометкой или уберите. Если ничего не выбирать, в документе они останутся с пометкой «не подтверждён».
          </Note>
        )}
        {toConfirm.length > 0 && (
          <div id="check-confirm" className="card">
            <h2 className="t-title">Что подтвердить методисту</h2>
            <ul className="rows">
              {toConfirm.map((c) => (
                <li key={c.kind} className="rows__item">
                  <span className="t-secondary">{c.text}</span>
                </li>
              ))}
            </ul>
          </div>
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
            <Button block onClick={() => { go(`/p/${project.id}/kit`); setTimeout(() => document.getElementById('edit-parts')?.scrollIntoView({ behavior: 'smooth' }), 300); }}>
              Править часть комплекта
            </Button>
          </div>
        )}
      </aside>
    </div>
  );
}

const REQUIREMENT_LABEL: Record<string, string> = {
  done: 'Выполнено',
  partial: 'Частично',
  todo: 'Ещё не сделано',
  not_done: 'Не выполняется',
  manual: 'Проверьте сами',
};

const SECTION_STATUS: Record<string, string> = {
  empty: 'Не заполнен',
  partial: 'Заполнен частично',
  unconfirmed: 'Не подтверждён',
  requisites: 'Реквизиты пустые',
};

function getNotes(p: Project): string[] {
  const full = p.report?.fullReport;
  if (full) return full.assumptions.map((a) => `${a.question} Принято по умолчанию: ${a.value}.`);
  return [];
}
