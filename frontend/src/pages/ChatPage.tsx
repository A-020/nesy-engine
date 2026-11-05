/**
 * Task 4.13: an open chat (/chat/:id). For now it shows the title and the
 * number of messages; the chat view with live stages is Task 4.14.
 * Another user's chat answers 404 (Task 4.4), so it reads "not found".
 */
import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router'

import { api, isApiError, queryKeys } from '@/api'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { usePageTitle } from '@/shell/page-title'

export function ChatPage() {
  const id = useParams().id ?? ''
  const chat = useQuery({
    queryKey: queryKeys.conversations.detail(id),
    queryFn: ({ signal }) => api.conversations.get(id, signal),
  })
  const notFound = chat.isError && isApiError(chat.error) && chat.error.code === 'not_found'
  usePageTitle(chat.data?.title ?? (notFound ? 'Chat not found' : ''))

  if (chat.isPending) {
    return (
      <div aria-busy className="mx-auto w-full max-w-3xl space-y-4 p-6">
        <Skeleton className="h-6 w-1/2" />
        <Skeleton className="h-24 w-full" />
      </div>
    )
  }
  if (notFound) {
    return (
      <section className="mx-auto max-w-md space-y-3 p-6 text-center">
        <h2 className="text-lg font-semibold">This chat is not available</h2>
        <p className="text-muted-foreground text-sm">It may have been deleted.</p>
        <Button asChild variant="outline"><Link to="/">Start a new chat</Link></Button>
      </section>
    )
  }
  if (chat.isError) {
    return (
      <section role="alert" className="mx-auto max-w-md space-y-3 p-6 text-center">
        <p>{isApiError(chat.error) ? chat.error.message : 'The chat could not be loaded.'}</p>
        <Button variant="outline" onClick={() => chat.refetch()}>Try again</Button>
      </section>
    )
  }
  const n = chat.data.messages.length
  return (
    <section className="mx-auto w-full max-w-3xl space-y-2 p-6">
      <h2 className="text-xl font-semibold">{chat.data.title}</h2>
      <p className="text-muted-foreground text-sm">
        {n} message{n === 1 ? '' : 's'}. The chat view arrives in Task 4.14.
      </p>
    </section>
  )
}
