"""Checker 1.6 replay: does the ID-name pairing rule change any Phase 3 result?

Run from the project root (Neo4j must be running; no model is called):
    python -m scripts.replay_checker

For every stored Phase 3 cited-formatter run (data/cited_check_*.json), every sentence the
model wrote is checked again with the SAME text, the SAME cited facts and the SAME fact list,
twice: with the current checker without the pairing rule, and with it. The KB names are the
real ones (Neo4j snapshot). Only the pairing rule differs, so any change in a verdict is caused
by checker 1.6 alone. The model is not called, so the wording cannot vary between the two.

Also confirms that the official OWASP and tactic names in language/kb_names.py equal the KB's.

Writes data/checker_replay_check-1.6.json.
"""
import glob
import json
from pathlib import Path

from engine.pipeline import Pipeline
from language import kb_names
from language.cited_formatter import CHECKER_VERSION, check_sentence
from language.facts import Fact

OUT = Path(f"data/checker_replay_{CHECKER_VERSION}.json")


def replay_file(path: str) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    rows, changed = data["rows"], []
    sentences = accepted_before = accepted_after = 0
    for row in rows:
        out = row["output"]
        facts = [Fact(**f) for f in out["facts"]]
        for c in out["checks"]:
            cited = [i for i in c["facts"] if i not in c.get("added_facts", [])]
            index = kb_names.current()
            saved = index.pairing_problems
            index.pairing_problems = lambda text: []            # the checker without rule 4
            before = check_sentence(c["text"], cited, facts)
            index.pairing_problems = saved
            after = check_sentence(c["text"], cited, facts)
            sentences += 1
            accepted_before += before.ok
            accepted_after += after.ok
            if before.ok != after.ok:
                changed.append({"scenario": row["id"], "text": c["text"],
                                "before": before.ok, "after": after.ok, "problems": after.problems})
    summary = data["summary"]
    return {"file": path, "set": Path(path).stem, "model": summary["provider"].get("model"),
            "checker_at_the_time": summary.get("checker_version"), "scenarios": len(rows),
            "model_sentences": sentences, "accepted_without_rule": accepted_before,
            "accepted_with_rule": accepted_after, "changed_verdicts": changed}


def main():
    kb = Pipeline.from_neo4j().kb
    index = kb_names.use_kb(kb)
    official = kb_names.NameIndex.official()
    mismatch = [cid for cid, cat in kb.categories.items() if kb_names.OWASP_2021.get(cid) != cat["name"]]
    print(f"KB names: {len(index.entries)} entries "
          f"({sum(e.kind == 'category' for e in index.entries)} categories, "
          f"{sum(e.kind == 'technique' for e in index.entries)} techniques, "
          f"{sum(e.kind == 'tactic' for e in index.entries)} tactics, "
          f"{sum(e.kind == 'cwe' for e in index.entries)} CWEs)")
    print(f"Official OWASP names equal the KB's: {not mismatch} {mismatch or ''}")
    unknown_tactics = sorted({t for ts in kb.tactics.values() for t in ts} - set(kb_names.TACTICS))
    print(f"KB tactics missing from the official table: {unknown_tactics or 'none'}")

    results = [replay_file(p) for p in sorted(glob.glob("data/cited_check_*.json"))]
    print(f"\n{'set':58} {'sent.':>5} {'acc. before':>11} {'acc. after':>10} {'changed':>7}")
    for r in results:
        print(f"{r['set']:58} {r['model_sentences']:5} {r['accepted_without_rule']:11} "
              f"{r['accepted_with_rule']:10} {len(r['changed_verdicts']):7}")
        for c in r["changed_verdicts"]:
            print(f"    {c['scenario']}: {c['text']}\n        {c['problems']}")
    OUT.write_text(json.dumps({"checker": CHECKER_VERSION, "official_names_match_kb": not mismatch,
                               "kb_entries": len(index.entries), "official_entries": len(official.entries),
                               "results": results}, indent=2), encoding="utf-8")
    print(f"\nWritten: {OUT}")


if __name__ == "__main__":
    main()
