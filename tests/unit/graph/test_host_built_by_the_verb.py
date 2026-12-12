"""The built of a host link is its verb's column in design 4.4 (the lead's ruling on RR1 #7).

Design 4.4, "Carries built": ``derives_from``, ``refines`` and ``mitigated_by`` carry it; ``realises`` only when a CI
job of step 12 holds it, never an item of an extension; every other verb carries none.  A field name never changes
meaning between steps, so the verb decides: an ``x-link`` with no ``built`` key gets its verb's column, a ``built`` key
that agrees with the column is accepted, and one that contradicts it is refused, one line of the step-13 E520 on the
schema file naming the verb and what it carries.  Before, a host ``constrains`` with ``"built": true`` made a scope item
built, and the guide said "on another verb the key is read as written".
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import pytest

from specdev_tools.graph.host_kinds import host_entries

from ._extension import SCHEMA_PLACE, STEP_13, edit, extension_host, lines, refusal, spec_of, table_fields
from ._synth import ROOT
from .test_host_verb_targets import _place

WAY = "the verb decides it (design 4.4: a field name never changes meaning between steps): remove the key"
WHAT = {
    "derives_from": "derives_from carries built",
    "refines": "refines carries built",
    "mitigated_by": "mitigated_by carries built",
    "realises": "realises carries built only when a CI job of step 12 holds it",
    "constrains": "constrains carries no built",
}
COLUMN = {"derives_from": True, "refines": True, "mitigated_by": True, "realises": False, "constrains": False}
KINDS = {"derives_from": ["fr"], "refines": ["fr"], "mitigated_by": ["fr"], "realises": ["capability"], "constrains": ["capability"]}


@pytest.fixture
def host(tmp_path: Path) -> Path:
    return extension_host(tmp_path / "host")


def _link_field(verb: str, built: bool | None):
    """An edit that gives the table item a link field *verb* of its own, with the ``built`` key *built* (none for ``None``)."""
    def change(schema: dict[str, Any]) -> None:
        link: dict[str, Any] = {"kinds": KINDS[verb], "required": False}
        if built is not None:
            link["built"] = built
        table_fields(schema)[verb] = {
            "type": "array", "uniqueItems": True, "items": {"$ref": "vc:core:atoms#kebabId"},
            "description": f"The {verb} link of a table.", "x-link": link,
        }
    return change


def _entries(entries: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    for entry in entries:
        yield entry
        yield from _entries(entry.get("nested") or [])


def _built_of(host: Path, verb: str) -> Any:
    """The ``built`` of the registry entry of the table's link *verb*, as the graph reads it."""
    entries = [entry for found in host_entries(str(ROOT), str(spec_of(host))).files.values() for entry in _entries(found)]
    table = next(entry for entry in entries if entry.get("kind") == "table")
    return next(link for link in table["links"] if link["field"] == verb).get("built")


@pytest.mark.parametrize("verb", sorted(COLUMN))
def test_a_built_key_that_contradicts_the_verb_is_one_line_on_the_schema_file(host: Path, verb: str) -> None:
    said = not COLUMN[verb]
    edit(host, SCHEMA_PLACE, _link_field(verb, said))
    error = refusal(host)
    assert (error.code, error.owner) == ("E520", STEP_13)
    words = f'{_place(host, verb)}: the x-link {verb} says "built": {"true" if said else "false"}, and {WHAT[verb]}; {WAY}'
    assert [line for line in lines(error) if '"built"' in line] == [words], lines(error)


@pytest.mark.parametrize(("verb", "built"), [(verb, built) for verb in sorted(COLUMN) for built in (COLUMN[verb], None)])
def test_a_link_with_no_built_key_or_one_that_agrees_gets_the_verbs_column(host: Path, verb: str, built: bool | None) -> None:
    edit(host, SCHEMA_PLACE, _link_field(verb, built))
    assert bool(_built_of(host, verb)) is COLUMN[verb]
