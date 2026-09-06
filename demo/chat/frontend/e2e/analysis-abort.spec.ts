import { test, expect } from '@playwright/test';
import { isAnalysisCancelled } from '../lib/analysis-stream';

test('stopping a pending body read is expected cancellation, not a console error', async () => {
  const controller = new AbortController();
  const body = new ReadableStream<Uint8Array>({
    start(stream) {
      controller.signal.addEventListener('abort', () => stream.error(new DOMException('BodyStreamBuffer was aborted', 'AbortError')));
    },
  });
  const reader = body.getReader();
  const pending = reader.read().catch(error => {
    if (isAnalysisCancelled(controller.signal)) return 'stopped';
    throw error;
  }).finally(() => reader.releaseLock());
  controller.abort();
  expect(await pending).toBe('stopped');
  expect(body.locked).toBe(false);
});

test('a new request and real network failures are not treated as cancelled', () => {
  const old = new AbortController();
  const current = new AbortController();
  old.abort();
  expect(isAnalysisCancelled(old.signal)).toBe(true);
  expect(isAnalysisCancelled(current.signal)).toBe(false);
});
