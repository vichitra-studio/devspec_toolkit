"""Annotation reader and lint for the spec-graph ``x-node`` / ``x-link`` keywords.

``collect_annotations`` reads every schema registered in ``tools/schema_registry.json`` (over
``SchemaRegistry.store``) with the walk of the kinds (``annotation_scan.HostWalk``), run from the top of each schema
with ``Sightings`` as its observer: the lint checks what that walk visits, with its own context, and records for every
``x-node`` / ``x-link`` object its definition site (schema URI, JSON pointer).  ``schema_nav.effective_schema`` returns
merged copies and loses the origin, so it cannot tell one shared definition from a true duplicate.

``lint_annotations`` returns issues whose text starts with a stable ``ANNOT-NN``
prefix.  They are toolkit-author diagnostics, not ``SpecError`` codes.

When the toolkit has no ``vc:core:graph`` registry entry, or no schema carries
``x-node`` / ``x-link``, the scan yields nothing and the lint is a no-op, so the
legacy registry output is unchanged.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any

from jsonschema import Draft202012Validator

from specdev_tools.core.host_schemas import DESCRIBING, SchemaPlace, in_place, pointer_token, schema_place_of
from specdev_tools.core.registry import SchemaRegistry, get_shared_registry

GRAPH_URI = "vc:core:graph"
_KEBAB = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_OBLIGATION_ROLES = frozenset({"obligation-system", "obligation-delivery"})
_ID_ATOM_REFS = frozenset({
    "vc:core:atoms#kebabId",
    "vc:core:atoms#screamingSnakeId",
    "vc:core:graph#nodeId",
})
_EXTERNAL_KINDS = frozenset({"seed"})
# Keys whose values are data, not subschemas.
_DATA_KEYS = frozenset({"x-node", "x-link", "enum", "const", "default", "examples", "required"})
ITEM_KEYWORDS = ("items", "additionalProperties")
"""The keywords whose schema describes each member of the value, not the value (2020-12 §10.3.1.2, §10.3.2.3): the name
of a field, and the item a link stands on, reset there.  The one list of them, for the walk of the kinds (its edges,
``HostWalk._edges``) and the lint."""

Site = tuple[str, str]  # (schema URI, JSON pointer)
Under = tuple[str, str, str]  # (a keyword of IN_PLACE that describes no value: "not" or "if", its schema file, its JSON pointer)
Field = tuple[Any, str]  # (the schema a field starts at: its property schema, an item schema or the top of a file; its base URI)
_MEMBERS = re.compile(r"^\.([^.\[\]{}]+)(\[\]|\{\})$")
"""The walk's path of the members of a property of an item (``.verified_by[]``, ``.verified_by{}``)."""


class AnnotationError(ValueError):
    """Raised by ``generate_registry`` when the annotation lint finds issues."""

    def __init__(self, issues: list[str]):
        self.issues = list(issues)
        super().__init__(
            f"{len(self.issues)} annotation issue(s):\n" + "\n".join(f"  {i}" for i in self.issues)
        )


@dataclass
class NodeDecl:
    """One ``x-node`` declaration, identified by its definition site."""

    kind: Any
    value: Any
    site: Site
    path: str
    schema_file: str
    container: dict
    uri: str
    reached: bool = False
    """Whether the walk reached the declaration other than under ``not`` or ``if`` (``Under``)."""
    under: list[Under] = field(default_factory=list)
    """Each ``not`` or ``if`` the declaration was reached under, when it was reached only there."""
    items_under: list[Under] = field(default_factory=list)
    """Each ``not`` or ``if`` under which the collection holds an ``items`` (``additionalProperties`` when map keyed)."""
    unreached: bool = False
    """Whether the walk never reached it, under ``not``/``if`` or not: it stands where no schema of the graph refers to it."""
    collection: Field | None = None
    """The field the collection is (the schema it starts at): its item schemas are read from it as a whole."""


@dataclass
class LinkDecl:
    """One ``x-link`` declaration, identified by (definition site, field name)."""

    field_name: str | None
    value: Any
    site: Site
    path: str
    schema_file: str
    container: dict
    uri: str
    holders: set[str] = field(default_factory=set)
    under: list[Under] = field(default_factory=list)
    """Each ``not`` or ``if`` the declaration was reached under, when it was reached only there."""
    unreached: bool = False
    """Whether the walk never reached it."""
    fields: list[Field] = field(default_factory=list)
    """The field the link is on (the schema it starts at), once for each place an item has it."""
    misplaced: str | None = None
    """For a link the walk reached on no field of an item: ``items`` or ``additionalProperties`` (it stands on what they
    describe of the field *field_name*), ``no property``, or ``off the item`` (a property further down)."""


