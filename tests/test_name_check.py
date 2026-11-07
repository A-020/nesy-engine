"""Checker 1.6: a KB ID must not be paired with the name of a different KB entry.

Defect found in the Phase 4 interface (2026-11-08, llama3.2:3b, describe intent,
"give me an example of CWE", topic resolved to CWE-502): the sentence
    "Security Logging and Monitoring Failures (A08) is a category in the OWASP Top 10:2021."
was accepted as checked. A08 is in the cited fact, so the ID check passed, but the name
beside it is A09's. A08 is Software and Data Integrity Failures.
"""
from types import SimpleNamespace

from language.cited_formatter import check_sentence
from language.describe import build_describe_facts, detect_aspects, lookup, resolve_topic

Rule = SimpleNamespace

# The real KB names (Neo4j, 2026-11-08) for the entries these tests use.
KB = SimpleNamespace(
    categories={
        "A01": {"name": "Broken Access Control", "severity": "High", "cvss_range": "7.0-9.0"},
        "A03": {"name": "Injection", "severity": "Critical", "cvss_range": "8.0-9.8"},
        "A07": {"name": "Identification and Authentication Failures", "severity": "High",
                "cvss_range": "7.0-8.8"},
        "A08": {"name": "Software and Data Integrity Failures", "severity": "High",
                "cvss_range": "7.0-8.8"},
        "A09": {"name": "Security Logging and Monitoring Failures", "severity": "Medium",
                "cvss_range": "4.0-6.9"},
    },
    detection_rules=[
        Rule(rule_id="A01-R2", concludes="A01", requires=("idor",)),
        Rule(rule_id="A03-R4", concludes="A03", requires=("unsanitised input",)),
        Rule(rule_id="A07-R3", concludes="A07", requires=("no rate limiting",)),
        Rule(rule_id="A08-R1", concludes="A08", requires=("unsigned updates",)),
        Rule(rule_id="A09-R1", concludes="A09", requires=("no logging",)),
    ],
    exploits={"A01": ["T1078"], "A03": ["T1190"], "A07": ["T1078", "T1110"], "A08": ["T1195"],
              "A09": ["T1685.001"]},
    techniques={"T1078": {"name": "Valid Accounts", "is_subtechnique": False},
                "T1110": {"name": "Brute Force", "is_subtechnique": False},
                "T1190": {"name": "Exploit Public-Facing Application", "is_subtechnique": False},
                "T1195": {"name": "Supply Chain Compromise", "is_subtechnique": False},
                "T1068": {"name": "Exploitation for Privilege Escalation", "is_subtechnique": False},
                "T1685.001": {"name": "Disable or Modify Windows Event Log", "is_subtechnique": True}},
    tactics={"T1078": ["initial-access", "persistence", "privilege-escalation"],
             "T1110": ["credential-access"], "T1190": ["initial-access"],
             "T1195": ["initial-access"], "T1068": ["privilege-escalation"],
             "T1685.001": ["defense-impairment"]},
    owasp_mitigations={"A08": ["Use digital signatures"]},
    mitre_mitigations={},
    cwes={"A01": ["CWE-22"], "A03": ["CWE-79", "CWE-89"], "A07": ["CWE-287"],
          "A08": ["CWE-502"], "A09": ["CWE-778"]},
)


def cwe_502_facts():
    """The facts of the real defect: "give me an example of CWE" resolved to CWE-502."""
    target, label = resolve_topic(KB, "CWE-502", "give me an example of CWE")
    aspects, _ = detect_aspects("give me an example of CWE", target.kind, target.name)
    return build_describe_facts(target, lookup(KB, target), aspects, label)


def test_defect_wrong_category_name_beside_the_id_is_rejected():
    facts = cwe_502_facts()
    topic = facts[0]
    assert "A08" in topic.values["ids"]                    # the ID itself IS in the cited fact
    sentence = "Security Logging and Monitoring Failures (A08) is a category in the OWASP Top 10:2021."
    check = check_sentence(sentence, [topic.id], facts)
    assert not check.ok, "checker accepted A09's name beside A08"


