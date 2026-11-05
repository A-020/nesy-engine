/**
 * Task 4.14: the message box. Enter sends, Shift+Enter starts a new line.
 * The server accepts at most 2000 characters (MAX_MESSAGE_CHARS); a counter
 * appears near the limit. While an answer is coming, the button becomes Stop.
 */
import { ArrowUp, Square } from 'lucide-react'
import { forwardRef } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'

import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'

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

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    // isComposing: Enter that confirms an input-method word must not send.
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      submit()
    }
  }

  return (
    <form onSubmit={submit} className="bg-background relative rounded-xl border shadow-sm focus-within:ring-2 focus-within:ring-ring/40">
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
        className="max-h-60 min-h-16 resize-none border-0 pr-14 shadow-none focus-visible:ring-0"
      />
      <div className="flex items-center justify-between gap-2 px-3 pb-2">
        <p id="composer-help" className={tooLong ? 'text-destructive text-xs' : 'text-muted-foreground text-xs'}>
          {value.length >= WARN_AT
            ? `${value.length} of ${MAX_CHARS} characters${tooLong ? ': please shorten your message' : ''}`
            : 'Enter to send, Shift+Enter for a new line'}
        </p>
        {busy ? (
          <Button type="button" size="icon" variant="secondary" onClick={onStop} aria-label="Stop waiting for the answer">
            <Square className="size-3.5 fill-current" aria-hidden />
          </Button>
        ) : (
          <Button type="submit" size="icon" disabled={!canSend} aria-label="Send message">
            <ArrowUp aria-hidden />
          </Button>
        )}
      </div>
    </form>
  )
})
