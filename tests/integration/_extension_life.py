"""Support of ``test_extension_life.py``: the hosts of the life, the commands an author types, and readers of what they print.

The life starts from the worked example as ``unit.lifecycle._milestone_support.ready_host`` builds it (a git repository on
``main``; the only place a function of the tool is called).  Every command after that goes through ``specdev``: the CLI entry
point in this process, from the host root, with the root flags an author gives.  A stage works on a copy of the folder the stage
before it left, so the state after each stage stays as it was.

Nothing here asserts: a command that the tool refuses is recorded like any other, and the test says what it expected.
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from unittest.mock import patch

from specdev_tools import cli
from unit.graph._synth import ROOT, git

FIXTURE = ROOT / "tests" / "fixtures" / "extension_life"
FINAL = FIXTURE / "spec" / "extensions"
"""The four extension files as the whole life leaves them."""
DRAFTS = FIXTURE / "drafts"

PERSON = {"name": "Ada Lovelace", "email": "ada@example.invalid"}
"""Who git says runs a command: the author of an execution record, of a sign-off and of a tag."""
_ENVIRONMENT = {
    "GIT_AUTHOR_NAME": PERSON["name"], "GIT_AUTHOR_EMAIL": PERSON["email"],
    "GIT_COMMITTER_NAME": PERSON["name"], "GIT_COMMITTER_EMAIL": PERSON["email"],
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
}

THREE, REPO = "three", "repo"
"""The root flags of a command: all three, or ``--repo-root`` alone (a ``specdev json`` command on a file path, ``upstream-backlog``)."""


# --- one command ------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Done:
    """One command as it was typed and what came back."""

    argv: tuple[str, ...]
    code: int
    out: str
    err: str

    @property
    def text(self) -> str:
        """Everything the command printed, standard output first."""
        return self.out + self.err

    @property
    def said(self) -> str:
        """``text`` with every run of whitespace made one space (a finding is wrapped over lines in some outputs)."""
        return " ".join(self.text.split())

    def json(self) -> Any:
        """Standard output parsed as JSON, or ``None`` when it is not JSON (the command was not given ``--json``, or it failed before it printed)."""
        try:
            return json.loads(self.out)
        except ValueError:
            return None

    def __str__(self) -> str:
        return f"specdev {' '.join(self.argv)} -> exit {self.code}"


def specdev(host: Path, *argv: str, roots: str = THREE) -> Done:
    """Run ``specdev <argv>`` from the root of *host* with the root flags *roots*; never raises for what the command does."""
    flags = ["--repo-root", str(ROOT)] + (["--spec-root", str(host / "spec"), "--git-root", str(host)] if roots == THREE else [])
    out, err = io.StringIO(), io.StringIO()
    before = Path.cwd()
    os.chdir(host)
    try:
        with patch.dict(os.environ, _ENVIRONMENT), patch("specdev_tools.cli.check_venv", return_value=None), \
                patch.object(sys, "argv", ["specdev", *argv, *flags]), redirect_stdout(out), redirect_stderr(err):
            try:
                code: Any = cli.main()
            except SystemExit as exit_:
                code = exit_.code
    finally:
        os.chdir(before)
    return Done(tuple(argv), code if isinstance(code, int) else (0 if code is None else 1), out.getvalue(), err.getvalue())


class Session:
    """The commands of one stage on one host, each kept under a name; ``notes`` holds what the replay read from the files in between."""

    def __init__(self, host: Path) -> None:
        self.host = host
        self.runs: dict[str, Done] = {}
        self.notes: dict[str, Any] = {}

    def __call__(self, name: str, *argv: str, roots: str = THREE) -> Done:
        assert name not in self.runs, f"two commands are called '{name}'"
        self.runs[name] = done = specdev(self.host, *argv, roots=roots)
        return done

    def __getitem__(self, name: str) -> Done:
        return self.runs[name]


# --- the hosts --------------------------------------------------------------------------------------------------------


def read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write(path: Path, document: Any) -> None:
    """Write *document* as an author's editor does (a hand edit: no command of the tool)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")


def edit(path: Path, change: Callable[[Any], Any]) -> None:
    """A hand edit of the JSON file *path*."""
    document = read(path)
    change(document)
    write(path, document)


def commit(host: Path, message: str) -> None:
    git(host, "add", "-A")
    git(host, "commit", "-q", "--allow-empty", "-m", message)


