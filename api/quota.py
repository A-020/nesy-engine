"""Task 4.8: Gemini quota and safe use of Gemini by several users at once.

Reading the quota
    There is ONE counter: GeminiProvider.remaining_requests() (Phase 3), which
    reads data/llm_usage.json. The API never keeps a second count.
    model_status() reports each model for the React model menu (Task 4.16).
    A model is "available" by the router's own rule, Router.check_available(),
    so the menu and the router can never disagree.

Two locks (added here, so language/ is not changed)
    usage lock   GeminiProvider._count_request() reads the usage file, adds 1
                 and writes it back. Two threads doing this at once can both
                 read 5 and both write 6, so a request is lost and the daily
                 guard lets too many through. guard_service() wraps the
                 counter methods of the provider instance in one lock.
    stage lock   The router checks that enough quota is left for a whole stage
                 (parse needs up to 3 requests, explain up to 2) and then spends
                 it. Two users could pass the check together and overspend.
                 _pace() (requests per minute) is also not thread safe.
                 GuardedRouter runs every Gemini parse and explain one at a time.
                 SLM requests are not locked.

    The locks work inside one server process. Running uvicorn with several
    workers would need a file lock instead (not needed for this project).
"""
import logging
import threading
from datetime import datetime, timedelta
from functools import wraps
from typing import Any, Dict, List, Optional

log = logging.getLogger("nesy.api.quota")

LLM = "llm"
LABELS = {"slm": "Local model (SLM)", "llm": "Gemini (LLM)"}

_usage_lock = threading.RLock()
_stage_lock = threading.Lock()


# ---------------------------------------------------------------- the locks

def _locked(fn, lock):
    @wraps(fn)
    def inner(*args, **kwargs):
        with lock:
            return fn(*args, **kwargs)
    return inner


def guard_provider(provider) -> None:
    """Wraps the usage counter of one provider instance. Safe to call twice."""
    if provider is None or getattr(provider, "_nesy_guarded", False):
        return
    for name in ("_count_request", "used_today"):
        method = getattr(provider, name, None)
        if callable(method):
            setattr(provider, name, _locked(method, _usage_lock))
    provider._nesy_guarded = True


def _mode_of(router, args, kwargs) -> Optional[str]:
    mode = kwargs.get("mode", args[1] if len(args) > 1 else None)
    try:
        return router._mode(mode)
    except Exception:                      # noqa: BLE001  the router reports a bad mode itself
        return mode


class GuardedRouter:
    """Wraps the Phase 3 Router: Gemini parse and explain run one at a time."""

    def __init__(self, router):
        self._router = router

    def __getattr__(self, name):
        return getattr(self._router, name)

    def _call(self, name, args, kwargs):
        fn = getattr(self._router, name)
        if _mode_of(self._router, args, kwargs) != LLM:
            return fn(*args, **kwargs)
        with _stage_lock:
            return fn(*args, **kwargs)

    def parse(self, *args, **kwargs):
        return self._call("parse", args, kwargs)

    def explain(self, *args, **kwargs):
        return self._call("explain", args, kwargs)


def guard_service(service) -> None:
    """Called once at startup, BEFORE api.stages.instrument(), so the progress
    stage is shown while a Gemini request waits for its turn."""
    router = getattr(service, "router", None)
    if router is None:
        return
    for provider in (getattr(router, "providers", None) or {}).values():
        if hasattr(provider, "_count_request"):
            guard_provider(provider)
    if not isinstance(router, GuardedRouter):
        service.router = GuardedRouter(router)


# ---------------------------------------------------------------- reading the quota

def next_reset() -> Optional[str]:
    """When the Gemini daily quota resets (midnight Pacific), as ISO 8601."""
    try:
        from language.providers.gemini import _QUOTA_TZ
    except Exception:                      # noqa: BLE001
        return None
    now = datetime.now(_QUOTA_TZ)
    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight.isoformat()


def llm_quota(service) -> Optional[Dict[str, Any]]:
    """{"used", "remaining", "limit", "resets_at"} from the provider's own counter,
    or None when there is no quota-limited LLM (for example the mock backend)."""
    router = getattr(service, "router", None)
    provider = (getattr(router, "providers", None) or {}).get(LLM)
    if provider is None:
        return None
    remaining = provider.remaining_requests()
    if remaining is None:
        return None
    limit = getattr(provider, "rpd", None)
    used = provider.used_today() if hasattr(provider, "used_today") else None
    return {"used": used, "remaining": remaining, "limit": limit, "resets_at": next_reset()}


def model_status(service, ollama_check=None) -> Dict[str, Any]:
    """What the model menu shows. `ollama_check()` returns a health Check, or None to skip it."""
    router = getattr(service, "router", None)
    if router is None:                     # MockService: both models answer
        return {"default": "slm", "backend": "mock", "models": [
            {"mode": m, "label": LABELS[m], "model": "mock", "available": True,
             "detail": "mock backend", "quota": None} for m in ("slm", "llm")]}

    from language.router import PARSE_COST
    providers = getattr(router, "providers", None) or {}
    models: List[Dict[str, Any]] = []
    for mode in ("slm", "llm"):
        provider = providers.get(mode)
        name = getattr(provider, "model", None)
        entry = {"mode": mode, "label": LABELS[mode], "model": name,
                 "available": False, "detail": None, "quota": None}
        if provider is None:
            entry["detail"] = "not configured"
        elif mode == LLM and hasattr(provider, "api_key") and not provider.api_key:
            entry["detail"] = "GEMINI_API_KEY is not set"
        else:
            reason = router.check_available(mode, PARSE_COST)
            entry["available"], entry["detail"] = reason is None, reason
            if mode == "slm" and reason is None and ollama_check is not None:
                check = ollama_check()
                pulled = [m.strip() for m in (check.detail or "").split(",")]
                if not check.ok:
                    entry["available"], entry["detail"] = False, "Ollama is not reachable"
                elif name and name not in pulled:
                    entry["available"], entry["detail"] = False, f"{name} is not pulled in Ollama"
        if mode == LLM:
            entry["quota"] = llm_quota(service)
        models.append(entry)
    return {"default": getattr(router, "default_mode", "slm"), "backend": "neo4j",
            "models": models}
