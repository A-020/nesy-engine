"""Knowledge transfer, step 2: cited explanation with deterministic checks.

    engine payload -> facts (code) -> model writes sentences citing facts
                   -> each sentence checked against ITS cited facts
                   -> failed sentences dropped, missing required facts repaired

The wording may differ between runs. The facts may not: every accepted
sentence is grounded in the facts it cites, and every required fact reaches
the final text (from the model, or by repair).

Sentence checks (against the cited facts only):
  1. Citation      at least one fact is cited
  2. Grounding     every OWASP ID, technique, CVE, rule ID, decimal number,
                   severity word, confidence word and technical term (an
                   acronym or a word with digits, such as AES-256) appears
                   in the cited facts
  3. Quantifiers   "all", "every", "both" or "each" with a severity or
                   confidence claim must cite the rating of EVERY finding,
                   and the claim must be true for each one
  4. Name pairing  (1.6) the words attached to a KB ID ("<name> (A08)",
                   "A08 <name>") must not be the name of a different KB entry
                   (language/kb_names.py)

Coverage: citing a fact is not enough. A required fact counts as covered
only if an accepted sentence citing it also EXPRESSES it (see expresses()).
In the first real run the model cited the A03 detection fact in "Your app
has three high-severity issues" without ever naming A03.

Limitation: the checks are lexical. They prove that IDs, numbers and terms
are grounded, not that every sentence's meaning is correct. A manual audit
of a sample (scripts/check_cited.py writes data/citation_audit.csv)
measures how often the checker accepts a sentence a human would reject.
"""
import json
import re
from typing import Dict, List, Literal, Optional, Set

from pydantic import BaseModel, ConfigDict

from language import kb_names
from language.facts import Fact, build_facts, facts_prompt, render_facts
from language.providers.base import LanguageProvider

PROMPT_VERSION = "cite-1.3"    # 1.1 = formatter v1, 1.2 = v2 (both frozen with results)
# Checker history: 1.0 strict citations; 1.1 sentence split, inline citations,
# acronyms; 1.2 expression-based coverage, citation completion within the same
# finding, plural terms, numbers from fact text, repair placement.
# 1.3 (formatter v2): value correction for severity and confidence, prefix
# stem matching, two-shared-words expression rule, ordered repairs, one
# targeted retry when most sentences write fact IDs as words.
# 1.4 (formatter v3): unsupported confidence clause removed from summary
# sentences, hyphen-insensitive terms (SHA-1 = sha1).
# 1.5 (describe intent): CWE IDs checked against the cited facts like other
# IDs (CWE-79 no longer passes because "cwe-798" contains it); "CWE" and
# "NVD" are general terms; coverage rules for the describe fact kinds.
# Assess and verify facts contain no CWE IDs, so their checks are unchanged.
# 1.6 (Phase 4 defect, 2026-11-08): ID-name pairing. A KB ID beside the name of a
# DIFFERENT KB entry is rejected ("Security Logging and Monitoring Failures (A08)"
# was accepted by 1.5 because A08 was in the cited fact). Names from the KB snapshot
# (language/kb_names.py). Prompts unchanged.
CHECKER_VERSION = "check-1.6"
MAX_SENTENCES = 30

