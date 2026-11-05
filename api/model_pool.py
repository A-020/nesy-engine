"""Task 4.16 (backend): one reasoning service per chosen local model.

The user picks the model per message, as in a chatbot's model menu: Gemini,
or any local model pulled in Ollama. NeSyService (Phase 3) is built with one
local model, read from SLM_MODEL when the server starts. Instead of changing
the frozen language/ code, the API builds one more NeSyService for each other
local model the user picks, from the same parts:

    shared   the pipeline (knowledge base, normaliser, engine), backward
             chaining, the explanation cache, and the ONE Gemini provider, so
             the quota counter and the Task 4.8 locks still cover every request
    own      the Ollama provider for that model (and its large-output variant)

Each variant gets the Gemini locks (4.8) and the progress stages (4.5), like
the default service. Variants are built on first use and kept.

`model=None` (or the default model's own name) uses the default service, so
requests without a model behave exactly as before.
"""
import threading
from typing import Any, Dict, List, Optional

from api.quota import guard_service
from api.stages import instrument

MOCK_LOCAL_MODELS = ["mock-slm", "mock-slm-large"]


def base_router(router: Any) -> Any:
    """The Phase 3 Router inside the API wrappers (InstrumentedRouter, GuardedRouter)."""
    while hasattr(router, "_router"):
        router = router._router
    return router


def is_mock(service: Any) -> bool:
    from api.service_factory import MockService
    return isinstance(service, MockService)


def local_models(pool: "ServicePool", settings) -> List[Dict[str, Any]]:
    """The local models a user may choose. Raises OllamaUnavailable."""
    if is_mock(pool.base):
        return [{"name": n, "family": "mock", "parameter_size": None, "thinking": False}
                for n in MOCK_LOCAL_MODELS]
    from api.ollama_models import chat_models
    return chat_models(settings)


def think_setting(thinking: bool) -> Optional[bool]:
    """What to send as Ollama's "think" for a chosen model.

    Thinking models (qwen3): off, as Phase 3 ran them (SLM_THINK=false); SLM_THINK in .env
    wins if it is set. Other models: None, so "think" is not sent at all (they reject it).
    """
    if not thinking:
        return None
    from language import config as lconfig
    return False if lconfig.SLM_THINK is None else lconfig.SLM_THINK


def default_local_model(service: Any) -> Optional[str]:
    if is_mock(service):
        return getattr(service, "model", None)
    router = getattr(service, "router", None)
    provider = (getattr(router, "providers", None) or {}).get("slm")
    return getattr(provider, "model", None)


class ServicePool:
    def __init__(self, base: Any):
        self.base = base
        self._lock = threading.Lock()
        self._variants: Dict[str, Any] = {}

    @property
    def default_model(self) -> Optional[str]:
        return default_local_model(self.base)

    def get(self, model: Optional[str], thinking: bool = False) -> Any:
        if not model or model == self.default_model:
            return self.base
        with self._lock:
            svc = self._variants.get(model)
            if svc is None:
                svc = self._variants[model] = self._build(model, thinking)
            return svc

    def _build(self, model: str, thinking: bool = False) -> Any:
        from api.service_factory import MockService
        if isinstance(self.base, MockService):           # the same fake, under another name
            return MockService(model=model)
        from language import config as lconfig
        from language.providers.ollama import OllamaProvider
        from language.router import Router
        from language.service import NeSyService

        inner = base_router(self.base.router)
        providers = dict(inner.providers)                # the same Gemini instance
        think = think_setting(thinking)
        providers["slm"] = OllamaProvider(model=model, think=think)
        router = Router(providers, inner.normaliser,
                        large_slm=OllamaProvider(model=model, think=think,
                                                 text_cap=lconfig.SLM_LARGE_TEXT_CAP),
                        cache=inner.cache, large_findings=inner.large_findings,
                        default_mode=inner.default_mode)
        svc = NeSyService(self.base.pipeline, router, self.base.prove, self.base.payload)
        guard_service(svc)
        instrument(svc)
        return svc
