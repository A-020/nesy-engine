"""Task 4.19: the offline demo backend used by the browser tests (scripts/demo_server.py).

Its keyword parser must route each kind of question correctly, and the real
service must answer them on the fake KB. No Neo4j, Ollama or Gemini.
"""
import json

import pytest
from fastapi.testclient import TestClient

from scripts.demo_server import build_app, parse_reply


@pytest.mark.parametrize("text, intent, extra", [
    ("My login page accepts unsanitised input and has no rate limiting", "assess",
     {"indicators": ["no rate limiting", "unsanitised input"]}),
    ("Is my app open to A03? It builds a raw SQL query.", "verify",
     {"goal": "A03", "indicators": ["raw sql query"]}),
    ("What is A07?", "describe", {"topic": "A07"}),
    ("What is the severity of broken access control?", "describe", {}),
    ("Give me a nasi lemak recipe", "out_of_scope", {}),
])
def test_keyword_parser_routes_each_kind_of_question(text, intent, extra):
    reply = parse_reply(text)
    assert reply["intent"] == intent
    for key, value in extra.items():
        assert reply[key] == value
    assert set(reply) == {"intent", "indicators", "goal", "topic"}     # the ParsedQuery shape


def test_the_real_service_answers_every_kind(tmp_path):
    app = build_app(db_path=str(tmp_path / "demo.db"))
    with TestClient(app) as c:
        c.post("/api/auth/register", json={"email": "a@example.com", "password": "secure123",
                                            "display_name": "A"})
        chat = c.post("/api/conversations", json={}).json()
        intents = []
        for q in ["My login page accepts unsanitised input", "Is my app open to A03? Raw SQL query.",
                  "What is A07?", "A nasi lemak recipe"]:
            text = c.post(f"/api/conversations/{chat['id']}/messages", json={"content": q}).text
            done = next(b for b in text.split("\n\n") if b.startswith("event: done"))
            view = json.loads(done.split("data: ", 1)[1])["message"]["view"]
            intents.append(view["intent"])
            if view["status"] == "ok":
                assert view["answer"]["metrics"]["acceptance_rate"] == 1.0     # the real checker
        assert intents == ["assess", "verify", "describe", "out_of_scope"]
        assert [m["name"] for m in c.get("/api/models").json()["local_models"]] == ["demo-keywords"]
