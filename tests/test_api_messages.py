"""Task 4.5 tests: send a message, stream the stages, save the answer.

No Neo4j and no model: the service is a fake whose router reports stages
through the same InstrumentedRouter the real NeSyService gets at startup.
"""
import json
import threading
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from api.config import Settings
from api.main import create_app
from api.models import Conversation, Message, Run
from api.stages import InstrumentedRouter, instrument, run_with_stages

SECRET = "test-secret-" + "x" * 24


# ---------------------------------------------------------------- a fake NeSyService

class FakeRouter:
    def __init__(self, intent="assess"):
        self.intent = intent

    def _mode(self, mode):
        return mode or "slm"

    def parse(self, text, mode):
        return SimpleNamespace(ok=True, intent=self.intent), "parse-step"

    def explain(self, payload, mode, facts=None):
        return "explanation", "format-step"


class FakeService:
    """Calls router.parse and router.explain in the same order as NeSyService.ask."""

    def __init__(self, intent="assess", fail=False, delay=0.0):
        self.router = FakeRouter(intent)
        self.fail = fail
        self.delay = delay
        self.calls = []

    # Canonical indicators this fake "finds" in a message, like the real engine.
    KNOWN = {"rate limiting": "no rate limiting", "unsanitised": "unsanitised input",
             "mfa": "no mfa"}

    def ask(self, text, mode=None, context=None):
        self.calls.append((text, mode))
        self.contexts = getattr(self, "contexts", []) + [list(context or [])]
        mode = self.router._mode(mode)
        parsed, _ = self.router.parse(text, mode)
        if self.delay:
            time.sleep(self.delay)
        if self.fail:
            raise RuntimeError("engine exploded")
        if parsed.intent == "out_of_scope":
            return {"status": "out_of_scope", "query": text, "mode": mode, "intent": "out_of_scope",
                    "message": "Out of scope.", "explanation": None, "engine": None,
                    "timings_ms": {"total": 5}}
        self.router.explain({}, mode)
        found = {v for k, v in self.KNOWN.items() if k in text.lower()}
        carried = set(context or [])
        ctx = None if parsed.intent == "describe" else {
            "carried": sorted(carried), "added": sorted(found - carried),
            "combined": sorted(found | carried)}
        return {"status": "ok", "query": text, "mode": mode, "intent": parsed.intent,
                "context": ctx,
                "message": None, "engine": {"kind": "forward", "result_hash": "h1", "result": {}},
                "explanation": {"text": "Your login page is missing rate limiting.", "sentences": []},
                "route": [], "timings_ms": {"total": 1234}, "versions": {"schema": "1.1"}}

    def versions(self):
        return {"schema": "1.1"}


# ---------------------------------------------------------------- fixtures

def make_app(tmp_path, service=None, **overrides):
    import api.main as main
    settings = Settings(_env_file=None, environment="test", service_backend="mock",
                        database_url=f"sqlite:///{tmp_path / 'msg.db'}", jwt_secret=SECRET,
                        **overrides)
    app = create_app(settings)
    if service is not None:
        instrument(service)
        original = main.build_service
        main.build_service = lambda s: (service, None)
        app.state._restore = lambda: setattr(main, "build_service", original)
    return app


@pytest.fixture
def client_for(tmp_path):
    opened = []

    def factory(service=None, **overrides):
        app = make_app(tmp_path, service, **overrides)
        client = TestClient(app)
        client.__enter__()
        if hasattr(app.state, "_restore"):
            app.state._restore()
        opened.append(client)
        r = client.post("/api/auth/register", json={
            "email": f"u{len(opened)}@example.com", "password": "secure123", "display_name": "U"})
        assert r.status_code == 201
        return client

    yield factory
    for c in opened:
        c.__exit__(None, None, None)


def new_chat(client):
    return client.post("/api/conversations").json()["id"]


