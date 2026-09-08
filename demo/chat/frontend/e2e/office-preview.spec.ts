import { expect, test } from '@playwright/test';
import { isOfficePreview, officePreviewUrl, readOfficePreview } from '../lib/office-preview';

test('Office formats and encoded session paths use local conversion', () => {
  for (const extension of ['doc', 'docx', 'ppt', 'pptx', 'xls', 'xlsx', 'ods', 'odt', 'odp', 'rtf']) expect(isOfficePreview(extension)).toBe(true);
  expect(isOfficePreview('pdf')).toBe(false);
  const url = new URL(officePreviewUrl('/workspace-files/rfg/session_test/generated/报告.xlsx', 'session_test'), 'http://localhost');
  expect(url.pathname).toBe('/v1/office/preview');
  expect(url.searchParams.get('path')).toBe('generated/报告.xlsx');
  expect(() => officePreviewUrl('/workspace-files/rfg/session_other/report.docx', 'session_test')).toThrow();
});
test('conversion failures and invalid payloads never display as PDF', async () => {
  await expect(readOfficePreview(new Response(JSON.stringify({ detail: '转换超时，请重试' }), { status: 503 }))).rejects.toThrow('转换超时');
  await expect(readOfficePreview(new Response('<html>login</html>', { headers: { 'content-type': 'text/html' } }))).rejects.toThrow('PDF');
  const blob = await readOfficePreview(new Response('%PDF-1.4', { headers: { 'content-type': 'application/pdf' } }));
  expect(blob.type).toBe('application/pdf');
});

test('conversion polling waits for PDF and cancellation interrupts backoff', async () => {
  const { fetchOfficePreview } = await import('../lib/office-preview');
  let calls = 0;
  const fetcher = async () => ++calls === 1
    ? new Response(JSON.stringify({ status: 'converting' }), { status: 202 })
    : new Response('%PDF', { headers: { 'content-type': 'application/pdf' } });
  const blob = await fetchOfficePreview('/v1/office/preview', '', new AbortController().signal, fetcher as typeof fetch, 1);
  expect(blob.type).toBe('application/pdf');
  expect(calls).toBe(2);
  const controller = new AbortController();
  const pending = fetchOfficePreview('/v1/office/preview', '', controller.signal, async () => new Response('{}', { status: 202 }));
  controller.abort();
  await expect(pending).rejects.toThrow();
});
