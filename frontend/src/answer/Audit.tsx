/**
 * Task 4.15: the audit trail. Every step the engine took, which model did
 * which stage, the checker's results, timings, versions and the hashes that
 * identify this exact result and knowledge base.
 */
import type { Answer, Audit as AuditT } from '@/api'
import { percent, seconds } from './format'
import { RuleChip } from './highlight'

// The engine's own names (engine/explanation.py LEVEL_NAMES).
const LEVEL: Record<number, string> = {
  1: 'Detection', 2: 'Technique chaining', 3: 'Tactic chaining', 4: 'Mitigation and severity',
}

function short(hash: string | null): string {
  return hash ? `${hash.slice(0, 12)}...` : '-'
}

export function Audit({ audit, answer }: { audit: AuditT; answer: Answer | null }) {
  const m = answer?.metrics ?? {}
  const fired = Object.entries(audit.rules_fired)
  return (
    <div className="space-y-4 text-sm">
      {audit.trace.length > 0 && (
        <div>
          <p className="font-medium">
            {audit.kind === 'backward' ? 'Proof steps (backward chaining)' : 'Rule firings (forward chaining)'}
          </p>
          <ol className="mt-1 space-y-1">
            {audit.trace.map((t) => (
              <li key={t.step} className="flex gap-2">
                <span className="text-muted-foreground w-6 shrink-0 text-right tabular-nums">{t.step}.</span>
                <div className="min-w-0">
                  {/^[A-Z]\d{2}-/.test(t.rule_id) ? <RuleChip id={t.rule_id} /> : <span className="font-mono text-xs">{t.rule_id}</span>}
                  {t.level !== undefined && <span className="text-muted-foreground"> {LEVEL[t.level] ?? `Level ${t.level}`}</span>}
                  {t.explanation && <span> {t.explanation}</span>}
                  {!t.explanation && t.outcome && (
                    <span> {t.via} {t.items?.join(', ')}: {t.outcome}</span>
                  )}
                </div>
              </li>
            ))}
          </ol>
        </div>
      )}

      {fired.length > 0 && (
        <p><span className="font-medium">Rules fired:</span>{' '}
          {fired.map(([r, n]) => `${r}${n > 1 ? ` x${n}` : ''}`).join(', ')}
          {audit.rule_path ? <> <span className="text-muted-foreground">(path {audit.rule_path})</span></> : null}
        </p>
      )}

      <dl className="grid gap-x-4 gap-y-1 sm:grid-cols-[11rem_1fr]">
        {audit.route.map((r) => (
          <div key={r.stage} className="contents">
            <dt className="text-muted-foreground">{r.stage === 'parse' ? 'Understood by' : 'Worded by'}</dt>
            <dd>
              {r.used === 'engine' ? 'engine sentences' : `${r.used.toUpperCase()} (${r.model})`}
              {r.cached ? ', cached' : ''}
              {r.message ? <span className="text-muted-foreground"> {r.message}</span> : null}
            </dd>
          </div>
        ))}
        {answer && typeof m.model_sentences === 'number' && (
          <>
            <dt className="text-muted-foreground">Checker</dt>
            <dd>
              {m.accepted_sentences} of {m.model_sentences} model sentences accepted, coverage {percent(m.final_coverage)}
              {m.repaired_facts ? `, ${m.repaired_facts} facts added by the engine` : ''}
            </dd>
          </>
        )}
        {seconds(audit.timings_ms.total) && (
          <>
            <dt className="text-muted-foreground">Time</dt>
            <dd>
              {seconds(audit.timings_ms.total)}
              <span className="text-muted-foreground">
                {' '}(understand {seconds(audit.timings_ms.parse) ?? '-'}, reason {seconds(audit.timings_ms.engine) ?? '-'}, explain {seconds(audit.timings_ms.explain) ?? '-'})
              </span>
            </dd>
          </>
        )}
        <dt className="text-muted-foreground">Result hash</dt>
        <dd className="font-mono text-xs" title={audit.result_hash ?? ''}>{short(audit.result_hash)}</dd>
        {audit.kb_fingerprint && (
          <>
            <dt className="text-muted-foreground">Knowledge base</dt>
            <dd className="font-mono text-xs" title={audit.kb_fingerprint}>{short(audit.kb_fingerprint)}</dd>
          </>
        )}
        <dt className="text-muted-foreground">Versions</dt>
        <dd className="text-xs">{Object.entries(audit.versions).map(([k, v]) => `${k} ${v}`).join(', ')}</dd>
      </dl>
    </div>
  )
}
