"""Formal evaluation (Gantt row 14, objective O3): the hybrid system against a standalone LLM.

    design.py    the test sets (T1, T2, T4) and the plan of model runs
    baseline.py  the single fair prompt for the standalone systems B and C
    runner.py    the resumable runner, the recording of every model call and the manifest
    scoring.py   T1, T2, T3 (objective) and T4 results, written from the saved answers
    packet.py    the blind T3 rating packet, the rating sheet and the answer key

The command line is scripts/formal_eval.py.
"""
