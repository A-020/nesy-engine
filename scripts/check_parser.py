"""Task 3.5 check: end-to-end parser accuracy on the 40 Phase 2 scenarios.

Run from the project root (Neo4j and Ollama must be running):
    python -m scripts.check_parser                 SLM, all 40 scenarios
    python -m scripts.check_parser --ids M01 V03   selected scenarios only
    python -m scripts.check_parser --provider llm --limit 5
                                                   LLM uses quota: --limit is required
    python -m scripts.check_parser --file data/test_scenarios.json
                                                   held-out TEST set: run once per frozen parser

For each scenario description:
  user text -> model -> parser -> normaliser -> engine -> vulnerabilities

Three results are measured from the same run (an ablation study):
  RAW     the model's indicators passed straight to the engine
  RULES   after the deterministic steps: ID filter, grounding, span reduction
  FULL    RULES plus semantic mapping of unmatched phrases (Task 3.5B)

Gold standard: the hand-written `indicators` and `expected` fields of
data/eval_scenarios.json, set in Phase 2 from OWASP definitions.
Results are saved to data/parser_check_<provider>_<set>.json, with the
SHA-256 fingerprint of the scenario file, so a report can prove which
version of the test set was used.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

from engine.pipeline import Pipeline
from language import registry
from language.parser import InputParser

DEFAULT_FILE = "data/eval_scenarios.json"


def load_scenarios(path: Path):
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["scenarios"] if isinstance(data, dict) else data


def fingerprint(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def vuln_ids(result):
    return sorted({v["id"].split(":")[0] for v in result["vulnerabilities"]})


def counts(got, gold):
    got, gold = set(got), set(gold)
    return len(got & gold), len(got - gold), len(gold - got)


def prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return round(p, 3), round(r, 3), round(f, 3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="slm", choices=["slm", "llm"])
    ap.add_argument("--ids", nargs="*")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--file", default=DEFAULT_FILE)
    args = ap.parse_args()

    path = Path(args.file)
    scenarios = load_scenarios(path)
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
    parser = InputParser(provider, pipeline.normaliser)
    norm = pipeline.normaliser.normalise
    print(f"Provider: {provider.describe()}")
    print(f"File: {path}  sha256 {fingerprint(path)[:16]}")
    print(f"Scenarios: {len(scenarios)}\n")

    MODES = ("raw", "rules", "full")
    totals = {f"{k}_{m}": [0, 0, 0] for k in ("ind", "vul") for m in MODES}
    exact = {m: 0 for m in MODES}
    mapping_calls = 0
    rows = []

    for s in scenarios:
        out = parser.parse(s["description"])
        gold_ind = norm(s["indicators"])["indicators"]
        gold_vul = sorted(s["expected"])

        if not out.ok and out.parse.error_kind == "provider":
            # Infrastructure problem (Ollama down, quota). Not the system's
            # answer, so stop rather than score it.
            print(f"{s['id']:<4} STOPPED {out.error}")
            break

        if not out.ok:
            # The model could not produce a valid parse. This IS a system
            # failure, so it is scored as an empty answer (all misses).
            print(f"{s['id']:<4} FAIL parse error, scored as empty: {out.error}")
            lists = {"raw": [], "rules": [], "full": []}
        else:
            lists = {"raw": out.parse.query.indicators,
                     "rules": out.deterministic_indicators(),
                     "full": out.indicators}
        result = {m: {"ind": norm(lists[m])["indicators"],
                      "vul": vuln_ids(pipeline.analyse(lists[m]))} for m in MODES}
        mapping_calls += out.mapping is not None
        for mode in MODES:
            for kind, gold in (("ind", gold_ind), ("vul", gold_vul)):
                tp, fp, fn = counts(result[mode][kind], gold)
                t = totals[f"{kind}_{mode}"]
                t[0] += tp
                t[1] += fp
                t[2] += fn
            exact[mode] += result[mode]["vul"] == gold_vul

        ok = result["full"]["vul"] == gold_vul
        rules_note = ("" if result["rules"]["vul"] == result["full"]["vul"]
                      else f"  (rules {result['rules']['vul']})")
        print(f"{s['id']:<4} {'OK ' if ok else 'BAD'} {out.intent or 'parse-error':<12} "
              f"expected {gold_vul}  got {result['full']['vul']}{rules_note}")
        for t in out.trace:
            if t.action != "kept":
                note = f"  [{t.note}]" if t.action in ("mapped", "unmatched") else ""
                print(f"       {t.action:<19} {t.raw!r} -> {t.output}{note}")
        if out.mapping and not out.mapping.ok:
            print(f"       mapping call failed: {out.mapping.error}")
        missed = sorted(set(gold_ind) - set(result["full"]["ind"]))
        if missed:
            print(f"       missed indicators: {missed}")

        rows.append({"id": s["id"], "group": s.get("group"), "description": s["description"],
                     "error": out.error,
                     "intent": out.intent, "model_indicators": lists["raw"],
                     "trace": [t.model_dump() for t in out.trace],
                     "gold_indicators": gold_ind, "gold_vulnerabilities": gold_vul,
                     "mapping": out.mapping.model_dump() if out.mapping else None,
                     "result": result, "latency_ms": out.parse.latency_ms,
                     "attempts": out.parse.attempts})

    done = sum(1 for r in rows if "result" in r)
    print("\n" + "=" * 66)
    print(f"{'':<26}{'Precision':>10}{'Recall':>9}{'F1':>7}{'Exact':>10}")
    print("-" * 66)
    summary = {"provider": provider.describe(), "scenarios": done,
               "file": str(path), "sha256": fingerprint(path)}
    for mode in MODES:
        for kind, label in (("ind", "indicators"), ("vul", "vulnerabilities")):
            p, r, f = prf(*totals[f"{kind}_{mode}"])
            ex = f"{exact[mode]}/{done}" if kind == "vul" else ""
            print(f"{mode.upper() + ' ' + label:<26}{p:>10.2f}{r:>9.2f}{f:>7.2f}{ex:>10}")
            summary[f"{mode}_{label}"] = {"precision": p, "recall": r, "f1": f}
        summary[f"{mode}_exact"] = exact[mode]
    print("=" * 66)
    print(f"Semantic mapping calls: {mapping_calls} of {done} scenarios")
    summary["mapping_calls"] = mapping_calls

    out_file = Path(f"data/parser_check_{args.provider}_{path.stem}.json")
    out_file.write_text(json.dumps({"summary": summary, "rows": rows}, indent=2), encoding="utf-8")
    print(f"Saved to {out_file}")


if __name__ == "__main__":
    main()
