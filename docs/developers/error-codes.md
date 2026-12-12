# Error Codes Reference

## Validation Error Codes

### E110 UNKNOWN_CANONICAL_ID

**Trigger**: A `cn:`-prefixed ID used in a spec artifact is not registered in any loaded canon directory (toolkit core canon or project canon).  Commonly fires when `--spec-root` / `--git-root` are omitted and the project-level canon is not discovered, or when the ID is genuinely absent from all canon files.

**Resolution**: Run `specdev guide E110` for the full playbook.  Quick summary:
1. Re-run the check with the correct flags so the project canon is loaded:
   ```
   specdev spec-check spec --repo-root ./devspec_toolkit --spec-root ./spec --git-root .
   ```
2. If the ID is new, declare it in `canonical_proposals` in the artifact, then promote with `specdev canon-accept`.

**See also**: E120, E211.

### E120 CANONICAL_KIND_MISMATCH

**Trigger**: A canonical reference (`{id, kind, version}`) resolves to a registered canon entry whose `kind` differs from the `kind` declared on the reference — e.g. a spec artifact references `cn:project:foo` with `kind: "api"` but the canon registry has that ID registered under `kind: "capability"`. Raised by `CanonRegistry.validate_ref` in `tools/specdev_tools/canonical/registry.py`.

**Resolution**: Fix the `kind` field on the reference to match the canon entry's registered kind, or — if the reference's kind is actually correct — correct the canon entry's `kind` at its source of truth and re-run `specdev canon-accept` to re-promote it.

**See also**: E110.

### E520 UNRESOLVED_INPUT / SCHEMA_NOT_FOUND

**Trigger**: A validator could not resolve a required input and fails closed rather than crashing. These message families share this code:
- `UNRESOLVED_INPUT` — a required directory, file, or spec input was missing or unreadable (e.g. `missing_spec_dir`, `missing_canon_dir`, `invalid_json`), or a CLI input precondition was not met.
- A seed listed in the manifest is empty (`specdev seed-lint`): `E520 Seed 'seed-a' path 'docs/seed/a.md' is empty (a seed that a step reads must hold text)`. The file exists but holds nothing or only whitespace; write the seed text into it.
- `schema_not_found` — the schema registry could not load the schema for a `$schema` URI. As of 1.1.0, `specdev validate` / `spec-check` fail closed on **all** registry I/O errors (previously only `FileNotFoundError` was caught; `PermissionError` and other `OSError`s now route here instead of escaping uncaught). The step-11 validator likewise emits a structured `E520` for a `threats[]` entry that is not an object.
- `docs_impact` content validation — the step-16 validator (`step_16.py`) emits `E520` when a milestone plan has code-change actions (non-doc `file_create`/`file_edit` targets) but `plan.docs_impact` is missing, its `status` is not `"required"`, `docs_touched` is empty, or a `docs_touched` entry does not match a `doc_paths` pattern from `seed_manifest.json`.
- The file boundary of a milestone plan — the step-16 validator (`step_16.py`) emits `E520` when the `target` of a `file_create` or `file_edit` action matches no pattern of `plan.summary.target_file_patterns` and is not listed in `plan.summary.milestone_supporting_files`: `Action 'a02' of plan item 'PWRESET_CONFIRM_01' targets 'src/auth/session.ts', which plan.summary.target_file_patterns does not cover: add a pattern for it, or change the action.` Add a pattern that covers the path, or change the action. The plan of a milestone closed by a migration is not compared. A file listed in `execution.files_touched` is compared with the patterns in the same way (`File '<path>' is touched by implementation but not covered by target_file_patterns.`); the 1.2.0 loop does not write that list.
- A write that plans from the graph (`specdev json patch|insert|delete --id`, `json insert --step`, `step create`, `node rename`, `node rename --label`, `attest --prune`, `attest --yes`, and `step ready`; a `--dry-run` of the writers is refused as well, an `attest` preview is not) refused because a spec file cannot be read, so the links it holds are not in the graph: `E520 json patch --id refused: 04_fr_list.json cannot be read, so the links it holds are not in the graph and the lock cannot be checked against them; repair the file, then run the command again` (the command is named at the start, with its flags for `attest`: `E520 attest --yes --dry-run refused: ...`, `E520 attest --prune --dry-run refused: ...`; exit 1, nothing written; it follows the line `specdev json: could not read 04_fr_list.json; the answer may be incomplete` on stderr). `step ready` prints `E520 step ready refused: 04_fr_list.json cannot be read, ...` in the same form. `stale`, `coverage`, `node` and an `attest` preview (no `--yes`, bare or with `--dry-run`, exit 0) print the same kind of warning and then an answer that may be incomplete. `specdev lock merge` reports E520 for a version file it cannot read (`E520 cannot read the base version nope.json of p: [Errno 2] No such file or directory: 'nope.json'`).
- `spec-check --step` and `spec-check --paths` refuse with one finding and exit 1 (on stderr in text mode, as JSON on stdout with `--json`) when the spec folder does not exist (`E520 UNRESOLVED_INPUT missing_spec_dir <dir>`), when the toolkit's `tools/error_ownership.json` is missing or unreadable (`E520 UNRESOLVED_INPUT ownership_table <path>: unreadable or not a JSON object`), or when its `tools/step_order.json` is unreadable (`E520 <path> step order is unreadable: No such file or directory`; for a file that is not JSON the reason is the parser's, such as `Expecting property name enclosed in double quotes: line 1 column 2 (char 1)`). A schema E520 that the gate reports is owned by the step of the file (`step:04`) and carries `file` and `jq_path` in `--json`: `04_fr_list.json` and `.functional_requirements[0].scope`, or `.` for an error of the whole file.
- The files of an extension (step 13, owner `step:13`; the texts and what to do are in [extension_schemas.md](extension_schemas.md), "Findings"). The step-13 validator reports an entry of the manifest with no schema file or no data file (`13_extension_manifest.json: Extension 'ext-01-database' has no schema: expected extensions/ext_01_database.schema.json (a JSON Schema whose "$id" is "vc:ext-01-database")`), a JSON file of `spec/extensions/` that no entry declares, files there when the spec has no manifest, and a schema file that is no JSON Schema, has a `$id` other than the one its file name gives, names another dialect than draft 2020-12, has a `$id` inside it that takes the URI of another schema (`has at /$defs/base/$id the "$id" of a toolkit schema ("vc:core:step-base"); a "$id" inside a file gives its schema that URI, and a URI names one schema: remove it, or give it a URI no other schema has`), has a definition that refers to itself through an in-place applicator or a `$ref` or `$dynamicRef` that resolves to nothing, refers to a refused schema of the folder (`refers at /properties/t/$ref ("vc:ext-01-database#/properties/datastores/items/properties/tables") to the schema extensions/ext_01_database.schema.json, which is refused: correct that file first (its own finding says why)`), is nested too deep to be read (`is nested too deep to be read: its objects and arrays go down more than the 100 levels the toolkit follows`), or has `$ref`s that go through more than 100 schemas in a row (`has "$ref"s that go through more than 100 schemas in a row (from the "$ref" at /properties/datastores/items/properties/tables/items/allOf/1/$ref), more than the toolkit follows`). A file within the 100 levels read by a caller with too little of the stack left is not checked in that call and nothing in it is called wrong (`Extension schema extensions/ext_01_database.schema.json was not checked in this call: checking it needs more of the stack than this call has left (its nesting is within the 100 levels the toolkit follows). Nothing in it was found wrong; in this call its data file extensions/ext_01_database.json is not checked and the graph of this spec is not built`); the walk of the kinds in the same case is one E520 on the folder (`the extension schemas of the spec folder (extensions/*.schema.json) were not checked in this call: reading the node kinds they declare needs more of the stack than this call has left (each is within the 100 levels and the 100 "$ref"s in a row the toolkit follows). Nothing in them was found wrong; in this call no kind of an extension is loaded and the graph of this spec is not built`). When the kinds are known (a walk of them that ended earlier in the process is remembered) and only the validation of the data file runs out of stack, it is one E520 on the data file: `Extension data file extensions/ext_01_database.json was not checked in this call: checking it against its schema needs more of the stack than this call has left. Nothing in it was found wrong`. None of these is remembered: a later call with the stack it needs checks the files, so there is nothing to correct; run the command again from a shell. A data file whose `$schema` is not the URI of its file name is `schema_uri_mismatch`. A declared extension whose schema file is missing is one finding, the entry's `13_extension_manifest.json: Extension '<id>' has no schema: ...`; `specdev validate` on the data file alone says `schema_not_found` with the place the schema is read from. A schema file that is refused is one finding, on the schema file (`Extension schema extensions/ext_01_database.schema.json has the "$id" ...; its file name gives .... Until it is corrected, its data file extensions/ext_01_database.json is not checked and the graph of this spec is not built`): no line about its data file comes with it (a schema that refers to it is refused too, with its own line), and the graph commands (`stale`, `node`, `status`) refuse with the same finding. A file of the folder that no entry declares is one finding too, with the two ways out (`...: no entry of 13_extension_manifest.json declares it; declare the extension '<id>' in 13_extension_manifest.json (an entry with that extension_id), or delete the file`). Extension schemas whose kinds or links the graph cannot use give one E520 that lists every line (`the extension schemas of the spec folder (extensions/*.schema.json) declare node kinds or links the graph cannot use; no kind of an extension is loaded and the graph of this spec is not built until each line is corrected in the schema it names: ...`; the lines are in [schema-annotations.md](schema-annotations.md), "An extension schema"). A file that has the `$schema` of an extension and is not at the place of that extension's data file is `schema_uri_mismatch` too, and the check that reads it owns the finding: `the file copy_db.json has the "$schema" "vc:ext-01-database", the schema of the extension data file extensions/ext_01_database.json of the spec folder, which judges that file and no other: move this file there if it is that data file, and give it a "$schema" of its own if it is not` (a copy of the data file at `spec/copy_db.json`; the step gate lists it under GATE-OWNED, `merge-check`). A data file left at the place 1.1.1 kept it (`spec/ext_01_database.json`) is not that finding: it is the one step-13 finding of its entry, which names the move (`13_extension_manifest.json: Extension 'ext-01-database' has no file: expected extensions/ext_01_database.json (its "$schema" is "vc:ext-01-database"); the file ext_01_database.json at the top of the spec folder, where 1.1.1 kept it, is that file: move it to extensions/ext_01_database.json, next to its schema extensions/ext_01_database.schema.json`), and it blocks the step gate of 13. For a command run on the `extensions` folder itself the message ends `If the folder called extensions that this command took for the spec folder is the extensions folder of a spec, the file is where it belongs: run the command on the spec folder, or name the spec folder with --spec-root`.
- A write that puts a hash into the trace lock (`specdev json patch|insert|delete --id`, `json insert --step`, `step create`, each with or without `--dry-run`, `attest <node-id> --yes` and `attest --step NN --yes`, each with or without `--dry-run`) refused because a seed document that the spec names is not found under the host root: the hash would be the hash of a missing file. The root is `--git-root`, or the folder that holds the spec folder. Nothing is written; exit 1. Example, on a copy whose spec folder is `h/sub/spec` and whose seed documents are at `h/docs/seed`, run from `h` with no `--git-root`: `E520 seed document docs/seed/seed_accounts.md (seed-accounts) was not found under <h>/sub; if the repository root is another folder pass --git-root`; several seeds read `seed documents A (id), B (id) were not found under ...`. With `--git-root .` the same commands ran. `node rename`, `node rename --label`, `node status` and `attest --prune` were run in that layout and were not refused. The reads that report on the lock (`stale`, `coverage`, `step ready`, an `attest` preview, `attest --prune`) print one line on stderr and then their answer: `note: seed documents not found under <h>/sub: docs/seed/seed_accounts.md (seed-accounts); their links count as suspect; if the repository root is another folder pass --git-root`; `spec-check` and `validate-all` print the same line on stderr and report the links as E763.
- `specdev verify run` found the host declarations file `spec/common/host_declarations.json` unreadable or against its schema: `E520 the host declarations <spec>/common/host_declarations.json cannot be read: .code_tree_exclusions: 'build/' is not of type 'array'; correct the file`, exit 1, nothing run. Correct the file; the next run went on.
- `specdev third-party check` (no flags) found the same file unreadable or against its schema: `E520 the host declarations <spec>/common/host_declarations.json cannot be read: .code_tree_exclusions: 'build/' is not of type 'array'; correct the file`, exit 1. Correct the file; the next run printed `every pin matches its declared sources`.
- A plan file (`impl_context/ms_<batch>_plan.json`) that is not valid against the plan schema, reported by `spec-check` (check `schema-validation`) and `specdev validate`: the action `id` is required (`E520 <plan file>:plan/spec_alignment/checklist/0/implementation/actions/0: 'id' is a required property`; resolution: `specdev json patch --id <plan-item-id> '.implementation.actions[0].id' '"a01"'`, run on a copy: the E520 was gone), and the fields of the 1.1.1 plan that 1.2.0 removed are refused as unknown properties: `execution.execution_results` and `execution.final_status` (`execution: Additional properties are not allowed ('execution_results', 'final_status' were unexpected)`), an action's `evidence`, `review.fixture_status` and `review.semantic_review.fr_coverage` (resolution: delete the field; run on a copy: no E520 was left). A plan of a milestone whose anchor row is `done` with a `close` whose `signed_off_by` is `legacy-migration` (the close record a migration writes for a milestone closed before 1.2.0) is not reported for its removed fields (run: with that close record the E520 of `execution_results` was gone). On a 1.1.1 host the migration of a later 1.2.0 work item adds the action ids; until then every action of every plan is an E520.
- `changelog_parser.py` structural validation — `validate_changelog()` in `tools/specdev_tools/core/changelog_parser.py` emits `E520` for unloadable/malformed YAML (missing file, parse error, empty or non-mapping content), plus four raw-dict structural checks run before the changelog is parsed into a dataclass: **Check 1** — `breaking` is present but not a `bool`; **Check 2** — a top-level key is not in the format's `required_fields`/`optional_fields`; **Check 3** — `version` is not valid semver or does not match the filename's version, except that a `version: "unreleased"` value in `unreleased.yaml` is exempted via an explicit unreleased-sentinel bypass; **Check 4** — a declared `source_of_truth`/`render_target` path is not a non-empty string, does not exist on disk, exists but points to a non-file path (e.g. a directory), or exists but is empty. It also emits `E520` for invalid `change.type` / `change.migration.action` values found after parsing.

**Resolution**: Supply the missing input (pass the correct `--spec-root` / `--git-root`, create the expected `spec_dir`, or fix the malformed JSON). For `schema_not_found`, confirm the `$schema` URI is registered in `tools/schema_registry.json` and that the target schema file exists and is readable. For `docs_impact` failures, set `plan.docs_impact.status` to `"required"` and list the touched doc paths in `docs_touched`, matching a pattern in `seed_manifest.json`'s `doc_paths`. For `changelog_parser.py` failures, fix the offending YAML field per the check that fired (correct `breaking`'s type, remove/rename the unknown key, fix `version` to match the filename or use the `unreleased` sentinel only in `unreleased.yaml`, or fix the `source_of_truth`/`render_target` path).

### E530 INVENTED_ENUM_OR_ID

**Trigger**: A value in a spec artifact does not match any allowed enum member, canonical ID, or registered entry.  The most common variant is a leading verb in a `command` field that is not in the toolkit or project allowlist.

**Resolution**: Run `specdev guide E530-INVENTED_ENUM_OR_ID` for the full playbook.  Quick summary: extend `spec/canon/command_prefixes.json` with the allowed verb, or register the verb as a canonical command entry and attach a sibling `command_ref`.

A second case is owned by step 10: a rule whose `cli_command` is not a command of `tools/cli_commands.json`. Run on a copy of the worked example with `"cli_command": "nonexistent-cmd"` in `spec/10_governance.json`: `spec-check spec --step 10` printed `E530  [10 own]  10_governance.json  10_governance.json: the cli_command 'nonexistent-cmd' of rule 'rule-spec-check-on-every-pr' is not a specdev command; give a command as you type it after specdev, for example spec-check or third-party check` and `RESULT: BLOCKED`; the plain run printed the same line. Give the command as you type it after `specdev`: `specdev json patch --id rule-spec-check-on-every-pr .cli_command '"spec-check"'` printed `patched rule-spec-check-on-every-pr (10_governance.json .rules[1])` and the step gate printed `RESULT: CLEAR`.

**The command-prefix check** also reads the string entries of `plan.review_requirements.test_commands`, not only the `command` of an object.

**See also**: E110.

### E125 ALIAS_SUNSET_EXPIRED

**Trigger**: A canonical alias with a past `sunset_date` is used in a spec artifact.

**Resolution**: Replace the alias with the canonical term specified in the `replaced_by` field of the alias lifecycle block.

### E211 PARTIAL_DRIFT

**Trigger**: The same term maps to different canonical IDs across different spec artifacts (N-1 updated, 1 stale).

**Resolution**: Update the stale artifact(s) to use the current canonical ID. The error message includes per-artifact paths showing which file uses which canonical ID.

### E566 UNCOVERED_FR_MILESTONE

**Trigger**: A functional requirement that is in scope (its `scope` is not `later` or `out` and its lifecycle is not `not_applicable`) and that no task criterion of step 14 reaches. A task criterion reaches an FR when it refines the FR, a node the FR contains (an acceptance criterion) or a node derived from either: the check follows the links `refines`, `realises`, `derives_from` and `mitigated_by` that point at the FR and at its acceptance criteria, then those that point at the nodes it found, until none is left; it reads no hash and no milestone state. So an API that lists the FR in `derives_from` covers it when a task criterion refines the API. Reported by `spec-check` and by the step gate (check `milestone-numbers`), not by `validate` of one file; with no graph the check is skipped (run: `--repo-root` pointing at a toolkit copy without `tools/entry_key_registry.json` gave an E520 for the missing registry and `[SKIP] milestone-numbers (graph could not be built (see the `graph` check))`). An FR that is `later` or `out` is not checked and stays listed by `specdev coverage` as exempt. Example, from the worked example, which is a partial spec: `E566 fr fr-password-reset-request is in scope but no task criterion reaches it: add a task criterion that refines it, one of its acceptance criteria or a node derived from it, or set its scope to later or out with a scope_reason`.

