# Appendix F: code excerpts

Source: run manifest data/eval/2026-11-08_main/manifest.json; KB fingerprint 14d02d6863e40a65cc0ce8b82a98f21da5f6938087d4fd89630fa0578b01d686; checker check-1.6, parser prompts 1.3, schema 1.1.

Blank lines, docstrings and comments were removed to keep each excerpt short. `...` marks lines left out between ranges.

## F1. Lexical conflict resolution (forward chaining)

`engine/forward_engine.py`, lines 57-75, 172-180

Every detection rule gets a unique salience from its position in the sorted rule list; activations of one rule then fire in alphabetical order of their matched facts, never by fact creation time.

```python
def _inverted(text: str) -> tuple:
    return tuple(-ord(ch) for ch in text) + (1,)
class LexicalStrategy(DepthStrategy):
    def get_key(self, activation):
        content = sorted(
            type(f).__name__ + ":" + json.dumps(
                {str(k): v for k, v in f.items() if not str(k).startswith("__")},
                sort_keys=True)
            for f in activation.facts
        )
        return (activation.rule.salience, _inverted("|".join(content)))
...
def build_engine(kb) -> BaseEngine:
    attrs = {}
    for position, rule in enumerate(kb.detection_rules):
        name = "detect_" + rule.rule_id.replace("-", "_")
        attrs[name] = _make_detection_rule(rule, DETECTION_TOP - position)
    engine_class = type("NeSyEngine", (BaseEngine,), attrs)
    return engine_class(kb)
```

## F2. Grounding check in the parser

`language/parser.py`, lines 40, 122-145, 303-312

A phrase from the model is kept only if at least 60% of its content words occur in the user's own text (exact, stem, small typo or joined form); IDs and the goal itself are not evidence.

```python
GROUNDING_THRESHOLD = 0.6
...
def grounding_score(phrase: str, user_text: str) -> float:
    words = _content_words(phrase)
    if not words:
        return 0.0
    text_words = clean(user_text).split()
    text_stems = {_stem(w) for w in text_words}
    joined = "".join(text_words)
    def present(word: str) -> bool:
        if word in text_words or _stem(word) in text_stems:
            return True
        if len(word) >= 5 and word in joined:
            return True
        return len(word) >= 4 and any(
            len(t) >= 4 and SequenceMatcher(None, word, t).ratio() >= TOKEN_SIMILARITY
            for t in text_words)
    return round(sum(present(w) for w in words) / len(words), 3)
...
    def _check(self, raw: str, user_text: str, goal: Optional[str]) -> IndicatorTrace:
        score = grounding_score(raw, user_text)
        if is_id(raw, goal):
            return IndicatorTrace(raw=raw, action="dropped_id", output=[], grounding=score,
                                  note="ID or goal, not evidence")
        if score < GROUNDING_THRESHOLD:
            return IndicatorTrace(raw=raw, action="dropped_ungrounded", output=[], grounding=score,
                                  note=f"only {score:.0%} of its words appear in the user text")
```

## F3. Core of the sentence checker (check-1.6)

`language/cited_formatter.py`, lines 283-327, 346-347

A model sentence is accepted only if every ID, number, severity and confidence word and technical term it contains is in the facts it cites, and (from 1.6) every name beside an ID belongs to that ID.

```python
def _check_strict(text: str, cited_ids: List[str], all_facts: List[Fact]) -> SentenceCheck:
    by_id = {f.id: f for f in all_facts}
    cited = [by_id[i] for i in cited_ids if i in by_id]
    problems = []
    if not cited:
        return SentenceCheck(text=text, facts=cited_ids, ok=False, problems=["cites no fact"])
    def must_be_in(found, key, label):
        allowed = _union(cited, key)
        for x in sorted(set(found) - allowed):
            problems.append(f"{label} {x} is not in the cited facts")
    must_be_in({"A" + m.group(1) for m in _OWASP.finditer(text)}, "ids", "ID")
    must_be_in(_TECHNIQUE.findall(text), "techniques", "technique")
    must_be_in({c.upper() for c in _CVE.findall(text)}, "cves", "CVE")
    must_be_in(_RULE.findall(text), "rule_ids", "rule")
    must_be_in({f"CWE-{int(n)}" for n in _CWE.findall(text)}, "cwes", "CWE")
    in_text = {n for f in cited for n in _DECIMAL.findall(f.text)}
    for x in sorted(set(_DECIMAL.findall(text)) - _union(cited, "numbers") - in_text):
        problems.append(f"number {x} is not in the cited facts")
    severities = {(m.group(1) or m.group(2)).upper() for m in _SEVERITY.finditer(text)}
    confidences = {(m.group(1) or m.group(2)).upper() for m in _CONFIDENCE.finditer(text)}
    must_be_in(severities, "severity", "severity")
    must_be_in(confidences, "confidence", "confidence")
    cited_text = " ".join(f.text for f in cited).lower()
    cited_flat = cited_text.replace("-", "")
    for term in sorted(set(_TERM.findall(text))):
        t = term.lower()
        if (t in GENERAL_TERMS or _OWASP.fullmatch(term) or _TECHNIQUE.fullmatch(term)
                or _CVE.fullmatch(term) or _RULE.fullmatch(term) or _CWE.fullmatch(term)):
            continue
        if _FACT_ID.fullmatch(term):
            continue
        forms = ACRONYMS.get(t, (t,)) + ((t[:-1],) if t.endswith("s") and len(t) > 3 else ())
        if any(e in cited_text or e.replace("-", "") in cited_flat for e in forms):
            continue
        problems.append(f"term {term} is not in the cited facts")
    problems.extend(kb_names.current().pairing_problems(text))
...
    problems = sorted(set(problems))
    return SentenceCheck(text=text, facts=cited_ids, ok=not problems, problems=problems)
```
