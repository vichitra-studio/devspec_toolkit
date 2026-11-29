"""The whole life of two host extensions, through the commands an author types (DEVSPEC-245).

``tests/fixtures/extension_life`` holds two extensions that an author wrote from the texts alone: a reset token policy (a context
kind, an obligation kind and a second obligation kind nested in it) and a reset mail delivery (a context kind and an obligation kind
whose items link to the policy of the first extension).  The test replays that author's life on the worked example as
``ready_host`` builds it: declare and write (1), refine at step 14 (2), edit by id (3), edit upstream (4), remove (5), the merge
gate on a branch (6), the milestone (7), the release (8), and the mistakes the step gate of 13 refuses (9).

Every expectation is written from the design (``docs/architecture/spec-graph/spec_graph_design.md``), the texts of step 13 and 14
(``prompts/prompt_13_extension_manifest.md``, ``prompts/prompt_14_roadmap.md``, ``docs/developers/extension_schemas.md``,
``docs/developers/schema-annotations.md``, ``docs/developers/error-codes.md``) or the author's report, never from what the tool
printed.  The worked example has findings of its own; they are counted once on the start host (``_baseline``) and each stage is
judged by what it adds to them and takes from them.

Each stage is replayed once (``_stage1`` ... ``_stage8``, each on a copy of the folder the stage before left; ``_stage5b`` is the
removal of stage 5 again, in the order prompt 13 gives) and its commands are
recorded, not asserted; the test of a stage then checks all its expectations and fails with every one that was not met.
"""
from __future__ import annotations

import json
import re
import shlex
import shutil
import subprocess
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from integration._extension_life import (
    DRAFTS, FINAL, FIXTURE, PERSON, REPO, Done, Expectations, Key, Session, Stages, Subject,
    attested, blocked, blocking, broken, clone, commit, data_place, difference, edit, errors, example_host, gate, having, held, key, keys,
    lock_entries, lock_of, merge_checks, merge_errors, newly_suspect, not_blocking, pack, read, refusal, release_lines, roots_of,
    schema_place, specdev, start_host, stem_of, suspect_total, suspects, words, write,
)
from unit.graph._synth import git

# --- the names of the life -------------------------------------------------------------------------------------------

MS = "ms-account-recovery"
TASK = "task-implement-password-reset-confirm"
MANIFEST = "13_extension_manifest.json"
PLAN = "spec/impl_context/ms_account_recovery_plan.json"

ENTRY_1, ENTRY_2 = "ext-01-reset-token-policy", "ext-02-reset-mail"
S1, D1 = schema_place(ENTRY_1), data_place(ENTRY_1)
S2, D2 = schema_place(ENTRY_2), data_place(ENTRY_2)
DRAFT_1, DRAFT_2 = DRAFTS / "ext_01_reset_token_policy.json", DRAFTS / "ext_02_reset_mail.json"
JUSTIFIED = {ENTRY_1: ["identity-service", "fr-password-reset"], ENTRY_2: ["tp-mailrelay", "fr-password-reset-request", "nfr-latency-reset-email"]}

KEY = "key-reset-token-signing"
POLICY = "pol-reset-token-validity"
CL_EXPIRES = "cl-token-expires-after-lifetime"
CL_REDEEMED_OLD, CL_REDEEMED = "cl-token-redeemed-once", "cl-token-single-redemption"
CL_SIGNATURE = "cl-token-signature-checked"
CL_BOUND = "cl-token-bound-to-one-account"
CHANNEL = "chan-reset-mail"
RULE_ONE, RULE_LIFETIME, RULE_PLACEMENT = "dr-one-link-per-request", "dr-link-lifetime-stated", "dr-no-token-outside-link"
OPEN_ITEM = "amb-mail-retry-budget"

FR, FR_REQUEST, NFR = "fr-password-reset", "fr-password-reset-request", "nfr-latency-reset-email"
SECRET = "secret-reset-token-signing-key"
FIX_EXPIRED, FIX_REUSED, JOB = "fix-password-reset-expired-token", "fix-password-reset-reused-token", "job-contract-tests"

TC_VALIDITY, TC_SINGLE_LINK, TC_EXPIRED = "tc-token-validity-conditions", "tc-reset-mail-single-link", "tc-expired-token-clause"
TC_REDEEMED, TC_LIFETIME = "tc-redeemed-token-clause", "tc-reset-mail-states-lifetime"
CRITERIA = (TC_VALIDITY, TC_SINGLE_LINK, TC_EXPIRED, TC_REDEEMED, TC_LIFETIME)
"""The five criteria of the life with what each refines at the end: the policy, a rule, a clause, a clause, a rule."""
REFINED = {TC_VALIDITY: POLICY, TC_SINGLE_LINK: RULE_ONE, TC_EXPIRED: CL_EXPIRES, TC_REDEEMED: CL_REDEEMED, TC_LIFETIME: RULE_LIFETIME}
START_CRITERIA = ("tc-confirm-expired-token", "tc-confirm-reused-token")

ITEMS = {
    "PWRESET_TOKEN_VALIDITY_01": TC_VALIDITY, "PWRESET_TOKEN_EXPIRY_CLAUSE_01": TC_EXPIRED, "PWRESET_TOKEN_REDEEMED_CLAUSE_01": TC_REDEEMED,
    "PWRESET_MAIL_SINGLE_LINK_01": TC_SINGLE_LINK, "PWRESET_MAIL_LIFETIME_01": TC_LIFETIME,
}
"""The plan items of the milestone and the criterion each realises."""

NEW_STATEMENT = (
    "The system shall email a single-use reset link to the address of a registered member who requests a password reset, "
    "and shall send no more than one mail for each request."
)
NEW_SECRET_NAME = "RESET_TOKEN_HMAC_KEY"
NEW_ON_VIOLATION = "HTTP 410 with error token-expired; the stored password hash is not written"
DECISION = "The 60 seconds run from the request; a retry does not restart the clock."
TAG_PATTERN = "^v[0-9]+[.][0-9]+[.][0-9]+$"

EXTENSION_NODES = (
    ENTRY_1, ENTRY_2, KEY, POLICY, CL_EXPIRES, CL_REDEEMED_OLD, CL_REDEEMED, CL_SIGNATURE, CL_BOUND, CHANNEL, RULE_ONE, RULE_LIFETIME, RULE_PLACEMENT, OPEN_ITEM,
)

NOT_JUDGED: tuple[Key, ...] = (("E740", NFR, "step:14"),)
"""A finding of the start host that the texts do not settle for this life, left out of every comparison: whether ``justified_by`` of
an entry is a use of the NFR it names (design 5.2 says a stored link from below is a use; the verb table gives ``justified_by`` no
part in use or built)."""
NOT_JUDGED_WARNINGS: tuple[str, ...] = ()
"""No warning is left out.  W130 (a canonical reference with no version) was, while prompt 13 prescribed ``{id, kind}`` for
``governance_label_ref``; the prompt now prescribes ``{id, kind, version}``, the fixture follows it, and a W130 of step 13 is a finding."""

VERBS = ("derives_from", "part_of", "relies_on", "constrains", "verified_by")
ITEM_ID = {"key_material": "key_id", "policies": "policy_id", "clauses": "clause_id", "channels": "channel_id", "delivery_rules": "rule_id"}


def links_of(item: Mapping[str, Any], id_field: str) -> list[tuple[str, str, str]]:
    """The links one item of a data file states, as ``(holder, field, target)``."""
    return [(item[id_field], verb, target) for verb in VERBS for target in item.get(verb, [])]


