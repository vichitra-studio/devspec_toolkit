"""The schemas a host writes for its own extensions (step 13): where they are, which are accepted, and why one is not.

An extension that ``13_extension_manifest.json`` declares as ``ext-01-database`` has two files in the spec folder::

    <spec root>/extensions/ext_01_database.schema.json    its schema, with "$id": "vc:ext-01-database"
    <spec root>/extensions/ext_01_database.json           its data,   with "$schema": "vc:ext-01-database"

The stem is the extension id with ``-`` turned to ``_``.  No registry file lists these schemas: one listing of the
folder finds them.  The two files belong to each other and to nothing else: the data file is judged by this schema
only, and the schema judges this data file only (``schema_uri_problem``).  A schema that is not accepted (not JSON, not a JSON Schema, a wrong ``$id``,
a definition that refers to itself in place, a ``$ref`` that resolves to nothing) is not loaded, and the
step-13 validator reports why: no reader of the toolkit ever meets such a schema.  A spec folder with no ``extensions`` folder costs one ``isdir`` and gives ``NO_HOST_SCHEMAS``.

The spec root is always an argument: the step gate reads a head tree and a baseline tree in one process, so nothing
here remembers "the" spec root.  This module imports nothing of the toolkit but ``step_paths``, so
both schema resolvers (the URI map of ``registry`` and the ``$id`` index of ``json_utils``) can use it.
"""
from __future__ import annotations

import json
import os
import re
import threading
from collections.abc import Callable, Collection, Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import unquote, urldefrag, urljoin

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from jsonschema_specifications import REGISTRY as _META_SCHEMAS
from referencing import Registry, Resource
from referencing.exceptions import InvalidAnchor, NoSuchAnchor, PointerToNowhere, Unresolvable
from referencing.jsonschema import DRAFT202012

from .step_paths import EXTENSION_FILE_SUFFIX, EXTENSIONS_DIR_NAME, is_extension_file, same_folder

SCHEMA_SUFFIX = ".schema.json"
DATA_SUFFIX = EXTENSION_FILE_SUFFIX
HOST_URI_PREFIX = "vc:"
HOST_URI_RE = re.compile(r"^vc:ext-[0-9]{2}-[a-z0-9-]+$")
"""The ``$id`` of an extension schema: ``vc:`` and the extension id.  No toolkit schema has this form."""
_STEM_RE = re.compile(r"^ext_[0-9]{2}_[a-z0-9_]+$")
_SCAN_LIMIT = 32
"""Folders remembered at once; a process reads two (head and baseline), a test session many."""
DRAFT_2020_12 = "https://json-schema.org/draft/2020-12/schema"
"""The one dialect an extension schema is read as: the ``$schema`` it may name (or leave out)."""
PROJECT_CANON_DIR_NAME = "canon"


def stem_of(extension_id: str) -> str:
    """The file stem of the extension *extension_id*: ``ext-01-database`` gives ``ext_01_database``."""
    return extension_id.replace("-", "_")


def uri_of(extension_id: str) -> str:
    """The schema URI of the extension *extension_id*: ``ext-01-database`` gives ``vc:ext-01-database``."""
    return HOST_URI_PREFIX + extension_id


def schema_file_of(extension_id: str) -> str:
    """The schema file of the extension, relative to the spec root: ``extensions/ext_01_database.schema.json``."""
    return f"{EXTENSIONS_DIR_NAME}/{stem_of(extension_id)}{SCHEMA_SUFFIX}"


def data_file_of(extension_id: str) -> str:
    """The data file of the extension, relative to the spec root: ``extensions/ext_01_database.json``."""
    return f"{EXTENSIONS_DIR_NAME}/{stem_of(extension_id)}{DATA_SUFFIX}"


def extension_id_of(file_name: str) -> str | None:
    """The extension id a file of the folder is named for (``ext_01_database.schema.json`` or ``ext_01_database.json``
    gives ``ext-01-database``); ``None`` for a name that is not an extension's."""
    for suffix in (SCHEMA_SUFFIX, DATA_SUFFIX):
        if file_name.endswith(suffix):
            stem = file_name[: -len(suffix)]
            return stem.replace("_", "-") if _STEM_RE.fullmatch(stem) else None
    return None


