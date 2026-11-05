"""Task 4.18: admin statistics and account management (mock service, no models)."""
from datetime import datetime, timezone

import pytest

from api.models import User
from tests.test_api_export import add_runs, assess_response, describe_response, make_run, \
    out_of_scope_response, verify_response
from tests.test_api_messages import client_for, events_of, new_chat, send  # noqa: F401


def register(client, email, name="X"):
    r = client.post("/api/auth/register", json={"email": email, "password": "secure123",
                                                 "display_name": name})
    assert r.status_code == 201, r.text
    return r.json()


def as_admin(client):
    """client_for registers u1@example.com first, so it is the admin; sign back in as it."""
    client.post("/api/auth/logout")
    r = client.post("/api/auth/login", json={"email": "u1@example.com", "password": "secure123"})
    assert r.status_code == 200


def user_id(client, email):
    with client.app.state.db.session() as s:
        return s.query(User).filter_by(email=email).one().id


# ---------------------------------------------------------------- statistics

def test_stats_count_like_the_export(client_for):
    client = client_for()
    add_runs(client, make_run(assess_response()), make_run(verify_response(), day=6),
             make_run(describe_response(), day=7), make_run(out_of_scope_response(), day=7))
    s = client.get("/api/admin/stats").json()
    assert s["runs"] == 4
    assert s["by_mode"] == {"slm": 3, "llm": 1}
    assert s["by_intent"] == {"assess": 1, "verify": 1, "describe": 1, "out_of_scope": 1}
    assert s["by_status"] == {"ok": 3, "out_of_scope": 1}
    assert s["by_model"] == {"qwen3:4b": 1}               # only the assess fixture has a route
    assert s["by_source"] == {"model": 2, "fallback": 1}
    assert s["latency_ms"] == {"mean": 16.6667, "median": 5.0, "p90": 42.0}  # ok runs: 42, 5, 3
    assert s["checker"] == {"answers": 1, "mean_acceptance_rate": 1.0, "mean_final_coverage": 1.0,
                            "repaired_answers": 1}
    assert s["users"] == {"total": 1, "active": 1, "admins": 1} and s["chats"] == 0


def test_stats_filter_by_date(client_for):
    client = client_for()
    add_runs(client, make_run(assess_response(), day=4), make_run(verify_response(), day=6))
    assert client.get("/api/admin/stats?since=2026-11-05").json()["runs"] == 1
    assert client.get("/api/admin/stats?until=2026-11-05").json()["runs"] == 1


def test_stats_with_no_runs(client_for):
    s = client_for().get("/api/admin/stats").json()
    assert s["runs"] == 0 and s["latency_ms"] == {"mean": None, "median": None, "p90": None}
    assert s["checker"]["mean_acceptance_rate"] is None


def test_stats_include_real_answers(client_for):
    client = client_for()                                  # SERVICE_BACKEND=mock
    events_of(send(client, new_chat(client), model="mock-slm-large"))
    s = client.get("/api/admin/stats").json()
    assert s["runs"] == 1 and s["by_model"] == {"mock-slm-large": 1} and s["chats"] == 1


# ---------------------------------------------------------------- users

def test_list_users_with_counts_and_search(client_for):
    client = client_for()                                  # u1 (admin)
    client.post("/api/auth/logout")
    register(client, "bob@example.com", "Bob")
    events_of(send(client, new_chat(client)))             # Bob has one chat and one run
    as_admin(client)
    page = client.get("/api/admin/users").json()
    assert page["total"] == 2
    bob = next(u for u in page["items"] if u["email"] == "bob@example.com")
    assert bob["role"] == "user" and bob["is_active"] and bob["chats"] == 1 and bob["runs"] == 1
    assert "password_hash" not in bob
    found = client.get("/api/admin/users?q=BOB").json()
    assert [u["email"] for u in found["items"]] == ["bob@example.com"]
    assert client.get("/api/admin/users?q=100%25").json()["total"] == 0     # % is not a wildcard


def test_promote_and_demote(client_for):
    client = client_for()
    client.post("/api/auth/logout")
    register(client, "bob@example.com")
    as_admin(client)
    bob = user_id(client, "bob@example.com")
    assert client.patch(f"/api/admin/users/{bob}", json={"role": "admin"}).json()["role"] == "admin"
    assert client.patch(f"/api/admin/users/{bob}", json={"role": "user"}).json()["role"] == "user"