def links_in(document: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    """Every link a data file (or a draft of one) states: one lock entry is owed for each."""
    found: list[tuple[str, str, str]] = []
    for section in ("key_material", "policies", "channels", "delivery_rules"):
        for item in document.get(section, []):
            found += links_of(item, ITEM_ID[section])
            for clause in item.get("clauses", []):
                found += links_of(clause, "clause_id")
    return found


def criterion(criterion_id: str, **replace: Any) -> str:
    """The task criterion *criterion_id* of the fixture, as the JSON an author hands to ``json insert``."""
    found = next(item for item in read(FIXTURE / "roadmap_criteria.json")["acceptance_criteria_added"] if item["criterion_id"] == criterion_id)
    return json.dumps({**found, **replace})


def final_item(file: str, section: str, item_id: str) -> dict[str, Any]:
    """An item of a final data file of the fixture, wherever it is nested."""
    def walk(items: Iterable[Mapping[str, Any]]) -> Iterable[dict[str, Any]]:
        for item in items:
            yield dict(item)
            yield from walk(item.get("clauses", []))

    return next(item for item in walk(read(FINAL / file)[section]) if item_id in (item.get(name) for name in ITEM_ID.values()))


def item_in(document: Mapping[str, Any], item_id: str) -> dict[str, Any] | None:
    """The item *item_id* of a data file read from a host, or ``None``."""
    for section in ("key_material", "policies", "channels", "delivery_rules"):
        for item in document.get(section, []):
            for found in (item, *item.get("clauses", [])):
                if item_id in (found.get(name) for name in ITEM_ID.values()):
                    return dict(found)
    return None


def task_criteria(host: Path) -> dict[str, dict[str, Any]]:
    roadmap = read(host / "spec" / "14_roadmap.json")
    return {found["criterion_id"]: found for milestone in roadmap["milestones"] for task in milestone["tasks"] for found in task["acceptance_criteria"]}


def names_extension(text: str) -> list[str]:
    """The nodes of the two extensions, the criteria and the plan items of the life that *text* names."""
    return [node for node in (*EXTENSION_NODES, *CRITERIA, *ITEMS) if re.search(rf"(?<![\w-]){re.escape(node)}(?![\w-])", text)]


# --- the stages, each replayed once -----------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def stages(tmp_path_factory: pytest.TempPathFactory) -> Stages:
    return Stages(tmp_path_factory.mktemp("extension-life"))


def _start(stages: Stages) -> Path:
    return stages.get("start", lambda: start_host(stages.folder / "start"))


def _baseline(stages: Stages) -> Session:
    """What the start host says before any extension: the findings every stage is compared with, and what the upstream edits of stage 4 make suspect without an extension (dry runs)."""
    def build() -> Session:
        s = Session(stages.copy(_start(stages), "baseline"))
        s("gate13", "spec-check", "spec", "--step", "13", "--json")
        s("gate14", "spec-check", "spec", "--step", "14", "--json")
        s("merge", "spec-check", "spec", "--merge", "--base-ref", "main", "--json")
        s("ready14", "step", "ready", "14", "--json")
        s("status", "status", "--json")
        s("pack_16a", "trace", "--recipe", "16a", TASK)
        s("edit_fr", "json", "patch", "--id", FR_REQUEST, ".statement", json.dumps(NEW_STATEMENT), "--dry-run")
        s("edit_secret", "json", "patch", "--id", SECRET, ".name", json.dumps(NEW_SECRET_NAME), "--dry-run")
        return s

    return stages.get("baseline", build)


def _stage1(stages: Stages) -> Session:
    """Author: the two entries, the schema files, the data files, the seed route, an open item, the step gate."""
    def build() -> Session:
        s = Session(stages.copy(_start(stages), "stage1"))
        spec = s.host / "spec"
        entries = read(FIXTURE / "manifest_entries.json")
        s("insert_refused", "json", "insert", "--step", "13", ".extensions", json.dumps(entries["extensions"][0]))
        s.notes["entries_after_refused_insert"] = read(spec / MANIFEST)["extensions"]
        decision = entries["extension_decision"]
        ops = [
            {"op": "patch", "path": ".extension_decision.status", "value": decision["status"]},
            {"op": "patch", "path": ".extension_decision.rationale", "value": decision["rationale"]},
            *({"op": "insert", "path": ".extensions", "value": entry} for entry in entries["extensions"]),
            *({"op": "insert", "path": ".canonical_refs_used", "value": label} for label in entries["canonical_refs_used"]),
        ]
        ops_file = stages.folder / "drafts" / "manifest_ops.json"
        write(ops_file, ops)
        s("batch", "json", "patch", f"spec/{MANIFEST}", "--batch", str(ops_file), roots=REPO)
        s.notes["manifest"] = read(spec / MANIFEST)
        s("gate_entries_only", "spec-check", "spec", "--step", "13", "--json")
        s("attest_entry_1", "attest", ENTRY_1, "--yes", "--json")
        s("attest_entry_2", "attest", ENTRY_2, "--yes", "--json")
        s("create_without_schema", "step", "create", "13", ENTRY_1, "--from", str(DRAFT_1))
        s.notes["data_1_after_refused_create"] = (spec / D1).exists()
        (spec / "extensions").mkdir(exist_ok=True)  # the folder and the schema file are written by hand: no command creates them
        shutil.copy(FINAL / Path(S1).name, spec / S1)
        s("validate_schema", "validate", f"spec/{S1}", roots=REPO)
        s("create_1_dry", "step", "create", "13", ENTRY_1, "--from", str(DRAFT_1), "--dry-run")
        s.notes["data_1_after_dry_run"] = (spec / D1).exists()
        s("create_1", "step", "create", "13", ENTRY_1, "--from", str(DRAFT_1))
        s.notes["data_1"] = read(spec / D1) if (spec / D1).exists() else None
        first = read(FINAL / Path(S2).name)  # schema 2 as it was first written: the rule kind declares no verified_by
        del first["properties"]["delivery_rules"]["items"]["properties"]["verified_by"]
        write(spec / S2, first)
        s("create_2_dry", "step", "create", "13", ENTRY_2, "--from", str(DRAFT_2), "--dry-run")
        s("create_2", "step", "create", "13", ENTRY_2, "--from", str(DRAFT_2))
        s.notes["data_2"] = read(spec / D2) if (spec / D2).exists() else None
        s("gate_seed_unrouted", "spec-check", "spec", "--step", "13", "--json")
        s("route_seed", "json", "patch", "spec/common/seed_manifest.json", '.step_requirements."13"', '["seed-accounts"]', roots=REPO)
        s("open_item", "json", "patch", f"spec/{D2}", ".ambiguities", json.dumps([read(DRAFTS / "open_item.json")]), roots=REPO)
        s("gate", "spec-check", "spec", "--step", "13", "--json")
        s("ready14", "step", "ready", "14", "--json")
        s("status", "status", "--json")
        s("backlog", "upstream-backlog", "spec", "--json", roots=REPO)
        s("nodes", "node", "show", POLICY, CL_REDEEMED_OLD, "--json")
        s("candidates", "node", "candidates", "--kind", "task-criterion", "--field", "refines", "--json")
        s.notes["lock"] = lock_of(s.host)
        commit(s.host, "stage 1: two extensions declared, schema and data files written")
        return s

    return stages.get("stage1", build)


def _stage2(stages: Stages) -> Session:
    """Step 14: a criterion for each obligation in scope, a verifier link the rule kind did not declare, a clause parked."""
    def build() -> Session:
        s = Session(stages.copy(_stage1(stages).host, "stage2"))
        spec = s.host / "spec"
        s("gate14_before", "spec-check", "spec", "--step", "14", "--json")
        s("insert_tc_validity", "json", "insert", "--id", TASK, ".acceptance_criteria", criterion(TC_VALIDITY))
        s("insert_tc_single_link", "json", "insert", "--id", TASK, ".acceptance_criteria", criterion(TC_SINGLE_LINK))
        s("gate14_no_verifier_link", "spec-check", "spec", "--step", "14", "--json")
        s("insert_tc_expired", "json", "insert", "--id", TASK, ".acceptance_criteria", criterion(TC_EXPIRED))
        s("insert_tc_redeemed", "json", "insert", "--id", TASK, ".acceptance_criteria", criterion(TC_REDEEMED, refines=[CL_REDEEMED_OLD]))
        s("park_without_reason", "json", "patch", "--id", CL_SIGNATURE, ".scope", '"later"')
        s.notes["scope_after_refused_park"] = (item_in(read(spec / D1), CL_SIGNATURE) or {}).get("scope")
        s("park_reason", "json", "patch", "--id", CL_SIGNATURE, ".scope_reason", '"The signature check is specified with the key rotation work."')
        s("park", "json", "patch", "--id", CL_SIGNATURE, ".scope", '"later"')
        shutil.copy(FINAL / Path(S2).name, spec / S2)  # the way the E745 names: verified_by declared on the rule kind, a file edit
        s("rule_one_verifier", "json", "insert", "--id", RULE_ONE, ".verified_by", json.dumps(JOB))
        s("attest_tc_single_link", "attest", TC_SINGLE_LINK, "--yes", "--json")
        s("rule_lifetime_verifier", "json", "insert", "--id", RULE_LIFETIME, ".verified_by", json.dumps(JOB))
        s("insert_tc_lifetime", "json", "insert", "--id", TASK, ".acceptance_criteria", criterion(TC_LIFETIME))
        s("gate13", "spec-check", "spec", "--step", "13", "--json")
        s("gate14", "spec-check", "spec", "--step", "14", "--json")
        commit(s.host, "stage 2: criteria refine the obligations of both extensions")
        return s

    return stages.get("stage2", build)


def _stage3(stages: Stages) -> Session:
    """Edits by id: a contract field, a link field, a nested new item, a delete, a rename, a new item at the top; and the lock after each."""
    def build() -> Session:
        s = Session(stages.copy(_stage2(stages).host, "stage3"))
        spec = s.host / "spec"
        s("patch_key", "json", "patch", "--id", KEY, ".rotation_days", "60")
        s("gate13_suspects", "spec-check", "spec", "--step", "13", "--json")
        s("stale_after_key", "stale", "--json")
        s("attest_14_first", "attest", "--step", "14", "--yes", "--json")
        s("attest_13", "attest", "--step", "13", "--yes", "--json")
        s("attest_14", "attest", "--step", "14", "--yes", "--json")
        s("stale_clean", "stale", "--json")
        s("patch_clause", "json", "patch", "--id", CL_EXPIRES, ".on_violation", json.dumps(NEW_ON_VIOLATION))
        s("attest_tc_expired", "attest", TC_EXPIRED, "--yes", "--json")
        s("policy_second_verifier", "json", "insert", "--id", POLICY, ".verified_by", json.dumps(FIX_REUSED))
        s("attest_13_b", "attest", "--step", "13", "--yes", "--json")
        s("attest_14_b", "attest", "--step", "14", "--yes", "--json")
        s("insert_nested", "json", "insert", "--id", POLICY, ".clauses", json.dumps(final_item(Path(D1).name, "policies", CL_BOUND)))
        s("delete_clause", "json", "delete", "--id", CL_SIGNATURE)
        s("rename", "node", "rename", CL_REDEEMED_OLD, CL_REDEEMED)
        s.notes["renamed_clause"] = item_in(read(spec / D1), CL_REDEEMED)
        s.notes["criterion_after_rename"] = task_criteria(s.host).get(TC_REDEEMED)
        s.notes["lock_after_rename"] = lock_of(s.host)
        s("rename_entry", "node", "rename", ENTRY_2, "ext-02-reset-mailing")
        s.notes["entries_after_refused_rename"] = [entry["extension_id"] for entry in read(spec / MANIFEST)["extensions"]]
        s("insert_top", "json", "insert", f"spec/{D2}", ".delivery_rules", json.dumps(final_item(Path(D2).name, "delivery_rules", RULE_PLACEMENT)), roots=REPO)
        s("gate13_new_item", "spec-check", "spec", "--step", "13", "--json")
        s("attest_new_item", "attest", RULE_PLACEMENT, "--yes", "--json")
        s("insert_step_form", "json", "insert", "--step", "13", ".delivery_rules", '{"rule_id": "dr-probe"}')
        s.notes["rules_after_refused_insert"] = [rule["rule_id"] for rule in read(spec / D2)["delivery_rules"]]
        s("attest_13_c", "attest", "--step", "13", "--yes", "--json")
        s("attest_14_c", "attest", "--step", "14", "--yes", "--json")
        s("stale_end", "stale", "--json")
        s("gate13", "spec-check", "spec", "--step", "13", "--json")
        s.notes["data_1"], s.notes["lock"] = read(spec / D1), lock_of(s.host)
        commit(s.host, "stage 3: edits by id, a rename, new items")
        return s

    return stages.get("stage3", build)


def _stage4(stages: Stages) -> Session:
    """Two upstream edits (an FR of step 04, a secret of step 02a), what each makes suspect and what ``attest`` accepts."""
    def build() -> Session:
        s = Session(stages.copy(_stage3(stages).host, "stage4"))
        s("edit_fr", "json", "patch", "--id", FR_REQUEST, ".statement", json.dumps(NEW_STATEMENT))
        s("stale_diff", "stale", "--diff")
        s("stale_fr", "stale", "--json")
        s("attest_entry_preview", "attest", ENTRY_2, "--json")
        s("stale_after_preview", "stale", "--json")
        s("attest_entry", "attest", ENTRY_2, "--yes", "--json")
        s("attest_criterion_early", "attest", TC_SINGLE_LINK, "--yes", "--json")
        s("attest_13", "attest", "--step", "13", "--yes", "--json")
        s("attest_14", "attest", "--step", "14", "--yes", "--json")
        s("edit_secret", "json", "patch", "--id", SECRET, ".name", json.dumps(NEW_SECRET_NAME))
        s("stale_secret", "stale", "--json")
        s("attest_13_b", "attest", "--step", "13", "--yes", "--json")
        s("attest_14_b", "attest", "--step", "14", "--yes", "--json")
        s("stale_end", "stale", "--json")
        s("gate13", "spec-check", "spec", "--step", "13", "--json")
        s("gate14", "spec-check", "spec", "--step", "14", "--json")
        commit(s.host, "stage 4: upstream edits replayed")
        return s

    return stages.get("stage4", build)


def _stage5(stages: Stages) -> Session:
    """Removal, on a side branch of the state after stage 4: a clause a criterion refines, then the whole first extension, which the second links to."""
    def build() -> Session:
        s = Session(stages.copy(_stage4(stages).host, "stage5"))
        spec = s.host / "spec"
        git(s.host, "checkout", "-q", "-b", "stage5-removal")
        s("delete_clause", "json", "delete", "--id", CL_REDEEMED)
        s("gate14_broken", "spec-check", "spec", "--step", "14", "--json")
        s("delete_criterion", "json", "delete", "--id", TC_REDEEMED)
        s("delete_entry", "json", "delete", "--id", ENTRY_1)
        s("gate13_files_without_entry", "spec-check", "spec", "--step", "13", "--json")
        (spec / S1).unlink(), (spec / D1).unlink()
        s("gate13_kind_gone", "spec-check", "spec", "--step", "13", "--json")
        s("stale_refused", "stale", "--json")
        s("node_refused", "node", "show", RULE_ONE, "--json")
        s("status_refused", "status", "--json")

        def without_the_link(schema: dict[str, Any]) -> None:  # the place the finding names, corrected as a file
            rule = schema["properties"]["delivery_rules"]["items"]
            del rule["properties"]["relies_on"]
            rule["required"] = [name for name in rule["required"] if name != "relies_on"]

        edit(spec / S2, without_the_link)
        for position in range(3):
            s(f"delete_relies_on_{position}", "json", "delete", f"spec/{D2}", f".delivery_rules[{position}].relies_on", roots=REPO)
        s("delete_tc_validity", "json", "delete", "--id", TC_VALIDITY)
        s("delete_tc_expired", "json", "delete", "--id", TC_EXPIRED)
        s("prune", "attest", "--prune", "--json")
        s("attest_14", "attest", "--step", "14", "--yes", "--json")
        s("stale_end", "stale", "--json")
        s("gate13", "spec-check", "spec", "--step", "13", "--json")
        commit(s.host, "stage 5 (side branch): extension 1 removed, what dangled corrected")
        return s

    return stages.get("stage5", build)


EXTENSION_1 = (ENTRY_1, KEY, POLICY, CL_EXPIRES, CL_REDEEMED, CL_BOUND)
"""The nodes of the first extension in the state stage 4 leaves."""
KINDS_1 = ("key-material", "token-policy", "policy-clause")
LABEL_1, LABEL_2 = "cn:core:governance_label:security", "cn:core:governance_label:mandatory"
"""The label only the first entry uses, and the label of the second."""
RULES = (RULE_ONE, RULE_LIFETIME, RULE_PLACEMENT)


def _stage5b(stages: Stages) -> Session:
    """Removal in the order the text gives (prompt 13, "Order Of The Commands", "Later edits", "Removing an extension"), step by
    numbered step, for the first extension (the second links to it), on a branch of the state stage 4 leaves.

    Where the bullet names a command, that command is run as written; where it names none (the schema edit of step 1, the label
    of step 4), the edit is the plain one.  ``specdev stale`` is run after every numbered step: the text says the graph can be read.
    """
    def build() -> Session:
        s = Session(stages.copy(_stage4(stages).host, "stage5b"))
        spec = s.host / "spec"
        git(s.host, "checkout", "-q", "-b", "remove-extension-1")
        s.notes["links_of_extension_1"] = links_in(read(spec / D1))
        s("uses_text", "node", "show", POLICY)  # the last sentence of the bullet: `links in` lists what still uses a node
        s("uses_before", "node", "show", *EXTENSION_1[1:], "--json")

        # (1) What uses its nodes goes first: each criterion that refines one of its obligations; then, in the other extension,
        # the link property out of the schema file and the field out of each item.
        for found in (TC_VALIDITY, TC_EXPIRED, TC_REDEEMED):
            s(f"delete_{found}", "json", "delete", "--id", found)

        def without_the_link(schema: dict[str, Any]) -> None:  # out of `properties` and out of `required`: with the name left in
            rule = schema["properties"]["delivery_rules"]["items"]  # `required`, the delete of the field that follows is refused
            del rule["properties"]["relies_on"]
            rule["required"] = [name for name in rule["required"] if name != "relies_on"]

        edit(spec / S2, without_the_link)
        for position in range(len(RULES)):
            s(f"delete_relies_on_{position}", "json", "delete", f"spec/{D2}", f".delivery_rules[{position}].relies_on", roots=REPO)
        s("stale_1", "stale", "--json")
        s("uses_after", "node", "show", *EXTENSION_1[1:], "--json")

        # (2) The entry.
        s("delete_entry", "json", "delete", "--id", ENTRY_1)
        s("stale_2", "stale", "--json")
        s("gate13_2", "spec-check", "spec", "--step", "13", "--json")

        # (3) Its two files, with the command of the text.
        try:
            git(s.host, "rm", f"spec/{S1}", f"spec/{D1}")
            s.notes["git_rm"] = "removed"
        except subprocess.CalledProcessError as error:
            s.notes["git_rm"] = f"exit {error.returncode}: {error.stderr}"
        s.notes["files_left"] = sorted(path.name for path in (spec / "extensions").iterdir())
        s("stale_3", "stale", "--json")
        s("gate13_3", "spec-check", "spec", "--step", "13", "--json")

        # (4) Its label out of canonical_refs_used: no other entry uses it.  The text names no command; a delete by path is the plain one.
        labels = [label["id"] for label in read(spec / MANIFEST)["canonical_refs_used"]]
        s("delete_label", "json", "delete", f"spec/{MANIFEST}", f".canonical_refs_used[{labels.index(LABEL_1)}]", roots=REPO)
        s.notes["labels"] = [label["id"] for label in read(spec / MANIFEST)["canonical_refs_used"]]
        s("stale_4", "stale", "--json")

        # (5) The lock entries of the links that are gone; then stale, and attest for each holder it lists.
        s("prune", "attest", "--prune", "--json")
        s("stale_5", "stale", "--json")
        s.notes["holders"] = [node["node"] for step in (s["stale_5"].json() or {}).get("steps", []) for node in step.get("suspect_nodes", [])]
        for holder in s.notes["holders"]:
            s(f"attest_{holder}", "attest", holder, "--yes", "--json")
        s("stale_end", "stale", "--json")

        # (6) The step gates of 13 and 14.  Then what the removal leaves: the merge gate of the branch, and a node of the extension.
        s("gate13", "spec-check", "spec", "--step", "13", "--json")
        s("gate14", "spec-check", "spec", "--step", "14", "--json")
        s.notes["lock"] = lock_of(s.host)
        s.notes["entries"] = [entry["extension_id"] for entry in read(spec / MANIFEST)["extensions"]]
        commit(s.host, "stage 5b: extension 1 removed in the order of the text")
        s("merge", "spec-check", "spec", "--merge", "--base-ref", "main", "--json")
        s("node_gone", "node", "show", POLICY, "--json")
        return s

    return stages.get("stage5b", build)


def _stage6(stages: Stages) -> Session:
    """The extension work as a branch (``main`` is the start host again): the merge gate with the open item, with its answer, and without it."""
    def build() -> Session:
        s = Session(stages.copy(_stage4(stages).host, "stage6"))
        git(s.host, "checkout", "-q", "-b", "ext-work")
        git(s.host, "branch", "-f", "main", git(_start(stages), "rev-parse", "HEAD"))
        s("merge_open", "spec-check", "spec", "--merge", "--base-ref", "main", "--json")
        s("gate13_open", "spec-check", "spec", "--step", "13", "--base-ref", "main", "--json")
        s("decide", "json", "patch", "--id", OPEN_ITEM, ".decision", json.dumps(DECISION))
        s("merge_decided", "spec-check", "spec", "--merge", "--base-ref", "main", "--json")
        s("delete_item", "json", "delete", "--id", OPEN_ITEM)
        s("backlog", "upstream-backlog", "spec", "--json", roots=REPO)
        s("gate13", "spec-check", "spec", "--step", "13", "--base-ref", "main", "--json")
        s("merge", "spec-check", "spec", "--merge", "--base-ref", "main", "--json")
        commit(s.host, "stage 6: open item resolved on the branch")
        return s

    return stages.get("stage6", build)


_GIVEN = re.compile(r"`(specdev verify bind [^`]+)`")


def _given_bind(message: str, command: str, guard: str) -> list[str] | None:
    """The ``specdev verify bind ...`` command a finding gives, split into words with its placeholders filled; ``None`` when it gives none."""
    found = _GIVEN.search(message)
    if found is None:
        return None
    return [{"<command>": command, "<regex>": guard}.get(word, word) for word in shlex.split(found[1])[1:]]


def _stage7(stages: Stages) -> Session:
    """The milestone: the packs, the plan items, the records, the bindings, the run, the review, the sign-off of a person and the close."""
    def build() -> Session:
        s = Session(stages.copy(_stage6(stages).host, "stage7"))
        items = read(DRAFTS / "plan_items.json")
        s("status_ms_before", "status", "--milestone", MS, "--json")
        s("close_check_before", "milestone", "close", MS, "--check", "--json")
        s("pack_16a", "trace", "--recipe", "16a", TASK)
        s("plan_pattern", "json", "insert", PLAN, ".plan.summary.target_file_patterns", '"src/mail/reset-mail.ts"', roots=REPO)
        for item in items:
            s(f"plan_item_{item['id']}", "json", "insert", PLAN, ".plan.spec_alignment.checklist", json.dumps(item), roots=REPO)
            s(f"attest_{item['id']}", "attest", item["id"], "--yes", "--json")
        s("close_check_planned", "milestone", "close", MS, "--check", "--json")
        s("pack_16b_clause", "trace", "--recipe", "16b", "PWRESET_TOKEN_EXPIRY_CLAUSE_01")
        s("pack_16b_policy", "trace", "--recipe", "16b", "PWRESET_TOKEN_VALIDITY_01")
        s("pack_16b_rule", "trace", "--recipe", "16b", "PWRESET_MAIL_SINGLE_LINK_01")
        s("pack_16b_rule_lifetime", "trace", "--recipe", "16b", "PWRESET_MAIL_LIFETIME_01")
        s("pack_16c", "trace", "--recipe", "16c", MS)
        for item in items:
            s(f"record_{item['id']}", "plan", "record", f"{item['id']}/a01", "--outcome", "done")
        commit(s.host, "stage 7 (in progress): plan items and records")
        s("close_check_recorded", "milestone", "close", MS, "--check", "--json")
        s("status_ms_recorded", "status", "--milestone", MS)

        # The finding about the criterion that refines the policy gives a command: it is run as given, on a copy, and the gate is read again.
        unproven = having((s["close_check_recorded"].json() or {}).get("errors", []), "E811", TC_VALIDITY)
        given = _given_bind(words(unproven[0]), "echo expired token case passed", "expired token .*passed") if unproven else None
        s.notes["given_at_close"] = given
        if given is not None:
            side = Session(stages.copy(s.host, "stage7-given"))
            side("given", *given)
            side("close_check", "milestone", "close", MS, "--check", "--json")
            s.notes["side_at_close"] = side

        s.notes["bindings_before"] = _bindings(s.host)
        s("bind_without_proves", "verify", "bind", FIX_EXPIRED, "--command", "echo expired token case passed", "--guard", "expired token .*passed")
        s("bind_expired", "verify", "bind", FIX_EXPIRED, "--command", "echo expired token case passed", "--guard", "expired token .*passed", "--proves", POLICY, CL_EXPIRES)
        s("bind_reused", "verify", "bind", FIX_REUSED, "--command", "echo reused token case passed", "--guard", "reused token .*passed", "--proves", CL_REDEEMED)
        s("bind_job", "verify", "bind", JOB, "--command", "echo reset mail contract suite passed", "--guard", "reset mail .*passed", "--proves", RULE_ONE, RULE_LIFETIME)
        s.notes["bindings"] = _bindings(s.host)
        s("verify_run", "verify", "run", "--milestone", MS, "--json")
        s("review", "review", "record", MS, "--verdict", "verified")
        s("close_check_unsigned", "milestone", "close", MS, "--check", "--json")
        s("status_ms_proven", "status", "--milestone", MS, "--json")
        commit(s.host, "stage 7: bindings, evidence, review")
        s("sign_off", "milestone", "sign-off", MS)  # a person's decision; the test plays the person as the other tests of the suite do: the command, nothing typed into it
        s("close_check_signed", "milestone", "close", MS, "--check", "--json")
        s("close", "milestone", "close", MS)
        s.notes["row"] = read(s.host / "spec" / "16_impl_context.json")["plan"]["milestone_index"][0]
        commit(s.host, "stage 7: milestone signed off and closed")
        s("merge_closed", "spec-check", "spec", "--merge", "--base-ref", "main", "--json")
        git(s.host, "checkout", "-q", "main")
        git(s.host, "merge", "-q", "--ff-only", "ext-work")
        return s

    return stages.get("stage7", build)


def _bindings(host: Path) -> dict[str, dict[str, Any]]:
    """The verification records of *host* by id: what each binding verifies and proves (the files ``verify bind`` writes)."""
    folder = host / "spec" / "extras" / "verification"
    return {record["verification_id"]: record for path in sorted(folder.glob("ver-*.json")) for record in read(path)["records"]}


def _stage8(stages: Stages) -> Session:
    """The release: what ``release prep`` says of the proven obligations, then of an obligation set in scope that nothing refines, bound and never run."""
    def build() -> Session:
        s = Session(stages.copy(_stage7(stages).host, "stage8"))
        spec = s.host / "spec"
        s("prep_proven", "release", "prep", "--json")
        s("scope_in", "json", "patch", "--id", RULE_PLACEMENT, ".scope", '"in"')
        s("status_unbound", "status", "--json")

        # The release gate's finding about the rule gives a command: it is run as given, on a copy, and the gate is read again.
        unproven = [line for line in release_lines(s["status_unbound"], "step:13") if line.startswith("E348") and RULE_PLACEMENT in line]
        given = _given_bind(unproven[0], "echo token placement suite passed", "token placement .*passed") if unproven else None
        s.notes["unproven_at_release"], s.notes["given_at_release"], s.notes["bindings_before"] = unproven, given, _bindings(s.host)
        if given is not None:
            side = Session(stages.copy(s.host, "stage8-given"))
            side("given", *given)
            side("status", "status", "--json")
            s.notes["side_at_release"] = side

        s("bind_placement", "verify", "bind", JOB, "--command", "echo token placement suite passed", "--guard", "token placement .*passed", "--proves", RULE_PLACEMENT, "--id", "ver-token-placement")
        s("status_unproven", "status", "--json")
        s("gate14_unrefined", "spec-check", "spec", "--step", "14", "--json")
        s("prep_runs_it", "release", "prep", "--json")
        write(spec / "common" / "host_declarations.json", {"$schema": "vc:host-declarations", "release_tag_pattern": TAG_PATTERN})
        commit(s.host, "stage 8: an unbuilt obligation in scope, its binding and evidence, the tag pattern")
        s("release_refused", "release", "--tag", "v0.1.0")  # a person's decision, made as the other tests make it: the command
        s.notes["tags"] = git(s.host, "tag", "-l")
        s("park_again", "json", "patch", "--id", RULE_PLACEMENT, ".scope", '"later"')
        s("gate13", "spec-check", "spec", "--step", "13", "--json")
        s.notes["files"] = {name: read(spec / "extensions" / name) for name in sorted(path.name for path in FINAL.glob("*.json")) if (spec / "extensions" / name).exists()}
        commit(s.host, "final state: the unbuilt rule parked again")
        return s

    return stages.get("stage8", build)


# --- 1 author ---------------------------------------------------------------------------------------------------------


def test_stage_1_two_extensions_are_declared_and_their_files_written(stages: Stages) -> None:
    base, s = _baseline(stages), _stage1(stages)
    x = Expectations("stage 1 (author)")

    # The first entry of a manifest that says none-required: the insert is refused, one batch write does it (guide, "Later changes").
    x.exits(s["insert_refused"], 1, "the first entry of a none-required manifest")
    # DEVSPEC-341 scenario 1 (the operator's ruling): the refusal says why, and gives the batch write and the attest as the way out.
    x.says(s["insert_refused"], "E767", "is none-required", "allows no entry", "--batch <ops-file>", "--yes")
    x.equal("the refused insert wrote no entry", s.notes["entries_after_refused_insert"], [])
    x.exits(s["batch"], 0)
    manifest = s.notes["manifest"]
    x.equal(
        "one write set the status, both entries and both labels",
        (manifest["extension_decision"]["status"], [entry["extension_id"] for entry in manifest["extensions"]], len(manifest["canonical_refs_used"])),
        ("extensions-required", [ENTRY_1, ENTRY_2], 2),
    )

    # Entries with no file, written by path: E520 for each missing file (prompt 13, "What The Step Gate Refuses"), E761 for each link nobody accepted.
    done = s["gate_entries_only"]
    x.exits(done, 1, "entries with no schema file and no data file")
    found = blocking(done)
    x.equal("what blocks step 13 is one E761 per justified_by link and one E520 per missing file", Counter(finding["code"] for finding in found), {"E761": 5, "E520": 4})
    x.check("each of them is owned by step 13", all(finding.get("owner") == "step:13" for finding in found), [key(finding) for finding in found])
    for entry in (ENTRY_1, ENTRY_2):
        unaccepted = having(found, "E761", entry)
        x.equal(f"E761 names each justified_by target of {entry}", sorted(target for target in JUSTIFIED[entry] if any(f"'{target}'" in words(finding) for finding in unaccepted)), sorted(JUSTIFIED[entry]))
        x.check(f"each E761 of {entry} names the field and the command that accepts the link", unaccepted and all("justified_by" in words(finding) and "attest" in words(finding) for finding in unaccepted), [words(finding) for finding in unaccepted])
        for place, said in ((schema_place(entry), "has no schema"), (data_place(entry), "has no file")):
            x.equal(f"one E520 says that {entry} {said} and names {place}", len([finding for finding in having(found, "E520") if entry in words(finding) and said in words(finding) and place in words(finding)]), 1)
    for name, entry in (("attest_entry_1", ENTRY_1), ("attest_entry_2", ENTRY_2)):
        x.exits(s[name], 0)
        x.equal(f"attest writes the lock entry of each justified_by of {entry}", sorted(attested(s[name])), sorted((entry, "justified_by", target) for target in JUSTIFIED[entry]))

    # The data file: refused until the schema file exists, checked by a dry run, then written with the lock entry of every link (prompt 13, "Order Of The Commands").
    x.exits(s["create_without_schema"], 1, "the schema file is not written yet")
    x.says(s["create_without_schema"], "E767", S1)
    x.equal("the refused create wrote no data file", s.notes["data_1_after_refused_create"], False)
    x.exits(s["validate_schema"], 0)
    x.says(s["validate_schema"], "OK", what="validate on the schema file")
    x.exits(s["create_1_dry"], 0)
    x.equal("the dry run wrote no data file", s.notes["data_1_after_dry_run"], False)
    draft_1, draft_2 = read(DRAFT_1), read(DRAFT_2)
    x.equal("the dry run lists the lock entry of every link of the draft (12)", (sorted(lock_entries(s["create_1_dry"], "to write")), len(links_in(draft_1))), (sorted(links_in(draft_1)), 12))
    x.exits(s["create_1"], 0)
    x.equal("the data file of extension 1 is the draft", s.notes["data_1"], draft_1)
    x.equal("its create reports the lock entry of every link", sorted(lock_entries(s["create_1"])), sorted(links_in(draft_1)))
    x.exits(s["create_2_dry"], 0, "a link to a seed that is not routed yet is the gate's finding, not the write's")
    x.exits(s["create_2"], 0)
    x.equal("the data file of extension 2 is the draft", s.notes["data_2"], draft_2)
    x.equal("its create reports the lock entry of every link (8)", (sorted(lock_entries(s["create_2"])), len(links_in(draft_2))), (sorted(links_in(draft_2)), 8))
    lock = set(s.notes["lock"])
    x.equal("the lock holds an entry for every link of both data files and of both entries", sorted(set(links_in(draft_1) + links_in(draft_2)) - lock), [])

    # A seed as a source needs its route to step 13 (guide, "The schema file"; E749).
    done = s["gate_seed_unrouted"]
    x.exits(done, 1, "the channel derives from a seed that is not routed to step 13")
    found = blocking(done)
    x.equal("the one finding that blocks is E749 on the channel, owned by step 13", keys(found), {("E749", CHANNEL, "step:13"): 1})
    x.check("E749 names the seed and the route to add", bool(found) and all(word in words(found[0]) for word in ("seed-accounts", 'step_requirements["13"]')), [words(finding) for finding in found])
    x.exits(s["route_seed"], 0)
    x.exits(s["open_item"], 0, "the first open item of a data file, by path")

    # The gate of the step: clear, with the open item as its one warning (guide, "Open items").
    done = s["gate"]
    x.exits(done, 0)
    x.equal("the step gate of 13 says CLEAR", gate(done).get("result"), "clear")
    x.equal("nothing blocks step 13", [key(finding) for finding in blocking(done)], [])
    warnings = [finding for finding in gate(done).get("own_warnings", []) if finding["code"] not in NOT_JUDGED_WARNINGS]
    x.equal("the open item of the data file is the one warning of step 13", keys(warnings), {("W630", OPEN_ITEM, "step:13"): 1})
    x.check("W630 names the data file and the node the question is about, and says that the answer is the operator's to give", bool(warnings) and all(word in words(warnings[0]) for word in (D2, NFR, "answer needed from the operator")), [words(finding) for finding in warnings])
    x.equal("the debt above step 13 is the start host's", keys(errors(gate(done).get("upstream_debt", []))), keys(errors(gate(base["gate13"]).get("upstream_debt", []))))

    # Step 14 may start exactly as before: nothing of step 13 blocks it.
    done = s["ready14"]
    x.exits(done, 1, "the start host's own blockers of step 08")
    x.says(done, "E773")
    x.equal("step 13 adds no blocker of step 14 and takes none away", _blockers(done), _blockers(base["ready14"]))

    # Where the open item shows: under step 13 in status, under the step of its node in the backlog.
    x.exits(s["status"], 0)
    x.equal("status lists the open item under step 13", ((s["status"].json() or {}).get("sections", {}).get("open_items", {}).get("data")), {"step:13": [OPEN_ITEM]})
    x.exits(s["backlog"], 0)
    backlog = s["backlog"].json() or {}
    x.equal(
        "the backlog has the one item, of the data file, grouped under the step of the NFR it is about",
        [(record["item_id"], record["artifact"], record["step"], record["group"]) for record in backlog.get("records", [])],
        [(OPEN_ITEM, D2, "13", "07")],
    )

    # The items are nodes of step 13, of the kinds and roles the schema declares, with their links and children.
    x.exits(s["nodes"], 0)
    shown = {node["id"]: node for node in (s["nodes"].json() or {}).get("nodes", [])}
    policy, clause = shown.get(POLICY, {}), shown.get(CL_REDEEMED_OLD, {})
    x.equal("the policy is a node of step 13, of the kind and role its schema declares, defined in its data file", (policy.get("kind"), policy.get("step"), policy.get("role"), policy.get("file")), ("token-policy", "13", "obligation-system", D1))
    x.equal("the clauses nested in the policy are its children", sorted(policy.get("children", [])), sorted([CL_EXPIRES, CL_REDEEMED_OLD, CL_SIGNATURE]))
    x.equal("the policy links out as its item says", sorted((link["field"], link["target"]) for link in policy.get("outgoing", [])), [("derives_from", FR), ("relies_on", KEY), ("verified_by", FIX_EXPIRED)])
    x.equal(
        "a nested clause is a node of its own kind with its own links",
        (clause.get("kind"), clause.get("step"), sorted((link["field"], link["target"]) for link in clause.get("outgoing", []))),
        ("policy-clause", "13", [("derives_from", "inv-reset-token-single-use"), ("verified_by", FIX_REUSED)]),
    )
    x.exits(s["candidates"], 0)
    listed = {found["id"]: found["kind"] for found in (s["candidates"].json() or {}).get("candidates", []) if found.get("step") == "13"}
    x.equal(
        "refines of a task criterion accepts the six obligations of the two data files, and no context node or entry (prompt 14)",
        listed,
        {POLICY: "token-policy", CL_EXPIRES: "policy-clause", CL_REDEEMED_OLD: "policy-clause", CL_SIGNATURE: "policy-clause", RULE_ONE: "delivery-rule", RULE_LIFETIME: "delivery-rule"},
    )
    x.done()


def _blockers(done: Done) -> Counter[tuple[str, str, str]]:
    return Counter((item["step"], str(item.get("code")), str(item.get("node"))) for item in (done.json() or {}).get("blockers", []))


# --- 2 the criteria of step 14 ----------------------------------------------------------------------------------------


def _gate14_difference(done: Done, base: Session) -> tuple[dict[Key, int], dict[Key, int]]:
    """What blocks step 14 now beyond the start host, and what of the start host no longer does."""
    return difference(keys(blocking(done), without=NOT_JUDGED), keys(blocking(base["gate14"]), without=NOT_JUDGED))


def test_stage_2_criteria_refine_the_obligations_and_the_gate_names_what_nothing_uses(stages: Stages) -> None:
    base, s = _baseline(stages), _stage2(stages)
    x = Expectations("stage 2 (step 14 criteria)")

    # An obligation nothing uses is E740, owned by step 14 (prompt 14; guide, "Findings").  The policy is used: two rules rely on it (design 5.2).
    done = s["gate14_before"]
    x.exits(done, 1)
    added, removed = _gate14_difference(done, base)
    unused = (CL_EXPIRES, CL_REDEEMED_OLD, CL_SIGNATURE, RULE_ONE, RULE_LIFETIME)
    x.equal(
        "step 14 is told of each clause and rule that nothing uses, and of the clause that constrains the API the task builds",
        added,
        {**{("E740", node, "step:14"): 1 for node in unused}, ("E744", TASK, "step:14"): 1},
    )
    x.equal("the FR of the reset request is used now (the rules derive from it): its E740 is gone, and nothing else of the start host", removed, {("E740", FR_REQUEST, "step:14"): 1})
    for node in unused:
        said = [words(finding) for finding in having(blocking(done), "E740", node)]
        x.check(f"E740 of {node} says a task criterion refines such a node, and how to park it", bool(said) and all("task-criterion refines (step 14)" in text and "scope_reason" in text for text in said), said)
    x.equal("the E744 that is new names the clause", len([finding for finding in having(blocking(done), "E744", TASK) if CL_EXPIRES in words(finding)]), 1)

    # A criterion is inserted by id and its two links get their lock entries at once.
    for name, criterion_id, target, verifier in (
        ("insert_tc_validity", TC_VALIDITY, POLICY, FIX_EXPIRED), ("insert_tc_single_link", TC_SINGLE_LINK, RULE_ONE, JOB), ("insert_tc_expired", TC_EXPIRED, CL_EXPIRES, FIX_EXPIRED),
        ("insert_tc_redeemed", TC_REDEEMED, CL_REDEEMED_OLD, FIX_REUSED), ("insert_tc_lifetime", TC_LIFETIME, RULE_LIFETIME, JOB),
    ):
        x.exits(s[name], 0)
        x.equal(f"the insert of {criterion_id} writes the lock entries of refines and verified_by", sorted(lock_entries(s[name])), sorted([(criterion_id, "refines", target), (criterion_id, "verified_by", verifier)]))

    # A criterion whose obligation is of a kind that declares no verified_by: one E745 that sends the author to the schema (guide, "Findings", E745).
    done = s["gate14_no_verifier_link"]
    x.exits(done, 1)
    mismatched = having(blocking(done), "E745")
    x.equal("one E745, on the criterion that refines the rule, owned by step 14", keys(mismatched), {("E745", TC_SINGLE_LINK, "step:14"): 1})
    x.check(
        "E745 names the rule, its kind and the link to declare",
        bool(mismatched) and all(word in words(mismatched[0]) for word in (RULE_ONE, "delivery-rule", "verified_by", "declare")),
        [words(finding) for finding in mismatched],
    )
    x.check("E745 names the schema file to declare it in", bool(mismatched) and S2 in words(mismatched[0]), [words(finding) for finding in mismatched])
    x.equal("the rule a criterion refines now is no longer unused", [key(finding) for finding in having(blocking(done), "E740", RULE_ONE)], [])

    # Parking an obligation needs its reason (scopeReasonRule of the item).
    x.exits(s["park_without_reason"], 1, "scope later with no scope_reason")
    x.says(s["park_without_reason"], "E767", "scope_reason")
    x.equal("the refused patch wrote no scope", s.notes["scope_after_refused_park"], None)
    x.exits(s["park_reason"], 0)
    x.exits(s["park"], 0)

    # The schema gains the link, the rules name their verifier.  The outgoing links of a node are part of its text (design 4.5): the one link to the rule is suspect.
    x.exits(s["rule_one_verifier"], 0)
    x.equal("the insert writes the lock entry of the new link", lock_entries(s["rule_one_verifier"]), [(RULE_ONE, "verified_by", JOB)])
    x.equal("a new link of the rule makes the one link that points at the rule suspect", newly_suspect(s["rule_one_verifier"]), {"14": 1})
    x.exits(s["attest_tc_single_link"], 0)
    x.equal("attest accepts it", attested(s["attest_tc_single_link"]), [(TC_SINGLE_LINK, "refines", RULE_ONE)])
    x.exits(s["rule_lifetime_verifier"], 0)
    x.equal("nothing points at the second rule yet: no link is suspect", newly_suspect(s["rule_lifetime_verifier"]), {})

    # The end of the stage: step 13 is clear, and step 14 has what the start host has, less what the criteria now reach.
    x.exits(s["gate13"], 0)
    x.equal("the step gate of 13 says CLEAR", (gate(s["gate13"]).get("result"), [key(finding) for finding in blocking(s["gate13"])]), ("clear", []))
    done = s["gate14"]
    x.exits(done, 1, "the start host's own findings")
    added, removed = _gate14_difference(done, base)
    x.equal("the extensions add nothing to what blocks step 14: every obligation in scope is refined with one of its verifiers, the clause that is not is parked", added, {})
    x.equal(
        "of the start host, the FR of the reset request is used and reached now (criteria refine the rules that derive from it): its E740 and its E566 are gone",
        removed,
        {("E740", FR_REQUEST, "step:14"): 1, ("E566", FR_REQUEST, "step:14"): 1},
    )
    x.done()


# --- 3 edits by id ----------------------------------------------------------------------------------------------------


def test_stage_3_edits_by_id_keep_the_lock_in_step(stages: Stages) -> None:
    s = _stage3(stages)
    x = Expectations("stage 3 (edits by id)")
    rules_to_policy = [(RULE_ONE, "relies_on", POLICY), (RULE_LIFETIME, "relies_on", POLICY)]
    criteria_then = {**REFINED, TC_REDEEMED: CL_REDEEMED_OLD}

    # A contract field of a context node: the link to it, and every link below it, is suspect (design 4.5: the chain stamp).
    x.exits(s["patch_key"], 0)
    x.equal("the edit of the key makes 8 links suspect: 3 of step 13, 5 of step 14", newly_suspect(s["patch_key"]), {"13": 3, "14": 5})
    x.exits(s["gate13_suspects"], 0, "a suspect link does not block its step: the merge gate owns it")
    x.equal("the step gate of 13 stays CLEAR", (gate(s["gate13_suspects"]).get("result"), [key(finding) for finding in blocking(s["gate13_suspects"])]), ("clear", []))
    x.equal(
        "it reports the three suspect links of step 13 (E763) outside what blocks",
        Counter(finding.get("node_id") for finding in having(not_blocking(s["gate13_suspects"]), "E763") if finding.get("node_id") not in CRITERIA),
        {POLICY: 1, RULE_ONE: 1, RULE_LIFETIME: 1},
    )
    listed = suspects(s["stale_after_key"])
    x.equal(
        "stale lists, for step 13, the policy's link to the key (its content changed) and the rules' links to the policy (changed above)",
        listed.get("13"),
        {(POLICY, "relies_on", KEY, "content_changed"), *((holder, link, target, "upstream_changed") for holder, link, target in rules_to_policy)},
    )
    x.equal("and for step 14 the refines link of each of the five criteria", {(holder, link, target) for holder, link, target, _cause in listed.get("14", set())}, {(found, "refines", target) for found, target in criteria_then.items()})
    x.equal("every suspect link names the key as the root of the change", roots_of(s["stale_after_key"]), {KEY})

    # Upward first: a criterion whose target still holds a suspect link is refused (E764); the others are accepted in the same run.
    done = s["attest_14_first"]
    x.exits(done, 1, "step 14 before step 13")
    x.equal("E764 for the three criteria whose policy or rule holds a suspect link itself", sorted(blocked(done)), sorted([TC_VALIDITY, TC_SINGLE_LINK, TC_LIFETIME]))
    x.equal("the two criteria that refine a clause are accepted (a clause holds no suspect link)", sorted(attested(done)), sorted([(TC_EXPIRED, "refines", CL_EXPIRES), (TC_REDEEMED, "refines", CL_REDEEMED_OLD)]))
    x.exits(s["attest_13"], 0)
    x.equal("attest --step 13 accepts the three links of step 13", sorted(attested(s["attest_13"])), sorted([(POLICY, "relies_on", KEY), *rules_to_policy]))
    x.exits(s["attest_14"], 0)
    x.equal("then attest --step 14 accepts the three that were refused", sorted(attested(s["attest_14"])), sorted([(TC_VALIDITY, "refines", POLICY), (TC_SINGLE_LINK, "refines", RULE_ONE), (TC_LIFETIME, "refines", RULE_LIFETIME)]))
    x.equal("no link is suspect", suspect_total(s["stale_clean"]), 0)

    # A contract field of a nested obligation: the one link to it.
    x.exits(s["patch_clause"], 0)
    x.equal("the edit of the clause makes the one link to it suspect", newly_suspect(s["patch_clause"]), {"14": 1})
    x.exits(s["attest_tc_expired"], 0)
    x.equal("attest accepts it", attested(s["attest_tc_expired"]), [(TC_EXPIRED, "refines", CL_EXPIRES)])

    # A link field of a parent: its own links are part of its text, and a parent's change reaches the links into its children (design 4.5).
    x.exits(s["policy_second_verifier"], 0)
    x.equal("the insert writes the lock entry of the new link", lock_entries(s["policy_second_verifier"]), [(POLICY, "verified_by", FIX_REUSED)])
    x.equal("a new link of the policy makes 7 links suspect: the 2 rules, the 5 criteria", newly_suspect(s["policy_second_verifier"]), {"13": 2, "14": 5})
    x.exits(s["attest_13_b"], 0)
    x.equal("attest --step 13 accepts the rules' links", sorted(attested(s["attest_13_b"])), sorted(rules_to_policy))
    x.exits(s["attest_14_b"], 0)
    x.equal("attest --step 14 accepts the five criteria", sorted(attested(s["attest_14_b"])), sorted((found, "refines", target) for found, target in criteria_then.items()))

    # A new item nested in an item goes in by the id of its parent, with its lock entries (guide, "Later changes").
    x.exits(s["insert_nested"], 0)
    x.equal("the nested insert writes the lock entry of each link of the new clause", sorted(lock_entries(s["insert_nested"])), sorted(links_of(final_item(Path(D1).name, "policies", CL_BOUND), "clause_id")))

    # Delete by id: the parked clause nothing links to goes with its lock entries, and breaks nothing.
    x.exits(s["delete_clause"], 0)
    x.equal("the delete removes the lock entries of the clause", sorted(lock_entries(s["delete_clause"], "removed")), sorted([(CL_SIGNATURE, "derives_from", "inv-reset-token-single-use"), (CL_SIGNATURE, "verified_by", JOB)]))
    x.equal("nothing pointed at it", broken(s["delete_clause"]), [])

    # Rename by id: the alias is kept, the criterion and the lock are rewritten (guide: the item's schema declares aliases).
    x.exits(s["rename"], 0)
    renamed = s.notes["renamed_clause"] or {}
    x.equal("the clause has the new id and keeps the old one as an alias", (renamed.get("clause_id"), renamed.get("aliases")), (CL_REDEEMED, [CL_REDEEMED_OLD]))
    x.equal("the criterion refines the new id", (s.notes["criterion_after_rename"] or {}).get("refines"), [CL_REDEEMED])
    lock = s.notes["lock_after_rename"]
    x.equal("the lock names the new id as holder and as target, the old id nowhere", (held(lock, CL_REDEEMED), (TC_REDEEMED, "refines", CL_REDEEMED) in lock, [entry for entry in lock if CL_REDEEMED_OLD in entry]), ([("derives_from", "inv-reset-token-single-use"), ("verified_by", FIX_REUSED)], True, []))

    # An entry is not renamed by id: E770 says how to do it by hand.
    x.exits(s["rename_entry"], 1, "an entry names its two files and the $id of its schema")
    x.says(s["rename_entry"], "E770", "$id", "$schema")
    x.equal("the refused rename changed no entry", s.notes["entries_after_refused_rename"], [ENTRY_1, ENTRY_2])

    # A new item at the top of a data file goes in by path; its links are E761 until attest (prompt 13, "Later edits").
    x.exits(s["insert_top"], 0)
    done = s["gate13_new_item"]
    x.exits(done, 1, "the links of the item written by path have no lock entry")
    new_links = links_of(final_item(Path(D2).name, "delivery_rules", RULE_PLACEMENT), "rule_id")
    x.equal("what blocks step 13 is one E761 for each of the item's four links", keys(blocking(done)), {("E761", RULE_PLACEMENT, "step:13"): 4})
    x.check("each E761 names the command that accepts the link", all("attest" in words(finding) for finding in blocking(done)), [words(finding) for finding in blocking(done)])
    x.exits(s["attest_new_item"], 0)
    x.equal("attest of the new item writes the four entries", sorted(attested(s["attest_new_item"])), sorted(new_links))

    # The step form knows only the collections of the manifest (guide, "Known limits").
    x.exits(s["insert_step_form"], 1, "json insert --step 13 on a section of a data file")
    x.says(s["insert_step_form"], "E767", "delivery_rules")
    x.equal("the refused insert wrote no rule", s.notes["rules_after_refused_insert"], [RULE_ONE, RULE_LIFETIME, RULE_PLACEMENT])

    # The end of the stage: nothing suspect, nothing missing in the lock, nothing left over in it.
    x.exits(s["attest_13_c"], 0)
    x.exits(s["attest_14_c"], 0)
    x.equal("no link is suspect", suspect_total(s["stale_end"]), 0)
    done = s["gate13"]
    x.exits(done, 0)
    x.equal("the step gate of 13 says CLEAR", (gate(done).get("result"), [key(finding) for finding in blocking(done)]), ("clear", []))
    x.equal("no finding of the gate is about the lock (E761, E762, E763)", [key(finding) for finding in not_blocking(done) if finding["code"] in ("E761", "E762", "E763")], [])
    lock = set(s.notes["lock"])
    x.equal("the lock holds exactly the links the first data file states", sorted(entry for entry in lock if entry[0] in (KEY, POLICY, CL_EXPIRES, CL_REDEEMED, CL_REDEEMED_OLD, CL_SIGNATURE, CL_BOUND)), sorted(links_in(s.notes["data_1"])))
    x.done()


# --- 4 an upstream edit -----------------------------------------------------------------------------------------------


def _suspect_beyond_the_extensions(done: Done) -> dict[str, int]:
    return {step: count for step, count in newly_suspect(done).items() if step not in ("13", "14")}


def test_stage_4_an_upstream_edit_makes_the_links_of_the_extensions_suspect_and_attest_accepts_them_upward_first(stages: Stages) -> None:
    base, s = _baseline(stages), _stage4(stages)
    x = Expectations("stage 4 (an upstream edit)")
    rules = (RULE_ONE, RULE_LIFETIME, RULE_PLACEMENT)
    from_the_fr = [(ENTRY_2, "justified_by", FR_REQUEST), *((rule, "derives_from", FR_REQUEST) for rule in rules)]
    to_the_rules = [(TC_SINGLE_LINK, "refines", RULE_ONE), (TC_LIFETIME, "refines", RULE_LIFETIME)]

    # The statement of an FR of step 04: the entry it justifies, the rules that derive from it, and the criteria below them.
    done = s["edit_fr"]
    x.exits(done, 0)
    x.equal("the edit of the FR makes 4 links of step 13 and 2 of step 14 suspect", {step: newly_suspect(done).get(step) for step in ("13", "14")}, {"13": 4, "14": 2})
    x.equal("in the other steps it makes suspect what it makes suspect on the start host", _suspect_beyond_the_extensions(done), _suspect_beyond_the_extensions(base["edit_fr"]))
    listed = suspects(s["stale_fr"])
    x.equal("stale lists the entry's and the rules' links to the FR (its content changed)", listed.get("13"), {(holder, link, target, "content_changed") for holder, link, target in from_the_fr})
    x.equal("and the links of the criteria that refine those rules (changed above)", listed.get("14"), {(holder, link, target, "upstream_changed") for holder, link, target in to_the_rules})
    x.exits(s["stale_diff"], 0)
    x.says(s["stale_diff"], FR_REQUEST, "statement", "shall send no more than one mail for each request", what="stale --diff (the root and the new text of its field)")

    # attest previews without --yes, writes with it, and refuses a node whose own target is still suspect.
    done = s["attest_entry_preview"]
    x.exits(done, 0)
    x.equal("the preview shows the entry's link and writes nothing", ((done.json() or {}).get("written"), attested(done)), (False, [(ENTRY_2, "justified_by", FR_REQUEST)]))
    x.equal("after the preview the links are as suspect as before", suspects(s["stale_after_preview"]), listed)
    x.exits(s["attest_entry"], 0)
    x.equal("attest --yes writes it", ((s["attest_entry"].json() or {}).get("written"), attested(s["attest_entry"])), (True, [(ENTRY_2, "justified_by", FR_REQUEST)]))
    done = s["attest_criterion_early"]
    x.exits(done, 1, "the rule the criterion refines is not accepted yet")
    x.equal("E764 for the criterion, nothing written", (blocked(done), attested(done)), ([TC_SINGLE_LINK], []))
    early = [(item.get("node"), [blocker.get("target") for blocker in item.get("blockers", [])], RULE_ONE in " ".join(str(item.get("message", "")).split())) for item in (done.json() or {}).get("blocked", [])]
    x.equal("E764 names the rule to attest first", early, [(TC_SINGLE_LINK, [RULE_ONE], True)])
    x.exits(s["attest_13"], 0)
    x.equal("attest --step 13 accepts the rules' links", sorted(attested(s["attest_13"])), sorted((rule, "derives_from", FR_REQUEST) for rule in rules))
    x.exits(s["attest_14"], 0)
    x.equal("attest --step 14 accepts the criteria's links", sorted(attested(s["attest_14"])), sorted(to_the_rules))

    # The name of a secret of step 02a, two levels above the policy: the key, the policy, the rules, the criteria.
    done = s["edit_secret"]
    x.exits(done, 0)
    x.equal("the edit of the secret makes 5 links of step 13 and 5 of step 14 suspect", {step: newly_suspect(done).get(step) for step in ("13", "14")}, {"13": 5, "14": 5})
    x.equal("in the other steps it makes suspect what it makes suspect on the start host", _suspect_beyond_the_extensions(done), _suspect_beyond_the_extensions(base["edit_secret"]))
    chain = [(KEY, "relies_on", SECRET), (POLICY, "relies_on", KEY), *((rule, "relies_on", POLICY) for rule in rules)]
    listed = suspects(s["stale_secret"])
    x.equal("stale lists the key's link to the secret (content) and the links below it (changed above)", listed.get("13"), {(KEY, "relies_on", SECRET, "content_changed"), *((holder, link, target, "upstream_changed") for holder, link, target in chain[1:])})
    x.equal("and the refines link of each of the five criteria", {(holder, link, target) for holder, link, target, _cause in listed.get("14", set())}, {(found, "refines", target) for found, target in REFINED.items()})
    x.exits(s["attest_13_b"], 0)
    x.equal("attest --step 13 accepts the chain in one run, upward first", sorted(attested(s["attest_13_b"])), sorted(chain))
    x.exits(s["attest_14_b"], 0)
    x.equal("attest --step 14 accepts the five criteria", sorted(attested(s["attest_14_b"])), sorted((found, "refines", target) for found, target in REFINED.items()))

    # The end of the stage.
    x.equal("no link is suspect", suspect_total(s["stale_end"]), 0)
    x.exits(s["gate13"], 0)
    x.equal("the step gate of 13 says CLEAR", (gate(s["gate13"]).get("result"), [key(finding) for finding in blocking(s["gate13"])]), ("clear", []))
    done = s["gate14"]
    x.exits(done, 1, "the start host's own findings")
    added, removed = _gate14_difference(done, base)
    x.equal("the extensions add nothing to what blocks step 14", added, {})
    x.equal(
        "of the start host, the request FR is used and reached, and the criterion a parked clause derives from is used (use by a scope: later node counts, design 5.2)",
        removed,
        {("E740", FR_REQUEST, "step:14"): 1, ("E566", FR_REQUEST, "step:14"): 1, ("E740", "ac-password-reset-2", "step:14"): 1},
    )
    x.done()


# --- 5 removal --------------------------------------------------------------------------------------------------------


def test_stage_5_removing_an_item_and_a_whole_extension_names_each_thing_that_dangles(stages: Stages) -> None:
    s = _stage5(stages)
    x = Expectations("stage 5 (removal)")

    # An item a criterion refines: the delete says what it breaks, the gate of the criterion's step reports the broken link.
    x.exits(s["delete_clause"], 0)
    x.equal("the delete names the link it breaks", broken(s["delete_clause"]), [f"{TC_REDEEMED}.refines -> {CL_REDEEMED}"])
    done = s["gate14_broken"]
    x.exits(done, 1)
    dangling = having(blocking(done), "E700")
    x.equal("E700 on the criterion, owned by step 14", keys(dangling), {("E700", TC_REDEEMED, "step:14"): 1})
    x.check("E700 names the field and the id that is gone", bool(dangling) and all(word in words(dangling[0]) for word in ("refines", CL_REDEEMED)), [words(finding) for finding in dangling])
    x.exits(s["delete_criterion"], 0)

    # The entry of an extension is deleted: each of its two files is now a file no entry declares, one finding each.
    x.exits(s["delete_entry"], 0)
    done = s["gate13_files_without_entry"]
    x.exits(done, 1)
    found = blocking(done)
    x.equal("two findings block step 13, both E520 of step 13", [(finding["code"], finding.get("owner")) for finding in found], [("E520", "step:13")] * 2)
    for place in (S1, D1):
        said = [words(finding) for finding in found if f"{place}:" in words(finding) or finding.get("file") == place]
        x.check(f"one of them says that no entry declares {place}, and the two ways out (declare it, or take the file away)", len(said) == 1 and f"no entry of {MANIFEST} declares it" in said[0] and "declare" in said[0].replace("declares it", "") and re.search(r"delete|remove|move", said[0]), [words(finding) for finding in found])

    # The files are removed while the schema of the other extension still links to a kind they declared: ONE finding, on that schema, at the link.
    pointer = "/properties/delivery_rules/items/properties/relies_on"
    done = s["gate13_kind_gone"]
    x.exits(done, 1)
    found = blocking(done)
    x.equal("one finding blocks step 13, an E520 of step 13", [(finding["code"], finding.get("owner")) for finding in found], [("E520", "step:13")])
    x.check("it names the schema file, the link and the kind that is not declared", bool(found) and all(word in words(found[0]) for word in (S2, pointer, "'token-policy'", "not a declared kind")), [words(finding) for finding in found])
    for name in ("stale_refused", "node_refused", "status_refused"):
        done = s[name]
        x.exits(done, 1, "the graph is not built while a schema is refused")
        refused = refusal(done)
        x.check(f"{done.argv[0]} refuses with that one finding: the schema file and the link", len(refused) == 1 and all(word in words(refused[0]) for word in (S2, pointer, "'token-policy'")), [words(finding) for finding in refused] or done.said)

    # The schema is corrected at the place the finding names; what still names the removed extension is taken away; the lock follows.
    for position in range(3):
        x.exits(s[f"delete_relies_on_{position}"], 0)
    x.exits(s["delete_tc_validity"], 0)
    x.exits(s["delete_tc_expired"], 0)
    x.exits(s["prune"], 0)
    final_1 = read(FINAL / Path(D1).name)
    gone = [link for link in links_in(final_1) if link[0] != CL_REDEEMED] + [(rule, "relies_on", POLICY) for rule in (RULE_ONE, RULE_LIFETIME, RULE_PLACEMENT)]
    pruned = sorted((entry["source"], entry["field"], entry["target"]) for entry in (s["prune"].json() or {}).get("pruned", []))
    x.equal("attest --prune removes the entry of each link that is gone: those of the removed items, and the rules' links to the policy (14)", (pruned, len(gone)), (sorted(gone), 14))
    x.exits(s["attest_14"], 0)
    x.equal("the rules changed (a link less): the criteria that refine them are accepted again", sorted(attested(s["attest_14"])), sorted([(TC_SINGLE_LINK, "refines", RULE_ONE), (TC_LIFETIME, "refines", RULE_LIFETIME)]))

    # The end: step 13 is clear and nothing names a node of the removed extension.
    x.equal("no link is suspect", suspect_total(s["stale_end"]), 0)
    done = s["gate13"]
    x.exits(done, 0)
    x.equal("the step gate of 13 says CLEAR", (gate(done).get("result"), [key(finding) for finding in blocking(done)]), ("clear", []))
    removed_nodes = (ENTRY_1, KEY, POLICY, CL_EXPIRES, CL_REDEEMED, CL_BOUND)
    x.equal("no finding of the gate names a node or a file of the removed extension", [key(finding) for finding in not_blocking(done) if any(node in words(finding) for node in (*removed_nodes, stem_of(ENTRY_1)))], [])
    x.equal("no finding of the gate is about the lock", [key(finding) for finding in not_blocking(done) if finding["code"] in ("E761", "E762", "E763")], [])
    label = [finding for finding in gate(done).get("gate_owned", []) if finding["code"] == "E210" and "cn:core:governance_label:security" in words(finding)]
    x.check("the label that only the removed entry used is reported as listed and not used (E210, the merge gate's)", len(label) == 1 and "canonical_refs_used_extra" in words(label[0]), [words(finding) for finding in gate(done).get("gate_owned", [])])
    x.done()


# --- 5b removal in the order the text gives ------------------------------------------------------------------------------


def _users_from_outside(done: Done) -> dict[str, set[tuple[str, str, int]]]:
    """``node show ... --json``: per node, the links in from nodes of other kinds than the first extension's, as ``(field, kind of the holder, count)``."""
    return {
        node["id"]: {(link["verb"], link["kind"], link["count"]) for link in node.get("incoming", []) if link["kind"] not in KINDS_1}
        for node in (done.json() or {}).get("nodes", [])
    }


def _names_removed(text: str, names: Iterable[str]) -> list[str]:
    return [name for name in names if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text)]


