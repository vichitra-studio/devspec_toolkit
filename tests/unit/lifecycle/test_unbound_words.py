"""The three facts behind "no binding proves this node" each say what is so (DEVSPEC-245, fix round 2: C1).

(a) The verifier has no binding at all: the words of before.  (b) It has a binding and none proves the node: the
finding names the binding and the node, and gives a ``verify bind`` command that the tool accepts as given once the
two placeholders are filled, and that clears the finding.  (c) A binding names the node at a stage below the one the
node needs: the finding names the binding, its stage and the stage the node needs.

The same words reach ``milestone close --check`` (E811), ``status --milestone``, the release gate (E348) and ``built``
(the reason of E914).  Case (b) is not special to extensions: it is tested on the plain example too.
"""
from __future__ import annotations

import json
import re
import shlex
import shutil
from pathlib import Path
from typing import Any

import pytest

from integration._step_gate_support import apply_delta
from specdev_tools.verify.records import records_folder, write_binding
from unit.graph import _extension
from unit.graph._synth import ROOT
from unit.lifecycle._milestone_support import SECOND_CRITERION, cli_run, ready_host
from unit.lifecycle._record_support import ALPHA, author
from unit.lifecycle._support import MILESTONE
from unit.proof._support import API, CRITERION, FIXTURE, GUARD, INVARIANT, NFR, OTHER_FIXTURE, PASSING, REUSED_BINDING, add_fixture, binding_item, run
from unit.release._support import gate as release_gate
from unit.verify._support import edit_doc

__all__ = ["author"]
pytestmark = pytest.mark.usefixtures("author")

EXPIRED = "tc-confirm-expired-token"
"""The criterion of the example that refines ``CRITERION`` (``ac-password-reset-3``) and lists ``FIXTURE``."""
NO_BINDING = 'its verifier {v} has no binding; bind it with `specdev verify bind {v} --command "<command>" --guard "<regex>"`'
"""The words of case (a), as they were before this round."""
BIND = re.compile(r"`(specdev verify bind [^`]*)`")
LATENCY_FIXTURE, LATENCY_CRITERION, LATENCY_BINDING = "fix-reset-email-latency", "tc-reset-email-latency", "ver-latency"
RETIRED_BINDING = "ver-staged-once"


def _records(host: Path) -> Path:
    return host / "spec" / "extras" / "verification"


def _write_binding(host: Path, item: dict[str, Any]) -> None:
    write_binding(records_folder(str(host / "spec")), str(ROOT), item)


def _close(host: Path) -> dict[str, str]:
    """``milestone close --check`` on *host*: the text of the E811 of each criterion that is not proven."""
    _code, out, err = cli_run(host, "milestone", "close", MILESTONE, "--check", "--json")
    assert out, err
    return {error["node"]: error["message"] for error in json.loads(out)["errors"] if error["code"] == "E811"}


def _run_the_command_given(host: Path, message: str) -> str:
    """Run the one ``verify bind`` command of *message* as it is given, the two placeholders filled; returns the id of the record it wrote."""
    [command] = BIND.findall(message)
    assert '"<command>"' in command and '"<regex>"' in command, command
    words = shlex.split(command.replace("<command>", PASSING).replace("<regex>", GUARD))
    assert words[0] == "specdev"
    before = {path.name: path.read_text(encoding="utf-8") for path in _records(host).glob("ver-*.json")}
    code, out, err = cli_run(host, *words[1:])
    assert code == 0, (command, out, err)
    [written] = [path.stem for path in _records(host).glob("ver-*.json") if before.get(path.name) != path.read_text(encoding="utf-8")]
    return written


def _with_the_extension(host: Path) -> None:
    """Add the database extension to *host*, declared, with the criterion that refines its table and lists the fixture the table names."""
    shutil.copytree(_extension.EXTENSION / "spec" / "extensions", host / "spec" / "extensions")
    for delta in (_extension.DECLARE, _extension.REFINE):
        apply_delta(host, delta, folder=_extension.DELTAS)


# --- (a) the verifier has no binding ------------------------------------------------------------------------------------


