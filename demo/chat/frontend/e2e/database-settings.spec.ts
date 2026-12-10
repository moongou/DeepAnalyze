import { expect, test, type Page } from '@playwright/test';

// 数据库设置的回归：每一路连接各自保存类型和参数，保存只更新自己这一条。
// 后端的保存/读取/删除接口在测试里按“以标识区分”的规则模拟，不连任何真实数据库。

const PG_KEYS = ['database', 'host', 'password', 'port', 'properties', 'user'];
const ODPS_KEYS = [
  'database', 'endpoint_mode', 'host', 'logview_host', 'password', 'properties',
  'quota_name', 'schema', 'tunnel_endpoint', 'use_env_credentials', 'user',
];

async function openDatabaseSettings(page: Page, options: { databaseList?: (route: import('@playwright/test').Route) => Promise<void> } = {}) {
  await page.route('**/auth/login', route => route.fulfill({ json: { access_token: 'database-token', username: 'rfg', session_id: 'session_database_settings' } }));
  await page.route('**/v1/files**', route => route.fulfill({ json: { files: [] } }));
  await page.route('**/v1/database/test', route => route.fulfill({ json: { success: true, query_ok: true, metadata_readable: true, table_count: 1, message: '连接成功' } }));
  await page.route('**/v1/database/list', options.databaseList ?? (route => route.fulfill({ json: { success: true, databases: [] } })));
  await page.route('**/v1/database/tables', route => route.fulfill({ json: { success: true, tables: [], total_available: 0, total_matched: 0, offset: 0 } }));
  await page.goto('/');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await page.getByTitle('系统设置', { exact: true }).first().click();
  await page.getByRole('tab', { name: '数据库设置', exact: true }).click();
}

function mockSavedConnections(page: Page) {
  const store = new Map<string, any>();
  const writes: Array<{ method: string; body: any }> = [];
  page.route('**/v1/config/databases**', async route => {
    const request = route.request();
    const method = request.method();
    if (method === 'GET') return route.fulfill({ json: { success: true, connections: [...store.values()] } });
    const body = request.postDataJSON();
    writes.push({ method, body });
    if (method === 'POST') {
      store.set(body.connection.id, JSON.parse(JSON.stringify(body.connection)));
      return route.fulfill({ json: { success: true, connection: body.connection, message: '数据库配置已保存到本地' } });
    }
    store.delete(body.id);
    return route.fulfill({ json: { success: true, message: '已删除' } });
  });
  return { store, writes };
}

const row = (page: Page, name: string) => page.locator('div[role="button"][aria-pressed]').filter({ hasText: name });

