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
from ._extension import DATA_PLACE, PARKED_TABLE, SCHEMA_PLACE, SECOND_DATA_PLACE, STEP_13, TABLE, TABLES_POINTER, add_second, datastores, edit, extension_host, graph_of, lines, refusal, second_schema, spec_of, table, tables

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


_RELIES_ON = {"properties": {"relies_on": {"type": "array", "items": {"$ref": "vc:core:atoms#kebabId"}, "x-link": {"kinds": ["third-party"], "required": False}}}}
"""A link field of the table item, declared in a schema that a keyword applies in place."""

_PLACED: dict[str, dict[str, Any]] = {
    "anyOf": {"anyOf": [_RELIES_ON]},
    "dependentSchemas": {"dependentSchemas": {"table_id": _RELIES_ON}},
    "then": {"if": {"required": ["table_id"]}, "then": _RELIES_ON},
    "else": {"if": {"required": ["no_such_field"]}, "else": _RELIES_ON},
    "not": {"not": _RELIES_ON},
    "if": {"if": _RELIES_ON},
}
"""The keywords added to the table item, by the keyword that holds the link."""


@pytest.mark.parametrize("keyword", ["anyOf", "dependentSchemas", "then", "else"])
def test_a_link_under_a_keyword_that_describes_the_item_is_read_by_the_graph(host: Path, keyword: str) -> None:
    """RR1 #4: one list of the keywords serves the lint and the graph.  Round 5 (RR3 #1): the list is that of the keywords
    whose schema the item satisfies whenever it applies (2020-12 §10.2.1, §10.2.2.2, §10.2.2.3); ``not`` and ``if`` are
    not among them (``test_a_link_or_the_items_under_not_or_if_are_refused_with_one_line_naming_the_keyword``)."""

    def change(schema: dict[str, Any]) -> None:
        tables(schema)["items"].update(_PLACED[keyword])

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


def _items_under(keyword: str) -> Change:
    """Probes ``pn_if`` and ``pn_not`` (RR3 #1): the items of the tables array moved under *keyword* beside the ``x-node``."""
    def change(schema: dict[str, Any]) -> None:
        array = tables(schema)
        array[keyword] = {"items": array.pop("items")}

    return change


def _new_findings(base: Path, host: Path) -> set[tuple[str, str | None]]:
    errors_base, _ = run_spec_check_json(str(ROOT), str(spec_of(base)))
    errors_host, _ = run_spec_check_json(str(ROOT), str(spec_of(host)))
    return {(error.code, error.file) for error in errors_host} - {(error.code, error.file) for error in errors_base}


_DATA_EDITS: dict[str, Callable[[dict[str, Any]], None]] = {
    "none": lambda document: None,
    "pif1, derives_from as a string": lambda document: table(document).__setitem__("derives_from", "fr-password-reset"),
    "pif2, table_id 7": lambda document: table(document).__setitem__("table_id", 7),
    "pif3, no table_id": lambda document: table(document).pop("table_id"),
}


@pytest.mark.parametrize("keyword", ["if", "not"])
@pytest.mark.parametrize("data_edit", sorted(_DATA_EDITS))
def test_items_standing_only_under_not_or_if_are_refused_with_one_line_on_the_schema_file(tmp_path: Path, keyword: str, data_edit: str) -> None:
    """RR3 #1 (P0, round-4 regression), the lead's ruling from 2020-12: ``if`` does not affect validation (§10.2.2.1) and a
    value valid against ``not`` is invalid against its schema (§10.2.1.4), so neither describes the item.  Before: under
    ``if`` the tables were nodes and their data was never checked (pif1 to pif3 silent); under ``not`` the data file got
    a dump of the whole array.  Now: one E520 on the schema file, one line, naming the keyword; whatever the data holds."""
    base = extension_host(tmp_path / "base")
    host = extension_host(tmp_path / "host")
    edit(host, SCHEMA_PLACE, _items_under(keyword))
    edit(host, DATA_PLACE, _DATA_EDITS[data_edit])
    error = refusal(host)
    # the refusal of the lint: one E520 of step 13 whose lines each name the schema file at fault (its shape for every ANNOT line)
    assert (error.code, error.owner) == ("E520", STEP_13)
    (line,) = lines(error)
    assert line.startswith(f"ANNOT-03 {SCHEMA_PLACE} {TABLES_POINTER}: ") and f'only under "{keyword}" at {TABLES_POINTER}/{keyword}' in line, line
    # the lead's ruling (a): under "not", data whose items meet the moved item schema break the schema as written
    # (§10.2.1.4), and the data file keeps its own finding, as under every ANNOT refusal (data validation still runs)
    data_breaks_the_schema = keyword == "not" and data_edit == "none"
    assert _new_findings(base, host) == {("E520", error.file), *((("E520", DATA_PLACE),) if data_breaks_the_schema else ())}