# ---------------- the defect: reason, and the formatter's handling ----------------

import json  # noqa: E402
import glob  # noqa: E402

import pytest  # noqa: E402

from language import kb_names  # noqa: E402
from language.cited_formatter import CitedFormatter  # noqa: E402
from language.facts import build_facts  # noqa: E402
from language.providers import MockProvider  # noqa: E402
from language.service import NeSyService  # noqa: E402

DEFECT = "Security Logging and Monitoring Failures (A08) is a category in the OWASP Top 10:2021."


@pytest.fixture
def names():
    """The names as the running service has them: from the KB snapshot."""
    return kb_names.use_kb(KB)


@pytest.mark.parametrize("source", ["official", "kb"])
def test_defect_is_reported_with_the_reason(source):
    index = kb_names.use_kb(KB) if source == "kb" else kb_names.current()
    assert index.pairing_problems(DEFECT) == [
        "name 'security logging and monitoring failures' beside A08 belongs to A09 "
        "(Security Logging and Monitoring Failures)"]


def test_defect_sentence_is_dropped_and_its_fact_repaired(names):
    """End to end: the formatter drops the wrong sentence; the engine's own sentence states
    the fact instead, so coverage stays complete."""
    facts = cwe_502_facts()
    reply = json.dumps({"sentences": [{"text": DEFECT, "facts": [facts[0].id]}]})
    out = CitedFormatter(MockProvider([reply])).explain_facts(facts)
    assert all(s.text != DEFECT for s in out.sentences)
    assert any(s.source == "engine" and "A08" in s.text for s in out.sentences), \
        [s.text for s in out.sentences]
    assert out.metrics["rejected_sentences"] == 1 and out.metrics["final_coverage"] == 1.0


# ---------------- right pairings pass ----------------

@pytest.mark.parametrize("text", [
    "Software and Data Integrity Failures (A08) is a category in the OWASP Top 10:2021.",
    "A08 Software and Data Integrity Failures includes CWE-502.",
    "A08: Software and Data Integrity Failures.",
    "Logging Failures (A09) was detected by rule A09-R1.",          # the cite prompt's short form
    "Integrity Failures (A08) are serious.",
    "A03 Injection was detected by rule A03-R4.",                   # A03 inside A03-R4 is the rule
    "Valid Accounts (T1078) lets attackers sign in.",
    "T1110 Brute Force tries many passwords.",
    "Initial Access (T1078) -> Persistence (T1078) -> Privilege Escalation (T1078).",
    "Attackers can exploit A07 with these MITRE techniques: T1078 Valid Accounts, T1110 Brute Force.",
    "TA0001 Initial Access is the first step.",
    "CWE-502 is listed under A08.",
    "Failures (A08) and failures (A07) both matter.",                # one common word: not a name
    "The A08 and A09 categories differ.",
    # Phase 3 replay, S03 (dev set, qwen3:4b): a tactic step after "and", not T1083's name
    "The attack path involves defense impairment (T1600) leading to credential access "
    "(T1040, T1552, T1557) and discovery (T1040), then collection (T1557).",
])
def test_right_pairings_pass(names, text):
    assert names.pairing_problems(text) == []


# ---------------- wrong pairings are rejected, for each kind of KB entry ----------------