def test_stage_5b_an_extension_is_removed_in_the_order_of_the_text_and_the_graph_is_read_after_every_step(stages: Stages) -> None:
    """Every expectation is from the bullet "Removing an extension" of prompt 13: its six numbered steps, what it announces at
    the gate between them, and what it promises at the end."""
    base, s = _baseline(stages), _stage5b(stages)
    x = Expectations("stage 5b (removal in the order of the text)")
    to_the_rules = {(TC_SINGLE_LINK, "refines", RULE_ONE), (TC_LIFETIME, "refines", RULE_LIFETIME)}
    """The rules lose a link in step 1, and a node's links are part of its text (design 4.5): the two links to them are suspect until step 5."""

    def read_at(name: str, step: str) -> None:
        done = s[name]
        x.exits(done, 0, f"the graph is read after step {step}")
        x.equal(f"after step {step} stale lists the links to the two rules that changed, and no other", {(holder, link, target) for found in suspects(done).values() for holder, link, target, _cause in found}, to_the_rules)

    # The instrument of step 1: `links in` of node show says what still uses a node.
    x.exits(s["uses_text"], 0)
    x.says(s["uses_text"], "links in", what="node show of the policy")
    users = _users_from_outside(s["uses_before"])
    x.equal(
        "before the removal, node show counts the users of each node of the extension from outside it: a criterion for the policy and for two clauses, the three rules for the policy",
        users,
        {KEY: set(), POLICY: {("refines", "task-criterion", 1), ("relies_on", "delivery-rule", 3)}, CL_EXPIRES: {("refines", "task-criterion", 1)}, CL_REDEEMED: {("refines", "task-criterion", 1)}, CL_BOUND: set()},
    )

    # (1) What uses its nodes goes first.
    for found, verifier in ((TC_VALIDITY, FIX_EXPIRED), (TC_EXPIRED, FIX_EXPIRED), (TC_REDEEMED, FIX_REUSED)):
        done = s[f"delete_{found}"]
        x.exits(done, 0)
        x.equal(f"the delete of {found} removes its lock entries and breaks nothing", (sorted(lock_entries(done, "removed")), broken(done)), (sorted([(found, "refines", REFINED[found]), (found, "verified_by", verifier)]), []))
    for position in range(len(RULES)):
        x.exits(s[f"delete_relies_on_{position}"], 0, "the field out of an item, by the command of the text")
    read_at("stale_1", "1")
    x.equal("after step 1 nothing outside the extension uses a node of it", _users_from_outside(s["uses_after"]), {node: set() for node in EXTENSION_1[1:]})

    # (2) The entry.  The gate reports its two files as files no entry declares, and nothing else.
    x.exits(s["delete_entry"], 0)
    x.equal("the delete of the entry breaks nothing", broken(s["delete_entry"]), [])
    read_at("stale_2", "2")
    done = s["gate13_2"]
    x.exits(done, 1, "the two files have no entry")
    found = blocking(done)
    x.equal("after step 2 two findings block step 13, both E520 of step 13", [(finding["code"], finding.get("owner")) for finding in found], [("E520", "step:13")] * 2)
    for place in (S1, D1):
        said = [words(finding) for finding in found if f"{place}:" in words(finding) or finding.get("file") == place]
        x.check(f"one of them says that no entry declares {place}", len(said) == 1 and f"no entry of {MANIFEST} declares it" in said[0], [words(finding) for finding in found])

    # (3) Its two files.  The gate no longer reports them, and nothing blocks step 13.
    x.equal("git rm of the two files, as the text writes it, removes them", s.notes["git_rm"], "removed")
    x.equal("the folder holds the two files of the other extension", s.notes["files_left"], sorted([Path(S2).name, Path(D2).name]))
    read_at("stale_3", "3")
    done = s["gate13_3"]
    x.exits(done, 0, "the files are gone")
    x.equal("after step 3 nothing blocks step 13", [key(finding) for finding in blocking(done)], [])

    # (4) Its label.
    x.exits(s["delete_label"], 0)
    x.equal("the manifest lists the label of the other entry alone", s.notes["labels"], [LABEL_2])
    read_at("stale_4", "4")

    # (5) The lock: the entries of the links that are gone, then each holder stale lists.
    x.exits(s["prune"], 0)
    gone = [*s.notes["links_of_extension_1"], *((rule, "relies_on", POLICY) for rule in RULES)]
    pruned = sorted((entry["source"], entry["field"], entry["target"]) for entry in (s["prune"].json() or {}).get("pruned", []))
    x.equal("attest --prune removes the entry of each link that is gone: those of the items of the extension, and the rules' links to the policy (16)", (pruned, len(gone)), (sorted(gone), 16))
    read_at("stale_5", "5 (after the prune)")
    x.equal("the holders stale lists are the two criteria", sorted(s.notes["holders"]), sorted(holder for holder, _link, _target in to_the_rules))
    for holder, link, target in sorted(to_the_rules):
        done = s.runs.get(f"attest_{holder}")
        x.check(f"attest {holder} --yes accepts its link", done is not None and done.code == 0 and attested(done) == [(holder, link, target)], "stale did not list it" if done is None else f"exit {done.code}: {done.said}")
    x.exits(s["stale_end"], 0, "the graph is read after step 5")
    x.equal("no link is suspect", suspect_total(s["stale_end"]), 0)

    # (6) The step gates of 13 and 14: as they were with the extension, less what it answered.
    done = s["gate13"]
    x.exits(done, 0)
    x.equal("the step gate of 13 says CLEAR", (gate(done).get("result"), [key(finding) for finding in blocking(done)]), ("clear", []))
    x.equal("its one warning is the open item of the other extension", keys(gate(done).get("own_warnings", [])), {("W630", OPEN_ITEM, "step:13"): 1})
    x.equal("no finding of the gate of 13 is about the lock or about a label the manifest lists and does not use", [key(finding) for finding in not_blocking(done) if finding["code"] in ("E761", "E762", "E763", "E210")], [])
    done = s["gate14"]
    x.exits(done, 1, "the start host's own findings")
    added, removed = _gate14_difference(done, base)
    x.equal("the removal leaves nothing that blocks step 14", added, {})
    x.equal(
        "of the start host, what the rules of the other extension answer stays answered; the criterion only the removed clause derived from is unused again",
        removed,
        {("E740", FR_REQUEST, "step:14"): 1, ("E566", FR_REQUEST, "step:14"): 1},
    )

    # What the removal leaves behind: nothing.
    merge = s["merge"]
    everything = [*blocking(s["gate13"]), *not_blocking(s["gate13"]), *blocking(s["gate14"]), *not_blocking(s["gate14"]), *(finding for check in merge_checks(merge).values() for finding in check.get("findings", []))]
    removed_names = (*EXTENSION_1, CL_REDEEMED_OLD, CL_SIGNATURE, stem_of(ENTRY_1), *KINDS_1)
    x.equal("no finding of the step gates of 13 and 14 or of the merge gate names a node, a kind or a file of the removed extension", [f"{finding['code']} {words(finding)}" for finding in everything if _names_removed(f"{words(finding)} {finding.get('node_id') or ''} {finding.get('file') or ''}", removed_names)], [])
    x.equal("nor a criterion that was deleted", [f"{finding['code']} {words(finding)}" for finding in everything if _names_removed(f"{words(finding)} {finding.get('node_id') or ''}", (TC_VALIDITY, TC_EXPIRED, TC_REDEEMED))], [])
    x.exits(merge, 1, "the start host's own debt, and the open item of the other extension")
    of_the_merge = [finding for check in merge_checks(merge).values() for finding in check.get("findings", [])]
    x.equal("the merge gate has no E210 about the manifest", [words(finding) for finding in of_the_merge if finding["code"] == "E210" and (MANIFEST in f"{words(finding)} {finding.get('file') or ''}" or "canonical_refs_used" in words(finding))], [])
    x.equal("the merge gate has no E762", [words(finding) for finding in of_the_merge if finding["code"] == "E762"], [])
    added, removed = _merge_difference(merge, base)
    x.equal("beyond the start host the merge gate has the open item of the other extension (E631) and nothing of the removal", [code for (code, _node, _owner), count in added.items() for _ in range(count)], ["E631"])
    x.equal("and the start host's findings that the other extension answers are gone", removed, {("E740", FR_REQUEST, "step:14"): 1, ("E566", FR_REQUEST, "step:14"): 1})
    x.equal("the manifest declares the other extension alone", s.notes["entries"], [ENTRY_2])
    x.equal("the lock names no node of the removed extension", [entry for entry in s.notes["lock"] if set(entry) & set(EXTENSION_1)], [])
    done = s["node_gone"]
    x.exits(done, 1, "a node of the removed extension")
    refused = refusal(done)
    x.check(
        "node show says that the policy does not exist (and not that a schema is refused)",
        len(refused) == 1 and POLICY in words(refused[0]) and refused[0].get("code") != "E520" and re.search(r"no node|not a node|not found|does not exist|unknown|no such", words(refused[0]), re.IGNORECASE),
        [f"{finding.get('code')} {words(finding)}" for finding in refused] or done.said,
    )
    x.done()


