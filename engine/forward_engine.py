"""Task 2.5: Forward chaining inference engine (Experta).

Reasoning order, controlled by salience:

  Level 1  DETECTION     Indicator      -> Vulnerability   (66 KB rules)
  Level 2  CHAIN-TECH    Vulnerability  -> Technique       (EXPLOITS)
  Level 3  CHAIN-TACTIC  Technique      -> Tactic          (PART_OF_TACTIC)
  Level 4  MIT-OWASP     Vulnerability  -> Mitigation      (MITIGATED_BY)
           MIT-MITRE     Technique      -> Mitigation      (MITIGATES)
           SEV-AGG       all Vulnerabilities -> Severity   (fires last)

Determinism (conflict resolution):
  1. Every detection rule gets a UNIQUE salience from its position in
     the sorted rule list.
  2. When one chaining rule has several activations (e.g. CHAIN-TECH for
     A03 and A07), LexicalStrategy fires them in alphabetical order of
     the matched facts. Fact creation time is never used.
So the firing order depends only on the input and the KB.
"""
import hashlib
import json
from typing import Dict, Iterable, List

from experta import MATCH, NOT, KnowledgeEngine, Rule
from experta.strategies import DepthStrategy

from engine import explanation as ex
from engine.explanation import ExplanationLogger
from engine.facts import Goal, Indicator, Mitigation, Severity, Tactic, Technique, Vulnerability
from engine.cve_lookup import related_cves_for_all
from engine.severity import score_vulnerabilities

# Salience bands. Detection rules sit above every chaining rule.
DETECTION_TOP = 10_000
SAL_CHAIN_TECH = 500
SAL_CHAIN_TACTIC = 400
SAL_MIT_OWASP = 300
SAL_MIT_MITRE = 200
SAL_SEV_AGG = 0

# MITRE ATT&CK tactic order, so the attack chain reads like a real attack.
KILL_CHAIN = [
    "reconnaissance", "resource-development", "initial-access", "execution",
    "persistence", "privilege-escalation", "defense-evasion", "stealth",
    "defense-impairment", "credential-access", "discovery", "lateral-movement",
    "collection", "command-and-control", "exfiltration", "impact",
]


def kill_chain_key(tactic: str):
    """Known tactics in kill chain order. Unknown tactics go last, alphabetically.
    Accepts both 'initial-access' and 'Initial Access' styles."""
    slug = tactic.strip().lower().replace(" ", "-")
    return (KILL_CHAIN.index(slug), slug) if slug in KILL_CHAIN else (len(KILL_CHAIN), slug)


def _inverted(text: str) -> tuple:
    """A key that sorts strings in REVERSE alphabetical order.
    Experta fires the activation with the LARGEST key first, so reversing
    makes the alphabetically first fact fire first."""
    return tuple(-ord(ch) for ch in text) + (1,)


class LexicalStrategy(DepthStrategy):
    """Conflict resolution: highest salience first, then alphabetical order
    of the matched facts. Replaces Experta's default newest-fact-first order."""

    def get_key(self, activation):
        content = sorted(
            type(f).__name__ + ":" + json.dumps(
                {str(k): v for k, v in f.items() if not str(k).startswith("__")},
                sort_keys=True)
            for f in activation.facts
        )
        return (activation.rule.salience, _inverted("|".join(content)))


