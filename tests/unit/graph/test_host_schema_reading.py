"""The kinds of an extension schema read wherever JSON Schema 2020-12 puts them (round 2 of the review, RR1).

The closing bar: the tool accepts a right extension, so the items of its kinds are nodes, and refuses a wrong one with
one finding on the schema file.  Each case below reaches the annotated array of the example (the tables, nested in the
datastore item) another way the validator reads:

- RR1 #1: an ``x-node`` beside a ``$ref`` to its array (2020-12 §10.2: ``$ref`` applies in place, so the ``items`` of
  the referenced schema are the items of this array);
- RR1 #3: a ``$ref`` into a location that is no subschema keyword (``#/x-defs/...``): the validator resolves any JSON
  pointer (§8.2.3.1), so the readers do too, and a loop through such a place is refused as any loop is.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import pytest

from ._extension import DATA_PLACE, PARKED_TABLE, SCHEMA_PLACE, STEP_13, TABLE, datastores, edit, extension_host, graph_of, refusal, table, tables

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
