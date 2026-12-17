import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

function readAppVersion(): string {
  for (const candidate of ['../VERSION', './VERSION']) {
    try {
      return readFileSync(fileURLToPath(new URL(candidate, import.meta.url)), 'utf-8').trim()
    } catch {
      // try next candidate
    }
  }
  throw new Error('VERSION file not found')
}

const appVersion = readAppVersion()

export default defineConfig({
  define: {
    __APP_VERSION__: JSON.stringify(appVersion),
  },
  plugins: [react()],
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    css: false,
    restoreMocks: true,
    clearMocks: true,
    // antd + jsdom interaction tests are CPU-heavy; CI runners are slower than
    // local machines, so give async tests headroom to avoid flaky timeouts
    // (the v0.9 cost/workbench flows involve several sequential modals).
    testTimeout: 40000,
  },
})
