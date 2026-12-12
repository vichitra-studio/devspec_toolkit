"""Central validation orchestrator for the DevSpec Toolkit.

This module is intentionally the single entry point for both single-file
(``validate_file``) and full-directory (``validate_dir``) validation.
``validate_dir`` further orchestrates quality lint, canonical integrity,
dependency-order, extraction-intent, and prompt-schema-sync
checks.  A future refactor could split ``validate_dir`` into a dedicated
``orchestrator.py`` module (see AUDIT-004).
"""
from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable

# Kept as the patch-target anchor for test_validate_file_runtime_error_is_not_misclassified_as_ref_resolution (patches validate.Draft202012Validator.iter_errors); do not remove.
from jsonschema import Draft202012Validator
from ..core.schema_validate import (
    jq_path_of,
    validate_data_against_schema,
    SchemaBootstrapError,
    SchemaNotFoundError,
    SchemaDecodeError,
    SchemaReferencingError,
    SchemaRuntimeError,
)
from ..canonical.integrity import validate_canonical_integrity, validate_canonical_integrity_file
from ..canonical.lint import is_checked_by_the_canon_lint, lint_canon_dirs
from .dependency_order_lint import lint_dependency_order
from .extraction_intent_check import check_extraction_intent
from .hallucination_lint import lint_hallucinations
from .linter_utils import build_lint_graph
from .check_registry import graph_for_checks
from .spec_check import lock_link_findings
from ..generation.prompt_schema_sync import run_prompt_schema_sync
from ..core.config import get_config, reset_config
from ..core.errors import ERROR_CODES, PROMOTABLE_PAIRS, SpecError, make_error
from ..core.host_schemas import (
    PROJECT_CANON_DIR_NAME, SCHEMA_SUFFIX, is_file_of_the_folder, project_canon_of_file, schema_uri_problem, spec_root_for,
)
from ..core.loaders import iter_spec_artifacts, load_json_artifact
from ..core.registry import get_shared_registry
from ..graph.build import build_file_graph
from ..graph.gitview import host_root_of, relative_inside
from ..graph.ids import check_unique_ids
from ..graph.kinds import KindRegistryError
from .spec_quality_lint import lint_spec_quality, lint_spec_quality_file
from .validators import (
    step_02,
    step_03,
    step_04,
    step_05,
    step_06,
    step_07,
    step_08,
    step_09,
    step_10,
    step_11,
    step_12,
    step_13,
    step_14,
    step_15,
    step_16a,
    step_16c,
    step_16_anchor,
)


from ..core.step_paths import EXTENSION_STEP, get_step_from_path, is_extension_file, refine_impl_context_substep, spec_folder_of
from .validators.step_13 import (
    data_file_errors, folder_errors_of_a_walk, has_no_schema_file, is_left_at_the_old_place, schema_file_errors, stack_short_errors,
)
from .validators.step_16 import is_legacy_closed_plan


def _duplicate_id_errors(repo_root: str, path: str, data: dict[str, Any]) -> list[SpecError]:
    """E704 for an id defined twice inside the file *path*; nothing when the toolkit has no usable registry."""
    try:
        return check_unique_ids(build_file_graph(path, repo_root, data))
    except KindRegistryError:
        return []


