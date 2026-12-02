"""Conformance vectors: a frozen, type-exact record of what a script stem returns or refuses.

The rules a vector author follows are in ``tests/fixtures/core-conformance/README.md``.
This module reads and checks vector files; it never computes an expected value.
Expectations come from ``tests/_conformance_capture.py``, which a person runs by hand
against a named basis commit, and which refuses to run inside pytest. The cases API
that both the capture tool and the tests read lives in ``tests/_conformance_cases.py``.

Parts, in order:

* the value codec -- lossless, type-tagged JSON for every value a vector carries;
* the file format -- a strict loader that refuses unknown tags, duplicate keys,
  unknown fields, any byte outside printable ASCII and LF, and any other layout;
* history -- every vector line already on the default branch stays byte-identical
  unless the file's ledger retires or restates it;
* the function-list guard -- every public definition is covered or excluded;
* the runner -- loads a stem from each target tree the way the package loads flat
  scripts, executes one vector, and returns the observed outcome in stored form.
"""

from __future__ import annotations

import ast
import builtins
import dataclasses
import decimal
import hashlib
import inspect
import json
import re
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

from tests._script_loader import load_isolated_module

REPO_ROOT = Path(__file__).resolve().parents[1]
VECTOR_DIR = REPO_ROOT / "tests" / "fixtures" / "core-conformance"
FORMAT = "evidence-wiki-conformance-vectors"
FORMAT_VERSION = 2
#: The tree expectations are captured from. The other targets must agree with it.
SOURCE_TREE = "workspace-template/scripts"
#: The branch whose history freezes vectors, tried in order.
DEFAULT_REFS = ("origin/main", "main")


@dataclasses.dataclass(frozen=True)
class ScriptTree:
    """One shipped copy of the flat scripts directory.

    Any other kind of target (a library facade, an installed package) provides the
    same three members: ``name``, ``load(stem)`` and ``source(stem)``, which may
    return ``None`` when the target has no stem source of its own.
    """

    name: str
    directory: Path

    def load(self, stem: str) -> ModuleType:
        # The tree's own ``_workspace_module_loader`` gives the stem a private module
        # name and private copies of its siblings, then restores ``sys.modules``, so two
        # trees never share a module object, a sibling or an exception class.
        return load_isolated_module(f"conformance_{self.name}_{stem}", self.directory / f"{stem}.py")

    def source(self, stem: str) -> str | None:
        path = self.directory / f"{stem}.py"
        return path.read_text(encoding="utf-8") if path.is_file() else None


#: Every target the vectors run against. Adding a script tree is one line here.
TARGETS: tuple[ScriptTree, ...] = (
    ScriptTree("workspace-template", REPO_ROOT / "workspace-template" / "scripts"),
    ScriptTree("urban-heat-example", REPO_ROOT / "examples" / "urban-heat-resilience-workspace" / "scripts"),
)

#: Module names a refusal's classes may move between without changing their recorded
#: identity: ``{"new.module": "old_module"}``. Empty until a stem's helpers move.
MODULE_ALIASES: dict[str, str] = {}


class VectorFormatError(ValueError):
    """A vector file, an encoded value or a vector's setup does not follow the format."""


class Unencodable(TypeError):
    """A value has no lossless encoding; extend the codec rather than approximating it."""


# --------------------------------------------------------------------------- codec

#: Tags a vector may use for inputs and expectations alike.
VALUE_TAGS = frozenset({"$int", "$float", "$decimal", "$bytes", "$bytearray", "$tuple", "$dict", "$set",
                        "$frozenset", "$object"})
#: Tags that only describe an observed result; an argument carrying one is refused.
OUTPUT_ONLY_TAGS = frozenset({"$pattern", "$ast"})
#: Integers wider than this many bits are spelled ``{"$int": "<hex>"}``: Python's JSON
#: reader refuses integers longer than 4,300 decimal digits. Narrower ones are plain JSON.
JSON_INT_BITS = 4096
IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
HEX = re.compile(r"(?:[0-9a-f]{2})*\Z")


