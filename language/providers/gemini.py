"""Task 3.4: LLM adapter for the Gemini API (free tier).

Uses the REST endpoint with the standard library only.

Free tier protection (your project allows 20 requests per day per model):
  - Pacing:      waits so requests never exceed LLM_RPM per minute.
  - Daily guard: counts requests per day and stops BEFORE the quota is hit,
                 so the router (Task 3.7) can fall back to the SLM at once.
  - Dev cache:   with LLM_CACHE=true, an identical request is answered from
                 disk without spending quota. Keep it OFF for evaluation,
                 or the determinism results would be meaningless.
"""
import copy
import hashlib
import json
import socket
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

from language import config
from language.providers.base import LanguageProvider, OutputTooLong, ProviderError

# Gemini daily quotas reset at midnight Pacific time. A fixed UTC-8 offset
# is close enough for a local warning counter.
_QUOTA_TZ = timezone(timedelta(hours=-8))

# JSON Schema keys that Gemini's responseSchema does not accept.
_UNSUPPORTED_KEYS = {"title", "default", "additionalProperties", "$schema"}


def to_gemini_schema(schema: dict) -> dict:
    """Convert a Pydantic JSON Schema into Gemini's responseSchema format.

    Changes: removes unsupported keys and turns anyOf[X, null] into
    {type: X, nullable: true}. Pydantic still validates the full schema
    afterwards, so nothing is lost.
    """
    def convert(node):
        if isinstance(node, list):
            return [convert(n) for n in node]
        if not isinstance(node, dict):
            return node
        node = {k: v for k, v in node.items() if k not in _UNSUPPORTED_KEYS}
        if "anyOf" in node:
            options = node.pop("anyOf")
            non_null = [o for o in options if o.get("type") != "null"]
            if len(non_null) == 1 and len(options) == 2:
                node.update(convert(non_null[0]))
                node["nullable"] = True
            else:
                node["anyOf"] = convert(options)
        return {k: convert(v) for k, v in node.items()}

    return convert(copy.deepcopy(schema))


