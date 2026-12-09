"""Pointer resolution and scalar rendering live in a core stem, and every old name still reaches them.

``_core_structured`` holds the RFC 6901 pointer walk, the pointer-failure kinds and the scalar
helpers that ``_structured_view`` defined. The old stem keeps each name, bound to the core object, and
keeps what reads files or reaches another script: the sidecar reader, anchor resolution and the
equality check that folds text through ``verify_quotes``.
"""

from __future__ import annotations

import itertools
from pathlib import Path

import pytest

from tests._script_loader import load_isolated_module_uncached

REPO_ROOT = Path(__file__).resolve().parents[1]
TREES = ("workspace-template/scripts", "examples/urban-heat-resilience-workspace/scripts")
MOVED_NAMES = (
    "RESULT_ANCHOR_POINTER_NOT_FOUND",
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
)
ENGINE_NAMES = ("SidecarLoad", "AnchorResolution", "sidecar_path", "load_sidecar", "resolve_anchor", "expected_matches")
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
def test_the_readers_and_the_text_comparison_stay_in_the_engine_stem(tree):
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
def test_anchor_resolution_goes_through_the_core_walk(tree, tmp_path):
    stem = fresh(tree, "_structured_view")
    calls = []
    walk = stem.resolve_anchor.__globals__["resolve_pointer"]

    def spy(obj, pointer):
        calls.append(pointer)
        return walk(obj, pointer)

    stem.resolve_anchor.__globals__["resolve_pointer"] = spy
    resolved = stem.resolve_anchor({}, tmp_path / "missing.json", "a/b", "x", loaded=stem.SidecarLoad(True, document={"a": {"b": "x"}}))
    assert calls == ["a/b"]
    assert resolved.ok and resolved.resolved == "x"


@each_tree
def test_equality_uses_the_core_scalar_rules(tree):
    stem = fresh(tree, "_structured_view")
    assert stem.expected_matches.__globals__["canonical_scalar"] is stem._core_structured.canonical_scalar
    assert stem.expected_matches.__globals__["parse_decimal"] is stem._core_structured.parse_decimal
    assert stem.expected_matches(True, "TRUE") and not stem.expected_matches(True, 1)
    assert stem.expected_matches(23.99, "23.990") and not stem.expected_matches(23.99, "23.99 EUR")
