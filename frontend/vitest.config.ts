import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    css: false,
    restoreMocks: true,
    clearMocks: true,
    // antd + jsdom interaction tests are CPU-heavy; CI runners are slower than
    // local machines, so give async tests headroom to avoid flaky timeouts.
    testTimeout: 20000,
  },
})
