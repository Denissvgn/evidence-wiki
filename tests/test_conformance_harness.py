"""The conformance-vector harness refuses what it should, so a green vector run means something.

These tests drive ``tests/_conformance.py`` and ``tests/_conformance_cases.py`` with a
small synthetic stem (``tests/fixtures/conformance-harness/``) whose vectors are built in
memory, so they do not depend on any shipped vector file's bytes or ids. Only the tree
isolation tests load a real shipped stem.
"""

from __future__ import annotations

import ast
import copy
import decimal
import hashlib
import importlib
import json
import re
import sys
from collections import namedtuple
from enum import IntEnum
from types import ModuleType

import pytest

from tests import _conformance as conformance
from tests import _conformance_cases as cases_api

SAMPLE_DIR = conformance.REPO_ROOT / "tests" / "fixtures" / "conformance-harness"
SAMPLE = conformance.ScriptTree("harness-sample", SAMPLE_DIR)
STEM = "_sample_stem"
NAME = f"{STEM}.json"
SHIPPED_STEM = "_computation_expression"
PLAIN = ModuleType("plain_values")


def sample_module() -> ModuleType:
    return conformance.target_module(SAMPLE, STEM)


def sample_cases() -> cases_api.Cases:
    return cases_api.load_cases(STEM, SAMPLE_DIR / f"{STEM}.cases.py")


def sample_document() -> dict:
    cases, module, source = sample_cases(), sample_module(), SAMPLE.source(STEM)
    vectors = []
    for case in cases.cases:
        vector, problems = cases_api.build_vector(case, module, source)
        assert problems == []
        vectors.append(vector)
    return {"format": conformance.FORMAT, "format_version": conformance.FORMAT_VERSION, "stem": STEM,
            "module": cases.module, "ledger": [], "vectors": vectors, "surface": cases_api.surface_record(cases),
            "capture": {"commit": "0" * 40, "tree": "1" * 40, "python": "3.14.0", "implementation": "cpython",
                        "source": f"tests/fixtures/conformance-harness/{STEM}.py",
                        "source_sha256": hashlib.sha256(source.encode()).hexdigest()}}


def sample_bytes() -> bytes:
    return conformance.render_file(sample_document())


def vector(document: dict, vector_id: str) -> dict:
    return next(item for item in document["vectors"] if item["id"] == vector_id)


def refused(raw: bytes, pattern: str) -> None:
    with pytest.raises(conformance.VectorFormatError, match=pattern):
        conformance.parse_document(raw, name=NAME)


def refused_document(change, pattern: str) -> None:
    changed = sample_document()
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
    ({"$set": [1, True]}, "stay distinct"),
    ({"$dict": [[1, "a"], [True, "b"]]}, "stay distinct"),
    ({"$dict": [[{"$float": "1.0"}, "a"], [1, "b"]]}, "stay distinct"),
    ({"$dict": [[1, 2], [1, 3]]}, "unique keys"),
    ({"$dict": [[[1], 2]]}, "hashable"),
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


def test_stem_objects_list_every_field_including_non_init_ones():
    module = sample_module()
    full = conformance.encode(module.Counter(2), module)
    assert [field for field, _ in full["$object"][1]] == ["count", "note"]
    assert conformance.canonical(conformance.encode(conformance.decode(full, module), module)) == \
        conformance.canonical(full)
    with pytest.raises(conformance.VectorFormatError, match="every field"):
        conformance.decode({"$object": ["Counter", [["count", 2]]]}, module)
    with pytest.raises(conformance.VectorFormatError, match="no dataclass"):
        conformance.decode({"$object": ["Missing", []]}, module)


# ------------------------------------------------------------------------- file format

def test_sample_document_parses():
    assert conformance.parse_document(sample_bytes(), name=NAME)["vectors"]


