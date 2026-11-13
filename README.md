# NeSy Security Assistant

Final Year Project, Universiti Teknologi PETRONAS: "A Neurosymbolic AI Framework Integrating
Knowledge-Based Inference with Large Language Models for Explainable Cybersecurity Reasoning".
Supervisor: Dr Farahida Hanim Bt Mausor.

The assistant answers questions about web application security. A user describes the weaknesses
of an application, asks whether an OWASP category or a MITRE ATT&CK technique applies, or asks
about a category, CWE, technique or tactic. The answer comes with its sources, an attack graph
and a full audit trail.

**Core claim: no fact comes from the language model.** The language model only parses the
user's text and words the answer. Every finding, rule, score and mitigation comes from the
knowledge base and the inference engine, and a deterministic checker tests every sentence of
the answer against the engine's facts before it is shown.

## Architecture

```
 Browser (React)  ──>  FastAPI (api/)  ──>  NeSyService (language/service.py)
                                             │
                     parse (model) ──> engine (forward or backward chaining) ──> facts
                                             │
                     cited formatter (model) ──> checker ──> checked sentences
                                             │
                     knowledge base (Neo4j: OWASP Top 10 2021, MITRE ATT&CK subset, NVD CVEs)
```

| Layer | Folder | Phase |
| --- | --- | --- |
| Knowledge base: OWASP Top 10 2021, a MITRE ATT&CK subset and NVD CVEs in Neo4j | `kb/`, `cypher/`, `scripts/` | 1 |
| Inference engine: Experta forward chaining, custom backward chaining, audit trail | `engine/` | 2 |
| Language layer: parser, cited formatter and checker; a local model through Ollama or Gemini | `language/` | 3 |
| Web backend: accounts, chats, streamed answers, admin, run export | `api/` | 4 |
| Web frontend: chat, answer card, attack graph, admin page | `frontend/` | 4 |

The user chooses the model for each message. The system never switches models by itself. The
models measured in Phase 3 are qwen3:4b (local) and gemini-3.5-flash-lite (cloud); the model
menu shows these by default and labels any other model "not evaluated".

## Results in brief

On the 31 held-out scenarios (details in [docs/evaluation-report.md](docs/evaluation-report.md)):

| System | Micro F1 (95% interval) | Exact match | Wrong ID-name pairs | Sentences citing a KB fact |
| --- | --- | --- | --- | --- |
| Hybrid (this system, qwen3:4b) | 0.909 (0.830 to 0.971) | 25 of 31 | 0 | 100% |
| qwen3:4b alone | 0.211 (0.163 to 0.263) | 4 of 31 | 76 | 0% |
| gemini-3.5-flash-lite alone | 0.862 (0.761 to 0.952) | 25 of 31 | 0 | 0% |

The hybrid is far more accurate than the same small model alone (McNemar p < 0.001). It is not
shown to be more accurate than Gemini (p = 1), but every sentence it writes cites a knowledge
base fact, and its conclusions and result hashes are identical over repeated runs.

## Requirements

- Windows (tested), Python **3.9** (Experta fails on 3.10 and later), Node.js 22 or later.
- Neo4j 5 with the project database (Phase 1).
- Ollama with at least one local model, for example `ollama pull qwen3:4b`.
- Optional: a Gemini API key (free tier, 20 requests a day).

## Setup

```powershell
py -3.9 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt -r requirements-api.txt
copy .env.example .env            # then fill in the values marked <...>
python -m scripts.check_env       # checks Neo4j and the settings

cd frontend
npm install
```

Use `127.0.0.1`, not `localhost`, in `.env` for Neo4j and Ollama: on Windows `localhost` tries
IPv6 first, which makes the Neo4j health check fail and slows every Ollama call.

## Running the system

Two terminals, from the project root:

```powershell
# 1. Backend (http://127.0.0.1:8000, API docs at /docs in development)
.venv\Scripts\activate
uvicorn api.main:app --reload --reload-dir api --reload-dir engine --reload-dir language --port 8000

# 2. Frontend (http://127.0.0.1:5173)
cd frontend
npm run dev                       # or: npm run dev:lan, to open it from a phone on the same network
```

The first account that signs up becomes the administrator. Gemini is available to
administrators and to users an administrator approves (admin page, Users, Gemini column),
because the daily quota is shared. Everyone can use the local model.

Health of every part (service, database, Neo4j, Ollama, Gemini): http://127.0.0.1:8000/api/health

To try the interface without Neo4j or models, set `SERVICE_BACKEND=mock` in `.env`.

## Tests

