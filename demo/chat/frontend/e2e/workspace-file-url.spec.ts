import { expect, test } from '@playwright/test';
import { normalizeWorkspaceFileUrl, workspaceFetchUrl } from '../lib/workspace-file-url';

test('managed paths are idempotent and retain exact dataset directories', () => {
  for (const path of ['/workspace-files/rfg/session_x/generated/a.pdf', '/workspace-files/rfg/session_x/data.parquet']) {
    expect(normalizeWorkspaceFileUrl(path)).toBe(path);
    expect(normalizeWorkspaceFileUrl(normalizeWorkspaceFileUrl(path))).toBe(path);
  }
  expect(normalizeWorkspaceFileUrl('workspace/rfg/session_x/data.parquet')).toBe('/workspace-files/rfg/session_x/data.parquet');
  expect(normalizeWorkspaceFileUrl('./workspace-files/rfg/session_x/data.parquet')).toBe('/workspace-files/rfg/session_x/data.parquet');
  expect(normalizeWorkspaceFileUrl('workspace-files/rfg/session_x/data.parquet')).toBe('/workspace-files/rfg/session_x/data.parquet');
  expect(normalizeWorkspaceFileUrl('./workspace/rfg/session_x/data.parquet?x=1#row=2')).toBe('/workspace-files/rfg/session_x/data.parquet?x=1#row=2');
  expect(normalizeWorkspaceFileUrl('/workspace-files/workspace/rfg/session_x/data.parquet')).toBe('/workspace-files/rfg/session_x/data.parquet');
});

test('old host workspace URLs use current file base without duplicate prefixes', () => {
  for (const host of ['http://localhost:8100', 'http://10.8.2.3:8200']) {
    expect(normalizeWorkspaceFileUrl(`${host}/workspace-files/rfg/session_x/a%20b.pdf?x=1#page=2`))
      .toBe('/workspace-files/rfg/session_x/a%20b.pdf?x=1#page=2');
  }
  expect(normalizeWorkspaceFileUrl('//old-host/workspace-files/rfg/session_x/a.pdf'))
    .toBe('/workspace-files/rfg/session_x/a.pdf');
  expect(normalizeWorkspaceFileUrl('/workspace-files/rfg/a.pdf', 'https://files.local/workspace-files'))
    .toBe('https://files.local/workspace-files/rfg/a.pdf');
});

test('real external links are preserved, including local services and inline media', () => {
  for (const url of ['https://example.com/report.pdf', 'http://localhost:9000/report.pdf', 'https://example.com/docs/session_notes.pdf', 'data:image/png;base64,AA', 'blob:https://app.local/123']) {
    expect(normalizeWorkspaceFileUrl(url)).toBe(url);
  }
});

test('same-origin preview and downloads never loop through backend proxy', () => {
  const origin = 'https://app.local:8420';
  expect(workspaceFetchUrl('/workspace-files/rfg/a.csv', origin, '/v1')).toBe('/workspace-files/rfg/a.csv');
  expect(workspaceFetchUrl(`${origin}/workspace-files/rfg/a.csv`, origin, '/v1')).toBe('/workspace-files/rfg/a.csv');
  expect(workspaceFetchUrl('https://external.example/a.csv', origin, '/v1'))
    .toBe('/v1/proxy?url=https%3A%2F%2Fexternal.example%2Fa.csv');
  expect(() => workspaceFetchUrl('javascript:alert(1)', origin, '/v1')).toThrow();
});
