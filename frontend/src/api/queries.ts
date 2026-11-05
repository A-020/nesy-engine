/**
 * Task 4.11: TanStack Query setup shared by the pages (Tasks 4.12 to 4.18).
 *
 * Query keys live in one place, so a mutation can refresh exactly the data it
 * changed (for example, sending a message refreshes the sidebar list and the
 * Gemini quota).
 */
import { QueryClient } from '@tanstack/react-query'

import { isApiError } from './errors'
import type { ListParams } from './schemas'

export const queryKeys = {
  me: ['me'] as const,
  health: ['health'] as const,
  models: ['models'] as const,
  conversations: {
    all: ['conversations'] as const,
    list: (params: ListParams) => ['conversations', 'list', params] as const,
    detail: (id: string) => ['conversations', 'detail', id] as const,
  },
}

/** Retry only failures that a retry can fix: network errors and 5xx, at most twice. */
export function shouldRetry(failureCount: number, error: unknown): boolean {
  if (failureCount >= 2) return false
  if (!isApiError(error)) return true
  if (error.code === 'aborted' || error.code === 'bad_response') return false
  return error.status === 0 || error.status >= 500
}

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: shouldRetry, staleTime: 30_000, refetchOnWindowFocus: false },
      mutations: { retry: false }, // never repeat a POST such as sending a message
    },
  })
}