SYSTEM = """You explain a web application security analysis to a developer who is not
a security expert. The analysis was made by a rule-based engine and is given
to you as numbered facts (F1, F2, ...). You only explain these facts.

Rules:
1. Write short, plain sentences. Put each sentence in its own item, and list
   the IDs of the facts it is based on in "facts". Do not write fact IDs
   (F1, F2) inside the text itself.
2. Every name, ID, number, severity, confidence level and technical term in a
   sentence must come from the facts it cites. Add nothing from your own
   knowledge.
3. Cover every fact marked [required]. Optional facts may be used.
4. You may explain what a weakness means in everyday words, as long as you
   add no new technical facts.
5. Do not say "all" or "every" about findings unless the claim is true for
   each finding and you cite each finding's rating fact.
6. Copy severity and confidence levels exactly from the rating fact. Each
   finding has its own confidence level.
7. A summary sentence states only the overall severity, the composite score
   and the number of findings. Never give a confidence level in a summary.
8. At most 250 words in total.

Example for the facts
  F1 [required]: Overall severity MEDIUM, composite score 5.0, 1 finding
  F2 [required]: A09 Logging Failures was detected by rule A09-R1
  F3 [required]: A09 severity MEDIUM, score 5.0, confidence HIGH
{"sentences": [
  {"text": "The overall severity is medium, with a composite score of 5.0 from one finding.", "facts": ["F1"]},
  {"text": "Logging Failures (A09) was detected by rule A09-R1.", "facts": ["F2"]},
  {"text": "Its confidence is high, and it has medium severity with a score of 5.0.", "facts": ["F3"]}
]}

Return JSON only: {"sentences": [{"text": "...", "facts": ["F1", "F3"]}]}"""

RETRY_FACT_IDS = """Do not write fact IDs such as F1 or F2 inside the sentence text.
Write normal sentences and put the IDs only in the "facts" list. Return the full JSON again."""

_OWASP = re.compile(r"\bA(0[1-9]|10)(?::2021)?\b")
_TECHNIQUE = re.compile(r"\bT\d{4}(?:\.\d{3})?\b")
_CVE = re.compile(r"\bCVE-\d{4}-\d{4,7}\b", re.IGNORECASE)
_RULE = re.compile(r"\bA\d{2}-[RC]\d+\b")
_CWE = re.compile(r"\bCWE[-\s]?(\d{1,4})\b", re.IGNORECASE)
_DECIMAL = re.compile(r"(?<!\d)(?<!\d\.)(\d{1,2}\.\d)(?!\d)(?!\.\d)")
_LEVEL = r"(none|low|medium|high|critical)"
_SEVERITY = re.compile(rf"\b{_LEVEL}[\s-]+(?:severity|risk)\b|\bseverity\s*(?:of|is|level|:)?\s*{_LEVEL}\b",
                       re.IGNORECASE)
_CONFIDENCE = re.compile(rf"\b{_LEVEL}[\s-]+confidence\b|\bconfidence\s*(?:of|is|level|:)?\s*{_LEVEL}\b",
                         re.IGNORECASE)
_QUANTIFIER = re.compile(r"\b(all|every|both|each)\b", re.IGNORECASE)
# An acronym (TLS, AES) or a word containing digits (AES-256, RSA-2048).
_TERM = re.compile(r"\b(?=[A-Za-z0-9-]*[A-Z]{2})[A-Za-z][A-Za-z0-9-]*\b|\b[A-Za-z]+-?\d+[A-Za-z0-9-]*\b")
GENERAL_TERMS = {"owasp", "mitre", "att", "ck", "cve", "cves", "cvss", "id", "ids", "kb", "ok",
                 "cwe", "cwes", "nvd"}
# Acronyms accepted when the cited facts use the full term.
ACRONYMS = {"mfa": ("multi-factor", "multi factor", "mfa"),
            "2fa": ("two-factor", "two factor", "multi-factor", "2fa", "mfa")}

_FACT_ID = re.compile(r"\bF\d+\b")
# Inline citations such as (F1), [F1, F3] or (F2 and F4)
_INLINE = re.compile(r"\s*[\(\[]\s*(F\d+(?:\s*(?:,|and|&)\s*F\d+)*)\s*[\)\]]")
_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])")

Source = Literal["model", "engine"]


class SentenceCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    facts: List[str]
    ok: bool
    problems: List[str]
    added_facts: List[str] = []     # citations completed by the checker (same finding only)
    corrections: List[str] = []     # level words replaced with the engine's value


class ExplainedSentence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    facts: List[str]
    source: Source          # "model" if written by the model, "engine" if repaired


