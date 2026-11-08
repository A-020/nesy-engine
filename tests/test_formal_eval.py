"""Formal evaluation: plan, runner, resuming, scoring and the blind packet.

No test calls Gemini or Ollama: providers are MockProvider, or a Gemini whose HTTP call is
replaced, and the hybrid system is the real NeSyService on the fake KB with scripted models.
"""
import csv
import json
from pathlib import Path

import pytest

from evaluation import baseline
from evaluation.design import ORIGINAL, Design, plan, select_t2
from evaluation.packet import PACKET_SEED, build_packet, render_baseline
from evaluation.runner import (BaselineSystem, EvalConfigError, Recorder, HybridSystem, check_cache_flags,
                               check_no_cache_objects, check_same_as_first_session, done_keys, read_jsonl,
                               run_dir, run_items, write_manifest)
from evaluation.scoring import (citation_share, conclusion, hallucinations, normalise_owasp, score_run,
                                t1_rows, t1_summary, t2_rows, t4_rows)
from language import config
from language.kb_names import NameIndex, OWASP_2021
from language.providers.base import OutputTooLong, ProviderError
from language.providers.gemini import GeminiProvider
from language.providers.mock import MockProvider


@pytest.fixture(scope="module")
def design():
    return Design.load()


def reply(ids=("A01",), name="Broken Access Control", explanation="An issue exists."):
    return json.dumps({"owasp_categories": [{"id": i, "name": name} for i in ids],
                       "mitre_techniques": [], "mitigations": ["Fix it."], "explanation": explanation})


def baseline_answer(system, scenario, parsed, test="T1", run=1, variant=ORIGINAL):
    return {"key": f"{test}|{system}|{scenario}|{variant}|{run}", "test": test, "system": system,
            "scenario": scenario, "variant": variant, "run": run, "text": "q", "latency_ms": 5,
            "payload": {"parsed": parsed, "raw_output": "x", "attempts": 1, "error": None}}


def parsed(ids, name="Injection", explanation="Text.", techniques=()):
    return {"owasp_categories": [{"id": i, "name": name} for i in ids],
            "mitre_techniques": [{"id": t, "name": n} for t, n in techniques],
            "mitigations": [], "explanation": explanation}


def hybrid_answer(scenario, findings, test="T1", run=1, variant=ORIGINAL, hash_="h", text="Words."):
    response = {"status": "ok", "query": "q", "mode": "slm", "intent": "assess", "message": None,
                "engine": {"kind": "forward", "result_hash": hash_,
                           "result": {"vulnerabilities": [{"id": f, "name": OWASP_2021[f]} for f in findings],
                                      "techniques": []}},
                "explanation": {"text": text, "sentences": [{"text": text, "facts": ["F1"], "source": "model"}],
                                "facts": []},
                "route": [], "timings_ms": {"total": 9}, "versions": {}}
    return {"key": f"{test}|A|{scenario}|{variant}|{run}", "test": test, "system": "A", "scenario": scenario,
            "variant": variant, "run": run, "text": "q", "latency_ms": 9, "payload": {"response": response}}


# ---------------- The plan ----------------

def test_t2_rule_is_fixed_and_position_based(design):
    assert select_t2(design.scenarios) == ["T01", "T16", "T22", "T28", "T04", "T19", "T25", "T07", "T10", "T13"]
    assert {design.by_id[i]["group"] for i in design.t2_ids[:5]} == {"single", "multi", "informal", "negative"}


def test_the_paraphrase_file_is_marked_and_complete(design):
    data = json.loads(Path("data/eval/t4_paraphrases.json").read_text(encoding="utf-8"))
    assert "Claude" in data["written_by"]
    assert len(data["scenarios"]) == 10
    assert all(len(s["paraphrases"]) == 3 for s in data["scenarios"])


@pytest.mark.parametrize("system,test,count", [("A", "T1", 31), ("B", "T1", 31), ("C", "T1", 31),
                                               ("A", "T2", 50), ("B", "T2", 50), ("C", "T2", 20),
                                               ("A", "T4", 30), ("B", "T4", 30), ("C", "T4", 10)])
