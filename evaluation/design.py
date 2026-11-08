"""The test sets and the plan of runs.

Systems:
    A  hybrid: NeSyService.ask() with qwen3:4b
    B  standalone qwen3:4b
    C  standalone Gemini (gemini-3.5-flash-lite)

Tests:
    T1  all 31 held-out scenarios, once per system
    T2  10 scenarios chosen by a fixed rule; 5 runs each for A and B; for C the first 5 of
        the 10, 4 extra runs each (its run 1 is the T1 answer)
    T4  3 paraphrases of the same 10 scenarios for A and B, 1 paraphrase per scenario for C
    T3  no model calls: it reuses the T1 answers of the 10 T2 scenarios
"""
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

SYSTEMS = ("A", "B", "C")
TESTS = ("T1", "T2", "T4")
SLM_MODEL = "qwen3:4b"
LLM_MODEL = "gemini-3.5-flash-lite"
T2_RUNS = 5
C_SCENARIOS_T2 = 5
T2_SIZE = 10
ORIGINAL = "original"

TEST_FILE = "data/test_scenarios.json"
PARAPHRASE_FILE = "data/eval/t4_paraphrases.json"


@dataclass(frozen=True)
class Item:
    """One planned answer. A hybrid answer can need several model calls."""
    test: str
    system: str
    scenario: str
    variant: str
    run: int
    text: str

    @property
    def key(self) -> str:
        return f"{self.test}|{self.system}|{self.scenario}|{self.variant}|{self.run}"


class Design:
    def __init__(self, scenarios: List[dict], paraphrases: dict):
        self.scenarios = scenarios
        self.by_id: Dict[str, dict] = {s["id"]: s for s in scenarios}
        self.t4: List[dict] = paraphrases["scenarios"]
        self.t2_ids: List[str] = [s["id"] for s in self.t4]
        expected = select_t2(scenarios)
        if self.t2_ids != expected:
            raise ValueError(f"The paraphrase file does not follow the T2 rule: {self.t2_ids} != {expected}")
        for s in self.t4:
            if self.by_id[s["id"]]["description"] != s["original"]:
                raise ValueError(f"Paraphrase file: the original text of {s['id']} has changed")

    @classmethod
    def load(cls, test_file: str = TEST_FILE, paraphrase_file: str = PARAPHRASE_FILE) -> "Design":
        scenarios = json.loads(Path(test_file).read_text(encoding="utf-8"))["scenarios"]
        paraphrases = json.loads(Path(paraphrase_file).read_text(encoding="utf-8"))
        return cls(scenarios, paraphrases)


def select_t2(scenarios: List[dict]) -> List[str]:
    """Every third scenario in ID order, first ten picks, then round robin over the groups.

    Position only, never a result. The round robin makes the first 5 (system C) cover every
    selected group.
    """
    picks = sorted(scenarios, key=lambda s: s["id"])[::3][:T2_SIZE]
    groups: Dict[str, List[str]] = {}
    for s in picks:
        groups.setdefault(s["group"], []).append(s["id"])
    queues = list(groups.values())
    order: List[str] = []
    while any(queues):
        for queue in queues:
            if queue:
                order.append(queue.pop(0))
    return order


def plan(system: str, test: str, design: Design) -> List[Item]:
    if system not in SYSTEMS or test not in TESTS:
        raise ValueError(f"Unknown system or test: {system} {test}")
    items: List[Item] = []
    if test == "T1":
        for s in design.scenarios:
            items.append(Item(test, system, s["id"], ORIGINAL, 1, s["description"]))
    elif test == "T2":
        ids = design.t2_ids[:C_SCENARIOS_T2] if system == "C" else design.t2_ids
        first_run = 2 if system == "C" else 1           # C's run 1 is its T1 answer
        for sid in ids:
            for run in range(first_run, T2_RUNS + 1):
                items.append(Item(test, system, sid, ORIGINAL, run, design.by_id[sid]["description"]))
    else:
        for s in design.t4:
            for p in s["paraphrases"]:
                if system != "C" or p["id"] == s["c_paraphrase"]:
                    items.append(Item(test, system, s["id"], p["id"], 1, p["text"]))
    return items
