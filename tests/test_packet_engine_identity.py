"""Implementation identities bind the packet validator that would run, and only the recorded one runs."""

from __future__ import annotations

import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests._engine_copies import (
    PACKAGE,
    UNUSABLE,
    change_one_byte,
    copy_engine,
    edit_record,
    engine_modules,
    imported_from,
    linked_site,
    make_unusable,
    put_first,
    rewrite_record,
    shadow_site,
    zipped_site,
)
from tests._script_loader import load_isolated_module, load_module, load_module_uncached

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


def test_unhashed_bytecode_rows_written_by_the_installer_do_not_refuse_the_install(tmp_path):
    site = copy_engine(tmp_path / "site")
    (info,) = site.glob("llm_wiki_engine-*.dist-info")
    unhashed = [line for line in (info / "RECORD").read_text().splitlines() if line.endswith(",,")]
    assert any("/__pycache__/" in line for line in unhashed)
    with imported_from(site):
        assert "files" in ENGINE.engine_identity()


@pytest.mark.parametrize("layout", ["per-file", "package-directory", "site-directory"])
def test_installs_that_link_files_or_directories_are_the_recorded_code(tmp_path, layout):
    installed = identities()
    site = linked_site(tmp_path, layout)
    with imported_from(site):
        assert ENGINE.validate_context_packet(MAINTENANCE).packet is not None
        assert identities() == installed


def test_a_real_symlink_mode_install_is_the_recorded_code(tmp_path):
    if shutil.which("uv") is None:
        pytest.skip("uv is not installed")
    environment = tmp_path / "venv"
    created = subprocess.run(["uv", "venv", "-q", "--python", sys.executable, str(environment)],
                             capture_output=True, text=True, timeout=60, check=False)
    installed = subprocess.run(["uv", "pip", "install", "-q", "--offline", "--python", str(environment / "bin/python"),
                                "--link-mode", "symlink", "llm-wiki-engine==6.2.0"],
                               capture_output=True, text=True, timeout=120, check=False)
    if created.returncode or installed.returncode:
        pytest.skip("llm-wiki-engine 6.2.0 is not in the local uv cache")
    package = next((environment / "lib").glob("python*/site-packages/llm_wiki_engine"))
    assert (package / "__init__.py").is_symlink()
    probe = ("import json, sys; sys.path.insert(0, sys.argv[1]); import _packet_engine as engine; "
             "print(json.dumps(engine.engine_identity()))")
    result = subprocess.run([str(environment / "bin/python"), "-I", "-c", probe, str(SCRIPTS)],
                            capture_output=True, text=True, timeout=60, check=True, cwd=tmp_path)
    assert json.loads(result.stdout) == ENGINE.engine_identity()


def test_a_zipped_install_is_refused_cleanly_and_identities_stay_computable(tmp_path):
    available = identities()
    doctor = load_module("identity_doctor", SCRIPTS / "doctor.py")
    with imported_from(zipped_site(tmp_path)):
        with pytest.raises(ENGINE.PacketValidatorUnavailable, match="^packet_validator_code_mismatch$") as refusal:
            ENGINE.validate_context_packet(MAINTENANCE)
        assert refusal.value.detail == ENGINE.NOT_FILES
        assert ENGINE.engine_identity()["unavailable"] == "packet_validator_code_mismatch"
        assert_both_changed(identities(), available)
        check = doctor.packet_validator_check(doctor.DoctorEnvironment())
        assert check["status"] == "missing"
        assert "not installed as ordinary files" in check["message"]
        assert engine_modules() == []


def unhashed_module(site: Path) -> None:
    edit_record(site, lambda path, digest, size: (
        (path, "", "") if path.endswith("/context_packet.py") else (path, digest, size)))


def unsupported_algorithm(site: Path) -> None:
    edit_record(site, lambda path, digest, size: (
        (path, "shake_128=AAAA", size) if path.endswith("/context_packet.py") else (path, digest, size)))


def unrecorded_module(site: Path) -> None:
    (site / PACKAGE / "planted.py").write_text("PLANTED = True\n", encoding="utf-8")


