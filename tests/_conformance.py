"""Conformance vectors: a frozen, type-exact record of what a script stem returns or refuses.

The rules a vector author follows are in ``tests/fixtures/core-conformance/README.md``.
This module reads and checks vector files; it never computes an expected value.
Expectations come from ``tests/_conformance_capture.py``, which a person runs by hand
against a named basis commit and which never writes inside pytest. The cases API is
``tests/_conformance_cases.py``; what only the basis source can answer (guards,
executed lines) is ``tests/_conformance_basis.py``.

Parts, in order:

* the value codec -- lossless, type-tagged JSON for every value a vector carries;
* the file format -- a strict loader that refuses unknown tags, duplicate keys,
  unknown fields, any byte outside printable ASCII and LF, and any other layout;
* history -- every vector line on the default branch stays byte-identical unless the
  file's ledger records its replacement; a branch that is only behind is told to merge;
* the function-list guard -- every public definition is covered or excluded;
* the runner -- loads a stem from each target tree the way the package loads flat
  scripts, executes one vector on a thread of its own under a pinned interpreter
  environment, and returns the observed outcome in stored form;
* the pytest suite -- ``define_tests`` gives a family module every test at once: a
  handful for each vector file, and one for each function of each tree, which runs
  every vector of that function and names each one that fails.
"""

from __future__ import annotations

import _thread
import ast
import builtins
import contextlib
import dataclasses
import datetime
import decimal
import gc
import hashlib
import importlib.metadata
import importlib.util
import inspect
import itertools
import json
import os
import pathlib
import re
import subprocess
import sys
import threading
import typing
import warnings
import weakref
import zoneinfo
from collections.abc import Callable, Iterator
from pathlib import Path
from types import FunctionType, ModuleType
from typing import Any

from tests._script_loader import load_isolated_module_uncached

REPO_ROOT = Path(__file__).resolve().parents[1]
FORMAT = "evidence-wiki-conformance-vectors"
FORMAT_VERSION = 6
#: Interpreter settings every vector runs under, whatever the process was started with.
PINNED = {"int_max_str_digits": 4300, "recursion_limit": 1000}
#: The C stack of the thread each vector runs on: the size the main thread of a macOS build has.
STACK_BYTES = 16 * 1024 * 1024
#: How many containers may enclose a recorded value: a list in a dict in a tuple is three deep.
MAX_DEPTH = 200
#: The tree expectations are captured from. The other targets must agree with it.
SOURCE_TREE = "workspace-template/scripts"
#: The only refs whose tip freezes vectors. A local branch is never one: anyone can move it.
DEFAULT_REFS = ("origin/main",)


class HistoryUnavailable(RuntimeError):
    """Git or the default branch is not available here, so nothing can be compared with it."""


@dataclasses.dataclass(frozen=True)
class Baseline:
    """A file as the default branch has it: at its tip, and where this branch was cut from it.

    ``cut`` is the file at the merge base of ``HEAD`` with the tip. It is the tip's own
    copy when ``HEAD`` contains the tip, or when no merge base can be found.
    """

    tip: bytes | None
    cut: bytes | None
    where: str


@dataclasses.dataclass(frozen=True)
class Checkout:
    """A working tree with its git history: where vector files live and what is committed."""

    root: Path

    @property
    def vector_dir(self) -> Path:
        return self.root / "tests" / "fixtures" / "core-conformance"

    def git(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, check=False)

    def commit(self, ref: str) -> str | None:
        try:
            completed = self.git("rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}")
        except OSError:
            return None
        return completed.stdout.decode("ascii").strip() if completed.returncode == 0 else None

    def default_tip(self) -> tuple[str, str]:
        """The commit at the tip of the default branch and the ref that named it."""
        try:
            repository = self.git("rev-parse", "--git-dir")
        except OSError as error:
            raise HistoryUnavailable(f"git cannot be run here ({error.strerror or error})") from None
        if repository.returncode != 0:
            said = repository.stderr.decode("utf-8", errors="replace").strip().splitlines()
            raise HistoryUnavailable(f"git cannot read this checkout ({said[0] if said else 'no reason given'})")
        for ref in DEFAULT_REFS:
            commit = self.commit(ref)
            if commit is not None:
                return commit, ref
        raise HistoryUnavailable(f"none of {list(DEFAULT_REFS)} is in this checkout")

    def cut_commit(self, tip: str) -> str:
        """Where ``HEAD`` left the default branch: their merge base, or ``tip`` when there is none to find."""
        completed = self.git("merge-base", "HEAD", tip)
        return completed.stdout.decode("ascii").strip() if completed.returncode == 0 else tip

    def blob(self, commit: str, path: Path) -> bytes | None:
        relative = path.resolve().relative_to(self.root.resolve()).as_posix()
        completed = self.git("cat-file", "blob", f"{commit}:{relative}")
        return completed.stdout if completed.returncode == 0 else None

    def baseline(self, path: Path) -> Baseline:
        """``path`` at the tip of the default branch and at the commit this branch was cut from it.

        The tip is what binds: a branch cut before the file landed, or stacked on the
        branch that added it, is held to what the default branch has now. The cut only
        tells apart what this branch changed from what the default branch changed since.
        """
        commit, ref = self.default_tip()
        cut = self.cut_commit(commit)
        tip = self.blob(commit, path)
        return Baseline(tip, tip if cut == commit else self.blob(cut, path), f"{ref} ({commit[:12]})")

    def missing_vector_files(self) -> tuple[list[str], list[str], str]:
        """Vector files at the default branch tip that are not in the working tree.

        First those this branch had when it was cut (it deleted them), then those the
        default branch gained since (merging brings them), then a name for the tip.
        """
        commit, ref = self.default_tip()
        present = {path.name for path in self.vector_dir.glob("*.json")}
        missing = set(self.vector_names(commit)) - present
        had = set(self.vector_names(self.cut_commit(commit)))
        return sorted(missing & had), sorted(missing - had), f"{ref} ({commit[:12]})"

    def vector_names(self, commit: str) -> list[str]:
        """The vector file names committed under the vector directory at ``commit``."""
        relative = self.vector_dir.resolve().relative_to(self.root.resolve()).as_posix()
        completed = self.git("ls-tree", "--name-only", commit, f"{relative}/")
        names = completed.stdout.decode("utf-8").splitlines() if completed.returncode == 0 else []
        return sorted(Path(name).name for name in names if name.endswith(".json"))


HERE = Checkout(REPO_ROOT)
VECTOR_DIR = HERE.vector_dir


@dataclasses.dataclass(frozen=True)
class ScriptTree:
    """One shipped copy of the flat scripts directory.

    Any other kind of target (a library facade, an installed package) provides the
    same four members: ``name``, ``load(stem)``, ``fresh(stem)`` and ``source(stem)``,
    which may return ``None`` when the target has no stem source of its own.
    """

    name: str
    directory: Path

    def load(self, stem: str) -> ModuleType:
        # The tree's own ``_workspace_module_loader`` gives the stem a private module
        # name and private copies of its siblings, then restores ``sys.modules``, so two
        # trees never share a module object, a sibling or an exception class. Loaded
        # for the caller alone and never taken from the cache other test modules load
        # their scripts through: what one of them patched and left behind in its module
        # could otherwise stand in for the stem's own behaviour. ``target_module`` keeps
        # the one load the vectors of a tree and stem share.
        return load_isolated_module_uncached(f"conformance_{self.name}_{stem}", self.directory / f"{stem}.py")

    def fresh(self, stem: str) -> ModuleType:
        """The stem loaded again from scratch, as a process meets it first: every lazy cache empty."""
        return load_isolated_module_uncached(f"conformance_{self.name}_{stem}_fresh", self.directory / f"{stem}.py")

    def source(self, stem: str) -> str | None:
        path = self.directory / f"{stem}.py"
        return path.read_text(encoding="utf-8") if path.is_file() else None


#: Every target the vectors run against. Adding a script tree is one line here.
TARGETS: tuple[ScriptTree, ...] = (
    ScriptTree("workspace-template", REPO_ROOT / "workspace-template" / "scripts"),
    ScriptTree("urban-heat-example", REPO_ROOT / "examples" / "urban-heat-resilience-workspace" / "scripts"),
)

#: Module names a refusal's classes may move between without changing their recorded
#: identity: ``{"new.module": "old_module"}``. A key naming one class,
#: ``"new.module.Class"``, takes precedence for that class, for a core script that took
#: classes from more than one stem.
MODULE_ALIASES: dict[str, str] = {
    "_core_bounds": "_evidence_authority",
    "_core_records": "_normalized_contract",
    "_core_records.IntakeInvalid": "_qualified_packet",
    "_core_signatures": "_handoff_signature",
    "_core_structured": "_structured_view",
}


class VectorFormatError(ValueError):
    """A vector file, an encoded value or a vector's setup does not follow the format."""


class ZoneDataMissing(VectorFormatError):
    """A vector looked up a time zone where the ``tzdata`` distribution is not installed."""


class Unencodable(TypeError):
    """A value has no lossless encoding; extend the codec rather than approximating it."""


# --------------------------------------------------------------------------- codec

#: Tags a vector may use for inputs and expectations alike.
VALUE_TAGS = frozenset({"$int", "$float", "$decimal", "$bytes", "$bytearray", "$tuple", "$dict", "$set",
                        "$frozenset", "$object", "$exception", "$path", "$date", "$datetime", "$str", "$function",
                        "$stub"})
#: Tags that only describe an observed result; an argument carrying one is refused.
OUTPUT_ONLY_TAGS = frozenset({"$pattern", "$ast", "$mark", "$typing", "$type", "$node"})
#: Path classes recorded by name and text. They are values: recording one touches no file system.
PATH_TYPES = {cls.__name__: cls for cls in (pathlib.PurePosixPath, pathlib.PosixPath, pathlib.PureWindowsPath)}
#: Trees with these tags are left out of the hashing that checks set members and dict keys for collisions.
UNHASHED_TAGS = ("$object", "$ast", "$pattern", "$exception", "$mark", "$typing", "$type", "$node", "$function", "$stub")
#: The mark LibYAML's parser makes, named as the fifth member of its ``$mark``; PyYAML's own mark has four.
C_MARK = "yaml._yaml.Mark"
#: The node classes of ``yaml.nodes``, with what a ``$node`` calls each and the name of its style field.
NODE_KINDS = {"ScalarNode": ("scalar", "style"), "SequenceNode": ("sequence", "flow_style"),
              "MappingNode": ("mapping", "flow_style")}
#: Integers wider than this many bits are spelled ``{"$int": "<hex>"}``: Python's JSON
#: reader refuses integers longer than 4,300 decimal digits. Narrower ones are plain JSON.
JSON_INT_BITS = 4096
IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
HEX = re.compile(r"(?:[0-9a-f]{2})*\Z")
#: Between a high surrogate and a low surrogate that follows it: where escaped JSON would join two code points.
SURROGATE_PAIR = re.compile("(?<=[\ud800-\udbff])(?=[\udc00-\udfff])")


def canonical(tree: Any) -> str:
    """The one spelling of an encoded tree; equal text means equal type and value."""
    return json.dumps(tree, ensure_ascii=True, sort_keys=True, separators=(", ", ": "), allow_nan=False)


def encode_text(text: str) -> Any:
    """A string as it is stored: itself, or its pieces where JSON would read two code points back as one.

    Escaped JSON writes an astral character as a high and a low surrogate. A string that
    holds those two as separate code points is written the same way and would be read
    back as the one character, so it is stored cut between them:
    ``{"$str": [piece, piece, ...]}``. Every other string, lone surrogates included, is
    plain JSON.
    """
    return text if SURROGATE_PAIR.search(text) is None else {"$str": SURROGATE_PAIR.split(text)}


def text_of(stored: Any) -> str:
    """The string a stored text stands for."""
    return stored if type(stored) is str else "".join(stored["$str"])


def _deeper(depth: int) -> int:
    if depth >= MAX_DEPTH:
        raise Unencodable(f"a value nested more than {MAX_DEPTH} containers deep; {MAX_DEPTH} is the limit for a "
                          "recorded value")
    return depth + 1


def encode(value: Any, module: ModuleType, depth: int = 0) -> Any:
    """Encode ``value`` losslessly. Exact types only: a subclass is not its base.

    ``depth`` is how many containers already enclose ``value``. No more than
    ``MAX_DEPTH`` may: the limit is this number and not what the interpreter's stack
    happens to allow, so a deeper value is refused the same way everywhere.
    """
    kind = type(value)
    if kind is int and value.bit_length() > JSON_INT_BITS:
        return {"$int": format(value, "x")}
    if value is None or kind is bool or kind is int:
        return value
    if kind is str:
        return encode_text(value)
    if kind is float:
        return {"$float": repr(value)}
    if kind is decimal.Decimal:
        return {"$decimal": str(value)}
    if kind is bytes:
        return {"$bytes": value.hex()}
    if kind is bytearray:
        return {"$bytearray": value.hex()}
    if kind is list:
        inner = _deeper(depth)
        return [encode(item, module, inner) for item in value]
    if kind is tuple:
        inner = _deeper(depth)
        return {"$tuple": [encode(item, module, inner) for item in value]}
    if kind is dict:
        inner = _deeper(depth)
        return {"$dict": [[encode(key, module, inner), encode(item, module, inner)] for key, item in value.items()]}
    if kind is set or kind is frozenset:
        inner = _deeper(depth)
        return {"$set" if kind is set else "$frozenset": sorted([encode(item, module, inner) for item in value],
                                                                key=canonical)}
    if isinstance(value, re.Pattern):
        return {"$pattern": [encode(value.pattern, module), value.flags]}
    if isinstance(value, ast.AST):
        try:
            return {"$ast": ast.dump(value, include_attributes=True)}
        except RecursionError:
            raise Unencodable("a syntax tree too deep to be written out") from None
    if isinstance(value, BaseException):
        return {"$exception": describe_refusal(value, module, _deeper(depth))}
    if PATH_TYPES.get(kind.__name__) is kind:
        return {"$path": [kind.__name__, encode_text(str(value))]}
    if kind is datetime.date:
        return {"$date": value.isoformat()}
    if kind is datetime.datetime:
        text = value.isoformat()
        if repr(datetime.datetime.fromisoformat(text)) != repr(value):
            raise Unencodable("a datetime whose time zone object, zone name or fold its ISO text does not keep")
        return {"$datetime": text}
    if typing.get_origin(value) is not None:
        # A typing alias such as Literal["a", "b"] or dict[str, int]: what it is built from, and of what.
        inner = _deeper(depth)
        return {"$typing": [_typing_name(typing.get_origin(value), module),
                            [_encode_typing_argument(item, module, inner) for item in typing.get_args(value)]]}
    if (kind.__module__, kind.__qualname__) == ("yaml.error", "Mark"):
        # A position in parsed text. The buffer it points into repeats the input and is left out.
        return {"$mark": [encode(value.name, module), value.index, value.line, value.column]}
    if f"{kind.__module__}.{kind.__qualname__}" == C_MARK:
        # The same position as LibYAML's parser reports it. It is another class and counts lines and columns
        # in its own way, so it is recorded as what it is; it keeps no buffer, and one that did is not this.
        if value.buffer is not None or value.pointer is not None:
            raise Unencodable(f"a {C_MARK} that holds a buffer or a pointer")
        return {"$mark": [encode(value.name, module), value.index, value.line, value.column, C_MARK]}
    if kind.__module__ == "yaml.nodes" and kind.__qualname__ in NODE_KINDS:
        return _encode_node(value, module, depth, frozenset())
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        if getattr(module, kind.__name__, None) is not kind:
            raise Unencodable(f"dataclass {kind.__module__}.{kind.__qualname__} is not exposed by the stem")
        inner = _deeper(depth)
        return {"$object": [kind.__name__, [[item.name, encode(getattr(value, item.name), module, inner)]
                                            for item in dataclasses.fields(value)]]}
    if kind is Stub:
        return {"$stub": [value.behaviour, None if value.calls is None else list(value.calls)]}
    if kind is FunctionType:
        return _encode_function(value, module)
    if isinstance(value, type):
        # A class as a value, such as the signal classes ``decimal.InvalidOperation`` carries in its arguments.
        return {"$type": type_ref(value, module)}
    raise Unencodable(f"no lossless encoding for {kind.__module__}.{kind.__qualname__}")


