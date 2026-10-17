import { useEffect, useState } from 'react';
import { STEPS } from '../domain/types';
import type { StepId } from '../domain/types';

export type Route =
  | { name: 'home' }
  | { name: 'projects' }
  | { name: 'project'; id: string; step: StepId | null };

function parse(hash: string): Route {
  const parts = hash.replace(/^#\/?/, '').split('/').filter(Boolean);
  if (parts[0] === 'projects') return { name: 'projects' };
  if (parts[0] === 'p' && parts[1]) {
    const step = STEPS.find((s) => s.id === parts[2])?.id ?? null;
    return { name: 'project', id: parts[1], step };
  }
  return { name: 'home' };
}

export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parse(window.location.hash));
  useEffect(() => {
    const on = () => setRoute(parse(window.location.hash));
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);
  return route;
}

export const go = (path: string) => {
  window.location.hash = path;
};
