"""Task 4.9 tests: run export as CSV and JSON.

Runs are inserted directly with responses shaped like the real AskResponse
for each intent. No Neo4j, Ollama or Gemini is used.
"""
import csv
import io
import json
from datetime import datetime, timezone

import pytest

from api import run_export
from api.models import Run
from tests.test_api_messages import client_for, new_chat, send  # noqa: F401

VERSIONS = {"schema": "1.1", "parser_prompts": "1.3", "cite_prompt": "cite-1.3",
            "describe_prompt": "describe-1.0", "checker": "check-1.5"}
METRICS = {m: 1.0 for m in run_export.METRICS}
ROUTE = [{"stage": "parse", "mode": "slm", "used": "slm", "model": "qwen3:4b", "cached": False},
         {"stage": "format", "mode": "slm", "used": "slm", "model": "qwen3:4b", "cached": True}]


def assess_response(query="My login page has no rate limiting"):
    return {
        "status": "ok", "query": query, "mode": "slm", "intent": "assess",
        "parsed": {"indicators": ["no rate limit"]},
        "engine": {"kind": "forward", "result_hash": "h-assess", "result": {
            "input": {"indicators": ["has no rate limiting"], "unmatched": ["blue button"]},
            "vulnerabilities": [{"id": "A07", "name": "Identification and Authentication Failures",
                                 "detected_by": ["A07-R3", "A07-R2"]}],
            "severity": {"level": "HIGH", "composite_score": 7.5},
            "kb_fingerprint": "kb-1"}},
        "explanation": {"source": "model", "error_kind": None, "metrics": METRICS,
                        "sentences": [{"text": "A07 was detected.", "facts": ["F1"]}],
                        "facts": [{"id": "F1", "text": "A07 detected", "values": {"ids": ["A07"]}},
                                  {"id": "F2", "text": "path", "values": {"techniques": ["T1110"]}}]},
        "route": ROUTE, "timings_ms": {"parse": 10, "engine": 2, "explain": 30, "total": 42},
        "versions": VERSIONS,
        "context": {"carried": ["unsanitised input"], "added": ["has no rate limiting"],
                    "combined": ["has no rate limiting", "unsanitised input"]}}


def verify_response():
    return {
        "status": "ok", "query": "Is my app open to A03?", "mode": "llm", "intent": "verify",
        "goal": "A03", "parsed": {"indicators": ["unsanitised input"]},
        "engine": {"kind": "backward", "result_hash": "h-verify", "unmatched": [],
                   "result": {"goal": "A03", "type": "vulnerability", "proven": True,
                              "rules": [{"rule_id": "A03-R4", "satisfied": True},
                                        {"rule_id": "A03-R1", "satisfied": False}]}},
        "explanation": {"source": "fallback", "error_kind": "provider", "metrics": {},
                        "sentences": [], "facts": []},
        "route": [], "timings_ms": {"total": 5}, "versions": VERSIONS}


def describe_response():
    return {"status": "ok", "query": "What is A01?", "mode": "slm", "intent": "describe",
            "topic": "A01", "engine": {"kind": "lookup", "result_hash": "h-desc", "result": {}},
            "explanation": {"source": "model", "sentences": [], "facts": [], "metrics": {}},
            "route": [], "timings_ms": {"total": 3}, "versions": VERSIONS, "context": None}


def out_of_scope_response(query="nasi lemak recipe"):
    return {"status": "out_of_scope", "query": query, "mode": "slm", "intent": "out_of_scope",
            "message": "This system answers questions about web application security.",
            "explanation": None, "engine": None, "route": [], "timings_ms": {"total": 1},
            "versions": VERSIONS}


def make_run(response, day=5, hour=10, user_id=None):
    return Run(user_id=user_id, request_id="rid", query=response["query"], mode=response["mode"],
               status=response["status"], intent=response.get("intent"),
               result_hash=(response.get("engine") or {}).get("result_hash"),
               total_ms=response["timings_ms"].get("total"), response=response,
               created_at=datetime(2026, 11, day, hour, tzinfo=timezone.utc))


def add_runs(client, *runs):
    with client.app.state.db.session() as s:
        s.add_all(runs)
        s.commit()


def rows_of(text):
    return list(csv.DictReader(io.StringIO(text)))


# ---------------------------------------------------------------- summary rows

def test_assess_summary():
    row = run_export.summarise(make_run(assess_response()))
    assert row["created_at"] == "2026-11-05T10:00:00Z"
    assert row["indicators"] == "has no rate limiting; unsanitised input"     # context included
    assert row["context_carried"] == "unsanitised input"
    assert row["unmatched"] == "blue button"
    assert row["findings"] == "A07" and row["detection_rules"] == "A07-R2; A07-R3"
    assert row["severity_level"] == "HIGH" and row["composite_score"] == 7.5
    assert row["proven"] is None and row["kb_fingerprint"] == "kb-1"
    assert row["parse_model"] == "qwen3:4b" and row["format_used"] == "slm"
    assert row["format_cached"] is True and row["explanation_source"] == "model"
    assert row["sentences"] == 1 and row["acceptance_rate"] == 1.0
    assert row["total_ms"] == 42 and row["v_checker"] == "check-1.5"
    assert row["sources"] == 2 and row["cited_sources"] == 1
    assert list(row) == run_export.COLUMNS


