import { describe, expect, it } from 'vitest';
import { EXAMPLES } from '../domain/examples';
import type { Skeleton } from '../domain/types';
import { DEMO_PAUSE_MS, DEMO_REQUEST, createDemoApi } from './demoApi';

function setup() {
  const data = new Map<string, string>();
  const storage = {
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, v),
    removeItem: (k: string) => void data.delete(k),
  };
  let time = 1_000_000;
  const fetched: string[] = [];
  const deps = {
    storage,
    now: () => time,
    fetch: async (url: string) => {
      fetched.push(url);
      return new Response('file body');
    },
  };
  const wait = () => {
    time += DEMO_PAUSE_MS;
  };
  return { api: createDemoApi(deps), again: () => createDemoApi(deps), wait, fetched };
}

async function toApprove(s: ReturnType<typeof setup>) {
  const { id } = await s.api.createProject({ text: DEMO_REQUEST, files: [] });
  s.wait();
  await s.api.submitAnswers(id, { params: {}, answers: {}, skip: false });
  s.wait();
  return id;
}

async function toCheck(s: ReturnType<typeof setup>) {
  const id = await toApprove(s);
  await s.api.approve(id, { acceptIssues: false });
  s.wait();
  return id;
}

const copy = (sk: Skeleton | null) => structuredClone(sk!);

describe('demoApi: путь по шагам', () => {
  it('вначале программ нет, запрос совпадает с примером на главной', async () => {
    const { api } = setup();
    expect(await api.listProjects()).toEqual([]);
    expect(DEMO_REQUEST).toBe(EXAMPLES.find((e) => e.id === 'ai-teacher')!.text);
  });

  it('после паузы разбор запроса сменяется уточнениями', async () => {
    const { api, wait } = setup();
    const created = await api.createProject({ text: DEMO_REQUEST, files: [] });
    expect(created).toMatchObject({ stage: 'request', running: true, skeleton: null, report: null });
    wait();
    expect(await api.getProject(created.id)).toMatchObject({ stage: 'clarify', running: false, requestText: DEMO_REQUEST });
  });

  it('доходит до выгрузки, отчёт и лекции появляются только после комплекта', async () => {
    const s = setup();
    const id = await toApprove(s);
    const onApprove = await s.api.getProject(id);
    expect(onApprove).toMatchObject({ stage: 'approve', report: null, lectures: {} });
    expect(onApprove.skeleton!.modules).toHaveLength(6);
    expect((await s.api.getChecks(id))!.issues).toEqual([]);

    expect(await s.api.approve(id, { acceptIssues: false })).toMatchObject({ stage: 'kit', running: true });
    s.wait();
    const checked = await s.api.getProject(id);
    expect(checked.stage).toBe('check');
    expect(checked.report!.fullReport!.summary!.total).toBe(7);
    expect(checked.lectures!.m1).toMatchObject({ status: 'done', ok: false, error: 'Тема t2: в плане должно быть от 3 до 6 этапов' });

    expect((await s.api.finishCheck(id)).stage).toBe('export');
  });

  it('состояние переживает перезагрузку, а reset его стирает', async () => {
    const s = setup();
    const id = await toCheck(s);
    const reloaded = s.again();
    expect((await reloaded.getProject(id)).stage).toBe('check');
    reloaded.reset();
    expect(await reloaded.listProjects()).toEqual([]);
    await expect(reloaded.getProject(id)).rejects.toThrow('не найдена');
  });

  it('удаление программы равно началу заново', async () => {
    const s = setup();
    const id = await toCheck(s);
    await s.api.deleteProject(id);
    expect(await s.api.listProjects()).toEqual([]);
  });
});