# --- 6 a branch and the merge gate -------------------------------------------------------------------------------------


def _merge_difference(done: Done, base: Session) -> tuple[dict[Key, int], dict[Key, int]]:
    """The errors of the merge gate beyond the start host's, and the start host's that are gone."""
    return difference(keys(merge_errors(done), without=NOT_JUDGED), keys(merge_errors(base["merge"]), without=NOT_JUDGED))


REACHED_SINCE_THE_START = {("E740", FR_REQUEST, "step:14"): 1, ("E566", FR_REQUEST, "step:14"): 1, ("E740", "ac-password-reset-2", "step:14"): 1}
"""What the extensions take from the start host's findings: the request FR is used and reached through the rules, and a parked clause derives from the criterion."""


def test_stage_6_the_merge_gate_fails_on_the_open_item_of_a_data_file_until_it_is_deleted(stages: Stages) -> None:
    base, s = _baseline(stages), _stage6(stages)
    x = Expectations("stage 6 (a branch and the merge gate)")

    # An open item of a data file is an open item of step 13: W630 at the step gate, E631 at the merge gate (guide, "Open items").
    done = s["merge_open"]
    x.exits(done, 1)
    check = merge_checks(done).get("merge-open-items", {})
    x.equal("merge-open-items fails with one error", (check.get("status"), check.get("error_count")), ("FAIL", 1))
    open_items = [finding for finding in check.get("findings", []) if finding["code"] == "E631"]
    x.check("E631 names the item, the data file and the node the question is about, and is the merge gate's", len(open_items) == 1 and open_items[0].get("owner") == "merge-check" and all(word in words(open_items[0]) for word in (OPEN_ITEM, D2, NFR)), [words(finding) for finding in check.get("findings", [])])
    added, removed = _merge_difference(done, base)
    x.equal("beyond the start host the merge gate has the one E631 and nothing else", [code for (code, _node, _owner), count in added.items() for _ in range(count)], ["E631"])
    x.equal("and the start host's findings that the extensions answer are gone", removed, REACHED_SINCE_THE_START)
    done = s["gate13_open"]
    x.exits(done, 0, "an open item is a warning within its step")
    warnings = [finding for finding in gate(done).get("own_warnings", []) if finding["code"] not in NOT_JUDGED_WARNINGS]
    x.equal("the step gate of 13 is CLEAR with the item as its warning", (gate(done).get("result"), [key(finding) for finding in blocking(done)], keys(warnings)), ("clear", [], {("W630", OPEN_ITEM, "step:13"): 1}))

    # An answer does not close the item: it is applied, then the item is deleted (design 7, "Open only").
    x.exits(s["decide"], 0)
    done = s["merge_decided"]
    x.exits(done, 1)
    answered = [finding for finding in merge_checks(done).get("merge-open-items", {}).get("findings", []) if finding["code"] == "E631"]
    x.check("E631 stays, says the answer is known and that the item is to be deleted", len(answered) == 1 and all(word in words(answered[0]) for word in (OPEN_ITEM, "known", "delete the item")), [words(finding) for finding in answered])
    x.exits(s["delete_item"], 0)
    x.exits(s["backlog"], 0)
    x.equal("the backlog is empty", ((s["backlog"].json() or {}).get("summary") or {}).get("items"), 0)
    done = s["gate13"]
    x.exits(done, 0)
    x.equal("the step gate of 13 is CLEAR with no warning of an open item", (gate(done).get("result"), [key(finding) for finding in gate(done).get("own_warnings", []) if finding["code"] not in NOT_JUDGED_WARNINGS]), ("clear", []))

    # The merge gate of the branch: the start host's debt, less what the extensions answer, and nothing of the extensions.
    done = s["merge"]
    x.exits(done, 1, "the start host's own debt")
    x.equal("merge-open-items passes", merge_checks(done).get("merge-open-items", {}).get("status"), "PASS")
    added, removed = _merge_difference(done, base)
    x.equal("the extensions add no error to the merge gate", added, {})
    x.equal("and the start host's findings that the extensions answer are gone", removed, REACHED_SINCE_THE_START)
    x.equal("no error of the merge gate names a node of an extension", [key(finding) for finding in merge_errors(done) if names_extension(words(finding))], [])
    x.done()


