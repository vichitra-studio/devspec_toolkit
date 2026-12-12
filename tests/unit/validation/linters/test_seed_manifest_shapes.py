"""A seed manifest whose fields have the wrong shape is its schema finding alone (RR3 #9, after DEVSPEC-364).

``seeds``, ``global_seed_order`` and ``step_requirements`` of the worked example's manifest are each given a value of
the wrong type.  ``lint_seeds`` raises nothing, and every finding it adds to those of the intact manifest is the file
validator's line on ``common/seed_manifest.json``: the lint does not read a string as a list of seed ids, character by
character.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from specdev_tools.validation.seed_lint import lint_seeds

ROOT = Path(__file__).resolve().parents[4]
EXAMPLE = ROOT / "tests" / "fixtures" / "graph_example"
WRONG = [
    ("seeds", 3), ("seeds", "seed-accounts"), ("seeds", ["x"]), ("seeds", [3]),
    ("global_seed_order", 3), ("global_seed_order", "seed-accounts"),
    ("step_requirements", 3), ("step_requirements", []), ("step_requirements", "00"),
    ("step_requirements", {"00": 3}), ("step_requirements", {"05": 3}), ("step_requirements", {"00": "seed-accounts"}),
]


def _messages(host: Path) -> list[str]:
    return [error.message for error in lint_seeds(str(ROOT), str(host / "spec"), project_root=str(host))]


@pytest.mark.parametrize(("field", "value"), WRONG)
def test_a_field_of_the_wrong_shape_is_the_schema_finding_alone(tmp_path: Path, field: str, value: Any) -> None:
    host = tmp_path / "h"
    shutil.copytree(EXAMPLE, host)
    intact = _messages(host)
    manifest = host / "spec" / "common" / "seed_manifest.json"
    document = json.loads(manifest.read_text(encoding="utf-8"))
    document[field] = value
    manifest.write_text(json.dumps(document), encoding="utf-8")
    added = [message for message in _messages(host) if message not in intact]
    assert added, "the file validator reports the wrong shape"
    assert [message for message in added if not message.startswith("common/seed_manifest.json:")] == [], added
