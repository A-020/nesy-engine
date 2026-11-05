"""Unit tests for the knowledge transfer formatter (facts + citations). No model, no Neo4j.

Cases come from real formatter failures in the Task 3.6 run.
"""
import json

import pytest

from language.cited_formatter import CitedFormatter, check_sentence
from language.facts import build_facts, facts_prompt, render_facts
from language.providers import MockProvider, ProviderError

# M01-style payload: A05 has HIGH confidence, the others MEDIUM.
PAYLOAD = {
    "schema_version": "1.0",
    "summary": {"overall_severity": "HIGH", "composite_score": 8.5, "vulnerability_count": 2},
    "findings": [
        {"id": "A03", "name": "Injection", "severity": "HIGH", "score": 8.5, "confidence": "MEDIUM",
         "evidence": ["no parameterized", "unsanitised input"], "rules": ["A03-R2", "A03-R4"],
         "attack_chain": "initial-access (T1189, T1190) -> execution (T1059)",
         "mitigations": ["Use parameterised queries / prepared statements"],
         "related_cves": ["CVE-2026-102425"]},
        {"id": "A05", "name": "Security Misconfiguration", "severity": "HIGH", "score": 7.0,
         "confidence": "HIGH", "evidence": ["stack trace exposed"], "rules": ["A05-R4"],
         "attack_chain": "reconnaissance (T1595)",
         "mitigations": ["Suppress verbose error messages in production"], "related_cves": []},
    ],
    "rule_path": "[A03-R2] -> [A03-R4] -> [A05-R4]",
    "unmatched_input": [],
}
EMPTY = {"schema_version": "1.0",
         "summary": {"overall_severity": "NONE", "composite_score": 0.0, "vulnerability_count": 0},
         "findings": [], "rule_path": "", "unmatched_input": ["uses blockchain"]}

FACTS = build_facts(PAYLOAD)
F = {(f.kind, f.finding): f.id for f in FACTS}           # e.g. ("rating", "A05") -> "F6"


def fid(kind, finding=None):
    return F[(kind, finding)]


# ---------------- Facts ----------------

def test_fact_list_is_deterministic_and_complete():
    assert [f.model_dump() for f in build_facts(PAYLOAD)] == [f.model_dump() for f in FACTS]
    kinds = [f.kind for f in FACTS]
    assert kinds.count("detected") == 2 and kinds.count("mitigation") == 2
    assert FACTS[0].kind == "summary" and FACTS[0].required


def test_detected_fact_carries_rules_for_the_ui():
    f = next(x for x in FACTS if x.kind == "detected" and x.finding == "A03")
    assert f.rules == ["A03-R2", "A03-R4"] and "A03-R2" in f.text


def test_attack_path_and_cves_are_optional():
    optional = {f.kind for f in FACTS if not f.required}
    assert optional == {"attack_path", "cves"}


def test_empty_payload_has_none_and_unmatched_facts():
    facts = build_facts(EMPTY)
    assert [f.kind for f in facts] == ["none", "unmatched"]
    assert "uses blockchain" in render_facts(facts)


def test_prompt_marks_required_facts():
    text = facts_prompt(FACTS)
    assert "F1 [required]: Overall severity HIGH" in text
    assert f"{fid('attack_path', 'A03')}: A03 attack path" in text


# ---------------- Sentence checks ----------------

def ok(text, *ids):
    return check_sentence(text, list(ids), FACTS)


def test_grounded_sentences_pass():
    assert ok("Injection (A03) was found by rules A03-R2 and A03-R4.", fid("detected", "A03")).ok
    assert ok("A03 is a high-severity issue with a score of 8.5 and medium confidence.",
              fid("rating", "A03")).ok
    assert ok("Attackers could get in through T1190.", fid("attack_path", "A03")).ok
    assert ok("The app builds SQL queries from input that is not checked.",
              fid("evidence", "A03")).ok is False      # "SQL" is not in the evidence fact


def test_plain_explanation_without_technical_terms_passes():
    assert ok("This means attackers can change what the database does.",
              fid("detected", "A03")).ok


def test_uncited_sentence_fails():
    assert ok("Something is wrong.").problems == ["cites no fact"]


