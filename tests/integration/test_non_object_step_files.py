"""A step file whose top level is no JSON object crashes no command (DEVSPEC-364, after DEVSPEC-362).

For every step file of the step-gate host and an impl_context plan, and for each top level that is JSON but no object
(``[]``, ``"x"``, ``3``): ``spec-check`` (plain and the gate of that file's step) and ``validate-all`` end normally,
with no traceback, and the file keeps its one schema finding (``invalid_document_root_type``).  The same file at the
merge-base, restored on the branch, gives a readable base or ``base: unavailable``, never a traceback.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from integration._step_gate_support import run_split, start_branch, step_gate_host
from unit.graph._synth import git
from unit.trace._lock_support import ROOT

EXAMPLE_SPEC = ROOT / "tests" / "fixtures" / "graph_example" / "spec"
STEP_FILES = sorted(path.name for path in EXAMPLE_SPEC.glob("[0-9][0-9]*_*.json"))
PLACES = (*STEP_FILES, *sorted(f"impl_context/{path.name}" for path in (EXAMPLE_SPEC / "impl_context").glob("ms_*_plan.json")))
"""Each step file of the host, relative to its spec folder."""
OTHER_PLACES = tuple(sorted(f"{folder}/{path.name}" for folder in ("common", "canon") for path in (EXAMPLE_SPEC / folder).glob("*.json")))
"""The JSON files of the host's ``common`` and ``canon`` folders (the seed manifest, the canon manifest): no step file,
so no step gate of their own, but no command may crash on them either (DEVSPEC-364 extended, RR3 #9)."""
BAD_TOPS = ("[]", '"x"', "3")


def _step_of(place: str) -> str:
    if place.startswith("impl_context/"):
        return "16a"
    match = re.match(r"(\d\d[a-z]?)_", place)
    assert match, place
    return match.group(1)


def _flags(host: Path) -> list[str]:
    return ["--repo-root", str(ROOT), "--spec-root", str(host / "spec"), "--git-root", str(host)]


def _ends_normally(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    """``specdev <argv>`` in this process; fails the test, naming the command, on an exception, a traceback or a fatal error."""
    try:
        code, out, err = run_split(capsys, *argv)
    except Exception as error:  # noqa: BLE001 - the crash is what the test reports
        pytest.fail(f"specdev {argv[0]} {' '.join(argv[2:4])}... raised {type(error).__name__}: {error}")
    assert "Traceback" not in out + err and "fatal error" not in out + err, (argv, err[-2000:])
    assert code in (0, 1), (argv, code, err[-2000:])
    return code, out, err


@pytest.mark.parametrize("bad", BAD_TOPS)
@pytest.mark.parametrize("place", PLACES)
def test_a_step_file_that_is_no_object_ends_every_command_normally(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], place: str, bad: str
) -> None:
    host = step_gate_host(tmp_path / "h")
    (host / "spec" / place).write_text(bad + "\n", encoding="utf-8")
    spec = str(host / "spec")
    finding = f"{place}: invalid_document_root_type expected=object got={type(json.loads(bad)).__name__}"
    _code, out, err = _ends_normally(capsys, "validate-all", spec, *_flags(host))
    assert (out + err).count(finding) == 1, (out + err)[-3000:]
    _ends_normally(capsys, "spec-check", spec, *_flags(host))
    _ends_normally(capsys, "spec-check", spec, *_flags(host), "--step", _step_of(place))
    _ends_normally(capsys, "status", *_flags(host))


@pytest.mark.parametrize("bad", BAD_TOPS)
@pytest.mark.parametrize("place", OTHER_PLACES)
def test_a_common_or_canon_file_that_is_no_object_ends_every_command_normally(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], place: str, bad: str
) -> None:
    host = step_gate_host(tmp_path / "h")
    (host / "spec" / place).write_text(bad + "\n", encoding="utf-8")
    spec = str(host / "spec")
    _ends_normally(capsys, "validate-all", spec, *_flags(host))
    _ends_normally(capsys, "spec-check", spec, *_flags(host))
    _ends_normally(capsys, "spec-check", spec, *_flags(host), "--step", "05")
    _ends_normally(capsys, "status", *_flags(host))


@pytest.mark.parametrize("bad", BAD_TOPS)
@pytest.mark.parametrize("place", PLACES)
def test_a_step_file_that_is_no_object_at_the_merge_base_gives_a_base_or_says_it_is_unavailable(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], place: str, bad: str
) -> None:
    host = step_gate_host(tmp_path / "h")
    path = host / "spec" / place
    good = path.read_text(encoding="utf-8")
    path.write_text(bad + "\n", encoding="utf-8")
    git(host, "commit", "-q", "-am", f"damage {place}")
    start_branch(host)
    path.write_text(good, encoding="utf-8")
    git(host, "commit", "-q", "-am", f"restore {place}")
    _code, out, _err = _ends_normally(capsys, "spec-check", str(host / "spec"), *_flags(host), "--step", _step_of(place))
    gate = [line for line in out.splitlines() if line.startswith("step gate:")]
    assert gate and ("(merge-base)" in gate[0] or "base: unavailable" in gate[0]), out[-2000:]
