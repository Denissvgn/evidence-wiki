#!/usr/bin/env python3
"""Bounded, byte-addressed workspace captures for local evidence operations.

Readers evaluate a private materialization of one validated capture. No script
from that materialization is executed. File and directory observations bracket
the read, including ctime/inode identity, so concurrent edits are retried rather
than splicing independently read inputs into a purported revision.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
import sys
import tempfile
from collections import OrderedDict
from collections.abc import Iterator, Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Any

import _core_canonical
from _script_errors import ScriptRefusal
from _workspace_module_loader import load_workspace_module

SCHEMA_VERSION = "evidence-workspace-revision/v1"
MAX_FILES = 10_000
MAX_ENTRIES = 20_000
MAX_BYTES = 256 * 1024 * 1024
MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_ATTEMPTS = 3
MAX_DEPTH = 64
MAX_PINNED_DIRECTORIES = 32
EXCLUDED_ROOTS = frozenset({".git", ".venv", ".pytest_cache", ".ruff_cache", ".mypy_cache"})
#: Files that record what was looked up elsewhere, or which searches were proposed and decided. They are no evidence:
#: no review, draft or session rests on them, so a new line makes none of those stale. Whoever uses a record reads it
#: where it is used.
LOOKUPS = frozenset({"sources/retractions.jsonl", "sources/discovery/search-proposals.jsonl"})
_UNPORTABLE_NAME = re.compile(r'[\\:<>"|?*\x00-\x1f]|[. ]\Z')

# The canonical JSON profile lives in _core_canonical. Callers keep importing it from here; the names are
# bound by assignment so they remain names this stem defines.
canonical_bytes = _core_canonical.canonical_bytes
content_id = _core_canonical.content_id


def refuse(code: str, message: str, **details: Any) -> ScriptRefusal:
    return ScriptRefusal(
        code,
        message,
        exit_code=2,
        recoverable=code == "EVIDENCE_REVISION_CHANGED",
        remediation=(
            "Retry after workspace writers finish."
            if code == "EVIDENCE_REVISION_CHANGED"
            else "Use a bounded workspace of local regular files and retry with its current revision."
        ),
        details=details,
    )


def observation(info: os.stat_result) -> tuple[int, ...]:
    result = (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    if hasattr(info, "native_change_time_ns"):
        result += (info.native_change_time_ns,)
    return result


def observe_tree(root: Path) -> dict[str, tuple[int, ...]]:
    """Record directory membership and regular file identities without following links."""
    result: dict[str, tuple[int, ...]] = {}
    pending = [(os.fspath(root), "", 0)]
    file_count = 0
    byte_count = 0
    entry_count = 0
    while pending:
        directory, prefix, depth = pending.pop()
        if depth > MAX_DEPTH:
            raise refuse("EVIDENCE_REVISION_LIMIT", "Workspace nesting exceeds the capture bound.", max_depth=MAX_DEPTH)
        directory_info = os.lstat(directory)
        if (not stat.S_ISDIR(directory_info.st_mode) or os.path.islink(directory)
                or getattr(directory_info, "st_file_attributes", 0) & 0x400):
            raise refuse("EVIDENCE_REVISION_UNSAFE", "Capture cannot traverse a linked directory.", path=prefix or ".")
        result[prefix or "."] = observation(directory_info)
        with os.scandir(directory) as entries:
            names = []
            for entry in entries:
                entry_count += 1
                if entry_count > MAX_ENTRIES:
                    raise refuse("EVIDENCE_REVISION_LIMIT", "Workspace has too many directory entries.", max_entries=MAX_ENTRIES)
                names.append(entry.name)
            names.sort()
        for name in names:
            relative = f"{prefix}/{name}" if prefix else name
            # An excluded ancestor is never queued, so only this name can exclude the entry.
            if name == "__pycache__" or (not prefix and name in EXCLUDED_ROOTS):
                continue
            if _UNPORTABLE_NAME.search(name):
                raise refuse("EVIDENCE_REVISION_UNSAFE", "Capture path is not portable.", path=relative)
            path = os.path.join(directory, name)
            info = os.lstat(path)
            if getattr(info, "st_file_attributes", 0) & 0x400:
                raise refuse("EVIDENCE_REVISION_UNSAFE", "Capture cannot traverse a reparse point.", path=relative)
            if stat.S_ISDIR(info.st_mode):
                pending.append((path, relative, depth + 1))
            elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                file_count += 1
                byte_count += info.st_size
                if file_count > MAX_FILES or byte_count > MAX_BYTES or info.st_size > MAX_FILE_BYTES:
                    raise refuse(
                        "EVIDENCE_REVISION_LIMIT", "Workspace exceeds the capture bound.",
                        max_files=MAX_FILES, max_bytes=MAX_BYTES, max_file_bytes=MAX_FILE_BYTES,
                    )
                result[relative] = observation(info)
            else:
                raise refuse("EVIDENCE_REVISION_UNSAFE", "Capture requires unlinked regular files.", path=relative)
    return result


class _DirectoryPins:
    """Bound directory handles to one captured tree, checking live identities."""

    def __init__(self, root: Path, before: dict[str, tuple[int, ...]]):
        self.root = root
        self.before = before
        self.handles: OrderedDict[str, int] = OrderedDict()
        self.closed = False
        self.root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            self._check(self.root_fd, ".")
        except BaseException as error:
            try:
                os.close(self.root_fd)
            except BaseException as cleanup:
                raise error from cleanup
            raise

    def _check(self, descriptor: int, relative: str) -> None:
        if self.closed or observation(os.fstat(descriptor)) != self.before[relative]:
            raise refuse("EVIDENCE_REVISION_CHANGED", "Workspace directory changed during capture.", path=relative)

    def parent(self, relative: str) -> int:
        self._check(self.root_fd, ".")
        if observation(self.root.lstat()) != self.before["."]:
            raise refuse("EVIDENCE_REVISION_CHANGED", "Workspace root path changed during capture.")
        if not relative:
            return self.root_fd
        current, prefix = self.root_fd, ""
        for part in relative.split("/"):
            prefix = f"{prefix}/{part}" if prefix else part
            if observation(os.stat(part, dir_fd=current, follow_symlinks=False)) != self.before[prefix]:
                raise refuse("EVIDENCE_REVISION_CHANGED", "Workspace directory entry changed during capture.", path=prefix)
            if prefix in self.handles:
                current = self.handles[prefix]
                self._check(current, prefix)
                self.handles.move_to_end(prefix)
                continue
            descriptor = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=current)
            try:
                self._check(descriptor, prefix)
                if len(self.handles) == MAX_PINNED_DIRECTORIES:
                    oldest, pinned = next(iter(self.handles.items()))
                    self._check(pinned, oldest)
                    del self.handles[oldest]
                    os.close(pinned)
                self.handles[prefix] = descriptor
            except BaseException as error:
                try:
                    os.close(descriptor)
                except BaseException as cleanup:
                    raise error from cleanup
                raise
            current = descriptor
        return current

    def verify(self) -> None:
        self._check(self.root_fd, ".")
        if observation(self.root.lstat()) != self.before["."]:
            raise refuse("EVIDENCE_REVISION_CHANGED", "Workspace root path changed during capture.")
        for relative, descriptor in self.handles.items():
            self._check(descriptor, relative)

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        descriptors = [*self.handles.values(), self.root_fd]
        self.handles.clear()
        error = None
        for descriptor in descriptors:
            try:
                os.close(descriptor)
            except BaseException as refused:
                if error is None:
                    error = refused
        if error is not None:
            raise error


def read_observed_file(root: Path, relative: str, expected: tuple[int, ...],
                       directories: _DirectoryPins | None = None) -> bytes:
    """Read through no-follow directory descriptors where the platform supports them."""
    if sys.platform == "win32":
        native = load_workspace_module(Path(__file__).resolve().parent, "_windows_files")
        try:
            return native.read_file(root, relative, expected, MAX_FILE_BYTES)
        except native.EvidenceInvalid as error:
            raise windows_refusal(error) from error
    if os.open not in os.supports_dir_fd or not hasattr(os, "O_NOFOLLOW"):
        raise refuse(
            "EVIDENCE_REVISION_UNSUPPORTED",
            "This platform lacks the no-follow descriptor operations required for a coherent capture.",
        )
    descriptors: list[int] = []
    try:
        if directories is not None:
            if directories.root != root or directories.before.get(relative) != expected:
                raise refuse("EVIDENCE_REVISION_CHANGED", "File is outside its captured directory pass.", path=relative)
            parent, _, name = relative.rpartition("/")
            current = directories.parent(parent)
        else:
            directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            current = os.open(root, directory_flags)
            descriptors.append(current)
            parts = Path(relative).parts
            for part in parts[:-1]:
                current = os.open(part, directory_flags, dir_fd=current)
                descriptors.append(current)
            name = parts[-1]
        descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=current)
        descriptors.append(descriptor)
        if observation(os.fstat(descriptor)) != expected:
            raise refuse("EVIDENCE_REVISION_CHANGED", "Workspace changed during capture.", path=relative)
        chunks: list[bytes] = []
        size = 0
        while chunk := os.read(descriptor, min(1024 * 1024, MAX_FILE_BYTES + 1 - size)):
            chunks.append(chunk)
            size += len(chunk)
            if size > MAX_FILE_BYTES:
                raise refuse("EVIDENCE_REVISION_LIMIT", "A file grew beyond the capture bound.", path=relative)
        if observation(os.fstat(descriptor)) != expected or size != expected[4]:
            raise refuse("EVIDENCE_REVISION_CHANGED", "Workspace changed during capture.", path=relative)
        return b"".join(chunks)
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)


def windows_refusal(error: ValueError) -> ScriptRefusal:
    """Translate native read failures into the shared capture contract."""
    code = {"usage_workspace_changed": "EVIDENCE_REVISION_CHANGED",
            "usage_workspace_bound_exceeded": "EVIDENCE_REVISION_LIMIT"}.get(str(error), "EVIDENCE_REVISION_UNSAFE")
    return refuse(code, "Windows workspace input could not be captured safely.")


def capture_windows_files(root: Path, before: dict[str, tuple[int, ...]]) -> dict[str, bytes]:
    """Keep the entire selected file set pinned across reads and the closing scan."""
    native = load_workspace_module(Path(__file__).resolve().parent, "_windows_files")
    try:
        with ExitStack() as pins:
            descriptors = {
                relative: pins.enter_context(native.open_observed_file(root, relative, info, MAX_FILE_BYTES))
                for relative, info in sorted(before.items()) if stat.S_ISREG(info[2])
            }
            payloads = {}
            for relative, descriptor in descriptors.items():
                chunks, size = [], 0
                while chunk := os.read(descriptor, min(1024 * 1024, MAX_FILE_BYTES + 1 - size)):
                    chunks.append(chunk)
                    size += len(chunk)
                    if size > MAX_FILE_BYTES:
                        raise refuse("EVIDENCE_REVISION_LIMIT", "A file exceeds the capture bound.", path=relative)
                if size != before[relative][4]:
                    raise refuse("EVIDENCE_REVISION_CHANGED", "Workspace changed during capture.", path=relative)
                payloads[relative] = b"".join(chunks)
            if observe_tree(root) != before:
                raise refuse("EVIDENCE_REVISION_CHANGED", "Workspace changed during capture.")
            return payloads
    except native.EvidenceInvalid as error:
        raise windows_refusal(error) from error


def _write_read_only(path: Path, data: bytes) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_CLOEXEC", 0), 0o600)
    try:
        view = memoryview(data)
        while view:
            view = view[os.write(descriptor, view):]
        os.fchmod(descriptor, 0o400)
    finally:
        os.close(descriptor)


@dataclass(frozen=True)
class WorkspaceRevision:
    """Immutable captured bytes and the canonical input identity they establish."""

    files: Mapping[str, bytes]
    directories: tuple[str, ...]

    def manifest(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "files": [
                {"path": name, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
                for name, data in sorted(self.files.items())
            ],
            "directories": list(self.directories),
            "excluded_roots": sorted(EXCLUDED_ROOTS),
            "excluded_directory_names": ["__pycache__"],
        }

    @property
    def revision_id(self) -> str:
        return content_id(SCHEMA_VERSION, self.manifest())

    def describe(self) -> dict[str, Any]:
        return {
            **self.manifest(),
            "revision_id": self.revision_id,
            "coverage": "all_workspace_files_except_declared_runtime_caches",
            "complete": True,
            "bounds": {"max_files": MAX_FILES, "max_entries": MAX_ENTRIES, "max_bytes": MAX_BYTES, "max_file_bytes": MAX_FILE_BYTES, "max_depth": MAX_DEPTH},
        }

    @contextmanager
    def materialize(self) -> Iterator[Path]:
        """Expose a private read-only tree, removing it when the operation finishes."""
        with tempfile.TemporaryDirectory(prefix="evidence-revision-") as temporary:
            root = Path(temporary).resolve() / "workspace"
            root.mkdir(mode=0o700)
            for directory in self.directories:
                if directory != ".":
                    (root / directory).mkdir(parents=True, exist_ok=True)
            for name, data in self.files.items():
                path = root / name
                if hasattr(os, "fchmod"):
                    # One descriptor per file: create, write, then restrict it.
                    _write_read_only(path, data)
                else:
                    path.write_bytes(data)
                    path.chmod(0o400)
            paths = [root / name for name in self.directories if name != "."]
            try:
                for directory in sorted(paths, key=lambda path: len(path.parts), reverse=True):
                    directory.chmod(0o500)
                root.chmod(0o500)
                yield root
            finally:
                root.chmod(0o700)
                for directory in sorted(paths, key=lambda path: len(path.parts)):
                    directory.chmod(0o700)


def same_material(first: WorkspaceRevision, second: WorkspaceRevision) -> bool:
    """Whether two captures differ in nothing but what a look-up writes: its records, its locks and the log."""
    if first.revision_id == second.revision_id:
        return True
    written = {".locks", *(parent.as_posix() for name in LOOKUPS for parent in PurePosixPath(name).parents)}

    def material(capture: WorkspaceRevision) -> tuple[dict[str, bytes], set[str]]:
        files = {name: raw for name, raw in capture.files.items()
                 if name not in LOOKUPS and name != "log.md" and not name.startswith(".locks/")}
        return files, set(capture.directories) - written

    return material(first) == material(second)


def capture_workspace(root: str | Path, *, max_attempts: int = MAX_ATTEMPTS) -> WorkspaceRevision:
    """Capture a local workspace without creating locks, caches, or other live files.

    Every regular file is read on every capture. No stat observation is a change token:
    a write through an already-dirty shared mapping leaves every field unchanged.
    """
    if type(max_attempts) is not int or not 1 <= max_attempts <= MAX_ATTEMPTS:
        raise refuse("EVIDENCE_REVISION_LIMIT", "Capture attempts must be between one and three.")
    root = Path(root).expanduser().resolve()
    for attempt in range(max_attempts):
        try:
            before = observe_tree(root)
            if sys.platform == "win32":
                payloads = capture_windows_files(root, before)
            else:
                if os.open not in os.supports_dir_fd or not hasattr(os, "O_NOFOLLOW"):
                    raise refuse("EVIDENCE_REVISION_UNSUPPORTED", "No-follow descriptor capture is unavailable.")
                directories = _DirectoryPins(root, before)
                try:
                    payloads = {
                        relative: read_observed_file(root, relative, info, directories)
                        for relative, info in sorted(before.items()) if stat.S_ISREG(info[2])
                    }
                    directories.verify()
                    if observe_tree(root) != before:
                        raise refuse("EVIDENCE_REVISION_CHANGED", "Workspace changed during capture.")
                    directories.verify()
                except BaseException as error:
                    try:
                        directories.close()
                    except BaseException as cleanup:
                        raise error from cleanup
                    raise
                else:
                    directories.close()
            directories = tuple(sorted(relative for relative, info in before.items() if stat.S_ISDIR(info[2])))
            return WorkspaceRevision(MappingProxyType(payloads), directories)
        except (FileNotFoundError, NotADirectoryError):
            error = refuse("EVIDENCE_REVISION_CHANGED", "Workspace paths changed during capture.")
        except ScriptRefusal as error:
            if error.error_code != "EVIDENCE_REVISION_CHANGED":
                raise
            if attempt + 1 == max_attempts:
                raise
            continue
        except OSError as error:
            raise refuse("EVIDENCE_REVISION_UNSAFE", "Workspace could not be captured safely.", reason=error.strerror) from error
        if attempt + 1 == max_attempts:
            raise error
    raise AssertionError("bounded capture loop must return or refuse")
