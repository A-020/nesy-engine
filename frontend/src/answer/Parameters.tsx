/**
 * Task 4.15: what the system understood from the question: the knowledge
 * base indicators it reasoned over, how each phrase was matched, and the
 * phrases it did not recognise.
 */
import type { Context, Parameters as ParametersT } from '@/api'
import { percent } from './format'
import { More } from './Findings'

const METHOD: Record<string, string> = {
  EXACT: 'exact match', SYNONYM: 'synonym', FUZZY: 'close match', UNMATCHED: 'not recognised',
}

export function ContextChips({ context }: { context: Context | null }) {
  if (!context || !context.combined.length) return null
  const added = new Set(context.added)
  return (
    <div className="flex flex-wrap items-center gap-1 text-xs" aria-label="Reasoning over">
      <span className="text-muted-foreground mr-1 font-medium">Reasoning over</span>
      {context.combined.map((i) => (
        <span key={i} className="bg-muted rounded-full border px-2 py-0.5">
          {i}{added.has(i) && context.carried.length > 0 ? <span className="text-primary"> (new)</span> : ''}
        </span>
      ))}
    </div>
  )
}

export function Parameters({ parameters }: { parameters: ParametersT }) {
  const { indicators, unmatched, normalisation, parser_trace } = parameters
  return (
    <div className="space-y-3 text-sm">
      <div>
        <p className="font-medium">Indicators the engine used</p>
        {indicators.length ? (
          <ul className="mt-1 flex flex-wrap gap-1">
            {indicators.map((i) => <li key={i} className="bg-muted rounded-full border px-2 py-0.5 text-xs">{i}</li>)}
          </ul>
        ) : <p className="text-muted-foreground">None.</p>}
      </div>

      {unmatched.length > 0 && (
        <div>
          <p className="font-medium">Not recognised by the knowledge base</p>
          <p className="text-muted-foreground">{unmatched.map((u) => `"${u}"`).join(', ')}. These were not used.</p>
        </div>
      )}

      {normalisation.length > 0 && (
        <table className="w-full text-left">
          <caption className="text-muted-foreground mb-1 text-left text-xs">How each phrase was matched</caption>
          <thead className="text-muted-foreground text-xs">
            <tr><th scope="col" className="py-1">Your words</th><th scope="col">Knowledge base term</th><th scope="col">Match</th></tr>
          </thead>
          <tbody>
            {normalisation.map((n, i) => (
              <tr key={`${n.raw}-${i}`} className="border-t">
                <td className="py-1">{n.raw}</td>
                <td>{n.canonical ?? '-'}</td>
                <td>{METHOD[n.method] ?? n.method}{n.method === 'FUZZY' ? ` (${percent(n.score)})` : ''}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {parser_trace.length > 0 && (
        <More label="Parser decisions">
          <ul className="space-y-1">
            {parser_trace.map((t, i) => (
              <li key={i}>
                &ldquo;{t.raw}&rdquo; {t.action}{t.output?.length ? `: ${t.output.join(', ')}` : ''}
                {t.note ? <span className="text-muted-foreground"> ({t.note})</span> : null}
              </li>
            ))}
          </ul>
        </More>
      )}
    </div>
  )
}
