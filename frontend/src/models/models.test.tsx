// @vitest-environment jsdom
/**
 * Task 4.16: the model menu. Gemini and every local model in one menu; the
 * choice is remembered and sent with each message; the system never switches
 * models by itself.
 */
import { screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it } from 'vitest'

import type { Models } from '@/api'
import { chat, installFakeBackend } from '@/test/fake-backend'
import type { FakeBackend } from '@/test/fake-backend'
import { renderApp } from '@/test/render-app'
import { decode, defaultChoice, encode, quotaText, resolveChoice, sendFields } from './choice'

const MODELS: Models = {
  default: 'slm', backend: 'neo4j', default_local: 'llama3.2:3b',
  models: [
    { mode: 'slm', label: 'Local model (SLM)', model: 'llama3.2:3b', available: true, detail: null, quota: null,
      evaluated: false },
    { mode: 'llm', label: 'Gemini (LLM)', model: 'gemini-3.5-flash-lite', available: true, detail: null,
      quota: { used: 3, remaining: 17, limit: 20, resets_at: '2026-11-07T00:00:00-08:00' }, evaluated: true },
  ],
  local_models: [
    { name: 'llama3.2:3b', family: 'llama', parameter_size: '3.2B', default: true, evaluated: false },
    { name: 'qwen3:4b', family: 'qwen3', parameter_size: '4.0B', default: false, evaluated: true },
  ],
}
const clone = (): Models => structuredClone(MODELS)

// ------------------------------------------------------------------ the rules

describe('choice rules', () => {
  it('encodes and decodes a choice', () => {
    expect(decode(encode({ mode: 'slm', model: 'qwen3:4b' }))).toEqual({ mode: 'slm', model: 'qwen3:4b' })
    expect(decode('llm')).toEqual({ mode: 'llm' })
    expect([decode(null), decode('slm:'), decode('gpt')]).toEqual([null, null, null])
  })

  it('the first visit uses the server default mode, with an evaluated model (Task 4.19d)', () => {
    // The server default llama3.2:3b was not evaluated, so the evaluated qwen3:4b is used.
    expect(defaultChoice(clone())).toEqual({ mode: 'slm', model: 'qwen3:4b' })
    expect(defaultChoice({ ...clone(), default: 'llm' })).toEqual({ mode: 'llm' })
    const evaluatedDefault = clone()
    evaluatedDefault.local_models[1]!.default = true
    evaluatedDefault.local_models[0]!.default = false
    expect(defaultChoice(evaluatedDefault)).toEqual({ mode: 'slm', model: 'qwen3:4b' })
    // no evaluated local model: Gemini (evaluated) rather than an unevaluated local model
    expect(defaultChoice({ ...clone(), local_models: [clone().local_models[0]!] })).toEqual({ mode: 'llm' })
    // nothing evaluated at all (a development setup): the server default, as before
    const none = clone()
    none.models[1]!.evaluated = false
    none.local_models = none.local_models.map((m) => ({ ...m, evaluated: false }))
    expect(defaultChoice(none)).toEqual({ mode: 'slm', model: 'llama3.2:3b' })
    expect(defaultChoice({ ...none, local_models: [] })).toEqual({ mode: 'llm' })
  })

  it('a first visit does not pick a Gemini this user may not use (Task 4.20)', () => {
    const noAccess = clone()
    Object.assign(noAccess.models[1]!, { available: false, detail: 'Ask an administrator for Gemini access' })
    expect(defaultChoice({ ...noAccess, default: 'llm' })).toEqual({ mode: 'slm', model: 'qwen3:4b' })
    // a saved Gemini choice is kept, with the reason
    const r = resolveChoice({ mode: 'llm' }, noAccess)
    expect(r.choice).toEqual({ mode: 'llm' })
    expect(r.problem).toBe('Gemini cannot answer now (Ask an administrator for Gemini access).')
  })

  it('a saved model that disappeared is NOT replaced by another', () => {
    const r = resolveChoice({ mode: 'slm', model: 'phi4-mini:latest' }, clone())
    expect(r.choice).toEqual({ mode: 'slm', model: 'phi4-mini:latest' })
    expect(r.ready).toBe(false)
    expect(r.problem).toBe('phi4-mini:latest is not available in Ollama any more. Choose another model.')
  })

  it('says why a model cannot answer now', () => {
    const quota = clone()
    Object.assign(quota.models[1]!, { available: false, detail: 'daily quota used up' })
    expect(resolveChoice({ mode: 'llm' }, quota).problem).toBe('Gemini cannot answer now (daily quota used up).')
    const down = clone()
    Object.assign(down.models[0]!, { available: false, detail: 'Ollama is not reachable' })
    expect(resolveChoice({ mode: 'slm', model: 'qwen3:4b' }, down).problem)
      .toBe('The local models cannot answer now (Ollama is not reachable).')
    expect(resolveChoice({ mode: 'llm' }, clone())).toEqual({ choice: { mode: 'llm' }, ready: true, problem: undefined })
  })

  it('what a message sends', () => {
    expect(sendFields({ mode: 'llm' })).toEqual({ mode: 'llm' })
    expect(sendFields({ mode: 'slm', model: 'qwen3:4b' })).toEqual({ mode: 'slm', model: 'qwen3:4b' })
  })

  it('the quota in words, with the reset in local time', () => {
    expect(quotaText(clone())).toMatch(/^17 of 20 left today, resets \d/)
    expect(quotaText({ ...clone(), models: [clone().models[0]!] })).toBeUndefined()
  })
})

