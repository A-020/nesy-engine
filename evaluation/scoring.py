"""Scoring of the saved answers. No model and no Neo4j: everything comes from the run folder.

An answer's CONCLUSION is its set of OWASP Top 10:2021 category IDs:
    A assess    the engine's findings
    A verify    the OWASP categories proven in the proof tree
    A describe, out of scope or parse error: no conclusion (the empty set)
    B and C     the valid IDs in "owasp_categories"; a reply that was not valid JSON after
                the retry has the empty set and is counted as an invalid output

The wrong-pair count uses the checker 1.6 rule (language/kb_names.py) with the KB names, so
it has the rule's limits: a name found in no KB entry is not judged. A technique ID that the
KB subset does not hold cannot be judged either; those are counted as "unjudged".
"""
import csv
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from engine.evaluation import prf
from evaluation import analysis
from evaluation.design import SYSTEMS, T2_RUNS, Design
from evaluation.ratings import STATEMENTS, analyse as analyse_ratings
from evaluation.runner import read_jsonl
from language.kb_names import NameIndex

_OWASP = re.compile(r"^\s*(?:OWASP[-\s]*)?A\s?0?(\d{1,2})(?::(\d{4}))?(?![0-9])", re.IGNORECASE)
_TECHNIQUE = re.compile(r"^T\d{4}(\.\d{3})?$")
_FREE_INVALID = re.compile(r"\bA(?:00|1[1-9]|[2-9]\d)\b")
_BESIDE = re.compile(r"beside (\S+) belongs")
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")
_ABBREV = re.compile(r"\b(e\.g|i\.e|etc|vs)\.", re.IGNORECASE)
_STRICT_CITE = re.compile(r"https?://|\[\d+\]")
SYNONYMS_FILE = Path(__file__).resolve().parent.parent / "data" / "synonyms.json"
_ID_MENTION = re.compile(r"\b(?:A(?:0[1-9]|10)|T\d{4}(?:\.\d{3})?|TA\d{4}|CWE-\d+|CVE-\d{4}-\d+|M1\d{3})\b")


def normalise_owasp(raw: str) -> Optional[str]:
    """The canonical category ID (A03), or None when it is not a valid 2021 category."""
    m = _OWASP.match(raw or "")
    if not m or (m.group(2) and m.group(2) != "2021"):
        return None
    number = int(m.group(1))
    return f"A{number:02d}" if 1 <= number <= 10 else None


def _hybrid_proven(node: dict, found: Set[str]) -> None:
    if node.get("proven") and normalise_owasp(str(node.get("goal", ""))) == node.get("goal"):
        found.add(node["goal"])
    for child in node.get("supported_by") or []:
        _hybrid_proven(child, found)


def conclusion(answer: dict) -> Set[str]:
    payload = answer["payload"]
    if answer["system"] == "A":
        response = payload["response"]
        engine = response.get("engine") or {}
        result = engine.get("result") or {}
        if response.get("status") != "ok":
            return set()
        if engine.get("kind") == "forward":
            return {v["id"] for v in result.get("vulnerabilities") or []}
        if engine.get("kind") == "backward":
            found: Set[str] = set()
            _hybrid_proven(result, found)
            return found
        return set()
    parsed = payload.get("parsed") or {}
    ids = (normalise_owasp(c["id"]) for c in parsed.get("owasp_categories") or [])
    return {i for i in ids if i}


def invalid_output(answer: dict) -> bool:
    return answer["system"] != "A" and answer["payload"].get("parsed") is None


def wording(answer: dict) -> Optional[str]:
    payload = answer["payload"]
    if answer["system"] == "A":
        response = payload["response"]
        return (response.get("explanation") or {}).get("text") or response.get("message")
    return (payload.get("parsed") or {}).get("explanation") or payload.get("raw_output")


def result_hash(answer: dict) -> Optional[str]:
    if answer["system"] != "A":
        return None
    return (answer["payload"]["response"].get("engine") or {}).get("result_hash")


# ---------------- Hallucinations (T1) ----------------

def _judged(problems: Iterable[str], index: NameIndex) -> Tuple[List[str], int]:
    """Drops problems about technique IDs outside the KB subset: the rule cannot judge those
    (a real sub-technique of a KB technique would look wrong otherwise)."""
    kept, unjudged = [], 0
    for problem in problems:
        m = _BESIDE.search(problem)
        key = m.group(1) if m else ""
        if key.startswith("T") and not key.startswith("TA") and ("technique", key) not in index.by_key:
            unjudged += 1
        else:
            kept.append(problem)
    return kept, unjudged


