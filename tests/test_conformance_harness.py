"""The conformance-vector harness refuses what it should, so a green vector run means something.

These tests drive the harness (``tests/_conformance.py``, ``_conformance_cases.py``,
``_conformance_basis.py`` and the binding logic of ``_conformance_capture.py``) with a
small synthetic stem (``tests/fixtures/conformance-harness/``). Its vectors are built in
memory, and the binding tests commit it to a scratch git repository, so nothing here
depends on a shipped vector file's bytes or ids. Only the tree isolation tests load a
real shipped stem, and only the last section reads the shipped vector files.
"""

from __future__ import annotations

import ast
import copy
import ctypes
import datetime
import decimal
import hashlib
import importlib.metadata
import importlib.resources
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import typing
import warnings
import zoneinfo
from collections import namedtuple
from enum import IntEnum
from pathlib import Path, PurePosixPath, PureWindowsPath
from types import ModuleType

import pytest

from tests import _conformance as conformance
from tests import _conformance_basis as basis
from tests import _conformance_capture as capture
from tests import _conformance_cases as cases_api
from tests._script_loader import load_isolated_module

SAMPLE_DIR = conformance.REPO_ROOT / "tests" / "fixtures" / "conformance-harness"
SAMPLE = conformance.ScriptTree("harness-sample", SAMPLE_DIR)
STEM = "_sample_stem"
NAME = f"{STEM}.json"
SHIPPED_STEM = "_computation_expression"
PLAIN = ModuleType("plain_values")
ERROR = "stem.SampleError"


def sample_module() -> ModuleType:
    return conformance.target_module(SAMPLE, STEM)


def sample_cases() -> cases_api.Cases:
    return cases_api.load_cases(STEM, SAMPLE_DIR / f"{STEM}.cases.py")


def document_for(cases: cases_api.Cases, module, source: str) -> dict:
    """A document for ``cases``. ``module`` is the stem, or a function that loads it afresh."""
    fresh = module if callable(module) else (lambda: module)
    built = fresh()
    vectors = []
    for case in cases.cases:
        vector, problems = cases_api.build_vector(case, built)
        assert problems == []
        vectors.append(vector)
    coverage, problems = basis.coverage_record(vectors, cases.excluded, cases.unreached_lines, source, fresh)
    assert problems == []
    return {"format": conformance.FORMAT, "format_version": conformance.FORMAT_VERSION, "stem": cases.stem,
            "module": cases.module, "ledger": [], "vectors": vectors, "surface": cases_api.surface_record(cases),
            "coverage": coverage,
            "capture": {"commit": "0" * 40, "tree": "1" * 40, "python": "3.14.0", "implementation": "cpython",
                        "dependencies": [], "pinned": dict(conformance.PINNED), "source": f"tests/fixtures/conformance-harness/{cases.stem}.py",
                        "source_sha256": hashlib.sha256(source.encode()).hexdigest()}}


def sample_fresh() -> ModuleType:
    return SAMPLE.fresh(STEM)


def sample_document() -> dict:
    return document_for(sample_cases(), sample_fresh, SAMPLE.source(STEM))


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
    0, -7, True, False, None, "", "a\r\nb\tcé \ud800\U0001f600", 1.5, -0.0, float("nan"), float("-inf"),
    decimal.Decimal("1.0"), decimal.Decimal("1.00"), decimal.Decimal("-0"), decimal.Decimal("1E+2"),
    decimal.Decimal("NaN"), decimal.Decimal("sNaN"), decimal.Decimal("-Infinity"), b"\x00\r\n\xff", bytearray(b"x"),
    (1, (2,)), [1, [2]], {"b": 1, 1: (2,), (3,): None}, {3, 1, 2}, frozenset({"x", "y"}), 10**5000, -(10**5000),
    PurePosixPath("a/b.txt"), Path("/abs/é"), PureWindowsPath("C:/x/y"), datetime.date(2024, 2, 29),
    datetime.datetime(2024, 2, 29, 23, 59, 59, 123456),
    datetime.datetime(2024, 1, 1, tzinfo=datetime.timezone.utc),
    datetime.datetime(2024, 1, 1, 12, tzinfo=datetime.timezone(datetime.timedelta(hours=-5, minutes=-30))),
    ValueError("plain"), KeyError("k", 2), [OSError(2, "gone")],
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


@pytest.mark.parametrize("value", [
    Small.ONE, namedtuple("Pair", "a b")(1, 2), object(), 1j, datetime.time(1), datetime.timedelta(1), re,
    datetime.datetime(2024, 1, 1, tzinfo=datetime.timezone(datetime.timedelta(hours=1), "CET")),
    datetime.datetime(2024, 10, 27, 1, 30, fold=1), ValueError("carries", object()),
], ids=["int-subclass", "namedtuple", "object", "complex", "time", "timedelta", "module", "named-zone", "fold",
        "exception-with-unencodable-argument"])
def test_values_without_a_lossless_encoding_are_refused(value):
    with pytest.raises(conformance.Unencodable):
        conformance.encode(value, PLAIN)


def test_an_exception_instance_is_recorded_like_a_refusal_and_rebuilt_as_an_argument():
    error = ValueError("bad", 3)
    error.code = "E1"
    error.add_note("seen twice")
    encoded = conformance.encode(error, PLAIN)
    assert encoded == {"$exception": {
        "class": "builtins.ValueError", "mro": ["builtins.ValueError", "builtins.Exception", "builtins.BaseException"],
        "args": ["bad", 3], "message": "('bad', 3)", "attributes": [["code", "E1"]], "notes": ["seen twice"],
        "cause": None, "context": None, "suppress_context": False}}
    rebuilt = conformance.decode(encoded, PLAIN)
    assert type(rebuilt) is ValueError and rebuilt.args == ("bad", 3) and rebuilt.code == "E1"
    assert rebuilt.__notes__ == ["seen twice"]
    module = sample_module()
    stem_error = conformance.decode(conformance.encode(module.SampleError("sample_limit", {"limit": 3}), module),
                                    module)
    assert type(stem_error) is module.SampleError and stem_error.detail == {"limit": 3}
    chained = dict(encoded["$exception"], context="builtins.KeyError")
    with pytest.raises(conformance.VectorFormatError, match="has no cause and no context"):
        conformance.decode({"$exception": chained}, PLAIN)
    foreign = dict(encoded["$exception"], **{"class": "decimal.Inexact"},
                   mro=["decimal.Inexact", "builtins.BaseException"])
    with pytest.raises(conformance.VectorFormatError, match="is not an exception class of builtins or the stem"):
        conformance.decode({"$exception": foreign}, PLAIN)


def test_a_yaml_mark_is_recorded_by_position_and_only_as_a_result():
    yaml = pytest.importorskip("yaml")
    with pytest.raises(yaml.YAMLError) as failure:
        yaml.load("a: [1", Loader=yaml.SafeLoader)
    record = conformance.encode(failure.value, PLAIN)["$exception"]
    assert record["class"] == "yaml.parser.ParserError"
    assert dict(record["attributes"])["problem_mark"] == {"$mark": ["<unicode string>", 5, 0, 5]}
    conformance.check_value({"$exception": record}, "value", output=True)
    with pytest.raises(conformance.VectorFormatError, match=r"\$mark describes a result"):
        conformance.check_value({"$exception": record}, "value", output=False)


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
    ({"$path": ["Path", "a"]}, "one of"),
    ({"$path": ["PurePosixPath", "a//b/"]}, "the path's own spelling"),
    ({"$date": "2024-2-9"}, "ISO 8601 text as isoformat"),
    ({"$datetime": "2024-02-09 10:00:00"}, "ISO 8601 text as isoformat"),
    ({"$exception": {"class": "builtins.ValueError"}}, "missing fields"),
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
    (b'"format_version": 6,\n', b'"format_version": 6,\n"format_version": 6,\n', "duplicate key"),
    (b'{"$object": [', b'{"$objekt": [', "unknown tag"),
    (b'"expect": {"value": 3}', b'"expect": {"value": 3.0}', "floats are spelled"),
    (b'"expect": {"value": 3}', b'"expect": {"value": NaN}', "JSON constant NaN"),
    (b'"expect": {"value": 3}', b'"expect": {"value": ' + b"9" * 5000 + b"}", "not a readable vector file"),
    (b'"expect": {"value": 3}', b'"expect": {"value": ' + b"[" * 100_000 + b"]" * 100_000 + b"}",
     "not a readable vector file: more than 1600 JSON brackets are open at once"),
    (b'"expect": {"value": 3}', b'"expect": {"value": ' + b"[" * 1_600 + b"]" * 1_600 + b"}",
     "not a readable vector file: more than 1600 JSON brackets are open at once"),
    (b'"expect": {"value": 3}', b'"expect": {"value": ' + b"[" * 1_500 + b"]" * 1_500 + b"}",
     r"vectors\[0\]\.expect\.value\[0\]\S{0,40}\.\.\.: nested more than 200 containers deep"),
    (b'"expect": {"value": 3}', b'"expect": {"value": ' + b"[" * 201 + b"]" * 201 + b"}",
     r"vectors\[0\]\.expect\.value\[0\]\S{0,40}\.\.\.: nested more than 200 containers deep"),
    (b'"format_version": 6,', b'"format_version":  6,', "layout the capture tool writes"),
    (b'"ledger": [\n],', b'"ledger": [],', "layout the capture tool writes"),
    (b'"format_version": 6,', b'"format_version":\t6,', "byte 0x09"),
    (b'"stem": "_sample_stem"', '"stem": "_sample_stém"'.encode(), "byte 0xc3"),
], ids=["duplicate-key", "unknown-tag", "float", "nan", "long-int", "unreadably-deep", "one-bracket-too-deep",
        "as-deep-as-a-file-is-read", "deeper-than-the-limit",
        "layout", "ledger-on-one-line", "tab", "non-ascii"])
def test_file_level_corruption_is_refused(old, new, pattern):
    raw = sample_bytes()
    assert old in raw
    refused(raw.replace(old, new, 1), pattern)


def test_brackets_are_counted_outside_strings_and_whatever_the_parser_would_say():
    assert conformance.json_nesting(b'{"a": [1, {"b": []}], "c": "[[[[\\"[[[{{{"}') == 4
    assert conformance.json_nesting(b"") == 0 and conformance.json_nesting(b"]]][[") == 0
    assert conformance.json_nesting(b"[" * 5_000_000) == 5_000_000  # counted, never recursed into
    # A file this deep is refused before the parser sees it, so a parser that would read it changes nothing.
    raw = sample_bytes().replace(b'"expect": {"value": 3}', b'"expect": {"value": ' + b"[" * 1_600 + b"]" * 1_600 + b"}")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(conformance.json, "loads", lambda *args, **kwargs: pytest.fail("the parser was asked"))
        refused(raw, "not a readable vector file: more than 1600 JSON brackets")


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


LEDGER_ENTRY = {"action": "restate", "id": "double:two", "reason": "a reason long enough", "previous_sha256": "0" * 64}


@pytest.mark.parametrize("change,pattern", [
    (lambda d: _value(d).update(note="x"), r"unknown fields \['note'\]"),
    (lambda d: _value(d).pop("guards"), r"missing fields \['guards'\]"),
    (lambda d: d.update(extra=1), r"unknown fields \['extra'\]"),
    (lambda d: d["capture"].pop("tree"), r"missing fields \['tree'\]"),
    (lambda d: d["capture"].update(commit="HEAD"), "capture.commit: malformed"),
    (lambda d: d.update(vectors=[]), "non-empty list"),
    (lambda d: d.update(module="tests/test_core_conformance_other.py"), "the family module of _sample_stem"),
    (lambda d: _value(d).update(kind="lambda"), "is not one of"),
    (lambda d: _value(d).update(id="other:two"), "must be"),
    (lambda d: _value(d).update(id="double:Two"), "must be"),
    (lambda d: _value(d).update(id="double:" + "a" * 65), "at most 64"),
    (lambda d: d["vectors"].append(copy.deepcopy(_value(d))), "duplicate id"),
    (lambda d: _refusal(d).update(guards=[]), "names the basis source that refuses"),
    (lambda d: _refusal(d).update(guards=[["  ", None]]), "without surrounding whitespace"),
    (lambda d: _refusal(d).update(guards=[["type(value)", 0]]), "a count from 1"),
    (lambda d: _refusal(d).update(guards=[["type(value)", 1], ["type(value)", 1]]), "named twice among guards"),
    (lambda d: _refusal(d).update(backstops=[["type(value) is not int", 1]]), "named twice among guards, backstops"),
    (lambda d: _refusal(d).pop("backstops"), r"missing fields \['backstops'\]"),
    (lambda d: _refusal(d).update(beyond="stateful: a reason long enough"), "starts with one of"),
    (lambda d: _refusal(d).update(beyond="effectful: reads a file", backstops=[["value * 2", None]]),
     "a backstop is shown by removing the guard"),
    (lambda d: _value(d).update(beyond="effectful: reads a file"), "only a refusal vector"),
    (lambda d: _value(d).update(kwargs={"value": 2}), "in the order the arguments are passed"),
    (lambda d: _value(d).update(kwargs=[["not valid", 2]]), "each name an identifier"),
    (lambda d: _value(d).update(kwargs=[["a", 1], ["a", 2]]), "none twice"),
    (lambda d: _refusal(d).update(guards="type(value) is not int"), r"a list of \[fragment, occurrence\]"),
    (lambda d: _value(d).update(guards=[["value * 2", None]]), "only a refusal vector"),
    (lambda d: _value(d).update(setup=[["value * 2", None, "a reason long enough"]]), "only a refusal vector"),
    (lambda d: _refusal(d).pop("setup"), r"missing fields \['setup'\]"),
    (lambda d: _refusal(d).update(setup=[["return value * 2", None, "short"]]), "a reason of at least 12"),
    (lambda d: _refusal(d).update(setup=[["return value * 2", None]]), r"\[fragment, occurrence, reason\]"),
    (lambda d: _refusal(d).update(setup=[["type(value) is not int", 1, "a reason long enough"]]),
     "named twice among guards, backstops and setup"),
    (lambda d: d["capture"].update(dependencies=[["b", "1"], ["a", "2"]]), "capture.dependencies"),
    (lambda d: d["capture"].pop("dependencies"), r"missing fields \['dependencies'\]"),
    (lambda d: d["capture"].update(pinned={"int_max_str_digits": 9999, "recursion_limit": 1000}), "capture.pinned"),
    (lambda d: d["surface"]["excluded"].update(Zzz="defined-in: Not A Stem"), "the stem that defines the name"),
    (lambda d: _refusal(d)["expect"]["refusal"].update(mro=["builtins.ValueError", "builtins.BaseException"]),
     "mro"),
    (lambda d: _refusal(d)["expect"]["refusal"].update(**{"class": "SampleError"}), "class references"),
    (lambda d: _refusal(d)["expect"]["refusal"].pop("suppress_context"), r"missing fields \['suppress_context'\]"),
    (lambda d: _refusal(d)["expect"]["refusal"].pop("attributes"), r"missing fields \['attributes'\]"),
    (lambda d: _refusal(d)["expect"]["refusal"].update(attributes=[["b", 1], ["a", 2]]), "sorted by name"),
    (lambda d: _refusal(d)["expect"]["refusal"].update(notes={"$nope": 1}), "unknown tag"),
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
    (lambda d: d["coverage"].update(executed=d["coverage"]["executed"] + 1), "executed or declared unreached"),
    (lambda d: d["coverage"].update(unreached=[]), "executed or declared unreached"),
    (lambda d: d["coverage"]["unreached"][0].update(reason="judgement: a long enough reason"), "starts with one of"),
    (lambda d: d["coverage"]["unreached"][0].update(lines=[]), "the statement lines"),
    (lambda d: d["ledger"].append(dict(LEDGER_ENTRY, action="retire")), "retired in the ledger"),
    (lambda d: d["ledger"].append(dict(LEDGER_ENTRY, action="rename")), "retire or restate"),
    (lambda d: d["ledger"].append(dict(LEDGER_ENTRY, id="double:gone")), "the vector is absent"),
    (lambda d: d["ledger"].append(dict(LEDGER_ENTRY, previous_sha256=conformance.vector_sha256(_value(d)))),
     "still the line the entry replaced"),
    (lambda d: d["ledger"].extend([LEDGER_ENTRY, LEDGER_ENTRY]), "two entries replace the same line"),
])
def test_document_level_corruption_is_refused(change, pattern):
    refused_document(change, pattern)


def test_the_ledger_is_one_entry_per_line():
    document = sample_document()
    document["ledger"] = [LEDGER_ENTRY, dict(LEDGER_ENTRY, id="double:text", previous_sha256="1" * 64)]
    raw = conformance.render_file(document)
    assert conformance.ledger_of(raw) == document["ledger"]
    assert len(conformance.section_lines(raw, "ledger")) == 2
    assert conformance.parse_document(raw, name=NAME)["ledger"] == document["ledger"]


def test_a_stem_belongs_to_the_family_module_its_name_gives():
    assert conformance.module_for("_computation_expression") == "tests/test_core_conformance_computation.py"
    assert conformance.module_for("_review_config") == "tests/test_core_conformance_review.py"
    assert conformance.module_for("slugs") == "tests/test_core_conformance_slugs.py"
    assert sample_cases().module == "tests/test_core_conformance_sample.py"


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
        _refusal(document)["guards"] = []
    assert any("declared a refusal" in item for item in cross_check(paste))


def test_a_reworded_refusal_message_is_caught():
    def reword(document):
        _refusal(document)["expect"]["refusal"]["message"] = "sample_other"
    assert any("declared stem.SampleError 'sample_int_required'" in item for item in cross_check(reword))


def test_changed_inputs_or_guards_are_caught():
    assert any("inputs or guards" in item for item in cross_check(lambda d: _value(d).update(args=[3])))
    assert any("inputs or guards" in item
               for item in cross_check(lambda d: _refusal(d).update(guards=[["value * 2", None]])))


def test_a_dropped_or_extra_vector_is_caught_and_the_message_says_what_to_do():
    problems = cross_check(lambda d: d["vectors"].remove(_value(d)))
    assert any("cases without a vector: ['double:two']" in item and "Run the capture command" in item
               for item in problems)
    assert any("surface" in item for item in cross_check(lambda d: d["surface"]["covered"].append("zzz")))


def test_changed_unreached_declarations_are_caught():
    def reword(document):
        document["coverage"]["unreached"][0]["reason"] = "unreachable: some other reason entirely"
    assert cross_check(reword) == ["coverage.unreached differs from the cases file's unreached declarations"]


def test_loading_a_cases_file_leaves_no_module_behind():
    sample_cases()
    assert f"conformance_cases_{STEM}" not in sys.modules


# ------------------------------------------------------------------------- building a vector

def new_cases() -> cases_api.Cases:
    return cases_api.Cases(STEM)


def test_a_refusal_raised_before_the_stem_runs_is_not_a_vector():
    cases = new_cases()
    cases.refusal("double", "missing-argument", raises="builtins.TypeError",
                  message="double() missing 1 required positional argument: 'value'",
                  guard=("type(value) is not int", 1))
    _, problems = cases_api.build_vector(cases.cases[0], sample_module())
    assert problems == ["double:missing-argument: the refusal was raised before the stem ran "
                        "(a call error, not stem behaviour)"]


def test_declared_intent_must_match_the_outcome():
    cases = new_cases()
    cases.value("double", "declared-value", args=["2"])
    _, problems = cases_api.build_vector(cases.cases[0], sample_module())
    assert problems == ["double:declared-value: declared a value but the outcome is a refusal stem.SampleError "
                        "'sample_int_required'"]


def test_declarations_are_checked_when_they_are_made():
    cases = new_cases()
    with pytest.raises(conformance.VectorFormatError, match="a reason of at least 12"):
        cases.exclude("double", "n/a")
    with pytest.raises(conformance.VectorFormatError, match="starts with one of"):
        cases.exclude("double", "not applicable to this stem at all")
    with pytest.raises(conformance.VectorFormatError, match="starts with one of"):
        cases.unreached("return None", "too hard to reach from here")
    with pytest.raises(ValueError, match="without surrounding whitespace"):
        cases.refusal("double", "padded", raises=ERROR, message="m", guard="value * 2\n")
    with pytest.raises(ValueError, match="a count from 1"):
        cases.refusal("double", "zeroth", raises=ERROR, message="m", guard=("value * 2", 0))
    with pytest.raises(ValueError, match="at least one guard"):
        cases.refusal("double", "unguarded", raises=ERROR, message="m", guard=[])
    with pytest.raises(ValueError, match=r"setup= is \(fragment, reason\)"):
        cases.refusal("double", "bare-setup", raises=ERROR, message="m", guard="value * 2", setup="value")
    with pytest.raises(ValueError, match="a reason of at least 12"):
        cases.refusal("double", "terse-setup", raises=ERROR, message="m", guard="value * 2", setup=("value", "x"))
    with pytest.raises(ValueError, match="named twice among guard=, backstop= and setup="):
        cases.refusal("double", "twice", raises=ERROR, message="m", guard="value * 2",
                      setup=("value * 2", "a reason long enough"))
    with pytest.raises(ValueError, match="starts with one of .'effectful'."):
        cases.refusal("double", "beyond-what", raises=ERROR, message="m", guard="value * 2",
                      beyond="it is slow to run every time")
    with pytest.raises(ValueError, match="which beyond= rules out"):
        cases.refusal("double", "both", raises=ERROR, message="m", guard="value * 2", backstop="value",
                      beyond="effectful: writes a file somewhere")
    for name in ("not valid", "1st", "", 7):
        with pytest.raises(ValueError, match="double:bad-keyword: keyword argument name .* is not an identifier"):
            cases.value("double", "bad-keyword", kwargs={name: 1})
    with pytest.raises(ValueError, match="Counter.bump:bad-receiver: keyword argument name 'a b' is not an identifier"):
        cases.value("Counter.bump", "bad-receiver", receiver=cases_api.new(**{"a b": 1}))


UNRECORDABLE_STEM = '''import re
from pathlib import Path


class PathError(ValueError):
    def __init__(self, message, path):
        super().__init__(message)
        self.path = path


class SlotError(ValueError):
    __slots__ = ("code",)

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def path_refusal(text):
    raise PathError("bad path", Path(text))


def chained_refusal(text):
    raise PathError("chained", KeyError(text))


def module_refusal(text):
    raise ValueError("module", re)


def path_value(text):
    return Path(text)


def module_value(text):
    return re


def slot_refusal(text):
    raise SlotError("slot", text)
'''


def unrecordable(tmp_path):
    (tmp_path / "_unrecordable_stem.py").write_text(UNRECORDABLE_STEM, encoding="utf-8")
    return conformance.ScriptTree("unrecordable", tmp_path).load("_unrecordable_stem")


@pytest.mark.parametrize("target,pattern", [
    ("module_refusal", r"module_refusal:x: its outcome cannot be recorded: exception argument 1: no lossless "
                       r"encoding for builtins.module\. Give the harness an encoding"),
    ("module_value", "module_value:x: its outcome cannot be recorded: no lossless encoding for builtins.module"),
])
def test_an_outcome_without_an_encoding_is_refused_under_the_case_id(tmp_path, target, pattern):
    cases = cases_api.Cases("_unrecordable_stem")
    cases.value(target, "x", args=["a"])
    built, problems = cases_api.build_vector(cases.cases[0], unrecordable(tmp_path))
    assert built is None and len(problems) == 1 and re.match(pattern, problems[0]), problems


def test_an_input_that_cannot_be_built_is_refused_under_the_case_id(tmp_path):
    cases = cases_api.Cases("_unrecordable_stem")
    cases.value("path_value", "module-input", args=[re])
    cases.value("path_value", "no-such-class", args=[cases_api.obj("Missing", value=1)])
    module = unrecordable(tmp_path)
    assert [cases_api.build_vector(case, module)[1][0].split(" (")[0] for case in cases.cases] == [
        "path_value:module-input: its inputs cannot be built or recorded",
        "path_value:no-such-class: its inputs cannot be built or recorded"]


def test_paths_and_exceptions_inside_a_refusal_are_recorded(tmp_path):
    module = unrecordable(tmp_path)
    assert run("path_refusal", "a/b", module=module)["refusal"]["attributes"] == [
        ["path", {"$path": ["PosixPath", "a/b"]}]]
    inner = run("chained_refusal", "k", module=module)["refusal"]["attributes"][0][1]["$exception"]
    assert (inner["class"], inner["args"]) == ("builtins.KeyError", ["k"])
    assert run("path_value", "a", module=module) == {"value": {"$path": ["PosixPath", "a"]}}


def test_an_outcome_that_became_unrecordable_is_a_difference_not_an_error(tmp_path):
    module = unrecordable(tmp_path)
    stored = {"id": "module_value:x", "kind": "call", "target": "module_value", "receiver": None, "args": ["a"],
              "kwargs": [], "guards": [], "backstops": [], "beyond": None, "setup": [], "expect": {"value": "a"}}
    found = conformance.observed_differences(module, stored)
    assert len(found) == 1 and found[0].startswith(
        "expect: the stem now produces an outcome that cannot be recorded (no lossless encoding for builtins.module")
    check = conformance.VectorCheck(conformance.ScriptTree("unrecordable", tmp_path), "_unrecordable_stem", stored)
    with pytest.raises(AssertionError, match="the stem now produces an outcome that cannot be recorded"):
        check.check()
    assert basis.executed(module, [stored])[0]  # tracing runs it all the same


def test_attributes_kept_in_slots_are_recorded(tmp_path):
    refusal = run("slot_refusal", "a", module=unrecordable(tmp_path))["refusal"]
    assert refusal["attributes"] == [["code", "a"]]


# ------------------------------------------------------------------------- refusal record

def test_a_refusal_records_instance_attributes_and_notes():
    refusal = vector(sample_document(), "Counter.bump:over-limit")["expect"]["refusal"]
    assert refusal["attributes"] == [["detail", {"$dict": [["limit", 3]]}]]
    assert refusal["notes"] == ["detail: {'limit': 3}"]
    plain = _refusal(sample_document())["expect"]["refusal"]
    assert (plain["attributes"], plain["notes"]) == ([["detail", None]], None)


@pytest.mark.parametrize("old,new", [
    ('raise SampleError("sample_limit", {"limit": LIMIT})', 'raise SampleError("sample_limit", {"limit": 4})'),
    ("        self.detail = detail\n", "        self.detail = None\n"),
    ("        self.detail = detail\n", ""),
    ('self.add_note(f"detail: {detail}")', "pass"),
    ('self.add_note(f"detail: {detail}")', 'self.add_note(f"detail {detail}")'),
], ids=["attribute-value", "attribute-dropped", "attribute-unset", "note-dropped", "note-reworded"])
def test_a_changed_exception_attribute_or_note_turns_a_vector_red(tmp_path, old, new):
    source = SAMPLE.source(STEM)
    assert source.count(old) == 1
    (tmp_path / f"{STEM}.py").write_text(source.replace(old, new), encoding="utf-8")
    module = conformance.ScriptTree("attribute-mutant", tmp_path).load(STEM)
    stored = vector(sample_document(), "Counter.bump:over-limit")
    assert conformance.differences(stored["expect"], conformance.run_vector(module, stored))


def test_an_exception_class_exclusion_needs_a_refusal_that_raises_it():
    document = sample_document()
    document["vectors"] = [item for item in document["vectors"]
                           if ERROR not in item["expect"].get("refusal", {}).get("mro", ())]
    problems = conformance.surface_problems(document, SAMPLE.source(STEM), sample_module())
    assert "excluded SampleError: no refusal vector raises it or a subclass, so nothing records its attributes; " \
        "add a refusal vector that raises it" in problems
    document = sample_document()
    document["surface"]["excluded"]["Plain"] = "exception-class: every refusal records it"
    assert "excluded Plain: 'exception-class' is for exception classes" in \
        conformance.surface_problems(document, SAMPLE.source(STEM), sample_module())


# ------------------------------------------------------------------------- guard sites

def site(text, occurrence=None, source=None):
    return basis.SourceIndex(source or SAMPLE.source(STEM)).site(text, occurrence)


def test_a_guard_is_one_whole_expression_or_statement_at_one_place():
    assert (site("value > LIMIT").kind, site("value > LIMIT").line) == ("expression", 48)
    assert site('raise SampleError("sample_missing") from None').kind == "statement"
    assert site("type(value) is not int", 2).line == 46
    assert site("items.append(1)").kind == "statement"


@pytest.mark.parametrize("text,occurrence,pattern", [
    ("value must be an int", None, "is not verbatim in the basis source"),
    ("raise SampleError(", None, r"occurs 6 times \(lines \[26, 40, 47, 49, 61, 103\]\); name one as"),
    ("type(value) is not int", None, "occurs 2 times"),
    ("type(value) is not int", 3, "occurs 2 times .*, not 3"),
    ("value > LIMIT", 1, "occurs once; write it without an occurrence number"),
    ("if value > LIMIT:", None, "not one whole expression or one whole statement; the largest one inside it is "
                                "'value > LIMIT'"),
    ("(value) is not int or value", None, "not one whole expression"),
    ("self.count += amount\n        if self.count > LIMIT:", None, "not one whole expression"),
    ("self.count", 1, "is an assignment target"),
], ids=["paraphrase", "ubiquitous", "ambiguous", "too-few", "needless-index", "if-header", "partial", "two-lines",
        "target"])
def test_a_fragment_that_names_no_single_guard_is_refused(text, occurrence, pattern):
    with pytest.raises(basis.BasisProblem, match=pattern):
        site(text, occurrence)


SPREAD_STEM = '''def parse(text):
    """Calls parse(text) on nothing; the docstring only spells it."""
    if not text:
        raise ValueError(
            "empty",
        )
    return int(text)  # parse(text) ends here


def double(text):
    return parse(text) * 2
'''


def test_occurrences_are_counted_as_text_and_a_statement_may_span_lines(tmp_path):
    index = basis.SourceIndex(SPREAD_STEM)
    # The definition, the docstring and the comment spell the call as well: the call itself is the fourth.
    with pytest.raises(basis.BasisProblem, match=r"occurs 4 times \(lines \[1, 2, 7, 11\]\)"):
        index.site("parse(text)", None)
    assert index.site("parse(text)", 4).kind == "expression" and index.site("parse(text)", 4).line == 11
    spread = 'raise ValueError(\n            "empty",\n        )'
    assert index.site(spread, None).kind == "statement" and index.site(spread, None).line == 4

    def declare(cases):
        cases.refusal("double", "empty", args=[""], raises="builtins.ValueError", message="empty", guard=spread)
        cases.refusal("double", "letters", args=["x"], raises="builtins.ValueError",
                      message="invalid literal for int() with base 10: 'x'", guard=("parse(text)", 4))
    assert guard_problems(tmp_path, "_spread_stem", SPREAD_STEM, declare) == []
    for slug in ("under_score", "Capital", "dot.ted", "trailing-", "é"):
        with pytest.raises(conformance.VectorFormatError, match="the slug lowercase words joined by '-'"):
            cases_api.Cases("_spread_stem").value("double", slug, args=["1"])


def test_compound_statements_and_shared_lines_are_not_guards():
    source = "def f(x):\n    if x: raise ValueError(x)\n    for item in x: pass\n    return x\n"
    with pytest.raises(basis.BasisProblem, match="shares its line with other code"):
        site("raise ValueError(x)", source=source)
    with pytest.raises(basis.BasisProblem, match="is a compound statement"):
        site("for item in x: pass", source=source)


def test_offsets_follow_characters_not_utf8_bytes():
    source = 'def f(value):\n    return "é" if value > 0 else "è"\n'
    found = site("value > 0", source=source)
    assert source[found.start:found.end] == "value > 0"


def test_guard_sites_report_each_missing_guard_once():
    document = sample_document()
    for item in document["vectors"]:
        if item["guards"]:
            item["guards"] = [["value must be an int", None]]
    assert basis.guard_site_problems(document, SAMPLE.source(STEM)) == [
        "double:text: guard 'value must be an int' is not verbatim in the basis source"]
    assert basis.guard_site_problems(sample_document(), SAMPLE.source(STEM)) == []


# ------------------------------------------------------------------------- guard removal

def removal(change=None) -> list[str]:
    document = sample_document()
    if change:
        change(document)
    return basis.guard_removal_problems(document, SAMPLE_DIR)


def test_every_sample_refusal_goes_red_without_its_guards():
    assert removal() == []
    assert not hasattr(__builtins__, basis.PROBE) and basis.PROBE not in vars(sys.modules["builtins"])


