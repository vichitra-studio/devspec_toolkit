"""Annotation-driven node discovery for the registry generator (WI-M1-04).

Where ``annotations.collect_annotations`` answers "which ``x-node`` / ``x-link`` objects exist
and where are they defined", this module answers "which registry entries does each host
schema file get".  A *host* is a step schema file (``schema/NN_*.schema.json``), the seed manifest, or any other
registered schema whose own file declares an ``x-node`` with ``files`` (a *record host*; see
``AnnotationScan.record_hosts``).  Starting at
the host root the scan walks ``properties``, ``items`` (array) and ``additionalProperties``
(map), follows ``$ref`` and the keywords that describe the value (``DESCRIBING``: ``allOf`` / ``anyOf`` /
``oneOf`` / ``then`` / ``else`` / ``dependentSchemas``), and records a node wherever a schema object carries ``x-node``.

Path grammar of the entries it emits (see ``schema/entry_key_registry.schema.json``):
``.name`` descends an object property, ``[]`` follows an array property, ``{}`` follows a map
property whose keys are the node ids.  A recorded node nested inside another recorded node
becomes a ``nested`` entry of it with a path relative to the parent item.

A kind declared in a shared definition (``schema/core``) is registered once per host that
reaches it by ``$ref`` ("once per occurrence").  A host file that declares ``x-node`` at a
definition site inside itself is *annotation-only* (the heuristic scan is off for it); a host
that merely reaches a shared node keeps its heuristic entries and gains the shared kind.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from specdev_tools.core.constants import SEED_MANIFEST_FILE
from specdev_tools.core.host_schemas import NOT_DESCRIBING, in_place
from specdev_tools.registry.annotations import (
    ITEM_KEYWORDS,
    AnnotationDecls,
    Field,
    SchemaReader,
    SchemaRefs,
    Sightings,
    Under,
    collect_annotations,
)

#: Host schema files are ``schema/NN_*.schema.json`` (``NN`` is the step id, e.g. ``02a``).
_STEP_PREFIX = re.compile(r"^([0-9]{2}[a-z]?)_")

#: The seed manifest is the one external (non-step) host: its kind sits at the top of the graph.
SEED_SCHEMA_BASENAME = "seed_manifest.schema.json"

def step_of_schema_file(basename: str) -> str | None:
    """Numeric step prefix of a schema file name (``02a_delivery.schema.json`` -> ``02a``)."""
    m = _STEP_PREFIX.match(basename)
    return m.group(1) if m else None


@dataclass
class ScanNode:
    """One recorded node occurrence, with its place in the host's path grammar."""

    kind: str
    value: dict
    path: str
    nested: list["ScanNode"] = field(default_factory=list)
    links: list[dict] = field(default_factory=list)

    @property
    def map_keyed(self) -> bool:
        return bool(self.value.get("map_keyed"))

    def to_entry(self) -> dict[str, Any]:
        """The registry ``arrayEntry`` dict for this node."""
        v = self.value
        entry: dict[str, Any] = {
            "array_path": self.path + ("{}" if self.map_keyed else ""),
            "kind": self.kind,
            "source": "x-node",
        }
        if self.map_keyed:
            entry["map_keyed"] = True
        else:
            entry["id_field"] = v["id"]
        for key in ("role", "contract", "coarse"):
            if key in v:
                entry[key] = v[key]
        if self.links:
            entry["links"] = list(self.links)
        if self.nested:
            entry["nested"] = [n.to_entry() for n in self.nested]
        return entry


@dataclass
class Occurrence:
    """A top-level recorded node of one host: the entry plus where it is registered."""

    entry: dict[str, Any]
    node: ScanNode
    step: str | None
    files: list[str] | None


@dataclass
class HostScan:
    annotation_only: bool
    occurrences: list[Occurrence] = field(default_factory=list)


def _walk_nothing(uri: str) -> list[ScanNode]:
    """Host walk of an empty scan: no schema is a host."""
    return []


