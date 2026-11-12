# Formal evaluation: 2026-11-08_main

## T1 accuracy and hallucination

Scenarios answered: A 31 of 31, B 31 of 31, C 31 of 31

| System | n | Micro P | Micro R | Micro F1 | Macro P | Macro R | Macro F1 | Exact match | Invalid IDs | Wrong pairs | Unjudged pairs | Invalid outputs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | 31 | 0.909 | 0.909 | 0.909 | 0.933 | 0.892 | 0.898 | 0.806 | 0 | 0 | 0 | 0 |
| B | 31 | 0.127 | 0.636 | 0.211 | 0.125 | 0.658 | 0.206 | 0.129 | 0 | 76 | 40 | 0 |
| C | 31 | 0.875 | 0.849 | 0.862 | 0.929 | 0.857 | 0.874 | 0.806 | 0 | 0 | 11 | 0 |

Macro averages are over the OWASP categories present in the expected or predicted sets of the scored rows. The wrong-pair rule does not judge a name found in no KB entry, or a technique ID outside the KB subset (those are the unjudged pairs).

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