def test_instrumenting_changes_no_line_and_nests_guards():
    source = "def f(a, b):\n    if a and not b:\n        raise ValueError(a)\n    return a\n"
    index = basis.SourceIndex(source)
    sites = [index.site("a and not b", None), index.site("not b", None), index.site("raise ValueError(a)", None)]
    instrumented = basis.instrument(source, sites)
    assert instrumented.count("\n") == source.count("\n")
    probe = basis.PROBE
    assert (f"    if ({probe}.took(0, (a and ({probe}.took(1, (not b)) if {probe}.keep(1) else {probe}.constant(1)))) "
            f"if {probe}.keep(0) else {probe}.constant(0)):") in instrumented
    assert f"        if {probe}.run(2): raise ValueError(a)" in instrumented
    assert "lambda" not in instrumented  # no new scope: names bound inside a guard stay visible after it
    compile(instrumented, "instrumented", "exec")


def test_a_refusal_another_check_repeats_stays_green_and_is_reported():
    def single(document):
        vector(document, "small:negative-fraction")["backstops"] = []
    problems = removal(single)
    assert len(problems) == 1 and problems[0].startswith(
        "small:negative-fraction: still refused identically with its guard(s) removed (line 46 "
        "'type(value) is not int'): another check refuses this input the same way, now at line 47 "
        "'raise SampleError(\"sample_small_required\")'. Choose an input that only the guard refuses, or declare "
        "that check as a backstop=")


PADDED_STEM = '''def check(value):
    if (value < 1000 or value > -5) and value < 0:
        raise ValueError("negative")
    return value
'''


def test_a_guard_that_refuses_nothing_is_not_a_second_guard(tmp_path):
    def extra(document):
        vector(document, "small:over-limit")["backstops"] = [["return value", 2]]
    assert removal(extra) == ["small:over-limit: already red with its guard removed; the backstop at line 50 "
                              "'return value' refuses nothing here, so do not declare it"]

    def wrong_order(document):
        item = vector(document, "small:negative-fraction")
        item["guards"], item["backstops"] = item["backstops"], item["guards"]
    assert removal(wrong_order) == [
        "small:negative-fraction: guard at line 46 'value < 0' is not executed while the vector is refused. A check "
        "that would only refuse once the guard is gone is a backstop=, not a guard"]

    # ``value < 1000`` is on the refusal's path and holds, but with it removed the other operand still lets
    # the refusal through: it decides nothing.
    (tmp_path / "_padded_stem.py").write_text(PADDED_STEM, encoding="utf-8")
    cases = cases_api.Cases("_padded_stem")
    cases.value("check", "positive", args=[5])
    cases.refusal("check", "negative", args=[-1], raises="builtins.ValueError", message="negative",
                  guard=["value < 1000", "value < 0"])
    document = document_for(cases, conformance.ScriptTree("padded", tmp_path).load("_padded_stem"), PADDED_STEM)
    assert basis.guard_removal_problems(document, tmp_path) == [
        "check:negative: guard at line 2 'value < 1000' does not decide this refusal: the vector is still refused "
        "identically when it alone is removed"]


def test_a_guard_the_refusal_never_runs_is_reported():
    def elsewhere(document):
        vector(document, "double:text")["guards"] = [["value > LIMIT", None]]
    assert removal(elsewhere) == ["double:text: guard at line 48 'value > LIMIT' is not executed while the vector "
                                  "is refused. A check that would only refuse once the guard is gone is a "
                                  "backstop=, not a guard"]


LOOKUPS_STEM = '''def verify(root, project):
    handoff = project.get("handoff")
    signature = project.get("signature")
    return handoff, signature, len(root)
'''


def test_every_listed_guard_runs_in_the_refusing_call(tmp_path):
    message, first, second = "'list' object has no attribute 'get'", 'project.get("handoff")', \
        'project.get("signature")'

    def declared(**how):
        def declare(cases):
            cases.refusal("verify", "not-a-mapping", args=["never-opened", []], raises="builtins.AttributeError",
                          message=message, **how)
        return guard_problems(tmp_path, "_lookups_stem", LOOKUPS_STEM, declare)

    # The second lookup would raise the same error, but in this call it never runs.
    assert declared(guard=[first, second]) == [
        f"verify:not-a-mapping: guard at line 3 '{second}' is not executed while the vector is refused. A check "
        "that would only refuse once the guard is gone is a backstop=, not a guard"]
    assert declared(guard=first, backstop=second) == []
    assert declared(guard=first) == [
        f"verify:not-a-mapping: still refused identically with the raising guard at line 2 '{first}' replaced by "
        "True and by an object of no known type: another check refuses this input the same way, now at line 3 "
        "'signature = project.get(\"signature\")'. Choose an input that only the guard refuses, or declare that "
        "check as a backstop="]
    # The whole statements would do no better: skipping an assignment only leaves its name unbound.
    assert "turns red only because 'handoff', which that statement binds" in declared(
        guard=f"handoff = {first}", backstop=f"signature = {second}")[0]


RAISING_STEM = '''def check(value, table):
    if value > 3:
        raise ValueError("large")
    return table[value] if table[value] else None
'''


def test_a_guard_expression_that_raises_is_removed_by_either_constant(tmp_path):
    def raising(document):
        vector(document, "explain:unknown")["guards"] = [['{"a": 1}[key]', None]]
    assert removal(raising) == []

    def statement(document):
        vector(document, "explain:unknown")["guards"] = [['return {"a": 1}[key]', None]]
    assert removal(statement) == []  # without the return the function ends with None: red, as required

    def listed(document):
        vector(document, "explain:unknown")["guards"] = [['{"a": 1}[key]', None]]
        vector(document, "explain:unknown")["backstops"] = [["return value * 2", None]]
    assert removal(listed) == ["explain:unknown: already red with its guard removed; the backstop at line 41 "
                               "'return value * 2' refuses nothing here, so do not declare it"]

    (tmp_path / "_raising_stem.py").write_text(RAISING_STEM, encoding="utf-8")
    cases = cases_api.Cases("_raising_stem")
    cases.value("check", "found", args=[1, {1: "one"}])
    cases.value("check", "empty", args=[1, {1: ""}])
    cases.refusal("check", "large", args=[4, {}], raises="builtins.ValueError", message="large", guard="value > 3")
    # The condition of the if raises: a compound statement is no guard, its condition is.
    cases.refusal("check", "text", args=["4", {}], raises="builtins.TypeError",
                  message="'>' not supported between instances of 'str' and 'int'", guard="value > 3")
    # The same lookup follows it: with the first replaced by True the second raises the same KeyError.
    cases.refusal("check", "missing", args=[2, {}], raises="builtins.KeyError", message="2",
                  guard=("table[value]", 2))
    document = document_for(cases, conformance.ScriptTree("raising", tmp_path).load("_raising_stem"), RAISING_STEM)
    assert basis.guard_removal_problems(document, tmp_path) == [
        "check:missing: still refused identically with the raising guard at line 4 'table[value]' replaced by "
        "True and by an object of no known type: another check refuses this input the same way, now at line 4 "
        "'return table[value] if table[value] else None'. Choose an input that only the guard refuses, or declare "
        "that check as a backstop="]


def test_guard_removal_reports_unlocatable_guards_instead_of_running():
    def paraphrased(document):
        _refusal(document)["guards"] = [["value must be an int", None]]
    assert removal(paraphrased) == ["double:text: guard 'value must be an int' is not verbatim in the basis source"]


# ------------------------------------------------------------------------- where a refusal comes from

def guard_problems(directory, name: str, source: str, declare) -> list[str]:
    """Guard removal for the refusals ``declare`` adds to a stem written into ``directory``."""
    (directory / f"{name}.py").write_text(source, encoding="utf-8")
    module = conformance.ScriptTree(name, directory).load(name)
    cases = cases_api.Cases(name)
    declare(cases)
    vectors = []
    for case in cases.cases:
        built, problems = cases_api.build_vector(case, module)
        assert problems == [], problems
        vectors.append(built)
    return basis.guard_removal_problems({"stem": name, "vectors": vectors}, directory)


PATH_STEM = '''def early(x):
    kept = x
    if x is None:
        raise ValueError("none")
    return len(x)


def sized(left, right):
    same = left == right
    return len(left) if same else 0
'''
NO_LEN = "object of type 'int' has no len()"
OFF_PATH = "runs, but the refusal does not come through it: it is neither in a statement of the traceback"


def test_a_guard_that_only_influences_the_outcome_is_not_where_the_refusal_comes_from(tmp_path):
    def earlier_test(cases):
        cases.refusal("early", "int", args=[5], raises="builtins.TypeError", message=NO_LEN, guard="x is None")
    problems = guard_problems(tmp_path, "_path_stem", PATH_STEM, earlier_test)
    assert len(problems) == 1 and f"early:int: guard at line 3 'x is None' {OFF_PATH} (lines [5])" in problems[0]
    assert "a line that only prepares it is declared with setup=" in problems[0]

    def other_line(cases):
        cases.refusal("sized", "ints", args=[5, 5], raises="builtins.TypeError", message=NO_LEN,
                      guard="left == right")
    problems = guard_problems(tmp_path, "_path_stem", PATH_STEM, other_line)
    assert len(problems) == 1 and f"sized:ints: guard at line 9 'left == right' {OFF_PATH} (lines [10])" in problems[0]


def test_the_test_around_a_refusal_and_the_expression_that_raises_are_guards(tmp_path):
    def declared(cases):
        cases.refusal("early", "none", args=[None], raises="builtins.ValueError", message="none", guard="x is None")
        cases.refusal("early", "int", args=[5], raises="builtins.TypeError", message=NO_LEN, guard="len(x)")
        cases.refusal("sized", "ints", args=[5, 5], raises="builtins.TypeError", message=NO_LEN, guard="len(left)",
                      setup=("left == right", "the length is only taken when both are equal"))
    assert guard_problems(tmp_path, "_path_stem", PATH_STEM, declared) == []


@pytest.mark.parametrize("setup,expected", [
    (('raise ValueError("none")', "the refusal is raised by this statement"),
     "early:none: setup at line 4 'raise ValueError(\"none\")' is where the refusal comes from; declare it as a "
     "guard"),
    (("kept = x", "the argument is kept under a second name"),
     "early:none: still refused identically without the setup at line 2 'kept = x'; the refusal does not depend on "
     "it, so do not declare it"),
    (("return len(x)", "the length is taken at the end"),
     "early:none: setup at line 5 'return len(x)' is not executed while the vector is refused; a setup "
     "line runs to completion before the refusal"),
], ids=["on-the-path", "no-effect", "not-executed"])
def test_a_setup_line_is_off_the_path_runs_and_matters(tmp_path, setup, expected):
    def declared(cases):
        cases.refusal("early", "none", args=[None], raises="builtins.ValueError", message="none", guard="x is None",
                      setup=setup)
    assert guard_problems(tmp_path, "_path_stem", PATH_STEM, declared) == [expected]


def test_the_sample_setup_line_is_checked_like_a_guard():
    def dropped(document):
        vector(document, "Counter.bump:over-limit")["setup"] = []
    assert removal() == [] and removal(dropped) == []

    def promoted(document):
        vector(document, "Counter.bump:over-limit")["guards"].append(["self.count += amount", None])
        vector(document, "Counter.bump:over-limit")["setup"] = []
    assert removal(promoted)[0].startswith("Counter.bump:over-limit: guard at line 24 'self.count += amount' runs, "
                                           "but the refusal does not come through it")


SCOPED_STEM = '''import re


class Base:
    def limit(self):
        return 3


class Child(Base):
    def check(self, value):
        if value > super().limit():
            raise ValueError("over")
        return value


def checked(value):
    return Child().check(value)


def lower(text):
    if (found := re.fullmatch(r"[a-z0-9]+", text)) is None:
        raise ValueError("not lower")
    return int(found.group(0))


def small(values):
    return [value for value in values if value < 3 or fail(value)]


def fail(value):
    raise ValueError(f"large {value}")


def stream(values):
    for value in values:
        if (yield value) is None:
            raise ValueError("no reply")
'''
WALRUS = '(found := re.fullmatch(r"[a-z0-9]+", text)) is None'


def test_guards_keep_the_scope_they_are_written_in(tmp_path):
    def declared(cases):
        # The name bound inside the first guard is used after it, by the second vector as well.
        cases.refusal("lower", "upper", args=["A"], raises="builtins.ValueError", message="not lower", guard=WALRUS)
        cases.refusal("lower", "letters", args=["abc"], raises="builtins.ValueError",
                      message="invalid literal for int() with base 10: 'abc'", guard="int(found.group(0))")
        cases.refusal("checked", "over", args=[5], raises="builtins.ValueError", message="over",
                      guard="value > super().limit()")
        # ``value`` belongs to the comprehension.
        cases.refusal("small", "large", args=[[1, 5]], raises="builtins.ValueError", message="large 5",
                      guard="value < 3")
    assert guard_problems(tmp_path, "_scoped_stem", SCOPED_STEM, declared) == []
    index = basis.SourceIndex(SCOPED_STEM)
    instrumented = basis.instrument(SCOPED_STEM, [index.site(WALRUS, None), index.site("value < 3", None)])
    assert "lambda" not in instrumented and instrumented.count("\n") == SCOPED_STEM.count("\n")


def test_a_guard_with_a_yield_or_an_await_is_refused_by_name():
    with pytest.raises(basis.BasisProblem, match=r"\(line 36\) contains a yield or an await; removing it would "
                                                 "change how the function is driven"):
        site("(yield value) is None", source=SCOPED_STEM)
    with pytest.raises(basis.BasisProblem, match="contains a yield or an await"):
        site("await ready()", source="async def wait(ready):\n    await ready()\n")


# ------------------------------------------------------------------------- what guard removal runs

TAILS_STEM = '''import os


def spin(count):
    if count > 3:
        raise ValueError("too many")
    while count > 3:
        pass
    return count


def twice(value):
    if value < 0 or value < 1:
        raise ValueError("negative")
    return value


def record(path, text):
    if type(text) is not str:
        raise ValueError("not text")
    with open(path, "w", encoding="utf-8") as stream:
        stream.write("written")
    if os.path.exists(path):
        raise ValueError("not text")
'''


def tails(tmp_path, category: str, hang: bool = False, **how) -> dict:
    """A document for a stem whose code beyond a guard writes a file and, with ``hang``, one that loops forever."""
    (tmp_path / "_tails_stem.py").write_text(TAILS_STEM, encoding="utf-8")
    cases = cases_api.Cases("_tails_stem")
    cases.refusal_only("record", "every text that passes the check is written to a file")
    cases.unreached("with open(path", f"{category}: the text that passes the check is written to a file")
    cases.unreached("if os.path.exists(path):", f"{category}: looks for the file that was written")
    cases.unreached("pass", "unreachable: the loop is entered only above the count that the check refuses")
    cases.value("spin", "few", args=[1])
    if hang:
        cases.refusal("spin", "many", args=[10], raises="builtins.ValueError", message="too many",
                      guard=("count > 3", 1))
    else:
        cases.unreached('raise ValueError("too many")', "unreachable: this variant leaves the refusal out")
    cases.value("twice", "one", args=[1])
    cases.refusal("twice", "negative", args=[-1], raises="builtins.ValueError", message="negative",
                  guard="value < 0")
    cases.refusal("record", "number", args=["marker-of-a-removed-guard.txt", 5], raises="builtins.ValueError",
                  message="not text", guard="type(text) is not str", **how)
    document = document_for(cases, conformance.ScriptTree("tails", tmp_path).load("_tails_stem"), TAILS_STEM)
    document["capture"]["source"] = "scripts/_tails_stem.py"
    return document


def test_guard_removal_is_contained_when_the_code_beyond_a_guard_hangs_or_writes(tmp_path, monkeypatch):
    # The file-writing tail is not declared effectful here, so its guard is removed and the write happens.
    document = tails(tmp_path, "stateful", hang=True)
    monkeypatch.setattr(capture, "REMOVAL_TIMEOUT", 3)
    monkeypatch.chdir(tmp_path)
    started = time.monotonic()
    problems = capture.contained_guard_removal(tmp_path, "_tails_stem", conformance.render_file(document))
    assert time.monotonic() - started < 30
    # The loop is stopped and named; the vectors after it are still checked, in a new process.
    assert len(problems) == 3
    assert problems[0].startswith("spin:many: guard removal did not finish within 3 seconds and was stopped.")
    assert 'give the vector beyond="effectful: ..."' in problems[0]
    assert problems[1].startswith("twice:negative: still refused identically with its guard(s) removed")
    # The stem refuses again once it finds the file it wrote: with the guard removed the write really happened --
    # in the child's throwaway directory, which is gone. Not here, and not in the checkout.
    assert problems[2].startswith("record:number: still refused identically with its guard(s) removed")
    strays = [*tmp_path.rglob("marker-of-a-removed-guard.txt"),
              *conformance.REPO_ROOT.glob("marker-of-a-removed-guard.txt")]
    assert strays == []


def test_a_guard_before_code_declared_effectful_is_never_removed(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    needed = basis.guard_removal_problems(tails(tmp_path, "effectful"), tmp_path)
    assert [item for item in needed if item.startswith("record:number")] == [
        "record:number: its guard is not removed, because the refusal passes through a function with a line "
        "declared unreached as effectful (line 21), and removing the guard might run it. Whether that line comes "
        "after the guard is not worked out: any such line in a function on the refusal's path rules removal out, "
        "also when the guard is the later of the two. Say so on the vector with "
        'beyond="effectful: <what that code reads or changes>"; the guard is then attributed by the traceback alone']
    declared = tails(tmp_path, "effectful", beyond="effectful: text that passes is written to a file")
    assert vector(declared, "record:number")["beyond"] == "effectful: text that passes is written to a file"
    assert not [item for item in basis.guard_removal_problems(declared, tmp_path) if item.startswith("record")]
    assert not list(tmp_path.rglob("marker-of-a-removed-guard.txt"))  # in this process, and nothing was written
    # Attribution still holds without removal: a guard off the path is refused all the same.
    vector(declared, "record:number")["guards"] = [["count > 3", 1]]
    assert "record:number: guard at line 5 'count > 3' is not executed" in "".join(
        basis.guard_removal_problems(declared, tmp_path))


def test_beyond_is_only_for_a_refusal_whose_path_leads_on_to_effectful_code(tmp_path):
    def declare(cases):
        cases.refusal("check", "negative", args=[-1], raises="builtins.ValueError", message="negative",
                      guard="value < 0", beyond="effectful: claimed, but nothing follows the guard")
    source = "def check(value):\n    if value < 0:\n        raise ValueError(\"negative\")\n    return value\n"
    assert guard_problems(tmp_path, "_pure_stem", source, declare) == [
        "check:negative: beyond= says the code after the guard is effectful, but no function the refusal passes "
        "through has a line declared unreached as effectful; declare that line, or drop beyond= and let the guard "
        "be removed"]
    assert vector(sample_document(), "note:number")["beyond"].startswith("effectful: ")
    assert removal() == []


def test_keyword_arguments_keep_the_order_and_the_names_the_case_gives_them():
    document = sample_document()
    stored = vector(document, "labels:keyword-order-is-kept")
    assert stored["kwargs"] == [["z", 1], ["a", 2], ["é", 3]]
    assert stored["expect"] == {"value": ["z", "a", "é"]}
    raw = conformance.render_file(document)
    assert b'"kwargs": [["z", 1], ["a", 2], ["\\u00e9", 3]]' in raw
    assert vector(conformance.parse_document(raw, name=NAME), "labels:keyword-order-is-kept") == stored
    reordered = dict(stored, kwargs=[["a", 2], ["z", 1], ["é", 3]])
    assert conformance.observed_differences(sample_module(), reordered)
    assert conformance.observed_differences(sample_module(), stored) == []


Kind = typing.Literal["missing", "invalid", 3, None]


@pytest.mark.parametrize("alias,expected", [
    (Kind, {"$typing": ["typing.Literal", ["missing", "invalid", 3, None]]}),
    (dict[str, int], {"$typing": ["builtins.dict", [{"$type": "builtins.str"}, {"$type": "builtins.int"}]]}),
    (tuple[int, ...], {"$typing": ["builtins.tuple", [{"$type": "builtins.int"},
                                                      {"$typing": ["builtins.Ellipsis", []]}]]}),
    (list[typing.Any], {"$typing": ["builtins.list", [{"$type": "typing.Any"}]]}),
    (typing.NoReturn | None, None),
    (dict[str, list[Kind]], {"$typing": ["builtins.dict", [{"$type": "builtins.str"}, {"$typing": [
        "builtins.list", [{"$typing": ["typing.Literal", ["missing", "invalid", 3, None]]}]]}]]}),
], ids=["literal", "generic", "ellipsis", "any", "special-form", "nested"])
def test_a_typing_alias_is_recorded_by_what_it_is_built_from(alias, expected):
    encoded = conformance.encode(alias, PLAIN)
    assert expected is None or encoded == expected
    conformance.check_value(encoded, "value", output=True)
    with pytest.raises(conformance.VectorFormatError, match="describes a result"):
        conformance.check_value(encoded, "value", output=False)
    assert conformance.canonical(conformance.encode(typing.Literal["missing"], PLAIN)) != conformance.canonical(
        conformance.encode(typing.Literal["invalid"], PLAIN))


def test_an_optional_alias_names_its_members():
    encoded = conformance.encode(int | None, PLAIN)
    assert encoded["$typing"][1] == [{"$type": "builtins.int"}, {"$type": "builtins.NoneType"}]


def test_a_constant_that_is_a_typing_alias_is_a_constant_not_a_function():
    module = ModuleType("aliases")
    module.Kind, module.build = Kind, len
    assert conformance.runtime_kind(module, "Kind") == "constant"
    assert conformance.runtime_kind(module, "build") == "function"


# ------------------------------------------------------------------------- executed lines

def coverage(cases=None, source=None, fresh=None) -> tuple[dict, list[str]]:
    cases, fresh = cases or sample_cases(), fresh or sample_fresh
    module = fresh()
    vectors = [cases_api.build_vector(case, module)[0] for case in cases.cases]
    return basis.coverage_record(vectors, cases.excluded, cases.unreached_lines, source or SAMPLE.source(STEM), fresh)


def test_the_sample_vectors_execute_every_statement_line_but_the_declared_one():
    record, problems = coverage()
    assert problems == []
    assert record == {"statements": 42, "executed": 39, "unreached": [
        {"text": "return None", "occurrence": None, "lines": [71],
         "reason": "unreachable: every number is above, below or equal to zero"},
        {"text": "with open(path", "occurrence": None, "lines": [104, 105],
         "reason": "effectful: writes the file its path names"}]}
    assert basis.coverage_problems(sample_document(), SAMPLE.source(STEM), sample_fresh) == []


def test_lines_are_traced_on_a_fresh_load_so_a_lazily_filled_cache_counts_the_same_everywhere():
    document, source = sample_document(), SAMPLE.source(STEM)
    fill = source.split("\n").index("        _SIBLINGS[stem] = runpy.run_path(str(Path(__file__).with_name(f\"{stem}.py\")))") + 1
    # The shared module has run the vectors before: its cache is full and the lines that fill it do not run again.
    warm = sample_module()
    conformance.run_vector(warm, vector(document, "shout:first-call-loads-the-sibling"))
    assert warm._SIBLINGS and fill not in basis.executed(warm, document["vectors"])[0]
    stale = basis.coverage_problems(document, source, lambda: warm)
    assert len(stale) == 1 and f"line {fill}: _SIBLINGS[stem]" in stale[0]
    # A fresh load starts empty every time, so the record made at capture is the one every check finds.
    assert sample_fresh() is not sample_fresh() and not sample_fresh()._SIBLINGS
    assert basis.coverage_problems(document, source, sample_fresh) == []
    assert basis.coverage_problems(document, source, sample_fresh) == []
    check = conformance.BasisCheck(SAMPLE, conformance.VectorFile(SAMPLE_DIR / NAME, document, None))
    assert check.check() is None and warm._SIBLINGS


def test_excluded_bodies_and_docstrings_are_not_statement_lines():
    lines = basis.statement_lines(basis.SourceIndex(SAMPLE.source(STEM)), sample_cases().excluded)
    assert 35 not in lines  # Plain.run, excluded as stateful
    assert 45 not in lines  # a docstring
    assert {12, 13, 14, 15} <= set(lines)  # SampleError.__init__: an exception class is executed by refusals
    assert 35 in basis.statement_lines(basis.SourceIndex(SAMPLE.source(STEM)), {})


def test_a_thin_vector_set_is_refused_with_the_lines_it_never_runs():
    cases = sample_cases()
    cases.cases = [case for case in cases.cases if case.target not in ("sign", "small", "explain")]
    _, problems = coverage(cases)
    assert len(problems) == 1
    assert problems[0].startswith("14 of 42 statement lines are executed by no vector; add vectors that run them")
    assert "line 46: if type(value) is not int or value < 0:" in problems[0]
    assert "line 71" not in problems[0]  # declared unreached


def test_an_unreached_declaration_must_name_lines_no_vector_runs():
    cases = sample_cases()
    cases.unreached("return value * 2", "unreachable: claimed, but double:two runs it")
    assert coverage(cases)[1] == ["unreached 'return value * 2' (lines 41-41): lines [41] are executed by the "
                                  "vectors; declare only statements no vector runs"]
    cases = sample_cases()
    cases.unreached("LIMIT = 3", "unreachable: a module-level line is never counted")
    assert coverage(cases)[1] == ["unreached 'LIMIT = 3' (line 5) does not start a statement inside a function the "
                                  "vectors must execute, nor a def or class"]
    cases = sample_cases()
    cases.unreached("return None", "unreachable: said a second time for the same line")
    assert "declared twice" in coverage(cases)[1][0]


def test_an_unreached_declaration_covers_the_whole_statement_it_starts():
    cases = sample_cases()
    cases.cases = [case for case in cases.cases if case.target != "small"]
    cases.unreached(("if type(value) is not int", 2), "unreachable: stands in for a block no vector enters")
    record, problems = coverage(cases)
    assert record["unreached"][2]["lines"] == [46, 47]
    assert problems[0].startswith("3 of 42 statement lines")  # 48, 49 and 50 are separate statements


def test_a_stale_coverage_header_is_caught():
    document = sample_document()
    document["vectors"] = [item for item in document["vectors"] if item["id"] != "sign:zero"]
    problems = basis.coverage_problems(document, SAMPLE.source(STEM), sample_fresh)
    assert len(problems) == 1 and "line 69: if value == 0:; line 70: return 0" in problems[0]


CALLED_STEM = '''def unused(values):
    def pick(item): return item * 2
    helper = lambda item: item + 100  # noqa: E731
    return [value for value in values if value > 0]


def used(values):
    def pick(item): return item * 2
    return sorted(values, key=lambda item: -pick(item))
'''


def test_a_lambda_or_one_line_function_must_be_called_not_just_defined(tmp_path):
    (tmp_path / "_called_stem.py").write_text(CALLED_STEM, encoding="utf-8")
    module = conformance.ScriptTree("called", tmp_path).load("_called_stem")
    cases = cases_api.Cases("_called_stem")
    cases.value("unused", "one", args=[[-1, 1]])
    cases.value("used", "two", args=[[1, 2]])
    assert basis.called_lines(basis.SourceIndex(CALLED_STEM), {}) == {
        2: (2, "pick"), 3: (3, "<lambda>"), 8: (8, "pick"), 9: (9, "<lambda>")}
    record, problems = coverage(cases, CALLED_STEM, lambda: module)
    assert record == {"statements": 5, "executed": 3, "unreached": []}
    assert problems == [
        "2 of 5 statement lines are executed by no vector; add vectors that run them (a line no input can reach is "
        "declared with CASES.unreached): line 2: def pick(item): return item * 2 (pick is defined but never called); "
        "line 3: helper = lambda item: item + 100  # noqa: E731 (<lambda> is defined but never called)"]
    cases.unreached(("def pick(item): return item * 2", 1), "unreachable: nothing in the function calls it")
    cases.unreached("helper = lambda item: item + 100", "unreachable: nothing in the function calls it")
    record, problems = coverage(cases, CALLED_STEM, lambda: module)
    assert problems == [] and [entry["lines"] for entry in record["unreached"]] == [[2], [3]]


HELPERS_STEM = '''import os


class _Pins:
    def __init__(self, root):
        self.root = root
        self.handle = os.open(root, os.O_RDONLY)

    def close(self):
        os.close(self.handle)


def _write(path, data):
    with open(path, "wb") as stream:
        stream.write(data)


def _shared(value):
    return value + 1


def read_tree(root):
    pins = _Pins(root)
    pins.close()
    return _shared(len(os.listdir(root)))


def save(path, data):
    _write(path, data)


def count(value):
    return _shared(value)
'''


def helpers(tmp_path, declare):
    (tmp_path / "_helpers_stem.py").write_text(HELPERS_STEM, encoding="utf-8")
    cases = cases_api.Cases("_helpers_stem")
    cases.exclude("read_tree", "effectful: reads the directory tree under its argument")
    cases.exclude("save", "effectful: writes the file its argument names")
    cases.value("count", "one", args=[1])
    declare(cases)
    return coverage(cases, HELPERS_STEM, lambda: conformance.ScriptTree("helpers", tmp_path).load("_helpers_stem"))


def test_a_helper_only_excluded_names_reach_is_declared_whole_and_the_claim_is_checked(tmp_path):
    # Nothing is exempt on its own: the helpers of excluded names are statement lines like any other.
    _, problems = helpers(tmp_path, lambda cases: None)
    assert problems[0].startswith("5 of 7 statement lines are executed by no vector")

    def declared(cases):
        cases.unreached("class _Pins", "excluded: read_tree is the only caller of the class")
        cases.unreached("def _write(", "excluded: only save writes through it")
    record, problems = helpers(tmp_path, declared)
    assert problems == [] and [entry["lines"] for entry in record["unreached"]] == [[6, 7, 10], [14, 15]]
    assert record["statements"] == 7 and record["executed"] == 2

    def unnamed(cases):
        cases.unreached("class _Pins", "excluded: only the directory reader uses it")
    assert helpers(tmp_path, unnamed)[1][0] == (
        "unreached 'class _Pins': an 'excluded:' reason names a function that uses _Pins, and none of "
        "['read_tree'] is named")

    def reached(cases):
        cases.unreached("def _shared(", "excluded: read_tree is its caller")
    assert helpers(tmp_path, reached)[1][0] == (
        "unreached 'def _shared(' (lines 19-19): lines [19] are executed by the vectors; declare only statements "
        "no vector runs")

    def empty(cases):
        cases.unreached("def read_tree(", "excluded: read_tree is excluded itself")
    assert helpers(tmp_path, empty)[1][0] == (
        "unreached 'def read_tree(' (line 22) holds no statement line the vectors must execute")


# ------------------------------------------------------------------------- own source

def test_the_basis_stem_must_define_what_the_vectors_cover():
    document = sample_document()
    assert basis.own_source_problems(document, SAMPLE.source(STEM)) == []
    problems = basis.own_source_problems(document, "from elsewhere import *  # noqa: F403\nLIMIT = 3\n")
    assert "double is not defined in _sample_stem.py at the basis (it is imported or re-exported there)" in problems
    assert not [item for item in problems if item.startswith("LIMIT")]
    assert problems[-1].startswith("vectors are captured only from a commit where the stem defines these names")


PRIVATE_STEM = '''import os
from posixpath import join as _join

_LIMIT = 3


def _within(root, location):
    if not location.startswith(root + "/"):
        return None
    return location[len(root) + 1:][:_LIMIT]


def _spare(value):
    return value + 1


def resolve(root, location):
    return _within(root, os.path.realpath(location))
'''


def private_cases(*, spare: bool) -> cases_api.Cases:
    cases = cases_api.Cases("_private_stem")
    cases.exclude("resolve", "effectful: reads the file system to resolve the location")
    cases.constant("_LIMIT")
    cases.value("_within", "inside", args=["/root", "/root/file"])
    cases.value("_within", "outside", args=["/root", "/other"])
    if spare:
        cases.value("_spare", "one", args=[1])
    return cases


def test_a_constant_gets_a_new_id_once_its_outcome_was_withdrawn():
    cases = cases_api.Cases("_private_stem")
    cases.constant("_LIMIT")
    cases.constant("_LIMIT", "raised")
    assert [case.id for case in cases.cases] == ["_LIMIT:value", "_LIMIT:raised"]


def test_a_private_name_the_stem_defines_can_be_a_target_and_one_it_imports_cannot(tmp_path):
    (tmp_path / "_private_stem.py").write_text(PRIVATE_STEM, encoding="utf-8")

    def fresh():
        return conformance.ScriptTree("private", tmp_path).fresh("_private_stem")

    document = document_for(private_cases(spare=True), fresh, PRIVATE_STEM)
    assert document["surface"]["covered"] == ["_LIMIT", "_spare", "_within"]
    assert vector(document, "_within:inside")["expect"] == {"value": "fil"}
    assert vector(document, "_LIMIT:value")["expect"] == {"value": 3}
    conformance.parse_document(conformance.render_file(document), name="_private_stem.json")
    assert basis.own_source_problems(document, PRIVATE_STEM) == []
    assert conformance.surface_problems(document, PRIVATE_STEM, fresh()) == []
    assert cases_api.cases_problems(document, private_cases(spare=True), fresh()) == []
    # Nothing obliges a private name to have vectors: the function list is the same without them ...
    assert conformance.unlisted_names({"resolve"}, PRIVATE_STEM) == []
    assert set(conformance.public_surface(PRIVATE_STEM)) == {"resolve"}
    # ... but its lines count like those of any function, covered or not.
    cases = private_cases(spare=False)
    built = fresh()
    vectors = [cases_api.build_vector(case, built)[0] for case in cases.cases]
    found = basis.coverage_record(vectors, cases.excluded, cases.unreached_lines, PRIVATE_STEM, fresh)[1]
    assert len(found) == 1 and "line 14: return value + 1" in found[0]
    # A private name the stem imports, under its own name or another, is not the stem's to freeze.
    imported = PRIVATE_STEM.replace("_LIMIT = 3\n", "from elsewhere import _LIMIT\n").replace(
        "def _spare(value):\n    return value + 1\n", "from elsewhere import _spare\n")
    assert basis.own_source_problems(document, imported) == [
        "_LIMIT is not defined in _private_stem.py at the basis (it is imported or re-exported there)",
        "_spare is not defined in _private_stem.py at the basis (it is imported or re-exported there)",
        basis.OWN_SOURCE_RULE]
    document["surface"]["covered"].append("_join")
    assert basis.own_source_problems(document, PRIVATE_STEM)[0].startswith("_join is not defined in _private_stem.py")


@pytest.mark.parametrize("category", ["effectful", "stateful", "unencodable", "covered-through"])
def test_a_private_name_is_never_excluded_and_its_unexecuted_lines_are_declared_one_by_one(tmp_path, category):
    (tmp_path / "_private_stem.py").write_text(PRIVATE_STEM, encoding="utf-8")

    def fresh():
        return conformance.ScriptTree("private-excluded", tmp_path).fresh("_private_stem")

    # An exclusion would drop the whole body of the helper from the lines the vectors must run, on the
    # author's word. It is refused, whatever the category.
    waved = private_cases(spare=False)
    waved.exclude("_spare", f"{category}: resolve is named, and nothing was looked at")
    built = fresh()
    document = {"stem": "_private_stem", "surface": cases_api.surface_record(waved),
                "vectors": [cases_api.build_vector(case, built)[0] for case in waved.cases]}
    assert basis.own_source_problems(document, PRIVATE_STEM) == [
        "_spare is private and cannot be excluded: only a public name is, and a private one needs no exclusion to "
        "go without vectors. Declare each of its lines that no vector runs with CASES.unreached, or cover it as a "
        "target"]
    # Declared line by line, each declaration is checked against what the vectors run.
    declared = private_cases(spare=False)
    declared.unreached("return value + 1", "unreachable: nothing in the stem calls the helper")
    document = document_for(declared, fresh, PRIVATE_STEM)
    assert basis.own_source_problems(document, PRIVATE_STEM) == []
    assert [entry["lines"] for entry in document["coverage"]["unreached"]] == [[14]]
    # A public name is excluded as before.
    assert "resolve" in document["surface"]["excluded"]


PYPROJECT = '''[project]
name = "sample-project"
dependencies = ["PyYAML>=6.0", "Dotted.Name[extra]==1.0", "not-installed-here>=1"]

[project.optional-dependencies]
dev = ["pytest==9.0.3"]
'''
IMPORTING = '''import json
import yaml
import yaml  # a second time
from yaml.nodes import Node
import _sibling
import dotted.name.part
from sample_project.core import helper
import sample_project
import requests
def later():
    import yaml
    from . import relative
'''


def test_imports_may_reach_the_standard_library_siblings_and_declared_dependencies(tmp_path, monkeypatch):
    (tmp_path / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    (tmp_path / "_sibling.py").write_text("", encoding="utf-8")
    installed = {"yaml": ["PyYAML"], "_yaml": ["PyYAML"], "dotted": ["dotted_name"], "requests": ["requests"],
                 "sample_project": ["sample-project"], "pytest": ["pytest"]}
    monkeypatch.setattr(basis.importlib.metadata, "packages_distributions", lambda: installed)
    monkeypatch.setattr(basis.importlib.metadata, "version", lambda name: {"PyYAML": "6.0.2"}.get(name, "1.0"))
    dependencies, itself = basis.project_modules(tmp_path / "pyproject.toml")
    assert dependencies == {"yaml": "PyYAML", "_yaml": "PyYAML", "dotted": "dotted_name", "pytest": "pytest"}
    assert itself == {"sample_project"}
    problems = basis.import_problems("_stem", IMPORTING, tmp_path, tmp_path / "pyproject.toml")
    assert problems == [
        "_stem.py imports sample_project.core, sample_project: the project's own package. Capture reads only the "
        "scripts directory at the basis, so what sample_project does would come from this checkout and not from "
        "the basis; a stem that calls into it cannot be captured",
        "_stem.py imports requests, which is neither the standard library, a sibling script nor an installed "
        "dependency that pyproject.toml declares"]
    loaded = {"yaml", "_yaml", "dotted", "sample_project", "requests", "_cython_3_1_4", "_sibling"}
    monkeypatch.setitem(conformance.BUILD_FACTS, "pyyaml", lambda: {"with_libyaml": False})
    assert basis.loaded_distributions(loaded, tmp_path / "pyproject.toml") == (
        [["PyYAML", "6.0.2", {"with_libyaml": False}], ["dotted_name", "1.0"], ["sample-project", "1.0"]],
        ["requests"])
    assert capture.dependency_report({"requests"}, tmp_path / "pyproject.toml", "_stem") == ([], [
        "running _stem imports requests, directly or through a sibling script, from a distribution that "
        "pyproject.toml does not declare"])
    assert basis.project_modules(tmp_path / "missing.toml") == ({}, set())


def test_the_projects_own_dependencies_are_read_from_its_pyproject():
    dependencies, itself = basis.project_modules(conformance.REPO_ROOT / "pyproject.toml")
    assert dependencies.get("yaml") == "PyYAML" and "pytest" in dependencies
    assert "evidence_wiki" not in dependencies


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
    source = "from elsewhere import *\n"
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
                                           "kwargs": [], "guards": [], "expect": None})


