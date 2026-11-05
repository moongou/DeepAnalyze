import { expect, test } from '@playwright/test';

const original = 'data = [1, 2]; print(data)\n';
const formatted = 'data = [1, 2]\nprint(data)\n';
const ledger = {
  tracking: 'tracked', active_run_id: 'run-a', revision: 2, run_status: 'active',
  tasks: [{ id: '5.2', name: '重点风险清单', description: '企业及报关单', parent_id: null,
    child_ids: [], status: 'blocked', reason: '缺少报关单清单', acceptance_detailed: true, requirements: [
      { id: 'enterprise', description: '企业清单', kind: 'artifact' },
      { id: 'declaration', description: '报关单清单', kind: 'artifact' },
    ], conclusions: [{ requirement_id: 'enterprise', evidence_ids: ['e1'], conclusion: '已提供企业清单' }] }],
  evidence: [{ id: 'e1', task_id: '5.2', kind: 'execution', summary: '企业 Top50', success: true, round_index: 42,
    artifacts: [{ path: 'generated/enterprise.csv', verified: true }] }],
};

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('deepanalyze.authToken', 'test-token'));
  await page.route('**/v1/task-execution?**', route => route.fulfill({ json: { ledger } }));
  await page.route('**/v1/code/format', async route => {
    expect(route.request().headers().authorization).toBe('Bearer test-token');
    expect(route.request().postDataJSON()).toEqual({ code: original, language: 'python' });
    await route.fulfill({ json: { original_code: original, formatted_code: formatted, status: 'formatted', changed: true } });
  });
});

test('task acceptance starts compact and expands downward by mouse or keyboard', async ({ page }) => {
  await page.goto('/e2e/task-readability');
  const panel = page.getByRole('region', { name: '任务执行与验收' });
  const trigger = panel.getByRole('button', { name: '任务执行与验收', exact: true });
  await expect(panel).toContainText('已验收 0 / 1');
  await expect(trigger).toHaveAttribute('aria-expanded', 'false');
  await expect(panel.getByText('重点风险清单')).not.toBeVisible();
  const closedHeight = (await panel.boundingBox())!.height;
  expect(closedHeight).toBeLessThan(76);
  await trigger.click();
  await expect(trigger).toHaveAttribute('aria-expanded', 'true');
  await expect(panel.getByText('重点风险清单')).toBeVisible();
  expect((await panel.boundingBox())!.height).toBeGreaterThan(closedHeight);
  await trigger.press('Space');
  await expect(trigger).toHaveAttribute('aria-expanded', 'false');
  await trigger.press('Enter');
  await expect(trigger).toHaveAttribute('aria-expanded', 'true');
});

test('switching sessions resets an expanded task acceptance panel to compact', async ({ page }) => {
  await page.route('**/v1/task-execution?**', route => route.fulfill({ json: { ledger: {
    ...ledger, active_run_id: route.request().url().includes('session-b') ? 'run-b' : 'run-a',
  } } }));
  await page.goto('/e2e/task-readability');
  const panel = page.getByRole('region', { name: '任务执行与验收' });
  const trigger = panel.getByRole('button', { name: '任务执行与验收', exact: true });
  await expect(panel).toContainText('已验收 0 / 1');
  await trigger.click();
  await expect(trigger).toHaveAttribute('aria-expanded', 'true');
  await page.getByRole('button', { name: '切换会话' }).click();
  await expect(panel).toContainText('已验收 0 / 1');
  await expect(trigger).toHaveAttribute('aria-expanded', 'false');
  await expect(panel.getByText('重点风险清单')).not.toBeVisible();
});

test('switching between untracked historical sessions also closes the details', async ({ page }) => {
  await page.route('**/v1/task-execution?**', route => route.fulfill({ json: { ledger: null } }));
  await page.goto('/e2e/task-readability');
  const panel = page.getByRole('region', { name: '任务执行与验收' });
  const trigger = panel.getByRole('button', { name: '任务执行与验收', exact: true });
  await expect(panel).toContainText('历史记录未跟踪');
  await trigger.click();
  await expect(trigger).toHaveAttribute('aria-expanded', 'true');
  await page.getByRole('button', { name: '切换会话' }).click();
  await expect(trigger).toHaveAttribute('aria-expanded', 'false');
});

