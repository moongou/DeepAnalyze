import { expect, test } from "@playwright/test";

test("automatically logs in before loading a HaiSee handoff into a new session", async ({ page, request }) => {
  const prompt = "请核验本次 HaiSee 交接的风险线索。";
  const handoffResponse = await request.post("http://127.0.0.1:8200/api/integrations/haisee/handoffs", {
    data: { source_task_id: "task_e2e", title: "HaiSee 联调任务", prompt },
  });
  expect(handoffResponse.status()).toBe(201);
  const { handoff_id: handoffId } = await handoffResponse.json();

  await page.goto(`/?haisee_handoff=${encodeURIComponent(handoffId)}`);

  await expect(page.getByLabel("分析指令输入框")).toHaveValue(prompt);
  await expect.poll(() => page.evaluate(() => window.localStorage.getItem("deepanalyze.authToken"))).not.toBeNull();
  await expect(page).toHaveURL("/");
});