def test_argument_mutation_is_observed():
    assert run("append_one", []) == {"value": None, "args_after": [[1]]}


def test_receiver_state_is_recorded_only_when_it_changes():
    receiver = {"args": [], "kwargs": [["count", 2]]}
    assert run("Counter.peek", receiver=receiver, kind="method") == {"value": 2}
    bumped = run("Counter.bump", receiver=receiver, kind="method")
    assert bumped == {"value": 3, "receiver_changes": [["count", 3]]}


RECEIVER_STEM = '''import dataclasses


@dataclasses.dataclass
class Box:
    notify: object
    seen: list = dataclasses.field(default_factory=list)
    label: dataclasses.InitVar[object] = None

    def __post_init__(self, label):
        %s
        if label is not None:
            label.append("read")

    def size(self):
        return len(self.seen)
'''


def test_what_making_the_receiver_does_to_its_arguments_is_part_of_the_outcome(tmp_path):
    def box(name: str, body: str) -> ModuleType:
        (tmp_path / name).mkdir()
        (tmp_path / name / "_receiver_stem.py").write_text(RECEIVER_STEM % body, encoding="utf-8")
        return conformance.ScriptTree(f"receiver-{name}", tmp_path / name).load("_receiver_stem")

    calling, silent = box("calling", 'self.notify("made")'), box("silent", "pass")
    stub = {"$stub": [["returns", None], []]}
    called = {"$stub": [["returns", None], [[["made"], []]]]}
    measured = {"id": "Box.size:new", "kind": "method", "target": "Box.size", "args": [], "kwargs": [],
                "receiver": {"args": [stub], "kwargs": []}, "guards": [], "backstops": [], "beyond": None,
                "setup": []}
    # The call the stub got while the receiver was made is recorded, though the method itself calls nothing.
    assert conformance.run_vector(calling, measured) == {"value": 0, "receiver_args_after": [called]}
    assert conformance.run_vector(silent, measured) == {"value": 0}
    # So a stem that stops making that call no longer does what the vector records.
    frozen = dict(measured, expect=conformance.run_vector(calling, measured))
    assert conformance.observed_differences(calling, frozen) == []
    assert conformance.observed_differences(silent, frozen) == [
        f"expect.receiver_args_after: expected {conformance.canonical([called])}, observed nothing"]
    # By keyword likewise, and for an argument the receiver does not keep in a field.
    named = dict(measured, receiver={"args": [], "kwargs": [["notify", stub], ["label", []]]})
    assert conformance.run_vector(calling, named) == {"value": 0, "receiver_kwargs_after": [
        ["notify", called], ["label", ["read"]]]}
    # A stub that has no answer for a call it gets there leaves the vector without an outcome.
    unanswered = dict(measured, receiver={"args": [{"$stub": [["answers", [[["other"], [], ["returns", 1]]]], []]}],
                                          "kwargs": []})
    with pytest.raises(conformance.StubRefused, match="Box.size:new: a stub was called with .* while the receiver"):
        conformance.run_vector(calling, unanswered)
    assert conformance.observed_differences(calling, dict(unanswered, expect={"value": 0}))[0].startswith(
        "expect: the stem now calls a stub in a way the vector does not provide for")
    # The file format holds these fields for a vector with a receiver, and for no other.
    for key, held in (("receiver_args_after", [called]), ("receiver_kwargs_after", [["notify", called]])):
        document = sample_document()
        vector(document, "Counter.bump:one")["expect"][key] = held
        conformance.parse_document(conformance.render_file(document), name=NAME)
        refused_document(lambda d, key=key, held=held: _value(d)["expect"].update({key: held}), "unknown fields")


def test_a_non_dataclass_receiver_gives_a_clean_error():
    with pytest.raises(conformance.VectorFormatError, match="not a dataclass"):
        run("Plain.run", receiver={"args": [], "kwargs": []}, kind="method")


HANDING_OUT_STEM = '''from dataclasses import dataclass


class Plain:
    def run(self):
        return 1


@dataclass
class Data:
    def __new__(cls):
        return Plain()

    def run(self):
        return 1
'''


def test_a_dataclass_that_hands_out_another_object_is_no_receiver(tmp_path):
    (tmp_path / "_handing_out_stem.py").write_text(HANDING_OUT_STEM, encoding="utf-8")
    module = conformance.ScriptTree("handing_out", tmp_path).load("_handing_out_stem")
    with pytest.raises(conformance.Unencodable):
        run("Data.run", receiver={"args": [], "kwargs": []}, kind="method", module=module)


TALLY_STEM = '''class Tally:
    def __init__(self, count):
        self.count = count

    def bump(self):
        self.count += 1
        return self.count
'''


def test_a_listed_class_that_is_no_dataclass_is_a_receiver_whose_result_alone_is_recorded(tmp_path, monkeypatch):
    (tmp_path / "_tally_stem.py").write_text(TALLY_STEM, encoding="utf-8")
    module = conformance.ScriptTree("tally", tmp_path).load("_tally_stem")
    receiver = {"args": [2], "kwargs": []}
    monkeypatch.setattr(conformance, "UNRECORDED_RECEIVERS", frozenset({("_tally_stem", "Tally")}))
    # The call changes the receiver, and nothing of that is in the outcome.
    assert run("Tally.bump", receiver=receiver, kind="method", module=module) == {"value": 3}
    # A class is listed for one stem: the same name in another stem is refused.
    monkeypatch.setattr(conformance, "UNRECORDED_RECEIVERS", frozenset({("_other_stem", "Tally")}))
    with pytest.raises(conformance.VectorFormatError, match="not a dataclass"):
        run("Tally.bump", receiver=receiver, kind="method", module=module)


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


def test_a_class_alias_takes_precedence_over_its_module_alias(monkeypatch):
    moved = type("Refusal", (Exception,), {"__module__": "library.errors"})
    other = type("Other", (Exception,), {"__module__": "library.errors"})
    monkeypatch.setitem(conformance.MODULE_ALIASES, "library.errors", "_script_errors")
    monkeypatch.setitem(conformance.MODULE_ALIASES, "library.errors.Refusal", "_intake")
    assert conformance.class_ref(moved, sample_module()) == "_intake.Refusal"
    assert conformance.class_ref(other, sample_module()) == "_script_errors.Other"


def test_vectors_ignore_the_ambient_and_default_decimal_context(monkeypatch):
    monkeypatch.setattr(decimal.DefaultContext, "prec", 5)
    assert conformance.fresh_context().prec == 28
    module = conformance.target_module(conformance.TARGETS[0], SHIPPED_STEM)
    probe = {"id": "decimal_text:x", "kind": "call", "target": "decimal_text", "receiver": None,
             "args": [{"$decimal": "1.23456789"}], "kwargs": [], "guards": [], "expect": None}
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


PINNED_STEM = '''def text(number):
    return len(str(number))


def nest(depth):
    return 0 if depth == 0 else 1 + nest(depth - 1)
'''


def test_vectors_run_under_the_pinned_digit_and_recursion_limits(tmp_path):
    (tmp_path / "_pinned_stem.py").write_text(PINNED_STEM, encoding="utf-8")
    module = conformance.ScriptTree("pinned", tmp_path).load("_pinned_stem")
    digits, depth = sys.get_int_max_str_digits(), sys.getrecursionlimit()
    try:
        # Neither a raised nor a lowered limit of the process decides an outcome.
        for ambient in (0, 640):
            sys.set_int_max_str_digits(ambient)
            assert run("text", 10**4299, module=module) == {"value": 4300}
            assert run("text", 10**4300, module=module)["refusal"]["class"] == "builtins.ValueError"
            assert sys.get_int_max_str_digits() == ambient
        sys.setrecursionlimit(50_000)
        assert run("nest", 2_000, module=module)["refusal"]["class"] == "builtins.RecursionError"
        assert run("nest", 100, module=module) == {"value": 100}
        assert sys.getrecursionlimit() == 50_000
    finally:
        sys.set_int_max_str_digits(digits)
        sys.setrecursionlimit(depth)
    assert conformance.PINNED == {"int_max_str_digits": 4300, "recursion_limit": 1000}


OWNER_STEM = """from __future__ import annotations

from dataclasses import dataclass


def helper(value):
    return value


class Tool:
    def use(self):
        return 1


@dataclass(frozen=True)
class Record:
    status: str
"""
USER_STEM = '''import runpy
from pathlib import Path

_owner = runpy.run_path(str(Path(__file__).with_name("_owner_stem.py")))
helper = _owner["helper"]
Tool = _owner["Tool"]
Record = _owner["Record"]


def own(value):
    return helper(value)


alias = own
'''


def test_a_name_passed_on_from_a_sibling_is_excluded_as_defined_there_and_that_is_checked(tmp_path):
    (tmp_path / "_owner_stem.py").write_text(OWNER_STEM, encoding="utf-8")
    (tmp_path / "_user_stem.py").write_text(USER_STEM, encoding="utf-8")
    module = conformance.ScriptTree("user", tmp_path).load("_user_stem")
    assert conformance.defining_stem(module.helper, module) == "_owner_stem"
    assert conformance.defining_stem(module.Tool, module) == "_owner_stem"
    # A dataclass's methods are built from strings or come from dataclasses itself, and with postponed
    # annotations none of them is in the file that defines it.
    assert conformance.defining_stem(module.Record, module) == "_owner_stem"
    assert conformance.defining_stem(module.own, module) == "_user_stem"
    assert conformance.defining_stem(len, module) is None

    def problems(**excluded):
        cases = cases_api.Cases("_user_stem")
        for name, reason in {"helper": "defined-in: _owner_stem", "Tool": "defined-in: _owner_stem",
                             "Record": "defined-in: _owner_stem",
                             "alias": "covered-through: own is the same function", **excluded}.items():
            cases.exclude(name, reason)
        cases.value("own", "one", args=[1])
        document = document_for(cases, module, USER_STEM)
        return conformance.surface_problems(document, USER_STEM, module)

    assert problems() == []
    assert problems(helper="defined-in: _other_stem its second home") == [
        "excluded helper: 'defined-in: _other_stem' is for a function, class or constant that the sibling "
        "script _other_stem.py defines and this stem only passes on; this one is defined in _owner_stem.py"]
    assert problems(alias="defined-in: _user_stem")[0].startswith("excluded alias: 'defined-in: _user_stem' is for")
    with pytest.raises(conformance.VectorFormatError, match="followed by the stem that defines the name"):
        cases_api.Cases("_user_stem").exclude("helper", "defined-in: Somewhere else")


def test_the_exclusion_categories_say_why_a_name_has_no_vectors():
    assert conformance.EXCLUSION_CATEGORIES == ("exception-class", "unencodable", "stateful", "effectful",
                                                "covered-through", "defined-in", "platform-dependent")
    # Only an exclusion that says the function cannot be called for a vector leaves its body unexecuted.
    assert conformance.UNEXECUTED_EXCLUSIONS == ("unencodable", "stateful", "effectful")
    assert conformance.UNREACHED_CATEGORIES == ("unreachable", "unencodable", "stateful", "effectful", "excluded")
    readme = (conformance.VECTOR_DIR / "README.md").read_text(encoding="utf-8")
    for category in {*conformance.EXCLUSION_CATEGORIES, *conformance.UNREACHED_CATEGORIES}:
        assert f"| `{category}" in readme, f"the README's category tables do not define {category}"


PLATFORM_STEM = '''import sys

WORD_BITS = sys.maxsize.bit_length() + 1
BUILD = sys.version


def halves():
    return WORD_BITS // 2 > 0
'''


def test_a_constant_that_follows_the_build_or_the_platform_is_excluded_as_that_and_only_a_constant_is(tmp_path):
    (tmp_path / "_platform_stem.py").write_text(PLATFORM_STEM, encoding="utf-8")
    module = conformance.ScriptTree("platform", tmp_path).load("_platform_stem")

    cases = cases_api.Cases("_platform_stem")
    cases.exclude("WORD_BITS", "platform-dependent: the width of a machine word of this build")
    cases.exclude("BUILD", "platform-dependent: the version text of the running interpreter")
    cases.value("halves", "any-width")
    document = document_for(cases, module, PLATFORM_STEM)
    conformance.parse_document(conformance.render_file(document), name="_platform_stem.json")
    assert conformance.surface_problems(document, PLATFORM_STEM, module) == []
    assert basis.own_source_problems(document, PLATFORM_STEM) == []
    # The category is for a value. A function that reads the platform is effectful; under this name its body
    # still counts among the lines the vectors must run.
    document["surface"]["covered"], document["vectors"] = [], []
    document["surface"]["excluded"]["halves"] = "platform-dependent: claimed for a function, which it is not for"
    assert conformance.surface_problems(document, PLATFORM_STEM, module) == [
        "excluded halves: 'platform-dependent' is for a constant whose value follows the interpreter build or the "
        "platform; this is a function"]
    assert sorted(basis.statement_lines(basis.SourceIndex(PLATFORM_STEM), document["surface"]["excluded"])) == [8]


# ------------------------------------------------------------------------- history

def line_hash(raw: bytes, vector_id: str) -> str:
    return conformance.line_sha256(conformance.vector_lines(raw)[vector_id])


def edited(change) -> bytes:
    document = sample_document()
    change(document)
    return conformance.render_file(document)


def restated(document, digest):
    vector(document, "double:two")["expect"].update(value=5)
    document["ledger"].append({"action": "restate", "id": "double:two", "reason": "a deliberate correction",
                               "previous_sha256": digest})


def test_unchanged_and_added_vectors_keep_history():
    base = sample_bytes()
    assert conformance.history_problems(base, base) == []
    smaller = edited(lambda d: d["vectors"].remove(vector(d, "double:two")))
    assert conformance.history_problems(smaller, base) == []


def test_a_changed_or_removed_committed_vector_is_reported_without_naming_a_way_around():
    base = sample_bytes()
    changed = edited(lambda d: vector(d, "double:two")["expect"].update(value=5))
    removed = edited(lambda d: d["vectors"].remove(vector(d, "double:two")))
    problems = (conformance.history_problems(base, changed, "origin/main (0123)")
                + conformance.history_problems(base, removed, "origin/main (0123)"))
    assert problems == [
        "double:two: differs from its line on origin/main (0123); vectors there are frozen",
        "double:two: is on origin/main (0123) and missing here; vectors there are frozen"]
    assert not [item for item in problems if "restate" in item or "retire" in item or "ledger" in item]


def test_ledger_entries_admit_exactly_the_change_they_record():
    base = sample_bytes()
    digest = line_hash(base, "double:two")
    assert conformance.history_problems(base, edited(lambda d: restated(d, digest))) == []

    def retired(document):
        restated(document, digest)
        document["vectors"].remove(vector(document, "double:two"))
        document["ledger"][-1]["action"] = "retire"
    assert conformance.history_problems(base, edited(retired)) == []


def test_a_hand_written_ledger_entry_does_not_name_the_committed_line():
    base = sample_bytes()
    problems = conformance.history_problems(base, edited(lambda d: restated(d, "0" * 64)))
    assert problems == ["ledger entry for double:two: previous_sha256 is not the sha256 of its line on the "
                        "default branch"]


def test_a_ledger_entry_for_an_unchanged_or_unknown_vector_is_refused():
    base = sample_bytes()
    digest = line_hash(base, "double:two")

    def unchanged(document):
        restated(document, digest)
        vector(document, "double:two")["expect"].update(value=4)
    # The file format already refuses this one: the vector is still the line the entry replaced.
    refused(edited(unchanged), "still the line the entry replaced")
    document = sample_document()
    unchanged(document)
    raw = conformance.render_file(document)
    assert conformance.history_problems(base, raw) == ["double:two: restated in the ledger but unchanged"]

    def unknown(document):
        document["vectors"].append(dict(copy.deepcopy(vector(document, "double:two")), id="double:newer"))
        vector(document, "double:newer")["expect"].update(value=5)
        document["ledger"].append({"action": "restate", "id": "double:newer", "reason": "a deliberate correction",
                                   "previous_sha256": "0" * 64})
    assert conformance.history_problems(base, edited(unknown)) == [
        "ledger entry for double:newer: there is no such vector on the default branch"]


def test_a_file_that_is_not_on_the_default_branch_has_no_ledger():
    assert conformance.history_problems(None, sample_bytes()) == []
    assert conformance.history_problems(None, edited(lambda d: restated(d, "0" * 64)), "origin/main (0123)") == [
        "the ledger has entries, but the file is not on origin/main (0123); an entry records the replacement of a "
        "vector that is"]


def moved_on(document, cut: bytes) -> None:
    """What the default branch did after a branch was cut: restate one vector, add one, retire one."""
    restated(document, line_hash(cut, "double:two"))
    document["vectors"].append(dict(copy.deepcopy(vector(document, "double:two")), id="double:newer"))
    document["vectors"].remove(vector(document, "sign:zero"))
    document["ledger"].append({"action": "retire", "id": "sign:zero", "reason": "the case was withdrawn",
                               "previous_sha256": line_hash(cut, "sign:zero")})


def test_a_branch_that_is_only_behind_the_default_branch_has_no_problem():
    cut = sample_bytes()
    tip = edited(lambda d: moved_on(d, cut))
    baseline, behind = conformance.Baseline(tip, cut, "origin/main (0123)"), ["double:newer", "double:two", "sign:zero"]
    assert conformance.history_report(baseline, cut) == ([], behind)
    own = edited(lambda d: d["vectors"].append(dict(copy.deepcopy(vector(d, "double:two")), id="double:mine")))
    assert conformance.history_report(baseline, own) == ([], behind)
    note = conformance.behind_note(behind, baseline.where)
    assert note == ("origin/main (0123) has added or changed 3 vector(s) of this file since this branch was cut "
                    "(first: double:newer). Merge the default branch into this one; until then they are read as it "
                    "has them")
    # Once merged the same file is held to the tip, line for line.
    merged = conformance.Baseline(tip, tip, "origin/main (0123)")
    assert conformance.history_report(merged, tip) == ([], [])
    assert len(conformance.history_report(merged, cut)[0]) == 3


def test_a_branch_that_is_behind_is_still_held_to_what_it_changed_itself():
    cut = sample_bytes()
    baseline = conformance.Baseline(edited(lambda d: moved_on(d, cut)), cut, "origin/main (0123)")
    changed = edited(lambda d: vector(d, "small:at-limit")["expect"].update(value=9))
    assert conformance.history_report(baseline, changed) == (
        ["small:at-limit: differs from its line on origin/main (0123); vectors there are frozen"],
        ["double:newer", "double:two", "sign:zero"])

    def carried(document):  # a line for a vector the default branch added since, with another expectation
        document["vectors"].append(dict(copy.deepcopy(vector(document, "double:two")), id="double:newer",
                                        expect={"value": 7}))
    assert conformance.history_report(baseline, edited(carried)) == (
        ["double:newer: differs from its line on origin/main (0123); vectors there are frozen"],
        ["double:two", "sign:zero"])
    # A file the branch never had at its cut is held to the tip in full.
    never = conformance.Baseline(cut, None, "origin/main (0123)")
    assert conformance.history_report(never, cut) == ([], [])
    assert conformance.history_report(never, changed)[0] == [
        "small:at-limit: differs from its line on origin/main (0123); vectors there are frozen"]


def test_committed_ledger_entries_are_permanent():
    base = edited(lambda d: restated(d, "0" * 64))
    assert conformance.history_problems(base, sample_bytes())[0] == (
        "the ledger entries on the default branch are not all here, first and unchanged; they are permanent")


# ------------------------------------------------------------------------- binding to the default branch

GIT = shutil.which("git")
needs_git = pytest.mark.skipif(GIT is None, reason="git is not installed")


