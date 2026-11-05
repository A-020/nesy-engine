"""Task 4.5: live progress stages from inside NeSyService.ask().

NeSyService.ask() is one synchronous call, but the chat should show what it is
doing ("Understanding your question", then "Reasoning over the knowledge base",
then "Writing the explanation"). Instead of changing the Phase 3 code, the API
wraps the service's router once at startup:

    router.parse()  starts   -> stage "parse"
    router.parse()  returns  -> stage "reason"  (engine or KB lookup; label by intent)
    router.explain() starts  -> stage "explain"

Each stage is real: it is reported when that step of the pipeline actually
starts, never on a timer.

The wrapper is shared by every request, so it cannot hold a per-request
callback. Each request sets its own callback in a ContextVar inside the worker
thread that runs ask(), and the wrapper reports to whatever callback that
thread has set. Requests running at the same time never see each other's stages.
"""
from contextvars import ContextVar
from typing import Any, Callable, Optional

StageCallback = Callable[[str, str], None]          # (stage, label)

_callback: ContextVar[Optional[StageCallback]] = ContextVar("nesy_stage_callback", default=None)

LABELS = {
    "parse": "Understanding your question",
    "reason": "Reasoning over the knowledge base",
    "lookup": "Looking it up in the knowledge base",
    "explain": "Writing the explanation",
}


def report_stage(stage: str) -> None:
    """Called from inside the pipeline. Does nothing outside a chat request."""
    cb = _callback.get()
    if cb is not None:
        cb(stage, LABELS.get(stage, stage))


def run_with_stages(fn: Callable[[], Any], callback: StageCallback) -> Any:
    """Runs fn() with `callback` receiving the stages. Call this in the worker thread."""
    token = _callback.set(callback)
    try:
        return fn()
    finally:
        _callback.reset(token)


class InstrumentedRouter:
    """Wraps the Phase 3 Router. Every attribute except parse/explain passes through."""

    def __init__(self, router):
        self._router = router

    def __getattr__(self, name):
        return getattr(self._router, name)

    def parse(self, *args, **kwargs):
        report_stage("parse")
        result = self._router.parse(*args, **kwargs)
        parsed = result[0] if isinstance(result, tuple) and result else result
        if getattr(parsed, "ok", True):
            intent = getattr(parsed, "intent", None)
            if intent == "describe":
                report_stage("lookup")
            elif intent in ("assess", "verify"):
                report_stage("reason")
        return result

    def explain(self, *args, **kwargs):
        report_stage("explain")
        return self._router.explain(*args, **kwargs)


def instrument(service) -> None:
    """Wraps service.router once. Safe to call twice."""
    router = getattr(service, "router", None)
    if router is not None and not isinstance(router, InstrumentedRouter):
        service.router = InstrumentedRouter(router)
