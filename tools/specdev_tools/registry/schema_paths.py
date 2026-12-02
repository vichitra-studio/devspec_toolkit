"""Flatten JSON Schemas into an inventory of property paths.

A path names a node of the data a schema describes: ``apis[].path`` is the ``path``
property of each entry of the ``apis`` array, ``environments{}`` is the value of a map.
Each path records the node's effective ``type`` and ``enum`` and its own ``$ref``, which is
what the schema-change rows compare. Core ``$ref`` targets are expanded in place, guarded against
cycles, and keys such as ``properties``/``items`` are read as schema keywords only at
schema level, so a property that is itself named ``description`` is kept.
"""
from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from specdev_tools.core.host_schemas import RefReader, SchemaPlace

CORE_PREFIX = "core/"
_SCHEMA_SUFFIX = ".schema.json"
_COMBINATORS = ("allOf", "anyOf", "oneOf")
_BRANCHES = ("if", "then", "else")
_MAP_KEYWORDS = ("additionalProperties",)

SchemaDocs = Mapping[str, dict[str, Any]]


class SchemaPathError(ValueError):
    """Raised when a schema cannot be flattened (unresolvable ``$ref``, malformed file)."""


@dataclass(frozen=True)
class PathInfo:
    """Facts of one flattened path: effective ``type``, the node's own ``$ref``, effective ``enum``."""

    type: str | None
    ref: str | None
    enum: tuple[Any, ...] | None = None


def index_by_id(docs: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Map each document's ``$id`` to the document; documents without ``$id`` are skipped."""
    return {doc["$id"]: doc for doc in docs if "$id" in doc}


def _type_of(node: dict[str, Any]) -> str | None:
    """The node's ``type`` as one string; a type list becomes its sorted members joined by ``|``."""
    declared = node.get("type")
    if isinstance(declared, list):
        return "|".join(sorted(str(member) for member in declared))
    return declared if isinstance(declared, str) else None


def _enum_of(node: dict[str, Any]) -> tuple[Any, ...] | None:
    """The node's ``enum`` values in declared order, or ``None`` when it declares none."""
    declared = node.get("enum")
    return tuple(declared) if isinstance(declared, list) else None


class _Walker:
    """One flattening run: accumulates paths into ``out`` while expanding refs.

    Each ``$ref`` is read by ``RefReader`` (the validator's reading), against the base in force where it stands.
    """

    def __init__(self, reader: RefReader) -> None:
        self._reader = reader
        self.out: dict[str, PathInfo] = {}

    def walk(self, node: Any, path: str, base: str, stack: tuple[str, ...]) -> None:
        """Record *node* at *path*, then descend into refs, properties, items and combinators; *base* is the base URI in force at *node*."""
        if not isinstance(node, dict):
            return
        ref = node.get("$ref")
        target: tuple[dict[str, Any], SchemaPlace] | None = None
        if isinstance(ref, str):
            target = self._reader.target(ref, base, node)
            if target is None:
                raise SchemaPathError(f"unresolvable $ref {ref!r}")
        node_type = _type_of(node) or (_type_of(target[0]) if target else None)
        node_enum = _enum_of(node) or (_enum_of(target[0]) if target else None)
        if path:
            self._record(path, PathInfo(node_type, ref if isinstance(ref, str) else None, node_enum))
        if target:
            key = f"{target[1].document}#{target[1].pointer}"
            if key not in stack:
                self.walk(target[0], path, target[1].base, (*stack, key))
        self._descend(node, path, base, stack)

    def _record(self, path: str, info: PathInfo) -> None:
        """Store a path, filling a missing type, ref or enum from a later visit of the same path."""
        known = self.out.get(path)
        if known is not None:
            info = PathInfo(known.type or info.type, known.ref or info.ref, known.enum or info.enum)
        self.out[path] = info

    def _descend(self, node: dict[str, Any], path: str, base: str, stack: tuple[str, ...]) -> None:
        """Walk the children of *node*: properties, array items, map values, combinators (each ``$ref`` below is read
        against the base in force where it stands, which the reader knows of every schema of the documents)."""
        properties = node.get("properties")
        if isinstance(properties, dict):
            for name, child in properties.items():
                self.walk(child, f"{path}.{name}" if path else name, base, stack)
        self.walk(node.get("items"), f"{path}[]", base, stack)
        for keyword in _MAP_KEYWORDS:
            self.walk(node.get(keyword), f"{path}{{}}", base, stack)
        pattern_properties = node.get("patternProperties")
        if isinstance(pattern_properties, dict):
            for child in pattern_properties.values():
                self.walk(child, f"{path}{{}}", base, stack)
        for keyword in _COMBINATORS:
            for branch in node.get(keyword, ()):
                self.walk(branch, path, base, stack)
        for keyword in _BRANCHES:
            self.walk(node.get(keyword), path, base, stack)


def flatten_schema(doc: dict[str, Any], docs: SchemaDocs, include_defs: bool = False) -> dict[str, PathInfo]:
    """Flatten *doc* into ``{path: PathInfo}``, expanding ``$ref`` targets found in *docs*.

    With ``include_defs`` every ``$defs`` entry is also walked at ``$defs.<name>`` (for core
    schemas, whose definitions are not reachable from a root). Raises ``SchemaPathError`` on
    an unresolvable ``$ref``.
    """
    return _flatten(doc, RefReader(docs), include_defs)


def _flatten(doc: dict[str, Any], reader: RefReader, include_defs: bool) -> dict[str, PathInfo]:
    """``flatten_schema`` of *doc*, its ``$ref`` read by *reader* (one for every file of a folder)."""
    walker = _Walker(reader)
    base = doc.get("$id", "")
    walker.walk(doc, "", base, ())
    if include_defs:
        for name, definition in doc.get("$defs", {}).items():
            walker.walk(definition, f"$defs.{name}", base, ())
    return walker.out


def schema_name(schema_dir: Path, file: Path) -> str:
    """Inventory key of a schema file: ``00_charter``, or ``core/atoms`` below ``core/``."""
    stem = file.name.removesuffix(_SCHEMA_SUFFIX)
    return f"{CORE_PREFIX}{stem}" if file.parent == schema_dir / "core" else stem


def flatten_schema_dir(schema_dir: Path) -> dict[str, dict[str, PathInfo]]:
    """Flatten every ``*.schema.json`` of *schema_dir* and its ``core/`` folder.

    Returns ``{schema name: {path: PathInfo}}``. All schema files below *schema_dir* (including
    ``infra/``) are available for ``$ref`` expansion. Raises ``SchemaPathError`` for a file that
    is not valid JSON or has an unresolvable ``$ref``.
    """
    loaded: dict[Path, dict[str, Any]] = {}
    for file in sorted(schema_dir.rglob(f"*{_SCHEMA_SUFFIX}")):
        try:
            loaded[file] = json.loads(file.read_text(encoding="utf-8"))
        except ValueError as exc:  # not UTF-8 or not JSON
            raise SchemaPathError(f"{file}: invalid JSON: {exc}") from exc
    reader = RefReader(index_by_id(loaded.values()))
    listed = [f for f in loaded if f.parent in (schema_dir, schema_dir / "core")]
    return {
        schema_name(schema_dir, file): _flatten(loaded[file], reader, include_defs=file.parent.name == "core")
        for file in listed
    }
