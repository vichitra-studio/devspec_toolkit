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
both schema resolvers (the URI map of ``registry`` and the ``$id`` index of ``json_utils``) can use it, and so can
every reader of a ``$ref``: ``RefReader`` is the one reading of a ``$ref`` the toolkit has.
"""
from __future__ import annotations

import json
import os
import re
import threading
from collections.abc import Callable, Collection, Iterator, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote, urldefrag, urljoin

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from jsonschema_specifications import REGISTRY as _META_SCHEMAS
from referencing import Registry
from referencing.exceptions import Unresolvable
from referencing.jsonschema import DRAFT202012

if TYPE_CHECKING:
    from referencing._core import Resolved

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
    data_file = f"{EXTENSIONS_DIR_NAME}/{name[: -len(SCHEMA_SUFFIX)]}{DATA_SUFFIX}"
    if reason == NO_STACK_LEFT:  # the caller's stack, not the file: nothing to correct
        return (
            f"Extension schema {EXTENSIONS_DIR_NAME}/{name} was not checked in this call: {_STACK_CAUSE}. Nothing in it "
            f"was found wrong; in this call its data file {data_file} is not checked and the graph of this spec is not built"
        )
    return (
        f"Extension schema {EXTENSIONS_DIR_NAME}/{name} {reason}. Until it is corrected, its data file "
        f"{data_file} is not checked and the graph of this spec is not built"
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
    named = {name: extension_id for name in schema_files if (extension_id := extension_id_of(name)) is not None}
    folder_documents = {  # what the validator's registry can hold: a document under the $id its file name gives
        uri_of(extension_id): documents[name][0]
        for name, extension_id in named.items()
        if isinstance(documents[name][0], dict) and documents[name][0].get("$id") == uri_of(extension_id)
    }
    refused = {name: reason for name in named if (reason := _own_reason(name, named, documents, toolkit_uris))}
    for name in named:
        refs = documents[name][2]
        if name in refused or refs is None:
            continue
        reason = (
            _checked_once("loop", refs, folder_documents, (), lambda: _folder_loop(refs, folder_documents))
            or _checked_once("chain", refs, folder_documents, (), lambda: _folder_chain(refs, folder_documents))
            or _refused_target(refs, folder_documents, named, refused)
            or _checked_once("refs", refs, folder_documents, toolkit_uris, lambda: _unresolved_ref(refs, folder_documents, toolkit_uris))
        )
        if reason:
            refused[name] = reason
    _refuse_what_depends_on_the_refused(named, documents, folder_documents, refused)
    accepted = {
        uri_of(extension_id): HostSchema(uri_of(extension_id), os.path.join(os.path.abspath(folder), name), documents[name][0])
        for name, extension_id in named.items()
        if name not in refused
    }
    return HostSchemas(accepted, {name: refused[name] for name in named if name in refused}, schema_files, data_files)


def _own_reason(name: str, named: Mapping[str, str], documents: Mapping[str, tuple[Any, str | None, _Refs | None]], toolkit_uris: Collection[str]) -> str | None:
    """Why the schema file *name* is refused for what it holds itself, whatever the other files of the folder are; ``None`` when nothing.

    A missing ``$id`` is said first: with no ``$id`` the file names no schema at all.
    """
    document, reason, refs = documents[name]
    if not isinstance(document, dict):
        return reason
    expected = uri_of(named[name])
    return (
        _no_id(document, expected) or reason or _wrong_id(document, expected, toolkit_uris)
        or (_taken_id(name, named, documents, toolkit_uris) if refs else None)
        or (refs.self_reference or refs.chain if refs else None)
    )


def _refuse_what_depends_on_the_refused(
    named: Mapping[str, str], documents: Mapping[str, tuple[Any, str | None, _Refs | None]], folder: Mapping[str, Any], refused: dict[str, str],
) -> None:
    """Add to *refused* each schema file whose ``$ref`` reaches a refused one, until none is left (a chain of files is refused file by file)."""
    changed = True
    while changed:
        changed = False
        for name in named:
            refs = documents[name][2]
            if name not in refused and refs is not None and (reason := _refused_target(refs, folder, named, refused)):
                refused[name] = reason
                changed = True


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
    the old content; and only if no file got ``NO_STACK_LEFT``, which tells of the caller's stack, not of the file.
    """
    key = os.path.realpath(folder)
    before = _signature(folder, schema_files)
    with _LOCK:
        entry = _SCANS.get(key)
    if entry is not None and entry[0] == before:
        return entry[1]
    documents = {name: _with_refs(name, *_read_schema(os.path.join(folder, name))) for name in schema_files}
    if _signature(folder, schema_files) == before and all(reason != NO_STACK_LEFT for _document, reason, _refs in documents.values()):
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


