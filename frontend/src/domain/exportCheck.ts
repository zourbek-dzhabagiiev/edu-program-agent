import type { Project } from './types';

export type ExportCheck = 'passed' | 'remarks' | 'accepted';

export function exportCheck(project: Project): ExportCheck {
  if (project.knownIssues.length > 0) return 'accepted';
  const report = project.report;
  const status = (n: number) => report?.fullReport?.checklist.find((i) => i.number === n)?.status;
  // только то, что обещает «Проверка пройдена»: часы (1), покрытие (3, сомнения в ключах не в счёт), реквизиты (5)
  const passed =
    !!report &&
    report.assessmentCoverage.covered === report.assessmentCoverage.total &&
    status(1) === 'ok' &&
    (status(3) === 'ok' || status(3) === 'warn') &&
    status(5) === 'ok';
  return passed ? 'passed' : 'remarks';
}
