"""Task 4.20: security review fixes. Each test repeats a probe from the review that showed
the problem before the fix (see docs/development-log.md, Task 4.20)."""
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from api.config import Settings
from api.hardening import clean_request_id
from api.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    for name in ("ALLOWED_HOSTS", "MAX_BODY_BYTES", "CORS_ORIGINS", "COOKIE_SECURE", "ENVIRONMENT"):
        monkeypatch.delenv(name, raising=False)
    s = Settings(_env_file=None, environment="test", service_backend="mock",
                 database_url=f"sqlite:///{tmp_path / 's.db'}", jwt_secret="t" * 32)
    with TestClient(create_app(s)) as c:
        yield c


def register(c, email="a@example.com"):
    r = c.post("/api/auth/register", json={"email": email, "password": "secure123", "display_name": "A"})
    assert r.status_code == 201, r.text
    return r


# ---------------------------------------------------------------- body size

def test_a_large_body_is_refused_before_it_is_read(client):
    big = b'{"email":"a@b.co","password":"secure123","display_name":"' + b"x" * 20_000_000 + b'"}'
    r = client.post("/api/auth/register", content=big, headers={"content-type": "application/json"})
    assert r.status_code == 413 and r.json()["code"] == "too_large"         # was 422 after reading 20 MB


def test_a_large_body_without_content_length_is_refused_too(client):
    def chunks():
        for _ in range(100):
            yield b"x" * 10_000                                            # 1 MB, streamed
    r = client.post("/api/auth/register", content=chunks(), headers={"content-type": "application/json"})
    assert r.status_code == 413 and r.json()["code"] == "too_large"


def test_a_normal_message_still_fits(client):
    register(client)
    chat = client.post("/api/conversations").json()["id"]
    r = client.post(f"/api/conversations/{chat}/messages", json={"content": "x" * 2000})
    assert r.status_code == 200 and "event: done" in r.text


# ---------------------------------------------------------------- headers