@dataclass
class Duplicate:
    """Two or more declarations of one collection (``x-node``) or of one field of an item (``x-link``)."""

    annotation: str
    decls: list[Any]
    field_name: str | None = None
    kind: str | None = None
    """The kind whose item has the field (``x-link``)."""


@dataclass
class AnnotationDecls:
    nodes: list[NodeDecl] = field(default_factory=list)
    links: list[LinkDecl] = field(default_factory=list)
    registry: SchemaRegistry | None = None
    graph_present: bool = False
    refused_nodes: list[NodeDecl] = field(default_factory=list)
    """The ``x-node`` declarations the walk reached only under ``not``/``if``, or never: for the lint to refuse, read by nothing else."""
    refused_links: list[LinkDecl] = field(default_factory=list)
    """The ``x-link`` declarations the walk reached on no field of an item, or never (the lint's alone, as above)."""
    duplicates: list[Duplicate] = field(default_factory=list)
    """The collections and fields declared more than once; their declarations are in neither list above nor in *nodes*/*links*."""

    @property
    def empty(self) -> bool:
        return not self.graph_present or not (self.nodes or self.links or self.refused_nodes or self.refused_links or self.duplicates)


class SchemaRefs:
    """``$ref`` resolution over a registry's raw schema store (no merging, origin kept).

    A ``$ref`` is read by the registry's one reader (``SchemaRegistry.ref_reader``, the validator's reading), so the
    walk of the kinds of a schema reads it as the check that accepted the schema did.
    """

    def __init__(self, registry: SchemaRegistry):
        self.reg = registry
        self.store = registry.store
        self.reader = registry.ref_reader()

    def file_of(self, uri: str) -> str:
        """Repo-relative file of the schema document *uri*, or *uri* itself when unmapped.

        The extension schema of a host is named by its place in the spec folder
        (``extensions/ext_01_database.schema.json``), not by the absolute path the registry holds for it.
        """
        rel = self.reg.map.get(uri)
        return (schema_place_of(uri) or rel) if rel else uri

    def target(self, ref: str, uri: str = "", holder: Any = None) -> tuple[Any, SchemaPlace] | None:
        """What *ref* names and where it lies (``RefReader.target``), or ``None`` when it names no schema of the store.

        *ref* is read against the base in force at *holder*, the schema object of the store that holds it, and
        against the base URI *uri* when the walk has no such object.
        """
        return self.reader.target(ref, uri, holder)

    def resolve(self, ref: str, uri: str = "", holder: Any = None) -> tuple[Any, str, str] | None:
        """``(target, the base URI in force at the target, its JSON pointer in its document)`` of *ref*, or ``None`` (``target``).

        The base URI is the one to read the target's own ``$ref`` against: the URI of its document, or of the nearest
        ``$id`` above it inside the document.
        """
        hit = self.target(ref, uri, holder)
        return None if hit is None else (hit[0], hit[1].base, hit[1].pointer)


@dataclass
class Sighting:
    """One visit of the walk of the kinds to a schema that holds an ``x-node`` or ``x-link``, with the walk's context."""

    run: str
    """The URI of the schema the walk started at."""
    scope: Any
    """The ``ScanNode`` whose item the walk is in, or ``None``."""
    field_name: str | None
    rel: str
    """The walk's path in the item of *scope* (``.name``, ``[]``, ``{}``)."""
    field: Field
    under: Under | None

    @property
    def on_item(self) -> bool:
        """Whether the schema is in place of a property of the item of *scope*: its own field, not one further down."""
        return self.under is None and self.scope is not None and self.field_name is not None and self.rel == f".{self.field_name}"


def _unique(values: Any) -> list[Any]:
    return list(dict.fromkeys(value for value in values if value is not None))


