"""``json insert`` into an array the file does not hold yet (DEVSPEC-341, scenario 2).

The first open item of a data file of an extension: the file has no ``ambiguities`` list, its schema declares one.
The insert creates the list with the item when the schema of the file declares the property as an array, in any spec
file, by path or by ``--id <node> .<field>``; a property the schema does not declare stays refused, in words that say so.
"""
from __future__ import annotations

import json
import shlex
from pathlib import Path
from typing import Any

import pytest

from integration._step_gate_support import run_split
from specdev_tools.core.json_utils import JsonUtilsError, json_insert
from unit.graph._extension import DATA_PLACE, SCHEMA_PLACE, TABLE, edit, extension_host, read, table, table_fields
from unit.trace._lock_support import ROOT

ITEM = {"id": "amb-token-retention", "description": "How long is a used reset token kept?", "about": [TABLE]}
NFR_FILE = "07_nfrs.json"


def _declare_ambiguities(schema: dict[str, Any]) -> None:
    schema["properties"]["ambiguities"] = {"$ref": "vc:core:collections#ambiguityList", "description": "The open items of the extension."}


@pytest.fixture
def host(tmp_path: Path) -> Path:
    found = extension_host(tmp_path / "host")
    edit(found, SCHEMA_PLACE, _declare_ambiguities)
    assert "ambiguities" not in read(found, DATA_PLACE)
    return found


def _insert(host: Path, place: str, path: str, value: Any) -> str:
    return json_insert(str(host / "spec" / place), path, json.dumps(value), repo_root=str(ROOT))


def test_the_first_open_item_of_a_data_file_creates_its_list(host: Path) -> None:
    _insert(host, DATA_PLACE, ".ambiguities", ITEM)
    assert read(host, DATA_PLACE)["ambiguities"] == [ITEM]
    second = {**ITEM, "id": "amb-token-length"}
    _insert(host, DATA_PLACE, ".ambiguities", second)  # and the next one is appended as before
    assert read(host, DATA_PLACE)["ambiguities"] == [ITEM, second]


def test_the_command_creates_the_list_as_the_cli_runs_it(capsys: pytest.CaptureFixture[str], host: Path) -> None:
    code, out, err = run_split(
        capsys, "json", "insert", str(host / "spec" / DATA_PLACE), ".ambiguities", json.dumps(ITEM), "--repo-root", str(ROOT),
    )
    assert code == 0, out + err
    assert read(host, DATA_PLACE)["ambiguities"] == [ITEM]


def test_a_step_file_without_the_list_its_schema_declares_gets_it_too(host: Path) -> None:
    edit(host, NFR_FILE, lambda document: document.pop("ambiguities", None))
    item = {**ITEM, "about": ["nfr-latency-reset-email"]}
    _insert(host, NFR_FILE, ".ambiguities", item)
    assert read(host, NFR_FILE)["ambiguities"] == [item]


def test_an_array_of_an_item_the_file_does_not_hold_yet_is_created_by_path(host: Path) -> None:
    assert "aliases" not in table(read(host, DATA_PLACE))
    _insert(host, DATA_PLACE, ".datastores[0].tables[0].aliases", "tbl-token-of-reset")
    assert table(read(host, DATA_PLACE))["aliases"] == ["tbl-token-of-reset"]


@pytest.mark.parametrize("path", [".nonsense", ".datastores[0].tables[0].nonsense"], ids=["at the top", "in an item"])
def test_a_property_the_schema_does_not_declare_is_refused_in_words_that_say_so(host: Path, path: str) -> None:
    """R1 #9: `json patch` is refused the same write, so the words do not send the author there: they quote the
    schema's refusal and name the way that works for a data file of an extension, its schema file."""
    before = (host / "spec" / DATA_PLACE).read_text(encoding="utf-8")
    with pytest.raises(JsonUtilsError) as refused:
        _insert(host, DATA_PLACE, path, ITEM)
    said = str(refused.value)
    assert path in said and "does not declare" in said, said
    assert "json patch" not in said.replace("`json patch` is refused the same way", ""), said
    assert "'nonsense' was unexpected" in said and f"declare it in {SCHEMA_PLACE}" in said, said
    assert "Cannot insert into null" not in said and "jq failed" not in said, said
    assert (host / "spec" / DATA_PLACE).read_text(encoding="utf-8") == before


def test_the_way_out_of_an_undeclared_property_works_as_said(host: Path) -> None:
    """Declared in the schema file the words name, the same insert creates the list."""
    with pytest.raises(JsonUtilsError):
        _insert(host, DATA_PLACE, ".datastores[0].tables[0].notes", "kept for audits")
    edit(host, SCHEMA_PLACE, lambda schema: table_fields(schema).update(notes={"type": "array", "items": {"type": "string"}}))
    _insert(host, DATA_PLACE, ".datastores[0].tables[0].notes", "kept for audits")
    assert table(read(host, DATA_PLACE))["notes"] == ["kept for audits"]


def test_an_undeclared_property_of_a_step_file_names_no_json_patch(host: Path) -> None:
    with pytest.raises(JsonUtilsError) as refused:
        _insert(host, NFR_FILE, ".nonsense", "x")
    said = str(refused.value)
    assert "does not declare" in said and "'nonsense' was unexpected" in said, said
    assert "json patch" not in said.replace("`json patch` is refused the same way", ""), said
    assert "specdev json schema" in said, said


