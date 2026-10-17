import type { Api } from './api';
import { mockApi } from './mockApi';

// Когда появится бэкенд, здесь подставляется http-реализация с тем же контрактом.
export const api: Api = mockApi;
export type { Api, ExportFormat } from './api';
