/** Task 4.17: the attack graph in words (node and link descriptions, the list view). */
import type { GraphEdge, GraphNode, NodeKind, NodeStatus, Relation } from '@/api'
import { levelLabel, score } from '@/answer/format'

export const KIND_NAME: Record<NodeKind, string> = {
  indicator: 'Indicator', rule: 'Detection rule', weakness: 'Weakness (CWE)',
  vulnerability: 'OWASP category', technique: 'MITRE technique', tactic: 'MITRE tactic',
}
export const STATUS_TEXT: Record<NodeStatus, string> = {
  matched: 'matched', unused: 'not used by any rule', fired: 'fired', detected: 'detected',
  present: 'given', missing: 'missing', satisfied: 'satisfied', unsatisfied: 'not satisfied',
  proven: 'proven', not_proven: 'not proven',
}
export const VERB: Record<Relation, string> = {
  triggers: 'is a condition of', detects: 'detects', exploited_by: 'can be exploited by',
  serves: 'serves the tactic', next: 'is followed by', subtechnique_of: 'is a sub-technique of',
  maps_to: 'maps to', leads_to: 'can lead to',
}

export function nodeName(n: GraphNode): string {
  return n.label && n.label !== n.ref ? `${n.ref} ${n.label}` : n.ref
}

export function describeNode(n: GraphNode): string {
  const parts = [nodeName(n), KIND_NAME[n.kind]]
  if (n.status) parts.push(STATUS_TEXT[n.status])
  if (n.severity) parts.push(`${levelLabel(n.severity)} severity${n.score !== undefined ? ` ${score(n.score)}` : ''}`)
  if (n.progress) parts.push(`${n.progress} conditions met`)
  return parts.join(', ')
}

export function describeEdge(e: GraphEdge, byId: Map<string, GraphNode>): string {
  const a = byId.get(e.source)
  const b = byId.get(e.target)
  const s = `${a ? nodeName(a) : e.source} ${VERB[e.relation]} ${b ? nodeName(b) : e.target}`
  return e.relation === 'next' && e.chain ? `${s} (attack path of ${e.chain})` : s
}