class CitedExplanation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    sentences: List[ExplainedSentence]
    facts: List[Fact]
    checks: List[SentenceCheck]
    metrics: Dict[str, float]
    source: Literal["model", "fallback"]
    raw_output: str = ""
    latency_ms: int = 0
    error: Optional[str] = None
    error_kind: Optional[str] = None     # "provider" lets the router fall back (metadata only)


# ---------------- Sentence check ----------------

def _union(facts: List[Fact], key: str) -> Set[str]:
    out = set()
    for f in facts:
        out.update(f.values.get(key, []))
    return out


def check_sentence(text: str, cited_ids: List[str], all_facts: List[Fact]) -> SentenceCheck:
    """Strict check, then citation completion within the same finding.

    If the sentence fails only because a value sits in ANOTHER fact of the
    same finding (the model cited F7 but "TLS 1.0/1.1" is in F6), that fact
    is added to the citations. A value found in no fact of that finding,
    such as a wrong confidence level, is still rejected.
    """
    first = _check_strict(text, cited_ids, all_facts)
    if first.ok or not cited_ids:
        return first
    by_id = {f.id: f for f in all_facts}
    findings = {by_id[i].finding for i in cited_ids if i in by_id and by_id[i].finding}
    candidates = [f.id for f in all_facts if f.finding in findings and f.id not in cited_ids]
    current, best = list(cited_ids), first
    for cand in candidates:
        trial = _check_strict(text, current + [cand], all_facts)
        if len(trial.problems) < len(best.problems):
            current, best = current + [cand], trial
            if best.ok:
                added = [i for i in current if i not in cited_ids]
                return best.model_copy(update={"facts": current, "added_facts": added})
    corrected = (_strip_summary_confidence(text, cited_ids, all_facts, first)
                 or _correct_levels(text, cited_ids, all_facts, first))
    return corrected or first


_CONF_CLAUSE = re.compile(
    rf",?\s*(?:and\s+with|and|with)\s+(?:a\s+|an\s+)?{_LEVEL}[\s-]+confidence\b"
    rf"|,?\s*(?:and\s+with|and|with)\s+(?:a\s+)?confidence\s*(?:of|is|level|:)?\s*{_LEVEL}\b",
    re.IGNORECASE)


def _strip_summary_confidence(text: str, cited_ids: List[str], all_facts: List[Fact],
                              check: SentenceCheck) -> Optional[SentenceCheck]:
    """Summary correction: delete an unsupported confidence clause.

    The summary fact has no confidence, and findings can differ in
    confidence, so "...with a score of 8.5 and high confidence" cannot be
    corrected to one value. The clause is removed instead, and the change
    is recorded. Only when the sentence cites the summary fact and every
    problem is a confidence problem.
    """
    by_id = {f.id: f for f in all_facts}
    if not any(by_id[i].kind == "summary" for i in cited_ids if i in by_id):
        return None
    if not check.problems or not all(p.startswith("confidence ") for p in check.problems):
        return None
    new, n = _CONF_CLAUSE.subn("", text)
    if not n:
        return None
    new = re.sub(r"\s+([.,;:!?])", r"\1", new).strip()
    new = re.sub(r"[\s,]+(?:and|with)\s*([.!?])$", r"\1", new)      # no dangling "and."
    recheck = _check_strict(new, cited_ids, all_facts)
    if not recheck.ok or re.search(r"\b(?:and|with)[.!?]$", new):
        return None
    return recheck.model_copy(update={"corrections": ["removed unsupported confidence from summary"]})


_LEVEL_WORD = re.compile(r"\b(none|low|medium|high|critical)\b", re.IGNORECASE)


def _match_case(new: str, old: str) -> str:
    if old.isupper():
        return new.upper()
    return new.capitalize() if old[0].isupper() else new.lower()


