/**
 * Task 4.19a: the action row under an answer, as in chatbot interfaces:
 *
 *   Good / Bad      thumbs up or down, saved per run (PUT .../feedback); in the run export
 *   Double-check    colours each sentence by how the checker accepted it (no web search:
 *                   the knowledge base facts are the reference, as in the whole system)
 *   Copy            the answer and its cited sources as plain text
 *   Listen          read aloud by the browser (speechSynthesis), on-device voices first
 *   Download        a Markdown record of the answer
 *
 * Thumbs need a saved answer (chat and message IDs); without them they are not shown.
 */
import { useQueryClient } from '@tanstack/react-query'
import { Check, Copy, Download, ListChecks, Square, ThumbsDown, ThumbsUp, Volume2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { toast } from 'sonner'

import { api, isApiError, queryKeys } from '@/api'
import type { AnswerView, ConversationDetail, Rating } from '@/api'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { cn } from '@/lib/utils'
import { answerText, copyText, fileName, markdown, writeClipboard } from './actions'

export interface Saved { chatId: string; messageId: string; feedback: Rating | null }

function Action({ label, pressed, onClick, children, disabled }: {
  label: string
  pressed?: boolean
  onClick: () => void
  children: ReactNode
  disabled?: boolean
}) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button type="button" aria-label={label} aria-pressed={pressed} onClick={onClick} disabled={disabled}
                className={cn('text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:ring-ring/50 inline-flex size-9 items-center justify-center rounded-full outline-none focus-visible:ring-[3px] disabled:opacity-50 [&_svg]:size-4',
                  pressed && 'bg-accent text-foreground')}>
          {children}
        </button>
      </TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  )
}

function useRating(saved?: Saved) {
  const qc = useQueryClient()
  const [rating, setRating] = useState<Rating | null>(saved?.feedback ?? null)
  const [busy, setBusy] = useState(false)

  async function rate(next: Rating) {
    if (!saved || busy) return
    const value = rating === next ? null : next          // pressing it again removes it
    const before = rating
    setRating(value)
    setBusy(true)
    try {
      await api.messages.rate(saved.chatId, saved.messageId, value)
      qc.setQueryData<ConversationDetail>(queryKeys.conversations.detail(saved.chatId), (old) => old && {
        ...old, messages: old.messages.map((m) => (m.id === saved.messageId ? { ...m, feedback: value } : m)),
      })
      if (value) toast.success('Thank you. Your feedback is saved with this answer.')
    } catch (e) {
      setRating(before)
      toast.error(isApiError(e) ? e.message : 'Your feedback could not be saved.')
    } finally {
      setBusy(false)
    }
  }
  return { rating, rate, busy }
}

/** On-device voices first, so the text is not sent to an online voice service. */
function pickVoice(): SpeechSynthesisVoice | undefined {
  const voices = window.speechSynthesis.getVoices()
  const lang = (navigator.language || 'en').slice(0, 2)
  return voices.find((v) => v.localService && v.lang.startsWith(lang))
    ?? voices.find((v) => v.localService)
}

function useSpeech(text: string) {
  const supported = typeof window !== 'undefined' && 'speechSynthesis' in window
  const [speaking, setSpeaking] = useState(false)
  const utter = useRef<SpeechSynthesisUtterance | null>(null)

  // Leaving the chat stops this answer's reading.
  useEffect(() => () => {
    if (utter.current) window.speechSynthesis?.cancel()
  }, [])

  function toggle() {
    if (!supported) return
    const synth = window.speechSynthesis
    if (speaking) {
      synth.cancel()
      setSpeaking(false)
      return
    }
    synth.cancel()                                   // only one answer reads at a time
    const u = new SpeechSynthesisUtterance(text)
    const voice = pickVoice()
    if (voice) u.voice = voice
    u.onend = () => { utter.current = null; setSpeaking(false) }
    u.onerror = () => { utter.current = null; setSpeaking(false) }
    utter.current = u
    setSpeaking(true)
    synth.speak(u)
  }
  return { supported, speaking, toggle }
}

export function ActionBar({ view, saved, checking, onToggleCheck }: {
  view: AnswerView
  saved?: Saved
  checking: boolean
  onToggleCheck: () => void
}) {
  const { rating, rate, busy } = useRating(saved)
  const speech = useSpeech(answerText(view))
  const [copied, setCopied] = useState(false)

  async function copy() {
    try {
      await writeClipboard(copyText(view))
      setCopied(true)
      window.setTimeout(() => setCopied(false), 2000)
    } catch {
      toast.error('The answer could not be copied.')
    }
  }

  function download() {
    const blob = new Blob([markdown(view)], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = fileName(view)
    a.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  return (
    <div role="toolbar" aria-label="Answer actions" className="-ml-2 flex flex-wrap items-center gap-0.5">
      {saved && (
        <>
          <Action label="Good answer" pressed={rating === 'up'} disabled={busy} onClick={() => void rate('up')}>
            <ThumbsUp aria-hidden className={cn(rating === 'up' && 'fill-current')} />
          </Action>
          <Action label="Bad answer" pressed={rating === 'down'} disabled={busy} onClick={() => void rate('down')}>
            <ThumbsDown aria-hidden className={cn(rating === 'down' && 'fill-current')} />
          </Action>
        </>
      )}
      <Action label="Double-check: show how each sentence was checked" pressed={checking} onClick={onToggleCheck}>
        <ListChecks aria-hidden />
      </Action>
      <Action label={copied ? 'Copied' : 'Copy the answer'} onClick={() => void copy()}>
        {copied ? <Check aria-hidden /> : <Copy aria-hidden />}
      </Action>
      {speech.supported && (
        <Action label={speech.speaking ? 'Stop reading aloud' : 'Listen'} pressed={speech.speaking} onClick={speech.toggle}>
          {speech.speaking ? <Square aria-hidden className="fill-current size-3.5!" /> : <Volume2 aria-hidden />}
        </Action>
      )}
      <Action label="Download as Markdown" onClick={download}>
        <Download aria-hidden />
      </Action>
      <span className="sr-only" aria-live="polite">{copied ? 'Answer copied' : ''}</span>
    </div>
  )
}
