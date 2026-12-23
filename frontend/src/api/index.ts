import type { Api } from './api';
import { createDemoApi } from './demoApi';
import { httpApi } from './httpApi';

export const DEMO = import.meta.env.VITE_DEMO === '1';
/** Только в сборке демо; в обычной сборке ветка и данные вырезаются. */
export const demo = DEMO ? createDemoApi({ storage: localStorage, now: Date.now, fetch: (url) => fetch(url) }) : null;
export const api: Api = demo ?? httpApi;
export type { Api, ExportFormat } from './api';
