/**
 * Task 4.15: source cards (Task 4.7). Cited sources are numbered in the order
 * the backend gives (reading order); the summary's markers point here. Sources
 * the engine used but no sentence cites are listed separately.
 */
import { ExternalLink } from 'lucide-react'

import type { Source } from '@/api'
import { safeHref } from './format'

function SourceRow({ source, n, id }: { source: Source; n?: number; id?: string }) {
  const href = safeHref(source.url)
  return (
    <li id={id} className="flex scroll-mt-20 items-start gap-2 text-sm target:rounded target:bg-yellow-100 dark:target:bg-yellow-900/40">
      {n !== undefined && <span className="text-muted-foreground w-6 shrink-0 text-right tabular-nums">[{n}]</span>}
      <div className="min-w-0">
        {href ? (
          <a href={href} target="_blank" rel="noopener noreferrer" className="font-medium hover:underline">
            {source.id === source.title ? source.id : `${source.id} ${source.title}`}
            <ExternalLink aria-hidden className="ml-1 inline size-3" />
            <span className="sr-only"> (opens in a new tab)</span>
          </a>
        ) : (
          <span className="font-medium">{source.id} {source.title}</span>
        )}
        <span className="text-muted-foreground"> · {source.publisher}</span>
      </div>
    </li>
  )
}

export function Sources({ sources, anchor }: { sources: Source[]; anchor: (n: number) => string }) {
  if (!sources.length) return null
  const cited = sources.map((s, i) => ({ s, n: i + 1 })).filter((x) => x.s.cited)
  const other = sources.filter((s) => !s.cited)
  return (
    <section aria-label="Sources" className="space-y-3">
      {cited.length > 0 && (
        <div>
          <h3 className="mb-1 text-sm font-semibold">Sources</h3>
          <ol className="space-y-1">
            {cited.map(({ s, n }) => <SourceRow key={s.id} source={s} n={n} id={anchor(n)} />)}
          </ol>
        </div>
      )}
      {other.length > 0 && (
        <div>
          <h3 className="text-muted-foreground mb-1 text-sm font-semibold">Also used by the engine</h3>
          <ul className="space-y-1">
            {other.map((s) => <SourceRow key={s.id} source={s} />)}
          </ul>
        </div>
      )}
    </section>
  )
}