test('each connection keeps its own type and parameters, and saving one never overwrites another', async ({ page }) => {
  const { store, writes } = mockSavedConnections(page);
  await openDatabaseSettings(page);

  await test.step('第一路：PostgreSQL，测试通过后保存', async () => {
    await expect(page.getByText('还没有数据库连接', { exact: true })).toBeVisible();
    await page.getByRole('button', { name: '新建连接' }).first().click();
    await expect(row(page, '连接一').getByText('未保存', { exact: true })).toBeVisible();
    await page.getByRole('radio', { name: 'PostgreSQL', exact: true }).click();
    await expect(page.locator('#system-db-port')).toHaveValue('5432');
    await expect(page.locator('#system-db-user')).toHaveValue('');
    await page.locator('#system-db-label').fill('报关库');
    await page.locator('#system-db-host').fill('10.0.0.5');
    await page.locator('#system-db-user').fill('reader');
    await page.locator('#system-db-pass').fill('pg-secret');
    await page.locator('#system-db-name').fill('cus');
    await page.getByRole('button', { name: '测试连接' }).click();
    await expect(row(page, '报关库').getByText('测试通过', { exact: true })).toBeVisible();
    expect([...store.values()].map(item => [item.label, item.dbType])).toEqual([['报关库', 'postgresql']]);
  });

  await test.step('第二路：MaxCompute 从自己的默认值开始，不带第一路的任何值', async () => {
    await page.getByRole('button', { name: '新建连接' }).first().click();
    await expect(row(page, '连接二')).toBeVisible();
    await expect(page.locator('#system-db-host')).toHaveValue('localhost');
    await expect(page.locator('#system-db-user')).toHaveValue('');
    await expect(page.locator('#system-db-pass')).toHaveValue('');
    await expect(page.locator('#system-db-name')).toHaveValue('');
    await page.getByRole('radio', { name: 'ODPS / MaxCompute', exact: true }).click();
    for (const id of ['#system-db-host', '#system-db-user', '#system-db-pass', '#system-db-name', '#system-db-schema', '#system-db-quota']) {
      await expect(page.locator(id)).toHaveValue('');
    }
    await page.locator('#system-db-label').fill('MaxCompute 生产');
    await page.locator('#system-db-host').fill('http://service.vpc.maxcompute.aliyun.com/api');
    await page.locator('#system-db-user').fill('LTAI5tExample');
    await page.locator('#system-db-pass').fill('odps-secret');
    await page.locator('#system-db-name').fill('proj_a');
    await page.locator('#system-db-schema').fill('sales');
    await page.getByRole('button', { name: '测试连接' }).click();
    await expect(row(page, 'MaxCompute 生产').getByText('测试通过', { exact: true })).toBeVisible();
    const saved = [...store.values()];
    expect(saved.map(item => [item.label, item.dbType])).toEqual([['报关库', 'postgresql'], ['MaxCompute 生产', 'maxcompute']]);
    expect(new Set(saved.map(item => item.id)).size).toBe(2);
    expect(Object.keys(saved[0].config).sort()).toEqual(PG_KEYS);
    expect(Object.keys(saved[1].config).sort()).toEqual(ODPS_KEYS);
    expect(saved[0].config).toMatchObject({ host: '10.0.0.5', port: '5432', user: 'reader', password: 'pg-secret', database: 'cus' });
    expect(saved[1].config).toMatchObject({ host: 'http://service.vpc.maxcompute.aliyun.com/api', user: 'LTAI5tExample', password: 'odps-secret', database: 'proj_a', schema: 'sales' });
    expect(saved[0].config.schema).toBeUndefined();
    expect(saved[1].config.port).toBeUndefined();
  });

  await row(page, '报关库').click();
  await expect(page.locator('#system-db-label')).toHaveValue('报关库');
  await expect(page.locator('#system-db-host')).toHaveValue('10.0.0.5');
  await expect(page.locator('#system-db-port')).toHaveValue('5432');
  await expect(page.locator('#system-db-user')).toHaveValue('reader');
  await expect(page.locator('#system-db-name')).toHaveValue('cus');
  await expect(page.locator('#system-db-schema')).toHaveCount(0);
  await row(page, 'MaxCompute 生产').click();
  await expect(page.locator('#system-db-host')).toHaveValue('http://service.vpc.maxcompute.aliyun.com/api');
  await expect(page.locator('#system-db-name')).toHaveValue('proj_a');
  await expect(page.locator('#system-db-schema')).toHaveValue('sales');
  await expect(page.locator('#system-db-port')).toHaveCount(0);
  await row(page, '报关库').click();
  await expect(page.locator('#system-db-host')).toHaveValue('10.0.0.5');
  await expect(page.locator('#system-db-port')).toHaveValue('5432');

  await test.step('第三路：同一种类型再来一路，重名会被拦下', async () => {
    await page.getByRole('button', { name: '新建连接' }).first().click();
    await expect(row(page, '连接三')).toBeVisible();
    await expect(page.getByRole('radio', { name: 'PostgreSQL', exact: true })).toBeChecked();
    await expect(page.locator('#system-db-user')).toHaveValue('');
    await page.locator('#system-db-label').fill('报表库');
    await page.locator('#system-db-host').fill('10.0.0.5');
    await page.locator('#system-db-user').fill('reader');
    await page.locator('#system-db-pass').fill('report-secret');
    await page.locator('#system-db-name').fill('report');
    await page.getByRole('button', { name: '保存连接', exact: true }).click();
    await expect(row(page, '报表库').getByText('已保存', { exact: true })).toBeVisible();
    expect([...store.values()].map(item => [item.label, item.config.database])).toEqual([['报关库', 'cus'], ['MaxCompute 生产', 'proj_a'], ['报表库', 'report']]);

    await page.locator('#system-db-label').fill('报关库');
    await page.getByRole('button', { name: '保存连接', exact: true }).click();
    await expect(page.getByText(/已被其他连接使用/).first()).toBeVisible();
    expect([...store.values()].map(item => item.label)).toEqual(['报关库', 'MaxCompute 生产', '报表库']);
    await page.locator('#system-db-label').fill('报表库');
    await page.getByRole('button', { name: '保存连接', exact: true }).click();
    await expect(row(page, '报表库').getByText('已保存', { exact: true })).toBeVisible();
  });

  await test.step('改了已保存连接的目标库：另存为新连接，原来那条不变', async () => {
    const before = [...store.values()];
    await row(page, '报关库').click();
    await page.locator('#system-db-name').fill('cus2');
    await expect(page.getByText(/会另存为一路新连接，原连接保持不变/)).toBeVisible();
    await page.getByRole('button', { name: '测试连接' }).click();
    await expect(page.getByText(/已另存为新连接/).first()).toBeVisible();
    await expect(row(page, '连接四')).toBeVisible();
    const after = [...store.values()];
    expect(after.map(item => [item.label, item.config.database])).toEqual([
      ['报关库', 'cus'], ['MaxCompute 生产', 'proj_a'], ['报表库', 'report'], ['连接四', 'cus2'],
    ]);
    expect(after.find(item => item.label === '报关库')).toEqual(before.find(item => item.label === '报关库'));
    expect(new Set(after.map(item => item.id)).size).toBe(4);
    await row(page, '报关库').click();
    await expect(page.locator('#system-db-name')).toHaveValue('cus');
    // 每次保存只提交当前这一路自己的内容：测试通过自动保存两次，显式保存两次，另存一次；标识只有这四路自己的
    const posts = writes.filter(item => item.method === 'POST').map(item => item.body.connection);
    expect(posts.map(item => [item.label, item.config.database])).toEqual([
      ['报关库', 'cus'], ['MaxCompute 生产', 'proj_a'], ['报表库', 'report'], ['报表库', 'report'], ['连接四', 'cus2'],
    ]);
    const postedIds = posts.map(item => item.id);
    expect(new Set(postedIds).size).toBe(4);
    expect(postedIds[3]).toBe(postedIds[2]);
    expect(postedIds[4]).not.toBe(postedIds[0]);
  });

  await test.step('删除一路，其余的不受影响', async () => {
    await page.getByRole('button', { name: '删除连接 连接四', exact: true }).click();
    await page.getByRole('button', { name: '确认删除' }).click();
    await expect(row(page, '连接四')).toHaveCount(0);
    expect([...store.values()].map(item => item.label)).toEqual(['报关库', 'MaxCompute 生产', '报表库']);
    expect(writes.at(-1)).toMatchObject({ method: 'DELETE', body: { username: 'rfg' } });
    await expect(row(page, '报关库').getByText('已保存', { exact: true })).toBeVisible();
    await expect(row(page, 'MaxCompute 生产').getByText('已保存', { exact: true })).toBeVisible();
  });
});

