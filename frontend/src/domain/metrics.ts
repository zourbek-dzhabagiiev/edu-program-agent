import type { Metrics } from './types';

const ru = (n: number) => n.toLocaleString('ru-RU', { maximumFractionDigits: 1 });

export function formatDuration(seconds: number): string {
  if (seconds < 60) return `${Math.max(0, Math.round(seconds))} с`;
  const m = Math.floor(seconds / 60);
  const s = Math.round(seconds % 60);
  return s ? `${m} мин ${s} с` : `${m} мин`;
}

export function formatMinutes(minutes: number | null): string {
  if (minutes === null) return 'не измерено';
  if (minutes < 60) return `${minutes} мин`;
  const h = Math.floor(minutes / 60);
  return minutes % 60 ? `${h} ч ${minutes % 60} мин` : `${h} ч`;
}

export function savedRange(effect: Metrics['effect']): string {
  return `≈ ${Math.round(effect.savedHoursMin)}–${Math.round(effect.savedHoursMax)} ч`;
}

const of = (a: number | null, b: number | null) => (a === null || b === null ? 'не посчитано' : `${a} из ${b}`);

/** Шесть строк блока «Качество черновика». */
export function qualityRows(q: Metrics['quality']): { label: string; value: string }[] {
  const keys = q.keysTotal === null ? 'не посчитано' : `${q.keysConfirmed} из ${q.keysTotal}${q.quarantined ? `, исключено: ${q.quarantined}` : ''}`;
  return [
    { label: 'Проверки', value: of(q.checksOk, q.checksTotal) },
    { label: 'Результаты с темой', value: of(q.outcomesWithTopic, q.outcomesTotal) },
    { label: 'Две оценки на результат', value: of(q.outcomesWithEnoughMeans, q.outcomesTotal) },
    { label: 'Ключи подтверждены', value: keys },
    { label: 'Источники подтверждены', value: of(q.sourcesConfirmed, q.sourcesTotal) },
    { label: 'Вам подтвердить', value: q.toConfirm === null ? 'не посчитано' : String(q.toConfirm) },
  ];
}

export { ru as formatNumber };
