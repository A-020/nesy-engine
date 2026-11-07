"""Task 4.11: write real API responses for the frontend contract tests.

    python -m scripts.export_api_fixtures

Writes frontend/src/api/fixtures/*.json and stream_assess.sse. The frontend
tests (frontend/src/api/contract.test.ts) check that the zod schemas in
frontend/src/api/schemas.ts accept every fixture exactly: no missing, extra
or mistyped field at any depth.

How the fixtures are made (no Neo4j, no Ollama, no Gemini):
    - The REAL NeSyService, Pipeline, Normaliser, backward chaining,
      to_llm_payload, Router and cited formatter.
    - The knowledge base is the fake KB used by the engine tests
      (tests/test_loader.py), built with the real kb.loader.build_snapshot.
    - The model is EchoModel: it returns a scripted parse reply, and to
      explain it cites every fact with the fact's own text. The real checker
      still checks every sentence.
    - The requests go through the real FastAPI app (TestClient), so the JSON
      is exactly what the browser receives.

tests/test_frontend_contract.py fails when the backend shape changes and the
fixtures were not regenerated.
"""
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Dict, List

OUT = Path("frontend/src/api/fixtures")
_FACT_LINE = re.compile(r"^(F\d+)(?: \[required\])?: (.+)$")


def _echo_model(parse_replies: List[dict]):
    from language.providers.base import LanguageProvider

    class EchoModel(LanguageProvider):
        name = "slm"

        def __init__(self):
            super().__init__(model="echo-fixture")
            self.parse_replies = list(parse_replies)

        def _complete_json(self, system, messages, schema, long_output=False):
            content = messages[-1]["content"]
            if content.startswith("Facts:\n"):
                sentences = []
                for line in content.splitlines()[1:]:
                    m = _FACT_LINE.match(line.strip())
                    if m:
                        sentences.append({"text": m.group(2).rstrip(".") + ".",
                                          "facts": [m.group(1)]})
                return json.dumps({"sentences": sentences})
            return json.dumps(self.parse_replies.pop(0))

        def _complete_text(self, system, messages):
            return ""

    return EchoModel()


def build_service(parse_replies: List[dict]):
    from engine.backward_engine import prove
    from engine.normaliser import Normaliser
    from engine.pipeline import Pipeline, to_llm_payload
    from kb.loader import build_snapshot
    from language.router import Router
    from language.service import NeSyService
    from tests.test_loader import fake_rows

    kb = build_snapshot(fake_rows())
    normaliser = Normaliser(sorted({i for r in kb.detection_rules for i in r.requires}))
    router = Router({"slm": _echo_model(parse_replies)}, normaliser, default_mode="slm")
    return NeSyService(Pipeline(kb, normaliser), router, prove, to_llm_payload)


QUESTIONS = [
    ("My login page accepts unsanitised input and has no rate limiting",
     {"intent": "assess", "indicators": ["unsanitised input", "no rate limiting"],
      "goal": None, "topic": None}),
    ("Is my app open to A03? It builds a raw SQL query.",
     {"intent": "verify", "indicators": ["raw sql query"], "goal": "A03", "topic": None}),
    ("What is A07?", {"intent": "describe", "indicators": [], "goal": None, "topic": "A07"}),
    ("Give me a nasi lemak recipe",
     {"intent": "out_of_scope", "indicators": [], "goal": None, "topic": None}),
]


def generate() -> Dict[str, str]:
    """Runs the scripted session and returns {file name: content}."""
    from fastapi.testclient import TestClient

    import api.ollama_models as ollama_models
    from api.config import Settings
    from api.main import create_app
    from api.quota import guard_service
    from api.stages import instrument

    service = build_service([q[1] for q in QUESTIONS])
    guard_service(service)
    instrument(service)
    # Ollama's model list, offline: the echo model and one more local model to choose.
    original_fetch = ollama_models.fetch_chat_models
    ollama_models.fetch_chat_models = lambda url: [
        {"name": "echo-fixture", "family": "echo", "parameter_size": "1B"},
        {"name": "echo-fixture-large", "family": "echo", "parameter_size": "4B"}]
    ollama_models.clear_cache()
    files: Dict[str, str] = {}

    def put(name, data):
        files[name] = json.dumps(data, indent=2, ensure_ascii=False) + "\n"

    try:
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(_env_file=None, environment="test", service_backend="mock",
                                database_url=f"sqlite:///{Path(tmp) / 'fixtures.db'}",
                                jwt_secret="fixture-secret-" + "x" * 24,
                                # Task 4.19d: one evaluated local model and one not evaluated
                                evaluated_models="echo-fixture")
            app = create_app(settings)
            with TestClient(app) as c:
                app.state.service = service                  # the real service, offline
                put("error_not_signed_in.json", c.get("/api/auth/me").json())
                put("error_validation.json", c.post("/api/auth/register", json={
                    "email": "not-an-email", "password": "short", "display_name": ""}).json())
                put("user.json", c.post("/api/auth/register", json={
                    "email": "student@example.com", "password": "secure123",
                    "display_name": "Student"}).json())
                put("health.json", c.get("/api/health").json())
                put("models.json", c.get("/api/models").json())
                chat = c.post("/api/conversations", json={}).json()
                put("conversation.json", chat)
                put("error_not_found.json", c.get("/api/conversations/nope").json())

                for i, (text, _) in enumerate(QUESTIONS):
                    r = c.post(f"/api/conversations/{chat['id']}/messages",
                               json={"content": text, "mode": "slm"})
                    if i == 0:
                        files["stream_assess.sse"] = r.text
                put("conversation_page.json", c.get("/api/conversations").json())
                put("conversation_detail.json", c.get(f"/api/conversations/{chat['id']}").json())

                # Task 4.18: a second, normal user, then the admin views as the first user (admin).
                c.post("/api/auth/logout")
                c.post("/api/auth/register", json={"email": "analyst@example.com",
                                                   "password": "secure123", "display_name": "Analyst"})
                c.post("/api/auth/logout")
                c.post("/api/auth/login", json={"email": "student@example.com", "password": "secure123"})
                put("admin_stats.json", c.get("/api/admin/stats").json())
                put("admin_users.json", c.get("/api/admin/users").json())
    finally:
        ollama_models.fetch_chat_models = original_fetch
        ollama_models.clear_cache()
    return files


def main() -> int:
    files = generate()
    OUT.mkdir(parents=True, exist_ok=True)
    for name, content in sorted(files.items()):
        with open(OUT / name, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        print(f"  {OUT / name}")
    print(f"Wrote {len(files)} fixtures")
    return 0


if __name__ == "__main__":
    sys.exit(main())
