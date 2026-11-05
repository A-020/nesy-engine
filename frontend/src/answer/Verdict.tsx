/** Task 4.15: verify results (backward chaining): the verdict, the rules and what is missing. */
import { Check, X } from 'lucide-react'

import type { Verdict as VerdictT } from '@/api'
import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'
import { RuleChip } from './highlight'

const TYPE: Record<string, string> = {
  vulnerability: 'OWASP category', technique: 'MITRE technique', tactic: 'MITRE tactic',
}

// Proven means the weakness applies (red). Not proven is neutral, not green: it only means the
// evidence given does not prove it, not that the application is safe.
export function Verdict({ verdict }: { verdict: VerdictT }) {
  if (verdict.type === 'unknown') {
    return <p className="text-sm">&ldquo;{verdict.goal}&rdquo; is not an OWASP category, MITRE technique or tactic in the knowledge base.</p>
  }
  const c = verdict.closest
  return (
    <div className="space-y-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <Badge className={cn('border-transparent', verdict.proven ? 'bg-red-600 text-white' : 'bg-secondary text-secondary-foreground')}>
          {verdict.proven ? 'Proven' : 'Not proven'}
        </Badge>
        <span className="font-semibold">{verdict.name ? `${verdict.goal} ${verdict.name}` : verdict.goal}</span>
        {verdict.type && <span className="text-muted-foreground">{TYPE[verdict.type] ?? verdict.type}</span>}
      </div>

      {verdict.rules.length > 0 && (
        <table className="w-full text-left">
          <caption className="text-muted-foreground mb-1 text-left text-xs">Detection rules checked (backward chaining)</caption>
          <thead className="text-muted-foreground text-xs">
            <tr><th scope="col" className="py-1">Rule</th><th scope="col">Met</th><th scope="col">Still needs</th></tr>
          </thead>
          <tbody>
            {verdict.rules.map((r) => (
              <tr key={r.rule_id} className="border-t">
                <td className="py-1"><RuleChip id={r.rule_id} /></td>
                <td>
                  <span className="inline-flex items-center gap-1">
                    {r.satisfied ? <Check aria-hidden className="size-4 text-emerald-600" /> : <X aria-hidden className="text-muted-foreground size-4" />}
                    {r.progress}<span className="sr-only">{r.satisfied ? ', satisfied' : ', not satisfied'}</span>
                  </span>
                </td>
                <td>{r.missing.join(', ') || '-'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {!verdict.proven && c && (
        <p>
          {c.no_evidence
            ? <>Any one of these would prove it: <strong>{c.any_of.join(', ')}</strong>.</>
            : <>Closest rule <RuleChip id={c.rule_id} /> ({c.progress} met) still needs: <strong>{c.missing.join(', ')}</strong>.</>}
        </p>
      )}

      {verdict.supported_by.length > 0 && (
        <div>
          <p className="font-medium">{verdict.proven ? 'Supported by' : 'Would need one of'}</p>
          <ul className="mt-1 flex flex-wrap gap-1">
            {verdict.supported_by.map((s) => (
              <li key={s.goal} className={cn('rounded border px-2 py-0.5 text-xs', s.proven && 'border-red-500')}>
                {s.goal}{s.name ? ` ${s.name}` : ''}{s.proven ? ' (proven)' : ''}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
