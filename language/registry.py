"""Task 3.2: Provider registry.

FastAPI (Phase 4) receives a provider name from React, such as "slm" or "llm",
and calls get_provider(name). Adapters register themselves here:

    Task 3.3:  register("slm", lambda: OllamaProvider(...))
    Task 3.4:  register("llm", lambda: ClaudeProvider(...))

Providers are created once and reused, so a model client is not rebuilt
on every request.
"""
from typing import Callable, Dict, List

from language.providers.base import LanguageProvider

_factories: Dict[str, Callable[[], LanguageProvider]] = {}
_instances: Dict[str, LanguageProvider] = {}


def register(name: str, factory: Callable[[], LanguageProvider]) -> None:
    _factories[name] = factory
    _instances.pop(name, None)     # drop an old instance if re-registered


def available() -> List[str]:
    return sorted(_factories)


def get_provider(name: str) -> LanguageProvider:
    if name not in _factories:
        raise KeyError(f"Unknown provider '{name}'. Available: {available()}")
    if name not in _instances:
        _instances[name] = _factories[name]()
    return _instances[name]


def register_defaults() -> None:
    """Register the real providers. Call once when FastAPI starts."""
    from language.providers.gemini import GeminiProvider
    from language.providers.ollama import OllamaProvider
    register("slm", OllamaProvider)
    register("llm", GeminiProvider)


def clear() -> None:
    """Remove every registration. Used by tests."""
    _factories.clear()
    _instances.clear()
