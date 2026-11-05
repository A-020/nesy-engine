/** Task 4.16: why the chosen model cannot answer now. Sending waits until the user chooses. */
import { TriangleAlert } from 'lucide-react'

import { Alert, AlertDescription } from '@/components/ui/alert'

export function ModelProblem({ text }: { text: string }) {
  return (
    <Alert role="status">
      <TriangleAlert aria-hidden className="text-amber-500" />
      <AlertDescription>{text} Use the model menu at the top right.</AlertDescription>
    </Alert>
  )
}
