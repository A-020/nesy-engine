/**
 * Task 4.12: counts down a Retry-After (login throttling: 5 failed attempts
 * in 15 minutes). The submit button stays disabled until it reaches zero.
 */
import { useEffect, useState } from 'react'

export function useWait(): [number, (seconds: number | undefined) => void] {
  const [until, setUntil] = useState<number | null>(null)
  const [left, setLeft] = useState(0)

  useEffect(() => {
    if (until === null) return
    const tick = () => {
      const s = Math.max(0, Math.ceil((until - Date.now()) / 1000))
      setLeft(s)
      if (s === 0) setUntil(null)
    }
    tick()
    const timer = window.setInterval(tick, 1000)
    return () => window.clearInterval(timer)
  }, [until])

  const start = (seconds: number | undefined) => {
    if (seconds && seconds > 0) setUntil(Date.now() + seconds * 1000)
  }
  return [left, start]
}

export function waitText(seconds: number): string {
  if (seconds >= 60) {
    const m = Math.ceil(seconds / 60)
    return `${m} minute${m === 1 ? '' : 's'}`
  }
  return `${seconds} second${seconds === 1 ? '' : 's'}`
}
