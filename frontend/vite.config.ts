import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

import { cspPlugin } from './csp.js'

// The FastAPI backend (Phase 4, Stage A). 127.0.0.1, not localhost: on Windows
// localhost tries IPv6 first and adds a delay (see README.md, Setup).
const API_TARGET = process.env.NESY_API ?? 'http://127.0.0.1:8000'

// https://vite.dev/config/
export default defineConfig({
  // Task 4.20: the Content Security Policy is added to the built page (csp.ts)
  plugins: [react(), tailwindcss(), cspPlugin()],
  resolve: {
    alias: { '@': path.resolve(import.meta.dirname, './src') },
  },
  server: {
    port: 5173,
    strictPort: true,
    // The browser sees the app and the API on one origin, so the httpOnly
    // SameSite=Lax session cookie works without CORS. SSE streams pass through.
    proxy: {
      '/api': { target: API_TARGET, changeOrigin: false },
    },
  },
  test: {
    environment: 'node',
    include: ['src/**/*.test.ts', 'src/**/*.test.tsx'],
    setupFiles: ['src/test/setup.ts'],
  },
})
