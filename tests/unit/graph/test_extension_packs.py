"""The context packs of a host with extension kinds (DEVSPEC-245, piece B, decision 7).

The obligation kinds of an extension join the ``obligations`` section of the packs, each refined one with every node
that holds it (the example's table with its datastore: containment is nesting, the operator's ruling "nesting, no
link"); the context children of an obligation and what its links name of the host's kinds (``depends_on`` between
tables, which orders within one kind) go in one more section, which exists only when the host has such kinds.  The pack named 16a and 16c; the lead then ruled
that 16b is meant too (the coding agent builds the table and must see it).  The 16b pack of the plain example and its
twelve section names do not change, and a host with no extension kind is handed the recipe table itself.
"""
from __future__ import annotations

import copy
import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest

from specdev_tools.graph import recipes
from specdev_tools.graph.model import Graph
from specdev_tools.graph.recipes import PARENT_VIA, RecipeError, RecipeTable, build_pack, load_recipes, pack_to_dict, parse_recipes, render_text

from ..trace._lock_support import ROOT
from ._extension import (
    CRITERION, DATASTORE, DATA_PLACE, ENTRY, FIXTURE, PARKED_TABLE, SCHEMA_PLACE, TABLE,
    all_tables, datastores, edit, extension_host, graph_of, table, table_fields,
)

TABLE_DATA = json.loads((ROOT / "tools" / "graph_recipes.json").read_text(encoding="utf-8"))
GOLDEN_16B = json.loads((ROOT / "tests" / "fixtures" / "graph" / "pack_16b_expected.json").read_text(encoding="utf-8"))
OBLIGATIONS = "obligations"
WITH_HOST_KINDS = ("16a", "16c")  # the planner and the reviewer: their packs are compared with the plain example's
ROLES = ("16a", "16b", "16c")  # the lead's ruling after the pack: the implementer's pack shows the kinds of a host too
PLAN = "impl_context/ms_account_recovery_plan.json"
TABLE_ITEM = "RESET_TOKEN_TABLE_01"  # a plan item this file adds: it realises the criterion that refines the table
SECOND_FIELD = "depends_on"  # a link verb of the graph that a table of the example does not use


@pytest.fixture(scope="module")
def recipe_table() -> RecipeTable:
    return load_recipes(str(ROOT))


@pytest.fixture
def host(tmp_path: Path) -> Path:
    return extension_host(tmp_path / "host")


@pytest.fixture
def plain(tmp_path: Path) -> Path:
    """The worked example with no extensions folder: the criterion that refines the table is not there either."""
    folder = extension_host(tmp_path / "plain", declared=False, refined=False)
    shutil.rmtree(folder / "spec" / "extensions")
    return folder


def _start(graph: Graph, role: str) -> str:
    """The node a pack of *role* that concerns the table is for: the task of the refining criterion (16a), its milestone (16c)."""
    task = graph.by_id[CRITERION].parent
    return task if role == "16a" else graph.by_id[task].parent


def _plain_start(role: str, host: Path) -> str:
    return _start(graph_of(host), role)  # the task and the milestone exist in the plain example too


def _sections(folder: Path, recipe_table: RecipeTable, role: str, start: str) -> dict[str, list[str]]:
    pack = build_pack(graph_of(folder), recipe_table, role, start)
    return {name: [entry.id for entry in rows] for name, rows in pack.sections.items()}


def _both(host: Path, plain: Path, recipe_table: RecipeTable, role: str) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    start = _plain_start(role, host)
    return _sections(host, recipe_table, role, start), _sections(plain, recipe_table, role, start)


def _everything(sections: dict[str, list[str]]) -> set[str]:
    return {node_id for ids in sections.values() for node_id in ids}


# --- 16a and 16c ---------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("role", WITH_HOST_KINDS)
def test_the_pack_shows_the_table_among_the_obligations_with_the_datastore_that_holds_it(host: Path, plain: Path, recipe_table: RecipeTable, role: str) -> None:
    """The table is refined, so it comes with the node that holds it (the ``parent`` hop), as a criterion with its FR; no section more."""
    sections, before = _both(host, plain, recipe_table, role)
    assert TABLE in sections[OBLIGATIONS] and TABLE not in _everything(before)
    assert sorted(name for name in sections[OBLIGATIONS] if name not in before[OBLIGATIONS]) == sorted([DATASTORE, TABLE])
    assert list(sections) == list(before)  # no table links to a kind of the host, and no context kind is nested in a table
    graph = graph_of(host)
    held = {entry.id: (entry.container, entry.source_id) for entry in build_pack(graph, recipe_table, role, _start(graph, role)).sections[OBLIGATIONS]}
    assert held[DATASTORE] == (True, TABLE) and held[TABLE][0] is False
    assert not {PARKED_TABLE, ENTRY} & _everything(sections)  # nothing refines the parked table; the entry is a plan node
    for name in before:  # every other section holds at least what it held
        assert set(before[name]) <= set(sections[name]), name


@pytest.mark.parametrize("role", WITH_HOST_KINDS)
def test_the_text_and_the_json_of_the_pack_say_that_the_datastore_holds_the_table(host: Path, recipe_table: RecipeTable, role: str) -> None:
    start = _plain_start(role, host)
    pack = build_pack(graph_of(host), recipe_table, role, start)
    assert f"{TABLE} ({DATASTORE})" in _printed(host, recipe_table, role)
    assert recipe_table.host_kinds.context not in render_text(pack)
    rows = {row["id"]: row for row in pack_to_dict(pack)["sections"][OBLIGATIONS]}
    assert rows[DATASTORE]["kind"] == "datastore" and rows[DATASTORE]["via"] == f"{PARENT_VIA}{TABLE}"


@pytest.mark.parametrize("role", WITH_HOST_KINDS)
def test_with_expand_the_pack_holds_the_content_of_the_table_and_of_the_datastore(host: Path, recipe_table: RecipeTable, role: str) -> None:
    """The datastore's own content: its tables are given by id, as any nested collection of a kind (``queries.own_content``)."""
    graph = graph_of(host)
    pack = build_pack(graph, recipe_table, role, _start(graph, role), expand=True)
    content = {entry.id: entry.content for rows in pack.sections.values() for entry in rows}
    document = json.loads((host / "spec" / DATA_PLACE).read_text(encoding="utf-8"))
    assert content[TABLE] == table(document) and content[DATASTORE] == {**document["datastores"][0], "tables": [TABLE, PARKED_TABLE]}


@pytest.mark.parametrize("role", WITH_HOST_KINDS)
def test_a_table_no_criterion_refines_is_in_no_pack_and_neither_is_its_datastore(tmp_path: Path, host: Path, plain: Path, recipe_table: RecipeTable, role: str) -> None:
    unrefined = extension_host(tmp_path / "unrefined", refined=False)
    start = _plain_start(role, host)
    assert _sections(unrefined, recipe_table, role, start) == _sections(plain, recipe_table, role, start)


# --- 16b -----------------------------------------------------------------------------------------------------------------


def _plan_the_table(host: Path) -> None:
    """Add to the plan of the milestone an item that realises the criterion which refines the table."""

    def add(plan: dict[str, Any]) -> None:
        checklist = plan["plan"]["spec_alignment"]["checklist"]
        checklist.append({**copy.deepcopy(checklist[0]), "id": TABLE_ITEM, "realises": [CRITERION], "description": "A migration creates the table reset_token."})

    edit(host, PLAN, add)


