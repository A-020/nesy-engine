import { Link } from 'react-router'

import { Button } from '@/components/ui/button'
import { usePageTitle } from '@/shell/page-title'

export function NotFoundPage() {
  usePageTitle('Page not found')
  return (
    <section className="mx-auto max-w-md space-y-3 p-6 text-center">
      <h2 className="text-lg font-semibold">There is nothing at this address</h2>
      <Button asChild variant="outline"><Link to="/">Go to a new chat</Link></Button>
    </section>
  )
}
