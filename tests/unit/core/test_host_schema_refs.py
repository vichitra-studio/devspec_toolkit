"""The references of an extension schema, checked where the schema is found (DEVSPEC-338, DEVSPEC-339).

An extension schema whose definition refers to itself through ``allOf`` (DEVSPEC-338), or whose ``$ref`` resolves to
nothing (DEVSPEC-339), is refused by ``find_host_schemas`` like a schema with a wrong ``$id``: no reader of the
toolkit ever meets it.  A schema recursive through ``properties`` or ``items`` (a tree) is no such schema.

The schema is the one of ``tests/fixtures/extension_example``; each test copies it to a spec folder of its own.  The
toolkit is handed as its documents (``SchemaRegistry.store``), as the step-13 validator and the graph hand it.
"""
from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from specdev_tools.core.host_schemas import find_host_schemas
from specdev_tools.core.registry import get_shared_registry

ROOT = Path(__file__).resolve().parents[3]
EXTENSION_FILES = ROOT / "tests" / "fixtures" / "extension_example" / "spec" / "extensions"
URI = "vc:ext-01-database"
SCHEMA_NAME = "ext_01_database.schema.json"
NAMED = "#/$defs/named"

Change = Callable[[dict[str, Any]], Any]


def _spec(folder: Path, change: Change | None = None) -> Path:
    """A spec folder at *folder* with the example extension's two files, its schema edited by *change*."""
    shutil.copytree(EXTENSION_FILES, folder / "extensions")
    if change is not None:
        path = folder / "extensions" / SCHEMA_NAME
        document = json.loads(path.read_text(encoding="utf-8"))
        change(document)
        path.write_text(json.dumps(document, indent=2), encoding="utf-8")
    return folder


def _found(spec: Path) -> Any:
    return find_host_schemas(str(spec), get_shared_registry(str(ROOT)).store)


def _item(schema: dict[str, Any]) -> dict[str, Any]:
    return schema["properties"]["tables"]["items"]


# --- DEVSPEC-338: a definition that reaches itself through allOf alone -----------------------------------------------


def _named_in_itself(refs: int) -> Change:
    """The definition ``named`` holds *refs* ``$ref`` to itself in its ``allOf``; the item of ``tables`` names it."""
    def change(schema: dict[str, Any]) -> None:
        schema["$defs"] = {"named": {"type": "object", "required": ["table_id"], "allOf": [{"$ref": NAMED} for _ in range(refs)]}}
        _item(schema)["allOf"].append({"$ref": NAMED})
    return change


@pytest.mark.parametrize("refs", [1, 2])
def test_a_definition_that_refers_to_itself_through_allof_is_refused_with_its_name(tmp_path: Path, refs: int) -> None:
    found = _found(_spec(tmp_path / "spec", _named_in_itself(refs)))
    assert found.accepted == {} and list(found.refused) == [SCHEMA_NAME]
    reason = found.refused[SCHEMA_NAME]
    assert f'"{NAMED}"' in reason and "refers to itself through allOf" in reason and "no item can be judged by it" in reason, reason
    assert "Recursion" not in reason and "Traceback" not in reason


IN_PLACE: dict[str, Any] = {
    # keyword: its value when it holds the one $ref to the definition itself (a list, one schema, or a map of schemas)
    "allOf": [{"$ref": NAMED}], "anyOf": [{"$ref": NAMED}], "oneOf": [{"$ref": NAMED}],
    "not": {"$ref": NAMED}, "if": {"$ref": NAMED}, "then": {"$ref": NAMED}, "else": {"$ref": NAMED},
    "dependentSchemas": {"table_id": {"$ref": NAMED}},
}


@pytest.mark.parametrize("keyword", sorted(IN_PLACE))
def test_a_definition_that_refers_to_itself_through_any_applicator_in_place_is_refused_naming_the_keyword(tmp_path: Path, keyword: str) -> None:
    def change(schema: dict[str, Any]) -> None:
        schema["$defs"] = {"named": {"type": "object", keyword: IN_PLACE[keyword]}}
        _item(schema)["allOf"].append({"$ref": NAMED})

    found = _found(_spec(tmp_path / "spec", change))
    assert found.accepted == {} and list(found.refused) == [SCHEMA_NAME]
    reason = found.refused[SCHEMA_NAME]
    assert f'"{NAMED}"' in reason and f"refers to itself through {keyword} (" in reason and "no item can be judged by it" in reason, reason