class BaseEngine(KnowledgeEngine):
    """Holds the fixed chaining rules. Detection rules are added by build_engine()."""

    __strategy__ = LexicalStrategy

    def __init__(self, kb):
        super().__init__()
        self.kb = kb
        self.log = ExplanationLogger()
        self.evidence: Dict[str, set] = {}       # vulnerability -> matched indicators
        self.detected_by: Dict[str, list] = {}   # vulnerability -> rule IDs
        self.exploits_edges: List[tuple] = []    # (vulnerability, technique)
        self.tactic_edges: List[tuple] = []      # (technique, tactic)
        self.owasp_mitigations: Dict[str, list] = {}
        self.mitre_mitigations: Dict[str, list] = {}
        self.severity: dict = {}

    # ---------------- Level 1: called by every detection rule ----------------
    def fire_detection(self, rule):
        self.evidence.setdefault(rule.concludes, set()).update(rule.requires)
        self.detected_by.setdefault(rule.concludes, []).append(rule.rule_id)
        self.declare(Vulnerability(id=rule.concludes))
        name = self.kb.categories[rule.concludes]["name"]
        self.log.record(rule.rule_id, "DETECTION", 1, rule.requires,
                        [f"Vulnerability {rule.concludes}"], "REQUIRES",
                        ex.detection_sentence(rule, name))

    # ---------------- Level 2 ----------------
    @Rule(Vulnerability(id=MATCH.v), salience=SAL_CHAIN_TECH)
    def chain_tech(self, v):
        techniques = self.kb.exploits.get(v, [])
        for t in techniques:
            self.exploits_edges.append((v, t))
            self.declare(Technique(id=t))
        self.log.record("CHAIN-TECH", "CHAINING", 2, [f"Vulnerability {v}"],
                        [f"Technique {t}" for t in techniques], "EXPLOITS",
                        ex.chain_tech_sentence(v, techniques))

    # ---------------- Level 3 ----------------
    @Rule(Technique(id=MATCH.t), salience=SAL_CHAIN_TACTIC)
    def chain_tactic(self, t):
        tactics = sorted(self.kb.tactics.get(t, []), key=kill_chain_key)
        for ta in tactics:
            self.tactic_edges.append((t, ta))
            self.declare(Tactic(name=ta))
        self.log.record("CHAIN-TACTIC", "CHAINING", 3, [f"Technique {t}"],
                        [f"Tactic {ta}" for ta in tactics], "PART_OF_TACTIC",
                        ex.chain_tactic_sentence(t, tactics))

    # ---------------- Level 4 ----------------
    @Rule(Vulnerability(id=MATCH.v), salience=SAL_MIT_OWASP)
    def mit_owasp(self, v):
        items = self.kb.owasp_mitigations.get(v, [])
        self.owasp_mitigations[v] = items
        for m in items:
            self.declare(Mitigation(source="OWASP", target=v, text=m))
        self.log.record("MIT-OWASP", "CHAINING", 4, [f"Vulnerability {v}"],
                        [f"{len(items)} OWASP mitigations"], "MITIGATED_BY",
                        ex.mitigation_sentence(v, len(items), "OWASP"))

    @Rule(Technique(id=MATCH.t), salience=SAL_MIT_MITRE)
    def mit_mitre(self, t):
        items = self.kb.mitre_mitigations.get(t, [])
        self.mitre_mitigations[t] = items
        for m in items:
            self.declare(Mitigation(source="MITRE", target=t, text=m["id"]))
        self.log.record("MIT-MITRE", "CHAINING", 4, [f"Technique {t}"],
                        [m["id"] for m in items], "MITIGATES",
                        ex.mitigation_sentence(t, len(items), "MITRE"))

    @Rule(Goal(stage="severity"), NOT(Severity()), salience=SAL_SEV_AGG)
    def sev_agg(self):
        # Formula documented in engine/severity.py (Task 2.8).
        sev = score_vulnerabilities(self.kb, self.detected_by)
        self.severity = sev
        self.declare(Severity(level=sev["level"]))
        per = sev["per_vulnerability"]
        self.log.record("SEV-AGG", "CHAINING", 4,
                        [f"{v}={d['score']} (confidence {d['confidence']})" for v, d in per.items()]
                        or ["no vulnerabilities"],
                        [f"Severity {sev['level']} ({sev['composite_score']})"],
                        "OWASPCategory.cvss_range", ex.severity_sentence(sev))


def _make_detection_rule(rule, salience):
    """Turn one KB DetectionRule into an Experta Rule (all conditions ANDed)."""
    conditions = [Indicator(text=text) for text in rule.requires]

    def action(self):
        self.fire_detection(rule)

    return Rule(*conditions, salience=salience)(action)


