/**
 * Task 4.21: end-to-end user journeys in real Chromium, against the real API and NeSyService
 * (the offline demo backend: real engine, checker and database; a keyword stand-in for the
 * model, so no Neo4j, Ollama or Gemini). Each test starts in a fresh browser and uses its own
 * accounts, so the tests do not depend on each other or on their order.
 *
 * The accessibility, keyboard and Content Security Policy checks are in a11y.spec.ts,
 * keyboard.spec.ts and csp.spec.ts. These tests check that the features work from start to end.
 */
import { readFile } from 'node:fs/promises'

import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'

import { ADMIN, ask, signIn } from './helpers'

const unique = () => `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`

/** Sign up through the form, as a person would. */
async function signUp(page: Page, name: string) {
  const email = `user-${unique()}@example.com`
  await page.goto('/register')
  await page.getByLabel('Display name').fill(name)
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill('secure123')
  await page.getByLabel('Confirm password').fill('secure123')
  await page.getByRole('button', { name: /create account/i }).click()
  await expect(page.getByRole('heading', { name: new RegExp(`Hello, ${name.split(' ')[0]}\\.`) })).toBeVisible()
  return email
}

async function signOut(page: Page) {
  await page.getByRole('button', { name: /^Account menu for / }).click()
  await page.getByRole('menuitem', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/login$/)
}

/** The answer's typing effect is skipped, so the whole text and its controls are present. */
async function wholeAnswer(page: Page) {
  const skip = page.getByRole('button', { name: 'Show the whole answer' })
  if (await skip.isVisible()) await skip.click()
}

// The journeys use one desktop browser; responsive layout is covered by a11y.spec.ts.
test.beforeEach(() => {
  test.skip(test.info().project.name !== 'desktop-light', 'functional journeys run once, on desktop')
})

test('a new user signs up, gets an assessment, follows up, manages the chat and signs out', async ({ page }) => {
  await signIn(page, page.request)                       // the admin exists (first account)
  await page.context().clearCookies()
  await signUp(page, 'Nur Aisyah')

  // 1. An assessment from the engine
  await ask(page, 'My login page accepts unsanitised input and has no rate limiting')
  await expect(page).toHaveURL(/\/chat\/[0-9a-f]+$/)
  const assess = page.getByRole('article', { name: 'Assessment' })
  await expect(assess).toBeVisible()
  await wholeAnswer(page)
  await expect(assess.getByText('Critical 9.5').first()).toBeVisible()          // header badge
  const findings = assess.getByRole('tabpanel')
  await expect(findings).toContainText('A03')
  await expect(findings).toContainText('A07')
  // the follow-up context is kept for the next question
  const context = page.getByText('Follow-up questions also use:')
  await expect(context).toBeVisible()
  await expect(page.locator('span', { hasText: /^unsanitised input$/ }).last()).toBeVisible()

  // 2. A follow-up that is reasoned over the earlier indicators (backward chaining)
  await ask(page, 'Is my app open to A03? It builds a raw SQL query.')
  const verify = page.getByRole('article', { name: 'Verification' })
  await expect(verify).toBeVisible()
  await expect(verify).toContainText('Proven')
  await expect(verify).toContainText('raw sql query (new)')

  // 3. Clear the context: the messages stay
  await page.getByRole('button', { name: 'Clear' }).click()
  await expect(context).toHaveCount(0)
  await expect(page.getByRole('article', { name: 'Verification' })).toBeVisible()

  // 4. The chat in the sidebar: rename, pin, search, then delete
  const title = 'Login page review'
  await page.getByRole('button', { name: /^Options for / }).first().click()
  await page.getByRole('menuitem', { name: 'Rename' }).click()
  const rename = page.getByRole('dialog', { name: 'Rename chat' })
  await rename.getByLabel('Title').fill(title)
  await rename.getByRole('button', { name: 'Save' }).click()
  const history = page.getByRole('navigation', { name: 'Chat history' })
  await expect(history.getByRole('link', { name: title })).toBeVisible()
  await page.getByRole('button', { name: `Options for ${title}` }).click()
  await page.getByRole('menuitem', { name: 'Pin' }).click()
  await expect(history.getByText('Pinned')).toBeVisible()
  await page.getByRole('searchbox', { name: 'Search chats' }).fill('raw SQL')     // message text
  await expect(history.getByRole('link', { name: title })).toBeVisible()
  await page.getByRole('searchbox', { name: 'Search chats' }).fill('nothing like this')
  await expect(history).toContainText('No chats match')
  await page.getByRole('searchbox', { name: 'Search chats' }).fill('')
  await page.getByRole('button', { name: `Options for ${title}` }).click()
  await page.getByRole('menuitem', { name: 'Delete' }).click()
  await page.getByRole('alertdialog', { name: 'Delete this chat?' }).getByRole('button', { name: 'Delete' }).click()
  await expect(page).toHaveURL(/\/$/)
  await expect(history.getByRole('link', { name: title })).toHaveCount(0)

  // 5. Sign out: the session cookie stops working, even a copy of it (Task 4.20)
  const cookie = (await page.context().cookies()).find((c) => c.name === 'nesy_session')
  expect(cookie).toBeTruthy()
  await signOut(page)
  await page.context().addCookies([cookie!])
  expect((await page.request.get('/api/auth/me')).status()).toBe(401)
  await page.goto('/')
  await expect(page).toHaveURL(/\/login/)
})