@pytest.mark.parametrize("defect", [unhashed_module, unsupported_algorithm, unrecorded_module])
def test_files_that_cannot_be_checked_against_records_are_refused_before_import(tmp_path, monkeypatch, defect):
    site = copy_engine(tmp_path / "site")
    change_one_byte(site / PACKAGE / "context_packet.py")
    rewrite_record(site)
    defect(site)
    put_first(monkeypatch, site)
    with pytest.raises(ENGINE.PacketValidatorUnavailable, match="^packet_validator_code_mismatch$"):
        ENGINE.validate_context_packet(MAINTENANCE)
    assert ENGINE.engine_identity()["unavailable"] == "packet_validator_code_mismatch"
    assert engine_modules() == []


def test_files_changed_after_import_are_refused_in_every_generation_until_restart(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy2(SCRIPTS / "_packet_engine.py", scripts / "_packet_engine.py")
    site = copy_engine(tmp_path / "site")
    changed = site / PACKAGE / "context_packet.py"
    original = changed.read_bytes()
    with imported_from(site):
        first = load_module("engine_first_generation", scripts / "_packet_engine.py")
        assert first.validate_context_packet(MAINTENANCE).packet is not None
        bound = first.engine_identity()
        change_one_byte(changed)
        rewrite_record(site)  # a same-version reinstall with other bytes: the records alone are consistent
        second = load_module("engine_second_generation", scripts / "_packet_engine.py")
        assert second is not first and second.PacketValidatorUnavailable is not first.PacketValidatorUnavailable
        for generation in (first, second):
            assert generation.engine_identity()["unavailable"] == "packet_validator_code_mismatch"
            with pytest.raises(generation.PacketValidatorUnavailable) as refusal:
                generation.validate_context_packet(MAINTENANCE)
            assert refusal.value.detail == generation.RESTART
        changed.write_bytes(original)
        rewrite_record(site)
        assert second.engine_identity() == bound


def test_an_engine_module_loaded_from_outside_the_package_is_refused(tmp_path, monkeypatch):
    planted = tmp_path / "planted.py"
    planted.write_text("PLANTED = True\n", encoding="utf-8")
    # Bound first, so the test's teardown removes the module the loader registers next.
    monkeypatch.setitem(sys.modules, f"{PACKAGE}.planted", None)
    load_module_uncached(f"{PACKAGE}.planted", planted)
    with pytest.raises(ENGINE.PacketValidatorUnavailable, match="^packet_validator_code_mismatch$") as refusal:
        ENGINE.validate_context_packet(MAINTENANCE)
    assert refusal.value.detail == ENGINE.NOT_RECORDED
    with pytest.raises(SNAPSHOTS.SnapshotInvalid, match="^snapshot_packet_validator_code_mismatch$"):
        SNAPSHOTS.packet_qualification("sources/code_wikis/sample/packet.json", MAINTENANCE)


def test_engine_modules_left_loaded_without_their_package_module_are_refused(monkeypatch):
    available = identities()
    assert ENGINE.validate_context_packet(MAINTENANCE).packet is not None
    assert "llm_wiki_engine.context_packet" in sys.modules
    monkeypatch.delitem(sys.modules, PACKAGE)
    assert ENGINE.engine_identity()["unavailable"] == "packet_validator_code_mismatch"
    with pytest.raises(ENGINE.PacketValidatorUnavailable) as refusal:
        ENGINE.validate_context_packet(MAINTENANCE)
    assert refusal.value.detail == ENGINE.UNBOUND
    assert refusal.value.remedy == ENGINE.RESTART_REMEDY
    assert_both_changed(identities(), available)
    monkeypatch.undo()
    assert identities() == available


def missing_dependency(monkeypatch, directory: Path) -> str:
    monkeypatch.setitem(sys.modules, "uuid", None)
    return "ModuleNotFoundError"


def raising_project_module(monkeypatch, directory: Path) -> str:
    """A project-local module named like a standard-library module the validator imports."""
    directory.mkdir()
    (directory / "uuid.py").write_text("raise RuntimeError('project module, not the standard library')\n",
                                       encoding="utf-8")
    monkeypatch.delitem(sys.modules, "uuid")
    monkeypatch.syspath_prepend(str(directory))
    return "RuntimeError: project module, not the standard library"


@pytest.mark.parametrize("breakage", [missing_dependency, raising_project_module])
def test_an_import_failure_unrelated_to_the_files_is_reported_as_itself(tmp_path, monkeypatch, breakage):
    doctor = load_module("identity_doctor", SCRIPTS / "doctor.py")
    with imported_from(copy_engine(tmp_path / "site")):
        named = breakage(monkeypatch, tmp_path / "project")
        with pytest.raises(ENGINE.PacketValidatorUnavailable, match="^packet_validator_code_mismatch$") as refusal:
            ENGINE.validate_context_packet(MAINTENANCE)
        assert refusal.value.detail.startswith("the verified package could not be imported: ")
        assert named in refusal.value.detail
        assert refusal.value.remedy == ENGINE.IMPORT_REMEDY
        check = doctor.packet_validator_check(doctor.DoctorEnvironment())
        assert "could not be imported" in check["message"] and named in check["message"]
        assert "reinstall" not in check["remediation"]
        monkeypatch.undo()


@pytest.mark.skipif(os.geteuid() == 0, reason="the superuser reads files without read permission")
def test_an_unreadable_package_file_is_reported_as_unreadable(tmp_path, monkeypatch):
    site = copy_engine(tmp_path / "site")
    unreadable = site / PACKAGE / f"{LAZY_MODULE}.py"
    unreadable.chmod(0)
    try:
        put_first(monkeypatch, site)
        with pytest.raises(ENGINE.PacketValidatorUnavailable, match="^packet_validator_code_mismatch$") as refusal:
            ENGINE.validate_context_packet(MAINTENANCE)
        assert refusal.value.detail.startswith("installed validator files could not be read: PermissionError: ")
        assert refusal.value.remedy == ENGINE.READ_REMEDY
        assert engine_modules() == []
    finally:
        unreadable.chmod(0o644)


@pytest.mark.parametrize("placement", ["trailing", "embedded"])
def test_blank_record_lines_are_skipped_and_malformed_rows_refused(tmp_path, monkeypatch, placement):
    site = copy_engine(tmp_path / "site")
    (record,) = site.glob(f"{PACKAGE}-*.dist-info/RECORD")
    lines = record.read_text(encoding="utf-8").splitlines()
    if placement == "trailing":
        lines += ["", ""]
    else:
        lines.insert(len(lines) // 2, "")
    record.write_text("\n".join(lines) + "\n", encoding="utf-8")
    installed = ENGINE.engine_identity()["files"]
    with imported_from(site):
        assert ENGINE.engine_identity()["files"] == installed
    record.write_text("\n".join([*lines, "llm_wiki_engine/extra.txt,sha256=AAAA"]) + "\n", encoding="utf-8")
    put_first(monkeypatch, site)
    assert ENGINE.engine_identity()["unavailable"] == "packet_validator_code_mismatch"


def test_a_linked_subdirectory_inside_the_package_is_refused(tmp_path, monkeypatch):
    site = copy_engine(tmp_path / "site")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "__init__.py").write_text("LINKED = True\n", encoding="utf-8")
    (site / PACKAGE / "linked").symlink_to(outside, target_is_directory=True)
    put_first(monkeypatch, site)
    with pytest.raises(ENGINE.PacketValidatorUnavailable, match="^packet_validator_code_mismatch$") as refusal:
        ENGINE.validate_context_packet(MAINTENANCE)
    assert refusal.value.detail == ENGINE.UNRECORDED
    assert engine_modules() == []


def test_an_unhashed_row_for_a_package_data_file_is_refused(tmp_path, monkeypatch):
    site = copy_engine(tmp_path / "site")
    assert (site / PACKAGE / "py.typed").is_file()
    edit_record(site, lambda path, digest, size: (path, "", "") if path.endswith("/py.typed") else (path, digest, size))
    put_first(monkeypatch, site)
    with pytest.raises(ENGINE.PacketValidatorUnavailable, match="^packet_validator_code_mismatch$") as refusal:
        ENGINE.validate_context_packet(MAINTENANCE)
    assert refusal.value.detail == ENGINE.UNRECORDED
    assert engine_modules() == []


def test_the_record_is_found_without_the_metadata_directory_attribute(monkeypatch):
    """An interpreter that does not expose the metadata directory still locates RECORD by its listing."""
    engine = load_module("engine_without_directory", SCRIPTS / "_packet_engine.py")
    expected = engine.engine_identity()
    assert "files" in expected
    original = importlib.metadata.distribution

    class Listed:
        def __init__(self, inner):
            self._inner = inner

        def __getattr__(self, name):
            if name == "_path":
                raise AttributeError(name)
            return getattr(self._inner, name)

    monkeypatch.setattr(importlib.metadata, "distribution", lambda name: Listed(original(name)))
    assert engine.engine_identity() == expected