# --- 7 the milestone --------------------------------------------------------------------------------------------------


def _close_errors(done: Done) -> list[dict[str, Any]]:
    return list((done.json() or {}).get("errors", []))


def _by_code(found: Iterable[Mapping[str, Any]]) -> dict[str, list[str]]:
    listed: dict[str, list[str]] = {}
    for finding in found:
        listed.setdefault(finding["code"], []).append(str(finding.get("node")))
    return {code: sorted(nodes) for code, nodes in listed.items()}


NESTED = (f"{CL_EXPIRES} ({POLICY})", f"{CL_REDEEMED} ({POLICY})")
"""A nested obligation as a pack lists it: with its holder in brackets, as a core criterion is listed with its FR."""


def _unbound_words(x: Expectations, what: str, message: str, verifier: str, had: Mapping[str, Mapping[str, Any]], obligation: str) -> None:
    """The words of "no binding of this verifier proves this node": the verifier is bound (*had*: the bindings of the host then), so
    the finding names a binding of it, does not say it has none, names the obligation, and gives a bind command with ``--proves``.

    Which ids follow ``--proves`` is the tool's to work out; that the command is accepted and clears the finding is checked by running it.
    """
    bound = sorted(binding for binding, record in had.items() if verifier in record["verifies"])
    x.check(f"{what}: the finding names a binding the verifier has ({', '.join(bound) or 'none on the host'})", any(binding in message for binding in bound), message)
    x.check(f"{what}: it does not say that {verifier} has no binding", "has no binding" not in message, message)
    x.check(f"{what}: it names the obligation that no binding proves ({obligation})", obligation in message, message)
    given = _given_bind(message, "c", "g")
    x.check(f"{what}: the command it gives binds {verifier} with --proves", given is not None and given[:3] == ["verify", "bind", verifier] and "--proves" in given[:-1], message)


