"""Knowledge questions (describe intent): KB lookup -> fact units.

    "What is the severity of broken access control?"
    "CWE-862 weaknesses"
    "How do attackers use T1190?"

No inference is needed: the answer is read straight from the knowledge
snapshot that the engine loaded from Neo4j. The language model never
supplies the knowledge. It only names the topic (parser), and later words
the facts (cited formatter). Three steps are deterministic code:

  1. resolve_topic   which KB entry the user means. IDs written by the user
                     come first, then the model's topic matched to KB names,
                     then KB names found in the user's own text.
  2. detect_aspects  which parts were asked for (severity, CWEs, signs,
                     attacks, fixes), from keywords in the user's text.
                     No keyword means an overview of every part.
  3. lookup + facts  the KB data for that entry, as numbered fact units.

The facts then go through the same cited formatter, sentence checks and
repair as assess and verify answers.

KB snapshot fields used (engine/kb loader, Phase 2 Task 2.4):
    categories        {A01: {name, severity, cvss_range}}
    detection_rules   [rule_id, concludes, requires]
    exploits          {A01: [technique IDs]}
    techniques        {T1190: {name, is_subtechnique}}
    tactics           {T1190: [tactic slugs]}
    owasp_mitigations {A01: [mitigation text]}
    mitre_mitigations {T1190: [{id, name}]}
    cwes              {A01: [CWE IDs]}
    cwe_names         {CWE-862: name}      optional, used when present
"""
import hashlib
import json
import re
from difflib import SequenceMatcher
from typing import Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, ConfigDict

from language.facts import Fact

DESCRIBE_VERSION = "describe-1.0"

MAX_CWES = 10
MAX_TECHNIQUES = 6
MAX_MITIGATIONS = 6
NAME_SIMILARITY = 0.85

Kind = Literal["category", "cwe", "technique", "tactic"]
ASPECTS = ("severity", "cwes", "signs", "attacks", "categories", "mitigations")

# Which aspects make sense for which kind of topic. An overview uses all of them.
ALLOWED: Dict[str, Tuple[str, ...]] = {
    "category": ("severity", "cwes", "signs", "attacks", "mitigations"),
    "cwe": ("categories", "severity", "signs", "attacks", "mitigations"),
    "technique": ("attacks", "categories", "mitigations"),
    "tactic": ("attacks", "categories"),
}
OVERVIEW: Dict[str, Tuple[str, ...]] = {
    "category": ("severity", "cwes", "signs", "attacks", "mitigations"),
    "cwe": ("categories", "severity", "attacks", "mitigations"),
    "technique": ("attacks", "categories", "mitigations"),
    "tactic": ("attacks", "categories"),
}

KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "severity": ("severity", "severe", "dangerous", "danger", "risk", "risky", "cvss", "score",
                 "critical", "serious", "how bad", "impact level"),
    "cwes": ("cwe", "cwes", "weakness", "weaknesses"),
    "signs": ("sign", "signs", "indicator", "indicators", "detect", "detected", "detection",
              "rule", "rules", "symptom", "symptoms", "identify", "recognise", "recognize",
              "how do i know", "look for"),
    "attacks": ("attack", "attacks", "attacker", "attackers", "technique", "techniques",
                "exploit", "exploited", "exploits", "tactic", "tactics", "mitre", "hacker",
                "hackers", "abuse"),
    "categories": ("owasp", "category", "categories", "belong", "belongs", "vulnerability",
                   "vulnerabilities", "maps to", "mapped"),
    "mitigations": ("fix", "fixes", "fixed", "fixing", "mitigate", "mitigated", "mitigation", "mitigations", "prevent",
                    "prevention", "prevented", "protect", "protection", "defend", "defence", "defense",
                    "remediate", "remediation", "avoid", "stop", "secure"),
}

# Words that only name the KIND of topic ("the initial access tactic"),
# so they do not count as asking for an aspect.
KIND_WORDS: Dict[str, Tuple[str, ...]] = {
    "category": ("category", "owasp category"),
    "cwe": ("cwe", "weakness", "weaknesses"),
    "technique": ("technique", "mitre technique", "attack technique"),
    "tactic": ("tactic", "mitre tactic"),
}

