"""Task 4.10 tests: the whole backend with the mock service, plus the failure
paths that the per-task test files did not reach.

    1. Route registry: every API route must be listed in TESTED_ROUTES. A new
       endpoint makes this test fail until it is added here with a test.
    2. One full user journey through every endpoint (SERVICE_BACKEND=mock).
    3. Startup wiring: the real build path applies the Gemini locks (4.8) and
       the progress stages (4.5), and a Neo4j failure still lets the app start.
    4. Health checks for Neo4j, Ollama and the database, with the libraries stubbed.
    5. Message stream failures: database failure, quota read failure, keep-alive ping.
    6. Auth edge cases: duplicate sign-up race (409) and password rehash on login.

No Neo4j, Ollama or Gemini is used.
"""
import asyncio
import csv
import io
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import api.main as main
from api.config import Settings
from api.models import User
from api.quota import GuardedRouter, model_status
from api.routers import health
from api.routers.health import Check
from api.service_factory import MockService, build_service
from api.stages import InstrumentedRouter
from language.router import Router
from tests.test_api_health import clean_env  # noqa: F401  (autouse: clears .env variables)
from tests.test_api_messages import (FakeService, client_for, events_of, make_app,  # noqa: F401
                                     new_chat, send)

TESTED_ROUTES = {
    ("GET", "/api/health"),
    ("POST", "/api/auth/register"), ("POST", "/api/auth/login"),
    ("POST", "/api/auth/logout"), ("GET", "/api/auth/me"),
    ("GET", "/api/conversations"), ("POST", "/api/conversations"),
    ("GET", "/api/conversations/{conversation_id}"),
    ("PATCH", "/api/conversations/{conversation_id}"),
    ("DELETE", "/api/conversations/{conversation_id}"),
    ("DELETE", "/api/conversations/{conversation_id}/context"),
    ("POST", "/api/conversations/{conversation_id}/messages"),
    ("GET", "/api/models"),
    ("GET", "/api/admin/runs/export"),
    ("GET", "/api/admin/stats"), ("GET", "/api/admin/users"),           # Task 4.18
    ("PATCH", "/api/admin/users/{user_id}"),
    ("PUT", "/api/conversations/{conversation_id}/messages/{message_id}/feedback"),  # Task 4.19a
    ("PATCH", "/api/auth/me"),                                                   # Task 4.19c
}


def api_routes(app):
    out = set()
    for r in app.routes:
        for m in getattr(r, "methods", None) or ():
            if m != "HEAD" and r.path.startswith("/api"):
                out.add((m, r.path))
    return out


def settings(tmp_path, **overrides):
    values = {"environment": "test", "service_backend": "mock",
              "database_url": f"sqlite:///{tmp_path / 'b.db'}",
              "jwt_secret": "test-secret-" + "x" * 24, **overrides}
    return Settings(_env_file=None, **values)


def fake_router(llm=None, slm_model="qwen3:4b"):
    providers = {"slm": SimpleNamespace(model=slm_model, remaining_requests=lambda: None)}
    if llm is not None:
        providers["llm"] = llm
    return Router(providers, normaliser=None)


# ---------------------------------------------------------------- 1. route registry

def test_every_route_is_listed_as_tested(tmp_path):
    from api.main import create_app
    assert api_routes(create_app(settings(tmp_path))) == TESTED_ROUTES


def test_openapi_schema_builds_and_lists_every_route(client_for):
    client = client_for()
    schema = client.get("/openapi.json").json()
    listed = {(m.upper(), p) for p, ops in schema["paths"].items() for m in ops}
    assert TESTED_ROUTES <= listed


# ---------------------------------------------------------------- 2. full journey

def test_full_user_journey_with_the_mock_service(client_for):
    c = client_for()                                     # registers u1 (admin) and signs in
    assert c.get("/api/auth/me").json()["role"] == "admin"
    assert c.get("/api/health").json()["status"] == "ok"
    assert c.get("/api/models").json()["backend"] == "mock"

    chat = c.post("/api/conversations", json={"title": None}).json()
    assert chat["title"] == "New chat"
    events = events_of(send(c, chat["id"], "My login page has no rate limiting", mode="slm"))
    done = dict(events)["done"]
    assert done["message"]["view"]["sources"] and done["context_indicators"] == ["no rate limiting"]

    page = c.get("/api/conversations", params={"q": "rate limiting"}).json()
    assert page["total"] == 1 and page["items"][0]["id"] == chat["id"]
    opened = c.get(f"/api/conversations/{chat['id']}").json()
    assert [m["role"] for m in opened["messages"]] == ["user", "assistant"]

    r = c.patch(f"/api/conversations/{chat['id']}", json={"title": None, "pinned": True})
    assert r.status_code == 200 and r.json()["pinned"] is True
    r = c.patch(f"/api/conversations/{chat['id']}", json={"title": "Login review"})
    assert r.json()["title"] == "Login review"

    cleared = c.delete(f"/api/conversations/{chat['id']}/context").json()
    assert cleared["context_indicators"] == []

    export = c.get("/api/admin/runs/export?format=csv")
    rows = list(csv.DictReader(io.StringIO(export.content.decode("utf-8-sig"))))
    assert len(rows) == 1 and rows[0]["findings"] == "A07"

    assert c.delete(f"/api/conversations/{chat['id']}").status_code == 204
    assert c.get(f"/api/conversations/{chat['id']}").json()["code"] == "not_found"
    assert c.get("/api/admin/runs/export").headers["x-run-count"] == "1"   # runs are kept
    assert c.post("/api/auth/logout").status_code in (200, 204)
    assert c.get("/api/auth/me").status_code == 401