def validate_file(
    repo_root: str,
    path: str,
    include_quality_lint: bool = True,
    include_canonical_integrity: bool = True,
    project_canon_dir: str | None = None,
    git_root: str | None = None,
    spec_root: str | None = None,
    include_id_slice: bool = True,
    schema_spec_root: str | None = None,
) -> list[SpecError]:
    """Validate one spec file: schema, deep per-step checks and, by default, duplicate ids inside the file (E704).

    ``include_id_slice=False`` drops the duplicate-id check; ``spec-check`` passes it because its ``graph`` check
    covers the same duplicates across all files.

    ``schema_spec_root`` is the spec folder *path* belongs to, from a caller that validates a whole folder and so
    knows it whether or not ``--spec-root`` was given (``spec_root`` stays what the per-step checks have always been
    handed).  The folder's extension schemas (``extensions/*.schema.json``, ``core/host_schemas.py``) are known beside
    the toolkit's, and the step-13 manifest is compared with the folder's files.  Default: ``spec_root``; with neither,
    a file of an ``extensions`` folder belongs to the folder above it (``spec_root_for``, the path alone).  With the
    spec folder known, the place of a file says whether it is a file of the extensions folder, and so step 13's
    (``step_paths.is_extension_file``).
    The data file of an extension is judged by the schema its file name gives and by no other, and that schema judges
    no other file (``schema_uri_problem``).  A schema file of the ``extensions`` folder is no spec artifact: the answer
    for it is what the folder check says of that file (``step_13.schema_file_errors``).  For a caller that validates
    the whole folder (``schema_spec_root`` given) a data file that no entry of the manifest declares, or whose schema
    file is refused, is not judged either: the one finding of the folder check is the answer (``step_13.data_file_errors``).
    """
    # The file as its findings name it: relative to the spec folder in a walk of the folder, as the ``file`` of a finding
    # is (DEVSPEC-345: no absolute path of the host in the output); asked about the file alone, as the caller named it
    # (DEVSPEC-363: ``specdev validate <file>`` passes the path as typed).  The file is read by its absolute path.
    given, path = path, os.path.abspath(path)
    known_root = schema_spec_root or spec_root
    host_root = spec_root_for(path, known_root)
    relative = relative_inside(host_root, path) if host_root else None
    named = (relative if schema_spec_root is not None else None) or given
    project_canon_dir = project_canon_of_file(path, known_root, project_canon_dir)
    try:
        get_shared_registry(repo_root)  # bootstrap probe — fires schema_registry_bootstrap_failed before the helper
    except (OSError, json.JSONDecodeError, ValueError, TypeError) as e:
        return [make_error("E520", f"{named}: schema_registry_bootstrap_failed detail={str(e)}")]
    if is_file_of_the_folder(path, known_root) and os.path.isfile(path):
        if path.endswith(SCHEMA_SUFFIX):
            return schema_file_errors(repo_root, host_root, os.path.basename(path))
        # In a walk of the folder the folder check answers for a file no entry declares and for the data file of a
        # refused schema (one finding each); asked about the file alone, its own checks answer as they always did.
        spoken_for = data_file_errors(repo_root, host_root, os.path.basename(path)) if schema_spec_root is not None else []
        if spoken_for:
            return spoken_for
    if schema_spec_root is not None and is_left_at_the_old_place(schema_spec_root, path):
        return []  # in a walk of the folder the manifest's entry says the move of this file (DEVSPEC-340), once
    if schema_spec_root is not None and has_no_schema_file(schema_spec_root, path):
        return []  # in a walk of the folder the manifest's entry says its schema file is missing, once
    if schema_spec_root is not None and is_checked_by_the_canon_lint(os.path.join(schema_spec_root, PROJECT_CANON_DIR_NAME), path):
        return []  # in a walk of the folder the canon lint, which checks this file against its schema, says what is wrong, once
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return [
                make_error(
                    "E520",
                    f"{named}: invalid_document_root_type "
                    f"expected=object got={type(data).__name__}",
                )
            ]

        mismatch = schema_uri_problem(path, data, known_root)
        if mismatch:
            return [make_error("E520", f"{named}: {mismatch}")]

        schema_uri = data.get("$schema")
        if schema_uri is None:
            return [make_error("E520", f"{named}: missing_schema_uri")]
        if not isinstance(schema_uri, str):
            return [
                make_error(
                    "E520",
                    f"{named}: invalid_schema_uri_type "
                    f"expected=str got={type(schema_uri).__name__}",
                )
            ]
        schema_uri = schema_uri.strip()
        if not schema_uri:
            return [make_error("E520", f"{named}: missing_schema_uri")]

        try:
            raw_errors = validate_data_against_schema(repo_root, data, host_root)
        except SchemaBootstrapError as e:
            # TOCTOU / reordering defence: helper's own bootstrap failed after the
            # probe above succeeded.  Emit the byte-identical message the probe would
            # have emitted so callers see a consistent schema_registry_bootstrap_failed
            # signal regardless of which bootstrap fires.
            return [make_error("E520", f"{named}: schema_registry_bootstrap_failed detail={str(e.original)}")]
        except SchemaNotFoundError as e:
            return [make_error("E520", f"{named}: schema_not_found uri={e.uri} detail={e.detail}")]
        except SchemaDecodeError as e:
            return [make_error("E520", f"{named}: schema_json_decode_failed uri={e.uri} detail={e.detail}")]
        except SchemaReferencingError as e:
            return [make_error("E520", f"{named}: schema_reference_resolution_failed {str(e.original)}")]
        except SchemaRuntimeError as e:
            if isinstance(e.original, RecursionError) and schema_spec_root is not None and is_file_of_the_folder(path, known_root):
                return stack_short_errors(repo_root, host_root, os.path.basename(path))  # this call's stack, not the file
            return [make_error("E521", f"{named}: schema_validation_runtime_error {type(e.original).__name__}: {str(e.original)}")]

        # Sort by path tuple for deterministic ordering (mirrors the original
        # sorted(v.iter_errors(...), key=lambda e: e.path) call).
        errors = sorted(raw_errors, key=lambda t: t[0])

        # Resolve step once — use content-based refinement for impl_context/
        # artifacts so the 16c validator actually runs during
        # validate_file (path-only routing always yielded "16a").
        step = refine_impl_context_substep(get_step_from_path(path, known_root), data)
        # Ruling L2: a plan of a legacy-closed milestone keeps its 1.1.1 shape as history, so the schema does not judge it.
        if step in ("16a", "16c") and is_legacy_closed_plan(path, spec_root):
            errors = []

        # Enhance error messages with context
        enhanced_errors: list[SpecError] = []
        for path_tuple, message in errors:
            error_msg = f"{named}:{'/'.join(map(str, path_tuple))}: {message}"

            # Add context about what to do next
            if step != "unknown":
                prompt_path = f"prompts/prompt_{step}*.md"
                error_msg += f"\n  See: {prompt_path} for guidance on requirements"

            enhanced_errors.append(make_error("E520", error_msg, jq_path=jq_path_of(path_tuple)))

        # A file of the extensions folder belongs to step 13, but the deep checks of that step read the manifest: they run on it alone.
        deep_errors = [] if is_extension_file(path, known_root) else _run_deep_validation(
            step, data, repo_root, path, git_root=git_root, spec_root=spec_root, schema_spec_root=host_root,
        )
        if deep_errors:
            # The manifest's findings about an entry or a file keep their place: the step gate tells them apart by it.
            # A finding about a file of the folder is that file's and names it: it is said in its own words, the same
            # whichever file the check ran on (the manifest, the file itself) and whoever says it (the graph too).
            # Every other finding of the manifest names it relative to the spec folder, as a finding of a file of the folder does.
            place_kept = step == EXTENSION_STEP
            deep_named = (relative or path) if place_kept else named
            for de in deep_errors:
                enhanced_errors.append(
                    SpecError(
                        code=de.code, message=de.message if place_kept and de.file is not None else f"{deep_named}: {de.message}", path=de.path,
                        jq_path=de.jq_path if place_kept else None, node_id=de.node_id if place_kept else None,
                        file=de.file,
                    )
                )

        if include_quality_lint and not (known_root is not None and is_extension_file(path, known_root)):
            quality_errors = lint_spec_quality_file(path, spec_dir=os.path.dirname(path))
            if quality_errors:
                enhanced_errors.extend(quality_errors)
        if include_canonical_integrity:
            canonical_errors = validate_canonical_integrity_file(
                repo_root,
                path,
                enforce_unresolved_semantics=False,
                require_manifest_schema_registration=True,
                project_canon_dir=project_canon_dir,
                spec_root=host_root,
                name_root=host_root_of(host_root or spec_folder_of(path), git_root),
            )
            if canonical_errors:
                enhanced_errors.extend(canonical_errors)

        if include_id_slice:
            enhanced_errors.extend(_duplicate_id_errors(repo_root, path, data))

        # W->E promotion for single-file validation (mirrors validate_dir logic)
        enhanced_errors = _apply_we_promotion(enhanced_errors)

        return enhanced_errors
    except FileNotFoundError as e:
        return [make_error("E520", f"{named}: input_file_not_found detail={str(e)}")]
    except (OSError, json.JSONDecodeError, ValueError, KeyError, AttributeError, TypeError) as e:
        return [make_error("E520", f"{named}: validation_input_error {type(e).__name__}: {str(e)}")]