def _correct_levels(text: str, cited_ids: List[str], all_facts: List[Fact],
                    check: SentenceCheck) -> Optional[SentenceCheck]:
    """Value correction: replace a wrong severity or confidence word.

    Only when (1) every problem is a wrong severity or confidence level,
    (2) the sentence is about exactly ONE finding, and (3) no "all" claim
    is involved. The level word is replaced with that finding's value from
    its rating fact, and the change is recorded. The corrected sentence must
    then pass the strict check.
    """
    if not check.problems or not all(p.startswith(("severity ", "confidence "))
                                     for p in check.problems):
        return None
    by_id = {f.id: f for f in all_facts}
    findings = {by_id[i].finding for i in cited_ids if i in by_id and by_id[i].finding}
    if len(findings) != 1 or _QUANTIFIER.search(text):
        return None
    finding = findings.pop()
    rating = next((f for f in all_facts if f.kind == "rating" and f.finding == finding), None)
    if rating is None:
        return None

    corrections, new = [], text
    for pattern, key in ((_CONFIDENCE, "confidence"), (_SEVERITY, "severity")):
        value = rating.values[key][0]
        for m in reversed(list(pattern.finditer(new))):
            phrase = m.group(0)
            word = _LEVEL_WORD.search(phrase)
            if word and word.group(1).upper() != value:
                fixed = (phrase[:word.start()] + _match_case(value, word.group(1))
                         + phrase[word.end():])
                new = new[:m.start()] + fixed + new[m.end():]
                corrections.append(f"{word.group(1).lower()} -> {value.lower()} {key}")

    cited = list(cited_ids) + ([rating.id] if rating.id not in cited_ids else [])
    recheck = _check_strict(new, cited, all_facts)
    if not recheck.ok or not corrections:
        return None
    return recheck.model_copy(update={
        "added_facts": [rating.id] if rating.id not in cited_ids else [],
        "corrections": sorted(corrections)})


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
    # A number may come from a fact's values (scores) or appear in its text
    # (a mitigation such as "Disable deprecated protocols (SSL, TLS 1.0/1.1)").
    in_text = {n for f in cited for n in _DECIMAL.findall(f.text)}
    for x in sorted(set(_DECIMAL.findall(text)) - _union(cited, "numbers") - in_text):
        problems.append(f"number {x} is not in the cited facts")

    severities = {(m.group(1) or m.group(2)).upper() for m in _SEVERITY.finditer(text)}
    confidences = {(m.group(1) or m.group(2)).upper() for m in _CONFIDENCE.finditer(text)}
    must_be_in(severities, "severity", "severity")
    must_be_in(confidences, "confidence", "confidence")

    cited_text = " ".join(f.text for f in cited).lower()
    cited_flat = cited_text.replace("-", "")          # "SHA-1" matches "sha1"
    for term in sorted(set(_TERM.findall(text))):
        t = term.lower()
        if (t in GENERAL_TERMS or _OWASP.fullmatch(term) or _TECHNIQUE.fullmatch(term)
                or _CVE.fullmatch(term) or _RULE.fullmatch(term) or _CWE.fullmatch(term)):
            continue
        if _FACT_ID.fullmatch(term):
            continue                       # reported separately in split_sentences
        forms = ACRONYMS.get(t, (t,)) + ((t[:-1],) if t.endswith("s") and len(t) > 3 else ())
        if any(e in cited_text or e.replace("-", "") in cited_flat for e in forms):
            continue                                       # "URLs" = "url", "SHA-1" = "sha1"
        problems.append(f"term {term} is not in the cited facts")

    # 1.6: an ID must carry its own name, not another KB entry's (language/kb_names.py)
    problems.extend(kb_names.current().pairing_problems(text))

    for f in cited:
        if f.kind == "verdict":
            problem = _verdict_problem(text, f)
            if problem:
                problems.append(problem)

    if _QUANTIFIER.search(text) and (severities or confidences):
        ratings = [f for f in all_facts if f.kind == "rating"]
        missing = [f.finding for f in ratings if f.id not in cited_ids]
        if missing:
            problems.append(f"'all' claim does not cite the rating of {', '.join(missing)}")
        for f in ratings:
            if severities and not severities <= set(f.values.get("severity", [])):
                problems.append(f"'all' claim: {f.finding} severity is {f.values['severity'][0]}")
            if confidences and not confidences <= set(f.values.get("confidence", [])):
                problems.append(f"'all' claim: {f.finding} confidence is {f.values['confidence'][0]}")

    problems = sorted(set(problems))
    return SentenceCheck(text=text, facts=cited_ids, ok=not problems, problems=problems)


