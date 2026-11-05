/**
 * Task 4.15: the checked explanation, sentence by sentence.
 *
 *   - Each sentence carries numbered markers for the sources it cites
 *     ([1] links to source 1 in the list below).
 *   - Pointing at a sentence lights up the rules behind it (highlight.tsx).
 *   - A new answer is revealed with the typing effect (use-reveal.ts). Screen
 *     readers get the whole text at once, not letter by letter.
 */
import type { Sentence, Source } from '@/api'
import { cn } from '@/lib/utils'
import { useHighlight } from './highlight-context'
import { sourceNumbers } from './markers'
import { useReveal } from './use-reveal'

export function Summary({ sentences, sources, anchor, animate, onRevealed }: {
  sentences: Sentence[]
  sources: Source[]
  anchor: (n: number) => string
  animate: boolean
  onRevealed?: () => void
}) {
  const { active, setActive } = useHighlight()
  const texts = sentences.map((s) => s.text)
  const total = texts.reduce((n, t) => n + t.length, 0)
  const reveal = useReveal(total, animate, onRevealed)

  // How many characters of each sentence are visible so far.
  const visible: number[] = []
  for (let i = 0, start = 0; i < texts.length; start += texts[i]!.length, i += 1) {
    visible.push(Math.max(0, Math.min(texts[i]!.length, reveal.shown - start)))
  }

  return (
    <div>
      {!reveal.done && <p className="sr-only">{texts.join(' ')}</p>}
      <p aria-hidden={!reveal.done || undefined} className="leading-7">
        {sentences.map((s, i) => {
          const n = visible[i] ?? 0
          if (n === 0) return null
          const full = n === s.text.length
          const lit = s.rules.some((r) => active.includes(r))
          // Task 4.19: while typing, this paragraph is aria-hidden (screen readers get the full text
          // above), so nothing in it may be focusable: no links or focusable sentences until done.
          const markers = reveal.done ? sourceNumbers(sources, i + 1) : []
          const interactive = reveal.done && s.rules.length > 0
          return (
            <span key={i}>
              <span
                data-sentence={i + 1}
                data-highlighted={lit || undefined}
                tabIndex={interactive ? 0 : undefined}
                title={interactive ? `Rules: ${s.rules.join(', ')}` : undefined}
                onMouseEnter={interactive ? () => setActive(s.rules) : undefined}
                onMouseLeave={interactive ? () => setActive([]) : undefined}
                onFocus={interactive ? () => setActive(s.rules) : undefined}
                onBlur={interactive ? () => setActive([]) : undefined}
                className={cn('rounded-sm transition-colors outline-none focus-visible:ring-2',
                  lit && 'bg-yellow-200 text-black dark:bg-yellow-400/80')}
              >
                {full ? s.text : s.text.slice(0, n)}
              </span>
              {markers.map((m) => (
                <sup key={m} className="ml-0.5">
                  <a href={`#${anchor(m)}`} className="text-primary text-xs font-medium hover:underline"
                     aria-label={`Source ${m}`}>
                    [{m}]
                  </a>
                </sup>
              ))}
              {full && i < sentences.length - 1 ? ' ' : ''}
            </span>
          )
        })}
      </p>
      {!reveal.done && (
        <button type="button" onClick={reveal.skip}
                className="text-muted-foreground mt-1 text-xs underline">
          Show the whole answer
        </button>
      )}
    </div>
  )
}