def validate_dir(repo_root: str, spec_dir: str, project_canon_dir: str | None = None, git_root: str | None = None, spec_root: str | None = None) -> list[SpecError]:
    # Reset config to pick up any env var changes since last call
    reset_config()
    # Early exit: no JSON spec artifacts anywhere under spec_dir means nothing
    # to validate.  Use ``iter_spec_artifacts`` so the guard matches the main
    # walk's exclusion rules (``samples/``, ``extras/``, ``migration_backups/``)
    # and — critically — recurses into ``impl_context/``.  A flat
    # ``os.listdir`` guard would short-circuit on any host repo whose only
    # spec artifacts are per-milestone plans inside ``impl_context/``.
    if os.path.isdir(spec_dir) and next(iter_spec_artifacts(spec_dir), None) is None:
        import sys as _sys
        print(f"specdev: {spec_dir} contains no .json files; nothing to validate.", file=_sys.stderr)
        return []

    known_root = spec_root or spec_dir  # the spec folder is the one the command is told: --spec-root, else the folder it was handed
    failures: list[SpecError] = []
    # Surface (once per run) any SPECDEV_PROMOTE_CODES entries that will be
    # silently ignored because they are not promotable.
    _warn_ignored_promote_codes()
    canonical_preflight_errors: list[SpecError] = list(
        dict.fromkeys(
            lint_canon_dirs(
                repo_root,
                project_canon_dir=project_canon_dir,
                require_manifest_schema_registration=True,
                name_root=host_root_of(known_root, git_root),
            )
        )
    )
    if _has_canonical_bootstrap_failure(canonical_preflight_errors):
        return canonical_preflight_errors

    for file_path in iter_spec_artifacts(spec_dir):
        failures.extend(
            validate_file(
                repo_root,
                file_path,
                include_quality_lint=False,
                include_canonical_integrity=False,
                git_root=git_root,
                spec_root=spec_root,
                schema_spec_root=known_root,
            )
        )
    failures.extend(folder_errors_of_a_walk(repo_root, spec_dir, known_root))

    lint_graph = build_lint_graph(spec_dir, repo_root)
    failures.extend(lint_spec_quality(spec_dir, graph=lint_graph, spec_root=known_root))
    if canonical_preflight_errors:
        failures.extend(canonical_preflight_errors)
    else:
        failures.extend(
            lint_hallucinations(
                spec_dir,
                repo_root=repo_root,
                require_canon_dir=True,
                require_manifest_schema_registration=True,
                project_canon_dir=project_canon_dir,
                git_root=git_root,
                graph=lint_graph,
            )
        )
        failures.extend(
            validate_canonical_integrity(
                repo_root,
                spec_dir,
                require_manifest_schema_registration=True,
                project_canon_dir=project_canon_dir,
                spec_root=known_root,
                extension_schema_errors=False,
                name_root=host_root_of(known_root, git_root),
            )
        )

    root = Path(os.path.abspath(repo_root))
    failures.extend(
        lock_link_findings(
            graph_for_checks(repo_root, spec_dir, spec_root, lint_graph),
            spec_root or spec_dir,
            repo_root,
            host_root_of(spec_root or spec_dir, git_root),
        )
    )
    if (root / "tools" / "step_order.json").exists() and (root / "prompts").exists():
        failures.extend(lint_dependency_order(repo_root))
        # R9/T26: Extraction intent validation (prompts vs step_order.json)
        failures.extend(check_extraction_intent(repo_root))

    # Prompt-schema sync validation
    failures.extend(run_prompt_schema_sync(repo_root))

    failures = _apply_we_promotion(failures)

    return failures


