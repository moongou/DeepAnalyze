import { expect, test, type Page } from '@playwright/test';

const resources = [
  { resource_id: 'llm-one', resource_name: '模型一', model_name: 'model-1', eligible: true },
  { resource_id: 'llm-two', resource_name: '模型二', model_name: 'model-2', eligible: true },
];
const connection = { id: 'hub_db-one', dbType: 'postgresql', label: 'Hub / 测试业务库',
  config: { connection_mode: 'hub', hub_resource_id: 'db-one', hub_task: 'analysis', database: 'reports' } };

async function setup(page: Page) {
  await page.addInitScript(() => localStorage.setItem('deepanalyze.authToken', 'hub-test-token'));
  await page.route('**/v1/resource-connections/databases', route => {
    expect(route.request().headers().authorization).toBe('Bearer hub-test-token');
    return route.request().method() === 'POST'
      ? route.fulfill({ json: { success: true, connection } })
      : route.fulfill({ json: { connections: [{ resource_id: 'db-one', resource_name: '测试业务库', db_type: 'postgresql', database: 'reports', eligible: true }] } });
  });
}

test('model selection is editable, persists only after success and can follow the Hub default again', async ({ page }) => {
  await setup(page);
  let selected = 'llm-one';
  let fail = true;
  await page.route('**/v1/resource-connections/models', route => {
    expect(route.request().headers().authorization).toBe('Bearer hub-test-token');
    if (route.request().method() === 'PUT') {
      expect(route.request().postDataJSON().task).toBe('analysis');
      if (fail) return route.fulfill({ status: 409, json: { detail: '模型绑定已变化，请刷新' } });
      selected = route.request().postDataJSON().resource_id;
      return route.fulfill({ json: { success: true } });
    }
    return route.fulfill({ json: { roles: Object.fromEntries(['analysis', 'chat', 'parser'].map(task => [task,
      { resources, primary: resources[0], selected_resource_id: task === 'analysis' ? selected : '' }])) } });
  });
  await page.goto('/e2e/hub-resource-connections');
  await page.getByLabel('分析模型', { exact: true }).selectOption('llm-two');
  await page.getByRole('button', { name: '保存分析模型' }).click();
  await expect(page.getByRole('region', { name: 'Hub 模型选择' }).getByRole('alert')).toHaveText('模型绑定已变化，请刷新');
  expect(selected).toBe('llm-one');
  await page.getByRole('button', { name: '刷新模型' }).click();
  await expect(page.getByLabel('分析模型', { exact: true })).toHaveValue('llm-one');
  fail = false;
  await page.getByLabel('分析模型', { exact: true }).selectOption('llm-two');
  await page.getByRole('button', { name: '保存分析模型' }).click();
  await expect.poll(() => selected).toBe('llm-two');
  await page.getByRole('button', { name: '刷新模型' }).click();
  await expect(page.getByLabel('分析模型', { exact: true })).toHaveValue('llm-two');
  await page.getByLabel('分析模型', { exact: true }).selectOption('');
  await page.getByRole('button', { name: '保存分析模型' }).click();
  await expect.poll(() => selected).toBe('');
});

test('Hub database selection saves only a resource reference and the common database path uses it', async ({ page }) => {
  await setup(page);
  await page.route('**/v1/resource-connections/models', route => route.fulfill({ json: { roles: {} } }));
  let tested: Record<string, unknown> | undefined;
  await page.route('**/v1/database/test', route => {
    expect(route.request().headers().authorization).toBe('Bearer hub-test-token');
    tested = route.request().postDataJSON();
    return route.fulfill({ json: { success: true, query_ok: true, metadata_readable: true } });
  });
  await page.goto('/e2e/hub-resource-connections');
  await page.getByLabel('Hub 数据库', { exact: true }).selectOption('db-one');
  await page.getByRole('button', { name: '添加 / 更新为分析数据源' }).click();
  await expect(page.getByTestId('saved-connection')).toHaveText(JSON.stringify(connection));
  await page.getByRole('button', { name: '测试当前数据源' }).click();
  await expect(page.getByTestId('database-tested')).toHaveText('查询就绪');
  expect(tested).toEqual({ db_type: 'postgresql', config: connection.config });
  await expect(page.getByText('Hub 普通查询最多返回 50 行', { exact: false })).toBeVisible();
});

test('late database structure responses cannot update a new session', async ({ page }) => {
  await setup(page);
  await page.route('**/v1/resource-connections/models', route => route.fulfill({ json: { roles: {} } }));
  let release: (() => void) | undefined;
  await page.route('**/v1/database/context/load', async route => {
    await new Promise<void>(resolve => { release = resolve; });
    await route.fulfill({ json: { success: true, table_count: 88, column_count: 99 } });
  });
  await page.goto('/e2e/hub-resource-connections');
  await page.getByLabel('Hub 数据库', { exact: true }).selectOption('db-one');
  await page.getByRole('button', { name: '添加 / 更新为分析数据源' }).click();
  await expect(page.getByTestId('saved-connection')).not.toBeEmpty();
  await page.getByRole('button', { name: '读取当前结构' }).click();
  await expect.poll(() => Boolean(release)).toBe(true);
  await page.getByRole('button', { name: '切换会话' }).click();
  release?.();
  await expect(page.getByTestId('database-context')).toBeEmpty();
  await expect(page.getByTestId('saved-connection')).toBeEmpty();
});

