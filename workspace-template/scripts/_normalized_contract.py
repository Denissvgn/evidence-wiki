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
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path, PurePosixPath
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))
from _html_usability_profile import HTML_USABILITY_FIELD, evaluate_html_usability, valid_html_usability_version
from _packet_engine import INSTALL_REMEDIATION as PACKET_VALIDATOR_REMEDIATION
from _packet_engine import UNAVAILABLE_REASONS as PACKET_VALIDATOR_UNAVAILABLE
from _workspace_module_loader import load_workspace_module

try:
    import yaml  # noqa: F401 -- kept as the environment guard below; the loader is imported from _yaml_safe
except ImportError as exc:  # pragma: no cover - environment guard
    raise SystemExit("PyYAML is required to read normalized records") from exc
from _yaml_safe import safe_load_current as safe_load

# Contract version stamped into records and accepted when reading them. `normalizer`
# identifies the producing tool; `normalized_format` identifies the contract shape, so
# an external normalizer can target the format without impersonating this package.
_CAPTURE_VALIDATION_MODULES = {}

NORMALIZED_FORMAT_VERSION = 1
ACCEPTED_NORMALIZED_FORMATS = frozenset({NORMALIZED_FORMAT_VERSION})
LEGACY_NORMALIZED_FORMAT_VERSION = 0
# Records these names produced predate the versioned contract, so an absent
# `normalized_format` reads as legacy for them and only for them.
NATIVE_NORMALIZER_NAMES = frozenset({"normalize_sources.py", "manual"})

RECORD_TYPE = "normalized_source"
ALLOWED_STATUSES = frozenset({"stubbed", "content_extracted", "partial", "failed"})
REQUIRED_SECTIONS = (
    "Citation Metadata",
    "Abstract",
    "Outline",
    "Extracted Text",
    "Figures and Tables",
    "Links",
    "Raw Source Paths",
    "Parse Warnings",
)
PARSE_WARNINGS_SECTION = "Parse Warnings"

FRONTMATTER_MISSING = "NORMALIZED_CONTRACT_FRONTMATTER_MISSING"
FRONTMATTER_INVALID = "NORMALIZED_CONTRACT_FRONTMATTER_INVALID"
FORMAT_VERSION_UNSUPPORTED = "NORMALIZED_CONTRACT_FORMAT_VERSION_UNSUPPORTED"
SECTIONS_INVALID = "NORMALIZED_CONTRACT_SECTIONS_INVALID"
MANIFEST_MISMATCH = "NORMALIZED_CONTRACT_MANIFEST_MISMATCH"
WARNINGS_INCONSISTENT = "NORMALIZED_CONTRACT_WARNINGS_INCONSISTENT"
RENDERED_COVERAGE_INVALID = "NORMALIZED_CONTRACT_RENDERED_COVERAGE_INVALID"
STRUCTURED_VIEW_INVALID = "NORMALIZED_CONTRACT_STRUCTURED_VIEW_INVALID"
QUALIFIED_PACKET_INVALID = "NORMALIZED_CONTRACT_QUALIFIED_PACKET_INVALID"
EXECUTION_EVIDENCE_INVALID = "NORMALIZED_CONTRACT_EXECUTION_EVIDENCE_INVALID"
MARKET_EVIDENCE_INVALID = "NORMALIZED_CONTRACT_MARKET_EVIDENCE_INVALID"
USAGE_EVIDENCE_INVALID = "NORMALIZED_CONTRACT_USAGE_EVIDENCE_INVALID"
HOST_CAPTURE_INVALID = "NORMALIZED_CONTRACT_HOST_CAPTURE_INVALID"

VIOLATION_CODES = (
    FRONTMATTER_MISSING,
    FRONTMATTER_INVALID,
    FORMAT_VERSION_UNSUPPORTED,
    SECTIONS_INVALID,
    MANIFEST_MISMATCH,
    WARNINGS_INCONSISTENT,
    RENDERED_COVERAGE_INVALID,
    STRUCTURED_VIEW_INVALID,
    QUALIFIED_PACKET_INVALID,
    EXECUTION_EVIDENCE_INVALID,
    MARKET_EVIDENCE_INVALID,
    USAGE_EVIDENCE_INVALID,
    HOST_CAPTURE_INVALID,
)

# A rendering that caps content is honest only if it says so. `extraction_method:
# adapter` marks a record this package produced through the adapter protocol, where the
# stats can be demanded; records from any other writer may declare them and are checked
# when they do.
ADAPTER_EXTRACTION_METHOD = "adapter"
RENDERED_COVERAGE_KEYS = frozenset({"total_values", "rendered_values", "ratio", "sections"})
RENDERED_COVERAGE_SECTION_KEYS = frozenset({"heading", "total", "rendered", "note"})
# Ratio is reported to a couple of decimal places, so compare with a tolerance rather
# than demanding an exact float.
RENDERED_COVERAGE_RATIO_TOLERANCE = 0.01