def split_sentences(text: str, item_facts: List[str], known: Set[str]):
    """Split one model item into sentences and read inline citations.

    Returns (clean_text, cited_ids, problems) per sentence.
      - "(F1, F3)" markers become that sentence's citations and are removed.
      - A sentence without markers inherits the item's "facts" list.
      - A fact ID left as a word ("F3 states ...") is a problem.
    """
    out = []
    for raw in _SPLIT.split(text.strip()):
        inline = []
        for m in _INLINE.finditer(raw):
            inline.extend(_FACT_ID.findall(m.group(1)))
        clean = re.sub(r"\s+([.,;:!?])", r"\1", _INLINE.sub("", raw)).strip()
        if not clean:
            continue
        cited = list(dict.fromkeys(inline)) if inline else list(item_facts)
        problems = [f"cites unknown fact {i}" for i in cited if i not in known]
        cited = [i for i in cited if i in known]
        if _FACT_ID.search(clean):
            problems.append("fact ID written in the text")
        out.append((clean, cited, problems))
    return out


# ---------------- Expression check (coverage) ----------------

KIND_RANK = {"detected": 0, "rating": 1, "evidence": 2, "attack_path": 3,
             "mitigation": 4, "cves": 5,
             # describe kinds
             "topic": 0, "cat_severity": 1, "cwe_list": 2, "categories_of": 2, "signs": 2,
             "techniques_of": 3, "tactics_of": 3}

_STOP = {"a", "an", "the", "of", "in", "on", "to", "for", "and", "or", "with", "is", "are",
         "be", "all", "any", "by", "at", "from", "it", "this", "that", "your", "their", "its"}


