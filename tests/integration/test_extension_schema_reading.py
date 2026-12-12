"""How an extension schema is read: one reading of a ``$ref`` for the check that accepts it and every reader after it.

The review of the extensions work (R1) found the readers of a host schema disagreeing: the acceptance check read a
``$ref`` as the validator does (``referencing``), while the walk of its kinds, the step-13 section check and others
each read it their own way.  So a schema was accepted and its items silently stopped being nodes (R1 #1), and a section
declared through a chain of ``$ref`` was reported missing (R1 #7).  Each test below writes the expectation from JSON
Schema 2020-12 (§8.2.1: a nested ``$id`` sets the base; RFC 6901 §6: a pointer in a fragment is percent-encoded) and
from the closing bar: a right extension is accepted with no finding, a wrong one is refused with one finding on the file
at fault that names the cause.

The host is ``tests/fixtures/extension_example`` over the worked example, committed (``_extension_life.example_host``).
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from collections.abc import Iterator
from typing import Any, Callable

import pytest

from integration._extension_life import ROOT, edit, example_host, read, specdev
from unit.graph._extension import DATA_PLACE, MANIFEST, SCHEMA_PLACE, SECOND_DATA_PLACE, SECOND_SCHEMA_PLACE, STEP_13, TABLES_POINTER, datastores, tables

Change = Callable[[dict[str, Any]], Any]
TABLES = ("tbl-reset-token", "tbl-member-credential")
STEP_GATE_PARTS = ("blocking", "waiting", "own_warnings", "new_upstream_warnings", "upstream_debt", "gate_owned")


@pytest.fixture(scope="module")
def committed(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return example_host(tmp_path_factory.mktemp("example"))


@pytest.fixture
def host(committed: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(committed, tmp_path / "host", symlinks=True))


def _schema(host: Path) -> Path:
    return host / "spec" / SCHEMA_PLACE


def _all_findings(host: Path) -> list[dict[str, Any]]:
    """Every finding of ``spec-check --json`` on *host*, of every check."""
    done = specdev(host, "spec-check", str(host / "spec"), "--json")
    report = done.json()
    assert report is not None, done.text
    return [finding for check in report["checks"].values() for finding in check.get("findings", [])]


def _step_13_findings(host: Path) -> list[dict[str, Any]]:
    """Every finding of step 13 in the step gate of step 13 on *host*."""
    done = specdev(host, "spec-check", str(host / "spec"), "--step", "13", "--detail", "all", "--json")
    gate = done.json()["step_gate"]
    every = [finding for part in STEP_GATE_PARTS for finding in gate[part]] + [finding for group in gate["pending"].values() for finding in group]
    return [finding for finding in every if finding.get("owner") == STEP_13]


def _tables_reached_another_way(how: str) -> Change:
    """The ``tables`` array of the example (it carries the ``x-node`` of kind ``table``, nested in the datastore item) moved into ``$defs`` and reached *how*."""
    def change(schema: dict[str, Any]) -> None:
        holder = datastores(schema)["items"]["properties"]  # the tables are nested in the datastore item
        array = holder["tables"]
        if how == "a percent-encoded pointer":
            schema["$defs"] = {"tbl defs": array}
            holder["tables"] = {"$ref": "#/$defs/tbl%20defs"}
        elif how == "the URI of a nested $id":
            schema["$defs"] = {"t": {**array, "$id": "vc:ext-01-database-tables"}}
            holder["tables"] = {"$ref": "vc:ext-01-database-tables"}
        elif how == "a relative $ref under a nested $id":
            schema["$defs"] = {"wrap": {"$id": "vc:ext-01-database-w", "$defs": {"t": array}, "$ref": "#/$defs/t"}}
            holder["tables"] = {"$ref": "#/$defs/wrap"}
        else:  # a nested $id the walk meets as a property, with no $ref to it
            holder["tables"] = {"$id": "vc:ext-01-database-w", "$defs": {"t": array}, "$ref": "#/$defs/t"}
    return change


READINGS = (
    "a percent-encoded pointer", "the URI of a nested $id", "a relative $ref under a nested $id",
    "a nested $id met as a property",
)


@pytest.mark.parametrize("how", READINGS)
def test_the_items_of_an_accepted_schema_stay_nodes_whichever_way_a_ref_reaches_them(host: Path, how: str) -> None:
    """R1 #1: the schema is accepted, so its tables are nodes; before, they were dropped without a word and the only
    finding (E700 on 14_roadmap.json) sent the author to the wrong file."""
    plain = _all_findings(host)
    edit(_schema(host), _tables_reached_another_way(how))
    assert _all_findings(host) == plain
    for table in TABLES:
        done = specdev(host, "node", table)
        assert done.code == 0 and table in done.text, done.text


def test_a_section_declared_through_a_chain_of_refs_into_another_extension_is_declared(host: Path) -> None:
    """R1 #7: ``required_schema_sections`` names ``sec``, which the schema declares through ``allOf`` into ``ext-03``,
    whose definition reaches it through a ``$ref`` of its own file (read against ``ext-03``, not ``ext-02``)."""
    entry = next(found for found in read(host / "spec" / MANIFEST)["extensions"] if found["extension_id"] == "ext-01-database")
    second = {**entry, "extension_id": "ext-02-cache", "title": "Cache", "required_schema_sections": ["sec"]}
    third = {**entry, "extension_id": "ext-03-x", "title": "Shared parts", "required_schema_sections": ["parts"]}
    edit(host / "spec" / MANIFEST, lambda manifest: manifest["extensions"].extend([second, third]))
    (host / "spec" / SECOND_SCHEMA_PLACE).write_text(json.dumps({
        "$id": "vc:ext-02-cache", "type": "object", "allOf": [{"$ref": "vc:ext-03-x#/$defs/base"}],
    }), encoding="utf-8")
    (host / "spec" / SECOND_DATA_PLACE).write_text(json.dumps({"$schema": "vc:ext-02-cache", "sec": "one"}), encoding="utf-8")
    (host / "spec" / "extensions" / "ext_03_x.schema.json").write_text(json.dumps({
        "$id": "vc:ext-03-x", "type": "object", "properties": {"parts": {"type": "array"}},
        "$defs": {"base": {"allOf": [{"$ref": "#/$defs/more"}]}, "more": {"properties": {"sec": {"type": "string"}}}},
    }), encoding="utf-8")
    (host / "spec" / "extensions" / "ext_03_x.json").write_text(json.dumps({"$schema": "vc:ext-03-x", "parts": []}), encoding="utf-8")
    found = _step_13_findings(host)
    assert [finding["message"] for finding in found if finding["code"] == "E320"] == []
    assert [finding for finding in found if finding.get("file") in (SECOND_DATA_PLACE, "extensions/ext_03_x.json")] == [], found


def test_a_nested_id_that_takes_a_toolkit_uri_is_one_finding_on_its_file_and_no_step_file_is_touched(host: Path) -> None:
    """R1 #2: before, the nested schema took the place of ``vc:core:step-base`` for every step file (40 findings on 19
    files, none on the file at fault)."""
    plain = _all_findings(host)
    edit(_schema(host), lambda schema: schema.update({"$defs": {"base": {"$id": "vc:core:step-base", "type": "object", "required": ["nonexistent_field"]}}}))
    added = [finding for finding in _all_findings(host) if finding not in plain]
    assert "nonexistent_field" not in json.dumps(added), added
    step_13 = _step_13_findings(host)
    assert [(finding["code"], finding.get("file")) for finding in step_13] == [("E520", SCHEMA_PLACE)], step_13
    assert 'has at /$defs/base/$id the "$id" of a toolkit schema ("vc:core:step-base")' in step_13[0]["message"], step_13


def _declare_second(host: Path, schema: dict[str, Any], data: dict[str, Any]) -> None:
    """Declare ``ext-02-cache`` in the manifest with the schema *schema* and the data *data*."""
    entry = next(found for found in read(host / "spec" / MANIFEST)["extensions"] if found["extension_id"] == "ext-01-database")
    edit(host / "spec" / MANIFEST, lambda manifest: manifest["extensions"].append({**entry, "extension_id": "ext-02-cache", "required_schema_sections": ["t", "u", "v"]}))
    (host / "spec" / SECOND_SCHEMA_PLACE).write_text(json.dumps({"$id": "vc:ext-02-cache", **schema}), encoding="utf-8")
    (host / "spec" / SECOND_DATA_PLACE).write_text(json.dumps({"$schema": "vc:ext-02-cache", **data}), encoding="utf-8")


def test_a_schema_that_refers_to_a_refused_schema_is_refused_and_its_data_file_gets_no_raw_line(host: Path) -> None:
    """R1 #6: one finding per file at fault, the cause named; before, the data file of the referring schema also got
    ``schema_reference_resolution_failed Unresolvable`` in raw words."""
    edit(_schema(host), lambda schema: schema.update(minItems="x"))
    _declare_second(host, {"type": "object", "properties": {"t": {"$ref": f"vc:ext-01-database#{TABLES_POINTER}"}}}, {"t": []})
    found = _step_13_findings(host)
    assert sorted((finding["code"], finding.get("file")) for finding in found) == [("E520", SCHEMA_PLACE), ("E520", SECOND_SCHEMA_PLACE)], found
    second = next(finding["message"] for finding in found if finding.get("file") == SECOND_SCHEMA_PLACE)
    assert f"to the schema {SCHEMA_PLACE}, which is refused" in second and "is not checked" in second, second
    assert "Unresolvable" not in json.dumps(found) and "schema_reference_resolution_failed" not in json.dumps(found), found


LOOPS: dict[str, Change] = {
    # R1 #3, #4: before, each was accepted and validating the data file ended in RecursionError
    "through # under a nested $id": lambda schema: (
        schema.update({"$defs": {"n": {"$id": "vc:ext-01-database-n", "allOf": [{"$ref": "#"}]}}}),
        tables(schema)["items"]["allOf"].append({"$ref": "#/$defs/n"}),
    ),
    "through a $dynamicRef": lambda schema: (
        schema.update({"$defs": {"a": {"$dynamicAnchor": "a", "allOf": [{"$dynamicRef": "#a"}]}}}),
        tables(schema)["items"]["allOf"].append({"$ref": "#/$defs/a"}),
    ),
}


@pytest.mark.parametrize("case", sorted(LOOPS))
def test_a_loop_the_checks_did_not_see_is_one_finding_on_the_schema_file(host: Path, case: str) -> None:
    edit(_schema(host), LOOPS[case])
    found = _step_13_findings(host)
    assert [(finding["code"], finding.get("file")) for finding in found] == [("E520", SCHEMA_PLACE)], found
    assert "refers to itself through allOf" in found[0]["message"] and DATA_PLACE in found[0]["message"], found
    assert "ecursion" not in json.dumps(found), found


def test_a_schema_file_too_deep_to_read_is_one_finding_and_no_traceback(host: Path) -> None:
    """R1 #8: ``find_host_schemas`` never raises; before, ``spec-check`` ended in a traceback and printed no JSON."""
    _schema(host).write_text('{"a":' * 100000, encoding="utf-8")
    done = specdev(host, "spec-check", str(host / "spec"), "--step", "13", "--detail", "all", "--json")
    assert done.json() is not None and "Traceback" not in done.text, done.text[-2000:]
    found = _step_13_findings(host)
    assert [(finding["code"], finding.get("file")) for finding in found] == [("E520", SCHEMA_PLACE)], found
    assert "is nested too deep to be read" in found[0]["message"], found


