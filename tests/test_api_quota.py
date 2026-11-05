"""Task 4.8 tests: Gemini quota, the two locks and the error format.

No request reaches Gemini or Ollama. GeminiProvider is used only for its
local usage counter (data file in tmp_path), and the Ollama check is a stub.
"""
import json
import threading
import time
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from api.quota import (GuardedRouter, guard_provider, guard_service, llm_quota, model_status)
from api.routers.health import Check
from api.stages import InstrumentedRouter, instrument
from language.providers.gemini import GeminiProvider
from language.router import Router
from tests.test_api_messages import FakeService, client_for, events_of, new_chat, send  # noqa: F401


def gemini(tmp_path, rpd=20, key="test-key"):
    return GeminiProvider(api_key=key, rpd=rpd, rpm=600000, cache=False,
                          usage_file=str(tmp_path / "usage.json"))


def hammer(fn, n):
    """Starts n threads at the same moment, each calling fn() once."""
    barrier = threading.Barrier(n)
    errors = []

    def run():
        barrier.wait()
        try:
            fn()
        except Exception as exc:                        # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=run) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    return errors


# ---------------------------------------------------------------- usage lock

def _slow_reads(provider):
    """Widens the gap between reading and writing the usage file, as a busy server would."""
    original = provider._read_usage

    def slow():
        data = original()
        time.sleep(0.02)
        return data
    provider._read_usage = slow


def test_without_the_lock_concurrent_requests_are_undercounted(tmp_path):
    p = gemini(tmp_path)
    _slow_reads(p)
    hammer(p._count_request, 10)
    assert p.used_today() < 10                          # the bug Task 4.8 fixes


def test_with_the_lock_every_request_is_counted(tmp_path):
    p = gemini(tmp_path)
    _slow_reads(p)
    guard_provider(p)
    assert hammer(p._count_request, 10) == []
    assert p.used_today() == 10 and p.remaining_requests() == 10


def test_full_generate_counts_every_request(tmp_path):
    p = gemini(tmp_path, rpd=100)
    p._post = lambda path, body: {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}
    guard_provider(p)
    assert hammer(lambda: p._generate("system", [{"role": "user", "content": "hi"}], None), 8) == []
    assert p.used_today() == 8


def test_guard_provider_is_idempotent(tmp_path):
    p = gemini(tmp_path)
    guard_provider(p)
    wrapped = p._count_request
    guard_provider(p)
    assert p._count_request is wrapped


# ---------------------------------------------------------------- stage lock

class QuotaRouter:
    """Checks the quota, then spends it, like Router.parse with PARSE_COST = 3."""

    def __init__(self, remaining=3):
        self.remaining = remaining
        self.served = 0
        self.active = 0
        self.max_active = 0
        self.default_mode = "slm"

    def _mode(self, mode):
        return mode or self.default_mode

    def parse(self, text, mode=None):
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            if self.remaining < 3:
                return "refused"
            time.sleep(0.05)                            # the model is working
            self.remaining -= 3
            self.served += 1
            return "served"
        finally:
            self.active -= 1

    def explain(self, payload, mode=None, facts=None, system=None):
        return self.parse("x", mode)


def test_without_the_stage_lock_two_users_overspend_the_quota():
    r = QuotaRouter(remaining=3)
    hammer(lambda: r.parse("q", "llm"), 2)
    assert r.served == 2 and r.remaining < 0          # both passed the check


def test_with_the_stage_lock_the_check_and_the_spend_are_atomic():
    r = QuotaRouter(remaining=3)
    g = GuardedRouter(r)
    hammer(lambda: g.parse("q", "llm"), 2)
    assert r.served == 1 and r.remaining == 0 and r.max_active == 1


def test_explain_with_keyword_mode_is_locked_too():
    r = QuotaRouter(remaining=30)
    g = GuardedRouter(r)
    hammer(lambda: g.explain({}, mode="llm", facts=[]), 3)
    assert r.max_active == 1 and r.served == 3


def test_slm_requests_are_not_locked():
    barrier = threading.Barrier(2, timeout=2)

    class SlmRouter(QuotaRouter):
        def parse(self, text, mode=None):
            barrier.wait()                              # only passes if both run together
            return "served"

    g = GuardedRouter(SlmRouter())
    assert hammer(lambda: g.parse("q", "slm"), 2) == []


def test_default_mode_is_resolved_before_locking():
    r = QuotaRouter(remaining=30)
    r.default_mode = "llm"
    g = GuardedRouter(r)
    hammer(lambda: g.parse("q"), 3)
    assert r.max_active == 1


def test_guard_then_instrument_keeps_stages_and_attributes(tmp_path):
    router = Router({"slm": SimpleNamespace(model="qwen3:4b", remaining_requests=lambda: None),
                     "llm": gemini(tmp_path)}, normaliser=None)
    service = SimpleNamespace(router=router)
    guard_service(service)
    guard_service(service)                              # safe twice
    instrument(service)
    assert isinstance(service.router, InstrumentedRouter)
    assert isinstance(service.router._router, GuardedRouter)
    assert not isinstance(service.router._router._router, GuardedRouter)
    assert service.router.default_mode == router.default_mode
    assert router.providers["llm"]._nesy_guarded


# ---------------------------------------------------------------- reading the quota

def _router(tmp_path, used=0, key="test-key"):
    llm = gemini(tmp_path, key=key)
    if used:
        (tmp_path / "usage.json").write_text(
            json.dumps({llm._today(): {llm.model: used}}), encoding="utf-8")
    slm = SimpleNamespace(model="qwen3:4b", remaining_requests=lambda: None)
    return Router({"slm": slm, "llm": llm}, normaliser=None)