_OWASP = re.compile(r"\bA(0?[1-9]|10)(?::2021)?\b", re.IGNORECASE)
_CWE = re.compile(r"\bCWE[-\s]?(\d{1,4})\b", re.IGNORECASE)
_TECH = re.compile(r"\bT\d{4}(?:\.\d{3})?\b", re.IGNORECASE)


class Target(BaseModel):
    """The KB entry a describe question is about."""

    model_config = ConfigDict(extra="forbid")

    kind: Kind
    id: str                     # A01, CWE-862, T1190 or initial-access
    name: str
    method: str                 # how it was found, for the audit trail
    categories: List[str] = []  # CWE only: the OWASP categories it maps to


# ---------------- Small helpers ----------------

def _clean(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text).lower()).strip()


def _get(obj, name, default):
    """Read a snapshot field. Works with the dataclass and with dict fakes."""
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def norm_cwe(value) -> Optional[str]:
    m = re.search(r"\d+", str(value))
    return f"CWE-{int(m.group(0))}" if m else None


def tactic_name(slug: str) -> str:
    return slug.replace("-", " ").title()


def _cwe_map(kb) -> Dict[str, List[str]]:
    """{CWE-862: [A01, ...]}: the reverse of the category -> CWE links."""
    out: Dict[str, set] = {}
    for cat, cwes in _get(kb, "cwes", {}).items():
        for c in cwes:
            key = norm_cwe(c)
            if key:
                out.setdefault(key, set()).add(cat)
    return {k: sorted(v) for k, v in sorted(out.items())}


def _all_tactics(kb) -> List[str]:
    return sorted({t for ts in _get(kb, "tactics", {}).values() for t in ts})


def known_goals(kb) -> set:
    """Every goal backward chaining can prove: categories, techniques, tactics."""
    return (set(_get(kb, "categories", {})) | set(_get(kb, "techniques", {}))
            | set(_all_tactics(kb)))


def _rule_field(rule, name):
    return rule.get(name) if isinstance(rule, dict) else getattr(rule, name, None)


# ---------------- Step 1: topic resolution ----------------

def _ids_in(text: str) -> List[Tuple[str, str]]:
    """IDs written in the text, in order: (kind, normalised id)."""
    found = []
    for m in re.finditer(rf"{_CWE.pattern}|{_TECH.pattern}|{_OWASP.pattern}", text or "",
                         re.IGNORECASE):
        token = m.group(0).upper()
        if token.startswith("CWE"):
            found.append(("cwe", norm_cwe(token)))
        elif token.startswith("T"):
            found.append(("technique", token))
        else:
            found.append(("category", f"A{int(token.split(':')[0][1:]):02d}"))
    return found


def _by_id(kb, kind: str, ident: str, method: str) -> Optional[Target]:
    if kind == "category":
        cat = _get(kb, "categories", {}).get(ident)
        return Target(kind="category", id=ident, name=cat["name"], method=method) if cat else None
    if kind == "technique":
        tech = _get(kb, "techniques", {}).get(ident)
        return Target(kind="technique", id=ident, name=tech["name"], method=method) if tech else None
    if kind == "cwe":
        cats = _cwe_map(kb).get(ident)
        if not cats:
            return None
        name = _get(kb, "cwe_names", {}).get(ident, "")
        return Target(kind="cwe", id=ident, name=name, method=method, categories=cats)
    if kind == "tactic":
        return Target(kind="tactic", id=ident, name=tactic_name(ident), method=method) \
            if ident in _all_tactics(kb) else None
    return None


def _names(kb) -> List[Tuple[str, str, str]]:
    """(clean name, kind, id) for every named KB entry."""
    out = [(_clean(c["name"]), "category", cid) for cid, c in _get(kb, "categories", {}).items()]
    out += [(_clean(t["name"]), "technique", tid) for tid, t in _get(kb, "techniques", {}).items()]
    out += [(_clean(slug), "tactic", slug) for slug in _all_tactics(kb)]
    out += [(_clean(n), "cwe", cid) for cid, n in _get(kb, "cwe_names", {}).items() if n]
    return [n for n in out if n[0]]


def _contains(haystack: str, needle: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])", haystack) is not None


