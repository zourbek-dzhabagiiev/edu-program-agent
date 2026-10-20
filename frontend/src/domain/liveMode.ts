export type LiveMode = 'stream' | 'poll';

export interface LiveState {
  supported: boolean;
  consecutiveErrors: number;
  gotEvent: boolean;
  silentMs: number;
}

/** Поток событий, пока он работает; опрос, если потока нет, он молчит больше 5 с или оборвался дважды подряд. */
export function chooseMode(s: LiveState): LiveMode {
  if (!s.supported || s.consecutiveErrors >= 2) return 'poll';
  if (!s.gotEvent && s.silentMs >= 5000) return 'poll';
  return 'stream';
}

export function elapsedLabel(startedAt: number, now: number): string {
  const total = Math.max(0, Math.floor((now - startedAt) / 1000));
  const min = Math.floor(total / 60);
  const sec = total % 60;
  return min > 0 ? `${min} мин ${sec} с` : `${sec} с`;
}
