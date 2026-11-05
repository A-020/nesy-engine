"""Task 4.9: admin endpoints. The admin page (Task 4.18) will add more here.

    GET /api/admin/runs/export?format=csv|json
                              &mode=slm|llm &intent=... &status=...
                              &since=2026-11-01 &until=2026-11-07

Admin only, because runs hold the questions of every user. The file is sent
as a download (Content-Disposition: attachment). See api/run_export.py for
the columns and the JSON layout.
"""
import json
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from api.db import get_db
from api.deps import require_admin
from api.models import User
from api import run_export

router = APIRouter(prefix="/admin", tags=["admin"])


def _utc(dt: Optional[datetime]) -> Optional[datetime]:
    """A date without a time zone is read as UTC."""
    if dt is not None and dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


@router.get("/runs/export")
def export_runs(format: Literal["csv", "json"] = "csv",
                mode: Optional[Literal["slm", "llm"]] = None,
                intent: Optional[Literal["assess", "verify", "describe", "out_of_scope"]] = None,
                status: Optional[str] = Query(default=None, max_length=20),
                since: Optional[datetime] = None, until: Optional[datetime] = None,
                admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> Response:
    since, until = _utc(since), _utc(until)
    runs = run_export.select_runs(db, mode=mode, intent=intent, status=status,
                                  since=since, until=until)
    headers = {"Content-Disposition": f'attachment; filename="{run_export.filename(format)}"',
               "X-Run-Count": str(len(runs))}
    if format == "csv":
        body = run_export.to_csv(runs).encode("utf-8-sig")
        return Response(body, media_type="text/csv; charset=utf-8", headers=headers)
    filters = {"mode": mode, "intent": intent, "status": status,
               "since": since.isoformat() if since else None,
               "until": until.isoformat() if until else None}
    body = json.dumps(run_export.to_json_doc(runs, filters), indent=2, default=str,
                      ensure_ascii=False).encode("utf-8")
    return Response(body, media_type="application/json", headers=headers)
