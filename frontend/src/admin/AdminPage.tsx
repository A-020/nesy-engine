/**
 * Task 4.18: the admin page (/admin). Admins only: the server refuses every
 * admin request from other users (403), and the page says so instead of
 * showing empty sections.
 */
import { ShieldAlert } from 'lucide-react'

import { useMe } from '@/auth/hooks'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { usePageTitle } from '@/shell/page-title'
import { Export } from './Export'
import { Overview } from './Overview'
import { Users } from './Users'

export function AdminPage() {
  usePageTitle('Admin')
  const me = useMe().data

  if (me && me.role !== 'admin') {
    return (
      <section role="alert" className="mx-auto max-w-md space-y-2 p-6 text-center">
        <ShieldAlert aria-hidden className="text-muted-foreground mx-auto size-8" />
        <h2 className="text-lg font-semibold">Administrators only</h2>
        <p className="text-muted-foreground text-sm">Ask an administrator if you need access.</p>
      </section>
    )
  }

  return (
    <div className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto w-full max-w-6xl p-4 sm:p-6">
        {/* Task 4.19b: a plain heading and underlined tabs instead of a boxed tab bar. The page's
            h1 is the hidden header title, so this visible name is decoration for sighted users. */}
        <p aria-hidden className="mb-2 text-2xl font-semibold tracking-tight">Admin</p>
        <Tabs defaultValue="overview">
          <TabsList aria-label="Admin sections" variant="line" className="h-10! w-full justify-start border-b">
            <TabsTrigger value="overview" className="flex-none px-3">Overview</TabsTrigger>
            <TabsTrigger value="users" className="flex-none px-3">Users</TabsTrigger>
            <TabsTrigger value="export" className="flex-none px-3">Export</TabsTrigger>
          </TabsList>
          <TabsContent value="overview" className="pt-4"><Overview /></TabsContent>
          <TabsContent value="users" className="pt-4"><Users /></TabsContent>
          <TabsContent value="export" className="pt-4"><Export /></TabsContent>
        </Tabs>
      </div>
    </div>
  )
}
