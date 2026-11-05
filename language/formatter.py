"""Task 3.6: Output formatter with a deterministic fact check.

    engine payload -> model writes text -> fact check -> shown text
                                              |
                                  fails twice -> deterministic report

The model only explains. Code checks the explanation against the payload:

  1. Unsupported IDs   Every OWASP ID, MITRE technique and CVE in the text
                       must exist in the payload.
  2. Unsupported numbers  Every decimal score (such as 8.6) must be a score
                       from the payload.
  3. Wrong severity    A severity word next to "severity" or "risk" must be
                       one of the payload's severity levels.
  4. Omitted findings  Every finding ID must be mentioned.
  5. Rule IDs          Rule IDs (A03-R1) must not appear. The audit trail is
                       shown by the UI straight from the engine.
  6. Length            At most MAX_WORDS words.

The model returns {"explanation": "..."} as schema-constrained JSON. This
forces the reply to start with the explanation itself: in free-text mode
qwen3 wrote its own reasoning first and never reached the answer.

If the text fails, the model gets one retry with the exact problems. If it
fails again, the deterministic report from Phase 2 is shown instead, so the
user never sees an unchecked claim.

Limitation: the check verifies IDs, numbers, severity words and coverage.
It cannot verify free-text claims such as a vulnerability described only by
name with no ID. This is reported in Task 3.8.
"""
import json
import re
from typing import Callable, List, Literal, Optional, Set

from pydantic import BaseModel, ConfigDict

from language import prompts
from language.providers.base import LanguageProvider
from language.schema import FormatResult

SEVERITIES = ("NONE", "LOW", "MEDIUM", "HIGH", "CRITICAL")
MAX_WORDS = 300          # prompt asks for 250; a small margin before rejecting

EXPLANATION_SCHEMA = {
    "type": "object",
    "properties": {"explanation": {"type": "string"}},
    "required": ["explanation"],
}


def _read_explanation(text: str) -> str:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"not valid JSON: {exc.msg}")
    value = data.get("explanation") if isinstance(data, dict) else None
    if not isinstance(value, str) or not value.strip():
        raise ValueError("'explanation' must be a non-empty string")
    return value.strip()

_OWASP_ID = re.compile(r"\bA(0[1-9]|10)(?::2021)?\b")
_TECHNIQUE = re.compile(r"\bT\d{4}(?:\.\d{3})?\b")
_CVE = re.compile(r"\bCVE-\d{4}-\d{4,7}\b", re.IGNORECASE)
_RULE = re.compile(r"\bA\d{2}-[RC]\d+\b|\bCHAIN-[A-Z]+\b|\bSEV-[A-Z]+\b")
# A score like 8.6, also at the end of a sentence ("9.8."), but not part of
# a longer number such as an IP address (169.254.169.254) or version (1.3.2).
_DECIMAL = re.compile(r"(?<!\d)(?<!\d\.)(\d{1,2}\.\d)(?!\d)(?!\.\d)")
_SEVERITY_NEAR = re.compile(
    r"\b(none|low|medium|high|critical)\b(?=\s+(?:severity|risk))"
    r"|(?<=severity)\s*(?:of|is|level|:|=)?\s*\b(none|low|medium|high|critical)\b",
    re.IGNORECASE)

Source = Literal["model", "fallback"]


class FactCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    passed: bool
    problems: List[str]


class FormattedOutput(BaseModel):
    """What the UI shows as the explanation, plus its audit record."""

    model_config = ConfigDict(extra="forbid")

    text: str
    source: Source                      # "model" if checked text, "fallback" if deterministic
    attempts: int                       # model attempts used (0 if the model was unreachable)
    checks: List[FactCheck]             # one per model attempt
    model_results: List[FormatResult]   # raw model outputs for the audit trail
    fallback_reason: Optional[str] = None


# ---------------- Fact check ----------------

