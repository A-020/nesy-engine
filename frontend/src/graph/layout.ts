/**
 * Task 4.17: positions for the attack graph. D3 is used for geometry only
 * (link curves and the force simulation); React draws the SVG.
 *
 * Input is ONLY the engine payload's graph (view.graph, api/graph.py):
 * every node and edge comes from the engine; nothing is added here.
 *
 *   layered   one column per layer that has nodes, left to right
 *             (indicator, rule, vulnerability, technique, tactic), nodes in
 *             the engine's own order; columns are centred vertically.
 *   force     a d3-force simulation that starts from the layered positions
 *             and keeps each layer near its column. It runs a fixed number
 *             of steps at once (no animation), so the same graph always
 *             gives the same picture.
 */
import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY } from 'd3-force'
import type { SimulationLinkDatum, SimulationNodeDatum } from 'd3-force'
import { linkHorizontal } from 'd3-shape'

import type { Graph, GraphEdge, GraphNode } from '@/api'

export const NODE_W = 200 // Task 4.19b: room for the kind icon in the corner
export const NODE_H = 56 // room for three lines: the ID and a name wrapped over two lines
export const COL_GAP = 64
export const ROW_GAP = 14
export const PAD = 20
export const HEADER = 30
export const FORCE_TICKS = 300

export interface PlacedNode extends GraphNode {
  x: number // top-left corner
  y: number
  column: number
}

export interface PlacedEdge extends GraphEdge {
  key: string
  path: string
}

export interface Layout {
  nodes: PlacedNode[]
  edges: PlacedEdge[]
  columns: { kind: string; x: number }[]
  width: number
  height: number
}

const link = linkHorizontal<{ s: [number, number]; t: [number, number] }, [number, number]>()
  .source((d) => d.s)
  .target((d) => d.t)

/** A curve from one box to another; boxes in the same column get an arc on the right. */
export function edgePath(a: PlacedNode, b: PlacedNode): string {
  const ay = a.y + NODE_H / 2
  const by = b.y + NODE_H / 2
  if (a.column === b.column) {
    const x = a.x + NODE_W
    const bend = x + 28 + Math.min(40, Math.abs(by - ay) / 4)
    return `M${x},${ay} C${bend},${ay} ${bend},${by} ${x},${by}`
  }
  const forward = a.x < b.x
  const s: [number, number] = [forward ? a.x + NODE_W : a.x, ay]
  const t: [number, number] = [forward ? b.x : b.x + NODE_W, by]
  return link({ s, t }) ?? ''
}

/** A straight line between box centres, cut at the target's border (force view). */
export function linePath(a: PlacedNode, b: PlacedNode): string {
  const ax = a.x + NODE_W / 2
  const ay = a.y + NODE_H / 2
  const bx = b.x + NODE_W / 2
  const by = b.y + NODE_H / 2
  const dx = bx - ax
  const dy = by - ay
  if (dx === 0 && dy === 0) return `M${ax},${ay}`
  // Scale so the end point sits on the target rectangle's edge.
  const k = Math.min(dx === 0 ? Infinity : (NODE_W / 2) / Math.abs(dx),
                     dy === 0 ? Infinity : (NODE_H / 2) / Math.abs(dy))
  return `M${ax},${ay} L${bx - dx * k},${by - dy * k}`
}

function placeEdges(graph: Graph, nodes: PlacedNode[], straight: boolean): PlacedEdge[] {
  const byId = new Map(nodes.map((n) => [n.id, n]))
  const out: PlacedEdge[] = []
  graph.edges.forEach((e, i) => {
    const a = byId.get(e.source)
    const b = byId.get(e.target)
    if (!a || !b) return // defensive: the backend never sends a dangling edge
    out.push({ ...e, key: `${i}:${e.source}>${e.target}:${e.relation}`,
               path: straight ? linePath(a, b) : edgePath(a, b) })
  })
  return out
}

export function layeredLayout(graph: Graph): Layout {
  const used = [...new Set(graph.nodes.map((n) => n.layer))].sort((a, b) => a - b)
  const column = new Map(used.map((layer, i) => [layer, i]))
  const rows = used.map((layer) => graph.nodes.filter((n) => n.layer === layer).length)
  const maxRows = Math.max(1, ...rows)
  const step = NODE_H + ROW_GAP

  const nodes: PlacedNode[] = graph.nodes.map((n) => {
    const col = column.get(n.layer) ?? 0
    const offset = ((maxRows - (rows[col] ?? 0)) * step) / 2
    return { ...n, column: col, x: PAD + col * (NODE_W + COL_GAP), y: PAD + HEADER + offset + n.order * step }
  })

  const width = PAD * 2 + used.length * NODE_W + Math.max(0, used.length - 1) * COL_GAP + 60
  const height = PAD * 2 + HEADER + maxRows * step - ROW_GAP
  return {
    nodes,
    edges: placeEdges(graph, nodes, false),
    columns: used.map((layer, i) => ({ kind: graph.layers[layer] ?? String(layer), x: PAD + i * (NODE_W + COL_GAP) })),
    width,
    height,
  }
}