test('existing connections come back with their own names and parameters', async ({ page }) => {
  const { store, writes } = mockSavedConnections(page);
  // 旧版本保存的记录：PostgreSQL 那条混进了 MaxCompute 的字段
  store.set('db_pg_legacy', {
    id: 'db_pg_legacy', dbType: 'postgresql', label: 'postgresql@reader@10.0.0.5:5432/cus',
    config: { host: '10.0.0.5', port: '5432', user: 'reader', password: 'pg-secret', database: 'cus', schema: 'sales', tunnel_endpoint: 'http://dt.example', quota_name: 'q' },
  });
  store.set('db_odps_legacy', {
    id: 'db_odps_legacy', dbType: 'maxcompute', label: 'maxcompute@LTAI5tExample@ep:default/proj_a',
    config: { host: 'ep', database: 'proj_a', user: 'LTAI5tExample', password: 'odps-secret', schema: 'finance' },
  });
  await openDatabaseSettings(page);
  await expect(row(page, 'postgresql@reader@10.0.0.5:5432/cus')).toBeVisible();
  await expect(page.getByText('共 2 路，已保存 2 路，已勾选 0 路作为分析数据源')).toBeVisible();
  await expect(page.locator('#system-db-host')).toHaveValue('10.0.0.5');
  await expect(page.locator('#system-db-name')).toHaveValue('cus');
  await row(page, 'maxcompute@LTAI5tExample@ep:default/proj_a').click();
  await expect(page.locator('#system-db-host')).toHaveValue('ep');
  await expect(page.locator('#system-db-name')).toHaveValue('proj_a');
  await expect(page.locator('#system-db-schema')).toHaveValue('finance');
  await expect(page.locator('#system-db-port')).toHaveCount(0);
  // 旧记录可以改成自己起的名字，保存时只带这种类型自己的字段
  await page.locator('#system-db-label').fill('MaxCompute 生产');
  await page.getByRole('button', { name: '保存连接', exact: true }).click();
  await expect(row(page, 'MaxCompute 生产').getByText('已保存', { exact: true })).toBeVisible();
  expect(writes).toHaveLength(1);
  expect(writes[0].body.connection).toMatchObject({ id: 'db_odps_legacy', dbType: 'maxcompute', label: 'MaxCompute 生产' });
  expect(Object.keys(writes[0].body.connection.config).sort()).toEqual(ODPS_KEYS);
  expect(store.get('db_pg_legacy').label).toBe('postgresql@reader@10.0.0.5:5432/cus');
});

