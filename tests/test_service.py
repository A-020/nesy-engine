"""Unit tests for Task 3.9: verify fact units, verdict polarity and the service.

Proof dictionaries follow the structure of engine/backward_engine.py (Phase 2).
No model and no Neo4j: the engine parts are passed in as fakes.
"""
import json

import pytest

from language.cited_formatter import CitedFormatter, check_sentence
from language.providers import MockProvider, ProviderError
from language.router import Router
from language.service import OUT_OF_SCOPE_MESSAGE, NeSyService
from language.verify_facts import build_verify_facts
from tests.test_cited import PAYLOAD
from tests.test_parser import FakeNormaliser

PROVEN_A03 = {
    "goal": "A03", "type": "vulnerability", "name": "Injection", "proven": True,
    "proved_by": ["A03-R4"],
    "rules": [{"rule_id": "A03-C1", "satisfied": False, "progress": "1/2",
               "conditions": [{"indicator": "unsanitised input", "satisfied": True},
                              {"indicator": "no parameterized", "satisfied": False}],
               "missing": ["no parameterized"]},
              {"rule_id": "A03-R4", "satisfied": True, "progress": "1/1",
               "conditions": [{"indicator": "unsanitised input", "satisfied": True}], "missing": []}],
    "closest": None, "input": ["unsanitised input"], "trace": []}

NOT_PROVEN_A07 = {
    "goal": "A07", "type": "vulnerability", "name": "Authentication Failures", "proven": False,
    "proved_by": [], "rules": [],
    "closest": {"no_evidence": True, "any_of": ["no mfa", "no rate limiting"]},
    "input": [], "trace": []}

CLOSEST_A03 = {**PROVEN_A03, "proven": False, "proved_by": [],
               "rules": [PROVEN_A03["rules"][0]],
               "closest": {"no_evidence": False, "rule_id": "A03-C1", "progress": "1/2",
                           "missing": ["no parameterized"]}}

TECHNIQUE = {"goal": "T1190", "type": "technique", "name": "Exploit Public-Facing Application",
             "proven": True, "proved_by": ["A03"], "supported_by": [PROVEN_A03],
             "input": ["unsanitised input"], "trace": []}

TACTIC_NO = {"goal": "initial-access", "type": "tactic", "proven": False, "proved_by": [],
             "supported_by": [{**TECHNIQUE, "proven": False}], "input": [], "trace": []}

UNKNOWN = {"goal": "A11", "type": "unknown", "proven": False,
           "reason": "Goal is not a category, technique or tactic in the KB", "input": [], "trace": []}


def kinds(facts):
    return [f.kind for f in facts]


def fid(facts, kind):
    return next(f.id for f in facts if f.kind == kind)


# ---------------- Verify facts ----------------

def test_proven_vulnerability_facts():
    facts = build_verify_facts(PROVEN_A03)
    assert kinds(facts) == ["verdict", "evidence_given", "rule_met"]
    assert facts[0].text == "Injection (A03) is PROVEN from the given evidence"
    assert facts[2].rules == ["A03-R4"]


def test_not_proven_lists_any_of():
    facts = build_verify_facts(NOT_PROVEN_A07)
    assert kinds(facts) == ["verdict", "evidence_given", "missing"]
    assert "no mfa, no rate limiting" in facts[2].text
    assert facts[1].text == "No recognised evidence was given"


def test_closest_rule_is_reported():
    facts = build_verify_facts(CLOSEST_A03)
    missing = facts[-1]
    assert missing.kind == "missing" and missing.rules == ["A03-C1"]
    assert "1/2 met" in missing.text and "no parameterized" in missing.text


def test_technique_supported_by_vulnerability():
    facts = build_verify_facts(TECHNIQUE)
    via = next(f for f in facts if f.kind == "via")
    assert via.text == "T1190 is supported because Injection (A03) is proven"


def test_unproven_tactic_lists_candidates():
    facts = build_verify_facts(TACTIC_NO)
    assert facts[0].text == "Initial Access (initial-access) is NOT PROVEN from the given evidence"
    assert "T1190" in facts[-1].text


def test_unknown_goal_and_unmatched():
    facts = build_verify_facts(UNKNOWN, unmatched=["uses blockchain"])
    assert kinds(facts) == ["unknown"]
    facts = build_verify_facts(PROVEN_A03, unmatched=["uses blockchain"])
    assert facts[-1].kind == "unmatched"


def test_verify_facts_are_deterministic():
    a = [f.model_dump() for f in build_verify_facts(TECHNIQUE)]
    b = [f.model_dump() for f in build_verify_facts(TECHNIQUE)]
    assert a == b


# ---------------- Verdict polarity ----------------

@pytest.mark.parametrize("proof, text, ok", [
    (PROVEN_A03, "Injection (A03) is proven by the evidence.", True),
    (PROVEN_A03, "Injection (A03) is not proven.", False),                 # denies a proven goal
    (PROVEN_A03, "A03 cannot be confirmed from what you described.", False),
    (NOT_PROVEN_A07, "Authentication Failures (A07) is not proven.", True),
    (NOT_PROVEN_A07, "There is no evidence for A07.", True),
    (NOT_PROVEN_A07, "Authentication Failures (A07) applies to your app.", False),   # flips it
])
def test_verdict_polarity(proof, text, ok):
    facts = build_verify_facts(proof)
    assert check_sentence(text, [facts[0].id], facts).ok is ok


