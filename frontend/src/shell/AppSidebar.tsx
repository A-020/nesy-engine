/**
 * Task 4.13: the sidebar: New chat, search, chat history and the account menu.
 *
 * Search asks the server (titles and message text, Task 4.4) 300 ms after
 * typing stops. Ctrl+K (Cmd+K on a Mac) focuses the search box; Escape clears it.
 * "New chat" opens the empty chat page: a chat is only created when its first
 * message is sent (Task 4.14), so the history never fills with empty chats.
 *
 * Task 4.19b: the sidebar holds its own open/close button (top left). Closed on a desktop, it
 * becomes a narrow rail of icons (open, new chat, search, account), as in chatbot interfaces.
 * New chat and search are the same size. No logo beside the name.
 */
import { PanelLeft, Search, SquarePen, X } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useMatch, useNavigate } from 'react-router'

import { DeleteDialog, RenameDialog } from '@/chats/ChatDialogs'
import type { ChatAction } from '@/chats/ChatDialogs'
import { groupChats } from '@/chats/group'
import { SEARCH_MAX, useChatList } from '@/chats/hooks'
import { Button } from '@/components/ui/button'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import {
  Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupContent, SidebarGroupLabel,
  SidebarHeader, SidebarInput, SidebarMenu, SidebarMenuButton, SidebarMenuItem,
  SidebarMenuSkeleton, useSidebar,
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
  const { isMobile, setOpen, setOpenMobile, state, toggleSidebar } = useSidebar()

  const openSearch = useCallback(() => {
    if (isMobile) setOpenMobile(true)
    else setOpen(true)
    window.setTimeout(() => searchRef.current?.focus(), 0)
  }, [isMobile, setOpen, setOpenMobile])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() === 'k' && (e.ctrlKey || e.metaKey)) {
        e.preventDefault()
        openSearch()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [openSearch])

  const closeOnPhone = () => isMobile && setOpenMobile(false)
  const toggleLabel = isMobile ? 'Close sidebar'
    : state === 'expanded' ? 'Close sidebar (Ctrl+B)' : 'Open sidebar (Ctrl+B)'
  const toggle = (
    <button type="button" onClick={toggleSidebar} aria-label={toggleLabel}
            className="hover:bg-sidebar-accent focus-visible:ring-sidebar-ring flex size-8 shrink-0 items-center justify-center rounded-full outline-none focus-visible:ring-2">
      <PanelLeft aria-hidden className="size-4" />
    </button>
  )

  const groups = groupChats(list.items)
  const searching = list.q.length > 0

  return (
    <Sidebar collapsible="icon">
      <SidebarHeader className="gap-2">
        <div className="flex h-10 items-center gap-1">
          {/* A tooltip helps a pointer; on phones the drawer focuses this button when it opens,
              so a tooltip would cover the title. */}
          {isMobile ? toggle : (
            <Tooltip>
              <TooltipTrigger asChild>{toggle}</TooltipTrigger>
              <TooltipContent side="right">{toggleLabel}</TooltipContent>
            </Tooltip>
          )}
          <Link to="/" onClick={closeOnPhone}
                className="focus-visible:ring-sidebar-ring truncate rounded-md px-1 text-sm font-semibold outline-none focus-visible:ring-2 group-data-[collapsible=icon]:hidden">
            NeSy Security Assistant
          </Link>
        </div>

        {/* Open: a New chat button and a search box of the same size. */}
        <div className="space-y-2 group-data-[collapsible=icon]:hidden">
          <Link to="/" onClick={closeOnPhone}
                className="hover:bg-sidebar-accent focus-visible:ring-sidebar-ring bg-background/40 flex h-9 w-full items-center gap-2 rounded-full border pl-2.5 pr-3 text-sm outline-none focus-visible:ring-2 dark:bg-transparent">
            <SquarePen aria-hidden className="size-4" /> New chat
          </Link>
          <div role="search" className="relative">
            <Search aria-hidden className="text-muted-foreground pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2" />
            <SidebarInput
              ref={searchRef}
              type="search"
              aria-label="Search chats"
              placeholder="Search chats (Ctrl+K)"
              value={search}
              maxLength={SEARCH_MAX}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => e.key === 'Escape' && setSearch('')}
              className="h-9 rounded-full pr-8 pl-8.5"
            />
            {search && (
              <button type="button" aria-label="Clear search" onClick={() => { setSearch(''); searchRef.current?.focus() }}
                      className="text-muted-foreground hover:text-foreground absolute top-1/2 right-2.5 -translate-y-1/2">
                <X className="size-4" />
              </button>
            )}
          </div>
        </div>

        {/* Closed (desktop): the same actions as icons. */}
        <SidebarMenu className="hidden group-data-[collapsible=icon]:flex">
          <SidebarMenuItem>
            <SidebarMenuButton asChild tooltip="New chat" className="rounded-full">
              <Link to="/"><SquarePen aria-hidden /><span>New chat</span></Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
          <SidebarMenuItem>
            <SidebarMenuButton tooltip="Search chats (Ctrl+K)" onClick={openSearch} className="rounded-full">
              <Search aria-hidden /><span>Search chats</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>

      <SidebarContent role="navigation" aria-label="Chat history" className="group-data-[collapsible=icon]:invisible">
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

      <RenameDialog chat={action?.kind === 'rename' ? action.chat : null} onClose={() => setAction(null)} />
      <DeleteDialog chat={action?.kind === 'delete' ? action.chat : null} onClose={() => setAction(null)}
                    onDeleted={(id) => id === active && navigate('/', { replace: true })} />
    </Sidebar>
  )
}