def _by_name(kb, phrase: str, allow_partial: bool) -> Optional[Tuple[str, str, str]]:
    """Match a phrase to a KB name: exact, then a KB name inside the phrase
    (longest first), then (topic only) the phrase inside a KB name, then a
    close spelling."""
    text = _clean(phrase)
    if not text:
        return None
    names = _names(kb)
    for name, kind, ident in names:
        if name == text:
            return kind, ident, "name: exact"
    inside = sorted([n for n in names if len(n[0]) >= 4 and _contains(text, n[0])],
                    key=lambda n: -len(n[0]))
    if inside:
        return inside[0][1], inside[0][2], f"name: '{inside[0][0]}' found"
    if allow_partial and len(text) >= 4:
        holders = [n for n in names if _contains(n[0], text)]
        if len(holders) == 1:                       # only when it points to ONE entry
            return holders[0][1], holders[0][2], f"name: part of '{holders[0][0]}'"
        scored = sorted(((SequenceMatcher(None, text, n[0]).ratio(), n) for n in names),
                        key=lambda x: -x[0])
        if scored and scored[0][0] >= NAME_SIMILARITY:
            n = scored[0][1]
            return n[1], n[2], f"name: close to '{n[0]}' ({scored[0][0]:.2f})"
    return None


def resolve_topic(kb, topic: Optional[str], text: str) -> Tuple[Optional[Target], str]:
    """Return (target, label). `label` names the topic when nothing is found.

    Order: an ID in the model's topic, an ID in the user's text, the topic
    matched to a KB name, then a KB name inside the user's text. A tactic
    slug ("initial-access") is matched like a name.
    """
    ids = _ids_in(topic or "") + _ids_in(text)
    for kind, ident in ids:
        target = _by_id(kb, kind, ident, f"id: {ident}")
        if target:
            return target, ident
    for phrase, partial, source in ((topic, True, "topic"), (text, False, "text")):
        if not phrase:
            continue
        hit = _by_name(kb, phrase, allow_partial=partial)
        if hit:
            kind, ident, how = hit
            target = _by_id(kb, kind, ident, f"{source} {how}")
            if target:
                return target, ident
    label = ids[0][1] if ids else (topic or text).strip()
    return None, label


def resolve_goal(kb, goal: Optional[str], text: str) -> Tuple[Optional[str], Optional[str]]:
    """Verify goals written as names ("broken access control") become IDs.

    Returns (goal, note). The goal is unchanged when it is already a KB goal,
    or when no category, technique or tactic matches it.
    """
    if goal is None:
        return None, None
    known = known_goals(kb)
    if not known or goal in known:
        return goal, None
    target, _ = resolve_topic(kb, goal, text)
    if target and target.kind in ("category", "technique", "tactic"):
        return target.id, f"goal '{goal}' resolved to {target.id} ({target.method})"
    return goal, None


# ---------------- Step 2: aspects ----------------

def detect_aspects(text: str, kind: str, name: str = "") -> Tuple[List[str], bool]:
    """Aspects asked for, from the user's own words. IDs and the topic's own
    name are removed first, so "CWE-862" does not ask for CWEs and "Exploit
    Public-Facing Application" does not ask for attacks.

    Returns (aspects, overview). With no usable keyword, every aspect of the
    overview is returned and overview is True.
    """
    stripped = re.sub(rf"{_CWE.pattern}|{_TECH.pattern}|{_OWASP.pattern}", " ", text or "",
                      flags=re.IGNORECASE)
    low = " " + _clean(stripped) + " "
    if name and _clean(name):
        low = low.replace(" " + _clean(name) + " ", " ")
    for word in sorted(KIND_WORDS.get(kind, ()), key=len, reverse=True):
        low = low.replace(f" {word} ", " ")
    asked = [a for a in ASPECTS if a in ALLOWED[kind]
             and any(f" {k} " in low for k in KEYWORDS[a])]
    if not asked:
        return list(OVERVIEW[kind]), True
    return asked, False


# ---------------- Step 3: lookup ----------------

