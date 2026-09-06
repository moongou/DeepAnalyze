import { expect, test } from '@playwright/test';

test('newly observed run with an eight hour server clock offset does not immediately report a stall', async ({ page }) => {
  const timestamp = new Date(Date.now() - 480 * 60000).toISOString();
  const run = { run_id: 'clock-skew-run', session_id: 'session_clock_test', status: 'running', started_at: timestamp, updated_at: timestamp, event_count: 1, last_stage: 'llm', last_event: 'llm_request_started' };
  const events = [{ run_id: run.run_id, sequence: 1, timestamp, stage: 'llm', event: 'llm_request_started', status: 'info', message: '当前模型请求已开始' }];
  await page.addInitScript(() => localStorage.setItem('sessionId', 'session_clock_test'));
  await page.route('**/auth/login', route => route.fulfill({ json: { access_token: 'clock-token', username: 'rfg', session_id: 'session_clock_test' } }));
  await page.route('**/v1/analysis/history**', route => route.fulfill({ json: route.request().url().includes('/clock-skew-run') ? { success: true, run, events } : { success: true, runs: [run] } }));
  await page.goto('/');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await expect(page.getByText('clock-skew-run', { exact: true })).toBeVisible({ timeout: 15000 });
  await expect(page.getByText(/480\.\d+ min 本页未观察到事件更新/)).toHaveCount(0);
  await expect(page.getByText(/最近 .* 内本页观察到事件更新/)).toBeVisible();
});

test('late history detail from the previous run does not replace the newer run', async ({ page }) => {
  const timestamp = new Date().toISOString();
  const oldRun = { run_id: 'previous-run', session_id: 'session_order_test', status: 'running', updated_at: timestamp, event_count: 1, last_stage: 'llm' };
  const newRun = { ...oldRun, run_id: 'newest-run', event_count: 2 };
  let listCount = 0;
  let oldDetailReturned = false;
  await page.addInitScript(() => localStorage.setItem('sessionId', 'session_order_test'));
  await page.route('**/auth/login', route => route.fulfill({ json: { access_token: 'order-token', username: 'rfg', session_id: 'session_order_test' } }));
  await page.route('**/v1/analysis/history**', async route => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith('/previous-run')) {
      await new Promise(resolve => setTimeout(resolve, 2200));
      await route.fulfill({ json: { success: true, run: oldRun, events: [] } });
      oldDetailReturned = true;
    } else if (path.endsWith('/newest-run')) {
      await route.fulfill({ json: { success: true, run: newRun, events: [] } });
    } else {
      listCount += 1;
      await route.fulfill({ json: { success: true, runs: [listCount === 1 ? oldRun : newRun] } });
    }
  });
  await page.goto('/');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await expect(page.getByText('newest-run', { exact: true })).toBeVisible({ timeout: 15000 });
  await expect.poll(() => oldDetailReturned, { timeout: 15000 }).toBe(true);
  await page.waitForTimeout(300);
  await expect(page.getByText('newest-run', { exact: true })).toBeVisible({ timeout: 15000 });
  await expect(page.getByText('previous-run', { exact: true })).toHaveCount(0);
});
