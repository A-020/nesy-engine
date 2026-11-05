/**
 * Task 4.11: the zod schemas must accept the real backend JSON EXACTLY.
 *
 * The fixtures come from the real FastAPI app and NeSyService running offline
 * (python -m scripts.export_api_fixtures). z.object() drops unknown keys, so
 * parse(fixture) deep-equals the fixture only when no field is missing,
 * mistyped or unknown at any depth.
 */
import { describe, expect, it } from 'vitest'
import type { z } from 'zod'

import adminStats from './fixtures/admin_stats.json'
import adminUsers from './fixtures/admin_users.json'
import conversation from './fixtures/conversation.json'
import detail from './fixtures/conversation_detail.json'
import page from './fixtures/conversation_page.json'
import notFound from './fixtures/error_not_found.json'
import notSignedIn from './fixtures/error_not_signed_in.json'
import validation from './fixtures/error_validation.json'
import health from './fixtures/health.json'
import models from './fixtures/models.json'
import stream from './fixtures/stream_assess.sse?raw'
import user from './fixtures/user.json'
import {
  AdminUserPage, AnswerView, Conversation, ConversationDetail, ConversationPage, DoneEvent, ErrorBody, Health,
  MessageEvent, Models, StageEvent, Stats, User, VIEW_VERSION,
} from './schemas'
import { splitEvents } from './sse'

function exact<S extends z.ZodType>(schema: S, fixture: unknown) {
  const result = schema.safeParse(fixture)
  if (!result.success) throw new Error(JSON.stringify(result.error.issues, null, 2))
  expect(result.data).toEqual(fixture)
}

describe('every fixture matches its schema exactly', () => {
  it.each([
    ['user', User, user],
    ['health', Health, health],
    ['models', Models, models],
    ['conversation', Conversation, conversation],
    ['conversation page', ConversationPage, page],
    ['conversation detail', ConversationDetail, detail],
    ['401 error', ErrorBody, notSignedIn],
    ['404 error', ErrorBody, notFound],
    ['422 error', ErrorBody, validation],
    ['admin stats', Stats, adminStats],
    ['admin users', AdminUserPage, adminUsers],
  ] as const)('%s', (_name, schema, fixture) => exact(schema, fixture))
})

describe('the answer views', () => {
  const views = detail.messages.filter((m) => m.role === 'assistant').map((m) => m.view)

  it('covers every intent', () => {
    expect(views.map((v) => v?.intent)).toEqual(['assess', 'verify', 'describe', 'out_of_scope'])
  })

  it.each(views.map((v) => [v?.intent, v] as const))('%s view is exact', (_i, view) => {
    exact(AnswerView, view)
    expect(AnswerView.parse(view).view_version).toBe(VIEW_VERSION)
  })

  it('user messages have no view', () => {
    expect(detail.messages.filter((m) => m.role === 'user').every((m) => m.view === null)).toBe(true)
  })

  it('every graph edge points at a node', () => {
    for (const v of views) {
      const g = AnswerView.parse(v).graph
      if (!g) continue
      const ids = new Set(g.nodes.map((n) => n.id))
      for (const e of g.edges) {
        expect(ids.has(e.source) && ids.has(e.target)).toBe(true)
      }
      if (g.root) expect(ids.has(g.root)).toBe(true)
    }
  })
})

describe('the recorded answer stream', () => {
  const { events, rest } = splitEvents(stream)

  it('has message, stages and done, in order', () => {
    expect(rest).toBe('')
    expect(events.map((e) => e.event)).toEqual(['message', 'stage', 'stage', 'stage', 'done'])
  })

  it('every event matches its schema exactly', () => {
    const schemas = { message: MessageEvent, stage: StageEvent, done: DoneEvent } as const
    for (const e of events) exact(schemas[e.event as keyof typeof schemas], JSON.parse(e.data))
  })

  it('done carries the answer view, not the full response', () => {
    const done = JSON.parse(events.at(-1)!.data) as Record<string, unknown>
    expect(Object.keys(done).sort()).toEqual(['context_indicators', 'message', 'quota'])
    expect(DoneEvent.parse(done).message?.view?.graph?.kind).toBe('forward')
  })
})

describe('the schemas reject bad data', () => {
  it('a wrong view version', () => {
    const view = { ...detail.messages[1]!.view, view_version: 'view-0.9' }
    expect(AnswerView.safeParse(view).success).toBe(false)
  })

  it('an unknown graph relation', () => {
    const view = structuredClone(detail.messages[1]!.view!)
    view.graph!.edges[0]!.relation = 'teleports'
    expect(AnswerView.safeParse(view).success).toBe(false)
  })
})
