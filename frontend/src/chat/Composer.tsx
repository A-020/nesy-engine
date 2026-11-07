/**
 * Task 4.14: the message box. Enter sends, Shift+Enter starts a new line.
 * The server accepts at most 2000 characters (MAX_MESSAGE_CHARS); a counter
 * appears near the limit. While an answer is coming, the button becomes Stop.
 *
 * Task 4.19b: one line that grows with the text (up to 10 lines), buttons inline, no visible
 * helper text (the keyboard hint is kept for screen readers). The counter and voice messages
 * appear only when they matter.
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

  const note = value.length >= WARN_AT
    ? `${value.length} of ${MAX_CHARS} characters${tooLong ? ': please shorten your message' : ''}`
    : voice.error ?? (voice.listening ? 'Listening... your browser may send the audio to its speech service.' : '')

  return (
    <div>
      <form onSubmit={submit}
            className="bg-card relative flex items-end gap-1 rounded-[26px] border-[1.5px] py-1.5 pr-1.5 pl-4 shadow-md shadow-black/5 transition-shadow focus-within:ring-brand dark:shadow-black/30">
        <label htmlFor="composer" className="sr-only">Message</label>
        <Textarea
          ref={ref}
          id="composer"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder={placeholder}
          disabled={disabled}
          rows={1}
          autoFocus={autoFocus}
          aria-describedby="composer-help"
          aria-invalid={tooLong || undefined}
          className="field-sizing-content max-h-60 min-h-9 flex-1 resize-none border-0 bg-transparent! px-0 py-2 shadow-none focus-visible:ring-0"
        />
        {voice.supported && !busy && (
          <Button type="button" size="icon" variant="ghost" disabled={disabled}
                  aria-pressed={voice.listening}
                  aria-label={voice.listening ? 'Stop voice input' : 'Voice input'}
                  onClick={voice.listening ? voice.stop : voice.start}
                  className={cn('shrink-0 rounded-full', voice.listening && 'thinking-glow text-primary')}>
            <Mic aria-hidden className={cn(voice.listening && 'animate-pulse')} />
          </Button>
        )}
        {busy ? (
          <Button type="button" size="icon" variant="secondary" onClick={onStop}
                  aria-label="Stop waiting for the answer" className="shrink-0 rounded-full">
            <Square className="size-3.5 fill-current" aria-hidden />
          </Button>
        ) : (
          <Button type="submit" size="icon" disabled={!canSend} aria-label="Send message" className="shrink-0 rounded-full">
            <ArrowUp aria-hidden />
          </Button>
        )}
      </form>
      <p id="composer-help" aria-live="polite"
         className={note ? cn('mt-1 px-4 text-xs', tooLong || voice.error ? 'text-destructive' : 'text-muted-foreground') : 'sr-only'}>
        {note || 'Enter to send, Shift+Enter for a new line'}
      </p>
    </div>
  )
})