@pytest.mark.parametrize("old,new,pattern", [
    (b'"format_version": 2,\n', b'"format_version": 2,\n"format_version": 2,\n', "duplicate key"),
    (b'{"$object": [', b'{"$objekt": [', "unknown tag"),
    (b'"expect": {"value": 3}', b'"expect": {"value": 3.0}', "floats are spelled"),
    (b'"expect": {"value": 3}', b'"expect": {"value": NaN}', "JSON constant NaN"),
    (b'"expect": {"value": 3}', b'"expect": {"value": ' + b"9" * 5000 + b"}", "not a readable vector file"),
    (b'"expect": {"value": 3}', b'"expect": {"value": ' + b"[" * 3000 + b"]" * 3000 + b"}",
     "not a readable vector file"),
    (b'"format_version": 2,', b'"format_version":  2,', "layout the capture tool writes"),
    (b'"format_version": 2,', b'"format_version":\t2,', "byte 0x09"),
    (b'"stem": "_sample_stem"', '"stem": "_sample_stém"'.encode(), "byte 0xc3"),
], ids=["duplicate-key", "unknown-tag", "float", "nan", "long-int", "deep", "layout", "tab", "non-ascii"])
def test_file_level_corruption_is_refused(old, new, pattern):
    raw = sample_bytes()
    assert old in raw
    refused(raw.replace(old, new, 1), pattern)


def test_crlf_rewrite_is_refused_and_lf_restores_the_exact_bytes():
    raw = sample_bytes()
    refused(raw.replace(b"\n", b"\r\n"), "CRLF rewrite")
    # ``* text=auto eol=lf`` turns CRLF back into LF on commit and checkout: the file is
    # ASCII with no CR of its own, so that normalisation reproduces it byte for byte.
    assert b"\r" not in raw and raw.replace(b"\n", b"\r\n").replace(b"\r\n", b"\n") == raw