class Scratch:
    """A git repository holding the sample stem where a real stem lives, with an ``origin/main``."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.checkout = conformance.Checkout(root)
        self.scripts = root / conformance.SOURCE_TREE
        self.vectors = self.checkout.vector_dir
        self.scripts.mkdir(parents=True)
        self.vectors.mkdir(parents=True)
        self.git("init", "--quiet", "--initial-branch", "work")
        shutil.copy(SAMPLE_DIR / f"{STEM}.py", self.scripts)
        shutil.copy(SAMPLE_DIR / "_sample_sibling.py", self.scripts)
        shutil.copy(SAMPLE_DIR / f"{STEM}.cases.py", self.vectors)
        self.first = self.commit("add the stem")
        self.publish()

    def git(self, *args: str) -> str:
        # No hooks, no signing and no identity or default branch from the developer's own configuration.
        environment = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        completed = subprocess.run(
            [GIT, "-C", str(self.root), "-c", "user.name=harness", "-c", "user.email=harness@example.invalid",
             "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", "-c", "core.hooksPath=/dev/null",
             "-c", "init.defaultBranch=work", *args], capture_output=True, check=True, env=environment)
        return completed.stdout.decode("utf-8").strip()

    def commit(self, message: str) -> str:
        self.git("add", "--all")
        self.git("commit", "--quiet", "--allow-empty", "--message", message)
        return self.git("rev-parse", "HEAD")

    def publish(self, commit: str = "HEAD") -> None:
        self.git("update-ref", "refs/remotes/origin/main", commit)

    @property
    def cases(self) -> Path:
        return self.vectors / f"{STEM}.cases.py"

    @property
    def file(self) -> Path:
        return self.vectors / NAME

    def build(self, basis_ref: str = "origin/main") -> bytes:
        return capture.build(STEM, basis_ref, "origin/main", self.checkout)

    def land(self) -> bytes:
        """Build the vector file, commit it and make that commit the default branch tip."""
        raw = self.build(self.first)
        self.file.write_bytes(raw)
        self.commit("add vectors")
        self.publish()
        return raw

    def edit_cases(self, old: str, new: str) -> None:
        text = self.cases.read_text(encoding="utf-8")
        assert text.count(old) == 1, old
        self.cases.write_text(text.replace(old, new), encoding="utf-8")

    def edit_file(self, change) -> None:
        document = json.loads(self.file.read_bytes())
        change(document)
        self.file.write_bytes(conformance.render_file(document))

    def verify(self) -> list[str]:
        return capture.verify(STEM, "origin/main", self.checkout)


@pytest.fixture
def scratch(tmp_path, monkeypatch) -> Scratch:
    monkeypatch.setattr(capture, "HASH_SEEDS", ("1", "2"))
    return Scratch(tmp_path / "repo")


TWO = 'CASES.value("double", "two", args=[2])'


@needs_git
def test_a_build_is_a_valid_vector_file_bound_to_its_basis(scratch):
    raw = scratch.build()
    document = conformance.parse_document(raw, name=NAME)
    assert document["capture"]["commit"] == scratch.first
    assert document["capture"]["source"] == f"{conformance.SOURCE_TREE}/{STEM}.py"
    assert document["coverage"]["executed"] == 39 and document["ledger"] == []
    assert document["capture"]["pinned"] == conformance.PINNED and document["capture"]["dependencies"] == []
    # The file a capture writes is the file every later check agrees with, lazy caches included.
    scratch.file.write_bytes(raw)
    scratch.commit("add vectors")
    scratch.publish()
    assert scratch.verify() == []
    tree = conformance.ScriptTree("scratch", scratch.scripts)
    assert conformance.BasisCheck(tree, conformance.VectorFile(scratch.file, document, None)).check() is None
    scratch.file.unlink()
    assert not scratch.file.exists()


@needs_git
def test_capture_never_writes_inside_pytest(scratch):
    with pytest.raises(capture.CaptureRefused, match="never writes inside pytest"):
        capture.capture(STEM, "origin/main", "origin/main", scratch.checkout)
    assert not scratch.file.exists()


@needs_git
def test_only_the_default_branch_ref_binds_vectors(scratch):
    scratch.git("branch", "main")
    scratch.git("update-ref", "refs/heads/elsewhere", "HEAD")
    for ref in ("main", "elsewhere", "HEAD", scratch.first):
        with pytest.raises(capture.CaptureRefused, match="is not a default-branch ref"):
            capture.build(STEM, scratch.first, ref, scratch.checkout)
        with pytest.raises(capture.CaptureRefused, match="is not a default-branch ref"):
            capture.baseline_of(scratch.checkout, scratch.file, ref)
        assert capture.verify(STEM, ref, scratch.checkout) == [
            f"{ref!r} is not a default-branch ref; vectors are bound to origin/main and to nothing a checkout "
            "can move"]


@needs_git
def test_the_basis_must_be_on_the_default_branch(scratch):
    (scratch.scripts / f"{STEM}.py").write_text(SAMPLE.source(STEM).replace("value * 2", "value * 3"),
                                                encoding="utf-8")
    branch = scratch.commit("a behaviour change on a branch")
    with pytest.raises(capture.CaptureRefused, match="is not an ancestor of origin/main"):
        scratch.build(branch)
    capture.require_ancestor(scratch.checkout, scratch.first, "origin/main")
    with pytest.raises(capture.CaptureRefused, match="does not name a commit here"):
        scratch.build("no-such-ref")


@needs_git
def test_the_baseline_is_the_default_branch_tip_even_when_this_branch_never_had_the_file(scratch):
    raw = scratch.land()
    scratch.git("checkout", "--quiet", "--detach", scratch.first)
    assert not scratch.file.exists()
    baseline = capture.baseline_of(scratch.checkout, scratch.file, "origin/main")
    assert baseline.tip == raw and baseline.cut is None and baseline.where.startswith("origin/main (")
    # An exact copy of what the default branch has is fine; a copy with another expectation is not.
    scratch.file.write_bytes(raw)
    assert conformance.history_report(baseline, raw) == ([], [])
    scratch.file.write_bytes(raw.replace(b'"expect": {"value": 4}', b'"expect": {"value": 5}'))
    problems, behind = conformance.history_report(baseline, scratch.file.read_bytes())
    assert behind == []
    assert len(problems) == 1 and problems[0].startswith("double:two: differs from its line on origin/main (")
    with pytest.raises(capture.CaptureRefused, match="has changed _sample_stem.json since this branch was cut; "
                                                     "merge the default branch"):
        scratch.build(scratch.first)


@needs_git
def test_without_the_default_branch_there_is_no_baseline_and_capture_refuses(scratch):
    scratch.git("update-ref", "-d", "refs/remotes/origin/main")
    scratch.git("branch", "main")
    with pytest.raises(conformance.HistoryUnavailable, match="none of .'origin/main'. is in this checkout"):
        scratch.checkout.baseline(scratch.file)
    with pytest.raises(capture.CaptureRefused, match="does not name a commit here"):
        scratch.build(scratch.first)


@needs_git
def test_a_branch_behind_the_default_branch_is_told_to_merge_and_does_not_fail(scratch, monkeypatch):
    scratch.land()
    scratch.git("checkout", "--quiet", "-b", "mainline")
    # The default branch moves on: one vector restated, and a vector file for a stem this branch never had.
    scratch.edit_cases(TWO, 'CASES.value("double", "two", args=[5])\n'
                            'CASES.restate("double:two", "the input was meant to be five")')
    scratch.file.write_bytes(scratch.build(scratch.first))
    (scratch.vectors / "_other_stem.json").write_bytes(b"{}\n")
    scratch.commit("restate a vector and add a stem")
    scratch.publish()
    scratch.git("checkout", "--quiet", "work")
    (scratch.root / "unrelated.txt").write_text("work in flight\n", encoding="utf-8")
    scratch.commit("unrelated work")
    monkeypatch.setattr(conformance, "HERE", scratch.checkout)
    check = conformance.HistoryCheck(conformance.VectorFile(scratch.file, None, None))

    baseline = scratch.checkout.baseline(scratch.file)
    assert baseline.cut != baseline.tip
    assert conformance.history_report(baseline, scratch.file.read_bytes()) == ([], ["double:two"])
    reason = check.check()  # a reason to skip, not a failure
    assert reason.startswith("_sample_stem: origin/main (") and "Merge the default branch into this one" in reason
    assert scratch.checkout.missing_vector_files()[:2] == ([], ["_other_stem.json"])
    problems = scratch.verify()
    assert len(problems) == 1 and "Merge the default branch into this one" in problems[0]
    assert capture.verify("_other_stem", "origin/main", scratch.checkout)[0].endswith(
        "has gained _other_stem.json since this branch was cut; merge the default branch into this one")
    with pytest.raises(capture.CaptureRefused, match="has changed _sample_stem.json since this branch was cut; "
                                                     "merge the default branch into this one, then capture"):
        scratch.build(scratch.first)

    # What the branch changes itself in a frozen vector fails as before, with the note beside it.
    scratch.edit_file(lambda d: vector(d, "small:at-limit")["expect"].update(value=9))
    with pytest.raises(AssertionError, match="small:at-limit: differs from its line on origin/main .*frozen. Also: "
                                             "origin/main .* has added or changed 1 vector"):
        check.check()
    scratch.git("checkout", "--quiet", "--", ".")
    # A vector file the branch deletes is a failure, behind or not.
    scratch.file.unlink()
    assert scratch.checkout.missing_vector_files()[:2] == (["_sample_stem.json"], ["_other_stem.json"])
    scratch.git("checkout", "--quiet", "--", ".")

    scratch.git("merge", "--quiet", "--no-edit", "mainline")
    assert check.check() is None
    assert scratch.checkout.missing_vector_files()[:2] == ([], [])
    assert scratch.verify() == []


@needs_git
def test_history_names_git_when_git_is_what_is_missing(tmp_path, monkeypatch):
    checkout = conformance.Checkout(tmp_path)
    with pytest.raises(conformance.HistoryUnavailable, match=r"git cannot read this checkout \(fatal: not a git "
                                                             "repository"):
        checkout.baseline(tmp_path / "x.json")

    def absent(*args, **kwargs):
        raise FileNotFoundError(2, "No such file or directory")
    monkeypatch.setattr(conformance.subprocess, "run", absent)
    with pytest.raises(conformance.HistoryUnavailable, match=r"git cannot be run here \(No such file or directory\)"):
        checkout.missing_vector_files()
    monkeypatch.setattr(conformance, "HERE", checkout)
    reason = conformance.HistoryCheck(conformance.VectorFile(tmp_path / "x.json", None, None)).check()
    assert reason == "history not checked: git cannot be run here (No such file or directory)"


@needs_git
def test_a_committed_vector_cannot_change_or_vanish_through_a_new_capture(scratch):
    scratch.land()
    scratch.edit_cases(TWO, 'CASES.value("double", "two", args=[5])')
    with pytest.raises(capture.CaptureRefused, match="double:two: differs from its line on origin/main"):
        scratch.build(scratch.first)
    scratch.edit_cases('CASES.value("double", "two", args=[5])', 'CASES.value("double", "four", args=[4])')
    with pytest.raises(capture.CaptureRefused, match="double:two: is on origin/main .* and missing here"):
        scratch.build(scratch.first)
    scratch.file.unlink()  # the working copy is not the baseline
    with pytest.raises(capture.CaptureRefused, match="double:two: is on origin/main .* and missing here"):
        scratch.build(scratch.first)


def test_a_cases_file_is_read_from_its_source_and_never_from_cached_bytecode(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "dont_write_bytecode", False)
    path = tmp_path / f"{STEM}.cases.py"
    text = (SAMPLE_DIR / f"{STEM}.cases.py").read_text(encoding="utf-8")
    assert text.count(TWO) == 1
    path.write_text(text, encoding="utf-8")
    before = path.stat()

    def double_two() -> tuple:
        return next(case.args for case in cases_api.load_cases(STEM, path).cases if case.id == "double:two")

    assert double_two() == (2,)
    # An edit of one digit, with the size and the modification time the file had: all a bytecode cache checks.
    path.write_text(text.replace(TWO, TWO.replace("[2]", "[5]")), encoding="utf-8")
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert (path.stat().st_size, path.stat().st_mtime_ns) == (before.st_size, before.st_mtime_ns)
    assert double_two() == (5,)
    assert not (tmp_path / "__pycache__").exists() and f"conformance_cases_{STEM}" not in sys.modules


@needs_git
def test_a_ledger_entry_is_written_by_capture_and_must_record_a_real_change(scratch):
    base = scratch.land()
    scratch.edit_cases(TWO, 'CASES.value("double", "two", args=[5])\n'
                            'CASES.restate("double:two", "the input was meant to be five")')
    document = conformance.parse_document(scratch.build(scratch.first), name=NAME)
    assert document["ledger"] == [{"action": "restate", "id": "double:two",
                                   "reason": "the input was meant to be five",
                                   "previous_sha256": line_hash(base, "double:two")}]
    scratch.edit_cases('args=[5])\nCASES.restate', 'args=[2])\nCASES.restate')
    with pytest.raises(capture.CaptureRefused, match=r"restate\(double:two\): the vector is unchanged"):
        scratch.build(scratch.first)
    scratch.edit_cases('CASES.restate("double:two"', 'CASES.retire("double:two"')
    with pytest.raises(capture.CaptureRefused, match=r"retire\(double:two\): its case is still in the cases file"):
        scratch.build(scratch.first)
    scratch.edit_cases('CASES.retire("double:two"', 'CASES.retire("double:never"')
    with pytest.raises(capture.CaptureRefused, match=r"retire\(double:never\): there is no such vector"):
        scratch.build(scratch.first)


@needs_git
def test_verify_accepts_a_capture_and_names_every_tampered_binding(scratch):
    scratch.land()
    assert scratch.verify() == []
    original = scratch.file.read_bytes()
    tampered = {
        "capture.tree": lambda d: d["capture"].update(tree="2" * 40),
        "capture.source_sha256 is not the sha256": lambda d: d["capture"].update(source_sha256="3" * 64),
        "captured under Python 3.1.0": lambda d: d["capture"].update(python="3.1.0"),
        "is not an ancestor of origin/main": lambda d: d["capture"].update(commit="4" * 40),
        "double:two: is not what": lambda d: vector(d, "double:two")["expect"].update(value=5),
        "coverage header": lambda d: (d["coverage"].update(executed=38, statements=41)),
        "captured with dependencies [['PyYAML', '0']]": lambda d: d["capture"].update(dependencies=[["PyYAML", "0"]]),
    }
    for expected, change in tampered.items():
        scratch.edit_file(change)
        assert any(expected in problem for problem in scratch.verify()), expected
        scratch.file.write_bytes(original)
    assert scratch.verify() == []


@needs_git
def test_verify_catches_an_expectation_changed_together_with_the_stem(scratch):
    scratch.land()
    stem_path = scratch.scripts / f"{STEM}.py"
    stem_path.write_text(stem_path.read_text(encoding="utf-8").replace("value * 2", "value * 3"), encoding="utf-8")
    digest = line_hash(scratch.file.read_bytes(), "double:two")
    scratch.edit_cases(TWO, TWO + '\nCASES.restate("double:two", "the stem now triples its argument")')
    scratch.edit_file(lambda d: restated(d, digest) or vector(d, "double:two")["expect"].update(value=6)
                      or d["ledger"][-1].update(reason="the stem now triples its argument"))
    # History, format and the cases cross-check all accept this: the ledger is consistent by hand.
    document = conformance.parse_document(scratch.file.read_bytes(), name=NAME)
    assert conformance.history_report(scratch.checkout.baseline(scratch.file), scratch.file.read_bytes()) == ([], [])
    module = conformance.ScriptTree("tripled", scratch.scripts).load(STEM)
    assert cases_api.cases_problems(document, cases_api.load_cases(STEM, scratch.cases), module) == []
    assert not conformance.differences(vector(document, "double:two")["expect"],
                                       conformance.run_vector(module, vector(document, "double:two")))
    # Only the recorded basis knows what the stem did.
    assert any("double:two: is not what" in problem and "expected 6, observed 4" in problem
               for problem in scratch.verify())


@needs_git
def test_verify_all_covers_every_stem_here_and_on_the_default_branch(scratch):
    scratch.land()
    assert capture.all_stems("origin/main", scratch.checkout) == [STEM]
    scratch.file.unlink()
    scratch.cases.unlink()
    assert capture.all_stems("origin/main", scratch.checkout) == [STEM]
    problems = scratch.verify()
    assert len(problems) == 1 and problems[0].startswith(f"{NAME} is missing although it is on origin/main (")


@needs_git
def test_capture_refuses_a_basis_where_the_stem_does_not_hold_its_source(scratch):
    (scratch.scripts / f"{STEM}.py").write_text("from library_core.sample import *  # noqa: F403\n", encoding="utf-8")
    scratch.commit("the stem becomes a re-export")
    scratch.publish()
    with pytest.raises(capture.CaptureRefused) as refusal:
        scratch.build()
    assert str(refusal.value).strip() == (
        "_sample_stem.py imports library_core.sample, which is neither the standard library, a sibling script nor "
        "an installed dependency that pyproject.toml declares")
    assert scratch.build(scratch.first)  # the last commit where it did is still a basis


@needs_git
def test_capture_refuses_a_thin_cases_file_and_a_guard_that_does_not_matter(scratch):
    text = scratch.cases.read_text(encoding="utf-8")
    scratch.cases.write_text("\n".join(line for line in text.splitlines() if '"sign", "zero"' not in line) + "\n",
                             encoding="utf-8")
    with pytest.raises(capture.CaptureRefused, match="2 of 42 statement lines are executed by no vector"):
        scratch.build()
    assert ', backstop=("value < 0", 1)' in text
    scratch.cases.write_text(text.replace(', backstop=("value < 0", 1)', ""), encoding="utf-8")
    with pytest.raises(capture.CaptureRefused, match="small:negative-fraction: still refused identically"):
        scratch.build()


@needs_git
def test_capture_takes_a_private_function_of_the_basis_stem_as_a_target(scratch):
    stem = scratch.scripts / f"{STEM}.py"
    stem.write_text(stem.read_text(encoding="utf-8") + "\n\ndef _half(value):\n    return value // 2\n",
                    encoding="utf-8")
    scratch.commit("a private helper")
    scratch.publish()
    scratch.edit_cases(TWO, TWO + '\nCASES.value("_half", "four", args=[4])')
    document = conformance.parse_document(scratch.build(), name=NAME)
    assert vector(document, "_half:four")["expect"] == {"value": 2} and "_half" in document["surface"]["covered"]


@needs_git
def test_capture_names_a_public_name_without_vectors_together_with_what_it_refuses_first(scratch):
    scratch.edit_cases('CASES.exclude("Plain", "stateful: holds no dataclass state the harness can record")\n', "")
    unlisted = "public Plain is neither covered by a vector nor excluded with a reason"
    with pytest.raises(capture.CaptureRefused) as refusal:
        scratch.build()
    said = str(refusal.value).strip().split("\n  ")
    assert said[0] == unlisted and "statement lines are executed by no vector" in said[1] and len(said) == 2
    scratch.edit_cases(TWO, 'CASES.value("double", "two", args=["2"])')
    with pytest.raises(capture.CaptureRefused) as refusal:
        scratch.build()
    assert str(refusal.value).strip().split("\n  ") == [
        unlisted, "double:two: declared a value but the outcome is a refusal stem.SampleError 'sample_int_required'"]


def test_a_capture_without_a_recorded_build_is_told_to_capture_again():
    recorded, used = [["PyYAML", "6.0.3"], ["other", "1"]], [["PyYAML", "6.0.3", {"with_libyaml": True}], ["other", "1"]]
    assert capture.dependency_difference(recorded, used) == (
        "the capture does not record the build of PyYAML ({'with_libyaml': True} here); capture again, which "
        "changes the capture line and no vector")
    for other in ([["PyYAML", "6.0.2"], ["other", "1"]], [["PyYAML", "6.0.3", {"with_libyaml": False}], ["other", "1"]],
                  [["PyYAML", "6.0.3"]]):
        assert capture.dependency_difference(other, used).startswith("captured with dependencies [['PyYAML', ")


ORDER_STEM = '''"""A stem whose result depends on string hashing."""


def members():
    return list({"alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta"})


def steady():
    return sorted({"alpha", "beta"})
'''


def test_a_hash_order_dependent_outcome_is_refused_before_anything_is_written(tmp_path):
    (tmp_path / "_order_stem.py").write_text(ORDER_STEM, encoding="utf-8")
    module = conformance.ScriptTree("order", tmp_path).load("_order_stem")
    cases = cases_api.Cases("_order_stem")
    cases.value("members", "all")
    cases.value("steady", "all")
    document = document_for(cases, module, ORDER_STEM)
    document["capture"]["source"] = "scripts/_order_stem.py"
    problems, modules = capture.replay_report(tmp_path, "_order_stem", conformance.render_file(document))
    assert modules == set() and problems and all("the stem depends on hash order or keeps state" in item and "members:all" in item
                            and "steady:all" not in item for item in problems)
    assert len(capture.HASH_SEEDS) >= 2 and len(set(capture.HASH_SEEDS)) == len(capture.HASH_SEEDS)
    document["vectors"] = [item for item in document["vectors"] if item["id"] == "steady:all"]
    document["surface"]["covered"] = ["steady"]
    document["coverage"].update(statements=1, executed=1)
    assert capture.replay_report(tmp_path, "_order_stem", conformance.render_file(document)) == ([], set())


def test_a_replay_that_hangs_is_stopped_and_reported(tmp_path, monkeypatch):
    quick = "def wait():\n    return 1\n"
    (tmp_path / "_wait_stem.py").write_text(quick, encoding="utf-8")
    cases = cases_api.Cases("_wait_stem")
    cases.value("wait", "once")
    document = document_for(cases, conformance.ScriptTree("wait", tmp_path).load("_wait_stem"), quick)
    document["capture"]["source"] = "scripts/_wait_stem.py"
    (tmp_path / "_wait_stem.py").write_text("import time\n\n\ndef wait():\n    time.sleep(60)\n    return 1\n",
                                            encoding="utf-8")
    monkeypatch.setattr(capture, "HASH_SEEDS", ("1",))
    monkeypatch.setattr(capture, "REPLAY_TIMEOUT", 2)
    assert capture.replay_report(tmp_path, "_wait_stem", conformance.render_file(document)) == ([
        "under PYTHONHASHSEED=1 the replay did not finish in 2 seconds; a vector hangs or the stem waits for "
        "something"], set())


IMPORTING_STEM = '''def parsed(text):
    import yaml

    return yaml.safe_load(text)
'''


def test_the_replay_reports_what_the_stem_imports_while_it_runs(tmp_path, monkeypatch):
    pytest.importorskip("yaml")
    (tmp_path / "_importing_stem.py").write_text(IMPORTING_STEM, encoding="utf-8")
    cases = cases_api.Cases("_importing_stem")
    cases.value("parsed", "mapping", args=["a: 1"])
    module = conformance.ScriptTree("importing", tmp_path).load("_importing_stem")
    document = document_for(cases, module, IMPORTING_STEM)
    document["capture"]["source"] = "scripts/_importing_stem.py"
    monkeypatch.setattr(capture, "HASH_SEEDS", ("1",))
    problems, modules = capture.replay_report(tmp_path, "_importing_stem", conformance.render_file(document))
    assert problems == [] and "yaml" in modules and "pytest" not in modules
    used, undeclared = capture.dependency_report(modules, conformance.REPO_ROOT / "pyproject.toml", "_importing_stem")
    assert used == [conformance.dependency_entry("PyYAML")] and len(used[0]) == 3 and undeclared == []


def test_a_stem_that_keeps_state_between_calls_is_refused_on_replay(tmp_path):
    (tmp_path / "_state_stem.py").write_text("SEEN = []\n\n\ndef count(value):\n    SEEN.append(value)\n"
                                             "    return len(SEEN)\n", encoding="utf-8")
    module = conformance.ScriptTree("state", tmp_path).load("_state_stem")
    cases = cases_api.Cases("_state_stem")
    cases.value("count", "first", args=[1])
    vectors = [cases_api.build_vector(cases.cases[0], capture.fresh_module(tmp_path, "_state_stem"))[0]]
    assert module is not None and "two runs disagree" in cases_api.build_vector(cases.cases[0], module)[1][0]
    vectors.append(dict(vectors[0], id="count:second", expect={"value": 2}))
    problems = capture.replay_problems(tmp_path, "_state_stem", vectors)
    assert problems and all("a fresh load disagrees" in item for item in problems)


# ------------------------------------------------------------------------- text, depth and the stack

HIGH, LOW = chr(0xD83D), chr(0xDE00)
#: A literal "\ud83d\ude00" in Python source is already the one character, so the pair is put together here.
TEXTS = {"high-then-low": HIGH + LOW, "low-then-high": LOW + HIGH, "lone-high": f"a{HIGH}b", "lone-low": f"a{LOW}b",
         "astral": "\U0001f600"}
POSITIONS = {
    "value": lambda text: text,
    "list-item": lambda text: [text, 1],
    "tuple-item": lambda text: (text,),
    "dict-key": lambda text: {text: 1},
    "dict-value": lambda text: {"k": text},
    "set-member": lambda text: {text},
    "frozenset-member": lambda text: frozenset({text}),
    "path": lambda text: PurePosixPath(f"d/{text}"),
    "exception-argument": lambda text: ValueError(text, 2),
    "exception-message": lambda text: KeyError(text),
    "nested": lambda text: [{(text,): {text: [OSError(2, text)]}}],
}


@pytest.mark.parametrize("text", TEXTS)
@pytest.mark.parametrize("position", POSITIONS)
def test_a_string_is_the_same_string_after_the_file_wherever_it_stands(position, text):
    value = POSITIONS[position](TEXTS[text])
    encoded = conformance.encode(value, PLAIN)
    stored = json.loads(conformance.canonical(encoded))  # what a vector file holds once written and read again
    assert conformance.canonical(stored) == conformance.canonical(encoded)
    conformance.check_value(stored, "value", output=False)
    rebuilt = conformance.decode(stored, PLAIN)
    assert ascii(rebuilt) == ascii(value) and type(rebuilt) is type(value)
    # Two surrogates side by side are never mistaken for the character they would spell.
    other = POSITIONS[position](TEXTS["astral" if text != "astral" else "high-then-low"])
    assert conformance.canonical(conformance.encode(other, PLAIN)) != conformance.canonical(encoded)
    assert ("$str" in conformance.canonical(encoded)) == (text == "high-then-low")


def test_the_cut_string_form_is_only_ever_the_canonical_one():
    assert conformance.encode_text(HIGH + HIGH + LOW + LOW) == {"$str": [HIGH + HIGH, LOW + LOW]}
    assert conformance.text_of({"$str": [HIGH, LOW]}) == HIGH + LOW and conformance.text_of("a") == "a"
    for tree in ({"$str": ["a", "b"]}, {"$str": [HIGH + LOW]}, {"$str": [HIGH]}, {"$str": "ab"}, {"$str": [HIGH, 1]}):
        with pytest.raises(conformance.VectorFormatError, match="pieces of a string cut between"):
            conformance.check_value(tree, "value", output=False)


TEXT_STEM = '''from dataclasses import dataclass


class Refused(ValueError):
    def __init__(self, text):
        super().__init__(text)
        self.detail = {text: [text]}
        self.add_note(text)


@dataclass
class Holder:
    text: str

    def held(self):
        return self.text


def same(value, also=None):
    return [value, also]


def refuse(text):
    raise Refused(text)
'''


def test_a_vector_keeps_every_string_through_its_file(tmp_path):
    (tmp_path / "_text_stem.py").write_text(TEXT_STEM, encoding="utf-8")
    module = conformance.ScriptTree("text", tmp_path).load("_text_stem")
    cases = cases_api.Cases("_text_stem")
    cases.exclude("Refused", "exception-class: every refuse vector raises it")
    cases.value("Holder", "built", args=["x"])
    for slug, text in TEXTS.items():
        cases.value("same", slug, args=[text], kwargs={"also": {text: (text,)}})
        cases.refusal("refuse", slug, args=[text], raises="stem.Refused", message=text, guard="raise Refused(text)")
        cases.value("Holder.held", slug, receiver=cases_api.new(text=text))
    built = document_for(cases, module, TEXT_STEM)
    raw = conformance.render_file(built)
    document = conformance.parse_document(raw, name="_text_stem.json")
    assert cases_api.cases_problems(document, cases, module) == []
    for stored in document["vectors"]:
        assert conformance.observed_differences(module, stored) == []
    for slug, text in TEXTS.items():
        assert conformance.decode(vector(document, f"same:{slug}")["args"][0], module) == text
        refusal = vector(document, f"refuse:{slug}")["expect"]["refusal"]
        assert conformance.text_of(refusal["message"]) == text
        assert conformance.decode(refusal["args"][0], module) == text
        assert conformance.decode(refusal["notes"], module) == [text]
        assert conformance.decode(dict(refusal["attributes"])["detail"], module) == {text: [text]}
        assert conformance.decode(vector(document, f"Holder.held:{slug}")["expect"]["value"], module) == text
    pair, astral = (conformance.canonical({key: item for key, item in vector(document, f"same:{slug}").items()
                                           if key != "id"}) for slug in ("high-then-low", "astral"))
    assert pair != astral
    # Where a string cannot be stored cut, it is refused and never silently joined.
    with pytest.raises(ValueError, match="is not an identifier"):
        cases.value("same", "keyword-name", kwargs={HIGH + LOW: 1})
    with pytest.raises(conformance.VectorFormatError, match="a reason of at least"):
        cases.exclude("same", f"stateful: {HIGH}{LOW} is in this reason")
    with pytest.raises(ValueError, match="a source fragment is"):
        cases.refusal("refuse", "fragment", args=["x"], raises="stem.Refused", message="x", guard=HIGH + LOW)
    error = ValueError("x")
    vars(error)[HIGH + LOW] = 1
    with pytest.raises(conformance.Unencodable, match="exception attribute name"):
        conformance.describe_refusal(error, PLAIN)


NESTS = {"list": lambda inner: [inner], "tuple": lambda inner: (inner,), "dict": lambda inner: {"k": inner},
         "frozenset": lambda inner: frozenset({inner}), "exception": lambda inner: ValueError(inner)}


def nested(kind: str, depth: int):
    value = "leaf"
    for _ in range(depth):
        value = NESTS[kind](value)
    return value


@pytest.mark.parametrize("kind", NESTS)
def test_a_value_may_nest_as_deep_as_the_stated_limit_and_no_deeper(kind):
    assert conformance.MAX_DEPTH == 200
    encoded = conformance.encode(nested(kind, conformance.MAX_DEPTH), PLAIN)
    stored = json.loads(conformance.canonical(encoded))
    conformance.check_value(stored, "value", output=False)
    rebuilt = conformance.decode(stored, PLAIN)
    assert conformance.canonical(conformance.encode(rebuilt, PLAIN)) == conformance.canonical(encoded)
    assert len(list(conformance.exception_records(stored))) == (conformance.MAX_DEPTH if kind == "exception" else 0)
    with pytest.raises(conformance.Unencodable, match="nested more than 200 containers deep; 200 is the limit"):
        conformance.encode(nested(kind, conformance.MAX_DEPTH + 1), PLAIN)
    deeper = {"list": [stored], "tuple": {"$tuple": [stored]}, "dict": {"$dict": [["k", stored]]},
              "frozenset": {"$frozenset": [stored]}, "exception": [stored]}[kind]
    with pytest.raises(conformance.VectorFormatError, match="nested more than 200 containers deep"):
        conformance.check_value(deeper, "value", output=False)


DEPTH_STEM = "def same(value):\n    return value\n\n\ndef wrap(value):\n    return [value]\n"


def test_a_value_deeper_than_the_limit_is_refused_under_the_case_id(tmp_path):
    (tmp_path / "_depth_stem.py").write_text(DEPTH_STEM, encoding="utf-8")
    module = conformance.ScriptTree("depth", tmp_path).load("_depth_stem")
    cases = cases_api.Cases("_depth_stem")
    cases.value("same", "at-the-limit", args=[nested("dict", 200)])
    cases.value("wrap", "shallow", args=[1])
    document = conformance.parse_document(conformance.render_file(document_for(cases, module, DEPTH_STEM)),
                                          name="_depth_stem.json")
    assert conformance.observed_differences(module, document["vectors"][0]) == []
    changed = json.loads(json.dumps(document["vectors"][0]))
    changed["expect"]["value"] = conformance.encode(nested("dict", 199), module)
    assert len(conformance.observed_differences(module, changed)) == 1  # also where the difference is 200 deep
    refused_cases = cases_api.Cases("_depth_stem")
    refused_cases.value("same", "one-too-deep", args=[nested("list", 201)])
    refused_cases.value("wrap", "result-too-deep", args=[nested("list", 200)])
    refused_cases.value("same", "far-too-deep", args=[nested("list", 100_000)])
    said = [cases_api.build_vector(case, module) for case in refused_cases.cases]
    assert [built for built, _ in said] == [None, None, None]
    assert said[0][1] == ["same:one-too-deep: its inputs cannot be built or recorded (Unencodable: a value nested "
                          "more than 200 containers deep; 200 is the limit for a recorded value)"]
    assert said[1][1][0].startswith("wrap:result-too-deep: its outcome cannot be recorded: a value nested more "
                                    "than 200 containers deep; 200 is the limit for a recorded value.")
    assert re.fullmatch(r"same:far-too-deep: its inputs .*\b200\b.*", said[2][1][0])


STACK_STEM = '''import sys
from contextvars import ContextVar

SCOPE = ContextVar("scope", default="none")


def frames():
    count, frame = 0, sys._getframe()
    while frame is not None:
        count, frame = count + 1, frame.f_back
    return count


def room(used=0):
    try:
        return room(used + 1)
    except RecursionError:
        return used


def sink(depth):
    return sink(depth + 1)


def caught():
    try:
        sink(0)
    except RecursionError as error:
        raise ValueError("too deep") from error


def enter(name):
    SCOPE.set(name)
    return SCOPE.get()


def scope():
    return SCOPE.get()


def after(value):
    if value < 0:
        raise ValueError("negative")
    doubled = value * 2
    return doubled
'''


def stack_cases() -> cases_api.Cases:
    cases = cases_api.Cases("_stack_stem")
    cases.exclude("SCOPE", "unencodable: a context variable, which has no encoding")
    cases.refusal_only("caught", "it exists to turn the recursion error into a refusal of its own")
    cases.exclude("sink", "covered-through: caught and room run into the recursion limit the same way")
    # First on purpose: whatever a recursion error switches off must not hide what runs after it.
    cases.refusal("caught", "recursion", raises="builtins.ValueError", message="too deep",
                  guard='raise ValueError("too deep") from error')
    cases.value("room", "to-the-limit")
    cases.value("frames", "below-the-stem")
    cases.value("enter", "sets-a-scope", args=["inner"])
    cases.value("scope", "sees-none-left-by-an-earlier-vector")
    cases.value("after", "positive", args=[2])
    cases.refusal("after", "negative", args=[-1], raises="builtins.ValueError", message="negative", guard="value < 0")
    return cases


def stack_module(tmp_path) -> ModuleType:
    (tmp_path / "_stack_stem.py").write_text(STACK_STEM, encoding="utf-8")
    return conformance.ScriptTree(f"stack-{tmp_path.name}", tmp_path).load("_stack_stem")


def test_a_vector_meets_the_same_stack_and_an_empty_context_however_it_is_run(tmp_path):
    module = stack_module(tmp_path)
    document = document_for(stack_cases(), module, STACK_STEM)
    by_id = {item["id"]: item["expect"] for item in document["vectors"]}
    # The stem's own frame and three of the harness, whoever calls: nothing of pytest is below a vector.
    assert by_id["frames:below-the-stem"] == {"value": 4}
    assert by_id["room:to-the-limit"] == {"value": conformance.PINNED["recursion_limit"] - 4}
    assert by_id["caught:recursion"]["refusal"]["cause"] == "builtins.RecursionError"
    assert by_id["enter:sets-a-scope"] == {"value": "inner"}
    assert by_id["scope:sees-none-left-by-an-earlier-vector"] == {"value": "none"}

    def from_depth(depth: int, stored: dict) -> dict:
        return conformance.run_vector(module, stored) if depth == 0 else from_depth(depth - 1, stored)

    for stored in document["vectors"]:
        assert from_depth(300, stored) == stored["expect"]
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(limit + 5000)
    try:
        assert [conformance.run_vector(module, stored) for stored in document["vectors"]] == [
            stored["expect"] for stored in document["vectors"]]
    finally:
        sys.setrecursionlimit(limit)
    assert sys.getrecursionlimit() == limit
    # And the same in a bare interpreter, under another hash seed: the replay is a process of its own.
    document["capture"]["source"] = "scripts/_stack_stem.py"
    assert capture.replay_report(tmp_path, "_stack_stem", conformance.render_file(document)) == ([], set())


def test_what_a_vector_raises_in_the_harness_reaches_the_caller():
    def fails():
        raise KeyError("from the other thread")

    with pytest.raises(KeyError, match="from the other thread"):
        conformance.on_fresh_stack(fails)
    assert conformance.on_fresh_stack(lambda left, right: left + right, 1, 2) == 3
    assert threading.stack_size() != conformance.STACK_BYTES  # the size is put back once the thread has started


def test_executed_lines_do_not_depend_on_the_order_of_the_vectors(tmp_path):
    module = stack_module(tmp_path)
    cases = stack_cases()

    def fresh() -> ModuleType:
        return conformance.ScriptTree("stack-fresh", tmp_path).fresh("_stack_stem")

    document = document_for(cases, fresh, STACK_STEM)
    assert module is not None and document["vectors"][0]["id"] == "caught:recursion"
    assert document["coverage"]["executed"] == document["coverage"]["statements"] == 18
    for order in (document["vectors"], list(reversed(document["vectors"])), document["vectors"][3:]
                  + document["vectors"][:3]):
        record, problems = basis.coverage_record(order, cases.excluded, cases.unreached_lines, STACK_STEM, fresh)
        assert problems == [] and record == document["coverage"]
    lines, calls = basis.executed(fresh(), document["vectors"][:1])
    assert lines == {22, 26, 27, 28, 29} and calls == {(21, "sink"), (25, "caught")}
    # Guards are removed through the same instrumented stem, the recursion first; and both replay orders agree.
    assert basis.guard_removal_problems(document, tmp_path) == []
    assert capture.replay_problems(tmp_path, "_stack_stem", document["vectors"]) == []


def test_recording_executed_lines_leaves_no_tool_and_no_trace_function_behind():
    def marker(frame, event, argument):
        return None

    tools = [sys.monitoring.get_tool(number) for number in range(6)]
    previous = sys.gettrace()
    sys.settrace(marker)
    try:
        basis.executed(sample_module(), sample_document()["vectors"])
        assert sys.gettrace() is marker
    finally:
        sys.settrace(previous)
    assert [sys.monitoring.get_tool(number) for number in range(6)] == tools
    # A tool somebody else holds is left alone: the recording takes one that is free.
    taken = basis._free_tool()
    sys.monitoring.use_tool_id(taken, "somebody-else")
    try:
        assert basis._free_tool() != taken
        lines, _ = basis.executed(sample_fresh(), sample_document()["vectors"])
        assert lines and sys.monitoring.get_tool(taken) == "somebody-else"
    finally:
        sys.monitoring.free_tool_id(taken)


def test_an_outcome_that_is_the_interpreter_running_out_is_not_frozen(tmp_path):
    module = stack_module(tmp_path)
    cases = cases_api.Cases("_stack_stem")
    cases.refusal("sink", "forever", args=[0], raises="builtins.RecursionError",
                  message="maximum recursion depth exceeded", guard="sink(depth + 1)")
    _, problems = cases_api.build_vector(cases.cases[0], module)
    assert len(problems) == 1 and problems[0].startswith(
        "sink:forever: the stem lets RecursionError out: that follows the interpreter's stack and memory and the "
        "stem's own call depth")
    assert conformance.resource_problem({"value": "Stack overflow (used 16352 kB) while decoding"}).startswith(
        "the outcome quotes how much stack the interpreter had used")
    assert conformance.resource_problem(conformance.run_vector(module, {
        "id": "x:y", "kind": "call", "target": "caught", "receiver": None, "args": [], "kwargs": []})) is None
    memory = conformance.describe_refusal(MemoryError(), PLAIN)
    assert conformance.resource_problem({"refusal": memory}).startswith("the stem lets MemoryError out")


# ------------------------------------------------------------------------- the interpreter a file was captured under

def with_capture(**changes) -> conformance.VectorFile:
    document = sample_document()
    document["capture"].update(python=".".join(str(part) for part in sys.version_info[:3]), **changes)
    parsed = conformance.parse_document(conformance.render_file(document), name=NAME)
    return conformance.VectorFile(SAMPLE_DIR / NAME, parsed, None)


def test_a_build_fact_is_recorded_with_the_distribution_it_belongs_to():
    yaml = pytest.importorskip("yaml")
    entry = conformance.dependency_entry("PyYAML")
    assert entry == ["PyYAML", yaml.__version__, {"with_libyaml": bool(yaml.__with_libyaml__)}]
    assert conformance.build_facts("py_yaml".replace("_", "")) == entry[2] and conformance.build_facts("pytest") == {}
    assert conformance.dependency_entry("pytest") == ["pytest", pytest.__version__]
    assert conformance.environment_differences(with_capture(dependencies=[entry]).document["capture"]) == ([], [])
    # A file from before the fact was recorded says nothing about it, and nothing is held against it.
    assert conformance.environment_differences(with_capture(dependencies=[entry[:2]]).document["capture"]) == ([], [])
    for malformed in ({}, {"with_libyaml": [True]}, {"": True}, "libyaml"):
        with pytest.raises(conformance.VectorFormatError, match=r"capture\.dependencies: expected"):
            with_capture(dependencies=[[*entry[:2], malformed]])


def test_another_build_or_version_fails_one_test_that_names_it_and_only_when_an_outcome_differs():
    yaml = pytest.importorskip("yaml")
    other_build = ["PyYAML", yaml.__version__, {"with_libyaml": not yaml.__with_libyaml__}]
    file = with_capture(dependencies=[other_build])
    fatal, other = conformance.environment_differences(file.document["capture"])
    assert fatal == [] and other == [
        f"captured with a PyYAML build where {{'with_libyaml': {not yaml.__with_libyaml__}}}, running one where "
        f"{{'with_libyaml': {bool(yaml.__with_libyaml__)}}}"]
    suite = conformance.Suite("module", [file])
    assert suite.vector_checks() and all(check.elsewhere and "reported once, by test_vector_file_is_well_formed"
                                         in check.check() for check in suite.vector_checks())
    conformance.FileCheck(file, targets=(SAMPLE,)).check()  # every outcome is the same under this build: no failure
    vector(file.document, "double:two")["expect"] = {"value": 5}
    with pytest.raises(AssertionError) as failure:
        conformance.FileCheck(file, targets=(SAMPLE,)).check()
    assert str(failure.value).startswith(
        f"{NAME}: {other[0]}. Under this one 1 of {len(file.document['vectors'])} vector runs differ, the first: "
        "harness-sample/double:two: expect.value: expected 5, observed 4.")
    older = with_capture(dependencies=[["PyYAML", "0.0.1"]])
    assert conformance.environment_differences(older.document["capture"]) == (
        [], [f"captured with PyYAML 0.0.1, running {yaml.__version__}"])
    same = with_capture(dependencies=[conformance.dependency_entry("PyYAML")])
    assert not any(check.elsewhere for check in conformance.Suite("module", [same]).vector_checks())


def test_another_python_line_or_a_missing_distribution_fails_the_file_outright():
    absent = with_capture(dependencies=[["no-such-distribution", "1.0"]])
    assert conformance.environment_differences(absent.document["capture"]) == (
        ["captured with no-such-distribution 1.0, which is not installed here"], [])
    with pytest.raises(AssertionError, match="which is not installed here"):
        conformance.FileCheck(absent, targets=(SAMPLE,)).check()
    document = sample_document()
    document["capture"]["python"] = f"{sys.version_info[0]}.{sys.version_info[1] + 1}.0"
    other_line = conformance.VectorFile(SAMPLE_DIR / NAME, document, None)
    with pytest.raises(AssertionError, match="only checked under the Python version line that produced them"):
        conformance.FileCheck(other_line, targets=(SAMPLE,)).check()
    assert all(check.elsewhere for check in conformance.Suite("module", [other_line]).vector_checks())


def test_a_large_vector_file_gets_a_warning_that_names_its_largest_vectors(monkeypatch):
    raw = sample_bytes()
    assert capture.size_warning(raw) is None and capture.SIZE_WARNING == 1_000_000
    monkeypatch.setattr(capture, "SIZE_WARNING", 1000)
    largest = max(conformance.vector_lines(raw).items(), key=lambda item: len(item[1]))
    assert capture.size_warning(raw).startswith(
        f"the file is {len(raw):,} bytes, over the 1,000 a vector file should stay under. The largest vectors: "
        f"{largest[0]} ({len(largest[1]):,}), ")


# ------------------------------------------------------------------------- what a vector may reach

OUTSIDE_STEM = '''import os
from pathlib import Path


def pure(value):
    return value + 1


def beside():
    return Path(__file__).resolve().with_name("_outside_note.txt").read_text(encoding="utf-8")


def above():
    return os.listdir(Path(__file__).resolve().parent.parent) is None


def opened(path):
    try:
        return open(path, encoding="utf-8").close()
    except OSError:
        return None


def there(path):
    return os.path.exists(path), Path(path).is_file()


def setting(name):
    return os.environ.get(name), os.getenv(name)


def here():
    return os.getcwd() == str(Path.cwd())


def listed(path):
    try:
        return os.listdir(path)
    except OSError:
        return None
'''


def test_a_vector_whose_call_reaches_outside_its_arguments_is_refused_on_replay(tmp_path, monkeypatch):
    (tmp_path / "_outside_stem.py").write_text(OUTSIDE_STEM, encoding="utf-8")
    (tmp_path / "_outside_note.txt").write_text("beside the stem\n", encoding="utf-8")
    module = conformance.ScriptTree("outside", tmp_path).load("_outside_stem")
    missing = "/no-such-directory-for-conformance/file.txt"
    cases = cases_api.Cases("_outside_stem")
    cases.value("pure", "one", args=[1])
    # Finding the real path of the scripts directory looks at every directory above it, and reads none.
    cases.value("beside", "reads-a-file-of-the-scripts-directory")
    cases.value("above", "lists-the-directory-above")
    cases.value("opened", "missing", args=[missing])
    cases.value("there", "missing", args=[missing])
    cases.value("setting", "unset", args=["CONFORMANCE_NO_SUCH_VARIABLE"])
    cases.value("here", "same")
    cases.value("listed", "missing", args=[missing])
    document = document_for(cases, module, OUTSIDE_STEM)
    document["capture"]["source"] = "scripts/_outside_stem.py"
    monkeypatch.setattr(capture, "HASH_SEEDS", ("1",))
    problems, modules = capture.replay_report(tmp_path, "_outside_stem", conformance.render_file(document))
    assert modules == set()
    said = {item.split(": its call reaches outside its arguments (")[0]: item.split("(", 1)[1].split("). What")[0]
            for item in problems}
    assert said == {
        "opened:missing": f"open {missing!r}",
        "there:missing": f"os.stat {missing!r}",
        "setting:unset": "os.environ 'CONFORMANCE_NO_SUCH_VARIABLE'",
        "here:same": "os.getcwd",
        "above:lists-the-directory-above": f"os.listdir {str(tmp_path.resolve().parent)!r}",
        "listed:missing": f"os.listdir {missing!r}"}
    assert all(item.endswith("declare the code unreached as effectful, or exclude the function") for item in problems)


def test_a_replay_lets_only_the_zone_data_through_among_the_installed_distributions(tmp_path, monkeypatch):
    tzdata = pytest.importorskip("tzdata")
    zones = Path(tzdata.__file__).resolve().parent
    packages = zones.parent
    beside = next(str(item) for item in sorted(packages.iterdir()) if item.is_dir() and item != zones)
    (tmp_path / "_outside_stem.py").write_text(OUTSIDE_STEM, encoding="utf-8")
    module = conformance.ScriptTree("outside-packages", tmp_path).load("_outside_stem")
    cases = cases_api.Cases("_outside_stem")
    cases.value("there", "zone-data", args=[str(zones / "zoneinfo")])
    cases.value("there", "where-distributions-are-installed", args=[str(packages)])
    cases.value("there", "another-distribution", args=[beside])
    cases.value("opened", "file-of-another-distribution", args=[os.path.join(beside, "no-such-file-for-conformance")])
    vectors = [cases_api.build_vector(case, module)[0] for case in cases.cases]
    document = dict(sample_document(), stem="_outside_stem", module=cases.module, vectors=vectors,
                    surface=cases_api.surface_record(cases))
    document["capture"]["source"] = "scripts/_outside_stem.py"
    monkeypatch.setattr(capture, "HASH_SEEDS", ("1",))
    problems, _ = capture.replay_report(tmp_path, "_outside_stem", conformance.render_file(document))
    # The zone data is the one place outside the scripts directory a vector may read. The directory it is
    # installed in, and what else is installed there, are outside like any other path.
    assert sorted(item.split(": its call reaches outside")[0] for item in problems) == [
        "opened:file-of-another-distribution", "there:another-distribution",
        "there:where-distributions-are-installed"]
    tripwire = capture.Tripwire(tmp_path)
    assert not os.path.join(str(packages), "").startswith(tripwire.allowed)
    assert os.path.join(str(zones), "zoneinfo", "").startswith(tripwire.allowed)


# ------------------------------------------------------------------------- guards that prove nothing

BINDING_STEM = '''def parse(text):
    return int(text)


def double(text):
    number = parse(text)
    return number * 2


def checked(text):
    try:
        number = parse(text)
    except ValueError:
        raise ValueError("not a number") from None
    return number
'''
NOT_A_NUMBER = "invalid literal for int() with base 10: 'x'"


def test_a_skipped_assignment_that_only_leaves_its_name_unbound_is_no_guard(tmp_path):
    def statement(cases):
        cases.refusal("double", "text", args=["x"], raises="builtins.ValueError", message=NOT_A_NUMBER,
                      guard=("number = parse(text)", 1))
    assert guard_problems(tmp_path, "_binding_stem", BINDING_STEM, statement) == [
        "double:text: with the statement at line 6 'number = parse(text)' skipped the vector turns red only because "
        "'number', which that statement binds, is then not bound (UnboundLocalError). Skipping any assignment does "
        "that, so it shows nothing about the refusal. Name the expression that refuses instead -- the call or "
        "condition inside the statement -- which is replaced by a value and not skipped. If the code after it "
        "reads or changes anything outside the arguments, declare that code effectful and give the vector beyond=: "
        "the guard is then attributed by the traceback of the unchanged call alone"]

    def expression(cases):
        cases.refusal("double", "text", args=["x"], raises="builtins.ValueError", message=NOT_A_NUMBER,
                      guard=("parse(text)", 2))
        cases.refusal("double", "inside", args=["x"], raises="builtins.ValueError", message=NOT_A_NUMBER,
                      guard="return int(text)")
        # A statement that binds nothing the rest needs is skipped as before.
        cases.refusal("checked", "text", args=["x"], raises="builtins.ValueError", message="not a number",
                      guard='raise ValueError("not a number") from None')
    assert guard_problems(tmp_path, "_binding_stem", BINDING_STEM, expression) == []
    index = basis.SourceIndex(BINDING_STEM)
    assert index.bound_names(index.site("number = parse(text)", 1)) == {"number"}
    assert index.bound_names(index.site("return number * 2", None)) == set()


COINCIDE_STEM = '''def claims(documents):
    return [item for item in documents]


def present(documents):
    found = claims(documents)
    return len([item for item in found])


def twice(documents):
    found = claims(documents)
    return len([item for item in documents]) + len(found)
'''


def test_a_raising_guard_is_replaced_by_an_unknown_object_before_it_is_called_redundant(tmp_path):
    not_iterable = "'bool' object is not iterable"

    def coincides(cases):
        # Replaced by True or False, the call's result fails in the next line exactly as the input did in the call.
        cases.refusal("present", "true", args=[True], raises="builtins.TypeError", message=not_iterable,
                      guard=("claims(documents)", 2))
    assert guard_problems(tmp_path, "_coincide_stem", COINCIDE_STEM, coincides) == []

    def repeated(cases):
        cases.refusal("twice", "true", args=[True], raises="builtins.TypeError", message=not_iterable,
                      guard=("claims(documents)", 3))
    assert guard_problems(tmp_path, "_coincide_stem", COINCIDE_STEM, repeated) == [
        "twice:true: still refused identically with the raising guard at line 11 'claims(documents)' replaced by "
        "True and by an object of no known type: another check refuses this input the same way, now at line 12 "
        "'return len([item for item in documents]) + len(found)'. Choose an input that only the guard refuses, or "
        "declare that check as a backstop="]


# ------------------------------------------------------------------------- helpers behind effectful lines

REACH_STEM = '''from __future__ import annotations

import os


def _size(path):
    return os.stat(path).st_size


def _label(size):
    return f"{size} bytes"


def _orphan():
    return 0


def describe(path):
    if type(path) is not str:
        raise TypeError("path")
    size = _size(path)
    return _label(size)


def typed(value: _label) -> _label:
    return value
'''


def reach(tmp_path, declare, source=REACH_STEM):
    (tmp_path / "_reach_stem.py").write_text(source, encoding="utf-8")
    cases = cases_api.Cases("_reach_stem")
    cases.refusal_only("describe", "every path that passes the check is read from the file system")
    cases.refusal("describe", "number", args=[1], raises="builtins.TypeError", message="path",
                  guard="type(path) is not str", beyond="effectful: a path that passes is read")
    cases.value("typed", "one", args=[1])
    cases.unreached("size = _size(path)", "effectful: reads the size of the file from the file system")
    cases.unreached("return _label(size)", "effectful: reached only with a size read from the file system")
    cases.unreached("def _size(", "effectful: reads the size of the file from the file system")
    cases.unreached("def _orphan(", "unreachable: nothing in the stem calls it")
    declare(cases)
    return coverage(cases, source, lambda: conformance.ScriptTree("reach", tmp_path).fresh("_reach_stem"))


def test_a_pure_helper_behind_an_effectful_line_is_excluded_through_its_covered_caller(tmp_path):
    def declared(cases):
        cases.unreached("def _label(", "excluded: describe calls it only after it has read the size of the file")
    record, problems = reach(tmp_path, declared)
    assert problems == [] and record["unreached"][-1]["lines"] == [11]

    def unnamed(cases):
        cases.unreached("def _label(", "excluded: only reached once the size of the file is known")
    assert reach(tmp_path, unnamed)[1] == [
        "unreached 'def _label(': an 'excluded:' reason names a function that uses _label, and none of "
        "['describe'] is named"]

    def orphan(cases):
        cases.unreached_lines[:] = [item for item in cases.unreached_lines if item[0] != "def _orphan("]
        cases.unreached("def _orphan(", "excluded: describe would call it if anything did")
        declared(cases)
    assert reach(tmp_path, orphan)[1] == [
        "unreached 'def _orphan(': nothing in the stem uses _orphan; a definition nothing calls is declared "
        "'unreachable:'"]

    # A use on a line the vectors may run -- here one no vector happens to run -- keeps the helper in their reach.
    open_source = REACH_STEM + "\n\ndef other(flag):\n    if flag:\n        return _label(1)\n    return 0\n"

    def open_use(cases):
        cases.value("other", "off", args=[False])
        declared(cases)
    found = reach(tmp_path, open_use, open_source)[1]
    assert found[1].startswith("1 of ") and found[0] == (
        "unreached 'def _label(': _label is used where the vectors may run it (line 31: return _label(1)). "
        "'excluded:' is for a definition whose every use lies inside an excluded name or in lines declared "
        "unreached; declare those lines with their own reason, or cover _label through its caller")
    assert basis.SourceIndex(REACH_STEM).uses(basis.SourceIndex(REACH_STEM).tree.body[3]) == [(22, ["describe"])]


# ------------------------------------------------------------------------- constants passed on from a sibling

CONSTANT_OWNER = 'KEYS = frozenset({"a", "b"})\nLIMIT = 3\nNAMES = ("a", "b")\n'
CONSTANT_USER = '''import runpy
from pathlib import Path

_owner = runpy.run_path(str(Path(__file__).with_name("_constant_owner.py")))
KEYS = _owner["KEYS"]
LIMIT = 3
NAMES = tuple(_owner["NAMES"])
OWN = frozenset({"a", "b"})


def size():
    return len(KEYS)
'''


def test_a_constant_passed_on_from_a_sibling_is_excluded_as_defined_there_when_it_is_that_object(tmp_path):
    (tmp_path / "_constant_owner.py").write_text(CONSTANT_OWNER, encoding="utf-8")
    (tmp_path / "_constant_user.py").write_text(CONSTANT_USER, encoding="utf-8")
    module = conformance.ScriptTree("constant-user", tmp_path).load("_constant_user")

    def problems(**excluded):
        cases = cases_api.Cases("_constant_user")
        for name in ("KEYS", "LIMIT", "NAMES", "OWN"):
            if name in excluded:
                cases.exclude(name, excluded[name])
            else:
                cases.constant(name)
        cases.value("size", "two")
        document = document_for(cases, module, CONSTANT_USER)
        return (conformance.surface_problems(document, CONSTANT_USER, module)
                + basis.own_source_problems(document, CONSTANT_USER))

    assert problems(KEYS="defined-in: _constant_owner") == []
    refused_as = ("is for a function, class or constant that the sibling script _constant_owner.py defines and this "
                  "stem only passes on; this one is not the object _constant_owner.py holds under that name, or "
                  "the stem computes it")
    # The same small integer in both scripts, a copy that happens to be the same tuple, a set of its own.
    for name in ("LIMIT", "NAMES", "OWN"):
        assert problems(**{name: "defined-in: _constant_owner"}) == [
            f"excluded {name}: 'defined-in: _constant_owner' {refused_as}"]
    assert problems(KEYS="defined-in: _constant_user")[0].startswith("excluded KEYS: 'defined-in: _constant_user'")
    assert conformance.passed_on_from(module.KEYS, "KEYS", "_constant_owner", module, None)
    assert not conformance.passed_on_from(module.OWN, "OWN", "_constant_owner", module, None)
    # A name the stem imports and does not define may be listed this way, and in no other.
    imported = {"stem": "_x", "surface": {"covered": [], "excluded": {"KEYS": "defined-in: _constant_owner"}}}
    assert basis.own_source_problems(imported, "from _constant_owner import KEYS\n") == []
    imported["surface"]["excluded"]["KEYS"] = "stateful: it is imported, which is not a reason"
    assert basis.own_source_problems(imported, "from _constant_owner import KEYS\n")[0] == (
        "KEYS is not defined in _x.py at the basis (it is imported or re-exported there)")


# ------------------------------------------------------------------------- what the child processes report

LOUD_STEM = '''import os
import sys


def loud(value):
    sys.stdout.write("progress ")
    os.write(2, b"and more ")
    if value < 0 or value < 1:
        raise ValueError("negative")
    return value


def twice(value):
    if value < 0 or value < 1:
        raise ValueError("negative")
    return value
'''

LEAVING_STEM = '''import os


def leave(value):
    if value < 0:
        raise ValueError("negative")
    os._exit(0)


def twice(value):
    if value < 0 or value < 1:
        raise ValueError("negative")
    return value
'''


def reporting(tmp_path, name: str, source: str, first: str) -> bytes:
    """A vector file for a stem with two refusals: one in ``first``, and one in ``twice`` that a second check repeats."""
    (tmp_path / f"{name}.py").write_text(source, encoding="utf-8")
    cases = cases_api.Cases(name)
    if first == "leave":
        cases.refusal_only("leave", "every value that passes the check ends the process")
        cases.unreached("os._exit(0)", "stateful: ends the process that runs the vectors")
    else:
        cases.value(first, "one", args=[1])
    cases.refusal(first, "negative", args=[-1], raises="builtins.ValueError", message="negative",
                  guard=("value < 0", 1))
    cases.value("twice", "one", args=[1])
    cases.refusal("twice", "negative", args=[-1], raises="builtins.ValueError", message="negative",
                  guard=("value < 0", 2))
    document = document_for(cases, conformance.ScriptTree(name, tmp_path).load(name), source)
    document["capture"]["source"] = f"scripts/{name}.py"
    return conformance.render_file(document)


def test_what_a_stem_prints_without_a_line_end_hides_no_report_of_the_guard_removal(tmp_path, monkeypatch, capfd):
    raw = reporting(tmp_path, "_loud_stem", LOUD_STEM, "loud")
    capfd.readouterr()
    monkeypatch.chdir(tmp_path)
    problems = capture.contained_guard_removal(tmp_path, "_loud_stem", raw)
    # Both vectors print before each report, on standard output and on standard error, and end no line.
    assert [item.split(" with its guard(s) removed")[0] for item in problems] == [
        "loud:negative: still refused identically", "twice:negative: still refused identically"]


def test_a_guard_removal_that_ends_without_saying_it_is_done_is_reported_and_the_later_vectors_still_run(
        tmp_path, monkeypatch):
    raw = reporting(tmp_path, "_leaving_stem", LEAVING_STEM, "leave")
    monkeypatch.chdir(tmp_path)
    problems = capture.contained_guard_removal(tmp_path, "_leaving_stem", raw)
    # With its guard gone ``leave`` ends the process with status 0. That is no finished run: the vector is
    # named, and a new process takes up the vector after it.
    assert len(problems) == 2
    assert problems[0].startswith("leave:negative: the guard removal process ended with status 0 while this vector "
                                  "ran, before it had reported the vector.")
    assert problems[1].startswith("twice:negative: still refused identically with its guard(s) removed")
    # A process that ends before it reports any vector is not asked again; that it ended is the problem.
    at_load = f"import builtins\nimport os\n\nif hasattr(builtins, {basis.PROBE!r}):\n    os._exit(0)\n\n"
    (tmp_path / "_leaving_stem.py").write_text(at_load + LEAVING_STEM, encoding="utf-8")
    assert capture.contained_guard_removal(tmp_path, "_leaving_stem", raw) == [
        "the guard removal for _leaving_stem ended with status 0"]


def test_what_a_stem_prints_is_never_read_as_the_report_of_a_replay(tmp_path, monkeypatch):
    source = ('import os\nimport sys\n\n\ndef loud(value):\n    sys.stdout.write("progress ")\n'
              '    return value\n\n\ndef leave(value):\n    if "pytest" not in sys.modules:\n        os._exit(0)\n'
              "    return value\n")
    (tmp_path / "_printing_stem.py").write_text(source, encoding="utf-8")
    cases = cases_api.Cases("_printing_stem")
    cases.value("loud", "one", args=[1])
    cases.exclude("leave", "stateful: ends every process but the one that runs these tests")
    document = document_for(cases, conformance.ScriptTree("printing", tmp_path).load("_printing_stem"), source)
    document["capture"]["source"] = "scripts/_printing_stem.py"
    monkeypatch.setattr(capture, "HASH_SEEDS", ("1",))
    # The text ends no line; it does not run into the report, because the report is not written where it goes.
    assert capture.replay_report(tmp_path, "_printing_stem", conformance.render_file(document)) == ([], set())
    # A replay that ends before it has written its report did not run every vector, whatever its status.
    document["vectors"].append(dict(document["vectors"][0], id="leave:one", target="leave"))
    document["surface"]["covered"] = ["leave", "loud"]
    del document["surface"]["excluded"]["leave"]
    problems, modules = capture.replay_report(tmp_path, "_printing_stem", conformance.render_file(document))
    assert (problems, modules) == (["under PYTHONHASHSEED=1 the replay ended with status 0 and without its report; "
                                    "the stem ends the process, or the replay failed"], set())


HOMING_STEM = '''import os
import tempfile


def keep(text):
    if type(text) is not str:
        raise ValueError("not text")
    places = (os.path.join(os.path.expanduser("~"), "marker-in-home.txt"),
              os.path.join(tempfile.gettempdir(), "marker-in-temp.txt"))
    for place in places:
        with open(place, "w", encoding="utf-8") as stream:
            stream.write("written")
    if all(os.path.exists(place) for place in places):
        raise ValueError("not text")
'''


def test_guard_removal_runs_with_a_home_and_a_temp_directory_of_its_own(tmp_path, monkeypatch):
    scripts, home, temp = tmp_path / "scripts", tmp_path / "home", tmp_path / "temp"
    for directory in (scripts, home, temp):
        directory.mkdir()
    (scripts / "_homing_stem.py").write_text(HOMING_STEM, encoding="utf-8")
    cases = cases_api.Cases("_homing_stem")
    cases.refusal_only("keep", "every text that passes the check is written to two files")
    for fragment in ("places = (os.path.join(os.path.expanduser", "for place in places:", "if all(os.path.exists"):
        cases.unreached(fragment, "stateful: writes into the home and temp directories and looks for the files")
    cases.refusal("keep", "number", args=[5], raises="builtins.ValueError", message="not text",
                  guard="type(text) is not str")
    document = document_for(cases, conformance.ScriptTree("homing", scripts).load("_homing_stem"), HOMING_STEM)
    document["capture"]["source"] = "scripts/_homing_stem.py"
    monkeypatch.setattr(tempfile, "tempdir", tempfile.gettempdir())  # this process keeps the one it has
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("TMPDIR", str(temp))
    monkeypatch.chdir(tmp_path)
    problems = capture.contained_guard_removal(scripts, "_homing_stem", conformance.render_file(document))
    # The stem refuses again only once it finds both files it wrote: with the guard removed the writes happened.
    assert len(problems) == 1
    assert problems[0].startswith("keep:number: still refused identically with its guard(s) removed")
    # They went to the child's throwaway directory, not to the home or temp directory this process names.
    assert [*home.iterdir(), *temp.iterdir()] == []


# ------------------------------------------------------------------------- what the tripwire takes for an import

REACHING_STEM = '''import os
import pkgutil
from importlib.machinery import SourceFileLoader


def packaged():
    return pkgutil.get_data("json", "decoder.py") is not None


def loaded(path):
    return SourceFileLoader("anything", path).get_data(path)


def imported():
    import colorsys

    return colorsys.ONE_THIRD > 0


def directory():
    return type(os.getcwdb()) is bytes


def space(path):
    return os.statvfs(path).f_bsize > 0


def names():
    return len(list(os.environ)) >= 0
'''


def test_a_read_through_the_import_system_that_imports_nothing_is_an_outside_read(tmp_path, monkeypatch):
    scripts, outside = tmp_path / "scripts", tmp_path / "outside.txt"
    scripts.mkdir()
    outside.write_text("outside the scripts directory\n", encoding="utf-8")
    (scripts / "_reaching_stem.py").write_text(REACHING_STEM, encoding="utf-8")
    cases = cases_api.Cases("_reaching_stem")
    cases.value("packaged", "a-file-of-another-package")
    cases.value("loaded", "a-file-by-its-path", args=[str(outside)])
    cases.value("imported", "a-module-of-the-standard-library")
    cases.value("directory", "as-bytes")
    cases.value("space", "of-a-directory-outside", args=[str(tmp_path)])
    cases.value("names", "of-every-variable")
    document = document_for(cases, conformance.ScriptTree("reaching", scripts).load("_reaching_stem"), REACHING_STEM)
    document["capture"]["source"] = "scripts/_reaching_stem.py"
    monkeypatch.setattr(capture, "HASH_SEEDS", ("1",))
    problems, modules = capture.replay_report(scripts, "_reaching_stem", conformance.render_file(document))
    assert modules == set()
    said = {item.split(": its call reaches outside its arguments (")[0]: item.split("(", 1)[1].split("). What")[0]
            for item in problems}
    # An import statement reads the module's file and is no outside read; a loader asked for bytes is one.
    assert "imported:a-module-of-the-standard-library" not in said
    assert re.fullmatch(r"open '.*json.decoder\.py'", said.pop("packaged:a-file-of-another-package"))
    assert said == {
        "loaded:a-file-by-its-path": f"open {str(outside)!r}",
        "directory:as-bytes": "os.getcwdb",
        "space:of-a-directory-outside": f"os.statvfs {str(tmp_path)!r}",
        "names:of-every-variable": "os.environ"}


# ------------------------------------------------------------------------- what else a vector runs under

WARNING_STEM = '''import warnings


def careful(value):
    warnings.warn("take care", UserWarning)
    return value


def seen():
    with warnings.catch_warnings(record=True) as caught:
        warnings.warn("old", DeprecationWarning)
        warnings.warn("take care", UserWarning)
    return [type(item.message).__name__ for item in caught]
'''


def test_vectors_run_under_the_same_warnings_filters_whatever_the_process_was_started_with(tmp_path):
    (tmp_path / "_warning_stem.py").write_text(WARNING_STEM, encoding="utf-8")
    module = conformance.ScriptTree("warning", tmp_path).load("_warning_stem")
    # A filter that raises, one that hides everything and one that shows everything: none decides an outcome.
    for ambient in ("error", "ignore", "always"):
        with warnings.catch_warnings(record=True):
            warnings.simplefilter(ambient)
            assert run("careful", 1, module=module) == {"value": 1}
            assert run("seen", module=module) == {"value": ["UserWarning"]}
            assert warnings.filters[0][0] == ambient  # and the process has its own filters back
    # The same from a process started with the option that turns the stem's warning into an exception.
    script = ("import json, sys; from pathlib import Path; from tests import _conformance as conformance; "
              "module = conformance.ScriptTree('warning', Path(sys.argv[1])).load('_warning_stem'); "
              "print(json.dumps(conformance.run_vector(module, json.loads(sys.argv[2]))))")
    probe = {"id": "careful:x", "kind": "call", "target": "careful", "receiver": None, "args": [1], "kwargs": [],
             "guards": [], "expect": None}
    done = subprocess.run([sys.executable, "-W", "error::UserWarning", "-c", script, str(tmp_path), json.dumps(probe)],
                          cwd=conformance.REPO_ROOT, capture_output=True, text=True, check=False)
    assert (done.returncode, done.stdout.strip()) == (0, '{"value": 1}'), done.stderr


def own_stack_bytes() -> int | None:
    """The size of the calling thread's C stack as the system reports it, or ``None`` where it cannot be asked."""
    try:
        library = ctypes.CDLL(None)
        library.pthread_self.restype = ctypes.c_void_p
        if hasattr(library, "pthread_get_stacksize_np"):  # macOS
            library.pthread_get_stacksize_np.restype = ctypes.c_size_t
            library.pthread_get_stacksize_np.argtypes = [ctypes.c_void_p]
            return library.pthread_get_stacksize_np(library.pthread_self())
        attributes, size = ctypes.create_string_buffer(512), ctypes.c_size_t()
        library.pthread_getattr_np.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        library.pthread_attr_getstacksize.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        library.pthread_attr_destroy.argtypes = [ctypes.c_void_p]
        if library.pthread_getattr_np(library.pthread_self(), attributes) != 0:
            return None
        try:
            return size.value if library.pthread_attr_getstacksize(attributes, ctypes.byref(size)) == 0 else None
        finally:
            library.pthread_attr_destroy(attributes)
    except (OSError, AttributeError):
        return None