def test_stage_7_the_milestone_builds_and_proves_the_obligations_of_the_extensions(stages: Stages) -> None:
    base, s = _baseline(stages), _stage7(stages)
    x = Expectations("stage 7 (the milestone)")
    all_criteria = sorted(CRITERIA)

    # Before any plan item: five criteria nothing realises and nothing proves.
    x.exits(s["status_ms_before"], 0)
    proofs = {found["criterion"]: found["proof"] for found in (s["status_ms_before"].json() or {}).get("criteria", [])}
    x.equal("status --milestone lists the seven criteria", sorted(proofs), sorted([*CRITERIA, *START_CRITERIA]))
    x.equal("the two of the start host are proven, the five of the extensions are not", ({found: proofs.get(found) for found in START_CRITERIA}, [found for found in CRITERIA if proofs.get(found) == "proven"]), ({found: "proven" for found in START_CRITERIA}, []))
    done = s["close_check_before"]
    x.exits(done, 1)
    x.equal("the close gate: E810 and E811 for each of the five criteria, and the sign-off (E814)", _by_code(_close_errors(done)), {"E810": all_criteria, "E811": all_criteria, "E814": [MS]})

    # The pack of the planner: the obligations of both extensions, a nested one with its holder, the context nodes they link to (guide, "The life of an extension").
    x.exits(s["pack_16a"], 0)
    planner, before = pack(s["pack_16a"]), pack(base["pack_16a"])
    x.equal("pack 16a keeps the obligations of the start host", [item for item in before.get("obligations", []) if item not in planner.get("obligations", [])], [])
    x.equal(
        "pack 16a lists the five obligations the criteria refine, each nested clause with its policy in brackets",
        sorted(item for item in planner.get("obligations", []) if item not in before.get("obligations", [])),
        sorted([POLICY, RULE_ONE, RULE_LIFETIME, *NESTED]),
    )
    x.equal("pack 16a lists the context nodes those obligations link to under extension context", sorted(planner.get("extension context", [])), sorted([CHANNEL, KEY]))

    # Plan items by path, each accepted; then the gate asks for execution, not for realisation.
    x.exits(s["plan_pattern"], 0)
    for item, realised in ITEMS.items():
        x.exits(s[f"plan_item_{item}"], 0)
        x.exits(s[f"attest_{item}"], 0)
        x.equal(f"attest accepts the realises link of {item}", attested(s[f"attest_{item}"]), [(item, "realises", realised)])
    done = s["close_check_planned"]
    x.exits(done, 1)
    x.equal("the close gate: E811 for the five criteria, E812 for the five items, and E814", _by_code(_close_errors(done)), {"E811": all_criteria, "E812": sorted(ITEMS), "E814": [MS]})

    # The packs of the implementer and of the reviewer.
    for name in ("pack_16b_clause", "pack_16b_policy", "pack_16b_rule", "pack_16b_rule_lifetime", "pack_16c"):
        x.exits(s[name], 0)
    x.check("pack 16b of the item of a clause lists the clause with its policy in brackets", NESTED[0] in pack(s["pack_16b_clause"]).get("obligations", []), pack(s["pack_16b_clause"]).get("obligations"))
    builder = pack(s["pack_16b_policy"])
    x.check("pack 16b of the item of the policy lists the policy, and the key it relies on under extension context", POLICY in builder.get("obligations", []) and KEY in builder.get("extension context", []), {name: builder.get(name) for name in ("obligations", "extension context")})
    for name, rule in (("pack_16b_rule", RULE_ONE), ("pack_16b_rule_lifetime", RULE_LIFETIME)):
        builder = pack(s[name])
        x.check(f"pack 16b of the item of {rule} lists the rule", rule in builder.get("obligations", []), builder.get("obligations"))
        x.equal(
            f"its extension context lists the channel the rule is part of and the policy of the other extension it relies on (one hop: not the key of that policy)",
            sorted(builder.get("extension context", [])),
            sorted([CHANNEL, POLICY]),
        )
    reviewer = pack(s["pack_16c"])
    x.equal("pack 16c lists the five obligations, each nested clause with its policy in brackets", sorted(item for item in reviewer.get("obligations", []) if names_extension(item)), sorted([POLICY, RULE_ONE, RULE_LIFETIME, *NESTED]))
    x.equal("pack 16c lists the context nodes under extension context", sorted(reviewer.get("extension context", [])), sorted([CHANNEL, KEY]))

    # Execution records; the gate then asks only for proof.
    for item in ITEMS:
        x.exits(s[f"record_{item}"], 0)
    done = s["close_check_recorded"]
    x.exits(done, 1)
    x.equal("the close gate: E811 for the five criteria, and E814", _by_code(_close_errors(done)), {"E811": all_criteria, "E814": [MS]})

    # What E811 says.  A job with no binding at all: bind it.  A fixture that is bound for other nodes: no binding of it proves this one.
    unproven = {found: " ".join(words(finding) for finding in having(_close_errors(done), "E811", found)) for found in CRITERIA}
    for found in (TC_SINGLE_LINK, TC_LIFETIME):
        x.check(f"E811 of {found}: the job has no binding, and the command that binds it", f"its verifier {JOB} has no binding" in unproven[found] and f"specdev verify bind {JOB} --command" in unproven[found], unproven[found])
    had = s.notes["bindings_before"]
    _unbound_words(x, f"E811 of {TC_VALIDITY}", unproven[TC_VALIDITY], FIX_EXPIRED, had, POLICY)
    _unbound_words(x, f"E811 of {TC_EXPIRED}", unproven[TC_EXPIRED], FIX_EXPIRED, had, CL_EXPIRES)
    _unbound_words(x, f"E811 of {TC_REDEEMED}", unproven[TC_REDEEMED], FIX_REUSED, had, CL_REDEEMED)
    x.exits(s["status_ms_recorded"], 0)
    x.check("status --milestone says of the criterion what the close gate says", bool(unproven[TC_VALIDITY]) and unproven[TC_VALIDITY] in s["status_ms_recorded"].said, s["status_ms_recorded"].said)
    side = s.notes.get("side_at_close")
    x.check("the command the finding gives is accepted as given, once its placeholders are filled", side is not None and side["given"].code == 0, "the finding gives no command" if side is None else f"{' '.join(side['given'].argv)} -> exit {side['given'].code}: {side['given'].said}")
    if side is not None:
        after = " ".join(words(finding) for finding in having(_close_errors(side["close_check"]), "E811", TC_VALIDITY))
        x.check("and the finding is cleared: the gate no longer asks to bind the fixture for this criterion", "verify bind" not in after and "has no binding" not in after, after)

    # The bindings.  A second binding of a fixture needs --proves: without it the fixture's first binding claims its nodes (E333).
    x.exits(s["bind_without_proves"], 1, "the fixture is bound already, for the nodes of the core steps")
    x.says(s["bind_without_proves"], "E333", "ver-alpha")
    wanted = {FIX_EXPIRED: [POLICY, CL_EXPIRES], FIX_REUSED: [CL_REDEEMED], JOB: [RULE_ONE, RULE_LIFETIME]}
    for name, verifier in (("bind_expired", FIX_EXPIRED), ("bind_reused", FIX_REUSED), ("bind_job", JOB)):
        x.exits(s[name], 0, "a binding may name an obligation of an extension that lists the verifier")
        written = [sorted(record.get("proves", [])) for record in s.notes["bindings"].values() if record["verifies"] == [verifier] and set(record.get("proves", [])) & set(wanted[verifier])]
        x.equal(f"a binding of {verifier} proves the obligations named", written, [sorted(wanted[verifier])])
    x.exits(s["verify_run"], 0)
    ran = s["verify_run"].json() or {}
    x.equal("the run of the milestone runs the five bindings its criteria need, and all pass", (len(ran.get("results", [])), ran.get("passed"), ran.get("failed")), (5, 5, 0))
    x.exits(s["review"], 0)
    done = s["close_check_unsigned"]
    x.exits(done, 1)
    x.equal("the close gate: the sign-off alone", _by_code(_close_errors(done)), {"E814": [MS]})
    proofs = {found["criterion"]: found["proof"] for found in (s["status_ms_proven"].json() or {}).get("criteria", [])}
    x.equal("status --milestone says every criterion is proven", proofs, {found: "proven" for found in (*CRITERIA, *START_CRITERIA)})

    # A person signs off; the milestone closes.
    x.exits(s["sign_off"], 0)
    x.says(s["sign_off"], f"recorded so-{MS}-0001", f"signed by {PERSON['name']} <{PERSON['email']}>")
    x.exits(s["close_check_signed"], 0)
    x.equal("the close gate passes", ((s["close_check_signed"].json() or {}).get("passes"), _close_errors(s["close_check_signed"])), (True, []))
    x.exits(s["close"], 0)
    x.equal("the milestone is done", s.notes["row"].get("status"), "done")

    # The merge gate of the branch that closed it.
    done = s["merge_closed"]
    x.exits(done, 1, "the start host's own debt")
    x.equal("merge-bindings passes: the bindings of the closed milestone have evidence", merge_checks(done).get("merge-bindings", {}).get("status"), "PASS")
    added, removed = _merge_difference(done, base)
    x.equal("the closed milestone and the extensions add no error to the merge gate", added, {})
    x.equal("the tasks of a closed milestone are not checked for cross-cutting obligations: the start host's E744 is gone with what the extensions answer", removed, {**REACHED_SINCE_THE_START, ("E744", TASK, "step:14"): 1})
    x.done()


