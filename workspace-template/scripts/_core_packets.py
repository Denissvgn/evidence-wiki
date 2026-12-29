#!/usr/bin/env python3
"""The qualified-context packet delivery checks that need no workspace and no validator.

A packet delivery is a directory: an artifact manifest, the packet and the other files the
manifest lists. The checks here read only bytes a caller hands in: whether a delivery path is
portable, whether a JSON member is strict and bounded, and whether the manifest's provenance,
members, sizes and digests agree with the files. Capturing the directory stays in
`_qualified_packet`, and validating the packet itself is the pinned validator's work, which
`_packet_engine` supplies; nothing here imports either.

`VALIDATOR` names the default validator, the pinned `llm-wiki-engine` release, and
`SUPERSEDED_VALIDATORS` the identities recorded by earlier ones.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from _core_records import PACKET_PROFILE, IntakeInvalid

PROFILE = PACKET_PROFILE
# The identity of the default validator: `_packet_engine` pins this distribution and version, and a test
# keeps the two equal. When the pin changes, change this, and add the outgoing identity below.
VALIDATOR = "llm-wiki-engine/6.2.0:context-packet-validation/v1"
# Earlier validator generations. Snapshots that record one stay invalid; verification only names
# the cause once every other binding holds. Add the outgoing identity here when VALIDATOR changes.
SUPERSEDED_VALIDATORS = frozenset({
    "agent-wiki-cli/1.8.0:offline-validation-closure/v1",
    "agent-wiki-cli/4.0.0:offline-validation-closure/v1",
})
MANIFEST = "artifact-manifest.json"
MAX_FILES = 128
MAX_DEPTH = 64


def portable_path(value: Any) -> str:
    if not isinstance(value, str) or not value or len(value) > 4096:
        raise IntakeInvalid("unsafe_delivery_path")
    for part in value.split("/"):
        if (not part or part.startswith(".") or part.endswith((".", " "))
                or any(character in part for character in '\\:<>"|?*')
                or any(ord(character) < 32 or ord(character) == 127 for character in part)):
            raise IntakeInvalid("unsafe_delivery_path")
        if re.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", part):
            raise IntakeInvalid("unsafe_delivery_path")
    return value


def strict_json(data: bytes) -> Any:
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise IntakeInvalid("duplicate_delivery_key")
            result[key] = value
        return result

    def nonfinite(_value):
        raise IntakeInvalid("nonfinite_delivery_number")

    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=pairs, parse_constant=nonfinite)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise IntakeInvalid("invalid_delivery_json") from exc
    pending = [(value, 0)]
    count = 0
    while pending:
        item, depth = pending.pop()
        count += 1
        if count > 250_000 or depth > MAX_DEPTH:
            raise IntakeInvalid("delivery_json_bound_exceeded")
        if isinstance(item, dict):
            pending.extend((child, depth + 1) for child in item.values())
        elif isinstance(item, list):
            pending.extend((child, depth + 1) for child in item)
    return value


def validate_delivery(files: dict[str, bytes], source_id: str) -> tuple[dict[str, Any], str]:
    """Check the manifest, stated provenance and file digests of a packet delivery.

    Returns the manifest and the path of the packet. Does not validate the packet or test what the provenance
    states. Raises ``IntakeInvalid``.
    """
    if MANIFEST not in files:
        raise IntakeInvalid("delivery_manifest_missing")
    manifest = strict_json(files[MANIFEST])
    if (not isinstance(manifest, dict) or manifest.get("schema_version") != "1"
            or manifest.get("artifact_kind") != "codebase_evidence" or manifest.get("source_id") != source_id
            or manifest.get("intake_profile") != PROFILE):
        raise IntakeInvalid("delivery_manifest_invalid")
    producer = manifest.get("producer")
    invocation = manifest.get("invocation")
    if (not isinstance(manifest.get("generated_at"), str) or not manifest["generated_at"].strip()
            or not isinstance(producer, dict)
            or not all(isinstance(producer.get(key), str) and producer[key].strip() for key in ("name", "version"))
            or not isinstance(invocation, dict) or invocation.get("executed_by") != "external_worker"
            or not isinstance(invocation.get("argv"), list) or not invocation["argv"]
            or not all(isinstance(item, str) and item.strip() for item in invocation["argv"])
            or any(invocation.get(key) is not False for key in ("plugins_enabled", "hooks_enabled", "network_access"))):
        raise IntakeInvalid("delivery_provenance_invalid")
    declared = manifest.get("files")
    if not isinstance(declared, list) or not 1 <= len(declared) <= MAX_FILES:
        raise IntakeInvalid("delivery_members_invalid")
    paths = set()
    for item in declared:
        if not isinstance(item, dict):
            raise IntakeInvalid("delivery_members_invalid")
        path = portable_path(item.get("path"))
        if path == MANIFEST or path in paths or path not in files:
            raise IntakeInvalid("delivery_members_mismatch")
        paths.add(path)
        if (type(item.get("size_bytes")) is not int or item["size_bytes"] != len(files[path])
                or item.get("sha256") != hashlib.sha256(files[path]).hexdigest()):
            raise IntakeInvalid("delivery_checksum_mismatch")
    if paths != set(files) - {MANIFEST}:
        raise IntakeInvalid("delivery_members_mismatch")
    packet_path = portable_path(manifest.get("packet_path"))
    if packet_path not in paths:
        raise IntakeInvalid("delivery_packet_missing")
    return manifest, packet_path
