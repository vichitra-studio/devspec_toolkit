"""No absolute path of the host in what ``spec-check``, ``validate-all`` and ``status`` print (DEVSPEC-345, RR3 #5).

A file of the spec folder is named relative to the spec folder; a file outside it, relative to the git root.  Each
probe breaks one file of a copy of the worked example the way the review found a host path printed: the canon manifest
with a key its schema does not know, a step file that is no JSON, the seed manifest with an unknown key, the project's
command-prefix allowlist that is no object, and a trace lock that is no JSON.  No run prints the host's folder nor the
temporary folder a baseline tree is read from.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Callable

import pytest

from integration._step_gate_support import run_split, step_gate_host
from unit.trace._lock_support import ROOT


def _edit(place: str, change: Callable[[dict], None]) -> Callable[[Path], None]:
    def apply(spec: Path) -> None:
        document = json.loads((spec / place).read_text(encoding="utf-8"))
        change(document)
        (spec / place).write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    return apply


def _write(place: str, text: str) -> Callable[[Path], None]:
    def apply(spec: Path) -> None:
        (spec / place).parent.mkdir(parents=True, exist_ok=True)
        (spec / place).write_text(text, encoding="utf-8")
    return apply


PROBES: dict[str, Callable[[Path], None]] = {
    "canon manifest with an unknown key": _edit("canon/manifest.json", lambda document: document.update(bogus_key=1)),
    "a step file that is no JSON": _write("04_fr_list.json", "{"),
    "seed manifest with an unknown key": _edit("common/seed_manifest.json", lambda document: document.update(bogus_key=1)),
    "command-prefix allowlist that is no object": _write("canon/command_prefixes.json", "[]\n"),
    "trace lock that is no JSON": _write("extras/trace.lock.json", "{"),
}


def _flags(host: Path) -> list[str]:
    return ["--repo-root", str(ROOT), "--spec-root", str(host / "spec"), "--git-root", str(host)]


def _host_paths(host: Path) -> set[str]:
    temporary = tempfile.gettempdir()
    return {str(host), os.path.realpath(host), temporary, os.path.realpath(temporary)}


@pytest.mark.parametrize("probe", sorted(PROBES))
def test_no_command_prints_a_path_of_the_host(tmp_path: Path, capsys: pytest.CaptureFixture[str], probe: str) -> None:
    host = step_gate_host(tmp_path / "h")
    PROBES[probe](host / "spec")
    spec = str(host / "spec")
    runs = {
        "spec-check": ("spec-check", spec, *_flags(host)),
        "spec-check --json": ("spec-check", spec, *_flags(host), "--json"),
        "spec-check --step 05": ("spec-check", spec, *_flags(host), "--step", "05", "--detail", "all"),
        "validate-all": ("validate-all", spec, *_flags(host)),
        "validate-all --json": ("validate-all", spec, *_flags(host), "--json"),
        "status": ("status", *_flags(host)),
    }
    printed = {}
    for name, argv in runs.items():
        _code, out, err = run_split(capsys, *argv)
        if name == "validate-all --json":
            out = json.dumps({key: value for key, value in json.loads(out).items() if key != "spec_dir"})  # the input, echoed
        printed[name] = [line for line in (out + err).splitlines() if any(path in line for path in _host_paths(host))]
    assert {name: lines for name, lines in printed.items() if lines} == {}


def test_validate_json_names_the_file_as_it_was_typed(tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    host = step_gate_host(tmp_path / "h")
    monkeypatch.chdir(host)
    _code, out, _err = run_split(capsys, "validate", "spec/04_fr_list.json", "--json", "--repo-root", str(ROOT))
    assert json.loads(out)["file"] == "spec/04_fr_list.json"


def test_a_wrong_key_in_the_seed_manifest_is_one_finding(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The seed lint validates the manifest as the file validator names it, so ``spec-check`` merges the two (RR3 #4)."""
    host = step_gate_host(tmp_path / "h")
    PROBES["seed manifest with an unknown key"](host / "spec")
    _code, out, _err = run_split(capsys, "spec-check", str(host / "spec"), *_flags(host), "--json")
    about = [finding["message"] for check in json.loads(out)["checks"].values() for finding in check.get("findings", [])
             if "bogus_key" in finding["message"]]
    assert sorted(set(about)) == ["common/seed_manifest.json:: Additional properties are not allowed ('bogus_key' was unexpected)"], about
    _code, out, err = run_split(capsys, "spec-check", str(host / "spec"), *_flags(host))
    assert [line for line in (out + err).splitlines() if "bogus_key" in line] == [
        "E520 common/seed_manifest.json:: Additional properties are not allowed ('bogus_key' was unexpected)"
    ], out + err


