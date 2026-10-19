export type SaveState = 'idle' | 'pending' | 'saving' | 'error';

export interface SaveQueue<T, R> {
  push(value: T): void;
  flush(): Promise<void>;
  retry(): Promise<void>;
  readonly state: SaveState;
  readonly error: string;
  onResult?: (result: R) => void;
  onChange?: () => void;
}

/** Сливает быстрые правки в одну отправку последнего значения; отправки идут по очереди, устаревшие ответы игнорируются. */
export function createSaveQueue<T, R>(send: (value: T) => Promise<R>, delayMs = 400): SaveQueue<T, R> {
  let pending: { value: T } | null = null;
  let failed: { value: T } | null = null;
  let inflight: Promise<void> | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let due = false;
  let seq = 0;
  let state: SaveState = 'idle';
  let error = '';

  const set = (next: SaveState) => {
    state = next;
    queue.onChange?.();
  };

  const start = () => {
    if (inflight || !pending || !due) return;
    const { value } = pending;
    pending = null;
    due = false;
    const mine = ++seq;
    set('saving');
    inflight = send(value).then(
      (result) => {
        failed = null;
        error = '';
        if (mine === seq && !pending) queue.onResult?.(result);
      },
      (e: unknown) => {
        failed = { value };
        error = e instanceof Error && e.message ? e.message : 'Не удалось сохранить';
      },
    ).then(() => {
      inflight = null;
      if (pending) {
        set('pending');
        start();
      } else {
        set(failed ? 'error' : 'idle');
      }
    });
  };

  const queue: SaveQueue<T, R> = {
    push(value) {
      pending = { value };
      due = false;
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => {
        timer = null;
        due = true;
        start();
      }, delayMs);
      if (!inflight) set('pending');
    },
    async flush() {
      if (timer) {
        clearTimeout(timer);
        timer = null;
      }
      due = true;
      for (;;) {
        start();
        if (!inflight) return;
        await inflight;
      }
    },
    retry() {
      if (failed && !pending) pending = { value: failed.value };
      return queue.flush();
    },
    get state() {
      return state;
    },
    get error() {
      return error;
    },
  };
  return queue;
}
