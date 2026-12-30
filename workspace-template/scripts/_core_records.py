#!/usr/bin/env python3
"""The normalized-record contract checks that need no workspace.

A record is checked in two halves. The half here reads only the record text and the
values a caller hands in: whether the frontmatter is a mapping, the fields and types the
contract documents, the format version, the sections, the parse warnings, rendered
coverage, the shape of a `structured_view` block, and which evidence profiles a record
declares. The other half stays in `_normalized_contract`, because it reads the
workspace: the sidecar file a block binds, agreement with the manifest, and the original
evidence a profile-bearing record must be checked against.

`validate_normalized_record` is the whole of this half. A record that declares a profile
whose original evidence is needed gets a violation saying so, never a pass: without the
workspace the record cannot be shown to be what it claims.

Violations are returned, not raised, as in `_normalized_contract`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from _core_bounds import EvidenceInvalid, digest, require
from _html_usability_profile import HTML_USABILITY_FIELD, evaluate_html_usability, valid_html_usability_version
from _yaml_safe import _LOADER_FAILURES, _failure_text, _repeated_keys
from _yaml_safe import _safe_load_bounded as safe_load

# Contract version stamped into records and accepted when reading them. `normalizer`
# identifies the producing tool; `normalized_format` identifies the contract shape, so
# an external normalizer can target the format without impersonating this package.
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
# Bounded so a pathological payload cannot exhaust the interpreter's stack inside the
# pointer resolver that reads it. Deeper than any facet shape this package emits, and
# deeper than a hand-authored addressing scheme stays usable at.
STRUCTURED_VIEW_MAX_DEPTH = 64
# Same `sha256:<hex>` spelling `raw_fingerprint` and provenance checksums already use, so
# a reader learns one hash format for the whole workspace. Public, and the only definition:
# `_structured_view` binds these rather than restating them, so the module that writes a
# binding and the module that reads one can never disagree about what a valid digest is.
CONTENT_HASH_RE = re.compile(r"^sha256:[0-9a-f]{64}$")

CONTRACT_DOCUMENT = "docs/normalized-source-format.md"
DEFAULT_REMEDIATION = f"Correct the normalized record so it matches {CONTRACT_DOCUMENT}."

# The title is taken run by run, never rescanning blanks; a heading of only blanks keeps the last as its title.
_SECTION_HEADING_RE = re.compile(r"^##[ \t]+(?=[^ \t\n]|[ \t]$)(?P<title>.(?:[ \t]*+[^ \t\n]++)*+)[ \t]*$", re.MULTILINE)
# Facet headings live below the record's own level-two sections, so the presence check
# accepts a heading at any depth.
_ANY_HEADING_RE = re.compile(r"^#{1,6}[ \t]+(?=[^ \t\n]|[ \t]$)(?P<title>.(?:[ \t]*+[^ \t\n]++)*+)[ \t]*$", re.MULTILINE)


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
    # PyYAML lets more than a YAMLError out (see _LOADER_FAILURES); none of it may stop a verify run.
    except _LOADER_FAILURES as exc:
        return None, "\n".join(lines[closing_index + 1 :]), f"invalid YAML frontmatter: {_failure_text(exc)}"
    body = "\n".join(lines[closing_index + 1 :])
    if frontmatter is None:
        frontmatter = {}
    if not isinstance(frontmatter, dict):
        return None, body, "frontmatter must be a mapping"
    return frontmatter, body, None


def _repeated_key_violations(text: str) -> list[Violation]:
    """A violation for each key of a readable record's frontmatter that one mapping holds more than once.

    Loading keeps the last value and says nothing, while a reader may see the first.
    """
    lines = re.split(r"\r\n?|\n", text)
    closing_index = next(index for index in range(1, len(lines)) if lines[index].strip() == "---")
    return [
        Violation(
            FRONTMATTER_INVALID,
            f"Frontmatter key `{name}` occurs more than once; only its last value is read.",
            field=name,
            expected="each key once",
            actual="repeated key",
            remediation=f"Keep `{name}` once, with the right value.",
        )
        for name in _repeated_keys("\n".join(lines[1:closing_index]))
    ]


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

    source_id = frontmatter.get("source_id")
    if isinstance(source_id, str) and source_id.strip() and source_id != source_id.strip():
        # The manifest and every tool that follows a record to its source match the id
        # exactly; an id with surrounding whitespace names no source they know.
        violations.append(
            _invalid(
                "`source_id` must not begin or end with whitespace.",
                field="source_id",
                expected="the manifest source id exactly, with no surrounding whitespace",
                actual=source_id,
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


# Usage declarations. A record or its manifest entry that names one of these keys has
# opted into usage control, and only host authority can grant the use it asks for.
CLAIM_KEYS = frozenset({"usage_revision_id", "retrieval_eligible", "training_eligible", "export_eligible", "usage_policy"})


def documents_with_metadata(documents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for document in documents:
        if isinstance(document, dict):
            result.append(document)
            for key in ("metadata", "provenance"):
                if isinstance(document.get(key), dict):
                    result.append(document[key])
    return result


def claims(documents: list[dict[str, Any]], uses: list[str]) -> tuple[list[str], str | None, bool]:
    reasons, revisions = [], set()
    present = False
    for document in documents_with_metadata(documents):
        present |= bool(CLAIM_KEYS & document.keys())
        for use in uses:
            key = use + "_eligible"
            if key in document and document[key] is not True:
                reasons.append("usage_permission_denied" if document[key] is False else "usage_requires_explicit_booleans")
        if "usage_revision_id" in document:
            try:
                revisions.add(digest(document["usage_revision_id"]))
            except EvidenceInvalid:
                reasons.append("invalid_usage_revision_claim")
        # Workspace policy labels never supply authority, even if they look signed.
        if "usage_policy" in document:
            reasons.append("workspace_usage_policy_not_authoritative")
    if len(revisions) > 1:
        reasons.append("conflicting_usage_revision_claims")
    return sorted(set(reasons)), next(iter(revisions)) if len(revisions) == 1 else None, present


def requires_authority(documents: list[dict[str, Any]]) -> bool:
    """An opted-in market profile cannot acquire permissive legacy consumer defaults."""
    return any(value.get("kind") == "market_evidence" or "market_profile" in value or "market_evidence" in value
               for value in documents_with_metadata(documents))


# Evidence profiles. Each profile-bearing kind of record is checked against its original
# evidence, which only the workspace holds; these functions decide whether a record
# declares the profile, and which one, from the record and its manifest entry alone.
EXECUTION_PROFILE = "execution_evidence/v1"
MARKET_PROFILE = "market_evidence/v1"
PACKET_PROFILE = "qualified_context_packet/v1"


class IntakeInvalid(ValueError):
    """Stable refusal reason for an inert delivery, without echoing its contents."""


def execution_profile_for(record: dict[str, Any], normalized: dict[str, Any] | None = None) -> str | None:
    metadata = record.get("metadata") or {}
    if not isinstance(metadata, dict):
        raise EvidenceInvalid("invalid_source_metadata")
    declarations = []
    if record.get("kind") == "execution_evidence":
        declarations.append(EXECUTION_PROFILE)
    if "execution_profile" in metadata:
        declarations.append(metadata["execution_profile"])
    if normalized is not None and normalized.get("execution_evidence") is not None:
        report = normalized["execution_evidence"]
        declarations.append(report.get("profile") if isinstance(report, dict) else None)
    if not declarations:
        return None
    if any(value != EXECUTION_PROFILE for value in declarations):
        raise EvidenceInvalid("unsupported_or_conflicting_execution_profile")
    return EXECUTION_PROFILE


def market_profile_for(record: dict[str, Any], normalized: dict[str, Any] | None = None) -> str | None:
    metadata = record.get("metadata") or {}
    choices = []
    if isinstance(metadata, dict) and "market_profile" in metadata:
        choices.append(metadata["market_profile"])
    if record.get("kind") == "market_evidence":
        choices.append(MARKET_PROFILE)
    if normalized and normalized.get("market_evidence") is not None:
        value = normalized["market_evidence"]
        choices.append(value.get("profile") if isinstance(value, dict) else None)
    if not choices:
        return None
    require(all(choice == MARKET_PROFILE for choice in choices), "unsupported_market_profile")
    return MARKET_PROFILE


def packet_profile_for(config: dict[str, Any], record: dict[str, Any], normalized: dict[str, Any] | None = None) -> str | None:
    metadata = record.get("metadata") or {}
    metadata = metadata if isinstance(metadata, dict) else {}
    integrations = config.get("integrations") or {}
    codebase = integrations.get("codebase_analysis") or {} if isinstance(integrations, dict) else {}
    codebase = codebase if isinstance(codebase, dict) else {}
    declared = []
    if record.get("kind") == "codebase_architecture" and "intake_profile" in codebase:
        declared.append(codebase["intake_profile"])
    if "codebase_intake_profile" in metadata:
        declared.append(metadata["codebase_intake_profile"])
    if normalized is not None and "qualified_context" in normalized and normalized["qualified_context"] is not None:
        report = normalized["qualified_context"]
        declared.append(report.get("profile") if isinstance(report, dict) else None)
    if not declared:
        return None
    if any(value != PACKET_PROFILE for value in declared):
        raise IntakeInvalid("unsupported_or_conflicting_intake_profile")
    return PACKET_PROFILE


def check_manifest_entry(frontmatter: dict[str, Any], manifest_by_id: Mapping[str, dict[str, Any]]) -> list[Violation]:
    """The record agrees with its manifest entry; where the record lives is checked by the workspace."""
    source_id = frontmatter.get("source_id")
    if not isinstance(source_id, str) or not source_id.strip():
        # Reported by the frontmatter check; nothing here can be resolved without it.
        return []
    source_id = source_id.strip()
    violations: list[Violation] = []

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


def _manifest_entry(manifest_by_id: Mapping[str, dict[str, Any]], frontmatter: dict[str, Any]) -> dict[str, Any]:
    """The manifest entry the profile checks read: the one the manifest-entry check resolves.

    The id is stripped as ``check_manifest_entry`` strips it, so a record cannot be matched
    to its entry by one check and to none by another; the frontmatter check refuses the
    padding itself. A record with no usable id reads as having no entry.
    """
    source_id = frontmatter.get("source_id")
    if not isinstance(source_id, str) or not source_id.strip():
        return {}
    return manifest_by_id.get(source_id.strip(), {})


# Whether a record is held to a profile check at all. Broader than the profile functions:
# a record these select is checked even when its declaration turns out to be unsupported,
# so that it is refused for the declaration rather than passed for the lack of one.
def declares_host_capture(record: dict[str, Any], frontmatter: dict[str, Any]) -> bool:
    return not (record.get("kind") != "host_capture" and frontmatter.get("extraction_method") != "host_text"
                and "host_capture" not in frontmatter)


def declares_qualified_packet(config: dict[str, Any], record: dict[str, Any], frontmatter: dict[str, Any]) -> bool:
    metadata = record.get("metadata") or {}
    integrations = config.get("integrations") or {}
    settings = integrations.get("codebase_analysis") or {} if isinstance(integrations, dict) else {}
    return bool(frontmatter.get("qualified_context") is not None
                or isinstance(metadata, dict) and "codebase_intake_profile" in metadata
                or record.get("kind") == "codebase_architecture" and isinstance(settings, dict) and "intake_profile" in settings)


def declares_execution_evidence(record: dict[str, Any], frontmatter: dict[str, Any]) -> bool:
    metadata = record.get("metadata") or {}
    return bool(frontmatter.get("execution_evidence") is not None or record.get("kind") == "execution_evidence"
                or isinstance(metadata, dict) and "execution_profile" in metadata)


def declares_market_evidence(record: dict[str, Any], frontmatter: dict[str, Any]) -> bool:
    metadata = record.get("metadata") or {}
    return bool(frontmatter.get("market_evidence") is not None or record.get("kind") == "market_evidence"
                or isinstance(metadata, dict) and "market_profile" in metadata)


HOST_CAPTURE_REMEDIATION = "Restore the intact original capture and its qualifications, then re-normalize this source."
QUALIFIED_PACKET_REMEDIATION = "Redeliver an intact supported packet and re-normalize it under the current intake policy."
EXECUTION_EVIDENCE_REMEDIATION = "Restore the complete original execution closure and normalize it again."
MARKET_EVIDENCE_REMEDIATION = "Restore the original bounded market delivery and regenerate its scalar view."
USAGE_EVIDENCE_REMEDIATION = "Restore current host authorization and the exact approved normalized bytes."


def unattested_host_capture_issues(record: dict[str, Any], frontmatter: dict[str, Any]) -> list[str]:
    """Host-capture reasons for a record whose original capture cannot be read.

    A capture is only ever accepted against its original bytes, so without them the
    record is refused. The one record that passes is the placeholder the normalizer
    writes for a capture it already refused: failed, unusable, with no capture profile.
    """
    if type(record.get("provenance")) is dict and record["provenance"].get("host_capture", {}).get("schema_version") == "evidence-host-capture/v2":
        return ["capture_normalization_original_or_stored_consistency_invalid"]
    if (frontmatter.get("status") == "failed" and frontmatter.get("evidence_usable") is False
            and frontmatter.get("host_capture") is None and "host_capture_invalid" in (frontmatter.get("unusable_evidence_reasons") or [])):
        return []
    return ["host_capture_original_or_qualifications_invalid"]


def unattested_usage_issues(record: dict[str, Any], normalized: dict[str, Any], *, usage_configured: bool) -> list[str]:
    """Usage reasons for a record whose host authorization cannot be read.

    ``usage_configured`` says whether usage control is configured for the workspace the
    record comes from. Only the workspace and its host know that, so it is stated, not
    looked up. A record with no usage claim is still refused when it is configured, and
    when it declares a market profile, which cannot fall back to permissive defaults.
    """
    reasons, _revision, present = claims([record, normalized], ["retrieval"])
    return reasons or (["usage_original_context_required"] if usage_configured or present or requires_authority([record, normalized]) else [])


def _unattested_profile_issues(profile_for: Any, arguments: tuple[Any, ...], refusal: type[Exception], required: str) -> list[str]:
    try:
        if profile_for(*arguments) is None:
            return []
    except refusal as exc:
        return [str(exc)]
    return [required]


def validate_normalized_record(
    text: str,
    *,
    manifest_by_id: Mapping[str, dict[str, Any]] | None = None,
    config: dict[str, Any] | None = None,
    usage_configured: bool,
) -> list[Violation]:
    """Check one normalized record without its workspace, failing closed.

    ``manifest_by_id`` maps source ids to manifest entries; the record's own entry is
    the one named by its ``source_id``. ``config`` is the workspace configuration, read
    for the codebase-analysis intake profile. ``usage_configured`` says whether usage
    control is configured for the record's workspace.

    The result is what ``_normalized_contract.validate_record`` reports for the same
    record with no project root, when ``usage_configured`` agrees with the workspace,
    except for the checks that read files: the sidecar a ``structured_view`` block binds,
    a sidecar the record does not declare, and whether the record lives at the path its
    ``source_id`` resolves to. A record whose ``source_id`` has no manifest entry is
    refused unless the id is ``manual:``. A record declaring host capture, a
    qualified packet, execution or market evidence, or usage claims is refused for want
    of its originals rather than passed; an empty list is therefore never a statement
    that such a record is sound.
    """
    if type(usage_configured) is not bool:
        raise TypeError("usage_configured must be a bool")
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
    manifest_by_id = manifest_by_id or {}
    config = config or {}
    record = _manifest_entry(manifest_by_id, frontmatter)

    violations = [*_repeated_key_violations(text), *check_frontmatter(frontmatter)]
    if declares_host_capture(record, frontmatter):
        violations.extend(Violation(HOST_CAPTURE_INVALID, reason, field="host_capture", remediation=HOST_CAPTURE_REMEDIATION)
                          for reason in unattested_host_capture_issues(record, frontmatter))
    if declares_qualified_packet(config, record, frontmatter):
        reasons = _unattested_profile_issues(packet_profile_for, (config, record, frontmatter), IntakeInvalid,
                                             "packet_original_context_required")
        violations.extend(Violation(QUALIFIED_PACKET_INVALID, reason, field="qualified_context",
                                    remediation=QUALIFIED_PACKET_REMEDIATION) for reason in reasons)
    if declares_execution_evidence(record, frontmatter):
        reasons = _unattested_profile_issues(execution_profile_for, (record, frontmatter), EvidenceInvalid,
                                             "execution_original_context_required")
        violations.extend(Violation(EXECUTION_EVIDENCE_INVALID, reason, field="execution_evidence",
                                    remediation=EXECUTION_EVIDENCE_REMEDIATION) for reason in reasons)
    if declares_market_evidence(record, frontmatter):
        reasons = _unattested_profile_issues(market_profile_for, (record, frontmatter), EvidenceInvalid,
                                             "market_original_context_required")
        violations.extend(Violation(MARKET_EVIDENCE_INVALID, reason, field="market_evidence",
                                    remediation=MARKET_EVIDENCE_REMEDIATION) for reason in reasons)
    violations.extend(Violation(USAGE_EVIDENCE_INVALID, reason, field="usage_revision_id", remediation=USAGE_EVIDENCE_REMEDIATION)
                      for reason in unattested_usage_issues(record, frontmatter, usage_configured=usage_configured))
    violations.extend(check_format_version(frontmatter))
    violations.extend(check_sections(body))
    violations.extend(check_parse_warnings(frontmatter, body))
    violations.extend(check_rendered_coverage(frontmatter, body))
    block = frontmatter.get("structured_view")
    if block is not None:
        violations.extend(validate_structured_view_block(block))
    violations.extend(check_manifest_entry(frontmatter, manifest_by_id))
    return violations
