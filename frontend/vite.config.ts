import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

// The SPA always talks to the same `/api/v1` paths in production (Nginx
// same-origin deployment). During local development the proxy forwards them to
// the FastAPI service so cookies and CORS behave like production.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const proxyTarget = env.VITE_API_PROXY_TARGET || 'http://localhost:8000'
  return {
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
