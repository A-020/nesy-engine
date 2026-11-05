/** Task 4.15: describe results: the knowledge base entry the answer is about. */
import type { Lookup as LookupT } from '@/api'
import { RuleChip } from './highlight'

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <>
      <dt className="text-muted-foreground">{label}</dt>
      <dd>{children}</dd>
    </>
  )
}

const list = (items: { id: string; name: string }[]) => items.map((x) => `${x.id} ${x.name}`).join(', ')

export function Lookup({ lookup }: { lookup: LookupT }) {
  const d = lookup.data ?? {}
  const r = lookup.resolved
  if (!r) return <p className="text-sm">This topic is not in the knowledge base.</p>
  const cat = d.category
  const tech = d.technique
  const tac = d.tactic
  const range = Array.isArray(cat?.cvss_range) ? cat.cvss_range.join(' to ') : cat?.cvss_range
  return (
    <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[9rem_1fr]">
      <Row label="Topic">{r.id} {r.name}</Row>
      {d.cwe && <Row label="Weakness">{d.cwe.id} {d.cwe.name} (maps to {d.cwe.categories.join(', ')})</Row>}
      {cat && (
        <>
          {cat.severity && <Row label="Severity">{cat.severity}{range ? `, CVSS ${range}` : ''}</Row>}
          {cat.cwes.length > 0 && <Row label="CWEs">{cat.cwes.join(', ')}</Row>}
          {cat.rules.length > 0 && (
            <Row label="Detection rules">
              <span className="flex flex-wrap gap-1">{cat.rules.map((x) => <RuleChip key={x} id={x} />)}</span>
            </Row>
          )}
          {cat.indicators.length > 0 && <Row label="Signs it looks for">{cat.indicators.join(', ')}</Row>}
          {cat.techniques.length > 0 && <Row label="Techniques">{list(cat.techniques)}</Row>}
          {cat.mitigations.length > 0 && <Row label="Mitigations">{cat.mitigations.join('; ')}</Row>}
        </>
      )}
      {tech && (
        <>
          {tech.parent && <Row label="Sub-technique of">{tech.parent.id} {tech.parent.name}</Row>}
          {tech.tactics.length > 0 && <Row label="Tactics">{tech.tactics.join(', ')}</Row>}
          {tech.categories.length > 0 && <Row label="Exploits">{list(tech.categories)}</Row>}
          {tech.mitigations.length > 0 && <Row label="Mitigations">{list(tech.mitigations)}</Row>}
        </>
      )}
      {tac && (
        <>
          {tac.techniques.length > 0 && <Row label="Techniques">{list(tac.techniques)}</Row>}
          {tac.categories.length > 0 && <Row label="Categories">{list(tac.categories)}</Row>}
        </>
      )}
    </dl>
  )
}