def test_the_findings_of_a_manifest_entry_name_the_manifest_as_the_folder_findings_name_their_files(host: Path) -> None:
    """R1 #13 (DEVSPEC-345): relative to the spec folder, as ``extensions/<file>: ...``; before, the absolute path of the
    manifest stood in front of each, in one gate listing beside folder findings that name their file relative."""
    entry = next(found for found in read(host / "spec" / MANIFEST)["extensions"] if found["extension_id"] == "ext-01-database")
    edit(host / "spec" / MANIFEST, lambda manifest: manifest["extensions"].append({**entry, "extension_id": "ext-02-cache"}))
    found = [finding for finding in _step_13_findings(host) if finding.get("node_id") == "ext-02-cache" and finding["code"] == "E520"]
    assert sorted(finding["message"].split(":", 1)[0] for finding in found) == [MANIFEST, MANIFEST], found
    assert {finding["message"].split(": ", 1)[1].split(":", 1)[0] for finding in found} == {
        "Extension 'ext-02-cache' has no schema", "Extension 'ext-02-cache' has no file",
    }, found
    listing = specdev(host, "spec-check", str(host / "spec"), "--step", "13", "--detail", "all")
    assert f"{MANIFEST}: Extension 'ext-02-cache' has no schema" in listing.said and str(host.resolve()) not in listing.text, listing.text


