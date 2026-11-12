"""T3 human ratings: Krippendorff's alpha, reading the Google Forms export and the join with the key.

No model and no Neo4j.
"""
import csv
import json
from pathlib import Path

import pytest

from evaluation.ratings import STATEMENTS, analyse, krippendorff_alpha
from evaluation.scoring import _ratings_section

# Krippendorff (2011), "Computing Krippendorff's Alpha-Reliability", section E: 4 observers,
# 12 units, missing values left out. Published results: nominal 0.743, ordinal 0.815,
# interval 0.849.
REFERENCE = [[1, 1, 1], [2, 2, 3, 2], [3, 3, 3, 3], [3, 3, 3, 3], [2, 2, 2, 2], [1, 2, 3, 4],
             [4, 4, 4, 4], [1, 1, 2, 1], [2, 2, 2, 2], [5, 5, 5], [1, 1], [3]]


@pytest.mark.parametrize("metric, expected", [("nominal", 0.743), ("ordinal", 0.815), ("interval", 0.849)])
def test_alpha_matches_krippendorffs_published_example(metric, expected):
    assert krippendorff_alpha(REFERENCE, metric) == pytest.approx(expected, abs=0.0005)


def test_alpha_is_one_for_perfect_agreement_and_none_without_variation():
    assert krippendorff_alpha([[1, 1], [5, 5], [3, 3]]) == pytest.approx(1.0)
    assert krippendorff_alpha([[4, 4], [4, 4]]) is None
    assert krippendorff_alpha([[4], [5]]) is None


def test_ordinal_alpha_uses_rank_distances_not_values():
    # The same ranks, different spacing: ordinal alpha is unchanged, interval alpha is not.
    a = [[1, 2], [2, 3], [3, 3], [1, 1]]
    b = [[1, 2], [2, 9], [9, 9], [1, 1]]
    assert krippendorff_alpha(a, "ordinal") == pytest.approx(krippendorff_alpha(b, "ordinal"))
    assert krippendorff_alpha(a, "interval") != pytest.approx(krippendorff_alpha(b, "interval"))


TEXT = {"Traceable": "I can trace why this answer was given.",
        "Verifiable": "I could verify the claims against a source.",
        "Clear": "The answer is clear."}


def write_run(tmp_path: Path, rows, order=(2, 1, 3)) -> Path:
    """A run folder with a 3-answer key and a form export; columns grouped in `order`."""
    key = {"1": {"system": "A", "scenario": "T01"}, "2": {"system": "B", "scenario": "T01"},
           "3": {"system": "A", "scenario": "T04"}}
    (tmp_path / "t3_key").mkdir()
    (tmp_path / "t3_key" / "answer_key.json").write_text(json.dumps({"seed": 1, "answers": key}), encoding="utf-8")
    (tmp_path / "t3_ratings").mkdir()
    header = ["Timestamp", "Rater code (for example R1, R2 or R3)"]
    header += [f"Answer {a}: your rating [{s}: {TEXT[s]}]" for a in order for s in STATEMENTS]
    with open(tmp_path / "t3_ratings" / "t3_responses.csv", "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        for row in rows:
            writer.writerow(row)
    return tmp_path


def test_columns_are_matched_by_answer_number_not_by_position(tmp_path):
    # Form order 2, 1, 3. Answer 2 (system B) is rated 1, answers 1 and 3 (system A) are rated 5.
    run = write_run(tmp_path, [["t", "R1", 1, 1, 1, 5, 5, 5, 5, 5, 5],
                               ["t", "r2", 1, 1, 2, 5, 5, 4, 5, 5, 5]])
    result = analyse(run)
    assert result["raters"] == ["R1", "R2"]
    by = {(r["system"], r["statement"]): r for r in result["by_system"]}
    assert by[("A", "Traceable")]["mean"] == 5 and by[("A", "Traceable")]["n"] == 4
    assert by[("B", "Traceable")]["mean"] == 1 and by[("B", "Traceable")]["sd"] == 0
    assert by[("A", "Clear")]["mean"] == pytest.approx(4.75)
    assert by[("A", "Clear")]["sd"] == pytest.approx(0.5)  # sample SD of 5, 5, 4, 5
    assert by[("B", "Clear")]["n"] == 2
    assert result["gaps"] == [] and result["problems"] == []
    row = next(r for r in result["per_answer"] if r["answer"] == 2 and r["statement"] == "Clear")
    assert (row["system"], row["scenario"], row["R1"], row["R2"], row["mean"]) == ("B", "T01", 1, 2, 1.5)


def test_gaps_bad_values_and_repeated_raters_are_reported(tmp_path):
    run = write_run(tmp_path, [["t", "R1", 1, "", 1, 5, 5, 5, 5, 5, 5],
                               ["t", "R2", 1, 1, 1, "Agree", 5, 5, 5, 5, 7],
                               ["t", "R1", 3, 3, 3, 3, 3, 3, 3, 3, 3]])
    result = analyse(run)
    assert result["raters"] == ["R1", "R2"]
    gaps = {(g["answer"], g["statement"]): g["missing_raters"] for g in result["gaps"]}
    assert gaps == {(2, "Verifiable"): ["R1"], (1, "Traceable"): ["R2"], (3, "Clear"): ["R2"]}
    text = " ".join(result["problems"])
    assert "R1 answered more than once" in text
    assert "'Agree' is not 1 to 5" in text and "'7' is not 1 to 5" in text
    section = "\n".join(_ratings_section(result))
    assert "**Gaps:** 3" in section and "Answer 2 Verifiable: missing R1" in section


def test_alpha_per_statement_over_all_answers(tmp_path):
    run = write_run(tmp_path, [["t", "R1", 1, 1, 1, 5, 5, 5, 3, 3, 3],
                               ["t", "R2", 1, 2, 1, 5, 4, 5, 3, 3, 4]])
    alpha = {a["statement"]: a for a in analyse(run)["alpha"]}
    assert alpha["Traceable"]["alpha_ordinal"] == pytest.approx(1.0)
    assert alpha["Traceable"]["units"] == 3 and alpha["Traceable"]["ratings"] == 6
    units = {"Verifiable": [[5, 4], [1, 2], [3, 3]], "Clear": [[5, 5], [1, 1], [3, 4]]}
    for statement, expected_units in units.items():
        assert alpha[statement]["alpha_ordinal"] == pytest.approx(krippendorff_alpha(expected_units, "ordinal"))


def test_no_ratings_file_means_no_section(tmp_path):
    assert analyse(tmp_path) is None
    assert "not received yet" in _ratings_section(None)[0]
