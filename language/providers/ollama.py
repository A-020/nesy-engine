"""Task 3.3: SLM adapter for a local model served by Ollama.

Uses the Ollama /api/chat endpoint with the standard library only,
so no extra package is needed.

Determinism settings: temperature 0 and a fixed seed.
JSON requests pass the ParsedQuery schema as `format`, so Ollama
constrains the reply to that structure while it is generated.
"""
import json
import socket
import urllib.error
import urllib.request
from typing import List, Optional

from language import config
from language.providers.base import LanguageProvider, OutputTooLong, ProviderError


class OllamaProvider(LanguageProvider):
    name = "slm"

    def __init__(self, model: Optional[str] = None, host: Optional[str] = None,
                 think: Optional[bool] = None, timeout: Optional[float] = None,
                 text_cap: Optional[int] = None, **kwargs):
        super().__init__(model=model or config.SLM_MODEL, **kwargs)
        self.text_cap = text_cap or config.MAX_TOKENS_TEXT      # router raises it for large results
        self.host = (host or config.OLLAMA_HOST).rstrip("/")
        self.think = config.SLM_THINK if think is None else think
        self.timeout = config.SLM_TIMEOUT if timeout is None else timeout

    # ---------------- Adapter methods ----------------

    def _complete_json(self, system: str, messages: List[dict], schema: dict,
                       long_output: bool = False) -> str:
        return self._chat(system, messages, fmt=schema, long_output=long_output)

    def _complete_text(self, system: str, messages: List[dict]) -> str:
        return self._chat(system, messages, fmt=None)

    # ---------------- Ollama calls ----------------

    def build_body(self, system: str, messages: List[dict], fmt: Optional[dict],
                   long_output: bool = False) -> dict:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}] + list(messages),
            "stream": False,
            "keep_alive": config.SLM_KEEP_ALIVE,
            "options": {
                "temperature": config.SLM_TEMPERATURE,
                "seed": config.SLM_SEED,
                "num_ctx": config.SLM_CONTEXT,
                "num_predict": (config.MAX_TOKENS_JSON if fmt is not None and not long_output
                                else self.text_cap),
            },
        }
        if fmt is not None:
            body["format"] = fmt
        if self.think is not None:          # only sent when set, older models reject it
            body["think"] = self.think
        return body

    def _chat(self, system: str, messages: List[dict], fmt: Optional[dict],
              long_output: bool = False) -> str:
        data = self._post("/api/chat", self.build_body(system, messages, fmt, long_output))
        try:
            content = data["message"]["content"]
        except (KeyError, TypeError):
            raise ProviderError(f"Unexpected Ollama response: {str(data)[:200]}")
        if data.get("done_reason") == "length":
            raise OutputTooLong(content)
        return content

    def _post(self, path: str, body: dict) -> dict:
        request = urllib.request.Request(
            self.host + path,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = _error_text(exc)
            if exc.code == 404:
                raise ProviderError(
                    f"Model '{self.model}' is not installed. Run: ollama pull {self.model}")
            raise ProviderError(f"Ollama HTTP {exc.code}: {detail}")
        except (socket.timeout, TimeoutError):
            raise ProviderError(f"Ollama did not reply within {self.timeout:.0f} s")
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (socket.timeout, TimeoutError)):
                raise ProviderError(f"Ollama did not reply within {self.timeout:.0f} s")
            raise ProviderError(f"Cannot reach Ollama at {self.host}. Is it running? ({exc.reason})")
        except json.JSONDecodeError:
            raise ProviderError("Ollama returned a reply that is not JSON")

    # ---------------- Utilities ----------------

    def installed_models(self) -> List[str]:
        """Names of models already pulled, e.g. ['llama3.2:3b']."""
        request = urllib.request.Request(self.host + "/api/tags", method="GET")
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                data = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
            raise ProviderError(f"Cannot reach Ollama at {self.host}: {exc}")
        return sorted(m["name"] for m in data.get("models", []))

    def describe(self) -> dict:
        info = super().describe()
        info.update({"host": self.host, "think": self.think, "text_cap": self.text_cap,
                     "temperature": config.SLM_TEMPERATURE, "seed": config.SLM_SEED})
        return info


def _error_text(exc: urllib.error.HTTPError) -> str:
    try:
        return json.loads(exc.read().decode("utf-8")).get("error", "")
    except Exception:
        return exc.reason or ""
