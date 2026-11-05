"""Task 2.7: Explanation logger (audit trail).

Every rule firing is stored as one TraceStep with:
  - the rule ID and its reasoning level (1 to 4)
  - the facts that matched and the facts that were concluded
  - the KB relationship used
  - a plain-English sentence built from a fixed template

The sentence comes from a template, not from an LLM. So the explanation
is deterministic and always matches the actual reasoning.
No timestamps are stored, so identical runs give identical traces.
"""
from dataclasses import asdict, dataclass
from typing import List

LEVEL_NAMES = {
    1: "Detection",
    2: "Technique chaining",
    3: "Tactic chaining",
    4: "Mitigation and severity",
}


@dataclass(frozen=True)
class TraceStep:
    step: int
    level: int
    rule_id: str
    rule_type: str       # DETECTION or CHAINING
    conditions: tuple    # facts that matched
    concluded: tuple     # facts that were asserted
    via: str             # KB relationship used
    explanation: str     # plain-English sentence


class ExplanationLogger:
    def __init__(self):
        self.steps: List[TraceStep] = []

    def record(self, rule_id, rule_type, level, conditions, concluded, via, explanation):
        self.steps.append(TraceStep(
            step=len(self.steps) + 1,
            level=level,
            rule_id=rule_id,
            rule_type=rule_type,
            conditions=tuple(conditions),
            concluded=tuple(concluded),
            via=via,
            explanation=explanation,
        ))

    def rules_fired(self) -> List[str]:
        return [s.rule_id for s in self.steps]

    def rule_path(self) -> str:
        """Detection rules in firing order, as in report Section 4.2."""
        return " -> ".join(f"[{s.rule_id}]" for s in self.steps if s.rule_type == "DETECTION")

    def to_list(self) -> List[dict]:
        return [
            {**asdict(s), "conditions": list(s.conditions), "concluded": list(s.concluded)}
            for s in self.steps
        ]

    def narrative(self) -> str:
        """The audit trail as numbered sentences, grouped by reasoning level."""
        lines, current = [], None
        for s in self.steps:
            if s.level != current:
                current = s.level
                lines.append(f"\nLevel {s.level}: {LEVEL_NAMES[s.level]}")
            lines.append(f"  {s.step:>3}. [{s.rule_id}] {s.explanation}")
        return "\n".join(lines).lstrip("\n")


# ----------------------------------------------------------------------
# Sentence templates
# ----------------------------------------------------------------------
def quote_list(items) -> str:
    items = [f"'{i}'" for i in items]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def detection_sentence(rule, category_name):
    verb = "was" if len(rule.requires) == 1 else "were"
    kind = "combined rule" if len(rule.requires) > 1 else "rule"
    return (f"The {kind} fired because {quote_list(rule.requires)} {verb} observed. "
            f"{category_name} ({rule.concludes}) is confirmed.")


def chain_tech_sentence(v, techniques):
    if not techniques:
        return f"{v} has no linked MITRE technique in the KB."
    return f"{v} can be exploited by {len(techniques)} MITRE technique(s): {', '.join(techniques)}."


def chain_tactic_sentence(t, tactics):
    if not tactics:
        return f"{t} has no linked tactic in the KB."
    return f"{t} supports the tactic(s): {', '.join(tactics)}."


def mitigation_sentence(target, count, source):
    return f"{count} {source} mitigation(s) retrieved for {target}."


def severity_sentence(sev):
    if not sev["per_vulnerability"]:
        return "No vulnerability was confirmed, so the severity is NONE."
    parts = ", ".join(f"{v}={d['score']} (midpoint of {d['range']})"
                      for v, d in sev["per_vulnerability"].items())
    return (f"Scores {parts}. The composite score is the highest score, "
            f"{sev['composite_score']}, which is {sev['level']} on the CVSS v3.1 scale.")
