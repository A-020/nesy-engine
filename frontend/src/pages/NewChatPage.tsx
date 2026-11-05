/**
 * Task 4.14: the empty chat page ("/"). Sending the first message creates the
 * chat, opens it and streams the answer there. The example questions put
 * their text into the message box.
 */
import { useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { useNavigate } from 'react-router'

import { api, isApiError, queryKeys } from '@/api'
import type { ConversationDetail } from '@/api'
import { useMe } from '@/auth/hooks'
import { Composer } from '@/chat/Composer'
import { sendMessage } from '@/chat/session'
import { sendFields } from '@/models/choice'
import { ModelProblem } from '@/models/ModelProblem'
import { useActiveModel } from '@/models/use-model'
import { EXAMPLES } from '@/chats/examples'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { usePageTitle } from '@/shell/page-title'

export function NewChatPage() {
  usePageTitle('New chat')
  const me = useMe().data
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [text, setText] = useState('')
  const [error, setError] = useState<string>()
  const [creating, setCreating] = useState(false)
  const box = useRef<HTMLTextAreaElement>(null)
  const active = useActiveModel()

  async function send(message: string) {
    if (!active.choice || !active.ready) return
    const { mode, model } = sendFields(active.choice)
    setError(undefined)
    setCreating(true)
    try {
      const chat = await api.conversations.create()
      // Seed the cache, so the chat page shows the message at once.
      qc.setQueryData<ConversationDetail>(queryKeys.conversations.detail(chat.id),
        { ...chat, context_indicators: [], messages: [] })
      void sendMessage(qc, chat.id, message, mode, model)
      navigate(`/chat/${encodeURIComponent(chat.id)}`)
    } catch (e) {
      setError(isApiError(e) ? e.message : 'The chat could not be started.')
      setCreating(false)
    }
  }

  function pickExample(example: string) {
    setText(example)
    box.current?.focus()
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <section className="mx-auto flex min-h-0 w-full max-w-2xl flex-1 flex-col justify-center gap-6 overflow-y-auto p-6">
        <div className="space-y-2">
          <h2 className="text-2xl font-semibold">
            {me ? `Hello, ${me.display_name.split(' ')[0]}.` : 'Hello.'} What would you like to check?
          </h2>
          <p className="text-muted-foreground">
            Describe your web application&rsquo;s weaknesses or ask about an OWASP category, CWE or
            MITRE ATT&amp;CK technique. Every finding comes from the knowledge base and its rules.
          </p>
        </div>
        <ul className="grid gap-3 sm:grid-cols-3" aria-label="Example questions">
          {EXAMPLES.map((e) => (
            <li key={e.kind}>
              <button type="button" onClick={() => pickExample(e.text)}
                      className="bg-card hover:bg-accent focus-visible:ring-ring/50 h-full w-full rounded-lg border p-4 text-left text-sm outline-none focus-visible:ring-[3px]">
                <span className="text-muted-foreground mb-1 block text-xs font-medium tracking-wide uppercase">{e.kind}<span className="sr-only">: </span></span>
                <span>{e.text}</span>
                <span className="sr-only"> (put this example in the message box)</span>
              </button>
            </li>
          ))}
        </ul>
      </section>
      <div className="mx-auto w-full max-w-2xl space-y-2 p-3 sm:px-6 sm:pb-6">
        {error && (
          <Alert variant="destructive" role="alert"><AlertDescription>{error}</AlertDescription></Alert>
        )}
        {active.problem && <ModelProblem text={active.problem} />}
        <Composer ref={box} value={text} onChange={setText} onSend={send} disabled={creating}
                  blocked={!active.ready} />
      </div>
    </div>
  )
}