def test_gitattributes_still_normalise_vector_files_to_lf():
    lines = (conformance.REPO_ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines()
    assert "* text=auto eol=lf" in lines
    assert not [line for line in lines if "core-conformance" in line or line.startswith("*.json")]


def _refusal(document: dict) -> dict:
    return vector(document, "double:text")


def _value(document: dict) -> dict:
    return vector(document, "double:two")


@pytest.mark.parametrize("change,pattern", [
    (lambda d: _value(d).update(note="x"), r"unknown fields \['note'\]"),
    (lambda d: _value(d).pop("guard"), r"missing fields \['guard'\]"),
    (lambda d: d.update(extra=1), r"unknown fields \['extra'\]"),
    (lambda d: d["capture"].pop("tree"), r"missing fields \['tree'\]"),
    (lambda d: d["capture"].update(commit="HEAD"), "capture.commit: malformed"),
    (lambda d: d.update(vectors=[]), "non-empty list"),
    (lambda d: _value(d).update(kind="lambda"), "is not one of"),
    (lambda d: _value(d).update(id="other:two"), "must be"),
    (lambda d: _value(d).update(id="double:Two"), "must be"),
    (lambda d: _value(d).update(id="double:" + "a" * 65), "at most 64"),
    (lambda d: d["vectors"].append(copy.deepcopy(_value(d))), "duplicate id"),
    (lambda d: _refusal(d).update(guard=None), "quotes the basis source"),
    (lambda d: _refusal(d).update(guard="  "), "quotes the basis source"),
    (lambda d: _value(d).update(guard="raise SampleError"), "only a refusal vector"),
    (lambda d: _refusal(d)["expect"]["refusal"].update(mro=["builtins.ValueError", "builtins.BaseException"]),
     "mro"),
    (lambda d: _refusal(d)["expect"]["refusal"].update(**{"class": "SampleError"}), "class references"),
    (lambda d: _refusal(d)["expect"]["refusal"].pop("suppress_context"), r"missing fields \['suppress_context'\]"),
    (lambda d: _value(d)["expect"].update(refusal=None), "unknown fields"),
    (lambda d: _value(d)["expect"].update(receiver_changes=[["count", 1]]), "unknown fields"),
    (lambda d: vector(d, "Counter.bump:one")["expect"].update(receiver_changes=[]), "non-empty list"),
    (lambda d: d["surface"]["covered"].remove("double"), "not in surface.covered"),
    (lambda d: d["surface"]["excluded"].update(double="exception-class: a long enough reason"), "both covered"),
    (lambda d: d["surface"]["excluded"].update(Zzz="n/a"), "a reason of at least 12"),
    (lambda d: d["surface"]["excluded"].update(Zzz="judgement: a long enough reason"), "starts with one of"),
    (lambda d: d["surface"]["refusal_only"].update(Zzz="not covered at all here"), "not covered"),
    (lambda d: d["surface"]["covered"].reverse(), "sorted unique"),
    (lambda d: _value(d)["args"].append({"$ast": "x"}), "describes a result"),
    (lambda d: d.update(stem="_other"), "must name the file"),
    (lambda d: d["ledger"].append({"action": "retire", "id": "double:two", "reason": "a reason long enough",
                                   "previous_sha256": "0" * 64}), "retired in the ledger"),
    (lambda d: d["ledger"].append({"action": "rename", "id": "double:two", "reason": "a reason long enough",
                                   "previous_sha256": "0" * 64}), "retire or restate"),
])
def test_document_level_corruption_is_refused(change, pattern):
    refused_document(change, pattern)


# ------------------------------------------------------------------------- cases cross-check

def cross_check(change) -> list[str]:
    document = sample_document()
    change(document)
    return cases_api.cases_problems(document, sample_cases(), sample_module())


def test_the_sample_document_matches_its_cases():
    assert cross_check(lambda d: None) == []


def test_a_pasted_value_where_a_refusal_was_declared_is_caught():
    def paste(document):
        _refusal(document)["expect"] = {"value": 4}
        _refusal(document)["guard"] = None
    assert any("declared a refusal" in item for item in cross_check(paste))


def test_a_reworded_refusal_message_is_caught():
    def reword(document):
        _refusal(document)["expect"]["refusal"]["message"] = "sample_other"
    assert any("declared stem.SampleError 'sample_int_required'" in item for item in cross_check(reword))


def test_changed_inputs_or_guard_are_caught():
    assert any("inputs or guard" in item for item in cross_check(lambda d: _value(d).update(args=[3])))
    assert any("inputs or guard" in item for item in cross_check(lambda d: _refusal(d).update(guard="if type(")))


def test_a_dropped_or_extra_vector_is_caught():
    assert any("missing ['double:two']" in item
               for item in cross_check(lambda d: d["vectors"].remove(_value(d))))
    assert any("surface" in item for item in cross_check(lambda d: d["surface"]["covered"].append("zzz")))


# ------------------------------------------------------------------------- capture-time refusals

def test_a_refusal_raised_before_the_stem_runs_is_not_a_vector():
    cases = cases_api.Cases(STEM, module="tests/test_conformance_harness.py")
    cases.refusal("double", "missing-argument", raises="builtins.TypeError",
                  message="double() missing 1 required positional argument: 'value'",
                  guard="if type(value) is not int:")
    _, problems = cases_api.build_vector(cases.cases[0], sample_module(), SAMPLE.source(STEM))
    assert problems == ["double:missing-argument: the refusal was raised before the stem ran "
                        "(a call error, not stem behaviour)"]


def test_a_guard_that_is_not_in_the_source_is_refused():
    cases = cases_api.Cases(STEM, module="tests/test_conformance_harness.py")
    cases.refusal("double", "paraphrased-guard", args=["2"], raises="stem.SampleError",
                  message="sample_int_required", guard="double: value must be an int")
    _, problems = cases_api.build_vector(cases.cases[0], sample_module(), SAMPLE.source(STEM))
    assert problems == ["double:paraphrased-guard: guard 'double: value must be an int' is not verbatim in the "
                        "basis source"]


def test_declared_intent_must_match_the_outcome():
    cases = cases_api.Cases(STEM, module="tests/test_conformance_harness.py")
    cases.value("double", "declared-value", args=["2"])
    _, problems = cases_api.build_vector(cases.cases[0], sample_module(), SAMPLE.source(STEM))
    assert problems == ["double:declared-value: declared a value but the outcome is a refusal stem.SampleError "
                        "'sample_int_required'"]


def test_exclusion_reasons_need_a_known_category():
    cases = cases_api.Cases(STEM, module="tests/test_conformance_harness.py")
    with pytest.raises(conformance.VectorFormatError, match="a reason of at least 12"):
        cases.exclude("double", "n/a")
    with pytest.raises(conformance.VectorFormatError, match="starts with one of"):
        cases.exclude("double", "not applicable to this stem at all")


def test_guards_are_checked_against_source():
    document = sample_document()
    assert conformance.guard_problems(document, SAMPLE.source(STEM)) == []
    source = SAMPLE.source(STEM).replace('raise SampleError("sample_limit")', "pass")
    assert conformance.guard_problems(document, source) == [
        "Counter.bump:over-limit: guard 'raise SampleError(\"sample_limit\")' is not verbatim in the stem source"]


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


def surface(document=None, source="unchanged", module=None) -> list[str]:
    return conformance.surface_problems(document or sample_document(),
                                        SAMPLE.source(STEM) if source == "unchanged" else source,
                                        module or sample_module())


def test_function_list_matches_the_sample_stem():
    assert surface() == []


def test_a_new_public_function_without_vectors_fails_the_guard():
    source = SAMPLE.source(STEM) + "\n\ndef added_helper(value):\n    return value\n"
    assert surface(source=source) == ["public added_helper is neither covered by a vector nor excluded with a reason"]


def test_a_listed_name_the_stem_no_longer_provides_fails_the_guard():
    module = ModuleType("shrunk")
    module.__dict__.update({key: item for key, item in vars(sample_module()).items() if key != "append_one"})
    assert "listed append_one is not provided by the stem" in surface(module=module)


def test_a_re_exporting_stem_satisfies_listed_names():
    module = ModuleType("reexport")
    module.__dict__.update(vars(sample_module()))
    source = "from elsewhere import LIMIT, SampleError, Counter, Plain, double, append_one, explain, hidden\n"
    assert surface(source=source, module=module) == []


def test_without_source_only_the_listed_half_runs():
    assert surface(source=None) == []
    module = ModuleType("shrunk")
    module.__dict__.update({key: item for key, item in vars(sample_module()).items() if key != "double"})
    assert "listed double is not provided by the stem" in surface(source=None, module=module)


def test_a_listed_function_with_zero_vectors_fails_the_guard():
    document = sample_document()
    document["vectors"] = [item for item in document["vectors"] if item["target"] != "append_one"]
    assert surface(document) == ["covered append_one has zero vectors"]


def test_a_callable_covered_only_by_refusals_fails_the_guard():
    document = sample_document()
    document["vectors"] = [item for item in document["vectors"] if item["id"] != "double:two"]
    assert surface(document) == ["covered double has no value vector; add one or declare it refusal-only with a "
                                 "reason"]


def test_covered_through_must_name_a_covered_target():
    document = sample_document()
    document["surface"]["excluded"]["Plain.run"] = "covered-through: something somewhere else entirely"
    assert surface(document) == ["excluded Plain.run: 'covered-through' must name a covered target"]


def test_a_vector_of_the_wrong_kind_fails_the_guard():
    document = sample_document()
    vector(document, "LIMIT:value")["kind"] = "call"
    assert "LIMIT is a constant but has ['call'] vectors" in surface(document)


# ------------------------------------------------------------------------- runner

def run(target: str, *args, receiver=None, kind="call", module=None) -> dict:
    module = module or sample_module()
    return conformance.run_vector(module, {"id": f"{target}:x", "kind": kind, "target": target,
                                           "receiver": receiver, "args": [conformance.encode(a, module) for a in args],
                                           "kwargs": {}, "guard": None, "expect": None})


def test_argument_mutation_is_observed():
    assert run("append_one", []) == {"value": None, "args_after": [[1]]}


def test_receiver_state_is_recorded_only_when_it_changes():
    receiver = {"args": [], "kwargs": {"count": 2}}
    assert run("Counter.peek", receiver=receiver, kind="method") == {"value": 2}
    bumped = run("Counter.bump", receiver=receiver, kind="method")
    assert bumped == {"value": 3, "receiver_changes": [["count", 3]]}


def test_a_non_dataclass_receiver_gives_a_clean_error():
    with pytest.raises(conformance.VectorFormatError, match="not a dataclass"):
        run("Plain.run", receiver={"args": [], "kwargs": {}}, kind="method")


def test_exception_chaining_is_recorded():
    refusal = run("explain", "b")["refusal"]
    assert (refusal["cause"], refusal["context"], refusal["suppress_context"]) == (None, "builtins.KeyError", True)


def test_class_references_name_builtins_stem_and_private_classes():
    module = sample_module()
    assert run("hidden")["refusal"]["class"] == "stem-private.hidden.<locals>.Hidden"
    assert run("double", "2")["refusal"]["mro"] == ["stem.SampleError", "builtins.ValueError", "builtins.Exception",
                                                    "builtins.BaseException"]
    shadow = ModuleType("shadow")
    shadow.ValueError = type("ValueError", (Exception,), {"__module__": "shadow"})
    assert conformance.class_ref(shadow.ValueError, shadow) == "stem.ValueError"
    assert conformance.class_ref(ValueError, module) == "builtins.ValueError"
    assert conformance.class_ref(decimal.Inexact, module) == "decimal.Inexact"


def test_module_aliases_keep_a_moved_class_identity(monkeypatch):
    moved = type("Refusal", (Exception,), {"__module__": "library.errors"})
    monkeypatch.setitem(conformance.MODULE_ALIASES, "library.errors", "_script_errors")
    assert conformance.class_ref(moved, sample_module()) == "_script_errors.Refusal"


def test_vectors_ignore_the_ambient_and_default_decimal_context(monkeypatch):
    monkeypatch.setattr(decimal.DefaultContext, "prec", 5)
    assert conformance.fresh_context().prec == 28
    module = conformance.target_module(conformance.TARGETS[0], SHIPPED_STEM)
    probe = {"id": "decimal_text:x", "kind": "call", "target": "decimal_text", "receiver": None,
             "args": [{"$decimal": "1.23456789"}], "kwargs": {}, "guard": None, "expect": None}
    with decimal.localcontext() as ambient:
        ambient.prec = 1
        assert conformance.run_vector(module, probe) == {"value": "1.23456789"}


def test_differences_are_readable_paths_not_a_line_to_paste():
    long = "x" * 16000
    found = conformance.differences({"value": long + "a"}, {"value": long + "b"})
    assert found == [f"expect.value: strings differ at character 16000 of 16001/16001: expected "
                     f"{('x' * 30 + 'a')!r}, observed {('x' * 30 + 'b')!r}"]
    found = conformance.differences({"value": {"$decimal": "1"}}, {"refusal": {"class": "stem.E"}})
    assert found == ['expect.refusal: expected nothing, observed {"class": "stem.E"}',
                     'expect.value: expected {"$decimal": "1"}, observed nothing']


# ------------------------------------------------------------------------- history

def line_hash(raw: bytes, vector_id: str) -> str:
    return hashlib.sha256(conformance.vector_lines(raw)[vector_id].encode("ascii")).hexdigest()


def edited(change) -> bytes:
    document = sample_document()
    change(document)
    return conformance.render_file(document)


def test_unchanged_and_added_vectors_keep_history():
    base = sample_bytes()
    assert conformance.history_problems(base, base) == []
    smaller = edited(lambda d: d["vectors"].remove(vector(d, "double:two")))
    assert conformance.history_problems(smaller, base) == []


def test_a_changed_or_removed_committed_vector_needs_a_ledger_entry():
    base = sample_bytes()
    changed = edited(lambda d: vector(d, "double:two")["expect"].update(value=5))
    assert conformance.history_problems(base, changed) == [
        "double:two: changed without a retire or restate entry in the ledger"]
    removed = edited(lambda d: d["vectors"].remove(vector(d, "double:two")))
    assert conformance.history_problems(base, removed) == [
        "double:two: removed without a retire or restate entry in the ledger"]


def test_ledger_entries_admit_exactly_the_change_they_record():
    base = sample_bytes()
    digest = line_hash(base, "double:two")
    restate = {"action": "restate", "id": "double:two", "reason": "a deliberate correction", "previous_sha256": digest}

    def restated(document):
        vector(document, "double:two")["expect"].update(value=5)
        document["ledger"].append(restate)
    assert conformance.history_problems(base, edited(restated)) == []

    def retired(document):
        document["vectors"].remove(vector(document, "double:two"))
        document["ledger"].append(dict(restate, action="retire"))
    assert conformance.history_problems(base, edited(retired)) == []

    def wrong_hash(document):
        restated(document)
        document["ledger"][-1]["previous_sha256"] = "0" * 64
    assert conformance.history_problems(base, edited(wrong_hash))[0].startswith("double:two: changed without")


def test_committed_ledger_entries_are_permanent():
    entry = {"action": "restate", "id": "double:two", "reason": "a deliberate correction",
             "previous_sha256": "0" * 64}
    base = edited(lambda d: d["ledger"].append(entry))
    assert "ledger entries already on the default branch were changed or removed; they are permanent" in \
        conformance.history_problems(base, sample_bytes())


# ------------------------------------------------------------------------- trees

def test_each_tree_loads_its_own_module_without_leaking_a_bare_stem():
    modules = [conformance.target_module(target, SHIPPED_STEM) for target in conformance.TARGETS]
    assert len({id(module) for module in modules}) == len(modules)
    assert len({id(module.ComputationInvalid) for module in modules}) == len(modules)
    for target, module in zip(conformance.TARGETS, modules, strict=True):
        assert module.__file__ == str((target.directory / f"{SHIPPED_STEM}.py").resolve())
    # Other suites may bind the bare stem by loading a sibling directly; ours never do.
    assert all(sys.modules.get(SHIPPED_STEM) is not module for module in modules)


def test_a_refusal_raised_by_another_tree_does_not_match():
    first, second = (conformance.target_module(target, SHIPPED_STEM) for target in conformance.TARGETS[:2])
    own = conformance.describe_refusal(second.ComputationInvalid("x"), second)
    foreign = conformance.describe_refusal(first.ComputationInvalid("x"), second)
    assert own["class"] == "stem.ComputationInvalid" and foreign["class"] != own["class"]


def test_a_failing_vector_names_tree_stem_and_vector():
    probe = {"id": "MAX_DIGITS:value", "kind": "constant", "target": "MAX_DIGITS", "receiver": None, "args": [],
             "kwargs": {}, "guard": None, "expect": {"value": 129}}
    check = conformance.VectorCheck(conformance.TARGETS[1], SHIPPED_STEM, probe)
    with pytest.raises(AssertionError, match=re.escape(f"{conformance.TARGETS[1].name}/{SHIPPED_STEM}/MAX_DIGITS:value")):
        check.check()


# ------------------------------------------------------------------------- capture stays out of tests

def test_capture_cannot_be_imported_inside_pytest():
    with pytest.raises(RuntimeError, match="never runs inside pytest"):
        importlib.import_module("tests._conformance_capture")
    assert "tests._conformance_capture" not in sys.modules


def _imports(path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
    return names


def test_the_checking_path_never_reaches_the_capture_tool():
    root = conformance.REPO_ROOT / "tests"
    paths = [root / "_conformance.py", root / "_conformance_cases.py", *sorted(root.glob("test_core_conformance*.py")),
             *sorted(conformance.VECTOR_DIR.glob("*.cases.py"))]
    for path in paths:
        assert not [name for name in _imports(path) if "capture" in name], path.name


# ------------------------------------------------------------------------- ownership and history of shipped files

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


def test_no_vector_file_on_the_default_branch_was_deleted():
    base, reference = conformance.history_base()
    if base is None:
        pytest.skip(f"history not checked: {reference}")
    present = {path.name for path in conformance.VECTOR_DIR.glob("*.json")}
    missing = sorted(set(conformance.committed_vector_names(base)) - present)
    assert not missing, f"vector files on {reference} were deleted: {missing}; retire vectors instead"


def test_json_reader_limits_are_what_the_codec_assumes():
    assert len(str(2**conformance.JSON_INT_BITS)) < sys.get_int_max_str_digits()
    with pytest.raises(ValueError):
        json.loads("9" * 5000)