MAX_DEPTH = 100
"""The levels of objects and arrays an extension schema file may go down (its top object is level 1).  The bound is on
the nesting of the file: the readers that recurse once or more per level of it (the meta-schema check, the validator,
the walks of the kinds and of the references) recurse no deeper than it allows.  A chain of ``$ref`` hops is bounded
apart, by ``MAX_HOPS``.  Measured under the default stack of 1000 frames, with ``spec-check``, ``validate-all`` and
``stale`` run inside a test: the costliest nesting, one schema keyword per level (``not``, about eight frames a level in
the meta-schema check), ends in RecursionError from 117 levels; ``properties`` from about 185; a keyword no reader walks
still reads at 300.  At 100 the read holds for a caller up to about 190 frames deep.  A deeper caller gets a refusal
that names that cause, not a raised error, from the two readers that guard it: the meta-schema check here
(``NO_STACK_LEFT``) and the walk of the kinds (``graph.host_kinds._walked``, which holds the graph's walk too).  In a
walk of the folder a data file is not validated while either says so (``step_13.data_file_errors``).  The other
readers (the validation of a data file asked about alone, ``json schema``) do not guard it.  100 holds 40 levels of
``allOf`` at an item (two levels of the file each)."""
MAX_HOPS = 100
"""The ``$ref`` hops through distinct schemas a chain of an extension schema may have (``_ref_chain`` says what it counts):
each hop is a few frames of the walk of the kinds, on top of the nesting.  Measured as ``MAX_DEPTH`` was, with a file at
``MAX_DEPTH`` whose chain ends in a nest the walk of the kinds follows (three frames a level, its worst case):
``spec-check``, ``validate-all``, ``stale``, ``node show`` and ``trace --recipe`` ended in RecursionError from about 175
hops inside a test and 190 as a command; 100 keeps that margin and holds a right chain of 40.  The walks may follow more
hops than the chain counts (a ring entered at two places); a walk that then needs more of the stack than its caller has
is refused as not checked in that call (``graph.host_kinds._walked``), never a crash."""
_STACK_CAUSE = f"checking it needs more of the stack than this call has left (its nesting is within the {MAX_DEPTH} levels the toolkit follows)"
NO_STACK_LEFT = f"could not be checked here: {_STACK_CAUSE}"
"""The reason of a file the toolkit could not check in this call (its caller is deep in the stack), not a mistake of
the file: ``refused_schema_text`` gives it a frame of its own, and ``_scan`` never remembers it."""
_TOO_DEEP = f"is nested too deep to be read: its objects and arrays go down more than the {MAX_DEPTH} levels the toolkit follows"


def _deeper_than(value: Any, limit: int) -> bool:
    """Whether the objects and arrays of *value* go down more than *limit* levels (read without recursion)."""
    stack: list[tuple[Any, int]] = [(value, 1)]
    while stack:
        node, level = stack.pop()
        if isinstance(node, dict | list):
            if level > limit:
                return True
            stack.extend((child, level + 1) for child in (node.values() if isinstance(node, dict) else node))
    return False


def _read_schema(path: str) -> tuple[Any, str | None]:
    """The document of the schema file *path* and, when it cannot serve as a schema, the reason (``None`` when it can).

    A file nested deeper than ``MAX_DEPTH`` gives no document: no reader walks it.
    """
    try:
        with open(path, encoding="utf-8") as handle:
            document = json.load(handle)
    except OSError as error:
        return None, f"cannot be read: {error.strerror or error}"
    except ValueError as error:  # json.JSONDecodeError and UnicodeDecodeError
        return None, f"is not JSON: {error}"
    except RecursionError:  # deeper than the JSON decoder follows, so deeper than MAX_DEPTH
        return None, _TOO_DEEP
    if _deeper_than(document, MAX_DEPTH):
        return None, _TOO_DEEP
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
    except RecursionError:  # a file within MAX_DEPTH, read by a caller with too few frames left for the check
        return None, NO_STACK_LEFT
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


