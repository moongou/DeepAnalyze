import { expect, test } from '@playwright/test';
import { observeStreamActivity, runtimeActivityStatus } from '../lib/runtime-stream-activity';

test('existing text is a baseline, not fresh activity', () => {
  const baseline = observeStreamActivity(null, 'run-a', 'answer:100', 0);
  expect(runtimeActivityStatus(240000, baseline, 240000, 15000)).toEqual({ idleMs: 240000, historyDelayed: false });
});

test('fresh text identifies lagging history without claiming stage completion', () => {
  const baseline = observeStreamActivity(null, 'run-a', 'answer:100', 0);
  const updated = observeStreamActivity(baseline, 'run-a', 'answer:120', 239000);
  expect(runtimeActivityStatus(240000, updated, 240000, 15000)).toEqual({ idleMs: 1000, historyDelayed: true });
  expect(observeStreamActivity(updated, 'run-a', 'answer:120', 245000)).toBe(updated);
  expect(runtimeActivityStatus(260000, updated, 260000, 15000)).toEqual({ idleMs: 21000, historyDelayed: false });
});

test('run changes and an inactive stream cannot carry activity forward', () => {
  const baseline = observeStreamActivity(null, 'run-a', 'answer:100', 0);
  const updated = observeStreamActivity(baseline, 'run-a', 'answer:120', 1000);
  const switched = observeStreamActivity(updated, 'run-b', 'answer:120', 2000);
  expect(switched?.changedAt).toBeNull();
  expect(observeStreamActivity(updated, 'run-a', undefined, 2000)).toBeNull();
  expect(runtimeActivityStatus(50000, null, 50000, 15000).historyDelayed).toBe(false);
});

test('fresh history remains healthy and invalid clocks never create negative durations', () => {
  const state = { runId: 'run-a', key: 'answer:120', changedAt: 2000 };
  expect(runtimeActivityStatus(1000, state, 3000, 15000)).toEqual({ idleMs: 1000, historyDelayed: false });
  expect(runtimeActivityStatus(1000, state, 1500, 15000).idleMs).toBe(0);
});
