"""A 1.1.1 host with an extension, through the migration to a clear step gate of step 13 (R3 #5): the whole move, from the texts.

The host is the invented mini host (``tests/fixtures/migration/mini_host_1_1_1``, a git copy) with what a 1.1.1 author
wrote for an extension: an entry of the manifest with every field 1.1.1 required and no ``justified_by``, and the data
file at the top of ``spec/``, holding an open item of the 1.1.1 shape.  No schema file: 1.1.1 registered none.

Every command is the one ``docs/developers/workflows/workflow_migrate_1_2_0.md`` gives (the two stages, then "Step 13:
the files and the links of an extension", its four moves), typed from the host root with the root flags the text gives.
Each expectation is a sentence of that text, written before the run:

* ``align apply --auto`` "leaves the entries of the manifest and the data files of the extensions as they were";
* the step gate then reports the entry: the missing ``justified_by``, no schema, no file (the data file at the old place
  named as that file), and the prose mention (E752);
* move 1: the prose-id proposer lists the id with the field that takes it; ``json patch --id`` writes the field and its
  lock entry; the reworded text names no id; ``triage --resolve`` closes the item;
* move 2: the data file moved, the old-place line is gone, and its open item is counted (W630);
* move 3: with the schema file written (as prompt 13's rules ask: the step base, ``unevaluatedProperties: false``) the
  data file is judged by it: the four fields of the step base a 1.1.1 data file lacks are each refused, the one
  ``json patch --batch`` the text gives adds them, and the 1.1.1 item is refused (``'about' is a required property``);
* move 4: ``json delete --id`` removes the item, and ``spec-check --step 13`` ends ``RESULT: CLEAR``.

Move 2 makes the folder first (``mkdir -p spec/extensions``, as the text says): a 1.1.1 host has none, and ``git mv``
into a folder that does not exist fails.
"""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from integration._extension_life import REPO, Done, read, specdev, write
from unit.migration._support import git, make_host

ENTRY = "ext-01-barcode-labels"
OLD_PLACE, NEW_PLACE = "ext_01_barcode_labels.json", "extensions/ext_01_barcode_labels.json"
SCHEMA_PLACE = "extensions/ext_01_barcode_labels.schema.json"
MANIFEST = "13_extension_manifest.json"
FR = "fr-checkout-tool"
ITEM = "amb-label-size"
LABEL = {"id": "cn:core:governance_label:mandatory", "kind": "governance_label", "version": "1.0.0"}
SECTIONS = ["label_formats", "printers", "validation_rules"]
ENTRY_1_1_1 = {
    "extension_id": ENTRY,
    "title": "Barcode Labels",
    "area_of_concern": "Hardware",
    "justification": f"The desk app prints a barcode label for every tool; {FR} needs the label format and no core step describes a print layout.",
    "required_schema_sections": SECTIONS,
    "schema_design_guidelines": "Reuse vc:core:atoms#kebabId for label ids. Include validation_rules that a test can verify.",
    "governance_label_ref": LABEL,
}
DATA_1_1_1 = {
    "$schema": f"vc:{ENTRY}",
    "label_formats": [{"format_id": "lbl-tool", "width_mm": 50, "height_mm": 25}],
    "printers": [{"printer_id": "prn-desk", "model": "Desk printer"}],
    "validation_rules": [{"rule_id": "vr-one-label", "check": "Check that one label is printed per tool."}],
    "ambiguities": [{"id": ITEM, "description": "Which label size?", "severity": "medium", "status": "open", "impact": ["spec/04_functional_requirements.json"]}],
}
SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"vc:{ENTRY}",
    "title": "Barcode labels",
    "type": "object",
    "allOf": [{"$ref": "vc:core:step-base"}],
    "unevaluatedProperties": False,
    "required": SECTIONS,
    "properties": {
        **{section: {"type": "array", "items": {"type": "object"}} for section in SECTIONS},
        "ambiguities": {"$ref": "vc:core:collections#ambiguityList"},
    },
}
"""Move 3: a schema written to prompt 13's rules (the step base, ``unevaluatedProperties: false``) that declares no kind
("its data file is validated and none of its items is a node"), with the list of open items declared as the text says."""
STEP_BASE = ["id", "owner", "created_at", "canonical_refs_used"]
STEP_BASE_OPS = [
    {"op": "patch", "path": ".id", "value": "ext-barcode-labels"},
    {"op": "patch", "path": ".owner", "value": "product"},
    {"op": "patch", "path": ".created_at", "value": "2026-12-03T00:00:00Z"},
    {"op": "patch", "path": ".canonical_refs_used", "value": []},
]
"""Move 3: the operations the text gives for the four fields of the step base, with values of this host."""
REWORDED = "The desk app prints a barcode label for every tool; the checkout requirement needs the label format and no core step describes a print layout."


