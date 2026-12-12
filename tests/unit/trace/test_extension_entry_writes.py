"""Writes of the entries of the manifest of step 13 whose words must lead to a write that works (R4 #1, R2 #4, R2 #5).

- The last entry of an ``extensions-required`` manifest: ``json delete --id <extension-id>`` is refused (E767, nothing
  written), as the first entry of a ``none-required`` manifest is (DEVSPEC-341): no recorded decision is changed as a
  side effect of a delete.  The words give the batch that changes the decision to ``none-required``, its rationale, the
  entries and the labels in one write, then the ``git rm`` of the extension's two files and the ``attest --prune`` of
  their lock entries.  Followed as printed, the step gate of 13 holds no finding of step 13 and the lock no entry of the
  extension.
- The ops printed for a first entry are checked against the schema before they are printed: an entry the schema refuses
  is refused with its own cause, not with ops that ``json patch --batch`` then refuses.
- An entry with no ``extension_id`` gets no id made from its title (which the pattern ``ext-NN-<topic>`` refuses): the
  insert is refused naming the pattern.
"""
from __future__ import annotations

import json
import re
import shlex
import subprocess
from pathlib import Path
from typing import Any

import pytest

from integration._step_gate_support import run_split
from specdev_tools.trace.lockfile import read_lock
from unit.graph._extension import (
    CRITERION, DATA_PLACE, DECLARE, DELTAS, ENTRY, MANIFEST, SCHEMA_PLACE, STEP_13, accept_links, extension_host, graph_of, read,
)
from unit.trace._lock_support import ROOT

PATTERN = "^ext-[0-9]{2}-[a-z0-9-]+$"
FILL = "The core steps 05 to 07 now express every node the project needs, so no domain needs a dedicated schema."


def _roots(host: Path) -> tuple[str, ...]:
    return ("--repo-root", str(ROOT), "--spec-root", str(host / "spec"), "--git-root", str(host))


def _git(host: Path, *argv: str) -> None:
    subprocess.run(["git", *argv], cwd=host, check=True, capture_output=True)


def _committed(host: Path) -> Path:
    _git(host, "init", "-q", "-b", "main")
    _git(host, "add", "-A")
    _git(host, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "base")
    return host


def _declared_entry() -> dict[str, Any]:
    ops = json.loads((DELTAS / f"{DECLARE}.json").read_text(encoding="utf-8"))["ops"]
    value = next(op["value"] for op in ops if op["path"] == ["extensions"])
    return value[0] if isinstance(value, list) else value


def _said(capsys: pytest.CaptureFixture[str], host: Path, *argv: str) -> tuple[int, str]:
    code, out, err = run_split(capsys, *argv, *_roots(host))
    return code, out + err


def _ops_and_commands(said: str, placeholder: str) -> tuple[list[dict[str, Any]], list[list[str]]]:
    ops_line = next(line for line in said.splitlines() if line.startswith("[{"))
    assert ops_line.count(placeholder) == 1, ops_line
    commands = [shlex.split(command) for command in re.findall(r"`((?:specdev|git) [^`]+)`", said)]
    return json.loads(ops_line.replace(placeholder, FILL)), commands


def _extension_ids(host: Path) -> set[str]:
    graph = graph_of(host)
    return {node.id for node in graph.nodes if node.file.startswith("extensions/")} | {ENTRY}


# --- the last entry --------------------------------------------------------------------------------------------------


@pytest.fixture
def refined(tmp_path: Path) -> Path:
    """The extension example, declared and refined, its lock accepting every link, committed."""
    host = extension_host(tmp_path / "host")
    accept_links(host)
    return _committed(host)