def _golden_shape(pack: dict[str, Any]) -> dict[str, dict[str, list[str]]]:
    """The sections of a 16b pack in the form of ``pack_16b_expected.json``."""
    return {
        name: {
            "members": sorted(row["id"] for row in rows if not row["via"].startswith(PARENT_VIA)),
            "containers": sorted(row["id"] for row in rows if row["via"].startswith(PARENT_VIA)),
        }
        for name, rows in pack["sections"].items()
    }


GOLDEN_SECTIONS = {name: {part: sorted(ids) for part, ids in parts.items()} for name, parts in GOLDEN_16B["sections"].items()}


def test_the_16b_pack_of_the_item_that_builds_the_table_shows_the_table_the_datastore_and_its_fixture(host: Path, recipe_table: RecipeTable) -> None:
    _plan_the_table(host)
    graph = graph_of(host)
    assert [found.target for found in graph.outgoing[TABLE_ITEM] if found.field == "realises"] == [CRITERION]
    pack = build_pack(graph, recipe_table, "16b", TABLE_ITEM)
    sections = {name: [entry.id for entry in rows] for name, rows in pack.sections.items()}
    assert CRITERION in sections["core criteria"]
    assert sorted(sections[OBLIGATIONS]) == sorted([DATASTORE, TABLE])  # the table, with the datastore that holds it
    assert FIXTURE in sections["verifiers"]
    assert not {PARKED_TABLE, ENTRY} & _everything(sections)
    assert list(sections) == list(GOLDEN_16B["sections"])


def test_the_16b_pack_of_an_item_that_realises_another_criterion_holds_no_host_node(host: Path, plain: Path, recipe_table: RecipeTable) -> None:
    _plan_the_table(host)  # the item is in the plan; the pack is that of another item
    with_extension, without = (pack_to_dict(build_pack(graph_of(folder), recipe_table, "16b", GOLDEN_16B["start"])) for folder in (host, plain))
    assert with_extension["sections"] == without["sections"]


def test_the_16b_pack_of_the_plain_example_is_the_golden_with_its_twelve_sections(plain: Path, recipe_table: RecipeTable) -> None:
    pack = pack_to_dict(build_pack(graph_of(plain), recipe_table, "16b", GOLDEN_16B["start"]))
    assert list(pack["sections"]) == list(GOLDEN_16B["sections"]) and len(pack["sections"]) == 12
    assert _golden_shape(pack) == GOLDEN_SECTIONS


# --- the table ---------------------------------------------------------------------------------------------------------------


def test_the_table_names_the_roles_and_the_two_sections_for_the_kinds_of_a_host(recipe_table: RecipeTable) -> None:
    places = recipe_table.host_kinds
    assert places is not None and sorted(places.roles) == sorted(ROLES) == sorted(recipe_table.roles)
    assert places.obligations == OBLIGATIONS
    for role in ROLES:
        assert places.context not in [section.name for section in recipe_table.sections_for(role)]


def test_a_host_with_no_extension_kind_is_handed_the_table_itself(plain: Path, host: Path, recipe_table: RecipeTable) -> None:
    assert recipes.with_host_kinds(recipe_table, graph_of(plain)) is recipe_table
    for role in WITH_HOST_KINDS:
        assert list(_sections(plain, recipe_table, role, _plain_start(role, host))) == [section.name for section in recipe_table.sections_for(role)]


def test_the_table_of_the_toolkit_is_not_changed_by_a_pack_of_a_host_with_kinds(host: Path, recipe_table: RecipeTable) -> None:
    before = (recipe_table.sections, recipe_table.placed_kinds())
    widened = recipes.with_host_kinds(recipe_table, graph_of(host))
    assert widened is not recipe_table and (recipe_table.sections, recipe_table.placed_kinds()) == before
    assert {"table", "datastore"} <= widened.placed_kinds() and not {"table", "datastore"} & recipe_table.placed_kinds()
    assert (widened.start_kinds, widened.reports, widened.exempt, widened.suffix_fields) == (
        recipe_table.start_kinds, recipe_table.reports, recipe_table.exempt, recipe_table.suffix_fields,
    )


def test_a_table_that_places_no_host_kind_gives_the_packs_of_the_plain_example(host: Path, plain: Path) -> None:
    bare = parse_recipes({key: value for key, value in TABLE_DATA.items() if key != "host_kinds"})
    assert bare.host_kinds is None and recipes.with_host_kinds(bare, graph_of(host)) is bare
    for role in WITH_HOST_KINDS:
        start = _plain_start(role, host)
        sections = _sections(host, bare, role, start)
        assert list(sections) == list(_sections(plain, bare, role, start)) and not {TABLE, DATASTORE} & _everything(sections)


def _with_obligation_hops(*hops: dict[str, Any]) -> RecipeTable:
    """The toolkit's table with *hops* added to its ``obligations`` section."""
    data = copy.deepcopy(TABLE_DATA)
    [section] = [section for section in data["sections"] if section["name"] == OBLIGATIONS]
    section["hops"].extend(hops)
    return parse_recipes(data)


def test_only_a_hop_that_follows_a_link_which_may_name_the_kind_admits_it(host: Path) -> None:
    """``refines`` of a task criterion may name a table (decision 5); ``depends_on`` may not, and a hop that walks a link backwards or admits any kind is left as it is; the ``parent`` hop takes the datastore, which holds the table."""
    added = (
        {"verb": "depends_on", "direction": "out", "kinds": ["fr"]},
        {"verb": "refines", "direction": "in", "kinds": ["task-criterion"]},
        {"verb": "refines", "direction": "out", "kinds": []},
    )
    changed = _with_obligation_hops(*added)
    widened = recipes.with_host_kinds(changed, graph_of(host))
    for role in ROLES:
        [before] = [section for section in changed.sections_for(role) if section.name == OBLIGATIONS]
        [after] = [section for section in widened.sections_for(role) if section.name == OBLIGATIONS]
        assert after.kinds == before.kinds | {"table", "datastore"}  # the table, and the datastore that holds it
        assert len(after.hops) == len(before.hops)
        parent = [old.direction == "parent" and bool(old.kinds) for old in before.hops]  # the hop that brings a holder: it takes the datastore, again and again
        gained = [new.kinds - old.kinds for old, new, up in zip(before.hops, after.hops, parent) if not up]
        follows_refines_out = [old.verb == "refines" and old.direction == "out" and bool(old.kinds) for old, up in zip(before.hops, parent) if not up]
        assert gained == [frozenset({"table"}) if follows else frozenset() for follows in follows_refines_out]
        assert follows_refines_out.count(True) == 1 and len(before.hops) >= 1 + len(added)
        assert [(new.kinds - old.kinds, new.repeat) for old, new, up in zip(before.hops, after.hops, parent) if up] == [(frozenset({"datastore"}), True)]
        assert [(new.verb, new.direction, new.repeat or up) for new, up in zip(after.hops, parent)] == [(old.verb, old.direction, old.repeat or up) for old, up in zip(before.hops, parent)]


