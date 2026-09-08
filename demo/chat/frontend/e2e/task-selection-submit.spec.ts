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
  expect(submission.options).toEqual({ bypassSourceSelectionDialog: true, sourceSelectionConfirmed: true });
});

test('selected child retains requirements when its grouping parent is not selected', () => {
  const submission = buildTaskSelectionSubmission([{ id: 'p', name: 'group', description: '', children: [{ id: 'c', name: 'Keep codes', description: 'Preserve 001' }] }], new Set(['c']), 'en');
  expect(submission.message).toContain('- [c] Keep codes');
  expect(submission.message).toContain('Preserve 001');
  expect(submission.message).not.toContain('[p]');
});
