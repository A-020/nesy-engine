"""Shared test setup.

Checker 1.6 keeps the KB names in one module-level index (language/kb_names.py), set when a
NeSyService is built. Tests build services on different fake KBs, so the index is reset
after every test: no test depends on another test's KB.
"""
import pytest

from language import kb_names


@pytest.fixture(autouse=True)
def _reset_kb_names():
    yield
    kb_names.reset()