def test_a_table_that_keeps_the_obligations_of_each_role_apart_gets_one_new_section_for_each_role_named(host: Path) -> None:
    """Odd but legal: the table may give 16b an ``obligations`` section of its own, as it gives each role its ``core criteria``.  The columns are context children of the table, so the host has a context section."""
    edit(host, SCHEMA_PLACE, _columns_are_nodes)
    edit(host, DATA_PLACE, _name_the_columns)
    data = copy.deepcopy(TABLE_DATA)
    index, section = next((index, section) for index, section in enumerate(data["sections"]) if section["name"] == OBLIGATIONS)
    data["sections"][index:index + 1] = [{**section, "roles": ["16b"]}, {**section, "roles": ["16a"]}, {**section, "roles": ["16c"]}]
    data["host_kinds"] = {**data["host_kinds"], "roles": list(WITH_HOST_KINDS)}  # an entry that leaves 16b out
    apart = parse_recipes(data)
    widened = recipes.with_host_kinds(apart, graph_of(host))
    assert all(section.roles for section in widened.sections)
    context = apart.host_kinds.context
    assert sorted(sorted(section.roles) for section in widened.sections if section.name == context) == [["16a"], ["16c"]]
    [of_16b] = [section for section in widened.sections if section.name == OBLIGATIONS and "16b" in section.roles]
    assert of_16b in apart.sections and "table" not in of_16b.kinds
    assert len(widened.sections) == len(apart.sections) + 2
    for role in WITH_HOST_KINDS:
        names = [section.name for section in widened.sections_for(role)]
        assert names.index(context) == names.index(OBLIGATIONS) + 1 and names.count(context) == 1


@pytest.mark.parametrize(
    "rule, said",
    [
        pytest.param({"roles": ["16a", "16d"], "obligations": OBLIGATIONS, "context": "extension context"}, "host_kinds.roles", id="a-role-the-table-does-not-have"),
        pytest.param({"roles": [], "obligations": OBLIGATIONS, "context": "extension context"}, "host_kinds.roles", id="no-role"),
        pytest.param({"roles": ["16a"], "obligations": "duties", "context": "extension context"}, "host_kinds.obligations", id="no-such-section"),
        pytest.param({"roles": ["16a"], "obligations": "universal", "context": "extension context"}, "host_kinds.obligations", id="a-section-that-is-no-traversal"),
        pytest.param({"roles": ["16a"], "obligations": OBLIGATIONS, "context": "threats"}, "host_kinds.context", id="the-name-of-a-section-of-the-role"),
        pytest.param({"roles": ["16a"], "obligations": OBLIGATIONS}, "host_kinds.context", id="no-name-for-the-section"),
        pytest.param({"roles": ["16a"], "context": "extension context"}, "host_kinds.obligations", id="no-obligations-section-named"),
        pytest.param(["16a"], "host_kinds", id="not-an-object"),
    ],
)
def test_a_table_whose_host_kinds_entry_is_wrong_is_refused(rule: Any, said: str) -> None:
    with pytest.raises(RecipeError) as refused:
        parse_recipes({**TABLE_DATA, "host_kinds": rule})
    assert refused.value.error.code == "E520" and said in refused.value.error.message


def test_a_host_kinds_entry_for_one_role_changes_the_packs_of_that_role_only(host: Path) -> None:
    """Next to the refusals: a section name another role uses is a legal name for the new section of this role."""
    edit(host, SCHEMA_PLACE, _columns_are_nodes)
    edit(host, DATA_PLACE, _name_the_columns)
    only_16c = parse_recipes({**TABLE_DATA, "host_kinds": {"roles": ["16c"], "obligations": OBLIGATIONS, "context": "needs"}})  # "needs" is a section of 16a alone
    bare = parse_recipes({key: value for key, value in TABLE_DATA.items() if key != "host_kinds"})
    start = _plain_start("16a", host)
    assert _sections(host, only_16c, "16a", start) == _sections(host, bare, "16a", start)  # the role the entry does not name: as with no entry
    start = _plain_start("16c", host)
    sections = _sections(host, only_16c, "16c", start)
    own = _column_ids(json.loads((host / "spec" / DATA_PLACE).read_text(encoding="utf-8")), TABLE)
    assert sorted(sections["needs"]) == sorted([*own, "chk-token-hash-length"]) and TABLE in sections[OBLIGATIONS]


# --- the exemption of the manifest entry ---------------------------------------------------------------------------------


def test_the_exemption_of_the_extension_kind_says_what_the_kind_is_now(recipe_table: RecipeTable, host: Path) -> None:
    [exemption] = [item for item in recipe_table.exempt if item.kind == "extension"]
    assert graph_of(host).decls["extension"].role == "plan"
    assert "`plan`" in exemption.authority and "record" not in exemption.authority
    for role in recipe_table.roles:  # exempt still: no pack of the host names the entry
        graph = graph_of(host)
        start = GOLDEN_16B["start"] if role == "16b" else _start(graph, role)
        assert ENTRY not in _everything({name: [entry.id for entry in rows] for name, rows in build_pack(graph, recipe_table, role, start).sections.items()})


# --- fix round 1, F9: items nested in items ------------------------------------------------------------------------------------

LIFECYCLE = {"$ref": "vc:core:graph#lifecycle"}
KEBAB = {"$ref": "vc:core:atoms#kebabId"}
INDEX_CRITERION = "tc-member-id-index"


def _columns_are_nodes(schema: dict[str, Any]) -> None:
    """The columns of a table become nodes of a context kind ``column``; a column may hold ``checks``, nodes of a context kind ``check``, and may name the columns it follows (``depends_on``, which orders within one kind)."""
    columns = table_fields(schema)["columns"]
    checks = {
        "type": "array",
        "x-node": {"kind": "check", "role": "context", "contract": ["rule"], "id": "check_id"},
        "items": {"type": "object", "additionalProperties": False, "required": ["check_id", "rule"], "properties": {"check_id": KEBAB, "rule": {"type": "string"}, "lifecycle": LIFECYCLE}},
    }
    follows = {"type": "array", "items": KEBAB, "x-link": {"kinds": ["column"], "required": False, "same_step_kinds": ["column"]}}
    columns["x-node"] = {"kind": "column", "role": "context", "contract": ["name", "type"], "id": "column_id"}
    columns["items"]["required"] = ["column_id", *columns["items"]["required"]]
    columns["items"]["properties"].update({"column_id": KEBAB, "lifecycle": LIFECYCLE, "checks": checks, SECOND_FIELD: follows})


def _name_the_columns(document: dict[str, Any]) -> None:
    for one in all_tables(document):
        for column in one["columns"]:
            column["column_id"] = f"col-{one['name'].replace('_', '-')}-{column['name'].replace('_', '-')}"
    table(document)["columns"][0]["checks"] = [{"check_id": "chk-token-hash-length", "rule": "64 hexadecimal characters"}]


def _column_ids(document: dict[str, Any], node_id: str) -> list[str]:
    return [column["column_id"] for column in table(document, node_id)["columns"]]


def _indexes_are_obligations(schema: dict[str, Any]) -> None:
    """A table may hold ``indexes``: nodes of an obligation kind ``index``, each with ``parts`` (a context kind ``index-part``)."""
    parts = {
        "type": "array",
        "x-node": {"kind": "index-part", "role": "context", "contract": ["column"], "id": "part_id"},
        "items": {"type": "object", "additionalProperties": False, "required": ["part_id", "column"], "properties": {"part_id": KEBAB, "column": {"type": "string"}, "lifecycle": LIFECYCLE}},
    }
    properties = {
        "index_id": KEBAB, "name": {"type": "string"}, "lifecycle": LIFECYCLE, "parts": parts,
        "scope": {"$ref": "vc:core:graph#scope"}, "scope_reason": {"$ref": "vc:core:graph#scopeReason"},
        "derives_from": copy.deepcopy(table_fields(schema)["derives_from"]),
    }
    table_fields(schema)["indexes"] = {
        "type": "array",
        "x-node": {"kind": "index", "role": "obligation-system", "contract": ["name", "scope", "scope_reason"], "id": "index_id"},
        "items": {"type": "object", "additionalProperties": False, "required": ["index_id", "name"], "allOf": [{"$ref": "vc:core:graph#scopeReasonRule"}], "properties": properties},
    }


