// @vitest-environment jsdom
/**
 * Task 4.14: the chat view with the real routes, providers, API client and
 * SSE reader against the fake backend's stream (real answer views from the
 * backend fixtures).
 */
import { screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it } from 'vitest'

import { ANSWERS, apiError, assistantMessage, chat, gate, installFakeBackend, userMessage } from '@/test/fake-backend'
import type { FakeBackend } from '@/test/fake-backend'
import { here, renderApp } from '@/test/render-app'
import { timing } from './session'

let fake: FakeBackend
beforeEach(() => {
  fake = installFakeBackend({ signedIn: true, chats: [chat('c1', 'Earlier chat', new Date().toISOString())] })
  timing.pollMs = 50
})

const box = () => screen.getByRole('textbox', { name: 'Message' })
/** The model list has arrived, so a message can be sent (Task 4.16). Task 4.19b: up to 5 s, not the
 *  default 1 s: the first render in a file is slow when every test file runs at once, which made
 *  "the first message creates the chat" fail now and then (found by catching the actual error). */
const modelReady = () => screen.findByRole('button', { name: 'Model: echo-fixture (local)' }, { timeout: 5000 })
const sends = () => fake.calls.filter((c) => c.method === 'POST' && c.path.endsWith('/messages'))

describe('a new chat', () => {
  it('the first message creates the chat, opens it and shows the answer', async () => {
    const { router, user: u } = renderApp('/')
    await modelReady()
    await u.type(await screen.findByRole('textbox', { name: 'Message' }), 'My login page has no rate limiting{Enter}')
    await waitFor(() => expect(here(router)).toMatch(/^\/chat\/n\d+$/))
    const conversation = await screen.findByLabelText('Conversation')
    expect(await within(conversation).findByText('My login page has no rate limiting')).toBeInTheDocument()
    expect(await screen.findByRole('article', { name: 'Assessment' })).toBeInTheDocument()
    // the chosen model is sent with the message (Task 4.16): here the server default
    expect(sends()[0]?.body).toEqual({ content: 'My login page has no rate limiting', mode: 'slm',
                                       model: 'echo-fixture' })
    // the sidebar shows the new chat under its new title
    expect(await screen.findByRole('link', { name: 'My login page has no rate limiting' })).toBeInTheDocument()
    // Task 4.19b: about 1 s alone, 4 to 5 s when every test file runs at once (the first full app
    // render in this file is slow under load). Caught errors were always this time limit.
  }, 15_000)

  it('an example question goes into the message box', async () => {
    const { user: u } = renderApp('/')
    await u.click(await screen.findByRole('button', { name: /Is my app open to A03\?/ }))
    expect(box()).toHaveValue('Is my app open to A03? Inputs are not sanitised.')
    expect(box()).toHaveFocus()
    expect(sends()).toHaveLength(0)
  })

  it('a chat that cannot be created says so and keeps the text', async () => {
    fake.fail = (m, p) => (m === 'POST' && p === '/api/conversations'
      ? apiError(503, 'service_unavailable', 'The reasoning service is not available.') : undefined)
    const { user: u } = renderApp('/')
    await modelReady()
    await u.type(await screen.findByRole('textbox', { name: 'Message' }), 'hello{Enter}')
    expect(await screen.findByRole('alert')).toHaveTextContent('The reasoning service is not available.')
    expect(box()).toHaveValue('hello')
  })
})

