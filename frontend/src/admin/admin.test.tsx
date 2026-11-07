// @vitest-environment jsdom
/**
 * Task 4.18: the admin page with the real routes, providers and API client
 * against the fake backend (real fixtures: health, models, stats, users).
 */
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it } from 'vitest'

import { apiError, installFakeBackend } from '@/test/fake-backend'
import type { FakeBackend } from '@/test/fake-backend'
import { renderApp } from '@/test/render-app'
import statsFixture from '@/api/fixtures/admin_stats.json'
import { rank } from './labels'

let fake: FakeBackend
beforeEach(() => {
  fake = installFakeBackend({ signedIn: true })
})

const calls = (path: string) => fake.calls.filter((c) => c.path === path)

describe('access', () => {
  it('a normal user sees "Administrators only"', async () => {
    fake.user = { ...fake.user, role: 'user' }
    renderApp('/admin')
    expect(await screen.findByRole('heading', { name: 'Administrators only' })).toBeInTheDocument()
    expect(calls('/api/admin/stats')).toHaveLength(0)
  })
})

describe('overview', () => {
  it('shows the system, the models and the headline numbers', async () => {
    renderApp('/admin')
    expect(await screen.findByRole('heading', { level: 1, name: 'Admin' })).toBeInTheDocument()
    const system = (await screen.findByRole('heading', { name: 'System' })).closest('section')!
    expect(await within(system).findByText('database')).toBeInTheDocument()
    expect(system).toHaveTextContent('All parts working')
    const tiles = await screen.findByLabelText('Headline numbers')
    expect(tiles).toHaveTextContent('Runs4')
    expect(tiles).toHaveTextContent('Users2active of 2, 1 admin')
    // Measured times change each time the fixtures are made (Task 4.19a), so read them from it.
    expect(tiles).toHaveTextContent(`Median answer time${statsFixture.latency_ms.median} ms`)
    expect(tiles).toHaveTextContent('Checker acceptance100%')
    expect(tiles).toHaveTextContent('Fact coverage100%')
    const models = screen.getByRole('heading', { name: 'Models' }).closest('section')!
    expect(models).toHaveTextContent('echo-fixture (default)')
  })

  it('each breakdown is ranked bars with a full label per row, in the validated colour', async () => {
    fake.stats = { ...fake.stats, by_intent: { assess: 6, verify: 3, describe: 1 } }
    renderApp('/admin')
    const intent = await screen.findByRole('region', { name: 'By intent' })
    const rows = within(intent).getAllByRole('listitem')
    expect(rows.map((r) => r.textContent?.split(/\d/)[0])).toEqual(['Assessment', 'Verification', 'Knowledge base entry'])
    expect(within(intent).getByLabelText('Assessment: 6 runs, 60% of 10')).toBeInTheDocument()
    expect(within(intent).getByLabelText('Knowledge base entry: 1 run, 10% of 10')).toBeInTheDocument()
    const bars = intent.querySelectorAll<HTMLElement>('[data-bar]')
    expect(bars[0]!.style.width).toBe('100%')
    expect(bars[1]!.style.width).toBe('50%')
    expect(bars[0]!.style.background).toBe('var(--viz-1)')
  })

  it('the same numbers are in a table view', async () => {
    renderApp('/admin')
    await screen.findByRole('region', { name: 'By intent' })
    fireEvent.click(screen.getByText('Show the numbers as a table'))
    const table = screen.getByRole('table', { name: 'Runs by breakdown' })
    expect(within(table).getAllByRole('row').length).toBeGreaterThan(5)
    expect(table).toHaveTextContent('By modelecho-fixture4')
  })

  it('the date range filters the statistics', async () => {
    const { user: u } = renderApp('/admin')
    const from = await screen.findByLabelText('From')
    fireEvent.change(from, { target: { value: '2026-11-01' } })
    await waitFor(() => expect(calls('/api/admin/stats').some((c) => c.query.since === '2026-11-01')).toBe(true))
    await u.click(screen.getByRole('button', { name: 'All time' }))
    // back to the cached all-time numbers: the filter is cleared (no new request is needed)
    expect(from).toHaveValue('')
    expect(screen.queryByRole('button', { name: 'All time' })).not.toBeInTheDocument()
    expect(calls('/api/admin/stats').some((c) => c.query.since === undefined)).toBe(true)
  })
})

