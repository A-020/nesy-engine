"""Unit tests for the keyword normaliser. No Neo4j needed.

Run from the project root:
    python -m pytest tests/test_normaliser.py -v
"""
import pytest

from engine.normaliser import Normaliser, clean, load_synonyms

# The 46 indicator texts exported from the KB (Task 2.2 CSV).
KB_INDICATORS = [
    "bypass authorization", "idor", "missing access control", "privilege escalation",
    "http not https", "md5", "no encryption", "plain text", "sha1", "weak cipher",
    "no input validation", "no parameterized", "raw sql query", "unsanitised input",
    "user input in query", "insecure design pattern", "missing security requirement",
    "no threat model", "debug mode", "default credentials", "open port",
    "stack trace exposed", "unnecessary service", "verbose error",
    "deprecated component", "known cve", "old version", "outdated library",
    "unpatched", "brute force", "no mfa", "no rate limiting",
    "session not invalidated", "weak password policy", "insecure deserialization",
    "supply chain", "unsigned code", "unverified update", "audit trail missing",
    "no alerting", "no logging", "no monitoring", "internal network access",
    "server fetches user url", "ssrf", "unvalidated url",
]


@pytest.fixture(scope="module")
def normaliser():
    return Normaliser(KB_INDICATORS, load_synonyms())


def test_every_synonym_key_exists_in_kb():
    missing = set(load_synonyms()) - set(KB_INDICATORS)
    assert not missing, f"synonyms.json has keys not in the KB: {missing}"


def test_clean_text():
    assert clean("  No Rate-Limiting!! ") == "no rate limiting"


@pytest.mark.parametrize("raw, expected, method", [
    ("No Rate Limiting", "no rate limiting", "EXACT"),
    ("no parameterised queries", "no parameterized", "SYNONYM"),
    ("unsanitized input", "unsanitised input", "SYNONYM"),
    ("exposes stack traces", "stack trace exposed", "SYNONYM"),
    ("no rate limting", "no rate limiting", "FUZZY"),
    ("defualt credentials", "default credentials", "FUZZY"),
])
def test_match_tiers(normaliser, raw, expected, method):
    result = normaliser.match(raw)
    assert result.canonical == expected
    assert result.method == method


@pytest.mark.parametrize("raw", ["md6", "idro", "rte lmt", "uses blockchain", ""])
def test_unmatched_is_not_guessed(normaliser, raw):
    assert normaliser.match(raw).canonical is None


@pytest.mark.parametrize("raw", [
    "parameterized queries used", "logging enabled", "mfa enabled", "rate limiting enabled",
])
def test_negation_guard_blocks_opposite_meaning(normaliser, raw):
    assert normaliser.match(raw).canonical is None


def test_negation_guard_keeps_negated_typos(normaliser):
    assert normaliser.match("no loging").canonical == "no logging"


def test_sample_input(normaliser):
    output = normaliser.normalise([
        "unsanitised input", "no parameterised queries", "no rate limiting",
        "verbose error messages", "exposes stack traces",
    ])
    assert output["indicators"] == [
        "no parameterized", "no rate limiting", "stack trace exposed",
        "unsanitised input", "verbose error",
    ]
    assert output["unmatched"] == []


def test_order_and_duplicates_do_not_change_output(normaliser):
    a = normaliser.normalise(["no mfa", "brute force", "No MFA"])
    b = normaliser.normalise(["brute force", "no mfa"])
    assert a["indicators"] == b["indicators"] == ["brute force", "no mfa"]


def test_determinism_five_runs(normaliser):
    raw = ["unsanitized input", "no rate limting", "debug enabled"]
    outputs = {tuple(normaliser.normalise(raw)["indicators"]) for _ in range(5)}
    assert len(outputs) == 1