def canonical(tree: Any) -> str:
    """The one spelling of an encoded tree; equal text means equal type and value."""
    return json.dumps(tree, ensure_ascii=True, sort_keys=True, separators=(", ", ": "), allow_nan=False)


def encode(value: Any, module: ModuleType) -> Any:
    """Encode ``value`` losslessly. Exact types only: a subclass is not its base."""
    kind = type(value)
    if kind is int and value.bit_length() > JSON_INT_BITS:
        return {"$int": format(value, "x")}
    if value is None or kind is bool or kind is int or kind is str:
        return value
    if kind is float:
        return {"$float": repr(value)}
    if kind is decimal.Decimal:
        return {"$decimal": str(value)}
    if kind is bytes:
        return {"$bytes": value.hex()}
    if kind is bytearray:
        return {"$bytearray": value.hex()}
    if kind is list:
        return [encode(item, module) for item in value]
    if kind is tuple:
        return {"$tuple": [encode(item, module) for item in value]}
    if kind is dict:
        return {"$dict": [[encode(key, module), encode(item, module)] for key, item in value.items()]}
    if kind is set or kind is frozenset:
        items = sorted((encode(item, module) for item in value), key=canonical)
        return {"$set" if kind is set else "$frozenset": items}
    if isinstance(value, re.Pattern):
        return {"$pattern": [encode(value.pattern, module), value.flags]}
    if isinstance(value, ast.AST):
        return {"$ast": ast.dump(value, include_attributes=True)}
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        if getattr(module, kind.__name__, None) is not kind:
            raise Unencodable(f"dataclass {kind.__module__}.{kind.__qualname__} is not exposed by the stem")
        return {"$object": [kind.__name__, [[item.name, encode(getattr(value, item.name), module)]
                                            for item in dataclasses.fields(value)]]}
    raise Unencodable(f"no lossless encoding for {kind.__module__}.{kind.__qualname__}")


def check_value(tree: Any, where: str, *, output: bool) -> None:
    """Validate an encoded tree. ``output`` admits tags that only describe results."""
    if type(tree) is int and tree.bit_length() > JSON_INT_BITS:
        raise VectorFormatError(f"{where}: an integer wider than {JSON_INT_BITS} bits is spelled {{\"$int\": ...}}")
    if tree is None or type(tree) in (bool, int, str):
        return
    if type(tree) is list:
        for index, item in enumerate(tree):
            check_value(item, f"{where}[{index}]", output=output)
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
        check_value(payload, inner, output=output)
        if tag != "$tuple":
            spelled = [canonical(item) for item in payload]
            _require(spelled == sorted(set(spelled)), inner, "unique members in canonical order")
            _require_distinct(payload, inner, "members")
    elif tag == "$dict":
        _require(type(payload) is list and all(type(pair) is list and len(pair) == 2 for pair in payload),
                 inner, "a list of [key, value] pairs")
        check_value(payload, inner, output=output)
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
        for name, item in payload[1]:
            check_value(item, f"{inner}.{name}", output=output)
    elif tag == "$pattern":
        _require(type(payload) is list and len(payload) == 2 and type(payload[1]) is int, inner,
                 "[pattern, flags]")
        check_value(payload[0], inner, output=output)
    elif tag == "$ast":
        _require(type(payload) is str, inner, "a string")


def _require(condition: bool, where: str, wanted: str) -> None:
    if not condition:
        raise VectorFormatError(f"{where}: expected {wanted}")


_PLAIN = ModuleType("conformance_plain_values")


def _require_distinct(items: list, where: str, what: str) -> None:
    """Members Python treats as equal (``1`` and ``true``) would collapse on decoding."""
    plain = [item for item in items if "$object" not in canonical(item) and "$ast" not in canonical(item)
             and "$pattern" not in canonical(item)]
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
    if tag == "$tuple":
        return tuple(_decode(item, module) for item in payload)
    if tag == "$dict":
        return {_decode(key, module): _decode(item, module) for key, item in payload}
    if tag in ("$set", "$frozenset"):
        return (set if tag == "$set" else frozenset)(_decode(item, module) for item in payload)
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


