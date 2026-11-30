#!/usr/bin/env python3
"""The pinned packet validator, supplied by the published `llm-wiki-engine` distribution.

The distribution is pinned to one exact version and imported only when a packet is validated. Many
scripts import the modules that validate packets for other purposes, so the import and the checks
are deferred to validation time: every script stays importable without the package, and a missing,
different or substituted installation refuses with a stable reason instead of an import traceback.
This module deliberately imports no sibling script, so `doctor.py` can report on the package even in
an environment where other scripts cannot be imported.

Installed metadata alone does not identify the code that runs: a copy of the package earlier on
`sys.path` is imported while the metadata still describes the installed distribution. Before the
validator is imported, the package the import system resolves must therefore be the one at the
location the distribution's own RECORD names, and every file RECORD lists for the package must
still have its recorded hash. The same verified file bindings are the engine part of the snapshot
and temporal implementation identities.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import importlib
import importlib.metadata
import importlib.util
import os
import sys
from pathlib import PurePosixPath
from typing import Any

ENGINE_DISTRIBUTION = "llm-wiki-engine"
ENGINE_PACKAGE = "llm_wiki_engine"
ENGINE_MODULE = "llm_wiki_engine.context_packet"
ENGINE_VERSION = "6.2.0"
# The stable reasons for an unusable installation. They describe the interpreter, never a packet.
UNAVAILABLE_REASONS = frozenset({
    "packet_validator_missing",
    "packet_validator_version_mismatch",
    "packet_validator_code_mismatch",
})
INSTALL_REMEDIATION = ("Install the pinned validator in the interpreter that runs the scripts: "
                       f"python3 -m pip install {ENGINE_DISTRIBUTION}=={ENGINE_VERSION}; if another copy of "
                       f"{ENGINE_PACKAGE} is imported instead of the installed one, or the installed files were "
                       "changed, remove that copy or reinstall with --force-reinstall")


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


def _code_mismatch() -> PacketValidatorUnavailable:
    return PacketValidatorUnavailable("packet_validator_code_mismatch", ENGINE_VERSION)


def _recorded_package(distribution: Any) -> tuple[str, dict[str, dict[str, Any]]]:
    """Check the resolvable package against the distribution's RECORD; return its root and file bindings.

    Every call reads the bytes afresh. Nothing is remembered between calls, so a changed file is seen
    by the next call, exactly as the script bindings of the implementation identities are.
    """
    try:
        spec = importlib.util.find_spec(ENGINE_PACKAGE)
    except (ImportError, ValueError) as exc:
        raise _code_mismatch() from exc
    if spec is None:
        raise PacketValidatorUnavailable("packet_validator_missing")
    try:
        record = distribution.read_text("RECORD")
        rows = list(csv.reader(record.splitlines())) if record is not None else None
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise _code_mismatch() from exc
    if spec.origin is None or rows is None:
        raise _code_mismatch()
    root = os.path.realpath(os.fspath(distribution.locate_file(ENGINE_PACKAGE)))
    locations = [os.path.realpath(location) for location in spec.submodule_search_locations or ()]
    if os.path.realpath(spec.origin) != os.path.join(root, "__init__.py") or locations != [root]:
        raise _code_mismatch()
    files: dict[str, dict[str, Any]] = {}
    for row in rows:
        if len(row) != 3 or not row[0].startswith(ENGINE_PACKAGE + "/") or not row[1]:
            continue  # other distribution files, and bytecode that RECORD lists without a hash
        path = PurePosixPath(row[0])
        algorithm, _, expected = row[1].partition("=")
        if ".." in path.parts or algorithm not in hashlib.algorithms_guaranteed:
            raise _code_mismatch()
        try:
            with open(os.path.join(root, *path.parts[1:]), "rb") as handle:
                data = handle.read()
        except OSError as exc:
            raise _code_mismatch() from exc
        sha256 = hashlib.sha256(data).digest()
        digest = sha256 if algorithm == "sha256" else hashlib.new(algorithm, data).digest()
        if (base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii") != expected
                or (row[2] and row[2] != str(len(data)))):
            raise _code_mismatch()
        files[str(path)] = {"content_hash": "sha256:" + sha256.hex(), "size_bytes": len(data)}
    if ENGINE_PACKAGE + "/__init__.py" not in files:
        raise _code_mismatch()
    return root, files


def _check_loaded(root: str, files: dict[str, dict[str, Any]]) -> None:
    """Every engine module already imported must come from a file the distribution records."""
    prefix = root + os.sep
    for name, module in list(sys.modules.items()):
        if module is None or (name != ENGINE_PACKAGE and not name.startswith(ENGINE_PACKAGE + ".")):
            continue
        location = getattr(module, "__file__", None)
        path = os.path.realpath(location) if isinstance(location, str) else ""
        if not path.startswith(prefix) or ENGINE_PACKAGE + "/" + path[len(prefix):].replace(os.sep, "/") not in files:
            raise _code_mismatch()
        if name == ENGINE_PACKAGE and [os.path.realpath(item) for item in getattr(module, "__path__", ())] != [root]:
            raise _code_mismatch()


def _verified_engine() -> tuple[Any, dict[str, dict[str, Any]]]:
    """Import the validator only after its code is shown to be the pinned distribution's recorded code."""
    try:
        installed = importlib.metadata.version(ENGINE_DISTRIBUTION)
        distribution = importlib.metadata.distribution(ENGINE_DISTRIBUTION)
    except importlib.metadata.PackageNotFoundError as exc:
        raise PacketValidatorUnavailable("packet_validator_missing") from exc
    if installed != ENGINE_VERSION:
        raise PacketValidatorUnavailable("packet_validator_version_mismatch", installed)
    root, files = _recorded_package(distribution)
    _check_loaded(root, files)
    try:
        module = importlib.import_module(ENGINE_MODULE)
    except ImportError as exc:
        raise PacketValidatorUnavailable("packet_validator_missing") from exc
    _check_loaded(root, files)
    return module, files


def packet_validator() -> Any:
    """Return the validator module, or refuse when the pinned distribution's code is not what is imported."""
    return _verified_engine()[0]


def engine_identity() -> dict[str, Any]:
    """The validator part of an implementation identity: every recorded package file, or why there is none.

    It never raises for an unusable installation, so identities stay computable for work without packets.
    The unavailable form carries no file bindings, so it can never equal an identity of a usable installation.
    """
    try:
        _module, files = _verified_engine()
    except PacketValidatorUnavailable as exc:
        return {"distribution": ENGINE_DISTRIBUTION, "pinned": ENGINE_VERSION, "unavailable": str(exc),
                "installed": exc.installed}
    return {"distribution": ENGINE_DISTRIBUTION, "pinned": ENGINE_VERSION, "version": ENGINE_VERSION, "files": files}


def validate_context_packet(data: bytes) -> Any:
    """Validate original packet bytes with the pinned validator; its rejections become PacketInvalid."""
    module = packet_validator()
    try:
        return module.validate_context_packet(data)
    except module.ContextPacketError as exc:
        raise PacketInvalid(getattr(exc, "code", "native_packet_invalid")) from exc
