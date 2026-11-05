"""Task 4.7: turn the KB IDs in an answer into source cards with official links.

    build_sources(response) -> [{"id", "kind", "title", "publisher", "url",
                                 "cited", "facts", "sentences"}, ...]

Where the IDs come from:
    The cited formatter returns the numbered facts it was given
    (explanation.facts) and, for each sentence, the facts it cites
    (explanation.sentences[i].facts). Every fact lists its KB IDs in
    `values`: ids (OWASP), techniques, cwes, cves and goals (which also hold
    tactic slugs). MITRE mitigation IDs (M1050) appear only in a fact's text.
    No ID is taken from the model's wording, so a card can never point at
    something the knowledge base did not supply.

    `cited` is True when at least one sentence of the answer cites a fact
    that carries the ID. Facts the model saw but did not cite (for example
    the optional attack path) still produce a card, with cited False, so the
    interface can show them as "also used by the engine".

Names come from the same response: the engine result (any object with an
"id" and a "name") and describe facts ("pairs" such as "T1190|Exploit ...").
If no name is found, the title is the ID itself.

Each ID must fully match a strict pattern before a URL is built, so free
text never reaches a link. Detection rules (A03-R4) are internal to the KB
and get no card: the audit trail already shows them.
"""
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

# ---------------------------------------------------------------- official URL tables

# Path names used by https://owasp.org/Top10/ for the 2021 edition.
OWASP_2021_PAGES = {
    "A01": "A01_2021-Broken_Access_Control",
    "A02": "A02_2021-Cryptographic_Failures",
    "A03": "A03_2021-Injection",
    "A04": "A04_2021-Insecure_Design",
    "A05": "A05_2021-Security_Misconfiguration",
    "A06": "A06_2021-Vulnerable_and_Outdated_Components",
    "A07": "A07_2021-Identification_and_Authentication_Failures",
    "A08": "A08_2021-Software_and_Data_Integrity_Failures",
    "A09": "A09_2021-Security_Logging_and_Monitoring_Failures",
    "A10": "A10_2021-Server-Side_Request_Forgery_%28SSRF%29",
}

# MITRE ATT&CK Enterprise tactics: KB slug -> (tactic ID, official name).
# Checked against https://attack.mitre.org/tactics/enterprise/ on 2026-11-06 (15 tactics).
# TA0005 is now "Stealth" and TA0112 "Defense Impairment" replaced most of the old
# "Defense Evasion"; that old slug is kept so older data still links to TA0005.
TACTICS = {
    "reconnaissance": ("TA0043", "Reconnaissance"),
    "resource-development": ("TA0042", "Resource Development"),
    "initial-access": ("TA0001", "Initial Access"),
    "execution": ("TA0002", "Execution"),
    "persistence": ("TA0003", "Persistence"),
    "privilege-escalation": ("TA0004", "Privilege Escalation"),
    "stealth": ("TA0005", "Stealth"),
    "defense-impairment": ("TA0112", "Defense Impairment"),
    "defense-evasion": ("TA0005", "Defense Evasion"),
    "credential-access": ("TA0006", "Credential Access"),
    "discovery": ("TA0007", "Discovery"),
    "lateral-movement": ("TA0008", "Lateral Movement"),
    "collection": ("TA0009", "Collection"),
    "command-and-control": ("TA0011", "Command and Control"),
    "exfiltration": ("TA0010", "Exfiltration"),
    "impact": ("TA0040", "Impact"),
}

PUBLISHERS = {
    "owasp": "OWASP Top 10:2021",
    "technique": "MITRE ATT&CK",
    "tactic": "MITRE ATT&CK",
    "mitigation": "MITRE ATT&CK",
    "cwe": "MITRE CWE",
    "cve": "NIST NVD",
}

# Display order for cards that no sentence cites.
KIND_ORDER = ("owasp", "cwe", "technique", "tactic", "mitigation", "cve")

_OWASP = re.compile(r"A(0[1-9]|10)")
_TECHNIQUE = re.compile(r"T(\d{4})(?:\.(\d{3}))?")
_CWE = re.compile(r"CWE-(\d{1,5})")
_CVE = re.compile(r"CVE-\d{4}-\d{4,7}")
_MITIGATION = re.compile(r"M1\d{3}")
_MITIGATION_IN_TEXT = re.compile(r"\bM1\d{3}\b")

# Fact value keys that may hold KB IDs.
ID_KEYS = ("ids", "techniques", "cwes", "cves", "goals")


