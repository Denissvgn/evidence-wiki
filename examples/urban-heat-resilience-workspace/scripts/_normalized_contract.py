#!/usr/bin/env python3
"""Validator for the public normalized-record contract in docs/normalized-source-format.md.

A normalized record is first-class evidence regardless of which tool wrote it, which is
what lets an external normalizer serve source kinds this package does not extract
itself. That promise only holds if "conforms to the contract" is a decidable question,
so this module is the single place that decides it: ``normalize_verify.py`` reports the
answer, lint gates its acceptance of foreign records on it, and the normalizer checks
its own adapter output against it. One code path, so a record can never be accepted by
one consumer and rejected by another.

Violations are returned, not raised. A record that breaks the contract is a reportable
finding about workspace data, not a failure of the run that found it: a directory walk
must be able to report every bad record rather than abort on the first. Callers decide
severity — the contract states what is wrong, not what it costs.

Every check is expressed against what the format document already promises a reader.
Where this module is deliberately lenient, the reason is recorded at the check, because
a lenient contract check is a gap a wrong record can travel through.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path, PurePosixPath
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))
from _packet_engine import INSTALL_REMEDIATION as PACKET_VALIDATOR_REMEDIATION
from _packet_engine import UNAVAILABLE_REASONS as PACKET_VALIDATOR_UNAVAILABLE
from _workspace_module_loader import load_workspace_module

try:
    import yaml  # noqa: F401 -- kept as the environment guard below; records are parsed in _core_records
except ImportError as exc:  # pragma: no cover - environment guard
    raise SystemExit("PyYAML is required to read normalized records") from exc
import _core_records

_CAPTURE_VALIDATION_MODULES = {}

# The contract checks that need no workspace live in `_core_records`; these names are
# bound to them so every caller of this module gets the same objects.
NORMALIZED_FORMAT_VERSION = _core_records.NORMALIZED_FORMAT_VERSION
ACCEPTED_NORMALIZED_FORMATS = _core_records.ACCEPTED_NORMALIZED_FORMATS
LEGACY_NORMALIZED_FORMAT_VERSION = _core_records.LEGACY_NORMALIZED_FORMAT_VERSION
NATIVE_NORMALIZER_NAMES = _core_records.NATIVE_NORMALIZER_NAMES
RECORD_TYPE = _core_records.RECORD_TYPE
ALLOWED_STATUSES = _core_records.ALLOWED_STATUSES
REQUIRED_SECTIONS = _core_records.REQUIRED_SECTIONS
PARSE_WARNINGS_SECTION = _core_records.PARSE_WARNINGS_SECTION
FRONTMATTER_MISSING = _core_records.FRONTMATTER_MISSING
FRONTMATTER_INVALID = _core_records.FRONTMATTER_INVALID
FORMAT_VERSION_UNSUPPORTED = _core_records.FORMAT_VERSION_UNSUPPORTED
SECTIONS_INVALID = _core_records.SECTIONS_INVALID
MANIFEST_MISMATCH = _core_records.MANIFEST_MISMATCH
WARNINGS_INCONSISTENT = _core_records.WARNINGS_INCONSISTENT
RENDERED_COVERAGE_INVALID = _core_records.RENDERED_COVERAGE_INVALID
STRUCTURED_VIEW_INVALID = _core_records.STRUCTURED_VIEW_INVALID
QUALIFIED_PACKET_INVALID = _core_records.QUALIFIED_PACKET_INVALID
EXECUTION_EVIDENCE_INVALID = _core_records.EXECUTION_EVIDENCE_INVALID
MARKET_EVIDENCE_INVALID = _core_records.MARKET_EVIDENCE_INVALID
USAGE_EVIDENCE_INVALID = _core_records.USAGE_EVIDENCE_INVALID
HOST_CAPTURE_INVALID = _core_records.HOST_CAPTURE_INVALID
VIOLATION_CODES = _core_records.VIOLATION_CODES
ADAPTER_EXTRACTION_METHOD = _core_records.ADAPTER_EXTRACTION_METHOD
RENDERED_COVERAGE_KEYS = _core_records.RENDERED_COVERAGE_KEYS
RENDERED_COVERAGE_SECTION_KEYS = _core_records.RENDERED_COVERAGE_SECTION_KEYS
RENDERED_COVERAGE_RATIO_TOLERANCE = _core_records.RENDERED_COVERAGE_RATIO_TOLERANCE
STRUCTURED_VIEW_KEYS = _core_records.STRUCTURED_VIEW_KEYS
STRUCTURED_VIEW_MAX_DEPTH = _core_records.STRUCTURED_VIEW_MAX_DEPTH
CONTENT_HASH_RE = _core_records.CONTENT_HASH_RE
CONTRACT_DOCUMENT = _core_records.CONTRACT_DOCUMENT
DEFAULT_REMEDIATION = _core_records.DEFAULT_REMEDIATION
Violation = _core_records.Violation
split_record = _core_records.split_record
effective_format_version = _core_records.effective_format_version
normalizer_name = _core_records.normalizer_name
is_native_record = _core_records.is_native_record
check_frontmatter = _core_records.check_frontmatter
check_format_version = _core_records.check_format_version
section_order = _core_records.section_order
check_sections = _core_records.check_sections
section_body = _core_records.section_body
check_parse_warnings = _core_records.check_parse_warnings
validate_rendered_coverage_block = _core_records.validate_rendered_coverage_block
check_rendered_coverage = _core_records.check_rendered_coverage
validate_structured_payload = _core_records.validate_structured_payload
validate_structured_view_block = _core_records.validate_structured_view_block
_string_list = _core_records._string_list
_structured_violation = _core_records._structured_violation







STRUCTURED_VIEW_SUFFIX = ".structured.json"


def content_hash(data: bytes) -> str:
    """The digest a `structured_view` block binds its sidecar bytes with."""
    return f"sha256:{hashlib.sha256(data).hexdigest()}"






def safe_source_id(source_id: str) -> str:
    """Filesystem-safe form of a manifest id, per the contract's File Path rule."""
    value = source_id.lower().replace(":", "__colon__")
    value = re.sub(r"[/\s]+", "-", value)
    value = re.sub(r"[^a-z0-9._-]+", "-", value)
    value = re.sub(r"-{2,}", "-", value)
    value = value.replace("__colon__", "--")
    value = value.replace("-.", ".").strip("-")
    return value or "source"


