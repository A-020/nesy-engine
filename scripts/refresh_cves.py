"""Task 2.9: Refresh CVE records from the NIST NVD API (offline step).

This script is the ONLY place that calls the NVD API. Run it manually
when you want newer CVEs. Inference never calls the API.

For each CWE in the KB, it downloads recent CVEs and MERGEs them into
Neo4j using the same properties as Phase 1:
    (:CVE {id, description, severity, url, published, cvss_version, cvss_score})
    (:CVE)-[:HAS_WEAKNESS]->(:CWE)

Run from the project root:
    python -m scripts.refresh_cves --dry-run              # preview only
    python -m scripts.refresh_cves                        # write to Neo4j
    python -m scripts.refresh_cves --cwe CWE-89 --per-cwe 10

Optional: put NVD_API_KEY=... in .env for a higher rate limit.
After a refresh, the KB fingerprint changes. Record the new one.
"""
import argparse
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

from kb.connection import NEO4J_DATABASE, get_driver, run_query

NVD_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
SLEEP_NO_KEY = 6.5     # NVD allows 5 requests per 30 seconds without a key
SLEEP_WITH_KEY = 0.7   # and 50 requests per 30 seconds with a key

MERGE_CVE = """
MERGE (cv:CVE {id: $id})
SET cv.description = $description,
    cv.severity = $severity,
    cv.url = $url,
    cv.published = date($published),
    cv.cvss_version = $cvss_version,
    cv.cvss_score = $cvss_score
WITH cv
MATCH (w:CWE {id: $cwe})
MERGE (cv)-[:HAS_WEAKNESS]->(w)
"""


def parse_cve(item: dict):
    """Turn one NVD 'vulnerabilities' item into our CVE properties.
    Returns None if the CVE has no CVSS score yet."""
    cve = item.get("cve", {})
    metrics = cve.get("metrics", {})
    for key, version in (("cvssMetricV31", "3.1"), ("cvssMetricV30", "3.0"), ("cvssMetricV2", "2.0")):
        entries = metrics.get(key) or []
        if not entries:
            continue
        # Prefer the score published by NVD itself.
        entry = next((e for e in entries if e.get("type") == "Primary"), entries[0])
        data = entry.get("cvssData", {})
        severity = data.get("baseSeverity") or entry.get("baseSeverity")
        description = next((d["value"] for d in cve.get("descriptions", []) if d.get("lang") == "en"), "")
        return {
            "id": cve["id"],
            "description": description,
            "severity": str(severity or "UNKNOWN").upper(),
            "url": f"https://nvd.nist.gov/vuln/detail/{cve['id']}",
            "published": cve.get("published", "")[:10],
            "cvss_version": version,
            "cvss_score": float(data.get("baseScore", 0.0)),
        }
    return None


def fetch_cves(cwe: str, per_cwe: int, api_key: str = None) -> list:
    params = urllib.parse.urlencode({"cweId": cwe, "resultsPerPage": per_cwe, "noRejected": ""})
    request = urllib.request.Request(f"{NVD_URL}?{params}")
    if api_key:
        request.add_header("apiKey", api_key)
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return [c for c in (parse_cve(i) for i in payload.get("vulnerabilities", [])) if c]


def main():
    parser = argparse.ArgumentParser(description="Refresh CVEs from NVD into Neo4j")
    parser.add_argument("--per-cwe", type=int, default=5, help="CVEs to fetch per CWE")
    parser.add_argument("--cwe", help="Refresh one CWE only, e.g. CWE-89")
    parser.add_argument("--dry-run", action="store_true", help="Show results without writing")
    args = parser.parse_args()

    api_key = os.getenv("NVD_API_KEY")
    pause = SLEEP_WITH_KEY if api_key else SLEEP_NO_KEY

    driver = get_driver()
    cwes = [args.cwe] if args.cwe else [
        r["cwe"] for r in run_query(driver, "MATCH (w:CWE) RETURN w.id AS cwe ORDER BY cwe")]
    print(f"Refreshing {len(cwes)} CWE(s), {args.per_cwe} CVE(s) each"
          f"{' (dry run)' if args.dry_run else ''}. API key: {'yes' if api_key else 'no'}\n")

    written = 0
    for index, cwe in enumerate(cwes, start=1):
        try:
            cves = fetch_cves(cwe, args.per_cwe, api_key)
        except urllib.error.HTTPError as error:
            print(f"[{index}/{len(cwes)}] {cwe}: HTTP {error.code}, skipped")
            time.sleep(pause)
            continue
        except urllib.error.URLError as error:
            print(f"[{index}/{len(cwes)}] {cwe}: network error ({error.reason}), skipped")
            continue

        print(f"[{index}/{len(cwes)}] {cwe}: {len(cves)} CVE(s)")
        for cve in cves:
            print(f"        {cve['id']}  {cve['cvss_score']} {cve['severity']}")
            if not args.dry_run:
                driver.execute_query(MERGE_CVE, {**cve, "cwe": cwe}, database_=NEO4J_DATABASE)
                written += 1
        time.sleep(pause)

    driver.close()
    print(f"\nDone. {written} CVE record(s) written." if not args.dry_run else "\nDry run complete.")
    if written:
        print("The KB fingerprint has changed. Run: python -m scripts.show_kb")


if __name__ == "__main__":
    main()
