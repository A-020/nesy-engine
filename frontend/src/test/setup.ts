// Vitest setup: DOM matchers (toBeInTheDocument, ...) and a clean DOM after each test.
import '@testing-library/jest-dom/vitest'
import { cleanup, configure } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

import { resetSessions } from '@/chat/session'
import { resetChoiceMemory } from '@/models/use-model'

// Task 4.19b: findBy and waitFor wait up to 3 s (default 1 s). When every test file runs at once,
// a first full render can take longer than 1 s; a passing test is not slowed by this.
configure({ asyncUtilTimeout: 3000 })

afterEach(() => {
  cleanup()
  resetSessions()
  resetChoiceMemory()
  vi.unstubAllGlobals()
  if (typeof localStorage !== 'undefined') localStorage.clear()
  if (typeof document !== 'undefined') document.documentElement.className = ''
})

if (typeof window !== 'undefined') {
  // jsdom has no matchMedia: report a wide screen in light mode, like a desktop browser.
  if (!window.matchMedia) {
    window.matchMedia = (query: string) => ({
      matches: false, media: query, onchange: null,
      addEventListener: () => {}, removeEventListener: () => {},
      addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false,
    }) as MediaQueryList
  }
  // jsdom has no ResizeObserver (used by Radix menus).
  window.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver
  // Radix calls these on menu items; jsdom does not implement them.
  Element.prototype.scrollIntoView ??= () => {}
  Element.prototype.hasPointerCapture ??= () => false
  Element.prototype.releasePointerCapture ??= () => {}
}