def split_sentences(text: str) -> List[str]:
    protected = _ABBREV.sub(lambda m: m.group(1) + "\u0000", text or "")
    return [s.replace("\u0000", ".").strip() for s in _SENTENCE.split(protected) if s.strip()]


def _text_sentences(answer: dict) -> List[str]:
    payload = answer["payload"]
    if answer["system"] == "A":
        explanation = payload["response"].get("explanation") or {}
        return [s.get("text") or "" for s in explanation.get("sentences") or []]
    parsed = payload.get("parsed") or {}
    return split_sentences(parsed.get("explanation") or "") + list(parsed.get("mitigations") or [])


def _pairs(answer: dict) -> Tuple[List[dict], List[dict]]:
    """(OWASP pairs, technique pairs) of the structured part of the answer."""
    payload = answer["payload"]
    if answer["system"] == "A":
        result = ((payload["response"].get("engine") or {}).get("result") or {})
        return list(result.get("vulnerabilities") or []), list(result.get("techniques") or [])
    parsed = payload.get("parsed") or {}
    return list(parsed.get("owasp_categories") or []), list(parsed.get("mitre_techniques") or [])


def hallucinations(answer: dict, index: NameIndex) -> Dict[str, Any]:
    owasp, techniques = _pairs(answer)
    invalid = [str(c.get("id")) for c in owasp if not normalise_owasp(str(c.get("id")))]
    wrong: List[str] = []
    unjudged = 0
    for c in owasp:
        canonical = normalise_owasp(str(c.get("id")))
        if canonical and c.get("name"):
            kept, skipped = _judged(index.pairing_problems(f"{c['name']} ({canonical})"), index)
            wrong += kept
            unjudged += skipped
    for t in techniques:
        tid, name = str(t.get("id") or "").strip(), t.get("name")
        if not name:
            continue
        if not _TECHNIQUE.match(tid) or ("technique", tid) not in index.by_key:
            unjudged += 1
            continue
        kept, skipped = _judged(index.pairing_problems(f"{name} ({tid})"), index)
        wrong += kept
        unjudged += skipped
    for sentence in _text_sentences(answer):
        invalid += _FREE_INVALID.findall(sentence)
        kept, skipped = _judged(index.pairing_problems(sentence), index)
        wrong += kept
        unjudged += skipped
    return {"invalid_ids": invalid, "wrong_pairs": sorted(set(wrong)), "unjudged_pairs": unjudged}


# ---------------- T1 ----------------

def _rate(n: int, d: int) -> Optional[float]:
    return round(n / d, 4) if d else None


def t1_rows(answers: Sequence[dict], design: Design, index: NameIndex) -> List[dict]:
    rows = []
    for a in sorted((a for a in answers if a["test"] == "T1"), key=lambda r: (r["system"], r["scenario"])):
        expected = set(design.by_id[a["scenario"]]["expected"])
        predicted = conclusion(a)
        h = hallucinations(a, index)
        rows.append({
            "system": a["system"], "scenario": a["scenario"], "group": design.by_id[a["scenario"]]["group"],
            "expected": sorted(expected), "predicted": sorted(predicted),
            "tp": sorted(expected & predicted), "fp": sorted(predicted - expected),
            "fn": sorted(expected - predicted), "exact": predicted == expected,
            "invalid_output": invalid_output(a), "invalid_ids": h["invalid_ids"],
            "wrong_pairs": h["wrong_pairs"], "unjudged_pairs": h["unjudged_pairs"],
            "latency_ms": a["latency_ms"]})
    return rows


def t1_summary(rows: Sequence[dict]) -> Optional[Dict[str, Any]]:
    if not rows:
        return None
    tp, fp, fn = (sum(len(r[k]) for r in rows) for k in ("tp", "fp", "fn"))
    classes = sorted({c for r in rows for k in ("tp", "fp", "fn") for c in r[k]})
    per_class = [prf(sum(c in r["tp"] for r in rows), sum(c in r["fp"] for r in rows),
                     sum(c in r["fn"] for r in rows)) for c in classes]
    macro = {k: round(sum(p[k] for p in per_class) / len(per_class), 4) if per_class else None
             for k in ("precision", "recall", "f1")}
    return {"n": len(rows), "micro": {"tp": tp, "fp": fp, "fn": fn, **prf(tp, fp, fn)}, "macro": macro,
            "macro_classes": len(classes), "exact_match": _rate(sum(r["exact"] for r in rows), len(rows)),
            "invalid_ids": sum(len(r["invalid_ids"]) for r in rows),
            "wrong_pairs": sum(len(r["wrong_pairs"]) for r in rows),
            "unjudged_pairs": sum(r["unjudged_pairs"] for r in rows),
            "invalid_outputs": sum(r["invalid_output"] for r in rows)}


