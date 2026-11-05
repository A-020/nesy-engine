"""Task 4.1: health endpoint.

GET /api/health reports each part of the system separately:

    service   the NeSyService built at startup (engine + language layer)
    database  the app database (users, chats, messages, runs)
    neo4j     the knowledge base
    ollama    the local SLM server (qwen3:4b)
    gemini    whether an API key is configured (no request is spent)

The React model menu (Task 4.16) uses this to show a status dot per model.

All checks run at the same time in worker threads, each with a hard limit
(CHECK_LIMIT_S). A check that does not finish in time is reported as
"timed out" by name, so a stuck service can never hang the page.
Each check also logs when it starts and ends, to show which one is slow.
"""
import logging
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from typing import Callable, Dict, Optional

import httpx
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from api.config import Settings
from api.deps import settings_dep

router = APIRouter(tags=["health"])
log = logging.getLogger("nesy.api.health")

TIMEOUT_S = 2.0          # timeout passed to each client library
CHECK_LIMIT_S = 4.0      # hard limit for the whole check, enforced here
_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="health")


class Check(BaseModel):
    ok: bool
    detail: Optional[str] = None
    latency_ms: Optional[int] = None


class HealthResponse(BaseModel):
    status: str                      # "ok" when every check passes, else "degraded"
    environment: str
    checks: Dict[str, Check]
    versions: Dict[str, str] = {}


def _ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


def check_neo4j(s: Settings) -> Check:
    start = time.perf_counter()
    try:
        from neo4j import GraphDatabase
        with GraphDatabase.driver(s.neo4j_uri, auth=(s.neo4j_user, s.neo4j_password.get_secret_value()),
                                  connection_timeout=TIMEOUT_S,
                                  connection_acquisition_timeout=TIMEOUT_S,
                                  max_transaction_retry_time=0) as driver:
            driver.verify_connectivity()
        return Check(ok=True, latency_ms=_ms(start))
    except Exception as exc:                      # noqa: BLE001
        return Check(ok=False, detail=f"{type(exc).__name__}: {exc}", latency_ms=_ms(start))


def check_ollama(s: Settings) -> Check:
    start = time.perf_counter()
    try:
        r = httpx.get(f"{s.ollama_url.rstrip('/')}/api/tags", timeout=TIMEOUT_S)
        r.raise_for_status()
        models = [m.get("name", "") for m in r.json().get("models", [])]
        return Check(ok=True, detail=", ".join(models) or "no models pulled", latency_ms=_ms(start))
    except Exception as exc:                      # noqa: BLE001
        return Check(ok=False, detail=f"{type(exc).__name__}: {exc}", latency_ms=_ms(start))


def check_database(request: Request) -> Check:
    start = time.perf_counter()
    try:
        from sqlalchemy import text
        with request.app.state.db.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return Check(ok=True, latency_ms=_ms(start))
    except Exception as exc:                      # noqa: BLE001
        return Check(ok=False, detail=f"{type(exc).__name__}: {exc}", latency_ms=_ms(start))


def check_gemini(s: Settings) -> Check:
    if s.gemini_api_key.get_secret_value():
        return Check(ok=True, detail="API key configured")
    return Check(ok=False, detail="GEMINI_API_KEY is not set")


def _logged(name: str, fn: Callable[[], Check]) -> Check:
    log.info("check %s: start", name)
    result = fn()
    log.info("check %s: %s (%s ms)", name, "ok" if result.ok else "FAILED", result.latency_ms)
    return result


def run_checks(jobs: Dict[str, Callable[[], Check]],
               limit_s: float = CHECK_LIMIT_S) -> Dict[str, Check]:
    """Runs all checks at once. Any check still running after limit_s is reported
    as timed out. Its thread is left to finish in the background."""
    futures = {name: _pool.submit(_logged, name, fn) for name, fn in jobs.items()}
    deadline = time.perf_counter() + limit_s
    results: Dict[str, Check] = {}
    for name, fut in futures.items():
        try:
            results[name] = fut.result(timeout=max(0.0, deadline - time.perf_counter()))
        except FutureTimeout:
            log.warning("check %s: timed out after %.0fs", name, limit_s)
            results[name] = Check(ok=False, detail=f"timed out after {limit_s:.0f}s",
                                  latency_ms=int(limit_s * 1000))
        except Exception as exc:                  # noqa: BLE001
            results[name] = Check(ok=False, detail=f"{type(exc).__name__}: {exc}")
    return results


@router.get("/health", response_model=HealthResponse)
def health(request: Request, s: Settings = Depends(settings_dep)) -> HealthResponse:
    service = getattr(request.app.state, "service", None)
    error = getattr(request.app.state, "service_error", None)
    checks = {"service": Check(ok=service is not None, detail=error)}

    jobs: Dict[str, Callable[[], Check]] = {"database": lambda: check_database(request)}
    if s.service_backend == "neo4j":
        jobs["neo4j"] = lambda: check_neo4j(s)
        jobs["ollama"] = lambda: check_ollama(s)
        jobs["gemini"] = lambda: check_gemini(s)
    checks.update(run_checks(jobs))

    versions = service.versions() if service is not None and hasattr(service, "versions") else {}
    return HealthResponse(status="ok" if all(c.ok for c in checks.values()) else "degraded",
                          environment=s.environment, checks=checks, versions=versions)
