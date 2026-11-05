import { expect, test, type Page } from '@playwright/test';

const model = { resource_id: 'llm-selected', resource_name: '已选择模型', model_name: 'model-selected', configuration_identity: 'safe-hash-v1', eligible: true, health: 'unknown' };
const database = { resource_id: 'db-one', resource_name: '业务数据库', db_type: 'postgresql', database: 'reports', eligible: true, health: 'healthy', configuration_identity: 'db-hash-v1' };
const checked = { status: 'passed', configuration_identity: 'safe-hash-v1', tested_at: '2026-10-27T03:10:00Z', latency_ms: 120, resource_id: 'llm-selected',
  resource_name: '已选择模型', actual_model: 'actual-selected', trace_id: 'model-test-trace', message: '模型最小请求验证通过',
  checks: [{ stage: 'route', status: 'passed', message: '当前项目绑定有效' }, { stage: 'invocation', status: 'passed', message: '模型请求已完成' }, { stage: 'response', status: 'passed', message: '模型返回非空响应' }, { stage: 'persistence', status: 'passed', message: '验证记录已保存' }] };

async function setup(page: Page) {
  await page.addInitScript(() => localStorage.setItem('deepanalyze.authToken', 'verification-token'));
  await page.route('**/v1/resources', route => route.fulfill({ json: { registered: true, requirements: [
    { capability: 'llm.chat', task: 'analysis', route_available: true, business_verified: false, primary: { ...model, resource_id: 'llm-default', resource_name: '默认模型' } },
  ] } }));
  await page.route('**/v1/resource-connections/models', route => route.fulfill({ json: { roles: {
    analysis: { resources: [model], primary: model, selected_resource_id: model.resource_id, last_verification: null },
  } } }));
  await page.route('**/v1/resource-connections/databases', route => route.fulfill({ json: { connections: [database] } }));
}

test('model verification shows a safe failure code and supports older records without one', async ({ page }) => {
  await setup(page);
  let attempts = 0;
  await page.route('**/v1/resource-connections/models/test', route => {
    attempts += 1;
    const failure = { ...checked, status: 'failed', message: '模型调用失败，请检查连接。',
      trace_id: '', checks: [{ stage: 'invocation', status: 'failed', message: '模型请求失败。' }],
      ...(attempts === 1 ? { error_code: 'UPSTREAM_INVALID_RESPONSE' } : {}) };
    return route.fulfill({ status: 502, json: { detail: { message: failure.message, verification: failure } } });
  });
  await page.goto('/e2e/hub-resource-connections');
  const status = page.getByRole('region', { name: '共享资源状态' });
  await status.getByRole('button', { name: '验证分析模型', exact: true }).click();
  const result = status.getByRole('region', { name: '分析模型验证结果' });
  await expect(result.getByText('错误码：UPSTREAM_INVALID_RESPONSE', { exact: true })).toBeVisible();
  await expect(result.getByText('验证失败', { exact: true })).toBeVisible();
  await expect(result.getByText('资源：已选择模型', { exact: false })).toBeVisible();
  await expect(result.getByText('实际资源：', { exact: false })).toHaveCount(0);
  await result.getByRole('button', { name: '重新验证分析模型' }).click();
  await expect.poll(() => attempts).toBe(2);
  await expect(result.getByText('验证失败', { exact: true })).toBeVisible();
  await expect(result.getByText('错误码：', { exact: false })).toHaveCount(0);
});

test('model verification does not expose malformed error code contents', async ({ page }) => {
  await setup(page);
  await page.route('**/v1/resource-connections/models/test', route => route.fulfill({ status: 502, json: { detail: {
    message: '模型调用失败。', verification: { ...checked, status: 'failed', message: '模型调用失败。',
      trace_id: '', error_code: 'SECRET=should-not-display', checks: [] },
  } } }));
  await page.goto('/e2e/hub-resource-connections');
  const status = page.getByRole('region', { name: '共享资源状态' });
  await status.getByRole('button', { name: '验证分析模型', exact: true }).click();
  const result = status.getByRole('region', { name: '分析模型验证结果' });
  await expect(result.getByText('验证失败', { exact: true })).toBeVisible();
  await expect(result.getByText('SECRET=should-not-display', { exact: false })).toHaveCount(0);
  await expect(result.getByText('错误码：', { exact: false })).toHaveCount(0);
});

