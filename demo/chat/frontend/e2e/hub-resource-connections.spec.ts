import { expect, test } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import ts from 'typescript';
import { healthLabel, hubDatabaseConfig, hubDatabasePayload, hubModelProvider, matchingVerification, ResourceApiError, resourceRequest, type HubVerification } from '../lib/hub-connections';

test('case context requests use authentication and surface server rejection', async () => {
  const file = resolve(__dirname, '../components/three-panel-interface.tsx');
  const source = ts.createSourceFile(file, readFileSync(file, 'utf8'), ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const declarations: ts.VariableDeclaration[] = [];
  const visit = (node: ts.Node) => {
    if (ts.isVariableDeclaration(node) && node.name.getText(source) === 'loadSelectedDatabaseContextsIntoSession') declarations.push(node);
    ts.forEachChild(node, visit);
  };
  visit(source);
  expect(declarations).toHaveLength(1);
  const script = ts.transpileModule(`const ${declarations[0].getText(source)};`, { compilerOptions: { target: ts.ScriptTarget.ES2020 } }).outputText;
  for (const token of ['test-token', '']) {
    const requests: RequestInit[] = [];
    const notices: { description?: string }[] = [];
    const detail = token ? '无权读取该数据库结构。' : '请先登录后使用数据库连接。';
    const fetchMock = async (_url: string, options: RequestInit) => {
      requests.push(options);
      return new Response(JSON.stringify({ detail }), { status: token ? 403 : 401 });
    };
    const factory = new Function('useCallback', 'savedDbConnections', 'sessionId', 'currentUser', 'loadWorkspaceTree',
      'loadWorkspaceFiles', 'toast', 'fetch', 'API_URLS', 'getAnalysisHistoryAuthHeaders',
      `${script}; return loadSelectedDatabaseContextsIntoSession;`);
    const run = factory((callback: unknown) => callback, [{ id: 'one', dbType: 'postgresql', label: '业务库', config: {} }],
      'session', 'alice', async () => {}, async () => {}, (value: { description?: string }) => notices.push(value),
      fetchMock, { DB_CONTEXT_LOAD: '/v1/database/context/load' }, () => token ? { Authorization: `Bearer ${token}` } : {});
    const result = await run(['one']);
    expect(requests).toHaveLength(1);
    expect(requests[0].headers).toMatchObject(token ? { Authorization: `Bearer ${token}` } : { 'Content-Type': 'application/json' });
    if (!token) expect((requests[0].headers as Record<string, string>).Authorization).toBeUndefined();
    expect(result.errors).toEqual([`业务库: ${detail}`]);
    expect(notices[0].description).toContain(detail);
  }
});

test('verification seeds require equal nonempty configuration hashes and retain independent health labels', () => {
  const verification: HubVerification = { status: 'passed', resource_id: 'one', configuration_identity: 'safe-hash', tested_at: '2026-10-27T00:00:00Z', latency_ms: 12, message: '通过', checks: [] };
  const resource = { resource_id: 'one', resource_name: '资源', model_name: 'readable-model', eligible: true, configuration_identity: 'safe-hash' };
  expect(matchingVerification(verification, resource)).toBe(verification);
  expect(matchingVerification(verification, { ...resource, configuration_identity: 'changed' })).toBeUndefined();
  expect(matchingVerification(verification, { ...resource, configuration_identity: '' })).toBeUndefined();
  expect(matchingVerification({ ...verification, configuration_identity: '' }, resource)).toBeUndefined();
  expect(healthLabel('disabled')).toBe('已停用');
  expect(healthLabel('cooldown')).toBe('冷却中');
});

test('structured verification failures retain partial checks and the persistence error', async () => {
  const originalFetch = globalThis.fetch;
  const verification = { status: 'partial', resource_id: 'one', configuration_identity: 'safe-hash', tested_at: '2026-10-27T00:00:00Z', latency_ms: 12, message: '调用完成，但结果未保存', checks: [{ stage: 'persistence', status: 'failed', message: '磁盘写入失败' }] };
  try {
    globalThis.fetch = async () => new Response(JSON.stringify({ detail: { message: '验证结果保存失败', verification } }), { status: 503 });
    await resourceRequest('/v1/resource-connections/models/test', 'token').then(() => { throw new Error('expected rejection'); }, error => {
      expect(error).toBeInstanceOf(ResourceApiError);
      expect(error.message).toBe('验证结果保存失败');
      expect(error.verification).toEqual(verification);
    });
  } finally { globalThis.fetch = originalFetch; }
});

test('Hub model readiness uses its current eligible binding and does not replace an invalid saved selection', () => {
  const resources = [{ resource_id: 'llm-1', resource_name: '分析一', model_name: 'model-1', eligible: true }];
  const role = { resources, primary: resources[0], selected_resource_id: '' };
  expect(hubModelProvider('analysis', role)).toMatchObject({ providerType: 'hub', baseUrl: 'hub://router',
    apiKey: '', model: 'hub-route', label: 'Hub · 分析一', enabled: true, isLocal: false });
  expect(hubModelProvider('chat', { ...role, selected_resource_id: 'gone' })).toMatchObject({ enabled: false, hub_resource_id: 'gone', label: 'Hub · 资源不可用' });
  expect(hubModelProvider('parser')).toMatchObject({ enabled: false, hub_task: 'parser' });
});

test('Hub references retain resource identity and exclude connection credentials', () => {
  const source = { connection_mode: 'hub', hub_resource_id: 'resource-1', hub_task: 'analysis',
    database: 'reports', host: 'secret-host', password: 'secret', user: 'private-user' };
  const config = hubDatabaseConfig(source);
  expect(config).toEqual({ connection_mode: 'hub', hub_resource_id: 'resource-1', hub_task: 'analysis', database: 'reports' });
  expect(source.password).toBe('secret');
  expect(hubDatabasePayload('postgresql', source)).toEqual({ db_type: 'postgresql', config });
});

test('Hub connection requires a stable resource id and a supported task', () => {
  expect(() => hubDatabaseConfig({ connection_mode: 'hub' })).toThrow('资源');
  expect(() => hubDatabaseConfig({ hub_resource_id: 'r', hub_task: 'unrelated' })).toThrow('任务');
  expect(hubDatabaseConfig({ hub_resource_id: 'r' }).hub_task).toBe('analysis');
});

test('resource calls send authentication and surface backend failures', async () => {
  const originalFetch = globalThis.fetch;
  let sent: RequestInit | undefined;
  try {
    globalThis.fetch = async (_input, init) => {
      sent = init;
      return new Response(JSON.stringify({ success: true, saved: true }), { status: 200 });
    };
    expect(await resourceRequest('/v1/resource-connections/models', 'token', { method: 'PUT', body: { task: 'analysis', resource_id: 'r' } })).toEqual({ success: true, saved: true });
    expect(new Headers(sent?.headers).get('Authorization')).toBe('Bearer token');
    expect(JSON.parse(String(sent?.body))).toEqual({ task: 'analysis', resource_id: 'r' });
    globalThis.fetch = async () => new Response(JSON.stringify({ detail: '绑定已失效' }), { status: 409 });
    await expect(resourceRequest('/v1/resource-connections/models', 'token')).rejects.toThrow('绑定已失效');
    globalThis.fetch = async () => new Response(JSON.stringify({ success: false, message: '不可查询' }), { status: 200 });
    await expect(resourceRequest('/v1/resource-connections/models', 'token')).rejects.toThrow('不可查询');
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('unauthenticated resource calls do not contact the backend', async () => {
  await expect(resourceRequest('/v1/resource-connections/models', '')).rejects.toThrow('登录');
});