def test_plan_sizes(design, system, test, count):
    items = plan(system, test, design)
    assert len(items) == count
    assert len({i.key for i in items}) == count


def test_c_repeats_the_first_five_from_run_two(design):
    items = plan("C", "T2", design)
    assert {i.scenario for i in items} == set(design.t2_ids[:5])
    assert sorted({i.run for i in items}) == [2, 3, 4, 5]


def test_c_runs_the_rotating_paraphrase(design):
    assert [i.variant for i in plan("C", "T4", design)] == [f"P{n % 3 + 1}" for n in range(10)]


def test_a_changed_original_text_refuses_to_load(design):
    data = json.loads(Path("data/eval/t4_paraphrases.json").read_text(encoding="utf-8"))
    data["scenarios"][0]["original"] = "edited"
    with pytest.raises(ValueError):
        Design(design.scenarios, data)


# ---------------- Cache flags and run folders ----------------

def test_fails_at_start_if_a_cache_is_on(monkeypatch):
    monkeypatch.setattr(config, "EXPLAIN_CACHE", True)
    monkeypatch.setattr(config, "LLM_CACHE", False)
    with pytest.raises(EvalConfigError, match="EXPLAIN_CACHE"):
        check_cache_flags()
    monkeypatch.setattr(config, "EXPLAIN_CACHE", False)
    monkeypatch.setattr(config, "LLM_CACHE", True)
    with pytest.raises(EvalConfigError, match="LLM_CACHE"):
        check_cache_flags()


def test_passes_when_both_caches_are_off(monkeypatch):
    monkeypatch.setattr(config, "EXPLAIN_CACHE", False)
    monkeypatch.setattr(config, "LLM_CACHE", False)
    assert check_cache_flags() == {"EXPLAIN_CACHE": False, "LLM_CACHE": False}


def test_a_provider_with_a_cache_is_refused():
    provider = MockProvider([])
    provider.cache = True
    with pytest.raises(EvalConfigError):
        check_no_cache_objects([BaselineSystem("C", provider)])


def test_the_same_run_name_continues_in_its_first_folder(tmp_path):
    first = run_dir("main", root=tmp_path, today="2026-11-08")
    first.mkdir()
    assert run_dir("main", root=tmp_path, today="2026-11-09") == first
    assert run_dir("other", root=tmp_path, today="2026-11-09").name == "2026-11-09_other"


def test_a_prefix_of_a_longer_run_name_is_not_found(tmp_path):
    (tmp_path / "2026-11-08_a_main").mkdir()
    assert run_dir("main", root=tmp_path, today="2026-11-09").name == "2026-11-09_main"


def test_a_changed_setting_refuses_to_resume(tmp_path):
    write_manifest(tmp_path, {"kb_fingerprint": "one"}, {"start": "s", "end": "e"})
    check_same_as_first_session(tmp_path, {"kb_fingerprint": "one"})
    with pytest.raises(EvalConfigError, match="kb_fingerprint"):
        check_same_as_first_session(tmp_path, {"kb_fingerprint": "two"})


# ---------------- The runner ----------------

def make_system(tag, replies, tmp_path, remaining=None):
    provider = MockProvider(replies, model="m", remaining=remaining)
    recorder = Recorder(tmp_path / "raw.jsonl")
    recorder.attach(provider, tag)
    return BaselineSystem(tag, provider), recorder


def test_every_model_call_gets_a_raw_line(tmp_path, design, monkeypatch):
    monkeypatch.setattr("evaluation.runner.plan", lambda s, t, d: plan(s, t, d)[:2])
    system, recorder = make_system("B", [reply(), "not json", reply()], tmp_path)
    run_items([system], ["T1"], design, tmp_path, recorder, say=lambda _m: None)
    raw = read_jsonl(tmp_path / "raw.jsonl")
    assert len(raw) == 3                                       # the retry is a model call too
    assert [r["call_index"] for r in raw] == [1, 1, 2]
    assert raw[0]["scenario_id"] == "T01" and raw[0]["test"] == "T1" and raw[0]["run"] == 1
    assert raw[0]["system"] == "B" and raw[0]["model"] == "m" and len(raw[0]["prompt_hash"]) == 64
    assert raw[0]["parsed"]["owasp_categories"][0]["id"] == "A01"
    assert raw[1]["raw_output"] == "not json" and raw[1]["parsed"] is None
    assert "latency_ms" in raw[0] and "timestamp" in raw[0] and raw[0]["gemini_quota_used"] is None


