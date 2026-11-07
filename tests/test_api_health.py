"""Task 4.1 tests: app startup, health, request ID, CORS and service failure.

Uses SERVICE_BACKEND=mock, so no Neo4j, Ollama or Gemini is needed.
"""
import time

import pytest
from fastapi.testclient import TestClient

from api.config import Settings
from api.main import create_app


def clear_env(monkeypatch, *names):
    """Earlier code (language/config.py) calls load_dotenv(), which copies the
    real .env into the process environment, and environment variables win
    over a .env file. Tests that read a .env file clear these first."""
    for name in names:
        monkeypatch.delenv(name, raising=False)


def _setting_env_names():
    """Every environment variable name that Settings reads, aliases included."""
    names = set()
    for name, field in Settings.model_fields.items():
        names.add(name.upper())
        alias = field.validation_alias
        for choice in getattr(alias, "choices", []) or []:
            names.add(str(choice).upper())
    return names


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    """Phase 3 code calls load_dotenv(), which copies the real .env into the
    process environment for the whole pytest run. Clear those variables so
    each test sees only the settings it passes in."""
    for name in _setting_env_names():
        monkeypatch.delenv(name, raising=False)


def make_client(**overrides) -> TestClient:
    values = {"environment": "test", "service_backend": "mock",
              "database_url": "sqlite:///:memory:",
              "cors_origins": "http://localhost:5173,http://127.0.0.1:5173", **overrides}
    settings = Settings(_env_file=None, **values)
    return TestClient(create_app(settings))


def test_health_ok_with_mock_service():
    with make_client() as client:
        r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["checks"]["service"]["ok"] is True
    assert body["checks"]["database"]["ok"] is True
    assert body["versions"] == {"mock": "1"}


def test_request_id_is_returned_and_reused():
    with make_client() as client:
        new = client.get("/api/health")
        given = client.get("/api/health", headers={"X-Request-ID": "abc123"})
    assert len(new.headers["X-Request-ID"]) == 12
    assert given.headers["X-Request-ID"] == "abc123"


def test_cors_allows_the_vite_dev_server():
    with make_client() as client:
        r = client.options("/api/health", headers={
            "Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert r.headers["access-control-allow-credentials"] == "true"


def test_cors_blocks_unknown_origin():
    with make_client() as client:
        r = client.options("/api/health", headers={
            "Origin": "http://evil.example", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in r.headers


def test_cors_origins_read_from_comma_list():
    s = Settings(_env_file=None, cors_origins="http://a.test, http://b.test")
    assert s.cors_origin_list == ["http://a.test", "http://b.test"]


def test_cors_origins_from_real_env_file(tmp_path, monkeypatch):
    """The bug found on Windows: a comma list in .env must not be parsed as JSON."""
    clear_env(monkeypatch, "CORS_ORIGINS")
    env = tmp_path / ".env"
    env.write_text("CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173\n", encoding="utf-8")
    s = Settings(_env_file=str(env))
    assert s.cors_origin_list == ["http://localhost:5173", "http://127.0.0.1:5173"]


def test_failed_service_is_reported_not_crashed(monkeypatch):
    import api.main as main
    monkeypatch.setattr(main, "build_service", lambda s: (None, "ServiceUnavailable: Neo4j down"))
    with make_client() as client:
        r = client.get("/api/health")
    body = r.json()
    assert r.status_code == 200 and body["status"] == "degraded"
    assert body["checks"]["service"]["detail"] == "ServiceUnavailable: Neo4j down"


def test_get_service_returns_503_when_service_failed(monkeypatch):
    import api.main as main
    from fastapi import Depends
    from api.deps import get_service
    monkeypatch.setattr(main, "build_service", lambda s: (None, "Neo4j down"))
    app = create_app(Settings(_env_file=None, environment="test", service_backend="mock",
                              database_url="sqlite:///:memory:"))

    @app.get("/api/_probe")
    def probe(service=Depends(get_service)):
        return {"ok": True}

    with TestClient(app) as client:
        r = client.get("/api/_probe")
    assert r.status_code == 503 and "Neo4j down" in r.json()["detail"]


def test_docs_hidden_in_production():
    with make_client(environment="production", jwt_secret="x" * 32, cookie_secure=True) as client:
        assert client.get("/docs").status_code == 404
    with make_client() as client:
        assert client.get("/docs").status_code == 200


def test_short_jwt_secret_is_rejected():
    with pytest.raises(ValueError):
        Settings(_env_file=None, jwt_secret="short")


def test_root_lists_links():
    with make_client() as client:
        body = client.get("/").json()
    assert body["links"]["health"] == "/api/health" and body["links"]["docs"] == "/docs"


def test_stuck_check_is_reported_not_hung():
    """A check that never returns must not hang the health page."""
    import threading
    from api.routers.health import Check, run_checks
    release = threading.Event()

    def stuck():
        release.wait(10)
        return Check(ok=True)

    start = time.perf_counter()
    results = run_checks({"stuck": stuck, "fast": lambda: Check(ok=True)}, limit_s=0.5)
    release.set()
    assert time.perf_counter() - start < 2
    assert results["fast"].ok is True
    assert results["stuck"].ok is False and "timed out" in results["stuck"].detail


def test_default_jwt_secret_refused_in_production(monkeypatch):
    clear_env(monkeypatch, "JWT_SECRET", "ENVIRONMENT")
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(_env_file=None, environment="production")


def test_ollama_and_gemini_limit_share_phase3_names(tmp_path, monkeypatch):
    clear_env(monkeypatch, "OLLAMA_HOST", "OLLAMA_URL", "LLM_RPD")
    env = tmp_path / ".env"
    env.write_text("OLLAMA_HOST=http://127.0.0.1:11434\nLLM_RPD=15\n", encoding="utf-8")
    s = Settings(_env_file=str(env))
    assert s.ollama_url == "http://127.0.0.1:11434" and s.gemini_daily_limit == 15


def test_secrets_never_appear_in_repr_or_errors():
    s = Settings(_env_file=None, jwt_secret="super-secret-jwt-value-123",
                 neo4j_password="neo4j-pass", gemini_api_key="AIza-real-key")
    text = repr(s) + str(s) + str(s.model_dump())
    for secret in ("super-secret-jwt-value-123", "neo4j-pass", "AIza-real-key"):
        assert secret not in text
    assert s.gemini_api_key.get_secret_value() == "AIza-real-key"