test('resource status directly verifies the selected model without claiming business success', async ({ page }, testInfo) => {
  await setup(page);
  let calls = 0;
  let recent: typeof checked | null = null;
  let changed = false;
  await page.route('**/v1/resource-connections/models', route => route.fulfill({ json: { roles: { analysis: {
    resources: [{ ...model, configuration_identity: changed ? 'safe-hash-v2' : model.configuration_identity }],
    primary: model, selected_resource_id: model.resource_id, last_verification: recent,
  } } } }));
  await page.route('**/v1/resource-connections/models/test', async route => {
    expect(route.request().headers().authorization).toBe('Bearer verification-token');
    expect(route.request().postDataJSON()).toEqual({ task: 'analysis', resource_id: 'llm-selected' });
    calls += 1;
    await new Promise(resolve => setTimeout(resolve, 150));
    recent = checked;
    return route.fulfill({ json: { success: true, verification: checked } });
  });
  await page.goto('/e2e/hub-resource-connections');
  const status = page.getByRole('region', { name: '共享资源状态' });
  await expect(status.getByText('已选择模型', { exact: false })).toBeVisible();
  await expect(status.getByText('未探测', { exact: true })).toBeVisible();
  expect(calls).toBe(0);
  const button = status.getByRole('button', { name: '验证分析模型', exact: true });
  await button.click();
  await expect(button).toBeDisabled();
  await expect(page.getByRole('region', { name: 'Hub 模型选择' }).getByRole('button', { name: '验证分析模型', exact: true })).toBeDisabled();
  await expect(status.getByText('验证通过', { exact: true })).toBeVisible();
  await expect(status.getByText('actual-selected', { exact: false })).toBeVisible();
  await expect(status.getByText('model-test-trace', { exact: false })).toBeVisible();
  for (const value of ['发送请求', '响应校验', '保存验证结果']) await expect(status.getByRole('cell', { name: value, exact: true })).toBeVisible();
  await expect(status.getByText('尚无业务成功证据', { exact: true })).toBeVisible();
  await status.screenshot({ path: testInfo.outputPath('model-verification.png'), animations: 'disabled' });
  expect(calls).toBe(1);
  await status.getByRole('button', { name: '刷新资源状态' }).click();
  await expect(status.getByText('验证通过', { exact: true })).toBeVisible();
  changed = true;
  await status.getByRole('button', { name: '刷新资源状态' }).click();
  await expect(status.getByText('验证通过', { exact: true })).toHaveCount(0);
  expect(calls).toBe(1);
});