def spec_root_of(path: str) -> str | None:
    """The spec folder of a file of an ``extensions`` folder, read from its path alone (the folder above it); ``None`` for any other file.

    For a caller that holds only the path of a file (``specdev json schema <file>``, a file validated alone): the schema
    of an extension file lies beside it.  The limits of that reading: ``step_paths.is_extension_file``.
    """
    path = os.path.abspath(path)
    return os.path.dirname(os.path.dirname(path)) if is_extension_file(path) else None


def spec_root_for(path: str, known: str | None = None) -> str | None:
    """The spec folder whose extension schemas judge the file *path*: *known* (``--spec-root``, or the spec folder a
    command works on) when the caller has one, else what the path alone gives (``spec_root_of``)."""
    return known if known is not None else spec_root_of(path)


def is_file_of_the_folder(path: str, known: str | None = None) -> bool:
    """Whether *path* is a file directly in the ``extensions`` folder of its spec folder (``step_paths.is_extension_file``).

    With the spec folder *known* the place decides: a JSON file directly in ``<known>/extensions`` (the same folder
    on disk, however it is typed), whatever its name, and no file of another folder that is also called
    ``extensions``.  With none the path alone is read, and the name as typed decides: the folder above a folder
    called ``extensions`` is taken for the spec folder, and a file named like a step file is not one.  A relative
    *path* is read from the current folder in both cases; a caller whose path is relative to the spec folder joins
    the two first.

    The spec folder of a command is the one it is told: ``--spec-root`` when given, else the folder it was handed.
    Nothing is read from disk and nothing from the name of a folder to decide it.
    """
    return is_extension_file(path, known)


def project_canon_of_file(path: str, known: str | None, project_canon_dir: str | None) -> str | None:
    """*project_canon_dir*; when the caller found none and *path* is a file of the extensions folder, the ``canon`` folder of its spec folder.

    ``specdev validate <file>`` looks for the project canon beside the file, where a step file has it; the canon of a
    file of the extensions folder is one folder up (*known*, or the folder above read from the path alone).
    """
    root = spec_root_for(path, known) if project_canon_dir is None and is_extension_file(path, known) else None
    if root is None:
        return project_canon_dir
    canon = os.path.join(root, PROJECT_CANON_DIR_NAME)
    return canon if os.path.isdir(canon) else None


def schema_uri_problem(path: str, document: Any, known: str | None = None) -> str | None:
    """Why the file *path* may not have the ``$schema`` it has, as far as extension schemas go; ``None`` when it may.

    An extension schema and its data file belong to each other and to nothing else.  *known* is the spec folder the
    caller knows (``is_file_of_the_folder``).  A command run on ``<spec>/extensions`` with no ``--spec-root`` takes
    that folder for its spec folder, and the data file then lies at the top of a spec folder: the text for that one
    file says so and names the way out (``_WAY_OUT``).

    - ``extensions/ext_01_database.json`` is judged by ``extensions/ext_01_database.schema.json`` and by no other
      schema, so its ``$schema`` is ``vc:ext-01-database``: a typo, the URI of another extension, a toolkit URI and no
      ``$schema`` at all are the same mistake.
    - Any other file that names a URI of the extension form (``vc:ext-01-database``) is not the file that schema
      judges: a file elsewhere in the spec folder (``ext_01_database.json`` at its top, where 1.1.1 had it), a file of
      the ``extensions`` folder that is not named for an extension.

    ``None`` for every other file and ``$schema``, and for a document that is not an object.
    """
    if not isinstance(document, dict):
        return None
    name = os.path.basename(path)
    found = document.get("$schema")
    own_id = None if name.endswith(SCHEMA_SUFFIX) or not is_file_of_the_folder(path, known) else extension_id_of(name)
    if own_id is not None:
        expected = uri_of(own_id)
        if isinstance(found, str) and found.strip() == expected:
            return None
        has = 'has no "$schema"' if found is None else f'has the "$schema" {json.dumps(found)}'
        return (
            f'schema_uri_mismatch the data file {EXTENSIONS_DIR_NAME}/{name} {has}; its file name gives "$schema": "{expected}" '
            f"(it is judged by {schema_file_of(own_id)} and by no other schema)"
        )
    named = found.strip() if isinstance(found, str) else ""
    if not HOST_URI_RE.fullmatch(named):
        return None
    place = data_file_of(named[len(HOST_URI_PREFIX):])
    text = (
        f'schema_uri_mismatch the file {name} has the "$schema" "{named}", the schema of the extension data file '
        f"{place} of the spec folder, which judges that file and no other: "
        f'move this file there if it is that data file, and give it a "$schema" of its own if it is not'
    )
    return text + _WAY_OUT if known is not None and _is_at_the_top_of_a_folder_called_extensions(path, known, place) else text


