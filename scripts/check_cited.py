"""Knowledge transfer check: cited explanations on real engine payloads.

Run from the project root (Neo4j and Ollama must be running):
    python -m scripts.check_cited                  SLM, all 40 dev scenarios, 2 runs each
    python -m scripts.check_cited --ids M01 S02
    python -m scripts.check_cited --provider llm --ids M01 S03 --repeat 1

Engine input = the GOLD indicators, so this tests the knowledge transfer
alone, not the parser.

Measures per scenario:
  acceptance      share of model sentences that passed the checks
  model coverage  share of required facts the model itself EXPRESSED
                  (a citation alone does not count)
  over-citation   share of citations whose fact the sentence does not state
  final coverage  after repair (must always be 100%)
  same facts      the fact list is identical on every run (T2 at fact level)
  same text       the wording is identical on every run (expected to vary)

Writes:
  data/cited_check_<provider>_<set>_<checker>.json   all results
  data/citation_audit_<provider>_<set>_<checker>.csv accepted sentences for the manual audit:
                                     fill human_verdict with OK or WRONG
                                     (--sample 50 keeps a fixed random sample of 50)
"""
import argparse
import csv
import random
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

from engine.pipeline import Pipeline, to_llm_payload
from language import registry
from language.cited_formatter import CHECKER_VERSION, PROMPT_VERSION, CitedFormatter

DEFAULT_FILE = "data/eval_scenarios.json"
SHOW_FULL = 3


