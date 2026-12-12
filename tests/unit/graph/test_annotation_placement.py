"""Where an ``x-link`` or an ``x-node`` may stand: the placement matrix (round 7, the lead's ruling; RR5 #1 to #4 and #8).

The ruling, from JSON Schema 2020-12: a field is its property schema plus everything that applies to it in place,
``$ref`` (§8.2.3.1) and the keywords that describe the value (``allOf``, ``anyOf``, ``oneOf``, ``then``, ``else``,
``dependentSchemas``; §10.2.1, §10.2.2), to any depth and across files.  Its name carries through all of them and resets
at ``items``, ``additionalProperties`` and the top of a file, which describe another instance (§10.3.1.2, §10.3.2.3).
So an annotation anywhere in that closure is the field's, read as the inline form is; a collection is the same.  ``if``
does not affect validation (§10.2.2.1) and ``not`` describes what the value is not (§10.2.1.4): neither describes it.

Each cell is one of two results, written here from the ruling before the run:
- accepted: ``spec-check`` finds what it finds on the inline control, and ``node show`` of the table is byte-equal;
- refused: exactly one ANNOT line (quoted), and no other finding than the one E520 that lists it.

The rows move the ``x-link`` of the table's ``verified_by`` (or ``derives_from``, a verb that carries built), or the
``x-node`` of the ``tables`` array, to one placement each.  Under ``not`` the moved schema also says ``type: string``,
which no value of the field meets, so the data stays valid against it (§10.2.1.4) and only the placement is at fault.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from specdev_tools.validation.spec_check import run_spec_check_json

from ..trace._lock_support import ROOT
from ._extension import (
    SCHEMA_PLACE, SECOND_DATA_PLACE, SECOND_SCHEMA_PLACE, TABLE, TABLES_POINTER, add_second, edit, extension_host, lines,
    refusal, second_data, second_schema, spec_of, tables,
)
from ._synth import run_cli

FIELD = TABLES_POINTER + "/items/properties/verified_by"
BUILT_FIELD = TABLES_POINTER + "/items/properties/derives_from"
SECOND = "vc:ext-02-cache"
_CACHE = {"cache_id": "cache-a", "name": "A", "derives_from": ["identity-service"]}

Schema = dict[str, Any]
Row = tuple[Callable[[Path], None], str | None, str]
"""(the edit of a host, the one ANNOT line it is refused with or ``None`` when it is accepted, the control it is read against)."""


def _schema(change: Callable[[Schema], None]) -> Callable[[Path], None]:
    return lambda host: edit(host, SCHEMA_PLACE, change)


def _field(schema: Schema, name: str = "verified_by") -> Schema:
    return tables(schema)["items"]["properties"][name]


def _defs(schema: Schema) -> Schema:
    return schema.setdefault("$defs", {})


def _link_moved(where: Callable[[Schema, Schema, Any], None], name: str = "verified_by") -> Callable[[Path], None]:
    """The ``x-link`` of the field *name* taken off it and put where *where* (field, schema, x-link) says."""
    def change(schema: Schema) -> None:
        field = _field(schema, name)
        where(field, schema, field.pop("x-link"))

    return _schema(change)


def _field_replaced(make: Callable[[Schema, Schema], Schema]) -> Callable[[Path], None]:
    """The field ``verified_by`` replaced by what *make* (the field as it was, the schema) returns."""
    def change(schema: Schema) -> None:
        fields = tables(schema)["items"]["properties"]
        fields["verified_by"] = make(fields["verified_by"], schema)

    return _schema(change)


def _in_def(name: str, value: Schema, schema: Schema) -> str:
    _defs(schema)[name] = value
    return f"#/$defs/{name}"


def _type_in_def(field: Schema, schema: Schema) -> Schema:
    """pvbsplit2: the type of the field in a definition, the ``x-link`` beside the ``$ref`` to it."""
    shape = {key: value for key, value in field.items() if key not in ("x-link", "description")}
    return {"$ref": _in_def("ids", shape, schema), "x-link": field["x-link"], "description": field["description"]}


def _two_hops(field: Schema, schema: Schema) -> Schema:
    _in_def("b", field, schema)
    _in_def("a", {"$ref": "#/$defs/b"}, schema)
    return {"$ref": "#/$defs/a"}


def _other_file(name: str, value: Schema) -> Callable[[Path], None]:
    """ext-02-cache (with its one cache) holds *value* as ``$defs.<name>``."""
    def write(host: Path) -> None:
        second = second_schema()
        second["$defs"] = {name: value}
        add_second(host, second, _CACHE)

    return write


def _link_in_other_file(host: Path) -> None:
    field: dict[str, Schema] = {}
    edit(host, SCHEMA_PLACE, lambda schema: field.update(vb=tables(schema)["items"]["properties"].pop("verified_by")))
    _other_file("vb", field["vb"])(host)
    edit(host, SCHEMA_PLACE, lambda schema: tables(schema)["items"]["properties"].__setitem__("verified_by", {"$ref": f"{SECOND}#/$defs/vb"}))


def _two_links(schema: Schema) -> None:
    """ptwolinks: the item keeps its ``verified_by``, and ``then`` declares the field again with an ``x-link`` of its own."""
    item = tables(schema)["items"]
    item["if"] = {"required": ["table_id"]}
    item["then"] = {"properties": {"verified_by": {"type": "array", "items": {"$ref": "vc:core:atoms#kebabId"}, "x-link": {"kinds": ["job"], "required": True}}}}


_UNDER_LINK = 'x-link \'{name}\' stands only under "{keyword}" at {pointer}, which describes no item; move it to the item, or to "then"/"else"'
_ON_MEMBERS = "x-link stands on the \"{keyword}\" of the field '{name}', which describes each member, not the field: move it up to the field '{name}'"

LINK_ROWS: dict[str, Row] = {
    "inline": (lambda host: None, None, "plain"),
    "$ref def": (_field_replaced(lambda field, schema: {"$ref": _in_def("vb", field, schema)}), None, "plain"),
    "type split, the x-link in the def (pvbsplit)": (
        _link_moved(lambda field, schema, link: field.__setitem__("$ref", _in_def("vbx", {"x-link": link}, schema))), None, "plain"),
    "type split, the type in the def (pvbsplit2)": (_field_replaced(_type_in_def), None, "plain"),
    "allOf/0 (plinkallof)": (_field_replaced(lambda field, schema: {"allOf": [field]}), None, "plain"),
    "allOf to $ref (plinkallofref)": (
        _field_replaced(lambda field, schema: {"description": field["description"], "allOf": [{"$ref": _in_def("vb", field, schema)}]}), None, "plain"),
    "anyOf": (_field_replaced(lambda field, schema: {"anyOf": [field]}), None, "plain"),
    "oneOf": (_field_replaced(lambda field, schema: {"oneOf": [field]}), None, "plain"),
    "then (plinkthen)": (_link_moved(lambda field, schema, link: field.update({"if": {"type": "array"}, "then": {"x-link": link}})), None, "plain"),
    "then, a verb that carries built (plinkthen_b)": (
        _link_moved(lambda field, schema, link: field.update({"if": {"type": "array"}, "then": {"x-link": link}}), "derives_from"), None, "plain"),
    "else": (_link_moved(lambda field, schema, link: field.update({"if": {"type": "string"}, "else": {"x-link": link}})), None, "plain"),
    "dependentSchemas": (_link_moved(lambda field, schema, link: field.__setitem__("dependentSchemas", {"table_id": {"x-link": link}})), None, "plain"),
    "a 2-hop chain": (_field_replaced(_two_hops), None, "plain"),
    "cross-file": (_link_in_other_file, None, "second"),
    "items (plinkitems)": (
        _link_moved(lambda field, schema, link: field["items"].__setitem__("x-link", link)),
        f"ANNOT-05 {SCHEMA_PLACE} {FIELD}/items: " + _ON_MEMBERS.format(keyword="items", name="verified_by"), "plain"),
    "items, a verb that carries built": (
        _link_moved(lambda field, schema, link: field["items"].__setitem__("x-link", link), "derives_from"),
        f"ANNOT-05 {SCHEMA_PLACE} {BUILT_FIELD}/items: " + _ON_MEMBERS.format(keyword="items", name="derives_from"), "plain"),
    "additionalProperties": (
        _link_moved(lambda field, schema, link: field.__setitem__("additionalProperties", {"x-link": link})),
        f"ANNOT-05 {SCHEMA_PLACE} {FIELD}/additionalProperties: " + _ON_MEMBERS.format(keyword="additionalProperties", name="verified_by"), "plain"),
    "if": (
        _link_moved(lambda field, schema, link: field.__setitem__("if", {"x-link": link})),
        f"ANNOT-05 {SCHEMA_PLACE} {FIELD}/if: " + _UNDER_LINK.format(name="verified_by", keyword="if", pointer=f"{FIELD}/if"), "plain"),
    "not": (
        _link_moved(lambda field, schema, link: field.__setitem__("not", {"type": "string", "x-link": link})),
        f"ANNOT-05 {SCHEMA_PLACE} {FIELD}/not: " + _UNDER_LINK.format(name="verified_by", keyword="not", pointer=f"{FIELD}/not"), "plain"),
    "a duplicate declaration (ptwolinks)": (
        _schema(_two_links),
        f"ANNOT-05 {SCHEMA_PLACE}: the field 'verified_by' of the item of 'table' has more than one x-link, at {FIELD} and "
        f"{TABLES_POINTER}/items/then/properties/verified_by; a field has one: keep one and remove the other", "plain"),
}


# --- the x-node column: the tables array of the datastore item ------------------------------------------------------------

def _holder(schema: Schema) -> Schema:
    return schema["properties"]["datastores"]["items"]["properties"]


def _node_moved(where: Callable[[Schema, Schema, Any], None]) -> Callable[[Path], None]:
    """The ``x-node`` of the tables array taken off it and put where *where* (array, schema, x-node) says."""
    def change(schema: Schema) -> None:
        array = tables(schema)
        where(array, schema, array.pop("x-node"))

    return _schema(change)


def _array_replaced(make: Callable[[Schema, Schema], Schema]) -> Callable[[Path], None]:
    def change(schema: Schema) -> None:
        _holder(schema)["tables"] = make(tables(schema), schema)

    return _schema(change)


def _items_in_def(array: Schema, schema: Schema) -> Schema:
    """The items of the array in a definition, the ``x-node`` beside the ``$ref`` to it."""
    shape = {key: value for key, value in array.items() if key not in ("x-node", "description")}
    return {"x-node": array["x-node"], "description": array["description"], "$ref": _in_def("tableArray", shape, schema)}


def _items_through_all_of_beside_if(array: Schema, schema: Schema) -> Schema:
    """pnode_if_allof (RR5 #4): the ``x-node`` under ``if``, the items reached through ``allOf`` beside it."""
    rest = {key: value for key, value in array.items() if key not in ("x-node", "items")}
    return {**rest, "if": {"x-node": array["x-node"]}, "allOf": [{"items": array["items"]}]}


def _array_in_other_file(host: Path) -> None:
    array: dict[str, Schema] = {}
    edit(host, SCHEMA_PLACE, lambda schema: array.update(tables=tables(schema)))
    _other_file("tables", array["tables"])(host)
    edit(host, SCHEMA_PLACE, lambda schema: _holder(schema).__setitem__("tables", {"$ref": f"{SECOND}#/$defs/tables"}))


_MAP_ITEM: Schema = {
    "type": "object", "required": ["name"],
    "properties": {
        "name": {"type": "string"}, "lifecycle": {"$ref": "vc:core:graph#lifecycle"},
        "derives_from": {"type": "array", "items": {"$ref": "vc:core:atoms#kebabId"}, "x-link": {"kinds": ["component"], "required": True, "built": True}},
    },
}
_MAP_NODE = {"kind": "cache", "role": "context", "contract": ["name"], "map_keyed": True}


def _map_keyed_second(x_node_on_values: bool) -> Callable[[Path], None]:
    """ext-02-cache with its caches a map keyed by id (RR5 ``m_ctrl``); with *x_node_on_values* the ``x-node`` stands on
    ``additionalProperties`` (each cache), not on the map."""
    def write(host: Path) -> None:
        item = json.loads(json.dumps(_MAP_ITEM))
        caches: Schema = {"type": "object", "additionalProperties": item}
        (item if x_node_on_values else caches)["x-node"] = dict(_MAP_NODE)
        second = {"$schema": "https://json-schema.org/draft/2020-12/schema", "$id": SECOND, "type": "object",
                  "allOf": [{"$ref": "vc:core:step-base"}], "properties": {"caches": caches}}
        data = second_data()
        data["caches"] = {"cache-a": {"name": "A", "derives_from": ["identity-service"]}}
        (spec_of(host) / SECOND_SCHEMA_PLACE).write_text(json.dumps(second, indent=2) + "\n", encoding="utf-8")
        (spec_of(host) / SECOND_DATA_PLACE).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    return write


def _copied_x_node(schema: Schema) -> None:
    array = tables(schema)
    array["allOf"] = [{"x-node": dict(array["x-node"])}]


_UNDER_NODE = 'x-node \'table\' stands only under "{keyword}" at {pointer}, which describes no item; move it out of it, or to "then"/"else"'

NODE_ROWS: dict[str, Row] = {
    "inline": (lambda host: None, None, "plain"),
    "$ref def": (_array_replaced(lambda array, schema: {"$ref": _in_def("tables", array, schema)}), None, "plain"),
    "type split, the x-node in the def": (
        _node_moved(lambda array, schema, node: array.__setitem__("$ref", _in_def("tn", {"x-node": node}, schema))), None, "plain"),
    "type split, the items in the def": (_array_replaced(_items_in_def), None, "plain"),
    "allOf/0": (_array_replaced(lambda array, schema: {"allOf": [array]}), None, "plain"),
    "allOf to $ref": (_array_replaced(lambda array, schema: {"description": array["description"], "allOf": [{"$ref": _in_def("tables", array, schema)}]}), None, "plain"),
    "anyOf": (_array_replaced(lambda array, schema: {"anyOf": [array]}), None, "plain"),
    "oneOf": (_array_replaced(lambda array, schema: {"oneOf": [array]}), None, "plain"),
    "then": (_node_moved(lambda array, schema, node: array.update({"if": {"type": "array"}, "then": {"x-node": node}})), None, "plain"),
    "else": (_node_moved(lambda array, schema, node: array.update({"if": {"type": "string"}, "else": {"x-node": node}})), None, "plain"),
    "dependentSchemas": (_node_moved(lambda array, schema, node: array.__setitem__("dependentSchemas", {"x": {"x-node": node}})), None, "plain"),
    "a 2-hop chain": (_array_replaced(_two_hops), None, "plain"),
    "cross-file": (_array_in_other_file, None, "second"),
    "items": (
        _node_moved(lambda array, schema, node: array["items"].__setitem__("x-node", node)),
        f"ANNOT-03 {SCHEMA_PLACE} {TABLES_POINTER}/items: node 'table' has no items schema", "plain"),
    "additionalProperties (a map keyed by id)": (
        _map_keyed_second(True),
        f"ANNOT-03 {SECOND_SCHEMA_PLACE} /properties/caches/additionalProperties: map_keyed node 'cache' needs additionalProperties "
        "as an object schema holding the item schema", "map"),
    "if (pnode_if)": (
        _node_moved(lambda array, schema, node: array.__setitem__("if", {"x-node": node})),
        f"ANNOT-03 {SCHEMA_PLACE} {TABLES_POINTER}/if: " + _UNDER_NODE.format(keyword="if", pointer=f"{TABLES_POINTER}/if"), "plain"),
    "if, the items through allOf beside it (pnode_if_allof)": (
        _array_replaced(_items_through_all_of_beside_if),
        f"ANNOT-03 {SCHEMA_PLACE} {TABLES_POINTER}/if: " + _UNDER_NODE.format(keyword="if", pointer=f"{TABLES_POINTER}/if"), "plain"),
    "not": (
        _node_moved(lambda array, schema, node: array.__setitem__("not", {"type": "string", "x-node": node})),
        f"ANNOT-03 {SCHEMA_PLACE} {TABLES_POINTER}/not: " + _UNDER_NODE.format(keyword="not", pointer=f"{TABLES_POINTER}/not"), "plain"),
    "a duplicate declaration": (
        _schema(_copied_x_node),
        f"ANNOT-03 {SCHEMA_PLACE}: one collection has more than one x-node, at {TABLES_POINTER} and {TABLES_POINTER}/allOf/0; "
        "a collection has one: keep one and remove the other", "plain"),
}


# --- the item: its properties wherever it applies them in place (the lead's sweep of round 7) -----------------------------

_ITEM_PLACES: dict[str, Callable[[Schema], Schema]] = {
    "then": lambda moved: {"if": {"required": ["table_id"]}, "then": {"properties": moved}},
    "anyOf": lambda moved: {"anyOf": [{"properties": moved}]},
    "dependentSchemas": lambda moved: {"dependentSchemas": {"description": {"properties": moved}}},
}


def _property_moved(name: str, keyword: str) -> Callable[[Path], None]:
    """The property *name* of the table item declared only under *keyword* of the item.

    ``additionalProperties: false`` sees only the ``properties`` beside it (2020-12 §10.3.2.3), so it would refuse the
    moved property in the data; ``unevaluatedProperties: false`` sees what the item applies in place (§11.3), so it
    takes its place and the data stays valid: only where the property is declared differs from the control.
    """
    def change(schema: Schema) -> None:
        item = tables(schema)["items"]
        del item["additionalProperties"]
        item["unevaluatedProperties"] = False
        item.update(_ITEM_PLACES[keyword]({name: item["properties"].pop(name)}))

    return _schema(change)


ITEM_ROWS: dict[str, Row] = {
    f"{what} only under {keyword}": (_property_moved(name, keyword), None, "plain")
    for what, name in (("the id", "table_id"), ("lifecycle (ANNOT-08)", "lifecycle"), ("a contract field", "name"))
    for keyword in _ITEM_PLACES
}
"""Each accepted, by the ruling: an item is its schema plus what it applies in place, so a property declared there is a
property of the item, for the id (ANNOT-03), ``lifecycle`` (ANNOT-08) and the contract (step 13's line) alike."""


# --- the controls and the two results -------------------------------------------------------------------------------------

_CONTROLS: dict[str, Callable[[Path], None]] = {
    "plain": lambda host: None,
    "second": lambda host: add_second(host, second_schema(), _CACHE),
    "map": _map_keyed_second(False),
}


def _findings(host: Path) -> list[tuple[str, str | None, str | None, str | None]]:
    errors, _context = run_spec_check_json(str(ROOT), str(spec_of(host)))
    return sorted((error.code, error.file, error.node_id, error.target) for error in errors)


def _show(host: Path) -> tuple[int, str]:
    return run_cli("node", "show", TABLE, "--repo-root", str(ROOT), "--spec-root", str(spec_of(host)))


@pytest.fixture(scope="module")
def controls(tmp_path_factory: pytest.TempPathFactory) -> dict[str, tuple[list[Any], tuple[int, str]]]:
    """What ``spec-check`` finds and what ``node show`` prints on each control, read once."""
    read: dict[str, tuple[list[Any], tuple[int, str]]] = {}
    for name, make in _CONTROLS.items():
        host = extension_host(tmp_path_factory.mktemp(f"control_{name}") / "host")
        make(host)
        read[name] = (_findings(host), _show(host))
    assert read["plain"][1][0] == 0 and not [found for found in read["plain"][0] if found[0] == "E520"], read["plain"]
    return read


def _cell(tmp_path: Path, controls: dict[str, tuple[list[Any], tuple[int, str]]], row: Row) -> None:
    apply, line, control = row
    host = extension_host(tmp_path / "host")
    _CONTROLS[control](host)
    apply(host)
    found = _findings(host)
    if line is None:
        assert found == controls[control][0]
        assert _show(host) == controls[control][1]
        return
    error = refusal(host)
    assert lines(error) == [line]
    assert sorted(set(found) - set(controls[control][0])) == [("E520", error.file, None, None)], found


@pytest.mark.parametrize("row", sorted(LINK_ROWS))
def test_an_x_link_is_the_field_s_wherever_the_field_applies_it_in_place_and_one_line_elsewhere(tmp_path: Path, controls: Any, row: str) -> None:
    """The ``x-link`` column.  Before (RR5): pvbsplit refused with "must be an array" (#1); plinkthen gave "on no property"
    and "x-link field None" (#2), plinkthen_b a third, empty-verb built line, plinkitems three lines; plinkallof and
    plinkallofref were refused as "on no property" (#3); ptwolinks was accepted, its ``then`` declaration read in silence (#8)."""
    _cell(tmp_path, controls, LINK_ROWS[row])


@pytest.mark.parametrize("row", sorted(NODE_ROWS))
def test_an_x_node_is_the_collection_s_wherever_the_collection_applies_it_in_place_and_one_line_elsewhere(tmp_path: Path, controls: Any, row: str) -> None:
    """The ``x-node`` column.  Before (RR5 #4): pnode_if_allof gave the ``if`` line and two ANNOT-05 knock-ons; an
    ``x-node`` in ``then`` or in a definition, with the items beside it on the array, read no items."""
    _cell(tmp_path, controls, NODE_ROWS[row])


@pytest.mark.parametrize("row", sorted(ITEM_ROWS))
def test_a_property_of_the_item_is_the_item_s_wherever_the_item_applies_it_in_place(tmp_path: Path, controls: Any, row: str) -> None:
    """The item column.  Before: the id, ``lifecycle`` and the contract fields were read through ``allOf`` alone, so a
    property declared under ``then``, ``anyOf`` or ``dependentSchemas`` was "no id property", an ANNOT-08 or "no property
    of its item"."""
    _cell(tmp_path, controls, ITEM_ROWS[row])
