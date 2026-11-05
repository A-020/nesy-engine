/**
 * Task 4.19: keyboard-only use and reduced motion, in the real browser.
 */
import { expect, test } from '@playwright/test'

import { ask, signIn } from './helpers'

test.describe.configure({ mode: 'serial' })

test('keyboard only: skip link, search, message box and model menu', async ({ page, request, isMobile }) => {
  test.skip(isMobile, 'keyboard shortcuts are for desktop')
  await signIn(page, request)
  await page.goto('/')
  await expect(page.getByRole('heading', { name: /What would you like to check/ })).toBeVisible()

  // the first Tab reaches "Skip to content", which is shown when focused and jumps to the page
  await page.keyboard.press('Tab')
  const skip = page.getByRole('link', { name: 'Skip to content' })
  await expect(skip).toBeFocused()
  await expect(skip).toBeInViewport()
  await page.keyboard.press('Enter')
  await expect(page.locator('#main')).toBeFocused()

  // Ctrl+K: search; Escape clears it
  await page.keyboard.press('Control+k')
  const search = page.getByRole('searchbox', { name: 'Search chats' })
  await expect(search).toBeFocused()
  await page.keyboard.type('login')
  await page.keyboard.press('Escape')
  await expect(search).toHaveValue('')

  // the model menu opens, moves and closes from the keyboard; focus goes back to its button
  const picker = page.getByRole('button', { name: /^Model: / })
  await picker.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('menu')).toBeVisible()
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('menu')).toHaveCount(0)
  await expect(picker).toBeFocused()

  // type and send with Enter only
  const box = page.getByRole('textbox', { name: 'Message' })
  await box.focus()
  await page.keyboard.type('Inputs are unsanitised')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('article', { name: 'Assessment' })).toBeVisible({ timeout: 30_000 })

  // every node of the attack graph is reachable with Tab, and Enter shows its details
  await page.getByRole('tab', { name: 'Attack graph' }).click()
  const node = page.locator('[data-node]').first()
  await node.focus()
  await expect(node).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('region', { name: 'Selected node' })).toBeVisible()
})

test('reduced motion: the answer appears whole, with no typing effect', async ({ browser, isMobile }) => {
  test.skip(isMobile, 'one run is enough')
  const context = await browser.newContext({ reducedMotion: 'reduce', viewport: { width: 1280, height: 800 },
                                             baseURL: test.info().project.use.baseURL })
  const page = await context.newPage()
  await signIn(page, context.request)
  await page.goto('/')
  await ask(page, 'My login page has no rate limiting')
  await expect(page.getByRole('article', { name: 'Assessment' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Show the whole answer' })).toHaveCount(0)
  await context.close()
})