class Sightings:
    """What the walk of the kinds (``annotation_scan.HostWalk``) visits, for the lint: one walk (the lead's ruling of round 7).

    ``collect_annotations`` runs the walk from the top of every schema of the store with this as its observer.  The
    walk reports each schema it visits that holds an ``x-node`` or ``x-link`` (``node``, ``link``) with its own context:
    the item it is in, the field and the schema the field starts at, and the ``not`` or ``if`` it went through (entered
    for the lint alone).  The scan of the whole store here gives every annotation its site, and those the walk never
    visits are "reached from no item".
    """

    def __init__(self, refs: SchemaRefs):
        self.refs = refs
        self.run = ""
        self.sites: dict[int, Site] = {}
        self.annotated: list[tuple[Site, dict]] = []
        """Every schema of the store that holds an ``x-node`` or ``x-link``, with its site, in document order."""
        self.nodes: dict[int, list[Sighting]] = {}
        self.links: dict[int, list[Sighting]] = {}
        self.items_under: dict[int, list[Under]] = {}
        """By the id of an ``x-node`` value: each ``not`` or ``if`` under which its collection holds an item schema."""
        self._scan()

    def _scan(self) -> None:
        for uri, doc in self.refs.store.items():
            pending: list[tuple[Any, str]] = [(doc, "")]
            while pending:
                value, ptr = pending.pop()
                if isinstance(value, list):
                    pending.extend(reversed([(sub, f"{ptr}/{index}") for index, sub in enumerate(value)]))
                    continue
                if not isinstance(value, dict) or id(value) in self.sites:
                    continue
                self.sites[id(value)] = (uri, ptr)
                if "x-node" in value or "x-link" in value:
                    self.annotated.append(((uri, ptr), value))
                pending.extend(reversed([(sub, f"{ptr}/{pointer_token(k)}") for k, sub in value.items() if k not in _DATA_KEYS]))

    def under(self, keyword: str, holder: Any, pointer: str) -> Under:
        """The ``Under`` of the keyword *keyword* of the schema *holder*, at *pointer* below it."""
        uri, ptr = self.sites.get(id(holder), ("", ""))
        return keyword, self.refs.file_of(uri), f"{ptr}{pointer}"

    def node(self, holder: dict, scope: Any, rel: str, field: Field, under: Under | None) -> None:
        self.nodes.setdefault(id(holder), []).append(Sighting(self.run, scope, None, rel, field, under))

    def link(self, holder: dict, scope: Any, field_name: str | None, rel: str, field: Field, under: Under | None) -> None:
        self.links.setdefault(id(holder), []).append(Sighting(self.run, scope, field_name, rel, field, under))

    def item_under(self, value: Any, under: Under) -> None:
        found = self.items_under.setdefault(id(value), [])
        if under not in found:
            found.append(under)

    def decls(self, registry: SchemaRegistry) -> AnnotationDecls:
        """The declarations, sorted by what the walk saw of each."""
        decls = AnnotationDecls(registry=registry, graph_present=True)
        groups: dict[tuple[Any, ...], dict[int, Any]] = {}  # one collection, or one field of an item: its declarations by holder
        kinds: dict[tuple[Any, ...], str] = {}
        for site, holder in self.annotated:
            if "x-node" in holder:
                self._node(site, holder, decls, groups)
            if "x-link" in holder:
                self._links(site, holder, decls, groups, kinds)
        self._duplicates(decls, groups, kinds)
        return decls

    def _node(self, site: Site, holder: dict, decls: AnnotationDecls, groups: dict[tuple[Any, ...], dict[int, Any]]) -> None:
        value = holder["x-node"]
        kind = value.get("kind") if isinstance(value, dict) else None
        decl = NodeDecl(kind, value, site, site[1] or "/", self.refs.file_of(site[0]), holder, site[0])
        seen = self.nodes.get(id(holder), [])
        placed = [sighting for sighting in seen if sighting.under is None]
        if not placed:
            decl.under, decl.unreached = _unique(sighting.under for sighting in seen), not seen
            decls.refused_nodes.append(decl)
            return
        decl.reached, decl.collection = True, placed[0].field
        decl.items_under = list(self.items_under.get(id(value), []))
        decls.nodes.append(decl)
        for sighting in placed:
            groups.setdefault(("x-node", sighting.run, id(sighting.scope), sighting.rel), {})[id(holder)] = decl

    def _links(
        self, site: Site, holder: dict, decls: AnnotationDecls, groups: dict[tuple[Any, ...], dict[int, Any]], kinds: dict[tuple[Any, ...], str],
    ) -> None:
        file, path = self.refs.file_of(site[0]), site[1] or "/"
        seen = self.links.get(id(holder), [])
        placed = [sighting for sighting in seen if sighting.on_item]
        by_name: dict[str, LinkDecl] = {}
        for sighting in placed:
            name = sighting.field_name
            assert name is not None
            decl = by_name.get(name)
            if decl is None:
                decl = by_name[name] = LinkDecl(name, holder["x-link"], site, path, file, holder, site[0])
                decls.links.append(decl)
            decl.holders.add(sighting.scope.kind)
            if all(known[0] is not sighting.field[0] for known in decl.fields):
                decl.fields.append(sighting.field)
            key = ("x-link", sighting.run, id(sighting.scope), name)
            groups.setdefault(key, {})[id(holder)] = decl
            kinds[key] = sighting.scope.kind
        if placed:
            return
        decl = LinkDecl(None, holder["x-link"], site, path, file, holder, site[0], unreached=not seen)
        decl.under = _unique(sighting.under for sighting in seen)
        normal = next((sighting for sighting in seen if sighting.under is None), None)
        if normal is not None:
            decl.misplaced, decl.field_name = _misplacement(normal)
        else:
            decl.field_name = next((sighting.field_name for sighting in seen if sighting.field_name is not None), None)
        decls.refused_links.append(decl)

    @staticmethod
    def _duplicates(decls: AnnotationDecls, groups: dict[tuple[Any, ...], dict[int, Any]], kinds: dict[tuple[Any, ...], str]) -> None:
        """Take each collection and each field of an item that more than one declaration reaches out of *decls*, as a ``Duplicate``."""
        named: set[frozenset[int]] = set()
        out: set[int] = set()
        for key, found in groups.items():
            members = frozenset(id(decl) for decl in found.values())
            if len(members) < 2 or members in named:
                continue
            named.add(members)
            out |= members
            ordered = sorted(found.values(), key=lambda decl: (decl.schema_file, decl.path))
            decls.duplicates.append(Duplicate(key[0], ordered, key[3] if key[0] == "x-link" else None, kinds.get(key)))
        if out:
            decls.nodes = [decl for decl in decls.nodes if id(decl) not in out]
            decls.links = [decl for decl in decls.links if id(decl) not in out]


