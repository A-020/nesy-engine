"""Tasks 4.19 and 4.21: an offline demo backend for browser tests and screenshots.

    python -m uvicorn --factory scripts.demo_server:build_app --host 127.0.0.1 --port 8011

The REAL FastAPI app and the REAL NeSyService (Pipeline, Normaliser, forward
and backward chaining, Router, cited formatter and checker) on the fake
knowledge base used by the engine tests (tests/test_loader.py). No Neo4j, no
Ollama, no Gemini. Only the language model is replaced by `KeywordModel`:

    parse    keyword rules on the user's text: out of scope, verify ("is my app
             open to A03?"), describe ("what is A07?") or assess, with the KB
             indicators found in the text (exact KB terms only)
    explain  cites every fact with the fact's own text; the real checker still
             checks every sentence

The database is a fresh SQLite file in the system temp folder (DEMO_DB to
change it), so the user's own data is never touched. Never use this for the
evaluation: the answers come from a keyword stand-in, not a language model.
"""
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Dict, List, Optional

_FACT_LINE = re.compile(r"^(F\d+)(?: \[required\])?: (.+)$")
_ID = re.compile(r"\b(A\d{2}|T\d{4}(?:\.\d{3})?)\b", re.IGNORECASE)

# Fake KB indicator terms and the words that point to them.
KEYWORDS: Dict[str, List[str]] = {
    "unsanitised input": ["unsanitised", "unsanitized", "not sanitised", "not sanitized", "unvalidated"],
    "no rate limiting": ["rate limit", "rate-limit", "brute force", "unlimited login"],
    "raw sql query": ["raw sql", "sql query", "string concatenation"],
    "no parameterized": ["parameterised", "parameterized", "prepared statement"],
}
SECURITY_WORDS = ("owasp", "mitre", "cwe", "inject", "sql", "login", "auth", "password", "rate",
                  "input", "attack", "vulnerab", "secur", "tactic", "technique", "xss", "csrf",
                  "access", "severity")
VERIFY = re.compile(r"\b(open to|vulnerable to|affected by|exposed to|at risk of)\b", re.IGNORECASE)
DESCRIBE = re.compile(r"^\s*(what is|what are|explain|describe|tell me about)\b", re.IGNORECASE)


def parse_reply(text: str) -> dict:
    low = text.lower()
    indicators = sorted(term for term, words in KEYWORDS.items() if any(w in low for w in words))
    ids = [m.upper() for m in _ID.findall(text)]
    if "initial access" in low or "initial-access" in low:
        ids.append("initial-access")
    if not indicators and not ids and not any(w in low for w in SECURITY_WORDS):
        return {"intent": "out_of_scope", "indicators": [], "goal": None, "topic": None}
    if ids and VERIFY.search(text):
        return {"intent": "verify", "indicators": indicators, "goal": ids[0], "topic": None}
    if DESCRIBE.search(text) and not indicators:
        topic = ids[0] if ids else re.sub(DESCRIBE, "", text).strip(" ?.")
        return {"intent": "describe", "indicators": [], "goal": None, "topic": topic}
    return {"intent": "assess", "indicators": indicators, "goal": None, "topic": None}


def keyword_model():
    from language.providers.base import LanguageProvider

    class KeywordModel(LanguageProvider):
        name = "slm"

        def __init__(self):
            super().__init__(model="demo-keywords")

        def _complete_json(self, system, messages, schema, long_output=False):
            content = messages[-1]["content"]
            if content.startswith("Facts:\n"):
                sentences = []
                for line in content.splitlines()[1:]:
                    m = _FACT_LINE.match(line.strip())
                    if m:
                        sentences.append({"text": m.group(2).rstrip(".") + ".", "facts": [m.group(1)]})
                return json.dumps({"sentences": sentences})
            if content.startswith("Message (context only):"):
                return "{}"          # mapping: invalid on purpose; phrases stay unmatched (safe)
            return json.dumps(parse_reply(content))

        def _complete_text(self, system, messages):
            return ""

    return KeywordModel()


def build_demo_service():
    from api.quota import guard_service
    from api.stages import instrument
    from engine.backward_engine import prove
    from engine.normaliser import Normaliser
    from engine.pipeline import Pipeline, to_llm_payload
    from kb.loader import build_snapshot
    from language.router import Router
    from language.service import NeSyService
    from tests.test_loader import fake_rows

    kb = build_snapshot(fake_rows())
    normaliser = Normaliser(sorted({i for r in kb.detection_rules for i in r.requires}))
    router = Router({"slm": keyword_model()}, normaliser, default_mode="slm")
    service = NeSyService(Pipeline(kb, normaliser), router, prove, to_llm_payload)
    guard_service(service)
    instrument(service)
    return service


DEMO_MODELS = [{"name": "demo-keywords", "family": "demo", "parameter_size": None, "thinking": False}]


def build_app(db_path: Optional[str] = None):
    """The demo app. Nothing is changed outside it: the demo service and the demo model list
    are put in place when the app starts and the originals are restored when it stops."""
    from contextlib import asynccontextmanager

    import api.ollama_models as ollama_models
    from api.config import Settings
    from api.main import create_app
    from api.model_pool import ServicePool

    path = Path(db_path or os.getenv("DEMO_DB") or Path(tempfile.gettempdir()) / "nesy_demo.db")
    for suffix in ("", "-wal", "-shm"):
        Path(f"{path}{suffix}").unlink(missing_ok=True)       # a fresh demo every start
    # "mock": the app starts without Neo4j and its health checks skip Neo4j, Ollama and
    # Gemini; the real demo service replaces the mock service at startup (below).
    settings = Settings(_env_file=None, environment="development", service_backend="mock",
                        database_url=f"sqlite:///{path.as_posix()}",
                        jwt_secret="demo-only-secret-" + "x" * 24,
                        cors_origins="http://127.0.0.1:5174",
                        # Task 4.19d: the demo's stand-in counts as evaluated, so the browser
                        # tests see the default menu. NOT a Phase 3 model.
                        evaluated_models="demo-keywords")
    app = create_app(settings)
    service = build_demo_service()
    original = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(a):
        saved = ollama_models.fetch_chat_models
        ollama_models.fetch_chat_models = lambda url: list(DEMO_MODELS)
        ollama_models.clear_cache()
        try:
            async with original(a):
                a.state.service, a.state.service_error = service, None
                a.state.service_pool = ServicePool(service)
                yield
        finally:
            ollama_models.fetch_chat_models = saved
            ollama_models.clear_cache()

    app.router.lifespan_context = lifespan
    return app
