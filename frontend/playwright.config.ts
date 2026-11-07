/**
 * Tasks 4.19 and 4.21: browser tests in real Chromium.
 *
 *   npm run e2e            (from frontend/; starts both servers itself)
 *
 * Servers (own ports, so a running dev setup on 8000 and 5173 is not touched):
 *   8011  the offline demo backend: the real API and NeSyService on the test
 *         knowledge base, a keyword stand-in for the model, a fresh temp
 *         database (scripts/demo_server.py). No Neo4j, Ollama or Gemini.
 *   5174  Vite, proxying /api to 8011
 *   5175  the BUILT app (vite build, then vite preview, same proxy): Task 4.20 checks its
 *         Content Security Policy (e2e/csp.spec.ts)
 *
 * Projects: desktop and phone, each in light and dark (the app's "System"
 * theme follows the browser's colour scheme).
 */
import path from 'node:path'
import { defineConfig, devices } from '@playwright/test'

const API_PORT = 8011
const WEB_PORT = 5174
export const BUILT_PORT = 5175
const root = path.resolve(import.meta.dirname, '..')
const python = process.platform === 'win32'
  ? path.join(root, '.venv', 'Scripts', 'python.exe')
  : path.join(root, '.venv', 'bin', 'python')

const desktop = { viewport: { width: 1440, height: 900 } }
const phone = { ...devices['Pixel 7'] } // Chromium, 412 x 915, touch

export default defineConfig({
  testDir: './e2e',
  outputDir: './test-results/e2e',
  fullyParallel: false,
  workers: 1, // one demo database
  reporter: [['list']],
  timeout: 60_000,
  use: { baseURL: `http://127.0.0.1:${WEB_PORT}`, trace: 'retain-on-failure' },
  projects: [
    { name: 'desktop-light', use: { ...desktop, colorScheme: 'light' } },
    { name: 'desktop-dark', use: { ...desktop, colorScheme: 'dark' } },
    { name: 'phone-light', use: { ...phone, colorScheme: 'light' } },
    { name: 'phone-dark', use: { ...phone, colorScheme: 'dark' } },
    // the narrowest common phone (WCAG 1.4.10 Reflow checks at 320 CSS px of content width)
    { name: 'small-phone', use: { ...phone, viewport: { width: 360, height: 640 }, colorScheme: 'light' } },
  ],
  webServer: [
    {
      command: `"${python}" -m uvicorn --factory scripts.demo_server:build_app --host 127.0.0.1 --port ${API_PORT}`,
      cwd: root,
      url: `http://127.0.0.1:${API_PORT}/api/health`,
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: `npx vite --host 127.0.0.1 --port ${WEB_PORT} --strictPort`,
      url: `http://127.0.0.1:${WEB_PORT}`,
      env: { NESY_API: `http://127.0.0.1:${API_PORT}` },
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: `npx vite build && npx vite preview --host 127.0.0.1 --port ${BUILT_PORT} --strictPort`,
      url: `http://127.0.0.1:${BUILT_PORT}`,
      env: { NESY_API: `http://127.0.0.1:${API_PORT}` },
      reuseExistingServer: false,
      timeout: 180_000,
    },
  ],
})
