"""The conformance-vector harness refuses what it should, so a green vector run means something.

Each test here exercises one refusal or guard of ``tests/_conformance.py`` directly: a
decoder rule, a file-format rule, the function-list guard, the per-tree isolation, or
the separation between capturing expectations and checking them.
"""

from __future__ import annotations

import ast
import copy
import decimal
import importlib
import re
import sys
from collections import namedtuple
from enum import IntEnum
from types import ModuleType

import pytest

from tests import _conformance as conformance

STEM = "_computation_expression"
VECTOR_FILE = conformance.VECTOR_DIR / f"{STEM}.json"
PLAIN = ModuleType("plain_values")


def document() -> dict:
    return conformance.parse_document(VECTOR_FILE.read_bytes(), name=VECTOR_FILE.name)


def refused(raw: bytes, pattern: str) -> None:
    with pytest.raises(conformance.VectorFormatError, match=pattern):
        conformance.parse_document(raw, name=VECTOR_FILE.name)


def refused_document(change, pattern: str) -> None:
    changed = copy.deepcopy(document())
    change(changed)
    refused(conformance.render_file(changed), pattern)


# ------------------------------------------------------------------------- codec

ROUND_TRIP = [
    0, -7, True, False, None, "", "a\r\nb\tcé \ud800\U0001f600", 1.5, -0.0, float("nan"), float("-inf"),
    decimal.Decimal("1.0"), decimal.Decimal("1.00"), decimal.Decimal("-0"), decimal.Decimal("1E+2"),
    decimal.Decimal("NaN"), decimal.Decimal("sNaN"), decimal.Decimal("-Infinity"), b"\x00\r\n\xff", bytearray(b"x"),
    (1, (2,)), [1, [2]], {"b": 1, 1: (2,), (3,): None}, {3, 1, 2}, frozenset({"x", "y"}), 10**5000, -(10**5000),
]


@pytest.mark.parametrize("value", ROUND_TRIP, ids=lambda value: type(value).__name__)
def test_every_tag_round_trips_exactly(value):
    encoded = conformance.encode(value, PLAIN)
    conformance.check_value(encoded, "value", output=False)
    rebuilt = conformance.decode(encoded, PLAIN)
    assert type(rebuilt) is type(value)
    assert conformance.canonical(conformance.encode(rebuilt, PLAIN)) == conformance.canonical(encoded)
    assert conformance.canonical(encoded).isascii()


@pytest.mark.parametrize("pair", [
    (1, 1.0), (1, True), (0, False), ((1,), [1]), (decimal.Decimal("1.0"), decimal.Decimal("1.00")),
    (0.0, -0.0), ({1}, frozenset({1})), (b"a", bytearray(b"a")), ({"a": 1, "b": 2}, {"b": 2, "a": 1}),
    (decimal.Decimal("1"), 1), ("1", 1),
], ids=lambda pair: f"{type(pair[0]).__name__}-{type(pair[1]).__name__}")
def test_values_python_calls_equal_are_still_distinct(pair):
    left, right = (conformance.canonical(conformance.encode(item, PLAIN)) for item in pair)
    assert left != right


class Small(IntEnum):
    ONE = 1


@pytest.mark.parametrize("value", [Small.ONE, namedtuple("Pair", "a b")(1, 2), object(), 1j],
                         ids=["int-subclass", "namedtuple", "object", "complex"])
def test_values_without_a_lossless_encoding_are_refused(value):
    with pytest.raises(conformance.Unencodable):
        conformance.encode(value, PLAIN)