def _index(index_id: str, name: str, part: str) -> dict[str, Any]:
    return {"index_id": index_id, "name": name, "scope": "in", "derives_from": ["fr-password-reset"], "parts": [{"part_id": part, "column": "member_id"}]}


def _refine_the_index_of_the_parked_table(host: Path) -> None:
    """The review's N4: an index nested in the table no criterion refines, and one more task criterion that refines that index."""

    def write(document: dict[str, Any]) -> None:
        table(document, PARKED_TABLE)["indexes"] = [_index("idx-member-id", "member_credential by member_id", "part-member-id")]
        table(document)["indexes"] = [_index("idx-token-member", "reset_token by member_id", "part-token-member")]

    def refine(roadmap: dict[str, Any]) -> None:
        for milestone in roadmap["milestones"]:
            for task in milestone["tasks"]:
                found = [one for one in task["acceptance_criteria"] if one["criterion_id"] == CRITERION]
                if found:
                    task["acceptance_criteria"].append({**copy.deepcopy(found[0]), "criterion_id": INDEX_CRITERION, "refines": ["idx-member-id"], "verified_by": []})

    edit(host, SCHEMA_PLACE, _indexes_are_obligations)
    edit(host, DATA_PLACE, write)
    edit(host, "14_roadmap.json", refine)


def _rows(host: Path, recipe_table: RecipeTable, role: str, *, expand: bool = False) -> dict[str, list[dict[str, Any]]]:
    graph = graph_of(host)
    if role == "16b":
        start = TABLE_ITEM
    else:
        start = _start(graph, role)
    return pack_to_dict(build_pack(graph, recipe_table, role, start, expand=expand))["sections"]


@pytest.mark.parametrize("role", ROLES)
def test_the_context_children_of_a_table_of_the_pack_are_in_the_extension_context_at_any_depth(host: Path, recipe_table: RecipeTable, role: str) -> None:
    """The review's D12: the columns of the refined table, and the check one of them holds; never those of the table nothing refines."""
    edit(host, SCHEMA_PLACE, _columns_are_nodes)
    edit(host, DATA_PLACE, _name_the_columns)
    _plan_the_table(host)
    document = json.loads((host / "spec" / DATA_PLACE).read_text(encoding="utf-8"))
    own, parked = _column_ids(document, TABLE), _column_ids(document, PARKED_TABLE)
    assert len(own) == 4 and len(parked) == 3 and graph_of(host).by_id[own[0]].kind == "column"
    rows = _rows(host, recipe_table, role)
    context = {row["id"]: row for row in rows[recipe_table.host_kinds.context]}
    assert sorted(context) == sorted([*own, "chk-token-hash-length"])
    assert all(TABLE in context[column]["via"] and "child" in context[column]["via"] for column in own)
    assert own[0] in context["chk-token-hash-length"]["via"] and "child" in context["chk-token-hash-length"]["via"]
    assert not set(parked) & {row["id"] for found in rows.values() for row in found}
    assert not {*own, "chk-token-hash-length"} & {row["id"] for row in rows[OBLIGATIONS]}


@pytest.mark.parametrize("role", ROLES)
def test_with_expand_the_columns_come_with_their_content(host: Path, recipe_table: RecipeTable, role: str) -> None:
    edit(host, SCHEMA_PLACE, _columns_are_nodes)
    edit(host, DATA_PLACE, _name_the_columns)
    _plan_the_table(host)
    document = json.loads((host / "spec" / DATA_PLACE).read_text(encoding="utf-8"))
    rows = _rows(host, recipe_table, role, expand=True)
    content = {row["id"]: row["content"] for row in rows[recipe_table.host_kinds.context]}
    for column in table(document)["columns"]:
        assert content[column["column_id"]]["type"] == column["type"] and content[column["column_id"]]["name"] == column["name"]


@pytest.mark.parametrize("role", ROLES)
def test_what_a_column_links_to_is_not_in_the_pack(host: Path, recipe_table: RecipeTable, role: str) -> None:
    """The ruling kept: a context node reached only through a context node is not in a pack; a child is the one exception, its links are not."""
    edit(host, SCHEMA_PLACE, _columns_are_nodes)
    edit(host, DATA_PLACE, _name_the_columns)
    document = json.loads((host / "spec" / DATA_PLACE).read_text(encoding="utf-8"))
    column, followed = _column_ids(document, TABLE)[1], _column_ids(document, PARKED_TABLE)[0]
    edit(host, DATA_PLACE, lambda document: table(document)["columns"][1].update({SECOND_FIELD: [followed]}))
    _plan_the_table(host)
    graph = graph_of(host)
    assert [found.target for found in graph.outgoing[column]] == [followed]
    rows = _rows(host, recipe_table, role)
    assert column in {row["id"] for row in rows[recipe_table.host_kinds.context]}
    assert followed not in {row["id"] for found in rows.values() for row in found}


@pytest.mark.parametrize("role", ROLES)
def test_a_refined_index_comes_with_the_table_that_holds_it(host: Path, recipe_table: RecipeTable, role: str) -> None:
    """The review's N4, as a refined criterion comes with its FR: the parked table is in the pack as the holder of the index, and marked so."""
    _refine_the_index_of_the_parked_table(host)

    def realise_both(plan: dict[str, Any]) -> None:
        checklist = plan["plan"]["spec_alignment"]["checklist"]
        checklist.append({**copy.deepcopy(checklist[0]), "id": TABLE_ITEM, "realises": [CRITERION, INDEX_CRITERION], "description": "A migration creates the table and the index."})

    edit(host, PLAN, realise_both)
    graph = graph_of(host)
    assert (graph.by_id["idx-member-id"].kind, graph.by_id["idx-member-id"].parent) == ("index", PARKED_TABLE)
    rows = _rows(host, recipe_table, role)
    obligations = {row["id"]: row for row in rows[OBLIGATIONS]}
    assert {"idx-member-id", PARKED_TABLE, TABLE} <= set(obligations)
    assert obligations[PARKED_TABLE]["via"] == f"{PARENT_VIA}idx-member-id"
    pack = build_pack(graph, recipe_table, role, TABLE_ITEM if role == "16b" else _start(graph, role))
    held = {entry.id: (entry.container, entry.source_id) for entry in pack.sections[OBLIGATIONS]}
    assert held[PARKED_TABLE] == (True, "idx-member-id") and held["idx-member-id"][0] is False and held[TABLE][0] is False
    assert not obligations[TABLE]["via"].startswith(PARENT_VIA) and "refines" in obligations["idx-member-id"]["via"]