# The structured view is the uncapped complement to the rendered body: where the body is
# what a human reads and a quote can be found in, the sidecar is the complete structured
# rendering a pointer can address. It is a separate file because it is uncapped, and it
# is hash-bound because a value cited out of it must be the value the normalizer wrote.
STRUCTURED_VIEW_KEYS = frozenset({"path", "content_hash"})
STRUCTURED_VIEW_SUFFIX = ".structured.json"
# Bounded so a pathological payload cannot exhaust the interpreter's stack inside the
# pointer resolver that reads it. Deeper than any facet shape this package emits, and
# deeper than a hand-authored addressing scheme stays usable at.
STRUCTURED_VIEW_MAX_DEPTH = 64
# Same `sha256:<hex>` spelling `raw_fingerprint` and provenance checksums already use, so
# a reader learns one hash format for the whole workspace. Public, and the only definition:
# `_structured_view` binds these rather than restating them, so the module that writes a
# binding and the module that reads one can never disagree about what a valid digest is.
CONTENT_HASH_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def content_hash(data: bytes) -> str:
    """The digest a `structured_view` block binds its sidecar bytes with."""
    return f"sha256:{hashlib.sha256(data).hexdigest()}"

CONTRACT_DOCUMENT = "docs/normalized-source-format.md"
DEFAULT_REMEDIATION = f"Correct the normalized record so it matches {CONTRACT_DOCUMENT}."

_SECTION_HEADING_RE = re.compile(r"^##[ \t]+(?P<title>.+?)[ \t]*$", re.MULTILINE)
# Facet headings live below the record's own level-two sections, so the presence check
# accepts a heading at any depth.
_ANY_HEADING_RE = re.compile(r"^#{1,6}[ \t]+(?P<title>.+?)[ \t]*$", re.MULTILINE)


@dataclass(frozen=True)
class Violation:
    """One contract breach, shaped so lint findings and JSON reports carry the same facts."""

    code: str
    message: str
    field: str | None = None
    expected: str | None = None
    actual: str | None = None
    remediation: str = DEFAULT_REMEDIATION

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "field": self.field,
            "expected": self.expected,
            "actual": self.actual,
            "remediation": self.remediation,
        }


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


def split_record(text: str) -> tuple[dict[str, Any] | None, str, str | None]:
    """Split a record into frontmatter and body, or explain why it cannot be read."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    if not lines or lines[0].strip() != "---":
        return None, normalized, "missing YAML frontmatter"
    # Close on the first line that is exactly `---` so a horizontal rule or a
    # `---`-prefixed value inside the block does not truncate parsing early.
    closing_index = next((index for index in range(1, len(lines)) if lines[index].strip() == "---"), None)
    if closing_index is None:
        return None, normalized, "unterminated YAML frontmatter"
    try:
        frontmatter = safe_load("\n".join(lines[1:closing_index]))
    except MemoryError:
        raise
    # PyYAML lets more than YAMLError out: a ValueError (an impossible date or timestamp, a decimal
    # integer past the interpreter's digit limit), a RecursionError (deep nesting), a KeyError or an
    # AttributeError (an explicit tag the value does not fit). None of them may stop a verify run.
    except Exception as exc:
        return None, "\n".join(lines[closing_index + 1 :]), f"invalid YAML frontmatter: {exc}"
    body = "\n".join(lines[closing_index + 1 :])
    if frontmatter is None:
        frontmatter = {}
    if not isinstance(frontmatter, dict):
        return None, body, "frontmatter must be a mapping"
    return frontmatter, body, None


def effective_format_version(frontmatter: dict[str, Any]) -> int | None:
    """Contract version a record effectively claims.

    An absent field reads as ``LEGACY_NORMALIZED_FORMAT_VERSION``, which only this
    package's own normalizer may claim. ``None`` means the field is present but is not
    an integer, which no record may claim.
    """
    if "normalized_format" not in frontmatter:
        return LEGACY_NORMALIZED_FORMAT_VERSION
    value = frontmatter.get("normalized_format")
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def normalizer_name(frontmatter: dict[str, Any]) -> str | None:
    normalizer = frontmatter.get("normalizer")
    if not isinstance(normalizer, dict):
        return None
    name = normalizer.get("name")
    return name.strip() if isinstance(name, str) and name.strip() else None


def is_native_record(frontmatter: dict[str, Any]) -> bool:
    """True when this package's own normalizer produced the record."""
    return normalizer_name(frontmatter) in NATIVE_NORMALIZER_NAMES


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


def _is_date_like(value: Any) -> bool:
    # PyYAML resolves unquoted `2026-05-09` to a date, quoted to a string; both are
    # written by conforming tools, so the contract accepts either spelling.
    if isinstance(value, (date, datetime)):
        return True
    return isinstance(value, str) and bool(value.strip())


