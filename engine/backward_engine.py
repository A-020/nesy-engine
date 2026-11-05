"""Task 2.6: Backward chaining (goal-driven reasoning).

Forward chaining asks:  "Given these indicators, what is wrong?"
Backward chaining asks: "Is this goal true, and what proves it?"

A goal can be at any level of the chain. The engine works DOWN the
graph until it reaches indicators, which are the base facts:

  Tactic        <- PART_OF_TACTIC <-  Technique      (OR over techniques)
  Technique     <- EXPLOITS       <-  Vulnerability  (OR over categories)
  Vulnerability <- CONCLUDES      <-  Rule           (OR over rules)
  Rule          <- REQUIRES       <-  Indicators     (AND over conditions)

Every alternative is evaluated (no short cut), in the same fixed order
as forward chaining, so the proof tree is complete and deterministic.
"""
from typing import Dict, Iterable, List, Optional

from engine.forward_engine import kill_chain_key


class BackwardEngine:
    def __init__(self, kb, indicators: Iterable[str]):
        self.kb = kb
        self.facts = set(indicators)
        self.trace: List[dict] = []
        self._memo: Dict[str, dict] = {}

        # Reverse indexes: from a goal down to what supports it.
        self.rules_for: Dict[str, list] = {}
        for rule in kb.detection_rules:                  # already in firing order
            self.rules_for.setdefault(rule.concludes, []).append(rule)

        self.categories_for: Dict[str, list] = {}
        for category, techniques in kb.exploits.items():
            for t in techniques:
                self.categories_for.setdefault(t, []).append(category)

        self.techniques_for: Dict[str, list] = {}
        for technique, tactics in kb.tactics.items():
            for ta in tactics:
                self.techniques_for.setdefault(_slug(ta), []).append(technique)

    # ------------------------------------------------------------------
    def goal_type(self, goal: str) -> Optional[str]:
        if goal in self.kb.categories:
            return "vulnerability"
        if goal in self.kb.techniques:
            return "technique"
        if _slug(goal) in self.techniques_for:
            return "tactic"
        return None

    def prove(self, goal: str) -> dict:
        goal = normalise_goal(goal)
        kind = self.goal_type(goal)
        if kind == "vulnerability":
            return self.prove_vulnerability(goal)
        if kind == "technique":
            return self.prove_technique(goal)
        if kind == "tactic":
            return self.prove_tactic(_slug(goal))
        return {"goal": goal, "type": "unknown", "proven": False,
                "reason": "Goal is not a category, technique or tactic in the KB"}

    # ---------------- Rule level: AND over conditions ----------------
    def check_rule(self, rule) -> dict:
        conditions = [{"indicator": i, "satisfied": i in self.facts} for i in rule.requires]
        met = sum(c["satisfied"] for c in conditions)
        node = {
            "rule_id": rule.rule_id,
            "satisfied": met == len(conditions),
            "progress": f"{met}/{len(conditions)}",
            "conditions": conditions,
            "missing": [c["indicator"] for c in conditions if not c["satisfied"]],
        }
        self._log(rule.rule_id, "REQUIRES", rule.requires,
                  "SATISFIED" if node["satisfied"] else f"NOT SATISFIED ({node['progress']})")
        return node

    # ---------------- Vulnerability level: OR over rules ----------------
    def prove_vulnerability(self, v: str) -> dict:
        if v in self._memo:
            return self._memo[v]
        self._log(f"GOAL {v}", "CONCLUDES", [], "searching rules")
        rules = [self.check_rule(r) for r in self.rules_for.get(v, [])]
        proven = any(r["satisfied"] for r in rules)
        node = {
            "goal": v,
            "type": "vulnerability",
            "name": self.kb.categories[v]["name"],
            "proven": proven,
            "proved_by": [r["rule_id"] for r in rules if r["satisfied"]],
            "rules": rules,
            "closest": None if proven else _closest(rules),
        }
        self._log(f"GOAL {v}", "CONCLUDES", node["proved_by"], "PROVEN" if proven else "NOT PROVEN")
        self._memo[v] = node
        return node

    # ---------------- Technique level: OR over categories ----------------
    def prove_technique(self, t: str) -> dict:
        if t in self._memo:
            return self._memo[t]
        self._log(f"GOAL {t}", "EXPLOITS", [], "searching vulnerabilities")
        children = [self.prove_vulnerability(v) for v in sorted(self.categories_for.get(t, []))]
        proven = any(c["proven"] for c in children)
        node = {
            "goal": t,
            "type": "technique",
            "name": self.kb.techniques.get(t, {}).get("name", t),
            "proven": proven,
            "proved_by": [c["goal"] for c in children if c["proven"]],
            "supported_by": children,
        }
        self._log(f"GOAL {t}", "EXPLOITS", node["proved_by"], "PROVEN" if proven else "NOT PROVEN")
        self._memo[t] = node
        return node

    # ---------------- Tactic level: OR over techniques ----------------
    def prove_tactic(self, ta: str) -> dict:
        self._log(f"GOAL {ta}", "PART_OF_TACTIC", [], "searching techniques")
        children = [self.prove_technique(t) for t in sorted(self.techniques_for.get(ta, []))]
        proven = any(c["proven"] for c in children)
        node = {
            "goal": ta,
            "type": "tactic",
            "proven": proven,
            "proved_by": [c["goal"] for c in children if c["proven"]],
            "supported_by": children,
        }
        self._log(f"GOAL {ta}", "PART_OF_TACTIC", node["proved_by"], "PROVEN" if proven else "NOT PROVEN")
        return node

    def _log(self, rule_id, via, items, outcome):
        self.trace.append({"step": len(self.trace) + 1, "rule_id": rule_id,
                           "via": via, "items": list(items), "outcome": outcome})


