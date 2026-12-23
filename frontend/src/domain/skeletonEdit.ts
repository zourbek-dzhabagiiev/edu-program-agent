import type { Competency, Module, Outcome, OutcomeKind, Skeleton } from './types';

// Как в программах ДПО и вузов: З — знания, У — умения, Н — навыки (раздел «Навыки» в образце программы)
const PREFIX: Record<OutcomeKind, string> = { knowledge: 'З', ability: 'У', skill: 'Н' };

const nextNumber = (ids: string[], pattern: RegExp): number =>
  ids.reduce((max, id) => Math.max(max, Number(pattern.exec(id)?.[1] ?? 0)), 0) + 1;

export function addOutcome(skel: Skeleton, kind: OutcomeKind, competencyId?: string): Skeleton {
  const same = skel.outcomes.filter((o) => o.kind === kind).map((o) => o.id);
  const id = `${PREFIX[kind]}${nextNumber(same, /(\d+)$/)}`;
  const outcome: Outcome = { id, kind, text: '' };
  const competencies = skel.competencies?.map((c) => (c.id === competencyId ? { ...c, outcomeIds: [...c.outcomeIds, id] } : c));
  return { ...skel, outcomes: [...skel.outcomes, outcome], ...(competencies ? { competencies } : {}) };
}

export function topicsWithOutcome(skel: Skeleton, outcomeId: string): { moduleId: string; topicId: string; title: string }[] {
  return skel.modules.flatMap((m) => m.topics.filter((t) => t.outcomeIds.includes(outcomeId)).map((t) => ({ moduleId: m.id, topicId: t.id, title: t.title })));
}

export function removeOutcome(skel: Skeleton, outcomeId: string): Skeleton {
  const strip = (ids: string[]) => ids.filter((x) => x !== outcomeId);
  const competencies: Competency[] | undefined = skel.competencies?.map((c) => ({ ...c, outcomeIds: strip(c.outcomeIds) }));
  return {
    ...skel,
    outcomes: skel.outcomes.filter((o) => o.id !== outcomeId),
    modules: skel.modules.map((m) => ({ ...m, topics: m.topics.map((t) => ({ ...t, outcomeIds: strip(t.outcomeIds) })) })),
    ...(competencies ? { competencies } : {}),
  };
}

const newTopicId = () => `t-${Math.random().toString(36).slice(2, 7)}`;

export function addModule(skel: Skeleton): Skeleton {
  const n = skel.modules.length + 1;
  const id = `m${nextNumber(skel.modules.map((m) => m.id), /^m(\d+)$/)}`;
  const module: Module = {
    id,
    title: `Модуль ${n}. Новый модуль`,
    plannedHours: 0,
    topics: [{ id: newTopicId(), title: `${n}.1 Новая тема`, hours: { lec: 0, pr: 0, lab: 0, srs: 0 }, outcomeIds: [] }],
  };
  return { ...skel, modules: [...skel.modules, module] };
}

export const removeModule = (skel: Skeleton, moduleId: string): Skeleton => ({
  ...skel,
  modules: skel.modules.filter((m) => m.id !== moduleId),
});

export const renameModule = (skel: Skeleton, moduleId: string, title: string): Skeleton => ({
  ...skel,
  modules: skel.modules.map((m) => (m.id === moduleId ? { ...m, title } : m)),
});
