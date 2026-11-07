// @vitest-environment jsdom
/**
 * Task 4.13: the app shell with the real routes, providers and API client
 * against the fake backend: history, search, paging, rename, pin, delete,
 * the theme and the account menu.
 */
import { screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it } from 'vitest'

import { apiError, chat, installFakeBackend } from '@/test/fake-backend'
import type { FakeBackend } from '@/test/fake-backend'
import { here, renderApp } from '@/test/render-app'

const DAY = 24 * 60 * 60 * 1000
const ago = (days: number) => new Date(Date.now() - days * DAY).toISOString()

let fake: FakeBackend
beforeEach(() => {
  fake = installFakeBackend({
    signedIn: true,
    chats: [
      chat('c1', 'SQL injection on login', ago(0)),
      chat('c2', 'Rate limiting review', ago(1)),
      chat('c3', 'Old XSS question', ago(60)),
      chat('c4', 'Pinned audit', ago(10), true),
    ],
  })
})

const listCalls = () => fake.calls.filter((c) => c.method === 'GET' && c.path === '/api/conversations')

async function openOptions(u: ReturnType<typeof renderApp>['user'], title: string) {
  await u.click(await screen.findByRole('button', { name: `Options for ${title}` }))
}

// ------------------------------------------------------------------ history

