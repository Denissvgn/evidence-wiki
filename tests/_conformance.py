"""Conformance vectors: a frozen, type-exact record of what a script stem returns or refuses.

The rules a vector author follows are in ``tests/fixtures/core-conformance/README.md``.
This module is the only code that reads vector files. It never computes an expected
value: expectations come from ``tests/_conformance_capture.py``, which a person runs
by hand against a named basis commit, and which refuses to run inside pytest.

Three parts, in order:

* the value codec -- lossless, type-tagged JSON for every value a vector carries;
* the file format -- a strict loader that rejects unknown tags, duplicate keys,
  unknown fields, any byte outside printable ASCII and LF, and any layout other than
  the one the capture tool writes;
* the runner -- loads a stem from each target tree the way the package loads flat
  scripts, executes one vector, and returns the observed outcome in the encoded form
  the file stores, so a comparison is a comparison of canonical JSON text.
"""

from __future__ import annotations

import ast
import dataclasses
import decimal
import hashlib
import inspect
import json
import re
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

from tests._script_loader import load_isolated_module

REPO_ROOT = Path(__file__).resolve().parents[1]
VECTOR_DIR = REPO_ROOT / "tests" / "fixtures" / "core-conformance"
FORMAT = "evidence-wiki-conformance-vectors"
FORMAT_VERSION = 1
#: The tree expectations are captured from. The other targets must agree with it.
SOURCE_TREE = "workspace-template/scripts"


@dataclasses.dataclass(frozen=True)
class ScriptTree:
    """One shipped copy of the flat scripts directory."""

    name: str
    directory: Path

    def load(self, stem: str) -> ModuleType:
        # The tree's own ``_workspace_module_loader`` gives the stem a private module
        # name and private copies of its siblings, then restores ``sys.modules``, so two
        # trees never share a module object, a sibling or an exception class.
        return load_isolated_module(f"conformance_{self.name}_{stem}", self.directory / f"{stem}.py")

    def source(self, stem: str) -> str | None:
        return (self.directory / f"{stem}.py").read_text(encoding="utf-8")


#: Every target the vectors run against. Adding a target tree is one line here.
TARGETS: tuple[ScriptTree, ...] = (
    ScriptTree("workspace-template", REPO_ROOT / "workspace-template" / "scripts"),
    ScriptTree("urban-heat-example", REPO_ROOT / "examples" / "urban-heat-resilience-workspace" / "scripts"),
)


class VectorFormatError(ValueError):
    """A vector file or an encoded value does not follow the format exactly."""


class Unencodable(TypeError):
    """A value has no lossless encoding; extend the codec rather than approximating it."""


# --------------------------------------------------------------------------- codec

#: Tags a vector may use for inputs and expectations alike.
VALUE_TAGS = frozenset({"$int", "$float", "$decimal", "$bytes", "$bytearray", "$tuple", "$dict", "$set",
                        "$frozenset", "$object"})
#: Integers wider than this many bits are spelled ``{"$int": "<hex>"}``: Python's JSON
#: reader refuses integers longer than 4,300 decimal digits. Narrower ones are plain JSON.
JSON_INT_BITS = 4096
#: Tags that only describe an observed result; an argument carrying one is refused.
OUTPUT_ONLY_TAGS = frozenset({"$pattern", "$ast"})
IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
HEX = re.compile(r"(?:[0-9a-f]{2})*\Z")


def canonical(tree: Any) -> str:
    """The one spelling of an encoded tree; equal text means equal type and value."""
    return json.dumps(tree, ensure_ascii=True, sort_keys=True, separators=(", ", ": "), allow_nan=False)