test('configuration snapshots bring back every connection and the one that was selected', async ({ page }) => {
  const { store } = mockSavedConnections(page);
  store.set('db_pg', {
    id: 'db_pg', dbType: 'postgresql', label: '报关库',
    config: { host: '10.0.0.5', port: '5432', user: 'reader', password: 'pg-secret', database: 'cus' },
  });
  store.set('db_odps', {
    id: 'db_odps', dbType: 'maxcompute', label: 'MaxCompute 生产',
    config: { host: 'http://service.vpc.maxcompute.aliyun.com/api', database: 'proj_a', user: 'LTAI5tExample', password: 'odps-secret', schema: 'sales' },
  });
  const snapshots: any[] = [];
  let savedUiState: any = null;
  page.route('**/v1/config/snapshots**', async route => {
    const request = route.request();
    if (new URL(request.url()).pathname.endsWith('/load')) {
      return route.fulfill({ json: { success: true, ui_state: savedUiState, message: '配置快照已加载' } });
    }
    if (request.method() === 'POST') {
      savedUiState = request.postDataJSON().ui_state;
      snapshots.push({ id: 'snap_1', name: '上线时的配置', created_at: '2026-12-09', updated_at: '2026-12-09', file_count: 1, paths: ['configs/rfg/database_connections.json'] });
      return route.fulfill({ json: { success: true, message: '配置快照已保存' } });
    }
    return route.fulfill({ json: { success: true, snapshots } });
  });
  await openDatabaseSettings(page);
  await row(page, 'MaxCompute 生产').click();
  await expect(page.locator('#system-db-schema')).toHaveValue('sales');

  await page.getByRole('tab', { name: '登录管理', exact: true }).click();
  await page.getByPlaceholder('可选：输入快照名称').fill('上线时的配置');
  await page.getByRole('button', { name: '保存配置', exact: true }).click();
  await expect.poll(() => savedUiState?.database?.saved_connections?.map((item: any) => item.label)).toEqual(['报关库', 'MaxCompute 生产']);
  expect(savedUiState.database.db_type).toBe('maxcompute');

  // 删掉一路再载入快照：两路都回来，选中的是保存快照时的那一路
  await page.getByRole('tab', { name: '数据库设置', exact: true }).click();
  await page.getByRole('button', { name: '删除连接 MaxCompute 生产', exact: true }).click();
  await page.getByRole('button', { name: '确认删除' }).click();
  await expect(row(page, 'MaxCompute 生产')).toHaveCount(0);
  await page.getByRole('tab', { name: '登录管理', exact: true }).click();
  await page.getByRole('button', { name: '加载', exact: true }).click();
  await page.getByRole('tab', { name: '数据库设置', exact: true }).click();
  await expect(row(page, '报关库')).toBeVisible();
  await expect(row(page, 'MaxCompute 生产')).toBeVisible();
  await expect(page.locator('#system-db-host')).toHaveValue('http://service.vpc.maxcompute.aliyun.com/api');
  await expect(page.locator('#system-db-schema')).toHaveValue('sales');
  await expect(page.getByText('共 2 路，已保存 2 路，已勾选 0 路作为分析数据源')).toBeVisible();
});

