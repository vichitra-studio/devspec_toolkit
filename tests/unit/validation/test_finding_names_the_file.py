"""A finding about a file of the spec folder names the file as the finding's ``file`` does (DEVSPEC-345).

In a walk of the folder (``spec-check``, ``validate-all``) the message names the file relative to the spec folder, for
every step's file and the data file of an extension alike, so that no absolute path of the host is printed.  Asked about
one file (``specdev validate <file>``), the message names the file as the caller named it.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from specdev_tools.core.errors import SpecError
from specdev_tools.validation import spec_check
from specdev_tools.validation.check_registry import CheckContext
from specdev_tools.validation.validate import validate_dir, validate_file

from ..graph._extension import edit, extension_host, spec_of

ROOT = Path(__file__).resolve().parents[3]
REQUIRED = "'owner' is a required property"
PLACES = ("extensions/ext_01_database.json", "04_fr_list.json", "impl_context/ms_account_recovery_plan.json")
"""The data file of an extension, a step's file at the top of the spec folder, and a file in a folder below it."""


def _host_without_owner(tmp_path: Path, place: str) -> Path:
    host = extension_host(tmp_path / "host")
    if not (spec_of(host) / place).is_file():
        pytest.skip(f"the example host has no {place}")
    edit(host, place, lambda document: document.pop("owner"))
    return host


def _absolute_names(errors: list[SpecError], host: Path) -> list[str]:
    roots = {str(host), os.path.realpath(host)}
    return [error.message for error in errors if any(root in error.message for root in roots)]


def _of_owner(errors: list[SpecError]) -> list[SpecError]:
    return [error for error in errors if REQUIRED in error.message]


@pytest.mark.parametrize("place", PLACES)
def test_spec_check_names_the_file_relative_to_the_spec_folder(tmp_path: Path, place: str) -> None:
    host = _host_without_owner(tmp_path, place)
    spec = str(spec_of(host))
    found = spec_check._check_schema_validation(CheckContext(repo_root=str(ROOT), spec_dir=spec, spec_root=spec))["errors"]
    owner = _of_owner(found)
    assert [error.file for error in owner] == [place]
    assert owner[0].message.startswith(f"{place}:: {REQUIRED}")
    assert _absolute_names(found, host) == []


@pytest.mark.parametrize("place", PLACES)
def test_validate_all_names_the_file_relative_to_the_spec_folder(tmp_path: Path, place: str) -> None:
    host = _host_without_owner(tmp_path, place)
    spec = str(spec_of(host))
    found = validate_dir(str(ROOT), spec, spec_root=spec)
    assert [error.message.split("\n")[0] for error in _of_owner(found)] == [f"{place}:: {REQUIRED}"]
    assert _absolute_names(found, host) == []


def test_validate_of_one_file_names_it_as_the_caller_did(tmp_path: Path) -> None:
    place = PLACES[1]
    host = _host_without_owner(tmp_path, place)
    path = str(spec_of(host) / place)
    assert [error.message.split("\n")[0] for error in _of_owner(validate_file(str(ROOT), path))] == [f"{path}:: {REQUIRED}"]


def test_a_deep_finding_of_a_step_file_names_the_file_relative_to_the_spec_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from specdev_tools.core.errors import make_error
    from specdev_tools.validation import validate

    host = extension_host(tmp_path / "host")
    spec = str(spec_of(host))
    monkeypatch.setattr(validate, "_run_deep_validation", lambda step, *args, **kwargs: [make_error("E520", "a deep finding")] if step == "04" else [])
    found = [error.message for error in validate_dir(str(ROOT), spec, spec_root=spec) if "a deep finding" in error.message]
    assert found == [f"{PLACES[1]}: a deep finding"]


@pytest.mark.parametrize("typed", ["spec/04_fr_list.json", "./spec/04_fr_list.json", "spec/../spec/04_fr_list.json"])
def test_specdev_validate_names_the_file_as_it_was_typed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, typed: str) -> None:
    """``specdev validate <file>`` names the file in its messages as the user typed it (DEVSPEC-363)."""
    from ..graph._synth import run_cli

    host = _host_without_owner(tmp_path, PLACES[1])
    monkeypatch.chdir(host)
    code, out = run_cli("validate", typed, "--repo-root", str(ROOT))
    assert code == 1, out
    assert f"E520 {typed}:: {REQUIRED}" in out, out
    assert str(host) not in out and os.path.realpath(host) not in out, out
