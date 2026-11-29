"""A data file left at the place 1.1.1 documented (``spec/ext_01_database.json``) is told the move to make (DEVSPEC-340).

The host is ``tests/fixtures/extension_example`` over the worked example, committed (``_extension_life.example_host``);
each test moves or writes one file.  The entry of the manifest is unchanged: it declares the extension, whose data file
belongs in ``extensions/``, next to its schema.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from integration._extension_life import example_host, gate, specdev, write
from unit.graph._extension import DATA_PLACE, ENTRY, SCHEMA_PLACE, STEP_13

URI = "vc:ext-01-database"
OLD_PLACE = "ext_01_database.json"


@pytest.fixture(scope="module")
def committed(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return example_host(tmp_path_factory.mktemp("example"))


@pytest.fixture
def host(committed: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(committed, tmp_path / "host", symlinks=True))


def _every(found: dict[str, Any]) -> list[dict[str, Any]]:
    parts = ("blocking", "waiting", "own_warnings", "new_upstream_warnings", "upstream_debt", "gate_owned")
    return [finding for part in parts for finding in found[part]] + [finding for group in found["pending"].values() for finding in group]


def _about(findings: list[dict[str, Any]], name: str) -> list[dict[str, Any]]:
    """The findings of the step gate that are about the file *name* or the entry of the extension (code E520)."""
    return [
        finding for finding in findings
        if finding["code"] == "E520" and (name in finding["message"] or finding.get("node_id") == ENTRY or (finding.get("file") or "").endswith(name))
    ]


def _move_to_the_old_place(host: Path) -> None:
    (host / "spec" / DATA_PLACE).rename(host / "spec" / OLD_PLACE)


def _step_gate(host: Path) -> tuple[int, dict[str, Any]]:
    done = specdev(host, "spec-check", str(host / "spec"), "--step", "13", "--detail", "all", "--json")
    return done.code, gate(done)


def test_the_entry_with_its_data_file_at_the_old_place_is_told_the_move_and_blocks_step_13(host: Path) -> None:
    _move_to_the_old_place(host)
    code, found = _step_gate(host)
    own = [finding for finding in found["blocking"] if finding.get("owner") == STEP_13]
    assert code == 1 and len(own) == 1, [finding["message"] for finding in own]
    (finding,) = own
    text = finding["message"]
    assert finding["code"] == "E520" and finding.get("node_id") == ENTRY, finding
    assert f"move it to {DATA_PLACE}" in text and f"next to its schema {SCHEMA_PLACE}" in text, text
    assert f"the file {OLD_PLACE} at the top of the spec folder" in text, text


def test_the_file_at_the_old_place_is_one_finding_and_no_other_line(host: Path) -> None:
    _move_to_the_old_place(host)
    _code, found = _step_gate(host)
    about = _about(_every(found), OLD_PLACE)
    assert [(finding.get("owner"), finding.get("node_id")) for finding in about] == [(STEP_13, ENTRY)], [finding["message"] for finding in about]


TODAY = (
    'schema_uri_mismatch the file {name} has the "$schema" "vc:ext-01-database", the schema of the extension data file '
    "extensions/ext_01_database.json of the spec folder, which judges that file and no other: "
    'move this file there if it is that data file, and give it a "$schema" of its own if it is not'
)


@pytest.mark.parametrize("name", ["notes.json", OLD_PLACE])
def test_a_file_at_the_top_that_names_the_extension_and_is_not_the_data_file_of_the_entry_keeps_todays_words(host: Path, name: str) -> None:
    """The data file is where it belongs; another file at the top names its ``$schema`` (one named like it too)."""
    data = json.loads((host / "spec" / DATA_PLACE).read_text(encoding="utf-8"))
    write(host / "spec" / name, {**data, "id": "ext-database-copy"})
    _code, found = _step_gate(host)
    about = _about(_every(found), name)
    assert about and all(TODAY.format(name=name) in finding["message"] for finding in about), [finding["message"] for finding in about]
    assert [finding for finding in about if finding.get("node_id") == ENTRY] == []  # the entry has its data file: nothing is said of it


def test_an_entry_with_no_data_file_anywhere_keeps_todays_words(host: Path) -> None:
    (host / "spec" / DATA_PLACE).unlink()
    _code, found = _step_gate(host)
    (finding,) = [finding for finding in found["blocking"] if finding.get("node_id") == ENTRY]
    assert finding["message"].endswith(
        f"Extension '{ENTRY}' has no file: expected {DATA_PLACE} (its \"$schema\" is \"{URI}\")"
    ), finding["message"]


def test_a_file_at_the_old_place_that_names_another_extension_is_not_told_to_move_to_this_one(host: Path) -> None:
    """``schema_uri_problem`` tells that file where the data file of the other extension belongs: the entry's line does not contradict it."""
    _move_to_the_old_place(host)
    data = json.loads((host / "spec" / OLD_PLACE).read_text(encoding="utf-8"))
    write(host / "spec" / OLD_PLACE, {**data, "$schema": "vc:ext-02-cache"})
    _code, found = _step_gate(host)
    (finding,) = [finding for finding in found["blocking"] if finding.get("node_id") == ENTRY]
    assert "move it to" not in finding["message"] and "1.1.1" not in finding["message"], finding["message"]


def test_in_a_walk_the_file_at_the_old_place_has_no_line_of_its_own_from_the_schema_validation(host: Path) -> None:
    """The entry's line speaks for it: ``validate_file`` leaves out its ``schema_uri_mismatch`` (the copy of canonical-integrity is fixer B's file)."""
    _move_to_the_old_place(host)
    _code, found = _step_gate(host)
    assert [finding["message"] for finding in _every(found) if finding.get("file") == OLD_PLACE] == []
    done = specdev(host, "spec-check", str(host / "spec"), "--json")
    assert [finding["message"] for finding in done.json()["errors"] if finding.get("file") == OLD_PLACE] == [], done.text


def test_validate_of_the_file_at_the_old_place_alone_keeps_todays_words(host: Path) -> None:
    """Asked about the file alone, the file's own check answers as before: it names where the file belongs."""
    _move_to_the_old_place(host)
    said = specdev(host, "validate", str(host / "spec" / OLD_PLACE))
    assert said.code == 1 and TODAY.format(name=OLD_PLACE) in said.text, said.text


def test_only_the_data_file_at_the_top_is_the_file_at_the_old_place(host: Path) -> None:
    """With both files at the top (the 1.1.1 layout), the schema file is not the entry's data file; nor is a file of another folder."""
    from specdev_tools.validation.validators.step_13 import is_left_at_the_old_place

    spec = host / "spec"
    _move_to_the_old_place(host)
    shutil.move(str(spec / SCHEMA_PLACE), str(spec / "ext_01_database.schema.json"))
    assert is_left_at_the_old_place(str(spec), str(spec / "ext_01_database.schema.json")) is False
    (spec / "elsewhere").mkdir()
    shutil.copy(spec / "ext_01_database.json", spec / "elsewhere" / "ext_01_database.json")
    assert is_left_at_the_old_place(str(spec), str(spec / "elsewhere" / "ext_01_database.json")) is False