@pytest.mark.parametrize("role", ROLES)
def test_an_obligation_child_nothing_refines_is_not_in_the_pack_and_neither_is_what_it_holds(host: Path, recipe_table: RecipeTable, role: str) -> None:
    """Like a criterion, a nested obligation enters a pack when it is refined: the index of the refined table is not, the parts of the refined index are."""
    _refine_the_index_of_the_parked_table(host)

    def realise_both(plan: dict[str, Any]) -> None:
        checklist = plan["plan"]["spec_alignment"]["checklist"]
        checklist.append({**copy.deepcopy(checklist[0]), "id": TABLE_ITEM, "realises": [CRITERION, INDEX_CRITERION], "description": "A migration creates the table and the index."})

    edit(host, PLAN, realise_both)
    rows = _rows(host, recipe_table, role)
    everything = {row["id"] for found in rows.values() for row in found}
    assert TABLE in everything and not {"idx-token-member", "part-token-member"} & everything
    context = {row["id"]: row["via"] for row in rows[recipe_table.host_kinds.context]}
    assert "part-member-id" in context and "idx-member-id" in context["part-member-id"]


def test_a_host_whose_only_context_kinds_are_children_gets_the_section_too(host: Path, recipe_table: RecipeTable) -> None:
    """No table links to a kind of the host, yet the columns are context of the table: the section exists for them."""
    edit(host, SCHEMA_PLACE, _columns_are_nodes)
    edit(host, DATA_PLACE, _name_the_columns)
    document = json.loads((host / "spec" / DATA_PLACE).read_text(encoding="utf-8"))
    rows = _rows(host, recipe_table, "16a")
    assert sorted(row["id"] for row in rows[recipe_table.host_kinds.context]) == sorted([*_column_ids(document, TABLE), "chk-token-hash-length"])


def test_the_sections_of_the_example_as_it_is_have_no_context_section_and_the_datastore_as_a_holder(host: Path, recipe_table: RecipeTable) -> None:
    """No context kind below a table and no link of a table to a kind of the host: no section more; the parent hop of the obligations takes the datastore too."""
    placed = recipes.with_host_kinds(recipe_table, graph_of(host))
    assert [section for section in placed.sections if section.name == recipe_table.host_kinds.context] == []
    stock = next(section for section in recipe_table.sections if section.name == OBLIGATIONS)
    widened = next(section for section in placed.sections if section.name == OBLIGATIONS and "16a" in section.roles)
    assert [hop.kinds for hop in widened.hops if hop.direction == "parent"] == [hop.kinds | {"datastore"} for hop in stock.hops if hop.direction == "parent" and hop.kinds]


# --- fix round 2, RR2 #6: a context node of an extension that constrains a node of the pack is among its constraints ------------

RULE = "ret-member-credential-purge"
CONSTRAINTS = "constraints"


def _the_rule_constrains(host: Path, target: str) -> None:
    edit(host, DATA_PLACE, lambda document: document["retention_rules"][0].update(constrains=[target]))


@pytest.mark.parametrize("role", ROLES)
def test_a_retention_rule_that_constrains_the_refined_table_is_among_the_constraints_of_its_pack(host: Path, recipe_table: RecipeTable, role: str) -> None:
    """Design 936 (the "Context packs" row lists constraints) and the lead's ruling: a context node of an extension that
    ``constrains`` a node of the pack is in the pack's constraints, as an invariant or an NFR that constrains it is."""
    _the_rule_constrains(host, TABLE)
    if role == "16b":
        _plan_the_table(host)
    start = TABLE_ITEM if role == "16b" else _start(graph_of(host), role)
    sections = _sections(host, recipe_table, role, start)
    assert RULE in sections[CONSTRAINTS], sections
    assert [name for name, ids in sections.items() if RULE in ids] == [CONSTRAINTS]  # in that section only


@pytest.mark.parametrize("role", ROLES)
def test_a_retention_rule_that_constrains_a_table_outside_the_pack_is_not_in_it(host: Path, recipe_table: RecipeTable, role: str) -> None:
    """The example as it is: the rule constrains the parked table, which no criterion refines; nothing reaches the rule."""
    if role == "16b":
        _plan_the_table(host)
    start = TABLE_ITEM if role == "16b" else _start(graph_of(host), role)
    assert RULE not in _everything(_sections(host, recipe_table, role, start))


# --- fix round 1, F10: a section is added for what an OBLIGATION kind links to, and for nothing else ---------------------------


# --- fix round 1: the cases a mutation pass over the lines of F9 asked for -------------------------------------------------------

GRANT, GRANT_CRITERION = "grant-identity-app", "tc-identity-grant"


def _a_datastore_holds_grants(host: Path) -> None:
    """An obligation kind ``grant`` nested in the datastore (a context kind), one grant, and one more task criterion that refines it."""

    def declare(schema: dict[str, Any]) -> None:
        properties = {
            "grant_id": KEBAB, "name": {"type": "string"}, "lifecycle": LIFECYCLE,
            "scope": {"$ref": "vc:core:graph#scope"}, "scope_reason": {"$ref": "vc:core:graph#scopeReason"},
            "derives_from": copy.deepcopy(table_fields(schema)["derives_from"]),
        }
        datastores(schema)["items"]["properties"]["grants"] = {
            "type": "array",
            "x-node": {"kind": "grant", "role": "obligation-system", "contract": ["name", "scope", "scope_reason"], "id": "grant_id"},
            "items": {"type": "object", "additionalProperties": False, "required": ["grant_id", "name"], "allOf": [{"$ref": "vc:core:graph#scopeReasonRule"}], "properties": properties},
        }

    def refine(roadmap: dict[str, Any]) -> None:
        for milestone in roadmap["milestones"]:
            for task in milestone["tasks"]:
                found = [one for one in task["acceptance_criteria"] if one["criterion_id"] == CRITERION]
                if found:
                    task["acceptance_criteria"].append({**copy.deepcopy(found[0]), "criterion_id": GRANT_CRITERION, "refines": [GRANT], "verified_by": []})

    edit(host, SCHEMA_PLACE, declare)
    edit(host, DATA_PLACE, lambda document: document["datastores"][0].update(grants=[{"grant_id": GRANT, "name": "app reads and writes", "scope": "in", "derives_from": ["fr-password-reset"]}]))
    edit(host, "14_roadmap.json", refine)


@pytest.mark.parametrize("role", WITH_HOST_KINDS)
def test_a_refined_obligation_held_by_a_context_node_comes_with_that_node(host: Path, recipe_table: RecipeTable, role: str) -> None:
    """The holder need not be an obligation: the datastore is a context node, and it is the parent the refined grant comes with."""
    _a_datastore_holds_grants(host)
    graph = graph_of(host)
    assert (graph.by_id[GRANT].kind, graph.by_id[GRANT].parent, graph.decls["datastore"].role) == ("grant", DATASTORE, "context")
    pack = build_pack(graph, recipe_table, role, _start(graph, role))
    held = {entry.id: (entry.container, entry.source_id) for entry in pack.sections[OBLIGATIONS]}
    assert held[GRANT][0] is False and held[DATASTORE] == (True, GRANT)