def test_a_cycle_through_allof_of_two_definitions_names_the_first_definition_it_reaches(tmp_path: Path) -> None:
    def change(schema: dict[str, Any]) -> None:
        schema["$defs"] = {"a": {"allOf": [{"$ref": "#/$defs/b"}]}, "b": {"allOf": [{"$ref": "#/$defs/a"}]}}
        _item(schema)["allOf"].append({"$ref": "#/$defs/a"})

    reason = _found(_spec(tmp_path / "spec", change)).refused[SCHEMA_NAME]
    assert '"#/$defs/a"' in reason and "refers to itself through allOf" in reason, reason


def test_a_definition_nobody_names_that_refers_to_itself_is_refused_too(tmp_path: Path) -> None:
    """The check reads every definition of the file, not only those an item reaches."""
    def change(schema: dict[str, Any]) -> None:
        schema["$defs"] = {"named": {"allOf": [{"$ref": NAMED}]}}

    reason = _found(_spec(tmp_path / "spec", change)).refused[SCHEMA_NAME]
    assert f'"{NAMED}"' in reason and "refers to itself through allOf" in reason, reason


TREES: dict[str, dict[str, Any]] = {
    # a tree of groups: each refers to the tree again below a property or an item, never in place
    "through properties": {"type": "object", "properties": {"label": {"type": "string"}, "parent": {"$ref": "#/$defs/tree"}}},
    "through items": {"type": "object", "properties": {"children": {"type": "array", "items": {"$ref": "#/$defs/tree"}}}},
    "through allOf below items": {"type": "object", "properties": {"children": {"type": "array", "items": {"allOf": [{"$ref": "#/$defs/tree"}]}}}},
}


@pytest.mark.parametrize("case", sorted(TREES))
def test_a_schema_recursive_through_properties_or_items_beside_a_kind_is_accepted(tmp_path: Path, case: str) -> None:
    def change(schema: dict[str, Any]) -> None:
        schema["$defs"] = {"tree": TREES[case]}
        schema["properties"]["layout"] = {"$ref": "#/$defs/tree"}  # beside the kinds datastore and table

    found = _found(_spec(tmp_path / "spec", change))
    assert list(found.accepted) == [URI] and found.refused == {}


# --- DEVSPEC-339: a $ref that resolves to nothing --------------------------------------------------------------------

UNRESOLVED: dict[str, tuple[str, tuple[str, ...]]] = {
    # name: (the $ref, the words of what it does not resolve to)
    "a pointer of the same file": ("#/$defs/missing", ("#/$defs/missing",)),
    "a toolkit URI that does not exist": ("vc:04-fr-list#/properties/functional_requirements", ('"vc:04-fr-list"',)),
    "a core URI with a pointer to nothing": ("vc:core:atoms#/$defs/nothing", ('"vc:core:atoms"', "#/$defs/nothing")),
}
PLACES: dict[str, tuple[Callable[[dict[str, Any], str], Any], str]] = {
    # where the $ref is: (the edit, its JSON pointer in the schema file)
    "a property no item holds": (
        lambda schema, ref: _item(schema)["properties"].update(extra={"$ref": ref}), "/properties/tables/items/properties/extra/$ref",
    ),
    "a property an item holds": (
        lambda schema, ref: _item(schema)["properties"]["name"].update({"$ref": ref}), "/properties/tables/items/properties/name/$ref",
    ),
}


@pytest.mark.parametrize("place", sorted(PLACES))
@pytest.mark.parametrize("case", sorted(UNRESOLVED))
def test_a_ref_that_resolves_to_nothing_is_refused_with_its_place_and_what_it_names(tmp_path: Path, case: str, place: str) -> None:
    ref, words = UNRESOLVED[case]
    edit, pointer = PLACES[place]
    found = _found(_spec(tmp_path / "spec", lambda schema: edit(schema, ref)))
    assert found.accepted == {} and list(found.refused) == [SCHEMA_NAME]
    reason = found.refused[SCHEMA_NAME]
    assert pointer in reason and "resolves to nothing" in reason, reason
    assert [word for word in words if word not in reason] == [], reason
    assert "Unresolvable" not in reason and "PointerToNowhere" not in reason and "NoSuchResource" not in reason, reason
    assert '"properties"' not in reason and len(reason) < 400, reason  # no schema printed