# --- 8 the release ----------------------------------------------------------------------------------------------------


def _left(done: Done) -> list[str]:
    return list((done.json() or {}).get("left", []))


def test_stage_8_release_prep_says_nothing_of_a_proven_obligation_and_names_the_one_that_is_not_built(stages: Stages) -> None:
    s = _stage8(stages)
    x = Expectations("stage 8 (the release)")

    # Every obligation in scope is built (a closed criterion refines it) and proven: release prep runs nothing and has no line about the extensions.
    done = s["prep_proven"]
    x.exits(done, 0)
    prepared = done.json() or {}
    x.equal("release prep runs nothing: the five bindings are proven for this code tree", (prepared.get("run"), len(prepared.get("already_proven", [])), prepared.get("failed")), ([], 5, []))
    x.equal("what the release gate still finds names no node of an extension, no criterion and no plan item of the life", [line for line in _left(done) if names_extension(line)], [])

    # A parked rule is set in scope: nothing refines it, and no binding of its job proves it.
    x.exits(s["scope_in"], 0)
    x.exits(s["status_unbound"], 0)
    lines = [line for line in release_lines(s["status_unbound"], "step:13") if RULE_PLACEMENT in line]
    x.check("status lists the rule under step 13 as not built (E914)", any(line.startswith("E914") and "not built" in line for line in lines), lines)
    unproven = " ".join(s.notes["unproven_at_release"])
    x.check("and as not proven (E348)", bool(unproven), lines)
    _unbound_words(x, "E348 of the rule", unproven, JOB, s.notes["bindings_before"], RULE_PLACEMENT)
    side = s.notes.get("side_at_release")
    x.check("the command the finding gives is accepted as given, once its placeholders are filled", side is not None and side["given"].code == 0, "the finding gives no command" if side is None else f"{' '.join(side['given'].argv)} -> exit {side['given'].code}: {side['given'].said}")
    if side is not None:
        after = [line for line in release_lines(side["status"], "step:13") if line.startswith("E348") and RULE_PLACEMENT in line]
        x.equal("and the finding is cleared: the release gate no longer says the rule has nothing bound to prove it", after, [])

    # It is bound and never run: not built, and no evidence.
    x.exits(s["bind_placement"], 0)
    x.exits(s["status_unproven"], 0)
    lines = [line for line in release_lines(s["status_unproven"], "step:13") if RULE_PLACEMENT in line]
    x.check("status lists the rule as not built (E914)", any(line.startswith("E914") for line in lines), lines)
    waiting = [line for line in lines if line.startswith("E347")]
    x.check("and as without evidence (E347), with the binding and the command that runs it", len(waiting) == 1 and "ver-token-placement" in waiting[0] and "specdev verify run" in waiting[0], lines)
    x.equal("no longer as unbound (E348)", [line for line in lines if line.startswith("E348")], [])
    done = s["gate14_unrefined"]
    x.exits(done, 1)
    x.equal("the step gate of 14 reports the rule as used by nothing (E740)", keys(finding for finding in blocking(done) if names_extension(words(finding)) or finding.get("node_id") in EXTENSION_NODES), {("E740", RULE_PLACEMENT, "step:14"): 1})

    # release prep runs the binding that has no evidence: the proof is there, the rule is still not built.
    done = s["prep_runs_it"]
    x.exits(done, 0)
    prepared = done.json() or {}
    x.equal("release prep runs the one binding without evidence, and it passes", (prepared.get("run"), prepared.get("passed"), prepared.get("failed")), (["ver-token-placement"], ["ver-token-placement"], []))
    about_the_rule = [line for line in _left(done) if RULE_PLACEMENT in line]
    x.check("the release gate still says the rule is not built (E914)", any(line.startswith("E914") for line in about_the_rule), about_the_rule)
    x.equal("and no longer that its proof is missing (E347, E348)", [line for line in about_the_rule if line.startswith(("E347", "E348"))], [])
    x.equal("it has no line about another node of an extension", [line for line in _left(done) if set(names_extension(line)) - {RULE_PLACEMENT}], [])

    # The cut is refused: nothing is tagged, and the refusal names the rule.
    done = s["release_refused"]
    x.exits(done, 1)
    x.equal("no tag is written", s.notes["tags"], "")
    x.check("the refusal lists the rule as not built (E914)", bool(re.search(rf"E914[^\n]*{re.escape(RULE_PLACEMENT)}", done.text)), [line for line in done.text.splitlines() if RULE_PLACEMENT in line])
    x.exits(s["park_again"], 0)
    x.exits(s["gate13"], 0)
    x.equal("the step gate of 13 says CLEAR", (gate(s["gate13"]).get("result"), [key(finding) for finding in blocking(s["gate13"])]), ("clear", []))

    # The whole life left the four files as the fixture has them.
    for name in sorted(path.name for path in FINAL.glob("*.json")):
        x.equal(f"{name} is what the fixture says the life leaves", s.notes["files"].get(name), read(FINAL / name))
    x.done()


# --- 9 what the step gate of 13 refuses --------------------------------------------------------------------------------


