/** Task 4.15: the numbers of the cited sources that support sentence n (1-based). */
import type { Source } from '@/api'

export function sourceNumbers(sources: Source[], sentence: number): number[] {
  const out: number[] = []
  sources.forEach((s, i) => {
    if (s.cited && s.sentences.includes(sentence)) out.push(i + 1)
  })
  return out
}