@pytest.mark.parametrize("tree,pattern", [
    ({"$nope": 1}, "unknown tag"),
    ({}, "exactly one tag key"),
    ({"$tuple": [], "$set": []}, "exactly one tag key"),
    ({"$float": "1.50"}, "canonical spelling"),
    ({"$float": 1.5}, "a string"),
    ({"$decimal": "1e2"}, "canonical spelling"),
    ({"$decimal": "one"}, "not a decimal"),
    ({"$bytes": "ABC"}, "lowercase hex"),
    ({"$set": [2, 1]}, "canonical order"),
    ({"$frozenset": [1, 1]}, "unique members"),
    ({"$dict": [[1, 2], [1, 3]]}, "unique keys"),
    ({"$dict": [[1, 2, 3]]}, r"\[key, value\] pairs"),
    ({"$int": "ff"}, "more than 4096 bits"),
    ({"$int": "0ff"}, "without leading zeros"),
    (2**5000, "spelled"),
    ({"$object": ["Value", [["a", 1], ["a", 2]]]}, "unique field names"),
    ({"$ast": "Expression()"}, "describes a result"),
    ({"$pattern": ["a", 0]}, "describes a result"),
], ids=lambda value: value if type(value) is str else "tree")
def test_decoder_refuses_malformed_values(tree, pattern):
    with pytest.raises(conformance.VectorFormatError, match=pattern):
        conformance.check_value(tree, "value", output=False)


def test_stem_objects_must_list_every_field_in_order():
    module = conformance.target_module(conformance.TARGETS[0], STEM)
    full = conformance.encode(module.Value(decimal.Decimal("1")), module)
    assert conformance.canonical(conformance.encode(conformance.decode(full, module), module)) == \
        conformance.canonical(full)
    partial = {"$object": ["Value", [["value", {"$decimal": "1"}]]]}
    with pytest.raises(conformance.VectorFormatError, match="every field"):
        conformance.decode(partial, module)
    with pytest.raises(conformance.VectorFormatError, match="no dataclass"):
        conformance.decode({"$object": ["Missing", []]}, module)


# ------------------------------------------------------------------------- file format

def test_shipped_vector_file_parses():
    assert document()["vectors"]


@pytest.mark.parametrize("old,new,pattern", [
    (b'"format_version": 1,\n', b'"format_version": 1,\n"format_version": 1,\n', "duplicate key"),
    (b'{"$frozenset": [', b'{"$frozen": [', "unknown tag"),
    (b'"expect": {"value": 4096}', b'"expect": {"value": 4096.0}', "floats are spelled"),
    (b'"expect": {"value": 4096}', b'"expect": {"value": NaN}', "JSON constant NaN"),
    (b'"format_version": 1,', b'"format_version":  1,', "layout the capture tool writes"),
    (b'"format_version": 1,', b'"format_version":\t1,', "byte 0x09"),
    (b'"stem": "_computation_expression"', '"stem": "_computation_expressiön"'.encode(), "byte 0xc3"),
])
def test_file_level_corruption_is_refused(old, new, pattern):
    raw = VECTOR_FILE.read_bytes()
    assert old in raw
    refused(raw.replace(old, new, 1), pattern)


def test_crlf_rewrite_is_refused_and_lf_restores_the_exact_bytes():
    raw = VECTOR_FILE.read_bytes()
    refused(raw.replace(b"\n", b"\r\n"), "CRLF rewrite")
    # ``* text=auto eol=lf`` turns CRLF back into LF on commit and checkout: the file is
    # ASCII with no CR of its own, so that normalisation reproduces it byte for byte.
    assert b"\r" not in raw and raw.replace(b"\n", b"\r\n").replace(b"\r\n", b"\n") == raw