def test_api_responses_carry_security_headers(client):
    h = client.get("/api/health").headers
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "DENY"
    assert h["referrer-policy"] == "no-referrer"
    assert h["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert h["cache-control"] == "no-store"
    assert "microphone=()" in h["permissions-policy"]


def test_the_stream_and_errors_carry_them_too(client):
    register(client)
    chat = client.post("/api/conversations").json()["id"]
    stream = client.post(f"/api/conversations/{chat}/messages", json={"content": "no rate limiting"})
    assert stream.headers["x-content-type-options"] == "nosniff"
    assert stream.headers["content-type"].startswith("text/event-stream")
    assert client.get("/api/nope").headers["cache-control"] == "no-store"


def test_an_export_download_keeps_its_own_headers(client):
    register(client)                                                       # the first user is admin
    r = client.get("/api/admin/runs/export?format=csv")
    assert r.headers["content-disposition"].startswith("attachment")
    assert r.headers["x-content-type-options"] == "nosniff"


# ---------------------------------------------------------------- origin and host

def test_a_cross_site_state_change_is_refused(client):
    register(client)
    r = client.post("/api/conversations", headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and r.json()["code"] == "forbidden"         # was 201
    assert client.get("/api/conversations").json()["total"] == 0


def test_the_app_itself_and_allowed_origins_are_accepted(client):
    register(client)
    for origin in ("http://127.0.0.1:5173", "http://localhost:5173", "http://testserver"):
        assert client.post("/api/conversations", headers={"Origin": origin}).status_code == 201
    assert client.post("/api/conversations").status_code == 201             # no Origin: curl, tests


def test_a_cross_site_read_is_not_blocked_by_the_origin_check(client):
    # Reads change nothing; the browser's CORS rules decide who may read the reply.
    assert client.get("/api/health", headers={"Origin": "https://evil.example"}).status_code == 200


def test_an_unknown_host_is_refused(client):
    assert client.get("/api/health", headers={"Host": "evil.example"}).status_code == 400   # was 200
    assert client.get("/api/health", headers={"Host": "127.0.0.1:8000"}).status_code == 200


# ---------------------------------------------------------------- request ID

def test_a_long_or_strange_request_id_is_replaced(client):
    r = client.get("/api/health", headers={"X-Request-ID": "x" * 5000})
    assert len(r.headers["x-request-id"]) == 12                              # was echoed, 5000 long
    assert client.get("/api/health", headers={"X-Request-ID": "abc-123"}).headers["x-request-id"] == "abc-123"


@pytest.mark.parametrize("value, kept", [
    ("abc-123", True), ("a.b_c-1", True), ("x" * 64, True), ("x" * 65, False), ("", False),
    (None, False), ("a b", False), ("a\tb", False), ("<script>", False), ("é", False),
])
def test_request_id_rule(value, kept):
    assert clean_request_id(value) == (value if kept else None)


# ---------------------------------------------------------------- production settings

def test_production_needs_secure_cookies_and_a_real_host(monkeypatch):
    for name in ("COOKIE_SECURE", "ALLOWED_HOSTS"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(ValidationError, match="COOKIE_SECURE"):
        Settings(_env_file=None, environment="production", jwt_secret="x" * 32)
    with pytest.raises(ValidationError, match="ALLOWED_HOSTS"):
        Settings(_env_file=None, environment="production", jwt_secret="x" * 32, cookie_secure=True,
                 allowed_hosts="*")
    ok = Settings(_env_file=None, environment="production", jwt_secret="x" * 32, cookie_secure=True,
                  allowed_hosts="nesy.example.edu")
    assert ok.allowed_host_list == ["nesy.example.edu"]


# ---------------------------------------------------------------- logout revokes the token

def test_a_copied_cookie_stops_working_after_logout(client):
    register(client)
    cookie = client.cookies.get("nesy_session")
    assert client.post("/api/auth/logout").status_code == 204
    client.cookies.set("nesy_session", cookie)                             # the copy (stolen cookie)
    r = client.get("/api/auth/me")
    assert r.status_code == 401 and r.json()["code"] == "not_signed_in"     # was 200 for 7 days


def test_logout_ends_only_this_session(client, tmp_path):
    register(client)
    other = TestClient(client.app)                                         # a second device
    other.post("/api/auth/login", json={"email": "a@example.com", "password": "secure123"})
    client.post("/api/auth/logout")
    assert other.get("/api/auth/me").status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_signing_in_again_gives_a_new_working_token(client):
    register(client)
    client.post("/api/auth/logout")
    client.post("/api/auth/login", json={"email": "a@example.com", "password": "secure123"})
    assert client.get("/api/auth/me").status_code == 200


def test_expired_revocations_are_cleaned_up(client):
    from datetime import timedelta
    from api.models import RevokedToken, utcnow
    register(client)
    with client.app.state.db.session() as s:
        s.add(RevokedToken(jti="old" * 4, expires_at=utcnow() - timedelta(minutes=1)))
        s.add(RevokedToken(jti="live" * 4, expires_at=utcnow() + timedelta(days=1)))
        s.commit()
    client.post("/api/auth/logout")
    with client.app.state.db.session() as s:
        left = {r.jti for r in s.query(RevokedToken).all()}
    assert "old" * 4 not in left and "live" * 4 in left and len(left) == 2   # live + this logout


def test_logout_without_a_session_is_harmless(client):
    assert client.post("/api/auth/logout").status_code == 204
    client.cookies.set("nesy_session", "not-a-token")
    assert client.post("/api/auth/logout").status_code == 204


def test_a_token_without_an_id_is_refused(client):
    """Tokens issued before Task 4.20 have no jti and cannot be revoked, so they are refused."""
    import jwt
    from datetime import datetime, timedelta, timezone
    register(client)
    with client.app.state.db.session() as s:
        from api.models import User
        uid = s.query(User).one().id
    old = jwt.encode({"sub": uid, "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
                     "t" * 32, algorithm="HS256")
    client.cookies.clear()                                                 # only the old-style token
    client.cookies.set("nesy_session", old)
    assert client.get("/api/auth/me").status_code == 401


# ---------------------------------------------------------------- Gemini access

def two_users(client):
    """u1 = the admin (first account), bob = a normal user. Returns bob's ID; signed in as bob."""
    register(client)                                                        # a@example.com, admin
    client.post("/api/auth/logout")
    register(client, "bob@example.com")
    with client.app.state.db.session() as s:
        from api.models import User
        return s.query(User).filter_by(email="bob@example.com").one().id


def as_admin(client):
    client.post("/api/auth/logout")
    client.post("/api/auth/login", json={"email": "a@example.com", "password": "secure123"})


def as_bob(client):
    client.post("/api/auth/logout")
    client.post("/api/auth/login", json={"email": "bob@example.com", "password": "secure123"})


def counts(client):
    with client.app.state.db.session() as s:
        from api.models import Message, Run
        return s.query(Message).count(), s.query(Run).count()


def test_a_normal_user_cannot_use_gemini_and_nothing_is_saved(client):
    two_users(client)
    chat = client.post("/api/conversations").json()["id"]
    before = counts(client)
    r = client.post(f"/api/conversations/{chat}/messages", json={"content": "no rate limiting", "mode": "llm"})
    assert r.status_code == 403 and r.json()["code"] == "forbidden"
    assert "Ask an administrator" in r.json()["detail"]
    assert counts(client) == before
    ok = client.post(f"/api/conversations/{chat}/messages", json={"content": "no rate limiting", "mode": "slm"})
    assert ok.status_code == 200 and "event: done" in ok.text               # the local model works


def test_the_menu_says_why_gemini_is_not_available(client):
    two_users(client)
    llm = next(m for m in client.get("/api/models").json()["models"] if m["mode"] == "llm")
    assert llm["available"] is False and llm["detail"] == "Ask an administrator for Gemini access"
    as_admin(client)
    llm = next(m for m in client.get("/api/models").json()["models"] if m["mode"] == "llm")
    assert llm["available"] is True


def test_an_admin_approves_and_withdraws_gemini(client):
    bob = two_users(client)
    as_admin(client)
    users = {u["email"]: u for u in client.get("/api/admin/users").json()["items"]}
    assert users["a@example.com"]["gemini"] is True and users["bob@example.com"]["gemini"] is False
    r = client.patch(f"/api/admin/users/{bob}", json={"gemini": True})
    assert r.status_code == 200 and r.json()["gemini"] is True

    as_bob(client)
    chat = client.post("/api/conversations").json()["id"]
    r = client.post(f"/api/conversations/{chat}/messages", json={"content": "no rate limiting", "mode": "llm"})
    assert r.status_code == 200 and "event: done" in r.text

    as_admin(client)
    assert client.patch(f"/api/admin/users/{bob}", json={"gemini": False}).json()["gemini"] is False
    as_bob(client)
    r = client.post(f"/api/conversations/{chat}/messages", json={"content": "x", "mode": "llm"})
    assert r.status_code == 403


def test_admins_always_have_gemini(client):
    bob = two_users(client)
    as_admin(client)
    client.patch(f"/api/admin/users/{bob}", json={"role": "admin"})
    r = client.patch(f"/api/admin/users/{bob}", json={"gemini": False})
    assert r.status_code == 409 and r.json()["code"] == "conflict"
    r = client.patch(f"/api/admin/users/{bob}", json={"role": "user"})        # demoted: no access left
    assert r.json()["gemini"] is False


def test_a_message_without_a_mode_cannot_reach_gemini(client):
    """The default mode is the server's; if it is Gemini, the same rule applies."""
    two_users(client)
    service = client.app.state.service
    service.router = type("R", (), {"default_mode": "llm"})()               # the server defaults to Gemini
    try:
        chat = client.post("/api/conversations").json()["id"]
        r = client.post(f"/api/conversations/{chat}/messages", json={"content": "no rate limiting"})
        assert r.status_code == 403
    finally:
        del service.router


# ---------------------------------------------------------------- phone on the same network

def lan_client(tmp_path, monkeypatch, **overrides):
    for name in ("ALLOWED_HOSTS", "ALLOW_LAN", "CORS_ORIGINS", "ENVIRONMENT", "COOKIE_SECURE"):
        monkeypatch.delenv(name, raising=False)
    s = Settings(_env_file=None, service_backend="mock", jwt_secret="t" * 32,
                 database_url=f"sqlite:///{tmp_path / 'lan.db'}", **overrides)
    return TestClient(create_app(s))


@pytest.mark.parametrize("host, ok", [
    ("172.20.87.47:5173", True),          # the PC on Wi-Fi (as seen through the Vite proxy)
    ("192.168.137.1:5173", True),         # the PC's own hotspot
    ("10.0.0.5", True),
    ("127.0.0.1:8000", True),
    ("8.8.8.8", False),                   # a public address
    ("evil.example", False),              # a name, never by the LAN rule
    ("172.32.0.1", False),                # outside 172.16.0.0/12
    ("0.0.0.0", False),
])
def test_development_accepts_this_pcs_network_addresses(tmp_path, monkeypatch, host, ok):
    with lan_client(tmp_path, monkeypatch, environment="development") as c:
        r = c.get("/api/health", headers={"Host": host})
        assert (r.status_code == 200) is ok, (host, r.status_code)
        if not ok:
            assert r.json()["code"] == "bad_request"


def test_a_phone_through_the_proxy_can_sign_up_and_chat(tmp_path, monkeypatch):
    phone = {"Host": "172.20.87.47:5173", "Origin": "http://172.20.87.47:5173"}
    with lan_client(tmp_path, monkeypatch, environment="development") as c:
        r = c.post("/api/auth/register", headers=phone,
                   json={"email": "p@example.com", "password": "secure123", "display_name": "Phone"})
        assert r.status_code == 201
        chat = c.post("/api/conversations", headers=phone).json()["id"]
        r = c.post(f"/api/conversations/{chat}/messages", headers=phone, json={"content": "no rate limiting"})
        assert r.status_code == 200 and "event: done" in r.text


def test_the_lan_rule_is_off_outside_development_or_when_disabled(tmp_path, monkeypatch):
    lan = {"Host": "192.168.137.1:5173"}
    with lan_client(tmp_path, monkeypatch, environment="development", allow_lan=False) as c:
        assert c.get("/api/health", headers=lan).status_code == 400
    with lan_client(tmp_path, monkeypatch, environment="test") as c:
        assert c.get("/api/health", headers=lan).status_code == 400
    with lan_client(tmp_path, monkeypatch, environment="production", cookie_secure=True,
                    allowed_hosts="nesy.example.edu") as c:
        assert c.get("/api/health", headers=lan).status_code == 400
        assert c.get("/api/health", headers={"Host": "nesy.example.edu"}).status_code == 200