RESOLVING: dict[str, Change] = {
    "the example as it is (vc:core:atoms#kebabId, vc:core:graph#lifecycle, vc:core:step-base)": lambda schema: None,
    "a definition of the same file": lambda schema: (
        schema.update({"$defs": {"label": {"type": "string"}}}), _item(schema)["properties"].update(label={"$ref": "#/$defs/label"}),
    ),
    "the same file by its own URI": lambda schema: _item(schema)["properties"].update(again={"$ref": f"{URI}#/properties/tables/items/properties/name"}),
    "a toolkit schema with a JSON pointer": lambda schema: _item(schema)["properties"].update(when={"$ref": "vc:core:atoms#/$defs/timestamp"}),
}


@pytest.mark.parametrize("case", sorted(RESOLVING))
def test_a_ref_that_resolves_is_not_reported(tmp_path: Path, case: str) -> None:
    found = _found(_spec(tmp_path / "spec", RESOLVING[case]))
    assert list(found.accepted) == [URI] and found.refused == {}


def test_a_ref_to_another_extension_schema_of_the_folder_resolves(tmp_path: Path) -> None:
    spec = _spec(tmp_path / "spec")
    (spec / "extensions" / "ext_02_cache.schema.json").write_text(json.dumps({
        "$id": "vc:ext-02-cache", "type": "object",
        "properties": {"caches": {"type": "array", "items": {"$ref": f"{URI}#/properties/tables/items/properties/columns"}}},
    }), encoding="utf-8")
    found = _found(spec)
    assert sorted(found.accepted) == [URI, "vc:ext-02-cache"] and found.refused == {}


def test_a_ref_into_another_extension_schema_that_has_nothing_there_is_refused(tmp_path: Path) -> None:
    spec = _spec(tmp_path / "spec")
    (spec / "extensions" / "ext_02_cache.schema.json").write_text(json.dumps({
        "$id": "vc:ext-02-cache", "type": "object", "properties": {"caches": {"$ref": f"{URI}#/properties/nothing"}},
    }), encoding="utf-8")
    found = _found(spec)
    assert list(found.accepted) == [URI] and list(found.refused) == ["ext_02_cache.schema.json"]
    assert "/properties/caches/$ref" in found.refused["ext_02_cache.schema.json"] and f'"{URI}"' in found.refused["ext_02_cache.schema.json"]


def test_a_schema_refused_for_taking_a_toolkit_id_does_not_stand_for_that_toolkit_schema(tmp_path: Path) -> None:
    """One mistake, one refusal: the other schema's ``$ref`` to the toolkit schema resolves in the toolkit, not in the refused file."""
    spec = _spec(tmp_path / "spec", lambda schema: schema.update({"$id": "vc:core:atoms"}))
    (spec / "extensions" / "ext_02_cache.schema.json").write_text(json.dumps({
        "$id": "vc:ext-02-cache", "type": "object", "properties": {"cache_id": {"$ref": "vc:core:atoms#kebabId"}},
    }), encoding="utf-8")
    for toolkit in (get_shared_registry(str(ROOT)).store, get_shared_registry(str(ROOT)).map):
        found = find_host_schemas(str(spec), toolkit)
        assert list(found.refused) == [SCHEMA_NAME] and list(found.accepted) == ["vc:ext-02-cache"], found.refused


def test_a_ref_held_as_data_is_not_read_as_a_ref(tmp_path: Path) -> None:
    """``default``, ``examples``, ``const`` and an ``x-`` keyword hold values, not schemas: a ``$ref`` in them is data."""
    def change(schema: dict[str, Any]) -> None:
        _item(schema)["properties"]["name"].update(default={"$ref": "#/nowhere"}, examples=[{"$ref": "vc:nothing"}])
        schema["properties"]["tables"]["x-note"] = {"$ref": "#/nowhere"}

    found = _found(_spec(tmp_path / "spec", change))
    assert list(found.accepted) == [URI] and found.refused == {}


def test_without_the_toolkit_documents_a_ref_to_the_toolkit_is_not_judged_and_a_ref_of_the_file_is(tmp_path: Path) -> None:
    """A caller that hands no toolkit (``()``) or its URIs alone gets no reason it cannot know; a pointer of the file itself is known to every caller."""
    nothing = _spec(tmp_path / "nothing", lambda schema: _item(schema)["properties"].update(extra={"$ref": "vc:core:atoms#/$defs/nothing"}))
    for toolkit in ((), get_shared_registry(str(ROOT)).map):
        assert list(find_host_schemas(str(nothing), toolkit).accepted) == [URI]
    missing = _spec(tmp_path / "missing", lambda schema: _item(schema)["properties"].update(extra={"$ref": "#/$defs/missing"}))
    for toolkit in ((), get_shared_registry(str(ROOT)).map):
        assert list(find_host_schemas(str(missing), toolkit).refused) == [SCHEMA_NAME]