def expected_record_path(normalized_root: Path, source_id: str) -> Path:
    """Where a record for ``source_id`` must live for tooling to resolve it by id."""
    return normalized_root / f"{safe_source_id(source_id)}.md"


def expected_structured_path(normalized_root: Path, source_id: str) -> Path:
    """Where the structured-view sidecar for ``source_id`` must live, beside its record.

    Single-sourced here for the same reason ``expected_record_path`` is: a sidecar that
    a writer and a reader name differently is a sidecar neither can find, and the whole
    point of binding one to a record is that its location is not a matter of opinion.
    """
    return normalized_root / f"{safe_source_id(source_id)}{STRUCTURED_VIEW_SUFFIX}"










def declares_foreign_normalizer(frontmatter: dict[str, Any]) -> bool:
    """True when a record names a producing tool that is not this package's.

    Narrower than ``not is_native_record(...)``: a record that names no tool at all is
    not claiming foreign origin, it is failing to identify itself. Lint uses this to
    decide which records it holds to the contract automatically, so that a legacy or
    unidentified record is not newly policed by a check it predates. ``normalize
    verify`` validates records regardless of what they claim, so the stricter reading
    stays available on demand.
    """
    name = normalizer_name(frontmatter)
    return name is not None and name not in NATIVE_NORMALIZER_NAMES
















































def _declared_sidecar_path_problem(declared: str, expected: Path) -> str | None:
    """Why a declared sidecar path is not this record's own, if it is not.

    The declaration is workspace-relative and this module is handed the normalized
    directory rather than the workspace root, so it cannot join the two itself. What it
    can decide is the part the binding actually rests on: the declaration must name this
    record's own sidecar file, in this record's own normalized directory. A record that
    points at a neighbour's sidecar would otherwise borrow evidence it never produced.
    """
    text = declared.strip().replace("\\", "/")
    candidate = PurePosixPath(text)
    if candidate.is_absolute() or any(part in ("..", ".") for part in candidate.parts):
        return "must be a workspace-relative path with no `.` or `..` segments"
    if candidate.name != expected.name:
        return f"names a different record's sidecar (expected `{expected.name}`)"
    expected_parts = PurePosixPath(expected.as_posix()).parts
    if candidate.parts != expected_parts[-len(candidate.parts) :]:
        return "does not point into the normalized directory the record lives in"
    return None