_WAY_OUT = (
    ". If the folder called extensions that this command took for the spec folder is the extensions folder of a spec, "
    "the file is where it belongs: run the command on the spec folder, or name the spec folder with --spec-root"
)


def _is_at_the_top_of_a_folder_called_extensions(path: str, known: str, place: str) -> bool:
    """Whether *path* is the file ``<known>/<name>`` in a spec folder *known* that is called ``extensions``, where
    ``extensions/<name>`` is *place* (the data file its ``$schema`` names): the one file ``_WAY_OUT`` is true of."""
    folder, name = os.path.split(os.path.abspath(path))
    return (
        os.path.basename(os.path.abspath(known)) == EXTENSIONS_DIR_NAME
        and place == f"{EXTENSIONS_DIR_NAME}/{name}"
        and same_folder(folder, known)
    )


def schema_place_of(uri: str) -> str | None:
    """Where the schema of *uri* is read from when *uri* has the form of an extension schema
    (``vc:ext-01-database`` gives ``extensions/ext_01_database.schema.json``, relative to the spec folder); ``None`` for any other URI."""
    return schema_file_of(uri[len(HOST_URI_PREFIX):]) if HOST_URI_RE.fullmatch(uri) else None


def missing_schema_text(uri: str) -> str | None:
    """What to say when no schema is loaded for *uri* and it has the form of an extension schema; ``None`` for any other URI."""
    place = schema_place_of(uri)
    if place is None:
        return None
    return (
        f"Schema not found for {uri}: it names an extension schema, which is read from {place} in the spec folder "
        f"(a JSON Schema whose \"$id\" is \"{uri}\"). Write that file, or correct it if `specdev spec-check` reports it."
    )


def refused_schema_text(name: str, reason: str) -> str:
    """The words of the one finding for the schema file *name* of the extensions folder that is refused for *reason* (``HostSchemas.refused``).

    One mistake in a schema file is one finding, on that file.  What follows from it is said here and not as findings
    of other files: the data file of the extension is judged by no schema, and no graph is built of the spec folder
    (the kinds of the file are unknown, so every link to one of them would read as a mistake of the node that holds it).
    The step-13 validator and the graph say it in these words, so the step gate counts it once.
    """
    return (
        f"Extension schema {EXTENSIONS_DIR_NAME}/{name} {reason}. Until it is corrected, its data file "
        f"{EXTENSIONS_DIR_NAME}/{name[: -len(SCHEMA_SUFFIX)]}{DATA_SUFFIX} is not checked and the graph of this spec is not built"
    )


@dataclass(frozen=True)
class HostSchema:
    """One accepted extension schema: its URI (its ``$id``), its file (absolute) and the parsed document."""

    uri: str
    path: str
    schema: dict[str, Any] = field(compare=False)


@dataclass(frozen=True)
class HostSchemas:
    """What the ``extensions`` folder of one spec root holds.

    ``accepted`` maps a URI to its schema, in file-name order.  ``refused`` maps the name of a schema file that is
    named for an extension but is not loaded to the reason (a clause that follows the file's path in a sentence).
    ``schema_files`` and ``data_files`` are the names of every ``*.schema.json`` and of every other ``*.json`` in the
    folder, sorted; a schema file whose name is not an extension's is in ``schema_files`` only.
    """

    accepted: Mapping[str, HostSchema] = field(default_factory=dict)
    refused: Mapping[str, str] = field(default_factory=dict)
    schema_files: tuple[str, ...] = ()
    data_files: tuple[str, ...] = ()

    @property
    def paths(self) -> dict[str, str]:
        """``{URI: absolute path}`` of the accepted schemas."""
        return {uri: found.path for uri, found in self.accepted.items()}


