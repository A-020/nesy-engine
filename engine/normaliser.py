"""Task 2.3: Keyword normaliser.

Maps raw indicator text to the exact Indicator.text values in the KB.
Matching uses three tiers, tried in order:
    1. EXACT    the cleaned text equals a KB indicator
    2. SYNONYM  the cleaned text is a known variant in synonyms.json
    3. FUZZY    the text is a close typo (similarity >= FUZZY_CUTOFF)
Anything else is returned as unmatched. The normaliser never guesses.
"""
import json
import re
from dataclasses import dataclass
from difflib import SequenceMatcher, get_close_matches
from pathlib import Path
from typing import Dict, Iterable, List, Optional

SYNONYMS_FILE = Path(__file__).resolve().parent.parent / "data" / "synonyms.json"

FUZZY_CUTOFF = 0.85      # minimum similarity for a typo to be accepted
FUZZY_MIN_LENGTH = 6     # shorter terms (md5, idor, ssrf) need an exact match

# Negation guard: a fuzzy match is rejected if one side is negated and the
# other is not. Without it, "parameterized queries used" (a good practice)
# matched "parameterized queries not used" (a weakness) at 93% similarity.
NEGATION_WORDS = {"no", "not", "without", "missing", "lack", "disabled", "never", "none"}


def is_negated(text: str) -> bool:
    return any(word in NEGATION_WORDS for word in text.split())


@dataclass(frozen=True)
class MatchResult:
    """The outcome of normalising one raw indicator."""
    raw: str
    canonical: Optional[str]   # KB indicator text, or None if unmatched
    method: str                # EXACT, SYNONYM, FUZZY or UNMATCHED
    score: float               # 1.0 for EXACT and SYNONYM


def clean(text: str) -> str:
    """Lowercase, turn punctuation into spaces and collapse whitespace."""
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9\s-]", " ", text)
    text = text.replace("-", " ")
    return re.sub(r"\s+", " ", text).strip()


def load_synonyms(path: Path = SYNONYMS_FILE) -> Dict[str, List[str]]:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


class Normaliser:
    def __init__(self, canonical_terms: Iterable[str],
                 synonyms: Optional[Dict[str, List[str]]] = None):
        # Sorted so that every lookup happens in the same order.
        self.canonical = sorted({clean(term) for term in canonical_terms})
        canonical_set = set(self.canonical)

        # Map every cleaned variant to its canonical term.
        self.variant_to_canonical: Dict[str, str] = {}
        for term, variants in sorted((synonyms or {}).items()):
            term = clean(term)
            if term not in canonical_set:
                continue  # ignore synonyms for indicators not in the KB
            for variant in variants:
                self.variant_to_canonical.setdefault(clean(variant), term)

        # Candidates for fuzzy matching: canonical terms plus variants.
        self.fuzzy_pool = sorted(
            set(self.canonical) | set(self.variant_to_canonical)
        )

    def _resolve(self, text: str) -> str:
        return text if text in self.canonical else self.variant_to_canonical[text]

    def match(self, raw: str) -> MatchResult:
        text = clean(raw)

        if text in self.canonical:
            return MatchResult(raw, text, "EXACT", 1.0)

        if text in self.variant_to_canonical:
            return MatchResult(raw, self.variant_to_canonical[text], "SYNONYM", 1.0)

        if len(text) >= FUZZY_MIN_LENGTH:
            negated = is_negated(text)
            pool = [c for c in self.fuzzy_pool
                    if len(c) >= FUZZY_MIN_LENGTH and is_negated(c) == negated]
            best = get_close_matches(text, pool, n=1, cutoff=FUZZY_CUTOFF)
            if best:
                score = round(SequenceMatcher(None, text, best[0]).ratio(), 3)
                return MatchResult(raw, self._resolve(best[0]), "FUZZY", score)

        return MatchResult(raw, None, "UNMATCHED", 0.0)

    def normalise(self, raw_indicators: Iterable[str]) -> dict:
        """Normalise a list of raw indicators.

        Returns the matched canonical indicators (sorted, no duplicates),
        the unmatched inputs and the per-item match details for the audit trail.
        """
        results = [self.match(raw) for raw in raw_indicators]
        matched = sorted({r.canonical for r in results if r.canonical})
        unmatched = [r.raw for r in results if r.canonical is None]
        return {"indicators": matched, "unmatched": unmatched, "details": results}


def from_kb(driver) -> Normaliser:
    """Build a normaliser using the Indicator texts stored in Neo4j."""
    from kb.connection import run_query

    rows = run_query(driver, "MATCH (i:Indicator) RETURN i.text AS text ORDER BY text")
    return Normaliser([row["text"] for row in rows], load_synonyms())
