"""Checker 1.6: the names of KB entries, and the ID-name pairing check.

Defect (found 2026-11-08 in the Phase 4 interface, llama3.2:3b, describe intent):
    "Security Logging and Monitoring Failures (A08) is a category in the OWASP Top 10:2021."
was accepted. Check 2 (grounding) proved that "A08" is in the cited fact, but not that
the NAME beside it belongs to A08. It is A09's name.

The pairing check:
  For every KB ID in a sentence (OWASP category A01..A10, technique T1234 or T1234.001,
  tactic TA0001, CWE-n), take the words directly attached to it:
      "<name> (A08)"   "<name> A08"   "A08 <name>"   "A08: <name>"   "A08 (<name>)"
  and find the longest run of those words that occurs, in order, in some KB name.
  If that phrase belongs to the ID's own name, the pairing is right. If it belongs only to
  other entries, the sentence pairs the ID with another entry's name and is rejected.

  One word BEFORE an ID counts only in the bracket form "Injection (A08)": in
  "attackers can exploit A07" the verb is not a name (a false positive found by the demo
  service test, where "exploit" matched T1190 Exploit Public-Facing Application).

  Not judged (accepted):
    - a phrase found in no KB name (ordinary words, or a name the KB does not hold, such as
      a CWE name: the KB has no CWE names yet, so a wrong CWE NAME cannot be detected; a CWE
      ID beside the name of a category, technique or tactic IS detected);
    - one common word shared by several entries ("Failures", "Data", "Access"), which does
      not identify an entry;
    - a full tactic name beside a category, technique or CWE ID: the engine writes attack
      paths that way, "Initial Access (T1078) -> Persistence (T1078)" and "this path for A01:
      Initial Access > Persistence", meaning an attack step, not the entry's name. Beside a
      tactic ID (TA0001) a tactic name IS checked. (Both found by the regression test that
      runs every engine sentence through the check.)

Names come from the KB snapshot when the service starts (use_kb). Until then, the
official OWASP Top 10:2021 and ATT&CK Enterprise tactic names are used, which are the
same as the KB's (checked by tests/test_name_check.py against the loaded snapshot).
The check is lexical, like the rest of the checker.
"""
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

# Official names; the KB holds the same (verified against Neo4j on 2026-11-08).
OWASP_2021 = {
    "A01": "Broken Access Control", "A02": "Cryptographic Failures", "A03": "Injection",
    "A04": "Insecure Design", "A05": "Security Misconfiguration",
    "A06": "Vulnerable and Outdated Components", "A07": "Identification and Authentication Failures",
    "A08": "Software and Data Integrity Failures", "A09": "Security Logging and Monitoring Failures",
    "A10": "Server-Side Request Forgery",
}
# ATT&CK Enterprise tactics (https://attack.mitre.org/tactics/enterprise/), KB slug -> (TA ID, name).
TACTICS = {
    "reconnaissance": ("TA0043", "Reconnaissance"), "resource-development": ("TA0042", "Resource Development"),
    "initial-access": ("TA0001", "Initial Access"), "execution": ("TA0002", "Execution"),
    "persistence": ("TA0003", "Persistence"), "privilege-escalation": ("TA0004", "Privilege Escalation"),
    "stealth": ("TA0005", "Stealth"), "defense-evasion": ("TA0005", "Defense Evasion"),
    "defense-impairment": ("TA0112", "Defense Impairment"), "credential-access": ("TA0006", "Credential Access"),
    "discovery": ("TA0007", "Discovery"), "lateral-movement": ("TA0008", "Lateral Movement"),
    "collection": ("TA0009", "Collection"), "command-and-control": ("TA0011", "Command and Control"),
    "exfiltration": ("TA0010", "Exfiltration"), "impact": ("TA0040", "Impact"),
}

# One-word phrases that never identify an entry on their own.
_STOP = {"a", "an", "the", "and", "or", "of", "for", "to", "in", "on", "by", "with", "from", "is",
         "are", "was", "be", "as", "at", "it", "its", "this", "that"}

_ID = re.compile(
    r"\b(?:CWE[-\s]?\d{1,4}|TA\d{4}|T\d{4}(?:\.\d{3})?|A(?:0[1-9]|10)(?::2021)?)\b", re.IGNORECASE)
_RULE = re.compile(r"\bA\d{2}-[RC]\d+\b")
_WORD = re.compile(r"[A-Za-z0-9]+")
MAX_WORDS = 6


@dataclass(frozen=True)
class Entry:
    kind: str          # "category" | "technique" | "tactic" | "cwe"
    key: str           # the ID as written canonically (A08, T1078, TA0001 or the slug, CWE-502)
    name: str
    words: Tuple[str, ...] = field(default=())


def _words(text: str) -> List[str]:
    return [w.lower() for w in _WORD.findall(text.replace("&", " and "))]


def _entry(kind: str, key: str, name: str) -> Entry:
    return Entry(kind, key, name, tuple(_words(name)))


def _canonical(token: str) -> Tuple[str, str]:
    """(kind, key) of an ID as written in a sentence."""
    t = token.upper().replace(" ", "-")
    if t.startswith("CWE"):
        return "cwe", f"CWE-{int(re.sub(r'[^0-9]', '', t))}"
    if t.startswith("TA"):
        return "tactic", t
    if t.startswith("T"):
        return "technique", t
    return "category", t.split(":")[0]