def test_every_vector_thread_gets_the_stated_c_stack_whatever_the_process_default_is(monkeypatch):
    assert conformance.STACK_BYTES == 16 * 1024 * 1024
    asked, start = [], conformance._thread.start_new_thread

    def started(function, args):
        asked.append(threading.stack_size())
        return start(function, args)

    monkeypatch.setattr(conformance._thread, "start_new_thread", started)
    # A small default for new threads, so that no platform's own default can pass for the stated size.
    small = 1024 * 1024
    previous = threading.stack_size(small)
    try:
        measured = conformance.on_fresh_stack(own_stack_bytes)
        assert asked == [conformance.STACK_BYTES]  # the size in force when the vector's thread is created
        assert threading.stack_size() == small  # and the process default is put back
    finally:
        threading.stack_size(previous)
    # What the system says the thread really got, where it can be asked (Linux and macOS).
    assert measured is None or measured >= conformance.STACK_BYTES > small


GENERIC_STEM = '''class Box[T]:
    pass


class _Crate[T]:
    pass


BOXED = Box[int]
CRATED = dict[str, _Crate[Box[str]]]
'''


def test_an_alias_of_a_generic_class_of_the_stem_is_recorded_the_same_in_every_tree(tmp_path):
    modules = []
    for name in ("first", "second"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "_generic_stem.py").write_text(GENERIC_STEM, encoding="utf-8")
        modules.append(conformance.ScriptTree(f"generic-{name}", tmp_path / name).load("_generic_stem"))
    boxed = [conformance.encode(module.BOXED, module) for module in modules]
    crated = [conformance.encode(module.CRATED, module) for module in modules]
    assert boxed[0] == boxed[1] == {"$typing": ["stem.Box", [{"$type": "builtins.int"}]]}
    assert crated[0] == crated[1] == {"$typing": ["builtins.dict", [{"$type": "builtins.str"}, {"$typing": [
        "stem._Crate", [{"$typing": ["stem.Box", [{"$type": "builtins.str"}]]}]]}]]}
    conformance.check_value(crated[0], "value", output=True)
    # An alias of a class from elsewhere keeps the name of where it is defined.
    assert conformance.encode(re.Pattern[str], modules[0])["$typing"][0] == "re.Pattern"


