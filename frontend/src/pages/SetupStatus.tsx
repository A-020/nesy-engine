/** Task 4.11: shows that the browser, the Vite proxy, FastAPI and the typed client work together. */
import { useQuery } from '@tanstack/react-query'

import { api, isApiError, queryKeys } from '@/api'
import { Button } from '@/components/ui/button'

export function SetupStatus() {
  const health = useQuery({ queryKey: queryKeys.health, queryFn: ({ signal }) => api.health.get(signal) })

  return (
    <main className="mx-auto flex min-h-svh max-w-xl flex-col justify-center gap-6 p-6">
      <header>
        <h1 className="text-2xl font-semibold">NeSy Security Assistant</h1>
        <p className="text-muted-foreground text-sm">Frontend setup (Task 4.11)</p>
      </header>

      <section aria-live="polite" className="rounded-lg border p-4">
        <h2 className="mb-2 font-medium">Backend</h2>
        {health.isPending && <p>Checking the backend...</p>}
        {health.isError && (
          <p className="text-destructive">
            {isApiError(health.error) ? health.error.message : 'Unknown error'}
          </p>
        )}
        {health.data && (
          <>
            <p>
              Status: <strong>{health.data.status}</strong> ({health.data.environment})
            </p>
            <ul className="mt-2 space-y-1 text-sm">
              {Object.entries(health.data.checks).map(([name, check]) => (
                <li key={name}>
                  {check.ok ? 'OK' : 'FAILED'}: {name}
                  {check.detail ? ` (${check.detail})` : ''}
                </li>
              ))}
            </ul>
          </>
        )}
      </section>

      <Button onClick={() => health.refetch()} disabled={health.isFetching} className="self-start">
        Check again
      </Button>
    </main>
  )
}
