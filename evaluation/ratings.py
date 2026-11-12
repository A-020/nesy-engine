"""The human T3 ratings, joined with the answer key.

Input (in the run folder):
    t3_ratings/t3_responses.csv  a Google Forms export: one row per rater, a "Rater code" column,
                                 and one column per answer and statement, named like
                                 "Answer 7: your rating [Traceable: ...]". The form groups the
                                 answers by question, but each keeps its packet number.
    t3_key/answer_key.json       answer number -> system and scenario

Output: per system and statement the mean, the sample standard deviation and n (over the
individual ratings), Krippendorff's alpha per statement over all 30 answers, and a check that
every answer has a rating from every rater. Pure Python: the venv has no numpy.
"""
import csv
import json
import math
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

STATEMENTS = ("Traceable", "Verifiable", "Clear")
SCALE = (1, 2, 3, 4, 5)
RESPONSES = Path("t3_ratings") / "t3_responses.csv"
KEY = Path("t3_key") / "answer_key.json"
_COLUMN = re.compile(r"^\s*Answer\s+(\d+)\s*:.*\[\s*(Traceable|Verifiable|Clear)\s*:", re.IGNORECASE)


# ---------------- Krippendorff's alpha ----------------

def _delta(metric: str, c: float, k: float, totals: Dict[float, int], values: Sequence[float]) -> float:
    """Squared difference between two values (Krippendorff 2011, section E)."""
    if metric == "nominal":
        return 0.0 if c == k else 1.0
    if metric == "interval":
        return (c - k) ** 2
    if metric == "ordinal":
        low, high = min(c, k), max(c, k)
        between = sum(totals[g] for g in values if low <= g <= high)
        return (between - (totals[c] + totals[k]) / 2.0) ** 2
    raise ValueError(f"Unknown metric: {metric}")


def krippendorff_alpha(units: Sequence[Sequence[float]], metric: str = "ordinal") -> Optional[float]:
    """Alpha for a list of units, each the list of values the raters gave it (missing left out).

    Units with fewer than two values cannot be paired and are skipped. Returns None when there
    is no disagreement to expect (fewer than two values, or every value the same).
    """
    pairable = [list(u) for u in units if len(u) >= 2]
    coincidence: Dict[Tuple[float, float], float] = defaultdict(float)
    for unit in pairable:
        m = len(unit)
        for i, c in enumerate(unit):
            for j, k in enumerate(unit):
                if i != j:
                    coincidence[(c, k)] += 1.0 / (m - 1)
    totals: Dict[float, int] = defaultdict(int)
    for unit in pairable:
        for value in unit:
            totals[value] += 1
    n = sum(totals.values())
    values = sorted(totals)
    if n < 2 or len(values) < 2:
        return None
    observed = sum(o * _delta(metric, c, k, totals, values) for (c, k), o in coincidence.items()) / n
    expected = sum(totals[c] * totals[k] * _delta(metric, c, k, totals, values)
                   for c in values for k in values) / (n * (n - 1))
    return 1.0 - observed / expected


# ---------------- Reading and joining ----------------

def _mean_sd(values: Sequence[int]) -> Tuple[Optional[float], Optional[float]]:
    if not values:
        return None, None
    mean = sum(values) / len(values)
    if len(values) < 2:
        return mean, None
    return mean, math.sqrt(sum((v - mean) ** 2 for v in values) / (len(values) - 1))


def read_responses(path: Path) -> Dict[str, Any]:
    """Ratings as {(answer, statement): {rater: value}}, plus every problem found on the way."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.reader(fh))
    header, body = rows[0], [r for r in rows[1:] if any(cell.strip() for cell in r)]
    rater_col = next((i for i, h in enumerate(header) if h.strip().lower().startswith("rater code")), None)
    if rater_col is None:
        raise ValueError(f"No 'Rater code' column in {path}")
    columns: Dict[int, Tuple[int, str]] = {}
    problems: List[str] = []
    seen_columns = set()
    for i, h in enumerate(header):
        match = _COLUMN.match(h)
        if not match:
            continue
        key = (int(match.group(1)), match.group(2).capitalize())
        if key in seen_columns:
            problems.append(f"Answer {key[0]} {key[1]} has more than one column")
        seen_columns.add(key)
        columns[i] = key

    ratings: Dict[Tuple[int, str], Dict[str, int]] = defaultdict(dict)
    raters: List[str] = []
    for row in body:
        rater = row[rater_col].strip().upper() if rater_col < len(row) else ""
        if not rater:
            problems.append("A response has no rater code")
            continue
        if rater in raters:
            problems.append(f"Rater {rater} answered more than once; only the first response is used")
            continue
        raters.append(rater)
        for i, key in columns.items():
            cell = row[i].strip() if i < len(row) else ""
            if not cell:
                continue
            try:
                value = int(cell)
            except ValueError:
                value = None
            if value not in SCALE:
                problems.append(f"Rater {rater}, answer {key[0]} {key[1]}: '{cell}' is not 1 to 5")
                continue
            ratings[key][rater] = value
    return {"raters": raters, "columns": sorted(set(columns.values())), "ratings": ratings,
            "problems": problems}


def analyse(directory: Path) -> Optional[Dict[str, Any]]:
    """None when the ratings file is not there yet."""
    if not (directory / RESPONSES).exists():
        return None
    key = json.loads((directory / KEY).read_text(encoding="utf-8"))["answers"]
    data = read_responses(directory / RESPONSES)
    raters, ratings, problems = data["raters"], data["ratings"], list(data["problems"])
    answers = sorted(int(a) for a in key)

    gaps = []
    for answer in answers:
        for statement in STATEMENTS:
            missing = [r for r in raters if r not in ratings.get((answer, statement), {})]
            if missing:
                gaps.append({"answer": answer, "statement": statement, "missing_raters": missing})
    unknown = sorted({a for a, _ in data["columns"] if str(a) not in key})
    if unknown:
        problems.append(f"Answers {unknown} are in the form but not in the answer key; ignored")

    per_answer = []
    for answer in answers:
        info = key[str(answer)]
        for statement in STATEMENTS:
            given = ratings.get((answer, statement), {})
            mean, sd = _mean_sd(list(given.values()))
            per_answer.append({"answer": answer, "system": info["system"], "scenario": info["scenario"],
                               "statement": statement, "n": len(given), "mean": mean, "sd": sd,
                               **{r: given.get(r) for r in raters}})

    systems = sorted({v["system"] for v in key.values()})
    by_system = []
    for system in systems:
        for statement in STATEMENTS:
            values = [v for a in answers if key[str(a)]["system"] == system
                      for v in ratings.get((a, statement), {}).values()]
            mean, sd = _mean_sd(values)
            by_system.append({"system": system, "statement": statement, "n": len(values),
                              "answers": sum(key[str(a)]["system"] == system for a in answers),
                              "mean": mean, "sd": sd})

    alpha = []
    for statement in STATEMENTS:
        units = [list(ratings.get((a, statement), {}).values()) for a in answers]
        alpha.append({"statement": statement, "units": sum(len(u) >= 2 for u in units),
                      "ratings": sum(len(u) for u in units),
                      "alpha_ordinal": krippendorff_alpha(units, "ordinal")})
    return {"raters": raters, "answers": len(answers), "gaps": gaps, "problems": problems,
            "per_answer": per_answer, "by_system": by_system, "alpha": alpha}
