/**
 * Task 4.14: the message box. Enter sends, Shift+Enter starts a new line.
 * The server accepts at most 2000 characters (MAX_MESSAGE_CHARS); a counter
 * appears near the limit. While an answer is coming, the button becomes Stop.
 *
 * Task 4.19a: a floating, rounded dock (as in chatbot interfaces) with a gradient ring when
 * focused, and a microphone for voice input where the browser supports it (use-voice.ts).
 */
import { ArrowUp, Mic, Square } from 'lucide-react'
import { forwardRef } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'

import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'
import { useVoice } from './use-voice'

export const MAX_CHARS = 2000
const WARN_AT = 1800

interface Props {
  value: string
  onChange: (value: string) => void
  onSend: (text: string) => void
  busy?: boolean
  onStop?: () => void
  disabled?: boolean
  /** Sending is not possible now (for example no model can answer), but typing still is. */
  blocked?: boolean
  placeholder?: string
  autoFocus?: boolean
}

export const Composer = forwardRef<HTMLTextAreaElement, Props>(function Composer(
  { value, onChange, onSend, busy = false, onStop, disabled = false, blocked = false,
    placeholder = 'Describe your application or ask about a weakness...', autoFocus }, ref,
) {
  const text = value.trim()
  const tooLong = value.length > MAX_CHARS
  const canSend = !busy && !disabled && !blocked && text.length > 0 && !tooLong

  function submit(e?: FormEvent) {
    e?.preventDefault()
    if (canSend) onSend(text)
  }

  const voice = useVoice(value, onChange)

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    // isComposing: Enter that confirms an input-method word must not send.
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      submit()
    }
  }

  return (
    <form onSubmit={submit}
          className="bg-card relative rounded-[28px] border-[1.5px] shadow-lg shadow-black/5 transition-shadow focus-within:ring-brand focus-within:shadow-xl dark:shadow-black/30">
      <label htmlFor="composer" className="sr-only">Message</label>
      <Textarea
        ref={ref}
        id="composer"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={onKeyDown}
        placeholder={placeholder}
        disabled={disabled}
        rows={2}
        autoFocus={autoFocus}
        aria-describedby="composer-help"
        aria-invalid={tooLong || undefined}
        className="max-h-60 min-h-14 resize-none border-0 bg-transparent! px-5 pt-4 shadow-none focus-visible:ring-0"
      />
      <div className="flex items-center justify-between gap-2 px-3 pb-2.5 pl-5">
        <p id="composer-help" aria-live="polite"
           className={tooLong || voice.error ? 'text-destructive text-xs' : 'text-muted-foreground text-xs'}>
          {value.length >= WARN_AT
            ? `${value.length} of ${MAX_CHARS} characters${tooLong ? ': please shorten your message' : ''}`
            : voice.error
              ? voice.error
              : voice.listening
                ? 'Listening... your browser may send the audio to its speech service.'
                : 'Enter to send, Shift+Enter for a new line'}
        </p>
        <div className="flex shrink-0 items-center gap-1">
          {voice.supported && !busy && (
            <Button type="button" size="icon" variant="ghost" disabled={disabled}
                    aria-pressed={voice.listening}
                    aria-label={voice.listening ? 'Stop voice input' : 'Voice input'}
                    onClick={voice.listening ? voice.stop : voice.start}
                    className={cn('rounded-full', voice.listening && 'thinking-glow text-primary')}>
              <Mic aria-hidden className={cn(voice.listening && 'animate-pulse')} />
            </Button>
          )}
          {busy ? (
            <Button type="button" size="icon" variant="secondary" onClick={onStop}
                    aria-label="Stop waiting for the answer" className="rounded-full">
              <Square className="size-3.5 fill-current" aria-hidden />
            </Button>
          ) : (
            <Button type="submit" size="icon" disabled={!canSend} aria-label="Send message" className="rounded-full">
              <ArrowUp aria-hidden />
            </Button>
          )}
        </div>
      </div>
    </form>
  )
})