describe('the message box', () => {
  it('Shift+Enter starts a new line; empty text cannot be sent', async () => {
    const { user: u } = renderApp('/chat/c1')
    await u.type(await screen.findByRole('textbox', { name: 'Message' }), 'line one{Shift>}{Enter}{/Shift}line two')
    expect(box()).toHaveValue('line one\nline two')
    expect(sends()).toHaveLength(0)
    await u.clear(box())
    await u.type(box(), '   ')
    expect(screen.getByRole('button', { name: 'Send message' })).toBeDisabled()
  })

  it('a message over 2000 characters cannot be sent', async () => {
    const { user: u } = renderApp('/chat/c1')
    await u.click(await screen.findByRole('textbox', { name: 'Message' }))
    await u.paste('x'.repeat(2001))
    expect(screen.getByText('2001 of 2000 characters: please shorten your message')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Send message' })).toBeDisabled()
  })
})

describe('the live answer', () => {
  it('shows the stages while the answer is made, then the answer', async () => {
    const g = gate()
    fake.hold = g.promise
    const { user: u } = renderApp('/chat/c1')
    await u.type(await screen.findByRole('textbox', { name: 'Message' }), 'Inputs are unsanitised{Enter}')
    expect(await screen.findByText('Writing the explanation...')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Stop waiting for the answer' })).toBeInTheDocument()
    expect(screen.getByText('Inputs are unsanitised')).toBeInTheDocument()
    g.release()
    expect(await screen.findByRole('article', { name: 'Assessment' })).toBeInTheDocument()
    expect(screen.queryByText('Writing the explanation...')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Send message' })).toBeInTheDocument()
  })

  it('a new answer is typed out once; it can be shown at once', async () => {
    const { user: u } = renderApp('/chat/c1')
    await u.type(await screen.findByRole('textbox', { name: 'Message' }), 'Inputs are unsanitised{Enter}')
    const skip = await screen.findByRole('button', { name: 'Show the whole answer' })
    await u.click(skip)
    const card = screen.getByRole('article', { name: 'Assessment' })
    expect(within(card).getByText('A03 Injection was detected by rule A03-R4.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Show the whole answer' })).not.toBeInTheDocument()
  })

  it('Stop only stops listening: the saved answer appears afterwards', async () => {
    const g = gate()
    fake.hold = g.promise
    const { user: u } = renderApp('/chat/c1')
    await u.type(await screen.findByRole('textbox', { name: 'Message' }), 'Inputs are unsanitised{Enter}')
    await u.click(await screen.findByRole('button', { name: 'Stop waiting for the answer' }))
    expect(await screen.findByText(/The server is still answering/)).toBeInTheDocument()
    g.release() // the server finishes and saves the answer
    expect(await screen.findByRole('article', { name: 'Assessment' }, { timeout: 3000 })).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByText(/The server is still answering/)).not.toBeInTheDocument())
  })

  it('a failed answer shows the saved error answer and a message', async () => {
    fake.answer = (_c, content) => [
      ['message', { message: userMessage(content), title: 'Earlier chat' }],
      ['stage', { stage: 'parse', label: 'Understanding your question' }],
      ['error', { detail: 'Something went wrong while answering. Please try again.', code: 'answer_failed',
                  message: { ...userMessage('x'), id: 'e1', role: 'assistant',
                             content: 'Something went wrong while answering. Please try again.', status: 'error' } }],
    ]
    const { user: u } = renderApp('/chat/c1')
    await u.type(await screen.findByRole('textbox', { name: 'Message' }), 'hello{Enter}')
    // the saved error answer is shown once, as a note in the chat, with no second alert
    expect(await screen.findByRole('note')).toHaveTextContent('Something went wrong while answering. Please try again.')
    expect(screen.getAllByText('Something went wrong while answering. Please try again.')).toHaveLength(1)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Send message' })).toBeInTheDocument()
  })

  it('a refusal before the stream keeps the text in the box', async () => {
    fake.answer = () => apiError(503, 'service_unavailable', 'The reasoning service is not available. Neo4j down')
    const { user: u } = renderApp('/chat/c1')
    await u.type(await screen.findByRole('textbox', { name: 'Message' }), 'hello{Enter}')
    expect(await screen.findByRole('alert')).toHaveTextContent('Neo4j down')
    await waitFor(() => expect(box()).toHaveValue('hello'))
    expect(screen.queryByText('hello', { selector: 'p' })).not.toBeInTheDocument() // no user bubble left
  })
})

describe('a reopened chat', () => {
  it('shows saved answers at once (no typing effect) and the follow-up context', async () => {
    fake.chats[0]!.messages = [userMessage('Inputs are unsanitised'), assistantMessage('assess')]
    fake.chats[0]!.context_indicators = ['no rate limiting', 'unsanitised input']
    const { user: u } = renderApp('/chat/c1')
    expect(await screen.findByRole('article', { name: 'Assessment' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Show the whole answer' })).not.toBeInTheDocument()
    expect(screen.getByText('Follow-up questions also use:')).toBeInTheDocument()
    await u.click(screen.getByRole('button', { name: 'Clear' }))
    await waitFor(() => expect(screen.queryByText('Follow-up questions also use:')).not.toBeInTheDocument())
    expect(fake.calls.some((c) => c.method === 'DELETE' && c.path.endsWith('/context'))).toBe(true)
  })

  it('an out-of-scope answer shows the system message', async () => {
    fake.chats[0]!.messages = [userMessage('nasi lemak'), assistantMessage('out_of_scope')]
    const { user: u } = renderApp('/chat/c1')
    expect(await screen.findByText(ANSWERS.out_of_scope.view!.message!)).toBeInTheDocument()
    // Task 4.19c: choosing an example puts it into the message box (nothing is sent)
    const sent = sends().length
    await u.click(screen.getByRole('button', { name: /^Verify Ask whether .*Is my app open to A03\?/ }))
    expect(box()).toHaveValue('Is my app open to A03? Inputs are not sanitised.')
    expect(box()).toHaveFocus()
    expect(sends()).toHaveLength(sent)
  })
})
