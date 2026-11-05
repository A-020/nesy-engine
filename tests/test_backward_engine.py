"""Unit tests for backward chaining. Uses the fake KB, so no Neo4j needed.

Run from the project root:
    python -m pytest tests/test_backward_engine.py -v
"""
import pytest

from engine.backward_engine import normalise_goal, prove
from engine.forward_engine import infer
from kb.loader import build_snapshot
from tests.test_loader import fake_rows

KB = build_snapshot(fake_rows())


def test_vulnerability_proven_by_single_rule():
    result = prove(KB, "A03", ["unsanitised input"])
    assert result["proven"] is True
    assert result["proved_by"] == ["A03-R4"]


def test_combined_rule_reports_missing_condition():
    result = prove(KB, "A03", ["raw sql query"])
    assert result["proven"] is False
    combined = next(r for r in result["rules"] if r["rule_id"] == "A03-C1")
    assert combined["progress"] == "1/2"
    assert combined["missing"] == ["no parameterized"]
    assert result["closest"] == {"no_evidence": False, "rule_id": "A03-C1",
                                 "progress": "1/2", "missing": ["no parameterized"]}


def test_technique_goal_goes_through_exploits():
    result = prove(KB, "T1110", ["no rate limiting"])
    assert result["type"] == "technique"
    assert result["proven"] is True
    assert result["proved_by"] == ["A07"]


def test_tactic_goal_goes_through_techniques():
    result = prove(KB, "Initial Access", ["unsanitised input"])
    assert result["type"] == "tactic"
    assert result["proven"] is True
    assert result["proved_by"] == ["T1190"]


def test_no_evidence_lists_any_single_indicator():
    result = prove(KB, "A03", ["no rate limiting"])
    assert result["proven"] is False
    assert result["closest"] == {"no_evidence": True, "any_of": ["unsanitised input"]}


def test_repeated_subtree_printed_once():
    from engine.backward_engine import explain_text
    kb_rows = fake_rows()
    kb_rows["tactics"].append({"technique": "T1110", "tactic": "Initial Access"})
    text = explain_text(prove(build_snapshot(kb_rows), "Initial Access", ["no rate limiting"]))
    assert text.count("[A07-R3]") == 1
    assert "(see A07 above)" in text


def test_unknown_goal_is_reported():
    result = prove(KB, "A99", ["unsanitised input"])
    assert result["type"] == "unknown"
    assert result["proven"] is False


@pytest.mark.parametrize("raw, expected", [
    ("A03", "A03"), ("a03", "A03"), ("A03:2021", "A03"), (" t1190 ", "T1190"),
    ("initial-access", "initial-access"),
])
def test_goal_formats(raw, expected):
    assert normalise_goal(raw) == expected


@pytest.mark.parametrize("indicators", [
    [], ["unsanitised input"], ["raw sql query"], ["raw sql query", "no parameterized"],
    ["no rate limiting"], ["unsanitised input", "no rate limiting"],
])
def test_backward_agrees_with_forward(indicators):
    """Soundness check: both directions must reach the same conclusions."""
    forward = {v["id"] for v in infer(KB, indicators)["vulnerabilities"]}
    backward = {c for c in KB.categories if prove(KB, c, indicators)["proven"]}
    assert forward == backward


def test_determinism_five_runs():
    outputs = {str(prove(KB, "Initial Access", ["no rate limiting"])) for _ in range(5)}
    assert len(outputs) == 1
