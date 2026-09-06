import { expect, test } from '@playwright/test';

test('completed report preserves manual Code navigation and resumes follow only on request', async ({ page }) => {
  await page.addInitScript(() => {
    const content = Array.from({ length: 8 }, (_, index) => `<Analyze>第 ${index + 1} 步分析\n${'验证记录\n'.repeat(12)}</Analyze><Code>print(${index})</Code><Execute>执行成功\n${'结果\n'.repeat(8)}</Execute>`).join('') + '<Answer>最终报告已完成</Answer>';
    localStorage.setItem('sessionId', 'session_navigation_test');
    localStorage.setItem('chat_messages_v1', JSON.stringify([{ id: 'navigation-fixture', sender: 'ai', content, timestamp: new Date().toISOString() }]));
  });
  await page.route('**/auth/login', route => route.fulfill({ json: { access_token: 'navigation-token', username: 'rfg', session_id: 'session_navigation_test' } }));
  await page.goto('/');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  const navigator = page.getByLabel('分析环节导航');
  await expect(navigator).toBeVisible();
  await navigator.evaluate(element => { element.scrollLeft = 0; });
  await navigator.getByRole('button', { name: /Code/ }).first().click();
  await page.waitForTimeout(500);
  const position = await navigator.evaluate(element => element.scrollLeft);
  await page.waitForTimeout(1500);
  expect(await navigator.evaluate(element => element.scrollLeft)).toBeCloseTo(position, 0);
  await page.getByRole('button', { name: '跟随最新环节', exact: true }).click();
  await expect.poll(() => navigator.evaluate(element => element.scrollLeft)).toBeGreaterThan(position);
});