# --------------------------------------------------------------------------- file format

HEADER_KEYS = frozenset({"capture", "format", "format_version", "ledger", "module", "stem", "surface", "vectors"})
CAPTURE_KEYS = frozenset({"commit", "implementation", "python", "source", "source_sha256", "tree"})
SURFACE_KEYS = frozenset({"covered", "excluded", "refusal_only"})
VECTOR_KEYS = frozenset({"args", "expect", "guard", "id", "kind", "kwargs", "receiver", "target"})
REFUSAL_KEYS = frozenset({"args", "cause", "class", "context", "message", "mro", "suppress_context"})
OBSERVED_AFTER = frozenset({"receiver_changes", "args_after", "kwargs_after"})
LEDGER_KEYS = frozenset({"action", "id", "previous_sha256", "reason"})
KINDS = frozenset({"call", "method", "constant"})
#: The closed set of reasons a public name may be left without vectors.
EXCLUSION_CATEGORIES = ("exception-class", "unencodable", "stateful", "covered-through")
TARGET = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)?\Z")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
MAX_SLUG = 64
CLASS_REF = re.compile(r"(?:builtins|stem|stem-private|[A-Za-z_][A-Za-z0-9_.]*)\.[A-Za-z_][A-Za-z0-9_.<>]*\Z")
STEM = re.compile(r"_?[a-z][a-z0-9_]*\Z")
OBJECT_ID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
MIN_GUARD = 8
MIN_REASON = 12
#: Bytes a vector file may contain: printable ASCII and LF. Everything else is escaped.
ALLOWED_BYTES = frozenset(range(0x20, 0x7F)) | {0x0A}


def render_file(document: dict) -> bytes:
    """The only layout a vector file may have: header lines, then one vector per line."""
    lines = ["{"]
    for key in sorted(set(document) - {"vectors"}):
        lines.append(f"{canonical(key)}: {canonical(document[key])},")
    lines.append('"vectors": [')
    vectors = [canonical(vector) for vector in document["vectors"]]
    lines.extend(line + "," for line in vectors[:-1])
    lines.extend(vectors[-1:])
    lines.extend(["]", "}"])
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


def parse_document(raw: bytes, *, name: str) -> dict:
    """Parse and validate a vector file's bytes. Every rule here is a refusal, never a repair."""
    for offset, byte in enumerate(raw):
        if byte not in ALLOWED_BYTES:
            hint = " (a CRLF rewrite of the file)" if byte == 0x0D else ""
            raise VectorFormatError(f"{name}: byte 0x{byte:02x} at offset {offset} is not printable ASCII "
                                    f"or LF{hint}; every other character is stored escaped")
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
    if type(reason) is not str or len(reason.strip()) < MIN_REASON:
        raise VectorFormatError(f"{where}: a reason of at least {MIN_REASON} characters is required")
    if categories is not None:
        category, _, text = reason.partition(": ")
        if category not in categories or len(text.strip()) < MIN_REASON:
            raise VectorFormatError(f"{where}: a reason starts with one of {list(categories)} followed by ': ' "
                                    f"and at least {MIN_REASON} characters, not {reason!r}")