def test_the_last_entry_is_refused_saying_why_and_the_way_out_clears_step_13(
    capsys: pytest.CaptureFixture[str], refined: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = refined
    ours = _extension_ids(host)
    code, said = _said(capsys, host, "json", "delete", "--id", CRITERION)  # prompt 13, removal step (1): what refines its items
    assert code == 0, said
    before = (host / "spec" / MANIFEST).read_text(encoding="utf-8")
    code, said = _said(capsys, host, "json", "delete", "--id", ENTRY)
    assert code != 0 and said.startswith("E767 "), said
    assert (host / "spec" / MANIFEST).read_text(encoding="utf-8") == before
    assert "has fewer items than the schema requires" not in said, said
    assert "extensions-required" in said and "last entry" in said and "nothing was written" in said, said
    assert "at least 40 characters" in said, said
    ops, commands = _ops_and_commands(said, "<why no domain needs an extension now>")
    assert [(op["op"], op["path"]) for op in ops] == [
        ("patch", ".extension_decision.status"), ("patch", ".extension_decision.rationale"), ("patch", ".extensions"), ("patch", ".canonical_refs_used"),
    ], ops
    assert ops[0]["value"] == "none-required" and ops[2]["value"] == [] and ops[3]["value"] == [], ops
    batch, remove, prune = commands
    assert batch == ["specdev", "json", "patch", f"spec/{MANIFEST}", "--batch", "<ops-file>"], batch
    assert remove == ["git", "rm", f"spec/{SCHEMA_PLACE}", f"spec/{DATA_PLACE}"], remove
    assert prune == ["specdev", "attest", "--prune", "--repo-root", str(ROOT), "--spec-root", "spec", "--git-root", "."], prune
    ops_file = host.parent / "ops.json"
    ops_file.write_text(json.dumps(ops), encoding="utf-8")
    monkeypatch.chdir(host)
    code, out, err = run_split(capsys, *(str(ops_file) if word == "<ops-file>" else word for word in batch[1:]))
    assert code == 0, out + err
    subprocess.run(remove, cwd=host, check=True, capture_output=True)
    code, out, err = run_split(capsys, *prune[1:])
    assert code == 0, out + err
    manifest = read(host, MANIFEST)
    assert manifest["extension_decision"] == {"status": "none-required", "rationale": FILL}, manifest
    assert manifest["extensions"] == [] and manifest["canonical_refs_used"] == [], manifest
    left = [entry.key for entry in read_lock(str(host / "spec")).entries if entry.source in ours or entry.target in ours]
    assert left == [], left
    code, out, _err = run_split(capsys, "spec-check", "spec", "--step", "13", "--json", "--repo-root", str(ROOT), "--spec-root", "spec", "--git-root", ".")
    of_13 = [finding for finding in json.loads(out)["step_gate"]["blocking"] if finding.get("owner") == STEP_13]
    assert of_13 == [], of_13


def test_an_entry_that_is_not_the_last_is_deleted_as_before(capsys: pytest.CaptureFixture[str], refined: Path) -> None:
    host = refined
    code, said = _said(capsys, host, "json", "insert", "--step", "13", ".extensions", json.dumps({**_declared_entry(), "extension_id": "ext-02-cache", "title": "Cache Extension"}))
    assert code == 0, said
    code, said = _said(capsys, host, "json", "delete", "--id", "ext-02-cache")
    assert code == 0, said
    assert [entry["extension_id"] for entry in read(host, MANIFEST)["extensions"]] == [ENTRY]


# --- the first entry -------------------------------------------------------------------------------------------------


@pytest.fixture
def none_required(tmp_path: Path) -> Path:
    """The worked example (its manifest says none-required) with the extension's two files and no entry."""
    return extension_host(tmp_path / "host", declared=False, refined=False)


def test_the_first_entry_words_name_the_length_the_rationale_needs(capsys: pytest.CaptureFixture[str], none_required: Path) -> None:
    host = none_required
    code, said = _said(capsys, host, "json", "insert", "--step", "13", ".extensions", json.dumps(_declared_entry()))
    assert code != 0 and "none-required" in said and "at least 40 characters" in said, said


def test_a_first_entry_the_schema_refuses_is_refused_with_its_own_cause_and_no_ops(capsys: pytest.CaptureFixture[str], none_required: Path) -> None:
    host = none_required
    before = (host / "spec" / MANIFEST).read_text(encoding="utf-8")
    wrong = {**_declared_entry(), "schema_design_guidelines": "Keep tables small."}
    code, said = _said(capsys, host, "json", "insert", "--step", "13", ".extensions", json.dumps(wrong))
    assert code != 0 and said.startswith("E767 Write refused: this edit introduces schema violation(s):"), said
    assert "schema_design_guidelines" in said, said
    assert not any(line.startswith("[{") for line in said.splitlines()), said
    assert (host / "spec" / MANIFEST).read_text(encoding="utf-8") == before


# --- an entry with no extension_id -----------------------------------------------------------------------------------


@pytest.mark.parametrize("declared", [False, True], ids=["none-required", "extensions-required"])
def test_an_entry_with_no_extension_id_is_refused_naming_the_pattern(capsys: pytest.CaptureFixture[str], tmp_path: Path, declared: bool) -> None:
    host = extension_host(tmp_path / "host", declared=declared, refined=False)
    before = (host / "spec" / MANIFEST).read_text(encoding="utf-8")
    entry = {key: value for key, value in _declared_entry().items() if key != "extension_id"} | {"title": "Cache Extension"}
    code, said = _said(capsys, host, "json", "insert", "--step", "13", ".extensions", json.dumps(entry))
    assert code != 0 and said.startswith("E767 "), said
    assert "extension_id" in said and PATTERN in said and "ext-NN-<topic>" in said, said
    assert "cache-extension" not in said and not any(line.startswith("[{") for line in said.splitlines()), said
    assert (host / "spec" / MANIFEST).read_text(encoding="utf-8") == before
