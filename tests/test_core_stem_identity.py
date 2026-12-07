"""Both implementation identities bind every portable core stem, and every script they bound before.

The snapshot exporter and the temporal replay each name the scripts their identity hashes. Code
that moves into a ``_core_*`` stem leaves the listed stem it came from, so each identity also
binds every ``_core_*`` stem of its scripts directory. These tests run on a copy of that
directory, so a stem added there counts as well as the ones that ship.
"""

from __future__ import annotations

import itertools
import json
import shutil
from pathlib import Path

import pytest

from evidence_wiki import verify_snapshot
from tests._execution_fixture import authenticate, canonical, identifier
from tests._script_loader import load_isolated_module
from tests._snapshot_fixture import SnapshotFixture

SCRIPTS = Path(__file__).resolve().parents[1] / "workspace-template/scripts"
OWNERS = ("_snapshot_export", "_temporal_replay")
_LOADS = itertools.count()

#: The scripts each identity bound before it covered the core stems; frozen here, not read from the code.
PREVIOUS_STEMS = {
    "_snapshot_export": (
        "_snapshot_export", "_snapshot_verifier", "_snapshot_qualifications", "_market_evidence", "_evidence_usage",
        "_host_evidence_store", "_evidence_authority", "_record_artifacts", "_qualified_packet",
        "_usage_materialization", "_temporal_contract", "_evidence_revision", "_market_simulation", "_packet_engine"),
    "_temporal_replay": (
        "evidence_temporal", "_temporal_contract", "_temporal_replay", "_evidence_usage", "_evidence_authority",
        "_host_evidence_store", "_evidence_revision", "_record_artifacts", "_usage_gate", "_policy_primitives",
        "_evidence_policies", "_structured_view", "_normalized_contract", "_workspace_module_loader",
        "query_index", "_snapshot_verifier", "_snapshot_qualifications", "_market_evidence", "_qualified_packet",
        "_packet_engine"),
}
#: Imported by listed stems; bound by both identities from the change that made them cover the core.
ADDED_STEMS = ("_yaml_safe",)
NEW_CORE_STEM = "_core_added_for_identity"


def scripts_copy(tmp_path: Path) -> Path:
    scripts = tmp_path / "scripts"
    shutil.copytree(SCRIPTS, scripts, ignore=shutil.ignore_patterns("__pycache__"))
    return scripts


def identities(scripts: Path) -> tuple[str, str]:
    """Both identities, from modules loaded out of ``scripts`` so they read that directory."""
    return tuple(load_isolated_module(f"core_identity_{owner}_{next(_LOADS)}", scripts / f"{owner}.py").implementation_identity()
                 for owner in OWNERS)


def assert_both_changed(changed: tuple[str, str], original: tuple[str, str], what: str) -> None:
    assert changed[0] != original[0], f"the snapshot identity does not bind {what}"
    assert changed[1] != original[1], f"the temporal identity does not bind {what}"


def changes_with_one_byte(scripts: Path, stem: str, original: tuple[str, str]) -> None:
    path = scripts / f"{stem}.py"
    raw = path.read_bytes()
    path.write_bytes(raw + b"\n")
    assert_both_changed(identities(scripts), original, f"{stem}.py")
    path.write_bytes(raw)


def test_the_template_ships_a_core_stem():
    assert sorted(path.stem for path in SCRIPTS.glob("_core_*.py")) == ["_core_canonical"]


def test_a_byte_change_to_any_core_stem_changes_both_identities(tmp_path):
    scripts = scripts_copy(tmp_path)
    shipped = identities(scripts)
    for path in sorted(scripts.glob("_core_*.py")):
        changes_with_one_byte(scripts, path.stem, shipped)
    assert identities(scripts) == shipped
    (scripts / f"{NEW_CORE_STEM}.py").write_text('"""A core stem no listed stem imports yet."""\n', encoding="utf-8")
    added = identities(scripts)
    assert_both_changed(added, shipped, f"a newly added {NEW_CORE_STEM}.py")
    changes_with_one_byte(scripts, NEW_CORE_STEM, added)
    assert identities(scripts) == added
    (scripts / f"{NEW_CORE_STEM}.py").unlink()
    assert identities(scripts) == shipped


def test_every_previously_bound_stem_and_each_added_stem_stays_bound_by_its_identity(tmp_path):
    scripts = scripts_copy(tmp_path)
    for owner in OWNERS:
        module = load_isolated_module(f"core_identity_bound_{owner}", scripts / f"{owner}.py")
        before = module.implementation_identity()
        for stem in (*PREVIOUS_STEMS[owner], *ADDED_STEMS):
            path = scripts / f"{stem}.py"
            raw = path.read_bytes()
            path.write_bytes(raw + b"\n")
            assert module.implementation_identity() != before, f"{owner} no longer binds {stem}.py"
            path.write_bytes(raw)
        assert module.implementation_identity() == before


def previous_snapshot_identity() -> str:
    """The snapshot identity as the exporter computed it before it bound the core stems."""
    export = load_isolated_module("core_identity_previous_export", SCRIPTS / "_snapshot_export.py")
    members = {f"{stem}.py": export.binding((SCRIPTS / f"{stem}.py").read_bytes()) for stem in PREVIOUS_STEMS["_snapshot_export"]}
    members[export.ENGINE_DISTRIBUTION] = export.engine_identity()
    return export.identifier("evidence-snapshot-implementation/v1", members)


def reseal(bundle: dict) -> bytes:
    """Rebind the manifest digest and the host's registration signature after a manifest change."""
    bundle["snapshot_id"] = identifier("evidence-snapshot-manifest/v1", bundle["manifest"])
    payload = bundle["registration"]["payload"]
    payload["body"]["node_id"] = bundle["snapshot_id"]
    bundle["registration"] = authenticate(payload, "owner", "usage")
    return canonical(bundle)


@pytest.fixture
def host(tmp_path, monkeypatch):
    return SnapshotFixture(tmp_path, monkeypatch)


def test_a_snapshot_recorded_with_the_previous_identity_still_verifies(host):
    body, _ = host.add_execution()
    data, _, _, _ = host.export(host.selection(body))
    trust = host.policy_path.read_bytes()
    bundle = json.loads(data)
    current = bundle["manifest"]["exporter"]["implementation"]
    assert current == identities(SCRIPTS)[0]  # exported by this tree's scripts
    previous = previous_snapshot_identity()
    assert previous != current  # otherwise this would not test an older identity
    bundle["manifest"]["exporter"]["implementation"] = previous
    older = reseal(bundle)
    assert verify_snapshot(data, trust_policy_bytes=trust)["valid"]
    report = verify_snapshot(older, trust_policy_bytes=trust)
    assert report["valid"], report
