import { describe, expect, it } from 'vitest';
import { plural } from './plural';

describe('plural', () => {
  const f = (n: number) => plural(n, 'пункт', 'пункта', 'пунктов');
  it('склоняет по последней цифре и исключениям 11–14', () => {
    expect(f(1)).toBe('пункт');
    expect(f(2)).toBe('пункта');
    expect(f(5)).toBe('пунктов');
    expect(f(11)).toBe('пунктов');
    expect(f(14)).toBe('пунктов');
    expect(f(21)).toBe('пункт');
    expect(f(22)).toBe('пункта');
    expect(f(0)).toBe('пунктов');
  });
});