def _warn_ignored_promote_codes() -> None:
    """Warn (to stderr) when SPECDEV_PROMOTE_CODES lists codes that will be ignored.

    A code in SPECDEV_PROMOTE_CODES that is not in PROMOTABLE_PAIRS is silently
    dropped by the promotion intersection. Surface it so a CI author who, e.g.,
    sets ``SPECDEV_PROMOTE_CODES=W597`` (a valid but non-promotable code) or a
    typo is not left believing a promotion took effect. Only meaningful when
    SPECDEV_WARNINGS_AS_ERRORS is off — when it is on, promote_codes is ignored
    wholesale and a per-code warning would mislead.
    """
    cfg = get_config()
    if cfg.warnings_as_errors or not cfg.promote_codes:
        return
    ignored = set(cfg.promote_codes) - set(PROMOTABLE_PAIRS.keys())
    if not ignored:
        return
    import sys as _sys
    for code in sorted(ignored):
        if code not in ERROR_CODES:
            print(
                f"specdev: SPECDEV_PROMOTE_CODES contains unrecognised code "
                f"{code!r}; it will be ignored.",
                file=_sys.stderr,
            )
        else:
            print(
                f"specdev: SPECDEV_PROMOTE_CODES contains {code} "
                f"({ERROR_CODES[code]}) which is not a promotable code; "
                f"it will be ignored.",
                file=_sys.stderr,
            )