@dataclass
class Life:
    host: Path
    runs: dict[str, Done] = field(default_factory=dict)
    seen: dict[str, object] = field(default_factory=dict)

    def __call__(self, name: str, *argv: str, git_root_only: bool = False) -> Done:
        """A command of the texts: ``align`` takes ``--repo-root`` and ``--git-root`` (no ``--spec-root``), the others all three."""
        assert name not in self.runs
        self.runs[name] = done = specdev(self.host, *argv, "--git-root", ".", roots=REPO) if git_root_only else specdev(self.host, *argv)
        return done


def _gate(life: Life, name: str) -> Done:
    return life(name, "spec-check", "spec", "--step", "13")


def _own_lines(done: Done) -> list[str]:
    """The finding lines of the step gate whose step is 13 (blocking and warnings), each on one line."""
    return [" ".join(line.split()) for line in done.out.splitlines() if "[13 own]" in line]


@pytest.fixture(scope="module")
def life(tmp_path_factory: pytest.TempPathFactory) -> Life:
    host = make_host(tmp_path_factory.mktemp("migration"))
    manifest = read(host / "spec" / MANIFEST)
    manifest["extension_decision"] = {"status": "extensions-required", "rationale": "The desk prints a label for every tool; no core step describes a print layout."}
    manifest["extensions"] = [ENTRY_1_1_1]
    manifest["canonical_refs_used"] = [LABEL]
    write(host / "spec" / MANIFEST, manifest)
    write(host / "spec" / OLD_PLACE, DATA_1_1_1)
    git(host, "add", "-A")
    git(host, "commit", "-q", "-m", "a 1.1.1 host with an extension")
    life = Life(host)
    # the two stages: the mechanical run and its one commit
    life("apply", "align", "apply", "spec", "--auto", git_root_only=True)
    life.seen["manifest after apply"] = read(host / "spec" / MANIFEST)["extensions"]
    life.seen["data after apply"] = read(host / "spec" / OLD_PLACE)
    git(host, "add", "spec")
    git(host, "commit", "-q", "--no-verify", "-m", "Migrate the spec to toolkit v1.2.0")
    _gate(life, "gate after apply")
    # move 1: justified_by
    life("propose", "align", "propose", "spec", "--kind", "prose-ids", git_root_only=True)
    life("triage", "align", "triage", "spec", "--step", "13", git_root_only=True)
    life("justified_by", "json", "patch", "--id", ENTRY, ".justified_by", json.dumps([FR]))
    life("reword", "json", "patch", "--id", ENTRY, ".justification", json.dumps(REWORDED))
    item = next(entry["id"] for entry in read(host / "spec" / "extras" / "migration" / "worklist.json")["items"] if entry["about"] == ENTRY)
    life("resolve", "align", "triage", "spec", "--resolve", item, "--note", f"linked {FR} in justified_by; reworded the justification", git_root_only=True)
    _gate(life, "gate after move 1")
    # move 2: the data file to the extensions folder (the folder made first, as the text says)
    (host / "spec" / "extensions").mkdir()
    life.seen["git mv"] = subprocess.run(["git", "-C", str(host), "mv", f"spec/{OLD_PLACE}", f"spec/{NEW_PLACE}"], capture_output=True, text=True).returncode
    _gate(life, "gate after move 2")
    # move 3: the schema file, then the four fields of the step base in one write
    write(host / "spec" / SCHEMA_PLACE, SCHEMA)
    _gate(life, "gate after the schema")
    write(host / "step_base_ops.json", STEP_BASE_OPS)
    life("step base", "json", "patch", f"spec/{NEW_PLACE}", "--batch", "step_base_ops.json")
    _gate(life, "gate after move 3")
    # move 4: the open item
    life("delete", "json", "delete", "--id", ITEM)
    _gate(life, "gate after move 4")
    return life


