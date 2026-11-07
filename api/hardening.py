"""Task 4.20: request hardening, as plain ASGI middleware (it also works for the SSE stream).

    BodyLimit        a request body larger than MAX_BODY_BYTES is refused with 413 before it is
                     read into memory (by Content-Length, and by counting when there is none).
                     Before 4.20 a 20 MB body was read in full and only then refused (422).
    SecurityHeaders  every response: nosniff, no framing, no referrer, same-origin isolation,
                     no camera, microphone or location for API responses. API responses also
                     get "Cache-Control: no-store" (they hold chats and answers) and a CSP that
                     allows nothing, since JSON is never a page. /docs (development only) keeps
                     its own scripts.
    OriginCheck      a state-changing request (POST, PUT, PATCH, DELETE) that carries an Origin
                     header must come from the app itself or an allowed origin (CORS_ORIGINS).
                     The session cookie is SameSite=Lax, which stops most cross-site requests;
                     this also stops a sibling site on the same domain (defence in depth).
                     Requests without Origin (curl, tests, same-origin GETs) are not affected.

    HostCheck        the Host header must be in ALLOWED_HOSTS; in development (ALLOW_LAN) also a
                     private network address, so a phone on the same network can open the app
                     through the Vite dev server. Starlette 0.49 (the newest that FastAPI accepts
                     on Python 3.9) does not validate the Host header itself (PYSEC-2026-161).

Error bodies use the one format of api/errors.py: {detail, code, request_id}.
"""
import ipaddress
import json
import re
from typing import Iterable, List, Optional, Tuple

from api.errors import code_for

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

BASE_HEADERS: List[Tuple[bytes, bytes]] = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (b"cross-origin-opener-policy", b"same-origin"),
    (b"cross-origin-resource-policy", b"same-origin"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
]
API_HEADERS: List[Tuple[bytes, bytes]] = [
    (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'"),
]
NO_STORE = (b"cache-control", b"no-store")


def clean_request_id(value: Optional[str]) -> Optional[str]:
    """The client's X-Request-ID, only if it is short and plain; otherwise None (a new one is
    made). Before 4.20 any value was copied into the logs and the response (5,000 characters
    were echoed in the review)."""
    return value if value and REQUEST_ID.match(value) else None


async def _send_error(send, status: int, detail: str, request_id: Optional[str] = None) -> None:
    body = json.dumps({"detail": detail, "code": code_for(status), "request_id": request_id}).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"),
                            (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


def _header(scope, name: bytes) -> Optional[str]:
    for k, v in scope.get("headers", []):
        if k == name:
            return v.decode("latin-1")
    return None


class _TooLarge(Exception):
    pass


class BodyLimit:
    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        detail = f"The request is too large (limit {self.max_bytes // 1024} KB)."
        length = _header(scope, b"content-length")
        if length and length.isdigit() and int(length) > self.max_bytes:
            return await _send_error(send, 413, detail)

        seen = 0
        started = exceeded = replaced = False

        async def counted():
            nonlocal seen, exceeded
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self.max_bytes:
                    exceeded = True
                    raise _TooLarge
            return message

        async def tracked(message):
            # FastAPI turns any error while reading the body into its own 400, so once the
            # limit was exceeded the app's reply is replaced by the 413 (found by a test).
            nonlocal started, replaced
            if exceeded:
                if not replaced:
                    replaced = True
                    await _send_error(send, 413, detail)
                return
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, counted, tracked)
        except _TooLarge:
            if not started and not replaced:
                await _send_error(send, 413, detail)


class SecurityHeaders:
    def __init__(self, app, api_prefix: str = "/api"):
        self.app = app
        self.api_prefix = api_prefix

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        is_api = scope.get("path", "").startswith(self.api_prefix)

        async def with_headers(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                present = {k.lower() for k, _ in headers}
                extra: Iterable[Tuple[bytes, bytes]] = BASE_HEADERS + (API_HEADERS if is_api else [])
                headers += [(k, v) for k, v in extra if k not in present]
                if is_api and b"cache-control" not in present:
                    headers.append(NO_STORE)
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, with_headers)


class OriginCheck:
    def __init__(self, app, allowed: List[str]):
        self.app = app
        self.allowed = {o.rstrip("/") for o in allowed}

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope.get("method") in UNSAFE:
            origin = _header(scope, b"origin")
            if origin is not None:
                host = _header(scope, b"host") or ""
                own = f"{scope.get('scheme', 'http')}://{host}"
                if origin.rstrip("/") not in self.allowed and origin.rstrip("/") != own:
                    return await _send_error(send, 403, "Cross-site request refused.")
        await self.app(scope, receive, send)


def host_name(host: str) -> str:
    """"192.168.1.5:5173" -> "192.168.1.5", "[::1]:8000" -> "::1", "example.org" -> "example.org"."""
    if host.startswith("["):
        return host[1:].split("]", 1)[0]
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


def is_private_address(name: str) -> bool:
    """A private IPv4 or IPv6 address (not a name: "nesy.local" or "evil.example" never pass)."""
    try:
        ip = ipaddress.ip_address(name)
    except ValueError:
        return False
    return ip.is_private and not ip.is_unspecified


class HostCheck:
    """Replaces Starlette's TrustedHostMiddleware (same 400 for an unknown host), adding the
    development-only private network rule."""

    def __init__(self, app, allowed: List[str], allow_lan: bool = False):
        self.app = app
        self.allowed = {h.lower() for h in allowed}
        self.allow_lan = allow_lan

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            name = host_name((_header(scope, b"host") or "").lower())
            if name not in self.allowed and not (self.allow_lan and is_private_address(name)):
                if scope["type"] == "http":
                    return await _send_error(send, 400, "Invalid host header.")
                return
        await self.app(scope, receive, send)
