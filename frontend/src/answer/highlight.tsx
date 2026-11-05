/**
 * Task 4.15: sentence-to-rule highlight.
 *
 * Every sentence lists the rule IDs behind the facts it cites (view.answer.
 * sentences[i].rules). Pointing at (or focusing) a sentence lights up those
 * rules wherever they appear in the card; pointing at a rule lights up the
 * sentences that rest on it. So the reader can see which rule supports which
 * claim.
 */
import { useState } from 'react'
import type { ReactNode } from 'react'

import { cn } from '@/lib/utils'
import { HighlightContext, useHighlight } from './highlight-context'

export function HighlightProvider({ children }: { children: ReactNode }) {
  const [active, setActive] = useState<string[]>([])
  return <HighlightContext.Provider value={{ active, setActive }}>{children}</HighlightContext.Provider>
}

export function RuleChip({ id, className }: { id: string; className?: string }) {
  const { active, setActive } = useHighlight()
  const on = active.includes(id)
  return (
    <button
      type="button"
      data-rule={id}
      data-highlighted={on || undefined}
      aria-label={`Rule ${id}: highlight the sentences that rest on it`}
      onMouseEnter={() => setActive([id])}
      onMouseLeave={() => setActive([])}
      onFocus={() => setActive([id])}
      onBlur={() => setActive([])}
      className={cn(
        'rounded border px-1.5 py-0.5 font-mono text-xs transition-colors',
        on ? 'border-yellow-500 bg-yellow-200 text-black dark:bg-yellow-400' : 'bg-muted hover:bg-accent',
        className,
      )}
    >
      {id}
    </button>
  )
}
