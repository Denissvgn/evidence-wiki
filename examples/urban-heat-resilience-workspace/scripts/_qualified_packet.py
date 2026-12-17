#!/usr/bin/env python3
"""Opt-in, offline intake of original qualified-context packet bytes.

Delivery hashes bind deposited files. Native validation checks the producer's
canonical envelope and internal qualifications. Neither authenticates a worker
nor reconciles its source observations with a live checkout.
"""

from __future__ import annotations

import hashlib
import stat
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import _core_packets
import _core_records
from _evidence_revision import observation, read_observed_file
from _native_fs import os
from _normalized_contract import safe_source_id
from _packet_engine import (
    ENGINE_DISTRIBUTION,
    ENGINE_VERSION,
    INSTALL_REMEDIATION,
    PacketInvalid,
    PacketValidatorUnavailable,
    validate_context_packet,
)
from _script_errors import ScriptRefusal
from _workspace_module_loader import load_workspace_module

PROFILE = _core_records.PACKET_PROFILE
VALIDATOR = _core_packets.VALIDATOR
SUPERSEDED_VALIDATORS = _core_packets.SUPERSEDED_VALIDATORS
MANIFEST = _core_packets.MANIFEST
MAX_FILES = _core_packets.MAX_FILES
MAX_ENTRIES = 512
MAX_BYTES = 16 * 1024 * 1024
MAX_DEPTH = _core_packets.MAX_DEPTH


IntakeInvalid = _core_records.IntakeInvalid


def profiles() -> dict[str, Any]:
    return {
        "schema_version": "evidence-intake-profiles/v1",
        "profiles": [{"name": PROFILE, "validator": VALIDATOR,
                      "packet_schemas": ["llm-wiki-qualified-context-packet/v1", "llm-wiki-qualified-context-packet/v2"],
                      "network_io_executed": False, "producer_execution": False,
                      "live_reconciliation": "unsupported", "worker_authentication": "not_established",
                      "max_files": MAX_FILES, "max_entries": MAX_ENTRIES, "max_bytes": MAX_BYTES}],
    }


profile_for = _core_records.packet_profile_for
portable_path = _core_packets.portable_path
strict_json = _core_packets.strict_json
validate_delivery = _core_packets.validate_delivery


def artifact_relative(config: dict[str, Any], record: dict[str, Any]) -> str:
    integrations = config.get("integrations") or {}
    settings = integrations.get("codebase_analysis") or {} if isinstance(integrations, dict) else {}
    settings = settings if isinstance(settings, dict) else {}
    output = portable_path(settings.get("output_dir", "sources/code_wikis"))
    if not output.startswith("sources/"):
        raise IntakeInvalid("unsafe_delivery_path")
    expected = portable_path(f"{output}/{safe_source_id(record['id'])}")
    metadata = record.get("metadata") or {}
    if isinstance(metadata, dict) and metadata.get("codebase_output_dir", expected) != expected:
        raise IntakeInvalid("delivery_directory_mismatch")
    return expected


@contextmanager
def open_directory(root: Path, relative: str):
    if os.open not in os.supports_dir_fd or os.scandir not in os.supports_fd or not hasattr(os, "O_NOFOLLOW"):
        raise IntakeInvalid("delivery_capture_unsupported")
    descriptors = []
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        current = os.open(root, flags)
        descriptors.append(current)
        for part in portable_path(relative).split("/"):
            current = os.open(part, flags, dir_fd=current)
            descriptors.append(current)
        yield current
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)


def observe_delivery(root: Path, relative: str) -> dict[str, tuple[int, ...]]:
    """Bound membership before sorting, traversing only anchored directory descriptors."""
    observed = {}
    entries_seen = 0
    files_seen = 0
    bytes_seen = 0

    def visit(descriptor: int, prefix: str, depth: int) -> None:
        nonlocal entries_seen, files_seen, bytes_seen
        if depth > MAX_DEPTH:
            raise IntakeInvalid("delivery_bound_exceeded")
        observed[prefix] = observation(os.fstat(descriptor))
        with os.scandir(descriptor) as entries:
            names = []
            for entry in entries:
                entries_seen += 1
                if entries_seen > MAX_ENTRIES:
                    raise IntakeInvalid("delivery_bound_exceeded")
                names.append(entry.name)
        folded = set()
        for name in sorted(names):
            portable_path(name)
            if name.casefold() in folded:
                raise IntakeInvalid("delivery_path_collision")
            folded.add(name.casefold())
            path = f"{prefix}/{name}"
            info = os.stat(name, dir_fd=descriptor, follow_symlinks=False)
            if stat.S_ISDIR(info.st_mode):
                child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
                try:
                    if observation(os.fstat(child)) != observation(info):
                        raise IntakeInvalid("delivery_changed")
                    visit(child, path, depth + 1)
                finally:
                    os.close(child)
            elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and Path(name).suffix.lower() in {".json", ".md", ".txt"}:
                files_seen += 1
                bytes_seen += info.st_size
                if files_seen > MAX_FILES + 1 or bytes_seen > MAX_BYTES:
                    raise IntakeInvalid("delivery_bound_exceeded")
                observed[path] = observation(info)
            else:
                raise IntakeInvalid("unsafe_delivery_entry")

    with open_directory(root, relative) as descriptor:
        visit(descriptor, relative, 0)
    return observed


