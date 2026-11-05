/**
 * Task 4.14 (with 4.6): the chat's follow-up context. Indicators found in
 * earlier answers are carried into the next assess or verify question.
 * Clear forgets them (DELETE /api/conversations/{id}/context); the messages stay.
 */
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import { api, queryKeys } from '@/api'
import { Button } from '@/components/ui/button'

export function ContextBar({ chatId, indicators }: { chatId: string; indicators: string[] }) {
  const qc = useQueryClient()
  const clear = useMutation({
    mutationFn: () => api.conversations.clearContext(chatId),
    onSuccess: (detail) => qc.setQueryData(queryKeys.conversations.detail(chatId), detail),
    onError: (e) => toast.error(e instanceof Error ? e.message : 'The context could not be cleared.'),
  })
  if (!indicators.length) return null
  return (
    // Task 4.19: one line that scrolls sideways on small screens (the bottom bar stays short);
    // wraps from the sm breakpoint up. The Clear button keeps the area keyboard-reachable.
    <div className="text-muted-foreground flex items-center gap-1 overflow-x-auto text-xs whitespace-nowrap sm:flex-wrap sm:whitespace-normal">
      <span className="shrink-0 font-medium">Follow-up questions also use:</span>
      {indicators.map((i) => <span key={i} className="bg-muted text-foreground shrink-0 rounded-full border px-2 py-0.5">{i}</span>)}
      <Button variant="ghost" size="sm" className="h-6 px-2 text-xs" disabled={clear.isPending}
              onClick={() => clear.mutate()}>
        Clear
      </Button>
    </div>
  )
}