def validate_document(document: Any, *, name: str) -> None:
    _exact_keys(document, HEADER_KEYS, "header")
    if document["format"] != FORMAT or document["format_version"] != FORMAT_VERSION:
        raise VectorFormatError(f"header: format must be {FORMAT!r} version {FORMAT_VERSION}")
    stem = document["stem"]
    if type(stem) is not str or STEM.fullmatch(stem) is None or name != f"{stem}.json":
        raise VectorFormatError(f"header: stem {stem!r} must name the file {name!r}")
    module = document["module"]
    if type(module) is not str or re.fullmatch(r"tests/test_[a-z0-9_]+\.py", module) is None:
        raise VectorFormatError(f"header: module {module!r} must be a tests/test_*.py path")
    capture = document["capture"]
    _exact_keys(capture, CAPTURE_KEYS, "capture")
    for key, pattern in (("commit", OBJECT_ID), ("tree", OBJECT_ID), ("source_sha256", SHA256),
                         ("python", re.compile(r"\d+\.\d+\.\d+\Z"))):
        if type(capture[key]) is not str or pattern.fullmatch(capture[key]) is None:
            raise VectorFormatError(f"capture.{key}: malformed {capture[key]!r}")
    if (capture["implementation"] != "cpython" or type(capture["source"]) is not str
            or not capture["source"].endswith(f"/{stem}.py")):
        raise VectorFormatError("capture: implementation must be cpython and source the stem's path")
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
    seen: set[str] = set()
    for index, vector in enumerate(vectors):
        where = f"vectors[{index}]"
        _validate_vector(vector, where, set(covered))
        if vector["id"] in seen:
            raise VectorFormatError(f"{where}: duplicate id {vector['id']!r}")
        if vector["id"] in retired:
            raise VectorFormatError(f"{where}: id {vector['id']!r} is retired in the ledger and cannot return")
        seen.add(vector["id"])


def _validate_arguments(args: Any, kwargs: Any, where: str) -> None:
    if type(args) is not list:
        raise VectorFormatError(f"{where}.args: expected a list")
    check_value(args, f"{where}.args", output=False)
    if type(kwargs) is not dict or not all(IDENTIFIER.fullmatch(key) for key in kwargs):
        raise VectorFormatError(f"{where}.kwargs: expected an object keyed by parameter names")
    for key, item in kwargs.items():
        check_value(item, f"{where}.kwargs.{key}", output=False)


def check_vector_id(target: str, vector_id: Any) -> None:
    prefix = f"{target}:"
    if (type(vector_id) is not str or not vector_id.startswith(prefix)
            or SLUG.fullmatch(vector_id[len(prefix):]) is None or len(vector_id) - len(prefix) > MAX_SLUG):
        raise VectorFormatError(f"id {vector_id!r} must be '{target}:<slug>', the slug lowercase words joined "
                                f"by '-', at most {MAX_SLUG} characters")


def _validate_vector(vector: Any, where: str, covered: set[str]) -> None:
    _exact_keys(vector, VECTOR_KEYS, where)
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
    after = (OBSERVED_AFTER if receiver is not None else OBSERVED_AFTER - {"receiver_changes"})
    _exact_keys(expect, frozenset({outcome}), f"{where}.expect", optional=after if kind != "constant" else frozenset())
    for key in sorted(after & set(expect)):
        check_value(expect[key], f"{where}.expect.{key}", output=True)
    changes = expect.get("receiver_changes")
    if changes is not None and (not changes or not all(type(pair) is list and len(pair) == 2 and type(pair[0]) is str
                                                       and IDENTIFIER.fullmatch(pair[0]) for pair in changes)):
        raise VectorFormatError(f"{where}.expect.receiver_changes: expected a non-empty list of [field, value]")
    if outcome == "value":
        check_value(expect["value"], f"{where}.expect.value", output=True)
        if vector["guard"] is not None:
            raise VectorFormatError(f"{where}.guard: only a refusal vector names a guard")
        return
    refusal = expect["refusal"]
    _exact_keys(refusal, REFUSAL_KEYS, f"{where}.expect.refusal")
    mro = refusal["mro"]
    refs = [refusal["class"], *mro] + [item for item in (refusal["cause"], refusal["context"]) if item is not None]
    if not all(type(item) is str and CLASS_REF.fullmatch(item) for item in refs):
        raise VectorFormatError(f"{where}.expect.refusal: class references are 'builtins.X', 'stem.X', "
                                "'stem-private.X' or '<module>.X'")
    if type(mro) is not list or not mro or mro[0] != refusal["class"] or mro[-1] != "builtins.BaseException":
        raise VectorFormatError(f"{where}.expect.refusal: mro must run from the class to builtins.BaseException")
    if (type(refusal["message"]) is not str or type(refusal["args"]) is not list
            or type(refusal["suppress_context"]) is not bool):
        raise VectorFormatError(f"{where}.expect.refusal: message is a string, args a list, suppress_context a bool")
    check_value(refusal["args"], f"{where}.expect.refusal.args", output=True)
    if type(vector["guard"]) is not str or len(vector["guard"].strip()) < MIN_GUARD:
        raise VectorFormatError(f"{where}.guard: a refusal vector quotes the basis source line that must break "
                                "for it to fail")


