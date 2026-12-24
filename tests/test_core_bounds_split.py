"""The bounded checks and shape validation live in core stems, and every old name still reaches them.

``_core_bounds`` holds the identity, digest, time, object and list checks that ``_evidence_authority``
defined; ``_core_shapes`` holds the closed shape validation that ``_strict_contract`` defined. Both old
stems keep each name, bound to the core object, so callers and refusal classes are unchanged. The
review dependency contract reads its shape documents through a plain sibling import, and keeps one
hashable object per load as the part of a schema cache key that tells loads apart.
"""

from __future__ import annotations

import itertools
from pathlib import Path

import pytest

from tests._script_loader import load_isolated_module_uncached

REPO_ROOT = Path(__file__).resolve().parents[1]
TREES = ("workspace-template/scripts", "examples/urban-heat-resilience-workspace/scripts")
BOUNDS_NAMES = ("EvidenceInvalid", "DIGEST_RE", "NAME_RE", "timestamp", "name", "digest", "exact_object", "bounded_list")
#: Stems that took these names from ``_evidence_authority`` before and import them from the core now.
CONSUMERS = {
    "_market_evidence": ("EvidenceInvalid", "bounded_list", "digest", "exact_object", "name", "timestamp"),
    "_market_simulation": ("EvidenceInvalid", "bounded_list", "exact_object", "name", "timestamp"),
    "_record_artifacts": ("EvidenceInvalid", "bounded_list", "digest", "exact_object"),
    "_snapshot_qualifications": ("EvidenceInvalid",),
    "_snapshot_verifier": ("EvidenceInvalid",),
    "_temporal_contract": ("EvidenceInvalid", "bounded_list", "digest", "exact_object", "name", "timestamp"),
    "_usage_gate": ("EvidenceInvalid", "digest"),
    "_execution_evidence": ("EvidenceInvalid", "bounded_list", "digest", "exact_object", "name", "timestamp"),
}
_LOADS = itertools.count()
each_tree = pytest.mark.parametrize("tree", TREES)


def fresh(tree: str, stem: str):
    return load_isolated_module_uncached(f"core_bounds_split_{stem}_{next(_LOADS)}", REPO_ROOT / tree / f"{stem}.py")


@each_tree
def test_the_authority_stem_binds_every_moved_name_to_the_core_object(tree):
    authority = fresh(tree, "_evidence_authority")
    core = authority._core_bounds
    for name in BOUNDS_NAMES:
        assert getattr(authority, name) is getattr(core, name), name
    assert authority.EvidenceInvalid.__module__ == "_core_bounds"
    assert issubclass(authority.EvidenceInvalid, ValueError)


@each_tree
def test_the_strict_contract_binds_shape_validation_to_the_core_function(tree):
    strict = fresh(tree, "_strict_contract")
    assert strict.validate_shape is strict._core_shapes.validate_shape
    assert strict.validate_shape.__module__ == "_core_shapes"
    with pytest.raises(ValueError, match="strict_schema_type_invalid") as refused:
        strict.validate_shape("text", {"type": "integer"})
    assert type(refused.value) is strict._core_shapes.require.__globals__["EvidenceInvalid"]
    assert type(refused.value).__module__ == "_core_bounds"


@each_tree
@pytest.mark.parametrize("stem", sorted(CONSUMERS))
def test_each_consumer_uses_the_same_objects_the_authority_stem_names(tree, stem):
    module = fresh(tree, stem)
    values = {name: getattr(module, name) for name in CONSUMERS[stem]}
    assert all(value.__module__ == "_core_bounds" for value in values.values()), values
    # Every name comes from one loaded core module: the one a moved function reads its globals from.
    functions = [value for value in values.values() if hasattr(value, "__globals__")]
    for function in functions:
        assert all(function.__globals__[name] is value for name, value in values.items())


@each_tree
def test_execution_evidence_catches_the_class_the_trust_loader_raises(tree):
    execution = fresh(tree, "_execution_evidence")
    raised = execution.load_trust.__globals__["EvidenceInvalid"]
    assert execution.EvidenceInvalid is raised


@each_tree
def test_the_dependency_contract_keeps_one_hashable_shape_object_per_load(tree):
    first = fresh(tree, "_review_dependency_contract")
    second = fresh(tree, "_review_dependency_contract")
    shapes = first._shapes()
    assert shapes is first._shapes()
    assert shapes.DOCUMENTS is shapes.DOCUMENTS
    assert shapes.DOCUMENTS == first._review_dependency_shapes.documents()
    assert {shapes: True}[shapes]
    assert second._shapes() is not shapes
    assert second._shapes() != shapes
    key = first._schema_memo_key(b"{}", {"type": "object"})
    assert key is not None and {key: True}[key]
    assert first._schema_memo_key(b"{}", {"type": "object"}) != second._schema_memo_key(b"{}", {"type": "object"})


@each_tree
@pytest.mark.parametrize("stem", ["_strict_contract", "_computation_contract", "_core_shapes"])
def test_loading_a_stem_does_not_parse_the_shape_documents(tree, stem):
    # Every load of these stems loads the contract; the parsed documents (about 1 MiB)
    # must wait for a dependency-bound validation, as they did before the contract was core.
    module = fresh(tree, stem)
    contract = module.validate_shape.__globals__["_review_dependency_contract"]
    assert contract._shapes()._documents is None
    contract.schema_documents()
    assert contract._shapes()._documents is not None


@each_tree
def test_the_strict_contract_and_shape_dispatch_share_one_contract(tree):
    strict = fresh(tree, "_strict_contract")
    assert strict.dependency_contract() is strict._core_shapes._review_dependency_contract
    assert strict.dependency_contract() is strict.dependency_contract()


@each_tree
def test_dependency_bound_shapes_go_to_the_review_dependency_contract(tree):
    shapes = fresh(tree, "_core_shapes")
    calls = []
    original = shapes._review_dependency_contract.validate
    try:
        shapes._review_dependency_contract.validate = lambda name, value: calls.append((name, value))
        shapes.validate_shape({"anything": 1}, {"properties": {"schema_version": {"const": shapes.POLICY_SCHEMA_V2}}})
    finally:
        shapes._review_dependency_contract.validate = original
    assert calls == [(shapes.POLICY_SCHEMA_V2, {"anything": 1})]


@each_tree
@pytest.mark.parametrize("value", ["0001-01-01T00:00:00+01:00", "9999-12-31T23:59:59-01:00"])
def test_a_time_outside_the_supported_years_in_utc_is_an_invalid_time(tree, value):
    bounds, verifier = fresh(tree, "_core_bounds"), fresh(tree, "_snapshot_verifier")
    with pytest.raises(bounds.EvidenceInvalid, match="^invalid_timestamp$"):
        bounds.timestamp(value)
    with pytest.raises(verifier.SnapshotInvalid, match="^snapshot_timestamp_invalid$"):
        verifier.instant(value)


@each_tree
def test_the_first_and_last_times_in_utc_are_read(tree):
    bounds, verifier = fresh(tree, "_core_bounds"), fresh(tree, "_snapshot_verifier")
    for read in (bounds.timestamp, verifier.instant):
        assert read("0001-01-01T01:00:00+01:00").isoformat() == "0001-01-01T00:00:00+00:00"
        assert read("9999-12-31T22:59:59-01:00").isoformat() == "9999-12-31T23:59:59+00:00"