def _unknown_keys(mapping: dict[str, Any], allowed: frozenset[str]) -> list[str]:
    """Keys outside the contract, ignoring the `x-` prefix reserved for experiments."""
    return sorted(key for key in mapping if key not in allowed and not str(key).startswith("x-"))


def _string_list(value: Any) -> list[str] | None:
    if not isinstance(value, list):
        return None
    if any(not isinstance(item, str) for item in value):
        return None
    return list(value)


def _invalid(message: str, *, field: str, expected: str, actual: Any) -> Violation:
    return Violation(
        FRONTMATTER_INVALID,
        message,
        field=field,
        expected=expected,
        actual="absent" if actual is None else repr(actual),
    )


def check_frontmatter(frontmatter: dict[str, Any]) -> list[Violation]:
    """Required fields exist and carry the types the contract documents."""
    violations: list[Violation] = []

    record_type = frontmatter.get("type")
    if record_type != RECORD_TYPE:
        violations.append(
            _invalid(
                f"Record type must be `{RECORD_TYPE}`.",
                field="type",
                expected=RECORD_TYPE,
                actual=record_type,
            )
        )

    for name in ("source_id", "source_kind", "manifest_path"):
        value = frontmatter.get(name)
        if not isinstance(value, str) or not value.strip():
            violations.append(
                _invalid(
                    f"`{name}` must be a non-empty string.",
                    field=name,
                    expected="non-empty string",
                    actual=value,
                )
            )

    status = frontmatter.get("status")
    if status not in ALLOWED_STATUSES:
        violations.append(
            _invalid(
                "`status` must be one of the documented lifecycle values.",
                field="status",
                expected=", ".join(sorted(ALLOWED_STATUSES)),
                actual=status,
            )
        )

    evidence_usable = frontmatter.get("evidence_usable")
    if not isinstance(evidence_usable, bool):
        # Required rather than defaulted: coverage policies reject unusable evidence,
        # so an omission that read as usable would fail open.
        violations.append(
            _invalid(
                "`evidence_usable` must be an explicit boolean.",
                field="evidence_usable",
                expected="true or false",
                actual=evidence_usable,
            )
        )

    for name in ("created", "updated"):
        value = frontmatter.get(name)
        if not _is_date_like(value):
            violations.append(
                _invalid(
                    f"`{name}` must be a `YYYY-MM-DD` date.",
                    field=name,
                    expected="YYYY-MM-DD date",
                    actual=value,
                )
            )

    for name in ("raw_paths", "parse_warnings"):
        if _string_list(frontmatter.get(name)) is None:
            violations.append(
                _invalid(
                    f"`{name}` must be a list of strings.",
                    field=name,
                    expected="list of strings",
                    actual=frontmatter.get(name),
                )
            )

    violations.extend(_check_normalizer(frontmatter))
    profile = evaluate_html_usability(frontmatter)
    if profile.applicable and HTML_USABILITY_FIELD in frontmatter:
        value = frontmatter[HTML_USABILITY_FIELD]
        if not valid_html_usability_version(value):
            violations.append(_invalid(
                "Native HTML classification revisions must be positive integers.",
                field=HTML_USABILITY_FIELD, expected="positive integer", actual=value,
            ))
    return violations


def _check_normalizer(frontmatter: dict[str, Any]) -> list[Violation]:
    normalizer = frontmatter.get("normalizer")
    if not isinstance(normalizer, dict):
        return [
            _invalid(
                "`normalizer` must be a mapping naming the tool that produced the record.",
                field="normalizer",
                expected="mapping with name and version",
                actual=normalizer,
            )
        ]

    violations: list[Violation] = []
    name = normalizer.get("name")
    if not isinstance(name, str) or not name.strip():
        violations.append(
            _invalid(
                "`normalizer.name` must name the producing tool.",
                field="normalizer.name",
                expected="non-empty string",
                actual=name,
            )
        )
    version = normalizer.get("version")
    # An external tool versions itself however it likes (`3`, `"1.4.0"`); the package
    # stores the value and never reads it as a version of itself.
    version_ok = (isinstance(version, int) and not isinstance(version, bool)) or (
        isinstance(version, str) and bool(version.strip())
    )
    if not version_ok:
        violations.append(
            _invalid(
                "`normalizer.version` must be an integer or a non-empty version string.",
                field="normalizer.version",
                expected="integer or non-empty string",
                actual=version,
            )
        )
    return violations