test('database validation shows partial route/connection/metadata/query checks and does not save it', async ({ page }, testInfo) => {
  await setup(page);
  let saved = 0;
  await page.route('**/v1/resource-connections/databases', route => {
    if (route.request().method() === 'POST') saved += 1;
    return route.fulfill({ json: { connections: [database] } });
  });
  await page.route('**/v1/resource-connections/databases/test', route => route.fulfill({ json: { success: false, verification: {
    ...checked, resource_id: 'db-one', resource_name: '业务数据库', configuration_identity: 'db-hash-v1', actual_model: '', trace_id: 'db-empty-trace', status: 'partial', message: '连接和结构读取成功，当前数据库没有可查询的表。',
    suggestion: '确认数据库和Schema，或由管理员授予只读表权限。', checks: [
      { stage: 'route', status: 'passed', message: '数据库绑定有效' },
      { stage: 'connection', status: 'passed', message: '数据库连接成功' },
      { stage: 'metadata', status: 'passed', message: '可读取结构目录' },
      { stage: 'query', status: 'partial', message: '空库，尚未验证实际表取数' },
    ],
  } } }));
  await page.goto('/e2e/hub-resource-connections');
  await page.getByLabel('Hub 数据库', { exact: true }).selectOption('db-one');
  await page.getByRole('button', { name: '验证 Hub 数据库', exact: true }).click();
  const section = page.getByRole('region', { name: 'Hub 数据库连接' });
  await expect(section.getByRole('status').filter({ hasText: /^部分通过$/ })).toBeVisible();
  for (const value of ['路由', '连接', '结构', '查询']) await expect(section.getByRole('cell', { name: value, exact: true })).toBeVisible();
  await expect(section.getByText('空库，尚未验证实际表取数', { exact: true })).toBeVisible();
  await expect(section.getByText('确认数据库和Schema，或由管理员授予只读表权限。', { exact: false })).toBeVisible();
  await expect(page.getByTestId('saved-connection')).toBeEmpty();
  await section.screenshot({ path: testInfo.outputPath('database-verification-partial.png'), animations: 'disabled' });
  expect(saved).toBe(0);
});

test('a failed retry clears an earlier success in the common database test path', async ({ page }) => {
  await setup(page);
  const connection = { id: 'hub_db-one', dbType: 'postgresql', label: 'Hub / 业务数据库', config: { connection_mode: 'hub', hub_resource_id: 'db-one', hub_task: 'analysis', database: 'reports' } };
  await page.route('**/v1/resource-connections/databases', route => route.request().method() === 'POST'
    ? route.fulfill({ json: { success: true, connection } }) : route.fulfill({ json: { connections: [database] } }));
  let attempts = 0;
  await page.route('**/v1/database/test', route => {
    attempts += 1;
    return route.fulfill({ json: attempts === 1 ? { success: true, query_ok: true, metadata_readable: true } : { success: false, message: '查询权限已失效' } });
  });
  await page.goto('/e2e/hub-resource-connections');
  await page.getByLabel('Hub 数据库', { exact: true }).selectOption('db-one');
  await page.getByRole('button', { name: '添加 / 更新为分析数据源' }).click();
  await page.getByRole('button', { name: '测试当前数据源' }).click();
  await expect(page.getByTestId('database-tested')).toHaveText('查询就绪');
  await page.getByRole('button', { name: '测试当前数据源' }).click();
  await expect.poll(() => attempts).toBe(2);
  await expect(page.getByTestId('database-tested')).toHaveText('待验证');
});

test('validating the currently applied reference enables the common SQL flow once and clears it on partial retry', async ({ page }) => {
  await setup(page);
  const connection = { id: 'hub_db-one', dbType: 'postgresql', label: 'Hub / 业务数据库', config: { connection_mode: 'hub', hub_resource_id: 'db-one', hub_task: 'analysis', database: 'reports' } };
  let saves = 0;
  await page.route('**/v1/resource-connections/databases', route => {
    if (route.request().method() === 'POST') { saves += 1; return route.fulfill({ json: { success: true, connection } }); }
    return route.fulfill({ json: { connections: [database] } });
  });
  let attempts = 0;
  await page.route('**/v1/resource-connections/databases/test', route => {
    attempts += 1;
    const passed = attempts === 1;
    return route.fulfill({ json: { success: passed, verification: { ...checked, resource_id: 'db-one', configuration_identity: 'db-hash-v1',
      status: passed ? 'passed' : 'partial', message: passed ? '数据库取数验证通过' : '只验证了连接，实际表取数仍未通过',
      checks: [{ stage: 'route', status: 'passed', message: '路由可用' }, { stage: 'query', status: passed ? 'passed' : 'partial', message: passed ? '受限查询成功' : '未验证实际表取数' }],
    } } });
  });
  await page.goto('/e2e/hub-resource-connections');
  await page.getByLabel('Hub 数据库', { exact: true }).selectOption('db-one');
  await page.getByRole('button', { name: '添加 / 更新为分析数据源' }).click();
  await expect(page.getByTestId('saved-connection')).not.toBeEmpty();
  await page.getByRole('button', { name: '验证 Hub 数据库', exact: true }).click();
  await expect(page.getByTestId('database-tested')).toHaveText('查询就绪');
  expect(saves).toBe(1);
  await page.getByRole('button', { name: '验证 Hub 数据库', exact: true }).click();
  await expect(page.getByTestId('database-tested')).toHaveText('待验证');
  expect(saves).toBe(1);
});

