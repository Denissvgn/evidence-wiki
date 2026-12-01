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
validator is imported, the package the import system resolves must therefore be the directory the
distribution's own RECORD names, every importable file in it must have a RECORD hash, and every file
RECORD lists for the package must still have that hash. The package must be installed as ordinary
files (symbolic links included); a zipped installation cannot be checked and is refused.

The bindings verified when the engine is first imported are kept on the imported package module, so
later calls report those bindings, or refuse when the files no longer match them, rather than bind
files the running code was not loaded from. The same bindings are the engine part of the snapshot
and temporal implementation identities.

Limits: forged RECORD files, code changed in memory or by import hooks, and bytecode caches are not
checked. A file changed between a check and an import that follows it, such as a module the validator
imports lazily during that validation, runs before the next call refuses it. If another component
imported the engine before the first check here and the files were replaced in between, the first
check binds the bytes on disk, not the bytes that component loaded.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import importlib
import importlib.machinery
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
                       f"{ENGINE_PACKAGE} is imported instead of the installed one, the package is zipped, or the "
                       "installed files were changed, remove that copy or reinstall it as ordinary files with "
                       "--force-reinstall, then restart the process")
# Why imported code was refused as not the pinned distribution's recorded code.
NOT_RECORDED = f"the {ENGINE_PACKAGE} package that would be imported is not the one the installed distribution records"
NOT_FILES = f"the {ENGINE_DISTRIBUTION} distribution is not installed as ordinary files"
UNRECORDED = "installed package files are missing from, or differ from, the distribution's RECORD"
RESTART = ("installed package files changed after this process imported the validator; "
           "restart the process to validate with the installed files")
UNBOUND = ("engine modules are loaded without the package module that holds their verified files; "
           "restart the process to validate with the installed files")
# What fixes each kind of refusal; None means reinstalling the pinned distribution as ordinary files.
RESTART_REMEDY = "Restart the process, so that it imports the installed validator files."
IMPORT_REMEDY = ("Fix the import error named above in the interpreter's environment, such as a module that shadows "
                 "a standard-library module the validator imports; the installed validator files match their records.")
READ_REMEDY = "Make the installed validator files readable by the user that runs the scripts."
# Where the import-time bindings live: an attribute of the imported package module, so they last exactly
# as long as the code they describe and are shared by every generation of this script module.
BINDING_ATTRIBUTE = "__evidence_wiki_verified_files__"
# RECORD algorithms accepted for a file hash; anything else cannot be checked here and is refused.
RECORD_HASHES = frozenset({"sha256", "sha384", "sha512", "sha3_256", "sha3_384", "sha3_512", "blake2b", "blake2s"})
IMPORTABLE_SUFFIXES = tuple(importlib.machinery.all_suffixes())
# What `importlib.metadata` treats as an absent RECORD rather than an unreadable one.
ABSENT_RECORD_ERRORS = (FileNotFoundError, IsADirectoryError, NotADirectoryError, PermissionError)
# Raised by a distribution or package that is not laid out as ordinary files, or by unreadable records.
LOCATING_ERRORS = (OSError, TypeError, ValueError, AttributeError, LookupError, UnicodeError, csv.Error)


class PacketValidatorUnavailable(ValueError):
    """The pinned validator is not usable in this interpreter; the message is the stable reason.

    `detail` says why, for a person; it is never part of the reason.
    """

    def __init__(self, reason: str, installed: str | None = None, detail: str | None = None,
                 remedy: str | None = None):
        super().__init__(reason)
        self.installed = installed
        self.detail = detail
        self.remedy = remedy


