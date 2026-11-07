/** Task 4.13: one chat in the sidebar, with its options menu (rename, pin, delete). */
import { MoreHorizontal, Pencil, Pin, PinOff, Trash2 } from 'lucide-react'
import { NavLink } from 'react-router'
import { toast } from 'sonner'

import type { Conversation } from '@/api'
import { usePinChat } from '@/chats/hooks'
import type { ChatAction } from '@/chats/ChatDialogs'
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { SidebarMenuAction, SidebarMenuButton, SidebarMenuItem, useSidebar } from '@/components/ui/sidebar'

export function ChatItem({ chat, active, onAction }: {
  chat: Conversation
  active: boolean
  onAction: (action: ChatAction) => void
}) {
  const pin = usePinChat()
  const { isMobile, setOpenMobile } = useSidebar()

  function togglePin() {
    pin.mutate({ id: chat.id, pinned: !chat.pinned }, {
      onError: (e) => toast.error(e instanceof Error ? e.message : 'The chat could not be updated.'),
    })
  }

  return (
    <SidebarMenuItem>
      <SidebarMenuButton asChild isActive={active} tooltip={chat.title} className="rounded-full">
        <NavLink to={`/chat/${encodeURIComponent(chat.id)}`} aria-current={active ? 'page' : undefined}
                 onClick={() => isMobile && setOpenMobile(false)}>
          {chat.pinned && <Pin aria-label="Pinned" className="shrink-0" />}
          <span className="truncate">{chat.title}</span>
        </NavLink>
      </SidebarMenuButton>
      <DropdownMenu modal={false}>
        <DropdownMenuTrigger asChild>
          <SidebarMenuAction showOnHover aria-label={`Options for ${chat.title}`}>
            <MoreHorizontal />
          </SidebarMenuAction>
        </DropdownMenuTrigger>
        <DropdownMenuContent side={isMobile ? 'bottom' : 'right'} align={isMobile ? 'end' : 'start'}>
          <DropdownMenuItem onSelect={() => onAction({ kind: 'rename', chat })}>
            <Pencil /> Rename
          </DropdownMenuItem>
          <DropdownMenuItem onSelect={togglePin}>
            {chat.pinned ? <><PinOff /> Unpin</> : <><Pin /> Pin</>}
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem variant="destructive" onSelect={() => onAction({ kind: 'delete', chat })}>
            <Trash2 /> Delete
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </SidebarMenuItem>
  )
}
