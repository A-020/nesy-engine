"""Answer view, part 2: the attack graph for the D3 view (Task 4.17).

    build_graph(engine) -> {"kind", "layers", "nodes", "edges", "root"} or None

Built ONLY from the engine payload (engine.result). No model output is used,
and no link is added that the engine did not produce.

Node: {"id", "kind", "ref", "label", "layer", "order"} + "status", "url", "severity",
      "score", "progress" when they have a value (keys with no value are left out)
    id      unique in the graph, for example "vuln:A03" or "tac:initial-access"
    kind    indicator | rule | weakness | vulnerability | technique | tactic
    ref     the KB ID (A03, A03-R4, T1190, initial-access, CWE-89, or the indicator text)
    layer   index into "layers", for the layered layout (left to right)
    order   position inside the layer (tactics follow the engine's kill chain)
    status  forward: matched | unused | fired | detected
            backward: present | missing | satisfied | unsatisfied | proven | not_proven
            lookup: None
    vulnerability nodes also carry severity and score (forward only).

Edge: {"source", "target", "relation"} (+ "chain" for "next")
    triggers        indicator -> rule          the rule needs this indicator
    detects         rule -> vulnerability      the rule concludes this category
    exploited_by    vulnerability -> technique the technique exploits the category
    serves          technique -> tactic        the technique belongs to the tactic
    next            tactic -> tactic           next step of the attack chain of "chain"
    subtechnique_of technique -> technique     (describe of a sub-technique)
    maps_to         weakness -> vulnerability  (describe of a CWE)
    leads_to        vulnerability -> tactic    the KB links them, technique not stated (describe)

Forward (assess): indicator -> rule -> vulnerability -> technique -> tactic,
    and "next" edges along each attack chain.
Backward (verify): the proof tree, from the goal down to the indicators that
    are present or missing.
Lookup (describe): the KB entry and its direct links.
"""
import re
from typing import Any, Dict, List, Optional

from api.sources import TACTICS, classify, official_url

try:                                        # single source of truth for tactic order
    from engine.forward_engine import KILL_CHAIN
except Exception:                           # noqa: BLE001  (engine not importable)
    KILL_CHAIN = list(TACTICS)

FORWARD_LAYERS = ["indicator", "rule", "vulnerability", "technique", "tactic"]
LOOKUP_LAYERS = ["weakness", "vulnerability", "technique", "tactic"]
PREFIX = {"indicator": "ind", "rule": "rule", "weakness": "cwe", "vulnerability": "vuln",
          "technique": "tech", "tactic": "tac"}
_CONCLUDED = re.compile(r"^Vulnerability\s+(A\d{2})$")


def tactic_order(slug: str) -> int:
    s = slug.strip().lower().replace(" ", "-")
    return KILL_CHAIN.index(s) if s in KILL_CHAIN else len(KILL_CHAIN)


def tactic_label(slug: str) -> str:
    return TACTICS[slug][1] if slug in TACTICS else slug.replace("-", " ").title()


def _url(ref: str) -> Optional[str]:
    found = classify(ref)
    return official_url(*found) if found else None


class _Graph:
    def __init__(self, kind: str, layers: List[str]):
        self.kind, self.layers = kind, layers
        self.nodes: Dict[str, Dict[str, Any]] = {}
        self.edges: List[Dict[str, Any]] = []
        self._edge_keys = set()

    def node(self, kind: str, ref: str, label: Optional[str] = None, status: Optional[str] = None,
             order: Optional[int] = None, **extra) -> str:
        nid = f"{PREFIX[kind]}:{ref}"
        node = self.nodes.get(nid)
        if node is None:
            node = self.nodes[nid] = {
                "id": nid, "kind": kind, "ref": ref, "label": label or ref,
                "layer": self.layers.index(kind),
                "order": order if order is not None else len(self.nodes),
                "status": status, "url": None if kind in ("indicator", "rule") else _url(ref)}
        else:
            if label and node["label"] == ref:
                node["label"] = label
            if status and node["status"] in (None, "unused"):
                node["status"] = status
        node.update({k: v for k, v in extra.items() if v is not None})
        return nid

    def edge(self, source: str, target: str, relation: str, **extra) -> None:
        key = (source, target, relation, tuple(sorted(extra.items())))
        if key not in self._edge_keys:
            self._edge_keys.add(key)
            self.edges.append({"source": source, "target": target, "relation": relation, **extra})

    def done(self, root: Optional[str] = None) -> Dict[str, Any]:
        nodes = sorted(({k: v for k, v in n.items() if v is not None} for n in self.nodes.values()),
                       key=lambda n: (n["layer"], n["order"], n["ref"]))
        for layer in range(len(self.layers)):          # dense 0..n-1 order inside each layer
            for i, n in enumerate(x for x in nodes if x["layer"] == layer):
                n["order"] = i
        return {"kind": self.kind, "layers": self.layers, "nodes": nodes,
                "edges": self.edges, "root": root}


# ---------------------------------------------------------------- forward (assess)

