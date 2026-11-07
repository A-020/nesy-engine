// @vitest-environment jsdom
/**
 * Task 4.17: the attack graph, from REAL engine graphs (the backend fixtures
 * made by the real NeSyService: forward, backward and lookup).
 */
import { fireEvent, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import type { Graph } from '@/api'
import { renderWithProviders as render } from '@/test/render-app'
import { AnswerCard } from '@/answer/AnswerCard'
import { HighlightProvider } from '@/answer/highlight'
import { ANSWERS } from '@/test/fake-backend'
import { AttackGraph } from './AttackGraph'
import { describeEdge, describeNode } from './describe'
import { NODE_H, NODE_W, forceLayout, layeredLayout, linePath, neighbours } from './layout'

const graphOf = (intent: keyof typeof ANSWERS): Graph => structuredClone(ANSWERS[intent].view!.graph!)
const numbers = (path: string) => (path.match(/-?\d+(\.\d+)?/g) ?? []).map(Number)

// ------------------------------------------------------------------ layout

describe('layered layout', () => {
  const g = graphOf('assess')
  const L = layeredLayout(g)

  it('places every node and edge, with finite numbers', () => {
    expect(L.nodes).toHaveLength(g.nodes.length)
    expect(L.edges).toHaveLength(g.edges.length)
    for (const n of L.nodes) expect(Number.isFinite(n.x) && Number.isFinite(n.y)).toBe(true)
    for (const e of L.edges) expect(numbers(e.path).every(Number.isFinite)).toBe(true)
  })

  it('columns follow the layers left to right; rows follow the engine order', () => {
    expect(L.columns.map((c) => c.kind)).toEqual(['indicator', 'rule', 'vulnerability', 'technique', 'tactic'])
    for (const a of L.nodes) {
      for (const b of L.nodes) {
        if (a.layer < b.layer) expect(a.x).toBeLessThan(b.x)
        if (a.layer === b.layer && a.order < b.order) expect(a.y).toBeLessThan(b.y)
      }
    }
  })

  it('a link inside one column is drawn as an arc on its right', () => {
    const tactics = graphOf('assess')
    const a = tactics.nodes.find((n) => n.kind === 'tactic')!
    const b = { ...a, id: 'tac:extra', ref: 'extra', order: a.order + 1 }
    tactics.nodes.push(b)
    tactics.edges.push({ source: a.id, target: b.id, relation: 'next', chain: 'A03' })
    const edge = layeredLayout(tactics).edges.at(-1)!
    const placed = layeredLayout(tactics).nodes.find((n) => n.id === a.id)!
    expect(edge.path).toContain(' C')
    expect(Math.max(...numbers(edge.path).filter((_, i) => i % 2 === 0))).toBeGreaterThan(placed.x + NODE_W)
  })
})

describe('force layout', () => {
  const g = graphOf('assess')

  it('gives the same picture every time', () => {
    expect(forceLayout(g)).toEqual(forceLayout(g))
  })

  it('stays on the canvas and keeps the layers in order on average', () => {
    const F = forceLayout(g)
    for (const n of F.nodes) {
      expect(n.x).toBeGreaterThanOrEqual(0)
      expect(n.y).toBeGreaterThanOrEqual(0)
      expect(n.x + NODE_W).toBeLessThanOrEqual(F.width)
      expect(n.y + NODE_H).toBeLessThanOrEqual(F.height)
    }
    const mean = (layer: number) => {
      const xs = F.nodes.filter((n) => n.layer === layer).map((n) => n.x)
      return xs.reduce((s, x) => s + x, 0) / xs.length
    }
    const layers = [...new Set(F.nodes.map((n) => n.layer))].sort()
    for (let i = 1; i < layers.length; i += 1) expect(mean(layers[i - 1]!)).toBeLessThan(mean(layers[i]!))
  })

  it('a straight link ends on the target box border', () => {
    const a = { id: 'a', kind: 'rule', ref: 'a', label: 'a', layer: 0, order: 0, x: 0, y: 0, column: 0 } as const
    const b = { ...a, id: 'b', x: 400, y: 0, column: 1 }
    expect(numbers(linePath(a, b))).toEqual([NODE_W / 2, NODE_H / 2, 400, NODE_H / 2])
  })
})

it('neighbours of a node', () => {
  const edges = [{ source: 'a', target: 'b', relation: 'detects' as const },
                 { source: 'c', target: 'd', relation: 'detects' as const }]
  const n = neighbours(edges, 'a')
  expect([...n.nodes].sort()).toEqual(['a', 'b'])
  expect([...n.edges]).toEqual([0])
})

// ------------------------------------------------------------------ drawing

function renderGraph(graph: Graph) {
  render(<HighlightProvider><AttackGraph graph={graph} /></HighlightProvider>)
  return userEvent.setup()
}
const node = (id: string) => document.querySelector(`[data-node="${CSS.escape(id)}"]`) as SVGGElement

describe('the graph view', () => {
  it('every node is a focusable button with a full description', () => {
    const g = graphOf('assess')
    renderGraph(g)
    expect(screen.getAllByRole('button', { name: /OWASP category|Detection rule|Indicator|MITRE/ }))
      .toHaveLength(g.nodes.length)
    expect(screen.getByRole('button', { name: /^A03 Injection, OWASP category, detected, Critical severity 9\.5/ }))
      .toHaveAttribute('tabindex', '0')
  })

  it('the list view states every link in words', () => {
    const g = graphOf('assess')
    renderGraph(g)
    const list = screen.getByRole('list', { name: 'Graph links' })
    expect(within(list).getAllByRole('listitem')).toHaveLength(g.edges.length)
    expect(list).toHaveTextContent('unsanitised input is a condition of A03-R4')
    expect(list).toHaveTextContent('A03-R4 detects A03 Injection')
    expect(list).toHaveTextContent('can be exploited by T1190')
  })

  it('pointing at a node fades everything not linked to it', () => {
    renderGraph(graphOf('assess'))
    fireEvent.mouseEnter(node('rule:A03-R4'))
    expect(node('ind:unsanitised input')).not.toHaveAttribute('data-dim')
    expect(node('vuln:A03')).not.toHaveAttribute('data-dim')
    expect(node('vuln:A07')).toHaveAttribute('data-dim', 'true')
    fireEvent.mouseLeave(node('rule:A03-R4'))
    expect(node('vuln:A07')).not.toHaveAttribute('data-dim')
  })

  it('Enter selects a node: its details and official page', async () => {
    const u = renderGraph(graphOf('assess'))
    node('vuln:A03').focus()
    await u.keyboard('{Enter}')
    const details = screen.getByRole('region', { name: 'Selected node' })
    expect(details).toHaveTextContent('A03 Injection')
    expect(within(details).getByRole('link', { name: /Official page/ }))
      .toHaveAttribute('href', 'https://owasp.org/Top10/A03_2021-Injection/')
    expect(details).toHaveTextContent('A03-R4 detects A03 Injection')
    await u.keyboard('{Enter}')
    expect(screen.queryByRole('region', { name: 'Selected node' })).not.toBeInTheDocument()
  })

  it('switches to the force layout and back', async () => {
    const g = graphOf('assess')
    const u = renderGraph(g)
    const before = node('vuln:A03').getAttribute('transform')
    await u.click(screen.getByRole('button', { name: 'Force' }))
    expect(screen.getByRole('button', { name: 'Force' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('group', { name: 'Attack graph, force layout' })).toBeInTheDocument()
    expect(document.querySelectorAll('[data-node]')).toHaveLength(g.nodes.length)
    expect(node('vuln:A03').getAttribute('transform')).not.toBe(before)
    await u.click(screen.getByRole('button', { name: 'Layered' }))
    expect(node('vuln:A03').getAttribute('transform')).toBe(before)
  })

  // Task 4.19b: the canvas (zoom, fit, full screen, lanes, legend, relation names)
  it('zoom buttons change the scale; fit brings it back', async () => {
    const u = renderGraph(graphOf('assess'))
    const viewport = () => document.querySelector('[data-viewport]')!.getAttribute('transform')
    const controls = screen.getByRole('group', { name: 'Graph view controls' })
    expect(controls).toHaveTextContent('100%')                 // jsdom has no size, so no fitting
    await u.click(within(controls).getByRole('button', { name: 'Zoom in' }))
    expect(controls).toHaveTextContent('125%')
    expect(viewport()).toContain('scale(1.25)')
    await u.click(within(controls).getByRole('button', { name: 'Zoom out' }))
    await u.click(within(controls).getByRole('button', { name: 'Zoom out' }))
    expect(controls).toHaveTextContent('80%')
    for (let i = 0; i < 16; i += 1) await u.click(within(controls).getByRole('button', { name: 'Zoom out' }))
    expect(controls).toHaveTextContent('15%')                  // never smaller than 15%
  })

  it('Ctrl and the wheel zoom; the plain wheel leaves the page scrolling', () => {
    renderGraph(graphOf('assess'))
    const canvas = document.querySelector('[data-viewport]')!.closest('div')!
    const controls = screen.getByRole('group', { name: 'Graph view controls' })
    fireEvent.wheel(canvas, { deltaY: -100 })
    expect(controls).toHaveTextContent('100%')
    fireEvent.wheel(canvas, { deltaY: -100, ctrlKey: true })
    expect(controls).toHaveTextContent('115%')
  })

  it('each column is a lane with its name and count, and the legend names every kind', () => {
    const g = graphOf('assess')
    renderGraph(g)
    const svg = screen.getByRole('group', { name: 'Attack graph, layered layout' })
    const rules = g.nodes.filter((n) => n.kind === 'rule').length
    expect(svg).toHaveTextContent(`Detection rules · ${rules}`)
    const legend = screen.getByRole('list', { name: 'Legend' })
    for (const name of ['Indicator', 'Detection rule', 'OWASP category', 'MITRE technique', 'MITRE tactic']) {
      expect(legend).toHaveTextContent(name)
    }
  })

  it('pointing at a node names the relation on each of its links, and only those', () => {
    const g = graphOf('assess')
    renderGraph(g)
    expect(document.querySelectorAll('[data-edge-label]')).toHaveLength(0)
    fireEvent.mouseEnter(node('rule:A03-R4'))
    const labels = [...document.querySelectorAll('[data-edge-label]')].map((l) => l.textContent)
    const linked = g.edges.filter((e) => e.source === 'rule:A03-R4' || e.target === 'rule:A03-R4')
    expect(labels.sort()).toEqual(linked.map((e) => e.relation.replace(/_/g, ' ')).sort())
  })

  it('opens full screen with the same nodes, and closes with Escape', async () => {
    const g = graphOf('assess')
    const u = renderGraph(g)
    await u.click(screen.getByRole('button', { name: 'Open full screen' }))
    const dialog = await screen.findByRole('dialog', { name: 'Attack graph' })
    expect(dialog.querySelectorAll('[data-node]')).toHaveLength(g.nodes.length)
    expect(document.querySelectorAll('[data-node]')).toHaveLength(g.nodes.length)   // not drawn twice
    await u.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(document.querySelectorAll('[data-node]')).toHaveLength(g.nodes.length)
  })

  it('a proof shows what is missing, dashed', () => {
    renderGraph(graphOf('verify'))
    const missing = screen.getByRole('button', { name: /^no parameterized, Indicator, missing/ })
    expect(missing.querySelector('rect')).toHaveAttribute('stroke-dasharray')
    const rule = screen.getByRole('button', { name: /^A03-C1, Detection rule, not satisfied, 1\/2 conditions met/ })
    expect(rule.querySelector('rect')).toHaveAttribute('stroke-dasharray')
    expect(screen.getByRole('button', { name: /^A03-R4, Detection rule, satisfied/ }).querySelector('rect'))
      .not.toHaveAttribute('stroke-dasharray')
  })

  it('a knowledge base entry draws its direct links', () => {
    const g = graphOf('describe')
    renderGraph(g)
    expect(document.querySelectorAll('[data-node]')).toHaveLength(g.nodes.length)
    expect(screen.getByRole('list', { name: 'Graph links' })).toHaveTextContent('can be exploited by')
  })
})

describe('in the answer card', () => {
  it('the graph loads when its tab is opened, and rule nodes share the sentence highlight', async () => {
    const u = userEvent.setup()
    render(<AnswerCard view={structuredClone(ANSWERS.assess.view!)} />)
    expect(document.querySelector('[data-node]')).toBeNull() // not loaded until asked for
    await u.click(screen.getByRole('tab', { name: 'Attack graph' }))
    const rule = await screen.findByRole('button', { name: /^A03-R4, Detection rule/ })
    fireEvent.mouseEnter(rule)
    expect(document.querySelector('[data-sentence="2"]')).toHaveAttribute('data-highlighted', 'true')
    fireEvent.mouseLeave(rule)
    expect(document.querySelector('[data-sentence="2"]')).not.toHaveAttribute('data-highlighted')
  })
})

describe('words', () => {
  it('describes nodes and links', () => {
    const g = graphOf('assess')
    const byId = new Map(g.nodes.map((n) => [n.id, n]))
    expect(describeNode(byId.get('ind:unsanitised input')!)).toBe('unsanitised input, Indicator, matched')
    const next = { source: 'tac:a', target: 'tac:b', relation: 'next' as const, chain: 'A07' }
    expect(describeEdge(next, byId)).toBe('tac:a is followed by tac:b (attack path of A07)')
  })
})
