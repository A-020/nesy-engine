/**
 * Task 4.13: the account menu at the bottom of the sidebar: theme, admin page, sign out.
 * Task 4.19a: the same menu also opens from a round avatar in the header (top right).
 */
import { ChevronsUpDown, LogOut, Monitor, Moon, ShieldCheck, Sun, UserPen } from 'lucide-react'
import { useState } from 'react'
import type * as React from 'react'
import { Link, useNavigate } from 'react-router'

import { useLogout, useMe } from '@/auth/hooks'
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuRadioGroup,
  DropdownMenuRadioItem, DropdownMenuSeparator, DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { SidebarMenu, SidebarMenuButton, SidebarMenuItem } from '@/components/ui/sidebar'
import { initials } from '@/lib/text'
import { THEMES, useTheme } from '@/theme/theme'
import { ProfileDialog } from './ProfileDialog'
import type { Theme } from '@/theme/theme'

const THEME_ICON = { light: Sun, dark: Moon, system: Monitor } as const

export function UserMenu() {
  const me = useMe().data
  const [editing, setEditing] = useState(false)
  if (!me) return null

  return (
    <SidebarMenu>
      <SidebarMenuItem>
        <DropdownMenu modal={false}>
          <DropdownMenuTrigger asChild>
            {/* The visible name and email ARE the accessible name (WCAG 2.5.3, Label in Name),
                so voice control users can say what they see; "account menu" is added for context. */}
            <SidebarMenuButton size="lg">
              <span aria-hidden className="bg-sidebar-primary text-sidebar-primary-foreground flex size-8 shrink-0 items-center justify-center rounded-full text-xs font-semibold">
                {initials(me.display_name)}
              </span>
              <span className="grid flex-1 text-left text-sm leading-tight">
                <span className="truncate font-medium">{me.display_name}</span>{' '}
                <span className="text-muted-foreground truncate text-xs">{me.email}</span>
                <span className="sr-only">, account menu</span>
              </span>
              <ChevronsUpDown className="ml-auto" aria-hidden />
            </SidebarMenuButton>
          </DropdownMenuTrigger>
          <AccountMenuContent side="top" align="start" className="w-(--radix-dropdown-menu-trigger-width) min-w-56"
                              onEditProfile={() => setEditing(true)} />
        </DropdownMenu>
        <ProfileDialog user={me} open={editing} onClose={() => setEditing(false)} />
      </SidebarMenuItem>
    </SidebarMenu>
  )
}


/** The menu itself, shared by the sidebar footer and the header avatar. */
function AccountMenuContent({ onEditProfile, ...props }: React.ComponentProps<typeof DropdownMenuContent> & {
  onEditProfile: () => void
}) {
  const me = useMe().data
  const logout = useLogout()
  const navigate = useNavigate()
  const { theme, setTheme } = useTheme()
  if (!me) return null

  async function signOut() {
    try {
      await logout.mutateAsync()
    } finally {
      navigate('/login', { replace: true }) // plain /login: no ?next for the next person
    }
  }

  return (
    <DropdownMenuContent {...props}>
            <DropdownMenuLabel className="text-muted-foreground text-xs font-normal">
              {me.role === 'admin' ? 'Administrator' : 'User'}
            </DropdownMenuLabel>
            {/* Task 4.19c: change your display name (the dialog is rendered outside the menu) */}
            <DropdownMenuItem onSelect={onEditProfile}>
              <UserPen aria-hidden /> Edit profile
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuLabel className="text-xs">Theme</DropdownMenuLabel>
            <DropdownMenuRadioGroup value={theme} onValueChange={(v) => setTheme(v as Theme)}>
              {THEMES.map(({ value, label }) => {
                const Icon = THEME_ICON[value]
                return (
                  <DropdownMenuRadioItem key={value} value={value} onSelect={(e) => e.preventDefault()}>
                    <Icon aria-hidden /> {label}
                  </DropdownMenuRadioItem>
                )
              })}
            </DropdownMenuRadioGroup>
            {me.role === 'admin' && (
              <>
                <DropdownMenuSeparator />
                <DropdownMenuItem asChild>
                  <Link to="/admin"><ShieldCheck aria-hidden /> Admin page</Link>
                </DropdownMenuItem>
              </>
            )}
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={() => void signOut()} disabled={logout.isPending}>
              <LogOut aria-hidden /> Sign out
            </DropdownMenuItem>
          </DropdownMenuContent>
  )
}

/** Task 4.19a: the round avatar in the header, as in chatbot interfaces. */
export function HeaderAvatar() {
  const me = useMe().data
  const [editing, setEditing] = useState(false)
  if (!me) return null
  return (
    <>
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <button type="button" aria-label={`Account menu for ${me.display_name}`}
                className="ring-brand border-2 focus-visible:ring-ring/50 flex size-9 shrink-0 items-center justify-center rounded-full text-xs font-semibold outline-none focus-visible:ring-[3px]">
          <span aria-hidden>{initials(me.display_name)}</span>
        </button>
      </DropdownMenuTrigger>
      <AccountMenuContent side="bottom" align="end" className="min-w-56" onEditProfile={() => setEditing(true)} />
    </DropdownMenu>
    <ProfileDialog user={me} open={editing} onClose={() => setEditing(false)} />
    </>
  )
}
