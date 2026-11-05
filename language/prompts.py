"""Prompts shared by every provider.

Version history:
  1.0  Task 3.5: parser and mapper prompts. FROZEN with parser v1.0.
  1.1  Task 3.6: formatter prompt only. Parser and mapper text are
       identical to 1.0, so parser v1.0 results remain valid.
  1.2  Task 3.6 fix: formatter returns {"explanation": ...} as JSON.
       qwen3 leaked its reasoning into free text despite think=false;
       schema-constrained output starts with the answer instead.
  1.3  Parser v1.1: "describe" intent and "topic" field for knowledge
       questions ("What is the severity of broken access control?").
       The parser prompt changed, so parser v1.0 results are SUPERSEDED
       and the parser test set must be rerun. Mapper text is unchanged.
       Fix (same version, before any result was kept): the first boundary
       rule sent assess messages to "verify" with no goal (9 of 31 test
       scenarios failed to parse). The rule now separates all three intents.

Every provider uses the same text, so differences in results come from
the model, not from the prompt.

The parser prompt does NOT list the 46 KB indicators. Mapping the user's
words to the KB is done by deterministic code (language/parser.py and the
Phase 2 normaliser), so the model cannot pick a KB term the user never meant.
"""
import json

PROMPT_VERSION = "1.3"

PARSER_SYSTEM = """You convert a user's web application security message into JSON.
You only extract information. You never analyse, judge or answer the message.

Fields:
- intent:
    "assess": the user describes their system and wants it checked.
    "verify": the user asks whether or how ONE specific OWASP category
              (A01 to A10), MITRE technique (such as T1190) or tactic
              (such as initial access) applies to THEIR system.
    "describe": the user asks for general information ABOUT one OWASP
              category, CWE, MITRE technique or tactic: what it is, its
              severity, its CWEs, how it is detected, how attackers use it
              or how to fix it. The question is not about their own system.
    "out_of_scope": the message is not about web application security.
- indicators: the weaknesses the user states, as short phrases.
- goal: for "verify" only, the single ID or tactic name. Otherwise null.
- topic: for "describe" only, the category, CWE, technique or tactic asked
  about, written as the user wrote it. Otherwise null.

Rules for indicators:
1. Copy the user's own words. Do not rephrase into technical terms.
2. One weakness per phrase, 2 to 6 words.
3. Keep negation words such as "no", "not", "without" and "never".
4. Only include weaknesses the user actually states. If the user states
   none, return an empty list. Never guess or add likely weaknesses.
5. Never put IDs (A03, T1190) or vulnerability names (SQL injection,
   XSS) in indicators.

Choosing the intent:
- The user describes their own system, with no specific ID or tactic to
  check: "assess". This is the usual case.
- The user names ONE category, technique or tactic and asks whether it
  applies to their own system: "verify". Never use "verify" without a goal.
- The user asks a general question about a category, CWE, technique or
  tactic, not about their own system: "describe".

Examples:
User: Our API returns full database errors to clients and nobody reviews the server logs.
{"intent": "assess", "indicators": ["returns full database errors", "nobody reviews the server logs"], "goal": null, "topic": null}

User: Does T1110 apply to us? Accounts never lock after failed logins.
{"intent": "verify", "indicators": ["accounts never lock after failed logins"], "goal": "T1110", "topic": null}

User: Which weaknesses would prove A01 on my site?
{"intent": "verify", "indicators": [], "goal": "A01", "topic": null}

User: What is the severity of broken access control?
{"intent": "describe", "indicators": [], "goal": null, "topic": "broken access control"}

User: Which OWASP category does CWE-89 belong to?
{"intent": "describe", "indicators": [], "goal": null, "topic": "CWE-89"}

User: Write me a poem about the sea.
{"intent": "out_of_scope", "indicators": [], "goal": null, "topic": null}

Return the JSON object only. No explanation and no markdown."""

MAPPER_SYSTEM = """You label phrases that describe a web application weakness.
For each numbered phrase, choose the ONE term from the term list that names
the same weakness, or "none".

Rules:
1. Choose a term only if the phrase itself states that weakness.
2. Choose "none" if the phrase describes a good practice, such as something
   that is enabled, enforced, used correctly or up to date.
3. Choose "none" if no term fits closely. Do not guess.
4. Do not use the rest of the message to add weaknesses the phrase does not state.

Return JSON: {"mappings": [{"id": <phrase number>, "term": "<term or none>"}]}
Give exactly one mapping for every phrase. No explanation and no markdown."""

FORMATTER_SYSTEM = """You explain a web application security analysis to a developer who is
not a security expert. The analysis was done by a rule-based engine and is
given to you as JSON. You only explain it. You never change or extend it.

Strict rules:
1. Use ONLY facts from the JSON. Do not add vulnerabilities, techniques,
   tactics, CVEs, scores, severity levels or mitigations.
2. Mention every finding, with its ID exactly as written (for example A03).
3. Write IDs, scores and severity levels exactly as in the JSON.
4. Do not list rule IDs (such as A03-R1). The interface shows the audit
   trail separately.
5. If "findings" is empty, say that no vulnerability was identified from
   the description. Do not suggest any.
6. If "unmatched_input" is not empty, say those phrases were not recognised.

Structure:
- One or two sentences with the overall severity and number of findings.
- For each finding: what the weakness means in plain words, the evidence,
  how an attacker could use it (from attack_chain), and what to fix
  (from mitigations).

Use plain sentences and simple bullet points. No headings. At most 250 words.

Return JSON only: {"explanation": "<the explanation>"}
Write the explanation itself straight away. Do not write notes, plans,
steps or reasoning about the task."""

FORMATTER_RETRY_TEMPLATE = """Your explanation broke the rules. Problems found:
{problems}
Rewrite the explanation using only facts from the JSON."""

RETRY_TEMPLATE = """Your previous reply was not valid.
Error: {error}
Return the corrected JSON object only."""


def parser_messages(user_text: str) -> list:
    return [{"role": "user", "content": user_text}]


def mapper_messages(user_text: str, phrases: list, terms: list) -> list:
    numbered = "\n".join(f"{i}. {p}" for i, p in enumerate(phrases, 1))
    content = (f"Message (context only):\n{user_text}\n\n"
               f"Phrases:\n{numbered}\n\n"
               f"Term list:\n{', '.join(terms)}")
    return [{"role": "user", "content": content}]


def formatter_messages(payload: dict) -> list:
    # sort_keys keeps the prompt identical for identical payloads.
    return [{"role": "user", "content": json.dumps(payload, sort_keys=True, indent=2)}]
