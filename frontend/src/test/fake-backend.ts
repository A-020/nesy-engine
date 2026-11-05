/**
 * A small in-memory stand-in for the FastAPI backend, installed as fetch().
 * It follows the real rules where the pages depend on them:
 *   - routes outside /api/auth answer 401 when signed out
 *   - errors are {detail, code, request_id}
 *   - the chat list is ordered pinned first, then most recently active, and
 *     paged with limit and offset; q searches titles (api/routers/conversations.py)
 *   - another user's or a missing chat answers 404
 */
import { vi } from 'vitest'

import user from '@/api/fixtures/user.json'

export interface FakeChat {
  id: string
  title: string
  pinned: boolean
  created_at: string
  updated_at: string
}

type Body = Record<string, unknown>

export interface FakeBackend {
  user: typeof user
  signedIn: boolean
  down: boolean
  chats: FakeChat[]
  calls: { method: string; path: string; query: Record<string, string>; body?: Body }[]
  login: (body: Body) => Response | undefined
  register: (body: Body) => Response | undefined
  fail: (method: string, path: string) => Response | undefined
}

export const json = (body: unknown, status = 200, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', ...headers } })

export const apiError = (status: number, code: string, detail: string, extra: object = {}) =>
  json({ detail, code, request_id: 'rid-1', ...extra }, status)

export function chat(id: string, title: string, updated: string, pinned = false): FakeChat {
  return { id, title, pinned, created_at: updated, updated_at: updated }
}

function detail(c: FakeChat) {
  return { ...c, context_indicators: [], messages: [] }
}

export function installFakeBackend(init: Partial<FakeBackend> = {}): FakeBackend {
  const fake: FakeBackend = {
    user, signedIn: false, down: false, chats: [], calls: [],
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

    const chatId = /^\/api\/conversations\/([^/]+)$/.exec(path)?.[1]
    const found = chatId ? fake.chats.find((c) => c.id === decodeURIComponent(chatId)) : undefined

    switch (`${method} ${chatId ? '/api/conversations/:id' : path}`) {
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
      case 'POST /api/auth/logout':
        fake.signedIn = false
        return new Response(null, { status: 204 })

      case 'GET /api/conversations': {
        const q = (url.searchParams.get('q') ?? '').toLowerCase()
        const limit = Number(url.searchParams.get('limit') ?? 30)
        const offset = Number(url.searchParams.get('offset') ?? 0)
        const all = fake.chats
          .filter((c) => !q || c.title.toLowerCase().includes(q))
          .sort((a, b) => Number(b.pinned) - Number(a.pinned) || b.updated_at.localeCompare(a.updated_at))
        return json({ items: all.slice(offset, offset + limit), total: all.length, limit, offset })
      }
      case 'GET /api/conversations/:id':
        return found ? json(detail(found)) : apiError(404, 'not_found', 'Chat not found')
      case 'PATCH /api/conversations/:id': {
        if (!found) return apiError(404, 'not_found', 'Chat not found')
        if (typeof body?.title === 'string') found.title = body.title
        if (typeof body?.pinned === 'boolean') found.pinned = body.pinned
        return json(found)
      }
      case 'DELETE /api/conversations/:id':
        if (!found) return apiError(404, 'not_found', 'Chat not found')
        fake.chats = fake.chats.filter((c) => c !== found)
        return new Response(null, { status: 204 })
      default:
        return apiError(404, 'not_found', 'Not found')
    }
  }))
  return fake
}
