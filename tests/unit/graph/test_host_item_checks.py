"""The checks of the item of an extension kind read the item where the collection has it, through the one reader.

A collection is its property schema plus what applies to it in place (``$ref`` and the DESCRIBING keywords; the lead's
ruling of round 7, JSON Schema 2020-12 §8.2.3.1 and §10.2.1.1), so its item may stand beside the ``x-node``: under
``then``, under ``dependentSchemas``, or in a definition the ``$ref`` beside it names.  Wherever it stands, the contract
of the kind must name properties of the item, and the id property must be required (``host_kinds._item_issues``), as
for the item written inline.  The expected lines are those the inline form gives.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from ._extension import SCHEMA_PLACE, TABLES_POINTER, edit, extension_host, graph_of, lines, refusal, tables

WHERE = f"{SCHEMA_PLACE} {TABLES_POINTER}"
NOPE = (
    f"{WHERE}: the contract of the extension kind 'table' names 'nope', which is no property of its item; an edit of a "
    "node is seen through its contract fields"
)
NOT_REQUIRED = (
    f"{WHERE}: the id property 'table_id' of the extension kind 'table' is not in `required` of its item; an item with no "
    "'table_id' would be no node and no check would say so: add it to `required`"
)


def _items_under_then(schema: dict[str, Any]) -> None:
    field = tables(schema)
    field["then"] = {"items": field.pop("items")}


def _items_under_dependent_schemas(schema: dict[str, Any]) -> None:
    field = tables(schema)
    field["dependentSchemas"] = {"table_id": {"items": field.pop("items")}}


def _items_in_a_def_beside_the_ref(schema: dict[str, Any]) -> None:
    field = tables(schema)
    schema.setdefault("$defs", {})["table_items"] = {"items": field.pop("items")}
    field["$ref"] = "#/$defs/table_items"


PLACES: dict[str, Callable[[dict[str, Any]], None]] = {
    "inline": lambda schema: None,
    "then": _items_under_then,
    "dependentSchemas": _items_under_dependent_schemas,
    "a def beside the $ref": _items_in_a_def_beside_the_ref,
}


def _item_of(schema: dict[str, Any]) -> dict[str, Any]:
    field = tables(schema)
    if "items" in field:
        return field["items"]
    if "then" in field:
        return field["then"]["items"]
    if "dependentSchemas" in field:
        return field["dependentSchemas"]["table_id"]["items"]
    return schema["$defs"]["table_items"]["items"]


def _host(tmp_path: Path, place: str, wrong: Callable[[dict[str, Any]], None] | None) -> Path:
    host = extension_host(tmp_path / "host")

    def change(schema: dict[str, Any]) -> None:
        PLACES[place](schema)
        if wrong is not None:
            wrong(schema)

    edit(host, SCHEMA_PLACE, change)
    return host


@pytest.mark.parametrize("place", sorted(PLACES))
def test_the_item_beside_the_x_node_is_a_right_item(tmp_path: Path, place: str) -> None:
    """The control: each place of the item, with nothing wrong, builds the graph."""
    graph_of(_host(tmp_path, place, None))


@pytest.mark.parametrize("place", sorted(PLACES))
def test_a_contract_entry_that_is_no_property_of_the_item_is_refused_wherever_the_item_stands(tmp_path: Path, place: str) -> None:
    host = _host(tmp_path, place, lambda schema: tables(schema)["x-node"]["contract"].append("nope"))
    assert lines(refusal(host)) == [NOPE]


@pytest.mark.parametrize("place", sorted(PLACES))
def test_an_id_the_item_does_not_require_is_refused_wherever_the_item_stands(tmp_path: Path, place: str) -> None:
    host = _host(tmp_path, place, lambda schema: _item_of(schema)["required"].remove("table_id"))
    assert lines(refusal(host)) == [NOT_REQUIRED]


LINK_IN_CONTRACT = (
    f"{WHERE}: the contract of the extension kind 'table' names the link field 'derives_from'; a link is accepted on its "
    "own and is not part of the text of a node"
)


def _link_of_the_field_in_its_allof(schema: dict[str, Any]) -> None:
    """The ``x-link`` of ``derives_from`` moved into the ``allOf`` of the field: the field's link still (the ruling)."""
    field = _item_of(schema)["properties"]["derives_from"]
    field["allOf"] = [{"x-link": field.pop("x-link")}]


@pytest.mark.parametrize("split", [False, True], ids=["x-link on the field", "x-link in the allOf of the field"])
def test_a_contract_that_names_a_link_field_is_refused_wherever_the_x_link_stands_on_the_field(tmp_path: Path, split: bool) -> None:
    def wrong(schema: dict[str, Any]) -> None:
        tables(schema)["x-node"]["contract"].append("derives_from")
        if split:
            _link_of_the_field_in_its_allof(schema)

    assert lines(refusal(_host(tmp_path, "inline", wrong))) == [LINK_IN_CONTRACT]
