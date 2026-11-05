/**
 * Task 4.17: the attack graph, drawn only from the engine payload (view.graph).
 *
 *   Layered (default)  columns left to right: indicators -> detection rules
 *                      -> OWASP categories -> MITRE techniques -> tactics
 *   Force (optional)   the same nodes and edges, placed by a force simulation
 *
 * Pointing at or focusing a node lights up its links and neighbours; rule
 * nodes share the sentence-to-rule highlight with the summary. Choosing a
 * node shows its details and official page. "Read the graph as a list" gives
 * every link in words, for screen readers and for checking.
 */
import { ExternalLink } from 'lucide-react'
import { useMemo, useState } from 'react'
import type { KeyboardEvent } from 'react'

import type { Graph, GraphNode, NodeKind, NodeStatus } from '@/api'
import { useHighlight } from '@/answer/highlight-context'
import { safeHref } from '@/answer/format'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { describeEdge, describeNode, nodeName } from './describe'
import { NODE_H, NODE_W, PAD, forceLayout, layeredLayout, neighbours, nodeLines } from './layout'
import type { PlacedNode } from './layout'

const COLUMN_NAME: Record<string, string> = {
  indicator: 'Indicators', rule: 'Detection rules', weakness: 'Weakness (CWE)',
  vulnerability: 'OWASP categories', technique: 'MITRE techniques', tactic: 'MITRE tactics',
}
const KIND_CLASS: Record<NodeKind, string> = {
  indicator: 'fill-sky-50 stroke-sky-500 dark:fill-sky-950',
  rule: 'fill-amber-50 stroke-amber-500 dark:fill-amber-950',
  weakness: 'fill-stone-100 stroke-stone-500 dark:fill-stone-900',
  vulnerability: 'fill-red-50 stroke-red-500 dark:fill-red-950',
  technique: 'fill-violet-50 stroke-violet-500 dark:fill-violet-950',
  tactic: 'fill-emerald-50 stroke-emerald-600 dark:fill-emerald-950',
}
/** Statuses drawn dashed and faded: something that did not happen. */
const WEAK = new Set<NodeStatus>(['unused', 'missing', 'unsatisfied', 'not_proven'])

const LINE_H = 13

function NodeBox({ n, dim, lit, selected, onEnter, onLeave, onSelect }: {
  n: PlacedNode
  dim: boolean
  lit: boolean
  selected: boolean
  onEnter: () => void
  onLeave: () => void
  onSelect: () => void
}) {
  const weak = n.status ? WEAK.has(n.status) : false
  const lines = nodeLines(n)
  const top = (NODE_H - lines.length * LINE_H) / 2 + 10
  function onKey(e: KeyboardEvent) {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      onSelect()
    }
  }
  return (
    <g
      transform={`translate(${n.x},${n.y})`}
      tabIndex={0}
      role="button"
      aria-label={describeNode(n)}
      aria-pressed={selected}
      data-node={n.id}
      data-dim={dim || undefined}
      data-lit={lit || undefined}
      onMouseEnter={onEnter}
      onMouseLeave={onLeave}
      onFocus={onEnter}
      onBlur={onLeave}
      onClick={onSelect}
      onKeyDown={onKey}
      className={cn('cursor-pointer outline-none transition-opacity', dim && 'opacity-25')}
    >
      <title>{describeNode(n)}</title>
      <rect
        width={NODE_W} height={NODE_H} rx={8}
        strokeWidth={selected || lit ? 3 : 1.5}
        strokeDasharray={weak ? '5 4' : undefined}
        className={cn(KIND_CLASS[n.kind], weak && 'opacity-70',
          lit && 'stroke-yellow-500', selected && 'stroke-foreground')}
      />
      {/* One text element, lines separated by real spaces: the visible text ("A03 Injection") is
          the start of the accessible name (WCAG 2.5.3, Label in Name). */}
      <text x={10} className="fill-foreground text-[11px]">
        {lines.flatMap((l, i) => [
          i > 0 ? ' ' : null,
          <tspan key={i} x={10} y={top + i * LINE_H} className={l.strong ? 'font-semibold' : undefined}>{l.text}</tspan>,
        ])}
      </text>
    </g>
  )
}

