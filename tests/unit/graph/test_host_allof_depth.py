"""A right extension schema is accepted however deep its item nests ``allOf`` (R2 #12, the depth guard of ``_required_of``).

JSON Schema 2020-12 sets no depth to ``allOf``, and the closing bar is that the tool accepts a right extension.  A schema
that refers to itself through ``allOf`` is refused on its own, with that cause (step 13, E520); a chain that does not loop
is a right schema at any depth.  The table item of the database extension keeps its id property and its ``required``
at the bottom of a chain of ``allOf``: the graph is built and the table is a node, as with no chain.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from ._extension import SCHEMA_PLACE, TABLE, edit, extension_host, graph_of, tables

DEPTHS = (1, 40)
"""No chain beyond the one level of the example, and a chain deeper than any limit a reader of the schema might keep."""


def _nested(depth: int, bottom: dict[str, Any]) -> dict[str, Any]:
    """*bottom* at the end of a chain of *depth* ``allOf`` branches (*depth* 1 is *bottom* itself)."""
    for _ in range(depth - 1):
        bottom = {"allOf": [bottom]}
    return bottom


def _id_at_depth(depth: int):
    def change(schema: dict[str, Any]) -> None:
        item = tables(schema)["items"]
        bottom = {"properties": {"table_id": item["properties"].pop("table_id")}, "required": item.pop("required")}
        item.setdefault("allOf", []).append(_nested(depth, bottom))
    return change


def _required_at_depth(depth: int):
    def change(schema: dict[str, Any]) -> None:
        item = tables(schema)["items"]
        item.setdefault("allOf", []).append(_nested(depth, {"required": item.pop("required")}))
    return change


@pytest.mark.parametrize("depth", DEPTHS)
def test_the_required_list_deep_in_allof_is_read(tmp_path: Path, depth: int) -> None:
    host = extension_host(tmp_path / "host")
    edit(host, SCHEMA_PLACE, _required_at_depth(depth))
    assert graph_of(host).by_id[TABLE].kind == "table"


@pytest.mark.parametrize("depth", DEPTHS)
def test_the_id_property_and_its_required_deep_in_allof_are_read(tmp_path: Path, depth: int) -> None:
    host = extension_host(tmp_path / "host")
    edit(host, SCHEMA_PLACE, _id_at_depth(depth))
    assert graph_of(host).by_id[TABLE].kind == "table"
