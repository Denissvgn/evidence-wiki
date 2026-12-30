"""Pointer resolution and scalar rendering live in a core stem, and every old name still reaches them.

``_core_structured`` holds the RFC 6901 pointer walk, the pointer-failure kinds, the scalar helpers
and the equality check that ``_structured_view`` defined, and the verdict on one anchor. The old stem
keeps each name, bound to the core object, and keeps what reads files: the sidecar reader and the
resolution that loads a view before it asks for the verdict.
"""

from __future__ import annotations

import itertools
import json
from decimal import Decimal, localcontext
from pathlib import Path

import pytest

from tests._script_loader import load_isolated_module_uncached

REPO_ROOT = Path(__file__).resolve().parents[1]
TREES = ("workspace-template/scripts", "examples/urban-heat-resilience-workspace/scripts")
MOVED_NAMES = (
    "RESULT_ANCHOR_POINTER_NOT_FOUND",
    "RESULT_ANCHOR_TARGET_NOT_SCALAR",
    "RESULT_ANCHOR_VALUE_MISMATCH",
    "POINTER_FAILURE_INVALID_POINTER",
    "POINTER_FAILURE_INVALID_ESCAPE",
    "POINTER_FAILURE_MISSING_MEMBER",
    "POINTER_FAILURE_INVALID_INDEX",
    "POINTER_FAILURE_INDEX_OUT_OF_RANGE",
    "POINTER_FAILURE_NON_CONTAINER",
    "PointerFailureKind",
    "PointerResolution",
    "_json_type_name",
    "normalize_pointer",
    "unescape_token",
    "is_array_index_token",
    "resolve_pointer",
    "is_scalar",
    "canonical_scalar",
    "parse_decimal",
    "expected_matches",
)
ENGINE_NAMES = ("SidecarLoad", "AnchorResolution", "sidecar_path", "load_sidecar", "resolve_anchor")
_LOADS = itertools.count()
each_tree = pytest.mark.parametrize("tree", TREES)


def fresh(tree: str, stem: str):
    return load_isolated_module_uncached(f"core_structured_split_{stem}_{next(_LOADS)}", REPO_ROOT / tree / f"{stem}.py")


@each_tree
def test_every_moved_name_is_the_core_object(tree):
    stem = fresh(tree, "_structured_view")
    core = stem._core_structured
    for name in MOVED_NAMES:
        assert getattr(stem, name) is getattr(core, name), name
    assert stem.resolve_pointer.__module__ == "_core_structured"
    assert stem.PointerResolution.__module__ == "_core_structured"


@each_tree
def test_the_readers_stay_in_the_engine_stem(tree):
    stem = fresh(tree, "_structured_view")
    for name in ENGINE_NAMES:
        assert getattr(stem, name).__module__ == stem.__name__, name
        assert not hasattr(stem._core_structured, name), name


@each_tree
def test_pointer_failures_carry_the_core_kinds_and_the_stem_result(tree):
    stem = fresh(tree, "_structured_view")
    missing = stem.resolve_pointer({"a": 1}, "b")
    assert type(missing) is stem.PointerResolution
    assert (missing.ok, missing.result, missing.failure_kind) == (
        False,
        stem.RESULT_ANCHOR_POINTER_NOT_FOUND,
        stem.POINTER_FAILURE_MISSING_MEMBER,
    )
    assert stem.ANCHOR_RESULTS[2] == missing.result


