"""Task 4.9: export stored runs to CSV and JSON for the evaluation chapter.

Run from the project root (the server does not need to be running):

    python -m scripts.export_runs
    python -m scripts.export_runs --mode slm --intent assess --since 2026-11-01
    python -m scripts.export_runs --out data/exports --name eval_week1

Writes <out>/<name>.csv (one row per run) and <out>/<name>.json (summary rows
plus the full, unchanged AskResponse of every run). The columns are listed in
api/run_export.py. Admins can download the same files from
GET /api/admin/runs/export?format=csv|json.
"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from api import run_export
from api.config import get_settings
from api.db import Database


def _date(text: Optional[str]) -> Optional[datetime]:
    if not text:
        return None
    dt = datetime.fromisoformat(text)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Export stored runs to CSV and JSON")
    parser.add_argument("--db", help="database URL (default: DATABASE_URL from .env)")
    parser.add_argument("--out", default="data/exports", help="output folder")
    parser.add_argument("--name", help="file name without extension (default: nesy_runs_<time>)")
    parser.add_argument("--mode", choices=["slm", "llm"])
    parser.add_argument("--intent", choices=["assess", "verify", "describe", "out_of_scope"])
    parser.add_argument("--status")
    parser.add_argument("--since", help="ISO date or time, inclusive (UTC if no zone)")
    parser.add_argument("--until", help="ISO date or time, exclusive (UTC if no zone)")
    args = parser.parse_args(argv)

    db = Database(args.db or get_settings().database_url)
    filters = {"mode": args.mode, "intent": args.intent, "status": args.status,
               "since": args.since, "until": args.until}
    try:
        with db.session() as s:
            runs = run_export.select_runs(s, mode=args.mode, intent=args.intent,
                                          status=args.status, since=_date(args.since),
                                          until=_date(args.until))
            csv_text = run_export.to_csv(runs)
            doc = run_export.to_json_doc(runs, filters)
    finally:
        db.dispose()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = args.name or run_export.filename("x").rsplit(".", 1)[0]
    csv_path, json_path = out / f"{stem}.csv", out / f"{stem}.json"
    # open(), not Path.write_text(newline=...): that argument needs Python 3.10.
    # newline="" stops Windows from turning "\n" into "\r\n" a second time.
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as fh:
        fh.write(csv_text)
    json_path.write_text(json.dumps(doc, indent=2, default=str, ensure_ascii=False),
                         encoding="utf-8")
    print(f"Exported {doc['count']} runs")
    print(f"  {csv_path}")
    print(f"  {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
