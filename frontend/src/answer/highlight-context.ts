import { createContext, useContext } from 'react'

export interface Highlight {
  active: string[]
  setActive: (rules: string[]) => void
}

export const HighlightContext = createContext<Highlight>({ active: [], setActive: () => {} })

export function useHighlight(): Highlight {
  return useContext(HighlightContext)
}