def test_a_declared_extension_with_no_schema_file_is_one_finding_on_its_entry(host: Path) -> None:
    """One cause, one finding (B_RFIX_B, the migration between its moves 2 and 3): the entry's "has no schema" speaks
    for the data file too; before, the data file also got ``schema_not_found`` in raw words, with its absolute path."""
    _schema(host).unlink()
    found = _step_13_findings(host)
    assert [(finding["code"], finding.get("node_id")) for finding in found if finding["code"].startswith("E")] == [("E520", "ext-01-database")], found
    assert "has no schema: expected extensions/ext_01_database.schema.json" in found[0]["message"], found
    assert "schema_not_found" not in json.dumps(found) and str(host) not in json.dumps(found), found
    alone = specdev(host, "validate", str(host / "spec" / DATA_PLACE))
    assert "schema_not_found" in alone.text, alone.text  # asked about the file alone, its own checks answer as before


# --- RR3 #9 (the lead's ruling): one stated depth, read where the file is read ------------------------------------------

LIMIT = 100
"""The levels of objects and arrays a schema file may go down (the top object is level 1), as the texts state it."""
TOO_DEEP = f"is nested too deep to be read: its objects and arrays go down more than the {LIMIT} levels the toolkit follows"
SHAPES: dict[str, Callable[[Any], Any]] = {
    # how each level nests: a keyword no reader of JSON Schema walks, one every reader walks in place, one the walk of the kinds follows
    "an unknown keyword": lambda inner: {"a": inner},
    "not": lambda inner: {"not": inner},
    "properties": lambda inner: {"type": "object", "properties": {"a": inner}},
}


