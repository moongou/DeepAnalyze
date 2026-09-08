import { expect, test } from '@playwright/test';
import { buildAnalysisRetry, createAnalysisRetryContext } from '../lib/analysis-retry';

test('retry retains the submitted interactive mode and source selection', () => {
  const ids = ['customs'];
  const context = createAnalysisRetryContext('alice:session-1', 'interactive', ids);
  ids.push('other');
  const retry = buildAnalysisRetry(context, 'alice:session-1');
  expect(retry?.options).toEqual({
    bypassSourceSelectionDialog: true, isRetry: true,
    sourceSelectionConfirmed: true, confirmedSelectedDbSourceIds: ['customs'],
    confirmedAnalysisMode: 'interactive',
  });
  expect(retry?.message).toContain('已确认的任务清单');
});

test('a retry cannot reuse another account or session request', () => {
  const context = createAnalysisRetryContext('alice:session-1', 'interactive', ['customs']);
  expect(buildAnalysisRetry(context, 'alice:session-2')).toBeNull();
  expect(buildAnalysisRetry(context, 'bob:session-1')).toBeNull();
  expect(buildAnalysisRetry(null, 'alice:session-1')).toBeNull();
});

test('automatic analysis retry preserves its mode and file-only data source', () => {
  const retry = buildAnalysisRetry(createAnalysisRetryContext('a:s', 'full_agent', []), 'a:s');
  expect(retry?.options.confirmedAnalysisMode).toBe('full_agent');
  expect(retry?.options.confirmedSelectedDbSourceIds).toEqual([]);
});
