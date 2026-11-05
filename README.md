# NeSy Inference Engine (Phase 2)

Deterministic inference engine for the Neurosymbolic AI Framework for
Explainable Cybersecurity Reasoning. It reads OWASP Top 10, MITRE ATT&CK
and NVD CVE knowledge from Neo4j and returns traceable conclusions.

## Folder Structure

```
nesy-engine/
├── cypher/     Rule creation scripts for Neo4j Browser
├── data/       Sample input, synonyms, evaluation scenarios and results
├── engine/     Normaliser, forward and backward chaining, logger,
│               severity, CVE lookup, evaluation and pipeline
├── kb/         Neo4j connection and knowledge snapshot loader
├── schema/     JSON Schemas for the output contract
├── scripts/    Command-line tools
└── tests/      pytest unit tests
```

## Setup (Windows, Python 3.9)

```bash
py -3.9 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env          # then set NEO4J_PASSWORD
python -m scripts.check_env
```

Use `bolt://127.0.0.1:7687` as `NEO4J_URI` for a local Neo4j Desktop database.

## Commands

| Command | Purpose |
|---|---|
| `python -m pytest tests -v` | Run all unit tests |
| `python -m scripts.validate_rules` | Check detection rules in Neo4j |
| `python -m scripts.show_kb` | Load the KB, validate it and print the fingerprint |
| `python -m scripts.run_sample` | Run the Section 4.2 sample through the full pipeline |
| `python -m scripts.run_backward A03 T1190` | Prove goals with backward chaining |
| `python -m scripts.run_eval` | Run the 40-scenario evaluation (T1 and T2) |
| `python -m scripts.refresh_cves --dry-run` | Preview a CVE refresh from the NVD API |

## Using the Engine from Phase 3

```python
from engine.pipeline import Pipeline, to_llm_payload, to_text_report

pipeline = Pipeline.from_neo4j()                  # load once at startup
result = pipeline.analyse(["unsanitised input"])  # full audit record
payload = to_llm_payload(result)                  # only input for the formatter
fallback = to_text_report(payload)                # deterministic text
```

- `result` follows `schema/output_schema.json`.
- `payload` follows `schema/llm_payload_schema.json`.

## Design Guarantees

1. **Determinism.** Unique salience per detection rule and lexical conflict
   resolution. Same input and same KB always give the same `result_hash`.
2. **Traceability.** Every rule firing is logged with its level, matched
   facts, KB relationship and a template sentence.
3. **Separation.** CVEs are supporting evidence only. The language model
   receives only the compact payload and cannot add conclusions.
