import { describe, expect, it } from 'vitest';
import { exportCheck } from './exportCheck';
import type { CheckStatus, Project } from './types';

function project(statuses: Record<number, CheckStatus>, covered = 6, knownIssues: string[] = []) {
  const checklist = Object.entries({ 1: 'ok', 3: 'ok', 5: 'ok', ...statuses }).map(([number, status]) => ({ number: Number(number), status }));
  return {
    knownIssues: knownIssues.map((message) => ({ message })),
    report: { assessmentCoverage: { covered, total: 6 }, fullReport: { checklist } },
  } as unknown as Project;
}

describe('exportCheck', () => {
  it('passes when hours, coverage and requisites are fine', () => {
    expect(exportCheck(project({}))).toBe('passed');
  });

  it('ignores remarks the note does not claim anything about, and key doubts', () => {
    expect(exportCheck(project({ 2: 'warn', 3: 'warn', 4: 'warn', 7: 'warn' }))).toBe('passed');
  });

  it('does not pass when an outcome lacks assessment means', () => {
    expect(exportCheck(project({ 3: 'error' }, 5))).toBe('remarks');
    expect(exportCheck(project({}, 5))).toBe('remarks');
    expect(exportCheck(project({ 3: 'error' }))).toBe('remarks');
  });

  it('does not pass when hours or requisites have remarks', () => {
    expect(exportCheck(project({ 1: 'warn' }))).toBe('remarks');
    expect(exportCheck(project({ 5: 'warn' }))).toBe('remarks');
  });

  it('does not pass without a full report', () => {
    expect(exportCheck({ knownIssues: [], report: null } as unknown as Project)).toBe('remarks');
  });

  it('reports errors accepted at approval first', () => {
    expect(exportCheck(project({}, 6, ['Часы не сходятся']))).toBe('accepted');
  });
});