@dataclass
class Wanted:
    """What one mistake must give at the step gate of 13."""

    place: str
    """The file the mistake is in, as a finding names it (relative to the spec folder)."""
    says: tuple[str, ...]
    """The place of the mistake and the words an author needs, in the finding."""
    code: str = "E520"
    each: tuple[tuple[str, ...], ...] = ()
    """For a mistake that is several files: the place and words of each finding (``place`` and ``says`` are then not read)."""
    graph: bool = False
    """The graph is not built: ``stale``, ``node show`` and ``status`` are run too, and each must refuse with the same one finding."""
    strangers: tuple[str, ...] = ()
    """File stems of the folder that no finding may name: the files of the extensions the mistake is not in."""


Mistake = Callable[[Path, Subject, Expectations], Wanted]

LIFE = Subject(
    name="life", entry=ENTRY_1, context=("key_material", "key-material", "key_id"), obligation=("policies", "token-policy", "policy_id"),
    nested=(("policies", "clauses"), "policy-clause"), wrong_value=("key_material", 0, "rotation_days", "ninety", "integer"),
    wrong_id="vc:ext-01-token-policy", wrong_data_schema="vc:ext-02-reset-mail", renamed=(ENTRY_2, "delivery_rules"),
    unknown_link=(ENTRY_2, ("delivery_rules", "relies_on")), others=(stem_of(ENTRY_2),),
)
"""The first extension of the life, after stage 4: a kind of the second extension links to a kind of this one."""
EXAMPLE = Subject(
    name="example", entry="ext-01-database", context=("datastores", "datastore", "datastore_id"), obligation=("tables", "table", "table_id"),
    nested=(("tables",), "table"), wrong_value=("tables", 0, "columns", "x", "array"),
    wrong_id="vc:ext-01-db", wrong_data_schema="vc:ext-09-nowhere", renamed=("ext-01-database", "datastores"),
    unknown_link=("ext-01-database", ("tables", "verified_by")),
)
"""The extension of ``tests/fixtures/extension_example``: one extension, no nested kind."""


def _array(schema: dict[str, Any], path: tuple[str, ...]) -> dict[str, Any]:
    """The array property of *schema* at the property path *path* (each further name is a property of the items of the one before)."""
    node = schema["properties"][path[0]]
    for name in path[1:]:
        node = node["items"]["properties"][name]
    return node


def _pointer(path: tuple[str, ...]) -> str:
    return "/properties/" + "/items/properties/".join(path)


def _schema(host: Path, entry: str) -> Path:
    return host / "spec" / schema_place(entry)


def _strangers(subject: Subject, mistaken: str) -> tuple[str, ...]:
    return tuple(stem for stem in (subject.stem, *subject.others) if stem != stem_of(mistaken))


def wrong_id(host: Path, subject: Subject, x: Expectations) -> Wanted:
    edit(_schema(host, subject.entry), lambda schema: schema.update({"$id": subject.wrong_id}))
    right = f"vc:{subject.entry}"
    return Wanted(schema_place(subject.entry), ('"$id"', f'"{subject.wrong_id}"', f'"{right}"', "not checked", "not built"), graph=True, strangers=_strangers(subject, subject.entry))


def wrong_dialect(host: Path, subject: Subject, x: Expectations) -> Wanted:
    edit(_schema(host, subject.entry), lambda schema: schema.update({"$schema": "http://json-schema.org/draft-07/schema#"}))
    return Wanted(schema_place(subject.entry), ('"$schema"', "http://json-schema.org/draft-07/schema#", "draft 2020-12", "not checked", "not built"), graph=True, strangers=_strangers(subject, subject.entry))


def not_a_json_schema(host: Path, subject: Subject, x: Expectations) -> Wanted:
    edit(_schema(host, subject.entry), lambda schema: schema["properties"][subject.context[0]].update({"type": "arrray"}))
    place = f"/properties/{subject.context[0]}/type"
    return Wanted(schema_place(subject.entry), ("not a valid JSON Schema", "'arrray'", place, "not checked", "not built"), graph=True, strangers=_strangers(subject, subject.entry))


def data_names_another_schema(host: Path, subject: Subject, x: Expectations) -> Wanted:
    edit(host / "spec" / data_place(subject.entry), lambda data: data.update({"$schema": subject.wrong_data_schema}))
    return Wanted(data_place(subject.entry), ('"$schema"', f'"{subject.wrong_data_schema}"', f'"vc:{subject.entry}"'), strangers=subject.others)


def data_breaks_its_schema(host: Path, subject: Subject, x: Expectations) -> Wanted:
    section, position, name, value, wanted_type = subject.wrong_value
    edit(host / "spec" / data_place(subject.entry), lambda data: data[section][position].update({name: value}))
    return Wanted(data_place(subject.entry), (f"{section}/{position}/{name}", repr(value), f"'{wanted_type}'"), strangers=subject.others)


def entry_without_files(host: Path, subject: Subject, x: Expectations) -> Wanted:
    more = {**read(host / "spec" / MANIFEST)["extensions"][0], "extension_id": "ext-03-audit-trail", "title": "Audit Trail Specification"}
    x.exits(specdev(host, "json", "insert", "--step", "13", ".extensions", json.dumps(more)), 0, "an entry more, by the command of the guide")
    schema, data = schema_place("ext-03-audit-trail"), data_place("ext-03-audit-trail")
    return Wanted("", (), each=((schema, "ext-03-audit-trail", "has no schema", '"vc:ext-03-audit-trail"'), (data, "ext-03-audit-trail", "has no file", '"vc:ext-03-audit-trail"')), strangers=(subject.stem, *subject.others))


def files_without_entry(host: Path, subject: Subject, x: Expectations) -> Wanted:
    folder = host / "spec" / "extensions"
    shutil.copy(host / "spec" / data_place(subject.entry), folder / "ext_09_orphan.json")
    (folder / "notes.json").write_text('{"note": "kept here by mistake"}\n', encoding="utf-8")
    undeclared = f"no entry of {MANIFEST} declares it"
    return Wanted("", (), each=(("extensions/ext_09_orphan.json", undeclared), ("extensions/notes.json", undeclared, "ext_NN_<topic>.schema.json")), strangers=(subject.stem, *subject.others))


def section_not_in_schema(host: Path, subject: Subject, x: Expectations) -> Wanted:
    def promise(manifest: dict[str, Any]) -> None:
        next(entry for entry in manifest["extensions"] if entry["extension_id"] == subject.entry)["required_schema_sections"].append("rotations")

    edit(host / "spec" / MANIFEST, promise)
    return Wanted(schema_place(subject.entry), (subject.entry, "required_schema_sections[3]", "'rotations'", "not a property"), code="E320", strangers=subject.others)


def role_of_a_verifier(host: Path, subject: Subject, x: Expectations) -> Wanted:
    edit(_schema(host, subject.entry), lambda schema: schema["properties"][subject.context[0]]["x-node"].update({"role": "verifier"}))
    return Wanted(schema_place(subject.entry), (f"/properties/{subject.context[0]}", "role 'verifier'", "context and obligation-system"), graph=True, strangers=subject.others)


def step_is_set(host: Path, subject: Subject, x: Expectations) -> Wanted:
    edit(_schema(host, subject.entry), lambda schema: schema["properties"][subject.obligation[0]]["x-node"].update({"step": "13"}))
    return Wanted(schema_place(subject.entry), (f"/properties/{subject.obligation[0]}", "may not set 'step'"), strangers=subject.others)


def contract_names_no_property(host: Path, subject: Subject, x: Expectations) -> Wanted:
    edit(_schema(host, subject.entry), lambda schema: schema["properties"][subject.obligation[0]]["x-node"]["contract"].append("summary"))
    return Wanted(schema_place(subject.entry), (f"/properties/{subject.obligation[0]}", f"'{subject.obligation[1]}'", "'summary'", "no property of its item"), strangers=subject.others)


def id_not_required(host: Path, subject: Subject, x: Expectations) -> Wanted:
    name, kind, id_property = subject.context
    edit(_schema(host, subject.entry), lambda schema: schema["properties"][name]["items"]["required"].remove(id_property))
    return Wanted(schema_place(subject.entry), (f"/properties/{name}", f"'{id_property}'", f"'{kind}'", "required"), strangers=subject.others)


def kind_nested_in_itself(host: Path, subject: Subject, x: Expectations) -> Wanted:
    path, kind = subject.nested

    def nest(schema: dict[str, Any]) -> None:
        outer = _array(schema, path)
        inner = json.loads(json.dumps(outer))
        inner.pop("minItems", None)
        outer["items"]["properties"][path[-1]] = inner

    edit(_schema(host, subject.entry), nest)
    # The lead's ruling on what the texts leave open (2026-11-28): a second ``x-node`` that carries the name of the kind is, to the
    # tool, one kind declared at two places; the one finding says so and names both.  "Nested in itself" is the word of the
    # ``$ref`` way (``kind_nested_in_itself_by_ref``).  The author corrects either from its words.
    return Wanted(schema_place(subject.entry), (_pointer(path), f"'{kind}'", "declared at more than one site"), strangers=subject.others)


def kind_nested_in_itself_by_ref(host: Path, subject: Subject, x: Expectations) -> Wanted:
    path, kind = subject.nested
    edit(_schema(host, subject.entry), lambda schema: _array(schema, path)["items"]["properties"].update({path[-1]: {"$ref": "#" + _pointer(path)}}))
    return Wanted(schema_place(subject.entry), (_pointer(path), f"'{kind}'", "nested"), strangers=subject.others)


def toolkit_kind_by_ref(host: Path, subject: Subject, x: Expectations) -> Wanted:
    edit(_schema(host, subject.entry), lambda schema: schema["properties"].update({"fixtures": {"$ref": "vc:08-fixtures#/properties/fixtures"}}))
    return Wanted(schema_place(subject.entry), ("fixtures", "$ref", "toolkit kind 'fixture'"), strangers=subject.others)


def item_without_lifecycle(host: Path, subject: Subject, x: Expectations) -> Wanted:
    name, kind, _id_property = subject.context
    edit(_schema(host, subject.entry), lambda schema: schema["properties"][name]["items"]["properties"].pop("lifecycle"))
    return Wanted(schema_place(subject.entry), (f"/properties/{name}", f"'{kind}'", "lifecycle"), strangers=subject.others)


def name_of_a_toolkit_kind(host: Path, subject: Subject, x: Expectations) -> Wanted:
    entry, name = subject.renamed
    edit(_schema(host, entry), lambda schema: schema["properties"][name]["x-node"].update({"kind": "rule"}))
    return Wanted(schema_place(entry), (f"/properties/{name}", "kind 'rule'", "more than one site"), strangers=_strangers(subject, entry))


def link_to_a_kind_nobody_declares(host: Path, subject: Subject, x: Expectations) -> Wanted:
    entry, path = subject.unknown_link
    edit(_schema(host, entry), lambda schema: _array(schema, path)["x-link"]["kinds"].append("nosuch-kind"))
    return Wanted(schema_place(entry), (_pointer(path), "'nosuch-kind'", "not a declared kind"), strangers=_strangers(subject, entry))


MISTAKES: tuple[Mistake, ...] = (
    wrong_id, wrong_dialect, not_a_json_schema, data_names_another_schema, data_breaks_its_schema, entry_without_files, files_without_entry,
    section_not_in_schema, role_of_a_verifier, step_is_set, contract_names_no_property, id_not_required, kind_nested_in_itself,
    kind_nested_in_itself_by_ref, toolkit_kind_by_ref, item_without_lifecycle, name_of_a_toolkit_kind, link_to_a_kind_nobody_declares,
)
"""The mistakes of the report's stage 9 (its sixteen cases and the second way to nest a kind in itself), and a link to a kind nobody declares."""


def _example(stages: Stages) -> Path:
    return stages.get("example", lambda: example_host(stages.folder / "example"))


def _named(finding: Mapping[str, Any]) -> str:
    """Everything a finding says: its words and the file it carries."""
    return f"{words(finding)} {finding.get('file') or ''}"


@pytest.mark.parametrize("subject", [LIFE, EXAMPLE], ids=lambda subject: subject.name)
@pytest.mark.parametrize("mistake", MISTAKES, ids=lambda mistake: mistake.__name__)
def test_stage_9_one_mistake_is_one_finding_of_step_13_that_names_the_file_and_the_place(stages: Stages, tmp_path: Path, mistake: Mistake, subject: Subject) -> None:
    """Each mistake on a clean copy: of the life after stage 4 (two extensions, one linking to the other) and of the other extension fixture of the suite."""
    host = clone(_stage4(stages).host if subject is LIFE else _example(stages), tmp_path / "host")
    x = Expectations(f"stage 9 ({mistake.__name__}, {subject.name})")
    wanted = mistake(host, subject, x)
    each = wanted.each or ((wanted.place, *wanted.says),)

    done = specdev(host, "spec-check", "spec", "--step", "13", "--json")
    x.exits(done, 1)
    found = blocking(done)
    x.equal("the step gate of 13 says BLOCKED", gate(done).get("result"), "blocked")
    x.equal(f"{len(each)} finding(s) block step 13, of step 13, with the code {wanted.code}", [(finding["code"], finding.get("owner")) for finding in found], [(wanted.code, "step:13")] * len(each))
    for place, *says in each:
        about = [finding for finding in found if place in _named(finding)]
        x.check(f"one finding names {place}", len(about) == 1, [_named(finding) for finding in found])
        x.check(f"it says {', '.join(says)}", bool(about) and all(word in words(about[0]) for word in says), [words(finding) for finding in about or found])
    if mistake is files_without_entry:
        ways = [words(finding).replace("declares it", "") for finding in found]
        x.check("each gives the two ways out: declare the file in an entry, or take it away", bool(ways) and all("declare" in way and re.search(r"delete|remove|move", way) for way in ways), [words(finding) for finding in found])
    x.equal("no finding names a file of another extension", [_named(finding) for finding in found if any(stranger in _named(finding) for stranger in wanted.strangers)], [])
    x.equal("no path in a finding climbs out of the spec folder", [_named(finding) for finding in found if "../" in _named(finding)], [])
    x.equal("no finding is printed twice", [text for text, count in Counter(words(finding) for finding in found).items() if count > 1], [])

    if wanted.graph:
        for argv in (("stale", "--json"), ("node", "show", FR, "--json"), ("status", "--json")):
            done = specdev(host, *argv)
            refused = refusal(done)
            x.exits(done, 1, "the graph is not built until the schema is corrected")
            x.check(
                f"{argv[0]} refuses with the one finding of the mistake, and names no other file",
                len(refused) == 1 and wanted.place in _named(refused[0]) and all(word in words(refused[0]) for word in wanted.says[:2]) and not any(stranger in _named(refused[0]) for stranger in wanted.strangers),
                [_named(finding) for finding in refused] or done.said,
            )
    x.done()