@each_tree
def test_anchor_resolution_asks_the_core_for_the_verdict(tree, tmp_path, monkeypatch):
    stem = fresh(tree, "_structured_view")
    core = stem._core_structured
    calls = []
    verdict = core.verify_anchor

    def spy(document, pointer, expected):
        calls.append((pointer, expected))
        return verdict(document, pointer, expected)

    monkeypatch.setattr(core, "verify_anchor", spy)
    loaded = stem.SidecarLoad(True, document={"a": {"b": "x"}})
    resolved = stem.resolve_anchor({}, tmp_path / "missing.json", "a/b", "x", loaded=loaded)
    assert calls == [("a/b", "x")]
    assert resolved.ok and resolved.result is None and resolved.resolved == "x" and resolved.pointer == "/a/b"
    mismatch = stem.resolve_anchor({}, tmp_path / "missing.json", "a/b", "y", loaded=loaded)
    assert (mismatch.ok, mismatch.result, mismatch.resolved) == (False, stem.RESULT_ANCHOR_VALUE_MISMATCH, "x")
    assert calls[-1] == ("a/b", "y")


@each_tree
def test_a_view_that_did_not_load_is_reported_without_the_core_verdict(tree, tmp_path, monkeypatch):
    stem = fresh(tree, "_structured_view")
    monkeypatch.setattr(stem._core_structured, "verify_anchor", lambda *args: pytest.fail("no document to judge"))
    failed = stem.SidecarLoad(False, stem.RESULT_STRUCTURED_VIEW_MISSING, "no view")
    resolved = stem.resolve_anchor({}, tmp_path / "missing.json", "a/b", "x", loaded=failed)
    assert (resolved.ok, resolved.result, resolved.detail, resolved.pointer) == (
        False,
        stem.RESULT_STRUCTURED_VIEW_MISSING,
        "no view",
        "/a/b",
    )


@each_tree
def test_equality_is_the_core_function(tree):
    stem = fresh(tree, "_structured_view")
    core = stem._core_structured
    assert stem.expected_matches is core.expected_matches
    assert stem.expected_matches.__module__ == "_core_structured"
    assert core._normalize_text.__globals__["_core_quotes"].normalize_quote_text("A\u2019s  B") == "a's b"
    assert stem.expected_matches("It\u2019s  Fine", "it's fine")
    assert stem.expected_matches("exten-\nded", "exten-ded") and not stem.expected_matches("exten-\nded", "extended")
    assert stem.expected_matches(True, "TRUE") and not stem.expected_matches(True, 1)
    assert stem.expected_matches(23.99, "23.990") and not stem.expected_matches(23.99, "23.99 EUR")


@each_tree
def test_a_decimal_is_a_number_like_any_other(tree):
    core = fresh(tree, "_core_structured")
    document = json.loads('{"price": 23.990, "big": 1E+2, "list": [0.1]}', parse_float=Decimal)
    for pointer, expected, matches in (
        ("price", "23.99", True), ("price", 23.99, True), ("price", Decimal("23.9900"), True), ("price", "24", False), ("price", "23.99 EUR", False), ("price", True, False),
        ("big", "100", True), ("big", 100, True), ("list/0", "0.1", True), ("list/0", 0.1, True), ("list", "0.1", False),
    ):  # fmt: skip
        verdict = core.verify_anchor(document, pointer, expected)
        assert (verdict["result"] == core.RESULT_VERIFIED) is matches, (pointer, expected)
    for value in (23.99, "23.99", 5, None, True):
        assert core.expected_matches(value, Decimal("23.99")) is (value in (23.99, "23.99")), value
    for text in ("NaN", "sNaN", "Infinity"):
        assert not core.expected_matches(Decimal(text), text) and not core.expected_matches(Decimal(text), Decimal(text))
    with localcontext() as context:
        context.capitals = 0
        assert core.canonical_scalar(Decimal("1E+2")) == "1E+2"
    assert core.is_scalar(Decimal(1)) and not core.is_scalar([Decimal(1)])


@each_tree
def test_the_structured_view_loads_no_sibling_for_text_folding(tree):
    stem = fresh(tree, "_structured_view")
    assert not hasattr(stem, "_sibling_module")
    assert not hasattr(stem, "_SIBLING_CACHE")
    assert stem._core_structured._core_quotes.normalize_quote_text("a\u2014b") == "a-b"
