"""Unit tests for Task 3.4. No API key and no internet needed: HTTP is replaced."""
import io
import json
import urllib.error

import pytest

from language import config, registry
from language.providers import GeminiProvider, ProviderError
from language.providers.gemini import to_gemini_schema
from language.schema import model_json_schema

GOOD = '{"intent": "assess", "indicators": ["no rate limiting"], "goal": null}'


def reply(text):
    return {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]},
                            "finishReason": "STOP"}]}


@pytest.fixture(autouse=True)
def neutral_config(monkeypatch):
    """Ignore personal .env settings, so the tests give the same result on every machine."""
    monkeypatch.setattr(config, "LLM_THINKING_BUDGET", None)
    monkeypatch.setattr(config, "LLM_CACHE", False)


@pytest.fixture
def provider(tmp_path):
    # High RPM so tests do not sleep. Usage and cache go to a temp folder.
    return GeminiProvider(model="gemini-2.5-flash-lite", api_key="test-key", rpm=6000, rpd=20,
                          cache=False, usage_file=str(tmp_path / "usage.json"),
                          cache_dir=str(tmp_path / "cache"))


def fake(provider, replies):
    sent = []

    def _post(path, body):
        sent.append((path, body))
        r = replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r if isinstance(r, dict) else reply(r)

    provider._post = _post
    return sent


# ---------------- Schema conversion ----------------

def test_gemini_schema_drops_unsupported_keys():
    s = to_gemini_schema(model_json_schema())
    text = json.dumps(s)
    for key in ("additionalProperties", '"title"', '"default"', "anyOf"):
        assert key not in text
    assert s["properties"]["goal"] == {"type": "string", "nullable": True,
                                       "description": s["properties"]["goal"]["description"]}
    assert s["properties"]["intent"]["enum"] == ["assess", "verify", "describe", "out_of_scope"]
    assert s["properties"]["topic"]["nullable"] is True
    assert s["required"] == ["intent"]


def test_original_schema_is_not_changed():
    original = model_json_schema()
    to_gemini_schema(original)
    assert "anyOf" in json.dumps(original)


# ---------------- Request body ----------------

def test_json_request_body(provider):
    sent = fake(provider, [GOOD])
    provider.parse("My login page has no rate limiting")
    path, body = sent[0]
    assert path == "/models/gemini-2.5-flash-lite:generateContent"
    gen = body["generationConfig"]
    assert gen["temperature"] == 0.0 and gen["seed"] == config.LLM_SEED
    assert gen["responseMimeType"] == "application/json"
    assert "responseSchema" in gen and "thinkingConfig" not in gen
    assert body["systemInstruction"]["parts"][0]["text"].startswith("You convert")
    assert body["contents"] == [{"role": "user", "parts": [{"text": "My login page has no rate limiting"}]}]


def test_retry_uses_model_role(provider):
    sent = fake(provider, ['{"intent": "assess", "indicators": []}', GOOD])
    r = provider.parse("x")
    assert r.ok and r.attempts == 2
    roles = [c["role"] for c in sent[1][1]["contents"]]
    assert roles == ["user", "model", "user"]


def test_text_request_has_no_schema(provider):
    sent = fake(provider, ["A03 Injection was found."])
    r = provider.format({"vulnerabilities": ["A03"]})
    assert r.ok and r.provider == "llm"
    assert "responseSchema" not in sent[0][1]["generationConfig"]


def test_thinking_budget_sent_only_when_set(tmp_path):
    p = GeminiProvider(api_key="k", rpm=6000, thinking_budget=0,
                       usage_file=str(tmp_path / "u.json"))
    sent = fake(p, [GOOD])
    p.parse("x")
    assert sent[0][1]["generationConfig"]["thinkingConfig"] == {"thinkingBudget": 0}


def test_thought_parts_are_ignored(provider):
    fake(provider, [{"candidates": [{"content": {"parts": [
        {"text": "thinking...", "thought": True}, {"text": GOOD}]}}]}])
    assert provider.parse("x").ok


# ---------------- Free tier protection ----------------

def test_requests_are_counted(provider):
    fake(provider, [GOOD, GOOD])
    provider.parse("a")
    provider.parse("b")
    assert provider.used_today() == 2


def test_daily_quota_stops_before_calling(provider):
    provider.rpd = 1
    sent = fake(provider, [GOOD, GOOD])
    assert provider.parse("a").ok
    r = provider.parse("b")
    assert not r.ok and r.error_kind == "provider"
    assert "Daily free quota" in r.error
    assert len(sent) == 1                       # second call never reached the API


def test_pacing_waits_between_calls(provider, monkeypatch):
    provider.rpm = 10                           # 6 s gap
    waits = []
    monkeypatch.setattr("time.sleep", lambda s: waits.append(s))
    fake(provider, [GOOD, GOOD])
    provider.parse("a")
    provider.parse("b")
    assert len(waits) == 1 and 5.5 < waits[0] <= 6.0


def test_cache_saves_quota(tmp_path):
    p = GeminiProvider(api_key="k", rpm=6000, cache=True,
                       usage_file=str(tmp_path / "u.json"), cache_dir=str(tmp_path / "c"))
    sent = fake(p, [GOOD])
    first = p.parse("same")
    second = p.parse("same")
    assert first.ok and second.ok and len(sent) == 1
    assert p.used_today() == 1


def test_cache_off_by_default(provider):
    sent = fake(provider, [GOOD, GOOD])
    provider.parse("same")
    provider.parse("same")
    assert len(sent) == 2


# ---------------- Errors ----------------

def test_missing_key(tmp_path):
    p = GeminiProvider(api_key="", usage_file=str(tmp_path / "u.json"))
    r = p.parse("x")
    assert not r.ok and "GEMINI_API_KEY" in r.error


def _http_error(code, message):
    return urllib.error.HTTPError("https://x", code, "err", {},
                                  io.BytesIO(json.dumps({"error": {"message": message}}).encode()))


@pytest.mark.parametrize("code, expected", [
    (429, "quota"),
    (403, "key was rejected"),
    (404, "not found"),
    (500, "HTTP 500"),
])
def test_http_errors(provider, monkeypatch, code, expected):
    def fake_urlopen(request, timeout):
        raise _http_error(code, "detail")
    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    r = provider.parse("x")
    assert not r.ok and r.error_kind == "provider" and expected in r.error


def test_failed_request_is_not_counted(provider, monkeypatch):
    def fake_urlopen(request, timeout):
        raise _http_error(500, "boom")
    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    provider.parse("x")
    assert provider.used_today() == 0


def test_blocked_prompt(provider):
    fake(provider, [{"promptFeedback": {"blockReason": "SAFETY"}}])
    r = provider.parse("x")
    assert not r.ok and "SAFETY" in r.error


# ---------------- Registry ----------------

def test_register_defaults_adds_both():
    registry.clear()
    try:
        registry.register_defaults()
        assert registry.available() == ["llm", "slm"]
        assert isinstance(registry.get_provider("llm"), GeminiProvider)
    finally:
        registry.clear()


def test_output_cap_and_max_tokens_stop(provider):
    sent = fake(provider, [{"candidates": [{"content": {"parts": [{"text": "loop"}]},
                                            "finishReason": "MAX_TOKENS"}]}])
    r = provider.format({})
    assert sent[0][1]["generationConfig"]["maxOutputTokens"] == config.LLM_MAX_TOKENS_TEXT
    assert not r.ok and r.error_kind == "validation"