def _misplacement(sighting: Sighting) -> tuple[str, str | None]:
    """Why a link the walk reached is on no field of an item, and the field it names (``LinkDecl.misplaced``)."""
    if sighting.field_name is not None:
        return "off the item", sighting.field_name
    members = _MEMBERS.match(sighting.rel) if sighting.scope is not None else None
    if members is not None:
        return ("items" if members.group(2) == "[]" else "additionalProperties"), members.group(1)
    return "no property", None


def collect_annotations(repo_root: str, spec_root: str | None = None) -> AnnotationDecls:
    """Collect node and link declarations from every registered schema of *repo_root*.

    With *spec_root* (a spec folder) the accepted extension schemas of that folder are read too
    (``core/host_schemas.py``): ``graph.host_kinds`` passes it; the generator never does, so nothing of a host
    reaches a generated file.
    """
    root = os.path.abspath(repo_root)
    if not (
        os.path.exists(os.path.join(root, "tools", "schema_registry.json"))
        or os.path.exists(os.path.join(root, "schema_registry.json"))
    ):
        return AnnotationDecls()
    reg = get_shared_registry(root, spec_root)
    if GRAPH_URI not in reg.store:
        return AnnotationDecls(registry=reg)
    from specdev_tools.registry.annotation_scan import HostWalk  # the walk of the kinds; its module imports this one

    sightings = Sightings(SchemaRefs(reg))
    reader = SchemaReader(sightings.refs)
    for uri, doc in reg.store.items():
        if isinstance(doc, dict):
            sightings.run = uri
            HostWalk(sightings.refs, reader, sightings).run(uri)
    return sightings.decls(reg)


# ---------------------------------------------------------------------------
# Lint
# ---------------------------------------------------------------------------

