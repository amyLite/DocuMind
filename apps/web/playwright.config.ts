import { defineConfig } from '@playwright/test'

const baseURL = process.env.DOCUMIND_URL ?? 'http://127.0.0.1:8792'
export default defineConfig({
  testDir: 'e2e',
  workers: 1,
  timeout: 60000,
  use: { baseURL, channel: process.env.CHROME_CHANNEL, acceptDownloads: true },
  webServer: process.env.DOCUMIND_URL
    ? undefined
    : {
        command: 'python -m uvicorn apps.api.main:app --host 127.0.0.1 --port 8792 --no-access-log',
        cwd: '../..',
        url: baseURL + '/health/live',
      },
})