NO_HOST_SCHEMAS = HostSchemas()
"""The answer for a spec root with no ``extensions`` folder (and for no spec root): always this one object."""

_LOCK = threading.Lock()
# realpath(extensions folder) -> (stat signature of its schema files,
#                                 {schema file name: (document, reason it cannot be a schema, its references or None)})
_SCANS: dict[str, tuple[tuple, dict[str, tuple[Any, str | None, "_Refs | None"]]]] = {}


def find_host_schemas(spec_root: str | None, toolkit_uris: Collection[str] = ()) -> HostSchemas:
    """The extension schemas of the spec folder *spec_root*; ``NO_HOST_SCHEMAS`` when it has no ``extensions`` folder.

    *toolkit_uris* are the URIs the toolkit already has: a host schema may not take one.  The files are read once and
    read again only when a schema file is added, removed or rewritten (name, mtime and size).  Never raises: a file
    that cannot be used is in ``refused``.

    Every ``$ref`` of a schema must resolve (``_unresolved_ref``): to the file itself, to another extension schema of
    the folder, or to a schema of the toolkit.  What a caller hands as *toolkit_uris* decides how far the toolkit is
    judged: a ``{URI: document}`` mapping (``SchemaRegistry.store``) judges the pointer or anchor of a ``$ref`` into a
    toolkit schema too; URIs alone (``SchemaRegistry.map``) judge only whether the toolkit has the URI; none at all
    judge no ``$ref`` that leaves the folder.
    """
    if not spec_root:
        return NO_HOST_SCHEMAS
    folder = os.path.join(spec_root, EXTENSIONS_DIR_NAME)
    if not os.path.isdir(folder):
        return NO_HOST_SCHEMAS
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return NO_HOST_SCHEMAS
    schema_files = tuple(name for name in names if name.endswith(SCHEMA_SUFFIX))
    data_files = tuple(name for name in names if name.endswith(DATA_SUFFIX) and not name.endswith(SCHEMA_SUFFIX))
    documents = _scan(folder, schema_files)
    folder_documents = {  # what the validator's registry can hold: a document under the $id its file name gives
        uri_of(extension_id): documents[name][0]
        for name in schema_files
        if (extension_id := extension_id_of(name)) is not None and isinstance(documents[name][0], dict)
        and documents[name][0].get("$id") == uri_of(extension_id)
    }
    accepted: dict[str, HostSchema] = {}
    refused: dict[str, str] = {}
    for name in schema_files:
        extension_id = extension_id_of(name)
        if extension_id is None:
            continue
        document, reason, refs = documents[name]
        if isinstance(document, dict):  # a missing $id is said first: with no $id the file names no schema at all
            expected = uri_of(extension_id)
            reason = (
                _no_id(document, expected) or reason or _wrong_id(document, expected, toolkit_uris)
                or (refs.self_reference if refs else None)
                or (_checked_once("loop", refs, folder_documents, (), lambda: _folder_loop(refs, folder_documents)) if refs else None)
                or (_checked_once("refs", refs, folder_documents, toolkit_uris, lambda: _unresolved_ref(refs, folder_documents, toolkit_uris)) if refs else None)
            )
        if reason:
            refused[name] = reason
        else:
            uri = uri_of(extension_id)
            accepted[uri] = HostSchema(uri, os.path.join(os.path.abspath(folder), name), document)
    return HostSchemas(accepted, refused, schema_files, data_files)


def clear_host_schema_cache() -> None:
    """Forget every folder read so far (``registry.clear_shared_caches`` calls this)."""
    with _LOCK:
        _SCANS.clear()
        _REF_CHECKS.clear()