def _submodule_host(destination: Path) -> Path:
    """The worked example as a host with the toolkit's data (canon, schemas, prompts, the registries) at
    ``devspec_toolkit/``, as a submodule deployment has it: the toolkit lies outside the spec folder, inside the git root."""
    host = step_gate_host(destination)
    toolkit = host / "devspec_toolkit"
    for folder in ("canon", "schema", "prompts"):
        shutil.copytree(ROOT / folder, toolkit / folder)
    (toolkit / "tools").mkdir()
    for registry in (ROOT / "tools").glob("*.json"):
        shutil.copy(registry, toolkit / "tools" / registry.name)
    return host


@pytest.mark.parametrize(
    ("place", "break_it", "expected"),
    [
        ("canon/manifest.json", _edit("canon/manifest.json", lambda document: document.update(bogus_key=1)),
         "E520 UNRESOLVED_INPUT schema_invalid devspec_toolkit/canon/manifest.json uri=vc:core:canon path=$ detail="
         "Additional properties are not allowed ('bogus_key' was unexpected)"),
        ("tools/command_prefixes.json", _write("tools/command_prefixes.json", "[]\n"),
         "warning: hallucination-lint ignored devspec_toolkit/tools/command_prefixes.json: it must be a JSON object; "
         "using defaults only."),
    ],
)
def test_a_toolkit_file_outside_the_spec_folder_is_named_from_the_git_root(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, place: str,
    break_it: Callable[[Path], None], expected: str,
) -> None:
    """A file outside the spec folder is named relative to the git root (RR3 #5): the toolkit's ``canon/manifest.json``
    of a submodule host is ``devspec_toolkit/canon/manifest.json``, never the bare name the project canon's
    ``spec/canon/manifest.json`` is printed as."""
    host = _submodule_host(tmp_path / "h")
    break_it(host / "devspec_toolkit")
    flags = ["--repo-root", str(host / "devspec_toolkit"), "--spec-root", str(host / "spec"), "--git-root", str(host)]
    bare = re.compile(rf"(?<![\w/.-]){re.escape(place)}")  # the toolkit file under the name of the project's (RR4 #4)
    for command in ("spec-check", "validate-all", "status"):
        _code, out, err = run_split(capsys, command, *((str(host / "spec"),) if command != "status" else ()), *flags)
        lines = (out + err).splitlines()
        if command != "status":
            assert expected in lines, (command, place, out + err)
        assert [line for line in lines if bare.search(line)] == [], (command, place)
        found = [line.strip() for line in lines if place in line and line.strip().startswith(("E520", "warning"))]
        assert len(set(found)) <= 1, (command, found)  # one finding, however often a report repeats it
    monkeypatch.chdir(host)
    _code, out, err = run_split(capsys, "validate", "spec/04_fr_list.json", "--repo-root", "devspec_toolkit", "--git-root", ".")
    assert [line for line in (out + err).splitlines() if bare.search(line)] == [], out + err


@pytest.mark.parametrize("argv", [
    ("canonical-lint", "canon", "--repo-root", "devspec_toolkit", "--spec-root", "spec"),
    ("validate", "spec/common/seed_manifest.json", "--repo-root", "devspec_toolkit"),
    ("validate", "spec/impl_context/ms_account_recovery_plan.json", "--repo-root", "devspec_toolkit"),
    ("validate", "spec/extras/trace.lock.json", "--repo-root", "devspec_toolkit"),
    ("validate", "spec/extras/verification/ver-password-reset-expired-token.json", "--repo-root", "devspec_toolkit"),
    ("validate", "spec/canon/kinds/x.json", "--repo-root", "devspec_toolkit"),
    ("validate", "spec/04_fr_list.json", "--repo-root", "devspec_toolkit"),
], ids=["canonical-lint", "validate common", "validate impl_context", "validate extras", "validate extras record",
        "validate canon kind", "validate step file"])
def test_without_the_git_root_a_toolkit_canon_file_is_named_from_the_host(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, argv: tuple[str, ...]
) -> None:
    """RR5 #6: with no ``--git-root`` the host is the folder that holds the spec folder (``host_root_of``), found by
    walking up from a file in a subfolder of the spec folder; the toolkit's canon of a submodule host is then still
    ``devspec_toolkit/canon/manifest.json``, never the bare name of the project's canon file."""
    host = _submodule_host(tmp_path / "h")
    _edit("canon/manifest.json", lambda document: document.update(bogus_key=1))(host / "devspec_toolkit")
    (host / "spec" / "canon" / "kinds").mkdir(parents=True, exist_ok=True)
    (host / "spec" / "canon" / "kinds" / "x.json").write_text(
        json.dumps({"$schema": "vc:canon:kind", "registry_version": "1.0.0", "kind": "x", "entries": []}), encoding="utf-8"
    )
    monkeypatch.chdir(host)
    _code, out, err = run_split(capsys, *argv)
    lines = (out + err).splitlines()
    assert any("devspec_toolkit/canon/manifest.json" in line for line in lines), out + err
    assert [line for line in lines if re.search(r"(?<![\w/.-])canon/manifest\.json", line)] == [], out + err
