/**
 * Task 4.19c: a friendlier card for a question outside the system's scope. The service's own
 * message (language/service.py OUT_OF_SCOPE_MESSAGE) lists what the system answers, with an
 * example of each. Here that is shown as a short heading, one sentence and the three kinds of
 * question as cards; choosing one puts the example into the message box. The full message is
 * kept under "Show the full message".
 */
import { Compass } from 'lucide-react'

import { useComposerFill } from '@/chat/composer-fill'
import { EXAMPLES } from '@/chats/examples'

const KIND_HINT: Record<(typeof EXAMPLES)[number]['kind'], string> = {
  Assess: 'Describe your application’s weaknesses',
  Verify: 'Ask whether an OWASP category, MITRE technique or tactic applies',
  Describe: 'Ask about a category, CWE, technique or tactic',
}

export function OutOfScope({ message }: { message: string }) {
  const fill = useComposerFill()
  return (
    <section role="note" aria-labelledby="oos-title"
             className="bg-card/90 space-y-4 rounded-3xl border p-5 shadow-sm sm:p-6">
      <div className="flex items-start gap-3">
        <span aria-hidden className="bg-primary/10 text-primary flex size-9 shrink-0 items-center justify-center rounded-full">
          <Compass className="size-5" />
        </span>
        <div className="space-y-1">
          <h3 id="oos-title" className="font-semibold">That is outside what I can check</h3>
          <p className="text-muted-foreground text-sm">
            I answer questions about web application security. Try one of these:
          </p>
        </div>
      </div>
      <ul className="grid gap-2 sm:grid-cols-3" aria-label="Questions I can answer">
        {EXAMPLES.map((e) => {
          const body = (
            <>
              {/* Explicit spaces and words between the blocks, so a screen reader hears sentences
                  ("Verify: Ask whether ... applies. Example: ...") and not one run-on word. */}
              <span className="text-muted-foreground block text-xs font-medium tracking-wide uppercase">
                {e.kind}<span className="sr-only">:</span>
              </span>{' '}
              <span className="text-muted-foreground mt-0.5 block text-xs">{KIND_HINT[e.kind]}<span className="sr-only">.</span></span>{' '}
              <span className="mt-2 block text-sm"><span className="sr-only">Example: </span>&ldquo;{e.text}&rdquo;</span>
            </>
          )
          return (
            <li key={e.kind}>
              {fill ? (
                <button type="button" onClick={() => fill(e.text)}
                        className="hover:bg-accent focus-visible:ring-ring/50 h-full w-full rounded-2xl border p-3 text-left transition-colors outline-none focus-visible:ring-[3px]">
                  {body}
                  <span className="sr-only"> (put this example in the message box)</span>
                </button>
              ) : (
                <div className="h-full rounded-2xl border p-3">{body}</div>
              )}
            </li>
          )
        })}
      </ul>
      <details className="text-sm">
        <summary className="text-muted-foreground cursor-pointer text-xs">Show the full message</summary>
        <p className="text-muted-foreground mt-2 whitespace-pre-line">{message}</p>
      </details>
    </section>
  )
}
