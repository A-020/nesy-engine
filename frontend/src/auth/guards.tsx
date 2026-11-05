/**
 * Task 4.12: route guards.
 *
 * RequireAuth  signed-in pages. Signed out: go to /login?next=<this page>.
 *              The backend cannot be reached: show a retry panel, NOT the login
 *              page, because the session may still be valid.
 * GuestOnly    the login and register pages. Signed in: go to ?next or home.
 */
import type { ReactNode } from 'react'
import { Navigate, Outlet, useLocation, useSearchParams } from 'react-router'

import { isApiError } from '@/api'
import { Button } from '@/components/ui/button'
import { useMe } from './hooks'
import { loginPath, safeNext } from './next'

function FullPage({ children, busy = false }: { children: ReactNode; busy?: boolean }) {
  return (
    <main aria-busy={busy} className="flex min-h-svh items-center justify-center p-6">
      {children}
    </main>
  )
}

export function Loading() {
  return (
    <FullPage busy>
      <p role="status" className="text-muted-foreground">Loading...</p>
    </FullPage>
  )
}

export function BackendDown({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  return (
    <FullPage>
      <div role="alert" className="max-w-sm space-y-3 text-center">
        <h1 className="text-lg font-semibold">Cannot reach the server</h1>
        <p className="text-muted-foreground text-sm">
          {isApiError(error) ? error.message : 'Something went wrong.'}
        </p>
        <Button onClick={onRetry}>Try again</Button>
      </div>
    </FullPage>
  )
}

export function RequireAuth({ children }: { children?: ReactNode }) {
  const me = useMe()
  const location = useLocation()
  if (me.isPending) return <Loading />
  if (me.isError) return <BackendDown error={me.error} onRetry={() => me.refetch()} />
  if (!me.data) return <Navigate to={loginPath(location)} replace />
  return children ?? <Outlet />
}

export function GuestOnly({ children }: { children?: ReactNode }) {
  const me = useMe()
  const [params] = useSearchParams()
  // While asking, or if the server is down, show the form: signing in will say what is wrong.
  if (me.data) return <Navigate to={safeNext(params.get('next'))} replace />
  return children ?? <Outlet />
}
