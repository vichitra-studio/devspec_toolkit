"""While a spec file cannot be read, its missing nodes make no knock-on findings (RR4 #7, after RR3 #8).

A file that is no JSON, or whose top level is no object, gives no nodes; the finding that names the file is the one
cause.  So, while ``graph.load_errors`` is non-empty, no link is called suspect because something above it vanished
(E763), and no node is called unused because its user is in the file (E740, E741), as no lock entry is called gone
(E762).  Once the file is repaired the checks run again.  The probes are the reviewer's: ``04 = []`` gave 16 E763,
``07 = []`` gave E740 and E741, and the seed manifest as ``"x"`` gave 56 E763.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from integration._step_gate_support import run_split, step_gate_host
from unit.trace._lock_support import ROOT

KNOCK_ONS = {"E740", "E741", "E762", "E763"}
PROBES = {
    "04_fr_list.json": "[]",
    "07_nfrs.json": "[]",
    "07_nfrs.json as no JSON": "{",
    "common/seed_manifest.json": '"x"',
}


def _codes(capsys: pytest.CaptureFixture[str], host: Path) -> list[str]:
    flags = ["--repo-root", str(ROOT), "--spec-root", str(host / "spec"), "--git-root", str(host)]
    _code, out, _err = run_split(capsys, "spec-check", str(host / "spec"), *flags, "--json")
    return [finding["code"] for check in json.loads(out)["checks"].values() for finding in check.get("findings", [])]


@pytest.mark.parametrize("probe", sorted(PROBES))
def test_an_unreadable_file_is_its_finding_without_knock_ons(tmp_path: Path, capsys: pytest.CaptureFixture[str], probe: str) -> None:
    host = step_gate_host(tmp_path / "h")
    # the readable host has E740s of its own: while a file cannot be read the check is skipped, so they go too, and
    # come back with the repair (the finding that names the file is the one cause meanwhile)
    assert "E740" in _codes(capsys, host)
    (host / "spec" / probe.split(" ")[0]).write_text(PROBES[probe], encoding="utf-8")
    codes = _codes(capsys, host)
    assert "E520" in codes
    assert sorted(code for code in codes if code in KNOCK_ONS) == []


def test_a_suspect_link_of_a_readable_spec_is_still_reported(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The skip holds only while a file cannot be read: an edit of a target on a readable spec is still E763."""
    host = step_gate_host(tmp_path / "h")
    place = host / "spec" / "04_fr_list.json"
    document = json.loads(place.read_text(encoding="utf-8"))
    document["functional_requirements"][0]["statement"] += " Edited."
    place.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    assert "E763" in _codes(capsys, host)
