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
 *
 * Task 4.19b: a canvas, so the whole structure is visible. The graph is fitted to the
 * canvas when it opens (every column on screen), and can be zoomed (buttons, or Ctrl and
 * the mouse wheel), dragged and opened full screen. Each column is a shaded lane with its
 * count; each node has an icon for its kind; the links of the node under the pointer
 * show their relation; a legend explains the colours and the dashes. Still nothing is
 * added to the engine's nodes and links.
 */
import {
  Crosshair, ExternalLink, Flag, Maximize, Maximize2, Minus, Plus, Radar, ShieldAlert, Swords, Bug,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { KeyboardEvent, PointerEvent, WheelEvent } from 'react'

import type { Graph, GraphNode, NodeKind, NodeStatus } from '@/api'
import { useHighlight } from '@/answer/highlight-context'
import { safeHref } from '@/answer/format'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { cn } from '@/lib/utils'
import { describeEdge, describeNode, nodeName } from './describe'
import { NODE_H, NODE_W, PAD, forceLayout, layeredLayout, neighbours, nodeLines } from './layout'
import type { Layout, PlacedNode } from './layout'

const COLUMN_NAME: Record<string, string> = {
  indicator: 'Indicators', rule: 'Detection rules', weakness: 'Weakness (CWE)',
  vulnerability: 'OWASP categories', technique: 'MITRE techniques', tactic: 'MITRE tactics',
}
const KIND_NAME: Record<NodeKind, string> = {
  indicator: 'Indicator', rule: 'Detection rule', weakness: 'Weakness (CWE)',
  vulnerability: 'OWASP category', technique: 'MITRE technique', tactic: 'MITRE tactic',
}
const KIND_ICON: Record<NodeKind, LucideIcon> = {
  indicator: Radar, rule: Crosshair, weakness: Bug, vulnerability: ShieldAlert, technique: Swords, tactic: Flag,
}
/** Card fill and border per kind; the accent bar and icon use the border colour. */
const KIND_CLASS: Record<NodeKind, string> = {
  indicator: 'fill-sky-50 stroke-sky-500 dark:fill-sky-950',
  rule: 'fill-amber-50 stroke-amber-500 dark:fill-amber-950',
  weakness: 'fill-stone-100 stroke-stone-500 dark:fill-stone-900',
  vulnerability: 'fill-red-50 stroke-red-500 dark:fill-red-950',
  technique: 'fill-violet-50 stroke-violet-500 dark:fill-violet-950',
  tactic: 'fill-emerald-50 stroke-emerald-600 dark:fill-emerald-950',
}
const KIND_ACCENT: Record<NodeKind, string> = {
  indicator: 'fill-sky-500 text-sky-600 dark:text-sky-400',
  rule: 'fill-amber-500 text-amber-600 dark:text-amber-400',
  weakness: 'fill-stone-500 text-stone-600 dark:text-stone-400',
  vulnerability: 'fill-red-500 text-red-600 dark:text-red-400',
  technique: 'fill-violet-500 text-violet-600 dark:text-violet-400',
  tactic: 'fill-emerald-600 text-emerald-700 dark:text-emerald-400',
}
const LEGEND_SWATCH: Record<NodeKind, string> = {
  indicator: 'bg-sky-500', rule: 'bg-amber-500', weakness: 'bg-stone-500',
  vulnerability: 'bg-red-500', technique: 'bg-violet-500', tactic: 'bg-emerald-600',
}
/** Statuses drawn dashed and faded: something that did not happen. */
const WEAK = new Set<NodeStatus>(['unused', 'missing', 'unsatisfied', 'not_proven'])

const LINE_H = 13
const MIN_SCALE = 0.15 // small phones: the whole graph still fits (full screen is there to read it)
const MAX_SCALE = 2.5
const LANE_PAD = 10

const relationLabel = (r: string) => r.replace(/_/g, ' ')

function NodeBox({ n, dim, lit, selected, onEnter, onLeave, onFocus, onSelect }: {
  n: PlacedNode
  dim: boolean
  lit: boolean
  selected: boolean
  onEnter: () => void
  onLeave: () => void
  onFocus: () => void
  onSelect: () => void
}) {
  const weak = n.status ? WEAK.has(n.status) : false
  const lines = nodeLines(n)
  const top = (NODE_H - lines.length * LINE_H) / 2 + 10
  const Icon = KIND_ICON[n.kind]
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
      onFocus={() => { onEnter(); onFocus() }}
      onBlur={onLeave}
      onClick={onSelect}
      onKeyDown={onKey}
      className={cn('cursor-pointer outline-none transition-opacity focus-visible:[&>rect:first-of-type]:stroke-[3]', dim && 'opacity-25')}
    >
      <title>{describeNode(n)}</title>
      <rect
        width={NODE_W} height={NODE_H} rx={10}
        strokeWidth={selected || lit ? 3 : 1.25}
        strokeDasharray={weak ? '5 4' : undefined}
        className={cn(KIND_CLASS[n.kind], weak && 'opacity-70',
          lit && 'stroke-yellow-500', selected && 'stroke-foreground')}
      />
      {/* the accent bar on the left edge, and the kind icon in the top right corner */}
      <rect x={0} y={8} width={3} height={NODE_H - 16} rx={1.5} aria-hidden
            className={cn(KIND_ACCENT[n.kind], weak && 'opacity-50')} />
      <Icon aria-hidden x={NODE_W - 22} y={7} width={14} height={14}
            className={cn(KIND_ACCENT[n.kind], 'fill-none')} />
      {/* One text element, lines separated by real spaces: the visible text ("A03 Injection") is
          the start of the accessible name (WCAG 2.5.3, Label in Name). */}
      <text x={12} className="fill-foreground text-[11px]">
        {lines.flatMap((l, i) => [
          i > 0 ? ' ' : null,
          <tspan key={i} x={12} y={top + i * LINE_H} className={l.strong ? 'font-semibold' : undefined}>{l.text}</tspan>,
        ])}
      </text>
    </g>
  )
}

