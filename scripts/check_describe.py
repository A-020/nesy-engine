"""Parser v1.1 check: intent classification and describe topic resolution.

Run from the project root (Neo4j and Ollama must be running):
    python -m scripts.check_describe                    SLM, all scenarios
    python -m scripts.check_describe --ids D01 V02
    python -m scripts.check_describe --provider llm --limit 8
                                                        LLM uses quota: --limit is required

For each scenario:
  user text -> model (parse) -> intent
  describe:  topic -> resolve_topic (KB) -> resolved ID, aspects (keywords)
  verify:    goal  -> resolve_goal (KB)  -> resolved goal

Scores:
  intent accuracy     over all scenarios, with a confusion table
  topic accuracy      describe scenarios whose resolved ID equals the gold ID
  goal accuracy       verify scenarios whose resolved goal equals the gold goal
  aspect accuracy     describe scenarios with gold aspects, exact set match

A gold ID that is not in the knowledge base is reported as a KB gap, not
as a parser error, because no parser could resolve it.

Results: data/describe_check_<provider>_<set>.json, with the SHA-256
fingerprint of the scenario file and the prompt and schema versions.
"""
import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

from engine.pipeline import Pipeline
from language import describe, prompts, registry
from language.parser import InputParser
from language.schema import SCHEMA_VERSION

DEFAULT_FILE = "data/describe_scenarios.json"
INTENTS = ("assess", "verify", "describe", "out_of_scope")


def in_kb(kb, ident: str) -> bool:
    if ident.startswith("CWE-"):
        return ident in describe._cwe_map(kb)
    return ident in describe.known_goals(kb)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="slm", choices=["slm", "llm"])
    ap.add_argument("--ids", nargs="*")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--file", default=DEFAULT_FILE)
    args = ap.parse_args()

    path = Path(args.file)
    data = json.loads(path.read_text(encoding="utf-8"))
    scenarios = data["scenarios"]
    if args.ids:
        scenarios = [s for s in scenarios if s["id"] in args.ids]
    if args.limit:
        scenarios = scenarios[: args.limit]
    if args.provider == "llm" and not args.limit and not args.ids:
        print("The LLM has a small daily quota. Use --limit N or --ids to choose scenarios.")
        sys.exit(1)

    registry.register_defaults()
    provider = registry.get_provider(args.provider)
    pipeline = Pipeline.from_neo4j()
    kb = pipeline.kb
    parser = InputParser(provider, pipeline.normaliser)

    rows, confusion = [], Counter()
    print(f"Parser v1.1 check: {provider.name} ({provider.model}), {len(scenarios)} scenarios\n")
    for s in scenarios:
        out = parser.parse(s["text"])
        got = out.intent if out.ok else "parse_error"
        confusion[(s["intent"], got)] += 1
        row = {"id": s["id"], "text": s["text"], "gold_intent": s["intent"], "intent": got,
               "intent_ok": got == s["intent"], "raw_output": out.parse.raw_output,
               "latency_ms": out.parse.latency_ms, "error": out.error}

        if s["intent"] == "describe":
            gold = s["topic"]
            row["gold_topic"] = gold
            row["kb_gap"] = not in_kb(kb, gold)
            if got == "describe":
                target, label = describe.resolve_topic(kb, out.topic, s["text"])
                row.update(model_topic=out.topic, resolved=target.id if target else None,
                           method=target.method if target else f"not found: {label}")
                row["topic_ok"] = row["resolved"] == gold
                kind = target.kind if target else "category"
                aspects, overview = describe.detect_aspects(s["text"], kind, target.name if target else "")
                row.update(aspects=aspects, overview=overview)
                if "aspects" in s:
                    gold_aspects = s["aspects"] or list(describe.OVERVIEW[kind])
                    row["aspects_ok"] = sorted(aspects) == sorted(gold_aspects)
                elif target is not None:
                    row["aspects_ok"] = overview
            else:
                row["topic_ok"] = False
        elif s["intent"] == "verify":
            row["gold_goal"] = s["goal"]
            if got == "verify":
                goal, note = describe.resolve_goal(kb, out.goal, s["text"])
                row.update(model_goal=out.goal, resolved=goal, note=note)
                row["goal_ok"] = goal == s["goal"]
            else:
                row["goal_ok"] = False
        rows.append(row)

        mark = "PASS" if row["intent_ok"] and row.get("topic_ok", True) and row.get("goal_ok", True) \
            and row.get("aspects_ok", True) else "FAIL"
        detail = row.get("resolved") or ""
        extra = f"  [{row.get('method') or row.get('note') or ''}]" if detail else ""
        gap = "  (KB gap: gold not in KB)" if row.get("kb_gap") else ""
        print(f"  {mark}  {s['id']}  {got:<13} {detail:<17}{extra}{gap}")
        if mark == "FAIL" and out.error:
            print(f"        error: {out.error}")

    def rate(key, subset):
        vals = [r[key] for r in subset if key in r]
        return (sum(vals), len(vals), round(sum(vals) / len(vals), 3) if vals else None)

    desc = [r for r in rows if r["gold_intent"] == "describe" and not r.get("kb_gap")]
    summary = {
        "provider": provider.name, "model": provider.model, "set": data.get("set"),
        "file": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "schema": SCHEMA_VERSION, "parser_prompts": prompts.PROMPT_VERSION,
        "scenarios": len(rows),
        "intent": rate("intent_ok", rows),
        "topic": rate("topic_ok", desc),
        "goal": rate("goal_ok", [r for r in rows if r["gold_intent"] == "verify"]),
        "aspects": rate("aspects_ok", desc),
        "kb_gaps": [r["id"] for r in rows if r.get("kb_gap")],
        "confusion": {f"{g} -> {p}": n for (g, p), n in sorted(confusion.items())},
        "median_latency_ms": sorted(r["latency_ms"] for r in rows)[len(rows) // 2] if rows else 0,
    }

    print("\nSummary (correct / total / rate)")
    for key in ("intent", "topic", "goal", "aspects"):
        print(f"    {key:<8} {summary[key]}")
    print(f"    KB gaps  {summary['kb_gaps'] or 'none'}")
    print("\nIntent confusion (gold -> predicted):")
    for k, n in summary["confusion"].items():
        print(f"    {k:<30} {n}")

    name = (data.get("set") or path.stem).replace(" ", "_")
    out_file = Path(f"data/describe_check_{provider.name}_{name}.json")
    out_file.write_text(json.dumps({"summary": summary, "rows": rows}, indent=2), encoding="utf-8")
    print(f"\nSaved to {out_file}")


if __name__ == "__main__":
    main()
