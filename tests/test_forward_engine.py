"""Unit tests for forward chaining. Uses the fake KB, so no Neo4j needed.

Run from the project root:
    python -m pytest tests/test_forward_engine.py -v
"""
import os
import subprocess
import sys

from engine.forward_engine import infer, kill_chain_key
from kb.loader import build_snapshot
from tests.test_loader import fake_rows

KB = build_snapshot(fake_rows())


def test_single_rule_detects_vulnerability():
    result = infer(KB, ["unsanitised input"])
    assert [v["id"] for v in result["vulnerabilities"]] == ["A03"]
    assert result["rules_fired"][0] == "A03-R4"


def test_combined_rule_needs_all_conditions():
    result = infer(KB, ["raw sql query"])            # only one of two
    assert "A03-C1" not in result["rules_fired"]
    result = infer(KB, ["raw sql query", "no parameterized"])
    assert "A03-C1" in result["rules_fired"]


def test_combined_rule_fires_before_single_rule():
    result = infer(KB, ["unsanitised input", "raw sql query", "no parameterized"])
    detection = [r for r in result["rules_fired"] if r.startswith("A")]
    assert detection == ["A03-C1", "A03-R4"]


def test_full_chain_order():
    result = infer(KB, ["unsanitised input", "no rate limiting"])
    types = [s["rule_id"] for s in result["trace"]]
    # detection first, severity last
    assert types[:2] == ["A03-R4", "A07-R3"]
    assert types[-1] == "SEV-AGG"
    assert {"CHAIN-TECH", "CHAIN-TACTIC", "MIT-OWASP", "MIT-MITRE"} <= set(types)


def test_chain_reaches_techniques_and_tactics():
    result = infer(KB, ["no rate limiting"])
    assert [t["id"] for t in result["techniques"]] == ["T1078", "T1110"]
    chain = result["attack_chains"][0]
    assert chain["vulnerability"] == "A07"
    assert chain["steps"] == [
        {"tactic": "Initial Access", "techniques": ["T1078"]},
        {"tactic": "Persistence", "techniques": ["T1078"]},
        {"tactic": "Credential Access", "techniques": ["T1110"]},
    ]


def test_each_vulnerability_has_its_own_chain():
    result = infer(KB, ["unsanitised input", "no rate limiting"])
    chains = {c["vulnerability"]: c["steps"] for c in result["attack_chains"]}
    assert chains["A03"] == [{"tactic": "Initial Access", "techniques": ["T1190"]}]
    assert "T1190" not in str(chains["A07"])     # no mixing between chains


def test_chaining_fires_in_alphabetical_order():
    result = infer(KB, ["unsanitised input", "no rate limiting"])
    tech = [s["conditions"][0] for s in result["trace"] if s["rule_id"] == "CHAIN-TECH"]
    tactic = [s["conditions"][0] for s in result["trace"] if s["rule_id"] == "CHAIN-TACTIC"]
    assert tech == ["Vulnerability A03", "Vulnerability A07"]
    assert tactic == ["Technique T1078", "Technique T1110", "Technique T1190"]


def test_vulnerability_found_by_two_rules_is_counted_once():
    result = infer(KB, ["unsanitised input", "raw sql query", "no parameterized"])
    assert len(result["vulnerabilities"]) == 1
    assert result["vulnerabilities"][0]["detected_by"] == ["A03-C1", "A03-R4"]
    assert result["rules_fired"].count("CHAIN-TECH") == 1


def test_severity_is_highest_level():
    result = infer(KB, ["unsanitised input", "no rate limiting"])
    assert result["severity"]["level"] == "CRITICAL"
    assert result["vulnerabilities"][0]["id"] == "A03"     # CRITICAL listed first


def test_empty_input_is_safe():
    result = infer(KB, [])
    assert result["vulnerabilities"] == []
    assert result["severity"]["level"] == "NONE"
    assert result["rules_fired"] == ["SEV-AGG"]


def test_input_order_does_not_matter():
    a = infer(KB, ["no rate limiting", "unsanitised input"])
    b = infer(KB, ["unsanitised input", "no rate limiting", "no rate limiting"])
    assert a["result_hash"] == b["result_hash"]


def test_determinism_five_runs():
    raw = ["unsanitised input", "raw sql query", "no parameterized", "no rate limiting"]
    hashes = {infer(KB, raw)["result_hash"] for _ in range(5)}
    assert len(hashes) == 1


def test_determinism_across_processes():
    """Python randomises string hashing per process. The result must not change."""
    code = (
        "from engine.forward_engine import infer; from kb.loader import build_snapshot; "
        "from tests.test_loader import fake_rows; "
        "print(infer(build_snapshot(fake_rows()), "
        "['unsanitised input','raw sql query','no parameterized','no rate limiting'])['result_hash'])"
    )
    hashes = set()
    for seed in ["1", "2", "3", "999", "random"]:
        env = {**os.environ, "PYTHONHASHSEED": seed}
        out = subprocess.run([sys.executable, "-c", code], env=env,
                             capture_output=True, text=True, check=True)
        hashes.add(out.stdout.strip())
    assert len(hashes) == 1


def test_kill_chain_order():
    tactics = ["impact", "credential-access", "initial-access", "unknown-tactic"]
    assert sorted(tactics, key=kill_chain_key) == [
        "initial-access", "credential-access", "impact", "unknown-tactic"]
