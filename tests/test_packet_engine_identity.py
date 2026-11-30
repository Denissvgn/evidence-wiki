"""Implementation identities bind the packet validator that would run, and only the recorded one runs."""

from __future__ import annotations

import importlib.metadata
import shutil
import sys
from pathlib import Path

import pytest

from tests._engine_copies import (
    PACKAGE,
    UNUSABLE,
    change_one_byte,
    copy_engine,
    engine_modules,
    imported_from,
    make_unusable,
    put_first,
    rewrite_record,
    shadow_site,
)
from tests._script_loader import load_isolated_module

SCRIPTS = Path(__file__).resolve().parents[1] / "workspace-template/scripts"
ENGINE = load_isolated_module("identity_engine", SCRIPTS / "_packet_engine.py")
EXPORT = load_isolated_module("identity_export", SCRIPTS / "_snapshot_export.py")
REPLAY = load_isolated_module("identity_replay", SCRIPTS / "_temporal_replay.py")
SNAPSHOTS = load_isolated_module("identity_snapshot_qualifications", SCRIPTS / "_snapshot_qualifications.py")
PACKETS = Path(__file__).parent / "fixtures/codebase-intake/native-packets"
# Validating this packet imports the maintenance modules, which importing the validator does not.
MAINTENANCE = (PACKETS / "native-v2-maintenance.json").read_bytes()
LAZY_MODULE = "maintenance_status"


def identities() -> tuple[str, str]:
    return EXPORT.implementation_identity(), REPLAY.implementation_identity()


def assert_both_changed(changed, original):
    assert changed[0] != original[0]
    assert changed[1] != original[1]


def test_the_installed_version_is_bound_by_both_identities(tmp_path):
    installed = identities()
    with imported_from(copy_engine(tmp_path / "same")):
        # The same recorded bytes at the same version elsewhere: nothing that identifies the code changed.
        assert identities() == installed
    with imported_from(copy_engine(tmp_path / "other", version="6.2.1")):
        assert ENGINE.engine_identity()["unavailable"] == "packet_validator_version_mismatch"
        changed = identities()
    assert_both_changed(changed, installed)
    assert identities() == installed


def test_one_changed_byte_of_a_module_that_validation_loads_changes_both_identities(tmp_path):
    installed = identities()
    site = copy_engine(tmp_path / "site")
    change_one_byte(site / PACKAGE / f"{LAZY_MODULE}.py")
    rewrite_record(site)
    with imported_from(site):
        assert ENGINE.validate_context_packet(MAINTENANCE).packet is not None
        loaded = sys.modules[f"{PACKAGE}.{LAZY_MODULE}"]
        assert Path(loaded.__file__).resolve() == (site / PACKAGE / f"{LAZY_MODULE}.py").resolve()
        engine = ENGINE.engine_identity()
        changed = identities()
    original = ENGINE.engine_identity()["files"]
    differing = {path for path in original if engine["files"][path] != original[path]}
    assert differing == {f"{PACKAGE}/{LAZY_MODULE}.py"}
    assert_both_changed(changed, installed)


def edited_install(site: Path) -> Path:
    """The pinned distribution with one installed file changed after its RECORD was written."""
    copy_engine(site)
    change_one_byte(site / PACKAGE / "context_packet.py")
    return site


@pytest.mark.parametrize("copy", ["shadowing-copy", "edited-install"])
def test_code_other_than_the_recorded_distribution_is_refused_before_it_is_imported(tmp_path, monkeypatch, copy):
    site = shadow_site() if copy == "shadowing-copy" else edited_install(tmp_path / "site")
    put_first(monkeypatch, site)
    if copy == "shadowing-copy":
        # The installed metadata still reports the pinned version; only the imported code differs.
        assert importlib.metadata.version("llm-wiki-engine") == "6.2.0"
    with pytest.raises(ENGINE.PacketValidatorUnavailable, match="^packet_validator_code_mismatch$"):
        ENGINE.validate_context_packet(MAINTENANCE)
    with pytest.raises(SNAPSHOTS.SnapshotInvalid, match="^snapshot_packet_validator_code_mismatch$"):
        SNAPSHOTS.packet_qualification("sources/code_wikis/sample/packet.json", MAINTENANCE)
    assert engine_modules() == []


@pytest.mark.parametrize("defect", UNUSABLE)
def test_identities_without_a_usable_validator_are_computed_and_never_equal_a_usable_one(monkeypatch, defect):
    available = identities()
    assert set(ENGINE.engine_identity()) == {"distribution", "pinned", "version", "files"}
    reason, installed = make_unusable(monkeypatch, defect)
    assert ENGINE.engine_identity() == {"distribution": "llm-wiki-engine", "pinned": "6.2.0", "unavailable": reason,
                                        "installed": installed}
    assert_both_changed(identities(), available)
    monkeypatch.undo()
    assert identities() == available


# Every script each identity bound before the validator became a package; frozen here, not read from the code.
BOUND_SCRIPTS = {
    "_snapshot_export": (
        "_snapshot_export", "_snapshot_verifier", "_snapshot_qualifications", "_market_evidence", "_evidence_usage",
        "_host_evidence_store", "_evidence_authority", "_record_artifacts", "_qualified_packet",
        "_usage_materialization", "_temporal_contract", "_evidence_revision", "_market_simulation"),
    "_temporal_replay": (
        "evidence_temporal", "_temporal_contract", "_temporal_replay", "_evidence_usage", "_evidence_authority",
        "_host_evidence_store", "_evidence_revision", "_record_artifacts", "_usage_gate", "_policy_primitives",
        "_evidence_policies", "_structured_view", "_normalized_contract", "_workspace_module_loader",
        "query_index", "_snapshot_verifier", "_snapshot_qualifications", "_market_evidence", "_qualified_packet"),
}


@pytest.mark.parametrize("owner", sorted(BOUND_SCRIPTS))
def test_each_identity_still_binds_every_script_it_bound_and_the_engine_module(tmp_path, owner):
    scripts = tmp_path / "scripts"
    shutil.copytree(SCRIPTS, scripts, ignore=shutil.ignore_patterns("__pycache__"))
    module = load_isolated_module(f"bound_{owner}", scripts / f"{owner}.py")
    before = module.implementation_identity()
    for stem in (*BOUND_SCRIPTS[owner], "_packet_engine"):
        path = scripts / f"{stem}.py"
        original = path.read_bytes()
        path.write_bytes(original + b"\n")
        assert module.implementation_identity() != before, stem
        path.write_bytes(original)
    assert module.implementation_identity() == before