@pytest.mark.parametrize("keyword", ["not", "if"])
def test_a_link_standing_only_under_not_or_if_is_refused_with_one_line_naming_the_keyword(host: Path, keyword: str) -> None:
    """RR3 #1: before, round 2 read a link under ``not`` as a link of the node (the p46n case); the ruling reverses it.  No
    silent drop: one line on the schema file that names the keyword and the way out."""
    edit(host, SCHEMA_PLACE, lambda schema: tables(schema)["items"].update(_PLACED[keyword]))
    error = refusal(host)
    assert (error.code, error.owner) == ("E520", STEP_13)
    assert lines(error) == [
        f"ANNOT-05 {SCHEMA_PLACE} {TABLES_POINTER}/items/{keyword}/properties/relies_on: x-link 'relies_on' stands only under "
        f'"{keyword}" at {TABLES_POINTER}/items/{keyword}, which describes no item; move it to the item, or to "then"/"else"'
    ]


# --- DEVSPEC-365: a definition shared by many paths is walked once per place -------------------------------------------

def _diamonds(count: int, end: dict[str, Any] | None = None) -> Change:
    """A chain of *count* diamonds below the table item: ``d_i`` reaches ``d_(i+1)`` through two ``$ref``s, ``d_count`` is *end*."""
    def change(schema: dict[str, Any]) -> None:
        defs = schema.setdefault("$defs", {})
        for index in range(count):
            defs[f"d{index}"] = {"allOf": [{"$ref": f"#/$defs/d{index + 1}"}, {"$ref": f"#/$defs/d{index + 1}"}]}
        defs[f"d{count}"] = end if end is not None else {}
        tables(schema)["items"]["allOf"].append({"$ref": "#/$defs/d0"})

    return change


def _visits(host: Path, monkeypatch: pytest.MonkeyPatch) -> int:
    """How many schema objects the walk of the kinds (``HostWalk``) enters to read the kinds of *host*."""
    from specdev_tools.registry import annotation_scan

    count = 0
    inner = annotation_scan.HostWalk._visit_inner

    def counted(self: Any, *args: Any) -> None:
        nonlocal count
        count += 1
        inner(self, *args)

    with monkeypatch.context() as patch:
        patch.setattr(annotation_scan.HostWalk, "_visit_inner", counted)
        load_kind_registry(str(ROOT), str(spec_of(host)))
    return count


