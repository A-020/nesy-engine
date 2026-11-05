"""Task 3.3: compare local SLMs on parsing reliability and speed.

Run from the project root (Ollama must be running):
    python -m scripts.benchmark_slm
    python -m scripts.benchmark_slm llama3.2:3b qwen3:4b phi4-mini

For each model:
  1. One warm-up call (loads the model into GPU memory, timed separately).
  2. Each query is parsed twice. Both raw outputs must match (determinism).
  3. The parsed intent and goal are checked against the expected values.

This is a quick model selection check. Task 3.8 runs the full test set.
Results are saved to data/slm_benchmark.json.
"""
import json
import statistics
import sys
import time
from pathlib import Path

from language.providers import OllamaProvider, ProviderError

DEFAULT_MODELS = ["llama3.2:3b", "qwen3:4b", "phi4-mini"]
THINKING_FAMILIES = ("qwen3",)       # thinking is switched off for these
OUT = Path("data/slm_benchmark.json")

QUERIES = [
    {"text": "My web application login page accepts unsanitised user input in SQL queries, "
             "has no rate limiting on login attempts, and exposes verbose error messages "
             "including stack traces.",
     "intent": "assess", "goal": None},
    {"text": "Our admin panel still uses default passwords and there is no MFA.",
     "intent": "assess", "goal": None},
    {"text": "We store user passwords in plain text and use an outdated jQuery library.",
     "intent": "assess", "goal": None},
    {"text": "Is my web app vulnerable to A03?",
     "intent": "verify", "goal": "A03"},
    {"text": "What evidence would show that technique T1190 applies to my server?",
     "intent": "verify", "goal": "T1190"},
    {"text": "Could an attacker gain initial access through my login form? It has no rate limiting.",
     "intent": "verify", "goal": "initial-access"},
    {"text": "What is the best laptop for gaming this year?",
     "intent": "out_of_scope", "goal": None},
    {"text": "Give me a recipe for nasi lemak.",
     "intent": "out_of_scope", "goal": None},
]


def make_provider(model: str) -> OllamaProvider:
    think = False if model.startswith(THINKING_FAMILIES) else None
    return OllamaProvider(model=model, think=think)


def run_model(model: str) -> dict:
    provider = make_provider(model)
    print(f"\n=== {model} ===")

    start = time.perf_counter()
    warm = provider.parse("Hello")
    load_s = round(time.perf_counter() - start, 1)
    if not warm.ok and warm.error_kind == "provider":
        print(f"  SKIPPED: {warm.error}")
        return {"model": model, "skipped": warm.error}
    print(f"  warm-up {load_s} s")

    rows = []
    for q in QUERIES:
        first = provider.parse(q["text"])
        second = provider.parse(q["text"])
        got = first.query
        row = {
            "query": q["text"][:60],
            "valid": first.ok,
            "attempts": first.attempts,
            "latency_ms": first.latency_ms,
            "deterministic": first.raw_output == second.raw_output,
            "intent_ok": bool(got and got.intent == q["intent"]),
            "goal_ok": bool(got and got.goal == q["goal"]),
            "parsed": got.model_dump() if got else None,
            "error": first.error,
        }
        rows.append(row)
        mark = "OK " if row["intent_ok"] and row["goal_ok"] else "BAD"
        print(f"  [{mark}] {row['latency_ms']:>6} ms  try {row['attempts']}  "
              f"{'same' if row['deterministic'] else 'DIFF'}  {q['text'][:50]}")
        if got:
            print(f"         -> {got.intent}, goal={got.goal}, indicators={got.indicators}")
        else:
            print(f"         -> error: {first.error}")

    n = len(rows)
    summary = {
        "model": model,
        "warmup_s": load_s,
        "valid_rate": sum(r["valid"] for r in rows) / n,
        "first_try_rate": sum(r["valid"] and r["attempts"] == 1 for r in rows) / n,
        "intent_accuracy": sum(r["intent_ok"] for r in rows) / n,
        "goal_accuracy": sum(r["goal_ok"] for r in rows) / n,
        "deterministic_rate": sum(r["deterministic"] for r in rows) / n,
        "median_latency_ms": int(statistics.median(r["latency_ms"] for r in rows)),
        "rows": rows,
    }
    return summary


def print_table(results):
    print("\n" + "=" * 84)
    print(f"{'Model':<16}{'Valid':>8}{'1st try':>9}{'Intent':>8}{'Goal':>7}{'Determ.':>9}{'Median ms':>11}{'Warm-up s':>11}")
    print("-" * 84)
    for r in results:
        if "skipped" in r:
            print(f"{r['model']:<16}  skipped: {r['skipped'][:60]}")
            continue
        print(f"{r['model']:<16}{r['valid_rate']:>8.0%}{r['first_try_rate']:>9.0%}"
              f"{r['intent_accuracy']:>8.0%}{r['goal_accuracy']:>7.0%}"
              f"{r['deterministic_rate']:>9.0%}{r['median_latency_ms']:>11}{r['warmup_s']:>11}")
    print("=" * 84)


def main(models):
    try:
        installed = OllamaProvider().installed_models()
    except ProviderError as exc:
        print(exc)
        sys.exit(1)
    print("Installed models:", ", ".join(installed) or "none")

    results = [run_model(m) for m in models]
    print_table(results)

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Saved to {OUT}")


if __name__ == "__main__":
    main(sys.argv[1:] or DEFAULT_MODELS)