# --- the one reading of a "$ref" ---------------------------------------------------------------------------------------

_IN_VALUE = (
    "additionalProperties", "contains", "contentSchema", "else", "if", "items", "not", "propertyNames", "then",
    "unevaluatedItems", "unevaluatedProperties",
)
"""Keywords whose value is one schema."""
_IN_SUBARRAY = ("allOf", "anyOf", "oneOf", "prefixItems")
"""Keywords whose value is a list of schemas."""
_IN_SUBVALUES = ("$defs", "definitions", "dependentSchemas", "patternProperties", "properties")
"""Keywords whose value maps names to schemas.  The three lists are the places of a subschema in draft 2020-12, as
``referencing`` reads them: every other keyword (``default``, ``const``, ``examples``, ``x-node`` ...) holds a value."""
_REF_KEYWORDS = ("$ref", "$dynamicRef")
"""The keywords that name another schema.  A ``$dynamicRef`` is read where it stands, as a ``$ref`` is: the schema it
names before any dynamic scope (the one the validator starts from)."""


def pointer_token(token: str) -> str:
    """*token* as one reference token of a JSON pointer (RFC 6901 §3): ``~`` and ``/`` escaped."""
    return token.replace("~", "~0").replace("/", "~1")


def id_uri(base: str, value: str) -> str:
    """The URI a ``$id`` of *value* gives its schema where the base URI *base* is in force: *value* read against *base*,
    an empty fragment dropped, as ``referencing`` reads it (``Resource.id`` strips the ``#``, the crawl and the resolver
    join it to the base).  ``"vc:core:step-base#"`` names ``vc:core:step-base``."""
    return urljoin(base, value.rstrip("#"))


def _subschemas(node: Any, pointer: str, base: str, *, everywhere: bool = False, own_id: bool = True) -> Iterator[tuple[str, str, dict[str, Any]]]:
    """Every schema of *node* that is an object, *node* first, in document order: (its JSON pointer, the base URI in force there, the schema).

    *pointer* and *base* are those of *node*.  A ``$id`` below the top sets the base of its schema and of everything
    under it (JSON Schema 2020-12 §8.2.1), as ``referencing`` sets it (``id_uri``).  With *everywhere*, every object
    below a keyword that holds a value (``x-defs``, ``default`` ...) is listed too: a JSON pointer may name it, and the
    validator then reads it as a schema with the base in force at the keyword (its own ``$id`` is not read there,
    *own_id*; the subschemas under it are subschemas again).
    """
    if not isinstance(node, dict):
        return
    if pointer and own_id and isinstance(node.get("$id"), str):
        base = id_uri(base, node["$id"])
    yield pointer, base, node
    for key, value in node.items():
        at = f"{pointer}/{pointer_token(str(key))}"
        if key in _IN_SUBVALUES and isinstance(value, dict):
            for name, sub in value.items():
                yield from _subschemas(sub, f"{at}/{pointer_token(str(name))}", base, everywhere=everywhere)
        elif key in _IN_SUBARRAY and isinstance(value, list):
            for index, sub in enumerate(value):
                yield from _subschemas(sub, f"{at}/{index}", base, everywhere=everywhere)
        elif key in _IN_VALUE:
            yield from _subschemas(value, at, base, everywhere=everywhere)
        elif everywhere:
            yield from _held(value, at, base)


def _held(value: Any, pointer: str, base: str) -> Iterator[tuple[str, str, dict[str, Any]]]:
    """The objects of a value no keyword makes a schema, each read as a schema where a JSON pointer names it (``_subschemas``)."""
    if isinstance(value, dict):
        yield from _subschemas(value, pointer, base, everywhere=True, own_id=False)
    elif isinstance(value, list):
        for index, member in enumerate(value):
            yield from _held(member, f"{pointer}/{index}", base)