**Resolution**: Owner `step:14`. Two ways, both run on a copy of the worked example; the code E566 of the FR cleared and no finding came that was not there before. Add a task criterion that refines the FR, one of its acceptance criteria or a node derived from it, and list in its `verified_by` a verifier that verifies what it refines (a task criterion that refined `ac-password-reset-request-1` with a new fixture that verifies it): the new links need the attest step when they were written by path or by hand, and not when they were written with the id form `json insert --id` (see "The attest step" under [Graph Role Checks (74x)](#graph-role-checks-74x)), and the criterion also cleared the E740 of the acceptance criterion and of the FR and the E743 of the acceptance criterion. Or set the FR to `later` or `out` with a `scope_reason` (`scope: later` on the FR cleared its E566 and its E740 and needed no attest step; its acceptance criteria keep their own scope).

**Promotable**: No (error only).

### E567 INCOMPLETE_MILESTONE_DECOMPOSITION

**Trigger**: A step 09 milestone that a step 14 milestone computes schedules a node that no task criterion refines. A step 14 milestone computes a step 09 milestone when one of its task criteria refines a node the step 09 milestone schedules, or a node that node contains (a criterion that refines an acceptance criterion of a scheduled FR counts for the FR). For such a step 09 milestone, each node in its `schedules` that a task criterion could refine (an FR, an acceptance criterion, an API, an invariant, an NFR and so on) and that no task criterion refines, itself or through a node it contains, is one finding, reported on the step 09 milestone. A scheduled risk, component or environment is never reported (no task criterion can refine one). A step 09 milestone that no step 14 milestone computes is not reported here (the release check reads it), and neither is a step 14 milestone with no tasks. Reported by `spec-check` and by the step gate (check `milestone-numbers`), not by `validate` of one file. A task criterion that refines a node DERIVED from the scheduled node (an API that lists the FR in `derives_from`) does not clear E567, although it clears E566 for that FR: it has to refine the scheduled node or a node it contains (run: `fr-password-reset` scheduled, both criteria of its task refining `api-password-reset-confirm`, which derives from it, and a third criterion refining an acceptance criterion of `fr-password-reset-request`, scheduled too: E566 was silent and E567 named `fr-password-reset`, until a criterion refined its acceptance criterion `ac-password-reset-3`). The unchanged worked example has none. Example, after `fr-password-reset-request` was added to `schedules` of `milestone-account-recovery`: `E567 fr fr-password-reset-request is scheduled by milestone-account-recovery but no task criterion refines it: add a task criterion that refines it or a node it contains, or remove it from the schedules of milestone-account-recovery`.

**Resolution**: Owner `step:14`. Two ways, both run on a copy of the worked example, E567 cleared and no finding came that was not there before. Add a task criterion that refines the node or a node it contains, with a verifier, then the attest step when the links were written by path or by hand (see "The attest step" under [Graph Role Checks (74x)](#graph-role-checks-74x); the run attested the fixture, the criterion and the milestone, whose new `schedules` link had E761). Or remove the node from `schedules` of the step 09 milestone: the E761 of the milestone went with the link, the attest step found nothing to write and `attest --prune` found no entry, but the node is then unscheduled again and gets back the E740 it had before it was scheduled.

**Promotable**: No (error only).

### W584 REMEDIATION_TASK_LINK_UNKNOWN

**Trigger**: Fired in step 16a when a `review` section is present on the same Trinity-loop artifact (post-split model: 16a plan / 16b code / 16c review share one `spec/impl_context/{milestone_id}.json` file) and a `review.findings[].remediation_task.checklist_ids` entry does not resolve to any `id` in the artifact's `plan.spec_alignment.checklist[]`. Indicates the planner accepted a reviewer's remediation task without representing it as a plan checklist item.

**Resolution**: Add a checklist item to `plan.spec_alignment.checklist[]` whose `id` matches each referenced `checklist_ids` entry, or correct the `remediation_task.checklist_ids` value to reference an existing checklist item.

### E410 CANONICAL_ALIAS_COLLISION

**Trigger**: Fired in two distinct contexts:
- **Canon manifest** (`canonical/lint.py`): a canonical registry manifest contains a duplicate entry `id`, a duplicate `(kind, normalized)` alias pair, or a single alias that resolves to more than one target `id`.
- **Seed manifest** (`seed_lint.py`): `spec/common/seed_manifest.json` declares two or more `seeds[]` entries sharing the same `seed_id` value.

**Resolution**: For canon-manifest collisions, remove or rename the duplicate entry or alias in the relevant `canon/` manifest file. For seed-manifest collisions, ensure each entry in `seed_manifest.json` `seeds[]` has a unique `seed_id`; deduplicate or rename the conflicting entries.

### E150 / W150 SEED_MANIFEST_NOT_PROVIDED

**Trigger**: A step listed in `seed_manifest.json`'s `step_requirements` has no corresponding seed documents available.

**Resolution**: Ensure the step's required seeds (as declared in `spec/common/seed_manifest.json` → `step_requirements`) are present and accessible.

**Promotable**: W150 → E150.

### W553 SEED_STEP_UNKNOWN

**Trigger**: A key in `seed_manifest.json` `step_requirements` is not a recognized pipeline step in `step_order.json` (e.g. a typo such as `"9"` instead of `"09"`, a non-existent step `"02b"`, or an out-of-range value `"17"`). Real pipeline steps including `"16"`, `"16a"`, `"16b"`, and `"16c"` do not trigger this warning.

**Resolution**: Fix the typo in the `step_requirements` key to match a real step ID, or remove the phantom entry.

**Note**: W553 was previously named `SEED_STEP_OUT_OF_RANGE` (fired for any step outside 00–02a). It was repurposed in DEVSPEC-43 to fire only on genuinely unknown steps, enabling seed routing to all pipeline steps.

### W554 HARDCODED_SEED_REFERENCE

**Trigger**: A prompt file contains a literal `seed_*.md` filename (matched by the pattern `seed_\w+\.md`). `spec/common/seed_manifest.json` is the authoritative source for seed names; hardcoding seed filenames in prompts duplicates that authority and drifts silently when seed names change.

**Resolution**: Remove the literal seed filename from the prompt. Reference seed documents through the manifest's `step_requirements` routing, not by name in prompt prose. Run `specdev hardcoded-seed-check` to identify all occurrences.

**Warning-only and non-promotable**: W554 has no E-counterpart (E554 is `CANON_ENUM_DRIFT`) and is excluded from `PROMOTABLE_PAIRS`, so neither `SPECDEV_WARNINGS_AS_ERRORS` nor `SPECDEV_PROMOTE_CODES` can escalate it to an error.

### W555 STEP00_SEED_OUT_OF_SCOPE_THIN

**Trigger**: Seeds routed to step `"00"` in `seed_manifest.json` `step_requirements` supply fewer than 3 substantive out-of-scope or non-goal bullets in aggregate: `W555 seeds routed to step 00 supply 0 out-of-scope or non-goal bullet(s); at least 3 are expected`. The threshold is a seed-quality heuristic stated in `seed_lint.py`, not a mirror of the Step 00 charter schema (which has no per-class floor on `scope_items`): thin seeds leave authors with too little to derive out-of-scope items from, so they hallucinate content at authoring time. "Substantive" means a markdown bullet item under an out-of-scope / non-goals heading that is NOT a bracket-only placeholder (e.g. `[Non-goal 1]`), NOT a template scaffold label (e.g. `- **Expectation**:`), and NOT content inside a fenced code block (delimited by ` ``` ` or `~~~`). Fence tracking matches the opening delimiter, so a `~~~` line inside a ` ``` `-opened fence (or vice-versa) is treated as fenced content, not a closing delimiter. Items are counted across ALL seeds routed to step 00 combined; W555 fires at most once per `lint_seeds()` invocation.

**Resolution**: Add at least 3 real, project-specific out-of-scope items to the seed(s) routed to step 00. The heading must match one of the accepted variants (case-insensitive): `Out-of-Scope`, `Non-Goals`, or `Non-Goal`. A good out-of-scope item describes a concrete capability that is deliberately excluded from scope — for example "Multi-tenant support is deferred to Phase 2" or "Offline mode is not in scope for MVP".

**Warning-only and non-promotable**: W555 is intentionally excluded from `PROMOTABLE_PAIRS`, so neither `SPECDEV_WARNINGS_AS_ERRORS` nor `SPECDEV_PROMOTE_CODES` can escalate W555 to an error.

### W583 API_UNCOVERED_BY_THREAT

**Trigger**: Fired by the Step 11 (red-team) validator when Step 05 interfaces are present and an API id of step 05 is not named in the `threatens` of any threat in the artifact (`threatens` accepts api, component, connection and third-party ids). Each API should be threatened by at least one threat. The check only runs when Step 05 is present.

**Exemption**: The seed ids of the seed manifest are taken out of an API's `derives_from` first (an API may list a seed beside its FRs). An API is skipped if what is left is non-empty and every id in it is a parked FR of step 04 (`scope` `later` or `out`) — such an API will never be built, so demanding threat coverage for it is moot. An API that derives from a parked FR and a seed is therefore exempt. An API whose `derives_from` is empty, holds only seed ids, or holds an id that is neither a seed nor a parked FR (e.g. a capability id) is not exempted.

**Resolution**: Add a threat in Step 11 whose `threatens` includes the uncovered API id, or confirm the API is intentionally outside threat scope.

**Warning-only and non-promotable**: W583 has no E-counterpart and is excluded from `PROMOTABLE_PAIRS`, so neither `SPECDEV_WARNINGS_AS_ERRORS` nor `SPECDEV_PROMOTE_CODES` can escalate it to an error.

### E210 CROSS_ARTIFACT_DRIFT

**Trigger**: Fired by the canonical-integrity check when an artifact's `canonical_refs_used[]` array drifts from the canonical references actually present in the document body. Three subcodes: `canonical_refs_used_missing` (a canonical ID is referenced in the body but absent from `canonical_refs_used[]`), `canonical_refs_used_extra` (an ID is listed in `canonical_refs_used[]` but not used in the body), and `unresolved_canonical_semantic` (a semantic field carries a value with no resolved canonical ref).

**Resolution**: For the `canonical_refs_used_*` subcodes, run the command the message prints, `./tools/run_specdev.sh canonical-autofix <spec folder> --repo-root <toolkit folder> --write` (both folders as seen from the host root; the file of the finding is named relative to the spec folder), to sync `canonical_refs_used[]` with the body. For `unresolved_canonical_semantic`, supply the missing canonical reference (declare it in `canonical_proposals` and run `canon-accept`, or correct the semantic value). A proposal's `source_field` suppresses the finding in either form, `terms[*].term` or `terms[3].term`.

**Promotable**: No — error-only; there is no `W210` counterpart.

---

## R9 Error Codes — Validator & CI Enforcement

### Canon/Schema Alignment (55x)

### E551 SCHEMA_ENUM_EXTRA

**Trigger**: A JSON Schema enum contains values that are not present in the paired canonical kind.

**Resolution**: Remove the extra values from the schema enum, or register them in the canonical kind via `canon/manifest.json`.

**Promotable**: No (error only).

### E552 MISSING_PAIRED_SCHEMA

**Trigger**: A schema file referenced in the canon/schema pairing configuration does not exist on disk.

**Resolution**: Verify the schema path in the pairing config and ensure the schema file exists at the expected location.

**Promotable**: No (error only).

### E553 MISSING_ENUM_PATH

**Trigger**: A JSON path referenced in the canon/schema pairing configuration does not exist in the target schema.

**Resolution**: Fix the JSON path in the pairing config to match the actual schema structure, or add the missing enum field to the schema.

**Promotable**: No (error only).

### W552 POTENTIAL_UNREGISTERED_PAIRING

**Trigger**: An unregistered schema enum has high overlap (>=80%) with a canonical kind, suggesting a pairing should be declared.

**Resolution**: Add an explicit pairing entry in the canon/schema alignment configuration, or document why the overlap is coincidental.

**Promotable**: No (warning only — advisory for canon maintenance).

### E554 CANON_ENUM_DRIFT

**Trigger**: A JSON Schema enum does not include all values defined in the canonical registry for that kind.

**Resolution**: Add the missing canonical values to the schema enum, or register the missing values in `canon/manifest.json`.

**Promotable**: No (error only).

### Cross-Step Validation (59x)

### E590 / W590 CROSS_STEP_ID_NOT_FOUND / CROSS_STEP_UPSTREAM_MISSING

**Trigger (E590)**: A spec artifact references an ID (FR, API, INV, NFR, capability) that does not exist in the upstream artifact.

**Trigger (E590, step 02)**: "Missing capability coverage" (`validators/step_02.py` `check_capability_coverage`): a capability in the Step 01 artifact is not named in any component's `derives_from`. A parked capability (`scope` `later` or `out`) is exempt. The check is skipped when the Step 01 artifact is not found.

**Note (links)**: No step validator of steps 06 to 16 checks that the id in a link field (a field the schema marks `x-link`) exists; the `graph` check of `spec-check` does (E700). A plan's file-level `milestone` is not a link field: E304 reports one that names no roadmap milestone.

**Trigger (W590)**: The upstream artifact file is missing entirely; cross-step validation is skipped for that upstream.

**Resolution (E590)**: Fix the broken ID reference to match an ID that exists in the upstream artifact. For an NFR `metric` that names a glossary term whose label was edited by hand, rebind the metric to the new label, or undo the edit and rename with `specdev node rename --label <term-id> "<new label>"`, which rewrites the uses.

**Resolution (W590)**: Generate the missing upstream artifact first, then re-validate.

**Promotable**: No. W590 (CROSS_STEP_UPSTREAM_MISSING — upstream file absent) and E590 (CROSS_STEP_ID_NOT_FOUND — ID absent from a present file) describe different defects with different resolutions. Promoting W590 to E590 would mislabel a missing-file condition as a broken ID reference, so W590 stays a warning; a fatal "upstream missing" would require a dedicated E-code.

### E591 / W591 EXTRACTION_INTENT_EMPTY

**Trigger**: A prompt has an `Extraction Intent` section header (`##` or `###`) but no parseable artifact entries beneath it, or a prompt has no such section at all (or the file cannot be read).

**Resolution**: Add an `Extraction Intent` section with entries listing each upstream artifact and what to extract from it.

**Promotable**: No. The check emits E591 only. W591 is catalogued and paired with E591 in the promotion table, but nothing emits it, so there is no warning to promote.

### E593 / W593 VAGUE_LANGUAGE_FREE_TEXT

**Trigger**: A free-text field (description, statement, rationale, justification, notes, narrative, postconditions, preconditions, risks, spikes, migration_plan, definition) contains vague quantifiers (few, some, many, several, various, appropriate, adequate, sufficient, reasonable, significant, typical, generally, usually, fast, reliable, easy, hard, quick).

**Resolution**: Replace vague language with specific, measurable terms.

**Promotable**: W593 → E593. Note: W571 is emitted for vague language in `assumptions` fields specifically.

### E595 / W595 CONTENT_STALENESS

**Trigger**: Reported by the seed indexer (`specdev seed-index`) for the three reasons below. File-level forward replay, which reported W595 when an upstream artifact gained content tokens that no downstream artifact shows, is retired: `specdev forward-replay-check` and `validate-all` no longer report W595 for that reason, and `SPECDEV_STALENESS_THRESHOLD` has no effect. The suspect links of the trace lock ([E763](#e763-suspect_link)) replace that check.

**Resolution**: For the seed reasons, fix the manifest or the seed file (below) and index again. For a change in a spec artifact or in a seed document, run `specdev stale`: the nodes that link the changed seed or the changed node are listed as suspect. `specdev context freshness` prints its JSON only and no longer writes W595 lines to stderr.

**Promotable**: W595 → E595.

**Reasons** (emitted by `specdev seed-index`, as `W595 <REASON> <detail>`):
- `EMPTY_MANIFEST` — `seed_manifest.json` lists no seeds.
- `MISSING_PATH` — a seed entry has no `path`; it is skipped.
- `SEED_NOT_FOUND` — the file at a seed's `path` does not exist (run on a copy of the worked example with `docs/seed/seed_accounts.md` removed: `W595 SEED_NOT_FOUND seed 'seed-accounts' file not found`).

### E596 DAG_DEAD_END_PRODUCER

**Trigger**: A non-terminal step has zero entries in `downstream_consumers` in step_order.json. Steps 03 and 16c are exempt: 16c ends the pipeline, and the glossary (03) is read by label, which no stored link carries, so the generated order lists no consumer for it.

**Resolution**: `downstream_consumers` is generated: run `specdev registry-generate --repo-root ./devspec_toolkit` and do not edit `tools/step_order.json` by hand. A consumer appears when a step's schema carries an `x-link` to this step's kinds; add that link to the consuming schema, or add a `[producer, consumer]` pair to `declared_edges` (a hand key of `tools/step_order.json`) for a context read no stored link carries.

**Promotable**: No. E596 is error-only (emitted by dag-lint).

### W596 UNDECLARED_UPSTREAM_REF

**Trigger**: A prompt's extraction intent references an artifact from a step that is not in the computed allowed upstream steps (all steps preceding the current step in `tools/step_order.json`).

**Resolution**: Either adjust the step ordering in `steps` so the referenced step precedes the current step, or remove the reference from the prompt's extraction intent.

**Promotable**: No. W596 has different semantics from E596 (undeclared ref vs dead-end producer).

### E597 / W597 EXTRACTION_INTENT_UPSTREAM_GAP / EXTRACTION_INTENT_VAGUE

**Trigger (E597)**: A step reads an upstream step (its `step_metadata.required_spec_inputs` in step_order.json; every preceding step of the `steps` order when a step has no such list), but the prompt's extraction intent has no entry for that upstream artifact.

**Trigger (W597)**: An extraction intent entry has vague text (fewer than 10 words or contains "relevant", "as needed", "as appropriate", "etc.", "various", "TBD", "TODO").

**Resolution (E597)**: Add an extraction intent entry for the missing upstream artifact.

**Resolution (W597)**: Expand the vague intent text with specific field names and extraction purposes.

**Promotable**: No. W597 (EXTRACTION_INTENT_VAGUE) and E597 (EXTRACTION_INTENT_UPSTREAM_GAP) have different semantics — vague text in a present entry vs. a missing entry for a required upstream artifact. W597 has no fatal counterpart and is not promoted; promoting it would mislabel a vague entry as an upstream gap.

### E598 EXTRACTION_INTENT_INVALID_REF

**Trigger**: An extraction intent entry references a step that does not exist in step_order.json's `steps` list, or a step that comes after the prompt's own step in the `steps` order.

**Resolution**: Fix the artifact reference to point to a valid, earlier step number.

**Promotable**: No (error only).

### E599 DAG_CONSUMER_INCONSISTENCY

**Trigger**: A step is listed in another step's `downstream_consumers`, but the consumer step does not appear after the producer in the `steps` ordering (i.e., the consumer precedes or equals the producer in the `steps` list).

**Resolution**: Ensure `downstream_consumers` entries are consistent with the positional ordering of steps in `tools/step_order.json`. Every declared consumer must appear after its producer in the `steps` list. `downstream_consumers` is generated by `registry-generate`; the `steps` order and `declared_edges` are the hand-carried keys.

**Promotable**: No (error only).

### E585 DAG_CIRCULAR_DEPENDENCY

**Trigger**: The computed upstream dependency graph (derived from `steps` positional order) contains a cycle.

**Resolution**: Remove the circular dependency from the `steps` ordering in `tools/step_order.json`.

**Promotable**: No (error only).

### Vague Language & Quality (57x)

### E571 / W571 ASSUMPTION_VAGUE_QUANTIFIER

**Trigger**: An assumption in the `assumptions` array contains vague quantifiers.

**Resolution**: Replace vague language with specific, measurable terms.

**Promotable**: W571 → E571.

### E572 / W572 ASSUMPTION_COUNT_HIGH

**Trigger**: The number of assumptions exceeds the configured threshold.

**Resolution**: Review assumptions and remove or consolidate redundant entries.

**Promotable**: W572 → E572.

### W570 GRACEFUL_SKIP

**Trigger**: A validator cannot resolve an optional upstream input needed for a cross-reference check, so it skips that check rather than emitting a false unresolved-reference error. W570 is a general graceful-skip signal emitted from several validators (`hallucination_lint`, `seed_lint`, `canonical/autofix`, and the step-16 validator) whenever a dependency they would cross-check is absent. The representative case is the NFR-ref check in `hallucination_lint`: when `spec/07_nfrs.json` is absent, `nfr_refs` in downstream artifacts (e.g. `13_extension_manifest.json`) cannot be validated, so the linter records `W570 GRACEFUL_SKIP nfr_refs 07_nfrs.json_absent` and proceeds without flagging any `nfr-*` reference as unresolved. Each emitter's message payload names the specific check and the missing input.

**Resolution**: None required — the skip is intentional and informational. To make the skipped check actually run, provide the missing upstream artifact named in the message (e.g. `spec/07_nfrs.json` via the step-07 NFR prompt) and re-run the validator.

**Promotable**: No. W570 has no `E570` counterpart — a graceful skip is the *absence* of a checkable condition, not a defect, so there is nothing to promote to an error.

### Substep & Milestone Drift (58x)

### E580 / W580 SUBSTEP_DRIFT

**Trigger**: A substep reference in a checklist does not match the expected step structure.

**Resolution**: Update the substep reference to match the current step definition.

**Promotable**: W580 → E580.

### E608 TOOLKIT_VERSION_MISMATCH

**Trigger**: Fires in any of three cases: (1) `spec/specdev_version` is absent or is present but malformed / missing the `toolkit_version` key; (2) the active toolkit version cannot be read from `tools/pyproject.toml` (file missing or unparseable); (3) the `toolkit_version` recorded in `spec/specdev_version` differs from the active toolkit version.

**Resolution**: When `spec/specdev_version` is absent or has no `toolkit_version`: if the spec was written with the toolkit version you run now, `specdev update <spec_dir>` stamps it. If it was written with an older one, write that version into the file (`toolkit_version: "<version>"`; the file may hold only that line), commit, and run `specdev update`, which then says a migration is needed (followed on a copy of a 1.1.1 spec: `The spec needs a migration, not a re-stamp (v1.1.1 -> v1.2.0)`, and the file stayed as written). Do not run `specdev update` first on such a spec: it would stamp the new version and the migration would never run. When the stamp names another version, run `specdev update <spec_dir>` to sync your project to the current toolkit version. When the spec needs no migration, `update` re-stamps `spec/specdev_version` instantly. When it needs one (a migration script is registered for a version above the host's, the changelog between the two versions holds a `script` or `kind: mechanical`, or the host's version is not a release the changelog lists), `update` does not re-stamp: it exits 1 and prints the commands of the migration in order (`align apply --auto --dry-run`, `align apply --auto`, the commit, `update --adopt`, `align triage`, `align validate`; the full procedure is in [`workflows/workflow_migrate_1_2_0.md`](workflows/workflow_migrate_1_2_0.md)). `specdev align apply --auto` stamps the toolkit's version with `migration_status: in_progress` and a migration-history entry, and `specdev align validate` clears the status once `spec-check --merge` is clean.

**Promotable**: No (error only).

### W615 / E615 INVARIANT_UNEXERCISED_BY_THREAT

**Trigger**: A step-06 invariant (`rules[]`) has a non-empty `risk_category_ref` field (marking it as security-relevant) but no step-11 threat names its `inv_id` in `mitigated_by`. This indicates that a security-relevant invariant is not exercised by any threat in the red-team assessment, creating a gap between invariant definitions and threat coverage.

Only fires when step 06 is present (absent step-06 file → check skipped silently). Invariants without a `risk_category_ref` are not flagged — only those explicitly marked as belonging to a risk category are expected to have a corresponding threat.

**Exemption**: An invariant is skipped if its `constrains` is non-empty and every id in it is a parked FR of step 04 (`scope` `later` or `out`) — such an invariant guards behavior that will never be built, so demanding threat coverage for it is moot. An invariant whose `constrains` is empty, or holds an id that is not a parked FR (an API, component or connection id), is not exempted.

**Resolution**: Either add the flagged `inv_id` to the `mitigated_by` of a threat in `11_redteam.json`, or remove `risk_category_ref` from the invariant if it is not genuinely security-relevant.

**Promotable**: W615 → E615 (via `SPECDEV_WARNINGS_AS_ERRORS=1` or `SPECDEV_PROMOTE_CODES=W615`).

### Trinity Plan, Review and Anchor Checks (30x / 599-603)

A plan item of 1.2.0 stores no status, no `evidence` and no execution result: what was carried out is an execution record (`specdev plan record`), what was proven is the evidence of a run (`specdev verify run`), and whether a milestone may close is the close gate (E810 to E814, see [Milestone Lifecycle](#milestone-lifecycle-80x--81x--82x--83x)). The checks that read the removed fields are gone: E301, E302, E305, E306, E307, W599, W600 and W601 are in [Removed Codes](#removed-codes). E303 stays, with the meaning it has for commit messages. E304 and E308 run on 1.2.0 plans.

### E303 COMMIT_MESSAGE_MISMATCH

**Trigger**: `specdev governance-check --message "<commit message>"` (`validation/governance.py`): `10_governance.json` has `commit_message_rules` with `require_spec_ids` true and a `pattern`, and the message does not match the pattern. Printed, with the rule `^(feat|fix): .+ \(fr-[a-z-]+\)$` and the message `bad message`: `E303 Commit message mismatch. Must match regex: '^(feat|fix): .+ \(fr-[a-z-]+\)$' (defined in spec/10_governance.json)`; when the rule has an `error_message`, the message is `E303 Commit message mismatch. <error_message>`. A `pattern` that is not a valid regular expression is reported under the same code (`E303 commit_message_rules.pattern is not a valid regular expression: <reason>`), not as a traceback. Before 1.2.0 the same code was also used for a plan check on `review.fixture_status.ci_status`; that field and that check are gone, and the code means only this.

**Resolution**: Write a message that matches the pattern, or change `commit_message_rules` in `10_governance.json`. Followed: `fix: reset link (fr-password-reset-request)` printed `OK`.

**Promotable**: No (error only; no `W303` counterpart).

### E304 ROADMAP_TASK_UNCOVERED

**Trigger**: Fired on 16a milestone plans (not on the Trinity Anchor) in three shapes, named in the message. `ROADMAP_MILESTONE_UNKNOWN`: the plan's file-level `milestone` is not a `milestone_id` of `14_roadmap.json`. `ROADMAP_TASK_UNCOVERED`: a task of that milestone has no plan item whose `realises` names one of the task's `acceptance_criteria[].criterion_id`; a task with no acceptance criterion is reported too, because a plan item can only realise a criterion; a task whose `disposition.value` is `deferred` or `wont_do` is exempt (already an authored acknowledgment). `ROADMAP_PARSE_ERROR`: `14_roadmap.json` is present and is not a UTF-8 JSON object. A plan with no `milestone` key checks nothing here (the schema reports the missing key); a missing `14_roadmap.json` is skipped.

**Resolution**: Add a plan item whose `realises` names one of the uncovered task's criteria (for a task that has none, add an acceptance criterion to the task first), or give the roadmap task a `disposition` (`deferred` or `wont_do`, with a `reason`) if it is genuinely paused or cancelled. Correct the plan's `milestone` for `ROADMAP_MILESTONE_UNKNOWN`. For `ROADMAP_PARSE_ERROR`, fix `14_roadmap.json`.

**Promotable**: No (error only; no `W304` counterpart).

### E308 ANCHOR_SCOPE_DRIFT

**Trigger**: Fired by `step_16_anchor.py` (the Trinity Anchor's cross-milestone drift check; run by `specdev validate spec/16_impl_context.json`) in two shapes. (1) `[ownership]`: two milestones of `milestone_index` that are not `done` have plans whose items `realises` criteria of one roadmap task, so two active milestones own the same task. Printed on a copy with a second milestone `ms-account-lockout` whose plan realises `tc-confirm-reused-token`: `E308 <anchor file>: ANCHOR_SCOPE_DRIFT [ownership]: task ownership conflict — 'task-implement-password-reset-confirm' is realised by plan items of both non-done milestone 'ms-account-lockout' and 'ms-account-recovery'.  Only one non-done milestone may own a given task at a time.` The plans are found through the `milestone` key of the plan files, and the shape needs the spec graph to map a criterion to its task, so it runs where the anchor is validated with a spec folder. (2) `[scope]`: a milestone plan's `plan.summary.scope_in` item (case-insensitive) appears in the anchor's own `plan.summary.scope_out`, or a plan's `scope_out` item appears in the anchor's `scope_in`, a bidirectional scope contradiction. The `[scope]` shape only runs when `spec_path` is provided and at least one plan file takes part in drift detection (see W611).

**Resolution**: For `[ownership]`, finish one of the two milestones with `specdev milestone close <milestone-id>` (an anchor row reaches `done` only that way: `specdev json patch --id anchor-ms-account-recovery .status '"done"'` is refused with `E767 ... .plan.milestone_index[0]: 'close' is a required property`, run on a copy of the worked example), or move the item to a criterion of another task. For `[scope]`, reconcile the milestone's `scope_in`/`scope_out` against the anchor's `plan.summary.scope_in`/`scope_out` so the same category is not declared in-scope by one and out-of-scope by the other.

**Promotable**: No (error only; no `W308` counterpart).

### W603 FILES_OUTSIDE_TASK_SCOPE

**Trigger**: A file listed in `execution.files_touched` (Task 7-09 / AUDIT-087) is not declared in any checklist item's `implementation.files_touched`, nor in `plan.summary.milestone_supporting_files` — the file was touched during execution but isn't tracked as belonging to any specific task's scope.

**Resolution**: Add the file to the owning checklist item's `implementation.files_touched`, or to `plan.summary.milestone_supporting_files` if it is milestone-wide supporting infrastructure rather than task-specific.

**Promotable**: No (warning only; no `E603` counterpart).

### Step-16 Anchor Validation (W587 / W588 / W611)

### W587 ANCHOR_DRIFT_CHECKS_STALE

**Trigger**: Fired by `step_16_anchor.py` (the Trinity Anchor validator) when `plan.milestone_index` has one or more entries but `plan.drift.checks` is empty — the anchor is tracking milestones without recording any drift-check evidence for a Trinity cycle. Fires purely in-memory off the anchor's own `plan` data, regardless of whether `spec_path` is provided or `impl_context/` exists on disk.

**Resolution**: Record at least one entry in `plan.drift.checks` per Trinity cycle documenting a drift observation (even a "no drift found" entry satisfies the check).

**Promotable**: No. W587 has no `E587` counterpart — stale drift-check bookkeeping is advisory, not a hard defect.

#### W588 ANCHOR_MILESTONE_UNREADABLE

**Trigger**: A milestone-plan file `impl_context/ms_<batch>_plan.json` (a plan is found only under that name: another JSON file in the folder is no plan and is not scanned here) exists on disk but cannot be read or parsed as JSON. `step_16_anchor.py` emits it (directory-glob discovery, feeding E308/E309 cross-milestone drift detection). A declared `context_path` that is missing from disk reports nothing.

Printed: `W588 <anchor file>: ANCHOR_MILESTONE_UNREADABLE: 'ms_bad.json' in impl_context/ could not be read or parsed as a UTF-8 JSON object; drift detection skipped this file.`

**Resolution**: Fix the malformed JSON in the named milestone-plan file, restore its file-read permissions, or remove the file. Followed: removing the file made `specdev validate spec/16_impl_context.json` print `OK`. Until fixed, the file is excluded from E308/E309 drift detection — see W611 below if this causes every milestone plan to be filtered out.

**Promotable**: No. W588 has no `E588` counterpart — an unreadable file is a data-integrity problem to fix directly, not a severity to escalate.

#### W611 ANCHOR_DRIFT_SUPPRESSED

**Trigger**: The Trinity Anchor's `impl_context/` directory contains one or more plan files (`ms_<batch>_plan.json`; another JSON file there is not counted), and either none of them takes part in drift detection or some plan file names a milestone that no anchor row is about. A file takes part when it declares `$schema='vc:16-impl-context'` and its file-level `milestone` names a milestone that some anchor row is `about`. With zero participating plans, the cross-milestone E308 (scope drift) and E309 (checklist drift) checks are completely suppressed — the anchor looks clean while contributing nothing to drift detection. Does not fire when `impl_context/` is genuinely empty (no JSON files), which is a valid state for a fresh anchor.

Printed, for a plan of a milestone that has no anchor row: `W611 <anchor file>: ANCHOR_DRIFT_SUPPRESSED: impl_context/ contains 2 ms_*_plan.json file(s); 1 take part in E308/E309 drift detection. Plan file(s) 'ms_account_lockout_plan.json' name a milestone that no anchor row is about.  Fix the W588/W589/W608 warnings above, or add the anchor row, to restore drift checks.`

**Resolution**: Fix the W588/W589/W608 warnings reported above the W611 line, or add the anchor row a plan file's `milestone` names, so the per-milestone plans take part. Adding a row is possible only for a milestone the roadmap has: for a plan whose milestone is not in `14_roadmap.json` (run: a plan for `ms-account-lockout` on the worked example) `specdev json insert --step 16 .plan.milestone_index ...` is refused with `E767 ... E700 anchor-ms-account-lockout ... field about, target 'ms-account-lockout': no node has that id`; the milestone has to be in the roadmap (step 14) first. Followed for a roadmap milestone: with the row added, the W611 was gone (and E308 and E309 were then reported where they apply). Once at least one plan takes part, E308/E309 drift detection is restored.

**Promotable**: No. W611 flags a suppressed-coverage condition, not a concrete drift defect; it has no `E611` counterpart.

## Canonical Integrity Extensions (1xx / 4xx)

### E130 CANONICAL_VERSION_MISMATCH

**Trigger**: A canonical reference (`{id, kind, version}`) names a `version` that does not match the registered entry's version, via `CanonicalRegistry.validate_ref` in `tools/specdev_tools/canonical/registry.py`.

**Resolution**: Update the reference's `version` field to match the canon entry's current version, or bump the canon entry if the reference is intentionally targeting a newer version.

**See also**: E110, E120, W130.

### E140 AMBIGUOUS_ALIAS

**Trigger**: A canonical reference supplies an `alias_used` value that, for the given `kind`, resolves to more than one candidate canonical ID (`CanonicalRegistry.validate_ref`).

**Resolution**: Replace the ambiguous alias with the specific canonical `id` it should resolve to, or deduplicate the conflicting alias registrations in the canon manifest.

### W110 DEPRECATED_CANONICAL_USED

**Trigger**: A canonical reference resolves to an entry whose `status` is `"deprecated"` (`CanonicalRegistry.validate_ref`).

**Resolution**: Migrate the reference to the entry's replacement canonical ID (see the entry's lifecycle `replaced_by`), or confirm continued use of the deprecated entry is intentional.

**Promotable**: No. W110 has no `E110`-shared promotion path — `E110` is `UNKNOWN_CANONICAL_ID`, a different condition (missing vs. deprecated-but-present).

### W120 ALIAS_DEPRECATED

**Trigger**: A canonical reference's `alias_used` resolves via an alias whose lifecycle marks it deprecated (but not yet sunset — see E125 for the sunset-expired case), via `CanonicalRegistry.validate_ref`.

**Resolution**: Replace the deprecated alias with the `replaced_by` alias or the canonical `id` directly.

**See also**: E125 ALIAS_SUNSET_EXPIRED (the fatal counterpart once the alias's `sunset_date` has passed).

### W130 CANONICAL_REF_VERSION_OMITTED

**Trigger**: A canonical reference omits the `version` field entirely (`CanonicalRegistry.validate_ref`).

**Resolution**: Add an explicit `version` field to the reference pinning it to the canon entry's current version.

**Promotable**: No dedicated pairing in `PROMOTABLE_PAIRS` under this name; `E130` (`CANONICAL_VERSION_MISMATCH`) is a structurally different condition (version present but wrong, not omitted).

### E420 INVALID_DEPRECATION_LIFECYCLE

**Trigger**: Fired by `lint_canon_dir()` in `tools/specdev_tools/canonical/lint.py` for two distinct shapes: (1) a canon manifest entry (`_validate_lifecycle`) whose `lifecycle` block is missing `introduced_at` (always required), or is missing `deprecated_since` when `status` is `"deprecated"`/`"sunset"`, or is missing `sunset_after` when `status` is `"sunset"`, or is missing `retired_at` when `status` is `"retired"`; (2) a manifest alias with `status: "deprecated"` that has no `deprecated_since` on the alias itself or on its nested `lifecycle` block.

**Resolution**: Add the missing lifecycle field(s) to the canon entry (or alias) matching its current `status` — `introduced_at` is always required, and `deprecated_since` / `sunset_after` / `retired_at` become required once the entry transitions to the corresponding `status` value. See the canon manifest schema for the expected `lifecycle` shape.

**Promotable**: No (error only; no `W420` counterpart).

### W421 CANON_ID_COLLISION_PROJECT_WINS

**Trigger**: During two-tier canon loading (`CanonicalRegistry.load`), a project-canon entry `id` collides with a core-canon entry `id`. The project entry silently overrides the core entry; W421 surfaces that override so it isn't invisible.

**Resolution**: Rename the project-canon entry's `id` if the collision is accidental, or leave it if the override is intentional (the warning is informational once acknowledged).

**Promotable**: No (warning only).

### E422 CORE_ENTRY_IN_PROJECT_CANON

**Trigger**: `specdev canon-accept` is invoked with a `--namespace` under `cn:core:` while writing to project canon (`canonical/accept.py`). Project canon may not declare entries in the `cn:core:` namespace — that namespace is toolkit-owned.

**Resolution**: Use a `cn:project:`-prefixed (or other non-core) namespace for `canon-accept`, or promote the entry through the toolkit's own core-canon process if it genuinely belongs in `cn:core:`.

**Promotable**: No (error only).

## Prompt / Schema / Dependency-Order Drift (31x / 54x)

### E310 PROMPT_SCHEMA_DRIFT

**Trigger**: Fired by `prompt_schema_sync.py` when a `prompt_NN_*.md` file's documented output contract drifts from its paired JSON Schema — missing/extra required fields, a missing schema-reference section, or a missing or malformed schema URI/file reference.

**Resolution**: Update the prompt's output-contract section to match the paired schema (or vice versa, if the schema is stale) — align required fields and the `$schema` URI reference.

**Promotable**: No (error only).

### E311 MISSING_ENUM_PROVENANCE

**Trigger**: Fired by `step_05.py` when an API entry in `05_interface_contracts.json` declares at least one `parameters[].enum`, names at least one third party in `relies_on`, and has no `enum_provenance` field recording where the value set originated, for reproducibility tracking. Listing `errors` or `error_codes` does not fire it.

**Resolution**: Add an `enum_provenance` field to the API entry documenting the source of the enum values (e.g. an external standard such as ISO 4217 or IANA language tags, a canonical registry entry, or an upstream spec artifact).
**Promotable**: No (error only).

### E320 STEP13_EXTENSION_ERROR

**Trigger**: Fired by `step_13.py` for a malformed extension entry in `13_extension_manifest.json`: a `required_schema_sections[]` item that is not a valid identifier (must start alphanumeric; only alphanumeric/underscore/hyphen allowed), a `required_schema_sections[]` item that is not a property of the extension's schema file (`13_extension_manifest.json: Extension 'ext-01-database' required_schema_sections[3] 'migrations' is not a property of its schema extensions/ext_01_database.schema.json`), or a missing/empty `justification` field on the extension.

**Resolution**: Owner `step:13`. Fix the malformed `required_schema_sections[]` entry to a valid identifier; declare the section as a property of the schema file, or take the name out of the entry; supply a non-empty `justification` for the extension.

**Promotable**: No (error only).

## Verification Bindings, Third-Party Pins, Removal and Proof (33x / 34x / 35x)

The codes of `specdev verify bind|run`, `specdev third-party pin|check`, the `removal-rules` check of `spec-check` and the proof and realisation functions that the close and release gates call. Each entry was written from runs on a copy of the worked example (`tests/fixtures/graph_example`); the host file they mention is described in [host_declarations.md](host_declarations.md).

### E330 BINDING_STAGE_MISMATCH

**Trigger**: `specdev verify bind` was given `--stage` and it is not the stage the binding needs: the highest stage of the nodes it proves (an NFR needs its own `stage`, an environment its own name, a job the stage of the environments it realises, anything else `dev`). A removal fixture needs `dev`. Nothing is written. Example, with a fixture `fix-reset-email-delivery-time` added to `spec/08_fixtures.json` (the worked example has none) that verifies `nfr-latency-reset-email` (`stage: staging`): `verify bind fix-reset-email-delivery-time --command "npm run probe" --guard delivered --stage dev` printed `E330 stage 'dev' does not match the stage 'staging' this binding needs (nfr-latency-reset-email needs it); omit --stage or give --stage staging` and exited 1. The record check names the same code for a stored binding whose `stage` drifted from its nodes: after `specdev json patch spec/07_nfrs.json '.nfrs[0].stage' '"prod"'`, `spec-check` printed `E330 verification record ver-reset-email-delivery-time: stage 'staging' does not match the stage 'prod' the nodes it proves need; set its stage to 'prod'`.

**Resolution**: Command refusal at bind time: no owner, no node id (owner `merge-check` when the record check reports it). Leave `--stage` out or give the stage the message names. The same command without `--stage` printed `binding ver-reset-email-delivery-time written (stage staging, ...)` and exited 0. For the stored binding, run the same `verify bind` again, with no `--id` and no `--stage`: it printed `binding ver-reset-email-delivery-time replaced (stage prod, ...)`, exited 0, and `spec-check` no longer showed the code. It replaces the binding of the verifier whose proved nodes are the ones given, whatever its id, and keeps the id. Run, with a fixture `fix-two-stage` that verifies `ac-password-reset-3` and `nfr-latency-reset-email`, bound twice (`--proves ac-password-reset-3` gave `ver-two-stage`, `--proves nfr-latency-reset-email` gave `ver-two-stage-staging`) and the NFR then set to `prod`: `spec-check` printed `E330 verification record ver-two-stage-staging: stage 'staging' does not match the stage 'prod' the nodes it proves need; set its stage to 'prod'`; `verify bind fix-two-stage --command true --guard '.*' --proves nfr-latency-reset-email` printed `binding ver-two-stage-staging replaced (stage prod, ...)` and `spec-check` showed neither E330 nor E333.

**Promotable**: No (error only).

### E331 BINDING_TARGET_NOT_VERIFIED

**Trigger**: `specdev verify bind` was given `--proves` with an id the verifier does not prove. A fixture proves what it `verifies`; a job what it `realises` and the NFRs it `verifies`; a removal fixture and a rule prove nothing. Nothing is written. Example: `verify bind fix-password-reset-expired-token ... --proves nfr-latency-reset-email` printed `E331 'nfr-latency-reset-email' is not proved by 'fix-password-reset-expired-token' (it proves: ac-password-reset-3, api-password-reset-confirm); give --proves ids from that list` and exited 1.

**Resolution**: Command refusal: no owner, no node id. Give `--proves` ids from the list in the message. On the unchanged example (its record states no `proves`, so it proves both nodes of the list), `verify bind fix-password-reset-expired-token --command ... --guard 'expired token .*passed' --proves ac-password-reset-3` printed `binding ver-password-reset-expired-token replaced (stage dev, ...)` and exited 0: the record now states the criterion only. To keep the API in a second record, see E333.

**Promotable**: No (error only).

### E332 BINDING_GUARD_INVALID

**Trigger**: `specdev verify bind` was given no `--guard`, an empty one, or one that is not a valid regular expression, and `verify run` met a stored guard that is not one (it checks the guard before it runs any command: with the guard of a record edited to `(`, a command that writes a file wrote nothing, and `verify run` printed `E332 binding 'ver-password-reset-expired-token': the guard '(' is not a valid regular expression (missing ), unterminated subpattern at position 0)`, exit 1). The guard is the only protection against a command that exits 0 and ran nothing, so it is required. Nothing is written. Examples: `E332 the guard is required: give a regular expression the output must match, such as the name of the test`; `E332 the guard '(passed' is not a valid regular expression (missing ), unterminated subpattern at position 0)`. A guard that matches empty output (`.*`) is accepted, with a note.

**Resolution**: Command refusal: no owner, no node id. Give a regular expression the output of a real run prints. On the unchanged example, `verify bind fix-password-reset-expired-token --command ... --guard "expired token .*passed"` printed `binding ver-password-reset-expired-token replaced (stage dev, ...)` and exited 0.

**Promotable**: No (error only).

### E333 BINDING_DUPLICATE_TARGET

**Trigger**: `specdev verify bind` would give a verifier a second binding for a node that another binding of the same verifier already proves. A verifier has at most one binding per node it proves. A binding that states no `proves` proves every node its verifier can prove, so it claims them all: on the unchanged worked example, whose record states none, `verify bind fix-password-reset-expired-token ... --proves ac-password-reset-3 --id ver-expired-token-criterion` printed `E333 'ac-password-reset-3' is already proved by 'ver-password-reset-expired-token' for 'fix-password-reset-expired-token'; ...` and exited 1; after `verify bind fix-password-reset-expired-token ... --proves api-password-reset-confirm` (which replaced that record with one that states the API only) the same command wrote `ver-expired-token-criterion`. Nothing is written on a refusal. Example, after `ver-expired-token-criterion` proved `ac-password-reset-3`: `verify bind fix-password-reset-expired-token ... --proves ac-password-reset-3 api-password-reset-confirm --id ver-expired-token-both` printed `E333 'ac-password-reset-3' is already proved by 'ver-expired-token-criterion' for 'fix-password-reset-expired-token'; change that binding with `--id ver-expired-token-criterion` or leave the node out of --proves` and exited 1.

**Resolution**: Command refusal: no owner, no node id. Change the existing binding with its `--id`, or leave the node out of `--proves`. In the state the Trigger ends in (`ver-password-reset-expired-token` states the API only and `ver-expired-token-criterion` the criterion), `--proves api-password-reset-confirm --id ver-password-reset-expired-token` printed `binding ver-password-reset-expired-token replaced (stage dev, ...)` and exited 0; a new id for the API (`--id ver-expired-token-api`) is E333 again, because `ver-password-reset-expired-token` already proves it.

**Promotable**: No (error only).

### E334 UNKNOWN_STAGE_FOR_ENVIRONMENT

**Trigger**: A binding needs the stage of an environment (a job that `realises` it, or the environment itself) and the environment's key in step 02a is not one of `dev`, `ci`, `staging`, `prod`. `specdev verify bind` refuses and writes nothing. Example, with an environment `qa` and a job `job-qa-smoke` that realises it: `verify bind job-qa-smoke --command "npm run smoke" --guard ok` printed `E334 environment 'qa' is not a stage; name it dev, ci, staging or prod` and exited 1. The step 02a schema also rejects such a key (`spec-check` gives E520 `'qa' is not one of ['dev', 'ci', 'staging', 'prod']`). The record check names the same code for a stored binding whose `proves` names the environment: `E334 verification record ver-qa-smoke: environment 'qa' is not a stage; name it dev, ci, staging or prod`. The proof functions refuse the same way and never read such a node as `dev`: `proof_errors` for `qa` (the environment and the job edited into the spec files by hand) returned `E334 environment qa: environment 'qa' is not a stage; name it dev, ci, staging or prod` for that node and went on with the next node of its scope; `proof` itself raises it, so a gate that calls `proof` must catch it. `specdev verify attest <id>` refuses with it when the stage the node needs cannot be told and `--stage` is not given: `E334 the stage fix-manual-latency needs cannot be told ('weekly' is not a stage (dev, ci, staging, prod)); give --stage dev, ci, staging or prod`.

**Resolution**: Command refusal at bind time: no owner, no node id (owner `merge-check` when the record check reports it). Make the job realise an environment that is a stage: after `specdev json patch --id job-qa-smoke .realises '["ci"]'` the bind printed `binding ver-qa-smoke written (stage ci, ...)` and exited 0. For a stored binding, the same patch and `proves` set to `["ci"]` in the record file cleared the finding. For `verify attest`, `specdev verify attest fix-manual-latency --stage staging` printed `attested fix-manual-latency: extras/verification/evd-fix-manual-latency-attested.json`.

**Promotable**: No (error only).

### E336 THIRD_PARTY_PIN_NOT_EXACT

**Trigger**: The pin of a third-party node is not one exact version. Rejected: an empty value, `latest`, `any`, `*`, an `x` or `*` segment (`1.x`), a leading `^`, `~`, `>`, `<` or `=`, ` || `, a space-hyphen-space range and a comma. Anything else passes: a version, a commit sha, a date or a contract id such as `api-v3` (no version grammar is parsed). `specdev third-party pin` refuses the value and writes nothing; `spec-check` (plain, `--step 02`, `--paths`, `--merge`), `specdev third-party check` and the release gate report a pin already in the spec that is not exact, for every third party, whether or not it declares `pin_sources`, and do not read the sources of that node. In `spec-check` the finding comes from the check `third-party-pins` and is step 02's own: `spec-check spec --step 02` lists `E336  [02 own]  tp-argon2  the pin '^0.41' of 'tp-argon2' is not an exact version; give one version, a commit or a contract id such as 0.41.1` and prints `RESULT: BLOCKED`, and the plain run prints `[FAIL] third-party-pins  1 errors  0 warnings`. Example, with `"pin": "latest"` edited into `tp-argon2` by hand: `third-party check` printed `E336 the pin 'latest' of 'tp-argon2' is not an exact version; give one version, a commit or a contract id such as 0.41.1` and exited 1; `third-party pin tp-argon2 '^0.41'` printed the same with `'^0.41'` and exited 1.

**Resolution**: Owner `step:02` in the ownership table (the command's own output prints none). Pin one exact version: `specdev third-party pin tp-argon2 0.41.1` printed `patched tp-argon2 (02_system_sketch.json .third_parties[0])` and the next `third-party check` printed `every pin matches its declared sources` and exited 0. A pin the command refuses is not written, so only a hand edit of the file can leave one in the spec.

**Promotable**: No (error only).

### E337 THIRD_PARTY_PIN_MISMATCH

**Trigger**: `spec-check` (every run), `specdev third-party check` or the release gate read a version source the host declares for a third party (`pin_sources` in `spec/common/host_declarations.json`: a `json-pointer` into a file or a `regex` with one capture group) and the version it gives is not the node's `pin`. The message names the node, the pin, the file and where in it, and the version found. A third party with several sources gets one finding per source that differs; a third party with no declared source is compared with nothing (its pin is still tested for exactness, E336). The finding is step 02's own: with `package-lock.json` at `0.42.0` and the pin `0.41.1`, `spec-check spec --step 02` listed `E337  [02 own]  tp-argon2  ...` and printed `RESULT: BLOCKED`, and the plain run printed `[FAIL] third-party-pins  1 errors  0 warnings`. Example, with `package-lock.json` at `0.42.0` and the pin `0.41.1`: `E337 the pin '0.41.1' of 'tp-argon2' differs from package-lock.json at /packages/node_modules~1argon2/version, which gives '0.42.0'; make them equal with third-party pin or in that file`, exit 1. `specdev spec-check --merge` lists it under the one check `third-party-pins` (the merge gate has no pin check of its own): `spec-check spec --merge --base-ref HEAD` printed `spec-check: 31 checks run, 26 errors, 1 warnings`, `[FAIL] third-party-pins  1 errors  0 warnings` and the E337 line above once, and `specdev status` lists it once; with `pin_sources` removed from the declarations the check printed `[PASS]`.

**Resolution**: Owner `step:02` in the ownership table (the command's own output prints none). Change the pin to the version the repository has: `specdev third-party pin tp-argon2 0.42.0` printed `patched tp-argon2 ...` (it makes the links into the node suspect; the code change is made in this branch through a change milestone) and `third-party check` printed `every pin matches its declared sources`, exit 0. Or change the file back to the pin.

**Promotable**: No (error only).

### E338 THIRD_PARTY_SOURCE_UNRESOLVED

**Trigger**: `spec-check` (every run), `specdev third-party check` or the release gate could not read a version from a declared source: the file is missing, is not JSON, the pointer does not resolve or does not select a string, the pattern does not compile, does not have exactly one capture group or does not match. Example, with the lock file's key renamed: `E338 a version source of 'tp-argon2' gives no version: package-lock.json: pointer '/packages/node_modules~1argon2/version' does not resolve at 'node_modules/argon2'; correct the file or its pin_sources entry`, exit 1. A source for the same third party that can be read is still compared. A key of `pin_sources` that names no third-party node is reported too, because its sources would otherwise go unchecked: `E338 pin_sources names 'tp-argon', which is no third-party node, so its sources are not checked; correct the key`.

**Resolution**: Owner `step:02` in the ownership table (the command's own output prints none). Correct the file or the `pin_sources` entry in `spec/common/host_declarations.json`. With the key restored, `third-party check` printed `every pin matches its declared sources` and exited 0.

**Promotable**: No (error only).

### E339 THIRD_PARTY_INSTALLED_MISMATCH

**Trigger**: `specdev third-party check --installed <tp-id>=<version> --env <env>` (the deploy job passes what it installed) found a version that is not the pin of the third party. The command exits 1, which is what stops the deploy, and writes no record. Example, with the pin `0.42.0`: `third-party check --installed tp-argon2=0.41.1 --env prod` printed `E339 'tp-argon2' is installed at '0.41.1' but the spec pin is '0.42.0'; install the pinned version, or change the pin with third-party pin` and exited 1.

**Resolution**: Command exit: no owner. Install the pinned version, or pin the new one. With `--installed tp-argon2=0.42.0 --env prod --tag v1.2.0` the command printed `tp-argon2: installed 0.42.0 is the pin; recorded extras/verification/evd-argon2-prod-install.json` and exited 0; the record has `type: install-check`, the `env`, the `tag`, the `tested_tree` and `installed_versions`. The records are an audit trail: no check reads them.

**Promotable**: No (error only).

### E341 REMOVAL_FIXTURE_MISMATCH

**Trigger**: The check `removal-rules` (`spec-check` and the step gate). A removal criterion is a task criterion with `removes`; a removal fixture is a fixture with `removes` (it needs no `verifies`). Two findings. The `removes` of a criterion differ from the `removes` of a removal fixture in its `verified_by`; and a removal fixture removes an id that no task criterion listing it removes. Criteria of a closed milestone are not checked, and a fixture that only closed criteria list is closed with them. Example, on a copy of the worked example with a fixture `fix-feature-gone` that removes `fr-retired-feature` and `fr-retired-extra` (`specdev json insert --step 08 .fixtures '<fixture>'`) and a criterion `tc-retire-feature` with `removes: [fr-retired-feature]` and `verified_by: [fix-feature-gone]` (`specdev json insert --id task-implement-password-reset-confirm .acceptance_criteria '<criterion>'`), `spec-check` printed: `E341 task criterion tc-retire-feature removes fr-retired-feature but its removal fixture fix-feature-gone removes fr-retired-extra, fr-retired-feature: make the removes of tc-retire-feature and fix-feature-gone the same list` (node: the criterion, link `verified_by->fix-feature-gone`) and `E341 removal fixture fix-feature-gone removes fr-retired-extra but no task criterion that lists it in verified_by removes it: add a task criterion with those ids in removes and fix-feature-gone in verified_by` (node: the fixture).

**Resolution**: Owner `step:14`. Make the two lists the same, or add the criterion the second message asks for. Run: `specdev json patch spec/08_fixtures.json '.fixtures[2].removes' '["fr-retired-feature"]'` cleared both findings and left E763 on `tc-retire-feature` (the fixture changed, so the link `verified_by -> fix-feature-gone` is suspect); `specdev attest tc-retire-feature --yes` cleared it; `spec-check` then showed the 24 errors of the unchanged example and nothing of this code.

**Promotable**: No (error only).

### E342 REMOVES_TARGET_PRESENT

**Trigger**: The check `removal-rules`. A task criterion or a fixture that is not closed lists in `removes` an id that a node (or an old id of a node) has now: the thing it says is gone is still in the spec. The same rule as E772 for `replaces`. A closed criterion is never checked, so an id removed long ago can be used again. Example, a criterion `tc-retire-ec` and a fixture `fix-ec-gone` that remove `ec-token-at-expiry-second`: `E342 task-criterion tc-retire-ec removes ec-token-at-expiry-second, which is still in the spec: delete ec-token-at-expiry-second, or take it out of removes` and the same for `fixture fix-ec-gone` (link `removes->ec-token-at-expiry-second`).

**Resolution**: Owner `step:14`. Delete the node, or take the id out of `removes` of the criterion and the fixture (the two lists stay equal, E341). Run, deleting: `specdev json delete spec/11_redteam.json '.edge_cases[0]'` left E762 for three lock entries of the deleted node and E763 on `tc-retire-ec` (the fixture it lists changed); `specdev attest --prune` (`removed 3 orphan entries`) and `specdev attest tc-retire-ec --yes` cleared them, and `spec-check` ended with one error fewer than the unchanged example (the E740 of the deleted edge case). A node that other nodes link is removed by the loop of Removing a node above. Run, taking the id out: with `removes` listing a second id that is gone, the id was taken out of the fixture and the criterion, `specdev attest tc-retire-ec --yes` cleared the E763 that the edit left, and `spec-check` showed the 24 errors of the example.

**Promotable**: No (error only).

### E343 REALISATION_OUTDATED

**Trigger**: Raised by the release gate, which `specdev release --tag` runs before it cuts a tag (`specdev release prep` lists it, `specdev status` shows it in its release section; `spec-check` never reports it): a `refines` link of a task criterion of a closed milestone points at a node whose content changed since the link was accepted, and no closed milestone has a criterion that refines the current version. `proof.realisation.unresolved_realisations(graph, lock, seed_texts)` computes it; each entry carries `code` `E343`, `kind` `outdated`, the milestone, the target, the current hash and the milestone that already carries the answer but is not closed (`existing_milestone`, else `None`). Run on a copy of the worked example with `ms-account-recovery` done and `ac-password-reset-3` reworded: `UnresolvedRealisation(code='E343', kind='outdated', milestone='ms-account-recovery', target='ac-password-reset-3', current_hash='sha256:3295...2ce3', existing_milestone=None)`. `specdev release --tag v2.0.0` on a copy in that state (the worked example with the milestone closed, the criterion reworded and a release tag pattern declared) printed `E343 milestone ms-account-recovery realised ac-password-reset-3, which changed since; carry the change in a milestone and close it`, exit 1, no tag.

**Resolution**: Owner `release-gate`. Add a change milestone: a milestone with a task criterion that refines the changed node (so its link is accepted at the new content) and close it; the target is then `superseded` and the entry is gone. Run: milestone `ms-token-ttl` with `tc-ttl-31` refining `ac-password-reset-3`, open: the entry named it in `existing_milestone`; set to done: the list was empty. With the change milestone open the gate printed `E343 milestone ms-account-recovery realised ac-password-reset-3, which changed since; close its change milestone ms-token-ttl`; with it done `specdev release --tag v2.0.0` printed no E343.

**Promotable**: No (error only).

### E344 REALISATION_REMOVED

**Trigger**: Raised by the release gate (`specdev release --tag`, listed by `specdev release prep`, shown by `specdev status`; `spec-check` never reports it): a `refines` link of a task criterion of a closed milestone points at a node that is gone, and no closed milestone has a criterion whose `removes` names that node or a node that contained it (the containers are recorded in the lock entry, so the removal of the FR `fr-password-reset` answers the removal of its criterion `ac-password-reset-3`). Computed by `unresolved_realisations`; each entry carries `code` `E344`, `kind` `removed`, `current_hash` `None`. Run, with `fr-password-reset` deleted from the example: `UnresolvedRealisation(code='E344', kind='removed', milestone='ms-account-recovery', target='ac-password-reset-3', current_hash=None, existing_milestone=None)`. A removed link never becomes superseded. `specdev release --tag v2.0.0` on a closed copy of the example (a release tag pattern declared) after `specdev json delete --id ac-password-reset-3` printed `E344 milestone ms-account-recovery realised ac-password-reset-3, which is removed since; carry the change in a milestone and close it`, exit 1, no tag.

**Resolution**: Owner `release-gate`. Add a closed milestone with a removal criterion (`removes: [fr-password-reset]`) that lists a removal fixture with the same `removes` (E341). Run: `ms-retire-reset` with `tc-retire-reset` and `fix-reset-gone` done: the list was empty.

**Promotable**: No (error only).

### E347 VERIFIER_NO_VALID_EVIDENCE

**Trigger**: Returned by `proof.proof.proof_errors(graph, ctx, scope, cap, ...)` for the gate that calls it (the close gate, the release check); no `spec-check` check runs it. `specdev milestone close` and `specdev status --milestone` run it for the criteria of the closing milestone and print its findings as E811 (see [Milestone Lifecycle](#milestone-lifecycle-80x--81x--82x--83x)), with the subcode and the way out of this entry; the release gate (`specdev release --tag`, listed by `release prep`, shown by `status`) and the production gate (`specdev release check --stage prod --tag`) call it too. A binding that a verifier of the node needs, at a stage up to the gate's cap, has no valid passing evidence. The `subcode` is the reason: `NO_EVIDENCE` (no run wrote a file), `NONZERO_EXIT`, `GUARD_NOT_MATCHED`, `STALE_TREE` (the code changed since the run), `STALE_HASH` (the binding, its verifier or a node it proves changed since the run, or is gone), `STALE_TP_VERSION` (a third party the proved nodes rely on is at another version than the pin, or has a declared version source and no version recorded by the run), `STAGE_TOO_LOW` (the run was at a lower stage than the binding). Owner: the step of the node; at the production gate the finding carries the owner `release-gate` (the gate stamps it, a ruling of the 1.2.0 build), and at the release gate `status` groups it under the step of the node. Run on a copy of the worked example, whose record `ver-password-reset-expired-token` runs the host's own test command, which a copy cannot run (there `verify run` printed `FAIL ... (exit 1)` and the finding was `NONZERO_EXIT`: `the commands failed; fix it, then run ...`); so the record was first re-bound to `python -c "print('expired token case passed')"` (`verify bind fix-password-reset-expired-token --command ... --guard 'expired token .*passed'`), then left unrun, then run, then the code edited: `E347 criterion ac-password-reset-3: binding ver-password-reset-expired-token has no valid evidence (NO_EVIDENCE): no run has written evidence for it; run `specdev verify run ver-password-reset-expired-token --stage dev``; after the run, `proof_errors` returned nothing; after a file under the code tree was added, `... (STALE_TREE): the code changed since the run; run `specdev verify run ver-password-reset-expired-token --stage dev``. After a run, a change of the binding (its commands, its guard, its stage or the nodes it proves: `verify bind` again) or an edit of a node it proves gives `... (STALE_HASH): the binding, its verifier or a node it proves changed since the run; run `specdev verify run ver-password-reset-expired-token --stage dev``: the evidence rests on the binding, so a changed binding needs a new run (a `verify bind` that changes nothing leaves the evidence valid). Evidence written before this rule did not record the binding and reads as `STALE_HASH` once: run it again. A manual fixture or a rule enforced by `review` has no binding: its finding says `verifier <id> has no valid evidence (NO_EVIDENCE): a person attests it: run `specdev verify attest <id>``. Run on a copy whose second fixture was made manual: `E347 task-criterion tc-confirm-reused-token: verifier fix-password-reset-reused-token has no valid evidence (NO_EVIDENCE): a person attests it: run `specdev verify attest fix-password-reset-reused-token``; after `specdev verify attest fix-password-reset-reused-token` (a person's decision; it records the stage the node needs, printed, and the code tree) `proof_errors` returned nothing.

**Resolution**: Owner `step:<the step of the node>` (`release-gate` at the production gate). Run the binding the message names. At the production gate the binding is run at `--stage staging`: a copy whose tag was cut with the latency NFR waiting for staging proof printed `release check --stage prod v1.0.0 (commit ..., code tree ...): blocked, 1 error(s)` and `E347 nfr nfr-latency-reset-email: binding ver-latency has no valid evidence (NO_EVIDENCE): no run has written evidence for it; run `specdev verify run ver-latency --stage staging``, exit 1; `specdev verify run ver-latency --stage staging` printed `PASS ver-latency at staging`, the evidence was committed, and the same `release check` printed `... passes`, exit 0. Run (on the re-bound record of the Trigger): `specdev verify run ver-password-reset-expired-token --stage dev` printed `PASS ver-password-reset-expired-token at dev` and the next `proof_errors` for the criterion and the API returned nothing; the same after the run that follows a changed binding, a changed proved node or a changed code tree. For `NONZERO_EXIT` and `GUARD_NOT_MATCHED` fix the test or the guard first. For `STALE_TP_VERSION` after a pin bump, while the repository still declares the old version, the run alone does not clear it: the run records the version the repository declares (the file `third-party check` names), so make that file say the pin first. The message reads `... (STALE_TP_VERSION): the run did not record the pinned version of a third party; check the pins with `specdev third-party check` and fix what it names, then run `specdev verify run ver-password-reset-expired-token --stage dev``. Run, on the declarations fixture (a bound record run once, then `third-party pin tp-argon2 0.42.0`): `proof_errors` gave `STALE_TP_VERSION`; `verify run` again still gave it; with `package-lock.json` edited to `0.42.0`, `third-party check` printed `every pin matches its declared sources`, `verify run` printed `PASS` and `proof_errors` returned nothing. The reason also follows when a third party has a declared source and the run recorded no version for it, because the source was declared after the run or the third party came to be relied on after it. Run, on the declarations fixture with the record run once before `host_declarations.json` was copied into `spec/common/`: `proof_errors` returned nothing; after the copy it returned `E347 criterion ac-password-reset-3: binding ver-password-reset-expired-token has no valid evidence (STALE_TP_VERSION): ...` and the same for the API; the repository file already said the pin, `third-party check` printed `every pin matches its declared sources` and named nothing to fix, so `verify run` alone cleared it (`PASS ver-password-reset-expired-token at dev`, then nothing) and the evidence then held `{'tp-argon2': '0.41.1', 'tp-mailrelay': 'api-v3'}`. A third party with no `pin_sources` entry is not compared unless the run recorded a version for it: with `verify run ver-password-reset-expired-token --installed tp-argon2=0.41.1` and no entry, `third-party pin tp-argon2 0.42.0` gave `STALE_TP_VERSION`; without `--installed`, nothing. A `pin_sources` key may be an id the third party had before a rename: after `node rename tp-argon2 tp-argon2-lib` with the key still `tp-argon2`, `verify run` recorded `{'tp-argon2-lib': '0.41.1', ...}` and, after `third-party pin tp-argon2-lib 0.42.0`, `proof_errors` returned `STALE_TP_VERSION`. An edit of a spec node that the binding and its verifier do not prove or name (a glossary term, say) leaves the evidence valid: run on the example, a glossary definition edited, `proof_errors` returned nothing. A seed, a plan, an anchor or the lock edit leaves evidence valid too: run on the example, after the record was re-bound to the one-liner and run, a milestone summary of `16_impl_context.json` patched, a `note` added to `impl_context/ms_account_recovery_plan.json`, trailing blank lines added to `extras/trace.lock.json` and `docs/seed/seed_accounts.md` rewritten, `proof_errors` returned nothing (the test `test_spec_plan_anchor_and_lock_edits_leave_evidence_valid` pins it); an edit of a seed changes the content hash of the seed node only.

**Promotable**: No (error only).

### E348 OBLIGATION_NOT_PROVEN

**Trigger**: Returned by `proof_errors` (as E347; the close gate prints it as E811; the release gate (`specdev release`) and the production gate (`specdev release check --stage prod`) print it as E348, owner `release-gate` at the production gate). Two subcodes. `UNBOUND`: a verifier of the node has no binding for it, which is one of three facts, each with its own words: the verifier has no binding at all (the first example below); it has bindings and none proves this node (`its verifier <V> has the binding <B>, but no binding of <V> proves <node>; add one that does with `specdev verify bind <V> --proves <node> --command "<command>" --guard "<regex>"``, or, where no binding of that verifier could prove the node, `... `specdev node <V>` shows what it proves and its bindings``); or a binding names the node at a stage below the one the node needs (`its verifier <V> has the binding <B> at stage <stage>, and <node> needs stage <stage>; bind it again at that stage with `specdev verify bind <V> --id <B> --proves <its nodes> --command "<command>" --guard "<regex>"``). A command is printed only when `verify bind` accepts it as given. `NO_VERIFIER`: nothing verifies the node (a task criterion with no `verified_by` too); or a task criterion lists verifiers that all stand and none of them can prove a node it refines, and then the words are E745's for that pair (`task criterion <c> refines <o> but none of its verifiers (<listed>) verifies <o>, a node that contains it or a node it contains (for a threat or an edge case: one of its mitigations or a verifier of one); add a verifier that does`; for an obligation of an extension `... is named in verified_by of <o>; list in verified_by of <c> a verifier that <o> names (<its verifiers>), or add a verifier of <c> to verified_by of <o>`). Examples, on the worked example: `E348 invariant inv-reset-token-single-use: its verifier fix-password-reset-reused-token has no binding; bind it with `specdev verify bind fix-password-reset-reused-token --command "<command>" --guard "<regex>"`` and `E348 criterion ac-password-reset-1 has no verifier to prove it: add a fixture or a job that verifies it`. A binding above the cap of the gate gives nothing (it is pending), and with the close gate's keywords a `staging` or `prod` binding is ignored. Missing verifiers are found earlier, at spec time, by E743. An obligation of an extension (step 13) names its verifiers in its own `verified_by`, so its `NO_VERIFIER` advice differs: `E348 table tbl-reset-token has no verifier to prove it: name a fixture or a job in verified_by of tbl-reset-token`, and for a kind whose schema declares no such link `E348 table tbl-reset-token has no verifier to prove it: the kind table declares no verified_by link; declare one to a fixture or a job in extensions/ext_01_database.schema.json, then name the verifier in verified_by of tbl-reset-token` (both from `specdev status` on copies of the extension example).

**Resolution**: Owner `step:<the step of the node>`. Bind the verifier, or add one. A binding may name an obligation of an extension that lists the verifier: `specdev verify bind fix-password-reset-reused-token --command "python -c \"print('reused token case passed')\"" --guard "reused token .*passed" --proves tbl-reset-token` printed `proves: tbl-reset-token`. Run, with a command that a copy of the example can run (the host's own test file does not exist in it: `verify run` of `python3 src/reused_token_test.py` printed `FAIL ... (exit 2)`): `verify bind fix-password-reset-reused-token --command "python -c \"print('reused token case passed')\"" --guard "reused token .*passed"` then `verify run ver-password-reset-reused-token` (`PASS ver-password-reset-reused-token at dev`): the invariant no longer appeared. For `NO_VERIFIER`: a fixture `fix-reset-link-sent` that verifies `ac-password-reset-1` was added (E743 asks for the same fixture); `proof_errors` then returned E348 `UNBOUND` until `verify bind fix-reset-link-sent --command "python -c \"print('link sent case passed')\"" --guard "link sent .*passed"` (E347 `NO_EVIDENCE` after it) and `verify run ver-reset-link-sent` (`PASS ver-reset-link-sent at dev`), after which it returned nothing. The fixture was added with `specdev json insert spec/08_fixtures.json '.fixtures' '<fixture>'`.

**Promotable**: No (error only).

### W350 SUBMODULE_DIRTY_NOT_COVERED

**Trigger**: `specdev verify run` found a submodule of the host with uncommitted content. The code tree holds a submodule as the commit it has checked out, so uncommitted edits inside it are not in the tree id and a run on them would be recorded against the committed code. The run goes on (warning only). Example: `W350 submodule 'theme' has uncommitted content that the code tree does not see; commit it in the submodule and update the pointer here`, printed on stderr before the run's result. Only a registered submodule (one `git submodule status` lists) is checked: run on the example, a file edited inside a nested repository that is not a registered submodule (a vendored clone not in `.gitignore`) gave no warning.

**Resolution**: Commit the content in the submodule: the next `verify run` printed no warning. Then update the submodule pointer in the host.

**Promotable**: No (warning only; no E counterpart).

### W351 RUN_CHANGED_CODE_TREE

**Trigger**: The code tree after a `specdev verify run` binding differs from the tree before it: the commands wrote or changed a file that is tracked or not ignored. The run goes on and the evidence records the tree measured after the run, so that a later check sees the same tree. Example, with a command that wrote `build/out.txt`: `W351 the run of 'ver-password-reset-reused-token' changed the code tree; add the generated paths to code_tree_exclusions or .gitignore`, printed on stderr.

**Resolution**: Add the generated paths to `code_tree_exclusions` of `spec/common/host_declarations.json` (a new file holds `{"$schema": "vc:host-declarations", "code_tree_exclusions": ["build/"]}`; without the `$schema` line `spec-check` reports `E520 ... host_declarations.json: missing_schema_uri`), or to `.gitignore`. Run on the example with a binding whose command wrote `build/out.txt`: with that file in place `spec-check` added no E520 (24 errors, as before) and the next run of the same binding printed no warning.

**Promotable**: No (warning only; no E counterpart).

## Prompt / Schema / Dependency-Order Drift (54x, continued)

### E540 SELF_OR_FORWARD_DEPENDENCY

**Trigger**: Fired by `dependency_order_lint.py` when a prompt file references (via a `spec/NN_*` path mention) either itself (self-dependency) or a step that comes later in the waterfall (forward dependency) — both violate the forward-only ordering.

**Resolution**: Remove the self-reference, or move the referenced content to a step that precedes the current one in `tools/step_order.json`'s `steps` ordering.

**Promotable**: No (error only).

### E543 STEP_METADATA_INCONSISTENT

**Trigger**: Fired by `dependency_order_lint.py` (M4 check) in three shapes, all comparing `tools/step_order.json`'s `step_metadata[].required_spec_inputs` against the `downstream_consumers`-derived inverse graph: (1) a `step_metadata` key references a step not declared in the top-level `steps` array (phantom key); (2) a step's `required_spec_inputs` is missing an entry implied by another step's `downstream_consumers`; (3) a step's `required_spec_inputs` has an extra entry not implied by any `downstream_consumers`.

**Resolution**: `step_metadata` and `downstream_consumers` are generated: correct the hand-kept keys of `tools/step_order.json` (`steps`, `declared_edges`) if the fault comes from them, then run `specdev registry-generate --repo-root <toolkit>`. Do not edit the two generated keys by hand.

**Promotable**: No (error only).

## Spec Quality Extras (51x / 52x / 57x)

### E510 PLACEHOLDER_VALUE_FOUND

**Trigger**: Fired by `spec_quality_lint.py`'s independent placeholder scan when any string value in a spec artifact matches a marker (the markers TBD, TODO, FIXME, XXX and AUTO-DERIVE as whole words, any case, e.g. `[TBD]`, `[FIXME]`, `[AUTO-DERIVE]`; the English word "placeholder" and the sentinel "-tbd" written after a hyphen are not markers).

**Resolution**: Replace the placeholder text with real, project-specific content.

**See also**: E511 (removed — was redundant with this independent scan).

### E512 ASSUMPTION_HAS_PLACEHOLDER

**Trigger**: Fired by `spec_quality_lint.py` when a value inside an `assumptions[]` entry matches a marker (the markers TBD, TODO, FIXME, XXX and AUTO-DERIVE as whole words, any case; the English word "placeholder" and the sentinel "-tbd" written after a hyphen are not markers).

**Resolution**: Replace the placeholder text in the assumption with a concrete, project-specific statement.

**See also**: E571/W571 ASSUMPTION_VAGUE_QUANTIFIER, W572 ASSUMPTION_COUNT_HIGH (the other assumption-content checks). An id written in the text of an assumption is E752.

### E521 VALIDATOR_RUNTIME

**Trigger**: A validator's own execution fails unexpectedly and is caught rather than propagating an unhandled exception — emitted from several sites (`canonical/lint.py` schema-validation runtime errors, `validation/validate.py` deep-validation critical errors, `glossary_drift_lint.py` runtime errors). Also used as the fallback code in `ensure_spec_errors()` when a raw string error cannot be parsed into a structured `SpecError`.

**Resolution**: Inspect the embedded exception type/message in the error text to diagnose the underlying failure (malformed input, missing file, bad schema); fix the root cause and re-run.

**Promotable**: No (error only).

## Glossary Parity (60x)

### E606 GLOSSARY_PROPOSAL_DRIFT

**Trigger**: Fired by `glossary_drift_lint.py` when a `03_glossary.json` `terms[]` entry's `definition` differs from the `definition` on its matching `canonical_proposals` entry (matched by `term-{temp_id}`, `kind == "term"` proposals only — acronym proposals are excluded since acronyms have no `terms[]` counterpart). Both texts are compared after collapsing whitespace, composing Unicode and folding curly quotes and dashes, and the message names the first differing position (`first_difference_at=<n>`).

**Resolution**: Reconcile the term's `definition` in `terms[]` with the corresponding `canonical_proposals` entry so both describe the same definition.

### E607 GLOSSARY_CANON_DRIFT

**Trigger**: Fired by `glossary_drift_lint.py` when a `03_glossary.json` term's `definition` differs from the `definition` of the already-accepted `cn:project:` canon entry it's bound to via `term_ref`, or when the term's label (`term`) is neither that entry's `preferred_label` nor one of its `aliases` (compared ignoring case; message has `field=preferred_label`), or, for a `canonical_proposals` item of any other step (for example a capability or a metric), when its `definition` or `proposed_label` differs from the canon entry `cn:project:<kind>:<temp_id>` it was made into (message starts `CANON_PROPOSAL_DRIFT`). Texts are compared after collapsing whitespace, composing Unicode and folding curly quotes and dashes (a text that differs only so is not drift), and the message names the first differing position (`first_difference_at=<n>`).

**Resolution**: Decide which text is right. Either patch the glossary term (or the proposal) to match the canon entry, or update the canon entry from the proposal with `specdev canon-accept --from spec/03_glossary.json --namespace cn:project: --update --repo-root ./devspec_toolkit --git-root .` (add `--dry-run` first to see what would change; the proposal in `canonical_proposals` must hold the new text, and with no proposal the command prints `OK (no proposals found)` and changes nothing; add the proposal with `specdev json patch spec/03_glossary.json '.canonical_proposals' '[<item>]' --repo-root ./devspec_toolkit` when the array is empty or absent, `specdev json insert spec/03_glossary.json '.canonical_proposals' '<item>' --repo-root ./devspec_toolkit` when it has items (`json insert --step 03` is refused); the item is `{"temp_id": ..., "kind": "term", "proposed_label": ..., "definition": ..., "source_field": "terms[0].term"}`). `--update` rewrites `definition`, `preferred_label` and `aliases` in `manifest.json` and in `kinds/<kind>.json` when the canon has one; `canonical-autofix` does not touch definitions. `specdev guide E607` prints the steps for each case (definition, label, proposal of another step).

### W606 GLOSSARY_CANON_ORPHAN

**Trigger**: Fired by `glossary_drift_lint.py` when a `cn:project:` canon entry whose lifecycle records `accepted_from: 03_glossary.json` is neither referenced in `canonical_refs_used[]` nor still present as a `canonical_proposals` entry — it was accepted from the glossary but the glossary no longer names it anywhere.

**Resolution**: Either re-add a reference to the canon ID in the glossary (if it's still a valid term), or leave the canon entry in place as an intentionally-retained but currently-unused registration.

**Promotable**: No (warning only).

## Step-16 Anchor Validation Extras (E309 / W585–W610)

### E309 ANCHOR_CHECKLIST_DRIFT

**Trigger**: Fired by `step_16_anchor.py` in two shapes. (1) `[prefix]`: two `milestone_index` entries declare the same `checklist_id_prefix`, so two milestones would allocate checklist ids from the same namespace: `E309 <anchor file>: ANCHOR_CHECKLIST_DRIFT [prefix]: checklist_id_prefix 'PWRESET' is shared by milestone_index entries 'ms-account-recovery' and 'ms-account-lockout' — two milestones cannot allocate checklist IDs from the same namespace.` (2) `[mapping]`: the same plan item `id` appears in two plan files with different `realises` sets, so one id stands for two things: `E309 <anchor file>: ANCHOR_CHECKLIST_DRIFT [mapping]: plan item 'PWRESET_CONFIRM_EXPIRED_01' realises 'tc-confirm-expired-token' in 'ms_account_recovery_plan.json' but 'tc-confirm-reused-token' in 'ms_account_lockout_plan.json' — same id, different realises`. The plans are found through the `milestone` key of the plan files.

**Resolution**: For `[prefix]`, give each milestone a unique `checklist_id_prefix`. For `[mapping]`, give one of the two items another id; a W610 on the same item says the id must start with the prefix of its row. Followed: the item of the second plan became `LOCK_CONFIRM_REUSED_01` (its row prefix is `LOCK`), and `specdev validate spec/16_impl_context.json` printed `OK` (E309 and W610 both gone).

**Promotable**: No (error only; no `W309` counterpart).

### W585 ANCHOR_DRIFT_SKIP

**Trigger**: Fired by `step_16_anchor.py` when `spec_path` is not provided to `validate_step_16_anchor`, so all filesystem-dependent drift checks (W588, W589, W608 for plan files, W611, E308 [scope], E308 [ownership], E309 [mapping], W610) are skipped — only the in-memory `milestone_index` checks still run.

**Resolution**: Pass `spec_path` when invoking the anchor validator so the filesystem-dependent checks can run.

**Promotable**: No (warning only).

### W586 ANCHOR_VALIDATOR_WRONG_ARTIFACT

**Trigger**: `validate_step_16_anchor` is called on an artifact that is neither field-marked (`artifact_role == "anchor"`) nor path-marked (`spec/16_impl_context.json` outside `impl_context/`) — indicating a routing bug in `validate.py`'s dispatch, or a mis-authored artifact that should not have reached the anchor validator.

**Resolution**: Fix the routing logic in `validate.py`, or correct the artifact's `artifact_role`/file location so it is unambiguously an anchor or a milestone plan.

**Promotable**: No (warning only).

### W589 ANCHOR_MILESTONE_MISSCHEMAED

**Trigger**: A JSON file under `impl_context/` parses successfully but declares a `$schema` other than `vc:16-impl-context` — it isn't recognized as a milestone plan, so it's excluded from every cross-milestone drift check (E308/E309).

Printed: `W589 <anchor file>: ANCHOR_MILESTONE_MISSCHEMAED: 'ms_wrong.json' in impl_context/ has $schema='vc:other' — expected 'vc:16-impl-context'. Drift checks skipped this file.`

**Resolution**: Correct the file's `$schema` to `vc:16-impl-context`, or move the file out of `impl_context/` if it isn't meant to be a milestone plan. Followed: removing the file made `specdev validate spec/16_impl_context.json` print `OK`.

**See also**: W611 ANCHOR_DRIFT_SUPPRESSED (fires when W589/W588 filter out every milestone plan, suppressing drift detection entirely).

### W608 ANCHOR_LEGACY_SCHEMA

**Trigger**: Two cases. (1) The artifact at the anchor path (`spec/16_impl_context.json`) declares `$schema='vc:16-impl-context'` — the pre-Trinity-split, per-milestone schema — instead of the anchor's own `vc:16-anchor` schema. Schema validation against `vc:16-impl-context` still passes, but the file is contributing nothing to cross-milestone drift detection. (2) A plan file in `impl_context/` declares `vc:16-impl-context` but has no file-level `milestone` key (the pre-1.2.0 plan shape); the file is skipped by the drift checks until it names its milestone.

**Resolution**: For case (1), migrate: move per-milestone checklist content to `spec/impl_context/<milestone>_plan.json`, rewrite the anchor file against `vc:16-anchor` (with `plan.summary`, `plan.ambiguities`, `plan.drift`, `plan.milestone_index`), and set `artifact_role='anchor'`. For case (2), add the roadmap milestone id as the plan file's file-level `milestone`. See `prompts/prompt_16_impl_context.md`.

**Promotable**: No (warning only).

### W609 ANCHOR_MISFILED

**Trigger**: A file with `artifact_role='anchor'` lives inside `spec/impl_context/` instead of at `spec/16_impl_context.json`. The routing logic demotes the dispatch, so every drift check resolves `impl_context_dir` to a nonexistent nested path and silently no-ops.

**Resolution**: Move the file to `spec/16_impl_context.json` (one level up from `impl_context/`) so cross-milestone drift checks can resolve the `impl_context/` sibling directory correctly.

### W610 ANCHOR_PREFIX_VIOLATION

**Trigger**: A checklist item `id` in a milestone plan does not start with `<checklist_id_prefix>_` (the prefix and an underscore), the `checklist_id_prefix` being the one declared for that milestone in the anchor's `milestone_index` (the row whose `about` equals the plan's file-level `milestone`; a plan that no row is about is skipped, see W611).

**Resolution**: Rename the checklist item `id` to start with the declared prefix (`{prefix}_`), or correct the `checklist_id_prefix` in `milestone_index` if the item's ID is actually correct.

**See also**: E309 `[prefix]` shape (a prefix collision between two milestones, vs. W610's single-milestone prefix mismatch).

## Upstream Backlog (61x)

### W613 UPSTREAM_BACKLOG_UNCLASSIFIED

**Trigger**: Fired by `specdev upstream-backlog` (`analysis/upstream_backlog.py`) for each item it lists under the group `unplaced`: an item none of whose `about` ids names a node of the spec (the message names `<artifact>:<item id>`), or an item of the 1.1.1 shape (no `about`) whose `impact[]` names no step. An item with at least one `about` id that names a node is placed under the step of that node and never fires W613. Applies to the open items of the step files, the anchor and the milestone plans (`plan.ambiguities[]`, `execution.emergent_ambiguities[]`).

**Resolution**: Informational only. For an item with `about`, correct the id (it may be misspelled, or the node was renamed or deleted). For an item of the 1.1.1 shape, name a spec file in its `impact[]` as `spec/NN_name.json` (optionally `spec/NN_name.json:<id>`; `06_invariants.json` without `spec/` places nothing and the item stays under `unplaced`) or give it `about`. No per-artifact fix is required.

**Promotable**: No. Deliberately excluded from `PROMOTABLE_PAIRS` — informational only, never promoted.

### W617 UPSTREAM_BACKLOG_STATUS_FILTERED

**Trigger**: Fired by `specdev upstream-backlog` whenever its `--status` filter (default `open`) excludes at least one record that otherwise satisfies the `--severity` threshold. DEVSPEC-123: a bare invocation against a milestone plan where most ambiguities had already been resolved looked like the tool was scanning nothing, when in fact `execution.emergent_ambiguities[]` was being scanned correctly — the resolved records were just silently outside the default view. The filters apply to items of the 1.1.1 shape only: an item with `about` is always listed and is never counted in this warning.

**Resolution**: Informational only — re-run with `--status all` (or `--status resolved`) to see the hidden records. The JSON payload also carries this count as `summary.hidden_by_status_count`, which is always present (0 when nothing is hidden) for programmatic consumers.

**Promotable**: No. Deliberately excluded from `PROMOTABLE_PAIRS` — informational only, never promoted.

## Registry Checks (62x)

### E620 REGISTRY_MISSING_STEP

**Trigger**: Historical/registered code for "a step in `tools/step_order.json` is not registered in `entry_key_registry.json`" (R001). As of the registry-generator hardening (W3), this check moved to the toolkit's own unit test suite (`tests/unit/toolkit_invariants/test_step_registry_coverage.py`, `T-step-registry-coverage`) since the generator now enforces step coverage as an internal contract, making a host-runtime check redundant. E620 is retained in `ERROR_CODES` for historical reference and backward compatibility with external tooling that parses it, but `specdev registry-check` no longer emits it.

**Resolution**: Not applicable at host-runtime (the check no longer fires there). If a step is missing from the registry, run `specdev registry-generate` and confirm `pytest tests/unit/toolkit_invariants/test_step_registry_coverage.py` passes.

**Promotable**: No (error only).

### E621 REGISTRY_PHANTOM_BASENAME

**Trigger**: R002 — `specdev registry-check`'s `_check_phantom_basenames` finds a basename registered in `tools/entry_key_registry.json` that does not appear in `tools/extraction_paths.json`.

**Resolution**: Remove or rename the orphaned entry in `entry_key_registry.json`, or add the corresponding entry to `extraction_paths.json`. Run `specdev registry-generate` to regenerate both files consistently.

**Promotable**: No (error only).

### E622 REGISTRY_DRIFT

**Trigger**: R003 — `specdev registry-check` finds that a registered `(array_path, id_field)` pair no longer matches the live spec file's structure: the declared array path is not an array, or its entries lack the registered `id_field`. An absent collection, root or nested (e.g. an optional root `constraints` or a task's `acceptance_criteria`), is not drift: collections may be legitimately optional per schema, and required presence is owned by schema validation in `spec-check`. A present-but-wrong-shape collection (including a key present with `null`) and one whose first entry lacks the `id_field` still fire E622. A file whose top level is not an object is not E622: its one finding is the schema validation's `invalid_document_root_type`.

**Resolution**: Run `specdev registry-generate` to regenerate `entry_key_registry.json`/`extraction_paths.json` from the current schemas, or fix the schema/spec structure if the drift indicates an unintended shape change.

**Promotable**: No (error only).

### W614 UNREGISTERED_ARRAY

**Trigger**: R004 — a host spec file has an array of dict items bearing an `*_id` (or `id`) field that is not declared in the registry as a known `(basename, array_path)` pair — a novel array the generator doesn't yet know about.

**Not given** for a file whose `$schema` names an extension (`vc:ext-NN-<topic>`), wherever it lies: its kinds are the host's, and step 13 reports a data file at the wrong place.

**In a host**, for a file no toolkit schema judges, the message says what a host can do: `No toolkit schema judges <file> (its "$schema" "<uri>" names no schema of the toolkit), so it is not the file of a step: move it out of the spec folder, or declare it as an extension of step 13 (its schema and data file in the extensions folder of the spec, its entry in 13_extension_manifest.json).` (`it has no "$schema"` when it has none).

**Resolution** (a step file, or a file a toolkit schema judges: work on the toolkit): If the array should be tracked (e.g. for cross-step ID validation), add it to the registry source and run `specdev registry-generate`. If it's intentionally untracked free-form data, no action is required — R004 is advisory (WARNING, not ERROR) precisely because the generator may not yet cover every new array shape.

**Promotable**: No (warning only).

## Open Items (63x)

An open item is an entry of an `ambiguities` array (the step files 00 to 15, the anchor's `plan.ambiguities`, a milestone plan's `plan.ambiguities` and `execution.emergent_ambiguities`) that has not been answered and deleted: a question the spec cannot answer yet. An item of the 1.2.0 shape has `about` (the ids of the nodes it is about, or a node kind with `missing_kind`) and, once the operator has answered, a non-empty `decision`. An item of the 1.1.1 shape has `severity` and `status` and is open until `status` is `resolved`. The check is `open-items` (`validation/open_items.py`), at one of three gates.

`spec-check` reports W630 (check `open-items`): in plain `spec-check` and in `spec-check --step` and `--paths`. `specdev milestone close` runs the close gate and reports E632. `specdev spec-check --merge` runs the merge gate (check `merge-open-items`) and reports E631 and W633; `--merge` is the only mode that runs it, so plain `spec-check`, `--step` and `--paths` never print E631 or W633.

### W630 OPEN_ITEM

**Trigger**: An open item exists. The step gate reports one W630 for each item of the 1.2.0 shape, for example `open item amb-reset-seed in 05_interface_contracts.json: about seed-accounts; answer known: apply in the batch pass` (the item has a `decision`) or `... answer needed from the operator` (it has none). For items of the 1.1.1 shape (the message calls them legacy) it reports one summary for each artifact and step, for example ``3 legacy open items in 05_interface_contracts.json (ambiguities); see `upstream-backlog` ``. The parenthesis names the array that holds them, and the owner is the step of that array: a step file `00` to `15` gives `(ambiguities)` and `step:<step of the file>`; a data file of an extension gives `(ambiguities)` and `step:13` (`open item amb-token-retention in extensions/ext_01_database.json: about fr-password-reset; answer needed from the operator`); the anchor `16_impl_context.json` gives `(plan.ambiguities)` and `step:16`; a milestone plan gives `(plan.ambiguities)` with `step:16a` and `(execution.emergent_ambiguities)` with `step:16b`, so a plan with legacy items in both arrays gets two summaries. For one item the finding carries its `node_id`. An item with no id is named `(no id)`: `open item (no id) in <file>: ...`. An item of the plan of a closed milestone (its anchor row is `done`) is skipped, as the plan is frozen: run, with an item added by hand to the plan after the close, `spec-check` printed no W630 (check `open-items` PASS) and E827 for the plan; while the milestone is `in_progress` the same item is a W630. A spec file that cannot be read (no permission, or a folder named like a step file) ends the check with one E520, `cannot read <path>: <reason>`, owned by the step of that file (`step:04` for `04_fr_list.json` in `spec-check --json`); the other checks of the run go on.

**Resolution**: Warning only; it never blocks. `specdev upstream-backlog` lists the items by the step they are about. Apply a known answer in the batch pass and delete the item; ask the operator for an answer that is needed.

**Promotable**: No. Not in `PROMOTABLE_PAIRS`: `SPECDEV_WARNINGS_AS_ERRORS=1` leaves it a warning, and `SPECDEV_PROMOTE_CODES=W630` is ignored with a warning on stderr.

### E631 OPEN_ITEM_AT_MERGE

**Trigger**: The merge gate finds an open item that is not in a frozen plan, one E631 for each item, owner `merge-check`, for example `open item amb-reset-seed in 05_interface_contracts.json: about seed-accounts; apply the answer (known: apply in the batch pass), then delete the item`. `specdev spec-check spec --merge --base-ref main` runs it (check `merge-open-items`, `[FAIL] merge-open-items 1 errors 0 warnings`, exit 1). Run: a branch of a release-ready copy of the example gained that item (`specdev json patch spec/05_interface_contracts.json '.ambiguities' '[<item>]'`, committed), and the same command printed that line as E631 beside the W630 of the check `open-items`.

**Resolution**: Apply the answer to the spec, then delete the item (`specdev json delete --id <item-id>`; run for E632, which has the same resolution: the finding was gone). Followed for E631 on the copy of the Trigger: `specdev json delete --id amb-reset-seed` printed `deleted amb-reset-seed (05_interface_contracts.json .ambiguities[0])`, and the next `spec-check --merge` printed `[PASS] merge-open-items`.

**Promotable**: No (error only).

### E632 OPEN_ITEM_IN_PLAN

**Trigger**: The close gate finds an open item in the milestone plan that is closing, one E632 for each item, owner `close-gate`, for example `open item amb-plan-confirm-status in impl_context/ms_account_recovery_plan.json: about api-password-reset-confirm; answer it and delete the item before the milestone closes`. It looks at the plan of the closing milestone only. `specdev milestone close` runs the close gate, and `close --check` and `status --milestone` show the finding without closing. Printed by a run, for an item written with `specdev json patch <plan> .execution.emergent_ambiguities '[<item>]'`: `E632 open item amb-token-store in impl_context/ms_account_recovery_plan.json: about tc-confirm-expired-token; answer it and delete the item before the milestone closes`.

**Resolution**: Answer the item and delete it before the milestone closes. Followed: `specdev json delete --id amb-token-store` printed `deleted amb-token-store (impl_context/ms_account_recovery_plan.json .execution.emergent_ambiguities[0])` and `milestone close ms-account-recovery --check` no longer printed the E632.

**Promotable**: No (error only).

### W633 OPEN_ITEM_LEGACY_TRIAGE

**Trigger**: The merge gate finds an open item in a frozen milestone plan, one W633 for each item, owner `merge-check`, for example `open item amb-plan-confirm-status in impl_context/ms_account_recovery_plan.json: about api-password-reset-confirm; in a frozen plan: listed for triage, does not fail the merge`. `specdev spec-check --merge` reports it (check `merge-open-items`); a plan is frozen when its milestone is closed, and `spec-check` passes the frozen-plan provider, so at the step gate such an item is silent. Run: on the copy of E631, with the milestone closed (a close record written) and an open item added to the plan's `plan.ambiguities`, `spec-check spec --merge --base-ref main` printed `[WARN] merge-open-items 0 errors 1 warnings` and the line above with the item `amb-plan-confirm-status`, and its exit code did not change.

**Resolution**: Informational only. Decide for each item whether it still matters; a frozen plan is not edited.

**Promotable**: No. Not in `PROMOTABLE_PAIRS`.

## Spec Graph (70x / 72x)

A finding about the spec carries an `owner` (`step:<id>`, `merge-check`, `close-gate` or `release-gate`) and, when a node is involved, a `node_id`. `spec-check --json` prints both, and every finding in it has an `owner`: the one the finding carries, else the row of `tools/error_ownership.json` for its code, else the default owner of its check (`merge-check` for most checks). The codes of the spec graph that do this are E700 to E704, W720, E740 to E749, E752, E761 to E763, E768, E771, E772, E774, E778 and E882 (E760 carries an owner and no node id), and the open-item codes W630, E631, E632 and W633 (owners `step:<id>`, `merge-check`, `close-gate` and `merge-check`). The rows of `tools/error_ownership.json` give the owner of some of them (the others set it when they are raised): the owner of a link finding is the step of the node that holds the link, and E762 and E763 are for the merge check. The codes that refuse a command (E705 to E709, E764, E765, E767, E769, E770, E773) carry no owner.

### E700 LINK_TARGET_NOT_FOUND

**Trigger**: A link field names an id that no node has. Reported by `spec-check` (check `graph`). A `verified_by` or `refines` link of a task criterion of a closed milestone (and of its tasks) is not checked: it keeps naming the fixture or the obligation it had, even after that node is deleted (run: with `fix-password-reset-expired-token` deleted and the milestone `done`, which is one patch of its row in `16_impl_context.json` that sets `status` to `done` and `close` to `{"signed_off_by": "a person"}` together, since `json patch ... .plan.milestone_index[0].status '"done"'` alone is refused with `'close' is a required property`, the E700 on `tc-confirm-expired-token` was gone and the ones on the threat, the edge case and the verification record stayed; with the milestone open all four were reported). The id-keyed writes still resolve what they add: `specdev json patch --id tc-confirm-expired-token .verified_by '["fix-does-not-exist"]'` on that criterion was refused with `E767 the edit would leave the spec with: E700 tc-confirm-expired-token (14_roadmap.json), field verified_by, target 'fix-does-not-exist': no node has that id`, and `json delete --id fix-password-reset-expired-token` wrote and listed the closed criterion's link among the links `now broken`, which `spec-check` then did not report. A link of a closed criterion that is added by a hand edit of the file is not reported either: run, with the milestone `done`, `"ac-no-such-node"` added to `refines` of `tc-confirm-expired-token` gave no E700, and with the milestone set back to `in_progress` it did. A typo in closed work is found when the milestone is reopened. When no file of any step that holds a kind the field accepts exists in the spec, the message says that no file of those steps exists (a kind the field accepts only in addition, a seed, is not counted: the seed manifest is always there), instead of "no node has that id"; when such a file exists but could not be read (for example, it is not valid JSON, or its top level is not an object), the message says that the file could not be read, so the target cannot be checked. This replaces the step 12 E590 check of a job's `depends_on`.

**Resolution**: Owner `step:<holder step>`. Fix the id, or define the node it names.

**Promotable**: No (error only).

### E701 LINK_TARGET_WRONG_KIND

**Trigger**: A link field names a node whose kind is not one of the kinds the field allows. Also: a required field holds only targets of a kind it accepts in addition, which is a seed listed in `derives_from` with no upstream node beside it. Example, an FR whose `derives_from` is `["seed-accounts"]`: `E701 fr-password-reset, field derives_from holds only targets of kind seed (seed-accounts); the field accepts seed in addition and needs at least one of: capability`. The kinds of step 00, a third party of step 02 and an environment of step 02a may derive from a seed alone, and so may a kind whose `derives_from` is optional (an NFR, a threat, and the eight kinds whose `derives_from` holds seeds only).

**Resolution**: Owner `step:<holder step>`. Point the field at a node of an allowed kind. For the seed-only case, add the upstream node the message asks for and keep the seed beside it.

**Promotable**: No (error only).

### E702 LINK_POINTS_DOWNSTREAM

**Trigger**: A link field names a node of a later step (or of the same step, where that is not a declared same-step link).

**Resolution**: Owner `step:<holder step>`. Link only to a node of an earlier step.

**Promotable**: No (error only).

### E703 LINK_CYCLE_SAME_STEP

**Trigger**: Links among nodes of one step form a cycle (a node that links to itself counts). One finding per cycle, naming its members. Reported by `spec-check` (check `graph`); a job `depends_on` cycle or a task `depends_on` cycle is E703, which replaces E141. The tasks of the whole roadmap are checked together, so a cycle that runs through the tasks of two milestones is reported too (1.1.1 did not check it). A single-file `validate` does not report a cycle.

**Resolution**: Owner `step:<step>`. Break the cycle.

**Promotable**: No (error only).

### E704 DUPLICATE_NODE_ID

**Trigger**: An id is defined by more than one node, in one file or in several, whatever the lifecycle of each. Reported by `spec-check` (check `graph`) for the whole spec, and by `validate` on one file for an id repeated inside that file. The message names both definitions and a free numeric-suffixed id. The row of `tools/error_ownership.json` does not list E704: its owner is set when it is raised.

**Resolution**: Owner `step:<step of the later definition>`. Rename one definition.

**Promotable**: No (error only).

### E705 LIFECYCLE_CHANGE_REFUSED

**Trigger**: A `node status` change was refused: an unknown or ambiguous id, a value that is not `active`, `deprecated` or `not_applicable`, `not_applicable` for a node that is not a historical step-14 node (the roadmap milestone, a task or a task criterion of a milestone whose anchor row is `done`; a node that already has the value is not refused), a value other than `not_applicable` or `active` for a step-14 node of a milestone whose anchor row is `done` (`specdev node status tc-confirm-expired-token deprecated` on such a copy printed `E705 'tc-confirm-expired-token' is a step-14 node of milestone ms-account-recovery, which is closed: it takes only not_applicable, and active to take that back; to change the work, add a new task or milestone`; `not_applicable` was written and `active` took it back), a node of role `record` or `seed`, or a write the JSON tools refuse (for example an edit that would introduce a schema violation; the file is left as it was). When a spec file could not be read, the message of an unknown id adds that the node may be in one of the files named, and the command prints `specdev node: could not read <files>; the answer may be incomplete` on stderr first, where `<files>` are the unreadable files joined by ", ". Examples, on the worked example: `specdev node status cap-account-recovery not_applicable` printed `E705 'cap-account-recovery' cannot be set to not_applicable: not_applicable is only for a closed milestone's historical step-14 nodes (a task, a task criterion or the milestone) whose built target was deleted; to take any other node out of use, set it to deprecated`; the same command for `task-implement-password-reset-confirm` while `ms-account-recovery` is open printed the same refusal for that id; on a copy whose anchor row of `ms-account-recovery` was set to `done`, `specdev node status tc-confirm-expired-token not_applicable` printed `tc-confirm-expired-token: active -> not_applicable (14_roadmap.json)` and the one for `cap-account-recovery` was still refused.

**Resolution**: Command usage error: no owner, no node id. Correct the command arguments. To take a node that is not a historical step-14 node out of use, set it to `deprecated`.

**Promotable**: No (error only).

### E706 GRAPH_COMMAND_TARGET_UNKNOWN

**Trigger**: A command was given an id, step, field, kind or role the graph does not know, for example an unknown `--kinds` or `--verbs` name of `trace`, a `--recipe` role that is not `16a`, `16b` or `16c`, or, from the graph and trace commands, an unknown node id, step or link. An unknown step prints `E706 no step '99'; known steps: 00, 01, ...` (`spec-check --step`, `stale --step`, `attest --step`, `step ready`, `json insert --step`, `step create`). `spec-check --step` takes the step as in the file name: `--step 5` prints `E706 no step '5'; known steps: 00, 01, 02, 02a, ... 16c` and `--step 13A` and `--step 13a` print the same with their own text (step 13a no longer exists); each exits 1. An unknown node id prints `E706 no node with the id 'fr-nope'; nearest: fr-password-reset, prod, term-reset-token` from `node`, `node show`, `node candidates --for`, `node rename`, `attest <id>` and `json patch|insert|delete --id`; `trace` prints `E706 no node has the id 'fr-nope'` and names no nearest ids; `node status` prints `E705 no node has the id 'fr-nope'`. `attest <id> --field F` and `--target T` name only the flags given, for a node that holds no such link: `E706 'api-password-reset-confirm' holds no link with target nope`, `E706 'api-password-reset-confirm' holds no link with field nope`, `E706 'api-password-reset-confirm' holds no link with field derives_from and target nope`. When a spec file could not be read, the message of an unknown id adds that the node may be in one of the files named, and the command prints a line on stderr first, for example `specdev trace: could not read <files>; the answer may be incomplete`, where `<files>` are the unreadable files joined by ", ". `specdev third-party pin`, `third-party check --installed` and `verify run --installed` give the same finding for an unknown id (`verify run --all --installed tp-nope=1` printed `E706 no node with the id 'tp-nope'; nearest: tp-argon2, tp-mailrelay, prod`, exit 1) and, for a node that is not a third party, `E706 'api-password-reset-confirm' is of kind api, not a third party; give the id of a third-party node` (exit 1, nothing written).

**Resolution**: Command usage error: no owner, no node id. Correct the command arguments.

**Promotable**: No (error only).

### E707 RECIPE_START_KIND_INVALID

**Trigger**: The start node of a recipe is not of the kind the role starts from.

**Resolution**: Command usage error: no owner, no node id. Start from a node of the right kind.

**Promotable**: No (error only).

### E708 DIFF_REF_UNRESOLVED

**Trigger**: A ref given to `diff` does not resolve, or the spec folder cannot be read at it: for example a `--git-root` that is not a folder or not a git repository, a spec folder that is absent at the ref or outside the git root, or git failing. `spec-check --paths` gives it too for a spec folder outside `--git-root`: `E708 the spec folder <dir> is not inside the git root <root>, so it cannot be found in the repository` (exit 1). `spec-check --step` is not refused in that layout: the report says `base: unavailable` and stderr has a `note:` with the same words. A tree whose extension schemas the graph refuses cannot be read either, and the message names the ref and the lines of that tree: `E708 the tree at ref 'main' cannot be read: the graph refuses the extension schemas that tree holds, as they are at that ref (extensions/ext_01_database.schema.json /properties/datastores/items/properties/tables: an extension kind may not take the role 'verifier'; the roles of an extension kind are context and obligation-system; ...)` (`specdev diff main HEAD` on a copy of the extension example whose `main` held such a schema and whose head had it corrected). A tree read by a caller with too little of the stack left to check its extension schemas is E708 too, and nothing in them is called wrong: `E708 the tree at ref 'main' cannot be read in this call: its extension schemas were not checked, since checking them needs more of the stack than this call has left; nothing in them was found wrong`. With that commit as the base, `spec-check --step 13 --base-ref main` printed `base: unavailable` and the same words in a `note:` that ends `it is the base of the comparison with 'main': every error of an earlier step counts as new`. A schema the graph refuses in the working tree is the E520 of step 13, not E708.

**Resolution**: Command usage error: no owner, no node id. Give a ref that exists. For a ref whose extension schema is refused: nothing is corrected at the head; name a ref whose schema the graph accepts.

**Promotable**: No (error only).

### E709 DIFF_REF_PREDATES_GRAPH_MODEL

**Trigger**: The spec at a ref given to `diff` is stamped (`specdev_version`) with a toolkit version below 1.2.0: the ref is refused whatever its tree holds, because a tree from before the 1.2.0 node model that has ids the registry reads would give a diff that is not meaningful. The message names the stamp (`stamped toolkit 1.1.1, below 1.2.0`). A spec with no stamp (or a stamp file that cannot be read) is judged by its tree as before: it is refused when the tree has no graph node (seeds do not count), the message then says that the tree may predate the model and that it carries no toolkit stamp, and a stamp-less tree that has ids the registry reads is compared as it is, and the result is not meaningful.

**Resolution**: Command usage error: no owner, no node id. Give a ref whose spec folder has graph nodes.

**Promotable**: No (error only).

### W720 LINK_TO_DEPRECATED_NODE

**Trigger**: A link names a node whose lifecycle is `deprecated` and the trace lock has no entry for that link yet, so the link is new. Reported by `spec-check` (check `graph`), together with the missing entry (E761), and by `validate-all`. A link that already has a lock entry raises nothing. Example, after `specdev node status fr-password-reset-request deprecated` and a hand edit that makes `api-password-reset-confirm` link to it: `W720 api-password-reset-confirm, field derives_from, target 'fr-password-reset-request': 'fr-password-reset-request' is deprecated; point the link at the node that replaces it`.

**Resolution**: Owner `step:<holder step>`. Point the link at the node that replaces the deprecated one. Not promotable (no E counterpart).

## Graph Role Checks (74x)

Eight checks of `spec-check` read the nodes of the spec by role: `no-dangling` (E740), `term-use` (E741), `verifier-rules` (E742, E743, E754, E755, E756), `cross-cutting` (E744), `refinement` (E745), `scaffold-paths` (E746), `seed-routes` (E747, E748, E749) and `prose-ids` (E752). They run on every spec, whatever shape its files have: a check is not skipped because a spec looks like 1.1.1. Each finding has an `owner` and a `node_id` (for E747 and E748 the node is the seed); plain `spec-check` prints the message only, `spec-check --json` prints the owner. The step gate (`spec-check --step N`) lists a finding that a later step owns under PENDING (owned by a later step) and does not block on it; it blocks on a finding of step N itself. A **verifier** is what a task criterion's `verified_by` may name: a fixture (step 08), a job (step 12) or a rule (step 10). A fixture or a job proves the nodes its `verifies` names (a job also the nodes its `realises` names); a rule proves itself.

E740, E742 and E743 are **coverage gaps**: a node, or a missing node, that the spec should have linked. `specdev stale` counts them under the step that owns them (`step 08: 0 suspect nodes, 0 suspect links, N coverage gaps`), `specdev coverage` prints them under `Role findings`, and `specdev step ready` counts them as blockers of the steps that link to that step. The other codes of this section are not coverage gaps; only `spec-check` reports them. This is not the same as **pending replay** (what `specdev stale` lists and what E773 refuses on: a suspect link, or a coverage gap, that a step above still holds) and not the same as the step gate's PENDING (a finding that a later step owns).

The messages below are copied from runs on copies of the worked example (`tests/fixtures/graph_example`), with the code as it is now. The worked example is a partial spec: `spec-check` reports 16 E740, 5 E743 and 1 E744 on it, and none of the other codes of this section, and `specdev step ready 14` reports 5 blockers (the five E743 of step 08). These counts are written here and nowhere else in the documentation: the other places, and the quotes below, write `N` or say that the partial example reports role findings, because the counts move when the example changes.

**The attest step.** Most fixes below add, change or remove a link, and the trace lock (see [Trace Lock (76x)](#trace-lock-76x)) has to follow before `spec-check` is clean. Until it does, `spec-check` shows E761 for a link that is new (the lock has no entry for it), E763 for a link whose target, or something above its target, was edited (editing a node makes suspect the links that point at it and those below it), and E762 for a link that was removed (the lock still has its entry). It is needed after a link was written by path or by hand (`json patch|insert|delete FILE`, or a file put into `spec/`: E761 for each new link, E762 for a removed one; run: a task criterion inserted by path gave two E761 until `specdev attest tc-request-new --yes`) and after an edit to a node that other nodes link to (E763 at each of them, whatever the form of the edit; run: `json patch --id fr-password-reset .priority` made 24 links suspect). The id forms (`json patch|insert|delete --id`, `json insert --step`) and `step create --from` write the lock entry of each link they add or remove themselves, and `attest` then says `attest: nothing to attest` (run: the same criterion inserted with `json insert --id` cleared E566 and left no E761). Where a Resolution below says "the attest step", it means this paragraph. So a fix that needs the step: run `specdev attest <node> --yes` for each node an E761 or E763 names, run `spec-check` again, and repeat while one of them shows (a node that links to another suspect node is refused with E764: attest the node it links to first, or run `specdev attest --step NN --yes`, which goes upward first; `--step` writes the links that are suspect, and said `attest: nothing to attest` for links that were only new, which need `specdev attest <node> --yes`); after a link was removed, run `specdev attest --prune`. A Resolution below says it **clears** a finding when, after the attest step, the finding was gone and `spec-check` showed no finding of another code or node than the run started with. Each fix that the Resolutions describe was run on a copy of the worked example, and each ended with that step; without it the runs showed E761, E762 or E763 in place of the finding.

**Removing a node.** The fixes below that remove a seed, a fixture or a job are one loop, whatever the node. The message says how many nodes link it and the command that lists them; this list says the rest, and the Resolutions of E742, E747, E748 and E749 refer to it.

1. List what links the node: `specdev trace <id> --down --depth 1`. The records of a fixture or a job (its binding, `ver-<id>`, and the evidence of its runs) are in the list; they belong to no step, and step 5 removes them.
2. Remove each of those links, or point it at another node, except those of the records. A required list that this would leave empty needs another entry first: `spec-check` names it (E520, or E774 for a record). A record that lists other nodes besides this one keeps naming it (E700) until its `verifies` is edited.
3. Delete the node. A fixture or a job is its entry in its file. A seed is its entry in `seeds[]`, its entry in `global_seed_order`, its id in each `step_requirements` list (and the step's key when its list is then empty: E520) and its document.
4. Run `spec-check`. It names what is left: E700 for a link that still points at the node (a record of the node is one: run, with a fixture `fix-spare`, its binding `ver-spare` and the evidence of a run: E700 on `ver-spare`), E520 or E774 for a list left empty. Fix what it names and run it again.
5. When it names nothing for the node, do the attest step above, and `specdev attest --prune` for the links that are gone (E762) and for the records whose every target is gone: run, it listed `extras/verification/evd-spare-dev.json` and `extras/verification/ver-spare.json`, removed both, and `spec-check` ended with the 24 errors of the unchanged example. `specdev attest --prune --dry-run` lists them first.

**Removing a node through a milestone.** A node that work already refined is removed by a milestone of its own, so that the history says why it went. The loop, run on a copy of the worked example for the edge case `ec-token-at-expiry-second`:

1. Add the removal fixture to step 08: a fixture (here `fix-ec-gone`) with `removes` naming the node and no `verifies` (`specdev json insert --step 08 .fixtures '<fixture>'`). A removal fixture is bound at stage `dev` (E330 for another).
2. Add a milestone in step 14 whose task has a removal criterion: a task criterion (here `tc-retire-ec`) with `removes` naming the same ids and `verified_by` listing the fixture, with its row in `plan.milestone_index` of step 16 (`json insert --step 14 .milestones '<milestone>'`, `json insert --step 16 .plan.milestone_index '<row>'`). While the node is still in the spec, `spec-check` gives E342 for the criterion and for the fixture. E341 appears when the two `removes` lists differ, or when the fixture removes an id that no criterion listing it removes: make the lists the same.
3. Delete the node: `specdev json delete --id ec-token-at-expiry-second`. E342 goes and the delete leaves E763 on the criterion; `specdev attest tc-retire-ec --yes` and `specdev attest --prune` clear it, and `spec-check` ended with one error fewer than the unchanged example (the E740 of the deleted node).
4. Close the milestone: `status: done` with `close.signed_off_by` in its row (`json patch --id <anchor id> .close '{"signed_off_by": "..."}'`, then `.status '"done"'`). A criterion of a closed milestone is history: its `verified_by` and `refines` are not resolved against the nodes that exist now (no E700 for a deleted fixture or node), and its `removes` is not checked (E342). The removal fixture may then be deleted: run, `json delete --id fix-ec-gone` before the close left E700 on the criterion's `verified_by`, and `spec-check` had none after the close.
5. E343 and E344 come from the release gate (`specdev release --tag`, `release prep`, `status`), never from `spec-check`: a closed milestone's criterion refines a node that was changed since (E343) or deleted (E344), and no closed milestone answers it. A removal criterion like the one above answers a deleted node, also when it names the node that contained it; a change milestone, whose criterion refines the node at its new content, answers a changed one.

A verifier that was the only one for a node gives that node's E743 back; the unchanged example already has that gap.

### E740 NODE_DANGLING

**Trigger**: A node of a requirement, delivery or context kind (for example a criterion, an API error, an NFR, a rule, a threat, an environment, a secret or a metric) is used by no other node, and none of the nodes it contains is used. A node is used when a node that is not out of scope links to it with one of the verbs the message lists, or when a node it contains is used (an FR is used when one of its criteria is). Reported by `spec-check` (check `no-dangling`). A node is not checked when its lifecycle is `not_applicable` or its scope is `later` or `out`. A child keeps its own `scope`: parking an FR does not park its criteria, which are still checked until they are parked too. Example, from the worked example: `E740 edge-case ec-token-at-expiry-second is not used by any node; a node of this kind is used by task-criterion refines (step 14): link it, or set scope later or out with a scope_reason`. The message lists at most five ways to use the kind and then says how many more there are (`... and 4 more`). It ends with the ways out that exist for the kind. `link it` is always there. `schedule it` is there only for a kind that a step 09 milestone's `schedules` is one of the ways to use: a criterion, an FR and an NFR in the worked example (`E740 criterion ac-password-reset-1 is not used by any node; a node of this kind is used by api-error derives_from (step 05), design-milestone schedules (step 09), edge-case mitigated_by (step 11), threat mitigated_by (step 11), task-criterion refines (step 14): link it, schedule it, or set scope later or out with a scope_reason`), and, by the use table of the check, an API, an invariant and a risk (not run). `set scope later or out with a scope_reason` is there only for a kind whose schema has a `scope` field. So the message of an environment, a secret, a rule, a threat, an edge case or an API error ends `link it, or set scope later or out with a scope_reason`: the `schedules` field refuses a secret, a rule, a threat, an edge case and an API error (E701), and accepts an environment but does not count that as a use. A charter metric has no `scope` field either, so its message ends after the ways to link it: `E740 metric metric-reset-completion-rate is not used by any node; a node of this kind is used by capability derives_from (step 01), nfr derives_from (step 07): link it`. While a spec file cannot be read (no JSON, or a top level that is no object), E740 is not reported: the user of a node may be in that file, and the E520 that names the file is the one finding until it is repaired.

**Resolution**: Owner `step:<the latest step whose nodes can use this kind>`: `step:07` for a metric (a capability or an NFR can use it), `step:12` for an environment or a secret (a job), `step:14` for a criterion or an edge case (a task criterion). A coverage gap: the step gate shows it under PENDING until that step is gated. Fix it one of three ways, the ones the message names for the kind, and finish with the attest step.

- **Link it** from a node that can use it (the message names the kinds and verbs). Run for each kind of the worked example: a metric, when an NFR lists it in `derives_from`; an environment, a secret or a rule, when a job lists it in `realises`; a criterion, an API error or an NFR, when an edge case lists it in `mitigated_by`; an FR, when another FR lists it in `depends_on` (the FR that holds the new link is edited, so the attest step attested it and the 13 nodes below it); an edge case or a threat, when a task criterion `refines` it and lists in `verified_by` a verifier that proves it through its mitigations (`fix-password-reset-expired-token`; a verifier that proves something else starts E745). For a kind the worked example does not have (a capability, an invariant, an API, a component, a connection, a third party, a risk, a constraint) the message lists the ways to use it; use one of them. These were not run.
- **Schedule it**, where the message says so: add the node to `schedules` of a step 09 milestone. Scheduling makes the node used, so its E740 goes, and it makes the milestone owe the node: a task criterion of the roadmap has to refine it, or a node it contains, and until one does the step-14 check reports E567 for it (owner `step:14`; its entry says how to clear it). Run for a criterion, an FR and an NFR, each added to `schedules` of `milestone-account-recovery` by path: the attest step (E761 of the new link; see "The attest step" above) attested that milestone, the E740 went and one E567 per node took its place (`E567 nfr nfr-latency-reset-email is scheduled by milestone-account-recovery but no task criterion refines it: ...`). The message does not say it for an environment, because scheduling `dev` left its E740 in place, and not for a metric, because that gave E701.
- **Park it**, where the message says so: set `scope` to `later` or `out` and give a `scope_reason` (without the reason the schema gives E520: `04_fr_list.json:functional_requirements/0/acceptance_criteria/0: 'scope_reason' is a required property`). Run for an environment, a secret, a criterion, an FR, an API error, an NFR, a rule, an edge case and a threat. Parking the criterion edits a node that links point at, so the attest step was needed (12 nodes below it); no other run needed it. Parking a criterion also cleared its E743, and parking the NFR cleared its E743 and the E744 it had caused. A child keeps its own scope: `scope: later` on `fr-password-reset-request` cleared the E740 of the FR and left the E740 and E743 of its two criteria, which went when the criteria were parked too. A charter metric has no `scope` field (the schema refuses it: `00_charter.json:success_metrics/1: Additional properties are not allowed ('scope' was unexpected)`), so only a link clears a metric: an NFR that lists it in `derives_from` cleared `metric-reset-completion-rate`.

**Promotable**: No (error only).

### E741 TERM_NOT_USED_BY_LABEL

**Trigger**: A glossary term whose current label no node uses. No node links to a term, so it is used when its label appears in the text of a node of steps 04 to 15 (a requirement, contract, invariant, task or other node that is not a record). The match ignores case, reads `-`, `_` and `/` as a space, needs whole words and allows `s` or `es` after the last word: with the label `recovery code`, `A Recovery-Code is single use.` and `Recovery codes expire.` match, `The recovery codex is long.` and `Recoverycode is one word.` do not. Only the current label matches. A term is not checked when its lifecycle is `not_applicable`. Reported by `spec-check` (check `term-use`). Example, after the label of `term-reset-token` was changed to `recovery code` and no text was changed: `E741 term 'term-reset-token' ('recovery code') is not used: no node of steps 04 to 15 mentions its label; use it in the text of a requirement, contract, invariant, task or other non-record node, or delete the term (`specdev json delete --id term-reset-token`)`. While a spec file cannot be read, E741 is not reported, for the same reason as E740.

**Resolution**: Owner `step:14`. Use the label in the text of a node of steps 04 to 15, or delete the term. Using the label edits a node, so the attest step follows (the run added the words to the `statement` of `fr-password-reset`, which cleared the E741 and left 24 links suspect for the attest step). `specdev json delete --id term-reset-token` cleared it with no attest step and no link left broken. A term that the canonical registry lists then leaves E210 (`canonical_refs_used_extra`) on the glossary file; `specdev canonical-autofix <spec_dir> --write --repo-root <toolkit> --spec-root <spec_dir>` clears it (the command takes the spec directory). `specdev node status term-reset-token not_applicable` is refused (E705): `not_applicable` is only for a closed milestone's step-14 nodes, and `deprecated` does not clear it. Not a coverage gap: `stale` does not count it.

**Promotable**: No (error only).

### E742 UNUSED_VERIFIER

**Trigger**: A verifier that nothing uses. A fixture is unused when no task criterion lists it in `verified_by`, even if it verifies something. A job is unused when no task criterion lists it and it realises and verifies nothing; a job that `verifies` a node is used even if no criterion lists it. A task criterion of a closed milestone counts: a fixture that only such a criterion lists is used. Reported by `spec-check` (check `verifier-rules`). The unchanged worked example has none. Examples, after a second fixture was added and no criterion listed it: `E742 fixture fix-password-reset-spare is not used: no task criterion lists it in verified_by; list it in a criterion's verified_by, or remove it and run specdev attest --prune`; for a job with an empty `realises`: `E742 job job-idle is not used: no task criterion lists it in verified_by, and it neither realises nor verifies a node; list it in a criterion's verified_by, or remove it and run specdev attest --prune`. A fixture or a job is also used when a verification record lists it in `verifies` or an evidence record names it in `about`; it is then not reported (run: a fixture `fix-spare` with a binding, `ver-spare`, gave no E742 on `spec-check`, `stale` or `coverage`; `fix-bare` next to it did). When a node still links the verifier (a threat or an edge case that lists a fixture in `mitigated_by`, a job that another job lists in `depends_on`), the message says how many nodes link it and the command that lists them: `E742 fixture fix-password-reset-spare is not used: no task criterion lists it in verified_by; list it in a criterion's verified_by, or remove it and the links to it (2 nodes: specdev trace fix-password-reset-spare --down --depth 1 lists them) and run specdev attest --prune`.

**Resolution**: Owner `step:14`. A coverage gap. Two ways. List the verifier in the `verified_by` of a task criterion that refines what it verifies; this adds a link, so the attest step follows (the run listed a spare fixture in `tc-confirm-expired-token` and attested three nodes: the new fixture, that criterion and `PWRESET_CONFIRM_EXPIRED_01`). Or remove it, by the loop of Removing a node above. Runs, clean each time: a fixture that nothing linked (E762 stayed until the prune), a job that nothing linked (it has no lock entry, and the prune reported `no orphan entries`), a fixture with a binding and a run (its `ver-` and `evd-` records: after the delete `spec-check` gave E700 on the record, and `specdev attest --prune` removed both files), a fixture that was the only entry of `mitigated_by` of an edge case (the edge case got `fix-password-reset-expired-token` first), and a job that another job listed in `depends_on`. A new job needs a canonical proposal of its own for each command it runs, with the `source_field` of its own step (E210 names the command and the field): a job that runs the command of `job-contract-tests` does not take that job's proposal over (the run: `job-idle` with `npm run test:contract` gave E210 on `jobs[1].steps[0].command` until a `canonical_proposals` entry with that `source_field` was added). Listing a fixture in one criterion and not in another can make the other fixture unused: after `verified_by` of `tc-confirm-expired-token` was changed from `fix-password-reset-expired-token` to `fix-password-reset-reused-token`, the first fixture got this error and the criterion got E745.

**Promotable**: No (error only).

### E743 MISSING_VERIFIER

**Trigger**: A node that a verifier should prove has none. The kinds a fixture's `verifies` may name are checked: an acceptance criterion, an API, an invariant and an NFR. An API error is not checked (it is proven with its API), and neither are a threat, an edge case or a rule. A node is not checked when its lifecycle is `not_applicable` or its scope is `later` or `out`: `scope: later` with a `scope_reason` on `ac-password-reset-2` cleared its E743. A fixture whose every binding is retired (the environment its stage names has `scope: out`) is out of play and verifies nothing: the nodes it alone verified get E743 (run: a spare fixture verifying `ac-password-reset-1` and bound, then `dev` set to `scope: out` with a `scope_reason`: the E743 of `ac-password-reset-1`, `ac-password-reset-3` and `api-password-reset-confirm` appeared). A node that a task criterion of a closed milestone lists in `removes` is not checked either (a milestone is closed when its row in `plan.milestone_index` of `16_impl_context.json` is `done`): with the milestone open the E743 stayed, with it closed it went, and the E740 of the node stayed in both cases. Reported by `spec-check` (check `verifier-rules`). Examples, from the worked example: `E743 criterion ac-password-reset-1 has no verifier: add a fixture at step 08 that verifies it and that a task criterion lists in verified_by`; `E743 nfr nfr-latency-reset-email has no verifier: add a fixture at step 08 that verifies it and that a task criterion lists in verified_by, or a job at step 12 that verifies it`.

**Resolution**: Owner `step:08`, the step that writes the fixtures. A coverage gap: the step gate shows it under PENDING until step 08 is gated (at `--step 07` the E743 findings of the worked example are in the PENDING count, `08: N`). Add a fixture whose `verifies` names the node, and list the fixture in `verified_by` of a task criterion, as the message says. A fixture alone clears the E743 and starts E742 for the new fixture (run: `fix-ac1`). With both, and the attest step (the fixture, `tc-confirm-expired-token` and `PWRESET_CONFIRM_EXPIRED_01`), the E743 of a criterion and of the NFR went and nothing else came. An NFR can be proven the other way, with a job whose `verifies` names it (step 12; a job's `realises` does not accept an NFR, E701); the job needs no criterion to list it, and the attest step attested the job. A new job also needs the canonical proposal of each command it runs (E210 names the command): that is the step 12 rule, not part of this advice.

**Promotable**: No (error only).

### E754 FIXTURE_ERROR_NOT_NAMED

**Trigger**: A fixture whose `expected.status` is an integer from 400 to 599 (the HTTP error range) names no API error in `expects`. Not read: a fixture whose `expected` is not an object, or whose `status` is below 400, above 599, a string, a boolean or a float (so the status number of another protocol, such as a gRPC status code or a WebSocket close code, is not recognised as an error: naming the error is then an authoring rule); a fixture that holds `removes` (it proves that a deleted node answers 404, and no API error exists for it); a fixture that is out of play (its lifecycle is `not_applicable`, or every binding of it is retired). Reported by `spec-check` (check `verifier-rules`). Example, from a copy of the worked example with `expects` removed from the first fixture: `E754 fixture fix-password-reset-expired-token expects status 410 but names no API error: add expects naming the API error (step 05) it expects, then run specdev attest fix-password-reset-expired-token --yes`.

**Resolution**: Owner `step:08`, the step that writes the fixtures. Add `expects` to the fixture, naming the API error (step 05) whose `protocol_status` is the one in `expected.status`, then the attest step (the fixture). `expects` is a list: one id as a rule, more when one response carries several errors; it is not a proof and not a use of the error. The finding went on the run (`expects` set to `err-password-reset-confirm-token-expired`).

**Promotable**: No (error only).

### E755 FIXTURE_STATUS_DIFFERS_FROM_ERROR

**Trigger**: A fixture names API errors in `expects` and gives an integer `expected.status`, and a named error has no `protocol_status` or a different one. One finding for each such error; the number is compared as it stands, whatever the protocol of the API. The finding is about the link (`target` is `expects->` the error). A target that no node has, or that is not an API error, is E700 or E701 and is not read here. Reported by `spec-check` (check `verifier-rules`). Example, from a copy of the worked example with `protocol_status` 409 on `err-password-reset-confirm-token-expired`: `E755 fixture fix-password-reset-expired-token expects status 410 but the API error err-password-reset-confirm-token-expired has protocol_status 409: make them equal: set protocol_status of err-password-reset-confirm-token-expired or fix expected.status of fix-password-reset-expired-token, then run specdev attest fix-password-reset-expired-token --yes`; with no `protocol_status` on the error the message says `has no protocol_status`.

**Resolution**: Owner `step:08`. Make the two numbers equal: set `protocol_status` on the API error (step 05; `specdev json patch --id <error> .protocol_status <n>`, which makes the links that point at the error suspect, so the attest step follows for the fixtures and invariants that name it) or correct `expected.status` of the fixture, then the attest step (the fixture). The finding went on the run after `specdev json patch --id err-password-reset-confirm-token-expired .protocol_status 410`.

**Promotable**: No (error only).

### E756 FIXTURE_ERROR_NOT_CONSTRAINED

**Trigger**: A fixture names API errors in `expects` and verifies an invariant that is in play, and the invariant lists none of them in `constrains` (with several errors named, one that the invariant constrains is enough; the message then reads `expects the API errors <ids>, none of which <invariant> constrains`). One finding for each such invariant; the finding is about the link (`target` is `verifies->` the invariant). Reported by `spec-check` (check `verifier-rules`). Example, from a copy of the worked example with the error removed from `constrains` of `inv-reset-token-single-use`: `E756 fixture fix-password-reset-reused-token verifies invariant inv-reset-token-single-use but expects the API error err-password-reset-confirm-token-expired, which inv-reset-token-single-use does not constrain: add err-password-reset-confirm-token-expired to constrains of inv-reset-token-single-use (then run specdev attest inv-reset-token-single-use --yes), or expect an error it constrains (then run specdev attest fix-password-reset-reused-token --yes)`.

**Resolution**: Owner `step:08`. Either add the error to `constrains` of the invariant (step 06; an invariant that constrains an error uses it, so the E740 of the error goes if nothing else is missing), or expect an error that the invariant does constrain, then the attest step (the invariant, or the fixture). A fixture that expects several errors needs one of them in `constrains` of each invariant it verifies. The finding went on the run after the error was added to `constrains`.

**Promotable**: No (error only).

### E744 CROSS_CUTTING_NOT_REFINED

**Trigger**: An invariant or an NFR that constrains something applies to a task, and no criterion of the task refines it. The invariant or NFR applies to a task when the task refines something that leads to the same capability or component that the invariant or NFR constrains. The tasks of a closed milestone are not checked: with the milestone of the worked example marked done, `cross-cutting` passes. Reported by `spec-check` (check `cross-cutting`). Example, from the worked example: `E744 task task-implement-password-reset-confirm falls under nfr-latency-reset-email through cap-account-recovery but no criterion of the task refines it; add a task criterion that refines nfr-latency-reset-email and lists in verified_by a verifier that verifies it`.

**Resolution**: Owner `step:14`. Add a criterion to the task whose `refines` names the invariant or NFR, and list in its `verified_by` a verifier that verifies the same node (a fixture or a job whose `verifies` names it), then the attest step (the criterion and the verifier). A criterion that refined `nfr-latency-reset-email` with a new fixture or a new job that verifies the NFR cleared E744, the E740 of the NFR and its E743, and nothing came. The criterion alone cleared E744 and started E745 (`(none listed)`).

**Promotable**: No (error only).

### E745 VERIFIER_DOES_NOT_VERIFY_REFINED

**Trigger**: A criterion of a task refines a node, and no verifier in its `verified_by` proves that node. A verifier proves it when its `verifies` names the node, a node that contains it or a node it contains; when it is a job that `realises` the node; or when it is the rule that is the refined node (a rule listed in its own criterion). A threat or an edge case is proven through its mitigations: a verifier proves it when it is one of the nodes in its `mitigated_by` (a fixture the threat names) or proves one of them (a fixture that verifies a mitigating invariant). A criterion that lists no verifier gets the finding too, with `(none listed)` in the place of the verifiers. The criteria of a closed milestone are not checked: with the milestone of the worked example marked done, `refinement` passes. Reported by `spec-check` (check `refinement`). Example, after `verified_by` of `tc-confirm-expired-token` (which refines `ac-password-reset-3`) was changed to `fix-password-reset-reused-token`: `E745 task criterion tc-confirm-expired-token refines ac-password-reset-3 but none of its verifiers (fix-password-reset-reused-token) verifies ac-password-reset-3, a node that contains it or a node it contains (for a threat or an edge case: one of its mitigations or a verifier of one); add a verifier that does`. For a criterion that refined `threat-reset-token-replay` and listed a fixture that verifies only `ac-password-reset-request-1`, the same message names the threat and that fixture. The unchanged worked example has none. An obligation of an extension (step 13) is proven by the verifiers it names in its own `verified_by`, so the criterion must list one of them: `E745 task criterion tc-reset-token-table refines tbl-reset-token but none of its verifiers (fix-password-reset-expired-token) is named in verified_by of tbl-reset-token; list in verified_by of tc-reset-token-table a verifier that tbl-reset-token names (fix-password-reset-reused-token), or add a verifier of tc-reset-token-table to verified_by of tbl-reset-token` When the obligation names no fixture or job the first way out is left out (`... is named in verified_by of <o>; add a verifier of <c> to verified_by of <o>`), and nodes it names in `verified_by` that are no verifiers are not listed. When the kind declares no `verified_by` link: `E745 task criterion tc-reset-token-table refines tbl-reset-token but no verifier can prove a table: the kind declares no verified_by link; declare a verified_by link to a fixture or a job on the kind table in extensions/ext_01_database.schema.json, then name a verifier of tc-reset-token-table in verified_by of tbl-reset-token`.

**Resolution**: Owner `step:14`. List a verifier that proves the refined node in `verified_by`, or change what the criterion refines; then the attest step. Runs: adding `fix-password-reset-expired-token` to `verified_by` of `tc-confirm-expired-token` cleared it (and the E742 that the change had left on that fixture); for a criterion that refined `threat-reset-token-replay` and listed a fixture that verifies something else, adding the fixture `fix-password-reset-expired-token`, which the threat names in `mitigated_by`, cleared it, and so did listing a fixture that verifies the mitigating invariant `inv-reset-token-single-use`; a criterion with no verifier was cleared by a new fixture that verifies the node it refines, listed in `verified_by`. For an obligation of an extension, on a copy of the extension example: `specdev json patch --id tc-reset-token-table .verified_by '["fix-password-reset-reused-token"]'` cleared it. Not a coverage gap.

**Promotable**: No (error only).

### E746 SCAFFOLD_PATH_NOT_TRACKED

**Trigger**: A scaffold row (step 15) names a file that git does not track, for an API that is built. An API is built when a task criterion of a closed milestone refines it and the link is attested at the content the API has now (the run added a criterion that refines `api-password-reset-confirm`, attested it, and set the row of the milestone in `plan.milestone_index` of `16_impl_context.json` to `done`, with `close.signed_off_by`). A criterion that was not attested gave E761 and no E746; an API edited after the attest was not built, so it gave no E746. `spec-check` checks a row only once an API it realises is built (a row of two APIs is checked when either is built; a row of an API that is not built is not); with no API built, as on the unchanged worked example, it reports nothing. A file that exists but was never added to git is not tracked; one that is added to the index is. A row whose path lies under a submodule that is not checked out cannot be judged: `spec-check` writes a note on stderr (`note: scaffold row scaffold-password-reset-confirm path theme/routes/confirm.ts is under submodule theme, which is not checked out: not checked`) and checks the other rows. Outside a git repository the check is skipped and the summary says why: `[SKIP] scaffold-paths (git ls-files failed: fatal: not a git repository (or any of the parent directories): .git)`. It is skipped too when every row to check lies under a submodule that is not checked out, as in a clone that has not run `git submodule update`: `[SKIP] scaffold-paths (every scaffold row to check is under a submodule that is not checked out (theme))`; `--json` gives the same text as the `reason`. Reported by `spec-check` (check `scaffold-paths`). Example, after a done milestone made `api-password-reset-confirm` built: `E746 scaffold row scaffold-password-reset-confirm names src/routes/password-resets/confirm.ts, which is not a tracked file (merge mode); add and commit the file, or correct the row's path`. The words `merge mode` name the mode in which `spec-check` runs this check: it reads only the rows of built APIs. The mode `close`, which reads every row, is run by the close gate (`specdev milestone close`, `close --check` and `status --milestone`): `E746 scaffold row scaffold-password-reset-confirm names src/routes/password-resets/confirm.ts, which is not a tracked file (close mode); add and commit the file, or correct the row's path`. Committing the file cleared it (run). The mode `release`, which reads every row as `close` does, is run by the release gate: `specdev release --tag` refuses a tag for it, `release prep` lists it and `status` shows it: `E746 scaffold row scaffold-password-reset-confirm names src/routes/password-resets/confirm.ts, which is not a tracked file (release mode); add and commit the file, or correct the row's path` (printed by `specdev status` on the worked example).

**Resolution**: Owner `step:15`. Add the file to git, or correct the `path` of the row. Both were run: creating the file and `git add` cleared it (the check reads the index, so `git add` is enough for `spec-check` although the message says commit), and so did setting the `path` to a tracked file. No attest step was needed.

**Promotable**: No (error only).

### E747 SEED_NOT_ROUTED

**Trigger**: A seed in `seeds[]` of the seed manifest that no `step_requirements` entry names. The finding points at the manifest. A seed that no entry routes gets this finding only, even when a node links it: E749 is for a seed that is routed somewhere, but not to the step of the node that links it. Reported by `spec-check` (check `seed-routes`). Example, after `seed-extra` was added to `seeds[]` with no route: `E747 seed seed-extra is listed in the seed manifest but no step_requirements entry routes it to a step; route it to the step that distils it and list it in derives_from of a node of that step, or remove the seed (its seeds[] entry and its document)`. When a node already links the seed the message names the step: `... route it to step 02 (where a node lists it in derives_from), or remove the seed (its seeds[] entry and its document) and the links to it (1 node: specdev trace seed-extra --down --depth 1 lists it), then run specdev attest --prune` (`steps 00, 02` for several). The count is the nodes that link the seed in any step, nodes parked with a `scope` too, as that command lists them. A seed that has an entry in `global_seed_order` has it named in the brackets of the seed (`its seeds[] entry, its global_seed_order entry and its document`).

**Resolution**: Owner `step:00`. Two cases, as the message says. No node links the seed: route it to the step that distils it (add it to `step_requirements`) and list it in `derives_from` of a node of that step, then the attest step (the run routed `seed-extra` to `02` and listed it in `tp-argon2`; routing alone gave E748). Or remove the seed: its entry in `seeds[]` and its document (removing the entry alone leaves the document on disk, which seed-lint does not report). A node links the seed: route it to the step of that node (the run routed to `02`: clean, no attest step). Or remove the seed, its document and the links to it (see Removing a node above). Runs, clean each time: a seed that no node links; a node of step 02 that links it (`tp-argon2`, with another entry); `tp-argon2` with the seed as its only entry (it got `seed-accounts` first; without that E520); and the unchanged example with no route for `seed-accounts`, which 11 nodes of steps 00 and 02 list: the loop removed the 11 links, `spec-check` named the 7 lists left empty (E520), a second seed (in `seeds[]`, `global_seed_order`, routed to steps 00 and 02, with its document) went into each, then the seed went from `seeds[]`, `global_seed_order` and the disk, then the attest step and the prune.

**Promotable**: No (error only).

### E748 SEED_ROUTE_UNUSED

**Trigger**: The manifest routes a seed to a step, and no node of that step links the seed with `derives_from`. Every step from 00 to 15 has a node kind that can link a seed; step 13 has one when an extension schema of the host lists `seed` in the `kinds` of a `derives_from`. For step 13 with no such kind, and for a trinity key, the message says that no node there can link a seed. Reported by `spec-check` (check `seed-routes`); the finding points at the step's key in `step_requirements`. Examples: a route of `seed-accounts` to step `02a` where no node links it: `E748 the seed manifest routes seed-accounts to step 02a but no in-scope node of step 02a lists seed-accounts in derives_from; distil the seed in that step (an in-scope node of step 02a lists seed-accounts in derives_from), or remove the route`; a route to step `06`, the same message with `06` (run on the worked example; it went when `inv-reset-token-single-use` listed the seed: `specdev json insert --id inv-reset-token-single-use .derives_from '"seed-accounts"'`); a route to step `13`: `E748 the seed manifest routes seed-accounts to step 13 but no node kind of step 13 can link a seed; move the route to the step that distils the seed and list seed-accounts in derives_from of a node there, or remove the route`; a route to step `16`: `E748 the seed manifest routes seed-accounts to step 16 but the trinity key 16 cannot be used: no node of the trinity steps links a seed; move the route to the step that distils the seed and list seed-accounts in derives_from of a node there, or remove the route`. These seeds had other routes. When the route is the only route of the seed, the end of the message is `or remove the seed from the manifest (its seeds[] entry, this route and its document)`: removing the route alone would leave the seed with no route, which is E747. When nodes still link the seed, it counts them as E747 does: `... (its seeds[] entry, this route and its document) and the links to it (1 node: specdev trace seed-extra --down --depth 1 lists it), then run specdev attest --prune`.

**Resolution**: Owner `step:<the step of the route>`. Three ways, by the message. In a step whose nodes can link a seed: use the seed in an in-scope node of that step (add its id to the node's `derives_from`, then the attest step; a node with `scope: later` or `out`, or a `not_applicable` node, does not count, and the edit makes the links below that node suspect as any edit of it does; this cleared a route of `seed-extra` to step `02`, with `tp-argon2`). If the seed has other routes, remove it from the step's list in `step_requirements`, and the step's key when the list is then empty (E520 otherwise; run for routes to `02`, `02a`, `13` and `16`: clean, no attest step). If it is the seed's only route, removing the route alone gives E747: remove the seed with it (see Removing a node above): its `seeds[]` entry, the route, its document and every link to it. Runs, clean each time: nothing links the seed (routes to `02a`, `13` and `16`); `tp-argon2` of step 02 links it (the link removed with the seed; without that E700); `tp-argon2` holds it as its only entry (it got `seed-accounts` first; without that E520). In step `13` when no extension kind lists `seed`, or in a trinity key (`16`), no node can link a seed, so move the route to the step that distils the seed and list the seed in `derives_from` of a node there (run: the route moved to `02` and `tp-argon2` listed the seed, then the attest step), or remove the route or the seed as above. Where `derives_from` is required and also names upstream nodes (a capability, component, connection, CI gate, secret, FR, API, API error, rule), the seed is listed beside the upstream node, never alone (E701); an NFR, a threat and the kinds whose `derives_from` holds seeds only (term, invariant, fixture, design milestone, edge case, job, roadmap milestone, scaffold row) may hold it alone. The runs listed it beside the capability in an FR of step 04 and alone in an invariant of step 06, and did not use a node of step `00` or `02a`.

**Promotable**: No (error only).

### E749 SEED_LINK_NOT_ROUTED

**Trigger**: A node links a seed with `derives_from`, and the manifest does not route that seed to the node's step. Reported by `spec-check` (check `seed-routes`). Example, after the route of `seed-accounts` to step `02` was removed: `E749 tp-argon2 derives from seed seed-accounts, which the seed manifest does not route to step 02; add seed-accounts to step_requirements["02"], or remove the link and run specdev attest --prune (a required derives_from that would be left empty needs another entry)`. One finding for each link: a node that links two seeds the manifest does not route to its step gets two. A seed that no entry routes at all is E747 only.

**Resolution**: Owner `step:<the step of the node that holds the link>`. Add the seed to `step_requirements` for that step (this cleared both findings, with no attest step), or remove the link, then the attest step and `specdev attest --prune` (see Removing a node above: a `derives_from` that the removal would leave empty is E520, `02_system_sketch.json:third_parties/0/derives_from: [] should be non-empty`, so the node needs another entry first). Runs: the seed replaced with `con-staged-delivery` in `tp-argon2` and the prune: clean; a second seed, routed to step 02, listed in `tp-argon2` and `tp-mailrelay` before their links to `seed-accounts` were removed: clean.

**Promotable**: No (error only).

### E752 NODE_ID_IN_PROSE

**Trigger**: The text of a node names the id of another node, an old id of a renamed node, or a seed id. A node's own id in its own text is not reported (there is no link to write). A mention in text is not a link: the graph never sees it, so the trace lock, the suspect check and the use rules miss the relation it states. The check reads the string fields of every node whose lifecycle is not `not_applicable`: a node parked with `scope: later` or `out` is read too (a criterion with `scope: later` that mentioned `cap-account-recovery` gave the finding), and a node that is `not_applicable` is not. The nodes of a frozen plan (the plan of a milestone whose anchor row is `done`) are not read either: a frozen plan is history and is never edited, so its text cannot be reworded. It does not read the id and link fields, or a field whose schema fixes the value: an enum, a constant, a format, or a pattern that rejects ordinary sentences (an id written in the `domain` of a glossary term, which has the pattern `^[a-z]+(?:-[a-z]+)*$`, gave no finding; one written in the `target_date` of a milestone, which has the format `date`, gave E520 and no E752). A field whose schema is a choice between forms (`anyOf` or `oneOf`, such as a node id in either kebab-case or SCREAMING_SNAKE_CASE) counts as fixed only when every form is; a verification record's `proves` is such a field (both forms are id patterns that no ordinary sentence satisfies), so its ids give no finding (run: `verify bind fix-password-reset-expired-token ... --proves ac-password-reset-3` on the example, then `spec-check`: no E752). A pattern that some ordinary sentence satisfies fixes nothing, such as one that only asks for a non-space character, for two words, for lower-case letters and spaces, or for a capital first letter (the check tries a lower-case pair of words and a capitalised sentence with a comma and a full stop; no pattern of the schemas of the toolkit is of that kind, so this was not run on a spec): an id in the `description` of a task, in the `definition` of a glossary term or in the `statement` of an FR gave the finding. It matches whole ids that contain a `-`; a single-word id such as `dev` is an ordinary word and is not matched, and a token that looks like an id but names nothing is not reported. Reported by `spec-check` (check `prose-ids`). Example, after the `statement` of `fr-password-reset` was given the sentence `The system shall serve cap-account-recovery, as agreed.`: `E752 fr fr-password-reset mentions the id cap-account-recovery in its text at statement: a prose mention is not a link and the resolver never sees it; turn a mention that states a relation into the link, or reword it`. A retired name is reported with it (`mentions the id fr-password-reset-request (a retired name of fr-pw-request)`). On a spec of the 1.1.1 shape that has not been migrated, the old link fields (`trace`, `targets`) are such text and give E752.

**Resolution**: Owner `step:<the step of the node that holds the text>`. Two ways. Reword the text so that it holds no id (replacing the id with plain words cleared it; the node is edited, so the attest step follows). Or, if the mention states a relation, write the relation as a link and take the id out of the text: adding the link alone left the finding, as the message says, and the link with the id still in the text kept E752; the id removed and the link added (`depends_on` on `fr-password-reset`) cleared it and also the E740 of the node it named, after the attest step.

**Promotable**: No (error only).

## Trace Lock (76x)

The trace lock is `spec/extras/trace.lock.json`: one entry per link, holding the content hash and the chain stamp of the target as the holder last accepted them. Its format is `schema/extras/trace_lock.schema.json`. A link whose target now has another chain stamp is a suspect link. The messages below are copied from runs on a copy of the worked example (`tests/fixtures/graph_example`); the host path is left out of one of them.

### E760 TRACE_LOCK_MALFORMED

**Trigger**: The trace lock cannot be read. The file is not valid JSON, is not an object of the lock format (a missing or unknown key, a `version` other than 1, a hash that is not `sha256:` and 64 lower-case hex digits, a `baseline` that is not `true`), names the same (source, field, target) triple twice, or holds git merge conflict markers (`<<<<<<<`). The marker case is checked before the JSON is parsed, and the message names the repair. Reported, in runs on a worked-example copy whose lock held `{"version": 2}`, by `spec-check` (check `trace-lock`), `validate-all`, `stale`, `coverage`, `attest` (a preview, `--yes` and `--prune`), `step ready`, `json patch --id` and `node rename` (the commands that read the lock before they write refuse with exit 1 and write nothing); `node status`, `node <id>` and `trace <id>` were run on the same copy and printed their answer, exit 0. `specdev lock merge` reports it for an input version that is not a valid lock. Examples: `specdev lock merge bad.json bad.json bad.json bad.json` on a lock cut off after 14 bytes: `E760 trace lock bad.json: not valid JSON (Unterminated string starting at: line 1 column 13 (char 12))`; a file that holds `{"version": 2}`: `E760 trace lock spec/extras/trace.lock.json: $schema must be vc:extras:trace-lock`; a lock path that is a folder: `E760 trace lock spec/extras/trace.lock.json: cannot be read (Is a directory)`; conflict markers: `E760 trace lock spec/extras/trace.lock.json: holds git merge conflict markers (<<<<<<<). Repair, from the folder that holds the spec folder, with three commands in this order: `specdev lock install-driver --driver-command "<path to specdev> lock merge" --spec-root spec` (routes the lock to the merge driver and sets the driver; safe to run again), `git checkout -m -- spec/extras/trace.lock.json` (merges again with the driver and writes the merged file, but git still lists the path as unmerged), `git add spec/extras/trace.lock.json``. The lock is named from the folder that holds the spec folder, where the three commands run, never by its absolute path.

**Resolution**: Owner `merge-check`, no node id. For conflict markers, run the three commands the message prints, in that order: `specdev lock install-driver --driver-command '<path to specdev> lock merge'` (it sets the driver and adds the `merge=specdev-trace-lock` line to `.git/info/attributes`), `git checkout -m -- spec/extras/trace.lock.json` (it re-runs the driver and writes the merged file, but git still lists the path as unmerged), then `git add spec/extras/trace.lock.json`. For any other cause, restore the file from git or fix the entry the message names.

**Promotable**: No (error only).

### E761 LINK_LOCK_ENTRY_MISSING

**Trigger**: A link that the resolver accepts has no entry in the trace lock. Reported by `spec-check` (check `graph`) and by `validate-all`, once per link, in the same resolver run as E700-E703; `stale` does not list it. Links of a record and `replaces` links need no entry. Links of historical nodes (a milestone whose anchor row is `done`) still need one. The close gate (`specdev milestone close`) reports it too, owner `close-gate`, for a link of a node on the milestone's chain: a plan item added by `json insert` of the file form and never attested has no entry, and once the milestone is closed `attest` refuses the link (E765), so the close waits for the entry: with a second item `PWRESET_CONFIRM_EXPIRED_02` added to the plan file by hand, `specdev milestone close ms-account-recovery --check` printed `E761 PWRESET_CONFIRM_EXPIRED_02, field realises, target 'tc-confirm-expired-token': the trace lock has no entry for this link; once the target is checked, `specdev attest PWRESET_CONFIRM_EXPIRED_02` shows what would be written, `specdev attest PWRESET_CONFIRM_EXPIRED_02 --yes` writes it`. Example (a hand edit through `specdev json patch <file> <path> <value>` added the link): `E761 api-password-reset-confirm, field derives_from, target 'fr-password-reset-request': the trace lock has no entry for this link; once the target is checked, `specdev attest api-password-reset-confirm` shows what would be written, `specdev attest api-password-reset-confirm --yes` writes it`.

**Resolution**: Owner `step:<holder step>`. Check the target, then run `specdev attest <holder id> --yes`; for a link with no entry it creates the entry. A link written through `specdev json patch|insert|delete --id`, `specdev json insert --step` or `specdev step create` gets its entry at once; `specdev node rename` re-keys the entries it touches. The path form of `specdev json` (`json patch <file> <path> <value>`) writes no entry, which is what the example shows. At the close gate the resolution is the same, before the close: `specdev attest <plan item id> --yes`. A link added by hand to a node of a milestone that is already closed cannot be attested (E765): take the edit back. Run: a seed listed by hand in `derives_from` of a closed roadmap milestone gave E761, and `specdev attest ms-account-recovery --yes` gave E765.

**Promotable**: No (error only).

### E762 LOCK_ENTRY_ORPHAN

**Trigger**: A trace lock entry names a holder, field and target that no node declares any more (the link was removed or the holder was deleted). While a spec file cannot be read, an entry whose holder is in no node read is not E762: the holder may be in that file, whose E520 is the finding (and `attest --prune` refuses until it is repaired). Reported by `spec-check` (check `trace-lock`). Example, after the `constrains` list of an invariant was shortened by a hand edit: `E762 trace lock entry (inv-reset-token-single-use, field constrains, target 'identity-service') has no link any more; remove it with `specdev attest --prune``. The same finding follows a merge in which one branch renamed a holder (`specdev node rename api-password-reset-confirm api-pw-confirm`) and the other branch attested one of the holder's links (`specdev attest --step 05 --yes`): after the merge the lock holds the entry the other branch wrote under the old holder id, `stale` lists the link under the new id as suspect, and `spec-check` reports the entry under the old id as E762 with the line above. Pruning removes that entry, and with it the attestation: run `specdev attest api-pw-confirm --yes` again.

**Resolution**: Owner `merge-check`. Remove the entry with `specdev attest --prune` (it writes at once; `--dry-run` lists what it would remove).

**Promotable**: No (error only).

### E763 SUSPECT_LINK

**Trigger**: The target of a link has changed since the holder accepted it: the chain stamp stored in the lock differs from the one the target has now. The message gives the cause (the target itself was edited, or something above it changed) and up to three nearest changed nodes above it. Reported by `spec-check` (check `trace-lock`) and by `validate-all` for links held by nodes that are not historical and not `not_applicable`. When the seed documents are not under the folder that holds the spec folder (spec at `h/sub/spec`, seeds at `h/docs/seed`), `spec-check` and `validate-all` run from `h` with no `--git-root` report the links to a seed as suspect (64 E763 on the worked example in that layout) and print one line on stderr that names the folder searched: `note: seed documents not found under <h>/sub: docs/seed/seed_accounts.md (seed-accounts); their links count as suspect; if the repository root is another folder pass --git-root`; with `--git-root .` they print neither. Example, after the text of a criterion was edited: `E763 api-password-reset-confirm, field derives_from, target 'fr-password-reset': suspect link, the target itself was edited; changed above: ac-password-reset-3. Review the change, then edit api-password-reset-confirm or accept it: `specdev attest api-password-reset-confirm` shows what would be written, `specdev attest api-password-reset-confirm --yes` writes it`. While a spec file cannot be read, no link is E763: the nodes of that file are missing from the chains above the targets, and the E520 that names the file is the one finding until it is repaired (`stale` still lists the links).

**Resolution**: Owner `merge-check`. `specdev stale` lists the suspect links by step, and `specdev stale --diff` shows the change; `step ready` reports a step with suspect links above it as not ready. Read the change, then edit the holder or run `specdev attest <holder id> --yes`. Replay works upward first: `specdev attest --step NN --yes` does it for a step.

**Promotable**: No (error only).

### E764 ATTEST_REFUSED_TARGET_SUSPECT

**Trigger**: `specdev attest` refused a node because one of its own targets is itself a suspect node: a node that holds a suspect link. The message names the node and the links that block it. With `--step`, the blocked nodes are named in one E764. The exit code is 1. Example: `E764 attest refused: 'inv-reset-token-single-use' links to suspect nodes (constrains -> api-password-reset-confirm); attest those nodes first`.

**Resolution**: Command refusal: no owner, no node id. Attest the blocking node first (`specdev attest <blocking id> --yes`), then this one; `specdev attest --step NN --yes` does this upward first for a whole step.

**Promotable**: No (error only).

### E765 ATTEST_REFUSED_HISTORICAL

**Trigger**: `specdev attest` refused a node of a closed milestone (a historical node). Its lock entries stay as they were. Example: `E765 'tc-confirm-expired-token' is historical (it belongs to a closed milestone), so its links are not re-attested; its lock entries stay as they were`.

**Resolution**: Command refusal: no owner, no node id. Links of a closed milestone are not re-attested.

**Promotable**: No (error only).

### E767 WRITE_REFUSED

**Trigger**: A command that writes a spec file or the lock refused the write. Raised by `specdev json patch|insert|delete --id <node-id>`, `specdev node rename`, `specdev json insert --step NN` and `specdev step create NN --from DRAFT`, and by `specdev verify bind`, `specdev verify run`, `specdev plan record` and `specdev verify attest` (the last two when git names no author: `E767 git cannot name an author for the record (Author identity unknown ...); set `git config user.name` and `git config user.email`, then run the command again`). The reasons include: the node is a seed; the field path names the node's id; the edit adds a schema violation; the edit would leave a link that does not resolve (for example E700) or an alias collision (E771); the node is a step-14 node (the roadmap milestone, a task or a task criterion) of a closed milestone and no migration is in progress (also for `node rename` of such a node); the field path is `.lifecycle` (the lifecycle is set only with `specdev node status <id> <value>`); for `insert --id`, a field the node does not have when its schema does not declare that field as an array (a field it does declare as an array is created with the one item; the words give `json patch --id` when the schema accepts the field, and quote the schema's refusal and say where the field is declared when it does not), or a field the node has that holds a string, an object, a number or a boolean instead of an array (a field that already holds an array takes the insert); for `insert --step`, a path that is not a node collection of the step, or one that is a map keyed by id; for `step create`, a step that already has its file, a step that has no file of its own (16b and 16c are parts of the plan file of 16a), a batch name that is missing (16a) or given for a step that is not 16a, a draft for a milestone that already has a plan file, a draft that cannot be read, or a draft whose `$schema` is not the step's own; for `step create 13 <extension-id>` (the data file of an extension), a manifest or an entry that is missing, a schema file that is missing or not accepted, a data file that exists, or a draft that names another `$schema`, is not valid against the schema file or holds a link that does not resolve (the texts end this paragraph). An unknown id or step is E706, a payload that stores a computed field is E768. Nothing is written. Examples: `E767 .fr_id is the id of 'fr-password-reset'; an id is changed with `specdev node rename``; `E767 'seed-accounts' is a seed; a seed is edited as a file, not by id`; `E767 'tc-confirm-expired-token' is a step-14 node (task-criterion) of milestone ms-account-recovery, which is closed, so `json patch --id` does not change it: a closed milestone's step-14 nodes take `specdev node status tc-confirm-expired-token not_applicable` and the edits of a migration, which are recorded on the milestone's close; to change the work, add a new task or milestone` (`json patch --id tc-confirm-expired-token .text <text>` on a copy whose anchor row of `ms-account-recovery` was set to `done`; `--dry-run` is refused the same way, and `node status ... not_applicable` is the path that stays open; `specdev node rename tc-confirm-expired-token tc-confirm-expired-token-renamed` printed the same message with `` `node rename` `` in place of `` `json patch --id` ``, dry run included). While the stamp `spec/specdev_version` says `migration_status: in_progress` the same command, `node rename` included, is allowed (`patched tc-confirm-expired-token (14_roadmap.json .milestones[0].tasks[0].acceptance_criteria[0])`) and the first edit of that milestone adds one record to its `close.migrations`, `{"hash_after": "sha256:...", "note": "step-14 nodes edited by the migration"}`; a second edit in the same migration adds none. A node of an open milestone, and a node of any other step, is written as usual; `specdev json patch --id fr-password-reset .lifecycle '"not_applicable"'` (and `json insert --id`) printed `E767 .lifecycle is the lifecycle of 'fr-password-reset': the lifecycle is set with `specdev node status <id> <value>`, which checks the value`; the protection of a closed milestone's step-14 nodes is only on the id-keyed commands: the file form `specdev json patch|insert|delete <file> <jq-path>` is the same as editing the file by hand and is not guarded; `E767 step 07 already has a spec file (07_nfrs.json); edit it with `specdev json patch|insert|delete --id``; `E767 .environments is a map keyed by id, and `specdev json insert --step` does not add to a map` (`json insert --step 02a .environments '{...}'`); `E767 step 02a has no node collection .nope; its collections: .ambiguities (ambiguity-item), .ci_gates (gate), .environments (environment, map: not added by this command), .secrets (secret)` (`json insert --step 02a .nope '{}'`); `E767 'fr-password-reset' has no .nope and the schema of the file does not declare .nope, so it cannot be added: `json patch` is refused the same way (Additional properties are not allowed ('nope' was unexpected)); the schema of this file is the toolkit's: `specdev json schema <file> <path>` lists the fields it declares there` (`json insert --id fr-password-reset .nope '"x"'`; on a data file of an extension the end reads `declare it in extensions/ext_01_database.schema.json (the schema file of this extension, in the spec folder) first, then insert again`, and `json insert` by path prints them with the paths of the file: `Error: <path> is not in <file> and the schema of the file does not declare <path>, ...`, the schema's refusal included); `E767 .statement of 'fr-password-reset' is a string, not an array, so nothing can be inserted into it; set it with `specdev json patch --id fr-password-reset .statement <value>`` (`json insert --id fr-password-reset .statement '"x"'`); `E767 .interface_ref of 'api-password-reset-confirm' is an object, not an array, so nothing can be inserted into it; set it with `specdev json patch --id api-password-reset-confirm .interface_ref <value>`` (`json insert --id api-password-reset-confirm .interface_ref '"x"'`); for `step create 16 --from <draft>` (it creates the anchor `16_impl_context.json` when it is missing) and `step create 16a <batch> --from <draft>` (it creates `impl_context/ms_<batch>_plan.json` and the lock entries of the links of its items): `E767 step 16 already has a spec file (16_impl_context.json); edit it with `specdev json patch|insert|delete --id``, `E767 step 16b has no spec file of its own: it is a part of the plan file of step 16a; its content is written by `specdev plan record`` (for 16c: `... its content is written by `specdev review record``), `E767 step 16a is one plan file per batch; name the batch: step create 16a <batch> --from <draft>`, `E767 step 04 is one file (04_fr_list.json) and takes no batch; leave 'foo' out`, `E767 'bad batch!' is not a batch name the file pattern impl_context/ms_*_plan.json matches; use letters, digits, '_' and '-'`, `E767 the plan file impl_context/ms_account_recovery_plan.json already exists; edit it with `specdev json patch|insert|delete --id`, or name another batch`, and for a second plan of one milestone `E767 milestone ms-account-recovery already has the plan file impl_context/ms_account_recovery_plan.json; a milestone has one plan file. To change that plan, edit it: `specdev json patch --id <item-id> '.description' '"new text"'` (or `json insert`, `json delete`). If the draft is for another milestone, set its `milestone` key to that milestone's id and run `specdev step create 16a second --from <draft>` again` (followed: with the draft's `milestone` set to another milestone, the command printed `created plan-ms-account-lockout` and wrote the lock entry of its link; step 13a no longer exists, so `step create 13a` is E706); for `verify bind`, a verifier that is not a fixture, a job or a rule, is `not_applicable`, or is a manual fixture, a fixture or job whose nodes need different stages when `--proves` is not given, and an `--id` that is not `ver-` and a kebab-case name or that another node has: `E767 fixture 'fix-manual-look' is manual and is not run, so it takes no binding; a person attests it with `specdev verify attest fix-manual-look``, `E767 'nfr-latency-reset-email' is of kind nfr; a binding verifies a fixture, a job or a rule`, `E767 'fix-mixed' proves nodes of different stages (dev: ac-password-reset-3; staging: nfr-latency-reset-email); one binding per stage: run `verify bind` again with `--proves ...``, `E767 'Bad_Id' is not a binding id: ver- followed by a kebab-case name`, `E767 'fix-mixed' is not_applicable and takes no binding; set it active first or bind another verifier`; for `verify run`, a binding named above the stage of the run: `E767 binding 'ver-reset-email-delivery-time' is a staging binding and this run is at dev; run with --stage staging` (with `--stage staging` the run printed `PASS ver-reset-email-delivery-time at staging`). `verify run` names an id that is not a binding with E706: `E706 'fix-mixed' is of kind fixture, not a binding (a verification record)`. `specdev third-party check --installed ... --env '!!'` refuses an environment that has no letter or digit to name the record from: `E767 the environment '!!' has no letter or digit to name the install-check record from; give --env a name such as prod` (exit 1, nothing written). The refusals of `step create 13 <extension-id> --from DRAFT`, each from a run on a copy of the extension example: `E767 step 13 has no file in this spec (13_extension_manifest.json), so no extension 'ext-01-database' is declared; create the manifest with its entry first: `specdev step create 13 --from <manifest draft>``; `E767 the manifest of step 13 declares no extension 'ext-03-queue' (its entries: ext-01-database, ext-02-cache; the file: 13_extension_manifest.json); declare it first with `specdev json insert --step 13 .extensions '<entry>'``; `E767 extension ext-02-cache has no schema to check the draft against: extensions/ext_02_cache.schema.json is missing: write it first` (for a schema file the step gate refuses, the end is `is not accepted: `specdev spec-check` says why`); `E767 the data file extensions/ext_01_database.json of extension ext-01-database already exists; edit it with `specdev json patch|insert|delete --id``; `E767 the draft declares $schema 'vc:ext-02-cache'; the schema of extension ext-01-database is 'vc:ext-01-database'`; `E767 the draft is not valid against its schema; nothing was written:` with one line for each violation (`.datastores[0].tables[0]: 'derives_from' is a required property`); `E767 the edit would leave the spec with:` and the link that does not resolve (`E700 tbl-reset-token (extensions/ext_01_database.json), field derives_from, target 'fr-no-such': no node has that id`). `specdev json insert --step 13` knows the collections of the manifest and the top-level collections of the data files: `E767 step 13 has no node collection .tables; its collections: .ambiguities (ambiguity-item), .datastores (datastore, in extensions/ext_01_database.json), .extensions (extension), .retention_rules (retention-rule, in extensions/ext_01_database.json)` (`json insert --step 13 .tables '{...}'`; a table nested in a datastore is inserted with `json insert --id <datastore-id> .tables '<item>'`). An entry inserted into a manifest whose status is `none-required` is `E767 the decision of 13_extension_manifest.json is none-required (.extension_decision.status), which allows no entry in .extensions, so the entry is not inserted and nothing was written. The first entry changes that decision, its rationale and the canonical labels it uses (canonical_refs_used) in one write. Write these operations into a file, with the rationale (at least 40 characters) in place of <why the project needs this extension>:`, then the operations on one line, then `then run `specdev json patch spec/13_extension_manifest.json --batch <ops-file>` and `specdev attest ext-01-database --yes --repo-root ./devspec_toolkit --spec-root spec --git-root .``; an entry the schema refuses is refused in the schema's words first, with no operation printed. The delete of the last entry of a manifest whose status is `extensions-required` is the mirror: `E767 the decision of 13_extension_manifest.json is extensions-required (.extension_decision.status), which needs at least one entry in .extensions, and ext-01-database is the last entry, so it is not deleted and nothing was written. ...`, with the operations that set `none-required` (placeholder `<why no domain needs an extension now>`) and the three commands, `json patch --batch`, `git rm` of the extension's files and `specdev attest --prune` (the whole text: [extension_schemas.md](extension_schemas.md), "Findings"). An entry without `extension_id` gets no minted id: `E767 the new extension has no extension_id, and none is made for it: the schema requires extension_id to match ^ext-[0-9]{2}-[a-z0-9-]+$ (ext-NN-<topic>, NN its number in two digits: the id names the extension's two files, extensions/ext_NN_<topic>.schema.json and extensions/ext_NN_<topic>.json); give the item its extension_id` (an item of `insert --step` whose minted id breaks the pattern its schema sets on the id field is refused the same way, without the part in brackets).

**Resolution**: Command refusal: no owner. With `--json` the error names the node in `node_id`. The message names the reason.

**Promotable**: No (error only).

### E768 STORED_COMPUTED_FIELD

**Trigger**: A spec node stores a field that the toolkit computes (for example `fr_refs` on a roadmap task, `milestone_ref` on a plan item, `content_hash` on any node). Raised by the `computed-fields` check of `spec-check`, and by `specdev json patch --id` when the payload stores one (E768 is the code of the refusal, exit 1); the message names the node id, the view and where the value comes from. Examples: from `spec-check`, `E768 fr-password-reset (fr) stores 'content_hash', which is computed (content hash and chain stamp). Remove it; the content hash and the chain stamp are computed from the node's text and are kept in the trace lock, not in a spec file`; from `specdev json patch --id fr-password-reset .content_hash '"sha256:aa"'`, `E768 the write to fr-password-reset stores 'content_hash': it is computed (content hash and chain stamp); remove it; the content hash and the chain stamp are computed from the node's text and are kept in the trace lock, not in a spec file`.

**Resolution**: Owner `step:<node step>` (from `spec-check`). Remove the stored field.

**Promotable**: No (error only).

### E769 LOCK_WRITE_CONFLICT

**Trigger**: A command that writes the lock found another specdev write running: the exclusive lock on the spec folder is held by another process (no folder is created for it). Example, with a process that held the lock on `<host>/spec` while `attest --prune` and `node status` ran: `E769 another specdev write is running (the lock on <host>/spec is held); wait for it to finish, then run the command again`.

**Resolution**: Command refusal: no owner, no node id. Wait for the other command to finish and run this one again.

**Promotable**: No (error only).

### E770 RENAME_REFUSED

**Trigger**: `specdev node rename` (or `node rename --label`) refused a rename and wrote nothing: the node is a seed or a record (for example), the old and the new id are the same, the new id is the id or an alias of a node, the new id is not an id (`Bad Id`), or, with `--label`, the id is not a glossary term. An unknown id is E706, not E770. Exit 1. Example: `E770 'fr-password-reset' is an alias of 'fr-reset-password'; choose an id no node or alias has`. An entry of the step-13 manifest is not renamed by id, because its id names two files and a schema URI: `E770 'ext-01-database' is an extension, and its id names its data file (extensions/ext_01_database.json), its schema file (extensions/ext_01_database.schema.json) and the `$id` of that schema (vc:ext-01-database); it is not renamed by id. To rename it by hand: move the two files to the names of the new id, edit the `$id` of the schema and the `$schema` of the data file, then the id of the entry`. An item of an extension data file whose schema declares no `aliases` property is refused by that schema: `E770 Write refused: this edit introduces schema violation(s):` with `path .datastores[0].tables[0]: Additional properties are not allowed ('aliases' was unexpected)`; declare `aliases` on the item in the schema file, then rename.

**Resolution**: Command refusal: no owner, no node id. The message names the reason.

**Promotable**: No (error only).

### E771 ALIAS_COLLISION

**Trigger**: An alias equals a live node id or an alias another node lists. Aliases share the id space of the nodes, whatever a node's lifecycle. Reported by `spec-check` (check `graph`); an id write that would create the collision is refused (E767 naming E771). Example: `E771 fr-reset-password: alias 'fr-password-reset-request' is the id of a fr; give the node a different alias`.

**Resolution**: Owner `step:<node step>`. Give the node a different alias.

**Promotable**: No (error only).

### E772 REPLACES_NAMES_LIVE_NODE

**Trigger**: A `replaces` link names a node that is still in the spec (by its id or one of its aliases). Reported by `spec-check` (check `graph`). Example: `E772 fr-password-reset-request, field replaces, target 'fr-password-reset': 'fr-password-reset' is still in the spec; delete it or drop the link`.

**Resolution**: Owner `step:<node step>`. Deprecate or remove the replaced node, or drop the link.

**Promotable**: No (error only).

### E773 STEP_NOT_READY

**Trigger**: `specdev step ready NN` found that step NN may not start: a step above it has no spec file, or holds pending replay (a suspect link, or a coverage gap: E740, E742 or E743, as counted by `specdev stale`). When NN has a spec file, the steps checked are the steps its nodes link to, plus, for the presence check only, the `required_spec_inputs` of NN in `tools/step_order.json`. When NN has no spec file yet (the file of NN itself is not required), the steps checked, for presence and for pending replay, are its declared inputs (the same `required_spec_inputs`); run on copies of the worked example with the files from step K on removed, `step ready` printed `ready` for K = 02, 04 and 05, `not ready, 1 blocker` (step 07: `coverage gap E740: metric-reset-completion-rate`) for K = 08 and 09, and `not ready, 11 blockers` (steps 07, 08 and 12) for K = 14. Exit 1; the report lists each blocker (node, link, roots) and ends with what to do first, naming the earliest step that has anything pending, even when NN has no link into it (a link cannot be attested while the node it points to is suspect, so the earliest step is replayed first), while the blockers listed are the steps NN links to; the first clause reads, by the blockers of that step: `write step NN first` when it has no file, `replay step NN first` when it holds suspect links, `fix the coverage gaps of step NN first` when it holds only coverage gaps, and `replay step NN first and fix its coverage gaps` when it holds both. Examples: after the text of `ac-password-reset-3` was edited, `E773 step 06 is not ready: step 05 (2 blockers); replay step 05 first`; with the file of step 05 missing, `E773 step 07 is not ready: step 05 (1 blocker); write step 05 first`; with suspect links and coverage gaps at step 08, `E773 step 14 is not ready: step 08 (N blockers); replay step 08 first and fix its coverage gaps`. After the text of `scope-password-reset` (step 00) was edited, `step ready 06` listed the blockers of steps 02, 04 and 05 and ended `replay step 01 first`: `E773 step 06 is not ready: step 02 (2 blockers); step 04 (2 blockers); step 05 (3 blockers); replay step 01 first`. On the worked example `step ready 14` reports `E773 step 14 is not ready: step 08 (N blockers); fix the coverage gaps of step 08 first` (N is the number of E743 findings, which moves with the example) and lists the blockers: `step 08: coverage gap E743: ac-password-reset-1` (and the other E743). The step 08 blockers are the missing verifiers of the partial example (E743, owner step 08).

**Resolution**: Command refusal: no owner, no node id. Do what the last words say, earliest step first. `write step NN first`: write the step. `replay step NN first`: `specdev stale`, then `specdev attest` (`attest --step NN --yes` cleared the suspect links of step 05 and `step ready 06` printed `step 06: ready`). `fix the coverage gaps of step NN first`: fix the findings the report names (E740, E742, E743, as in this section); `attest` clears only suspect links and said `attest: nothing to attest` for a step with only gaps. In the run, one fixture that verified the four criteria, listed in `verified_by`, and a job that verified the NFR, then the attest step, took step 08 out of the blockers.

**Promotable**: No (error only).

### E774 RECORD_INVALID

**Trigger**: A record file under `spec/extras/verification/` (`ver-<id>.json` for a verification record, `evd-<id>.json` for an evidence record) is not valid. Reported by `spec-check` (check `records`) for a file that is not a JSON object, violates the schema its `$schema` names (for example a second record in the file, an id with the wrong prefix, no `output_guard`, an unknown `stage`, a malformed `output_hash`), holds no record of the kind its name prefix declares, or has a file name that is not its record id. A `verifies` or `about` id that no node has is E700 from the `graph` check, not E774. A `proves` id of a verification record that names no node (even through a renamed id's alias) is E774, from the same `records` check: `E774 verification record ver-password-reset-expired-token: proves 'ac-gone', which names no node; remove it from proves`; the `records` check also reports E330 and E334 for a stored binding (their entries). Examples: `E774 extras/verification/ver-bad.json: unreadable or not a JSON object`; `E774 extras/verification/ver-other-name.json: the file name 'ver-other-name' is not the record id 'ver-password-reset-expired-token'`; a second record in the file: `E774 extras/verification/ver-password-reset-expired-token.json: records: has more items than the schema allows`; a sign-off file with two records, `E774 extras/signoff/so-ms-account-recovery-0001.json: records: has more items than the schema allows`, is read by `status`, the close gate and the next `milestone sign-off` as NO record (run: `milestone sign-off` then printed `recorded so-ms-account-recovery-0001` again and wrote the file anew); a schema violation inside the record: `E774 extras/verification/ver-x.json: records/0/verification_id: 'bad-x' does not match '^ver-[a-z0-9]+(?:-[a-z0-9]+)*$'`; `specdev verify bind` and `verify run` check the record they are about to write against the same schema and refuse with this code when it would not pass: `verify bind fix-password-reset-reused-token --command "" --guard ok` printed `E774 ver-password-reset-reused-token.json: the record would not satisfy its schema (records/0/commands/0: '' should be non-empty)` and exited 1, nothing written. `specdev third-party check --installed tp-argon2=0.42.0 --env prod --tag ""` checks the install-check record it is about to write the same way: `E774 evd-argon2-prod-install.json: the record would not satisfy its schema (records/0/tag: '' should be non-empty)`, exit 1, nothing written. The release gate also reads the rollback record of the previous release (`spec/extras/releases/rollback-<tag>.json`, written by `specdev release rollback`); a record that is damaged waives nothing and is this code too: `specdev release --tag v9.0.0` on a copy with `{"tag": "v1.1.0"}` committed as `rollback-v1.1.0.json` printed `E774 rollback-v1.1.0.json is not a valid rollback record: key '$schema' is missing; correct the file or remove it and record the rollback again`, exit 1, no tag.

**Resolution**: Owner `merge-check`. Fix the record the message names; the file name has to be the record id. For a `proves` id that names no node, take it out of `proves` (run: with `proves` set back to `["ac-password-reset-3"]` the finding was gone and `spec-check` ended with the 24 errors of the unchanged example). For the damaged rollback record, `git rm` of the file (or a correct record from `specdev release rollback`) cleared it: the cut then printed `release v9.1.0: annotated tag created on ...`.

**Promotable**: No (error only).

### E778 STALE_ALIAS_USE

**Trigger**: A live node's link names an alias of a node instead of the node's current id. Reported by `spec-check` (check `graph`) and `validate-all`; a link of a historical node (a closed milestone) or of a record keeps the old id and is not reported. `specdev node rename` rewrites the links of live nodes itself, so this appears after a hand edit. Example: `E778 api-password-reset-confirm, field derives_from, target 'fr-password-reset': 'fr-password-reset' is an old id of 'fr-reset-password'; use the current id 'fr-reset-password'`.

**Resolution**: Owner `step:<holder step>`. Rewrite the link to the current id.

**Promotable**: No (error only).

## Milestone Lifecycle (80x / 81x / 82x / 83x)

A milestone's life is written by commands, never by hand: `specdev milestone start|defer|sign-off|close`, `specdev plan record`, `specdev review record` and `specdev verify attest`. Each of them reads the state first and refuses with one of the codes below, writing nothing. The 80x codes are refusals of the `milestone` commands, E820 to E824 are refusals of the record commands, and E810 to E814 are the findings of the close gate (owner `close-gate`): `specdev milestone close <id>` runs the gate and writes the close only when it finds nothing, `specdev milestone close <id> --check` runs it and writes nothing, and `specdev status --milestone <id>` prints the same findings as a dry run. E827, W825 and W826 are findings of `spec-check` (E827 of the check `frozen-plans`; W825 and W826 of the check `plan-records`). W837 is a warning of the step 16 validator. E830 is a finding of the release gate (see [Merge and Release Gates](#merge-and-release-gates-90x--91x--92x--93x)).

Exit codes of the commands: 0 written (or, for `--check`, the gate passes), 1 refused, 2 a usage error. Every message below was printed by a run on a git copy of the worked example, and every Resolution was followed on that copy to the state it states.

### E800 MILESTONE_NOT_STARTABLE

**Trigger**: `specdev milestone start <milestone-id>` refused. Three reasons. (1) The anchor `16_impl_context.json` has no row about the milestone (`defer`, `sign-off` and `close` refuse a missing row the same way, and so does `close --check`): `E800 16_impl_context.json has no anchor row about ms-account-recovery; add the row with `specdev json insert --step 16 .plan.milestone_index '{"anchor_id": "anchor-ms-account-recovery", "about": ["ms-account-recovery"], "checklist_id_prefix": "<PREFIX>", "summary": "<one line>"}'`, and a milestone id looks like ms-account-recovery`; when the anchor file itself is missing the message says `the anchor file is written with step 16 (`specdev step create 16`)` instead. `status --milestone` for a milestone whose plan exists and whose row is missing prints the same E800 and exits 1 (it no longer prints `pending`). (2) The row is `done`: `E800 milestone ms-account-recovery is done; a closed milestone is not started again`. (3) A link on the chain of the milestone is suspect (E763): `E800 milestone ms-account-recovery cannot start: 1 suspect link(s) on its chain (tc-confirm-expired-token refines->ac-password-reset-3); replay the steps `specdev stale` lists, then start again`, followed by one `[merge-check] E763` line for each link. A suspect link that is not on the chain does not stop a start.

**Resolution**: (1) Write the row of the roadmap milestone, with a real prefix and a summary the schema accepts (the `<PREFIX>` and `<one line>` placeholders of the message are refused: E767): with the row deleted, `specdev json insert --step 16 .plan.milestone_index '{"anchor_id": "anchor-ms-account-recovery", "about": ["ms-account-recovery"], "status": "pending", "checklist_id_prefix": "PWRESET", "summary": "Confirm the reset endpoint."}'` printed `inserted into anchor-ms-account-recovery (16_impl_context.json .plan.milestone_index)` and the next `milestone start` printed `milestone ms-account-recovery: started (pending -> in_progress)`. A milestone the roadmap (`14_roadmap.json`) does not have cannot get a row (E767, E700 `no node has that id`). For a missing anchor file, `specdev step create 16 --from <draft>`. (2) None: a closed milestone stays closed. (3) Replay the steps `specdev stale` lists, or, when the change upstream is accepted, `specdev attest <node-id> --yes`. Followed on a copy whose lock entry for `tc-confirm-expired-token refines ac-password-reset-3` was given a chain stamp the target no longer has: `specdev attest tc-confirm-expired-token --yes` wrote the link, and `milestone start` then printed `started (pending -> in_progress)`.

**Promotable**: No (error only).

### E801 MILESTONE_TRANSITION_INVALID

**Trigger**: A `milestone` command found a status it cannot move from. Nothing is written. `sign-off` and `close` need `in_progress`: `E801 milestone ms-account-recovery is deferred; only an in_progress milestone is signed off (`specdev milestone start ms-account-recovery` first)`, `... is done; only an in_progress milestone is closed (a closed milestone stays closed)`. `defer` needs `pending` or `in_progress`: `E801 milestone ms-account-recovery is done; only a pending or in_progress milestone is deferred`. A second `close` of a closed milestone is the same refusal. `start` of an `in_progress` milestone is not an error: it prints `already in progress, nothing written` and exits 0. A reader that meets a row whose status is not `pending`, `in_progress`, `deferred` or `done` reports it too, in every command that reads the row and in `spec-check` (check `schema-validation`): `E801 the anchor row of ms-account-recovery has the status 'finished', which is not one of pending, in_progress, deferred, done; set it to one of them in 16_impl_context.json`.

**Resolution**: Move the milestone along its own path: `specdev milestone start <id>` for a `pending` or `deferred` milestone (it clears the deferral reason), then sign-off and close. Followed: `milestone defer ms-account-recovery --reason "..."`, then `sign-off` and `close` were refused with E801 and `milestone start ms-account-recovery` printed `resumed (deferred -> in_progress); the deferral reason is cleared`. For an unknown status, set it to one of the four in `16_impl_context.json` (followed: the row then read as `in_progress` and the E801 was gone).

**Promotable**: No (error only).

### E802 DEFER_REASON_MISSING

**Trigger**: `specdev milestone defer <id>` with no `--reason`, an empty one, or one above 300 characters: `E802 a milestone is deferred with a reason (no reason was given); give `--reason "<why it waits>"`, at most 300 characters`; with a long one `(the reason is 301 characters; at most 300)`. A person decides a deferral. Nothing is written.

**Resolution**: Give the reason. Followed: `specdev milestone defer ms-account-recovery --reason "waiting on the identity provider contract"` printed `milestone ms-account-recovery: deferred (pending -> deferred): waiting on the identity provider contract` and the row holds the text in `deferral_reason`.

**Promotable**: No (error only).

### E803 PLAN_MILESTONE_UNKNOWN

**Trigger**: A command that takes a milestone id cannot find the plan file of it. Three reasons, each printed by a run; two lookups print them, so the same wrong id gets different texts from different commands. (1) The id given is a batch id, the name of a plan file; `milestone start|defer|sign-off|close [--check]`, `status --milestone`, `review record` and `plan record --prune` print: `E803 account_recovery is a batch id (the plan file impl_context/ms_account_recovery_plan.json), not a milestone id (ms-...); `specdev milestone-state --batch-id account_recovery` prints the milestone of that plan under `milestone``. Given the same batch id, `verify run --milestone` prints E706 and `verify attest` E824 (no node with that id). (2) No plan names the milestone in its file-level `milestone` key: `E803 no plan names milestone ms-nope in its `milestone` key; a plan file is impl_context/ms_*_plan.json with the `milestone` key (a plan saved under another name is not found): give the id of a milestone that has one` (also printed for a plan that carries the key but is saved as `impl_context/account_recovery_plan.json`; renamed back to `ms_account_recovery_plan.json` it is found; printed by `review record` and `plan record --prune`; `milestone start|defer|sign-off|close` and `status --milestone` for an id with no anchor row print E800 instead). (3) A plan file (`impl_context/ms_<batch>_plan.json`) exists and none has a `milestone` key at all, which is how a 1.1.1 plan looks: `E803 no plan names milestone ms-account-recovery: add it with `specdev json patch <plan file> '.milestone' '"<milestone-id>"'` (the plan has no `milestone` key)` (printed by `review record`, `plan record --prune` and `status --milestone` for a row in any status, by `milestone start` for a `pending` or `deferred` row, and by `milestone sign-off` and `milestone close [--check]` for an `in_progress` row; a `pending` or `deferred` row is refused with E801 by `sign-off` and `close` before the plan is looked up, a start of an `in_progress` row prints `already in progress, nothing written`, and `milestone defer` reads only the anchor row and does not meet it). `plan record --at-deploy` and `verify attest <ITEM>/<action-id> --env` meet the same missing key through the item and print `E803 plan impl_context/ms_account_recovery_plan.json has no `milestone` key: add it with `specdev json patch <plan file> '.milestone' '"<milestone-id>"'`` (nothing is written); `verify run --milestone` does not read the key. A plan is found only under the name `ms_<batch>_plan.json` in `impl_context/`: another JSON file there is no plan. `milestone start ms-nope` is E800 (no row), not E803.

**Resolution**: (1) Use the id `specdev milestone-state --batch-id <batch>` prints under `milestone` (followed: `ms-account-recovery`, accepted). (2) Give the id of a milestone that has a plan, or save the plan as `impl_context/ms_<batch>_plan.json`. (3) Add the key, as the message says: `specdev json patch spec/impl_context/ms_account_recovery_plan.json .milestone '"ms-account-recovery"'` printed `Updated .milestone` and `review record ms-account-recovery --verdict verified` then printed `recorded the review`. On a host that is not migrated yet, `specdev align apply --auto` writes the key in every plan (script `p2_plan_milestone_key`), so the step needs doing by hand only for a plan written after the migration.

**Promotable**: No (error only).

### E810 CLOSE_CRITERION_UNREALISED

**Trigger**: The close gate (`specdev milestone close`, `close --check`, `status --milestone`) finds a task criterion in play that no plan item of the milestone's plan `realises`: `E810 task criterion tc-confirm-reused-token (task task-implement-password-reset-confirm) has no plan item that realises it; add a plan item with `realises: ["tc-confirm-reused-token"]` to impl_context/ms_account_recovery_plan.json, or give its task a `disposition` (`deferred` or `wont_do`, with a reason) at step 14, or delete the criterion at step 14`. A criterion of a task whose `disposition` is `deferred` or `wont_do`, and a `not_applicable` criterion, is not in play and needs no item. Owner `close-gate`.

**Resolution**: Add a plan item that realises it, or take the criterion out of play at step 14: `specdev json patch --id task-implement-password-reset-confirm .disposition '{"value":"deferred","reason":"Waiting for the vendor sandbox."}'` left the task paused (the gate lists it as deferred and the plan item is W826), and `specdev json delete --id tc-confirm-reused-token` removed the criterion; each cleared the E810. `specdev node status tc-confirm-reused-token not_applicable` is refused (E705) while the milestone is open. Adding the item was run as `specdev json insert impl_context/ms_account_recovery_plan.json .plan.spec_alignment.checklist '<item with "realises": ["tc-confirm-reused-token"]>'`; the next `milestone close --check` no longer printed the E810 (and printed E812 for the new item until it was recorded). The new link has no lock entry yet, which `spec-check` reports as E761; `specdev attest PWRESET_CONFIRM_REUSED_01 --yes` wrote it (`spec-check` was back to 30 checks, 24 errors, 7 warnings).

**Promotable**: No (error only).

### E811 CLOSE_CRITERION_UNPROVEN

**Trigger**: The close gate finds a task criterion in play that is not proven at the stage the gate reads (`dev`; a `ci` run counts as `dev`; a binding at `staging` or `prod` is ignored). The message names the node and what its verifier lacks: `E811 task-criterion tc-confirm-expired-token: binding ver-password-reset-expired-token has no valid evidence (NO_EVIDENCE): no run has written evidence for it; run `specdev verify run ver-password-reset-expired-token --stage dev``; `E811 task-criterion tc-confirm-reused-token: its verifier fix-password-reset-reused-token has no binding; bind it with `specdev verify bind fix-password-reset-reused-token --command "<command>" --guard "<regex>"`` (a verifier that is bound for other nodes and not for the one the criterion refines reads `has the binding <B>, but no binding of <V> proves <node>` and gives the command with `--proves`; see E348); `... (STALE_TREE): the code changed since the run; run `specdev verify run ver-password-reset-expired-token --stage dev`` (the code was committed after the run: commit the code first, then run); for a manual fixture: `E811 task-criterion tc-confirm-reused-token: verifier fix-password-reset-reused-token has no valid evidence (NO_EVIDENCE): a person attests it: run `specdev verify attest fix-password-reset-reused-token``. The subcodes are those of E347 and E348. Owner `close-gate`.

**Resolution**: Do what the message says. Followed on the copy: `specdev verify bind` of the second fixture, then `specdev verify run --all --stage dev` (`2 run, 2 passed, 0 failed`): both E811 findings were gone. After a commit that followed the run, `specdev verify run ver-password-reset-expired-token --stage dev` and the same for the second binding cleared the `STALE_TREE` findings. For the manual fixture, `specdev verify attest fix-password-reset-reused-token` (a person's decision) cleared it. The code must be committed before the run: a commit after it makes the evidence `STALE_TREE`.

**Promotable**: No (error only).

### E812 CLOSE_ITEM_NOT_EXECUTED

**Trigger**: The close gate finds a plan item that realises a criterion in play and is not executed: `E812 plan item PWRESET_CONFIRM_EXPIRED_01 is not executed (action a01: no record: run `specdev plan record` for it)`. An action is carried out when its latest execution record says `done` and is not stale (W825: the item's `realises` links were attested again after the record was written), or, for an action that names a verifier, when the verifier's evidence proves it; an action marked `at_deploy` does not hold up the close (run: a plan with an unrecorded `at_deploy` action passed `close --check` and closed, and `plan record --at-deploy` and `verify attest <item>/<action> --env prod` then wrote `dep-0001.json` and `dep-0002.json` for the closed milestone). Owner `close-gate`.

**Resolution**: Carry the action out and record it: `specdev plan record PWRESET_CONFIRM_EXPIRED_01/a01 --outcome done` printed `recorded rec-0001: PWRESET_CONFIRM_EXPIRED_01/a01 done` and the E812 for that item was gone.

**Promotable**: No (error only).

### E813 CLOSE_REVIEW_NOT_VERIFIED

**Trigger**: The close gate finds that the plan's `review` block is missing or its verdict is not `verified`: `E813 impl_context/ms_account_recovery_plan.json: no review is recorded, and the close needs `verified`; run the 16c review, then `specdev review record ms-account-recovery --verdict verified --findings-file <file>``; with a verdict recorded: `E813 impl_context/ms_account_recovery_plan.json: the verdict is needs_work, and the close needs `verified`; ...`. Owner `close-gate`.

**Resolution**: Review the milestone, then record the verdict: `specdev review record ms-account-recovery --verdict verified --findings-file <converged findings file>`. Followed (with the file of the example's tests): `recorded the review of impl_context/ms_account_recovery_plan.json: verdict verified, 0 finding(s)`, and the E813 was gone.

**Promotable**: No (error only).

### E814 CLOSE_NO_SIGNOFF

**Trigger**: The close gate finds no sign-off record of the milestone in `spec/extras/signoff/`: `E814 milestone ms-account-recovery has no sign-off record; a person signs the milestone off with `specdev milestone sign-off ms-account-recovery``. Owner `close-gate`. A sign-off made at an older code tree does not stop the close (run: code committed and re-run after the sign-off, `close --check` passed; the close record names both trees).

**Resolution**: A person signs the milestone off (the command records who, from git; the agent shows `specdev status` first and never answers the person's prompt): `specdev milestone sign-off ms-account-recovery` printed `recorded so-ms-account-recovery-0001 (extras/signoff/so-ms-account-recovery-0001.json): tree ..., signed by Ada Lovelace <ada@example.invalid>`; `milestone close ms-account-recovery --check` then printed `the close gate passes; nothing written`, and `milestone close ms-account-recovery` wrote the close. A close with a close record that names no sign-off is checked again by the release gate, which prints it as E913 (see [Merge and Release Gates](#merge-and-release-gates-90x--91x--92x--93x)).

**Promotable**: No (error only).

### E820 PLAN_FROZEN

**Trigger**: `specdev plan record`, `plan record --prune` or `review record` on the plan of a milestone whose anchor row is `done`: `E820 plan impl_context/ms_account_recovery_plan.json belongs to milestone ms-account-recovery, which is closed: a closed plan is frozen and changes only through a recorded migration, so no record can be written to it or removed from it`. Nothing is written. (A migration's edit of a closed milestone's step-14 nodes is the `close.migrations` record of E767.) `plan record --at-deploy` is not refused: it writes a record file, not the plan.

**Resolution**: None clears it: a closed plan is not changed. Record against the plan of an open milestone.

**Promotable**: No (error only).

### E821 RECORD_TARGET_UNKNOWN

**Trigger**: `specdev plan record <ITEM>/<action-id>` (or `--at-deploy`) names something the plan does not have. Messages as printed: `E821 no plan item NOPE; the nearest plan items are PWRESET_CONFIRM_EXPIRED_01`; `E821 PWRESET_CONFIRM_EXPIRED_01 has no action a09; its actions are a01`; `E821 action a01 of PWRESET_CONFIRM_EXPIRED_01 is not marked at_deploy, not for staging; an at-deploy record names a stage its action is marked for`; for an item with no action at all (no `actions` key, or an empty one): `E821 PWRESET_CONFIRM_EXPIRED_01 has no action; insert one with `specdev json insert --id PWRESET_CONFIRM_EXPIRED_01 .implementation.actions '<action with an id>'` (an action needs an id, a type, a description, and a `target` for `file_create` and `file_edit` or a `command` for `run_command`), then record it as a01`; for an action with no `id`: `E821 PWRESET_CONFIRM_EXPIRED_01 has no action a01: its actions carry no id; give the first one with `specdev json patch --id PWRESET_CONFIRM_EXPIRED_01 '.implementation.actions[0].id' '"a01"'`, and so on for the others` (a plan action without an id is also E520, see there). Two actions with the same id are refused the same way. Nothing is written.

**Resolution**: Use an item and an action the message lists. For an item with no action: the `json insert --id` command of the message with a whole action, which also needs what its type needs (a `file_edit` a `target`, a `run_command` a `command`; the placeholder `<action with an id>` is not accepted as written): followed with `'{"id":"a01","type":"file_edit","target":"src/routes/password-resets/confirm.ts","description":"Reject expired tokens."}'` it printed `inserted into PWRESET_CONFIRM_EXPIRED_01 (...)` and the same `plan record` printed `recorded rec-0001: PWRESET_CONFIRM_EXPIRED_01/a01 done`. For an action with no id: the `json patch --id` command of the message, then the same `plan record`: followed, it printed `recorded rec-0001: PWRESET_CONFIRM_EXPIRED_01/a01 done` and `spec-check` had no E520 left.

**Promotable**: No (error only).

### E822 RECORD_ACTION_NAMES_VERIFIER

**Trigger**: `specdev plan record` for an action whose `command` is, after trimming and collapsing whitespace, a command of a binding of a verifier that a criterion of the item lists in `verified_by`, at any stage. Its proof is the evidence of the run, not a record: `E822 action a02 of PWRESET_CONFIRM_EXPIRED_01 names a verifier: its command is a command of binding ver-password-reset-expired-token (verifier fix-password-reset-expired-token, stage dev), so its proof is the evidence of `specdev verify run ver-password-reset-expired-token`, not a record`. Nothing is written.

**Resolution**: Run the binding instead: `specdev verify run ver-password-reset-expired-token --stage dev` printed `PASS ver-password-reset-expired-token at dev`; the close gate then reads that action as proven, and no record is written for it.

**Promotable**: No (error only).

### E823 REVIEW_RECORD_INVALID

**Trigger**: `specdev review record` refused its input. Messages as printed: an unknown verdict, `E823 verdict 'bogus' is not one of verified, needs_work, blocked, deferred`; a findings file with no `$schema`, `E823 the findings file f.json has no "$schema"; add "$schema": "vc:infra:findings"`; a file that is not valid against the findings schema, `E823 the findings file e.json is not a valid findings document: file: 'round' is a required property`; an unreadable file, `E823 the findings file d.json cannot be read as JSON (Expecting property name enclosed in double quotes: line 1 column 3 (char 2)); give the path of a converged findings file`; a finding that names an item the plan lacks, `E823 finding 1 names plan item NOPE_ITEM_01, which no plan item of milestone ms-account-recovery has; name an item of the plan, or drop it from the finding`; too many findings, `E823 the findings file holds 51 open findings, above the 50 the review block takes; fix the most serious first and run the review again`; a long message, `E823 finding 1 of the findings file has a message of 601 characters, above 600; shorten it`; `--ratings-json` that is not an object, `E823 --ratings-json is not a JSON object; give an object such as '{"code_quality": 4, ...}'`. The tool checks the input, not the judgement: `verified` is accepted with a blocking finding or a red security status (the close gate reads the verdict). Nothing is written.

**Resolution**: Fix what the message names. Followed: adding `"$schema": "vc:infra:findings"` to the file made the same command print `recorded the review of impl_context/ms_account_recovery_plan.json: verdict verified, 0 finding(s)`.

**Promotable**: No (error only).

### E824 ATTEST_TARGET_NOT_ATTESTABLE

**Trigger**: `specdev verify attest <id> ...` was given an id that a person cannot attest: a fixture whose mode is not `manual`, a node of another kind, an id no node has, or a plan action that is not marked `at_deploy` for `--env`. Nothing is written for any id of the call. Messages as printed: `E824 fixture fix-password-reset-expired-token has mode contract, not manual, so it is bound and run, not attested; bind it with `specdev verify bind fix-password-reset-expired-token --command CMD --guard REGEX``; `E824 tc-confirm-expired-token is a task-criterion; verify attest takes a manual fixture, a rule enforced by review, or a plan action ITEM/action marked at_deploy`; `E824 no node with the id 'nope'; nearest: scope-sms-reset, ms-account-recovery, cap-account-recovery`; `E824 PWRESET_CONFIRM_EXPIRED_01/a01 is not marked at_deploy, not for staging; only an action marked at_deploy for the environment is attested with --env staging`. An action address without `--env` (or `--env` without an action) is a usage error, exit 2.

**Resolution**: Leave the id out, or make it attestable. For a fixture that should be run: `specdev verify bind` and `specdev verify run`. For a manual fixture: `specdev json patch --id <fixture> .mode '"manual"'` (a contract fixture needs `.manual_reason` first). Followed on the copy: `specdev verify attest fix-password-reset-reused-token` printed `attested fix-password-reset-reused-token: extras/verification/evd-fix-password-reset-reused-token-attested.json`, and for a rule `specdev verify attest rule-security-review-of-token-handling` wrote `evd-rule-security-review-of-token-handling-attested.json`. Not `specdev attest`: that command re-accepts links in the trace lock; `verify attest` writes an attestation record.

**Promotable**: No (error only).

### W825 EXECUTION_STALE

**Trigger**: Reported by `spec-check` (check `plan-records`; owner step 16, node the record, file the plan). The latest execution record of an action stored a `realises_hash` that differs from the hash of what the item realises in the trace lock now, so the action was carried out before what the item realises changed, or before its `realises` links were attested again (the hash covers each link's target, its content hash and its chain stamp, so an upstream edit and a replay make a record stale even when the criterion's own text is the same): `W825 execution record rec-0002 (action a01 of PWRESET_CONFIRM_EXPIRED_01) is stale: what the item realises changed since it was written; carry the action out again and run `specdev plan record PWRESET_CONFIRM_EXPIRED_01/a01 --outcome done``. Provoked by editing the text of the criterion the item realises and accepting the link (`specdev attest PWRESET_CONFIRM_EXPIRED_01 --yes`), and by attesting the link again without any change to that text: on a copy with `rec-0001` recorded for `PWRESET_CONFIRM_EXPIRED_01/a01`, `ac-password-reset-3` was edited, the steps were replayed with `specdev attest --step NN --yes` up to `16a` (`attest: wrote 1 link on 1 node`, `realises -> tc-confirm-expired-token (suspect, upstream_changed)`), and `spec-check` printed `[WARN] plan-records` with the W825 line above for `rec-0001`; `specdev status` listed `E812 plan item PWRESET_CONFIRM_EXPIRED_01 is not executed (action a01: rec-0001 is stale: ...)`. A plan whose lock entry was never attested again keeps its records.

**Resolution**: Carry the action out again and record it: that command printed `recorded rec-0003` and `plan-records` went from WARN to PASS. The latest record of an action is the one that counts.

**Promotable**: No (warning only; not in `PROMOTABLE_PAIRS`).

### W826 PLAN_ITEM_REALISES_EXCLUDED_TASK

**Trigger**: Reported by the same check. A plan item realises criteria and every one belongs to a task whose `disposition.value` is `deferred` or `wont_do`, so the close gate ignores the item: `W826 plan item PWRESET_CONFIRM_EXPIRED_01 realises only criteria of tasks that are deferred or wont_do, so the close gate ignores it; drop it when 16a re-plans`.

**Resolution**: Drop the item, then remove its records. Followed: `specdev json delete --id PWRESET_CONFIRM_EXPIRED_01` (it printed the three records' `about` links as now broken), then `specdev plan record --prune ms-account-recovery` printed `removed 3 orphan record(s) from impl_context/ms_account_recovery_plan.json`; `plan-records` was PASS. (`plan record --prune` is not `specdev attest --prune`, which removes lock entries.)

**Promotable**: No (warning only; not in `PROMOTABLE_PAIRS`).

### E827 PLAN_CHANGED_AFTER_CLOSE

**Trigger**: Reported by `spec-check` (check `frozen-plans`; owner step 16, `file` the plan, `node_id` the milestone). The plan of a closed milestone no longer has the hash the close record stores in `plan_hash`: `E827 plan impl_context/ms_account_recovery_plan.json changed after milestone ms-account-recovery was closed (its hash is sha256:ceb59f369c21, the close record holds sha256:61dec62314bc); restore the plan to its closed text`. It reports; it blocks no command.

**Resolution**: Restore the plan to its closed text. Followed: the plan was edited by hand after the close was committed, and `git checkout spec/impl_context/ms_account_recovery_plan.json` made `frozen-plans` go from FAIL to PASS.

**Promotable**: No (error only).

### E830 REVIEW_RULE_UNATTESTED

**Trigger**: Raised by `lifecycle.attest.review_rule_attested(rule_id, graph, ctx)` for a rule enforced by `review`; the release gate calls it, so `specdev release --tag` prints it (`release prep` lists it and `status` shows it). Owner `release-gate`. The subcode is the reason: `NO_ATTESTATION`, `STALE_HASH` (the rule changed since it was attested) or `STALE_TREE` (the code tree changed since). Printed by a call on the worked example: `E830 rule rule-security-review-of-token-handling is enforced by review and has no valid attestation (NO_ATTESTATION); run `specdev verify attest rule-security-review-of-token-handling` after the review`. A rule that also has a binding is satisfied by its runs, not by an attestation. Printed by `specdev release --tag v2.0.0` on a release-ready copy of the example whose rule stays in scope: `E830 rule rule-security-review-of-token-handling is enforced by review and has no valid attestation (NO_ATTESTATION); run `specdev verify attest rule-security-review-of-token-handling` after the review`, with E914 and E347 for the same rule. A run of `specdev verify attest rule-security-review-of-token-handling` (a person's decision), committed, cleared the E830, the E914 and the E347 of the rule (`attested rule-security-review-of-token-handling: extras/verification/evd-rule-security-review-of-token-handling-attested.json`).

**Resolution**: A person reviews, then runs the command of the message. Followed: `specdev verify attest rule-security-review-of-token-handling` wrote the attestation, and the function then returned no finding; after the text of the rule was edited it returned `STALE_HASH`, and after a commit to the code `STALE_TREE`, each cleared by the same command.

**Promotable**: No (error only).

### W837 PLAN_FILE_LARGE

**Trigger**: The step 16 validator (`specdev validate`, `spec-check` check `schema-validation`) finds a plan file above 750000 bytes; the threshold is fixed: `W837 <plan file>: PLAN_FILE_LARGE: the plan file is 761463 bytes, above 750000; split the milestone so each plan stays small`.

**Resolution**: Split the milestone so each plan stays small. Followed only as far as the size: with the plan back under the threshold, `schema-validation` printed `0 warnings`.

**Promotable**: No (warning only; not in `PROMOTABLE_PAIRS`).

## Migration (88x)

Four codes belong to the migration of a 1.1.1 host to 1.2.0 (the procedure is in [`workflows/workflow_migrate_1_2_0.md`](workflows/workflow_migrate_1_2_0.md)). E880 and E881 are printed by `specdev align apply --auto`, E882 by `spec-check`, and E884 by `specdev changelog --validate` and the changelog tests of the toolkit. E880 and E881 refuse a command, so they carry no owner. E883 is unused.

### E880 MIGRATION_PREFLIGHT

**Trigger**: `specdev align apply --auto` refuses to start, and writes nothing, for one of these reasons. Each text below was printed by a run. (1) The host is not a git work tree: `E880 <path> is not a git work tree (git rev-parse --is-inside-work-tree failed: ...); the migration needs git to review and undo what it writes: run `git init` and commit the spec first`. (2) `spec/specdev_version` has no `toolkit_version`, or the file does not exist: `E880 <spec>/specdev_version records no toolkit_version (or the file does not exist); write the version the spec was built with into it (`toolkit_version: "1.1.1"` for a 1.1.1 spec), commit it, and run again; do not run `specdev update` first, it would stamp the spec with the new version and the migration would never run`. (3) The spec's version is not a version number (`E880 toolkit_version 'abc' in <spec>/specdev_version is not a version number`), older than 1.0.0, the oldest the migration starts from (`E880 spec was built with toolkit 0.9.0, older than 1.0.0, the oldest the migration starts from`), newer than the toolkit (`E880 spec was built with toolkit 1.3.0, newer than this toolkit (1.2.0); update the toolkit first`), or not a version the toolkit's changelog lists (`E880 toolkit 1.1.5 is not a version listed in <toolkit>/changelog (1.0.0, 1.1.0, 1.1.1, 1.2.0); the migration cannot tell which scripts apply`). (4) `spec/` has uncommitted changes: `E880 <spec> has uncommitted changes; commit them first (the migration is reviewed with `git diff` and undone with `git checkout -- spec && git clean -fd spec`), or pass --allow-dirty`. A dry run (`--dry-run`) is allowed on a dirty `spec/`, and so is a run that resumes (the stamp says `migration_status: in_progress`).

**Resolution**: (1) `git init`, commit the spec, run again (followed: the run then started). (2) Write the version the spec was built with into `spec/specdev_version` (`toolkit_version: "1.1.1"` for a 1.1.1 spec; the file may hold only that line), commit it, and run again (followed on a copy with the file deleted: the run then printed `migration 1.1.1 -> 1.2.0 (dry run, nothing written)`). Do not run `specdev update` first: on a spec with no stamp it stamps the toolkit's version, and the migration then reads the spec as already migrated and never runs. (3) Update the toolkit submodule to the version that is the target; for a version the changelog does not list, or for a stamp that is not a version number, write the version the spec was really built with into the stamp (followed on a copy with `toolkit_version: "abc"`: after `toolkit_version: "1.1.1"` was written and committed the run started). (4) Commit or stash the changes (followed: after the commit the run printed `migration 1.1.1 -> 1.2.0`), or pass `--allow-dirty` when the changes are yours to migrate with.

**Promotable**: No (error only).

### E881 MIGRATION_SCRIPT_INVARIANT

**Trigger**: A migration script failed a rule the runner holds every script to. The run works on a scratch copy and installs the result only when every script passed, so a failure writes nothing to the host. The rules: a script does not raise; a script changes only the steps it declares; the definition ids of the spec are the same before and after, except the ids a script renamed or deleted and recorded; a second `detect` after the script finds nothing to do; a plan file does not change after the legacy-close phase; a closed plan still matches its close hash. Printed: `E881 script <script id> (phase <n>, <name>): <problem>; nothing was written`; the CLI prints it and exits 1.

**Resolution**: The host is byte for byte as it was (`git status` is clean). The message names the script and the problem. It is a fault of the toolkit or of a shape the scripts do not know, not of your spec: report the script id and the problem, and run again with the fixed toolkit. (Shown by the tests of the runner with a script that breaks an invariant on purpose; the resolution was followed there, on a scratch host: the host was unchanged after the failure.)

**Promotable**: No (error only).

### E882 MIGRATION_BASELINE_NOT_REATTESTED

**Trigger**: A trace lock entry still carries the `baseline` marker that a migration stamps, and its holder is not a historical node. Reported by `spec-check` (check `trace-lock`). Entries of historical holders keep the marker without error. Example: `E882 trace lock entry (PWRESET_CONFIRM_EXPIRED_01, field realises, target 'tc-confirm-expired-token') still carries the migration baseline marker; check the link, then clear it: `specdev attest PWRESET_CONFIRM_EXPIRED_01` shows what would be written, `specdev attest PWRESET_CONFIRM_EXPIRED_01 --yes` writes it`.

**Resolution**: Owner `step:<holder step>`. Check the link, then run `specdev attest <holder id> --yes`: it writes the current stored hashes and clears the marker (followed on the migrated invented host: `specdev attest fr-catalog-search` printed `would write 1 link on 1 node`, with `--yes` it printed `wrote 1 link on 1 node`). The migration writes every link of the spec as a baseline entry, so a migrated host has one E882 for each, and the pass clears them node by node. The `note` that a 1.1.1 `trace[]` entry gave for a link is not carried into 1.2.0 (it has no place for the note of a link): read it in the old file, `specdev align triage <spec> --legacy NN` (NN is the step of the node; followed on the invented host: `--legacy 06` printed the note `A checkout of a tool on loan is refused`), when you check the link before `attest`. `specdev attest --step NN` lists only suspect links and prints `attest: nothing to attest` when only baseline entries are left. `attest <id>` writes the lock entry of a link that has none; `attest --step` does not. A holder in a closed milestone keeps its marker without error, and `specdev attest` refuses it with E765. The migration pull request cannot merge while an E882 of a step is live (merge mode).

**Promotable**: No (error only).

### E884 MIGRATION_CHANGELOG_SCRIPT_MISSING

**Trigger**: A changelog entry of a version above 1.1.1 (and of `unreleased`) has `migration: {action: auto, kind: mechanical}` and either names no `script`, or names a `script` that no module under `migration/scripts/` defines. Checked by `specdev changelog --validate <version>` and by the toolkit's changelog tests. Printed (run on a copy of the changelog): `E884 Change 126 (fix) of unreleased: migration is `auto` with kind `mechanical` but names no script. Add `script: <script id>`, or mark the entry `kind: none` when no host data is touched.` and `E884 Change 127 (fix) of unreleased: migration names script 'p2_nowhere', which no migration script module of this toolkit defines. Registered scripts: p1_capture, p2_action_ids, ...`. An entry with another kind, or with `action` other than `auto`, is not asked for a script; a kind that is not `mechanical`, `judgement` or `none` is `E520`. Versions up to 1.1.1 are exempt (a released changelog is never edited).

**Resolution**: Add `script: <id>` with the id of a module of `migration/scripts/` (the error lists the registered ids), or set `kind: none` when the entry touches no host data (followed: both findings gone and `specdev changelog --validate unreleased` printed `OK`).

**Promotable**: No (error only).

## Merge and Release Gates (90x / 91x / 92x / 93x)

Five commands print the codes below. `specdev spec-check --merge` runs the merge gate: two checks that plain `spec-check` does not run (`merge-open-items`, `merge-bindings`), so E900 and E901 are findings of that check and E631 and W633 reach it from their own entries. E336 to E338 are reported by every `spec-check` run, merge or not (check `third-party-pins`, step 02's own findings), and by no other check. `specdev release --tag <name>` cuts a release: it refuses a dirty tree, an undeclared tag pattern and a bad tag name (E910, E911, E912), then runs the release gate and writes the annotated tag only when the gate finds no error. The release gate is also what `specdev release prep` lists (it writes no tag) and what the section "Merge-check and release-gate errors" of `specdev status` prints. `specdev release check --stage prod --tag <name>` is the production gate (E921, E923, E924, W934, and E347 / E348 with the owner `release-gate`). `specdev release rollback <tag> --reason <text>` refuses with E911 or E925 to E927. `specdev update` and `init` print W930, W931, W932 and W935 (the host installer). Exit codes: `release`, `release check` and `release rollback` exit 0 when they wrote or passed, 1 when they refused, 2 for a usage error; `update` exits 0 with these warnings, which are never promoted. Every message below was printed by a run on a git copy of the worked example (or of a release-ready copy of it, made by parking every obligation) or on a scratch host, and every Resolution was followed on that copy to the state it states; where a clause could not be followed, it says so.

**Who owns a finding.** The rows are in `tools/error_ownership.json`. E900 and E901 are in the row `merge-gate-failure` (owner `merge-check`). E913 is in `close-gate-failure` (owner `close-gate`: the release gate states the close gate's check again). E914 shares the row of E347 and E348 (owner: the step of the node, which is where `status` groups it). E920, E921, E923, E924, E928, W933, W934, W936, W937 and W938 are in `release-gate-failure` (owner `release-gate`). The usage and refusal codes of the commands (E910, E911, E912, E925, E926, E927) and the installer warnings (W930, W931, W932, W935) have no row: no owner, no node id. E343, E344 and E830 are in `release-gate-failure` too, and E347 / E348 at the production gate carry the owner `release-gate`. The release gate also reports what `spec-check` reports (E608 and the others of its checks), E746 in release mode, E774 for a damaged rollback record and E520 for a spec that does not validate, with the codes and messages of their own entries.

### E900 MERGE_BASE_UNRESOLVED

**Trigger**: `specdev spec-check --merge` cannot name the commit the branch is compared with. It is the one finding of the check `merge-bindings`; the other checks still run. A `--base-ref` that names no commit: `E900 the merge base cannot be resolved: origin/nowhere does not name a commit`. No `--base-ref` in a repository whose default branch is called otherwise (the branch was renamed `trunk`): `E900 the merge base cannot be resolved: no base ref found (origin/main, origin/master, main, master); pass --base-ref`. A full commit id that the clone does not have (the null id a forced push event carries) is not an error: the first parent of `HEAD` is the base, and the check is skipped when the branch closes no milestone. Owner `merge-check`.

**Resolution**: Name the base. Followed on the release-ready copy: `specdev spec-check spec --merge --base-ref main` printed `[SKIP] merge-bindings (this branch closes no milestone with a dev or CI binding)` and no E900; on the renamed copy `--base-ref trunk` printed no E900.

**Promotable**: No (error only).

### E901 MERGE_BINDING_FAILED

**Trigger**: `specdev spec-check --merge` runs the dev and CI bindings of every milestone that the branch closes (its anchor row is `done` on `HEAD` and was not at the base), without recording evidence, and one of them fails: `E901 binding 'ver-password-reset-expired-token' of ms-account-recovery, which this branch closes, failed in this run: exit code 3, its guard matched the output; make the bound command pass or change the binding`. A binding at `staging` or `prod` is not run, and a milestone that was `done` at the base is not run again. Owner `merge-check`.

**Resolution**: Make the bound command pass, or rebind it (`specdev verify bind`). Followed: with the command of the binding replaced by one that prints `expired token 1 passed` and exits 0, the same command printed `[PASS] merge-bindings` and no E901.

**Promotable**: No (error only).

### E910 RELEASE_REPO_DIRTY

**Trigger**: `specdev release --tag <name>` on a tree where `git status --porcelain` lists anything: a changed, a staged or an untracked file that git does not ignore. The tag must name the state that was checked, so nothing is written: `E910 the working tree is not clean (1 path(s): spec/extras/releases/rollback-v1.0.0.json); commit or remove them, so the tag names the state that was checked` (the first three paths are named, then `...`). The records that `release rollback` and `plan record --at-deploy` write are such files until they are committed.

**Resolution**: Commit or remove what the message names. Followed: the rollback record was committed and the same `specdev release --tag v1.1.0` printed `release v1.1.0: annotated tag created on ...`.

**Promotable**: No (error only).

### E911 RELEASE_TAG_PATTERN_UNDECLARED

**Trigger**: A command that needs the pattern of release tags finds none in `spec/common/host_declarations.json`: `specdev release --tag`, `release rollback`, the release gate (`specdev status` prints it under `release-gate`) and the production-verification section of `specdev status` (which prints it as a line starting `not read:`). `E911 the host declares no release_tag_pattern; add one to spec/common/host_declarations.json (a regular expression, for example ^v[0-9]+[.][0-9]+[.][0-9]+$)`. The same commands raise E911 when the declared pattern is not a regular expression: `E911 the release_tag_pattern '<pattern>' is not a regular expression (<the error of the regular expression>); correct it in spec/common/host_declarations.json`. Nothing is written.

**Resolution**: Declare the pattern, or correct the one declared (see [host_declarations.md](host_declarations.md)). Followed: with `{"$schema": "vc:host-declarations", "release_tag_pattern": "^v[0-9]+[.][0-9]+[.][0-9]+$"}` in `spec/common/host_declarations.json` and committed, `specdev release --tag v1.0.0` on the worked example went on to the release gate and printed 82 errors where it had refused with E911 before; the first was E608 (the example has no version stamp), none was E911.

**Promotable**: No (error only).

### E912 RELEASE_TAG_INVALID

**Trigger**: `specdev release --tag <name>` with a name that does not match `release_tag_pattern` (the pattern is searched in the name), is not a name that git accepts for a tag, or exists already. `E912 'banana' does not match the release tag pattern ^v[0-9]+\.[0-9]+\.[0-9]+$; name a tag the pattern accepts`; for a tag that exists: `E912 the tag 'v1.0.0' exists already; a release tag is cut once, name the next one`. Nothing is written.

**Resolution**: Name the next tag the pattern accepts. Followed: after `banana` was refused, `--tag v1.0.0` on the release-ready copy printed `release v1.0.0: annotated tag created on ...`; after the refusal for an existing tag `--tag v1.0.1` did the same.

**Promotable**: No (error only).

### E913 RELEASE_MILESTONE_UNSIGNED

**Trigger**: The release gate finds a milestone whose anchor row says `done` and that has no close record backing it (the record `specdev milestone close` writes, which names the sign-off): `E913 milestone ms-account-recovery is not closed with a close record (status done, no `close` key); `specdev milestone close` did not write this row and the milestone commands refuse a done row (E801): set its status back to `in_progress` and delete its `close` (`specdev json patch` and `specdev json delete` on 16_impl_context.json), then run `specdev milestone sign-off` and `specdev milestone close``. A close record that names no sign-off record gives the second text: `E913 milestone ms-account-recovery has a close record that names no sign-off record (signed_off_by 'a@example.invalid', signoff None); `specdev milestone close` did not write this row and the milestone commands refuse a done row (E801): set its status back to `in_progress` and delete its `close` (`specdev json patch` and `specdev json delete` on 16_impl_context.json), then run `specdev milestone sign-off` and `specdev milestone close``. Both are states only a hand edit leaves: `specdev milestone close` writes the record with its sign-off, and `milestone sign-off` and `milestone close` both refuse a `done` row with E801 (a closed milestone stays closed). A row set to `done` with no `close` key also gives the schema's E520 (`... plan/milestone_index/0: 'close' is a required property`). Owner `close-gate`.

**Resolution**: Reopen the row and close it again with the commands, as the message says. This is the one repair in which a person edits a milestone's status with `specdev json`: the row is one no command wrote, and the milestone commands refuse it. Run on copies of a host whose milestone had been closed by the commands and whose row was then edited into each of the two states: `specdev json patch <host>/spec/16_impl_context.json '.plan.milestone_index[0].status' '"in_progress"'` printed `Updated .plan.milestone_index[0].status in ...`, `specdev json delete <host>/spec/16_impl_context.json '.plan.milestone_index[0].close'` printed `Deleted .plan.milestone_index[0].close in ...` (use the index of the row of the milestone), `specdev milestone sign-off ms-account-recovery` recorded `so-ms-account-recovery-0002` (the first sign-off record stays in `spec/extras/signoff/`), and `specdev milestone close ms-account-recovery` printed `milestone ms-account-recovery: closed`. After a commit, `specdev release --tag ...` printed no E913 and `specdev spec-check` printed what it printed before the row was edited. A person signs off and a person closes: the agent runs neither on its own. If the row was closed by the commands earlier and git still holds that version, `git checkout <the commit that closed it> -- spec/16_impl_context.json` restores the same row, and the same run ended the same way.

**Promotable**: No (error only).

### E914 RELEASE_OBLIGATION_NOT_BUILT

**Trigger**: The release gate finds an obligation that is in scope for this release (scope `in`, or none) and is not built at `ci`: `E914 invariant inv-reset-token-single-use is an obligation of this release and is not built (no counting refinement); build and prove it, or set its scope to later or out with a scope_reason`; the same node gets E348 or E347 for its proof (`E348 invariant inv-reset-token-single-use: its verifier fix-password-reset-reused-token has no binding; bind it with `specdev verify bind fix-password-reset-reused-token --command "<command>" --guard "<regex>"``). A node that only waits for a later stage (its bindings are all at `staging` or `prod`) counts as built here; the production gate holds it to its promise (E924). Owner: the step of the node.

**Resolution**: Build and prove it, or set its scope to `later` or `out` with a reason. Followed on a release-ready copy that had left the invariant in scope: `specdev json patch --id inv-reset-token-single-use .scope_reason '"parked"'`, then `... .scope '"later"'` (a scope other than `in` needs the reason first: E767), then `specdev attest <id> --yes` for the three nodes whose links `specdev stale` listed, and a commit. `specdev release --tag v1.0.0` then printed `release v1.0.0: annotated tag created on ...` with `0 error(s), 8 warning(s), 28 listed`: E914 and E348 were gone and the invariant was one more W933 line.

**Promotable**: No (error only).

### E920 RELEASE_PREVIOUS_UNVERIFIED

**Trigger**: `specdev release --tag` (and `release prep` and `status`, through the release gate) finds that the previous release is not verified in production and that no rollback record waives it. The previous release is the nearest ancestor of `HEAD` whose tag matches the pattern (a tag on `HEAD` itself is not one); its spec is read at its own commit and the evidence from the checkout. Each missing item is named, in one finding: `E920 the previous release v1.0.0 is not verified in production: at-deploy action PWRESET_CONFIRM_EXPIRED_01/a03 has no done record for prod; verify it, or waive it with `specdev release rollback v1.0.0 --reason "..."``. No tag is written. `specdev status` shows the same state under "Production verification" as `not verified (released, awaiting production proof)`; on the commit a release tag points at, the finding says `the release v1.0.0 is not verified in production` (the release is not a previous one there). Owner `release-gate`.

**Resolution**: Verify the release in production, or waive it. Followed both ways on a copy whose first release had one at-deploy action for staging and prod. (1) The deploy jobs' commands, `specdev third-party check --installed tp-argon2=0.41.1 --env prod --tag v1.0.0`, `specdev verify run --all --stage prod --only-stage` and `specdev plan record --at-deploy PWRESET_CONFIRM_EXPIRED_01/a03 --env prod --tag v1.0.0` (printed `recorded dep-0002: ... done at prod`), the evidence committed: `status` then printed `state: verified in production` and `specdev release --tag v1.1.0` tagged. (2) With that record removed and committed, E920 came back; `specdev release rollback v1.0.0 --reason "v1.0.0 never reached production"` wrote `spec/extras/releases/rollback-v1.0.0.json`, the file was committed (before that the cut said E910), and the cut tagged; `status` printed `state: rollback recorded`.

**Promotable**: No (error only).

### E921 PROD_TAG_UNRESOLVED

**Trigger**: `specdev release check --stage prod --tag <name>` where the name is not a tag of this clone (a name that is no commit at all, but also `HEAD`, a branch or a commit id): `E921 'v9.9.9' is not a tag of this clone; fetch the tags (`git fetch --tags`) or name an existing release tag`. Nothing is read further. Owner `release-gate`.

**Resolution**: Fetch the tags or name a tag that exists. Followed with the existing tag: the gate ran (`release check --stage prod v1.0.0 (commit ..., code tree ...): passes`).

**Promotable**: No (error only).

### E923 PROD_DELIVERY_NOT_BUILT

**Trigger**: The production gate finds a delivery obligation of the tag (an in-play obligation of the role `obligation-delivery`, such as a secret) that is not built at staging: `E923 delivery obligation secret-mailrelay-api-key is not built at staging (no verifier proves it); build it before the release is deployed to production`. Owner `release-gate`.

**Resolution**: The spec at the tag is what the gate reads, so the obligation is settled in a new tag: build and prove it, or park it. Followed on a copy: the secret was set to scope `later`, committed and tagged `v1.0.1`; `release check --stage prod --tag v1.0.1` printed `passes`, while the old tag stayed blocked.

**Promotable**: No (error only).

### E924 PROD_RELIEVED_NODE_FAILS

**Trigger**: The production gate finds a node that the release gate let through because its proof waited for staging or production (relieved), and that is not built at staging now: `E924 threat threat-reset-token-replay was relieved at the release gate (its proof waited for a later stage) and is not built at staging (a mitigation is not built); run its staging proof`. The binding of the same node usually also prints E347 (`E347 threat threat-reset-token-replay: binding ver-password-reset-expired-token has no valid evidence (NO_EVIDENCE): ... run `specdev verify run ver-password-reset-expired-token --stage staging``): one run of the binding clears both. Owner `release-gate`.

**Resolution**: Run the staging proof and commit the evidence. Followed: `specdev verify run --all --stage staging --only-stage` printed `2 run, 2 passed, 0 failed`; after the commit E347 and E924 were gone (E923 for the delivery obligation stayed, see its entry).

**Promotable**: No (error only).

### E925 ROLLBACK_TAG_UNKNOWN

**Trigger**: `specdev release rollback <tag> --reason <text>` where the name is not a tag of this clone (it names no commit, or is a branch or a commit id), or does not match the release tag pattern. `E925 'v7.7.7' is not a tag of this clone; fetch the tags (`git fetch --tags`) or name an existing release tag`. Nothing is written.

**Resolution**: Name an existing release tag. Followed: `specdev release rollback v1.0.0 --reason "..."` printed `recorded the rollback of v1.0.0 (.../spec/extras/releases/rollback-v1.0.0.json): its production verification is waived for the next release check` and `the file is written, not committed: commit it through the normal branch`.

**Promotable**: No (error only).

### E926 ROLLBACK_REASON_EMPTY

**Trigger**: `specdev release rollback <tag> --reason " "`: `E926 the rollback reason is blank; say why the release is not verified in production`. Without `--reason` the parser refuses (exit 2: `the following arguments are required: --reason`). Nothing is written.

**Resolution**: Say why. Followed: the same command with the reason `v1.0.0 never reached production` wrote the record (see E925).

**Promotable**: No (error only).

### E927 ROLLBACK_ALREADY_RECORDED

**Trigger**: A rollback record of the tag exists: `E927 a rollback record for 'v1.0.0' exists at /.../spec/extras/releases/rollback-v1.0.0.json; remove it first if it was a mistake`. Nothing is written.

**Resolution**: Remove the record if it was a mistake. Followed: after `git rm` of the file, `specdev release rollback v1.0.0 --reason "second attempt after removal"` printed `recorded the rollback of v1.0.0 (...)`.

**Promotable**: No (error only).

### E928 RELEASE_UNREALISED_DESIGN_MILESTONE

**Trigger**: The release gate finds a design milestone (step 09) that no roadmap milestone (step 14) realises: `E928 design milestone milestone-account-recovery is realised by no roadmap milestone; schedule it into one, or set its scope to later or out with a scope_reason`. Owner `release-gate`.

**Resolution**: Schedule it into a roadmap milestone, or park it. Followed on a release-ready copy whose step 09 milestone scheduled only the NFR: with its `schedules` set back to what a task criterion refines (`specdev json patch spec/09_impl_plan.json '.milestones[0].schedules' '["fr-password-reset", "risk-reset-link-takeover"]'`), the trace lock no longer matches the links: the release gate printed `E762 trace lock entry (milestone-account-recovery, field schedules, target 'nfr-latency-reset-email') has no link any more; remove it with `specdev attest --prune``, and an entry the lock lacks prints `E761 ... the trace lock has no entry for this link` with `specdev attest milestone-account-recovery --yes` as its command. Rebuild the lock with the two commands the findings name, `specdev attest milestone-account-recovery --yes` (for E761) and `specdev attest --prune` (for E762; it takes no `--yes`), commit the lock, and `specdev release --tag v2.0.0` tagged with E928 gone. (E761 and E762 were each run to their own repair; E928, E761 and E762 together were not run in one sequence.)

**Promotable**: No (error only).

### W930 HOST_TEMPLATE_DRIFT

**Trigger**: `specdev update` (and `init`, which runs it) finds a host file at a place the installer owns that is not what it would write, and leaves it as it is. Five shapes, each printed once with the piece's status `drift`. (1) A hand-written toolkit hook in `.pre-commit-config.yaml` outside the marked block: `W930 HOST_TEMPLATE_DRIFT: .pre-commit-config.yaml:21: hook 'spec-check' differs from the template in entry, files, pass_filenames, require_serial; 'specdev update --adopt' replaces it, or replace it by hand with:` and the template lines of the hook, and one more line `template hooks not in the config: dag-lint, extraction-intent-check, ...; 'specdev update --adopt' adds them`. (2) An edited wrapper: `W930 HOST_TEMPLATE_DRIFT: tools/run_specdev.sh:1: tools/run_specdev.sh differs from the toolkit's wrapper; 'specdev update --adopt' rewrites it, or replace it by hand with devspec_toolkit/scripts/templates/run_specdev.sh (venv folder 'devspec_env'):` and a diff. (3) A workflow of the installer's name without its header: `W930 HOST_TEMPLATE_DRIFT: .github/workflows/specdev-merge-check.yml:1: .github/workflows/specdev-merge-check.yml is not the toolkit's (its first line is not '# specdev-managed: merge-check toolkit=1.1.1'), so the merge-check workflow is not installed; move your file aside and run 'specdev update' again (--adopt does not touch workflows)`. (4) A stale link in `.claude/skills` or `.claude/agents`: `W930 HOST_TEMPLATE_DRIFT: .claude/skills/devspec_pr_audit: points to '../../old_tk/.claude/skills/devspec_pr_audit' (expected '../../devspec_toolkit/.claude/skills/devspec_pr_audit'); 'specdev update --force-claude' replaces it`. (5) A real file or folder where a link belongs: `W930 HOST_TEMPLATE_DRIFT: .claude/skills/devspec_pr_audit: is a real file or folder, not a link into the toolkit, so it is left as it is; move it aside and run 'specdev update' to link the toolkit's`. The exit code stays 0 and the warning is never promoted.

**Resolution**: (1) `specdev update --adopt`: the hand-written toolkit hooks were replaced by one marked block at the position of the first of them, every other line of the host kept; the status was `refreshed`, no warning, and a second run said `current`. (2) `--adopt` rewrote the wrapper (`wrappers: refreshed`). (3) Move the file aside and run `update` again: `workflows: created`, and the new file starts with the managed header; `--adopt` left the host's file alone and the warning stayed. (4) `specdev update --force-claude`: `claude-links: refreshed (1 replaced, 16 already in place)`, and the link then pointed at the toolkit. (5) Moving the folder aside and running `update` printed `claude-links: created (1 linked, 16 already in place)`; `--force-claude` never replaces a real file or folder (it printed the same W930 with the folder in place).

**Promotable**: No (warning only; no E counterpart).

### W931 HOST_INSTALL_REFUSED

**Trigger**: The installer cannot do a piece and writes nothing for it; the status is `refused` and the other pieces go on. A spec folder outside a git repository: `W931 HOST_INSTALL_REFUSED: the spec folder is not inside a git repository (pass --git-root to name the host)` (the warning list prints it once; each of the seven pieces still reports `refused` with the same reason, and `--json` carries the finding in each piece). A `.claude/settings.local.json` that is not valid JSON: `W931 HOST_INSTALL_REFUSED: .claude/settings.local.json: .claude/settings.local.json is not valid JSON (Expecting property name enclosed in double quotes, line 1); merge this by hand: {"permissions": {"ask": [...]}}`, with the ten rules in the text; the file is byte for byte as it was. A `permissions` key that is not an object (`null` included) is refused the same way: `W931 HOST_INSTALL_REFUSED: .claude/settings.local.json: 'permissions' in .claude/settings.local.json is not an object; merge this by hand: {"permissions": {"ask": [...]}}`. A damaged managed block in the pre-commit file: `W931 HOST_INSTALL_REFUSED: .pre-commit-config.yaml: the managed block is damaged: expected one '# >>> specdev-managed' line followed by one '# <<< specdev-managed' line`. The other refusals the installer knows (a CRLF pre-commit file, a failed `pre-commit install`, an unwritable file, a link that cannot be made) were not run for this entry; they name the file and one way out. The exit code stays 0.

**Resolution**: Name the host with `--git-root <host root>`: the seven pieces ran (`created`) where the first run had refused all. Fix the settings file (or merge the printed rules by hand) and run `update` again. After the printed rules were merged by hand, the first run printed `ask-rules: refreshed (.claude/settings.local.json excluded from git)` (the refused run never wrote the exclude line; where a global git ignore already covers the file it prints `current (up to date)` at once); after a repair that leaves the rules out (`"permissions": {}`), the first run adds them: `ask-rules: refreshed (10 ask rule(s) added to .claude/settings.local.json)`. The next run prints `ask-rules: current (up to date)` either way. Restore the marker line of the pre-commit block: `pre-commit: current (up to date)`.

**Promotable**: No (warning only; no E counterpart).

### W932 HOST_RETIRED_COMMAND

**Trigger**: `specdev update` finds, in a host's own workflow (`.github/workflows/*.yml` and `*.yaml` without the toolkit's header) or in its `.pre-commit-config.yaml` outside the marked block, a command that 1.2.0 removed or superseded: the four removed commands (`forward-replay-check`, `completeness-check`, `traceability-check`, `matrix`), `validate-all`, which stays a command and is superseded by `spec-check` (as the command after `specdev`, `specdev_tools.cli` or `run_specdev.sh`; a GitHub `matrix:` strategy is not a hit) and any mention of `trace_matrix.json`. One warning per line: `W932 HOST_RETIRED_COMMAND: .github/workflows/spec_validation.yml:21: 'validate-all' is superseded in 1.2.0 by `specdev spec-check` (run it with --merge on a pull request)`; `...:24: 'matrix' was removed in 1.2.0; use `specdev coverage --by fr` for the FR view and `specdev trace --up|--down <id>` for lineage`; `...:24: 'trace_matrix.json' is no longer produced; use `specdev coverage --by fr` for the FR view and `specdev trace --up|--down <id>` for lineage`. Comment lines are skipped. The installer reports and never rewrites the file, and the report does not change a piece's status.

**Resolution**: Edit the host's workflow by hand: replace the command by the one the message names. Not followed for this entry (the scan only reports; no run edited the file): the warning stays until the line is changed.

**Promotable**: No (warning only; no E counterpart).

### W933 RELEASE_SCOPE_LISTED

**Trigger**: The release gate lists a node whose scope is `later` or `out`: it is not part of this release, so it blocks nothing: `W933 scope-item scope-password-reset is scope later and not part of this release; listed, not blocking`. The lines are counted in the summary (`27 listed (not blocking)`), printed after the warnings by `release`, and shown by `status`. Owner `release-gate`.

**Resolution**: None needed. To put the node back in the release set its scope to `in` (it then has to be built and proven, E914).

**Promotable**: No (warning only; no E counterpart).

### W934 PROD_STAGING_SKIPPED

**Trigger**: The production gate finds that the `staging` environment of the tag is scope `out`, so no staging evidence is asked for: `W934 stage staging is skipped: its environment is retired (scope out), so no staging evidence is asked for`. The gate passes (exit 0). A node whose only binding is at `staging` gives E348 instead, because its verifier then has no binding (a host that retires staging rebinds or parks what waited for it). Owner `release-gate`.

**Resolution**: None needed.

**Promotable**: No (warning only; no E counterpart).

### W935 HOST_SETUP_UNDECLARED

**Trigger**: `specdev update` writes the merge-check workflow and `spec/common/host_declarations.json` declares no `setup_command`: `W935 HOST_SETUP_UNDECLARED: spec/common/host_declarations.json: no setup_command is declared, so the workflow runs without a host setup step; declare 'setup_command' in spec/common/host_declarations.json to add one`. The workflow is written without the "Host setup" step.

**Resolution**: Declare the command. Followed: with `{"$schema": "vc:host-declarations", "setup_command": "npm ci"}` in `spec/common/host_declarations.json`, `specdev update spec ... --install-only` printed `workflows: refreshed (rewritten from the template)` and no W935, and the workflow held a "Host setup" step running `npm ci` in both jobs.

**Promotable**: No (warning only; no E counterpart).

### W936 RELEASE_STAGE_SKIPPED

**Trigger**: The release gate finds an environment that is a stage and is scope `out`: its stage is skipped, so nothing waits for it: `W936 stage staging is skipped: its environment is retired (scope out)`. The gate can still pass: the cut printed `release gate: 0 error(s), 9 warning(s), 28 listed (not blocking)` with this line. Owner `release-gate`.

**Resolution**: None needed.

**Promotable**: No (warning only; no E counterpart).

### W937 RELEASE_NO_PREVIOUS

**Trigger**: The release gate finds no earlier tag that matches the release tag pattern, so there is no previous release to verify: `W937 this is the first release: no earlier release tag matches the release tag pattern, so there is nothing to verify`. It is a warning of the first cut; `status` shows it too. Owner `release-gate`.

**Resolution**: None needed: the next cut has a previous release to ask about (E920).

**Promotable**: No (warning only; no E counterpart).

### W938 RELEASE_PREVIOUS_PREDATES_1_2_0

**Trigger**: The previous release was cut from a spec stamped before 1.2.0 (the stamp at its own commit is older than 1.2.0, missing or unreadable), which declared no production bindings or at-deploy actions: `W938 the previous release v1.0.0 predates the 1.2.0 spec, which declared no production bindings or at-deploy actions, so there is nothing to verify`. Run on a copy tagged `v1.0.0` at a spec stamped `1.1.1`: `specdev release --tag v2.0.0` printed it with `0 error(s)` and tagged. `specdev status` on the commit that tag points at calls the release by its own words: `release at HEAD: v1.0.0` and `state: none (this tag predates 1.2.0)` (`previous release: v1.0.0` and `state: none (previous tag predates 1.2.0)` one commit later). Owner `release-gate`.

**Resolution**: None needed.

**Promotable**: No (warning only; no E counterpart).

## Removed Codes

A removed code has no registry entry and no emitter, and its number is not reused. This section has one entry for each code of `REMOVED_CODES` in `tests/unit/core/test_error_code_registry.py` (that test fails if one of them is registered or emitted again), and one for E511, which was removed before 1.0.0 and is not in that list. Each entry says what replaced the code, or, where the changelog says nothing more, what it read.

### W140 SEED_CONTENT_OVERLAP_LOW (removed)

Removed in 1.2.0: `seed-lint` no longer reports it. A seed that no step routes is E747, a route no node uses is E748 and a link to a seed the manifest does not route to the step is E749. (E140 AMBIGUOUS_ALIAS stays.)

### E141 TASK_DEPENDENCY_CYCLE (removed)

Removed in 1.2.0, see E703: a job or task `depends_on` cycle is now reported by the link check (`spec-check`, check `graph`) as E703.

### E142 TECH_STACK_MISMATCH (removed)

Removed in 1.2.0: `tech_stack` is removed from steps 02, 09 and 14 (the technology choices of step 02 are `third_parties[]`), the fields the code read are gone and no emitter is left.

### E511 PLACEHOLDER_SCAN_MISMATCH (removed)

Removed prior to 1.0.0: E511 was redundant with the independent placeholder scan of E510, and the sub-field it read has been removed.

### E535 CONTRADICTORY_OUT_OF_SCOPE_FR (removed)

Removed in 1.2.0 with the traceability closure check: it read `out_of_scope` of step 05, a field the schema no longer has. An API that no node uses is E740.

### E536 CONTRADICTORY_OUT_OF_SCOPE_FR_FIXTURE (removed)

Removed in 1.2.0 with the traceability closure check: it read `targets` and `out_of_scope` of the fixtures, fields the schema no longer has (a fixture names what it proves in `verifies`). A criterion, API, invariant or NFR with no verifier is E743.

### E550 / W550 FORWARD_REPLAY_MISSING / SEMANTIC_COVERAGE_SKIP (removed)

Removed in 1.2.0 with `specdev forward-replay-check`, the only command that wrote them. The replacement for drift is the trace lock: `specdev stale` lists the suspect links and `spec-check` reports them as E763.

### W551 UNDECLARED_SEED (removed)

Removed in 1.2.0: `seed-lint` no longer reports it; seed routing is E747, E748 and E749. (E551 SCHEMA_ENUM_EXTRA stays.)

### E555 SEMANTIC_COVERAGE_REGRESSION (removed)

Removed in 1.2.0 with `specdev forward-replay-check`. A node that was deleted leaves a broken link at each node that held it: E700 from `spec-check` (check `graph`), owned by the step of the holder. (W555 is a different code and stays.)

### E560 / W560 TRACEABILITY_GAP (removed)

Removed in 1.2.0 with the traceability closure check, which read the goals and success metrics of the charter. A charter metric that no node uses is E740; the goals have no check of their own.

### E561 / W561 UNCOVERED_FR (removed)

Removed in 1.2.0 with the traceability closure check. An FR that no task criterion reaches is E566 (owner `step:14`), an FR that no node uses is E740, and `specdev coverage --by fr` lists each FR with the nodes that link it.

### E562 / W562 ORPHAN_MILESTONE (removed)

Removed in 1.2.0 with the traceability closure check: it read `context_path` of the anchor, a field the 1.2.0 anchor row does not have. A milestone plan whose `milestone` names no roadmap milestone is E304.

### E563 / W563 CHECKLIST_ROADMAP_MISMATCH (removed)

Removed in 1.2.0 with the traceability closure check: it read `spec_ref.id` of the checklist items, a field a 1.2.0 plan item does not have. A roadmap task that no plan item realises is E304.

### E564 / W564 UNCOVERED_FR_API (removed)

Removed in 1.2.0 with the traceability closure check: it read `trace` of an API, a field the schema no longer has. An API or an FR that no node uses is E740; `specdev coverage --by fr` lists each FR with the nodes that link it.

### E565 / W565 UNCOVERED_FR_FIXTURE (removed)

Removed in 1.2.0 with the traceability closure check: it read `targets` of the fixtures, a field the schema no longer has. A node that no fixture or job verifies is E743; a fixture that nothing uses is E742.

### W566 / W567 UNCOVERED_FR_MILESTONE / INCOMPLETE_MILESTONE_DECOMPOSITION (removed)

Removed in 1.2.0: the warnings are gone and E566 and E567 remain, now errors computed from the graph (see E566 and E567 above). Their numbers are not reused as W codes.

### E568 / W568 UNCOVERED_CAPABILITY (removed)

Removed in 1.2.0 with the traceability closure check: it read `trace` of a capability, a field the schema no longer has. A capability that no node uses is E740.

### E569 / W569 GOVERNANCE_PR_RULE_UNCOVERED (removed)

Removed in 1.2.0 with the traceability closure check: it read `pr_rules` of step 10, which the rule objects replaced. A rule that no node uses is E740.

### W574 TECH_STACK_COHERENCE_MISMATCH (removed)

Removed in 1.2.0: `tech_stack` is removed from steps 02, 09 and 14 (the technology choices of step 02 are `third_parties[]`), the fields the code read are gone and no emitter is left.

### E575 / W575 IMPL_PLAN_DELIVERABLE_UNCOVERED (removed)

Removed in 1.2.0 with the traceability closure check: it read `deliverables` of step 09 and `fr_refs` of step 14, fields the schemas no longer have. A step 09 milestone schedules the nodes it delivers (`schedules`), and E567 reports a scheduled node that no task criterion refines.

### E576 / W576 TASK_EXECUTION_MISSING (removed)

Removed in 1.2.0 with the traceability closure check: it read `fr_refs` of the step 14 tasks and the step 16b executions, which the 1.2.0 shape no longer has. A roadmap task that no plan item realises is E304.

### E581 / W581 MILESTONE_REF_MISSING (removed)

Removed in 1.2.0, with the pair `W581` to `E581` of `PROMOTABLE_PAIRS` (25 pairs became 23): the fields it read are gone and no emitter is left.

### E582 / W582 UNCOVERED_FR_REVIEW_COVERAGE (removed)

Removed in 1.2.0, with the pair `W582` to `E582` of `PROMOTABLE_PAIRS` (25 pairs became 23): the fields it read are gone and no emitter is left.

### E592 / W592 COVERAGE_THRESHOLD_BREACH / COVERAGE_THRESHOLD_WARN (removed)

Removed in 1.2.0: no percentage threshold is set or checked, and `coverage_thresholds` is gone from `tools/step_order.json`. `specdev coverage` prints the link counts with the ids that are not linked (for example `fr_api_coverage: 1/2 (50%)  unlinked: fr-password-reset-request`; information only), `specdev coverage --by fr` lists each FR with the nodes that link it, and `spec-check` reports the nodes a role rule leaves unlinked as E740 to E745.

### W598 ID_STABILITY_REMOVAL (removed)

Removed in 1.2.0 with `specdev forward-replay-check`. A node that was deleted leaves a broken link at each node that held it: E700 from `spec-check`.

### E604 / W604 TRACE_MATRIX_STALE (removed)

Removed in 1.2.0, see E763: no command writes `extras/trace_matrix.json` and no check compares the age of a stored file with `14_roadmap.json`. An edit to a roadmap node shows in `spec-check` (check `trace-lock`) as E763 on each link whose target, or something above its target, was edited, and `specdev stale` lists those nodes as suspect.

### E301 MISSING_PROOF_CLOSURE (removed)

Removed in 1.2.0 with the plan fields it read (`implementation.status`, an action's `evidence`, `execution.execution_results`): a milestone closes when the close gate finds every criterion in play proven (E811), every plan item executed (E812) and the review verified (E813). `specdev milestone close --check` runs it.

### E302 UNPROVEN_VERIFIED_REVIEW (removed)

Removed in 1.2.0 with `execution.execution_results` and `review.fixture_status`: the proof behind a `verified` verdict is read by the close gate as E811, E812 and E813, not from fields of the review block.

### E305 PLANNED_UNEXECUTED (removed)

Removed in 1.2.0 with `execution.final_status` and `execution.critical_evidence`: a plan item that is not carried out is E812 at the close gate (`specdev plan record` writes the execution record that satisfies it).

### E306 SEMANTIC_REVIEW_FR_MISMATCH (removed)

Removed in 1.2.0: `review.semantic_review.fr_coverage` is removed from the plan schema, so there is no `fr_id` left to check.

### E307 BEHAVIOR_VALIDATION_PAIRING (removed)

Removed in 1.2.0: a plan item stores no object `spec_ref`, which the pairing read, and no rule of the new shape replaces it (a plan item `realises` task criteria, and E304 and E810 check that each one is realised).

### W599 EVIDENCE_TOO_SHORT (removed)

Removed in 1.2.0 with the action `evidence` field: the proof of an action is an execution record (`specdev plan record`) or the evidence record of a run (`specdev verify run`).

### W600 VERIFIED_ACTION_NO_EVIDENCE (removed)

Removed in 1.2.0 with the action `evidence` field (see W599).

### W601 EVIDENCE_NO_ARTIFACT_REF (removed)

Removed in 1.2.0 with the action `evidence` field (see W599).

### W602 / W605 TECH_STACK_02_MISMATCH / TECH_STACK_02_MISSING (removed)

Removed in 1.2.0: `tech_stack` is removed from steps 02, 09 and 14 (the technology choices of step 02 are `third_parties[]`), the fields the code read are gone and no emitter is left.

### W607 ANCHOR_CONTEXT_PATH_MISSING (removed)

Removed in 1.2.0: the step 16 anchor no longer emits W607 or W612. A plan file with no `milestone` key is skipped with W608, a plan whose `milestone` no anchor row is about is skipped with W611, and W610 pairs a plan with its row through `milestone`.

### W612 ANCHOR_PHANTOM_MILESTONE (removed)

Removed in 1.2.0 with W607: the step 16 anchor no longer emits it (see W607 above for what skips a plan file now).

### W616 PAUSED_OR_CANCELLED_ITEM_MARKED_VERIFIED (removed)

Removed in 1.2.0: the fields it read are gone and no emitter is left.

### E573 / W573 ASSUMPTION_UNBOUND_ID (removed)

Removed in 1.2.0. It reported an id-like word in an assumption that names no node; no check reports that any more (it is a review item). An id in an assumption that does name a node is E752 (node id in prose).

### E594 / W594 CONTENT_DERIVATION_LOW_OVERLAP (removed)

Removed in 1.2.0: derivation is stated by `derives_from` links and checked by the graph; the token-overlap heuristic read nine hand-listed text keys.

### E541 UNBOUND_CANONICAL_TERM (removed)

Removed in 1.2.0. It reported a text field that mentions a glossary term without a `*_ref` beside it. In 1.2.0 a term is used by its label and no node links to it; a term that no node uses is E741.

## Exception Classes

### SubmoduleDetectionError

**Module**: `specdev_tools.core.errors`

**Raised when**: The toolkit cannot detect the git root in a submodule deployment.

**Common triggers**:
- Running from a detached HEAD state in the submodule
- `--repo-root` pointing to the wrong directory

**Resolution**: Pass `--git-root` pointing to the host repo's git root, and `--spec-root` pointing to the spec directory.

### SchemaRegistryError

**Module**: `specdev_tools.core.errors`

**Raised when**: A schema URI cannot be resolved from `tools/schema_registry.json`.

**Common triggers**:
- Missing entry in `tools/schema_registry.json`
- `--repo-root` not pointing to the toolkit directory
- Schema file referenced in the registry doesn't exist on disk

**Resolution**: Check `tools/schema_registry.json` for the expected URI mapping and verify `--repo-root` points to the devspec_toolkit directory.