def _apply_we_promotion(failures: list[SpecError]) -> list[SpecError]:
    """Apply W->E code promotion and dedup to a list of SpecError objects.

    Uses field-based code swapping instead of regex, which is both more
    correct and more efficient.
    """
    cfg = get_config()
    warn_as_error = cfg.warnings_as_errors
    promote_codes_cfg = cfg.promote_codes

    if warn_as_error:
        codes_to_promote = set(PROMOTABLE_PAIRS.keys())
    elif promote_codes_cfg:
        codes_to_promote = set(promote_codes_cfg) & set(PROMOTABLE_PAIRS.keys())
    else:
        codes_to_promote = set()

    promoted: list[SpecError] = []
    for err in failures:
        if err.code in codes_to_promote:
            new_code = PROMOTABLE_PAIRS[err.code]
            promoted.append(replace(err, code=new_code))
        else:
            promoted.append(err)

    # Dedup preserving order
    seen: set[tuple[str, str, str | None]] = set()
    deduped: list[SpecError] = []
    for err in promoted:
        key = (err.code, err.message, err.path)
        if key not in seen:
            seen.add(key)
            deduped.append(err)

    # Drop redundant W-codes when NOT in full warn-as-error mode.
    # In partial-promotion mode, non-promoted W-codes that happen to have
    # a matching E-code counterpart already present should still be cleaned up.
    if not warn_as_error:
        e_messages: set[tuple[str, str, str | None]] = {
            (err.code, err.message, err.path)
            for err in deduped
            if err.code.startswith("E")
        }
        deduped = [
            err for err in deduped
            if not (
                err.code.startswith("W")
                and err.code in PROMOTABLE_PAIRS
                and (PROMOTABLE_PAIRS[err.code], err.message, err.path) in e_messages
            )
        ]

    return deduped


def _has_canonical_bootstrap_failure(errors: list[SpecError]) -> bool:
    bootstrap_tokens = (
        "missing_schema_registry",
        "schema_uri_not_registered",
        "schema_registry_bootstrap_failed",
    )
    return any(any(token in e.message for token in bootstrap_tokens) for e in errors)


def _load_nfrs_data(repo_root: str, file_path: str) -> dict[str, Any] | None:
    """Load full NFR data dict (not just IDs) for step_03 cross-ref validation.

    Cannot use ``load_upstream_ids`` because step_03 needs the entire JSON dict,
    not a set of IDs (AUDIT-019).

    Search order mirrors ``_load_roadmap`` / ``_find_seed_manifest``: when the
    artifact lives inside ``impl_context/``, 07_nfrs.json is at the spec root
    (parent), not in the same directory as the plan."""
    artifact_dir = os.path.dirname(file_path) if file_path else ""
    search_dirs = [artifact_dir]
    if os.path.basename(artifact_dir) == "impl_context":
        search_dirs.append(os.path.dirname(artifact_dir))
    search_dirs.append(os.path.join(repo_root, "spec"))
    for d in search_dirs:
        if not d or not os.path.isdir(d):
            continue
        for fn in os.listdir(d):
            if fn.startswith("07_") and fn.endswith(".json"):
                data = load_json_artifact(os.path.join(d, fn))
                if data:
                    return data
    return None


def _build_validation_context(
    repo_root: str,
    path: str,
    git_root: str | None = None,
    spec_root: str | None = None,
) -> dict[str, Any]:
    # Prefer an explicitly supplied spec_root (e.g. from --spec-root CLI arg).
    # Fall back to deriving from git_root so callers that only pass --git-root work.
    effective_spec_root: str | None = spec_root or (os.path.join(git_root, "spec") if git_root else None)
    return {
        "artifact_path": path,
        "spec_root": effective_spec_root,
        "nfrs_data": _load_nfrs_data(repo_root, path),
    }


