/**
 * Task 4.13: the current page's title, shown in the shell header and the
 * browser tab. A page calls usePageTitle("..."); the header reads it.
 */
import { useEffect, useSyncExternalStore } from 'react'

const APP = 'NeSy Security Assistant'
let current = ''
const listeners = new Set<() => void>()

function set(title: string) {
  current = title
  document.title = title ? `${title} | ${APP}` : APP
  listeners.forEach((l) => l())
}

export function usePageTitle(title: string): void {
  useEffect(() => {
    set(title)
    return () => set('')
  }, [title])
}

export function useCurrentTitle(): string {
  return useSyncExternalStore(
    (l) => { listeners.add(l); return () => listeners.delete(l) },
    () => current,
  )
}