def _scan(folder: str, schema_files: tuple[str, ...]) -> dict[str, tuple[Any, str | None, _Refs | None]]:
    """``{schema file name: (parsed document, reason it cannot be a schema or None, its references)}`` for *folder*, read once per state of its files.

    The references (``_Refs``) are read for a schema file named for an extension whose document can serve as a
    schema; ``None`` for any other.  The stat signature is taken before the read and the result is remembered only
    if it is unchanged after it, so a file rewritten during the read is never remembered under its new signature with
    the old content.
    """
    key = os.path.realpath(folder)
    before = _signature(folder, schema_files)
    with _LOCK:
        entry = _SCANS.get(key)
    if entry is not None and entry[0] == before:
        return entry[1]
    documents = {name: _with_refs(name, *_read_schema(os.path.join(folder, name))) for name in schema_files}
    if _signature(folder, schema_files) == before:
        with _LOCK:
            if len(_SCANS) >= _SCAN_LIMIT and key not in _SCANS:
                _SCANS.clear()
            _SCANS[key] = (before, documents)
    return documents


def _signature(folder: str, schema_files: tuple[str, ...]) -> tuple:
    parts: list[tuple[str, int, int] | tuple[str, None]] = []
    for name in schema_files:
        try:
            status = os.stat(os.path.join(folder, name))
        except OSError:
            parts.append((name, None))
        else:
            parts.append((name, status.st_mtime_ns, status.st_size))
    return tuple(parts)


def _read_schema(path: str) -> tuple[Any, str | None]:
    """The document of the schema file *path* and, when it cannot serve as a schema, the reason (``None`` when it can)."""
    try:
        with open(path, encoding="utf-8") as handle:
            document = json.load(handle)
    except OSError as error:
        return None, f"cannot be read: {error.strerror or error}"
    except ValueError as error:  # json.JSONDecodeError and UnicodeDecodeError
        return None, f"is not JSON: {error}"
    if not isinstance(document, dict):
        return document, 'is not a JSON object: an extension schema must be a JSON object with an "$id"'
    dialect = document.get("$schema", DRAFT_2020_12)
    if dialect != DRAFT_2020_12:
        return document, (
            f'names the dialect "$schema": {json.dumps(dialect)}; an extension schema is read as JSON Schema draft 2020-12: '
            f'leave "$schema" out or set it to "{DRAFT_2020_12}"'
        )
    try:
        Draft202012Validator.check_schema(document)
    except SchemaError as error:
        where = "/".join(str(part) for part in error.absolute_path)
        return document, f"is not a valid JSON Schema: {error.message}" + (f" (at /{where})" if where else "")
    return document, None


def _no_id(document: dict[str, Any], expected: str) -> str | None:
    """The reason when *document* has no ``$id`` (none, an empty one, or a value that is not a string); ``None`` when it has one."""
    found = document.get("$id")
    if not isinstance(found, str) or not found:
        return f'has no "$id"; its file name gives "$id": "{expected}"'
    return None


def _wrong_id(document: dict[str, Any], expected: str, toolkit_uris: Collection[str]) -> str | None:
    """Why the ``$id`` of *document* is not the one its file name gives (*expected*); ``None`` when it is."""
    found = document["$id"]
    wanted = f'its file name gives "$id": "{expected}"'
    if found in toolkit_uris:
        return f'has the "$id" of a toolkit schema ("{found}"); {wanted}'
    if found != expected:
        return f'has the "$id" "{found}"; {wanted}'
    return None


# --- the references of a schema (DEVSPEC-338, DEVSPEC-339) ------------------------------------------------------------

_SCHEMA_MAPS = ("properties", "patternProperties", "$defs", "definitions", "dependentSchemas")
"""Keywords whose value maps names to schemas."""
_SCHEMA_LISTS = ("allOf", "anyOf", "oneOf", "prefixItems")
"""Keywords whose value is a list of schemas."""
_IN_PLACE = ("allOf", "anyOf", "oneOf", "not", "if", "then", "else", "dependentSchemas")
"""The keywords that apply a schema to the instance itself (not to a property or an item of it): a definition that
reaches itself through these and ``$ref`` alone is never judged (``_self_reference``)."""
_SCHEMA_ONES = (
    "items", "additionalItems", "additionalProperties", "unevaluatedItems", "unevaluatedProperties",
    "contains", "propertyNames", "not", "if", "then", "else", "contentSchema",
)
"""Keywords whose value is one schema.  Every other keyword (``default``, ``const``, ``examples``, ``x-node`` ...) holds a value, not a schema."""


