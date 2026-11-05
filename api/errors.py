"""Task 4.8: one error format for the whole API.

Every error response has the same body, so the React client needs one handler:

    {"detail": "Please sign in", "code": "not_signed_in", "request_id": "3f9a..."}

    detail       a sentence that can be shown to the user
    code         a stable word the client can test, for example "validation_error"
    request_id   the same ID as the X-Request-ID header and the server log line
    errors       validation errors only: [{"field": "password", "message": "..."}]

An unexpected crash returns 500 with a general sentence. The exception itself
is written to the server log (with the request ID), never to the browser.
"""
import logging
from typing import Any, Dict, List

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("nesy.api.errors")

CODES = {
    400: "bad_request", 401: "not_signed_in", 403: "forbidden", 404: "not_found",
    405: "method_not_allowed", 409: "conflict", 413: "too_large", 422: "validation_error",
    429: "too_many_requests", 500: "internal_error", 503: "service_unavailable",
}
INTERNAL_TEXT = "Something went wrong on the server. Please try again."


def code_for(status: int) -> str:
    return CODES.get(status, "error")


def _body(request: Request, status: int, detail: Any, **extra) -> Dict[str, Any]:
    return {"detail": detail, "code": code_for(status),
            "request_id": getattr(request.state, "request_id", None), **extra}


def _field(loc) -> str:
    parts = [str(p) for p in loc if p not in ("body", "query", "path")]
    return ".".join(parts) or "request"


def _message(msg: str) -> str:
    return msg[len("Value error, "):] if msg.startswith("Value error, ") else msg


def install(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        return JSONResponse(_body(request, exc.status_code, exc.detail),
                            status_code=exc.status_code, headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        errors: List[Dict[str, str]] = [{"field": _field(e.get("loc", ())),
                                         "message": _message(e.get("msg", "Invalid value"))}
                                        for e in exc.errors()]
        first = errors[0] if errors else {"field": "request", "message": "Invalid request"}
        detail = (first["message"] if first["field"] == "request"
                  else f"{first['field']}: {first['message']}")
        return JSONResponse(_body(request, 422, detail, errors=errors), status_code=422)

    @app.exception_handler(Exception)
    async def crash(request: Request, exc: Exception):
        log.exception("Unhandled error rid=%s", getattr(request.state, "request_id", None))
        return JSONResponse(_body(request, 500, INTERNAL_TEXT), status_code=500)
