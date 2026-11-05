"""Task 2.4: Knowledge Base loader.

Reads the rules and graph links from Neo4j once at startup and turns
them into a read-only KnowledgeSnapshot for the inference engine.

Two design points support determinism (metric T2):
  1. Every query uses ORDER BY, and every list is sorted again in Python,
     because Neo4j does not guarantee result order.
  2. The snapshot has a fingerprint (SHA-256). If two runs report the
     same fingerprint, they reasoned over exactly the same knowledge.
"""
import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Tuple

# -----------------------------------------------------------------
# Cypher queries. One per piece of knowledge the engine needs.
# -----------------------------------------------------------------
QUERIES = {
    "categories": """
        MATCH (c:OWASPCategory)
        RETURN c.id AS id, c.name AS name, c.severity AS severity,
               c.cvss_range AS cvss_range
        ORDER BY id
    """,
    "detection_rules": """
        MATCH (r:Rule {rule_type: 'DETECTION'})-[:CONCLUDES]->(c:OWASPCategory)
        MATCH (r)-[:REQUIRES]->(i:Indicator)
        WITH r, c, i ORDER BY i.text
        RETURN r.rule_id AS rule_id, r.name AS name, r.salience AS salience,
               r.match_mode AS match_mode, c.id AS concludes,
               collect(i.text) AS requires
        ORDER BY rule_id
    """,
    "exploits": """
        MATCH (t:Technique)-[:EXPLOITS]->(c:OWASPCategory)
        RETURN c.id AS category, t.id AS technique
        ORDER BY category, technique
    """,
    "techniques": """
        MATCH (t:Technique)
        RETURN t.id AS id, t.name AS name, t.is_subtechnique AS is_sub
        ORDER BY id
    """,
    "tactics": """
        MATCH (t:Technique)-[:PART_OF_TACTIC]->(ta:Tactic)
        RETURN t.id AS technique, ta.name AS tactic
        ORDER BY technique, tactic
    """,
    "owasp_mitigations": """
        MATCH (c:OWASPCategory)-[:MITIGATED_BY]->(m:Mitigation)
        RETURN c.id AS category, m.text AS mitigation
        ORDER BY category, mitigation
    """,
    "mitre_mitigations": """
        MATCH (m:MitreMitigation)-[:MITIGATES]->(t:Technique)
        RETURN t.id AS technique, m.id AS id, m.name AS name
        ORDER BY technique, id
    """,
    "cwes": """
        MATCH (c:OWASPCategory)-[:MAPS_TO_CWE]->(w:CWE)
        RETURN c.id AS category, w.id AS cwe
        ORDER BY category, cwe
    """,
    "cves": """
        MATCH (cv:CVE)-[:HAS_WEAKNESS]->(w:CWE)
        RETURN cv.id AS id, w.id AS cwe, cv.cvss_score AS cvss_score,
               cv.severity AS severity, cv.cvss_version AS cvss_version,
               toString(cv.published) AS published,
               cv.description AS description, cv.url AS url
        ORDER BY id, cwe
    """,
}


@dataclass(frozen=True)
class DetectionRule:
    rule_id: str
    name: str
    salience: int
    match_mode: str
    concludes: str
    requires: Tuple[str, ...]


@dataclass
class KnowledgeSnapshot:
    categories: Dict[str, dict] = field(default_factory=dict)
    detection_rules: List[DetectionRule] = field(default_factory=list)
    exploits: Dict[str, List[str]] = field(default_factory=dict)          # category -> techniques
    techniques: Dict[str, dict] = field(default_factory=dict)            # technique -> details
    tactics: Dict[str, List[str]] = field(default_factory=dict)          # technique -> tactics
    owasp_mitigations: Dict[str, List[str]] = field(default_factory=dict)
    mitre_mitigations: Dict[str, List[dict]] = field(default_factory=dict)
    cwes: Dict[str, List[str]] = field(default_factory=dict)            # category -> CWEs
    cves_by_cwe: Dict[str, List[str]] = field(default_factory=dict)     # CWE -> CVE IDs
    cve_details: Dict[str, dict] = field(default_factory=dict)          # CVE ID -> details

    def fingerprint(self) -> str:
        """SHA-256 of the whole snapshot. Same knowledge gives the same hash."""
        payload = json.dumps(asdict(self), sort_keys=True, default=list)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def summary(self) -> Dict[str, int]:
        return {
            "categories": len(self.categories),
            "detection_rules": len(self.detection_rules),
            "single_rules": sum("-R" in r.rule_id for r in self.detection_rules),
            "combined_rules": sum("-C" in r.rule_id for r in self.detection_rules),
            "techniques": len(self.techniques),
            "exploits_links": sum(len(v) for v in self.exploits.values()),
            "tactic_links": sum(len(v) for v in self.tactics.values()),
            "owasp_mitigations": sum(len(v) for v in self.owasp_mitigations.values()),
            "mitre_mitigations": sum(len(v) for v in self.mitre_mitigations.values()),
            "cwe_links": sum(len(v) for v in self.cwes.values()),
            "cves": len(self.cve_details),
        }


