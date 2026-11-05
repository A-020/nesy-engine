"""Task 4.4 tests: chat history for signed-in users, with strict ownership."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from api.config import Settings
from api.main import create_app
from api.models import Conversation, Message

SECRET = "test-secret-" + "x" * 24


@pytest.fixture
def app(tmp_path):
    return create_app(Settings(_env_file=None, environment="test", service_backend="mock",
                               database_url=f"sqlite:///{tmp_path / 'chats.db'}",
                               jwt_secret=SECRET))


def signed_in(app, email):
    client = TestClient(app)
    client.__enter__()
    r = client.post("/api/auth/register",
                    json={"email": email, "password": "secure123", "display_name": email[:5]})
    assert r.status_code == 201
    return client


@pytest.fixture
def alice(app):
    c = signed_in(app, "alice@example.com")
    yield c
    c.__exit__(None, None, None)


@pytest.fixture
def bob(app, alice):              # alice first, so bob is a normal user
    c = signed_in(app, "bob@example.com")
    yield c
    c.__exit__(None, None, None)


def new_chat(client, title=None):
    r = client.post("/api/conversations", json={"title": title} if title else None)
    assert r.status_code == 201
    return r.json()


def add_message(app, chat_id, content, role="user"):
    with app.state.db.session() as s:
        s.add(Message(conversation_id=chat_id, role=role, content=content))
        s.commit()


def set_updated(app, chat_id, minutes_ago):
    with app.state.db.session() as s:
        chat = s.get(Conversation, chat_id)
        chat.updated_at = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
        s.commit()


# ---------------------------------------------------------------- create and open

def test_needs_sign_in(app):
    with TestClient(app) as anon:
        assert anon.get("/api/conversations").status_code == 401
        assert anon.post("/api/conversations").status_code == 401


def test_create_with_and_without_title(alice):
    assert new_chat(alice)["title"] == "New chat"
    assert new_chat(alice, "  Login   page  ")["title"] == "Login page"


def test_open_chat_with_messages_in_order(app, alice):
    chat = new_chat(alice)
    add_message(app, chat["id"], "first")
    add_message(app, chat["id"], "second", role="assistant")
    body = alice.get(f"/api/conversations/{chat['id']}").json()
    assert [m["content"] for m in body["messages"]] == ["first", "second"]
    assert body["context_indicators"] == []


def test_unknown_chat_is_404(alice):
    assert alice.get("/api/conversations/nope").status_code == 404


# ---------------------------------------------------------------- ownership

def test_users_only_see_their_own_chats(alice, bob):
    new_chat(alice, "Alice chat")
    new_chat(bob, "Bob chat")
    assert [c["title"] for c in alice.get("/api/conversations").json()["items"]] == ["Alice chat"]
    assert [c["title"] for c in bob.get("/api/conversations").json()["items"]] == ["Bob chat"]


@pytest.mark.parametrize("method", ["get", "patch", "delete"])
def test_other_users_chat_is_404_for_every_action(alice, bob, method):
    chat = new_chat(alice, "private")
    kwargs = {"json": {"title": "hacked"}} if method == "patch" else {}
    r = getattr(bob, method)(f"/api/conversations/{chat['id']}", **kwargs)
    assert r.status_code == 404
    assert alice.get(f"/api/conversations/{chat['id']}").json()["title"] == "private"


def test_search_does_not_leak_other_users_messages(app, alice, bob):
    chat = new_chat(alice)
    add_message(app, chat["id"], "secret rate limiting issue")
    assert bob.get("/api/conversations", params={"q": "rate limiting"}).json()["total"] == 0


# ---------------------------------------------------------------- list order, search, paging

def test_order_is_pinned_then_most_recent(app, alice):
    old = new_chat(alice, "old")
    mid = new_chat(alice, "mid")
    new = new_chat(alice, "new")
    set_updated(app, old["id"], 30)
    set_updated(app, mid["id"], 20)
    set_updated(app, new["id"], 10)
    alice.patch(f"/api/conversations/{old['id']}", json={"pinned": True})
    titles = [c["title"] for c in alice.get("/api/conversations").json()["items"]]
    assert titles == ["old", "new", "mid"]


def test_search_titles_and_message_text(app, alice):
    a = new_chat(alice, "Login page review")
    b = new_chat(alice, "Other")
    add_message(app, b["id"], "Our API shows stack traces")
    new_chat(alice, "Unrelated")
    find = lambda q: sorted(c["title"] for c in alice.get("/api/conversations", params={"q": q}).json()["items"])
    assert find("login") == ["Login page review"]
    assert find("STACK TRACE") == ["Other"]                  # case-insensitive, in messages
    assert find("   ") == ["Login page review", "Other", "Unrelated"]


def test_search_wildcards_are_literal(alice):
    new_chat(alice, "100% done")
    new_chat(alice, "1000 done")
    titles = [c["title"] for c in alice.get("/api/conversations", params={"q": "100%"}).json()["items"]]
    assert titles == ["100% done"]


def test_paging(alice):
    for i in range(5):
        new_chat(alice, f"chat {i}")
    page = alice.get("/api/conversations", params={"limit": 2, "offset": 2}).json()
    assert page["total"] == 5 and len(page["items"]) == 2 and page["offset"] == 2
    assert alice.get("/api/conversations", params={"limit": 500}).status_code == 422


# ---------------------------------------------------------------- rename, pin, delete

def test_rename_moves_chat_to_top(app, alice):
    a = new_chat(alice, "a")
    new_chat(alice, "b")
    set_updated(app, a["id"], 60)
    r = alice.patch(f"/api/conversations/{a['id']}", json={"title": "renamed"})
    assert r.status_code == 200 and r.json()["title"] == "renamed"
    assert alice.get("/api/conversations").json()["items"][0]["title"] == "renamed"


def test_pin_keeps_updated_at(app, alice):
    chat = new_chat(alice)
    set_updated(app, chat["id"], 60)
    before = alice.get(f"/api/conversations/{chat['id']}").json()["updated_at"]
    after = alice.patch(f"/api/conversations/{chat['id']}", json={"pinned": True}).json()
    assert after["pinned"] is True and after["updated_at"] == before


def test_rename_and_pin_together(alice):
    chat = new_chat(alice)
    body = alice.patch(f"/api/conversations/{chat['id']}", json={"title": "both", "pinned": True}).json()
    assert body["title"] == "both" and body["pinned"] is True


@pytest.mark.parametrize("payload", [{}, {"title": "   "}, {"title": "x" * 121}, {"user_id": "other"}])
def test_invalid_updates_are_rejected(alice, payload):
    chat = new_chat(alice)
    assert alice.patch(f"/api/conversations/{chat['id']}", json=payload).status_code == 422


def test_delete_removes_chat_and_messages(app, alice):
    chat = new_chat(alice)
    add_message(app, chat["id"], "hello")
    assert alice.delete(f"/api/conversations/{chat['id']}").status_code == 204
    assert alice.get(f"/api/conversations/{chat['id']}").status_code == 404
    with app.state.db.session() as s:
        assert s.query(Message).count() == 0
