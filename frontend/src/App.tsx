/**
 * Routes.
 *   /login, /register   guests only (Task 4.12)
 *   /status             backend status, public (Task 4.11)
 *   everything else     signed in only; the app shell arrives in Task 4.13
 */
import { createBrowserRouter } from 'react-router'
import type { RouteObject } from 'react-router'

import { GuestOnly, RequireAuth } from '@/auth/guards'
import { LoginPage } from '@/pages/auth/LoginPage'
import { RegisterPage } from '@/pages/auth/RegisterPage'
import { HomePlaceholder } from '@/pages/HomePlaceholder'
import { SetupStatus } from '@/pages/SetupStatus'

export const routes: RouteObject[] = [
  { path: '/login', element: <GuestOnly><LoginPage /></GuestOnly> },
  { path: '/register', element: <GuestOnly><RegisterPage /></GuestOnly> },
  { path: '/status', element: <SetupStatus /> },
  { element: <RequireAuth />, children: [{ path: '*', element: <HomePlaceholder /> }] },
]

export const router = createBrowserRouter(routes)
