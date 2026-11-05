// @vitest-environment jsdom
/**
 * Task 4.12: the login and register pages, the guards and sign-out, rendered
 * with the real routes, providers, query client and API client against the
 * fake backend (src/test/fake-backend.ts).
 */
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it } from 'vitest'

import { apiError as err, installFakeBackend, json } from '@/test/fake-backend'
import type { FakeBackend } from '@/test/fake-backend'
import { here, renderApp as renderAt } from '@/test/render-app'

let fake: FakeBackend
beforeEach(() => { fake = installFakeBackend() })

// ------------------------------------------------------------------ guards

describe('guards', () => {
  it('a signed-out visitor is sent to login, remembering the page', async () => {
    const { router } = renderAt('/chat/abc')
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
    expect(here(router)).toBe('/login?next=%2Fchat%2Fabc')
  })

  it('a signed-in user skips the login page', async () => {
    fake.signedIn = true
    const { router } = renderAt('/login?next=/chat/abc')
    await waitFor(() => expect(here(router)).toBe('/chat/abc'))
  })

  it('when the backend is down, the user is NOT sent to login', async () => {
    fake.down = true
    const { router } = renderAt('/chat/abc')
    expect(await screen.findByRole('heading', { name: 'Cannot reach the server' })).toBeInTheDocument()
    expect(here(router)).toBe('/chat/abc')
    fake.down = false
    fake.signedIn = true
    await userEvent.setup().click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('button', { name: "Student student@example.com, account menu" })).toBeInTheDocument()
  })
})

// ------------------------------------------------------------------ login