@dataclass
class AnnotationScan:
    decls: AnnotationDecls
    _walk_host: Callable[[str], list[ScanNode]] = _walk_nothing
    _declaring_uris: frozenset[str] = frozenset()
    _rel_to_uri: dict[str, str] = field(default_factory=dict)
    _hosts: dict[str, HostScan | None] = field(default_factory=dict)

    @property
    def empty(self) -> bool:
        return self.decls.empty

    def host(self, schema_rel: str) -> HostScan | None:
        """Scan of the host schema file *schema_rel* (``schema/04_fr_list.schema.json``)."""
        if self.empty:
            return None
        key = schema_rel.replace(os.sep, "/")
        if key not in self._hosts:
            uri = self._rel_to_uri.get(key)
            if uri is None:
                self._hosts[key] = None
            else:
                nodes = self._walk_host(uri)
                own = uri in self._declaring_uris
                occs = [
                    Occurrence(n.to_entry(), n, n.value.get("step"), n.value.get("files"))
                    for n in nodes
                    if not n.value.get("top_of_graph")
                ]
                self._hosts[key] = HostScan(own, occs) if (own or occs) else None
        return self._hosts[key]

    def record_hosts(self) -> list[Occurrence]:
        """Occurrences declared by registered non-step schemas, in schema-path order.

        A registered schema that is neither a step schema nor the seed manifest is a host only
        when its own file declares an ``x-node`` with ``files``; only those occurrences (the ones
        with ``files``) are returned.  ``x-node.step`` is not read: the generator registers them
        under step ``extras``.  A node there without ``files`` is not registered.
        """
        if self.empty:
            return []
        out: list[Occurrence] = []
        for rel, uri in sorted(self._rel_to_uri.items()):
            base = os.path.basename(rel)
            if step_of_schema_file(base) is not None or base == SEED_SCHEMA_BASENAME:
                continue
            if uri not in self._declaring_uris:
                continue
            host = self.host(rel)
            if host is None:
                continue
            out.extend(o for o in host.occurrences if o.files)
        return out

    @property
    def external_kinds(self) -> list[dict[str, Any]]:
        """Kinds whose ids come from outside the step schemas (only ``seed`` today)."""
        if self.empty:
            return []
        out: list[dict[str, Any]] = []
        for rel, uri in sorted(self._rel_to_uri.items()):
            if os.path.basename(rel) != SEED_SCHEMA_BASENAME:
                continue
            for n in self._walk_host(uri):
                if n.value.get("top_of_graph"):
                    out.append({
                        "kind": n.kind,
                        "source_file": SEED_MANIFEST_FILE,
                        "array_path": n.path,
                        "id_field": n.value["id"],
                        "top_of_graph": True,
                    })
        return sorted(out, key=lambda e: e["kind"])


def scan_annotations(repo_root: str, decls: AnnotationDecls | None = None) -> AnnotationScan:
    """Scan *repo_root*'s schemas; the result is empty when no schema carries an annotation."""
    decls = decls if decls is not None else collect_annotations(repo_root)
    if decls.empty or decls.registry is None:
        return AnnotationScan(decls)
    reg = decls.registry
    refs = SchemaRefs(reg)
    return AnnotationScan(
        decls,
        _walk_host=lambda uri: HostWalk(refs, SchemaReader(refs)).run(uri),
        _declaring_uris=frozenset(n.uri for n in decls.nodes),
        _rel_to_uri={rel.replace(os.sep, "/"): uri for uri, rel in reg.map.items()},
    )


