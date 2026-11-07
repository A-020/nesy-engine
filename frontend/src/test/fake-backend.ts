/**
 * A small in-memory stand-in for the FastAPI backend, installed as fetch().
 * It follows the real rules where the pages depend on them:
 *   - routes outside /api/auth answer 401 when signed out
 *   - errors are {detail, code, request_id}
 *   - the chat list is ordered pinned first, then most recently active, and
 *     paged with limit and offset; q searches titles (api/routers/conversations.py)
 *   - another user's or a missing chat answers 404
 *   - sending a message answers with an SSE stream: message, stages, done
 *     (api/routers/messages.py). The answer is a REAL view from the backend
 *     fixtures. `hold` pauses the stream before "done"; aborting the fetch
 *     ends it, as Stop does in the browser. Both messages are saved, as the
 *     server's worker thread saves them even when the browser stops listening.
 */
import { vi } from 'vitest'

import statsFixture from '@/api/fixtures/admin_stats.json'
import usersFixture from '@/api/fixtures/admin_users.json'
import detailFixture from '@/api/fixtures/conversation_detail.json'
import healthFixture from '@/api/fixtures/health.json'
import modelsFixture from '@/api/fixtures/models.json'
import user from '@/api/fixtures/user.json'
import type { AdminUser, Health, Message, Models, Stats } from '@/api'

export interface FakeChat {
  id: string
  title: string
  pinned: boolean
  created_at: string
  updated_at: string
  messages?: Message[]
  context_indicators?: string[]
}

type Body = Record<string, unknown>
type Event = [string, unknown]

export interface FakeBackend {
  user: typeof user
  signedIn: boolean
  down: boolean
  chats: FakeChat[]
  calls: { method: string; path: string; query: Record<string, string>; body?: Body }[]
  login: (body: Body) => Response | undefined
  register: (body: Body) => Response | undefined
  fail: (method: string, path: string) => Response | undefined
  /** Replace the answer of POST .../messages: return the SSE events, or a Response. */
  answer?: (chat: FakeChat, content: string) => Event[] | Response
  /** While set, the stream waits before its last event. */
  hold?: Promise<void>
  /** GET /api/models (Task 4.16). Defaults to the real backend fixture. */
  models: Models
  /** Task 4.18: GET /api/health, GET /api/admin/stats, the accounts. Real fixtures by default. */
  health: Health
  stats: Stats
  accounts: AdminUser[]
}

