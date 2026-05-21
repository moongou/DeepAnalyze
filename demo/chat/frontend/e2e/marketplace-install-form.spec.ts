import { expect, test } from "@playwright/test";

test.describe("Marketplace external install form", () => {
  test("normalizes URL and accepts Key: Value headers", async ({ page }) => {
    await page.goto("/e2e/marketplace-install-form");

    await page.getByRole("button", { name: "Skills" }).first().click();
    await page.getByRole("tab", { name: "Available" }).click();
    await page.getByTestId("marketplace-config-install-e2e-http-skill").click();

    await page.getByTestId("external-executor-type-e2e-http-skill").click();
    await page.getByRole("option", { name: "HTTP 执行器" }).click();

    await page.getByTestId("external-http-endpoint-e2e-http-skill").fill("api.example.com/skill/run");
    await page.getByTestId("external-http-headers-e2e-http-skill").fill("Authorization: Bearer token-123\nX-Trace-Id: trace-e2e");

    await page.getByTestId("external-install-save-e2e-http-skill").click();

    const payloadText = await page.getByTestId("install-payload").innerText();
    const payload = JSON.parse(payloadText);
    const options = payload.install?.options || {};

    expect(options.config?.external_executor?.endpoint).toBe("https://api.example.com/skill/run");
    expect(options.config?.external_executor?.headers?.Authorization).toBe("Bearer token-123");
    expect(options.config?.external_executor?.headers?.["X-Trace-Id"]).toBe("trace-e2e");
  });

  test("shows validation feedback for invalid headers", async ({ page }) => {
    await page.goto("/e2e/marketplace-install-form");

    await page.getByRole("button", { name: "Skills" }).first().click();
    await page.getByRole("tab", { name: "Available" }).click();
    await page.getByTestId("marketplace-config-install-e2e-http-skill").click();

    await page.getByTestId("external-executor-type-e2e-http-skill").click();
    await page.getByRole("option", { name: "HTTP 执行器" }).click();

    await page.getByTestId("external-http-endpoint-e2e-http-skill").fill("https://api.example.com/skill/run");
    await page.getByTestId("external-http-headers-e2e-http-skill").fill("invalid-header-line-without-colon");

    await page.getByTestId("external-install-save-e2e-http-skill").click();

    await expect(page.getByText("HTTP 头格式错误：请使用 JSON 对象，或每行 `Header: Value`。", { exact: false })).toBeVisible();
  });
});
