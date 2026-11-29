"""What canonical integrity names, and how often (DEVSPEC-336, DEVSPEC-344).

- Every finding names its file relative to the spec folder it is given, as the other checks of ``spec-check`` write
  the ``file`` of a finding: never with ``../``, never with an absolute path, the same text wherever the spec sits.
- The ``canonical-autofix`` command of an E210 names the spec folder as a person runs it from the host root.
- The schema finding of a file is said once: by schema validation inside ``spec-check``; by canonical integrity only
  when it runs alone, and then in the words of schema validation.
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from integration._step_gate_support import NESTED_SPEC, nested_step_gate_host, run_split
from specdev_tools.canonical.integrity import validate_canonical_integrity, validate_canonical_integrity_file
from unit.graph._extension import DATA_PLACE, extension_host
from unit.trace._lock_support import ROOT

FR_FILE = "04_fr_list.json"
NFR_FILE = "07_nfrs.json"
PLAN_FILE = "impl_context/ms_account_recovery_plan.json"
STRAY_ID = "cn:project:capability:never-used-here"


def _edit(spec: Path, place: str, change: Callable[[dict[str, Any]], Any]) -> None:
    path = spec / place
    document = json.loads(path.read_text(encoding="utf-8"))
    change(document)
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")


def _declare_unused(document: dict[str, Any]) -> None:
    """A ``canonical_refs_used`` entry no ``*_ref`` of the file uses: an E210 ``canonical_refs_used_extra``."""
    document.setdefault("canonical_refs_used", []).append({"id": STRAY_ID, "kind": "capability", "version": "^1.0.0"})


def _drifted(spec: Path) -> None:
    """The spec folder *spec* with an E210 and an E110 (the unknown id) in the FR list, and an unknown ``$schema`` in the NFRs."""
    _edit(spec, FR_FILE, _declare_unused)
    _edit(spec, NFR_FILE, lambda document: document.update({"$schema": "vc:step-07-nope"}))


def _alone(spec: Path) -> list[Any]:
    return validate_canonical_integrity(str(ROOT), str(spec), project_canon_dir=str(spec / "canon"), spec_root=str(spec))


def _shown(errors: list[Any]) -> list[tuple[str, str, str | None]]:
    return sorted((error.code, error.message, error.file) for error in errors)


def _no_climb_no_absolute(errors: list[Any], *roots: Path) -> None:
    for error in errors:
        for text in (error.message, error.file or ""):
            assert "../" not in text and not text.startswith("/"), error
            assert not any(str(root) in text or os.path.realpath(root) in text for root in roots), error


# --- DEVSPEC-336: the path of a finding ------------------------------------------------------------------------------


def test_a_finding_names_its_file_relative_to_the_spec_folder_wherever_the_spec_sits(tmp_path: Path) -> None:
    near = extension_host(tmp_path / "near")
    far = extension_host(tmp_path / "a" / "b" / "c" / "far")
    for host in (near, far):
        _drifted(host / "spec")
    seen_near, seen_far = _alone(near / "spec"), _alone(far / "spec")
    assert _shown(seen_near) == _shown(seen_far)
    _no_climb_no_absolute(seen_near + seen_far, tmp_path)
    by_code = {error.code: error for error in seen_near}
    assert by_code["E210"].file == FR_FILE and f" {FR_FILE} " in by_code["E210"].message, by_code["E210"]
    assert by_code["E110"].file == FR_FILE and by_code["E110"].message.endswith(f" {FR_FILE}:canonical_refs_used[1]"), by_code["E110"]
    assert [error.file for error in seen_near if error.code == "E520"] == [NFR_FILE], _shown(seen_near)


def test_the_file_of_a_finding_is_the_one_schema_validation_gives_in_spec_check(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    host = extension_host(tmp_path / "host")
    _edit(host / "spec", FR_FILE, _declare_unused)
    _edit(host / "spec", DATA_PLACE, _declare_unused)
    _code, out, _err = run_split(capsys, *_three(host, "spec-check", "--json"))
    checks = json.loads(out)["checks"]
    integrity = [finding for finding in checks["canonical-integrity"]["findings"] if finding["code"] == "E210"]
    assert sorted(finding["file"] for finding in integrity) == sorted([FR_FILE, DATA_PLACE]), integrity
    every_file = {finding["file"] for check in checks.values() for finding in check.get("findings", []) if finding.get("file")}
    assert {FR_FILE, DATA_PLACE} <= every_file  # the form the graph and schema findings of these files use too


def test_a_single_file_names_its_file_relative_to_its_spec_folder(tmp_path: Path) -> None:
    host = extension_host(tmp_path / "host")
    spec = host / "spec"
    _edit(spec, FR_FILE, _declare_unused)
    found = validate_canonical_integrity_file(str(ROOT), str(spec / FR_FILE), project_canon_dir=str(spec / "canon"), spec_root=str(spec))
    assert {error.file for error in found if error.code == "E210"} == {FR_FILE}, _shown(found)
    _no_climb_no_absolute(found, tmp_path)


# --- DEVSPEC-336: the canonical-autofix command of an E210 -------------------------------------------------------------


def _autofix_words(error: Any) -> list[str]:
    """The words of the command an E210 says to run: ``./tools/run_specdev.sh canonical-autofix <spec> --repo-root <toolkit> --write``."""
    return shlex.split(error.message.split("— run '", 1)[1].split("' to sync", 1)[0])


def _autofix_folder(error: Any) -> str:
    words = _autofix_words(error)
    assert words[:2] == ["./tools/run_specdev.sh", "canonical-autofix"] and words[3] == "--repo-root" and words[5:] == ["--write"], words
    return words[2]


@pytest.mark.parametrize("place", [FR_FILE, DATA_PLACE, PLAN_FILE], ids=["step file", "extension data file", "plan of a milestone"])
def test_the_autofix_command_names_the_spec_folder_as_run_from_the_host_root(tmp_path: Path, place: str) -> None:
    host = extension_host(tmp_path / "host")  # no git: the host root is the folder that holds the spec folder
    _edit(host / "spec", place, _declare_unused)
    e210 = [error for error in _alone(host / "spec") if error.code == "E210" and error.file == place]
    assert [_autofix_folder(error) for error in e210] == ["spec"], _shown(e210)
    assert _autofix_words(e210[0])[4] == str(ROOT)  # the toolkit lies outside this host: it is named by its path


def test_the_autofix_command_of_a_nested_spec_folder_names_its_path_from_the_repository_top(tmp_path: Path) -> None:
    host = nested_step_gate_host(tmp_path / "host")
    spec = host / NESTED_SPEC
    _edit(spec, FR_FILE, _declare_unused)
    e210 = [error for error in _alone(spec) if error.code == "E210"]
    assert [_autofix_folder(error) for error in e210] == [NESTED_SPEC], _shown(e210)


# --- DEVSPEC-344: a schema finding is said once ------------------------------------------------------------------------

SCHEMA_MISTAKES: dict[str, tuple[str, Callable[[dict[str, Any]], Any]]] = {
    "an unknown $schema": (NFR_FILE, lambda document: document.update({"$schema": "vc:step-07-nope"})),
    "an empty $schema": (NFR_FILE, lambda document: document.update({"$schema": " "})),
    "a $schema that is no string": (NFR_FILE, lambda document: document.update({"$schema": 7})),
    "the schema of another extension": (DATA_PLACE, lambda document: document.update({"$schema": "vc:ext-01-other"})),
}


def _three(host: Path, *argv: str) -> list[str]:
    command, *rest = argv
    return [command, str(host / "spec"), *rest, "--repo-root", str(ROOT), "--spec-root", str(host / "spec"), "--git-root", str(host)]


def _of_file(findings: list[dict[str, Any]], spec: Path, place: str) -> list[dict[str, Any]]:
    path = str(spec / place)
    return [finding for finding in findings if finding.get("file") == place or path in finding["message"] or f" {place} " in finding["message"]]


@pytest.mark.parametrize("mistake", list(SCHEMA_MISTAKES), ids=list(SCHEMA_MISTAKES))
def test_a_schema_finding_is_said_once_in_spec_check_and_alone_in_its_words(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, mistake: str,
) -> None:
    place, change = SCHEMA_MISTAKES[mistake]
    host = extension_host(tmp_path / "host")
    spec = host / "spec"
    _edit(spec, place, change)
    _code, out, _err = run_split(capsys, *_three(host, "spec-check", "--json"))
    checks = json.loads(out)["checks"]
    said = {name: _of_file([f for f in check.get("findings", []) if f["code"] in ("E520", "E521")], spec, place) for name, check in checks.items()}
    assert len(said["schema-validation"]) == 1 and said["canonical-integrity"] == [], said
    by_schema_validation = said["schema-validation"][0]["message"]
    _code, out, _err = run_split(capsys, *_three(host, "canonical-integrity", "--json"))
    alone = [finding for finding in json.loads(out)["errors"] if finding["code"] in ("E520", "E521")]
    assert [finding.get("file") for finding in alone] == [place], alone
    assert alone[0]["message"] == by_schema_validation.replace(str(spec / place), place), (alone[0]["message"], by_schema_validation)


def test_validate_all_says_a_schema_finding_once(tmp_path: Path) -> None:
    from specdev_tools.validation.validate import validate_dir

    host = extension_host(tmp_path / "host")
    spec = host / "spec"
    _edit(spec, NFR_FILE, lambda document: document.update({"$schema": "vc:step-07-nope"}))
    said = validate_dir(str(ROOT), str(spec), project_canon_dir=str(spec / "canon"), git_root=str(host), spec_root=str(spec))
    assert len([error for error in said if "schema_not_found" in error.message]) == 1, [e.message for e in said if e.code == "E520"]


def test_a_copy_of_the_spec_elsewhere_says_the_same_schema_finding(tmp_path: Path) -> None:
    near = extension_host(tmp_path / "near")
    _edit(near / "spec", NFR_FILE, lambda document: document.update({"$schema": "vc:step-07-nope"}))
    far = tmp_path / "x" / "y" / "far"
    shutil.copytree(near, far)
    assert _shown(_alone(near / "spec")) == _shown(_alone(far / "spec"))


# --- the commands of a finding run as printed from the host root (the lead's rulings on DEVSPEC-336) ----------------


def _submodule_host(tmp_path: Path) -> tuple[Path, Path]:
    """A copy of the example whose toolkit sits at ``devspec_toolkit`` in the host (a link to this toolkit), as a submodule does."""
    host = extension_host(tmp_path / "host")
    toolkit = host / "devspec_toolkit"
    toolkit.symlink_to(ROOT, target_is_directory=True)
    return host, toolkit


def _alone_with(toolkit: Path, spec: Path) -> list[Any]:
    return validate_canonical_integrity(str(toolkit), str(spec), project_canon_dir=str(spec / "canon"), spec_root=str(spec))


def test_the_toolkit_of_the_command_is_named_from_the_host_root_and_the_file_part_stays(tmp_path: Path) -> None:
    host, toolkit = _submodule_host(tmp_path)
    elsewhere = extension_host(tmp_path / "elsewhere")
    for spec in (host / "spec", elsewhere / "spec"):
        _edit(spec, FR_FILE, _declare_unused)
    (inside,) = [error for error in _alone_with(toolkit, host / "spec") if error.code == "E210"]
    (outside,) = [error for error in _alone(elsewhere / "spec") if error.code == "E210"]
    assert _autofix_words(inside)[2:5] == ["spec", "--repo-root", "./devspec_toolkit"], inside.message
    assert _autofix_words(outside)[2:5] == ["spec", "--repo-root", str(ROOT)], outside.message
    assert inside.file == outside.file == FR_FILE
    assert inside.message.split(" — run ", 1)[0] == outside.message.split(" — run ", 1)[0]  # the file part is the same text


def test_the_autofix_command_runs_as_printed_from_the_host_root(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    host, toolkit = _submodule_host(tmp_path)
    spec = host / "spec"
    _edit(spec, FR_FILE, _declare_unused)
    (e210,) = [error for error in _alone_with(toolkit, spec) if error.code == "E210"]
    words = _autofix_words(e210)
    monkeypatch.chdir(host)  # the wrapper runs specdev with the words as they are
    code, out, err = run_split(capsys, *words[1:])
    assert code == 0, out + err
    assert STRAY_ID not in json.dumps(json.loads((spec / FR_FILE).read_text(encoding="utf-8")).get("canonical_refs_used"))
    assert [error for error in _alone_with(toolkit, spec) if error.code == "E210"] == []


def test_the_canon_accept_command_of_an_e110_runs_from_the_host_root(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    host, toolkit = _submodule_host(tmp_path)
    spec = host / "spec"
    _edit(spec, FR_FILE, _declare_unused)
    monkeypatch.chdir(host)
    _code, out, _err = run_split(capsys, "canonical-integrity", "spec", "--repo-root", "./devspec_toolkit", "--spec-root", "./spec", "--git-root", ".", "--json")
    (e110,) = [finding for finding in json.loads(out)["errors"] if finding["code"] == "E110"]
    (candidate,) = e110["remediation"]["parameters"]["candidates"]
    words = shlex.split(candidate["command"])
    assert words[:4] == ["specdev", "canon-accept", "--from", f"spec/{FR_FILE}"], words
    assert words[words.index("--repo-root") + 1] == "./devspec_toolkit" and words[words.index("--git-root") + 1] == ".", words
    assert "--spec-root" not in words, words
    code, out, err = run_split(capsys, *words[1:])
    said = out + err
    assert not any(words in said for words in ("spec file not found", "unrecognized arguments", "error: argument")), said
    assert code in (0, 1), said  # it may accept or refuse on what the file proposes, not on the path or a flag