IN_PLACE = ("allOf", "anyOf", "oneOf", "not", "if", "then", "else", "dependentSchemas")
"""The keywords that apply a schema to the value itself, not to a property or an item of it: the one list of them, for
what must be checked wherever it stands (references, loops, the chain of hops).  A definition that reaches itself
through these and ``$ref`` alone is never judged (``_self_reference``)."""

NOT_DESCRIBING = ("not", "if")
"""The keywords of ``IN_PLACE`` whose schema does not describe the value: ``if`` does not affect validation (2020-12
§10.2.2.1), and a value valid against ``not`` is invalid against its schema (§10.2.1.4)."""

DESCRIBING = tuple(keyword for keyword in IN_PLACE if keyword not in NOT_DESCRIBING)
"""The keywords of ``IN_PLACE`` whose schema the value satisfies whenever it applies.  An item reached through these (or
through ``$ref``) is still the item, so its item schemas and its properties, and the links they declare, are the node's
(the lint, the walk of the kinds and the graph read them alike); an annotation standing only under ``NOT_DESCRIBING``
is refused by the lint (RR3 #1)."""


def in_place(node: dict[str, Any]) -> Iterator[tuple[str, str, Any]]:
    """Each schema *node* applies in place (``IN_PLACE``): (the keyword, its JSON pointer below *node*, the schema), in document order."""
    for keyword, value in node.items():
        if keyword not in IN_PLACE:
            continue
        if isinstance(value, list):
            yield from ((keyword, f"/{keyword}/{index}", sub) for index, sub in enumerate(value))
        elif keyword in _IN_SUBVALUES and isinstance(value, dict):
            yield from ((keyword, f"/{keyword}/{pointer_token(str(name))}", sub) for name, sub in value.items())
        else:
            yield keyword, f"/{keyword}", value


@dataclass(frozen=True)
class SchemaPlace:
    """Where a schema lies among the documents a ``RefReader`` reads: the URI of its document (its key among them), its
    JSON pointer in that document, and the base URI in force there (the nearest ``$id`` above it, or the document's URI)."""

    document: str
    pointer: str
    base: str


class RefReader:
    """The one reading of a ``$ref``, for every reader of a schema: the validator's.

    A ``$ref`` (and a ``$dynamicRef``) is read by ``referencing``, as ``jsonschema`` reads it when it validates a
    document: against the base URI in force where it stands (a nested ``$id`` sets it), with its JSON pointer
    percent-decoded (RFC 6901 §6), into a schema that a document names inside itself with an ``$id``, and into the
    meta-schemas of JSON Schema, which the validator knows without being given them.  The acceptance of an extension
    schema, the walk of the kinds it declares, the sections step 13 asks of it, the canonical refs of a data file and the
    flattened paths of the schema-change rows all ask this class and read no ``$ref`` themselves, so what one of them
    accepts, the others read the same way.

    *documents* maps the URI of each document to it.  *registry* is the ``referencing`` registry they are read in
    (``SchemaRegistry.to_referencing_registry``); without one, each document is read as draft 2020-12.
    """

    def __init__(self, documents: Mapping[str, Any], registry: Registry | None = None) -> None:
        self._documents = documents
        found = registry if registry is not None else Registry().with_resources(
            (uri, DRAFT202012.create_resource(document)) for uri, document in documents.items()
        ).crawl()
        self._registry = found.combine(_META_SCHEMAS)
        self._places: dict[int, SchemaPlace] | None = None

    def knows(self, uri: str) -> bool:
        """Whether a schema has the URI *uri*: a document, a schema a document names with an ``$id``, or a meta-schema."""
        return uri in self._registry

    def lookup(self, ref: str, base: str) -> Resolved:
        """What *ref* names, read against the base URI *base*.

        Raises ``referencing.exceptions.Unresolvable`` (``PointerToNowhere``, ``NoSuchAnchor`` ... for a URI that is
        known and a fragment that names nothing in it), and ``ValueError`` or ``TypeError`` for a pointer token that
        cannot index the value it meets (a word into a list, any token into a string).
        """
        return self._registry.resolver(base_uri=base).lookup(ref)

    def place_of(self, schema: Any) -> SchemaPlace | None:
        """Where *schema* (a schema of one of the documents: the very object) lies; ``None`` for any other object."""
        if self._places is None:
            self._places = {
                id(node): SchemaPlace(uri, pointer, base)
                for uri, document in self._documents.items()
                for pointer, base, node in _subschemas(document, "", uri, everywhere=True)
            }
        return self._places.get(id(schema))

    def target(self, ref: str, base: str, holder: Any = None) -> tuple[Any, SchemaPlace] | None:
        """The schema *ref* names and where it lies; ``None`` when it names nothing, or nothing of the documents (a meta-schema).

        *ref* is read against the base in force at *holder*, the schema that holds it, when *holder* is a schema of
        the documents (the very object), and against *base* otherwise.
        """
        held = self.place_of(holder) if holder is not None else None
        try:
            found = self.lookup(ref, held.base if held is not None else base)
        except (Unresolvable, ValueError, TypeError):
            return None
        place = self.place_of(found.contents)
        return (found.contents, place) if place is not None else None

    @staticmethod
    def uri_named(ref: str, base: str) -> tuple[str, str]:
        """``(URI, fragment)`` that *ref* names read against *base*, the fragment percent-decoded: the first step of
        ``referencing.Resolver.lookup``, for the words of a finding and for a URI no schema has."""
        if ref.startswith("#"):
            return base, unquote(ref[1:])
        uri, fragment = urldefrag(urljoin(base, ref))
        return uri, unquote(fragment)