def test_a_verifier_with_no_binding_keeps_the_words_it_had_and_the_command_given_binds_it(tmp_path: Path) -> None:
    host = ready_host(tmp_path)
    (_records(host) / f"{REUSED_BINDING}.json").unlink()
    assert _close(host) == {SECOND_CRITERION: f"task-criterion {SECOND_CRITERION}: " + NO_BINDING.format(v=OTHER_FIXTURE)}
    written = _run_the_command_given(host, _close(host)[SECOND_CRITERION])
    assert "has no binding" not in _close(host)[SECOND_CRITERION] and written in _close(host)[SECOND_CRITERION]  # bound, not yet run


# --- (b) the verifier has a binding and none proves the node -----------------------------------------------------------


def test_a_binding_that_does_not_prove_the_obligation_of_an_extension_is_named_and_the_command_given_clears_the_finding(tmp_path: Path) -> None:
    """The reproduction: the fixture is bound for the invariant it verifies; the table of the extension names it and no binding states the table."""
    host = ready_host(tmp_path)
    _with_the_extension(host)
    criterion, table = _extension.CRITERION, _extension.TABLE
    assert _extension.FIXTURE == OTHER_FIXTURE
    message = _close(host)[criterion]
    assert message.startswith(f"task-criterion {criterion}: its verifier {OTHER_FIXTURE} ")
    assert "has no binding" not in message
    assert REUSED_BINDING in message  # it names the binding the verifier has
    assert f"proves {table}" in message and "no binding" in message  # and says that none proves the node the criterion refines
    assert "add one that does with `specdev verify bind" in message and "bind it again" not in message  # the way out of this fact, not of a stage that is too low
    [command] = BIND.findall(message)
    assert f"specdev verify bind {OTHER_FIXTURE} --proves {table} " in command, command
    written = _run_the_command_given(host, message)
    assert written != REUSED_BINDING  # the binding of the invariant is left as it is
    after = _close(host).get(criterion, "")
    assert BIND.findall(after) == [] and "no binding" not in after, after  # the finding is gone: what is left is a run of the new binding
    run(host, [written])
    assert criterion not in _close(host)
    assert SECOND_CRITERION not in _close(host)  # the criterion of the invariant stays proven by its own binding


def test_on_a_spec_with_no_extension_a_binding_that_does_not_prove_the_node_is_named_and_the_command_given_clears_the_finding(tmp_path: Path) -> None:
    """Core only: the binding of the fixture states the API, and the criterion refines the acceptance criterion the fixture verifies too."""
    host = ready_host(tmp_path)
    assert not (host / "spec" / "extensions").exists()
    _write_binding(host, binding_item(ALPHA, proves=(API,)))
    message = _close(host)[EXPIRED]
    assert message.startswith(f"task-criterion {EXPIRED}: its verifier {FIXTURE} ")
    assert "has no binding" not in message
    assert ALPHA in message and f"proves {CRITERION}" in message and "no binding" in message
    [command] = BIND.findall(message)
    assert f"specdev verify bind {FIXTURE} --proves {CRITERION} " in command, command
    written = _run_the_command_given(host, message)
    assert written != ALPHA
    after = _close(host).get(EXPIRED, "")
    assert BIND.findall(after) == [] and "no binding" not in after, after
    run(host, [written])
    assert EXPIRED not in _close(host)


def test_the_words_of_a_binding_that_does_not_prove_the_node_agree_at_the_close_gate_status_and_the_release_gate(tmp_path: Path) -> None:
    host = ready_host(tmp_path)
    _write_binding(host, binding_item(ALPHA, proves=(API,)))
    at_close = _close(host)[EXPIRED]
    said = at_close.removeprefix(f"task-criterion {EXPIRED}: ")
    assert said != at_close and "has no binding" not in said and ALPHA in said and CRITERION in said
    code, out, err = cli_run(host, "status", "--milestone", MILESTONE)
    assert code == 0, err
    assert f"  {EXPIRED} (task task-implement-password-reset-confirm): unbound\n" in out
    assert f"  E811 {at_close}\n" in out
    released = release_gate(host)
    of_the_node = [error.message for error in released.errors if error.code == "E348" and error.node_id == CRITERION]
    assert len(of_the_node) == 1 and of_the_node[0].endswith(f"{CRITERION}: {said}"), of_the_node
    assert [error.message for error in released.errors if "has no binding" in error.message and FIXTURE in error.message] == []