def test_the_mechanical_stage_leaves_the_entry_and_the_data_file_as_they_were(life: Life) -> None:
    assert life.runs["apply"].code == 0, life.runs["apply"].text[-2000:]
    assert life.seen["manifest after apply"] == [ENTRY_1_1_1]
    assert life.seen["data after apply"] == DATA_1_1_1


def test_the_step_gate_then_reports_the_entry_on_the_lines_the_text_gives(life: Life) -> None:
    done = life.runs["gate after apply"]
    lines = _own_lines(done)
    assert done.code == 1 and "RESULT: BLOCKED" in done.out
    assert len(lines) == 4, lines
    assert any("E520" in line and "'justified_by' is a required property" in line for line in lines)
    assert any("E520" in line and f"Extension '{ENTRY}' has no schema: expected {SCHEMA_PLACE}" in line for line in lines)
    assert any(
        "E520" in line and f"Extension '{ENTRY}' has no file: expected {NEW_PLACE}" in line and f"the file {OLD_PLACE} at the top of the spec folder, where 1.1.1 kept it, is that file" in line
        for line in lines
    )
    assert any("E752" in line and f"mentions the id {FR} in its text at justification" in line for line in lines)


def test_move_1_writes_justified_by_with_its_lock_entry_and_clears_the_two_lines_of_the_entry_text(life: Life) -> None:
    triage = life.runs["triage"].said
    assert "the declared field justified_by of extension accepts the kind fr" in triage
    assert f"lock entry written: {ENTRY}.justified_by -> {FR}" in life.runs["justified_by"].out
    assert life.runs["reword"].code == 0 and life.runs["resolve"].code == 0 and "resolved" in life.runs["resolve"].out
    lines = _own_lines(life.runs["gate after move 1"])
    assert not any("justified_by" in line or "E752" in line for line in lines), lines
    assert len(lines) == 2  # no schema, no file: moves 2 and 3


def test_move_2_moves_the_file_and_its_open_item_is_counted(life: Life) -> None:
    assert life.seen["git mv"] == 0
    lines = _own_lines(life.runs["gate after move 2"])
    assert not any("where 1.1.1 kept it" in line for line in lines), lines
    assert any("W630" in line and f"1 legacy open item in {NEW_PLACE} (ambiguities)" in line for line in lines), lines
    # one cause, one finding: the schema still missing is the entry's "has no schema" alone, not also an E520 on the data file
    assert [line for line in lines if "E520" in line] == [next(line for line in lines if f"Extension '{ENTRY}' has no schema" in line)], lines
    assert len(lines) == 2, lines


def test_move_3_the_schema_asks_the_step_base_fields_and_the_batch_the_text_gives_adds_them(life: Life) -> None:
    lines = _own_lines(life.runs["gate after the schema"])
    for name in STEP_BASE:
        assert any("E520" in line and f"{NEW_PLACE}:: '{name}' is a required property" in line for line in lines), (name, lines)
    assert life.runs["step base"].code == 0, life.runs["step base"].text
    after = _own_lines(life.runs["gate after move 3"])
    assert not any("is a required property" in line and "ambiguities" not in line for line in after), after
    assert {name: read(life.host / "spec" / NEW_PLACE)[name] for name in STEP_BASE} == {op["path"][1:]: op["value"] for op in STEP_BASE_OPS}


def test_move_3_judges_the_data_file_by_its_schema_and_refuses_the_item_of_the_1_1_1_shape(life: Life) -> None:
    lines = _own_lines(life.runs["gate after move 3"])
    assert not any("has no schema" in line or "schema_not_found" in line for line in lines), lines
    assert any("E520" in line and "ambiguities/0: 'about' is a required property" in line for line in lines), lines


def test_move_4_deletes_the_item_and_the_step_gate_of_13_is_clear(life: Life) -> None:
    assert f"deleted {ITEM} ({NEW_PLACE} .ambiguities[0])" in life.runs["delete"].out
    done = life.runs["gate after move 4"]
    assert _own_lines(done) == [] and done.code == 0 and "RESULT: CLEAR" in done.out, done.out[-3000:]