describe('login page', () => {
  it('checks the fields before sending anything', async () => {
    const { user: u } = renderAt('/login')
    await u.click(await screen.findByRole('button', { name: 'Sign in' }))
    expect(screen.getByText('Enter your email address.')).toBeInTheDocument()
    expect(screen.getByLabelText('Email')).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByLabelText('Email')).toHaveFocus()
    expect(fake.calls.some((c) => c.path === '/api/auth/login')).toBe(false)
  })

  it('signs in and goes to the remembered page', async () => {
    const { router, user: u } = renderAt('/chat/abc')
    await u.type(await screen.findByLabelText('Email'), '  Student@Example.com ')
    await u.type(screen.getByLabelText('Password'), 'secure123')
    await u.click(screen.getByRole('button', { name: 'Sign in' }))
    await waitFor(() => expect(here(router)).toBe('/chat/abc'))
    expect(fake.calls.find((c) => c.path === '/api/auth/login')?.body)
      .toEqual({ email: 'student@example.com', password: 'secure123' })
  })

  it('shows a wrong password as one message, not per field', async () => {
    fake.login = () => err(401, 'not_signed_in', 'Invalid email or password')
    const { user: u } = renderAt('/login')
    await u.type(await screen.findByLabelText('Email'), 'a@b.co')
    await u.type(screen.getByLabelText('Password'), 'wrong')
    await u.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid email or password')
    expect(screen.getByLabelText('Email')).not.toHaveAttribute('aria-invalid')
  })

  it('throttling disables the button and says how long to wait', async () => {
    fake.login = () => json({ detail: 'Too many failed attempts. Try again in 15 minutes.',
                              code: 'too_many_requests', request_id: 'r' }, 429, { 'Retry-After': '900' })
    const { user: u } = renderAt('/login')
    await u.type(await screen.findByLabelText('Email'), 'a@b.co')
    await u.type(screen.getByLabelText('Password'), 'wrong')
    await u.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('You can try again in 15 minutes.')
    expect(screen.getByRole('button', { name: 'Wait 15 minutes' })).toBeDisabled()
  })

  it('the password can be shown and hidden', async () => {
    const { user: u } = renderAt('/login')
    const field = await screen.findByLabelText('Password')
    expect(field).toHaveAttribute('type', 'password')
    await u.click(screen.getByRole('button', { name: 'Show password' }))
    expect(field).toHaveAttribute('type', 'text')
    expect(screen.getByRole('button', { name: 'Hide password' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('an unsafe next falls back to home', async () => {
    const { router, user: u } = renderAt('/login?next=//evil.com')
    await u.type(await screen.findByLabelText('Email'), 'a@b.co')
    await u.type(screen.getByLabelText('Password'), 'secure123')
    await u.click(screen.getByRole('button', { name: 'Sign in' }))
    await waitFor(() => expect(here(router)).toBe('/'))
  })
})

// ------------------------------------------------------------------ register

describe('register page', () => {
  async function fill(u: ReturnType<typeof userEvent.setup>, password = 'secure123', confirm = password) {
    await u.type(await screen.findByLabelText('Display name'), '  Student  ')
    await u.type(screen.getByLabelText('Email'), 'Student@Example.com')
    await u.type(screen.getByLabelText('Password'), password)
    await u.type(screen.getByLabelText('Confirm password'), confirm)
    await u.click(screen.getByRole('button', { name: 'Create account' }))
  }

  it('shows the password rule as a hint', async () => {
    renderAt('/register')
    expect(await screen.findByLabelText('Password')).toHaveAccessibleDescription(
      'At least 8 characters, with a letter and a number.')
  })

  it('a weak password is stopped before sending', async () => {
    const { user: u } = renderAt('/register')
    await fill(u, 'password')
    expect(screen.getByLabelText('Password')).toHaveAccessibleDescription(
      'Use at least one letter and one number.')
    expect(fake.calls.some((c) => c.path === '/api/auth/register')).toBe(false)
  })

  it('creates the account, signs in and goes home', async () => {
    const { router, user: u } = renderAt('/register')
    await fill(u)
    await waitFor(() => expect(here(router)).toBe('/'))
    expect(await screen.findByRole('heading', { name: /Hello, Student/ })).toBeInTheDocument()
    expect(fake.calls.find((c) => c.path === '/api/auth/register')?.body).toEqual({
      display_name: 'Student', email: 'student@example.com', password: 'secure123' })
  })

  it('an email already in use is shown under the email field', async () => {
    fake.register = () => err(409, 'conflict', 'An account with this email already exists')
    const { user: u } = renderAt('/register')
    await fill(u)
    const email = await screen.findByLabelText('Email')
    await waitFor(() => expect(email).toHaveAccessibleDescription('An account with this email already exists'))
    expect(email).toHaveFocus()
  })

  it('server field errors are shown under their fields', async () => {
    fake.register = () => err(422, 'validation_error', 'password: too weak',
                              { errors: [{ field: 'password', message: 'Too weak for the server' }] })
    const { user: u } = renderAt('/register')
    await fill(u)
    await waitFor(() => expect(screen.getByLabelText('Password'))
      .toHaveAccessibleDescription('Too weak for the server'))
  })

  it('links keep the remembered page', async () => {
    renderAt('/register?next=/chat/abc')
    expect(await screen.findByRole('link', { name: 'Sign in' }))
      .toHaveAttribute('href', '/login?next=%2Fchat%2Fabc')
  })
})

// ------------------------------------------------------------------ sign out

describe('sign out', () => {
  it('signs out, forgets cached data and goes to plain /login', async () => {
    fake.signedIn = true
    const { router, client, user: u } = renderAt('/chat/abc')
    client.setQueryData(['conversations', 'list', {}], { items: ['secret chat'] })
    await u.click(await screen.findByRole('button', { name: "Student student@example.com, account menu" }))
    await u.click(await screen.findByRole('menuitem', { name: 'Sign out' }))
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
    expect(here(router)).toBe('/login')
    expect(client.getQueryData(['conversations', 'list', {}])).toBeUndefined()
  })

  it('an expired session on any request returns to login', async () => {
    fake.signedIn = true
    const { router, client } = renderAt('/chat/abc')
    await screen.findByRole('button', { name: "Student student@example.com, account menu" })
    fake.signedIn = false
    await client.fetchQuery({ queryKey: ['conversations', 'list', {}], queryFn: async () => {
      const { api } = await import('@/api')
      return api.conversations.list()
    } }).catch(() => undefined)
    await waitFor(() => expect(here(router)).toBe('/login?next=%2Fchat%2Fabc'))
  })
})
