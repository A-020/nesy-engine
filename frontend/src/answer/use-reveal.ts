/**
 * Task 4.14: the typing effect for a new answer.
 *
 * The answer is complete and already checked before it arrives (the formatter
 * checks every sentence first), so this only reveals finished text. It runs
 * once, for the answer that just arrived, and takes at most about 2.5 s
 * however long the answer is. It is skipped when the user prefers reduced
 * motion, and the user can show the whole answer at once.
 */
import { useEffect, useState } from 'react'

const TICK_MS = 30
const MAX_TICKS = 80 // about 2.4 s

export function prefersReducedMotion(): boolean {
  return typeof window !== 'undefined' &&
    !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
}

export function useReveal(total: number, animate: boolean, onDone?: () => void) {
  const [shown, setShown] = useState(() => (animate && !prefersReducedMotion() ? 0 : total))
  const done = shown >= total

  useEffect(() => {
    if (done) {
      onDone?.()
      return
    }
    const step = Math.max(2, Math.ceil(total / MAX_TICKS))
    const timer = window.setInterval(() => setShown((s) => Math.min(total, s + step)), TICK_MS)
    return () => window.clearInterval(timer)
    // onDone is a callback from the parent; re-running for a new function is not wanted.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [done, total])

  return { shown, done, skip: () => setShown(total) }
}
