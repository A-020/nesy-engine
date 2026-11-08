"""The resumable evaluation runner.

Files in data/eval/<date>_<run_name>/:
    raw.jsonl      one line per model call
    answers.jsonl  one line per finished answer; this is what makes the run resumable
    manifest.json  git commit, versions, KB fingerprint, models, settings, cache flags, sessions
    kb_names.json  the KB names, so scoring needs no Neo4j

Resuming: the same command skips every item already in answers.jsonl. The folder is found by
run name, so a run started yesterday continues in yesterday's folder. A session refuses to
start if the versions, KB, models, settings or test sets differ from the first session.

Stopping: when the Gemini quota is used up the system stops cleanly and the others continue.
Other provider failures do not mark the item as done; after MAX_FAILURES in a row the
system stops too.
"""
import hashlib
import json
import os
import subprocess
import time
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set

from evaluation import baseline
from evaluation.design import LLM_MODEL, SLM_MODEL, Design, Item, plan
from language import config
from language.providers.base import LanguageProvider, extract_json

EVAL_ROOT = Path("data/eval")
MAX_FAILURES = 3


class EvalConfigError(Exception):
    """The run must not start."""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _append(path: Path, record: dict) -> None:
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def read_jsonl(path: Path) -> List[dict]:
    """Every complete line. A line cut off by a crash is ignored."""
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def _repair_tail(path: Path) -> None:
    """After a crash in the middle of a line, end that line so the next append starts clean."""
    if path.exists() and path.stat().st_size:
        with open(path, "rb+") as fh:
            fh.seek(-1, os.SEEK_END)
            if fh.read(1) != b"\n":
                fh.write(b"\n")


def run_dir(name: str, root: Path = EVAL_ROOT, today: Optional[str] = None) -> Path:
    """The existing folder of this run name, else a new dated one."""
    if not name or any(c in name for c in '/\\:*?"<>|'):
        raise EvalConfigError(f"Bad run name: {name!r}")
    found = sorted(p for p in root.glob(f"*_{name}") if p.is_dir()
                   and len(p.name) == 11 + len(name) and p.name[:4].isdigit())
    if found:
        return found[0]
    return root / f"{today or datetime.now().strftime('%Y-%m-%d')}_{name}"


# ---------------- Recording ----------------

class Recorder:
    """Wraps a provider's two low-level methods, so every model call gets a raw.jsonl line."""

    def __init__(self, path: Path):
        self.path = path
        self.item: Optional[Item] = None
        self.call_index = 0

    def start(self, item: Item) -> None:
        self.item = item
        self.call_index = 0

    def attach(self, provider: LanguageProvider, system: str) -> None:
        json_call = provider._complete_json
        text_call = provider._complete_text

        def complete_json(sys_prompt, messages, schema, long_output=False):
            return self._call(provider, system, "json", long_output, sys_prompt, messages, schema,
                              lambda: json_call(sys_prompt, messages, schema, long_output))

        def complete_text(sys_prompt, messages):
            return self._call(provider, system, "text", False, sys_prompt, messages, None,
                              lambda: text_call(sys_prompt, messages))

        provider._complete_json = complete_json             # on this instance only
        provider._complete_text = complete_text

    def _call(self, provider, system, kind, long_output, sys_prompt, messages, schema, fn):
        self.call_index += 1
        item = self.item
        started = now()
        t = time.perf_counter()
        raw, error, parsed = "", None, None
        try:
            raw = fn()
            return raw
        except Exception as exc:
            raw, error = str(exc), f"{type(exc).__name__}: {exc}"
            raise
        finally:
            if error is None or error.startswith("OutputTooLong"):
                try:
                    parsed = json.loads(extract_json(raw))
                except ValueError:
                    parsed = None
            _append(self.path, {
                "timestamp": started, "system": system, "model": provider.model,
                "scenario_id": item.scenario if item else None, "test": item.test if item else None,
                "variant": item.variant if item else None, "run": item.run if item else None,
                "item_key": item.key if item else None, "call_index": self.call_index,
                "kind": kind, "long_output": long_output,
                "prompt_hash": prompt_hash(sys_prompt, messages, schema),
                "raw_output": raw, "parsed": parsed,
                "latency_ms": int((time.perf_counter() - t) * 1000),
                "gemini_quota_used": _quota_used(provider), "error": error})