def _encode_node(node: Any, module: ModuleType, depth: int, above: frozenset) -> dict:
    """A node PyYAML composed: its kind, tag, value, marks and style, the nodes below it likewise.

    ``above`` holds the ids of the nodes this one lies in. An alias inside the node
    its anchor names makes the graph cyclic, and that has no finite record. A node
    reached twice without a cycle is written out at both places: that the two are
    one object is not recorded.
    """
    kind = type(node)
    if kind.__module__ != "yaml.nodes" or kind.__qualname__ not in NODE_KINDS:
        raise Unencodable(f"a YAML node that holds a {kind.__module__}.{kind.__qualname__} where a node belongs")
    shape, style = NODE_KINDS[kind.__qualname__]
    if id(node) in above:
        raise Unencodable("a YAML node that contains itself (an alias inside the node its anchor names); a cyclic "
                          "node graph cannot be written out")
    if set(vars(node)) != {"tag", "value", "start_mark", "end_mark", style}:
        raise Unencodable(f"a YAML {shape} node with attributes {sorted(vars(node))}; only tag, value, start_mark, "
                          f"end_mark and {style} are recorded")
    inner, below = _deeper(depth), above | {id(node)}
    held, kept = node.value, getattr(node, style)
    if type(node.tag) is not str or not (type(held) is str if shape == "scalar" else type(held) is list):
        raise Unencodable(f"a YAML {shape} node whose tag is no string or whose value is not what such a node holds")
    if not (kept is None or type(kept) is (str if shape == "scalar" else bool)):
        raise Unencodable(f"a YAML {shape} node whose {style} is a {type(kept).__name__}")
    if shape == "scalar":
        value = encode_text(held)
    elif shape == "sequence":
        value = [_encode_node(item, module, inner, below) for item in held]
    else:
        if not all(type(pair) is tuple and len(pair) == 2 for pair in held):
            raise Unencodable("a YAML mapping node whose value is not a list of (key node, value node) pairs")
        value = [[_encode_node(key, module, inner, below), _encode_node(item, module, inner, below)]
                 for key, item in held]
    marks = [None if mark is None else encode(mark, module, inner) for mark in (node.start_mark, node.end_mark)]
    if not all(mark is None or (type(mark) is dict and "$mark" in mark) for mark in marks):
        raise Unencodable(f"a YAML {shape} node whose mark is no mark")
    return {"$node": [shape, encode_text(node.tag), value, *marks, None if kept is None else encode(kept, module)]}


def _typing_name(form: Any, module: ModuleType) -> str:
    if isinstance(form, type) and form.__module__ == module.__name__:
        # A generic class the stem defines: its module name differs from tree to tree, its reference does not.
        return class_ref(form, module)
    name = getattr(form, "__qualname__", None) or getattr(form, "_name", None) or repr(form)
    return f"{form.__module__}.{name}"


def _encode_typing_argument(item: Any, module: ModuleType, depth: int) -> Any:
    """One argument of a typing alias: a class, a bare typing form, or a value or alias like any other."""
    if isinstance(item, type):
        return {"$type": type_ref(item, module)}
    if item is Ellipsis or (typing.get_origin(item) is None and getattr(item, "__module__", None) == "typing"):
        return {"$typing": ["builtins.Ellipsis" if item is Ellipsis else _typing_name(item, module), []]}
    return encode(item, module, depth)


def _inside(depth: int, where: str) -> int:
    if depth >= MAX_DEPTH:
        raise VectorFormatError(f"{where[:60]}{'...' if len(where) > 60 else ''}: nested more than {MAX_DEPTH} "
                                "containers deep, the limit for a recorded value")
    return depth + 1


def _check_text(stored: Any, where: str) -> None:
    """A text field: a string, or the ``$str`` form of one."""
    if type(stored) is not str:
        _require(type(stored) is dict and list(stored) == ["$str"], where, "a string")
        check_value(stored, where, output=False)


def check_value(tree: Any, where: str, *, output: bool, depth: int = 0) -> None:
    """Validate an encoded tree. ``output`` admits tags that only describe results.

    ``depth`` is how many containers enclose ``tree``. A container costs at most two
    call frames here, so ``MAX_DEPTH`` decides how deep a value may nest and the
    interpreter's stack does not.
    """
    if type(tree) is int and tree.bit_length() > JSON_INT_BITS:
        raise VectorFormatError(f"{where}: an integer wider than {JSON_INT_BITS} bits is spelled {{\"$int\": ...}}")
    if tree is None or type(tree) in (bool, int, str):
        return
    if type(tree) is list:
        deeper = _inside(depth, where)
        for index, item in enumerate(tree):
            check_value(item, f"{where}[{index}]", output=output, depth=deeper)
        return
    if type(tree) is not dict:
        raise VectorFormatError(f"{where}: {type(tree).__name__} is not an encoded value")
    if len(tree) != 1:
        raise VectorFormatError(f"{where}: an encoded object has exactly one tag key, found {sorted(tree)}")
    (tag, payload), = tree.items()
    if tag in OUTPUT_ONLY_TAGS and not output:
        raise VectorFormatError(f"{where}: {tag} describes a result and cannot be an argument")
    if tag not in VALUE_TAGS and tag not in OUTPUT_ONLY_TAGS:
        raise VectorFormatError(f"{where}: unknown tag {tag!r}")
    inner = f"{where}.{tag}"
    if tag == "$int":
        _require(type(payload) is str and re.fullmatch(r"-?[1-9a-f][0-9a-f]*", payload) is not None, inner,
                 "signed lowercase hex without leading zeros")
        _require(int(payload, 16).bit_length() > JSON_INT_BITS, inner, f"more than {JSON_INT_BITS} bits; "
                 "narrower integers are plain JSON")
    elif tag == "$str":
        _require(type(payload) is list and all(type(item) is str for item in payload)
                 and encode_text("".join(payload)) == tree, inner,
                 "the pieces of a string cut between each high surrogate and the low surrogate after it")
    elif tag == "$float":
        _require(type(payload) is str, inner, "a string")
        try:
            parsed = float(payload)
        except ValueError:
            raise VectorFormatError(f"{inner}: {payload!r} is not a float") from None
        _require(repr(parsed) == payload, inner, f"the canonical spelling {repr(parsed)!r}, not {payload!r}")
    elif tag == "$decimal":
        _require(type(payload) is str, inner, "a string")
        try:
            parsed = decimal.Decimal(payload)
        except decimal.InvalidOperation:
            raise VectorFormatError(f"{inner}: {payload!r} is not a decimal") from None
        _require(str(parsed) == payload, inner, f"the canonical spelling {str(parsed)!r}, not {payload!r}")
    elif tag in ("$bytes", "$bytearray"):
        _require(type(payload) is str and HEX.fullmatch(payload) is not None, inner, "lowercase hex pairs")
    elif tag in ("$tuple", "$set", "$frozenset"):
        _require(type(payload) is list, inner, "a list")
        deeper = _inside(depth, where)
        for index, item in enumerate(payload):
            check_value(item, f"{inner}[{index}]", output=output, depth=deeper)
        if tag != "$tuple":
            spelled = [canonical(item) for item in payload]
            _require(spelled == sorted(set(spelled)), inner, "unique members in canonical order")
            _require_distinct(payload, inner, "members")
    elif tag == "$dict":
        _require(type(payload) is list and all(type(pair) is list and len(pair) == 2 for pair in payload),
                 inner, "a list of [key, value] pairs")
        deeper = _inside(depth, where)
        for index, (key, item) in enumerate(payload):
            check_value(key, f"{inner}[{index}][0]", output=output, depth=deeper)
            check_value(item, f"{inner}[{index}][1]", output=output, depth=deeper)
        keys = [pair[0] for pair in payload]
        _require(len({canonical(key) for key in keys}) == len(keys), inner, "unique keys")
        _require_distinct(keys, inner, "keys")
    elif tag == "$object":
        _require(type(payload) is list and len(payload) == 2 and type(payload[0]) is str
                 and IDENTIFIER.fullmatch(payload[0]) is not None and type(payload[1]) is list
                 and all(type(pair) is list and len(pair) == 2 and type(pair[0]) is str
                         and IDENTIFIER.fullmatch(pair[0]) is not None for pair in payload[1]),
                 inner, "[class name, [[field, value], ...]]")
        names = [pair[0] for pair in payload[1]]
        _require(len(names) == len(set(names)), inner, "unique field names")
        deeper = _inside(depth, where)
        for name, item in payload[1]:
            check_value(item, f"{inner}.{name}", output=output, depth=deeper)
    elif tag == "$pattern":
        _require(type(payload) is list and len(payload) == 2 and type(payload[1]) is int, inner,
                 "[pattern, flags]")
        check_value(payload[0], inner, output=output)
    elif tag == "$exception":
        check_exception(payload, inner, output=output, depth=_inside(depth, where))
    elif tag == "$path":
        _require(type(payload) is list and len(payload) == 2 and payload[0] in PATH_TYPES, inner,
                 f"[one of {sorted(PATH_TYPES)}, text]")
        _check_text(payload[1], inner)
        _require(str(PATH_TYPES[payload[0]](text_of(payload[1]))) == text_of(payload[1]), inner,
                 "the path's own spelling")
    elif tag in ("$date", "$datetime"):
        parse = datetime.date.fromisoformat if tag == "$date" else datetime.datetime.fromisoformat
        try:
            spelled = parse(payload).isoformat() if type(payload) is str else None
        except ValueError:
            spelled = None
        _require(spelled == payload, inner, "ISO 8601 text as isoformat() writes it")
    elif tag == "$typing":
        _require(type(payload) is list and len(payload) == 2 and type(payload[0]) is str
                 and type(payload[1]) is list, inner, "[origin, [argument, ...]]")
        deeper = _inside(depth, where)
        for index, item in enumerate(payload[1]):
            check_value(item, f"{inner}[{index}]", output=output, depth=deeper)
    elif tag == "$type":
        refs = payload if type(payload) is list else [payload]
        _require(bool(refs) and all(type(item) is str and CLASS_REF.fullmatch(item) is not None for item in refs)
                 and (type(payload) is list) == refs[0].startswith(STEM_REFS), inner,
                 "a class reference, or for a class the stem provides its reference followed by those of its bases")
    elif tag == "$function":
        _require(type(payload) is list and len(payload) == 2 and all(type(item) is str for item in payload)
                 and STEM.fullmatch(payload[0]) is not None and IDENTIFIER.fullmatch(payload[1]) is not None,
                 inner, "[script, function name]")
    elif tag == "$stub":
        _check_stub(payload, inner, output=output, depth=_inside(depth, where))
    elif tag == "$mark":
        _require(type(payload) is list and len(payload) in (4, 5)
                 and all(type(item) is int for item in payload[1:4]) and payload[4:] in ([], [C_MARK]),
                 inner, f"[name, index, line, column] or [name, index, line, column, {C_MARK!r}]")
        check_value(payload[0], inner, output=output)
    elif tag == "$node":
        _require(type(payload) is list and len(payload) == 6
                 and payload[0] in [shape for shape, _ in NODE_KINDS.values()], inner,
                 "[scalar, sequence or mapping, tag, value, start mark, end mark, style]")
        shape, label, held, start, end, kept = payload
        _check_text(label, f"{inner}[1]")
        for index, mark in ((3, start), (4, end)):
            _require(mark is None or (type(mark) is dict and list(mark) == ["$mark"]), f"{inner}[{index}]",
                     "a mark or null")
            check_value(mark, f"{inner}[{index}]", output=output)
        if shape == "scalar":
            _check_text(held, f"{inner}[2]")
            _require(kept is None or type(kept) is str, f"{inner}[5]", "a scalar style or null")
            return
        _require(kept is None or type(kept) is bool, f"{inner}[5]", "a flow style or null")
        _require(type(held) is list and (shape == "sequence" or all(type(pair) is list and len(pair) == 2
                                                                    for pair in held)),
                 f"{inner}[2]", "a list of nodes" if shape == "sequence" else "a list of [key node, value node]")
        deeper = _inside(depth, where)
        for index, below in enumerate(held if shape == "sequence" else [node for pair in held for node in pair]):
            _require(type(below) is dict and list(below) == ["$node"], f"{inner}[2][{index}]", "a node")
            check_value(below, f"{inner}[2][{index}]", output=output, depth=deeper)
    elif tag == "$ast":
        _require(type(payload) is str, inner, "a string")


