import { expect, test } from '@playwright/test';
import { readFile } from 'node:fs/promises';

test('real file panel previews and downloads via same-origin without guessed directories', async ({ page }, testInfo) => {
  page.on('pageerror', error => { void testInfo.attach('browser-error', { body: error.message, contentType: 'text/plain' }); });
  const session = 'session_file_test';
  const csvPath = `/workspace-files/rfg/${session}/generated/报告.csv`;
  const bytes = Buffer.from('code,amount\n00101,12.30\n', 'utf8');
  const requests: string[] = [];
  page.on('request', request => requests.push(request.url()));
  await page.addInitScript(id => localStorage.setItem('sessionId', id), session);
  await page.route('**/auth/login', route => route.fulfill({ json: { access_token: 'file-test-token', username: 'rfg', session_id: session } }));
  const files = [
    { name: '报告.csv', path: 'generated/报告.csv', extension: 'csv', size: bytes.length, is_dir: false, download_url: csvPath },
    { name: 'data.parquet', path: 'data.parquet', extension: 'parquet', size: 120, is_dir: false, download_url: `/workspace-files/rfg/${session}/data.parquet` },
  ];
  await page.route('**/v1/files?*', route => route.fulfill({ json: { files } }));
  await page.route('**/v1/files/tree?*', route => route.fulfill({ json: { name: session, path: '', is_dir: true, children: files } }));
  await page.route('**/workspace-files/**', route => route.fulfill({ body: bytes, contentType: 'text/csv; charset=utf-8' }));
  await page.route('**/v1/datasets/preview?*', route => route.fulfill({ json: { columns: ['code'], rows: [{ code: '00101' }], total_rows: 1 } }));
  await page.goto('/');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await page.getByRole('button', { name: /^数据\s/ }).click();
  const csvButton = page.getByRole('button', { name: /报告\.csv/ }).last();
  await expect(csvButton).toBeVisible();
  await csvButton.click();
  await expect.poll(() => requests.some(url => decodeURI(new URL(url).pathname) === csvPath)).toBe(true);
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('00101,12.30');
  await page.keyboard.press('Escape');
  const downloadEvent = page.waitForEvent('download');
  await csvButton.locator('..').getByRole('button', { name: '下载', exact: true }).click();
  const download = await downloadEvent;
  expect(await readFile((await download.path())!)).toEqual(bytes);
  await page.getByRole('button', { name: /data\.parquet/ }).last().click();
  await expect(page.getByLabel('数据集受限样本预览')).toContainText('00101');
  const previewUrl = new URL(requests.find(url => url.includes('/v1/datasets/preview?'))!);
  expect(previewUrl.searchParams.get('path')).toBe('data.parquet');
  expect(requests.some(url => url.includes('/proxy?'))).toBe(false);
  expect(requests.some(url => url.includes('/workspace-files/workspace-files/'))).toBe(false);
  expect(requests.some(url => url.includes('/generated/data.parquet'))).toBe(false);
});
