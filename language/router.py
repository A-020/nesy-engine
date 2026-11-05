"""Task 3.7: Model selection (manual only).

The user chooses the model for every request with the React switch:

    slm    the local model (default)
    llm    the cloud model

The system NEVER switches models on its own: no automatic routing and no
automatic fallback to the other model. Every answer therefore comes from
exactly the model the user picked, which keeps results easy to explain and
to evaluate.

When the chosen model cannot answer (unreachable, timeout, out of quota):
  - parsing reports a clear error that names the model and suggests the
    other one, and the engine is not run on a guess;
  - formatting shows the engine's own deterministic sentences, so the facts
    are still complete and correct, with the same message.

Two settings that do NOT switch models:
  - Large results (3+ findings) on the SLM use a larger output cap, so a
    complete explanation fits (same model, more room).
  - Explanation cache: the same payload explained by the same model, prompt
    and checker shows the same text. Only model-written explanations are
    cached. Turn it off (EXPLAIN_CACHE=false) for evaluation runs.
"""
import hashlib
import json
from pathlib import Path
from typing import Dict, Literal, Optional, Tuple

from pydantic import BaseModel, ConfigDict

from language import config
from language.cited_formatter import (CHECKER_VERSION, PROMPT_VERSION, CitedExplanation,
                                      CitedFormatter, ExplainedSentence)
from language.facts import build_facts, render_facts
from language.parser import InputParser, ParsedInput
from language.providers.base import LanguageProvider
from language.schema import ParseResult

Mode = Literal["slm", "llm"]
MODES = ("slm", "llm")
LABELS = {"slm": "the local model (SLM)", "llm": "Gemini (LLM)"}

# Requests a stage may need on a quota-limited model, so it is not started
# when it would run out halfway: parse + one retry + one mapping call, and
# one formatting call + one targeted retry.
PARSE_COST = 3
FORMAT_COST = 2


class RouteStep(BaseModel):
    """Which model produced this part of the answer, for the audit trail."""

    model_config = ConfigDict(extra="forbid")

    stage: Literal["parse", "format"]
    mode: Mode                      # what the user chose
    used: str                       # "slm", "llm" or "engine" (deterministic sentences)
    model: str
    cached: bool = False
    message: Optional[str] = None   # shown to the user when the chosen model could not answer


class ExplanationCache:
    """Disk cache of checked explanations, keyed by payload + model + versions."""

    def __init__(self, directory: str, enabled: bool = True):
        self.dir = Path(directory)
        self.enabled = enabled
        self._memory: Dict[str, CitedExplanation] = {}

    @staticmethod
    def key(payload: dict, provider: LanguageProvider) -> str:
        body = {"payload": payload, "provider": provider.name, "model": provider.model,
                "text_cap": getattr(provider, "text_cap", None),
                "prompt": PROMPT_VERSION, "checker": CHECKER_VERSION}
        return hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()

    def get(self, key: str) -> Optional[CitedExplanation]:
        if not self.enabled:
            return None
        if key in self._memory:
            return self._memory[key]
        path = self.dir / f"{key}.json"
        if path.exists():
            exp = CitedExplanation.model_validate_json(path.read_text(encoding="utf-8"))
            self._memory[key] = exp
            return exp
        return None

    def put(self, key: str, exp: CitedExplanation) -> None:
        if not self.enabled or exp.source != "model":
            return
        self._memory[key] = exp
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / f"{key}.json").write_text(exp.model_dump_json(), encoding="utf-8")


def unavailable_message(mode: str, detail: str) -> str:
    other = "slm" if mode == "llm" else "llm"
    label = LABELS[mode][0].upper() + LABELS[mode][1:]       # keep "SLM" and "LLM" in capitals
    return (f"{label} could not answer ({detail}). "
            f"Switch to {LABELS[other]} to try again.")


