"""The kinds of an extension schema read wherever JSON Schema 2020-12 puts them (round 2 of the review, RR1).

The closing bar: the tool accepts a right extension, so the items of its kinds are nodes, and refuses a wrong one with
one finding on the schema file.  Each case below reaches the annotated array of the example (the tables, nested in the
datastore item) another way the validator reads:

- RR1 #1: an ``x-node`` beside a ``$ref`` to its array (2020-12 §10.2: ``$ref`` applies in place, so the ``items`` of
  the referenced schema are the items of this array);
- RR1 #3: a ``$ref`` into a location that is no subschema keyword (``#/x-defs/...``): the validator resolves any JSON
  pointer (§8.2.3.1), so the readers do too, and a loop through such a place is refused as any loop is;
- DEVSPEC-360: an ``x-node`` beside ``allOf: [{"$ref": <its array>}]`` (§10.2.1.1: ``allOf`` applies in place, as does
  ``anyOf`` or ``oneOf`` of one branch, which an instance meets only by meeting that branch), so the ``items`` it reaches
  are the items of this array, for the lint (ANNOT-03) as for the walk of the kinds and the graph.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import pytest

from specdev_tools.graph.host_kinds import host_kinds, load_kind_registry
from specdev_tools.validation.spec_check import run_spec_check_json

from ..trace._lock_support import ROOT
from ._extension import DATA_PLACE, PARKED_TABLE, SCHEMA_PLACE, STEP_13, TABLE, datastores, edit, extension_host, graph_of, refusal, spec_of, table, tables

Change = Callable[[dict[str, Any]], None]


@pytest.fixture
def host(tmp_path: Path) -> Path:
    return extension_host(tmp_path / "host")


def _holder(schema: dict[str, Any]) -> dict[str, Any]:
    """The properties of the datastore item, where ``tables`` is declared."""
    return datastores(schema)["items"]["properties"]


def _x_node_beside_a_ref(schema: dict[str, Any]) -> None:
    array = dict(tables(schema))
    x_node = array.pop("x-node")
    schema.setdefault("$defs", {})["tableArray"] = array
    _holder(schema)["tables"] = {"x-node": x_node, "$ref": "#/$defs/tableArray"}


def _x_node_beside_one_branch_to_its_array(keyword: str) -> Change:
    """DEVSPEC-360: the array as the one branch of *keyword* beside the ``x-node``: ``{"x-node": ..., keyword: [{"$ref": ...}]}``."""
    def change(schema: dict[str, Any]) -> None:
        array = dict(tables(schema))
        x_node = array.pop("x-node")
        schema.setdefault("$defs", {})["tableArray"] = array
        _holder(schema)["tables"] = {"x-node": x_node, keyword: [{"$ref": "#/$defs/tableArray"}]}

    return change


def _in_an_unknown_keyword(schema: dict[str, Any]) -> None:
    schema["x-defs"] = {"tables": tables(schema)}
    _holder(schema)["tables"] = {"$ref": "#/x-defs/tables"}


def _x_node_beside_a_ref_into_an_unknown_keyword(schema: dict[str, Any]) -> None:
    array = dict(tables(schema))
    x_node = array.pop("x-node")
    schema["x-defs"] = {"tableArray": array}
    _holder(schema)["tables"] = {"x-node": x_node, "$ref": "#/x-defs/tableArray"}


READINGS: dict[str, Change] = {
    "an x-node beside a $ref to its array (RR1 #1)": _x_node_beside_a_ref,
    "a $ref into a keyword JSON Schema does not know (RR1 #3)": _in_an_unknown_keyword,
    "both at once": _x_node_beside_a_ref_into_an_unknown_keyword,
    "an x-node beside allOf of a $ref to its array (DEVSPEC-360)": _x_node_beside_one_branch_to_its_array("allOf"),
    "an x-node beside anyOf of one branch, a $ref to its array (DEVSPEC-360)": _x_node_beside_one_branch_to_its_array("anyOf"),
    "an x-node beside oneOf of one branch, a $ref to its array (DEVSPEC-360)": _x_node_beside_one_branch_to_its_array("oneOf"),
}


@pytest.mark.parametrize("case", sorted(READINGS))
def test_the_tables_stay_nodes_with_their_links_however_the_array_is_reached(host: Path, case: str) -> None:
    before = graph_of(host)
    edit(host, SCHEMA_PLACE, READINGS[case])
    graph = graph_of(host)
    for node_id in (TABLE, PARKED_TABLE):
        assert node_id in graph.by_id, case
        assert [(link.field, link.target) for link in graph.by_id[node_id].links] == [(link.field, link.target) for link in before.by_id[node_id].links]


def test_a_loop_through_a_keyword_json_schema_does_not_know_is_refused_on_the_schema_file(host: Path) -> None:
    """RR1 #3: before, accepted, and validating the data file ended in RecursionError."""
    def change(schema: dict[str, Any]) -> None:
        schema["x-defs"] = {"n": {"allOf": [{"$ref": "#/x-defs/n"}]}}
        tables(schema)["items"]["allOf"].append({"$ref": "#/x-defs/n"})

    edit(host, SCHEMA_PLACE, change)
    error = refusal(host)
    assert (error.code, error.owner, error.file) == ("E520", STEP_13, SCHEMA_PLACE)
    assert 'has the definition "#/x-defs/n", which refers to itself through allOf' in error.message, error.message