def check_format_version(frontmatter: dict[str, Any]) -> list[Violation]:
    """The record declares a contract version this package accepts."""
    version = effective_format_version(frontmatter)
    if version in ACCEPTED_NORMALIZED_FORMATS:
        return []
    if version == LEGACY_NORMALIZED_FORMAT_VERSION and is_native_record(frontmatter):
        # Legacy record from this package's own normalizer; re-normalization backfills
        # the field. The allowance exists to carry those forward, not to let a foreign
        # record decline to state which contract it targets.
        return []

    accepted = ", ".join(str(value) for value in sorted(ACCEPTED_NORMALIZED_FORMATS))
    if "normalized_format" not in frontmatter:
        return [
            Violation(
                FORMAT_VERSION_UNSUPPORTED,
                "Record written outside this package must declare `normalized_format`.",
                field="normalized_format",
                expected=str(NORMALIZED_FORMAT_VERSION),
                actual="absent",
                remediation=(
                    f"Add `normalized_format: {NORMALIZED_FORMAT_VERSION}` to the record, "
                    f"as documented in {CONTRACT_DOCUMENT}."
                ),
            )
        ]
    return [
        Violation(
            FORMAT_VERSION_UNSUPPORTED,
            "Record declares a contract version this package does not accept.",
            field="normalized_format",
            expected=accepted,
            actual=repr(frontmatter.get("normalized_format")),
            remediation=(
                "Write the record against an accepted contract version, or upgrade "
                "evidence-wiki to one that accepts this version."
            ),
        )
    ]


def section_order(body: str) -> list[str]:
    """Level-two headings in document order, as written."""
    return [match.group("title").strip() for match in _SECTION_HEADING_RE.finditer(body)]


def check_sections(body: str) -> list[Violation]:
    """The documented sections all exist, in the documented order."""
    # Extracted text legitimately contains its own level-two headings — a LaTeX
    # `\section{Links}` renders as `## Links` inside Extracted Text — so the required
    # sections are matched as an ordered subsequence rather than by position. A heading
    # that duplicates a section name early is skipped as body content; only a record
    # that cannot supply all eight in order is in breach.
    written = section_order(body)
    headings = [_normalize_heading(title) for title in written]
    required = [_normalize_heading(name) for name in REQUIRED_SECTIONS]

    present = set(headings)
    missing = [name for name, key in zip(REQUIRED_SECTIONS, required, strict=True) if key not in present]
    if missing:
        return [
            Violation(
                SECTIONS_INVALID,
                f"Record is missing required section(s): {', '.join(missing)}.",
                field="sections",
                expected=" -> ".join(REQUIRED_SECTIONS),
                actual=", ".join(written) or "no level-two headings",
                remediation=(
                    "Add every documented section, in order, writing `None extracted.` or "
                    "`None recorded.` when a section has no content."
                ),
            )
        ]

    matched = 0
    for heading in headings:
        if matched < len(required) and heading == required[matched]:
            matched += 1
    if matched != len(required):
        return [
            Violation(
                SECTIONS_INVALID,
                f"Required sections are present but out of order, starting at `{REQUIRED_SECTIONS[matched]}`.",
                field="sections",
                expected=" -> ".join(REQUIRED_SECTIONS),
                actual=" -> ".join(written),
                remediation="Reorder the record's sections to match the documented order.",
            )
        ]
    return []


def _normalize_heading(title: str) -> str:
    return re.sub(r"\s+", " ", title).strip().casefold()


def section_body(body: str, heading: str) -> str | None:
    """Text under the first level-two heading matching ``heading``."""
    target = _normalize_heading(heading)
    matches = list(_SECTION_HEADING_RE.finditer(body))
    for index, match in enumerate(matches):
        if _normalize_heading(match.group("title")) != target:
            continue
        end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        return body[match.end() : end]
    return None


def check_parse_warnings(frontmatter: dict[str, Any], body: str) -> list[Violation]:
    """Every warning the frontmatter declares is also readable by a human."""
    warnings = _string_list(frontmatter.get("parse_warnings"))
    if not warnings:
        # Empty is unconstrained: the contract lets a clean record write any
        # placeholder ("None.", "None recorded.") under the heading.
        return []
    section = section_body(body, PARSE_WARNINGS_SECTION)
    if section is None:
        # A missing section is reported once, by the section check.
        return []
    hidden = [warning for warning in warnings if warning.strip() and warning.strip() not in section]
    if not hidden:
        return []
    return [
        Violation(
            WARNINGS_INCONSISTENT,
            f"{len(hidden)} frontmatter parse warning(s) are missing from the `{PARSE_WARNINGS_SECTION}` section.",
            field="parse_warnings",
            expected=f"every frontmatter warning restated under `## {PARSE_WARNINGS_SECTION}`",
            actual=hidden[0],
            remediation=(
                f"Restate each `parse_warnings` entry under `## {PARSE_WARNINGS_SECTION}` so a "
                "reviewer sees the same extraction caveats as the tooling."
            ),
        )
    ]


def _coverage_violation(message: str, *, field: str, expected: str, actual: Any) -> Violation:
    return Violation(
        RENDERED_COVERAGE_INVALID,
        message,
        field=field,
        expected=expected,
        actual="absent" if actual is None else repr(actual),
        remediation=(
            "Correct the record's `rendered_coverage` counts so they describe the body that "
            f"was actually rendered, as documented in {CONTRACT_DOCUMENT}."
        ),
    )


