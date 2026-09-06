import { expect, test, type Page } from '@playwright/test';

const base = {
  id: 'run-1', prompt: '核查低价且持续增长，排除退运', status: 'draft', revision: 1,
  spec_version: 1, spec: { goal: '低价核查', source_ids: ['db'], constraints: [{ id: 'c1', text: '排除退运' }], assumptions: [] },
  steps: [{ id: 's1', title: '核对价格', status: 'pending', constraint_ids: ['c1'], tool: 'sql' }],
  evidence: [], findings: [], review: {}, report_markdown: '',
};
async function mock(page: Page) {
  let run = { ...base };
  await page.addInitScript(() => localStorage.setItem('deepanalyze.authToken', 'alice-token'));
  await page.route('**/v1/analysis-runs**', async route => {
    const url = new URL(route.request().url());
    const pathname = url.pathname;
    if (pathname.endsWith('/sources')) return route.fulfill({ json: { success: true, sources: [{ id: 'db', label: '业务库', db_type: 'sqlite' }] } });
    if (pathname.endsWith('/readiness')) return route.fulfill({ json: { success: true, ready: false, checks: [{ name: '模型', status: 'unavailable', detail: '请配置内网模型' }] } });
    if (pathname.endsWith('/start')) run = { ...run, status: 'running' };
    if (pathname.endsWith('/pause')) run = { ...run, status: 'paused' };
    if (pathname.endsWith('/resume')) run = { ...run, status: 'running' };
    if (pathname.endsWith('/spec')) run = { ...run, spec: route.request().postDataJSON().spec, spec_version: 2 };
    if (pathname.endsWith('/analysis-runs') && route.request().method() === 'GET') return route.fulfill({ json: { success: true, runs: [run] } });
    return route.fulfill({ json: { success: true, run } });
  });
  await page.route('**/v1/assurance-learning**', route => route.fulfill({ json: { success: true, candidates: [] } }));
}
test('report remains draft and task supports edits, start, pause and resume', async ({ page }) => {
  await mock(page); await page.goto('/analysis');
  await page.getByRole('button', { name: /核查低价且持续增长/ }).click();
  await expect(page.getByText('尚无可交付报告')).toBeVisible();
  await page.getByRole('button', { name: '任务说明书', exact: true }).click();
  await page.getByLabel('分析目标').fill('重点企业低价核查');
  await page.getByRole('button', { name: '保存说明书新版本' }).click();
  await expect(page.getByText('说明书版本 2', { exact: false })).toBeVisible();
  await page.getByRole('button', { name: '开始分析', exact: true }).click();
  await page.getByRole('button', { name: '暂停任务', exact: true }).click();
  await expect(page.getByRole('button', { name: '继续分析', exact: true })).toBeVisible();
  await page.getByRole('button', { name: '继续分析', exact: true }).click();
  await expect(page.getByRole('button', { name: '暂停任务', exact: true })).toBeVisible();
});
test('logout clears private run and narrow screen has no horizontal overflow', async ({ page }) => {
  await mock(page); await page.setViewportSize({ width: 390, height: 844 }); await page.goto('/analysis');
  await page.getByRole('button', { name: /核查低价且持续增长/ }).click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
  await page.evaluate(() => { localStorage.removeItem('deepanalyze.authToken'); window.dispatchEvent(new Event('storage')); });
  await expect(page.getByText('请先在主界面登录')).toBeVisible();
  await expect(page.getByText('核查低价且持续增长，排除退运', { exact: true })).toHaveCount(0);
});
test('creation uses saved source and current token, diagnostics remain actionable', async ({ page }) => {
  await mock(page); await page.goto('/analysis');
  await page.getByLabel('专项分析要求').fill('对比完整十二个月低价异常');
  await page.getByLabel('业务库').check();
  const request = page.waitForRequest(r => r.url().endsWith('/v1/analysis-runs') && r.method() === 'POST');
  await page.getByRole('button', { name: '创建专项分析' }).click();
  const req = await request;
  expect(req.headers().authorization).toBe('Bearer alice-token');
  expect(req.postDataJSON().source_ids).toEqual(['db']);
  await page.getByRole('button', { name: '运行自检' }).click();
  await expect(page.getByText('请配置内网模型')).toBeVisible();
});
