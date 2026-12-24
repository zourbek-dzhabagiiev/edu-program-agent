export type TemplateId = 'dpp_pk' | 'dop';

export type StepId = 'request' | 'clarify' | 'skeleton' | 'approve' | 'kit' | 'check' | 'export';
export type StepState = 'pending' | 'running' | 'decision' | 'error' | 'done';
export type Executor = 'human' | 'model' | 'code';

export const STEPS: { id: StepId; title: string; executor: Executor }[] = [
  { id: 'request', title: 'Запрос', executor: 'human' },
  { id: 'clarify', title: 'Уточнения', executor: 'model' },
  { id: 'skeleton', title: 'Каркас', executor: 'model' },
  { id: 'approve', title: 'Утверждение', executor: 'human' },
  { id: 'kit', title: 'Комплект', executor: 'model' },
  { id: 'check', title: 'Проверка', executor: 'code' },
  { id: 'export', title: 'Выгрузка', executor: 'code' },
];

export const TEMPLATE_NAMES: Record<TemplateId, string> = {
  dpp_pk: 'Повышение квалификации',
  dop: 'Общеразвивающая программа',
};

/** Названия с титульных листов образцов программ. */
export const TEMPLATE_FULL_NAMES: Record<TemplateId, string> = {
  dpp_pk: 'Дополнительная профессиональная программа повышения квалификации',
  dop: 'Дополнительная общеобразовательная общеразвивающая программа',
};

export type OutcomeKind = 'knowledge' | 'ability' | 'skill';

/** Кто создал элемент и чем он проверен: от этого зависит, сколько доверия он заслуживает. */
export type Provenance = 'code' | 'model' | 'model_reviewed' | 'methodist' | 'reference' | 'registry';

export const PROVENANCE_LABELS: Record<Provenance, string> = {
  code: 'Посчитано автоматически',
  model: 'Предложено агентом, проверено правилами',
  model_reviewed: 'Ключ подтверждён второй проверкой',
  methodist: 'Изменено вами',
  reference: 'Из ваших материалов',
  registry: 'Проверено по справочнику',
};

export interface Outcome {
  id: string;
  kind: OutcomeKind;
  text: string;
  provenance?: Provenance;
}

export interface Hours {
  lec: number;
  pr: number;
  lab: number;
  srs: number;
}
export type HoursField = keyof Hours;

export interface Topic {
  id: string;
  title: string;
  hours: Hours;
  outcomeIds: string[];
  provenance?: Provenance;
  hoursProvenance?: Provenance;
}

export interface Module {
  id: string;
  title: string;
  plannedHours: number;
  topics: Topic[];
  provenance?: Provenance;
}

export interface Competency {
  id: string;
  title: string;
  outcomeIds: string[];
  standard?: string;
  laborFunctions?: string[];
  laborFunctionNote?: string;
  /** reference: из приложенного профстандарта, registry: из справочника, пусто: не выбрано. */
  laborFunctionsSource?: '' | 'reference' | 'registry';
  provenance?: Provenance;
}

/** Выбранный для компетенций профстандарт с названиями функций (только то, что выбрано). */
export interface ProfStandardView {
  code: string;
  title: string;
  order: string;
  source: 'reference' | 'registry';
  fileName: string;
  status: 'confirmed' | 'unconfirmed';
  note: string;
  competencies: string[];
  functions: { code: string; title: string }[];
}

export interface Skeleton {
  goal: string;
  outcomes: Outcome[];
  competencies?: Competency[];
  modules: Module[];
  attestation: { form: string; hours: number; provenance?: Provenance };
  goalProvenance?: Provenance;
}

export interface Params {
  volume: number;
  form: string;
  attestation: string;
  audience: string;
  entryLevel: string;
}

export interface Constraints {
  /** Практики и лабораторные вместе не меньше N часов (из запроса методиста). */
  minPracticeHours?: number;
  /** Аттестация занимает ровно N часов (из запроса методиста). */
  attestationHours?: number;
  /** По запросу вся работа самостоятельная. */
  selfStudyOnly?: boolean;
  /** Срок, частота и длительность занятий, названные в запросе. */
  durationWeeks?: number;
  sessionsPerWeek?: number;
  sessionHours?: number;
}

export interface Question {
  id: string;
  label: string;
  hint: string;
  placeholder: string;
  required: boolean;
}

export type IssueCode =
  | 'hours.module'
  | 'hours.total'
  | 'hours.empty-topic'
  | 'constraint.practice'
  | 'coverage.outcome'
  | 'coverage.topic'
  | 'ref.unknown-outcome'
  | 'text.goal-empty'
  | 'text.outcome-empty'
  | 'text.topic-empty'
  | 'structure.module-empty'
  | 'structure.too-many-topics'
  | 'outcomes.kind-missing'
  | 'attestation.hours'
  | 'constraint.self-study'
  | 'competency.none'
  | 'competency.title-empty'
  | 'competency.empty'
  | 'competency.duplicate'
  | 'competency.unassigned'
  | 'competency.kinds';