def _category_data(kb, cid: str) -> dict:
    cat = _get(kb, "categories", {})[cid]
    rules = [r for r in _get(kb, "detection_rules", []) if _rule_field(r, "concludes") == cid]
    techniques = list(_get(kb, "exploits", {}).get(cid, []))
    tech_info = _get(kb, "techniques", {})
    return {
        "id": cid, "name": cat["name"], "severity": cat.get("severity"),
        "cvss_range": cat.get("cvss_range"),
        "cwes": sorted({norm_cwe(c) for c in _get(kb, "cwes", {}).get(cid, []) if norm_cwe(c)},
                       key=lambda c: int(c[4:])),
        "rules": sorted(_rule_field(r, "rule_id") for r in rules),
        "indicators": sorted({i for r in rules for i in (_rule_field(r, "requires") or [])}),
        "techniques": [{"id": t, "name": tech_info.get(t, {}).get("name", t)} for t in techniques],
        "tactics": sorted({ta for t in techniques for ta in _get(kb, "tactics", {}).get(t, [])}),
        "mitigations": list(_get(kb, "owasp_mitigations", {}).get(cid, [])),
    }


def _technique_data(kb, tid: str) -> dict:
    tech = _get(kb, "techniques", {})[tid]
    cats = _get(kb, "categories", {})
    parent = tid.split(".")[0] if "." in tid else None
    return {
        "id": tid, "name": tech["name"], "is_subtechnique": bool(tech.get("is_subtechnique")),
        "parent": ({"id": parent, "name": _get(kb, "techniques", {}).get(parent, {}).get("name", parent)}
                   if parent else None),
        "tactics": list(_get(kb, "tactics", {}).get(tid, [])),
        "categories": [{"id": c, "name": cats[c]["name"]}
                       for c, ts in sorted(_get(kb, "exploits", {}).items()) if tid in ts and c in cats],
        "mitigations": list(_get(kb, "mitre_mitigations", {}).get(tid, [])),
    }


def _tactic_data(kb, slug: str) -> dict:
    tech_info = _get(kb, "techniques", {})
    techniques = sorted(t for t, tas in _get(kb, "tactics", {}).items() if slug in tas)
    cats = _get(kb, "categories", {})
    linked = sorted(c for c, ts in _get(kb, "exploits", {}).items()
                    if c in cats and set(ts) & set(techniques))
    return {
        "id": slug, "name": tactic_name(slug),
        "techniques": [{"id": t, "name": tech_info.get(t, {}).get("name", t)} for t in techniques],
        "categories": [{"id": c, "name": cats[c]["name"]} for c in linked],
    }


def lookup(kb, target: Optional[Target]) -> dict:
    """Raw KB data for the target. This is the audit trail of a describe answer."""
    if target is None:
        return {}
    if target.kind == "category":
        return {"category": _category_data(kb, target.id)}
    if target.kind == "cwe":
        return {"cwe": {"id": target.id, "name": target.name, "categories": target.categories},
                "category": _category_data(kb, target.categories[0])}
    if target.kind == "technique":
        return {"technique": _technique_data(kb, target.id)}
    return {"tactic": _tactic_data(kb, target.id)}


def data_hash(data: dict) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode("utf-8")).hexdigest()


# ---------------- Step 4: fact units ----------------

def _range_text(value) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, (list, tuple)):
        return "-".join(str(v) for v in value)
    return str(value)


def _listed(items: List[str], limit: int) -> Tuple[List[str], str]:
    shown = items[:limit]
    rest = len(items) - len(shown)
    return shown, ", ".join(shown) + (f" and {rest} more" if rest > 0 else "")


