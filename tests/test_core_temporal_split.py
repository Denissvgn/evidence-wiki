"""The temporal checks that need no host state live in a core stem, and every old name still reaches them.

``_core_temporal`` holds the source clock, availability receipt binding, request shape and cutoff checks of
``_temporal_contract``, which read only values a caller hands in. Authenticating a receipt against the host
trust policy stays in the old stem, which binds each moved name to the core object.
"""

from __future__ import annotations

import ast
import itertools
from pathlib import Path

import pytest

from tests._script_loader import load_isolated_module_uncached

REPO_ROOT = Path(__file__).resolve().parents[1]
TREES = ("workspace-template/scripts", "examples/urban-heat-resilience-workspace/scripts")
MOVED = (
    "SOURCE_SCHEMA",
    "AVAILABILITY_SCHEMA",
    "REQUEST_SCHEMA",
    "MODES",
    "BOUNDS",
    "claim",
    "interval",
    "source_times",
    "availability_receipt",
    "request_document",
    "qualify_time",
)
_LOADS = itertools.count()
each_tree = pytest.mark.parametrize("tree", TREES)


def fresh(tree: str, stem: str):
    return load_isolated_module_uncached(f"core_temporal_split_{stem}_{next(_LOADS)}", REPO_ROOT / tree / f"{stem}.py")


def top_level(tree: str, stem: str) -> ast.Module:
    return ast.parse((REPO_ROOT / tree / f"{stem}.py").read_text(encoding="utf-8"))


@each_tree
def test_a_claimed_time_outside_the_supported_years_in_utc_is_refused(tree):
    core = fresh(tree, "_core_temporal")
    late = {"value": "9999-12-31T23:59:59-01:00", "basis": "source-declared"}
    for check in (lambda: core.claim(late), lambda: core.interval({"start": late, "end": late})):
        with pytest.raises(core.require.__globals__["EvidenceInvalid"], match="^invalid_timestamp$"):
            check()


@each_tree
def test_every_moved_name_is_the_core_object(tree):
    temporal = fresh(tree, "_temporal_contract")
    core = temporal._core_temporal
    for name in MOVED:
        assert getattr(temporal, name) is getattr(core, name), name
    assert all(getattr(core, name).__module__ == "_core_temporal" for name in MOVED if callable(getattr(core, name)))


@each_tree
def test_require_is_the_bounds_object_in_both_stems(tree):
    temporal = fresh(tree, "_temporal_contract")
    core = temporal._core_temporal
    assert temporal.require is temporal._core_bounds.require
    assert core.require is temporal._core_bounds.require


@each_tree
def test_the_old_stem_binds_each_moved_name_by_assignment(tree):
    bound = {}
    for node in top_level(tree, "_temporal_contract").body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            assert node.name not in MOVED and node.name != "require", node.name
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            bound.setdefault(node.targets[0].id, []).append(ast.unparse(node.value))
    for name in MOVED:
        assert bound.get(name) == [f"_core_temporal.{name}"], name
    assert bound.get("require") == ["_core_bounds.require"]


@each_tree
def test_names_other_scripts_read_from_the_old_stem_stay(tree):
    temporal = fresh(tree, "_temporal_contract")
    core = temporal._core_temporal
    for name in ("EvidenceInvalid", "bounded_list", "digest", "exact_object", "name", "timestamp"):
        assert getattr(temporal, name) is getattr(temporal._core_bounds, name), name
    assert core.timestamp is temporal.timestamp


@each_tree
def test_the_core_stem_imports_only_the_standard_library_and_core_stems(tree):
    imported = set()
    for node in ast.walk(top_level(tree, "_core_temporal")):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module)
    assert imported == {"__future__", "hashlib", "datetime", "typing", "_core_artifacts", "_core_bounds"}


@each_tree
def test_the_host_bound_parts_stay_in_the_old_stem(tree):
    old = {node.name for node in top_level(tree, "_temporal_contract").body if isinstance(node, ast.FunctionDef)}
    core = top_level(tree, "_core_temporal")
    core_defs = {node.name for node in core.body if isinstance(node, ast.FunctionDef)}
    core_assigned = {target.id for node in core.body if isinstance(node, ast.Assign) for target in node.targets if isinstance(target, ast.Name)}
    assert "authenticate_availability" in old
    assert "authenticate_availability" not in core_defs
    assert "require" not in core_defs | core_assigned
    assert "RESULT_SCHEMA" not in core_assigned
    old_literal = [node for node in top_level(tree, "_temporal_contract").body
                   if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "RESULT_SCHEMA"]
    assert [ast.literal_eval(node.value) for node in old_literal] == ["evidence-temporal-result/v1"]


@each_tree
def test_a_refusal_through_the_old_stem_has_the_evidence_class(tree):
    temporal = fresh(tree, "_temporal_contract")
    with pytest.raises(temporal._core_bounds.EvidenceInvalid) as refused:
        temporal.request_document({
            "schema_version": "evidence-temporal-request/v0", "mode": "current", "cutoff": None, "checkpoint": None,
            "source_ids": ["a"], "purpose": "p", "consumer": "c",
            "analysis": {"query": "", "facets": [], "grounding": [], "domain_pack": {}, "question_frontmatter": {}},
        })
    assert type(refused.value) is temporal._core_bounds.EvidenceInvalid
    assert "temporal_request_unsupported" in str(refused.value)
