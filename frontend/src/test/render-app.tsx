/** Renders the real routes with the real providers at a given URL, for page tests. */
import type { ReactElement } from 'react'
import { render } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { RouterProvider, createMemoryRouter } from 'react-router'

import { createQueryClient } from '@/api'
import { routes } from '@/App'
import { AppProviders } from '@/AppProviders'

export function renderApp(path: string) {
  const client = createQueryClient()
  client.setDefaultOptions({ queries: { ...client.getDefaultOptions().queries, retryDelay: 0 } })
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const view = render(
    <AppProviders client={client}>
      <RouterProvider router={router} />
    </AppProviders>,
  )
  return { ...view, router, client, user: userEvent.setup() }
}

export function here(router: { state: { location: { pathname: string; search: string } } }): string {
  return router.state.location.pathname + router.state.location.search
}

/** Task 4.19a: one component with the app's providers (query client, tooltips, notices). */
export function renderWithProviders(ui: ReactElement) {
  const client = createQueryClient()
  return render(<AppProviders client={client}>{ui}</AppProviders>)
}