def _quota_used(provider) -> Optional[int]:
    used = getattr(provider, "used_today", None)
    return used() if callable(used) else None


def prompt_hash(system: str, messages: List[dict], schema: Optional[dict]) -> str:
    body = {"system": system, "messages": messages, "schema": schema}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()


# ---------------- Systems ----------------

@dataclass
class Outcome:
    payload: Optional[Dict[str, Any]]    # None when the item must be tried again
    latency_ms: int
    failure: Optional[str] = None        # None, "quota" or "provider"
    detail: Optional[str] = None


def _classify(detail: str) -> str:
    return "quota" if "quota" in (detail or "").lower() else "provider"


class BaselineSystem:
    """B or C: the provider answers the fair prompt alone."""

    def __init__(self, tag: str, provider: LanguageProvider):
        self.tag = tag
        self.provider = provider
        self.providers = [provider]

    def quota_left(self) -> Optional[int]:
        return self.provider.remaining_requests()

    def answer(self, text: str) -> Outcome:
        s = self.provider.structured(baseline.SYSTEM, baseline.messages(text), baseline.SCHEMA,
                                     baseline.BaselineAnswer.model_validate_json, long_output=True)
        if s.error_kind == "provider":
            return Outcome(None, s.latency_ms, _classify(s.error), s.error)
        parsed = s.value.model_dump() if s.value is not None else None
        return Outcome({"parsed": parsed, "raw_output": s.raw_output, "attempts": s.attempts,
                        "error": s.error}, s.latency_ms)


class HybridSystem:
    """A: the full service. No answer ever comes from a cache here."""

    tag = "A"

    def __init__(self, service):
        self.service = service
        router = service.router
        self.providers = [p for p in [router.providers.get("slm"), router.large_slm] if p is not None]

    def quota_left(self) -> Optional[int]:
        return None

    def answer(self, text: str) -> Outcome:
        response = self.service.ask(text, mode="slm").model_dump()
        total = response["timings_ms"].get("total", 0)
        if response["status"] == "model_unavailable":
            return Outcome(None, total, "provider", response.get("message"))
        for step in response["route"]:
            if step["used"] == "engine" and step.get("message"):       # the model could not be reached
                return Outcome(None, total, "provider", step["message"])
        return Outcome({"response": response}, total)


# ---------------- The run ----------------

def done_keys(answers_path: Path) -> Set[str]:
    return {r["key"] for r in read_jsonl(answers_path)}


def run_items(systems: Sequence[Any], tests: Sequence[str], design: Design, directory: Path,
              recorder: Recorder, say: Callable[[str], None] = print) -> Dict[str, dict]:
    """Run every planned item not yet done. Returns one status per system."""
    answers = directory / "answers.jsonl"
    _repair_tail(answers)
    _repair_tail(recorder.path)
    finished = done_keys(answers)
    statuses: Dict[str, dict] = {}

    for system in systems:
        items = [i for test in tests for i in plan(system.tag, test, design)]
        todo = [i for i in items if i.key not in finished]
        status = {"planned": len(items), "already_done": len(items) - len(todo), "completed_now": 0,
                  "failed_items": [], "stopped": None}
        statuses[system.tag] = status
        say(f"System {system.tag}: {len(items)} planned, {status['already_done']} already done, "
            f"{len(todo)} to run")
        failures = 0
        for item in todo:
            left = system.quota_left()
            if left is not None and left <= 0:
                status["stopped"] = "quota"
                say(f"System {system.tag}: quota used up. Stopping cleanly before {item.key}.")
                break
            recorder.start(item)
            outcome = system.answer(item.text)
            if outcome.failure:
                status["failed_items"].append({"key": item.key, "failure": outcome.failure,
                                               "detail": (outcome.detail or "")[:300]})
                say(f"  {item.key}: {outcome.failure} failure: {(outcome.detail or '')[:160]}")
                if outcome.failure == "quota":
                    status["stopped"] = "quota"
                    break
                failures += 1
                if failures >= MAX_FAILURES:
                    status["stopped"] = "provider_failures"
                    say(f"System {system.tag}: {MAX_FAILURES} provider failures in a row. Stopping.")
                    break
                continue
            failures = 0
            _append(answers, {"key": item.key, "test": item.test, "system": item.system,
                              "scenario": item.scenario, "variant": item.variant, "run": item.run,
                              "text": item.text, "timestamp": now(), "latency_ms": outcome.latency_ms,
                              "payload": outcome.payload})
            finished.add(item.key)
            status["completed_now"] += 1
            quota = "" if left is None else f"  quota left {system.quota_left()}"
            say(f"  {item.key}: done in {outcome.latency_ms} ms{quota}")
    return statuses


