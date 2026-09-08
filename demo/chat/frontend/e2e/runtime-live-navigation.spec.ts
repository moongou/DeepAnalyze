import { expect, test } from '@playwright/test';

test('running analysis keeps Code navigation and accepts details slower than polling interval', async ({ page }) => {
  const session = 'session_live_navigation';
  const started = { run_id: 'live-navigation-run', session_id: session, status: 'running', event_count: 1,
    updated_at: '2026-09-07T09:01:16', last_stage: 'session', last_event: 'session_started' };
  const advanced = { ...started, event_count: 3, updated_at: '2026-09-07T09:02:16', last_stage: 'execute', last_event: 'code_execution_completed' };
  let details = 0;
  await page.addInitScript(({ session }) => {
    localStorage.setItem('sessionId', session);
    localStorage.setItem('chat_messages_v1', JSON.stringify([{ id: 'live-message', sender: 'ai',
      content: '<Analyze>开始分析</Analyze><Code>print(2)</Code><Execute>2</Execute><Analyze>正在继续</Analyze>',
      timestamp: new Date().toISOString() }]));
  }, { session });
  await page.route('**/auth/login', route => route.fulfill({ json: { access_token: 'test-token', username: 'rfg', session_id: session } }));
  await page.route('**/v1/analysis/history**', async route => {
    if (new URL(route.request().url()).pathname.endsWith('/live-navigation-run')) {
      const first = ++details === 1;
      if (!first) await new Promise(resolve => setTimeout(resolve, 1100));
      const run = first ? started : advanced;
      await route.fulfill({ json: { success: true, run, events: [
        { run_id: run.run_id, sequence: 1, timestamp: started.updated_at, stage: 'session', event: 'session_started', status: 'running', message: '会话启动' },
        ...(!first ? [
          { run_id: run.run_id, sequence: 2, timestamp: advanced.updated_at, stage: 'llm', event: 'llm_stream_progress', status: 'running', message: '模型回传', details: { chunk_count: 18, char_count: 122, text_preview: 'LIVE_MODEL_OUTPUT' } },
          { run_id: run.run_id, sequence: 3, timestamp: advanced.updated_at, stage: 'execute', event: 'code_execution_completed', status: 'completed', message: 'LIVE_DETAIL_ADVANCED' },
        ] : []),
      ] } });
    } else {
      await route.fulfill({ json: { success: true, runs: [details ? advanced : started] } });
    }
  });
  await page.goto('/');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await expect(page.getByLabel('分析环节导航').getByRole('button', { name: /Code/ })).toBeVisible({ timeout: 20000 });
  await expect(page.getByText('LIVE_DETAIL_ADVANCED', { exact: true }).first()).toBeVisible({ timeout: 15000 });
  await page.getByRole('button', { name: '回传监控', exact: true }).click();
  await expect(page.getByText('LIVE_MODEL_OUTPUT', { exact: true })).toBeVisible();
  await expect(page.getByText('分层事件流', { exact: true })).toBeVisible();
  await expect(page.getByLabel('分析环节导航').getByRole('button', { name: /Code/ })).toBeVisible();
});
