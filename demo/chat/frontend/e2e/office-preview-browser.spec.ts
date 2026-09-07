import { expect, test } from '@playwright/test';

test('Office previews cancel closed requests and show local PDF with original download', async ({ page }) => {
  const session = 'session_office_preview';
  const names = ['甲报告.docx', '乙报告.pptx'];
  await page.addInitScript(sid => localStorage.setItem('sessionId', sid), session);
  await page.route('**/auth/login', route => route.fulfill({ json: { access_token: 'office-token', username: 'rfg', session_id: session } }));
  const files = names.map(name => ({ name, path: `generated/${name}`, size: 1000, is_dir: false, extension: name.split('.').pop(), download_url: `/workspace-files/rfg/${session}/generated/${encodeURIComponent(name)}` }));
  await page.route('**/v1/files**', route => route.fulfill({ json: route.request().url().includes('/tree') ? { name: '', path: '', is_dir: true, children: [{ name: 'generated', path: 'generated', is_dir: true, children: files }] } : { files } }));
  let firstRequested = false;
  await page.route('**/v1/office/preview**', async route => {
    expect(route.request().headers().authorization).toBe('Bearer office-token');
    const path = new URL(route.request().url()).searchParams.get('path');
    if (path?.endsWith('.docx')) {
      firstRequested = true;
      await new Promise(resolve => setTimeout(resolve, 1500));
      await route.fulfill({ status: 503, json: { detail: 'OLD_PREVIEW_ERROR' } });
    } else await route.fulfill({ contentType: 'application/pdf', body: '%PDF-1.4\n%%EOF' });
  });
  await page.goto('/');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await page.getByRole('button', { name: /甲报告.docx/ }).first().click();
  await expect.poll(() => firstRequested).toBe(true);
  await expect(page.getByRole('status').filter({ hasText: '正在本地生成预览' })).toBeVisible();
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: /乙报告.pptx/ }).first().click();
  await expect(page.locator('iframe[title="乙报告.pptx 文档预览"]')).toHaveAttribute('src', /^blob:/);
  await expect(page.getByRole('link', { name: '下载原文件' })).toHaveAttribute('href', /乙报告|%E4%B9%99/);
  await page.waitForTimeout(1800);
  await expect(page.getByText('OLD_PREVIEW_ERROR')).toHaveCount(0);
});

test('Excel renders a local print preview and supports retry after a conversion failure', async ({ page }) => {
  const session = 'session_excel_preview';
  const name = '数据.xlsx';
  await page.addInitScript(sid => localStorage.setItem('sessionId', sid), session);
  await page.route('**/auth/login', route => route.fulfill({ json: { access_token: 'office-token', username: 'rfg', session_id: session } }));
  const file = { name, path: `generated/${name}`, size: 1000, is_dir: false, extension: 'xlsx', download_url: `/workspace-files/rfg/${session}/generated/${encodeURIComponent(name)}` };
  await page.route('**/v1/files**', route => route.fulfill({ json: route.request().url().includes('/tree') ? { name: '', path: '', is_dir: true, children: [{ name: 'generated', path: 'generated', is_dir: true, children: [file] }] } : { files: [file] } }));
  let ready = false;
  await page.route('**/v1/office/preview**', route => !ready ? route.fulfill({ status: 503, json: { detail: '转换暂不可用' } }) : route.fulfill({ contentType: 'application/pdf', body: '%PDF-1.4\n%%EOF' }));
  await page.goto('/');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await page.getByRole('button', { name: /数据.xlsx/ }).first().click();
  await expect(page.getByText('转换暂不可用')).toBeVisible();
  ready = true;
  await page.getByRole('button', { name: '重试预览' }).click();
  await expect(page.locator('iframe[title="数据.xlsx 文档预览"]')).toHaveAttribute('src', /^blob:/);
  await expect(page.getByText(/表格打印视图/)).toBeVisible();
  await expect(page.getByRole('link', { name: '下载原文件' })).toHaveAttribute('download', name);
});

test('late text preview cannot overwrite a newer Office preview', async ({ page }) => {
  const session = 'session_office_preview';
  const names = ['甲报告.md', '乙报告.pptx'];
  await page.addInitScript(sid => localStorage.setItem('sessionId', sid), session);
  await page.route('**/auth/login', route => route.fulfill({ json: { access_token: 'office-token', username: 'rfg', session_id: session } }));
  const files = names.map(name => ({ name, path: `generated/${name}`, size: 1000, is_dir: false, extension: name.split('.').pop(), download_url: `/workspace-files/rfg/${session}/generated/${encodeURIComponent(name)}` }));
  await page.route('**/v1/files**', route => route.fulfill({ json: route.request().url().includes('/tree') ? { name: '', path: '', is_dir: true, children: [{ name: 'generated', path: 'generated', is_dir: true, children: files }] } : { files } }));
  let firstRequested = false;
  await page.route('**/workspace-files/**/generated/*.md', async route => {
    firstRequested = true;
    await new Promise(resolve => setTimeout(resolve, 1500));
    await route.fulfill({ contentType: 'text/plain', body: 'OLD_TEXT_PREVIEW' });
  });
  await page.route('**/v1/office/preview**', async route => {
    expect(route.request().headers().authorization).toBe('Bearer office-token');
    const path = new URL(route.request().url()).searchParams.get('path');
    if (path?.endsWith('.docx')) {
      firstRequested = true;
      await new Promise(resolve => setTimeout(resolve, 1500));
      await route.fulfill({ status: 503, json: { detail: 'OLD_PREVIEW_ERROR' } });
    } else await route.fulfill({ contentType: 'application/pdf', body: '%PDF-1.4\n%%EOF' });
  });
  await page.goto('/');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await page.getByRole('button', { name: /甲报告.md/ }).first().click();
  await expect.poll(() => firstRequested).toBe(true);

  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: /乙报告.pptx/ }).first().click();
  await expect(page.locator('iframe[title="乙报告.pptx 文档预览"]')).toHaveAttribute('src', /^blob:/);
  await expect(page.getByRole('link', { name: '下载原文件' })).toHaveAttribute('href', /乙报告|%E4%B9%99/);
  await page.waitForTimeout(1800);
  await expect(page.getByText('OLD_TEXT_PREVIEW')).toHaveCount(0);
  await expect(page.locator('iframe[title="乙报告.pptx 文档预览"]')).toHaveAttribute('src', /^blob:/);
});
