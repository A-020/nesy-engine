"""Task 2.9: Related CVE lookup.

After reasoning is complete, each confirmed vulnerability is linked to
real CVE records stored in the KB:

    OWASPCategory -[:MAPS_TO_CWE]-> CWE <-[:HAS_WEAKNESS]- CVE

Design rules:
  1. CVEs are SUPPORTING EVIDENCE only. They never trigger a rule and
     never change a conclusion or a severity score.
  2. Only CVEs stored in Neo4j are used. The live NVD API is called only
     by scripts/refresh_cves.py, never during inference. So the same KB
     always gives the same CVE list, which preserves determinism.
  3. Order: highest CVSS score first, then newest, then CVE ID.
"""
from typing import Dict, List

DEFAULT_LIMIT = 5


def related_cves(kb, category: str, limit: int = DEFAULT_LIMIT) -> dict:
    """CVEs linked to one OWASP category through its CWEs."""
    matched_cwes: Dict[str, List[str]] = {}
    for cwe in kb.cwes.get(category, []):
        for cve_id in kb.cves_by_cwe.get(cwe, []):
            matched_cwes.setdefault(cve_id, []).append(cwe)

    ranked = sorted(
        matched_cwes,
        key=lambda c: (-kb.cve_details[c]["cvss_score"],
                       _negate_date(kb.cve_details[c]["published"]), c),
    )
    top = [{
        "id": c,
        "cvss_score": kb.cve_details[c]["cvss_score"],
        "severity": kb.cve_details[c]["severity"],
        "published": kb.cve_details[c]["published"],
        "cwe": sorted(matched_cwes[c]),
        "url": kb.cve_details[c]["url"],
        "description": _short(kb.cve_details[c]["description"]),
    } for c in ranked[:limit]]

    return {"total": len(ranked), "shown": len(top), "cves": top}


def related_cves_for_all(kb, categories: List[str], limit: int = DEFAULT_LIMIT) -> Dict[str, dict]:
    return {v: related_cves(kb, v, limit) for v in categories}


def _negate_date(iso_date: str) -> tuple:
    """Turn '2024-05-01' into a key that sorts newest first."""
    digits = [int(part) for part in iso_date.split("-") if part.isdigit()]
    return tuple(-d for d in digits)


def _short(text: str, limit: int = 160) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " ..."