@pytest.mark.parametrize("text, cite, problem", [
    ("A07 was also found.", ("detected", "A03"), "ID A07"),
    ("This uses T1110.", ("attack_path", "A03"), "technique T1110"),
    ("See CVE-2021-44228.", ("cves", "A03"), "CVE CVE-2021-44228"),
    ("The real score is 9.8.", ("rating", "A03"), "number 9.8"),
    ("It has critical severity.", ("rating", "A03"), "severity CRITICAL"),
    ("Confidence is high.", ("rating", "A03"), "confidence HIGH"),
    ("Rule A03-R9 fired.", ("detected", "A03"), "rule A03-R9"),
    ("Use AES-256 or RSA-2048.", ("mitigation", "A03"), "term AES-256"),      # S03 outside knowledge
])
def test_unsupported_content_fails(text, cite, problem):
    # Strict check: what is wrong before any completion or correction
    from language.cited_formatter import _check_strict
    check = _check_strict(text, [fid(*cite)], FACTS)
    assert not check.ok and any(problem in p for p in check.problems), check.problems


def test_number_must_come_from_cited_fact_not_any_fact():
    # 7.0 is A05's score, but the sentence cites A03's rating
    assert not ok("A03 has a score of 7.0.", fid("rating", "A03")).ok


def test_m01_all_claim_is_caught():
    text = "All findings have HIGH severity and medium confidence."
    check = ok(text, fid("rating", "A03"), fid("rating", "A05"))
    assert not check.ok
    assert any("A05 confidence is HIGH" in p for p in check.problems)


def test_true_all_claim_citing_every_rating_passes():
    text = "Both findings have high severity."
    assert ok(text, fid("rating", "A03"), fid("rating", "A05")).ok


def test_all_claim_must_cite_every_rating():
    check = ok("All findings have high severity.", fid("rating", "A03"))
    assert any("does not cite the rating of A05" in p for p in check.problems)


# ---------------- Formatter flow ----------------

def reply(*sentences):
    return json.dumps({"sentences": [{"text": t, "facts": list(ids)} for t, ids in sentences]})


def test_s02_omission_is_repaired_with_engine_sentence():
    # The model explains A03 well but never mentions A05 (like S02 in the run).
    model = reply(
        ("The overall severity is HIGH with a score of 8.5 across 2 findings.", [fid("summary")]),
        ("Injection (A03) was detected by rules A03-R2 and A03-R4.", [fid("detected", "A03")]),
        ("It is a high-severity issue with a score of 8.5 and medium confidence.",
         [fid("rating", "A03")]),
        ("The evidence is no parameterized and unsanitised input.", [fid("evidence", "A03")]),
        ("Fix it by using parameterised queries.", [fid("mitigation", "A03")]),
    )
    out = CitedFormatter(MockProvider([model])).explain(PAYLOAD)
    assert out.source == "model" and out.metrics["final_coverage"] == 1.0
    assert out.metrics["model_coverage"] < 1.0 and out.metrics["repaired_facts"] == 4
    engine = [s for s in out.sentences if s.source == "engine"]
    assert all("A05" in s.text for s in engine)
    assert "Security Misconfiguration (A05) was detected" in out.text


def test_rejected_sentence_is_dropped_and_its_fact_repaired():
    model = reply(("All findings have HIGH severity and medium confidence.",
                   [fid("rating", "A03"), fid("rating", "A05")]))
    out = CitedFormatter(MockProvider([model])).explain(PAYLOAD)
    assert out.metrics["rejected_sentences"] == 1 and out.metrics["accepted_sentences"] == 0
    assert all(s.source == "engine" for s in out.sentences)     # the false claim is gone
    assert "A05 has HIGH severity, a score of 7.0 and HIGH confidence." in out.text
    assert out.metrics["final_coverage"] == 1.0


def test_repair_sentence_is_placed_after_its_finding():
    model = reply(("Injection (A03) was detected by rules A03-R2 and A03-R4.",
                   [fid("detected", "A03")]))
    out = CitedFormatter(MockProvider([model])).explain(PAYLOAD)
    texts = [s.text for s in out.sentences]
    i_detect = texts.index("Injection (A03) was detected by rules A03-R2 and A03-R4.")
    assert texts[i_detect + 1].startswith("A03 has HIGH severity")


def test_unknown_fact_id_is_retried():
    bad = json.dumps({"sentences": [{"text": "x", "facts": ["F99"]}]})
    good = reply(("No vulnerability was identified.", ["F1"]),
                 ("'uses blockchain' was not recognised by the knowledge base.", ["F2"]))
    p = MockProvider([bad, good])
    out = CitedFormatter(p).explain(EMPTY)
    assert out.source == "model" and out.metrics["model_coverage"] == 1.0
    assert p.calls[0]["kind"] == "json_long"


