"""Task 4.9: export stored runs for the evaluation (CSV and JSON).

Every answer the API gives is stored as a run with the full, unchanged
AskResponse (Task 4.2). This module turns runs into:

    CSV    one row per run, flat columns, for Excel and the report tables
    JSON   {"exported_at", "count", "filters", "columns", "runs": [
               {"summary": <the same row as the CSV>, "response": <full AskResponse>}]}

Both the admin endpoint (GET /api/admin/runs/export) and the command line
script (python -m scripts.export_runs) use this module, so they give the
same output.

Privacy: rows carry the user ID, never the email or display name.

CSV safety: a query typed by a user such as "=HYPERLINK(...)" would run as a
formula when the file is opened in Excel (CSV injection). Text cells that start
with = + - @ or a tab or carriage return get a leading apostrophe in the CSV
only. The JSON keeps the exact text.
"""
import csv
import io
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from api.models import Run
from api.sources import build_sources

METRICS = ("facts", "required_facts", "model_sentences", "accepted_sentences",
           "rejected_sentences", "acceptance_rate", "model_coverage", "final_coverage",
           "repaired_facts", "over_citation_rate", "completed_citations", "corrected_values",
           "model_words", "retried")
VERSIONS = ("schema", "parser_prompts", "cite_prompt", "describe_prompt", "checker")
TIMINGS = ("parse", "engine", "explain", "total")

COLUMNS = (
    ["run_id", "created_at", "user_id", "request_id", "mode", "status", "intent", "query",
     "goal", "topic", "indicators", "context_carried", "unmatched", "findings",
     "detection_rules", "severity_level", "composite_score", "proven", "result_hash",
     "kb_fingerprint", "parse_model", "format_used", "format_model", "format_cached",
     "explanation_source", "explanation_error", "sentences"]
    + list(METRICS)
    + [f"{t}_ms" for t in TIMINGS]
    + [f"v_{v}" for v in VERSIONS]
    + ["sources", "cited_sources", "message", "feedback"])

LIST_SEP = "; "
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


# ---------------------------------------------------------------- one run -> one row

def _join(items: Optional[Iterable[Any]]) -> str:
    return LIST_SEP.join(str(i) for i in items or [])


def _iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _step(route: List[Dict[str, Any]], stage: str) -> Dict[str, Any]:
    return next((s for s in route or [] if isinstance(s, dict) and s.get("stage") == stage), {})


def summarise(run: Run) -> Dict[str, Any]:
    """The flat summary of one run. Every value is a string, number, bool or None."""
    r: Dict[str, Any] = run.response or {}
    engine = r.get("engine") or {}
    kind = engine.get("kind")
    result = engine.get("result") or {}
    explanation = r.get("explanation") or {}
    metrics = explanation.get("metrics") or {}
    parsed = r.get("parsed") or {}
    context = r.get("context") or {}
    parse_step, format_step = _step(r.get("route"), "parse"), _step(r.get("route"), "format")
    timings = r.get("timings_ms") or {}
    versions = r.get("versions") or {}

    # Canonical indicators the engine reasoned over (context included), else the parser's.
    indicators = context.get("combined")
    if indicators is None:
        indicators = (result.get("input") or {}).get("indicators") if kind == "forward" else None
    if indicators is None:
        indicators = parsed.get("indicators")
    unmatched = ((result.get("input") or {}).get("unmatched") if kind == "forward"
                 else engine.get("unmatched"))

    findings, rules, level, score, proven = [], [], None, None, None
    if kind == "forward":
        vulns = result.get("vulnerabilities") or []
        findings = [v.get("id") for v in vulns]
        rules = sorted({rule for v in vulns for rule in v.get("detected_by") or []})
        level = (result.get("severity") or {}).get("level")
        score = (result.get("severity") or {}).get("composite_score")
    elif kind == "backward":
        proven = result.get("proven")
        rules = sorted({x.get("rule_id") for x in result.get("rules") or []
                        if x.get("satisfied") and x.get("rule_id")})

    sources = build_sources(r)
    row: Dict[str, Any] = {
        "run_id": run.id, "created_at": _iso(run.created_at), "user_id": run.user_id,
        "request_id": run.request_id, "mode": run.mode, "status": run.status,
        "intent": run.intent, "query": run.query, "goal": r.get("goal"), "topic": r.get("topic"),
        "indicators": _join(indicators), "context_carried": _join(context.get("carried")),
        "unmatched": _join(unmatched), "findings": _join(findings),
        "detection_rules": _join(rules), "severity_level": level, "composite_score": score,
        "proven": proven, "result_hash": run.result_hash,
        "kb_fingerprint": result.get("kb_fingerprint"),
        "parse_model": parse_step.get("model"), "format_used": format_step.get("used"),
        "format_model": format_step.get("model"), "format_cached": format_step.get("cached"),
        "explanation_source": explanation.get("source"),
        "explanation_error": explanation.get("error_kind"),
        "sentences": len(explanation.get("sentences") or []) if explanation else None,
    }
    row.update({m: metrics.get(m) for m in METRICS})
    row.update({f"{t}_ms": timings.get(t) for t in TIMINGS})
    row.update({f"v_{v}": versions.get(v) for v in VERSIONS})
    row.update({"sources": len(sources), "cited_sources": sum(1 for s in sources if s["cited"]),
                "message": r.get("message")})
    # Task 4.19a: the user's thumbs up or down ("up" | "down"), None when not rated.
    fb = getattr(run, "feedback", None)
    row["feedback"] = fb.rating if fb is not None else None
    return row


# ---------------------------------------------------------------- selecting runs

def select_runs(db: Session, mode: Optional[str] = None, intent: Optional[str] = None,
                status: Optional[str] = None, since: Optional[datetime] = None,
                until: Optional[datetime] = None) -> List[Run]:
    """Runs in time order, oldest first. `until` is exclusive."""
    q = select(Run)
    if mode:
        q = q.where(Run.mode == mode)
    if intent:
        q = q.where(Run.intent == intent)
    if status:
        q = q.where(Run.status == status)
    if since:
        q = q.where(Run.created_at >= since)
    if until:
        q = q.where(Run.created_at < until)
    return list(db.scalars(q.order_by(Run.created_at, Run.id)))


# ---------------------------------------------------------------- writers

def _csv_safe(value: Any) -> Any:
    if isinstance(value, str) and value.startswith(_FORMULA_START):
        return "'" + value
    return value


def to_csv(runs: Iterable[Run]) -> str:
    """CSV text. Write it with encoding "utf-8-sig" so Excel reads the characters correctly."""
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    for run in runs:
        writer.writerow({k: _csv_safe(v) for k, v in summarise(run).items()})
    return out.getvalue()


def to_json_doc(runs: Iterable[Run], filters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    items = [{"summary": summarise(run), "response": run.response} for run in runs]
    return {"exported_at": _iso(datetime.now(timezone.utc)), "count": len(items),
            "filters": {k: v for k, v in (filters or {}).items() if v is not None},
            "columns": COLUMNS, "runs": items}


def filename(fmt: str, now: Optional[datetime] = None) -> str:
    now = now or datetime.now(timezone.utc)
    return f"nesy_runs_{now.strftime('%Y%m%d-%H%M%S')}.{fmt}"
