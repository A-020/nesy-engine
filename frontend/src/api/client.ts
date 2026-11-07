/**
 * Task 4.11: typed functions for every backend endpoint (14 routes).
 *
 *     import { api } from '@/api'
 *     const me = await api.auth.me()
 *     const result = await api.messages.send(chatId, { content, mode: 'slm' }, {
 *       onStage: (s) => setStage(s.label),
 *     })
 *
 * Every reply is checked against src/api/schemas.ts. Every failure is an ApiError.
 */
import { ApiError, BAD_RESPONSE_TEXT } from './errors'
import { buildUrl, errorFrom, parseOrThrow, request, requestEmpty, send } from './http'
import {
  AdminUser, AdminUserPage, Conversation, ConversationDetail, ConversationPage, DoneEvent, ErrorEvent,
  FeedbackReply,
  Health, MessageEvent, Models, StageEvent, Stats, User,
} from './schemas'
import type {
  AdminUserUpdateBody, ConversationUpdateBody, ExportParams, ListParams, LoginBody, Mode, Rating,
  RegisterBody,
} from './schemas'
import { readEvents } from './sse'

// ------------------------------------------------------------------ sending a message

export interface SendBody {
  content: string
  mode?: Mode // undefined = the server default (ROUTER_MODE). Never switched automatically.
  /** Task 4.16: which local model answers (mode slm only); undefined = the server default. */
  model?: string
}

export interface SendHandlers {
  /** The saved user message, and the chat title (set from the first message). */
  onMessage?: (e: MessageEvent) => void
  /** A real pipeline stage started (parse, reason or lookup, explain). */
  onStage?: (e: StageEvent) => void
}

export type SendResult =
  | { type: 'done'; done: DoneEvent }
  | { type: 'error'; error: ErrorEvent }

/**
 * Sends a message and follows the stream until "done" or "error".
 *
 * Errors before the stream starts (404 chat, 422 too long, 503 service down)
 * throw an ApiError. An "error" event is returned, not thrown: the assistant
 * message is still saved by the server and shown in the chat.
 *
 * Aborting (signal) only stops listening. The server keeps working and saves
 * the answer, so it appears when the chat is opened again.
 */
async function sendMessage(conversationId: string, body: SendBody, handlers: SendHandlers = {},
                           signal?: AbortSignal): Promise<SendResult> {
  const path = `/conversations/${encodeURIComponent(conversationId)}/messages`
  const res = await send('POST', path, { body, signal }, 'text/event-stream')
  if (!res.ok) throw await errorFrom(res)
  if (!res.body) throw new ApiError(res.status, { detail: BAD_RESPONSE_TEXT, code: 'bad_response' })

  try {
    for await (const raw of readEvents(res.body)) {
      let data: unknown
      try {
        data = JSON.parse(raw.data)
      } catch {
        throw new ApiError(res.status, { detail: BAD_RESPONSE_TEXT, code: 'bad_response' })
      }
      switch (raw.event) {
        case 'message':
          handlers.onMessage?.(parseOrThrow(MessageEvent, data, 'SSE message'))
          break
        case 'stage':
          handlers.onStage?.(parseOrThrow(StageEvent, data, 'SSE stage'))
          break
        case 'done':
          return { type: 'done', done: parseOrThrow(DoneEvent, data, 'SSE done') }
        case 'error':
          return { type: 'error', error: parseOrThrow(ErrorEvent, data, 'SSE error') }
        default:
          break // unknown events are ignored, so the server can add new ones safely
      }
    }
  } catch (e) {
    if (e instanceof ApiError) throw e
    if (e instanceof DOMException && e.name === 'AbortError') {
      throw new ApiError(0, { detail: 'Stopped listening. The answer is still saved.', code: 'aborted' })
    }
    throw new ApiError(0, { detail: 'The connection was lost while answering.', code: 'network_error' })
  }
  throw new ApiError(0, { detail: 'The answer stream ended early.', code: 'network_error' })
}

// ------------------------------------------------------------------ the endpoints

const chat = (id: string) => `/conversations/${encodeURIComponent(id)}`

export const api = {
  health: {
    get: (signal?: AbortSignal) => request('GET', '/health', Health, { signal }),
  },
  auth: {
    register: (body: RegisterBody) => request('POST', '/auth/register', User, { body }),
    login: (body: LoginBody) => request('POST', '/auth/login', User, { body }),
    logout: () => requestEmpty('POST', '/auth/logout'),
    me: (signal?: AbortSignal) => request('GET', '/auth/me', User, { signal }),
    /** Task 4.19c: change your own display name. */
    updateMe: (body: { display_name: string }) => request('PATCH', '/auth/me', User, { body }),
  },
  conversations: {
    list: (params: ListParams = {}, signal?: AbortSignal) =>
      request('GET', '/conversations', ConversationPage, { query: { ...params }, signal }),
    create: (title?: string) =>
      request('POST', '/conversations', Conversation, { body: title ? { title } : {} }),
    get: (id: string, signal?: AbortSignal) =>
      request('GET', chat(id), ConversationDetail, { signal }),
    update: (id: string, body: ConversationUpdateBody) =>
      request('PATCH', chat(id), Conversation, { body }),
    remove: (id: string) => requestEmpty('DELETE', chat(id)),
    clearContext: (id: string) => request('DELETE', `${chat(id)}/context`, ConversationDetail),
  },
  messages: {
    send: sendMessage,
    /** Task 4.19a: thumbs up or down on an answer; null removes the rating. */
    rate: (chatId: string, messageId: string, rating: Rating | null) =>
      request('PUT', `${chat(chatId)}/messages/${encodeURIComponent(messageId)}/feedback`,
              FeedbackReply, { body: { rating } }),
  },
  models: {
    list: (signal?: AbortSignal) => request('GET', '/models', Models, { signal }),
  },
  admin: {
    /** A link for <a href download>: the browser sends the cookie and saves the file. */
    exportRunsUrl: (params: ExportParams) => buildUrl('/admin/runs/export', { ...params }),
    stats: (params: { since?: string; until?: string } = {}, signal?: AbortSignal) =>
      request('GET', '/admin/stats', Stats, { query: { ...params }, signal }),
    users: (params: ListParams = {}, signal?: AbortSignal) =>
      request('GET', '/admin/users', AdminUserPage, { query: { ...params }, signal }),
    updateUser: (id: string, body: AdminUserUpdateBody) =>
      request('PATCH', `/admin/users/${encodeURIComponent(id)}`, AdminUser, { body }),
  },
} as const

export type Api = typeof api