def _depth(value: Any) -> int:
    """The levels of objects and arrays *value* goes down: 0 for a scalar, 1 for an object or array of scalars."""
    if isinstance(value, dict):
        return 1 + max(map(_depth, value.values()), default=0)
    if isinstance(value, list):
        return 1 + max(map(_depth, value), default=0)
    return 0


def _nested_to(depth: int, shape: str) -> Change:
    """An edit that puts under ``$defs/deep`` a chain of *shape* making the file go down exactly *depth* levels."""
    def change(schema: dict[str, Any]) -> None:
        for deep in ({"type": "string"}, {"not": {"type": "string"}}):  # the second ends one level lower, for a shape of two levels
            schema.setdefault("$defs", {})["deep"] = deep
            while _depth(schema) < depth:
                deep = SHAPES[shape](deep)
                schema["$defs"]["deep"] = deep
            if _depth(schema) == depth:
                return
        raise AssertionError(f"no chain of {shape} makes the file {depth} levels deep")
    return change


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_a_schema_file_at_the_stated_depth_is_read_by_every_command_with_no_finding_on_it(host: Path, shape: str) -> None:
    edit(_schema(host), _nested_to(LIMIT, shape))
    for argv in (("spec-check", str(host / "spec"), "--json"), ("validate-all", str(host / "spec")), ("stale",)):
        done = specdev(host, *argv)
        assert "Traceback" not in done.text and "ecursion" not in done.text, (argv, done.text[-2000:])
    assert [finding for finding in _all_findings(host) if finding.get("file") == SCHEMA_PLACE] == []


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_a_schema_file_one_level_past_the_stated_depth_is_one_finding_on_it(host: Path, shape: str) -> None:
    edit(_schema(host), _nested_to(LIMIT + 1, shape))
    found = _step_13_findings(host)
    assert [(finding["code"], finding.get("file")) for finding in found] == [("E520", SCHEMA_PLACE)], found
    assert TOO_DEEP in found[0]["message"], found