describe('demoApi: правка каркаса', () => {
  it('пересчитывает проверки, помечает правки и возвращает вариант агента', async () => {
    const s = setup();
    const id = await toApprove(s);
    const sk = copy((await s.api.getProject(id)).skeleton);
    sk.modules[0].topics[0].hours.lec += 2;

    const { project, checks } = await s.api.patchSkeleton(id, sk);
    expect(checks.issues.map((i) => i.code)).toContain('hours.module');
    expect(project.skeleton!.modules[0].topics[0]).toMatchObject({ provenance: 'model', hoursProvenance: 'methodist' });
    expect(s.api.isEdited(project.skeleton!)).toBe(true);
    expect((await s.again().getProject(id)).skeleton!.modules[0].topics[0].hours.lec).toBe(sk.modules[0].topics[0].hours.lec);

    const reset = await s.api.resetSkeleton(id);
    expect(reset.checks.issues).toEqual([]);
    expect(s.api.isEdited(reset.project.skeleton!)).toBe(false);
  });

  it('помечает изменённую тему и цель как правки методиста', async () => {
    const s = setup();
    const id = await toApprove(s);
    const sk = copy((await s.api.getProject(id)).skeleton);
    sk.goal = 'Другая цель';
    sk.modules[0].topics[0].title = 'Другая тема';
    const { project } = await s.api.patchSkeleton(id, sk);
    expect(project.skeleton!.goalProvenance).toBe('methodist');
    expect(project.skeleton!.modules[0].topics[0]).toMatchObject({ provenance: 'methodist', hoursProvenance: 'code' });
    expect(project.skeleton!.modules[0].topics[1].provenance).toBe('model');
  });

  it('при утверждении возвращает каркас, по которому записан комплект', async () => {
    const s = setup();
    const id = await toApprove(s);
    const original = (await s.api.getProject(id)).skeleton!;
    const sk = copy(original);
    sk.modules.pop();
    await s.api.patchSkeleton(id, sk);
    const approved = await s.api.approve(id, { acceptIssues: true });
    expect(approved.skeleton).toEqual(original);
    expect(approved.knownIssues).toEqual([]);
  });

  it('не даёт править утверждённый каркас', async () => {
    const s = setup();
    const id = await toCheck(s);
    const sk = copy((await s.api.getProject(id)).skeleton);
    await expect(s.api.patchSkeleton(id, sk)).rejects.toThrow('нельзя');
  });
});

describe('demoApi: что есть и чего нет', () => {
  it('отдаёт комплект и планы лекций первого модуля', async () => {
    const s = setup();
    const id = await toCheck(s);
    const kit = (await s.api.getKit(id))!;
    expect(kit.modules[0].questions).toEqual([]);
    expect(kit.modules[0].errors![0]).toContain('Модуль не создан');
    expect((await s.api.getLectures(id)).map((l) => l.moduleId)).toEqual(['m1']);
    expect(s.api.totals).toEqual({ minutes: 5, rub: 11.78, tokens: 93736 });
  });

  it('помнит решения по источникам', async () => {
    const s = setup();
    const id = await toCheck(s);
    await s.api.setSourceDecision(id, 'src-5', 'exclude');
    expect((await s.again().getProject(id)).report!.sources.find((x) => x.id === 'src-5')!.decision).toBe('exclude');
    await s.api.setSourceDecision(id, 'src-5', null);
    expect((await s.api.getProject(id)).report!.sources.find((x) => x.id === 'src-5')!.decision).toBeUndefined();
  });

  it.each([
    ['docx', 'demo/program.docx', 'programma.docx'],
    ['gift', 'demo/gift.txt', 'gift.txt'],
    ['moodle-xml', 'demo/moodle.xml', 'moodle.xml'],
    ['csv', 'demo/tests.csv', 'tests.csv'],
    ['json', 'demo/project.json', 'project.json'],
  ] as const)('скачивает %s из статичного файла', async (format, path, filename) => {
    const s = setup();
    const id = await toCheck(s);
    const file = await s.api.exportFile(id, format);
    expect(s.api.formats).toContain(format);
    expect(file.filename).toBe(filename);
    expect(await file.blob.text()).toBe('file body');
    expect(s.fetched).toEqual([`${import.meta.env.BASE_URL}${path}`]);
  });

  it('отклоняет всё, для чего нужна модель или чего нет в записи', async () => {
    const s = setup();
    await expect(s.api.createProject({ text: 'Свой запрос', files: [] })).rejects.toThrow('демо');
    await expect(s.api.createProject({ text: DEMO_REQUEST, files: [new File(['x'], 'a.txt')] })).rejects.toThrow('демо');
    const id = await toCheck(s);
    await expect(s.api.regenerate(id, { kind: 'task', id: 'm2-z1' }, 'иначе')).rejects.toThrow('демо');
    await expect(s.api.createLectures(id, 'm2')).rejects.toThrow('демо');
    await expect(s.api.editItem(id, { kind: 'question', id: 'm2-q1' }, 'exclude')).rejects.toThrow('демо');
    await expect(s.api.exportFile(id, 'pptx', 'm1')).rejects.toThrow('демо');
    await expect(s.api.exportFile(id, 'zip')).rejects.toThrow('демо');
    expect(s.api.formats).not.toContain('pptx');
    expect(s.api.formats).not.toContain('zip');
  });
});
