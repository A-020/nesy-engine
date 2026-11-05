"""Answer view and attack graph tests.

The engine payloads are REAL: forward chaining (infer), backward chaining
(prove) and the describe lookup run on the fake KB from tests/test_loader.py,
so no Neo4j is needed. No model is used.
"""
import json

import pytest

from api.answer_view import VIEW_VERSION, build_view
from api.graph import FORWARD_LAYERS, build_graph, tactic_order
from engine.backward_engine import prove
from engine.forward_engine import KILL_CHAIN, infer
from kb.loader import build_snapshot
from language import describe
from tests.test_api_messages import client_for, events_of, new_chat, send  # noqa: F401
from tests.test_loader import fake_rows

KB = build_snapshot(fake_rows())


def forward_response(indicators=("unsanitised input", "no rate limiting")):
    result = infer(KB, list(indicators))
    return {"status": "ok", "query": "q", "mode": "slm", "intent": "assess",
            "parsed": {"indicators": list(indicators),
                       "trace": [{"raw": "x", "action": "kept", "output": ["x"], "grounding": 1.0,
                                  "note": "n"}]},
            "engine": {"kind": "forward", "result_hash": result["result_hash"], "result": result},
            "explanation": {"text": "A03 was found.", "source": "model", "metrics": {"facts": 2.0},
                            "checks": [{"huge": "x" * 500}], "raw_output": "y" * 500,
                            "sentences": [{"text": "A03 was found.", "facts": ["F2"],
                                           "source": "model"}],
                            "facts": [{"id": "F2", "kind": "detected", "finding": "A03",
                                       "text": "A03 detected", "required": True,
                                       "rules": ["A03-R4"], "values": {"ids": ["A03"]}}]},
            "route": [{"stage": "parse", "used": "slm"}], "timings_ms": {"total": 9},
            "versions": {"checker": "check-1.5"}}


def backward_response(goal, indicators):
    proof = prove(KB, goal, indicators)
    return {"status": "ok", "query": "q", "mode": "slm", "intent": "verify", "goal": goal,
            "engine": {"kind": "backward", "result_hash": "h", "result": proof, "unmatched": []},
            "explanation": {"sentences": [], "facts": []}, "route": [], "timings_ms": {},
            "versions": {}}


def lookup_response(topic):
    target, _ = describe.resolve_topic(KB, topic, topic)
    data = describe.lookup(KB, target)
    result = {"topic": topic, "resolved": target.model_dump(), "aspects": ["attacks"],
              "overview": True, "data": data}
    return {"status": "ok", "query": topic, "mode": "slm", "intent": "describe", "topic": target.id,
            "engine": {"kind": "lookup", "result_hash": "h", "result": result},
            "explanation": {"sentences": [], "facts": []}, "route": [], "timings_ms": {},
            "versions": {}}


def nodes(graph, kind=None):
    return [n for n in graph["nodes"] if kind is None or n["kind"] == kind]


def edges(graph, relation):
    return {(e["source"], e["target"]) for e in graph["edges"] if e["relation"] == relation}


# ---------------------------------------------------------------- the view

def test_assess_view_sections():
    resp = forward_response()
    v = build_view(resp, run_id="r1")
    assert v["view_version"] == VIEW_VERSION and v["run_id"] == "r1"
    assert [f["id"] for f in v["findings"]] == [x["id"] for x in
                                                 resp["engine"]["result"]["vulnerabilities"]]
    a03 = next(f for f in v["findings"] if f["id"] == "A03")
    assert a03["detected_by"] == ["A03-R4"] and a03["mitigations"]
    assert set(a03["cves"]) == {"total", "shown", "items"}
    assert v["severity"]["level"] == resp["engine"]["result"]["severity"]["level"]
    assert v["techniques"] and all("mitigations" in t for t in v["techniques"])
    assert v["attack_chains"][0]["steps"][0]["tactic_name"]
    assert v["verdict"] is None and v["lookup"] is None


def test_sentences_carry_their_rules_for_the_highlight():
    v = build_view(forward_response())
    assert v["answer"]["sentences"][0]["rules"] == ["A03-R4"]
    assert v["facts"] == [{"id": "F2", "kind": "detected", "finding": "A03", "required": True,
                           "rules": ["A03-R4"]}]


def test_internal_formatter_data_is_not_sent():
    text = json.dumps(build_view(forward_response()))
    assert "x" * 500 not in text and "y" * 500 not in text     # checks and raw output
    assert '"values"' not in text                               # checker fact values