def _require(condition: bool, where: str, wanted: str) -> None:
    if not condition:
        raise VectorFormatError(f"{where}: expected {wanted}")


_PLAIN = ModuleType("conformance_plain_values")


def _require_distinct(items: list, where: str, what: str) -> None:
    """Members Python treats as equal (``1`` and ``true``) would collapse on decoding."""
    plain = [item for item in items if not any(tag in canonical(item) for tag in UNHASHED_TAGS)]
    try:
        decoded = [_decode(item, _PLAIN) for item in plain]
        distinct = len(set(decoded)) == len(decoded)
    except TypeError:
        raise VectorFormatError(f"{where}: {what} must be hashable") from None
    _require(distinct, where, f"{what} that stay distinct in Python (1, 1.0 and true are one key)")


def decode(tree: Any, module: ModuleType) -> Any:
    """Build the argument ``tree`` describes, with stem classes taken from ``module``."""
    check_value(tree, "argument", output=False)
    built = _decode(tree, module)
    if canonical(encode(built, module)) != canonical(tree):
        raise VectorFormatError("argument: does not round-trip through encoding")
    return built


def _decode(tree: Any, module: ModuleType) -> Any:
    if tree is None or type(tree) in (bool, int, str):
        return tree
    if type(tree) is list:
        return [_decode(item, module) for item in tree]
    (tag, payload), = tree.items()
    if tag == "$int":
        return int(payload, 16)
    if tag == "$float":
        return float(payload)
    if tag == "$decimal":
        return decimal.Decimal(payload)
    if tag == "$bytes":
        return bytes.fromhex(payload)
    if tag == "$bytearray":
        return bytearray.fromhex(payload)
    if tag == "$str":
        return "".join(payload)
    if tag == "$tuple":
        return tuple([_decode(item, module) for item in payload])
    if tag == "$dict":
        return {_decode(key, module): _decode(item, module) for key, item in payload}
    if tag in ("$set", "$frozenset"):
        return (set if tag == "$set" else frozenset)([_decode(item, module) for item in payload])
    if tag == "$path":
        return PATH_TYPES[payload[0]](text_of(payload[1]))
    if tag == "$date":
        return datetime.date.fromisoformat(payload)
    if tag == "$datetime":
        return datetime.datetime.fromisoformat(payload)
    if tag == "$exception":
        return _decode_exception(payload, module)
    if tag == "$function":
        return stem_function(module, *payload)
    if tag == "$stub":
        return Stub(payload, module)
    if tag != "$object":
        raise VectorFormatError(f"{tag} cannot be decoded")
    name, fields = payload
    cls = getattr(module, name, None)
    if not (isinstance(cls, type) and dataclasses.is_dataclass(cls)):
        raise VectorFormatError(f"$object: the stem exposes no dataclass named {name!r}")
    init = {item.name for item in dataclasses.fields(cls) if item.init}
    built = cls(**{field: _decode(item, module) for field, item in fields if field in init})
    if canonical(encode(built, module)) != canonical(tree):
        raise VectorFormatError(f"$object {name}: the stored fields do not round-trip; list every field in "
                                "declaration order, with the value a non-init field takes by default")
    return built


def _decode_exception(record: dict, module: ModuleType) -> BaseException:
    """An exception instance to pass as an argument: built without its ``__init__``, then given its state."""
    space, _, name = record["class"].partition(".")
    cls = getattr(builtins if space == "builtins" else module, name, None) if space in ("builtins", "stem") else None
    if not (isinstance(cls, type) and issubclass(cls, BaseException)):
        raise VectorFormatError(f"$exception: {record['class']} is not an exception class of builtins or the stem")
    if record["cause"] is not None or record["context"] is not None or record["suppress_context"]:
        raise VectorFormatError("$exception: an exception passed as an argument has no cause and no context")
    error = cls.__new__(cls, *[_decode(item, module) for item in record["args"]])
    for name, item in record["attributes"]:
        setattr(error, name, _decode(item, module))
    if record["notes"] is not None:
        error.__notes__ = _decode(record["notes"], module)
    return error


# --------------------------------------------------------------------------- callables as inputs

class StubRefused(VectorFormatError):
    """A stub was called in a way its definition has no answer for, so the vector has no outcome."""


class _StubMiss(BaseException):
    """Raised out of a stub that cannot answer: not an ``Exception``, so that the stem does not handle it."""


_RUN = threading.local()


def _class_for_stub(ref: str, module: ModuleType) -> type:
    space, _, name = ref.partition(".")
    cls = getattr(builtins if space == "builtins" else module, name, None) if space in ("builtins", "stem") else None
    if not (isinstance(cls, type) and issubclass(cls, BaseException)):
        raise VectorFormatError(f"$stub: {ref} is not an exception class of builtins or the stem")
    return cls


class Stub:
    """A callable whose whole behaviour is the data in its ``$stub``: built for one run of one vector.

    ``behaviour`` is ``["returns", value]``, ``["raises", class reference, [argument,
    ...]]`` or ``["answers", [[args, kwargs, returns-or-raises], ...]]``. ``calls`` is
    ``None``, or the calls received so far as ``[args, kwargs]`` in stored form. They
    are part of what the stub encodes to, so a stub that was called no longer equals
    the argument it was passed as, and the vector's outcome shows the calls.
    """

    def __init__(self, definition: list, module: ModuleType) -> None:
        self.behaviour, calls = definition
        self.calls = None if calls is None else list(calls)
        self.module, self.failures = module, []
        answers = [entry[2] for entry in self.behaviour[1]] if self.behaviour[0] == "answers" else [self.behaviour]
        for answer in answers:
            if answer[0] == "raises":
                _class_for_stub(answer[1], module)
        made = getattr(_RUN, "stubs", None)
        if made is not None:
            made.append(self)

    def _miss(self, what: str) -> _StubMiss:
        self.failures.append(what)
        return _StubMiss(what)

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        answer = self.behaviour
        if self.calls is not None or answer[0] == "answers":
            try:
                received = [[encode(item, self.module) for item in args],
                            [[key, encode(item, self.module)] for key, item in kwargs.items()]]
            except Unencodable as error:
                raise self._miss(f"was called with an argument that cannot be recorded ({error})") from None
            if self.calls is not None:
                self.calls.append(received)
            if answer[0] == "answers":
                wanted = _call_key(received)
                answer = next((entry[2] for entry in answer[1] if _call_key(entry) == wanted), None)
                if answer is None:
                    raise self._miss(f"was called with {_show(received)}, which its table of answers does not hold")
        if answer[0] == "returns":
            return _decode(answer[1], self.module)
        raise _class_for_stub(answer[1], self.module)(*[_decode(item, self.module) for item in answer[2]])


def _call_key(entry: list) -> str:
    """What identifies a call in a table of answers: its positional arguments, and its keyword arguments by name."""
    return canonical([entry[0], sorted(entry[1], key=lambda pair: pair[0])])


#: Stem module -> the namespaces of the sibling scripts its function references resolve in, by script path.
_SIBLINGS: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def stem_function(module: ModuleType, script: str, name: str) -> Any:
    """The module-level function ``<script>.py`` beside the stem ``module`` has as ``name``, as that stem meets it.

    For the stem's own file that is what the stem holds under the name. For a sibling
    it is what the copy the stem itself imported holds, where the stem has that module
    or a function of it; otherwise what a copy loaded for this stem alone, once, holds.

    The script is where the name is looked up, not where the function must be written:
    a function the script imports from another script of the directory under its own
    name is the same reference as before it moved there.
    """
    if STEM.fullmatch(script) is None or IDENTIFIER.fullmatch(name) is None or not getattr(module, "__file__", None):
        raise VectorFormatError(f"$function: {script!r}, {name!r} names no function of a script beside the stem")
    own = Path(module.__file__).resolve()
    path = own.with_name(f"{script}.py")
    if path == own:
        space = vars(module)
    else:
        kept = _SIBLINGS.setdefault(module, {})
        if path not in kept:
            if not path.is_file():
                raise VectorFormatError(f"$function: there is no {script}.py beside the stem")
            held = [vars(item) if isinstance(item, ModuleType) else item.__globals__
                    for item in list(vars(module).values())
                    if (isinstance(item, ModuleType) and getattr(item, "__file__", None)
                        and Path(item.__file__).resolve() == path)
                    or (type(item) is FunctionType and Path(item.__code__.co_filename).resolve() == path)]
            if held:
                kept[path] = held[0]
            elif module.__package__:  # an installed package: its sibling is a submodule, with relative imports
                kept[path] = vars(importlib.import_module(f"{module.__package__}.{script}"))
            else:
                kept[path] = vars(load_isolated_module_uncached(f"conformance_sibling_{script}", path))
        space = kept[path]
    found = space.get(name)
    if not (type(found) is FunctionType and found.__closure__ is None and found.__qualname__ == name
            and Path(found.__code__.co_filename).resolve().parent == own.parent):
        raise VectorFormatError(f"$function: {script}.py has no module-level function {name} of the scripts "
                                "directory (a lambda, a closure, a method, a class, a function held under another "
                                "name than its own and one imported from outside the directory are none)")
    return found


def _encode_function(value: Any, module: ModuleType) -> dict:
    """A reference to a module-level function of the stem or of a script beside it; nothing else has one.

    A function the stem holds under the function's own name is a function of the stem,
    wherever in the scripts directory it is written: like a class, it keeps its
    reference when it moves to a sibling and the stem goes on providing it. Any other
    is named by the script that defines it.
    """
    name, path = value.__name__, Path(value.__code__.co_filename).resolve()
    if value.__closure__ is not None or value.__qualname__ != name or IDENTIFIER.fullmatch(name) is None:
        raise Unencodable(f"a function that is a lambda, a closure or defined inside another definition "
                          f"({value.__qualname__}); only a module-level function of the stem or of a script "
                          "beside it can be passed, by reference")
    if not getattr(module, "__file__", None) or path.parent != Path(module.__file__).resolve().parent:
        raise Unencodable(f"a function defined outside the scripts directory ({value.__module__}.{name}); pass a "
                          "function of the stem or of a script beside it, or a stub")
    if vars(module).get(name) is value:
        return {"$function": [Path(module.__file__).stem, name]}
    try:
        same = stem_function(module, path.stem, name) is value
    except VectorFormatError as error:
        raise Unencodable(str(error)) from None
    if not same:
        raise Unencodable(f"a function {path.stem}.{name} of another load of that script than the one the stem's "
                          "references resolve in")
    return {"$function": [path.stem, name]}


def _check_answer(answer: Any, where: str, depth: int) -> None:
    _require(type(answer) is list and answer[:1] in (["returns"], ["raises"])
             and len(answer) == (2 if answer[0] == "returns" else 3), where,
             '["returns", value] or ["raises", class reference, [argument, ...]]')
    if answer[0] == "returns":
        check_value(answer[1], f"{where}[1]", output=False, depth=depth)
        return
    _require(type(answer[1]) is str and CLASS_REF.fullmatch(answer[1]) is not None
             and answer[1].partition(".")[0] in ("builtins", "stem") and type(answer[2]) is list, where,
             "an exception class of builtins or the stem, and a list of arguments")
    check_value(answer[2], f"{where}[2]", output=False, depth=depth)


def _check_call(call: Any, where: str, *, output: bool, depth: int) -> None:
    _require(type(call) is list and len(call) >= 2 and type(call[0]) is list and type(call[1]) is list
             and all(type(pair) is list and len(pair) == 2 and type(pair[0]) is str for pair in call[1])
             and len({pair[0] for pair in call[1]}) == len(call[1]), where,
             "[positional arguments, [[name, value], ...]]")
    check_value([call[0], [pair[1] for pair in call[1]]], where, output=output, depth=depth)


def _check_stub(payload: Any, where: str, *, output: bool, depth: int) -> None:
    _require(type(payload) is list and len(payload) == 2 and type(payload[0]) is list and len(payload[0]) >= 2
             and (payload[1] is None or type(payload[1]) is list), where, "[behaviour, calls or null]")
    behaviour, calls = payload
    if behaviour[0] == "answers":
        _require(len(behaviour) == 2 and type(behaviour[1]) is list and bool(behaviour[1]), where,
                 '["answers", [[args, kwargs, answer], ...]] with at least one entry')
        for index, entry in enumerate(behaviour[1]):
            _require(type(entry) is list and len(entry) == 3, f"{where}.answers[{index}]", "[args, kwargs, answer]")
            _check_call(entry, f"{where}.answers[{index}]", output=False, depth=depth)
            _check_answer(entry[2], f"{where}.answers[{index}]", depth)
        _require(len({_call_key(entry) for entry in behaviour[1]}) == len(behaviour[1]), where,
                 "one answer for each call in the table")
    else:
        _check_answer(behaviour, where, depth)
    for index, call in enumerate(calls or []):
        _require(type(call) is list and len(call) == 2, f"{where}.calls[{index}]",
                 "[positional arguments, [[name, value], ...]]")
        _check_call(call, f"{where}.calls[{index}]", output=output, depth=depth)


# --------------------------------------------------------------------------- file format

HEADER_KEYS = frozenset({"capture", "coverage", "format", "format_version", "ledger", "module", "stem", "surface",
                         "vectors"})
CAPTURE_KEYS = frozenset({"commit", "dependencies", "implementation", "pinned", "python", "source", "source_sha256",
                          "tree"})
#: Present only in a file some of whose vectors need a distribution the others do not: those distributions.
OPTIONAL_CAPTURE_KEYS = frozenset({"optional"})
COVERAGE_KEYS = frozenset({"executed", "statements", "unreached"})
#: Present only beside ``capture.optional``: the statement lines that no vector without ``needs`` executes.
OPTIONAL_COVERAGE_KEYS = frozenset({"optional"})
UNREACHED_KEYS = frozenset({"lines", "occurrence", "reason", "text"})
SURFACE_KEYS = frozenset({"covered", "excluded", "refusal_only"})
VECTOR_KEYS = frozenset({"args", "backstops", "beyond", "expect", "guards", "id", "kind", "kwargs", "receiver",
                         "setup", "target"})
#: Only a vector that cannot run without a distribution has it: the names of the distributions, sorted.
OPTIONAL_VECTOR_KEYS = frozenset({"needs"})
REFUSAL_KEYS = frozenset({"args", "attributes", "cause", "class", "context", "message", "mro", "notes",
                          "suppress_context"})