# ---------------- Preflight and manifest ----------------

def check_cache_flags() -> Dict[str, bool]:
    flags = {"EXPLAIN_CACHE": bool(config.EXPLAIN_CACHE), "LLM_CACHE": bool(config.LLM_CACHE)}
    on = [k for k, v in flags.items() if v]
    if on:
        raise EvalConfigError(
            f"{' and '.join(on)} must be off for evaluation runs. "
            "In PowerShell: $env:EXPLAIN_CACHE='false'; $env:LLM_CACHE='false'")
    return flags


def check_no_cache_objects(systems: Sequence[Any]) -> None:
    """The flags are checked at start; this checks the objects really built from them."""
    for system in systems:
        router = getattr(getattr(system, "service", None), "router", None)
        if router is not None and router.cache.enabled:
            raise EvalConfigError("The explanation cache of system A is on")
        for provider in system.providers:
            if getattr(provider, "cache", False):
                raise EvalConfigError(f"The response cache of {provider.model} is on")


def check_gemini_model() -> None:
    if config.LLM_MODEL != LLM_MODEL:
        raise EvalConfigError(f"LLM_MODEL is {config.LLM_MODEL}, the evaluation uses {LLM_MODEL}")
    if not config.GEMINI_API_KEY:
        raise EvalConfigError("GEMINI_API_KEY is not set")


def ollama_digest(model: str = SLM_MODEL) -> str:
    """The exact model build. Reads the model list only; generates nothing."""
    with urllib.request.urlopen(config.OLLAMA_HOST + "/api/tags", timeout=10) as response:
        data = json.loads(response.read().decode("utf-8"))
    for entry in data.get("models", []):
        if entry.get("name") == model:
            return entry.get("digest", "")
    raise EvalConfigError(f"{model} is not pulled in Ollama")


def git_state() -> Dict[str, Any]:
    def run(*args: str) -> str:
        return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()
    return {"commit": run("rev-parse", "HEAD"),
            "dirty": bool(run("status", "--porcelain", "--", ".", ":!data/eval"))}


def file_hash(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def settings() -> Dict[str, Any]:
    return {"slm": {"temperature": config.SLM_TEMPERATURE, "seed": config.SLM_SEED,
                    "num_ctx": config.SLM_CONTEXT, "max_tokens_json": config.MAX_TOKENS_JSON,
                    "max_tokens_text": config.MAX_TOKENS_TEXT,
                    "large_text_cap": config.SLM_LARGE_TEXT_CAP, "think": False,
                    "timeout_s": config.SLM_TIMEOUT},
            "llm": {"temperature": config.LLM_TEMPERATURE, "seed": config.LLM_SEED,
                    "max_tokens_json": config.LLM_MAX_TOKENS_JSON,
                    "max_tokens_text": config.LLM_MAX_TOKENS_TEXT, "rpm": config.LLM_RPM,
                    "rpd": config.LLM_RPD, "thinking_budget": config.LLM_THINKING_BUDGET,
                    "timeout_s": config.LLM_TIMEOUT}}


def write_manifest(directory: Path, pin: Dict[str, Any], session: Dict[str, Any]) -> None:
    path = directory / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    if manifest is None:
        manifest = {"run": directory.name, "pinned": pin, "start_time": session["start"],
                    "end_time": None, "sessions": []}
    manifest["sessions"].append(session)
    manifest["end_time"] = session.get("end")
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(path)


def check_same_as_first_session(directory: Path, pin: Dict[str, Any]) -> None:
    path = directory / "manifest.json"
    if not path.exists():
        return
    old = json.loads(path.read_text(encoding="utf-8"))["pinned"]
    changed = sorted(k for k in set(old) | set(pin) if old.get(k) != pin.get(k))
    if changed:
        raise EvalConfigError(
            f"This run was started with different {', '.join(changed)}. "
            "Use a new run name, because the results would not be comparable.")