class Router:
    def __init__(self, providers: Dict[str, LanguageProvider], normaliser,
                 large_slm: Optional[LanguageProvider] = None,
                 cache: Optional[ExplanationCache] = None,
                 large_findings: int = config.LARGE_FINDINGS,
                 default_mode: str = config.ROUTER_MODE):
        if "slm" not in providers:
            raise ValueError("The router needs at least the 'slm' provider")
        if default_mode not in MODES:
            raise ValueError(f"default_mode must be one of {MODES}")
        self.providers = providers
        self.normaliser = normaliser
        self.large_slm = large_slm or providers["slm"]
        self.cache = cache or ExplanationCache(config.EXPLAIN_CACHE_DIR, enabled=False)
        self.large_findings = large_findings
        self.default_mode = default_mode
        self._parsers: Dict[str, InputParser] = {}

    @classmethod
    def from_config(cls, normaliser) -> "Router":
        from language import registry
        from language.providers.ollama import OllamaProvider
        registry.register_defaults()
        providers = {name: registry.get_provider(name) for name in registry.available()}
        return cls(providers, normaliser,
                   large_slm=OllamaProvider(text_cap=config.SLM_LARGE_TEXT_CAP),
                   cache=ExplanationCache(config.EXPLAIN_CACHE_DIR, config.EXPLAIN_CACHE))

    # ---------------- Helpers ----------------

    def _mode(self, mode: Optional[str]) -> str:
        mode = mode or self.default_mode
        if mode not in MODES:
            raise ValueError(f"Unknown mode '{mode}'. Use one of {MODES}")
        return mode

    def check_available(self, mode: str, need: int) -> Optional[str]:
        """None if the model can take `need` requests now, else the reason it cannot."""
        p = self.providers.get(mode)
        if p is None:
            return "not configured"
        left = p.remaining_requests()
        if left is not None and left < need:
            return "daily quota used up" if left == 0 else f"only {left} requests left today"
        return None

    def _parser(self, mode: str) -> InputParser:
        if mode not in self._parsers:
            self._parsers[mode] = InputParser(self.providers[mode], self.normaliser)
        return self._parsers[mode]

    # ---------------- Parse ----------------

    def parse(self, text: str, mode: Optional[str] = None) -> Tuple[ParsedInput, RouteStep]:
        mode = self._mode(mode)
        reason = self.check_available(mode, PARSE_COST)
        if reason:
            msg = unavailable_message(mode, reason)
            model = getattr(self.providers.get(mode), "model", "none")
            result = ParseResult(ok=False, provider=mode, model=model, attempts=1, latency_ms=0,
                                 raw_output="", error=msg, error_kind="provider")
            return (ParsedInput(ok=False, parse=result, error=msg),
                    RouteStep(stage="parse", mode=mode, used=mode, model=model, message=msg))

        out = self._parser(mode).parse(text)
        msg = None
        if not out.ok and out.parse.error_kind == "provider":
            msg = unavailable_message(mode, out.error)
        return out, RouteStep(stage="parse", mode=mode, used=mode,
                              model=self.providers[mode].model, message=msg)

    # ---------------- Explain ----------------

    def _engine_only(self, payload: dict, msg: str, facts=None) -> CitedExplanation:
        """The engine's own sentences: complete and correct, no model involved."""
        facts = facts if facts is not None else build_facts(payload)
        sentences = [ExplainedSentence(text=f.sentence, facts=[f.id], source="engine") for f in facts]
        return CitedExplanation(text=render_facts(facts), sentences=sentences, facts=facts, checks=[],
                                metrics=CitedFormatter._metrics(facts, [], [], sentences),
                                source="fallback", error=msg, error_kind="provider")

    def explain(self, payload: dict, mode: Optional[str] = None, facts=None,
                system: Optional[str] = None) -> Tuple[CitedExplanation, RouteStep]:
        """Explain a forward result (payload), or prebuilt facts such as a verify proof
        or a describe lookup. With `facts`, the payload is only used for the cache key
        and the size check. `system` replaces the formatter prompt (describe)."""
        mode = self._mode(mode)
        large = (len(payload.get("findings", [])) >= self.large_findings
                 or (facts is not None and len(facts) >= config.LARGE_FACTS))
        provider = self.large_slm if mode == "slm" and large else self.providers.get(mode)

        reason = self.check_available(mode, FORMAT_COST)
        if reason:
            msg = unavailable_message(mode, reason)
            return (self._engine_only(payload, msg, facts),
                    RouteStep(stage="format", mode=mode, used="engine", model="deterministic",
                              message=msg))

        key = self.cache.key(payload, provider)
        hit = self.cache.get(key)
        if hit is not None:
            return hit, RouteStep(stage="format", mode=mode, used=mode, model=provider.model,
                                  cached=True)

        formatter = CitedFormatter(provider)
        exp = (formatter.explain_facts(facts, system=system) if facts is not None
               else formatter.explain(payload))
        if exp.source == "fallback" and exp.error_kind == "provider":
            msg = unavailable_message(mode, exp.error)
            return (exp.model_copy(update={"error": msg}),
                    RouteStep(stage="format", mode=mode, used="engine", model="deterministic",
                              message=msg))
        self.cache.put(key, exp)
        return exp, RouteStep(stage="format", mode=mode, used=mode, model=provider.model)
