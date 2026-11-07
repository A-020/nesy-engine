/** Shared steps for the browser tests (Tasks 4.19 and 4.21). */
import path from 'node:path'

import AxeBuilder from '@axe-core/playwright'
import { expect } from '@playwright/test'
import type { APIRequestContext, Page, TestInfo } from '@playwright/test'

/** Screenshots for review: frontend/test-results/screens (git-ignored). */
export const SCREENS = path.resolve(import.meta.dirname, '..', 'test-results', 'screens')

export const ADMIN = { email: 'admin@example.com', password: 'secure123', display_name: 'Admin' }

/** The first account becomes the admin; later runs sign in instead. */
export async function signIn(page: Page, request: APIRequestContext) {
  const r = await request.post('/api/auth/register', { data: ADMIN })
  if (r.status() !== 201 && r.status() !== 409) throw new Error(`register: ${r.status()}`)
  const login = await page.request.post('/api/auth/login', {
    data: { email: ADMIN.email, password: ADMIN.password },
  })
  expect(login.ok()).toBeTruthy()
}

/** WCAG 2.1 A and AA, in the real browser (colour contrast included). */
export async function audit(page: Page, info: TestInfo, name: string) {
  await page.waitForLoadState('networkidle')
  await page.screenshot({ path: path.join(SCREENS, `${info.project.name}-${name}.png`), fullPage: true })
  const result = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  const problems = result.violations.map((v) => ({
    rule: v.id, impact: v.impact, help: v.help,
    nodes: v.nodes.slice(0, 5).map((n) => `${n.target.join(' ')}  ${n.failureSummary?.split('\n').slice(1, 2).join(' ').trim() ?? ''}`),
  }))
  expect(problems, `${name}: accessibility problems`).toEqual([])
  // Responsive: the page itself never scrolls sideways (only the graph and wide tables may,
  // inside their own focusable regions). WCAG 1.4.10 Reflow.
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow, `${name}: the page is wider than the screen`).toBeLessThanOrEqual(0)
}

export async function ask(page: Page, text: string) {
  const box = page.getByRole('textbox', { name: 'Message' })
  await expect(page.getByRole('button', { name: /^Model: / })).toBeVisible()
  await box.fill(text)
  await box.press('Enter')
  // From the new chat page the app first creates the chat and moves to /chat/<id> (Task 4.21: a
  // test read the URL before that move and got "/").
  await expect(page).toHaveURL(/\/chat\/[0-9a-f]+$/)
  await expect(page.getByRole('button', { name: 'Send message' })).toBeVisible({ timeout: 30_000 })
}
