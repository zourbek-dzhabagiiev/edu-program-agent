import { useEffect, useState } from 'react';
import { STEPS } from '../domain/types';
import type { StepId } from '../domain/types';

export type Route =
  | { name: 'home' }
  | { name: 'projects' }
  | { name: 'project'; id: string; step: StepId | null };

export function parse(hash: string): Route {
  const parts = hash.replace(/^#\/?/, '').split('/').filter(Boolean);
  if (parts[0] === 'projects') return { name: 'projects' };
  if (parts[0] === 'p' && parts[1]) {
    const step = STEPS.find((s) => s.id === parts[2])?.id ?? null;
    return { name: 'project', id: parts[1], step };
  }
  return { name: 'home' };
}

const BACK_KEY = 'projects-back';

/** Откуда пришли на «Мои программы»: адрес прошлой страницы, если переход был не со списка на список. */
export function backForProjects(prev: string, next: string, saved: string | null): string | null {
  if (parse(next).name !== 'projects') return saved;
  return parse(prev).name === 'projects' ? saved : prev || '#/';
}

/** Адрес для строки «Назад» на «Моих программах». Помнится на время вкладки; при прямом входе его нет. */
export function projectsBackHash(): string | null {
  try {
    return sessionStorage.getItem(BACK_KEY);
  } catch {
    return null;
  }
}

let lastHash = typeof window === 'undefined' ? '' : window.location.hash;

export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parse(window.location.hash));
  useEffect(() => {
    const on = () => {
      const next = window.location.hash;
      try {
        const back = backForProjects(lastHash, next, sessionStorage.getItem(BACK_KEY));
        if (back) sessionStorage.setItem(BACK_KEY, back);
      } catch {
        // без хранилища строка «Назад» просто не появится
      }
      lastHash = next;
      setRoute(parse(next));
    };
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);
  return route;
}

export const go = (path: string) => {
  window.location.hash = path;
};