def _exposed_class(module: ModuleType, cls: type) -> str | None:
    """The name under which ``module`` exposes ``cls``, if it does so under its own name."""
    return cls.__name__ if getattr(module, cls.__name__, None) is cls else None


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
        name = _exposed_class(module, kind)
        if name is None:
            raise Unencodable(f"dataclass {kind.__module__}.{kind.__qualname__} is not exposed by the stem")
        return {"$object": [name, [[item.name, encode(getattr(value, item.name), module)]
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
    elif tag == "$dict":
        _require(type(payload) is list and all(type(pair) is list and len(pair) == 2 for pair in payload),
                 inner, "a list of [key, value] pairs")
        check_value(payload, inner, output=output)
        keys = [canonical(pair[0]) for pair in payload]
        _require(len(keys) == len(set(keys)), inner, "unique keys")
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


def decode(tree: Any, module: ModuleType) -> Any:
    """Build the argument ``tree`` describes, with stem classes taken from ``module``."""
    check_value(tree, "argument", output=False)
    return _decode(tree, module)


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
    name, fields = payload  # $object
    cls = getattr(module, name, None)
    if not (isinstance(cls, type) and dataclasses.is_dataclass(cls)):
        raise VectorFormatError(f"$object: the stem exposes no dataclass named {name!r}")
    built = cls(**{field: _decode(item, module) for field, item in fields})
    if canonical(encode(built, module)) != canonical(tree):
        raise VectorFormatError(f"$object {name}: the stored fields do not round-trip; list every field in order")
    return built


# --------------------------------------------------------------------------- file format

HEADER_KEYS = frozenset({"capture", "format", "format_version", "module", "stem", "surface", "vectors"})
CAPTURE_KEYS = frozenset({"cases_sha256", "commit", "implementation", "python", "source", "source_sha256", "tree"})
VECTOR_KEYS = frozenset({"args", "expect", "guard", "id", "kind", "kwargs", "receiver", "target"})
REFUSAL_KEYS = frozenset({"args", "class", "message", "mro", "origin"})
KINDS = frozenset({"call", "method", "constant"})
TARGET = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)?\Z")
SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"
STEM = re.compile(r"_?[a-z][a-z0-9_]*\Z")
OBJECT_ID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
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
    except json.JSONDecodeError as error:
        raise VectorFormatError(f"{name}: not JSON: {error}") from None
    except VectorFormatError as error:
        raise VectorFormatError(f"{name}: {error}") from None
    try:
        validate_document(document, name=name)
    except VectorFormatError as error:
        raise VectorFormatError(f"{name}: {error}") from None
    if render_file(document) != raw:
        raise VectorFormatError(f"{name}: not in the layout the capture tool writes; never edit a vector file "
                                "by hand, recapture it")
    return document


def _exact_keys(value: Any, keys: frozenset, where: str) -> None:
    if type(value) is not dict:
        raise VectorFormatError(f"{where}: expected an object")
    if set(value) != keys:
        unknown, missing = sorted(set(value) - keys), sorted(keys - set(value))
        raise VectorFormatError(f"{where}: unknown fields {unknown}, missing fields {missing}")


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
                         ("cases_sha256", SHA256), ("python", re.compile(r"\d+\.\d+\.\d+\Z"))):
        if type(capture[key]) is not str or pattern.fullmatch(capture[key]) is None:
            raise VectorFormatError(f"capture.{key}: malformed {capture[key]!r}")
    if capture["implementation"] != "cpython" or capture["source"] != f"{SOURCE_TREE}/{stem}.py":
        raise VectorFormatError("capture: implementation must be cpython and source the stem's template path")
    surface = document["surface"]
    _exact_keys(surface, frozenset({"covered", "excluded"}), "surface")
    covered, excluded = surface["covered"], surface["excluded"]
    if (type(covered) is not list or not all(type(item) is str and TARGET.fullmatch(item) for item in covered)
            or covered != sorted(set(covered))):
        raise VectorFormatError("surface.covered: expected sorted unique target names")
    if type(excluded) is not dict or not all(TARGET.fullmatch(key) and type(reason) is str and reason.strip()
                                             for key, reason in excluded.items()):
        raise VectorFormatError("surface.excluded: expected {target: non-empty reason}")
    if set(covered) & set(excluded):
        raise VectorFormatError(f"surface: listed as both covered and excluded: {sorted(set(covered) & set(excluded))}")
    vectors = document["vectors"]
    if type(vectors) is not list or not vectors:
        raise VectorFormatError("vectors: expected a non-empty list")
    seen: set[str] = set()
    for index, vector in enumerate(vectors):
        where = f"vectors[{index}]"
        _validate_vector(vector, where, set(covered))
        if vector["id"] in seen:
            raise VectorFormatError(f"{where}: duplicate id {vector['id']!r}")
        seen.add(vector["id"])


def _validate_arguments(args: Any, kwargs: Any, where: str) -> None:
    if type(args) is not list:
        raise VectorFormatError(f"{where}.args: expected a list")
    check_value(args, f"{where}.args", output=False)
    if type(kwargs) is not dict or not all(IDENTIFIER.fullmatch(key) for key in kwargs):
        raise VectorFormatError(f"{where}.kwargs: expected an object keyed by parameter names")
    for key, item in kwargs.items():
        check_value(item, f"{where}.kwargs.{key}", output=False)


def _validate_vector(vector: Any, where: str, covered: set[str]) -> None:
    _exact_keys(vector, VECTOR_KEYS, where)
    kind, target, vector_id = vector["kind"], vector["target"], vector["id"]
    if kind not in KINDS:
        raise VectorFormatError(f"{where}.kind: {kind!r} is not one of {sorted(KINDS)}")
    if type(target) is not str or TARGET.fullmatch(target) is None or (kind == "method") != ("." in target):
        raise VectorFormatError(f"{where}.target: {target!r} does not fit kind {kind!r}")
    if type(vector_id) is not str or re.fullmatch(re.escape(target) + ":" + SLUG, vector_id) is None:
        raise VectorFormatError(f"{where}.id: {vector_id!r} must be '{target}:<lowercase-slug>'")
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
    keys = {outcome} | ({"receiver_after"} if receiver is not None else set())
    _exact_keys(expect, frozenset(keys), f"{where}.expect")
    if receiver is not None:
        check_value(expect["receiver_after"], f"{where}.expect.receiver_after", output=True)
    if outcome == "value":
        check_value(expect["value"], f"{where}.expect.value", output=True)
        if vector["guard"] is not None:
            raise VectorFormatError(f"{where}.guard: only a refusal vector names a guard")
        return
    refusal = expect["refusal"]
    _exact_keys(refusal, REFUSAL_KEYS, f"{where}.expect.refusal")
    mro = refusal["mro"]
    if (type(refusal["class"]) is not str or type(mro) is not list or not mro or mro[0] != refusal["class"]
            or mro[-1] != "BaseException" or not all(type(item) is str for item in mro)):
        raise VectorFormatError(f"{where}.expect.refusal: mro must run from the class to BaseException")
    if type(refusal["origin"]) is not str or type(refusal["message"]) is not str or type(refusal["args"]) is not list:
        raise VectorFormatError(f"{where}.expect.refusal: origin and message are strings, args a list")
    check_value(refusal["args"], f"{where}.expect.refusal.args", output=True)
    if type(vector["guard"]) is not str or not vector["guard"].strip():
        raise VectorFormatError(f"{where}.guard: a refusal vector names the guard that must break for it to fail")


def cases_path(stem: str) -> Path:
    return VECTOR_DIR / f"{stem}.cases.py"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
    """Every public name a stem defines, mapped to function, class, method or constant.

    Public means: defined by the stem itself (not imported) at module level, and not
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


#: The vector kind each surface kind is exercised by.
KIND_FOR_SURFACE = {"function": "call", "class": "call", "method": "method", "constant": "constant"}


def surface_problems(document: dict, source: str) -> list[str]:
    """Everything that keeps the function list from matching the stem and its vectors."""
    surface = public_surface(source)
    covered, excluded = set(document["surface"]["covered"]), document["surface"]["excluded"]
    targets: dict[str, set[str]] = {}
    for vector in document["vectors"]:
        targets.setdefault(vector["target"], set()).add(vector["kind"])
    problems = [f"public {name} is neither covered by a vector nor excluded with a reason"
                for name in sorted(surface) if name not in covered and name not in excluded]
    problems += [f"listed {name} is not a public name of the stem"
                 for name in sorted(covered | set(excluded)) if name not in surface]
    problems += [f"covered {name} has zero vectors" for name in sorted(covered) if name not in targets]
    problems += [f"{name} is a {surface[name]} but has {sorted(kinds)} vectors"
                 for name, kinds in sorted(targets.items())
                 if name in surface and kinds != {KIND_FOR_SURFACE[surface[name]]}]
    return problems


# --------------------------------------------------------------------------- runner

def describe_refusal(error: BaseException, module: ModuleType) -> dict:
    cls = type(error)
    if cls.__module__ == "builtins":
        origin = "builtins"
    elif _exposed_class(module, cls):
        origin = "stem"
    else:
        origin = f"module:{cls.__module__}"
    return {"class": cls.__name__, "origin": origin,
            "mro": [base.__name__ for base in cls.__mro__ if base is not object],
            "args": [encode(item, module) for item in error.args], "message": str(error)}


def _arguments(spec: dict, module: ModuleType) -> tuple[list, dict]:
    return ([decode(item, module) for item in spec["args"]],
            {key: decode(item, module) for key, item in spec["kwargs"].items()})


def run_vector(module: ModuleType, vector: dict) -> dict:
    """Execute one vector against ``module`` and return the outcome in stored form.

    Every vector runs under a fresh default decimal context so an ambient context set
    elsewhere in the process cannot change an outcome.
    """
    with decimal.localcontext(decimal.Context()):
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
        try:
            result = call()
        except (Exception, SystemExit) as error:
            outcome = {"refusal": describe_refusal(error, module)}
        else:
            outcome = {"value": encode(result, module)}
        if receiver is not None:
            outcome["receiver_after"] = encode(receiver, module)
        return outcome


# --------------------------------------------------------------------------- pytest suite

def _clip(text: str, limit: int = 1500) -> str:
    return text if len(text) <= limit else f"{text[:limit]}... ({len(text)} characters)"


@dataclasses.dataclass
class VectorFile:
    path: Path
    document: dict | None
    error: str | None

    @property
    def stem(self) -> str:
        return self.path.name.removesuffix(".json")


def read_vector_files() -> list[VectorFile]:
    files = []
    for path in sorted(VECTOR_DIR.glob("*.json")):
        try:
            files.append(VectorFile(path, parse_document(path.read_bytes(), name=path.name), None))
        except VectorFormatError as error:
            files.append(VectorFile(path, None, str(error)))
    return files


def claimed_module(path: Path) -> str | None:
    """The ``module`` a vector file names, read leniently so a broken file is still owned."""
    match = re.search(rb'^"module": "(tests/test_[a-z0-9_]+\.py)",\r?$', path.read_bytes(), re.MULTILINE)
    return match.group(1).decode("ascii") if match else None


_MODULES: dict[tuple[str, str], ModuleType] = {}


def target_module(target: ScriptTree, stem: str) -> ModuleType:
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
        document = self.file.document
        captured = document["capture"]["python"].split(".")[:2]
        running = [str(part) for part in sys.version_info[:2]]
        assert captured == running, (
            f"{self.file.path.name}: captured under Python {document['capture']['python']}, running "
            f"{sys.version.split()[0]}; recapture rather than compare across Python versions")
        cases = cases_path(self.file.stem)
        assert cases.is_file(), f"{cases.name} is missing; the cases file is the vectors' input record"
        assert sha256_file(cases) == document["capture"]["cases_sha256"], (
            f"{cases.name} changed after capture; run tests/_conformance_capture.py for {self.file.stem}")


@dataclasses.dataclass
class SurfaceCheck:
    target: ScriptTree
    file: VectorFile

    def __str__(self) -> str:
        return f"{self.target.name}/{self.file.stem}"

    def check(self) -> None:
        source = self.target.source(self.file.stem)
        problems = surface_problems(self.file.document, source)
        assert not problems, f"{self}: " + "; ".join(problems)


@dataclasses.dataclass
class VectorCheck:
    target: ScriptTree
    stem: str
    vector: dict

    def __str__(self) -> str:
        return f"{self.target.name}/{self.stem}/{self.vector['id']}"

    def check(self) -> None:
        module = target_module(self.target, self.stem)
        observed = run_vector(module, self.vector)
        expected = canonical(self.vector["expect"])
        actual = canonical(observed)
        assert actual == expected, (f"{self}: outcome differs\n  expected {_clip(expected)}\n"
                                    f"  observed {_clip(actual)}\n  guard: {self.vector['guard']}")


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

    def surface_checks(self) -> list[SurfaceCheck]:
        return [SurfaceCheck(target, item) for item in self.files if item.document for target in TARGETS]

    def vector_checks(self) -> list[VectorCheck]:
        return [VectorCheck(target, item.stem, vector)
                for item in self.files if item.document
                for target in TARGETS for vector in item.document["vectors"]]
