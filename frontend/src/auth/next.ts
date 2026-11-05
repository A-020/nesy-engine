/**
 * Task 4.12: where to go after signing in.
 *
 * The login page is reached as /login?next=/chat/abc. Only a path inside this
 * app is accepted. "//evil.com", "https://evil.com", "/\evil.com" or
 * "javascript:..." would send a user who just signed in to another site (an
 * open redirect), so they fall back to the home page.
 */
const ORIGIN = 'http://nesy.invalid'
const AUTH_PAGES = new Set(['/login', '/register'])

export function safeNext(raw: string | null | undefined, fallback = '/'): string {
  if (!raw || !raw.startsWith('/') || raw.startsWith('//') || raw.includes('\\')) return fallback
  let url: URL
  try {
    url = new URL(raw, ORIGIN)
  } catch {
    return fallback
  }
  if (url.origin !== ORIGIN || AUTH_PAGES.has(url.pathname)) return fallback
  return `${url.pathname}${url.search}${url.hash}`
}

/** "/login?next=..." for the page the user tried to open. */
export function loginPath(from: { pathname: string; search?: string; hash?: string }): string {
  const target = `${from.pathname}${from.search ?? ''}${from.hash ?? ''}`
  return target === '/' || AUTH_PAGES.has(from.pathname)
    ? '/login'
    : `/login?next=${encodeURIComponent(target)}`
}
