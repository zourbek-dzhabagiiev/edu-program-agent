import { STEPS } from './types';
import type { Project, StepId, StepState } from './types';
import { checkSkeleton, errorsOf } from './validators';
import type { BadgeState } from '../ui/kit';

const order = (id: StepId) => STEPS.findIndex((s) => s.id === id);

export function currentErrors(p: Project): number {
  return p.skeleton ? errorsOf(checkSkeleton(p.skeleton, p.params.volume, p.constraints)).length : 0;
}

export function stepStates(p: Project): StepState[] {
  const cur = order(p.stage);
  return STEPS.map((s, i) => {
    if (i < cur) return 'done';
    if (i > cur) return 'pending';
    if (p.running) return 'running';
    if (s.id === 'approve' && currentErrors(p) > 0) return 'error';
    return 'decision';
  });
}

const RUNNING_DETAIL: Partial<Record<StepId, string>> = {
  request: 'Агент разбирает запрос.',
  skeleton: 'Агент собирает каркас.',
  kit: 'Агент создаёт содержание.',
};
const WAITING_DETAIL: Partial<Record<StepId, string>> = {
  clarify: 'Ответьте на вопросы ниже.',
  approve: 'Проверьте часы и утвердите каркас.',
  check: 'Проверьте источники, которые код не смог подтвердить.',
  export: 'Скачайте нужные форматы.',
};

export function stepDetail(state: StepState, id: StepId): string | undefined {
  if (state === 'running') return RUNNING_DETAIL[id];
  if (state === 'error') return 'Исправьте часы или утвердите с пометкой.';
  if (state === 'decision') return WAITING_DETAIL[id];
  return undefined;
}

export function projectBadge(p: Project): { state: BadgeState; label: string } {
  if (p.running) return { state: 'running', label: 'Агент работает' };
  switch (p.stage) {
    case 'clarify':
      return { state: 'decision', label: 'Ждут ваши ответы' };
    case 'approve':
      return { state: 'decision', label: 'Каркас ждёт утверждения' };
    case 'check':
      return { state: 'decision', label: 'Проверка ждёт решения' };
    case 'export':
      return { state: 'done', label: 'Комплект готов' };
    default:
      return { state: 'pending', label: 'Ожидает' };
  }
}

export const projectSubtitle = (p: Project): string =>
  `${p.template === 'dop' ? 'ДОП' : p.template === 'dpp_pk' ? 'ДПП ПК' : 'Шаблон не выбран'}${p.params.volume ? `, ${p.params.volume} ч` : ''}`;

export const stageStepNumber = (p: Project): number => order(p.stage) + 1;
