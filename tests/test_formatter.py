"""Unit tests for Task 3.6. No model, no Neo4j.

PAYLOAD follows schema/llm_payload_schema.json from Phase 2.
"""
import json

import pytest

from language.formatter import OutputFormatter, fact_check
from language.providers import MockProvider, ProviderError
from language.providers.base import OutputTooLong

PAYLOAD = {
    "schema_version": "1.0",
    "summary": {"overall_severity": "HIGH", "composite_score": 8.6, "vulnerability_count": 2},
    "findings": [
        {"id": "A03", "name": "Injection", "severity": "HIGH", "score": 8.6, "confidence": "HIGH",
         "evidence": ["unsanitised input"], "rules": ["A03-R4"],
         "attack_chain": "Initial Access (T1190)",
         "mitigations": ["Use parameterised queries"], "related_cves": ["CVE-2024-0001"]},
        {"id": "A07", "name": "Authentication Failures", "severity": "MEDIUM", "score": 6.5,
         "confidence": "MEDIUM", "evidence": ["no rate limiting"], "rules": ["A07-R3"],
         "attack_chain": "Credential Access (T1110)",
         "mitigations": ["Enforce rate limiting"], "related_cves": []},
    ],
    "rule_path": "[A03-R4] -> [A07-R3]",
    "unmatched_input": [],
}
EMPTY = {"schema_version": "1.0",
         "summary": {"overall_severity": "NONE", "composite_score": 0.0, "vulnerability_count": 0},
         "findings": [], "rule_path": "", "unmatched_input": ["uses blockchain"]}

GOOD = ("Overall severity is HIGH with 2 findings.\n"
        "- A03 Injection (score 8.6): unsanitised input lets an attacker reach the database "
        "through T1190. Related: CVE-2024-0001. Fix: use parameterised queries.\n"
        "- A07 Authentication Failures (MEDIUM, 6.5): no rate limiting allows password guessing "
        "(T1110). Fix: enforce rate limiting.")


def j(text):
    """A model reply in the formatter's JSON format."""
    return json.dumps({"explanation": text})


def fallback(payload):
    return "DETERMINISTIC REPORT"


def formatter(*replies):
    return OutputFormatter(MockProvider(list(replies)), fallback=fallback)


# ---------------- Fact check ----------------

def test_faithful_text_passes():
    check = fact_check(GOOD, PAYLOAD)
    assert check.passed, check.problems


@pytest.mark.parametrize("extra, problem", [
    (" Also A05 Security Misconfiguration.", "A05 is not a finding"),
    (" This maps to T1059.", "technique T1059"),
    (" See CVE-2021-44228.", "CVE-2021-44228"),
    (" The real score is 9.8.", "score 9.8"),
    (" This is CRITICAL severity.", "severity CRITICAL"),
    (" Severity: LOW overall.", "severity LOW"),
    (" Rules fired: A03-R4.", "rule IDs"),
])
def test_added_facts_are_caught(extra, problem):
    check = fact_check(GOOD + extra, PAYLOAD)
    assert not check.passed
    assert any(problem in p for p in check.problems), check.problems


def test_omitted_finding_is_caught():
    text = "Overall severity is HIGH. A03 Injection was found with score 8.6."
    check = fact_check(text, PAYLOAD)
    assert "finding A07 is not mentioned" in check.problems


def test_id_written_with_year_is_accepted():
    assert fact_check(GOOD.replace("A03 ", "A03:2021 "), PAYLOAD).passed


def test_ordinary_words_are_not_flagged():
    text = GOOD + " A high number of login attempts is a warning sign."
    assert fact_check(text, PAYLOAD).passed


def test_empty_payload_must_not_invent_findings():
    assert fact_check("No vulnerability was identified. 'uses blockchain' was not recognised.",
                      EMPTY).passed
    assert not fact_check("No issue found, but check A03 just in case.", EMPTY).passed


def test_ip_addresses_and_versions_are_not_scores():
    text = GOOD + " Requests to 169.254.169.254 should be blocked."
    assert fact_check(text, PAYLOAD).passed


# ---------------- Formatter flow ----------------

def test_model_text_used_when_check_passes():
    out = formatter(j(GOOD)).format(PAYLOAD)
    assert out.source == "model" and out.text == GOOD and out.attempts == 1
    assert out.checks[0].passed


def test_retry_fixes_text():
    f = formatter(j(GOOD + " Also A05."), j(GOOD))
    out = f.format(PAYLOAD)
    assert out.source == "model" and out.attempts == 2
    retry = f.provider.calls[1]["messages"][-1]["content"]
    assert "A05 is not a finding in the JSON" in retry


def test_fallback_after_two_failures():
    out = formatter(j(GOOD + " Also A05."), j(GOOD + " See CVE-2021-44228.")).format(PAYLOAD)
    assert out.source == "fallback" and out.text == "DETERMINISTIC REPORT"
    assert out.attempts == 2 and "fact check failed" in out.fallback_reason
    assert len(out.model_results) == 2          # rejected texts kept for the audit trail


def test_fallback_when_model_unreachable():
    out = formatter(ProviderError("quota")).format(PAYLOAD)
    assert out.source == "fallback" and out.attempts == 0
    assert "model unavailable: quota" in out.fallback_reason


def test_formatter_never_sees_rule_trace_or_raw_result():
    f = formatter(j(GOOD))
    f.format(PAYLOAD)
    sent = f.provider.calls[0]["messages"][0]["content"]
    assert "trace" not in sent and "result_hash" not in sent


def test_same_payload_gives_same_prompt():
    f = formatter(j(GOOD), j(GOOD))
    f.format(PAYLOAD)
    f.format(dict(reversed(list(PAYLOAD.items()))))
    assert f.provider.calls[0]["messages"] == f.provider.calls[1]["messages"]


# ---------------- Output cap (Task 3.6 timeout fix) ----------------

def test_cut_off_reply_is_retried_not_shown():
    f = formatter(OutputTooLong('{"explanation": "We are given a JSON'), j(GOOD))
    out = f.format(PAYLOAD)
    assert out.source == "model" and out.text == GOOD
    assert "too long" in f.provider.calls[1]["messages"][-1]["content"]


def test_cut_off_replies_fall_back():
    loop = [OutputTooLong("loop")] * 4          # 2 formatter attempts x 2 JSON attempts
    out = formatter(*loop).format(PAYLOAD)
    assert out.source == "fallback" and "too long" in out.fallback_reason


# ---------------- JSON output (leaked reasoning fix) ----------------

def test_formatter_requests_json_with_long_cap():
    f = formatter(j(GOOD))
    f.format(PAYLOAD)
    assert f.provider.calls[0]["kind"] == "json_long"


def test_bad_json_is_retried_inside_one_attempt():
    f = formatter("We are given a JSON object. Steps: 1.", j(GOOD))
    out = f.format(PAYLOAD)
    assert out.source == "model" and out.attempts == 1


def test_too_many_words_is_a_problem():
    long_text = GOOD + " More detail." * 200
    check = fact_check(long_text, PAYLOAD)
    assert any("limit is 250" in p for p in check.problems)


def test_retry_shows_previous_reply_as_json():
    f = formatter(j(GOOD + " Also A05."), j(GOOD))
    f.format(PAYLOAD)
    previous = f.provider.calls[1]["messages"][-2]["content"]
    assert json.loads(previous)["explanation"].endswith("Also A05.")
