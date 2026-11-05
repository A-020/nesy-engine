"""Unit tests for Task 3.5B (semantic mapper). No model, no Neo4j.

Phrases come from the real failures in the first check_parser run.
"""
import json

import pytest

from language.mapper import SemanticMapper, contradiction
from language.parser import InputParser
from language.providers import MockProvider, ProviderError
from language.providers.gemini import to_gemini_schema
from tests.test_parser import KB, FakeNormaliser, reply


def mapping(*pairs):
    return json.dumps({"mappings": [{"id": i, "term": t} for i, t in pairs]})


def parser_with(*replies):
    return InputParser(MockProvider(list(replies)), FakeNormaliser())


# ---------------- Contradiction check ----------------

@pytest.mark.parametrize("phrase, term", [
    ("nothing is logged", "no logging"),
    ("failed logins are never recorded", "no logging"),
    ("MFA is not enforced", "no mfa"),
    ("allows unlimited login attempts", "no rate limiting"),
    ("runs on HTTP instead of HTTPS", "http not https"),
    ("sessions stay valid after logout", "session not invalidated"),
    ("users can view other customers' invoices", "idor"),
    ("deserialises objects from cookies without any checks", "insecure deserialization"),
    ("uses an outdated JavaScript library", "outdated library"),   # S11: "uses" is neutral
    ("has not been patched for two years", "unpatched"),
    ("none of this is logged", "no logging"),
    ("form fields are not validated", "no input validation"),
])
def test_valid_labels_are_accepted(phrase, term):
    assert contradiction(phrase, term) is None


@pytest.mark.parametrize("phrase, term", [
    ("MFA is enabled for every account", "no mfa"),
    ("rate limiting is enabled on the login page", "no rate limiting"),
    ("All database access uses parameterized queries", "no parameterized"),
    ("logging is enabled with central monitoring", "no logging"),
    ("HTTPS is enforced everywhere", "http not https"),
    ("not using md5 anymore", "md5"),
    ("All libraries are up to date", "outdated library"),      # N04: antonym, not negation
    ("the web server is fully patched", "unpatched"),
    ("passwords are hashed and salted", "plain text"),
])
def test_contradicting_labels_are_rejected(phrase, term):
    assert contradiction(phrase, term) is not None


# ---------------- Mapper call ----------------

def test_schema_allows_only_kb_terms_and_none():
    m = SemanticMapper(MockProvider([]), KB)
    enum = m.schema()["properties"]["mappings"]["items"]["properties"]["term"]["enum"]
    assert set(enum) == set(KB) | {"none"}
    assert to_gemini_schema(m.schema())["required"] == ["mappings"]     # Gemini accepts it


def test_map_returns_labels_and_record():
    p = MockProvider([mapping((1, "no logging"), (2, "none"))])
    labels, call = SemanticMapper(p, KB).map("text", ["nothing is logged", "we use blockchain"])
    assert labels == {"nothing is logged": "no logging", "we use blockchain": "none"}
    assert call.ok and call.attempts == 1


@pytest.mark.parametrize("bad", [
    mapping((1, "sql injection")),            # term outside the KB
    mapping((1, "no logging")),               # phrase 2 missing
    mapping((1, "no logging"), (3, "none")),  # id out of range
    '{"mappings": "no logging"}',
    "not json",
])
def test_invalid_mapping_is_retried_then_fails(bad):
    p = MockProvider([bad, bad])
    labels, call = SemanticMapper(p, KB).map("text", ["a phrase", "another phrase"])
    assert labels == {} and not call.ok and call.error_kind == "validation"
    assert call.attempts == 2


def test_retry_fixes_mapping():
    p = MockProvider([mapping((1, "sql injection")), mapping((1, "no logging"))])
    labels, call = SemanticMapper(p, KB).map("text", ["nothing is logged"])
    assert labels == {"nothing is logged": "no logging"} and call.attempts == 2
    assert "not in the term list" in p.calls[1]["messages"][-1]["content"]


def test_prompt_lists_terms_sorted_and_phrases_numbered():
    p = MockProvider([mapping((1, "none"))])
    SemanticMapper(p, ["no mfa", "md5", "idor"]).map("the message", ["a phrase"])
    content = p.calls[0]["messages"][0]["content"]
    assert "1. a phrase" in content and "idor, md5, no mfa" in content
    assert "the message" in content


# ---------------- Full parser with mapping ----------------

def test_s17_paraphrase_is_mapped():
    text = "Failed logins are never recorded and nobody watches the system."
    parser = parser_with(
        reply("assess", ["failed logins are never recorded", "nobody watches the system"]),
        mapping((1, "no logging"), (2, "no logging")))
    out = parser.parse(text)
    assert out.indicators == ["no logging"]
    assert [t.action for t in out.trace] == ["mapped", "mapped"]
    assert out.mapping.ok and out.mapping.phrases == ["failed logins are never recorded",
                                                      "nobody watches the system"]


def test_negative_scenario_contradiction_is_blocked():
    text = "MFA is enabled for every account and rate limiting is enabled on the login page."
    parser = parser_with(
        reply("assess", ["MFA is enabled for every account", "rate limiting is enabled on the login page"]),
        mapping((1, "no mfa"), (2, "no rate limiting")))      # a careless model
    out = parser.parse(text)
    assert all(t.action == "unmatched" for t in out.trace)
    assert all("rejected" in t.note for t in out.trace)
    assert "no mfa" not in out.indicators and "no rate limiting" not in out.indicators


def test_none_label_keeps_phrase_unmatched():
    parser = parser_with(reply("assess", ["uses a blockchain ledger"]), mapping((1, "none")))
    out = parser.parse("We uses a blockchain ledger")
    assert out.trace[0].action == "unmatched" and "no KB term fits" in out.trace[0].note


def test_mapper_not_called_when_everything_matched():
    p = MockProvider([reply("assess", ["no rate limiting"])])
    out = InputParser(p, FakeNormaliser()).parse("there is no rate limiting")
    assert out.mapping is None and len(p.calls) == 1


def test_mapper_failure_degrades_safely():
    parser = parser_with(reply("assess", ["nothing is logged"]), ProviderError("quota"))
    out = parser.parse("nothing is logged")
    assert out.ok and out.indicators == ["nothing is logged"]
    assert out.trace[0].action == "unmatched" and "mapping failed" in out.trace[0].note
    assert not out.mapping.ok and out.mapping.error == "quota"


def test_deterministic_indicators_exclude_mapping():
    text = "There is no rate limiting and nothing is logged."
    parser = parser_with(reply("assess", ["no rate limiting", "nothing is logged"]),
                         mapping((1, "no logging")))
    out = parser.parse(text)
    assert out.indicators == ["no rate limiting", "no logging"]
    assert out.deterministic_indicators() == ["no rate limiting", "nothing is logged"]


def test_only_unmatched_phrases_are_sent_to_mapper():
    p = MockProvider([reply("assess", ["no rate limiting", "nothing is logged", "T1190"]),
                      mapping((1, "no logging"))])
    InputParser(p, FakeNormaliser()).parse("No rate limiting, nothing is logged. T1190?")
    content = p.calls[1]["messages"][0]["content"]
    assert "1. nothing is logged" in content and "2." not in content.split("Term list")[0]
