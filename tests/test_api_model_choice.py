"""Task 4.16 (backend): the user chooses the model per message, as in a chatbot's
model menu: Gemini, or any local model pulled in Ollama.

No request reaches Ollama or Gemini: Ollama is replaced at the HTTP transport,
so the real request and filtering code runs.
"""
import json
import threading
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

import api.main as main
import api.ollama_models as om
from api.model_pool import ServicePool, base_router
from api.models import Message, Run
from api.quota import GuardedRouter, guard_service
from api.service_factory import MockService
from api.stages import InstrumentedRouter, instrument
from language.providers.gemini import GeminiProvider
from language.router import Router
from language.service import NeSyService
from tests.test_api_health import clean_env  # noqa: F401  (autouse)
from tests.test_api_messages import client_for, events_of, new_chat, send  # noqa: F401

TAGS = {"models": [
    {"name": "qwen3:4b", "details": {"family": "qwen3", "parameter_size": "4.0B"}},
    {"name": "llama3.2:3b", "details": {"family": "llama", "parameter_size": "3.2B"}},
    {"name": "nomic-embed-text:latest", "details": {"family": "nomic-bert", "parameter_size": "137M"}},
    {"name": "old-model:1b", "details": {}},
]}
CAPS = {"qwen3:4b": ["completion", "tools", "thinking"], "llama3.2:3b": ["completion"],
        "nomic-embed-text:latest": ["embedding"], "old-model:1b": None}


@pytest.fixture(autouse=True)
def fresh_cache():
    om.clear_cache()
    yield
    om.clear_cache()


def fake_ollama(monkeypatch, down=False):
    """Replaces Ollama at the HTTP transport. Returns the list of requests made."""
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if down:
            raise httpx.ConnectError("refused", request=request)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json=TAGS)
        if request.url.path == "/api/show":
            caps = CAPS[json.loads(request.content)["model"]]
            return httpx.Response(200, json={} if caps is None else {"capabilities": caps})
        return httpx.Response(404)

    real = httpx.Client
    monkeypatch.setattr(om.httpx, "Client",
                        lambda timeout=None: real(transport=httpx.MockTransport(handler), timeout=timeout))
    return calls


def settings(**kw):
    from api.config import Settings
    return Settings(_env_file=None, environment="test", **kw)


# ---------------------------------------------------------------- the local model list

def test_only_models_that_can_answer_are_offered(monkeypatch):
    fake_ollama(monkeypatch)
    names = [m["name"] for m in om.chat_models(settings())]
    assert names == ["llama3.2:3b", "old-model:1b", "qwen3:4b"]   # no embedding model
    models = {m["name"]: m for m in om.chat_models(settings())}
    assert models["qwen3:4b"] == {"name": "qwen3:4b", "family": "qwen3",
                                  "parameter_size": "4.0B", "thinking": True}
    assert models["llama3.2:3b"]["thinking"] is False
    assert models["old-model:1b"]["thinking"] is False      # capabilities unknown: not assumed


def test_the_list_is_cached(monkeypatch):
    calls = fake_ollama(monkeypatch)
    om.chat_models(settings())
    om.chat_models(settings())
    assert calls.count("/api/tags") == 1
    om.chat_models(settings(), fresh=True)
    assert calls.count("/api/tags") == 2


def test_ollama_down_raises(monkeypatch):
    fake_ollama(monkeypatch, down=True)
    with pytest.raises(om.OllamaUnavailable):
        om.chat_models(settings())


# ---------------------------------------------------------------- the service pool

def real_like_service(tmp_path):
    """A real NeSyService and Router with offline providers, wrapped as at startup."""
    slm = SimpleNamespace(model="llama3.2:3b", remaining_requests=lambda: None)
    llm = GeminiProvider(api_key="k", usage_file=str(tmp_path / "usage.json"))
    router = Router({"slm": slm, "llm": llm}, normaliser="the-normaliser")
    svc = NeSyService(SimpleNamespace(kb="kb"), router, prove_fn="prove", payload_fn="payload")
    guard_service(svc)
    instrument(svc)
    return svc


