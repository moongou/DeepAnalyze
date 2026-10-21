import { defineConfig } from '@playwright/test';

const port = Number(process.env.PLAYWRIGHT_PORT || '4317');
const baseURL = `http://127.0.0.1:${port}`;
export default defineConfig({
  testDir: './e2e',
  testMatch: ['task-selection-submit.spec.ts', 'task-tree-parser.spec.ts', 'task-readability.spec.ts'],
  fullyParallel: false, retries: 0, timeout: 30_000,
  use: { baseURL, channel: 'chrome', trace: 'retain-on-failure' },
  ...(process.env.PLAYWRIGHT_UNIT_ONLY ? {} : { webServer: {
    command: `DEEPANALYZE_NEXT_DIST_DIR=.next-task-e2e npx next dev -p ${port} -H 127.0.0.1`, url: baseURL,
    reuseExistingServer: false, timeout: 180_000, cwd: __dirname,
  } }),
});