# ------------------------------------------------------------------------- time zones

ZONE_STEM = '''import datetime
import zoneinfo

SYSTEM = %r


def offset(name):
    return int(zoneinfo.ZoneInfo(name).utcoffset(datetime.datetime(2024, 1, 1)).total_seconds())


def known(name):
    try:
        zoneinfo.ZoneInfo(name)
    except zoneinfo.ZoneInfoNotFoundError:
        return False
    return True


def system(name):
    zoneinfo.reset_tzpath(to=SYSTEM)
    return offset(name)
'''
ZONE_REFUSALS = {"No/Such_Zone": "ZoneInfoNotFoundError", "Europe": "ZoneInfoNotFoundError",
                 "../x": "builtins.ValueError", "/etc/localtime": "builtins.ValueError"}


def zone_module(directory, system=()) -> ModuleType:
    directory.mkdir()
    (directory / "_zone_stem.py").write_text(ZONE_STEM % (list(system),), encoding="utf-8")
    return conformance.ScriptTree(f"zone-{directory.parent.name}", directory).load("_zone_stem")


@pytest.fixture
def other_zones(tmp_path):
    """A zone database on the search path of this process in which Europe/Paris holds the rules of Asia/Tokyo."""
    pytest.importorskip("tzdata")
    place = tmp_path / "zones" / "Europe"
    place.mkdir(parents=True)
    (place / "Paris").write_bytes(importlib.resources.files("tzdata.zoneinfo.Asia").joinpath("Tokyo").read_bytes())
    path = zoneinfo.TZPATH
    zoneinfo.reset_tzpath(to=[str(tmp_path / "zones")])
    zoneinfo.ZoneInfo.clear_cache()
    try:
        yield str(tmp_path / "zones")
    finally:
        zoneinfo.reset_tzpath(to=path)
        zoneinfo.ZoneInfo.clear_cache()


def paris_offset() -> int:
    return int(zoneinfo.ZoneInfo("Europe/Paris").utcoffset(datetime.datetime(2024, 1, 1)).total_seconds())


def test_a_vector_reads_its_time_zones_from_tzdata_whatever_database_and_cache_the_process_has(tmp_path, other_zones):
    module = zone_module(tmp_path / "scripts")
    # The process finds its own database first, and has the zone it made from it in the cache.
    assert paris_offset() == 9 * 3600
    for _ in range(2):  # the second lookup of the key is a lookup like the first
        assert run("offset", "Europe/Paris", module=module) == {"value": 3600}
        # Afterwards the process has its search path back, and no zone a vector made.
        assert zoneinfo.TZPATH == (other_zones,)
        assert paris_offset() == 9 * 3600
    # A name that is no zone keeps the outcome it has by nature.
    for name, expected in ZONE_REFUSALS.items():
        assert run("offset", name, module=module)["refusal"]["class"].endswith(expected)
    assert run("known", "No/Such_Zone", module=module) == {"value": False}


def test_a_replay_lets_a_zone_come_from_tzdata_and_refuses_one_from_the_system_database(tmp_path, monkeypatch):
    pytest.importorskip("tzdata")
    # Unmeasured replay processes: coverage resolving a newly run file inside a call would count as the call's read.
    for name in ("COVERAGE_PROCESS_CONFIG", "COVERAGE_PROCESS_START"):
        monkeypatch.delenv(name, raising=False)
    system = [place for place in ("/usr/share/zoneinfo", "/usr/lib/zoneinfo", "/usr/share/lib/zoneinfo")
              if os.path.isfile(os.path.join(place, "Europe", "Paris"))][:1]
    scripts = tmp_path / "scripts"
    module = zone_module(scripts, system)
    cases = cases_api.Cases("_zone_stem")
    cases.exclude("SYSTEM", "covered-through: system reads the one directory it names")
    cases.value("offset", "paris", args=["Europe/Paris"])
    cases.value("offset", "paris-again", args=["Europe/Paris"])
    cases.value("known", "paris", args=["Europe/Paris"])
    cases.value("known", "nothing", args=["No/Such_Zone"])
    for slug, name in (("unknown", "No/Such_Zone"), ("directory", "Europe"), ("upwards", "../x"),
                       ("absolute", "/etc/localtime")):
        cases.refusal("offset", slug, args=[name], raises=("builtins.ValueError" if "ValueError" in ZONE_REFUSALS[name]
                                                           else "zoneinfo._common.ZoneInfoNotFoundError"),
                      message=str(run("offset", name, module=module)["refusal"]["message"]),
                      guard="zoneinfo.ZoneInfo(name)")
    if system:
        cases.value("system", "paris", args=["Europe/Paris"])
        cases.value("system", "paris-again", args=["Europe/Paris"])
    else:
        cases.exclude("system", "effectful: reads a zone database this machine does not have")
    document = document_for(cases, module, ZONE_STEM % (system,))
    document["capture"]["source"] = "scripts/_zone_stem.py"
    monkeypatch.setattr(capture, "HASH_SEEDS", ("1",))
    problems, modules = capture.replay_report(scripts, "_zone_stem", conformance.render_file(document))
    # The zones came from the installed distribution, which is recorded with its version like any dependency.
    assert modules == {"tzdata"}
    assert capture.dependency_report(modules, conformance.REPO_ROOT / "pyproject.toml", "_zone_stem") == (
        [["tzdata", importlib.metadata.version("tzdata")]], [])
    # Reading there is no outside read, for an unknown or malformed name either. Reading the system's database
    # is one, and the second vector that asks for the same zone is refused like the first.
    said = {item.split(": its call reaches outside its arguments (")[0]: item.split("(", 1)[1].split("). What")[0]
            for item in problems}
    assert sorted(said) == (["system:paris", "system:paris-again"] if system else [])
    assert len(set(said.values())) <= 1
    assert all(os.path.join(system[0], "Europe", "Paris") in found for found in said.values())


class NoZoneData:
    """An import system in which the ``tzdata`` distribution is not installed."""

    @staticmethod
    def find_spec(name, path=None, target=None):
        if name.partition(".")[0] == "tzdata":
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)
        return None


def test_without_tzdata_a_vector_that_looks_up_a_zone_is_refused_and_not_given_the_system_database(
        tmp_path, monkeypatch):
    module = zone_module(tmp_path / "scripts")
    for name in [name for name in sys.modules if name.partition(".")[0] == "tzdata"]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setattr(sys, "meta_path", [NoZoneData, *sys.meta_path])
    assert not conformance.zone_data_installed()
    path = zoneinfo.TZPATH
    for target in ("offset", "known"):  # also where the stem takes the failed lookup for an unknown zone
        with pytest.raises(conformance.ZoneDataMissing, match="the tzdata distribution is not installed here"):
            run(target, "Europe/Paris", module=module)
    assert zoneinfo.TZPATH == path and sys.meta_path[0] is NoZoneData
    # Capture says so under the case; a vector that looks up no zone is not concerned.
    cases = cases_api.Cases("_zone_stem")
    cases.value("known", "paris", args=["Europe/Paris"])
    assert cases_api.build_vector(cases.cases[0], module) == (None, [
        "known:paris: the vector looks up a time zone, and the tzdata distribution is not installed here. Vectors "
        "read time zones from tzdata alone and never from the system's zone database, so without it there is no "
        "outcome to record or compare; install tzdata"])
    assert run("offset", "../x", module=module)["refusal"]["class"] == "builtins.ValueError"
    assert conformance.observed_differences(sample_module(), vector(sample_document(), "double:two")) == []


# ------------------------------------------------------------------------- classes as values

def test_a_class_is_recorded_by_its_reference_also_inside_the_arguments_of_an_exception(tmp_path):
    source = "import decimal\n\n\ndef number(text):\n    return decimal.Decimal(text)\n\n\ndef kinds():\n    return [int, decimal.Inexact]\n"
    (tmp_path / "_class_stem.py").write_text(source, encoding="utf-8")
    module = conformance.ScriptTree("class", tmp_path).load("_class_stem")
    assert conformance.encode(decimal.ConversionSyntax, PLAIN) == {"$type": "decimal.ConversionSyntax"}
    assert conformance.encode(module.decimal.Decimal, module) == {"$type": "decimal.Decimal"}
    cases = cases_api.Cases("_class_stem")
    cases.value("number", "one", args=["1"])
    cases.refusal("number", "no-number", args=["x"], raises="decimal.InvalidOperation",
                  message="[<class 'decimal.ConversionSyntax'>]", guard="decimal.Decimal(text)")
    cases.value("kinds", "two")
    document = document_for(cases, module, source)
    refusal = vector(document, "number:no-number")["expect"]["refusal"]
    assert refusal["args"] == [[{"$type": "decimal.ConversionSyntax"}]]
    assert vector(document, "kinds:two")["expect"] == {"value": [{"$type": "builtins.int"},
                                                                 {"$type": "decimal.Inexact"}]}
    # Through the file and back, and compared with what the stem does.
    read = conformance.parse_document(conformance.render_file(document), name="_class_stem.json")
    assert read["vectors"] == document["vectors"]
    assert [conformance.observed_differences(module, item) for item in read["vectors"]] == [[], [], []]
    changed = copy.deepcopy(vector(read, "number:no-number"))
    changed["expect"]["refusal"]["args"] = [[{"$type": "decimal.Inexact"}]]
    assert conformance.observed_differences(module, changed)
    # A class describes a result; it is no input.
    with pytest.raises(conformance.VectorFormatError, match="describes a result"):
        conformance.check_value({"$type": "builtins.int"}, "value", output=False)


def test_a_class_the_stem_provides_is_recorded_with_its_bases_so_two_of_one_name_are_told_apart(tmp_path):
    own = "class InvalidOperation(ArithmeticError):\n    pass\n\n\nclass Plain:\n    pass\n"
    sources = {"imported": "from decimal import InvalidOperation\n", "own": own + '''

def local():
    class Hidden(Plain):
        pass
    return Hidden


def pair():
    return dict[str, Plain]
''', "moved": "from _class_owner import InvalidOperation, Plain  # noqa: F401\n"}
    modules = {}
    for name, source in sources.items():
        (tmp_path / name).mkdir()
        (tmp_path / name / "_named_stem.py").write_text(source, encoding="utf-8")
        (tmp_path / name / "_class_owner.py").write_text(own, encoding="utf-8")
        shutil.copy(conformance.TARGETS[0].directory / "_workspace_module_loader.py", tmp_path / name)
        modules[name] = conformance.ScriptTree(f"named-{name}", tmp_path / name).load("_named_stem")
    records = {name: conformance.encode(module.InvalidOperation, module) for name, module in modules.items()}
    tail = ["builtins.ArithmeticError", "builtins.Exception", "builtins.BaseException"]
    # Under the stem's name alone the class of decimal and the stem's own would be one record.
    assert records["imported"] == {"$type": ["stem.InvalidOperation", "decimal.DecimalException", *tail]}
    assert records["own"] == {"$type": ["stem.InvalidOperation", *tail]}
    # A class of the stem that moves to a sibling, the stem still providing it, keeps its record.
    assert records["moved"] == records["own"]
    assert modules["moved"].InvalidOperation.__module__ != modules["moved"].__name__
    assert conformance.encode(modules["own"].Plain, modules["own"]) == {"$type": ["stem.Plain"]}
    assert conformance.encode(modules["own"].local(), modules["own"]) == {
        "$type": ["stem-private.local.<locals>.Hidden", "stem.Plain"]}
    assert conformance.encode(modules["own"].pair(), modules["own"]) == {
        "$typing": ["builtins.dict", [{"$type": "builtins.str"}, {"$type": ["stem.Plain"]}]]}
    # A class nothing of the stem names is one class under its own module, and stands alone.
    assert conformance.encode(decimal.InvalidOperation, modules["own"]) == {"$type": "decimal.InvalidOperation"}
    for record in (*records.values(), {"$type": ["stem-private.local.<locals>.Hidden", "stem.Plain"]}):
        conformance.check_value(record, "value", output=True)
    for broken in ("stem.InvalidOperation", "stem-private.Hidden", ["decimal.InvalidOperation"], [],
                   ["stem.Plain", 1], ["stem.Plain", "no class"], None):
        with pytest.raises(conformance.VectorFormatError, match="for a class the stem provides its reference follow"):
            conformance.check_value({"$type": broken}, "value", output=True)


# ------------------------------------------------------------------------- what PyYAML hands back

YAML_STEM = '''import yaml


def %s(text, fast):
    return yaml.%s(text, Loader=yaml.CSafeLoader if fast else yaml.SafeLoader)
'''


def yaml_module(tmp_path, *names: str) -> tuple[ModuleType, str]:
    """A stem with one function, ``names[0]``, that hands ``yaml.<names[1]>`` a text and one of the two parsers."""
    (tmp_path / "_yaml_stem.py").write_text(YAML_STEM % names, encoding="utf-8")
    return conformance.ScriptTree("yaml", tmp_path).load("_yaml_stem"), YAML_STEM % names


def through_a_file(cases: cases_api.Cases, module: ModuleType, source: str) -> dict:
    """The document for ``cases`` as a vector file holds it, checked against the stem once more."""
    document = document_for(cases, module, source)
    read = conformance.parse_document(conformance.render_file(document), name="_yaml_stem.json")
    assert read["vectors"] == document["vectors"]
    assert [conformance.observed_differences(module, item) for item in read["vectors"]] == [[]] * len(read["vectors"])
    return read


def test_the_mark_of_the_c_parser_is_recorded_as_itself_and_apart_from_the_python_one(tmp_path):
    yaml = pytest.importorskip("yaml")
    if not yaml.__with_libyaml__:
        pytest.skip("this PyYAML is built without LibYAML, which makes the mark")
    module, source = yaml_module(tmp_path, "parse", "load")
    cases = cases_api.Cases("_yaml_stem")
    cases.value("parse", "mapping", args=["a: 1", True])
    cases.refusal("parse", "open-sequence", args=["a: [1", True], raises="yaml.parser.ParserError",
                  message=str(run("parse", "a: [1", True, module=module)["refusal"]["message"]),
                  guard="yaml.load(text, Loader=yaml.CSafeLoader if fast else yaml.SafeLoader)")
    read = through_a_file(cases, module, source)
    marks = dict(vector(read, "parse:open-sequence")["expect"]["refusal"]["attributes"])
    assert marks["problem_mark"] == {"$mark": ["<unicode string>", 5, 1, 0, "yaml._yaml.Mark"]}
    assert marks["context_mark"] == {"$mark": ["<unicode string>", 3, 0, 3, "yaml._yaml.Mark"]}
    # The same position in a mark of the pure-Python parser is another record: its class is part of the outcome.
    assert conformance.encode(yaml.error.Mark("<unicode string>", 5, 1, 0, None, None), PLAIN) == {
        "$mark": ["<unicode string>", 5, 1, 0]}
    # So a stem that falls back on the Python parser, as on a build without LibYAML, does not match the vector.
    slow = dict(vector(read, "parse:open-sequence"), args=["a: [1", False])
    assert any("refusal" in item for item in conformance.observed_differences(module, slow))
    # A mark of that class that does hold a copy of the text or a place in it is not what the record describes.
    for buffer, pointer in (("a: [1", None), (None, 5), ("a: [1", 5)):
        with pytest.raises(conformance.Unencodable, match=r"a yaml\._yaml\.Mark that holds a buffer or a pointer"):
            conformance.encode(yaml._yaml.Mark("<unicode string>", 5, 1, 0, buffer, pointer), PLAIN)
    assert conformance.encode(yaml._yaml.Mark("<unicode string>", 5, 1, 0, None, None), PLAIN) == marks["problem_mark"]
    for broken in (["x", 5, 1, 0, "yaml.error.Mark"], ["x", 5, 1, "0", "yaml._yaml.Mark"],
                   ["x", 5, 1, 0, "yaml._yaml.Mark", None]):
        with pytest.raises(conformance.VectorFormatError, match=r"value\.\$mark: expected \[name, index, line, col"):
            conformance.check_value({"$mark": broken}, "value", output=True)


@pytest.mark.parametrize("fast", [False, True], ids=["python-parser", "c-parser"])
def test_a_composed_node_is_recorded_with_its_tag_value_marks_and_style(tmp_path, fast):
    yaml = pytest.importorskip("yaml")
    if fast and not yaml.__with_libyaml__:
        pytest.skip("this PyYAML is built without LibYAML")
    module, source = yaml_module(tmp_path, "tree", "compose")
    cases = cases_api.Cases("_yaml_stem")
    cases.value("tree", "nested", args=["a: [1, 'q']\n", fast])
    cases.value("tree", "shared", args=["a: &x [1]\nb: *x\n", fast])
    cases.value("tree", "empty", args=["", fast])
    read = through_a_file(cases, module, source)
    # The two parsers differ in the class of their marks and in how they name the plain scalar style.
    mark = (lambda *where: {"$mark": ["<unicode string>", *where, *(["yaml._yaml.Mark"] if fast else [])]})
    assert vector(read, "tree:empty")["expect"] == {"value": None}
    assert vector(read, "tree:nested")["expect"] == {"value": {"$node": [
        "mapping", "tag:yaml.org,2002:map", [[
            {"$node": ["scalar", "tag:yaml.org,2002:str", "a", mark(0, 0, 0), mark(1, 0, 1), "" if fast else None]},
            {"$node": ["sequence", "tag:yaml.org,2002:seq", [
                {"$node": ["scalar", "tag:yaml.org,2002:int", "1", mark(4, 0, 4), mark(5, 0, 5),
                           "" if fast else None]},
                {"$node": ["scalar", "tag:yaml.org,2002:str", "q", mark(7, 0, 7), mark(10, 0, 10), "'"]}],
                mark(3, 0, 3), mark(11, 0, 11), True]}]],
        mark(0, 0, 0), mark(12, 1, 0), False]}}
    # A node under two keys is written out under both; that the two are one object is not in the record.
    (_, first), (_, second) = vector(read, "tree:shared")["expect"]["value"]["$node"][2]
    assert first == second and first["$node"][0] == "sequence"
    # Each field decides the outcome.
    for index, other in ((1, "tag:yaml.org,2002:set"), (5, True)):
        changed = copy.deepcopy(vector(read, "tree:nested"))
        changed["expect"]["value"]["$node"][index] = other
        assert conformance.observed_differences(module, changed)
    # An alias inside the node its anchor names has no finite record, and capture says that.
    loop = cases_api.Cases("_yaml_stem")
    loop.value("tree", "contains-itself", args=["&x [*x]\n", fast])
    built, said = cases_api.build_vector(loop.cases[0], module)
    assert built is None and len(said) == 1
    assert said[0].startswith("tree:contains-itself: its outcome cannot be recorded: a YAML node that contains "
                              "itself (an alias inside the node its anchor names); a cyclic node graph cannot be "
                              "written out.")


def test_a_node_that_is_not_what_the_file_format_describes_is_refused():
    yaml = pytest.importorskip("yaml")
    node = yaml.compose("a: 1\n", Loader=yaml.SafeLoader)
    encoded = conformance.encode(node, PLAIN)
    conformance.check_value(encoded, "value", output=True)
    with pytest.raises(conformance.VectorFormatError, match=r"\$node describes a result"):
        conformance.check_value(encoded, "value", output=False)
    for change, pattern in (
            (lambda fields: fields.__setitem__(0, "document"), "expected .scalar, sequence or mapping, tag"),
            (lambda fields: fields.pop(), "expected .scalar, sequence or mapping, tag"),
            (lambda fields: fields.__setitem__(3, "0:0"), "expected a mark or null"),
            (lambda fields: fields.__setitem__(5, "block"), "expected a flow style or null"),
            (lambda fields: fields.__setitem__(2, [fields[2][0][0]]), "expected a list of .key node, value node."),
            (lambda fields: fields[2][0].__setitem__(1, "1"), "expected a node"),
            (lambda fields: fields[2][0][0]["$node"].__setitem__(2, 1), "expected a string")):
        broken = copy.deepcopy(encoded)
        change(broken["$node"])
        with pytest.raises(conformance.VectorFormatError, match=pattern):
            conformance.check_value(broken, "value", output=True)
    # What a node holds besides the recorded fields, or in place of them, is no node the record can keep.
    node.anchor = "x"
    with pytest.raises(conformance.Unencodable, match="only tag, value, start_mark, end_mark and flow_style"):
        conformance.encode(node, PLAIN)
    with pytest.raises(conformance.Unencodable, match="holds a builtins.str where a node belongs"):
        conformance.encode(yaml.SequenceNode("tag:yaml.org,2002:seq", ["text"]), PLAIN)
    # A style is the text of a scalar style or the truth of a flow style, or not set; nothing else is written out.
    for made, style, pattern in (
            (yaml.ScalarNode("tag:yaml.org,2002:str", "text", style=1), "style", "whose style is a int"),
            (yaml.ScalarNode("tag:yaml.org,2002:str", "text", style=True), "style", "whose style is a bool"),
            (yaml.SequenceNode("tag:yaml.org,2002:seq", [], flow_style="flow"), "flow_style",
             "whose flow_style is a str"),
            (yaml.MappingNode("tag:yaml.org,2002:map", [], flow_style=0), "flow_style", "whose flow_style is a int")):
        with pytest.raises(conformance.Unencodable, match=f"a YAML [a-z]+ node {pattern}"):
            conformance.encode(made, PLAIN)
        setattr(made, style, None)
        assert conformance.encode(made, PLAIN)["$node"][5] is None
    subclass = type("Scalar", (yaml.ScalarNode,), {})("tag:yaml.org,2002:str", "text")
    with pytest.raises(conformance.Unencodable, match="no lossless encoding"):
        conformance.encode(subclass, PLAIN)


# ------------------------------------------------------------------------- callables as inputs

CALLING_SIBLING = '''import os


class Unfit(ValueError):
    pass


def qualify(source):
    if not source.strip():
        raise Unfit("blank")
    return source.upper()


def peek(path):
    return os.path.exists(path)
'''
CALLING_STEM = '''%s


class Rejected(ValueError):
    pass


def reverse(source):
    return source[::-1]


def check(source, qualify_source=None):
    if qualify_source is None:
        raise Rejected("no qualifier")
    if not source:
        raise Rejected("empty")
    try:
        return ["qualified", qualify_source(source)]
    except ValueError as error:
        return ["unfit", type(error).__name__, str(error)]


def both(source, first, second):
    return [first(source, strict=True), second(source)]
'''
QUALIFY, PEEK = (cases_api.function(name, script="_calling_sibling") for name in ("qualify", "peek"))


def calling_tree(directory, imports: str = "import _calling_sibling  # noqa: F401", stem=None) -> conformance.ScriptTree:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "_calling_stem.py").write_text(stem or CALLING_STEM % imports, encoding="utf-8")
    (directory / "_calling_sibling.py").write_text(CALLING_SIBLING, encoding="utf-8")
    # The loader the shipped trees have: with it a script's plain import of its sibling resolves beside it.
    shutil.copy(conformance.TARGETS[0].directory / "_workspace_module_loader.py", directory)
    return conformance.ScriptTree(f"calling-{directory.name}", directory)


def calling_cases() -> cases_api.Cases:
    cases = cases_api.Cases("_calling_stem")
    cases.exclude("Rejected", "exception-class: the refusal of every check")
    cases.refusal("check", "no-qualifier", args=["text"], raises="stem.Rejected", message="no qualifier",
                  guard="qualify_source is None")
    cases.refusal("check", "empty", args=["", cases_api.stub(cases_api.returns("never asked"))],
                  raises="stem.Rejected", message="empty", guard="not source")
    cases.value("check", "own-function", args=["text", cases_api.function("reverse")])
    cases.value("check", "sibling-function", args=["text"], kwargs={"qualify_source": QUALIFY})
    cases.value("check", "sibling-function-refuses", args=[" ", QUALIFY])
    cases.value("check", "stub-returns", args=["text", cases_api.stub(cases_api.returns({"fit": True}))])
    cases.value("check", "stub-raises", args=["text", cases_api.stub(cases_api.raises("builtins.ValueError", "no", 2))])
    cases.value("check", "stub-raises-a-class-of-the-stem",
                args=["text", cases_api.stub(cases_api.raises("stem.Rejected", "by the stub"), calls=False)])
    cases.value("reverse", "text", args=["abc"])
    cases.value("both", "answers-from-a-table", args=["text"], kwargs={
        "first": cases_api.stub(cases_api.answers(
            (cases_api.call("text", strict=True), cases_api.returns(1)),
            (cases_api.call("other", strict=True), cases_api.raises("builtins.KeyError", "other")))),
        "second": cases_api.stub(cases_api.returns(None), calls=False)})
    return cases


def test_a_function_of_the_stem_or_a_sibling_is_an_argument_by_reference_resolved_in_each_tree(tmp_path):
    first, second = calling_tree(tmp_path / "one"), calling_tree(tmp_path / "two")
    module, other = first.load("_calling_stem"), second.load("_calling_stem")
    document = document_for(calling_cases(), module, first.source("_calling_stem"))
    read = conformance.parse_document(conformance.render_file(document), name="_calling_stem.json")
    assert read["vectors"] == document["vectors"]
    own, sibling = vector(read, "check:own-function"), vector(read, "check:sibling-function")
    assert own["args"][1] == {"$function": ["_calling_stem", "reverse"]}
    assert sibling["kwargs"] == [["qualify_source", {"$function": ["_calling_sibling", "qualify"]}]]
    assert own["expect"] == {"value": ["qualified", "txet"]} and sibling["expect"] == {"value": ["qualified", "TEXT"]}
    # The exception the sibling's function raises is the one the stem's own import of that sibling knows.
    assert vector(read, "check:sibling-function-refuses")["expect"] == {"value": ["unfit", "Unfit", "blank"]}
    # Each tree gets its own function: the one its stem holds, or the one of the sibling its stem imported.
    for tree_module in (module, other):
        assert conformance.decode(own["args"][1], tree_module) is tree_module.reverse
        assert conformance.decode(sibling["kwargs"][0][1], tree_module) is tree_module._calling_sibling.qualify
        assert [conformance.observed_differences(tree_module, item) for item in read["vectors"]] == [[]] * 10
    assert module.reverse is not other.reverse
    # A stem that does not import the sibling gets one load of it for all its references.
    alone = calling_tree(tmp_path / "three", imports="").load("_calling_stem")
    found = conformance.decode(sibling["kwargs"][0][1], alone)
    assert found is conformance.decode(sibling["kwargs"][0][1], alone) and found is not module._calling_sibling.qualify
    assert found.__code__.co_filename == str((tmp_path / "three" / "_calling_sibling.py").resolve())
    assert conformance.observed_differences(alone, sibling) == []
    # What is no module-level function of the scripts directory has no reference.
    def nested(source):
        return source

    for value, pattern in ((lambda source: source, "a lambda, a closure or defined inside another definition"),
                           (nested, "a lambda, a closure or defined inside another definition"),
                           (first.fresh("_calling_stem").reverse, "of another load of that script"),
                           (other.reverse, "defined outside the scripts directory"),
                           (calling_cases, "defined outside the scripts directory"),
                           (len, "no lossless encoding for builtins.builtin_function_or_method"),
                           ("text".upper, "no lossless encoding for builtins.builtin_function_or_method"),
                           (cases_api.Cases("x").exclude, "no lossless encoding for builtins.method")):
        with pytest.raises(conformance.Unencodable, match=pattern):
            conformance.encode(value, module)
    for tree, pattern in (({"$function": ["_calling_stem", "Rejected"]}, "has no module-level function Rejected of the scripts"),
                          ({"$function": ["_calling_stem", "os"]}, "has no module-level function os of the scripts"),
                          ({"$function": ["_missing_sibling", "qualify"]}, "there is no _missing_sibling.py beside"),
                          ({"$function": ["../elsewhere", "qualify"]}, r"expected \[script, function name\]"),
                          ({"$function": "_calling_stem.reverse"}, r"expected \[script, function name\]")):
        with pytest.raises(conformance.VectorFormatError, match=pattern):
            conformance.decode(tree, module)