OBSERVED_AFTER = frozenset({"receiver_changes", "args_after", "kwargs_after", "receiver_args_after",
                            "receiver_kwargs_after"})
#: Those of them that only a vector with a receiver can have.
RECEIVER_AFTER = frozenset({"receiver_changes", "receiver_args_after", "receiver_kwargs_after"})
LEDGER_KEYS = frozenset({"action", "id", "previous_sha256", "reason"})
KINDS = frozenset({"call", "method", "constant"})
#: The closed set of reasons a public name may be left without vectors.
EXCLUSION_CATEGORIES = ("exception-class", "unencodable", "stateful", "effectful", "covered-through", "defined-in",
                        "platform-dependent")
#: The exclusions whose function bodies the vectors need not execute.
UNEXECUTED_EXCLUSIONS = ("unencodable", "stateful", "effectful")
#: The closed set of reasons a statement line may be left unexecuted by every vector.
UNREACHED_CATEGORIES = ("unreachable", "unencodable", "stateful", "effectful", "excluded")
TARGET = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)?\Z")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
MAX_SLUG = 64
CLASS_REF = re.compile(r"(?:builtins|stem|stem-private|[A-Za-z_][A-Za-z0-9_.]*)\.[A-Za-z_][A-Za-z0-9_.<>]*\Z")
#: How the reference of a class the stem provides starts. Such a name says nothing about where the class is from.
STEM_REFS = ("stem.", "stem-private.")
STEM = re.compile(r"_?[a-z][a-z0-9_]*\Z")
OBJECT_ID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
MIN_REASON = 12
#: Bytes a vector file may contain: printable ASCII and LF. Everything else is escaped.
ALLOWED_BYTES = frozenset(range(0x20, 0x7F)) | {0x0A}
_ALLOWED = bytes(sorted(ALLOWED_BYTES))


def _list_lines(key: str, items: list, end: str) -> list[str]:
    rendered = [canonical(item) for item in items]
    return [f'"{key}": [', *(line + "," for line in rendered[:-1]), *rendered[-1:], "]" + end]


def render_file(document: dict) -> bytes:
    """The only layout a vector file may have: one header key, ledger entry or vector per line."""
    lines = ["{"]
    for key in sorted(set(document) - {"vectors"}):
        if key == "ledger":
            lines += _list_lines(key, document[key], ",")
        else:
            lines.append(f"{canonical(key)}: {canonical(document[key])},")
    lines += _list_lines("vectors", document["vectors"], "")
    lines.append("}")
    return ("\n".join(lines) + "\n").encode("ascii")


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict:
    result: dict = {}
    for key, value in pairs:
        if key in result:
            raise VectorFormatError(f"duplicate key {key!r}")
        result[key] = value
    return result


def _no_json_float(text: str) -> float:
    raise VectorFormatError(f"JSON number {text} is not allowed; floats are spelled {{\"$float\": ...}}")


def _no_json_constant(text: str) -> float:
    raise VectorFormatError(f"JSON constant {text} is not allowed; floats are spelled {{\"$float\": ...}}")


#: How many JSON brackets may be open at once in a vector file. A container of a recorded value is written
#: with at most six (a stub's table of answers) and the file wraps a value in fewer than thirty, so no file
#: the capture tool writes comes near it, and every build's JSON parser reads this many.
MAX_JSON_NESTING = 8 * MAX_DEPTH
_JSON_STRING = re.compile(rb'"(?:[^"\\]++|\\.)*+"')  # possessive: a long string needs no memory to step back
_BRACKETS = bytes(byte for byte in range(256) if byte not in b"[]{}")
_BRACKET_STEP = [1 if byte in b"[{" else -1 for byte in range(256)]


def json_nesting(raw: bytes) -> int:
    """The most JSON brackets ``raw`` has open at once, counted from its bytes without parsing them."""
    brackets = _JSON_STRING.sub(b"", raw).translate(None, _BRACKETS)
    return max(itertools.accumulate(map(_BRACKET_STEP.__getitem__, brackets), initial=0))


def parse_document(raw: bytes, *, name: str) -> dict:
    """Parse and validate a vector file's bytes. Every rule here is a refusal, never a repair."""
    if raw.translate(None, _ALLOWED) != b"":
        offset, byte = next((offset, byte) for offset, byte in enumerate(raw) if byte not in ALLOWED_BYTES)
        hint = " (a CRLF rewrite of the file)" if byte == 0x0D else ""
        raise VectorFormatError(f"{name}: byte 0x{byte:02x} at offset {offset} is not printable ASCII "
                                f"or LF{hint}; every other character is stored escaped")
    # Counted here and not left to the parser: how deep a document a JSON parser reads before it gives up
    # differs from one interpreter build to the next, and what a file is refused for must not.
    if json_nesting(raw) > MAX_JSON_NESTING:
        raise VectorFormatError(f"{name}: not a readable vector file: more than {MAX_JSON_NESTING} JSON brackets "
                                "are open at once, which no recorded value needs")
    try:
        document = json.loads(raw.decode("ascii"), object_pairs_hook=_no_duplicate_keys,
                              parse_float=_no_json_float, parse_constant=_no_json_constant)
        validate_document(document, name=name)
    except VectorFormatError as error:
        raise VectorFormatError(f"{name}: {error}") from None
    except (ValueError, RecursionError) as error:  # JSON syntax, over-long integers, deep nesting
        raise VectorFormatError(f"{name}: not a readable vector file: {type(error).__name__}: {error}") from None
    if render_file(document) != raw:
        raise VectorFormatError(f"{name}: not in the layout the capture tool writes; never edit a vector file "
                                "by hand, recapture it")
    return document


def _exact_keys(value: Any, keys: frozenset, where: str, optional: frozenset = frozenset()) -> None:
    if type(value) is not dict:
        raise VectorFormatError(f"{where}: expected an object")
    if not keys <= set(value) <= keys | optional:
        unknown, missing = sorted(set(value) - keys - optional), sorted(keys - set(value))
        raise VectorFormatError(f"{where}: unknown fields {unknown}, missing fields {missing}")


def check_reason(reason: Any, where: str, *, categories: tuple[str, ...] | None = None) -> None:
    if type(reason) is not str or len(reason.strip()) < MIN_REASON or encode_text(reason) is not reason:
        raise VectorFormatError(f"{where}: a reason of at least {MIN_REASON} characters is required")
    if categories is not None:
        category, _, text = reason.partition(": ")
        if category == "defined-in" and category in categories:
            # The text is the sibling stem that defines the name; it may be short.
            if STEM.fullmatch(text.split(" ")[0]) is None:
                raise VectorFormatError(f"{where}: 'defined-in: ' is followed by the stem that defines the name, "
                                        f"not {reason!r}")
        elif category not in categories or len(text.strip()) < MIN_REASON:
            raise VectorFormatError(f"{where}: a reason starts with one of {list(categories)} followed by ': ' "
                                    f"and at least {MIN_REASON} characters, not {reason!r}")


def validate_document(document: Any, *, name: str) -> None:
    _exact_keys(document, HEADER_KEYS, "header")
    if document["format"] != FORMAT or document["format_version"] != FORMAT_VERSION:
        raise VectorFormatError(f"header: format must be {FORMAT!r} version {FORMAT_VERSION}")
    stem = document["stem"]
    if type(stem) is not str or STEM.fullmatch(stem) is None or name != f"{stem}.json":
        raise VectorFormatError(f"header: stem {stem!r} must name the file {name!r}")
    if document["module"] != module_for(stem):
        raise VectorFormatError(f"header: module must be {module_for(stem)!r}, the family module of {stem}")
    capture = document["capture"]
    _exact_keys(capture, CAPTURE_KEYS, "capture", optional=OPTIONAL_CAPTURE_KEYS)
    for key, pattern in (("commit", OBJECT_ID), ("tree", OBJECT_ID), ("source_sha256", SHA256),
                         ("python", re.compile(r"\d+\.\d+\.\d+\Z"))):
        if type(capture[key]) is not str or pattern.fullmatch(capture[key]) is None:
            raise VectorFormatError(f"capture.{key}: malformed {capture[key]!r}")
    if (capture["implementation"] != "cpython" or type(capture["source"]) is not str
            or not capture["source"].endswith(f"/{stem}.py")):
        raise VectorFormatError("capture: implementation must be cpython and source the stem's path")
    if capture["pinned"] != PINNED:
        raise VectorFormatError(f"capture.pinned: this harness runs vectors under {PINNED}; a file captured under "
                                "other settings is captured again")
    used = capture["dependencies"]
    if not _is_dependency_list(used):
        raise VectorFormatError("capture.dependencies: expected [[distribution, version], ...] sorted by name, an "
                                "entry ending in {fact: value, ...} where the build of the distribution matters")
    optional = capture.get("optional")
    if "optional" in capture and (not optional or not _is_dependency_list(optional)
                                  or {entry[0] for entry in optional} & {entry[0] for entry in used}):
        raise VectorFormatError("capture.optional: expected a non-empty [[distribution, version], ...] sorted by "
                                "name, naming no distribution that capture.dependencies names")
    _validate_coverage(document["coverage"], optional=optional is not None)
    surface = document["surface"]
    _exact_keys(surface, SURFACE_KEYS, "surface")
    covered, excluded, refusal_only = surface["covered"], surface["excluded"], surface["refusal_only"]
    if (type(covered) is not list or not all(type(item) is str and TARGET.fullmatch(item) for item in covered)
            or covered != sorted(set(covered))):
        raise VectorFormatError("surface.covered: expected sorted unique target names")
    for label, table in (("excluded", excluded), ("refusal_only", refusal_only)):
        if type(table) is not dict or list(table) != sorted(table) or not all(TARGET.fullmatch(key) for key in table):
            raise VectorFormatError(f"surface.{label}: expected {{target: reason}} sorted by target")
    for key, reason in excluded.items():
        check_reason(reason, f"surface.excluded.{key}", categories=EXCLUSION_CATEGORIES)
    for key, reason in refusal_only.items():
        check_reason(reason, f"surface.refusal_only.{key}")
    if set(covered) & set(excluded):
        raise VectorFormatError(f"surface: listed as both covered and excluded: {sorted(set(covered) & set(excluded))}")
    if not set(refusal_only) <= set(covered):
        raise VectorFormatError(f"surface.refusal_only: not covered: {sorted(set(refusal_only) - set(covered))}")
    ledger = document["ledger"]
    if type(ledger) is not list:
        raise VectorFormatError("ledger: expected a list")
    for index, entry in enumerate(ledger):
        where = f"ledger[{index}]"
        _exact_keys(entry, LEDGER_KEYS, where)
        if entry["action"] not in ("retire", "restate") or type(entry["id"]) is not str:
            raise VectorFormatError(f"{where}: action is retire or restate, id a vector id")
        check_reason(entry["reason"], f"{where}.reason")
        if type(entry["previous_sha256"]) is not str or SHA256.fullmatch(entry["previous_sha256"]) is None:
            raise VectorFormatError(f"{where}.previous_sha256: malformed")
    retired = {entry["id"] for entry in ledger if entry["action"] == "retire"}
    vectors = document["vectors"]
    if type(vectors) is not list or not vectors:
        raise VectorFormatError("vectors: expected a non-empty list")
    seen: dict[str, str] = {}
    for index, vector in enumerate(vectors):
        where = f"vectors[{index}]"
        _validate_vector(vector, where, set(covered))
        if not set(vector.get("needs", ())) <= {entry[0] for entry in optional or ()}:
            raise VectorFormatError(f"{where}.needs: {vector['needs']} is not among the distributions in "
                                    "capture.optional")
        if vector["id"] in seen:
            raise VectorFormatError(f"{where}: duplicate id {vector['id']!r}")
        if vector["id"] in retired:
            raise VectorFormatError(f"{where}: id {vector['id']!r} is retired in the ledger and cannot return")
        seen[vector["id"]] = vector_sha256(vector)
    if {name for vector in vectors for name in vector.get("needs", ())} != {entry[0] for entry in optional or ()}:
        raise VectorFormatError("capture.optional: names exactly the distributions that some vector needs")
    # What a ledger must satisfy even where no history is available to compare it with.
    last: dict[str, dict] = {}
    for index, entry in enumerate(ledger):
        earlier = last.get(entry["id"])
        if earlier is not None and (earlier["action"] == "retire"
                                    or earlier["previous_sha256"] == entry["previous_sha256"]):
            raise VectorFormatError(f"ledger[{index}]: {entry['id']!r} is already retired, or two entries replace "
                                    "the same line")
        last[entry["id"]] = entry
    for vector_id, entry in last.items():
        if entry["action"] == "restate" and seen.get(vector_id) in (None, entry["previous_sha256"]):
            raise VectorFormatError(f"ledger: {vector_id!r} is recorded as restated, but the vector is absent or is "
                                    "still the line the entry replaced")


def _validate_site(text: Any, occurrence: Any, where: str) -> None:
    if type(text) is not str or not text or text != text.strip() or encode_text(text) is not text:
        raise VectorFormatError(f"{where}: a source fragment is non-empty text without surrounding whitespace")
    if occurrence is not None and (type(occurrence) is not int or occurrence < 1):
        raise VectorFormatError(f"{where}: an occurrence is null (the only one) or a count from 1")


def _is_dependency_list(used: Any) -> bool:
    return (type(used) is list
            and all(type(entry) is list and len(entry) in (2, 3) and all(type(item) is str and item
                                                                          for item in entry[:2])
                    and (len(entry) == 2 or _is_build_facts(entry[2])) for entry in used)
            and [entry[0] for entry in used] == sorted({entry[0] for entry in used}))


def _validate_coverage(coverage: Any, *, optional: bool = False) -> None:
    _exact_keys(coverage, COVERAGE_KEYS, "coverage", optional=OPTIONAL_COVERAGE_KEYS if optional else frozenset())
    unreached = coverage["unreached"]
    if (type(coverage["statements"]) is not int or type(coverage["executed"]) is not int
            or type(unreached) is not list):
        raise VectorFormatError("coverage: statements and executed are integers, unreached a list")
    declared: list[int] = []
    for index, entry in enumerate(unreached):
        where = f"coverage.unreached[{index}]"
        _exact_keys(entry, UNREACHED_KEYS, where)
        _validate_site(entry["text"], entry["occurrence"], where)
        check_reason(entry["reason"], f"{where}.reason", categories=UNREACHED_CATEGORIES)
        lines = entry["lines"]
        if type(lines) is not list or not lines or not all(type(line) is int for line in lines):
            raise VectorFormatError(f"{where}.lines: expected the statement lines the declaration covers")
        declared += lines
    only = coverage.get("optional", [])
    if ("optional" in coverage and not only) or not (type(only) is list and all(type(line) is int for line in only)
                                                     and only == sorted(set(only))) or set(only) & set(declared):
        raise VectorFormatError("coverage.optional: expected the sorted statement lines that only vectors with "
                                "needs execute, none of them declared unreached")
    if len(set(declared)) != len(declared) or coverage["executed"] + len(declared) != coverage["statements"]:
        raise VectorFormatError("coverage: every statement line is executed or declared unreached exactly once "
                                f"({coverage['executed']} executed + {len(declared)} unreached is not "
                                f"{coverage['statements']})")