def clone(source: Path, destination: Path) -> Path:
    """A copy of the host *source*, its git folder too."""
    return Path(shutil.copytree(source, destination, symlinks=True))


def start_host(folder: Path) -> Path:
    """The host the life starts from: the worked example ready to close, with what the builder's commands wrote committed, on ``main``."""
    from unit.lifecycle._milestone_support import ready_host  # local: it imports most of the tool

    with patch.dict(os.environ, _ENVIRONMENT):
        host = ready_host(folder)
    commit(host, "tool-written files of the ready host")
    return host


def example_host(folder: Path) -> Path:
    """The other extension fixture of the suite as a committed git host: ``tests/fixtures/extension_example`` over the worked example."""
    from integration._step_gate_support import apply_delta, attest, step_gate_host  # local, as above
    from unit.graph._extension import DECLARE, DELTAS, EXTENSION, REFINE

    host = step_gate_host(folder / "host", attested=False)
    shutil.copytree(EXTENSION / "spec" / "extensions", host / "spec" / "extensions")
    for delta in (DECLARE, REFINE):
        apply_delta(host, delta, folder=DELTAS)
    attest(host)
    commit(host, "the database extension")
    return host


class Stages:
    """The states of the life, each built once and on demand: ``get(name, build)`` runs *build* the first time and keeps what it gave (or what it raised)."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._kept: dict[str, Any] = {}

    def get(self, name: str, build: Callable[[], Any]) -> Any:
        if name not in self._kept:
            try:
                self._kept[name] = build()
            except BaseException as error:  # noqa: BLE001  (kept, so that every test of a later stage says why it cannot run)
                self._kept[name] = error
        kept = self._kept[name]
        if isinstance(kept, BaseException):
            raise RuntimeError(f"the replay of '{name}' did not end: {kept!r}") from kept
        return kept

    def copy(self, source: Path, name: str) -> Path:
        """A copy of the host *source* in a folder of its own called *name*."""
        return clone(source, self.folder / name / "host")


# --- expectations -----------------------------------------------------------------------------------------------------


class Expectations:
    """The expectations of one test, all checked before the test fails: a failing one does not hide the ones after it.

    ``done`` prints ``<title>: <n> expectations, <m> met`` and fails with every expectation that was not met.
    """

    def __init__(self, title: str) -> None:
        self.title = title
        self.count = 0
        self.missed: list[str] = []

    def check(self, what: str, met: object, seen: object = None) -> bool:
        self.count += 1
        if not met:
            shown = "" if seen is None else f"\n      seen: {_short(seen)}"
            self.missed.append(f"{what}{shown}")
        return bool(met)

    def equal(self, what: str, seen: object, wanted: object) -> bool:
        return self.check(what, seen == wanted, f"{seen!r}; expected {wanted!r}")

    def exits(self, done: Done, code: int, what: str = "") -> bool:
        return self.check(f"{done.argv[0]} {' '.join(done.argv[1:5])} exits {code}{' (' + what + ')' if what else ''}", done.code == code, f"exit {done.code}: {done.said}")

    def says(self, done: Done, *words: str, what: str = "") -> bool:
        absent = [word for word in words if word not in done.said]
        return self.check(f"{what or ' '.join(done.argv[:4])} says {', '.join(repr(word) for word in words)}", not absent, f"without {absent}: {done.said}")

    def done(self) -> None:
        met = self.count - len(self.missed)
        print(f"{self.title}: {self.count} expectations, {met} met")
        assert not self.missed, f"{self.title}: {len(self.missed)} of {self.count} expectations not met\n  - " + "\n  - ".join(self.missed)


def _short(seen: object, limit: int = 900) -> str:
    text = seen if isinstance(seen, str) else repr(seen)
    return text if len(text) <= limit else text[:limit] + " ..."


# --- readers of findings ----------------------------------------------------------------------------------------------

Key = tuple[str, str, str]
"""A finding without its words: ``(code, node id or file or "-", owner)``."""


def words(finding: Mapping[str, Any]) -> str:
    """The message of a finding on one line."""
    return " ".join(str(finding.get("message", "")).split())


def key(finding: Mapping[str, Any]) -> Key:
    return (str(finding.get("code")), str(finding.get("node_id") or finding.get("node") or finding.get("file") or "-"), str(finding.get("owner") or "-"))


def keys(findings: Iterable[Mapping[str, Any]], *, without: Iterable[Key] = ()) -> Counter[Key]:
    """The findings by key, each as often as it is there; *without* drops keys the expectations do not judge."""
    dropped = set(without)
    return Counter(found for found in map(key, findings) if found not in dropped)


def errors(findings: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The findings that are errors (a finding with no ``severity`` is one)."""
    return [finding for finding in findings if finding.get("severity", "error") == "error"]


