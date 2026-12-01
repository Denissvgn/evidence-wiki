"""Exercise original-byte intake, independent consumer gates, and declared limits."""

from __future__ import annotations

import contextlib
import copy
import hashlib
import importlib.metadata
import io
import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from evidence_wiki._filesystem import os
from tests._engine_copies import put_first, shadow_site
from tests._script_loader import load_isolated_module

SCRIPTS = Path(__file__).resolve().parents[1] / "workspace-template/scripts"
INTAKE = load_isolated_module("packet_intake", SCRIPTS / "_qualified_packet.py")
NORMALIZE = load_isolated_module("packet_normalize", SCRIPTS / "normalize_sources.py")
VERIFY = load_isolated_module("packet_verify", SCRIPTS / "normalize_verify.py")
LINT = load_isolated_module("packet_lint", SCRIPTS / "lint.py")
POLICY = load_isolated_module("packet_policy", SCRIPTS / "_evidence_policies.py")
pytestmark = pytest.mark.skipif(os.open not in os.supports_dir_fd or not hasattr(os, "O_NOFOLLOW"), reason="requires no-follow capture")
FIXTURES = Path(__file__).parent / "fixtures/codebase-intake/native-packets"
SOURCE_ID = "codebase:sample"


def delivery(root: Path, packet: bytes, *, required: bool = False):
    config = {
        "project": {"name": "Packet intake"},
        "sources": {"manifest_path": "sources/manifest.jsonl", "normalized_dir": "sources/normalized"},
        "integrations": {"codebase_analysis": {"intake_profile": INTAKE.PROFILE,
                                               "require_live_reconciliation": required}},
    }
    record = {"id": SOURCE_ID, "kind": "codebase_architecture", "raw_paths": [],
              "raw_fingerprint": "sha256:synthetic", "metadata": {}}
    folder = root / INTAKE.artifact_relative(config, record)
    folder.mkdir(parents=True, exist_ok=True)
    (root / "sources/normalized").mkdir(exist_ok=True)
    (root / "research.yml").write_text(yaml.safe_dump(config), encoding="utf-8")
    (root / "sources/manifest.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")
    deposit(folder, packet)
    return config, record, folder