def test_llm_quota_reads_the_single_counter(tmp_path):
    q = llm_quota(SimpleNamespace(router=_router(tmp_path, used=3)))
    assert q["used"] == 3 and q["remaining"] == 17 and q["limit"] == 20
    reset = datetime.fromisoformat(q["resets_at"])
    assert reset.utcoffset().total_seconds() == -8 * 3600 and reset.hour == 0
    assert reset > datetime.now(reset.tzinfo)


def test_mock_service_has_no_quota():
    from api.service_factory import MockService
    assert llm_quota(MockService()) is None


OLLAMA_UP = lambda: Check(ok=True, detail="qwen3:4b, nomic-embed-text")     # noqa: E731


def _entry(status, mode):
    return next(m for m in status["models"] if m["mode"] == mode)


def test_status_when_everything_is_up(tmp_path):
    s = model_status(SimpleNamespace(router=_router(tmp_path, used=3)), OLLAMA_UP)
    assert s["default"] in ("slm", "llm") and s["backend"] == "neo4j"
    slm, llm = _entry(s, "slm"), _entry(s, "llm")
    assert slm["available"] and slm["model"] == "qwen3:4b" and slm["quota"] is None
    assert llm["available"] and llm["quota"]["remaining"] == 17


def test_llm_with_too_little_quota_uses_the_routers_own_rule(tmp_path):
    s = model_status(SimpleNamespace(router=_router(tmp_path, used=18)), OLLAMA_UP)
    llm = _entry(s, "llm")
    assert not llm["available"] and llm["detail"] == "only 2 requests left today"
    assert llm["quota"]["remaining"] == 2
    s = model_status(SimpleNamespace(router=_router(tmp_path, used=20)), OLLAMA_UP)
    assert _entry(s, "llm")["detail"] == "daily quota used up"


def test_llm_without_a_key(tmp_path):
    s = model_status(SimpleNamespace(router=_router(tmp_path, key="")), OLLAMA_UP)
    assert _entry(s, "llm")["detail"] == "GEMINI_API_KEY is not set"
    assert not _entry(s, "llm")["available"]


@pytest.mark.parametrize("check, detail", [
    (lambda: Check(ok=False, detail="ConnectError"), "Ollama is not reachable"),
    (lambda: Check(ok=True, detail="llama3:8b"), "qwen3:4b is not pulled in Ollama"),
])
def test_slm_status_follows_ollama(tmp_path, check, detail):
    slm = _entry(model_status(SimpleNamespace(router=_router(tmp_path)), check), "slm")
    assert not slm["available"] and slm["detail"] == detail


# ---------------------------------------------------------------- the API

def test_models_endpoint_needs_sign_in_and_works_with_the_mock(client_for):
    client = client_for()
    r = client.get("/api/models")
    assert r.status_code == 200
    body = r.json()
    assert body["backend"] == "mock" and [m["mode"] for m in body["models"]] == ["slm", "llm"]
    client.post("/api/auth/logout")
    r = client.get("/api/models")
    assert r.status_code == 401 and r.json()["code"] == "not_signed_in"


def test_done_event_carries_the_quota(client_for):
    client = client_for()
    done = events_of(send(client, new_chat(client)))[-1]
    assert done[0] == "done" and "quota" in done[1] and done[1]["quota"] is None


def test_stream_error_has_a_code(client_for):
    client = client_for(FakeService(fail=True))
    event, data = events_of(send(client, new_chat(client)))[-1]
    assert event == "error" and data["code"] == "answer_failed"


# ---------------------------------------------------------------- the error format

def test_http_errors_have_detail_code_and_request_id(client_for):
    client = client_for()
    r = client.get("/api/conversations/does-not-exist", headers={"X-Request-ID": "rid-123"})
    body = r.json()
    assert r.status_code == 404 and body["code"] == "not_found"
    assert isinstance(body["detail"], str) and body["request_id"] == "rid-123"


def test_unknown_route_uses_the_same_format(client_for):
    r = client_for().get("/api/nothing-here")
    assert r.status_code == 404 and r.json()["code"] == "not_found"


def test_validation_errors_are_readable(client_for):
    client = client_for()
    r = client.post("/api/auth/register", json={"email": "a@b.co", "password": "short",
                                                "display_name": "A"})
    body = r.json()
    assert r.status_code == 422 and body["code"] == "validation_error"
    assert body["detail"].startswith("password: ")
    assert body["errors"][0]["field"] == "password"
    r = client.post("/api/auth/register", json={"email": "a@b.co", "password": "longenough",
                                                "display_name": "A"})
    assert r.json()["detail"] == "password: Password must contain at least one letter and one number"


def test_a_crash_returns_500_without_internal_details(tmp_path):
    from tests.test_api_messages import make_app
    app = make_app(tmp_path)

    @app.get("/api/boom")
    def boom():
        raise RuntimeError("secret internal detail")

    with TestClient(app, raise_server_exceptions=False) as client:
        r = client.get("/api/boom", headers={"X-Request-ID": "rid-500"})
    assert r.status_code == 500
    body = r.json()
    assert body["code"] == "internal_error" and body["request_id"] == "rid-500"
    assert "secret" not in r.text


def test_login_throttle_keeps_retry_after(client_for):
    client = client_for()
    client.post("/api/auth/logout")
    statuses = []
    for _ in range(15):
        r = client.post("/api/auth/login", json={"email": "u1@example.com", "password": "wrong"})
        statuses.append(r.status_code)
        if r.status_code == 429:
            assert r.json()["code"] == "too_many_requests" and r.headers.get("Retry-After")
            break
    assert 429 in statuses
