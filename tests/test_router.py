"""Unit tests for Task 3.7 (manual model selection). No model, no Neo4j.

The system never switches models on its own. These tests check that every
answer comes from the chosen model, or from the engine's own sentences when
the chosen model cannot answer.
"""
import json

import pytest

from language.providers import MockProvider, ProviderError
from language.router import ExplanationCache, Router
from tests.test_cited import PAYLOAD, fid
from tests.test_parser import FakeNormaliser

PARSE_OK = json.dumps({"intent": "assess", "indicators": ["no rate limiting"], "goal": None})
PARSE_BAD = json.dumps({"intent": "assess", "indicators": []})      # fails validation

LARGE = {**PAYLOAD, "summary": {**PAYLOAD["summary"], "vulnerability_count": 3},
         "findings": PAYLOAD["findings"] + [{**PAYLOAD["findings"][0], "id": "A07",
                                             "name": "Identification and Authentication Failures"}]}


def explain_reply(text="The overall severity is HIGH with a composite score of 8.5."):
    return json.dumps({"sentences": [{"text": text, "facts": [fid("summary")]}]})


def slm(*replies):
    return MockProvider(list(replies), name="slm", model="qwen3:4b")


def llm(*replies, remaining=20):
    return MockProvider(list(replies), name="llm", model="gemini", remaining=remaining)


def router(s, l=None, large=None, cache=None, mode="slm"):
    providers = {"slm": s}
    if l is not None:
        providers["llm"] = l
    return Router(providers, FakeNormaliser(), large_slm=large, cache=cache, default_mode=mode)


# ---------------- Parse ----------------

def test_default_parses_with_slm():
    s, l = slm(PARSE_OK), llm()
    out, step = router(s, l).parse("there is no rate limiting")
    assert out.ok and step.used == "slm" and step.message is None and len(l.calls) == 0


def test_llm_choice_parses_with_llm_only():
    s, l = slm(), llm(PARSE_OK)
    out, step = router(s, l).parse("there is no rate limiting", mode="llm")
    assert step.used == "llm" and step.model == "gemini" and len(s.calls) == 0


def test_llm_out_of_quota_is_not_called_and_never_switches():
    s, l = slm(PARSE_OK), llm(PARSE_OK, remaining=0)
    out, step = router(s, l).parse("x", mode="llm")
    assert not out.ok and len(l.calls) == 0 and len(s.calls) == 0
    assert "daily quota used up" in step.message and "Switch to the local model" in step.message


def test_slm_outage_reports_and_never_switches():
    l = llm(PARSE_OK)
    out, step = router(slm(ProviderError("Ollama down")), l).parse("x")
    assert not out.ok and len(l.calls) == 0
    assert "Ollama down" in step.message and "Switch to Gemini" in step.message


def test_validation_failure_has_no_switch_message():
    out, step = router(slm(PARSE_BAD, PARSE_BAD), llm()).parse("x")
    assert not out.ok and step.message is None


def test_auto_mode_no_longer_exists():
    with pytest.raises(ValueError):
        router(slm()).parse("x", mode="auto")


def test_llm_not_configured():
    out, step = router(slm()).parse("x", mode="llm")
    assert not out.ok and "not configured" in step.message


# ---------------- Explain ----------------

def test_explain_uses_the_chosen_model():
    s, l = slm(), llm(explain_reply())
    exp, step = router(s, l).explain(PAYLOAD, mode="llm")
    assert step.used == "llm" and exp.source == "model" and len(s.calls) == 0


def test_large_result_on_slm_uses_larger_cap_same_model():
    s, big = slm(), MockProvider([explain_reply()], name="slm", model="qwen3:4b")
    exp, step = router(s, large=big).explain(LARGE)
    assert step.used == "slm" and len(s.calls) == 0 and len(big.calls) == 1


def test_large_result_on_llm_stays_on_llm():
    s, l = slm(), llm(explain_reply())
    exp, step = router(s, l).explain(LARGE, mode="llm")
    assert step.used == "llm" and len(s.calls) == 0


def test_llm_outage_shows_engine_sentences_not_slm():
    s = slm(explain_reply())
    exp, step = router(s, llm(ProviderError("timeout"))).explain(PAYLOAD, mode="llm")
    assert exp.source == "fallback" and step.used == "engine" and len(s.calls) == 0
    assert exp.metrics["final_coverage"] == 1.0
    assert "timeout" in step.message and "Switch to the local model" in step.message


def test_llm_out_of_quota_shows_engine_sentences_without_calling():
    l = llm(explain_reply(), remaining=1)
    exp, step = router(slm(), l).explain(PAYLOAD, mode="llm")
    assert step.used == "engine" and len(l.calls) == 0 and "only 1 requests left" in step.message
    assert all(s.source == "engine" for s in exp.sentences)


# ---------------- Cache ----------------

def test_cache_returns_same_text_without_calling(tmp_path):
    cache = ExplanationCache(str(tmp_path), enabled=True)
    s = slm(explain_reply("First wording, HIGH severity."), explain_reply("Other wording."))
    r = router(s, cache=cache)
    first, _ = r.explain(PAYLOAD)
    second, step = r.explain(PAYLOAD)
    assert second.text == first.text and step.cached and len(s.calls) == 1


def test_cache_survives_a_restart(tmp_path):
    router(slm(explain_reply()), cache=ExplanationCache(str(tmp_path))).explain(PAYLOAD)
    s2 = slm()
    exp, step = router(s2, cache=ExplanationCache(str(tmp_path))).explain(PAYLOAD)
    assert step.cached and len(s2.calls) == 0


def test_cache_is_per_model(tmp_path):
    cache = ExplanationCache(str(tmp_path))
    assert cache.key(PAYLOAD, slm()) != cache.key(PAYLOAD, llm())


def test_outage_result_is_not_cached(tmp_path):
    cache = ExplanationCache(str(tmp_path))
    r = router(slm(ProviderError("down"), explain_reply()), cache=cache)
    r.explain(PAYLOAD)
    exp, step = r.explain(PAYLOAD)
    assert not step.cached and exp.source == "model"


def test_disabled_cache_calls_every_time(tmp_path):
    s = slm(explain_reply(), explain_reply())
    r = router(s, cache=ExplanationCache(str(tmp_path), enabled=False))
    r.explain(PAYLOAD)
    r.explain(PAYLOAD)
    assert len(s.calls) == 2


@pytest.mark.parametrize("mode, expected", [
    ("llm", "Gemini (LLM) could not answer (daily quota used up). Switch to the local model (SLM) to try again."),
    ("slm", "The local model (SLM) could not answer (down). Switch to Gemini (LLM) to try again."),
])
def test_message_wording(mode, expected):
    from language.router import unavailable_message
    detail = "daily quota used up" if mode == "llm" else "down"
    assert unavailable_message(mode, detail) == expected
