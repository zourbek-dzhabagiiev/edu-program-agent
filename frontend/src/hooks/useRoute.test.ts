import { describe, expect, it } from 'vitest';
import { backForProjects } from './useRoute';

describe('backForProjects', () => {
  it('запоминает проект с шагом, из которого открыли список', () => {
    expect(backForProjects('#/p/abc/export', '#/projects', null)).toBe('#/p/abc/export');
  });
  it('запоминает главную', () => {
    expect(backForProjects('#/', '#/projects', '#/p/abc')).toBe('#/');
    expect(backForProjects('', '#/projects', null)).toBe('#/');
  });
  it('не трогает запомненное при переходах вне списка и внутри списка', () => {
    expect(backForProjects('#/projects', '#/p/abc', '#/')).toBe('#/');
    expect(backForProjects('#/projects', '#/projects', '#/p/abc')).toBe('#/p/abc');
  });
});
