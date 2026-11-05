"""Task 4.7 tests: source cards with official links.

The facts come from the real Phase 3 fact builders (assess, verify and
describe), so the tests check the builder against the shapes the service
really produces. No Neo4j and no model is used.
"""
import json

import pytest

from api.sources import build_sources, classify, official_url
from language.describe import Target, build_describe_facts
from language.facts import build_facts
from language.verify_facts import build_verify_facts
from tests.test_api_messages import client_for  # noqa: F401  (shared fixture)


def response_for(facts, cited, engine_result=None):
    """An AskResponse dict whose sentences cite the given fact IDs, one sentence each."""
    return {"status": "ok",
            "engine": {"kind": "forward", "result": engine_result or {}},
            "explanation": {
                "facts": [f.model_dump() for f in facts],
                "sentences": [{"text": f"Sentence {i}.", "facts": ids}
                              for i, ids in enumerate(cited, start=1)]}}


def by_id(cards):
    return {c["id"]: c for c in cards}


# ---------------------------------------------------------------- URLs

@pytest.mark.parametrize("ident, kind, url", [
    ("A03", "owasp", "https://owasp.org/Top10/A03_2021-Injection/"),
    ("A10", "owasp", "https://owasp.org/Top10/A10_2021-Server-Side_Request_Forgery_%28SSRF%29/"),
    ("T1190", "technique", "https://attack.mitre.org/techniques/T1190/"),
    ("T1110.004", "technique", "https://attack.mitre.org/techniques/T1110/004/"),
    ("CWE-78", "cwe", "https://cwe.mitre.org/data/definitions/78.html"),
    ("CVE-2021-44228", "cve", "https://nvd.nist.gov/vuln/detail/CVE-2021-44228"),
    ("M1050", "mitigation", "https://attack.mitre.org/mitigations/M1050/"),
    ("initial-access", "tactic", "https://attack.mitre.org/tactics/TA0001/"),
    ("stealth", "tactic", "https://attack.mitre.org/tactics/TA0005/"),
    ("defense-impairment", "tactic", "https://attack.mitre.org/tactics/TA0112/"),
])
def test_official_urls(ident, kind, url):
    found = classify(ident)
    assert found is not None and found[0] == kind
    assert official_url(*found) == url


@pytest.mark.parametrize("value", ["A11", "A00", "A03-R4", "T19", "CWE-", "javascript:alert(1)",
                                   "A03/../../evil", "https://evil.example", "no rate limiting",
                                   "CVE-2021-1", "T1190/../x", "M50"])
def test_anything_that_is_not_a_strict_id_gets_no_link(value):
    assert classify(value) is None


def test_cwe_ids_are_normalised():
    assert classify("cwe-079") == ("cwe", "CWE-79")


# ---------------------------------------------------------------- assess

@pytest.fixture
def assess_facts():
    with open("data/sample_payload.json", encoding="utf-8") as fh:
        return build_facts(json.load(fh))


def test_assess_cards_follow_reading_order_and_mark_cited(assess_facts):
    # F2 = A03 detected, F5 = A03 attack path, F9 = A03 CVEs, F10 = A07 detected
    resp = response_for(assess_facts, [["F1"], ["F2"], ["F10"], ["F5"]],
                        engine_result={"vulnerabilities": [{"id": "A03", "name": "Injection"}],
                                       "techniques": [{"id": "T1190",
                                                       "name": "Exploit Public-Facing Application"}]})
    cards = build_sources(resp)
    ids = [c["id"] for c in cards]
    assert ids[:2] == ["A03", "A07"]                 # first cited in sentence 2, then 3
    a03 = by_id(cards)["A03"]
    assert a03["cited"] and a03["sentences"] == [2, 4] and a03["title"] == "Injection"
    assert a03["publisher"] == "OWASP Top 10:2021" and "F2" in a03["facts"]
    t1190 = by_id(cards)["T1190"]
    assert t1190["cited"] and t1190["sentences"] == [4]
    assert t1190["title"] == "Exploit Public-Facing Application"
    # CVEs of A03 are in F9, which no sentence cites
    cve = by_id(cards)["CVE-2026-102425"]
    assert not cve["cited"] and cve["sentences"] == []
    assert cve["url"] == "https://nvd.nist.gov/vuln/detail/CVE-2026-102425"
    first_uncited = next(i for i, c in enumerate(cards) if not c["cited"])
    assert all(not c["cited"] for c in cards[first_uncited:])


def test_rule_ids_and_indicators_never_become_cards(assess_facts):
    cards = build_sources(response_for(assess_facts, [["F2"], ["F4"]]))
    ids = {c["id"] for c in cards}
    assert not any("-R" in i for i in ids)
    assert not any(" " in i for i in ids)
    assert {c["kind"] for c in cards} <= {"owasp", "technique", "cve"}


def test_title_falls_back_to_the_id(assess_facts):
    cards = by_id(build_sources(response_for(assess_facts, [["F5"]])))
    assert cards["T1059"]["title"] == "T1059"


