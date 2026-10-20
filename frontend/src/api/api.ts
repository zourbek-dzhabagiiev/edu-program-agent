import type { Checks, KitItemAction, KitItemValue, KitView, Metrics, ModuleLectures, Params, PartTarget, Project, Skeleton, SourceDecision } from '../domain/types';

export type ExportFormat = 'docx' | 'pptx' | 'gift' | 'moodle-xml' | 'csv' | 'json' | 'zip';

/** Контракт слоя данных. Форма совпадает с API из спецификации (раздел 8). */
export interface Api {
  /** Закрыт ли стенд ключом доступа и есть ли он уже у этого браузера. */
  authStatus(): Promise<{ required: boolean; ok: boolean }>;
  /** Войти по ключу доступа; при неверном ключе бросает ApiError с текстом для методиста. */
  login(token: string): Promise<void>;
  listProjects(): Promise<Project[]>;
  getProject(id: string): Promise<Project>;
  /** Удалить программу целиком: каркас, комплект, отчёт и историю правок. */
  deleteProject(id: string): Promise<void>;
  createProject(input: { text: string; files: File[] }): Promise<Project>;
  submitAnswers(
    id: string,
    input: { params: Partial<Params>; answers: Record<string, string>; skip: boolean },
  ): Promise<Project>;
  patchSkeleton(id: string, skeleton: Skeleton): Promise<{ project: Project; checks: Checks }>;
  /** Вернуть каркас, который предложил агент (только до утверждения). */
  resetSkeleton(id: string): Promise<{ project: Project; checks: Checks }>;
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
  getMetrics(id: string): Promise<Metrics>;
  /** Переделать одну часть комплекта по замечанию методиста (фоновый шаг, состояние в project.regen). */
  regenerate(id: string, target: PartTarget, comment: string): Promise<Project>;
  /** Ручная правка вопроса или задания без обращения к модели. */
  editItem(id: string, target: PartTarget, action: KitItemAction, value?: KitItemValue): Promise<Project>;
  /** Вернуть прежнюю версию части (номер из журнала project.edits). */
  revert(id: string, target: PartTarget, version: number): Promise<Project>;
  /** module нужен только для pptx: слайды выгружаются по одному модулю. */
  exportFile(id: string, format: ExportFormat, module?: string): Promise<{ filename: string; blob: Blob }>;
  /** Форматы, которые сборка умеет выдавать. */
  readonly formats: ExportFormat[];
}
