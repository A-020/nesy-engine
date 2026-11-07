"""Task 4.19a: thumbs up or down on an answer (mock service, no models).

    PUT /api/conversations/{id}/messages/{message_id}/feedback   {"rating": "up" | "down" | null}

The rating is stored per run, so it is in the run export and the admin
statistics, and it is kept when the chat is deleted (like the run).
"""
import csv
import io

from api.models import Feedback
from tests.test_api_messages import client_for, events_of, new_chat, send  # noqa: F401


def answer(client):
    chat = new_chat(client)
    done = dict(events_of(send(client, chat)))["done"]
    return chat, done["message"]


def rate(client, chat, msg_id, rating):
    return client.put(f"/api/conversations/{chat}/messages/{msg_id}/feedback", json={"rating": rating})


def stored(client):
    with client.app.state.db.session() as s:
        return [(f.run_id, f.rating) for f in s.query(Feedback).all()]


def test_a_new_answer_has_no_rating(client_for):
    client = client_for()
    chat, msg = answer(client)
    assert msg["feedback"] is None
    assert client.get(f"/api/conversations/{chat}").json()["messages"][1]["feedback"] is None


def test_rate_change_and_remove(client_for):
    client = client_for()
    chat, msg = answer(client)

    r = rate(client, chat, msg["id"], "up")
    assert r.status_code == 200 and r.json() == {"rating": "up"}
    assert stored(client) == [(msg["run_id"], "up")]
    assert client.get(f"/api/conversations/{chat}").json()["messages"][1]["feedback"] == "up"

    assert rate(client, chat, msg["id"], "down").json() == {"rating": "down"}
    assert stored(client) == [(msg["run_id"], "down")]            # one row per answer

    assert rate(client, chat, msg["id"], None).json() == {"rating": None}
    assert stored(client) == []
    assert rate(client, chat, msg["id"], None).status_code == 200  # removing twice is fine


def test_bad_rating_is_a_validation_error(client_for):
    client = client_for()
    chat, msg = answer(client)
    for body in ({"rating": "great"}, {}, {"rating": "up", "extra": 1}):
        r = client.put(f"/api/conversations/{chat}/messages/{msg['id']}/feedback", json=body)
        assert r.status_code == 422 and r.json()["code"] == "validation_error"


def test_only_answers_can_be_rated(client_for):
    client = client_for()
    chat, _ = answer(client)
    user_msg = client.get(f"/api/conversations/{chat}").json()["messages"][0]
    r = rate(client, chat, user_msg["id"], "up")
    assert r.status_code == 409 and r.json()["code"] == "conflict"


def test_unknown_message_or_wrong_chat_is_404(client_for):
    client = client_for()
    chat, msg = answer(client)
    other = new_chat(client)
    assert rate(client, chat, "nope", "up").status_code == 404
    assert rate(client, other, msg["id"], "up").status_code == 404     # message of another chat
    assert rate(client, "nope", msg["id"], "up").status_code == 404


def test_another_users_answer_is_404_and_signed_out_is_401(client_for):
    alice = client_for()
    chat, msg = answer(alice)
    bob = client_for()
    assert rate(bob, chat, msg["id"], "up").status_code == 404
    bob.post("/api/auth/logout")
    assert rate(bob, chat, msg["id"], "up").status_code == 401
    assert stored(alice) == []


def test_rating_is_kept_when_the_chat_is_deleted_and_is_exported(client_for):
    client = client_for()                                  # u1 is the admin
    chat, msg = answer(client)
    rate(client, chat, msg["id"], "down")
    assert client.delete(f"/api/conversations/{chat}").status_code == 204
    assert stored(client) == [(msg["run_id"], "down")]

    text = client.get("/api/admin/runs/export?format=csv").content.decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(text)))
    assert rows[0]["feedback"] == "down"
    doc = client.get("/api/admin/runs/export?format=json").json()
    assert doc["runs"][0]["summary"]["feedback"] == "down"
    assert "feedback" not in doc["runs"][0]["response"]            # the stored response is unchanged
    assert client.get("/api/admin/stats").json()["by_feedback"] == {"down": 1}


def test_unrated_runs_are_not_counted(client_for):
    client = client_for()
    answer(client)
    assert client.get("/api/admin/stats").json()["by_feedback"] == {}