export interface Issue {
  code: IssueCode;
  severity: 'error' | 'warn';
  message: string;
  where: { moduleId?: string; topicId?: string; field?: 'total' | 'row' };
}

export interface Checks {
  issues: Issue[];
  totals: {
    modules: Record<string, number>;
    sum: number;
    requested: number;
    contact: number;
    practice: number;
  };
  coverage: { covered: number; total: number };
}

export type SourceStatus = 'confirmed' | 'unconfirmed' | 'missing';
/** Решение методиста по источнику, который агент не смог подтвердить. */
export type SourceDecision = 'verified' | 'keep' | 'exclude';

export interface Source {
  id: string;
  title: string;
  note: string;
  status: SourceStatus;
  decision?: SourceDecision;
}

/** Источники, по которым методист ещё не принял решение. */
export const pendingSources = (sources: Source[]): Source[] =>
  sources.filter((s) => s.status !== 'confirmed' && !s.decision);

export type CheckStatus = 'ok' | 'todo' | 'warn' | 'error';

export interface ChecklistItem {
  number: number;
  title: string;
  status: CheckStatus;
  message: string;
  details: Record<string, unknown>;
}

/** Полный отчёт самопроверки с бэкенда (GET /projects/{id}/report). В демонстрационных данных его нет. */
export type RequirementStatus = 'done' | 'partial' | 'todo' | 'not_done' | 'manual';

export interface FullReport {
  verdict: CheckStatus;
  /** Сводка пунктов автопроверки (считает код). */
  summary?: { total: number; ok: number; todo: number; warn: number; error: number };
  /** Что методист подтверждает сам: ключи, акты, реквизиты, литература. */
  toConfirm?: { kind: string; text: string; items: string[] }[];
  requirements?: { text: string; status: RequirementStatus; note: string }[];
  checklist: ChecklistItem[];
  assumptions: { field: string; question: string; value: string; note: string }[];
  knownIssues: string[];
}

export interface CompetencyMapOutcome {
  id: string;
  kind: OutcomeKind;
  text: string;
  topics: { id: string; title: string; moduleId: string }[];
  lectureTopics: string[];
  questions: string[];
  finalTest: string[];
  tasks: string[];
  attestationCriteria: number[];
  means: number;
  status: 'ok' | 'todo' | 'error';
  problems: string[];
}

export interface CompetencyMap {
  competencies: {
    id: string;
    title: string;
    status: 'ok' | 'todo' | 'error';
    laborFunctions: string[];
    laborFunctionNote: string;
    standard?: string;
    standardTitle?: string;
    laborFunctionDetails?: { code: string; title: string }[];
    laborFunctionsSource?: '' | 'reference' | 'registry';
    laborFunctionsStatus?: '' | 'confirmed';
    outcomes: CompetencyMapOutcome[];
  }[];
  summary: { competencies: number; outcomes: number; outcomesWithTopic: number; outcomesWithEnoughMeans: number };
}

export interface Report {
  competencyMap?: CompetencyMap;
  sources: Source[];
  assessmentCoverage: { covered: number; total: number };
  templateSections: { template: TemplateId; filled: boolean };
  fullReport?: FullReport;
}

export interface LectureState {
  status: 'running' | 'done' | 'error';
  /** Проверка прошла без замечаний; при false лекции созданы, но в error сказано, что исправить. */
  ok?: boolean;
  /** Ждёт своей очереди: другой тяжёлый шаг уже выполняется. */
  queued?: boolean;
  topics?: number;
  slides?: number;
  error?: string | null;
}

export interface Slide {
  kind: string;
  title: string;
  bullets: string[];
  code: string;
  notes: string;
}

export interface Lecture {
  topicId: string;
  title: string;
  minutes: number;
  outcomeIds: string[];
  plan: { stage: string; share: number; minutes: number; content: string }[];
  slides: Slide[];
  checkQuestions: string[];
}

export interface ModuleLectures {
  moduleId: string;
  moduleTitle?: string;
  lectures: Lecture[];
  ok: boolean;
  errors: string[];
}

/** Часть комплекта, которую можно переделать отдельно. */
export type PartKind = 'module_tests' | 'task' | 'lectures' | 'question';
export interface PartTarget {
  kind: PartKind;
  id: string;
}

export type Difficulty = 'basic' | 'medium' | 'advanced';

export interface KitQuestion {
  id: string;
  text: string;
  options: string[];
  answer: number;
  outcomeId: string;
  difficulty: Difficulty;
  explanation?: string;
  /** Замечание второй проверки: ключ вызывает сомнение. */
  review?: string;
  excludedBy?: 'methodist';
  provenance?: Provenance;
}

