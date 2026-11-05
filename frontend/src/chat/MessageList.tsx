/**
 * Task 4.14: the conversation. User messages on the right; each answer as
 * an answer card (Task 4.15). While an answer is being made, the live stage
 * from the server is shown ("Reasoning over the knowledge base"), with the
 * time so far. The list follows new content unless the user scrolled up.
 */
import { LoaderCircle } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'

import type { Message } from '@/api'
import { AnswerCard } from '@/answer/AnswerCard'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { revealed } from './session'
import type { Live } from './session'

function UserBubble({ text, pending = false }: { text: string; pending?: boolean }) {
  return (
    <div className="flex justify-end">
      <p className="bg-primary text-primary-foreground max-w-[85%] rounded-2xl rounded-br-sm px-4 py-2 whitespace-pre-wrap">
        {text}
        {pending && <span className="sr-only"> (sending)</span>}
      </p>
    </div>
  )
}

function useElapsed(since: number | undefined): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!since) return
    const t = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(t)
  }, [since])
  return since ? Math.max(0, Math.floor((now - since) / 1000)) : 0
}

function LiveStage({ live }: { live: Live }) {
  const elapsed = useElapsed(live.startedAt)
  const label = live.stage?.label ?? 'Sending your message'
  return (
    <div role="status" aria-live="polite" className="text-muted-foreground flex items-center gap-2 text-sm">
      <LoaderCircle aria-hidden className="size-4 animate-spin" />
      <span>{label}...</span>
      {elapsed >= 3 && <span aria-hidden className="tabular-nums">{elapsed} s</span>}
    </div>
  )
}

function Assistant({ message, chatId, live }: { message: Message; chatId: string; live: Live }) {
  if (!message.view) {
    return (
      // A saved answer in the history, not a new event: a note, not a live alert.
      <Alert variant="destructive" role="note">
        <AlertDescription>{message.content}</AlertDescription>
      </Alert>
    )
  }
  return (
    <AnswerCard view={message.view} animate={live.reveal === message.id}
                onRevealed={() => revealed(chatId)} />
  )
}

export function MessageList({ chatId, messages, live }: {
  chatId: string
  messages: Message[]
  live: Live
}) {
  const end = useRef<HTMLDivElement>(null)
  const box = useRef<HTMLDivElement>(null)
  const stick = useRef(true)

  // Follow new content only while the user is at (or near) the bottom.
  useEffect(() => {
    const el = box.current?.closest('[data-scroll]') ?? null
    if (!el) return
    const onScroll = () => { stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 120 }
    el.addEventListener('scroll', onScroll)
    return () => el.removeEventListener('scroll', onScroll)
  }, [])

  useLayoutEffect(() => {
    if (stick.current) end.current?.scrollIntoView({ block: 'end' })
  }, [messages.length, live.phase, live.stage?.stage, live.pending])

  const busy = live.phase === 'sending' || live.phase === 'streaming'
  return (
    <div ref={box} className="space-y-6" aria-label="Conversation">
      {messages.map((m) => (
        <div key={m.id}>
          {m.role === 'user'
            ? <UserBubble text={m.content} />
            : <Assistant message={m} chatId={chatId} live={live} />}
        </div>
      ))}
      {live.pending && <UserBubble text={live.pending} pending />}
      {busy && <LiveStage live={live} />}
      <div ref={end} />
    </div>
  )
}
