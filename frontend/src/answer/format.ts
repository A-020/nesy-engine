/**
 * Task 4.15: wording and colours shared by the answer card.
 *
 * Every label comes from the view's own fields (the engine and KB result).
 * Nothing here adds a fact; it only names and colours what is already there.
 */
import type { AnswerView, Intent, Level, RouteStep } from '@/api'

export const INTENT_LABEL: Record<Intent, string> = {
  assess: 'Assessment',
  verify: 'Verification',
  describe: 'Knowledge base entry',
  out_of_scope: 'Out of scope',
}

/**
 * Colours follow the severity order; the word is always shown too (never colour alone).
 * Task 4.19: every pair clears WCAG AA 4.5:1 for small text, computed from Tailwind 4's
 * values: white on red-700 6.42, white on orange-700 5.23, black on amber-400 12.23,
 * white on sky-700 5.85. (orange-600 with white was 3.59 and failed in the browser audit.)
 */
export const LEVEL_CLASS: Record<Level, string> = {
  CRITICAL: 'bg-red-700 text-white',
  HIGH: 'bg-orange-700 text-white',
  MEDIUM: 'bg-amber-400 text-black',
  LOW: 'bg-sky-700 text-white',
  NONE: 'bg-muted text-foreground',
}

export function levelLabel(level: Level): string {
  return level.charAt(0) + level.slice(1).toLowerCase()
}

export function score(n: number | null | undefined): string {
  return typeof n === 'number' ? n.toFixed(1) : '-'
}

export function percent(n: number | null | undefined): string {
  return typeof n === 'number' ? `${Math.round(n * 100)}%` : '-'
}

/** Only https links from the data become links (CVE URLs come from KB data). */
export function safeHref(url: string | null | undefined): string | undefined {
  if (!url) return undefined
  try {
    const u = new URL(url)
    return u.protocol === 'https:' ? u.href : undefined
  } catch {
    return undefined
  }
}

/** Which model wrote the explanation, from the audit route (the format step). */
export function writtenBy(route: RouteStep[] | undefined): string | undefined {
  const step = route?.find((s) => s.stage === 'format')
  if (!step) return undefined
  if (step.used === 'engine') return 'Engine sentences (the chosen model could not answer)'
  const who = step.used === 'llm' ? 'Gemini' : 'Local model'
  return `${who} (${step.model})${step.cached ? ', cached' : ''}`
}

export function seconds(ms: number | undefined): string | undefined {
  return typeof ms === 'number' ? `${(ms / 1000).toFixed(1)} s` : undefined
}

/** Technique ID -> name, from the view's own technique list. */
export function techniqueNames(view: AnswerView): Map<string, string> {
  return new Map(view.techniques.map((t) => [t.id, t.name ?? t.id]))
}
