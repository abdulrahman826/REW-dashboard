import { defineConfig } from '@playwright/test';
import path from 'node:path';

// Real backend + real built bundle (see harness/). One worker, serial, Microsoft Edge that is already installed.
export default defineConfig({
  testDir: '.',
  testMatch: '**/*.e2e.ts',
  outputDir: path.join(import.meta.dirname, '..', 'test-results', 'e2e'),
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: [['list']],
  globalSetup: './harness/global-setup.ts',
  globalTeardown: './harness/global-teardown.ts',
  use: {
    channel: 'msedge',
    trace: 'retain-on-failure',
    acceptDownloads: true,
    locale: 'en-IN',
    timezoneId: 'Asia/Kolkata',
  },
});
