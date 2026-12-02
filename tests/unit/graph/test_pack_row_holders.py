"""Every member of a pack row names the node of the section that holds it (DEVSPEC-343).

On the worked example, the criterion ``tc-confirm-expired-token`` refines three acceptance criteria of
``fr-password-reset``.  The text row of each section lists each of them with the FR, in all three roles, as the
nested obligations of an extension are listed with what holds them.  Only the text row changes: the ``--json`` and the
``--expand`` output are the ones captured before the change (``_pack_rows_before_343.json``).
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from specdev_tools.graph.build import build_graph
from specdev_tools.graph.contract import item_at
from specdev_tools.graph.model import Graph
from specdev_tools.graph.recipes import RecipeTable, build_pack, load_recipes, pack_to_dict, render_text

from ._synth import EXAMPLE_SPEC, ROOT

STARTS = {"16a": "task-implement-password-reset-confirm", "16b": "PWRESET_CONFIRM_EXPIRED_01", "16c": "ms-account-recovery"}
FR = "fr-password-reset"
CRITERIA = ("ac-password-reset-1", "ac-password-reset-2", "ac-password-reset-3")
BEFORE = Path(__file__).with_name("_pack_rows_before_343.json")
"""The ``--json`` (``pack_to_dict``) and ``--expand`` text of the three packs of the scenario, captured before the change."""


@pytest.fixture(scope="module")
def table() -> RecipeTable:
    return load_recipes(str(ROOT))


@pytest.fixture(scope="module")
def scenario() -> Graph:
    """The example with ``tc-confirm-expired-token`` refining the three acceptance criteria of the FR."""
    graph = build_graph(str(EXAMPLE_SPEC), str(ROOT))
    node = graph.by_id["tc-confirm-expired-token"]
    document = copy.deepcopy(graph.documents[node.file])
    item = item_at(document, node.jq_path)
    assert item is not None and item["refines"] == [CRITERIA[2]]
    item["refines"] = list(CRITERIA)
    return build_graph(str(EXAMPLE_SPEC), str(ROOT), overrides={node.file: document})


def _row(text: str, section: str) -> str:
    [line] = [line for line in text.splitlines() if line.startswith(f"{section} ")]
    return line[len(section):].strip()


def test_the_16a_pack_names_the_holder_of_each_criterion(scenario: Graph, table: RecipeTable) -> None:
    text = render_text(build_pack(scenario, table, "16a", STARTS["16a"]))
    assert _row(text, "obligations") == ", ".join([*(f"{criterion} ({FR})" for criterion in CRITERIA), "inv-reset-token-single-use"])


@pytest.mark.parametrize("role", sorted(STARTS))
def test_each_criterion_names_its_holder_in_every_role(scenario: Graph, table: RecipeTable, role: str) -> None:
    text = render_text(build_pack(scenario, table, role, STARTS[role]))
    row = _row(text, "obligations")
    for criterion in CRITERIA:
        assert f"{criterion} ({FR})" in row, (role, row)
    assert f"{FR}," not in row and not row.endswith(FR), (role, row)  # the FR is listed with its members, not as a row of its own


@pytest.mark.parametrize("role", sorted(STARTS))
def test_every_member_of_a_text_row_names_each_container_of_the_section_that_holds_it(scenario: Graph, table: RecipeTable, role: str) -> None:
    """Every section: a member whose parent is a container of the section names it, as the first member of that container does."""
    pack = build_pack(scenario, table, role, STARTS[role])
    text = render_text(pack)
    for name, entries in pack.sections.items():
        if not entries or name == "universal":
            continue
        containers = {entry.id for entry in entries if entry.container}
        row = _row(text, name)
        for entry in entries:
            parent = scenario.by_id[entry.id].parent if entry.id in scenario.by_id else None
            if not entry.container and parent in containers:
                assert f"{entry.id} ({parent}" in row, (role, name, entry.id, row)


@pytest.mark.parametrize("role", sorted(STARTS))
def test_the_json_and_the_expanded_pack_are_as_they_were(scenario: Graph, table: RecipeTable, role: str) -> None:
    before = json.loads(BEFORE.read_text(encoding="utf-8"))[role]
    assert pack_to_dict(build_pack(scenario, table, role, STARTS[role])) == before["json"]
    assert render_text(build_pack(scenario, table, role, STARTS[role], expand=True)) == before["expand"]