# ---------------------------------------------------------------- 3. startup wiring

def test_real_build_path_applies_locks_and_stages(tmp_path, monkeypatch):
    import language.service as service_module
    fake = SimpleNamespace(router=fake_router(), versions=lambda: {"v": "1"})
    monkeypatch.setattr(service_module.NeSyService, "from_neo4j", classmethod(lambda cls: fake))
    service, error = build_service(settings(tmp_path, service_backend="neo4j"))
    assert error is None and service is fake
    assert isinstance(service.router, InstrumentedRouter)
    assert isinstance(service.router._router, GuardedRouter)


def test_neo4j_failure_still_starts_the_app(tmp_path, monkeypatch):
    import language.service as service_module

    def down(cls):
        raise RuntimeError("Neo4j down")
    monkeypatch.setattr(service_module.NeSyService, "from_neo4j", classmethod(down))
    service, error = build_service(settings(tmp_path, service_backend="neo4j"))
    assert service is None and error == "RuntimeError: Neo4j down"


def test_shutdown_closes_the_neo4j_driver(tmp_path, monkeypatch):
    closed = []
    svc = MockService()
    svc.pipeline = SimpleNamespace(close=lambda: closed.append(True))
    monkeypatch.setattr(main, "build_service", lambda s: (svc, None))
    with TestClient(main.create_app(settings(tmp_path))):
        pass
    assert closed == [True]


def test_models_endpoint_with_a_real_router(tmp_path, monkeypatch):
    svc = SimpleNamespace(router=fake_router(), versions=lambda: {})
    monkeypatch.setattr(main, "build_service", lambda s: (svc, None))
    import api.ollama_models as ollama_models
    monkeypatch.setattr(ollama_models, "fetch_chat_models",
                        lambda url: [{"name": "qwen3:4b", "family": "qwen3", "parameter_size": "4.0B"}])
    ollama_models.clear_cache()
    with TestClient(main.create_app(settings(tmp_path))) as c:
        c.post("/api/auth/register", json={"email": "a@example.com", "password": "secure123",
                                            "display_name": "A"})
        body = c.get("/api/models").json()
    slm, llm = body["models"]
    assert body["backend"] == "neo4j" and slm["available"] and slm["model"] == "qwen3:4b"
    assert not llm["available"] and llm["detail"] == "not configured"


def test_llm_without_a_quota_reports_no_quota():
    llm = SimpleNamespace(model="local-llm", remaining_requests=lambda: None)
    entry = model_status(SimpleNamespace(router=fake_router(llm=llm)))["models"][1]
    assert entry["available"] and entry["quota"] is None


# ---------------------------------------------------------------- 4. health checks

class _Driver:
    def __init__(self, fail=False):
        self.fail = fail

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def verify_connectivity(self):
        if self.fail:
            raise ConnectionError("refused")


@pytest.mark.parametrize("fail", [False, True])
def test_check_neo4j(tmp_path, monkeypatch, fail):
    import neo4j
    monkeypatch.setattr(neo4j.GraphDatabase, "driver", lambda *a, **k: _Driver(fail))
    check = health.check_neo4j(settings(tmp_path))
    assert check.ok is (not fail) and check.latency_ms is not None
    if fail:
        assert check.detail == "ConnectionError: refused"


def test_check_ollama(tmp_path, monkeypatch):
    reply = SimpleNamespace(raise_for_status=lambda: None,
                            json=lambda: {"models": [{"name": "qwen3:4b"}, {"name": "x"}]})
    monkeypatch.setattr(health.httpx, "get", lambda *a, **k: reply)
    assert health.check_ollama(settings(tmp_path)).detail == "qwen3:4b, x"
    monkeypatch.setattr(health.httpx, "get", lambda *a, **k: SimpleNamespace(
        raise_for_status=lambda: None, json=lambda: {"models": []}))
    assert health.check_ollama(settings(tmp_path)).detail == "no models pulled"

    def refused(*a, **k):
        raise health.httpx.ConnectError("refused")
    monkeypatch.setattr(health.httpx, "get", refused)
    check = health.check_ollama(settings(tmp_path))
    assert not check.ok and check.detail.startswith("ConnectError")


