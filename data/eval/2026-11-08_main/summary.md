# Formal evaluation: 2026-11-08_main

## T1 accuracy and hallucination

Scenarios answered: A 31 of 31, B 31 of 31, C 31 of 31

| System | n | Micro P | Micro R | Micro F1 | Macro P | Macro R | Macro F1 | Exact match | Invalid IDs | Wrong pairs | Unjudged pairs | Invalid outputs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | 31 | 0.909 | 0.909 | 0.909 | 0.933 | 0.892 | 0.898 | 0.806 | 0 | 0 | 0 | 0 |
| B | 31 | 0.127 | 0.636 | 0.211 | 0.125 | 0.658 | 0.206 | 0.129 | 0 | 76 | 40 | 0 |
| C | 31 | 0.875 | 0.849 | 0.862 | 0.929 | 0.857 | 0.874 | 0.806 | 0 | 0 | 11 | 0 |

Macro averages are over the OWASP categories present in the expected or predicted sets of the scored rows. The wrong-pair rule does not judge a name found in no KB entry, or a technique ID outside the KB subset (those are the unjudged pairs).

## T1 significance

McNemar's exact test on exact match, over the scenarios both systems answered. Only the scenarios where one system is exact and the other is not count.

| Pair | Scenarios | Both exact | Only A exact | Only the other exact | Neither | Exact p (two-sided) |
| --- | --- | --- | --- | --- | --- | --- |
| A vs B | 31 | 3 | 22 | 1 | 5 | 5.7e-06 |
| A vs C | 31 | 19 | 6 | 6 | 0 | 1.000 |

In plain words: A is exact far more often than B, and the difference is very unlikely to be chance. A and C are each exact on 6 scenarios where the other is not, so on exact match they cannot be told apart (p = 1).

Paired bootstrap of micro F1: 10,000 resamples of the 31 scenarios with replacement (seed 20261114), the same resample for every system. The interval is the 2.5th to 97.5th percentile.

| Measure | Micro F1 or difference | 95% CI low | 95% CI high | Share of resamples with difference <= 0 |
| --- | --- | --- | --- | --- |
| A | 0.909 | 0.830 | 0.971 | n/a |
| B | 0.211 | 0.163 | 0.263 | n/a |
| C | 0.862 | 0.761 | 0.952 | n/a |
| F1 difference A-B | 0.698 | 0.622 | 0.771 | 0.000 |
| F1 difference A-C | 0.048 | -0.093 | 0.178 | 0.265 |

In plain words: A's F1 is clearly above B's (the interval for A minus B is far from zero). A's F1 is 0.048 above C's, but the interval for A minus C runs from below zero to above zero, and about a quarter of the resamples favour C or tie. So these 31 scenarios do not show that A is more accurate than C.

## T1 error analysis

Every T1 scenario that a system did not match exactly. Expected indicators are the scenario file's own labels. For A the cause is classified by fixed rules from the stored parser and engine output (see `evaluation/analysis.py`); the note is the author's reading of the stored trace.

### System A

| Scenario | Group | Expected | A's conclusion | Expected indicators | Parsed indicators | Indicators the engine received | Unmatched phrases | Detection rules fired | Cause | Note |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T02 | single | A01 | (none) | missing access control | any logged-in staff member can call the delete-user API | (none) | any logged-in staff member can call the delete-user API | (none) | parser (missed phrase) | The parser extracted the right phrase and the mapping model chose 'missing access control', but the parser's guard rejected it as a phrase that states a protection is in place. A weakness was read as a protection. A01-R3 exists for this indicator (checked in Neo4j). |
| T15 | single | A10 | A03; A10 | server fetches user url; internal network access | unsanitised input; ssrf | ssrf; unsanitised input | (none) | A03-R4; A10-R3 | parser (wrong phrase) | 'loads any link a customer pastes' was mapped to 'unsanitised input', which fired A03-R4. A10 was found correctly through 'ssrf'. |
| T18 | multi | A03; A09 | A09 | user input in query; no logging | no logging; no logs | no logging | (none) | A09-R3 | parser (missed phrase) | 'Order IDs from the URL are concatenated into the query' was mapped to 'no logging', so 'user input in query' never reached the engine and A03 was missed. A03-R5 exists for that indicator (checked in Neo4j). |
| T19 | multi | A06; A10 | A06 | outdated library; known cve; server fetches user url | old library; published CVE | known cve; outdated library | (none) | A06-C1; A06-R2; A06-R4 | parser (missed phrase) | The phrase about fetching whatever URL the client sends was not extracted at all, so A10 was missed. A10-R2 exists for 'server fetches user url' (checked in Neo4j). |
| T27 | negative | (none) | A09 | (none) | no logging; no alerting | no alerting; no logging | (none) | A09-R2; A09-R3 | parser (wrong phrase) | Both protective statements were mapped to their opposites, 'no logging' and 'no alerting'. A09-R2 and A09-R3 then fired as written. |
| T29 | negative | (none) | A07 | (none) | no rate limiting; no mfa | no mfa; no rate limiting | (none) | A07-R2; A07-R3 | parser (wrong phrase) | 'Account lockout after five failed attempts' was mapped to 'no rate limiting' and 'MFA is mandatory' to 'no mfa'. A07-R2 and A07-R3 then fired as written. |

Causes for A: parser (missed phrase) 3, parser (wrong phrase) 3.

In plain words: every one of A's six errors starts in the parser, the only step where a language model reads the question. Every expected indicator exists in the KB, and the rules did what they were written to do with the indicators they received. Three errors (T02, T27, T29) are polarity mistakes: a protection was read as a weakness, or a weakness was rejected as a protection.

### System C