def _non_negative_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _headings_in(body: str) -> set[str]:
    return {_normalize_heading(match.group("title")) for match in _ANY_HEADING_RE.finditer(body)}


def validate_rendered_coverage_block(block: Any, body: str, *, field: str = "rendered_coverage") -> list[Violation]:
    """Check a `rendered_coverage` declaration against the body it describes.

    The counts are the renderer's own claim — this package cannot recompute them for a
    foreign renderer whose capping rules it does not know (that was the point of having
    the renderer stamp them). What it can check is that the claim is internally coherent
    and that every section it names is really in the body, so a host reading a coverage
    ratio is reading something about this record rather than a leftover from another.
    """
    if not isinstance(block, dict):
        return [_coverage_violation("`rendered_coverage` must be a mapping.", field=field,
                                    expected="mapping", actual=block)]

    violations: list[Violation] = []
    unknown = _unknown_keys(block, RENDERED_COVERAGE_KEYS)
    if unknown:
        violations.append(
            _coverage_violation(
                f"`rendered_coverage` has unknown keys: {', '.join(unknown)}.",
                field=field,
                expected=", ".join(sorted(RENDERED_COVERAGE_KEYS)),
                actual=", ".join(unknown),
            )
        )

    total = _non_negative_int(block.get("total_values"))
    rendered = _non_negative_int(block.get("rendered_values"))
    for name, value in (("total_values", total), ("rendered_values", rendered)):
        if value is None:
            violations.append(
                _coverage_violation(
                    f"`rendered_coverage.{name}` must be a non-negative integer.",
                    field=f"{field}.{name}",
                    expected="non-negative integer",
                    actual=block.get(name),
                )
            )

    if total is not None and rendered is not None:
        if rendered > total:
            violations.append(
                _coverage_violation(
                    "`rendered_coverage` renders more values than it considered.",
                    field=f"{field}.rendered_values",
                    expected=f"<= total_values ({total})",
                    actual=rendered,
                )
            )
        else:
            violations.extend(_check_ratio(block, total, rendered, field))

    violations.extend(_check_coverage_sections(block, body, total, rendered, field))
    return violations


def _check_ratio(block: dict[str, Any], total: int, rendered: int, field: str) -> list[Violation]:
    ratio = block.get("ratio")
    if isinstance(ratio, bool) or not isinstance(ratio, (int, float)):
        return [
            _coverage_violation(
                "`rendered_coverage.ratio` must be a number between 0 and 1.",
                field=f"{field}.ratio",
                expected="number in [0, 1]",
                actual=ratio,
            )
        ]
    # Nothing to lose is full coverage: a renderer that considered no values has not
    # dropped any, so the ratio is 1.0 rather than an undefined division.
    expected_ratio = 1.0 if total == 0 else rendered / total
    if abs(float(ratio) - expected_ratio) > RENDERED_COVERAGE_RATIO_TOLERANCE:
        return [
            _coverage_violation(
                "`rendered_coverage.ratio` does not match its own counts.",
                field=f"{field}.ratio",
                expected=f"{expected_ratio:.4f} (rendered_values / total_values)",
                actual=ratio,
            )
        ]
    return []


