"""The model files write a canon reference as prompt 13 says (RR2 #14, R3 #8).

Prompt 13: "`version` the version of the entry in `canon/manifest.json` (a reference with no `version` is `W130` at every
gate)".  The extension example and the step-13 fixtures are what an author copies, so each reference they hold to an
entry of the toolkit's canon, or of the project canon of the worked example the extension example is set in, carries
that version, written as it is there.
"""
from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from ..trace._lock_support import ROOT

FILES = sorted([
    *(ROOT / "tests" / "fixtures" / "extension_example").rglob("*.json"),
    *(ROOT / "tests" / "fixtures" / "step_13").glob("*.json"),
])


def _canon_versions(*manifests: Path) -> dict[str, str]:
    found: dict[str, str] = {}

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            if isinstance(value.get("id"), str) and value["id"].startswith("cn:") and isinstance(value.get("version"), str):
                found[value["id"]] = value["version"]
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    for manifest in manifests:
        walk(json.loads(manifest.read_text(encoding="utf-8"))["entries"])
    return found


CANON = _canon_versions(ROOT / "canon" / "manifest.json", ROOT / "tests" / "fixtures" / "graph_example" / "spec" / "canon" / "manifest.json")


def _references(value: Any, at: str = "") -> Iterator[tuple[str, dict[str, Any]]]:
    """Each object of *value* that refers to an entry of the toolkit's canon (an ``id`` and a ``kind``), with its place."""
    if isinstance(value, dict):
        if value.get("id") in CANON and "kind" in value:
            yield at or "/", value
        for key, child in value.items():
            yield from _references(child, f"{at}/{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _references(child, f"{at}/{index}")


@pytest.mark.parametrize("path", FILES, ids=lambda path: str(path.relative_to(ROOT)))
def test_each_canon_reference_carries_the_version_of_the_canon_manifest(path: Path) -> None:
    wrong = [
        (place, reference.get("version"), CANON[reference["id"]])
        for place, reference in _references(json.loads(path.read_text(encoding="utf-8")))
        if reference.get("version") != CANON[reference["id"]]
    ]
    assert wrong == [], wrong
