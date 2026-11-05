/**
 * Task 4.11: one error type for every API failure.
 *
 * The backend sends every error as {detail, code, request_id} (Task 4.8,
 * api/errors.py). The client turns that, a network failure, or a response
 * that does not match the contract into an ApiError, so the pages need one
 * error path only.
 */
import type { ErrorBody } from './schemas'

export type ErrorCode =
  | 'bad_request' | 'not_signed_in' | 'forbidden' | 'not_found' | 'method_not_allowed'
  | 'conflict' | 'too_large' | 'validation_error' | 'too_many_requests' | 'internal_error'
  | 'service_unavailable' | 'answer_failed'
  // client-side codes
  | 'network_error' | 'bad_response' | 'aborted'
  | (string & {}) // a code added by the backend later still type-checks

export class ApiError extends Error {
  readonly status: number // HTTP status, 0 when the request never reached the server
  readonly code: ErrorCode
  readonly requestId: string | null // matches the X-Request-ID in the server log
  readonly fieldErrors: { field: string; message: string }[]
  readonly retryAfter: number | null // seconds, for 429 (login throttling)

  constructor(status: number, body: Partial<ErrorBody> & { detail: string; code: ErrorCode },
              retryAfter: number | null = null) {
    super(body.detail)
    this.name = 'ApiError'
    this.status = status
    this.code = body.code
    this.requestId = body.request_id ?? null
    this.fieldErrors = body.errors ?? []
    this.retryAfter = retryAfter
  }

  /** The message for one form field, for inline validation errors. */
  fieldError(field: string): string | undefined {
    return this.fieldErrors.find((e) => e.field === field)?.message
  }

  get isAuthError(): boolean {
    return this.code === 'not_signed_in'
  }
}

export const NETWORK_TEXT = 'Cannot reach the server. Check that the backend is running.'
export const BAD_RESPONSE_TEXT = 'The server sent an unexpected response.'

export function isApiError(e: unknown): e is ApiError {
  return e instanceof ApiError
}
