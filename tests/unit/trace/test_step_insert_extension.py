"""``json insert --step 13 .<section>`` into a data file of an extension (DEVSPEC-341, scenario 3).

The collection is found among the data files of the extensions of the spec when exactly one declares it (by the kinds
of its schema): the item is inserted there and the lock entries of its links are written, as ``--step`` does for every
other step.  Two data files with that collection: refused, naming both and ``json insert spec/extensions/<file>``.
The manifest's own collections are found as before.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from integration._step_gate_support import run_split
from specdev_tools.trace.lockfile import read_lock
from unit.graph._extension import (
    DATA_PLACE, MANIFEST, SCHEMA_PLACE, SECOND_DATA_PLACE, accept_links, add_second, edit, extension_host, read,
    second_schema, table,
)
from unit.trace._lock_support import ROOT

NEW_DATASTORE, NEW_TABLE = "ds-reset-audit", "tbl-reset-audit"
FR, COMPONENT = "fr-password-reset", "identity-service"


@pytest.fixture
def host(tmp_path: Path) -> Path:
    found = extension_host(tmp_path / "host")
    accept_links(found)
    return found


def _insert(capsys: pytest.CaptureFixture[str], host: Path, path: str, item: dict[str, Any]) -> tuple[int, str]:
    spec = host / "spec"
    code, out, err = run_split(
        capsys, "json", "insert", "--step", "13", path, json.dumps(item),
        "--repo-root", str(ROOT), "--spec-root", str(spec), "--git-root", str(host),
    )
    return code, out + err


def _new_datastore(host: Path) -> dict[str, Any]:
    """A datastore (the top-level kind of the example) holding one new table: the table is nested in it, not linked."""
    new = copy.deepcopy(table(read(host, DATA_PLACE)))
    new.update(table_id=NEW_TABLE, name="password_reset_audit", description="Each use of a reset token, kept for the audit.")
    new.pop("verified_by", None)
    new.pop("term_ref", None)
    new.update(derives_from=[FR])
    store = copy.deepcopy(read(host, DATA_PLACE)["datastores"][0])
    store.update(datastore_id=NEW_DATASTORE, name="Audit store", description="The store of the audit of password resets.")
    store.update(derives_from=[COMPONENT], tables=[new])
    return store


def _held(host: Path, holder: str) -> set[tuple[str, str]]:
    return {(entry.field, entry.target) for entry in read_lock(str(host / "spec")).entries if entry.source == holder}


def test_a_section_of_the_one_data_file_that_declares_it_takes_the_item_and_its_links_are_locked(
    capsys: pytest.CaptureFixture[str], host: Path,
) -> None:
    before = len(read(host, DATA_PLACE)["datastores"])
    code, said = _insert(capsys, host, ".datastores", _new_datastore(host))
    assert code == 0, said
    stores = read(host, DATA_PLACE)["datastores"]
    assert len(stores) == before + 1 and stores[-1]["datastore_id"] == NEW_DATASTORE, stores
    assert _held(host, NEW_DATASTORE) == {("derives_from", COMPONENT)}
    assert _held(host, NEW_TABLE) == {("derives_from", FR)}  # the links of the nested item are locked too
    assert NEW_DATASTORE not in json.dumps(read(host, MANIFEST))


def test_the_manifest_keeps_its_own_collections(capsys: pytest.CaptureFixture[str], host: Path) -> None:
    """Also when a data file declares the same section: the file of the step comes first, as before."""
    edit(host, SCHEMA_PLACE, lambda schema: schema["properties"].update(ambiguities={"$ref": "vc:core:collections#ambiguityList"}))
    item = {"id": "amb-audit-retention", "description": "How long is the audit of a reset kept?", "about": [FR]}
    code, said = _insert(capsys, host, ".ambiguities", item)
    assert code == 0, said
    assert item in read(host, MANIFEST).get("ambiguities", []) and "ambiguities" not in read(host, DATA_PLACE)


def _second_with_datastores(host: Path) -> None:
    schema = second_schema()
    schema["properties"]["datastores"] = schema["properties"].pop("caches")
    add_second(host, schema)
    edit(host, SECOND_DATA_PLACE, lambda data: data.update(datastores=data.pop("caches")))


def test_two_data_files_with_the_section_are_refused_naming_both(capsys: pytest.CaptureFixture[str], host: Path) -> None:
    _second_with_datastores(host)
    before = (host / "spec" / DATA_PLACE).read_text(encoding="utf-8"), (host / "spec" / SECOND_DATA_PLACE).read_text(encoding="utf-8")
    code, said = _insert(capsys, host, ".datastores", _new_datastore(host))
    assert code != 0 and "E767" in said, said
    assert DATA_PLACE in said and SECOND_DATA_PLACE in said, said
    assert f"json insert spec/{DATA_PLACE} .datastores" in said and f"json insert spec/{SECOND_DATA_PLACE} .datastores" in said, said
    after = (host / "spec" / DATA_PLACE).read_text(encoding="utf-8"), (host / "spec" / SECOND_DATA_PLACE).read_text(encoding="utf-8")
    assert after == before


def test_a_section_nobody_declares_names_the_sections_of_the_data_files_too(capsys: pytest.CaptureFixture[str], host: Path) -> None:
    code, said = _insert(capsys, host, ".nothing", {"id": "x"})
    assert code != 0 and "step 13 has no node collection .nothing" in said, said
    assert ".extensions (extension)" in said and f".datastores (datastore, in {DATA_PLACE})" in said, said


def test_a_collection_of_another_step_is_no_collection_of_step_13(capsys: pytest.CaptureFixture[str], host: Path) -> None:
    """``--step 13 .functional_requirements`` names the collection of step 04: refused, and the manifest is not written."""
    before = (host / "spec" / MANIFEST).read_text(encoding="utf-8")
    code, said = _insert(capsys, host, ".functional_requirements", {"id": "fr-x", "title": "x"})
    assert code != 0 and "step 13 has no node collection .functional_requirements" in said, said
    assert (host / "spec" / MANIFEST).read_text(encoding="utf-8") == before
