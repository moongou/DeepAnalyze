import { defineConfig } from '@playwright/test';
import base from './playwright.config';
export default defineConfig({ ...base, testMatch: 'analysis-assurance.spec.ts', use: { ...base.use, channel: 'chrome' } });