def _validate_arguments(args: Any, kwargs: Any, where: str) -> None:
    if type(args) is not list:
        raise VectorFormatError(f"{where}.args: expected a list")
    check_value(args, f"{where}.args", output=False, depth=-1)  # the list of arguments is not a value
    if (type(kwargs) is not list
            or not all(type(pair) is list and len(pair) == 2 and type(pair[0]) is str and pair[0].isidentifier()
                       for pair in kwargs)
            or len({pair[0] for pair in kwargs}) != len(kwargs)):
        raise VectorFormatError(f"{where}.kwargs: expected [[name, value], ...] in the order the arguments are "
                                "passed, each name an identifier, none twice")
    for key, item in kwargs:
        check_value(item, f"{where}.kwargs.{key}", output=False)


def check_vector_id(target: str, vector_id: Any) -> None:
    prefix = f"{target}:"
    if (type(vector_id) is not str or not vector_id.startswith(prefix)
            or SLUG.fullmatch(vector_id[len(prefix):]) is None or len(vector_id) - len(prefix) > MAX_SLUG):
        raise VectorFormatError(f"id {vector_id!r} must be '{target}:<slug>', the slug lowercase words joined "
                                f"by '-', at most {MAX_SLUG} characters")


def _validate_vector(vector: Any, where: str, covered: set[str]) -> None:
    _exact_keys(vector, VECTOR_KEYS, where, optional=OPTIONAL_VECTOR_KEYS)
    needs = vector.get("needs")
    if "needs" in vector and (type(needs) is not list or not needs or not all(type(item) is str and item
                                                                              for item in needs)
                              or needs != sorted(set(needs))):
        raise VectorFormatError(f"{where}.needs: expected the sorted names of the distributions the vector needs")
    kind, target = vector["kind"], vector["target"]
    if kind not in KINDS:
        raise VectorFormatError(f"{where}.kind: {kind!r} is not one of {sorted(KINDS)}")
    if type(target) is not str or TARGET.fullmatch(target) is None or (kind == "method") != ("." in target):
        raise VectorFormatError(f"{where}.target: {target!r} does not fit kind {kind!r}")
    try:
        check_vector_id(target, vector["id"])
    except VectorFormatError as error:
        raise VectorFormatError(f"{where}.{error}") from None
    if target not in covered:
        raise VectorFormatError(f"{where}: target {target!r} is not in surface.covered")
    _validate_arguments(vector["args"], vector["kwargs"], where)
    receiver = vector["receiver"]
    if kind == "constant" and (vector["args"] or vector["kwargs"]):
        raise VectorFormatError(f"{where}: a constant vector takes no arguments")
    if kind != "method" and receiver is not None:
        raise VectorFormatError(f"{where}.receiver: only a method vector has a receiver")
    if receiver is not None:
        _exact_keys(receiver, frozenset({"args", "kwargs"}), f"{where}.receiver")
        _validate_arguments(receiver["args"], receiver["kwargs"], f"{where}.receiver")
    expect = vector["expect"]
    outcome = "refusal" if type(expect) is dict and "refusal" in expect else "value"
    after = (OBSERVED_AFTER if receiver is not None else OBSERVED_AFTER - RECEIVER_AFTER)
    _exact_keys(expect, frozenset({outcome}), f"{where}.expect", optional=after if kind != "constant" else frozenset())
    for key in sorted(after & set(expect)):
        # A list of arguments, or of [name, value] pairs: neither wrapper is part of a value.
        check_value(expect[key], f"{where}.expect.{key}", output=True, depth=-1 if key in ("args_after", "receiver_args_after") else -2)
    changes = expect.get("receiver_changes")
    if changes is not None and (not changes or not all(type(pair) is list and len(pair) == 2 and type(pair[0]) is str
                                                       and IDENTIFIER.fullmatch(pair[0]) for pair in changes)):
        raise VectorFormatError(f"{where}.expect.receiver_changes: expected a non-empty list of [field, value]")
    guards = vector["guards"]
    if type(guards) is not list or not all(type(guard) is list and len(guard) == 2 for guard in guards):
        raise VectorFormatError(f"{where}.guards: expected a list of [fragment, occurrence]")
    backstops, beyond = vector["backstops"], vector["beyond"]
    if type(backstops) is not list or not all(type(item) is list and len(item) == 2 for item in backstops):
        raise VectorFormatError(f"{where}.backstops: expected a list of [fragment, occurrence]")
    for guard in [*guards, *backstops]:
        _validate_site(*guard, f"{where}.guards")
    if beyond is not None:
        check_reason(beyond, f"{where}.beyond", categories=("effectful",))
        if backstops:
            raise VectorFormatError(f"{where}.beyond: a backstop is shown by removing the guard, which beyond rules "
                                    "out; declare one or the other")
    setup = vector["setup"]
    if type(setup) is not list or not all(type(item) is list and len(item) == 3 for item in setup):
        raise VectorFormatError(f"{where}.setup: expected a list of [fragment, occurrence, reason]")
    for text, occurrence, reason in setup:
        _validate_site(text, occurrence, f"{where}.setup")
        check_reason(reason, f"{where}.setup")
    named = [canonical(guard) for guard in [*guards, *backstops]] + [canonical(item[:2]) for item in setup]
    if len(set(named)) != len(named):
        raise VectorFormatError(f"{where}: the same source fragment is named twice among guards, backstops and "
                                "setup")
    if outcome == "value":
        check_value(expect["value"], f"{where}.expect.value", output=True)
        if guards or setup or backstops or beyond is not None:
            raise VectorFormatError(f"{where}.guards: only a refusal vector names a guard, backstop, setup or "
                                    "beyond")
        return
    check_exception(expect["refusal"], f"{where}.expect.refusal", output=True)
    if not guards:
        raise VectorFormatError(f"{where}.guards: a refusal vector names the basis source that refuses its input")


def check_exception(record: Any, where: str, *, output: bool, depth: int = 0) -> None:
    """Validate the record of an exception: a vector's refusal, or an exception instance carried as a value.

    ``depth`` is how many containers enclose each of its arguments and attributes.
    """
    _exact_keys(record, REFUSAL_KEYS, where)
    mro = record["mro"]
    refs = [record["class"], *(mro if type(mro) is list else [])]
    refs += [item for item in (record["cause"], record["context"]) if item is not None]
    if not all(type(item) is str and CLASS_REF.fullmatch(item) for item in refs):
        raise VectorFormatError(f"{where}: class references are 'builtins.X', 'stem.X', 'stem-private.X' or "
                                "'<module>.X'")
    if type(mro) is not list or not mro or mro[0] != record["class"] or mro[-1] != "builtins.BaseException":
        raise VectorFormatError(f"{where}: mro must run from the class to builtins.BaseException")
    if type(record["args"]) is not list or type(record["suppress_context"]) is not bool:
        raise VectorFormatError(f"{where}: message is a string, args a list, suppress_context a bool")
    _check_text(record["message"], f"{where}.message")
    check_value(record["args"], f"{where}.args", output=output, depth=depth - 1)
    attributes = record["attributes"]
    if (type(attributes) is not list or not all(type(pair) is list and len(pair) == 2 and type(pair[0]) is str
                                                for pair in attributes)
            or [pair[0] for pair in attributes] != sorted({pair[0] for pair in attributes})):
        raise VectorFormatError(f"{where}.attributes: expected [[name, value], ...] sorted by name")
    for name, item in attributes:
        check_value(item, f"{where}.attributes.{name}", output=output, depth=depth)
    check_value(record["notes"], f"{where}.notes", output=output, depth=depth)


def exception_records(tree: Any) -> Iterator[dict]:
    """Every exception record inside an encoded outcome: its refusal, and exception instances it carries."""
    pending = [tree]
    while pending:  # a loop, so that the depth of a value is never the depth of this walk
        item = pending.pop()
        if type(item) is list:
            pending.extend(reversed(item))
        elif type(item) is dict:
            for key, inner in item.items():
                if key in ("refusal", "$exception") and type(inner) is dict:
                    yield inner
            pending.extend(reversed(item.values()))


def vector_sha256(vector: dict) -> str:
    return hashlib.sha256(canonical(vector).encode("ascii")).hexdigest()


def module_for(stem: str) -> str:
    """A stem's family module. The family is the first word of the stem's name."""
    return f"tests/test_core_conformance_{stem.lstrip('_').split('_')[0]}.py"


# --------------------------------------------------------------------------- history

def section_lines(raw: bytes, key: str) -> list[str]:
    """The lines of a one-item-per-line list, read by layout alone so any content works."""
    try:
        lines = raw.decode("ascii").split("\n")
        start = lines.index(f'"{key}": [')
        end = next(index for index in range(start + 1, len(lines)) if lines[index] in ("]", "],"))
    except (ValueError, StopIteration):
        raise VectorFormatError(f"no {key} section in the vector file layout") from None
    return [line.removesuffix(",") for line in lines[start + 1:end]]


def vector_lines(raw: bytes) -> dict[str, str]:
    """Every stored vector line by id."""
    return {json.loads(line)["id"]: line for line in section_lines(raw, "vectors")}


def ledger_of(raw: bytes) -> list[dict]:
    return [json.loads(line) for line in section_lines(raw, "ledger")]


def line_sha256(line: str) -> str:
    return hashlib.sha256(line.encode("ascii")).hexdigest()


def _history_of(raw: bytes | None) -> tuple[dict[str, str], list[dict]]:
    return (vector_lines(raw), ledger_of(raw)) if raw is not None else ({}, [])


def history_problems(base: bytes | None, work: bytes, where: str = "the default branch") -> list[str]:
    """What keeps ``work`` from being ``base`` plus new vectors and ledger-recorded replacements.

    ``base`` is ``None`` for a file that is not on the default branch yet: all of it is new.
    """
    if base is None:
        return ([f"the ledger has entries, but the file is not on {where}; an entry records the replacement of a "
                 "vector that is"] if ledger_of(work) else [])
    return _history_problems(*_history_of(base), *_history_of(work), where)


def history_report(baseline: Baseline, work: bytes) -> tuple[list[str], list[str]]:
    """The problems of ``work`` against the default branch tip, and the vector ids that tip moved on.

    A vector this branch left exactly as it was when the branch was cut, and that the
    default branch has since added, restated or retired, is read as the tip has it:
    that is what merging the default branch gives. Such ids are returned, not reported
    as problems. Everything else is held to the tip.
    """
    if baseline.tip is None or baseline.cut == baseline.tip:
        return history_problems(baseline.tip, work, baseline.where), []
    (tip_lines, tip_ledger), (cut_lines, cut_ledger) = _history_of(baseline.tip), _history_of(baseline.cut)
    lines, ledger = _history_of(work)
    behind = sorted(vector_id for vector_id in tip_lines.keys() | cut_lines.keys()
                    if lines.get(vector_id) == cut_lines.get(vector_id) != tip_lines.get(vector_id))
    for vector_id in behind:
        lines.pop(vector_id, None)
        if vector_id in tip_lines:
            lines[vector_id] = tip_lines[vector_id]
    spelled = [[canonical(entry) for entry in entries] for entries in (cut_ledger, tip_ledger, ledger)]
    if spelled[1][:len(cut_ledger)] == spelled[0] == spelled[2][:len(cut_ledger)]:
        ledger = tip_ledger + ledger[len(cut_ledger):]
    return _history_problems(tip_lines, tip_ledger, lines, ledger, baseline.where), behind


def behind_note(behind: list[str], where: str) -> str:
    """What to do about vectors the default branch changed after this branch was cut."""
    return (f"{where} has added or changed {len(behind)} vector(s) of this file since this branch was cut (first: "
            f"{behind[0]}). Merge the default branch into this one; until then they are read as it has them")


def _history_problems(base_lines: dict[str, str], base_ledger: list[dict], work_lines: dict[str, str],
                      work_ledger: list[dict], where: str) -> list[str]:
    problems = []
    if [canonical(entry) for entry in work_ledger[:len(base_ledger)]] != [canonical(entry) for entry in base_ledger]:
        problems.append(f"the ledger entries on {where} are not all here, first and unchanged; they are permanent")
    new: dict[str, dict] = {}
    for entry in work_ledger[len(base_ledger):]:
        vector_id = entry["id"]
        if vector_id in new:
            problems.append(f"{vector_id}: more than one new ledger entry")
        elif vector_id not in base_lines:
            problems.append(f"ledger entry for {vector_id}: there is no such vector on {where}")
        elif entry["previous_sha256"] != line_sha256(base_lines[vector_id]):
            problems.append(f"ledger entry for {vector_id}: previous_sha256 is not the sha256 of its line on {where}")
        new[vector_id] = entry
    for vector_id, text in base_lines.items():
        current, entry = work_lines.get(vector_id), new.get(vector_id)
        if entry is None and current is None:
            problems.append(f"{vector_id}: is on {where} and missing here; vectors there are frozen")
        elif entry is None and current != text:
            problems.append(f"{vector_id}: differs from its line on {where}; vectors there are frozen")
        elif entry is not None and entry["action"] == "retire" and current is not None:
            problems.append(f"{vector_id}: retired in the ledger but still present")
        elif entry is not None and entry["action"] == "restate" and current in (None, text):
            problems.append(f"{vector_id}: restated in the ledger but {'absent' if current is None else 'unchanged'}")
    return problems


# --------------------------------------------------------------------------- surface

def _public_statements(body: list[ast.stmt]) -> Iterator[ast.stmt]:
    """Top-level statements, looking through module-level ``if``/``try``/``with`` blocks."""
    for node in body:
        if isinstance(node, (ast.If, ast.Try, ast.TryStar)):
            for block in (node.body, node.orelse, getattr(node, "finalbody", []),
                          *[handler.body for handler in getattr(node, "handlers", [])]):
                yield from _public_statements(block)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            yield from _public_statements(node.body)
        else:
            yield node