# --- the references of a schema (DEVSPEC-338, DEVSPEC-339) ------------------------------------------------------------

@dataclass(frozen=True)
class _Refs:
    """What the references of one schema document are, read once per state of its file.

    ``sites`` is every ``$ref`` and ``$dynamicRef`` at a schema place, in document order: (the JSON pointer of the
    keyword, the base URI it is read against, the reference as written).  ``ids`` is every ``$id`` below the top:
    (the JSON pointer of the keyword, the URI it gives its schema).  ``self_reference`` is the reason of a definition
    that refers to itself in place, ``chain`` the reason of ``$ref`` keywords in a row past ``MAX_HOPS``; each ``None`` when none.
    """

    uri: str
    sites: tuple[tuple[str, str, str], ...]
    ids: tuple[tuple[str, str], ...]
    self_reference: str | None
    chain: str | None


def _with_refs(name: str, document: Any, reason: str | None) -> tuple[Any, str | None, _Refs | None]:
    """``(document, reason, references)`` of the schema file *name*: its references when it is named for an extension and can serve as a schema."""
    extension_id = extension_id_of(name)
    if reason is not None or extension_id is None or not isinstance(document, dict):
        return document, reason, None
    uri = uri_of(extension_id)
    places = list(_subschemas(document, "", uri))
    sites = tuple(
        (f"{pointer}/{keyword}", base, node[keyword]) for pointer, base, node in places for keyword in _REF_KEYWORDS if isinstance(node.get(keyword), str)
    )
    ids = tuple((f"{pointer}/$id", base) for pointer, base, node in places if pointer and isinstance(node.get("$id"), str))
    return document, reason, _Refs(uri, sites, ids, _self_reference(uri, {uri: document}), _ref_chain(uri, {uri: document}))


