"""Task 3.1: Structured query schema (the Layer 1 to Layer 2 contract).

The language model (SLM or LLM) must return a ParsedQuery and nothing else.
The schema is the same for every provider, so switching models never
changes what the Inference Engine receives.

Design rules:
  1. The model only EXTRACTS. It never names a vulnerability as a finding.
  2. Indicators are raw phrases. The Phase 2 normaliser maps them to the
     46 canonical KB indicators and drops anything it cannot match.
  3. Unknown fields are rejected (extra="forbid"), so a model cannot slip
     extra content into the pipeline.
  4. Validators clean the values, so small format slips (case, spaces,
     "A03:2021") do not change the engine result.

Compatible with Python 3.9 and Pydantic 2.
"""
import re
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION = "1.1"    # 1.1: describe intent and topic field (knowledge questions)

MAX_INDICATORS = 10
MIN_PHRASE_LENGTH = 2
MAX_PHRASE_LENGTH = 80

Intent = Literal["assess", "verify", "describe", "out_of_scope"]
Provider = Literal["slm", "llm", "mock"]

# provider:   the model could not be reached (timeout, rate limit, no API key).
#             Task 3.7 may fall back to another provider.
# validation: the model replied, but the reply broke the schema.
ErrorKind = Literal["provider", "validation"]

_OWASP = re.compile(r"^A(0?[1-9]|10)(:2021)?$")
_TECHNIQUE = re.compile(r"^T\d{4}(\.\d{3})?$")
_TACTIC = re.compile(r"^[a-z]+(-[a-z]+)*$")


def normalise_goal(raw: str) -> str:
    """Return a goal in the engine format: 'A03', 'T1190' or 'initial-access'.

    Raises ValueError if the text is not a valid goal format.
    Whether the goal exists in the KB is checked later by the engine.
    """
    text = raw.strip()
    upper = text.upper()

    if _OWASP.match(upper):
        number = int(upper.split(":")[0][1:])
        return f"A{number:02d}"

    if _TECHNIQUE.match(upper):
        return upper

    slug = re.sub(r"[\s_]+", "-", text.lower())
    if _TACTIC.match(slug):
        return slug

    raise ValueError(
        f"'{raw}' is not an OWASP category (A01 to A10), "
        "a MITRE technique (T1190) or a tactic name (initial-access)"
    )


