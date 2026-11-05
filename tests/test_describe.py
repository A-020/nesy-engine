"""Unit tests for the describe intent: topic resolution, aspects, KB lookup,
fact units, checker 1.5 and the service branch. No model and no Neo4j: the
KB is a small fake with the same fields as the Phase 2 KnowledgeSnapshot.
"""
import json
from types import SimpleNamespace

from language import describe
from language.cited_formatter import CitedFormatter, check_sentence, expresses
from language.describe import (build_describe_facts, detect_aspects, lookup, resolve_goal,
                               resolve_topic)
from language.providers import MockProvider
from language.router import Router
from tests.test_parser import FakeNormaliser
from tests.test_service import FakePipeline, PROVEN_A03

Rule = SimpleNamespace

KB = SimpleNamespace(
    categories={
        "A01": {"name": "Broken Access Control", "severity": "High", "cvss_range": "7.0-9.0"},
        "A03": {"name": "Injection", "severity": "Critical", "cvss_range": "8.0-9.8"},
        "A07": {"name": "Identification and Authentication Failures", "severity": "High",
                "cvss_range": "7.0-8.8"},
    },
    detection_rules=[
        Rule(rule_id="A01-R1", concludes="A01", requires=("no access control",)),
        Rule(rule_id="A01-R2", concludes="A01", requires=("idor",)),
        Rule(rule_id="A03-R4", concludes="A03", requires=("unsanitised input",)),
        Rule(rule_id="A07-R1", concludes="A07", requires=("no mfa",)),
    ],
    exploits={"A01": ["T1078"], "A03": ["T1190"], "A07": ["T1078", "T1110"]},
    techniques={"T1078": {"name": "Valid Accounts", "is_subtechnique": False},
                "T1110": {"name": "Brute Force", "is_subtechnique": False},
                "T1190": {"name": "Exploit Public-Facing Application", "is_subtechnique": False}},
    tactics={"T1078": ["initial-access", "persistence"], "T1110": ["credential-access"],
             "T1190": ["initial-access"]},
    owasp_mitigations={"A01": ["Deny by default", "Enforce record ownership"],
                       "A03": ["Use parameterized queries"]},
    mitre_mitigations={"T1110": [{"id": "M1032", "name": "Multi-factor Authentication"}]},
    cwes={"A01": ["CWE-22", "CWE-284", "CWE-862"], "A03": ["CWE-79", "CWE-89"],
          "A07": ["CWE-287"]},
)


def resolve(topic, text=""):
    return resolve_topic(KB, topic, text or topic or "")


def facts_for(topic, text):
    target, label = resolve(topic, text)
    aspects, _ = detect_aspects(text, target.kind if target else "category",
                                target.name if target else "")
    return build_describe_facts(target, lookup(KB, target), aspects, label)


def kinds(facts):
    return [f.kind for f in facts]


# ---------------- Topic resolution ----------------

def test_resolve_by_category_name():
    t, _ = resolve("broken access control", "what is broken access control severity")
    assert (t.kind, t.id) == ("category", "A01") and t.method == "topic name: exact"


def test_resolve_by_id_in_user_text_first():
    t, _ = resolve("Injection", "What is A01?")
    assert t.id == "A01"            # the user's own ID wins over the model's topic


def test_resolve_cwe_and_reverse_mapping():
    t, _ = resolve("CWE-862", "CWE-862 weaknesses")
    assert (t.kind, t.id, t.categories) == ("cwe", "CWE-862", ["A01"])


def test_resolve_cwe_written_loosely():
    t, _ = resolve("cwe 89", "tell me about cwe 89")
    assert t.id == "CWE-89" and t.categories == ["A03"]


def test_unknown_cwe_is_reported_not_guessed():
    t, label = resolve("CWE-826", "CWE-826 weaknesses")
    assert t is None and label == "CWE-826"


def test_resolve_technique_and_tactic():
    assert resolve("T1190")[0].kind == "technique"
    t, _ = resolve("initial access", "what is initial access")
    assert (t.kind, t.id, t.name) == ("tactic", "initial-access", "Initial Access")


def test_name_inside_longer_topic():
    t, _ = resolve("sql injection", "what is sql injection")
    assert t.id == "A03"


def test_partial_name_only_when_unique():
    assert resolve("access control", "what is access control")[0].id == "A01"
    kb = SimpleNamespace(**{**vars(KB), "categories": {
        **KB.categories, "A10": {"name": "Server-Side Request Forgery (SSRF)", "severity": "High"}}})
    assert resolve_topic(kb, "SSRF", "what is SSRF")[0].id == "A10"
    # "failures" sits in two names here, so it resolves to nothing
    kb2 = SimpleNamespace(**{**vars(KB), "categories": {
        **KB.categories, "A09": {"name": "Security Logging and Monitoring Failures", "severity": "Medium"}}})
    assert resolve_topic(kb2, "failures", "failures")[0] is None


