"""Significance, error analysis and answer time of the formal evaluation (evaluation/analysis.py).

No model and no Neo4j: the inputs are hand-made rows and answers in the stored shape.
"""
import json
from pathlib import Path

import pytest

from evaluation.analysis import (bootstrap_f1, classify_hybrid, error_rows, mcnemar_exact, mcnemar_rows,
                                 nearest_rank, timing_rows)
from evaluation.design import Design

RUN = Path("data/eval/2026-11-08_main")


def row(system, scenario, expected, predicted):
    e, p = set(expected), set(predicted)
    return {"system": system, "scenario": scenario, "expected": sorted(e), "predicted": sorted(p),
            "tp": sorted(e & p), "fp": sorted(p - e), "fn": sorted(e - p), "exact": e == p}


# ---------------- McNemar ----------------

def test_mcnemar_exact_matches_the_binomial_values():
    assert mcnemar_exact(0, 0) == 1.0
    assert mcnemar_exact(6, 6) == 1.0
    assert mcnemar_exact(0, 5) == pytest.approx(2 / 32)          # 2 * 0.5^5
    assert mcnemar_exact(1, 9) == pytest.approx(2 * 11 / 1024)   # 2 * (1 + 10) / 2^10
    assert mcnemar_exact(22, 1) == pytest.approx(2 * 24 / 2 ** 23)
    assert mcnemar_exact(3, 7) == mcnemar_exact(7, 3)


def test_mcnemar_counts_only_shared_scenarios():
    t1 = [row("A", "S1", ["A01"], ["A01"]), row("B", "S1", ["A01"], []),
          row("A", "S2", ["A02"], []), row("B", "S2", ["A02"], ["A02"]),
          row("A", "S3", ["A03"], ["A03"]), row("B", "S3", ["A03"], ["A03"]),
          row("A", "S4", ["A04"], ["A04"])]                       # B never answered S4
    [r] = mcnemar_rows(t1, others=("B",))
    assert (r["n"], r["both_exact"], r["only_A"], r["only_other"], r["neither"]) == (3, 1, 1, 1, 0)
    assert r["p_value"] == 1.0


# ---------------- Bootstrap ----------------

def _two_systems():
    t1 = []
    for i in range(12):
        t1.append(row("A", f"S{i}", ["A01"], ["A01"]))
        t1.append(row("C", f"S{i}", ["A01"], ["A01"] if i % 3 else ["A02"]))
    return t1


def test_bootstrap_is_reproducible_and_brackets_the_estimate():
    t1 = _two_systems()
    one = bootstrap_f1(t1, systems=("A", "C"), pairs=(("A", "C"),), resamples=500, seed=7)
    two = bootstrap_f1(t1, systems=("A", "C"), pairs=(("A", "C"),), resamples=500, seed=7)
    assert one == two
    by = {r["measure"]: r for r in one["rows"]}
    assert by["A"]["estimate"] == by["A"]["ci_low"] == by["A"]["ci_high"] == 1.0
    diff = by["F1 difference A-C"]
    assert diff["ci_low"] <= diff["estimate"] <= diff["ci_high"]
    assert diff["estimate"] == pytest.approx(1 - by["C"]["estimate"], abs=1e-4)
    assert diff["share_at_or_below_zero"] is not None


# ---------------- Error analysis ----------------

def details(indicators=(), intent="assess", triggered=None):
    return {"intent": intent, "status": "ok", "engine_indicators": sorted(indicators),
            "triggered_by": triggered or {}}


def test_classification_rules():
    vocab = {"no logging", "user input in query", "unsanitised input"}
    scenario = {"indicators": ["user input in query", "no logging"]}
    missed = row("A", "S", ["A03", "A09"], ["A09"])
    assert classify_hybrid(missed, scenario, details(["no logging"]), vocab) == ["parser (missed phrase)"]
    assert classify_hybrid(missed, {"indicators": ["new indicator"]}, details(), vocab) == ["KB coverage"]
    assert classify_hybrid(missed, scenario, details(["no logging", "user input in query"]), vocab) == ["rule design"]
    extra = row("A", "S", [], ["A09"])
    assert classify_hybrid(extra, {"indicators": []}, details(["no logging"], triggered={"A09": ["no logging"]}),
                           vocab) == ["parser (wrong phrase)"]
    assert classify_hybrid(extra, {"indicators": ["no logging"]},
                           details(["no logging"], triggered={"A09": ["no logging"]}), vocab) == ["rule design"]
    assert classify_hybrid(missed, scenario, details(intent="verify"), vocab) == ["parser (wrong intent)"]


@pytest.fixture(scope="module")
def real_run():
    if not (RUN / "answers.jsonl").exists():
        pytest.skip("the formal evaluation run is not in this checkout")
    from evaluation.runner import read_jsonl
    from evaluation.scoring import t1_rows
    from language.kb_names import NameIndex
    design = Design.load()
    answers = read_jsonl(RUN / "answers.jsonl")
    index = NameIndex.from_kb(json.loads((RUN / "kb_names.json").read_text(encoding="utf-8")))
    vocab = set(json.loads(Path("data/synonyms.json").read_text(encoding="utf-8")))
    return design, answers, t1_rows(answers, design, index), vocab


def test_real_run_errors_are_the_recorded_ones(real_run):
    design, answers, t1, vocab = real_run
    errors = error_rows(t1, answers, design, vocab)
    assert [r["scenario"] for r in errors if r["system"] == "A"] == ["T02", "T15", "T18", "T19", "T27", "T29"]
    assert [r["scenario"] for r in errors if r["system"] == "C"] == ["T06", "T14", "T17", "T20", "T21", "T25"]
    causes = {r["scenario"]: r["cause"] for r in errors if r["system"] == "A"}
    assert all(c[0].startswith("parser") for c in causes.values())
    assert causes["T27"] == ["parser (wrong phrase)"] and causes["T18"] == ["parser (missed phrase)"]


def test_real_run_significance(real_run):
    _, _, t1, _ = real_run
    by = {r["pair"]: r for r in mcnemar_rows(t1)}
    assert (by["A vs C"]["only_A"], by["A vs C"]["only_other"], by["A vs C"]["p_value"]) == (6, 6, 1.0)
    assert by["A vs B"]["p_value"] < 0.001


# ---------------- Time ----------------

def test_nearest_rank_and_timing_split():
    assert nearest_rank([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 0.9) == 9
    assert nearest_rank([5], 0.9) == 5 and nearest_rank([], 0.9) is None
    answers = [{"test": "T1", "system": "A", "latency_ms": 100 * i,
                "payload": {"response": {"timings_ms": {"parse": i, "engine": 1, "explain": 2, "total": 100 * i}}}}
               for i in range(1, 4)]
    answers.append({"test": "T1", "system": "A", "latency_ms": 7,
                    "payload": {"response": {"timings_ms": {"parse": 7, "total": 7}}}})   # out of scope
    rows = {(r["system"], r["part"].split()[0]): r for r in timing_rows(answers, systems=("A",))}
    assert rows[("A", "parse")]["n"] == 4 and rows[("A", "engine")]["n"] == 3
    assert rows[("A", "parse")]["median_ms"] == 2.5
    assert rows[("A", "total")]["p90_ms"] == 300
