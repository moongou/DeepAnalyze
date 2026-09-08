import { expect, test } from '@playwright/test';
import { activityIdleMs, observeActivity, isCurrentAnalysisCallback } from '../lib/analysis-activity-clock';
import { datasetExportOptions } from '../lib/dataset-export';

test('an old 480 minute observation never makes a new task stale', () => {
  const previous = observeActivity(null, 'old-run:1:2026-09-07T00:00:00', 0);
  expect(activityIdleMs(previous, previous.key, 480 * 60000)).toBe(480 * 60000);
  const key = 'new-run:1:2026-09-07T00:00:00';
  expect(activityIdleMs(previous, key, 480 * 60000)).toBe(0);
  const next = observeActivity(previous, key, 480 * 60000);
  expect(activityIdleMs(next, key, 480 * 60000 + 1000)).toBe(1000);
  expect(observeActivity(next, key, 480 * 60000 + 1000)).toBe(next);
});
test('server timezone or browser wall-clock jumps do not change local activity age', () => {
  const key = 'run:1:2026-09-07T00:00:00';
  const observation = observeActivity(null, key, 1234);
  expect(activityIdleMs(observation, key, 2234)).toBe(1000);
  expect(activityIdleMs(observation, 'run:2:2026-09-07T08:00:00+08:00', 2234)).toBe(0);
});
test('late old request and out-of-order history response cannot update a new run', () => {
  expect(isCurrentAnalysisCallback(1, 2, 3, 3)).toBe(false);
  expect(isCurrentAnalysisCallback(2, 2, 2, 3)).toBe(false);
  expect(isCurrentAnalysisCallback(2, 2, 3, 3)).toBe(true);
});
test('Parquet uses matching extension and rejects append; CSV and JSON remain available', () => {
  expect(datasetExportOptions('customs.csv', 'parquet', 'overwrite').filename).toBe('customs.parquet');
  expect(() => datasetExportOptions('customs', 'parquet', 'append')).toThrow('不支持追加');
  expect(datasetExportOptions('customs', 'csv', 'append').format).toBe('csv');
  expect(datasetExportOptions('customs', 'json', 'overwrite').filename).toBe('customs.json');
});