class SchemaReader:
    """Read helpers over the raw store, following ``$ref`` chains."""

    def __init__(self, refs: SchemaRefs):
        self.refs = refs

    def follow(self, node: Any, uri: str) -> tuple[Any, str]:
        """The end of the ``$ref`` chain of *node* (read against the base URI *uri*) and the base URI in force there.

        A chain that comes back to a schema it passed ends there (a loop is the acceptance check's to refuse).
        """
        seen: set[int] = set()
        while isinstance(node, dict) and isinstance(node.get("$ref"), str) and id(node) not in seen:
            seen.add(id(node))
            hit = self.refs.resolve(node["$ref"], uri, node)
            if hit is None:
                break
            node, uri = hit[0], hit[1]
        return node, uri

    def get(self, node: Any, uri: str, key: str) -> tuple[Any, str]:
        """Value of *key* on node, else on its ``$ref`` chain; (None, uri) if absent."""
        seen: set[int] = set()
        while isinstance(node, dict) and id(node) not in seen:
            if key in node:
                return node[key], uri
            seen.add(id(node))
            hit = self.refs.resolve(node["$ref"], uri, node) if isinstance(node.get("$ref"), str) else None
            if hit is None:
                break
            node, uri = hit[0], hit[1]
        return None, uri

    def all_of(self, node: Any, uri: str) -> list[tuple[dict[str, Any], str]]:
        """*node* and every schema its ``allOf`` reaches, through ``$ref`` too, each once and with the base URI in force there.

        The schemas whose keywords all apply to an instance of *node*, at any depth (JSON Schema sets none), in the
        order of a depth-first reading.
        """
        return self.in_place(node, uri, ("allOf",))

    def in_place(self, node: Any, uri: str, keywords: tuple[str, ...] = DESCRIBING) -> list[tuple[dict[str, Any], str]]:
        """*node* and every schema it applies in place through *keywords* (by default ``DESCRIBING``: the keywords whose
        schema the value satisfies whenever it applies, ``not`` and ``if`` left out) and ``$ref``, each once and with the base URI in force there, in the order of a depth-first reading.

        A schema that holds a ``$ref`` is one of them too: 2020-12 applies its other keywords beside the reference (§8.2.3.1).
        """
        found: list[tuple[dict[str, Any], str]] = []
        seen: set[int] = set()
        pending: list[tuple[Any, str]] = [(node, uri)]
        while pending:
            current, base = pending.pop()
            if not isinstance(current, dict) or id(current) in seen:
                continue
            seen.add(id(current))
            found.append((current, base))
            reached = [(sub, base) for keyword, _below, sub in in_place(current) if keyword in keywords]
            hit = self.refs.resolve(current["$ref"], base, current) if isinstance(current.get("$ref"), str) else None
            if hit is not None:
                reached.insert(0, (hit[0], hit[1]))
            pending.extend(reversed(reached))
        return found

    def item_schemas(self, node: Any, uri: str, map_keyed: bool = False) -> list[tuple[dict[str, Any], str]]:
        """The schemas of an item of the collection *node* (the field of an ``x-node``), each with its base URI.

        The ``items`` (``additionalProperties`` when *map_keyed*) of *node* and of each schema it applies in place
        (``in_place``: ``$ref`` and ``DESCRIBING``).  Every one of them applies to each item (2020-12 §10.2.1.1,
        §10.3.1.2), so the item is all of them: the lint and the walk of the kinds read the same list.
        """
        key = "additionalProperties" if map_keyed else "items"
        return [(schema[key], base) for schema, base in self.in_place(node, uri) if isinstance(schema.get(key), dict)]

    def properties(self, node: Any, uri: str) -> dict[str, Any]:
        """The properties of the item *node*: the union of ``properties`` of it and of every schema it applies in place
        (``in_place``: ``$ref`` and ``DESCRIBING``), as the walk of the kinds reads the fields of an item.  Through
        ``$ref`` and ``allOf`` the later declaration of a name wins; a schema reached through another keyword (``then``,
        ``anyOf``, ...) only adds a name, never replaces one, since it may restate a property to narrow it for some
        values only (as ``schema_nav.effective_schema`` reads it).  What must hold of every item (``required``, the rule
        in ``allOf``) is read through ``all_of``."""
        out: dict[str, Any] = {}
        always = self.all_of(node, uri)
        for schema, base in always:
            props = schema.get("properties")
            if isinstance(props, dict):
                out.update((name, (sub, base)) for name, sub in props.items())
        held = {id(schema) for schema, _ in always}
        for schema, base in self.in_place(node, uri):
            props = schema.get("properties")
            if id(schema) not in held and isinstance(props, dict):
                for name, sub in props.items():
                    out.setdefault(name, (sub, base))
        return out

    def all_of_refs(self, node: Any, uri: str) -> set[str]:
        """The ``$ref`` of every ``allOf`` branch of *node* and of the schemas its ``allOf`` reaches."""
        return {
            branch["$ref"]
            for schema, _ in self.all_of(node, uri)
            for branch in schema.get("allOf") or []
            if isinstance(branch, dict) and isinstance(branch.get("$ref"), str)
        }

    def is_string(self, node: Any, uri: str, _seen: frozenset[int] = frozenset()) -> bool:
        """Whether *node* only admits strings: ``type: string`` on it or its ``$ref`` chain, all of an ``anyOf``/``oneOf``, or one ``allOf`` branch."""
        if self.get(node, uri, "type")[0] == "string":
            return True
        cur, curi = self.follow(node, uri)
        if not isinstance(cur, dict) or id(cur) in _seen:
            return False
        seen = _seen | {id(cur)}
        for kw in ("anyOf", "oneOf"):
            branches = cur.get(kw)
            if isinstance(branches, list) and branches and all(self.is_string(b, curi, seen) for b in branches):
                return True
        return any(self.is_string(b, curi, seen) for b in cur.get("allOf") or [])

    def field_shape(self, fields: list[Field]) -> tuple[bool, str | None]:
        """Whether the field read as a whole (each schema of *fields* and what it applies in place) is an array, and the
        id atom its items ``$ref`` (``None`` when they name none).

        Not ``schema_nav.effective_schema``: it takes only ``properties`` and ``required`` from an ``allOf`` branch and
        reads no ``dependentSchemas``, so the type of a field split over a ``$ref`` and a branch would be lost.
        """
        schemas = [schema for root, base in fields for schema, _ in self.in_place(root, base)]
        refs = [schema["items"].get("$ref") for schema in schemas if isinstance(schema.get("items"), dict)]
        return any(schema.get("type") == "array" for schema in schemas), next((ref for ref in refs if ref in _ID_ATOM_REFS), None)


