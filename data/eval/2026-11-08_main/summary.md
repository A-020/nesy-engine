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
