from __future__ import annotations

import os
import re
from typing import Any, Optional

from referencing.exceptions import CannotDetermineSpecification

from ...core.host_schemas import (
    DATA_SUFFIX,
    SCHEMA_SUFFIX,
    HostSchemas,
    RefReader,
    data_file_of,
    extension_id_of,
    find_host_schemas,
    refused_schema_text,
    schema_file_of,
    stem_of,
    uri_of,
)
from ...core.loaders import read_json_object
from ...core.registry import SchemaRegistry, get_shared_registry
from ...core.schema_nav import effective_schema
from ...core.scope_helpers import as_list, dict_items
from ...core.errors import make_error, SpecError
from ...core.step_paths import EXTENSION_STEP, EXTENSIONS_DIR_NAME, same_folder
from ...graph.host_kinds import require_host_kinds
from ...graph.kinds import HostKindsNotChecked, HostKindsRefused
from ...graph.ownership import stamp_file_owner


# Valid section name patterns: numeric step prefix (00_*, 16a_*) OR any
# domain-style identifier (tables, indexes, my-section, etc.).  The original
# strict pattern r"^[0-9]{2}[a-z]?_" incorrectly rejected non-numeric section
# names used by domain-specific schemas.
_STEP_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")
_MANIFEST_NAME = "13_extension_manifest.json"
_FILE_NAMING = f"an extension's files are named ext_NN_<topic>{SCHEMA_SUFFIX} and ext_NN_<topic>{DATA_SUFFIX}"


def validate_step_13(instance: dict[str, Any], toolkit_root: str, spec_root: Optional[str] = None) -> list[SpecError]:
    """The deep checks of the extension manifest *instance*.

    *spec_root* is the spec folder the manifest is known to belong to.  With it, each declared extension is compared
    with the folder's ``extensions/`` files: its schema and its data file exist, the schema is a JSON Schema with the
    ``$id`` its file name gives, it declares each name of ``required_schema_sections``, and no file of the folder is
    left undeclared.  Without it (a manifest validated alone) no file is looked for.

    A finding about an entry carries the entry's place (``jq_path`` ``.extensions[i]``) and its extension id
    (``node_id``: an entry is a node); a finding about a file of the folder carries the file (``path``, relative to the
    spec folder).  The step gate tells two findings of one code apart by these and not by their text.
    """
    errors: list[SpecError] = []
    extensions = as_list(instance.get("extensions"))
    for ext in dict_items(extensions):
        ext_id = ext.get("extension_id")

        # required_schema_sections must be present and non-empty
        sections = ext.get("required_schema_sections")
        if not sections:
            errors.append(make_error("E520", f"Extension '{ext_id}' missing required_schema_sections"))
        elif isinstance(sections, list):
            for j, section in enumerate(sections):
                if isinstance(section, str) and not _STEP_PATTERN.match(section):
                    errors.append(
                        make_error("E320", f"Extension '{ext_id}' required_schema_sections[{j}] "
                        f"'{section}' is not a valid identifier (must start with alphanumeric, only alphanumeric/underscore/hyphen allowed)")
                    )

        # Justification must be non-empty
        justification = ext.get("justification")
        if not justification or (isinstance(justification, str) and not justification.strip()):
            errors.append(
                make_error("E320", f"Extension '{ext_id}' missing or empty justification")
            )

    if spec_root:
        errors.extend(_extension_file_errors(extensions, toolkit_root, spec_root))
    return errors


