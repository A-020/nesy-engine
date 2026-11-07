"""Task 4.18: run statistics for the admin page.

Computed from the same summary rows as the run export (api/run_export.py),
so the page and the CSV always count the same way.

    {"runs", "by_mode", "by_intent", "by_status", "by_model", "by_source", "by_feedback",
     "latency_ms": {"mean", "median", "p90"},
     "checker": {"answers", "mean_acceptance_rate", "mean_final_coverage", "repaired_answers"},
     "users": {"total", "active", "admins"}, "chats"}

latency_ms covers answered runs (status ok). checker covers runs whose
explanation has formatter metrics (model-written answers).
"""
import math
from collections import Counter
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.models import Conversation, User
from api.run_export import select_runs, summarise


def _percentile(values: List[float], p: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    k = max(0, math.ceil(p * len(ordered)) - 1)       # nearest-rank method
    return float(ordered[k])


def _mean(values: List[float]) -> Optional[float]:
    return round(sum(values) / len(values), 4) if values else None


def compute_stats(db: Session, since: Optional[datetime] = None,
                  until: Optional[datetime] = None) -> Dict[str, Any]:
    rows = [summarise(r) for r in select_runs(db, since=since, until=until)]
    count = lambda key: dict(Counter(str(r[key]) for r in rows if r[key] is not None))  # noqa: E731

    times = [float(r["total_ms"]) for r in rows if r["status"] == "ok" and r["total_ms"] is not None]
    checked = [r for r in rows if isinstance(r.get("acceptance_rate"), (int, float))]
    models = Counter(str(r["format_model"] or r["parse_model"]) for r in rows
                     if r["format_model"] or r["parse_model"])

    return {
        "runs": len(rows),
        "by_mode": count("mode"),
        "by_intent": count("intent"),
        "by_status": count("status"),
        "by_model": dict(models),
        "by_source": count("explanation_source"),
        "by_feedback": count("feedback"),               # Task 4.19a: "up" and "down" only
        "latency_ms": {"mean": _mean(times), "median": _percentile(times, 0.5),
                       "p90": _percentile(times, 0.9)},
        "checker": {
            "answers": len(checked),
            "mean_acceptance_rate": _mean([float(r["acceptance_rate"]) for r in checked]),
            "mean_final_coverage": _mean([float(r["final_coverage"]) for r in checked
                                          if isinstance(r.get("final_coverage"), (int, float))]),
            "repaired_answers": sum(1 for r in checked if (r.get("repaired_facts") or 0) > 0),
        },
        "users": {
            "total": db.scalar(select(func.count()).select_from(User)) or 0,
            "active": db.scalar(select(func.count()).select_from(User).where(User.is_active)) or 0,
            "admins": db.scalar(select(func.count()).select_from(User)
                                .where(User.role == "admin", User.is_active)) or 0,
        },
        "chats": db.scalar(select(func.count()).select_from(Conversation)) or 0,
    }