@dataclass(frozen=True)
class _Refs:
    """What the references of one schema document are, read once per state of its file.

    ``sites`` is every ``$ref`` at a schema place, in document order: (the JSON pointer of the ``$ref`` keyword, the
    base URI it is read against, the ``$ref`` as written).  ``self_reference`` is the reason of a definition that
    refers to itself in place, or ``None``.
    """

    uri: str
    sites: tuple[tuple[str, str, str], ...]
    self_reference: str | None


def _with_refs(name: str, document: Any, reason: str | None) -> tuple[Any, str | None, _Refs | None]:
    """``(document, reason, references)`` of the schema file *name*: its references when it is named for an extension and can serve as a schema."""
    extension_id = extension_id_of(name)
    if reason is not None or extension_id is None or not isinstance(document, dict):
        return document, reason, None
    uri = uri_of(extension_id)
    sites = tuple(
        (f"{pointer}/$ref", base, node["$ref"]) for pointer, base, node in _subschemas(document, "", uri) if isinstance(node.get("$ref"), str)
    )
    return document, reason, _Refs(uri, sites, _self_reference(uri, {uri: document}))


def _escape(token: str) -> str:
    return token.replace("~", "~0").replace("/", "~1")


def _subschemas(node: Any, pointer: str, base: str) -> Iterator[tuple[str, str, dict[str, Any]]]:
    """Every schema of *node* that is an object, *node* first, in document order: (its JSON pointer, its base URI, the schema)."""
    if not isinstance(node, dict):
        return
    if pointer and isinstance(node.get("$id"), str):
        base = urljoin(base, node["$id"])
    yield pointer, base, node
    for key in _SCHEMA_MAPS:
        value = node.get(key)
        if isinstance(value, dict):
            for name, sub in value.items():
                yield from _subschemas(sub, f"{pointer}/{_escape(key)}/{_escape(str(name))}", base)
    for key in (*_SCHEMA_LISTS, *_SCHEMA_ONES):
        value = node.get(key)
        if isinstance(value, list) and (key in _SCHEMA_LISTS or key == "items"):  # "items" as a list: the form before 2020-12
            for index, sub in enumerate(value):
                yield from _subschemas(sub, f"{pointer}/{key}/{index}", base)
        elif isinstance(value, dict) and key in _SCHEMA_ONES:
            yield from _subschemas(value, f"{pointer}/{key}", base)


def _split(ref: str, base: str) -> tuple[str, str]:
    """``(URI, fragment)`` that *ref*, read against *base*, names: the reading of ``referencing`` (the validator's)."""
    if ref.startswith("#"):
        return base, unquote(ref[1:])
    uri, fragment = urldefrag(urljoin(base, ref))
    return uri, unquote(fragment)


_NOWHERE = object()


def _at(document: Any, pointer: str) -> Any:
    """What the JSON pointer *pointer* names in *document*; ``_NOWHERE`` when it names nothing."""
    node = document
    for raw in pointer.split("/")[1:] if pointer else ():
        token = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and token in node:
            node = node[token]
        elif isinstance(node, list) and token.isdigit() and int(token) < len(node):
            node = node[int(token)]
        else:
            return _NOWHERE
    return node