def _group(rows, key, value):
    """Group rows into {key: sorted unique list of values}."""
    grouped: Dict[str, set] = {}
    for row in rows:
        grouped.setdefault(row[key], set()).add(row[value])
    return {k: sorted(v) for k, v in sorted(grouped.items())}


def build_snapshot(rows: Dict[str, list]) -> KnowledgeSnapshot:
    """Turn raw query rows into a snapshot. Pure function, easy to test."""
    snap = KnowledgeSnapshot()

    snap.categories = {
        r["id"]: {"name": r["name"], "severity": r["severity"], "cvss_range": r["cvss_range"]}
        for r in sorted(rows["categories"], key=lambda r: r["id"])
    }

    rules = [
        DetectionRule(
            rule_id=r["rule_id"],
            name=r["name"],
            salience=int(r["salience"]),
            match_mode=r["match_mode"],
            concludes=r["concludes"],
            requires=tuple(sorted(set(r["requires"]))),
        )
        for r in rows["detection_rules"]
    ]
    # Firing order: higher salience first, then rule_id. Never changes.
    snap.detection_rules = sorted(rules, key=lambda r: (-r.salience, r.rule_id))

    snap.exploits = _group(rows["exploits"], "category", "technique")
    snap.techniques = {
        r["id"]: {"name": r["name"], "is_subtechnique": r["is_sub"]}
        for r in sorted(rows["techniques"], key=lambda r: r["id"])
    }
    snap.tactics = _group(rows["tactics"], "technique", "tactic")
    snap.owasp_mitigations = _group(rows["owasp_mitigations"], "category", "mitigation")
    snap.cwes = _group(rows["cwes"], "category", "cwe")

    # CVEs are supporting evidence only. They are never used by a rule.
    cve_rows = rows.get("cves", [])
    snap.cves_by_cwe = _group(cve_rows, "cwe", "id")
    snap.cve_details = {
        r["id"]: {
            "cvss_score": float(r["cvss_score"]),
            "severity": r["severity"],
            "cvss_version": r["cvss_version"],
            "published": str(r["published"])[:10],
            "description": r["description"],
            "url": r["url"],
        }
        for r in sorted(cve_rows, key=lambda r: r["id"])
    }

    mitre: Dict[str, Dict[str, str]] = {}
    for r in rows["mitre_mitigations"]:
        mitre.setdefault(r["technique"], {})[r["id"]] = r["name"]
    snap.mitre_mitigations = {
        tech: [{"id": mid, "name": name} for mid, name in sorted(items.items())]
        for tech, items in sorted(mitre.items())
    }
    return snap


def validate(snap: KnowledgeSnapshot) -> List[str]:
    """Return a list of problems. An empty list means the KB is usable."""
    problems = []
    for rule in snap.detection_rules:
        if not rule.requires:
            problems.append(f"{rule.rule_id}: no conditions")
        if rule.concludes not in snap.categories:
            problems.append(f"{rule.rule_id}: unknown category {rule.concludes}")
    for category in snap.categories:
        if not any(r.concludes == category for r in snap.detection_rules):
            problems.append(f"{category}: no detection rules")
        if category not in snap.exploits:
            problems.append(f"{category}: no EXPLOITS link (attack chain will stop here)")
    for tech in sorted({t for ts in snap.exploits.values() for t in ts}):
        if tech not in snap.tactics:
            problems.append(f"{tech}: no PART_OF_TACTIC link")
    return problems


def load_kb(driver) -> KnowledgeSnapshot:
    """Run every query against Neo4j and build the snapshot."""
    from kb.connection import run_query

    rows = {name: run_query(driver, query) for name, query in QUERIES.items()}
    return build_snapshot(rows)
