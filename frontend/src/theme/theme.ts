/**
 * Task 4.13: light, dark or system theme.
 *
 * The choice is kept in localStorage ("nesy-theme"). "system" follows the
 * operating system and changes with it. The `dark` class on <html> switches
 * the shadcn colour variables (src/index.css). index.html applies the saved
 * theme before React loads, so the page never flashes white in dark mode.
 */
import { createContext, useContext } from 'react'

export type Theme = 'light' | 'dark' | 'system'
export type Resolved = 'light' | 'dark'

export const THEME_KEY = 'nesy-theme'
export const THEMES: { value: Theme; label: string }[] = [
  { value: 'light', label: 'Light' },
  { value: 'dark', label: 'Dark' },
  { value: 'system', label: 'System' },
]

export interface ThemeState {
  theme: Theme
  resolved: Resolved
  setTheme: (theme: Theme) => void
}

export const ThemeContext = createContext<ThemeState | null>(null)

export function useTheme(): ThemeState {
  const ctx = useContext(ThemeContext)
  if (!ctx) throw new Error('useTheme() needs <ThemeProvider>')
  return ctx
}

export function readTheme(): Theme {
  try {
    const v = localStorage.getItem(THEME_KEY)
    return v === 'light' || v === 'dark' || v === 'system' ? v : 'system'
  } catch {
    return 'system'
  }
}

export function systemDark(): boolean {
  return typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-color-scheme: dark)').matches
}

export function resolve(theme: Theme, dark = systemDark()): Resolved {
  return theme === 'system' ? (dark ? 'dark' : 'light') : theme
}

export function applyTheme(resolved: Resolved): void {
  const root = document.documentElement
  root.classList.toggle('dark', resolved === 'dark')
  root.style.colorScheme = resolved
}