def test_a_variant_shares_everything_but_the_local_model(tmp_path):
    base = real_like_service(tmp_path)
    pool = ServicePool(base)
    v = pool.get("qwen3:4b")
    assert v is not base
    assert isinstance(v.router, InstrumentedRouter) and isinstance(v.router._router, GuardedRouter)
    inner, base_inner = base_router(v.router), base_router(base.router)
    assert inner.providers["slm"].model == "qwen3:4b"
    assert inner.large_slm.model == "qwen3:4b" and inner.large_slm.text_cap == 1200
    assert inner.providers["llm"] is base_inner.providers["llm"]     # ONE Gemini: one quota
    assert inner.providers["llm"]._nesy_guarded                       # with the 4.8 locks
    assert inner.cache is base_inner.cache and inner.normaliser == "the-normaliser"
    assert v.pipeline is base.pipeline and v.prove == "prove" and v.payload == "payload"
    assert base_inner.providers["slm"].model == "llama3.2:3b"         # the default is untouched


def test_variants_are_built_once(tmp_path):
    pool = ServicePool(real_like_service(tmp_path))
    got = []
    threads = [threading.Thread(target=lambda: got.append(pool.get("qwen3:4b"))) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len({id(s) for s in got}) == 1


def test_no_model_or_the_default_model_uses_the_default_service(tmp_path):
    base = real_like_service(tmp_path)
    pool = ServicePool(base)
    assert pool.default_model == "llama3.2:3b"
    assert pool.get(None) is base and pool.get("llama3.2:3b") is base


def test_mock_variants_report_their_model():
    pool = ServicePool(MockService())
    v = pool.get("mock-slm-large")
    assert isinstance(v, MockService) and v.model == "mock-slm-large"
    route = v.ask("x", mode="slm").model_dump()["route"]
    assert {r["model"] for r in route} == {"mock-slm-large"}


# ---------------------------------------------------------------- sending with a model (mock backend)

def models_of(done):
    return {r["model"] for r in done["message"]["view"]["audit"]["route"]}


def test_the_chosen_local_model_answers(client_for):
    client = client_for()
    done = events_of(send(client, new_chat(client), mode="slm", model="mock-slm-large"))[-1][1]
    assert models_of(done) == {"mock-slm-large"}
    with client.app.state.db.session() as s:
        run = s.query(Run).one()
        assert {r["model"] for r in run.response["route"]} == {"mock-slm-large"}   # kept for evaluation


def test_without_a_model_the_default_answers(client_for):
    client = client_for()
    done = events_of(send(client, new_chat(client)))[-1][1]
    assert models_of(done) == {"mock-slm"}


def test_gemini_uses_the_server_model(client_for):
    client = client_for()
    done = events_of(send(client, new_chat(client), mode="llm"))[-1][1]
    assert models_of(done) == {"mock-llm"}


@pytest.mark.parametrize("extra, status, text", [
    ({"mode": "slm", "model": "gpt-9"}, 422, "is not a local model that can answer"),
    ({"mode": "llm", "model": "mock-slm"}, 422, "can only be chosen for a local model"),
    ({"model": "bad name; rm -rf"}, 422, "Use a model name as Ollama shows it"),
    ({"model": ""}, 422, "at least 1 character"),
])
def test_bad_choices_are_refused_before_anything_is_saved(client_for, extra, status, text):
    client = client_for()
    chat_id = new_chat(client)
    r = send(client, chat_id, **extra)
    assert r.status_code == status and text in r.json()["detail"]
    assert client.get(f"/api/conversations/{chat_id}").json()["messages"] == []


def test_the_refusal_lists_the_models_that_can_answer(client_for):
    client = client_for()
    detail = send(client, new_chat(client), model="gpt-9").json()["detail"]
    assert "Pulled models: mock-slm, mock-slm-large." in detail


# ---------------------------------------------------------------- with the real service and Ollama

def app_with(tmp_path, monkeypatch, service):
    monkeypatch.setattr(main, "build_service", lambda s: (service, None))
    from api.config import Settings
    s = Settings(_env_file=None, environment="test", service_backend="mock",
                 database_url=f"sqlite:///{tmp_path / 'm.db'}", jwt_secret="t" * 32)
    client = TestClient(main.create_app(s))
    client.__enter__()
    client.post("/api/auth/register", json={"email": "a@example.com", "password": "secure123",
                                             "display_name": "A"})
    return client


def test_ollama_down_is_503_and_nothing_is_saved(tmp_path, monkeypatch):
    fake_ollama(monkeypatch, down=True)
    client = app_with(tmp_path, monkeypatch, real_like_service(tmp_path))
    try:
        chat_id = new_chat(client)
        r = send(client, chat_id, mode="slm", model="qwen3:4b")
        assert r.status_code == 503 and "Ollama is not reachable" in r.json()["detail"]
        with client.app.state.db.session() as s:
            assert s.query(Message).count() == 0
    finally:
        client.__exit__(None, None, None)


def test_the_menu_lists_local_models_and_gemini(tmp_path, monkeypatch):
    fake_ollama(monkeypatch)
    client = app_with(tmp_path, monkeypatch, real_like_service(tmp_path))
    try:
        body = client.get("/api/models").json()
    finally:
        client.__exit__(None, None, None)
    assert body["default_local"] == "llama3.2:3b"
    assert [(m["name"], m["default"]) for m in body["local_models"]] == [
        ("llama3.2:3b", True), ("old-model:1b", False), ("qwen3:4b", False)]
    slm, llm = body["models"]
    assert slm["available"] and llm["model"] == GeminiProvider(api_key="k").model
    assert llm["quota"]["limit"] == 20


def test_models_are_marked_evaluated_or_not(tmp_path, monkeypatch):
    """Task 4.19d: by default only the Phase 3 models (qwen3:4b, gemini-3.5-flash-lite) are
    evaluated. The others are listed too (they stay available), marked not evaluated."""
    monkeypatch.delenv("EVALUATED_MODELS", raising=False)
    fake_ollama(monkeypatch)
    client = app_with(tmp_path, monkeypatch, real_like_service(tmp_path))
    try:
        body = client.get("/api/models").json()
    finally:
        client.__exit__(None, None, None)
    assert {m["name"]: m["evaluated"] for m in body["local_models"]} == {
        "llama3.2:3b": False, "old-model:1b": False, "qwen3:4b": True}
    slm, llm = body["models"]
    assert slm["evaluated"] is False                         # the server default llama3.2:3b
    assert llm["evaluated"] == (llm["model"] == "gemini-3.5-flash-lite")


def test_the_phase_3_models_are_the_default_evaluated_list(monkeypatch):
    """Phase 3 was evaluated with qwen3:4b and gemini-3.5-flash-lite (user, 2026-11-08)."""
    from api.config import Settings
    monkeypatch.delenv("EVALUATED_MODELS", raising=False)
    s = Settings(_env_file=None)
    assert s.evaluated() == {"qwen3:4b", "gemini-3.5-flash-lite"}


def test_the_evaluated_list_is_a_setting(tmp_path, monkeypatch):
    monkeypatch.setenv("EVALUATED_MODELS", " llama3.2:3b , qwen3:4b ")
    fake_ollama(monkeypatch)
    client = app_with(tmp_path, monkeypatch, real_like_service(tmp_path))
    try:
        body = client.get("/api/models").json()
    finally:
        client.__exit__(None, None, None)
    assert {m["name"]: m["evaluated"] for m in body["local_models"]} == {
        "llama3.2:3b": True, "old-model:1b": False, "qwen3:4b": True}
    assert body["models"][1]["evaluated"] is False           # Gemini is no longer in the list


@pytest.mark.parametrize("down, tags, detail", [
    (True, None, "Ollama is not reachable"),
    (False, {"models": []}, "No local model is pulled in Ollama"),
])
def test_the_menu_says_when_no_local_model_can_answer(tmp_path, monkeypatch, down, tags, detail):
    if tags is not None:
        monkeypatch.setitem(TAGS, "models", tags["models"])
    fake_ollama(monkeypatch, down=down)
    client = app_with(tmp_path, monkeypatch, real_like_service(tmp_path))
    try:
        body = client.get("/api/models").json()
    finally:
        client.__exit__(None, None, None)
    slm = body["models"][0]
    assert not slm["available"] and slm["detail"] == detail and body["local_models"] == []


def test_a_missing_default_model_points_to_the_others(tmp_path, monkeypatch):
    monkeypatch.setitem(TAGS, "models", [TAGS["models"][0]])        # only qwen3:4b pulled
    fake_ollama(monkeypatch)
    client = app_with(tmp_path, monkeypatch, real_like_service(tmp_path))
    try:
        slm = client.get("/api/models").json()["models"][0]
    finally:
        client.__exit__(None, None, None)
    assert slm["available"]
    assert slm["detail"] == "The default llama3.2:3b is not pulled; choose another local model"


def test_mock_menu(client_for):
    body = client_for().get("/api/models").json()
    assert body["default_local"] == "mock-slm"
    assert [m["name"] for m in body["local_models"]] == ["mock-slm", "mock-slm-large"]


def test_a_model_ollama_cannot_describe_is_kept(monkeypatch):
    """If /api/show fails, the model stays in the list; a real failure shows when it answers."""
    real = httpx.Client

    def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "odd:1b", "details": {}}]})
        return httpx.Response(500)

    monkeypatch.setattr(om.httpx, "Client",
                        lambda timeout=None: real(transport=httpx.MockTransport(handler), timeout=timeout))
    assert [m["name"] for m in om.chat_models(settings())] == ["odd:1b"]