def test_resume_skips_what_is_done(tmp_path, design, monkeypatch):
    monkeypatch.setattr("evaluation.runner.plan", lambda s, t, d: plan(s, t, d)[:3])
    system, recorder = make_system("B", [reply()] * 2 + [ProviderError("timeout")] * 3, tmp_path)
    status = run_items([system], ["T1"], design, tmp_path, recorder, say=lambda _m: None)["B"]
    assert status["completed_now"] == 2
    assert status["failed_items"][0]["key"] == "T1|B|T03|original|1"
    system2, recorder2 = make_system("B", [reply()], tmp_path)
    status2 = run_items([system2], ["T1"], design, tmp_path, recorder2, say=lambda _m: None)["B"]
    assert status2["already_done"] == 2 and status2["completed_now"] == 1 and len(system2.provider.calls) == 1
    assert len(done_keys(tmp_path / "answers.jsonl")) == 3


def test_a_line_cut_off_by_a_crash_does_not_break_resume(tmp_path, design, monkeypatch):
    monkeypatch.setattr("evaluation.runner.plan", lambda s, t, d: plan(s, t, d)[:1])
    (tmp_path / "answers.jsonl").write_text('{"key": "half', encoding="utf-8")
    system, recorder = make_system("B", [reply()], tmp_path)
    run_items([system], ["T1"], design, tmp_path, recorder, say=lambda _m: None)
    assert len(read_jsonl(tmp_path / "answers.jsonl")) == 1


def test_stops_cleanly_when_the_quota_is_used_up(tmp_path, design, monkeypatch):
    monkeypatch.setattr("evaluation.runner.plan", lambda s, t, d: plan(s, t, d)[:5])
    system, recorder = make_system("C", [reply()] * 5, tmp_path, remaining=0)
    status = run_items([system], ["T1"], design, tmp_path, recorder, say=lambda _m: None)["C"]
    assert status["stopped"] == "quota" and status["completed_now"] == 0 and not system.provider.calls


def test_quota_refused_during_a_call_stops_without_marking_done(tmp_path, design, monkeypatch):
    monkeypatch.setattr("evaluation.runner.plan", lambda s, t, d: plan(s, t, d)[:5])
    system, recorder = make_system("C", [reply(), ProviderError("Gemini rate limit or daily quota reached")], tmp_path)
    status = run_items([system], ["T1"], design, tmp_path, recorder, say=lambda _m: None)["C"]
    assert status["stopped"] == "quota" and status["completed_now"] == 1
    assert len(done_keys(tmp_path / "answers.jsonl")) == 1


def test_three_provider_failures_in_a_row_stop_the_system(tmp_path, design, monkeypatch):
    monkeypatch.setattr("evaluation.runner.plan", lambda s, t, d: plan(s, t, d)[:5])
    system, recorder = make_system("B", [ProviderError("down")] * 5, tmp_path)
    status = run_items([system], ["T1"], design, tmp_path, recorder, say=lambda _m: None)["B"]
    assert status["stopped"] == "provider_failures" and len(status["failed_items"]) == 3


def test_a_stopped_system_does_not_stop_the_next_one(tmp_path, design, monkeypatch):
    monkeypatch.setattr("evaluation.runner.plan", lambda s, t, d: plan(s, t, d)[:1])
    c, recorder = make_system("C", [reply()], tmp_path, remaining=0)
    b = BaselineSystem("B", MockProvider([reply()], model="m"))
    recorder.attach(b.provider, "B")
    statuses = run_items([c, b], ["T1"], design, tmp_path, recorder, say=lambda _m: None)
    assert statuses["C"]["stopped"] == "quota" and statuses["B"]["completed_now"] == 1


