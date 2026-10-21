import { useEffect, useState } from 'react';

const reduced = () => typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

export type TypePhase = 'type' | 'hold' | 'fade' | 'gap';

export interface Typewriter {
  /** Уже набранная часть. */
  text: string;
  /** Индекс примера, который набирается или показан. */
  index: number;
  phase: TypePhase;
}

/**
 * Печатает примеры по очереди: набор, пауза, плавное растворение, следующий.
 * Набор идёт с ease-in-out: на краях строки медленнее (62 мс на знак), в середине быстрее (26 мс).
 * Стирания по знакам нет: строка растворяется целиком, это спокойнее для глаз.
 */
export function useTypewriter(texts: string[], active: boolean): Typewriter {
  const [state, setState] = useState<Typewriter>({ text: '', index: 0, phase: 'gap' });

  useEffect(() => {
    if (!active || texts.length === 0) return;
    if (reduced()) {
      setState({ text: texts[0], index: 0, phase: 'hold' });
      return;
    }
    let i = 0;
    let n = 0;
    let phase: TypePhase = 'type';
    let timer = 0;
    let held = 0;

    const at = (p: TypePhase, text: string) => setState({ text, index: i, phase: p });

    const tick = () => {
      if (document.hidden) {
        timer = window.setTimeout(tick, 400);
        return;
      }
      const full = texts[i];
      let next = 60;
      if (phase === 'type') {
        n += 1;
        at('type', full.slice(0, n));
        if (n >= full.length) {
          phase = 'hold';
          held = 0;
          next = 300;
        } else {
          const ease = Math.sin(Math.PI * (n / full.length));
          next = (62 - 36 * ease) * (0.9 + Math.random() * 0.2);
        }
      } else if (phase === 'hold') {
        held += 1;
        at('hold', full);
        next = 500;
        if (held >= 5) {
          phase = 'fade';
          at('fade', full);
          next = 750;
        }
      } else if (phase === 'fade') {
        n = 0;
        phase = 'gap';
        at('gap', '');
        next = 450;
      } else {
        i = (i + 1) % texts.length;
        phase = 'type';
        next = 100;
      }
      timer = window.setTimeout(tick, next);
    };
    timer = window.setTimeout(tick, 1200);
    return () => window.clearTimeout(timer);
  }, [active, texts]);

  return state;
}
