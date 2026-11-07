/**
 * Task 4.13: the signed-in layout: sidebar on the left, the page on the right.
 * On small screens the sidebar becomes a drawer. Ctrl+B (Cmd+B) toggles it;
 * the choice is remembered in localStorage.
 *
 * Task 4.19a: header as in chatbot interfaces: the menu button and the model menu on the
 * left, the page title in the middle and the account avatar on the right. No border: the
 * header floats over the ambient background.
 */
import { Outlet } from 'react-router'

import { SIDEBAR_STORAGE_KEY, SidebarInset, SidebarProvider, SidebarTrigger } from '@/components/ui/sidebar'
import { ModelPicker } from '@/models/ModelPicker'
import { AppSidebar } from './AppSidebar'
import { HeaderAvatar } from './UserMenu'
import { useCurrentTitle } from './page-title'

function savedOpen(): boolean {
  try {
    return localStorage.getItem(SIDEBAR_STORAGE_KEY) !== 'false'
  } catch {
    return true
  }
}

function PageTitleSlot() {
  const title = useCurrentTitle()
  // Visible from medium screens; on a phone the model menu needs the room (still read aloud).
  return <h1 className="text-muted-foreground max-md:sr-only min-w-0 flex-1 truncate text-center text-sm">{title}</h1>
}

export function AppShell() {
  // Task 4.19: exactly one screen tall, so the conversation scrolls inside and the message box
  // stays at the bottom (the shadcn wrapper alone is only min-h-svh, so the whole page grew).
  return (
    <SidebarProvider defaultOpen={savedOpen()} className="h-svh overflow-hidden">
      <a href="#main" className="bg-background sr-only z-50 rounded-md px-3 py-2 focus:not-sr-only focus:fixed focus:top-2 focus:left-2">
        Skip to content
      </a>
      <AppSidebar />
      <SidebarInset className="ambient min-h-0 overflow-hidden">
        <header className="sticky top-0 z-10 flex h-14 shrink-0 items-center gap-2 px-3">
          <SidebarTrigger aria-label="Toggle sidebar (Ctrl+B)" className="size-9 rounded-full" />
          <ModelPicker />
          <PageTitleSlot />
          <div className="ml-auto md:ml-0"><HeaderAvatar /></div>
        </header>
        <div id="main" tabIndex={-1} className="flex min-h-0 flex-1 flex-col outline-none">
          <Outlet />
        </div>
      </SidebarInset>
    </SidebarProvider>
  )
}