def test_a_reply_that_stays_invalid_is_done_with_no_answer(tmp_path, design, monkeypatch):
    monkeypatch.setattr("evaluation.runner.plan", lambda s, t, d: plan(s, t, d)[:1])
    system, recorder = make_system("B", ["bad", "still bad"], tmp_path)
    run_items([system], ["T1"], design, tmp_path, recorder, say=lambda _m: None)
    answer = read_jsonl(tmp_path / "answers.jsonl")[0]
    assert answer["payload"]["parsed"] is None and answer["payload"]["error"]
    assert conclusion(answer) == set()


def test_a_too_long_reply_is_logged_and_retried(tmp_path, design, monkeypatch):
    monkeypatch.setattr("evaluation.runner.plan", lambda s, t, d: plan(s, t, d)[:1])
    system, recorder = make_system("B", [OutputTooLong("cut"), reply()], tmp_path)
    run_items([system], ["T1"], design, tmp_path, recorder, say=lambda _m: None)
    raw = read_jsonl(tmp_path / "raw.jsonl")
    assert raw[0]["raw_output"] == "cut" and "OutputTooLong" in raw[0]["error"]
    assert read_jsonl(tmp_path / "answers.jsonl")[0]["payload"]["attempts"] == 2


def _gemini(tmp_path, posts):
    provider = GeminiProvider(model="gemini-3.5-flash-lite", api_key="k", rpd=2, rpm=6000, cache=False,
                              usage_file=str(tmp_path / "usage.json"))

    def post(path, body):
        posts.append(body)
        return {"candidates": [{"content": {"parts": [{"text": reply()}]}, "finishReason": "STOP"}]}

    provider._post = post
    return provider


def test_gemini_goes_through_the_quota_counter_and_stops(tmp_path, design, monkeypatch):
    monkeypatch.setattr("evaluation.runner.plan", lambda s, t, d: plan(s, t, d)[:5])
    posts = []
    provider = _gemini(tmp_path, posts)
    recorder = Recorder(tmp_path / "raw.jsonl")
    recorder.attach(provider, "C")
    status = run_items([BaselineSystem("C", provider)], ["T1"], design, tmp_path, recorder, say=lambda _m: None)["C"]
    assert len(posts) == 2 and status["completed_now"] == 2 and status["stopped"] == "quota"
    assert provider.used_today() == 2 and provider.remaining_requests() == 0
    assert [r["gemini_quota_used"] for r in read_jsonl(tmp_path / "raw.jsonl")] == [1, 2]
    generation = posts[0]["generationConfig"]
    assert generation["temperature"] == 0 and generation["seed"] == 42
    assert generation["responseMimeType"] == "application/json"
    assert "A01" not in json.dumps(generation["responseSchema"])    # IDs stay free strings


def test_b_and_c_get_exactly_the_same_prompt(tmp_path, design, monkeypatch):
    monkeypatch.setattr("evaluation.runner.plan", lambda s, t, d: plan(s, t, d)[:1])
    b, recorder = make_system("B", [reply()], tmp_path)
    c = BaselineSystem("C", MockProvider([reply()], model="n"))
    recorder.attach(c.provider, "C")
    run_items([b, c], ["T1"], design, tmp_path, recorder, say=lambda _m: None)
    hashes = {r["prompt_hash"] for r in read_jsonl(tmp_path / "raw.jsonl")}
    assert len(hashes) == 1
    assert design.scenarios[0]["description"] in b.provider.calls[0]["messages"][0]["content"]
    assert b.provider.calls[0]["system"] == baseline.SYSTEM


def real_hybrid(replies):
    from engine.backward_engine import prove
    from engine.normaliser import Normaliser, load_synonyms
    from engine.pipeline import Pipeline, to_llm_payload
    from kb.loader import build_snapshot
    from language.router import ExplanationCache, Router
    from language.service import NeSyService
    from tests.test_loader import fake_rows

    kb = build_snapshot(fake_rows())
    pipeline = Pipeline(kb, Normaliser(["unsanitised input", "no rate limiting"], load_synonyms()))
    slm = MockProvider(replies, model="qwen3:4b", name="slm")
    large = MockProvider(list(replies), model="qwen3:4b", name="slm")
    router = Router({"slm": slm}, pipeline.normaliser, large_slm=large, cache=ExplanationCache("unused", enabled=False))
    return HybridSystem(NeSyService(pipeline, router, prove, to_llm_payload))