class ParsedQuery(BaseModel):
    """What the language model must return for every user query."""

    model_config = ConfigDict(extra="forbid")

    intent: Intent = Field(
        description=(
            "assess: the user describes a system and wants it analysed (forward chaining). "
            "verify: the user asks whether or how a specific vulnerability, technique "
            "or tactic applies (backward chaining). "
            "describe: the user asks for general information about an OWASP category, "
            "CWE, MITRE technique or tactic, not about their own system (KB lookup). "
            "out_of_scope: the query is not about web application security."
        )
    )
    indicators: List[str] = Field(
        default_factory=list,
        max_length=MAX_INDICATORS,
        description=(
            "Short phrases copied or closely paraphrased from the user's text that "
            "describe an observed weakness, e.g. 'no rate limiting'. "
            "Do not include vulnerability names such as 'SQL injection'."
        ),
    )
    goal: Optional[str] = Field(
        default=None,
        description=(
            "Only for verify. One OWASP category (A03), MITRE technique (T1190) "
            "or tactic (initial-access). Null otherwise."
        ),
    )

    topic: Optional[str] = Field(
        default=None,
        description=(
            "Only for describe. The OWASP category, CWE, MITRE technique or tactic the "
            "user asks about, as the user wrote it, e.g. 'broken access control' or "
            "'CWE-862'. Null otherwise."
        ),
    )

    @field_validator("indicators")
    @classmethod
    def clean_indicators(cls, values: List[str]) -> List[str]:
        """Trim, collapse spaces, drop empties and remove duplicates.

        Order is kept here. The normaliser sorts later, so order never
        affects the engine result.
        """
        cleaned, seen = [], set()
        for value in values:
            phrase = re.sub(r"\s+", " ", value).strip()
            if len(phrase) < MIN_PHRASE_LENGTH:
                continue
            if len(phrase) > MAX_PHRASE_LENGTH:
                raise ValueError(
                    f"Indicator is longer than {MAX_PHRASE_LENGTH} characters. "
                    "Extract a short phrase, not a sentence."
                )
            key = phrase.lower()
            if key not in seen:
                seen.add(key)
                cleaned.append(phrase)
        return cleaned

    @field_validator("goal")
    @classmethod
    def clean_goal(cls, value: Optional[str]) -> Optional[str]:
        if value is None or not value.strip():
            return None
        return normalise_goal(value)

    @field_validator("topic")
    @classmethod
    def clean_topic(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        topic = re.sub(r"\s+", " ", value).strip()
        if not topic:
            return None
        if len(topic) > MAX_PHRASE_LENGTH:
            raise ValueError(f"Topic is longer than {MAX_PHRASE_LENGTH} characters. "
                             "Give only the name or ID asked about.")
        return topic

    @model_validator(mode="after")
    def check_intent_rules(self) -> "ParsedQuery":
        if self.intent == "assess":
            if not self.indicators:
                raise ValueError("assess needs at least one indicator")
            if self.goal is not None:
                raise ValueError("assess must not have a goal")

        elif self.intent == "verify":
            # Indicators may be empty: the engine then reports what evidence
            # WOULD prove the goal ("What indicators lead to A03?").
            if self.goal is None and self.indicators:
                # Safety net: "verify" with weaknesses but no goal is an assess
                # request with the wrong label. The parser records the change.
                self.intent = "assess"
            elif self.goal is None:
                raise ValueError("verify needs a goal")

        elif self.intent == "describe":
            # Lenient: a model that put the ID in `goal` still gives a usable
            # topic, and indicators carry no meaning for a lookup.
            if self.topic is None and self.goal is not None:
                self.topic = self.goal
            self.goal = None
            self.indicators = []
            if self.topic is None:
                raise ValueError("describe needs a topic")

        elif self.intent == "out_of_scope":
            if self.indicators or self.goal is not None:
                raise ValueError("out_of_scope must have no indicators and no goal")

        if self.intent != "describe":
            self.topic = None          # only a lookup uses a topic
        return self

    def to_engine_input(self) -> dict:
        """The exact input handed to Layer 2. Provider details are excluded,
        so the same query gives the same engine input with any model."""
        return {"intent": self.intent, "indicators": list(self.indicators), "goal": self.goal,
                "topic": self.topic}


class ParseResult(BaseModel):
    """Envelope returned by the language layer for every parse attempt.

    `query` is the only part that reaches the engine. The other fields are
    metadata for the UI, the evaluation (Task 3.8) and the audit record.
    """

    model_config = ConfigDict(extra="forbid")

    schema_version: str = SCHEMA_VERSION
    ok: bool
    query: Optional[ParsedQuery] = None
    provider: Provider
    model: str
    attempts: int = Field(ge=1)
    latency_ms: int = Field(ge=0)
    raw_output: str = Field(description="Exact model text, kept for the audit trail")
    error: Optional[str] = None
    error_kind: Optional[ErrorKind] = None

    @model_validator(mode="after")
    def check_ok(self) -> "ParseResult":
        if self.ok and self.query is None:
            raise ValueError("ok=True needs a query")
        if not self.ok and self.error is None:
            raise ValueError("ok=False needs an error message")
        return self


class FormatResult(BaseModel):
    """Envelope returned by the language layer for every format attempt.

    `text` is the readable explanation. The audit trail is NOT part of it.
    The UI shows the engine's trail directly, so no model can alter it.
    """

    model_config = ConfigDict(extra="forbid")

    schema_version: str = SCHEMA_VERSION
    ok: bool
    text: Optional[str] = None
    provider: Provider
    model: str
    latency_ms: int = Field(ge=0)
    error: Optional[str] = None
    error_kind: Optional[ErrorKind] = None

    @model_validator(mode="after")
    def check_ok(self) -> "FormatResult":
        if self.ok and not self.text:
            raise ValueError("ok=True needs text")
        if not self.ok and self.error is None:
            raise ValueError("ok=False needs an error message")
        return self


def model_json_schema() -> dict:
    """JSON Schema of ParsedQuery.

    The same schema is given to every provider:
      - Ollama (SLM):      format=<schema>
      - Claude / OpenAI:   tool or structured output schema
    """
    return ParsedQuery.model_json_schema()
