"""Task 4.3 tests: register, login, logout, current user, throttling and roles.

Each test gets a fresh app with its own SQLite file, using the mock service.
"""
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import Depends
from fastapi.testclient import TestClient

from api.config import Settings
from api.deps import require_admin
from api.main import create_app
from api.models import User
from api.security import (COOKIE_NAME, LoginThrottle, create_token, hash_password,
                          read_token, verify_password)

SECRET = "test-secret-" + "x" * 24
GOOD = {"email": "Qayyum@Example.com ", "password": "secure123", "display_name": "Qayyum"}


@pytest.fixture
def app(tmp_path):
    settings = Settings(_env_file=None, environment="test", service_backend="mock",
                        database_url=f"sqlite:///{tmp_path / 'auth.db'}", jwt_secret=SECRET)
    application = create_app(settings)

    @application.get("/api/_admin_only")
    def admin_only(user: User = Depends(require_admin)):
        return {"ok": True}

    return application


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


def register(client, **overrides):
    return client.post("/api/auth/register", json={**GOOD, **overrides})


# ---------------------------------------------------------------- security helpers

def test_password_hash_is_argon2_and_verifies():
    h = hash_password("secure123")
    assert h.startswith("$argon2id$") and "secure123" not in h
    assert verify_password("secure123", h)
    assert not verify_password("wrong123", h)
    assert not verify_password("secure123", None)          # missing user
    assert not verify_password("secure123", "not-a-hash")


def test_token_round_trip_and_tampering():
    token = create_token("user1", SECRET, 5)
    assert read_token(token, SECRET) == "user1"
    assert read_token(token, "another-secret-" + "y" * 20) is None   # wrong key
    assert read_token(token[:-2] + "aa", SECRET) is None             # altered
    assert read_token("garbage", SECRET) is None


def test_expired_token_is_rejected():
    past = datetime.now(timezone.utc) - timedelta(hours=1)
    token = jwt.encode({"sub": "user1", "iat": past, "exp": past}, SECRET, algorithm="HS256")
    assert read_token(token, SECRET) is None


def test_none_algorithm_token_is_rejected():
    token = jwt.encode({"sub": "user1", "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
                       key=None, algorithm="none")
    assert read_token(token, SECRET) is None


def test_throttle_blocks_after_limit_and_window_expires():
    now = [1000.0]
    t = LoginThrottle(max_failures=3, window_s=60, clock=lambda: now[0])
    for _ in range(3):
        assert t.retry_after("ip", "a@b.c") == 0
        t.record_failure("ip", "a@b.c")
    assert t.retry_after("ip", "a@b.c") == 60
    assert t.retry_after("other-ip", "a@b.c") == 0          # separate per IP
    now[0] += 61
    assert t.retry_after("ip", "a@b.c") == 0


# ---------------------------------------------------------------- register

def test_register_signs_in_and_hides_password(client):
    r = register(client)
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "qayyum@example.com"            # trimmed and lower-cased
    assert "password" not in str(body) and "hash" not in str(body)
    assert COOKIE_NAME in r.cookies
    assert client.get("/api/auth/me").json()["email"] == "qayyum@example.com"


def test_session_cookie_flags(client):
    header = register(client).headers["set-cookie"].lower()
    assert "httponly" in header and "samesite=lax" in header and "path=/" in header


def test_first_user_is_admin_then_users(client):
    assert register(client).json()["role"] == "admin"
    client.post("/api/auth/logout")
    assert register(client, email="second@example.com").json()["role"] == "user"


def test_duplicate_email_is_409_any_case(client):
    register(client)
    r = register(client, email="QAYYUM@example.com")
    assert r.status_code == 409


@pytest.mark.parametrize("field, value", [
    ("email", "not-an-email"),
    ("password", "short1"),               # under 8 characters
    ("password", "onlyletters"),          # no number
    ("password", "12345678"),             # no letter
    ("display_name", "   "),
])
def test_register_validation(client, field, value):
    assert register(client, **{field: value}).status_code == 422


def test_register_rejects_extra_fields(client):
    """A user cannot make themselves admin by sending a role."""
    assert register(client, role="admin").status_code == 422


# ---------------------------------------------------------------- login and logout

def test_login_and_logout(client):
    register(client)
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401

    r = client.post("/api/auth/login", json={"email": "QAYYUM@example.com", "password": "secure123"})
    assert r.status_code == 200 and r.json()["last_login_at"] is not None
    assert client.get("/api/auth/me").status_code == 200


def test_wrong_password_and_unknown_email_give_same_message(client):
    register(client)
    wrong = client.post("/api/auth/login", json={"email": GOOD["email"], "password": "wrong123"})
    unknown = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "x"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["detail"] == unknown.json()["detail"] == "Invalid email or password"


def test_login_is_throttled_after_five_failures(client):
    register(client)
    bad = {"email": GOOD["email"], "password": "wrong123"}
    for _ in range(5):
        assert client.post("/api/auth/login", json=bad).status_code == 401
    r = client.post("/api/auth/login", json={"email": GOOD["email"], "password": "secure123"})
    assert r.status_code == 429 and "Retry-After" in r.headers


def test_success_resets_the_failure_count(client):
    register(client)
    bad = {"email": GOOD["email"], "password": "wrong123"}
    good = {"email": GOOD["email"], "password": "secure123"}
    for _ in range(4):
        client.post("/api/auth/login", json=bad)
    assert client.post("/api/auth/login", json=good).status_code == 200
    for _ in range(4):
        client.post("/api/auth/login", json=bad)
    assert client.post("/api/auth/login", json=good).status_code == 200


# ---------------------------------------------------------------- current user and roles

def test_me_without_cookie_or_with_bad_cookie(client):
    assert client.get("/api/auth/me").status_code == 401
    client.cookies.set(COOKIE_NAME, "garbage")
    assert client.get("/api/auth/me").status_code == 401


def test_token_for_deleted_user_is_rejected(app, client):
    register(client)
    with app.state.db.session() as s:
        s.query(User).delete()
        s.commit()
    assert client.get("/api/auth/me").status_code == 401


def test_disabled_user_is_locked_out_at_once(app, client):
    register(client)
    with app.state.db.session() as s:
        s.query(User).update({"is_active": False})
        s.commit()
    assert client.get("/api/auth/me").status_code == 401        # existing session
    r = client.post("/api/auth/login", json={"email": GOOD["email"], "password": "secure123"})
    assert r.status_code == 403                                  # new login


def test_admin_route_checks_role(client):
    register(client)                                             # first user: admin
    assert client.get("/api/_admin_only").status_code == 200
    client.post("/api/auth/logout")
    register(client, email="second@example.com")
    assert client.get("/api/_admin_only").status_code == 403


def test_role_change_takes_effect_without_new_login(app, client):
    register(client)
    with app.state.db.session() as s:
        s.query(User).update({"role": "user"})
        s.commit()
    assert client.get("/api/_admin_only").status_code == 403
