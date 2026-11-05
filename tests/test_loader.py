"""Unit tests for the KB loader. Uses fake rows, so no Neo4j needed.

Run from the project root:
    python -m pytest tests/test_loader.py -v
"""
import random

from kb.loader import build_snapshot, validate


def fake_rows():
    return {
        "categories": [
            {"id": "A07", "name": "Authentication Failures", "severity": "HIGH", "cvss_range": "7.0-8.9"},
            {"id": "A03", "name": "Injection", "severity": "CRITICAL", "cvss_range": "9.0-10.0"},
        ],
        "detection_rules": [
            {"rule_id": "A07-R3", "name": "r", "salience": 100, "match_mode": "ALL",
             "concludes": "A07", "requires": ["no rate limiting"]},
            {"rule_id": "A03-C1", "name": "c", "salience": 200, "match_mode": "ALL",
             "concludes": "A03", "requires": ["raw sql query", "no parameterized"]},
            {"rule_id": "A03-R4", "name": "r", "salience": 100, "match_mode": "ALL",
             "concludes": "A03", "requires": ["unsanitised input"]},
        ],
        "exploits": [
            {"category": "A03", "technique": "T1190"},
            {"category": "A07", "technique": "T1110"},
            {"category": "A07", "technique": "T1078"},
        ],
        "techniques": [
            {"id": "T1190", "name": "Exploit Public-Facing Application", "is_sub": False},
            {"id": "T1110", "name": "Brute Force", "is_sub": False},
            {"id": "T1078", "name": "Valid Accounts", "is_sub": False},
        ],
        "tactics": [
            {"technique": "T1190", "tactic": "Initial Access"},
            {"technique": "T1110", "tactic": "Credential Access"},
            {"technique": "T1078", "tactic": "Persistence"},
            {"technique": "T1078", "tactic": "Initial Access"},
        ],
        "owasp_mitigations": [{"category": "A03", "mitigation": "Use parameterized queries"}],
        "mitre_mitigations": [{"technique": "T1110", "id": "M1036", "name": "Account Use Policies"}],
        "cwes": [{"category": "A03", "cwe": "CWE-89"}],
        "cves": [
            {"id": "CVE-2022-0003", "cwe": "CWE-89", "cvss_score": 7.5, "severity": "HIGH",
             "cvss_version": "3.1", "published": "2022-03-01", "description": "c", "url": "u3"},
            {"id": "CVE-2023-0002", "cwe": "CWE-89", "cvss_score": 9.8, "severity": "CRITICAL",
             "cvss_version": "3.1", "published": "2023-05-01", "description": "b", "url": "u2"},
            {"id": "CVE-2024-0001", "cwe": "CWE-89", "cvss_score": 9.8, "severity": "CRITICAL",
             "cvss_version": "3.1", "published": "2024-01-10", "description": "a", "url": "u1"},
        ],
    }


def test_firing_order_is_salience_then_rule_id():
    snap = build_snapshot(fake_rows())
    assert [r.rule_id for r in snap.detection_rules] == ["A03-C1", "A03-R4", "A07-R3"]


def test_conditions_are_sorted():
    snap = build_snapshot(fake_rows())
    assert snap.detection_rules[0].requires == ("no parameterized", "raw sql query")


def test_links_are_grouped_and_sorted():
    snap = build_snapshot(fake_rows())
    assert snap.exploits["A07"] == ["T1078", "T1110"]
    assert snap.tactics["T1078"] == ["Initial Access", "Persistence"]


def test_row_order_does_not_change_fingerprint():
    rows = fake_rows()
    first = build_snapshot(rows).fingerprint()
    for table in rows.values():
        random.Random(42).shuffle(table)
    assert build_snapshot(rows).fingerprint() == first


def test_validate_passes_on_complete_kb():
    assert validate(build_snapshot(fake_rows())) == []


def test_validate_catches_missing_chain_link():
    rows = fake_rows()
    rows["exploits"] = [e for e in rows["exploits"] if e["category"] != "A03"]
    problems = validate(build_snapshot(rows))
    assert "A03: no EXPLOITS link (attack chain will stop here)" in problems
