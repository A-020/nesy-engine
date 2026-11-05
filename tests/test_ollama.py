"""Unit tests for Task 3.3. Ollama is NOT needed: HTTP calls are replaced."""
import io
import json
import socket
import urllib.error

import pytest

from language import config, registry
from language.providers import OllamaProvider, ProviderError
from language.schema import model_json_schema

GOOD = '{"intent": "assess", "indicators": ["no rate limiting"], "goal": null}'


@pytest.fixture(autouse=True)
def neutral_config(monkeypatch):
    """Ignore personal .env settings, so the tests give the same result on every machine."""
    monkeypatch.setattr(config, "SLM_THINK", None)


def fake_chat(provider, replies):
    """Replace _post. Each call returns the next reply as an Ollama chat response."""
    sent = []

    def _post(path, body):
        sent.append((path, body))
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return {"message": {"role": "assistant", "content": reply}}

    provider._post = _post
    return sent


# ---------------- Request body ----------------

def test_json_request_body():
    p = OllamaProvider(model="llama3.2:3b")
    sent = fake_chat(p, [GOOD])
    p.parse("My login page has no rate limiting")
    path, body = sent[0]
    assert path == "/api/chat"
    assert body["model"] == "llama3.2:3b"
    assert body["stream"] is False
    assert body["format"] == model_json_schema()
    assert body["options"]["temperature"] == 0.0
    assert body["options"]["seed"] == config.SLM_SEED
    assert body["messages"][0]["role"] == "system"
    assert body["messages"][-1] == {"role": "user", "content": "My login page has no rate limiting"}
    assert "think" not in body


def test_text_request_has_no_format():
    p = OllamaProvider(model="llama3.2:3b")
    sent = fake_chat(p, ["A03 was found."])
    r = p.format({"vulnerabilities": ["A03"]})
    assert r.ok and r.provider == "slm"
    assert "format" not in sent[0][1]


def test_think_flag_sent_only_when_set():
    p = OllamaProvider(model="qwen3:4b", think=False)
    sent = fake_chat(p, [GOOD])
    p.parse("x")
    assert sent[0][1]["think"] is False


def test_same_input_gives_identical_request():
    p = OllamaProvider(model="llama3.2:3b")
    sent = fake_chat(p, [GOOD, GOOD])
    p.parse("same text")
    p.parse("same text")
    assert sent[0][1] == sent[1][1]


# ---------------- Parsing through the base class ----------------

def test_parse_success():
    p = OllamaProvider(model="llama3.2:3b")
    fake_chat(p, [GOOD])
    r = p.parse("x")
    assert r.ok and r.provider == "slm" and r.model == "llama3.2:3b"
    assert r.query.indicators == ["no rate limiting"]


def test_retry_is_sent_to_ollama():
    p = OllamaProvider(model="llama3.2:3b")
    sent = fake_chat(p, ['{"intent": "assess", "indicators": []}', GOOD])
    r = p.parse("x")
    assert r.ok and r.attempts == 2
    assert sent[1][1]["messages"][-1]["role"] == "user"
    assert "not valid" in sent[1][1]["messages"][-1]["content"]


# ---------------- Error mapping (real _post with urlopen replaced) ----------------

def _patch_urlopen(monkeypatch, exc):
    def fake_urlopen(request, timeout):
        raise exc
    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)


def _http_error(code, message):
    return urllib.error.HTTPError(
        "http://localhost:11434/api/chat", code, "error", {},
        io.BytesIO(json.dumps({"error": message}).encode()))


def test_model_not_pulled(monkeypatch):
    _patch_urlopen(monkeypatch, _http_error(404, "model not found"))
    r = OllamaProvider(model="phi4-mini").parse("x")
    assert not r.ok and r.error_kind == "provider"
    assert "ollama pull phi4-mini" in r.error


def test_ollama_not_running(monkeypatch):
    _patch_urlopen(monkeypatch, urllib.error.URLError(ConnectionRefusedError(10061, "refused")))
    r = OllamaProvider(model="llama3.2:3b").parse("x")
    assert not r.ok and r.error_kind == "provider"
    assert "Is it running" in r.error


def test_timeout(monkeypatch):
    _patch_urlopen(monkeypatch, socket.timeout("timed out"))
    r = OllamaProvider(model="llama3.2:3b", timeout=5).parse("x")
    assert not r.ok and r.error_kind == "provider"
    assert "5 s" in r.error


def test_server_error(monkeypatch):
    _patch_urlopen(monkeypatch, _http_error(500, "out of memory"))
    r = OllamaProvider(model="llama3.2:3b").format({})
    assert not r.ok and "out of memory" in r.error


def test_unexpected_response_shape():
    p = OllamaProvider(model="llama3.2:3b")
    p._post = lambda path, body: {"done": True}
    r = p.parse("x")
    assert not r.ok and r.error_kind == "provider"


# ---------------- Registry ----------------

def test_register_defaults_adds_slm():
    registry.clear()
    try:
        registry.register_defaults()
        p = registry.get_provider("slm")
        assert isinstance(p, OllamaProvider) and p.model == config.SLM_MODEL
    finally:
        registry.clear()


def test_output_cap_is_sent():
    p = OllamaProvider(model="qwen3:4b")
    sent = fake_chat(p, [GOOD, "text"])
    p.parse("x")
    p.format({})
    assert sent[0][1]["options"]["num_predict"] == config.MAX_TOKENS_JSON
    assert sent[1][1]["options"]["num_predict"] == config.MAX_TOKENS_TEXT


def test_length_stop_is_detected():
    p = OllamaProvider(model="qwen3:4b")
    p._post = lambda path, body: {"message": {"content": "loop loop"}, "done_reason": "length"}
    r = p.format({})
    assert not r.ok and r.error_kind == "validation" and "too long" in r.error
    assert r.text == "loop loop"          # kept for diagnosis


def test_long_json_uses_text_cap():
    p = OllamaProvider(model="qwen3:4b")
    body = p.build_body("s", [], fmt={"type": "object"}, long_output=True)
    assert body["options"]["num_predict"] == config.MAX_TOKENS_TEXT and "format" in body
