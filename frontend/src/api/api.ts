import type { Checks, KitView, ModuleLectures, Params, PartTarget, Project, Skeleton, SourceDecision } from '../domain/types';

export type ExportFormat = 'docx' | 'pptx' | 'gift' | 'moodle-xml' | 'csv' | 'json' | 'zip';

/** Контракт слоя данных. Форма совпадает с API из спецификации (раздел 8). */
export interface Api {
  /** true у слоя-заглушки с демонстрационными данными. */
  readonly demo: boolean;
  listProjects(): Promise<Project[]>;
  getProject(id: string): Promise<Project>;
  createProject(input: { text: string; files: File[] }): Promise<Project>;
  submitAnswers(
    id: string,
    input: { params: Partial<Params>; answers: Record<string, string>; skip: boolean },
  ): Promise<Project>;
  patchSkeleton(id: string, skeleton: Skeleton): Promise<{ project: Project; checks: Checks }>;
  getChecks(id: string): Promise<Checks | null>;
  approve(id: string, input: { acceptIssues: boolean }): Promise<Project>;
  finishCheck(id: string): Promise<Project>;
  /** Повторить шаг, который не выполнился (у проекта задано error). */
  retry(id: string): Promise<Project>;
  setSourceDecision(id: string, sourceId: string, decision: SourceDecision | null): Promise<Project>;
  /** Создать планы лекций и слайды модуля (фоновый шаг, состояние в project.lectures). */
  createLectures(id: string, moduleId: string): Promise<Project>;
  getLectures(id: string): Promise<ModuleLectures[]>;
  getKit(id: string): Promise<KitView | null>;
  /** Переделать одну часть комплекта по замечанию методиста (фоновый шаг, состояние в project.regen). */
  regenerate(id: string, target: PartTarget, comment: string): Promise<Project>;
  /** Вернуть прежнюю версию части (номер из журнала project.edits). */
  revert(id: string, target: PartTarget, version: number): Promise<Project>;
  /** module нужен только для pptx: слайды выгружаются по одному модулю. */
  exportFile(id: string, format: ExportFormat, module?: string): Promise<{ filename: string; blob: Blob; stub: boolean }>;
  /** Форматы, которые сборка умеет выдавать. */
  readonly formats: ExportFormat[];
  /** Только для заглушки: вернуть демонстрационные данные к исходным. */
  resetDemo(): Promise<void>;
}