def test_disabling_locks_the_account_out_at_once(client_for):
    client = client_for()
    client.post("/api/auth/logout")
    register(client, "bob@example.com")                    # Bob is signed in now
    bob_cookie = client.cookies.get("nesy_session")
    client.cookies.clear()
    client.cookies.set("nesy_session", bob_cookie)
    assert client.get("/api/auth/me").json()["email"] == "bob@example.com"   # it is Bob's cookie
    as_admin(client)
    bob = user_id(client, "bob@example.com")
    assert client.patch(f"/api/admin/users/{bob}", json={"is_active": False}).json()["is_active"] is False
    client.cookies.clear()                                  # only Bob's old cookie, not the admin's
    client.cookies.set("nesy_session", bob_cookie)
    assert client.get("/api/auth/me").status_code == 401   # the same session no longer works
    client.cookies.clear()
    r = client.post("/api/auth/login", json={"email": "bob@example.com", "password": "secure123"})
    assert r.status_code == 403 and r.json()["detail"] == "This account has been disabled"


def test_an_admin_cannot_change_their_own_account(client_for):
    client = client_for()
    me = client.get("/api/auth/me").json()["id"]
    r = client.patch(f"/api/admin/users/{me}", json={"role": "user"})
    assert r.status_code == 403 and r.json()["code"] == "forbidden"
    assert "own account" in r.json()["detail"]


def test_another_admin_can_be_demoted_while_one_remains(client_for):
    client = client_for()                                  # u1 admin, signed in
    client.post("/api/auth/logout")
    register(client, "bob@example.com")
    as_admin(client)
    bob = user_id(client, "bob@example.com")
    assert client.patch(f"/api/admin/users/{bob}", json={"role": "admin"}).status_code == 200
    r = client.patch(f"/api/admin/users/{bob}", json={"role": "user", "is_active": False})
    assert r.status_code == 200 and r.json()["role"] == "user" and r.json()["is_active"] is False


def test_the_last_admin_rule_itself(client_for):
    """Defence in depth. Through the API this cannot trigger: an admin cannot change their own
    account, so whoever removes an admin is another active admin. Called directly here, with an
    acting admin that is no longer active, it refuses with 409."""
    from api.routers import admin as admin_router
    from api.routers.admin import AdminUserUpdate
    client = client_for()
    client.post("/api/auth/logout")
    register(client, "bob@example.com")
    as_admin(client)
    bob = user_id(client, "bob@example.com")
    client.patch(f"/api/admin/users/{bob}", json={"role": "admin"})
    with client.app.state.db.session() as s:
        acting = s.query(User).filter_by(email="u1@example.com").one()
        acting.is_active = False                           # Bob is now the only active admin
        s.commit()
        with pytest.raises(admin_router.HTTPException) as e:
            admin_router.update_user(bob, AdminUserUpdate(is_active=False), admin=acting, db=s)
    assert e.value.status_code == 409
    assert e.value.detail == "There must be at least one active administrator."


@pytest.mark.parametrize("body", [{}, {"role": "owner"}, {"is_active": "maybe"}, {"email": "x@y.z"}])
def test_bad_updates_are_422(client_for, body):
    client = client_for()
    client.post("/api/auth/logout")
    register(client, "bob@example.com")
    as_admin(client)
    r = client.patch(f"/api/admin/users/{user_id(client, 'bob@example.com')}", json=body)
    assert r.status_code == 422 and r.json()["code"] == "validation_error"


def test_unknown_user_is_404(client_for):
    r = client_for().patch("/api/admin/users/nobody", json={"role": "user"})
    assert r.status_code == 404 and r.json()["code"] == "not_found"


@pytest.mark.parametrize("method, path", [("GET", "/api/admin/stats"), ("GET", "/api/admin/users"),
                                          ("PATCH", "/api/admin/users/x")])
def test_admin_routes_are_admin_only(client_for, method, path):
    client = client_for()
    client.post("/api/auth/logout")
    register(client, "bob@example.com")                    # a normal user
    r = client.request(method, path, json={"role": "user"} if method == "PATCH" else None)
    assert r.status_code == 403 and r.json()["code"] == "forbidden"
    client.post("/api/auth/logout")
    assert client.request(method, path).status_code == 401


def test_naive_dates_are_utc():
    from api.routers.admin import _utc
    assert _utc(datetime(2026, 11, 6)).tzinfo == timezone.utc
