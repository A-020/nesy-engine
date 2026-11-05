"""Task 4.1: builds the reasoning service once, when the app starts.

The real service is `language.service.NeSyService` from Task 3.9. It holds the
Neo4j connection, the inference engine and the language layer. Building it is
slow, so it happens once at startup and is shared by every request.

If the build fails (for example Neo4j is not running), the app still starts.
The health endpoint then reports the error, and chat requests return 503.
This is easier to debug than an app that crashes on startup.
"""
import logging
from typing import Any, Optional, Tuple

from api.config import Settings

log = logging.getLogger("nesy.api")


class MockService:
    """Stands in for NeSyService in tests and frontend work without Neo4j.

    It returns a response with the same top-level shape as AskResponse, and
    reports the same progress stages as the real service (Task 4.5).
    `model` is the local model it pretends to be (Task 4.16 model menu).
    """

    def __init__(self, model: str = "mock-slm"):
        self.model = model

    def ask(self, text: str, mode: Optional[str] = None, context=None):
        from types import SimpleNamespace
        from api.stages import report_stage
        report_stage("parse")
        report_stage("reason")
        report_stage("explain")
        data = {
            "status": "ok", "query": text, "mode": mode or "slm", "intent": "assess",
            "goal": None, "message": None,
            "parsed": {"intent": "assess", "indicators": ["no rate limiting"], "trace": []},
            "engine": {"kind": "forward", "result_hash": "mock", "result": {
                "vulnerabilities": [{"id": "A07", "name": "Identification and Authentication Failures",
                                     "severity": "HIGH", "detected_by": ["A07-R2"]}],
                "rule_path": ["A07-R2"]}},
            "explanation": {"source": "engine", "text": "Mock answer.", "sentences": [
                {"text": "Mock answer.", "facts": ["F1"], "source": "engine"}],
                # Same shape as language.facts.Fact, so the sources builder (Task 4.7) has
                # one cited fact (F1) and one fact the answer does not cite (F2).
                "facts": [
                    {"id": "F1", "kind": "detected", "finding": "A07",
                     "text": "A07 Identification and Authentication Failures was detected by rule A07-R2",
                     "rules": ["A07-R2"], "values": {"ids": ["A07"], "rule_ids": ["A07-R2"]}},
                    {"id": "F2", "kind": "attack_path", "finding": "A07",
                     "text": "A07 attack path: credential-access (T1110)",
                     "rules": [], "values": {"ids": ["A07"], "techniques": ["T1110"]}}],
                "metrics": {}},
            "route": [{"stage": stage, "mode": mode or "slm", "used": mode or "slm",
                       "model": self.model if (mode or "slm") == "slm" else "mock-llm",
                       "cached": False, "message": None} for stage in ("parse", "format")],
            "timings_ms": {"total": 0}, "versions": {"mock": "1"},
            "context": {"carried": sorted(set(context or [])),
                        "added": sorted({"no rate limiting"} - set(context or [])),
                        "combined": sorted(set(context or []) | {"no rate limiting"})},
        }
        return SimpleNamespace(model_dump=lambda: data, **data)

    @staticmethod
    def versions():
        return {"mock": "1"}


def build_service(settings: Settings) -> Tuple[Optional[Any], Optional[str]]:
    """Returns (service, error). Exactly one of the two is None."""
    if settings.service_backend == "mock":
        log.info("Using MockService (SERVICE_BACKEND=mock)")
        return MockService(), None
    try:
        from language.service import NeSyService
        service = NeSyService.from_neo4j()
        from api.quota import guard_service
        from api.stages import instrument
        guard_service(service)                    # Gemini locks (Task 4.8), before stages
        instrument(service)                       # live progress stages (Task 4.5)
        log.info("NeSyService ready")
        return service, None
    except Exception as exc:                      # noqa: BLE001  report any startup failure
        log.exception("NeSyService failed to start")
        return None, f"{type(exc).__name__}: {exc}"
