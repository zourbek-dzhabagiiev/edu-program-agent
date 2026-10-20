import type { Checks, KitView, Metrics, ModuleLectures, Params, Project, Skeleton, SourceDecision } from '../domain/types';
import type { Api, ExportFormat } from './api';

/** Ошибка с текстом, который бэкенд вернул в detail: его можно показать методисту. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request(method: string, path: string, body?: unknown): Promise<Response> {
  let res: Response;
  try {
    res = await fetch(path, {
      method,
      headers: body === undefined || body instanceof FormData ? undefined : { 'content-type': 'application/json' },
      body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
    });
  } catch {
    throw new ApiError('Нет связи с сервером. Проверьте соединение и повторите.', 0);
  }
  if (!res.ok) {
    if (res.status === 401 && !path.startsWith('/auth/')) window.dispatchEvent(new Event('auth-required'));
    let detail = `Сервер ответил ошибкой ${res.status}.`;
    try {
      const data = await res.json();
      if (typeof data?.message === 'string') detail = data.message;
      else if (typeof data?.detail === 'string') detail = data.detail;
      if (typeof data?.requestId === 'string') detail += ` Номер обращения: ${data.requestId}.`;
    } catch {
      /* тело не JSON: остаётся общий текст */
    }
    throw new ApiError(detail, res.status);
  }
  return res;
}

const json = async <T>(method: string, path: string, body?: unknown): Promise<T> =>
  (await request(method, path, body)).json() as Promise<T>;

const enc = encodeURIComponent;

export const httpApi: Api = {
  formats: ['docx', 'pptx', 'gift', 'moodle-xml', 'csv', 'json', 'zip'],

  authStatus: () => json<{ required: boolean; ok: boolean }>('GET', '/auth/status'),
  login: async (token) => {
    await request('POST', '/auth/login', { token });
  },

  listProjects: () => json<Project[]>('GET', '/projects'),
  getProject: (id) => json<Project>('GET', `/projects/${enc(id)}`),
  deleteProject: async (id) => {
    await request('DELETE', `/projects/${enc(id)}`);
  },
  createProject: ({ text, files }) => {
    const form = new FormData();
    form.append('text', text);
    files.forEach((f) => form.append('files', f, f.name));
    return json<Project>('POST', '/projects', form);
  },
  submitAnswers: (id, input: { params: Partial<Params>; answers: Record<string, string>; skip: boolean }) =>
    json<Project>('POST', `/projects/${enc(id)}/answers`, input),
  patchSkeleton: (id, skeleton: Skeleton) =>
    json<{ project: Project; checks: Checks }>('PATCH', `/projects/${enc(id)}/skeleton`, skeleton),
  resetSkeleton: (id) => json<{ project: Project; checks: Checks }>('POST', `/projects/${enc(id)}/skeleton/reset`),
  getChecks: (id) => json<Checks | null>('GET', `/projects/${enc(id)}/checks`),
  approve: (id, input) => json<Project>('POST', `/projects/${enc(id)}/approve`, input),
  finishCheck: (id) => json<Project>('POST', `/projects/${enc(id)}/finish-check`),
  retry: (id) => json<Project>('POST', `/projects/${enc(id)}/retry`),
  setSourceDecision: (id, sourceId, decision: SourceDecision | null) =>
    json<Project>('PUT', `/projects/${enc(id)}/sources/${enc(sourceId)}/decision`, { decision }),

  createLectures: (id, moduleId) => json<Project>('POST', `/projects/${enc(id)}/lectures`, { moduleId }),
  getLectures: (id) => json<ModuleLectures[]>('GET', `/projects/${enc(id)}/lectures`),
  getKit: (id) => json<KitView | null>('GET', `/projects/${enc(id)}/kit`),
  getMetrics: (id) => json<Metrics>('GET', `/projects/${enc(id)}/metrics`),
  regenerate: (id, target, comment) => json<Project>('POST', `/projects/${enc(id)}/regenerate`, { target, comment }),
  editItem: (id, target, action, value) => json<Project>('PATCH', `/projects/${enc(id)}/kit/item`, { target, action, value }),
  revert: (id, target, version) => json<Project>('POST', `/projects/${enc(id)}/revert`, { target, version }),

  async exportFile(id, format: ExportFormat, module?: string) {
    const query = format === 'pptx' && module ? `?module=${enc(module)}` : '';
    const res = await request('GET', `/projects/${enc(id)}/export/${enc(format)}${query}`);
    const disposition = res.headers.get('content-disposition') ?? '';
    const filename = /filename="([^"]+)"/.exec(disposition)?.[1] ?? `programma-${id}.${format}`;
    return { filename, blob: await res.blob() };
  },
};
