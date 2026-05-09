import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  retries: 0,
  timeout: 45_000,
  use: {
    baseURL: "http://127.0.0.1:4000",
    trace: "retain-on-failure",
  },
  webServer: {
    command: "npx next dev -p 4000 -H 127.0.0.1",
    url: "http://127.0.0.1:4000",
    reuseExistingServer: true,
    timeout: 180_000,
    cwd: __dirname,
  },
});