def test_text_scan_when_topic_misses():
    t, _ = resolve_topic(KB, "something odd", "How severe is Injection?")
    assert t.id == "A03" and t.method.startswith("text")


def test_resolve_goal_for_verify():
    assert resolve_goal(KB, "A03", "") == ("A03", None)
    goal, note = resolve_goal(KB, "broken-access-control", "Is my app open to broken access control?")
    assert goal == "A01" and "resolved to A01" in note
    assert resolve_goal(KB, "A11", "")[0] == "A11"          # engine reports it as unknown
    assert resolve_goal("kb", "A03", "") == ("A03", None)   # no snapshot: unchanged


# ---------------- Aspects ----------------

def test_aspects_from_keywords():
    assert detect_aspects("what is broken access control severity", "category") == (["severity"], False)
    assert detect_aspects("How do I fix A03 and how is it detected?", "category") == (
        ["signs", "mitigations"], False)


def test_topic_name_is_not_a_keyword():
    assert detect_aspects("What does exploit public-facing application mean?", "technique",
                          "Exploit Public-Facing Application")[1] is True
    assert detect_aspects("how is A08 detected and fixed", "category")[0] == ["signs", "mitigations"]


def test_kind_word_is_not_a_keyword():
    assert detect_aspects("What is the initial access tactic?", "tactic", "Initial Access")[1] is True
    assert detect_aspects("Which techniques are part of credential access?", "tactic",
                          "Credential Access")[0] == ["attacks"]


def test_cwe_id_is_not_a_keyword():
    aspects, overview = detect_aspects("CWE-862 weaknesses", "cwe")
    assert overview and aspects == list(describe.OVERVIEW["cwe"])


def test_no_keyword_gives_overview():
    aspects, overview = detect_aspects("what is A01", "category")
    assert overview and "cwes" in aspects and "mitigations" in aspects


# ---------------- Facts ----------------

def test_severity_question_gives_two_facts():
    facts = facts_for("broken access control", "what is broken access control severity")
    assert kinds(facts) == ["topic", "cat_severity"]
    assert facts[1].text == "The knowledge base rates A01 severity HIGH, CVSS range 7.0-9.0"
    assert facts[1].values["numbers"] == ["7.0", "9.0"]


def test_category_overview():
    facts = facts_for("A01", "what is A01")
    assert kinds(facts) == ["topic", "cat_severity", "cwe_list", "signs", "techniques_of",
                            "tactics_of", "mitigation", "mitigation"]
    signs = facts[3]
    assert signs.rules == ["A01-R1", "A01-R2"] and "idor, no access control" in signs.text
    assert not facts[5].required                        # tactics are optional


def test_cwe_overview_links_to_category():
    facts = facts_for("CWE-862", "CWE-862 weaknesses")
    assert facts[0].text.startswith("CWE-862 is a weakness (CWE) that the knowledge base maps to A01")
    assert facts[0].values["cwes"] == ["CWE-862"]
    assert all(f.finding == "A01" for f in facts)


def test_technique_facts():
    facts = facts_for("T1110", "How do attackers use T1110 and how do I prevent it?")
    assert kinds(facts) == ["topic", "tactics_of", "mitigation"]
    assert facts[2].text == "T1110 mitigation: M1032 Multi-factor Authentication"


def test_tactic_facts():
    facts = facts_for("initial access", "what is initial access")
    assert kinds(facts) == ["topic", "techniques_of", "categories_of"]
    assert "A01 Broken Access Control" in facts[2].text and "A03 Injection" in facts[2].text


def test_unknown_fact():
    facts = facts_for("CWE-826", "CWE-826 weaknesses")
    assert kinds(facts) == ["unknown"] and "'CWE-826' is not" in facts[0].text


def test_lookup_is_deterministic():
    a = describe.data_hash(lookup(KB, resolve("A01")[0]))
    assert all(describe.data_hash(lookup(KB, resolve("A01")[0])) == a for _ in range(5))


# ---------------- Checker 1.5 ----------------

def test_cwe_ids_are_grounded():
    facts = facts_for("A03", "which CWEs are in A03")
    cwe = next(f for f in facts if f.kind == "cwe_list")
    ok = check_sentence("Injection maps to CWE-79 and CWE-89.", [cwe.id], facts)
    assert ok.ok, ok.problems
    bad = check_sentence("Injection maps to CWE-79, CWE-89 and CWE-94.", [cwe.id], facts)
    assert not bad.ok and "CWE CWE-94 is not in the cited facts" in bad.problems