def _assigned_names(target: ast.expr) -> Iterator[str]:
    if isinstance(target, ast.Name):
        yield target.id
    elif isinstance(target, (ast.Tuple, ast.List)):
        for item in target.elts:
            yield from _assigned_names(item)


def defined_names(source: str) -> dict[str, str]:
    """Every name a stem *defines* itself, private ones included, mapped to function, class, method or constant.

    Defined means: by a ``def``, a ``class`` or an assignment at module level, or a
    ``def`` in the body of such a class. A name the stem only imports is not defined.
    """
    surface: dict[str, str] = {}
    for node in _public_statements(ast.parse(source).body):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            surface[node.name] = "function"
        elif isinstance(node, ast.ClassDef):
            surface[node.name] = "class"
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    surface[f"{node.name}.{item.name}"] = "method"
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                surface.update((name, "constant") for name in _assigned_names(target))
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            surface.update((name, "constant") for name in _assigned_names(node.target))
    return surface


def public_surface(source: str) -> dict[str, str]:
    """Every public name a stem *defines*, mapped to function, class, method or constant.

    Public means: defined by the stem itself at module level (not imported), and not
    starting with an underscore. Methods are the public functions in a public class body.
    These are the names that must be covered or excluded; a private name the stem
    defines may be a vector's target all the same, and is under no such obligation.
    """
    return {name: kind for name, kind in defined_names(source).items()
            if not any(part.startswith("_") for part in name.split("."))}


def runtime_kind(module: ModuleType, name: str) -> str | None:
    """How ``module`` provides ``name`` right now, however it got there (defined, imported, ``__getattr__``)."""
    missing = object()
    if "." in name:
        class_name, member = name.split(".")
        cls = getattr(module, class_name, missing)
        if not isinstance(cls, type) or inspect.getattr_static(cls, member, missing) is missing:
            return None
        return "method"
    value = getattr(module, name, missing)
    if value is missing or isinstance(value, ModuleType):
        return None
    if isinstance(value, type):
        return "class"
    # A typing alias can be called, but it is a value: ``Kind = Literal["a", "b"]`` is a constant.
    return "function" if callable(value) and typing.get_origin(value) is None else "constant"


#: The vector kind each surface kind is exercised by.
KIND_FOR_SURFACE = {"function": "call", "class": "call", "method": "method", "constant": "constant"}


def surface_problems(document: dict, source: str | None, module: ModuleType) -> list[str]:
    """Everything that keeps the function list from matching the stem and its vectors.

    Listed names are checked against what the loaded stem provides, so a name a
    refactored stem imports or re-exports still counts. Unlisted public *definitions*
    are found in the source; without source that half cannot run, and the caller says so.
    """
    surface = document["surface"]
    covered, excluded, refusal_only = set(surface["covered"]), surface["excluded"], surface["refusal_only"]
    kinds: dict[str, set[str]] = {}
    values: set[str] = set()
    for vector in document["vectors"]:
        kinds.setdefault(vector["target"], set()).add(vector["kind"])
        if "value" in vector["expect"]:
            values.add(vector["target"])
    problems = [] if source is None else unlisted_names(covered | set(excluded), source)
    provided = {name: runtime_kind(module, name) for name in sorted(covered | set(excluded))}
    problems += [f"listed {name} is not provided by the stem" for name, kind in provided.items() if kind is None]
    problems += [f"covered {name} has zero vectors" for name in sorted(covered) if name not in kinds]
    problems += [f"{name} is a {provided[name]} but has {sorted(found)} vectors"
                 for name, found in sorted(kinds.items())
                 if provided.get(name) and found != {KIND_FOR_SURFACE[provided[name]]}]
    problems += [f"covered {name} has no value vector; add one or declare it refusal-only with a reason"
                 for name in sorted(covered) if name in kinds and name not in values and name not in refusal_only]
    raised = {ref for vector in document["vectors"] for record in exception_records(vector["expect"])
              for ref in record["mro"]}
    for name, reason in excluded.items():
        category, _, text = reason.partition(": ")
        if category == "covered-through" and not any(re.search(rf"\b{re.escape(item)}\b", text) for item in covered):
            problems.append(f"excluded {name}: 'covered-through' must name a covered target")
        if category == "defined-in" and provided.get(name) is not None:
            owner, value = text.split(" ")[0], getattr(module, name, None)
            found = defining_stem(value, module) if provided[name] != "constant" else (
                owner if passed_on_from(value, name, owner, module, source) else None)
            if found != owner or owner == document["stem"]:
                problems.append(f"excluded {name}: 'defined-in: {owner}' is for a function, class or constant that "
                                f"the sibling script {owner}.py defines and this stem only passes on; this one is "
                                + (f"defined in {found}.py" if found else
                                   f"not the object {owner}.py holds under that name, or the stem computes it"
                                   if provided[name] == "constant" else "not a function or class of a sibling"))
        if category == "platform-dependent" and provided.get(name) not in (None, "constant"):
            problems.append(f"excluded {name}: 'platform-dependent' is for a constant whose value follows the "
                            f"interpreter build or the platform; this is a {provided[name]}")
        if category == "exception-class" and provided.get(name) is not None:
            cls = getattr(module, name)
            if not (isinstance(cls, type) and issubclass(cls, BaseException)):
                problems.append(f"excluded {name}: 'exception-class' is for exception classes")
            elif f"stem.{name}" not in raised:
                problems.append(f"excluded {name}: no refusal vector raises it or a subclass, so nothing records "
                                "its attributes; add a refusal vector that raises it")
    return problems


def defining_stem(value: Any, module: ModuleType) -> str | None:
    """The sibling script that defines a function or class the stem exposes, or ``None``.

    A class is defined by the module namespace named by its ``__module__`` that holds it under
    its own name. Its methods may come from elsewhere: a dataclass has methods built from
    strings and from ``dataclasses`` itself, so they decide only when no namespace does.
    """
    here = Path(module.__file__).resolve().parent
    if isinstance(value, type):
        homes = [Path(holder["__file__"]) for holder in gc.get_referrers(value)
                 if type(holder) is dict and holder.get("__name__") == value.__module__
                 and holder.get(value.__name__) is value and type(holder.get("__file__")) is str]
        if homes:
            return homes[0].stem if homes[0].resolve().parent == here else None
    functions = [value] if not isinstance(value, type) else [item for item in vars(value).values() if callable(item)]
    files = [Path(code.co_filename) for code in (getattr(item, "__code__", None) for item in functions)
             if code is not None and code.co_filename.endswith(".py")]
    return files[0].stem if files and files[0].resolve().parent == here else None


#: The expressions that hand a value on without computing one.
LOOKUPS = (ast.Name, ast.Attribute, ast.Subscript)


def passed_on_from(value: Any, name: str, owner: str, module: ModuleType, source: str | None) -> bool:
    """Is the constant ``module`` has as ``name`` the very object the sibling ``owner`` holds under that name?

    Identity is all a constant offers: it carries no file name the way code does. The
    sibling is found among the module namespaces that hold the object. Two scripts
    that each write ``LIMIT = 3`` share that integer as well, so with the source at
    hand the stem must also not compute the value: it imports the name, or assigns it
    from a bare name, an attribute or a subscript (``KEYS = _owner.KEYS``).
    """
    path = Path(module.__file__).resolve().with_name(f"{owner}.py")
    held = any(type(holder) is dict and holder.get(name) is value and type(holder.get("__file__")) is str
               and Path(holder["__file__"]).resolve() == path for holder in gc.get_referrers(value))
    if not held or source is None:
        return held
    for node in _public_statements(ast.parse(source).body):
        targets = (node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign)
                   and node.value is not None else [])
        if any(name in _assigned_names(target) for target in targets) and not isinstance(node.value,
                                                                                         LOOKUPS):
            return False
    return True


def unlisted_names(listed: set[str], source: str) -> list[str]:
    """The public names ``source`` defines that are neither covered nor excluded, each as a problem."""
    return [f"public {name} is neither covered by a vector nor excluded with a reason"
            for name in sorted(public_surface(source)) if name not in listed]


# --------------------------------------------------------------------------- environment

#: What an installed distribution can differ in besides its version, where outcomes pass through it:
#: normalized distribution name -> a function that reads those facts from the running interpreter.
BUILD_FACTS: dict[str, Callable[[], dict]] = {
    # Whether the C parser and emitter are there. A script that prefers them parses with other code without them.
    "pyyaml": lambda: {"with_libyaml": bool(__import__("yaml").__with_libyaml__)},
}


def _is_build_facts(value: Any) -> bool:
    return (type(value) is dict and bool(value)
            and all(type(key) is str and key and (item is None or type(item) in (bool, int, str))
                    for key, item in value.items()))


def build_facts(distribution: str) -> dict:
    """The facts recorded for ``distribution`` as it is installed here; empty when none are known to matter."""
    probe = BUILD_FACTS.get(re.sub(r"[-_.]+", "-", distribution).lower())
    return probe() if probe is not None else {}


def dependency_entry(distribution: str) -> list:
    """A ``capture.dependencies`` entry for ``distribution`` as it is installed here."""
    facts = build_facts(distribution)
    return [distribution, importlib.metadata.version(distribution), *([facts] if facts else [])]


def vector_needs(vector: dict) -> tuple[str, ...]:
    """The distributions a vector cannot run without, besides those every vector of its file has."""
    return tuple(vector.get("needs", ()))


def installed(distribution: str) -> bool:
    try:
        importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        return False
    return True


def missing_needs(needs: Any) -> list[str]:
    """Which of these distributions are not installed here. ``needs`` is a vector, or the names themselves."""
    return [name for name in (vector_needs(needs) if type(needs) is dict else needs) if not installed(name)]


def runnable(vector: dict) -> bool:
    """Can this vector be run here: is every distribution it needs installed?"""
    return not missing_needs(vector)


def environment_differences(capture: dict) -> tuple[list[str], list[str]]:
    """How this interpreter differs from the one a file was captured under.

    The first list is what makes the vectors meaningless here (another Python version
    line, a distribution that is not installed); the second what may or may not show in
    an outcome (another version or build of a distribution).
    """
    fatal, other = [], []
    if capture["python"].split(".")[:2] != [str(part) for part in sys.version_info[:2]]:
        fatal.append(f"captured under Python {capture['python']}, running {sys.version.split()[0]}; vectors are "
                     "only checked under the Python version line that produced them")
    for name, version, *recorded in capture["dependencies"]:
        try:
            running = dependency_entry(name)
        except importlib.metadata.PackageNotFoundError:
            fatal.append(f"captured with {name} {version}, which is not installed here")
            continue
        if running[1] != version:
            other.append(f"captured with {name} {version}, running {running[1]}")
        # A file from before build facts were recorded says nothing about them; verifying it says so.
        if recorded and recorded != running[2:]:
            other.append(f"captured with a {name} build where {recorded[0]}, running one where "
                         f"{running[2] if running[2:] else 'nothing is known'}")
    # A distribution only some vectors need is no reason to distrust the others where it is not installed:
    # those vectors are left out (``runnable``). Where it is installed, its version is compared like any other.
    for name, version, *recorded in capture.get("optional", []):
        if not installed(name):
            continue
        running = dependency_entry(name)
        if running[1] != version:
            other.append(f"captured with {name} {version}, running {running[1]}")
        if recorded and recorded != running[2:]:
            other.append(f"captured with a {name} build where {recorded[0]}, running one where "
                         f"{running[2] if running[2:] else 'nothing is known'}")
    return fatal, other


# --------------------------------------------------------------------------- runner

def class_ref(cls: type, module: ModuleType) -> str:
    """A class's identity as a refusal records it, stable across trees and module moves."""
    if getattr(builtins, cls.__name__, None) is cls:
        return f"builtins.{cls.__name__}"
    if getattr(module, cls.__name__, None) is cls:
        return f"stem.{cls.__name__}"
    if cls.__module__ == module.__name__:
        return f"stem-private.{cls.__qualname__}"
    alias = MODULE_ALIASES.get(f"{cls.__module__}.{cls.__qualname__}", MODULE_ALIASES.get(cls.__module__, cls.__module__))
    return f"{alias}.{cls.__qualname__}"


def type_ref(cls: type, module: ModuleType) -> Any:
    """A class as a value: its reference, and for a class the stem provides the references of its bases as well.

    ``stem.X`` names whatever the stem has as ``X``: a class it defines, one a sibling
    defines, or ``decimal.X`` imported under that name. That keeps the record through
    a move, and it is why the name alone does not say which class it is. The bases
    do, as the ``mro`` of a refusal does: ``[reference, base, ..., ]`` without
    ``object``. Any other reference names one class and stands alone.
    """
    ref = class_ref(cls, module)
    if not ref.startswith(STEM_REFS):
        return ref
    return [class_ref(base, module) for base in cls.__mro__ if base is not object]


def _encode_part(what: str, value: Any, module: ModuleType, depth: int) -> Any:
    try:
        return encode(value, module, depth)
    except Unencodable as error:
        raise Unencodable(f"{what}: {error}") from None


def describe_refusal(error: BaseException, module: ModuleType, depth: int = 0) -> dict:
    """The record of an exception. ``depth`` is how many containers enclose its arguments and attributes."""
    cls = type(error)
    ref = class_ref(cls, module)
    # ``add_note`` keeps its list in the instance dictionary, beside the attributes.
    attributes = {name: item for name, item in vars(error).items() if name != "__notes__"}
    for base in cls.__mro__:
        slots = vars(base).get("__slots__", ())
        for name in (slots,) if type(slots) is str else slots:
            if name not in ("__dict__", "__weakref__") and hasattr(error, name):
                attributes[name] = getattr(error, name)
    notes = vars(error).get("__notes__")
    return {"class": ref, "mro": [class_ref(base, module) for base in cls.__mro__ if base is not object],
            "args": [_encode_part(f"exception argument {index}", item, module, depth)
                     for index, item in enumerate(error.args)],
            "message": encode_text(str(error)),
            "attributes": [[_plain_name(name), _encode_part(f"exception attribute {name!r}", attributes[name],
                                                            module, depth)] for name in sorted(attributes)],
            "notes": None if notes is None else _encode_part("exception notes", notes, module, depth),
            "cause": None if error.__cause__ is None else class_ref(type(error.__cause__), module),
            "context": None if error.__context__ is None else class_ref(type(error.__context__), module),
            "suppress_context": error.__suppress_context__}


