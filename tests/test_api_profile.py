"""Task 4.19c: the signed-in user changes their own display name.

    PATCH /api/auth/me   {"display_name": "..."}   -> the updated user
"""
from api.models import User
from tests.test_api_messages import client_for  # noqa: F401


def stored_name(client, email="u1@example.com"):
    with client.app.state.db.session() as s:
        return s.query(User).filter_by(email=email).one().display_name


def test_change_name_is_saved_and_returned(client_for):
    client = client_for()
    r = client.patch("/api/auth/me", json={"display_name": "  Qayyum   Rahman "})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["display_name"] == "Qayyum Rahman"            # spaces collapsed, as at sign-up
    assert body["email"] == "u1@example.com" and body["role"] == "admin"
    assert "password_hash" not in body
    assert stored_name(client) == "Qayyum Rahman"
    assert client.get("/api/auth/me").json()["display_name"] == "Qayyum Rahman"


def test_invalid_names_are_refused(client_for):
    client = client_for()
    for body in ({"display_name": "   "}, {"display_name": ""}, {"display_name": "x" * 81}, {},
                 {"display_name": "Ok", "role": "admin"}, {"display_name": "Ok", "email": "a@b.co"}):
        r = client.patch("/api/auth/me", json=body)
        assert r.status_code == 422 and r.json()["code"] == "validation_error", body
    assert stored_name(client) == "U"


def test_only_your_own_account_and_only_when_signed_in(client_for):
    alice = client_for()                                       # u1
    bob = client_for()                                         # u2, a normal user
    assert bob.patch("/api/auth/me", json={"display_name": "Bob"}).json()["role"] == "user"
    assert stored_name(bob, "u2@example.com") == "Bob" and stored_name(alice) == "U"
    bob.post("/api/auth/logout")
    r = bob.patch("/api/auth/me", json={"display_name": "Mallory"})
    assert r.status_code == 401 and r.json()["code"] == "not_signed_in"
