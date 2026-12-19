"""The market checks that need no workspace live in a core stem, and every old name still reaches them.

``_core_market`` holds the closure, listing, scope and observation checks of ``_market_evidence``, the report
rendering and the two comparisons of a report with normalized metadata and with a qualified interval. All of
them read only values a caller hands in. Reading the original files and the usage gate stay in the old stem,
which binds each moved name to the core object.
"""

from __future__ import annotations

import ast
import decimal
import itertools
import os
import subprocess
import sys
import zoneinfo
from pathlib import Path

import pytest

from tests._market_fixture import SOURCE_ID, example
from tests._script_loader import load_isolated_module_uncached

REPO_ROOT = Path(__file__).resolve().parents[1]
TREES = ("workspace-template/scripts", "examples/urban-heat-resilience-workspace/scripts")
MOVED = (
    "SCHEMA",
    "RECORD",
    "MAX_PAGES",
    "MAX_OBSERVATIONS",
    "MAX_LISTINGS",
    "ROUTES",
    "profile_description",
    "text",
    "day",
    "decimal",
    "provider_document",
    "reference",
    "listings",
    "scope",
    "filing_observations",
    "price_observations",
    "validate_closure",
    "scalar_bytes",
    "validate_captured",
    "qualify_cutoff",
)
#: Names the old stem binds to an owner other than ``_core_market``.
OWNED_ELSEWHERE = {
    "PROFILE": "_core_records.MARKET_PROFILE",
    "profile_for": "_core_records.market_profile_for",
    "require": "_core_bounds.require",
}
HOST_BOUND = ("inspect_market", "normalized_issues", "consumer_issues")
_LOADS = itertools.count()
each_tree = pytest.mark.parametrize("tree", TREES)


def fresh(tree: str, stem: str):
    return load_isolated_module_uncached(f"core_market_split_{stem}_{next(_LOADS)}", REPO_ROOT / tree / f"{stem}.py")


def top_level(tree: str, stem: str) -> ast.Module:
    return ast.parse((REPO_ROOT / tree / f"{stem}.py").read_text(encoding="utf-8"))


@each_tree
def test_every_moved_name_is_the_core_object(tree):
    market = fresh(tree, "_market_evidence")
    core = market._core_market
    for name in MOVED:
        assert getattr(market, name) is getattr(core, name), name
    assert all(getattr(core, name).__module__ == "_core_market" for name in MOVED if callable(getattr(core, name)))


@each_tree
def test_shared_names_have_one_owner_in_both_stems(tree):
    market = fresh(tree, "_market_evidence")
    core = market._core_market
    assert market.require is core.require is market._core_bounds.require
    assert market.profile_for is core.profile_for is market._core_records.market_profile_for
    assert market.PROFILE is core.PROFILE is market._core_records.MARKET_PROFILE


@each_tree
def test_names_read_through_the_old_stem_stay(tree):
    market = fresh(tree, "_market_evidence")
    for name in ("EvidenceInvalid", "bounded_list", "digest", "exact_object", "name", "timestamp"):
        assert getattr(market, name) is getattr(market._core_bounds, name), name
    assert market.InvalidOperation is decimal.InvalidOperation
    assert market.ZoneInfoNotFoundError is zoneinfo.ZoneInfoNotFoundError


@each_tree
def test_the_old_stem_binds_each_moved_name_by_assignment(tree):
    bound = {}
    defined = set()
    for node in top_level(tree, "_market_evidence").body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            defined.add(node.name)
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            bound.setdefault(node.targets[0].id, []).append(ast.unparse(node.value))
    assert defined == set(HOST_BOUND)
    assert bound == {name: [f"_core_market.{name}"] for name in MOVED} | {
        name: [owner] for name, owner in OWNED_ELSEWHERE.items()}


@each_tree
def test_the_core_stem_imports_only_the_standard_library_and_core_stems(tree):
    imported = set()
    for node in ast.walk(top_level(tree, "_core_market")):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module)
    assert imported == {"__future__", "json", "re", "datetime", "decimal", "typing", "zoneinfo",
                        "_core_artifacts", "_core_bounds", "_core_records"}


@each_tree
def test_the_host_bound_parts_stay_in_the_old_stem(tree):
    core = {node.name for node in top_level(tree, "_core_market").body if isinstance(node, (ast.FunctionDef, ast.ClassDef))}
    assert core == {name for name in MOVED if name.islower()}


@each_tree
def test_a_refusal_through_the_old_stem_has_the_evidence_class(tree):
    market = fresh(tree, "_market_evidence")
    with pytest.raises(market.EvidenceInvalid, match="market_record_missing") as refused:
        market.validate_closure(SOURCE_ID, {})
    assert type(refused.value) is market._core_bounds.EvidenceInvalid


@each_tree
@pytest.mark.parametrize("route", ["sec-company-concept", "alpaca-stock-bars"])
def test_the_core_stem_alone_accepts_what_the_old_stem_accepts(tree, route):
    files, _ = example(route)
    market = fresh(tree, "_market_evidence")
    report = market.validate_closure(SOURCE_ID, files)
    assert report["valid"] and report["completeness"]["complete"], report
    assert report == fresh(tree, "_core_market").validate_closure(SOURCE_ID, files)


ZONE_PROBE = """
import sys, zoneinfo
from pathlib import Path
from tests._market_fixture import SOURCE_ID, example, revise
from tests._script_loader import load_isolated_module
assert zoneinfo.TZPATH == (), zoneinfo.TZPATH
core = load_isolated_module("zone_core_market", Path(sys.argv[1]).resolve() / "_core_market.py")
files, document = example("alpaca-stock-bars")
named, document = revise(files, document, lambda doc, _: doc["request"].update(timezone="America/New_York"))
report = core.validate_closure(SOURCE_ID, named)
assert report["valid"] and report["completeness"]["complete"], report
unknown, _ = revise(named, document, lambda doc, _: doc["request"].update(timezone="Not/AZone"))
try:
    core.validate_closure(SOURCE_ID, unknown)
except ValueError as exc:
    assert str(exc) == "invalid_market_timezone", exc
else:
    raise AssertionError("an unknown zone was accepted")
"""


@each_tree
def test_the_core_stem_knows_zone_names_without_a_system_zone_database(tree):
    result = subprocess.run([sys.executable, "-c", ZONE_PROBE, tree], cwd=REPO_ROOT, env={**os.environ, "PYTHONTZPATH": ""},
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
