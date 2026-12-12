"""Annotation reader and lint for the spec-graph ``x-node`` / ``x-link`` keywords.

``collect_annotations`` walks every schema registered in ``tools/schema_registry.json``
(over ``SchemaRegistry.store``) with its own provenance-tracking walk: it follows
``$ref`` hops and records, for every ``x-node`` / ``x-link`` object, the definition
site (schema URI, JSON pointer).  ``schema_nav.effective_schema`` returns merged
copies and loses the origin, so it cannot tell one shared definition from a true
duplicate.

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

from specdev_tools.core.host_schemas import DESCRIBING, IN_PLACE, SchemaPlace, in_place, pointer_token, schema_place_of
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
# The keywords besides ``properties`` through which the walk of the kinds reaches the item of a collection.
_ITEM_KEYWORDS = ("items", "additionalProperties")

Site = tuple[str, str]  # (schema URI, JSON pointer)
_Array = tuple[str, str]  # (the kind an x-node declares, the keyword that holds its item)
Under = tuple[str, str, str]  # (a keyword of IN_PLACE that describes no value: "not" or "if", its schema file, its JSON pointer)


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
    """Each ``not`` or ``if`` the declaration was reached under."""
    items_under: list[Under] = field(default_factory=list)
    """Each ``not`` or ``if`` under which the collection beside it holds an ``items`` (``additionalProperties`` when map keyed)."""
    unreached: bool = False
    """Whether the walk never reached it, under ``not``/``if`` or not: it stands where no schema of the graph refers to it."""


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
    """Each ``not`` or ``if`` the declaration was reached under with no node item holding it."""
    unreached: bool = False
    """Whether the walk never reached it (its *field_name* is then unknown: ``None``)."""


@dataclass
class AnnotationDecls:
    nodes: list[NodeDecl] = field(default_factory=list)
    links: list[LinkDecl] = field(default_factory=list)
    registry: SchemaRegistry | None = None
    graph_present: bool = False
    unreached_nodes: list[NodeDecl] = field(default_factory=list)
    """The ``x-node`` declarations the walk never reached (RR4 #2): for the lint to refuse, read by nothing else."""
    unreached_links: list[LinkDecl] = field(default_factory=list)
    """The ``x-link`` declarations the walk never reached."""

    @property
    def empty(self) -> bool:
        return not self.graph_present or (not self.nodes and not self.links and not self.unreached_nodes and not self.unreached_links)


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


class AnnotationWalker:
    """Provenance-tracking walk over every schema of the store, recording annotations.

    Each document is walked from its top as the walk of the kinds walks a schema (``annotation_scan.HostWalk``): through
    ``properties``, ``items``, ``additionalProperties``, ``$ref`` (which keeps the property name it stands for) and the
    keywords of ``IN_PLACE``; a definition (``$defs``, or any other keyword) is reached only through a ``$ref`` (RR4 #2,
    #3).  What the walk never reaches is found by ``unreached`` for the lint to refuse.

    A link sits on a node item when its ``x-link`` is on a property of the item of an ``x-node`` (the item reached
    through ``$ref`` and the keywords that describe it, ``DESCRIBING``): only those are read as links of the node, so
    only those get the kind as a holder (ANNOT-05).  A property of an object or array further down the item holds none.
    Below ``not`` or ``if`` nothing keeps its standing (they describe no value): what is declared there is recorded with
    the keyword it stands under (``Under``), for the lint to refuse when it stands only there (RR3 #1).
    """

    def __init__(self, refs: SchemaRefs):
        self.refs = refs
        self.nodes: dict[Site, NodeDecl] = {}
        self.links: dict[tuple[Site, str | None], LinkDecl] = {}
        self._visited: set[tuple[str, str, str | None, str | None, str | None, _Array | None, Under | None, _Array | None]] = set()
        self.items_under: dict[str, list[Under]] = {}
        """By kind: each ``not`` or ``if`` under which the collection of the kind holds its item keyword."""

    def walk_all(self) -> None:
        for uri, doc in self.refs.store.items():
            if isinstance(doc, dict):
                self.walk(doc, uri, "", None, None, None)

    def walk(
        self, node: Any, uri: str, ptr: str, item_of: str | None, holder: str | None, fname: str | None, array: _Array | None = None,
        under: Under | None = None, lost: _Array | None = None,
    ) -> None:
        """Walk the schema *node* at the JSON pointer *ptr* of the document *uri*.

        *item_of* is the kind whose item *node* is (in place), *holder* the kind whose item has *node* as its property
        *fname*, *array* the kind whose collection *node* is (in place: the schema beside its ``x-node``, or one that
        schema reaches through ``$ref`` or ``DESCRIBING``); ``None`` elsewhere.  *under* is the outermost ``not`` or
        ``if`` the walk went through to reach *node*, and *lost* the collection whose standing it dropped there.
        """
        if not isinstance(node, dict):
            return
        key = (uri, ptr, item_of, holder, fname, array, under, lost)
        if key in self._visited:
            return
        self._visited.add(key)
        file = self.refs.file_of(uri)
        array = self._note_node(node, uri, ptr, file, under) or array
        self._note_link(node, uri, ptr, file, fname, holder, under)
        self._descend(node, uri, ptr, item_of, holder, array, under, lost, fname)

    def _note_node(self, node: dict, uri: str, ptr: str, file: str, under: Under | None = None) -> _Array | None:
        """Record *node*'s ``x-node``; return the kind it declares and the keyword that holds its item (``items``, ``additionalProperties`` when map keyed), or ``None``."""
        if "x-node" not in node:
            return None
        site = (uri, ptr)
        val = node["x-node"]
        if site not in self.nodes:
            kind = val.get("kind") if isinstance(val, dict) else None
            self.nodes[site] = NodeDecl(kind, val, site, ptr or "/", file, node, uri)
        decl = self.nodes[site]
        if under is None:
            decl.reached = True
        elif under not in decl.under:
            decl.under.append(under)
        if isinstance(val, dict) and isinstance(val.get("kind"), str):
            return val["kind"], "additionalProperties" if val.get("map_keyed") else "items"
        return None

    def _note_link(
        self, node: dict, uri: str, ptr: str, file: str, fname: str | None, holder: str | None, under: Under | None = None
    ) -> None:
        """Record *node*'s ``x-link`` and the node kind that holds it."""
        if "x-link" not in node:
            return
        site = (uri, ptr)
        lk = (site, fname)
        decl = self.links.get(lk)
        if decl is None:
            decl = LinkDecl(fname, node["x-link"], site, ptr or "/", file, node, uri)
            self.links[lk] = decl
        if holder is not None:
            decl.holders.add(holder)
        elif under is not None and under not in decl.under:
            decl.under.append(under)

    def _descend(
        self, node: dict, uri: str, ptr: str, item_of: str | None, holder: str | None, array: _Array | None,
        under: Under | None = None, lost: _Array | None = None, fname: str | None = None,
    ) -> None:
        """Walk every schema under *node*: what is in place of it keeps its standing, the item of its *array* is that kind's item.

        Below ``not`` or ``if`` (``IN_PLACE`` but not ``DESCRIBING``) the standing is dropped and the keyword recorded.
        """
        for k, v in node.items():
            if k in _DATA_KEYS:
                continue
            child = f"{ptr}/{pointer_token(k)}"
            if k == "$ref" and isinstance(v, str):
                hit = self.refs.target(v, uri, node)
                if hit is not None:
                    self.walk(hit[0], hit[1].document, hit[1].pointer, item_of, holder, fname, array, under, lost)
            elif k == "properties" and isinstance(v, dict):
                for name, sub in v.items():
                    self.walk(sub, uri, f"{child}/{pointer_token(name)}", None, item_of, name, None, under)
            elif k in DESCRIBING:
                for _keyword, below, sub in in_place({k: v}):
                    self.walk(sub, uri, f"{ptr}{below}", item_of, holder, None, array, under, lost)
            elif k in IN_PLACE:
                below_keyword = under or (k, self.refs.file_of(uri), child)
                for _keyword, below, sub in in_place({k: v}):
                    self.walk(sub, uri, f"{ptr}{below}", None, None, None, None, below_keyword, array or lost)
                    self._beside_a_node_under(node, uri, ptr, sub, below_keyword)
            elif k in _ITEM_KEYWORDS:
                if lost is not None and under is not None and k == lost[1] and under not in self.items_under.setdefault(lost[0], []):
                    self.items_under[lost[0]].append(under)
                self._walk_value(v, uri, child, array[0] if array is not None and k == array[1] else None, None, under)

    def _beside_a_node_under(self, node: dict, uri: str, ptr: str, sub: Any, under: Under) -> None:
        """RR4 #6: an ``x-node`` standing in a ``not``/``if`` of *node* would declare the items beside it; walk them under that
        keyword too, so the links of that item are named by the one line of the node, not by lines of their own."""
        declared = sub.get("x-node") if isinstance(sub, dict) else None
        if not isinstance(declared, dict):
            return
        key = "additionalProperties" if declared.get("map_keyed") else "items"
        if key in node:
            self._walk_value(node[key], uri, f"{ptr}/{key}", None, None, under)

    def unreached(self) -> tuple[list[NodeDecl], list[LinkDecl]]:
        """The ``x-node`` and ``x-link`` declarations of the store the walk never reached, in document order."""
        reached_links = {site for site, _name in self.links}
        nodes: list[NodeDecl] = []
        links: list[LinkDecl] = []
        for uri, doc in self.refs.store.items():
            file = self.refs.file_of(uri)
            pending: list[tuple[Any, str]] = [(doc, "")]
            while pending:
                value, ptr = pending.pop()
                if isinstance(value, list):
                    pending.extend(reversed([(sub, f"{ptr}/{index}") for index, sub in enumerate(value)]))
                    continue
                if not isinstance(value, dict):
                    continue
                site = (uri, ptr)
                if "x-node" in value and site not in self.nodes:
                    declared = value["x-node"]
                    kind = declared.get("kind") if isinstance(declared, dict) else None
                    nodes.append(NodeDecl(kind, declared, site, ptr or "/", file, value, uri, unreached=True))
                if "x-link" in value and site not in reached_links:
                    links.append(LinkDecl(None, value["x-link"], site, ptr or "/", file, value, uri, unreached=True))
                pending.extend(reversed([(sub, f"{ptr}/{pointer_token(k)}") for k, sub in value.items() if k not in _DATA_KEYS]))
        return nodes, links

    def _walk_value(self, value: Any, uri: str, child: str, item_of: str | None, holder: str | None, under: Under | None = None) -> None:
        """Walk the value of a keyword at the pointer *child*: an object as a schema (a map of names is walked through it), each member of a list."""
        if isinstance(value, dict):
            self.walk(value, uri, child, item_of, holder, None, None, under)
        elif isinstance(value, list):
            for i, sub in enumerate(value):
                self.walk(sub, uri, f"{child}/{i}", item_of, holder, None, None, under)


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
    walker = AnnotationWalker(SchemaRefs(reg))
    walker.walk_all()
    for decl in walker.nodes.values():
        decl.items_under = list(walker.items_under.get(decl.kind, [])) if isinstance(decl.kind, str) else []
    unreached_nodes, unreached_links = walker.unreached()
    return AnnotationDecls(
        nodes=list(walker.nodes.values()),
        links=list(walker.links.values()),
        registry=reg,
        graph_present=True,
        unreached_nodes=unreached_nodes,
        unreached_links=unreached_links,
    )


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
        """The schemas of an item of the collection *node* (the schema beside an ``x-node``), each with its base URI.

        The ``items`` (``additionalProperties`` when *map_keyed*) of *node* and of each schema it applies in place
        (``in_place``: ``$ref`` and ``DESCRIBING``).  Every one of them applies to each item (2020-12 §10.2.1.1,
        §10.3.1.2), so the item is all of them: the lint and the walk of the kinds read the same list.
        """
        key = "additionalProperties" if map_keyed else "items"
        return [(schema[key], base) for schema, base in self.in_place(node, uri) if isinstance(schema.get(key), dict)]

    def properties(self, node: Any, uri: str) -> dict[str, Any]:
        """Union of ``properties`` through ``$ref`` and ``allOf``."""
        out: dict[str, Any] = {}
        for schema, base in self.all_of(node, uri):
            props = schema.get("properties")
            if isinstance(props, dict):
                out.update((name, (sub, base)) for name, sub in props.items())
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
    """ANNOT-03 shape check: the item schemas and their URIs (``SchemaReader.item_schemas``), or the issue text when there is none."""
    loc = _where(n.schema_file, n.path)
    items = sch.item_schemas(n.container, n.uri, bool(n.value.get("map_keyed")))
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


def _lint_node(sch: SchemaReader, n: NodeDecl, covered: set[Under] | None = None) -> list[str]:
    """ANNOT-03 then ANNOT-08 for one valid node; stops after ANNOT-03 when the item is missing.

    A node declared, or whose items stand, only under ``not`` or ``if`` is one line naming the keyword (RR3 #1); the
    keyword is added to *covered*, so that the links it holds below give no line of their own.
    """
    loc = _where(n.schema_file, n.path)
    if n.under and not n.reached:
        if covered is not None:
            covered.update(n.under)  # RR4 #6: the links of the item it would declare are named by this line
        return [
            f"ANNOT-03 {loc}: x-node {n.kind!r} stands only under {_under_words(n.under[0], n.schema_file)}, which "
            'describes no item; move it out of it, or to "then"/"else"'
        ]
    found = _node_items(sch, n)
    if isinstance(found, str):
        if not n.items_under:
            return [found]
        if covered is not None:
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


def _lint_links(
    sch: SchemaReader, links: list[LinkDecl], verbs: set[str], declared: set[Any], covered: set[Under] | None = None
) -> list[str]:
    """ANNOT-05 / ANNOT-07 per valid link; a link no node item holds that stands under a ``not`` or ``if`` of *covered*
    (named already by the line of its node) gives no line of its own."""
    issues: list[str] = []
    for lk in links:
        loc = _where(lk.schema_file, lk.path)
        name = lk.field_name
        if name is None or name not in verbs:
            issues.append(
                f"ANNOT-05 {loc}: x-link is on no property: it stands on a link field, a property of the item an x-node declares"
                if name is None else f"ANNOT-05 {loc}: x-link field {name!r} is not a verb of linkVerb"
            )
        t, _ = sch.get(lk.container, lk.uri, "type")
        items, _ = sch.get(lk.container, lk.uri, "items")
        ref = items.get("$ref") if isinstance(items, dict) else None
        if t != "array" or ref not in _ID_ATOM_REFS:
            issues.append(
                f"ANNOT-05 {loc}: x-link field {name!r} must be an array whose items $ref one of "
                f"{', '.join(sorted(_ID_ATOM_REFS))}"
            )
        kinds = lk.value["kinds"]
        if (kinds == "*" or name == "about") and ref in _ID_ATOM_REFS and ref != f"{GRAPH_URI}#nodeId":
            issues.append(
                f"ANNOT-05 {loc}: x-link field {name!r} (kinds \"*\" or verb about) must reference "
                f"{GRAPH_URI}#nodeId"
            )
        if not lk.holders and lk.under:
            if not set(lk.under) <= (covered or set()):
                issues.append(
                    f"ANNOT-05 {loc}: x-link {name!r} stands only under {_under_words(lk.under[0], lk.schema_file)}, which "
                    'describes no item; move it to the item, or to "then"/"else"'
                )
        elif not lk.holders:
            issues.append(
                f"ANNOT-05 {loc}: x-link field {name!r} does not sit on a node item: an x-link is a property of the item "
                "an x-node declares, and no link is read from a property of an object or array further down the item"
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
    """Return the ANNOT-nn issues for *decls* (empty when the scan found nothing)."""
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
    for n in valid_nodes:
        issues += _lint_node(sch, n, covered)
    # a kind declared where the walk never reaches is still declared: its own line names the cause, not ANNOT-07 lines
    declared = {n.kind for n in valid_nodes} | {n.kind for n in decls.unreached_nodes} | _EXTERNAL_KINDS
    return issues + _lint_links(sch, valid_links, verbs, declared, covered) + _lint_unreached(decls)


_NO_ITEM = (
    "no schema refers to it from the top of a schema file through properties, items, additionalProperties, \"$ref\" "
    "and the keywords that describe the value"
)


def _lint_unreached(decls: AnnotationDecls) -> list[str]:
    """ANNOT-03 / ANNOT-05: one line for each annotation the walk never reached (RR4 #2), but for one inside an unreached
    ``x-node`` (that node's line names the cause)."""
    issues: list[str] = []
    named: list[Site] = []
    for n in decls.unreached_nodes:
        if any(_inside(n.site, outer) for outer in named):
            continue
        named.append(n.site)
        issues.append(
            f"ANNOT-03 {_where(n.schema_file, n.path)}: x-node {n.kind!r} is reached from no item: {_NO_ITEM}; "
            "refer to it with a \"$ref\" where its collection belongs, or remove it"
        )
    for lk in decls.unreached_links:
        if any(_inside(lk.site, outer) for outer in named):
            continue
        issues.append(
            f"ANNOT-05 {_where(lk.schema_file, lk.path)}: x-link is reached from no item: {_NO_ITEM}; "
            "refer to it with a \"$ref\" from the link field of the item, or remove it"
        )
    return issues


def _inside(site: Site, outer: Site) -> bool:
    """Whether *site* lies below *outer* in the same document."""
    return site[0] == outer[0] and site[1].startswith(outer[1] + "/")