test('a database list that arrives late belongs only to the connection that asked for it', async ({ page }) => {
  const { store, writes } = mockSavedConnections(page);
  store.set('db_pg', {
    id: 'db_pg', dbType: 'postgresql', label: '报关库',
    config: { host: '10.0.0.5', port: '5432', user: 'reader', password: 'pg-secret', database: 'cus' },
  });
  let releaseSlowList: (() => void) | null = null;
  await openDatabaseSettings(page, {
    databaseList: async route => {
      // 报关库所在的数据库服务器响应很慢
      if (route.request().postDataJSON().config.host === '10.0.0.5') {
        await new Promise<void>(resolve => { releaseSlowList = resolve; });
        return route.fulfill({ json: { success: true, databases: ['cus', 'report'] } });
      }
      return route.fulfill({ json: { success: true, databases: [] } });
    },
  });
  await expect(row(page, '报关库')).toBeVisible();
  await expect.poll(() => typeof releaseSlowList).toBe('function');

  // 慢请求还没回来时，新建另一路连接
  await page.getByRole('button', { name: '新建连接' }).first().click();
  await expect(row(page, '连接二')).toBeVisible();
  releaseSlowList!();
  await page.waitForTimeout(1200);

  // 迟到的库名既不会变成这一路的下拉选项，也不会被填进这一路的库名
  await expect(page.locator('#system-db-name')).toHaveValue('');
  await expect(row(page, '连接二').getByText('未保存', { exact: true })).toBeVisible();
  expect(writes).toHaveLength(0);

  await row(page, '报关库').click();
  await expect(page.locator('#system-db-name')).toHaveValue('cus');
});

test('the read mode belongs to the connection and is the same setting the MCP console writes', async ({ page }) => {
  const { store, writes } = mockSavedConnections(page);
  // MCP 管理页保存的 MaxCompute 连接：字段名与应用相同，读取方式选了“仅 Result 接口”
  const parameters = {
    host: 'http://service.vpc.maxcompute.aliyun.com/api', database: 'proj_a', user: 'LTAI5tExample', password: 'odps-secret',
    tunnel_endpoint: 'http://dt.vpc.maxcompute.aliyun.com', properties: 'odps.sql.allow.fullscan=true',
  };
  store.set('db_odps', { id: 'db_odps', dbType: 'maxcompute', label: 'MaxCompute 生产', config: { ...parameters, use_instance_tunnel: false } });
  await openDatabaseSettings(page);
  await row(page, 'MaxCompute 生产').click();
  await expect(page.locator('#system-db-reader-mode')).toContainText('仅 Result 接口');

  await test.step('改回“自动”：算有未保存的修改，保存后不带读取方式这个字段', async () => {
    await page.locator('#system-db-reader-mode').click();
    await page.getByRole('option', { name: '自动（优先 Tunnel，失败回退 Result 接口）', exact: true }).click();
    await expect(row(page, 'MaxCompute 生产').getByText('已修改', { exact: true })).toBeVisible();
    await page.getByRole('button', { name: '保存连接', exact: true }).click();
    await expect(row(page, 'MaxCompute 生产').getByText('已保存', { exact: true })).toBeVisible();
    expect(writes).toHaveLength(1);
    expect(writes[0].body.connection).toMatchObject({ id: 'db_odps', label: 'MaxCompute 生产', dbType: 'maxcompute' });
    expect(writes[0].body.connection.config).toEqual({
      ...parameters, logview_host: '', quota_name: '', schema: '', use_env_credentials: false, endpoint_mode: 'public',
    });
    expect(row(page, '连接二')).toHaveCount(0);
  });

  await test.step('“连接属性”里写了读取方式时给出提示；选了具体方式后以选中的为准', async () => {
    await page.locator('#system-db-properties').fill('odps.sql.allow.fullscan=true\nuse_instance_tunnel=false');
    await expect(page.getByText('“连接属性”里写了 use_instance_tunnel=false，当前按它读取；在这里选择后以这里为准。')).toBeVisible();
    await page.locator('#system-db-reader-mode').click();
    await page.getByRole('option', { name: '优先 Tunnel（失败回退 Result 接口）', exact: true }).click();
    await expect(page.getByText(/“连接属性”里写了 use_instance_tunnel/)).toHaveCount(0);
    await page.getByRole('button', { name: '保存连接', exact: true }).click();
    await expect(row(page, 'MaxCompute 生产').getByText('已保存', { exact: true })).toBeVisible();
    expect(writes[1].body.connection.config).toEqual({
      ...parameters, properties: 'odps.sql.allow.fullscan=true\nuse_instance_tunnel=false', use_instance_tunnel: 'true',
      logview_host: '', quota_name: '', schema: '', use_env_credentials: false, endpoint_mode: 'public',
    });
    // 读回来还是选中的那一项
    await row(page, 'MaxCompute 生产').click();
    await expect(page.locator('#system-db-reader-mode')).toContainText('优先 Tunnel');
  });
});