def test_a_chain_of_diamonds_is_walked_in_time_linear_in_its_length(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """DEVSPEC-365: the walk guarded each path, so each diamond doubled the work (fix-a: 1.17 s at 16, a hang near 30).
    Each (schema, place) is walked once: eight more diamonds add a few visits each, not 2^16 - 2^8."""
    short = extension_host(tmp_path / "short")
    edit(short, SCHEMA_PLACE, _diamonds(8))
    long = extension_host(tmp_path / "long")
    edit(long, SCHEMA_PLACE, _diamonds(16))
    assert _visits(long, monkeypatch) - _visits(short, monkeypatch) <= 8 * 8


def test_thirty_diamonds_end_well_under_a_second(host: Path) -> None:
    """DEVSPEC-365, the ticket's size: before, spec-check in effect hung."""
    import time

    edit(host, SCHEMA_PLACE, _diamonds(30))
    started = time.perf_counter()
    graph = graph_of(host)
    assert time.perf_counter() - started < 1.0 and TABLE in graph.by_id


def test_a_link_reached_through_a_shared_definition_by_two_paths_is_one_link_of_the_node(host: Path) -> None:
    """DEVSPEC-365: walking each (schema, place) once keeps what the walk gives: the link the end of the diamonds declares
    is one link of the table, read from the data as before, and the nodes are those of the example."""
    before = {node.id for node in graph_of(host).nodes}
    edit(host, SCHEMA_PLACE, _diamonds(3, _RELIES_ON))
    edit(host, DATA_PLACE, lambda document: table(document).__setitem__("relies_on", ["tp-does-not-exist"]))
    registry = load_kind_registry(str(ROOT), str(spec_of(host)))
    (table_kind,) = [decl for decl in host_kinds(registry) if decl.kind == "table"]
    assert [link.field for link in table_kind.links].count("relies_on") == 1
    graph = graph_of(host)
    assert {node.id for node in graph.nodes} == before
    assert ("relies_on", "tp-does-not-exist") in [(link.field, link.target) for link in graph.by_id[TABLE].links]


def _integrity_lookups(host: Path, monkeypatch: pytest.MonkeyPatch) -> int:
    """How many ``$ref``s the canonical-integrity check reads (``RefReader.target``) on *host*."""
    from specdev_tools.canonical.integrity import validate_canonical_integrity
    from specdev_tools.core.host_schemas import RefReader

    count = 0
    target = RefReader.target

    def counted(self: Any, *args: Any, **kwargs: Any) -> Any:
        nonlocal count
        count += 1
        return target(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(RefReader, "target", counted)
        validate_canonical_integrity(str(ROOT), str(spec_of(host)))
    return count


def test_the_canonical_integrity_check_reads_a_chain_of_diamonds_in_time_linear_in_its_length(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """DEVSPEC-365, the other walk of spec-check: integrity's walk of the schema of each value took each path of the
    diamonds (7.1 s of spec-check's 8.8 s at 14).  It reads the schemas through the one walk (``SchemaReader.in_place``)."""
    short = extension_host(tmp_path / "short")
    edit(short, SCHEMA_PLACE, _diamonds(8))
    long = extension_host(tmp_path / "long")
    edit(long, SCHEMA_PLACE, _diamonds(16))
    per_value = 8 * 2  # eight more diamonds, two $refs each, read once for each value of a table
    values = 200  # far above the values of the example's tables
    assert _integrity_lookups(long, monkeypatch) - _integrity_lookups(short, monkeypatch) <= per_value * values


# --- round 6 (RR4 #2, #3, #5, #6): the lint reads what the walk of the kinds reaches, from the top of each schema -----------

def _tables_in_defs(holder_tables: Any) -> Change:
    """The tables array (with its ``x-node``) moved to ``$defs.tables``; the datastore item's ``tables`` becomes *holder_tables*, which may refer to it."""
    def change(schema: dict[str, Any]) -> None:
        schema.setdefault("$defs", {})["tables"] = tables(schema)
        _holder(schema)["tables"] = holder_tables

    return change


def _pdef_if_bad(schema: dict[str, Any]) -> None:
    """RR4 #2 ``pdef_if_bad``: the datastore item reaches ``$defs.tables`` only under ``if``."""
    _tables_in_defs(True)(schema)
    datastores(schema)["items"]["if"] = {"properties": {"tables": {"$ref": "#/$defs/tables"}}}


def _plinkdef(schema: dict[str, Any]) -> None:
    """RR4 #3 ``plinkdef``: the table item's ``verified_by`` is a ``$ref`` to a definition that carries the ``x-link``."""
    fields = tables(schema)["items"]["properties"]
    schema.setdefault("$defs", {})["vb"] = fields["verified_by"]
    fields["verified_by"] = {"$ref": "#/$defs/vb"}


def _plinkdef_if(schema: dict[str, Any]) -> None:
    """RR4 #3 ``plinkdef_if``: the same definition, named only from a ``verified_by`` under ``if``."""
    item = tables(schema)["items"]
    schema.setdefault("$defs", {})["vb"] = item["properties"].pop("verified_by")
    item["if"] = {"properties": {"verified_by": {"$ref": "#/$defs/vb"}}}


def _pnode_if(schema: dict[str, Any]) -> None:
    """RR4 #6 ``pnode_if``: the tables ``x-node`` moved into ``tables.if``; the items stay beside it."""
    array = tables(schema)
    array["if"] = {"x-node": array.pop("x-node")}


def test_an_x_link_on_a_definition_a_link_field_refers_to_is_read_as_the_inline_link(tmp_path: Path) -> None:
    """RR4 #3, the lead's ruling from 2020-12 §8.2.3.1: before, ``ANNOT-05 ... /$defs/vb: x-link field None is not a verb``.
    The definition is in place of the field ``verified_by``, so its ``x-link`` is that field's: the same findings and links."""
    inline = extension_host(tmp_path / "inline")
    referred = extension_host(tmp_path / "referred")
    edit(referred, SCHEMA_PLACE, _plinkdef)
    found = _spec_check(referred)
    assert not [entry for entry in found if entry[0] == "E520"], found
    assert found == _spec_check(inline)
    links = {node_id: graph_of(inline).by_id[node_id].links for node_id in (TABLE, PARKED_TABLE)}
    assert {node_id: graph_of(referred).by_id[node_id].links for node_id in (TABLE, PARKED_TABLE)} == links


_UNREACHED: dict[str, tuple[Change, str, str]] = {  # (the edit, the start of its one line, a data file that breaks the edited schema)
    "pdef_if_bad: an x-node in $defs reached only under if": (
        _pdef_if_bad, "ANNOT-03 " + SCHEMA_PLACE + " /$defs/tables: x-node 'table' stands only under \"if\" at /properties/datastores/items/if", ""),
    "pdef_none: an x-node in $defs no schema refers to": (
        _tables_in_defs({"type": "array"}), "ANNOT-03 " + SCHEMA_PLACE + " /$defs/tables: x-node 'table' is reached from no item", ""),
    "plinkdef_if: a link definition named only under if": (
        _plinkdef_if, "ANNOT-05 " + SCHEMA_PLACE + " /$defs/vb: x-link 'verified_by' stands only under \"if\" at " + TABLES_POINTER + "/items/if", DATA_PLACE),
    "pnode_if: an x-node standing under if inline": (
        _pnode_if, "ANNOT-03 " + SCHEMA_PLACE + " " + TABLES_POINTER + "/if: x-node 'table' stands only under \"if\" at " + TABLES_POINTER + "/if", ""),
}


@pytest.mark.parametrize("case", sorted(_UNREACHED))
def test_an_annotation_the_walk_of_the_kinds_never_reaches_is_one_line_and_no_knock_on(tmp_path: Path, case: str) -> None:
    """RR4 #2 and #6, the lead's ruling: the lint finds what is reached as the walk of the kinds does (from the top of each
    schema, through ``$ref`` and ``DESCRIBING``), so an annotation it never reaches is refused with ONE line on the schema
    file naming the cause, and nothing else: before, ``pdef_if_bad`` gave E700, E740 and two E752 and no line naming
    ``if``; ``pdef_none`` was silent; ``pnode_if`` gave two ANNOT-05 lines naming the wrong cause; ``plinkdef_if`` said
    "x-link None"."""
    change, start, data_breaks = _UNREACHED[case]
    base = extension_host(tmp_path / "base")
    host = extension_host(tmp_path / "host")
    edit(host, SCHEMA_PLACE, change)
    error = refusal(host)
    (line,) = lines(error)
    assert line.startswith(start) and "None" not in line, line
    # plinkdef_if: the table item keeps additionalProperties false, so the data's verified_by breaks the schema as
    # written; its data file keeps that finding of its own (the lead's ruling (a) of round 5)
    assert _new_findings(base, host) == {("E520", error.file), *((("E520", data_breaks),) if data_breaks else ())}


def _property_diamonds(count: int) -> Change:
    """RR4 #5: ``d_i`` reaches ``d_(i+1)`` as two properties ``a`` and ``b``; ``d_count`` is empty, so nothing is below."""
    def change(schema: dict[str, Any]) -> None:
        defs = schema.setdefault("$defs", {})
        for index in range(count):
            defs[f"d{index}"] = {"type": "object", "properties": {"a": {"$ref": f"#/$defs/d{index + 1}"}, "b": {"$ref": f"#/$defs/d{index + 1}"}}}
        defs[f"d{count}"] = {}
        tables(schema)["items"]["properties"]["shape"] = {"$ref": "#/$defs/d0"}

    return change


def test_a_chain_of_property_diamonds_with_no_annotation_below_is_not_walked_once_per_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """RR4 #5 (DEVSPEC-365): a schema that can reach no ``x-node`` and no ``x-link`` adds nothing, so the walk of the
    kinds does not enter it once per path (the reviewer: 1,048,689 visits at 18, 9.6 s at 20)."""
    short = extension_host(tmp_path / "short")
    edit(short, SCHEMA_PLACE, _property_diamonds(10))
    long = extension_host(tmp_path / "long")
    edit(long, SCHEMA_PLACE, _property_diamonds(20))
    assert _visits(long, monkeypatch) - _visits(short, monkeypatch) <= 10 * 8


# --- round 6, the lead's check: "reached from no item" is computed across the folder ------------------------------------

_CACHE = {"cache_id": "cache-reset-attempts", "name": "Reset attempts", "derives_from": ["identity-service"]}


def test_an_x_node_in_one_file_reached_only_from_another_file_is_accepted_and_built_where_the_other_s_data_holds_it(host: Path) -> None:
    """A ``$ref`` may name another document (2020-12 §8.2.3.1): ext_01 holds the cache array with its ``x-node`` in
    ``$defs``, which no property of ext_01 reaches; ext_02's ``caches`` refers to it.  A right pair: no ANNOT line, and
    the caches are nodes of ext_02's data file."""
    second = second_schema()
    array = second["properties"]["caches"]
    edit(host, SCHEMA_PLACE, lambda schema: schema.setdefault("$defs", {}).__setitem__("caches", array))
    second["properties"]["caches"] = {"$ref": "vc:ext-01-database#/$defs/caches"}
    add_second(host, second, _CACHE)
    graph = graph_of(host)
    assert (graph.by_id["cache-reset-attempts"].kind, graph.by_id["cache-reset-attempts"].file) == ("cache", SECOND_DATA_PLACE)
    assert [(link.field, link.target) for link in graph.by_id["cache-reset-attempts"].links] == [("derives_from", "identity-service")]


def test_an_x_link_in_one_file_reached_only_from_another_file_is_the_link_of_the_item_that_refers_to_it(host: Path) -> None:
    """The same for an ``x-link``: ext_01's ``$defs.relies`` carries it, only ext_02's cache item refers to it."""
    edit(host, SCHEMA_PLACE, lambda schema: schema.setdefault("$defs", {}).__setitem__("relies", _RELIES_ON["properties"]["relies_on"]))
    add_second(host, second_schema(relies_on={"$ref": "vc:ext-01-database#/$defs/relies"}), {**_CACHE, "relies_on": ["tp-does-not-exist"]})
    graph = graph_of(host)
    assert ("relies_on", "tp-does-not-exist") in [(link.field, link.target) for link in graph.by_id["cache-reset-attempts"].links]