test('formatted Python is a display copy and editing always uses original', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto('/e2e/task-readability');
  const code = page.getByTestId('readable-code');
  await expect(code.getByRole('button', { name: '排版' })).toHaveAttribute('aria-pressed', 'true');
  await expect(code.getByTestId('code-content')).toHaveText(/data = \[1, 2\][\s\S]*print\(data\)/);
  await expect(code.getByTestId('code-content')).not.toContainText(';');
  await code.getByRole('button', { name: '复制当前视图' }).click();
  await expect.poll(() => page.evaluate(() => navigator.clipboard.readText())).toBe(formatted);
  await code.getByRole('button', { name: '编辑原文' }).click();
  await expect(page.getByTestId('editor-original')).toHaveText(original);
  await code.getByRole('button', { name: '原文', exact: true }).click();
  await expect(code.getByTestId('code-content')).toContainText(';');
  await code.getByRole('button', { name: '自动换行' }).click();
  await expect(code.getByRole('button', { name: '自动换行' })).toHaveAttribute('aria-pressed', 'false');
});

test('unfinished streaming code never calls formatter', async ({ page }) => {
  let requests = 0;
  await page.route('**/v1/code/format', route => { requests += 1; return route.fulfill({ json: {} }); });
  await page.goto('/e2e/task-readability?streaming=1');
  await expect(page.getByTestId('readable-code')).toContainText('生成中');
  await expect(page.getByTestId('code-content')).toContainText(';');
  expect(requests).toBe(0);
});

test('formatter failure retains original and exposes one bounded attempt', async ({ page }) => {
  let requests = 0;
  await page.route('**/v1/code/format', route => { requests += 1; return route.fulfill({ status: 503, json: {} }); });
  await page.goto('/e2e/task-readability');
  await expect(page.getByTestId('readable-code')).toContainText('排版暂不可用，显示原文');
  await expect(page.getByTestId('code-content')).toContainText(';');
  await page.getByTestId('readable-code').getByRole('button', { name: '自动换行' }).click();
  expect(requests).toBe(1);
});

test('ledger shows server state, independent requirements and evidence', async ({ page }) => {
  await page.goto('/e2e/task-readability');
  const panel = page.getByRole('region', { name: '任务执行与验收' });
  await expect(panel).toContainText('已验收 0 / 1');
  await panel.getByRole('button', { name: '任务执行与验收', exact: true }).click();
  await panel.getByText('重点风险清单').click();
  await expect(panel).toContainText('企业清单');
  await expect(panel).toContainText('报关单清单');
  await expect(panel).toContainText('缺少报关单清单');
  await expect(panel).toContainText('企业 Top50');
  await expect(panel).toContainText('generated/enterprise.csv');
  await expect(panel).toContainText('已提供企业清单');
});

test('document acceptance explains normalized nonempty and format checks without claiming row or page counts', async ({ page }) => {
  const note = '文档按非空与格式验收；原 min_rows=1 不代表页数或条数核验。';
  await page.route('**/v1/task-execution?**', route => route.fulfill({ json: { ledger: { ...ledger,
    tasks: ledger.tasks.map(task => ({ ...task, requirements: [{ id: 'report', description: '分析报告 PDF',
      kind: 'artifact', artifact_suffix: '.pdf', min_rows: 0, declared_min_rows: 1, normalization_note: note }] })),
  } } }));
  await page.goto('/e2e/task-readability');
  const panel = page.getByRole('region', { name: '任务执行与验收' });
  await panel.getByRole('button', { name: '任务执行与验收', exact: true }).click();
  await panel.getByText('重点风险清单').click();
  await expect(panel).toContainText('分析报告 PDF');
  await expect(panel.getByRole('note').filter({ hasText: note })).toBeVisible();
  await expect(panel).toContainText('已验收 0 / 1');
});

