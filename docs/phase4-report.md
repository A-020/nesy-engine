# Phase 4 report: the web application

Project: A Neurosymbolic AI Framework Integrating Knowledge-Based Inference with Large Language
Models for Explainable Cybersecurity Reasoning. Universiti Teknologi PETRONAS.

This report describes Phase 4: the web application that makes the Phase 1 to 3 system usable.
It states what was planned, what was built, where the work deviated from the plan and why, how
the result was tested, and what limits remain. The detailed record of every task, with its
design choices, bugs and test results, is in [development-log.md](development-log.md).

The figures are as of the end of Phase 4 (2026-11-08). The formal evaluation that followed is
in [evaluation-report.md](evaluation-report.md).

## 1. Aim and plan

Phase 4 had one aim: a web interface in which a user asks a security question and receives an
answer that is grounded in the knowledge base, with its sources and its reasoning visible. The
core claim of the project had to hold in the interface as well: no fact comes from the language
model.

The plan had three stages:

| Stage | Tasks | Content |
| --- | --- | --- |
| A, backend | 4.1 to 4.10 | FastAPI application, database, accounts, chat history, streamed answers, follow-up questions, sources, quota and errors, run export, backend tests |
| B, frontend | 4.11 to 4.18 | React application, sign-in, layout, chat, answer card, model choice, attack graph, admin page |
| C, quality | 4.19 to 4.22 | Responsive design and accessibility, security review, end-to-end tests, documentation |

All 22 planned tasks were completed. Several tasks were added during the phase (section 3).

## 2. What was built

### 2.1 Backend (`api/`)

- **Application and settings (4.1).** FastAPI with settings from `.env`, a request ID on every
  request, and a health check of the service, the database, Neo4j, Ollama and Gemini, each with
  a hard time limit.
- **Database (4.2).** SQLite through SQLAlchemy: users, conversations, messages and runs. A run
  keeps the full, unchanged response of the reasoning service for evaluation. Deleting a chat
  deletes its messages but keeps its runs.
- **Accounts (4.3).** Sign-up, sign-in, sign-out and the current user. Passwords are hashed with
  Argon2id. The session is a signed token in an httpOnly, SameSite=Lax cookie. Repeated failed
  sign-ins are throttled. The first account becomes the administrator.
- **Chat history (4.4).** List, search, open, rename, pin and delete. Another user's chat answers
  "not found".
