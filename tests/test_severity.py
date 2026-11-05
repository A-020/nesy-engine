"""Unit tests for severity scoring (Task 2.8) and the explanation logger (Task 2.7).

Run from the project root:
    python -m pytest tests/test_severity.py -v
"""
from decimal import Decimal

import pytest

from engine.forward_engine import infer
from engine.severity import cvss_label, parse_range, score_vulnerabilities
from kb.loader import build_snapshot
from tests.test_loader import fake_rows

KB = build_snapshot(fake_rows())    # A03 range 9.0-10.0, A07 range 7.0-8.9


@pytest.mark.parametrize("score, label", [
    ("0.0", "NONE"), ("0.1", "LOW"), ("3.9", "LOW"), ("4.0", "MEDIUM"),
    ("6.9", "MEDIUM"), ("7.0", "HIGH"), ("8.9", "HIGH"), ("9.0", "CRITICAL"), ("10.0", "CRITICAL"),
])
def test_cvss_v31_labels(score, label):
    assert cvss_label(Decimal(score)) == label


@pytest.mark.parametrize("text, expected", [
    ("9.0-10.0", ("9.0", "10.0", "cvss_range")),
    ("7.5 - 9.8", ("7.5", "9.8", "cvss_range")),
    ("9.8", ("9.8", "9.8", "cvss_range")),
    ("", ("7.0", "8.9", "fallback")),      # falls back to the HIGH band
])
def test_parse_range(text, expected):
    low, high, source = parse_range(text, "HIGH")
    assert (str(low), str(high), source) == expected


def test_score_is_midpoint_of_range():
    sev = score_vulnerabilities(KB, {"A03": ["A03-R4"]})
    assert sev["per_vulnerability"]["A03"]["score"] == 9.5      # (9.0 + 10.0) / 2


def test_evidence_changes_confidence_not_score():
    single = score_vulnerabilities(KB, {"A03": ["A03-R4"]})["per_vulnerability"]["A03"]
    combined = score_vulnerabilities(KB, {"A03": ["A03-C1", "A03-R4"]})["per_vulnerability"]["A03"]
    assert single["score"] == combined["score"] == 9.5
    assert single["confidence"] == "MEDIUM"
    assert combined["confidence"] == "HIGH"


def test_rounding_is_half_up():
    sev = score_vulnerabilities(KB, {"A07": ["A07-R3"]})
    assert sev["per_vulnerability"]["A07"]["score"] == 8.0      # (7.0 + 8.9) / 2 = 7.95 rounds up


def test_composite_is_highest_score():
    sev = score_vulnerabilities(KB, {"A03": ["A03-R4"], "A07": ["A07-R3"]})
    assert sev["composite_score"] == 9.5
    assert sev["level"] == "CRITICAL"


def test_no_vulnerabilities():
    sev = score_vulnerabilities(KB, {})
    assert sev["composite_score"] == 0.0 and sev["level"] == "NONE"


# ---------------- Explanation logger ----------------
def test_rule_path_lists_detection_rules_only():
    result = infer(KB, ["unsanitised input", "no rate limiting"])
    assert result["rule_path"] == "[A03-R4] -> [A07-R3]"


def test_every_step_has_level_and_sentence():
    result = infer(KB, ["unsanitised input", "raw sql query", "no parameterized"])
    for step in result["trace"]:
        assert step["level"] in (1, 2, 3, 4)
        assert step["explanation"]
    first = result["trace"][0]
    assert first["rule_id"] == "A03-C1"
    assert first["explanation"] == ("The combined rule fired because 'no parameterized' "
                                    "and 'raw sql query' were observed. Injection (A03) is confirmed.")


def test_narrative_groups_by_level():
    text = infer(KB, ["no rate limiting"])["explanation"]
    assert text.index("Level 1: Detection") < text.index("Level 2") < text.index("Level 4")
