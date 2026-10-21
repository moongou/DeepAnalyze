import { expect, test } from '@playwright/test';
import { buildTaskSelectionSubmission } from '../lib/task-selection-submit';

test('task confirmation preserves hierarchy and detailed requirements without selecting another source', () => {
  const submission = buildTaskSelectionSubmission([
    { id: 'group', name: '价格核查', description: '排除退运', children: [
      { id: 'detail', name: '逐月比较', description: '以申报日期分月，保留前导零' },
      { id: 'excluded', name: '不执行', description: '不得出现在执行清单' },
    ] },
  ], new Set(['group', 'detail']), 'zh-CN');
  expect(submission.message).toContain('- [group] 价格核查');
  expect(submission.message).toContain('  - [detail] 逐月比较');
  expect(submission.message).toContain('以申报日期分月，保留前导零');
  expect(submission.message).not.toContain('不得出现在执行清单');
  expect(submission.options).toMatchObject({ bypassSourceSelectionDialog: true, sourceSelectionConfirmed: true });
  expect(submission.options).toHaveProperty('taskPlan.tasks.0.children.0.id', 'detail');
  expect(JSON.stringify(submission.options)).not.toContain('excluded');
});

test('selected child retains requirements when its grouping parent is not selected', () => {
  const submission = buildTaskSelectionSubmission([{ id: 'p', name: 'group', description: '', children: [{ id: 'c', name: 'Keep codes', description: 'Preserve 001' }] }], new Set(['c']), 'en');
  expect(submission.message).toContain('- [c] Keep codes');
  expect(submission.message).toContain('Preserve 001');
  expect(submission.message).not.toContain('[p]');
  expect(submission.options).toHaveProperty('taskPlan.tasks.0.id', 'c');
});

test('structured selection preserves independent artifact requirements and original immutable plan', () => {
  const nodes = [{ id: '5.2', name: '重点风险清单', description: '交付企业与报关单清单', requirements: [
    { id: 'enterprise', description: '企业清单', kind: 'artifact' as const, artifact_suffix: 'enterprise.csv', columns: ['企业代码'] },
    { id: 'declaration', description: '报关单清单', kind: 'artifact' as const, artifact_suffix: 'declaration.csv' },
  ] }];
  const before = JSON.stringify(nodes);
  const submission = buildTaskSelectionSubmission(nodes, new Set(['5.2']), 'zh');
  expect(submission.options).toHaveProperty('taskPlan.tasks.0.requirements.1.id', 'declaration');
  expect(JSON.stringify(nodes)).toBe(before);
});

test('selection preserves confirmed empty-result acceptance and rejects nonboolean flags', () => {
  const nodes = [{ id: 'rows', name: '零命中清单', description: '', requirements: [
    { id: 'csv', description: '允许真实零行', kind: 'artifact' as const, artifact_suffix: '.csv', columns: ['报关单号'], min_rows: 1, allow_empty: true },
  ] }];
  expect(buildTaskSelectionSubmission(nodes, new Set(['rows']), 'zh').options).toHaveProperty('taskPlan.tasks.0.requirements.0.allow_empty', true);
  const invalid = [{ ...nodes[0], requirements: [{ ...nodes[0].requirements[0], allow_empty: 'true' }] }];
  expect(() => buildTaskSelectionSubmission(invalid as any, new Set(['rows']), 'zh')).toThrow();
});
