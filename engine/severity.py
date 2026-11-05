"""Task 2.8: Severity scoring.

Severity and confidence are kept SEPARATE, because they answer
different questions:
  - Severity:   how much damage can this weakness cause?
  - Confidence: how sure are we that the weakness exists?

Severity formula (deterministic and fully traceable):

  Step 1  Range. Each OWASP category has a CVSS range [low, high]
          from OWASPCategory.cvss_range in the KB.

  Step 2  Vulnerability score = midpoint of the range
              score = (low + high) / 2

  Step 3  Composite score = the highest vulnerability score.
          This follows the common worst-case practice, because one
          exploitable weakness is enough to compromise the system.

  Step 4  Label from the CVSS v3.1 qualitative rating scale (FIRST):
              0.0 NONE | 0.1-3.9 LOW | 4.0-6.9 MEDIUM
              7.0-8.9 HIGH | 9.0-10.0 CRITICAL

Confidence rule:
      HIGH    if a COMBINED rule (e.g. A03-C1) proved the vulnerability
      MEDIUM  if only SINGLE rules proved it

All scores are rounded half-up to one decimal place.
"""
import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Dict, List, Tuple

# Used only if a category has no readable cvss_range.
FALLBACK_RANGE = {
    "CRITICAL": ("9.0", "10.0"),
    "HIGH": ("7.0", "8.9"),
    "MEDIUM": ("4.0", "6.9"),
    "LOW": ("0.1", "3.9"),
}


def round1(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def cvss_label(score: Decimal) -> str:
    if score == 0:
        return "NONE"
    if score < Decimal("4.0"):
        return "LOW"
    if score < Decimal("7.0"):
        return "MEDIUM"
    if score < Decimal("9.0"):
        return "HIGH"
    return "CRITICAL"


def parse_range(cvss_range, severity_label) -> Tuple[Decimal, Decimal, str]:
    """Read '9.0-10.0' style text. Returns (low, high, source)."""
    numbers = re.findall(r"\d+(?:\.\d+)?", str(cvss_range or ""))
    if len(numbers) >= 2:
        low, high = sorted([Decimal(numbers[0]), Decimal(numbers[1])])
        return low, high, "cvss_range"
    if len(numbers) == 1:
        value = Decimal(numbers[0])
        return value, value, "cvss_range"
    low, high = FALLBACK_RANGE.get(str(severity_label).upper(), ("0.0", "0.0"))
    return Decimal(low), Decimal(high), "fallback"


def confidence(rule_ids: List[str]) -> str:
    return "HIGH" if any("-C" in r for r in rule_ids) else "MEDIUM"


def score_vulnerabilities(kb, detected_by: Dict[str, List[str]]) -> dict:
    """detected_by maps each confirmed category to the rule IDs that proved it."""
    per_vuln = {}
    for v in sorted(detected_by):
        category = kb.categories[v]
        low, high, source = parse_range(category.get("cvss_range"), category.get("severity"))
        score = round1((low + high) / 2)
        per_vuln[v] = {
            "range": f"{low}-{high}",
            "range_source": source,
            "score": float(score),
            "label": cvss_label(score),
            "confidence": confidence(detected_by[v]),
        }

    composite = max((Decimal(str(d["score"])) for d in per_vuln.values()), default=Decimal("0.0"))
    return {
        "composite_score": float(composite),
        "level": cvss_label(composite),
        "method": "score = midpoint of cvss_range; composite = max; CVSS v3.1 labels; "
                  "confidence HIGH if a combined rule fired, else MEDIUM",
        "per_vulnerability": per_vuln,
    }