def test_provider_failure_falls_back_to_all_facts():
    out = CitedFormatter(MockProvider([ProviderError("quota")])).explain(PAYLOAD)
    assert out.source == "fallback" and out.error == "quota"
    assert out.text == render_facts(FACTS)
    assert all(s.source == "engine" for s in out.sentences)


def test_same_payload_gives_same_fact_list_and_prompt():
    p = MockProvider([reply(("x", ["F1"])), reply(("y", ["F1"]))])
    f = CitedFormatter(p)
    a, b = f.explain(PAYLOAD), f.explain(PAYLOAD)
    assert [x.model_dump() for x in a.facts] == [x.model_dump() for x in b.facts]
    assert p.calls[0]["messages"] == p.calls[1]["messages"]


# ---------------- Inline citations (cite-1.1, from the first real run) ----------------

from language.cited_formatter import split_sentences  # noqa: E402

KNOWN = {f.id for f in FACTS}


def test_inline_markers_become_citations_and_are_removed():
    det, rat = fid("detected", "A03"), fid("rating", "A03")
    text = f"Injection was found ({det}). It is a high-severity issue with a score of 8.5 ({rat})."
    parts = split_sentences(text, [], KNOWN)
    assert parts == [("Injection was found.", [det], []),
                     ("It is a high-severity issue with a score of 8.5.", [rat], [])]


def test_sentence_without_marker_inherits_item_citations():
    parts = split_sentences("One. Two.", ["F1"], KNOWN)
    assert [p[1] for p in parts] == [["F1"], ["F1"]]


def test_fact_id_used_as_a_word_is_rejected():
    parts = split_sentences("F3 states A03 has HIGH severity.", ["F3"], KNOWN)
    assert parts[0][2] == ["fact ID written in the text"]


def test_unknown_inline_fact_is_reported():
    parts = split_sentences("Something (F99).", [], KNOWN)
    assert "cites unknown fact F99" in parts[0][2]


def test_real_s01_style_reply_is_now_mostly_accepted():
    s, d, r, e = fid("summary"), fid("detected", "A03"), fid("rating", "A03"), fid("evidence", "A03")
    m = fid("mitigation", "A03")
    model = json.dumps({"sentences": [{"text":
        f"The app has a high-severity issue ({s}). This issue is injection ({d}). "
        f"The evidence is unsanitised input ({e}). The fix is to use parameterised queries ({m}).",
        "facts": [s, d, e, m]}]})
    out = CitedFormatter(MockProvider([model])).explain(PAYLOAD)
    assert out.metrics["model_sentences"] == 4 and out.metrics["accepted_sentences"] == 4
    assert "(F" not in out.text
    assert r in [x for s_ in out.sentences if s_.source == "engine" for x in s_.facts]  # rating repaired


def test_mfa_matches_multi_factor_in_cited_fact():
    facts = build_facts({**PAYLOAD, "findings": [{**PAYLOAD["findings"][0], "id": "A07",
        "name": "Identification and Authentication Failures",
        "mitigations": ["Implement multi-factor authentication"]}]})
    m = next(f.id for f in facts if f.kind == "mitigation")
    assert check_sentence("Turn on MFA for all users.", [m], facts).ok
    assert not check_sentence("Use a hardware HSM.", [m], facts).ok


# ---------------- Expression check: citing is not stating (second real run) ----------------

from language.cited_formatter import _stem, expresses  # noqa: E402

BY_ID = {f.id: f for f in FACTS}


@pytest.mark.parametrize("a, b", [("use", "using"), ("disable", "disabling"), ("log", "logging"),
                                  ("policy", "policies"), ("enforce", "enforcing")])
def test_stemmer_joins_word_forms(a, b):
    assert _stem(a) == _stem(b)


def test_detected_fact_needs_id_or_full_name():
    f = BY_ID[fid("detected", "A05")]
    assert expresses(f, "Security misconfiguration was found.")
    assert expresses(f, "A05 was found.")
    assert not expresses(f, "Your app has three high-severity issues.")
    assert not expresses(f, "There is a misconfiguration.")       # partial name


def test_rating_needs_a_value():
    f = BY_ID[fid("rating", "A03")]
    assert expresses(f, "It has medium confidence.")
    assert not expresses(f, "Attackers can manipulate data.")