def deposit(folder: Path, packet: bytes):
    try:
        producer_version = json.loads(packet).get("basis", {}).get("generator", {}).get("version", "1.8.0")
    except (ValueError, AttributeError):
        producer_version = "1.8.0"
    manifest = {
        "schema_version": "1", "artifact_kind": "codebase_evidence", "source_id": SOURCE_ID,
        "intake_profile": INTAKE.PROFILE, "packet_path": "packet.json",
        "generated_at": "2026-09-10T00:00:00Z", "producer": {"name": "agent-wiki-cli", "version": producer_version},
        "invocation": {"executed_by": "external_worker", "argv": ["llm-wiki", "context"],
                       "plugins_enabled": False, "hooks_enabled": False, "network_access": False},
        "files": [{"path": "packet.json", "size_bytes": len(packet), "sha256": hashlib.sha256(packet).hexdigest()}],
    }
    (folder / "packet.json").write_bytes(packet)
    (folder / INTAKE.MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")


def normalize(root: Path, config: dict, record: dict):
    source = NORMALIZE.normalize_codebase_record(root, config, copy.deepcopy(record))
    path, _result = NORMALIZE.write_normalized_source(
        source, root / "sources/normalized", "sources/manifest.jsonl", "2026-09-10",
        project_root=root, force=True, normalized_at="2026-09-10T00:00:00Z",
    )
    return path


def consumer_results(root, config, record, path):
    frontmatter, _body = LINT.load_frontmatter(path)
    verification = VERIFY.build_report(root)
    findings = {"issues": []}
    _foreign, violations, _thin = LINT.check_normalized_record_contract(
        root, path.parent, {SOURCE_ID: record}, findings, config=config,
    )
    inputs = POLICY.PolicyInputs(root, config, {SOURCE_ID: record}, {SOURCE_ID: frontmatter}, {}, [], {}, {}, {})
    reasons = POLICY.source_unusable_evidence_reasons(inputs, SOURCE_ID)
    return verification, violations, reasons


@pytest.mark.parametrize("fixture", sorted(FIXTURES.glob("*.json")), ids=lambda path: path.stem)
def test_native_packets_preserve_every_qualification_without_promoting_trust(tmp_path, fixture):
    original = fixture.read_bytes()
    config, record, folder = delivery(tmp_path, original)
    with patch("socket.create_connection", side_effect=AssertionError("offline")), patch("subprocess.run", side_effect=AssertionError("inert")):
        report = INTAKE.inspect_packet(tmp_path, config, record)
    assert report["valid"], report
    assert report["policy_satisfied"]
    assert report["worker_authentication"] == "not_established"
    assert report["host_reconciliation"]["state"] == "unevaluated"
    expected = json.loads(original)
    omitted = []
    if "content" in expected["response"]:
        del expected["response"]["content"]
        omitted.append("/response/content")
    assert report["qualifications"] == expected
    assert report["omitted_fields"] == omitted
    assert (folder / "packet.json").read_bytes() == original
    assert report["original"]["sha256"] == hashlib.sha256(original).hexdigest()
    path = normalize(tmp_path, config, record)
    verification, violations, reasons = consumer_results(tmp_path, config, record, path)
    assert verification["overall_result"] == "verified", verification
    assert violations == 0
    assert reasons == []


@pytest.mark.parametrize("mutation", ["whitespace", "bom", "duplicate", "version", "identity", "missing", "nested", "path", "depth"])
def test_recomputed_delivery_checksums_cannot_repair_an_invalid_native_packet(tmp_path, mutation):
    original = (FIXTURES / "native-v2-current.json").read_bytes()
    payload = json.loads(original)
    if mutation == "whitespace":
        packet = json.dumps(payload, indent=2).encode()
    elif mutation == "bom":
        packet = b"\xef\xbb\xbf" + original
    elif mutation == "duplicate":
        packet = b'{"packet_id":"duplicate",' + original[1:]
    else:
        if mutation == "version":
            payload["schema_version"] = "llm-wiki-qualified-context-packet/v999"
        elif mutation == "identity":
            payload["packet_id"] = "sha256:" + "0" * 64
        elif mutation == "missing":
            del payload["response"]["knowledge"]
        elif mutation == "nested":
            payload["response"]["knowledge"]["availability"] = "invented"
        elif mutation == "path":
            first = next(iter(payload["response"]["files"]))
            payload["response"]["files"]["../../private.json"] = payload["response"]["files"].pop(first)
        elif mutation == "depth":
            payload["assurance"] = {"nested": []}
            value = payload["assurance"]["nested"]
            for _ in range(100):
                child = []
                value.append(child)
                value = child
        packet = (json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n").encode()
    config, record, _folder = delivery(tmp_path, packet)
    report = INTAKE.inspect_packet(tmp_path, config, record)
    assert report["delivery_integrity"] == "valid"
    assert report["valid"] is False
    if mutation == "version":
        assert report["reason"] == "unsupported-context-packet"
    else:
        assert report["reason"] in {"malformed-context-packet", "context-packet-path-policy-rejected"}
    source = NORMALIZE.normalize_codebase_record(tmp_path, config, record)
    assert source.extraction_method == "codebase_stub"
    assert not source.record["metadata"]["qualified_context"]["valid"]


def test_current_packet_preserves_pending_review_and_syntax_qualifications(tmp_path):
    original = (FIXTURES / "native-v2-maintenance.json").read_bytes()
    config, record, _folder = delivery(tmp_path, original)
    report = INTAKE.inspect_packet(tmp_path, config, record)
    assert report["valid"] and report["policy_satisfied"]
    assert report["validator"] == "llm-wiki-engine/6.2.0:context-packet-validation/v1"
    knowledge = report["qualifications"]["response"]["knowledge"]
    assert knowledge["maintenance"]["pending"] == 2
    assert knowledge["maintenance"]["acknowledged"] == 0
    source_backed = [concept for concept in knowledge["selection"]["concepts"] if concept.get("source_path")]
    assert len(source_backed) == 2
    for concept in source_backed:
        assert concept["implementation"]["state"] == "unchanged"
        assert "dependencies-and-runtime-behavior-not-evaluated" in concept["implementation"]["limitations"]
        assert concept["maintenance"]["acknowledged"] == 0
    assert report["worker_authentication"] == "not_established"
    assert report["host_reconciliation"]["state"] == "unevaluated"
    snapshots = load_isolated_module("current_packet_snapshot", SCRIPTS / "_snapshot_qualifications.py")
    captured = snapshots.packet_qualification("sources/code_wikis/sample/packet.json", original)
    assert captured["validator"] == report["validator"]
    assert captured["qualifications"] == report["qualifications"]
    assert captured["worker_authentication"] == "not_established"
    assert captured["live_reconciliation"] == "not_evaluated"


def break_validator_package(monkeypatch, defect):
    """Make the pinned validator package absent, report a different installed version, or import other code."""
    if defect == "missing":
        monkeypatch.setitem(sys.modules, "llm_wiki_engine.context_packet", None)
        return "packet_validator_missing"
    if defect == "code-mismatch":
        put_first(monkeypatch, shadow_site())
        return "packet_validator_code_mismatch"
    real = importlib.metadata.version

    def version(name):
        if name == "llm-wiki-engine":
            if defect == "metadata-absent":
                raise importlib.metadata.PackageNotFoundError(name)
            return "6.1.0"
        return real(name)

    monkeypatch.setattr(importlib.metadata, "version", version)
    return "packet_validator_missing" if defect == "metadata-absent" else "packet_validator_version_mismatch"


VALIDATOR_DEFECTS = ["missing", "metadata-absent", "wrong-version", "code-mismatch"]


@pytest.mark.parametrize("defect", VALIDATOR_DEFECTS)
def test_unavailable_packet_validator_refuses_with_its_own_stable_reason(tmp_path, monkeypatch, defect):
    config, record, _folder = delivery(tmp_path, (FIXTURES / "native-v2-current.json").read_bytes())
    assert INTAKE.inspect_packet(tmp_path, config, record)["valid"]
    reason = break_validator_package(monkeypatch, defect)
    with pytest.raises(INTAKE.PacketValidatorUnavailable, match="^" + reason + "$"):
        INTAKE.inspect_packet(tmp_path, config, record)
    snapshots = load_isolated_module("unavailable_packet_snapshot", SCRIPTS / "_snapshot_qualifications.py")
    with pytest.raises(snapshots.SnapshotInvalid, match="^snapshot_" + reason + "$"):
        snapshots.packet_qualification("sources/code_wikis/sample/packet.json", (FIXTURES / "native-v2-current.json").read_bytes())


@pytest.mark.parametrize("defect", VALIDATOR_DEFECTS)
def test_validator_that_goes_missing_after_normalizing_is_reported_not_called_a_binding_mismatch(tmp_path, monkeypatch, defect):
    config, record, _folder = delivery(tmp_path, (FIXTURES / "native-v2-current.json").read_bytes())
    path = normalize(tmp_path, config, record)
    frontmatter, _body = LINT.load_frontmatter(path)
    assert INTAKE.normalized_issues(tmp_path, config, record, frontmatter) == []
    reason = break_validator_package(monkeypatch, defect)
    assert INTAKE.normalized_issues(tmp_path, config, record, frontmatter) == [reason]
    verification, violations, reasons = consumer_results(tmp_path, config, record, path)
    assert verification["overall_result"] != "verified"
    assert violations > 0
    assert reason in reasons
    assert "packet_normalized_binding_mismatch" not in reasons


INSTALL = "python3 -m pip install llm-wiki-engine==6.2.0"


@pytest.mark.parametrize("defect", VALIDATOR_DEFECTS)
def test_an_unavailable_validator_is_remedied_by_installing_it_not_by_redelivering_the_packet(tmp_path, monkeypatch, defect):
    config, record, _folder = delivery(tmp_path, (FIXTURES / "native-v2-current.json").read_bytes())
    path = normalize(tmp_path, config, record)
    frontmatter, _body = LINT.load_frontmatter(path)
    reason = break_validator_package(monkeypatch, defect)
    (verified,) = VERIFY.build_report(tmp_path)["records"]
    (violation,) = [item for item in verified["violations"] if item["message"] == reason]
    assert violation["code"] == "NORMALIZED_CONTRACT_QUALIFIED_PACKET_INVALID"
    assert INSTALL in violation["remediation"]
    assert "Redeliver" not in violation["remediation"]
    findings = {"issues": []}
    LINT.check_normalized_record_contract(tmp_path, path.parent, {SOURCE_ID: record}, findings, config=config)
    (finding,) = findings["issues"]
    assert INSTALL in finding["recommendation"] and "Redeliver" not in finding["recommendation"]
    inputs = POLICY.PolicyInputs(tmp_path, config, {SOURCE_ID: record}, {SOURCE_ID: frontmatter}, {}, [], {}, {}, {})
    verdict = POLICY.evaluate_source_policy("manual_review_required", [SOURCE_ID], inputs)
    assert verdict.verdict == "fail"
    assert any(reason in item for item in verdict.reasons)
    assert INSTALL in verdict.remediation
    assert "Redeliver" not in verdict.remediation


@pytest.mark.parametrize("defect", VALIDATOR_DEFECTS)
def test_normalizing_without_the_validator_refuses_and_writes_no_qualification_metadata(tmp_path, monkeypatch, defect):
    config, record, _folder = delivery(tmp_path, (FIXTURES / "native-v2-current.json").read_bytes())
    reason = break_validator_package(monkeypatch, defect)
    arguments = NORMALIZE.parse_args(["--project-root", str(tmp_path), "--all", "--format", "json"])
    with pytest.raises(NORMALIZE.ScriptRefusal) as refusal:
        NORMALIZE.run_normalization(arguments)
    assert refusal.value.error_code == "PACKET_VALIDATOR_UNAVAILABLE"
    assert refusal.value.details == {"reason": reason}
    assert "llm-wiki-engine==" in refusal.value.remediation
    assert list((tmp_path / "sources/normalized").iterdir()) == []
    monkeypatch.undo()
    assert NORMALIZE.run_normalization(arguments) == 0
    (written,) = (tmp_path / "sources/normalized").glob("*.md")
    frontmatter, _body = LINT.load_frontmatter(written)
    assert frontmatter["qualified_context"]["valid"] is True
    assert INTAKE.normalized_issues(tmp_path, config, record, frontmatter) == []


@pytest.mark.parametrize("defect", VALIDATOR_DEFECTS)
def test_validating_a_packet_without_the_validator_refuses_through_the_library_and_command(tmp_path, monkeypatch, defect):
    from evidence_wiki import Workspace, cli
    from evidence_wiki.errors import EvidenceWikiError

    delivery(tmp_path, (FIXTURES / "native-v2-current.json").read_bytes())
    reason = break_validator_package(monkeypatch, defect)
    with Workspace.open(tmp_path) as workspace:
        with pytest.raises(EvidenceWikiError) as refusal:
            workspace.normalize.validate_packet(SOURCE_ID)
        assert refusal.value.error_code == "PACKET_VALIDATOR_UNAVAILABLE"
        assert refusal.value.details["reason"] == reason
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            assert cli.main(["normalize", "packet", "--target", str(tmp_path), "--source-id", SOURCE_ID]) != 0


def mistyped_packet(*pointer, value):
    payload = json.loads((FIXTURES / "native-v2-current.json").read_bytes())
    node = payload
    for key in pointer[:-1]:
        node = node[key]
    node[pointer[-1]] = value
    return (json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()


# A container where the validator expects a string makes it raise a bare TypeError, which intake
# reports as an unreadable delivery. The engine does this for the generator component too, which the
# previously vendored validator reported as a malformed packet; that one reason is the accepted change.
@pytest.mark.parametrize("pointer", [("basis", "generator", "component"), ("response", "knowledge", "status"),
                                     ("response", "knowledge", "availability")])
@pytest.mark.parametrize("value", [[], {}, ["agent-wiki-cli"], {"component": "agent-wiki-cli"}])
def test_a_container_in_a_string_position_is_rejected_as_an_unreadable_delivery(tmp_path, pointer, value):
    packet = mistyped_packet(*pointer, value=value)
    config, record, folder = delivery(tmp_path, packet)
    report = INTAKE.inspect_packet(tmp_path, config, record)
    assert report["delivery_integrity"] == "valid"
    assert report["valid"] is False
    assert report["reason"] == "delivery_unreadable_or_invalid"
    assert (folder / "packet.json").read_bytes() == packet
    source = NORMALIZE.normalize_codebase_record(tmp_path, config, record)
    assert source.extraction_method == "codebase_stub"
    assert source.record["metadata"]["qualified_context"]["reason"] == "delivery_unreadable_or_invalid"


def test_the_pinned_validator_identity_names_the_pinned_package_version(monkeypatch):
    engine = importlib.metadata.version("llm-wiki-engine")
    assert INTAKE.VALIDATOR == f"llm-wiki-engine/{engine}:context-packet-validation/v1"
    assert INTAKE.ENGINE_VERSION == engine
    assert set(INTAKE.SUPERSEDED_VALIDATORS) == {"agent-wiki-cli/1.8.0:offline-validation-closure/v1",
                                                 "agent-wiki-cli/4.0.0:offline-validation-closure/v1"}


def test_untracked_maintenance_targets_can_exceed_the_tracked_record_total():
    from llm_wiki_engine import maintenance_status as validator

    summary = json.loads((FIXTURES / "native-v2-maintenance.json").read_bytes())["response"]["knowledge"]["maintenance"]
    summary.update(availability="unadopted", total=0, pending=0, acknowledged=0, unavailable=0, ambiguous=0, deleted=0, untracked=3)
    assert validator.validate_maintenance_summary(summary) == summary


@pytest.mark.parametrize("previous", ["agent-wiki-cli/1.8.0:offline-validation-closure/v1",
                                      "agent-wiki-cli/4.0.0:offline-validation-closure/v1"])
def test_previous_validator_generation_requires_requalification_of_original_bytes(tmp_path, previous):
    original = (FIXTURES / "native-v2-current.json").read_bytes()
    config, record, folder = delivery(tmp_path, original)
    report = INTAKE.inspect_packet(tmp_path, config, record)
    normalized = {"qualified_context": copy.deepcopy(report)}
    normalized["qualified_context"]["validator"] = previous
    assert INTAKE.normalized_issues(tmp_path, config, record, normalized) == ["packet_normalized_binding_mismatch"]
    normalized["qualified_context"] = report
    assert INTAKE.normalized_issues(tmp_path, config, record, normalized) == []
    assert (folder / "packet.json").read_bytes() == original


@pytest.mark.parametrize("mutation", ["maintenance_count", "maintenance_flag", "concept_count", "syntax_flag"])
def test_resealed_packet_cannot_forge_native_review_or_syntax_qualifications(tmp_path, mutation):
    payload = json.loads((FIXTURES / "native-v2-maintenance.json").read_bytes())
    knowledge = payload["response"]["knowledge"]
    concept = next(row for row in knowledge["selection"]["concepts"] if row.get("source_path"))
    if mutation == "maintenance_count":
        knowledge["maintenance"]["pending"] = knowledge["maintenance"]["total"] + 1
    elif mutation == "maintenance_flag":
        knowledge["maintenance"]["live_evaluation_performed"] = 1
    elif mutation == "concept_count":
        concept["maintenance"]["acknowledged"] = concept["maintenance"]["total"] + 1
    else:
        concept["implementation"]["live_comparison_performed"] = False
    del payload["packet_id"]
    canonical = lambda value: json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    payload["packet_id"] = "sha256:" + hashlib.sha256(
        b"llm-wiki-qualified-context-packet/v2\0" + canonical(payload)
    ).hexdigest()
    packet = canonical(payload) + b"\n"
    config, record, folder = delivery(tmp_path, packet)
    report = INTAKE.inspect_packet(tmp_path, config, record)
    assert report["delivery_integrity"] == "valid"
    assert report["valid"] is False
    assert report["reason"] == "malformed-context-packet"
    assert (folder / "packet.json").read_bytes() == packet


@pytest.mark.parametrize("mutation", ["missing", "wrong_size", "duplicate", "unsafe", "undeclared", "script", "symlink", "hardlink", "oversized", "many_entries", "directory_link"])
def test_delivery_refuses_unsafe_or_unbound_members(tmp_path, mutation):
    config, record, folder = delivery(tmp_path, (FIXTURES / "native-v1.json").read_bytes())
    manifest = json.loads((folder / INTAKE.MANIFEST).read_bytes())
    if mutation == "missing":
        (folder / "packet.json").unlink()
    elif mutation == "wrong_size":
        manifest["files"][0]["size_bytes"] += 1
    elif mutation == "duplicate":
        manifest["files"].append(manifest["files"][0])
    elif mutation == "unsafe":
        manifest["files"][0]["path"] = "../packet.json"
    elif mutation in {"undeclared", "script"}:
        (folder / ("extra.md" if mutation == "undeclared" else "hook.py")).write_text("inert", encoding="utf-8")
    elif mutation in {"symlink", "hardlink"}:
        outside = tmp_path / "outside.json"
        outside.write_text("untrusted", encoding="utf-8")
        (folder / "packet.json").unlink()
        if mutation == "symlink":
            (folder / "packet.json").symlink_to(outside)
        else:
            os.link(outside, folder / "packet.json")
    elif mutation == "oversized":
        with (folder / "packet.json").open("wb") as stream:
            stream.truncate(INTAKE.MAX_BYTES + 1)
    elif mutation == "many_entries":
        for index in range(INTAKE.MAX_ENTRIES + 1):
            (folder / f"entry{index}.json").touch()
    elif mutation == "directory_link":
        (folder / "alias").symlink_to(tmp_path, target_is_directory=True)
    (folder / INTAKE.MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    report = INTAKE.inspect_packet(tmp_path, config, record)
    assert report["valid"] is False
    assert report["delivery_integrity"] != "valid"


def test_concurrent_member_replacement_retries_a_whole_generation(tmp_path):
    config, record, folder = delivery(tmp_path, (FIXTURES / "native-v1.json").read_bytes())
    read = INTAKE.read_observed_file
    replacement = (FIXTURES / "native-v2-stale.json").read_bytes()
    changed = False

    def racing_read(root, relative, identity):
        nonlocal changed
        if not changed:
            changed = True
            previous = (folder / "packet.json").stat()
            deposit(folder, replacement)
            os.utime(folder / "packet.json", ns=(previous.st_atime_ns, previous.st_mtime_ns))
        return read(root, relative, identity)

    with patch.object(INTAKE, "read_observed_file", side_effect=racing_read):
        report = INTAKE.inspect_packet(tmp_path, config, record)
    assert changed
    assert report["valid"], report
    assert report["packet_id"] == json.loads(replacement)["packet_id"]


@pytest.mark.parametrize("foreign", [False, True])
@pytest.mark.parametrize("mutation", ["strip", "forge", "replace", "require_live", "unknown_profile"])
def test_all_consumers_recheck_native_and_external_normalized_records(tmp_path, foreign, mutation):
    config, record, folder = delivery(tmp_path, (FIXTURES / "native-v2-current.json").read_bytes())
    path = normalize(tmp_path, config, record)
    frontmatter, _error = LINT.load_frontmatter(path)
    body = path.read_text(encoding="utf-8").split("\n---\n", 1)[1]
    if foreign:
        frontmatter["normalizer"] = {"name": "external-tool", "version": "1"}
    if mutation == "strip":
        del frontmatter["qualified_context"]
    elif mutation == "forge":
        frontmatter["qualified_context"]["host_reconciliation"]["state"] = "current"
    elif mutation == "replace":
        deposit(folder, (FIXTURES / "native-v2-absent.json").read_bytes())
    elif mutation == "require_live":
        config["integrations"]["codebase_analysis"]["require_live_reconciliation"] = True
    else:
        config["integrations"]["codebase_analysis"]["intake_profile"] = "unknown/v1"
    path.write_text("---\n" + yaml.safe_dump(frontmatter) + "---\n" + body, encoding="utf-8")
    (tmp_path / "research.yml").write_text(yaml.safe_dump(config), encoding="utf-8")
    verification, violations, reasons = consumer_results(tmp_path, config, record, path)
    assert verification["overall_result"] != "verified"
    assert violations > 0
    assert reasons


def test_required_live_reconciliation_is_a_policy_refusal_even_for_valid_original_bytes(tmp_path):
    config, record, _folder = delivery(tmp_path, (FIXTURES / "native-v2-current.json").read_bytes(), required=True)
    report = INTAKE.inspect_packet(tmp_path, config, record)
    assert report["valid"] and not report["policy_satisfied"]
    assert report["policy_reason"] == "live_reconciliation_required"
    path = normalize(tmp_path, config, record)
    verification, violations, reasons = consumer_results(tmp_path, config, record, path)
    assert verification["overall_result"] != "verified"
    assert violations and "live_reconciliation_required" in reasons


def test_adapter_verification_receives_original_delivery_and_configured_policy(tmp_path):
    config, record, _folder = delivery(tmp_path, (FIXTURES / "native-v2-current.json").read_bytes())
    path = normalize(tmp_path, config, record)
    NORMALIZE.verify_adapter_output(tmp_path, path, [record], path.parent, config=config)
    config["integrations"]["codebase_analysis"]["require_live_reconciliation"] = True
    with pytest.raises(NORMALIZE.AdapterError, match="NORMALIZED_CONTRACT_QUALIFIED_PACKET_INVALID"):
        NORMALIZE.verify_adapter_output(tmp_path, path, [record], path.parent, config=config)
    assert not path.exists()


def test_api_cli_are_read_only_and_share_the_same_report(tmp_path):
    from evidence_wiki import Workspace, cli, contract
    from evidence_wiki.errors import ConfigError, SourceError

    config, record, _folder = delivery(tmp_path, (FIXTURES / "native-v2-current.json").read_bytes())
    before = {str(p.relative_to(tmp_path)): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    with Workspace.open(tmp_path) as workspace:
        expected = workspace.normalize.validate_packet(SOURCE_ID)
        assert expected == INTAKE.inspect_packet(tmp_path, config, record)
        profiles = workspace.normalize.profiles()
        assert {**profiles, "profiles": profiles["profiles"][:1]} == INTAKE.profiles()
        assert [profile["name"] for profile in profiles["profiles"][1:]] == [
            "execution_evidence/v1", "market_evidence/v1",
        ]
        for command, report in [("profiles", profiles), ("packet", expected)]:
            args = ["normalize", command, "--target", str(tmp_path)]
            if command == "packet":
                args += ["--source-id", SOURCE_ID]
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                assert cli.main(args) == 0
            assert json.loads(output.getvalue()) == report
        with pytest.raises(SourceError):
            workspace.normalize.validate_packet("absent")
    with pytest.raises(ConfigError):
        workspace.normalize.validate_packet(SOURCE_ID)
    assert before == {str(p.relative_to(tmp_path)): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    assert contract()["intake_profiles"] == profiles
    assert "NORMALIZED_CONTRACT_QUALIFIED_PACKET_INVALID" in contract()["normalized_source_format"]["violation_codes"]