interface CanvasProps {
  graph: Graph
  layout: Layout
  layered: boolean
  markerId: string
  hover: string | null
  selected: string | null
  active: string[]
  onEnter: (n: GraphNode) => void
  onLeave: (n: GraphNode) => void
  onSelect: (id: string) => void
  fill?: boolean
  onFullScreen?: () => void
}

/** The zoomable, draggable drawing. Fits the whole graph when it opens or the layout changes. */
function GraphCanvas({ graph, layout, layered, markerId, hover, selected, active, onEnter, onLeave, onSelect,
                       fill = false, onFullScreen }: CanvasProps) {
  const box = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState({ w: 0, h: 0 })
  const [t, setT] = useState({ k: 1, x: 0, y: 0 })
  const moved = useRef(false)              // the user zoomed or dragged: stop refitting on resize
  const drag = useRef<{ x: number; y: number; tx: number; ty: number } | null>(null)
  const near = hover ? neighbours(graph.edges, hover) : null
  const pos = useMemo(() => new Map(layout.nodes.map((n) => [n.id, n])), [layout])

  useLayoutEffect(() => {
    const el = box.current
    if (!el) return
    const measure = () => setSize({ w: el.clientWidth, h: el.clientHeight })
    measure()
    const ro = new ResizeObserver(measure)
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  // Inline, the canvas is as tall as the fitted drawing needs (no empty band), within limits.
  const inlineH = size.w
    ? Math.round(Math.min(460, Math.max(240, layout.height * Math.min(1.2, (size.w - 16) / layout.width) + 24)))
    : 420

  const fit = useCallback(() => {
    if (!size.w || !size.h) return
    const k = Math.max(MIN_SCALE, Math.min(1.2, (size.w - 16) / layout.width, (size.h - 16) / layout.height))
    setT({ k, x: (size.w - layout.width * k) / 2, y: (size.h - layout.height * k) / 2 })
  }, [size, layout])

  useEffect(() => { moved.current = false }, [layout])
  useEffect(() => { if (!moved.current) fit() }, [fit])

  function zoomBy(f: number, cx = size.w / 2, cy = size.h / 2) {
    moved.current = true
    setT((p) => {
      const k = Math.max(MIN_SCALE, Math.min(MAX_SCALE, p.k * f))
      return { k, x: cx - ((cx - p.x) * k) / p.k, y: cy - ((cy - p.y) * k) / p.k }
    })
  }

  /** Keyboard users: a focused node that is off the canvas is brought into view. */
  function reveal(n: PlacedNode) {
    setT((p) => {
      const left = p.x + n.x * p.k
      const topY = p.y + n.y * p.k
      const inside = left >= 0 && topY >= 0 && left + NODE_W * p.k <= size.w && topY + NODE_H * p.k <= size.h
      if (inside || !size.w) return p
      moved.current = true
      return { ...p, x: size.w / 2 - (n.x + NODE_W / 2) * p.k, y: size.h / 2 - (n.y + NODE_H / 2) * p.k }
    })
  }

  function onWheel(e: WheelEvent) {
    if (!(e.ctrlKey || e.metaKey)) return                  // plain scrolling still scrolls the page
    e.preventDefault()
    const r = box.current!.getBoundingClientRect()
    zoomBy(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - r.left, e.clientY - r.top)
  }
  function onPointerDown(e: PointerEvent) {
    if ((e.target as Element).closest('[data-node]') || e.button !== 0) return
    drag.current = { x: e.clientX, y: e.clientY, tx: t.x, ty: t.y }
    ;(e.currentTarget as Element).setPointerCapture?.(e.pointerId)
  }
  function onPointerMove(e: PointerEvent) {
    const d = drag.current
    if (!d) return
    moved.current = true
    setT((p) => ({ ...p, x: d.tx + e.clientX - d.x, y: d.ty + e.clientY - d.y }))
  }
  const endDrag = () => { drag.current = null }

  const laneTop = PAD + 22
  const laneH = Math.max(0, layout.height - laneTop - PAD / 2)
  const counts = useMemo(() => {
    const c = new Map<number, number>()
    for (const n of layout.nodes) c.set(n.column, (c.get(n.column) ?? 0) + 1)
    return c
  }, [layout])

  return (
    <div className="relative">
      <div ref={box}
           onWheel={onWheel} onPointerDown={onPointerDown} onPointerMove={onPointerMove}
           onPointerUp={endDrag} onPointerCancel={endDrag}
           className={cn('bg-background/60 relative cursor-grab touch-none overflow-hidden rounded-xl border select-none active:cursor-grabbing',
             fill && 'h-[68vh]')}
           style={{
             height: fill ? undefined : inlineH,
             backgroundImage: 'radial-gradient(circle, var(--border) 1px, transparent 1px)',
             backgroundSize: `${18 * t.k}px ${18 * t.k}px`,
             backgroundPosition: `${t.x}px ${t.y}px`,
           }}>
        <svg role="group" aria-label={`Attack graph, ${layered ? 'layered' : 'force'} layout`}
             width="100%" height="100%" className="block">
          <defs>
            <marker id={markerId} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M0,0 L10,5 L0,10 z" className="fill-muted-foreground" />
            </marker>
            <marker id={`${markerId}-on`} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M0,0 L10,5 L0,10 z" className="fill-foreground" />
            </marker>
          </defs>
          <g data-viewport transform={`translate(${t.x},${t.y}) scale(${t.k})`}>
            {layered && layout.columns.map((c, i) => (
              <g key={c.kind} aria-hidden>
                <rect x={c.x - LANE_PAD} y={laneTop - 8} width={NODE_W + LANE_PAD * 2} height={laneH + 8} rx={14}
                      className="fill-muted/50 stroke-border" strokeWidth={1} />
                <text x={c.x} y={PAD + 12} className="fill-muted-foreground text-[11px] font-medium tracking-wide uppercase">
                  {COLUMN_NAME[c.kind] ?? c.kind}
                  <tspan className="fill-muted-foreground/80 font-normal normal-case"> · {counts.get(i) ?? 0}</tspan>
                </text>
              </g>
            ))}
            <g aria-hidden>
              {layout.edges.map((e, i) => {
                const on = near?.edges.has(i)
                return (
                  <path key={e.key} d={e.path} fill="none" markerEnd={`url(#${markerId}${on ? '-on' : ''})`}
                        data-edge={e.relation}
                        strokeWidth={on ? 2.5 : 1.3}
                        strokeDasharray={e.relation === 'next' ? '6 4' : undefined}
                        className={cn('transition-opacity',
                          e.relation === 'next' ? 'stroke-emerald-500' : 'stroke-muted-foreground/70',
                          on && 'stroke-foreground', near && !on && 'opacity-15')} />
                )
              })}
              {/* the relation name on the links of the node under the pointer */}
              {near && layout.edges.map((e, i) => {
                if (!near.edges.has(i)) return null
                const a = pos.get(e.source)
                const b = pos.get(e.target)
                if (!a || !b) return null
                const x = (a.x + b.x + NODE_W) / 2
                const y = (a.y + b.y + NODE_H) / 2
                const text = relationLabel(e.relation)
                const w = text.length * 6 + 12
                return (
                  <g key={`label-${e.key}`} data-edge-label={e.relation} transform={`translate(${x - w / 2},${y - 9})`}>
                    <rect width={w} height={18} rx={9} className="fill-popover stroke-border" />
                    <text x={w / 2} y={12.5} textAnchor="middle" className="fill-foreground text-[10px]">{text}</text>
                  </g>
                )
              })}
            </g>
            {layout.nodes.map((n) => (
              <NodeBox key={n.id} n={n}
                       dim={!!near && !near.nodes.has(n.id)}
                       lit={n.kind === 'rule' && active.includes(n.ref)}
                       selected={selected === n.id}
                       onEnter={() => onEnter(n)} onLeave={() => onLeave(n)} onFocus={() => reveal(n)}
                       onSelect={() => onSelect(n.id)} />
            ))}
          </g>
        </svg>
      </div>

      <div role="group" aria-label="Graph view controls"
           className="bg-popover/90 absolute right-2 bottom-2 flex items-center gap-0.5 rounded-full border p-0.5 shadow-sm backdrop-blur">
        <Button size="icon" variant="ghost" className="size-8 rounded-full" aria-label="Zoom out" onClick={() => zoomBy(1 / 1.25)}>
          <Minus aria-hidden />
        </Button>
        <span aria-live="polite" className="text-muted-foreground w-10 text-center text-xs tabular-nums">
          {Math.round(t.k * 100)}%
        </span>
        <Button size="icon" variant="ghost" className="size-8 rounded-full" aria-label="Zoom in" onClick={() => zoomBy(1.25)}>
          <Plus aria-hidden />
        </Button>
        <Button size="icon" variant="ghost" className="size-8 rounded-full" aria-label="Fit the whole graph"
                onClick={() => { moved.current = false; fit() }}>
          <Maximize aria-hidden />
        </Button>
        {onFullScreen && (
          <Button size="icon" variant="ghost" className="size-8 rounded-full" aria-label="Open full screen" onClick={onFullScreen}>
            <Maximize2 aria-hidden />
          </Button>
        )}
      </div>
    </div>
  )
}

function Legend({ graph }: { graph: Graph }) {
  const kinds = [...new Set(graph.nodes.map((n) => n.kind))]
  const dashed = graph.nodes.some((n) => n.status && WEAK.has(n.status))
  const chain = graph.edges.some((e) => e.relation === 'next')
  return (
    <ul aria-label="Legend" className="text-muted-foreground flex flex-wrap gap-x-4 gap-y-1 text-xs">
      {kinds.map((k) => {
        const Icon = KIND_ICON[k]
        return (
          <li key={k} className="flex items-center gap-1.5">
            <span aria-hidden className={cn('size-2.5 rounded-full', LEGEND_SWATCH[k])} />
            <Icon aria-hidden className="size-3.5" />{KIND_NAME[k]}
          </li>
        )
      })}
      {dashed && <li className="flex items-center gap-1.5"><span aria-hidden className="border-muted-foreground w-5 border-t-2 border-dashed" />Dashed: did not happen</li>}
      {chain && <li className="flex items-center gap-1.5"><span aria-hidden className="w-5 border-t-2 border-dashed border-emerald-500" />Attack path (next tactic)</li>}
    </ul>
  )
}

export function AttackGraph({ graph }: { graph: Graph }) {
  const [view, setView] = useState<'layered' | 'force'>('layered')
  const [hover, setHover] = useState<string | null>(null)
  const [selected, setSelected] = useState<string | null>(null)
  const [full, setFull] = useState(false)
  const { active, setActive } = useHighlight()

  const layout = useMemo(() => (view === 'layered' ? layeredLayout(graph) : forceLayout(graph)), [graph, view])
  const byId = useMemo(() => new Map(graph.nodes.map((n) => [n.id, n])), [graph])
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
  const canvas = (fill: boolean) => (
    <GraphCanvas graph={graph} layout={layout} layered={view === 'layered'}
                 markerId={`${markerId}${fill ? '-full' : ''}`}
                 hover={hover} selected={selected} active={active}
                 onEnter={enter} onLeave={leave}
                 onSelect={(id) => setSelected((s) => (s === id ? null : id))}
                 fill={fill} onFullScreen={fill ? undefined : () => setFull(true)} />
  )

  const details = (
    <div aria-live="polite">
      {chosen && (
        <section aria-label="Selected node" className="bg-muted/40 space-y-1 rounded-xl border p-3 text-sm">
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
  )

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <div role="group" aria-label="Graph layout" className="bg-muted flex gap-0.5 rounded-full p-0.5">
          <Button size="sm" variant={view === 'layered' ? 'secondary' : 'ghost'} aria-pressed={view === 'layered'}
                  className={cn('h-7 rounded-full', view === 'layered' && 'bg-background shadow-sm')}
                  onClick={() => setView('layered')}>Layered</Button>
          <Button size="sm" variant={view === 'force' ? 'secondary' : 'ghost'} aria-pressed={view === 'force'}
                  className={cn('h-7 rounded-full', view === 'force' && 'bg-background shadow-sm')}
                  onClick={() => setView('force')}>Force</Button>
        </div>
        <p className="text-muted-foreground text-xs">
          {graph.nodes.length} nodes, {graph.edges.length} links, all from the engine result.
          Drag to move, Ctrl and scroll to zoom.
        </p>
      </div>

      {full ? (
        <p className="text-muted-foreground rounded-xl border border-dashed p-6 text-center text-sm">The graph is open full screen.</p>
      ) : canvas(false)}
      <Legend graph={graph} />
      {!full && details}

      <Dialog open={full} onOpenChange={setFull}>
        <DialogContent className="flex max-h-[96vh] max-w-[96vw]! flex-col gap-3 overflow-y-auto sm:max-w-[96vw]!">
          <DialogTitle>Attack graph</DialogTitle>
          <DialogDescription className="sr-only">
            The same graph, larger. Drag to move, Ctrl and scroll to zoom, Escape to close.
          </DialogDescription>
          {canvas(true)}
          <Legend graph={graph} />
          {details}
        </DialogContent>
      </Dialog>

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
