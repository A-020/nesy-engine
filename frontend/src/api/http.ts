/**
 * Task 4.11: the request helper used by every endpoint function.
 *
 * - Same-origin requests ("/api/..."): in development Vite proxies them to
 *   FastAPI, so the httpOnly session cookie is sent without CORS.
 * - Every JSON body is checked against its zod schema. A mismatch becomes an
 *   ApiError with code "bad_response" instead of a crash later in the UI.
 */
import type { z } from 'zod'

import { ApiError, BAD_RESPONSE_TEXT, NETWORK_TEXT } from './errors'
import { ErrorBody } from './schemas'

export const API_BASE = '/api'

type Query = Record<string, string | number | boolean | undefined | null>

export function buildUrl(path: string, query?: Query): string {
  const params = new URLSearchParams()
  for (const [k, v] of Object.entries(query ?? {})) {
    if (v !== undefined && v !== null && v !== '') params.set(k, String(v))
  }
  const qs = params.toString()
  return `${API_BASE}${path}${qs ? `?${qs}` : ''}`
}

/** Checks a value against a schema; logs the problems and throws "bad_response". */
export function parseOrThrow<S extends z.ZodType>(schema: S, data: unknown, where: string,
                                                  status = 200): z.infer<S> {
  const result = schema.safeParse(data)
  if (!result.success) {
    console.error(`Unexpected response from ${where}`, result.error.issues)
    throw new ApiError(status, { detail: BAD_RESPONSE_TEXT, code: 'bad_response' })
  }
  return result.data
}

/** Reads an error response into an ApiError (the body may not be JSON, e.g. a proxy error). */
export async function errorFrom(res: Response): Promise<ApiError> {
  const retry = Number(res.headers.get('Retry-After'))
  const retryAfter = Number.isFinite(retry) && retry > 0 ? retry : null
  try {
    const body = ErrorBody.safeParse(await res.json())
    if (body.success) return new ApiError(res.status, body.data, retryAfter)
  } catch {
    // not JSON: fall through
  }
  // Vite's proxy answers 502/504 when FastAPI is not running.
  if (res.status === 502 || res.status === 503 || res.status === 504) {
    return new ApiError(res.status, { detail: NETWORK_TEXT, code: 'network_error' })
  }
  return new ApiError(res.status, { detail: `Request failed (HTTP ${res.status})`, code: 'error' })
}

export interface RequestOptions {
  body?: unknown
  query?: Query
  signal?: AbortSignal
}

/** fetch() that turns a network failure or an abort into an ApiError. */
export async function send(method: string, path: string, opts: RequestOptions = {},
                           accept = 'application/json'): Promise<Response> {
  const headers: Record<string, string> = { Accept: accept }
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json'
  try {
    return await fetch(buildUrl(path, opts.query), {
      method,
      headers,
      credentials: 'same-origin',
      body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
      signal: opts.signal,
    })
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') {
      throw new ApiError(0, { detail: 'The request was cancelled.', code: 'aborted' })
    }
    throw new ApiError(0, { detail: NETWORK_TEXT, code: 'network_error' })
  }
}

/** A JSON request whose reply is checked against `schema`. */
export async function request<S extends z.ZodType>(method: string, path: string, schema: S,
                                                   opts: RequestOptions = {}): Promise<z.infer<S>> {
  const res = await send(method, path, opts)
  if (!res.ok) throw await errorFrom(res)
  let data: unknown
  try {
    data = await res.json()
  } catch {
    throw new ApiError(res.status, { detail: BAD_RESPONSE_TEXT, code: 'bad_response' })
  }
  return parseOrThrow(schema, data, `${method} ${path}`, res.status)
}

/** A request with no reply body (204). */
export async function requestEmpty(method: string, path: string,
                                   opts: RequestOptions = {}): Promise<void> {
  const res = await send(method, path, opts)
  if (!res.ok) throw await errorFrom(res)
}