def _plain_name(name: str) -> str:
    if encode_text(name) is not name:
        raise Unencodable(f"exception attribute name {name!r}: a name is stored as plain text, which cannot keep a "
                          "high surrogate apart from the low surrogate after it")
    return name


def fresh_context() -> decimal.Context:
    """Spelled out in full so a changed ``decimal.DefaultContext`` cannot leak in."""
    return decimal.Context(prec=28, rounding=decimal.ROUND_HALF_EVEN, Emin=-999999, Emax=999999, capitals=1,
                           clamp=0, flags=[], traps=[decimal.InvalidOperation, decimal.DivisionByZero,
                                                     decimal.Overflow])


#: The warnings filters every vector runs under, first match first: those of an interpreter
#: started without ``-W``, ``PYTHONWARNINGS`` or a development mode, spelled out.
WARNING_FILTERS = (("default", DeprecationWarning, "__main__"), ("ignore", DeprecationWarning, ""),
                   ("ignore", PendingDeprecationWarning, ""), ("ignore", ImportWarning, ""),
                   ("ignore", ResourceWarning, ""))


#: The distribution every time zone a vector looks up is read from.
ZONE_DATA = "tzdata"


class _ZoneDataAsked:
    """On ``sys.meta_path`` where ``ZONE_DATA`` is not installed: notes that a vector went looking for it."""

    def __init__(self) -> None:
        self.asked = False

    def find_spec(self, name: str, path: Any = None, target: Any = None) -> None:
        self.asked = self.asked or name.partition(".")[0] == ZONE_DATA
        return None


def zone_data_installed() -> bool:
    try:
        return importlib.util.find_spec(ZONE_DATA) is not None
    except (ImportError, ValueError):
        return False


@contextlib.contextmanager
def pinned_zones() -> Iterator[None]:
    """Let ``zoneinfo`` read time zones from the installed ``tzdata`` distribution and from nowhere else.

    With an empty search path ``zoneinfo`` never opens the system's zone database,
    whose content and location differ from machine to machine, and falls back on
    ``tzdata``. Its cache of zones is emptied first, so that a zone an earlier
    lookup in this process made -- from whatever source -- is not handed out and
    every vector reads what it looks up; and emptied again afterwards, so that the
    process does not go on with zones made under the empty path. The search path the
    process had is put back, also when the stem changed it.

    Without ``tzdata`` every lookup would fail as if the zone did not exist. A vector
    that goes looking for it then is refused with ``ZoneDataMissing`` instead.

    Zones are the same object only between two clearings: one the stem made when it
    was loaded is not the object a lookup of the same key gives inside a vector.
    """
    watch = None if zone_data_installed() else _ZoneDataAsked()
    path = zoneinfo.TZPATH
    zoneinfo.reset_tzpath(to=())
    zoneinfo.ZoneInfo.clear_cache()
    if watch is not None:
        sys.meta_path.insert(0, watch)
    try:
        yield
    finally:
        if watch is not None:
            sys.meta_path.remove(watch)
        zoneinfo.reset_tzpath(to=path)
        zoneinfo.ZoneInfo.clear_cache()
    if watch is not None and watch.asked:
        raise ZoneDataMissing(f"the vector looks up a time zone, and the {ZONE_DATA} distribution is not installed "
                              f"here. Vectors read time zones from {ZONE_DATA} alone and never from the system's "
                              f"zone database, so without it there is no outcome to record or compare; install "
                              f"{ZONE_DATA}")


#: The top-level names of the distributions' packages that vectors with ``needs`` imported in this process; the
#: capture tool reads it, because ``fresh_distributions`` takes those modules out of ``sys.modules`` again.
IMPORTED_BY_NEEDS: set[str] = set()
#: For each vector id, the top-level names its call imported from the distributions it needs.
IMPORTED_BY_VECTOR: dict[str, set[str]] = {}


def unused_needs(vector: dict) -> list[str]:
    """The distributions a vector declares that its last run in this process did not import anything from."""
    imported = IMPORTED_BY_VECTOR.get(vector["id"], set())
    return [name for name in vector_needs(vector) if not distribution_packages(name) & imported]


def distribution_packages(distribution: str) -> set[str]:
    """The top-level names a distribution installs: its packages and modules, as its metadata lists its files."""
    found = importlib.metadata.distribution(distribution)
    return {item.parts[0].removesuffix(".py") for item in found.files or ()
            if item.parts[0] != "__pycache__" and not item.parts[0].endswith((".dist-info", ".data", ".egg-info"))}


@contextlib.contextmanager
def fresh_distributions(needs: tuple[str, ...], imported: set[str] | None = None) -> Iterator[None]:
    """Run a vector that needs distributions with their modules not imported yet, and put them back afterwards.

    A distribution's code may keep state in its modules, or in what a script of the
    stem attaches to them, and what a vector sees must not depend on which test ran
    before it. So whatever the process has imported from these distributions is set
    aside, the vector imports what it uses afresh, and the modules the process had are
    restored exactly: no other test sees a module it did not already have.
    """
    names = set().union(*map(distribution_packages, needs)) if needs else set()
    held = {key: item for key, item in sys.modules.items() if key.split(".")[0] in names}
    for key in held:
        del sys.modules[key]
    try:
        yield
    finally:
        used = {key.split(".")[0] for key in sys.modules if key.split(".")[0] in names}
        IMPORTED_BY_NEEDS.update(used)
        if imported is not None:
            imported.update(used)
        for key in [key for key in sys.modules if key.split(".")[0] in names]:
            del sys.modules[key]
        sys.modules.update(held)


@contextlib.contextmanager
def pinned_environment(needs: tuple[str, ...] = (), imported: set[str] | None = None) -> Iterator[None]:
    """Run a vector under ``PINNED``, a fresh decimal context, ``WARNING_FILTERS`` and ``pinned_zones``.

    A vector with ``needs`` also runs under ``fresh_distributions``.

    The integer-to-text digit limit can come from ``PYTHONINTMAXSTRDIGITS``, the
    recursion limit from whoever started the process, and the warnings filters from
    ``-W``, ``PYTHONWARNINGS`` or a test runner, which can turn a warning the stem
    gives into an exception; none of them may decide an outcome. Nor may the zone
    database of the machine. How deep the stack already is when the stem is called
    is settled by ``run_vector``. What the process had is put back afterwards.
    """
    digits, depth = sys.get_int_max_str_digits(), sys.getrecursionlimit()
    sys.set_int_max_str_digits(PINNED["int_max_str_digits"])
    sys.setrecursionlimit(PINNED["recursion_limit"])
    try:
        with decimal.localcontext(fresh_context()), warnings.catch_warnings(), pinned_zones(), fresh_distributions(needs, imported):
            warnings.resetwarnings()
            for action, category, where in WARNING_FILTERS:
                warnings.filterwarnings(action, category=category, module=where, append=True)
            yield
    finally:
        sys.setrecursionlimit(depth)
        sys.set_int_max_str_digits(digits)


def _arguments(spec: dict, module: ModuleType) -> tuple[list, dict]:
    return ([decode(item, module) for item in spec["args"]],
            {key: decode(item, module) for key, item in spec["kwargs"]})


def stem_lines(error: BaseException | None, module: ModuleType, *, chained: bool) -> list[int]:
    """The lines of the stem's own file on the exception's traceback.

    With ``chained``, also on the tracebacks of the exceptions it replaced or was raised
    from: the lookup that failed inside a ``try`` whose handler raised this one.
    """
    stem_file, lines, seen = str(Path(module.__file__).resolve()), [], set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        frame = error.__traceback__
        while frame is not None:
            if str(Path(frame.tb_frame.f_code.co_filename).resolve()) == stem_file:
                lines.append(frame.tb_lineno)
            frame = frame.tb_next
        error = (error.__cause__ or error.__context__) if chained else None
    return lines


def on_fresh_stack(work: Callable[..., Any], *args: Any) -> Any:
    """Run ``work(*args)`` on a new thread and hand back what it returns, or raise what it raises.

    The thread starts with an empty Python stack, an empty ``contextvars`` context and a
    C stack of ``STACK_BYTES``. What ``work`` meets therefore does not depend on how
    deep its caller is (pytest, the capture tool and a bare interpreter differ by
    dozens of frames), nor on what an earlier call left in a context variable. It is
    started through ``_thread``: ``threading.Thread`` would put frames of its own below.
    """
    outcome: list[tuple[bool, Any]] = []
    done = _thread.allocate_lock()
    done.acquire()

    def body() -> None:
        try:
            outcome.append((True, work(*args)))
        except BaseException as error:  # handed to the caller, whatever it is
            outcome.append((False, error))
        finally:
            done.release()

    previous = threading.stack_size(STACK_BYTES)
    try:
        _thread.start_new_thread(body, ())
    finally:
        threading.stack_size(previous)
    done.acquire()
    passed, result = outcome[0]
    if passed:
        return result
    raise result


def run_vector(module: ModuleType, vector: dict, trace: dict | None = None) -> dict:
    """Execute one vector against ``module`` and return the outcome in stored form.

    Every vector runs on a thread of its own (``on_fresh_stack``): the stem is always
    called with the same three harness frames below it, so where a recursion limit is
    met depends on the stem and its input alone.

    ``trace``, when given, receives for a refusal ``entered_stem`` (whether its traceback
    passed through the stem's source file), ``lines`` (the stem lines on its traceback
    and on those of the exceptions it replaced) and ``error`` (the exception itself).
    """
    return on_fresh_stack(_run_vector, module, vector, trace)


#: Classes that are no dataclass and may be a vector's receiver all the same, as (stem, class). What a call changes
#: in such a receiver is not recorded: only its result is frozen.
UNRECORDED_RECEIVERS = frozenset({("_core_numbers", "NumberIndex")})


def _run_vector(module: ModuleType, vector: dict, trace: dict | None) -> dict:
    imported = IMPORTED_BY_VECTOR.setdefault(vector["id"], set()) if vector_needs(vector) else None
    with pinned_environment(vector_needs(vector), imported):
        if vector["kind"] == "constant":
            return {"value": encode(getattr(module, vector["target"]), module)}
        _RUN.stubs = stubs = []
        args, kwargs = _arguments(vector, module)
        receiver = None
        recorded = False  # whether what the call changes in the receiver is part of the outcome
        made: dict = {}
        call: Callable[[], Any]
        if vector["kind"] == "call":
            function = getattr(module, vector["target"])
            call = lambda: function(*args, **kwargs)  # noqa: E731
        else:
            class_name, member = vector["target"].split(".")
            cls = getattr(module, class_name)
            if vector["receiver"] is not None:
                recorded = dataclasses.is_dataclass(cls)
                if not recorded and (Path(module.__file__).stem, class_name) not in UNRECORDED_RECEIVERS:
                    raise VectorFormatError(f"{vector['id']}: receiver class {class_name} is not a dataclass, so its "
                                            "state cannot be recorded; call on the class or exclude the method")
                receiver_args, receiver_kwargs = _arguments(vector["receiver"], module)
                try:
                    receiver = cls(*receiver_args, **receiver_kwargs)
                except _StubMiss as miss:
                    raise StubRefused(f"{vector['id']}: a stub {miss}, while the receiver was made") from None
                # What making the receiver did to its arguments, a call to a stub among them included, is part
                # of the outcome. It is read here, before the call: what the call changes shows in the fields.
                after = [encode(item, module) for item in receiver_args]
                if canonical(after) != canonical(vector["receiver"]["args"]):
                    made["receiver_args_after"] = after
                after = [[key, encode(item, module)] for key, item in receiver_kwargs.items()]
                if canonical(after) != canonical(vector["receiver"]["kwargs"]):
                    made["receiver_kwargs_after"] = after
            owner = cls if receiver is None else receiver
            if isinstance(inspect.getattr_static(cls, member), property):
                if args or kwargs:
                    raise VectorFormatError(f"{vector['id']}: a property takes no arguments")
                call = lambda: getattr(owner, member)  # noqa: E731
            else:
                bound = getattr(owner, member)
                call = lambda: bound(*args, **kwargs)  # noqa: E731
        before = encode(receiver, module)["$object"][1] if recorded else None
        outcome: dict = {}
        try:
            result = call()
        except _StubMiss:
            pass
        except (Exception, SystemExit) as error:
            outcome = {"refusal": describe_refusal(error, module)}
            if trace is not None:
                trace["entered_stem"] = bool(stem_lines(error, module, chained=False))
                trace["lines"] = stem_lines(error, module, chained=True)
                trace["error"] = error
        else:
            outcome = {"value": encode(result, module)}
        # Whatever the stem made of it: a stub that could not answer leaves the vector without an outcome.
        unanswered = [what for stub in stubs for what in stub.failures]
        if unanswered:
            raise StubRefused(f"{vector['id']}: a stub {unanswered[0]}")
        if before is not None:
            # Only the dataclass fields the call changed, in declaration order.
            changed = [[name, item] for (name, item), (_, old) in zip(encode(receiver, module)["$object"][1], before,
                                                                       strict=True)
                       if canonical(item) != canonical(old)]
            if changed:
                outcome["receiver_changes"] = changed
        args_after = [encode(item, module) for item in args]
        if canonical(args_after) != canonical(vector["args"]):
            outcome["args_after"] = args_after
        kwargs_after = [[key, encode(item, module)] for key, item in kwargs.items()]
        if canonical(kwargs_after) != canonical(vector["kwargs"]):
            outcome["kwargs_after"] = kwargs_after
        return {**outcome, **made}


def _show(tree: Any, limit: int = 160) -> str:
    text = canonical(tree)
    return text if len(text) <= limit else f"{text[:limit]}... ({len(text)} characters)"