def test_with_the_toolkit_uris_alone_a_uri_no_schema_has_is_refused(tmp_path: Path) -> None:
    """``vc:04-fr-list`` of the pack is a URI the toolkit has (its pointer names nothing); a URI no schema has is refused by every caller that hands the toolkit."""
    spec = _spec(tmp_path / "spec", lambda schema: _item(schema)["properties"].update(extra={"$ref": "vc:04-no-such-step#/properties/x"}))
    for toolkit in (get_shared_registry(str(ROOT)).map, get_shared_registry(str(ROOT)).store):
        reason = find_host_schemas(str(spec), toolkit).refused[SCHEMA_NAME]
        assert '"vc:04-no-such-step"' in reason and "no schema has the URI" in reason, reason


# --- a loop across two extension schema files ------------------------------------------------------------------------

SECOND = "ext_02_cache.schema.json"


def _across(spec: Path) -> None:
    """``#/$defs/a`` of the example refers through ``allOf`` to ``#/$defs/b`` of ``ext-02-cache``, which refers back the same way."""
    path = spec / "extensions" / SCHEMA_NAME
    schema = json.loads(path.read_text(encoding="utf-8"))
    schema["$defs"] = {"a": {"type": "object", "allOf": [{"$ref": "vc:ext-02-cache#/$defs/b"}]}}
    _item(schema)["allOf"].append({"$ref": "#/$defs/a"})
    path.write_text(json.dumps(schema), encoding="utf-8")
    (spec / "extensions" / SECOND).write_text(json.dumps({
        "$id": "vc:ext-02-cache", "type": "object", "$defs": {"b": {"type": "object", "allOf": [{"$ref": f"{URI}#/$defs/a"}]}},
        "properties": {"caches": {"type": "array", "items": {"$ref": "#/$defs/b"}}},
    }), encoding="utf-8")


def test_a_loop_through_allof_across_two_schema_files_refuses_each_naming_the_other(tmp_path: Path) -> None:
    spec = _spec(tmp_path / "spec")
    _across(spec)
    found = _found(spec)
    assert found.accepted == {} and sorted(found.refused) == [SCHEMA_NAME, SECOND], found.refused
    first, second = found.refused[SCHEMA_NAME], found.refused[SECOND]
    assert '"#/$defs/a"' in first and "refers to itself through allOf" in first and f"extensions/{SECOND}" in first, first
    assert '"#/$defs/b"' in second and "refers to itself through allOf" in second and f"extensions/{SCHEMA_NAME}" in second, second


def test_a_schema_that_refers_to_a_loop_of_another_file_only_is_not_refused_for_it(tmp_path: Path) -> None:
    """The loop is the other file's mistake: only that file is refused (its ``$ref`` into it resolves)."""
    spec = _spec(tmp_path / "spec", lambda schema: _item(schema)["allOf"].append({"$ref": "vc:ext-02-cache#/$defs/b"}))
    (spec / "extensions" / SECOND).write_text(json.dumps({
        "$id": "vc:ext-02-cache", "type": "object", "$defs": {"b": {"type": "object", "allOf": [{"$ref": "#/$defs/b"}]}},
    }), encoding="utf-8")
    found = _found(spec)
    assert list(found.refused) == [SECOND] and list(found.accepted) == [URI], found.refused


# --- what the mutation of the checks found untested (DEVSPEC-338, DEVSPEC-339) -----------------------------------------

LOOPS: dict[str, Change] = {
    # a definition that reaches itself in place, named another way than by a JSON pointer
    "through an $anchor": lambda schema: schema.update({"$defs": {"named": {"$anchor": "named", "type": "object", "allOf": [{"$ref": "#named"}]}}}),
    "the whole file through #": lambda schema: schema.setdefault("allOf", []).append({"$ref": "#"}),
}


@pytest.mark.parametrize("case", sorted(LOOPS))
def test_a_loop_through_an_anchor_or_the_whole_file_is_refused(tmp_path: Path, case: str) -> None:
    found = _found(_spec(tmp_path / "spec", LOOPS[case]))
    assert found.accepted == {} and list(found.refused) == [SCHEMA_NAME], found.refused
    reason = found.refused[SCHEMA_NAME]
    assert "refers to itself through allOf" in reason, reason
    assert ('"#"' in reason) if case.startswith("the whole file") else (f'"{NAMED}"' in reason), reason