# ---------------------------------------------------------------- thinking models (found in the live check)

def test_thinking_is_off_for_thinking_models_and_not_sent_to_others(monkeypatch):
    """qwen3 thinks before answering; with thinking on, the reply fills the cap and is cut off.
    Phase 3 ran it with SLM_THINK=false. Other models reject "think", so it is not sent."""
    from api.model_pool import think_setting
    from language import config as lconfig
    monkeypatch.setattr(lconfig, "SLM_THINK", None)
    assert think_setting(True) is False and think_setting(False) is None
    monkeypatch.setattr(lconfig, "SLM_THINK", True)            # .env wins when it is set
    assert think_setting(True) is True and think_setting(False) is None


def test_the_variant_gets_the_think_setting(tmp_path, monkeypatch):
    from language import config as lconfig
    monkeypatch.setattr(lconfig, "SLM_THINK", None)
    pool = ServicePool(real_like_service(tmp_path))
    qwen = base_router(pool.get("qwen3:4b", thinking=True).router)
    phi = base_router(pool.get("phi4-mini:latest", thinking=False).router)
    assert qwen.providers["slm"].think is False and qwen.large_slm.think is False
    assert phi.providers["slm"].think is None and phi.large_slm.think is None


def test_the_send_route_passes_the_capability(tmp_path, monkeypatch):
    fake_ollama(monkeypatch)
    built = {}
    real_get = ServicePool.get

    def spy(self, model, thinking=False):
        built[model] = thinking
        return real_get(self, model, thinking)

    monkeypatch.setattr(ServicePool, "get", spy)
    client = app_with(tmp_path, monkeypatch, real_like_service(tmp_path))
    try:
        chat_id = new_chat(client)
        from api.routers.messages import choose_service
        from api.schemas import SendMessage
        choose_service(SendMessage(content="x", mode="slm", model="qwen3:4b"),
                       client.app.state.service_pool, client.app.state.settings)
        choose_service(SendMessage(content="x", mode="slm", model="old-model:1b"),
                       client.app.state.service_pool, client.app.state.settings)
    finally:
        client.__exit__(None, None, None)
    assert built == {"qwen3:4b": True, "old-model:1b": False}
    assert chat_id