def capture_delivery(root: Path, relative: str) -> dict[str, bytes]:
    """Capture one bounded directory generation; never reopen members for rendering."""
    for _attempt in range(3):
        try:
            before = observe_delivery(root, relative)
            files = {name[len(relative) + 1:]: read_observed_file(root, name, identity)
                     for name, identity in before.items() if stat.S_ISREG(identity[2])}
            if before == observe_delivery(root, relative):
                return files
        except ScriptRefusal as exc:
            if exc.error_code != "EVIDENCE_REVISION_CHANGED":
                raise IntakeInvalid("delivery_capture_refused") from exc
    raise IntakeInvalid("delivery_changed")


def validator_refusal(exc: PacketValidatorUnavailable) -> ScriptRefusal:
    """An unavailable validator is a refused environment, never a property of the packet."""
    reason = str(exc)
    found = f"; version {exc.installed} is installed" if exc.installed else ""
    why = f": {exc.detail}" if getattr(exc, "detail", None) else ""
    return ScriptRefusal(
        "PACKET_VALIDATOR_UNAVAILABLE",
        f"The pinned packet validator {ENGINE_DISTRIBUTION}=={ENGINE_VERSION} is not usable ({reason}{found}){why}.",
        exit_code=2, recoverable=True, details={"reason": reason},
        remediation=getattr(exc, "remedy", None) or INSTALL_REMEDIATION)


def inspect_packet(root: Path, config: dict[str, Any], record: dict[str, Any]) -> dict[str, Any]:
    """Validate the original bytes and preserve every qualification in a loss-explicit view.

    Raises PacketValidatorUnavailable, rather than reporting an invalid packet, when the pinned validator
    is not installed: that is the environment's state and must not be recorded as the packet's.
    """
    usage = load_workspace_module(Path(__file__).resolve().parent, "_usage_gate")
    EvidenceInvalid = usage.EvidenceInvalid

    report: dict[str, Any] = {
        "profile": PROFILE, "validator": VALIDATOR, "source_id": record.get("id"), "valid": False,
        "delivery_integrity": "not_validated", "native_validation": None,
        "host_reconciliation": {"state": "unevaluated", "reason": "no-live-source-or-trusted-reconciliation"},
        "worker_authentication": "not_established", "network_io_executed": False,
    }
    try:
        if profile_for(config, record) != PROFILE:
            raise IntakeInvalid("intake_profile_not_enabled")
        raw_intake = (record.get("metadata") or {}).get("codebase_intake")
        if isinstance(raw_intake, dict) and raw_intake.get("bounded") is False:
            raise IntakeInvalid("raw_snapshot_bound_exceeded")
        relative = artifact_relative(config, record)
        files = usage.original_artifacts(root, config, record)
        if files is None:
            files = capture_delivery(root, relative)
        manifest, packet_path = validate_delivery(files, record["id"])
        report["delivery_integrity"] = "valid"
        report["delivery_manifest"] = {"path": f"{relative}/{MANIFEST}", "sha256": hashlib.sha256(files[MANIFEST]).hexdigest(), "provenance": manifest}
        data = files[packet_path]
        report["original"] = {"path": f"{relative}/{packet_path}", "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        validation = validate_context_packet(data)
        payload = validation.packet.to_payload()
        omitted = []
        if "content" in payload["response"]:
            del payload["response"]["content"]
            omitted.append("/response/content")
        report.update(valid=True, native_validation=validation.to_payload(), packet_id=validation.packet_id,
                      qualifications=payload, omitted_fields=omitted)
        settings = (config.get("integrations") or {}).get("codebase_analysis") or {}
        required = settings.get("require_live_reconciliation", False)
        if type(required) is not bool:
            raise IntakeInvalid("invalid_live_reconciliation_policy")
        report["policy_satisfied"] = not required
        report["policy_reason"] = "live_reconciliation_required" if required else "structural_intake_accepted"
    except PacketInvalid as exc:
        report["reason"] = exc.code
    except (IntakeInvalid, EvidenceInvalid) as exc:
        report["valid"] = False
        report["reason"] = str(exc)
    except (OSError, KeyError, TypeError, AttributeError, UnicodeError, RecursionError):
        report["valid"] = False
        report["reason"] = "delivery_unreadable_or_invalid"
    return report


def normalized_issues(root: Path | None, config: dict[str, Any], record: dict[str, Any], normalized: dict[str, Any]) -> list[str]:
    """Recheck original evidence for both native and external normalized records."""
    try:
        if profile_for(config, record, normalized) is None:
            return []
    except IntakeInvalid as exc:
        return [str(exc)]
    if root is None:
        return ["packet_original_context_required"]
    try:
        report = inspect_packet(root, config, record)
    except PacketValidatorUnavailable as exc:
        return [str(exc)]
    if report != normalized.get("qualified_context"):
        return ["packet_normalized_binding_mismatch"]
    if not report["valid"]:
        return [report.get("reason", "native_packet_invalid")]
    if not report["policy_satisfied"]:
        return [report["policy_reason"]]
    return []
