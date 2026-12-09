/**
 * End-to-end tests (web/e2e). By default they run against the MSW mock build, so no
 * backend is needed:
 *   npx playwright install chromium   # once
 *   npm run e2e                       # builds in mock mode, serves it on :4184, runs both projects
 * Point them at a running app instead (e.g. the Docker stack) with E2E_BASE_URL:
 *   E2E_BASE_URL=http://localhost:8501 npm run e2e
 */
import { defineConfig, devices } from '@playwright/test'

const PORT = 4184
const external = process.env.E2E_BASE_URL
const baseURL = external ?? `http://localhost:${PORT}`
const CI = !!process.env.CI

export default defineConfig({
  testDir: './e2e',
  fullyParallel: true,
  forbidOnly: CI,
  retries: CI ? 1 : 0,
  workers: CI ? 2 : undefined,
  timeout: 30_000,
  expect: { timeout: 7_000 },
  reporter: CI ? [['list'], ['html', { open: 'never' }]] : [['list']],
  use: {
    baseURL,
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'desktop',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1280, height: 800 } },
    },
    {
      name: 'mobile',
      // Chromium with a phone-sized viewport and touch (Playwright's iPhone presets need WebKit).
      use: { ...devices['Desktop Chrome'], viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true },
    },
  ],
  webServer: external
    ? undefined
    : {
        // Mock build goes to its own folder so it never replaces the real dist/ that run.ps1 serves.
        command: 'npm run build:mock && npm run preview:mock',
        url: baseURL,
        reuseExistingServer: !CI,
        timeout: 180_000,
        stdout: 'ignore',
        stderr: 'pipe',
      },
})