interface SimNode extends SimulationNodeDatum {
  id: string
  cx: number // the column's centre x
}

export function forceLayout(graph: Graph, ticks = FORCE_TICKS): Layout {
  const base = layeredLayout(graph)
  const sim: SimNode[] = base.nodes.map((n) => ({
    id: n.id, cx: n.x + NODE_W / 2, x: n.x + NODE_W / 2, y: n.y + NODE_H / 2,
  }))
  const links: SimulationLinkDatum<SimNode>[] = graph.edges
    .filter((e) => sim.some((s) => s.id === e.source) && sim.some((s) => s.id === e.target))
    .map((e) => ({ source: e.source, target: e.target }))

  const simulation = forceSimulation(sim)
    .force('link', forceLink<SimNode, SimulationLinkDatum<SimNode>>(links).id((d) => d.id).distance(NODE_W).strength(0.4))
    .force('charge', forceManyBody().strength(-260))
    .force('x', forceX<SimNode>((d) => d.cx).strength(0.5))
    .force('y', forceY(base.height / 2).strength(0.04))
    .force('collide', forceCollide(NODE_W / 2 + 4).strength(0.9))
    .stop()
  for (let i = 0; i < ticks; i += 1) simulation.tick()

  const xs = sim.map((s) => (s.x ?? 0) - NODE_W / 2)
  const ys = sim.map((s) => (s.y ?? 0) - NODE_H / 2)
  const minX = Math.min(...xs)
  const minY = Math.min(...ys)
  const nodes: PlacedNode[] = base.nodes.map((n, i) => ({
    ...n, x: PAD + (xs[i]! - minX), y: PAD + HEADER + (ys[i]! - minY),
  }))
  const width = PAD * 2 + Math.max(...nodes.map((n) => n.x)) - PAD + NODE_W
  const height = PAD * 2 + Math.max(...nodes.map((n) => n.y)) - PAD + NODE_H
  return { nodes, edges: placeEdges(graph, nodes, true), columns: [], width, height }
}

export const LINE_CHARS = 28
export const MAX_NAME_LINES = 2

/** Greedy word wrap; a word longer than a line is split. Lines beyond `maxLines` are cut. */
export function wrap(text: string, max = LINE_CHARS, maxLines = MAX_NAME_LINES): string[] {
  const lines: string[] = []
  let line = ''
  for (const word of text.split(/\s+/).filter(Boolean)) {
    let w = word
    while (w.length > max) {
      if (line) { lines.push(line); line = '' }
      lines.push(w.slice(0, max))
      w = w.slice(max)
    }
    if (!line) line = w
    else if (line.length + 1 + w.length <= max) line += ` ${w}`
    else { lines.push(line); line = w }
  }
  if (line) lines.push(line)
  if (lines.length <= maxLines) return lines
  const kept = lines.slice(0, maxLines)
  kept[maxLines - 1] = `${kept[maxLines - 1]!.slice(0, max - 1)}…`
  return kept
}

/**
 * Task 4.19: the text drawn in a node box. The ID (when the node has a name), then the name
 * wrapped over at most two lines. Joined with spaces, the lines are the start of the node's
 * accessible name, so what is seen is what a screen reader or voice control hears (WCAG 2.5.3).
 */
export function nodeLines(n: GraphNode): { text: string; strong: boolean }[] {
  const named = !!n.label && n.label !== n.ref
  const name = wrap(named ? n.label : n.ref).map((text) => ({ text, strong: !named }))
  return named ? [{ text: n.ref, strong: true }, ...name] : name
}

/** The nodes joined to `id` by an edge, and the edges themselves. */
export function neighbours(edges: GraphEdge[], id: string): { nodes: Set<string>; edges: Set<number> } {
  const nodes = new Set([id])
  const touched = new Set<number>()
  edges.forEach((e, i) => {
    if (e.source === id || e.target === id) {
      nodes.add(e.source)
      nodes.add(e.target)
      touched.add(i)
    }
  })
  return { nodes, edges: touched }
}