def build_engine(kb) -> BaseEngine:
    """Create an engine class with one Experta rule per KB detection rule."""
    attrs = {}
    # kb.detection_rules is already sorted (salience desc, rule_id asc).
    for position, rule in enumerate(kb.detection_rules):
        name = "detect_" + rule.rule_id.replace("-", "_")
        attrs[name] = _make_detection_rule(rule, DETECTION_TOP - position)
    engine_class = type("NeSyEngine", (BaseEngine,), attrs)
    return engine_class(kb)


def infer(kb, indicators: Iterable[str], unmatched: Iterable[str] = ()) -> dict:
    """Run forward chaining on canonical indicators and return the result."""
    indicators = sorted(set(indicators))
    engine = build_engine(kb)
    engine.reset()
    for text in indicators:
        engine.declare(Indicator(text=text))
    engine.declare(Goal(stage="severity"))
    engine.run()
    return _build_result(engine, indicators, sorted(unmatched))


def _build_result(engine, indicators, unmatched) -> dict:
    kb = engine.kb
    scores = engine.severity.get("per_vulnerability", {})
    # Highest score first, then category ID.
    vulns = sorted(engine.evidence, key=lambda v: (-scores[v]["score"], v))

    vulnerabilities = [{
        "id": v,
        "name": kb.categories[v]["name"],
        "severity": scores[v]["label"],
        "score": scores[v]["score"],
        "confidence": scores[v]["confidence"],
        "detected_by": engine.detected_by[v],
        "matched_indicators": sorted(engine.evidence[v]),
    } for v in vulns]

    techniques = {}
    for v, t in engine.exploits_edges:
        entry = techniques.setdefault(t, {
            "id": t, "name": kb.techniques.get(t, {}).get("name", t),
            "exploits": [], "tactics": sorted(kb.tactics.get(t, []), key=kill_chain_key),
        })
        if v not in entry["exploits"]:
            entry["exploits"].append(v)

    result = {
        "input": {"indicators": indicators, "unmatched": unmatched},
        "vulnerabilities": vulnerabilities,
        "techniques": [techniques[t] for t in sorted(techniques)],
        "attack_chains": build_attack_chains(engine, vulns),
        "mitigations": {
            "owasp": {v: engine.owasp_mitigations.get(v, []) for v in vulns},
            "mitre": {t: engine.mitre_mitigations.get(t, []) for t in sorted(techniques)},
        },
        "severity": engine.severity,
        # Supporting evidence from stored CVEs. Not used by any rule.
        "related_cves": related_cves_for_all(kb, vulns),
        "rule_path": engine.log.rule_path(),
        "rules_fired": engine.log.rules_fired(),
        "trace": engine.log.to_list(),
        "explanation": engine.log.narrative(),
        "kb_fingerprint": kb.fingerprint(),
    }
    result["result_hash"] = result_hash(result)
    return result


def build_attack_chains(engine, vulns) -> List[dict]:
    """One attack chain per vulnerability, built only from its own techniques.

    Each chain is a list of steps in kill chain order:
        {"tactic": "initial-access", "techniques": ["T1190"]}
    """
    tactics_of = {}
    for t, ta in engine.tactic_edges:
        tactics_of.setdefault(t, set()).add(ta)

    chains = []
    for v in vulns:
        steps: Dict[str, set] = {}
        for edge_v, t in engine.exploits_edges:
            if edge_v != v:
                continue
            for ta in tactics_of.get(t, ()):
                steps.setdefault(ta, set()).add(t)
        chains.append({
            "vulnerability": v,
            "name": engine.kb.categories[v]["name"],
            "steps": [{"tactic": ta, "techniques": sorted(steps[ta])}
                      for ta in sorted(steps, key=kill_chain_key)],
        })
    return chains


def result_hash(result: dict) -> str:
    """SHA-256 of the result. Identical reasoning gives an identical hash."""
    body = {k: v for k, v in result.items() if k != "result_hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()