test('default routing fallback attributes verification to the actual backup and keeps the primary unverified', async ({ page }) => {
  await setup(page);
  const primary = { ...model, resource_id: 'primary', resource_name: 'GLM 主模型', model_name: 'glm', configuration_identity: 'primary-hash' };
  const backup = { ...model, resource_id: 'backup', resource_name: 'DS 备选模型', model_name: 'ds', configuration_identity: 'backup-hash' };
  await page.route('**/v1/resource-connections/models', route => route.fulfill({ json: { roles: { analysis: {
    primary, resources: [primary, backup], selected_resource_id: '', last_verification: null,
  } } } }));
  let calls = 0;
  await page.route('**/v1/resource-connections/models/test', route => {
    expect(route.request().postDataJSON()).toEqual({ task: 'analysis', resource_id: '' });
    calls += 1;
    return route.fulfill({ json: { success: true, verification: { ...checked, resource_id: 'backup', resource_name: 'DS 备选模型', actual_model: 'ds', configuration_identity: 'backup-hash', message: '通过备选模型完成请求；主模型尚未验证通过。' } } });
  });
  await page.goto('/e2e/hub-resource-connections');
  const status = page.getByRole('region', { name: '共享资源状态' });
  await expect(status.getByRole('cell').filter({ hasText: 'GLM 主模型' }).first()).toBeVisible();
  await status.getByRole('button', { name: '验证分析模型', exact: true }).click();
  await expect(status.getByText('备选资源通过', { exact: true })).toBeVisible();
  await expect(status.getByText('实际：DS 备选模型；当前主资源尚未验证通过', { exact: true })).toBeVisible();
  await status.getByRole('button', { name: '刷新资源状态' }).click();
  await expect(status.getByText('备选资源通过', { exact: true })).toHaveCount(0);
  await expect(status.getByText('验证通过', { exact: true })).toHaveCount(0);
  await expect(status.getByRole('cell').filter({ hasText: 'GLM 主模型' }).first()).toBeVisible();
  expect(calls).toBe(1);
});

test('common database tests show the structured backend error message instead of object text', async ({ page }) => {
  await setup(page);
  const connection = { id: 'hub_db-one', dbType: 'postgresql', label: 'Hub / 业务数据库', config: { connection_mode: 'hub', hub_resource_id: 'db-one', hub_task: 'analysis', database: 'reports' } };
  await page.route('**/v1/resource-connections/databases', route => route.request().method() === 'POST'
    ? route.fulfill({ json: { success: true, connection } }) : route.fulfill({ json: { connections: [database] } }));
  await page.route('**/v1/database/test', route => route.fulfill({ status: 503, json: { detail: {
    message: '验证结果保存失败，请检查账户目录。', verification: { ...checked, status: 'partial', message: '数据库查询完成，结果尚未保存。' },
  } } }));
  await page.goto('/e2e/hub-resource-connections');
  await page.getByLabel('Hub 数据库', { exact: true }).selectOption('db-one');
  await page.getByRole('button', { name: '添加 / 更新为分析数据源' }).click();
  await expect(page.getByTestId('saved-connection')).not.toBeEmpty();
  await page.getByRole('button', { name: '测试当前数据源' }).click();
  await expect(page.getByText('连接失败: 验证结果保存失败，请检查账户目录。', { exact: true })).toBeVisible();
  await expect(page.getByText('[object Object]', { exact: false })).toHaveCount(0);
});