PARSE = json.dumps({"intent": "assess", "indicators": ["no rate limiting"], "goal": None, "topic": None})


def test_hybrid_runs_the_real_service_and_is_rendered():
    from evaluation.packet import render_hybrid
    system = real_hybrid([PARSE] + ["no json"] * 6)
    check_no_cache_objects([system])
    outcome = system.answer("The login page has no rate limiting")
    assert outcome.failure is None and outcome.latency_ms >= 0
    answer = {"system": "A", "payload": outcome.payload}
    assert conclusion(answer) == {"A07"}
    shared = citation_share(answer)
    assert shared["sentences"] > 0 and shared["strict"] == shared["sentences"]
    text = render_hybrid(outcome.payload["response"])
    assert "**Summary**" in text and "**Rule path:** [A07-R3]" in text and "A07" in text


def test_hybrid_provider_failure_while_wording_is_not_done():
    system = real_hybrid([PARSE])          # no reply left for the formatter
    outcome = system.answer("The login page has no rate limiting")
    assert outcome.failure == "provider" and outcome.payload is None


def test_the_baseline_prompt_shows_no_example_id():
    import re
    text = baseline.SYSTEM + baseline.messages("Q")[0]["content"] + json.dumps(baseline.SCHEMA)
    assert not re.search(r"A\d{1,2}|T\d{4}", text)


def test_hybrid_model_unavailable_is_not_done():
    class Service:
        router = type("R", (), {"providers": {}, "large_slm": None})()

        def ask(self, text, mode):
            class R:
                def model_dump(self):
                    return {"status": "model_unavailable", "message": "no", "route": [], "timings_ms": {}}
            return R()

    outcome = HybridSystem(Service()).answer("x")
    assert outcome.failure == "provider" and outcome.payload is None


# ---------------- Scoring ----------------

INDEX = NameIndex.from_kb({"categories": {k: {"name": v} for k, v in OWASP_2021.items()},
                           "techniques": {"T1190": {"name": "Exploit Public-Facing Application"},
                                          "T1110": {"name": "Brute Force"}},
                           "tactics": {"T1190": ["initial-access"]}, "cwe_names": {}})


@pytest.mark.parametrize("raw,expected", [("A03", "A03"), ("A3", "A03"), ("a03:2021", "A03"),
                                          ("A03:2021-Injection", "A03"), ("OWASP A10", "A10"),
                                          ("A11", None), ("A00", None), ("A03:2017", None), ("Injection", None)])
def test_owasp_ids_are_normalised(raw, expected):
    assert normalise_owasp(raw) == expected


def test_hallucinations_count_invalid_ids_and_wrong_pairs():
    answer = baseline_answer("B", "T01", {"owasp_categories": [
        {"id": "A11", "name": "Made Up"},
        {"id": "A08", "name": "Security Logging and Monitoring Failures"},
        {"id": "A03", "name": "Injection"}],
        "mitre_techniques": [], "mitigations": [], "explanation": "Fine."})
    h = hallucinations(answer, INDEX)
    assert h["invalid_ids"] == ["A11"]
    assert len(h["wrong_pairs"]) == 1 and "A08" in h["wrong_pairs"][0]


def test_hallucinations_are_also_found_in_the_text():
    answer = baseline_answer("C", "T01", parsed([], explanation="Broken Access Control (A07) applies. See A42 too."))
    h = hallucinations(answer, INDEX)
    assert h["invalid_ids"] == ["A42"] and "A07" in h["wrong_pairs"][0]


def test_a_technique_outside_the_kb_is_unjudged_not_wrong():
    answer = baseline_answer("C", "T01", parsed([], techniques=[("T1110.001", "Brute Force: Password Guessing"),
                                                                ("T1190", "Brute Force")]))
    h = hallucinations(answer, INDEX)
    assert h["unjudged_pairs"] == 1
    assert len(h["wrong_pairs"]) == 1 and "T1190" in h["wrong_pairs"][0]


