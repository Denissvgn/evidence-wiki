#!/usr/bin/env python3
"""The pinned packet validator, supplied by the published `llm-wiki-engine` distribution.

The distribution is pinned to one exact version and imported only when a packet is validated. Many
scripts import the modules that validate packets for other purposes, so the import and the version
check are deferred to validation time: every script stays importable without the package, and a
missing or different installation refuses with a stable reason instead of an import traceback. This
module deliberately imports no sibling script, so `doctor.py` can report on the package even in an
environment where other scripts cannot be imported.
"""

from __future__ import annotations

import importlib
import importlib.metadata
from typing import Any

ENGINE_DISTRIBUTION = "llm-wiki-engine"
ENGINE_MODULE = "llm_wiki_engine.context_packet"
ENGINE_VERSION = "6.2.0"
# The stable reasons for an unusable installation. They describe the interpreter, never a packet.
UNAVAILABLE_REASONS = frozenset({"packet_validator_missing", "packet_validator_version_mismatch"})
INSTALL_REMEDIATION = ("Install the pinned validator in the interpreter that runs the scripts: "
                       f"python3 -m pip install {ENGINE_DISTRIBUTION}=={ENGINE_VERSION}")


class PacketValidatorUnavailable(ValueError):
    """The pinned validator is not installed in this interpreter; the message is the stable reason."""

    def __init__(self, reason: str, installed: str | None = None):
        super().__init__(reason)
        self.installed = installed


class PacketInvalid(ValueError):
    """The pinned validator rejected the packet; `code` is the validator's stable error code."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def packet_validator() -> Any:
    """Return the validator module, or refuse when the pinned distribution is not what is installed."""
    try:
        module = importlib.import_module(ENGINE_MODULE)
    except ImportError as exc:
        raise PacketValidatorUnavailable("packet_validator_missing") from exc
    try:
        installed = importlib.metadata.version(ENGINE_DISTRIBUTION)
    except importlib.metadata.PackageNotFoundError as exc:
        raise PacketValidatorUnavailable("packet_validator_missing") from exc
    if installed != ENGINE_VERSION:
        raise PacketValidatorUnavailable("packet_validator_version_mismatch", installed)
    return module


def validate_context_packet(data: bytes) -> Any:
    """Validate original packet bytes with the pinned validator; its rejections become PacketInvalid."""
    module = packet_validator()
    try:
        return module.validate_context_packet(data)
    except module.ContextPacketError as exc:
        raise PacketInvalid(getattr(exc, "code", "native_packet_invalid")) from exc