def test_m01_cited_but_not_stated_is_repaired_before_the_finding():
    # Real M01 pattern: the A03 detection fact is cited by a vague opening
    # sentence, and the sentence naming Injection was rejected.
    model = reply(
        ("Your app has two high-severity issues.", [fid("summary"), fid("detected", "A03")]),
        ("The first is an injection vulnerability with high confidence.", [fid("rating", "A03")]),
        ("This lets attackers manipulate data through unsanitised input.",
         [fid("rating", "A03"), fid("evidence", "A03")]),
        ("Fix it by using parameterised queries.", [fid("mitigation", "A03")]),
    )
    out = CitedFormatter(MockProvider([model])).explain(PAYLOAD)
    texts = [s.text for s in out.sentences]
    detect = "Injection (A03) was detected by rules A03-R2, A03-R4."
    assert detect in texts
    assert texts.index(detect) < texts.index("This lets attackers manipulate data through unsanitised input.")
    # check-1.3: the false "high confidence" is corrected to the engine's MEDIUM
    assert "The first is an injection vulnerability with medium confidence." in texts
    assert out.metrics["over_citation_rate"] > 0
    assert out.metrics["final_coverage"] == 1.0


# ---------------- Citation completion, plurals, placement (third real run) ----------------

A02 = {"schema_version": "1.0",
       "summary": {"overall_severity": "HIGH", "composite_score": 7.5, "vulnerability_count": 1},
       "findings": [{"id": "A02", "name": "Cryptographic Failures", "severity": "HIGH", "score": 7.5,
                     "confidence": "MEDIUM", "evidence": ["md5"], "rules": ["A02-R2"],
                     "attack_chain": "credential-access (T1552)",
                     "mitigations": ["Disable deprecated protocols (SSL, TLS 1.0/1.1)",
                                     "Encrypt all sensitive data at rest and in transit"],
                     "related_cves": []}],
       "rule_path": "[A02-R2]", "unmatched_input": []}
A02_FACTS = build_facts(A02)
A02_FIX1, A02_FIX2 = [f.id for f in A02_FACTS if f.kind == "mitigation"]
A02_RATING = next(f.id for f in A02_FACTS if f.kind == "rating")


def test_s03_tls_sentence_is_completed_with_the_right_fact():
    text = "Disable old protocols like SSL and TLS 1.0/1.1, and encrypt sensitive data."
    c = check_sentence(text, [A02_FIX2], A02_FACTS)        # model cited only the second fix
    assert c.ok and c.added_facts == [A02_FIX1]
    assert set(c.facts) == {A02_FIX1, A02_FIX2}


def test_wrong_level_is_corrected_not_accepted_as_is():
    c = check_sentence("A02 is a high-severity issue with high confidence.", [A02_RATING], A02_FACTS)
    assert c.ok and c.text == "A02 is a high-severity issue with medium confidence."
    assert c.corrections == ["high -> medium confidence"]


def test_completion_stays_inside_the_finding():
    # 7.0 belongs to A05; the sentence is about A03, so A05's facts are not candidates
    c = check_sentence("A03 has a score of 7.0.", [fid("rating", "A03")], FACTS)
    assert not c.ok and c.added_facts == []


def test_completion_adds_rating_when_severity_is_stated():
    c = check_sentence("This high-severity issue comes from md5.",
                       [next(f.id for f in A02_FACTS if f.kind == "evidence")], A02_FACTS)
    assert c.ok and A02_RATING in c.added_facts


def test_plural_term_matches_singular_fact():
    a10 = build_facts({**A02, "findings": [{**A02["findings"][0], "id": "A10",
                       "name": "Server-Side Request Forgery",
                       "evidence": ["server fetches user url"], "mitigations": []}]})
    ev = next(f.id for f in a10 if f.kind == "evidence")
    assert check_sentence("The server fetches user URLs without checks.", [ev], a10).ok


def test_detected_repair_is_not_put_before_the_summary():
    model = reply(
        ("Your app has two high-severity issues.", [fid("summary"), fid("detected", "A03")]),
        ("This lets attackers manipulate data through unsanitised input.", [fid("evidence", "A03")]),
    )
    out = CitedFormatter(MockProvider([model])).explain(PAYLOAD)
    texts = [s.text for s in out.sentences]
    assert texts[0] == "Your app has two high-severity issues."
    assert texts[1] == "Injection (A03) was detected by rules A03-R2, A03-R4."



# ---------------- Formatter v2 (check-1.3) ----------------

from language.cited_formatter import _same_stem  # noqa: E402


def test_correction_keeps_case_and_records_change():
    c = check_sentence("Confidence is HIGH for this one.", [fid("rating", "A03")], FACTS)
    assert c.ok and c.text == "Confidence is MEDIUM for this one."


