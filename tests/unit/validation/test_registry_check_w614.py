"""The advice of W614 R004 UNREGISTERED_ARRAY says what the one who can act can do (DEVSPEC-337).

- A file whose ``$schema`` names an extension (``vc:ext-NN-<topic>``) gets no W614, wherever it is: its kinds are the
  host's (a data file at the wrong place is step 13's finding).
- A file no toolkit schema judges is not the file of a step: the advice is what a host can do with it.
- A file a schema of the toolkit judges keeps the toolkit's procedure (update the schema, re-run registry-generate).
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from specdev_tools.validation.registry_check import run_registry_check
from unit.graph._extension import DATA_PLACE, extension_host
from unit.trace._lock_support import ROOT

TOOLKIT_ADVICE = "Update toolkit schema and re-run specdev registry-generate."
HOST_WAYS = ("move it out of the spec folder", "declare it as an extension of step 13")


def _w614(spec: Path, name: str) -> list[str]:
    return [error.message for error in run_registry_check(spec_root=str(spec), repo_root=str(ROOT)) if error.code == "W614" and error.path == name]


def _write(spec: Path, name: str, document: dict[str, Any]) -> None:
    (spec / name).write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")


@pytest.fixture
def spec(tmp_path: Path) -> Path:
    return extension_host(tmp_path / "host") / "spec"


def test_the_data_file_of_an_extension_at_the_top_of_the_spec_has_no_w614(spec: Path) -> None:
    """The 1.1.1 place of the data file: its id-bearing arrays (``tables``, ``datastores``) are the host's kinds."""
    shutil.move(str(spec / DATA_PLACE), str(spec / "ext_01_database.json"))
    assert _w614(spec, "ext_01_database.json") == []


def test_any_file_that_names_an_extension_schema_has_no_w614(spec: Path) -> None:
    _write(spec, "notes.json", {"$schema": "vc:ext-02-anything", "widgets": [{"widget_id": "w-1"}]})
    assert _w614(spec, "notes.json") == []


@pytest.mark.parametrize("schema", [None, "vc:no-such-schema"], ids=["no $schema", "a $schema the toolkit does not hold"])
def test_a_file_no_toolkit_schema_judges_is_told_what_a_host_can_do(spec: Path, schema: str | None) -> None:
    document: dict[str, Any] = {"widgets": [{"widget_id": "w-1"}]}
    if schema is not None:
        document["$schema"] = schema
    _write(spec, "notes.json", document)
    (said,) = _w614(spec, "notes.json")
    assert said.startswith("R004 UNREGISTERED_ARRAY notes.json:.widgets (kind=widget). "), said
    assert all(way in said for way in HOST_WAYS), said
    assert "not the file of a step" in said and "registry-generate" not in said and "toolkit schema and" not in said, said


def test_the_file_of_a_step_with_a_wrong_schema_keeps_the_toolkit_advice(spec: Path) -> None:
    """A file the registry names is the file of a step whatever its ``$schema`` says (schema validation reports that)."""
    path = spec / "04_fr_list.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document.update({"$schema": "vc:step-04-typo", "widgets": [{"widget_id": "w-1"}]})
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    assert _w614(spec, "04_fr_list.json") == [f"R004 UNREGISTERED_ARRAY 04_fr_list.json:.widgets (kind=widget). {TOOLKIT_ADVICE}"]


def test_a_file_a_toolkit_schema_judges_keeps_the_toolkit_advice(spec: Path) -> None:
    path = spec / "04_fr_list.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["$schema"] in json.loads((ROOT / "tools" / "schema_registry.json").read_text(encoding="utf-8"))
    document["widgets"] = [{"widget_id": "w-1"}]
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    assert _w614(spec, "04_fr_list.json") == [f"R004 UNREGISTERED_ARRAY 04_fr_list.json:.widgets (kind=widget). {TOOLKIT_ADVICE}"]


def test_a_file_that_is_no_step_file_and_names_a_toolkit_schema_keeps_the_toolkit_advice(spec: Path) -> None:
    """Its ``$schema`` is a toolkit schema's: the toolkit judges it, so the advice is the toolkit's procedure, not a host's."""
    schema = json.loads((spec / "04_fr_list.json").read_text(encoding="utf-8"))["$schema"]
    _write(spec, "notes.json", {"$schema": schema, "widgets": [{"widget_id": "w-1"}]})
    assert _w614(spec, "notes.json") == [f"R004 UNREGISTERED_ARRAY notes.json:.widgets (kind=widget). {TOOLKIT_ADVICE}"]
