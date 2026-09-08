import { expect, test } from '@playwright/test';
import { extractStreamingDelta } from '../lib/streaming-delta';
import { datasetRelativePath } from '../lib/dataset-preview';

test('SSE metadata and heartbeat never appear as generated prose', () => {
  for (const line of ['event: message', 'id: 123', 'retry: 5000', ': ping', 'data: [DONE]']) {
    expect(extractStreamingDelta(line)).toBeNull();
  }
});
test('NDJSON and SSE content preserve partial control tags for accumulation', () => {
  const parts = ['<Ana', 'lyze>金额', '001.20</Analyze>'];
  const lines = parts.map(content => `data: ${JSON.stringify({ choices: [{ delta: { content } }] })}`);
  expect(lines.map(extractStreamingDelta).join('')).toBe('<Analyze>金额001.20</Analyze>');
  expect(extractStreamingDelta('{"token":"你好"}')).toBe('你好');
  expect(extractStreamingDelta('普通文本')).toBe('普通文本');
});
test('Parquet preview uses actual session relative path, preserving subdirectories', () => {
  expect(datasetRelativePath('/workspace-files/workspace/alice/session_1/generated/a%20b/data.parquet', 'session_1')).toBe('generated/a b/data.parquet');
  expect(datasetRelativePath('/workspace-files/workspace/session_1/session_1/generated/data.parquet', 'session_1')).toBe('generated/data.parquet');
  expect(() => datasetRelativePath('/workspace/alice/session_2/generated/data.parquet', 'session_1')).toThrow();
  expect(() => datasetRelativePath('/workspace/session_1/generated/a%2Fb.parquet', 'session_1')).toThrow();
});
