"""Task 3.9: ask the whole system one question from the command line.

Run from the project root (Neo4j and Ollama must be running):
    python -m scripts.ask "My login page has no rate limiting and shows stack traces"
    python -m scripts.ask "Is my app vulnerable to A03? Inputs are not sanitised." --mode llm
    python -m scripts.ask "..." --json data/last_answer.json     also save the full response

This prints what the FastAPI endpoint will return in Phase 4.
"""
import argparse
import json
import sys
from pathlib import Path

from language.service import NeSyService


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("text")
    ap.add_argument("--mode", choices=["slm", "llm"])
    ap.add_argument("--json", help="save the full response to this file")
    args = ap.parse_args()

    service = NeSyService.from_neo4j()
    r = service.ask(args.text, mode=args.mode)

    target = f"topic: {r.topic}" if r.intent == "describe" else f"goal: {r.goal}"
    print(f"\nStatus: {r.status}   mode: {r.mode}   intent: {r.intent}   {target}")
    if r.message:
        print(f"Message: {r.message}")

    if r.parsed and r.parsed.get("trace"):
        print("\nParsed indicators:")
        for t in r.parsed["trace"]:
            print(f"  {t['action']:<19} {t['raw']!r} -> {t['output']}")

    if r.engine:
        res = r.engine["result"]
        how = "KB lookup (no inference)" if r.engine["kind"] == "lookup" else f"{r.engine['kind']} chaining"
        print(f"\nEngine: {how}   result hash {r.engine['result_hash'][:16]}")
        if r.engine["kind"] == "lookup":
            found = res.get("resolved")
            print(f"  Model topic: {res.get('topic')!r} -> "
                  + (f"{found['id']} ({found['method']})" if found else "not in the KB"))
            print(f"  Aspects: {', '.join(res.get('aspects', []))}"
                  + ("  (overview)" if res.get("overview") else ""))
        elif r.engine["kind"] == "forward":
            for v in res.get("vulnerabilities", []):
                print(f"  {v['id']} {v['name']}: {v.get('severity')}  rules {v.get('detected_by')}")
            print(f"  Rule path: {res.get('rule_path')}")
        else:
            if r.engine.get("goal_resolution"):
                print(f"  {r.engine['goal_resolution']}")
            print(f"  {res['goal']}: {'PROVEN' if res.get('proven') else 'NOT PROVEN'}"
                  f"   proved by {res.get('proved_by')}")

    if r.explanation:
        e = r.explanation
        print(f"\nExplanation ({e['source']}, E = engine sentence):")
        for s in e["sentences"]:
            tag = "E" if s["source"] == "engine" else " "
            print(f"  {tag} {s['text']}  {s['facts']}")
        m = e["metrics"]
        print(f"  accepted {int(m['accepted_sentences'])}/{int(m['model_sentences'])}"
              f"   final coverage {m['final_coverage']:.0%}")

    print("\nRoute:")
    for step in r.route:
        extra = "  (cached)" if step.cached else ""
        print(f"  {step.stage:<7} chose {step.mode}  used {step.used} ({step.model}){extra}")
    print(f"Timings ms: {r.timings_ms}")

    if args.json:
        Path(args.json).write_text(json.dumps(r.model_dump(), indent=2, default=str), encoding="utf-8")
        print(f"Saved {args.json}")


if __name__ == "__main__":
    sys.exit(main())
