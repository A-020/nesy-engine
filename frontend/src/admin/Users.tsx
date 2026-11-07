/**
 * Task 4.18: accounts. Search by name or email; make or remove an admin;
 * disable or enable an account. Every change is confirmed first and says what
 * it does. The server refuses changes to your own account (and keeps at least
 * one active admin), so your own row has no actions.
 *
 * Task 4.20: Gemini (the shared daily quota) only for admins and approved users. Admins show
 * "Always"; for other users Approve or Withdraw, confirmed like the other changes.
 */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { toast } from 'sonner'

import { api, isApiError } from '@/api'
import type { AdminUser, AdminUserUpdateBody } from '@/api'
import { useMe } from '@/auth/hooks'
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useDebounced } from '@/hooks/use-debounced'

const PAGE = 50

interface Change {
  user: AdminUser
  body: AdminUserUpdateBody
  title: string
  text: string
  action: string
  danger: boolean
}

function changeFor(user: AdminUser, kind: 'role' | 'active' | 'gemini'): Change {
  if (kind === 'gemini') {
    return user.gemini
      ? { user, body: { gemini: false }, title: `Withdraw Gemini from ${user.display_name}?`, action: 'Withdraw Gemini',
          danger: true, text: 'They can still use the local model. Their earlier answers are kept.' }
      : { user, body: { gemini: true }, title: `Approve Gemini for ${user.display_name}?`, action: 'Approve Gemini',
          danger: false, text: 'They can choose Gemini in the model menu. Gemini has a shared limit of 20 requests a day for everyone.' }
  }
  if (kind === 'role') {
    return user.role === 'admin'
      ? { user, body: { role: 'user' }, title: `Remove admin from ${user.display_name}?`, action: 'Remove admin',
          danger: true, text: 'They keep their account and chats, but lose the admin page and the run export.' }
      : { user, body: { role: 'admin' }, title: `Make ${user.display_name} an admin?`, action: 'Make admin',
          danger: false, text: 'Admins can see every user, change accounts and export every run, which contains every user’s questions.' }
  }
  return user.is_active
    ? { user, body: { is_active: false }, title: `Disable ${user.display_name}?`, action: 'Disable',
        danger: true, text: 'They are signed out at once and cannot sign in again until the account is enabled. Their chats and runs are kept.' }
    : { user, body: { is_active: true }, title: `Enable ${user.display_name}?`, action: 'Enable',
        danger: false, text: 'They can sign in again.' }
}

function date(iso: string | null): string {
  return iso ? new Date(iso).toLocaleDateString() : 'never'
}

