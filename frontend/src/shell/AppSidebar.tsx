/**
 * Task 4.13: the sidebar: New chat, search, chat history and the account menu.
 *
 * Search asks the server (titles and message text, Task 4.4) 300 ms after
 * typing stops. Ctrl+K (Cmd+K on a Mac) focuses the search box; Escape clears it.
 * "New chat" opens the empty chat page: a chat is only created when its first
 * message is sent (Task 4.14), so the history never fills with empty chats.
 */
import { Search, ShieldCheck, SquarePen, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useMatch, useNavigate } from 'react-router'

import { DeleteDialog, RenameDialog } from '@/chats/ChatDialogs'
import type { ChatAction } from '@/chats/ChatDialogs'
import { groupChats } from '@/chats/group'
import { SEARCH_MAX, useChatList } from '@/chats/hooks'
import { Button } from '@/components/ui/button'
import {
  Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupContent, SidebarGroupLabel,
  SidebarHeader, SidebarInput, SidebarMenu, SidebarMenuButton, SidebarMenuItem,
  SidebarMenuSkeleton, SidebarRail, useSidebar,
} from '@/components/ui/sidebar'
import { useDebounced } from '@/hooks/use-debounced'
import { ChatItem } from './ChatItem'
import { UserMenu } from './UserMenu'

export function AppSidebar() {
  const [search, setSearch] = useState('')
  const q = useDebounced(search)
  const list = useChatList(q)
  const [action, setAction] = useState<ChatAction>(null)
  const active = useMatch('/chat/:id')?.params.id
  const navigate = useNavigate()
  const searchRef = useRef<HTMLInputElement>(null)
  const { isMobile, setOpen, setOpenMobile } = useSidebar()

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() === 'k' && (e.ctrlKey || e.metaKey)) {
        e.preventDefault()
        if (isMobile) setOpenMobile(true)
        else setOpen(true)
        window.setTimeout(() => searchRef.current?.focus(), 0)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [isMobile, setOpen, setOpenMobile])

  const groups = groupChats(list.items)
  const searching = list.q.length > 0

  return (
    <Sidebar collapsible="offcanvas">
      <SidebarHeader>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton asChild size="lg">
              <Link to="/" onClick={() => isMobile && setOpenMobile(false)}>
                <span aria-hidden className="ring-brand flex size-8 border-2 shrink-0 items-center justify-center rounded-full">
                  <ShieldCheck className="text-primary size-4!" />
                </span>
                <span className="font-semibold">NeSy Security Assistant</span>
              </Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
        {/* Task 4.19a: a pill-shaped New chat button */}
        <Button asChild variant="secondary" className="h-10 w-fit justify-start rounded-full px-4 shadow-sm">
          <Link to="/" onClick={() => isMobile && setOpenMobile(false)}>
            <SquarePen aria-hidden /> New chat
          </Link>
        </Button>
        <div role="search" className="relative">
          <Search aria-hidden className="text-muted-foreground pointer-events-none absolute top-1/2 left-2 size-4 -translate-y-1/2" />
          <SidebarInput
            ref={searchRef}
            type="search"
            aria-label="Search chats"
            placeholder="Search chats (Ctrl+K)"
            value={search}
            maxLength={SEARCH_MAX}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => e.key === 'Escape' && setSearch('')}
            className="h-9 rounded-full pr-8 pl-8"
          />
          {search && (
            <button type="button" aria-label="Clear search" onClick={() => { setSearch(''); searchRef.current?.focus() }}
                    className="text-muted-foreground hover:text-foreground absolute top-1/2 right-2 -translate-y-1/2">
              <X className="size-4" />
            </button>
          )}
        </div>
      </SidebarHeader>

      <SidebarContent role="navigation" aria-label="Chat history">
        <p className="sr-only" aria-live="polite">
          {searching && !list.isFetching ? `${list.total} chat${list.total === 1 ? '' : 's'} found` : ''}
        </p>

        {list.isPending && (
          <SidebarGroup>
            <SidebarMenu aria-busy>
              {Array.from({ length: 5 }, (_, i) => (
                <SidebarMenuItem key={i}><SidebarMenuSkeleton /></SidebarMenuItem>
              ))}
            </SidebarMenu>
          </SidebarGroup>
        )}

        {list.isError && !list.data && (
          <div role="alert" className="text-muted-foreground space-y-2 p-4 text-sm">
            <p>The chat history could not be loaded.</p>
            <Button size="sm" variant="outline" onClick={() => list.refetch()}>Try again</Button>
          </div>
        )}

        {list.data && list.items.length === 0 && (
          <p className="text-muted-foreground p-4 text-sm">
            {searching ? `No chats match "${list.q}".` : 'No chats yet. Ask a question to start one.'}
          </p>
        )}

        {groups.map((g) => (
          <SidebarGroup key={g.label}>
            <SidebarGroupLabel>{g.label}</SidebarGroupLabel>
            <SidebarGroupContent>
              <SidebarMenu>
                {g.items.map((chat) => (
                  <ChatItem key={chat.id} chat={chat} active={chat.id === active} onAction={setAction} />
                ))}
              </SidebarMenu>
            </SidebarGroupContent>
          </SidebarGroup>
        ))}

        {list.hasNextPage && (
          <div className="p-2">
            <Button variant="ghost" size="sm" className="w-full" disabled={list.isFetchingNextPage}
                    onClick={() => list.fetchNextPage()}>
              {list.isFetchingNextPage ? 'Loading...' : 'Show more chats'}
            </Button>
          </div>
        )}
      </SidebarContent>

      <SidebarFooter>
        <UserMenu />
      </SidebarFooter>
      <SidebarRail />

      <RenameDialog chat={action?.kind === 'rename' ? action.chat : null} onClose={() => setAction(null)} />
      <DeleteDialog chat={action?.kind === 'delete' ? action.chat : null} onClose={() => setAction(null)}
                    onDeleted={(id) => id === active && navigate('/', { replace: true })} />
    </Sidebar>
  )
}