def check_structured_view(
    path: Path,
    frontmatter: dict[str, Any],
    normalized_root: Path,
) -> list[Violation]:
    """The record and its structured-view sidecar agree, in both directions.

    A peer of ``check_rendered_coverage`` rather than a child of the manifest check: the
    two values compared here are the record's frontmatter and a file on disk, not the
    record and the manifest.

    Silence is the default. A record that declares no `structured_view` and has no
    sidecar beside it is every record that is not a rendering of structured evidence —
    papers, PDFs, web links, codebases — and predates this field besides, so it passes
    untouched. Only a disagreement between two things that are both present is a breach.

    The undeclared-sidecar case is a breach in the other direction, and it is the one
    that would otherwise be invisible: every consumer in this package enumerates records
    by globbing `*.md`, so a sidecar nothing declares is a file no tool will ever look
    at, aging beside a record it no longer describes.
    """
    block = frontmatter.get("structured_view")
    source_id = frontmatter.get("source_id")
    source_id = source_id.strip() if isinstance(source_id, str) else ""
    # Without a usable source id the sidecar has no canonical location to check against;
    # the frontmatter check already reports the id itself.
    expected = expected_structured_path(normalized_root, source_id) if source_id else None

    if block is None:
        if expected is not None and expected.is_file():
            return [
                _structured_violation(
                    "A structured-view sidecar sits beside this record but the record does not declare it.",
                    field="structured_view",
                    expected="a `structured_view` block binding the sidecar by path and content hash",
                    actual=expected.name,
                    remediation=(
                        "Add a `structured_view` block binding the sidecar by path and "
                        "content hash, or delete the orphaned sidecar — nothing reads a "
                        "sidecar no record declares."
                    ),
                )
            ]
        return []

    violations = validate_structured_view_block(block)
    if violations or expected is None:
        return violations

    declared_path = block["path"]
    problem = _declared_sidecar_path_problem(declared_path, expected)
    if problem is not None:
        return [
            _structured_violation(
                f"`structured_view.path` {problem}.",
                field="structured_view.path",
                expected=expected.name,
                actual=declared_path,
                remediation=(
                    "Point `structured_view.path` at this record's own sidecar, named "
                    "for its `source_id` and written beside the record."
                ),
            )
        ]

    return _check_sidecar_file(expected, block, declared_path, path)


def _check_sidecar_file(
    expected: Path,
    block: dict[str, Any],
    declared_path: str,
    record_path: Path,
) -> list[Violation]:
    if not expected.is_file():
        return [
            _structured_violation(
                "Record declares a structured-view sidecar that is not there.",
                field="structured_view.path",
                expected=declared_path,
                actual="no file at that location",
                remediation=(
                    "Re-normalize the source so the sidecar is written beside "
                    f"`{record_path.name}`, or remove the `structured_view` block."
                ),
            )
        ]

    try:
        data = expected.read_bytes()
    except OSError as exc:
        return [
            _structured_violation(
                f"Structured-view sidecar cannot be read: {exc}",
                field="structured_view.path",
                expected="readable sidecar file",
                actual=declared_path,
                remediation="Restore the sidecar as a readable file, or re-normalize the source.",
            )
        ]

    digest = content_hash(data)
    declared_hash = str(block["content_hash"]).strip()
    if digest != declared_hash:
        # Reported alone: once the bytes are not the bytes the record attested, nothing
        # further read out of them describes this record, and an anchor resolved against
        # them would be citing a file the normalizer never saw.
        return [
            _structured_violation(
                "Structured-view sidecar does not hash to the digest the record binds it by.",
                field="structured_view.content_hash",
                expected=declared_hash,
                actual=digest,
                remediation=(
                    "Re-normalize the source so record and sidecar are written together, "
                    "or restore the sidecar bytes the record was written against."
                ),
            )
        ]

    try:
        payload = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [
            _structured_violation(
                f"Structured-view sidecar is not readable JSON: {exc}",
                field="structured_view.path",
                expected="one UTF-8 JSON object",
                actual=declared_path,
                remediation="Write the sidecar as one UTF-8 JSON object, then re-stamp its content hash.",
            )
        ]
    return validate_structured_payload(payload)