def classify(value: str) -> Optional[Tuple[str, str]]:
    """'A03' -> ('owasp', 'A03'). Returns None for anything that is not a known ID form."""
    v = value.strip()
    if _OWASP.fullmatch(v):
        return "owasp", v
    if _TECHNIQUE.fullmatch(v):
        return "technique", v
    m = _CWE.fullmatch(v.upper())
    if m:
        return "cwe", f"CWE-{int(m.group(1))}"
    if _CVE.fullmatch(v.upper()):
        return "cve", v.upper()
    if _MITIGATION.fullmatch(v):
        return "mitigation", v
    if v.lower() in TACTICS:
        return "tactic", v.lower()
    return None


def official_url(kind: str, ident: str) -> Optional[str]:
    if kind == "owasp":
        page = OWASP_2021_PAGES.get(ident)
        return f"https://owasp.org/Top10/{page}/" if page else None
    if kind == "technique":
        m = _TECHNIQUE.fullmatch(ident)
        if not m:
            return None
        sub = f"/{m.group(2)}" if m.group(2) else ""
        return f"https://attack.mitre.org/techniques/T{m.group(1)}{sub}/"
    if kind == "tactic":
        return f"https://attack.mitre.org/tactics/{TACTICS[ident][0]}/"
    if kind == "mitigation":
        return f"https://attack.mitre.org/mitigations/{ident}/"
    if kind == "cwe":
        return f"https://cwe.mitre.org/data/definitions/{ident.split('-')[1]}.html"
    if kind == "cve":
        return f"https://nvd.nist.gov/vuln/detail/{ident}"
    return None


# ---------------------------------------------------------------- names

def _walk_names(obj: Any, out: Dict[str, str]) -> None:
    """Collects {id: name} from every dict in the engine result that has both.
    Forward results and KB lookups use "id"; backward proof nodes use "goal"."""
    if isinstance(obj, dict):
        ident = obj.get("id") if isinstance(obj.get("id"), str) else obj.get("goal")
        name = obj.get("name")
        if isinstance(ident, str) and isinstance(name, str) and name and ident not in out:
            found = classify(ident)
            if found:
                out[found[1]] = name
        for v in obj.values():
            _walk_names(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _walk_names(v, out)


def _names(response: Dict[str, Any], facts: List[Dict[str, Any]]) -> Dict[str, str]:
    names: Dict[str, str] = {}
    _walk_names((response.get("engine") or {}).get("result"), names)
    for f in facts:
        for pair in (f.get("values") or {}).get("pairs", []):
            ident, _, name = str(pair).partition("|")
            found = classify(ident)
            if found and name and found[1] not in names:
                names[found[1]] = name
    for slug, (_, name) in TACTICS.items():
        names[slug] = name
    return names


# ---------------------------------------------------------------- the builder

def _fact_ids(fact: Dict[str, Any]) -> Iterable[Tuple[str, str]]:
    values = fact.get("values") or {}
    for key in ID_KEYS:
        for v in values.get(key, []):
            found = classify(str(v))
            if found:
                yield found
    for m in _MITIGATION_IN_TEXT.findall(fact.get("text") or ""):
        yield "mitigation", m


def build_sources(response: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Source cards for one AskResponse (as a dict). Empty when there is no explanation."""
    if not response:
        return []
    explanation = response.get("explanation") or {}
    facts = [f for f in explanation.get("facts") or [] if isinstance(f, dict)]
    if not facts:
        return []
    sentences = explanation.get("sentences") or []

    # fact ID -> sentence numbers (1-based, as a reader counts them) that cite it
    cited_by: Dict[str, List[int]] = {}
    for i, s in enumerate(sentences, start=1):
        for fid in (s or {}).get("facts") or []:
            cited_by.setdefault(fid, []).append(i)

    names = _names(response, facts)
    cards: Dict[str, Dict[str, Any]] = {}
    first_seen: Dict[str, int] = {}
    for order, fact in enumerate(facts):
        fid = fact.get("id")
        for kind, ident in _fact_ids(fact):
            card = cards.get(ident)
            if card is None:
                url = official_url(kind, ident)
                if url is None:
                    continue
                display = TACTICS[ident][0] if kind == "tactic" else ident
                card = cards[ident] = {
                    "id": display, "kind": kind, "title": names.get(ident, display),
                    "publisher": PUBLISHERS[kind], "url": url,
                    "cited": False, "facts": [], "sentences": []}
                first_seen[ident] = order
            if fid and fid not in card["facts"]:
                card["facts"].append(fid)
            for n in cited_by.get(fid, []):
                if n not in card["sentences"]:
                    card["sentences"].append(n)

    for card in cards.values():
        card["sentences"].sort()
        card["cited"] = bool(card["sentences"])

    def sort_key(item: Tuple[str, Dict[str, Any]]):
        ident, card = item
        if card["cited"]:                     # reading order: first sentence that cites it
            return (0, card["sentences"][0], first_seen[ident])
        return (1, KIND_ORDER.index(card["kind"]), first_seen[ident])

    return [card for _, card in sorted(cards.items(), key=sort_key)]