def _extension_file_errors(extensions: list[Any], toolkit_root: str, spec_root: str) -> list[SpecError]:
    """The manifest's entries against the files of ``<spec_root>/extensions``.

    E520 for a file that is missing, refused or undeclared; E320 for a section the schema does not declare.
    """
    try:
        toolkit = get_shared_registry(toolkit_root)
        registry = get_shared_registry(toolkit_root, spec_root)
    except (OSError, ValueError, TypeError):  # the toolkit's own registry cannot be read: every file reports that
        return []
    found = find_host_schemas(spec_root, toolkit.store)
    errors: list[SpecError] = []
    declared: set[str] = set()
    for index, ext in enumerate(extensions):
        ext_id = ext.get("extension_id") if isinstance(ext, dict) else None
        if not isinstance(ext_id, str) or extension_id_of(stem_of(ext_id) + DATA_SUFFIX) != ext_id:
            continue  # not an extension id: the schema of the manifest reports it, and no file can be named for it
        declared.add(ext_id)
        place = {"jq_path": f".extensions[{index}]", "node_id": ext_id}
        schema_name = stem_of(ext_id) + SCHEMA_SUFFIX
        if schema_name not in found.schema_files:
            errors.append(make_error(
                "E520",
                f"Extension '{ext_id}' has no schema: expected {schema_file_of(ext_id)} "
                f"(a JSON Schema whose \"$id\" is \"{uri_of(ext_id)}\")",
                **place,
            ))
        elif uri_of(ext_id) in found.accepted:
            errors.extend(_section_errors(ext, found, registry, place))
        if stem_of(ext_id) + DATA_SUFFIX not in found.data_files:
            errors.append(make_error(
                "E520",
                f"Extension '{ext_id}' has no file: expected {data_file_of(ext_id)} "
                f"(its \"$schema\" is \"{uri_of(ext_id)}\"){_left_at_the_old_place(spec_root, ext_id)}",
                **place,
            ))
    for name, reason in found.refused.items():
        errors.append(_refused_schema_error(name, reason))
    for name in (*found.schema_files, *found.data_files):
        if extension_id_of(name) not in declared:
            errors.append(_undeclared_file_error(name))
    return errors


def _left_at_the_old_place(spec_root: str, ext_id: str) -> str:
    """The move to make when the data file of the declared extension *ext_id* lies at the top of the spec folder, where
    1.1.1 kept it (``<spec_root>/ext_01_database.json``); ``""`` when no file lies there, or when the file there names
    the schema of another extension (``schema_uri_problem`` tells that file where it belongs)."""
    name = stem_of(ext_id) + DATA_SUFFIX
    document = read_json_object(os.path.join(spec_root, name))
    named = document.get("$schema") if document is not None else None
    if document is None or (named is not None and (not isinstance(named, str) or named.strip() != uri_of(ext_id))):
        return ""
    return (
        f"; the file {name} at the top of the spec folder, where 1.1.1 kept it, is that file: "
        f"move it to {data_file_of(ext_id)}, next to its schema {schema_file_of(ext_id)}"
    )


def is_left_at_the_old_place(spec_root: str, path: str) -> bool:
    """Whether *path* is the data file of an extension the manifest of *spec_root* declares, left at the top of the spec
    folder where 1.1.1 kept it while ``extensions/`` has none: the entry's finding says the move (``_left_at_the_old_place``)
    and so speaks for the file."""
    folder, name = os.path.split(os.path.abspath(path))
    ext_id = extension_id_of(name)
    if ext_id is None or name.endswith(SCHEMA_SUFFIX) or not same_folder(folder, spec_root):
        return False
    if os.path.isfile(os.path.join(spec_root, EXTENSIONS_DIR_NAME, name)):
        return False
    declared = _declared_ids(spec_root)
    return declared is not None and ext_id in declared and bool(_left_at_the_old_place(spec_root, ext_id))


def has_no_schema_file(spec_root: str, path: str) -> bool:
    """Whether *path* is the data file in ``<spec_root>/extensions`` of an extension the manifest declares while its
    schema file is missing: the entry's "has no schema" speaks for the file, which no schema can judge yet (one cause,
    one finding).  ``False`` for a spec whose manifest cannot be read."""
    folder, name = os.path.split(os.path.abspath(path))
    ext_id = extension_id_of(name)
    if ext_id is None or name.endswith(SCHEMA_SUFFIX) or not same_folder(folder, os.path.join(spec_root, EXTENSIONS_DIR_NAME)):
        return False
    declared = _declared_ids(spec_root)
    return declared is not None and ext_id in declared and not os.path.isfile(os.path.join(folder, stem_of(ext_id) + SCHEMA_SUFFIX))


def _refused_schema_error(name: str, reason: str) -> SpecError:
    """E520 for a schema file that is not accepted (``refused_schema_text``: the graph refuses the spec folder with the same finding).

    A folder finding names its file as the finding of a spec with no manifest does (``file``).
    """
    return make_error("E520", refused_schema_text(name, reason), _place_of(name), file=_place_of(name))


