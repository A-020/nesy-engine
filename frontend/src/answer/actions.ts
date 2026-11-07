/**
 * Task 4.19a: what the action row under an answer does, without React:
 * the plain text for Copy and Listen, the Markdown file for Download, and how a
 * sentence was checked (for the double-check view).
 *
 * Everything is built from the answer view, so the file holds the same checked
 * sentences and the same engine results as the card.
 */
import type { AnswerView, Sentence } from '@/api'
import { INTENT_LABEL } from './format'

export type CheckKind = 'checked' | 'engine' | 'uncited'

/** How the formatter's checker accepted one sentence (language/cited_formatter.py). */
export function checkOf(s: Sentence): CheckKind {
  if (s.source === 'engine') return 'engine'
  return s.facts.length > 0 ? 'checked' : 'uncited'
}

export const CHECK_LABEL: Record<CheckKind, string> = {
  checked: 'Model wording, checked against the knowledge base facts it cites',
  engine: 'Written by the engine from the knowledge base',
  uncited: 'Cites no fact (a linking sentence)',
}

export function answerText(view: AnswerView): string {
  return (view.answer?.sentences ?? []).map((s) => s.text).join(' ')
}

/** Plain text for the clipboard: the answer, then the cited sources with their links. */
export function copyText(view: AnswerView): string {
  const cited = view.sources.filter((s) => s.cited)
  const lines = [answerText(view)]
  if (cited.length) {
    lines.push('', 'Sources:')
    cited.forEach((s, i) => lines.push(`[${i + 1}] ${s.id} ${s.title}: ${s.url}`))
  }
  return lines.join('\n')
}

const cell = (t: string) => t.replace(/\|/g, '\\|').replace(/\s+/g, ' ')

/** A Markdown record of one answer: question, answer, findings or verdict, sources, audit. */
export function markdown(view: AnswerView, at = new Date()): string {
  const out: string[] = [`# ${view.intent ? INTENT_LABEL[view.intent] : 'Answer'}`, '']
  if (view.query) out.push(`**Question:** ${view.query}`, '')
  if (view.severity?.level) out.push(`**Overall severity:** ${view.severity.level}${view.severity.score != null ? ` (${view.severity.score})` : ''}`, '')
  out.push('## Answer', '')
  for (const [i, s] of (view.answer?.sentences ?? []).entries()) {
    const marks = view.sources.filter((src) => src.cited && src.sentences.includes(i + 1))
    out.push(`- ${s.text}${marks.length ? ` (${marks.map((m) => m.id).join(', ')})` : ''}`)
  }
  if (view.findings.length) {
    out.push('', '## Findings', '', '| ID | Name | Severity | Rules |', '| --- | --- | --- | --- |')
    for (const f of view.findings) {
      out.push(`| ${f.id} | ${cell(f.name ?? '')} | ${f.severity ?? ''} | ${(f.detected_by ?? []).join(', ')} |`)
    }
  }
  if (view.verdict) {
    out.push('', '## Verdict', '', `${view.verdict.goal}: ${view.verdict.proven ? 'proven' : 'not proven'}`)
  }
  if (view.sources.length) {
    out.push('', '## Sources', '')
    for (const s of view.sources) out.push(`- ${s.id} ${s.title} (${s.publisher}): ${s.url}${s.cited ? '' : ' (used by the engine, not cited)'}`)
  }
  if (view.audit) {
    out.push('', '## Audit', '', `- Result hash: ${view.audit.result_hash ?? 'none'}`,
      `- Knowledge base fingerprint: ${view.audit.kb_fingerprint ?? 'none'}`)
  }
  out.push('', `Exported ${at.toISOString()} from the NeSy Security Assistant. Every finding comes from the knowledge base and the inference engine; the model only worded the answer.`, '')
  return out.join('\n')
}

export function fileName(view: AnswerView, at = new Date()): string {
  const day = at.toISOString().slice(0, 10)
  return `nesy-${view.intent ?? 'answer'}-${day}.md`
}

/** The clipboard API needs a secure page (https or localhost). Opened from a phone over
 *  http://<PC address> it is missing, so the older copy command is used instead. */
export async function writeClipboard(text: string): Promise<void> {
  if (window.isSecureContext !== false && navigator.clipboard?.writeText) {
    return navigator.clipboard.writeText(text)
  }
  const area = document.createElement('textarea')
  area.value = text
  area.setAttribute('readonly', '')
  area.style.position = 'fixed'
  area.style.opacity = '0'
  document.body.appendChild(area)
  area.select()
  try {
    if (!document.execCommand('copy')) throw new Error('copy refused')
  } finally {
    area.remove()
  }
}