def _stem(word: str) -> str:
    """Light stemmer for the expression check only (the parser keeps its own).
    disable/disabling -> disabl, logging -> log, policies -> polici."""
    if word.endswith("ies") and len(word) > 4:
        word = word[:-3] + "y"                 # policies -> policy
    for suffix in ("ing", "ed", "es", "ly", "s", "e"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 2:
            word = word[: -len(suffix)]
            break
    if len(word) > 3 and word[-1] == word[-2]:
        word = word[:-1]
    return word


def _same_stem(a: str, b: str) -> bool:
    """Equal stems, or a stem of 4+ letters that starts the other (fail / failur)."""
    if a == b:
        return True
    short, long_ = sorted((a, b), key=len)
    return len(short) >= 4 and long_.startswith(short)


def _words(text: str) -> List[str]:
    return [w for w in re.sub(r"[^a-z0-9]+", " ", text.lower()).split() if w not in _STOP]


def _shared(phrase: str, text: str) -> int:
    want = {_stem(w) for w in _words(phrase)}
    have = {_stem(w) for w in _words(text)}
    return sum(any(_same_stem(w, h) for h in have) for w in want)


def _share_present(phrase: str, text: str) -> float:
    want = {_stem(w) for w in _words(phrase)}
    return _shared(phrase, text) / len(want) if want else 0.0


def expresses(fact: Fact, text: str) -> bool:
    """Does the sentence actually STATE this fact, not just cite it?"""
    low = text.lower()
    v = fact.values
    if fact.kind == "summary":
        return any(x.lower() in low for x in v.get("severity", []) + v.get("numbers", []))
    if fact.kind == "none":
        return bool(re.search(r"\bno\b.*\b(vulnerab|issue|weakness|problem)", low))
    if fact.kind == "detected":
        return (any(re.search(rf"\b{i}\b", text) for i in v.get("ids", []))
                or any(_share_present(n, text) == 1.0 for n in v.get("phrases", [])))
    if fact.kind == "rating":
        return any(x.lower() in low for x in
                   v.get("severity", []) + v.get("numbers", []) + v.get("confidence", []))
    if fact.kind in ("evidence", "mitigation", "unmatched"):
        # Half the words, or at least two key words: "monitor for failed access
        # attempts" states "Log and alert on access control failures".
        return any(_share_present(p, text) >= 0.5 or _shared(p, text) >= 2
                   for p in v.get("phrases", []))
    if fact.kind == "attack_path":
        techs = v.get("techniques", [])
        return any(t in text for t in techs) or _share_present(" ".join(v.get("terms", [])), text) > 0
    if fact.kind == "cves":
        return any(c.lower() in low for c in v.get("cves", []))
    # ---- verify (backward chaining) kinds, Task 3.9 ----
    if fact.kind in ("verdict", "via", "unknown"):
        targets = v.get("ids", []) + v.get("techniques", []) + v.get("goals", [])
        return (any(t.lower() in low for t in targets)
                or any(_share_present(n, text) == 1.0 for n in v.get("phrases", [])))
    if fact.kind == "rule_met":
        return (any(r in text for r in v.get("rule_ids", []))
                or any(_share_present(p, text) >= 0.5 for p in v.get("phrases", [])))
    if fact.kind in ("missing", "evidence_given"):
        return any(_share_present(p, text) >= 0.5 or _shared(p, text) >= 2
                   for p in v.get("phrases", []))
    # ---- describe (knowledge lookup) kinds ----
    if fact.kind == "topic":
        targets = v.get("ids", []) + v.get("techniques", []) + v.get("goals", []) + v.get("cwes", [])
        return (any(re.search(rf"(?<![\w-]){re.escape(t)}(?![\w-])", text, re.IGNORECASE)
                    for t in targets)
                or any(_share_present(n, text) == 1.0 for n in v.get("phrases", [])))
    if fact.kind == "cat_severity":
        return any(x.lower() in low for x in v.get("severity", []) + v.get("numbers", []))
    if fact.kind == "cwe_list":
        # Every listed CWE must be written: a partial list states a different fact.
        found = {f"CWE-{int(n)}" for n in _CWE.findall(text)}
        return set(v.get("cwes", [])) <= found
    if fact.kind in ("techniques_of", "categories_of"):
        # Each listed item must appear, by its ID or by its full name.
        return all(re.search(rf"\b{re.escape(p.split('|')[0])}\b", text)
                   or _share_present(p.split("|")[1], text) == 1.0
                   for p in v.get("pairs", []))
    if fact.kind == "tactics_of":
        return all(_share_present(n, text) == 1.0 for n in v.get("phrases", []))
    if fact.kind == "signs":
        phrases = v.get("phrases", [])
        hits = sum(_share_present(p, text) >= 0.5 or _shared(p, text) >= 2 for p in phrases)
        return bool(phrases) and hits * 2 >= len(phrases)
    return False


# ---------------- Verdict polarity (verify, Task 3.9) ----------------

_NOT_PROVEN_CUES = {"not", "cannot", "isn", "unproven", "insufficient", "doesn", "don",
                    "nothing", "lacks", "lacking", "unconfirmed", "no"}
_PROVEN_DENIAL = {"not", "cannot", "isn", "unproven", "insufficient", "doesn", "don",
                  "unconfirmed", "lacks", "lacking"}


def _verdict_problem(text: str, verdict: Fact) -> Optional[str]:
    """A sentence citing the verdict must keep its polarity.

    Not proven: the sentence must say so (not, cannot, no evidence ...).
    Proven: the sentence must not deny it. The words of KB indicators such as
    "no mfa" are removed first, so evidence wording is not read as denial.
    """
    words = set(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())
    proven = verdict.values.get("polarity", ["proven"])[0] == "proven"
    if not proven and not (words & _NOT_PROVEN_CUES):
        return "verdict: the goal is NOT proven, but the sentence does not say so"
    if proven:
        evidence = set(" ".join(verdict.values.get("evidence_words", [])).split())
        if (words - evidence) & _PROVEN_DENIAL:
            return "verdict: the goal IS proven, but the sentence denies it"
    return None


# ---------------- Formatter ----------------

class CitedFormatter:
    def __init__(self, provider: LanguageProvider):
        self.provider = provider

    def schema(self, facts: List[Fact]) -> dict:
        return {
            "type": "object",
            "properties": {
                "sentences": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "text": {"type": "string"},
                            "facts": {"type": "array",
                                      "items": {"type": "string", "enum": [f.id for f in facts]}},
                        },
                        "required": ["text", "facts"],
                    },
                }
            },
            "required": ["sentences"],
        }

    @staticmethod
    def _validator(facts: List[Fact]):
        known = {f.id for f in facts}

        def validate(text: str):
            try:
                data = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ValueError(f"not valid JSON: {exc.msg}")
            items = data.get("sentences") if isinstance(data, dict) else None
            if not isinstance(items, list) or not items:
                raise ValueError("'sentences' must be a non-empty list")
            out = []
            for item in items[:MAX_SENTENCES]:
                if not isinstance(item, dict) or not isinstance(item.get("text"), str):
                    raise ValueError("each sentence needs 'text'")
                ids = item.get("facts", [])
                if not isinstance(ids, list) or any(i not in known for i in ids):
                    raise ValueError(f"facts must be IDs from {min(known)} to F{len(known)}")
                if item["text"].strip():
                    out.append((item["text"].strip(), list(dict.fromkeys(ids))))
            return out
        return validate

    def explain(self, payload: dict) -> CitedExplanation:
        """Forward-chaining result (assess). Unchanged behaviour of formatter v3."""
        return self.explain_facts(build_facts(payload))

    def explain_facts(self, facts: List[Fact], system: Optional[str] = None) -> CitedExplanation:
        """Any prebuilt fact list, e.g. a backward-chaining proof (verify, Task 3.9)
        or a knowledge lookup (describe, with its own `system` prompt)."""
        system = system or SYSTEM
        messages = [{"role": "user", "content": "Facts:\n" + facts_prompt(facts)}]
        call = self.provider.structured(system, messages, self.schema(facts),
                                        self._validator(facts), long_output=True)

        if not call.ok:
            sentences = [ExplainedSentence(text=f.sentence, facts=[f.id], source="engine")
                         for f in facts]
            return CitedExplanation(
                text=render_facts(facts), sentences=sentences, facts=facts, checks=[],
                metrics=self._metrics(facts, [], [], sentences), source="fallback",
                raw_output=call.raw_output, latency_ms=call.latency_ms, error=call.error,
                error_kind=call.error_kind)

        checks = self._check_all(call.value, facts)
        id_errors = sum("fact ID written in the text" in c.problems for c in checks)
        retried = False
        if id_errors >= 2 and id_errors * 2 >= len(checks):
            # One targeted retry: most sentences used fact IDs as words.
            retry_msgs = messages + [{"role": "assistant", "content": call.raw_output},
                                     {"role": "user", "content": RETRY_FACT_IDS}]
            second = self.provider.structured(system, retry_msgs, self.schema(facts),
                                              self._validator(facts), long_output=True)
            retried = True
            if second.ok:
                second_checks = self._check_all(second.value, facts)
                if sum(c.ok for c in second_checks) > sum(c.ok for c in checks):
                    call = second._replace(latency_ms=call.latency_ms + second.latency_ms)
                    checks = second_checks
        # Corrected level words are shown in their corrected form.
        kept = [ExplainedSentence(text=c.text, facts=c.facts, source="model")
                for c in checks if c.ok]
        sentences = self._repair(facts, kept)
        metrics = self._metrics(facts, checks, kept, sentences)
        metrics["retried"] = int(retried)
        return CitedExplanation(
            text=" ".join(s.text for s in sentences), sentences=sentences, facts=facts,
            checks=checks, metrics=metrics,
            source="model", raw_output=call.raw_output, latency_ms=call.latency_ms)

    @staticmethod
    def _check_all(items, facts: List[Fact]) -> List[SentenceCheck]:
        known = {f.id for f in facts}
        checks = []
        for item_text, item_ids in items:
            for clean, cited, pre in split_sentences(item_text, item_ids, known):
                c = check_sentence(clean, cited, facts)
                if pre:
                    c = c.model_copy(update={"ok": False, "problems": sorted(set(c.problems + pre)),
                                             "corrections": []})
                checks.append(c)
        return checks

    @staticmethod
    def _covered(facts: List[Fact], kept: List[ExplainedSentence]) -> Set[str]:
        by_id = {f.id: f for f in facts}
        return {i for s in kept for i in s.facts if expresses(by_id[i], s.text)}

    @classmethod
    def _repair(cls, facts: List[Fact], kept: List[ExplainedSentence]) -> List[ExplainedSentence]:
        """Add a deterministic sentence for each required fact not EXPRESSED.

        A missing detection fact goes before the first sentence about that
        finding, so the name and ID come first. Other facts go after the
        last sentence about the same finding.
        """
        covered = cls._covered(facts, kept)
        by_id = {f.id: f for f in facts}
        result = list(kept)
        for f in facts:
            if not f.required or f.id in covered:
                continue
            repair = ExplainedSentence(text=f.sentence, facts=[f.id], source="engine")
            # Sentences about this finding, not counting summary sentences,
            # so a repair never lands in front of the opening summary.
            about = [i for i, s in enumerate(result)
                     if f.finding and any(by_id[x].finding == f.finding for x in s.facts)
                     and not any(by_id[x].kind == "summary" for x in s.facts)]
            if not about:
                result.append(repair)
                continue
            if f.kind == "detected":
                result.insert(about[0], repair)
                continue
            # Keep the order detection, rating, evidence, path, fixes, CVEs:
            # insert after the last sentence about this finding whose facts
            # do not come later in that order.
            rank = KIND_RANK.get(f.kind, 9)
            before = [i for i in about
                      if max(KIND_RANK.get(by_id[x].kind, 9) for x in result[i].facts
                             if by_id[x].finding == f.finding) <= rank]
            result.insert(before[-1] + 1 if before else about[0], repair)
        return result

    @staticmethod
    def _metrics(facts, checks, kept, sentences) -> Dict[str, float]:
        required = [f.id for f in facts if f.required]
        by_model = CitedFormatter._covered(facts, kept)
        final = by_model | {i for s in sentences if s.source == "engine" for i in s.facts}
        n_req = len(required) or 1
        citations = sum(len(s.facts) for s in kept)
        return {
            "facts": len(facts),
            "required_facts": len(required),
            "model_sentences": len(checks),
            "accepted_sentences": len(kept),
            "rejected_sentences": len(checks) - len(kept),
            "acceptance_rate": round(len(kept) / len(checks), 3) if checks else 0.0,
            "model_coverage": round(sum(i in by_model for i in required) / n_req, 3),
            "final_coverage": round(sum(i in final for i in required) / n_req, 3),
            "repaired_facts": sum(s.source == "engine" for s in sentences),
            "over_citation_rate": round(1 - len(by_model) / citations, 3) if citations else 0.0,
            "completed_citations": sum(len(c.added_facts) for c in checks),
            "corrected_values": sum(len(c.corrections) for c in checks if c.ok),
            "model_words": sum(len(s.text.split()) for s in kept),
        }