def _undeclared_file_error(name: str) -> SpecError:
    """E520 for a file of the folder that no entry declares, with the two ways out: declare it, or delete it.

    A file not named for an extension can be declared by none: it is told the naming.
    """
    extension_id = extension_id_of(name)
    if extension_id:
        ways = f"declare the extension '{extension_id}' in {_MANIFEST_NAME} (an entry with that extension_id), or delete the file"
    else:
        ways = f"{_FILE_NAMING}: give it the name of a file of an extension and declare that extension, or delete the file"
    return make_error("E520", f"{_place_of(name)}: no entry of {_MANIFEST_NAME} declares it; {ways}", _place_of(name), file=_place_of(name))


def _declared_ids(spec_root: str) -> set[str] | None:
    """The extension ids the manifest of *spec_root* declares; ``None`` when the spec has no manifest that can be read."""
    manifest = read_json_object(os.path.join(spec_root, _MANIFEST_NAME))
    if manifest is None:
        return None
    return {ext_id for ext in dict_items(as_list(manifest.get("extensions"))) if isinstance(ext_id := ext.get("extension_id"), str)}


def data_file_errors(toolkit_root: str, spec_root: str, name: str) -> list[SpecError]:
    """What the folder check says of the data file *name* of ``<spec_root>/extensions`` in place of the checks of the file itself, owned by step 13.

    A file that no entry of the manifest declares is told that and nothing else: no schema judges it, so a word about
    its ``$schema`` or its shape would be advice for a file that has no place.  The data file of a refused schema is
    not checked either: the finding of the schema file says so, and it is the answer for this file too.  Nothing for a
    file its own checks judge (a declared file whose schema is accepted or missing, and any file of a spec whose
    manifest is missing or cannot be read).  The caller has loaded the toolkit's registry.
    """
    extension_id = extension_id_of(name)
    declared = _declared_ids(spec_root)
    if declared is None:
        return []
    if extension_id not in declared:
        return stamp_file_owner([_undeclared_file_error(name)], EXTENSION_STEP)
    return refused_schema_errors(toolkit_root, spec_root, name)


def stack_short_errors(toolkit_root: str, spec_root: str, name: str) -> list[SpecError]:
    """What a walk of the folder says of the data file *name* of ``<spec_root>/extensions`` when its validation ran out of stack in this call (a RecursionError), owned by step 13.

    The file was not checked, and nothing in it was found wrong.  When the walk of the kinds cannot be done in this
    call either (``HostKindsNotChecked``), that is the one finding, in the graph's words (the graph is not built, and
    the gate counts one).  Otherwise the kinds are known (a walk that ended is remembered) and the graph is built, so
    the finding is the data file's own.  Never remembered: a later call with stack enough validates the file.
    """
    try:
        require_host_kinds(toolkit_root, spec_root)
    except HostKindsNotChecked as not_checked:
        return [not_checked.error]
    except HostKindsRefused:
        pass  # a refusal of the kinds is the graph's finding; this file's is its own
    message = (
        f"Extension data file {_place_of(name)} was not checked in this call: checking it against its schema needs more "
        "of the stack than this call has left. Nothing in it was found wrong"
    )
    return stamp_file_owner([make_error("E520", message, _place_of(name), file=_place_of(name))], EXTENSION_STEP)


def refused_schema_errors(toolkit_root: str, spec_root: str, name: str) -> list[SpecError]:
    """The finding of the schema file of the data file *name* of ``<spec_root>/extensions`` when that schema is refused, owned by step 13; nothing else.

    The answer of a walk of the folder for the data file of a refused schema (``data_file_errors``): the data file is
    judged by no schema, and why is said of its schema file.  The caller has loaded the toolkit's registry.
    """
    extension_id = extension_id_of(name)
    if extension_id is None or name.endswith(SCHEMA_SUFFIX):
        return []
    schema_name = stem_of(extension_id) + SCHEMA_SUFFIX
    refused = find_host_schemas(spec_root, get_shared_registry(toolkit_root).store).refused
    if schema_name in refused:
        return stamp_file_owner([_refused_schema_error(schema_name, refused[schema_name])], EXTENSION_STEP)
    return []


