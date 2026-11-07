/** Task 4.18: names for the admin page's breakdowns, and their ranking. */
import { INTENT_LABEL } from '@/answer/format'

export interface Part {
  key: string
  label: string
  value: number
}

export function rank(counts: Record<string, number>, label: (key: string) => string = (k) => k): Part[] {
  return Object.entries(counts)
    .map(([key, value]) => ({ key, label: label(key), value }))
    .sort((a, b) => b.value - a.value || a.label.localeCompare(b.label))
}

export const MODE_LABEL: Record<string, string> = { slm: 'Local model', llm: 'Gemini' }

export const STATUS_LABEL: Record<string, string> = {
  ok: 'Answered', out_of_scope: 'Out of scope', parse_error: 'Not understood',
  model_unavailable: 'Model unavailable', error: 'Failed',
}

export const SOURCE_LABEL: Record<string, string> = {
  model: 'Model, checked', fallback: 'Engine sentences', engine: 'Engine sentences',
}

/** Task 4.19a: thumbs up and down on answers. */
export const FEEDBACK_LABEL: Record<string, string> = { up: 'Good answer', down: 'Bad answer' }

export const labelOf = (map: Record<string, string>) => (key: string) => map[key] ?? key
export const intentLabel = (key: string) => INTENT_LABEL[key as keyof typeof INTENT_LABEL] ?? key

export function ms(value: number | null): string {
  if (value === null) return '-'
  return value >= 1000 ? `${(value / 1000).toFixed(1)} s` : `${Math.round(value)} ms`
}
