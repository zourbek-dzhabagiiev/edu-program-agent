import { useCallback, useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';
import { api } from '../api';
import { STEPS } from '../domain/types';
import { chooseMode } from '../domain/liveMode';
import type { Project } from '../domain/types';

const DONE_PREFIX = 'Готово · ';

/** Загружает проект и следит за ним, пока шаг выполняется: поток событий, а при его недоступности опрос. */
export function useProject(id: string) {
  const [project, setProject] = useState<Project | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pollOnly, setPollOnly] = useState(false);
  const alive = useRef(true);

  const reload = useCallback(async () => {
    try {
      const p = await api.getProject(id);
      if (alive.current) {
        setProject(p);
        setError(null);
      }
      return p;
    } catch (e) {
      if (alive.current) setError(e instanceof Error ? e.message : 'Не удалось загрузить проект');
      return null;
    }
  }, [id]);

  useEffect(() => {
    alive.current = true;
    setProject(null);
    setPollOnly(false);
    void reload();
    return () => {
      alive.current = false;
    };
  }, [reload]);

  const lecturesRunning = Object.values(project?.lectures ?? {}).some((l) => l.status === 'running');
  const regenRunning = project?.regen?.status === 'running';
  const active = Boolean(project?.running) || lecturesRunning || regenRunning;
  const pollMs = (lecturesRunning || regenRunning) && !project?.running ? 2000 : 700;
  const supported = typeof window !== 'undefined' && 'EventSource' in window;
  const streaming = active && !pollOnly && supported;

  useEffect(() => {
    if (!streaming) return;
    const source = new EventSource(`/projects/${encodeURIComponent(id)}/events`);
    const opened = Date.now();
    let gotEvent = false;
    let errors = 0;
    const fallback = () => {
      source.close();
      clearInterval(watch);
      setPollOnly(true);
    };
    const watch = setInterval(() => {
      if (chooseMode({ supported: true, consecutiveErrors: errors, gotEvent, silentMs: Date.now() - opened }) === 'poll') fallback();
    }, 1000);
    source.addEventListener('project', (e) => {
      gotEvent = true;
      errors = 0;
      try {
        const p = JSON.parse((e as MessageEvent).data) as Project;
        if (alive.current) {
          setProject(p);
          setError(null);
        }
      } catch {
        /* битое событие пропускаем: следующее придёт с актуальным состоянием */
      }
    });
    source.onerror = () => {
      errors += 1;
      if (chooseMode({ supported: true, consecutiveErrors: errors, gotEvent, silentMs: Date.now() - opened }) === 'poll') fallback();
    };
    return () => {
      source.close();
      clearInterval(watch);
    };
  }, [streaming, id]);

  useEffect(() => {
    if (!active || streaming) return;
    const t = setInterval(() => void reload(), pollMs);
    return () => clearInterval(t);
  }, [active, streaming, pollMs, reload]);

  useEffect(() => {
    const onVisible = () => {
      if (document.visibilityState !== 'visible') return;
      if (document.title.startsWith(DONE_PREFIX)) document.title = document.title.slice(DONE_PREFIX.length);
      void reload();
    };
    document.addEventListener('visibilitychange', onVisible);
    return () => document.removeEventListener('visibilitychange', onVisible);
  }, [reload]);

  const wasActive = useRef(false);
  useEffect(() => {
    if (wasActive.current && !active) {
      if (document.visibilityState === 'hidden' && !document.title.startsWith(DONE_PREFIX)) document.title = DONE_PREFIX + document.title;
      const next = STEPS.find((s) => s.id === project?.stage);
      if (next && !project?.error) toast.success('Шаг завершён', { description: `Теперь: ${next.title}` });
    }
    wasActive.current = active;
  }, [active, project?.stage, project?.error]);

  return { project, setProject, error, reload };
}