class GeminiProvider(LanguageProvider):
    name = "llm"

    def __init__(self, model: Optional[str] = None, api_key: Optional[str] = None,
                 rpm: Optional[int] = None, rpd: Optional[int] = None,
                 cache: Optional[bool] = None, thinking_budget: Optional[int] = None,
                 timeout: Optional[float] = None, usage_file: Optional[str] = None,
                 cache_dir: Optional[str] = None, **kwargs):
        super().__init__(model=model or config.LLM_MODEL, **kwargs)
        self.api_key = api_key if api_key is not None else config.GEMINI_API_KEY
        self.rpm = rpm or config.LLM_RPM
        self.rpd = rpd or config.LLM_RPD
        self.cache = config.LLM_CACHE if cache is None else cache
        self.thinking_budget = (config.LLM_THINKING_BUDGET
                                if thinking_budget is None else thinking_budget)
        self.timeout = timeout or config.LLM_TIMEOUT
        self.usage_file = Path(usage_file or config.LLM_USAGE_FILE)
        self.cache_dir = Path(cache_dir or config.LLM_CACHE_DIR)
        self._last_call: Optional[float] = None    # None until the first request

    # ---------------- Adapter methods ----------------

    def _complete_json(self, system: str, messages: List[dict], schema: dict,
                       long_output: bool = False) -> str:
        return self._generate(system, messages, schema, long_output)

    def _complete_text(self, system: str, messages: List[dict]) -> str:
        return self._generate(system, messages, None)

    # ---------------- Request ----------------

    def build_body(self, system: str, messages: List[dict], schema: Optional[dict],
                   long_output: bool = False) -> dict:
        generation = {"temperature": config.LLM_TEMPERATURE, "seed": config.LLM_SEED,
                      "maxOutputTokens": (config.LLM_MAX_TOKENS_JSON
                                          if schema is not None and not long_output
                                          else config.LLM_MAX_TOKENS_TEXT)}
        if schema is not None:
            generation["responseMimeType"] = "application/json"
            generation["responseSchema"] = to_gemini_schema(schema)
        if self.thinking_budget is not None:
            generation["thinkingConfig"] = {"thinkingBudget": self.thinking_budget}

        contents = [
            # Gemini names the assistant role "model".
            {"role": "model" if m["role"] == "assistant" else "user",
             "parts": [{"text": m["content"]}]}
            for m in messages
        ]
        return {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": contents,
            "generationConfig": generation,
        }

    def _generate(self, system: str, messages: List[dict], schema: Optional[dict],
                  long_output: bool = False) -> str:
        if not self.api_key:
            raise ProviderError("GEMINI_API_KEY is not set in .env")

        body = self.build_body(system, messages, schema, long_output)
        key = hashlib.sha256(
            json.dumps({"model": self.model, "body": body}, sort_keys=True).encode()
        ).hexdigest()

        if self.cache:
            cached = self._cache_get(key)
            if cached is not None:
                return cached

        self._check_daily_quota()
        self._pace()
        data = self._post(f"/models/{self.model}:generateContent", body)
        self._count_request()

        text = _extract_text(data)
        if self.cache:
            self._cache_put(key, text)
        return text

    def _post(self, path: str, body: dict) -> dict:
        request = urllib.request.Request(
            config.GEMINI_HOST + path,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-goog-api-key": self.api_key},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise ProviderError(_http_message(exc.code, _error_text(exc), self.model))
        except (socket.timeout, TimeoutError):
            raise ProviderError(f"Gemini did not reply within {self.timeout:.0f} s")
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (socket.timeout, TimeoutError)):
                raise ProviderError(f"Gemini did not reply within {self.timeout:.0f} s")
            raise ProviderError(f"Cannot reach the Gemini API. Check your internet. ({exc.reason})")
        except json.JSONDecodeError:
            raise ProviderError("Gemini returned a reply that is not JSON")

    # ---------------- Free tier protection ----------------

    def _pace(self) -> None:
        if self._last_call is not None:             # the first request never waits
            wait = self._last_call + 60.0 / self.rpm - time.monotonic()
            if wait > 0:
                time.sleep(wait)
        self._last_call = time.monotonic()

    @staticmethod
    def _today() -> str:
        return datetime.now(_QUOTA_TZ).strftime("%Y-%m-%d")

    def _read_usage(self) -> dict:
        try:
            return json.loads(self.usage_file.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def used_today(self) -> int:
        return self._read_usage().get(self._today(), {}).get(self.model, 0)

    def _check_daily_quota(self) -> None:
        used = self.used_today()
        if used >= self.rpd:
            raise ProviderError(
                f"Daily free quota reached for {self.model} ({used}/{self.rpd}). "
                "It resets at midnight Pacific time (4 pm Malaysia time).")

    def _count_request(self) -> None:
        usage = self._read_usage()
        today = self._today()
        usage = {today: usage.get(today, {})}      # keep only today
        usage[today][self.model] = usage[today].get(self.model, 0) + 1
        self.usage_file.parent.mkdir(parents=True, exist_ok=True)
        self.usage_file.write_text(json.dumps(usage, indent=2), encoding="utf-8")

    def _cache_get(self, key: str) -> Optional[str]:
        path = self.cache_dir / f"{key}.txt"
        return path.read_text(encoding="utf-8") if path.exists() else None

    def _cache_put(self, key: str, text: str) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        (self.cache_dir / f"{key}.txt").write_text(text, encoding="utf-8")

    # ---------------- Utilities ----------------

    def remaining_requests(self) -> Optional[int]:
        """Requests left today on the free tier (local count, see _count_request)."""
        if not self.api_key:
            return 0
        return max(0, self.rpd - self.used_today())

    def list_models(self) -> List[str]:
        """Model IDs that support generateContent for this key. Uses no quota."""
        if not self.api_key:
            raise ProviderError("GEMINI_API_KEY is not set in .env")
        request = urllib.request.Request(
            config.GEMINI_HOST + "/models?pageSize=200",
            headers={"x-goog-api-key": self.api_key}, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise ProviderError(_http_message(exc.code, _error_text(exc), self.model))
        except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
            raise ProviderError(f"Cannot reach the Gemini API: {exc}")
        return sorted(
            m["name"].split("/", 1)[-1] for m in data.get("models", [])
            if "generateContent" in m.get("supportedGenerationMethods", []))

    def describe(self) -> dict:
        info = super().describe()
        info.update({"rpm": self.rpm, "rpd": self.rpd, "cache": self.cache,
                     "temperature": config.LLM_TEMPERATURE, "seed": config.LLM_SEED,
                     "thinking_budget": self.thinking_budget})
        return info


# ---------------- Helpers ----------------

def _extract_text(data: dict) -> str:
    candidates = data.get("candidates") or []
    if not candidates:
        reason = (data.get("promptFeedback") or {}).get("blockReason", "no candidates")
        raise ProviderError(f"Gemini returned no answer ({reason})")
    first = candidates[0]
    parts = (first.get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    if first.get("finishReason") == "MAX_TOKENS":
        raise OutputTooLong(text)
    if not text:
        raise ProviderError(f"Gemini returned no text (finishReason {first.get('finishReason')})")
    return text


def _error_text(exc: urllib.error.HTTPError) -> str:
    try:
        return json.loads(exc.read().decode("utf-8"))["error"]["message"]
    except Exception:
        return str(exc.reason or "")


def _http_message(code: int, detail: str, model: str) -> str:
    if code == 429:
        return f"Gemini rate limit or daily quota reached for {model}. {detail[:150]}"
    if code in (401, 403):
        return f"Gemini API key was rejected. Check GEMINI_API_KEY. {detail[:150]}"
    if code == 404:
        return (f"Model '{model}' was not found or is not available to this key. "
                f"Google says: {detail[:200]}")
    return f"Gemini HTTP {code}: {detail[:200]}"