def events_of(response):
    """SSE text -> list of (event, data). Ping comments are skipped."""
    out = []
    for block in response.text.split("\n\n"):
        lines = [l for l in block.splitlines() if l and not l.startswith(":")]
        if not lines:
            continue
        event = next(l[7:] for l in lines if l.startswith("event: "))
        data = json.loads(next(l[6:] for l in lines if l.startswith("data: ")))
        out.append((event, data))
    return out


def send(client, chat_id, content="My login page has no rate limiting", **extra):
    return client.post(f"/api/conversations/{chat_id}/messages", json={"content": content, **extra})


def wait_for(predicate, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        time.sleep(0.05)
    return False


# ---------------------------------------------------------------- stage instrumentation

def test_instrumented_router_reports_stages_in_order():
    seen = []
    svc = FakeService()
    instrument(svc)
    run_with_stages(lambda: svc.ask("x"), lambda stage, label: seen.append(stage))
    assert seen == ["parse", "reason", "explain"]


def test_describe_reports_lookup_and_out_of_scope_reports_no_reasoning():
    for intent, expected in [("describe", ["parse", "lookup", "explain"]),
                             ("out_of_scope", ["parse"])]:
        seen = []
        svc = FakeService(intent)
        instrument(svc)
        run_with_stages(lambda: svc.ask("x"), lambda st, lb: seen.append(st))
        assert seen == expected


def test_instrument_is_idempotent_and_passes_other_attributes():
    svc = FakeService()
    instrument(svc)
    instrument(svc)
    assert isinstance(svc.router, InstrumentedRouter)
    assert not isinstance(svc.router._router, InstrumentedRouter)
    assert svc.router._mode(None) == "slm"


def test_stages_outside_a_request_are_ignored():
    svc = FakeService()
    instrument(svc)
    svc.ask("x")                                   # no callback set: must not fail


def test_parallel_requests_do_not_mix_stages():
    svc = FakeService(delay=0.1)
    instrument(svc)
    results = {}

    def one(name):
        seen = []
        run_with_stages(lambda: svc.ask(name), lambda st, lb: seen.append(st))
        results[name] = seen

    threads = [threading.Thread(target=one, args=(n,)) for n in ("a", "b", "c")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert all(v == ["parse", "reason", "explain"] for v in results.values())


# ---------------------------------------------------------------- the endpoint

def test_stream_has_message_stages_and_done(client_for):
    client = client_for(FakeService())
    chat_id = new_chat(client)
    r = send(client, chat_id, mode="slm")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    events = events_of(r)
    assert [e for e, _ in events] == ["message", "stage", "stage", "stage", "done"]
    assert [d["stage"] for e, d in events if e == "stage"] == ["parse", "reason", "explain"]
    assert events[1][1]["label"] == "Understanding your question"
    done = events[-1][1]
    assert done["message"]["role"] == "assistant"
    assert done["message"]["content"] == "Your login page is missing rate limiting."
    view = done["message"]["view"]                       # the full response is not sent
    assert "response" not in done and view["audit"]["result_hash"] == "h1"


def test_messages_and_run_are_saved(client_for):
    svc = FakeService()
    client = client_for(svc)
    chat_id = new_chat(client)
    send(client, chat_id, mode="llm")
    chat = client.get(f"/api/conversations/{chat_id}").json()
    user_msg, bot_msg = chat["messages"]
    assert user_msg["role"] == "user" and user_msg["mode"] == "llm"
    assert bot_msg["role"] == "assistant" and bot_msg["status"] == "ok" and bot_msg["run_id"]
    assert svc.calls == [("My login page has no rate limiting", "llm")]

    app = client.app
    with app.state.db.session() as s:
        run = s.get(Run, bot_msg["run_id"])
        assert run.query == "My login page has no rate limiting" and run.mode == "llm"
        assert run.intent == "assess" and run.result_hash == "h1" and run.total_ms == 1234
        assert run.response["versions"] == {"schema": "1.1"}
        assert run.request_id                              # linked to the X-Request-ID log line


def test_first_message_becomes_title_and_later_ones_do_not(client_for):
    client = client_for(FakeService())
    chat_id = new_chat(client)
    first = events_of(send(client, chat_id, "Check my login page"))[0][1]
    assert first["title"] == "Check my login page"
    send(client, chat_id, "Something else entirely")
    assert client.get(f"/api/conversations/{chat_id}").json()["title"] == "Check my login page"


def test_long_first_message_title_is_cut_at_a_word():
    from api.routers.messages import title_from
    text = "My web application login page accepts unsanitised user input in SQL queries"
    title = title_from(text)
    assert len(title) <= 63 and title.endswith("...") and " unsani..." not in title


def test_out_of_scope_answer_uses_the_system_message(client_for):
    client = client_for(FakeService(intent="out_of_scope"))
    chat_id = new_chat(client)
    events = events_of(send(client, chat_id, "nasi lemak recipe"))
    assert [e for e, _ in events] == ["message", "stage", "done"]
    assert events[-1][1]["message"]["content"] == "Out of scope."
    assert events[-1][1]["message"]["status"] == "out_of_scope"


def test_service_crash_streams_error_and_saves_error_answer(client_for):
    client = client_for(FakeService(fail=True))
    chat_id = new_chat(client)
    events = events_of(send(client, chat_id))
    assert events[-1][0] == "error"
    msgs = client.get(f"/api/conversations/{chat_id}").json()["messages"]
    assert msgs[-1]["status"] == "error" and msgs[-1]["run_id"] is None
    assert "engine exploded" not in msgs[-1]["content"]     # no internal details shown


def test_mock_service_streams_stages_too(client_for):
    client = client_for()                                    # SERVICE_BACKEND=mock
    events = events_of(send(client, new_chat(client)))
    assert [e for e, _ in events] == ["message", "stage", "stage", "stage", "done"]


@pytest.mark.parametrize("payload", [{"content": "   "}, {"content": ""}, {"content": "x", "mode": "gpt"},
                                     {"content": "x", "provider": "slm"}])
def test_invalid_messages_are_rejected(client_for, payload):
    client = client_for(FakeService())
    r = client.post(f"/api/conversations/{new_chat(client)}/messages", json=payload)
    assert r.status_code == 422


def test_message_length_limit(client_for):
    client = client_for(FakeService(), max_message_chars=20)
    chat_id = new_chat(client)
    assert send(client, chat_id, "x" * 21).status_code == 422
    assert client.get(f"/api/conversations/{chat_id}").json()["messages"] == []


def test_other_users_chat_is_404_and_nothing_runs(client_for, tmp_path):
    svc = FakeService()
    owner = client_for(svc)
    chat_id = new_chat(owner)
    intruder = TestClient(owner.app)
    intruder.post("/api/auth/register",
                  json={"email": "x@example.com", "password": "secure123", "display_name": "X"})
    assert send(intruder, chat_id).status_code == 404
    assert svc.calls == []


def test_unavailable_service_is_503_before_any_message_is_saved(client_for):
    import api.main as main
    original = main.build_service
    main.build_service = lambda s: (None, "Neo4j down")
    try:
        client = client_for()
    finally:
        main.build_service = original
    chat_id = new_chat(client)
    r = send(client, chat_id)
    assert r.status_code == 503 and "Neo4j down" in r.json()["detail"]
    assert client.get(f"/api/conversations/{chat_id}").json()["messages"] == []


def test_answer_is_saved_even_if_the_chat_is_deleted_meanwhile(client_for):
    """Deleting the chat while the model works must not crash the worker."""
    svc = FakeService(delay=0.3)
    client = client_for(svc)
    chat_id = new_chat(client)
    result = {}
    t = threading.Thread(target=lambda: result.setdefault("r", send(client, chat_id)))
    t.start()
    assert wait_for(lambda: svc.calls)
    client.delete(f"/api/conversations/{chat_id}")
    t.join(5)
    events = events_of(result["r"])
    assert events[-1][0] == "done" and events[-1][1]["message"] is None
    with client.app.state.db.session() as s:
        assert s.query(Run).count() == 1                    # evaluation record kept
        assert s.query(Message).count() == 0



# ---------------------------------------------------------------- follow-up context (Task 4.6)

def chat_context(client, chat_id):
    return client.get(f"/api/conversations/{chat_id}").json()["context_indicators"]


def test_follow_up_carries_earlier_indicators(client_for):
    svc = FakeService()
    client = client_for(svc)
    chat_id = new_chat(client)
    first = events_of(send(client, chat_id, "Inputs are unsanitised"))[-1][1]
    assert first["context_indicators"] == ["unsanitised input"]
    second = events_of(send(client, chat_id, "Also there is no rate limiting"))[-1][1]
    assert svc.contexts == [[], ["unsanitised input"]]          # passed to ask()
    assert second["message"]["view"]["context"]["added"] == ["no rate limiting"]
    assert second["context_indicators"] == ["no rate limiting", "unsanitised input"]
    assert chat_context(client, chat_id) == ["no rate limiting", "unsanitised input"]


def test_context_is_per_chat(client_for):
    svc = FakeService()
    client = client_for(svc)
    a, b = new_chat(client), new_chat(client)
    send(client, a, "Inputs are unsanitised")
    send(client, b, "No MFA anywhere")
    assert chat_context(client, a) == ["unsanitised input"]
    assert chat_context(client, b) == ["no mfa"]


def test_describe_and_out_of_scope_leave_context_unchanged(client_for):
    for intent in ("describe", "out_of_scope"):
        svc = FakeService()
        client = client_for(svc)
        chat_id = new_chat(client)
        send(client, chat_id, "Inputs are unsanitised")
        svc.router._router.intent = intent              # the router inside the stage wrapper
        send(client, chat_id, "What is rate limiting?")
        assert chat_context(client, chat_id) == ["unsanitised input"]


def test_failed_answer_leaves_context_unchanged(client_for):
    svc = FakeService()
    client = client_for(svc)
    chat_id = new_chat(client)
    send(client, chat_id, "Inputs are unsanitised")
    svc.fail = True
    send(client, chat_id, "Also no MFA")
    assert chat_context(client, chat_id) == ["unsanitised input"]


def test_clear_context(client_for):
    svc = FakeService()
    client = client_for(svc)
    chat_id = new_chat(client)
    send(client, chat_id, "Inputs are unsanitised")
    before = client.get(f"/api/conversations/{chat_id}").json()
    r = client.delete(f"/api/conversations/{chat_id}/context")
    assert r.status_code == 200 and r.json()["context_indicators"] == []
    assert len(r.json()["messages"]) == 2                        # messages are kept
    assert r.json()["updated_at"] == before["updated_at"]       # not counted as activity
    send(client, chat_id, "No MFA")
    assert svc.contexts[-1] == []


def test_clear_context_of_other_users_chat_is_404(client_for):
    owner = client_for(FakeService())
    chat_id = new_chat(owner)
    intruder = TestClient(owner.app)
    intruder.post("/api/auth/register",
                  json={"email": "y@example.com", "password": "secure123", "display_name": "Y"})
    assert intruder.delete(f"/api/conversations/{chat_id}/context").status_code == 404


def test_new_context_rules():
    from api.routers.messages import new_context
    ok = lambda combined: {"status": "ok", "context": {"combined": combined}}
    assert new_context(["a"], ok(["a", "b"])) == ["a", "b"]
    assert new_context(["a"], ok([])) == ["a"]                  # never loses carried facts
    assert new_context(["a"], {"status": "ok", "context": None}) is None
    assert new_context(["a"], {"status": "parse_error"}) is None
    assert new_context(["a"], None) is None