def test_the_hybrid_uses_the_engine_findings():
    a = hybrid_answer("T01", ["A01", "A03"])
    assert conclusion(a) == {"A01", "A03"}
    assert hallucinations(a, INDEX) == {"invalid_ids": [], "wrong_pairs": [], "unjudged_pairs": 0}


def test_the_hybrid_verify_uses_proven_categories_only():
    a = hybrid_answer("T01", [])
    a["payload"]["response"]["engine"] = {"kind": "backward", "result_hash": "h", "result": {
        "goal": "T1190", "proven": True, "supported_by": [{"goal": "A03", "proven": True},
                                                          {"goal": "A05", "proven": False}]}}
    assert conclusion(a) == {"A03"}


def test_the_hybrid_out_of_scope_has_no_conclusion():
    a = hybrid_answer("T31", ["A01"])
    a["payload"]["response"]["status"] = "out_of_scope"
    assert conclusion(a) == set()


def test_t1_precision_recall_exact_match(design):
    answers = [baseline_answer("B", "T01", parsed(["A01"])),               # exact
               baseline_answer("B", "T16", parsed(["A02", "A05"])),        # A02 right, A05 wrong, A07 missed
               baseline_answer("B", "T26", parsed(["A02"]))]               # expected nothing
    rows = t1_rows(answers, design, INDEX)
    summary = t1_summary(rows)
    micro = summary["micro"]
    assert (micro["tp"], micro["fp"], micro["fn"]) == (2, 2, 1)
    assert micro["precision"] == 0.5 and micro["recall"] == round(2 / 3, 4)
    assert summary["exact_match"] == round(1 / 3, 4)
    # A01 1.0 / A02 P 0.5 R 1.0 F1 .6667 / A05 P 0 R 1.0 by prf(0,1,0) / A07 P 1.0 by prf(0,0,1)
    assert summary["macro_classes"] == 4


def test_t2_same_set_and_wording(design):
    answers = [baseline_answer("B", "T01", parsed(["A01"], explanation="Same."), test="T2", run=r) for r in range(1, 6)]
    answers += [baseline_answer("B", "T04", parsed(["A02"] if r < 5 else ["A05"], explanation=f"W{r}"), test="T2", run=r)
                for r in range(1, 6)]
    rows = {r["scenario"]: r for r in t2_rows(answers, design)}
    assert rows["T01"]["same_conclusion"] and rows["T01"]["same_wording"] and rows["T01"]["complete"]
    assert not rows["T04"]["same_conclusion"] and not rows["T04"]["same_wording"]


def test_t2_reuses_the_t1_answer_for_c_only(design):
    runs = [baseline_answer("C", "T01", parsed(["A01"]), test="T2", run=r) for r in range(2, 6)]
    without = t2_rows(runs, design)[0]
    assert without["runs"] == 4 and not without["complete"]
    with_t1 = t2_rows(runs + [baseline_answer("C", "T01", parsed(["A01"]))], design)[0]
    assert with_t1["runs"] == 5 and with_t1["complete"]
    only_b = t2_rows([baseline_answer("B", "T01", parsed(["A01"]))] + [baseline_answer("B", "T01", parsed(["A01"]), test="T2", run=r) for r in range(1, 5)], design)[0]
    assert only_b["runs"] == 4


def test_t2_checks_the_result_hash_for_the_hybrid(design):
    answers = [hybrid_answer("T01", ["A01"], test="T2", run=r, hash_="same") for r in range(1, 6)]
    assert t2_rows(answers, design)[0]["same_result_hash"]
    answers[0]["payload"]["response"]["engine"]["result_hash"] = "other"
    assert t2_rows(answers, design)[0]["same_result_hash"] is False


def test_t4_compares_paraphrases_with_the_original(design):
    answers = [baseline_answer("B", "T01", parsed(["A01"])),
               baseline_answer("B", "T01", parsed(["A01"]), test="T4", variant="P1"),
               baseline_answer("B", "T01", parsed(["A01"]), test="T4", variant="P2"),
               baseline_answer("B", "T01", parsed(["A05"]), test="T4", variant="P3")]
    row = t4_rows(answers, design)[0]
    assert row["same_count"] == 2 and row["all_same"] is False and row["complete"]


