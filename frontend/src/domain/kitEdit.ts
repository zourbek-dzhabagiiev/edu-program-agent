import type { Difficulty, Outcome, Skeleton } from './types';

export const DIFFICULTY_LABEL: Record<Difficulty, string> = { basic: 'базовый', medium: 'средний', advanced: 'повышенный' };

export interface QuestionDraft {
  text: string;
  options: string[];
  answer: number;
  outcomeId: string;
  difficulty: Difficulty;
}

export interface TaskDraft {
  title: string;
  description: string;
  materials: string;
  outcomeIds: string[];
  criteria: { text: string; weight: number }[];
}

export function moduleOutcomes(sk: Skeleton | null, moduleId: string): Outcome[] {
  const m = sk?.modules.find((x) => x.id === moduleId);
  if (!sk || !m) return [];
  const ids = new Set(m.topics.flatMap((t) => t.outcomeIds));
  return sk.outcomes.filter((o) => ids.has(o.id));
}

export function questionErrors(q: QuestionDraft, outcomeIds: string[]): string[] {
  const errors: string[] = [];
  if (!q.text.trim()) errors.push('Напишите условие вопроса');
  const opts = q.options.map((o) => o.trim());
  if (opts.length !== 4 || opts.some((o) => !o)) errors.push('Нужно ровно четыре непустых варианта ответа');
  else if (new Set(opts).size !== 4) errors.push('Варианты ответа не должны повторяться');
  if (!Number.isInteger(q.answer) || q.answer < 0 || q.answer > 3) errors.push('Отметьте верный вариант');
  if (!outcomeIds.includes(q.outcomeId)) errors.push('Выберите результат обучения');
  return errors;
}

export function taskErrors(t: TaskDraft, outcomeIds: string[]): string[] {
  const errors: string[] = [];
  if (!t.title.trim()) errors.push('Напишите название задания');
  if (!t.description.trim()) errors.push('Напишите условие задания');
  if (t.criteria.length < 3 || t.criteria.length > 5) errors.push('Нужно от трёх до пяти критериев');
  else if (t.criteria.some((c) => !c.text.trim())) errors.push('Каждый критерий должен быть заполнен');
  if (t.criteria.some((c) => !Number.isInteger(c.weight) || c.weight < 1 || c.weight > 5)) errors.push('Вес критерия: целое число от 1 до 5');
  if (t.outcomeIds.length === 0 || t.outcomeIds.some((o) => !outcomeIds.includes(o))) errors.push('Выберите хотя бы один результат обучения');
  return errors;
}

/** Предварительный расчёт баллов для формы; окончательно считает сервер той же функцией. */
export function previewPoints(weights: number[]): number[] {
  const total = weights.reduce((a, b) => a + b, 0);
  if (total <= 0) return weights.map(() => 0);
  const raw = weights.map((w) => (w * 100) / total);
  const points = raw.map(Math.floor);
  let rest = 100 - points.reduce((a, b) => a + b, 0);
  const order = raw.map((r, i) => ({ i, f: r - Math.floor(r) })).sort((a, b) => b.f - a.f || a.i - b.i);
  for (const { i } of order) {
    if (rest <= 0) break;
    points[i] += 1;
    rest -= 1;
  }
  return points;
}