# --- DEVSPEC-355 (the lead's ruling): a stated limit of "$ref" hops in a row ---------------------------------------------

MAX_HOPS = 100
"""The "$ref"s in a row a schema may chain through, as the texts state it."""


def _ref_chain_in_a_file_at_the_depth_limit(hops: int) -> Change:
    """The reviewer's refchain of *hops* ``$ref``s from the table item, ending in a nest of a keyword the walk of the
    kinds follows (``a``, three frames a level) to ``LIMIT`` levels of the file: the worst case of both bounds at once."""
    def change(schema: dict[str, Any]) -> None:
        defs = schema.setdefault("$defs", {})
        for index in range(hops - 1):
            defs[f"d{index}"] = {"allOf": [{"$ref": f"#/$defs/d{index + 1}"}]}
        nest: Any = {"type": "string"}
        while 2 + _depth({"type": "object", "a": nest}) <= LIMIT:  # $defs is level 2 of the file
            last = {"type": "object", "a": nest}
            nest = {"a": nest}
        defs[f"d{hops - 1}"] = last
        tables(schema)["items"].setdefault("allOf", []).append({"$ref": "#/$defs/d0"})
        assert _depth(schema) == LIMIT, _depth(schema)
    return change


def test_a_chain_of_refs_at_the_hop_limit_in_a_file_at_the_depth_limit_is_read_by_every_command(host: Path) -> None:
    edit(_schema(host), _ref_chain_in_a_file_at_the_depth_limit(MAX_HOPS))
    task = next(task["task_id"] for milestone in read(host / "spec" / "14_roadmap.json")["milestones"] for task in milestone["tasks"])
    for argv, roots in (
        (("spec-check", str(host / "spec"), "--json"), "three"), (("validate-all", str(host / "spec")), "three"), (("stale",), "three"),
        (("node", "show", "tbl-reset-token"), "three"), (("trace", task, "--recipe", "16a"), "three"),
        (("json", "schema", f"spec/{DATA_PLACE}", ".datastores[0].tables"), "repo"),
    ):
        done = specdev(host, *argv, roots=roots)
        assert "Traceback" not in done.text and "ecursion" not in done.text, (argv, done.text[-2000:])
    assert [finding for finding in _all_findings(host) if finding.get("file") == SCHEMA_PLACE] == []


def test_a_chain_of_refs_one_hop_past_the_limit_is_one_finding_on_the_schema_file(host: Path) -> None:
    edit(_schema(host), _ref_chain_in_a_file_at_the_depth_limit(MAX_HOPS + 1))
    found = _step_13_findings(host)
    assert [(finding["code"], finding.get("file")) for finding in found] == [("E520", SCHEMA_PLACE)], found
    assert f'has "$ref"s that go through more than {MAX_HOPS} schemas in a row' in found[0]["message"], found


# --- RR3 final #7 (the lead's ruling): a walk may follow more hops than the chain counts; it never crashes -------------

NOT_CHECKED = "the extension schemas of the spec folder (extensions/*.schema.json) were not checked in this call"


RELIES_ON_LINK: dict[str, Any] = {
    "type": "array", "items": {"$ref": "vc:core:atoms#kebabId"}, "x-link": {"kinds": ["third-party"], "required": False},
}
"""An optional link of the table item that the example declares nowhere: a schema reached in place of the item may
declare it, so the walk of the kinds follows the way there (it skips what holds no annotation, DEVSPEC-365)."""


