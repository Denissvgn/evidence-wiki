#!/usr/bin/env python3
"""Coherent, bounded original-byte closures for inert evidence records."""

from __future__ import annotations

import stat
from pathlib import Path

import _core_artifacts
from _core_bounds import EvidenceInvalid, bounded_list, digest, exact_object  # noqa: F401 -- also read via this stem
from _evidence_revision import observation, read_observed_file
from _native_fs import os
from _qualified_packet import IntakeInvalid, open_directory, strict_json  # noqa: F401 -- also read via this stem
from _script_errors import ScriptRefusal

MAX_FILES = _core_artifacts.MAX_FILES
MAX_ENTRIES = _core_artifacts.MAX_ENTRIES
MAX_BYTES = _core_artifacts.MAX_BYTES
MAX_FILE_BYTES = _core_artifacts.MAX_FILE_BYTES
MAX_DEPTH = _core_artifacts.MAX_DEPTH

artifact_path = _core_artifacts.artifact_path
file_binding = _core_artifacts.file_binding
closure_identity = _core_artifacts.closure_identity
json_document = _core_artifacts.json_document
validate_file_bounds = _core_artifacts.validate_file_bounds
validate_members = _core_artifacts.validate_members


def observe_artifacts(root: Path, relative: str) -> dict[str, tuple[int, ...]]:
    observed: dict[str, tuple[int, ...]] = {}
    entries_seen = files_seen = bytes_seen = 0

    def visit(fd: int, prefix: str, depth: int) -> None:
        nonlocal entries_seen, files_seen, bytes_seen
        if depth > MAX_DEPTH:
            raise EvidenceInvalid("artifact_bound_exceeded")
        observed[prefix] = observation(os.fstat(fd))
        names: list[str] = []
        with os.scandir(fd) as entries:
            for entry in entries:
                entries_seen += 1
                if entries_seen > MAX_ENTRIES:
                    raise EvidenceInvalid("artifact_bound_exceeded")
                names.append(entry.name)
        folded: set[str] = set()
        for filename in sorted(names):
            artifact_path(filename)
            if filename.casefold() in folded:
                raise EvidenceInvalid("artifact_path_collision")
            folded.add(filename.casefold())
            path = f"{prefix}/{filename}"
            info = os.stat(filename, dir_fd=fd, follow_symlinks=False)
            if stat.S_ISDIR(info.st_mode):
                child = os.open(filename, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                try:
                    if observation(os.fstat(child)) != observation(info):
                        raise EvidenceInvalid("artifact_revision_changed")
                    visit(child, path, depth + 1)
                finally:
                    os.close(child)
            elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                files_seen += 1
                bytes_seen += info.st_size
                if files_seen > MAX_FILES or info.st_size > MAX_FILE_BYTES or bytes_seen > MAX_BYTES:
                    raise EvidenceInvalid("artifact_bound_exceeded")
                observed[path] = observation(info)
            else:
                raise EvidenceInvalid("unsafe_artifact_entry")

    try:
        with open_directory(root, artifact_path(relative)) as fd:
            visit(fd, relative, 0)
    except IntakeInvalid as exc:
        raise EvidenceInvalid("artifact_capture_unsupported") from exc
    return observed


def capture_artifacts(root: Path, relative: str) -> dict[str, bytes]:
    for _attempt in range(3):
        try:
            before = observe_artifacts(root, relative)
            files = {path[len(relative) + 1:]: read_observed_file(root, path, identity)
                     for path, identity in before.items() if stat.S_ISREG(identity[2])}
            if before == observe_artifacts(root, relative):
                return files
        except ScriptRefusal as exc:
            if exc.error_code != "EVIDENCE_REVISION_CHANGED":
                raise EvidenceInvalid("artifact_capture_refused") from exc
        except OSError as exc:
            raise EvidenceInvalid("artifact_unreadable") from exc
    raise EvidenceInvalid("artifact_revision_changed")
