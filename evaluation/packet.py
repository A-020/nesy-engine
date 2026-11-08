"""The blind T3 rating packet.

10 scenarios x 3 systems = 30 answers, in a random order with a fixed seed, labelled only
"Answer 1" to "Answer 30". Each answer is shown as a user would see it. The answer key is
written to a separate folder, so the rater can be given the packet alone.

Files:
    t3_packet/rating_packet.md   the answers
    t3_packet/rating_sheet.csv   one row per answer, three blank 1 to 5 columns
    t3_key/answer_key.json       answer number -> system and scenario (do not give to raters)

The packet is built only when all 30 answers exist.
"""
import csv
import json
import random
import re
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from api.answer_view import build_view
from evaluation.design import SYSTEMS, Design
from evaluation.runner import read_jsonl

PACKET_SEED = 20261108
QUESTIONS = ("I can trace why this answer was given",
             "I could verify the claims against a source",
             "The answer is clear")
# Words that would reveal the system. Reported at build time, never edited out silently.
_LEAKS = re.compile(r"qwen|gemini|ollama|\bsystem [ABC]\b", re.IGNORECASE)
_NO_ANSWER = "(The system did not return a usable answer.)"


def render_hybrid(response: Dict[str, Any]) -> str:
    """Summary with numbered source markers, the sources and the rule path, as in the interface."""
    view = build_view(response) or {}
    answer = view.get("answer") or {}
    sentences = answer.get("sentences") or []
    if view.get("status") != "ok" or not sentences:
        return view.get("message") or _NO_ANSWER

    cited = [c for c in view.get("sources") or [] if c.get("cited")]
    used = [c for c in view.get("sources") or [] if not c.get("cited")]
    lines: List[str] = ["**Summary**", ""]
    for number, sentence in enumerate(sentences, 1):
        marks = "".join(f"[{i}]" for i, c in enumerate(cited, 1) if number in (c.get("sentences") or []))
        lines.append(f"{sentence.get('text')}{' ' + marks if marks else ''}")
    if cited:
        lines += ["", "**Sources**", ""]
        lines += [f"{i}. {c['id']} {c['title']} ({c['publisher']}): {c['url']}" for i, c in enumerate(cited, 1)]
    if used:
        lines += ["", "**Also used by the engine**", ""]
        lines += [f"- {c['id']} {c['title']}: {c['url']}" for c in used]
    audit = view.get("audit") or {}
    verdict = view.get("verdict") or {}
    path = audit.get("rule_path") or ", ".join(verdict.get("proved_by") or [])
    if path:
        lines += ["", f"**Rule path:** {path}"]
    return "\n".join(lines)


def render_baseline(parsed: Any) -> str:
    if not parsed:
        return _NO_ANSWER
    lines = [parsed.get("explanation") or ""]
    for title, entries in (("OWASP Top 10:2021 categories", parsed.get("owasp_categories")),
                           ("MITRE ATT&CK techniques", parsed.get("mitre_techniques"))):
        if entries:
            lines += ["", f"**{title}**", ""] + [f"- {e['id']} {e['name']}" for e in entries]
    if parsed.get("mitigations"):
        lines += ["", "**Mitigations**", ""] + [f"- {m}" for m in parsed["mitigations"]]
    return "\n".join(lines)


def render(answer: dict) -> str:
    payload = answer["payload"]
    return render_hybrid(payload["response"]) if answer["system"] == "A" else render_baseline(payload.get("parsed"))


def missing_answers(answers: Sequence[dict], design: Design) -> List[Tuple[str, str]]:
    have = {(a["system"], a["scenario"]) for a in answers if a["test"] == "T1"}
    return [(system, sid) for sid in design.t2_ids for system in SYSTEMS if (system, sid) not in have]


def build_packet(directory: Path, design: Design) -> str:
    """Writes the packet, or returns a sentence saying what is still missing."""
    answers = read_jsonl(directory / "answers.jsonl")
    missing = missing_answers(answers, design)
    if missing:
        systems = sorted({m[0] for m in missing})
        return (f"Rating packet not built: {len(missing)} of 30 answers are missing "
                f"(systems {', '.join(systems)}). It is built when all 30 exist.")

    chosen = {(a["system"], a["scenario"]): a for a in answers if a["test"] == "T1"}
    order = sorted((sid, system) for sid in design.t2_ids for system in SYSTEMS)
    random.Random(PACKET_SEED).shuffle(order)

    packet = ["# Answer rating packet", "",
              "Each answer below replies to the question shown with it. Rate each answer from 1 "
              "(strongly disagree) to 5 (strongly agree) on the three statements in the rating sheet.", ""]
    key, leaks = {}, []
    for number, (sid, system) in enumerate(order, 1):
        body = render(chosen[(system, sid)])
        if _LEAKS.search(body):
            leaks.append(number)
        packet += [f"## Answer {number}", "", f"**Question:** {design.by_id[sid]['description']}", "", body, "", "---", ""]
        key[str(number)] = {"system": system, "scenario": sid}

    packet_dir, key_dir = directory / "t3_packet", directory / "t3_key"
    packet_dir.mkdir(exist_ok=True)
    key_dir.mkdir(exist_ok=True)
    (packet_dir / "rating_packet.md").write_text("\n".join(packet), encoding="utf-8")
    with open(packet_dir / "rating_sheet.csv", "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(["Answer", *QUESTIONS])
        for number in range(1, len(order) + 1):
            writer.writerow([f"Answer {number}", "", "", ""])
    (key_dir / "answer_key.json").write_text(
        json.dumps({"seed": PACKET_SEED, "answers": key}, indent=2), encoding="utf-8")

    note = (f"Blind rating packet built: {len(order)} answers (seed {PACKET_SEED}). "
            "The ratings are added by the raters.")
    if leaks:
        note += f" WARNING: answers {leaks} contain words that may reveal the system."
    return note
