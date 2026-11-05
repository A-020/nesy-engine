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
    { mode: 'slm', label: 'Local model (SLM)', model: 'llama3.2:3b', available: true, detail: null, quota: null },
    { mode: 'llm', label: 'Gemini (LLM)', model: 'gemini-2.5-flash-lite', available: true, detail: null,
      quota: { used: 3, remaining: 17, limit: 20, resets_at: '2026-11-07T00:00:00-08:00' } },
  ],
  local_models: [
    { name: 'llama3.2:3b', family: 'llama', parameter_size: '3.2B', default: true },
    { name: 'qwen3:4b', family: 'qwen3', parameter_size: '4.0B', default: false },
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

  it('the first visit uses the server default', () => {
    expect(defaultChoice(clone())).toEqual({ mode: 'slm', model: 'llama3.2:3b' })
    expect(defaultChoice({ ...clone(), default: 'llm' })).toEqual({ mode: 'llm' })
    const noDefault = clone()
    noDefault.local_models = noDefault.local_models.map((m) => ({ ...m, default: false }))
    expect(defaultChoice(noDefault)).toEqual({ mode: 'slm', model: 'llama3.2:3b' }) // first listed
    expect(defaultChoice({ ...clone(), local_models: [] })).toEqual({ mode: 'llm' })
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
  it('lists Gemini with its quota and each local model with its size', async () => {
    const { user: u } = renderApp('/chat/c1')
    await u.click(await trigger(/^Model: llama3\.2:3b \(local\)/))
    const menu = await screen.findByRole('menu')
    const gemini = within(menu).getByRole('menuitemradio', { name: /Gemini \(gemini-2\.5-flash-lite\)/ })
    expect(gemini).toHaveTextContent(/17 of 20 left today, resets/)
    expect(within(menu).getByRole('menuitemradio', { name: /llama3\.2:3b/ })).toHaveTextContent('3.2B, server default')
    expect(within(menu).getByRole('menuitemradio', { name: /llama3\.2:3b/ })).toHaveAttribute('aria-checked', 'true')
    expect(within(menu).getByRole('menuitemradio', { name: /qwen3:4b/ })).toHaveTextContent('4.0B')
    expect(menu).toHaveTextContent('Every finding comes from the knowledge base and its rules.')
  })

  it('a chosen local model is remembered and sent with the message', async () => {
    const { user: u } = renderApp('/chat/c1')
    await choose(u, /^Model: llama3\.2:3b/, /qwen3:4b/)
    expect(await trigger(/^Model: qwen3:4b \(local\)/)).toBeInTheDocument()
    expect(localStorage.getItem('nesy-model')).toBe('slm:qwen3:4b')
    await u.type(screen.getByRole('textbox', { name: 'Message' }), 'Inputs are unsanitised{Enter}')
    await waitFor(() => expect(sends()).toHaveLength(1))
    expect(sends()[0]!.body).toEqual({ content: 'Inputs are unsanitised', mode: 'slm', model: 'qwen3:4b' })
  })

  it('Gemini sends mode llm and no model name', async () => {
    const { user: u } = renderApp('/chat/c1')
    await choose(u, /^Model: llama3\.2:3b/, /Gemini/)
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
    expect(await trigger(/^Model: phi4-mini:latest \(local\)\. phi4-mini:latest is not available/)).toBeInTheDocument()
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
    await u.click(await trigger(/^Model: llama3\.2:3b/))
    const gemini = await screen.findByRole('menuitemradio', { name: /Gemini/ })
    expect(gemini).toHaveAttribute('aria-disabled', 'true')
    expect(gemini).toHaveTextContent('Gemini cannot answer now (daily quota used up).')
    expect(screen.getByRole('menuitemradio', { name: /qwen3:4b/ })).toHaveAttribute('aria-disabled', 'true')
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
    await trigger(/^Model: llama3\.2:3b/)
    const before = fake.calls.filter((c) => c.path === '/api/models').length
    await u.type(screen.getByRole('textbox', { name: 'Message' }), 'hello{Enter}')
    await screen.findByRole('article', { name: 'Assessment' })
    await waitFor(() => expect(fake.calls.filter((c) => c.path === '/api/models').length).toBeGreaterThan(before))
  })
})