def test_verify_summary():
    row = run_export.summarise(make_run(verify_response()))
    assert row["proven"] is True and row["goal"] == "A03"
    assert row["detection_rules"] == "A03-R4"                 # satisfied rules only
    assert row["findings"] == "" and row["explanation_source"] == "fallback"
    assert row["explanation_error"] == "provider" and row["indicators"] == "unsanitised input"


def test_describe_and_out_of_scope_summaries():
    d = run_export.summarise(make_run(describe_response()))
    assert d["topic"] == "A01" and d["findings"] == "" and d["proven"] is None
    o = run_export.summarise(make_run(out_of_scope_response()))
    assert o["sentences"] is None and o["sources"] == 0 and o["result_hash"] is None
    assert o["message"].startswith("This system answers")


# ---------------------------------------------------------------- CSV

def test_csv_header_and_rows():
    text = run_export.to_csv([make_run(assess_response()), make_run(verify_response())])
    rows = rows_of(text)
    assert list(rows[0]) == run_export.COLUMNS and len(rows) == 2
    assert rows[1]["proven"] == "True"


@pytest.mark.parametrize("query", ["=HYPERLINK(\"http://evil\")", "+1+1", "-2+3", "@SUM(A1)",
                                   "\tcmd"])
def test_csv_neutralises_formulas_but_json_keeps_the_text(query):
    run = make_run(out_of_scope_response(query))
    assert rows_of(run_export.to_csv([run]))[0]["query"] == "'" + query
    assert run_export.to_json_doc([run])["runs"][0]["summary"]["query"] == query


def test_json_doc_has_full_unchanged_response():
    resp = assess_response()
    doc = run_export.to_json_doc([make_run(resp)], {"mode": "slm", "intent": None})
    assert doc["count"] == 1 and doc["filters"] == {"mode": "slm"}
    assert doc["runs"][0]["response"] == resp and doc["columns"] == run_export.COLUMNS


# ---------------------------------------------------------------- the endpoint

def test_admin_downloads_csv(client_for):
    client = client_for()                                  # first user is admin
    add_runs(client, make_run(assess_response()), make_run(out_of_scope_response(), day=6))
    r = client.get("/api/admin/runs/export?format=csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"].startswith('attachment; filename="nesy_runs_')
    assert r.headers["x-run-count"] == "2"
    assert r.content.startswith(b"\xef\xbb\xbf")             # BOM for Excel
    rows = rows_of(r.content.decode("utf-8-sig"))
    assert [row["intent"] for row in rows] == ["assess", "out_of_scope"]   # oldest first


def test_admin_downloads_json(client_for):
    client = client_for()
    add_runs(client, make_run(verify_response()))
    r = client.get("/api/admin/runs/export?format=json")
    assert r.status_code == 200 and r.headers["content-type"] == "application/json"
    doc = r.json()
    assert doc["count"] == 1 and doc["runs"][0]["response"]["engine"]["kind"] == "backward"


def test_filters(client_for):
    client = client_for()
    add_runs(client, make_run(assess_response(), day=4), make_run(verify_response(), day=5),
             make_run(describe_response(), day=6))
    def count(q):
        return int(client.get(f"/api/admin/runs/export?format=csv&{q}").headers["x-run-count"])
    assert count("mode=llm") == 1
    assert count("intent=describe") == 1
    assert count("status=ok") == 3
    assert count("since=2026-11-05") == 2
    assert count("until=2026-11-05") == 1                   # exclusive
    assert count("since=2026-11-05&until=2026-11-06") == 1


def test_export_is_admin_only(client_for):
    client = client_for()                                  # admin
    client.post("/api/auth/logout")
    assert client.get("/api/admin/runs/export").json()["code"] == "not_signed_in"
    r = client.post("/api/auth/register", json={"email": "second@example.com",
                                                 "password": "secure123", "display_name": "B"})
    assert r.status_code == 201
    r = client.get("/api/admin/runs/export")
    assert r.status_code == 403 and r.json()["code"] == "forbidden"


@pytest.mark.parametrize("q", ["format=xlsx", "mode=gpt", "intent=hack", "since=yesterday"])
def test_bad_parameters_are_422(client_for, q):
    r = client_for().get(f"/api/admin/runs/export?{q}")
    assert r.status_code == 422 and r.json()["code"] == "validation_error"


def test_real_answer_is_exported_without_email(client_for):
    client = client_for()                                  # SERVICE_BACKEND=mock
    send(client, new_chat(client))
    r = client.get("/api/admin/runs/export?format=json")
    run = r.json()["runs"][0]["summary"]
    assert run["findings"] == "A07" and run["detection_rules"] == "A07-R2"
    assert run["user_id"] and "@example.com" not in r.text


# ---------------------------------------------------------------- the script

def test_script_writes_csv_and_json(tmp_path):
    from api.db import Database
    from scripts.export_runs import main
    url = f"sqlite:///{tmp_path / 'runs.db'}"
    db = Database(url)
    db.create_tables()
    with db.session() as s:
        s.add_all([make_run(assess_response()), make_run(verify_response(), day=6)])
        s.commit()
    db.dispose()
    out = tmp_path / "exports"
    assert main(["--db", url, "--out", str(out), "--name", "t", "--mode", "slm"]) == 0
    rows = rows_of((out / "t.csv").read_text(encoding="utf-8-sig"))
    doc = json.loads((out / "t.json").read_text(encoding="utf-8"))
    assert len(rows) == 1 and rows[0]["intent"] == "assess"
    assert doc["count"] == 1 and doc["filters"] == {"mode": "slm"}
