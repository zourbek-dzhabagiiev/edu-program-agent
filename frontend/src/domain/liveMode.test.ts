import { describe, expect, it } from 'vitest';
import { chooseMode, elapsedLabel } from './liveMode';

const base = { supported: true, consecutiveErrors: 0, gotEvent: false, silentMs: 0 };

describe('chooseMode', () => {
  it('использует поток по умолчанию', () => expect(chooseMode(base)).toBe('stream'));
  it('опрашивает, если нет EventSource', () => expect(chooseMode({ ...base, supported: false })).toBe('poll'));
  it('терпит одну ошибку, после двух подряд переходит на опрос', () => {
    expect(chooseMode({ ...base, consecutiveErrors: 1 })).toBe('stream');
    expect(chooseMode({ ...base, consecutiveErrors: 2 })).toBe('poll');
  });
  it('переходит на опрос, если за 5 с событий не было', () => {
    expect(chooseMode({ ...base, silentMs: 5000 })).toBe('poll');
    expect(chooseMode({ ...base, silentMs: 9000, gotEvent: true })).toBe('stream');
  });
});

describe('elapsedLabel', () => {
  it('показывает секунды и минуты', () => {
    expect(elapsedLabel(0, 42_000)).toBe('42 с');
    expect(elapsedLabel(0, 125_000)).toBe('2 мин 5 с');
    expect(elapsedLabel(10_000, 0)).toBe('0 с');
  });
});
