/** Task 4.13: short notices (chat deleted, an update failed), following the app theme. */
import { Toaster as Sonner } from 'sonner'

import { useTheme } from '@/theme/theme'

export function Toaster() {
  const { resolved } = useTheme()
  return <Sonner theme={resolved} position="bottom-right" closeButton richColors />
}
