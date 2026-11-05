"""Run the full pipeline on a sample input using the real KB.

Run from the project root:
    python -m scripts.run_sample
    python -m scripts.run_sample data/sample_input.json
"""
import json
import sys
from pathlib import Path

from engine.pipeline import Pipeline, to_llm_payload, to_text_report

RUNS = 5


def main(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))["indicators"]

    pipeline = Pipeline.from_neo4j()
    result = pipeline.analyse(raw)

    print("Normalised indicators:")
    for n in result["input"]["normalisation"]:
        print(f"    {n['raw']:<28} -> {n['canonical']}  ({n['method']})")

    print("\nAudit trail:")
    print(result["explanation"])

    print("\nVulnerabilities:")
    for v in result["vulnerabilities"]:
        print(f"    {v['id']} {v['name']}: {v['score']} {v['severity']} "
              f"(confidence {v['confidence']})  detected by {v['detected_by']}")

    print("\nRelated CVEs (supporting evidence, stored in KB):")
    for v, info in result["related_cves"].items():
        print(f"    {v}: showing {info['shown']} of {info['total']}")
        for c in info["cves"]:
            print(f"        {c['id']}  {c['cvss_score']} {c['severity']}  {', '.join(c['cwe'])}  ({c['published']})")

    print("\nAttack chains:")
    for chain in result["attack_chains"]:
        path = " -> ".join(
            f"{s['tactic']} ({', '.join(s['techniques'])})" for s in chain["steps"])
        print(f"    {chain['vulnerability']} {chain['name']}:\n        {path}")

    sev = result["severity"]
    print(f"\nSeverity: {sev['level']} (composite {sev['composite_score']})")
    for v, d in sev["per_vulnerability"].items():
        print(f"    {v}: midpoint of {d['range']} -> {d['score']} {d['label']}, confidence {d['confidence']}")
    print(f"Rule path: {result['rule_path']}")

    hashes = {pipeline.analyse(raw)["result_hash"] for _ in range(RUNS)}
    print(f"\nDeterminism: {RUNS} runs, {len(hashes)} unique result hash")
    print("Result hash:", result["result_hash"])

    payload = to_llm_payload(result)
    print("\nDeterministic text report (fallback formatter):")
    print(to_text_report(payload))

    Path("data/sample_output.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    Path("data/sample_payload.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"\nFull result:  data/sample_output.json  ({len(json.dumps(result)):,} characters)")
    print(f"LLM payload:  data/sample_payload.json ({len(json.dumps(payload)):,} characters)")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/sample_input.json")