def _ref_chain(uri: str, documents: Mapping[str, Any]) -> str | None:
    """The reason when a walk of the schema *uri* follows more than ``MAX_HOPS`` ``$ref`` keywords in a row; ``None`` otherwise.

    *documents* maps a URI to its document: *uri* alone for the file by itself, every extension schema of the folder
    for a chain that runs on into another file (``_folder_chain``); a schema of the toolkit ends a chain.  A hop is a
    ``$ref`` (or ``$dynamicRef``) anywhere in a schema to a schema of *documents* (``RefReader``); the chain goes on from
    the ``$ref`` keywords in the schema it reaches, through distinct schemas: a hop back to a schema already on the chain
    (a tree, or a loop ``_self_reference`` judges) ends it.  It is counted without recursion, in one pass from the top
    of *uri* in document order, and the chain onward from a schema is counted once, where the pass first reaches it
    (with the schemas then on the chain cut off), and reused.  So it is not the longest path a walk can take: the walks
    of the kinds may follow more hops (a ring of 99 entered at two places counts 99, and a walk may go around it from
    each entry); what that costs of the stack is guarded where the walk starts
    (``graph.host_kinds._walked``).  The words name the ``$ref`` the longest chain counted starts from and the other
    files it runs through.
    """
    reader = RefReader(documents)
    Best = tuple[int, str, tuple[str, ...]]  # (the hops of the longest chain from a schema, the "$ref" it starts at, the documents it runs through)

    def hops(node: dict[str, Any], pointer: str, base: str) -> Iterator[tuple[str, dict[str, Any], SchemaPlace]]:
        """Each hop from the schema *node*: (the pointer of the keyword, the schema it reaches, where that lies)."""
        for at, at_base, sub in _subschemas(node, pointer, base, own_id=False):
            for keyword in _REF_KEYWORDS:
                ref = sub.get(keyword)
                hit = reader.target(ref, at_base, sub) if isinstance(ref, str) else None
                if hit is not None and isinstance(hit[0], dict):
                    yield f"{at}/{keyword}", hit[0], hit[1]

    def longer(best: Best, hop: str, onward: Best, document: str) -> Best:
        return max(best, (onward[0] + 1, hop, (document, *onward[2])), key=lambda found: found[0])

    top = documents[uri]
    longest: dict[int, Best] = {}  # a schema done
    found: dict[int, Best] = {id(top): (0, "", ())}  # a schema on the chain
    path: list[tuple[dict[str, Any], Iterator[tuple[str, dict[str, Any], SchemaPlace]], str, str]] = [(top, hops(top, "", uri), "", uri)]
    while path:  # (schema, the hops left from it, the "$ref" that led to it, its document)
        node, steps, site, document = path[-1]
        step = next(steps, None)
        if step is None:
            path.pop()
            longest[id(node)] = done = found.pop(id(node))
            if path:
                parent = path[-1]
                found[id(parent[0])] = longer(found[id(parent[0])], site, done, document)
            continue
        at, target, place = step
        if id(target) in longest:
            found[id(node)] = longer(found[id(node)], at, longest[id(target)], place.document)
        elif id(target) not in found:  # not on the chain already
            found[id(target)] = (0, "", ())
            path.append((target, hops(target, place.pointer, place.base), at, place.document))
    count, start, through = longest[id(top)]
    if count <= MAX_HOPS:
        return None
    others = list(dict.fromkeys(schema_place_of(other) or other for other in through if other != uri))
    by_way = f", by way of {' and '.join(others)}" if others else ""
    return f'has "$ref"s that go through more than {MAX_HOPS} schemas in a row (from the "$ref" at {start}{by_way}), more than the toolkit follows'


def _taken_id(name: str, named: Mapping[str, str], documents: Mapping[str, tuple[Any, str | None, _Refs | None]], toolkit_uris: Collection[str]) -> str | None:
    """Why a ``$id`` inside the schema file *name* gives its schema a URI another schema has; ``None`` when none does.

    A URI names one schema: the crawl of the validator's registry would put the inner schema in the place of the other
    (a toolkit schema, then read so for every step file; another extension's; the file's own; another inner schema of the
    file).  The words are those of a
    wrong ``$id`` at the top (``_wrong_id``), with the pointer of the ``$id``.
    """
    own = documents[name][2]
    taken = {uri: "of a toolkit schema" for uri in toolkit_uris}
    for other, extension_id in named.items():
        place = f"{EXTENSIONS_DIR_NAME}/{other}"
        refs = documents[other][2]
        taken[uri_of(extension_id)] = "of this file itself" if other == name else f"of the schema {place}"
        if other != name and refs is not None:
            taken.update({uri: f"of the schema {place}" for _pointer, uri in refs.ids})
    for pointer, uri in own.ids if own is not None else ():
        if uri in taken:
            return (
                f'has at {pointer} the "$id" {taken[uri]} ("{uri}"); a "$id" inside a file gives its schema that URI, '
                "and a URI names one schema: remove it, or give it a URI no other schema has"
            )
        taken[uri] = f"of the schema at {pointer.removesuffix('/$id')} of this file"
    return None


