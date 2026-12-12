"""A host parent obligation is built through its nested children, and a parked one needs no use (R3 #7): design 5.3 and 5.4 for the policy and the clauses of the life.

Design 5.3: an obligation is built "when a closed milestone's task criterion refines it with a matching content hash, or
when all its in-scope children are built.  One refined child is not enough"; 5.4: a child with ``scope`` ``later`` or
``out`` need not be built.  The policy ``pol-reset-token-validity`` of ``tests/fixtures/extension_life`` holds three
clauses: two in scope, ``cl-token-bound-to-one-account`` at ``scope: later``.  No criterion refines the policy here; a
closed milestone's criteria refine clauses only.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from specdev_tools.trace.lockfile import read_lock
from specdev_tools.validation.graph_checks.built import BuiltState, compute_built
from specdev_tools.validation.graph_checks.context import GraphCheckContext
from specdev_tools.validation.graph_checks.no_dangling import check_no_dangling
from unit.graph._synth import ROOT
from unit.proof._closed import accept, add_milestone, closed_example, criterion
from unit.verify._support import edit_doc, graph_of

LIFE = ROOT / "tests" / "fixtures" / "extension_life"
POLICY, EXPIRES, ONCE = "pol-reset-token-validity", "cl-token-expires-after-lifetime", "cl-token-single-redemption"
POLICY_FILE = "extensions/ext_01_reset_token_policy.json"


def _life_host(tmp_path: Path) -> Path:
    """The closed worked example with the two extensions of the life declared and every link accepted."""
    host = closed_example(tmp_path)
    shutil.copytree(LIFE / "spec" / "extensions", host / "spec" / "extensions")
    entries = json.loads((LIFE / "manifest_entries.json").read_text(encoding="utf-8"))
    edit_doc(host, "13_extension_manifest.json", lambda manifest: manifest.update({key: entries[key] for key in ("extension_decision", "extensions", "canonical_refs_used")}))
    accept(host)
    return host


def _refine_in_a_closed_milestone(host: Path, *clauses: str) -> None:
    add_milestone(host, "ms-clauses", [criterion(f"tc-clause-{n}", refines=[clause], verified_by=["fix-password-reset-expired-token"]) for n, clause in enumerate(clauses)], done=True)


def _built(host: Path, node_id: str) -> tuple[BuiltState, tuple[str, ...]]:
    spec = str(host / "spec")
    ctx = GraphCheckContext.from_graph(graph_of(host), read_lock(spec), str(ROOT), git_root=str(host), spec_root=spec)
    result = compute_built(ctx)[node_id]
    return result.state, tuple(result.via)


def test_the_policy_is_built_when_every_in_scope_clause_is_and_the_later_clause_is_not_waited_for(tmp_path: Path) -> None:
    host = _life_host(tmp_path)
    _refine_in_a_closed_milestone(host, EXPIRES, ONCE)
    assert _built(host, POLICY) == (BuiltState.BUILT, (EXPIRES, ONCE))


def test_one_refined_clause_is_not_enough(tmp_path: Path) -> None:
    host = _life_host(tmp_path)
    _refine_in_a_closed_milestone(host, EXPIRES)
    assert _built(host, POLICY) == (BuiltState.NOT_BUILT, (ONCE,))


def _park_once(document: dict) -> None:
    """Set the clause of single redemption to `scope: out`, with its reason."""
    clause = next(found for found in document["policies"][0]["clauses"] if found["clause_id"] == ONCE)
    clause.update(scope="out", scope_reason="The single redemption is enforced by the invariant of step 06, not by this policy.")


def test_a_clause_set_to_scope_out_is_not_waited_for(tmp_path: Path) -> None:
    host = _life_host(tmp_path)
    edit_doc(host, POLICY_FILE, _park_once)
    accept(host)
    _refine_in_a_closed_milestone(host, EXPIRES)
    assert _built(host, POLICY) == (BuiltState.BUILT, (EXPIRES,))


# --- use (design 5.4: an obligation at `scope: out` needs no use itself) ------------------------------------------------


def _dangling(host: Path) -> set[str]:
    spec = str(host / "spec")
    ctx = GraphCheckContext.from_graph(graph_of(host), read_lock(spec), str(ROOT), git_root=str(host), spec_root=spec)
    return {error.node_id for error in check_no_dangling(ctx, "merge")}


def test_a_clause_set_to_scope_out_needs_no_use_and_an_in_scope_one_still_does(tmp_path: Path) -> None:
    host = _life_host(tmp_path)
    assert {EXPIRES, ONCE} <= _dangling(host)  # nothing refines either clause here
    edit_doc(host, POLICY_FILE, _park_once)
    accept(host)
    dangling = _dangling(host)
    assert ONCE not in dangling and EXPIRES in dangling
