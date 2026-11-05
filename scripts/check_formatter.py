"""Task 3.6 check: formatter faithfulness on real engine payloads.

Run from the project root (Neo4j and Ollama must be running):
    python -m scripts.check_formatter                  SLM, all 40 dev scenarios
    python -m scripts.check_formatter --ids M01 N02    selected scenarios
    python -m scripts.check_formatter --provider llm --ids M01 S03 --repeat 1
                                                       LLM uses quota: about 2 calls per scenario

The engine input is the GOLD indicators of each scenario, so this script
tests the formatter alone, not the parser.

For each scenario: indicators -> engine -> payload -> formatter (x repeat)
Measures fact check pass rates, fallback rate, problems found,
determinism (identical text on repeat) and length.
Results are saved to data/formatter_check_<provider>.json.
"""
import argparse
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

from engine.pipeline import Pipeline, to_llm_payload, to_text_report
from language import registry
from language.formatter import OutputFormatter

DEFAULT_FILE = "data/eval_scenarios.json"


def problem_type(problem: str) -> str:
    """Group fact check problems by type for the report."""
    if "too long" in problem:
        return "too long (cut off)"
    if problem.startswith("finding ") and problem.endswith("not mentioned"):
        return "omitted finding"
    if problem.startswith("technique "):
        return "added technique"
    if problem.startswith("CVE-"):
        return "added CVE"
    if problem.startswith("score "):
        return "added score"
    if problem.startswith("severity "):
        return "wrong severity"
    if problem.startswith("rule IDs"):
        return "rule IDs listed"
    return "added finding"
SHOW_FULL = 3          # print the full text of the first few scenarios for review


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="slm", choices=["slm", "llm"])
    ap.add_argument("--ids", nargs="*")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--repeat", type=int, default=2)
    ap.add_argument("--file", default=DEFAULT_FILE)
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
    formatter = OutputFormatter(provider, fallback=to_text_report)
    print(f"Provider: {provider.describe()}\nScenarios: {len(scenarios)}  repeat {args.repeat}\n")

    rows, problems = [], Counter()
    for n, s in enumerate(scenarios):
        payload = to_llm_payload(pipeline.analyse(s["indicators"]))
        outputs = [formatter.format(payload) for _ in range(args.repeat)]
        first = outputs[0]

        if first.source == "fallback" and first.attempts == 0:
            print(f"{s['id']:<4} STOPPED {first.fallback_reason}")
            break

        for c in first.checks:
            problems.update(problem_type(p) for p in c.problems)
        same = len({o.text for o in outputs}) == 1
        words = len(first.text.split())
        status = ("PASS-1" if first.source == "model" and first.attempts == 1 else
                  "PASS-2" if first.source == "model" else "FALLBACK")
        latency = sum(r.latency_ms for r in first.model_results)
        print(f"{s['id']:<4} {status:<8} {'same' if same else 'DIFF'}  {words:>3} words  "
              f"{latency:>6} ms  findings {[f['id'] for f in payload['findings']]}")
        for c in first.checks:
            for p in c.problems:
                print(f"       problem: {p}")
        for i, r in enumerate(first.model_results, 1):
            if not r.ok and r.text:
                head = r.text[:400].replace("\n", " | ")
                tail = r.text[-250:].replace("\n", " | ")
                print(f"       cut-off reply {i}, {len(r.text)} chars")
                print(f"         START: {head}")
                print(f"         END:   ...{tail}")
        if n < SHOW_FULL:
            print("       ---- shown text ----")
            for line in first.text.splitlines():
                print(f"       {line}")
            print("       --------------------")

        rows.append({"id": s["id"], "status": status, "deterministic": same, "words": words,
                     "latency_ms": latency, "payload": payload,
                     "output": first.model_dump()})

    n = len(rows)
    if not n:
        return
    count = Counter(r["status"] for r in rows)
    summary = {
        "provider": provider.describe(),
        "scenarios": n,
        "pass_first_try": count["PASS-1"] / n,
        "pass_after_retry": count["PASS-2"] / n,
        "fallback": count["FALLBACK"] / n,
        "deterministic": sum(r["deterministic"] for r in rows) / n,
        "median_words": statistics.median(r["words"] for r in rows),
        "median_latency_ms": statistics.median(r["latency_ms"] for r in rows),
        "problem_types": dict(problems.most_common()),
    }
    print("\n" + "=" * 50)
    print(f"Pass on first try   {summary['pass_first_try']:>6.0%}")
    print(f"Pass after retry    {summary['pass_after_retry']:>6.0%}")
    print(f"Fallback shown      {summary['fallback']:>6.0%}")
    print(f"Deterministic       {summary['deterministic']:>6.0%}")
    print(f"Median length       {summary['median_words']:>6} words")
    print(f"Median latency      {summary['median_latency_ms']:>6} ms")
    print(f"Problems found      {dict(problems.most_common()) or 'none'}")
    print("=" * 50)

    out = Path(f"data/formatter_check_{args.provider}.json")
    out.write_text(json.dumps({"summary": summary, "rows": rows}, indent=2), encoding="utf-8")
    print(f"Saved to {out}")


if __name__ == "__main__":
    main()