def _wording_of(keywords: list[str]) -> str:
    """The keywords a loop runs through, for its words: the ones that apply in place, or the reference keyword alone."""
    applying = [word for word in keywords if word not in _REF_KEYWORDS]
    return " and ".join(dict.fromkeys(applying or keywords))


def _self_reference(uri: str, documents: Mapping[str, Any]) -> str | None:
    """The reason when a definition of the schema *uri* refers to itself in place (``IN_PLACE``); ``None`` when none does.

    *documents* maps a URI to its document: *uri* alone for the file by itself, every extension schema of the folder
    for a loop that runs through another file too (``_folder_loop``).  Such a definition applies to an instance again
    and again without ever reaching a property or an item of it, so no reader (nor the validator) can judge an item by
    it.  A schema that refers to itself below ``properties`` or ``items`` (a tree) reaches a smaller part of the
    instance each time and is no such schema.  Only a loop through a schema of *uri* is its mistake (a loop of another
    file alone is that file's).  The words name the keywords the loop runs through and the other files it runs through;
    the definition named is the first one of *uri* the walk of the file in document order finds on a loop.  Each
    reference is read by ``RefReader``, against the base in force where it stands.
    """
    reader = RefReader(documents)
    Step = tuple[dict[str, Any], str, SchemaPlace | None]  # (the schema it leads to, the keyword, the place of the reference)

    def edges(node: dict[str, Any]) -> list[Step]:
        """Each step in place from the schema *node*."""
        at = reader.place_of(node)
        found: list[Step] = []
        for keyword in _REF_KEYWORDS:
            ref = node.get(keyword)
            hit = reader.target(ref, at.base, node) if isinstance(ref, str) and at is not None else None
            if hit is not None and isinstance(hit[0], dict):
                found.append((hit[0], keyword, SchemaPlace(at.document, f"{at.pointer}/{keyword}", at.base)))
        found.extend((branch, keyword, None) for keyword, _pointer, branch in in_place(node) if isinstance(branch, dict))
        return found

    def place(at: SchemaPlace) -> str:
        return at.pointer if at.document == uri else f"{schema_place_of(at.document) or at.document} {at.pointer}"

    def loop_words(loop: list[dict[str, Any]], keywords: list[str], site: SchemaPlace | None, target: dict[str, Any]) -> str | None:
        places = [reader.place_of(node) for node in loop]
        own = [found for found in places if found is not None and found.document == uri]
        if not own:
            return None  # a loop of another file alone: that file's mistake
        target_place = reader.place_of(target)
        named = target_place if target_place is not None and target_place.document == uri else own[0]
        others = list(dict.fromkeys(schema_place_of(found.document) or found.document for found in places if found is not None and found.document != uri))
        by_way = f" by way of {' and '.join(others)}" if others else ""
        closing = f' (the "{site.pointer.rsplit("/", 1)[1]}" at {place(site)})' if site else ""
        return f'has the definition "#{named.pointer}", which refers to itself through {_wording_of(keywords)}{by_way}{closing}, so no item can be judged by it'

    done: set[int] = set()
    for _pointer, _base, start in _subschemas(documents[uri], "", uri):
        if id(start) in done:
            continue
        path: list[tuple[dict[str, Any], Iterator[Step], str]] = [(start, iter(edges(start)), "")]
        on_path = {id(start)}  # path: (schema, the steps left from it, the keyword that led to it)
        while path:
            at, steps, _via = path[-1]
            step = next(steps, None)
            if step is None:
                path.pop()
                on_path.discard(id(at))
                done.add(id(at))
                continue
            target, keyword, site = step
            if id(target) in on_path:
                first = next(index for index, frame in enumerate(path) if frame[0] is target)
                words = loop_words([frame[0] for frame in path[first:]], [frame[2] for frame in path[first + 1:]] + [keyword], site, target)
                if words:
                    return words
                continue
            if id(target) not in done:
                on_path.add(id(target))
                path.append((target, iter(edges(target)), keyword))
    return None


