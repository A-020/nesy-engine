/**
 * Task 4.15: the checked explanation, sentence by sentence.
 *
 *   - Each sentence carries numbered markers for the sources it cites
 *     ([1] links to source 1 in the list below).
 *   - Pointing at a sentence lights up the rules behind it (highlight.tsx).
 *   - A new answer is revealed with the typing effect (use-reveal.ts). Screen
 *     readers get the whole text at once, not letter by letter.
 *   - Task 4.19a: the double-check view colours each sentence by how the checker accepted
 *     it (actions.ts checkOf), with a legend and the same words for screen readers, so the
 *     colour is never the only signal.
 */
import type { Sentence, Source } from '@/api'
import { cn } from '@/lib/utils'
import { CHECK_LABEL, checkOf } from './actions'
import type { CheckKind } from './actions'
import { useHighlight } from './highlight-context'
import { sourceNumbers } from './markers'
import { useReveal } from './use-reveal'

const CHECK_STYLE: Record<CheckKind, string> = {
  checked: 'bg-emerald-100 text-emerald-950 decoration-emerald-600 dark:bg-emerald-400/20 dark:text-emerald-50 dark:decoration-emerald-400',
  engine: 'bg-sky-100 text-sky-950 decoration-sky-600 dark:bg-sky-400/20 dark:text-sky-50 dark:decoration-sky-400',
  uncited: 'bg-amber-100 text-amber-950 decoration-amber-600 dark:bg-amber-400/20 dark:text-amber-50 dark:decoration-amber-400',
}

/** The legend's solid dots (decoration only; each line also says what it means). */
const CHECK_DOT: Record<CheckKind, string> = {
  checked: 'bg-emerald-500', engine: 'bg-sky-500', uncited: 'bg-amber-500',
}

export function CheckLegend({ sentences }: { sentences: Sentence[] }) {
  const counts = sentences.reduce<Record<CheckKind, number>>((n, s) => ({ ...n, [checkOf(s)]: n[checkOf(s)] + 1 }),
    { checked: 0, engine: 0, uncited: 0 })
  return (
    <ul aria-label="How the sentences were checked" className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
      {(Object.keys(CHECK_LABEL) as CheckKind[]).filter((k) => counts[k] > 0).map((k) => (
        <li key={k} className="flex items-center gap-1.5">
          <span aria-hidden className={cn('inline-block size-2.5 rounded-full', CHECK_DOT[k])} />
          {CHECK_LABEL[k]}: {counts[k]}
        </li>
      ))}
    </ul>
  )
}

export function Summary({ sentences, sources, anchor, animate, onRevealed, checking = false }: {
  checking?: boolean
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
          const check = checking && reveal.done ? checkOf(s) : null
          return (
            <span key={i}>
              <span
                data-sentence={i + 1}
                data-highlighted={lit || undefined}
                tabIndex={interactive ? 0 : undefined}
                data-check={check ?? undefined}
                title={[check && CHECK_LABEL[check], interactive && `Rules: ${s.rules.join(', ')}`].filter(Boolean).join('. ') || undefined}
                onMouseEnter={interactive ? () => setActive(s.rules) : undefined}
                onMouseLeave={interactive ? () => setActive([]) : undefined}
                onFocus={interactive ? () => setActive(s.rules) : undefined}
                onBlur={interactive ? () => setActive([]) : undefined}
                className={cn('rounded-sm transition-colors outline-none focus-visible:ring-2',
                  check && cn('underline decoration-2 underline-offset-4', CHECK_STYLE[check]),
                  lit && 'bg-yellow-200 text-black dark:bg-yellow-400/80')}
              >
                {full ? s.text : s.text.slice(0, n)}
                {check && <span className="sr-only"> ({CHECK_LABEL[check]})</span>}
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