@pytest.mark.parametrize("keyword", ["anyOf", "dependentSchemas", "not"])
def test_a_link_under_any_keyword_that_applies_in_place_is_read_by_the_graph(host: Path, keyword: str) -> None:
    """RR1 #4: the lint gave such a link the kind as its holder, so it was accepted, and the graph read only six of the
    keywords: under ``dependentSchemas`` or ``not`` the link was dropped.  One list of the keywords serves both."""
    declared = {"properties": {"relies_on": {"type": "array", "items": {"$ref": "vc:core:atoms#kebabId"}, "x-link": {"kinds": ["third-party"], "required": False}}}}
    placed = {"anyOf": [declared], "dependentSchemas": {"table_id": declared}, "not": declared}[keyword]

    def change(schema: dict[str, Any]) -> None:
        tables(schema)["items"][keyword] = placed

    edit(host, SCHEMA_PLACE, change)
    edit(host, DATA_PLACE, lambda document: table(document).__setitem__("relies_on", ["tp-does-not-exist"]))
    assert ("relies_on", "tp-does-not-exist") in [(link.field, link.target) for link in graph_of(host).by_id[TABLE].links]


def _spec_check(host: Path) -> list[tuple[str, str | None, str | None, str | None]]:
    errors, _context = run_spec_check_json(str(ROOT), str(spec_of(host)))
    return sorted((error.code, error.file, error.node_id, error.target) for error in errors)


@pytest.mark.parametrize("keyword", ["allOf", "anyOf", "oneOf"])
def test_spec_check_reads_the_array_beside_one_branch_as_it_reads_it_beside_a_bare_ref(tmp_path: Path, keyword: str) -> None:
    """DEVSPEC-360: before, the branch form was refused with ANNOT-03 ("node 'table' has no items schema") while the bare
    ``$ref`` form was accepted; the two are one schema to a 2020-12 validator, so spec-check finds the same in both."""
    bare = extension_host(tmp_path / "bare")
    edit(bare, SCHEMA_PLACE, _x_node_beside_a_ref)
    branch = extension_host(tmp_path / "branch")
    edit(branch, SCHEMA_PLACE, _x_node_beside_one_branch_to_its_array(keyword))
    found = _spec_check(branch)
    assert not [entry for entry in found if entry[1] == SCHEMA_PLACE], found
    assert found == _spec_check(bare)


def test_an_all_of_whose_branches_disagree_on_items_applies_both_to_each_item(host: Path) -> None:
    """DEVSPEC-360, two ``items`` schemas: §10.2.1.1 applies every branch of ``allOf`` and §10.3.1.2 applies ``items`` to
    each element, so both apply to each table.  The item is all of them: a property the second declares is a property of
    the node (a link it declares is a link of the kind), and where they disagree on a value the validator refuses the
    data item that breaks either, as one finding on the data file."""
    link = {"type": "array", "items": {"$ref": "vc:core:atoms#kebabId"}, "x-link": {"kinds": ["third-party"], "required": False}}

    def change(schema: dict[str, Any]) -> None:
        _x_node_beside_one_branch_to_its_array("allOf")(schema)
        _holder(schema)["tables"]["allOf"].append({"items": {"properties": {"name": {"type": "string", "maxLength": 3}, "relies_on": link}}})

    edit(host, SCHEMA_PLACE, change)
    registry = load_kind_registry(str(ROOT), str(spec_of(host)))
    (table_kind,) = [decl for decl in host_kinds(registry) if decl.kind == "table"]
    assert "relies_on" in [declared.field for declared in table_kind.links]
    refused = [(error.code, error.file) for error in run_spec_check_json(str(ROOT), str(spec_of(host)))[0] if "is too long" in error.message]
    assert refused and {file for _code, file in refused} == {DATA_PLACE}, refused
