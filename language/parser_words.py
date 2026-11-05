"""Word helpers shared by the parser and the mapper.

Uses the Phase 2 definitions when the engine is installed, so text cleaning
and negation words are identical in every layer.
"""
import re

try:
    from engine.normaliser import NEGATION_WORDS, clean
except ImportError:                     # standalone use and unit tests
    NEGATION_WORDS = {"no", "not", "without", "missing", "lack", "disabled", "never", "none"}

    def clean(text: str) -> str:
        text = text.lower().strip()
        text = re.sub(r"[^a-z0-9\s-]", " ", text)
        text = text.replace("-", " ")
        return re.sub(r"\s+", " ", text).strip()

__all__ = ["NEGATION_WORDS", "clean"]