def _ring_entered_twice(levels: int) -> Change:
    """The reviewer's ring1, extended: a ring ``r0..r98`` (each links to the next under *levels* of ``properties``),
    entered from the table item at ``r0`` and from the datastore item through ``p0..p97`` at ``r98``.  The chain counts
    99 hops (a schema already on it ends it); the walk of the kinds goes around it, *levels* deeper a hop.

    ``r0`` is in place of the table item, so it may declare a field of the table: an optional link ``relies_on``
    (``RELIES_ON_LINK``), which the item declares nowhere else (one declaration a field).  Every schema of the ring
    reaches it, so the graph's walk does not skip the ring as one that holds no annotation (DEVSPEC-365), and the file
    is right: a walk with stack enough finds nothing in it.
    """
    def change(schema: dict[str, Any]) -> None:
        item = tables(schema)["items"]
        defs = schema.setdefault("$defs", {})
        for index in range(99):
            link: Any = {"$ref": f"#/$defs/r{(index + 1) % 99}"}
            for level in range(levels):
                link = {"type": "object", "properties": {f"l{level}": link}}
            defs[f"r{index}"] = {"type": "object", "properties": {"n": link, **({"relies_on": RELIES_ON_LINK} if index == 0 else {})}}
        for index in range(98):
            defs[f"p{index}"] = {"allOf": [{"$ref": f"#/$defs/p{index + 1}" if index < 97 else "#/$defs/r98"}]}
        item.setdefault("allOf", []).append({"$ref": "#/$defs/r0"})
        datastores(schema)["items"].setdefault("allOf", []).append({"$ref": "#/$defs/p0"})
    return change