test('describe and out-of-scope answers; an example goes into the message box', async ({ page }) => {
  await signIn(page, page.request)
  await page.goto('/')
  await ask(page, 'What is A07?')
  await expect(page.getByRole('article', { name: 'Knowledge base entry' })).toBeVisible()

  await ask(page, 'give me a cupcake recipe')
  const card = page.getByRole('note', { name: 'That is outside what I can check' })
  await expect(card).toBeVisible()
  await card.getByRole('button', { name: /^Verify Ask whether/ }).click()
  await expect(page.getByRole('textbox', { name: 'Message' })).toHaveValue('Is my app open to A03? Inputs are not sanitised.')
  await expect(page.getByRole('textbox', { name: 'Message' })).toBeFocused()
})

test('answer actions: feedback is kept after a reload; double-check, copy and download', async ({ page }) => {
  await signIn(page, page.request)
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write'])
  await page.goto('/')
  await ask(page, 'Inputs are unsanitised')
  const card = page.getByRole('article', { name: 'Assessment' })
  await wholeAnswer(page)

  await card.getByRole('button', { name: 'Good answer' }).click()
  await expect(card.getByRole('button', { name: 'Good answer' })).toHaveAttribute('aria-pressed', 'true')
  await page.reload()
  await expect(page.getByRole('article', { name: 'Assessment' }).getByRole('button', { name: 'Good answer' }))
    .toHaveAttribute('aria-pressed', 'true')

  const again = page.getByRole('article', { name: 'Assessment' })
  await again.getByRole('button', { name: /^Double-check/ }).click()
  await expect(again.getByRole('list', { name: 'How the sentences were checked' })).toContainText('checked against the knowledge base')

  await again.getByRole('button', { name: 'Copy the answer' }).click()
  await expect(again.getByRole('button', { name: 'Copied' })).toBeVisible()
  expect(await page.evaluate(() => navigator.clipboard.readText())).toContain('Sources:')

  const download = page.waitForEvent('download')
  await again.getByRole('button', { name: 'Download as Markdown' }).click()
  const file = await (await download).path()
  const text = await readFile(file!, 'utf8')
  expect(text).toContain('# Assessment')
  expect(text).toContain('**Question:** Inputs are unsanitised')
  expect(text).toMatch(/Result hash: [0-9a-f]{16}/)
})