def test_cwe_prefix_is_not_enough():
    facts = facts_for("A03", "which CWEs are in A03")
    cwe = next(f for f in facts if f.kind == "cwe_list")
    cwe = cwe.model_copy(update={"text": "A03 maps to 1 CWE: CWE-798", "values": {"cwes": ["CWE-798"]}})
    assert not check_sentence("It maps to CWE-79.", [cwe.id], [cwe]).ok


def test_partial_cwe_list_is_not_covered():
    facts = facts_for("A01", "which CWEs are in A01")
    cwe = next(f for f in facts if f.kind == "cwe_list")
    assert not expresses(cwe, "A01 includes CWE-22 and CWE-284.")
    assert expresses(cwe, "A01 includes CWE-22, CWE-284 and CWE-862.")


def test_technique_list_by_id_or_name():
    facts = facts_for("initial access", "what techniques are in initial access")
    techs = next(f for f in facts if f.kind == "techniques_of")
    assert expresses(techs, "Attackers use Valid Accounts and T1190.")
    assert not expresses(techs, "Attackers use Valid Accounts.")


def test_severity_word_is_checked():
    facts = facts_for("A01", "how severe is A01")
    sev = next(f for f in facts if f.kind == "cat_severity")
    assert check_sentence("A01 has high severity.", [sev.id], facts).ok
    assert not check_sentence("A01 has critical severity.", [sev.id], facts).ok


# ---------------- Formatter and service ----------------

def sentences(*items):
    return json.dumps({"sentences": [{"text": t, "facts": f} for t, f in items]})


def test_describe_uses_its_own_prompt():
    facts = facts_for("broken access control", "what is broken access control severity")
    mock = MockProvider([sentences(("Broken Access Control (A01) is an OWASP category.", ["F1"]),
                                   ("It is rated high severity, with a CVSS range of 7.0-9.0.", ["F2"]))])
    exp = CitedFormatter(mock).explain_facts(facts, system=describe.SYSTEM)
    assert mock.calls[0]["system"] == describe.SYSTEM
    assert exp.metrics["final_coverage"] == 1.0 and exp.metrics["repaired_facts"] == 0


class KBPipeline(FakePipeline):
    def __init__(self):
        super().__init__()
        self.kb = KB


def service(*replies):
    from language.service import NeSyService
    providers = {"slm": MockProvider(list(replies), name="slm", model="qwen3:4b")}
    proofs = []

    def prove_fn(kb, goal, indicators):
        proofs.append(goal)
        return {**PROVEN_A03, "input": list(indicators)}

    svc = NeSyService(KBPipeline(), Router(providers, FakeNormaliser()), prove_fn,
                      payload_fn=lambda r: {})
    return svc, proofs


def describe_reply(topic):
    return json.dumps({"intent": "describe", "indicators": [], "goal": None, "topic": topic})


def test_service_describe_reads_the_kb_without_inference():
    reply = sentences(("Broken Access Control (A01) is an OWASP category.", ["F1"]),
                      ("The knowledge base rates it high severity.", ["F2"]))
    svc, proofs = service(describe_reply("broken access control"), reply)
    r = svc.ask("what is broken access control severity")
    assert r.status == "ok" and r.intent == "describe" and r.topic == "A01"
    assert r.engine["kind"] == "lookup" and r.engine["result"]["aspects"] == ["severity"]
    assert proofs == [] and svc.pipeline.calls == []          # no inference run
    assert r.explanation["metrics"]["final_coverage"] == 1.0
    assert r.versions["describe_prompt"] == describe.DESCRIBE_VERSION


def test_service_describe_unknown_topic():
    svc, _ = service(describe_reply("CWE-826"),
                     sentences(("CWE-826 is not in the knowledge base.", ["F1"])))
    r = svc.ask("CWE-826 weaknesses")
    assert r.status == "ok" and r.topic == "CWE-826"
    assert r.explanation["facts"][0]["kind"] == "unknown"


def test_service_verify_resolves_a_goal_name():
    reply = json.dumps({"intent": "verify", "indicators": ["unsanitised input"],
                        "goal": "broken access control"})
    svc, proofs = service(reply, sentences(("Injection (A03) is proven from the evidence.", ["F1"])))
    r = svc.ask("Is my app open to broken access control? It takes unsanitised input.")
    assert proofs == ["A01"] and r.goal == "A01"
    assert "resolved to A01" in r.engine["goal_resolution"]
