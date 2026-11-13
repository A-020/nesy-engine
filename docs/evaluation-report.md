# Formal evaluation report

Gantt row 14, objective O3. Run folder: [`data/eval/2026-11-08_main/`](../data/eval/2026-11-08_main/).
The generated results, with every table, are in that folder's
[`summary.md`](../data/eval/2026-11-08_main/summary.md). This report explains the design, the
results and their limits.

## Contents

1. [Question and systems](#1-question-and-systems)
2. [Test sets](#2-test-sets)
3. [Procedure](#3-procedure)
4. [Scoring](#4-scoring)
5. [Results](#5-results)
6. [Reading the results](#6-reading-the-results)
7. [Limitations](#7-limitations)
8. [Reproducing the scores](#8-reproducing-the-scores)

## 1. Question and systems

Does grounding a language model in a knowledge base and an inference engine give answers that
are more accurate, more stable and easier to verify than the same or a larger model alone?

| System | What answers | Model |
| --- | --- | --- |
| A, hybrid | `NeSyService.ask()`: parser, engine, cited formatter, checker | qwen3:4b, `think=False` |
| B, standalone small model | The baseline prompt alone | qwen3:4b |
| C, standalone large model | The same baseline prompt alone | gemini-3.5-flash-lite |

B and C receive the same prompt (`evaluation/baseline.py`, version `baseline-1.0`) through the
Phase 3 providers with temperature 0 and seed 42; Gemini also goes through its quota counter and pacing. B has
the same output cap as A's largest formatter call (1200 tokens). The JSON schema fixes only the
shape of the reply (`owasp_categories`, `mitre_techniques`, `mitigations`, `explanation`).

The prompt contains no example ID. An early draft said "written like T1000", and qwen3:4b then
answered a made-up question with exactly T1000. The examples were removed before any run, and a
test keeps every example ID out of the prompt.

Versions (from `manifest.json`): checker check-1.6, cited formatter cite-1.3, describe prompt
describe-1.0, parser prompts 1.3, schema 1.1, KB fingerprint `14d02d68...`, explanation and
model caches off.

## 2. Test sets

| Set | Content | Runs |
| --- | --- | --- |
| T1 accuracy | The 31 held-out scenarios (`data/test_scenarios.json`): single, multi, informal, negative and out-of-scope groups | Once per system |
| T2 determinism | 10 scenarios: every third in ID order (first ten picks), then round robin over the groups: T01, T16, T22, T28, T04, T19, T25, T07, T10, T13 | 5 runs each for A and B; C the first 5 scenarios, 4 extra runs each (run 1 is its T1 answer) |
| T3 explainability | The T1 answers of the 10 T2 scenarios (30 answers, no new calls) | Objective citation share and a blind human rating |
| T4 paraphrase | `data/eval/t4_paraphrases.json`: 3 paraphrases of each T2 scenario | A and B all 3; C one, rotating P1, P2, P3 |

The T2 selection and the T4 paraphrases were fixed and committed (4af279d) before any run.
System C needed 61 Gemini calls (31 + 20 + 10) at 20 a day, so it ran over four quota windows.

## 3. Procedure

The runner (`evaluation/runner.py`, `scripts/formal_eval.py`) applies these rules:

- An item is done only when its answer is saved in `answers.jsonl`. Every model call is logged in
  `raw.jsonl`.
- The Gemini quota stops system C cleanly; the other systems continue. A provider failure does
  not mark an item done, so the next session retries it. Three failures in a row stop that system.
- A session refuses to start if the versions, KB fingerprint, models, settings, cache flags,
  prompt hash or test sets differ from the first session.
- A reply that stays invalid after its retry is a finished answer with no conclusion, counted as
  an invalid output.

Sessions (all from a clean working tree):

| Date (Malaysia time) | Sessions | What was answered |
| --- | --- | --- |
| 2026-11-08 | 1 and 2 | C: T1 T01 to T20, then a clean stop at the quota. A and B: all of T1, T2 and T4 (111 answers each) |
| 2026-11-10, 04:08 | 3 | C: 20 more answers (40 of 61) |
| 2026-11-10, 16:33 | 4 and 5 | C: 20 more answers (60 of 61) |
| 2026-11-11, 19:37 | 6 and 7 | C: the last answer (61 of 61) |
| 2026-11-12 | none | T3 human ratings received |

Gemini returned HTTP 503 (high demand) on 5 of its 66 calls. Each was retried in a later session
and answered; none counted against the quota. B had no failed call, retry or invalid reply. In
total `raw.jsonl` holds 521 calls (A 344, B 111, C 66).

## 4. Scoring

A **conclusion** is a set of OWASP Top 10:2021 IDs:

- A: the engine's findings for an assessment; the proven categories for a verify question; the
  empty set for describe, out of scope and parse errors.
- B and C: the valid IDs in `owasp_categories`.

T1 reports precision, recall and F1 (micro, and macro over the categories present), exact match,
invalid IDs and wrong ID-name pairs by the checker 1.6 rule with the KB names. The rule does not
judge a name found in no KB entry; a technique ID outside the KB subset is counted as unjudged.

T3 reports two citation shares: strict (A: the sentence cites a KB fact; B and C: a URL or a
numbered reference) and the weaker ID mention.

The further T1 analysis (`evaluation/analysis.py`) adds McNemar's exact test on exact match, a
paired bootstrap of micro F1, an error analysis and the answer time.

## 5. Results

### 5.1 T1 accuracy (31 scenarios)

| System | Micro P | Micro R | Micro F1 | Macro F1 | Exact match | Invalid IDs | Wrong pairs | Unjudged |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A hybrid | 0.909 | 0.909 | 0.909 | 0.898 | 0.806 | 0 | 0 | 0 |
| B qwen3:4b | 0.127 | 0.636 | 0.211 | 0.206 | 0.129 | 0 | 76 | 40 |
| C Gemini | 0.875 | 0.849 | 0.862 | 0.874 | 0.806 | 0 | 0 | 11 |

### 5.2 T1 significance

McNemar's exact test on exact match (only scenarios where one system is exact and the other is
not count):

| Pair | Both exact | Only A exact | Only the other exact | Neither | Exact p |
| --- | --- | --- | --- | --- | --- |
| A vs B | 3 | 22 | 1 | 5 | 5.7e-06 |
| A vs C | 19 | 6 | 6 | 0 | 1.000 |

Paired bootstrap of micro F1 (10,000 resamples of the 31 scenarios, seed 20261114, percentile
95% interval):

| Measure | Estimate | 95% interval | Resamples with difference at or below 0 |
| --- | --- | --- | --- |
| A | 0.909 | 0.830 to 0.971 | |
| B | 0.211 | 0.163 to 0.263 | |
| C | 0.862 | 0.761 to 0.952 | |
| A minus B | 0.698 | 0.622 to 0.771 | 0.0% |
| A minus C | 0.048 | -0.093 to 0.178 | 26.5% |

A is clearly more accurate than B. A and C cannot be told apart on these 31 scenarios.

### 5.3 T1 error analysis

A's errors are classified by fixed rules from the stored parser and engine output, in this
order: wrong intent; an expected indicator that is in the KB but did not reach the engine (parser,
missed phrase); a false finding triggered by an indicator the scenario does not state (parser,
wrong phrase); an expected indicator missing from the KB (KB coverage); otherwise rule design.

| Scenario | Expected | A's conclusion | Cause | What happened |
| --- | --- | --- | --- | --- |
| T02 | A01 | none | parser, missed phrase | The mapping model chose "missing access control", but the parser's guard rejected it as a stated protection |
| T15 | A10 | A03, A10 | parser, wrong phrase | "loads any link a customer pastes" was mapped to "unsanitised input", which fired A03-R4 |
| T18 | A03, A09 | A09 | parser, missed phrase | The query concatenation phrase was mapped to "no logging", so "user input in query" never reached the engine |
| T19 | A06, A10 | A06 | parser, missed phrase | The URL fetching phrase was not extracted |
| T27 | none | A09 | parser, wrong phrase | Daily log review and alerting were mapped to "no logging" and "no alerting" |
| T29 | none | A07 | parser, wrong phrase | Account lockout and mandatory MFA were mapped to "no rate limiting" and "no mfa" |

All six errors start in the parser, the only step where a language model reads the question.
Every expected indicator exists in the KB, and the rules for the missed indicators (A01-R3,
A03-R5, A10-R2) were confirmed in Neo4j. The rules did what they were written to do with the
indicators they received. Three errors (T02, T27, T29) are polarity mistakes.

| Scenario | Expected | C's conclusion | Kind |
| --- | --- | --- | --- |
| T06 | A03 | A03, A05 | extra category |
| T14 | A09 | A07 | wrong category (read as brute force, not missing alerting) |
| T17 | A01, A05 | A01, A07 | wrong category (default credentials under A07) |
| T20 | A04, A08 | A08 | missed category |
| T21 | A02, A05, A07 | A02, A07 | missed category (open port mentioned but not listed) |
| T25 | A05, A06 | A06, A07 | wrong category (default credentials under A07) |

Four of C's six errors involve A05. The OWASP Top 10:2021 text lists default passwords under both
A05 and A07, so T17 and T25 are disagreements with the label rather than clear mistakes. The
labels and A's KB both use A05, which favours A on these two scenarios.

### 5.4 T1 answer time

| System | Part | n | Median | 90th percentile |
| --- | --- | --- | --- | --- |
| A | total | 31 | 14.45 s | 22.28 s |
| A | parse | 31 | 4.31 s | 6.05 s |
| A | engine | 30 | 40 ms | 47 ms |
| A | explain | 30 | 9.39 s | 18.31 s |
| B | total | 31 | 14.29 s | 21.69 s |
| C | total | 31 | 6.03 s | 13.80 s |

The 90th percentile is nearest-rank. The engine takes about 40 ms; almost all of A's time is the
local model. A's engine and explain rows have 30 answers because T31 was out of scope after
parsing. C's times include the runner's Gemini pacing (10 requests a minute) and network time.

### 5.5 T2 determinism

| System | Scenarios with 5 runs | Same conclusion | Same wording | Same result_hash |
| --- | --- | --- | --- | --- |
| A | 10 | 10 | 8 | 10 |
| B | 10 | 10 | 10 | n/a |
| C | 5 | 5 | 5 | n/a |

### 5.6 T4 paraphrase stability

| System | Scenarios | All paraphrases same as original | Paraphrases same |
| --- | --- | --- | --- |
| A | 10 | 5 | 23 of 30 |
| B | 10 | 3 | 18 of 30 |
| C | 10 | 10 | 10 of 10 |

### 5.7 T3 explainability

Objective part, on the T1 answers of the 10 T2 scenarios:

| System | Sentences | Strict citation share | ID mention share |
| --- | --- | --- | --- |
| A | 69 | 1.000 | 0.304 |
| B | 31 | 0.000 | 0.226 |
| C | 13 | 0.000 | 0.231 |

Human ratings: 8 raters (codes only) rated the 30 blind answers (seed 20261108) from 1 (strongly
disagree) to 5 (strongly agree). n is 10 answers times 8 raters per system.

| System | Traceable mean (SD) | Verifiable mean (SD) | Clear mean (SD) |
| --- | --- | --- | --- |
| A hybrid | 4.338 (0.941) | 4.450 (0.980) | 4.350 (0.943) |
| B qwen3:4b | 3.875 (0.960) | 3.712 (1.203) | 4.225 (0.993) |
| C Gemini | 3.663 (0.941) | 3.888 (0.981) | 4.162 (1.012) |

Krippendorff's alpha (ordinal, 30 answers, 240 ratings each): Traceable 0.097, Verifiable 0.119,
Clear -0.028. Every answer has 8 ratings on every statement. The alpha code reproduces the
published worked example of Krippendorff (2011): nominal 0.743, ordinal 0.815, interval 0.849.

## 6. Reading the results

- **Accuracy.** A and C have the same exact match (25 of 31 each). A's micro F1 is 0.048 higher,
  but the bootstrap interval for the difference includes zero and McNemar gives p = 1. These
  figures do not show that A is more accurate than Gemini. A is far more accurate than the same
  small model alone (B).
- **Where A fails.** Every error is in the parser, none in the KB or the rules. Improving the
  parser's handling of polarity (a protection read as a weakness, and the reverse) is the clearest
  route to better accuracy. On the negative scenarios C did better than A.
- **Hallucination.** A and C both have 0 wrong pairs (11 of C's pairs could not be judged). B has
  76: it lists 5.4 categories on average, including all ten on T01 and on the negative T26, with
  IDs and names mismatched. B is deterministic but mostly wrong, so determinism alone says nothing
  about correctness.
- **Determinism and stability.** A's conclusion and `result_hash` are identical over 5 runs. Its
  wording differed on T07 and T13 (cause not investigated). Under paraphrase A kept its
  conclusion on 23 of 30, C on all 10 it ran; C ran one paraphrase per scenario, so this
  comparison is weak, but on these figures Gemini is more stable under paraphrase. A's conclusion
  is deterministic only for the same text (T01 P3 was read as out of scope, T22 P3 as a verify
  question, T28 P1 and P2 gave a false A03).
- **Explainability.** A cites a KB fact in every sentence, by design. Raters gave A the highest
  mean on all three statements, most clearly on Verifiable and Traceable. Per rater, A's mean was
  above C's for 7 of 8 raters on Verifiable, 6 of 8 on Traceable and 5 of 8 on Clear. Agreement
  between raters was poor (alpha well below the usual 0.667), so the means show a tendency, not a
  firm result.
- **Time.** A takes about as long as B (both run qwen3:4b locally); the engine adds about 40 ms.

## 7. Limitations

- 31 scenarios is a small set; the bootstrap intervals are wide.
- The held-out scenarios and the paraphrases were written by Claude, and T1 was already used in
  Phase 3, so the set is not fully independent.
- The wrong-pair rule is lexical and counts distinct problems per answer, including one-word
  matches (such as "insecure" beside A01).
- Ratings are ordinal; the mean and SD were reported as requested, but medians or a rank test
  would suit the scale better. No significance test was run on the ratings.
- The raters did not know which system wrote an answer, but A's answers look different (a summary
  with numbered citations and a source list), so the rating was blind to the name, not the style.
- C's answer times include pacing and network time.
- `t3_key/answer_key.json` is in the repository. The rating is finished, so it no longer needs to
  be hidden.

## 8. Reproducing the scores

Scoring needs no model and no Neo4j. From the project root, with the virtual environment active:

```powershell
python -m scripts.formal_eval score --name main
python -m pytest tests/test_formal_eval.py tests/test_t3_ratings.py tests/test_eval_analysis.py -q
```

To run a new evaluation (Neo4j and Ollama running; Gemini uses the daily quota):

```powershell
$env:EXPLAIN_CACHE='false'; $env:LLM_CACHE='false'    # the run refuses to start otherwise
python -m scripts.formal_eval run --name <name> --systems A B --tests T1 T2 T4
python -m scripts.formal_eval run --name <name> --systems C --tests T1 T2 T4
```

Files in the run folder:

| File | Content |
| --- | --- |
| `manifest.json` | Versions, models, settings and every session |
| `raw.jsonl` | One line per model call |
| `answers.jsonl` | One line per finished answer (what resuming reads) |
| `kb_names.json` | The KB names used by the wrong-pair rule |
| `results_T1.csv` to `results_T4.csv` | Per item results |
| `results_T1_significance.csv`, `results_T1_bootstrap.csv`, `results_T1_errors.csv`, `results_T1_timing.csv` | The further T1 analysis |
| `error_notes.json` | The author's reading of each T1 error (changes no figure) |
| `results_T3_ratings.csv` | Each rating, per answer and statement |
| `t3_packet/`, `t3_key/`, `t3_ratings/` | The blind packet, its key and the raters' responses |
| `summary.md` | Every table, generated by `score` |