test('malformed ledger stays visibly unavailable and never becomes completed', async ({ page }) => {
  await page.route('**/v1/task-execution?**', route => route.fulfill({ json: { ledger: { tracking: 'tracked', tasks: [{ id: 'unsafe', name: 'unsupported', status: 'complete' }] } } }));
  await page.goto('/e2e/task-readability');
  const panel = page.getByRole('region', { name: '任务执行与验收' });
  await expect(panel.getByRole('alert')).toHaveText('读取失败');
  await panel.getByRole('button', { name: '任务执行与验收', exact: true }).click();
  await expect(panel.getByRole('alert').filter({ hasText: '暂时无法读取任务账本' })).toBeVisible();
  await expect(panel).not.toContainText('已验收');
  await page.route('**/v1/task-execution?**', route => route.fulfill({ json: { ledger } }));
  await panel.getByRole('button', { name: '刷新', exact: true }).click();
  await expect(panel).toContainText('已验收 0 / 1');
  await expect(panel.getByRole('alert')).toHaveCount(0);
});

test('formatter response for another original is rejected without replacing visible code', async ({ page }) => {
  await page.route('**/v1/code/format', route => route.fulfill({ json: { original_code: 'other', formatted_code: 'unexpected()', status: 'formatted' } }));
  await page.goto('/e2e/task-readability');
  await expect(page.getByTestId('readable-code')).toContainText('排版暂不可用，显示原文');
  await expect(page.getByTestId('code-content')).toContainText(';');
  await expect(page.getByTestId('code-content')).not.toContainText('unexpected');
});

test('legacy history is explicitly untracked without claiming completion', async ({ page }) => {
  await page.route('**/v1/task-execution?**', route => route.fulfill({ json: { ledger: null } }));
  await page.goto('/e2e/task-readability');
  const panel = page.getByRole('region', { name: '任务执行与验收' });
  await expect(panel).toContainText('历史记录未跟踪');
  await expect(panel).not.toContainText('已验收');
});

test('switching sessions cannot display late ledger from the old session', async ({ page }) => {
  await page.route('**/v1/task-execution?**', async route => {
    if (route.request().url().includes('session-a')) {
      await new Promise(resolve => setTimeout(resolve, 700));
      await route.fulfill({ json: { ledger } }).catch(() => {});
    } else await route.fulfill({ json: { ledger: null } });
  });
  await page.goto('/e2e/task-readability');
  await page.getByRole('button', { name: '切换会话' }).click();
  await expect(page.getByRole('region', { name: '任务执行与验收' })).toContainText('历史记录未跟踪');
  await expect(page.getByRole('region', { name: '任务执行与验收' })).not.toContainText('重点风险清单');
});

test('active execution refreshes server acceptance and stopping performs a final refresh', async ({ page }) => {
  let reads = 0;
  await page.route('**/v1/task-execution?**', route => {
    reads += 1;
    const tasks = reads > 1 ? ledger.tasks.map(task => ({ ...task, status: 'completed', acceptance_verified: true, reason: '' })) : ledger.tasks;
    return route.fulfill({ json: { ledger: { ...ledger, tasks } } });
  });
  await page.goto('/e2e/task-readability');
  const panel = page.getByRole('region', { name: '任务执行与验收' });
  await expect(panel).toContainText('已验收 0 / 1');
  const trigger = panel.getByRole('button', { name: '任务执行与验收', exact: true });
  await trigger.click();
  await page.getByRole('button', { name: '切换执行状态' }).click();
  await expect(panel).toContainText('已验收 1 / 1');
  await expect(trigger).toHaveAttribute('aria-expanded', 'true');
  const beforeStop = reads;
  await page.getByRole('button', { name: '切换执行状态' }).click();
  await expect.poll(() => reads).toBeGreaterThan(beforeStop);
});

test('long Python keeps readable font, all content and local wrapping on a narrow screen', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route('**/v1/code/format', route => {
    const { code } = route.request().postDataJSON();
    return route.fulfill({ json: { original_code: code, formatted_code: code, status: 'unchanged', changed: false } });
  });
  await page.goto('/e2e/task-readability?long=1');
  const code = page.getByTestId('readable-code');
  await expect(code.getByTestId('code-content')).toContainText("print('完成')");
  await expect(code.locator('pre')).toHaveCSS('font-size', '14px');
  await expect(code.locator('pre')).toHaveCSS('line-height', '24px');
  await code.getByRole('button', { name: '自动换行' }).click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: '/tmp/deepanalyze-task-readability-mobile.png', fullPage: false });
});

