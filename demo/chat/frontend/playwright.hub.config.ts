import { defineConfig } from '@playwright/test';
import { mkdtempSync, symlinkSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, relative } from 'node:path';
const port = Number(process.env.PLAYWRIGHT_PORT || '4321');
const baseURL = `http://127.0.0.1:${port}`;
const temporaryBuild = mkdtempSync(join(tmpdir(), 'deepanalyze-hub-e2e-'));
symlinkSync(join(__dirname, 'node_modules'), join(temporaryBuild, 'node_modules'), 'dir');
const distDir = relative(__dirname, join(temporaryBuild, 'build'));
export default defineConfig({
  testDir: './e2e', testMatch: ['hub-resource-connections.spec.ts', 'hub-resource-browser.spec.ts', 'hub-verification.spec.ts', 'conversation-mode.spec.ts'],
  workers: 1, timeout: 30000,
  use: { baseURL, channel: 'chrome', trace: 'retain-on-failure' },
  ...(process.env.PLAYWRIGHT_UNIT_ONLY ? {} : { webServer: {
    command: `DEEPANALYZE_NEXT_DIST_DIR=${distDir} npx next dev -p ${port} -H 127.0.0.1`,
    url: baseURL, reuseExistingServer: false, timeout: 180000, cwd: __dirname,
  } }),
});
