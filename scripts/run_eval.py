"""Task 2.10: Run the evaluation set against the real KB.

Run from the project root:
    python -m scripts.run_eval
    python -m scripts.run_eval --runs 10

Outputs:
    data/eval_results.json   full results
    data/eval_results.csv    one row per scenario, for the report
"""
import argparse
import csv
import json
from pathlib import Path

from engine.evaluation import evaluate
from engine.normaliser import from_kb
from kb.connection import get_driver
from kb.loader import load_kb

SCENARIOS = Path("data/eval_scenarios.json")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=5, help="repetitions per scenario for T2")
    args = parser.parse_args()

    scenarios = json.loads(SCENARIOS.read_text(encoding="utf-8"))["scenarios"]
    driver = get_driver()
    kb = load_kb(driver)
    normaliser = from_kb(driver)
    driver.close()

    report = evaluate(kb, normaliser, scenarios, args.runs)
    s = report["summary"]

    print(f"{'ID':<5}{'Group':<11}{'Expected':<22}{'Predicted':<22}{'Match':<7}{'Det.':<6}Unmatched")
    for r in report["scenarios"]:
        print(f"{r['id']:<5}{r['group']:<11}{','.join(r['expected']) or '-':<22}"
              f"{','.join(r['predicted']) or '-':<22}{'OK' if r['exact_match'] else 'FAIL':<7}"
              f"{'OK' if r['deterministic'] else 'FAIL':<6}{', '.join(r['unmatched'])}")

    m = s["micro"]
    print("\nT1 Correctness (category level, micro average)")
    print(f"    Precision {m['precision']:.4f}   Recall {m['recall']:.4f}   F1 {m['f1']:.4f}"
          f"   (TP {m['tp']}, FP {m['fp']}, FN {m['fn']})")
    print(f"    Exact-match accuracy: {s['exact_match_accuracy']:.4f} ({s['scenarios']} scenarios)")
    print(f"    False positives on negative scenarios: {s['negative_false_positives']}")
    print("\n    By group:")
    for group, g in s["per_group"].items():
        print(f"        {group:<10} {g['exact_match']}/{g['scenarios']}  accuracy {g['accuracy']:.4f}")

    print(f"\nT2 Determinism: {s['determinism_rate']:.4f} of scenarios identical over {args.runs} runs")
    print(f"KB fingerprint: {report['kb_fingerprint']}")

    Path("data/eval_results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    with open("data/eval_results.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "group", "expected", "predicted", "exact_match",
                         "deterministic", "severity", "composite_score", "rule_path", "unmatched"])
        for r in report["scenarios"]:
            writer.writerow([r["id"], r["group"], " ".join(r["expected"]), " ".join(r["predicted"]),
                             r["exact_match"], r["deterministic"], r["severity"],
                             r["composite_score"], r["rule_path"], "; ".join(r["unmatched"])])
    print("Saved data/eval_results.json and data/eval_results.csv")


if __name__ == "__main__":
    main()