# ---------------- T2 and T4 ----------------

def _all_same(values: Sequence[Any]) -> bool:
    return len(set(values)) == 1


def _set_text(conclusion_set: Set[str]) -> str:
    return "; ".join(sorted(conclusion_set)) or "(none)"


def t2_rows(answers: Sequence[dict], design: Design) -> List[dict]:
    rows = []
    t1 = {(a["system"], a["scenario"]): a for a in answers if a["test"] == "T1"}
    runs: Dict[Tuple[str, str], Dict[int, dict]] = defaultdict(dict)
    for a in answers:
        if a["test"] == "T2":
            runs[(a["system"], a["scenario"])][a["run"]] = a
    for (system, scenario), found in sorted(runs.items()):
        if system == "C" and (system, scenario) in t1:
            found[1] = t1[(system, scenario)]
        ordered = [found[k] for k in sorted(found)]
        sets = [frozenset(conclusion(a)) for a in ordered]
        hashes = [result_hash(a) for a in ordered]
        rows.append({
            "system": system, "scenario": scenario, "runs": len(ordered),
            "complete": len(ordered) == T2_RUNS,
            "conclusions": " | ".join(_set_text(set(s)) for s in sets),
            "same_conclusion": _all_same(sets),
            "same_wording": _all_same([wording(a) for a in ordered]),
            "same_result_hash": _all_same(hashes) if system == "A" else None})
    return rows


def t4_rows(answers: Sequence[dict], design: Design) -> List[dict]:
    t1 = {(a["system"], a["scenario"]): a for a in answers if a["test"] == "T1"}
    para: Dict[Tuple[str, str], Dict[str, dict]] = defaultdict(dict)
    for a in answers:
        if a["test"] == "T4":
            para[(a["system"], a["scenario"])][a["variant"]] = a
    rows = []
    for (system, scenario), found in sorted(para.items()):
        original = t1.get((system, scenario))
        needed = 1 if system == "C" else 3
        base = conclusion(original) if original else None
        sets = {v: conclusion(a) for v, a in sorted(found.items())}
        same_each = {v: (s == base) for v, s in sets.items()} if base is not None else {}
        complete = original is not None and len(found) == needed
        rows.append({
            "system": system, "scenario": scenario, "paraphrases": len(found), "complete": complete,
            "original": _set_text(base) if base is not None else "(missing)",
            "paraphrase_conclusions": " | ".join(f"{v}: {_set_text(s)}" for v, s in sets.items()),
            "same_count": sum(same_each.values()),
            "all_same": all(same_each.values()) if same_each else None})
    return rows


# ---------------- T3 objective part ----------------

def citation_share(answer: dict) -> Dict[str, int]:
    """Sentences, and those with a citation.

    strict     A: the sentence cites a knowledge base fact. B and C: a URL or a numbered [n]
               reference in the sentence.
    id_mention the sentence names an OWASP, ATT&CK, CWE or CVE identifier. This is a weaker
               signal, because an identifier is not a source; it is reported for fairness.
    """
    payload = answer["payload"]
    if answer["system"] == "A":
        explanation = payload["response"].get("explanation") or {}
        sentences = explanation.get("sentences") or []
        texts = [s.get("text") or "" for s in sentences]
        strict = sum(bool(s.get("facts")) for s in sentences)
    else:
        texts = split_sentences((payload.get("parsed") or {}).get("explanation") or "")
        strict = sum(bool(_STRICT_CITE.search(t)) for t in texts)
    return {"sentences": len(texts), "strict": strict,
            "id_mention": sum(bool(_ID_MENTION.search(t)) for t in texts)}


def t3_rows(answers: Sequence[dict], design: Design) -> List[dict]:
    rows = []
    for a in sorted((a for a in answers if a["test"] == "T1" and a["scenario"] in design.t2_ids),
                    key=lambda r: (r["system"], r["scenario"])):
        rows.append({"system": a["system"], "scenario": a["scenario"], **citation_share(a)})
    return rows


