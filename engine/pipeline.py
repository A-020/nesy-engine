"""Task 2.11: Pipeline entry point and output contract.

Phase 3 (FastAPI and the language model layer) should use ONLY this module.

    pipeline = Pipeline.from_neo4j()          # load KB once at startup
    result   = pipeline.analyse(["unsanitised input", "no rate limiting"])
    payload  = to_llm_payload(result)         # compact input for the formatter
    text     = to_text_report(payload)        # deterministic fallback text

Contract:
  - `result` follows schema/output_schema.json (full audit record).
  - `payload` follows schema/llm_payload_schema.json. It is the ONLY data
    given to the language model formatter, so the model can only rephrase
    conclusions that the engine already derived.
"""
from typing import Iterable

from engine.forward_engine import infer, result_hash
from engine.normaliser import Normaliser

SCHEMA_VERSION = "1.0"
PAYLOAD_CVE_LIMIT = 3


class Pipeline:
    def __init__(self, kb, normaliser: Normaliser):
        self.kb = kb
        self.normaliser = normaliser

    @classmethod
    def from_neo4j(cls):
        from engine.normaliser import from_kb
        from kb.connection import get_driver
        from kb.loader import load_kb

        driver = get_driver()
        try:
            return cls(load_kb(driver), from_kb(driver))
        finally:
            driver.close()

    def analyse(self, raw_indicators: Iterable[str]) -> dict:
        """Normalise raw indicators, run forward chaining, return the full result."""
        raw = list(raw_indicators)
        norm = self.normaliser.normalise(raw)
        result = infer(self.kb, norm["indicators"], norm["unmatched"])

        result["schema_version"] = SCHEMA_VERSION
        result["input"]["raw"] = raw
        result["input"]["normalisation"] = [
            {"raw": d.raw, "canonical": d.canonical, "method": d.method, "score": d.score}
            for d in norm["details"]
        ]
        result["result_hash"] = result_hash(result)   # recompute with the added fields
        return result


def chain_text(chain: dict) -> str:
    return " -> ".join(f"{s['tactic']} ({', '.join(s['techniques'])})" for s in chain["steps"])


def to_llm_payload(result: dict) -> dict:
    """Reduce the full result to what the formatter needs.

    Kept:    conclusions, evidence, rule IDs, attack chains, OWASP mitigations,
             top CVE IDs, severity, rule path.
    Dropped: full trace, MITRE mitigation lists, CVE descriptions, hashes.
             These stay in the full result for the audit trail and the UI.
    """
    chains = {c["vulnerability"]: chain_text(c) for c in result["attack_chains"]}
    findings = []
    for v in result["vulnerabilities"]:
        cves = result["related_cves"].get(v["id"], {"cves": []})["cves"]
        findings.append({
            "id": v["id"],
            "name": v["name"],
            "severity": v["severity"],
            "score": v["score"],
            "confidence": v["confidence"],
            "evidence": v["matched_indicators"],
            "rules": v["detected_by"],
            "attack_chain": chains.get(v["id"], ""),
            "mitigations": result["mitigations"]["owasp"].get(v["id"], []),
            "related_cves": [c["id"] for c in cves[:PAYLOAD_CVE_LIMIT]],
        })

    sev = result["severity"]
    return {
        "schema_version": result.get("schema_version", SCHEMA_VERSION),
        "summary": {
            "overall_severity": sev["level"],
            "composite_score": sev["composite_score"],
            "vulnerability_count": len(findings),
        },
        "findings": findings,
        "rule_path": result["rule_path"],
        "unmatched_input": result["input"]["unmatched"],
    }


def to_text_report(payload: dict) -> str:
    """Deterministic plain-text report built only from the payload.

    Uses: (1) fallback when the language model is unavailable,
          (2) reference text to check that the model added no new facts.
    """
    s = payload["summary"]
    if not payload["findings"]:
        lines = ["No vulnerability was identified from the given description."]
    else:
        lines = [f"Overall severity: {s['overall_severity']} (composite CVSS {s['composite_score']}). "
                 f"{s['vulnerability_count']} vulnerability categor"
                 f"{'y' if s['vulnerability_count'] == 1 else 'ies'} identified.", ""]
        for i, f in enumerate(payload["findings"], start=1):
            lines.append(f"{i}. {f['name']} ({f['id']}): {f['severity']}, score {f['score']}, "
                         f"confidence {f['confidence']}.")
            lines.append(f"   Evidence: {', '.join(f['evidence'])}. Rules: {', '.join(f['rules'])}.")
            if f["attack_chain"]:
                lines.append(f"   Attack chain: {f['attack_chain']}.")
            if f["mitigations"]:
                lines.append(f"   Mitigations: {'; '.join(f['mitigations'])}.")
            if f["related_cves"]:
                lines.append(f"   Related CVEs: {', '.join(f['related_cves'])}.")
        lines += ["", f"Rule path: {payload['rule_path']}"]
    if payload["unmatched_input"]:
        lines.append(f"Not recognised: {', '.join(payload['unmatched_input'])}.")
    return "\n".join(lines)