export function Users() {
  const me = useMe().data
  const qc = useQueryClient()
  const [search, setSearch] = useState('')
  const q = useDebounced(search).trim()
  const [limit, setLimit] = useState(PAGE)
  const [change, setChange] = useState<Change | null>(null)

  const users = useQuery({
    queryKey: ['admin', 'users', q, limit],
    queryFn: ({ signal }) => api.admin.users({ q: q || undefined, limit }, signal),
    placeholderData: keepPreviousData,
  })
  const update = useMutation({
    mutationFn: (c: Change) => api.admin.updateUser(c.user.id, c.body),
    onSuccess: (u, c) => {
      toast.success(`${u.display_name}: ${c.action.toLowerCase()} done`)
      void qc.invalidateQueries({ queryKey: ['admin'] })
    },
    onError: (e) => toast.error(isApiError(e) ? e.message : 'The account could not be changed.'),
    onSettled: () => setChange(null),
  })

  return (
    <section aria-labelledby="h-users" className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <h2 id="h-users" className="font-semibold">Users</h2>
        <Input type="search" aria-label="Search users" placeholder="Search by name or email" value={search}
               maxLength={100} onChange={(e) => { setSearch(e.target.value); setLimit(PAGE) }} className="h-8 w-64" />
        {users.data && (
          <span className="text-muted-foreground text-xs" aria-live="polite">
            {users.data.total} user{users.data.total === 1 ? '' : 's'}{q ? ` matching "${q}"` : ''}
          </span>
        )}
      </div>

      {users.isError && (
        <div role="alert" className="flex items-center gap-2 text-sm">
          {isApiError(users.error) ? users.error.message : 'The users could not be loaded.'}
          <Button size="sm" variant="outline" onClick={() => users.refetch()}>Try again</Button>
        </div>
      )}

      {users.data && (
        <div tabIndex={0} role="region" aria-label="User accounts, scrolls sideways on small screens"
             className="focus-visible:ring-ring/50 overflow-x-auto rounded-lg border outline-none focus-visible:ring-2">
          <table className="w-full min-w-[50rem] text-left text-sm">
            <caption className="sr-only">User accounts</caption>
            <thead className="bg-muted/40 text-muted-foreground text-xs">
              <tr>
                <th scope="col" className="p-2">Name</th>
                <th scope="col">Role</th>
                <th scope="col">Status</th>
                <th scope="col">Gemini</th>
                <th scope="col" className="text-right">Chats</th>
                <th scope="col" className="text-right">Runs</th>
                <th scope="col" className="pl-4">Joined</th>
                <th scope="col">Last sign-in</th>
                <th scope="col" className="p-2 text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {users.data.items.map((u) => {
                const self = u.id === me?.id
                return (
                  <tr key={u.id} className="border-t">
                    <td className="p-2">
                      <p className="font-medium">{u.display_name}</p>
                      <p className="text-muted-foreground text-xs">{u.email}</p>
                    </td>
                    <td>{u.role === 'admin' ? <Badge>Admin</Badge> : <span className="text-muted-foreground">User</span>}</td>
                    <td>{u.is_active ? 'Active' : <Badge variant="destructive">Disabled</Badge>}</td>
                    <td>
                      {u.role === 'admin' ? (
                        <span className="text-muted-foreground text-xs">Always</span>
                      ) : self ? (
                        <span>{u.gemini ? 'Approved' : 'No'}</span>
                      ) : (
                        <Button size="sm" variant={u.gemini ? 'ghost' : 'outline'} onClick={() => setChange(changeFor(u, 'gemini'))}
                                aria-label={`${u.gemini ? 'Withdraw Gemini from' : 'Approve Gemini for'} ${u.display_name}`}>
                          {u.gemini ? 'Withdraw' : 'Approve'}
                        </Button>
                      )}
                    </td>
                    <td className="text-right tabular-nums">{u.chats}</td>
                    <td className="text-right tabular-nums">{u.runs}</td>
                    <td className="pl-4">{date(u.created_at)}</td>
                    <td>{date(u.last_login_at)}</td>
                    <td className="p-2 text-right">
                      {self ? (
                        <span className="text-muted-foreground text-xs">You</span>
                      ) : (
                        <span className="inline-flex gap-1">
                          <Button size="sm" variant="outline" onClick={() => setChange(changeFor(u, 'role'))}
                                  aria-label={`${u.role === 'admin' ? 'Remove admin from' : 'Make admin:'} ${u.display_name}`}>
                            {u.role === 'admin' ? 'Remove admin' : 'Make admin'}
                          </Button>
                          <Button size="sm" variant={u.is_active ? 'ghost' : 'outline'} onClick={() => setChange(changeFor(u, 'active'))}
                                  aria-label={`${u.is_active ? 'Disable' : 'Enable'} ${u.display_name}`}>
                            {u.is_active ? 'Disable' : 'Enable'}
                          </Button>
                        </span>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          {users.data.items.length === 0 && <p className="text-muted-foreground p-3 text-sm">No users match.</p>}
        </div>
      )}
      {users.data && users.data.items.length < users.data.total && (
        <Button variant="ghost" size="sm" onClick={() => setLimit((l) => l + PAGE)} disabled={users.isFetching}>
          Show more users
        </Button>
      )}

      <AlertDialog open={!!change} onOpenChange={(open) => !open && !update.isPending && setChange(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{change?.title}</AlertDialogTitle>
            <AlertDialogDescription>{change?.text}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={update.isPending}>Cancel</AlertDialogCancel>
            <AlertDialogAction variant={change?.danger ? 'destructive' : 'default'} disabled={update.isPending}
                               onClick={(e) => { e.preventDefault(); if (change) update.mutate(change) }}>
              {update.isPending ? 'Saving...' : change?.action}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  )
}
