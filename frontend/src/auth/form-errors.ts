/**
 * Task 4.12: turns an API failure into what a form shows.
 *
 *   422 validation_error  each server field error goes under its field
 *   409 conflict          the email field ("An account with this email already exists")
 *   429 too_many_requests a form message; the button waits for Retry-After
 *   anything else         a form message (401 wrong password, 403 disabled, network)
 */
import { isApiError } from '@/api'

export interface FormFailure<F extends string> {
  message?: string
  fields: Partial<Record<F, string>>
  retryAfter?: number
}

export function formFailure<F extends string>(error: unknown, fields: readonly F[],
                                              conflictField?: F): FormFailure<F> {
  if (!isApiError(error)) return { message: 'Something went wrong. Please try again.', fields: {} }
  if (error.code === 'validation_error' && error.fieldErrors.length) {
    const out: Partial<Record<F, string>> = {}
    for (const fe of error.fieldErrors) {
      if ((fields as readonly string[]).includes(fe.field)) out[fe.field as F] ??= fe.message
    }
    if (Object.keys(out).length) return { fields: out }
  }
  if (error.code === 'conflict' && conflictField) {
    return { fields: { [conflictField]: error.message } as Partial<Record<F, string>> }
  }
  return { message: error.message, fields: {}, retryAfter: error.retryAfter ?? undefined }
}
