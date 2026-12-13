import { defineConfig, devices } from '@playwright/test'

/**
 * Browser E2E against the real deployment stack.
 *
 * The default target is the compose edge (nginx on :8080) which proxies to the
 * real FastAPI service backed by PostgreSQL 17 + Redis. Specs share one
 * database, so `fullyParallel` is off and the worker count is pinned to keep
 * tenant/project state deterministic. Uniqueness comes from timestamped emails
 * and codes, not from worker isolation.
 *
 * Override the target with E2E_BASE_URL (see e2e/README.md); the stack itself is
 * brought up by scripts/e2e/run.sh and asserted in global-setup.ts.
 */
const baseURL = (process.env.E2E_BASE_URL ?? 'http://localhost:8080').replace(/\/+$/, '')

export default defineConfig({
  testDir: '.',
  globalSetup: './global-setup.ts',
  fullyParallel: false,
  // One worker: specs create shared tenants/projects and read the audit trail.
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: [
    ['list'],
    ['html', { outputFolder: 'playwright-report', open: 'never' }],
  ],
  use: {
    baseURL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
    actionTimeout: 15_000,
    navigationTimeout: 30_000,
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
  outputDir: 'test-results',
})
