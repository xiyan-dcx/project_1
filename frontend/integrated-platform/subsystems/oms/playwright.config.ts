import { defineConfig, devices } from '@playwright/test'

const browserTestPort = Number(process.env.OMS_BROWSER_PORT ?? 3000)
if (!Number.isInteger(browserTestPort) || browserTestPort < 1 || browserTestPort > 65535) {
  throw new Error('OMS_BROWSER_PORT must be an integer between 1 and 65535')
}
const browserTestUrl = `http://127.0.0.1:${browserTestPort}`

export default defineConfig({
  testDir: './tests/browser',
  use: { baseURL: browserTestUrl, trace: 'retain-on-failure' },
  webServer: {
    command: `npm run dev -- --host 127.0.0.1 --port ${browserTestPort}`,
    url: browserTestUrl,
    reuseExistingServer: false,
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'] } },
    { name: 'mobile', use: { ...devices['iPhone 13'], defaultBrowserType: 'chromium' } },
  ],
})