export interface KitTask {
  id: string;
  title: string;
  description: string;
  materials?: string;
  topicIds?: string[];
  outcomeIds: string[];
  /** У заданий старых проектов веса нет. */
  criteria: { text: string; weight?: number; points: number }[];
  review?: string;
  provenance?: Provenance;
}

export interface KitModule {
  moduleId: string;
  questions: KitQuestion[];
  /** Вопросы, исключённые из комплекта (агентом из-за сомнения в ключе или методистом). */
  quarantined?: KitQuestion[];
  tasks: KitTask[];
  /** Почему модуль или его часть не создались. */
  errors?: string[];
}

export interface KitView {
  modules: KitModule[];
}

export type KitItemAction = 'edit' | 'exclude' | 'restore';
export type KitItemValue = Record<string, unknown>;

export interface PartEdit {
  op: 'regenerate' | 'revert' | 'manual';
  kind: PartKind;
  id: string;
  comment: string;
  /** Номер сохранённой прежней версии: по нему работает «Вернуть прежнюю версию». */
  version: number;
  at: number;
}

export interface Usage {
  tokensIn: number;
  tokensOut: number;
  rub: number;
}

export interface StepRecord {
  step: string;
  label: string;
  startedAt: number;
  seconds: number;
  calls: number;
  tokensIn: number;
  tokensOut: number;
  rub: number;
}

/** Метрики проекта, их считает бэкенд (GET /projects/{id}/metrics). */
export interface Metrics {
  generation: { seconds: number; rub: number; tokensIn: number; tokensOut: number; calls: number; steps: StepRecord[] };
  methodist: {
    skeletonMinutes: number | null;
    kitMinutes: number | null;
    edits: { skeleton: number; regenerated: number; manual: number; reverted: number };
  };
  quality: {
    checksOk: number | null;
    checksTotal: number | null;
    outcomesWithTopic: number | null;
    outcomesWithEnoughMeans: number | null;
    outcomesTotal: number | null;
    keysConfirmed: number | null;
    keysTotal: number | null;
    quarantined: number | null;
    sourcesConfirmed: number | null;
    sourcesTotal: number | null;
    sectionsFilled: number | null;
    sectionsTotal: number | null;
    toConfirm: number | null;
  };
  effect: {
    manualHoursMin: number;
    manualHoursMax: number;
    agentHours: number;
    savedHoursMin: number;
    savedHoursMax: number;
    methodistMeasured: boolean;
    basis: string;
  };
}

export interface ProjectFile {
  format: 'docx' | 'pptx' | 'gift' | 'moodle-xml' | 'csv' | 'json';
}

/** Файл-референс после разбора на сервере (текст не передаётся). */
export interface ReferenceInfo {
  name: string;
  kind: string;
  chars: number;
  pages: number | null;
  warnings: string[];
  standards: string[];
  mismatches?: string[];
}

export interface Project {
  id: string;
  title: string;
  createdAt: number;
  scenario: string;
  requestText: string;
  references: ReferenceInfo[];
  /** Поле параметров -> имена файлов, из которых агент его взял. */
  paramSources?: Record<string, string>;
  /** Что агент поправил при разборе запроса, например объём из текста. */
  paramNotes?: string[];
  template: TemplateId | null;
  templateReason: string;
  params: Params;
  constraints: Constraints;
  questions: Question[];
  answers: Record<string, string>;
  clarifySkipped: boolean;
  skeleton: Skeleton | null;
  /** Профстандарты, выбранные для компетенций (ДПП). */
  profstandards?: ProfStandardView[];
  knownIssues: Issue[];
  stage: StepId;
  /** Шаг выполняется моделью или кодом; в это время runningUntil и nextStage заданы. */
  running: boolean;
  /** Шаг ждёт в очереди: другой комплект уже собирается. */
  queued?: boolean;
  runningUntil: number;
  /** Когда шаг начался (мс) и прогресс по частям; поля заполняет сервер. */
  startedAt?: number;
  progress?: { done: number; total: number; label: string } | null;
  version?: number;
  nextStage: StepId | null;
  report: Report | null;
  /** Планы лекций и слайды по модулям (ключ: id модуля). */
  lectures?: Record<string, LectureState>;
  /** Часть комплекта, которая переделывается сейчас (или не удалась). */
  regen?: { kind: PartKind; id: string; status: 'running' | 'error'; error: string | null } | null;
  /** Журнал точечных правок комплекта. */
  edits?: PartEdit[];
  usage: Usage;
  /** Причина, по которой шаг не выполнен; пока она задана, шаг можно повторить. */
  error?: string | null;
}

export type ProjectStatusLabel = { state: StepState; label: string };