def _forward(result: Dict[str, Any]) -> Dict[str, Any]:
    g = _Graph("forward", FORWARD_LAYERS)
    vulns = result.get("vulnerabilities") or []
    matched = {i for v in vulns for i in v.get("matched_indicators") or []}
    for ind in sorted((result.get("input") or {}).get("indicators") or []):
        g.node("indicator", ind, status="matched" if ind in matched else "unused")

    for i, v in enumerate(vulns):
        g.node("vulnerability", v["id"], v.get("name"), status="detected", order=i,
               severity=v.get("severity"), score=v.get("score"))

    # indicator -> rule -> vulnerability, exactly as the trace records each detection.
    detections = [s for s in result.get("trace") or [] if s.get("rule_type") == "DETECTION"]
    for step in detections:
        rid = g.node("rule", step["rule_id"], status="fired", order=step.get("step"))
        for cond in step.get("conditions") or []:
            g.edge(g.node("indicator", cond, status="matched"), rid, "triggers")
        for concl in step.get("concluded") or []:
            m = _CONCLUDED.match(concl)
            if m:
                g.edge(rid, f"vuln:{m.group(1)}", "detects")
    if not detections:                                 # older results without a trace
        for v in vulns:
            for rule in v.get("detected_by") or []:
                rid = g.node("rule", rule, status="fired")
                g.edge(rid, f"vuln:{v['id']}", "detects")
                for ind in v.get("matched_indicators") or []:
                    g.edge(g.node("indicator", ind, status="matched"), rid, "triggers")

    detected = {v["id"] for v in vulns}
    for t in result.get("techniques") or []:
        tid = g.node("technique", t["id"], t.get("name"))
        for cat in t.get("exploits") or []:
            if cat in detected:
                g.edge(f"vuln:{cat}", tid, "exploited_by")
        for ta in t.get("tactics") or []:
            g.edge(tid, g.node("tactic", ta, tactic_label(ta), order=tactic_order(ta)), "serves")

    for chain in result.get("attack_chains") or []:
        steps = [s.get("tactic") for s in chain.get("steps") or [] if s.get("tactic")]
        for ta in steps:
            g.node("tactic", ta, tactic_label(ta), order=tactic_order(ta))
        for a, b in zip(steps, steps[1:]):
            g.edge(f"tac:{a}", f"tac:{b}", "next", chain=chain.get("vulnerability"))
    return g.done()


# ---------------------------------------------------------------- backward (verify)

def _backward(proof: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if proof.get("type") not in ("vulnerability", "technique", "tactic"):
        return None
    g = _Graph("backward", FORWARD_LAYERS)

    def status(node):
        return "proven" if node.get("proven") else "not_proven"

    def walk(node: Dict[str, Any]) -> str:
        kind, goal = node.get("type"), node.get("goal")
        if kind == "vulnerability":
            nid = g.node("vulnerability", goal, node.get("name"), status=status(node))
            for r in node.get("rules") or []:
                rid = g.node("rule", r["rule_id"], status="satisfied" if r.get("satisfied")
                             else "unsatisfied", progress=r.get("progress"))
                g.edge(rid, nid, "detects")
                for c in r.get("conditions") or []:
                    iid = g.node("indicator", c["indicator"],
                                 status="present" if c.get("satisfied") else "missing")
                    g.edge(iid, rid, "triggers")
            return nid
        if kind == "technique":
            nid = g.node("technique", goal, node.get("name"), status=status(node))
            for child in node.get("supported_by") or []:
                g.edge(walk(child), nid, "exploited_by")
            return nid
        nid = g.node("tactic", goal, tactic_label(goal), status=status(node),
                     order=tactic_order(goal))
        for child in node.get("supported_by") or []:
            g.edge(walk(child), nid, "serves")
        return nid

    root = walk(proof)
    return g.done(root)


# ---------------------------------------------------------------- lookup (describe)

def _lookup(result: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    data = result.get("data") or {}
    g = _Graph("lookup", LOOKUP_LAYERS)
    root = None
    cat = data.get("category")
    if cat:
        root = vid = g.node("vulnerability", cat["id"], cat.get("name"))
        if data.get("cwe"):
            cwe = data["cwe"]
            root = g.node("weakness", cwe["id"], cwe.get("name") or cwe["id"])
            for c in cwe.get("categories") or []:
                g.edge(root, g.node("vulnerability", c), "maps_to")
        for t in cat.get("techniques") or []:
            g.edge(vid, g.node("technique", t["id"], t.get("name")), "exploited_by")
        for ta in cat.get("tactics") or []:
            g.edge(vid, g.node("tactic", ta, tactic_label(ta), order=tactic_order(ta)), "leads_to")
    elif data.get("technique"):
        t = data["technique"]
        root = g.node("technique", t["id"], t.get("name"))
        if t.get("parent"):
            g.edge(root, g.node("technique", t["parent"]["id"], t["parent"].get("name")),
                   "subtechnique_of")
        for ta in t.get("tactics") or []:
            g.edge(root, g.node("tactic", ta, tactic_label(ta), order=tactic_order(ta)), "serves")
        for c in t.get("categories") or []:
            g.edge(g.node("vulnerability", c["id"], c.get("name")), root, "exploited_by")
    elif data.get("tactic"):
        ta = data["tactic"]
        root = g.node("tactic", ta["id"], tactic_label(ta["id"]), order=tactic_order(ta["id"]))
        for t in ta.get("techniques") or []:
            g.edge(g.node("technique", t["id"], t.get("name")), root, "serves")
        for c in ta.get("categories") or []:
            g.edge(g.node("vulnerability", c["id"], c.get("name")), root, "leads_to")
    if not g.nodes:
        return None
    return g.done(root)


def build_graph(engine: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The graph for one engine payload, or None (no engine run, or nothing to draw)."""
    if not engine or not isinstance(engine.get("result"), dict):
        return None
    kind, result = engine.get("kind"), engine["result"]
    if kind == "forward":
        return _forward(result) if result.get("vulnerabilities") or \
            (result.get("input") or {}).get("indicators") else None
    if kind == "backward":
        return _backward(result)
    if kind == "lookup":
        return _lookup(result)
    return None