def test_a_stub_is_data_in_the_vector_file_and_the_calls_it_receives_are_part_of_the_outcome(tmp_path):
    tree = calling_tree(tmp_path / "scripts")
    module = tree.load("_calling_stem")
    document = document_for(calling_cases(), module, tree.source("_calling_stem"))
    read = conformance.parse_document(conformance.render_file(document), name="_calling_stem.json")
    returned, raised = vector(read, "check:stub-returns"), vector(read, "check:stub-raises")
    # The whole behaviour is written out, and what the stub was called with is recorded after the call.
    assert returned["args"][1] == {"$stub": [["returns", {"$dict": [["fit", True]]}], []]}
    assert returned["expect"] == {"value": ["qualified", {"$dict": [["fit", True]]}], "args_after": [
        "text", {"$stub": [["returns", {"$dict": [["fit", True]]}], [[["text"], []]]]}]}
    assert raised["args"][1] == {"$stub": [["raises", "builtins.ValueError", ["no", 2]], []]}
    assert raised["expect"]["value"] == ["unfit", "ValueError", "('no', 2)"]
    assert raised["expect"]["args_after"][1]["$stub"][1] == [[["text"], []]]
    # A stub that is never called stays as it was passed; one told not to keep its calls records none.
    assert "args_after" not in vector(read, "check:empty")["expect"]
    quiet = vector(read, "check:stub-raises-a-class-of-the-stem")
    assert quiet["args"][1] == {"$stub": [["raises", "stem.Rejected", ["by the stub"]], None]}
    assert quiet["expect"] == {"value": ["unfit", "Rejected", "by the stub"]}
    table = vector(read, "both:answers-from-a-table")
    assert table["kwargs"][0][1] == {"$stub": [["answers", [
        [["text"], [["strict", True]], ["returns", 1]],
        [["other"], [["strict", True]], ["raises", "builtins.KeyError", ["other"]]]]], []]}
    assert table["expect"]["value"] == [1, None]
    assert table["expect"]["kwargs_after"][0][1]["$stub"][1] == [[["text"], [["strict", True]]]]
    assert table["expect"]["kwargs_after"][1] == table["kwargs"][1]
    assert [conformance.observed_differences(module, item) for item in read["vectors"]] == [[]] * 10

    def mutant(name: str, old: str, new: str) -> ModuleType:
        assert CALLING_STEM.count(old) == 1
        return calling_tree(tmp_path / name, stem=(CALLING_STEM % "import _calling_sibling").replace(old, new)
                            ).load("_calling_stem")

    # A stem that no longer calls the qualifier, calls it twice or with something else turns the vector red,
    # although the value it returns is the same.
    stopped = mutant("stopped", "qualify_source(source)]", '{"fit": True}]')
    assert conformance.observed_differences(stopped, returned) == [
        'expect.args_after: expected ["text", {"$stub": [["returns", {"$dict": [["fit", true]]}], [[["text"], []]]]}], '
        "observed nothing"]
    twice = mutant("twice", "qualify_source(source)]", "(qualify_source(source), qualify_source(source))[1]]")
    assert "args_after" in conformance.observed_differences(twice, returned)[0]
    padded = mutant("padded", "qualify_source(source)]", 'qualify_source(source + " ")]')
    assert "args_after" in conformance.observed_differences(padded, returned)[0]
    assert conformance.observed_differences(padded, quiet) == []  # this stub keeps no calls
    # A call the table of answers does not hold leaves the vector without an outcome: a difference in a test
    # run and, at capture, a problem under the case -- also where the stem would handle any exception.
    loose = mutant("loose", "first(source, strict=True)", "first(source)")
    assert conformance.observed_differences(loose, table) == [
        "expect: the stem now calls a stub in a way the vector does not provide for (both:answers-from-a-table: "
        'a stub was called with [["text"], []], which its table of answers does not hold)']
    cases = cases_api.Cases("_calling_stem")
    cases.value("check", "unknown-call", args=["text", cases_api.stub(cases_api.answers(
        (cases_api.call("other"), cases_api.returns(1))))])
    assert cases_api.build_vector(cases.cases[0], module) == (None, [
        'check:unknown-call: a stub was called with [["text"], []], which its table of answers does not hold'])
    # What is not such data is no stub.
    for broken, pattern in (
            ([["returns"], []], r"expected \[behaviour, calls or null\]"),
            ([["calls", 1], []], r'expected \["returns", value\] or \["raises"'),
            ([["raises", "_calling_sibling.Unfit", []], []], "expected an exception class of builtins or the stem"),
            ([["returns", {"$type": "builtins.int"}], []], r"\$type describes a result"),
            ([["answers", []], []], "with at least one entry"),
            ([["answers", [[[1], [], ["returns", 1]], [[1], [], ["returns", 2]]]], []], "one answer for each call"),
            ([["returns", 1], [[1]]], r"expected \[positional arguments, \[\[name, value\], \.\.\.\]\]"),
            ([["returns", 1], [5]], r"calls\[0\]: expected \[positional arguments, \[\[name, value\]"),
            ([["returns", 1], [[[], []], "xy"]], r"calls\[1\]: expected \[positional arguments, \[\[name, value\]"),
            ([["returns", 1], [None]], r"calls\[0\]: expected \[positional arguments, \[\[name, value\]")):
        with pytest.raises(conformance.VectorFormatError, match=pattern):
            conformance.check_value({"$stub": broken}, "value", output=True)
    # Also inside a whole document: a malformed stub is a format error of the file, never a crash of its reader.
    document["vectors"][0]["args"].append({"$stub": [["returns", 1], [5]]})
    with pytest.raises(conformance.VectorFormatError, match=r"calls\[0\]: expected \[positional arguments"):
        conformance.validate_document(document, name="_calling_stem.json")
    with pytest.raises(conformance.VectorFormatError, match="stem.Missing is not an exception class"):
        conformance.decode({"$stub": [["raises", "stem.Missing", []], None]}, module)
    with pytest.raises(ValueError, match="takes pairs of call"):
        cases_api.answers((cases_api.call(1), 2))


def test_a_table_of_answers_knows_a_call_by_its_keyword_names_whatever_order_they_are_passed_in():
    table = [["answers", [[[1], [["first", 2], ["second", 3]], ["returns", "both"]],
                          [[1], [["second", 3]], ["returns", "one"]]]], []]
    conformance.check_value({"$stub": table}, "value", output=False)
    stub = conformance.Stub(table, PLAIN)
    assert stub(1, second=3, first=2) == "both" and stub(1, first=2, second=3) == "both" and stub(1, second=3) == "one"
    # The calls are recorded as they were made: the order of the keywords is part of what the stem did.
    assert stub.calls == [[[1], [["second", 3], ["first", 2]]], [[1], [["first", 2], ["second", 3]]],
                          [[1], [["second", 3]]]]
    assert stub.failures == []
    # Two entries that differ only in that order are one call, and a table answers each call once.
    table[0][1][1] = [[1], [["second", 3], ["first", 2]], ["returns", "again"]]
    with pytest.raises(conformance.VectorFormatError, match="one answer for each call in the table"):
        conformance.check_value({"$stub": table}, "value", output=False)


def test_callable_arguments_work_in_the_replay_and_guard_removal_processes_and_under_the_tripwire(
        tmp_path, monkeypatch):
    scripts = tmp_path / "scripts"
    tree = calling_tree(scripts)
    module = tree.load("_calling_stem")
    cases = calling_cases()
    missing = "/no-such-directory-for-conformance/file.txt"
    cases.value("check", "sibling-function-reads-outside", args=[missing, PEEK])
    document = document_for(cases, module, tree.source("_calling_stem"))
    document["capture"]["source"] = "scripts/_calling_stem.py"
    raw = conformance.render_file(document)
    monkeypatch.setattr(capture, "HASH_SEEDS", ("1",))
    monkeypatch.chdir(tmp_path)
    # In a new process every reference and stub is built from the file alone. A sibling's function that
    # reads outside the scripts directory is refused like any code of the scripts directory.
    problems, modules = capture.replay_report(scripts, "_calling_stem", raw)
    assert modules == set() and len(problems) == 1
    assert problems[0].startswith("check:sibling-function-reads-outside: its call reaches outside its arguments "
                                  f"(os.stat {missing!r})")
    # With its guard removed, check:empty goes on to call its stub and returns: the vector goes red, as it must.
    assert capture.contained_guard_removal(scripts, "_calling_stem", raw) == []
    document["vectors"] = [item for item in document["vectors"] if item["id"] != "check:no-qualifier"]
    vector(document, "check:empty")["guards"] = [["qualify_source is None", 1]]
    assert capture.contained_guard_removal(scripts, "_calling_stem", conformance.render_file(document))[0].startswith(
        "check:empty: ")


MOVING_HELPER = '''def qualify(value):
    return value + 1


class Kit:
    def fit(self):
        return self
'''
MOVING_REST = '''

def apply(function, value):
    return function(value)


def pick():
    return qualify
'''
MOVING_NAMES = '''from posixpath import basename

other = qualify
fit = Kit.fit
'''


def test_a_function_reference_is_the_same_after_the_function_moves_to_a_sibling_the_stem_takes_it_from(tmp_path):
    def tree(name: str, stem: str) -> ModuleType:
        (tmp_path / name).mkdir()
        (tmp_path / name / "_moving_stem.py").write_text(stem, encoding="utf-8")
        (tmp_path / name / "_moving_helper.py").write_text(MOVING_HELPER, encoding="utf-8")
        shutil.copy(conformance.TARGETS[0].directory / "_workspace_module_loader.py", tmp_path / name)
        return conformance.ScriptTree(f"moving-{name}", tmp_path / name).load("_moving_stem")

    before = tree("before", MOVING_HELPER + MOVING_REST)
    after = tree("after", "from _moving_helper import Kit, qualify\n" + MOVING_REST + MOVING_NAMES)
    reference = {"$function": ["_moving_stem", "qualify"]}
    takes = {"id": "apply:one", "kind": "call", "target": "apply", "receiver": None, "args": [reference, 1],
             "kwargs": []}
    gives = {"id": "pick:it", "kind": "call", "target": "pick", "receiver": None, "args": [], "kwargs": []}
    for module in (before, after):
        # The reference names the script that provides the function, and the stem still does.
        assert conformance.decode(reference, module) is module.qualify
        assert conformance.encode(module.qualify, module) == reference
        assert conformance.run_vector(module, takes) == {"value": 2}
        assert conformance.run_vector(module, gives) == {"value": reference}
    assert after.qualify.__code__.co_filename.endswith("_moving_helper.py")
    # There is one spelling: what the stem provides under the function's name is not also named by its file.
    with pytest.raises(conformance.VectorFormatError, match="does not round-trip"):
        conformance.decode({"$function": ["_moving_helper", "qualify"]}, after)
    # A function of the sibling the stem does not provide is named by the sibling, in the load the stem imported.
    del after.qualify
    assert conformance.encode(after.other, after) == {"$function": ["_moving_helper", "qualify"]}
    assert conformance.decode({"$function": ["_moving_helper", "qualify"]}, after) is after.other
    # Looking a name up in a script does not make everything found there a function of it: one held under
    # another name than its own, a method, and a function from outside the scripts directory are refused.
    for name in ("other", "fit", "basename", "Kit", "missing"):
        with pytest.raises(conformance.VectorFormatError,
                           match=f"_moving_stem.py has no module-level function {name} of the scripts directory"):
            conformance.stem_function(after, "_moving_stem", name)
    for value in (after.fit, after.basename):
        with pytest.raises(conformance.Unencodable):
            conformance.encode(value, after)


# ------------------------------------------------------------------------- trees

def test_each_tree_loads_its_own_module_without_leaking_a_bare_stem():
    modules = [conformance.target_module(target, SHIPPED_STEM) for target in conformance.TARGETS]
    assert len({id(module) for module in modules}) == len(modules)
    assert len({id(module.ComputationInvalid) for module in modules}) == len(modules)
    for target, module in zip(conformance.TARGETS, modules, strict=True):
        assert module.__file__ == str((target.directory / f"{SHIPPED_STEM}.py").resolve())
    # Other suites may bind the bare stem by loading a sibling directly; ours never do.
    assert all(sys.modules.get(SHIPPED_STEM) is not module for module in modules)


def test_a_fresh_load_of_a_shipped_stem_is_a_module_of_its_own():
    target = conformance.TARGETS[0]
    shared, before = conformance.target_module(target, SHIPPED_STEM), dict(sys.modules)
    first, second = target.fresh(SHIPPED_STEM), target.fresh(SHIPPED_STEM)
    assert len({id(shared), id(first), id(second)}) == 3
    assert first.__file__ == shared.__file__ and first.ComputationInvalid is not shared.ComputationInvalid
    assert conformance.target_module(target, SHIPPED_STEM) is shared
    assert {name for name in sys.modules if name not in before and SHIPPED_STEM in name} == set()


def test_vectors_run_on_a_load_that_no_other_test_module_can_have_patched(monkeypatch):
    target = conformance.TARGETS[0]
    path = target.directory / f"{SHIPPED_STEM}.py"
    # What any other test module gets for the same script, under whatever name it asks.
    shared = load_isolated_module("conformance_harness_shared_probe", path)
    assert load_isolated_module("conformance_harness_shared_again", path) is shared
    own = conformance.target_module(target, SHIPPED_STEM)
    assert own is not shared and own.ComputationInvalid is not shared.ComputationInvalid
    assert conformance.target_module(target, SHIPPED_STEM) is own  # loaded once for all its vectors
    # A patch left on the shared module does not reach a vector.
    limit = {"id": "MAX_DIGITS:value", "kind": "constant", "target": "MAX_DIGITS", "receiver": None, "args": [],
             "kwargs": [], "guards": [], "expect": {"value": shared.MAX_DIGITS}}
    text = {"id": "decimal_text:x", "kind": "call", "target": "decimal_text", "receiver": None,
            "args": [{"$decimal": "1.5"}], "kwargs": [], "guards": [], "expect": {"value": "1.5"}}
    monkeypatch.setattr(shared, "MAX_DIGITS", shared.MAX_DIGITS + 1)
    monkeypatch.setattr(shared, "decimal_text", lambda value: "patched")
    for probe in (limit, text):
        assert conformance.VectorCheck(target, SHIPPED_STEM, probe).check() is None


def test_a_refusal_raised_by_another_tree_does_not_match():
    first, second = (conformance.target_module(target, SHIPPED_STEM) for target in conformance.TARGETS[:2])
    own = conformance.describe_refusal(second.ComputationInvalid("x"), second)
    foreign = conformance.describe_refusal(first.ComputationInvalid("x"), second)
    assert own["class"] == "stem.ComputationInvalid" and foreign["class"] != own["class"]


def test_a_failing_vector_names_tree_stem_and_vector_and_no_way_to_edit_it():
    probe = {"id": "MAX_DIGITS:value", "kind": "constant", "target": "MAX_DIGITS", "receiver": None, "args": [],
             "kwargs": [], "guards": [], "expect": {"value": 129}}
    check = conformance.VectorCheck(conformance.TARGETS[1], SHIPPED_STEM, probe)
    with pytest.raises(AssertionError) as failure:
        check.check()
    message = str(failure.value)
    assert f"{conformance.TARGETS[1].name}/{SHIPPED_STEM}/MAX_DIGITS:value" in message
    assert "The vector is the reference; the behaviour change is in the stem." in message
    assert not re.search(r"restate|retire|ledger|recapture|capture", message)


# ------------------------------------------------------------------------- family modules

def test_define_tests_gives_a_module_every_test_at_once():
    namespace: dict = {"__name__": "tests.test_core_conformance_computation"}
    module_file = str(conformance.REPO_ROOT / conformance.module_for(SHIPPED_STEM))
    suite = conformance.define_tests(module_file, namespace)
    names = {conformance.OWNERSHIP_TEST, *conformance.TESTS}
    assert names == {name for name in namespace if name.startswith("test_")}
    assert SHIPPED_STEM in [item.stem for item in suite.files]
    for name in conformance.TESTS:
        (mark,) = namespace[name].pytestmark
        assert mark.name == "parametrize" and mark.args[1], name
    every = namespace["test_vectors"].pytestmark[0].args[1]
    assert len({str(group) for group in every}) == len(every)
    seen = 0
    for file in suite.files:
        document = file.document
        groups = [group for group in every if group.stem == file.stem]
        seen += len(groups)
        functions = list(dict.fromkeys(item["target"] for item in document["vectors"]))
        # One test for each tree and function, and between them every vector once for each tree, in file order.
        assert [str(group) for group in groups] == [f"{target.name}/{file.stem}/{function}"
                                                    for target in conformance.TARGETS for function in functions]
        for target in conformance.TARGETS:
            held = [item["id"] for group in groups if group.target is target for item in group.vectors]
            assert sorted(held) == sorted(item["id"] for item in document["vectors"]) and len(set(held)) == len(held)
        assert all(item["target"] == group.function for group in groups for item in group.vectors)
    assert seen == len(every)


def sample_groups(file=None) -> dict:
    suite = conformance.Suite("module", [file or with_capture()], targets=(SAMPLE,))
    return {group.function: group for group in suite.vector_checks()}


def test_a_changed_vector_turns_the_test_of_its_function_red_and_is_named():
    file = with_capture()
    namespace: dict = {}
    conformance.define_tests(str(conformance.REPO_ROOT / conformance.module_for(SHIPPED_STEM)), namespace)
    test = namespace["test_vectors"]
    groups = sample_groups(file)
    assert len(groups) > 1 and len(groups["double"].vectors) > 1
    assert sum(len(group.vectors) for group in groups.values()) == len(file.document["vectors"])
    for group in groups.values():
        assert str(group) == f"harness-sample/{STEM}/{group.function}"
        test(group)  # green as captured
    vector(file.document, "double:two")["expect"] = {"value": 5}
    with pytest.raises(AssertionError) as failure:
        test(groups["double"])
    message = str(failure.value)
    assert message.startswith(f"harness-sample/{STEM}/double: 1 of {len(groups['double'].vectors)} vectors failed\n\n"
                              f"harness-sample/{STEM}/double:two: the stem no longer does what the vector records\n"
                              "  expect.value: expected 5, observed 4\n")
    assert not re.search(r"restate|retire|ledger|recapture|capture", message)
    for function, group in groups.items():
        if function != "double":
            test(group)  # a function whose vectors are as they were stays green


def test_every_failing_vector_of_a_function_is_named_and_none_stops_the_rest(monkeypatch):
    file = with_capture()
    group = max(sample_groups(file).values(), key=lambda item: len(item.vectors))
    ids = [item["id"] for item in group.vectors]
    assert len(ids) > 2
    name = f"harness-sample/{STEM}/{group.function}"
    ran = []
    run_vector = conformance.run_vector
    monkeypatch.setattr(conformance, "run_vector",
                        lambda module, item, trace=None: ran.append(item["id"]) or run_vector(module, item, trace))
    first, last = group.vectors[0], group.vectors[-1]
    first["expect"] = {"value": "changed"}
    last["args"] = [{"$object": ["Missing", []]}]  # cannot even be run: no outcome to compare
    with pytest.raises(AssertionError) as failure:
        group.check()
    message = str(failure.value)
    assert ran == ids  # the first failure did not end the run
    assert message.startswith(f"{name}: 2 of {len(ids)} vectors failed\n\n")
    assert f"harness-sample/{STEM}/{first['id']}: the stem no longer does what the vector records" in message
    assert (f"harness-sample/{STEM}/{last['id']}: the vector could not be run: VectorFormatError: $object: the stem "
            "exposes no dataclass named 'Missing'") in message
    assert message.index(first["id"]) < message.index(last["id"])
    assert not any(f"/{STEM}/{other}:" in message for other in ids[1:-1])


def test_each_vector_of_a_group_runs_on_a_thread_of_its_own_under_the_pinned_settings(monkeypatch):
    group = max(sample_groups().values(), key=lambda item: len(item.vectors))
    seen = []
    run = conformance._run_vector

    def watched(module, item, trace):
        # Called by the thread's body and nothing else: the stack is as empty as for a vector run alone.
        on_its_own = threading.get_ident() != main and sys._getframe().f_back.f_back is None
        with conformance.pinned_environment():
            pinned = (sys.getrecursionlimit(), sys.get_int_max_str_digits(), decimal.getcontext().flags.copy())
        decimal.getcontext().prec = 3  # what one vector leaves behind on its thread is gone for the next
        seen.append((item["id"], on_its_own, pinned, module))
        return run(module, item, trace)

    main = threading.get_ident()
    monkeypatch.setattr(conformance, "_run_vector", watched)
    before = decimal.getcontext().prec
    assert group.check() is None and decimal.getcontext().prec == before
    assert len(group.vectors) > 2 and [item[0] for item in seen] == [item["id"] for item in group.vectors]
    fresh = conformance.fresh_context()
    assert all(on_its_own and pinned[:2] == (conformance.PINNED["recursion_limit"],
                                             conformance.PINNED["int_max_str_digits"])
               and pinned[2] == fresh.flags for _, on_its_own, pinned, _ in seen)
    assert {id(item[3]) for item in seen} == {id(conformance.target_module(SAMPLE, STEM))}  # one load for them all


def test_one_vector_can_be_run_alone_and_such_a_run_never_passes(monkeypatch):
    file = with_capture()
    groups = sample_groups(file)
    ran = []
    run_vector = conformance.run_vector
    monkeypatch.setattr(conformance, "run_vector",
                        lambda module, item, trace=None: ran.append(item["id"]) or run_vector(module, item, trace))
    monkeypatch.setenv(conformance.ONLY_VECTOR, "double:two")
    reason = groups["double"].check()
    assert ran == ["double:two"]
    assert reason == (f"harness-sample/{STEM}/double: CONFORMANCE_VECTOR=double:two is set, so only that vector was "
                      f"run (it does what it records) and {len(groups['double'].vectors) - 1} were not")
    other = next(group for function, group in groups.items() if function != "double")
    assert other.check() == (f"{other}: CONFORMANCE_VECTOR=double:two is set, so none of its {len(other.vectors)} "
                             "vectors was run")
    assert ran == ["double:two"]
    vector(file.document, "double:two")["expect"] = {"value": 5}
    with pytest.raises(AssertionError, match=r"double: 1 of 1 vectors failed\n\nharness-sample/_sample_stem/double:two"):
        groups["double"].check()
    monkeypatch.setenv(conformance.ONLY_VECTOR, "")
    with pytest.raises(AssertionError, match=rf"double: 1 of {len(groups['double'].vectors)} vectors failed"):
        groups["double"].check()


def test_a_family_module_reads_no_vector_file_but_its_own(tmp_path):
    raw = sample_bytes()
    (tmp_path / NAME).write_bytes(raw)
    (tmp_path / "_other_family.json").write_bytes(b"not a vector file")
    assert [(item.stem, item.error) for item in conformance.read_vector_files(tmp_path, conformance.module_for(STEM))] \
        == [(STEM, None)]
    both = conformance.read_vector_files(tmp_path)
    assert [item.stem for item in both] == ["_other_family", STEM] and both[0].error and both[1].error is None


TRUNCATED = '''"""A family module that keeps the suite and drops the tests."""

from tests import _conformance as conformance

SUITE = conformance.Suite.for_module(__file__)


def test_this_module_owns_vector_files():
    assert SUITE.files
'''


@pytest.mark.parametrize("source", [
    TRUNCATED,
    '"""Docstring."""\nfrom tests import _conformance as conformance\n',
    '"""Docstring."""\nfrom tests import _conformance as conformance\n'
    'conformance.define_tests(__file__, globals())\ndel test_vectors\n',
    '"""Docstring."""\nfrom tests import _conformance as conformance\n'
    'conformance.define_tests(__file__, {})\n',
    '"""Docstring."""\nfrom tests import _conformance as conformance\nif False:\n'
    '    conformance.define_tests(__file__, globals())\n',
], ids=["hand-written-tests", "no-call", "deletes-a-test", "other-namespace", "conditional"])
def test_a_family_module_that_could_omit_a_test_is_refused(source):
    assert conformance.family_module_problems(source)


def test_a_family_module_is_a_docstring_the_import_and_the_one_call():
    assert conformance.family_module_problems(
        '"""Docstring."""\n\nfrom tests import _conformance as conformance\n\n'
        'conformance.define_tests(__file__, globals())\n') == []


# ------------------------------------------------------------------------- capture stays out of tests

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
    paths = [root / "_conformance.py", root / "_conformance_cases.py", root / "_conformance_basis.py",
             *sorted(root.glob("test_core_conformance*.py")), *sorted(conformance.VECTOR_DIR.glob("*.cases.py"))]
    for path in paths:
        assert not [name for name in _imports(path) if "capture" in name], path.name


def test_the_harness_does_not_load_pytest_until_it_defines_tests():
    for name in ("_conformance.py", "_conformance_cases.py", "_conformance_basis.py", "_conformance_capture.py"):
        tree = ast.parse((conformance.REPO_ROOT / "tests" / name).read_text(encoding="utf-8"))
        assert not [node for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom))
                    and "pytest" in ast.unparse(node)], name


# ------------------------------------------------------------------------- shipped files

def test_every_vector_file_parses_and_its_family_module_defines_every_test():
    files = conformance.read_vector_files()
    assert files
    for item in files:
        assert item.error is None, item.error
        module = conformance.REPO_ROOT / conformance.module_for(item.stem)
        assert module.is_file(), f"{item.stem}: its family module {module.name} does not exist"
        problems = conformance.family_module_problems(module.read_text(encoding="utf-8"))
        assert not problems, f"{module.name}: {problems[0]}"
        assert conformance.cases_path(item.stem).is_file(), f"{item.stem}.cases.py is missing"


def test_every_family_module_owns_a_vector_file():
    owned = {conformance.module_for(item.stem) for item in conformance.read_vector_files()}
    present = {path.relative_to(conformance.REPO_ROOT).as_posix()
               for path in (conformance.REPO_ROOT / "tests").glob("test_core_conformance_*.py")}
    assert present == owned


def test_every_cases_file_has_a_vector_file():
    stems = {path.name.removesuffix(".cases.py") for path in conformance.VECTOR_DIR.glob("*.cases.py")}
    assert stems == {path.name.removesuffix(".json") for path in conformance.VECTOR_DIR.glob("*.json")}


def test_no_vector_file_on_the_default_branch_was_deleted():
    try:
        deleted, gained, where = conformance.HERE.missing_vector_files()
    except conformance.HistoryUnavailable as reason:
        pytest.skip(f"history not checked: {reason}")
    assert not deleted, f"vector files on {where} were deleted here: {deleted}"
    if gained:
        pytest.skip(f"{where} has gained vector files since this branch was cut: {gained}. Merge the default "
                    "branch into this one")


def test_json_reader_limits_are_what_the_codec_assumes():
    assert len(str(2**conformance.JSON_INT_BITS)) < sys.get_int_max_str_digits()
    with pytest.raises(ValueError):
        json.loads("9" * 5000)


# ------------------------------------------------------------------------- vectors that need a distribution

# ``tzdata`` is a declared dependency of the project that every environment has, and a package of data only:
# a vector that needs it can read it, and importing it twice is harmless. ``absent`` is a distribution nobody has.
NEEDED = "tzdata"
ABSENT = "evidence-wiki-no-such-distribution"

NEEDING_STEM = '''import importlib.metadata
from pathlib import Path


def plain(value):
    return value + 1


def special(value):
    import tzdata

    return importlib.metadata.version("tzdata"), Path(tzdata.__file__).name, value


def reads(path):
    return Path(path).read_text(encoding="utf-8")
'''
LINE_OF = {text: number for number, text in enumerate(NEEDING_STEM.splitlines(), 1)}


def needing_cases(*, needs=NEEDED, with_needs=True):
    cases = cases_api.Cases("_needing_stem")
    cases.exclude("reads", "effectful: reads the file it is given, which the vectors of the replay tests do")
    cases.value("plain", "one", args=[1])
    cases.value("special", "one", args=[1], needs=needs if with_needs else None)
    return cases


def needing_document(tmp_path, cases=None, *, source=NEEDING_STEM):
    scripts = tmp_path / "scripts"
    scripts.mkdir(exist_ok=True)
    (scripts / "_needing_stem.py").write_text(source, encoding="utf-8")
    tree = conformance.ScriptTree("needing", scripts)
    document = document_for(cases or needing_cases(), lambda: tree.fresh("_needing_stem"), source)
    document["capture"]["source"] = "scripts/_needing_stem.py"
    if any(item.get("needs") for item in document["vectors"]):
        document["capture"]["optional"] = [conformance.dependency_entry(NEEDED)]
    return document, scripts, tree


def test_a_case_may_name_the_distributions_it_needs_and_the_vector_records_them_sorted():
    cases = cases_api.Cases("_s")
    cases.value("f", "none")
    cases.value("f", "one", needs="b-dist")
    cases.value("f", "two", needs=["b-dist", "a-dist", "b-dist"])
    cases.refusal("f", "refused", raises="builtins.KeyError", message="x", guard="g", needs=("z",))
    assert [item.needs for item in cases.cases] == [(), ("b-dist",), ("a-dist", "b-dist"), ("z",)]
    module = ModuleType("m")
    module.f = lambda: 1
    stored = [cases_api.case_vector(item, module) for item in cases.cases]
    assert ["needs" in item for item in stored] == [False, True, True, True]
    assert stored[2]["needs"] == ["a-dist", "b-dist"]


@pytest.mark.parametrize("needs", [5, [""], [" padded "], [None], ("a", 1)])
def test_a_case_that_needs_something_that_is_no_distribution_name_is_refused(needs):
    with pytest.raises(ValueError, match="needs= is the name of a distribution"):
        cases_api.Cases("_s").value("f", "x", needs=needs)


def test_a_vector_file_records_what_its_vectors_need(tmp_path):
    document, _scripts, _tree = needing_document(tmp_path)
    raw = conformance.render_file(document)
    parsed = conformance.parse_document(raw, name="_needing_stem.json")
    assert [item.get("needs") for item in parsed["vectors"]] == [None, [NEEDED]]
    assert parsed["capture"]["optional"] == [conformance.dependency_entry(NEEDED)]
    assert parsed["coverage"]["optional"]
    assert b'"needs"' in raw and raw.count(b'"needs"') == 1


def mutated(tmp_path, change):
    document, _scripts, _tree = needing_document(tmp_path)
    change(document)
    with pytest.raises(conformance.VectorFormatError) as error:
        conformance.parse_document(conformance.render_file(document), name="_needing_stem.json")
    return str(error.value)


@pytest.mark.parametrize(("change", "pattern"), [
    (lambda d: d["vectors"][0].__setitem__("needs", [ABSENT]), "is not among the distributions in capture.optional"),
    (lambda d: d["vectors"][1].__setitem__("needs", []), "needs: expected the sorted names"),
    (lambda d: d["vectors"][1].__setitem__("needs", [NEEDED, "a-dist"]), "needs: expected the sorted names"),
    (lambda d: d["vectors"][1].__setitem__("needs", [NEEDED, NEEDED]), "needs: expected the sorted names"),
    (lambda d: d["vectors"][1].__setitem__("needs", NEEDED), "needs: expected the sorted names"),
    (lambda d: d["vectors"][1].__setitem__("needs", [5]), "needs: expected the sorted names"),
    (lambda d: d["vectors"][1].pop("needs"), "names exactly the distributions that some vector needs"),
    (lambda d: d["capture"].__setitem__("optional", []), "capture.optional: expected a non-empty"),
    (lambda d: d["capture"].__setitem__("optional", [["z-dist", "1"], ["a-dist", "1"]]), "capture.optional: expected a non-empty"),
    (lambda d: d["capture"].__setitem__("optional", [[NEEDED, "1"], [ABSENT, "1"]]), "capture.optional"),
    (lambda d: d["capture"].__setitem__("dependencies", [[NEEDED, "1"]]), "naming no distribution that capture.dependencies names"),
    (lambda d: d["capture"].__delitem__("optional"), "unknown fields"),
    (lambda d: d["coverage"].__setitem__("optional", []), "coverage.optional"),
    (lambda d: d["coverage"].__setitem__("optional", [9, 3]), "coverage.optional"),
    (lambda d: d["coverage"].__setitem__("optional", [3, 3]), "coverage.optional"),
    (lambda d: d["coverage"].__setitem__("optional", ["3"]), "coverage.optional"),
])
def test_what_a_vector_file_says_about_needs_must_agree_with_itself(tmp_path, change, pattern):
    assert re.search(pattern, mutated(tmp_path, change))


def test_a_file_whose_coverage_names_optional_lines_without_optional_dependencies_is_refused(tmp_path):
    document, _scripts, _tree = needing_document(tmp_path, needing_cases(with_needs=False))
    document["coverage"]["optional"] = [3]
    with pytest.raises(conformance.VectorFormatError, match="unknown fields"):
        conformance.parse_document(conformance.render_file(document), name="_needing_stem.json")


def test_a_file_without_needs_has_none_of_the_new_keys(tmp_path):
    document, _scripts, _tree = needing_document(tmp_path, needing_cases(with_needs=False))
    raw = conformance.render_file(document)
    assert b"optional" not in raw and b"needs" not in raw
    conformance.parse_document(raw, name="_needing_stem.json")


def test_a_distribution_is_available_where_it_is_installed(monkeypatch):
    assert conformance.installed(NEEDED) and not conformance.installed(ABSENT)
    assert conformance.missing_needs([NEEDED, ABSENT]) == [ABSENT]
    assert conformance.missing_needs({"needs": [ABSENT, NEEDED]}) == [ABSENT]
    assert conformance.missing_needs({"id": "no needs"}) == [] and conformance.runnable({"id": "x"})
    assert conformance.runnable({"needs": [NEEDED]}) and not conformance.runnable({"needs": [ABSENT]})


