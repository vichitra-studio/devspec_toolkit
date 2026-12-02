"""An extension schema whose references cannot be followed is one refusal of the schema file (DEVSPEC-338, DEVSPEC-339).

The host is ``tests/fixtures/extension_example`` over the worked example, committed (``_extension_life.example_host``).

- DEVSPEC-338: a definition that refers to itself through ``allOf`` alone (once, or twice in the one ``allOf``).  Before,
  one such ``$ref`` ended ``spec-check`` with a ``RecursionError`` and two made every graph command run without end.
  The commands run in a process of their own, bounded to 60 s, so that a hang fails the test instead of the suite.
- DEVSPEC-339: a ``$ref`` that resolves to nothing, whether or not an item of the data file reaches it.

Either is the one finding of step 13 on the schema file, and a refusal like the others: the data file is not checked,
and ``stale``, ``node`` and ``status`` answer with that finding.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from integration._extension_life import edit, example_host, specdev
from unit.graph._extension import DATA_PLACE, SCHEMA_PLACE, SECOND_DATA_PLACE, SECOND_SCHEMA_PLACE, STEP_13, TABLES_POINTER, tables
from unit.trace._lock_support import ROOT

NAMED = "#/$defs/named"
LIMIT = 60
"""Seconds a command may take; each takes about one."""
GRAPH_COMMANDS: dict[str, tuple[str, ...]] = {"stale": ("stale",), "node": ("node", "fr-password-reset"), "status": ("status",)}


@pytest.fixture(scope="module")
def committed(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return example_host(tmp_path_factory.mktemp("example"))


@pytest.fixture
def host(committed: Path, tmp_path: Path) -> Path:
    import shutil

    return Path(shutil.copytree(committed, tmp_path / "host", symlinks=True))


def _schema(host: Path) -> Path:
    return host / "spec" / SCHEMA_PLACE


def _item(schema: dict[str, Any]) -> dict[str, Any]:
    return tables(schema)["items"]


def _bounded(host: Path, *argv: str) -> tuple[int, str]:
    """``specdev <argv>`` with the three root flags, in a process of its own that may take ``LIMIT`` seconds: (exit code, what it printed)."""
    flags = ["--repo-root", str(ROOT), "--spec-root", str(host / "spec"), "--git-root", str(host)]
    run = [sys.executable, "-c", "import sys; from specdev_tools.cli import main; sys.exit(main())", *argv, *flags]
    try:
        done = subprocess.run(run, cwd=host, capture_output=True, text=True, timeout=LIMIT, check=False)
    except subprocess.TimeoutExpired:
        pytest.fail(f"specdev {' '.join(argv)} did not end within {LIMIT} s")
    return done.returncode, done.stdout + done.stderr


def _step_13_findings(gate: dict[str, Any]) -> list[dict[str, Any]]:
    """Every finding of step 13 in every bucket of the step gate *gate*."""
    parts = ("blocking", "waiting", "own_warnings", "new_upstream_warnings", "upstream_debt", "gate_owned")
    every = [finding for part in parts for finding in gate[part]] + [finding for group in gate["pending"].values() for finding in group]
    return [finding for finding in every if finding.get("owner") == STEP_13]


def _named_in_itself(refs: int, keyword: str = "allOf") -> Any:
    """The definition ``named`` holds *refs* ``$ref`` to itself in its *keyword* (a list of schemas); the item of ``tables`` names it."""
    def change(schema: dict[str, Any]) -> None:
        schema["$defs"] = {"named": {"type": "object", "required": ["table_id"], keyword: [{"$ref": NAMED} for _ in range(refs)]}}
        _item(schema)["allOf"].append({"$ref": NAMED})
    return change


# --- DEVSPEC-338 -------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("refs", "keyword"), [(1, "allOf"), (2, "allOf"), (1, "anyOf"), (1, "oneOf")],
                         ids=["one self-reference", "two in the one allOf", "through anyOf", "through oneOf"])
def test_a_definition_that_refers_to_itself_in_place_is_one_finding_and_every_command_ends(host: Path, refs: int, keyword: str) -> None:
    edit(_schema(host), _named_in_itself(refs, keyword))
    code, out = _bounded(host, "spec-check", str(host / "spec"), "--step", "13", "--detail", "all", "--json")
    assert code == 1, out
    gate = json.loads(out)["step_gate"]
    found = _step_13_findings(gate)
    assert [(finding["code"], finding.get("file")) for finding in found] == [("E520", SCHEMA_PLACE)], [finding["message"] for finding in found]
    assert found == [finding for finding in gate["blocking"] if finding.get("owner") == STEP_13]
    text = found[0]["message"]
    assert f'"{NAMED}"' in text and f"refers to itself through {keyword}" in text and "no item can be judged by it" in text, text
    assert DATA_PLACE in text and "is not checked" in text and "the graph of this spec is not built" in text, text
    assert "ecursion" not in out and "Traceback" not in out, out

    for name, argv in GRAPH_COMMANDS.items():
        code, said = _bounded(host, *argv)
        assert code == 1 and text in said and said.count("E520") == 1, (name, said)
        assert "ecursion" not in said and "Traceback" not in said, (name, said)

    code, said = _bounded(host, "validate", str(host / "spec" / DATA_PLACE))
    assert code == 1 and SCHEMA_PLACE in said, said
    assert "ecursion" not in said and "Traceback" not in said, said


def test_a_loop_through_allof_across_two_schema_files_ends_every_command_with_the_refusal(host: Path) -> None:
    """Before: ``spec-check`` and ``status`` ended with RecursionError, and so did ``validate`` of each data file."""
    def first(schema: dict[str, Any]) -> None:
        schema["$defs"] = {"a": {"type": "object", "allOf": [{"$ref": "vc:ext-02-cache#/$defs/b"}]}}
        _item(schema)["allOf"].append({"$ref": "#/$defs/a"})

    edit(_schema(host), first)
    (host / "spec" / SECOND_SCHEMA_PLACE).write_text(json.dumps({
        "$schema": "https://json-schema.org/draft/2020-12/schema", "$id": "vc:ext-02-cache", "type": "object",
        "$defs": {"b": {"type": "object", "allOf": [{"$ref": "vc:ext-01-database#/$defs/a"}]}},
        "properties": {"caches": {"type": "array", "items": {"$ref": "#/$defs/b"}}},
    }), encoding="utf-8")
    (host / "spec" / SECOND_DATA_PLACE).write_text(json.dumps({"$schema": "vc:ext-02-cache", "caches": [{}]}), encoding="utf-8")
    code, out = _bounded(host, "spec-check", str(host / "spec"), "--step", "13", "--detail", "all", "--json")
    assert code == 1 and "ecursion" not in out and "Traceback" not in out, out
    files = {finding.get("file") for finding in _step_13_findings(json.loads(out)["step_gate"]) if "refers to itself" in finding["message"]}
    assert files == {SCHEMA_PLACE, SECOND_SCHEMA_PLACE}, out
    for argv in (*GRAPH_COMMANDS.values(), ("validate", str(host / "spec" / DATA_PLACE)), ("validate", str(host / "spec" / SECOND_DATA_PLACE))):
        code, said = _bounded(host, *argv)
        assert code == 1 and "ecursion" not in said and "Traceback" not in said, (argv, said)


def test_canonical_integrity_in_the_whole_check_does_not_walk_the_refused_schema(host: Path) -> None:
    edit(_schema(host), _named_in_itself(1))
    code, out = _bounded(host, "spec-check", str(host / "spec"), "--json")
    report = json.loads(out)
    assert code == 1 and "ecursion" not in out and "Traceback" not in out, out
    integrity = report["checks"]["canonical-integrity"]
    assert integrity["status"] in ("PASS", "WARN", "FAIL") and "ecursion" not in json.dumps(integrity), integrity  # it ran, and met no cycle


def test_a_tree_recursive_through_items_beside_a_kind_leaves_step_13_clear_and_the_graph_built(host: Path) -> None:
    def change(schema: dict[str, Any]) -> None:
        tree = {"type": "object", "properties": {"label": {"type": "string"}, "children": {"type": "array", "items": {"$ref": "#/$defs/tree"}}}}
        schema["$defs"] = {"tree": tree}
        schema["properties"]["layout"] = {"$ref": "#/$defs/tree"}

    edit(_schema(host), change)
    edit(host / "spec" / DATA_PLACE, lambda data: data.update(layout={"label": "root", "children": [{"label": "leaf", "children": []}]}))
    done = specdev(host, "spec-check", str(host / "spec"), "--step", "13", "--detail", "all", "--json")
    gate = done.json()["step_gate"]
    assert (done.code, gate["result"], _step_13_findings(gate)) == (0, "clear", []), done.text
    assert specdev(host, "node", "tbl-reset-token").code == 0


# --- DEVSPEC-339 -------------------------------------------------------------------------------------------------------

UNRESOLVED: dict[str, tuple[str, tuple[str, ...]]] = {
    "a pointer of the same file": ("#/$defs/missing", ("#/$defs/missing",)),
    "a toolkit URI that does not exist": ("vc:04-fr-list#/properties/functional_requirements", ('"vc:04-fr-list"',)),
    "a core URI with a pointer to nothing": ("vc:core:atoms#/$defs/nothing", ('"vc:core:atoms"', "#/$defs/nothing")),
}
PLACES: dict[str, tuple[Any, str]] = {
    "no item holds it": (lambda schema, ref: _item(schema)["properties"].update(extra={"$ref": ref}), f"{TABLES_POINTER}/items/properties/extra/$ref"),
    "an item holds it": (lambda schema, ref: _item(schema)["properties"]["name"].update({"$ref": ref}), f"{TABLES_POINTER}/items/properties/name/$ref"),
}


@pytest.mark.parametrize("place", sorted(PLACES))
@pytest.mark.parametrize("case", sorted(UNRESOLVED))
def test_a_ref_that_resolves_to_nothing_is_one_finding_on_the_schema_file(host: Path, case: str, place: str) -> None:
    ref, words = UNRESOLVED[case]
    change, pointer = PLACES[place]
    edit(_schema(host), lambda schema: change(schema, ref))
    done = specdev(host, "spec-check", str(host / "spec"), "--step", "13", "--detail", "all", "--json")
    gate = done.json()["step_gate"]
    found = _step_13_findings(gate)
    assert done.code == 1 and [(finding["code"], finding.get("file")) for finding in found] == [("E520", SCHEMA_PLACE)], [f["message"] for f in found]
    text = found[0]["message"]
    assert pointer in text and "resolves to nothing" in text and [word for word in words if word not in text] == [], text
    assert DATA_PLACE in text and "is not checked" in text, text
    every = json.dumps(gate)
    assert "Unresolvable" not in every and "PointerToNowhere" not in every and "NoSuchResource" not in every, every
    assert '"$schema": "https://json-schema.org' not in every and "schema_validation_runtime_error" not in every, every
    assert [finding for finding in found if finding.get("file") == DATA_PLACE] == []  # the data file is not checked
    for name, argv in GRAPH_COMMANDS.items():
        said = specdev(host, *argv)
        assert said.code == 1 and text in said.text and said.text.count("E520") == 1, (name, said.text)


TOOLKIT_POINTERS = ("a toolkit URI that does not exist", "a core URI with a pointer to nothing")


@pytest.mark.parametrize("place", sorted(PLACES))
@pytest.mark.parametrize("case", TOOLKIT_POINTERS)
def test_validate_of_the_data_file_alone_answers_that_its_schema_is_not_loaded_not_the_exception(host: Path, case: str, place: str) -> None:
    """``specdev validate spec/extensions/ext_01_database.json --spec-root spec``, no folder walk: the schema is refused for a ``$ref`` into a
    toolkit schema, so it is not loaded, and the file's own check answers as for any refused schema (``schema_not_found``, naming the
    schema file and spec-check), not with the exception of the validator."""
    ref, _words = UNRESOLVED[case]
    change, _pointer = PLACES[place]
    edit(_schema(host), lambda schema: change(schema, ref))
    said = specdev(host, "validate", str(host / "spec" / DATA_PLACE))
    assert said.code == 1 and said.text.count("E520") == 1, said.text
    assert "schema_not_found uri=vc:ext-01-database" in said.text and f"{SCHEMA_PLACE} in the spec folder" in said.text, said.text
    assert "PointerToNowhere" not in said.text and "schema_reference_resolution_failed" not in said.text and "'$defs'" not in said.text, said.text
