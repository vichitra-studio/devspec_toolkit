"""The schema slot of a leaf of an extension data file is read from the schema its file name gives, never from its ``$schema``.

``core.host_schemas``: "the data file is judged by this schema and by no other".  A data file whose ``$schema`` names
another extension's schema is one mistake, and the step gate says it once (the E520 of the data file).  The prose check
(E752) skips a leaf whose slot fixes its value (a kebab id); so a plain field that names a node of the extensions, such
as ``signing_key`` of the life's policy, is no prose mention, whatever URI the file's ``$schema`` names.
"""
from __future__ import annotations

from pathlib import Path

from specdev_tools.trace.lockfile import read_lock
from specdev_tools.validation.graph_checks.context import GraphCheckContext
from specdev_tools.validation.graph_checks.prose_ids import check_prose_ids
from unit.graph._synth import ROOT
from unit.graph.test_extension_built import POLICY_FILE, _life_host
from unit.verify._support import edit_doc, graph_of


def _prose_findings(host: Path) -> list[tuple[str, str | None]]:
    spec = str(host / "spec")
    ctx = GraphCheckContext.from_graph(graph_of(host), read_lock(spec), str(ROOT), git_root=str(host), spec_root=spec)
    return [(finding.code, finding.node_id) for finding in check_prose_ids(ctx, "merge")]


def test_a_plain_field_that_names_a_node_is_no_prose_mention(tmp_path: Path) -> None:
    assert _prose_findings(_life_host(tmp_path)) == []


def test_a_data_file_that_names_another_schema_is_still_read_by_the_schema_of_its_file_name(tmp_path: Path) -> None:
    host = _life_host(tmp_path)
    edit_doc(host, POLICY_FILE, lambda document: document.update({"$schema": "vc:ext-02-reset-mail"}))
    assert _prose_findings(host) == []
