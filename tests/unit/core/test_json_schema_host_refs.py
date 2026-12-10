"""``specdev json schema`` on the data file of an extension whose schema has a ``$ref`` into a toolkit schema (DEVSPEC-339).

The schema of an extension is found by ``find_host_schemas``; handed the toolkit's documents (``SchemaRegistry.store``),
it refuses a schema whose ``$ref`` names a toolkit URI with a pointer to nothing, as the step-13 validator does.
``json schema`` hands it the same documents, so it does not serve a schema that step 13 refuses: it answers as for
any refused extension schema (the words of the write path, ``json insert``), and serves one whose pointer resolves.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from integration._step_gate_support import run_split
from unit.graph._extension import DATA_PLACE, extension_host, table_fields
from unit.trace._lock_support import ROOT

SCHEMA_PLACE = "extensions/ext_01_database.schema.json"


def _with_ref(tmp_path: Path, ref: str) -> Path:
    """A copy of the example whose table item (nested in its datastore) has the property ``extra`` with the ``$ref`` *ref* (no item holds it)."""
    host = extension_host(tmp_path / "host")
    path = host / "spec" / SCHEMA_PLACE
    schema = json.loads(path.read_text(encoding="utf-8"))
    table_fields(schema)["extra"] = {"$ref": ref}
    path.write_text(json.dumps(schema, indent=2), encoding="utf-8")
    return host


def _json_schema(capsys: pytest.CaptureFixture[str], host: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[int, str]:
    monkeypatch.chdir(host)
    code, out, err = run_split(capsys, "json", "schema", f"spec/{DATA_PLACE}", ".datastores[0].tables", "--repo-root", str(ROOT))
    return code, out + err


def test_json_schema_refuses_a_schema_whose_ref_points_to_nothing_in_a_toolkit_schema(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = _with_ref(tmp_path, "vc:core:atoms#/$defs/nothing")
    code, said = _json_schema(capsys, host, monkeypatch)
    assert code != 0, said
    assert SCHEMA_PLACE in said and "`specdev spec-check`" in said, said
    assert '"allowed_properties"' not in said and "The tables this datastore holds" not in said, said  # no schema is served


def test_json_schema_and_json_insert_refuse_it_in_the_same_words(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = _with_ref(tmp_path, "vc:core:atoms#/$defs/nothing")
    _code, read = _json_schema(capsys, host, monkeypatch)
    _code, out, err = run_split(capsys, "json", "insert", f"spec/{DATA_PLACE}", ".datastores[0].tables", '{"table_id": "t-x"}', "--repo-root", str(ROOT))
    tail = "An extension schema is read from extensions/ext_01_database.schema.json in the spec folder: write that file, or correct it if `specdev spec-check` reports it."
    assert tail in read and tail in out + err, (read, out + err)


def test_json_schema_serves_a_schema_whose_ref_points_into_a_toolkit_schema(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = _with_ref(tmp_path, "vc:core:atoms#/$defs/timestamp")
    code, said = _json_schema(capsys, host, monkeypatch)
    assert code == 0, said
    assert json.loads(said)["type"] == "array", said


# --- RR1 #8: `json schema` and `json insert` read a `$ref` as the validator does (host_schemas.RefReader) -------------


def _tables_moved_to(tmp_path: Path, name: str, ref: str, **definition: object) -> Path:
    """The example with the datastore's ``tables`` property moved into ``$defs`` under *name* and reached by *ref*."""
    host = extension_host(tmp_path / "host")
    path = host / "spec" / SCHEMA_PLACE
    schema = json.loads(path.read_text(encoding="utf-8"))
    store = schema["properties"]["datastores"]["items"]["properties"]
    schema.setdefault("$defs", {})[name] = {**store["tables"], **definition}
    store["tables"] = {"$ref": ref}
    path.write_text(json.dumps(schema, indent=2), encoding="utf-8")
    return host


@pytest.mark.parametrize(
    ("name", "ref", "definition"),
    [("tbl defs", "#/$defs/tbl%20defs", {}), ("tables", "vc:ext-01-database-tables", {"$id": "vc:ext-01-database-tables"})],
    ids=["percent-encoded pointer", "nested $id"],
)
def test_json_schema_reads_a_ref_as_the_validator_does(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, ref: str, definition: dict,
) -> None:
    host = _tables_moved_to(tmp_path, name, ref, **definition)
    monkeypatch.chdir(host)
    code, out, err = run_split(capsys, "json", "schema", f"spec/{DATA_PLACE}", ".datastores[0].tables", "--repo-root", str(ROOT))
    assert code == 0, out + err
    found = json.loads(out)
    assert found["type"] == "array" and found["items"] == "object", found


def test_json_insert_creates_an_absent_array_declared_through_a_percent_encoded_ref(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    host = extension_host(tmp_path / "host")
    path = host / "spec" / SCHEMA_PLACE
    schema = json.loads(path.read_text(encoding="utf-8"))
    store = schema["properties"]["datastores"]["items"]["properties"]
    schema.setdefault("$defs", {})["al ias"] = store["aliases"]
    store["aliases"] = {"$ref": "#/$defs/al%20ias"}
    path.write_text(json.dumps(schema, indent=2), encoding="utf-8")
    data = host / "spec" / DATA_PLACE
    assert "aliases" not in json.loads(data.read_text(encoding="utf-8"))["datastores"][0]
    code, out, err = run_split(capsys, "json", "insert", str(data), ".datastores[0].aliases", '"ds-old"', "--repo-root", str(ROOT))
    assert code == 0, out + err
    assert json.loads(data.read_text(encoding="utf-8"))["datastores"][0]["aliases"] == ["ds-old"]
