"""A coarse node built through an extension obligation that derives from it (R3 #2, design 4.4 and 5.3).

Design 5.3: a coarse obligation is built when at least one in-scope obligation is derived from it and all of those are
built.  Design 4.4: ``derives_from`` carries built, and a field name never changes meaning between steps.  So a scope
item whose only derived obligation is the database extension's table, built through the task criterion of the closed
milestone that refines it, is built, whether the schema's ``x-link`` says ``"built": true`` or nothing (a ``false``
contradicts the verb and is refused: ``test_host_built_by_the_verb``).
Before, without the flag (the form of prompt 13's worked schema and of the life fixture) the tool said "no obligation
derives from it".
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest

from integration._step_gate_support import apply_delta
from specdev_tools.trace.lockfile import read_lock
from specdev_tools.validation.graph_checks.built import compute_built
from specdev_tools.validation.graph_checks.context import GraphCheckContext
from unit.proof._closed import accept, closed_example
from unit.verify._support import edit_doc, graph_of

from ._extension import DATA_PLACE, DECLARE, DELTAS, EXTENSION, REFINE, SCHEMA_PLACE, TABLE, table, table_fields
from ._synth import ROOT

SCOPE_ITEM = "scope-reset-token-storage"


def _built(folder: Path, flag: bool | None) -> dict[str, tuple[str, tuple[str, ...]]]:
    host = closed_example(folder, name="host")
    shutil.copytree(EXTENSION / "spec" / "extensions", host / "spec" / "extensions")
    for delta in (DECLARE, REFINE):
        apply_delta(host, delta, folder=DELTAS)
    edit_doc(host, "00_charter.json", lambda charter: charter["scope_items"].append(
        {"scope_id": SCOPE_ITEM, "scope": "in", "text": "Reset tokens are stored so that each is redeemed once.", "derives_from": ["seed-accounts"]},
    ))

    def schema(document: dict[str, Any]) -> None:
        link = table_fields(document)["derives_from"]["x-link"]
        link["kinds"] = ["fr", "scope-item"]
        if flag is None:
            link.pop("built", None)
        else:
            link["built"] = flag

    edit_doc(host, SCHEMA_PLACE, schema)
    edit_doc(host, DATA_PLACE, lambda document: table(document)["derives_from"].append(SCOPE_ITEM))
    accept(host)
    spec = str(host / "spec")
    built = compute_built(GraphCheckContext.from_graph(graph_of(host), read_lock(spec), str(ROOT), git_root=str(host), spec_root=spec))
    return {node: (built[node].state.name, tuple(built[node].via)) for node in (SCOPE_ITEM, TABLE)}


@pytest.mark.parametrize("flag", [True, None])
def test_a_scope_item_only_a_built_extension_table_derives_from_is_built(tmp_path: Path, flag: bool | None) -> None:
    found = _built(tmp_path, flag)
    assert found[TABLE][0] == "BUILT", found
    assert found[SCOPE_ITEM] == ("BUILT", (TABLE,)), found
