"""Task 3.5: Input parser.

Turns a natural language query into the final engine input:

    user text -> model (parse) -> post-processing (this file) -> engine input

The model output is never trusted directly. Each raw indicator goes through
three deterministic checks, in this order:

  1. ID filter         Drops OWASP or MITRE IDs and the goal itself
                       (the SLM benchmark showed "A03" inside indicators).
  2. Grounding check   Keeps a phrase only if most of its content words
                       appear in the user's text. Blocks invented evidence
                       (llama3.2 added "unrestricted file upload" unasked).
  3. Span reduction    If a long phrase such as "unsanitised input in SQL
                       queries" does not match the KB, its sub-phrases are
                       tried, so "unsanitised input" is found.
  4. Semantic mapping  (Task 3.5B) Grounded phrases that still match nothing,
                       such as "nothing is logged", are labelled by the model
                       with one KB term or "none" (language/mapper.py).
                       A contradiction check rejects labels that flip meaning.

Steps 1 to 3 are deterministic. Step 4 uses the model but is restricted to
the user's grounded phrases and a closed list of KB terms.

Every decision is recorded in `trace`, so the audit trail shows exactly how
the user's words became engine facts.
"""
from difflib import SequenceMatcher
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict

from language.providers.base import LanguageProvider
from language.schema import Intent, ParseResult, _OWASP, _TECHNIQUE

from language.mapper import NONE, SemanticMapper, contradiction
from language.parser_words import NEGATION_WORDS, clean

GROUNDING_THRESHOLD = 0.6     # share of content words that must appear in the user text
TOKEN_SIMILARITY = 0.8        # typo tolerance for a single word
MAX_SPAN_WORDS = 6
STRONG_METHODS = ("EXACT", "SYNONYM")

STOPWORDS = {
    "a", "an", "the", "of", "in", "on", "to", "for", "is", "are", "was", "were", "be",
    "and", "or", "with", "my", "our", "your", "their", "its", "it", "at", "by", "from",
    "this", "that", "these", "those", "has", "have", "had", "any", "all", "some",
    "we", "i", "they", "there", "which", "who", "very", "still",
}

Action = Literal["kept", "reduced", "mapped", "unmatched", "dropped_id", "dropped_ungrounded"]


class MappingCall(BaseModel):
    """Audit record of the semantic mapping request."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    phrases: List[str]
    raw_output: str
    attempts: int
    latency_ms: int
    error: Optional[str] = None


class IndicatorTrace(BaseModel):
    model_config = ConfigDict(extra="forbid")

    raw: str                    # exactly as the model returned it
    action: Action
    output: List[str]           # what was passed on to the engine
    grounding: float            # share of content words found in the user text
    note: str = ""


class ParsedInput(BaseModel):
    """Final Layer 1 output. `indicators` and `goal` go to the engine."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    intent: Optional[Intent] = None
    goal: Optional[str] = None
    topic: Optional[str] = None     # describe only: resolved against the KB by language/describe.py
    indicators: List[str] = []
    trace: List[IndicatorTrace] = []
    parse: ParseResult
    mapping: Optional[MappingCall] = None
    notes: List[str] = []           # corrections made to the model's reply, for the audit trail
    error: Optional[str] = None

    def engine_input(self) -> dict:
        out = {"intent": self.intent, "indicators": list(self.indicators), "goal": self.goal}
        if self.topic is not None:
            out["topic"] = self.topic
        return out

    def deterministic_indicators(self) -> List[str]:
        """Indicators as they would be WITHOUT semantic mapping (steps 1 to 3 only).
        Used by the evaluation to measure what the mapper adds."""
        out = []
        for t in self.trace:
            out.extend([t.raw] if t.action == "mapped" else t.output)
        return out


# ---------------- Word helpers ----------------

def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def _content_words(phrase: str) -> List[str]:
    return [w for w in clean(phrase).split() if w not in STOPWORDS and w not in NEGATION_WORDS]


