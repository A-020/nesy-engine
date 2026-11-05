"""Task 4.11: the frontend fixtures must match what the backend produces now.

frontend/src/api/fixtures/ holds real API responses. The frontend tests check
its zod schemas against them. This test regenerates the fixtures from the
current backend and compares their SHAPE (keys and value types at every
depth; IDs and times may differ) with the committed files.

If it fails, the backend contract changed. Run:

    python -m scripts.export_api_fixtures
    cd frontend && npm test

and update frontend/src/api/schemas.ts until the frontend tests pass.
"""
import json
from pathlib import Path

import pytest

from scripts.export_api_fixtures import OUT, generate

REGENERATE = "Run: python -m scripts.export_api_fixtures, then cd frontend && npm test"


def shape(value):
    """Keys and types, not values. A list's shape merges the shapes of its items."""
    if isinstance(value, dict):
        return {k: shape(v) for k, v in sorted(value.items())}
    if isinstance(value, list):
        merged = {}
        for item in value:
            s = shape(item)
            key = json.dumps(s, sort_keys=True)
            merged[key] = s
        return ["list", sorted(merged)]
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)):
        return "number"
    if value is None:
        return "null"
    return "string"


@pytest.fixture(scope="module")
def fresh():
    return generate()


def test_fixture_files_are_the_same_set(fresh):
    committed = {p.name for p in Path(OUT).iterdir() if p.is_file()}
    assert committed == set(fresh), REGENERATE


@pytest.mark.parametrize("name", sorted(p.name for p in Path(OUT).glob("*.json")))
def test_fixture_shape_matches_the_backend(fresh, name):
    committed = json.loads((Path(OUT) / name).read_text(encoding="utf-8"))
    assert shape(json.loads(fresh[name])) == shape(committed), f"{name} changed. {REGENERATE}"


def test_stream_has_the_same_events(fresh):
    def events(text):
        return [line for line in text.splitlines() if line.startswith("event: ")]
    committed = (Path(OUT) / "stream_assess.sse").read_text(encoding="utf-8")
    assert events(fresh["stream_assess.sse"]) == events(committed), REGENERATE


def test_shape_ignores_values_but_not_keys():
    assert shape({"id": "a", "n": 1}) == shape({"id": "b", "n": 2})
    assert shape({"id": "a"}) != shape({"id": "a", "extra": None})
    assert shape([{"a": 1}, {"a": 2}]) == shape([{"a": 3}])
