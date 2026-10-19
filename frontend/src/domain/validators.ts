import type { Checks, Constraints, Hours, Issue, IssueCode, Skeleton } from './types';

export const rowTotal = (h: Hours): number => h.lec + h.pr + h.lab + h.srs;

export function topicsSum(skeleton: Skeleton, moduleId: string): number {
  const m = skeleton.modules.find((x) => x.id === moduleId);
  return m ? m.topics.reduce((s, t) => s + rowTotal(t.hours), 0) : 0;
}

/**
 * Все числа считает код. Каждый уровень считается отдельно: строка темы,
 * сумма тем против плана модуля, модули и аттестация против запрошенного объёма.
 */
export function checkSkeleton(skeleton: Skeleton, requested: number, constraints: Constraints = {}): Checks {
  const issues: Issue[] = [];
  const modules: Record<string, number> = {};
  let sum = 0;
  let contact = 0;
  let practice = 0;

  for (const m of skeleton.modules) {
    const total = m.topics.reduce((s, t) => s + rowTotal(t.hours), 0);
    modules[m.id] = total;
    sum += total;
    for (const t of m.topics) {
      contact += t.hours.lec + t.hours.pr + t.hours.lab;
      practice += t.hours.pr + t.hours.lab;
      if (rowTotal(t.hours) === 0) {
        issues.push({
          code: 'hours.empty-topic',
          severity: 'error',
          message: `У темы «${t.title || 'без названия'}» нет часов.`,
          where: { moduleId: m.id, topicId: t.id, field: 'row' },
        });
      }
    }
    if (total !== m.plannedHours) {
      issues.push({
        code: 'hours.module',
        severity: 'error',
        message: `Темы модуля «${shortTitle(m.title)}» дают ${total} ч вместо ${m.plannedHours} ч по плану модуля.`,
        where: { moduleId: m.id, field: 'total' },
      });
    }
  }

  sum += skeleton.attestation.hours;
  if (sum !== requested) {
    issues.push({
      code: 'hours.total',
      severity: 'error',
      message: `Модули и аттестация вместе дают ${sum} ч при запрошенных ${requested} ч.`,
      where: { field: 'total' },
    });
  }

  if (constraints.minPracticeHours !== undefined && practice < constraints.minPracticeHours) {
    issues.push({
      code: 'constraint.practice',
      severity: 'error',
      message: `Практики и лабораторные дают ${practice} ч, по запросу нужно не меньше ${constraints.minPracticeHours} ч.`,
      where: { field: 'total' },
    });
  }

  const used = new Set(skeleton.modules.flatMap((m) => m.topics.flatMap((t) => t.outcomeIds)));
  let covered = 0;
  for (const o of skeleton.outcomes) {
    if (used.has(o.id)) covered += 1;
    else {
      issues.push({
        code: 'coverage.outcome',
        severity: 'error',
        message: `Результат ${o.id} «${o.text}» не раскрыт ни в одной теме.`,
        where: {},
      });
    }
  }
  for (const m of skeleton.modules) {
    for (const t of m.topics) {
      if (t.outcomeIds.length === 0) {
        issues.push({
          code: 'coverage.topic',
          severity: 'warn',
          message: `Тема «${t.title || 'без названия'}» не связана ни с одним результатом.`,
          where: { moduleId: m.id, topicId: t.id },
        });
      }
    }
  }

  checkCompetencies(skeleton, issues);

  return {
    issues,
    totals: { modules, sum, requested, contact, practice },
    coverage: { covered, total: skeleton.outcomes.length },
  };
}

function checkCompetencies(skeleton: Skeleton, issues: Issue[]): void {
  const comps = skeleton.competencies ?? [];
  const add = (code: IssueCode,  severity: 'error' | 'warn', message: string) => issues.push({ code, severity, message, where: {} });
  if (comps.length === 0) {
    add('competency.none', 'warn', 'Карта компетенций не составлена.');
    return;
  }
  const kinds = new Map(skeleton.outcomes.map((o) => [o.id, o.kind]));
  const seen = new Map<string, string>();
  for (const c of comps) {
    const name = c.title.trim() ? `${c.id} «${c.title}»` : c.id;
    if (!c.title.trim()) add('competency.title-empty', 'error', `У компетенции ${c.id} нет названия.`);
    if (c.outcomeIds.length === 0) {
      add('competency.empty', 'error', `В компетенции ${name} нет результатов.`);
      continue;
    }
    for (const oid of c.outcomeIds) {
      const prev = seen.get(oid);
      if (prev && prev !== c.id) add('competency.duplicate', 'error', `Результат ${oid} входит в две компетенции: ${prev} и ${c.id}.`);
      if (!prev) seen.set(oid, c.id);
    }
    const ks = new Set(c.outcomeIds.map((oid) => kinds.get(oid)));
    if (!ks.has('knowledge')) add('competency.kinds', 'warn', `В компетенции ${c.id} нет знаний.`);
    if (!ks.has('ability') && !ks.has('skill')) add('competency.kinds', 'warn', `В компетенции ${c.id} нет умений и навыков.`);
  }
  for (const o of skeleton.outcomes) {
    if (!seen.has(o.id)) add('competency.unassigned', 'error', `Результат ${o.id} не входит ни в одну компетенцию.`);
  }
}

function shortTitle(title: string): string {
  return title.replace(/^Модуль\s*\d+\.\s*/, '');
}

export const errorsOf = (c: Checks): Issue[] => c.issues.filter((i) => i.severity === 'error');
