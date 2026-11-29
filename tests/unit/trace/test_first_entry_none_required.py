"""The first entry of a manifest whose decision is ``none-required`` (DEVSPEC-341, scenario 1; the operator's ruling).

``specdev json insert --step 13 .extensions '<entry>'`` is refused (E767, nothing written): no recorded decision is
changed as a side effect of an insert.  Its words say why (the decision ``none-required`` allows no entry; the first
entry changes the decision, its rationale and the labels in ``canonical_refs_used`` in one write) and give the way
out as commands that run as printed from the host root once the placeholders are filled: ``specdev json patch
<manifest> --batch <ops-file>``, then ``specdev attest <extension-id> --yes`` with the roots named from the host root
(the toolkit is not the host root, the default of ``--repo-root``).  The ops are ``patch`` or ``insert`` ops; they hold
on a manifest with an empty ``extensions`` list and on one with no ``extensions`` key.  On a manifest that says
``extensions-required`` the insert works as before, and any other schema refusal of an insert keeps its words.
"""
from __future__ import annotations

import json
import re
import shlex
import shutil
from pathlib import Path
from typing import Any

import pytest

from integration._step_gate_support import apply_delta, run_split
from unit.graph._extension import DECLARE, DELTAS, EXTENSION, MANIFEST, STEP_13, read
from unit.trace._lock_support import EXAMPLE_HOST, ROOT

PLACEHOLDER = "<why the project needs this extension>"
RATIONALE = "The identity service keeps reset tokens in a relational store: datastores, tables and validation rules are three sections no core step expresses."


def _declared_entry() -> dict[str, Any]:
    ops = json.loads((DELTAS / f"{DECLARE}.json").read_text(encoding="utf-8"))["ops"]
    return next(op["value"] for op in ops if op["path"] == ["extensions"])


