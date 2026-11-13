# Data

Scenario sets, the normaliser's synonyms and the stored evaluation results. Every result file
here was written by a script in `scripts/` and is kept unchanged, because the dissertation
reports it.

## Scenario sets

| File | Set | Used in |
| --- | --- | --- |
| `eval_scenarios.json` | Development set: 40 scenarios, ground truth from the OWASP Top 10:2021 category definitions | Phase 2 engine evaluation; Phase 3 development |
| `test_scenarios.json` | Held-out test set: 31 scenarios (single, multi, informal, negative, out of scope) | Phase 3 held-out results; formal evaluation T1 |
| `formatter_test_2.json`, `formatter_test_3.json` | Held-out sets for the cited formatter (25 each) | Phase 3 formatter results |
| `describe_scenarios.json` | Development set of 32 describe questions (intent and topic) | Phase 3 describe parser check |
| `eval/t4_paraphrases.json` | 3 paraphrases of each of the 10 T2 scenarios | Formal evaluation T4 |

The held-out sets were written by an AI assistant, as each file's `note` states; this is a
limitation reported in the dissertation.

## Knowledge base support

| File | Content |
| --- | --- |
| `synonyms.json` | Variants of each canonical KB indicator, used by the normaliser (`engine/normaliser.py`). A test checks that every key is a KB indicator |
| `sample_input.json`, `sample_output.json`, `sample_payload.json` | The worked example from the report (Section 4.2): input, engine result and formatter payload |

## Phase 3 results (language layer)

| Files | Script | Content |
| --- | --- | --- |
| `slm_benchmark.json` | `scripts/benchmark_slm.py` | The local model benchmark (qwen3:4b was chosen) |
| `parser_check_slm*.json` | `python -m scripts.check_parser` | Parser accuracy |
| `formatter_check_slm.json` | `python -m scripts.check_formatter` | The first formatter version on the 40 development scenarios |
| `cited_check_slm_<set>_<checker>.json` | `python -m scripts.check_cited` | Cited formatter and checker: acceptance, coverage, per sentence |
| `citation_audit_slm_<set>_<checker>.csv` | `python -m scripts.check_cited` | One row per sentence, with a column for a human verdict |
| `describe_check_slm_describe-dev.json` | `python -m scripts.check_describe` | Intent and describe topic accuracy |
| `checker_replay_check-1.6.json` | `python -m scripts.replay_checker` | Every stored model sentence checked again with checker 1.6 (no model calls) |

The checker version in each file name is the checker used at the time of that run.

## Formal evaluation

`eval/2026-11-08_main/` is the complete formal evaluation run (systems A, B and C on T1 to T4,
with the human T3 ratings). See [`docs/evaluation-report.md`](../docs/evaluation-report.md) and
the run's own [`summary.md`](eval/2026-11-08_main/summary.md).

## Not in the repository

These are created when the app runs and are git-ignored: `nesy_app.db` (accounts, chats and
runs), `llm_usage.json` (the Gemini daily counter), `llm_cache/` and `explain_cache/`, and
`exports/` (run exports, which hold users' questions).