def problem_type(p: str) -> str:
    for key in ("name '", "fact ID written", "unknown fact", "cites no fact", "'all' claim", "term",
                "number", "severity", "confidence",
                "technique", "CVE", "rule", "ID"):
        if key in p:
            return key
    return "other"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="slm", choices=["slm", "llm"])
    ap.add_argument("--ids", nargs="*")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--repeat", type=int, default=2)
    ap.add_argument("--file", default=DEFAULT_FILE)
    ap.add_argument("--sample", type=int, help="write only N random sentences to the audit file")
    args = ap.parse_args()

    data = json.loads(Path(args.file).read_text(encoding="utf-8"))
    scenarios = data["scenarios"] if isinstance(data, dict) else data
    if args.ids:
        scenarios = [s for s in scenarios if s["id"] in args.ids]
    if args.limit:
        scenarios = scenarios[: args.limit]
    if args.provider == "llm" and not (args.ids or args.limit):
        print("The LLM has a small daily quota. Use --ids or --limit.")
        sys.exit(1)

    registry.register_defaults()
    provider = registry.get_provider(args.provider)
    pipeline = Pipeline.from_neo4j()
    formatter = CitedFormatter(provider)
    print(f"Provider: {provider.describe()}  cite prompt {PROMPT_VERSION}  {CHECKER_VERSION}")
    print(f"Scenarios: {len(scenarios)}  repeat {args.repeat}\n")

    rows, problems, audit = [], Counter(), []
    for n, s in enumerate(scenarios):
        payload = to_llm_payload(pipeline.analyse(s["indicators"]))
        runs = [formatter.explain(payload) for _ in range(args.repeat)]
        first = runs[0]
        infra = ("reach", "did not reply", "quota", "api key", "not installed")
        if first.source == "fallback" and any(k in (first.error or "").lower() for k in infra):
            print(f"{s['id']:<4} STOPPED {first.error}")
            break

        same_facts = len({json.dumps([f.model_dump() for f in r.facts]) for r in runs}) == 1
        same_text = len({r.text for r in runs}) == 1
        m = first.metrics
        print(f"{s['id']:<4} {first.source:<8} accepted {int(m['accepted_sentences'])}/"
              f"{int(m['model_sentences'])}  model cov {m['model_coverage']:.0%}  "
              f"final {m['final_coverage']:.0%}  repaired {int(m['repaired_facts'])}  "
              f"over-cite {m['over_citation_rate']:.0%}  "
              f"facts {'same' if same_facts else 'DIFF'}  text {'same' if same_text else 'diff'}  "
              f"{first.latency_ms} ms")
        for c in first.checks:
            if not c.ok:
                print(f"       rejected: {c.text!r}  -> {'; '.join(c.problems)}")
                problems.update(problem_type(p) for p in c.problems)
            elif c.corrections:
                print(f"       corrected: {c.text!r}  ({'; '.join(c.corrections)})")
        if first.error:
            print(f"       error: {first.error}")
        if n < SHOW_FULL:
            print("       ---- explanation (E = repaired by engine) ----")
            for sent in first.sentences:
                tag = "E" if sent.source == "engine" else " "
                print(f"       {tag} {sent.text}  {sent.facts}")
            print("       ----------------------------------------------")

        by_id = {f.id: f for f in first.facts}
        for c in first.checks:
            if c.ok:
                audit.append({"scenario": s["id"], "sentence": c.text,
                              "cited_facts": " | ".join(f"{i}: {by_id[i].text}" for i in c.facts),
                              "auto_verdict": "CORRECTED: " + "; ".join(c.corrections)
                                              if c.corrections else "ACCEPTED",
                              "human_verdict": ""})

        rows.append({"id": s["id"], "source": first.source, "same_facts": same_facts,
                     "same_text": same_text, "metrics": m, "payload": payload,
                     "output": first.model_dump()})

    n = len(rows)
    if not n:
        return
    mean = lambda key: round(statistics.mean(r["metrics"][key] for r in rows), 3)
    total_sent = int(sum(r["metrics"]["model_sentences"] for r in rows))
    total_acc = int(sum(r["metrics"]["accepted_sentences"] for r in rows))
    corrected_sentences = sum(1 for r in rows for c in r["output"]["checks"]
                              if c["ok"] and c.get("corrections"))
    summary = {
        "provider": provider.describe(), "cite_prompt_version": PROMPT_VERSION,
        "checker_version": CHECKER_VERSION, "scenarios": n,
        "completed_citations": int(sum(r["metrics"]["completed_citations"] for r in rows)),
        "corrected_values": int(sum(r["metrics"].get("corrected_values", 0) for r in rows)),
        "corrected_sentences": corrected_sentences,
        # Model errors BEFORE any correction: rejected plus corrected sentences.
        "model_claim_error_rate": round((total_sent - total_acc + corrected_sentences) / total_sent, 3)
                                  if total_sent else 0.0,
        "retried": int(sum(r["metrics"].get("retried", 0) for r in rows)),
        "sentence_acceptance": round(total_acc / total_sent, 3) if total_sent else 0.0,
        "unsupported_claim_rate": round(1 - total_acc / total_sent, 3) if total_sent else 0.0,
        "mean_model_coverage": mean("model_coverage"),
        "mean_final_coverage": mean("final_coverage"),
        "mean_over_citation": mean("over_citation_rate"),
        "scenarios_needing_repair": sum(r["metrics"]["repaired_facts"] > 0 for r in rows) / n,
        "fallback": sum(r["source"] == "fallback" for r in rows) / n,
        "same_facts": sum(r["same_facts"] for r in rows) / n,
        "same_text": sum(r["same_text"] for r in rows) / n,
        "median_latency_ms": statistics.median(r["output"]["latency_ms"] for r in rows),
        "rejection_reasons": dict(problems.most_common()),
    }
    print("\n" + "=" * 54)
    print(f"Sentences accepted          {summary['sentence_acceptance']:>7.0%}  ({total_acc}/{total_sent})")
    print(f"Unsupported claim rate      {summary['unsupported_claim_rate']:>7.0%}  (rejected, after correction)")
    print(f"Model claim errors          {summary['model_claim_error_rate']:>7.0%}  (rejected + corrected, before correction)")
    print(f"Model coverage (mean)       {summary['mean_model_coverage']:>7.0%}")
    print(f"Final coverage (mean)       {summary['mean_final_coverage']:>7.0%}")
    print(f"Over-citation rate (mean)   {summary['mean_over_citation']:>7.0%}")
    print(f"Citations completed         {summary['completed_citations']:>7}")
    print(f"Level words corrected       {summary['corrected_values']:>7}")
    print(f"Targeted retries            {summary['retried']:>7}")
    print(f"Scenarios needing repair    {summary['scenarios_needing_repair']:>7.0%}")
    print(f"Fallback                    {summary['fallback']:>7.0%}")
    print(f"Same facts every run        {summary['same_facts']:>7.0%}")
    print(f"Same wording every run      {summary['same_text']:>7.0%}")
    print(f"Median latency              {summary['median_latency_ms']:>7} ms")
    print(f"Rejection reasons           {dict(problems.most_common()) or 'none'}")
    print("=" * 54)

    tag = f"{args.provider}_{Path(args.file).stem}_{CHECKER_VERSION}"
    result_file = Path(f"data/cited_check_{tag}.json")
    result_file.write_text(json.dumps({"summary": summary, "rows": rows}, indent=2), encoding="utf-8")
    audit_file = Path(f"data/citation_audit_{tag}.csv")
    if args.sample and args.sample < len(audit):
        audit = random.Random(42).sample(audit, args.sample)      # fixed seed: same sample every time
    with open(audit_file, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["scenario", "sentence", "cited_facts",
                                           "auto_verdict", "human_verdict"])
        w.writeheader()
        w.writerows(audit)
    print(f"Saved {result_file} and {audit_file} ({len(audit)} sentences to audit)")


if __name__ == "__main__":
    main()
