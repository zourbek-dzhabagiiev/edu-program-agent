import { describe, expect, it } from 'vitest';
import { previewPoints, questionErrors, taskErrors } from './kitEdit';

const q = { text: 'Что выведет код?', options: ['а', 'б', 'в', 'г'], answer: 1, outcomeId: 'Зн1', difficulty: 'basic' as const };

describe('questionErrors', () => {
  it('принимает годный вопрос', () => expect(questionErrors(q, ['Зн1'])).toEqual([]));
  it('ловит повтор и пустые варианты', () => {
    expect(questionErrors({ ...q, options: ['а', 'а', 'в', 'г'] }, ['Зн1'])).toHaveLength(1);
    expect(questionErrors({ ...q, options: ['а', 'б', 'в', ' '] }, ['Зн1'])).toHaveLength(1);
  });
  it('ловит результат вне модуля и неотмеченный ключ', () => {
    expect(questionErrors({ ...q, outcomeId: 'Ум9', answer: -1 }, ['Зн1'])).toHaveLength(2);
  });
});

describe('taskErrors', () => {
  const t = { title: 'З', description: 'Д', materials: '', outcomeIds: ['Зн1'], criteria: [1, 2, 3].map((w) => ({ text: 'к', weight: w })) };
  it('принимает годное задание', () => expect(taskErrors(t, ['Зн1'])).toEqual([]));
  it('требует 3–5 критериев и вес 1–5', () => {
    expect(taskErrors({ ...t, criteria: t.criteria.slice(0, 2) }, ['Зн1'])).toHaveLength(1);
    expect(taskErrors({ ...t, criteria: [...t.criteria.slice(0, 2), { text: 'к', weight: 9 }] }, ['Зн1'])).toHaveLength(1);
  });
});

describe('previewPoints', () => {
  it('в сумме 100', () => {
    expect(previewPoints([1, 1, 2])).toEqual([25, 25, 50]);
    expect(previewPoints([1, 1, 1]).reduce((a, b) => a + b, 0)).toBe(100);
  });
  it('совпадает с серверным apportion (значения получены из backend/app/pipeline/skeleton.py)', () => {
    const cases: [number[], number[]][] = [
      [[1, 1, 1], [34, 33, 33]],
      [[1, 2, 3], [17, 33, 50]],
      [[5, 1, 1], [72, 14, 14]],
      [[2, 2, 3, 3], [20, 20, 30, 30]],
      [[1, 1, 1, 1, 1], [20, 20, 20, 20, 20]],
      [[3, 3, 3, 1, 5], [20, 20, 20, 7, 33]],
      [[1, 4, 5], [10, 40, 50]],
    ];
    for (const [weights, expected] of cases) expect(previewPoints(weights)).toEqual(expected);
  });
});
