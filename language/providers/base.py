"""Task 3.2: Provider abstraction layer.

Every language model (SLM or LLM) is wrapped in a class that extends
LanguageProvider. A new adapter only implements two low-level methods:

    _complete_json(system, messages, schema, long_output) -> str   raw model text
    _complete_text(system, messages)         -> str   raw model text

All shared behaviour lives here, so it is identical for every model:
  - JSON extraction and schema validation
  - one retry with the validation error fed back to the model
  - timing, error classification and the result envelopes

The rest of the system calls only parse() and format().
"""
import re
import time
from abc import ABC, abstractmethod
from typing import Any, Callable, List, NamedTuple, Optional

from pydantic import ValidationError

from language import prompts
from language.schema import FormatResult, ParsedQuery, ParseResult, model_json_schema

DEFAULT_MAX_ATTEMPTS = 2

_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)


class Structured(NamedTuple):
    """Result of one structured request. value is None when ok is False."""
    value: Any
    raw_output: str
    attempts: int
    latency_ms: int
    error: Optional[str]
    error_kind: Optional[str]

    @property
    def ok(self) -> bool:
        return self.error is None


class OutputTooLong(Exception):
    """The model hit the output cap. Usually a repetition loop.

    This is a problem with the reply, not with the connection, so it is
    treated like a validation error (retry), not a provider error (fallback).
    """


class ProviderError(Exception):
    """The model could not be reached: timeout, rate limit, missing key, server down.

    Adapters raise this for transport problems. It is NOT used for bad replies.
    """


def extract_json(raw: str) -> str:
    """Remove a markdown code fence if the model added one. Nothing else.

    Small models often wrap JSON in ```json ... ```. Any other extra text
    is left in place, so schema validation rejects it.
    """
    text = raw.strip()
    match = _FENCE.match(text)
    return match.group(1) if match else text


def _short_error(exc: ValidationError) -> str:
    """One readable line per problem, used in the retry prompt and the log."""
    parts = []
    for err in exc.errors():
        where = ".".join(str(p) for p in err["loc"]) or "object"
        parts.append(f"{where}: {err['msg']}")
    return "; ".join(parts)


class LanguageProvider(ABC):
    """Base class for every SLM and LLM adapter."""

    name: str = ""   # "slm", "llm" or "mock"

    def __init__(self, model: str, max_attempts: int = DEFAULT_MAX_ATTEMPTS):
        if not self.name:
            raise TypeError("Provider subclasses must set a name")
        self.model = model
        self.max_attempts = max_attempts

    # ---------------- Adapter methods (Tasks 3.3 and 3.4) ----------------

    @abstractmethod
    def _complete_json(self, system: str, messages: List[dict], schema: dict,
                       long_output: bool = False) -> str:
        """Send one request that must return JSON. Return the raw text.

        long_output=True allows the longer text cap, for JSON that wraps a
        paragraph (the formatter's {"explanation": ...}).
        """

    @abstractmethod
    def _complete_text(self, system: str, messages: List[dict]) -> str:
        """Send one request that returns free text. Return the raw text."""

    # ---------------- Public interface ----------------

    def parse(self, user_text: str) -> ParseResult:
        """Natural language query in, validated ParseResult out. Never raises."""
        start = time.perf_counter()
        s = self.structured(prompts.PARSER_SYSTEM, prompts.parser_messages(user_text),
                            model_json_schema(), ParsedQuery.model_validate_json)
        return self._parse_result(start, s.attempts, s.raw_output, query=s.value,
                                  error=s.error, kind=s.error_kind)

    def structured(self, system: str, messages: List[dict], schema: dict,
                   validate: Callable[[str], Any], long_output: bool = False) -> "Structured":
        """One JSON request with validation and one retry. Never raises.

        `validate` receives the JSON text and returns the checked value, or
        raises ValidationError or ValueError. Used by parse() (Task 3.5) and
        by the semantic mapper (Task 3.5B).
        """
        start = time.perf_counter()
        raw = ""
        error: Optional[str] = None

        for attempt in range(1, self.max_attempts + 1):
            try:
                raw = self._complete_json(system, messages, schema, long_output)
            except ProviderError as exc:
                return Structured(None, raw, attempt, self._elapsed_ms(start), str(exc), "provider")
            except OutputTooLong as exc:
                raw = str(exc)
                error = "reply was too long and was cut off; return only the JSON object"
                messages = messages + [
                    {"role": "user", "content": prompts.RETRY_TEMPLATE.format(error=error)}]
                continue

            try:
                value = validate(extract_json(raw))
                return Structured(value, raw, attempt, self._elapsed_ms(start), None, None)
            except (ValidationError, ValueError) as exc:
                error = _short_error(exc) if isinstance(exc, ValidationError) else str(exc)
                # Show the model its reply and the error, then ask again.
                messages = messages + [
                    {"role": "assistant", "content": raw},
                    {"role": "user", "content": prompts.RETRY_TEMPLATE.format(error=error)},
                ]

        return Structured(None, raw, self.max_attempts, self._elapsed_ms(start), error, "validation")

    def format(self, payload: dict) -> FormatResult:
        """Engine payload in, readable explanation out. Never raises.

        The fact check and fallback live in language/formatter.py (Task 3.6).
        """
        return self.complete_text(prompts.FORMATTER_SYSTEM, prompts.formatter_messages(payload))

    def complete_text(self, system: str, messages: List[dict]) -> FormatResult:
        """One free-text request. Never raises."""
        start = time.perf_counter()
        try:
            text = self._complete_text(system, messages)
        except OutputTooLong as exc:
            # Keep the cut-off text: it shows WHY the reply was too long
            # (a repetition loop, leaked thinking, or just verbose).
            r = self._format_result(start, error="reply was too long and was cut off",
                                    kind="validation")
            return r.model_copy(update={"text": str(exc) or None})
        except ProviderError as exc:
            return self._format_result(start, error=str(exc), kind="provider")

        text = text.strip()
        if not text:
            return self._format_result(start, error="Model returned empty text", kind="validation")
        return self._format_result(start, text=text)

    def describe(self) -> dict:
        return {"provider": self.name, "model": self.model, "prompt_version": prompts.PROMPT_VERSION}

    def remaining_requests(self) -> Optional[int]:
        """Requests left today, or None when there is no quota (local models)."""
        return None

    # ---------------- Helpers ----------------

    @staticmethod
    def _elapsed_ms(start: float) -> int:
        return int((time.perf_counter() - start) * 1000)

    def _parse_result(self, start, attempts, raw, query=None, error=None, kind=None) -> ParseResult:
        return ParseResult(
            ok=query is not None, query=query, provider=self.name, model=self.model,
            attempts=attempts, latency_ms=self._elapsed_ms(start), raw_output=raw,
            error=error, error_kind=kind,
        )

    def _format_result(self, start, text=None, error=None, kind=None) -> FormatResult:
        return FormatResult(
            ok=text is not None, text=text, provider=self.name, model=self.model,
            latency_ms=self._elapsed_ms(start), error=error, error_kind=kind,
        )
