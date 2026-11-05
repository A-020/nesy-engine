"""Task 4.16 (backend): the local models the user can choose.

    chat_models(settings) -> [{"name", "family", "parameter_size", "thinking"}, ...]

Asks Ollama for the pulled models (GET /api/tags) and keeps those that can
generate text (POST /api/show reports "completion" in capabilities). Embedding
models such as nomic-embed-text cannot answer, so they are not offered.
Older Ollama versions do not report capabilities; their models are kept.

"thinking" is True for models that think before answering (for example qwen3).
The pool turns thinking off for them (api/model_pool.py), as Phase 3 did with
SLM_THINK=false; otherwise the thinking fills the output cap and the reply is cut off.

The list is cached for CACHE_S seconds, so the model menu and every message
do not each ask Ollama. Every call has a hard time limit (TIMEOUT_S).
"""
import threading
import time
from typing import Any, Dict, List, Optional

import httpx

from api.config import Settings

CACHE_S = 30.0
TIMEOUT_S = 2.0


class OllamaUnavailable(Exception):
    """Ollama could not be asked for its models."""


_lock = threading.Lock()
_cache: Dict[str, Any] = {"at": 0.0, "url": None, "models": None}


def _capabilities(client: httpx.Client, base: str, name: str) -> Optional[List[str]]:
    """The model's capabilities, or None when Ollama does not say (older versions, errors)."""
    try:
        r = client.post(f"{base}/api/show", json={"model": name})
        r.raise_for_status()
        caps = r.json().get("capabilities")
    except (httpx.HTTPError, ValueError):
        return None          # cannot tell: keep it; a real failure is reported when it answers
    return list(caps) if isinstance(caps, list) else None


def fetch_chat_models(base_url: str) -> List[Dict[str, Optional[str]]]:
    base = base_url.rstrip("/")
    try:
        with httpx.Client(timeout=TIMEOUT_S) as client:
            r = client.get(f"{base}/api/tags")
            r.raise_for_status()
            out = []
            for m in r.json().get("models", []):
                name = m.get("name") or m.get("model")
                if not name:
                    continue
                caps = _capabilities(client, base, name)
                if caps is not None and "completion" not in caps:
                    continue                                  # for example an embedding model
                details = m.get("details") or {}
                out.append({"name": name, "family": details.get("family"),
                            "parameter_size": details.get("parameter_size"),
                            "thinking": bool(caps and "thinking" in caps)})
    except (httpx.HTTPError, ValueError) as exc:
        raise OllamaUnavailable(f"{type(exc).__name__}: {exc}") from exc
    return sorted(out, key=lambda m: str(m["name"]))


def chat_models(settings: Settings, fresh: bool = False) -> List[Dict[str, Optional[str]]]:
    """The cached list. Raises OllamaUnavailable when Ollama cannot be reached."""
    url = settings.ollama_url
    with _lock:
        hit = (not fresh and _cache["models"] is not None and _cache["url"] == url
               and time.monotonic() - _cache["at"] < CACHE_S)
        if hit:
            return list(_cache["models"])
    models = fetch_chat_models(url)
    with _lock:
        _cache.update(at=time.monotonic(), url=url, models=models)
    return list(models)


def clear_cache() -> None:
    with _lock:
        _cache.update(at=0.0, url=None, models=None)