def _host(destination: Path, *, with_files: bool, extensions_key: bool = True) -> Path:
    """The worked example (its manifest says none-required, ``"extensions": []``, or no such key), with the extension's two files beside it or not."""
    shutil.copytree(EXAMPLE_HOST, destination)
    if with_files:
        shutil.copytree(EXTENSION / "spec" / "extensions", destination / "spec" / "extensions")
    manifest = read(destination, MANIFEST)
    assert manifest["extension_decision"]["status"] == "none-required" and manifest["extensions"] == []
    if not extensions_key:
        del manifest["extensions"]
        (destination / "spec" / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return destination


def _roots(host: Path) -> tuple[str, ...]:
    return ("--repo-root", str(ROOT), "--spec-root", str(host / "spec"), "--git-root", str(host))


def _insert(capsys: pytest.CaptureFixture[str], host: Path, entry: dict[str, Any]) -> tuple[int, str]:
    code, out, err = run_split(capsys, "json", "insert", "--step", "13", ".extensions", json.dumps(entry), *_roots(host))
    return code, out + err


def _way_out(said: str) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """The ops the words give (their placeholder filled) and the two commands they name."""
    ops_line = next(line for line in said.splitlines() if line.startswith("[{"))
    assert ops_line.count(PLACEHOLDER) == 1, ops_line
    batch, attest = (shlex.split(command) for command in re.findall(r"`(specdev [^`]+)`", said))
    return json.loads(ops_line.replace(PLACEHOLDER, RATIONALE)), batch, attest


def _follow(capsys: pytest.CaptureFixture[str], host: Path, said: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Write the ops file from the words and run both commands as printed from the host root."""
    ops, batch, attest = _way_out(said)
    assert {op["op"] for op in ops} <= {"patch", "insert"}, ops
    ops_file = host / "ops.json"
    ops_file.write_text(json.dumps(ops), encoding="utf-8")
    monkeypatch.chdir(host)
    code, out, err = run_split(capsys, *(str(ops_file) if word == "<ops-file>" else word for word in batch[1:]))
    assert code == 0, out + err
    code, out, err = run_split(capsys, *attest[1:])
    assert code == 0, out + err


@pytest.mark.parametrize("extensions_key", [True, False], ids=["extensions empty", "no extensions key"])
def test_the_first_entry_is_refused_saying_why_and_the_way_out(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extensions_key: bool,
) -> None:
    host = _host(tmp_path / "host", with_files=True, extensions_key=extensions_key)
    entry = _declared_entry()
    before = (host / "spec" / MANIFEST).read_text(encoding="utf-8")
    code, said = _insert(capsys, host, entry)
    assert code != 0 and said.startswith("E767 "), said
    assert (host / "spec" / MANIFEST).read_text(encoding="utf-8") == before
    assert "has more items than the schema allows" not in said, said
    assert "none-required" in said and "allows no entry" in said and "canonical_refs_used" in said and "in one write" in said, said
    ops, batch, attest = _way_out(said)
    assert [(op["op"], op["path"]) for op in ops] == [
        ("patch", ".extension_decision.status"), ("patch", ".extension_decision.rationale"), ("patch", ".extensions"), ("patch", ".canonical_refs_used"),
    ], ops
    assert ops[0]["value"] == "extensions-required" and ops[2]["value"] == [entry] and ops[3]["value"] == [entry["governance_label_ref"]], ops
    assert batch == ["specdev", "json", "patch", f"spec/{MANIFEST}", "--batch", "<ops-file>"], batch
    assert attest == ["specdev", "attest", entry["extension_id"], "--yes", "--repo-root", str(ROOT), "--spec-root", "spec", "--git-root", "."], attest
    _follow(capsys, host, said, monkeypatch)
    manifest = read(host, MANIFEST)
    assert manifest["extension_decision"] == {"status": "extensions-required", "rationale": RATIONALE}, manifest
    assert manifest["extensions"] == [entry] and manifest["canonical_refs_used"] == [entry["governance_label_ref"]], manifest


def test_after_the_way_out_the_step_gate_of_13_reports_the_missing_files_and_nothing_of_the_decision(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = _host(tmp_path / "host", with_files=False)
    _code, said = _insert(capsys, host, _declared_entry())
    _follow(capsys, host, said, monkeypatch)
    _code, out, _err = run_split(capsys, "spec-check", str(host / "spec"), "--step", "13", "--json", *_roots(host))
    gate = json.loads(out)["step_gate"]
    of_13 = [finding for finding in gate["blocking"] if finding.get("owner") == STEP_13]
    assert len(of_13) == 2 and all(finding["code"] == "E520" for finding in of_13), of_13
    assert any("has no schema: expected extensions/ext_01_database.schema.json" in f["message"] for f in of_13), of_13
    assert any("has no file: expected extensions/ext_01_database.json" in f["message"] for f in of_13), of_13
    every = json.dumps(gate)
    assert "extension_decision" not in every and "none-required" not in every and "has more items" not in every, every


def test_on_a_manifest_that_says_extensions_required_the_insert_works_as_before(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    host = _host(tmp_path / "host", with_files=True)
    apply_delta(host, DECLARE, folder=DELTAS)
    second = {**_declared_entry(), "extension_id": "ext-02-cache", "title": "Cache Extension"}
    code, said = _insert(capsys, host, second)
    assert code == 0, said
    assert [item["extension_id"] for item in read(host, MANIFEST)["extensions"]] == ["ext-01-database", "ext-02-cache"]


def test_any_other_schema_refusal_of_an_insert_keeps_its_words(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    host = _host(tmp_path / "host", with_files=True)
    apply_delta(host, DECLARE, folder=DELTAS)
    wrong = {**_declared_entry(), "extension_id": "ext-02-cache", "title": 5}
    code, said = _insert(capsys, host, wrong)
    assert code != 0 and said.startswith("E767 Write refused: this edit introduces schema violation(s):"), said
    assert "none-required" not in said, said


def test_the_labels_of_the_way_out_keep_those_the_manifest_lists_and_add_the_entrys_once(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    """``canonical_refs_used`` after the write lists every label the manifest already lists, and the entry's label once."""
    host = _host(tmp_path / "host", with_files=True)
    entry = _declared_entry()
    other = {"id": "cn:core:governance_label:advisory", "kind": "governance_label", "version": "^1.0.0"}
    for listed, expected in (([other], [other, entry["governance_label_ref"]]), ([entry["governance_label_ref"], other], None)):
        manifest = read(host, MANIFEST)
        manifest["canonical_refs_used"] = listed
        (host / "spec" / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        code, said = _insert(capsys, host, entry)
        assert code != 0 and said.startswith("E767 "), said
        ops, _batch, _attest = _way_out(said)
        assert ops[3] == {"op": "patch", "path": ".canonical_refs_used", "value": expected or listed}, ops