def grounding_score(phrase: str, user_text: str) -> float:
    """Share of the phrase's content words that appear in the user's text.

    A word counts as present if it matches exactly, by stem ("stored" and
    "store"), by small typo, or inside a joined form ("plaintext" in
    "plain text").
    """
    words = _content_words(phrase)
    if not words:
        return 0.0
    text_words = clean(user_text).split()
    text_stems = {_stem(w) for w in text_words}
    joined = "".join(text_words)

    def present(word: str) -> bool:
        if word in text_words or _stem(word) in text_stems:
            return True
        if len(word) >= 5 and word in joined:
            return True
        return len(word) >= 4 and any(
            len(t) >= 4 and SequenceMatcher(None, word, t).ratio() >= TOKEN_SIMILARITY
            for t in text_words)

    return round(sum(present(w) for w in words) / len(words), 3)


def is_id(phrase: str, goal: Optional[str]) -> bool:
    text = phrase.strip().upper()
    if _OWASP.match(text) or _TECHNIQUE.match(text):
        return True
    return goal is not None and clean(phrase).replace(" ", "-") == goal.lower()


# ---------------- Span reduction ----------------

def _blocked_by_negation(tokens: List[str], start: int, size: int, canonical: str) -> bool:
    """True if a negation word just before the span flips its meaning.

    "not using md5": the span "md5" follows "not", and the KB term "md5"
    is not negated, so the span must not become a weakness.
    """
    before = tokens[max(0, start - 2):start]
    span_negated = any(t in NEGATION_WORDS for t in tokens[start:start + size])
    canonical_negated = any(t in NEGATION_WORDS for t in canonical.split())
    return any(t in NEGATION_WORDS for t in before) and not span_negated and not canonical_negated


def _covers_term(span: str, canonical: str) -> bool:
    """A fuzzy span must contain (up to typos) the content words of the KB term.

    Terms with three or more content words may miss one. Without this rule,
    "are not validated" matched a variant of `unvalidated url` although the
    span never mentions a URL (false positive A10 in scenario S06).
    """
    span_words = _content_words(span)
    term_words = _content_words(canonical)
    if not term_words:
        return True

    def near(word):
        return any(w == word or _stem(w) == _stem(word)
                   or SequenceMatcher(None, w, word).ratio() >= TOKEN_SIMILARITY
                   for w in span_words)

    missing = sum(not near(w) for w in term_words)
    return missing == 0 or (len(term_words) >= 3 and missing == 1)


def reduce_spans(phrase: str, normaliser) -> List[str]:
    """Find KB indicators inside a phrase that does not match as a whole.

    Pass 1 (strong):  EXACT or SYNONYM matches, longest span first.
    Pass 2 (fuzzy):   typo matches on spans of two or more words, best
                      similarity first, so "no rate limting" wins over
                      the looser "no rate limting on".
    Matches may not overlap. Results keep the order of the phrase.
    """
    tokens = clean(phrase).split()
    used = [False] * len(tokens)
    found = []

    def candidates():
        for size in range(min(len(tokens) - 1, MAX_SPAN_WORDS), 0, -1):
            for start in range(0, len(tokens) - size + 1):
                span = " ".join(tokens[start:start + size])
                result = normaliser.match(span)
                if result.canonical and not _blocked_by_negation(tokens, start, size, result.canonical):
                    yield start, size, span, result

    def take(start, size, span):
        found.append((start, span))
        for i in range(start, start + size):
            used[i] = True

    all_matches = list(candidates())

    for start, size, span, result in all_matches:                      # pass 1
        if result.method in STRONG_METHODS and not any(used[start:start + size]):
            take(start, size, span)

    fuzzy = [m for m in all_matches if m[3].method not in STRONG_METHODS and m[1] >= 2
             and _covers_term(m[2], m[3].canonical)]
    fuzzy.sort(key=lambda m: (-m[3].score, -m[1], m[0]))
    for start, size, span, result in fuzzy:                            # pass 2
        if not any(used[start:start + size]):
            take(start, size, span)

    return [span for _, span in sorted(found)]