def schema_file_errors(toolkit_root: str, spec_root: str, name: str) -> list[SpecError]:
    """What the folder check says of the one schema file *name* of ``<spec_root>/extensions`` whatever the manifest declares, owned by step 13.

    The E520 of a refused schema (the same reason), the E520 of a file that is not named for an extension (it is never
    loaded as a schema), nothing for an accepted schema.  For ``specdev validate <schema file>``: a schema file is no
    spec artifact, so no per-file check applies to it.  The caller has loaded the toolkit's registry.
    """
    found = find_host_schemas(spec_root, get_shared_registry(toolkit_root).store)
    if name in found.refused:
        errors = [_refused_schema_error(name, found.refused[name])]
    elif name in found.schema_files and extension_id_of(name) is None:
        errors = [_undeclared_file_error(name)]
    else:
        errors = []
    return stamp_file_owner(errors, EXTENSION_STEP)


def _place_of(name: str) -> str:
    """The file *name* of the extensions folder, relative to the spec folder: the same text in a head tree and in a baseline tree."""
    return f"{EXTENSIONS_DIR_NAME}/{name}"


def folder_without_manifest_errors(spec_root: str) -> list[SpecError]:
    """E520, owned by step 13, for each schema file and each data file of ``<spec_root>/extensions`` when the spec has no manifest.

    The manifest's validator judges the folder; with no ``13_extension_manifest.json`` nothing would, and the files
    would pass unseen.  Nothing for a spec with a manifest, or with no ``extensions`` folder.  Each finding is the
    finding of its own file (``file``, relative to the spec folder).
    """
    found = find_host_schemas(spec_root)
    if not (found.schema_files or found.data_files) or os.path.isfile(os.path.join(spec_root, _MANIFEST_NAME)):
        return []
    undeclared = [
        make_error("E520", f"{_place_of(name)}: the spec has no {_MANIFEST_NAME} to declare it", file=_place_of(name))
        for name in (*found.schema_files, *found.data_files)
    ]
    return stamp_file_owner(undeclared, EXTENSION_STEP)


def folder_errors_of_a_walk(toolkit_root: str, walked: str, spec_root: str) -> list[SpecError]:
    """What a command that reads the files under *walked* says of the extensions folder of *spec_root* beyond those files.

    With no manifest: the E520 of each file (``folder_without_manifest_errors``).  With one, and only when the walk
    is the extensions folder alone (``validate-all <spec>/extensions --spec-root <spec>``): the own finding of each
    schema file (``schema_file_errors``), because the manifest, whose check judges them, is not in the walk.  The
    declaration checks stay with the manifest: they belong to a walk of the spec folder.
    """
    no_manifest = folder_without_manifest_errors(spec_root)
    if no_manifest or not same_folder(walked, os.path.join(spec_root, EXTENSIONS_DIR_NAME)):
        return no_manifest
    return [error for name in find_host_schemas(spec_root).schema_files for error in schema_file_errors(toolkit_root, spec_root, name)]


def _section_errors(ext: dict[str, Any], found: HostSchemas, registry: SchemaRegistry, place: dict[str, str]) -> list[SpecError]:
    """E320 for each name of ``required_schema_sections`` that the extension's schema does not declare as a property."""
    ext_id = ext["extension_id"]
    properties = _declared_properties(uri_of(ext_id), found.accepted[uri_of(ext_id)].schema, registry)
    return [
        make_error(
            "E320",
            f"Extension '{ext_id}' required_schema_sections[{j}] '{section}' is not a property of its schema "
            f"{schema_file_of(ext_id)}",
            **place,
        )
        for j, section in enumerate(as_list(ext.get("required_schema_sections")))
        if isinstance(section, str) and _STEP_PATTERN.match(section) and section not in properties
    ]


def _declared_properties(uri: str, schema: dict[str, Any], registry: SchemaRegistry) -> set[str]:
    """The property names the schema *uri* declares for its document: its own, and those of its ``allOf``, ``$ref`` and conditional branches.

    Each ``$ref`` is read by the registry's reader (``SchemaRegistry.ref_reader``) against the base in force where it
    stands, in this file or in another schema it reaches; one that names nothing is an empty branch here (validating
    the data file reports it).
    """
    try:
        reader: RefReader | None = registry.ref_reader()
    except CannotDetermineSpecification:  # a schema of the store names no dialect: every file of the spec reports that (E521)
        reader = None

    def resolve(node: dict[str, Any]) -> Any:
        hit = reader.target(node["$ref"], uri, node) if reader is not None else None
        return hit[0] if hit is not None else None

    return set(effective_schema(schema, resolve, include_conditionals=True)["properties"])
