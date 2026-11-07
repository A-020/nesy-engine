/**
 * Task 4.14: an open chat (/chat/:id): the conversation, the live stages of
 * the answer being made, the follow-up context and the message box.
 * Another user's chat answers 404 (Task 4.4), so it reads "not found".
 */
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router'

import { api, isApiError, queryKeys } from '@/api'
import { Composer } from '@/chat/Composer'
import { sendFields } from '@/models/choice'
import { useActiveModel } from '@/models/use-model'
import { ComposerFillContext } from '@/chat/composer-fill'
import { ContextBar } from '@/chat/ContextBar'
import { MessageList } from '@/chat/MessageList'
import {
  clearError, getLive, isBusy, sendMessage, settleDetached, stopListening, takeUnsent, timing,
  useLive,
} from '@/chat/session'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { ModelProblem } from '@/models/ModelProblem'
import { usePageTitle } from '@/shell/page-title'

export function ChatPage() {
  const id = useParams().id ?? ''
  // A fresh view per chat: its message box and state start empty for each chat.
  return <ChatView key={id} id={id} />
}

function ChatView({ id }: { id: string }) {
  const qc = useQueryClient()
  const live = useLive(id)
  const chat = useQuery({
    queryKey: queryKeys.conversations.detail(id),
    queryFn: ({ signal }) => api.conversations.get(id, signal),
    // After Stop, the server still answers and saves it: look again until it is there.
    refetchInterval: live.phase === 'detached' ? timing.pollMs : false,
  })
  const notFound = chat.isError && isApiError(chat.error) && chat.error.code === 'not_found'
  usePageTitle(chat.data?.title ?? (notFound ? 'Chat not found' : ''))

  // A message the server refused (or that was stopped before it was saved) goes back in the box.
  // Read, not take: StrictMode runs this twice in development. The next send replaces it.
  const [text, setText] = useState(() => getLive(id).unsent ?? '')
  const active = useActiveModel()
  const box = useRef<HTMLTextAreaElement>(null)
  const fillBox = useCallback((t: string) => { setText(t); box.current?.focus() }, [])

  const last = chat.data?.messages.at(-1)
  useEffect(() => {
    if (live.phase === 'detached' && last?.role === 'assistant') settleDetached(id)
  }, [id, live.phase, last?.role])

  if (chat.isPending) {
    return (
      <div aria-busy className="mx-auto w-full max-w-3xl space-y-4 p-6">
        <Skeleton className="ml-auto h-10 w-2/3" />
        <Skeleton className="h-40 w-full" />
      </div>
    )
  }
  if (notFound) {
    return (
      <section className="mx-auto max-w-md space-y-3 p-6 text-center">
        <h2 className="text-lg font-semibold">This chat is not available</h2>
        <p className="text-muted-foreground text-sm">It may have been deleted.</p>
        <Button asChild variant="outline"><Link to="/">Start a new chat</Link></Button>
      </section>
    )
  }
  if (chat.isError) {
    return (
      <section role="alert" className="mx-auto max-w-md space-y-3 p-6 text-center">
        <p>{isApiError(chat.error) ? chat.error.message : 'The chat could not be loaded.'}</p>
        <Button variant="outline" onClick={() => chat.refetch()}>Try again</Button>
      </section>
    )
  }

  function send(message: string) {
    clearError(id)
    setText('')
    if (!active.choice || !active.ready) return
    const { mode, model } = sendFields(active.choice)
    void sendMessage(qc, id, message, mode, model).then(() => {
      const unsent = takeUnsent(id)
      if (unsent) setText(unsent)
    })
  }

  const busy = isBusy(live)
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* Task 4.19: a labelled, focusable region, so keyboard users can scroll it even when the
          answers contain nothing focusable (WCAG 2.1.1). */}
      <div data-scroll tabIndex={0} role="region" aria-label="Conversation"
           className="focus-visible:ring-ring/50 min-h-0 flex-1 overflow-y-auto outline-none focus-visible:ring-2 focus-visible:ring-inset">
        <div className="mx-auto w-full max-w-3xl p-4 sm:p-6">
          {chat.data.messages.length === 0 && !live.pending && (
            <p className="text-muted-foreground text-sm">No messages yet. Ask your first question below.</p>
          )}
          {/* Task 4.19c: an answer can put an example question into the message box */}
          <ComposerFillContext.Provider value={fillBox}>
            <MessageList chatId={id} messages={chat.data.messages} live={live} />
          </ComposerFillContext.Provider>
        </div>
      </div>

      {/* Task 4.19a: the message box floats over the conversation (no bar, no border). */}
      <div className="pointer-events-none relative">
        <div className="from-background pointer-events-none absolute inset-x-0 -top-8 h-8 bg-gradient-to-t to-transparent" />
        <div className="pointer-events-auto mx-auto w-full max-w-3xl space-y-2 p-3 pb-4 sm:px-6">
          {live.phase === 'detached' && (
            <Alert>
              <AlertDescription>
                {live.error ? `${live.error} ` : 'Stopped waiting. '}
                The server is still answering; the answer will appear here when it is saved.
              </AlertDescription>
            </Alert>
          )}
          {live.phase === 'error' && live.error && (
            <Alert variant="destructive" role="alert">
              <AlertDescription>{live.error}</AlertDescription>
            </Alert>
          )}
          <ContextBar chatId={id} indicators={chat.data.context_indicators} />
          {active.problem && <ModelProblem text={active.problem} />}
          <Composer ref={box} autoFocus value={text} onChange={setText} onSend={send} busy={busy}
                    blocked={!active.ready}
                    onStop={() => stopListening(id)} />
        </div>
      </div>
    </div>
  )
}
