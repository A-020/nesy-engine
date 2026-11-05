/**
 * Task 4.12: the same input rules as the backend (api/schemas.py), so most
 * mistakes are shown before a request is sent. The server still checks
 * everything; its field errors are shown in the same places.
 */

// api/schemas.py _EMAIL. The real proof of an email is a confirmation message (out of scope).
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/

export const PASSWORD_MIN = 8
export const PASSWORD_MAX = 128
export const NAME_MAX = 80
export const PASSWORD_HINT = `At least ${PASSWORD_MIN} characters, with a letter and a number.`

export type FieldErrors<F extends string> = Partial<Record<F, string>>

export function normaliseEmail(email: string): string {
  return email.trim().toLowerCase()
}

export function normaliseName(name: string): string {
  return name.split(/\s+/).filter(Boolean).join(' ')
}

export function emailError(email: string): string | undefined {
  const v = normaliseEmail(email)
  if (!v) return 'Enter your email address.'
  if (v.length > 254 || !EMAIL.test(v)) return 'Enter a valid email address.'
  return undefined
}

export type LoginField = 'email' | 'password'
export type RegisterField = 'display_name' | 'email' | 'password' | 'confirm'

export function validateLogin(v: Record<LoginField, string>): FieldErrors<LoginField> {
  const errors: FieldErrors<LoginField> = {}
  if (!normaliseEmail(v.email)) errors.email = 'Enter your email address.'
  // No password rules at login: they would only tell an attacker the policy.
  if (!v.password) errors.password = 'Enter your password.'
  return errors
}

export function validateRegister(v: Record<RegisterField, string>): FieldErrors<RegisterField> {
  const errors: FieldErrors<RegisterField> = {}
  const name = normaliseName(v.display_name)
  if (!name) errors.display_name = 'Enter a display name.'
  else if (name.length > NAME_MAX) errors.display_name = `Use at most ${NAME_MAX} characters.`

  const email = emailError(v.email)
  if (email) errors.email = email

  if (v.password.length < PASSWORD_MIN) {
    errors.password = `Use at least ${PASSWORD_MIN} characters.`
  } else if (v.password.length > PASSWORD_MAX) {
    errors.password = `Use at most ${PASSWORD_MAX} characters.`
  } else if (!/[A-Za-z]/.test(v.password) || !/\d/.test(v.password)) {
    errors.password = 'Use at least one letter and one number.'
  }

  if (!errors.password && v.confirm !== v.password) errors.confirm = 'The passwords do not match.'
  return errors
}
