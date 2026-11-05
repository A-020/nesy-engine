/** Task 4.12: sign in. On success, go to ?next (an internal path only) or home. */
import { AlertCircle } from 'lucide-react'
import { useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'

import { useLogin } from '@/auth/hooks'
import { formFailure } from '@/auth/form-errors'
import { safeNext } from '@/auth/next'
import { useWait, waitText } from '@/auth/use-wait'
import { normaliseEmail, validateLogin } from '@/auth/validation'
import type { FieldErrors, LoginField } from '@/auth/validation'
import { FormField } from '@/components/form-field'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { AuthLayout } from './AuthLayout'

const FIELDS = ['email', 'password'] as const

export function LoginPage() {
  const [params] = useSearchParams()
  const next = safeNext(params.get('next'))
  const navigate = useNavigate()
  const login = useLogin()
  const [wait, startWait] = useWait()

  const [values, setValues] = useState<Record<LoginField, string>>({ email: '', password: '' })
  const [errors, setErrors] = useState<FieldErrors<LoginField>>({})
  const [message, setMessage] = useState<string>()
  const refs = useRef<Partial<Record<LoginField, HTMLInputElement | null>>>({})

  const change = (field: LoginField) => (e: { target: { value: string } }) => {
    setValues((v) => ({ ...v, [field]: e.target.value }))
    setErrors((er) => ({ ...er, [field]: undefined }))
  }

  const showErrors = (found: FieldErrors<LoginField>) => {
    setErrors(found)
    const first = FIELDS.find((f) => found[f])
    if (first) refs.current[first]?.focus()
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    setMessage(undefined)
    const found = validateLogin(values)
    if (Object.keys(found).length) return showErrors(found)
    try {
      await login.mutateAsync({ email: normaliseEmail(values.email), password: values.password })
      navigate(next, { replace: true })
    } catch (err) {
      const f = formFailure(err, FIELDS)
      setMessage(f.message)
      startWait(f.retryAfter)
      showErrors(f.fields)
    }
  }

  const registerLink = next === '/' ? '/register' : `/register?next=${encodeURIComponent(next)}`

  return (
    <AuthLayout
      title="Sign in"
      description="Analyse your web application's weaknesses with explainable reasoning."
      footer={
        <p>
          No account yet? <Link to={registerLink} className="font-medium underline">Create one</Link>
        </p>
      }
    >
      <form noValidate onSubmit={submit} className="grid gap-4" aria-label="Sign in">
        {message && (
          <Alert variant="destructive" role="alert">
            <AlertCircle aria-hidden />
            <AlertDescription>
              {message}
              {wait > 0 && ` You can try again in ${waitText(wait)}.`}
            </AlertDescription>
          </Alert>
        )}
        <FormField
          ref={(el) => { refs.current.email = el }}
          id="email" label="Email" type="email" autoComplete="email" inputMode="email"
          autoFocus value={values.email} onChange={change('email')} error={errors.email}
        />
        <FormField
          ref={(el) => { refs.current.password = el }}
          id="password" label="Password" type="password" autoComplete="current-password"
          value={values.password} onChange={change('password')} error={errors.password}
        />
        <Button type="submit" disabled={login.isPending || wait > 0} className="w-full">
          {login.isPending ? 'Signing in...' : wait > 0 ? `Wait ${waitText(wait)}` : 'Sign in'}
        </Button>
      </form>
    </AuthLayout>
  )
}