def test_check_database_failure():
    def broken():
        raise OSError("disk gone")
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        db=SimpleNamespace(engine=SimpleNamespace(connect=broken)))))
    check = health.check_database(request)
    assert not check.ok and check.detail == "OSError: disk gone"


def test_check_gemini(tmp_path):
    assert health.check_gemini(settings(tmp_path, gemini_api_key="k")).ok
    assert health.check_gemini(settings(tmp_path)).detail == "GEMINI_API_KEY is not set"


def test_a_crashing_check_is_reported_not_raised():
    def boom():
        raise ValueError("bad")
    assert health.run_checks({"x": boom})["x"].detail == "ValueError: bad"


def test_health_with_the_neo4j_backend_runs_every_check(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "build_service", lambda s: (MockService(), None))
    monkeypatch.setattr(health, "check_neo4j", lambda s: Check(ok=True))
    monkeypatch.setattr(health, "check_ollama", lambda s: Check(ok=False, detail="down"))
    monkeypatch.setattr(health, "check_gemini", lambda s: Check(ok=True))
    with TestClient(main.create_app(settings(tmp_path, service_backend="neo4j"))) as c:
        body = c.get("/api/health").json()
    assert set(body["checks"]) == {"service", "database", "neo4j", "ollama", "gemini"}
    assert body["status"] == "degraded" and body["checks"]["ollama"]["detail"] == "down"


# ---------------------------------------------------------------- 5. message stream failures

def test_database_failure_while_saving_streams_an_error(client_for, monkeypatch):
    import api.routers.messages as messages

    def broken(*a, **k):
        raise OSError("database is locked")
    client = client_for(FakeService())
    monkeypatch.setattr(messages, "answer_and_save", broken)
    events = events_of(send(client, new_chat(client)))
    assert [e for e, _ in events][-1] == "error"
    assert events[-1][1]["code"] == "answer_failed" and "locked" not in str(events[-1][1])


def test_quota_read_failure_never_fails_the_answer(client_for, monkeypatch):
    import api.routers.messages as messages

    def broken(service):
        raise RuntimeError("usage file unreadable")
    client = client_for(FakeService())
    monkeypatch.setattr(messages, "llm_quota", broken)
    event, data = events_of(send(client, new_chat(client)))[-1]
    assert event == "done" and data["quota"] is None


def test_quiet_stream_sends_keep_alive_pings(client_for, monkeypatch):
    import api.routers.messages as messages
    monkeypatch.setattr(messages, "PING_S", 0.05)
    client = client_for(FakeService(delay=0.4))
    r = send(client, new_chat(client))
    assert ": ping" in r.text and events_of(r)[-1][0] == "done"


def test_resolve_ignores_a_future_that_is_already_done():
    from api.routers.messages import _resolve
    loop = asyncio.new_event_loop()
    try:
        fut = loop.create_future()
        _resolve(fut, {"a": 1}, None)
        _resolve(fut, None, RuntimeError("late"))           # no error, first result kept
        assert fut.result() == {"a": 1}
    finally:
        loop.close()


# ---------------------------------------------------------------- 6. auth edge cases

def test_duplicate_sign_up_race_is_409(tmp_path, monkeypatch):
    import api.routers.auth as auth
    app = make_app(tmp_path)
    original = auth.hash_password

    def slow_hash(password):
        # Another request registers the same email after our duplicate check.
        with app.state.db.session() as s:
            s.add(User(email="race@example.com", display_name="Other",
                       password_hash=original(password), role="user"))
            s.commit()
        return original(password)
    monkeypatch.setattr(auth, "hash_password", slow_hash)
    with TestClient(app) as c:
        r = c.post("/api/auth/register", json={"email": "race@example.com",
                                                "password": "secure123", "display_name": "R"})
    assert r.status_code == 409 and r.json()["code"] == "conflict"


def test_login_rehashes_an_old_password_hash(client_for, monkeypatch):
    import api.routers.auth as auth
    client = client_for()                                   # u1@example.com / secure123
    with client.app.state.db.session() as s:
        before = s.query(User).one().password_hash
    monkeypatch.setattr(auth, "needs_rehash", lambda h: True)
    r = client.post("/api/auth/login", json={"email": "u1@example.com", "password": "secure123"})
    assert r.status_code == 200
    with client.app.state.db.session() as s:
        after = s.query(User).one().password_hash
    assert after != before and after.startswith("$argon2id$")


# ---------------------------------------------------------------- small helpers

def test_naive_datetimes_are_exported_as_utc():
    from datetime import datetime
    from api.run_export import _iso
    assert _iso(datetime(2026, 11, 6, 8, 30)) == "2026-11-06T08:30:00Z"
    assert _iso(None) is None


def test_guarded_router_lets_the_router_report_a_bad_mode():
    g = GuardedRouter(fake_router())
    with pytest.raises(ValueError, match="Unknown mode"):
        g.parse("hello", "gpt")


def test_guard_leaves_the_mock_service_alone():
    from api.quota import guard_service
    svc = MockService()
    guard_service(svc)
    assert not hasattr(svc, "router")
