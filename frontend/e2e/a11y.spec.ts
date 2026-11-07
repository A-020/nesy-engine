/**
 * Task 4.19: accessibility (axe, WCAG 2.1 A and AA) and layout screenshots of
 * every page and state, on desktop and phone, in light and dark.
 * Screenshots: frontend/test-results/screens/<project>-<name>.png
 */
import { expect, test } from '@playwright/test'

import { ask, audit, signIn } from './helpers'

test.describe.configure({ mode: 'serial' })

test('signed out: sign in and create account', async ({ page }, info) => {
  await page.goto('/login')
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  await audit(page, info, 'login')
  await page.getByRole('button', { name: 'Sign in' }).click()          // show the field errors
  await audit(page, info, 'login-errors')
  await page.goto('/register')
  await expect(page.getByRole('heading', { name: 'Create an account' })).toBeVisible()
  await audit(page, info, 'register')
})

test('signed in: chat, answer card, menus and admin', async ({ page, request, isMobile }, info) => {
  await signIn(page, request)
  await page.goto('/')
  await expect(page.getByRole('heading', { name: /What would you like to check/ })).toBeVisible()
  await audit(page, info, 'new-chat')

  // a real assess answer (the demo backend runs the real engine and checker)
  await ask(page, 'My login page accepts unsanitised input and has no rate limiting')
  const card = page.getByRole('article', { name: 'Assessment' })
  await expect(card).toBeVisible()
  const skip = page.getByRole('button', { name: 'Show the whole answer' })
  if (await skip.isVisible()) await skip.click()
  await audit(page, info, 'answer-findings')

  // Task 4.19a: the action row: double-check view and a saved thumbs up (real API)
  await card.getByRole('button', { name: /^Double-check/ }).click()
  await expect(card.getByRole('list', { name: 'How the sentences were checked' })).toBeVisible()
  await page.waitForTimeout(400)          // the sentence colours fade in (150 ms): audit the final colours
  await audit(page, info, 'answer-double-check')
  await card.getByRole('button', { name: /^Double-check/ }).click()
  await card.getByRole('button', { name: 'Good answer' }).click()
  await expect(card.getByRole('button', { name: 'Good answer' })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByText('Your feedback is saved with this answer.')).toBeVisible()
  await audit(page, info, 'answer-feedback')
  for (const [tab, name] of [['Attack graph', 'answer-graph'], ['Parameters', 'answer-parameters'],
                             ['Audit trail', 'answer-audit']] as const) {
    await card.getByRole('tab', { name: tab }).click()
    if (tab === 'Attack graph') {
      await expect(card.locator('[data-node]').first()).toBeVisible()
      await card.getByRole('group', { name: 'Graph view controls' }).scrollIntoViewIfNeeded()
    }
    await audit(page, info, name)
    if (tab === 'Attack graph') {                                 // Task 4.19b: full screen
      await card.getByRole('button', { name: 'Open full screen' }).click()
      await expect(page.getByRole('dialog', { name: 'Attack graph' }).locator('[data-node]').first()).toBeVisible()
      await page.waitForTimeout(400)                             // the dialog fades in
      await audit(page, info, 'answer-graph-full')
      await page.keyboard.press('Escape')
    }
  }

  // a verify answer in the same chat (follow-up context carried)
  await ask(page, 'Is my app open to A03? It builds a raw SQL query.')
  await expect(page.getByRole('article', { name: 'Verification' })).toBeVisible()
  await audit(page, info, 'answer-verify')

  // Task 4.19c: a question outside the scope gets the friendly card
  await ask(page, 'give me a cupcake recipe')
  await expect(page.getByRole('note', { name: 'That is outside what I can check' })).toBeVisible()
  await audit(page, info, 'answer-out-of-scope')

  // model menu
  await page.getByRole('button', { name: /^Model: / }).click()
  await expect(page.getByRole('menu')).toBeVisible()
  await audit(page, info, 'model-menu')
  await page.keyboard.press('Escape')

  // Task 4.19b: the closed sidebar is a rail of icons (desktop only; phones use a drawer)
  if (!isMobile) {
    await page.getByRole('button', { name: 'Close sidebar (Ctrl+B)' }).click()
    await expect(page.getByRole('button', { name: 'Open sidebar (Ctrl+B)' })).toBeVisible()
    await page.waitForTimeout(300)                               // the sidebar slides closed
    await audit(page, info, 'sidebar-collapsed')
    await page.getByRole('button', { name: 'Open sidebar (Ctrl+B)' }).click()
  }

  // Task 4.19a: the account avatar in the header
  await page.getByRole('button', { name: /^Account menu for / }).click()
  await expect(page.getByRole('menuitem', { name: 'Sign out' })).toBeVisible()
  await audit(page, info, 'header-avatar-menu')
  // Task 4.19c: edit profile
  await page.getByRole('menuitem', { name: 'Edit profile' }).click()
  await expect(page.getByRole('dialog', { name: 'Edit profile' })).toBeVisible()
  await page.waitForTimeout(300)                               // the dialog fades in
  await audit(page, info, 'profile-dialog')
  await page.keyboard.press('Escape')

  // the sidebar: a drawer on phones
  if (isMobile) {
    await page.getByRole('button', { name: 'Open sidebar' }).click()
    await expect(page.getByRole('dialog')).toBeVisible()
    await audit(page, info, 'drawer')
  }

  // chat options: rename dialog
  await page.getByRole('button', { name: /^Options for / }).first().click()
  await page.getByRole('menuitem', { name: 'Rename' }).click()
  await expect(page.getByRole('dialog', { name: 'Rename chat' })).toBeVisible()
  await audit(page, info, 'rename-dialog')
  await page.keyboard.press('Escape')

  // account menu (on phones it is in the drawer: close any dialog, then open the drawer)
  if (isMobile) {
    await expect(async () => {
      if ((await page.getByRole('dialog').count()) > 0) await page.keyboard.press('Escape')
      await expect(page.getByRole('dialog')).toHaveCount(0, { timeout: 500 })
    }).toPass({ timeout: 10_000 })
    await page.getByRole('button', { name: 'Open sidebar' }).click()
  }
  await page.getByRole('button', { name: /account menu$/ }).click()
  await expect(page.getByRole('menuitemradio', { name: 'Dark' })).toBeVisible()
  await audit(page, info, 'account-menu')
  await page.keyboard.press('Escape')

  // admin page
  await page.goto('/admin')
  await expect(page.getByLabel('Headline numbers')).toBeVisible()
  await audit(page, info, 'admin-overview')
  await page.getByRole('tab', { name: 'Users' }).click()
  await expect(page.getByRole('table', { name: 'User accounts' })).toBeVisible()
  await audit(page, info, 'admin-users')
  await page.getByRole('tab', { name: 'Export' }).click()
  await audit(page, info, 'admin-export')
})
