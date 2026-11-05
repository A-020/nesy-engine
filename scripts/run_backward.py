"""Task 2.6 check: prove goals against the sample input using the real KB.

Run from the project root:
    python -m scripts.run_backward
    python -m scripts.run_backward A03 A01 T1190 initial-access
"""
import json
import sys
from pathlib import Path

from engine.backward_engine import explain_text, prove
from engine.normaliser import from_kb
from kb.connection import get_driver
from kb.loader import load_kb

DEFAULT_GOALS = ["A03", "A01", "T1190", "credential-access"]


def main(goals):
    raw = json.loads(Path("data/sample_input.json").read_text(encoding="utf-8"))["indicators"]

    driver = get_driver()
    kb = load_kb(driver)
    indicators = from_kb(driver).normalise(raw)["indicators"]
    driver.close()

    print("Input indicators:", indicators)
    for goal in goals:
        result = prove(kb, goal, indicators)
        print("\n" + "=" * 70)
        print(f"GOAL: {goal}")
        print("=" * 70)
        print(explain_text(result))


if __name__ == "__main__":
    main(sys.argv[1:] or DEFAULT_GOALS)