def vector_sha256(vector: dict) -> str:
    return hashlib.sha256(canonical(vector).encode("ascii")).hexdigest()


# --------------------------------------------------------------------------- history

def vector_lines(raw: bytes) -> dict[str, str]:
    """Every stored vector line by id, read by layout alone so any format version works."""
    lines = raw.decode("ascii").split("\n")
    try:
        start = lines.index('"vectors": [')
    except ValueError:
        raise VectorFormatError("no vectors section") from None
    result = {}
    for line in lines[start + 1:]:
        if line == "]":
            break
        text = line.removesuffix(",")
        result[json.loads(text)["id"]] = text
    return result


def ledger_of(raw: bytes) -> list[dict]:
    for line in raw.decode("ascii").split("\n"):
        if line.startswith('"ledger": '):
            return json.loads(line.removeprefix('"ledger": ').removesuffix(","))
    return []


def history_problems(base: bytes, work: bytes) -> list[str]:
    """What keeps ``work`` from being ``base`` plus additions and ledger-recorded changes."""
    base_lines, work_lines = vector_lines(base), vector_lines(work)
    base_ledger, work_ledger = ledger_of(base), ledger_of(work)
    problems = []
    if [canonical(entry) for entry in work_ledger[:len(base_ledger)]] != [canonical(entry) for entry in base_ledger]:
        problems.append("ledger entries already on the default branch were changed or removed; they are permanent")
    new_entries = work_ledger[len(base_ledger):]
    for vector_id, text in base_lines.items():
        if work_lines.get(vector_id) == text:
            continue
        digest = hashlib.sha256(text.encode("ascii")).hexdigest()
        entries = [entry for entry in new_entries if entry["id"] == vector_id and entry["previous_sha256"] == digest]
        if not entries:
            state = "changed" if vector_id in work_lines else "removed"
            problems.append(f"{vector_id}: {state} without a retire or restate entry in the ledger")
        elif entries[-1]["action"] == "retire" and vector_id in work_lines:
            problems.append(f"{vector_id}: retired but still present")
        elif entries[-1]["action"] == "restate" and vector_id not in work_lines:
            problems.append(f"{vector_id}: restated but removed; retire it instead")
    for entry in new_entries:
        if entry["id"] not in base_lines:
            problems.append(f"ledger entry for {entry['id']}: no such vector on the default branch")
    return problems


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(REPO_ROOT), *args], capture_output=True, check=False)


def resolve_commit(ref: str) -> str | None:
    try:
        completed = git("rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}")
    except OSError:
        return None
    return completed.stdout.decode("ascii").strip() if completed.returncode == 0 else None


def history_base(ref: str | None = None) -> tuple[str | None, str]:
    """The merge base of HEAD with the default branch, or ``None`` and why it is unknown."""
    refs = (ref,) if ref else DEFAULT_REFS
    for candidate in refs:
        commit = resolve_commit(candidate)
        if commit is None:
            continue
        completed = git("merge-base", "HEAD", commit)
        if completed.returncode == 0:
            return completed.stdout.decode("ascii").strip(), candidate
        return None, f"no merge base between HEAD and {candidate} in this checkout (shallow history?)"
    return None, f"none of {list(refs)} resolves in this checkout"


def committed_vector_names(commit: str, directory: Path = VECTOR_DIR) -> list[str]:
    """The vector file names committed under ``directory`` at ``commit``."""
    relative = directory.resolve().relative_to(REPO_ROOT).as_posix()
    completed = git("ls-tree", "--name-only", commit, f"{relative}/")
    names = completed.stdout.decode("utf-8").splitlines() if completed.returncode == 0 else []
    return sorted(Path(name).name for name in names if name.endswith(".json"))


