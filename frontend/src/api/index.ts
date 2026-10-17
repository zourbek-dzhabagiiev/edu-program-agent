import type { Api } from './api';
import { httpApi } from './httpApi';
import { mockApi } from './mockApi';

// Рабочий режим ходит на бэкенд. Демонстрационные данные в браузере: VITE_API=mock npm run dev.
export const api: Api = import.meta.env.VITE_API === 'mock' ? mockApi : httpApi;
export type { Api, ExportFormat } from './api';
