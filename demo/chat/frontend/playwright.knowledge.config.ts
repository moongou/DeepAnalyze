import { defineConfig } from '@playwright/test';
export default defineConfig({ testDir: './e2e', testMatch: ['tactics-knowledge.spec.ts', 'knowledge-management-browser.spec.ts'], workers: 1, timeout: 60000, use: { baseURL: 'http://127.0.0.1:4000', channel: 'chrome', trace: 'retain-on-failure' } });