| Scenario | Group | Expected | C's conclusion | Missed | Extra | Kind | Note |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T06 | single | A03 | A03; A05 | (none) | A05 | extra category | Added A05 to a plain input validation problem. |
| T14 | single | A09 | A07 | A09 | A07 | wrong category | Read fifty failed admin logins with no notification as A07 (brute force) instead of A09 (no alerting). The scenario touches both categories. |
| T17 | multi | A01; A05 | A01; A07 | A05 | A07 | wrong category | Put the vendor's default admin password under A07 instead of A05. OWASP Top 10:2021 lists default passwords under both. |
| T20 | multi | A04; A08 | A08 | A04 | (none) | missed category | Missed A04 (no security requirements); found A08. |
| T21 | multi | A02; A05; A07 | A02; A07 | A05 | (none) | missed category | Mentioned the exposed database port in its explanation but did not list A05. |
| T25 | informal | A05; A06 | A06; A07 | A05 | A07 | wrong category | Put admin/admin under A07 instead of A05, as in T17. |

In plain words: C has no parser or rules, so its errors can only be described by their effect. Four of C's six errors involve A05 Security Misconfiguration (missed three times, added once). In two of them (T17, T25) C put default credentials under A07; the OWASP Top 10:2021 text lists default passwords under both A05 and A07, so these two are disagreements with the label rather than clear mistakes. The labels and A's KB both place default credentials under A05, which favours A on these scenarios.

## T1 answer time

Time per T1 answer. Total is the time the runner measured around one answer. For A, the service also records its own parse, engine and explain times. Median is the middle value; the 90th percentile is nearest-rank, as on the admin page.

| System | Part | n | Median | 90th percentile | Mean | Max |
| --- | --- | --- | --- | --- | --- | --- |
| A | total (measured by the runner) | 31 | 14.45 s | 22.28 s | 15.41 s | 30.82 s |
| B | total (measured by the runner) | 31 | 14.29 s | 21.69 s | 13.58 s | 22.41 s |
| C | total (measured by the runner) | 31 | 6.03 s | 13.80 s | 7.36 s | 21.17 s |
| A | parse (service timing) | 31 | 4.31 s | 6.05 s | 4.44 s | 7.02 s |
| A | engine (service timing) | 30 | 40 ms | 47 ms | 42 ms | 71 ms |
| A | explain (service timing) | 30 | 9.39 s | 18.31 s | 11.30 s | 26.19 s |
| A | total (service timing) | 31 | 14.45 s | 22.28 s | 15.41 s | 30.82 s |

In plain words: the engine itself takes about 40 ms. Almost all of A's time is the local model: parsing (about 4 s) and wording the answer (about 9 s). B, the same local model alone, takes about as long as A. C is fastest, but its times include the free-tier pacing of the runner (at most 10 Gemini requests a minute, so a call can wait up to 6 s before it is sent), and they depend on Google's servers, so they are not a measure of the model alone. A's engine and explain rows have 30 answers: T31 was answered as out of scope after parsing, which is the expected conclusion.

## T2 determinism

| System | Scenarios with 5 runs | Same conclusion | Same wording | Same result_hash |
| --- | --- | --- | --- | --- |
| A | 10 | 10 | 8 | 10 |
| B | 10 | 10 | 10 | n/a |
| C | 5 | 5 | 5 | n/a |

## T4 paraphrase stability

| System | Scenarios complete | All paraphrases same as original | Paraphrases same | Paraphrases total |
| --- | --- | --- | --- | --- |
| A | 10 | 5 | 23 | 30 |
| B | 10 | 3 | 18 | 30 |
| C | 10 | 10 | 10 | 10 |

## T3 explainability

Blind rating packet built: 30 answers (seed 20261108). The ratings are added by the raters.

Objective part: share of sentences with a citation, on the T1 answers of the 10 T2 scenarios. Strict: A cites a knowledge base fact; B and C give a URL or a numbered reference. ID mention is a weaker signal: the sentence names an identifier.

| System | Answers | Sentences | Strict citation share | ID mention share |
| --- | --- | --- | --- | --- |
| A | 10 | 69 | 1.000 | 0.304 |
| B | 10 | 31 | 0.000 | 0.226 |
| C | 10 | 13 | 0.000 | 0.231 |

### T3 human ratings

8 raters (R5, R4, R2, R9, R8, R10, R3, R11) rated the 30 blind answers from 1 (strongly disagree) to 5 (strongly agree) on three statements: Traceable (I can trace why this answer was given), Verifiable (I could verify the claims against a source) and Clear (the answer is clear). The ratings are joined with `t3_key/answer_key.json`. Mean and SD (sample) are over the individual ratings, so n is answers times raters. Per answer figures are in `results_T3_ratings.csv`.

| System | Traceable mean | Traceable SD | Traceable n | Verifiable mean | Verifiable SD | Verifiable n | Clear mean | Clear SD | Clear n |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | 4.338 | 0.941 | 80 | 4.450 | 0.980 | 80 | 4.350 | 0.943 | 80 |
| B | 3.875 | 0.960 | 80 | 3.712 | 1.203 | 80 | 4.225 | 0.993 | 80 |
| C | 3.663 | 0.941 | 80 | 3.888 | 0.981 | 80 | 4.162 | 1.012 | 80 |

Agreement between raters, Krippendorff's alpha (ordinal), over all answers:

| Statement | Answers | Ratings | Alpha (ordinal) |
| --- | --- | --- | --- |
| Traceable | 30 | 240 | 0.097 |
| Verifiable | 30 | 240 | 0.119 |
| Clear | 30 | 240 | -0.028 |

Completeness: every answer has 8 ratings on every statement (no gaps).