def _in_order(phrase: Sequence[str], name: Sequence[str]) -> bool:
    """The phrase's words occur in the name in the same order (not necessarily adjacent):
    "Logging Failures" is in "Security Logging and Monitoring Failures"."""
    it = iter(name)
    return all(any(w == n for n in it) for w in phrase)


class NameIndex:
    def __init__(self, entries: List[Entry]):
        self.entries = [e for e in entries if e.words]
        self.by_key: Dict[Tuple[str, str], List[Entry]] = {}
        for e in self.entries:
            self.by_key.setdefault((e.kind, e.key), []).append(e)
            if e.kind == "tactic":                      # a tactic is known by slug and by TA ID
                ta = TACTICS.get(e.key, (None,))[0]
                if ta:
                    self.by_key.setdefault(("tactic", ta), []).append(e)

    @classmethod
    def official(cls) -> "NameIndex":
        entries = [_entry("category", k, v) for k, v in OWASP_2021.items()]
        entries += [_entry("tactic", slug, name) for slug, (_ta, name) in TACTICS.items()]
        return cls(entries)

    @classmethod
    def from_kb(cls, kb) -> "NameIndex":
        get = (lambda name: kb.get(name, {})) if isinstance(kb, dict) else (lambda name: getattr(kb, name, {}) or {})
        entries = [_entry("category", k, v.get("name", "")) for k, v in get("categories").items()]
        entries += [_entry("technique", k, v.get("name", "")) for k, v in get("techniques").items()]
        slugs = sorted({t for ts in get("tactics").values() for t in ts})
        entries += [_entry("tactic", s, TACTICS.get(s, (None, s.replace("-", " ").title()))[1]) for s in slugs]
        entries += [_entry("cwe", k, n) for k, n in get("cwe_names").items() if n]
        return cls(entries)

    def owners(self, phrase: Sequence[str]) -> List[Entry]:
        return [e for e in self.entries if _in_order(phrase, e.words)]

    # ---------------- the pairing check ----------------

    def _attached(self, words: List[str], from_end: bool) -> Optional[List[str]]:
        """The longest run of words next to the ID that occurs in some KB name."""
        for k in range(min(MAX_WORDS, len(words)), 0, -1):
            phrase = words[-k:] if from_end else words[:k]
            # A name never starts or ends with a filler word: in "credential access and
            # discovery (T1040)" the phrase is "discovery", not "and discovery" (which matched
            # "File and Directory Discovery"; a false positive found by the Phase 3 replay).
            if phrase[0] in _STOP or phrase[-1] in _STOP:
                continue
            if self.owners(phrase):
                return phrase
        return None

    def _judge(self, kind: str, key: str, phrase: List[str]) -> Optional[str]:
        own = self.by_key.get((kind, key), [])
        owners = self.owners(phrase)
        if any(e in owners for e in own):
            return None                                           # its own name
        others = [e for e in owners if (e.kind, e.key) != (kind, key)]
        text = " ".join(phrase)
        if kind != "tactic" and any(e.kind == "tactic" and list(e.words) == phrase for e in others):
            return None          # an attack step: "Persistence (T1078)", "path for A01: Initial Access > ..."
        if len(phrase) == 1 and (phrase[0] in _STOP or len({(e.kind, e.key) for e in others}) > 1):
            return None                                           # one common word identifies nothing
        if not others:
            return None
        best = min(others, key=lambda e: len(e.words))
        label = best.key if best.kind != "tactic" else f"the tactic {best.name}"
        return f"name '{text}' beside {key} belongs to {label} ({best.name})"

    def pairing_problems(self, text: str) -> List[str]:
        rules = [m.span() for m in _RULE.finditer(text)]
        problems = []
        for m in _ID.finditer(text):
            if any(a <= m.start() < b for a, b in rules):
                continue                                          # A03 inside rule A03-R4
            kind, key = _canonical(m.group(0))
            before = text[:m.start()]
            after = text[m.end():]
            # "<name> (A08)" or "<name> A08": words right before, an optional "(" between
            b = re.search(r"([A-Za-z0-9&' -]+?)\s*\(?\s*$", before)
            if b and not re.search(r"[,;.:!?)]\s*\(?\s*$", before):
                bracket = before.rstrip().endswith("(")
                phrase = self._attached(_words(b.group(1)), from_end=True)
                # One word before a bare ID is usually ordinary text ("exploit A07"); it names
                # the ID only in the bracket form "Injection (A08)".
                if phrase and (bracket or len(phrase) > 1):
                    p = self._judge(kind, key, phrase)
                    if p:
                        problems.append(p)
            # "A08 <name>", "A08: <name>", "A08 (<name>)", "A08 - <name>"
            a = re.match(r"\s*(?:[:(\-–—]\s*)?([A-Za-z0-9&' -]+)", after)
            if a:
                phrase = self._attached(_words(a.group(1)), from_end=False)
                if phrase:
                    p = self._judge(kind, key, phrase)
                    if p:
                        problems.append(p)
        return sorted(set(problems))


_index: NameIndex = NameIndex.official()


def use_kb(kb) -> NameIndex:
    """Called when the service starts: every name the KB holds (categories, techniques,
    tactics, and CWEs once the KB has CWE names)."""
    global _index
    _index = NameIndex.from_kb(kb)
    return _index


def current() -> NameIndex:
    return _index


def reset() -> None:
    """Back to the official lists (tests)."""
    global _index
    _index = NameIndex.official()