def check_manifest_agreement(
    path: Path,
    frontmatter: dict[str, Any],
    *,
    manifest_by_id: dict[str, dict[str, Any]],
    normalized_root: Path,
) -> list[Violation]:
    """The record agrees with the manifest about what evidence it normalizes."""
    source_id = frontmatter.get("source_id")
    if not isinstance(source_id, str) or not source_id.strip():
        # Reported by the frontmatter check; nothing here can be resolved without it.
        return []
    source_id = source_id.strip()
    violations: list[Violation] = []

    expected_path = expected_record_path(normalized_root, source_id)
    if _resolved(path) != _resolved(expected_path):
        violations.append(
            Violation(
                MANIFEST_MISMATCH,
                "Record does not live at the path its `source_id` resolves to.",
                field="source_id",
                expected=expected_path.as_posix(),
                actual=path.as_posix(),
                remediation=(
                    "Move the record to the path its source id resolves to, or correct "
                    "`source_id`, so tooling can find it by id."
                ),
            )
        )

    violations.extend(_core_records.check_manifest_entry(frontmatter, manifest_by_id))
    return violations


def _resolved(path: Path) -> Path:
    try:
        return path.resolve()
    except OSError:
        return path


def validate_document(
    path: Path,
    frontmatter: dict[str, Any],
    body: str,
    *,
    manifest_by_id: dict[str, dict[str, Any]],
    normalized_root: Path,
    project_root: Path | None = None,
    config: dict[str, Any] | None = None,
) -> list[Violation]:
    """Validate an already-parsed record, for callers that read it themselves."""
    violations = check_frontmatter(frontmatter)
    violations.extend(check_host_capture(project_root, manifest_by_id, frontmatter, body))
    violations.extend(check_qualified_packet(project_root, config or {}, manifest_by_id, frontmatter))
    violations.extend(check_execution_evidence(project_root, config or {}, manifest_by_id, frontmatter))
    violations.extend(check_market_evidence(project_root, config or {}, manifest_by_id, frontmatter))
    violations.extend(check_usage_evidence(project_root, config or {}, manifest_by_id, frontmatter))
    violations.extend(check_format_version(frontmatter))
    violations.extend(check_sections(body))
    violations.extend(check_parse_warnings(frontmatter, body))
    violations.extend(check_rendered_coverage(frontmatter, body))
    violations.extend(check_structured_view(path, frontmatter, normalized_root))
    violations.extend(
        check_manifest_agreement(
            path,
            frontmatter,
            manifest_by_id=manifest_by_id,
            normalized_root=normalized_root,
        )
    )
    return violations


