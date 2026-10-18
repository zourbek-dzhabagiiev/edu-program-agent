import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api';
import type { Project } from '../domain/types';

/** Загружает проект и опрашивает статус, пока шаг выполняется (потоковой выдачи нет). */
export function useProject(id: string) {
  const [project, setProject] = useState<Project | null>(null);
  const [error, setError] = useState<string | null>(null);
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
    void reload();
    return () => {
      alive.current = false;
    };
  }, [reload]);

  useEffect(() => {
    const lecturesRunning = Object.values(project?.lectures ?? {}).some((l) => l.status === 'running');
    const regenRunning = project?.regen?.status === 'running';
    if (!project?.running && !lecturesRunning && !regenRunning) return;
    const t = setInterval(() => void reload(), (lecturesRunning || regenRunning) && !project?.running ? 2000 : 700);
    return () => clearInterval(t);
  }, [project?.running, project?.lectures, project?.regen, reload]);

  return { project, setProject, error, reload };
}
