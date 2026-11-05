"""Task 3.9: backward-chaining proof -> numbered facts for the cited formatter.

A `verify` query asks whether ONE goal holds: an OWASP category (A03), a
MITRE technique (T1190) or a tactic (initial-access). The engine's prove()
returns a proof tree. This module turns it into fact units, so a verify
answer goes through the same cited formatter, checks and repair as an
assess answer.

Fact kinds (all required unless stated):
    verdict         the goal is proven or not proven (polarity is checked)
    evidence_given  the recognised indicators the proof used
    rule_met        a detection rule that fired (vulnerability goal)
    missing         what would still be needed (closest rule, or any-of list)
    via             a supporting vulnerability or technique (technique/tactic goal)
    unknown         the goal does not exist in the knowledge base
    unmatched       user phrases the KB did not recognise
"""
from typing import Dict, List

from language.facts import Fact

MAX_LISTED = 5      # candidates listed for an unproven technique or tactic


def _tactic_name(goal: str) -> str:
    return goal.replace("-", " ").title()


def build_verify_facts(proof: dict, unmatched: List[str] = ()) -> List[Fact]:
    facts: List[Fact] = []
    goal = proof["goal"]
    kind = proof.get("type", "unknown")
    name = proof.get("name") or (_tactic_name(goal) if kind == "tactic" else goal)
    evidence = list(proof.get("input", []))

    def add(fkind, text, sentence, required=True, rules=(), **values: List[str]):
        facts.append(Fact(
            id=f"F{len(facts) + 1}", kind=fkind, finding=goal, text=text, sentence=sentence,
            required=required, rules=list(rules),
            values={k: sorted(set(v)) for k, v in values.items()}))

    goal_values: Dict[str, List[str]] = {"goals": [goal], "phrases": [name]}
    if kind == "vulnerability":
        goal_values["ids"] = [goal]
    elif kind == "technique":
        goal_values["techniques"] = [goal]
    label = f"{name} ({goal})" if name != goal else goal

    if kind == "unknown":
        add("unknown", f"{goal} is not an OWASP category, technique or tactic in the knowledge base",
            f"'{goal}' is not an OWASP category, MITRE technique or tactic in the knowledge base.",
            goals=[goal], phrases=[goal])
        return facts

    proven = bool(proof.get("proven"))
    add("verdict",
        f"{label} is {'PROVEN' if proven else 'NOT PROVEN'} from the given evidence",
        f"{label} is {'proven' if proven else 'not proven'} from the given evidence.",
        polarity=["proven" if proven else "not_proven"],
        evidence_words=" ".join(evidence).split(), terms=name.split(), **goal_values)

    if evidence:
        ev = ", ".join(evidence)
        add("evidence_given", f"Evidence given: {ev}", f"The evidence given was: {ev}.",
            phrases=evidence, terms=" ".join(evidence).split())
    else:
        add("evidence_given", "No recognised evidence was given",
            "No recognised evidence was given.", phrases=["no recognised evidence"])

    if kind == "vulnerability":
        for r in proof.get("rules", []):
            if r.get("satisfied"):
                conds = ", ".join(c["indicator"] for c in r["conditions"])
                add("rule_met", f"Rule {r['rule_id']} is satisfied: requires {conds}",
                    f"Rule {r['rule_id']} is satisfied by: {conds}.",
                    rules=[r["rule_id"]], rule_ids=[r["rule_id"]], ids=[goal],
                    phrases=[c["indicator"] for c in r["conditions"]])
        closest = proof.get("closest")
        if not proven and closest:
            if closest.get("no_evidence"):
                any_of = ", ".join(closest.get("any_of", []))
                add("missing", f"Any one of these would prove {goal}: {any_of}",
                    f"Any one of these would prove {goal}: {any_of}.",
                    ids=[goal], phrases=closest.get("any_of", []),
                    terms=" ".join(closest.get("any_of", [])).split())
            else:
                miss = ", ".join(closest.get("missing", []))
                add("missing",
                    f"Closest rule {closest['rule_id']} ({closest['progress']} met) still needs: {miss}",
                    f"The closest rule, {closest['rule_id']} ({closest['progress']} met), still needs: {miss}.",
                    rules=[closest["rule_id"]], rule_ids=[closest["rule_id"]], ids=[goal],
                    phrases=closest.get("missing", []),
                    terms=" ".join(closest.get("missing", [])).split())

    elif kind in ("technique", "tactic"):
        children = proof.get("supported_by", [])
        if proven:
            for child in [c for c in children if c.get("proven")][:MAX_LISTED]:
                cname = child.get("name") or child["goal"]
                is_vuln = child.get("type") == "vulnerability"
                add("via", f"{goal} is supported because {cname} ({child['goal']}) is proven",
                    f"{goal} is supported because {cname} ({child['goal']}) is proven.",
                    goals=[child["goal"]], phrases=[cname],
                    **({"ids": [child["goal"]]} if is_vuln else {"techniques": [child["goal"]]}),
                    **({"techniques": [goal]} if kind == "technique" else {}))
        else:
            options = [c["goal"] for c in children][:MAX_LISTED]
            what = "vulnerabilities" if kind == "technique" else "techniques"
            if options:
                add("missing", f"{goal} would need one of these {what} to be proven: {', '.join(options)}",
                    f"{goal} would need one of these {what} to be proven: {', '.join(options)}.",
                    phrases=options, goals=options,
                    **({"ids": options} if kind == "technique" else {"techniques": options}))

    if unmatched:
        phrases = ", ".join(f"'{p}'" for p in unmatched)
        add("unmatched", f"Not recognised by the knowledge base: {phrases}",
            f"These phrases were not recognised by the knowledge base: {phrases}.",
            phrases=list(unmatched), terms=" ".join(unmatched).split())
    return facts
