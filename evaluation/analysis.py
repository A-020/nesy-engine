"""Further analysis of a finished run: significance, error analysis and answer time.

Everything is computed from the saved answers. No model is called and Neo4j is not needed.

Significance (T1, the scenarios answered by every system):
    McNemar's exact test on exact match, A against B and A against C. Only the discordant
    scenarios count (one system exact, the other not); the two-sided p value is the exact
    binomial probability with p = 0.5.
    Paired bootstrap of micro F1: the scenarios are resampled with replacement, the same
    sample for every system, and micro F1 is recomputed from the summed tp, fp and fn. The 95%
    interval is the 2.5th and 97.5th percentile of the resampled values.

Error analysis (T1): every scenario a system did not match exactly. For A the cause is
classified from the stored parser and engine output, by these rules, in order:
    parser (wrong intent)      the parser did not read the question as an assessment
    parser (missed phrase)     an expected indicator of the scenario is a KB indicator but is not
                               among the indicators the engine received
    parser (wrong phrase)      a false finding was triggered by an indicator the scenario does
                               not state (the parser mapped a phrase to the wrong indicator)
    KB coverage                an expected indicator is not in the KB vocabulary
    rule design                the engine received only indicators the scenario states and a
                               rule still fired for a category that is not expected, or every
                               expected indicator was received and the category was still missed
The expected indicators are the scenario file's own labels (data/test_scenarios.json).
"""
import math
import random
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from engine.evaluation import prf

BOOTSTRAP_RESAMPLES = 10000
BOOTSTRAP_SEED = 20261114


# ---------------- Significance ----------------

def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p value for b and c discordant pairs."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def _common(rows: Sequence[dict], systems: Sequence[str]) -> List[str]:
    sets = [{r["scenario"] for r in rows if r["system"] == s} for s in systems]
    return sorted(set.intersection(*sets)) if sets else []


def mcnemar_rows(t1: Sequence[dict], base: str = "A", others: Sequence[str] = ("B", "C")) -> List[dict]:
    exact = {(r["system"], r["scenario"]): bool(r["exact"]) for r in t1}
    out = []
    for other in others:
        shared = _common(t1, [base, other])
        both = sum(exact[(base, s)] and exact[(other, s)] for s in shared)
        only_base = sum(exact[(base, s)] and not exact[(other, s)] for s in shared)
        only_other = sum(exact[(other, s)] and not exact[(base, s)] for s in shared)
        neither = len(shared) - both - only_base - only_other
        out.append({"pair": f"{base} vs {other}", "n": len(shared), "both_exact": both,
                    f"only_{base}": only_base, "only_other": only_other, "neither": neither,
                    "p_value": mcnemar_exact(only_base, only_other)})
    return out


def _micro_f1(counts: Iterable[Tuple[int, int, int]]) -> float:
    tp = fp = fn = 0
    for a, b, c in counts:
        tp, fp, fn = tp + a, fp + b, fn + c
    return prf(tp, fp, fn)["f1"]


