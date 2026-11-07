"""Tasks 4.9 and 4.18: admin endpoints. Every route needs an admin (403 otherwise).

    GET   /api/admin/runs/export?format=csv|json &mode= &intent= &status= &since= &until=
    GET   /api/admin/stats?since=&until=        run statistics (api/admin_stats.py)
    GET   /api/admin/users?q=&limit=&offset=    accounts, with their chat and run counts
    PATCH /api/admin/users/{id}                 {"role": "admin"|"user", "is_active": bool}

Admin only, because runs hold the questions of every user. The export is sent
as a download (Content-Disposition: attachment); see api/run_export.py.

Safeguards for account changes:
    - an admin cannot change their own account here (no accidental lock-out);
    - the last active administrator cannot be demoted or disabled.
A disabled account is locked out at once: get_current_user reloads the user
on every request (Task 4.3), so an existing session stops working.
"""
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status as http
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from api import run_export
from api.admin_stats import compute_stats
from api.db import get_db
from api.deps import require_admin
from api.models import Conversation, GeminiAccess, Run, User
from api.schemas import UserOut

router = APIRouter(prefix="/admin", tags=["admin"])


def _utc(dt: Optional[datetime]) -> Optional[datetime]:
    """A date without a time zone is read as UTC."""
    if dt is not None and dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


# ---------------------------------------------------------------- export (4.9)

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


# ---------------------------------------------------------------- statistics (4.18)

class Latency(BaseModel):
    mean: Optional[float] = None
    median: Optional[float] = None
    p90: Optional[float] = None


class CheckerStats(BaseModel):
    answers: int
    mean_acceptance_rate: Optional[float] = None
    mean_final_coverage: Optional[float] = None
    repaired_answers: int


class UserCounts(BaseModel):
    total: int
    active: int
    admins: int


class Stats(BaseModel):
    runs: int
    by_mode: Dict[str, int]
    by_intent: Dict[str, int]
    by_status: Dict[str, int]
    by_model: Dict[str, int]
    by_source: Dict[str, int]
    by_feedback: Dict[str, int]                 # Task 4.19a: thumbs up and down
    latency_ms: Latency
    checker: CheckerStats
    users: UserCounts
    chats: int


@router.get("/stats", response_model=Stats)
def stats(since: Optional[datetime] = None, until: Optional[datetime] = None,
          admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> Dict[str, Any]:
    return compute_stats(db, since=_utc(since), until=_utc(until))


# ---------------------------------------------------------------- users (4.18)

class AdminUserOut(UserOut):
    is_active: bool
    chats: int = 0
    runs: int = 0
    gemini: bool = False             # Task 4.20: may use Gemini (admins always may)


class AdminUserPage(BaseModel):
    items: List[AdminUserOut]
    total: int
    limit: int
    offset: int


class AdminUserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Optional[Literal["admin", "user"]] = None
    is_active: Optional[bool] = None
    gemini: Optional[bool] = None    # Task 4.20: approve or withdraw Gemini access

    @model_validator(mode="after")
    def _not_empty(self):
        if self.role is None and self.is_active is None and self.gemini is None:
            raise ValueError("Send a role, is_active, gemini, or a combination")
        return self


def _like(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _with_counts(db: Session, users: List[User]) -> List[Dict[str, Any]]:
    ids = [u.id for u in users]
    chats = dict(db.execute(select(Conversation.user_id, func.count()).where(
        Conversation.user_id.in_(ids)).group_by(Conversation.user_id)).all()) if ids else {}
    runs = dict(db.execute(select(Run.user_id, func.count()).where(
        Run.user_id.in_(ids)).group_by(Run.user_id)).all()) if ids else {}
    approved = set(db.scalars(select(GeminiAccess.user_id).where(GeminiAccess.user_id.in_(ids)))) if ids else set()
    return [{**UserOut.model_validate(u).model_dump(), "is_active": u.is_active,
             "chats": chats.get(u.id, 0), "runs": runs.get(u.id, 0),
             "gemini": u.role == "admin" or u.id in approved} for u in users]


@router.get("/users", response_model=AdminUserPage)
def list_users(q: Optional[str] = Query(default=None, max_length=100),
               limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0),
               admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> Dict[str, Any]:
    where = []
    if q and q.strip():
        pattern = _like(q.strip())
        where.append(or_(User.email.ilike(pattern, escape="\\"),
                         User.display_name.ilike(pattern, escape="\\")))
    total = db.scalar(select(func.count()).select_from(User).where(*where)) or 0
    users = list(db.scalars(select(User).where(*where)
                            .order_by(User.created_at, User.id).limit(limit).offset(offset)))
    return {"items": _with_counts(db, users), "total": total, "limit": limit, "offset": offset}


@router.patch("/users/{user_id}", response_model=AdminUserOut)
def update_user(user_id: str, body: AdminUserUpdate, admin: User = Depends(require_admin),
                db: Session = Depends(get_db)) -> Dict[str, Any]:
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(http.HTTP_404_NOT_FOUND, "User not found")
    if target.id == admin.id:
        raise HTTPException(http.HTTP_403_FORBIDDEN,
                            "You cannot change your own account here. Ask another administrator.")
    loses_admin = target.role == "admin" and target.is_active and (
        body.role == "user" or body.is_active is False)
    if loses_admin:
        others = db.scalar(select(func.count()).select_from(User).where(
            User.role == "admin", User.is_active, User.id != target.id)) or 0
        if others == 0:
            raise HTTPException(http.HTTP_409_CONFLICT,
                                "There must be at least one active administrator.")
    if body.gemini is False and (body.role or target.role) == "admin":
        raise HTTPException(http.HTTP_409_CONFLICT, "Administrators always have Gemini access.")
    if body.role is not None:
        target.role = body.role
    if body.is_active is not None:
        target.is_active = body.is_active
    if body.gemini is not None:                       # Task 4.20
        row = db.get(GeminiAccess, target.id)
        if body.gemini and row is None:
            db.add(GeminiAccess(user_id=target.id, granted_by=admin.id))
        elif not body.gemini and row is not None:
            db.delete(row)
    db.commit()
    return _with_counts(db, [target])[0]