def test_gitattributes_still_normalise_vector_files_to_lf():
    lines = (conformance.REPO_ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines()
    assert "* text=auto eol=lf" in lines
    assert not [line for line in lines if "core-conformance" in line or line.startswith("*.json")]


def _first(changed: dict) -> dict:
    return changed["vectors"][0]


def _first_refusal(changed: dict) -> dict:
    return next(vector for vector in changed["vectors"] if "refusal" in vector["expect"])


def _first_value(changed: dict) -> dict:
    return next(vector for vector in changed["vectors"] if "value" in vector["expect"] and vector["kind"] == "call")


@pytest.mark.parametrize("change,pattern", [
    (lambda d: _first(d).update(note="x"), r"unknown fields \['note'\]"),
    (lambda d: _first(d).pop("guard"), r"missing fields \['guard'\]"),
    (lambda d: d.update(extra=1), r"unknown fields \['extra'\]"),
    (lambda d: d["capture"].pop("tree"), r"missing fields \['tree'\]"),
    (lambda d: d["capture"].update(commit="HEAD"), "capture.commit: malformed"),
    (lambda d: d.update(vectors=[]), "non-empty list"),
    (lambda d: _first(d).update(kind="lambda"), "is not one of"),
    (lambda d: _first(d).update(id="other:value"), "must be"),
    (lambda d: _first(d).update(id="MAX_EXPRESSION_BYTES:Value"), "must be"),
    (lambda d: d["vectors"].append(copy.deepcopy(_first(d))), "duplicate id"),
    (lambda d: _first_refusal(d).update(guard=None), "names the guard"),
    (lambda d: _first_refusal(d).update(guard="  "), "names the guard"),
    (lambda d: _first_value(d).update(guard="x"), "only a refusal vector"),
    (lambda d: _first_refusal(d)["expect"]["refusal"].update(mro=["ValueError", "BaseException"]), "mro"),
    (lambda d: _first_refusal(d)["expect"]["refusal"].pop("origin"), r"missing fields \['origin'\]"),
    (lambda d: _first_value(d)["expect"].update(refusal=None), "unknown fields"),
    (lambda d: d["surface"]["covered"].remove("number"), "not in surface.covered"),
    (lambda d: d["surface"]["excluded"].update(number="x"), "both covered and excluded"),
    (lambda d: d["surface"]["excluded"].update(Other=""), "non-empty reason"),
    (lambda d: d["surface"]["covered"].reverse(), "sorted unique"),
    (lambda d: _first_value(d)["args"].append({"$ast": "x"}), "describes a result"),
    (lambda d: d.update(stem="_other"), "must name the file"),
])
def test_document_level_corruption_is_refused(change, pattern):
    refused_document(change, pattern)


# ------------------------------------------------------------------------- function list

SYNTHETIC = '''
from decimal import Decimal
import re
LIMIT = 3
_PRIVATE = 4
A, B = 1, 2
TYPED: int = 5
DECLARED_ONLY: int
def visible(): pass
def _hidden(): pass
class Thing:
    def run(self): pass
    def _helper(self): pass
    def __init__(self): pass
class _Hidden:
    def run(self): pass
if True:
    def conditional(): pass
try:
    def guarded(): pass
except ImportError:
    def fallback(): pass
'''


def test_public_surface_is_every_public_definition_and_nothing_imported():
    assert conformance.public_surface(SYNTHETIC) == {
        "LIMIT": "constant", "A": "constant", "B": "constant", "TYPED": "constant", "visible": "function",
        "Thing": "class", "Thing.run": "method", "conditional": "function", "guarded": "function",
        "fallback": "function"}


def test_function_list_matches_the_shipped_stem():
    source = conformance.TARGETS[0].source(STEM)
    assert conformance.surface_problems(document(), source) == []


def test_a_new_public_function_without_vectors_fails_the_guard():
    source = conformance.TARGETS[0].source(STEM) + "\n\ndef added_helper(value):\n    return value\n"
    assert conformance.surface_problems(document(), source) == [
        "public added_helper is neither covered by a vector nor excluded with a reason"]


def test_a_listed_function_that_no_longer_exists_fails_the_guard():
    source = conformance.TARGETS[0].source(STEM).replace("def decimal_text(", "def _decimal_text(")
    problems = conformance.surface_problems(document(), source)
    assert "listed decimal_text is not a public name of the stem" in problems


def test_a_listed_function_with_zero_vectors_fails_the_guard():
    changed = document()
    changed["vectors"] = [vector for vector in changed["vectors"] if vector["target"] != "references"]
    problems = conformance.surface_problems(changed, conformance.TARGETS[0].source(STEM))
    assert problems == ["covered references has zero vectors"]


def test_an_excluded_name_that_no_longer_exists_fails_the_guard():
    source = conformance.TARGETS[0].source(STEM).replace("    def numeric(", "    def _numeric(")
    assert "listed Evaluator.numeric is not a public name of the stem" in \
        conformance.surface_problems(document(), source)


def test_a_vector_of_the_wrong_kind_fails_the_guard():
    changed = document()
    vector = next(vector for vector in changed["vectors"] if vector["target"] == "MAX_DIGITS")
    vector["kind"] = "call"
    assert "MAX_DIGITS is a constant but has ['call'] vectors" in \
        conformance.surface_problems(changed, conformance.TARGETS[0].source(STEM))


# ------------------------------------------------------------------------- runner and trees

def test_each_tree_loads_its_own_module_without_leaking_a_bare_stem():
    modules = [conformance.target_module(target, STEM) for target in conformance.TARGETS]
    assert len({id(module) for module in modules}) == len(modules)
    assert len({id(module.ComputationInvalid) for module in modules}) == len(modules)
    for target, module in zip(conformance.TARGETS, modules, strict=True):
        assert module.__file__ == str((target.directory / f"{STEM}.py").resolve())
    # Other suites may bind the bare stem by loading a sibling directly; ours never do.
    assert all(sys.modules.get(STEM) is not module for module in modules)


def test_a_refusal_raised_by_another_tree_does_not_match():
    first, second = (conformance.target_module(target, STEM) for target in conformance.TARGETS[:2])
    own = conformance.describe_refusal(second.ComputationInvalid("x"), second)
    foreign = conformance.describe_refusal(first.ComputationInvalid("x"), second)
    assert own["origin"] == "stem" and foreign["origin"] != "stem"
    assert conformance.describe_refusal(ValueError("x"), second)["origin"] == "builtins"


def test_a_failing_vector_names_tree_stem_and_vector():
    vector = copy.deepcopy(next(vector for vector in document()["vectors"] if vector["id"] == "MAX_DIGITS:value"))
    vector["expect"]["value"] = 129
    check = conformance.VectorCheck(conformance.TARGETS[1], STEM, vector)
    with pytest.raises(AssertionError, match=re.escape(f"{conformance.TARGETS[1].name}/{STEM}/MAX_DIGITS:value")):
        check.check()


def test_vectors_ignore_the_ambient_decimal_context():
    vector = next(vector for vector in document()["vectors"] if vector["id"] == "Evaluator.evaluate:decimal-sum")
    module = conformance.target_module(conformance.TARGETS[0], STEM)
    with decimal.localcontext() as ambient:
        ambient.prec = 1
        ambient.rounding = decimal.ROUND_UP
        assert conformance.canonical(conformance.run_vector(module, vector)) == conformance.canonical(vector["expect"])


# ------------------------------------------------------------------------- capture stays out of tests

def test_capture_cannot_be_imported_inside_pytest():
    with pytest.raises(RuntimeError, match="never runs inside pytest"):
        importlib.import_module("tests._conformance_capture")
    assert "tests._conformance_capture" not in sys.modules


def _imports(path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
    return names


def test_the_checking_path_never_reaches_the_capture_tool():
    paths = [conformance.REPO_ROOT / "tests" / "_conformance.py",
             *sorted((conformance.REPO_ROOT / "tests").glob("test_core_conformance*.py"))]
    for path in paths:
        assert not [name for name in _imports(path) if "capture" in name], path.name


# ------------------------------------------------------------------------- ownership

def test_every_vector_file_parses_and_is_owned_by_a_conformance_module():
    files = conformance.read_vector_files()
    assert files
    for item in files:
        assert item.error is None, item.error
        module = item.document["module"]
        assert conformance.claimed_module(item.path) == module
        source = (conformance.REPO_ROOT / module).read_text(encoding="utf-8")
        assert "Suite.for_module(__file__)" in source, f"{module} does not run the vectors it is named for"
        assert conformance.cases_path(item.stem).is_file(), f"{item.stem}.cases.py is missing"


def test_every_cases_file_has_a_vector_file():
    stems = {path.name.removesuffix(".cases.py") for path in conformance.VECTOR_DIR.glob("*.cases.py")}
    assert stems == {path.name.removesuffix(".json") for path in conformance.VECTOR_DIR.glob("*.json")}
