#!/usr/bin/env python3
"""Bounded original-byte closures checked from bytes a caller hands in.

An evidence record's artifacts are a closure: the record file and the members it declares, each
bound by path, size and digest. The checks here read only those bytes: whether an artifact path is
portable, whether the closure stays inside its file, entry, depth and byte bounds, whether the
declared members match the files exactly, and the closure's content identity. Observing and
capturing a closure from a workspace directory stays in `_record_artifacts`.
"""

from __future__ import annotations

import hashlib
from typing import Any

from _core_bounds import EvidenceInvalid, bounded_list, digest, exact_object
from _core_canonical import content_id
from _core_packets import portable_path, strict_json
from _core_records import IntakeInvalid

MAX_FILES = 256
MAX_ENTRIES = 512
MAX_BYTES = 64 * 1024 * 1024
MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_DEPTH = 32


def artifact_path(value: Any) -> str:
    try:
        return portable_path(value)
    except IntakeInvalid as exc:
        raise EvidenceInvalid("unsafe_artifact_path") from exc


def file_binding(data: bytes) -> dict[str, Any]:
    """The SHA-256 and the size of some bytes, as a declared member states them."""
    return {"content_hash": "sha256:" + hashlib.sha256(data).hexdigest(), "size_bytes": len(data)}


def closure_identity(files: dict[str, bytes]) -> str:
    """One identifier for a set of files, from their paths and bytes. Checks neither the paths nor any limit."""
    return content_id("evidence-artifact-closure/v1", {path: file_binding(data) for path, data in sorted(files.items())})


def json_document(data: bytes) -> dict[str, Any]:
    """Parse one JSON object, refusing duplicate keys, ``NaN``, ``Infinity``, deep nesting and too many values.

    Does not check the fields or the size of ``data``, and reads a number too large for a float, such as
    ``1e999``, as infinity. Raises ``EvidenceInvalid``.
    """
    try:
        result = strict_json(data)
    except ValueError as exc:
        raise EvidenceInvalid("invalid_evidence_json") from exc
    if not isinstance(result, dict):
        raise EvidenceInvalid("invalid_evidence_document")
    return result


def validate_file_bounds(files: dict[str, bytes]) -> None:
    """Apply the same closure limits to captured and caller-supplied bytes."""
    if not isinstance(files, dict) or not 1 <= len(files) <= MAX_FILES:
        raise EvidenceInvalid("artifact_bound_exceeded")
    total = 0
    entries: set[str] = set()
    folded: dict[str, str] = {}
    for path, data in files.items():
        parts = artifact_path(path).split("/")
        if len(parts) > MAX_DEPTH + 1 or not isinstance(data, bytes) or len(data) > MAX_FILE_BYTES:
            raise EvidenceInvalid("artifact_bound_exceeded")
        total += len(data)
        if total > MAX_BYTES:
            raise EvidenceInvalid("artifact_bound_exceeded")
        for end in range(1, len(parts) + 1):
            entry = "/".join(parts[:end])
            if entry.casefold() in folded and folded[entry.casefold()] != entry:
                raise EvidenceInvalid("artifact_path_collision")
            if end < len(parts) and entry in files:
                raise EvidenceInvalid("artifact_path_collision")
            entries.add(entry)
            folded[entry.casefold()] = entry
            if len(entries) > MAX_ENTRIES:
                raise EvidenceInvalid("artifact_bound_exceeded")


def validate_members(declared: Any, files: dict[str, bytes], record_name: str) -> dict[str, dict[str, Any]]:
    """Require the declared members and the record file to be exactly ``files``, each member as it was declared.

    Checks the digest, size and role of each member and the limits of ``validate_file_bounds``, and returns the
    members by path. Does not read the record. Raises ``EvidenceInvalid``, or ``TypeError`` where a list or an
    object stands in place of a text.
    """
    validate_file_bounds(files)
    members: dict[str, dict[str, Any]] = {}
    for member in bounded_list(declared, maximum=MAX_FILES - 1):
        exact_object(member, {"path", "content_hash", "size_bytes", "role"})
        path = artifact_path(member["path"])
        digest(member["content_hash"])
        if type(member["size_bytes"]) is not int or not 0 <= member["size_bytes"] <= MAX_FILE_BYTES:
            raise EvidenceInvalid("invalid_artifact_size")
        if member["role"] not in {"input", "patch", "environment", "dependency", "tool", "suite", "log", "output", "context", "context-packet", "provenance"}:
            raise EvidenceInvalid("invalid_artifact_role")
        if path == record_name or path in members or path not in files:
            raise EvidenceInvalid("artifact_membership_mismatch")
        if file_binding(files[path]) != {key: member[key] for key in ("content_hash", "size_bytes")}:
            raise EvidenceInvalid("artifact_content_mismatch")
        members[path] = member
    if set(files) != {record_name, *members}:
        raise EvidenceInvalid("artifact_closure_incomplete")
    return members