# ---------------- Parser ----------------

class InputParser:
    def __init__(self, provider: LanguageProvider, normaliser, use_mapper: bool = True,
                 terms: Optional[List[str]] = None):
        """`terms` defaults to the normaliser's canonical KB indicators."""
        self.provider = provider
        self.normaliser = normaliser
        self.use_mapper = use_mapper
        terms = terms if terms is not None else getattr(normaliser, "canonical", None)
        if use_mapper and not terms:
            raise ValueError("Semantic mapping needs the KB indicator terms")
        self.mapper = SemanticMapper(provider, terms) if use_mapper else None

    def parse(self, user_text: str) -> ParsedInput:
        result = self.provider.parse(user_text)
        if not result.ok:
            return ParsedInput(ok=False, parse=result, error=result.error)

        query = result.query
        notes = []
        if '"verify"' in result.raw_output and query.intent == "assess":
            notes.append("model said verify with no goal; treated as assess")
        trace = [self._check(raw, user_text, query.goal) for raw in query.indicators]

        mapping = None
        unmatched = [t.raw for t in trace if t.action == "unmatched"]
        if self.mapper and unmatched:
            trace, mapping = self._map(user_text, trace, unmatched)

        indicators, seen = [], set()
        for step in trace:
            for item in step.output:
                key = clean(item)
                if key not in seen:
                    seen.add(key)
                    indicators.append(item)

        return ParsedInput(ok=True, intent=query.intent, goal=query.goal, topic=query.topic,
                           indicators=indicators, trace=trace, parse=result, mapping=mapping,
                           notes=notes)

    def _map(self, user_text: str, trace: List[IndicatorTrace], phrases: List[str]):
        """Step 4: label unmatched grounded phrases with a KB term or 'none'.

        If the call fails, the phrases stay unmatched. The result is still
        valid, only less complete, so the system degrades safely.
        """
        labels, call = self.mapper.map(user_text, phrases)
        record = MappingCall(ok=call.ok, phrases=phrases, raw_output=call.raw_output,
                             attempts=call.attempts, latency_ms=call.latency_ms, error=call.error)

        updated = []
        for t in trace:
            term = labels.get(t.raw) if t.action == "unmatched" else None
            if term is None:
                if t.action == "unmatched" and not call.ok:
                    t = t.model_copy(update={"note": f"mapping failed: {call.error}"})
                updated.append(t)
            elif term == NONE:
                updated.append(t.model_copy(update={"note": "model: no KB term fits"}))
            else:
                reason = contradiction(t.raw, term)
                if reason:
                    updated.append(t.model_copy(update={
                        "note": f"model chose '{term}', rejected: {reason}"}))
                else:
                    updated.append(t.model_copy(update={
                        "action": "mapped", "output": [term], "note": f"model chose '{term}'"}))
        return updated, record

    def _check(self, raw: str, user_text: str, goal: Optional[str]) -> IndicatorTrace:
        score = grounding_score(raw, user_text)

        if is_id(raw, goal):
            return IndicatorTrace(raw=raw, action="dropped_id", output=[], grounding=score,
                                  note="ID or goal, not evidence")

        if score < GROUNDING_THRESHOLD:
            return IndicatorTrace(raw=raw, action="dropped_ungrounded", output=[], grounding=score,
                                  note=f"only {score:.0%} of its words appear in the user text")

        whole = self.normaliser.match(raw)
        if whole.canonical is not None:
            return IndicatorTrace(raw=raw, action="kept", output=[raw], grounding=score,
                                  note=f"{whole.method} -> {whole.canonical}")

        spans = reduce_spans(raw, self.normaliser)
        if spans:
            return IndicatorTrace(raw=raw, action="reduced", output=spans, grounding=score,
                                  note="sub-phrase matched the KB")

        # Grounded but not in the KB. Passed on so the engine records it as
        # unmatched and the UI can show "not recognised".
        return IndicatorTrace(raw=raw, action="unmatched", output=[raw], grounding=score,
                              note="no KB indicator found")
