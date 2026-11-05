/**
 * Routes.
 *   /login, /register   guests only (Task 4.12)
 *   /status             backend status, public (Task 4.11)
 *   /                   new chat, inside the app shell (Task 4.13)
 *   /chat/:id           an open chat (Task 4.13; chat view in 4.14)
 */
import { createBrowserRouter } from 'react-router'
import type { RouteObject } from 'react-router'

import { GuestOnly, RequireAuth } from '@/auth/guards'
import { LoginPage } from '@/pages/auth/LoginPage'
import { RegisterPage } from '@/pages/auth/RegisterPage'
import { ChatPage } from '@/pages/ChatPage'
import { NewChatPage } from '@/pages/NewChatPage'
import { NotFoundPage } from '@/pages/NotFoundPage'
import { SetupStatus } from '@/pages/SetupStatus'
import { AppShell } from '@/shell/AppShell'

export const routes: RouteObject[] = [
  { path: '/login', element: <GuestOnly><LoginPage /></GuestOnly> },
  { path: '/register', element: <GuestOnly><RegisterPage /></GuestOnly> },
  { path: '/status', element: <SetupStatus /> },
  {
    element: <RequireAuth />,
    children: [{
      element: <AppShell />,
      children: [
        { index: true, element: <NewChatPage /> },
        { path: 'chat/:id', element: <ChatPage /> },
        { path: '*', element: <NotFoundPage /> },
      ],
    }],
  },
]

export const router = createBrowserRouter(routes)
