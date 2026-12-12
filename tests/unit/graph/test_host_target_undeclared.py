"""A link of a host schema to a kind nobody declares is one line of the E520, the ANNOT-07 line (RR2 #4).

The verb rule of ``verified_by``, ``relies_on`` and ``part_of`` (a kind that is no verifier, no third party) speaks only of
declared kinds: "A kind nobody declares is ANNOT-07's line, not this one" (``host_kinds._TargetRule.issue``;
``docs/developers/schema-annotations.md``).  One cause, one line.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from ._extension import SCHEMA_PLACE, edit, extension_host, lines, refusal, table_fields


@pytest.fixture
def host(tmp_path: Path) -> Path:
    return extension_host(tmp_path / "host")


def test_a_verified_by_kind_nobody_declares_is_the_annotation_line_alone(host: Path) -> None:
    edit(host, SCHEMA_PLACE, lambda schema: table_fields(schema)["verified_by"]["x-link"].update(kinds=["fixture", "nosuch"]))
    naming = [line for line in lines(refusal(host)) if "'nosuch'" in line]
    assert len(naming) == 1, naming
    assert naming[0].startswith("ANNOT-07") and "x-link kind 'nosuch' is not a declared kind" in naming[0], naming
    assert [line for line in lines(refusal(host)) if "which is no verifier" in line] == []
