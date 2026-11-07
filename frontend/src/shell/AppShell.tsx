/**
 * Task 4.13: the signed-in layout: sidebar on the left, the page on the right.
 * On small screens the sidebar becomes a drawer. Ctrl+B (Cmd+B) toggles it;
 * the choice is remembered in localStorage.
 *
 * Task 4.19b: the open/close button lives in the sidebar; the header has one only on phones,
 * where the sidebar is a drawer. The page title is read aloud but not shown.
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
  // Task 4.19b: not shown (the user found it confusing above the chat); still the page's heading
  // for screen readers, and the browser tab title.
  return <h1 className="sr-only">{title}</h1>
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
          <SidebarTrigger aria-label="Open sidebar" className="size-9 rounded-full md:hidden" />
          <ModelPicker />
          <PageTitleSlot />
          <div className="ml-auto"><HeaderAvatar /></div>
        </header>
        <div id="main" tabIndex={-1} className="flex min-h-0 flex-1 flex-col outline-none">
          <Outlet />
        </div>
      </SidebarInset>
    </SidebarProvider>
  )
}
