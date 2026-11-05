"""Unit tests for Task 2.9 (CVE lookup and NVD parsing). No Neo4j or network needed.

Run from the project root:
    python -m pytest tests/test_cve_lookup.py -v
"""
from engine.cve_lookup import related_cves
from engine.forward_engine import infer
from kb.loader import build_snapshot
from scripts.refresh_cves import parse_cve
from tests.test_loader import fake_rows

KB = build_snapshot(fake_rows())


def test_cves_found_through_cwe():
    result = related_cves(KB, "A03")
    assert result["total"] == 3
    assert all(c["cwe"] == ["CWE-89"] for c in result["cves"])


def test_order_is_score_then_newest_then_id():
    ids = [c["id"] for c in related_cves(KB, "A03")["cves"]]
    assert ids == ["CVE-2024-0001", "CVE-2023-0002", "CVE-2022-0003"]


def test_limit():
    result = related_cves(KB, "A03", limit=1)
    assert result["total"] == 3 and result["shown"] == 1


def test_category_without_cwe_returns_empty():
    assert related_cves(KB, "A07") == {"total": 0, "shown": 0, "cves": []}


def test_cves_do_not_change_reasoning():
    """Removing every CVE must leave conclusions, trace and severity unchanged."""
    rows = fake_rows()
    rows["cves"] = []
    with_cves = infer(KB, ["unsanitised input", "no rate limiting"])
    without = infer(build_snapshot(rows), ["unsanitised input", "no rate limiting"])
    for key in ("vulnerabilities", "attack_chains", "severity", "trace", "rule_path"):
        assert with_cves[key] == without[key]


def test_result_includes_related_cves():
    result = infer(KB, ["unsanitised input"])
    assert result["related_cves"]["A03"]["cves"][0]["id"] == "CVE-2024-0001"


# ---------------- NVD API parsing (refresh script) ----------------
NVD_ITEM = {
    "cve": {
        "id": "CVE-2025-1234",
        "published": "2025-02-03T10:15:00.000",
        "descriptions": [{"lang": "es", "value": "x"}, {"lang": "en", "value": "SQL injection in login."}],
        "metrics": {
            "cvssMetricV31": [
                {"type": "Secondary", "cvssData": {"baseScore": 7.0, "baseSeverity": "HIGH"}},
                {"type": "Primary", "cvssData": {"baseScore": 9.8, "baseSeverity": "CRITICAL"}},
            ],
        },
    }
}


def test_parse_nvd_prefers_primary_v31_score():
    cve = parse_cve(NVD_ITEM)
    assert cve == {
        "id": "CVE-2025-1234",
        "description": "SQL injection in login.",
        "severity": "CRITICAL",
        "url": "https://nvd.nist.gov/vuln/detail/CVE-2025-1234",
        "published": "2025-02-03",
        "cvss_version": "3.1",
        "cvss_score": 9.8,
    }


def test_parse_nvd_falls_back_to_v2():
    item = {"cve": {"id": "CVE-2010-1", "published": "2010-01-01T00:00:00",
                    "descriptions": [{"lang": "en", "value": "old"}],
                    "metrics": {"cvssMetricV2": [{"type": "Primary", "baseSeverity": "MEDIUM",
                                                  "cvssData": {"baseScore": 5.0}}]}}}
    cve = parse_cve(item)
    assert (cve["cvss_version"], cve["cvss_score"], cve["severity"]) == ("2.0", 5.0, "MEDIUM")


def test_parse_nvd_skips_unscored_cve():
    assert parse_cve({"cve": {"id": "CVE-2026-9", "metrics": {}}}) is None