def committed_file(commit: str, path: Path) -> bytes | None:
    relative = path.resolve().relative_to(REPO_ROOT).as_posix()
    completed = git("cat-file", "blob", f"{commit}:{relative}")
    return completed.stdout if completed.returncode == 0 else None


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


def public_surface(source: str) -> dict[str, str]:
    """Every public name a stem *defines*, mapped to function, class, method or constant.

    Public means: defined by the stem itself at module level (not imported), and not
    starting with an underscore. Methods are the public functions in a public class body.
    """
    surface: dict[str, str] = {}
    for node in _public_statements(ast.parse(source).body):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
            surface[node.name] = "function"
        elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
            surface[node.name] = "class"
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and not item.name.startswith("_"):
                    surface[f"{node.name}.{item.name}"] = "method"
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                surface.update((name, "constant") for name in _assigned_names(target) if not name.startswith("_"))
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            surface.update((name, "constant") for name in _assigned_names(node.target) if not name.startswith("_"))
    return surface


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
    return "function" if callable(value) else "constant"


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
    problems = []
    if source is not None:
        problems += [f"public {name} is neither covered by a vector nor excluded with a reason"
                     for name in sorted(public_surface(source)) if name not in covered and name not in excluded]
    provided = {name: runtime_kind(module, name) for name in sorted(covered | set(excluded))}
    problems += [f"listed {name} is not provided by the stem" for name, kind in provided.items() if kind is None]
    problems += [f"covered {name} has zero vectors" for name in sorted(covered) if name not in kinds]
    problems += [f"{name} is a {provided[name]} but has {sorted(found)} vectors"
                 for name, found in sorted(kinds.items())
                 if provided.get(name) and found != {KIND_FOR_SURFACE[provided[name]]}]
    problems += [f"covered {name} has no value vector; add one or declare it refusal-only with a reason"
                 for name in sorted(covered) if name in kinds and name not in values and name not in refusal_only]
    for name, reason in excluded.items():
        category, _, text = reason.partition(": ")
        if category == "covered-through" and not any(re.search(rf"\b{re.escape(item)}\b", text) for item in covered):
            problems.append(f"excluded {name}: 'covered-through' must name a covered target")
    return problems


def guard_problems(document: dict, source: str) -> list[str]:
    """Refusal guards that do not quote ``source`` verbatim."""
    return [f"{vector['id']}: guard {vector['guard']!r} is not verbatim in the stem source"
            for vector in document["vectors"] if vector["guard"] is not None and vector["guard"] not in source]


# --------------------------------------------------------------------------- runner

def class_ref(cls: type, module: ModuleType) -> str:
    """A class's identity as a refusal records it, stable across trees and module moves."""
    if getattr(builtins, cls.__name__, None) is cls:
        return f"builtins.{cls.__name__}"
    if getattr(module, cls.__name__, None) is cls:
        return f"stem.{cls.__name__}"
    if cls.__module__ == module.__name__:
        return f"stem-private.{cls.__qualname__}"
    return f"{MODULE_ALIASES.get(cls.__module__, cls.__module__)}.{cls.__qualname__}"


def describe_refusal(error: BaseException, module: ModuleType) -> dict:
    cls = type(error)
    ref = class_ref(cls, module)
    return {"class": ref, "mro": [class_ref(base, module) for base in cls.__mro__ if base is not object],
            "args": [encode(item, module) for item in error.args], "message": str(error),
            "cause": None if error.__cause__ is None else class_ref(type(error.__cause__), module),
            "context": None if error.__context__ is None else class_ref(type(error.__context__), module),
            "suppress_context": error.__suppress_context__}


def fresh_context() -> decimal.Context:
    """Spelled out in full so a changed ``decimal.DefaultContext`` cannot leak in."""
    return decimal.Context(prec=28, rounding=decimal.ROUND_HALF_EVEN, Emin=-999999, Emax=999999, capitals=1,
                           clamp=0, flags=[], traps=[decimal.InvalidOperation, decimal.DivisionByZero,
                                                     decimal.Overflow])


