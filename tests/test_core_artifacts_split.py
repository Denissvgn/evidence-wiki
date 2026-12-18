"""The artifact closure checks that need no workspace live in a core stem, and every old name still reaches them.

``_core_artifacts`` holds the path, bound, membership and identity checks of ``_record_artifacts``, which
read only bytes a caller hands in. Observing and capturing a closure from a workspace stay in the old
stem, which binds each moved name to the core object and keeps the names other scripts read from it.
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
    "MAX_FILES",
    "MAX_ENTRIES",
    "MAX_BYTES",
    "MAX_FILE_BYTES",
    "MAX_DEPTH",
    "artifact_path",
    "file_binding",
    "closure_identity",
    "json_document",
    "validate_file_bounds",
    "validate_members",
)
_LOADS = itertools.count()
each_tree = pytest.mark.parametrize("tree", TREES)


def fresh(tree: str, stem: str):
    return load_isolated_module_uncached(f"core_artifacts_split_{stem}_{next(_LOADS)}", REPO_ROOT / tree / f"{stem}.py")


@each_tree
def test_every_moved_name_is_the_core_object(tree):
    artifacts = fresh(tree, "_record_artifacts")
    core = artifacts._core_artifacts
    for name in MOVED:
        assert getattr(artifacts, name) is getattr(core, name), name
    assert all(getattr(core, name).__module__ == "_core_artifacts" for name in MOVED if callable(getattr(core, name)))


@each_tree
def test_the_old_stem_binds_each_moved_name_by_assignment(tree):
    """``is`` cannot tell a small cached integer redeclared as a literal from the core's own; the source can."""
    module = ast.parse((REPO_ROOT / tree / "_record_artifacts.py").read_text(encoding="utf-8"))
    bound = {}
    for node in module.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            assert node.name not in MOVED, node.name
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            bound.setdefault(node.targets[0].id, []).append(ast.unparse(node.value))
    for name in MOVED:
        assert bound.get(name) == [f"_core_artifacts.{name}"], name


@each_tree
def test_names_other_scripts_read_from_the_old_stem_stay(tree):
    artifacts = fresh(tree, "_record_artifacts")
    core = artifacts._core_artifacts
    for name in ("EvidenceInvalid", "bounded_list", "digest", "exact_object", "strict_json", "IntakeInvalid"):
        assert getattr(artifacts, name) is getattr(core, name), name
    assert core.EvidenceInvalid.__module__ == "_core_bounds"
    assert core.strict_json.__module__ == "_core_packets"


@each_tree
def test_the_core_refuses_with_the_evidence_class(tree):
    core = fresh(tree, "_core_artifacts")
    with pytest.raises(core.EvidenceInvalid, match="unsafe_artifact_path") as refused:
        core.artifact_path("../outside")
    assert type(refused.value).__module__ == "_core_bounds"
    assert isinstance(refused.value.__cause__, core.IntakeInvalid)
    with pytest.raises(core.EvidenceInvalid, match="artifact_bound_exceeded"):
        core.validate_file_bounds({})


@each_tree
def test_the_core_refuses_one_byte_over_the_file_and_byte_total_bounds(tree):
    """A vector holds bytes as hex text and cannot carry 16 MiB, so both byte bounds are checked here."""
    core = fresh(tree, "_core_artifacts")
    largest = bytes(core.MAX_FILE_BYTES)  # one object shared by every file, so the test holds 16 MiB
    count, remainder = divmod(core.MAX_BYTES, core.MAX_FILE_BYTES)
    assert remainder == 0
    at_the_bound = {f"f{index}": largest for index in range(count)}
    core.validate_file_bounds(at_the_bound)
    with pytest.raises(core.EvidenceInvalid, match="artifact_bound_exceeded"):
        core.validate_file_bounds({**at_the_bound, "g": b"x"})
    with pytest.raises(core.EvidenceInvalid, match="artifact_bound_exceeded"):
        core.validate_file_bounds({"f": largest + b"x"})


@each_tree
def test_the_core_stem_imports_no_engine_stem(tree):
    source = (REPO_ROOT / tree / "_core_artifacts.py").read_text(encoding="utf-8")
    imported = {line.split()[1] for line in source.splitlines() if line.startswith(("import ", "from "))}
    assert imported == {
        "__future__",
        "hashlib",
        "typing",
        "_core_bounds",
        "_core_canonical",
        "_core_packets",
        "_core_records",
    }
