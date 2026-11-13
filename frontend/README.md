# NeSy Security Assistant: frontend (Phase 4)

Vite, React 19, TypeScript (strict), Tailwind CSS 4, shadcn/ui (Radix, Nova preset),
TanStack Query, React Router, D3.js and zod.

## Run

Start the backend first (from the project root, see the [main README](../README.md)), then:

```powershell
cd frontend
npm install
npm run dev          # http://127.0.0.1:5173
npm run dev:lan      # the same, also on this PC's network address (a phone on the same network)
```

Vite forwards `/api` to FastAPI at `http://127.0.0.1:8000`. To the browser the app and
the API share one origin, so the httpOnly session cookie works without CORS. To use a
backend on another port, set `NESY_API`, for example
`$env:NESY_API = "http://127.0.0.1:8010"; npm run dev`.

## Check

```powershell
npm run check        # type check (tsc -b) and tests (vitest)
npm run lint         # oxlint
npm run build        # production build in dist/, with its Content Security Policy (csp.ts)
npm run e2e          # browser tests in real Chromium (Playwright)
```

`npm run e2e` starts its own servers on ports 8011, 5174 and 5175 (a running setup on 8000
and 5173 is not touched): the offline demo backend (`scripts/demo_server.py`: the real API and
NeSyService on the test knowledge base, a keyword stand-in for the model, a fresh temporary
database; no Neo4j, Ollama or Gemini), Vite and the built app (`vite build` and
`vite preview`). The browser tests (22):

| File | What |
| --- | --- |
| `e2e/journeys.spec.ts` | Complete user journeys (Task 4.21): sign up, answers, follow-ups, chat management, answer actions, profile, an expired session, the admin page and the export |
| `e2e/a11y.spec.ts` | axe (WCAG 2.1 A and AA) on every page and state, and no sideways page scrolling, on desktop and phone sizes in light and dark |
| `e2e/keyboard.spec.ts` | Keyboard-only use and reduced motion |
| `e2e/csp.spec.ts` | The built app works under its Content Security Policy, and the policy blocks inline scripts (Task 4.20) |

Screenshots: `test-results/screens/`.
First time only: `npx playwright install chromium`.

## The API client (`src/api/`)

| File | What |
| --- | --- |
| `schemas.ts` | The API contract as zod schemas. TypeScript types are inferred from them. |
| `http.ts` | Request helper: same-origin, JSON, every reply checked against its schema. |
| `errors.ts` | `ApiError`: one error type for backend errors, network failures and bad replies. |
| `sse.ts` | Reads the answer stream (POST, so `fetch` and a reader, not `EventSource`). |
| `client.ts` | `api.*`: one typed function per backend endpoint (19 routes). |
| `queries.ts` | TanStack Query client, retry policy and query keys. |
| `fixtures/` | Real backend responses, written by `python -m scripts.export_api_fixtures`. |

Contract tests: `contract.test.ts` checks that every schema accepts its fixture exactly
(no missing, extra or mistyped field at any depth). On the backend,
`tests/test_frontend_contract.py` fails when the backend shape changes and the fixtures
were not regenerated.

When the backend contract changes:

```powershell
python -m scripts.export_api_fixtures     # from the project root
cd frontend; npm test                     # then fix src/api/schemas.ts until it passes
```
