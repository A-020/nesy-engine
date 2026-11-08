"""Formal evaluation: hybrid system against a standalone LLM (Gantt row 14, objective O3).

Run from the project root, with the caches off:

    $env:EXPLAIN_CACHE='false'; $env:LLM_CACHE='false'
    python -m scripts.formal_eval run --name main --systems C --tests T1
    python -m scripts.formal_eval run --name main --systems A B --tests T1 T2 T4
    python -m scripts.formal_eval score --name main

`run` is resumable: the same command skips what is done and stops cleanly when the Gemini
quota is used up. `score` needs no model and no Neo4j. It also builds the blind T3 packet
when all 30 answers exist.
"""
import argparse
import sys
from pathlib import Path
from typing import Dict, List

from evaluation import baseline
from evaluation.design import LLM_MODEL, SLM_MODEL, SYSTEMS, TESTS, Design, PARAPHRASE_FILE, TEST_FILE
from evaluation.packet import build_packet
from evaluation.runner import (EvalConfigError, BaselineSystem, HybridSystem, Recorder, check_cache_flags,
                               check_gemini_model, check_no_cache_objects, check_same_as_first_session,
                               file_hash, git_state, now, ollama_digest, run_dir, run_items, settings,
                               write_manifest)
from evaluation.scoring import score_run


def build_systems(wanted: List[str], pipeline) -> List:
    from engine.backward_engine import prove
    from engine.pipeline import to_llm_payload
    from language import config
    from language.providers.gemini import GeminiProvider
    from language.providers.ollama import OllamaProvider
    from language.router import ExplanationCache, Router
    from language.service import NeSyService

    systems = {}
    if "A" in wanted:
        router = Router({"slm": OllamaProvider(model=SLM_MODEL, think=False)}, pipeline.normaliser,
                        large_slm=OllamaProvider(model=SLM_MODEL, think=False,
                                                 text_cap=config.SLM_LARGE_TEXT_CAP),
                        cache=ExplanationCache(config.EXPLAIN_CACHE_DIR, enabled=config.EXPLAIN_CACHE))
        systems["A"] = HybridSystem(NeSyService(pipeline, router, prove, to_llm_payload))
    if "B" in wanted:
        # The same output room as the hybrid's largest formatter call.
        systems["B"] = BaselineSystem("B", OllamaProvider(model=SLM_MODEL, think=False,
                                                          text_cap=config.SLM_LARGE_TEXT_CAP))
    if "C" in wanted:
        systems["C"] = BaselineSystem("C", GeminiProvider(model=LLM_MODEL))
    return [systems[s] for s in wanted]


def pinned(pipeline, digest: str, flags: Dict[str, bool]) -> dict:
    from language.service import NeSyService
    return {"versions": {**NeSyService.versions(), "baseline_prompt": baseline.BASELINE_VERSION},
            "baseline_prompt_hash": baseline.prompt_fingerprint(),
            "kb_fingerprint": pipeline.kb.fingerprint(),
            "models": {"A": SLM_MODEL, "B": SLM_MODEL, "C": LLM_MODEL, "slm_digest": digest},
            "settings": settings(), "cache_flags": flags,
            "test_sets": {TEST_FILE: file_hash(TEST_FILE), PARAPHRASE_FILE: file_hash(PARAPHRASE_FILE)}}


def write_kb_names(directory: Path, kb) -> None:
    import json
    names = {"categories": {k: {"name": v.get("name", "")} for k, v in kb.categories.items()},
             "techniques": {k: {"name": v.get("name", "")} for k, v in kb.techniques.items()},
             "tactics": kb.tactics, "cwe_names": dict(getattr(kb, "cwe_names", {}) or {})}
    (directory / "kb_names.json").write_text(json.dumps(names, indent=2, sort_keys=True), encoding="utf-8")


def command_run(args) -> int:
    from engine.pipeline import Pipeline
    design = Design.load()
    flags = check_cache_flags()
    if "C" in args.systems:
        check_gemini_model()
    digest = ollama_digest()
    pipeline = Pipeline.from_neo4j()
    pin = pinned(pipeline, digest, flags)

    directory = run_dir(args.name)
    directory.mkdir(parents=True, exist_ok=True)
    check_same_as_first_session(directory, pin)
    write_kb_names(directory, pipeline.kb)

    systems = build_systems(args.systems, pipeline)
    check_no_cache_objects(systems)
    recorder = Recorder(directory / "raw.jsonl")
    for system in systems:
        for provider in system.providers:
            recorder.attach(provider, system.tag)

    session = {"start": now(), "git": git_state(), "systems": args.systems, "tests": args.tests}
    print(f"Run folder: {directory}")
    statuses = {}
    try:
        statuses = run_items(systems, args.tests, design, directory, recorder)
    except KeyboardInterrupt:
        session["interrupted"] = True
        print("\nInterrupted. Run the same command to continue.")
    session.update(end=now(), statuses=statuses)
    write_manifest(directory, pin, session)

    for tag, status in statuses.items():
        print(f"System {tag}: {status['already_done'] + status['completed_now']} of {status['planned']} done, "
              f"stopped: {status['stopped'] or 'no'}, failed items: {len(status['failed_items'])}")
    gemini = next((s for s in systems if s.tag == "C"), None)
    if gemini is not None:
        print(f"Gemini quota used today: {gemini.provider.used_today()} of {gemini.provider.rpd}, "
              f"left: {gemini.provider.remaining_requests()}")
    return 0


def command_score(args) -> int:
    design = Design.load()
    directory = run_dir(args.name)
    if not (directory / "answers.jsonl").exists():
        raise EvalConfigError(f"No answers in {directory}")
    note = build_packet(directory, design)
    result = score_run(directory, design, packet_note=note)
    print(result["summary"])
    print(f"Saved results_T1.csv to results_T4.csv and summary.md in {directory}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("--name", required=True)
    run.add_argument("--systems", nargs="+", choices=SYSTEMS, default=list(SYSTEMS))
    run.add_argument("--tests", nargs="+", choices=TESTS, default=list(TESTS))
    score = sub.add_parser("score")
    score.add_argument("--name", required=True)
    args = parser.parse_args(argv)
    try:
        return command_run(args) if args.command == "run" else command_score(args)
    except EvalConfigError as exc:
        print(f"Cannot start: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
