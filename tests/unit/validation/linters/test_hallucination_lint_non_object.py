"""The hallucination lint reads a file whose top level is no JSON object without a crash (DEVSPEC-362).

``07_nfrs.json`` as a JSON array crashed ``validate-all`` in the lint's NFR loader.  The lint skips a file it cannot
read as an object, as it skips one that is no JSON (W570 ``GRACEFUL_SKIP``); the file keeps its one finding from the
file validator (``invalid_document_root_type``).
"""
from __future__ import annotations

import io
import json
import shutil
from contextlib import redirect_stderr
from pathlib import Path

import pytest

from specdev_tools.validation.hallucination_lint import lint_hallucinations
from specdev_tools.validation.validate import validate_dir

ROOT = Path(__file__).resolve().parents[4]
EXAMPLE_SPEC = ROOT / "tests" / "fixtures" / "graph_example" / "spec"
NOT_AN_OBJECT = ("[1]", "[]", '"nfrs"', "3")
"""Top levels that are JSON but no object."""


@pytest.mark.parametrize("text", NOT_AN_OBJECT)
def test_validate_all_gives_the_07_that_is_no_object_its_one_finding_and_does_not_crash(tmp_path: Path, text: str) -> None:
    spec = tmp_path / "spec"
    shutil.copytree(EXAMPLE_SPEC, spec)
    (spec / "07_nfrs.json").write_text(text, encoding="utf-8")
    found = validate_dir(str(ROOT), str(spec), spec_root=str(spec))
    # Its one finding: the lint skips the NFR check without a note, since the file is there and the file validator
    # reports it (RR3 #8: no "07_nfrs.json_absent" for a file that is present); no linter reads it as a step file.
    assert [error.message for error in found if "07_nfrs.json" in error.message] == [
        f"07_nfrs.json: invalid_document_root_type expected=object got={type(json.loads(text)).__name__}",
    ]


@pytest.mark.parametrize("text", (*NOT_AN_OBJECT, '{"nfrs": 3}', '{"nfrs": "nfr-a"}'))
def test_the_lint_skips_the_nfr_check_when_07_cannot_be_read_as_a_list_of_nfrs(tmp_path: Path, text: str) -> None:
    spec = tmp_path / "spec"
    spec.mkdir()
    (spec / "07_nfrs.json").write_text(text, encoding="utf-8")
    (spec / "09_impl_plan.json").write_text(json.dumps({"nfr_refs": ["nfr-anything"]}), encoding="utf-8")
    messages = [error.message for error in lint_hallucinations(str(spec), repo_root=str(ROOT))]
    # skipped in silence: the file is present, and the file validator reports what is wrong with it (RR3 #8)
    assert not [message for message in messages if "GRACEFUL_SKIP nfr_refs" in message or "UNRESOLVED_NFR_REF" in message], messages


@pytest.mark.parametrize("text", ("[]", '"npm"'))
def test_a_command_prefix_allowlist_that_is_no_object_warns_and_keeps_the_defaults(tmp_path: Path, text: str) -> None:
    spec = tmp_path / "spec"  # the toolkit root is the temporary folder, as in the lint's own allowlist tests
    canon = spec / "canon"
    canon.mkdir(parents=True)
    allowlist = canon / "command_prefixes.json"
    allowlist.write_text(text, encoding="utf-8")
    stderr = io.StringIO()
    with redirect_stderr(stderr):
        lint_hallucinations(str(spec), repo_root=str(tmp_path), project_canon_dir=str(canon))
    assert "warning: hallucination-lint ignored canon/command_prefixes.json: it must be a JSON object" in stderr.getvalue()
    assert str(allowlist) not in stderr.getvalue()  # named relative to the spec folder (RR3 #5)
