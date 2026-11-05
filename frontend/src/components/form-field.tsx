/**
 * Task 4.12: a labelled input with its hint and error, wired for screen
 * readers: aria-invalid marks the field, aria-describedby reads the hint and
 * the error after the label.
 */
import { Eye, EyeOff } from 'lucide-react'
import { forwardRef, useState } from 'react'
import type { ComponentProps } from 'react'

import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

type FieldProps = Omit<ComponentProps<'input'>, 'id'> & {
  id: string
  label: string
  error?: string
  hint?: string
}

export const FormField = forwardRef<HTMLInputElement, FieldProps>(function FormField(
  { id, label, error, hint, type, ...input }, ref,
) {
  const [shown, setShown] = useState(false)
  const isPassword = type === 'password'
  const describedBy = [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(' ')

  return (
    <div className="grid gap-2">
      <Label htmlFor={id}>{label}</Label>
      <div className="relative">
        <Input
          ref={ref}
          id={id}
          name={id}
          type={isPassword && shown ? 'text' : type}
          aria-invalid={error ? true : undefined}
          aria-describedby={describedBy || undefined}
          className={isPassword ? 'pr-10' : undefined}
          {...input}
        />
        {isPassword && (
          <button
            type="button"
            onClick={() => setShown((s) => !s)}
            aria-label={shown ? 'Hide password' : 'Show password'}
            aria-pressed={shown}
            aria-controls={id}
            className="text-muted-foreground hover:text-foreground focus-visible:ring-ring/50 absolute inset-y-0 right-0 flex w-10 items-center justify-center rounded-r-md outline-none focus-visible:ring-[3px]"
          >
            {shown ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
          </button>
        )}
      </div>
      {hint && !error && (
        <p id={`${id}-hint`} className="text-muted-foreground text-xs">{hint}</p>
      )}
      {error && (
        <p id={`${id}-error`} className="text-destructive text-sm">{error}</p>
      )}
    </div>
  )
})