| Command | What it runs |
| --- | --- |
| `python -m pytest tests -q` | Backend, engine, language and evaluation tests (922). Never calls Gemini or Ollama |
| `python -m pytest tests -q --cov=api --cov-report=term-missing` | The same, with coverage of `api/` (99%) |
| `cd frontend; npm run check` | Type check and frontend unit tests (239) |
| `cd frontend; npm run lint` | oxlint |
| `cd frontend; npm run e2e` | Browser tests in Chromium (22): user journeys, WCAG 2.1 AA audit, keyboard, Content Security Policy. Starts its own servers on ports 8011, 5174 and 5175 |
| `python -m scripts.export_api_fixtures` | Regenerates the API contract fixtures after a backend change (then `npm test`) |

Run the Python commands from the project root: some tests read files by relative path.

## Evaluation tools

| Command | Purpose |
| --- | --- |
| `python -m scripts.run_eval` | Phase 2: the 40-scenario engine evaluation (T1 and T2) |
| `python -m scripts.check_parser` | Phase 3: parser accuracy |
| `python -m scripts.check_cited` | Phase 3: cited formatter and checker (acceptance, coverage) |
| `python -m scripts.check_describe` | Phase 3: intent and describe topic accuracy |
| `python -m scripts.replay_checker` | Replays the current checker over every stored Phase 3 run (no model calls) |
| `python -m scripts.formal_eval score --name main` | Formal evaluation: scores the stored run (no model calls). See `docs/evaluation-report.md` |
| `python -m scripts.export_runs` | Exports every answer for evaluation (`data/exports/`, CSV and JSON; filters `--mode --intent --status --since --until`) |
| `python -m scripts.run_backward A03 T1190` | Proves goals with backward chaining |
| `python -m scripts.refresh_cves --dry-run` | Previews a CVE refresh from the NVD API |

The admin page also offers the run export as a download. `data/exports/` is git-ignored
because it holds users' questions.

## Folder structure

```
nesy-engine/
├── api/         FastAPI backend (Phase 4): auth, chats, messages (SSE), models, admin, security
├── cypher/      Rule creation scripts for Neo4j Browser (Phase 1)
├── data/        Scenarios, synonyms and stored evaluation results (see data/README.md)
├── docs/        Phase 4 report, formal evaluation report, development log
├── engine/      Normaliser, forward and backward chaining, severity, CVE lookup, pipeline (Phase 2)
├── evaluation/  Formal evaluation: design, runner, scoring, blind packet, ratings, analysis
├── frontend/    React frontend (Phase 4); e2e/ holds the browser tests
├── kb/          Neo4j connection and knowledge snapshot loader
├── language/    Parser, cited formatter, checker, model providers, NeSyService (Phase 3)
├── schema/      JSON Schemas for the output contract
├── scripts/     Command-line tools
└── tests/       pytest tests
```

## Design guarantees

1. **Determinism.** Unique salience per detection rule and lexical conflict resolution. The same
   input and the same knowledge base always give the same `result_hash`.
2. **Traceability.** Every rule firing is logged with its level, matched facts, knowledge base
   relationship and a template sentence. The interface shows it as the audit trail.
3. **Grounded wording.** The model sees only numbered facts. Each sentence must cite facts and is
   checked against them (IDs, numbers, severity and confidence words, technical terms and, from
   checker 1.6, that a name written beside an ID belongs to that ID). A rejected sentence is
   dropped and the engine's own sentence states the fact.
4. **Separation.** CVEs are supporting evidence only. The full response of every answer is kept
   unchanged in the `runs` table for evaluation; the browser receives a compact view of it.

## Security

The web application was reviewed against the OWASP Top 10:2021 (Task 4.20): Argon2id
passwords, an httpOnly SameSite=Lax session cookie that logout revokes, login throttling, a
request size limit, security headers, origin and host checks and a Content Security Policy for
the built frontend. In production set `ENVIRONMENT=production`, `COOKIE_SECURE=true` (HTTPS),
`ALLOWED_HOSTS` and a real `JWT_SECRET`; the server refuses to start otherwise. The main
remaining risk is Python 3.9, which no longer receives security fixes (see the Phase 4 report).

## Documentation

| Document | Content |
| --- | --- |
| [docs/evaluation-report.md](docs/evaluation-report.md) | The formal evaluation: hybrid against qwen3:4b and Gemini alone, with significance tests, error analysis and human ratings |
| [docs/phase4-report.md](docs/phase4-report.md) | The web application: what was built, deviations from the plan, testing, security and limitations |
| [docs/development-log.md](docs/development-log.md) | The record of every Phase 4 task: design choices, bugs found and test results |
| [data/README.md](data/README.md) | What each scenario set and result file is |
| [frontend/README.md](frontend/README.md) | The frontend in more detail |

## Using the engine from Python

```python
from engine.pipeline import Pipeline, to_llm_payload

pipeline = Pipeline.from_neo4j()                  # load once at startup
result = pipeline.analyse(["unsanitised input"])  # full audit record
payload = to_llm_payload(result)                  # the only input for the formatter

from language.service import NeSyService
service = NeSyService.from_neo4j()
answer = service.ask("My login page has no rate limiting", mode="slm")
```
