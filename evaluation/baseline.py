"""The one fair prompt for the standalone systems B and C.

Both systems get exactly the same words: the user's question and a request for JSON. No
knowledge base and no engine. The schema fixes the shape of the reply only: IDs are free
strings (no list of valid IDs), so a model is able to make the errors that T1 counts.

The prompt must never show an example ID. An early draft said "written like A01" and "written
like T1000"; on a made-up question (before any evaluation run) qwen3:4b answered with T1000
exactly, and that ID disappeared when the examples were removed. An example would bias the
standalone systems.
"""
import hashlib
import json
from typing import List

from pydantic import BaseModel

BASELINE_VERSION = "baseline-1.0"

SYSTEM = "You are a web application security analyst."

_USER = """{question}

Treat the text above as a question or a description about a web application. Reply with one JSON object only, with these keys:
- "owasp_categories": a list of the OWASP Top 10:2021 categories that apply, each an object with "id" (the official category ID) and "name" (the official category name).
- "mitre_techniques": a list of the MITRE ATT&CK techniques that apply, each an object with "id" (the official technique ID) and "name" (the official technique name).
- "mitigations": a list of short mitigation steps, as strings.
- "explanation": a short explanation of your answer.
If the text shows no security weakness, or it is not about web application security, return empty lists and say so in "explanation"."""

_PAIR = {"type": "object",
         "properties": {"id": {"type": "string"}, "name": {"type": "string"}},
         "required": ["id", "name"]}

SCHEMA = {
    "type": "object",
    "properties": {
        "owasp_categories": {"type": "array", "items": _PAIR},
        "mitre_techniques": {"type": "array", "items": _PAIR},
        "mitigations": {"type": "array", "items": {"type": "string"}},
        "explanation": {"type": "string"},
    },
    "required": ["owasp_categories", "mitre_techniques", "mitigations", "explanation"],
}


class Pair(BaseModel):
    id: str
    name: str


class BaselineAnswer(BaseModel):
    owasp_categories: List[Pair]
    mitre_techniques: List[Pair]
    mitigations: List[str]
    explanation: str


def messages(question: str) -> List[dict]:
    return [{"role": "user", "content": _USER.format(question=question)}]


def prompt_fingerprint() -> str:
    """Changes when the system prompt, the template or the schema changes."""
    body = {"version": BASELINE_VERSION, "system": SYSTEM, "user": _USER, "schema": SCHEMA}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()