def _check_coverage_sections(
    block: dict[str, Any],
    body: str,
    total: int | None,
    rendered: int | None,
    field: str,
) -> list[Violation]:
    sections = block.get("sections")
    if sections is None:
        return []
    if not isinstance(sections, list):
        return [
            _coverage_violation(
                "`rendered_coverage.sections` must be a list.",
                field=f"{field}.sections",
                expected="list of section mappings",
                actual=sections,
            )
        ]

    violations: list[Violation] = []
    headings = _headings_in(body)
    section_total = 0
    section_rendered = 0
    for index, section in enumerate(sections):
        label = f"{field}.sections[{index}]"
        if not isinstance(section, dict):
            violations.append(
                _coverage_violation(f"{label} must be a mapping.", field=label,
                                    expected="mapping", actual=section)
            )
            continue
        unknown = _unknown_keys(section, RENDERED_COVERAGE_SECTION_KEYS)
        if unknown:
            violations.append(
                _coverage_violation(
                    f"{label} has unknown keys: {', '.join(unknown)}.",
                    field=label,
                    expected=", ".join(sorted(RENDERED_COVERAGE_SECTION_KEYS)),
                    actual=", ".join(unknown),
                )
            )
        section_total_value = _non_negative_int(section.get("total"))
        section_rendered_value = _non_negative_int(section.get("rendered"))
        heading = section.get("heading")
        if not isinstance(heading, str) or not heading.strip():
            violations.append(
                _coverage_violation(f"{label}.heading must name a section of the body.",
                                    field=f"{label}.heading", expected="non-empty string", actual=heading)
            )
        elif section_rendered_value and _normalize_heading(heading) not in headings:
            # Claiming rendered values under a heading the body does not have describes
            # some other rendering, and a reader would trust it for this one. A section
            # that rendered nothing is exempt: a facet dropped in full has no heading to
            # point at, and its entry exists precisely to account for that loss.
            violations.append(
                _coverage_violation(
                    f"{label}.heading claims rendered values but is not a heading in the record body.",
                    field=f"{label}.heading",
                    expected="a heading present in the body",
                    actual=heading,
                )
            )
        for name, value in (("total", section_total_value), ("rendered", section_rendered_value)):
            if value is None:
                violations.append(
                    _coverage_violation(
                        f"{label}.{name} must be a non-negative integer.",
                        field=f"{label}.{name}",
                        expected="non-negative integer",
                        actual=section.get(name),
                    )
                )
        if section_total_value is not None and section_rendered_value is not None:
            if section_rendered_value > section_total_value:
                violations.append(
                    _coverage_violation(
                        f"{label} renders more values than it considered.",
                        field=f"{label}.rendered",
                        expected=f"<= total ({section_total_value})",
                        actual=section_rendered_value,
                    )
                )
            section_total += section_total_value
            section_rendered += section_rendered_value
        note = section.get("note")
        if note is not None and (not isinstance(note, str) or not note.strip()):
            violations.append(
                _coverage_violation(f"{label}.note must be a non-empty string when present.",
                                    field=f"{label}.note", expected="non-empty string", actual=note)
            )

    # Sections describe part of the payload, never more than the whole of it.
    if total is not None and section_total > total:
        violations.append(
            _coverage_violation(
                "`rendered_coverage.sections` account for more values than the record considered.",
                field=f"{field}.sections",
                expected=f"section totals <= total_values ({total})",
                actual=section_total,
            )
        )
    if rendered is not None and section_rendered > rendered:
        violations.append(
            _coverage_violation(
                "`rendered_coverage.sections` render more values than the record rendered.",
                field=f"{field}.sections",
                expected=f"section rendered <= rendered_values ({rendered})",
                actual=section_rendered,
            )
        )
    return violations


def check_rendered_coverage(frontmatter: dict[str, Any], body: str) -> list[Violation]:
    """Records this package rendered through an adapter must declare their coverage."""
    block = frontmatter.get("rendered_coverage")
    if block is None:
        if frontmatter.get("extraction_method") == ADAPTER_EXTRACTION_METHOD:
            return [
                _coverage_violation(
                    "An adapter-rendered record must declare `rendered_coverage`.",
                    field="rendered_coverage",
                    expected="rendered_coverage block",
                    actual=None,
                )
            ]
        return []
    return validate_rendered_coverage_block(block, body)


def _structured_violation(
    message: str,
    *,
    field: str,
    expected: str,
    actual: Any,
    remediation: str | None = None,
) -> Violation:
    return Violation(
        STRUCTURED_VIEW_INVALID,
        message,
        field=field,
        expected=expected,
        actual="absent" if actual is None else str(actual),
        remediation=remediation
        or (
            "Correct the record's structured-view sidecar and its `structured_view` "
            f"binding, as documented in {CONTRACT_DOCUMENT}."
        ),
    )


def _payload_shape_problem(payload: Any, limit: int) -> str | None:
    """First structural reason ``payload`` cannot be addressed by a pointer, if any.

    Walked with an explicit stack rather than recursively, because the depth bound this
    enforces exists precisely to protect a recursive reader — a checker that recurses to
    find out whether recursion is safe fails on the input it is meant to refuse. A cyclic
    structure has no bottom, so it grows past the bound and is reported the same way.
    """
    stack: list[tuple[Any, int]] = [(payload, 1)]
    while stack:
        value, depth = stack.pop()
        if isinstance(value, dict):
            if depth > limit:
                return f"nests deeper than {limit} levels"
            for key, item in value.items():
                if not isinstance(key, str):
                    return f"has a non-string mapping key ({key!r})"
                stack.append((item, depth + 1))
        elif isinstance(value, list):
            if depth > limit:
                return f"nests deeper than {limit} levels"
            for item in value:
                stack.append((item, depth + 1))
    return None


