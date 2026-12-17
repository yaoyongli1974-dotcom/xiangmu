import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { defineConfig, loadEnv } from 'vite'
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

// The SPA always talks to the same `/api/v1` paths in production (Nginx
// same-origin deployment). During local development the proxy forwards them to
// the FastAPI service so cookies and CORS behave like production.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const proxyTarget = env.VITE_API_PROXY_TARGET || 'http://localhost:8000'
  return {
    define: {
      __APP_VERSION__: JSON.stringify(appVersion),
    },
    plugins: [react()],
    server: {
      port: 5173,
      proxy: {
        '/api': {
          target: proxyTarget,
          changeOrigin: true,
        },
      },
    },
    build: {
      sourcemap: false,
      outDir: 'dist',
    },
  }
})