def having(findings: Iterable[Mapping[str, Any]], code: str | None = None, node: str | None = None) -> list[Mapping[str, Any]]:
    """The findings with this code and about this node (``node_id``, or ``node`` in the close gate's output)."""
    return [finding for finding in findings if (code is None or finding.get("code") == code) and (node is None or node in (finding.get("node_id"), finding.get("node")))]


def gate(done: Done) -> dict[str, Any]:
    """The ``step_gate`` object of ``spec-check --step NN --json`` (empty when the command printed none)."""
    document = done.json()
    return dict(document.get("step_gate") or {}) if isinstance(document, dict) else {}


def blocking(done: Done) -> list[dict[str, Any]]:
    return list(gate(done).get("blocking") or [])


def not_blocking(done: Done) -> list[dict[str, Any]]:
    """Every finding of a step gate outside ``blocking``: warnings, upstream debt, pending and gate-owned."""
    found = gate(done)
    listed = [*found.get("own_warnings", []), *found.get("new_upstream_warnings", []), *found.get("upstream_debt", []), *found.get("gate_owned", [])]
    return [*listed, *(entry["error"] for entry in found.get("waiting", [])), *(finding for owned in (found.get("pending") or {}).values() for finding in owned)]


def refusal(done: Done) -> list[dict[str, Any]]:
    """The ``errors`` of a command that printed its refusal as JSON (``stale``, ``node show``, ``status`` when the graph is not built)."""
    document = done.json()
    return list(document.get("errors") or []) if isinstance(document, dict) else []


def merge_checks(done: Done) -> dict[str, dict[str, Any]]:
    """``spec-check --merge --json``: the checks by name."""
    document = done.json()
    return dict(document.get("checks") or {}) if isinstance(document, dict) else {}


def merge_errors(done: Done) -> list[Mapping[str, Any]]:
    """Every error finding of every check of the merge gate."""
    return errors(finding for check in merge_checks(done).values() for finding in check.get("findings", []))


def difference(now: Counter[Key], then: Counter[Key]) -> tuple[dict[Key, int], dict[Key, int]]:
    """``(added, removed)``: the keys *now* has more often than *then*, and those it has less often."""
    return dict(now - then), dict(then - now)


def release_lines(done: Done, owner: str) -> list[str]:
    """``status --json``: the lines of the merge-check and release-gate section under *owner* (``step:13``, ``release-gate``)."""
    document = done.json()
    if not isinstance(document, dict):
        return []
    section = (document.get("sections") or {}).get("merge_release_gates") or {}
    return list(((section.get("data") or {}).get("errors") or {}).get(owner) or [])


# --- readers of the reports of a write ------------------------------------------------------------------------------

_ENTRY = re.compile(r"^lock entry (written|removed|to write|to remove): (\S+)\.(\w+) -> (\S+)$", re.MULTILINE)
_SUSPECT = re.compile(r"^(?:newly suspect|would become suspect): \d+ links? \(([^)]*)\)", re.MULTILINE)
_BROKEN = re.compile(r"^now broken \((\d+) links? point at the deleted node\):\n((?:  \S+ -> \S+\n?)+)", re.MULTILINE)


def lock_entries(done: Done, what: str = "written") -> list[tuple[str, str, str]]:
    """The lock entries a write reports: ``(holder, field, target)`` for each line ``lock entry <what>: holder.field -> target``."""
    return [(holder, link, target) for said, holder, link, target in _ENTRY.findall(done.out) if said == what]


def newly_suspect(done: Done) -> dict[str, int]:
    """``newly suspect: 8 links (step 13: 3, step 14: 5)`` as ``{"13": 3, "14": 5}``; empty when the write reports none.

    Reads the text of a write and, for a ``--json`` dry run, its ``newly_suspect`` list.
    """
    document = done.json()
    if isinstance(document, dict) and "newly_suspect" in document:
        return {str(item["step"]): int(item["count"]) for item in document["newly_suspect"]}
    found = _SUSPECT.search(done.out)
    if found is None:
        return {}
    return {step.strip().removeprefix("step ").strip(): int(count) for step, count in (part.split(":") for part in found[1].split(","))}


