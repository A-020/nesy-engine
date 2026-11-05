"""Task 3.5B: Semantic mapper.

Closes the paraphrase gap: "nothing is logged" means `no logging`, but no
word matching can see that. The model labels each phrase with ONE term from
the KB indicator list, or "none".

Hallucination controls:
  1. Input:   only phrases that already passed the grounding check, so the
              model labels the user's words and cannot add new evidence.
  2. Output:  the schema allows only the KB terms and "none" (enum), so the
              model cannot name a weakness outside the KB.
  3. After:   a deterministic contradiction check rejects labels that flip
              meaning, such as "MFA is enabled" labelled `no mfa`.
Every label is recorded in the parser trace for the audit trail.
"""
from typing import Dict, List, Optional, Tuple

from language import prompts
from language.parser_words import NEGATION_WORDS, clean
from language.providers.base import LanguageProvider, Structured

NONE = "none"

# Words that state a weakness is absent or switched off.
NEGATIVE_CUES = NEGATION_WORDS | {
    "nobody", "nothing", "neither", "nor", "unlimited", "cannot", "fails", "failed",
    "doesn", "isn", "aren", "wasn", "weren", "don", "didn", "instead", "lacks", "lacking",
}
# Words that state a protection is in place. A phrase with one of these and
# no negative cue describes a good practice, so no weakness may be assigned.
PROTECTION_CUES = {
    "enabled", "enforced", "enforces", "implemented", "configured", "active", "applied",
    "required", "validated", "sanitised", "sanitized", "encrypted", "updated", "patched",
    "logged", "monitored", "hashed", "salted", "secured", "protected", "current",
}
PROTECTION_PHRASES = ("up to date", "in place", "turned on")
# Neutral usage words. They only count against negated terms such as
# `no parameterized` ("uses parameterized queries"), never against terms
# like `outdated library` ("uses an outdated library" is a real weakness).
USAGE_CUES = {"uses", "used", "use", "enforce"}


def _words(text: str) -> List[str]:
    return clean(text).split()


def contradiction(phrase: str, term: str) -> Optional[str]:
    """Return a reason if the label flips the phrase's meaning, else None.

    Case 1: the phrase states a protection is in place, with no negative
            word ("MFA is enabled", "All libraries are up to date"). No
            weakness term may be assigned.
    Case 2: the KB term is negated ("no parameterized") and the phrase only
            states use ("uses parameterized queries").
    Case 3: the KB term is not negated ("md5") but its own words appear in
            the phrase right after a negation ("not using md5").
    """
    words = _words(phrase)
    text = " ".join(words)
    term_words = term.split()
    term_negated = any(w in NEGATION_WORDS for w in term_words)
    has_negative = any(w in NEGATIVE_CUES for w in words)
    states_protection = (any(w in PROTECTION_CUES for w in words)
                         or any(p in text for p in PROTECTION_PHRASES))
    states_use = any(w in USAGE_CUES for w in words)

    if states_protection and not has_negative:
        return "phrase states a protection is in place"

    if term_negated and states_use and not has_negative:
        return "phrase states a protection, term states it is missing"

    if not term_negated:
        for i, w in enumerate(words):
            if w in term_words and any(b in NEGATION_WORDS for b in words[max(0, i - 2):i]):
                return "term appears in the phrase after a negation"
    return None


class SemanticMapper:
    def __init__(self, provider: LanguageProvider, terms: List[str]):
        self.provider = provider
        self.terms = sorted(set(terms))
        self.allowed = set(self.terms) | {NONE}

    def schema(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "mappings": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "integer"},
                            "term": {"type": "string", "enum": self.terms + [NONE]},
                        },
                        "required": ["id", "term"],
                    },
                }
            },
            "required": ["mappings"],
        }

    def _validator(self, count: int):
        import json

        def validate(text: str) -> Dict[int, str]:
            try:
                data = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ValueError(f"not valid JSON: {exc.msg}")
            items = data.get("mappings") if isinstance(data, dict) else None
            if not isinstance(items, list):
                raise ValueError("'mappings' must be a list")
            result = {}
            for item in items:
                if not isinstance(item, dict):
                    raise ValueError("each mapping must be an object")
                pid, term = item.get("id"), item.get("term")
                if not isinstance(pid, int) or not 1 <= pid <= count:
                    raise ValueError(f"id must be a phrase number from 1 to {count}")
                if term not in self.allowed:
                    raise ValueError(f"'{term}' is not in the term list")
                result[pid] = term
            if set(result) != set(range(1, count + 1)):
                raise ValueError(f"give exactly one mapping for each phrase 1 to {count}")
            return result
        return validate

    def map(self, user_text: str, phrases: List[str]) -> Tuple[Dict[str, str], Structured]:
        """Return {phrase: term or 'none'} and the call record for the audit trail."""
        messages = prompts.mapper_messages(user_text, phrases, self.terms)
        call = self.provider.structured(prompts.MAPPER_SYSTEM, messages, self.schema(),
                                        self._validator(len(phrases)))
        if not call.ok:
            return {}, call
        return {phrases[i - 1]: term for i, term in sorted(call.value.items())}, call