def build_describe_facts(target: Optional[Target], data: dict, aspects: List[str],
                         label: str = "") -> List[Fact]:
    facts: List[Fact] = []

    def add(kind, text, sentence, finding, required=True, rules=(), **values):
        facts.append(Fact(
            id=f"F{len(facts) + 1}", kind=kind, finding=finding, text=text, sentence=sentence,
            required=required, rules=list(rules),
            values={k: (sorted(set(v)) if k != "pairs" else list(v)) for k, v in values.items()}))

    if target is None:
        add("unknown", f"'{label}' is not an OWASP category, CWE, technique or tactic in the knowledge base",
            f"'{label}' is not an OWASP category, CWE, MITRE technique or tactic in the knowledge base.",
            None, goals=[label], phrases=[label])
        return facts

    if target.kind in ("category", "cwe"):
        cat = data["category"]
        cid, cname = cat["id"], cat["name"]
        if target.kind == "category":
            add("topic", f"{cid} is {cname}, a category in the OWASP Top 10:2021",
                f"{cname} ({cid}) is a category in the OWASP Top 10:2021.", cid,
                ids=[cid], goals=[cid], phrases=[cname], terms=cname.split())
        else:
            others = target.categories
            listed = ", ".join(others)
            named = f"{target.id} {target.name}".strip()
            add("topic", f"{named} is a weakness (CWE) that the knowledge base maps to {listed} "
                         f"({cname})" if len(others) == 1 else
                         f"{named} is a weakness (CWE) that the knowledge base maps to {listed}",
                f"{named} is a weakness (CWE) that the knowledge base maps to "
                f"{cname} ({cid})." if len(others) == 1 else
                f"{named} is a weakness (CWE) that the knowledge base maps to {listed}.",
                cid, cwes=[target.id], ids=others, goals=[target.id],
                phrases=[cname] + ([target.name] if target.name else []), terms=cname.split())
        if "severity" in aspects and cat.get("severity"):
            sev = str(cat["severity"]).upper()
            rng = _range_text(cat.get("cvss_range"))
            nums = re.findall(r"\d{1,2}\.\d", rng)
            extra = f", CVSS range {rng}" if rng else ""
            add("cat_severity", f"The knowledge base rates {cid} severity {sev}{extra}",
                f"The knowledge base rates {cid} as {sev} severity"
                + (f", with a CVSS range of {rng}." if rng else "."),
                cid, ids=[cid], severity=[sev], numbers=nums)
        if "cwes" in aspects and cat["cwes"]:
            shown, text = _listed(cat["cwes"], MAX_CWES)
            n = len(cat["cwes"])
            add("cwe_list", f"{cid} maps to {n} CWE{'s' if n != 1 else ''}: {text}",
                f"{cid} maps to {n} CWE{'s' if n != 1 else ''}: {text}.",
                cid, ids=[cid], cwes=shown)
        if "signs" in aspects and cat["indicators"]:
            ind = ", ".join(cat["indicators"])
            n = len(cat["rules"])
            add("signs", f"{cid} is detected by {n} rule{'s' if n != 1 else ''}. "
                         f"Signs the knowledge base looks for: {ind}",
                f"The knowledge base detects {cid} with {n} rule{'s' if n != 1 else ''}, "
                f"looking for these signs: {ind}.",
                cid, rules=cat["rules"], ids=[cid], rule_ids=cat["rules"],
                phrases=cat["indicators"], terms=" ".join(cat["indicators"]).split())
        if "attacks" in aspects and cat["techniques"]:
            items = [f"{t['id']} {t['name']}" for t in cat["techniques"]]
            shown, text = _listed(items, MAX_TECHNIQUES)
            techs = [t["id"] for t in cat["techniques"][:MAX_TECHNIQUES]]
            add("techniques_of", f"Attackers can exploit {cid} with these MITRE techniques: {text}",
                f"Attackers can exploit {cid} with these MITRE techniques: {text}.",
                cid, ids=[cid], techniques=techs,
                phrases=[t["name"] for t in cat["techniques"][:MAX_TECHNIQUES]],
                pairs=[f"{t['id']}|{t['name']}" for t in cat["techniques"][:MAX_TECHNIQUES]])
            if cat["tactics"]:
                names = [tactic_name(t) for t in cat["tactics"]]
                add("tactics_of", f"These techniques serve the tactics: {', '.join(names)}",
                    f"These techniques serve the tactics: {', '.join(names)}.",
                    cid, required=False, goals=cat["tactics"], phrases=names)
        if "mitigations" in aspects:
            for m in cat["mitigations"][:MAX_MITIGATIONS]:
                add("mitigation", f"{cid} fix: {m}", f"To fix {cid}: {m}.",
                    cid, ids=[cid], terms=m.split(), phrases=[m])
        return facts

    if target.kind == "technique":
        t = data["technique"]
        tid, tname = t["id"], t["name"]
        parent = (f", a sub-technique of {t['parent']['id']} {t['parent']['name']}"
                  if t.get("parent") else "")
        add("topic", f"{tid} is {tname}, a MITRE ATT&CK technique{parent}",
            f"{tname} ({tid}) is a MITRE ATT&CK technique{parent}.", tid,
            techniques=[tid] + ([t["parent"]["id"]] if t.get("parent") else []), goals=[tid],
            phrases=[tname], terms=tname.split())
        if "attacks" in aspects and t["tactics"]:
            names = [tactic_name(x) for x in t["tactics"]]
            add("tactics_of", f"{tid} serves the tactics: {', '.join(names)}",
                f"{tid} serves the tactics: {', '.join(names)}.", tid,
                techniques=[tid], goals=t["tactics"], phrases=names)
        if "categories" in aspects and t["categories"]:
            items = ", ".join(f"{c['id']} {c['name']}" for c in t["categories"])
            add("categories_of", f"{tid} exploits these OWASP categories: {items}",
                f"{tid} exploits these OWASP categories: {items}.", tid,
                techniques=[tid], ids=[c["id"] for c in t["categories"]],
                phrases=[c["name"] for c in t["categories"]],
                pairs=[f"{c['id']}|{c['name']}" for c in t["categories"]])
        if "mitigations" in aspects:
            for m in t["mitigations"][:MAX_MITIGATIONS]:
                add("mitigation", f"{tid} mitigation: {m['id']} {m['name']}",
                    f"A MITRE mitigation for {tid} is {m['name']} ({m['id']}).", tid,
                    techniques=[tid], terms=m["name"].split(), phrases=[m["name"]])
        return facts

    # tactic
    t = data["tactic"]
    slug, name = t["id"], t["name"]
    add("topic", f"{name} ({slug}) is a MITRE ATT&CK tactic",
        f"{name} is a MITRE ATT&CK tactic.", slug, goals=[slug], phrases=[name], terms=name.split())
    if "attacks" in aspects and t["techniques"]:
        items = [f"{x['id']} {x['name']}" for x in t["techniques"]]
        shown, text = _listed(items, MAX_TECHNIQUES)
        head = t["techniques"][:MAX_TECHNIQUES]
        add("techniques_of", f"Techniques for {name} in the knowledge base: {text}",
            f"The knowledge base links these techniques to {name}: {text}.", slug,
            techniques=[x["id"] for x in head], phrases=[x["name"] for x in head],
            pairs=[f"{x['id']}|{x['name']}" for x in head])
    if "categories" in aspects and t["categories"]:
        items = ", ".join(f"{c['id']} {c['name']}" for c in t["categories"])
        add("categories_of", f"OWASP categories that can lead to {name}: {items}",
            f"These OWASP categories can lead to {name}: {items}.", slug,
            ids=[c["id"] for c in t["categories"]], phrases=[c["name"] for c in t["categories"]],
            pairs=[f"{c['id']}|{c['name']}" for c in t["categories"]])
    return facts


