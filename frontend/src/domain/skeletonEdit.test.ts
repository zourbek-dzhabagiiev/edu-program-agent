import { describe, expect, it } from 'vitest';
import { addModule, addOutcome, removeModule, removeOutcome, renameModule, topicsWithOutcome } from './skeletonEdit';
import type { Skeleton } from './types';

const base = (): Skeleton => ({
  goal: 'g',
  outcomes: [
    { id: 'З1', kind: 'knowledge', text: 'a' },
    { id: 'У1', kind: 'ability', text: 'b' },
    { id: 'У2', kind: 'ability', text: 'c' },
  ],
  competencies: [
    { id: 'ПК-1', title: 'Первая', outcomeIds: ['З1', 'У1'] },
    { id: 'ПК-2', title: 'Вторая', outcomeIds: ['У2'] },
  ],
  modules: ['m1', 'm2', 'm3'].map((id, i) => ({
    id,
    title: `Модуль ${i + 1}. ${id}`,
    plannedHours: 4,
    topics: [{ id: `t${i}`, title: `T${i}`, hours: { lec: 2, pr: 2, lab: 0, srs: 0 }, outcomeIds: i === 0 ? ['У1', 'У2'] : ['З1'] }],
  })),
  attestation: { form: 'Зачёт', hours: 2 },
});

describe('skeletonEdit', () => {
  it('новый результат получает следующий номер своего вида и попадает в компетенцию', () => {
    const next = addOutcome(base(), 'ability', 'ПК-2');
    expect(next.outcomes.at(-1)).toEqual({ id: 'У3', kind: 'ability', text: '' });
    expect(next.competencies![1].outcomeIds).toEqual(['У2', 'У3']);
    expect(addOutcome(base(), 'skill').outcomes.at(-1)!.id).toBe('Н1');
  });

  it('удаление результата убирает его из тем и компетенций', () => {
    const skel = base();
    expect(topicsWithOutcome(skel, 'У1').map((t) => t.topicId)).toEqual(['t0']);
    const next = removeOutcome(skel, 'У1');
    expect(next.outcomes.map((o) => o.id)).toEqual(['З1', 'У2']);
    expect(next.modules[0].topics[0].outcomeIds).toEqual(['У2']);
    expect(next.competencies![0].outcomeIds).toEqual(['З1']);
  });

  it('новый модуль получает id по наибольшему номеру и одну пустую тему', () => {
    const next = addModule(base());
    const added = next.modules.at(-1)!;
    expect(added.id).toBe('m4');
    expect(added.title).toBe('Модуль 4. Новый модуль');
    expect(added.topics).toHaveLength(1);
    expect(added.topics[0].hours).toEqual({ lec: 0, pr: 0, lab: 0, srs: 0 });
    const gap = removeModule(base(), 'm2');
    expect(addModule(gap).modules.at(-1)!.id).toBe('m4');
  });

  it('переименование и удаление модуля не трогают остальные', () => {
    const renamed = renameModule(base(), 'm2', 'Другое');
    expect(renamed.modules.map((m) => m.title)).toEqual(['Модуль 1. m1', 'Другое', 'Модуль 3. m3']);
    expect(removeModule(base(), 'm1').modules.map((m) => m.id)).toEqual(['m2', 'm3']);
  });
});
