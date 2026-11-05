/**
 * Task 4.11: the request helper, the SSE reader and the endpoint functions,
 * with fetch() replaced by a stub. No server is needed.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'

import { api } from './client'
import { ApiError } from './errors'
import user from './fixtures/user.json'
import notSignedIn from './fixtures/error_not_signed_in.json'
import validation from './fixtures/error_validation.json'
import stream from './fixtures/stream_assess.sse?raw'
import { buildUrl } from './http'
import { shouldRetry } from './queries'
import { readEvents, splitEvents } from './sse'

function json(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status, headers: { 'Content-Type': 'application/json', ...headers },
  })
}

/** A streamed body that arrives in small, uneven chunks, as over a real network. */
function chunked(text: string, size = 7): ReadableStream<Uint8Array> {
  const bytes = new TextEncoder().encode(text)
  let i = 0
  return new ReadableStream({
    pull(controller) {
      if (i >= bytes.length) return controller.close()
      const n = size + (i % 5)
      controller.enqueue(bytes.slice(i, i + n))
      i += n
    },
  })
}

function sse(text: string): Response {
  return new Response(chunked(text), { headers: { 'Content-Type': 'text/event-stream' } })
}

function stubFetch(...responses: (Response | Error)[]) {
  const fn = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => {
    const next = responses.shift()
    if (next instanceof Error) throw next
    if (!next) throw new Error('no response left')
    return next
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

async function caught(p: Promise<unknown>): Promise<ApiError> {
  try {
    await p
  } catch (e) {
    if (e instanceof ApiError) return e
    throw e
  }
  throw new Error('expected an ApiError')
}

afterEach(() => vi.unstubAllGlobals())

// ------------------------------------------------------------------ requests

describe('requests', () => {
  it('sends same-origin JSON and parses the reply', async () => {
    const fetch = stubFetch(json(user, 201))
    const me = await api.auth.register({ email: 'a@b.co', password: 'secure123', display_name: 'A' })
    expect(me.email).toBe('student@example.com')
    const [url, init] = fetch.mock.calls[0] as [string, RequestInit]
    expect(url).toBe('/api/auth/register')
    expect(init.credentials).toBe('same-origin')
    expect((init.headers as Record<string, string>)['Content-Type']).toBe('application/json')
  })

  it('builds query strings and skips empty values', () => {
    expect(buildUrl('/conversations', { q: 'rate limit', limit: 30, offset: undefined, x: '' }))
      .toBe('/api/conversations?q=rate+limit&limit=30')
    expect(api.admin.exportRunsUrl({ format: 'csv', mode: 'slm' }))
      .toBe('/api/admin/runs/export?format=csv&mode=slm')
  })

  it('a 204 has no body', async () => {
    stubFetch(new Response(null, { status: 204 }))
    await expect(api.auth.logout()).resolves.toBeUndefined()
  })
})

// ------------------------------------------------------------------ errors

describe('errors', () => {
  it('reads the backend error body', async () => {
    stubFetch(json(notSignedIn, 401))
    const e = await caught(api.auth.me())
    expect([e.status, e.code, e.isAuthError]).toEqual([401, 'not_signed_in', true])
    expect(e.message).toBe('Please sign in')
    expect(e.requestId).toBeTruthy()
  })

  it('exposes field errors for forms', async () => {
    stubFetch(json(validation, 422))
    const e = await caught(api.auth.register({ email: 'x', password: 'y', display_name: '' }))
    expect(e.code).toBe('validation_error')
    expect(e.fieldError(validation.errors[0]!.field)).toBe(validation.errors[0]!.message)
  })

  it('keeps Retry-After for login throttling', async () => {
    stubFetch(json({ detail: 'Too many attempts', code: 'too_many_requests', request_id: 'r' },
                   429, { 'Retry-After': '30' }))
    expect((await caught(api.auth.login({ email: 'a', password: 'b' }))).retryAfter).toBe(30)
  })

  it('a network failure', async () => {
    stubFetch(new TypeError('Failed to fetch'))
    const e = await caught(api.health.get())
    expect([e.status, e.code]).toEqual([0, 'network_error'])
  })

  it('the dev proxy answering 502 when FastAPI is down', async () => {
    stubFetch(new Response('Bad gateway', { status: 502 }))
    expect((await caught(api.health.get())).code).toBe('network_error')
  })

  it('a reply that breaks the contract', async () => {
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {})
    stubFetch(json({ ...user, role: 'superuser' }))
    expect((await caught(api.auth.me())).code).toBe('bad_response')
    expect(spy).toHaveBeenCalled()
    spy.mockRestore()
  })

  it('an aborted request', async () => {
    stubFetch(new DOMException('aborted', 'AbortError'))
    expect((await caught(api.health.get())).code).toBe('aborted')
  })

  it('retries only what a retry can fix', () => {
    const err = (status: number, code = 'x') => new ApiError(status, { detail: 'd', code })
    expect(shouldRetry(0, err(0, 'network_error'))).toBe(true)
    expect(shouldRetry(0, err(503))).toBe(true)
    expect(shouldRetry(2, err(503))).toBe(false)
    expect(shouldRetry(0, err(401))).toBe(false)
    expect(shouldRetry(0, err(422))).toBe(false)
    expect(shouldRetry(0, err(200, 'bad_response'))).toBe(false)
  })
})

// ------------------------------------------------------------------ SSE

describe('SSE parsing', () => {
  it('handles CRLF, comments, multi-line data and an unfinished tail', () => {
    const { events, rest } = splitEvents(
      ': ping\r\n\r\nevent: stage\r\ndata: {"a":1}\r\n\r\ndata: line1\ndata: line2\n\nevent: do',
    )
    expect(events).toEqual([
      { event: 'stage', data: '{"a":1}' },
      { event: 'message', data: 'line1\nline2' },
    ])
    expect(rest).toBe('event: do')
  })

  it('reads events split across network chunks', async () => {
    const got = []
    for await (const e of readEvents(chunked(stream, 3))) got.push(e.event)
    expect(got).toEqual(['message', 'stage', 'stage', 'stage', 'done'])
  })
})

describe('sending a message', () => {
  it('reports the message and every stage, then returns done', async () => {
    const fetch = stubFetch(sse(`: ping\n\n${stream}`))
    const stages: string[] = []
    let title = ''
    const result = await api.messages.send('chat1', { content: 'hi', mode: 'slm' }, {
      onMessage: (e) => { title = e.title },
      onStage: (e) => stages.push(e.stage),
    })
    expect(stages).toEqual(['parse', 'reason', 'explain'])
    expect(title).toContain('My login page')
    expect(result.type).toBe('done')
    if (result.type === 'done') {
      expect(result.done.message?.view?.findings.map((f) => f.id)).toEqual(['A03', 'A07'])
    }
    const [url, init] = fetch.mock.calls[0] as [string, RequestInit]
    expect(url).toBe('/api/conversations/chat1/messages')
    expect((init.headers as Record<string, string>).Accept).toBe('text/event-stream')
  })

  it('returns an error event instead of throwing', async () => {
    stubFetch(sse('event: error\ndata: {"detail": "Something went wrong", "code": "answer_failed"}\n\n'))
    const result = await api.messages.send('c', { content: 'x' })
    expect(result).toEqual({ type: 'error',
                             error: { detail: 'Something went wrong', code: 'answer_failed' } })
  })

  it('throws for errors before the stream starts', async () => {
    stubFetch(json({ detail: 'Chat not found', code: 'not_found', request_id: 'r' }, 404))
    expect((await caught(api.messages.send('nope', { content: 'x' }))).code).toBe('not_found')
  })

  it('a stream that ends without done', async () => {
    stubFetch(sse('event: stage\ndata: {"stage": "parse", "label": "Understanding your question"}\n\n'))
    expect((await caught(api.messages.send('c', { content: 'x' }))).code).toBe('network_error')
  })

  it('ignores unknown events', async () => {
    const done = stream.slice(stream.lastIndexOf('event: done'))
    stubFetch(sse(`event: future\ndata: {}\n\n${done}`))
    expect((await api.messages.send('c', { content: 'x' })).type).toBe('done')
  })

  it('encodes the chat ID in the path', async () => {
    const fetch = stubFetch(json({ detail: 'x', code: 'not_found', request_id: null }, 404))
    await caught(api.messages.send('a/b?c', { content: 'x' }))
    expect(fetch.mock.calls[0]![0]).toBe('/api/conversations/a%2Fb%3Fc/messages')
  })
})
