/** Task 4.12: create an account. The server signs the new user in at once. */
import { AlertCircle } from 'lucide-react'
import { useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'

import { formFailure } from '@/auth/form-errors'
import { useRegister } from '@/auth/hooks'
import { safeNext } from '@/auth/next'
import {
  NAME_MAX, PASSWORD_HINT, PASSWORD_MAX, normaliseEmail, normaliseName, validateRegister,
} from '@/auth/validation'
import type { FieldErrors, RegisterField } from '@/auth/validation'
import { FormField } from '@/components/form-field'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { AuthLayout } from './AuthLayout'

const FIELDS = ['display_name', 'email', 'password', 'confirm'] as const
const EMPTY: Record<RegisterField, string> = { display_name: '', email: '', password: '', confirm: '' }

export function RegisterPage() {
  const [params] = useSearchParams()
  const next = safeNext(params.get('next'))
  const navigate = useNavigate()
  const register = useRegister()

  const [values, setValues] = useState(EMPTY)
  const [errors, setErrors] = useState<FieldErrors<RegisterField>>({})
  const [message, setMessage] = useState<string>()
  const refs = useRef<Partial<Record<RegisterField, HTMLInputElement | null>>>({})

  const change = (field: RegisterField) => (e: { target: { value: string } }) => {
    setValues((v) => ({ ...v, [field]: e.target.value }))
    setErrors((er) => ({ ...er, [field]: undefined }))
  }

  const showErrors = (found: FieldErrors<RegisterField>) => {
    setErrors(found)
    const first = FIELDS.find((f) => found[f])
    if (first) refs.current[first]?.focus()
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    setMessage(undefined)
    const found = validateRegister(values)
    if (Object.keys(found).length) return showErrors(found)
    try {
      await register.mutateAsync({
        display_name: normaliseName(values.display_name),
        email: normaliseEmail(values.email),
        password: values.password,
      })
      navigate(next, { replace: true })
    } catch (err) {
      const f = formFailure(err, FIELDS, 'email')
      setMessage(f.message)
      showErrors(f.fields)
    }
  }

  const field = (name: RegisterField) => ({
    ref: (el: HTMLInputElement | null) => { refs.current[name] = el },
    id: name, value: values[name], onChange: change(name), error: errors[name],
  })
  const loginLink = next === '/' ? '/login' : `/login?next=${encodeURIComponent(next)}`

  return (
    <AuthLayout
      title="Create an account"
      description="Every finding comes from the knowledge base, with its rule and source."
      footer={
        <p>
          Already have an account? <Link to={loginLink} className="font-medium underline">Sign in</Link>
        </p>
      }
    >
      <form noValidate onSubmit={submit} className="grid gap-4" aria-label="Create an account">
        {message && (
          <Alert variant="destructive" role="alert">
            <AlertCircle aria-hidden />
            <AlertDescription>{message}</AlertDescription>
          </Alert>
        )}
        <FormField {...field('display_name')} label="Display name" autoComplete="name"
                   autoFocus maxLength={NAME_MAX} />
        <FormField {...field('email')} label="Email" type="email" autoComplete="email"
                   inputMode="email" />
        <FormField {...field('password')} label="Password" type="password"
                   autoComplete="new-password" hint={PASSWORD_HINT} maxLength={PASSWORD_MAX} />
        <FormField {...field('confirm')} label="Confirm password" type="password"
                   autoComplete="new-password" maxLength={PASSWORD_MAX} />
        <Button type="submit" disabled={register.isPending} className="w-full">
          {register.isPending ? 'Creating account...' : 'Create account'}
        </Button>
      </form>
    </AuthLayout>
  )
}
