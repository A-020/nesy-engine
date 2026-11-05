"""Task 3.1: write the ParsedQuery JSON Schema to schema/parsed_query_schema.json.

Run from the project root:
    python -m scripts.export_schema
"""
import json
from pathlib import Path

from language.schema import model_json_schema

OUT = Path("schema/parsed_query_schema.json")


def main():
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(model_json_schema(), indent=2), encoding="utf-8")
    print(f"Schema written to {OUT}")


if __name__ == "__main__":
    main()