def test_parameters_and_audit():
    resp = forward_response()
    v = build_view(resp)
    assert v["parameters"]["indicators"] == resp["engine"]["result"]["input"]["indicators"]
    # Pipeline.analyse() adds the normaliser report; infer() alone (used here) does not.
    assert v["parameters"]["normalisation"] == resp["engine"]["result"]["input"].get(
        "normalisation", [])
    assert v["parameters"]["parser_trace"] == [{"raw": "x", "action": "kept", "output": ["x"],
                                                "note": "n"}]
    audit = v["audit"]
    assert audit["result_hash"] == resp["engine"]["result_hash"]
    assert audit["trace"] == resp["engine"]["result"]["trace"]   # the full audit trail
    assert sum(audit["rules_fired"].values()) == len(resp["engine"]["result"]["rules_fired"])
    assert audit["versions"] == {"checker": "check-1.5"}


def test_verify_view():
    v = build_view(backward_response("A03", ["unsanitised input"]))
    assert v["verdict"]["proven"] and v["verdict"]["proved_by"] == ["A03-R4"]
    assert v["parameters"]["indicators"] == ["unsanitised input"]
    assert v["findings"] == [] and v["graph"]["kind"] == "backward"


def test_describe_view():
    v = build_view(lookup_response("A03"))
    assert v["lookup"]["data"]["category"]["id"] == "A03" and v["graph"]["kind"] == "lookup"


@pytest.mark.parametrize("resp", [None, {}])
def test_no_response_no_view(resp):
    assert build_view(resp) is None


def test_out_of_scope_view_has_message_and_no_graph():
    v = build_view({"status": "out_of_scope", "query": "q", "mode": "slm",
                    "intent": "out_of_scope", "message": "Out of scope.", "explanation": None,
                    "engine": None})
    assert v["message"] == "Out of scope." and v["graph"] is None and v["audit"] is None
    assert v["answer"] is None and v["sources"] == []


def test_view_is_json_safe_and_does_not_change_the_response():
    resp = forward_response()
    before = json.dumps(resp, sort_keys=True)
    json.dumps(build_view(resp))
    assert json.dumps(resp, sort_keys=True) == before


# ---------------------------------------------------------------- graph: forward

def test_forward_graph_follows_the_engine_exactly():
    result = forward_response()["engine"]["result"]
    g = build_graph({"kind": "forward", "result": result})
    assert g["layers"] == FORWARD_LAYERS
    ids = {n["id"] for n in g["nodes"]}
    for e in g["edges"]:                                    # no dangling edges
        assert e["source"] in ids and e["target"] in ids
    detections = [s for s in result["trace"] if s["rule_type"] == "DETECTION"]
    assert edges(g, "triggers") == {(f"ind:{c}", f"rule:{s['rule_id']}")
                                    for s in detections for c in s["conditions"]}
    assert edges(g, "detects") == {(f"rule:{r}", f"vuln:{v['id']}")
                                   for v in result["vulnerabilities"] for r in v["detected_by"]}
    assert edges(g, "exploited_by") == {(f"vuln:{c}", f"tech:{t['id']}")
                                        for t in result["techniques"] for c in t["exploits"]}
    assert edges(g, "serves") == {(f"tech:{t['id']}", f"tac:{ta}")
                                  for t in result["techniques"] for ta in t["tactics"]}


def test_tactics_are_in_kill_chain_order_and_layers_are_dense():
    g = build_graph(forward_response()["engine"])
    tactics = sorted(nodes(g, "tactic"), key=lambda n: n["order"])
    assert [tactic_order(n["ref"]) for n in tactics] == sorted(tactic_order(n["ref"]) for n in tactics)
    for layer in range(len(g["layers"])):
        orders = sorted(n["order"] for n in g["nodes"] if n["layer"] == layer)
        assert orders == list(range(len(orders)))


def test_attack_chain_next_edges():
    result = forward_response()["engine"]["result"]
    g = build_graph({"kind": "forward", "result": result})
    expected = {(f"tac:{a['tactic']}", f"tac:{b['tactic']}", ch["vulnerability"])
                for ch in result["attack_chains"] for a, b in zip(ch["steps"], ch["steps"][1:])}
    got = {(e["source"], e["target"], e["chain"]) for e in g["edges"] if e["relation"] == "next"}
    assert got == expected


def test_unused_indicator_and_node_details():
    g = build_graph(forward_response(("unsanitised input", "no rate limiting",
                                      "verbose errors"))["engine"])
    ind = {n["ref"]: n["status"] for n in nodes(g, "indicator")}
    assert ind["unsanitised input"] == "matched"
    vuln = next(n for n in nodes(g, "vulnerability") if n["ref"] == "A03")
    assert vuln["status"] == "detected" and vuln["severity"] and "score" in vuln
    assert vuln["url"] == "https://owasp.org/Top10/A03_2021-Injection/"
    assert all("url" not in n for n in nodes(g, "indicator") + nodes(g, "rule"))
    assert all(v is not None for n in g["nodes"] for v in n.values())


def test_no_indicators_no_graph():
    assert build_graph({"kind": "forward", "result": infer(KB, [])}) is None


# ---------------------------------------------------------------- graph: backward and lookup