def _self_reference(uri: str, documents: Mapping[str, Any]) -> str | None:
    """The reason when a definition of the schema *uri* refers to itself in place (``_IN_PLACE``); ``None`` when none does.

    *documents* maps a URI to its document: *uri* alone for the file by itself, every extension schema of the folder
    for a loop that runs through another file too (``_folder_loop``).  Such a definition applies to an instance again
    and again without ever reaching a property or an item of it, so no reader (nor the validator) can judge an item by
    it.  A schema that refers to itself below ``properties`` or ``items`` (a tree) reaches a smaller part of the
    instance each time and is no such schema.  Only a loop through a schema of *uri* is its mistake (a loop of another
    file alone is that file's).  The words name the keywords the loop runs through and the other files it runs through;
    the definition named is the first one of *uri* the walk of the file in document order finds on a loop.
    """
    anchors: dict[str, dict[str, str]] = {}

    def anchor(of: str, name: str) -> str | None:
        if of not in anchors:
            anchors[of] = {
                node["$anchor"]: pointer for pointer, _base, node in _subschemas(documents[of], "", of) if isinstance(node.get("$anchor"), str)
            }
        return anchors[of].get(name)

    Node = tuple[str, str]  # (the URI of a schema file, the JSON pointer of a schema in it)

    def edges(at: Node) -> list[tuple[Node, str, Node | None]]:
        """(the schema it leads to, the keyword, the place of the ``$ref``) of each step in place from the schema *at*."""
        of, pointer = at
        node = _at(documents[of], pointer)
        if not isinstance(node, dict):
            return []
        found: list[tuple[Node, str, Node | None]] = []
        ref = node.get("$ref")
        if isinstance(ref, str):
            target_uri, fragment = _split(ref, of)
            if target_uri in documents:
                target = fragment if fragment.startswith("/") or not fragment else anchor(target_uri, fragment)
                if target is not None and isinstance(_at(documents[target_uri], target), dict):
                    found.append(((target_uri, target), "$ref", (of, f"{pointer}/$ref")))
        for keyword in _IN_PLACE:
            value = node.get(keyword)
            if keyword in _SCHEMA_LISTS and isinstance(value, list):
                found.extend(((of, f"{pointer}/{keyword}/{index}"), keyword, None) for index, branch in enumerate(value) if isinstance(branch, dict))
            elif keyword in _SCHEMA_MAPS and isinstance(value, dict):
                found.extend(
                    ((of, f"{pointer}/{keyword}/{_escape(str(name))}"), keyword, None) for name, branch in value.items() if isinstance(branch, dict)
                )
            elif isinstance(value, dict) and keyword not in _SCHEMA_LISTS and keyword not in _SCHEMA_MAPS:
                found.append(((of, f"{pointer}/{keyword}"), keyword, None))
        return found

    def place(at: Node) -> str:
        return at[1] if at[0] == uri else f"{schema_place_of(at[0]) or at[0]} {at[1]}"

    done: set[Node] = set()
    for pointer, _base, _node in _subschemas(documents[uri], "", uri):
        start = (uri, pointer)
        if start in done:
            continue
        path: list[tuple[Node, Iterator[tuple[Node, str, Node | None]], str]] = [(start, iter(edges(start)), "")]
        on_path = {start}  # path: (schema, the steps left from it, the keyword that led to it)
        while path:
            at, steps, _via = path[-1]
            step = next(steps, None)
            if step is None:
                path.pop()
                on_path.discard(at)
                done.add(at)
                continue
            target, keyword, site = step
            if target in on_path:
                first = next(index for index, frame in enumerate(path) if frame[0] == target)
                loop = [frame[0] for frame in path[first:]]
                own = [node for node in loop if node[0] == uri]
                if not own:
                    continue  # a loop of another file alone: that file's mistake
                named = target if target[0] == uri else own[0]
                keywords = [frame[2] for frame in path[first + 1:]] + [keyword]
                through = " and ".join(dict.fromkeys(word for word in keywords if word != "$ref")) or "$ref"
                others = list(dict.fromkeys(schema_place_of(node[0]) or node[0] for node in loop if node[0] != uri))
                by_way = f" by way of {' and '.join(others)}" if others else ""
                closing = f' (the "$ref" at {place(site)})' if site else ""
                return (
                    f'has the definition "#{named[1]}", which refers to itself through {through}{by_way}{closing}, '
                    "so no item can be judged by it"
                )
            if target not in done:
                on_path.add(target)
                path.append((target, iter(edges(target)), keyword))
    return None