DeepValidator = Callable[[dict[str, Any], str, dict[str, Any]], list[SpecError]]


# Hardcoded step→validator mapping.  A future enhancement could auto-discover
# validators via an entry-point or a naming convention scan of the validators/
# package, but the explicit dict keeps startup predictable and avoids import
# side-effects.  See AUDIT-043 for the auto-discovery proposal.
DEEP_VALIDATORS: dict[str, DeepValidator] = {
    "02": lambda instance, root, ctx: step_02.validate_step_02(instance, root, ctx.get("spec_root"), ctx.get("artifact_path")),
    "03": lambda instance, root, ctx: step_03.validate_step_03(
        instance,
        root,
        ctx.get("nfrs_data"),
    ),
    "04": lambda instance, root, ctx: step_04.validate_step_04(instance, root, ctx.get("spec_root")),
    "05": lambda instance, root, ctx: step_05.validate_step_05(instance, root, ctx.get("spec_root")),
    "06": lambda instance, root, ctx: step_06.validate_step_06(instance, root, ctx.get("spec_root")),
    "07": lambda instance, root, ctx: step_07.validate_step_07(instance, root, ctx.get("spec_root")),
    "08": lambda instance, root, ctx: step_08.validate_step_08(instance, root, ctx.get("spec_root")),
    "09": lambda instance, root, ctx: step_09.validate_step_09(instance, root, ctx.get("spec_root")),
    "10": lambda instance, root, ctx: step_10.validate_step_10(instance, root),
    "11": lambda instance, root, ctx: step_11.validate_step_11(instance, root, ctx.get("artifact_path")),
    "12": lambda instance, root, ctx: step_12.validate_step_12(instance, root, ctx.get("spec_root")),
    "13": lambda instance, root, ctx: step_13.validate_step_13(instance, root, ctx.get("schema_spec_root")),
    "14": lambda instance, root, ctx: step_14.validate_step_14(instance),
    "15": lambda instance, root, ctx: step_15.validate_step_15(instance, root, ctx.get("spec_root")),
    # "16" → Trinity Anchor validator (spec/16_impl_context.json, not in impl_context/).
    # "16a" / "16c" → both live under spec/impl_context/ and initially land on "16a" via path regex.
    #   refine_impl_context_substep(step, data) (core/step_paths.py) then promotes a plan with a non-empty
    #   review.verdict to "16c"; chain-up inside the validators (16c→16a→base) preserves the earlier checks.
    # "16b" is a pipeline step of tools/step_order.json that has no validator of its own (a coder's output is an
    #   execution record, not a file).  Its entry maps the step to the 16a checks; nothing routes a file to "16b"
    #   (core/step_paths.py), so `validate_file` does not reach it.
    "16": lambda instance, root, ctx: step_16_anchor.validate_step_16_anchor(instance, root, ctx.get("artifact_path")),
    "16a": lambda instance, root, ctx: step_16a.validate_step_16a(instance, root, ctx.get("artifact_path"), ctx.get("spec_root")),
    "16b": lambda instance, root, ctx: step_16a.validate_step_16a(instance, root, ctx.get("artifact_path"), ctx.get("spec_root")),
    "16c": lambda instance, root, ctx: step_16c.validate_step_16c(instance, root, ctx.get("artifact_path"), ctx.get("spec_root")),
}


def _run_deep_validation(
    step: str,
    data: dict,
    repo_root: str,
    path: str,
    git_root: str | None = None,
    spec_root: str | None = None,
    schema_spec_root: str | None = None,
) -> list[SpecError]:
    validator = DEEP_VALIDATORS.get(step)
    if validator is None or not isinstance(data, dict):  # a non-object document is reported by the schema
        return []
    context = _build_validation_context(repo_root, path, git_root=git_root, spec_root=spec_root)
    # The spec folder the file is known to belong to (``validate_file``); ``None`` for a file validated alone, whose
    # manifest is then not compared with any folder.  Not ``spec_root``: that one is guessed from ``git_root`` too.
    context = {**context, "schema_spec_root": schema_spec_root}
    try:
        return validator(data, repo_root, context)
    except Exception as e:
        return [make_error("E521", f"Deep Validation Critical Error: {str(e)}")]