def test_backward_graph_marks_present_and_missing():
    g = build_graph(backward_response("A03", ["raw sql query"])["engine"])
    assert g["root"] == "vuln:A03"
    root = next(n for n in g["nodes"] if n["id"] == "vuln:A03")
    assert root["status"] in ("proven", "not_proven")
    status = {n["ref"]: n["status"] for n in nodes(g, "indicator")}
    assert status["raw sql query"] == "present" and "missing" in status.values()
    rules = {n["ref"]: n for n in nodes(g, "rule")}
    assert rules["A03-C1"]["status"] == "unsatisfied" and rules["A03-C1"]["progress"] == "1/2"


def test_backward_tactic_graph_reaches_down_to_indicators():
    g = build_graph(backward_response("initial-access", ["unsanitised input"])["engine"])
    assert g["root"] == "tac:initial-access"
    kinds = {n["kind"] for n in g["nodes"]}
    assert {"tactic", "technique", "vulnerability", "rule", "indicator"} <= kinds
    assert next(n for n in g["nodes"] if n["id"] == g["root"])["status"] == "proven"


def test_unknown_goal_has_no_graph():
    assert build_graph(backward_response("the moon", [])["engine"]) is None


@pytest.mark.parametrize("topic", ["A03", "T1190", "initial-access"])
def test_lookup_graphs(topic):
    g = build_graph(lookup_response(topic)["engine"])
    assert g["kind"] == "lookup" and g["root"]
    ids = {n["id"] for n in g["nodes"]}
    assert g["root"] in ids and all(e["source"] in ids and e["target"] in ids for e in g["edges"])


def test_every_kill_chain_tactic_has_an_order():
    assert [tactic_order(t) for t in KILL_CHAIN] == list(range(len(KILL_CHAIN)))


# ---------------------------------------------------------------- the API

def test_reopened_chat_has_the_same_view_as_the_done_event(client_for):
    client = client_for()                                   # SERVICE_BACKEND=mock
    chat_id = new_chat(client)
    done = events_of(send(client, chat_id))[-1][1]
    opened = client.get(f"/api/conversations/{chat_id}").json()
    user_msg, bot_msg = opened["messages"]
    assert user_msg["view"] is None
    assert bot_msg["view"] == done["message"]["view"]
    assert bot_msg["view"]["run_id"] == bot_msg["run_id"]
    cleared = client.delete(f"/api/conversations/{chat_id}/context").json()
    assert cleared["messages"][1]["view"]["sources"]


def test_json_responses_are_compressed_but_the_stream_is_not(client_for):
    client = client_for()
    chat_id = new_chat(client)
    r = send(client, chat_id)
    assert r.headers.get("content-encoding") is None          # SSE is never gzipped
    r = client.get(f"/api/conversations/{chat_id}", headers={"Accept-Encoding": "gzip"})
    assert r.headers.get("content-encoding") == "gzip" and r.json()["messages"]


def test_forward_graph_without_a_trace_uses_detected_by():
    result = {"input": {"indicators": ["no rate limiting"]},
              "vulnerabilities": [{"id": "A07", "name": "Auth", "detected_by": ["A07-R3"],
                                   "matched_indicators": ["no rate limiting"]}]}
    g = build_graph({"kind": "forward", "result": result})
    assert edges(g, "triggers") == {("ind:no rate limiting", "rule:A07-R3")}
    assert edges(g, "detects") == {("rule:A07-R3", "vuln:A07")}


def test_lookup_graph_for_a_cwe_and_a_sub_technique():
    cwe = build_graph({"kind": "lookup", "result": {"data": {
        "cwe": {"id": "CWE-89", "name": "SQL Injection", "categories": ["A03"]},
        "category": {"id": "A03", "name": "Injection", "techniques": [], "tactics": []}}}})
    assert cwe["root"] == "cwe:CWE-89" and cwe["layers"][0] == "weakness"
    assert edges(cwe, "maps_to") == {("cwe:CWE-89", "vuln:A03")}
    assert next(n for n in cwe["nodes"] if n["id"] == "vuln:A03")["label"] == "Injection"
    sub = build_graph({"kind": "lookup", "result": {"data": {"technique": {
        "id": "T1110.004", "name": "Credential Stuffing",
        "parent": {"id": "T1110", "name": "Brute Force"}, "tactics": ["credential-access"],
        "categories": [{"id": "A07", "name": "Auth"}]}}}})
    assert edges(sub, "subtechnique_of") == {("tech:T1110.004", "tech:T1110")}
    assert next(n for n in sub["nodes"] if n["id"] == "tech:T1110.004")["url"] == \
        "https://attack.mitre.org/techniques/T1110/004/"


@pytest.mark.parametrize("engine", [None, {}, {"kind": "lookup", "result": {"data": {}}},
                                    {"kind": "other", "result": {}}, {"kind": "forward"}])
def test_nothing_to_draw_gives_no_graph(engine):
    assert build_graph(engine) is None