@pytest.mark.parametrize("role", WITH_HOST_KINDS)
def test_a_parent_hop_that_admits_every_kind_still_does_when_a_host_has_holders(host: Path, recipe_table: RecipeTable, role: str) -> None:
    """A table whose ``parent`` hop names no kind (any kind): the holders of a host are not made the only parents it takes."""
    _refine_the_index_of_the_parked_table(host)
    data = copy.deepcopy(TABLE_DATA)
    [section] = [section for section in data["sections"] if section["name"] == OBLIGATIONS]
    [parent] = [hop for hop in section["hops"] if hop["direction"] == "parent"]
    named, parent["kinds"] = parent["kinds"], []
    start = _start(graph_of(host), role)
    with_any, with_named = _sections(host, parse_recipes(data), role, start)[OBLIGATIONS], _sections(host, recipe_table, role, start)[OBLIGATIONS]
    graph = graph_of(host)
    of_the_named = [node_id for node_id in with_named if graph.by_id[node_id].kind in named]
    assert of_the_named != [] and set(of_the_named) <= set(with_any)  # the parents the toolkit's table names are still taken
    assert PARKED_TABLE in with_any and "idx-member-id" in with_any


# --- fix round 2, C4: a nested obligation is listed with the node that holds it, whatever else the pack holds --------------------

INDEX, INDEX_OF_THE_TABLE_CRITERION = "idx-token-member", "tc-token-member-index"
GUARANTEE, PARKED_GUARANTEE = "grt-token-member-listed", "grt-member-id-listed"


def _printed(host: Path, recipe_table: RecipeTable, role: str, section: str = OBLIGATIONS) -> list[str]:
    """The entries of the text row *section* of the pack of *role*, as they are printed: an id, with what holds it in brackets."""
    graph = graph_of(host)
    text = render_text(build_pack(graph, recipe_table, role, TABLE_ITEM if role == "16b" else _start(graph, role)))
    [line] = [line for line in text.splitlines() if line.startswith(f"{section}  ")]
    return re.split(r", (?![^(]*\))", line[len(section):].strip())


def _one_more_criterion(host: Path, criterion_id: str, refines: str) -> None:
    """One more criterion of the task of ``CRITERION``, which refines *refines*; the plan item of the table realises it too (so the 16b pack holds it)."""

    def refine(roadmap: dict[str, Any]) -> None:
        for milestone in roadmap["milestones"]:
            for task in milestone["tasks"]:
                found = [one for one in task["acceptance_criteria"] if one["criterion_id"] == CRITERION]
                if found:
                    task["acceptance_criteria"].append({**copy.deepcopy(found[0]), "criterion_id": criterion_id, "refines": [refines], "verified_by": []})

    def realise(plan: dict[str, Any]) -> None:
        checklist = plan["plan"]["spec_alignment"]["checklist"]
        item = next((one for one in checklist if one["id"] == TABLE_ITEM), None)
        if item is None:
            checklist.append({**copy.deepcopy(checklist[0]), "id": TABLE_ITEM, "realises": [CRITERION, criterion_id], "description": "A migration creates the table and what it holds."})
        else:
            item["realises"].append(criterion_id)

    edit(host, "14_roadmap.json", refine)
    edit(host, PLAN, realise)


def _obligations_nested(schema: dict[str, Any], kind: str, id_field: str) -> dict[str, Any]:
    """The schema of an array of nodes of an obligation *kind*, to nest in the items of another kind."""
    properties = {
        id_field: KEBAB, "name": {"type": "string"}, "lifecycle": LIFECYCLE,
        "scope": {"$ref": "vc:core:graph#scope"}, "scope_reason": {"$ref": "vc:core:graph#scopeReason"},
        "derives_from": copy.deepcopy(table_fields(schema)["derives_from"]),
    }
    return {
        "type": "array",
        "x-node": {"kind": kind, "role": "obligation-system", "contract": ["name", "scope", "scope_reason"], "id": id_field},
        "items": {"type": "object", "additionalProperties": False, "required": [id_field, "name"], "allOf": [{"$ref": "vc:core:graph#scopeReasonRule"}], "properties": properties},
    }


def _guarantees_are_obligations(schema: dict[str, Any]) -> None:
    """An index may hold ``guarantees``: nodes of an obligation kind ``guarantee`` (an obligation nested in an obligation nested in a table)."""
    table_fields(schema)["indexes"]["items"]["properties"]["guarantees"] = _obligations_nested(schema, "guarantee", "guarantee_id")


def _guarantee(guarantee_id: str) -> dict[str, Any]:
    return {"guarantee_id": guarantee_id, "name": "every member id is listed", "scope": "in", "derives_from": ["fr-password-reset"]}


@pytest.mark.parametrize("role", ROLES)
def test_a_refined_index_of_a_table_that_is_refined_too_is_listed_with_the_table_in_brackets(host: Path, recipe_table: RecipeTable, role: str) -> None:
    """The example's F5: the holder is an obligation of the pack itself, so it has a row of its own, and the index still names it."""
    edit(host, SCHEMA_PLACE, _indexes_are_obligations)
    edit(host, DATA_PLACE, lambda document: table(document).update(indexes=[_index(INDEX, "reset_token by member_id", "part-token-member")]))
    _one_more_criterion(host, INDEX_OF_THE_TABLE_CRITERION, INDEX)
    graph = graph_of(host)
    assert (graph.by_id[INDEX].parent, [link.target for link in graph.outgoing[CRITERION] if link.field == "refines"]) == (TABLE, [TABLE])
    rows = _printed(host, recipe_table, role)
    assert f"{INDEX} ({TABLE}, {DATASTORE})" in rows, rows
    assert f"{TABLE} ({DATASTORE})" in rows, rows  # the table is refined itself: a row of its own, with its own holder
    assert not [row for row in rows if row.startswith(f"{INDEX} ") and row != f"{INDEX} ({TABLE}, {DATASTORE})"]
    pack = build_pack(graph, recipe_table, role, TABLE_ITEM if role == "16b" else _start(graph, role))
    holders = {entry.id: entry.holder for rows in pack.sections.values() for entry in rows if entry.holder}
    assert {node_id: holder for node_id, holder in holders.items() if graph.decls[graph.by_id[node_id].kind].host} == {INDEX: TABLE, TABLE: DATASTORE}
    for rows in pack.sections.values():  # a node of a kind of the toolkit names only a container of its section (DEVSPEC-343)
        containers = {entry.id for entry in rows if entry.container}
        assert all(entry.holder in containers for entry in rows if entry.holder and not graph.decls[graph.by_id[entry.id].kind].host), rows


@pytest.mark.parametrize("role", ROLES)
def test_an_obligation_nested_two_levels_deep_is_listed_with_both_holders_nearest_first(host: Path, recipe_table: RecipeTable, role: str) -> None:
    """A guarantee of an index of a table: under the table a criterion refines, and under the table nothing refines (neither index is refined)."""

    def write(document: dict[str, Any]) -> None:
        table(document)["indexes"] = [{**_index(INDEX, "reset_token by member_id", "part-token-member"), "guarantees": [_guarantee(GUARANTEE)]}]
        table(document, PARKED_TABLE)["indexes"] = [{**_index("idx-member-id", "member_credential by member_id", "part-member-id"), "guarantees": [_guarantee(PARKED_GUARANTEE)]}]

    edit(host, SCHEMA_PLACE, _indexes_are_obligations)
    edit(host, SCHEMA_PLACE, _guarantees_are_obligations)
    edit(host, DATA_PLACE, write)
    _one_more_criterion(host, "tc-token-member-listed", GUARANTEE)
    _one_more_criterion(host, "tc-member-id-listed", PARKED_GUARANTEE)
    graph = graph_of(host)
    assert [(graph.by_id[node_id].kind, graph.by_id[node_id].parent) for node_id in (GUARANTEE, INDEX)] == [("guarantee", INDEX), ("index", TABLE)]
    rows = _printed(host, recipe_table, role)
    assert f"{GUARANTEE} ({INDEX}, {TABLE}, {DATASTORE})" in rows, rows
    assert f"{PARKED_GUARANTEE} (idx-member-id, {PARKED_TABLE}, {DATASTORE})" in rows, rows
    own = [row.split(" ")[0] for row in rows]
    assert TABLE in own and not {INDEX, "idx-member-id", PARKED_TABLE, DATASTORE} & set(own), rows  # only what a criterion refines is a row of its own


