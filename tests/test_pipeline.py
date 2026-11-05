"""Tests for Task 2.11: pipeline entry point and output contract. No Neo4j needed.

Run from the project root:
    python -m pytest tests/test_pipeline.py -v
"""
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from engine.normaliser import Normaliser, load_synonyms
from engine.pipeline import Pipeline, to_llm_payload, to_text_report
from kb.loader import build_snapshot
from tests.test_loader import fake_rows

KB = build_snapshot(fake_rows())
PIPELINE = Pipeline(KB, Normaliser(
    ["unsanitised input", "raw sql query", "no parameterized", "no rate limiting"], load_synonyms()))

OUTPUT_SCHEMA = json.loads(Path("schema/output_schema.json").read_text(encoding="utf-8"))
PAYLOAD_SCHEMA = json.loads(Path("schema/llm_payload_schema.json").read_text(encoding="utf-8"))

INPUTS = [
    [],
    ["unsanitised input"],
    ["Unsanitized input", "no parameterised queries", "raw sql query"],
    ["no rate limting", "uses blockchain"],
    ["unsanitised input", "no rate limiting", "parameterized queries used"],
]


def test_schemas_are_valid_json_schema():
    Draft202012Validator.check_schema(OUTPUT_SCHEMA)
    Draft202012Validator.check_schema(PAYLOAD_SCHEMA)


@pytest.mark.parametrize("raw", INPUTS)
def test_result_matches_output_schema(raw):
    Draft202012Validator(OUTPUT_SCHEMA).validate(PIPELINE.analyse(raw))


@pytest.mark.parametrize("raw", INPUTS)
def test_payload_matches_payload_schema(raw):
    Draft202012Validator(PAYLOAD_SCHEMA).validate(to_llm_payload(PIPELINE.analyse(raw)))


def test_normalisation_is_recorded():
    result = PIPELINE.analyse(["Unsanitized input", "no rate limting"])
    methods = {n["raw"]: n["method"] for n in result["input"]["normalisation"]}
    assert methods == {"Unsanitized input": "SYNONYM", "no rate limting": "FUZZY"}


def test_payload_contains_no_trace_or_cve_text():
    payload = to_llm_payload(PIPELINE.analyse(["unsanitised input"]))
    text = json.dumps(payload)
    assert "trace" not in payload and "explanation" not in payload
    assert payload["findings"][0]["related_cves"] == ["CVE-2024-0001", "CVE-2023-0002", "CVE-2022-0003"]
    assert "description" not in text


def test_payload_is_smaller_than_result():
    result = PIPELINE.analyse(["unsanitised input", "no rate limiting"])
    assert len(json.dumps(to_llm_payload(result))) < len(json.dumps(result)) / 3


def test_text_report_uses_only_payload_facts():
    payload = to_llm_payload(PIPELINE.analyse(["unsanitised input", "no rate limiting"]))
    report = to_text_report(payload)
    assert "Overall severity: CRITICAL" in report
    assert "Injection (A03)" in report and "Authentication Failures (A07)" in report
    assert "Rule path: [A03-R4] -> [A07-R3]" in report


def test_empty_report():
    assert to_text_report(to_llm_payload(PIPELINE.analyse([]))).startswith("No vulnerability")


def test_analyse_is_deterministic():
    raw = ["Unsanitized input", "no rate limting", "raw sql query"]
    assert len({PIPELINE.analyse(raw)["result_hash"] for _ in range(5)}) == 1