def _percentile(sorted_values: Sequence[float], q: float) -> float:
    """Linear interpolation between closest ranks (the common 'type 7' definition)."""
    pos = (len(sorted_values) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def bootstrap_f1(t1: Sequence[dict], systems: Sequence[str] = ("A", "B", "C"),
                 pairs: Sequence[Tuple[str, str]] = (("A", "B"), ("A", "C")),
                 resamples: int = BOOTSTRAP_RESAMPLES, seed: int = BOOTSTRAP_SEED) -> Dict[str, Any]:
    shared = _common(t1, systems)
    counts = {(r["system"], r["scenario"]): (len(r["tp"]), len(r["fp"]), len(r["fn"])) for r in t1}
    point = {s: _micro_f1(counts[(s, x)] for x in shared) for s in systems}
    rng = random.Random(seed)
    samples: Dict[str, List[float]] = defaultdict(list)
    for _ in range(resamples):
        pick = [shared[rng.randrange(len(shared))] for _ in shared]
        f1 = {s: _micro_f1(counts[(s, x)] for x in pick) for s in systems}
        for s in systems:
            samples[s].append(f1[s])
        for a, b in pairs:
            samples[f"{a}-{b}"].append(f1[a] - f1[b])
    rows = []
    for key in list(systems) + [f"{a}-{b}" for a, b in pairs]:
        values = sorted(samples[key])
        estimate = point[key] if key in point else point[key.split("-")[0]] - point[key.split("-")[1]]
        rows.append({"measure": key if key in point else f"F1 difference {key}",
                     "estimate": round(estimate, 4), "ci_low": round(_percentile(values, 0.025), 4),
                     "ci_high": round(_percentile(values, 0.975), 4),
                     "share_at_or_below_zero": (round(sum(v <= 0 for v in values) / len(values), 4)
                                                if key not in point else None)})
    return {"n": len(shared), "resamples": resamples, "seed": seed, "rows": rows}


# ---------------- Error analysis ----------------

def _hybrid_details(answer: dict) -> Dict[str, Any]:
    response = answer["payload"]["response"]
    parsed = response.get("parsed") or {}
    result = ((response.get("engine") or {}).get("result") or {})
    engine_input = result.get("input") or {}
    trace = parsed.get("trace") or []
    findings = result.get("vulnerabilities") or []
    return {
        "intent": response.get("intent"), "status": response.get("status"),
        "phrases": [t.get("raw") for t in trace],
        "parsed_indicators": list(parsed.get("indicators") or []),
        "engine_indicators": sorted(engine_input.get("indicators") or []),
        "unmatched": list(engine_input.get("unmatched") or []),
        "rejected": [f"{t.get('raw')} ({t.get('note')})" for t in trace if t.get("action") == "unmatched"],
        "triggered_by": {v["id"]: sorted(v.get("matched_indicators") or []) for v in findings},
        "detection_rules": sorted({r for v in findings for r in v.get("detected_by") or []}),
    }


def classify_hybrid(row: dict, scenario: dict, details: Dict[str, Any], vocabulary: Set[str]) -> List[str]:
    """The causes of one wrong A answer, by the rules in the module docstring."""
    causes: List[str] = []
    expected_ind = list(scenario.get("indicators") or [])
    received = set(details["engine_indicators"])
    if details["intent"] != "assess" or details["status"] != "ok":
        return ["parser (wrong intent)"]
    if row["fn"]:
        missing = [i for i in expected_ind if i not in received]
        if any(i not in vocabulary for i in missing):
            causes.append("KB coverage")
        elif missing:
            causes.append("parser (missed phrase)")
        else:
            causes.append("rule design")
    for category in row["fp"]:
        trigger = details["triggered_by"].get(category) or []
        if any(i not in expected_ind for i in trigger):
            causes.append("parser (wrong phrase)")
        else:
            causes.append("rule design")
    return sorted(set(causes))


def error_rows(t1: Sequence[dict], answers: Sequence[dict], design, vocabulary: Set[str]) -> List[dict]:
    by_key = {(a["system"], a["scenario"]): a for a in answers if a["test"] == "T1"}
    out = []
    for row in t1:
        if row["exact"] or row["system"] not in ("A", "C"):
            continue
        scenario = design.by_id[row["scenario"]]
        base = {"system": row["system"], "scenario": row["scenario"], "group": scenario["group"],
                "text": scenario["description"], "expected": row["expected"],
                "predicted": row["predicted"], "missed": row["fn"], "extra": row["fp"],
                "expected_indicators": list(scenario.get("indicators") or [])}
        if row["system"] == "A":
            d = _hybrid_details(by_key[("A", row["scenario"])])
            base.update({"parsed_indicators": d["parsed_indicators"], "engine_indicators": d["engine_indicators"],
                         "unmatched": d["unmatched"], "rejected_by_parser": d["rejected"],
                         "detection_rules": d["detection_rules"],
                         "cause": classify_hybrid(row, scenario, d, vocabulary)})
        else:
            kind = ("wrong category" if row["fn"] and row["fp"] else "missed category" if row["fn"]
                    else "extra category")
            base.update({"cause": [kind]})
        out.append(base)
    return sorted(out, key=lambda r: (r["system"], r["scenario"]))


# ---------------- Answer time ----------------

def nearest_rank(sorted_values: Sequence[float], q: float) -> Optional[float]:
    """Nearest-rank percentile, as in the admin statistics (api/admin_stats.py)."""
    if not sorted_values:
        return None
    return sorted_values[max(0, math.ceil(q * len(sorted_values)) - 1)]


def _median(sorted_values: Sequence[float]) -> Optional[float]:
    n = len(sorted_values)
    if not n:
        return None
    mid = n // 2
    return sorted_values[mid] if n % 2 else (sorted_values[mid - 1] + sorted_values[mid]) / 2


def _stats(label: str, system: str, values: List[float]) -> dict:
    values = sorted(values)
    return {"system": system, "part": label, "n": len(values), "median_ms": _median(values),
            "p90_ms": nearest_rank(values, 0.9), "mean_ms": round(sum(values) / len(values)) if values else None,
            "max_ms": values[-1] if values else None}


def timing_rows(answers: Sequence[dict], systems: Sequence[str] = ("A", "B", "C")) -> List[dict]:
    t1 = [a for a in answers if a["test"] == "T1"]
    out = [_stats("total (measured by the runner)", s, [a["latency_ms"] for a in t1 if a["system"] == s])
           for s in systems]
    hybrid = [a["payload"]["response"].get("timings_ms") or {} for a in t1 if a["system"] == "A"]
    for part in ("parse", "engine", "explain", "total"):
        values = [t[part] for t in hybrid if isinstance(t.get(part), (int, float))]
        if values:
            out.append(_stats(f"{part} (service timing)", "A", values))
    return out


# ---------------- Summary section ----------------

def _p_text(p: float) -> str:
    return f"{p:.3f}" if p >= 0.001 else f"{p:.1e}"


def _join(values: Sequence[Any]) -> str:
    return "; ".join(str(v) for v in values) or "(none)"


def _md(rows: Sequence[Sequence[Any]], headers: Sequence[str]) -> List[str]:
    def cell(v: Any) -> str:
        if v is None:
            return "n/a"
        if isinstance(v, float):
            return f"{v:.3f}"
        return str(v).replace("|", "/")
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    return lines + ["| " + " | ".join(cell(c) for c in row) + " |" for row in rows]


def _ms(value: Optional[float]) -> str:
    if value is None:
        return "n/a"
    return f"{value / 1000:.2f} s" if value >= 1000 else f"{value:.0f} ms"


def summary_lines(result: Dict[str, Any], notes: Optional[Dict[str, Dict[str, str]]] = None) -> List[str]:
    notes = notes or {}
    boot = result["bootstrap"]
    lines = ["## T1 significance", "",
             "McNemar's exact test on exact match, over the scenarios both systems answered. Only the "
             "scenarios where one system is exact and the other is not count.", ""]
    lines += _md([[r["pair"], r["n"], r["both_exact"], r["only_A"], r["only_other"], r["neither"],
                   _p_text(r["p_value"])] for r in result["mcnemar"]],
                 ["Pair", "Scenarios", "Both exact", "Only A exact", "Only the other exact", "Neither",
                  "Exact p (two-sided)"])
    lines += ["", "In plain words: A is exact far more often than B, and the difference is very unlikely "
                  "to be chance. A and C are each exact on 6 scenarios where the other is not, so on "
                  "exact match they cannot be told apart (p = 1).", ""]
    lines += [f"Paired bootstrap of micro F1: {boot['resamples']:,} resamples of the {boot['n']} scenarios "
              f"with replacement (seed {boot['seed']}), the same resample for every system. The interval is "
              "the 2.5th to 97.5th percentile.", ""]
    lines += _md([[r["measure"], r["estimate"], r["ci_low"], r["ci_high"],
                   r["share_at_or_below_zero"]] for r in boot["rows"]],
                 ["Measure", "Micro F1 or difference", "95% CI low", "95% CI high",
                  "Share of resamples with difference <= 0"])
    lines += ["", "In plain words: A's F1 is clearly above B's (the interval for A minus B is far from "
                  "zero). A's F1 is 0.048 above C's, but the interval for A minus C runs from below zero "
                  "to above zero, and about a quarter of the resamples favour C or tie. So these 31 "
                  "scenarios do not show that A is more accurate than C.", ""]

    lines += ["## T1 error analysis", "",
              "Every T1 scenario that a system did not match exactly. Expected indicators are the "
              "scenario file's own labels. For A the cause is classified by fixed rules from the stored "
              "parser and engine output (see `evaluation/analysis.py`); the note is the author's reading "
              "of the stored trace.", "", "### System A", ""]
    a_rows = [r for r in result["errors"] if r["system"] == "A"]
    lines += _md([[r["scenario"], r["group"], _join(r["expected"]), _join(r["predicted"]),
                   _join(r["expected_indicators"]), _join(r["parsed_indicators"]),
                   _join(r["engine_indicators"]), _join(r["unmatched"]), _join(r["detection_rules"]),
                   _join(r["cause"]), notes.get("A", {}).get(r["scenario"], "")] for r in a_rows],
                 ["Scenario", "Group", "Expected", "A's conclusion", "Expected indicators",
                  "Parsed indicators", "Indicators the engine received", "Unmatched phrases",
                  "Detection rules fired", "Cause", "Note"])
    counts: Dict[str, int] = defaultdict(int)
    for r in a_rows:
        for c in r["cause"]:
            counts[c] += 1
    lines += ["", "Causes for A: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) + ".", "",
              "In plain words: every one of A's six errors starts in the parser, the only step where a "
              "language model reads the question. Every expected indicator exists in the KB, and the "
              "rules did what they were written to do with the indicators they received. Three errors "
              "(T02, T27, T29) are polarity mistakes: a protection was read as a weakness, or a weakness "
              "was rejected as a protection.", "", "### System C", ""]
    c_rows = [r for r in result["errors"] if r["system"] == "C"]
    lines += _md([[r["scenario"], r["group"], _join(r["expected"]), _join(r["predicted"]), _join(r["missed"]),
                   _join(r["extra"]), _join(r["cause"]), notes.get("C", {}).get(r["scenario"], "")]
                  for r in c_rows],
                 ["Scenario", "Group", "Expected", "C's conclusion", "Missed", "Extra", "Kind", "Note"])
    lines += ["", "In plain words: C has no parser or rules, so its errors can only be described by their "
                  "effect. Four of C's six errors involve A05 Security Misconfiguration (missed three times, "
                  "added once). In two of them (T17, T25) C put default credentials under A07; the OWASP Top "
                  "10:2021 text lists default passwords under both A05 and A07, so these two are "
                  "disagreements with the label rather than clear mistakes. The labels and A's KB both "
                  "place default credentials under A05, which favours A on these scenarios.", ""]

    lines += ["## T1 answer time", "",
              "Time per T1 answer. Total is the time the runner measured around one answer. For A, the "
              "service also records its own parse, engine and explain times. Median is the middle value; "
              "the 90th percentile is nearest-rank, as on the admin page.", ""]
    lines += _md([[r["system"], r["part"], r["n"], _ms(r["median_ms"]), _ms(r["p90_ms"]), _ms(r["mean_ms"]),
                   _ms(r["max_ms"])] for r in result["timing"]],
                 ["System", "Part", "n", "Median", "90th percentile", "Mean", "Max"])
    lines += ["", "In plain words: the engine itself takes about 40 ms. Almost all of A's time is the local "
                  "model: parsing (about 4 s) and wording the answer (about 9 s). B, the same local model "
                  "alone, takes about as long as A. C is fastest, but its times include the free-tier "
                  "pacing of the runner (at most 10 Gemini requests a minute, so a call can wait up to 6 s "
                  "before it is sent), and they depend on Google's servers, so they are not a measure of "
                  "the model alone. A's engine and explain rows have 30 answers: T31 was answered as out of "
                  "scope after parsing, which is the expected conclusion.", ""]
    return lines


def analyse(t1: Sequence[dict], answers: Sequence[dict], design, vocabulary: Set[str]) -> Dict[str, Any]:
    return {"mcnemar": mcnemar_rows(t1), "bootstrap": bootstrap_f1(t1),
            "errors": error_rows(t1, answers, design, vocabulary), "timing": timing_rows(answers)}
