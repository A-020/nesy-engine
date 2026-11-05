"""Task 4.6 tests: follow-up context in NeSyService.ask().

Uses the fakes from tests/test_service.py (Task 3.9). No model and no Neo4j.
"""
from tests.test_service import PROVEN_A03, parse, service, summary_reply


def test_no_context_behaves_exactly_as_before():
    svc, _ = service(parse("assess", ["no rate limiting"]), summary_reply())
    r = svc.ask("My login has no rate limiting.")
    assert svc.pipeline.calls == [["no rate limiting"]]
    assert r.context["carried"] == [] and "context" not in r.engine


def test_assess_reasons_over_context_plus_new_indicators():
    svc, _ = service(parse("assess", ["no rate limiting"]), summary_reply())
    r = svc.ask("Also there is no rate limiting.", context=["unsanitised input"])
    assert r.status == "ok"
    assert svc.pipeline.calls == [["no rate limiting", "unsanitised input"]]
    assert r.engine["context"] == ["unsanitised input"]
    assert r.context["carried"] == ["unsanitised input"]


def test_context_is_sorted_and_deduplicated():
    svc, _ = service(parse("assess", ["no rate limiting"]), summary_reply())
    # The phrase must be in the text: the parser's grounding check drops
    # any indicator the user did not actually write.
    svc.ask("There is no rate limiting.", context=["verbose error", "no mfa", "verbose error"])
    assert svc.pipeline.calls == [["no rate limiting", "no mfa", "verbose error"]]


def test_ungrounded_new_indicator_is_dropped_and_context_still_used():
    """A follow-up with no new evidence runs on the context alone."""
    svc, _ = service(parse("assess", ["no rate limiting"]), summary_reply())
    svc.ask("What else should I check?", context=["unsanitised input"])
    assert svc.pipeline.calls == [["unsanitised input"]]


def test_verify_uses_context_as_evidence():
    reply = summary_reply("F1", "Injection (A03) is proven from the evidence.")
    svc, proofs = service(parse("verify", [], "A03"), reply, proof=PROVEN_A03)
    r = svc.ask("So is my app open to A03?", context=["unsanitised input"])
    assert r.status == "ok" and r.intent == "verify"
    assert proofs == [("A03", ["unsanitised input"])]
    assert r.context["carried"] == ["unsanitised input"]
    assert r.context["combined"] == ["unsanitised input"]


def test_out_of_scope_ignores_context():
    svc, proofs = service(parse("out_of_scope"))
    r = svc.ask("Give me a recipe for nasi lemak.", context=["unsanitised input"])
    assert r.status == "out_of_scope" and r.context is None
    assert svc.pipeline.calls == [] and proofs == []


def test_response_with_context_is_json_serialisable():
    import json
    svc, _ = service(parse("assess", ["no rate limiting"]), summary_reply())
    json.dumps(svc.ask("There is no rate limiting.", context=["unsanitised input"]).model_dump())