# ----------------------------------------------------------------------
def prove(kb, goal: str, indicators: Iterable[str]) -> dict:
    """Prove one goal against canonical indicators. Returns the proof tree."""
    engine = BackwardEngine(kb, indicators)
    result = engine.prove(goal)
    result["input"] = sorted(engine.facts)
    result["trace"] = engine.trace
    return result


def normalise_goal(goal: str) -> str:
    """Accept 'A03', 'A03:2021' or ' a03 ' for categories; keep others as given."""
    goal = goal.strip()
    head = goal.split(":")[0]
    if len(head) == 3 and head[0] in "aA" and head[1:].isdigit():
        return head.upper()
    if goal[:1] in "tT" and goal[1:2].isdigit():
        return goal.upper()
    return goal


def _slug(tactic: str) -> str:
    return tactic.strip().lower().replace(" ", "-")


def _closest(rules: List[dict]) -> Optional[dict]:
    """What is missing to prove the goal.

    If some rule is partly met, return that rule (highest share met, then
    fewest missing, then firing order).
    If NO rule has any evidence, there is no meaningful 'closest' rule.
    Return every single indicator that would prove the goal on its own.
    """
    if not rules:
        return None
    if not any(c["satisfied"] for r in rules for c in r["conditions"]):
        any_of = sorted({r["conditions"][0]["indicator"] for r in rules if len(r["conditions"]) == 1})
        return {"no_evidence": True, "any_of": any_of}
    ranked = sorted(
        enumerate(rules),
        key=lambda pair: (
            -sum(c["satisfied"] for c in pair[1]["conditions"]) / len(pair[1]["conditions"]),
            len(pair[1]["missing"]),
            pair[0],
        ),
    )
    best = ranked[0][1]
    return {"no_evidence": False, "rule_id": best["rule_id"],
            "progress": best["progress"], "missing": best["missing"]}


def explain_text(node: dict, indent: int = 0, shown: Optional[set] = None) -> str:
    """Readable proof tree for the console and for the report.
    A subtree is printed in full only the first time it appears."""
    shown = set() if shown is None else shown
    pad = "    " * indent
    mark = "PROVEN" if node.get("proven") else "NOT PROVEN"
    name = f" {node['name']}" if node.get("name") and node["name"] != node["goal"] else ""
    head = f"{pad}{node['goal']}{name}  [{mark}]"

    if node.get("type") in ("vulnerability", "technique"):
        if node["goal"] in shown:
            return f"{head}  (see {node['goal']} above)"
        shown.add(node["goal"])
    lines = [head]

    if node.get("type") == "vulnerability":
        for r in node["rules"]:
            conds = ", ".join(f"{c['indicator']} {'OK' if c['satisfied'] else 'MISSING'}"
                              for c in r["conditions"])
            lines.append(f"{pad}    [{r['rule_id']}] {r['progress']}  {conds}")
        c = node["closest"]
        if c and c["no_evidence"]:
            lines.append(f"{pad}    No evidence found. Any one of these would prove "
                         f"{node['goal']}: {', '.join(c['any_of'])}")
        elif c:
            lines.append(f"{pad}    Closest: [{c['rule_id']}] {c['progress']}, "
                         f"still needs {', '.join(c['missing'])}")
    elif node.get("type") in ("technique", "tactic"):
        children = node["supported_by"]
        if node["type"] == "tactic":
            children = [c for c in children if c["proven"]] or children[:3]
        for child in children:
            lines.append(explain_text(child, indent + 1, shown))
    elif node.get("type") == "unknown":
        lines.append(f"{pad}    {node['reason']}")
    return "\n".join(lines)
