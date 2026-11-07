/**
 * Task 4.16: which model answers the next message.
 *
 * One menu, as in a chatbot: Gemini (the model set on the server) or any
 * local model pulled in Ollama. The choice is kept in localStorage
 * ("nesy-model") and sent with every message as `mode` and `model`.
 *
 * The system never switches models by itself:
 *   - with no saved choice, the server's default is used (first visit);
 *   - a saved choice that can no longer answer (the model was removed, or
 *     Ollama or the Gemini quota is out) is NOT replaced: sending waits
 *     until the user chooses again, and the reason is shown.
 *
 * Task 4.19d: only the models measured in Phase 3 (qwen3:4b and Gemini) are "evaluated".
 * A first visit picks an evaluated model; the menu hides the others unless the user turns
 * on "Show models not evaluated". A saved choice is still never replaced: an earlier
 * choice of a model that was not evaluated is kept and labelled so.
 */
import type { Models, Mode } from '@/api'

export type Choice = { mode: 'llm' } | { mode: 'slm'; model: string }

export const MODEL_KEY = 'nesy-model'

export function encode(c: Choice): string {
  return c.mode === 'llm' ? 'llm' : `slm:${c.model}`
}

export function decode(raw: string | null): Choice | null {
  if (raw === 'llm') return { mode: 'llm' }
  if (raw?.startsWith('slm:') && raw.length > 4) return { mode: 'slm', model: raw.slice(4) }
  return null
}

export function sameChoice(a: Choice | null, b: Choice | null): boolean {
  return !!a && !!b && encode(a) === encode(b)
}

export interface Resolved {
  choice: Choice | null
  /** True when a message can be sent with this choice now. */
  ready: boolean
  /** Why it cannot answer, shown to the user. */
  problem?: string
}

function entry(models: Models, mode: Mode) {
  return models.models.find((m) => m.mode === mode)
}

/** Can this choice answer now? Undefined means yes; otherwise the reason. */
export function problemOf(choice: Choice, models: Models): string | undefined {
  if (choice.mode === 'llm') {
    const llm = entry(models, 'llm')
    if (!llm) return 'Gemini is not configured on the server.'
    return llm.available ? undefined : `Gemini cannot answer now (${llm.detail ?? 'unavailable'}).`
  }
  if (!models.local_models.some((m) => m.name === choice.model)) {
    return `${choice.model} is not available in Ollama any more. Choose another model.`
  }
  const slm = entry(models, 'slm')
  return slm && !slm.available ? `The local models cannot answer now (${slm.detail ?? 'unavailable'}).` : undefined
}

/** Was this model measured in Phase 3? (The server's EVALUATED_MODELS, Task 4.19d.) */
export function isEvaluated(c: Choice, models: Models): boolean {
  if (c.mode === 'llm') return entry(models, 'llm')?.evaluated ?? false
  return models.local_models.some((m) => m.name === c.model && m.evaluated)
}

/**
 * For a first visit (no saved choice): the server's default mode, with an EVALUATED model.
 * Task 4.19d: the server's default local model is used only if it was evaluated; otherwise the
 * first evaluated local model. Only when no model at all was evaluated (a development setup)
 * is the server's default used as before.
 */
export function defaultChoice(models: Models): Choice | null {
  const local = models.local_models
  const llm = entry(models, 'llm')
  const evaluatedLocal = local.find((m) => m.default && m.evaluated) ?? local.find((m) => m.evaluated)
  // Task 4.20: Gemini only when this user may use it now (the server says "Ask an administrator
  // for Gemini access" otherwise). This is the FIRST visit only; a saved choice is never changed.
  const llmReady = !!llm?.evaluated && llm.available
  if (models.default === 'llm' && llmReady) return { mode: 'llm' }
  if (evaluatedLocal) return { mode: 'slm', model: evaluatedLocal.name }
  if (llmReady) return { mode: 'llm' }
  const localDefault = local.find((m) => m.default) ?? local[0]
  if (models.default === 'llm' && llm) return { mode: 'llm' }
  if (localDefault) return { mode: 'slm', model: localDefault.name }
  return llm ? { mode: 'llm' } : null
}

export function resolveChoice(saved: Choice | null, models: Models | undefined): Resolved {
  if (!models) return { choice: saved, ready: false }
  const choice = saved ?? defaultChoice(models)
  if (!choice) return { choice: null, ready: false, problem: 'No model can answer now.' }
  const problem = problemOf(choice, models)
  return { choice, ready: !problem, problem }
}

/** What a message sends: Gemini has no model name; a local model always names itself. */
export function sendFields(c: Choice): { mode: Mode; model?: string } {
  return c.mode === 'llm' ? { mode: 'llm' } : { mode: 'slm', model: c.model }
}

export function label(c: Choice): string {
  return c.mode === 'llm' ? 'Gemini' : c.model
}

/** "17 of 20 left today, resets 4:00 pm" (the reset in the user's local time). */
export function quotaText(models: Models, locale?: string): string | undefined {
  const q = entry(models, 'llm')?.quota
  if (!q) return undefined
  const left = q.limit !== null ? `${q.remaining} of ${q.limit} left today` : `${q.remaining} left today`
  if (!q.resets_at) return left
  const at = new Date(q.resets_at)
  if (Number.isNaN(at.getTime())) return left
  return `${left}, resets ${at.toLocaleTimeString(locale, { hour: 'numeric', minute: '2-digit' })}`
}
