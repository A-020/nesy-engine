"""Unit tests for Task 3.1. No Neo4j and no model needed."""
import json

import pytest
from pydantic import ValidationError

from language.schema import ParsedQuery, ParseResult, model_json_schema, normalise_goal


def parse(text: str) -> ParsedQuery:
    """Simulate a model reply: raw JSON text in, validated query out."""
    return ParsedQuery.model_validate_json(text)


# ---------------- Valid queries ----------------

def test_assess_section_4_2_sample():
    q = parse(json.dumps({
        "intent": "assess",
        "indicators": ["unsanitised input", "no rate limiting", "verbose error", "stack trace exposed"],
        "goal": None,
    }))
    assert q.intent == "assess"
    assert len(q.indicators) == 4


def test_verify_with_goal_and_no_indicators():
    q = parse('{"intent": "verify", "indicators": [], "goal": "A03"}')
    assert q.goal == "A03"
    assert q.indicators == []


def test_out_of_scope():
    q = parse('{"intent": "out_of_scope", "indicators": [], "goal": null}')
    assert q.to_engine_input() == {"intent": "out_of_scope", "indicators": [], "goal": None,
                                  "topic": None}


def test_missing_optional_fields_use_defaults():
    q = parse('{"intent": "out_of_scope"}')
    assert q.indicators == [] and q.goal is None


# ---------------- Cleaning ----------------

def test_indicators_trimmed_and_deduplicated():
    q = parse('{"intent": "assess", "indicators": ["  No Rate  Limiting ", "no rate limiting", " ", "x"]}')
    assert q.indicators == ["No Rate Limiting"]


@pytest.mark.parametrize("raw, expected", [
    ("A03", "A03"),
    ("a3", "A03"),
    ("A03:2021", "A03"),
    ("A10", "A10"),
    ("t1190", "T1190"),
    ("T1505.003", "T1505.003"),
    ("Initial Access", "initial-access"),
    ("credential_access", "credential-access"),
])
def test_goal_normalisation(raw, expected):
    assert normalise_goal(raw) == expected


def test_blank_goal_becomes_none_for_assess():
    q = parse('{"intent": "assess", "indicators": ["no logging"], "goal": "  "}')
    assert q.goal is None


# ---------------- Rejected outputs ----------------

@pytest.mark.parametrize("payload", [
    '{"intent": "assess", "indicators": []}',                                   # no evidence
    '{"intent": "assess", "indicators": ["no logging"], "goal": "A09"}',        # goal on assess
    '{"intent": "out_of_scope", "indicators": ["no logging"]}',                 # contradiction
    '{"intent": "answer", "indicators": ["no logging"]}',                       # unknown intent
    '{"intent": "verify", "goal": "A11"}',                                      # not an OWASP ID
    '{"intent": "verify", "goal": "SQL Injection!"}',                           # name, not an ID
    '{"intent": "assess", "indicators": ["no logging"], "severity": "HIGH"}',   # model adds a finding
    '{"intent": "assess", "indicators": "no logging"}',                         # string, not list
    'Sure! Here is the JSON: {"intent": "assess"}',                             # chatty reply
])
def test_invalid_outputs_rejected(payload):
    with pytest.raises(ValidationError):
        parse(payload)


def test_too_many_indicators_rejected():
    items = [f"weakness {i}" for i in range(11)]
    with pytest.raises(ValidationError):
        ParsedQuery(intent="assess", indicators=items)


def test_sentence_as_indicator_rejected():
    with pytest.raises(ValidationError):
        ParsedQuery(intent="assess", indicators=["my login page " * 10])


# ---------------- Provider independence ----------------

def test_same_query_same_engine_input_for_both_providers():
    """Core claim for the SLM/LLM switch: the engine input does not depend on the model."""
    slm = parse('{"intent": "verify", "indicators": ["No Logging"], "goal": "a9"}')
    llm = parse('{"intent":"verify","indicators":["No Logging"],"goal":"A09:2021"}')
    assert slm.to_engine_input() == llm.to_engine_input()


def test_parse_result_envelope():
    q = ParsedQuery(intent="verify", goal="T1190")
    r = ParseResult(ok=True, query=q, provider="slm", model="qwen2.5:3b",
                    attempts=1, latency_ms=850, raw_output="{...}")
    assert r.schema_version == "1.1"
    with pytest.raises(ValidationError):
        ParseResult(ok=False, provider="llm", model="x", attempts=1, latency_ms=0, raw_output="")


def test_json_schema_is_exportable():
    schema = model_json_schema()
    assert schema["required"] == ["intent"]
    assert schema["additionalProperties"] is False
    assert set(schema["properties"]["intent"]["enum"]) == {"assess", "verify", "describe", "out_of_scope"}


# ---------------- describe (schema 1.1) ----------------

def test_describe_keeps_topic():
    q = parse('{"intent": "describe", "indicators": [], "goal": null, "topic": "  broken  access control "}')
    assert q.topic == "broken access control" and q.goal is None


def test_describe_needs_topic():
    with pytest.raises(ValidationError):
        parse('{"intent": "describe", "indicators": [], "goal": null}')


def test_describe_moves_goal_to_topic_and_drops_indicators():
    q = parse('{"intent": "describe", "indicators": ["severity"], "goal": "A01"}')
    assert q.topic == "A01" and q.goal is None and q.indicators == []


def test_topic_is_cleared_for_other_intents():
    q = parse('{"intent": "verify", "indicators": [], "goal": "A03", "topic": "A03"}')
    assert q.topic is None and q.goal == "A03"


def test_topic_too_long():
    with pytest.raises(ValidationError):
        parse('{"intent": "describe", "topic": "%s"}' % ("x" * 81))


def test_verify_without_goal_but_with_indicators_becomes_assess():
    q = parse('{"intent": "verify", "indicators": ["no mfa"], "goal": null}')
    assert q.intent == "assess" and q.indicators == ["no mfa"]


def test_verify_without_goal_or_indicators_still_fails():
    with pytest.raises(ValidationError):
        parse('{"intent": "verify", "indicators": [], "goal": null}')
