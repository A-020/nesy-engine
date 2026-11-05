import { useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'

import { THEME_KEY, ThemeContext, applyTheme, readTheme, resolve, systemDark } from './theme'
import type { Theme } from './theme'

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<Theme>(readTheme)
  const [dark, setDark] = useState(systemDark)

  useEffect(() => {
    const mql = window.matchMedia?.('(prefers-color-scheme: dark)')
    if (!mql) return
    const onChange = () => setDark(mql.matches)
    mql.addEventListener('change', onChange)
    return () => mql.removeEventListener('change', onChange)
  }, [])

  const resolved = resolve(theme, dark)
  useEffect(() => applyTheme(resolved), [resolved])

  const value = useMemo(() => ({
    theme,
    resolved,
    setTheme: (t: Theme) => {
      setThemeState(t)
      try {
        localStorage.setItem(THEME_KEY, t)
      } catch {
        // private mode: the choice lasts until the tab closes
      }
    },
  }), [theme, resolved])

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
}