def _said_once(findings: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """The E520 and E521 of *findings* (every check of ``spec-check --json``), each finding once: the step-13 validator and
    the graph give the folder's E520 in the same words, file and owner, and a report says it once."""
    return sorted({(finding["code"], finding["message"][: len(NOT_CHECKED)]) for finding in findings if finding["code"] in ("E520", "E521")})


COMMAND_FRAMES = 990
"""The frames a command has above ``cli.main``: the interpreter's default limit of 1000, less the few of ``python -m``."""


@contextlib.contextmanager
def _a_command_s_stack(frames: int = COMMAND_FRAMES) -> Iterator[None]:
    """The stack of a command, whatever ran before in this process: *frames* frames from here (``COMMAND_FRAMES``).

    Building a ``celpy.Environment`` sets the process's limit to 2500 (``validation/invariants.py`` builds one when it is
    imported), so after any test that imported it the limit is not a command's.  The module is imported first, so the
    limit set here holds for the whole block.
    """
    import specdev_tools.validation.invariants  # noqa: F401  (its import is what changes the limit)

    frame, depth = sys._getframe(), 0
    while frame is not None:
        frame, depth = frame.f_back, depth + 1
    before = sys.getrecursionlimit()
    sys.setrecursionlimit(depth + frames)
    try:
        yield
    finally:
        sys.setrecursionlimit(before)


def test_a_walk_that_needs_more_stack_than_a_command_has_is_one_refusal_never_a_crash(host: Path) -> None:
    """Within both stated bounds, the walk of the kinds of this right file (with 6000 frames: no finding) needs more
    frames than a command has: in process and as a command of its own, ``spec-check`` gives the one E520 of a folder
    not checked, and no RecursionError."""
    edit(_schema(host), _ring_entered_twice(8))  # 8 levels a link: the walk needs over 2000 frames (measured), twice a command's
    with _a_command_s_stack():
        done = specdev(host, "spec-check", str(host / "spec"), "--json")
        findings = _all_findings(host)
    assert "Traceback" not in done.text and "ecursion" not in done.text, done.text[-2000:]
    assert _said_once(findings) == [("E520", NOT_CHECKED)], findings
    with _a_command_s_stack(6000):  # after: a walk that ends is remembered, and the file is right
        assert _said_once(_all_findings(host)) == []
    flags = ["--repo-root", str(ROOT), "--spec-root", str(host / "spec"), "--git-root", str(host)]
    run = subprocess.run(
        [sys.executable, "-m", "specdev_tools.cli", "spec-check", str(host / "spec"), "--json", *flags],
        capture_output=True, text=True, cwd=host, env={**os.environ, "PYTHONPATH": str(ROOT / "tools")}, check=False,
    )
    assert "Traceback" not in run.stdout + run.stderr and "ecursion" not in run.stdout + run.stderr, run.stderr[-2000:]
    report = json.loads(run.stdout)
    found = [finding for check in report["checks"].values() for finding in check.get("findings", [])]
    assert _said_once(found) == [("E520", NOT_CHECKED)], found


def _plain_ref_chain(hops: int) -> Change:
    """The reviewer's ``rc99``: *hops* ``$ref``s in a row from the table item, in a shallow file."""
    def change(schema: dict[str, Any]) -> None:
        defs = schema.setdefault("$defs", {})
        for index in range(hops - 1):
            defs[f"d{index}"] = {"allOf": [{"$ref": f"#/$defs/d{index + 1}"}]}
        defs[f"d{hops - 1}"] = {"type": "object"}
        tables(schema)["items"].setdefault("allOf", []).append({"$ref": "#/$defs/d0"})
    return change


def _ref_chain_to_a_link(hops: int) -> Change:
    """``_plain_ref_chain`` whose last schema declares ``relies_on`` (``RELIES_ON_LINK``) of the table item: the walk of
    the kinds follows all *hops* to it."""
    def change(schema: dict[str, Any]) -> None:
        _plain_ref_chain(hops)(schema)
        schema["$defs"][f"d{hops - 1}"] = {"type": "object", "properties": {"relies_on": RELIES_ON_LINK}}
    return change


def test_the_data_file_of_a_folder_not_checked_in_this_call_is_not_validated_in_it(host: Path) -> None:
    """RR4 #8: with 350 frames, the walk of the kinds of a 100-hop file is not checked in this call, and its data file is
    not validated in it either, as the words say ("in this call its data file ... is not checked"): the one E520 of the
    folder, no E521 RecursionError of the data file, in ``spec-check`` (one line), the step gate and ``validate-all``."""
    edit(_schema(host), _ref_chain_to_a_link(MAX_HOPS))
    with _a_command_s_stack(350):
        findings = _all_findings(host)
        plain = specdev(host, "spec-check", str(host / "spec"))
        gate = _step_13_findings(host)
        alone = specdev(host, "validate-all", str(host / "spec"))
    assert _said_once(findings) == [("E520", NOT_CHECKED)], findings
    assert "E521" not in plain.text and sum(NOT_CHECKED in line for line in plain.text.splitlines()) == 1, plain.text
    assert [(finding["code"], finding["message"][: len(NOT_CHECKED)]) for finding in gate if finding["code"] in ("E520", "E521")] == [("E520", NOT_CHECKED)], gate
    assert "E521" not in alone.text and NOT_CHECKED in alone.text, alone.text  # validate-all, which builds no graph, says it too


DATA_NOT_CHECKED = (
    f"Extension data file {DATA_PLACE} was not checked in this call: checking it against its schema needs more of the "
    "stack than this call has left. Nothing in it was found wrong"
)


def test_a_deeper_call_after_a_plain_one_in_one_process_is_never_an_e521(host: Path) -> None:
    """RR5 #5, the reviewer's one-process sweep: a plain call walks the kinds of the 100-hop file and the walk is
    remembered, so deeper calls build the graph and validate the data file with less stack.  Expected at each budget:
    no E521; the data file, when its validation runs out, is the one E520 that says it was not checked in this call
    (the graph is built, so the folder's words, "the graph of this spec is not built", would be false); some budget
    of the sweep reaches that case; a plain call at the end finds nothing."""
    edit(_schema(host), _plain_ref_chain(MAX_HOPS))
    seen: list[list[tuple[str, str]]] = []
    for frames in (COMMAND_FRAMES, 600, 500, 400, 350, 300, 250, COMMAND_FRAMES):
        with _a_command_s_stack(frames):
            said = sorted({(finding["code"], finding["message"]) for finding in _all_findings(host) if finding["code"] in ("E520", "E521")})
        assert said in ([], [("E520", DATA_NOT_CHECKED)]), (frames, said)
        seen.append(said)
    assert [("E520", DATA_NOT_CHECKED)] in seen, seen
    assert seen[-1] == [], seen  # never remembered: the last call, with a command's stack, validates the file