# ---------------- Formatter prompt for describe ----------------

SYSTEM = """You answer a developer's question about a web security concept. The answer
comes from a knowledge base and is given to you as numbered facts (F1, F2, ...).
You only explain these facts.

Rules:
1. Write short, plain sentences. Put each sentence in its own item, and list
   the IDs of the facts it is based on in "facts". Do not write fact IDs
   (F1, F2) inside the text itself.
2. Every name, ID, number, severity level and technical term in a sentence
   must come from the facts it cites. Add nothing from your own knowledge.
3. Cover every fact marked [required]. When you use a fact that lists IDs
   (CWEs, techniques or categories), keep every ID in that list.
4. You may explain what a term means in everyday words, as long as you add
   no new technical facts.
5. This is general knowledge, not an analysis of the user's application.
   Never say that the user's application has this weakness.
6. At most 200 words in total.

Example for the facts
  F1 [required]: A09 is Security Logging and Monitoring Failures, a category in the OWASP Top 10:2021
  F2 [required]: The knowledge base rates A09 severity MEDIUM
{"sentences": [
  {"text": "Security Logging and Monitoring Failures (A09) is a category in the OWASP Top 10:2021.", "facts": ["F1"]},
  {"text": "The knowledge base rates it as medium severity.", "facts": ["F2"]}
]}

Return JSON only: {"sentences": [{"text": "...", "facts": ["F1", "F3"]}]}"""
