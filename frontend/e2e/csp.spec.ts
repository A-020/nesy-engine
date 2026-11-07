/**
 * Task 4.20: the Content Security Policy of the BUILT app (frontend/csp.ts), in real Chromium.
 *
 * The built app (vite build + vite preview on port 5175, the same /api proxy) is used end to
 * end while every CSP violation the browser reports is recorded: sign in, an answer, the attack
 * graph (a separate, lazily loaded file), full screen, the Markdown download (a blob: URL), a
 * notice (the notice library adds a <style> element) and the theme switch. None may be blocked.
 * Then an inline script is injected on purpose: it MUST be blocked, which proves the policy is on.
 */
import { expect, test } from '@playwright/test'

import { ask, signIn } from './helpers'

const BUILT = 'http://127.0.0.1:5175'

test.use({ baseURL: BUILT })

test('the built app works under its Content Security Policy, and the policy blocks inline scripts', async ({ page, request }) => {
  test.skip(test.info().project.name !== 'desktop-light', 'one project is enough')
  await page.addInitScript(() => {
    const w = window as unknown as { cspViolations: string[] }
    w.cspViolations = []
    document.addEventListener('securitypolicyviolation', (e) => {
      w.cspViolations.push(`${e.violatedDirective} ${e.blockedURI}`)
    })
  })
  const consoleErrors: string[] = []
  page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()) })
  const violations = () => page.evaluate(() => (window as unknown as { cspViolations: string[] }).cspViolations)

  await signIn(page, request)
  await page.goto('/')
  const meta = await page.locator('meta[http-equiv="Content-Security-Policy"]').getAttribute('content')
  expect(meta).toContain("script-src 'self' 'sha256-")
  expect(meta).toContain("object-src 'none'")
  // the theme script ran (it is allowed by its hash): <html> has a colour scheme set
  expect(await page.evaluate(() => document.documentElement.style.colorScheme)).toBe('light')

  await ask(page, 'My login page accepts unsanitised input and has no rate limiting')
  const card = page.getByRole('article', { name: 'Assessment' })
  await expect(card).toBeVisible()
  await card.getByRole('tab', { name: 'Attack graph' }).click()
  await expect(card.locator('[data-node]').first()).toBeVisible()
  await card.getByRole('button', { name: 'Open full screen' }).click()
  await expect(page.getByRole('dialog', { name: 'Attack graph' }).locator('[data-node]').first()).toBeVisible()
  await page.keyboard.press('Escape')

  const download = page.waitForEvent('download')
  await card.getByRole('button', { name: 'Download as Markdown' }).click()
  expect((await download).suggestedFilename()).toMatch(/^nesy-assess-\d{4}-\d{2}-\d{2}\.md$/)

  await card.getByRole('button', { name: 'Good answer' }).click()
  await expect(page.getByText('Your feedback is saved with this answer.')).toBeVisible()

  await page.getByRole('button', { name: /^Account menu for / }).click()
  await page.getByRole('menuitemradio', { name: 'Dark' }).click()
  await expect(page.locator('html')).toHaveClass(/dark/)
  await page.keyboard.press('Escape')

  expect(await violations(), 'the app itself must not be blocked').toEqual([])
  expect(consoleErrors.filter((e) => /Content Security Policy|Refused to/i.test(e))).toEqual([])

  // The policy is really on: an injected inline script is refused and does not run.
  await page.evaluate(() => {
    const s = document.createElement('script')
    s.textContent = 'window.injected = true'
    document.body.appendChild(s)
  })
  expect(await page.evaluate(() => (window as unknown as { injected?: boolean }).injected)).toBeUndefined()
  await expect.poll(violations).toContainEqual(expect.stringMatching(/^script-src/))
})
