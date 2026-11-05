import { expect, test } from '@playwright/test';
import { requestReportExport } from '../lib/report-export';

const payload = {
  username: 'alice', session_id: 'session-a', title: '风险分析',
  messages: [{ role: 'assistant', content: '<Answer>已完成</Answer>' }],
  analysis_language: 'zh-CN', report_types: ['pdf'],
};
const current = () => true;
const respond = (body: unknown, status = 200) => async () => new Response(JSON.stringify(body), { status });

test('export sends the authenticated account and original report request', async () => {
  let request: { url: unknown; init: RequestInit | undefined } | undefined;
  const fetcher: typeof fetch = async (url, init) => {
    request = { url, init };
    return new Response(JSON.stringify({ md: '风险分析.md' }));
  };
  const result = await requestReportExport('/v1/export/report', payload, 'Bearer export-test-token', current, fetcher);
  expect(request?.url).toBe('/v1/export/report');
  expect(new Headers(request?.init?.headers).get('Authorization')).toBe('Bearer export-test-token');
  expect(new Headers(request?.init?.headers).get('Content-Type')).toBe('application/json');
  expect(JSON.parse(String(request?.init?.body))).toEqual(payload);
  expect(result).toEqual({ md: '风险分析.md' });
});

test('missing authentication or account/session never submits an export', async () => {
  let requests = 0;
  const fetcher = async () => { requests += 1; return new Response('{}'); };
  await expect(requestReportExport('/export', payload, '', current, fetcher)).rejects.toThrow('登录');
  await expect(requestReportExport('/export', { ...payload, username: '' }, 'Bearer test', current, fetcher)).rejects.toThrow('会话');
  await expect(requestReportExport('/export', { ...payload, session_id: '' }, 'Bearer test', current, fetcher)).rejects.toThrow('会话');
  expect(requests).toBe(0);
});

test('structured backend failures preserve the actionable safe message', async () => {
  for (const body of [
    { detail: '报告图表缺失，请检查工作区后重试。' },
    { detail: { message: '报告图表缺失，请检查工作区后重试。' } },
    { message: '报告图表缺失，请检查工作区后重试。' },
  ]) {
    await expect(requestReportExport('/export', payload, 'Bearer test', current, respond(body, 500)))
      .rejects.toThrow('报告图表缺失，请检查工作区后重试。');
  }
});

test('non-JSON and malformed errors have a useful status fallback', async () => {
  await expect(requestReportExport('/export', payload, 'Bearer test', current, async () => new Response('<html>proxy error</html>', { status: 502 })))
    .rejects.toThrow('报告导出失败（HTTP 502），请稍后重试。');
  for (const body of [null, [], { detail: [] }, { detail: ' ', message: 42 }]) {
    await expect(requestReportExport('/export', payload, 'Bearer test', current, respond(body, 500)))
      .rejects.toThrow('报告导出失败（HTTP 500），请稍后重试。');
  }
});

test('a successful status without a Markdown artifact never claims completion', async () => {
  for (const body of [null, {}, { md: '' }, { md: '  ' }, { md: 1 }]) {
    await expect(requestReportExport('/export', payload, 'Bearer test', current, respond(body)))
      .rejects.toThrow('导出服务未返回报告文件，请重试。');
  }
  await expect(requestReportExport('/export', payload, 'Bearer test', current, respond({ success: false, message: '报告未生成', md: 'old.md' })))
    .rejects.toThrow('报告未生成');
});

test('network failures show a repair suggestion without exposing raw exception details', async () => {
  await expect(requestReportExport('/export', payload, 'Bearer test', current, async () => { throw new Error('internal private path'); }))
    .rejects.toThrow('报告导出请求未完成，请检查连接后重试。');
});

test('backend error text stays bounded and excludes control characters', async () => {
  const promise = requestReportExport('/export', payload, 'Bearer test', current, respond({ detail: `错误\u0000\n${'a'.repeat(500)}` }, 500));
  const message = await promise.catch((error: Error) => error.message);
  expect(typeof message).toBe('string');
  expect((message as string).length).toBe(400);
  expect(message).not.toMatch(/[\u0000-\u001f\u007f]/);
});

test('an already stale export callback does not send a request', async () => {
  let requests = 0;
  const result = await requestReportExport('/export', payload, 'Bearer test', () => false, async () => {
    requests += 1;
    return new Response('{}');
  });
  expect(result).toBeNull();
  expect(requests).toBe(0);
});

test('an export response from a previous account or session is ignored', async () => {
  for (const nextScope of ['alice:session-b', 'bob:session-a']) {
    let scope = 'alice:session-a';
    const result = await requestReportExport('/export', payload, 'Bearer test', () => scope === 'alice:session-a', async () => {
      scope = nextScope;
      return new Response(JSON.stringify({ md: 'previous.md' }));
    });
    expect(result).toBeNull();
  }
});

test('late export failures from a previous session are also ignored', async () => {
  let isCurrent = true;
  const result = await requestReportExport('/export', payload, 'Bearer test', () => isCurrent, async () => {
    isCurrent = false;
    throw new Error('late failure');
  });
  expect(result).toBeNull();
});