def _reaches_the_folder(refs: _Refs, folder: Mapping[str, Any]) -> bool:
    """Whether a reference of the schema *refs* names another extension schema of the folder (*folder*: URI to document)."""
    named = {RefReader.uri_named(ref, base)[0] for _pointer, base, ref in refs.sites}
    return refs.uri in folder and any(uri in folder and uri != refs.uri for uri in named)


def _folder_loop(refs: _Refs, folder: Mapping[str, Any]) -> str | None:
    """``_self_reference`` of the schema *refs* tells of over every extension schema of the folder; ``None`` at once
    when no reference of it names another schema of the folder."""
    return _self_reference(refs.uri, folder) if _reaches_the_folder(refs, folder) else None


def _folder_chain(refs: _Refs, folder: Mapping[str, Any]) -> str | None:
    """``_ref_chain`` of the schema *refs* over every extension schema of the folder: a chain that runs on into another
    file is refused on the file it starts in; ``None`` at once when no reference of it names another schema of the folder."""
    return _ref_chain(refs.uri, folder) if _reaches_the_folder(refs, folder) else None


def _refused_target(refs: _Refs, folder: Mapping[str, Any], named: Mapping[str, str], refused: Mapping[str, str]) -> str | None:
    """The reason when a reference of the schema *refs* tells of names a refused schema of the folder; ``None`` when none does.

    The validator's registry holds no refused schema, so such a reference would resolve to nothing when the data file
    is validated: the referring file is refused instead, with words that send the author to the file at fault.
    """
    refused_uris = {uri_of(extension_id): f"{EXTENSIONS_DIR_NAME}/{name}" for name, extension_id in named.items() if name in refused}
    if not refused_uris:
        return None
    reader = RefReader(folder)
    for pointer, base, ref in refs.sites:
        hit = reader.target(ref, base)
        uri = hit[1].document if hit is not None else RefReader.uri_named(ref, base)[0]
        if uri in refused_uris and uri != refs.uri:
            return (
                f"refers at {pointer} ({json.dumps(ref)}) to the schema {refused_uris[uri]}, which is refused: "
                "correct that file first (its own finding says why)"
            )
    return None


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
    """The reason when a reference of the schema *refs* tells of resolves to nothing; ``None`` when each one resolves.

    *folder* maps the URI of each extension schema of the folder to its document.  *toolkit* is what the caller
    handed as the toolkit (``find_host_schemas``): the documents of its URIs, its URIs alone, or nothing.  Each
    reference is read by ``RefReader`` (the validator's reading): one into a meta-schema of JSON Schema is judged as
    any other.
    """
    named = [(pointer, base, ref, *RefReader.uri_named(ref, base)) for pointer, base, ref in refs.sites]
    documents = dict(folder)
    if isinstance(toolkit, Mapping):
        documents.update({uri: toolkit[uri] for *_site, uri, _fragment in named if uri not in documents and isinstance(toolkit.get(uri), dict)})
    reader = RefReader(documents)
    misses: list[tuple[str, str, str]] = []
    for pointer, base, ref, target, fragment in named:
        if not reader.knows(target):
            if toolkit and target not in toolkit:  # else: the toolkit has it and gave no document, or there is no toolkit
                misses.append((pointer, ref, _no_such_uri(target)))
            continue
        try:
            reader.lookup(ref, base)
        except (Unresolvable, ValueError, TypeError):
            where = "this file has nothing at" if target == refs.uri else f'the schema "{target}" has nothing at'
            misses.append((pointer, ref, f"{where} #{fragment}"))
    if not misses:
        return None
    pointer, ref, where = misses[0]
    more = len(misses) - 1
    tail = f'; {more} more "$ref" of this file resolve{"s" if more == 1 else ""} to nothing' if more else ""
    return f'has a "{pointer.rsplit("/", 1)[1]}" that resolves to nothing at {pointer} ({json.dumps(ref)}): {where}{tail}'


def _no_such_uri(uri: str) -> str:
    return f'no schema has the URI "{uri}", in the toolkit or in the {EXTENSIONS_DIR_NAME} folder'