class PacketInvalid(ValueError):
    """The pinned validator rejected the packet; `code` is the validator's stable error code."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _code_mismatch(detail: str, remedy: str | None = None) -> PacketValidatorUnavailable:
    return PacketValidatorUnavailable("packet_validator_code_mismatch", ENGINE_VERSION, detail, remedy)


def _failure(what: str, exc: BaseException) -> str:
    """Name the exception itself, so the detail says what actually went wrong."""
    return f"{what}: {type(exc).__name__}: {exc}"


def _unreadable(exc: OSError) -> PacketValidatorUnavailable:
    return _code_mismatch(_failure("installed validator files could not be read", exc), READ_REMEDY)


def _within(root: str, location: str, resolved: dict[str, str] | None = None) -> str | None:
    """The package-relative path of `location`, resolving its directory only, or None outside `root`.

    Only the directory is resolved: an installer may link each file elsewhere (uv's symlink mode does),
    and the import system names the link, not its target. The bytes read through the link are hashed.
    `resolved` remembers resolved directories within one check only.
    """
    parent = os.path.dirname(location)
    if resolved is None:
        directory = os.path.realpath(parent)
    elif (directory := resolved.get(parent)) is None:
        directory = resolved[parent] = os.path.realpath(parent)
    if directory != root and not directory.startswith(root + os.sep):
        return None
    relative = os.path.relpath(os.path.join(directory, os.path.basename(location)), root)
    return ENGINE_PACKAGE + "/" + relative.replace(os.sep, "/")


def _package_root(distribution: Any) -> str:
    """The resolved package directory, after checking that the import system resolves this very package."""
    try:
        spec = importlib.util.find_spec(ENGINE_PACKAGE)
    except (ImportError, ValueError, AttributeError, TypeError) as exc:
        raise _code_mismatch(NOT_RECORDED) from exc
    if spec is None:
        raise PacketValidatorUnavailable("packet_validator_missing")
    try:
        root = os.path.realpath(os.fspath(distribution.locate_file(ENGINE_PACKAGE)))
        if not os.path.isdir(root):
            raise NotADirectoryError(root)
    except LOCATING_ERRORS as exc:
        raise _code_mismatch(NOT_FILES) from exc
    origin, locations = spec.origin, list(spec.submodule_search_locations or ())
    if (not isinstance(origin, str) or os.path.basename(origin) != "__init__.py"
            or _within(root, origin) != ENGINE_PACKAGE + "/__init__.py"
            or not all(isinstance(location, str) for location in locations)
            or [os.path.realpath(location) for location in locations] != [root]):
        raise _code_mismatch(NOT_RECORDED)
    return root


def _record_text(distribution: Any) -> str | None:
    """RECORD decoded as UTF-8, or None when it is absent, as `Distribution.read_text` reports it.

    `read_text` cannot be told its encoding, so the file is read as bytes from the metadata directory
    that `importlib.metadata.PathDistribution` holds. Where an interpreter does not expose that
    directory, the RECORD entry the distribution lists for itself is located instead. A distribution
    whose RECORD is not a file is not ordinary files.
    """
    directory = getattr(distribution, "_path", None)
    if directory is None:
        record = next((entry for entry in distribution.files or ()
                       if entry.name == "RECORD" and entry.parent.name.endswith(".dist-info")), None)
        if record is None:
            return None
        directory = os.path.dirname(os.fspath(record.locate()))
    try:
        path = os.path.join(os.fspath(directory), "RECORD")
    except TypeError as exc:
        raise _code_mismatch(NOT_FILES) from exc
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except ABSENT_RECORD_ERRORS:
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _code_mismatch(UNRECORDED) from exc


def _recorded_rows(distribution: Any) -> dict[str, tuple[str, str, str]]:
    """Every hashed package file RECORD lists: path -> (algorithm, digest, size)."""
    try:
        text = _record_text(distribution)
    except OSError as exc:
        raise _unreadable(exc) from exc
    if text is None:
        raise _code_mismatch(UNRECORDED)
    expected = {}
    for row in csv.reader(text.splitlines()):
        if not row:
            continue  # a blank line carries no record
        if len(row) != 3:
            raise _code_mismatch(UNRECORDED)
        path, digest, size = row
        if not path.startswith(ENGINE_PACKAGE + "/"):
            continue  # the distribution's metadata, which is not imported
        parts = PurePosixPath(path).parts
        if ".." in parts or "." in parts:
            raise _code_mismatch(UNRECORDED)
        if not digest:
            if "__pycache__" in parts:
                continue  # bytecode an installer wrote, which RECORD cannot hash in advance
            raise _code_mismatch(UNRECORDED)
        algorithm, separator, value = digest.partition("=")
        if not separator or algorithm not in RECORD_HASHES:
            raise _code_mismatch(UNRECORDED)
        expected[str(PurePosixPath(*parts))] = (algorithm, value, size)
    return expected


def _unrecorded_walk_error(error: OSError) -> None:
    raise error


def _verified_files(distribution: Any, root: str) -> dict[str, dict[str, Any]]:
    """Hash every recorded package file afresh; refuse an importable file that RECORD does not hash."""
    expected = _recorded_rows(distribution)
    resolved: dict[str, str] = {}
    for directory, directories, names in os.walk(root, onerror=_unrecorded_walk_error):
        if any(os.path.islink(os.path.join(directory, name)) for name in directories):
            raise _code_mismatch(UNRECORDED)  # a linked subpackage would load from outside the package
        directories[:] = [name for name in directories if name != "__pycache__"]
        for name in names:
            if name.endswith(IMPORTABLE_SUFFIXES) and _within(root, os.path.join(directory, name), resolved) not in expected:
                raise _code_mismatch(UNRECORDED)
    files = {}
    for path, (algorithm, value, size) in sorted(expected.items()):
        try:
            with open(os.path.join(root, *PurePosixPath(path).parts[1:]), "rb") as handle:
                data = handle.read()
        except FileNotFoundError as exc:
            raise _code_mismatch(UNRECORDED) from exc
        except OSError as exc:
            raise _unreadable(exc) from exc
        sha256 = hashlib.sha256(data).digest()
        digest = sha256 if algorithm == "sha256" else hashlib.new(algorithm, data).digest()
        if base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii") != value or (size and size != str(len(data))):
            raise _code_mismatch(UNRECORDED)
        files[path] = {"content_hash": "sha256:" + sha256.hex(), "size_bytes": len(data)}
    if ENGINE_PACKAGE + "/__init__.py" not in files:
        raise _code_mismatch(UNRECORDED)
    return files


def _check_loaded(root: str, files: dict[str, dict[str, Any]]) -> None:
    """Every engine module already imported must come from a file the distribution records."""
    resolved: dict[str, str] = {}
    for name, module in list(sys.modules.items()):
        if module is None or (name != ENGINE_PACKAGE and not name.startswith(ENGINE_PACKAGE + ".")):
            continue
        location = getattr(module, "__file__", None)
        if not isinstance(location, str) or _within(root, location, resolved) not in files:
            raise _code_mismatch(NOT_RECORDED)
        if name == ENGINE_PACKAGE:
            locations = list(getattr(module, "__path__", ()))
            if not all(isinstance(item, str) for item in locations) or [os.path.realpath(item) for item in locations] != [root]:
                raise _code_mismatch(NOT_RECORDED)


def _check_bound(files: dict[str, dict[str, Any]]) -> Any:
    """Refuse when loaded engine code is not bound to exactly these verified files; return the package module.

    Loaded submodules whose package module is gone from `sys.modules` lost their binding with it, so
    nothing shows which bytes they were loaded from.
    """
    package = sys.modules.get(ENGINE_PACKAGE)
    if package is None:
        if any(module is not None for name, module in list(sys.modules.items()) if name.startswith(ENGINE_PACKAGE + ".")):
            raise _code_mismatch(UNBOUND, RESTART_REMEDY)
        return None
    bound = getattr(package, BINDING_ATTRIBUTE, None)
    if bound is not None and bound != files:
        raise _code_mismatch(RESTART, RESTART_REMEDY)
    return package


def _verified_engine() -> tuple[Any, dict[str, dict[str, Any]]]:
    """Import the validator only after its code is shown to be the pinned distribution's recorded code."""
    try:
        installed = importlib.metadata.version(ENGINE_DISTRIBUTION)
        distribution = importlib.metadata.distribution(ENGINE_DISTRIBUTION)
    except importlib.metadata.PackageNotFoundError as exc:
        raise PacketValidatorUnavailable("packet_validator_missing") from exc
    if installed != ENGINE_VERSION:
        raise PacketValidatorUnavailable("packet_validator_version_mismatch", installed)
    root = _package_root(distribution)
    try:
        files = _verified_files(distribution, root)
        _check_loaded(root, files)
    except PacketValidatorUnavailable:
        raise
    except OSError as exc:
        raise _unreadable(exc) from exc
    except LOCATING_ERRORS as exc:
        raise _code_mismatch(_failure(UNRECORDED, exc)) from exc
    _check_bound(files)
    try:
        module = importlib.import_module(ENGINE_MODULE)
    except ImportError as exc:
        if exc.name in (ENGINE_PACKAGE, ENGINE_MODULE):
            raise PacketValidatorUnavailable("packet_validator_missing") from exc
        raise _code_mismatch(_failure("the verified package could not be imported", exc), IMPORT_REMEDY) from exc
    except Exception as exc:  # the verified files are intact, but something else broke their import
        raise _code_mismatch(_failure("the verified package could not be imported", exc), IMPORT_REMEDY) from exc
    try:
        _check_loaded(root, files)
    except PacketValidatorUnavailable:
        raise
    except LOCATING_ERRORS as exc:
        raise _code_mismatch(_failure(NOT_RECORDED, exc)) from exc
    package = _check_bound(files)
    if package is not None and getattr(package, BINDING_ATTRIBUTE, None) is None:
        # First verified import in this process: these are the bytes the loaded code was checked against.
        setattr(package, BINDING_ATTRIBUTE, {path: dict(binding) for path, binding in files.items()})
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