test('a user edits their name; the greeting and both menus show it', async ({ page }) => {
  await signIn(page, page.request)
  await page.context().clearCookies()
  await signUp(page, 'Temp Name')
  await page.getByRole('button', { name: 'Account menu for Temp Name' }).click()
  await page.getByRole('menuitem', { name: 'Edit profile' }).click()
  const dialog = page.getByRole('dialog', { name: 'Edit profile' })
  await dialog.getByLabel('Display name').fill('Hakim Rahman')
  await dialog.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('heading', { name: /Hello, Hakim\./ })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Account menu for Hakim Rahman' })).toBeVisible()
  await page.reload()                                                         // saved on the server
  await expect(page.getByRole('heading', { name: /Hello, Hakim\./ })).toBeVisible()
})

test('an expired session returns to the same chat after signing in again', async ({ page }) => {
  await signIn(page, page.request)
  await page.goto('/')
  await ask(page, 'Inputs are unsanitised')
  const chatUrl = page.url()
  await page.context().clearCookies()                                         // the session ends
  await page.goto(chatUrl)
  await expect(page).toHaveURL(/\/login\?next=%2Fchat%2F/)
  await page.getByLabel('Email').fill(ADMIN.email)
  await page.getByLabel('Password', { exact: true }).fill(ADMIN.password)       // not "Show password"
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page).toHaveURL(chatUrl)
  await expect(page.getByRole('article', { name: 'Assessment' }).first()).toBeVisible()
})

test('admin: normal users are kept out; the admin approves Gemini and exports the runs', async ({ page, browser }) => {
  // a normal user, in a separate browser
  const other = await browser.newContext()
  const userPage = await other.newPage()
  await signIn(userPage, userPage.request)
  await userPage.context().clearCookies()
  const name = `Analyst ${unique().slice(-5)}`
  const email = await signUp(userPage, name)
  await userPage.goto('/admin')
  await expect(userPage.getByRole('heading', { name: 'Administrators only' })).toBeVisible()
  expect((await userPage.request.get('/api/admin/users')).status()).toBe(403)
  // Gemini is closed to this user until approved (Task 4.20)
  const before = await userPage.request.get('/api/models')
  const llm = (await before.json()).models.find((m: { mode: string }) => m.mode === 'llm')
  expect(llm.available).toBe(false)

  // the admin
  await signIn(page, page.request)
  await page.goto('/admin')
  await expect(page.getByLabel('Headline numbers')).toContainText('Runs')
  await page.getByRole('tab', { name: 'Users' }).click()
  await page.getByRole('searchbox', { name: 'Search users' }).fill(email)
  const row = page.getByRole('row', { name: new RegExp(name) })
  await row.getByRole('button', { name: `Approve Gemini for ${name}` }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Approve Gemini' }).click()
  await expect(row.getByRole('button', { name: `Withdraw Gemini from ${name}` })).toBeVisible()
  const users = await (await page.request.get(`/api/admin/users?q=${encodeURIComponent(email)}`)).json()
  expect(users.items[0].gemini).toBe(true)

  // the export: a CSV with one row per run, as many as the server says
  await page.getByRole('tab', { name: 'Export' }).click()
  const download = page.waitForEvent('download')
  await page.getByRole('link', { name: /Download CSV/ }).click()
  const csv = (await readFile((await (await download).path())!, 'utf8')).replace(/^﻿/, '')
  const lines = csv.trim().split('\n')
  expect(lines[0]).toMatch(/^run_id,created_at,user_id,/)
  expect(lines[0]).toContain(',feedback')
  const count = Number((await page.request.get('/api/admin/runs/export?format=csv')).headers()['x-run-count'])
  expect(count).toBeGreaterThan(0)
  expect(lines.length - 1).toBeGreaterThanOrEqual(count)                     // rows (a query may span lines)
  await other.close()
})

test('a message over 2000 characters cannot be sent', async ({ page }) => {
  await signIn(page, page.request)
  await page.goto('/')
  const box = page.getByRole('textbox', { name: 'Message' })
  await box.fill('x'.repeat(2001))
  await expect(page.getByText('2001 of 2000 characters: please shorten your message')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Send message' })).toBeDisabled()
})
