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
import datetime
import decimal
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import typing
from collections import namedtuple
from enum import IntEnum
from pathlib import Path, PurePosixPath, PureWindowsPath
from types import ModuleType

import pytest

from tests import _conformance as conformance
from tests import _conformance_basis as basis
from tests import _conformance_capture as capture
from tests import _conformance_cases as cases_api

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
    (b'"expect": {"value": 3}', b'"expect": {"value": ' + b"[" * 3000 + b"]" * 3000 + b"}",
     "not a readable vector file"),
    (b'"format_version": 6,', b'"format_version":  6,', "layout the capture tool writes"),
    (b'"ledger": [\n],', b'"ledger": [],', "layout the capture tool writes"),
    (b'"format_version": 6,', b'"format_version":\t6,', "byte 0x09"),
    (b'"stem": "_sample_stem"', '"stem": "_sample_stém"'.encode(), "byte 0xc3"),
], ids=["duplicate-key", "unknown-tag", "float", "nan", "long-int", "deep", "layout", "ledger-on-one-line", "tab",
        "non-ascii"])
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
        "'type(value) is not int'): another check refuses this input the same way")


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
    message, first, second = "'list' object has no attribute 'get'", 'handoff = project.get("handoff")', \
        'signature = project.get("signature")'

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
        f"verify:not-a-mapping: still refused identically with its guard(s) removed (line 2 '{first}'): another "
        "check refuses this input the same way. Choose an input that only the guard refuses, or find that check "
        "and declare it as a backstop="]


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
    assert removal(listed) == ["explain:unknown: guard at line 59 '{\"a\": 1}[key]' raises instead of taking a "
                               "value; such a guard is declared alone. Beside other guards or backstops, name the "
                               "statement it is in"]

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
        "True: another check refuses this input the same way. Choose an input that only the guard refuses, or name "
        "the statements involved"]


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
        "record:number: its guard is not removed, because the refusal passes through a function that goes on to "
        "code declared effectful (line 21) and removing the guard would run it. Say so on the vector with "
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


def test_tracing_restores_the_previous_trace_function():
    def marker(frame, event, argument):
        return None

    previous = sys.gettrace()
    sys.settrace(marker)
    try:
        basis.executed(sample_module(), sample_document()["vectors"])
        assert sys.gettrace() is marker
    finally:
        sys.settrace(previous)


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
        "unreached 'class _Pins': an 'excluded:' reason names the excluded callers, and none of ['read_tree', "
        "'save'] is named")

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
    assert basis.loaded_distributions(loaded, tmp_path / "pyproject.toml") == (
        [["PyYAML", "6.0.2"], ["dotted_name", "1.0"], ["sample-project", "1.0"]], ["requests"])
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


def test_a_non_dataclass_receiver_gives_a_clean_error():
    with pytest.raises(conformance.VectorFormatError, match="not a dataclass"):
        run("Plain.run", receiver={"args": [], "kwargs": []}, kind="method")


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


OWNER_STEM = "def helper(value):\n    return value\n\n\nclass Tool:\n    def use(self):\n        return 1\n"
USER_STEM = '''import runpy
from pathlib import Path

_owner = runpy.run_path(str(Path(__file__).with_name("_owner_stem.py")))
helper = _owner["helper"]
Tool = _owner["Tool"]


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
    assert conformance.defining_stem(module.own, module) == "_user_stem"
    assert conformance.defining_stem(len, module) is None

    def problems(**excluded):
        cases = cases_api.Cases("_user_stem")
        for name, reason in {"helper": "defined-in: _owner_stem", "Tool": "defined-in: _owner_stem",
                             "alias": "covered-through: own is the same function", **excluded}.items():
            cases.exclude(name, reason)
        cases.value("own", "one", args=[1])
        document = document_for(cases, module, USER_STEM)
        return conformance.surface_problems(document, USER_STEM, module)

    assert problems() == []
    assert problems(helper="defined-in: _other_stem its second home") == [
        "excluded helper: 'defined-in: _other_stem' is for a function or class that the sibling script "
        "_other_stem.py defines and this stem only passes on; this one is defined in _owner_stem.py"]
    assert problems(alias="defined-in: _user_stem")[0].startswith("excluded alias: 'defined-in: _user_stem' is for")
    with pytest.raises(conformance.VectorFormatError, match="followed by the stem that defines the name"):
        cases_api.Cases("_user_stem").exclude("helper", "defined-in: Somewhere else")


def test_the_exclusion_categories_say_why_a_name_has_no_vectors():
    assert conformance.EXCLUSION_CATEGORIES == ("exception-class", "unencodable", "stateful", "effectful",
                                                "covered-through", "defined-in")
    assert conformance.UNREACHED_CATEGORIES == ("unreachable", "unencodable", "stateful", "effectful", "excluded")
    readme = (conformance.VECTOR_DIR / "README.md").read_text(encoding="utf-8")
    for category in {*conformance.EXCLUSION_CATEGORIES, *conformance.UNREACHED_CATEGORIES}:
        assert f"| `{category}" in readme, f"the README's category tables do not define {category}"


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
    assert [name for name, _ in used] == ["PyYAML"] and undeclared == []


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
    assert [item.stem for item in suite.files] == [SHIPPED_STEM]
    for name in conformance.TESTS:
        (mark,) = namespace[name].pytestmark
        assert mark.name == "parametrize" and mark.args[1], name
    document = suite.files[0].document
    assert len(namespace["test_vector"].pytestmark[0].args[1]) == len(document["vectors"]) * len(conformance.TARGETS)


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
    'conformance.define_tests(__file__, globals())\ndel test_vector\n',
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