describe('users', () => {
  async function openUsers() {
    const view = renderApp('/admin')
    await view.user.click(await screen.findByRole('tab', { name: 'Users' }))
    await screen.findByRole('table', { name: 'User accounts' })
    return view
  }
  const table = () => screen.getByRole('table', { name: 'User accounts' })
  const row = (email: string) => within(table()).getByText(email).closest('tr')!

  it('lists accounts with counts; your own row has no actions', async () => {
    await openUsers()
    const me = row('student@example.com')
    expect(me).toHaveTextContent('Admin')
    expect(me).toHaveTextContent('You')
    expect(within(me).queryByRole('button')).not.toBeInTheDocument()
    const analyst = row('analyst@example.com')
    expect(analyst).toHaveTextContent('User')
    expect(within(analyst).getByRole('button', { name: 'Make admin: Analyst' })).toBeInTheDocument()
  })

  it('disabling asks first, says what happens, then updates the row', async () => {
    const { user: u } = await openUsers()
    await u.click(within(row('analyst@example.com')).getByRole('button', { name: 'Disable Analyst' }))
    const dialog = await screen.findByRole('alertdialog', { name: 'Disable Analyst?' })
    expect(dialog).toHaveTextContent('signed out at once')
    await u.click(within(dialog).getByRole('button', { name: 'Disable' }))
    expect(await screen.findByText('Analyst: disable done')).toBeInTheDocument()
    await waitFor(() => expect(row('analyst@example.com')).toHaveTextContent('Disabled'))
    expect(fake.calls.find((c) => c.method === 'PATCH')?.body).toEqual({ is_active: false })
  })

  it('making an admin warns that admins can export every question', async () => {
    const { user: u } = await openUsers()
    await u.click(within(row('analyst@example.com')).getByRole('button', { name: 'Make admin: Analyst' }))
    const dialog = await screen.findByRole('alertdialog', { name: 'Make Analyst an admin?' })
    expect(dialog).toHaveTextContent('export every run')
    await u.click(within(dialog).getByRole('button', { name: 'Make admin' }))
    await waitFor(() => expect(row('analyst@example.com')).toHaveTextContent('Admin'))
    expect(fake.calls.find((c) => c.method === 'PATCH')?.body).toEqual({ role: 'admin' })
  })

  it('Gemini: admins always; a user is approved and withdrawn after a confirmation (Task 4.20)', async () => {
    const { user: u } = await openUsers()
    expect(row('student@example.com')).toHaveTextContent('Always')
    await u.click(within(row('analyst@example.com')).getByRole('button', { name: 'Approve Gemini for Analyst' }))
    const dialog = await screen.findByRole('alertdialog', { name: 'Approve Gemini for Analyst?' })
    expect(dialog).toHaveTextContent('shared limit of 20 requests a day')
    await u.click(within(dialog).getByRole('button', { name: 'Approve Gemini' }))
    expect(await within(row('analyst@example.com')).findByRole('button', { name: 'Withdraw Gemini from Analyst' }))
      .toBeInTheDocument()
    expect(fake.calls.filter((c) => c.method === 'PATCH').at(-1)?.body).toEqual({ gemini: true })

    await u.click(within(row('analyst@example.com')).getByRole('button', { name: 'Withdraw Gemini from Analyst' }))
    await u.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Withdraw Gemini' }))
    expect(await within(row('analyst@example.com')).findByRole('button', { name: 'Approve Gemini for Analyst' }))
      .toBeInTheDocument()
    expect(fake.calls.filter((c) => c.method === 'PATCH').at(-1)?.body).toEqual({ gemini: false })
  })

  it('cancel changes nothing', async () => {
    const { user: u } = await openUsers()
    await u.click(within(row('analyst@example.com')).getByRole('button', { name: 'Disable Analyst' }))
    await u.click(await screen.findByRole('button', { name: 'Cancel' }))
    expect(fake.calls.some((c) => c.method === 'PATCH')).toBe(false)
  })

  it('a refusal from the server is shown', async () => {
    fake.fail = (m) => (m === 'PATCH'
      ? apiError(409, 'conflict', 'There must be at least one active administrator.') : undefined)
    const { user: u } = await openUsers()
    await u.click(within(row('analyst@example.com')).getByRole('button', { name: 'Disable Analyst' }))
    await u.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Disable' }))
    expect(await screen.findByText('There must be at least one active administrator.')).toBeInTheDocument()
  })

  it('search asks the server', async () => {
    const { user: u } = await openUsers()
    await u.type(screen.getByRole('searchbox', { name: 'Search users' }), 'analyst')
    await waitFor(() => expect(calls('/api/admin/users').some((c) => c.query.q === 'analyst')).toBe(true))
    await waitFor(() => expect(within(table()).queryByText('student@example.com')).not.toBeInTheDocument())
    expect(screen.getByText('1 user matching "analyst"')).toBeInTheDocument()
  })
})

describe('export', () => {
  it('the filters build the download link', async () => {
    const { user: u } = renderApp('/admin')
    await u.click(await screen.findByRole('tab', { name: 'Export' }))
    const link = screen.getByRole('link', { name: /Download CSV/ })
    expect(link).toHaveAttribute('href', '/api/admin/runs/export?format=csv')
    expect(link).toHaveAttribute('download')
    await u.click(screen.getByRole('radio', { name: 'JSON' }))
    await u.selectOptions(screen.getByLabelText('Mode'), 'slm')
    await u.selectOptions(screen.getByLabelText('Intent'), 'verify')
    fireEvent.change(screen.getByLabelText('From'), { target: { value: '2026-11-01' } })
    expect(screen.getByRole('link', { name: /Download JSON/ }))
      .toHaveAttribute('href', '/api/admin/runs/export?format=json&mode=slm&intent=verify&since=2026-11-01')
  })
})

describe('the account menu', () => {
  it('leads admins to the admin page', async () => {
    const { router, user: u } = renderApp('/')
    await u.click(await screen.findByRole('button', { name: "Student student@example.com, account menu" }))
    await u.click(await screen.findByRole('menuitem', { name: 'Admin page' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/admin'))
  })
})

it('ranks largest first, ties by name', () => {
  expect(rank({ b: 2, a: 2, c: 5 }).map((p) => p.key)).toEqual(['c', 'a', 'b'])
})
