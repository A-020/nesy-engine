"""Unit tests for Task 3.5. No model, no Neo4j.

FakeNormaliser copies the Phase 2 matching rules (exact, synonym, fuzzy at
0.85 with a negation guard) on a subset of the KB indicators. The real
normaliser is checked end to end by scripts/check_parser.py.
"""
import json
from collections import namedtuple
from difflib import SequenceMatcher, get_close_matches

import pytest

from language.parser import InputParser, clean, grounding_score, is_id, reduce_spans
from language.providers import MockProvider, ProviderError

Match = namedtuple("Match", "raw canonical method score")
NEG = {"no", "not", "without", "missing", "lack", "disabled", "never", "none"}

KB = ["unsanitised input", "no parameterized", "raw sql query", "user input in query",
      "no rate limiting", "verbose error", "stack trace exposed", "default credentials",
      "no mfa", "plain text", "md5", "outdated library", "no logging", "brute force"]
SYNONYMS = {"unsanitized input": "unsanitised input", "exposes stack traces": "stack trace exposed",
            "no 2fa": "no mfa", "plaintext": "plain text"}


class FakeNormaliser:
    canonical = sorted(KB)

    def normalise(self, raw):
        """Same output shape as the Phase 2 normaliser."""
        details = [self.match(r) for r in raw]
        return {"indicators": sorted({d.canonical for d in details if d.canonical}),
                "unmatched": [d.raw for d in details if d.canonical is None],
                "details": details}

    def match(self, raw):
        text = clean(raw)
        if text in KB:
            return Match(raw, text, "EXACT", 1.0)
        if text in SYNONYMS:
            return Match(raw, SYNONYMS[text], "SYNONYM", 1.0)
        if len(text) >= 6:
            negated = any(w in NEG for w in text.split())
            pool = [k for k in KB if len(k) >= 6 and any(w in NEG for w in k.split()) == negated]
            best = get_close_matches(text, pool, n=1, cutoff=0.85)
            if best:
                return Match(raw, best[0], "FUZZY", SequenceMatcher(None, text, best[0]).ratio())
        return Match(raw, None, "UNMATCHED", 0.0)


def reply(intent, indicators, goal=None):
    return json.dumps({"intent": intent, "indicators": indicators, "goal": goal})


def run(text, intent, indicators, goal=None):
    """Steps 1 to 3 only. The mapper is tested in tests/test_mapper.py."""
    parser = InputParser(MockProvider([reply(intent, indicators, goal)]), FakeNormaliser(),
                         use_mapper=False)
    return parser.parse(text)


def actions(out):
    return {t.raw: t.action for t in out.trace}


# ---------------- Grounding ----------------

@pytest.mark.parametrize("phrase, text, minimum", [
    ("no rate limiting", "My login has no rate limiting.", 1.0),
    ("stored passwords in plain text", "We store user passwords in plain text", 1.0),
    ("plaintext passwords", "Passwords are kept in plain text", 1.0),
    ("no rate limting", "there is no rate limiting", 1.0),
    ("outdated jQuery library", "We use an outdated jQuery library", 1.0),
])
def test_grounded_phrases(phrase, text, minimum):
    assert grounding_score(phrase, text) >= minimum


@pytest.mark.parametrize("phrase, text", [
    ("unrestricted file upload", "What evidence would show that technique T1190 applies to my server?"),
    ("weak access controls", "What evidence would show that technique T1190 applies to my server?"),
    ("sql injection", "Our admin panel uses default passwords"),
    ("no", "no"),
])
def test_ungrounded_phrases(phrase, text):
    assert grounding_score(phrase, text) < 0.6


# ---------------- ID filter ----------------

@pytest.mark.parametrize("phrase, goal, expected", [
    ("A03", None, True), ("a3", None, True), ("A03:2021", None, True), ("T1190", None, True),
    ("initial access", "initial-access", True), ("brute force", None, False),
    ("no mfa", "A07", False),
])
def test_is_id(phrase, goal, expected):
    assert is_id(phrase, goal) is expected


# ---------------- Span reduction ----------------

@pytest.mark.parametrize("phrase, expected", [
    ("no rate limiting on login attempts", ["no rate limiting"]),
    ("unsanitised input in SQL queries", ["unsanitised input"]),
    ("verbose error messages and exposes stack traces", ["verbose error", "exposes stack traces"]),
    ("still using default credentials on the router", ["default credentials"]),
    ("no rate limting on the login page", ["no rate limting"]),
])
def test_reduce_spans_finds_kb_terms(phrase, expected):
    assert reduce_spans(phrase, FakeNormaliser()) == expected