export function AttackGraph({ graph }: { graph: Graph }) {
  const [view, setView] = useState<'layered' | 'force'>('layered')
  const [hover, setHover] = useState<string | null>(null)
  const [selected, setSelected] = useState<string | null>(null)
  const { active, setActive } = useHighlight()

  const layout = useMemo(() => (view === 'layered' ? layeredLayout(graph) : forceLayout(graph)), [graph, view])
  const byId = useMemo(() => new Map(graph.nodes.map((n) => [n.id, n])), [graph])
  const near = hover ? neighbours(graph.edges, hover) : null
  const chosen = selected ? byId.get(selected) : undefined
  const chosenLinks = selected ? graph.edges.filter((e) => e.source === selected || e.target === selected) : []
  const href = safeHref(chosen?.url)
  const markerId = `arrow-${graph.root ?? 'g'}-${view}`.replace(/[^A-Za-z0-9-]/g, '-')

  function enter(n: GraphNode) {
    setHover(n.id)
    if (n.kind === 'rule') setActive([n.ref])
  }
  function leave(n: GraphNode) {
    setHover(null)
    if (n.kind === 'rule') setActive([])
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <div role="group" aria-label="Graph layout" className="flex gap-1">
          <Button size="sm" variant={view === 'layered' ? 'secondary' : 'ghost'} aria-pressed={view === 'layered'}
                  onClick={() => setView('layered')}>Layered</Button>
          <Button size="sm" variant={view === 'force' ? 'secondary' : 'ghost'} aria-pressed={view === 'force'}
                  onClick={() => setView('force')}>Force</Button>
        </div>
        <p className="text-muted-foreground text-xs">
          {graph.nodes.length} nodes, {graph.edges.length} links, all from the engine result.
          <span className="sm:hidden"> Scroll sideways to see the whole graph.</span>
          Dashed: did not happen (missing, not satisfied, not proven, not used).
        </p>
      </div>

      <div className="overflow-x-auto rounded-lg border">
        <svg
          role="group"
          aria-label={`Attack graph, ${view} layout`}
          width={layout.width}
          height={layout.height}
          viewBox={`0 0 ${layout.width} ${layout.height}`}
          className="max-w-none"
        >
          <defs>
            <marker id={markerId} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M0,0 L10,5 L0,10 z" className="fill-muted-foreground" />
            </marker>
          </defs>
          {layout.columns.map((c) => (
            <text key={c.kind} x={c.x} y={PAD + 12} className="fill-muted-foreground text-[11px] font-medium">
              {COLUMN_NAME[c.kind] ?? c.kind}
            </text>
          ))}
          <g aria-hidden>
            {layout.edges.map((e, i) => {
              const on = near?.edges.has(i)
              return (
                <path key={e.key} d={e.path} fill="none" markerEnd={`url(#${markerId})`}
                      data-edge={e.relation}
                      strokeWidth={on ? 2.5 : 1.2}
                      strokeDasharray={e.relation === 'next' ? '6 4' : undefined}
                      className={cn('transition-opacity',
                        e.relation === 'next' ? 'stroke-emerald-500' : 'stroke-muted-foreground',
                        on && 'stroke-foreground', near && !on && 'opacity-15')} />
              )
            })}
          </g>
          {layout.nodes.map((n) => (
            <NodeBox key={n.id} n={n}
                     dim={!!near && !near.nodes.has(n.id)}
                     lit={n.kind === 'rule' && active.includes(n.ref)}
                     selected={selected === n.id}
                     onEnter={() => enter(n)} onLeave={() => leave(n)}
                     onSelect={() => setSelected((s) => (s === n.id ? null : n.id))} />
          ))}
        </svg>
      </div>

      <div aria-live="polite">
        {chosen && (
          <section aria-label="Selected node" className="bg-muted/40 space-y-1 rounded-lg border p-3 text-sm">
            <p className="font-medium">{nodeName(chosen)}</p>
            <p className="text-muted-foreground">{describeNode(chosen).split(', ').slice(1).join(', ')}</p>
            {href && (
              <a href={href} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 hover:underline">
                Official page <ExternalLink aria-hidden className="size-3" />
                <span className="sr-only"> (opens in a new tab)</span>
              </a>
            )}
            {chosenLinks.length > 0 && (
              <ul className="ml-5 list-disc">
                {chosenLinks.map((e, i) => <li key={i}>{describeEdge(e, byId)}</li>)}
              </ul>
            )}
          </section>
        )}
      </div>

      <details className="text-sm">
        <summary className="text-muted-foreground cursor-pointer">Read the graph as a list</summary>
        <ul className="mt-2 ml-5 list-disc space-y-0.5" aria-label="Graph links">
          {graph.edges.map((e, i) => <li key={i}>{describeEdge(e, byId)}</li>)}
        </ul>
      </details>
    </div>
  )
}

export default AttackGraph
