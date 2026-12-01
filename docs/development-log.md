# Development log

The task-by-task record of Phase 4 (the web application) and of the formal evaluation, written
as each task was finished. Each entry states what was built, the design choices, the bugs found
and the test results. Dates are 2026.

The summary for the dissertation is in [phase4-report.md](phase4-report.md); the formal
evaluation is in [evaluation-report.md](evaluation-report.md).

## Contents

- [Phase 4 backend overview (Tasks 4.1 to 4.10)](#phase-4-backend-overview-tasks-41-to-410)
- [Task 4.7 sources builder](#task-47-sources-builder)
- [Task 4.8 quota and errors](#task-48-quota-and-errors)
- [Task 4.9 run export](#task-49-run-export)
- [Task 4.10 backend tests](#task-410-backend-tests)
- [Task 4.10a answer view](#task-410a-answer-view)
- [Task 4.11 frontend setup and typed API client](#task-411-frontend-setup-and-typed-api-client)
- [Task 4.12 login and register pages](#task-412-login-and-register-pages)
- [Task 4.13 app shell](#task-413-app-shell)
- [Tasks 4.14 chat view and 4.15 answer card](#tasks-414-chat-view-and-415-answer-card)
- [Task 4.16 backend: choosing the model per message](#task-416-backend-choosing-the-model-per-message)
- [Task 4.16 frontend: the model menu](#task-416-frontend-the-model-menu)
- [Task 4.17 attack graph](#task-417-attack-graph)
- [Task 4.18 admin page](#task-418-admin-page)
- [Task 4.19 responsive design and accessibility](#task-419-responsive-design-and-accessibility)
- [Task 4.19a interface redesign](#task-419a-interface-redesign)
- [Task 4.19b interface refinements](#task-419b-interface-refinements)
- [Task 4.19c answer header, out-of-scope card and profile name](#task-419c-answer-header-out-of-scope-card-and-profile-name)
- [Checker 1.6 defect fix](#checker-16-defect-fix)
- [Task 4.19d model menu limited to the evaluated models](#task-419d-model-menu-limited-to-the-evaluated-models)
- [Decisions after the checker 1.6 fix (2026-11-08)](#decisions-after-the-checker-16-fix-2026-11-08)
- [Task 4.20 security review](#task-420-security-review)
- [Phone access on the local network (before Task 4.21)](#phone-access-on-the-local-network-before-task-421)
- [Task 4.21 Playwright end-to-end tests](#task-421-playwright-end-to-end-tests)
- [Task 4.22 README and Phase 4 write-up](#task-422-readme-and-phase-4-write-up)
- [Navy, cream and coral theme (after Phase 4)](#navy-cream-and-coral-theme-after-phase-4)
- [Phase 4 plan and status](#phase-4-plan-and-status)
- [Formal evaluation (Gantt row 14, objective O3)](#formal-evaluation-gantt-row-14-objective-o3)

## Phase 4 backend overview (Tasks 4.1 to 4.10)

| Task | What | Files |
| --- | --- | --- |
| 4.1 | App skeleton, settings, health checks with hard time limits, request IDs, CORS | `api/main.py`, `api/config.py`, `api/routers/health.py`, `api/service_factory.py` |
| 4.2 | SQLite via SQLAlchemy: users, conversations, messages, runs | `api/db.py`, `api/models.py` |
| 4.3 | Register, login, logout, me. Argon2id, JWT in httpOnly SameSite=Lax cookie, login throttling. First user is admin | `api/security.py`, `api/routers/auth.py`, `api/deps.py` |
| 4.4 | Chat history: list, search, page, create, open, rename, pin, delete. Other users' chats return 404 | `api/routers/conversations.py` |
| 4.5 | Send a message: SSE stream of `message`, `stage`, `done`, `error`. Stages come from wrapping the router (`api/stages.py`), not timers. Worker thread saves the run and answer even if the browser disconnects | `api/routers/messages.py`, `api/stages.py` |
| 4.6 | Follow-ups: chat stores canonical KB indicators; assess and verify reason over context plus new indicators; describe and out_of_scope ignore it. `DELETE /api/conversations/{id}/context` clears it | `language/service.py`, `api/routers/messages.py` |
| 4.7 | Sources builder: KB IDs in the answer's facts become source cards with official links, sent as `sources` in the `done` event | `api/sources.py`, `api/routers/messages.py`, `api/service_factory.py`, `tests/test_api_sources.py` |
| 4.8 | Quota and errors: `GET /api/models` (status and Gemini quota), usage lock and Gemini stage lock, one error body `{detail, code, request_id}` for every error | `api/quota.py`, `api/routers/models.py`, `api/errors.py`, `api/main.py`, `api/service_factory.py`, `api/routers/messages.py`, `tests/test_api_quota.py` |
| 4.9 | Run export for evaluation: CSV (one row per run) and JSON (summary plus full `AskResponse`), admin endpoint and command line script | `api/run_export.py`, `api/routers/admin.py`, `scripts/export_runs.py`, `tests/test_api_export.py` |
| 4.10 | Backend tests: route registry, full user journey with the mock service, startup wiring, health checks, stream and auth failure paths. `api/` line coverage 94% to 99% | `tests/test_api_backend.py`, `requirements-api.txt` |
| 4.10a | Answer view (before Stage B): compact, versioned answer for the browser with the D3 graph; sent in `done` and when a chat is reopened; full response stays in `runs`. Also fixed the 4.7 tactic table | `api/answer_view.py`, `api/graph.py`, `api/sources.py`, `api/schemas.py`, `api/routers/messages.py`, `api/routers/conversations.py`, `api/main.py`, `tests/test_api_answer_view.py` |

Design decisions to keep:
- `runs` stores the full, unchanged `AskResponse` for evaluation (Gantt row 14). Deleting a
  chat deletes its messages but keeps its runs.
- Stages are streamed, not words, because the formatter checks every sentence before it is shown.
- Anyone can register. The first account becomes admin.
- An answer can only add to the follow-up context, never remove from it.
- Sources (4.7) are derived from the stored response, not stored themselves. The run stays
  the unchanged `AskResponse`, and the cards can be rebuilt from it at any time.
- The browser never receives the full `AskResponse`. It receives the answer view
  (`message.view`), rebuilt from the stored run. The full response is only in `runs` and the
  admin export.

## Task 4.7 sources builder

What was built:
- `api/sources.py`, `build_sources(response)`. Pure function, no Neo4j, no model.
- The `done` SSE event now has `sources`: a list of cards
  `{id, kind, title, publisher, url, cited, facts, sentences}`.
- `MockService` now returns two real-shaped facts (F1 cited, F2 not cited), so the mock
  backend produces source cards too.

Design choices:
- IDs come only from `explanation.facts[].values` (`ids`, `techniques`, `cwes`, `cves`,
  `goals`) and MITRE mitigation IDs (`M1xxx`) in a fact's text. Never from the model's wording.
- Kinds and links: OWASP A01 to A10 (owasp.org/Top10, 2021 page names), technique and
  sub-technique (attack.mitre.org/techniques/T1110/004/), tactic slug to TA ID
  (attack.mitre.org/tactics/TA0001/, fixed table of 14 Enterprise tactics), mitigation
  (attack.mitre.org/mitigations/), CWE (cwe.mitre.org), CVE (nvd.nist.gov).
- Every ID must fully match a strict pattern before a URL is built, so free text, rule IDs
  and indicators never become links.
- `cited` is True when a sentence cites a fact that carries the ID. Uncited facts still give
  cards (`cited: false`). Cited cards come first, in reading order; uncited ones follow by kind.
- `sentences` are 1-based sentence numbers, for footnote markers and the sentence highlight.
- Detection rules (A03-R4) get no card: they are internal and the audit trail shows them.
- Titles come from the same response (engine result `id`/`goal` plus `name`, describe
  `pairs`). If no name is found, the title is the ID.

Bug found during testing: backward proof nodes use `goal`, not `id`, so verify answers lost
technique names. Fixed in the name lookup; covered by
`test_verify_tactic_goal_links_to_the_tactic_page`.

Results:
- Test suite: 578 passed (36 new in `tests/test_api_sources.py`). Tests use facts from the real
  Phase 3 builders (`build_facts`, `build_verify_facts`, `build_describe_facts`).
- Real saved run ("My login page accepts unsanitised input and has no rate limiting", qwen3:4b):
  17 cards, 2 cited (A03, A07), about 3.7 KB of JSON. The SLM did not cite the optional attack
  path or CVE facts, so the 9 techniques and 6 CVEs are uncited cards. This supports keeping
  uncited cards.

Decision (user, after 4.7): reopened chats do not get `sources` yet, because
`GET /api/conversations/{id}` returns messages without their run. Chosen option: solve it
together with the lighter browser response in Stage B (see the Stage B notes), so the
response format for the browser is designed once. No `GET /api/runs/{id}` endpoint for now.

## Task 4.8 quota and errors

What was built:
- `GET /api/models` (signed in): per model `{mode, label, model, available, detail, quota}`,
  plus `default` and `backend`. Gemini `quota` is `{used, remaining, limit, resets_at}`.
- The `done` SSE event now also has `quota` (Gemini quota after the answer, `null` with the mock).
- `api/quota.py`: `guard_service()` runs at startup before `instrument()`. It adds a usage
  lock and a Gemini stage lock (`GuardedRouter`). Nothing in `language/` was changed.
- `api/errors.py`: every error body is `{detail, code, request_id}`. Validation errors also have
  `errors: [{field, message}]` and a readable `detail` such as `password: String should have at
  least 8 characters`. A crash gives 500 `internal_error` with a general sentence; the exception
  goes only to the server log. The SSE `error` event has `code: "answer_failed"`.
- App version is now 0.4.8.

Design choices:
- One quota counter only: `GeminiProvider.remaining_requests()` and `used_today()`.
- `available` uses `Router.check_available(mode, PARSE_COST)`, the router's own rule, so the
  menu and the router never disagree. The endpoint reports status; it never picks a model.
- SLM status also checks that Ollama is reachable and that the model (qwen3:4b) is pulled,
  with the same hard time limit as the health check.
- Usage lock: wraps `_count_request()` and `used_today()` on the provider instance (RLock).
  Fixes the lost-update race and also stops a reader seeing a half-written usage file.
- Stage lock: one Gemini parse or explain at a time. It makes "check quota, then spend it"
  atomic and protects `_pace()`. SLM requests are not locked. Trade-off: Gemini users queue,
  which is acceptable at 20 requests per day. The stage label is shown while a request waits.
- Locks work inside one server process. Several uvicorn workers would need a file lock.
- Error `code` values: `bad_request`, `not_signed_in`, `forbidden`, `not_found`,
  `method_not_allowed`, `conflict`, `too_large`, `validation_error`, `too_many_requests`,
  `internal_error`, `service_unavailable`. `detail` stays a string, so earlier tests still pass.

Bugs found: none in new code. The two races were shown before fixing them:
- `test_without_the_lock_concurrent_requests_are_undercounted`: 10 concurrent counts are
  recorded as fewer than 10 without the lock; exactly 10 with it.
- `test_without_the_stage_lock_two_users_overspend_the_quota`: with 3 requests left, two
  concurrent users are both served (quota goes below zero) without the lock; with it, one is
  served and the other is refused.

Results:
- Test suite: 603 passed (25 new in `tests/test_api_quota.py`). The quota tests passed 10 out of
  10 repeated runs (they use threads, so they were checked for flakiness).
- Live read of the real counter (no quota spent): `gemini-2.5-flash-lite`, used 0, remaining 20,
  limit 20, resets at 2026-11-06T00:00:00-08:00 (4 pm Malaysia time).

## Task 4.9 run export

What was built:
- `api/run_export.py`: `summarise(run)` makes one flat row per run; `to_csv()` and
  `to_json_doc()` write the two formats; `select_runs()` applies the filters.
- `GET /api/admin/runs/export?format=csv|json&mode=&intent=&status=&since=&until=` (admin only),
  sent as a download with `Content-Disposition: attachment` and an `X-Run-Count` header.
- `python -m scripts.export_runs`: the same export without the server running.
- `data/exports/` added to `.gitignore`. App version is now 0.4.9.

CSV columns (in order): run_id, created_at (UTC, Z), user_id, request_id, mode, status, intent,
query, goal, topic, indicators, context_carried, unmatched, findings, detection_rules,
severity_level, composite_score, proven, result_hash, kb_fingerprint, parse_model, format_used,
format_model, format_cached, explanation_source, explanation_error, sentences, the 14 formatter
metrics (facts, required_facts, model_sentences, accepted_sentences, rejected_sentences,
acceptance_rate, model_coverage, final_coverage, repaired_facts, over_citation_rate,
completed_citations, corrected_values, model_words, retried), parse_ms, engine_ms, explain_ms,
total_ms, v_schema, v_parser_prompts, v_cite_prompt, v_describe_prompt, v_checker, sources,
cited_sources, message. Lists are joined with "; ".

JSON layout: `{exported_at, count, filters, columns, runs: [{summary, response}]}`, where
`summary` is the CSV row and `response` is the stored `AskResponse`, unchanged.

Design choices:
- One module for the endpoint and the script, so both give the same output.
- Admin only, because runs hold every user's questions. Rows carry `user_id`, never email or name.
- `indicators` are the canonical KB indicators the engine used (follow-up context included),
  not the raw parser output, so they match the engine's reasoning.
- `detection_rules`: assess uses each finding's `detected_by`; verify uses the satisfied rules.
  Chaining, mitigation and severity rules (CHAIN-TECH, MIT-OWASP, SEV-AGG) are not listed.
- `sources` and `cited_sources` come from the 4.7 builder, so the citation evidence is countable.
- CSV injection: text cells starting with `= + - @`, tab or carriage return get a leading
  apostrophe, in the CSV only. The JSON keeps the exact text.
- CSV is UTF-8 with a BOM, so Excel shows the characters correctly. Rows are oldest first.
- `since` is inclusive and `until` exclusive; a date without a zone is read as UTC.

Bug found during testing: the script used `Path.write_text(newline="")`, which exists only from
Python 3.10, so it failed on the 3.9 venv. Replaced with `open(..., newline="")`. Covered by
`test_script_writes_csv_and_json`.

Results:
- Test suite: 623 passed (20 new in `tests/test_api_export.py`).
- Export of the real database (1 run, written to a temporary folder): findings A03; A07, rules
  A03-R4; A07-R3, HIGH 8.5, qwen3:4b for parse and format, 13 sentences, acceptance_rate 1.0,
  final_coverage 1.0, total 30413 ms, checker check-1.5, 17 sources with 2 cited. These match
  the values recorded in Task 4.7.

## Task 4.10 backend tests

Method: measured first, then filled gaps. `pytest-cov` was installed into the venv and added
to `requirements-api.txt` (tests only). Before 4.10 every one of the 14 routes already had
tests; coverage of `api/` was 94% (1212 statements, 71 missed). The misses were failure paths.

What was added (`tests/test_api_backend.py`, 24 tests):
- Route registry: `TESTED_ROUTES` must equal the app's API routes. A new endpoint fails this
  test until it is listed (and tested). The OpenAPI schema must also build and list every route.
- One full user journey through every endpoint with `SERVICE_BACKEND=mock`: register, me,
  health, models, create, send (SSE), search, open, pin, rename, clear context, export,
  delete (runs kept), logout.
- Startup wiring: the real build path (`NeSyService.from_neo4j` stubbed) applies
  `GuardedRouter` (4.8) inside `InstrumentedRouter` (4.5); a Neo4j failure gives
  `(None, "RuntimeError: ...")` and the app still starts; shutdown closes the Neo4j driver.
- Health: Neo4j, Ollama and database checks (libraries stubbed, success and failure), Gemini
  key check, a crashing check is reported not raised, the neo4j backend runs all five checks.
- Message stream: database failure while saving gives an `error` event with no internal text;
  a quota read failure still gives `done`; keep-alive pings on a quiet stream; a late result
  never overwrites a finished future.
- Auth: the duplicate sign-up race returns 409 `conflict` (another session inserts the same
  email after the duplicate check); login rehashes an old password hash.
- `/api/models` with a real `Router`, an LLM without a quota, a bad mode reaching the router's
  own error, and the guard leaving `MockService` alone.

Bugs found: none. All new tests passed on the first run, which confirms the failure paths
written in 4.1 to 4.9 behave as designed.

Results:
- Test suite: 647 passed (24 new). Coverage of `api/`: 99% (7 statements missed).
- Timing-based tests (`test_api_backend.py`, `test_api_quota.py`, `test_api_messages.py`, 74 tests)
  passed in 5 out of 5 repeated runs.
- Not covered, by choice (defensive branches that cannot be reached in normal use):
  `api/quota.py` 112-113 (Gemini module import fails), `api/routers/messages.py` 214 (a stage
  arrives in the instant after the answer finishes), `api/sources.py` 114, 125, 155, 200
  (URL builder guards behind the strict ID patterns).

## Task 4.10a answer view

Decision (user, after 4.10): build a compact answer view as a small backend step before
Stage B. Keep the full response in `runs`. The view must include what the D3 graph needs.

What was built:
- `api/answer_view.py`, `build_view(response, run_id)`, version `view-1.0`. Sections: status,
  intent, mode, query, message, goal, topic; `answer` (text, source, sentences with their fact
  IDs and the rule IDs behind them, metrics); `facts` (id, kind, finding, required, rules);
  `severity`; `findings` (with OWASP mitigations and CVEs); `techniques` (with MITRE
  mitigations); `attack_chains`; `verdict` (verify); `lookup` (describe); `parameters`
  (canonical indicators, unmatched, normaliser report, parser trace); `context`; `sources`
  (4.7); `graph`; `audit` (result hash, KB fingerprint, rule path, rules fired with counts, the
  full engine trace, route, timings, versions).
- Left out (still in `runs`): the formatter's per-sentence checks and raw model output, the
  checker's fact values, the engine's text copy of the trace, the parser's raw outputs.
- `api/graph.py`, `build_graph(engine)`: `{kind, layers, nodes, edges, root}`.
  - Forward: indicator, rule, vulnerability, technique, tactic. Edges `triggers` (from the
    trace's DETECTION steps, or `detected_by` and `matched_indicators` when there is no trace),
    `detects`, `exploited_by`, `serves`, and `next` along each attack chain (with `chain`).
  - Backward: the proof tree from the goal down to indicators, with status proven or
    not_proven, satisfied or unsatisfied (with progress) and present or missing.
  - Lookup: the KB entry and its direct links (`maps_to` for a CWE, `subtechnique_of`,
    `leads_to` where the KB links a category and a tactic without naming the technique).
  - Nodes: id, kind, ref, label, layer, order, and status, url, severity, score, progress when
    set. Tactics are ordered by the engine's `KILL_CHAIN`. Order is dense inside each layer.
- Delivery: the view is on the assistant message (`message.view`), in the `done` event and in
  `GET /api/conversations/{id}` and `DELETE .../context`. The `done` event no longer has
  `response` or a separate `sources`. User messages and failed answers have `view: null`.
- `GZipMiddleware` (minimum 1 KB) compresses JSON responses. Starlette 0.49 never compresses
  `text/event-stream`, so stages are not delayed (tested). App version 0.4.10.

Design choices:
- Derived, never stored: the view is rebuilt from the run, like the sources.
- The graph states only links the engine produced; no edge is inferred by the API.
- One place for answers in the client (`message.view`), for live and reopened chats alike.

Bug found (Task 4.7): the KB uses the current ATT&CK tactics `stealth` and
`defense-impairment`, which were missing from the tactic table, so they silently got no source
card. Checked against https://attack.mitre.org/tactics/enterprise/ (15 tactics): TA0005 is now
Stealth and TA0112 is Defense Impairment. Fixed in `api/sources.py`; the old `defense-evasion`
slug still links to TA0005. New test: every slug in the engine's `KILL_CHAIN` must have a link.

Size (real saved run): full response 34.9 KB; view 33.6 KB raw, 6.1 KB compressed. The view is
not much smaller raw, because it keeps the full audit trace (7.7 KB) and the graph (7.0 KB),
which the interface needs. The gains are the stable typed shape, reopened chats and the graph.
Compression makes reopened chats about 5 times smaller. The single `done` event is not
compressed, which is acceptable for one answer.

Results:
- Test suite: 681 passed (31 new in `tests/test_api_answer_view.py`; 4 earlier tests updated to
  the new `done` shape). Coverage of `api/`: 99%.
- The view tests use REAL engine output: `infer()`, `prove()` and `describe.lookup()` on the
  fake KB from `tests/test_loader.py`. The graph is checked edge by edge against the engine
  result (triggers against the trace, detects against `detected_by`, and so on).
- Real saved run: 23 nodes (2 indicators, 2 rules, 2 vulnerabilities, 9 techniques, 8 tactics),
  34 edges (14 serves, 9 exploited_by, 7 next, 2 triggers, 2 detects).

## Task 4.11 frontend setup and typed API client

What was built:
- `frontend/`: Vite 8, React 19.3, TypeScript 7 (strict, `noUncheckedIndexedAccess`),
  Tailwind CSS 4.3, shadcn/ui 4.23 (Radix base, Nova preset, neutral, CSS variables, Lucide,
  Geist), TanStack Query 5, React Router 8, D3 7.9, zod 4.6, Vitest 5, oxlint.
- Dev proxy: `/api` goes to `http://127.0.0.1:8000` (`NESY_API` overrides). Same origin for
  the browser, so the httpOnly SameSite=Lax cookie works with no CORS; SSE passes through.
- `src/api/`: `schemas.ts` (contract as zod schemas, types inferred), `http.ts` (request
  helper, every reply schema-checked), `errors.ts` (`ApiError` with status, code, requestId,
  field errors, Retry-After), `sse.ts` (POST stream reader: CRLF, comments, multi-line data,
  chunk boundaries), `client.ts` (`api.*` for all 14 routes; `messages.send` with
  `onMessage` and `onStage`, returns done or error), `queries.ts` (query client and keys).
- `scripts/export_api_fixtures.py`: real responses into `frontend/src/api/fixtures/` (10 files).
  Made by the REAL NeSyService, Pipeline, Normaliser, backward chaining, `to_llm_payload`,
  Router and cited formatter on the fake KB, through the real FastAPI app. Only the model is
  scripted (`EchoModel`: a parse reply, then it cites every fact with the fact's own text).
- `src/pages/SetupStatus.tsx`: a placeholder page that shows backend health through the proxy.

Design choices:
- zod as the single source of truth: one schema gives the runtime check and the TypeScript
  type, so they cannot disagree. Plain types cannot check JSON (a fixture's `"kind":
  "forward"` is only a `string` to TypeScript, and types vanish at runtime).
- Exact contract test: `z.object()` drops unknown keys, so `parse(fixture)` deep-equals the
  fixture only if no field is missing, extra or mistyped at any depth.
- Two sides of the contract: `tests/test_frontend_contract.py` (pytest) regenerates the
  fixtures and compares shapes with the committed files; `contract.test.ts` (Vitest) checks
  the schemas against them. A backend change fails pytest; a schema mistake fails Vitest.
- Errors: every failure is an `ApiError`. A 502/503/504 from the dev proxy (FastAPI down) is
  `network_error`. A reply that breaks the contract is `bad_response` and is logged.
- Retries: only network errors and 5xx, at most twice; mutations never retry (no double send).
- Unknown SSE events are ignored, so the server can add events safely. Aborting only stops
  listening; the server still saves the answer.
- `shadcn` moved to devDependencies: the browser needs only its CSS, inlined at build.
  `npm audit --omit=dev`: 0 vulnerabilities. The 6 findings in `npm audit` are in the shadcn
  CLI's own tools (ts-morph, minimatch), which never reach the browser.
- The `cn` package was checked before keeping it: it is shadcn's own (github.com/shadcn-ui/cn).

Bugs found: none in shipped code. A test helper's fetch stub had no parameters, so TypeScript
saw its recorded calls as empty (fixed). The contract test was proven to fail: removing the
optional `progress` field from `GraphNode` failed the verify view, as expected.

Results:
- Frontend: 40 tests passed (2 files), `tsc -b` clean, oxlint clean except one warning in the
  generated shadcn `button.tsx` (their pattern, left as is). Build: 151 KB JS gzipped.
- Backend: 693 passed (12 new in `tests/test_frontend_contract.py`).
- Fixtures cover all four intents through the real service: assess (11 sentences, graph 12
  nodes, 8 sources, 3 CVEs), verify (proven through follow-up context), describe, out_of_scope.
  Checker acceptance 1.0 on every answer.
- Live check through the Vite proxy (mock backend on port 8010 with a temporary database,
  because port 8000 was in use): health, register 201 with an httpOnly cookie, me as admin,
  models, new chat, streamed message (message, 3 stages, done), gzipped JSON, SPA route
  fallback, admin CSV export. Not yet shown: that events arrive live (the mock answers at
  once). Check with the real model in 4.14.

## Task 4.12 login and register pages

What was built (`frontend/src/`):
- `auth/hooks.ts`: `useMe()` (GET /api/auth/me: a user, `null` for 401, or an error when the
  server cannot be asked), `useLogin`, `useRegister`, `useLogout`.
- `auth/guards.tsx`: `RequireAuth` (signed out: `/login?next=<page>`; server down: a retry
  panel, not the login page) and `GuestOnly` (signed in: go to `next` or home).
- `auth/validation.ts`: the backend's rules (api/schemas.py): email pattern and 254 limit,
  password 8 to 128 with a letter and a number, display name 1 to 80, plus confirm password.
  Login only checks that both fields are filled.
- `auth/next.ts`: `safeNext()` accepts only internal paths (no `//`, `\`, scheme, or the
  auth pages); `loginPath()` builds `/login?next=...`.
- `auth/form-errors.ts`: 422 field errors under their fields, 409 under email, 429 and others
  as one form message; `auth/use-wait.ts` counts down Retry-After.
- `components/form-field.tsx`: label, hint and error with `aria-invalid` and
  `aria-describedby`; password fields have a show/hide button (`aria-pressed`).
- `pages/auth/LoginPage.tsx`, `RegisterPage.tsx`, `AuthLayout.tsx`; `pages/HomePlaceholder.tsx`
  (signed-in page with sign-out, replaced in 4.13). Routes in `App.tsx` (`routes` exported).
- `api/queries.ts`: a 401 on any query or mutation (except `me`) sets `me` to `null`, so an
  expired session returns to login and then back to the same page.
- shadcn components added: card, input, label, alert. Test tools: jsdom, Testing Library.

Design choices:
- The session cookie is httpOnly, so the page never reads it; `me` is the only signal.
- A network failure is not "signed out": showing the login page would mislead the user.
- Sign-out clears the whole query cache and goes to plain `/login` (no `next`), so the next
  person on the same browser sees nothing of the previous user.
- Login gives one message for wrong email or password (the backend also does), and shows no
  password rules, which would only help an attacker.
- Validation on submit, errors cleared on edit, focus moved to the first invalid field.
- Emails are trimmed and lowercased and names collapsed, as the server does, before sending.
- The register page does not say that the first account becomes admin.

Bugs found: none in shipped code. One test failed because the fake backend answered 404 for
`/api/conversations` instead of 401 when signed out; the fake was corrected to behave like
FastAPI, and the expired-session test then passed.

Results:
- Frontend: 85 tests passed (45 new: 31 rules and redirect tests, 19 page tests in jsdom with
  the real routes, query client and API client), 3 out of 3 repeated runs. `tsc -b` clean,
  oxlint clean outside the generated `components/ui`. Build 158 KB JS gzipped.
- Backend unchanged (no backend file edited in 4.12).
- Not yet checked: the pages in a real browser (layout and contrast). Check by eye now;
  automated browser tests are 4.21 (Playwright).

## Task 4.13 app shell

What was built (`frontend/src/`):
- `shell/AppShell.tsx`: shadcn `Sidebar` plus the page, a sticky header (sidebar toggle, page
  title; the model selector goes here in 4.16) and a "Skip to content" link. On screens under
  768 px the sidebar is a drawer. Ctrl+B (Cmd+B) toggles it.
- `shell/AppSidebar.tsx`: brand, New chat, search, history with headings, "Show more chats",
  account menu. `shell/ChatItem.tsx`: one chat with an options menu (Rename, Pin or Unpin,
  Delete). `chats/ChatDialogs.tsx`: rename dialog (1 to 120 characters, as the backend) and a
  delete confirmation. `shell/UserMenu.tsx`: role, theme (Light, Dark, System), "Export runs
  (CSV)" for admins, Sign out.
- `chats/hooks.ts`: `useChatList(q)` (infinite query, limit 30 and offset, duplicates removed),
  rename, pin and delete mutations (every list query refreshed afterwards).
  `chats/group.ts`: headings Pinned, Today, Yesterday, Previous 7 days, Previous 30 days, Older
  by local calendar day. `hooks/use-debounced.ts`.
- `theme/`: `ThemeProvider` and `useTheme` (localStorage `nesy-theme`, follows the OS for
  System), plus an inline script in `index.html` that applies the theme before the app loads.
- `shell/page-title.ts`: `usePageTitle()` sets the header title and the tab title.
- Pages: `NewChatPage` ("/", greeting and three example questions), `ChatPage` (/chat/:id,
  placeholder until 4.14, with a not-found state), `NotFoundPage`.
- `AppProviders.tsx`: theme, query client, tooltips and the toaster (sonner), shared by
  `main.tsx` and the tests. `test/fake-backend.ts` and `test/render-app.tsx`: a FastAPI-like
  fake (auth, chat list order and paging, search, rename, pin, delete, 404 for other chats)
  and a renderer with the real routes and providers.
- shadcn components added: sidebar (with sheet, tooltip, separator, skeleton), dropdown-menu,
  dialog, alert-dialog. Package added: sonner.

Design choices:
- The server's order (pinned, then most recent) is kept; the client only adds headings.
- "New chat" does not create a chat. A chat is created when its first message is sent (4.14),
  so the history never fills with empty chats.
- Search waits until typing stops for 300 ms (one request, not one per letter), keeps the old
  list while loading, announces the number of results to screen readers, and clears with Escape.
- The shadcn sidebar wrote its state to a cookie that nothing reads (no server rendering) and
  that would be sent with every API request. Edited to use localStorage (`nesy-sidebar`).
- Dialogs are opened from the menu but rendered outside it, so focus moves into them and back.
  The rename form is mounted per chat (`key`), so its state starts from that chat's title.
- The delete dialog says honestly what is kept: the reasoning records of the answers (question
  and engine result) stay for evaluation. An early draft said "anonymous", which is not true
  (runs keep the user ID and the question); it was corrected before commit.
- The header holds the page title (h1); page bodies use a different heading (h2), so screen
  readers do not hear the same words twice.
- For Task 4.20: the theme script in `index.html` needs a hash in any Content Security Policy.

Bugs found: none in shipped code. Test issues fixed: the 4.12 tests rendered without the new
providers (fixed at the source with `AppProviders`, shared by the app and the tests); jsdom
lacks matchMedia and ResizeObserver (stand-ins in `test/setup.ts`); a test selector also matched
the account menu's email line.

Results:
- Frontend: 116 tests passed (31 new: 19 shell tests in jsdom, 12 unit tests), 3 out of 3
  repeated runs. `tsc -b` clean; oxlint clean outside generated `components/ui` and
  `hooks/use-mobile.ts`. `npm audit --omit=dev`: 0 vulnerabilities.
- Build: 209 KB JS gzipped (158 KB before; Radix menus and dialogs, sonner). Route-level code
  splitting is a candidate for 4.19 or 4.20.
- Backend unchanged.
- Checked by the user in a real browser (2026-11-06, screenshot): dark theme on a desktop
  window. Layout, contrast, grouped history ("Yesterday"), header title, greeting and the
  account footer are correct. Still to check by eye: light theme, the mobile drawer and the
  chat menus. Noted: the example cards look clickable but do nothing yet; in 4.14 a click
  puts the example into the message box.

## Tasks 4.14 chat view and 4.15 answer card

User decision: do 4.14 and 4.15 together, if there is no issue.

What was built, 4.14 (`frontend/src/`):
- `chat/session.ts`: the send store, outside the page components and keyed by chat, so an
  answer keeps streaming when the user opens another chat. Phases: idle, sending, streaming,
  detached (after Stop), error. Every SSE event is written into the query cache (saved user
  message, chat title, stage, answer, follow-up context); the chat list and models are
  refreshed afterwards.
- `chat/Composer.tsx`: Enter sends, Shift+Enter new line (input-method safe), 2000-character
  limit with a counter from 1800, Stop button while answering.
- `chat/MessageList.tsx`: user bubbles, answer cards, the live stage with seconds so far, and
  scroll that follows new content unless the user scrolled up. `chat/ContextBar.tsx`: the
  chat's follow-up context with Clear.
- `pages/NewChatPage.tsx`: the first message creates the chat, seeds the cache, starts the
  stream and opens `/chat/:id`. The example cards now put their text into the message box.
  `pages/ChatPage.tsx`: the chat view (`key` per chat ID).
- Typing effect (`answer/use-reveal.ts`): only for the answer that just arrived, at most about
  2.4 s, skipped for reduced motion, "Show the whole answer" to skip. The text was checked
  before it arrived, so only finished text is revealed; screen readers get it whole at once.

What was built, 4.15 (`frontend/src/answer/`):
- `AnswerCard.tsx`: header (kind of answer, overall severity, who wrote the wording, time),
  "Reasoning over" context chips, the model-fallback note, summary, sources, and tabs:
  Findings, Verdict or Topic (by intent), Parameters, Audit trail.
- `Summary.tsx`: the checked sentences with numbered source markers linking to the list.
- `highlight.tsx`: sentence-to-rule highlight in both directions (a sentence lights up its
  rules; a rule chip lights up the sentences that rest on it), by mouse and keyboard focus.
- `Sources.tsx` (cited, numbered; then "Also used by the engine"), `Findings.tsx` (severity,
  rule chips, evidence, OWASP fixes, attack path with MITRE mitigations, CVEs), `Verdict.tsx`
  (each rule checked, what is still missing), `Lookup.tsx`, `Parameters.tsx` (indicators used,
  how each phrase was matched, not recognised, parser decisions), `Audit.tsx` (rule firings,
  rules fired, models per stage, checker results, timings, hashes, versions).
- `format.ts`: labels and colours, `safeHref` (only https links from data become links).

Design choices:
- The structured sections come from the engine result, never from model wording; the text
  is a summary (the formatter's repeated "can be fixed by" is not parsed).
- Stop only stops listening: the server saves the answer, and the chat checks every 4 s until
  it appears. A message refused before the stream goes back into the message box.
- Text is always rendered as text (no HTML from the answer); external links open in a new tab
  with `rel="noopener noreferrer"`; only https URLs are linked (fixture CVE URLs such as "u1"
  stay plain text).
- Severity is shown as a word and a colour, never colour alone. "Proven" is red; "Not proven"
  is neutral, not green, because it only means the evidence does not prove it.
- Audit level names are copied from the engine (`engine/explanation.py` LEVEL_NAMES).

Bugs found and fixed before commit:
- A failed answer said the same thing twice (the saved error answer and a second alert), and
  saved error answers in the history used `role="alert"`, so reopening a chat would announce
  old errors. Now the saved answer is shown once, as a note.
- Wrong guesses corrected against the source: the audit level names (the engine has four
  levels; level 4 is "Mitigation and severity"); "Not proven" had been coloured green.
- In development, StrictMode runs a state initialiser twice, so reading the refused text with
  a consuming call would lose it. The initialiser now only reads it.

Results:
- Frontend: 143 tests passed (27 new: 12 chat tests against a streaming fake backend that
  sends real fixture views, can pause before "done" and honours Stop; 15 answer card tests on
  the real assess, verify, describe and out-of-scope views), 3 out of 3 repeated runs.
  `tsc -b` clean, oxlint clean outside generated files, `npm audit --omit=dev` 0. Backend
  693 passed. Build 220 KB JS gzipped.
- Live check with the REAL service (Neo4j KB, local Ollama, no Gemini) on port 8010 with a
  temporary database, through the Vite proxy. Events arrived as they happened: message and
  parse at 0.04 s, reason 7.42 s, explain 7.48 s, done 20.21 s (assess: A03 and A07,
  18 sentences, 17 sources, 23 graph nodes, done event 36.7 KB). Checked afterwards that the
  user's real database was not written to.

Observations from the live check, and the user's decisions:
- The live check ran on `llama3.2:3b`, the default in `language/config.py` (`.env` does not set
  `SLM_MODEL`); the user's own server ran qwen3:4b. Decision (user, 2026-11-06): this is NOT
  an issue. The SLM is not fixed: the plan is that the user chooses any local SLM model in the
  interface. Do not set `SLM_MODEL` and do not treat the benchmark winner (qwen3:4b,
  `data/slm_benchmark.json`) as the default. No change made. (Updated by Task 4.19d,
  2026-11-08: the menu now prefers the models evaluated in Phase 3; `SLM_MODEL` is still not
  set.)
- The health check reported Neo4j as failed (timed out after 2 s) while the service worked:
  `NEO4J_URI` uses `localhost`, which tries IPv6 first on Windows. Decision (user): leave it.
  No change made; the service is not affected (the KB is loaded into memory at startup).

## Task 4.16 backend: choosing the model per message

User decision (2026-11-06): one model menu, as in the Claude interface. The user picks Gemini
or any local model pulled in Ollama, per message. The SLM is not fixed and the benchmark winner
is not the default. "Change the backend then."

What was built (no change in `language/`):
- `SendMessage.model` (optional, 1 to 100 characters, Ollama name characters only). Allowed
  only for the local model (mode slm). Gemini always uses the server's `LLM_MODEL`.
- `api/ollama_models.py`: `chat_models()` reads Ollama `/api/tags` and `/api/show` and keeps
  models whose capabilities include "completion" (embedding models are left out; models with
  unknown capabilities are kept). Also reports "thinking". Cached 30 s, 2 s limit per call.
- `api/model_pool.py`: `ServicePool`, one NeSyService per chosen local model, built on first use
  and kept. A variant shares the pipeline (KB, normaliser, engine), backward chaining,
  `to_llm_payload`, the explanation cache and the ONE Gemini provider (one quota counter, the
  4.8 locks); only the Ollama providers differ. Each variant gets `guard_service` and
  `instrument`. No model, or the default model's name, uses the default service as before.
  Created at startup (`app.state.service_pool`); `deps.get_pool`.
- `api/routers/messages.py` `choose_service()`: validates before anything is saved. Model with
  mode llm: 422. Model not pulled: 422 listing the pulled models. Ollama unreachable: 503.
- `GET /api/models`: adds `default_local` and `local_models` (name, family, parameter_size,
  default). The SLM entry is available when Ollama answers and at least one local model can be
  chosen; if the default model is not pulled it says so and points to the others.
- `MockService(model=...)` reports route steps with its model; mock local models are
  `mock-slm` and `mock-slm-large`.
- The model of each answer is already stored per run (`route[].model`; export columns
  `parse_model`, `format_model`). No database change was needed.
- Frontend contract: `Models` gained `default_local` and `local_models` (zod), `SendBody.model`.

Bug found in the live check and fixed:
- qwen3:4b chosen from the menu failed with a parse error after 36 s ("reply was too long and
  was cut off"). qwen3 is a thinking model; with thinking on, the thinking fills the output
  cap. Phase 3 ran it with `SLM_THINK=false` (documented in `language/config.py`), but the
  variant took the global `SLM_THINK`, which was unset. Fix: `think_setting()` sends
  `think=false` to models that report the "thinking" capability (`SLM_THINK` wins if set) and
  sends nothing to other models (they reject "think"). After the fix qwen3:4b answered in 6.1 s.

Results:
- Backend: 718 passed (25 new in `tests/test_api_model_choice.py`). Ollama is replaced at the
  HTTP transport, so the real request and filtering code runs. Two rules were broken on purpose
  to check the tests catch them (embedding filter; a variant with its own Gemini provider): both
  were caught. Coverage of `api/` 99%.
- Frontend: 143 passed. The contract test failed on `models` before the schema update (as
  designed: it detects a backend change) and passed after it.
- Live check (real service, Neo4j KB, local Ollama, temporary database, port 8010, no Gemini
  call): the menu listed llama3.2:3b (default), phi4-mini:latest and qwen3:4b with sizes, and
  Gemini with its quota. An unknown model gave 422 listing the pulled models. qwen3:4b answered
  a verify question in 6.1 s (A03 proven), both stages on qwen3:4b. phi4-mini answered in
  20.1 s, both stages on phi4-mini, but read the verify question as an assessment (a model
  quality difference, which is what the menu lets the user compare). The user's real database
  was not written to (its two runs are the user's own).

## Task 4.16 frontend: the model menu

What was built (`frontend/src/models/`):
- `choice.ts`: a choice is Gemini (`{mode: "llm"}`) or a local model (`{mode: "slm", model}`),
  kept in localStorage `nesy-model` ("llm" or "slm:<name>"). `defaultChoice()` (first visit:
  the server's default mode; for slm the default local model, else the first listed; else
  Gemini), `problemOf()` (why a choice cannot answer now), `resolveChoice()`, `sendFields()`,
  `quotaText()` ("17 of 20 left today, resets 4:00 pm", reset in local time).
- `use-model.ts`: `useModels()` (GET /api/models; refreshed on focus and after every answer)
  and `useActiveModel()` (the choice for the next message and whether it can answer).
- `ModelPicker.tsx`: one menu in the chat header, as in a chatbot. "Cloud": Gemini with its
  server model and quota. "Local (Ollama)": each pulled model with its size and "server
  default". Radix radio items (`menuitemradio`, `aria-checked`). A model that cannot answer now
  shows why and is disabled. A note says the model only reads the question and words the
  answer; every finding comes from the knowledge base.
- `ModelProblem.tsx`: the reason, above the message box, when the choice cannot answer.
- `chat/session.ts` `sendMessage(..., mode, model)`; both pages send the chosen model.
  `Composer` has `blocked`: sending is held but typing still works.

Design choices:
- The system never switches models by itself. With no saved choice, the server's default is
  used. A saved choice that can no longer answer (model removed, Ollama down, Gemini quota used
  up) is kept and shown with a warning; sending waits until the user chooses again.
- Gemini sends `mode: "llm"` with no model name; a local model always sends its name, so the
  server never has to guess.

Bugs found and fixed before commit:
- While the model list loaded, the whole message box was disabled, so text typed in that moment
  was lost and Enter did nothing without feedback. Now only sending is held (`blocked`).
- A shell command turned the backticks in a comment into a command substitution, so a word
  dropped out of a comment in `session.ts`. Repaired.

Results:
- Frontend: 157 tests passed (14 new: 6 rule tests, 8 menu tests against the fake backend,
  which now serves the real `models.json` fixture), 3 out of 3 repeated runs. The
  never-switch rule was broken on purpose (fall back to the default when the saved model is
  gone): both its unit test and its UI test failed, as they should. `tsc -b` and oxlint clean;
  `npm audit --omit=dev` 0. Build 222 KB JS gzipped. Backend unchanged: 718 passed.
- Not yet checked: the menu in a real browser.

## Task 4.17 attack graph

What was built (`frontend/src/graph/`):
- `layout.ts`: `layeredLayout()` (one column per layer that has nodes, left to right; nodes in
  the engine's `order`; columns centred; curved links with `d3-shape`; links inside one column,
  such as `next` between tactics, as arcs on the right) and `forceLayout()` (`d3-force`,
  starting from the layered positions, a pull towards each layer's column, collision, a fixed
  300 steps at once: no animation, the same picture every time). `linePath()` cuts straight
  links at the target's border; `neighbours()`.
- `AttackGraph.tsx`: React draws the SVG; D3 only computes geometry. Layered (default) and
  Force buttons (`aria-pressed`). Column headings. Node colour by kind; dashed and faded for
  things that did not happen (unused, missing, not satisfied, not proven). `next` links
  dashed green. Pointing at or focusing a node fades everything not linked to it. Rule nodes
  share the sentence-to-rule highlight with the summary. Enter, Space or a click selects a node:
  its details, its official page (https only) and its links. "Read the graph as a list" states
  every link in words.
- `describe.ts`: node and link descriptions (also each node's accessible name), for example
  "A03 Injection, OWASP category, detected, Critical severity 9.5" and
  "unsanitised input is a condition of A03-R4".
- `AnswerCard.tsx`: an "Attack graph" tab. The graph is loaded only when the tab is opened
  (`React.lazy`): a separate 11.9 KB file (gzipped) with D3; the main bundle did not grow.
- Dependencies: `d3-force`, `d3-shape` (and their types) are declared directly; the full `d3`
  package and `@types/d3` were removed as unused.

Design choices:
- Built only from `view.graph` (api/graph.py): no node or link is added or inferred.
- Fixed size with horizontal scroll, not a scaled-down picture, so labels stay readable. The
  real saved run (23 nodes) is about 1216 by 578 px.
- Every node is a keyboard-focusable button with a full description, and the list view gives
  the same information without the picture.

Bugs found: none. Two rules were broken on purpose to check the tests: no dashed style for
things that did not happen (the proof test failed), and reversed column order (both layout
tests failed).

Results:
- Frontend: 173 tests passed (16 new, on the real forward, backward and lookup graphs from the
  backend fixtures), 3 out of 3 repeated runs. `tsc -b` and oxlint clean;
  `npm audit --omit=dev` 0. Backend unchanged.
- Not yet checked: the graph in a real browser (layout, colours in both themes, scrolling).

## Task 4.18 admin page

Scope (CLAUDE.md said only "admin page"; chosen to match the backend and the evaluation):
Overview (system health, models and quota, run statistics), Users (accounts), Export (4.9).

Backend (new, admin only; 403 for others, 401 when signed out):
- `GET /api/admin/stats?since=&until=` (`api/admin_stats.py`): runs by mode, intent, status,
  model and wording source; answer time (mean, median, 90th percentile, nearest-rank, over
  answered runs); checker (answers with metrics, mean acceptance rate, mean final coverage,
  answers repaired by the engine); users (total, active, active admins); chats. Computed from
  the same `run_export.summarise()` rows as the CSV, so both always count the same way.
- `GET /api/admin/users?q=&limit=&offset=`: accounts with chat and run counts (never the
  password hash); search on email or name (`%` and `_` are literal).
- `PATCH /api/admin/users/{id}` `{role?, is_active?}`: 404 unknown user; 403 for your own account;
  409 if no active admin would remain. Disabling locks the account out at once (the session is
  checked on every request; tested: the same cookie works before and fails after).
- Note: through the API the last-admin rule cannot trigger, because an admin cannot change
  their own account, so whoever removes an admin is another active admin. It is kept as
  defence in depth and tested by calling it directly.
- The 4.10 route list check failed on the three new routes until they were listed and tested,
  as designed.

Frontend (`frontend/src/admin/`, route `/admin`, loaded on first visit: 5.8 KB gzipped):
- `AdminPage.tsx`: tabs Overview, Users, Export; a normal user sees "Administrators only".
  The account menu links "Admin page" (it replaced the direct CSV link).
- `Overview.tsx`: system checks with details and versions; local models and the Gemini quota;
  a date range (one row of filters above the numbers; UTC; "Before" is exclusive); a row of
  stat tiles (runs, users, median answer time, checker acceptance, fact coverage); five
  breakdowns; a table view of every number.
- `Breakdown.tsx`: ranked horizontal bars, largest first, one hue, 12 px with a 4 px rounded
  end, figures in text colour beside each bar, a tooltip per row on hover and keyboard focus,
  and a full accessible name per row ("Assessment: 6 runs, 60% of 10").
- `Users.tsx`: search, roles, status, counts, dates; Make admin / Remove admin and Disable /
  Enable, each confirmed in a dialog that says what happens; your own row says "You".
- `Export.tsx`: format, mode, intent, status and date filters build the download link.

Chart design (dataviz guidance followed): form chosen before colour (stat tiles for headline
numbers; ranked bars for parts of a whole); one series, so no legend; colour `--viz-1` is the
reference palette's series 1, `#2a78d6` light and `#3987e5` dark (its own dark step, not a
flip). Both were run through `validate_palette.js`: all checks pass (lightness band, chroma,
contrast at least 3:1 on the surface) in light and dark mode.

Bugs found and fixed before commit:
- The bar labels would have read "1 runs" (plural for every count). Fixed.
- A shell command mangled template strings again (backticks and `${}` in a double-quoted bash
  string). It stopped before writing, so no file was damaged; the edits were made with the
  editor instead. Rule kept from now on: template-string edits only with the editor.

Results:
- Backend: 739 passed (19 new in `tests/test_api_admin.py`, plus 2 contract checks for the new
  fixtures `admin_stats.json` and `admin_users.json`). Coverage: `api/admin_stats.py` and
  `api/routers/admin.py` 100%; `api/` 99%.
- Frontend: 189 passed (14 new), 3 out of 3 repeated runs. The own-row rule was broken on
  purpose (actions on your own row): its test failed. `tsc -b` and oxlint clean;
  `npm audit --omit=dev` 0. Main bundle unchanged (223 KB gzipped).
- Not yet checked: the admin page in a real browser.

## Task 4.19 responsive design and accessibility

Method: checked in a REAL browser, because jsdom has no layout or colours.
- Playwright 1.65 with Chromium, and axe-core (WCAG 2.1 A and AA, colour contrast included) on
  every page and state, in five projects: desktop light and dark (1440 x 900), phone light and
  dark (Pixel 7, 412 x 915) and a small phone (360 x 640). Every audited page is also checked
  for sideways page scrolling (WCAG 1.4.10 Reflow). Screenshots were taken and reviewed by eye.
- `scripts/demo_server.py`: an offline demo backend for these tests: the real API and
  NeSyService on the fake KB, a keyword stand-in for the model (assess, verify, describe, out
  of scope; the real checker still checks every sentence), a fresh temporary database. Built
  with `uvicorn --factory scripts.demo_server:build_app`. NOT for evaluation.
- `frontend/e2e/`: `a11y.spec.ts` (17 states: sign in with and without errors, register, new
  chat, answer with Findings, Attack graph, Parameters, Audit trail, verify answer, model menu,
  phone drawer, rename dialog, account menu, admin overview, users, export) and
  `keyboard.spec.ts` (skip link, Ctrl+K, model menu by keyboard with focus return, send with
  Enter, graph nodes by Tab and Enter; reduced motion: no typing effect).

Problems found by the audit and fixed:
- Colour contrast (1.4.3): severity badges (white on orange-600 3.59:1). Now white on red-700
  6.42, orange-700 5.23, sky-700 5.85, black on amber-400 12.23 (computed from Tailwind 4's
  OKLCH values; the script reproduced axe's 3.59 exactly). "Proven" badge red-700.
- Colour contrast, systemic: the theme's `--muted-foreground` (oklch 0.556) was 4.34:1 on
  `--accent` (hover and selected backgrounds). Changed to 0.53 (4.84:1). Dark theme already
  passed (5.83 to 7.63). Context chips use the main text colour.
- Label in Name (2.5.3): the account button's hidden label differed from its visible name and
  email (now the visible text is the name, plus "account menu" for screen readers); graph
  nodes drew the ID and name as two text elements ("A03Injection"), now one text element with
  spaced lines, and long names wrap over two lines (nodes 56 px tall) instead of being cut.
- aria-hidden-focus: Radix menus were modal and hid the page with focusable content inside;
  the three dropdown menus are now `modal={false}` (menus need not be modal). The summary was
  aria-hidden during the typing effect while finished sentences and source links were already
  focusable; now nothing is focusable until the reveal is done.
- aria-prohibited-attr: `aria-label` on plain divs (the sidebar, the message list). The chat
  history is now a labelled navigation landmark; the conversation is a labelled region.
- scrollable-region-focusable (2.1.1): the admin users table and the conversation can scroll
  with nothing focusable inside; both are now focusable, labelled regions.
- Text joined without spaces for screen readers ("AssessMy login..."): explicit separators.

Problems found by looking at the screenshots (no test had caught them) and fixed:
- The message box was not pinned: the whole page grew (shadcn's wrapper is only min-h-svh),
  so after a long answer the box was far below. The shell is now exactly one screen tall
  (`h-svh`); the conversation scrolls inside it.
- Answer tabs scroll sideways instead of overflowing; the graph says "Scroll sideways" on small
  screens; the follow-up bar is one scrolling line on small screens (the bottom bar was about
  40% of a 640 px screen); "Gemini not configured, not configured"; "0 Ms" (capitalize also hit
  the unit); a bar label cut off ("Model wording (checke...", now "Model, checked").

Also added: a global reduced-motion rule (no animations or transitions); tests.

Bug found in my own test setup: the demo module built its app on import and replaced two
module functions for good, which broke 20 other backend tests. It now builds on demand
(factory) and swaps them only while the app runs, restoring them on shutdown.

Results:
- Browser: 14 passed (6 skipped on purpose: keyboard and reduced-motion tests run on desktop
  only). Zero WCAG 2.1 A and AA violations in all 17 states in all five projects; no page
  scrolls sideways at any size.
- Frontend unit tests: 189 passed. Backend: 745 passed (6 new in `tests/test_demo_server.py`).
  `tsc -b` and oxlint clean; `npm audit --omit=dev` 0. Main bundle 223 KB gzipped.
- Limits: automated checks find only part of all accessibility problems; no screen reader
  (NVDA, VoiceOver) session and no user testing were done. Firefox and Safari not tested.

## Task 4.19a interface redesign

User request (2026-11-07): "follow this design", with a pasted description of a chatbot
interface in the Gemini style (ambient gradients, dark #131314 theme, pill New chat, model menu
top left, floating pill message box, animated thinking state, rounded answer cards, an action
row under each answer). User decisions: also build thumbs up and down, a double-check view,
voice input and an avatar top right; "change theme to any colour that suit my topic".
Left out, because they do not fit the system: Gems, extensions (@Gmail), file upload, Canvas,
subscription badge, "Modify response" (it would need a change to the frozen formatter) and a
web search double-check (the knowledge base is the only reference).

What was built, backend (no change in `language/` or `engine/`):
- Table `feedback` (`api/models.py`): one row per run (`run_id` primary key, `user_id`,
  `rating` "up" or "down", times). A new table, so `create_all()` adds it to an existing
  database without a migration. Keyed by run, so it is kept when the chat is deleted.
- `PUT /api/conversations/{id}/messages/{message_id}/feedback` `{rating: "up" | "down" | null}`
  (`api/routers/messages.py`): null removes it; another user's chat or message 404; a user
  message or a failed answer 409; signed out 401; bad body 422.
- `MessageOut.feedback` (in `GET /api/conversations/{id}`; null in the `done` event).
- Run export: new last column `feedback` (CSV and JSON summary; the stored response is
  unchanged). Admin stats: `by_feedback`. Fixtures regenerated.

What was built, frontend:
- Theme (`index.css`): a cybersecurity palette instead of Google's colours. Dark: deep blue
  charcoal `#0e1418`, cards `#161e24`, cyan `#22d3ee` as the main colour. Light: off-white
  `#f7f9fb`, white cards, cyan `#0d6680`. Brand gradient cyan, teal, blue, indigo. Utilities:
  `ambient` (soft radial glows behind the page), `text-brand` (gradient text), `ring-brand`
  (gradient ring), `thinking-orb` and `thinking-glow` (the working state).
- Shell: header without a border: menu button, model menu (top left, pill), page title in the
  middle (hidden on phones but still read aloud), account avatar top right (`HeaderAvatar`,
  same menu as the sidebar footer). Sidebar: brand mark with a gradient ring, pill New chat,
  pill search and pill chat items.
- New chat page: large gradient greeting ("Hello, Name.") and rounded example cards.
- Message box (`Composer.tsx`): floating rounded dock with a shadow, gradient ring on focus,
  microphone button (`chat/use-voice.ts`, Web Speech API). The conversation scrolls under it.
- Live stage: a rotating gradient orb and a light sweep. User messages: soft rounded bubbles.
- Answer card: rounded card with a brand mark; action row (`answer/ActionBar.tsx`):
  Good / Bad answer, Double-check, Copy, Listen, Download as Markdown (`answer/actions.ts`).
- Admin overview: a "User feedback (rated answers)" breakdown.

Design choices:
- Double-check shows how the checker accepted each sentence (`checkOf`): green "model wording,
  checked against the knowledge base facts it cites", blue "written by the engine" (repair or
  fallback, `source: "engine"`), amber "cites no fact". Colour is never alone: a legend with
  counts, and the same words in each sentence for screen readers.
- Voice input only fills the message box; nothing is sent until Send. The button appears only
  where the browser supports it (not Firefox). While listening the box says "your browser may
  send the audio to its speech service" (Chrome and Edge do).
- Listen uses the browser's speech; it prefers an on-device voice, so the text is not sent to
  an online voice service when a local one exists. Leaving the chat stops it.
- Pressing a thumb again removes the rating; a failed save puts the old rating back and says so.
  Thumbs appear only on saved answers.
- Copy gives the answer and the cited sources with links. Download gives a Markdown record:
  question, answer with source IDs per sentence, findings or verdict, every source, result
  hash and KB fingerprint, built from the view, never from new wording.
- The model menu still never switches by itself (unchanged rules from 4.16).

Bugs and problems found and fixed:
- Audit (axe): inactive answer tabs (60% of the text colour) measured 4.46:1 on the new tab
  background; they now use the muted text colour (6.38:1). The toast library's light success
  text measured 4.25:1; its light colours are overridden (green-800 6.8:1, red-700 5.9:1,
  blue-700 6.3:1, amber-800 6.9:1).
- Screenshots: the double-check colours looked missing because they fade in over 150 ms and
  the screenshot was immediate; the browser test now waits, and the dark colours are stronger.
- The voice hook wrote a ref during render (lint warning); moved into an effect.
- My own mistake: a `git stash` and restore (to time a test before the change) rewrote the
  changed files with CRLF line endings, which broke the SSE fixture test. All changed files were
  put back to LF. Rule kept: do not stash to compare; use a separate checkout.
- The test "the first message creates the chat" took 4.2 to 4.3 s in the full parallel run
  BEFORE this task (about 1 s alone), close to the 5 s limit, and failed now and then. Its
  limit is now 15 s. One later failure at 4.2 s could not be reproduced in 13 more runs.

Results:
- Backend: 753 passed (8 new in `tests/test_api_feedback.py`; the route registry test failed
  on the new route until it was listed, as designed).
- Frontend: 204 passed (15 new in `src/answer/actions.test.tsx`), 3 out of 3 repeated runs.
  `tsc -b` and oxlint clean; `npm audit --omit=dev` 0. Main bundle 227 KB gzipped (223 before).
- Browser (Playwright, five projects): 14 passed, zero WCAG 2.1 A and AA violations in 20 states
  (new: double-check on, feedback saved with its notice, header avatar menu); no sideways
  scrolling. Screenshots reviewed in light and dark on desktop and phone.
- Not yet checked: voice input and Listen with a real microphone and speakers (tested with
  stubs only); the thinking orb in motion by eye.

## Task 4.19b interface refinements

User requests (2026-11-07), in the user's words, with what was done:
1. "Improve the voice chat transcript input, sometimes it not doing it precisely." Causes found
   in my 4.19a code: recognition stopped at the first pause (`continuous=false`), used the
   browser language (Malay for a Malaysian setting mishears English security terms) and took
   only the first guess. Now (`chat/use-voice.ts`, `chat/speech-terms.ts`): listens until the
   user stops or 3 s of silence; always English (the first English language the user prefers,
   else en-US); 3 guesses per phrase, the one with the most security terms wins; common
   mishearings corrected ("sequel" to SQL, "a zero three" to A03, "c w e 79" to CWE-79,
   "t 1110" to T1110, spelled letters such as "x s s" to XSS). An OWASP ID needs the zero or
   "a 10" in digits, so "a two step login" stays plain English (a bug caught by a test).
2. "Remove that test chat or new chat above." The page title in the header is now read by
   screen readers only (still the page heading and the tab title).
3. "Why does the neo4j system fails." Measured: `NEO4J_URI=bolt://localhost:7687` resolves to
   IPv6 `::1` first; Neo4j listens on IPv4 only, so the health check spent its 2 s budget on
   IPv6 and failed (2.13 s). With `127.0.0.1` it passes in 18 ms. The knowledge base was never
   down (the service loads it at startup). Fixed: `.env` NEO4J_URI and the default in
   `api/config.py` now use 127.0.0.1 (the earlier "leave it" decision, Task 4.14, is replaced
   because the user asked about it). Live check afterwards: ok, 106 ms.
4. "Improve admin page UI to be more organize and minimalism." Plain heading and underlined
   tabs; the numbers first (one strip of five figures, date range beside the heading); each
   breakdown in its own small card (three per row on wide screens); System and Models side by
   side as status lists with a coloured dot and the state in words; versions folded away.
5. "Remove enter to send, make the input bar smaller and simple." One line that grows with the
   text, microphone and send inline, no visible hint (kept for screen readers); the counter and
   voice messages appear only when needed.
6. "Remove logo beside nesy security assistant." Done.
7. "The close sidebar be like in screenshot, and that ribbon being outside of it is ugly." The
   open/close button is inside the sidebar (top left). Closed on a desktop it is a rail of
   icons (open, new chat, search, account) with tooltips, as in the user's screenshot. The
   header button and the rail strip are gone on desktop; phones keep a header button for the
   drawer. Tooltips are off on phones (the drawer focuses the button, and a tooltip covered
   the title; seen in a screenshot).
8. "Improved attack graph interface, make it more realistic and can see the graph structure."
   A canvas with a dot grid: the whole graph is fitted when it opens (every column visible; the
   inline canvas is as tall as the fitted drawing needs); zoom by buttons or Ctrl and the
   wheel (the plain wheel still scrolls the page), drag to move, Fit, and Full screen (a dialog
   where the labels are readable). Each column is a shaded lane with its name and count; each
   node has an accent bar and an icon for its kind; the links of the node under the pointer
   show their relation name; a legend explains colours and dashes. A focused node that is off
   the canvas is brought into view. Nodes are 200 px wide (was 172) for the icon. Still built
   only from `view.graph`.
9. "New chat button is ugly, change it and make same size as search button." Both are now
   full width, 36 px tall, round, with the icon in the same place.

Design choice reversed: Task 4.17 kept the graph at full size with sideways scrolling, so
labels stayed readable. The user wants the structure visible, so it is now fitted, and full
screen is the way to read labels.

Bugs found and fixed:
- Full screen graph was empty: the canvas used `height: 100%` inside a box with only a minimum
  height, which browsers treat as no height. Now a fixed 68vh. Seen in a screenshot.
- The speech rule "a" plus a number also ate the space after it ("A02step login").
- The flaky chat test ("the first message creates the chat"): the errors, caught by repeating
  the full run, were the 1 s default wait for the model menu and the test's 5 s limit, both only
  when all 13 test files run at once (the first full render is slow under load). Typing speed
  was ruled out (pasting did not help, so typing was kept). Fixed in the test setup: waits up
  to 3 s by default, 5 s for the model menu, 15 s for that test. 0 failures in 15 full runs.

Results:
- Frontend: 229 passed (25 new: 20 speech rules, 5 graph canvas), 15 out of 15 repeated runs.
  `tsc -b` and oxlint clean; `npm audit --omit=dev` 0. Main bundle 228 KB gzipped.
- Backend: 753 passed.
- Browser (five projects): 14 passed, zero WCAG 2.1 A and AA violations in 22 states (new:
  closed sidebar rail, graph full screen); no sideways page scrolling. Screenshots reviewed.
- Not yet checked: voice input with a real microphone (the precision rules are tested on text);
  touch dragging of the graph on a real phone.

## Task 4.19c answer header, out-of-scope card and profile name

User requests (2026-11-08), in the user's words, with what was done:
1. "Remove that icon beside header." The shield mark before the answer kind ("Knowledge base
   entry", "Assessment") is removed from the answer card.
2. "The out of topic msg is fine, but make it more user friendly to see." An out-of-scope reply
   is now its own card (`answer/OutOfScope.tsx`), not an alert: a heading "That is outside what
   I can check", one sentence, and the three kinds of question (Assess, Verify, Describe) as
   cards with a short hint and an example (`chats/examples.ts`, the same as the new chat page).
   In a chat, choosing a card puts the example into the message box and focuses it; nothing is
   sent (`chat/composer-fill.ts`, a context the chat page provides). The service's own message
   (frozen `language/service.py` text) is kept under "Show the full message". A failed answer
   still shows an error alert.
3. "Make user can edit their profile name." `PATCH /api/auth/me {display_name}` (`api/routers/
   auth.py`, `ProfileUpdate` in `api/schemas.py`): the same rule as sign-up (1 to 80 characters,
   spaces collapsed; the validator is now one shared function), extra fields refused (422), so
   email and role cannot be changed this way; signed out 401. Frontend: "Edit profile" in the
   account menu (sidebar and header avatar) opens a dialog (`shell/ProfileDialog.tsx`) with the
   name, and the email and role shown read-only. The greeting, menu and avatar update at once
   (the `me` cache is set from the reply).

Design choices:
- The out-of-scope card adds no new claims: its sentence and hints restate the service's own
  message, and the full message is one click away.
- No new database column: `display_name` already exists. Runs keep `user_id` only, so a new
  name changes nothing in the evaluation records.

Bugs found and fixed:
- The example cards' screen reader name ran together ("Verify:Ask whether ... applies“Is my
  app..."), because the blocks had no spaces between them. Now "Verify: Ask whether ...
  applies. Example: ...". Found by a test that looked the card up by its name.

Results:
- Backend: 756 passed (3 new in `tests/test_api_profile.py`; the route registry test lists the
  new route).
- Frontend: 231 passed (2 new profile tests; the out-of-scope and header tests extended),
  3 out of 3 repeated runs. `tsc -b` and oxlint clean; `npm audit --omit=dev` 0.
- Browser (five projects): 14 passed, zero WCAG 2.1 A and AA violations in 23 states (new:
  out-of-scope card, profile dialog). Screenshots reviewed.

## Checker 1.6 defect fix

Found by the user (2026-11-08) in the Phase 4 interface: "give me an example of CWE", local
model llama3.2:3b, describe intent, topic resolved to CWE-502 (mapped to A08). The answer
contained, marked as checked:
    "Security Logging and Monitoring Failures (A08) is a category in the OWASP Top 10:2021."
That name belongs to A09; A08 is Software and Data Integrity Failures.

Cause: the grounding check (check 2) proved that every ID in a sentence ("A08") occurs in the
cited facts, but not that the NAME written beside the ID belongs to that ID. Names are ordinary
words, so the term check did not look at them either. The defect is in the checker, not the
model: the checker's purpose is to stop exactly this.

Method:
1. A failing test first (`tests/test_name_check.py::test_defect_wrong_category_name_beside_the_id_is_rejected`),
   with the exact sentence and facts built by the real describe code for CWE-502. It failed on
   check-1.5 (the sentence was accepted).
2. Fix, checker 1.6 (`language/kb_names.py`, called from `_check_strict` in
   `language/cited_formatter.py`): for every KB ID in a sentence (OWASP A01 to A10, technique
   T1234 and T1234.001, tactic TA0001, CWE-n), the words directly attached to it ("<name>
   (A08)", "A08 <name>", "A08: <name>", "A08 (<name>)") are matched against every KB name (the
   longest run of words that occurs, in order, in a KB name). If they belong only to a different
   entry, the sentence is rejected with a reason such as "name 'security logging and monitoring
   failures' beside A08 belongs to A09 (Security Logging and Monitoring Failures)". A rejected
   sentence is dropped and its fact repaired with the engine's own sentence, as for every other
   check. Names come from the KB snapshot when NeSyService starts (`kb_names.use_kb`); before
   that, the official OWASP Top 10:2021 and ATT&CK Enterprise tactic names (equal to the KB's,
   verified against Neo4j by `scripts/replay_checker.py`).
3. No prompt changed (cite-1.3, describe-1.0 and the parser prompts are unchanged). Version
   `CHECKER_VERSION = "check-1.6"`.

Not judged, by design (each would otherwise reject correct sentences):
- A phrase found in no KB name, and one common word shared by several names ("Failures").
- One word BEFORE a bare ID ("attackers can exploit A07": "exploit" is not T1190's name); one
  word counts only in the bracket form "Injection (A08)".
- A full tactic name beside a category, technique or CWE ID: the engine writes attack paths
  this way ("Initial Access (T1078) -> Persistence (T1078)", "this path for A01: Initial Access
  > Persistence"). Beside a tactic ID a tactic name is checked.
- Phrases never start or end with a filler word ("and discovery" is "discovery").

Limitation: the KB has no CWE names (`cwe_names` is empty), so a WRONG CWE NAME ("CWE-22
Deserialization of Untrusted Data") cannot be detected yet; a CWE ID beside the name of a
category, technique or tactic is detected. Once the KB holds CWE names, the same rule covers
them with no code change (tested with a KB that has them). The check is lexical, like the rest
of the checker: it judges names attached to IDs, not every claim about an entry.

False positives found while fixing, all fixed before release:
- "Attackers can exploit A07 ..." (engine describe sentence, demo service test): "exploit"
  matched T1190 Exploit Public-Facing Application.
- "An attacker could follow this path for A01: Initial Access > ..." (engine assess sentence,
  in all stored Phase 3 payloads): a tactic step read as A01's name.
- "... and discovery (T1040) ..." (qwen3:4b sentence, dev set S03): "and discovery" matched
  T1083 File and Directory Discovery.
A regression test runs every engine sentence through the check: all describe facts for every
entry of the test KB, and all facts of the 161 stored Phase 3 payloads. All pass.

Effect on the Phase 3 results (`python -m scripts.replay_checker`, written to
`data/checker_replay_check-1.6.json`): every model sentence stored in the five Phase 3 cited
formatter runs was checked again with the same text, cited facts and fact list, with the real
KB names, once without and once with the new rule. No model was called, so only the rule
differs. The full formatter was also replayed from the stored raw replies; without the rule it
reproduces every stored metric exactly.

| Set (qwen3:4b) | Checker at the time | Model sentences | Accepted before | Accepted after | Changed |
| --- | --- | --- | --- | --- | --- |
| Development, eval_scenarios (40) | check-1.3 | 235 | 235 | 235 | 0 |
| Development, eval_scenarios (40) | check-1.4 | 261 | 261 | 260 | 1 (M07) |
| Held-out, formatter_test_2 (25) | check-1.3 | 190 | 190 | 190 | 0 |
| Held-out, formatter_test_3 (25) | check-1.4 | 255 | 255 | 255 | 0 |
| Held-out, test_scenarios (31) | check-1.2 | 149 | 149 | 149 | 0 |

The one change is a real error that check-1.4 accepted in the reported development results:
M07, "Broken Access Control (A07) was detected by rule A07-R4." (A07 is Identification and
Authentication Failures). Same defect class. With check-1.6 it is rejected and replaced by the
engine sentence "Identification and Authentication Failures (A07) was detected by rule A07-R4."
Development set, check-1.4 run, figures before and after:
- sentence acceptance 1.0 -> 0.996 (260 of 261)
- mean model coverage 0.958 -> 0.956 (M07: 0.538 -> 0.462)
- mean final coverage 1.0 -> 1.0; scenarios needing repair 3 of 40 -> 3 of 40 (M07 already
  needed repair); fallback unchanged.
The held-out results do not change. So the reported held-out figures stand, and the
development figures change in the third decimal. The dissertation should report that check-1.4
accepted one wrong name pairing in 1,090 model sentences (all sets), found later by a user.

Not replayable: there are no stored Gemini (LLM) cited-formatter runs and no stored describe
formatter runs in `data/` (describe-dev, `scripts/check_describe.py`, measures the parser only,
which the checker does not affect). The defect itself was found in a describe answer.

Results: backend 797 passed (41 new in `tests/test_name_check.py`, plus `tests/conftest.py`,
which resets the shared name index after each test); frontend 231 passed, 3 out of 3 (one test
now reads the checker version from the fixture). API fixtures regenerated (versions show
check-1.6).

## Task 4.19d model menu limited to the evaluated models

User request (2026-11-08): "My Phase 3 results were measured with qwen3:4b (SLM) and Gemini
(LLM) only [the Gemini model is gemini-3.5-flash-lite]. llama3.2:3b and phi4-mini are not evaluated, and llama3.2:3b caused the defect
above. Limit the model menu to qwen3:4b and Gemini by default. If the other models stay
available, hide them behind a setting and label them 'not evaluated'."

What was built:
- Backend: setting `EVALUATED_MODELS` (comma-separated, default
  `qwen3:4b,gemini-3.5-flash-lite`, `api/config.py`). `GET /api/models` marks every model
  `evaluated: true/false` (each `models[]` entry and each `local_models[]` entry). Other models
  stay available (the server still accepts them); nothing is refused.
- Frontend (`models/ModelPicker.tsx`, `models/choice.ts`): the menu lists only evaluated models
  by default. "Show models not evaluated (n)" (a checkbox in the menu, remembered in
  localStorage `nesy-show-unevaluated`) lists the others, each with the note "not evaluated".
  The menu says "The Phase 3 results were measured with qwen3:4b and Gemini only." When a model
  that was not evaluated is chosen, the button shows a "not evaluated" badge and its accessible
  name says "(local, not evaluated)".
- First visit (`defaultChoice`): the server's default mode with an evaluated model. The server
  default local model (llama3.2:3b, from `language/config.py`) is used only if evaluated;
  otherwise the first evaluated local model (qwen3:4b), else Gemini if evaluated. Only when no
  model is evaluated (a development setup) is the server default used as before.

Design choices:
- The "never switch by itself" rule (Task 4.16) is kept: a user's earlier choice of a model that
  was not evaluated is NOT replaced; it stays chosen, labelled "not evaluated", and still answers.
- A Gemini with no model configured is not counted as "not evaluated"; it is shown as before
  with its reason ("not configured").
- The evaluated Gemini model: first assumed to be `gemini-2.5-flash-lite` (the default
  `LLM_MODEL`; `data/` holds no stored Gemini results). Corrected by the user (2026-11-08):
  "Phase 3 was evaluated with gemini-3.5-flash-lite and qwen3:4b". `.env` sets
  `LLM_MODEL=gemini-3.5-flash-lite`, so the menu had labelled the working Gemini "not
  evaluated". The default is now `qwen3:4b,gemini-3.5-flash-lite` (test
  `test_the_phase_3_models_are_the_default_evaluated_list`); checked against the real `.env`:
  both evaluated.
- `SLM_MODEL` is still not set (the earlier decision stands); the preference for evaluated
  models is in the menu, not in the server's default.
- Fixtures: the export marks `echo-fixture` evaluated and `echo-fixture-large` not, so the
  contract has both. The offline demo server (browser tests only) marks its stand-in
  `demo-keywords` evaluated so the browser tests see the default menu; it is not a Phase 3 model.

Results:
- Backend: 800 passed (3 new in `tests/test_api_model_choice.py`, one after the correction).
- Frontend: 235 passed (5 new menu tests, the first-visit rule test rewritten: the default is now
  qwen3:4b, not llama3.2:3b), 3 out of 3. `tsc -b` and oxlint clean.
- Browser (five projects): 14 passed, zero WCAG 2.1 A and AA violations (model menu included).

## Decisions after the checker 1.6 fix (2026-11-08)

- Item 3 of the user's list ("Interpreted as: CWE-502" line at the top of describe answers,
  from the resolved topic) was offered after Task 4.19d. Decision (user): "no need". Not built.
- Item 4 (CWE names and descriptions in the KB): the assessment was offered; decision (user):
  "no need". Not assessed, not built. The checker 1.6 CWE-name limitation stays documented.

## Task 4.20 security review

Method: the app was reviewed against the OWASP Top 10:2021 (the standard the system itself
reasons about), with `bandit` (Python static analysis), `pip-audit` (known vulnerabilities in
installed packages), `npm audit`, a reading of the security code, and probes against the
running app (a test client with the real middleware). Every confirmed finding was first shown
by a probe, then fixed, and the probe became a test (`tests/test_api_security.py`).

| # | Finding (probe before the fix) | OWASP | Fix |
| --- | --- | --- | --- |
| 1 | Logout did not end the session: a copied cookie still worked (200) for up to 7 days | A07 | Tokens carry a `jti`; logout stores it in `revoked_tokens` until the token expires; every request checks it; expired rows removed at logout |
| 2 | One user could use up the shared Gemini quota (20 a day) | A04 | Gemini only for admins and users an admin approves (`gemini_access`); 403 before anything is saved; the local model stays open to everyone |
| 3 | A 20 MB body was read in full, then refused (422) | A04, A05 | `BodyLimit` in `api/hardening.py` (64 KB, `MAX_BODY_BYTES`): 413 before reading, also for streamed bodies |
| 4 | No security headers | A05 | API: nosniff, `X-Frame-Options: DENY`, no-referrer, same-origin isolation, Permissions-Policy, `Cache-Control: no-store`, CSP `default-src 'none'`. Built frontend: a CSP meta tag (below) |
| 5 | A cross-site POST with the cookie was accepted (201) | A01 | `OriginCheck`: POST, PUT, PATCH and DELETE with an Origin must come from the app or `CORS_ORIGINS` (defence in depth beside SameSite=Lax) |
| 6 | Any Host header was accepted (Starlette PYSEC-2026-161, unpatched on 3.9) | A05, A06 | `TrustedHostMiddleware` with `ALLOWED_HOSTS` |
| 7 | The client's X-Request-ID went into logs and replies unbounded (5,000 characters) | A09 | Kept only if `[A-Za-z0-9._-]{1,64}`, otherwise a new ID |
| 8 | 36 known advisories in installed Python packages | A06 | pip 26.0.1 and setuptools 82.0.1 (36 to 27); the rest cannot be fixed on Python 3.9 (below) |

Production now refuses to start without `COOKIE_SECURE=true` or with `*` in `ALLOWED_HOSTS`
(as before, also without a real `JWT_SECRET`).

User decisions (2026-11-08):
- Logout revokes this token only; other devices stay signed in. Tokens issued before 4.20 have
  no `jti` and are refused, so everyone signs in once more after the update.
- Gemini: option (a), only admins and approved users; everyone keeps the local model. Admins
  approve or withdraw on the admin Users tab ("Gemini" column; admins show "Always"; withdrawing
  from an admin is refused with 409). A first visit does not pick a Gemini the user may not use;
  a saved choice is still never changed (it shows "Ask an administrator for Gemini access").
- Alembic: not added. `create_all()` creates new tables but cannot add a column to an existing
  table, so both new features use new tables. Limitation for the write-up: a future column change
  needs migrations (Alembic) or a rebuilt database.

Content Security Policy of the built frontend (`frontend/csp.ts`, added at build time only, since
the Vite dev server needs inline scripts): `default-src 'self'`; scripts only from the app, plus
the inline theme script by its SHA-256 hash (computed from the built page, so it cannot go
stale); `style-src 'self' 'unsafe-inline'` (the notice library adds a style element; styles
cannot run code); `connect-src 'self'`; blob: for the Markdown download; `object-src 'none'`;
`base-uri 'self'`; `form-action 'self'`. A meta tag cannot carry `frame-ancestors`, so the web
server that serves the built app must send it (the API already does).

Checked in a real browser (`frontend/e2e/csp.spec.ts`, Chromium, against the BUILT app served by
`vite preview` on port 5175 with the same proxy): sign in, an answer, the attack graph (a lazily
loaded file) and its full screen view, the Markdown download, a notice and the theme switch,
with every CSP violation recorded: none. An inline script injected on purpose is blocked and
does not run, which proves the policy is active.

Bugs found and fixed during the task:
- Zod (the frontend's response validator) probes `new Function("")` to decide whether it may use
  eval. Under the policy the browser reported this as a blocked script (zod caught the error and
  fell back, so nothing broke). Found by the CSP browser test. Fixed with
  `z.config({ jitless: true })` (zod's own advice for strict policies), instead of allowing
  `'unsafe-eval'` for every script.
- A streamed body over the limit got 400, not 413, because FastAPI turns any error while reading
  the body into its own 400. The limit now replaces the app's reply with the 413. Found by a test.
- My own test mistakes (an old-style token test still held a valid cookie; one request ID case
  checked the wrong thing) were corrected.

Remaining risk, accepted and documented (for the write-up):
- Python 3.9 reached end of life in October 2025, so the interpreter gets no security fixes. For
  every runtime package the installed version is the newest that supports 3.9; the 27 remaining
  advisories are fixed only in versions that need Python 3.10 or later (FastAPI 0.128.8 is the
  last for 3.9 and accepts only Starlette below 1.0). Experta pins the project to 3.9. The app does
  not use the affected features: Starlette forms, StaticFiles and HTTPEndpoint; python-dotenv
  `set_key`; requests `extract_zipped_paths`; anyio process pools and IDN TLS; urllib3 proxies
  and streaming (the app calls only the local Ollama and Google's Gemini API). msgpack, filelock
  and pytest are tools, not part of the app. The Host header advisory is mitigated by
  `ALLOWED_HOSTS`.
- Prompt injection: user text goes to the parser model, but its output is schema-validated and
  mapped to KB indicators, every finding comes from the engine, and every sentence is checked
  (check-1.6). A model can at worst word an answer badly; it cannot add a finding.
- Sign-up is open, so the existence of an email can be learned from a 409 at sign-up (login does
  not reveal it). Accepted for an open demo system.
- Login throttling and the Gemini locks live in one server process (unchanged from 4.3 and 4.8).
- One backend test failed once in about 21 full runs (833 tests); its name was not captured and
  20 further runs passed. Probably one of the thread timing tests; not reproduced.

Checked and found sound: Argon2id with equal timing for unknown emails; httpOnly SameSite=Lax
cookie; the user and role reloaded on every request; login throttling; other users' chats,
messages and feedback answer 404; SQLAlchemy parameters (no string SQL; LIKE wildcards escaped);
CSV injection guarded in the export; no raw HTML from data in the frontend (`safeHref` allows
https only); `.env` and the database never committed (checked in git history);
`npm audit --omit=dev` 0; `bandit`: only expected findings (the Ollama and Gemini URL opens, a
random sample in an evaluation script, the development JWT placeholder that production refuses).

Review tools added to `requirements-api.txt`: `bandit` and `pip-audit`. Re-run with
`python -m bandit -q -r api language engine kb scripts` and `python -m pip_audit`.

Results:
- Backend: 833 passed (33 new in `tests/test_api_security.py`), about 21 full runs.
- Frontend: 237 passed (2 new: Gemini approval, first visit without Gemini access), 3 out of 3.
  `tsc -b` and oxlint clean; `npm audit --omit=dev` 0.
- Browser: 15 passed (the new CSP test runs once, on desktop light), zero WCAG 2.1 A and AA
  violations.

## Phone access on the local network (before Task 4.21)

User request (2026-11-08): "before 4.21 I want to make sure that my phone also can open this
website".

What blocked it: (1) Vite listened on 127.0.0.1 only; (2) the 4.20 host check accepted only
localhost and 127.0.0.1, and through the Vite proxy (`changeOrigin: false`) the backend sees the
phone's Host, the PC's network address; (3) the firewall was checked: an inbound rule already
allows Node.js on Public networks, so no system change was needed. The PC's Wi-Fi network
("FOREFRONT") is marked Public; the PC also runs a Windows Mobile Hotspot (192.168.137.1).

What was built:
- `npm run dev:lan` (`vite --host 0.0.0.0`). The backend stays on 127.0.0.1; the phone reaches
  only Vite, which forwards /api, so the browser still sees one origin and the cookie works.
- `HostCheck` (`api/hardening.py`) replaces Starlette's TrustedHostMiddleware: Host must be in
  `ALLOWED_HOSTS`, or, in development only (`ALLOW_LAN`, default true), a private network address
  (10.x, 172.16-31.x, 192.168.x, private IPv6). Names never pass by this rule. Off in test and
  production. The Origin check needs no change: the phone's Origin equals its Host (same origin).
- Over plain http on a network address the page is not a "secure context", so browsers block the
  microphone and the clipboard API. Voice input is now not offered there (it would only fail with
  a misleading "microphone refused"); Copy falls back to the older copy command
  (`writeClipboard` in `answer/actions.ts`). Listen (speech synthesis) works without https.

Checked for real (not only tests): the demo backend (development, temporary database) and
`vite --host 0.0.0.0` on spare ports; a phone-sized Chromium (Pixel 7) opened
http://172.20.87.47:5176 (the Wi-Fi address, not localhost): sign up, a streamed answer, Copy
over http all worked; the microphone was correctly not offered; the only console error was the
expected 401 from the signed-out check before sign-up. A real phone was not tested by me: if the
campus Wi-Fi isolates devices from each other, the phone cannot reach the PC on any port; the
PC's own hotspot then works (phone joins it, opens http://192.168.137.1:5173).

Not done (offered): HTTPS for the network address (a self-signed certificate) would enable voice
input and the clipboard API on the phone, at the cost of a browser warning on first visit.

Results: backend 843 passed (10 new in `tests/test_api_security.py`: the network address rule,
a phone signing up and chatting through the proxy headers, off outside development); frontend
239 passed (2 new: no microphone and the copy fallback on an insecure page), 3 out of 3; browser
suite 15 passed; lint clean.

Decision (user, after the phone check): "nvm no need on phone, just finish all remaining phase 4".
The phone support stays as built and committed; HTTPS for the phone was not added.

## Task 4.21 Playwright end-to-end tests

What was built (`frontend/e2e/journeys.spec.ts`, 7 tests): complete user journeys in real
Chromium against the real API and NeSyService (the offline demo backend: real engine, checker
and database; a keyword stand-in for the model). Each test starts in a fresh browser with its own
accounts (unique emails), so tests do not depend on each other or on their order. They run once,
on desktop light; responsive layout and accessibility stay in `a11y.spec.ts` (5 projects).

1. A new user signs up through the form; an assessment (Critical 9.5, A03 and A07 in Findings);
   the follow-up context is shown; a verify follow-up is reasoned over it ("Proven", "raw sql
   query (new)"); Clear removes the context and keeps the messages; the chat is renamed, pinned
   ("Pinned" heading), found by search on message text, not found for other text, and deleted;
   sign out, after which a copy of the session cookie is refused (401, Task 4.20) and the app
   returns to the login page.
2. A describe answer, then an out-of-scope question: the friendly card, and its Verify example
   goes into the message box (focused, nothing sent).
3. Answer actions: a thumbs up survives a page reload (saved on the server); double-check shows
   its legend; Copy puts the answer and its sources on the clipboard; the Markdown download holds
   the heading, the question and the result hash.
4. Edit profile: the new name in the greeting and the menu, and still there after a reload.
5. An expired session (cookies cleared) on a chat page: login with `?next=`, and after signing in
   the same chat opens again.
6. Admin: a normal user sees "Administrators only" and gets 403 from the admin API, and Gemini is
   closed to them; the admin finds them, approves Gemini (confirmed in a dialog; the API then
   reports `gemini: true`) and downloads the CSV export (header row with `feedback`, at least as
   many rows as `X-Run-Count`).
7. A message over 2000 characters shows the counter message and cannot be sent.

Bugs found and fixed:
- Out-of-scope example cards (Task 4.19c): Chromium read their name as "Verify : ... applies .",
  because the hidden punctuation spans were separate elements. A first fix (an explicit label
  with "Example:") was refused by axe (label-content-name-mismatch: the visible text must be one
  unbroken run of the name, WCAG 2.5.3). Final fix: no hidden punctuation and no explicit label;
  the visible lines with plain spaces between them are the name ("Verify Ask whether ... applies
  "Is my app open to A03? ..."", then "(put this example in the message box)").
- Test helper `ask()` returned before the app had moved from the new chat page to /chat/<id>, so
  a test read "/" as the chat address. It now waits for the chat address.
- Test selectors corrected: "Critical 9.5" appears twice (header and Findings); "Password" also
  matched the "Show password" button.

Results:
- Browser: 22 passed (7 journeys; the 14 accessibility and keyboard tests; the CSP test), zero
  WCAG 2.1 A and AA violations; the journeys passed 3 out of 3 runs.
- Frontend unit tests: 239 passed, 3 out of 3. `tsc -b` and oxlint clean. Backend unchanged (843).

## Task 4.22 README and Phase 4 write-up

What was written:
- `README.md` (project root): rewritten for the whole system (it described Phase 2 only): the
  core claim, architecture, requirements, setup, running (including `dev:lan`), tests, evaluation
  tools, folder structure, design guarantees, security and production settings.
- `.env.example` (new): every setting with placeholders and the code's defaults, no secrets. The
  old README already told readers to copy it, but the file did not exist.
- `frontend/README.md`: updated (19 routes, the three test servers, the four browser test files,
  `dev:lan`, the build's Content Security Policy).
- `docs/phase4-report.md` (new): the Phase 4 write-up for the dissertation: aim and plan, what
  was built, 11 deviations from the plan with reasons, testing, the checker 1.6 defect and its
  effect on the Phase 3 results, security, limitations and future work.

Checked before commit: every command named in the READMEs exists; figures taken from the code
and the records (843 backend tests, 99% coverage of `api/`, 239 frontend tests, 22 browser
tests, 19 routes). Three wrong figures were caught and corrected: the CSV export has 54 columns
(not 63); the accessibility audit covers 23 page states (the 4.19c record said 24, corrected); the
20 s live assessment in 4.14 ran on llama3.2:3b, not qwen3:4b. No em or en dashes, and no Oxford
commas, in the new documents.

## Navy, cream and coral theme (after Phase 4)

User request (2026-11-08): "change the interface according to this image, the color theme is
navy 60%, cream 30%, coral 10%" (a reference image of a navy page with a blurred coral glow,
vertically ribbed glass, cream text and coral pill buttons).

What was changed (`frontend/src/index.css` only; every colour is a theme token):
- Dark theme (the reference look): navy page `#18203a`, navy cards `#212b48`, deeper navy sidebar
  `#141b31`, cream text `#f4ede1`, coral actions `#f6857a` with navy text on them.
- Light theme: cream page `#f6f1e7`, navy text `#18203a`, deep coral actions `#a63a2a` (the
  brighter coral fails 4.5:1 on cream).
- Background (`.ambient`): a coral glow, a cool blue haze and fine vertical ribs, as in the image.
  Greeting gradient cream to coral (dark) or coral to navy (light); focus ring and avatar ring
  cream to coral; the thinking orb coral, cream and navy.
- Kept: semantic colours (severity badges, graph node kinds, double-check colours, admin bar
  colour `--viz-1`), because they carry meaning and were validated.

Contrast was computed before the change (coral on the page 6.6:1, on hover backgrounds 4.7:1;
muted text over the strongest glow 5.6:1) and then measured by axe in the browser suite.

Results: frontend 239 passed; browser 22 passed, zero WCAG 2.1 A and AA violations in all five
projects. Screenshots reviewed (desktop dark and light).

## Phase 4 plan and status

Stage A (backend): complete (Tasks 4.1 to 4.10).

Stage B (frontend, `frontend/`): Vite, React, TypeScript, Tailwind CSS, shadcn/ui,
TanStack Query, React Router, D3.js.
- 4.11 to 4.18 done. Stage B is complete.
- Done (4.10a): the browser reads every answer from `message.view` (`view-1.0`), in the
  `done` event and in `GET /api/conversations/{id}`. Type it in the 4.11 API client.
- 4.17 builds the D3 graph from `view.graph` only: `layers`, `nodes` (`layer`, `order` give the
  layered layout), `edges` (`relation`), `root` for verify and describe.
- The client should read errors as `{detail, code, request_id}` and the model menu from
  `GET /api/models` (Task 4.8).
- The formatter's text repeats "can be fixed by" per mitigation. The answer card should
  show structured sections from the engine result, with the text as a summary.

Stage C: 4.19 responsive and accessibility (done), 4.19a interface redesign, 4.19b and 4.19c
refinements (done), 4.20 security review (done; Alembic not added, by decision), 4.21 Playwright
end-to-end tests (done), 4.22 README and Phase 4 write-up with deviations (done).

**Phase 4 is complete** (2026-11-08).

Known data issue to check later: CVE-2026-41613 (session fixation) appears under A03 with
CWE-78 as well as under A07 with CWE-384.

## Formal evaluation (Gantt row 14, objective O3)

Design (2026-11-08, the user's specification). Code: `evaluation/`, `scripts/formal_eval.py`,
`tests/test_formal_eval.py`. No test calls Gemini or Ollama.

Systems: A hybrid (`NeSyService.ask()` with qwen3:4b, `think=False`); B standalone qwen3:4b; C
standalone gemini-3.5-flash-lite. B and C get the same prompt (`evaluation/baseline.py`,
`baseline-1.0`) through the Phase 3 providers (temperature 0, seed 42, Gemini through its quota
counter and pacing). B has the same output cap as the hybrid's largest formatter call (1200).
The JSON schema fixes the shape only. The prompt shows no example ID: an early draft said
"written like T1000" and qwen3:4b copied it on a made-up question, before any run.

Test sets:
- T1: the 31 held-out scenarios (`data/test_scenarios.json`), once per system.
- T2: every third scenario in ID order, first ten picks (T01, T04, ..., T28), then round robin
  over the groups: T01, T16, T22, T28, T04, T19, T25, T07, T10, T13. 5 runs each for A and B.
  C: the first 5 of those, 4 extra runs each (run 1 is the T1 answer).
- T4: `data/eval/t4_paraphrases.json` (3 per scenario, written by Claude, committed in 4af279d
  before any run). A and B run all 3; C runs one, rotating P1, P2, P3 with the list position.
- T3: no calls; the T1 answers of the 10 T2 scenarios.
- C needs 61 Gemini calls (31 + 20 + 10) if no reply needs a retry, so at 20 a day it takes 4
  quota windows. The quota day ends at 4 pm Malaysia time.

Commands (project root, venv active; Neo4j and Ollama running):

```powershell
$env:EXPLAIN_CACHE='false'; $env:LLM_CACHE='false'    # the run refuses to start otherwise
python -m scripts.formal_eval run --name main --systems C --tests T1
python -m scripts.formal_eval run --name main --systems A B --tests T1 T2 T4
python -m scripts.formal_eval run --name main --systems C --tests T1 T2 T4    # next quota window
python -m scripts.formal_eval score --name main       # no model, no Neo4j
python -m pytest tests/test_formal_eval.py -q
```

Run folder `data/eval/<date>_<run_name>/` (found by name, so a resumed run keeps its folder):
`raw.jsonl` (one line per model call), `answers.jsonl` (one line per finished answer; this is
what resuming reads), `manifest.json`, `kb_names.json`, `results_T1.csv` to `results_T4.csv`,
`summary.md`, `t3_packet/` (`rating_packet.md`, `rating_sheet.csv`) and `t3_key/answer_key.json`
(keep it away from raters).

Runner rules: an item is done only when its answer is saved. The Gemini quota stops system C
cleanly and the other systems continue; provider failures do not mark an item done; 3 in a row
stop that system. A session refuses to start if the versions, KB fingerprint, models, settings,
cache flags, prompt hash or test sets differ from the first session. A reply that stays invalid
after the retry is a finished answer with no conclusion, counted as an invalid output.

Scoring: a conclusion is a set of OWASP IDs (A assess: findings; A verify: proven categories;
A describe, out of scope, parse error: empty; B and C: valid IDs in `owasp_categories`). T1:
precision, recall and F1, micro and macro (macro over the categories present), exact match,
invalid IDs and wrong ID-name pairs by the checker 1.6 rule with the KB names. The rule does not
judge a name found in no KB entry, and a technique ID outside the KB subset is counted as
"unjudged". With partial results, `summary.md` adds a table of the scenarios all three systems
answered. T3 reports two citation shares: strict (A: the sentence cites a KB fact; B and C: a URL
or a numbered reference) and the weaker ID mention. The packet is built when all 30 answers exist
(seed 20261108).

### Formal evaluation record (run `data/eval/2026-11-08_main/`)

What was done, in order (2026-11-08):
1. T2 selection and T4 paraphrases written and committed before any run (4af279d).
2. Runner, scoring and blind packet built with tests (9d187a4).
3. System C on T1: 20 of 31 (T01 to T20), then stopped cleanly at the quota (20 of 20 used). No
   failed call, no retry, no invalid reply.
4. Systems A and B on T1, T2 and T4 in full: 111 of 111 answers each, no failed item, no retry
   and no invalid reply for B. 475 model calls are in `raw.jsonl` (A 344, B 111, C 20). Both
   sessions ran on commit 9d187a4 with a clean tree. Manifest: check-1.6, cite-1.3, describe-1.0,
   parser prompts 1.3, schema 1.1, baseline-1.0, KB fingerprint 14d02d68..., both caches off.
5. Scored: `summary.md` and `results_T1.csv` to `results_T4.csv`.
6. System C, second quota window (2026-11-10, 04:08 Malaysia time, session 3 in the manifest, commit
   0f2e9e0, clean tree): 20 more answers (40 of 61 in total), then stopped cleanly at the quota (20
   of 20 used). Saved: T1 T21 to T27 and T29 to T31; T2 T01 runs 2 to 5, T16 runs 3 to 5, T22 runs 2
   to 4. Two calls failed with Gemini HTTP 503 (high demand): T1 T28 and T2 T16 run 2. Both are in
   `raw.jsonl` and the manifest, did not count against the local quota counter and were not marked
   done, so the next session retries them. No invalid reply. `raw.jsonl` now has 497 lines (A 344,
   B 111, C 42). Scored again with no model call.

Problems found while building, fixed before any official run:
- Prompt bias: "written like A01" and "written like T1000" in the first prompt draft. On a made-up
  question qwen3:4b answered with T1000 exactly; the ID disappeared when the examples were
  removed. "A01 Injection" stayed, so that error is the model's own. A test now keeps every
  example ID out of the prompt.
- The T2 rule "every third" gives 11 picks over 31 scenarios; it now says "first ten picks".
- Tests: 906 passed (63 new). Eight rules were broken on purpose (cache check, resume, quota
  check, C's run numbers, 2017 IDs, wrong pairs, packet order, packet blindness): all caught.

7. System C, third quota window (2026-11-10, 16:33 Malaysia time, sessions 4 and 5, commit
   42604f0, clean tree). Ollama had to be started first (the runner records the qwen3:4b digest).
   Session 4: 19 answers, two Gemini HTTP 503 failures (T2 T28 run 2, T4 T01 P1), 1 call left.
   Session 5: T2 T28 run 2 answered, then a clean stop at the quota (20 of 20 used). C is at 60 of
   61; only T4 T01 P1 remains. `raw.jsonl` has 519 lines (A 344, B 111, C 64). Scored again;
   `tests/test_formal_eval.py` 63 passed.
8. System C, fourth quota window (2026-11-11, 19:37 Malaysia time, sessions 6 and 7, commit
   5d6f22e, clean tree). Session 6: T4 T01 P1 failed with Gemini HTTP 503 (high demand; no quota
   spent). Session 7: T4 T01 P1 answered in 1654 ms (A01, the original's conclusion); 1 of 20
   quota used. **C is at 61 of 61; the run is complete.** `raw.jsonl` has 521 lines (A 344, B 111,
   C 66: 61 answers and 5 failed calls with HTTP 503). Scored; `tests/test_formal_eval.py` 63
   passed. The run folder is committed.

Final results (2026-11-11; T3 ratings added 2026-11-12). **The formal evaluation is complete: all
model calls for T1, T2 and T4, and the human T3 ratings.**

T1 (31 scenarios, all three systems):

| System | n | Micro P | Micro R | Micro F1 | Macro F1 | Exact match | Invalid IDs | Wrong pairs | Unjudged |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A hybrid | 31 | 0.909 | 0.909 | 0.909 | 0.898 | 0.806 | 0 | 0 | 0 |
| B qwen3:4b | 31 | 0.127 | 0.636 | 0.211 | 0.206 | 0.129 | 0 | 76 | 40 |
| C Gemini | 31 | 0.875 | 0.849 | 0.862 | 0.874 | 0.806 | 0 | 0 | 11 |

T2 (scenarios with identical results over 5 runs): A 10 of 10 conclusions, 8 of 10 wording, 10 of
10 result_hash. B 10 of 10 conclusions, 10 of 10 wording. C (5 scenarios: T01, T04, T16, T22, T28)
5 of 5 conclusions, 5 of 5 wording.

T4 (paraphrases with the original's conclusion): A 23 of 30, with 5 of 10 scenarios fully stable.
B 18 of 30, with 3 of 10 fully stable. C 10 of 10 (one paraphrase per scenario).

T3 objective (T1 answers of the T2 scenarios): strict citation share A 1.000 (69 sentences), B
0.000 (31), C 0.000 (13). ID mention share A 0.304, B 0.226, C 0.231. The blind rating packet is
built (30 answers, seed 20261108).

T3 human ratings (2026-11-12, `t3_ratings/t3_responses.csv`, a Google Forms export; 8 raters R2,
R3, R4, R5, R8, R9, R10, R11; 1 strongly disagree to 5 strongly agree). Joined with
`t3_key/answer_key.json` by answer number (the form grouped answers by question, so columns are
matched by their "Answer n" name, never by position). Mean and sample SD over the individual
ratings; n is 10 answers times 8 raters:

| System | Traceable mean (SD) | Verifiable mean (SD) | Clear mean (SD) | n each |
| --- | --- | --- | --- | --- |
| A hybrid | 4.338 (0.941) | 4.450 (0.980) | 4.350 (0.943) | 80 |
| B qwen3:4b | 3.875 (0.960) | 3.712 (1.203) | 4.225 (0.993) | 80 |
| C Gemini | 3.663 (0.941) | 3.888 (0.981) | 4.162 (1.012) | 80 |

Krippendorff's alpha (ordinal, 30 answers, 240 ratings each): Traceable 0.097, Verifiable 0.119,
Clear -0.028. Completeness: every answer has 8 ratings on every statement; no gaps, no value
outside 1 to 5, no repeated rater code.

Code: `evaluation/ratings.py` (reading, join, gap check, alpha in pure Python because the venv has
no numpy), called by `score` (`summary.md` section "T3 human ratings" and
`results_T3_ratings.csv`, one row per answer and statement with each rater's value). Tests:
`tests/test_t3_ratings.py` (9); the alpha reproduces the published worked example of Krippendorff
(2011): nominal 0.743, ordinal 0.815, interval 0.849. The means were also recomputed separately
from the raw CSV and matched.

Reading the results, and their limits (for the write-up):
- On the 31 scenarios A and C have the same exact-match rate (0.806, 25 of 31 each), and A's
  micro F1 is 0.047 higher. That is a difference of a few scenarios, and no significance test was run.
  These figures do not show that A is more accurate than Gemini.
- A's misses in T1: T02 (no finding), T15 (extra A03), T18 (missed A03), T19 (missed A10), T27
  and T29 (false findings on negative scenarios). C's misses so far: T06, T14, T17, T20, T21
  (missed A05) and T25 (missed A05, false A07). C was correct on the negative scenarios T26, T27,
  T28, T29 and T30, so on the negative scenarios C did better than A.
- A's clear advantages are the 100% citation share, by design, and the identical
  result_hash. C's wrong-pair count of 0 equals A's, so A's advantage over C on hallucination is
  not shown on these 31 scenarios (11 of C's pairs could not be judged).
- B is deterministic but mostly wrong: it often lists many categories (5.4 on average, all ten on
  T01 and T26, including a negative scenario) with IDs and names mismatched. So determinism alone
  says nothing about correctness. The same prompt gave C a micro F1 of 0.862, so the prompt is
  workable. B's result shows what a small model does without a KB.
- C kept its conclusion on all 10 paraphrases it ran, A on 23 of 30. C ran one paraphrase per
  scenario, so the comparison is weak, but on these figures Gemini is more stable under paraphrase.
- A is not fully stable under paraphrase. Examples: T01 P3 was read as out of scope; T22 P3 as a
  verify question, with no conclusion; T28 P1 and P2 gave a false A03 on a negative scenario.
  The conclusion is deterministic only for the same text.
- A's wording differed between runs on T07 and T13 although the conclusions and result_hash
  matched. The cause was not investigated.
- The wrong-pair rule is lexical and counts distinct problems per answer. It includes one-word
  matches (such as "insecure" beside A01).
- The held-out scenarios and the paraphrases were both written by Claude, and T1 was already used
  for Phase 3, so the set is not fully independent.

- Gemini returned HTTP 503 (high demand) on 5 of its 66 calls. Each was retried in a later
  session and answered; none counted against the quota. This affects availability, not results.
- T3 ratings: A has the highest mean on all three statements. The gap is largest on Verifiable
  (A 4.45, C 3.89, B 3.71) and Traceable (A 4.34, B 3.88, C 3.66); on Clear the three systems are
  close (4.16 to 4.35). Per rater, A's mean was above C's for 7 of 8 raters on Verifiable, 6 of 8
  on Traceable and 5 of 8 on Clear.
- Agreement between raters is poor (alpha 0.10, 0.12 and -0.03; 0.667 is the usual lowest
  acceptable value). The raters used the scale very differently: R4 and R11 gave only 4 and 5
  (means 4.83 and 4.77), R5 mostly 2 to 4 (mean 2.96). So the raters do not agree on which single
  answers are better, and the system means should be read as a tendency, not a firm result. No
  significance test was run. Alpha for Clear near zero means the raters' clarity judgements are
  no better than chance agreement.
- Ratings are on an ordinal scale; the mean and SD were reported as requested. Medians or a rank
  test would suit an ordinal scale better.
- The raters were not told which system wrote an answer, but A's answers look different (a
  "Summary" with numbered fact citations and a "Sources" list), so the rating was blind to the
  name, not to the style.

### Further T1 analysis (2026-11-14, no model calls)

User request: significance, error analysis and answer time from the existing run only.
Code: `evaluation/analysis.py`, called by `score` once every system has answered all 31 T1
scenarios. Output: `summary.md` sections "T1 significance", "T1 error analysis" and "T1 answer
time" (each with a plain-language note), plus `results_T1_significance.csv`,
`results_T1_bootstrap.csv`, `results_T1_errors.csv` and `results_T1_timing.csv`. Per-scenario notes
(the author's reading of the trace) are in `error_notes.json` in the run folder; they change no
figure. Tests: `tests/test_eval_analysis.py` (7).

Significance (31 scenarios):
- McNemar exact, exact match: A vs B, discordant 22 (A only) and 1 (B only), p = 5.7e-06. A vs C,
  6 and 6, p = 1.0. A and C cannot be told apart on exact match.
- Paired bootstrap of micro F1 (10,000 resamples over scenarios, seed 20261114, percentile 95%):
  A 0.909 (0.830 to 0.971), B 0.211 (0.163 to 0.263), C 0.862 (0.761 to 0.952). A minus B 0.698
  (0.622 to 0.771). A minus C 0.048 (-0.093 to 0.178); 26.5% of resamples give 0 or less. So the
  run does not show that A is more accurate than C.

Error analysis. A's cause is classified by fixed rules from the stored output, in order: wrong
intent; an expected indicator in the KB vocabulary that the engine did not receive (parser, missed
phrase); a false finding triggered by an indicator the scenario does not state (parser, wrong
phrase); an expected indicator not in the KB (KB coverage); otherwise rule design.
- A: all 6 errors are parser errors (3 missed phrase: T02, T18, T19; 3 wrong phrase: T15, T27,
  T29). None is KB coverage or rule design. Checked in Neo4j: A01-R3, A03-R5 and A10-R2 exist for
  the missed indicators. Three are polarity errors: T27 and T29 mapped protections to their
  opposites ("no logging", "no mfa"), and in T02 the parser's guard rejected a real weakness as
  "phrase states a protection is in place".
- C: T06 extra A05; T20 and T21 missed A04 and A05; T14, T17 and T25 wrong category (A07 instead
  of A09 or A05). Four of six involve A05. In T17 and T25 C put default credentials under A07; the
  OWASP 2021 text lists default passwords under both A05 and A07, and the labels and A's KB both
  use A05, which favours A.

Answer time (T1; median, nearest-rank 90th percentile): A 14.45 s, 22.28 s; B 14.29 s, 21.69 s;
C 6.03 s, 13.80 s. A's split: parse 4.31 s, 6.05 s; engine 40 ms, 47 ms; explain 9.39 s, 18.31 s
(engine and explain n = 30: T31 was out of scope). C's times include the runner's Gemini pacing
(10 requests a minute) and network time.

## Code tidy before publishing (2026-12-01)

What was done:
- Removed `scripts/cited_formatter.py`, `scripts/router.py` and `scripts/service.py`. They were
  older copies of the modules in `language/` and nothing imported them.
- Removed unused imports in four test files, one unused variable in
  `tests/test_api_conversations.py` and one empty f-string prefix in `evaluation/scoring.py`
  (the generated summary text is unchanged).

Checks: a secret scan of the tracked files and the history found no keys or passwords. A linter
(ruff, run from outside the project) and `npm run lint` found nothing else worth changing: the
`print` calls are the output of command-line scripts, and the frontend warnings are in the
generated UI components.

Decisions: the task tags in comments (such as "Task 4.20") are kept, because they link the code to
this log. `engine/` and `language/` are not changed (frozen); they keep two unused imports, one
unused loop variable and a stale model name in a comment in `language/config.py`.

Tests: backend 922 passed.

## Dissertation appendices (2026-12-01)

The appendix files exported on 2026-11-14 are now in the repository, in `appendix_export/`:

| File | Content |
| --- | --- |
| `appendix_B.csv` | MITRE ATT&CK techniques in the KB, their tactics and the OWASP categories they exploit |
| `appendix_C_detection.csv` | The 66 detection rules (single and combined) |
| `appendix_C_chaining.md` | The chaining, mitigation and severity rules and their firing order |
| `appendix_D_heldout.csv` | The held-out evaluation scenarios and their expected OWASP categories |
| `appendix_D_paraphrases.csv` | The T4 paraphrases |
| `appendix_E_assess.txt` | Full audit trail of the interim report sample (assessment) |
| `appendix_E_verify.txt` | Proof tree of a verify question (backward chaining) |
| `appendix_F_code.md` | Code excerpts |

Each file states its source (the run manifest of `data/eval/2026-11-08_main` and the KB
fingerprint). `appendix_export.zip` is a copy of the folder and is git-ignored. The files were
checked for private data before the commit; none was found.

## CLAUDE.md kept local (2026-12-01)

`CLAUDE.md` (the working rules for the coding assistant) is no longer tracked and is now
git-ignored, at the user's request. The file stays in the project folder for local use.
