/**
 * Task 4.20: the Content Security Policy of the built app, as a <meta> tag added at build time
 * (the Vite dev server needs inline scripts, so it is not added in development).
 *
 * Scripts: only the app's own files, plus the one inline theme script in index.html, allowed by
 * its SHA-256 hash (computed here from the built page, so it can never go stale).
 * Styles: the app's own file, plus inline styles ('unsafe-inline'): the notice library (sonner)
 * adds a <style> element at run time. Inline styles cannot run code.
 * Everything else ('self'): the API is on the same origin (the proxy in development, the web
 * server in production). blob: is needed for the Markdown download (Task 4.19a).
 *
 * A <meta> CSP cannot carry frame-ancestors; the web server that serves the built app must send
 * "Content-Security-Policy: frame-ancestors 'none'" (or X-Frame-Options: DENY) itself. The API
 * already sends both (api/hardening.py).
 */
import { createHash } from 'node:crypto'

export const INLINE_SCRIPT = /<script>([\s\S]*?)<\/script>/g

export function scriptHashes(html: string): string[] {
  return [...html.matchAll(INLINE_SCRIPT)].map(
    (m) => `'sha256-${createHash('sha256').update(m[1] ?? '', 'utf8').digest('base64')}'`)
}

export function policy(html: string): string {
  return [
    "default-src 'self'",
    `script-src 'self' ${scriptHashes(html).join(' ')}`.trim(),
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    "connect-src 'self'",
    "media-src 'self' blob:",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
  ].join('; ')
}

export function withPolicy(html: string): string {
  const meta = `<meta http-equiv="Content-Security-Policy" content="${policy(html)}" />`
  return html.replace(/<meta charset="UTF-8" \/>/, (m) => `${m}\n    ${meta}`)
}

/** The Vite plugin: build only. */
export function cspPlugin() {
  return {
    name: 'nesy-csp',
    apply: 'build' as const,
    transformIndexHtml: { order: 'post' as const, handler: (html: string) => withPolicy(html) },
  }
}