def validate_structured_payload(payload: Any, *, field: str = "structured_view") -> list[Violation]:
    """Check the structured content itself — the object that becomes the sidecar's bytes.

    Pure and disk-free, so the normalizer can refuse a bad payload before writing
    anything and the verifier can apply the identical rule to bytes already on disk. One
    rule, two moments: a payload accepted at write time can never be refused at read
    time for a reason the writer could have caught.

    An anchor addresses a named field, so the payload is one JSON **object** — an array
    or a bare scalar has no names to address and would make every pointer positional. It
    must survive a JSON round trip unchanged, which rules out NaN and Infinity (not JSON
    at all, and silently rewritten by permissive encoders) and non-string keys (coerced
    to strings on the way out, so the value a pointer resolves would not be the value the
    normalizer stored). And it is depth-bounded, so resolving a pointer against it is a
    bounded walk rather than a stack overflow waiting for the right input.
    """
    if not isinstance(payload, dict):
        return [
            _structured_violation(
                "A structured view must be a single JSON object.",
                field=field,
                expected="JSON object",
                actual=type(payload).__name__,
                remediation=(
                    "Emit the structured view as one JSON object whose named fields an "
                    "anchor pointer can address."
                ),
            )
        ]

    problem = _payload_shape_problem(payload, STRUCTURED_VIEW_MAX_DEPTH)
    if problem is not None:
        return [
            _structured_violation(
                f"The structured view {problem}.",
                field=field,
                expected=f"a JSON object with string keys nesting at most {STRUCTURED_VIEW_MAX_DEPTH} levels",
                actual=problem,
                remediation=(
                    "Flatten the structured view so every field is addressable by a "
                    f"pointer within {STRUCTURED_VIEW_MAX_DEPTH} levels, and key every mapping by a string."
                ),
            )
        ]

    try:
        json.dumps(payload, allow_nan=False)
    except (TypeError, ValueError) as exc:
        return [
            _structured_violation(
                f"The structured view is not JSON-serializable: {exc}",
                field=field,
                expected="values expressible as JSON (no NaN, no Infinity)",
                actual=str(exc),
                remediation=(
                    "Render every value as JSON — numbers finite, everything else a "
                    "string, list, object, boolean, or null."
                ),
            )
        ]
    return []


def validate_structured_view_block(block: Any, *, field: str = "structured_view") -> list[Violation]:
    """Check the shape of a `structured_view` frontmatter block, and nothing else.

    Pure and disk-free: whether the file it names exists is a separate question, asked
    by ``check_structured_view`` against a workspace. Split so a writer can validate the
    block it is about to stamp before the file it describes is on disk.
    """
    if not isinstance(block, dict):
        return [
            _structured_violation(
                "`structured_view` must be a mapping binding a sidecar to this record.",
                field=field,
                expected="mapping with path and content_hash",
                actual=type(block).__name__,
            )
        ]

    violations: list[Violation] = []
    unknown = _unknown_keys(block, STRUCTURED_VIEW_KEYS)
    if unknown:
        violations.append(
            _structured_violation(
                f"`structured_view` has unknown keys: {', '.join(unknown)}.",
                field=field,
                expected=", ".join(sorted(STRUCTURED_VIEW_KEYS)),
                actual=", ".join(unknown),
            )
        )

    declared_path = block.get("path")
    if not isinstance(declared_path, str) or not declared_path.strip():
        violations.append(
            _structured_violation(
                "`structured_view.path` must name the sidecar file.",
                field=f"{field}.path",
                expected="non-empty string",
                actual=None if declared_path is None else repr(declared_path),
            )
        )

    declared_hash = block.get("content_hash")
    if not isinstance(declared_hash, str) or not CONTENT_HASH_RE.fullmatch(declared_hash.strip()):
        violations.append(
            _structured_violation(
                "`structured_view.content_hash` must be a `sha256:<64 hex chars>` digest of the sidecar bytes.",
                field=f"{field}.content_hash",
                expected="sha256:<64 lowercase hex chars>",
                actual=None if declared_hash is None else repr(declared_hash),
            )
        )
    return violations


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

    record = manifest_by_id.get(source_id)
    if record is None:
        if not source_id.startswith("manual:"):
            violations.append(
                Violation(
                    MANIFEST_MISMATCH,
                    f"Record cites a source id that is not in the manifest: {source_id}.",
                    field="source_id",
                    expected="a manifest source id, or a `manual:` id",
                    actual=source_id,
                    remediation=(
                        "Run scripts/source_inventory.py --report so the source is inventoried, "
                        "or correct the record's `source_id`."
                    ),
                )
            )
        return violations

    violations.extend(_check_raw_paths(frontmatter, record))
    violations.extend(_check_fingerprint(frontmatter, record))
    return violations


def _resolved(path: Path) -> Path:
    try:
        return path.resolve()
    except OSError:
        return path


def _check_raw_paths(frontmatter: dict[str, Any], record: dict[str, Any]) -> list[Violation]:
    declared = _string_list(frontmatter.get("raw_paths"))
    if declared is None:
        # Reported by the frontmatter check.
        return []
    manifest_paths = _string_list(record.get("raw_paths")) or []
    # A record may list more than the manifest does — LaTeX includes and the paired PDF
    # are evidence too — but every path the manifest names must be accounted for, or the
    # record is describing different bytes than the manifest recorded.
    missing = [value for value in manifest_paths if value not in declared]
    if not missing:
        return []
    return [
        Violation(
            MANIFEST_MISMATCH,
            f"Record omits raw path(s) the manifest records for this source: {', '.join(missing)}.",
            field="raw_paths",
            expected=", ".join(manifest_paths),
            actual=", ".join(declared) or "none",
            remediation="List every manifest raw path for the source in the record's `raw_paths`.",
        )
    ]


