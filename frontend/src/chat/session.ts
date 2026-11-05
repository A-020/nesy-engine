/**
 * Task 4.14: sending a message and following its answer stream.
 *
 * The state lives here, outside the page components, keyed by chat ID. So an
 * answer keeps streaming when the user opens another chat, and the first
 * message of a new chat survives the move from "/" to "/chat/:id".
 *
 * Phases of one chat:
 *   idle       nothing is running
 *   sending    the request is out; the server has not saved the message yet
 *   streaming  the user message is saved; stages arrive (parse, reason, explain)
 *   detached   the user pressed Stop: the server still answers and saves it,
 *              so the chat page refreshes until the answer appears
 *   error      the answer failed (the server's error answer is in the chat) or
 *              the request was refused before the stream started
 *
 * Every event is written into the TanStack Query cache, so the chat page and
 * the sidebar update without asking the server again.
 */
import type { QueryClient } from '@tanstack/react-query'
import { useSyncExternalStore } from 'react'

import { api, isApiError, queryKeys } from '@/api'
import type { ConversationDetail, Message, Mode, StageEvent } from '@/api'

/** How often the chat looks for an answer after Stop. Tests shorten it. */
export const timing = { pollMs: 4000 }

export type Phase = 'idle' | 'sending' | 'streaming' | 'detached' | 'error'

export interface Live {
  phase: Phase
  stage?: StageEvent
  /** The text being sent, shown at once until the server confirms it was saved. */
  pending?: string
  /** Text that was not saved by the server (refused before the stream): put back in the box. */
  unsent?: string
  error?: string
  /** The assistant message that just arrived: the chat shows it with the typing effect once. */
  reveal?: string
  startedAt?: number
}

const IDLE: Live = { phase: 'idle' }
const state = new Map<string, Live>()
const controllers = new Map<string, AbortController>()
const listeners = new Set<() => void>()

function set(chatId: string, next: Live) {
  state.set(chatId, next)
  listeners.forEach((l) => l())
}

function patch(chatId: string, change: Partial<Live>) {
  set(chatId, { ...(state.get(chatId) ?? IDLE), ...change })
}

export function getLive(chatId: string): Live {
  return state.get(chatId) ?? IDLE
}

export function useLive(chatId: string): Live {
  return useSyncExternalStore(
    (l) => { listeners.add(l); return () => listeners.delete(l) },
    () => getLive(chatId),
  )
}

export function isBusy(live: Live): boolean {
  return live.phase === 'sending' || live.phase === 'streaming'
}

/** The typing effect has finished (or was skipped): later renders show the answer at once. */
export function revealed(chatId: string): void {
  if (getLive(chatId).reveal) patch(chatId, { reveal: undefined })
}

export function clearError(chatId: string): void {
  const live = getLive(chatId)
  if (live.phase === 'error') set(chatId, { ...IDLE, reveal: live.reveal })
}

/** The server answered while we were not listening (after Stop). */
export function settleDetached(chatId: string): void {
  if (getLive(chatId).phase === 'detached') set(chatId, IDLE)
}

/** Only for tests. */
export function resetSessions(): void {
  controllers.forEach((c) => c.abort())
  controllers.clear()
  state.clear()
  listeners.forEach((l) => l())
}

// ------------------------------------------------------------------ cache updates

function addMessage(qc: QueryClient, chatId: string, message: Message, title?: string) {
  qc.setQueryData<ConversationDetail>(queryKeys.conversations.detail(chatId), (old) => {
    if (!old) return old
    const messages = old.messages.some((m) => m.id === message.id)
      ? old.messages
      : [...old.messages, message]
    return { ...old, title: title ?? old.title, messages }
  })
}

function setContext(qc: QueryClient, chatId: string, indicators: string[]) {
  qc.setQueryData<ConversationDetail>(queryKeys.conversations.detail(chatId),
    (old) => (old ? { ...old, context_indicators: indicators } : old))
}

// ------------------------------------------------------------------ sending

/** `model`: the local model chosen in the menu (Task 4.16); undefined for Gemini. */
export async function sendMessage(qc: QueryClient, chatId: string, content: string,
                                  mode?: Mode, model?: string): Promise<void> {
  if (isBusy(getLive(chatId))) return
  const controller = new AbortController()
  controllers.set(chatId, controller)
  set(chatId, { phase: 'sending', pending: content, startedAt: Date.now() })
  let saved = false

  try {
    const result = await api.messages.send(chatId, { content, mode, model }, {
      onMessage: (e) => {
        saved = true
        addMessage(qc, chatId, e.message, e.title)
        patch(chatId, { phase: 'streaming', pending: undefined })
        void qc.invalidateQueries({ queryKey: queryKeys.conversations.all, refetchType: 'none' })
      },
      onStage: (stage) => patch(chatId, { stage }),
    }, controller.signal)

    if (result.type === 'done') {
      const { message, context_indicators } = result.done
      if (message) addMessage(qc, chatId, message)
      if (context_indicators) setContext(qc, chatId, context_indicators)
      set(chatId, { phase: 'idle', reveal: message?.id })
    } else {
      // The server saved an error answer: it is shown in the chat, so no second message.
      if (result.error.message) addMessage(qc, chatId, result.error.message)
      set(chatId, { phase: 'error', error: result.error.message ? undefined : result.error.detail })
    }
  } catch (e) {
    if (isApiError(e) && e.code === 'aborted') {
      set(chatId, saved ? { phase: 'detached' } : { phase: 'idle', unsent: content })
    } else {
      const message = isApiError(e) ? e.message : 'Something went wrong. Please try again.'
      // Saved means the server is still working on it, even though the stream broke.
      set(chatId, saved ? { phase: 'detached', error: message }
                        : { phase: 'error', error: message, unsent: content })
    }
  } finally {
    controllers.delete(chatId)
    // Order and "updated" time changed; the Gemini quota may have changed (Task 4.16).
    void qc.invalidateQueries({ queryKey: queryKeys.conversations.all })
    void qc.invalidateQueries({ queryKey: queryKeys.models })
  }
}

/** Stops listening. The server keeps working and saves the answer (Task 4.5). */
export function stopListening(chatId: string): void {
  controllers.get(chatId)?.abort()
}

/** The text to put back into the message box, once. */
export function takeUnsent(chatId: string): string | undefined {
  const live = getLive(chatId)
  if (!live.unsent) return undefined
  patch(chatId, { unsent: undefined })
  return live.unsent
}