def test_no_correction_for_sentence_about_two_findings():
    c = check_sentence("A03 and A05 both have low severity.",
                       [fid("rating", "A03"), fid("rating", "A05")], FACTS)
    assert not c.ok and c.corrections == []


def test_no_correction_when_other_problems_exist():
    c = check_sentence("It has high confidence and uses T1110.", [fid("rating", "A03")], FACTS)
    assert not c.ok


def test_correct_level_needs_no_correction():
    c = check_sentence("It has medium confidence.", [fid("rating", "A03")], FACTS)
    assert c.ok and c.corrections == []


def test_prefix_stems_join_fail_and_failures():
    assert _same_stem("fail", "failur") and not _same_stem("log", "login")


def test_s02_paraphrase_of_fix_is_now_expressed():
    f = build_facts({**A02, "findings": [{**A02["findings"][0],
                     "mitigations": ["Log and alert on access control failures"]}]})
    m = next(x for x in f if x.kind == "mitigation")
    assert expresses(m, "You should also monitor for failed access attempts.")
    assert not expresses(m, "You should review the code.")


def test_repairs_follow_kind_order():
    model = reply(("Injection (A03) was detected by rules A03-R2 and A03-R4.", [fid("detected", "A03")]),
                  ("Fix it by using parameterised queries.", [fid("mitigation", "A03")]))
    texts = [s.text for s in CitedFormatter(MockProvider([model])).explain(PAYLOAD).sentences]
    i = texts.index("Injection (A03) was detected by rules A03-R2 and A03-R4.")
    assert texts[i + 1].startswith("A03 has HIGH severity")            # rating right after detection
    assert texts[i + 2].startswith("The evidence for A03")
    assert texts[i + 3] == "Fix it by using parameterised queries."


def test_fact_id_reply_triggers_one_retry_and_keeps_the_better_reply():
    s1, d = fid("summary"), fid("detected", "A03")
    bad = reply((f"{s1} shows high severity.", [s1]), (f"{d} found injection.", [d]))
    good = reply(("The overall severity is HIGH.", [s1]),
                 ("Injection (A03) was detected by rules A03-R2 and A03-R4.", [d]))
    p = MockProvider([bad, good])
    out = CitedFormatter(p).explain(PAYLOAD)
    assert out.metrics["retried"] == 1 and out.metrics["accepted_sentences"] == 2
    assert "Do not write fact IDs" in p.calls[1]["messages"][-1]["content"]


def test_no_retry_for_a_good_reply():
    p = MockProvider([reply(("The overall severity is HIGH.", [fid("summary")]))])
    out = CitedFormatter(p).explain(PAYLOAD)
    assert out.metrics["retried"] == 0 and len(p.calls) == 1


# ---------------- Formatter v3 (check-1.4), from the v2 test set 2 run ----------------

@pytest.mark.parametrize("text, expected", [
    ("The application has two high-severity issues with an overall score of 8.5 and high confidence.",
     "The application has two high-severity issues with an overall score of 8.5."),
    ("Your app has 2 high-severity issues, with a score of 8.5 and with confidence of high.",
     "Your app has 2 high-severity issues, with a score of 8.5."),
    ("Overall it is high severity and high confidence, with a score of 8.5.",
     "Overall it is high severity, with a score of 8.5."),
])
def test_summary_confidence_clause_is_removed(text, expected):
    c = check_sentence(text, [fid("summary")], FACTS)
    assert c.ok and c.text == expected
    assert c.corrections == ["removed unsupported confidence from summary"]


def test_summary_strip_does_not_hide_other_errors():
    c = check_sentence("The app has two issues with a score of 7.5 and high confidence.",
                       [fid("summary")], FACTS)
    assert not c.ok                                   # 7.5 is not the composite score


def test_summary_strip_only_for_summary_sentences():
    # A sentence about one finding is CORRECTED to its value, not stripped
    c = check_sentence("A03 has high confidence.", [fid("rating", "A03")], FACTS)
    assert c.ok and c.text == "A03 has medium confidence."


def test_hyphen_insensitive_terms():
    f = build_facts({**A02, "findings": [{**A02["findings"][0], "evidence": ["sha1", "weak cipher"]}]})
    ev = next(x.id for x in f if x.kind == "evidence")
    assert check_sentence("The evidence shows SHA-1 and weak ciphers.", [ev], f).ok


def test_prompt_example_no_longer_ends_with_confidence():
    from language.cited_formatter import SYSTEM
    example = SYSTEM.split("Example")[1]
    assert "and high confidence" not in example
    assert "Never give a confidence level in a summary" in SYSTEM