def _allowed(payload: dict):
    findings = payload.get("findings", [])
    ids = {f["id"] for f in findings}
    techniques = set()
    for f in findings:
        techniques.update(_TECHNIQUE.findall(f.get("attack_chain", "")))
    cves = {c.upper() for f in findings for c in f.get("related_cves", [])}
    scores = {f"{float(f['score']):.1f}" for f in findings}
    scores.add(f"{float(payload['summary']['composite_score']):.1f}")
    severities = {f["severity"] for f in findings} | {payload["summary"]["overall_severity"]}
    return ids, techniques, cves, scores, severities


def fact_check(text: str, payload: dict) -> FactCheck:
    ids, techniques, cves, scores, severities = _allowed(payload)
    problems = []

    found_ids = {"A" + m.group(1) for m in _OWASP_ID.finditer(text)}
    for x in sorted(found_ids - ids):
        problems.append(f"{x} is not a finding in the JSON")

    for x in sorted(set(_TECHNIQUE.findall(text)) - techniques):
        problems.append(f"technique {x} is not in the JSON")

    for x in sorted({c.upper() for c in _CVE.findall(text)} - cves):
        problems.append(f"{x} is not in the JSON")

    for x in sorted(set(_DECIMAL.findall(text)) - scores):
        problems.append(f"score {x} is not in the JSON")

    for m in _SEVERITY_NEAR.finditer(text):
        word = (m.group(1) or m.group(2)).upper()
        if word not in severities:
            problems.append(f"severity {word} is not in the JSON")

    for x in sorted(ids - found_ids):
        problems.append(f"finding {x} is not mentioned")

    if _RULE.search(text):
        problems.append("rule IDs must not be listed")

    words = len(text.split())
    if words > MAX_WORDS:
        problems.append(f"text has {words} words, the limit is 250")

    problems = sorted(set(problems))
    return FactCheck(passed=not problems, problems=problems)


# ---------------- Formatter ----------------

class OutputFormatter:
    def __init__(self, provider: LanguageProvider,
                 fallback: Optional[Callable[[dict], str]] = None, max_attempts: int = 2):
        """`fallback` defaults to Phase 2's engine.pipeline.to_text_report."""
        self.provider = provider
        self.max_attempts = max_attempts
        if fallback is None:
            from engine.pipeline import to_text_report
            fallback = to_text_report
        self.fallback = fallback

    def format(self, payload: dict) -> FormattedOutput:
        messages = prompts.formatter_messages(payload)
        checks: List[FactCheck] = []
        results: List[FormatResult] = []

        for attempt in range(1, self.max_attempts + 1):
            call = self.provider.structured(prompts.FORMATTER_SYSTEM, messages,
                                            EXPLANATION_SCHEMA, _read_explanation,
                                            long_output=True)
            result = FormatResult(
                ok=call.ok, text=call.value if call.ok else (call.raw_output or None),
                provider=self.provider.name, model=self.provider.model,
                latency_ms=call.latency_ms, error=call.error, error_kind=call.error_kind)
            results.append(result)

            if not result.ok and result.error_kind == "provider":
                return self._fallback(payload, attempt - 1, checks, results,
                                      f"model unavailable: {result.error}")

            if not result.ok:
                # Reply unusable (for example cut off by the length cap): retry.
                check = FactCheck(passed=False, problems=[f"{result.error}; keep it under 250 words"])
                checks.append(check)
                messages = messages + [{"role": "user", "content":
                    prompts.FORMATTER_RETRY_TEMPLATE.format(problems=f"- {check.problems[0]}")}]
                continue

            check = fact_check(result.text, payload)
            checks.append(check)
            if check.passed:
                return FormattedOutput(text=result.text, source="model", attempts=attempt,
                                       checks=checks, model_results=results)

            problems = "\n".join(f"- {p}" for p in check.problems)
            messages = messages + [
                {"role": "assistant", "content": json.dumps({"explanation": result.text})},
                {"role": "user", "content": prompts.FORMATTER_RETRY_TEMPLATE.format(problems=problems)},
            ]

        return self._fallback(payload, self.max_attempts, checks, results,
                              "fact check failed: " + "; ".join(checks[-1].problems))

    def _fallback(self, payload, attempts, checks, results, reason) -> FormattedOutput:
        return FormattedOutput(text=self.fallback(payload), source="fallback", attempts=attempts,
                               checks=checks, model_results=results, fallback_reason=reason)