def _where(file: str, path: str) -> str:
    return f"{file} {path}"


def _errors_text(validator: Draft202012Validator, instance: Any) -> str:
    errs = sorted(validator.iter_errors(instance), key=lambda e: list(map(str, e.absolute_path)))
    return "; ".join(e.message for e in errs[:3])


def _lint_values(
    decls: AnnotationDecls, v_node: Draft202012Validator, v_link: Draft202012Validator
) -> tuple[list[str], list[NodeDecl], list[LinkDecl]]:
    """ANNOT-01: values validate against the annotation language; returns the valid decls."""
    issues: list[str] = []
    valid_nodes: list[NodeDecl] = []
    for n in decls.nodes:
        text = _errors_text(v_node, n.value)
        if text:
            issues.append(f"ANNOT-01 {_where(n.schema_file, n.path)}: invalid x-node: {text}")
        else:
            valid_nodes.append(n)
    valid_links: list[LinkDecl] = []
    for lk in decls.links:
        text = _errors_text(v_link, lk.value)
        if text:
            issues.append(f"ANNOT-01 {_where(lk.schema_file, lk.path)}: invalid x-link: {text}")
        else:
            valid_links.append(lk)
    return issues, valid_nodes, valid_links


def _lint_kinds(nodes: list[NodeDecl]) -> list[str]:
    """ANNOT-02: kebab-case kind names; one definition site per kind."""
    issues: list[str] = []
    sites_by_kind: dict[str, list[NodeDecl]] = {}
    for n in nodes:
        if not isinstance(n.kind, str):
            continue
        if not _KEBAB.match(n.kind):
            issues.append(f"ANNOT-02 {_where(n.schema_file, n.path)}: kind {n.kind!r} is not kebab-case")
        sites_by_kind.setdefault(n.kind, []).append(n)
    for kind, group in sorted(sites_by_kind.items()):
        if len(group) > 1:
            where = ", ".join(_where(g.schema_file, g.path) for g in group)
            issues.append(f"ANNOT-02 kind {kind!r} is declared at more than one site: {where}")
    return issues


def _node_items(sch: SchemaReader, n: NodeDecl) -> list[tuple[Any, str]] | str:
    """ANNOT-03 shape check: the item schemas of the collection and their URIs (``SchemaReader.item_schemas``), or the issue text when there is none."""
    loc = _where(n.schema_file, n.path)
    collection, base = n.collection if n.collection is not None else (n.container, n.uri)
    items = sch.item_schemas(collection, base, bool(n.value.get("map_keyed")))
    if items:
        return items
    if n.value.get("map_keyed"):
        return (
            f"ANNOT-03 {loc}: map_keyed node {n.kind!r} needs additionalProperties "
            "as an object schema holding the item schema"
        )
    return f"ANNOT-03 {loc}: node {n.kind!r} has no items schema"


def _under_words(under: Under, file: str) -> str:
    """``"if" at <pointer>`` (with the schema file when it is not *file*): where a ``not`` or ``if`` stands."""
    keyword, place, pointer = under
    return f'"{keyword}" at {pointer}' if place == file else f'"{keyword}" at {place} {pointer}'