def test_evidence_words_are_not_read_as_denial():
    proof = {**PROVEN_A03, "input": ["no parameterized"], "goal": "A03"}
    facts = build_verify_facts(proof)
    assert check_sentence("A03 is proven because there is no parameterized query.",
                          [facts[0].id], facts).ok


def test_flipped_verdict_is_repaired_with_engine_sentence():
    facts = build_verify_facts(NOT_PROVEN_A07)
    reply = json.dumps({"sentences": [{"text": "Authentication Failures (A07) applies to your app.",
                                       "facts": [facts[0].id]}]})
    exp = CitedFormatter(MockProvider([reply])).explain_facts(facts)
    assert "Authentication Failures (A07) is not proven from the given evidence." in exp.text
    assert "applies to your app" not in exp.text
    assert exp.metrics["final_coverage"] == 1.0


# ---------------- Service ----------------

class FakePipeline:
    def __init__(self):
        self.normaliser = FakeNormaliser()
        self.kb = "kb"
        self.calls = []

    def analyse(self, indicators):
        self.calls.append(list(indicators))
        return {"result_hash": "abc123", "vulnerabilities": [], "trace": [{"rule_id": "A03-R4"}]}


def service(*replies, proof=PROVEN_A03, llm=None):
    providers = {"slm": MockProvider(list(replies), name="slm", model="qwen3:4b")}
    if llm is not None:
        providers["llm"] = llm
    proofs = []

    def prove_fn(kb, goal, indicators):
        proofs.append((goal, list(indicators)))
        return {**proof, "input": list(indicators)}

    svc = NeSyService(FakePipeline(), Router(providers, FakeNormaliser()), prove_fn,
                      payload_fn=lambda result: PAYLOAD)
    return svc, proofs


def parse(intent, indicators=(), goal=None):
    return json.dumps({"intent": intent, "indicators": list(indicators), "goal": goal})


def summary_reply(fact_id="F1", text="The overall severity is HIGH with a composite score of 8.5."):
    return json.dumps({"sentences": [{"text": text, "facts": [fact_id]}]})


def test_assess_runs_forward_chaining_and_explains():
    svc, _ = service(parse("assess", ["no rate limiting"]), summary_reply())
    r = svc.ask("My login has no rate limiting.")
    assert r.status == "ok" and r.intent == "assess" and r.engine["kind"] == "forward"
    assert r.engine["result_hash"] == "abc123" and svc.pipeline.calls == [["no rate limiting"]]
    assert r.explanation["metrics"]["final_coverage"] == 1.0
    assert [s.stage for s in r.route] == ["parse", "format"]
    assert set(r.timings_ms) == {"parse", "engine", "explain", "total"}


def test_verify_runs_backward_chaining_with_canonical_indicators():
    reply = summary_reply("F1", "Injection (A03) is proven from the evidence.")
    svc, proofs = service(parse("verify", ["unsanitised input"], "A03"), reply)
    r = svc.ask("Is my app open to A03? It takes unsanitised input.")
    assert r.status == "ok" and r.intent == "verify" and r.goal == "A03"
    assert r.engine["kind"] == "backward" and proofs == [("A03", ["unsanitised input"])]
    assert r.explanation["facts"][0]["kind"] == "verdict"
    assert svc.pipeline.calls == []                      # forward engine not run


def test_out_of_scope_skips_the_engine():
    svc, proofs = service(parse("out_of_scope"))
    r = svc.ask("Give me a recipe for nasi lemak.")
    assert r.status == "out_of_scope" and r.message == OUT_OF_SCOPE_MESSAGE
    assert r.engine is None and svc.pipeline.calls == [] and proofs == []


def test_parse_error_message():
    bad = parse("assess")                                 # no indicators: fails validation
    svc, _ = service(bad, bad)
    r = svc.ask("???")
    assert r.status == "parse_error" and "rephrase" in r.message and r.engine is None


def test_unavailable_model_is_reported_not_switched():
    svc, _ = service(ProviderError("Ollama down"))
    r = svc.ask("x")
    assert r.status == "model_unavailable" and "Switch to Gemini" in r.message


def test_llm_failing_during_formatting_shows_engine_sentences_not_slm():
    # Gemini parses, then fails while formatting (no reply left = provider error).
    llm = MockProvider([parse("assess", ["no rate limiting"])], name="llm", model="gemini", remaining=5)
    svc, _ = service(llm=llm)
    r = svc.ask("My login has no rate limiting.", mode="llm")
    assert r.status == "ok" and r.route[0].used == "llm" and r.route[1].used == "engine"
    assert "Switch to the local model" in r.message
    assert r.explanation["metrics"]["final_coverage"] == 1.0
    assert len(svc.router.providers["slm"].calls) == 0        # never switched to the SLM


def test_response_is_json_serialisable():
    svc, _ = service(parse("assess", ["no rate limiting"]), summary_reply())
    json.dumps(svc.ask("My login has no rate limiting.").model_dump())