def test_an_absent_property_the_schema_declares_as_no_array_keeps_the_patch_that_works(capsys: pytest.CaptureFixture[str], host: Path) -> None:
    """A property the schema declares, as a string here, is set by the `json patch` the words name, and that patch runs."""
    path = ".datastores[0].tables[0].lifecycle"
    assert "lifecycle" not in table(read(host, DATA_PLACE))
    with pytest.raises(JsonUtilsError) as refused:
        _insert(host, DATA_PLACE, path, "active")
    said = str(refused.value)
    command = f"specdev json patch {shlex.quote(str(host / 'spec' / DATA_PLACE))} {shlex.quote(path)} <value>"
    assert command in said, said
    code, out, err = run_split(capsys, *shlex.split(command.replace("<value>", "'\"active\"'"))[1:], "--repo-root", str(ROOT))
    assert code == 0, out + err
    assert table(read(host, DATA_PLACE))["lifecycle"] == "active"


def test_by_id_an_undeclared_field_names_the_schema_file_and_no_json_patch(capsys: pytest.CaptureFixture[str], host: Path) -> None:
    spec = host / "spec"
    code, out, err = run_split(
        capsys, "json", "insert", "--id", TABLE, ".nonsense", '"x"', "--repo-root", str(ROOT), "--spec-root", str(spec), "--git-root", str(host),
    )
    said = out + err
    assert code != 0 and said.startswith("E767 "), said
    assert "json patch" not in said.replace("`json patch` is refused the same way", ""), said
    assert "'nonsense' was unexpected" in said and f"declare it in {SCHEMA_PLACE}" in said, said


def test_a_path_through_an_index_past_the_end_creates_nothing(host: Path) -> None:
    """``.datastores[0].tables[9]`` of two tables is no item: nothing is created there (jq would pad the array with nulls)."""
    before = (host / "spec" / DATA_PLACE).read_text(encoding="utf-8")
    with pytest.raises(JsonUtilsError) as refused:
        _insert(host, DATA_PLACE, ".datastores[0].tables[9].aliases", "x")
    assert "is not of type 'object'" not in str(refused.value), str(refused.value)
    assert (host / "spec" / DATA_PLACE).read_text(encoding="utf-8") == before


def test_a_field_that_holds_no_array_is_still_refused(host: Path) -> None:
    with pytest.raises(JsonUtilsError) as refused:
        _insert(host, DATA_PLACE, ".datastores[0].tables[0].name", "x")
    assert "Cannot insert into string" in str(refused.value)


def test_by_id_an_absent_array_field_the_schema_declares_is_created(capsys: pytest.CaptureFixture[str], host: Path) -> None:
    """The same through ``--id <node> .<field>`` (the id-keyed write decides it from the schema too)."""
    spec = host / "spec"
    code, out, err = run_split(
        capsys, "json", "insert", "--id", TABLE, ".aliases", '"tbl-token-of-reset"',
        "--repo-root", str(ROOT), "--spec-root", str(spec), "--git-root", str(host),
    )
    assert code == 0, out + err
    assert table(read(host, DATA_PLACE))["aliases"] == ["tbl-token-of-reset"]


# --- an insert op of `json patch --batch` (the lead's ruling on DEVSPEC-341) ------------------------------------------


def _batch(capsys: pytest.CaptureFixture[str], host: Path, tmp_path: Path, ops: list[dict[str, Any]]) -> tuple[int, str]:
    ops_file = tmp_path / "ops.json"
    ops_file.write_text(json.dumps(ops), encoding="utf-8")
    code, out, err = run_split(capsys, "json", "patch", str(host / "spec" / DATA_PLACE), "--batch", str(ops_file), "--repo-root", str(ROOT))
    return code, out + err


def test_an_insert_op_of_a_batch_creates_the_list_the_schema_declares(capsys: pytest.CaptureFixture[str], host: Path, tmp_path: Path) -> None:
    second = {**ITEM, "id": "amb-token-length"}
    code, said = _batch(capsys, host, tmp_path, [
        {"op": "insert", "path": ".ambiguities", "value": ITEM}, {"op": "insert", "path": ".ambiguities", "value": second},
    ])
    assert code == 0, said
    assert read(host, DATA_PLACE)["ambiguities"] == [ITEM, second]


def test_an_insert_op_of_a_batch_into_an_undeclared_property_is_refused_in_the_same_words(
    capsys: pytest.CaptureFixture[str], host: Path, tmp_path: Path,
) -> None:
    before = (host / "spec" / DATA_PLACE).read_text(encoding="utf-8")
    with pytest.raises(JsonUtilsError) as plain:
        _insert(host, DATA_PLACE, ".nonsense", ITEM)
    code, said = _batch(capsys, host, tmp_path, [{"op": "insert", "path": ".nonsense", "value": ITEM}])
    assert code != 0, said
    assert "batch item 0 (insert .nonsense): " + str(plain.value) in said, said
    assert "Cannot insert into null" not in said, said
    assert (host / "spec" / DATA_PLACE).read_text(encoding="utf-8") == before
