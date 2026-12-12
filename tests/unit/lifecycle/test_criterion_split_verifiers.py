"""A criterion that refines two nodes and lists a verifier for each (DEVSPEC-342).

On the ready example the criterion ``tc-confirm-expired-token`` refines ``ac-password-reset-3`` and, here, the invariant
``inv-reset-token-single-use`` too; it lists ``fix-password-reset-expired-token`` (it verifies the acceptance criterion)
and ``fix-password-reset-reused-token`` (it verifies the invariant), each bound, run and passing for its own node.

The rule is the one E745 applies at spec time: for each refined node, the listed verifiers that can prove it
(``validation.graph_checks.refinement.can_prove``) must be proven for it.  A listed verifier that can prove none of the
refined nodes is not asked; a refined node that no listed verifier can prove keeps the criterion unproven, with the
words of before when a listed verifier falls short and with the words of E745 when they all stand; a criterion that refines nothing asks each verifier for any node, as before.  The step gate (E745), the
close gate (E811), ``status --milestone`` and the release gate (E348) read the one predicate.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from specdev_tools.graph.model import Node
from specdev_tools.validation.graph_checks import refinement
from specdev_tools.verify.records import records_folder, write_binding
from unit.graph._synth import ROOT
from unit.lifecycle._milestone_support import SECOND_CRITERION, cli_run, ready_host
from unit.lifecycle._record_support import ALPHA, author
from unit.lifecycle._support import MILESTONE
from unit.proof._support import API, CRITERION, FIXTURE, INVARIANT, OTHER_FIXTURE, REUSED_BINDING, add_fixture, attest, binding_item, run
from unit.release._support import gate as release_gate
from unit.verify._support import edit_doc

__all__ = ["author"]
pytestmark = pytest.mark.usefixtures("author")

EXPIRED = "tc-confirm-expired-token"
TASK = "task-implement-password-reset-confirm"
FAILING = "exit 3"
REFINED = re.compile(rf"task criterion {EXPIRED} refines (\S+) but ")
API_FIXTURE = "fix-password-reset-confirm-api"
MANUAL_FIXTURE = "fix-password-reset-confirm-by-hand"
OF_FIXTURE = {FIXTURE: (ALPHA, (CRITERION, API)), OTHER_FIXTURE: (REUSED_BINDING, (INVARIANT,))}
"""The binding of each fixture on the ready example and what it proves."""
NOT_PROVING = (
    "task-criterion {c}: its verifier {v} has the binding {b}, but no binding of {v} proves {o}; "
    "`specdev node {v}` shows what it proves and its bindings"
)
"""The words of before for a verifier asked for a node it has no binding of and cannot be bound for (``test_unbound_words``, case b)."""


def _records(host: Path) -> Path:
    return host / "spec" / "extras" / "verification"


def _close(host: Path) -> dict[str, str]:
    """``milestone close --check`` on *host*: the text of the E811 of each criterion that is not proven."""
    _code, out, err = cli_run(host, "milestone", "close", MILESTONE, "--check", "--json")
    assert out, err
    return {error["node"]: error["message"] for error in json.loads(out)["errors"] if error["code"] == "E811"}


def _e745_words(host: Path) -> list[str]:
    """The text of each E745 finding of ``spec-check`` about ``EXPIRED``."""
    _code, out, err = cli_run(host, "spec-check", str(host / "spec"), "--json")
    assert out, err
    return [error["message"] for error in json.loads(out)["errors"] if error["code"] == "E745" and error.get("node_id") == EXPIRED]


def _e745(host: Path) -> list[str]:
    """The refined node of each E745 finding of ``spec-check`` about ``EXPIRED``."""
    return [REFINED.match(message).group(1) for message in _e745_words(host)]


UNCOVERED = (
    "task criterion {c} refines {o} but none of its verifiers ({v}) verifies {o}, a node that contains it or a node it contains "
    "(for a threat or an edge case: one of its mitigations or a verifier of one); add a verifier that does"
)
"""The cause when no listed verifier can prove a refined node and every listed one stands (R2 #3): the words of E745 for the pair, not "has no verifier", since a fixture verifies the node."""


def _criterion(host: Path, edit) -> None:
    edit_doc(host, "14_roadmap.json", lambda doc: edit(doc["milestones"][0]["tasks"][0]["acceptance_criteria"][0]))


def _split(host: Path) -> Path:
    """The scenario: ``EXPIRED`` refines the acceptance criterion and the invariant and lists a fixture for each."""
    def both(criterion: dict) -> None:
        assert criterion["criterion_id"] == EXPIRED and criterion["refines"] == [CRITERION] and criterion["verified_by"] == [FIXTURE]
        criterion["refines"].append(INVARIANT)
        criterion["verified_by"].append(OTHER_FIXTURE)
    _criterion(host, both)
    return host


def _fail(host: Path, fixture: str) -> str:
    """Bind *fixture* again with a failing command and run it: its evidence fails.  Returns its binding."""
    binding_id, proves = OF_FIXTURE[fixture]
    write_binding(records_folder(str(host / "spec")), str(ROOT), binding_item(binding_id, verifier=fixture, proves=proves, commands=(FAILING,)))
    run(host, [binding_id])
    return binding_id


def _drop_evidence(host: Path, fixture: str) -> str:
    """Delete the evidence the run of the binding of *fixture* wrote: it has none.  Returns its binding."""
    binding_id, _proves = OF_FIXTURE[fixture]
    written = [path for path in _records(host).glob("evd-*.json") if binding_id in path.read_text(encoding="utf-8")]
    assert written, binding_id
    for path in written:
        path.unlink()
    return binding_id


# --- the scenario --------------------------------------------------------------------------------------------------------


def test_a_criterion_whose_verifiers_split_its_refined_nodes_is_proven_at_close_in_status_and_at_release(tmp_path: Path) -> None:
    host = _split(ready_host(tmp_path))
    assert _e745(host) == []  # the step gate: each refined node has a listed verifier that can prove it
    assert EXPIRED not in _close(host)
    code, out, err = cli_run(host, "status", "--milestone", MILESTONE)
    assert code == 0, err
    assert f"  {EXPIRED} (task {TASK}): proven\n" in out, out
    assert "E811" not in out, out
    released = release_gate(host)  # it proves the obligations, not the task criterion: nothing about the criterion or the two nodes
    assert [error.message for error in released.errors if error.code in ("E347", "E348") and error.node_id in (EXPIRED, CRITERION, INVARIANT)] == []


@pytest.mark.parametrize("fixture", [FIXTURE, OTHER_FIXTURE])
def test_a_verifier_of_one_refined_node_with_failing_evidence_still_fails_the_criterion(tmp_path: Path, fixture: str) -> None:
    host = _split(ready_host(tmp_path))
    binding_id = _fail(host, fixture)
    message = _close(host)[EXPIRED]
    assert message == f"task-criterion {EXPIRED}: binding {binding_id} has no valid evidence (NONZERO_EXIT): the commands failed; fix it, then run `specdev verify run {binding_id} --stage dev`", message
    other = next(name for name in OF_FIXTURE if name != fixture)
    assert OF_FIXTURE[other][0] not in message and other not in message  # the verifier of the other node is proven for it
    code, out, _err = cli_run(host, "status", "--milestone", MILESTONE)
    assert f"  {EXPIRED} (task {TASK}): unproven\n" in out and f"  E811 {message}\n" in out, out
    node = CRITERION if fixture == FIXTURE else INVARIANT
    released = [(error.code, error.node_id) for error in release_gate(host).errors if error.code in ("E347", "E348") and error.node_id in (EXPIRED, CRITERION, INVARIANT)]
    assert released == [("E347", node)], released  # the release gate agrees: the node of the failing fixture, and only it


@pytest.mark.parametrize("fixture", [FIXTURE, OTHER_FIXTURE])
def test_a_verifier_of_one_refined_node_with_no_evidence_still_fails_the_criterion(tmp_path: Path, fixture: str) -> None:
    host = _split(ready_host(tmp_path))
    binding_id = _drop_evidence(host, fixture)
    message = _close(host)[EXPIRED]
    assert message == f"task-criterion {EXPIRED}: binding {binding_id} has no valid evidence (NO_EVIDENCE): no run has written evidence for it; run `specdev verify run {binding_id} --stage dev`", message


# --- the negative cases -------------------------------------------------------------------------------------------------


def test_a_listed_verifier_that_can_prove_none_of_the_refined_nodes_is_not_asked(tmp_path: Path) -> None:
    """``EXPIRED`` refines only the acceptance criterion and lists the fixture of the invariant too, whose evidence fails: it proves nothing the criterion claims."""
    host = ready_host(tmp_path)
    _criterion(host, lambda criterion: criterion["verified_by"].append(OTHER_FIXTURE))
    _fail(host, OTHER_FIXTURE)
    assert _e745(host) == []
    closing = _close(host)
    assert EXPIRED not in closing, closing[EXPIRED]
    assert SECOND_CRITERION in closing  # the criterion the fixture does prove is not proven: the failure is seen where it counts


def test_a_refined_node_that_no_listed_verifier_can_prove_keeps_the_criterion_unproven_with_the_words_of_before(tmp_path: Path) -> None:
    """``EXPIRED`` refines the invariant too and lists only the fixture of the acceptance criterion."""
    host = ready_host(tmp_path)
    _criterion(host, lambda criterion: criterion["refines"].append(INVARIANT))
    assert _e745(host) == [INVARIANT]
    assert _close(host)[EXPIRED] == NOT_PROVING.format(c=EXPIRED, v=FIXTURE, b=ALPHA, o=INVARIANT)


def test_a_refined_node_that_no_listed_verifier_can_prove_asks_every_listed_verifier_as_before(tmp_path: Path) -> None:
    """The invariant is refined and its fixture is not listed; a third fixture, with no binding, that verifies the API (no refined node) is: both listed verifiers are asked for the invariant."""
    host = ready_host(tmp_path)
    add_fixture(host, fixture_id=API_FIXTURE, verifies=[API])
    _criterion(host, lambda criterion: (criterion["refines"].append(INVARIANT), criterion["verified_by"].append(API_FIXTURE)))
    assert _e745(host) == [INVARIANT]
    assert _close(host)[EXPIRED] == "; ".join((
        NOT_PROVING.format(c=EXPIRED, v=FIXTURE, b=ALPHA, o=INVARIANT),
        f'task-criterion {EXPIRED}: its verifier {API_FIXTURE} has no binding; bind it with `specdev verify bind {API_FIXTURE} --command "<command>" --guard "<regex>"`',
    ))


def test_a_criterion_that_refines_nothing_asks_each_verifier_for_any_node(tmp_path: Path) -> None:
    """A criterion with ``removes`` and no ``refines``: the failing evidence of either listed verifier fails it, as before."""
    host = ready_host(tmp_path)

    def removes(criterion: dict) -> None:
        del criterion["refines"]
        criterion["removes"] = ["fr-retired-thing"]
        criterion["verified_by"].append(OTHER_FIXTURE)
    _criterion(host, removes)
    assert EXPIRED not in _close(host)
    binding_id = _fail(host, OTHER_FIXTURE)
    assert binding_id in _close(host)[EXPIRED]


# --- one predicate ------------------------------------------------------------------------------------------------------


def test_the_step_gate_and_the_close_gate_read_one_predicate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Change the answer of ``can_prove`` for one pair (the fixture of the invariant, the invariant): both gates change."""
    host = _split(ready_host(tmp_path))
    assert _e745(host) == [] and EXPIRED not in _close(host)
    original = refinement.can_prove

    def but_not_this_pair(graph, verifier: Node, obligation: Node, *args, **kwargs) -> bool:
        if verifier.id == OTHER_FIXTURE and obligation.id == INVARIANT:
            return False
        return original(graph, verifier, obligation, *args, **kwargs)

    monkeypatch.setattr(refinement, "can_prove", but_not_this_pair)
    assert _e745(host) == [INVARIANT]
    message = _close(host)[EXPIRED]
    assert NOT_PROVING.format(c=EXPIRED, v=FIXTURE, b=ALPHA, o=INVARIANT) in message, message


def test_a_refined_node_no_listed_verifier_can_prove_is_not_proven_even_when_a_binding_of_a_listed_verifier_names_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The predicate says the fixture cannot prove the acceptance criterion, its binding names it and passes: the step gate and the close gate both refuse it."""
    host = ready_host(tmp_path)
    assert _e745(host) == [] and EXPIRED not in _close(host)
    original = refinement.can_prove

    def not_the_criterion(graph, verifier: Node, obligation: Node, *args, **kwargs) -> bool:
        return False if (verifier.id, obligation.id) == (FIXTURE, CRITERION) else original(graph, verifier, obligation, *args, **kwargs)

    monkeypatch.setattr(refinement, "can_prove", not_the_criterion)
    assert _e745(host) == [CRITERION]
    assert [_close(host)[EXPIRED]] == _e745_words(host)  # one predicate, one cause: the close gate gives the words of the step gate


def test_an_attested_manual_fixture_that_cannot_prove_the_refined_node_does_not_prove_the_criterion(tmp_path: Path) -> None:
    """The same case on a spec as written: a manual fixture of the API, attested, is the only verifier of the criterion (an attestation names no node)."""
    host = ready_host(tmp_path)
    add_fixture(host, fixture_id=MANUAL_FIXTURE, verifies=[API], mode="manual")
    _criterion(host, lambda criterion: criterion.update(verified_by=[MANUAL_FIXTURE]))
    attest(host, MANUAL_FIXTURE)
    assert _e745(host) == [CRITERION]
    words = UNCOVERED.format(c=EXPIRED, o=CRITERION, v=MANUAL_FIXTURE)
    assert _close(host)[EXPIRED] == words and _e745_words(host) == [words]
