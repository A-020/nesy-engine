"""Knowledge transfer, step 1: engine payload -> numbered atomic facts.

The fact list is the CONTRACT between the KBAI engine and the language
model. It is built by code only, so it is identical on every run for the
same conclusion. The model may word the explanation freely, but every
sentence must cite the facts it states (language/cited_formatter.py).

Fact kinds:
    summary      overall severity, composite score, number of findings
    detected     a vulnerability category and the rules that detected it
    rating       severity, score and confidence of one finding
    evidence     the indicators that triggered the rules
    attack_path  the MITRE tactic and technique chain
    mitigation   one fix (one fact per mitigation)
    cves         related CVE IDs
    unmatched    user phrases the KB did not recognise
    none         no vulnerability identified

`required` facts must reach the explanation. If the model leaves one out,
the formatter adds it as a deterministic sentence (repair).
"""
import re
from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict

REQUIRED_KINDS = {"summary", "detected", "rating", "evidence", "mitigation", "unmatched", "none"}

_TECHNIQUE = re.compile(r"\bT\d{4}(?:\.\d{3})?\b")


class Fact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str                         # F1, F2, ...
    kind: str
    finding: Optional[str] = None   # OWASP ID the fact belongs to, if any
    text: str                       # what the model reads
    sentence: str                   # deterministic wording, used for repair and fallback
    required: bool
    rules: List[str] = []           # rule IDs behind this fact, for the UI link
    values: Dict[str, List[str]] = {}   # what the checker may accept: ids, numbers, ...


def _num(x) -> str:
    return f"{float(x):.1f}"


def _tactic_names(chain: str) -> str:
    """'initial-access (T1078) -> persistence (T1078)' -> 'Initial Access > Persistence'."""
    names = [part.split("(")[0].strip() for part in chain.split("->")]
    return " > ".join(n.replace("-", " ").title() for n in names if n)


def build_facts(payload: dict) -> List[Fact]:
    facts: List[Fact] = []

    def add(kind, text, sentence, finding=None, rules=(), **values):
        facts.append(Fact(
            id=f"F{len(facts) + 1}", kind=kind, finding=finding, text=text, sentence=sentence,
            required=kind in REQUIRED_KINDS, rules=list(rules),
            values={k: sorted(set(v)) for k, v in values.items()}))

    s = payload["summary"]
    findings = payload.get("findings", [])

    if findings:
        n = s["vulnerability_count"]
        add("summary",
            f"Overall severity {s['overall_severity']}, composite score {_num(s['composite_score'])}, "
            f"{n} finding{'s' if n != 1 else ''}",
            f"The overall severity is {s['overall_severity']} with a composite score of "
            f"{_num(s['composite_score'])}, from {n} finding{'s' if n != 1 else ''}.",
            severity=[s["overall_severity"]], numbers=[_num(s["composite_score"])])
    else:
        add("none", "No vulnerability was identified",
            "No vulnerability was identified from the description.")

    for f in findings:
        fid, name = f["id"], f["name"]
        rules = f.get("rules", [])
        add("detected", f"{fid} {name} was detected by rule{'s' if len(rules) != 1 else ''} "
                        f"{', '.join(rules)}",
            f"{name} ({fid}) was detected by rule{'s' if len(rules) != 1 else ''} {', '.join(rules)}.",
            finding=fid, rules=rules, ids=[fid], rule_ids=rules, terms=name.split(), phrases=[name])
        add("rating", f"{fid} severity {f['severity']}, score {_num(f['score'])}, "
                      f"confidence {f['confidence']}",
            f"{fid} has {f['severity']} severity, a score of {_num(f['score'])} and "
            f"{f['confidence']} confidence.",
            finding=fid, ids=[fid], severity=[f["severity"]], confidence=[f["confidence"]],
            numbers=[_num(f["score"])])
        if f.get("evidence"):
            ev = ", ".join(f["evidence"])
            add("evidence", f"{fid} evidence: {ev}", f"The evidence for {fid} is: {ev}.",
                finding=fid, rules=rules, ids=[fid], terms=" ".join(f["evidence"]).split(),
                phrases=f["evidence"])
        if f.get("attack_chain"):
            path = _tactic_names(f["attack_chain"])
            techs = _TECHNIQUE.findall(f["attack_chain"])
            add("attack_path", f"{fid} attack path: {f['attack_chain']}",
                f"An attacker could follow this path for {fid}: {path}.",
                finding=fid, ids=[fid], techniques=techs, terms=path.replace(">", " ").split())
        for m in f.get("mitigations", []):
            add("mitigation", f"{fid} fix: {m}", f"To fix {fid}: {m}.",
                finding=fid, ids=[fid], terms=m.split(), phrases=[m])
        if f.get("related_cves"):
            add("cves", f"{fid} related CVEs: {', '.join(f['related_cves'])}",
                f"Related CVEs for {fid}: {', '.join(f['related_cves'])}.",
                finding=fid, ids=[fid], cves=[c.upper() for c in f["related_cves"]])

    if payload.get("unmatched_input"):
        phrases = ", ".join(f"'{p}'" for p in payload["unmatched_input"])
        add("unmatched", f"Not recognised by the knowledge base: {phrases}",
            f"These phrases were not recognised by the knowledge base: {phrases}.",
            terms=" ".join(payload["unmatched_input"]).split(), phrases=payload["unmatched_input"])

    return facts


def facts_prompt(facts: List[Fact]) -> str:
    """The fact list as the model reads it."""
    return "\n".join(f"{f.id}{' [required]' if f.required else ''}: {f.text}" for f in facts)


def render_facts(facts: List[Fact]) -> str:
    """Deterministic explanation: every fact as its own sentence (fallback)."""
    return " ".join(f.sentence for f in facts)
