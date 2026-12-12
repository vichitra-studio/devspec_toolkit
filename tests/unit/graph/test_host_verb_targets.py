"""The targets a host ``relies_on`` or ``part_of`` may name: third parties only (the operator's ruling on design 4.4).

Design 4.4: one closed vocabulary, and a field name never changes meaning between steps. ``relies_on`` is "behaviour
depends on a third party", ``part_of`` the "bundling of third parties", and the toolkit's own links of these verbs name
the kind ``third-party`` alone.  So does a link of an extension schema: containment of host nodes is nesting, and a
dependency between host nodes is a plain field with no ``x-link``.  A schema whose link of one of these verbs names
another kind is refused at the annotation check: one line of the step-13 E520, on the schema file, naming the pointer,
the verb, the kind and the way out.  No other verb gets such a rule (``verified_by`` has its own, ``test_host_kinds``).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from ._extension import SCHEMA_PLACE, STEP_13, edit, extension_host, graph_of, lines, read, refusal, table_fields

WAY_OUT = (
    "and a field name never changes meaning; to hold the nodes of an extension in another of its nodes, nest their items "
    "in its item; to name a node this one depends on, keep a plain field with no x-link"
)


@pytest.fixture
def host(tmp_path: Path) -> Path:
    return extension_host(tmp_path / "host")


def _pointer_to(node: Any, target: Any, at: str = "") -> str | None:
    """The JSON pointer of the object *target* inside *node* (by identity); ``None`` when it is not there."""
    if node is target:
        return at
    children = node.items() if isinstance(node, dict) else enumerate(node) if isinstance(node, list) else ()
    for key, child in children:
        found = _pointer_to(child, target, f"{at}/{key}")
        if found is not None:
            return found
    return None


def _place(host: Path, verb: str) -> str:
    """Where the line names the link field *verb* of the table item, wherever the example keeps that item."""
    schema = read(host, SCHEMA_PLACE)
    return f"{SCHEMA_PLACE} {_pointer_to(schema, table_fields(schema))}/{verb}"


def _link_field(verb: str, kinds: Any):
    """An edit that gives the table item a link field *verb* of its own whose ``x-link`` names *kinds* (any link of
    that verb the fixture has is replaced)."""
    def change(schema: dict[str, Any]) -> None:
        table_fields(schema)[verb] = {
            "type": "array", "uniqueItems": True, "items": {"$ref": "vc:core:atoms#kebabId"},
            "description": f"The {verb} link of a table.", "x-link": {"kinds": kinds, "required": False},
        }
    return change


CASES: dict[str, tuple[str, Any, str]] = {
    # name: (verb, kinds, the one line of the E520; <place> is the schema file and the pointer of the link field)
    "relies_on names a kind of the extension": (
        "relies_on", ["third-party", "datastore"],
        "<place>: the x-link relies_on names the kind 'datastore', which is no third party: "
        f"relies_on names a third party the behaviour depends on, {WAY_OUT}",
    ),
    "part_of names a kind of the extension": (
        "part_of", ["datastore"],
        f"<place>: the x-link part_of names the kind 'datastore', which is no third party: part_of bundles third parties, {WAY_OUT}",
    ),
    "part_of names two kinds that are no third parties": (
        "part_of", ["datastore", "fr"],
        "<place>: the x-link part_of names the kinds 'datastore' and 'fr', which are no third parties: "
        f"part_of bundles third parties, {WAY_OUT}",
    ),
    "relies_on names any kind": (
        "relies_on", "*",
        "<place>: the x-link relies_on names any kind ('*'), and not every kind is a third party: "
        f"relies_on names a third party the behaviour depends on, {WAY_OUT}",
    ),
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_a_relies_on_or_part_of_that_names_a_kind_that_is_no_third_party_is_one_line_on_the_schema_file(host: Path, case: str) -> None:
    verb, kinds, words = CASES[case]
    edit(host, SCHEMA_PLACE, _link_field(verb, kinds))
    error = refusal(host)
    assert (error.code, error.owner) == ("E520", STEP_13)
    assert [line for line in lines(error) if f"the x-link {verb}" in line] == [words.replace("<place>", _place(host, verb))], lines(error)


@pytest.mark.parametrize("verb", ["relies_on", "part_of"])
def test_a_relies_on_or_part_of_that_names_third_parties_only_is_accepted(host: Path, verb: str) -> None:
    edit(host, SCHEMA_PLACE, _link_field(verb, ["third-party"]))
    other = "part_of" if verb == "relies_on" else "relies_on"
    edit(host, SCHEMA_PLACE, lambda schema: table_fields(schema).pop(other, None))  # the fixture's own link of the other verb, whatever it names
    graph_of(host)


def test_another_verb_to_a_kind_of_the_extension_gets_no_such_line(host: Path) -> None:
    """Only these two verbs: ``constrains`` of a table may name the extension's own datastore."""
    for verb in ("relies_on", "part_of"):
        edit(host, SCHEMA_PLACE, lambda schema, verb=verb: table_fields(schema).pop(verb, None))
    edit(host, SCHEMA_PLACE, _link_field("constrains", ["datastore"]))
    graph_of(host)


ROLES_WAY = {
    # RR1 #10: a role adds the host kinds of that role, and a host kind is a context or an obligation: never a verifier
    # nor a third party, so ``roles`` on these verbs widens them past their rule
    "verified_by": ("fixture", "verifier", "verified_by names what proves the item, and the kinds that prove are the verifiers fixture and job"),
    "relies_on": ("third-party", "third party", f"relies_on names a third party the behaviour depends on, {WAY_OUT}"),
    "part_of": ("third-party", "third party", f"part_of bundles third parties, {WAY_OUT}"),
}


@pytest.mark.parametrize("verb", sorted(ROLES_WAY))
def test_roles_on_a_verb_with_a_target_rule_is_one_line_on_the_schema_file(host: Path, verb: str) -> None:
    kind, one, tail = ROLES_WAY[verb]

    def change(schema: dict[str, Any]) -> None:
        _link_field(verb, [kind])(schema)
        table_fields(schema)[verb]["x-link"]["roles"] = ["obligation-system"]

    edit(host, SCHEMA_PLACE, change)
    error = refusal(host)
    assert (error.code, error.owner) == ("E520", STEP_13)
    words = f"{_place(host, verb)}: the x-link {verb} names the roles 'obligation-system', and the kinds of a role are no {one}: {tail}"
    assert [line for line in lines(error) if f"the x-link {verb}" in line] == [words], lines(error)
