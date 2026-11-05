"""Answer view: the compact answer the browser receives (before Task 4.11).

    build_view(response, run_id=None) -> dict (VIEW_VERSION) or None

The full AskResponse stays in `runs`, unchanged, for evaluation and export.
The browser gets this view instead: in the `done` SSE event, and for every
assistant message when a chat is reopened (GET /api/conversations/{id}).
Like the sources (Task 4.7), the view is derived from the stored response,
never stored itself, so it can always be rebuilt.

Sections (each None or empty when it does not apply):
    status, intent, mode, query, message, goal, topic
    answer       {text, source, sentences: [{text, facts, rules, source}], metrics}
                 rules = the rule IDs behind the facts a sentence cites
                 (for the sentence-to-rule highlight, Task 4.15)
    facts        [{id, kind, finding, required, rules}]   (the wording is in answer.sentences)
    severity     {level, score, method}                                   assess
    findings     [{id, name, severity, score, confidence, detected_by,
                   matched_indicators, mitigations, cves: {total, shown, items}}]
    techniques   [{id, name, exploits, tactics, mitigations: [{id, name}]}]
    attack_chains[{vulnerability, name, steps: [{tactic, tactic_name, techniques}]}]
    verdict      {goal, type, name, proven, proved_by, closest, rules,
                  supported_by: [{goal, type, name, proven}]}             verify
    lookup       {resolved, aspects, overview, data}                       describe
    parameters   {indicators, unmatched, normalisation, parser_trace}      extracted input
    context      {carried, added, combined}                                follow-ups
    sources      the Task 4.7 source cards
    graph        api/graph.py, for the D3 attack graph (Task 4.17)
    audit        {kind, result_hash, kb_fingerprint, rule_path, rules_fired, trace,
                  route, timings_ms, versions}

Left out (still in the stored run): the formatter's per-sentence checks and raw
model output, the checker's fact values, the engine's text copy of the trace,
and the parser's raw model outputs.
"""
from collections import Counter
from typing import Any, Dict, List, Optional

from api.graph import build_graph, tactic_label
from api.sources import build_sources

VIEW_VERSION = "view-1.0"