def differences(expected: Any, observed: Any, path: str = "expect", limit: int = 8) -> list[str]:
    """Where two encoded trees differ, as readable paths -- never a line to paste back."""
    found: list[str] = []

    def walk(left: Any, right: Any, where: str) -> None:
        if len(found) >= limit or canonical(left) == canonical(right):
            return
        if type(left) is dict and type(right) is dict:
            for key in sorted(set(left) | set(right)):
                if key not in right:
                    found.append(f"{where}.{key}: expected {_show(left[key])}, observed nothing")
                elif key not in left:
                    found.append(f"{where}.{key}: expected nothing, observed {_show(right[key])}")
                else:
                    walk(left[key], right[key], f"{where}.{key}")
            return
        if type(left) is list and type(right) is list:
            if len(left) != len(right):
                found.append(f"{where}: expected {len(left)} items, observed {len(right)}")
            for index, (one, other) in enumerate(zip(left, right, strict=False)):
                walk(one, other, f"{where}[{index}]")
            return
        if type(left) is str and type(right) is str:
            at = next((index for index, pair in enumerate(zip(left, right, strict=False)) if pair[0] != pair[1]),
                      min(len(left), len(right)))
            found.append(f"{where}: strings differ at character {at} of {len(left)}/{len(right)}: expected "
                         f"{left[max(0, at - 30):at + 30]!r}, observed {right[max(0, at - 30):at + 30]!r}")
            return
        found.append(f"{where}: expected {_show(left)}, observed {_show(right)}")

    walk(expected, observed, path)
    return found


#: Refusals that say how much stack or memory the interpreter had, not what the stem does with its input.
RESOURCE_ERRORS = ("builtins.RecursionError", "builtins.MemoryError")
STACK_WORDING = re.compile(r"Stack overflow \(used \d+ kB\)")


def resource_problem(outcome: dict) -> str | None:
    """Why ``outcome`` cannot be frozen, when it records the interpreter running out of stack or memory."""
    refusal = outcome.get("refusal")
    found = next((ref for ref in (refusal["mro"] if refusal else []) if ref in RESOURCE_ERRORS), None)
    if found is None and STACK_WORDING.search(canonical(outcome)) is None:
        return None
    return ((f"the stem lets {found.removeprefix('builtins.')} out" if found
             else "the outcome quotes how much stack the interpreter had used")
            + ": that follows the interpreter's stack and memory and the stem's own call depth, which a refactoring "
            "may change, and not the input alone. Leave the input out, or use one the stem refuses itself; a "
            "refusal the stem raises after catching the error is recorded like any other")


def observed_differences(module: ModuleType, vector: dict) -> list[str]:
    """How running ``vector`` against ``module`` differs from what it stores."""
    try:
        return differences(vector["expect"], run_vector(module, vector))
    except Unencodable as error:
        return [f"expect: the stem now produces an outcome that cannot be recorded ({error})"]
    except StubRefused as error:
        return [f"expect: the stem now calls a stub in a way the vector does not provide for ({error})"]


# --------------------------------------------------------------------------- pytest suite

@dataclasses.dataclass
class VectorFile:
    path: Path
    document: dict | None
    error: str | None

    @property
    def stem(self) -> str:
        return self.path.name.removesuffix(".json")


def read_vector_files(directory: Path = VECTOR_DIR, module: str | None = None) -> list[VectorFile]:
    """Every vector file of ``directory``, or those of one family module: no other file is read for it."""
    files = []
    for path in sorted(directory.glob("*.json")):
        if module is not None and module_for(path.name.removesuffix(".json")) != module:
            continue
        try:
            files.append(VectorFile(path, parse_document(path.read_bytes(), name=path.name), None))
        except VectorFormatError as error:
            files.append(VectorFile(path, None, str(error)))
    return files


def cases_path(stem: str) -> Path:
    return VECTOR_DIR / f"{stem}.cases.py"


#: The one load of each tree and stem that this process runs its vectors on.
_MODULES: dict[tuple[str, str], ModuleType] = {}


def target_module(target: Any, stem: str) -> ModuleType:
    """The module the vectors of ``target`` and ``stem`` run on: loaded once, and for them alone."""
    key = (target.name, stem)
    if key not in _MODULES:
        _MODULES[key] = target.load(stem)
    return _MODULES[key]


@dataclasses.dataclass
class FileCheck:
    """The file is well formed and was captured under an interpreter like this one.

    Under another Python version line the vectors mean nothing and this test says so.
    Under another version or build of a distribution the stem imports, this test runs
    every vector itself and fails once, naming that difference, when any outcome
    differs; the file's ``test_vectors`` cases are skipped either way.
    """

    file: VectorFile
    targets: tuple = TARGETS

    def __str__(self) -> str:
        return self.file.stem

    def check(self) -> None:
        if self.file.error is not None:
            raise AssertionError(self.file.error)
        document = self.file.document
        fatal, other = environment_differences(document["capture"])
        assert not fatal, f"{self.file.path.name}: " + "; ".join(fatal + other)
        if not other:
            return
        differing = [f"{target.name}/{vector['id']}: {found[0]}"
                     for target in self.targets for vector in document["vectors"] if runnable(vector)
                     if (found := observed_differences(target_module(target, self.file.stem), vector))]
        assert not differing, (
            f"{self.file.path.name}: {'; '.join(other)}. Under this one {len(differing)} of "
            f"{sum(map(runnable, document['vectors'])) * len(self.targets)} vector runs differ, the first: "
            f"{differing[0]}. Run the "
            "tests with what the capture names; if the stem is to behave like this from now on, capture again "
            "under it and record each changed vector in the ledger")


@dataclasses.dataclass
class CasesCheck:
    """The vector file still says what its cases file declares: ids, inputs, intent."""

    file: VectorFile

    def __str__(self) -> str:
        return self.file.stem

    def check(self) -> None:
        from tests._conformance_cases import cases_problems, load_cases

        assert self.file.document is not None, self.file.error
        module = target_module(TARGETS[0], self.file.stem)
        problems = cases_problems(self.file.document, load_cases(self.file.stem), module)
        assert not problems, f"{self.file.stem}: " + "; ".join(problems)


@dataclasses.dataclass
class HistoryCheck:
    """Lines on the default branch survive unless the ledger records their replacement."""

    file: VectorFile

    def __str__(self) -> str:
        return self.file.stem

    def check(self) -> str | None:
        """Returns a reason when history is unavailable here; raises when it is broken."""
        try:
            baseline = HERE.baseline(self.file.path)
        except HistoryUnavailable as reason:
            return f"history not checked: {reason}"
        problems, behind = history_report(baseline, self.file.path.read_bytes())
        note = behind_note(behind, baseline.where) if behind else None
        assert not problems, (f"{self.file.stem} against {baseline.where}: " + "; ".join(problems)
                              + (f". Also: {note}" if note else ""))
        return f"{self.file.stem}: {note}" if note else None


@dataclasses.dataclass
class SurfaceCheck:
    target: Any
    file: VectorFile

    def __str__(self) -> str:
        return f"{self.target.name}/{self.file.stem}"

    def check(self) -> str | None:
        """Returns a reason when part of the check cannot run for this target."""
        source = self.target.source(self.file.stem)
        module = target_module(self.target, self.file.stem)
        problems = surface_problems(self.file.document, source, module)
        assert not problems, f"{self}: " + "; ".join(problems)
        return None if source is not None else f"{self}: no source, so unlisted public definitions are not checked"


@dataclasses.dataclass
class BasisCheck:
    """While a target's stem is byte-for-byte the basis: guards name it and the vectors execute it."""

    target: Any
    file: VectorFile

    def __str__(self) -> str:
        return f"{self.target.name}/{self.file.stem}"

    def check(self) -> str | None:
        from tests import _conformance_basis as basis

        source = self.target.source(self.file.stem)
        if source is None:
            return f"{self}: no source to compare with the basis"
        if hashlib.sha256(source.encode("utf-8")).hexdigest() != self.file.document["capture"]["source_sha256"]:
            return f"{self}: the stem is no longer the basis source; guards and executed lines describe the basis"
        problems = (basis.guard_site_problems(self.file.document, source)
                    + basis.coverage_problems(self.file.document, source, lambda: self.target.fresh(self.file.stem),
                                              runnable))
        assert not problems, f"{self}: " + "; ".join(problems)
        return None


@dataclasses.dataclass
class VectorCheck:
    target: Any
    stem: str
    vector: dict
    elsewhere: bool = False

    def __str__(self) -> str:
        return f"{self.target.name}/{self.stem}/{self.vector['id']}"

    def check(self) -> str | None:
        if self.elsewhere:
            return (f"{self.stem} was captured under another interpreter or build; its vectors are run and "
                    f"reported once, by test_vector_file_is_well_formed[{self.stem}]")
        found = observed_differences(target_module(self.target, self.stem), self.vector)
        assert not found, (f"{self}: the stem no longer does what the vector records\n  " + "\n  ".join(found)
                           + f"\n  guards: {_show(self.vector['guards'])}\n  The vector is the reference; the "
                           "behaviour change is in the stem.")
        return None


#: Set to a vector id (``decimal_text:plain``) to run that vector alone; see ``VectorGroup``.
ONLY_VECTOR = "CONFORMANCE_VECTOR"


@dataclasses.dataclass
class VectorGroup:
    """Every vector one stem has for one function, run against one target: one test.

    Each vector runs as it does alone -- ``VectorCheck`` is what runs it, on a thread
    of its own under the pinned settings -- and one that fails or cannot be run does
    not keep the ones after it from running. The failure lists each of them by tree,
    stem and vector id with its differences.

    With ``ONLY_VECTOR`` in the environment only the vector of that id is run, and a
    test never passes: it fails if that vector does, and is skipped otherwise, saying
    what was left out.
    """

    target: Any
    stem: str
    function: str
    vectors: list[dict]
    elsewhere: bool = False
    #: Vectors that need a distribution form a group of their own, so that where it is missing
    #: only that group is skipped and the function's other vectors still run.
    needs: tuple[str, ...] = ()

    def __str__(self) -> str:
        return f"{self.target.name}/{self.stem}/{self.function}" + (f" (needs {', '.join(self.needs)})" if self.needs else "")

    def check(self) -> str | None:
        if missing := missing_needs(self.needs):
            return (f"{self}: {len(self.vectors)} vectors are not run: {', '.join(missing)} is not installed here. They "
                    "were captured with it (see capture.optional) and run wherever the project's dependencies "
                    "are installed")
        if self.elsewhere:
            return VectorCheck(self.target, self.stem, self.vectors[0], True).check()
        only = os.environ.get(ONLY_VECTOR)
        chosen = [vector for vector in self.vectors if only in (None, "", vector["id"])]
        failed = []
        for vector in chosen:
            one = VectorCheck(self.target, self.stem, vector)
            try:
                one.check()
            except AssertionError as failure:
                failed.append(str(failure))
            except Exception as error:  # said under the vector's name, and the rest still run
                failed.append(f"{one}: the vector could not be run: {type(error).__name__}: {error}")
        assert not failed, (f"{self}: {len(failed)} of {len(chosen)} vectors failed\n\n" + "\n\n".join(failed))
        if len(chosen) != len(self.vectors):
            return (f"{self}: {ONLY_VECTOR}={only} is set, so "
                    + (f"only that vector was run (it does what it records) and {len(self.vectors) - 1} were not"
                       if chosen else f"none of its {len(self.vectors)} vectors was run"))
        return None


@dataclasses.dataclass
class Suite:
    """The vector files one family module owns: those whose stem belongs to that family."""

    module: str
    files: list[VectorFile]
    targets: tuple = TARGETS

    @classmethod
    def for_module(cls, module_file: str) -> Suite:
        module = Path(module_file).resolve().relative_to(REPO_ROOT).as_posix()
        return cls(module, read_vector_files(module=module))

    def file_checks(self) -> list[FileCheck]:
        return [FileCheck(item) for item in self.files]

    def cases_checks(self) -> list[CasesCheck]:
        return [CasesCheck(item) for item in self.files if item.document]

    def history_checks(self) -> list[HistoryCheck]:
        return [HistoryCheck(item) for item in self.files]

    def surface_checks(self) -> list[SurfaceCheck]:
        return [SurfaceCheck(target, item) for item in self.files if item.document for target in self.targets]

    def basis_checks(self) -> list[BasisCheck]:
        return [BasisCheck(target, item) for item in self.files if item.document for target in self.targets]

    def vector_checks(self) -> list[VectorGroup]:
        """One group for each target, stem and function: the vectors of a file by ``target``, in file order."""
        groups = []
        for item in self.files:
            if not item.document:
                continue
            elsewhere = any(environment_differences(item.document["capture"]))
            by_function: dict[tuple[str, tuple[str, ...]], list[dict]] = {}
            for vector in item.document["vectors"]:
                by_function.setdefault((vector["target"], vector_needs(vector)), []).append(vector)
            groups += [VectorGroup(target, item.stem, function, vectors, elsewhere, needs)
                       for target in self.targets for (function, needs), vectors in by_function.items()]
        return groups


#: Every test a family module has, by name, with the ``Suite`` method that lists its cases.
TESTS = {"test_vector_file_is_well_formed": "file_checks",
         "test_vector_file_matches_its_cases": "cases_checks",
         "test_vectors_on_the_default_branch_are_unchanged": "history_checks",
         "test_function_list_matches_stem": "surface_checks",
         "test_guards_and_executed_lines_match_the_basis": "basis_checks",
         "test_vectors": "vector_checks"}
OWNERSHIP_TEST = "test_this_module_owns_vector_files"
#: The whole body of a family module after its docstring.
FAMILY_MODULE = ("from tests import _conformance as conformance", "conformance.define_tests(__file__, globals())")


def define_tests(module_file: str, namespace: dict) -> Suite:
    """Give a family module all of its tests. It defines none itself, so it can omit none."""
    import pytest  # here, so the capture tool never loads pytest

    suite = Suite.for_module(module_file)

    def owns() -> None:
        assert suite.files, f"no vector file belongs to {suite.module}"

    def defined(name: str, checks: list) -> None:
        def test(check: Any) -> None:
            reason = check.check()
            if reason:
                pytest.skip(reason)

        test.__name__ = test.__qualname__ = name
        namespace[name] = pytest.mark.parametrize("check", checks, ids=str)(test)

    owns.__name__ = owns.__qualname__ = OWNERSHIP_TEST
    namespace[OWNERSHIP_TEST] = owns
    for name, method in TESTS.items():
        defined(name, getattr(suite, method)())
    return suite


def family_module_problems(source: str) -> list[str]:
    """What keeps a family module from being a docstring, the harness import and the one call."""
    body = ast.parse(source).body
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]
    found = tuple(ast.unparse(node) for node in body)
    return [] if found == FAMILY_MODULE else [f"its statements must be exactly {list(FAMILY_MODULE)}, found "
                                              f"{[text[:80] for text in found]}"]