def test_a_verifier_that_proves_no_node_of_the_obligation_is_given_no_bind_command(tmp_path: Path) -> None:
    """The only verifier of the criterion verifies another node: no ``verify bind`` of it can prove the refined node, so none is given.

    (DEVSPEC-342: a listed verifier that can prove none of the refined nodes is asked only when no listed verifier can prove the node.)
    """
    host = ready_host(tmp_path)
    edit_doc(host, "14_roadmap.json", lambda doc: doc["milestones"][0]["tasks"][0]["acceptance_criteria"][0].update(verified_by=[OTHER_FIXTURE]))
    message = _close(host)[EXPIRED]
    of_the_other = [part for part in message.split("; task-criterion ") if f"its verifier {OTHER_FIXTURE} " in part]
    assert len(of_the_other) == 1 and "has no binding" not in of_the_other[0], message
    assert REUSED_BINDING in of_the_other[0] and f"proves {CRITERION}" in of_the_other[0]
    assert "verify bind" not in of_the_other[0], message  # every bind of it for this node is refused (E331), so none is offered
    assert "`specdev node " in of_the_other[0] and "shows what it proves and its bindings" in of_the_other[0], message  # where to look, in the place of a command


def test_a_bind_that_the_tool_refuses_is_not_offered(tmp_path: Path) -> None:
    """The node is stated, with another, by a binding whose environment is out of scope: a binding of the node alone is refused (E333), so none is offered."""
    host = ready_host(tmp_path)
    edit_doc(host, "08_fixtures.json", lambda doc: doc["fixtures"][0]["verifies"].append(INVARIANT))
    _write_binding(host, binding_item(ALPHA, proves=(INVARIANT,)))
    _write_binding(host, binding_item(RETIRED_BINDING, proves=(CRITERION, API), stage="staging"))
    edit_doc(host, "02a_delivery_baseline.json", lambda doc: doc["environments"]["staging"].update(scope="out", scope_reason="not shipped"))
    message = _close(host)[EXPIRED]
    assert f"its verifier {FIXTURE} has the binding {ALPHA}" in message and f"proves {CRITERION}" in message and "has no binding" not in message
    assert "verify bind" not in message, message
    code, _out, err = cli_run(host, "verify", "bind", FIXTURE, "--proves", CRITERION, "--command", PASSING, "--guard", GUARD)
    assert code == 1 and "E333" in err and RETIRED_BINDING in err, err  # the command that is not offered is one the tool refuses


# --- (c) a binding names the node below the stage the node needs -------------------------------------------------------


def test_a_binding_below_the_stage_the_node_needs_is_named_with_its_stage_and_the_stage_needed(tmp_path: Path) -> None:
    host = ready_host(tmp_path)
    add_fixture(host, fixture_id=LATENCY_FIXTURE, verifies=[NFR])
    edit_doc(host, "14_roadmap.json", lambda doc: doc["milestones"][0]["tasks"][0]["acceptance_criteria"].append({
        "criterion_id": LATENCY_CRITERION, "text": "The reset email is delivered within the latency the NFR states.", "refines": [NFR], "verified_by": [LATENCY_FIXTURE],
    }))
    _write_binding(host, binding_item(LATENCY_BINDING, verifier=LATENCY_FIXTURE, proves=(NFR,), stage="dev"))  # the NFR needs staging
    message = _close(host)[LATENCY_CRITERION]
    assert message.startswith(f"task-criterion {LATENCY_CRITERION}: its verifier {LATENCY_FIXTURE} ")
    assert "has no binding" not in message
    assert f"binding {LATENCY_BINDING} at stage dev" in message and f"{NFR} needs stage staging" in message, message
    assert "bind it again at that stage with `specdev verify bind" in message and "add one that does" not in message, message
    assert _run_the_command_given(host, message) == LATENCY_BINDING  # the command given writes that binding again, at the stage its node needs
    assert json.loads((_records(host) / f"{LATENCY_BINDING}.json").read_text(encoding="utf-8"))["records"][0]["stage"] == "staging"
    assert LATENCY_CRITERION not in _close(host)  # a staging binding does not hold the close up


def test_the_invariant_of_the_example_is_not_touched_by_the_other_cases(tmp_path: Path) -> None:
    """The control: the ready example has no criterion that is not proven."""
    host = ready_host(tmp_path)
    assert _close(host) == {} and INVARIANT in (_records(host) / f"{REUSED_BINDING}.json").read_text(encoding="utf-8")