// ------------------------------------------------------------------ the menu

let fake: FakeBackend
beforeEach(() => {
  fake = installFakeBackend({ signedIn: true, chats: [chat('c1', 'Earlier chat', new Date().toISOString())] })
  fake.models = clone()
})

const trigger = (name: RegExp) => screen.findByRole('button', { name })
const sends = () => fake.calls.filter((c) => c.method === 'POST' && c.path.endsWith('/messages'))

async function choose(u: ReturnType<typeof renderApp>['user'], current: RegExp, item: RegExp) {
  await u.click(await trigger(current))
  await u.click(await screen.findByRole('menuitemradio', { name: item }))
}

describe('the model menu', () => {
  it('lists only the evaluated models: Gemini with its quota and qwen3:4b with its size', async () => {
    const { user: u } = renderApp('/chat/c1')
    await u.click(await trigger(/^Model: qwen3:4b \(local\)$/))              // first visit: evaluated
    const menu = await screen.findByRole('menu')
    const gemini = within(menu).getByRole('menuitemradio', { name: /Gemini \(gemini-3\.5-flash-lite\)/ })
    expect(gemini).toHaveTextContent(/17 of 20 left today, resets/)
    expect(within(menu).getByRole('menuitemradio', { name: /qwen3:4b/ })).toHaveTextContent('4.0B')
    expect(within(menu).getByRole('menuitemradio', { name: /qwen3:4b/ })).toHaveAttribute('aria-checked', 'true')
    expect(within(menu).queryByRole('menuitemradio', { name: /llama3\.2:3b/ })).not.toBeInTheDocument()
    expect(menu).toHaveTextContent('The Phase 3 results were measured with qwen3:4b and Gemini only.')
    expect(menu).toHaveTextContent('Every finding comes from the knowledge base and its rules.')
  })

  it('the setting shows the other models, labelled "not evaluated", and is remembered', async () => {
    const { user: u, unmount } = renderApp('/chat/c1')
    await u.click(await trigger(/^Model: qwen3:4b/))
    const toggle = await screen.findByRole('menuitemcheckbox', { name: 'Show models not evaluated (1)' })
    expect(toggle).toHaveAttribute('aria-checked', 'false')
    await u.click(toggle)
    const llama = await screen.findByRole('menuitemradio', { name: /llama3\.2:3b/ })
    expect(llama).toHaveTextContent('not evaluated, 3.2B, server default')
    expect(screen.getByRole('menuitemcheckbox', { name: /Show models not evaluated/ })).toHaveAttribute('aria-checked', 'true')
    expect(localStorage.getItem('nesy-show-unevaluated')).toBe('true')
    unmount()
    const again = renderApp('/chat/c1')
    await again.user.click(await trigger(/^Model: qwen3:4b/))
    expect(await screen.findByRole('menuitemradio', { name: /llama3\.2:3b/ })).toBeInTheDocument()
  })

  it('a model that was not evaluated can still be chosen; the button says so', async () => {
    localStorage.setItem('nesy-show-unevaluated', 'true')
    const { user: u } = renderApp('/chat/c1')
    await choose(u, /^Model: qwen3:4b/, /llama3\.2:3b/)
    expect(await trigger(/^Model: llama3\.2:3b \(local, not evaluated\)$/)).toBeInTheDocument()
    expect(localStorage.getItem('nesy-model')).toBe('slm:llama3.2:3b')
    await u.type(screen.getByRole('textbox', { name: 'Message' }), 'Inputs are unsanitised{Enter}')
    await waitFor(() => expect(sends()).toHaveLength(1))
    expect(sends()[0]!.body).toEqual({ content: 'Inputs are unsanitised', mode: 'slm', model: 'llama3.2:3b' })
  })

  it('an earlier choice of a model not evaluated is kept (never switched), and labelled', async () => {
    localStorage.setItem('nesy-model', 'slm:llama3.2:3b')
    const { user: u } = renderApp('/chat/c1')
    expect(await trigger(/^Model: llama3\.2:3b \(local, not evaluated\)$/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Send message' })).toBeDisabled()   // empty box only
    await u.type(screen.getByRole('textbox', { name: 'Message' }), 'hello{Enter}')
    await waitFor(() => expect(sends()).toHaveLength(1))
    expect(sends()[0]!.body).toEqual({ content: 'hello', mode: 'slm', model: 'llama3.2:3b' })
  })

  it('a chosen local model is remembered and sent with the message', async () => {
    const { user: u } = renderApp('/chat/c1')
    await choose(u, /^Model: qwen3:4b/, /Gemini/)
    await choose(u, /^Model: Gemini/, /qwen3:4b/)
    expect(await trigger(/^Model: qwen3:4b \(local\)/)).toBeInTheDocument()
    expect(localStorage.getItem('nesy-model')).toBe('slm:qwen3:4b')
    await u.type(screen.getByRole('textbox', { name: 'Message' }), 'Inputs are unsanitised{Enter}')
    await waitFor(() => expect(sends()).toHaveLength(1))
    expect(sends()[0]!.body).toEqual({ content: 'Inputs are unsanitised', mode: 'slm', model: 'qwen3:4b' })
  })

  it('Gemini sends mode llm and no model name', async () => {
    const { user: u } = renderApp('/chat/c1')
    await choose(u, /^Model: qwen3:4b/, /Gemini/)
    expect(await trigger(/^Model: Gemini \(cloud\)/)).toBeInTheDocument()
    await u.type(screen.getByRole('textbox', { name: 'Message' }), 'hello{Enter}')
    await waitFor(() => expect(sends()).toHaveLength(1))
    expect(sends()[0]!.body).toEqual({ content: 'hello', mode: 'llm' })
  })

  it('the saved choice is used on the next visit', async () => {
    localStorage.setItem('nesy-model', 'slm:qwen3:4b')
    renderApp('/')
    expect(await trigger(/^Model: qwen3:4b \(local\)/)).toBeInTheDocument()
  })

  it('a removed model is not swapped for another: sending waits for a choice', async () => {
    localStorage.setItem('nesy-model', 'slm:phi4-mini:latest')
    const { user: u } = renderApp('/chat/c1')
    expect(await trigger(/^Model: phi4-mini:latest \(local, not evaluated\)\. phi4-mini:latest is not available/)).toBeInTheDocument()
    expect(screen.getByRole('status', { name: '' })).toHaveTextContent('Use the model menu at the top right.')
    const box = screen.getByRole('textbox', { name: 'Message' })
    await u.type(box, 'hello')
    expect(box).toHaveValue('hello')                                  // typing still works
    expect(screen.getByRole('button', { name: 'Send message' })).toBeDisabled()
    await choose(u, /^Model: phi4-mini/, /qwen3:4b/)
    expect(screen.getByRole('button', { name: 'Send message' })).toBeEnabled()
    expect(sends()).toHaveLength(0)
  })

  it('models that cannot answer show why and cannot be chosen', async () => {
    Object.assign(fake.models.models[1]!, { available: false, detail: 'daily quota used up' })
    Object.assign(fake.models.models[0]!, { available: false, detail: 'Ollama is not reachable' })
    const { user: u } = renderApp('/chat/c1')
    await u.click(await trigger(/^Model: qwen3:4b/))
    const gemini = await screen.findByRole('menuitemradio', { name: /Gemini/ })
    expect(gemini).toHaveAttribute('aria-disabled', 'true')
    expect(gemini).toHaveTextContent('Gemini cannot answer now (daily quota used up).')
    expect(screen.getByRole('menuitemradio', { name: /qwen3:4b/ })).toHaveAttribute('aria-disabled', 'true')
  })

  it('a Gemini that is not evaluated is hidden too, and labelled when shown', async () => {
    Object.assign(fake.models.models[1]!, { model: 'gemini-3-pro', evaluated: false })
    const { user: u } = renderApp('/chat/c1')
    await u.click(await trigger(/^Model: qwen3:4b/))
    expect(screen.queryByRole('menuitemradio', { name: /Gemini/ })).not.toBeInTheDocument()
    await u.click(await screen.findByRole('menuitemcheckbox', { name: 'Show models not evaluated (2)' }))
    expect(await screen.findByRole('menuitemradio', { name: /Gemini \(gemini-3-pro\)/ }))
      .toHaveTextContent(/not evaluated, 17 of 20 left today/)
  })

  it('says when no local model is pulled', async () => {
    fake.models.local_models = []
    Object.assign(fake.models.models[0]!, { available: false, detail: 'No local model is pulled in Ollama' })
    const { user: u } = renderApp('/chat/c1')
    await u.click(await trigger(/^Model: Gemini/))                    // the only model left
    expect(await screen.findByText('No local model is pulled in Ollama')).toBeInTheDocument()
  })

  it('the quota is fetched again after an answer', async () => {
    const { user: u } = renderApp('/chat/c1')
    await trigger(/^Model: qwen3:4b/)
    const before = fake.calls.filter((c) => c.path === '/api/models').length
    await u.type(screen.getByRole('textbox', { name: 'Message' }), 'hello{Enter}')
    await screen.findByRole('article', { name: 'Assessment' })
    await waitFor(() => expect(fake.calls.filter((c) => c.path === '/api/models').length).toBeGreaterThan(before))
  })
})
