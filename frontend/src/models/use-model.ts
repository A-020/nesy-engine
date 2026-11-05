/**
 * Task 4.16: the model menu's data (GET /api/models) and the user's choice.
 * The models are refreshed after every answer (the Gemini quota changes) and
 * when the window regains focus.
 */
import { useQuery } from '@tanstack/react-query'
import { useSyncExternalStore } from 'react'

import { api, queryKeys } from '@/api'
import { MODEL_KEY, decode, encode, resolveChoice } from './choice'
import type { Choice, Resolved } from './choice'

const listeners = new Set<() => void>()
// Fallback when localStorage is unavailable (private mode).
let memory: string | null = null

function readRaw(): string | null {
  try {
    return localStorage.getItem(MODEL_KEY)
  } catch {
    return null
  }
}

export function saveChoice(c: Choice): void {
  try {
    localStorage.setItem(MODEL_KEY, encode(c))
  } catch {
    // private mode: the choice lasts until the tab closes (kept in memory)
  }
  memory = encode(c)
  listeners.forEach((l) => l())
}

function useSaved(): Choice | null {
  const raw = useSyncExternalStore(
    (l) => { listeners.add(l); return () => listeners.delete(l) },
    () => readRaw() ?? memory,
  )
  return decode(raw)
}

export function useModels() {
  return useQuery({
    queryKey: queryKeys.models,
    queryFn: ({ signal }) => api.models.list(signal),
    staleTime: 15_000,
    refetchOnWindowFocus: true,
  })
}

/** The model the next message will use, and whether it can answer now. */
export function useActiveModel(): Resolved & { models: ReturnType<typeof useModels> } {
  const models = useModels()
  const saved = useSaved()
  return { ...resolveChoice(saved, models.data), models }
}

/** Only for tests. */
export function resetChoiceMemory(): void {
  memory = null
  listeners.forEach((l) => l())
}
