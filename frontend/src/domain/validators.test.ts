import { describe, expect, it } from 'vitest';
import { checkSkeleton, errorsOf } from './validators';
import type { Skeleton } from './types';

const base = (): Skeleton => ({
  goal: 'g',
  outcomes: [
    { id: 'З1', kind: 'knowledge', text: 'a' },
    { id: 'У1', kind: 'ability', text: 'b' },
  ],
  modules: [
    {
      id: 'm1',
      title: 'Модуль 1. Тест',
      plannedHours: 12,
      topics: [
        { id: 't1', title: 'T1', hours: { lec: 2, pr: 4, lab: 0, srs: 2 }, outcomeIds: ['З1'] },
        { id: 't2', title: 'T2', hours: { lec: 1, pr: 2, lab: 0, srs: 1 }, outcomeIds: ['У1'] },
      ],
    },
  ],
  attestation: { form: 'Зачёт', hours: 2 },
});

describe('checkSkeleton: текст и запрос', () => {
  it('находит пустые тексты и модуль без тем', () => {
    const s = base();
    s.goal = ' ';
    s.outcomes[0].text = '';
    s.modules[0].topics[0].title = '';
    s.modules.push({ id: 'm2', title: 'Модуль 2. Пустой', plannedHours: 0, topics: [] });
    const codes = checkSkeleton(s, 14).issues.map((i) => i.code);
    for (const c of ['text.goal-empty', 'text.outcome-empty', 'text.topic-empty', 'structure.module-empty', 'outcomes.kind-missing']) {
      expect(codes).toContain(c);
    }
  });

  it('проверяет часы аттестации и только самостоятельную работу', () => {
    const codes = checkSkeleton(base(), 14, { attestationHours: 4, selfStudyOnly: true }).issues.map((i) => i.code);
    expect(codes).toContain('attestation.hours');
    expect(codes).toContain('constraint.self-study');
    expect(checkSkeleton(base(), 14, { attestationHours: 2 }).issues.map((i) => i.code)).not.toContain('attestation.hours');
  });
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

  it('проверяет карту компетенций', () => {
    const s = base();
    expect(checkSkeleton(s, 14).issues.some((i) => i.code === 'competency.none' && i.severity === 'warn')).toBe(true);
    s.competencies = [
      { id: 'ПК-1', title: '', outcomeIds: [s.outcomes[0].id] },
      { id: 'ПК-2', title: 'Вторая', outcomeIds: [s.outcomes[0].id] },
      { id: 'ПК-3', title: 'Пустая', outcomeIds: [] },
    ];
    const codes = checkSkeleton(s, 14).issues.map((i) => i.code);
    for (const c of ['competency.title-empty', 'competency.duplicate', 'competency.empty', 'competency.unassigned', 'competency.kinds']) {
      expect(codes).toContain(c);
    }
    s.competencies = [{ id: 'ПК-1', title: 'Одна', outcomeIds: s.outcomes.map((o) => o.id) }];
    expect(checkSkeleton(s, 14).issues.filter((i) => i.code.startsWith('competency') && i.severity === 'error')).toEqual([]);
  });
});

describe('checkSkeleton: ссылки на результаты', () => {
  it('находит тему со ссылкой на несуществующий результат', () => {
    const s = base();
    s.modules[0].topics[0].outcomeIds = ['З1', 'ПК-4'];
    const codes = errorsOf(checkSkeleton(s, 12, {})).map((i) => i.code);
    expect(codes).toContain('ref.unknown-outcome');
  });
});
