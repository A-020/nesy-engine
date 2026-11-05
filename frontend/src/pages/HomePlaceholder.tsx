/** Task 4.12: a signed-in page until the app shell (Task 4.13) replaces it. */
import { useNavigate } from 'react-router'

import { useLogout, useMe } from '@/auth/hooks'
import { Button } from '@/components/ui/button'

export function HomePlaceholder() {
  const me = useMe()
  const logout = useLogout()
  const navigate = useNavigate()

  async function signOut() {
    try {
      await logout.mutateAsync()
    } finally {
      // Plain /login, without ?next: the next person must not land on this user's page.
      navigate('/login', { replace: true })
    }
  }

  return (
    <main className="mx-auto flex min-h-svh max-w-xl flex-col justify-center gap-4 p-6">
      <h1 className="text-2xl font-semibold">Welcome, {me.data?.display_name}</h1>
      <p className="text-muted-foreground">
        Signed in as {me.data?.email}
        {me.data?.role === 'admin' ? ' (administrator)' : ''}. The chat arrives in Task 4.14.
      </p>
      <Button variant="outline" onClick={signOut} disabled={logout.isPending} className="self-start">
        {logout.isPending ? 'Signing out...' : 'Sign out'}
      </Button>
    </main>
  )
}