test('main interface shows the active Hub model and refreshes it after changing the saved selection', async ({ page }, testInfo) => {
  await page.route('**/v1/**', route => route.fulfill({ json: { success: true, files: [], connections: [], items: [], sources: [], settings: {}, stats: {}, requirements: [], registered: true } }));
  await setup(page);
  await page.route('**/auth/login', route => route.fulfill({ json: { access_token: 'hub-test-token', username: 'rfg', session_id: 'hub-main' } }));
  let selected = 'llm-one';
  await page.route('**/v1/resource-connections/models', route => {
    if (route.request().method() === 'PUT') {
      selected = route.request().postDataJSON().resource_id;
      return route.fulfill({ json: { success: true } });
    }
    return route.fulfill({ json: { roles: Object.fromEntries(['analysis', 'chat', 'parser'].map(task => [task,
      { resources, primary: resources[0], selected_resource_id: selected }])) } });
  });
  await page.goto('/');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  const modelButton = page.getByRole('button', { name: '选择 Hub 模型', exact: true });
  await expect(modelButton).toHaveText('Hub · 模型一');
  await modelButton.click();
  await page.getByLabel('分析模型', { exact: true }).selectOption('llm-two');
  await page.getByRole('button', { name: '保存分析模型' }).click();
  await expect.poll(() => selected).toBe('llm-two');
  await expect(page.getByText('模型选择已保存，后续调用使用此路由。', { exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('hub-model-settings.png'), animations: 'disabled' });
  await page.keyboard.press('Escape');
  await expect(modelButton).toHaveText('Hub · 模型二');
  let submitted: Record<string, unknown> | undefined;
  await page.route('**/v1/chat/completions', route => {
    submitted = route.request().postDataJSON();
    return route.fulfill({ contentType: 'application/x-ndjson', body: JSON.stringify({ choices: [{ delta: { content: 'Hub 聊天回复' } }] }) + '\n' });
  });
  await page.getByRole('button', { name: '切换聊天或分析模式' }).click();
  await page.getByRole('menuitem', { name: '只是聊天', exact: true }).click();
  await page.getByRole('textbox', { name: '分析指令输入框' }).fill('你好');
  await page.getByRole('textbox', { name: '分析指令输入框' }).press('Enter');
  await expect.poll(() => submitted?.conversation_mode).toBe('chat');
  expect(submitted?.model).toBe('hub-route');
  expect(submitted?.model_provider).toMatchObject({ providerType: 'hub', hub_task: 'chat', hub_resource_id: 'llm-two', apiKey: '' });
  await expect(page.getByText('Hub 聊天回复', { exact: false })).toBeVisible();
  await page.getByTitle('系统设置', { exact: true }).first().click();
  await page.getByRole('tab', { name: '数据库设置', exact: true }).click();
  await page.getByRole('button', { name: 'Hub 连接', exact: true }).click();
  await expect(page.getByLabel('Hub 数据库', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: '测试连接', exact: true })).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Hub 连接', exact: true })).toHaveAttribute('aria-pressed', 'true');
  await page.screenshot({ path: testInfo.outputPath('hub-database-settings.png'), animations: 'disabled' });
  await page.getByRole('button', { name: '本机连接', exact: true }).click();
  await expect(page.getByLabel('主机名 / 地址', { exact: true })).toBeVisible();
});

test('a reachable Hub database with a failed query is never marked ready', async ({ page }) => {
  await setup(page);
  await page.route('**/v1/resource-connections/models', route => route.fulfill({ json: { roles: {} } }));
  await page.route('**/v1/database/test', route => route.fulfill({ json: { success: true, query_ok: false, metadata_readable: true,
    message: '连接可达，但查询验证未通过。' } }));
  await page.route('**/v1/resource-connections/databases/test', route => route.fulfill({ json: { success: false, verification: {
    status: 'failed', tested_at: '2026-10-27T03:10:00Z', latency_ms: 12, resource_id: 'db-one',
    message: '连接可达，查询验证未通过，请检查 Hub 数据库权限。', checks: [{ stage: 'query', status: 'failed', message: '只读查询权限不足。' }],
  } } }));
  await page.goto('/e2e/hub-resource-connections');
  await page.getByLabel('Hub 数据库', { exact: true }).selectOption('db-one');
  await page.getByRole('button', { name: '添加 / 更新为分析数据源' }).click();
  await expect(page.getByTestId('saved-connection')).not.toBeEmpty();
  await page.getByRole('button', { name: '测试当前数据源' }).click();
  await expect(page.getByTestId('database-tested')).toHaveText('待验证');
  await page.getByRole('button', { name: '验证 Hub 数据库' }).click();
  await expect(page.getByRole('region', { name: 'Hub 数据库验证结果' }).getByRole('status')).toHaveText('验证失败');
});
