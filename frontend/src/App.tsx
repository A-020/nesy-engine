/**
 * Task 4.11: routes. Only a setup status page for now; the login and register
 * pages (4.12), the app shell (4.13) and the chat view (4.14) replace it.
 */
import { createBrowserRouter } from 'react-router'

import { SetupStatus } from '@/pages/SetupStatus'

export const router = createBrowserRouter([{ path: '*', element: <SetupStatus /> }])