@pytest.mark.parametrize("text, belongs", [
    # OWASP categories: name before, after, with a colon, in brackets, a short form
    ("Security Logging and Monitoring Failures (A08) is a category.", "A09"),
    ("A08 Security Logging and Monitoring Failures is a category.", "A09"),
    ("A09: Software and Data Integrity Failures.", "A08"),
    ("A01 (Injection) is common.", "A03"),
    ("Monitoring Failures (A08) are common.", "A09"),
    ("Broken Access Control A03 is common.", "A01"),
    # techniques
    ("Brute Force (T1078) guesses passwords.", "T1110"),
    ("T1190 Valid Accounts is used.", "T1078"),
    ("Supply Chain Compromise (T1110) is common.", "T1195"),
    # tactics (by TA ID)
    ("TA0001 Credential Access starts the attack.", "Credential Access"),
    ("Persistence (TA0006) keeps access.", "Persistence"),
    # CWE IDs beside the name of another KB entry
    ("CWE-502 (Security Logging and Monitoring Failures) is a weakness.", "A09"),
    ("CWE-79 Valid Accounts is a weakness.", "T1078"),
    # across kinds
    ("Injection (T1190) is the technique.", "A03"),
    ("Brute Force (A07) is a category.", "T1110"),
    # Phase 3 replay, M07 (dev set, qwen3:4b, accepted by check-1.4): the same defect
    ("Broken Access Control (A07) was detected by rule A07-R4.", "A01"),
])
def test_wrong_pairings_are_rejected(names, text, belongs):
    problems = names.pairing_problems(text)
    assert len(problems) == 1 and belongs in problems[0], problems


def test_wrong_pairing_fails_the_whole_sentence_check(names):
    facts = cwe_502_facts()
    ok = check_sentence("Software and Data Integrity Failures (A08) is a category.", [facts[0].id], facts)
    assert ok.ok, ok.problems
    bad = check_sentence("Injection (A08) is a category.", [facts[0].id], facts)
    assert not bad.ok and any(p.startswith("name 'injection' beside A08 belongs to A03") for p in bad.problems)


def test_cwe_names_are_checked_once_the_kb_has_them():
    kb = dict(vars(KB), cwe_names={"CWE-502": "Deserialization of Untrusted Data",
                                   "CWE-22": "Path Traversal"})
    index = kb_names.use_kb(kb)
    assert index.pairing_problems("CWE-502 Deserialization of Untrusted Data is a weakness.") == []
    problems = index.pairing_problems("CWE-22 Deserialization of Untrusted Data is a weakness.")
    assert len(problems) == 1 and "CWE-502" in problems[0]
    # Without CWE names (the KB today) a wrong CWE NAME cannot be detected: a known limit.
    assert kb_names.use_kb(KB).pairing_problems("CWE-22 Deserialization of Untrusted Data.") == []


# ---------------- the engine's own sentences always pass ----------------

def _all_describe_facts():
    targets = list(KB.categories) + list(KB.techniques)
    targets += ["initial access", "credential access", "persistence", "privilege escalation"]
    targets += sorted({c for cs in KB.cwes.values() for c in cs})
    questions = ["what is {}", "how severe is {}", "which CWEs are in {}", "how do attackers use {}",
                 "how do I prevent {}", "what are the signs of {}"]
    for t in targets:
        for q in questions:
            target, label = resolve_topic(KB, t, q.format(t))
            if target is None:
                continue
            aspects, _ = detect_aspects(q.format(t), target.kind, target.name)
            yield build_describe_facts(target, lookup(KB, target), aspects, label)


def test_every_engine_describe_sentence_passes(names):
    n = 0
    for facts in _all_describe_facts():
        for f in facts:
            check = check_sentence(f.sentence, [f.id], facts)
            assert check.ok, (f.sentence, check.problems)
            n += 1
    assert n > 100


def test_every_engine_assess_sentence_passes():
    """All 161 stored Phase 3 payloads: every engine sentence still passes."""
    n = 0
    for path in sorted(glob.glob("data/cited_check_*.json")):
        for row in json.load(open(path, encoding="utf-8"))["rows"]:
            facts = build_facts(row["payload"])
            for f in facts:
                check = check_sentence(f.sentence, [f.id], facts)
                assert check.ok, (path, row["id"], f.sentence, check.problems)
                n += 1
    assert n > 1000


# ---------------- names come from the KB when the service starts ----------------

def test_the_service_registers_the_kb_names():
    from types import SimpleNamespace as NS
    NeSyService(NS(kb=KB), router=None, prove_fn=None, payload_fn=None)
    index = kb_names.current()
    assert ("technique", "T1195") in index.by_key and ("category", "A09") in index.by_key


def test_official_names_match_this_kb():
    for cid, cat in KB.categories.items():
        assert kb_names.OWASP_2021[cid] == cat["name"]
