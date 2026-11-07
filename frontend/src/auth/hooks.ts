/**
 * Task 4.12: who is signed in.
 *
 * useMe() is the single source of truth. The session is an httpOnly cookie,
 * so the page cannot read it; it asks GET /api/auth/me instead:
 *   User   signed in
 *   null   signed out (the server answered 401)
 *   error  the server could not be asked (network, 5xx): NOT treated as signed out
 */
import { queryOptions, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, isApiError, queryKeys } from '@/api'
import type { LoginBody, RegisterBody, User } from '@/api'

export const meQuery = queryOptions({
  queryKey: queryKeys.me,
  queryFn: async ({ signal }): Promise<User | null> => {
    try {
      return await api.auth.me(signal)
    } catch (e) {
      if (isApiError(e) && e.status === 401) return null
      throw e
    }
  },
  staleTime: 5 * 60_000,
})

export function useMe() {
  return useQuery(meQuery)
}

export function useLogin() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: LoginBody) => api.auth.login(body),
    onSuccess: (user) => {
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== queryKeys.me[0] })
      qc.setQueryData(queryKeys.me, user)
    },
  })
}

export function useRegister() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: RegisterBody) => api.auth.register(body),
    onSuccess: (user) => qc.setQueryData(queryKeys.me, user),
  })
}

/** Task 4.19c: change your display name; the menu, greeting and avatar update at once. */
export function useUpdateProfile() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (display_name: string) => api.auth.updateMe({ display_name }),
    onSuccess: (user) => qc.setQueryData(queryKeys.me, user),
  })
}

/** Signs out and forgets every cached chat, so the next user of this browser sees nothing. */
export function useLogout() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => api.auth.logout(),
    onSettled: () => {
      qc.clear()
      qc.setQueryData(queryKeys.me, null)
    },
  })
}
