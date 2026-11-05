/**
 * Task 4.15: assess results, structured from the engine payload (not from the
 * explanation text): each finding with its severity, the rules that detected
 * it, the evidence, the OWASP mitigations, the attack path with MITRE
 * mitigations, and related CVEs.
 */
import { ChevronRight } from 'lucide-react'

import type { AnswerView, AttackChain, Finding, Level } from '@/api'
import { Badge } from '@/components/ui/badge'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { cn } from '@/lib/utils'
import { LEVEL_CLASS, levelLabel, safeHref, score, techniqueNames } from './format'
import { RuleChip } from './highlight'

export function LevelBadge({ level, value }: { level: Level | null; value?: number | null }) {
  if (!level) return null
  return (
    <Badge className={cn('border-transparent', LEVEL_CLASS[level])}>
      {levelLabel(level)}{value !== undefined && value !== null ? ` ${score(value)}` : ''}
    </Badge>
  )
}

function More({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <Collapsible>
      <CollapsibleTrigger className="group text-muted-foreground hover:text-foreground flex items-center gap-1 text-sm font-medium">
        <ChevronRight aria-hidden className="size-4 transition-transform group-data-[state=open]:rotate-90" />
        {label}
      </CollapsibleTrigger>
      <CollapsibleContent className="pt-2 pl-5">{children}</CollapsibleContent>
    </Collapsible>
  )
}

function AttackPath({ chain, view }: { chain: AttackChain; view: AnswerView }) {
  const names = techniqueNames(view)
  const mitigations = view.techniques.filter((t) => chain.steps.some((s) => s.techniques.includes(t.id)))
    .filter((t) => t.mitigations.length > 0)
  return (
    <div className="space-y-2">
      <ol aria-label="Attack path" className="flex flex-wrap items-start gap-1 text-sm">
        {chain.steps.map((step, i) => (
          <li key={`${step.tactic}-${i}`} className="flex items-start gap-1">
            {i > 0 && <ChevronRight aria-hidden className="text-muted-foreground mt-1 size-4" />}
            <div className="bg-muted/50 rounded-md border px-2 py-1">
              <p className="font-medium">{step.tactic_name}</p>
              <p className="text-muted-foreground text-xs">
                {step.techniques.map((t) => `${t} ${names.get(t) ?? ''}`.trim()).join(', ')}
              </p>
            </div>
          </li>
        ))}
      </ol>
      {mitigations.length > 0 && (
        <More label={`MITRE mitigations (${mitigations.reduce((n, t) => n + t.mitigations.length, 0)})`}>
          <ul className="space-y-1 text-sm">
            {mitigations.map((t) => (
              <li key={t.id}>
                <span className="font-medium">{t.id} {t.name}:</span>{' '}
                {t.mitigations.map((m) => `${m.id} ${m.name}`).join(', ')}
              </li>
            ))}
          </ul>
        </More>
      )}
    </div>
  )
}

function Cves({ finding }: { finding: Finding }) {
  const { items, total, shown } = finding.cves
  if (!items.length) return null
  return (
    <More label={`Related CVEs (${shown} of ${total})`}>
      <ul className="space-y-2 text-sm">
        {items.map((c) => {
          const href = safeHref(c.url)
          return (
            <li key={c.id}>
              {href ? (
                <a href={href} target="_blank" rel="noopener noreferrer" className="font-medium hover:underline">{c.id}</a>
              ) : <span className="font-medium">{c.id}</span>}
              <span className="text-muted-foreground">
                {' '}CVSS {score(c.cvss_score)}{c.severity ? ` ${levelLabel(c.severity as Level)}` : ''}
                {c.published ? `, published ${c.published}` : ''}{c.cwe.length ? `, ${c.cwe.join(', ')}` : ''}
              </span>
              {c.description && <p className="text-muted-foreground text-xs">{c.description}</p>}
            </li>
          )
        })}
      </ul>
    </More>
  )
}

export function Findings({ view }: { view: AnswerView }) {
  if (!view.findings.length) {
    return <p className="text-muted-foreground text-sm">No vulnerability was identified from the description.</p>
  }
  return (
    <ul className="space-y-4">
      {view.findings.map((f) => {
        const source = view.sources.find((s) => s.id === f.id)
        const href = safeHref(source?.url)
        const chain = view.attack_chains.find((c) => c.vulnerability === f.id)
        return (
          <li key={f.id} className="space-y-2 rounded-lg border p-3">
            <div className="flex flex-wrap items-center gap-2">
              <h4 className="font-semibold">
                {href ? <a href={href} target="_blank" rel="noopener noreferrer" className="hover:underline">{f.id} {f.name}</a>
                      : `${f.id} ${f.name ?? ''}`}
              </h4>
              <LevelBadge level={f.severity} value={f.score} />
              {f.confidence && <span className="text-muted-foreground text-xs">{levelLabel(f.confidence as Level)} confidence</span>}
            </div>
            <dl className="grid gap-1 text-sm sm:grid-cols-[8rem_1fr]">
              <dt className="text-muted-foreground">Detected by</dt>
              <dd className="flex flex-wrap gap-1">{f.detected_by.map((r) => <RuleChip key={r} id={r} />)}</dd>
              <dt className="text-muted-foreground">Evidence</dt>
              <dd>{f.matched_indicators.join(', ')}</dd>
            </dl>
            {f.mitigations.length > 0 && (
              <div>
                <p className="text-sm font-medium">How to fix it (OWASP)</p>
                <ul className="ml-5 list-disc text-sm">
                  {f.mitigations.map((m) => <li key={m}>{m}</li>)}
                </ul>
              </div>
            )}
            {chain && chain.steps.length > 0 && (
              <div className="space-y-1">
                <p className="text-sm font-medium">How an attacker could use it (MITRE ATT&amp;CK)</p>
                <AttackPath chain={chain} view={view} />
              </div>
            )}
            <Cves finding={f} />
          </li>
        )
      })}
    </ul>
  )
}

export { More }