@pytest.mark.parametrize("role", ROLES)
def test_two_refined_indexes_of_one_table_each_name_the_table(host: Path, recipe_table: RecipeTable, role: str) -> None:
    """The example's two clauses of one policy: each is listed with its holder, not only the first."""
    edit(host, SCHEMA_PLACE, _indexes_are_obligations)
    edit(host, DATA_PLACE, lambda document: table(document, PARKED_TABLE).update(indexes=[
        _index("idx-member-id", "member_credential by member_id", "part-member-id"), _index("idx-member-mail", "member_credential by mail", "part-member-mail"),
    ]))
    _one_more_criterion(host, "tc-member-id-index", "idx-member-id")
    _one_more_criterion(host, "tc-member-mail-index", "idx-member-mail")
    rows = _printed(host, recipe_table, role)
    assert f"idx-member-id ({PARKED_TABLE}, {DATASTORE})" in rows and f"idx-member-mail ({PARKED_TABLE}, {DATASTORE})" in rows, rows


@pytest.mark.parametrize("role", ROLES)
def test_an_obligation_held_by_a_context_node_of_a_table_is_listed_with_the_node_and_the_table(host: Path, recipe_table: RecipeTable, role: str) -> None:
    """Two levels where the nearer holder is a context node: a guard of a column, of the table a criterion refines and of the table nothing refines."""

    def guard(guard_id: str) -> dict[str, Any]:
        return {"guard_id": guard_id, "name": "the value is never empty", "scope": "in", "derives_from": ["fr-password-reset"]}

    def write(document: dict[str, Any]) -> None:
        _name_the_columns(document)
        table(document)["columns"][0]["guards"] = [guard("grd-token-hash-set")]
        table(document, PARKED_TABLE)["columns"][0]["guards"] = [guard("grd-member-set")]

    edit(host, SCHEMA_PLACE, _columns_are_nodes)
    edit(host, SCHEMA_PLACE, lambda schema: table_fields(schema)["columns"]["items"]["properties"].update(guards=_obligations_nested(schema, "guard", "guard_id")))
    edit(host, DATA_PLACE, write)
    _one_more_criterion(host, "tc-token-hash-guard", "grd-token-hash-set")
    _one_more_criterion(host, "tc-member-guard", "grd-member-set")
    graph = graph_of(host)
    column, parked_column = graph.by_id["grd-token-hash-set"].parent, graph.by_id["grd-member-set"].parent
    assert (graph.by_id[column].kind, graph.decls["column"].role, graph.by_id[column].parent, graph.by_id[parked_column].parent) == ("column", "context", TABLE, PARKED_TABLE)
    rows = _printed(host, recipe_table, role)
    assert f"grd-token-hash-set ({column}, {TABLE}, {DATASTORE})" in rows, rows
    assert f"grd-member-set ({parked_column}, {PARKED_TABLE}, {DATASTORE})" in rows, rows
    own = [row.split(" ")[0] for row in rows]
    assert TABLE in own and not {column, parked_column, PARKED_TABLE, DATASTORE} & set(own), rows


@pytest.mark.parametrize("role", WITH_HOST_KINDS)
def test_a_context_node_that_holds_two_refined_obligations_is_named_by_both_and_is_no_context_row(host: Path, recipe_table: RecipeTable, role: str) -> None:
    """The datastore holds the refined grant and the refined table: each is listed with it in brackets, and there is no extension context."""
    _a_datastore_holds_grants(host)
    printed = _printed(host, recipe_table, role)
    assert f"{GRANT} ({DATASTORE})" in printed and f"{TABLE} ({DATASTORE})" in printed, printed
    assert recipe_table.host_kinds.context not in _sections(host, recipe_table, role, _plain_start(role, host))


@pytest.mark.parametrize("form", ["json", "expand"])
def test_the_other_forms_of_a_pack_say_of_a_holder_what_they_said(host: Path, recipe_table: RecipeTable, form: str) -> None:
    """The brackets are of the text row: the JSON rows keep their keys, and the expanded text marks a holder that is not refined itself."""
    _refine_the_index_of_the_parked_table(host)
    _one_more_criterion(host, INDEX_OF_THE_TABLE_CRITERION, INDEX)
    graph = graph_of(host)
    pack = build_pack(graph, recipe_table, "16a", _start(graph, "16a"), expand=form == "expand")
    if form == "json":
        rows = {row["id"]: row for row in pack_to_dict(pack)["sections"][OBLIGATIONS]}
        assert all(set(row) == {"id", "kind", "step", "label", "via"} for row in rows.values())
        assert rows[PARKED_TABLE]["via"] == f"{PARENT_VIA}idx-member-id" and rows[TABLE]["via"].startswith("refines out ")
    else:
        lines = render_text(pack).splitlines()
        assert f"  {PARKED_TABLE} ({PARENT_VIA}idx-member-id)" in lines and f"  {TABLE}" in lines and f"  {INDEX}" in lines


# --- fix round 2, C5: an obligation of an extension that an obligation of the pack links to is in the extension context ----------

CONTEXT = "extension context"
AUDIT_TABLE, AUDIT_CRITERION = "tbl-reset-audit", "tc-reset-audit-table"
TABLE_LINK = {"type": "array", "items": {"$ref": "vc:core:atoms#kebabId"}, "x-link": {"kinds": ["table"], "required": False, "same_step_kinds": ["table"]}}


def _tables_link_to_tables(host: Path, links: dict[str, list[str]], *, audit: bool = False) -> None:
    """Give a table the link field ``depends_on`` to tables (it orders within one kind) and write *links* (table id to the tables it depends on); the parked table moves to a second datastore; with *audit* a third table that a criterion refines."""

    def write(document: dict[str, Any]) -> None:
        identity = document["datastores"][0]
        parked = table(document, PARKED_TABLE)
        identity["tables"].remove(parked)
        document["datastores"].append({**identity, "datastore_id": "ds-archive", "name": "Archive store", "tables": [parked]})  # what holds the parked table
        if audit:
            identity["tables"].append({**copy.deepcopy(table(document)), "table_id": AUDIT_TABLE, "name": "reset_audit", "verified_by": []})
        for holder, targets in links.items():
            table(document, holder)[SECOND_FIELD] = targets

    edit(host, SCHEMA_PLACE, lambda schema: table_fields(schema).update({SECOND_FIELD: copy.deepcopy(TABLE_LINK)}))
    edit(host, DATA_PLACE, write)
    _plan_the_table(host)
    if audit:
        _one_more_criterion(host, AUDIT_CRITERION, AUDIT_TABLE)


