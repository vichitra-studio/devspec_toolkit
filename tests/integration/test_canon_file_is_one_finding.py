"""A file of the project canon that the canon lint checks is one finding, the canon lint's (round 5, after RR3 #5).

The canon lint (``canonical/lint.py``) owns the schema of ``canon/manifest.json``, ``canon/aliases.json`` and
``canon/kinds/*.json``: it checks the toolkit's canon, which lies outside the spec folder, and the project's alike,
and a check that reads the canon is skipped when it fails.  The file validator's walk of the spec folder therefore
does not judge those files a second time.  A wrong key, a file that is no JSON and a top level that is no object each
give one finding of the canon lint in ``spec-check`` and in ``validate-all``, and none of the file validator.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

import pytest

from integration._step_gate_support import run_split, step_gate_host
from unit.trace._lock_support import ROOT

PLACE = "canon/manifest.json"


def _wrong_key(path: Path) -> None:
    document = json.loads(path.read_text(encoding="utf-8"))
    document["bogus_key"] = 1
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")


BREAKS: dict[str, Callable[[Path], None]] = {
    "a wrong key": _wrong_key,
    "no JSON": lambda path: path.write_text("{", encoding="utf-8"),
    "no object": lambda path: path.write_text("[]\n", encoding="utf-8"),
}


def _flags(host: Path) -> list[str]:
    return ["--repo-root", str(ROOT), "--spec-root", str(host / "spec"), "--git-root", str(host)]


@pytest.mark.parametrize("fault", sorted(BREAKS))
def test_a_broken_canon_manifest_is_one_finding(tmp_path: Path, capsys: pytest.CaptureFixture[str], fault: str) -> None:
    host = step_gate_host(tmp_path / "h")
    BREAKS[fault](host / "spec" / PLACE)
    _code, out, _err = run_split(capsys, "spec-check", str(host / "spec"), *_flags(host), "--json")
    about = {finding["message"] for check in json.loads(out)["checks"].values() for finding in check.get("findings", [])
             if PLACE in finding["message"]}
    assert _of_the_canon_lint(about) == about, about
    _code, out, err = run_split(capsys, "validate-all", str(host / "spec"), *_flags(host))
    lines = {line.removeprefix("E520 ") for line in (out + err).splitlines() if PLACE in line}
    assert _of_the_canon_lint(lines) == lines, lines


def _of_the_canon_lint(messages: set[str]) -> set[str]:
    """*messages*, which must be one finding of the canon lint about the manifest; a file that is no JSON is also named
    by the lints that read every file of the folder (``invalid_json``), as any file that is no JSON is."""
    lint = {message for message in messages if message.startswith(f"UNRESOLVED_INPUT invalid_manifest {PLACE} ")
            or message.startswith(f"UNRESOLVED_INPUT schema_invalid {PLACE} ")}
    assert len(lint) == 1, messages
    return lint | {message for message in messages if message.startswith(f"UNRESOLVED_INPUT {PLACE} invalid_json ")}