class HostWalk:
    """Walk one host schema and return its top-level ``ScanNode`` list.

    The generator walks the step schemas of the toolkit with it; ``graph.host_kinds`` walks the extension schemas of a
    spec folder with it, so the entries of an extension are the ones the generator would write for the same schema; the
    lint checks what it visits (``Sightings``, given as *sightings*), so the lint and the kinds are read by one walk.

    A field is its property schema plus everything that applies to it in place: ``$ref`` and ``DESCRIBING``, to any
    depth and across files (2020-12 §8.2.3.1, §10.2.1).  Its name, and the schema it starts at (``Field``), carry through
    them, and reset at ``properties``, at ``ITEM_KEYWORDS`` and at the top of a file, which describe another instance.
    So an ``x-link`` anywhere in that closure is the field's link, and the items of an ``x-node`` are those of the whole
    collection (``SchemaReader.item_schemas`` of its field).  ``not`` and ``if`` describe no value: the walk enters them
    only for the lint, and records nothing below them (RR3 #1).

    A schema may refer to itself (a host's tree of groups).  A schema node that is reached again while it is being
    walked for the same kind is not entered a second time, so a cycle that carries no ``x-node`` adds nothing.  An
    ``x-node`` reached again from inside its own items is a kind nested in itself, which a tree of entries cannot hold:
    it is not entered either and its value is kept in ``nested_in_itself`` for the caller to refuse.

    A schema node is walked once for each place it is reached at (its scope, its path, the field it is in): what a walk
    adds (an entry, a link) depends on those alone, so a definition that many paths reach through ``$ref`` (a chain of
    diamonds) is walked once there, not once per path (DEVSPEC-365).  A schema node from which no ``x-node`` and no
    ``x-link`` can be reached adds nothing, so it is not entered at all (``_dead``, found once per run without
    recursion): a chain of ``properties`` diamonds with nothing below costs time linear in its length, and one with an
    annotation below is walked once per path, as each path is an entry of its own (RR4 #5).
    """

    def __init__(self, refs: SchemaRefs, reader: SchemaReader, sightings: Sightings | None = None):
        self.refs = refs
        self.sch = reader
        self.sightings = sightings
        self.top: list[ScanNode] = []
        self.nested_in_itself: list[dict] = []
        self._seen: set[tuple[int, int, str]] = set()
        self._active: set[tuple[int, int]] = set()
        self._walked: set[tuple[int, int, str, str | None, str, int, Under | None]] = set()
        self._recording: list[int] = []
        self._dead: set[int] = set()

    def run(self, uri: str) -> list[ScanNode]:
        doc = self.refs.store.get(uri)
        if isinstance(doc, dict):
            self._dead = self._without_annotation(doc, uri)
            self._visit(doc, uri, "", None, None, (doc, uri))
        return self.top

    def _edges(self, node: dict, uri: str) -> list[tuple[str, str | None, Any, str]]:
        """Each schema the walk may enter from *node*, in the order it enters them: (the keyword, the property name or
        the JSON pointer below *node* or ``None``, the schema, the base URI it is read against).

        ``$ref`` (its target), each keyword of ``IN_PLACE``, ``properties`` and ``ITEM_KEYWORDS``: the one list of the
        walk's edges, for the walk and for the pruning (``_below``) alike (RR5 #7).
        """
        found: list[tuple[str, str | None, Any, str]] = []
        ref = node.get("$ref")
        if isinstance(ref, str):
            hit = self.refs.resolve(ref, uri, node)  # the holder gives the base its nested "$id" sets
            if hit is not None:
                found.append(("$ref", None, hit[0], hit[1]))
        found.extend((keyword, pointer, branch, uri) for keyword, pointer, branch in in_place(node))
        props = node.get("properties")
        if isinstance(props, dict):
            found.extend(("properties", name, sub, uri) for name, sub in props.items())
        found.extend((key, None, node[key], uri) for key in ITEM_KEYWORDS if isinstance(node.get(key), dict))
        return found

    def _below(self, node: dict, uri: str) -> list[tuple[Any, str]]:
        """The schemas the walk may enter from *node* (``_edges``; ``not`` and ``if`` only for the lint), each with its base URI."""
        return [(sub, base) for keyword, _label, sub, base in self._edges(node, uri) if keyword not in NOT_DESCRIBING or self.sightings is not None]

    def _without_annotation(self, root: dict, uri: str) -> set[int]:
        """The ids of the schema nodes reachable from *root* from which no ``x-node`` or ``x-link`` can be reached.

        One pass over the nodes and their edges (no recursion), then a backward pass from the annotated ones.
        """
        above: dict[int, list[int]] = {}
        annotated: list[int] = []
        seen: set[int] = set()
        pending: list[tuple[Any, str]] = [(root, uri)]
        while pending:
            node, base = pending.pop()
            if not isinstance(node, dict) or id(node) in seen:
                continue
            seen.add(id(node))
            if "x-node" in node or "x-link" in node:
                annotated.append(id(node))
            for sub, sub_base in self._below(node, base):
                if isinstance(sub, dict):
                    above.setdefault(id(sub), []).append(id(node))
                    pending.append((sub, sub_base))
        live: set[int] = set()
        while annotated:
            current = annotated.pop()
            if current in live:
                continue
            live.add(current)
            annotated.extend(above.get(current, ()))
        return seen - live

    def _visit(
        self,
        node: Any,
        uri: str,
        rel: str,
        scope: ScanNode | None,
        fname: str | None,
        field: Field,
        under: Under | None = None,
    ) -> None:
        if not isinstance(node, dict) or id(node) in self._dead:
            return
        place = (id(node), id(scope), rel, fname, uri, id(field[0]), under)
        guard = (id(node), id(scope))  # not the path: it grows on each turn of a cycle
        if place in self._walked or guard in self._active:
            return
        self._walked.add(place)
        self._active.add(guard)
        try:
            self._visit_inner(node, uri, rel, scope, fname, field, under)
        finally:
            self._active.discard(guard)

    def _visit_inner(
        self,
        node: dict,
        uri: str,
        rel: str,
        scope: ScanNode | None,
        fname: str | None,
        field: Field,
        under: Under | None,
    ) -> None:
        """Visit *node*, in the field *fname* (which starts at *field*) of the item of *scope*; *under* is the ``not`` or
        ``if`` the walk went through (only for the lint: nothing below it is an entry or a link)."""
        if "x-link" in node:
            if self.sightings is not None:
                self.sightings.link(node, scope, fname, rel, field, under)
            if under is None and scope is not None and fname is not None:
                self._add_link(scope, fname, node["x-link"])

        xn = node.get("x-node")
        if xn is not None and self.sightings is not None:
            self.sightings.node(node, scope, rel, field, under)
        if under is None and isinstance(xn, dict) and isinstance(xn.get("kind"), str) and self._valid(xn):
            self._record(node, uri, rel, scope, xn, field)
            return
        if under is not None and isinstance(xn, dict):
            # RR4 #6, RR5 #4: an x-node under "not"/"if" would declare the items of its collection, read by the one
            # reader of them; they are walked under that keyword too, so the line of the node names their links
            for item, item_uri in self.sch.item_schemas(field[0], field[1], bool(xn.get("map_keyed"))):
                self._visit(item, item_uri, "", None, None, (item, item_uri), under)

        for keyword, label, sub, base in self._edges(node, uri):
            if keyword == "properties":
                self._visit(sub, base, f"{rel}.{label}", scope, label, (sub, base), under)
            elif keyword in ITEM_KEYWORDS:
                self._visit(sub, base, f"{rel}{'[]' if keyword == 'items' else '{}'}", scope, None, (sub, base), under)
            elif keyword in NOT_DESCRIBING:  # they describe no value (RR3 #1): entered for the lint alone
                if self.sightings is not None:
                    self._visit(sub, base, rel, None, fname, field, under or self.sightings.under(keyword, node, label or ""))
            else:  # "$ref" and DESCRIBING apply in place: the same value, the same field
                self._visit(sub, base, rel, scope, fname, field, under)

    @staticmethod
    def _valid(xn: dict) -> bool:
        """Lint (ANNOT-01) rejects invalid annotations before the scan; stay defensive."""
        if xn.get("map_keyed"):
            return True
        return isinstance(xn.get("id"), str)

    def _record(
        self, node: dict, uri: str, rel: str, scope: ScanNode | None, xn: dict, field: Field
    ) -> None:
        if id(xn) in self._recording:
            if not any(known is xn for known in self.nested_in_itself):
                self.nested_in_itself.append(xn)
            return
        seen = (id(xn), id(scope), rel)
        if seen in self._seen:
            return
        self._seen.add(seen)
        sn = ScanNode(kind=xn["kind"], value=xn, path=rel)
        (scope.nested if scope is not None else self.top).append(sn)
        keyed = bool(xn.get("map_keyed"))
        if self.sightings is not None:
            self._around_the_collection(node, rel, scope, xn, field, keyed)
        items = self.sch.item_schemas(field[0], field[1], keyed)  # the collection is its field as a whole (DEVSPEC-360, RR5)
        self._recording.append(id(xn))
        try:
            for item, iuri in items:
                self._visit(item, iuri, "", sn, None, (item, iuri))
        finally:
            self._recording.pop()

    def _around_the_collection(self, node: dict, rel: str, scope: ScanNode | None, xn: dict, field: Field, keyed: bool) -> None:
        """For the lint: every ``x-node`` of the collection (its field as a whole), so that two of them are seen as two
        declarations of one collection; and what its ``not``/``if`` hold, an item schema there standing only under them."""
        sightings = self.sightings
        assert sightings is not None
        for schema, base in self.sch.in_place(field[0], field[1]):
            if schema is not node and "x-node" in schema:
                sightings.node(schema, scope, rel, field, None)
            for keyword, pointer, branch in in_place(schema):
                if keyword in NOT_DESCRIBING:
                    under = sightings.under(keyword, schema, pointer)
                    if self.sch.item_schemas(branch, base, keyed):
                        sightings.item_under(xn, under)
                    self._visit(branch, base, rel, None, None, field, under)

    @staticmethod
    def _add_link(scope: ScanNode, fname: str, lk: Any) -> None:
        if not isinstance(lk, dict) or any(x["field"] == fname for x in scope.links):
            return
        scope.links.append({
            "field": fname,
            "kinds": lk.get("kinds"),
            "required": bool(lk.get("required")),
            "built": bool(lk.get("built", False)),
            "same_step_kinds": list(lk.get("same_step_kinds") or []),
            **({"additional_kinds": list(lk["additional_kinds"])} if lk.get("additional_kinds") else {}),
            **({"roles": list(lk["roles"])} if lk.get("roles") else {}),
        })