def broken(done: Done) -> list[str]:
    """The links a delete reports as broken, each as ``holder.field -> target``."""
    found = _BROKEN.search(done.out + "\n")
    return [] if found is None else [line.strip() for line in found[2].splitlines() if line.strip()]


def attested(done: Done) -> list[tuple[str, str, str]]:
    """``attest ... --json``: the links written (or previewed), each ``(holder, field, target)``."""
    document = done.json()
    return [(link["holder"], link["field"], link["target"]) for link in document.get("attested", [])] if isinstance(document, dict) else []


def blocked(done: Done) -> list[str]:
    """``attest ... --json``: the nodes refused with E764."""
    document = done.json()
    return [item["node"] for item in document.get("blocked", []) if item.get("code") == "E764"] if isinstance(document, dict) else []


def suspects(done: Done) -> dict[str, set[tuple[str, str, str, str]]]:
    """``stale --json``: per step, the suspect links as ``(holder, field, target, cause)``."""
    document = done.json()
    if not isinstance(document, dict):
        return {}
    return {
        step["step"]: {(node["node"], link["field"], link["target"], link["cause"]) for node in step["suspect_nodes"] for link in node["links"]}
        for step in document.get("steps", []) if step.get("suspect_nodes")
    }


def roots_of(done: Done) -> set[str]:
    """``stale --json``: every node a suspect link names as the root of its change."""
    document = done.json()
    if not isinstance(document, dict):
        return set()
    return {root for step in document.get("steps", []) for node in step["suspect_nodes"] for link in node["links"] for root in link["roots"]}


def suspect_total(done: Done) -> int | None:
    document = done.json()
    return document["totals"]["suspect_links"] if isinstance(document, dict) and "totals" in document else None


def lock_of(host: Path) -> list[tuple[str, str, str]]:
    """The trace lock of *host* as ``(source, field, target)`` of each entry."""
    return [(entry["source"], entry["field"], entry["target"]) for entry in read(host / "spec" / "extras" / "trace.lock.json")["entries"]]


def held(lock: Iterable[tuple[str, str, str]], holder: str) -> list[tuple[str, str]]:
    return sorted((link, target) for source, link, target in lock if source == holder)


# --- readers of a context pack ----------------------------------------------------------------------------------------


def pack(done: Done) -> dict[str, list[str]]:
    """``trace --recipe`` as text: each section with its items (``obligations`` -> ``["ac-x (fr-y)", "inv-z"]``; ``none`` is no item)."""
    sections: dict[str, list[str]] = {}
    for line in done.out.splitlines()[1:]:
        name, _, listed = line.strip().partition("  ")
        items = [item.strip() for item in listed.split(",") if item.strip()]
        sections[name.strip()] = [] if items == ["none"] else items
    return sections


@dataclass
class Subject:
    """What a refusal of step 13 is made on: one extension of a host, with the names its schema uses."""

    name: str
    entry: str
    context: tuple[str, str, str]
    """The context kind: ``(property of the schema, kind, id property)``."""
    obligation: tuple[tuple[str, ...], str, str]
    """An obligation kind: ``(property path to its array in the schema, kind, id property)``."""
    nested: tuple[tuple[str, ...], str]
    """A kind to nest in itself: the property path to its array in the schema, and the kind."""
    wrong_value: tuple[str, int, str, Any, str]
    """A value the schema refuses: ``(section, position, field, value, the type the schema asks for)``."""
    wrong_id: str
    wrong_data_schema: str
    renamed: tuple[str, tuple[str, ...]]
    """``(entry, property path)`` of the kind that is given the name of a toolkit kind."""
    unknown_link: tuple[str, tuple[str, ...]]
    """``(entry, property path)`` of a link field that is made to name a kind nobody declares."""
    others: tuple[str, ...] = field(default=())
    """The file stems of the other extensions of the host."""

    @property
    def stem(self) -> str:
        return stem_of(self.entry)


def stem_of(entry: str) -> str:
    return entry.replace("-", "_")


def schema_place(entry: str) -> str:
    return f"extensions/{stem_of(entry)}.schema.json"


def data_place(entry: str) -> str:
    return f"extensions/{stem_of(entry)}.json"