def _folder_loop(refs: _Refs, folder: Mapping[str, Any]) -> str | None:
    """``_self_reference`` of the schema *refs* tells of over every extension schema of the folder (*folder*: URI to
    document); ``None`` at once when no ``$ref`` of it names another schema of the folder."""
    if refs.uri not in folder or not any(_split(ref, base)[0] in folder and _split(ref, base)[0] != refs.uri for _p, base, ref in refs.sites):
        return None
    return _self_reference(refs.uri, folder)


_REF_CHECKS: dict[tuple[str, int, int], tuple[_Refs, Collection[str], tuple[Any, ...], str | None]] = {}
"""``(check, id(references), id(toolkit)) -> (references, toolkit, the folder's documents, reason)``: a check of one state of
a schema against the folder and one toolkit, made once (the toolkit a caller hands is the same object from call to call)."""


def _checked_once(check: str, refs: _Refs, folder: Mapping[str, Any], toolkit: Collection[str], compute: Callable[[], str | None]) -> str | None:
    """*compute*, remembered while the schema, the documents of the folder and the toolkit are the very objects of the last check."""
    key = (check, id(refs), id(toolkit))
    documents = tuple(folder.values())
    with _LOCK:
        kept = _REF_CHECKS.get(key)
    if kept is not None and kept[0] is refs and kept[1] is toolkit and len(kept[2]) == len(documents) and all(
        one is other for one, other in zip(kept[2], documents)
    ):
        return kept[3]
    reason = compute()
    with _LOCK:
        if len(_REF_CHECKS) >= _SCAN_LIMIT * 4:
            _REF_CHECKS.clear()
        _REF_CHECKS[key] = (refs, toolkit, documents, reason)
    return reason


def _unresolved_ref(refs: _Refs, folder: Mapping[str, Any], toolkit: Collection[str]) -> str | None:
    """The reason when a ``$ref`` of the schema *refs* tells of resolves to nothing; ``None`` when each one resolves.

    *folder* maps the URI of each extension schema of the folder to its document.  *toolkit* is what the caller
    handed as the toolkit (``find_host_schemas``): the documents of its URIs, its URIs alone, or nothing.  A ``$ref``
    is read as the validator reads it (``referencing``); the meta-schemas of JSON Schema, which the validator knows
    without being given them, resolve.
    """
    documents = {uri: value for uri, value in toolkit.items() if isinstance(value, dict)} if isinstance(toolkit, Mapping) else {}
    resources = {uri: DRAFT202012.create_resource(document) for uri, document in folder.items()}
    for _pointer, base, ref in refs.sites:
        target = _split(ref, base)[0]
        if target in documents and target not in resources:
            resources[target] = Resource.from_contents(documents[target], default_specification=DRAFT202012)
    registry = Registry().with_resources(resources.items()).crawl()  # the crawl knows a schema a file names inside itself ("$id")
    misses: list[tuple[str, str, str]] = []
    for pointer, base, ref in refs.sites:
        target, fragment = _split(ref, base)
        if target not in registry:
            if not (target in toolkit or not toolkit or target in _META_SCHEMAS):  # else: the toolkit has it and gave no document, or there is no toolkit
                misses.append((pointer, ref, _no_such_uri(target)))
            continue
        try:
            registry.resolver(base_uri=base).lookup(ref)
        except Unresolvable as error:
            if not isinstance(error, (PointerToNowhere, NoSuchAnchor, InvalidAnchor)):
                where = _no_such_uri(target)
            elif target == refs.uri:
                where = f"this file has nothing at #{fragment}"
            else:
                where = f'the schema "{target}" has nothing at #{fragment}'
            misses.append((pointer, ref, where))
    if not misses:
        return None
    pointer, ref, where = misses[0]
    more = f"; {len(misses) - 1} more \"$ref\" of this file resolve to nothing" if len(misses) > 1 else ""
    return f'has a "$ref" that resolves to nothing at {pointer} ({json.dumps(ref)}): {where}{more}'


def _no_such_uri(uri: str) -> str:
    return f'no schema has the URI "{uri}", in the toolkit or in the {EXTENSIONS_DIR_NAME} folder'