@pytest.mark.parametrize("phrase", [
    "not using md5 anymore",        # negated single word
    "we replaced everything",       # nothing in the KB
    "a",
])
def test_reduce_spans_rejects(phrase):
    assert reduce_spans(phrase, FakeNormaliser()) == []


def test_single_word_needs_strong_match():
    # "md5s" is not EXACT, and single words may not use fuzzy matching
    assert reduce_spans("hashes stored as md5s", FakeNormaliser()) == []


# ---------------- Full parser: SLM benchmark cases ----------------

def test_qwen3_section_4_2_output_is_reduced():
    text = ("My web application login page accepts unsanitised user input in SQL queries, "
            "has no rate limiting on login attempts, and exposes verbose error messages "
            "including stack traces.")
    out = run(text, "assess", ["unsanitised user input in SQL queries",
                               "no rate limiting on login attempts",
                               "exposes verbose error messages including stack traces"])
    assert out.ok
    assert "no rate limiting" in out.indicators and "verbose error" in out.indicators
    assert all(t.action in ("kept", "reduced", "unmatched") for t in out.trace)


def test_llama_invented_evidence_is_dropped():
    text = "What evidence would show that technique T1190 applies to my server?"
    out = run(text, "verify", ["unrestricted file upload", "weak access controls", "T1190"], "T1190")
    assert out.indicators == []
    assert actions(out) == {"unrestricted file upload": "dropped_ungrounded",
                            "weak access controls": "dropped_ungrounded",
                            "T1190": "dropped_id"}
    assert out.engine_input() == {"intent": "verify", "indicators": [], "goal": "T1190"}


def test_goal_id_in_indicators_is_dropped():
    out = run("Is my web app vulnerable to A03?", "verify", ["A03"], "A03")
    assert out.indicators == [] and out.trace[0].action == "dropped_id"


def test_whole_phrase_match_is_kept_as_is():
    out = run("There is no 2FA on the admin panel", "assess", ["no 2FA"])
    assert out.indicators == ["no 2FA"]
    assert out.trace[0].action == "kept" and "SYNONYM" in out.trace[0].note


def test_grounded_but_unknown_is_passed_as_unmatched():
    out = run("We use a blockchain ledger", "assess", ["uses a blockchain ledger"])
    assert out.indicators == ["uses a blockchain ledger"]
    assert out.trace[0].action == "unmatched"


def test_duplicates_after_reduction_are_removed():
    text = "No rate limiting on login, and no rate limiting on the API."
    out = run(text, "assess", ["no rate limiting on login", "no rate limiting on the API"])
    assert out.indicators == ["no rate limiting"]


def test_negated_good_practice_is_not_turned_into_weakness():
    out = run("We are not using md5 anymore", "assess", ["not using md5 anymore"])
    assert "md5" not in out.indicators


# ---------------- Failure handling ----------------

def test_provider_failure_is_reported():
    parser = InputParser(MockProvider([ProviderError("timeout")]), FakeNormaliser(),
                         use_mapper=False)
    out = parser.parse("x")
    assert not out.ok and out.error == "timeout" and out.parse.error_kind == "provider"


def test_out_of_scope_passes_through():
    out = run("Give me a recipe for nasi lemak.", "out_of_scope", [])
    assert out.ok and out.engine_input() == {"intent": "out_of_scope", "indicators": [], "goal": None}


def test_parser_is_deterministic():
    text = "Login has no rate limiting on login attempts and verbose error pages"
    raw = ["no rate limiting on login attempts", "verbose error pages"]
    outputs = {json.dumps(run(text, "assess", raw).engine_input()) for _ in range(5)}
    assert len(outputs) == 1


# ---------------- Stricter fuzzy rule (S06 false positive) ----------------

def test_fuzzy_span_must_contain_term_words():
    from language.parser import _covers_term
    assert _covers_term("no rate limting", "no rate limiting")
    assert _covers_term("unsanitised user input", "unsanitised input")
    assert _covers_term("service fetches user urls", "server fetches user url")   # 1 of 4 missing
    assert not _covers_term("are not validated", "unvalidated url")              # URL never mentioned
    assert not _covers_term("unlimited attempts", "no rate limiting")


def test_verify_label_without_goal_is_recorded_as_assess():
    out = run("My login has no rate limiting.", "verify", ["no rate limiting"])
    assert out.ok and out.intent == "assess" and out.indicators == ["no rate limiting"]
    assert out.notes == ["model said verify with no goal; treated as assess"]
