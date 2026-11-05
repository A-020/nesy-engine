"""Unit tests for the evaluation metrics (Task 2.10). No Neo4j needed.

Run from the project root:
    python -m pytest tests/test_evaluation.py -v
"""
import json
from pathlib import Path

from engine.evaluation import evaluate, prf
from engine.normaliser import Normaliser, load_synonyms
from kb.loader import build_snapshot
from tests.test_loader import fake_rows

KB = build_snapshot(fake_rows())
NORM = Normaliser(["unsanitised input", "raw sql query", "no parameterized", "no rate limiting"],
                  load_synonyms())


def test_prf_values():
    assert prf(8, 2, 2) == {"precision": 0.8, "recall": 0.8, "f1": 0.8}
    assert prf(0, 0, 0) == {"precision": 1.0, "recall": 1.0, "f1": 1.0}


def test_counts_tp_fp_fn():
    scenarios = [
        {"id": "a", "group": "single", "expected": ["A03"], "indicators": ["unsanitised input"]},
        {"id": "b", "group": "single", "expected": ["A03"], "indicators": ["no rate limiting"]},
        {"id": "c", "group": "negative", "expected": [], "indicators": ["uses blockchain"]},
    ]
    report = evaluate(KB, NORM, scenarios, runs=3)
    rows = {r["id"]: r for r in report["scenarios"]}
    assert rows["a"]["exact_match"] and rows["a"]["deterministic"]
    assert rows["b"]["fp"] == ["A07"] and rows["b"]["fn"] == ["A03"]
    assert rows["c"]["unmatched"] == ["uses blockchain"]
    m = report["summary"]["micro"]
    assert (m["tp"], m["fp"], m["fn"]) == (1, 1, 1)
    assert report["summary"]["exact_match_accuracy"] == round(2 / 3, 4)


def test_scenario_file_is_valid():
    data = json.loads(Path("data/eval_scenarios.json").read_text(encoding="utf-8"))
    scenarios = data["scenarios"]
    assert len(scenarios) == 40
    assert len({s["id"] for s in scenarios}) == 40
    for s in scenarios:
        assert s["group"] in {"single", "multi", "variation", "negative"}
        assert s["description"]
        assert all(c.startswith("A") and len(c) == 3 for c in s["expected"])