def _arguments(spec: dict, module: ModuleType) -> tuple[list, dict]:
    return ([decode(item, module) for item in spec["args"]],
            {key: decode(item, module) for key, item in spec["kwargs"].items()})


def entered(error: BaseException, module: ModuleType) -> bool:
    """Did the exception's traceback pass through the stem's own source file?"""
    stem_file = str(Path(module.__file__).resolve())
    frame = error.__traceback__
    while frame is not None:
        if str(Path(frame.tb_frame.f_code.co_filename).resolve()) == stem_file:
            return True
        frame = frame.tb_next
    return False


def run_vector(module: ModuleType, vector: dict, trace: dict | None = None) -> dict:
    """Execute one vector against ``module`` and return the outcome in stored form.

    ``trace``, when given, receives ``entered_stem`` for a refusal: whether its
    traceback passed through the stem's source file.
    """
    with decimal.localcontext(fresh_context()):
        if vector["kind"] == "constant":
            return {"value": encode(getattr(module, vector["target"]), module)}
        args, kwargs = _arguments(vector, module)
        receiver = None
        call: Callable[[], Any]
        if vector["kind"] == "call":
            function = getattr(module, vector["target"])
            call = lambda: function(*args, **kwargs)  # noqa: E731
        else:
            class_name, member = vector["target"].split(".")
            cls = getattr(module, class_name)
            if vector["receiver"] is not None:
                if not dataclasses.is_dataclass(cls):
                    raise VectorFormatError(f"{vector['id']}: receiver class {class_name} is not a dataclass, so its "
                                            "state cannot be recorded; call on the class or exclude the method")
                receiver_args, receiver_kwargs = _arguments(vector["receiver"], module)
                receiver = cls(*receiver_args, **receiver_kwargs)
            owner = cls if receiver is None else receiver
            if isinstance(inspect.getattr_static(cls, member), property):
                if args or kwargs:
                    raise VectorFormatError(f"{vector['id']}: a property takes no arguments")
                call = lambda: getattr(owner, member)  # noqa: E731
            else:
                bound = getattr(owner, member)
                call = lambda: bound(*args, **kwargs)  # noqa: E731
        before = None if receiver is None else encode(receiver, module)["$object"][1]
        try:
            result = call()
        except (Exception, SystemExit) as error:
            outcome = {"refusal": describe_refusal(error, module)}
            if trace is not None:
                trace["entered_stem"] = entered(error, module)
        else:
            outcome = {"value": encode(result, module)}
        if receiver is not None:
            # Only the dataclass fields the call changed, in declaration order.
            changed = [[name, item] for (name, item), (_, old) in zip(encode(receiver, module)["$object"][1], before,
                                                                       strict=True)
                       if canonical(item) != canonical(old)]
            if changed:
                outcome["receiver_changes"] = changed
        args_after = [encode(item, module) for item in args]
        if canonical(args_after) != canonical(vector["args"]):
            outcome["args_after"] = args_after
        kwargs_after = {key: encode(item, module) for key, item in kwargs.items()}
        if canonical(kwargs_after) != canonical(vector["kwargs"]):
            outcome["kwargs_after"] = kwargs_after
        return outcome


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


# --------------------------------------------------------------------------- pytest suite

@dataclasses.dataclass
class VectorFile:
    path: Path
    document: dict | None
    error: str | None

    @property
    def stem(self) -> str:
        return self.path.name.removesuffix(".json")


def read_vector_files(directory: Path = VECTOR_DIR) -> list[VectorFile]:
    files = []
    for path in sorted(directory.glob("*.json")):
        try:
            files.append(VectorFile(path, parse_document(path.read_bytes(), name=path.name), None))
        except VectorFormatError as error:
            files.append(VectorFile(path, None, str(error)))
    return files