def test_each_id_gets_one_card(assess_facts):
    cards = build_sources(response_for(assess_facts, [["F2"], ["F3"], ["F6"]]))
    ids = [c["id"] for c in cards]
    assert len(ids) == len(set(ids))
    assert by_id(cards)["A03"]["sentences"] == [1, 2, 3]


# ---------------------------------------------------------------- verify

def test_verify_tactic_goal_links_to_the_tactic_page():
    proof = {"goal": "initial-access", "type": "tactic", "proven": True, "input": ["unsanitised input"],
             "supported_by": [{"goal": "T1190", "type": "technique", "proven": True,
                               "name": "Exploit Public-Facing Application"}]}
    facts = build_verify_facts(proof)
    resp = response_for(facts, [["F1"], ["F3"]], engine_result=proof)
    cards = by_id(build_sources(resp))
    tactic = cards["TA0001"]
    assert tactic["kind"] == "tactic" and tactic["title"] == "Initial Access"
    assert tactic["url"] == "https://attack.mitre.org/tactics/TA0001/" and tactic["cited"]
    assert cards["T1190"]["title"] == "Exploit Public-Facing Application"


def test_verify_unknown_goal_has_no_cards():
    facts = build_verify_facts({"goal": "the moon", "type": "unknown"})
    assert build_sources(response_for(facts, [["F1"]])) == []


# ---------------------------------------------------------------- describe

def test_describe_technique_mitigation_ids_come_from_the_fact_text():
    data = {"technique": {"id": "T1110", "name": "Brute Force", "parent": None,
                          "tactics": ["credential-access"],
                          "categories": [{"id": "A07", "name": "Identification and Authentication Failures"}],
                          "mitigations": [{"id": "M1032", "name": "Multi-factor Authentication"}]}}
    target = Target(kind="technique", id="T1110", name="Brute Force", method="id")
    facts = build_describe_facts(target, data, ["attacks", "categories", "mitigations"])
    resp = response_for(facts, [[f.id] for f in facts], engine_result={"data": data})
    cards = by_id(build_sources(resp))
    assert cards["M1032"]["title"] == "Multi-factor Authentication"
    assert cards["M1032"]["url"] == "https://attack.mitre.org/mitigations/M1032/"
    assert cards["T1110"]["title"] == "Brute Force"
    assert cards["TA0006"]["title"] == "Credential Access"
    assert cards["A07"]["title"] == "Identification and Authentication Failures"
    assert all(c["cited"] for c in cards.values())


def test_describe_cwe_topic_links_to_cwe_and_owasp():
    data = {"category": {"id": "A01", "name": "Broken Access Control", "cwes": ["CWE-862"],
                         "indicators": [], "rules": [], "techniques": [], "tactics": [],
                         "mitigations": [], "severity": "high", "cvss_range": None}}
    target = Target(kind="cwe", id="CWE-862", name="Missing Authorization", method="id",
                    categories=["A01"])
    facts = build_describe_facts(target, data, ["cwes"])
    cards = by_id(build_sources(response_for(facts, [["F1"]], engine_result={"data": data})))
    assert cards["CWE-862"]["url"] == "https://cwe.mitre.org/data/definitions/862.html"
    assert cards["CWE-862"]["cited"] and cards["A01"]["title"] == "Broken Access Control"


# ---------------------------------------------------------------- edge cases

@pytest.mark.parametrize("resp", [None, {}, {"status": "out_of_scope", "explanation": None},
                                  {"explanation": {"facts": [], "sentences": []}}])
def test_no_explanation_means_no_sources(resp):
    assert build_sources(resp) == []


def test_sentence_citing_an_unknown_fact_is_ignored(assess_facts):
    cards = build_sources(response_for(assess_facts, [["F99"], ["F2"]]))
    assert by_id(cards)["A03"]["sentences"] == [2]


# ---------------------------------------------------------------- the API

def test_done_event_view_carries_sources(client_for):
    from tests.test_api_messages import events_of, new_chat, send
    client = client_for()                                    # SERVICE_BACKEND=mock
    done = events_of(send(client, new_chat(client)))[-1]
    assert done[0] == "done"
    cards = by_id(done[1]["message"]["view"]["sources"])
    assert cards["A07"]["cited"] and cards["A07"]["sentences"] == [1]
    assert cards["A07"]["url"] == ("https://owasp.org/Top10/"
                                   "A07_2021-Identification_and_Authentication_Failures/")
    assert not cards["T1110"]["cited"]                       # F2 is not cited by the mock answer


def test_stored_run_is_unchanged_by_sources(client_for):
    from api.models import Run
    from tests.test_api_messages import new_chat, send
    client = client_for()
    chat_id = new_chat(client)
    send(client, chat_id)
    run_id = client.get(f"/api/conversations/{chat_id}").json()["messages"][-1]["run_id"]
    with client.app.state.db.session() as s:
        assert "sources" not in s.get(Run, run_id).response


def test_every_kill_chain_tactic_in_the_engine_has_a_link():
    """The KB uses the engine's KILL_CHAIN slugs. Each must map to an official tactic page."""
    from api.sources import TACTICS
    from engine.forward_engine import KILL_CHAIN
    assert set(KILL_CHAIN) <= set(TACTICS)
