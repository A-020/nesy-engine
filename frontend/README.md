# NeSy Security Assistant: frontend (Phase 4, Stage B)

Vite, React 19, TypeScript (strict), Tailwind CSS 4, shadcn/ui (Radix, Nova preset),
TanStack Query, React Router, D3.js and zod.

## Run

Start the backend first (from the project root, see `CLAUDE.md`), then:

```powershell
cd frontend
npm install
npm run dev          # http://127.0.0.1:5173
```

Vite forwards `/api` to FastAPI at `http://127.0.0.1:8000`. To the browser the app and
the API share one origin, so the httpOnly session cookie works without CORS. To use a
backend on another port, set `NESY_API`, for example
`$env:NESY_API = "http://127.0.0.1:8010"; npm run dev`.

## Check

```powershell
npm run check        # type check (tsc -b) and tests (vitest)
npm run lint         # oxlint
npm run build        # production build in dist/
```

## The API client (`src/api/`)

| File | What |
| --- | --- |
| `schemas.ts` | The API contract as zod schemas. TypeScript types are inferred from them. |
| `http.ts` | Request helper: same-origin, JSON, every reply checked against its schema. |
| `errors.ts` | `ApiError`: one error type for backend errors, network failures and bad replies. |
| `sse.ts` | Reads the answer stream (POST, so `fetch` and a reader, not `EventSource`). |
| `client.ts` | `api.*`: one typed function per backend endpoint (14 routes). |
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
