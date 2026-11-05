"""Unit tests for Task 3.2. Uses MockProvider, so no model and no Neo4j needed."""
import pytest

from language import registry
from language.providers import LanguageProvider, MockProvider, ProviderError, extract_json

GOOD = '{"intent": "assess", "indicators": ["no rate limiting"], "goal": null}'
BAD = '{"intent": "assess", "indicators": []}'


# ---------------- extract_json ----------------

@pytest.mark.parametrize("raw", [
    GOOD,
    f"```json\n{GOOD}\n```",
    f"```\n{GOOD}\n```",
    f"  \n{GOOD}\n  ",
])
def test_extract_json_removes_fences_only(raw):
    assert extract_json(raw) == GOOD


def test_extract_json_keeps_chatty_text():
    raw = f"Here you go: {GOOD}"
    assert extract_json(raw) == raw     # left for validation to reject


# ---------------- parse() ----------------

def test_parse_success_first_attempt():
    p = MockProvider([GOOD])
    r = p.parse("My login page has no rate limiting")
    assert r.ok and r.attempts == 1
    assert r.query.indicators == ["no rate limiting"]
    assert r.provider == "mock" and r.raw_output == GOOD


def test_parse_accepts_fenced_reply_and_keeps_raw_for_audit():
    fenced = f"```json\n{GOOD}\n```"
    r = MockProvider([fenced]).parse("x")
    assert r.ok and r.raw_output == fenced


def test_parse_retries_once_with_error_feedback():
    p = MockProvider([BAD, GOOD])
    r = p.parse("x")
    assert r.ok and r.attempts == 2
    retry_messages = p.calls[1]["messages"]
    assert retry_messages[-2] == {"role": "assistant", "content": BAD}
    assert "assess needs at least one indicator" in retry_messages[-1]["content"]


def test_parse_gives_up_after_max_attempts():
    r = MockProvider([BAD, BAD]).parse("x")
    assert not r.ok
    assert r.error_kind == "validation" and r.attempts == 2
    assert r.raw_output == BAD and r.query is None


def test_parse_provider_error_is_not_retried():
    p = MockProvider([ProviderError("timeout"), GOOD])
    r = p.parse("x")
    assert not r.ok and r.error_kind == "provider" and r.error == "timeout"
    assert len(p.calls) == 1


def test_parse_never_raises_on_garbage():
    r = MockProvider(["not json", "{"]).parse("x")
    assert not r.ok and r.error_kind == "validation"


def test_parse_uses_shared_parser_prompt():
    from language import prompts
    p = MockProvider([GOOD])
    p.parse("hello")
    assert p.calls[0]["system"] == prompts.PARSER_SYSTEM
    assert p.calls[0]["messages"] == [{"role": "user", "content": "hello"}]


# ---------------- format() ----------------

def test_format_success():
    r = MockProvider(["  A03 Injection was found.  "]).format({"vulnerabilities": ["A03"]})
    assert r.ok and r.text == "A03 Injection was found."


def test_format_empty_text_fails():
    r = MockProvider(["   "]).format({})
    assert not r.ok and r.error_kind == "validation"


def test_format_provider_error():
    r = MockProvider([ProviderError("rate limited")]).format({})
    assert not r.ok and r.error_kind == "provider"


def test_format_prompt_is_stable_for_same_payload():
    p = MockProvider(["a", "b"])
    p.format({"b": 1, "a": 2})
    p.format({"a": 2, "b": 1})
    assert p.calls[0]["messages"] == p.calls[1]["messages"]


# ---------------- Base class rules ----------------

def test_subclass_must_set_name():
    class NoName(MockProvider):
        name = ""
    with pytest.raises(TypeError):
        NoName([])


def test_subclass_must_implement_adapter_methods():
    class Incomplete(LanguageProvider):
        name = "slm"
    with pytest.raises(TypeError):
        Incomplete(model="x")


# ---------------- Registry ----------------

@pytest.fixture
def clean_registry():
    registry.clear()
    yield
    registry.clear()


def test_registry_returns_same_instance(clean_registry):
    registry.register("slm", lambda: MockProvider([GOOD], model="small"))
    registry.register("llm", lambda: MockProvider([GOOD], model="large"))
    assert registry.available() == ["llm", "slm"]
    assert registry.get_provider("slm") is registry.get_provider("slm")
    assert registry.get_provider("llm").model == "large"


def test_registry_unknown_name(clean_registry):
    with pytest.raises(KeyError):
        registry.get_provider("gpt")


def test_switching_provider_gives_same_engine_input(clean_registry):
    """The React toggle only changes the provider name. The engine input stays the same."""
    registry.register("slm", lambda: MockProvider(['```json\n{"intent":"verify","goal":"a3"}\n```']))
    registry.register("llm", lambda: MockProvider(['{"intent": "verify", "indicators": [], "goal": "A03:2021"}']))
    slm = registry.get_provider("slm").parse("Am I exposed to injection?")
    llm = registry.get_provider("llm").parse("Am I exposed to injection?")
    assert slm.query.to_engine_input() == llm.query.to_engine_input()


def test_cut_off_json_is_retried():
    from language.providers.base import OutputTooLong
    p = MockProvider([OutputTooLong('{"intent": "assess", "indic'), GOOD])
    r = p.parse("x")
    assert r.ok and r.attempts == 2
    assert "too long" in p.calls[1]["messages"][-1]["content"]