@pytest.mark.parametrize("role", ROLES)
def test_a_table_that_a_table_of_the_pack_links_to_is_in_the_extension_context(host: Path, recipe_table: RecipeTable, role: str) -> None:
    """One hop: the parked table is listed; the datastore that holds it is not (no node of the section holds it, so no brackets either)."""
    _tables_link_to_tables(host, {TABLE: [PARKED_TABLE]})
    graph = graph_of(host)
    assert [found.target for found in graph.outgoing[TABLE] if found.field == SECOND_FIELD] == [PARKED_TABLE]
    assert graph.by_id[PARKED_TABLE].parent == "ds-archive"
    assert _printed(host, recipe_table, role, CONTEXT) == [PARKED_TABLE]
    assert PARKED_TABLE not in " ".join(_printed(host, recipe_table, role))  # no criterion refines it: it is no obligation of the pack
    pack = build_pack(graph, recipe_table, role, TABLE_ITEM if role == "16b" else _start(graph, role))
    assert "ds-archive" not in pack.node_ids


@pytest.mark.parametrize("role", ROLES)
def test_a_table_two_tables_of_the_pack_link_to_is_listed_once_and_a_table_of_the_pack_is_not_listed_again(host: Path, recipe_table: RecipeTable, role: str) -> None:
    _tables_link_to_tables(host, {TABLE: [PARKED_TABLE, AUDIT_TABLE], AUDIT_TABLE: [PARKED_TABLE]}, audit=True)
    obligations, context = _printed(host, recipe_table, role), _printed(host, recipe_table, role, CONTEXT)
    assert f"{TABLE} ({DATASTORE})" in obligations and f"{AUDIT_TABLE} ({DATASTORE})" in obligations, obligations
    assert context == [PARKED_TABLE], context  # once; the audit table is under obligations already


@pytest.mark.parametrize("role", ROLES)
def test_a_host_whose_tables_link_to_tables_only_gets_the_section_when_a_table_of_the_pack_links_to_one(host: Path, recipe_table: RecipeTable, role: str) -> None:
    """No link of a table names a kind of the host, so its packs had no such section: a pack with no link between tables is what it was, and one with a link lists the table."""

    def text() -> str:
        graph = graph_of(host)
        return render_text(build_pack(graph, recipe_table, role, TABLE_ITEM if role == "16b" else _start(graph, role)))

    _plan_the_table(host)
    before = text()
    assert f"\n{CONTEXT} " not in before
    edit(host, SCHEMA_PLACE, lambda schema: table_fields(schema).update({SECOND_FIELD: copy.deepcopy(TABLE_LINK)}))
    assert graph_of(host).decls["table"].links != () and text() == before  # the field is declared and no table uses it
    edit(host, DATA_PLACE, lambda document: table(document).update({SECOND_FIELD: [PARKED_TABLE]}))
    assert _printed(host, recipe_table, role, CONTEXT) == [PARKED_TABLE]  # its datastore is under obligations, another section
    assert [line for line in text().splitlines() if not line.startswith(CONTEXT)] == before.splitlines()


PACKS_BEFORE = {
    "16a": (
        "pack 16a for task-implement-password-reset-confirm (task, step 14)\n"
        "core criteria      ms-account-recovery, tc-confirm-expired-token, tc-confirm-reused-token, tc-reset-token-table\n"
        "obligations        ac-password-reset-3 (fr-password-reset), inv-reset-token-single-use, tbl-reset-token (ds-identity)\n"
        "APIs and errors    api-password-reset-confirm, err-password-reset-confirm-token-expired\n"
        "lineage            con-staged-delivery, need-fewer-reset-tickets (sh-support-lead), risk-reset-link-takeover, scope-password-reset, seg-registered-member, cap-account-recovery, fr-password-reset\n"
        "assumptions        asm-member-controls-email\n"
        "needs              need-fewer-reset-tickets\n"
        "constraints        inv-reset-token-single-use, nfr-latency-reset-email\n"
        "threats            ec-token-at-expiry-second, threat-reset-token-replay\n"
        "delivery           conn-identity-to-mailrelay, identity-service, ci, contract-tests, secret-mailrelay-api-key, secret-reset-token-signing-key, job-contract-tests, scaffold-password-reset-confirm\n"
        "dependencies       none\n"
        "third parties      tp-argon2 0.41.1, tp-mailrelay api-v3\n"
        "verifiers          fix-password-reset-expired-token, fix-password-reset-reused-token, ver-password-reset-expired-token\n"
        "universal          term-reset-token, rule-contract-tests-on-every-pr, rule-security-review-of-token-handling, rule-spec-check-on-every-pr, 15_scaffold.json\n"
        "ambiguity report   none outside the pack"
    ),
    "16b": (
        "pack 16b for RESET_TOKEN_TABLE_01 (plan-item, step 16a)\n"
        "core criteria      tc-reset-token-table (task-implement-password-reset-confirm, ms-account-recovery)\n"
        "obligations        tbl-reset-token (ds-identity)\n"
        "APIs and errors    none\n"
        "lineage            scope-password-reset, cap-account-recovery, fr-password-reset\n"
        "assumptions        asm-member-controls-email\n"
        "constraints        none\n"
        "threats            none\n"
        "delivery           none\n"
        "dependencies       none\n"
        "third parties      none\n"
        "verifiers          fix-password-reset-reused-token\n"
        "universal          term-reset-token, rule-contract-tests-on-every-pr, rule-security-review-of-token-handling, rule-spec-check-on-every-pr, 15_scaffold.json\n"
        "ambiguity report   none outside the pack"
    ),
    "16c": (
        "pack 16c for ms-account-recovery (roadmap-milestone, step 14)\n"
        "core criteria      milestone-account-recovery, task-implement-password-reset-confirm, tc-confirm-expired-token, tc-confirm-reused-token, tc-reset-token-table, anchor-ms-account-recovery, PWRESET_CONFIRM_EXPIRED_01, RESET_TOKEN_TABLE_01\n"
        "obligations        ac-password-reset-3 (fr-password-reset), inv-reset-token-single-use, tbl-reset-token (ds-identity)\n"
        "APIs and errors    api-password-reset-confirm, err-password-reset-confirm-token-expired\n"
        "lineage            scope-password-reset, cap-account-recovery, fr-password-reset\n"
        "constraints        inv-reset-token-single-use, nfr-latency-reset-email\n"
        "threats            ec-token-at-expiry-second, threat-reset-token-replay\n"
        "delivery           conn-identity-to-mailrelay, identity-service, ci, contract-tests, secret-mailrelay-api-key, secret-reset-token-signing-key, job-contract-tests, scaffold-password-reset-confirm\n"
        "dependencies       none\n"
        "third parties      tp-argon2 0.41.1, tp-mailrelay api-v3\n"
        "verifiers          fix-password-reset-expired-token, fix-password-reset-reused-token, ver-password-reset-expired-token\n"
        "universal          term-reset-token, rule-contract-tests-on-every-pr, rule-security-review-of-token-handling, rule-spec-check-on-every-pr, 15_scaffold.json\n"
        "ambiguity report   none outside the pack"
    ),
}
"""The packs of the example with the extension (the plan item of the table added): no obligation of it links to an obligation of an extension.  The tree before fix round 2 printed them so, but for the datastore, which holds the table now (it was an extension context row, by ``part_of``)."""


@pytest.mark.parametrize("role", ROLES)
def test_a_pack_with_no_link_to_an_obligation_of_an_extension_is_what_it_was_byte_for_byte(host: Path, recipe_table: RecipeTable, role: str) -> None:
    _plan_the_table(host)
    graph = graph_of(host)
    assert render_text(build_pack(graph, recipe_table, role, TABLE_ITEM if role == "16b" else _start(graph, role))) == PACKS_BEFORE[role]