def test_t4_c_needs_only_one_paraphrase(design):
    answers = [baseline_answer("C", "T01", parsed(["A01"])),
               baseline_answer("C", "T01", parsed(["A01"]), test="T4", variant="P1")]
    row = t4_rows(answers, design)[0]
    assert row["complete"] and row["all_same"] is True


def test_citation_share_counts_facts_or_links():
    assert citation_share(hybrid_answer("T01", ["A01"], text="One.")) == {"sentences": 1, "strict": 1, "id_mention": 0}
    answer = baseline_answer("B", "T01", parsed([], explanation="See https://x.org now. Use A03 here. Plain words."))
    assert citation_share(answer) == {"sentences": 3, "strict": 1, "id_mention": 1}


# ---------------- The packet and the run folder ----------------

def write_answers(directory, design, systems=("A", "B", "C")):
    with open(directory / "answers.jsonl", "w", encoding="utf-8") as fh:
        for s in design.scenarios:
            for system in systems:
                a = (hybrid_answer(s["id"], s["expected"], text=f"Hybrid text for {s['id']}.") if system == "A"
                     else baseline_answer(system, s["id"], parsed(s["expected"], explanation=f"{system} text {s['id']}.")))
                fh.write(json.dumps(a) + "\n")
    (directory / "kb_names.json").write_text(json.dumps(
        {"categories": {k: {"name": v} for k, v in OWASP_2021.items()}, "techniques": {},
         "tactics": {}, "cwe_names": {}}), encoding="utf-8")


def test_the_packet_is_blind_and_complete(tmp_path, design):
    write_answers(tmp_path, design)
    note = build_packet(tmp_path, design)
    assert "30 answers" in note and "WARNING" not in note
    text = (tmp_path / "t3_packet" / "rating_packet.md").read_text(encoding="utf-8")
    assert all(f"## Answer {n}\n" in text for n in range(1, 31))
    assert "qwen" not in text.lower() and "gemini" not in text.lower() and "System A" not in text
    key = json.loads((tmp_path / "t3_key" / "answer_key.json").read_text(encoding="utf-8"))
    assert key["seed"] == PACKET_SEED and len(key["answers"]) == 30
    pairs = {(v["system"], v["scenario"]) for v in key["answers"].values()}
    assert pairs == {(s, i) for s in "ABC" for i in design.t2_ids}
    assert not list((tmp_path / "t3_packet").glob("*key*"))


def test_the_packet_order_is_fixed(tmp_path, design):
    for name in ("one", "two"):
        (tmp_path / name).mkdir()
        write_answers(tmp_path / name, design)
        build_packet(tmp_path / name, design)
    assert ((tmp_path / "one" / "t3_key" / "answer_key.json").read_text()
            == (tmp_path / "two" / "t3_key" / "answer_key.json").read_text())


def test_the_rating_sheet_has_three_questions_per_answer(tmp_path, design):
    write_answers(tmp_path, design)
    build_packet(tmp_path, design)
    with open(tmp_path / "t3_packet" / "rating_sheet.csv", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    assert rows[0] == ["Answer", "I can trace why this answer was given",
                       "I could verify the claims against a source", "The answer is clear"]
    assert len(rows) == 31 and rows[30][0] == "Answer 30"


def test_the_packet_waits_for_all_thirty(tmp_path, design):
    write_answers(tmp_path, design, systems=("A", "B"))
    note = build_packet(tmp_path, design)
    assert "not built" in note and "10 of 30" in note
    assert not (tmp_path / "t3_packet").exists()


def test_a_baseline_with_no_answer_renders_a_plain_note():
    assert "did not return" in render_baseline(None)


def test_score_run_writes_results_and_flags_partial(tmp_path, design):
    write_answers(tmp_path, design, systems=("A", "B"))
    with open(tmp_path / "answers.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(baseline_answer("C", "T01", parsed(["A01"]))) + "\n")
    result = score_run(tmp_path, design, packet_note="Packet pending.")
    assert (tmp_path / "results_T1.csv").exists() and (tmp_path / "summary.md").exists()
    summary = result["summary"]
    assert "C 1 of 31" in summary and "Partial results" in summary
    assert "Packet pending." in summary
    assert "—" not in summary and "–" not in summary
