"""Print the texts the fact check rejected, from data/formatter_check_<provider>.json.

Run from the project root:
    python -m scripts.show_formatter_rejects
    python -m scripts.show_formatter_rejects --ids S02 S04
"""
import argparse
import json
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="slm")
    ap.add_argument("--ids", nargs="*")
    args = ap.parse_args()

    data = json.loads(Path(f"data/formatter_check_{args.provider}.json").read_text(encoding="utf-8"))
    for row in data["rows"]:
        if args.ids and row["id"] not in args.ids:
            continue
        if not args.ids and row["status"] != "FALLBACK":
            continue
        out = row["output"]
        findings = [(f["id"], f["name"]) for f in row["payload"]["findings"]]
        print(f"=== {row['id']}  findings {findings}")
        for i, (result, check) in enumerate(zip(out["model_results"], out["checks"]), 1):
            print(f"--- attempt {i}: {'; '.join(check['problems']) or 'passed'}")
            print(result.get("text") or f"(no text: {result.get('error')})")
        print()


if __name__ == "__main__":
    main()