test('stopping cancels only the already loaded run without waiting for cancellation', async ({ page }) => {
  let cancelled: unknown = null;
  await page.route('**/v1/task-execution/cancel', async route => {
    cancelled = route.request().postDataJSON();
    expect(route.request().headers().authorization).toBe('Bearer test-token');
    await new Promise(resolve => setTimeout(resolve, 600));
    await route.fulfill({ status: 409, json: {} });
  });
  await page.goto('/e2e/task-readability');
  await expect(page.getByRole('region', { name: '任务执行与验收' })).toContainText('已验收 0 / 1');
  await page.getByRole('button', { name: '停止任务' }).click();
  await expect(page.getByTestId('stop-state')).toHaveText('已立即停止本地请求');
  await expect.poll(() => cancelled).toEqual({ session_id: 'session-a', run_id: 'run-a' });
});

test('stopping untracked history never fetches a new run to cancel', async ({ page }) => {
  let cancelled = 0;
  await page.route('**/v1/task-execution?**', route => route.fulfill({ json: { ledger: null } }));
  await page.route('**/v1/task-execution/cancel', route => { cancelled += 1; return route.fulfill({ json: {} }); });
  await page.goto('/e2e/task-readability');
  await expect(page.getByRole('region', { name: '任务执行与验收' })).toContainText('历史记录未跟踪');
  await page.getByRole('button', { name: '停止任务' }).click();
  await expect(page.getByTestId('stop-state')).toHaveText('已立即停止本地请求');
  expect(cancelled).toBe(0);
});

test('a history page serializes all 23 format requests instead of losing blocks to concurrency limits', async ({ page }) => {
  let inFlight = 0;
  let peak = 0;
  let completed = 0;
  await page.route('**/v1/code/format', async route => {
    inFlight += 1;
    peak = Math.max(peak, inFlight);
    const { code } = route.request().postDataJSON();
    await new Promise(resolve => setTimeout(resolve, 30));
    await route.fulfill({ json: { original_code: code, formatted_code: code.replace('; ', '\n'), status: 'formatted', changed: true } });
    inFlight -= 1;
    completed += 1;
  });
  await page.goto('/e2e/task-readability?multi=1');
  await expect(page.getByTestId('readable-code')).toHaveCount(23);
  await expect.poll(() => completed).toBe(23);
  expect(peak).toBe(1);
  await expect(page.getByTestId('code-content').filter({ hasText: ';' })).toHaveCount(0);
});

test('a legacy task with only basic execution never claims full business acceptance', async ({ page }) => {
  await page.route('**/v1/task-execution?**', route => route.fulfill({ json: { ledger: { ...ledger,
    tasks: ledger.tasks.map(task => ({ ...task, acceptance_detailed: false, status: 'completed' })) } } }));
  await page.goto('/e2e/task-readability');
  const panel = page.getByRole('region', { name: '任务执行与验收' });
  await expect(panel).toContainText('已验收 0 / 1');
  await expect(panel).toContainText('基础执行核验 1 项');
  await panel.getByRole('button', { name: '任务执行与验收', exact: true }).click();
  await panel.getByText('重点风险清单').click();
  await expect(panel).toContainText('验收条件待细化');
  await expect(panel).not.toContainText('已验收 1 / 1');
  await expect(panel).toContainText('没有足够交付证据');
});

test('stale acceptance retains earlier conclusions without showing them as currently accepted', async ({ page }) => {
  await page.route('**/v1/task-execution?**', route => route.fulfill({ json: { ledger: { ...ledger,
    tasks: ledger.tasks.map(task => ({ ...task, status: 'awaiting_review', acceptance_verified: false, reason: '产物已变化，需要重新验收' })) } } }));
  await page.goto('/e2e/task-readability');
  const panel = page.getByRole('region', { name: '任务执行与验收' });
  await expect(panel).toContainText('已验收 0 / 1');
  await panel.getByRole('button', { name: '任务执行与验收', exact: true }).click();
  await panel.getByText('重点风险清单').click();
  await expect(panel).toContainText('既有核验记录');
  await expect(panel).toContainText('需重新验收');
  await expect(panel).toContainText('已提供企业清单');
  await expect(panel.getByText(/已验收 · 企业清单/)).toHaveCount(0);
});
