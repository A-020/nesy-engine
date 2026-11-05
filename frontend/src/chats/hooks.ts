/**
 * Task 4.13: chat history data for the sidebar (Task 4.4 endpoints).
 *
 * The server orders the list (pinned first, then most recently active) and
 * pages it with limit and offset. The sidebar keeps that order. Each change
 * (rename, pin, delete) refreshes every list query, so search results and
 * the full list stay correct.
 */
import { keepPreviousData, useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query'

import { api, queryKeys } from '@/api'
import type { Conversation, ConversationDetail } from '@/api'

export const PAGE_SIZE = 30
export const SEARCH_MAX = 100 // the backend's limit for q

export function useChatList(search: string) {
  const q = search.trim().slice(0, SEARCH_MAX)
  const query = useInfiniteQuery({
    queryKey: queryKeys.conversations.list({ q }),
    queryFn: ({ pageParam, signal }) =>
      api.conversations.list({ q: q || undefined, limit: PAGE_SIZE, offset: pageParam }, signal),
    initialPageParam: 0,
    getNextPageParam: (last) => {
      const next = last.offset + last.items.length
      return next < last.total ? next : undefined
    },
    placeholderData: keepPreviousData, // keep the old list while a new search loads
  })
  // Offset paging can repeat an item if the list changed between pages: keep the first.
  const seen = new Set<string>()
  const items: Conversation[] = []
  for (const page of query.data?.pages ?? []) {
    for (const c of page.items) {
      if (!seen.has(c.id)) {
        seen.add(c.id)
        items.push(c)
      }
    }
  }
  const total = query.data?.pages.at(-1)?.total ?? 0
  return { ...query, items, total, q }
}

function useChatUpdate<V>(fn: (vars: V) => Promise<Conversation>) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: (chat) => {
      qc.setQueryData<ConversationDetail>(queryKeys.conversations.detail(chat.id),
        (old) => (old ? { ...old, ...chat } : old))
    },
    onSettled: () => qc.invalidateQueries({ queryKey: queryKeys.conversations.all }),
  })
}

export function useRenameChat() {
  return useChatUpdate(({ id, title }: { id: string; title: string }) =>
    api.conversations.update(id, { title }))
}

export function usePinChat() {
  return useChatUpdate(({ id, pinned }: { id: string; pinned: boolean }) =>
    api.conversations.update(id, { pinned }))
}

export function useDeleteChat() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => api.conversations.remove(id),
    onSuccess: (_v, id) => qc.removeQueries({ queryKey: queryKeys.conversations.detail(id) }),
    onSettled: () => qc.invalidateQueries({ queryKey: queryKeys.conversations.all }),
  })
}
