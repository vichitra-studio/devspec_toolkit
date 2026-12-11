"""``json schema`` and ``json insert`` read a relative ``$ref`` at the top of a schema where that schema stands (RR2 final #2).

JSON Schema 2020-12 §8.2.1: a ``$id`` below the top sets the base URI of its schema, and a ``$ref`` in that schema is
read against it (§8.2.3.1).  So in ``{"$id": "vc:ext-01-inner", "$defs": {"t": ...}, "$ref": "#/$defs/t"}``, reached by
``{"$ref": "vc:ext-01-inner"}``, the ``#/$defs/t`` names the ``t`` of the inner schema, as the validator reads it; and a
bare ``#/...`` at the top of a schema of another file names a place of that file, never one of the file the walk
started from.  Before, the walk went on with a copy of the schema the first ``$ref`` named, and the reader, which finds
the base of a ``$ref`` by the very object that holds it, read the second ``$ref`` against the data file's own schema:
``json schema`` printed ``"type": null`` and ``json insert`` refused an absent array the schema declares.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

import pytest

from integration._step_gate_support import run_split
from unit.graph._extension import DATA_PLACE, DATASTORE, SECOND_DATA_PLACE, add_second, extension_host, second_schema
from unit.trace._lock_support import ROOT

SCHEMA_PLACE = "extensions/ext_01_database.schema.json"
INNER = "vc:ext-01-inner"


def _store_reached_through_inner_id(tmp_path: Path, field: str, **beside: Any) -> Path:
    """The example with the datastore's property *field* moved into a schema with the nested ``$id`` ``INNER`` whose
    top is the relative ``$ref`` ``#/$defs/t`` (p18r), reached by ``{"$ref": INNER}`` with the keywords *beside*."""
    host = extension_host(tmp_path / "host")
    path = host / "spec" / SCHEMA_PLACE
    schema = json.loads(path.read_text(encoding="utf-8"))
    store = schema["properties"]["datastores"]["items"]["properties"]
    schema.setdefault("$defs", {})["w"] = {"$id": INNER, "$defs": {"t": store[field]}, "$ref": "#/$defs/t"}
    store[field] = {"$ref": INNER, **beside}
    path.write_text(json.dumps(schema, indent=2), encoding="utf-8")
    return host


def _json_schema(capsys: pytest.CaptureFixture[str], host: Path, monkeypatch: pytest.MonkeyPatch, place: str, path: str) -> dict[str, Any]:
    monkeypatch.chdir(host)
    code, out, err = run_split(capsys, "json", "schema", f"spec/{place}", path, "--repo-root", str(ROOT))
    assert code == 0, out + err
    return json.loads(out)


SIBLINGS: dict[str, dict[str, Any]] = {"alone": {}, "with a sibling keyword": {"description": "The tables, described beside the $ref."}}


@pytest.mark.parametrize("case", sorted(SIBLINGS))
def test_json_schema_reads_a_relative_ref_at_the_top_of_a_schema_named_by_a_nested_id(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str,
) -> None:
    host = _store_reached_through_inner_id(tmp_path, "tables", **SIBLINGS[case])
    found = _json_schema(capsys, host, monkeypatch, DATA_PLACE, ".datastores[0].tables")
    assert found["type"] == "array" and found["items"] == "object", found
    if SIBLINGS[case]:
        assert found["description"] == SIBLINGS[case]["description"], found  # the sibling applies with the target and wins


INSERTS: dict[str, Callable[[Path], tuple[str, ...]]] = {
    "by path": lambda host: ("json", "insert", str(host / "spec" / DATA_PLACE), ".datastores[0].aliases", '"ds-old"', "--repo-root", str(ROOT)),
    "by id": lambda host: (
        "json", "insert", "--id", DATASTORE, ".aliases", '"ds-old"',
        "--repo-root", str(ROOT), "--spec-root", str(host / "spec"), "--git-root", str(host),
    ),
}


@pytest.mark.parametrize("how", sorted(INSERTS))
def test_json_insert_creates_an_absent_array_declared_under_a_relative_ref_of_a_nested_id(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, how: str,
) -> None:
    """p49r: ``aliases`` of the datastore reached that way and absent from the data file."""
    host = _store_reached_through_inner_id(tmp_path, "aliases")
    data = host / "spec" / DATA_PLACE
    assert "aliases" not in json.loads(data.read_text(encoding="utf-8"))["datastores"][0]
    code, out, err = run_split(capsys, *INSERTS[how](host))
    assert code == 0, out + err
    assert json.loads(data.read_text(encoding="utf-8"))["datastores"][0]["aliases"] == ["ds-old"]


def test_a_bare_relative_ref_of_a_schema_of_another_file_resolves_in_that_file(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``ext_02`` names ``x`` of ``ext_01``, whose top is ``#/$defs/y``: the ``y`` of ``ext_01``, never the ``y`` of ``ext_02``."""
    host = extension_host(tmp_path / "host")
    path = host / "spec" / SCHEMA_PLACE
    first = json.loads(path.read_text(encoding="utf-8"))
    first.setdefault("$defs", {}).update(
        x={"$ref": "#/$defs/y"}, y={"type": "array", "items": {"type": "string"}, "description": "The y of ext_01."},
    )
    path.write_text(json.dumps(first, indent=2), encoding="utf-8")
    second = second_schema(kept={"$ref": "vc:ext-01-database#/$defs/x"})
    second["$defs"] = {"y": {"type": "string", "description": "The y of ext_02."}}
    add_second(host, second, {"cache_id": "cache-reset", "name": "Reset cache", "derives_from": ["identity-service"]})
    found = _json_schema(capsys, host, monkeypatch, SECOND_DATA_PLACE, ".caches[0].kept")
    assert found["type"] == "array" and found["description"] == "The y of ext_01.", found
