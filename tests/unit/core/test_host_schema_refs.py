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
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from specdev_tools.core.host_schemas import find_host_schemas
from specdev_tools.core.registry import get_shared_registry
from unit.graph._extension import TABLES_POINTER, tables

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
    return tables(schema)["items"]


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
        lambda schema, ref: _item(schema)["properties"].update(extra={"$ref": ref}), f"{TABLES_POINTER}/items/properties/extra/$ref",
    ),
    "a property an item holds": (
        lambda schema, ref: _item(schema)["properties"]["name"].update({"$ref": ref}), f"{TABLES_POINTER}/items/properties/name/$ref",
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
    "the same file by its own URI": lambda schema: _item(schema)["properties"].update(again={"$ref": f"{URI}#{TABLES_POINTER}/items/properties/name"}),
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
        "properties": {"caches": {"type": "array", "items": {"$ref": f"{URI}#{TABLES_POINTER}/items/properties/columns"}}},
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
        tables(schema)["x-note"] = {"$ref": "#/nowhere"}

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


def test_a_schema_that_refers_to_a_loop_of_another_file_only_is_not_refused_for_the_loop(tmp_path: Path) -> None:
    """The loop is the other file's mistake: that file is refused for the loop, and this one only for referring to a
    refused schema (R1 #6: the validator would find nothing there), in words that send the author to the other file."""
    spec = _spec(tmp_path / "spec", lambda schema: _item(schema)["allOf"].append({"$ref": "vc:ext-02-cache#/$defs/b"}))
    (spec / "extensions" / SECOND).write_text(json.dumps({
        "$id": "vc:ext-02-cache", "type": "object", "$defs": {"b": {"type": "object", "allOf": [{"$ref": "#/$defs/b"}]}},
    }), encoding="utf-8")
    found = _found(spec)
    assert list(found.refused) == [SCHEMA_NAME, SECOND] and found.accepted == {}, found.refused
    assert "refers to itself" in found.refused[SECOND] and "refers to itself" not in found.refused[SCHEMA_NAME], found.refused
    assert f"to the schema extensions/{SECOND}, which is refused" in found.refused[SCHEMA_NAME], found.refused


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
    assert f"resolves to nothing at {TABLES_POINTER}/items/properties/extra/$ref" in found.refused[SCHEMA_NAME], found.refused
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


# --- the review of the extensions work (R1 #2 to #6, #8, #11): what the acceptance check did not see -------------------

TAKEN: dict[str, tuple[str, str]] = {
    # a "$id" inside the file: the URI it takes, and whose that URI is, in the words
    "a toolkit schema's": ("vc:core:step-base", "of a toolkit schema"),
    "another extension's": ("vc:ext-02-cache", f"of the schema extensions/{SECOND}"),
    "the file's own": (URI, "of this file itself"),
}


@pytest.mark.parametrize("case", sorted(TAKEN))
def test_a_nested_id_that_takes_a_uri_another_schema_has_refuses_the_file_naming_the_pointer(tmp_path: Path, case: str) -> None:
    """R1 #2: a URI names one schema; a nested ``$id`` that takes one already taken is the wrong ``$id`` of the root, said at its pointer."""
    uri, whose = TAKEN[case]
    spec = _spec(tmp_path / "spec", lambda schema: schema.update({"$defs": {"base": {"$id": uri, "type": "object"}}}))
    (spec / "extensions" / SECOND).write_text(json.dumps({
        "$id": "vc:ext-02-cache", "type": "object", "$defs": {"part": {"$id": "vc:ext-02-cache-part", "type": "string"}},
    }), encoding="utf-8")
    found = _found(spec)
    assert list(found.refused) == [SCHEMA_NAME] and list(found.accepted) == ["vc:ext-02-cache"], found.refused
    assert found.refused[SCHEMA_NAME] == (
        f'has at /$defs/base/$id the "$id" {whose} ("{uri}"); a "$id" inside a file gives its schema that URI, '
        "and a URI names one schema: remove it, or give it a URI no other schema has"
    )


def test_two_files_whose_nested_ids_take_one_uri_are_each_refused_naming_the_other(tmp_path: Path) -> None:
    """Each file is at fault alike (as each file of a loop across two files is): each is refused, naming the other."""
    spec = _spec(tmp_path / "spec", lambda schema: schema.update({"$defs": {"base": {"$id": "vc:shared-part", "type": "object"}}}))
    (spec / "extensions" / SECOND).write_text(json.dumps({
        "$id": "vc:ext-02-cache", "type": "object", "$defs": {"part": {"$id": "vc:shared-part", "type": "string"}},
    }), encoding="utf-8")
    found = _found(spec)
    assert found.accepted == {} and sorted(found.refused) == [SCHEMA_NAME, SECOND], found.refused
    assert f'the "$id" of the schema extensions/{SECOND} ("vc:shared-part")' in found.refused[SCHEMA_NAME], found.refused
    assert f'the "$id" of the schema extensions/{SCHEMA_NAME} ("vc:shared-part")' in found.refused[SECOND], found.refused


def test_a_nested_id_no_other_schema_has_is_accepted_and_no_step_schema_changes(tmp_path: Path) -> None:
    """The refused file stands for no toolkit schema: the validator's registry of the spec reads ``vc:core:step-base`` as the toolkit's."""
    spec = _spec(tmp_path / "spec", lambda schema: schema.update({"$defs": {"base": {"$id": "vc:core:step-base", "required": ["nothing"]}}}))
    registry = get_shared_registry(str(ROOT), str(spec))
    assert registry.to_referencing_registry().resolver().lookup("vc:core:step-base").contents is get_shared_registry(str(ROOT)).store["vc:core:step-base"]
    own = _found(_spec(tmp_path / "own", lambda schema: schema.update({"$defs": {"base": {"$id": "vc:ext-01-database-base", "type": "object"}}})))
    assert list(own.accepted) == [URI] and own.refused == {}, own.refused


def test_an_in_place_loop_through_a_nested_id_is_refused(tmp_path: Path) -> None:
    """R1 #3: ``#`` under ``"$id": "vc:ext-01-database-n"`` names that subschema (JSON Schema 2020-12 §8.2.1), so ``allOf: [{"$ref": "#"}]`` there is a loop."""
    def change(schema: dict[str, Any]) -> None:
        schema["$defs"] = {"n": {"$id": "vc:ext-01-database-n", "allOf": [{"$ref": "#"}]}}
        _item(schema)["allOf"].append({"$ref": "#/$defs/n"})

    found = _found(_spec(tmp_path / "spec", change))
    assert found.accepted == {} and list(found.refused) == [SCHEMA_NAME], found.refused
    reason = found.refused[SCHEMA_NAME]
    assert '"#/$defs/n"' in reason and "refers to itself through allOf" in reason, reason


DYNAMIC: dict[str, tuple[Change, str]] = {
    # R1 #4: a $dynamicRef is checked as a $ref is
    "one that names nothing": (
        lambda schema: _item(schema)["properties"].update(extra={"$dynamicRef": "#nope"}),
        f'has a "$dynamicRef" that resolves to nothing at {TABLES_POINTER}/items/properties/extra/$dynamicRef ("#nope"): this file has nothing at #nope',
    ),
    "a loop in place through one": (
        lambda schema: (schema.update({"$defs": {"a": {"$dynamicAnchor": "a", "allOf": [{"$dynamicRef": "#a"}]}}}),
                        _item(schema)["allOf"].append({"$ref": "#/$defs/a"})),
        'has the definition "#/$defs/a", which refers to itself through allOf (the "$dynamicRef" at /$defs/a/allOf/0/$dynamicRef), so no item can be judged by it',
    ),
}


@pytest.mark.parametrize("case", sorted(DYNAMIC))
def test_a_dynamic_ref_is_judged_as_a_ref(tmp_path: Path, case: str) -> None:
    change, words = DYNAMIC[case]
    found = _found(_spec(tmp_path / "spec", change))
    assert found.accepted == {} and found.refused == {SCHEMA_NAME: words}, found.refused


def test_a_ref_into_a_meta_schema_is_judged_as_any_other(tmp_path: Path) -> None:
    """R1 #5: the meta-schemas resolve (the validator knows them), and a fragment of one that names nothing is refused."""
    meta = "https://json-schema.org/draft/2020-12/schema"
    nothing = _found(_spec(tmp_path / "nothing", lambda schema: _item(schema)["properties"].update(extra={"$ref": f"{meta}#/$defs/nope"})))
    assert nothing.refused == {SCHEMA_NAME: (
        f'has a "$ref" that resolves to nothing at {TABLES_POINTER}/items/properties/extra/$ref ("{meta}#/$defs/nope"): '
        f'the schema "{meta}" has nothing at #/$defs/nope'
    )}
    whole = _found(_spec(tmp_path / "whole", lambda schema: _item(schema)["properties"].update(extra={"$ref": meta})))
    assert list(whole.accepted) == [URI] and whole.refused == {}, whole.refused


def _refers_to(spec: Path, name: str, uri: str, ref: str) -> None:
    """Write the schema file *name* (``$id`` *uri*) whose property ``t`` is ``{"$ref": ref}``."""
    (spec / "extensions" / name).write_text(json.dumps({"$id": uri, "type": "object", "properties": {"t": {"$ref": ref}}}), encoding="utf-8")


@pytest.mark.parametrize("broken", ["not a JSON Schema", "not JSON"])
def test_a_schema_that_refers_to_a_refused_one_is_refused_naming_it_and_the_refused_one_keeps_its_own_finding(tmp_path: Path, broken: str) -> None:
    """R1 #6: one finding per file at fault, the cause named; a chain of files is refused file by file."""
    spec = _spec(tmp_path / "spec", (lambda schema: schema.update(minItems="x")) if broken == "not a JSON Schema" else None)
    if broken == "not JSON":
        (spec / "extensions" / SCHEMA_NAME).write_text("{", encoding="utf-8")
    _refers_to(spec, SECOND, "vc:ext-02-cache", f"{URI}#{TABLES_POINTER}")
    _refers_to(spec, "ext_03_store.schema.json", "vc:ext-03-store", "vc:ext-02-cache#/properties/t")
    found = _found(spec)
    assert found.accepted == {} and list(found.refused) == [SCHEMA_NAME, SECOND, "ext_03_store.schema.json"], found.refused
    assert found.refused[SECOND] == (
        f'refers at /properties/t/$ref ("{URI}#{TABLES_POINTER}") to the schema extensions/{SCHEMA_NAME}, which is refused: '
        "correct that file first (its own finding says why)"
    )
    assert f"to the schema extensions/{SECOND}, which is refused" in found.refused["ext_03_store.schema.json"], found.refused
    assert "refers at" not in found.refused[SCHEMA_NAME], found.refused


def test_a_schema_nested_too_deep_to_be_read_is_refused_and_nothing_raises(tmp_path: Path) -> None:
    """R1 #8: ``find_host_schemas`` never raises; a file too deep to read or to check is a refusal with a plain cause."""
    spec = _spec(tmp_path / "spec")
    (spec / "extensions" / SCHEMA_NAME).write_text('{"a":' * 100000, encoding="utf-8")
    deep: Any = {"type": "object"}
    for _ in range(2000):
        deep = {"not": deep}
    (spec / "extensions" / SECOND).write_text(json.dumps({"$id": "vc:ext-02-cache", **deep}), encoding="utf-8")
    found = _found(spec)
    words = "is nested too deep to be read: its objects and arrays go down more than the 100 levels the toolkit follows"
    assert found.accepted == {} and found.refused == {SCHEMA_NAME: words, SECOND: words}, found.refused


def test_one_more_ref_is_said_in_the_singular(tmp_path: Path) -> None:
    """R1 #11: "1 more "$ref" of this file resolves to nothing"."""
    reason = _found(_spec(tmp_path / "spec", lambda schema: _item(schema)["properties"].update(
        one={"$ref": "#/$defs/missing"}, two={"$ref": "#/$defs/gone"},
    ))).refused[SCHEMA_NAME]
    assert reason.endswith('; 1 more "$ref" of this file resolves to nothing'), reason


# --- round 2 of the review (RR1 #2, #5, #6): one URI however its "$id" is written, and one schema per URI in a file ----


@pytest.mark.parametrize("case", sorted(TAKEN))
def test_a_nested_id_with_an_empty_fragment_takes_the_same_uri_and_is_refused_alike(tmp_path: Path, case: str) -> None:
    """RR1 #2: ``"vc:core:step-base#"`` names ``vc:core:step-base`` (2020-12 §8.2.1; ``referencing`` drops the ``#``), so it
    is refused as the same ``$id`` without the ``#`` is, with the words of that URI."""
    uri, whose = TAKEN[case]
    spec = _spec(tmp_path / "spec", lambda schema: schema.update({"$defs": {"base": {"$id": f"{uri}#", "type": "object"}}}))
    (spec / "extensions" / SECOND).write_text(json.dumps({"$id": "vc:ext-02-cache", "type": "object"}), encoding="utf-8")
    found = _found(spec)
    assert list(found.refused) == [SCHEMA_NAME], found.refused
    assert found.refused[SCHEMA_NAME].startswith(f'has at /$defs/base/$id the "$id" {whose} ("{uri}"); '), found.refused


def test_a_ref_below_a_nested_id_with_an_empty_fragment_is_read_against_that_id(tmp_path: Path) -> None:
    """RR1 #6: the base set by ``"vc:ext-01-database-part#"`` is ``vc:ext-01-database-part``, as the validator reads it."""
    def change(schema: dict[str, Any]) -> None:
        schema["$defs"] = {"part": {"$id": "vc:ext-01-database-part#", "$defs": {"x": {"type": "string"}}, "properties": {"y": {"$ref": "#/$defs/x"}}}}
        _item(schema)["properties"].update(part={"$ref": "vc:ext-01-database-part"})

    found = _found(_spec(tmp_path / "spec", change))
    assert list(found.accepted) == [URI] and found.refused == {}, found.refused


@pytest.mark.parametrize("second", ["vc:ext-01-database-dup", "vc:ext-01-database-dup#"])
def test_two_schemas_of_one_file_with_one_nested_id_refuse_the_file_naming_both(tmp_path: Path, second: str) -> None:
    """RR1 #5: a URI names one schema, inside a file too; the second ``$id`` is said at its pointer, naming the first."""
    def change(schema: dict[str, Any]) -> None:
        schema["$defs"] = {"a": {"$id": "vc:ext-01-database-dup", "type": "integer"}, "b": {"$id": second, "type": "string"}}

    found = _found(_spec(tmp_path / "spec", change))
    assert found.accepted == {} and list(found.refused) == [SCHEMA_NAME], found.refused
    assert found.refused[SCHEMA_NAME] == (
        'has at /$defs/b/$id the "$id" of the schema at /$defs/a of this file ("vc:ext-01-database-dup"); a "$id" inside a file '
        "gives its schema that URI, and a URI names one schema: remove it, or give it a URI no other schema has"
    )


# --- the final check, finding 3: a caller deep in the stack gets the refusal, never a RecursionError ------------------


def _stack_depth() -> int:
    frame, depth = sys._getframe(), 0
    while frame is not None:
        frame, depth = frame.f_back, depth + 1
    return depth


def _with_frames_left(left: int, call: Callable[[], Any]) -> Any:
    """*call* run with about *left* frames left below the interpreter's recursion limit (a caller deep in the stack)."""
    if sys.getrecursionlimit() - _stack_depth() <= left:
        return call()
    return _with_frames_left(left, call)


def test_a_schema_within_the_bound_read_by_a_caller_deep_in_the_stack_is_refused_not_raised(tmp_path: Path) -> None:
    """A file within ``MAX_DEPTH`` whose meta-schema check needs more frames than the caller has left (a chain of
    ``not``, about eight frames a level) is refused, never raised; the words name that cause, not a nesting past the
    bound the file is within (DEVSPEC-361)."""
    deep: Any = {"type": "object"}
    for _ in range(90):
        deep = {"not": deep}
    spec = _spec(tmp_path / "spec", lambda schema: schema.setdefault("$defs", {}).update(deep=deep))
    found = _with_frames_left(300, lambda: _found(spec))
    assert found.refused == {SCHEMA_NAME: (
        "could not be checked here: checking it needs more of the stack than this call has left "
        "(its nesting is within the 100 levels the toolkit follows)"
    )}, found.refused


# --- DEVSPEC-355: a stated limit of "$ref" hops in a row, read once with the references of the file ------------------

MAX_HOPS = 100
"""The "$ref"s a walk of a schema may follow in a row (the lead's ruling on DEVSPEC-355), as the texts state it."""


def _ref_chain(hops: int) -> Change:
    """The reviewer's refchain: ``d_i = {"allOf": [{"$ref": "#/$defs/d<i+1>"}]}`` and the table item's ``allOf``
    refers to ``d0``: *hops* ``$ref``s in a row from the item."""
    def change(schema: dict[str, Any]) -> None:
        defs = schema.setdefault("$defs", {})
        for index in range(hops - 1):
            defs[f"d{index}"] = {"allOf": [{"$ref": f"#/$defs/d{index + 1}"}]}
        defs[f"d{hops - 1}"] = {"type": "object"}
        _item(schema).setdefault("allOf", []).append({"$ref": "#/$defs/d0"})
    return change


RELIES_ON_LINK: dict[str, Any] = {
    "type": "array", "items": {"$ref": "vc:core:atoms#kebabId"}, "x-link": {"kinds": ["third-party"], "required": False},
}
"""An optional link of the item, for a schema at the end of a chain: the walk of the kinds follows a chain only to an
annotation (it skips what holds none, DEVSPEC-365)."""


def _ref_chain_to_a_link(hops: int) -> Change:
    """``_ref_chain`` whose last schema declares a link of the table item (``relies_on``), so the walk of the kinds
    follows all *hops*."""
    def change(schema: dict[str, Any]) -> None:
        _ref_chain(hops)(schema)
        schema["$defs"][f"d{hops - 1}"] = {"type": "object", "properties": {"relies_on": RELIES_ON_LINK}}
    return change


@pytest.mark.parametrize("hops", [40, MAX_HOPS])
def test_a_chain_of_refs_within_the_hop_limit_is_accepted(tmp_path: Path, hops: int) -> None:
    found = _found(_spec(tmp_path / "spec", _ref_chain(hops)))
    assert list(found.accepted) == [URI] and found.refused == {}, found.refused


def test_a_chain_of_refs_one_hop_past_the_limit_is_refused_naming_where_it_starts(tmp_path: Path) -> None:
    spec = _spec(tmp_path / "spec", _ref_chain(MAX_HOPS + 1))
    schema = json.loads((spec / "extensions" / SCHEMA_NAME).read_text(encoding="utf-8"))
    start = f"{TABLES_POINTER}/items/allOf/{len(_item(schema)['allOf']) - 1}/$ref"
    assert _found(spec).refused == {SCHEMA_NAME: (
        f'has "$ref"s that go through more than {MAX_HOPS} schemas in a row (from the "$ref" at {start}), more than the '
        "toolkit follows"
    )}


def _chain_across_two_files(spec: Path, hops_each: int) -> None:
    """``ext_01``'s table item starts a chain of *hops_each* ``$ref``s whose last names ``ext_02``, where *hops_each*
    more follow: one walk of ``ext_01`` follows both (DEVSPEC-355, across the folder)."""
    path = spec / "extensions" / SCHEMA_NAME
    first = json.loads(path.read_text(encoding="utf-8"))
    defs = first.setdefault("$defs", {})
    for index in range(hops_each - 1):
        defs[f"d{index}"] = {"allOf": [{"$ref": f"#/$defs/d{index + 1}"}]}
    defs[f"d{hops_each - 1}"] = {"allOf": [{"$ref": "vc:ext-02-cache#/$defs/e0"}]}
    _item(first).setdefault("allOf", []).append({"$ref": "#/$defs/d0"})
    path.write_text(json.dumps(first, indent=2), encoding="utf-8")
    chain = {f"e{index}": {"allOf": [{"$ref": f"#/$defs/e{index + 1}"}]} for index in range(hops_each - 1)}
    chain[f"e{hops_each - 1}"] = {"type": "object"}
    (spec / "extensions" / SECOND).write_text(json.dumps({"$id": "vc:ext-02-cache", "type": "object", "$defs": chain}), encoding="utf-8")


def test_a_chain_of_refs_across_two_files_within_the_hop_limit_is_accepted(tmp_path: Path) -> None:
    spec = _spec(tmp_path / "spec")
    _chain_across_two_files(spec, 40)
    found = _found(spec)
    assert sorted(found.accepted) == [URI, "vc:ext-02-cache"] and found.refused == {}, found.refused


def test_a_chain_of_refs_across_two_files_past_the_hop_limit_refuses_the_file_it_starts_in(tmp_path: Path) -> None:
    """2 files x 60 hops: each file's own chain is within the limit, the walk of ``ext_01`` is not; one refusal, on ``ext_01``."""
    spec = _spec(tmp_path / "spec")
    _chain_across_two_files(spec, 60)
    schema = json.loads((spec / "extensions" / SCHEMA_NAME).read_text(encoding="utf-8"))
    start = f"{TABLES_POINTER}/items/allOf/{len(_item(schema)['allOf']) - 1}/$ref"
    found = _found(spec)
    assert list(found.accepted) == ["vc:ext-02-cache"], found.refused
    assert found.refused == {SCHEMA_NAME: (
        f'has "$ref"s that go through more than {MAX_HOPS} schemas in a row (from the "$ref" at {start}, by way of '
        f"extensions/{SECOND}), more than the toolkit follows"
    )}


def test_a_deep_caller_s_refusal_is_not_remembered_for_the_next_caller(tmp_path: Path) -> None:
    """RR3 final #10 (and the cache behind it): what the stack of one call decided says nothing of the file, so a plain
    call after it, in the same process and on the same unchanged folder, accepts the file."""
    deep: Any = {"type": "object"}
    for _ in range(90):
        deep = {"not": deep}
    spec = _spec(tmp_path / "spec", lambda schema: schema.setdefault("$defs", {}).update(deep=deep))
    assert SCHEMA_NAME in _with_frames_left(300, lambda: _found(spec)).refused
    found = _found(spec)
    assert list(found.accepted) == [URI] and found.refused == {}, found.refused


def test_the_deep_stack_refusal_has_a_frame_of_its_own_that_asks_no_correction() -> None:
    """RR3 final #10: the cause is the caller, so the one finding says the file was not checked in this call and why,
    and nothing about correcting it."""
    from specdev_tools.core.host_schemas import NO_STACK_LEFT, refused_schema_text

    said = refused_schema_text(SCHEMA_NAME, NO_STACK_LEFT)
    assert said == (
        f"Extension schema extensions/{SCHEMA_NAME} was not checked in this call: checking it needs more of the stack than "
        "this call has left (its nesting is within the 100 levels the toolkit follows). Nothing in it was found wrong; in "
        "this call its data file extensions/ext_01_database.json is not checked and the graph of this spec is not built"
    )


def test_a_caller_deep_in_the_stack_gets_the_refusal_of_the_kind_walk_not_a_raised_error(tmp_path: Path) -> None:
    """RR3 final #6: a file of 100 hops passes the folder check with 300 frames left, and the walk of its kinds then
    needs more; that walk is refused in the words of its own cause (one E520 on the folder, owned by step 13), never
    raised, and a plain call after it reads the kinds (the refusal says nothing of the files, so it is not remembered)."""
    from specdev_tools.graph import host_kinds
    from specdev_tools.graph.kinds import KindRegistryError

    spec = _spec(tmp_path / "spec", _ref_chain_to_a_link(MAX_HOPS))
    with pytest.raises(KindRegistryError) as refused:
        _with_frames_left(300, lambda: host_kinds.load_kind_registry(str(ROOT), str(spec)))
    error = refused.value.error
    assert (error.code, error.file, error.owner) == ("E520", "extensions", "step:13")
    assert error.message == (
        "the extension schemas of the spec folder (extensions/*.schema.json) were not checked in this call: reading the "
        "node kinds they declare needs more of the stack than this call has left (each is within the 100 levels and the "
        '100 "$ref"s in a row the toolkit follows). Nothing in them was found wrong; in this call no kind of an extension '
        "is loaded and the graph of this spec is not built"
    )
    assert any(decl.host for file in host_kinds.load_kind_registry(str(ROOT), str(spec)).files for decl in file.kinds)


def _ninety_nots(schema: dict[str, Any]) -> None:
    deep: Any = {"type": "object"}
    for _ in range(90):
        deep = {"not": deep}
    schema.setdefault("$defs", {}).update(deep=deep)


@pytest.mark.parametrize("change", [_ninety_nots, _ref_chain_to_a_link(MAX_HOPS)], ids=["folder check", "kind walk"])
def test_an_old_tree_a_deep_caller_could_not_check_is_said_not_checked_not_refused(tmp_path: Path, change: Change) -> None:
    """RR3 final #10, for a reader of an old tree: the E708 says the tree was not checked in this call and why, never
    that the graph refuses its schemas (the folder check's ``NO_STACK_LEFT`` and the kind walk's alike)."""
    from specdev_tools.graph.gitview import GitViewError, graph_of_tree

    spec = _spec(tmp_path / "spec", change)
    with pytest.raises(GitViewError) as raised:
        _with_frames_left(300, lambda: graph_of_tree("main", str(spec), str(ROOT)))
    assert (raised.value.error.code, raised.value.error.message) == ("E708", (
        "the tree at ref 'main' cannot be read in this call: its extension schemas were not checked, since checking them "
        "needs more of the stack than this call has left; nothing in them was found wrong"
    ))
