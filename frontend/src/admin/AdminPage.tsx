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
      <div className="mx-auto w-full max-w-5xl p-4 sm:p-6">
        <Tabs defaultValue="overview">
          <TabsList aria-label="Admin sections">
            <TabsTrigger value="overview">Overview</TabsTrigger>
            <TabsTrigger value="users">Users</TabsTrigger>
            <TabsTrigger value="export">Export</TabsTrigger>
          </TabsList>
          <TabsContent value="overview" className="pt-4"><Overview /></TabsContent>
          <TabsContent value="users" className="pt-4"><Users /></TabsContent>
          <TabsContent value="export" className="pt-4"><Export /></TabsContent>
        </Tabs>
      </div>
    </div>
  )
}