def _answer(explanation: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not explanation:
        return None
    rules_of = {f.get("id"): list(f.get("rules") or []) for f in explanation.get("facts") or []}
    sentences = []
    for s in explanation.get("sentences") or []:
        rules: List[str] = []
        for fid in s.get("facts") or []:
            rules += [r for r in rules_of.get(fid, []) if r not in rules]
        sentences.append({"text": s.get("text"), "facts": list(s.get("facts") or []),
                          "rules": rules, "source": s.get("source")})
    return {"text": explanation.get("text"), "source": explanation.get("source"),
            "error": explanation.get("error"), "sentences": sentences,
            "metrics": explanation.get("metrics") or {}}


def _facts(explanation: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [{"id": f.get("id"), "kind": f.get("kind"), "finding": f.get("finding"),
             "required": f.get("required"),
             "rules": list(f.get("rules") or [])}
            for f in (explanation or {}).get("facts") or []]


def _forward_sections(result: Dict[str, Any]) -> Dict[str, Any]:
    mitigations = result.get("mitigations") or {}
    owasp, mitre = mitigations.get("owasp") or {}, mitigations.get("mitre") or {}
    cves = result.get("related_cves") or {}
    severity = result.get("severity") or {}
    findings = []
    for v in result.get("vulnerabilities") or []:
        c = cves.get(v["id"]) or {}
        findings.append({
            "id": v["id"], "name": v.get("name"), "severity": v.get("severity"),
            "score": v.get("score"), "confidence": v.get("confidence"),
            "detected_by": list(v.get("detected_by") or []),
            "matched_indicators": list(v.get("matched_indicators") or []),
            "mitigations": list(owasp.get(v["id"]) or []),
            "cves": {"total": c.get("total", 0), "shown": c.get("shown", 0),
                     "items": list(c.get("cves") or [])}})
    techniques = [{"id": t["id"], "name": t.get("name"), "exploits": list(t.get("exploits") or []),
                   "tactics": list(t.get("tactics") or []),
                   "mitigations": list(mitre.get(t["id"]) or [])}
                  for t in result.get("techniques") or []]
    chains = [{"vulnerability": ch.get("vulnerability"), "name": ch.get("name"),
               "steps": [{"tactic": s.get("tactic"), "tactic_name": tactic_label(s.get("tactic", "")),
                          "techniques": list(s.get("techniques") or [])}
                         for s in ch.get("steps") or []]}
              for ch in result.get("attack_chains") or []]
    return {"severity": {"level": severity.get("level"), "score": severity.get("composite_score"),
                         "method": severity.get("method")} if severity else None,
            "findings": findings, "techniques": techniques, "attack_chains": chains}


def _verdict(proof: Dict[str, Any]) -> Dict[str, Any]:
    return {"goal": proof.get("goal"), "type": proof.get("type"), "name": proof.get("name"),
            "proven": bool(proof.get("proven")), "proved_by": list(proof.get("proved_by") or []),
            "closest": proof.get("closest"), "reason": proof.get("reason"),
            "rules": [{"rule_id": r.get("rule_id"), "satisfied": r.get("satisfied"),
                       "progress": r.get("progress"), "missing": list(r.get("missing") or [])}
                      for r in proof.get("rules") or []],
            "supported_by": [{"goal": c.get("goal"), "type": c.get("type"), "name": c.get("name"),
                              "proven": bool(c.get("proven"))}
                             for c in proof.get("supported_by") or []]}


def _parameters(response: Dict[str, Any], engine: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    parsed = response.get("parsed") or {}
    result = engine.get("result") or {}
    kind = engine.get("kind")
    if not parsed and not engine:
        return None
    if kind == "forward":
        inp = result.get("input") or {}
        indicators, unmatched = inp.get("indicators"), inp.get("unmatched")
        normalisation = inp.get("normalisation") or []
    else:
        indicators = result.get("input") if kind == "backward" else parsed.get("indicators")
        unmatched, normalisation = engine.get("unmatched"), []
    return {"indicators": list(indicators or []), "unmatched": list(unmatched or []),
            "normalisation": list(normalisation),
            "parser_trace": [{k: t.get(k) for k in ("raw", "action", "output", "note")}
                             for t in parsed.get("trace") or [] if isinstance(t, dict)]}


def _audit(response: Dict[str, Any], engine: Dict[str, Any]) -> Dict[str, Any]:
    result = engine.get("result") or {}
    kind = engine.get("kind")
    fired = result.get("rules_fired") or []
    return {"kind": kind, "result_hash": engine.get("result_hash"),
            "kb_fingerprint": result.get("kb_fingerprint"),
            "rule_path": result.get("rule_path") if kind == "forward" else None,
            "rules_fired": dict(Counter(fired)) if kind == "forward" else {},
            "trace": list(result.get("trace") or []) if kind in ("forward", "backward") else [],
            "goal_resolution": engine.get("goal_resolution"),
            "route": list(response.get("route") or []),
            "timings_ms": dict(response.get("timings_ms") or {}),
            "versions": dict(response.get("versions") or {})}


def build_view(response: Optional[Dict[str, Any]], run_id: Optional[str] = None
               ) -> Optional[Dict[str, Any]]:
    if not response:
        return None
    engine = response.get("engine") or {}
    kind = engine.get("kind")
    result = engine.get("result") or {}
    explanation = response.get("explanation") or {}

    view: Dict[str, Any] = {
        "view_version": VIEW_VERSION, "run_id": run_id,
        "status": response.get("status"), "intent": response.get("intent"),
        "mode": response.get("mode"), "query": response.get("query"),
        "message": response.get("message"), "goal": response.get("goal"),
        "topic": response.get("topic"),
        "answer": _answer(explanation), "facts": _facts(explanation),
        "severity": None, "findings": [], "techniques": [], "attack_chains": [],
        "verdict": None, "lookup": None,
        "parameters": _parameters(response, engine),
        "context": response.get("context"),
        "sources": build_sources(response),
        "graph": build_graph(engine),
        "audit": _audit(response, engine) if engine else None,
    }
    if kind == "forward":
        view.update(_forward_sections(result))
    elif kind == "backward":
        view["verdict"] = _verdict(result)
    elif kind == "lookup":
        view["lookup"] = {k: result.get(k) for k in ("resolved", "aspects", "overview", "data")}
    return view
