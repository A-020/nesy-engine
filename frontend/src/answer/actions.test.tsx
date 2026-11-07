// @vitest-environment jsdom
/**
 * Task 4.19a: the action row under an answer (feedback, double-check, copy, listen,
 * download) and voice input in the message box. Real answer views from the backend
 * fixtures; the browser's clipboard, speech and file APIs are stubbed.
 */
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { AnswerView } from '@/api'
import { joinSpeech } from '@/chat/use-voice'
import { ANSWERS, assistantMessage, chat, installFakeBackend, userMessage } from '@/test/fake-backend'
import type { FakeBackend } from '@/test/fake-backend'
import { renderApp, renderWithProviders } from '@/test/render-app'
import { checkOf, copyText, fileName, markdown } from './actions'
import { AnswerCard } from './AnswerCard'

const view = (intent: keyof typeof ANSWERS): AnswerView => structuredClone(ANSWERS[intent].view!)

afterEach(() => vi.unstubAllGlobals())

describe('answer text for copy and download', () => {
  it('a sentence is checked, engine-written or uncited', () => {
    const s = view('assess').answer!.sentences[0]!
    expect(checkOf(s)).toBe('checked')
    expect(checkOf({ ...s, source: 'engine' })).toBe('engine')
    expect(checkOf({ ...s, facts: [] })).toBe('uncited')
  })

  it('copy holds the answer and the cited sources with their links', () => {
    const v = view('assess')
    const text = copyText(v)
    expect(text.startsWith(v.answer!.sentences[0]!.text)).toBe(true)
    const cited = v.sources.filter((s) => s.cited)
    expect(cited.length).toBeGreaterThan(0)
    expect(text).toContain(`[1] ${cited[0]!.id} ${cited[0]!.title}: ${cited[0]!.url}`)
    expect(text).not.toContain(v.sources.find((s) => !s.cited)?.url ?? 'nothing uncited')
  })

  it('the Markdown file has the question, findings, sources and hashes from the engine', () => {
    const v = view('assess')
    const md = markdown(v, new Date('2026-11-07T08:00:00Z'))
    expect(md).toContain(`**Question:** ${v.query}`)
    for (const f of v.findings) expect(md).toContain(`| ${f.id} |`)
    for (const s of v.sources) expect(md).toContain(s.url)
    expect(md).toContain(`Result hash: ${v.audit!.result_hash}`)
    expect(fileName(v, new Date('2026-11-07T08:00:00Z'))).toBe('nesy-assess-2026-11-07.md')
    expect(markdown(view('verify'))).toMatch(/## Verdict\n\n.+: (proven|not proven)/)
  })

  it('speech is joined to what was typed with one space', () => {
    expect(joinSpeech('', ' no rate limiting ')).toBe('no rate limiting')
    expect(joinSpeech('My login page', 'has no MFA')).toBe('My login page has no MFA')
    expect(joinSpeech('My login page ', 'has no MFA')).toBe('My login page has no MFA')
    expect(joinSpeech('keep', '  ')).toBe('keep')
  })
})

describe('the action row', () => {
  it('double-check colours every sentence by how it was checked, in words too', () => {
    const v = view('assess')
    renderWithProviders(<AnswerCard view={v} />)
    const toggle = screen.getByRole('button', { name: /Double-check/ })
    expect(document.querySelectorAll('[data-check]')).toHaveLength(0)
    fireEvent.click(toggle)
    expect(toggle).toHaveAttribute('aria-pressed', 'true')
    expect(document.querySelectorAll('[data-check="checked"]')).toHaveLength(v.answer!.sentences.length)
    const legend = screen.getByRole('list', { name: 'How the sentences were checked' })
    expect(legend).toHaveTextContent(`checked against the knowledge base facts it cites: ${v.answer!.sentences.length}`)
    expect(screen.getAllByText(/\(Model wording, checked against/).length).toBe(v.answer!.sentences.length)
    fireEvent.click(toggle)
    expect(document.querySelectorAll('[data-check]')).toHaveLength(0)
  })

  it('an engine sentence is shown as written by the engine', () => {
    const v = view('assess')
    v.answer!.sentences[0] = { ...v.answer!.sentences[0]!, source: 'engine' }
    renderWithProviders(<AnswerCard view={v} />)
    fireEvent.click(screen.getByRole('button', { name: /Double-check/ }))
    expect(document.querySelector('[data-sentence="1"]')).toHaveAttribute('data-check', 'engine')
  })

  it('copy writes the answer to the clipboard', async () => {
    const writeText = vi.fn(async () => undefined)
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    const v = view('assess')
    renderWithProviders(<AnswerCard view={v} />)
    fireEvent.click(screen.getByRole('button', { name: 'Copy the answer' }))
    await waitFor(() => expect(writeText).toHaveBeenCalledWith(copyText(v)))
    expect(await screen.findByRole('button', { name: 'Copied' })).toBeInTheDocument()
  })

  it('over plain http from a phone (no clipboard API), copy uses the older copy command', async () => {
    Object.defineProperty(window, 'isSecureContext', { value: false, configurable: true })
    const exec = vi.fn(() => true)
    Object.defineProperty(document, 'execCommand', { value: exec, configurable: true })
    try {
      const v = view('assess')
      renderWithProviders(<AnswerCard view={v} />)
      fireEvent.click(screen.getByRole('button', { name: 'Copy the answer' }))
      expect(await screen.findByRole('button', { name: 'Copied' })).toBeInTheDocument()
      expect(exec).toHaveBeenCalledWith('copy')
      expect(document.querySelector('textarea[readonly]')).toBeNull()            // removed afterwards
    } finally {
      Object.defineProperty(window, 'isSecureContext', { value: true, configurable: true })
    }
  })

  it('download saves a Markdown file', () => {
    const created = vi.fn((blob: Blob) => (blob.size > 0 ? "blob:answer" : "blob:empty"))
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: created, revokeObjectURL: vi.fn() }))
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
    renderWithProviders(<AnswerCard view={view('assess')} />)
    fireEvent.click(screen.getByRole('button', { name: 'Download as Markdown' }))
    expect(created).toHaveBeenCalledOnce()
    expect(created.mock.calls[0]![0].type).toBe('text/markdown;charset=utf-8')
    expect(click).toHaveBeenCalledOnce()
    click.mockRestore()
  })

  it('listen is offered only where the browser can speak, and prefers an on-device voice', () => {
    const { unmount } = renderWithProviders(<AnswerCard view={view('assess')} />)
    expect(screen.queryByRole('button', { name: 'Listen' })).not.toBeInTheDocument()   // jsdom has none
    unmount()

    const speak = vi.fn()
    const local = { localService: true, lang: 'en-GB', name: 'On device' }
    vi.stubGlobal('speechSynthesis', {
      speak, cancel: vi.fn(),
      getVoices: () => [{ localService: false, lang: 'en-GB', name: 'Online' }, local],
    })
    vi.stubGlobal('SpeechSynthesisUtterance', class { voice: unknown; text: string; constructor(text: string) { this.text = text } })
    const v = view('assess')
    renderWithProviders(<AnswerCard view={v} />)
    fireEvent.click(screen.getByRole('button', { name: 'Listen' }))
    const u = speak.mock.calls[0]![0] as { text: string; voice: unknown }
    expect(u.text).toBe(v.answer!.sentences.map((s) => s.text).join(' '))
    expect(u.voice).toBe(local)
    expect(screen.getByRole('button', { name: 'Stop reading aloud' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('an answer that is not saved has no thumbs', () => {
    renderWithProviders(<AnswerCard view={view('assess')} />)
    expect(screen.queryByRole('button', { name: 'Good answer' })).not.toBeInTheDocument()
  })
})

describe('feedback on a saved answer', () => {
  let fake: FakeBackend
  beforeEach(() => {
    const c = chat('c1', 'Login check', new Date().toISOString())
    c.messages = [userMessage('My login page has no rate limiting'), assistantMessage('assess')]
    fake = installFakeBackend({ signedIn: true, chats: [c] })
  })
  const puts = () => fake.calls.filter((c) => c.method === 'PUT')

  it('thumbs up is saved, pressing it again removes it, thumbs down replaces it', async () => {
    renderApp('/chat/c1')
    const card = await screen.findByRole('article', { name: 'Assessment' })
    const up = within(card).getByRole('button', { name: 'Good answer' })
    const down = within(card).getByRole('button', { name: 'Bad answer' })
    expect(up).toHaveAttribute('aria-pressed', 'false')

    fireEvent.click(up)
    await waitFor(() => expect(up).toHaveAttribute('aria-pressed', 'true'))
    await waitFor(() => expect(up).not.toBeDisabled())
    const msgId = fake.chats[0]!.messages![1]!.id
    expect(puts()[0]).toMatchObject({ path: `/api/conversations/c1/messages/${msgId}/feedback`, body: { rating: 'up' } })
    expect(fake.chats[0]!.messages![1]!.feedback).toBe('up')

    fireEvent.click(up)
    await waitFor(() => expect(up).toHaveAttribute('aria-pressed', 'false'))
    await waitFor(() => expect(down).not.toBeDisabled())
    expect(puts()[1]?.body).toEqual({ rating: null })

    fireEvent.click(down)
    await waitFor(() => expect(fake.chats[0]!.messages![1]!.feedback).toBe('down'))
    expect(down).toHaveAttribute('aria-pressed', 'true')
  })

  it('a saved rating is shown when the chat is opened again', async () => {
    fake.chats[0]!.messages![1]!.feedback = 'down'
    renderApp('/chat/c1')
    const card = await screen.findByRole('article', { name: 'Assessment' })
    expect(within(card).getByRole('button', { name: 'Bad answer' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('a failed save puts the rating back and says so', async () => {
    fake.fail = (m) => (m === 'PUT' ? new Response(JSON.stringify({ detail: 'The database is busy.', code: 'internal_error', request_id: 'r' }), { status: 500 }) : undefined)
    renderApp('/chat/c1')
    const card = await screen.findByRole('article', { name: 'Assessment' })
    const up = within(card).getByRole('button', { name: 'Good answer' })
    fireEvent.click(up)
    expect(await screen.findByText('The database is busy.')).toBeInTheDocument()
    expect(up).toHaveAttribute('aria-pressed', 'false')
  })
})

describe('voice input', () => {
  let fake: FakeBackend
  beforeEach(() => {
    fake = installFakeBackend({ signedIn: true })
  })

  it('is not offered when the browser cannot recognise speech', async () => {
    renderApp('/')
    await screen.findByRole('textbox', { name: 'Message' })
    expect(screen.queryByRole('button', { name: 'Voice input' })).not.toBeInTheDocument()
  })

  it('is not offered on an insecure page (a phone over http), where the microphone is blocked', async () => {
    vi.stubGlobal('webkitSpeechRecognition', class {})
    Object.defineProperty(window, 'isSecureContext', { value: false, configurable: true })
    try {
      renderApp('/')
      await screen.findByRole('textbox', { name: 'Message' })
      expect(screen.queryByRole('button', { name: 'Voice input' })).not.toBeInTheDocument()
    } finally {
      Object.defineProperty(window, 'isSecureContext', { value: true, configurable: true })
    }
  })

  it('fills the message box with what was said, and never sends by itself', async () => {
    let instance: { onresult: (e: unknown) => void; onend: () => void } | undefined
    vi.stubGlobal('webkitSpeechRecognition', class {
      onresult = () => undefined
      onend = () => undefined
      onerror = () => undefined
      constructor() { instance = this as never }
      start() {}
      stop() { this.onend() }
      abort() {}
    })
    const { user } = renderApp('/')
    const box = await screen.findByRole('textbox', { name: 'Message' })
    await user.type(box, 'My login page')
    const mic = screen.getByRole('button', { name: 'Voice input' })
    fireEvent.click(mic)
    expect(screen.getByRole('button', { name: 'Stop voice input' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByText(/may send the audio to its speech service/)).toBeInTheDocument()
    instance!.onresult({ resultIndex: 0, results: [{ 0: { transcript: 'has no rate limiting' }, isFinal: true, length: 1 }] })
    await waitFor(() => expect(box).toHaveValue('My login page has no rate limiting'))
    fireEvent.click(screen.getByRole('button', { name: 'Stop voice input' }))
    expect(await screen.findByRole('button', { name: 'Voice input' })).toHaveAttribute('aria-pressed', 'false')
    expect(fake.calls.filter((c) => c.path.endsWith('/messages'))).toHaveLength(0)
  })
})

