import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createSaveQueue } from './saveQueue';

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

const deferred = <T,>() => {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
};

describe('createSaveQueue', () => {
  it('сливает 5 быстрых правок в одну отправку последнего значения', async () => {
    const send = vi.fn(async (v: number) => v);
    const q = createSaveQueue(send, 400);
    for (let i = 1; i <= 5; i++) {
      q.push(i);
      await vi.advanceTimersByTimeAsync(20);
    }
    expect(send).not.toHaveBeenCalled();
    expect(q.state).toBe('pending');
    await vi.advanceTimersByTimeAsync(400);
    expect(send).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenCalledWith(5);
    expect(q.state).toBe('idle');
  });

  it('игнорирует ответ на устаревшую отправку', async () => {
    const first = deferred<string>();
    const second = deferred<string>();
    const send = vi.fn().mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise);
    const q = createSaveQueue<string, string>(send, 100);
    const seen: string[] = [];
    q.onResult = (r) => seen.push(r);
    q.push('a');
    await vi.advanceTimersByTimeAsync(100);
    q.push('b');
    await vi.advanceTimersByTimeAsync(100);
    expect(send).toHaveBeenCalledTimes(1);
    first.resolve('ответ-a');
    await vi.advanceTimersByTimeAsync(0);
    expect(seen).toEqual([]);
    expect(send).toHaveBeenCalledTimes(2);
    second.resolve('ответ-b');
    await vi.advanceTimersByTimeAsync(0);
    expect(seen).toEqual(['ответ-b']);
    expect(q.state).toBe('idle');
  });

  it('при отказе переходит в error с текстом и повторяет отправку', async () => {
    const send = vi.fn().mockRejectedValueOnce(new Error('Нет связи')).mockResolvedValueOnce('ok');
    const q = createSaveQueue<number, string>(send, 100);
    const seen: string[] = [];
    q.onResult = (r) => seen.push(r);
    q.push(1);
    await vi.advanceTimersByTimeAsync(100);
    expect(q.state).toBe('error');
    expect(q.error).toBe('Нет связи');
    await q.retry();
    expect(send).toHaveBeenLastCalledWith(1);
    expect(q.state).toBe('idle');
    expect(seen).toEqual(['ok']);
  });

  it('flush дожидается отправки без задержки', async () => {
    const d = deferred<number>();
    const send = vi.fn(() => d.promise);
    const q = createSaveQueue<number, number>(send, 400);
    q.push(7);
    let done = false;
    const flushed = q.flush().then(() => (done = true));
    await vi.advanceTimersByTimeAsync(0);
    expect(send).toHaveBeenCalledWith(7);
    expect(done).toBe(false);
    d.resolve(1);
    await flushed;
    expect(done).toBe(true);
    expect(q.state).toBe('idle');
  });

  it('flush без правок сразу возвращается', async () => {
    const q = createSaveQueue(vi.fn(async () => 1), 400);
    await q.flush();
    expect(q.state).toBe('idle');
  });
});