- **Answers (4.5).** A message starts the reasoning service in a worker thread. The browser
  receives a stream of stages ("understanding your question", "reasoning over the knowledge
  base", "writing the explanation") and then the checked answer. The answer is saved even if the
  browser disconnects.
- **Follow-up questions (4.6).** A chat keeps the canonical knowledge base indicators of its
  answers, so a follow-up such as "also there is no MFA" is reasoned over all of them.
- **Sources (4.7).** Every knowledge base identifier in the answer's facts becomes a source card
  with its official link (OWASP, MITRE ATT&CK, CWE, NVD). Cited sources are numbered in the text.
- **Quota and errors (4.8).** The model menu reports each model's status and the Gemini quota.
  Locks make the quota count correct under concurrent use. Every error has one format.
- **Run export (4.9).** Every run as CSV (one row with 54 columns) or JSON (the row and the full
  response), for the administrator and as a command-line script.
- **Backend tests (4.10).** A registry test fails when an endpoint has no test.
- **Answer view (4.10a, added).** The browser receives a compact, typed view of each answer,
  including the data for the attack graph, rebuilt from the stored run.

### 2.2 Frontend (`frontend/`)

Vite, React 19, TypeScript in strict mode, Tailwind CSS, shadcn/ui, TanStack Query, React Router
and D3.js. Every response from the server is checked against a schema (zod), and contract tests
on both sides fail when the backend and the frontend disagree.

- **Sign-in and sign-up (4.12)**, with the server's validation rules and an expired session that
  returns the user to the same page after signing in again.
- **Layout (4.13)**: a sidebar with chat history (grouped by day, searchable), which collapses to
  a rail of icons, and an account menu with the theme (light, dark or system).
- **Chat (4.14)**: the streamed stages with a progress indicator, a message box that grows with
  the text, voice input where the browser allows it and the follow-up context.
- **Answer card (4.15)**: the checked summary with numbered source markers; a highlight that links
  each sentence to the rules behind it; tabs for the findings (or verdict, or topic), the attack
  graph, the extracted parameters and the audit trail; and an action row: feedback, a
  double-check view (how the checker accepted each sentence), copy, read aloud and download as
  Markdown.
- **Model menu (4.16)**: Gemini or a local model, chosen per message.
- **Attack graph (4.17)**: a D3 graph built only from the engine's result, with a layered and a
  force layout, zoom, full screen and a text version of every link.
- **Admin page (4.18)**: run statistics, system health, models, user accounts (roles, access,
  Gemini approval) and the run export.

## 3. Deviations from the plan

| # | Deviation | Reason |
| --- | --- | --- |
| 1 | An answer view (4.10a) was added between the stages | The full response is about 35 KB and holds internal data. A compact, typed view gives the browser exactly what it shows, also for reopened chats. The full response stays in the database only. |
| 2 | Answers stream their stages, not their words | The checker tests every sentence before it is shown. Streaming raw words would show text that has not been checked. The checked answer is then revealed with a short typing effect. |
| 3 | Tasks 4.14 and 4.15 were done together | The chat and the answer card depend on each other (decision by the student). |
| 4 | The model choice became per message and per model (4.16) | The plan offered "SLM or LLM". The student chose a single menu with Gemini and any local model pulled in Ollama, so models can be compared in the interface. |
| 5 | The menu was later limited to the evaluated models (4.19d) | Phase 3 was measured with qwen3:4b and gemini-3.5-flash-lite only. Other local models stay available behind a setting and are labelled "not evaluated". |
| 6 | The interface was redesigned after Stage B (4.19a to 4.19c) | At the student's request: a calmer visual style, a cybersecurity colour theme, an action row under each answer, feedback stored per run, voice input, profile editing and a friendlier card for questions outside the scope. |
| 7 | The checker, a frozen Phase 3 component, was changed (checker 1.6) | A defect was found in the interface (section 5). The student asked for the fix. No prompt was changed. |
| 8 | Gemini is restricted to administrators and approved users (4.20) | The security review showed that one user could use up the shared daily quota for everyone. |
| 9 | Alembic migrations were not added (4.20) | The plan asked to consider them. New tables cover the two new features, so the student decided against them. Section 7 states the limitation. |
| 10 | Access from a phone on the same network was added | At the student's request, before 4.21 (development only). |
| 11 | Three proposals were declined | An "Interpreted as" line for open describe questions, CWE names in the knowledge base, and HTTPS for the phone. |

## 4. Testing

| Level | Tool | Result |
| --- | --- | --- |
| Backend, engine and language | pytest | 843 tests pass. Coverage of `api/` is 99%. Tests never call Gemini or Ollama. |
| Frontend units and pages | Vitest, Testing Library | 239 tests pass. They use real responses from the backend (fixtures written by the real service). |
| API contract | pytest and Vitest | A backend change that the frontend does not know fails a test, and so does a schema mistake. |
| Browser | Playwright, Chromium | 22 tests pass: 7 complete user journeys, an accessibility audit of 23 page states in 5 screen and colour settings, keyboard-only use, and the Content Security Policy of the built app. |
| Accessibility | axe-core, WCAG 2.1 A and AA | Zero violations in every audited state. No page scrolls sideways at 360 px. |
| Live checks | The real service | Neo4j, a local model through Ollama and, where stated, Gemini. For example, qwen3:4b answered a verify question in 6.1 s, and an assessment with llama3.2:3b streamed its stages and finished in about 20 s. A temporary database was used, so the student's data was not touched. |

Several defects were found by these tests and fixed before each commit. Examples: a colour
contrast below 4.5:1, the graph's full screen view without a height, a race in the Gemini quota
count (shown by a test before the fix), a streamed request over the size limit that received the
wrong error, and a validation library that tried to use `eval` under the Content Security Policy.

## 5. The checker defect and its effect on the Phase 3 results

With the local model llama3.2:3b, the question "give me an example of CWE" produced the sentence
"Security Logging and Monitoring Failures (A08) is a category in the OWASP Top 10:2021." The
checker accepted it. That name belongs to A09; A08 is Software and Data Integrity Failures. The
checker had confirmed that the identifier A08 was in the cited fact, but not that the name beside
it belonged to that identifier.

Checker 1.6 adds an identifier and name pairing rule. For every OWASP, technique, tactic or CWE
identifier in a sentence, the words directly attached to it must not be the name of a different
entry in the knowledge base. A failing test with the exact sentence was written first. Three
false positives found on the way were fixed, and a regression test runs every sentence the engine
itself writes through the rule.

Every model sentence stored in the five Phase 3 formatter runs was checked again, with the same
text, the same cited facts and the real knowledge base names. No model was called, so only the
rule differs.

| Set (qwen3:4b) | Model sentences | Accepted before | Accepted after |
| --- | --- | --- | --- |
| Development, check-1.3 run | 235 | 235 | 235 |
| Development, check-1.4 run | 261 | 261 | 260 |
| Held-out, formatter test 2 | 190 | 190 | 190 |
| Held-out, formatter test 3 | 255 | 255 | 255 |
| Held-out, test scenarios | 149 | 149 | 149 |

The one change is a real error that checker 1.4 accepted in the reported development results:
"Broken Access Control (A07) was detected by rule A07-R4." With checker 1.6 it is rejected and
replaced by the engine's own sentence. On that set, sentence acceptance changes from 1.0 to 0.996
and mean model coverage from 0.958 to 0.956; final coverage stays 1.0. The held-out results do
not change. In total, checker 1.4 accepted one wrong name pairing in 1,090 model sentences.

Limitation: the knowledge base has no CWE names, so a wrong CWE name cannot be detected. A CWE
identifier beside the name of a category, technique or tactic is detected.

## 6. Security

The application was reviewed against the OWASP Top 10:2021 with static analysis (bandit),
dependency audits (pip-audit, npm audit), a reading of the security code and probes against the
running application. Each confirmed finding was shown by a probe, fixed and kept as a test.

| Finding | Fix |
| --- | --- |
| Signing out did not end the session; a copied cookie worked for up to 7 days | Each token has an identifier; sign-out revokes it |
| One user could use up the shared Gemini quota | Gemini only for administrators and approved users |
| A 20 MB request was read in full before it was refused | A 64 KB limit, enforced before reading |
| No security headers | Headers on every API response; a Content Security Policy for the built frontend, verified in a browser |
| A cross-site request with the cookie was accepted | An origin check for every request that changes data |
| Any host name was accepted | A host check (and in production a required domain name) |
| A client-supplied request ID reached the logs unbounded | Only short, plain IDs are kept |
| 36 known advisories in installed packages | 9 resolved by updates; the rest need Python 3.10 or later |

Production now refuses to start without HTTPS cookies, a real secret and a real host name.

## 7. Limitations

- **Python 3.9.** The inference engine depends on Experta, which fails on Python 3.10 and later.
  Python 3.9 has received no security fixes since October 2025, and 27 package advisories are
  fixed only in versions that need Python 3.10. None of the affected features is used by the
  application, and the one that concerns the host header is mitigated. Replacing Experta would
  remove this risk.
- **Database changes.** Without migrations, a new column cannot be added to an existing table.
  New features used new tables. A later change to an existing table needs Alembic or a new
  database.
- **One server process.** Login throttling and the Gemini locks are kept in memory.
- **Evaluation scope.** Only qwen3:4b and gemini-3.5-flash-lite were evaluated. Other local
  models are labelled "not evaluated".
- **The checker is lexical.** It proves that identifiers, numbers, levels, terms and names are
  grounded in the cited facts. It does not prove that every sentence's meaning is correct.
- **Accessibility.** Automated checks find only part of all problems. No screen reader session
  and no user testing were done. Firefox and Safari were not tested.
- **Voice input** is offered only on secure pages (https or localhost), as browsers require.

## 8. Future work

- Replace Experta, to move to a supported Python version.
- Add CWE names and descriptions to the knowledge base, so the checker can cover CWE names and the
  answers can say what a CWE is.
- Add database migrations before the next change to an existing table.
- Run the Phase 3 describe evaluation through the cited formatter with the stored outputs, so the
  describe answers have the same replayable record as the assessments.
- Test with users, including screen reader users.
