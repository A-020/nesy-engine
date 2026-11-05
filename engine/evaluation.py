"""Task 2.10: Evaluation of the inference engine.

Metrics computed here (Phase 2, engine only):
  T1 Correctness  - category-level precision, recall and F1 (micro average)
                  - exact-match accuracy (predicted set == expected set)
                  - false positives on negative scenarios
  T2 Determinism  - each scenario is run N times; it passes if all N
                    result hashes are identical

T3 (explainability) and T4 (consistency across rephrasing) need the LLM
layer and human raters, so they are evaluated in Phase 3.
"""
from typing import Dict, List

from engine.forward_engine import infer


def prf(tp: int, fp: int, fn: int) -> Dict[str, float]:
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4)}


def evaluate_scenario(kb, normaliser, scenario: dict, runs: int = 5) -> dict:
    norm = normaliser.normalise(scenario["indicators"])
    results = [infer(kb, norm["indicators"], norm["unmatched"]) for _ in range(runs)]
    first = results[0]

    expected = set(scenario["expected"])
    predicted = {v["id"] for v in first["vulnerabilities"]}
    return {
        "id": scenario["id"],
        "group": scenario["group"],
        "expected": sorted(expected),
        "predicted": sorted(predicted),
        "tp": sorted(expected & predicted),
        "fp": sorted(predicted - expected),
        "fn": sorted(expected - predicted),
        "exact_match": predicted == expected,
        "deterministic": len({r["result_hash"] for r in results}) == 1,
        "runs": runs,
        "canonical_indicators": norm["indicators"],
        "unmatched": norm["unmatched"],
        "match_methods": {d.raw: d.method for d in norm["details"]},
        "rule_path": first["rule_path"],
        "severity": first["severity"]["level"],
        "composite_score": first["severity"]["composite_score"],
        "result_hash": first["result_hash"],
    }


def summarise(rows: List[dict], categories: List[str]) -> dict:
    tp = sum(len(r["tp"]) for r in rows)
    fp = sum(len(r["fp"]) for r in rows)
    fn = sum(len(r["fn"]) for r in rows)

    per_category = {}
    for c in categories:
        c_tp = sum(c in r["tp"] for r in rows)
        c_fp = sum(c in r["fp"] for r in rows)
        c_fn = sum(c in r["fn"] for r in rows)
        per_category[c] = {"tp": c_tp, "fp": c_fp, "fn": c_fn, **prf(c_tp, c_fp, c_fn)}

    per_group = {}
    for group in sorted({r["group"] for r in rows}):
        group_rows = [r for r in rows if r["group"] == group]
        per_group[group] = {
            "scenarios": len(group_rows),
            "exact_match": sum(r["exact_match"] for r in group_rows),
            "accuracy": round(sum(r["exact_match"] for r in group_rows) / len(group_rows), 4),
        }

    negatives = [r for r in rows if r["group"] == "negative"]
    return {
        "scenarios": len(rows),
        "micro": {"tp": tp, "fp": fp, "fn": fn, **prf(tp, fp, fn)},
        "exact_match_accuracy": round(sum(r["exact_match"] for r in rows) / len(rows), 4),
        "determinism_rate": round(sum(r["deterministic"] for r in rows) / len(rows), 4),
        "negative_false_positives": sum(len(r["fp"]) for r in negatives),
        "unmatched_indicator_total": sum(len(r["unmatched"]) for r in rows),
        "per_group": per_group,
        "per_category": per_category,
    }


def evaluate(kb, normaliser, scenarios: List[dict], runs: int = 5) -> dict:
    rows = [evaluate_scenario(kb, normaliser, s, runs) for s in scenarios]
    return {
        "kb_fingerprint": kb.fingerprint(),
        "summary": summarise(rows, sorted(kb.categories)),
        "scenarios": rows,
    }
