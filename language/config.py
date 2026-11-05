"""Language layer settings, read from environment variables or the .env file.

Add these lines to .env to change the defaults:
    OLLAMA_HOST=http://localhost:11434
    SLM_MODEL=llama3.2:3b
    SLM_THINK=false          # only for thinking models such as qwen3
    SLM_TIMEOUT=120
"""
import os
from typing import Optional

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:          # python-dotenv is optional
    pass


def _bool_or_none(value: Optional[str]) -> Optional[bool]:
    if value is None or value.strip() == "":
        return None
    return value.strip().lower() in ("1", "true", "yes", "on")


OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
SLM_MODEL = os.getenv("SLM_MODEL", "llama3.2:3b")
SLM_THINK = _bool_or_none(os.getenv("SLM_THINK"))
SLM_TIMEOUT = float(os.getenv("SLM_TIMEOUT", "120"))

# Fixed for determinism. Same settings for every SLM.
SLM_TEMPERATURE = 0.0
SLM_SEED = 42
SLM_CONTEXT = 4096
SLM_KEEP_ALIVE = "15m"       # keep the model in GPU memory between requests

# Output caps. Small models can loop at temperature 0; without a cap a
# looping reply fills the whole context and times out (Task 3.6 finding).
MAX_TOKENS_JSON = int(os.getenv("MAX_TOKENS_JSON", "400"))
MAX_TOKENS_TEXT = int(os.getenv("MAX_TOKENS_TEXT", "700"))

# ---------------- LLM (Gemini API, Task 3.4) ----------------
# Add to .env:
#     GEMINI_API_KEY=your_key_here
#     LLM_MODEL=gemini-2.5-flash-lite
#     LLM_RPM=10
#     LLM_RPD=20
#     LLM_CACHE=false        # true only while developing, never for evaluation
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_HOST = os.getenv("GEMINI_HOST", "https://generativelanguage.googleapis.com/v1beta")
LLM_MODEL = os.getenv("LLM_MODEL", "gemini-2.5-flash-lite")
LLM_RPM = int(os.getenv("LLM_RPM", "10"))
LLM_RPD = int(os.getenv("LLM_RPD", "20"))
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "60"))
LLM_CACHE = _bool_or_none(os.getenv("LLM_CACHE")) or False
_budget = os.getenv("LLM_THINKING_BUDGET", "").strip()
LLM_THINKING_BUDGET = int(_budget) if _budget else None   # 0 turns thinking off on 2.5 Flash

LLM_TEMPERATURE = 0.0
LLM_SEED = 42
# Gemini counts internal thinking inside the output limit, so it gets more room.
LLM_MAX_TOKENS_JSON = int(os.getenv("LLM_MAX_TOKENS_JSON", "1024"))
LLM_MAX_TOKENS_TEXT = int(os.getenv("LLM_MAX_TOKENS_TEXT", "2048"))
LLM_USAGE_FILE = "data/llm_usage.json"

# ---------------- Router (Task 3.7) ----------------
# Deployment settings, not part of the frozen formatter v3:
#     ROUTER_MODE=slm               default when the interface sends none (slm or llm)
#     LARGE_FINDINGS=3              a result this size counts as large
#     LARGE_FACTS=10                a fact list this long counts as large (verify, describe)
#     SLM_LARGE_TEXT_CAP=1200       SLM output cap for large results
#     EXPLAIN_CACHE=true            same conclusion + model -> same text (off for evaluation)
ROUTER_MODE = os.getenv("ROUTER_MODE", "slm")
LARGE_FINDINGS = int(os.getenv("LARGE_FINDINGS", "3"))
LARGE_FACTS = int(os.getenv("LARGE_FACTS", "10"))     # verify/describe: this many facts is large
SLM_LARGE_TEXT_CAP = int(os.getenv("SLM_LARGE_TEXT_CAP", "1200"))
EXPLAIN_CACHE = _bool_or_none(os.getenv("EXPLAIN_CACHE"))
EXPLAIN_CACHE = True if EXPLAIN_CACHE is None else EXPLAIN_CACHE
EXPLAIN_CACHE_DIR = os.getenv("EXPLAIN_CACHE_DIR", "data/explain_cache")
LLM_CACHE_DIR = "data/llm_cache"
