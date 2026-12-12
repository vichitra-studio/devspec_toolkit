"""One mistake in the files of an extension is one finding, on the file it is in (DEVSPEC-245, fix round 2: C2 and C3).

The host is the worked example as a git repository with two declared extensions: the database extension of
``tests/fixtures/extension_example`` and a cache extension whose items name a table of the first in a plain field (the
operator's ruling: a dependency between kinds of the extensions is data, not a link).  Each
case makes one mistake and reads what the step gate of 13 and the graph commands say.

- A schema file that is refused (a wrong ``$id``, a dialect that is not 2020-12, a schema the metaschema refuses) is
  the one finding of step 13, on that schema file.  Its words say that the data file is not checked and that the graph
  is not built.  ``stale``, ``node`` and ``status`` refuse with the same finding.
- A link to a kind nobody declares is still reported once the refused schema is corrected.
- A data file with the wrong ``$schema`` is one finding.  A file of the folder that no entry declares is one finding,
  with the two ways out, and nothing else is said of it.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest

from integration._step_gate_support import apply_delta, attest, commit_all, run_split, step_gate_host
from specdev_tools.validation.validate import validate_dir
from unit.graph._extension import (
    DATA_PLACE, DECLARE, DELTAS, EXTENSION, MANIFEST, REFINE, SCHEMA_PLACE, SECOND_DATA_PLACE, SECOND_SCHEMA_PLACE, STEP_13, TABLE,
    second_data, second_schema,
)
from unit.trace._lock_support import ROOT

DRAFT_07 = "http://json-schema.org/draft-07/schema#"
URI = "vc:ext-01-database"
CACHE = "cache-reset-attempts"
STRAY_SCHEMA = "extensions/ext_09_orphan.schema.json"
STRAY_DATA = "extensions/ext_09_orphan.json"
NOT_DECLARED = f"no entry of {MANIFEST} declares it"


FILLED_FROM = {"$ref": "vc:core:atoms#kebabId"}
"""The plain field of a cache that names the table it is filled from."""


def _link_to(kind: str) -> dict[str, Any]:
    """A link field of the cache kind that names nodes of *kind* (a kind nobody declares)."""
    return {"type": "array", "items": {"$ref": "vc:core:atoms#kebabId"}, "x-link": {"kinds": [kind], "required": False, "same_step_kinds": [kind]}}


def _write(host: Path, place: str, document: Any) -> None:
    (host / "spec" / place).write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")


def _edit(host: Path, place: str, change: Any) -> None:
    path = host / "spec" / place
    document = json.loads(path.read_text(encoding="utf-8"))
    change(document)
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")


def _two_extensions(destination: Path, *, link_kind: str | None = None) -> Path:
    """The worked example with the database extension and a declared cache extension; with *link_kind*, the cache kind has a ``depends_on`` that names that kind; all committed."""
    host = step_gate_host(destination, attested=False)
    shutil.copytree(EXTENSION / "spec" / "extensions", host / "spec" / "extensions")
    for delta in (DECLARE, REFINE):
        apply_delta(host, delta, folder=DELTAS)
    rules = {"type": "array", "items": {"type": "string"}}
    schema = second_schema(filled_from=FILLED_FROM, **({"depends_on": _link_to(link_kind)} if link_kind else {}))
    schema["properties"].update(eviction_rules=rules, validation_rules=rules)
    data = second_data({"cache_id": CACHE, "name": "Reset attempts", "derives_from": ["identity-service"], "filled_from": TABLE})
    data.update(eviction_rules=["An entry is dropped when its time has passed."], validation_rules=["A test reads the cache after that time and finds no entry."])
    _write(host, SECOND_SCHEMA_PLACE, schema)
    _write(host, SECOND_DATA_PLACE, data)

    def declare(manifest: dict[str, Any]) -> None:
        first = manifest["extensions"][0]
        manifest["extensions"].append({
            **first, "extension_id": "ext-02-cache", "title": "Cache Extension", "area_of_concern": "Performance",
            "justification": "The reset flow counts attempts per member in a short-lived cache; no core step describes a cache.",
            "justified_by": ["identity-service"], "required_schema_sections": ["caches", "eviction_rules", "validation_rules"],
            "schema_design_guidelines": "Reuse vc:core:atoms#kebabId for cache ids (cache-{name}). Every cache names the table it is filled from; include validation_rules that a test can verify.",
        })

    _edit(host, MANIFEST, declare)
    if link_kind is None:  # with a link to a kind nobody declares there is no graph to accept links in
        attest(host)
    commit_all(host, "two extensions")
    return host


@pytest.fixture
def host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)  # the commands run from another folder than the host
    return _two_extensions(tmp_path / "host")


def _flags(host: Path) -> list[str]:
    return ["--repo-root", str(ROOT), "--spec-root", str(host / "spec"), "--git-root", str(host)]


def _report(capsys: pytest.CaptureFixture[str], host: Path, *flags: str) -> tuple[int, dict[str, Any]]:
    code, out, _err = run_split(capsys, "spec-check", str(host / "spec"), *_flags(host), "--json", *flags)
    return code, json.loads(out)


def _gate(capsys: pytest.CaptureFixture[str], host: Path) -> tuple[int, dict[str, Any]]:
    code, report = _report(capsys, host, "--step", "13", "--detail", "all")
    return code, report["step_gate"]


def _gate_text(capsys: pytest.CaptureFixture[str], host: Path) -> str:
    _code, out, err = run_split(capsys, "spec-check", str(host / "spec"), *_flags(host), "--step", "13", "--detail", "all")
    return out + err


def _every_finding(gate: dict[str, Any]) -> list[dict[str, Any]]:
    """Every finding of every bucket of the step gate *gate*."""
    found = [finding for part in ("blocking", "waiting", "own_warnings", "new_upstream_warnings", "upstream_debt", "gate_owned") for finding in gate[part]]
    return found + [finding for group in gate["pending"].values() for finding in group]


def _of_step_13(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [finding for finding in findings if finding.get("owner") == STEP_13]


def _graph_commands(host: Path) -> dict[str, tuple[str, ...]]:
    return {"stale": ("stale",), "node": ("node", "fr-password-reset"), "node of the extension": ("node", TABLE), "status": ("status",)}


MISTAKES: dict[str, tuple[Any, tuple[str, ...]]] = {
    # name: (the edit of the first schema, the words of the cause)
    "a wrong $id": (lambda schema: schema.update({"$id": "vc:ext-01-databse"}), ('has the "$id" "vc:ext-01-databse"', f'its file name gives "$id": "{URI}"')),
    "a dialect that is not 2020-12": (lambda schema: schema.update({"$schema": DRAFT_07}), (DRAFT_07, "draft 2020-12")),
    "a schema the metaschema refuses": (
        lambda schema: schema["properties"]["datastores"].update(type="arrray"), ("is not a valid JSON Schema", "'arrray'", "/properties/datastores/type"),
    ),
}


def test_the_host_with_two_extensions_is_clear_at_step_13_and_its_graph_is_read(capsys: pytest.CaptureFixture[str], host: Path) -> None:
    """The control of every case below: before the mistake nothing of step 13 is said and the graph commands answer."""
    code, gate = _gate(capsys, host)
    assert (code, gate["result"], _of_step_13(_every_finding(gate))) == (0, "clear", [])
    for name, argv in _graph_commands(host).items():
        code, _out, err = run_split(capsys, *argv, *_flags(host))
        assert code == 0, (name, err)
    code, out, _err = run_split(capsys, "node", CACHE, *_flags(host))
    assert code == 0 and TABLE in out  # the cache names the table of the other extension in its plain field `filled_from`


@pytest.mark.parametrize("mistake", sorted(MISTAKES))
def test_a_refused_schema_file_is_the_one_finding_of_step_13_on_that_file(capsys: pytest.CaptureFixture[str], host: Path, mistake: str) -> None:
    change, words = MISTAKES[mistake]
    _edit(host, SCHEMA_PLACE, change)
    code, gate = _gate(capsys, host)
    found = _of_step_13(_every_finding(gate))
    assert (code, gate["result"]) == (1, "blocked")
    assert [(finding["code"], finding.get("file")) for finding in found] == [("E520", SCHEMA_PLACE)], [finding["message"] for finding in found]
    assert found == _of_step_13(gate["blocking"])  # it blocks step 13 as its own
    text = found[0]["message"]
    assert [word for word in words if word not in text] == [], text
    # the words say what follows from it: the data file is not checked, the graph is not built, until it is corrected
    assert DATA_PLACE in text and "is not checked" in text and "the graph of this spec is not built" in text and "corrected" in text, text
    every = [finding["message"] for finding in _every_finding(gate)]
    assert [line for line in every if SECOND_SCHEMA_PLACE in line or "is not a declared kind" in line] == [], every  # the correct schema is not named
    assert [line for line in every if "schema_not_found" in line or "UNRESOLVED_INPUT" in line] == [], every  # the data file is no finding of its own
    assert [finding for finding in _every_finding(gate) if finding.get("file") == DATA_PLACE] == []
    assert [line for line in every if "../" in line] == [], every  # no path climbs out of the spec folder
    assert len(set(every)) == len(every), every  # no line twice
    printed = _gate_text(capsys, host)
    assert len([line for line in printed.splitlines() if "[13 own]" in line]) == 1, printed
    assert "../" not in printed and SECOND_SCHEMA_PLACE not in printed, printed


@pytest.mark.parametrize("mistake", sorted(MISTAKES))
def test_the_graph_commands_refuse_with_the_finding_of_the_refused_schema_file(capsys: pytest.CaptureFixture[str], host: Path, mistake: str) -> None:
    change, words = MISTAKES[mistake]
    _edit(host, SCHEMA_PLACE, change)
    _code, gate = _gate(capsys, host)
    (cause,) = _of_step_13(gate["blocking"])
    for name, argv in _graph_commands(host).items():
        code, out, err = run_split(capsys, *argv, *_flags(host))
        said = out + err
        assert code == 1, (name, said)
        assert cause["message"] in said, (name, said)  # the one finding, word for word
        assert said.count("E520") == 1 and SCHEMA_PLACE in said, (name, said)
        assert SECOND_SCHEMA_PLACE not in said and "is not a declared kind" not in said and "../" not in said, (name, said)
    _edit(host, SCHEMA_PLACE, lambda schema: schema.clear() or schema.update(json.loads((EXTENSION / "spec" / SCHEMA_PLACE).read_text(encoding="utf-8"))))
    for name, argv in _graph_commands(host).items():  # corrected: read again
        code, _out, err = run_split(capsys, *argv, *_flags(host))
        assert code == 0, (name, err)


def test_a_link_to_a_kind_nobody_declares_waits_for_the_refused_schema_and_is_reported_once_it_is_corrected(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    host = _two_extensions(tmp_path / "host", link_kind="tablespace")
    undeclared = "x-link kind 'tablespace' is not a declared kind"

    _edit(host, SCHEMA_PLACE, MISTAKES["a wrong $id"][0])  # beside a refused schema: the one finding is the refused schema
    _code, gate = _gate(capsys, host)
    found = _of_step_13(_every_finding(gate))
    assert [(finding["code"], finding.get("file")) for finding in found] == [("E520", SCHEMA_PLACE)], [finding["message"] for finding in found]
    assert undeclared not in found[0]["message"]
    code, out, err = run_split(capsys, "stale", *_flags(host))
    assert code == 1 and found[0]["message"] in out + err and undeclared not in out + err

    _edit(host, SCHEMA_PLACE, lambda schema: schema.update({"$id": URI}))  # alone: the link to the unknown kind is said, in the schema it is in
    code, gate = _gate(capsys, host)
    found = _of_step_13(gate["blocking"])
    assert code == 1 and len(found) == 1, [finding["message"] for finding in found]
    assert undeclared in found[0]["message"] and SECOND_SCHEMA_PLACE in found[0]["message"] and SCHEMA_PLACE not in found[0]["message"]
    code, out, err = run_split(capsys, "stale", *_flags(host))
    assert code == 1 and undeclared in out + err and SECOND_SCHEMA_PLACE in out + err


def test_two_refused_schema_files_are_one_finding_each(capsys: pytest.CaptureFixture[str], host: Path) -> None:
    _edit(host, SCHEMA_PLACE, MISTAKES["a wrong $id"][0])
    _edit(host, SECOND_SCHEMA_PLACE, lambda schema: schema.update({"$schema": DRAFT_07}))
    _code, gate = _gate(capsys, host)
    found = _of_step_13(_every_finding(gate))
    assert sorted(((finding["code"], finding.get("file")) for finding in found), key=str) == [("E520", SCHEMA_PLACE), ("E520", SECOND_SCHEMA_PLACE)]
    assert SECOND_DATA_PLACE in next(finding["message"] for finding in found if finding["file"] == SECOND_SCHEMA_PLACE)
    code, out, err = run_split(capsys, "stale", *_flags(host))
    assert code == 1 and (out + err).count("E520") == 1 and SCHEMA_PLACE in out + err  # the first of them, by file name


# --- C3 (i): the refusal of a data file is one finding -------------------------------------------------------------------


def test_a_data_file_with_the_schema_of_another_extension_is_one_finding(capsys: pytest.CaptureFixture[str], host: Path) -> None:
    _edit(host, DATA_PLACE, lambda data: data.update({"$schema": "vc:ext-01-other"}))
    code, gate = _gate(capsys, host)
    found = _of_step_13(_every_finding(gate))
    assert code == 1 and len(found) == 1, [finding["message"] for finding in found]
    text = found[0]["message"]
    assert "schema_uri_mismatch" in text and DATA_PLACE in text and '"vc:ext-01-other"' in text and f'"$schema": "{URI}"' in text
    assert "UNRESOLVED_INPUT" not in text and "../" not in text
    _code, report = _report(capsys, host)  # the whole check says it once too
    assert len([finding for finding in report["errors"] if "schema_uri_mismatch" in finding["message"]]) == 1
    said = validate_dir(str(ROOT), str(host / "spec"), project_canon_dir=str(host / "spec" / "canon"), git_root=str(host), spec_root=str(host / "spec"))
    assert len([error for error in said if "schema_uri_mismatch" in error.message]) == 1  # and so does validate-all


# --- C3 (ii): a file of the folder that no entry declares is one finding -------------------------------------------------

STRAY_DATA_FILES: dict[str, dict[str, Any]] = {
    "with no $schema": {"note": "kept for later"},
    "with a $schema no schema has": {"$schema": "vc:whatever", "note": "kept for later"},
    "with the $schema of a declared extension": {"$schema": URI, "note": "kept for later"},
    "with the $schema its name gives": {"$schema": "vc:ext-09-orphan", "note": "kept for later"},
}


@pytest.mark.parametrize("case", sorted(STRAY_DATA_FILES))
def test_a_file_no_entry_declares_is_one_finding_with_the_two_ways_out(capsys: pytest.CaptureFixture[str], host: Path, case: str) -> None:
    _write(host, STRAY_DATA, STRAY_DATA_FILES[case])
    _write(host, STRAY_SCHEMA, {"$id": "vc:ext-09-orphan", "type": "object"})
    code, gate = _gate(capsys, host)
    found = _of_step_13(_every_finding(gate))
    assert code == 1
    assert sorted(((finding["code"], finding.get("file")) for finding in found), key=str) == [("E520", STRAY_DATA), ("E520", STRAY_SCHEMA)], [finding["message"] for finding in found]
    for finding in found:
        text = finding["message"]
        assert f"{finding['file']}: {NOT_DECLARED}" in text, text
        ways = text.split(NOT_DECLARED, 1)[1]
        assert re.search(r"\bdeclare\b", ways) and "ext-09-orphan" in ways and re.search(r"\bdelete the file\b", ways), text  # declare it, or delete the file
        assert "missing_schema_uri" not in text and "schema_uri_mismatch" not in text and "../" not in text, text
    _code, report = _report(capsys, host)  # nothing else is said of a file no entry declares, by any check
    about = [finding["message"] for finding in report["errors"] if "ext_09_orphan" in finding["message"] or "ext_09_orphan" in (finding.get("file") or "")]
    assert len(about) == 2 and all(NOT_DECLARED in text for text in about), about


def test_a_stray_file_that_is_not_named_for_an_extension_is_told_the_naming_and_the_ways_out(capsys: pytest.CaptureFixture[str], host: Path) -> None:
    _write(host, "extensions/notes.json", {"note": "kept for later"})
    _code, gate = _gate(capsys, host)
    (finding,) = _of_step_13(_every_finding(gate))
    text = finding["message"]
    assert f"extensions/notes.json: {NOT_DECLARED}" in text and "ext_NN_<topic>.json" in text and "delete the file" in text, text
    assert "missing_schema_uri" not in text
