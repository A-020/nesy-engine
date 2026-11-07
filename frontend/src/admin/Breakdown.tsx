/**
 * Task 4.18: one breakdown of the runs (by mode, intent, status, model or
 * wording source) as ranked horizontal bars.
 *
 * Form (dataviz guidance): comparing the parts of one whole, so ranked bars,
 * largest first, ONE hue (--viz-1, validated for light and dark), bars on one
 * baseline, at most 12px thick with a 4px rounded end. One series, so no
 * legend; every figure is printed in text colour beside its bar, never in the
 * bar colour. Hovering or focusing a row shows its tooltip; the same numbers
 * are in a table view.
 */
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import type { Part } from './labels'

const runs = (n: number) => `${n} run${n === 1 ? '' : 's'}`
const pct = (v: number, total: number) => (total ? `${Math.round((v / total) * 100)}%` : '0%')

export function Breakdown({ title, parts, empty = 'No runs yet.' }: { title: string; parts: Part[]; empty?: string }) {
  const total = parts.reduce((s, p) => s + p.value, 0)
  const max = Math.max(1, ...parts.map((p) => p.value))
  return (
    <section aria-label={title} className="space-y-2">
      <h3 className="text-sm font-medium">{title}</h3>
      {parts.length === 0 ? (
        <p className="text-muted-foreground text-sm">{empty}</p>
      ) : (
        <ul className="space-y-1.5">
          {parts.map((p) => (
            <li key={p.key}>
              <Tooltip>
                <TooltipTrigger asChild>
                  <div tabIndex={0} aria-label={`${p.label}: ${runs(p.value)}, ${pct(p.value, total)} of ${total}`}
                       className="hover:bg-muted/60 focus-visible:ring-ring/50 grid grid-cols-[minmax(6rem,10rem)_1fr_5.5rem] items-center gap-2 rounded px-1 py-0.5 text-sm outline-none focus-visible:ring-2">
                    <span className="truncate">{p.label}</span>
                    <span aria-hidden className="h-3">
                      <span data-bar className="block h-3 rounded-r-[4px]"
                            style={{ width: `${(p.value / max) * 100}%`, minWidth: p.value ? 2 : 0, background: 'var(--viz-1)' }} />
                    </span>
                    <span className="text-muted-foreground text-right tabular-nums">
                      {p.value} <span className="text-xs">({pct(p.value, total)})</span>
                    </span>
                  </div>
                </TooltipTrigger>
                <TooltipContent>{p.label}: {runs(p.value)} ({pct(p.value, total)} of {total})</TooltipContent>
              </Tooltip>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