def _lint_node(sch: SchemaReader, n: NodeDecl, covered: set[Under], refused: list[Site]) -> list[str]:
    """ANNOT-03 then ANNOT-08 for one valid node the walk reached; stops after ANNOT-03 when the item is missing.

    A node whose items stand only under ``not`` or ``if`` is one line naming the keyword (RR3 #1); the keyword is added
    to *covered*, so that the links it holds below give no line of their own.  A node with no item is added to
    *refused*: what stands inside it gives no line of its own either.
    """
    loc = _where(n.schema_file, n.path)
    found = _node_items(sch, n)
    if isinstance(found, str):
        refused.append(n.site)
        if not n.items_under:
            return [found]
        covered.update(n.items_under)
        return [
            f"ANNOT-03 {loc}: the items of node {n.kind!r} stand only under {_under_words(n.items_under[0], n.schema_file)}, "
            'which describes no item; move them beside the x-node, or to "then"/"else"'
        ]
    val = n.value
    issues: list[str] = []
    props = {name: held for item, iuri in found for name, held in sch.properties(item, iuri).items()}
    if not val.get("map_keyed"):
        id_name = val["id"]
        if id_name not in props:
            issues.append(f"ANNOT-03 {loc}: item schema of {n.kind!r} has no id property {id_name!r}")
        elif not sch.is_string(props[id_name][0], props[id_name][1]):
            issues.append(f"ANNOT-03 {loc}: id property {id_name!r} of {n.kind!r} is not a string")
    if val.get("top_of_graph") or val.get("role") == "record":
        return issues
    lc = props.get("lifecycle")
    if lc is None or not (isinstance(lc[0], dict) and lc[0].get("$ref") == f"{GRAPH_URI}#lifecycle"):
        issues.append(
            f"ANNOT-08 {loc}: item of {n.kind!r} must declare lifecycle as $ref {GRAPH_URI}#lifecycle"
        )
    if val.get("role") in _OBLIGATION_ROLES:
        for need in ("scope", "scope_reason"):
            if need not in props:
                issues.append(f"ANNOT-08 {loc}: obligation item of {n.kind!r} must declare {need}")
        if f"{GRAPH_URI}#scopeReasonRule" not in {ref for item, iuri in found for ref in sch.all_of_refs(item, iuri)}:
            issues.append(
                f"ANNOT-08 {loc}: obligation item of {n.kind!r} must carry "
                f"{GRAPH_URI}#scopeReasonRule in allOf"
            )
    return issues


def _lint_links(sch: SchemaReader, links: list[LinkDecl], verbs: set[str], declared: set[Any]) -> list[str]:
    """ANNOT-05 / ANNOT-07 per valid link on a field of an item: its verb, the field read as a whole, its kinds."""
    issues: list[str] = []
    for lk in links:
        loc = _where(lk.schema_file, lk.path)
        name = lk.field_name
        if name not in verbs:
            issues.append(f"ANNOT-05 {loc}: x-link field {name!r} is not a verb of linkVerb")
        is_array, ref = sch.field_shape(lk.fields)
        if not is_array or ref is None:
            issues.append(
                f"ANNOT-05 {loc}: x-link field {name!r} must be an array whose items $ref one of "
                f"{', '.join(sorted(_ID_ATOM_REFS))}"
            )
        kinds = lk.value["kinds"]
        if (kinds == "*" or name == "about") and ref is not None and ref != f"{GRAPH_URI}#nodeId":
            issues.append(
                f"ANNOT-05 {loc}: x-link field {name!r} (kinds \"*\" or verb about) must reference "
                f"{GRAPH_URI}#nodeId"
            )
        if isinstance(kinds, list):
            for k in kinds:
                if k not in declared:
                    issues.append(f"ANNOT-07 {loc}: x-link kind {k!r} is not a declared kind")
            same = lk.value.get("same_step_kinds") or []
            for k in same:
                if k not in kinds:
                    issues.append(f"ANNOT-07 {loc}: same_step_kinds entry {k!r} is not in kinds")
            for k in lk.value.get("additional_kinds") or []:
                if k not in kinds:
                    issues.append(f"ANNOT-07 {loc}: additional_kinds entry {k!r} is not in kinds")
    return issues


def lint_annotations(decls: AnnotationDecls) -> list[str]:
    """Return the ANNOT-nn issues for *decls* (empty when the scan found nothing).

    A placement failure (a declaration the walk of the kinds reads nowhere, or reads twice for one collection or field)
    is the one line of that annotation: no other check runs on it, and nothing that stands inside a refused ``x-node``
    gives a line of its own.
    """
    if decls.empty or decls.registry is None:
        return []
    reg = decls.registry
    sch = SchemaReader(SchemaRefs(reg))
    reg_ref = reg.to_referencing_registry()
    v_node = Draft202012Validator({"$ref": f"{GRAPH_URI}#xNode"}, registry=reg_ref)
    v_link = Draft202012Validator({"$ref": f"{GRAPH_URI}#xLink"}, registry=reg_ref)
    verbs = set(reg.store[GRAPH_URI].get("$defs", {}).get("linkVerb", {}).get("enum", []))

    issues, valid_nodes, valid_links = _lint_values(decls, v_node, v_link)
    issues += _lint_kinds(decls.nodes)
    covered: set[Under] = set()
    refused: list[Site] = []
    issues += _lint_refused_nodes(decls, covered, refused)
    for n in valid_nodes:
        issues += _lint_node(sch, n, covered, refused)
    # a kind declared where the walk does not read it is still declared: its own line names the cause, not ANNOT-07 lines
    duplicated = {decl.kind for duplicate in decls.duplicates if duplicate.annotation == "x-node" for decl in duplicate.decls}
    declared = {n.kind for n in valid_nodes} | {n.kind for n in decls.refused_nodes} | duplicated | _EXTERNAL_KINDS
    return issues + _lint_links(sch, valid_links, verbs, declared) + _lint_refused_links(decls, covered, refused) + _lint_duplicates(decls)


