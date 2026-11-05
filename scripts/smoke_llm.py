"""Task 3.4 check: confirm the Gemini adapter works with your key.

Run from the project root:
    python -m scripts.smoke_llm --list      list model IDs (uses no quota)
    python -m scripts.smoke_llm             3 parse calls (about 3 of your 20 daily requests)
    python -m scripts.smoke_llm --format    adds 1 format call
"""
import sys

from language.providers import GeminiProvider, ProviderError

QUERIES = [
    "My login page accepts unsanitised input in SQL queries and has no rate limiting.",
    "Could an attacker gain initial access through my login form? It has no rate limiting.",
    "Give me a recipe for nasi lemak.",
]

SAMPLE_PAYLOAD = {
    "vulnerabilities": [{"id": "A03", "name": "Injection", "severity": "HIGH"}],
    "attack_chain": "Initial Access (T1190)",
    "mitigations": ["Use parameterised queries"],
}


def main(args):
    provider = GeminiProvider()
    print("Settings:", provider.describe())

    if "--list" in args:
        try:
            models = provider.list_models()
        except ProviderError as exc:
            print("ERROR:", exc)
            sys.exit(1)
        print("\nModels you can call:")
        for m in models:
            if "flash" in m or "pro" in m:
                print("   ", m)
        return

    print(f"Used today before test: {provider.used_today()}/{provider.rpd}\n")
    for text in QUERIES:
        r = provider.parse(text)
        if r.ok:
            q = r.query
            print(f"[OK ] {r.latency_ms:>6} ms  try {r.attempts}  {text[:55]}")
            print(f"        -> {q.intent}, goal={q.goal}, indicators={q.indicators}")
        else:
            print(f"[ERR] {r.error_kind}: {r.error}")
            if r.error_kind == "provider":
                break

    if "--format" in args:
        f = provider.format(SAMPLE_PAYLOAD)
        print("\nFormat:", f.text if f.ok else f"ERROR {f.error}")

    print(f"\nUsed today after test: {provider.used_today()}/{provider.rpd}")


if __name__ == "__main__":
    main(sys.argv[1:])
