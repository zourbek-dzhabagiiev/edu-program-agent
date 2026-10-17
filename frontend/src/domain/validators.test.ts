import { describe, expect, it } from 'vitest';
import { checkSkeleton, errorsOf } from './validators';
import type { Skeleton } from './types';

const base = (): Skeleton => ({
  goal: 'g',
  outcomes: [
    { id: 'Зн1', kind: 'knowledge', text: 'a' },
    { id: 'У1', kind: 'ability', text: 'b' },
  ],
  modules: [
    {
      id: 'm1',
      title: 'Модуль 1. Тест',
      plannedHours: 12,
      topics: [
        { id: 't1', title: 'T1', hours: { lec: 2, pr: 4, lab: 0, srs: 2 }, outcomeIds: ['Зн1'] },
        { id: 't2', title: 'T2', hours: { lec: 1, pr: 2, lab: 0, srs: 1 }, outcomeIds: ['У1'] },
      ],
    },
  ],
  attestation: { form: 'Зачёт', hours: 2 },
});

describe('checkSkeleton', () => {
  it('принимает сходящийся каркас', () => {
    const c = checkSkeleton(base(), 14);
    expect(errorsOf(c)).toEqual([]);
    expect(c.totals.sum).toBe(14);
    expect(c.coverage).toEqual({ covered: 2, total: 2 });
  });

  it('находит расхождение модуля с планом и общей суммы', () => {
    const s = base();
    s.modules[0].topics[1].hours.pr = 4;
    const codes = errorsOf(checkSkeleton(s, 14)).map((i) => i.code);
    expect(codes).toContain('hours.module');
    expect(codes).toContain('hours.total');
  });

  it('находит результат без темы', () => {
    const s = base();
    s.modules[0].topics[1].outcomeIds = [];
    const c = checkSkeleton(s, 14);
    expect(c.issues.some((i) => i.code === 'coverage.outcome')).toBe(true);
    expect(c.issues.some((i) => i.code === 'coverage.topic')).toBe(true);
    expect(c.coverage.covered).toBe(1);
  });

  it('проверяет ограничение запроса на практики', () => {
    const c = checkSkeleton(base(), 14, { minPracticeHours: 8 });
    expect(c.issues.some((i) => i.code === 'constraint.practice')).toBe(true);
    expect(c.totals.practice).toBe(6);
  });
});