def _check_fingerprint(frontmatter: dict[str, Any], record: dict[str, Any]) -> list[Violation]:
    declared = frontmatter.get("raw_fingerprint")
    manifest_fingerprint = record.get("raw_fingerprint")
    if not isinstance(declared, str) or not isinstance(manifest_fingerprint, str):
        # Links and codebase records carry no fingerprint, and a record may predate the
        # signal; only a disagreement between two present values is a violation.
        return []
    if declared == manifest_fingerprint:
        return []
    return [
        Violation(
            MANIFEST_MISMATCH,
            "Record was normalized from different raw bytes than the manifest now records.",
            field="raw_fingerprint",
            expected=manifest_fingerprint,
            actual=declared,
            remediation="Re-normalize the source so the record matches the delivered raw evidence.",
        )
    ]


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
    if record.get("kind") != "host_capture" and frontmatter.get("extraction_method") != "host_text" and "host_capture" not in frontmatter:
        return []
    owner = load_workspace_module(_SCRIPT_DIR, "_host_capture", cache=_CAPTURE_VALIDATION_MODULES)
    return [Violation(HOST_CAPTURE_INVALID, reason, field="host_capture",
                      remediation="Restore the intact original capture and its qualifications, then re-normalize this source.")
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
    metadata = record.get("metadata") or {}
    integrations = config.get("integrations") or {}
    settings = integrations.get("codebase_analysis") or {} if isinstance(integrations, dict) else {}
    if not (frontmatter.get("qualified_context") is not None
            or isinstance(metadata, dict) and "codebase_intake_profile" in metadata
            or record.get("kind") == "codebase_architecture" and isinstance(settings, dict) and "intake_profile" in settings):
        return []
    normalized_issues = load_workspace_module(_SCRIPT_DIR, "_qualified_packet", cache=_CAPTURE_VALIDATION_MODULES).normalized_issues
    return [Violation(QUALIFIED_PACKET_INVALID, reason, field="qualified_context",
                      remediation=packet_validator_remediation(reason) or
                      "Redeliver an intact supported packet and re-normalize it under the current intake policy.")
            for reason in normalized_issues(project_root, config, record, frontmatter)]


def check_execution_evidence(
    project_root: Path | None, config: dict[str, Any], manifest_by_id: dict[str, dict[str, Any]], frontmatter: dict[str, Any],
) -> list[Violation]:
    """Native and external renderings must retain the same original execution closure."""
    source_id = frontmatter.get("source_id")
    record = manifest_by_id.get(source_id, {}) if isinstance(source_id, str) else {}
    metadata = record.get("metadata") or {}
    if not (frontmatter.get("execution_evidence") is not None or record.get("kind") == "execution_evidence"
            or isinstance(metadata, dict) and "execution_profile" in metadata):
        return []
    execution = load_workspace_module(_SCRIPT_DIR, "_execution_evidence", cache=_CAPTURE_VALIDATION_MODULES)
    return [Violation(EXECUTION_EVIDENCE_INVALID, reason, field="execution_evidence",
                      remediation=packet_validator_remediation(reason) or
                      "Restore the complete original execution closure and normalize it again.")
            for reason in execution.normalized_issues(project_root, config, record, frontmatter)]


def check_market_evidence(
    project_root: Path | None, config: dict[str, Any], manifest_by_id: dict[str, dict[str, Any]], frontmatter: dict[str, Any],
) -> list[Violation]:
    """Bind native or external scalar views to the original delegated slice."""
    source_id = frontmatter.get("source_id")
    record = manifest_by_id.get(source_id, {}) if isinstance(source_id, str) else {}
    metadata = record.get("metadata") or {}
    if not (frontmatter.get("market_evidence") is not None or record.get("kind") == "market_evidence"
            or isinstance(metadata, dict) and "market_profile" in metadata):
        return []
    market = load_workspace_module(_SCRIPT_DIR, "_market_evidence", cache=_CAPTURE_VALIDATION_MODULES)
    return [Violation(MARKET_EVIDENCE_INVALID, reason, field="market_evidence",
                      remediation="Restore the original bounded market delivery and regenerate its scalar view.")
            for reason in market.normalized_issues(project_root, config, record, frontmatter)]


def check_usage_evidence(
    project_root: Path | None, config: dict[str, Any], manifest_by_id: dict[str, dict[str, Any]], frontmatter: dict[str, Any],
) -> list[Violation]:
    source_id = frontmatter.get("source_id")
    record = manifest_by_id.get(source_id, {}) if isinstance(source_id, str) else {}
    usage = load_workspace_module(_SCRIPT_DIR, "_usage_gate", cache=_CAPTURE_VALIDATION_MODULES)
    return [Violation(USAGE_EVIDENCE_INVALID, reason, field="usage_revision_id",
                      remediation="Restore current host authorization and the exact approved normalized bytes.")
            for reason in usage.normalized_issues(project_root, config, record, frontmatter)]