export const json = (body: unknown, status = 200, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', ...headers } })

export const apiError = (status: number, code: string, detail: string, extra: object = {}) =>
  json({ detail, code, request_id: 'rid-1', ...extra }, status)

export function chat(id: string, title: string, updated: string, pinned = false): FakeChat {
  return { id, title, pinned, created_at: updated, updated_at: updated }
}

/** Real assistant messages from the backend fixtures, by intent. */
export const ANSWERS = Object.fromEntries(
  (detailFixture.messages as unknown as Message[])
    .filter((m) => m.role === 'assistant' && m.view?.intent)
    .map((m) => [m.view!.intent!, m]),
) as Record<'assess' | 'verify' | 'describe' | 'out_of_scope', Message>

function detail(c: FakeChat) {
  return { ...c, context_indicators: c.context_indicators ?? [], messages: c.messages ?? [] }
}

let counter = 0
const now = () => new Date().toISOString()

export function userMessage(content: string): Message {
  counter += 1
  return { id: `u${counter}`, role: 'user', content, mode: null, status: null, run_id: null,
           created_at: now(), view: null, feedback: null }
}

export function assistantMessage(intent: keyof typeof ANSWERS = 'assess'): Message {
  counter += 1
  const m = ANSWERS[intent]
  return { ...m, id: `a${counter}`, created_at: now(), view: m.view && { ...m.view, run_id: `r${counter}` } }
}

/** The events the server sends for a successful answer. */
export function okEvents(c: FakeChat, content: string, intent: keyof typeof ANSWERS = 'assess'): Event[] {
  const u = userMessage(content)
  const a = assistantMessage(intent)
  const title = c.title === 'New chat' ? content.slice(0, 60) : c.title
  const context = a.view?.context?.combined ?? c.context_indicators ?? []
  return [
    ['message', { message: u, title }],
    ['stage', { stage: 'parse', label: 'Understanding your question' }],
    ['stage', { stage: 'reason', label: 'Reasoning over the knowledge base' }],
    ['stage', { stage: 'explain', label: 'Writing the explanation' }],
    ['done', { message: a, context_indicators: context, quota: null }],
  ]
}

function stream(events: Event[], fake: FakeBackend, c: FakeChat, signal?: AbortSignal | null): Response {
  const enc = new TextEncoder()
  const line = ([name, data]: Event) => enc.encode(`event: ${name}\ndata: ${JSON.stringify(data)}\n\n`)
  // Save as the server's worker thread does: whatever the browser does.
  const save = () => {
    for (const [name, data] of events) {
      const d = data as { message?: Message | null; title?: string; context_indicators?: string[] }
      if (d.message) c.messages = [...(c.messages ?? []), d.message]
      if (name === 'message' && d.title) c.title = d.title
      if (name === 'done' && d.context_indicators) c.context_indicators = d.context_indicators
    }
    c.updated_at = now()
  }
  const body = new ReadableStream<Uint8Array>({
    async start(controller) {
      const abort = () => controller.error(new DOMException('The user aborted a request.', 'AbortError'))
      signal?.addEventListener('abort', abort)
      try {
        for (const e of events.slice(0, -1)) controller.enqueue(line(e))
        if (fake.hold) await fake.hold
        save()
        if (signal?.aborted) return
        controller.enqueue(line(events.at(-1)!))
        controller.close()
      } finally {
        signal?.removeEventListener('abort', abort)
      }
    },
  })
  return new Response(body, { headers: { 'Content-Type': 'text/event-stream' } })
}

export function installFakeBackend(init: Partial<FakeBackend> = {}): FakeBackend {
  const fake: FakeBackend = {
    user, signedIn: false, down: false, chats: [], calls: [],
    models: structuredClone(modelsFixture) as Models,
    health: structuredClone(healthFixture) as Health,
    stats: structuredClone(statsFixture) as Stats,
    accounts: structuredClone(usersFixture.items) as AdminUser[],
    login: () => undefined, register: () => undefined, fail: () => undefined, ...init,
  }

  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://app.test')
    const method = init?.method ?? 'GET'
    const body = init?.body ? (JSON.parse(String(init.body)) as Body) : undefined
    const path = url.pathname
    fake.calls.push({ method, path, query: Object.fromEntries(url.searchParams), body })
    if (fake.down) throw new TypeError('Failed to fetch')
    const failed = fake.fail(method, path)
    if (failed) return failed
    if (!fake.signedIn && !path.startsWith('/api/auth/')) return apiError(401, 'not_signed_in', 'Please sign in')

    // Task 4.18: admin routes, with the server's rules (api/routers/admin.py).
    if (path.startsWith('/api/admin/')) {
      if (fake.user.role !== 'admin') return apiError(403, 'forbidden', 'Admin access only')
      if (method === 'GET' && path === '/api/admin/stats') return json(fake.stats)
      if (method === 'GET' && path === '/api/admin/users') {
        const q = (url.searchParams.get('q') ?? '').toLowerCase()
        const limit = Number(url.searchParams.get('limit') ?? 50)
        const all = fake.accounts.filter((a) => !q || `${a.email} ${a.display_name}`.toLowerCase().includes(q))
        return json({ items: all.slice(0, limit), total: all.length, limit, offset: 0 })
      }
      const target = /^\/api\/admin\/users\/([^/]+)$/.exec(path)?.[1]
      if (method === 'PATCH' && target) {
        const account = fake.accounts.find((a) => a.id === decodeURIComponent(target))
        if (!account) return apiError(404, 'not_found', 'User not found')
        if (account.id === fake.user.id) {
          return apiError(403, 'forbidden', 'You cannot change your own account here. Ask another administrator.')
        }
        if (body?.role === 'admin' || body?.role === 'user') account.role = body.role
        if (typeof body?.is_active === 'boolean') account.is_active = body.is_active
        if (typeof body?.gemini === 'boolean') {                       // Task 4.20, the server's rules
          if (!body.gemini && account.role === 'admin') {
            return apiError(409, 'conflict', 'Administrators always have Gemini access.')
          }
          account.gemini = body.gemini
        }
        if (account.role === 'admin') account.gemini = true
        return json(account)
      }
    }
    if (method === 'GET' && path === '/api/health') return json(fake.health)

    // Task 4.19a: thumbs up or down, with the server's rules (api/routers/messages.py).
    const rated = /^\/api\/conversations\/([^/]+)\/messages\/([^/]+)\/feedback$/.exec(path)
    if (method === 'PUT' && rated) {
      const c = fake.chats.find((x) => x.id === decodeURIComponent(rated[1]!))
      const msg = c?.messages?.find((x) => x.id === decodeURIComponent(rated[2]!))
      if (!msg) return apiError(404, 'not_found', 'Message not found.')
      if (msg.role !== 'assistant') return apiError(409, 'conflict', 'Only an answer can be rated.')
      const rating = (body?.rating ?? null) as Message['feedback']
      msg.feedback = rating
      return json({ rating })
    }

    const m = /^\/api\/conversations\/([^/]+)(\/(messages|context))?$/.exec(path)
    const chatId = m?.[1]
    const sub = m?.[3]
    const found = chatId ? fake.chats.find((c) => c.id === decodeURIComponent(chatId)) : undefined
    const route = chatId ? `/api/conversations/:id${sub ? `/${sub}` : ''}` : path

    switch (`${method} ${route}`) {
      case 'GET /api/auth/me':
        return fake.signedIn ? json(fake.user) : apiError(401, 'not_signed_in', 'Please sign in')
      case 'POST /api/auth/login': {
        const r = fake.login(body ?? {})
        if (r) return r
        fake.signedIn = true
        return json(fake.user)
      }
      case 'POST /api/auth/register': {
        const r = fake.register(body ?? {})
        if (r) return r
        fake.signedIn = true
        return json(fake.user, 201)
      }
      case 'PATCH /api/auth/me': {                     // Task 4.19c, the server's rule (ProfileUpdate)
        if (!fake.signedIn) return apiError(401, 'not_signed_in', 'Please sign in')
        const name = String(body?.display_name ?? '').split(/\s+/).filter(Boolean).join(' ')
        if (!name || name.length > 80) {
          return apiError(422, 'validation_error', 'display_name: Display name cannot be empty',
                          { errors: [{ field: 'display_name', message: 'Display name cannot be empty' }] })
        }
        fake.user = { ...fake.user, display_name: name }
        return json(fake.user)
      }
      case 'POST /api/auth/logout':
        fake.signedIn = false
        return new Response(null, { status: 204 })

      case 'GET /api/models':
        return json(fake.models)
      case 'GET /api/conversations': {
        const q = (url.searchParams.get('q') ?? '').toLowerCase()
        const limit = Number(url.searchParams.get('limit') ?? 30)
        const offset = Number(url.searchParams.get('offset') ?? 0)
        const all = fake.chats
          .filter((c) => !q || c.title.toLowerCase().includes(q))
          .sort((a, b) => Number(b.pinned) - Number(a.pinned) || b.updated_at.localeCompare(a.updated_at))
          .map(({ messages: _m, context_indicators: _c, ...c }) => c)
        return json({ items: all.slice(offset, offset + limit), total: all.length, limit, offset })
      }
      case 'POST /api/conversations': {
        counter += 1
        const c = chat(`n${counter}`, 'New chat', now())
        fake.chats.push(c)
        return json(c, 201)
      }
      case 'GET /api/conversations/:id':
        return found ? json(detail(found)) : apiError(404, 'not_found', 'Chat not found')
      case 'PATCH /api/conversations/:id': {
        if (!found) return apiError(404, 'not_found', 'Chat not found')
        if (typeof body?.title === 'string') found.title = body.title
        if (typeof body?.pinned === 'boolean') found.pinned = body.pinned
        const { messages: _m, context_indicators: _c, ...out } = found
        return json(out)
      }
      case 'DELETE /api/conversations/:id':
        if (!found) return apiError(404, 'not_found', 'Chat not found')
        fake.chats = fake.chats.filter((c) => c !== found)
        return new Response(null, { status: 204 })
      case 'DELETE /api/conversations/:id/context':
        if (!found) return apiError(404, 'not_found', 'Chat not found')
        found.context_indicators = []
        return json(detail(found))
      case 'POST /api/conversations/:id/messages': {
        if (!found) return apiError(404, 'not_found', 'Chat not found')
        const content = String(body?.content ?? '')
        const answer = fake.answer?.(found, content) ?? okEvents(found, content)
        return answer instanceof Response ? answer : stream(answer, fake, found, init?.signal)
      }
      default:
        return apiError(404, 'not_found', 'Not found')
    }
  }))
  return fake
}

/** A gate for `hold`: the stream waits until release() is called. */
export function gate(): { promise: Promise<void>; release: () => void } {
  let release = () => {}
  const promise = new Promise<void>((r) => { release = r })
  return { promise, release }
}