describe('chat history', () => {
  it('keeps the server order and adds date headings', async () => {
    renderApp('/')
    await screen.findByRole('link', { name: 'SQL injection on login' })
    const labels = [...document.querySelectorAll('[data-sidebar="group-label"]')].map((e) => e.textContent)
    expect(labels).toEqual(['Pinned', 'Today', 'Yesterday', 'Older'])
    const titles = [...document.querySelectorAll('a[data-sidebar="menu-button"][href^="/chat/"]')]
      .map((e) => e.textContent)
    expect(titles).toEqual(['Pinned audit', 'SQL injection on login', 'Rate limiting review', 'Old XSS question'])
  })

  it('marks the open chat and shows its title in the header and tab', async () => {
    renderApp('/chat/c2')
    const link = await screen.findByRole('link', { name: 'Rate limiting review' })
    expect(link).toHaveAttribute('aria-current', 'page')
    expect(await screen.findByRole('heading', { level: 1, name: 'Rate limiting review' })).toBeInTheDocument()
    expect(document.title).toBe('Rate limiting review | NeSy Security Assistant')
  })

  it('says when there are no chats yet', async () => {
    fake.chats = []
    renderApp('/')
    expect(await screen.findByText('No chats yet. Ask a question to start one.')).toBeInTheDocument()
  })

  it('pages through a long history', async () => {
    fake.chats = Array.from({ length: 35 }, (_, i) => chat(`p${i}`, `Chat ${i}`, ago(i / 100)))
    const { user: u } = renderApp('/')
    await screen.findByRole('link', { name: 'Chat 0' })
    expect(screen.queryByRole('link', { name: 'Chat 30' })).not.toBeInTheDocument()
    await u.click(screen.getByRole('button', { name: 'Show more chats' }))
    expect(await screen.findByRole('link', { name: 'Chat 34' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Show more chats' })).not.toBeInTheDocument()
    expect(listCalls().map((c) => c.query.offset)).toEqual(['0', '30'])
  })

  it('a chat that does not exist (or is not yours) reads "not found"', async () => {
    renderApp('/chat/someone-else')
    expect(await screen.findByRole('heading', { level: 1, name: 'Chat not found' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 2, name: 'This chat is not available' })).toBeInTheDocument()
  })

  it('a failed load offers a retry', async () => {
    fake.fail = (m, p) => (m === 'GET' && p === '/api/conversations'
      ? apiError(500, 'internal_error', 'Something went wrong on the server. Please try again.') : undefined)
    const { user: u } = renderApp('/')
    expect(await screen.findByText('The chat history could not be loaded.')).toBeInTheDocument()
    fake.fail = () => undefined
    await u.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('link', { name: 'SQL injection on login' })).toBeInTheDocument()
  })
})

// ------------------------------------------------------------------ search

describe('search', () => {
  it('asks the server once typing stops, and clears with Escape', async () => {
    const { user: u } = renderApp('/')
    await screen.findByRole('link', { name: 'Old XSS question' })
    const before = listCalls().length
    const box = screen.getByRole('searchbox', { name: 'Search chats' })
    await u.type(box, 'sql')
    await waitFor(() => expect(screen.queryByRole('link', { name: 'Old XSS question' })).not.toBeInTheDocument())
    expect(screen.getByRole('link', { name: 'SQL injection on login' })).toBeInTheDocument()
    const searches = listCalls().slice(before)
    expect(searches.map((c) => c.query.q)).toEqual(['sql']) // one request, not one per letter
    expect(await screen.findByText('1 chat found')).toBeInTheDocument()

    await u.type(box, '{Escape}')
    expect(box).toHaveValue('')
    expect(await screen.findByRole('link', { name: 'Old XSS question' })).toBeInTheDocument()
  })

  it('says when nothing matches', async () => {
    const { user: u } = renderApp('/')
    await u.type(await screen.findByRole('searchbox', { name: 'Search chats' }), 'kerberos')
    expect(await screen.findByText('No chats match "kerberos".')).toBeInTheDocument()
  })

  it('Ctrl+K focuses the search box', async () => {
    const { user: u } = renderApp('/')
    const box = await screen.findByRole('searchbox', { name: 'Search chats' })
    await u.keyboard('{Control>}k{/Control}')
    await waitFor(() => expect(box).toHaveFocus())
  })
})

// ------------------------------------------------------------------ rename, pin, delete

describe('chat options', () => {
  it('renames a chat', async () => {
    const { user: u } = renderApp('/')
    await openOptions(u, 'Rate limiting review')
    await u.click(await screen.findByRole('menuitem', { name: 'Rename' }))
    const dialog = await screen.findByRole('dialog', { name: 'Rename chat' })
    const field = within(dialog).getByLabelText('Title')
    expect(field).toHaveValue('Rate limiting review')
    await u.clear(field)
    await u.type(field, '  Login   throttling ')
    await u.click(within(dialog).getByRole('button', { name: 'Save' }))
    expect(await screen.findByRole('link', { name: 'Login throttling' })).toBeInTheDocument()
    expect(fake.calls.find((c) => c.method === 'PATCH')?.body).toEqual({ title: 'Login throttling' })
  })

  it('an empty title is refused before sending', async () => {
    const { user: u } = renderApp('/')
    await openOptions(u, 'Rate limiting review')
    await u.click(await screen.findByRole('menuitem', { name: 'Rename' }))
    const dialog = await screen.findByRole('dialog', { name: 'Rename chat' })
    await u.clear(within(dialog).getByLabelText('Title'))
    await u.click(within(dialog).getByRole('button', { name: 'Save' }))
    expect(within(dialog).getByLabelText('Title')).toHaveAccessibleDescription('Enter a title.')
    expect(fake.calls.some((c) => c.method === 'PATCH')).toBe(false)
  })

  it('pins a chat, which moves it under Pinned', async () => {
    const { user: u } = renderApp('/')
    await openOptions(u, 'Old XSS question')
    await u.click(await screen.findByRole('menuitem', { name: 'Pin' }))
    await waitFor(() => {
      const pinned = [...document.querySelectorAll('[data-sidebar="group"]')]
        .find((g) => g.querySelector('[data-sidebar="group-label"]')?.textContent === 'Pinned')
      expect(pinned?.textContent).toContain('Old XSS question')
    })
    expect(fake.calls.find((c) => c.method === 'PATCH')?.body).toEqual({ pinned: true })
  })

  it('deleting the open chat asks first, then goes to a new chat', async () => {
    const { router, user: u } = renderApp('/chat/c1')
    await openOptions(u, 'SQL injection on login')
    await u.click(await screen.findByRole('menuitem', { name: 'Delete' }))
    const dialog = await screen.findByRole('alertdialog', { name: 'Delete this chat?' })
    expect(dialog).toHaveTextContent('are kept for the project evaluation')
    await u.click(within(dialog).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(here(router)).toBe('/'))
    expect(await screen.findByText('Chat deleted')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'SQL injection on login' })).not.toBeInTheDocument()
  })

  it('cancel keeps the chat', async () => {
    const { user: u } = renderApp('/')
    await openOptions(u, 'SQL injection on login')
    await u.click(await screen.findByRole('menuitem', { name: 'Delete' }))
    await u.click(await screen.findByRole('button', { name: 'Cancel' }))
    expect(fake.calls.some((c) => c.method === 'DELETE')).toBe(false)
    expect(screen.getByRole('link', { name: 'SQL injection on login' })).toBeInTheDocument()
  })

  it('a failed delete says so and keeps the chat', async () => {
    fake.fail = (m) => (m === 'DELETE' ? apiError(500, 'internal_error', 'Something went wrong on the server. Please try again.') : undefined)
    const { user: u } = renderApp('/')
    await openOptions(u, 'SQL injection on login')
    await u.click(await screen.findByRole('menuitem', { name: 'Delete' }))
    await u.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Delete' }))
    expect(await screen.findByText('Something went wrong on the server. Please try again.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'SQL injection on login' })).toBeInTheDocument()
  })
})

// ------------------------------------------------------------------ account menu and theme

describe('account menu', () => {
  async function openMenu(u: ReturnType<typeof renderApp>['user']) {
    await u.click(await screen.findByRole('button', { name: "Student student@example.com, account menu" }))
  }

  it('switches the theme and remembers it', async () => {
    const { user: u } = renderApp('/')
    await openMenu(u)
    await u.click(await screen.findByRole('menuitemradio', { name: 'Dark' }))
    expect(document.documentElement).toHaveClass('dark')
    expect(localStorage.getItem('nesy-theme')).toBe('dark')
    await u.click(await screen.findByRole('menuitemradio', { name: 'System' }))
    expect(document.documentElement).not.toHaveClass('dark') // the test "system" is light
    expect(screen.getByRole('menuitemradio', { name: 'System' })).toHaveAttribute('aria-checked', 'true')
  })

  it('a saved theme is used on the next visit', async () => {
    localStorage.setItem('nesy-theme', 'dark')
    renderApp('/')
    await screen.findByRole('button', { name: "Student student@example.com, account menu" })
    expect(document.documentElement).toHaveClass('dark')
  })

  it('an admin has a link to the admin page; a user does not', async () => {
    const { user: u, unmount } = renderApp('/')
    await openMenu(u)
    expect(await screen.findByRole('menuitem', { name: 'Admin page' })).toHaveAttribute('href', '/admin')
    unmount()

    fake.user = { ...fake.user, role: 'user' }
    const second = renderApp('/')
    await openMenu(second.user)
    await screen.findByRole('menuitem', { name: 'Sign out' })
    expect(screen.queryByRole('menuitem', { name: 'Admin page' })).not.toBeInTheDocument()
  })

  // Task 4.19c: edit your display name
  it('edit profile saves a new name; the greeting and the menus show it', async () => {
    const { user: u } = renderApp('/')
    await openMenu(u)
    await u.click(await screen.findByRole('menuitem', { name: 'Edit profile' }))
    const dialog = await screen.findByRole('dialog', { name: 'Edit profile' })
    expect(within(dialog).getByText('student@example.com')).toBeInTheDocument()
    const field = within(dialog).getByLabelText('Display name')
    expect(field).toHaveValue('Student')
    await u.clear(field)
    await u.type(field, '  Qayyum   Rahman ')
    await u.click(within(dialog).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    const patch = fake.calls.find((c) => c.method === 'PATCH' && c.path === '/api/auth/me')
    expect(patch?.body).toEqual({ display_name: 'Qayyum Rahman' })       // spaces collapsed
    expect(await screen.findByRole('heading', { name: /Hello, Qayyum\./ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Qayyum Rahman student@example.com, account menu' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Account menu for Qayyum Rahman' })).toBeInTheDocument()
  })

  it('an empty name is refused before sending; Cancel changes nothing', async () => {
    const { user: u } = renderApp('/')
    await u.click(await screen.findByRole('button', { name: 'Account menu for Student' }))   // the header avatar
    await u.click(await screen.findByRole('menuitem', { name: 'Edit profile' }))
    const dialog = await screen.findByRole('dialog', { name: 'Edit profile' })
    await u.clear(within(dialog).getByLabelText('Display name'))
    await u.click(within(dialog).getByRole('button', { name: 'Save' }))
    expect(within(dialog).getByText('Enter your name.')).toBeInTheDocument()
    expect(fake.calls.some((c) => c.method === 'PATCH')).toBe(false)
    await u.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(fake.user.display_name).toBe('Student')
  })

  it('the sidebar state is kept in localStorage, not a cookie', async () => {
    const { user: u } = renderApp('/')
    await u.click(await screen.findByRole('button', { name: 'Close sidebar (Ctrl+B)' }))
    expect(localStorage.getItem('nesy-sidebar')).toBe('false')
    expect(document.cookie).toBe('')
  })
})