def test_a_loop_across_two_files_that_have_no_ref_of_their_own_is_refused_in_each(tmp_path: Path) -> None:
    """Each file names only the other: the loop is found though neither has a ``$ref`` into itself."""
    spec = _spec(tmp_path / "spec")
    path = spec / "extensions" / SCHEMA_NAME
    schema = json.loads(path.read_text(encoding="utf-8"))
    schema["$defs"] = {"a": {"type": "object", "allOf": [{"$ref": "vc:ext-02-cache#/$defs/b"}]}}
    path.write_text(json.dumps(schema), encoding="utf-8")
    (spec / "extensions" / SECOND).write_text(json.dumps({
        "$id": "vc:ext-02-cache", "type": "object", "$defs": {"b": {"type": "object", "allOf": [{"$ref": f"{URI}#/$defs/a"}]}},
    }), encoding="utf-8")
    found = _found(spec)
    assert found.accepted == {} and sorted(found.refused) == [SCHEMA_NAME, SECOND], found.refused


POINTERS_TO_NOTHING: dict[str, tuple[Change, str]] = {
    # a JSON pointer past what is there, where the walk of the file reads a list or a map by a number
    "an index past the end of a list": (
        lambda schema: (schema.update({"$defs": {"one": {"allOf": [{"type": "object"}]}}}),
                        _item(schema)["properties"].update(extra={"$ref": "#/$defs/one/allOf/1"})),
        "#/$defs/one/allOf/1",
    ),
    "a number a map does not have": (
        lambda schema: (schema.update({"$defs": {"one": {"type": "object"}}}), _item(schema)["properties"].update(extra={"$ref": "#/$defs/0"})),
        "#/$defs/0",
    ),
}


@pytest.mark.parametrize("case", sorted(POINTERS_TO_NOTHING))
def test_a_pointer_past_what_is_there_is_refused_as_resolving_to_nothing(tmp_path: Path, case: str) -> None:
    change, pointer = POINTERS_TO_NOTHING[case]
    found = _found(_spec(tmp_path / "spec", change))
    assert found.accepted == {} and list(found.refused) == [SCHEMA_NAME], found.refused
    assert f"resolves to nothing at /properties/tables/items/properties/extra/$ref" in found.refused[SCHEMA_NAME], found.refused
    assert f"this file has nothing at {pointer}" in found.refused[SCHEMA_NAME], found.refused


def test_the_words_of_a_miss_say_whose_place_has_nothing_and_count_the_others(tmp_path: Path) -> None:
    """A pointer of this file, a pointer of another schema and a URI no schema has are three different causes."""
    def change(schema: dict[str, Any]) -> None:
        _item(schema)["properties"].update(
            one={"$ref": "#/$defs/missing"}, two={"$ref": "vc:core:atoms#/$defs/nothing"}, three={"$ref": "vc:no-such-schema"},
        )

    reason = _found(_spec(tmp_path / "spec", change)).refused[SCHEMA_NAME]
    assert "this file has nothing at #/$defs/missing" in reason, reason
    assert "; 2 more \"$ref\" of this file resolve to nothing" in reason, reason
    single = _found(_spec(tmp_path / "single", lambda schema: _item(schema)["properties"].update(two={"$ref": "vc:core:atoms#/$defs/nothing"})))
    said = single.refused[SCHEMA_NAME]
    assert 'the schema "vc:core:atoms" has nothing at #/$defs/nothing' in said and "more" not in said, said
    other = _found(_spec(tmp_path / "other", lambda schema: _item(schema)["properties"].update(three={"$ref": "vc:no-such-schema"})))
    assert 'no schema has the URI "vc:no-such-schema", in the toolkit or in the extensions folder' in other.refused[SCHEMA_NAME], other.refused


def test_a_ref_below_a_nested_id_is_read_against_that_id(tmp_path: Path) -> None:
    """``#/$defs/x`` inside a schema with its own ``$id`` names the ``x`` of that schema (the validator's reading), not of the file."""
    def change(schema: dict[str, Any]) -> None:
        schema["$defs"] = {"part": {"$id": "vc:ext-01-database-part", "$defs": {"x": {"type": "string"}}, "properties": {"y": {"$ref": "#/$defs/x"}}}}
        _item(schema)["properties"].update(part={"$ref": "vc:ext-01-database-part"})

    found = _found(_spec(tmp_path / "spec", change))
    assert list(found.accepted) == [URI] and found.refused == {}, found.refused