def test_a_missing_optional_distribution_is_no_reason_to_distrust_the_other_vectors(tmp_path):
    document, *_ = needing_document(tmp_path)
    capture_ = document["capture"]
    assert conformance.environment_differences(capture_) == ([], [])
    capture_["optional"] = [[ABSENT, "1.0"]]
    assert conformance.environment_differences(capture_) == ([], [])
    capture_["optional"] = [[NEEDED, "0.0.1"]]
    fatal, other = conformance.environment_differences(capture_)
    assert fatal == [] and other == [f"captured with {NEEDED} 0.0.1, running {importlib.metadata.version(NEEDED)}"]
    capture_["dependencies"] = [[ABSENT, "1"]]
    assert conformance.environment_differences(capture_)[0] == [f"captured with {ABSENT} 1, which is not installed here"]


def test_vectors_that_need_a_distribution_are_a_group_of_their_own_and_are_skipped_where_it_is_absent(tmp_path, monkeypatch):
    cases = needing_cases()
    cases.value("special", "plain-one", args=[2])
    document, _scripts, tree = needing_document(tmp_path, cases)
    suite = conformance.Suite("tests/test_core_conformance_needing.py",
                              [conformance.VectorFile(tmp_path / "_needing_stem.json", document, None)],
                              targets=(tree,))
    groups = suite.vector_checks()
    assert [str(group) for group in groups] == ["needing/_needing_stem/plain", f"needing/_needing_stem/special (needs {NEEDED})",
                                                "needing/_needing_stem/special"]
    assert [group.needs for group in groups] == [(), (NEEDED,), ()]
    assert [len(group.vectors) for group in groups] == [1, 1, 1]
    assert [group.check() for group in groups] == [None, None, None]
    # Where the distribution is not installed only the group that needs it is left out, with the reason.
    monkeypatch.setattr(conformance, "installed", lambda name: name != NEEDED)
    reasons = [group.check() for group in groups]
    assert [reasons[0], reasons[2]] == [None, None]
    assert reasons[1].startswith(f"needing/_needing_stem/special (needs {NEEDED}): 1 vectors are not run: {NEEDED} is not installed here")
    assert "capture.optional" in reasons[1]


def test_a_group_that_needs_a_distribution_still_fails_when_a_vector_differs(tmp_path):
    document, _scripts, tree = needing_document(tmp_path)
    document["vectors"][1]["args"] = [{"$tuple": []}]
    group = conformance.VectorGroup(tree, "_needing_stem", "special", [document["vectors"][1]], False, (NEEDED,))
    with pytest.raises(AssertionError, match="special:one"):
        group.check()


def test_where_a_distribution_differs_the_file_check_runs_only_the_vectors_that_can_run(tmp_path, monkeypatch):
    document, _scripts, tree = needing_document(tmp_path)
    # Another distribution differs, so that the vectors are run by the file check whether or not the one they need is there.
    document["capture"]["dependencies"] = [["pytest", "0.0.1"]]
    file = conformance.VectorFile(tmp_path / "_needing_stem.json", document, None)
    ran = []
    original = conformance.observed_differences
    monkeypatch.setattr(conformance, "observed_differences", lambda module, item: ran.append(item["id"]) or original(module, item))
    conformance.FileCheck(file, (tree,)).check()
    assert ran == ["plain:one", "special:one"]
    ran.clear()
    monkeypatch.setattr(conformance, "installed", lambda name: name != NEEDED)
    conformance.FileCheck(file, (tree,)).check()
    assert ran == ["plain:one"]


def test_a_vector_that_needs_a_distribution_runs_with_its_modules_not_yet_imported_and_leaves_the_process_as_it_was(tmp_path):
    import tzdata

    held = {name: module for name, module in sys.modules.items() if name == "tzdata" or name.startswith("tzdata.")}
    before = set(conformance.IMPORTED_BY_NEEDS)
    document, _scripts, tree = needing_document(tmp_path)
    module = tree.load("_needing_stem")
    seen = []
    original = module.special

    def watching(value):
        seen.append("tzdata" in sys.modules)
        return original(value)

    module.special = watching
    outcome = conformance.run_vector(module, document["vectors"][1])
    assert seen == [False] and "value" in outcome
    assert "tzdata" in conformance.IMPORTED_BY_NEEDS
    assert sys.modules["tzdata"] is tzdata and {name: sys.modules[name] for name in held} == held
    assert not [name for name in sys.modules if (name == "tzdata" or name.startswith("tzdata.")) and name not in held]
    # A vector without needs runs with the modules the process has.
    seen.clear()
    conformance.run_vector(module, {**document["vectors"][1], "needs": []})
    assert seen == [True]
    assert before <= conformance.IMPORTED_BY_NEEDS


def test_the_modules_of_a_distribution_are_put_back_even_when_the_vector_raises():
    import tzdata

    with pytest.raises(RuntimeError, match="boom"), conformance.fresh_distributions((NEEDED,)):
        assert "tzdata" not in sys.modules
        import tzdata as inner

        assert inner is not tzdata
        raise RuntimeError("boom")
    assert sys.modules["tzdata"] is tzdata


def test_coverage_names_the_lines_only_the_vectors_with_needs_execute(tmp_path):
    document, _scripts, tree = needing_document(tmp_path)
    assert document["coverage"]["optional"] == [LINE_OF["    import tzdata"], LINE_OF['    return importlib.metadata.version("tzdata"), Path(tzdata.__file__).name, value']]
    fresh = lambda: tree.fresh("_needing_stem")  # noqa: E731
    assert basis.coverage_problems(document, NEEDING_STEM, fresh) == []


def test_without_a_distribution_the_lines_that_need_it_may_stay_unexecuted_and_nothing_else_may(tmp_path):
    document, _scripts, tree = needing_document(tmp_path)
    fresh = lambda: tree.fresh("_needing_stem")  # noqa: E731
    left_out = lambda item: not item.get("needs")  # noqa: E731
    assert basis.coverage_problems(document, NEEDING_STEM, fresh, left_out) == []
    # Whole header, with the optional lines counted as executed.
    record, problems = basis.coverage_record(document["vectors"], document["surface"]["excluded"], [], NEEDING_STEM, fresh, left_out,
                                             document["coverage"]["optional"])
    assert problems == [] and record == document["coverage"]
    # A line that no vector without needs runs and the header does not call optional is a line nothing executes.
    stale = copy.deepcopy(document)
    stale["coverage"]["optional"] = stale["coverage"]["optional"][:-1]
    problems = basis.coverage_problems(stale, NEEDING_STEM, fresh, left_out)
    assert len(problems) == 1 and "executed by no vector" in problems[0]
    # An optional line that the vectors without needs do execute is stale, too.
    wrong = copy.deepcopy(document)
    wrong["coverage"]["optional"] = sorted({*wrong["coverage"]["optional"], LINE_OF["    return value + 1"]})
    problems = basis.coverage_problems(wrong, NEEDING_STEM, fresh, left_out)
    assert any("that the vectors without needs execute" in item for item in problems)
    # Where every vector runs the header must be exactly what they execute.
    assert basis.coverage_problems(wrong, NEEDING_STEM, fresh) != []
    assert basis.coverage_problems(stale, NEEDING_STEM, fresh) != []


def test_a_vector_that_needs_a_distribution_is_left_out_of_the_guard_removal_where_it_is_absent(tmp_path, monkeypatch):
    cases = needing_cases()
    cases.refusal("reads", "no-such-file", args=[str(tmp_path / "missing.txt")], raises="builtins.FileNotFoundError",
                  message=f"[Errno 2] No such file or directory: {str(tmp_path / 'missing.txt')!r}", guard="Path(path).read_text(encoding=\"utf-8\")",
                  beyond="effectful: reads a file", needs=NEEDED)
    document, scripts, _tree = needing_document(tmp_path, cases)
    reached = []
    monkeypatch.setattr(basis, "_vector_removal_problems", lambda module, probe, index, item, *rest: reached.append(item["id"]) or [])
    assert basis.guard_removal_problems(document, scripts) == []
    assert reached == ["reads:no-such-file"]
    reached.clear()
    monkeypatch.setattr(conformance, "installed", lambda name: name != NEEDED)
    assert basis.guard_removal_problems(document, scripts) == []
    assert reached == []


REPLAY_CASES = ("plain", "special", "reads")


def replaying(tmp_path, monkeypatch, *, special_needs, reads_needs, outside):
    cases = cases_api.Cases("_needing_stem")
    cases.value("plain", "one", args=[1])
    cases.value("special", "one", args=[1], needs=NEEDED if special_needs else None)
    cases.value("reads", "outside", args=[str(outside)], needs=NEEDED if reads_needs else None)
    document, scripts, _tree = needing_document(tmp_path, cases)
    monkeypatch.setattr(capture, "HASH_SEEDS", ("1",))
    return capture.replay_modules(scripts, "_needing_stem", conformance.render_file(document))


def test_a_vector_that_needs_a_distribution_may_read_that_distribution_and_nothing_else(tmp_path, monkeypatch):
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    problems, core, everything = replaying(tmp_path, monkeypatch, special_needs=True, reads_needs=True, outside=outside)
    # The distribution is read without a word; its package is the one module the vector with needs brings in.
    reach = [item for item in problems if "reaches outside its arguments" in item]
    assert len(reach) == 1 and reach[0].startswith("reads:outside: its call reaches outside its arguments (open ")
    assert str(outside) in reach[0]
    # That vector declares a distribution its call never imports, which is refused as well.
    assert [item for item in problems if item not in reach] == [
        "reads:outside: declares needs='tzdata', but its call imported nothing from that distribution; a vector that does "
        "not use it is a vector without needs"]
    assert core == set() and everything == {NEEDED}


def test_a_vector_without_needs_that_reads_a_distribution_is_an_outside_read(tmp_path, monkeypatch):
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    problems, core, everything = replaying(tmp_path, monkeypatch, special_needs=False, reads_needs=False, outside=outside)
    found = {item.split(":", 2)[0] + ":" + item.split(":", 2)[1] for item in problems}
    assert found == {"special:one", "reads:outside"}
    assert core == {NEEDED} == everything


def test_the_replay_of_a_file_without_needs_reports_one_set_of_modules(tmp_path, monkeypatch):
    document, scripts, _tree = needing_document(tmp_path, needing_cases(with_needs=False))
    monkeypatch.setattr(capture, "HASH_SEEDS", ("1",))
    raw = conformance.render_file(document)
    problems, core, everything = capture.replay_modules(scripts, "_needing_stem", raw)
    assert core == everything and capture.replay_report(scripts, "_needing_stem", raw) == (problems, core)


def test_the_distributions_a_replay_finds_must_be_the_ones_the_cases_declare():
    entries = [["tzdata", "2026.3"], ["PyYAML", "6.0.3"]]
    assert capture.optional_problems(["tzdata"], [["PyYAML", "6.0.3"]], entries) == []
    assert capture.optional_problems([], [["PyYAML", "6.0.3"], ["tzdata", "2026.3"]], entries) == []
    wrong = capture.optional_problems(["tzdata"], [], entries)
    assert len(wrong) == 2 or len(wrong) == 1
    assert "declare needs=['tzdata']" in wrong[0] and "['PyYAML', 'tzdata']" in wrong[0]
    assert any("also" in item or "as well" in item for item in capture.optional_problems(["tzdata"], [["tzdata", "2026.3"]], entries))
    assert capture.optional_problems(["tzdata"], [["PyYAML", "6.0.3"]], [["PyYAML", "6.0.3"]]) == [
        "vectors declare needs=['tzdata'], and the distributions that only they import are []; declare exactly "
        "those on the vectors that import them"]


NEEDING_CASES_FILE = '''
CASES.value("special", "one", args=[1], needs="tzdata")
CASES.value("special", "negative", args=[-1], needs="tzdata")
'''
NEEDING_SCRATCH_STEM = '''

def special(value):
    import tzdata

    if value < 0:
        return "negative special"
    return tzdata.IANA_VERSION, value
'''


class NeedingScratch:
    """A scratch repository whose stem has a function that imports ``tzdata``, and vectors that need it."""

    def __init__(self, scratch: Scratch) -> None:
        self.scratch = scratch
        shutil.copy(conformance.REPO_ROOT / "pyproject.toml", scratch.root / "pyproject.toml")
        with open(scratch.scripts / f"{STEM}.py", "a", encoding="utf-8") as handle:
            handle.write(NEEDING_SCRATCH_STEM)
        with open(scratch.cases, "a", encoding="utf-8") as handle:
            handle.write(NEEDING_CASES_FILE)
        scratch.git("add", "--all")
        self.basis = scratch.commit("a function that needs tzdata")
        scratch.publish()

    def land(self) -> bytes:
        raw = self.scratch.build(self.basis)
        self.scratch.file.write_bytes(raw)
        self.scratch.commit("add vectors")
        self.scratch.publish()
        return raw

    def draft(self) -> bytes:
        """The vector file committed on the branch but not yet on the default branch, so that nothing freezes its lines."""
        raw = self.scratch.build(self.basis)
        self.scratch.file.write_bytes(raw)
        self.scratch.commit("add vectors")
        return raw


@pytest.fixture
def needing(scratch) -> NeedingScratch:
    return NeedingScratch(scratch)


@needs_git
def test_a_capture_records_the_distribution_only_the_vectors_with_needs_import(needing):
    raw = needing.land()
    document = conformance.parse_document(raw, name=NAME)
    assert document["capture"]["dependencies"] == []
    assert document["capture"]["optional"] == [conformance.dependency_entry(NEEDED)]
    assert [item.get("needs") for item in document["vectors"] if item["target"] == "special"] == [[NEEDED], [NEEDED]]
    assert document["coverage"]["optional"]
    assert needing.scratch.verify() == []


@needs_git
def test_a_capture_refuses_a_distribution_the_vectors_with_needs_do_not_use(needing):
    needing.scratch.edit_cases('CASES.value("special", "one", args=[1], needs="tzdata")', 'CASES.value("special", "one", args=[1], needs="PyYAML")')
    with pytest.raises(capture.CaptureRefused) as error:
        needing.scratch.build(needing.basis)
    assert "declare needs=['PyYAML', 'tzdata']" in str(error.value) and "that only they import are ['tzdata']" in str(error.value)


@needs_git
def test_a_capture_refuses_vectors_that_need_a_distribution_this_interpreter_lacks(needing, monkeypatch):
    monkeypatch.setattr(conformance, "installed", lambda name: name != NEEDED)
    with pytest.raises(capture.CaptureRefused, match=f"cases of {STEM} need {NEEDED}, which is not installed in this interpreter"):
        needing.scratch.build(needing.basis)


def absent(monkeypatch):
    monkeypatch.setattr(conformance, "installed", lambda name: name != NEEDED)


@needs_git
def test_verifying_where_a_distribution_is_absent_fails_by_default_and_says_what_was_not_checked(needing, monkeypatch):
    needing.land()
    absent(monkeypatch)
    problems = capture.verify(STEM, "origin/main", needing.scratch.checkout)
    assert len(problems) == 1
    assert problems[0].startswith("2 of ") and f"need {NEEDED}, which is not installed in this interpreter" in problems[0]
    assert "were not run" in problems[0] and "coverage.optional (" in problems[0] and "was not checked" in problems[0]
    assert "--allow-missing-optional" in problems[0]
    # What can be run is still verified, whatever the mode: a vector that differs is found without the distribution.
    needing.scratch.edit_file(lambda document: vector(document, "double:two")["args"].__setitem__(0, 3))
    assert any("double:two" in item for item in capture.verify(STEM, "origin/main", needing.scratch.checkout))
    assert any("double:two" in item for item in capture.verify(STEM, "origin/main", needing.scratch.checkout,
                                                               allow_missing_optional=True, notes=[]))


@needs_git
def test_the_opt_out_runs_what_it_can_and_reports_the_same_text_as_a_note(needing, monkeypatch):
    needing.land()
    assert capture.verify(STEM, "origin/main", needing.scratch.checkout) == []  # nothing is left out where it is installed
    absent(monkeypatch)
    notes = []
    assert capture.verify(STEM, "origin/main", needing.scratch.checkout, allow_missing_optional=True, notes=notes) == []
    strict = capture.verify(STEM, "origin/main", needing.scratch.checkout)
    assert len(strict) == 1 and "--allow-missing-optional" in strict[0]
    # The note is the same text without the advice to pass the flag it was given with.
    assert notes == [strict[0].replace(", or pass --allow-missing-optional to accept a partial result", "")]
    assert "--allow-missing-optional" not in notes[0]


@needs_git
def test_a_changed_vector_that_needs_the_missing_distribution_is_not_verified_and_the_file_does_not_pass(needing, monkeypatch):
    needing.draft()
    needing.scratch.edit_file(lambda document: vector(document, "special:one")["expect"].__setitem__("value", "9.9.9"))
    assert any("special:one" in item for item in needing.scratch.verify())  # where it can run, the change is found
    # The replay processes would run it again where the distribution is installed; here it is as if they could not.
    absent(monkeypatch)
    monkeypatch.setattr(capture, "replay_modules", lambda scripts, stem, raw: ([], set(), set()))
    notes = []
    assert capture.verify(STEM, "origin/main", needing.scratch.checkout, allow_missing_optional=True, notes=notes) == []
    assert len(notes) == 1 and NEEDED in notes[0]
    strict = capture.verify(STEM, "origin/main", needing.scratch.checkout)
    assert len(strict) == 1 and NEEDED in strict[0] and "were not run" in strict[0]


@needs_git
def test_a_line_the_other_vectors_execute_cannot_be_claimed_as_optional_and_the_rest_is_reported_as_unchecked(needing, monkeypatch):
    needing.draft()
    lines = (needing.scratch.scripts / f"{STEM}.py").read_text(encoding="utf-8").splitlines()
    plain = next(number for number, text in enumerate(lines, 1) if text == "    return value * 2")

    def move(value):
        value["coverage"]["optional"] = sorted({*value["coverage"]["optional"], plain})

    needing.scratch.edit_file(move)
    assert needing.scratch.verify() != []
    absent(monkeypatch)
    # Found without the distribution: the vectors that run execute that line.
    notes = []
    found = capture.verify(STEM, "origin/main", needing.scratch.checkout, allow_missing_optional=True, notes=notes)
    assert any("that the vectors without needs execute" in item for item in found)
    # And what the header says about the lines only the vectors that cannot run execute is taken on trust, as the text says.
    assert len(notes) == 1 and "coverage.optional (" in notes[0] and "was not checked" in notes[0]


@needs_git
def test_guard_checks_where_a_distribution_is_absent_fail_by_default_and_are_partial_with_the_opt_out(needing, monkeypatch):
    with open(needing.scratch.cases, "a", encoding="utf-8") as handle:
        handle.write('CASES.refusal("special", "none", args=[None], raises="builtins.TypeError", '
                     'message="\'<\' not supported between instances of \'NoneType\' and \'int\'", '
                     'guard=("value < 0", 3), needs="tzdata")\n')
    needing.scratch.git("add", "--all")
    needing.basis = needing.scratch.commit("a refusal that needs tzdata")
    needing.scratch.publish()
    needing.land()
    absent(monkeypatch)
    problems = capture.check_guards(STEM, needing.scratch.checkout)
    guarded = sum(bool(item["guards"]) for item in json.loads(needing.scratch.file.read_bytes())["vectors"])
    assert len(problems) == 1 and f"1 of the {guarded} refusal vectors with a guard need {NEEDED}" in problems[0]
    assert "guards were not removed and not checked" in problems[0] and "--allow-missing-optional" in problems[0]
    assert "coverage.optional" not in problems[0]  # the guard check never looks at it
    notes = []
    assert capture.check_guards(STEM, needing.scratch.checkout, notes, allow_missing_optional=True) == []
    assert len(notes) == 1 and "guards were not removed" in notes[0] and "--allow-missing-optional" not in notes[0]


def test_the_command_says_partly_verified_for_a_partial_result_and_fails_for_a_missing_distribution(monkeypatch, capsys):
    monkeypatch.setattr(capture, "all_stems", lambda ref, checkout=None: ["_one"])
    seen = []

    def fake(stem, ref, checkout=None, *, allow_missing_optional=False, notes=None):
        seen.append(allow_missing_optional)
        if allow_missing_optional:
            notes.append("2 of 9 vectors need x")
            return []
        return ["2 of 9 vectors need x"]

    monkeypatch.setattr(capture, "verify", fake)
    assert capture.main(["--all", "--verify-against", "origin/main", "--allow-missing-optional"]) == 0
    out = capsys.readouterr()
    assert out.out == "_one: partly verified against origin/main\n" and "note: _one: 2 of 9 vectors need x" in out.err
    assert capture.main(["--all", "--verify-against", "origin/main"]) == 1
    out = capsys.readouterr()
    assert out.out == "_one: 1 problems\n" and "problem: _one: 2 of 9 vectors need x" in out.err
    assert seen == [True, False]
    monkeypatch.setattr(capture, "verify", lambda *args, **kwargs: [])
    assert capture.main(["--all", "--verify-against", "origin/main"]) == 0
    assert capsys.readouterr().out == "_one: verified against origin/main\n"


@needs_git
def test_verifying_a_file_with_needs_compares_the_optional_dependencies_where_it_can_run_everything(needing):
    needing.land()
    needing.scratch.edit_file(lambda document: document["capture"]["optional"].__setitem__(0, [NEEDED, "0.0.1"]))
    problems = needing.scratch.verify()
    assert any("optional dependencies" in item and "0.0.1" in item for item in problems)


@needs_git
def test_the_coverage_check_of_a_file_with_needs_runs_where_the_distribution_is_absent(needing, monkeypatch):
    raw = needing.land()
    document = conformance.parse_document(raw, name=NAME)
    tree = conformance.ScriptTree("scratch", needing.scratch.scripts)
    check = conformance.BasisCheck(tree, conformance.VectorFile(needing.scratch.file, document, None))
    assert check.check() is None
    monkeypatch.setattr(conformance, "installed", lambda name: name != NEEDED)
    assert check.check() is None
    document["coverage"]["optional"] = document["coverage"]["optional"][:-1]
    document["coverage"]["executed"] -= 1
    with pytest.raises(AssertionError, match="executed by no vector"):
        conformance.BasisCheck(tree, conformance.VectorFile(needing.scratch.file, document, None)).check()


def test_the_replay_lets_a_vector_that_needs_a_distribution_list_the_directories_of_sys_path_and_nothing_more(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    tripwire = capture.Tripwire(scripts)
    tripwire.vector, tripwire.needs = "v", (NEEDED,)
    roots, listed = tripwire.distribution(NEEDED)
    assert any(root.endswith(("tzdata/", "tzdata" + os.sep)) for root in roots)
    assert any(root.endswith(".dist-info" + os.sep) for root in roots)
    assert all(item.endswith(os.sep) for item in (*roots, *listed))
    assert os.path.join(os.path.realpath(os.path.dirname(os.path.dirname(__import__("tzdata").__file__))), "") in listed or listed
    assert tripwire.distribution("evidence-wiki-no-such-distribution")[0] == ()


def test_a_vector_that_declares_a_distribution_it_never_imports_is_refused_at_capture(tmp_path, monkeypatch):
    cases = cases_api.Cases("_needing_stem")
    cases.exclude("reads", "effectful: reads the file it is given, which the vectors of the replay tests do")
    cases.value("plain", "one", args=[1], needs=NEEDED)
    cases.value("special", "one", args=[1], needs=NEEDED)
    document, scripts, _tree = needing_document(tmp_path, cases)
    monkeypatch.setattr(capture, "HASH_SEEDS", ("1", "2"))
    problems, _core, everything = capture.replay_modules(scripts, "_needing_stem", conformance.render_file(document))
    assert problems == ["plain:one: declares needs='tzdata', but its call imported nothing from that distribution; a vector "
                        "that does not use it is a vector without needs"]
    assert everything == {NEEDED}


def test_the_imports_a_vector_with_needs_makes_are_told_per_vector(tmp_path):
    document, _scripts, tree = needing_document(tmp_path)
    module = tree.fresh("_needing_stem")
    conformance.IMPORTED_BY_VECTOR.clear()
    conformance.run_vector(module, document["vectors"][1])
    assert conformance.unused_needs(document["vectors"][1]) == []
    conformance.run_vector(module, {**document["vectors"][0], "needs": [NEEDED]})
    assert conformance.unused_needs({**document["vectors"][0], "needs": [NEEDED]}) == [NEEDED]


def tripwire_for(tmp_path):
    """A tripwire that has been told which directories hold a distribution and which are on ``sys.path``."""
    scripts, package, listed = tmp_path / "scripts", tmp_path / "site" / "dist", tmp_path / "site"
    for directory in (scripts, package):
        directory.mkdir(parents=True)
    tripwire = capture.Tripwire(scripts)
    tripwire._distributions[NEEDED] = ((os.path.join(package, ""),), (os.path.join(listed, ""),))
    return tripwire, os.path.join(package, "m.py"), os.path.join(listed, "")


def test_inside_a_distribution_a_vector_that_needs_it_may_only_read(tmp_path):
    tripwire, inside, listed = tripwire_for(tmp_path)
    path = lambda text: os.path.join(os.path.abspath(text), "")  # noqa: E731
    reading = ("open", "r", os.O_RDONLY)
    assert tripwire.permits(NEEDED, "open", path(inside), reading)
    assert tripwire.permits(NEEDED, "open", path(inside), ("x", "rb", None))
    assert tripwire.permits(NEEDED, "open", path(inside), ("x", None, os.O_RDONLY))
    for what in ("os.stat", "os.lstat", "os.listdir", "os.scandir", "os.walk", "os.access", "os.readlink"):
        assert tripwire.permits(NEEDED, what, path(inside)), what
    # Writing in any form is not reading.
    for detail in (("x", "w", None), ("x", "a", None), ("x", "r+", None), ("x", "x", None), ("x", "wb", os.O_WRONLY),
                   ("x", None, os.O_WRONLY), ("x", None, os.O_RDWR), ("x", None, os.O_RDONLY | os.O_CREAT),
                   ("x", None, os.O_RDONLY | os.O_TRUNC), ("x", None, os.O_RDONLY | os.O_APPEND)):
        assert not tripwire.permits(NEEDED, "open", path(inside), detail), detail
    for what in ("os.remove", "os.mkdir", "os.rename", "os.rmdir", "os.chmod", "shutil.rmtree", "os.truncate", "os.symlink"):
        assert not tripwire.permits(NEEDED, what, path(inside)), what
    # Elsewhere: nothing, except looking at and listing the directories of sys.path.
    outside = os.path.join(tmp_path, "other.txt")
    assert not tripwire.permits(NEEDED, "open", path(outside), reading)
    assert not tripwire.permits(NEEDED, "os.listdir", path(outside))
    assert tripwire.permits(NEEDED, "os.listdir", listed) and tripwire.permits(NEEDED, "os.stat", listed)
    assert tripwire.permits(NEEDED, "open", listed, reading)  # a zip file entry of sys.path that is not there
    assert not tripwire.permits(NEEDED, "os.remove", listed) and not tripwire.permits(NEEDED, "open", listed, ("x", "w", None))


def test_a_record_entry_that_leaves_the_distribution_is_no_part_of_it(tmp_path, monkeypatch):
    from types import SimpleNamespace

    base = tmp_path / "site"
    (base / "pkg").mkdir(parents=True)
    entries = [SimpleNamespace(parts=parts) for parts in (
        ("pkg", "__init__.py"), ("pkg-1.dist-info", "RECORD"), ("..", "evil", "x.py"), ("pkg", "..", "..", "evil2"),
        ("/", "etc", "passwd"), ("/etc", "hosts"), ())]
    fake = SimpleNamespace(files=entries, locate_file=lambda top: os.path.join(base, top))
    monkeypatch.setattr(importlib.metadata, "distribution", lambda name: fake)
    tripwire = capture.Tripwire(tmp_path)
    roots, _listed = tripwire.distribution("fake-distribution")
    assert {os.path.realpath(root) for root in roots} == {os.path.realpath(base / "pkg"), os.path.realpath(base / "pkg-1.dist-info")}
    assert not any(root.rstrip(os.sep) in ("", "/", "/etc") for root in roots)
    assert not tripwire.permits("fake-distribution", "open", os.path.join(os.path.abspath("/etc/hosts"), ""), ("x", "r", None))


def test_the_audit_detail_of_an_open_is_read_whatever_its_length():
    for detail in ((), ("p",), ("p", "r"), ("p", "w"), ("p", None, os.O_WRONLY), ("p", "r", os.O_RDONLY, "extra"), ("p", 5, "x")):
        assert capture.Tripwire.writes(detail) in (True, False), detail
    assert [capture.Tripwire.writes(detail) for detail in ((), ("p",), ("p", "r"), ("p", "w"), ("p", None, os.O_WRONLY))] == [
        False, False, False, True, True]


WRITING_STEM = '''import os


def package():
    import iniconfig

    return os.path.dirname(iniconfig.__file__)


def reads():
    with open(os.path.join(package(), "__init__.py"), "rb") as handle:
        handle.read(1)
    return sorted(os.listdir(package()))[:1], os.stat(package()).st_mode > 0


def write_mode_open():
    try:
        open(os.path.join(package(), "no-such-directory", "x"), "w")
    except OSError as error:
        return type(error).__name__


def os_open_for_writing():
    try:
        os.open(os.path.join(package(), "no-such-directory", "x"), os.O_WRONLY | os.O_CREAT)
    except OSError as error:
        return type(error).__name__


def remove():
    try:
        os.remove(os.path.join(package(), "no-such-file"))
    except OSError as error:
        return type(error).__name__


def make_directory():
    try:
        os.mkdir(os.path.join(package(), "no-such-directory", "x"))
    except OSError as error:
        return type(error).__name__
'''
READ = "iniconfig"
WRITERS = ("write_mode_open", "os_open_for_writing", "remove", "make_directory")


def writing_replay(tmp_path, monkeypatch, *, needs):
    """Replay vectors that read a real distribution (``iniconfig``, which every environment that runs pytest has) and try to write inside it, with paths that cannot exist."""
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "_writing_stem.py").write_text(WRITING_STEM, encoding="utf-8")
    cases = cases_api.Cases("_writing_stem")
    cases.exclude("package", "effectful: finds the directory of an installed distribution")
    for name in ("reads", *WRITERS):
        cases.value(name, "attempt", needs=READ if needs else None)
    tree = conformance.ScriptTree("writing", scripts)
    document = document_for(cases, lambda: tree.fresh("_writing_stem"), WRITING_STEM)
    document["capture"]["source"] = "scripts/_writing_stem.py"
    if needs:
        document["capture"]["optional"] = [conformance.dependency_entry(READ)]
    monkeypatch.setattr(capture, "HASH_SEEDS", ("1",))
    problems, *_ = capture.replay_modules(scripts, "_writing_stem", conformance.render_file(document))
    return problems


def test_a_vector_that_needs_a_distribution_cannot_write_inside_it(tmp_path, monkeypatch):
    # Every path below is under the installed iniconfig and cannot exist, so a refused attempt and an allowed one both fail
    # with an OSError: only the tripwire tells them apart.
    problems = writing_replay(tmp_path, monkeypatch, needs=True)
    refused = {item.split(":")[0]: item.split("(", 1)[1].split(" '")[0] for item in problems}
    assert refused == {"write_mode_open": "open", "os_open_for_writing": "open", "remove": "os.remove", "make_directory": "os.mkdir"}
    # The same vectors read the distribution without a word.
    assert not any(item.startswith("reads:") for item in problems)


def test_without_needs_the_same_vectors_are_outside_reads_as_before(tmp_path, monkeypatch):
    problems = writing_replay(tmp_path, monkeypatch, needs=False)
    assert {item.split(":")[0] for item in problems} == {"reads", *WRITERS}


def test_a_scripts_directory_and_tzdata_are_open_for_reading_only(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    tripwire = capture.Tripwire(scripts)
    inside = os.path.join(scripts, "x.py")
    zone = os.path.join(tripwire.allowed[-1], "Europe", "x")
    assert tripwire.allowed
    tripwire.vector = "v"
    for path in (inside, zone):
        for what, detail in (("open", ("p", "w", None)), ("open", ("p", None, os.O_WRONLY)), ("os.remove", ()), ("os.mkdir", ()),
                             ("os.rename", ()), ("os.rmdir", ())):
            assert not tripwire.reading(what, detail), (path, what)
        for what, detail in (("open", ("p", "rb", os.O_RDONLY)), ("os.stat", ()), ("os.listdir", ()), ("os.scandir", ())):
            assert tripwire.reading(what, detail), (path, what)