def claimed_module(path: Path) -> str | None:
    """The ``module`` a vector file names, read leniently so a broken file is still owned."""
    match = re.search(rb'^"module": "(tests/test_[a-z0-9_]+\.py)",\r?$', path.read_bytes(), re.MULTILINE)
    return match.group(1).decode("ascii") if match else None


def cases_path(stem: str) -> Path:
    return VECTOR_DIR / f"{stem}.cases.py"


_MODULES: dict[tuple[str, str], ModuleType] = {}


def target_module(target: Any, stem: str) -> ModuleType:
    key = (target.name, stem)
    if key not in _MODULES:
        _MODULES[key] = target.load(stem)
    return _MODULES[key]


@dataclasses.dataclass
class FileCheck:
    file: VectorFile

    def __str__(self) -> str:
        return self.file.stem

    def check(self) -> None:
        if self.file.error is not None:
            raise AssertionError(self.file.error)
        captured = self.file.document["capture"]["python"].split(".")[:2]
        running = [str(part) for part in sys.version_info[:2]]
        assert captured == running, (
            f"{self.file.path.name}: captured under Python {self.file.document['capture']['python']}, running "
            f"{sys.version.split()[0]}; restate the vectors from a capture under this Python")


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
    """Lines already on the default branch survive unless the ledger records why not."""

    file: VectorFile

    def __str__(self) -> str:
        return self.file.stem

    def check(self) -> str | None:
        """Returns a reason when history is unavailable here; raises when it is broken."""
        base, reference = history_base()
        if base is None:
            return f"history not checked: {reference}"
        committed = committed_file(base, self.file.path)
        if committed is None:
            return None
        problems = history_problems(committed, self.file.path.read_bytes())
        assert not problems, f"{self.file.stem} against {reference} ({base[:12]}): " + "; ".join(problems)
        return None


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
class GuardCheck:
    target: Any
    file: VectorFile

    def __str__(self) -> str:
        return f"{self.target.name}/{self.file.stem}"

    def check(self) -> str | None:
        source = self.target.source(self.file.stem)
        if source is None:
            return f"{self}: no source to quote"
        if hashlib.sha256(source.encode("utf-8")).hexdigest() != self.file.document["capture"]["source_sha256"]:
            return f"{self}: source differs from the basis; guards quote the basis"
        problems = guard_problems(self.file.document, source)
        assert not problems, f"{self}: " + "; ".join(problems)
        return None


@dataclasses.dataclass
class VectorCheck:
    target: Any
    stem: str
    vector: dict

    def __str__(self) -> str:
        return f"{self.target.name}/{self.stem}/{self.vector['id']}"

    def check(self) -> None:
        observed = run_vector(target_module(self.target, self.stem), self.vector)
        found = differences(self.vector["expect"], observed)
        assert not found, f"{self}: outcome differs\n  " + "\n  ".join(found) + f"\n  guard: {self.vector['guard']}"


@dataclasses.dataclass
class Suite:
    """The vector files one test module owns: those whose header names that module."""

    module: str
    files: list[VectorFile]

    @classmethod
    def for_module(cls, module_file: str) -> Suite:
        module = Path(module_file).resolve().relative_to(REPO_ROOT).as_posix()
        return cls(module, [item for item in read_vector_files() if claimed_module(item.path) == module])

    def file_checks(self) -> list[FileCheck]:
        return [FileCheck(item) for item in self.files]

    def cases_checks(self) -> list[CasesCheck]:
        return [CasesCheck(item) for item in self.files if item.document]

    def history_checks(self) -> list[HistoryCheck]:
        return [HistoryCheck(item) for item in self.files]

    def surface_checks(self) -> list[SurfaceCheck]:
        return [SurfaceCheck(target, item) for item in self.files if item.document for target in TARGETS]

    def guard_checks(self) -> list[GuardCheck]:
        return [GuardCheck(target, item) for item in self.files if item.document for target in TARGETS]

    def vector_checks(self) -> list[VectorCheck]:
        return [VectorCheck(target, item.stem, vector)
                for item in self.files if item.document
                for target in TARGETS for vector in item.document["vectors"]]
