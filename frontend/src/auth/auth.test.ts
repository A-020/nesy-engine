/** Task 4.12: input rules (same as api/schemas.py), safe redirects and error mapping. */
import { describe, expect, it } from 'vitest'

import { ApiError } from '@/api'
import validation from '@/api/fixtures/error_validation.json'
import { formFailure } from './form-errors'
import { loginPath, safeNext } from './next'
import { waitText } from './use-wait'
import { emailError, normaliseEmail, normaliseName, validateLogin, validateRegister } from './validation'

const good = { display_name: 'Qayyum', email: 'q@example.com', password: 'secure123', confirm: 'secure123' }

describe('register rules match the backend', () => {
  it('accepts a valid form', () => expect(validateRegister(good)).toEqual({}))

  it.each([
    ['short password', { password: 'abc1', confirm: 'abc1' }, 'password', 'Use at least 8 characters.'],
    ['no number', { password: 'abcdefgh', confirm: 'abcdefgh' }, 'password', 'Use at least one letter and one number.'],
    ['no letter', { password: '12345678', confirm: '12345678' }, 'password', 'Use at least one letter and one number.'],
    ['too long', { password: `a1${'x'.repeat(127)}`, confirm: '' }, 'password', 'Use at most 128 characters.'],
    ['mismatch', { confirm: 'secure124' }, 'confirm', 'The passwords do not match.'],
    ['blank name', { display_name: '   ' }, 'display_name', 'Enter a display name.'],
    ['long name', { display_name: 'x'.repeat(81) }, 'display_name', 'Use at most 80 characters.'],
    ['bad email', { email: 'no-at-sign' }, 'email', 'Enter a valid email address.'],
  ] as const)('%s', (_n, change, field, message) => {
    expect(validateRegister({ ...good, ...change })[field]).toBe(message)
  })

  it('normalises like the server', () => {
    expect(normaliseEmail('  Q@Example.COM ')).toBe('q@example.com')
    expect(normaliseName('  Muhammad   Qayyum ')).toBe('Muhammad Qayyum')
    expect(emailError('a@b.c')).toBeUndefined()
    expect(emailError(`${'a'.repeat(250)}@b.co`)).toBe('Enter a valid email address.')
  })

  it('login only asks that both fields are filled', () => {
    expect(validateLogin({ email: '', password: '' })).toEqual({
      email: 'Enter your email address.', password: 'Enter your password.' })
    expect(validateLogin({ email: 'x', password: 'y' })).toEqual({})
  })
})

describe('the post-login redirect only stays inside the app', () => {
  it.each([
    ['/chat/abc', '/chat/abc'],
    ['/chat/abc?x=1#s3', '/chat/abc?x=1#s3'],
    ['//evil.com', '/'],
    ['/\\evil.com', '/'],
    ['https://evil.com', '/'],
    ['javascript:alert(1)', '/'],
    ['chat', '/'],
    ['/login', '/'],
    ['/register?next=/x', '/'],
    [null, '/'],
    ['', '/'],
  ])('%s -> %s', (raw, expected) => expect(safeNext(raw)).toBe(expected))

  it('builds the login link for the page the user tried to open', () => {
    expect(loginPath({ pathname: '/chat/1', search: '?a=1' })).toBe('/login?next=%2Fchat%2F1%3Fa%3D1')
    expect(loginPath({ pathname: '/' })).toBe('/login')
  })
})

describe('server errors land in the right place', () => {
  const fields = ['display_name', 'email', 'password'] as const
  const err = (status: number, body: object, retry: number | null = null) =>
    new ApiError(status, { detail: 'x', code: 'error', request_id: null, ...body }, retry)

  it('422 field errors go under their fields', () => {
    const f = formFailure(err(422, validation), fields)
    expect(f.message).toBeUndefined()
    expect(Object.keys(f.fields).length).toBeGreaterThan(0)
  })

  it('409 goes under the email field', () => {
    const f = formFailure(err(409, { code: 'conflict', detail: 'An account with this email already exists' }), fields, 'email')
    expect(f.fields.email).toBe('An account with this email already exists')
  })

  it('429 keeps Retry-After', () => {
    const f = formFailure(err(429, { code: 'too_many_requests', detail: 'Too many' }, 600), fields)
    expect([f.message, f.retryAfter]).toEqual(['Too many', 600])
  })

  it('anything else is a form message', () => {
    expect(formFailure(new Error('boom'), fields).message).toBe('Something went wrong. Please try again.')
  })

  it('waits are written in words', () => {
    expect([waitText(1), waitText(45), waitText(60), waitText(900)])
      .toEqual(['1 second', '45 seconds', '1 minute', '15 minutes'])
  })
})
