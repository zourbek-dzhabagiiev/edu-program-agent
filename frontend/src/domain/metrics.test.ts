import { describe, expect, it } from 'vitest';
import { formatDuration, formatMinutes, qualityRows, savedRange } from './metrics';
import type { Metrics } from './types';

describe('formatDuration', () => {
  it('секунды и минуты', () => {
    expect(formatDuration(42)).toBe('42 с');
    expect(formatDuration(200)).toBe('3 мин 20 с');
    expect(formatDuration(120)).toBe('2 мин');
  });
});

describe('formatMinutes', () => {
  it('не измерено, минуты, часы', () => {
    expect(formatMinutes(null)).toBe('не измерено');
    expect(formatMinutes(45)).toBe('45 мин');
    expect(formatMinutes(90)).toBe('1 ч 30 мин');
  });
});

describe('savedRange', () => {
  it('округляет до часов', () => {
    expect(savedRange({ savedHoursMin: 78.3, savedHoursMax: 318.3 } as Metrics['effect'])).toBe('≈ 78–318 ч');
  });
});

describe('qualityRows', () => {
  const empty = Object.fromEntries(
    ['checksOk', 'checksTotal', 'outcomesWithTopic', 'outcomesWithEnoughMeans', 'outcomesTotal', 'keysConfirmed', 'keysTotal', 'quarantined', 'sourcesConfirmed', 'sourcesTotal', 'sectionsFilled', 'sectionsTotal', 'toConfirm'].map((k) => [k, null]),
  ) as Metrics['quality'];
  it('без данных пишет «не посчитано»', () => {
    expect(qualityRows(empty).every((r) => r.value === 'не посчитано')).toBe(true);
  });
  it('собирает строки по данным', () => {
    const rows = qualityRows({ ...empty, checksOk: 5, checksTotal: 7, keysConfirmed: 2, keysTotal: 3, quarantined: 1, toConfirm: 4 });
    expect(rows[0].value).toBe('5 из 7 пройдено');
    expect(rows[3].value).toContain('2 из 3');
    expect(rows[3].value).toContain('выведено из комплекта: 1');
    expect(rows[5].value).toBe('пунктов: 4');
  });
});