_NO_ITEM = (
    "no schema refers to it from the top of a schema file through properties, items, additionalProperties, \"$ref\" "
    "and the keywords that describe the value"
)


def _lint_refused_nodes(decls: AnnotationDecls, covered: set[Under], refused: list[Site]) -> list[str]:
    """ANNOT-03: one line for each ``x-node`` the walk reached only under ``not``/``if`` (RR3 #1) or never (RR4 #2), but
    for one inside another refused ``x-node``; the keywords go to *covered* and the sites to *refused*."""
    issues: list[str] = []
    for n in decls.refused_nodes:
        if any(_inside(n.site, outer) for outer in refused):
            continue
        refused.append(n.site)
        loc = _where(n.schema_file, n.path)
        if n.under:
            covered.update(n.under)  # RR4 #6: the links of the item it would declare are named by this line
            issues.append(
                f"ANNOT-03 {loc}: x-node {n.kind!r} stands only under {_under_words(n.under[0], n.schema_file)}, which "
                'describes no item; move it out of it, or to "then"/"else"'
            )
        else:
            issues.append(
                f"ANNOT-03 {loc}: x-node {n.kind!r} is reached from no item: {_NO_ITEM}; "
                "refer to it with a \"$ref\" where its collection belongs, or remove it"
            )
    return issues


def _lint_refused_links(decls: AnnotationDecls, covered: set[Under], refused: list[Site]) -> list[str]:
    """ANNOT-05: one line for each ``x-link`` the walk reached on no field of an item, or never; none for one inside a
    refused ``x-node``, or reached only under a ``not``/``if`` that the line of its node names (*covered*)."""
    issues: list[str] = []
    for lk in decls.refused_links:
        if (lk.under and set(lk.under) <= covered) or any(_inside(lk.site, outer) for outer in refused):
            continue
        loc = _where(lk.schema_file, lk.path)
        name = lk.field_name
        if lk.misplaced in ITEM_KEYWORDS:
            issues.append(
                f"ANNOT-05 {loc}: x-link stands on the \"{lk.misplaced}\" of the field {name!r}, which describes each member, "
                f"not the field: move it up to the field {name!r}"
            )
        elif lk.misplaced == "no property":
            issues.append(f"ANNOT-05 {loc}: x-link is on no property: it stands on a link field, a property of the item an x-node declares")
        elif lk.misplaced is not None:
            issues.append(
                f"ANNOT-05 {loc}: x-link field {name!r} does not sit on a node item: an x-link is a property of the item "
                "an x-node declares, and no link is read from a property of an object or array further down the item"
            )
        elif lk.under:
            named = f"x-link {name!r}" if name is not None else "x-link"
            issues.append(
                f"ANNOT-05 {loc}: {named} stands only under {_under_words(lk.under[0], lk.schema_file)}, which "
                'describes no item; move it to the item, or to "then"/"else"'
            )
        else:
            issues.append(
                f"ANNOT-05 {loc}: x-link is reached from no item: {_NO_ITEM}; "
                "refer to it with a \"$ref\" from the link field of the item, or remove it"
            )
    return issues


def _lint_duplicates(decls: AnnotationDecls) -> list[str]:
    """ANNOT-03 / ANNOT-05: one line on the schema file for each collection or field of an item declared more than once (RR5 #8)."""
    issues: list[str] = []
    for duplicate in decls.duplicates:
        first = duplicate.decls[0]
        places = [decl.path if decl.schema_file == first.schema_file else _where(decl.schema_file, decl.path) for decl in duplicate.decls]
        at = f"{', '.join(places[:-1])} and {places[-1]}"
        rest = "the other" if len(places) == 2 else "the others"
        if duplicate.annotation == "x-node":
            issues.append(f"ANNOT-03 {first.schema_file}: one collection has more than one x-node, at {at}; a collection has one: keep one and remove {rest}")
        else:
            issues.append(
                f"ANNOT-05 {first.schema_file}: the field {duplicate.field_name!r} of the item of {duplicate.kind!r} has more than "
                f"one x-link, at {at}; a field has one: keep one and remove {rest}"
            )
    return issues


def _inside(site: Site, outer: Site) -> bool:
    """Whether *site* lies below *outer* in the same document."""
    return site[0] == outer[0] and site[1].startswith(outer[1] + "/")
