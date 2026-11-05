/**
 * Everything the app needs around its routes: theme, server data, tooltips and
 * notices. Used by main.tsx and by the page tests, so the tests render the app
 * exactly as the browser does.
 */
import { QueryClientProvider } from '@tanstack/react-query'
import type { QueryClient } from '@tanstack/react-query'
import type { ReactNode } from 'react'

import { TooltipProvider } from '@/components/ui/tooltip'
import { Toaster } from '@/shell/Toaster'
import { ThemeProvider } from '@/theme/ThemeProvider'

export function AppProviders({ client, children }: { client: QueryClient; children: ReactNode }) {
  return (
    <ThemeProvider>
      <QueryClientProvider client={client}>
        <TooltipProvider delayDuration={300}>
          {children}
          <Toaster />
        </TooltipProvider>
      </QueryClientProvider>
    </ThemeProvider>
  )
}