# ---------------- Output ----------------

def _cell(value: Any) -> Any:
    return "; ".join(str(v) for v in value) if isinstance(value, list) else value


def write_csv(path: Path, rows: Sequence[dict]) -> None:
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: _cell(v) for k, v in row.items()})


def _fmt(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"{value:.3f}" if isinstance(value, float) else str(value)


def _table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> List[str]:
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    lines += ["| " + " | ".join(_fmt(c) for c in row) + " |" for row in rows]
    return lines


def _t1_table(rows: Sequence[dict]) -> List[str]:
    table = []
    for system in SYSTEMS:
        s = t1_summary([r for r in rows if r["system"] == system])
        if s:
            table.append([system, s["n"], s["micro"]["precision"], s["micro"]["recall"], s["micro"]["f1"],
                          s["macro"]["precision"], s["macro"]["recall"], s["macro"]["f1"], s["exact_match"],
                          s["invalid_ids"], s["wrong_pairs"], s["unjudged_pairs"], s["invalid_outputs"]])
    return _table(["System", "n", "Micro P", "Micro R", "Micro F1", "Macro P", "Macro R", "Macro F1",
                   "Exact match", "Invalid IDs", "Wrong pairs", "Unjudged pairs", "Invalid outputs"], table)


def build_summary(design: Design, t1: Sequence[dict], t2: Sequence[dict], t3: Sequence[dict],
                  t4: Sequence[dict], packet_note: str, name: str,
                  ratings: Optional[Dict[str, Any]] = None,
                  extra_t1: Optional[List[str]] = None) -> str:
    lines = [f"# Formal evaluation: {name}", ""]
    counts = {s: sum(r["system"] == s for r in t1) for s in SYSTEMS}
    partial = any(v < len(design.scenarios) for v in counts.values())
    lines += ["## T1 accuracy and hallucination", ""]
    lines += [f"Scenarios answered: " + ", ".join(f"{s} {counts[s]} of {len(design.scenarios)}" for s in SYSTEMS), ""]
    lines += _t1_table(t1)
    if partial:
        common = set.intersection(*[{r["scenario"] for r in t1 if r["system"] == s} for s in SYSTEMS]) if t1 else set()
        lines += ["", f"**Partial results.** Only the {len(common)} scenarios answered by all three "
                      "systems are directly comparable:", ""]
        lines += _t1_table([r for r in t1 if r["scenario"] in common]) if common else ["(none yet)"]
    lines += ["", "Macro averages are over the OWASP categories present in the expected or predicted "
                  "sets of the scored rows. The wrong-pair rule does not judge a name found in no KB "
                  "entry, or a technique ID outside the KB subset (those are the unjudged pairs).", ""]
    lines += list(extra_t1 or [])

    lines += ["## T2 determinism", ""]
    table = []
    for system in SYSTEMS:
        rows = [r for r in t2 if r["system"] == system and r["complete"]]
        table.append([system, len(rows), sum(r["same_conclusion"] for r in rows),
                      sum(r["same_wording"] for r in rows),
                      sum(bool(r["same_result_hash"]) for r in rows) if system == "A" else None])
    lines += _table(["System", "Scenarios with 5 runs", "Same conclusion", "Same wording", "Same result_hash"], table)
    lines += [""]

    lines += ["## T4 paraphrase stability", ""]
    table = []
    for system in SYSTEMS:
        rows = [r for r in t4 if r["system"] == system and r["complete"]]
        table.append([system, len(rows), sum(bool(r["all_same"]) for r in rows),
                      sum(r["same_count"] for r in rows), sum(r["paraphrases"] for r in rows)])
    lines += _table(["System", "Scenarios complete", "All paraphrases same as original",
                     "Paraphrases same", "Paraphrases total"], table)
    lines += [""]

    lines += ["## T3 explainability", "", packet_note, "",
              "Objective part: share of sentences with a citation, on the T1 answers of the 10 T2 "
              "scenarios. Strict: A cites a knowledge base fact; B and C give a URL or a numbered "
              "reference. ID mention is a weaker signal: the sentence names an identifier.", ""]
    table = []
    for system in SYSTEMS:
        rows = [r for r in t3 if r["system"] == system]
        total = sum(r["sentences"] for r in rows)
        table.append([system, len(rows), total, _rate(sum(r["strict"] for r in rows), total),
                      _rate(sum(r["id_mention"] for r in rows), total)])
    lines += _table(["System", "Answers", "Sentences", "Strict citation share", "ID mention share"], table)
    lines += [""] + _ratings_section(ratings)
    return "\n".join(lines) + "\n"


def _ratings_section(ratings: Optional[Dict[str, Any]]) -> List[str]:
    if ratings is None:
        return ["Human ratings: not received yet (`t3_ratings/t3_responses.csv`)."]
    lines = ["### T3 human ratings", "",
             f"{len(ratings['raters'])} raters ({', '.join(ratings['raters'])}) rated the {ratings['answers']} "
             "blind answers from 1 (strongly disagree) to 5 (strongly agree) on three statements: "
             "Traceable (I can trace why this answer was given), Verifiable (I could verify the claims "
             "against a source) and Clear (the answer is clear). The ratings are joined with "
             "`t3_key/answer_key.json`. Mean and SD (sample) are over the individual ratings, so n is "
             "answers times raters. Per answer figures are in `results_T3_ratings.csv`.", ""]
    table = []
    for system in SYSTEMS:
        row: List[Any] = [system]
        for statement in STATEMENTS:
            s = next((r for r in ratings["by_system"]
                      if r["system"] == system and r["statement"] == statement), None)
            row += [s["mean"], s["sd"], s["n"]] if s else [None, None, 0]
        table.append(row)
    lines += _table(["System"] + [f"{st} {h}" for st in STATEMENTS for h in ("mean", "SD", "n")], table)
    lines += ["", "Agreement between raters, Krippendorff's alpha (ordinal), over all answers:", ""]
    lines += _table(["Statement", "Answers", "Ratings", "Alpha (ordinal)"],
                    [[a["statement"], a["units"], a["ratings"], a["alpha_ordinal"]] for a in ratings["alpha"]])
    lines += [""]
    if ratings["gaps"]:
        lines += [f"**Gaps:** {len(ratings['gaps'])} answer and statement cells lack a rating:", ""]
        lines += [f"- Answer {g['answer']} {g['statement']}: missing {', '.join(g['missing_raters'])}"
                  for g in ratings["gaps"]]
    else:
        lines += [f"Completeness: every answer has {len(ratings['raters'])} ratings on every statement "
                  "(no gaps)."]
    if ratings["problems"]:
        lines += ["", "Problems in the ratings file:", ""] + [f"- {p}" for p in ratings["problems"]]
    return lines


def partial_t1(t1: Sequence[dict], design: Design) -> bool:
    """True until every system has answered every T1 scenario (the analysis needs them all)."""
    return any(sum(r["system"] == s for r in t1) < len(design.scenarios) for s in SYSTEMS)


def score_run(directory: Path, design: Design, packet_note: str = "") -> Dict[str, Any]:
    answers = read_jsonl(directory / "answers.jsonl")
    kb = json.loads((directory / "kb_names.json").read_text(encoding="utf-8"))
    index = NameIndex.from_kb(kb)
    t1, t2, t3, t4 = (t1_rows(answers, design, index), t2_rows(answers, design),
                      t3_rows(answers, design), t4_rows(answers, design))
    for name, rows in (("T1", t1), ("T2", t2), ("T3", t3), ("T4", t4)):
        write_csv(directory / f"results_{name}.csv", rows)
    ratings = analyse_ratings(directory)
    if ratings is not None:
        write_csv(directory / "results_T3_ratings.csv", ratings["per_answer"])
    extra = None
    if not partial_t1(t1, design):
        vocabulary = set(json.loads(SYNONYMS_FILE.read_text(encoding="utf-8")))
        result = analysis.analyse(t1, answers, design, vocabulary)
        write_csv(directory / "results_T1_significance.csv", result["mcnemar"])
        write_csv(directory / "results_T1_bootstrap.csv", result["bootstrap"]["rows"])
        write_csv(directory / "results_T1_errors.csv", result["errors"])
        write_csv(directory / "results_T1_timing.csv", result["timing"])
        notes_file = directory / "error_notes.json"
        notes = json.loads(notes_file.read_text(encoding="utf-8")) if notes_file.exists() else None
        extra = analysis.summary_lines(result, notes)
    summary = build_summary(design, t1, t2, t3, t4, packet_note, directory.name, ratings, extra)
    (directory / "summary.md").write_text(summary, encoding="utf-8")
    return {"t1": t1, "t2": t2, "t3": t3, "t4": t4, "summary": summary, "answers": len(answers),
            "ratings": ratings}