def validate_record(
    path: Path,
    *,
    manifest_by_id: dict[str, dict[str, Any]],
    normalized_root: Path,
    project_root: Path | None = None,
    config: dict[str, Any] | None = None,
) -> list[Violation]:
    """Validate one normalized record file against the contract."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [
            Violation(
                FRONTMATTER_MISSING,
                f"Normalized record cannot be read: {exc}",
                field="file",
                expected="readable UTF-8 Markdown record",
                actual=path.as_posix(),
                remediation="Restore the record as readable UTF-8 Markdown, or re-normalize the source.",
            )
        ]

    frontmatter, body, error = split_record(text)
    if frontmatter is None:
        return [
            Violation(
                FRONTMATTER_MISSING,
                f"Normalized record has no usable YAML frontmatter: {error}",
                field="frontmatter",
                expected="YAML frontmatter mapping delimited by `---`",
                actual=error,
                remediation=(
                    "Start the record with a `---` delimited YAML mapping, as documented in "
                    f"{CONTRACT_DOCUMENT}."
                ),
            )
        ]

    return validate_document(
        path,
        frontmatter,
        body,
        manifest_by_id=manifest_by_id,
        normalized_root=normalized_root,
        project_root=project_root,
        config=config,
    )


def check_host_capture(project_root, manifest_by_id, frontmatter, body) -> list[Violation]:
    source_id = frontmatter.get("source_id")
    record = manifest_by_id.get(source_id, {}) if isinstance(source_id, str) else {}
    if not _core_records.declares_host_capture(record, frontmatter):
        return []
    owner = load_workspace_module(_SCRIPT_DIR, "_host_capture", cache=_CAPTURE_VALIDATION_MODULES)
    return [Violation(HOST_CAPTURE_INVALID, reason, field="host_capture", remediation=_core_records.HOST_CAPTURE_REMEDIATION)
            for reason in owner.normalized_issues(project_root, record, frontmatter, body)]


def packet_validator_remediation(reason: str) -> str | None:
    """An unusable validator installation is fixed in the interpreter, not by redelivering evidence."""
    return PACKET_VALIDATOR_REMEDIATION + "." if reason in PACKET_VALIDATOR_UNAVAILABLE else None


def check_qualified_packet(
    project_root: Path | None, config: dict[str, Any], manifest_by_id: dict[str, dict[str, Any]], frontmatter: dict[str, Any],
) -> list[Violation]:
    """A producer name or cached validation flag never waives original-byte checks."""
    source_id = frontmatter.get("source_id")
    record = manifest_by_id.get(source_id, {}) if isinstance(source_id, str) else {}
    if not _core_records.declares_qualified_packet(config, record, frontmatter):
        return []
    normalized_issues = load_workspace_module(_SCRIPT_DIR, "_qualified_packet", cache=_CAPTURE_VALIDATION_MODULES).normalized_issues
    return [Violation(QUALIFIED_PACKET_INVALID, reason, field="qualified_context",
                      remediation=packet_validator_remediation(reason) or _core_records.QUALIFIED_PACKET_REMEDIATION)
            for reason in normalized_issues(project_root, config, record, frontmatter)]


def check_execution_evidence(
    project_root: Path | None, config: dict[str, Any], manifest_by_id: dict[str, dict[str, Any]], frontmatter: dict[str, Any],
) -> list[Violation]:
    """Native and external renderings must retain the same original execution closure."""
    source_id = frontmatter.get("source_id")
    record = manifest_by_id.get(source_id, {}) if isinstance(source_id, str) else {}
    if not _core_records.declares_execution_evidence(record, frontmatter):
        return []
    execution = load_workspace_module(_SCRIPT_DIR, "_execution_evidence", cache=_CAPTURE_VALIDATION_MODULES)
    return [Violation(EXECUTION_EVIDENCE_INVALID, reason, field="execution_evidence",
                      remediation=packet_validator_remediation(reason) or _core_records.EXECUTION_EVIDENCE_REMEDIATION)
            for reason in execution.normalized_issues(project_root, config, record, frontmatter)]


def check_market_evidence(
    project_root: Path | None, config: dict[str, Any], manifest_by_id: dict[str, dict[str, Any]], frontmatter: dict[str, Any],
) -> list[Violation]:
    """Bind native or external scalar views to the original delegated slice."""
    source_id = frontmatter.get("source_id")
    record = manifest_by_id.get(source_id, {}) if isinstance(source_id, str) else {}
    if not _core_records.declares_market_evidence(record, frontmatter):
        return []
    market = load_workspace_module(_SCRIPT_DIR, "_market_evidence", cache=_CAPTURE_VALIDATION_MODULES)
    return [Violation(MARKET_EVIDENCE_INVALID, reason, field="market_evidence",
                      remediation=_core_records.MARKET_EVIDENCE_REMEDIATION)
            for reason in market.normalized_issues(project_root, config, record, frontmatter)]


def check_usage_evidence(
    project_root: Path | None, config: dict[str, Any], manifest_by_id: dict[str, dict[str, Any]], frontmatter: dict[str, Any],
) -> list[Violation]:
    source_id = frontmatter.get("source_id")
    record = manifest_by_id.get(source_id, {}) if isinstance(source_id, str) else {}
    usage = load_workspace_module(_SCRIPT_DIR, "_usage_gate", cache=_CAPTURE_VALIDATION_MODULES)
    return [Violation(USAGE_EVIDENCE_INVALID, reason, field="usage_revision_id",
                      remediation=_core_records.USAGE_EVIDENCE_REMEDIATION)
            for reason in usage.normalized_issues(project_root, config, record, frontmatter)]
