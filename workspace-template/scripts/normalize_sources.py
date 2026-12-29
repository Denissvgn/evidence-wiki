#!/usr/bin/env python3
"""Normalize source manifest records into agent-readable Markdown."""

from __future__ import annotations

import os

# Refuse before importing any sibling module, which would write its bytecode into the workspace.
if os.name == "nt":
    raise SystemExit(
        "refused (PLATFORM_UNSUPPORTED): EvidenceWiki runs on Linux and macOS; native Windows is not supported."
    )

import argparse
import base64
import csv
import hashlib
import importlib.metadata
import importlib.util
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlparse

try:
    import yaml
except ImportError as exc:  # pragma: no cover - environment guard
    raise SystemExit("PyYAML is required to read research.yml") from exc


NORMALIZER_NAME = "normalize_sources.py"
NORMALIZER_VERSION = 3
OVERRIDABLE_EVIDENCE_USABILITY_REASONS = {"html_javascript_shell"}
MAX_INCLUDE_DEPTH = 24
MAX_UNRESOLVED_MACROS = 30
PDF_MIN_USEFUL_CHARS = 200
# Scanned/image-only PDF heuristic: when pdftotext ran successfully but yielded
# fewer extracted characters per page than this, the PDF likely needs OCR.
PDF_MIN_CHARS_PER_PAGE = 100
PDF_LAYOUT_TEXT_CACHE: dict[str, str] = {}
PDF_EXTRACTORS = ("pypdf", "poppler")
PDF_DEFAULT_EXTRACTOR = "pypdf"
PDF_EXTRACTION_TIMEOUT_SECONDS = 120
PDF_MAX_INPUT_BYTES = 100 * 1024 * 1024
PDF_MAX_PAGES = 2_000
PDF_MAX_OUTPUT_CHARS = 20_000_000
PDF_MAX_MEMORY_BYTES = 768 * 1024 * 1024
# How the pypdf helper says that it reached the memory limit.
PDF_MEMORY_EXIT_CODE = 3
# HTML extraction consumes at most this many bytes; the reader uses one extra
# byte to detect truncation. No JS rendering, no remote asset fetching.
HTML_MAX_BYTES = 2_000_000
HTML_EXTENSIONS = {".html", ".htm", ".xhtml"}
HTML_SKIP_TAGS = {"script", "style", "nav", "noscript", "template", "svg", "iframe"}
HTML_SHIFT_TAGS = {"sup", "sub"}
HTML_MAX_OPEN_SHIFTS = 8
# Formulas (MathML). A deeper one stays as read; what repeats it in another notation is left out of the text.
HTML_MAX_FORMULA_DEPTH = 32
HTML_MATH_ANNOTATIONS = {"annotation", "annotation-xml"}
# Renderers of formulas show a copy of their own beside the MathML: KaTeX behind it, MathJax in front of it.
HTML_COPY_BEHIND_FORMULA = "katex-html"
HTML_COPY_AHEAD_OF_FORMULA = "mjx-math"
HTML_BLOCK_TAGS = {
    "address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt",
    "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4",
    "h5", "h6", "header", "hr", "li", "main", "ol", "p", "pre", "section",
    "table", "td", "th", "tr", "ul",
}
HTML_MAX_OUTLINE_ENTRIES = 80
HTML_MAX_LINKS = 100
# Classification observations have their own bounds and never replace retained text.
HTML_CONTEXT_MAX_CHARS = 4096
HTML_CONTEXT_MAX_BLOCKS = 128
HTML_CONTEXT_MAX_DEPTH = 64
HTML_CONTEXT_MAX_FORMS = 32
HTML_GATEWAY_MAX_CHARS = 1000
HTML_AUTHENTICATION_MAX_CHARS = 200
HTML_CONTROL_TAGS = {"a", "button", "label", "select", "option"}
HTML_CONTEXT_EXAMPLE_TAGS = {"code", "pre", "blockquote", "q", "kbd", "samp", "textarea"}
HTML_CONTEXT_BOUNDARY_TAGS = HTML_CONTEXT_EXAMPLE_TAGS | HTML_CONTROL_TAGS | {"title"}
HTML_VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr",
}
HTML_MATCHING_HYPHENS = str.maketrans({"\u2010": "-", "\u2011": "-"})
HTML_GATEWAY_MESSAGES = frozenset(
    prefix + message
    for code, message in (("502", "bad gateway"), ("504", "gateway timeout"), ("504", "gateway time-out"))
    for prefix in ("", f"{code} ", f"http {code} ", f"http error {code} ", f"http error {code}: ")
)
HTML_RETRY_MESSAGES = frozenset({"please try again later", "try again later", "please retry later"})
HTML_AUTHENTICATION_ACTIONS = frozenset({"sign in", "sign-in", "log in", "log-in", "login"})
HTML_AUTHENTICATION_MESSAGES = frozenset(
    prefix + action + " to " + destination
    for prefix in ("", "please ")
    for action in HTML_AUTHENTICATION_ACTIONS
    for destination in (
        "continue", "continue reading", "view this page", "view this content", "view the content",
        "read this page", "read this content", "read the content", "access this page", "access this content",
        "access the content",
    )
) | {"authentication required", "login required", "sign-in required", "please enter your password to continue"}
HTML_AUTHENTICATION_LABELS = HTML_AUTHENTICATION_ACTIONS | {
    "password required", "password", "username", "email", "remember me", "forgot password",
}
HTML_AUTHENTICATION_FORM_CUES = HTML_AUTHENTICATION_ACTIONS | HTML_AUTHENTICATION_MESSAGES | {"password required"}
HTML_SHELL_NOTICES = frozenset({
    "enable javascript", "please enable javascript", "please enable javascript to continue",
    "you need to enable javascript to run this app", "javascript required", "javascript is required",
    "javascript is disabled", "404 not found", "page not found", "not found",
    "service unavailable", "temporarily unavailable", "service temporarily unavailable",
    "down for maintenance", "the website is down for maintenance", "maintenance mode", "maintenance in progress",
})
# Tabular extraction caps: input bytes (plus one byte to detect truncation)
# and sample rows rendered into the normalized record.
TABLE_MAX_BYTES = 5_000_000
TABLE_SAMPLE_ROWS = 20
TABLE_MAX_CELL_CHARS = 80
TABLE_TEXT_EXTENSIONS = {".csv", ".tsv"}

SECTION_COMMANDS = {
    "part": 1,
    "chapter": 1,
    "section": 2,
    "subsection": 3,
    "subsubsection": 4,
    "paragraph": 5,
    "subparagraph": 6,
}
INLINE_COMMANDS_WITH_TEXT = {
    "ac",
    "acl",
    "acs",
    "autoref",
    "Cref",
    "cref",
    "emph",
    "href",
    "mbox",
    "nameref",
    "ref",
    "S",
    "sectionref",
    "textbf",
    "textcolor",
    "textit",
    "texorpdfstring",
    "textsc",
    "textsuperscript",
    "texttt",
    "url",
}
DROP_COMMANDS_WITH_ARGS = {
    "addbibresource",
    "affil",
    "author",
    "bibliography",
    "bibliographystyle",
    "caption",
    "cite",
    "citep",
    "citet",
    "documentclass",
    "footnote",
    "graphicspath",
    "icmlaffiliation",
    "icmlauthor",
    "icmlcorrespondingauthor",
    "icmlkeywords",
    "icmltitle",
    "includegraphics",
    "label",
    "newcommand",
    "renewcommand",
    "thanks",
    "title",
    "usepackage",
}
DROP_LINE_COMMANDS = {
    "date",
    "maketitle",
    "newpage",
    "pagebreak",
    "pagestyle",
    "pdfoutput",
    "setcounter",
    "thispagestyle",
    "vspace",
}
LATEX_SYMBOLS = {
    r"\&": "&",
    r"\%": "%",
    r"\$": "$",
    r"\#": "#",
    r"\_": "_",
    r"\{": "{",
    r"\}": "}",
    r"\quad": " ",
    r"\qquad": " ",
    r"\textbackslash": "\\",
    r"~": " ",
}
ENVIRONMENTS_TO_DROP = {
    "algorithm",
    "algorithmic",
    "algorithm2e",
    "align",
    "align*",
    "center",
    "equation",
    "equation*",
    "figure",
    "figure*",
    "lstlisting",
    "picture",
    "table",
    "table*",
    "tabular",
    "tabular*",
    "tabularx",
    "tikzpicture",
}
URL_RE = re.compile(r"https?://[^\s<>{}\"']+")
ARXIV_ID_RE = re.compile(r"^\d{4}\.\d{4,5}(?:v\d+)?$", re.IGNORECASE)
LINK_KINDS = {"repo_link", "web_link"}
CODEBASE_KIND = "codebase_architecture"
CODEBASE_ANALYSIS_DEFAULT_OUTPUT_DIR = "sources/code_wikis"
CODEBASE_JSON_ARTIFACTS = ("context.json", "extract.json", "summary.json")
CODEBASE_TEXT_ARTIFACTS = ("context.md", "extract-summary.md", "summary.md", "README.md", "context.txt")
CODEBASE_ARTIFACT_MANIFEST = "artifact-manifest.json"
CODEBASE_ARTIFACT_MANIFEST_SCHEMA_VERSION = "1"
CODEBASE_MAX_ARTIFACT_FILES = 128
CODEBASE_MAX_ARTIFACT_ENTRIES = 512
CODEBASE_MAX_ARTIFACT_BYTES = 16 * 1024 * 1024
CODEBASE_SUPPORTED_ARTIFACT_SUFFIXES = {".json", ".md", ".txt"}
NORMALIZATION_REPORT_SCHEMA_VERSION = "1.0"
NORMALIZATION_REPORT_DOCUMENT_TYPE = "source_normalization_report"
# Selection method for records handled by a configured external normalizer.
ADAPTER_METHOD = "adapter"

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))
# The contract module owns the record format this script writes, so the version stamped
# into output and the path a source id resolves to are defined in exactly one place.
import _execution_evidence
import _market_evidence
import _qualified_packet
import _raised_digits
from _html_usability_profile import HTML_USABILITY_VERSION, evaluate_html_usability, valid_html_usability_version
from _normalization_config import NormalizationConfigError, adapter_for_kind, normalization_config
from _normalized_contract import (
    NORMALIZED_FORMAT_VERSION,
    STRUCTURED_VIEW_SUFFIX,
    expected_structured_path,
    safe_source_id,
)
from _normalized_contract import (
    validate_record as validate_normalized_record,
)
from _normalizer_adapter import (
    EXTRACTION_METHOD as ADAPTER_EXTRACTION_METHOD,
)
from _normalizer_adapter import (
    AdapterError,
    build_request,
    run_adapter,
)
from _operation_control import OperationControl, checkpoint
from _script_errors import ScriptRefusal, emit_error, emit_refusal, handle_system_exit

# Aliased because this module already has a `content_hash` — that one hashes a record's
# extracted content, this one hashes the sidecar bytes a `structured_view` block binds.
from _structured_view import content_hash as structured_view_content_hash
from _usage_gate import require_host_intake
from _workspace_locks import LockUnavailableError, workspace_lock
from _workspace_module_loader import load_workspace_module
from _yaml_safe import _LOADER_FAILURES
from source_failure_taxonomy import is_unreadable_provenance_reason
from source_failure_taxonomy import unusable_evidence_reasons as delivery_unusable_evidence_reasons
from source_inventory import (
    _bounded_bytes,
    _bounded_context_active,
    _bounded_inputs,
    _bounded_text,
    _capture_input_reader,
    _capture_tree,
    _input_refusal,
    _recheck_inputs,
    _release_owned_output,
    _walk_paths,
    plan_absent_input,
    plan_activity_effect,
    plan_file_effect,
    plan_input_state,
    plan_preserved_effect,
    validate_plan_clock,
)


@dataclass
class IncludeResult:
    text: str
    included_paths: list[str]
    warnings: list[str]


@dataclass
class MediaReference:
    kind: str
    caption: str | None = None
    label: str | None = None
    graphics: list[str] | None = None


@dataclass
class NormalizedSource:
    record: dict[str, Any]
    extraction_method: str
    title: str | None
    authors: list[str]
    abstract: str | None
    outline: list[tuple[int, str]]
    extracted_text: str
    media: list[MediaReference]
    links: list[str]
    bibliography_files: list[str]
    included_paths: list[str]
    warnings: list[str]
    title_confidence: str = "high"
    abstract_confidence: str = "high"
    needs_ocr: bool = False
    title_source: str | None = None
    extracted_title: str | None = None
    pdf_extractor: str | None = None
    pdf_extractor_version: str | None = None
    # Adapter records only: the producing tool's declared identity and its own verdict
    # on the extraction, which the body cannot express.
    adapter_status: str | None = None
    adapter_name: str | None = None
    adapter_version: str | None = None
    rendered_coverage: dict[str, Any] | None = None
    # The uncapped structured rendering of this source, when it has one. It becomes the
    # record's structured-view sidecar; `None` means the record binds no sidecar, which
    # is every source that is not structured evidence.
    structured: dict[str, Any] | None = None
    capture_status: str | None = None
    html_usability_version: int | None = None


@dataclass
class CodebaseArtifactIntake:
    status: str
    artifact_paths: list[str]
    preferred_artifact: Path | None
    manifest_path: str | None
    checksums: list[dict[str, Any]]
    provenance: dict[str, Any] | None
    warnings: list[str]


@dataclass
class PdfAbstractExtraction:
    text: str | None
    confidence: str
    recovered_by_fallback: bool = False


@dataclass(frozen=True)
class PdfExtractor:
    name: str
    version: str
    executable: str | None = None


@dataclass
class PdfExtractionResult:
    reading_text: str
    layout_text: str
    page_count: int
    backend: str
    backend_version: str
    warnings: list[str]
    extractor_ran: bool


@dataclass
class EligibleRecord:
    record: dict[str, Any]
    method: str


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Normalize manifest records into Markdown.")
    parser.add_argument(
        "--project-root",
        default=".",
        help="Research workspace root containing research.yml. Defaults to current directory.",
    )
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument(
        "--source-id",
        action="append",
        default=[],
        metavar="ID",
        help="Normalize one manifest source ID. Repeat to normalize a selected subset.",
    )
    selection.add_argument(
        "--all",
        action="store_true",
        help=(
            "Consider every eligible manifest source. Missing and changed (stale) outputs are "
            "(re)generated; unchanged outputs are skipped unless --force is supplied."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned normalization actions without extracting content or writing files.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite selected normalized records that already exist, even when unchanged.",
    )
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Output format for the normalization run summary. Defaults to text.",
    )
    parser.add_argument(
        "--append-log",
        action="store_true",
        help="Append a compact normalization run summary to log.md.",
    )
    parser.add_argument(
        "--pdf-extractor",
        choices=PDF_EXTRACTORS,
        help=(
            "PDF text extractor. Defaults to sources.pdf_extractor from research.yml, "
            f"then {PDF_DEFAULT_EXTRACTOR}. Poppler must be selected explicitly."
        ),
    )
    return parser.parse_args(argv)


def load_config(project_root: Path) -> dict[str, Any]:
    config_path = project_root / "research.yml"
    if not config_path.exists():
        raise SystemExit(f"Missing config: {config_path}")
    config = yaml.safe_load(_bounded_text(config_path)) or {}
    if not isinstance(config, dict):
        raise SystemExit(f"Invalid config: {config_path}")
    return config


def validate_workspace_relative_path(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SystemExit(f"research.yml {label} must be a non-empty workspace-relative path")
    raw = value.strip()
    normalized = raw.replace("\\", "/")
    parsed = urlparse(normalized)
    if "://" in normalized or parsed.scheme:
        raise SystemExit(f"research.yml {label} must be a workspace-relative path, not a URL: {value}")
    if len(raw) >= 2 and raw[1] == ":" and raw[0].isalpha():
        raise SystemExit(f"research.yml {label} must be a workspace-relative path, not an absolute path: {value}")
    path = PurePosixPath(normalized)
    if path.is_absolute():
        raise SystemExit(f"research.yml {label} must be a workspace-relative path, not an absolute path: {value}")
    if ".." in path.parts:
        raise SystemExit(f"research.yml {label} must be a workspace-relative path without '..': {value}")
    return path.as_posix()


def validate_generated_sources_path(value: Any, label: str) -> str:
    relative = validate_workspace_relative_path(value, label).rstrip("/")
    if relative != "sources" and not relative.startswith("sources/"):
        raise SystemExit(f"research.yml {label} must be under the generated sources/ directory: {value}")
    return relative


def source_paths(config: dict[str, Any]) -> tuple[str, str]:
    sources_config = config.get("sources") or {}
    if not isinstance(sources_config, dict):
        raise SystemExit("research.yml sources must be a mapping")
    manifest_path = validate_workspace_relative_path(
        sources_config.get("manifest_path", "sources/manifest.jsonl"),
        "sources.manifest_path",
    )
    normalized_dir = validate_generated_sources_path(
        sources_config.get("normalized_dir", "sources/normalized"),
        "sources.normalized_dir",
    )
    return manifest_path, normalized_dir


def pdf_extractor_name(config: dict[str, Any], cli_value: str | None = None) -> str:
    if cli_value is not None:
        return cli_value
    sources_config = config.get("sources") or {}
    if not isinstance(sources_config, dict):
        raise SystemExit("research.yml sources must be a mapping")
    value = sources_config.get("pdf_extractor", PDF_DEFAULT_EXTRACTOR)
    if not isinstance(value, str) or value not in PDF_EXTRACTORS:
        choices = ", ".join(PDF_EXTRACTORS)
        raise SystemExit(f"research.yml sources.pdf_extractor must be one of: {choices}")
    return value


def codebase_analysis_config(config: dict[str, Any]) -> dict[str, Any]:
    integrations = config.get("integrations") or {}
    if not isinstance(integrations, dict):
        return {}
    codebase = integrations.get("codebase_analysis") or {}
    return codebase if isinstance(codebase, dict) else {}


def codebase_output_dir(config: dict[str, Any]) -> str:
    value = codebase_analysis_config(config).get("output_dir")
    if isinstance(value, str) and value.strip():
        return validate_generated_sources_path(value, "integrations.codebase_analysis.output_dir")
    return CODEBASE_ANALYSIS_DEFAULT_OUTPUT_DIR


def codebase_provider_from_config(config: dict[str, Any]) -> str | None:
    provider = codebase_analysis_config(config).get("provider")
    return provider.strip() if isinstance(provider, str) and provider.strip() and provider.strip() != "none" else None


def load_manifest(manifest_path: Path) -> list[dict[str, Any]]:
    if not manifest_path.exists():
        raise SystemExit(f"Missing manifest: {manifest_path}")
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(_bounded_text(manifest_path).splitlines(), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SystemExit(f"Invalid JSONL in {manifest_path}:{line_number}: {exc}") from exc
        if not isinstance(record, dict):
            raise SystemExit(f"Invalid manifest record in {manifest_path}:{line_number}: expected object")
        records.append(record)
    return records


def unique_values(values: list[str]) -> list[str]:
    unique: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value not in seen:
            unique.append(value)
            seen.add(value)
    return unique


def today_utc() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def timestamp_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_output_frontmatter(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    text = _bounded_text(path, errors="ignore").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return {}
    # Close on the first line that is exactly `---` so a horizontal rule or a
    # `---`-prefixed value inside the block does not truncate parsing early.
    closing_index = next((index for index in range(1, len(lines)) if lines[index].strip() == "---"), None)
    if closing_index is None:
        return {}
    try:
        frontmatter = yaml.safe_load("\n".join(lines[1:closing_index])) or {}
    except _LOADER_FAILURES:
        return {}
    return frontmatter if isinstance(frontmatter, dict) else {}


def existing_created_date(path: Path) -> str | None:
    created = read_output_frontmatter(path).get("created")
    if isinstance(created, str):
        return created
    if hasattr(created, "isoformat"):
        return str(created.isoformat())
    return None


def stored_raw_fingerprint(path: Path) -> str | None:
    value = read_output_frontmatter(path).get("raw_fingerprint")
    return value if isinstance(value, str) and value else None


def record_raw_fingerprint(record: dict[str, Any]) -> str | None:
    value = record.get("raw_fingerprint")
    return value if isinstance(value, str) and value else None


def stored_normalizer_version(frontmatter: dict[str, Any]) -> int | None:
    normalizer = frontmatter.get("normalizer")
    if not isinstance(normalizer, dict):
        return None
    version = normalizer.get("version")
    return version if isinstance(version, int) and not isinstance(version, bool) else None


def stored_pdf_extractor(frontmatter: dict[str, Any]) -> str | None:
    extractor = frontmatter.get("pdf_extractor")
    if not isinstance(extractor, dict):
        return None
    name = extractor.get("name")
    return name if isinstance(name, str) and name else None


def stored_normalizer_identity(frontmatter: dict[str, Any]) -> tuple[str | None, str | None]:
    """Producer name and version a record claims, both as written."""
    normalizer = frontmatter.get("normalizer")
    if not isinstance(normalizer, dict):
        return None, None
    name = normalizer.get("name")
    version = normalizer.get("version")
    return (
        name if isinstance(name, str) and name else None,
        str(version) if isinstance(version, (str, int)) and not isinstance(version, bool) else None,
    )


# The two extraction methods that can produce a structured-view sidecar: an adapter
# supplies one in its result, and the native tabular path renders one from the parse it
# already runs. Every other method — papers, PDFs, web links, codebases — has no
# structured view to gain, so none of them is touched by the rule below.
STRUCTURED_VIEW_EXTRACTION_METHODS = frozenset({"table_text", ADAPTER_EXTRACTION_METHOD})


def missing_structured_view_key(frontmatter: dict[str, Any]) -> bool:
    """True for a record that could carry a structured view but predates the field.

    Deliberately the narrowest signal that works. `structured_view` is now written
    unconditionally — `null` when there is nothing to bind — so a record missing the key
    entirely was written before sidecars existed. Without this it would stay
    `skipped_existing` forever and never gain the structured view anchor-form grounding
    resolves against. The rule is self-limiting: after one regeneration the key is
    present whatever its value, so it never fires for that record again.

    The two blunter instruments were considered and rejected. Raising NORMALIZER_VERSION
    would re-write every record in the workspace to reach the few that can carry a
    sidecar; raising NORMALIZED_FORMAT_VERSION would invalidate all of them at once,
    since ACCEPTED_NORMALIZED_FORMATS holds a single version.
    """
    if "structured_view" in frontmatter:
        return False
    return frontmatter.get("extraction_method") in STRUCTURED_VIEW_EXTRACTION_METHODS


def unreadable_provenance_reasons(document: dict[str, Any]) -> set[str]:
    reasons = document.get("unusable_evidence_reasons")
    return {reason for reason in reasons if is_unreadable_provenance_reason(reason)} if isinstance(reasons, list) else set()


def is_stale(
    record: dict[str, Any],
    output_path: Path,
    *,
    pdf_extractor: str | None = None,
    adapter: Any = None,
    effective_method: str | None = None,
) -> bool:
    """True when raw inputs or the deterministic extraction profile changed.

    Returns False when the manifest carries no raw fingerprint (links/codebase or
    a pre-fingerprint manifest), unless the normalizer version changed. A stored
    fingerprint that is missing or different counts as stale, which also backfills
    fingerprints into records written before this signal existed. PDF records are
    additionally stale when their explicitly recorded extractor differs from the
    configured extractor; extractor patch versions remain provenance rather than an
    implicit rewrite trigger.

    ``normalizer.version`` is the only rewrite trigger for record shape, so raising
    NORMALIZED_FORMAT_VERSION requires raising NORMALIZER_VERSION with it; otherwise
    records keep claiming a contract version whose shape they no longer have.

    Adapter records are versioned by their adapter, not by this script. Comparing them
    to NORMALIZER_VERSION would mark every one of them stale on every run — the stored
    version is the adapter's, and a string like ``"1.4.0"`` is not this script's integer
    — so each run would re-execute the adapter to reproduce a record it already had.
    They are stale when the configured adapter identity changes or the raw payload does.

    Native HTML also refreshes missing or invalid classification revisions. A future
    revision refuses before writes, including force and dry-run; it is not repairable
    by an older classifier. Both pending selection and explicit selection share this check.

    One further trigger, narrow and one-shot: a record whose extraction method can emit a
    structured-view sidecar but which carries no `structured_view` key at all — see
    ``missing_structured_view_key``.

    A provenance file that became unreadable, or was repaired, is a trigger of its own:
    links and codebase records carry no fingerprint that would show it.
    """
    frontmatter = read_output_frontmatter(output_path)
    if record.get("kind") == "host_capture" and load_workspace_module(_SCRIPT_DIR, "_host_capture_normalization").requires_refresh(record, frontmatter):
        return True
    profile = evaluate_html_usability(
        frontmatter, source_kind=record.get("kind"), effective_method=effective_method,
    )
    if profile.state == "unsupported":
        raise ScriptRefusal(
            "NORMALIZATION_PROFILE_UNSUPPORTED",
            "The selected HTML classification revision needs a compatible producer.",
            exit_code=2, recoverable=True,
            details={"source_id": record_id(record), "reason": profile.reason,
                     "stored_version": frontmatter.get("html_usability_version"),
                     "supported_version": HTML_USABILITY_VERSION},
        )
    if profile.requires_recheck:
        return True
    if missing_structured_view_key(frontmatter):
        return True
    if unreadable_provenance_reasons(frontmatter) != unreadable_provenance_reasons(record):
        return True
    if adapter is not None:
        stored_name, stored_version = stored_normalizer_identity(frontmatter)
        if (stored_name, stored_version) != (adapter.name, adapter.version):
            return True
    elif stored_normalizer_version(frontmatter) != NORMALIZER_VERSION:
        return True
    if pdf_extractor is not None and stored_pdf_extractor(frontmatter) != pdf_extractor:
        return True
    manifest_fingerprint = record_raw_fingerprint(record)
    if manifest_fingerprint is None:
        return False
    stored_fingerprint = frontmatter.get("raw_fingerprint")
    return stored_fingerprint != manifest_fingerprint


def record_id(record: dict[str, Any]) -> str:
    source_id = record.get("id")
    return source_id if isinstance(source_id, str) and source_id else "source"


def is_latex_record(record: dict[str, Any]) -> bool:
    return (
        record.get("kind") == "paper"
        and isinstance(record.get("latex_root"), str)
        and isinstance(record.get("entrypoint"), str)
    )


def is_usable_latex_record(project_root: Path, record: dict[str, Any]) -> bool:
    if not is_latex_record(record):
        return False
    latex_root = project_root / str(record["latex_root"])
    entrypoint = latex_root / str(record["entrypoint"])
    return entrypoint.is_file()


def raw_pdf_value(record: dict[str, Any]) -> str | None:
    raw_pdf = record.get("raw_pdf")
    if isinstance(raw_pdf, str) and raw_pdf.lower().endswith(".pdf"):
        return raw_pdf
    raw_paths = record.get("raw_paths")
    if isinstance(raw_paths, list):
        for raw_path in raw_paths:
            if isinstance(raw_path, str) and raw_path.lower().endswith(".pdf"):
                return raw_path
    return None


def is_pdf_fallback_record(project_root: Path, record: dict[str, Any]) -> bool:
    if raw_pdf_value(record) is None:
        return False
    if record.get("kind") == "pdf":
        return True
    return not is_usable_latex_record(project_root, record)


def safe_workspace_path(project_root: Path, relative_path: str) -> Path | None:
    raw = relative_path.strip()
    normalized = raw.replace("\\", "/")
    parsed = urlparse(normalized)
    if not raw or "://" in normalized or parsed.scheme:
        return None
    if len(raw) >= 2 and raw[1] == ":" and raw[0].isalpha():
        return None
    path = PurePosixPath(normalized)
    if path.is_absolute() or ".." in path.parts:
        return None
    return project_root / path.as_posix()


def record_metadata(record: dict[str, Any]) -> dict[str, Any]:
    metadata = record.get("metadata")
    return metadata if isinstance(metadata, dict) else {}


def complete_evidence_usability_override(provenance: dict[str, Any]) -> dict[str, Any] | None:
    value = provenance.get("evidence_usability_override")
    if not isinstance(value, dict) or value.get("usable") is not True:
        return None
    for key in ("reviewed_by", "reviewed_at", "reason"):
        if not isinstance(value.get(key), str) or not value[key].strip():
            return None
    return value


def record_unusable_evidence_reasons(record: dict[str, Any]) -> list[str]:
    """Preserve refusals; an applied-override marker alone never clears an explicit refusal."""
    reasons: list[str] = []
    override_cleared_reasons = False
    execution = record_metadata(record).get("execution_evidence")
    if isinstance(execution, dict) and execution.get("valid") is not True:
        reasons.append("execution_evidence_invalid")
    qualified = record_metadata(record).get("qualified_context")
    if isinstance(qualified, dict) and (qualified.get("valid") is not True or qualified.get("policy_satisfied") is not True):
        reasons.append("qualified_packet_policy_not_satisfied")
    explicit = record.get("unusable_evidence_reasons")
    if isinstance(explicit, list):
        reasons.extend(reason for reason in explicit if isinstance(reason, str) and reason.strip())
    provenance = record.get("provenance")
    if isinstance(provenance, dict):
        reasons.extend(delivery_unusable_evidence_reasons(provenance))
        override = complete_evidence_usability_override(provenance)
        if override is not None and reasons:
            remaining = [
                reason for reason in reasons if reason not in OVERRIDABLE_EVIDENCE_USABILITY_REASONS
            ]
            override_cleared_reasons = len(remaining) != len(reasons) and not remaining
            if override_cleared_reasons:
                provenance["evidence_usability_override_applied"] = True
            else:
                provenance.pop("evidence_usability_override_applied", None)
            reasons = remaining
        elif override is None:
            provenance.pop("evidence_usability_override_applied", None)
    if record.get("evidence_usable") is False and not reasons:
        if not override_cleared_reasons:
            reasons.append("evidence_usable:false")
    if reasons and isinstance(provenance, dict):
        provenance.pop("evidence_usability_override_applied", None)
    return unique_values(reasons)


def apply_record_usability_override(record: dict[str, Any]) -> None:
    reasons = record_unusable_evidence_reasons(record)
    if reasons:
        record["evidence_usable"] = False
        record["unusable_evidence_reasons"] = reasons
        return
    provenance = record.get("provenance")
    if isinstance(provenance, dict) and provenance.get("evidence_usability_override_applied") is True:
        record["evidence_usable"] = True
        record.pop("unusable_evidence_reasons", None)


def set_record_unusable_evidence(record: dict[str, Any], reasons: list[str]) -> None:
    cleaned = unique_values([reason for reason in reasons if isinstance(reason, str) and reason.strip()])
    if not cleaned:
        return
    record["evidence_usable"] = False
    record["unusable_evidence_reasons"] = cleaned
    apply_record_usability_override(record)


def record_url(record: dict[str, Any]) -> str | None:
    url = record.get("url")
    if not isinstance(url, str):
        return None
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return url


def is_link_record(record: dict[str, Any]) -> bool:
    return record.get("kind") in LINK_KINDS and record_url(record) is not None


def is_codebase_record(record: dict[str, Any]) -> bool:
    return record.get("kind") == CODEBASE_KIND


def link_provider(record: dict[str, Any]) -> str | None:
    metadata = record_metadata(record)
    host = metadata.get("host")
    if not isinstance(host, str):
        url = record_url(record)
        host = urlparse(url).netloc.lower().removeprefix("www.") if url else ""
    if record.get("kind") == "repo_link" and host == "github.com":
        return "github"
    return host or None


def repo_full_name(record: dict[str, Any]) -> str | None:
    value = record_metadata(record).get("repo_full_name")
    return value if isinstance(value, str) and value else None


def codebase_repo(record: dict[str, Any]) -> str | None:
    repo = repo_full_name(record)
    if repo:
        return repo
    metadata = record_metadata(record)
    for key in ("codebase_repo", "repo_name"):
        value = metadata.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    url = record_url(record)
    return url


def codebase_provider(record: dict[str, Any]) -> str | None:
    metadata = record_metadata(record)
    provider = metadata.get("provider") or metadata.get("codebase_tool")
    if isinstance(provider, str) and provider.strip():
        return provider.strip()
    source_type = metadata.get("codebase_source_type")
    if source_type == "local_repo":
        return "local"
    if source_type == "code_archive":
        return "archive"
    return link_provider(record)


def link_title(record: dict[str, Any]) -> str:
    url = record_url(record)
    repo = repo_full_name(record)
    if repo:
        return repo
    if url:
        parsed = urlparse(url)
        path = parsed.path.strip("/")
        return f"{parsed.netloc.lower().removeprefix('www.')}/{path}".rstrip("/")
    return str(record.get("id", "link"))


def codebase_title(record: dict[str, Any]) -> str:
    repo = codebase_repo(record)
    if repo:
        return repo
    raw_values = record.get("raw_paths")
    if isinstance(raw_values, list):
        for raw_path in raw_values:
            if isinstance(raw_path, str) and raw_path.strip():
                return PurePosixPath(raw_path).name or raw_path
    return str(record.get("id", "codebase"))


def html_raw_path(record: dict[str, Any]) -> str | None:
    raw_paths = record.get("raw_paths")
    if isinstance(raw_paths, list):
        for raw_path in raw_paths:
            if isinstance(raw_path, str) and PurePosixPath(raw_path).suffix.lower() in HTML_EXTENSIONS:
                return raw_path
    return None


def table_raw_path(record: dict[str, Any]) -> str | None:
    raw_paths = record.get("raw_paths")
    if isinstance(raw_paths, list):
        for raw_path in raw_paths:
            if isinstance(raw_path, str) and PurePosixPath(raw_path).suffix.lower() in TABLE_TEXT_EXTENSIONS:
                return raw_path
    return None


def normalization_method(
    project_root: Path,
    record: dict[str, Any],
    adapters: tuple[Any, ...] = (),
) -> str | None:
    """Which extractor handles a record, or ``None`` when nothing does.

    Adapters are consulted last: `_normalization_config` already refuses to map a kind
    this package extracts itself, so an adapter fills a gap rather than shadowing a
    built-in extractor. Callers that pass no adapters get the pre-adapter behaviour.
    """
    if record.get("kind") == "host_capture":
        host = load_workspace_module(_SCRIPT_DIR, "_host_capture_normalization")
        return host.format_method(record) or "host_text"
    try:
        execution_profile = _execution_evidence.profile_for(record)
    except _execution_evidence.EvidenceInvalid:
        execution_profile = True
    if execution_profile:
        return "execution"
    try:
        market_profile = _market_evidence.profile_for(record)
    except _market_evidence.EvidenceInvalid:
        market_profile = True
    if market_profile:
        return "market"
    if is_codebase_record(record):
        return "codebase"
    if is_latex_record(record):
        if is_usable_latex_record(project_root, record) or raw_pdf_value(record) is None:
            return "latex"
        if is_pdf_fallback_record(project_root, record):
            return "pdf"
        return None
    if is_pdf_fallback_record(project_root, record):
        return "pdf"
    if is_link_record(record):
        return "link"
    if record.get("kind") == "html" and html_raw_path(record) is not None:
        return "html"
    if record.get("kind") == "docx" and any(PurePosixPath(path).suffix.lower() == ".docx" for path in record_raw_paths(record)):
        return "docx"
    if record.get("kind") == "table" and table_raw_path(record) is not None:
        return "table"
    if adapters and adapter_for_kind(adapters, record.get("kind")) is not None:
        return ADAPTER_METHOD
    return None


def eligible_records(
    project_root: Path,
    records: list[dict[str, Any]],
    adapters: tuple[Any, ...] = (),
) -> list[EligibleRecord]:
    eligible: list[EligibleRecord] = []
    for record in records:
        method = normalization_method(project_root, record, adapters)
        if method:
            eligible.append(EligibleRecord(record=record, method=method))
    return eligible


def records_by_source_id(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    indexed: dict[str, dict[str, Any]] = {}
    for record in records:
        source_id = record.get("id")
        if isinstance(source_id, str) and source_id not in indexed:
            indexed[source_id] = record
    return indexed


def eligible_by_source_id(records: list[EligibleRecord]) -> dict[str, EligibleRecord]:
    indexed: dict[str, EligibleRecord] = {}
    for item in records:
        source_id = record_id(item.record)
        if source_id not in indexed:
            indexed[source_id] = item
    return indexed


def normalized_output_path_for_record(record: dict[str, Any], normalized_root: Path) -> Path:
    return normalized_root / f"{safe_source_id(record_id(record))}.md"


def staleness_adapter(item: EligibleRecord, adapters: tuple[Any, ...]) -> Any:
    """The adapter that owns a record's freshness, or ``None`` for native output."""
    if item.method != ADAPTER_METHOD:
        return None
    return adapter_for_kind(adapters, item.record.get("kind"))


def select_eligible_records(
    args: argparse.Namespace,
    records: list[dict[str, Any]],
    eligible: list[EligibleRecord],
    normalized_root: Path,
    *,
    pdf_extractor: str | None = None,
    adapters: tuple[Any, ...] = (),
) -> tuple[list[EligibleRecord], int, str]:
    by_id = records_by_source_id(records)
    eligible_by_id = eligible_by_source_id(eligible)
    if args.source_id:
        selected: list[EligibleRecord] = []
        for source_id in unique_values(args.source_id):
            # All-or-nothing, and said outright. Both refusals fire before anything is
            # written, so a batch that names one bad id writes none of the good ones --
            # which is the right direction when the caller named the ids: a run that
            # quietly skipped one would report success for work it did not do, and the
            # order that required that source would fail later with nothing pointing here.
            # `--all` keeps its own behaviour, where an unsupported record is a count in
            # the summary rather than a refusal, because there the caller named no ids.
            if source_id not in by_id:
                raise SystemExit(
                    f"Unknown source id: {source_id} — the evidence manifest holds no record with that id. "
                    "No normalized records were written."
                )
            item = eligible_by_id.get(source_id)
            if not item:
                raise SystemExit(
                    f"Source id is not eligible for normalization: {source_id} — this package has no "
                    "extractor for that record's kind, or the raw evidence its kind requires is missing. "
                    "No normalized records were written."
                )
            selected.append(item)
        return selected, 0, "source_id"

    skipped_unsupported = len(records) - len(eligible)
    if args.all:
        return eligible, skipped_unsupported, "all"

    pending: list[EligibleRecord] = []
    for item in eligible:
        output_path = normalized_output_path_for_record(item.record, normalized_root)
        desired_pdf_extractor = pdf_extractor if item.method == "pdf" else None
        if not output_path.exists() or is_stale(
            item.record,
            output_path,
            pdf_extractor=desired_pdf_extractor,
            adapter=staleness_adapter(item, adapters),
            effective_method=item.method,
        ):
            pending.append(item)
    return pending, skipped_unsupported, "pending"


def normalize_selected_record(
    project_root: Path,
    config: dict[str, Any],
    item: EligibleRecord,
    pdf_extractor: PdfExtractor | str | None = None,
    *,
    pdftotext_path: str | None = None,
) -> NormalizedSource:

    require_host_intake(config, [item.record])
    if item.record.get("kind") == "host_capture":
        return normalize_host_capture_record(project_root, item.record, pdf_extractor=pdf_extractor)
    if pdftotext_path is not None:
        if pdf_extractor is not None:
            raise TypeError("pass pdf_extractor or pdftotext_path, not both")
        # Compatibility for callers of the pre-v2 library helper. New code
        # should pass an explicit PdfExtractor or use the configured default.
        pdf_extractor = pdftotext_path
    if item.method == "latex":
        return normalize_latex_record(project_root, item.record)
    if item.method == "pdf":
        selected_extractor = pdf_extractor or resolve_pdf_extractor(pdf_extractor_name(config))
        return normalize_pdf_record(project_root, item.record, selected_extractor)
    if item.method == "link":
        return normalize_link_record(item.record)
    if item.method == "html":
        return normalize_html_record(project_root, item.record)
    if item.method == "docx":
        return normalize_docx_record(project_root, item.record)
    if item.method == "table":
        return normalize_table_record(project_root, item.record)
    if item.method == "codebase":
        return normalize_codebase_record(project_root, config, item.record)
    if item.method == "execution":
        return normalize_execution_record(project_root, config, item.record)
    if item.method == "market":
        return normalize_market_record(project_root, config, item.record)
    if item.method == ADAPTER_METHOD:
        return normalize_adapter_record(project_root, config, item.record)
    raise RuntimeError(f"Unsupported normalization method: {item.method}")


def record_raw_paths(record: dict[str, Any]) -> list[str]:
    value = record.get("raw_paths")
    if not isinstance(value, list):
        return []
    return [path for path in value if isinstance(path, str) and path]


def normalize_host_capture_record(project_root: Path, record: dict[str, Any], *, pdf_extractor=None) -> NormalizedSource:
    profile = record.get("provenance", {}).get("host_capture", {})
    if profile.get("schema_version") == "evidence-host-capture/v2":
        return load_workspace_module(_SCRIPT_DIR, "_host_capture_normalization").normalize(project_root, record, pdf_extractor=pdf_extractor)
    capture = load_workspace_module(_SCRIPT_DIR, "_host_capture")
    metadata = record.setdefault("metadata", {})
    warnings = manifest_warnings(record)
    try:
        inspected = capture.inspect_record(project_root, record,
            **({"read_input": _capture_input_reader} if _bounded_bytes_available() else {}))
        profile = inspected["profile"]
        metadata["host_capture"] = profile
        if inspected["unusable_reasons"]:
            set_record_unusable_evidence(record, inspected["unusable_reasons"])
        content = inspected["content"]
        status = "failed" if not content.strip() else "content_extracted" if inspected["complete"] else "partial"
        title, url = profile["title"], profile["origin_url"]
        warnings.append("Host origin, scope, completeness and rights are caller declarations; captured bytes are checked independently.")
        if not inspected["complete"]:
            warnings.append("The capture is not a complete primary document: " + profile["content_kind"] + "/" + profile["completeness"] + ".")
    except (ValueError, TypeError, KeyError):
        metadata["host_capture"] = None
        set_record_unusable_evidence(record, ["host_capture_invalid"])
        content, status, title, url = "", "failed", record_id(record), None
        warnings.append("Host capture bytes or provenance are invalid; restore the original capture and re-inventory this source.")
    return NormalizedSource(record=record, extraction_method="host_text", title=title, authors=[],
        abstract="Host-provided text with explicit capture qualifications.", outline=[], extracted_text=content,
        media=[], links=[url] if url else [], bibliography_files=[], included_paths=[], warnings=unique_values(warnings),
        capture_status=status)


def normalize_adapter_record(
    project_root: Path,
    config: dict[str, Any],
    record: dict[str, Any],
    adapters: tuple[Any, ...] | None = None,
) -> NormalizedSource:
    """Normalize one record through the external adapter configured for its kind.

    The adapter supplies content; this function supplies none of the record's identity.
    Everything the rest of the workspace trusts — the producer stamped into
    `normalizer`, the raw fingerprint, the section structure — is derived here from the
    manifest and the validated response, so a buggy adapter cannot make a record claim
    more than it earned.
    """

    require_host_intake(config, [record])
    configured = normalization_config(config)["adapters"] if adapters is None else adapters
    source_id = record_id(record)
    adapter = adapter_for_kind(configured, record.get("kind"))
    if adapter is None:
        raise AdapterError(f"{source_id}: no normalizer adapter is configured for kind {record.get('kind')!r}")

    raw_paths_value = record_raw_paths(record)
    request = build_request(
        project_root,
        record,
        raw_paths=raw_paths_value,
        normalized_format=NORMALIZED_FORMAT_VERSION,
    )
    result = run_adapter(adapter, request, source_id=source_id, project_root=project_root)

    return NormalizedSource(
        record=record,
        extraction_method=ADAPTER_EXTRACTION_METHOD,
        title=result.title or source_id,
        authors=[],
        abstract=result.abstract,
        outline=list(result.outline),
        extracted_text=result.body_markdown,
        media=[],
        links=[],
        bibliography_files=[],
        included_paths=[],
        warnings=list(result.warnings),
        # A `partial` adapter result must not read as a clean extraction. `status_for`
        # infers status from the body alone, which cannot see that the adapter capped
        # or dropped content, so the adapter's own verdict is carried in a warning the
        # renderer and the report both surface.
        adapter_status=result.status,
        adapter_name=result.name,
        adapter_version=result.version,
        rendered_coverage=result.rendered_coverage,
        structured=result.structured,
    )


def resolve_include_path(current_file: Path, include_name: str) -> Path:
    candidate = include_name.strip().replace("\\", "/")
    path = PurePosixPath(candidate)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"unsafe include path: {include_name}")
    resolved = current_file.parent / path.as_posix()
    if resolved.is_file() or resolved.name.endswith(".tex"):
        return resolved
    return Path(str(resolved) + ".tex")


def strip_comments(text: str) -> str:
    lines: list[str] = []
    for line in text.splitlines():
        escaped = False
        kept: list[str] = []
        for char in line:
            if char == "%" and not escaped:
                break
            kept.append(char)
            escaped = char == "\\" and not escaped
            if char != "\\":
                escaped = False
        lines.append("".join(kept))
    return "\n".join(lines)


def read_latex_with_includes(
    project_root: Path,
    latex_root: Path,
    path: Path,
    visited: set[Path] | None = None,
    depth: int = 0,
) -> IncludeResult:
    visited = visited or set()
    warnings: list[str] = []
    included_paths: list[str] = []
    try:
        resolved_path = path.resolve()
    except OSError:
        resolved_path = path

    rel_label = relative_label(project_root, path)
    if depth > MAX_INCLUDE_DEPTH:
        return IncludeResult(
            text=f"\n\n[Include skipped: {rel_label}]\n\n",
            included_paths=[],
            warnings=[f"{rel_label}: include depth exceeded {MAX_INCLUDE_DEPTH}"],
        )
    if resolved_path in visited:
        return IncludeResult(
            text=f"\n\n[Include skipped: {rel_label}]\n\n",
            included_paths=[],
            warnings=[f"{rel_label}: cyclic include skipped"],
        )
    if not path.is_file():
        return IncludeResult(
            text=f"\n\n[Missing include: {rel_label}]\n\n",
            included_paths=[],
            warnings=[f"{rel_label}: include file not found"],
        )
    if not path.resolve().is_relative_to(latex_root.resolve()):
        return IncludeResult(
            text=f"\n\n[Include skipped outside bundle: {rel_label}]\n\n",
            included_paths=[],
            warnings=[f"{rel_label}: include path resolves outside LaTeX bundle"],
        )

    visited.add(resolved_path)
    included_paths.append(rel_label)
    try:
        text = _bounded_text(path, errors="ignore")
    except OSError as exc:
        return IncludeResult(
            text=f"\n\n[Unreadable include: {rel_label}]\n\n",
            included_paths=[],
            warnings=[f"{rel_label}: cannot read include file: {exc}"],
        )

    text = strip_comments(text)

    def replace_include(match: re.Match[str]) -> str:
        command = match.group(1)
        include_name = match.group(2)
        try:
            include_path = resolve_include_path(path, include_name)
        except ValueError as exc:
            warnings.append(f"{rel_label}: {exc}")
            return f"\n\n[Skipped unsafe {command}: {include_name}]\n\n"
        result = read_latex_with_includes(project_root, latex_root, include_path, visited, depth + 1)
        included_paths.extend(result.included_paths)
        warnings.extend(result.warnings)
        include_label = relative_label(project_root, include_path)
        return f"\n\n% BEGIN {command} {include_label}\n{result.text}\n% END {command} {include_label}\n\n"

    expanded = re.sub(r"\\(input|include)\s*\{([^{}]+)\}", replace_include, text)
    return IncludeResult(expanded, unique_values(included_paths), unique_values(warnings))


def relative_label(project_root: Path, path: Path) -> str:
    try:
        return path.relative_to(project_root).as_posix()
    except ValueError:
        return path.as_posix()


def balanced_argument(text: str, command: str, start: int = 0) -> tuple[str, int] | None:
    match = re.search(rf"\\{re.escape(command)}\*?\s*(?:\[[^\]]*\]\s*)*\{{", text[start:])
    if not match:
        return None
    open_index = start + match.end() - 1
    depth = 0
    escaped = False
    for index in range(open_index, len(text)):
        char = text[index]
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[open_index + 1 : index], index + 1
    return None


def first_balanced_argument(text: str, commands: list[str]) -> str | None:
    candidates: list[tuple[int, str]] = []
    for command in commands:
        match = re.search(rf"\\{re.escape(command)}\*?\s*(?:\[[^\]]*\]\s*)*\{{", text)
        if not match:
            continue
        value = balanced_argument(text, command)
        if value:
            candidates.append((match.start(), value[0]))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    return candidates[0][1]


def all_balanced_arguments(text: str, command: str) -> list[str]:
    values: list[str] = []
    start = 0
    while True:
        match = re.search(rf"\\{re.escape(command)}\*?\s*(?:\[[^\]]*\]\s*)*\{{", text[start:])
        if not match:
            break
        absolute_start = start + match.start()
        result = balanced_argument(text, command, absolute_start)
        if not result:
            break
        values.append(result[0])
        start = result[1]
    return values


def environment_blocks(text: str, environment: str) -> list[str]:
    pattern = re.compile(
        rf"\\begin\{{{re.escape(environment)}\}}(?P<body>.*?)\\end\{{{re.escape(environment)}\}}",
        re.DOTALL,
    )
    return [match.group("body") for match in pattern.finditer(text)]


def first_environment(text: str, environments: list[str]) -> str | None:
    candidates: list[tuple[int, str]] = []
    for environment in environments:
        pattern = re.compile(
            rf"\\begin\{{{re.escape(environment)}\}}(?P<body>.*?)\\end\{{{re.escape(environment)}\}}",
            re.DOTALL,
        )
        match = pattern.search(text)
        if match:
            candidates.append((match.start(), match.group("body")))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    return candidates[0][1]


def document_body(text: str) -> str:
    begin = re.search(r"\\begin\{document\}", text)
    if begin:
        text = text[begin.end() :]
    end = re.search(r"\\end\{document\}", text)
    if end:
        text = text[: end.start()]
    return text


# "\textsuperscript{1}/\textsubscript{2}" is one half.
LATEX_FRACTION_RE = re.compile(r"\\textsuperscript\s*\{(\d+)\}\s*(/|⁄)\s*\\textsubscript\s*\{(\d+)\}")
LATEX_SUBSCRIPT_RE = re.compile(r"\\textsubscript\s*\{([^{}]*)\}")


# Fractions of two plain numbers, "\frac{1}{2}" or "\frac12". One that has, or stands in, a script stays visible,
# as does one inside another fraction or a root: "1/2" would be read as something else there. A written one stands
# between these two noncharacters until the commands and braces around it are gone and its neighbours show.
_LATEX_NUMBER = r"(?:\s*\{\s*(\d+(?:[.,]\d+)*)\s*\}|\s*(\d))"
_LATEX_OPTION = r"\[[^\]]{0,64}\]"  # bounded, so that brackets that are never closed cost no more than closed ones
FRACTION_OPEN, FRACTION_CLOSE = "\ufdd0", "\ufdd1"
LATEX_GROUPS_RE = re.compile(
    rf"(?P<fraction>(?P<script>[\^_]\s*)?\\(?:[tdc]?frac|nicefrac|sfrac)(?![A-Za-z])\*?(?:\s*{_LATEX_OPTION})?"
    rf"{_LATEX_NUMBER}{_LATEX_NUMBER}(?!\s*[\^_]))"
    r"|\\[\\{}]"
    r"|(?P<open>(?P<holds>[\^_]\s*|\\(?:[a-z]*frac|[a-z]*binom|sqrt|textsu(?:per|b)script)\*?\s*"
    rf"(?:{_LATEX_OPTION}\s*)?)?\{{)"
    r"|(?P<close>\})"
)
LATEX_MARKED_FRACTION_RE = re.compile(
    rf"(/[ \t]*)?{FRACTION_OPEN}([^{FRACTION_OPEN}{FRACTION_CLOSE}]*){FRACTION_CLOSE}(?=([ \t]*/)?)"
)
LATEX_FRACTION_BEHIND_DIGIT_RE = re.compile(rf"(?<=[\d⁰¹²³⁴⁵⁶⁷⁸⁹₀-₉]){FRACTION_OPEN}+(?=[\d(])")


def write_latex_fractions(text: str) -> str:
    pieces, done, groups, again = [], 0, [], -1
    for token in LATEX_GROUPS_RE.finditer(text):
        if token["open"]:
            holds = "command" if (token["holds"] or "").startswith("\\") else "script" if token["holds"] else None
            if again >= 0 and not text[again : token.start()].strip():
                holds = "script"  # the second argument
            again = -1
            groups.append(holds or (groups[-1] and "script" if groups else None))
        elif token["close"]:
            if groups and groups.pop() == "command":
                again = token.end()
        elif token["fraction"] and not token["script"] and not (groups and groups[-1]):
            top, bottom = token[3] or token[4], token[5] or token[6]
            pieces += [text[done : token.start()], f"{FRACTION_OPEN}{top}/{bottom}{FRACTION_CLOSE}"]
            done = token.end()
    return "".join([*pieces, text[done:]])


def set_latex_fractions(text: str) -> str:
    """Take the marks off written fractions: brackets beside a "/", a blank where two numbers would run together."""
    def bracketed(match: re.Match[str]) -> str:
        fraction = f"({match[2]})" if match[1] or match[3] else match[2]
        return f"{match[1] or ''}{FRACTION_OPEN}{fraction}{FRACTION_OPEN}"

    text = LATEX_MARKED_FRACTION_RE.sub(bracketed, text)
    return LATEX_FRACTION_BEHIND_DIGIT_RE.sub(" ", text).replace(FRACTION_OPEN, "")


def shift_latex_digits(text: str, tag: str) -> str | None:
    """The argument of a superscript or subscript command with raised or lowered digits, or ``None``."""
    parts = [text.replace("{", "").replace("}", "")]
    return parts[0] if _raised_digits.set_off(parts, 0, 1, tag, {}) else None


def latex_to_plain(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\$\$(.*?)\$\$", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"\$(.*?)\$", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"\\\[(.*?)\\\]", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"\\\((.*?)\\\)", r"\1", text, flags=re.DOTALL)
    text = re.sub(rf"\\\\(?:{_LATEX_OPTION})?", "\n", text)
    # "1\,000" is one number, with a narrow no-break space.
    text = re.sub(r"(?<=\d)\\,(?=\d)", "\u202f", text)
    text = write_latex_fractions(text)

    for symbol, replacement in LATEX_SYMBOLS.items():
        text = text.replace(symbol, replacement)

    text = LATEX_FRACTION_RE.sub(lambda match: _latex_fraction(match), text)
    text = replace_known_inline_commands(text)
    # Only digits make the command go; a subscript of letters stays as it is.
    text = LATEX_SUBSCRIPT_RE.sub(lambda match: shift_latex_digits(match[1], "sub") or match[0], text)
    text = drop_known_commands(text)
    text = re.sub(r"\\begin\{[^{}]+\}", "\n", text)
    text = re.sub(r"\\end\{[^{}]+\}", "\n", text)
    text = re.sub(r"\\[a-zA-Z@]+(\*?)", lambda match: "\\" + match.group(0).lstrip("\\") if match.group(0) else "", text)
    text = text.replace("{", "").replace("}", "")
    text = set_latex_fractions(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return "\n".join(line.strip() for line in text.strip().splitlines()).strip()


def _latex_fraction(match: re.Match[str]) -> str:
    return f"{FRACTION_OPEN}{match[1]}{match[2]}{match[3]}{FRACTION_CLOSE}"


def replace_known_inline_commands(text: str) -> str:
    changed = True
    while changed:
        changed = False
        for command in sorted(INLINE_COMMANDS_WITH_TEXT):
            result = replace_command_with_last_argument(text, command)
            if result != text:
                changed = True
                text = result
    return text


def replace_command_with_last_argument(text: str, command: str) -> str:
    pattern = re.compile(rf"\\{re.escape(command)}\*?\s*(?:\[[^\]]*\]\s*)*\{{")
    output: list[str] = []
    index = 0
    while True:
        match = pattern.search(text, index)
        if not match:
            output.append(text[index:])
            break
        result = balanced_argument(text, command, match.start())
        if not result:
            output.append(text[index:])
            break
        argument, end = result
        second_argument = None
        if command in {"href", "texorpdfstring", "textcolor"}:
            after = re.match(r"\s*\{", text[end:])
            if after:
                next_result = read_braced_at(text, end + after.end() - 1)
                if next_result:
                    second_argument, end = next_result
        output.append(text[index : match.start()])
        if command == "textsuperscript":
            argument = shift_latex_digits(argument, "sup") or argument
        output.append(second_argument if second_argument is not None else argument)
        index = end
    return "".join(output)


def read_braced_at(text: str, open_index: int) -> tuple[str, int] | None:
    if open_index >= len(text) or text[open_index] != "{":
        return None
    depth = 0
    escaped = False
    for index in range(open_index, len(text)):
        char = text[index]
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[open_index + 1 : index], index + 1
    return None


def drop_known_commands(text: str) -> str:
    for command in sorted(DROP_COMMANDS_WITH_ARGS):
        text = drop_command_arguments(text, command)
    for command in sorted(DROP_LINE_COMMANDS):
        text = re.sub(rf"\\{re.escape(command)}\*?(?:\s*\[[^\]]*\])?(?:\s*\{{[^{{}}]*\}})?", " ", text)
    return text


def drop_command_arguments(text: str, command: str) -> str:
    pattern = re.compile(rf"\\{re.escape(command)}\*?\s*(?:\[[^\]]*\]\s*)*\{{")
    output: list[str] = []
    index = 0
    while True:
        match = pattern.search(text, index)
        if not match:
            output.append(text[index:])
            break
        result = balanced_argument(text, command, match.start())
        if not result:
            output.append(text[index:])
            break
        output.append(text[index : match.start()])
        index = result[1]
    return "".join(output)


def normalize_title(value: str | None, fallback: str) -> str:
    if not value:
        return fallback
    title = metadata_to_plain(value)
    title = re.sub(r"\s+", " ", title).strip()
    return title or fallback


def metadata_to_plain(text: str) -> str:
    for command in ("color", "definecolor"):
        text = drop_command_arguments(text, command)
    text = re.sub(
        r"\\(?:bfseries|itshape|scshape|sffamily|rmfamily|ttfamily|small|footnotesize|scriptsize|normalsize|large|Large|LARGE|huge|Huge)\b",
        " ",
        text,
    )
    text = latex_to_plain(text)
    text = re.sub(r"\\[A-Za-z@]+", " ", text)
    return single_line(text)


def extract_authors(text: str) -> list[str]:
    author_block = first_balanced_argument(text, ["author"])
    authors: list[str] = []
    if author_block:
        authors = split_author_block(author_block)
    if authors:
        return authors

    icml_authors = all_balanced_arguments(text, "icmlauthor")
    for author in icml_authors:
        plain = latex_to_plain(author)
        if plain:
            authors.append(plain)
    return unique_values(authors)


def split_author_block(author_block: str) -> list[str]:
    cleaned = author_block
    raw_lines = re.split(r"\\\\", cleaned)
    author_lines: list[str] = []
    for line in raw_lines:
        line_lower = line.lower()
        looks_like_affiliation = (
            "$^" in line
            or "\\texttt" in line_lower
            or "college" in line_lower
            or "department" in line_lower
            or "gmail" in line_lower
            or "laboratory" in line_lower
            or "ministry" in line_lower
            or "school" in line_lower
            or "university" in line_lower
        )
        if looks_like_affiliation and author_lines:
            break
        author_lines.append(line)
    cleaned = "\n".join(author_lines)
    cleaned = re.sub(r"\\thanks\s*\{.*?\}", "", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"\\texttt\s*\{.*?\}", "", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"\$[^$]*\$", "", cleaned)
    cleaned = re.sub(r"\\\[[^\]]*\]", "", cleaned)
    cleaned = cleaned.replace(r"\and", "\n")
    cleaned = cleaned.replace(r"\qquad", "\n")
    cleaned = cleaned.replace(r"\quad", "\n")
    cleaned = re.sub(r"\\\\", "\n", cleaned)
    parts = [part.strip() for part in re.split(r"\n|,|\band\b", cleaned) if part.strip()]
    authors: list[str] = []
    for part in parts:
        plain = metadata_to_plain(part)
        # The numbers of affiliations, plain or raised.
        number = r"[\d⁰¹²³⁴⁵⁶⁷⁸⁹]+"
        plain = re.sub(rf"\s*{number}(?:\s*[,;*]\s*{number}|\s*[*])*$", "", plain)
        plain = re.sub(r"\s+", " ", plain).strip(" ,;")
        if not plain:
            continue
        if plain.strip("* ") == "":
            continue
        plain_lower = plain.lower()
        if (
            "@" in plain
            or ".edu" in plain_lower
            or "college" in plain_lower
            or "department" in plain_lower
            or "gmail" in plain_lower
            or "laboratory" in plain_lower
            or "ministry" in plain_lower
            or "school" in plain_lower
            or "university" in plain_lower
        ):
            continue
        if len(plain) > 100:
            continue
        authors.append(plain)
    return unique_values(authors)


def extract_outline(text: str) -> list[tuple[int, str]]:
    outline: list[tuple[int, str]] = []
    pattern = re.compile(
        r"\\(?P<command>part|chapter|section|subsection|subsubsection|paragraph|subparagraph)\*?"
        r"\s*(?:\[[^\]]*\]\s*)?\{",
    )
    index = 0
    while True:
        match = pattern.search(text, index)
        if not match:
            break
        command = match.group("command")
        result = balanced_argument(text, command, match.start())
        if not result:
            index = match.end()
            continue
        title = latex_to_plain(result[0])
        title = re.sub(r"\s+", " ", title).strip()
        if title:
            outline.append((SECTION_COMMANDS[command], title))
        index = result[1]
    return outline


def convert_headings(text: str) -> str:
    pattern = re.compile(
        r"\\(?P<command>part|chapter|section|subsection|subsubsection|paragraph|subparagraph)\*?"
        r"\s*(?:\[[^\]]*\]\s*)?\{",
    )
    output: list[str] = []
    index = 0
    while True:
        match = pattern.search(text, index)
        if not match:
            output.append(text[index:])
            break
        command = match.group("command")
        result = balanced_argument(text, command, match.start())
        if not result:
            output.append(text[index : match.end()])
            index = match.end()
            continue
        title = latex_to_plain(result[0])
        title = re.sub(r"\s+", " ", title).strip()
        hashes = "#" * min(6, SECTION_COMMANDS[command] + 1)
        output.append(text[index : match.start()])
        output.append(f"\n\n{hashes} {title}\n\n" if title else "\n\n")
        index = result[1]
    return "".join(output)


def remove_environment(text: str, environment: str) -> str:
    pattern = re.compile(
        rf"\\begin\{{{re.escape(environment)}\}}.*?\\end\{{{re.escape(environment)}\}}",
        re.DOTALL,
    )
    return pattern.sub("\n\n", text)


def extract_media(text: str) -> list[MediaReference]:
    media: list[MediaReference] = []
    for kind in ("figure", "figure*", "table", "table*"):
        for block in environment_blocks(text, kind):
            caption = first_balanced_argument(block, ["caption"])
            label = first_balanced_argument(block, ["label"])
            graphics = all_balanced_arguments(block, "includegraphics")
            media.append(
                MediaReference(
                    kind="figure" if kind.startswith("figure") else "table",
                    caption=single_line(latex_to_plain(caption)) if caption else None,
                    label=single_line(latex_to_plain(label)) if label else None,
                    graphics=[single_line(latex_to_plain(value)) for value in graphics] or None,
                )
            )
    return media


def extract_bibliography_files(text: str) -> list[str]:
    values: list[str] = []
    for command in ("bibliography", "addbibresource"):
        for value in all_balanced_arguments(text, command):
            for item in value.split(","):
                clean = latex_to_plain(item).strip()
                if clean:
                    values.append(clean)
    return unique_values(values)


def normalize_arxiv_identifier(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    text = latex_to_plain(value).strip().lower()
    text = text.removeprefix("arxiv:").strip()
    for prefix in ("https://arxiv.org/abs/", "http://arxiv.org/abs/", "https://arxiv.org/pdf/", "http://arxiv.org/pdf/"):
        if text.startswith(prefix):
            text = text.removeprefix(prefix)
            break
    text = text.removesuffix(".pdf").strip()
    text = text.rstrip(".,;:)]}")
    return text if ARXIV_ID_RE.match(text) else None


def normalize_doi_identifier(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    text = latex_to_plain(value).strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "http://dx.doi.org/", "doi:"):
        if text.startswith(prefix):
            text = text.removeprefix(prefix)
            break
    text = re.sub(r"\s+", "", text).rstrip(".,;:)]}")
    return text or None


def doi_from_record(record: dict[str, Any]) -> str | None:
    doi = record.get("doi")
    if isinstance(doi, str) and doi.strip():
        return doi
    metadata = record_metadata(record)
    doi = metadata.get("doi")
    return doi if isinstance(doi, str) and doi.strip() else None


def manifest_reference_index(records: list[dict[str, Any]]) -> dict[tuple[str, str], str]:
    index: dict[tuple[str, str], str] = {}
    for record in records:
        source_id = record.get("id")
        if not isinstance(source_id, str) or not source_id:
            continue
        arxiv_id = arxiv_id_from_record(record)
        if arxiv_id:
            index.setdefault(("arxiv", normalize_arxiv_identifier(arxiv_id) or arxiv_id.lower()), source_id)
        if source_id.startswith("paper:"):
            source_arxiv_id = normalize_arxiv_identifier(source_id.removeprefix("paper:"))
            if source_arxiv_id:
                index.setdefault(("arxiv", source_arxiv_id), source_id)
        raw_pdf = raw_pdf_value(record)
        if raw_pdf:
            raw_pdf_arxiv_id = normalize_arxiv_identifier(PurePosixPath(raw_pdf).stem)
            if raw_pdf_arxiv_id:
                index.setdefault(("arxiv", raw_pdf_arxiv_id), source_id)
        record_doi = normalize_doi_identifier(doi_from_record(record))
        if record_doi:
            index.setdefault(("doi", record_doi), source_id)
        if source_id.lower().startswith("doi:"):
            source_doi = normalize_doi_identifier(source_id)
            if source_doi:
                index.setdefault(("doi", source_doi), source_id)
    return index


def resolve_bibliography_path(latex_root: Path, bibliography_file: str) -> Path | None:
    candidate = bibliography_file.strip().replace("\\", "/")
    parsed = urlparse(candidate)
    if not candidate or "://" in candidate or parsed.scheme:
        return None
    path = PurePosixPath(candidate)
    if path.is_absolute() or ".." in path.parts:
        return None
    resolved = latex_root / path.as_posix()
    if resolved.suffix.lower() != ".bib":
        resolved = Path(str(resolved) + ".bib")
    try:
        if not resolved.resolve().is_relative_to(latex_root.resolve()):
            return None
    except OSError:
        return None
    return resolved


def bibtex_entries(text: str) -> list[str]:
    entries: list[str] = []
    start = 0
    while True:
        match = re.search(r"@\w+\s*\{", text[start:], re.IGNORECASE)
        if not match:
            break
        open_index = start + match.end() - 1
        depth = 0
        escaped = False
        for index in range(open_index, len(text)):
            char = text[index]
            if escaped:
                escaped = False
                continue
            if char == "\\":
                escaped = True
                continue
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    entries.append(text[open_index + 1 : index])
                    start = index + 1
                    break
        else:
            break
    return entries


def parse_bibtex_value(text: str, start: int) -> tuple[str, int] | None:
    while start < len(text) and text[start].isspace():
        start += 1
    if start >= len(text):
        return None
    opener = text[start]
    if opener == "{":
        depth = 0
        escaped = False
        for index in range(start, len(text)):
            char = text[index]
            if escaped:
                escaped = False
                continue
            if char == "\\":
                escaped = True
                continue
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    return text[start + 1 : index], index + 1
        return None
    if opener == '"':
        escaped = False
        for index in range(start + 1, len(text)):
            char = text[index]
            if escaped:
                escaped = False
                continue
            if char == "\\":
                escaped = True
                continue
            if char == '"':
                return text[start + 1 : index], index + 1
        return None
    match = re.match(r"[^,\s}]+", text[start:])
    if not match:
        return None
    return match.group(0), start + match.end()


def parse_bibtex_fields(entry: str) -> dict[str, str]:
    body = entry.split(",", 1)[1] if "," in entry else entry
    fields: dict[str, str] = {}
    start = 0
    while start < len(body):
        match = re.search(r"(?P<name>[A-Za-z][A-Za-z0-9_-]*)\s*=", body[start:])
        if not match:
            break
        name = match.group("name").lower()
        value_start = start + match.end()
        parsed = parse_bibtex_value(body, value_start)
        if parsed is None:
            start = value_start + 1
            continue
        value, start = parsed
        fields[name] = single_line(latex_to_plain(value))
    return fields


def bibtex_reference_identifiers(fields: dict[str, str]) -> list[tuple[str, str]]:
    identifiers: list[tuple[str, str]] = []
    doi = normalize_doi_identifier(fields.get("doi"))
    if doi:
        identifiers.append(("doi", doi))
    for key in ("arxiv", "arxivid"):
        arxiv_id = normalize_arxiv_identifier(fields.get(key))
        if arxiv_id:
            identifiers.append(("arxiv", arxiv_id))
    eprint = fields.get("eprint")
    eprint_kind = " ".join(
        value
        for value in (fields.get("archiveprefix"), fields.get("eprinttype"))
        if value
    ).lower()
    if eprint and ("arxiv" in eprint_kind or normalize_arxiv_identifier(eprint) is not None):
        arxiv_id = normalize_arxiv_identifier(eprint)
        if arxiv_id:
            identifiers.append(("arxiv", arxiv_id))
    return unique_values(identifiers)


def matched_reference_source_ids(
    source: NormalizedSource,
    manifest_records: list[dict[str, Any]] | None,
    project_root: Path | None,
) -> list[str]:
    if not manifest_records or project_root is None or not source.bibliography_files:
        return []
    latex_root_value = source.record.get("latex_root")
    if not isinstance(latex_root_value, str):
        return []
    latex_root = project_root / latex_root_value
    index = manifest_reference_index(manifest_records)
    current_source_id = record_id(source.record)
    matches: list[str] = []
    for bibliography_file in source.bibliography_files:
        bib_path = resolve_bibliography_path(latex_root, bibliography_file)
        if bib_path is None or not bib_path.is_file():
            continue
        try:
            entries = bibtex_entries(_bounded_text(bib_path, errors="ignore"))
        except OSError:
            continue
        for entry in entries:
            fields = parse_bibtex_fields(entry)
            for identifier in bibtex_reference_identifiers(fields):
                target_source_id = index.get(identifier)
                if target_source_id and target_source_id != current_source_id:
                    matches.append(target_source_id)
    return unique_values(matches)


def extract_links(text: str) -> list[str]:
    links = URL_RE.findall(text)
    for value in all_balanced_arguments(text, "url"):
        if value.startswith("http://") or value.startswith("https://"):
            links.append(value.strip())
    start = 0
    while True:
        match = re.search(r"\\href\s*\{", text[start:])
        if not match:
            break
        absolute_start = start + match.start()
        first = balanced_argument(text, "href", absolute_start)
        if not first:
            break
        if first[0].startswith("http://") or first[0].startswith("https://"):
            links.append(first[0].strip())
        start = first[1]
    return unique_values([link.rstrip(".,;:)]}") for link in links])


def extract_unresolved_macros(text: str) -> list[str]:
    macros: list[str] = []
    for macro in re.findall(r"\\[A-Za-z@]+", text):
        name = macro[1:]
        if name in INLINE_COMMANDS_WITH_TEXT or name in DROP_COMMANDS_WITH_ARGS or name in DROP_LINE_COMMANDS:
            continue
        if name in {"begin", "end"} or name in SECTION_COMMANDS:
            continue
        macros.append(macro)
    return unique_values(macros)[:MAX_UNRESOLVED_MACROS]


def prepare_extracted_text(text: str, abstract: str | None) -> str:
    body = document_body(text)
    if abstract:
        body = re.sub(r"\\begin\{abstract\}.*?\\end\{abstract\}", "\n\n", body, count=1, flags=re.DOTALL)
    for environment in ENVIRONMENTS_TO_DROP:
        body = remove_environment(body, environment)
    body = convert_headings(body)
    body = re.sub(r"\\item(?:\s*\[[^\]]*\])?", "\n- ", body)
    body = drop_known_commands(body)
    body = latex_to_plain(body)
    body = normalize_markdown_spacing(body)
    return body or "None extracted."


def normalize_markdown_spacing(text: str) -> str:
    lines = [line.rstrip() for line in text.splitlines()]
    cleaned: list[str] = []
    previous_blank = False
    for line in lines:
        blank = not line.strip()
        if blank and previous_blank:
            continue
        cleaned.append(line)
        previous_blank = blank
    return "\n".join(cleaned).strip()


def single_line(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def normalize_latex_record(project_root: Path, record: dict[str, Any]) -> NormalizedSource:
    source_id = str(record.get("id", "unknown"))
    warnings: list[str] = []
    latex_root_value = record.get("latex_root")
    entrypoint_value = record.get("entrypoint")
    if not isinstance(latex_root_value, str) or not isinstance(entrypoint_value, str):
        return NormalizedSource(
            record=record,
            extraction_method="latex",
            title=None,
            authors=[],
            abstract=None,
            outline=[],
            extracted_text="None extracted.",
            media=[],
            links=[],
            bibliography_files=[],
            included_paths=[],
            warnings=[f"{source_id}: missing latex_root or entrypoint"],
        )

    latex_root = project_root / latex_root_value
    entrypoint = latex_root / entrypoint_value
    include_result = read_latex_with_includes(project_root, latex_root, entrypoint)
    warnings.extend(include_result.warnings)
    text = include_result.text

    title = normalize_title(first_balanced_argument(text, ["title", "icmltitle"]), source_id)
    authors = extract_authors(text)
    abstract_block = first_environment(text, ["abstract"])
    abstract = latex_to_plain(abstract_block) if abstract_block else None
    abstract = normalize_markdown_spacing(abstract) if abstract else None
    outline = extract_outline(document_body(text))
    media = extract_media(text)
    links = extract_links(text)
    bibliography_files = extract_bibliography_files(text)
    extracted_text = prepare_extracted_text(text, abstract)
    unresolved = extract_unresolved_macros(extracted_text)

    if not title or title == source_id:
        warnings.append(f"{source_id}: title not extracted")
    if not abstract:
        warnings.append(f"{source_id}: abstract not extracted")
    if not outline:
        warnings.append(f"{source_id}: outline not extracted")
    if unresolved:
        warnings.append(f"{source_id}: unresolved LaTeX commands preserved: {', '.join(unresolved)}")

    return NormalizedSource(
        record=record,
        extraction_method="latex",
        title=title,
        authors=authors,
        abstract=abstract,
        outline=outline,
        extracted_text=extracted_text,
        media=media,
        links=links,
        bibliography_files=bibliography_files,
        included_paths=include_result.included_paths,
        warnings=unique_values(warnings),
    )


def manifest_warnings(record: dict[str, Any]) -> list[str]:
    metadata = record_metadata(record)
    warnings = metadata.get("warnings")
    if not isinstance(warnings, list):
        return []
    return [warning for warning in warnings if isinstance(warning, str)]


def poppler_version(pdftotext_path: str) -> str:
    try:
        result = subprocess.run(  # noqa: S603 - resolved executable, shell=False
            [pdftotext_path, "-v"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
            encoding="utf-8",
            errors="replace",
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    output = "\n".join(part for part in (result.stdout, result.stderr) if part).strip()
    match = re.search(r"pdftotext\s+version\s+([^\s]+)", output, flags=re.IGNORECASE)
    return match.group(1) if match else "unknown"


def resolve_pdf_extractor(name: str) -> PdfExtractor:
    if name == "pypdf":
        try:
            available = importlib.util.find_spec("pypdf") is not None
        except (ImportError, ValueError):
            available = False
        if not available:
            raise SystemExit(
                "PDF text extraction requires the `pypdf` Python package. "
                "Install the EvidenceWiki package dependencies, then rerun normalize_sources.py."
            )
        try:
            version = importlib.metadata.version("pypdf")
        except importlib.metadata.PackageNotFoundError:
            version = "unknown"
        return PdfExtractor(name="pypdf", version=version)
    if name == "poppler":
        executable = shutil.which("pdftotext")
        if not executable:
            raise SystemExit(
                "PDF extractor `poppler` requires the `pdftotext` executable. "
                "Install Poppler or poppler-utils, then rerun normalize_sources.py."
            )
        return PdfExtractor(name="poppler", version=poppler_version(executable), executable=executable)
    raise SystemExit(f"Unsupported PDF extractor: {name}")


PYPDF_EXTRACTION_PROGRAM = r"""
import base64
import io
import json
import logging
import os
import resource
import sys
import warnings
import zlib

warnings.simplefilter("ignore")

pdf_path = sys.argv[1]
max_pages = int(sys.argv[2])
max_output_chars = int(sys.argv[3])
max_memory_bytes = int(sys.argv[4])
memory_exit_code = int(sys.argv[5])
current_page = 0
incomplete_pages = set()


# pypdf can catch such an error and go on with a part of the text, so the first one ends this process.
# zlib has an error of its own for a lack of memory, number -4.
def stop_at_memory_error(_code, _offset, error):
    if isinstance(error, MemoryError) or (isinstance(error, zlib.error) and str(error).startswith("Error -4 ")):
        os._exit(memory_exit_code)


monitor_id = 4  # Python sets other numbers aside for debuggers, coverage and profilers.
sys.monitoring.use_tool_id(monitor_id, "memory limit")
sys.monitoring.register_callback(monitor_id, sys.monitoring.events.RAISE, stop_at_memory_error)
sys.monitoring.set_events(monitor_id, sys.monitoring.events.RAISE)


def check_memory():
    pass


if sys.platform == "darwin":
    # macOS keeps no process to a memory limit, so a thread looks at the highest use so far.
    import ctypes
    import threading
    import time

    usage = (ctypes.c_uint64 * 37)()  # struct rusage_info_v4; stays empty where a sandbox forbids the call
    read_usage = ctypes.CDLL(None).proc_pid_rusage

    def check_memory():
        read_usage(os.getpid(), 4, usage)
        highest_footprint = usage[30]
        if max(highest_footprint, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) > max_memory_bytes:
            os._exit(memory_exit_code)

    def watch_memory():
        while True:
            check_memory()
            time.sleep(0.05)

    threading.Thread(target=watch_memory, daemon=True).start()
else:
    # Some interpreters reserve much address space at their start, so the limit is for what comes on top.
    try:
        with open("/proc/self/statm", encoding="ascii") as sizes:
            reserved = int(sizes.read().split()[0]) * resource.getpagesize()
    except OSError:
        reserved = 0
    soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    limit = reserved + max_memory_bytes
    resource.setrlimit(resource.RLIMIT_AS, (limit if soft == resource.RLIM_INFINITY else min(soft, limit), hard))


# pypdf leaves out page content it cannot read and only logs that.
SKIPPED_CONTENT = (
    "Impossible to decode XFormObject",
    "Exceeded %(limit)d form XObject",
    "Expected StreamObject, got",
)


class SkippedContent(logging.Handler):
    def emit(self, record):
        if str(record.msg).startswith(SKIPPED_CONTENT):
            incomplete_pages.add(current_page)


logging.getLogger().addHandler(logging.NullHandler())
logging.getLogger("pypdf").addHandler(SkippedContent(logging.WARNING))

try:
    import pypdf

    original = io.BytesIO(base64.b64decode(sys.stdin.buffer.read(), validate=True)) if pdf_path == "-" else pdf_path
    reader = pypdf.PdfReader(original, strict=False, root_object_recovery_limit=10_000)
    page_count = len(reader.pages)
    if page_count > max_pages:
        raise RuntimeError(f"PDF has {page_count} pages; limit is {max_pages}")
    reading_pages = []
    layout_pages = []
    reading_chars = 0
    layout_chars = 0
    for current_page, page in enumerate(reader.pages, start=1):
        reading = page.extract_text() or ""
        layout = page.extract_text(
            extraction_mode="layout",
            layout_mode_space_vertically=False,
        ) or ""
        reading_chars += len(reading) + 1
        layout_chars += len(layout) + 1
        if reading_chars > max_output_chars or layout_chars > max_output_chars:
            raise RuntimeError(
                f"PDF extracted text exceeds {max_output_chars} characters per pass"
            )
        reading_pages.append(reading)
        layout_pages.append(layout)
    facts = json.dumps({
        "page_count": page_count,
        "incomplete_pages": sorted(incomplete_pages),
        "backend": "pypdf",
        "backend_version": getattr(pypdf, "__version__", "unknown"),
    }, ensure_ascii=True, separators=(",", ":"))
    check_memory()
    # Page by page, because the whole text in one piece needs several times the memory.
    sys.stdout.write("{")
    for name, pages in (("reading_text", reading_pages), ("layout_text", layout_pages)):
        sys.stdout.write(f'"{name}":"')
        for page in pages:
            sys.stdout.write(json.dumps(page + "\f", ensure_ascii=True)[1:-1])
        sys.stdout.write('",')
    sys.stdout.write(facts[1:])
except Exception as exc:
    message = f"{type(exc).__name__}: {exc}"[:2_000]
    print(json.dumps({"error": message}, ensure_ascii=True, separators=(",", ":")))
    raise SystemExit(1)
""".strip()


def run_pypdf_extractor(pdf_path: Path, pdf_label: str, extractor: PdfExtractor) -> PdfExtractionResult:
    snapshot = _bounded_bytes(pdf_path)
    try:
        size_bytes = pdf_path.stat().st_size
    except OSError as exc:
        return PdfExtractionResult(
            "", "", 0, extractor.name, extractor.version,
            [f"{pdf_label}: cannot inspect PDF before extraction: {exc}"], False,
        )
    if size_bytes > PDF_MAX_INPUT_BYTES:
        return PdfExtractionResult(
            "", "", 0, extractor.name, extractor.version,
            [f"{pdf_label}: PDF size {size_bytes} bytes exceeds extraction limit {PDF_MAX_INPUT_BYTES}"], False,
        )
    args = [
        sys.executable,
        "-I",
        "-B",
        "-c",
        PYPDF_EXTRACTION_PROGRAM,
        "-" if snapshot is not None else str(pdf_path),
        str(PDF_MAX_PAGES),
        str(PDF_MAX_OUTPUT_CHARS),
        str(PDF_MAX_MEMORY_BYTES),
        str(PDF_MEMORY_EXIT_CODE),
    ]
    try:
        process = subprocess.run(  # noqa: S603 - exact interpreter, static helper, shell=False
            args,
            check=False,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=PDF_EXTRACTION_TIMEOUT_SECONDS,
            **({"input": base64.b64encode(snapshot).decode("ascii")} if snapshot is not None else {}),
        )
    except OSError as exc:
        return PdfExtractionResult(
            "", "", 0, extractor.name, extractor.version,
            [f"{pdf_label}: cannot run pypdf extractor: {exc}"], False,
        )
    except subprocess.TimeoutExpired:
        return PdfExtractionResult(
            "", "", 0, extractor.name, extractor.version,
            [f"{pdf_label}: pypdf extraction timed out after {PDF_EXTRACTION_TIMEOUT_SECONDS} seconds"], False,
        )

    if process.returncode == PDF_MEMORY_EXIT_CODE:
        return PdfExtractionResult(
            "", "", 0, extractor.name, extractor.version,
            [f"{pdf_label}: pypdf extraction ran out of memory; the extraction limit is {PDF_MAX_MEMORY_BYTES} bytes"], False,
        )

    try:
        payload = json.loads(process.stdout)
    except (json.JSONDecodeError, TypeError):
        payload = {}
    if process.returncode != 0 or not isinstance(payload, dict) or "error" in payload:
        detail = payload.get("error") if isinstance(payload, dict) else None
        if not isinstance(detail, str) or not detail:
            detail = single_line(process.stderr) or f"extractor exited with code {process.returncode}"
        return PdfExtractionResult(
            "", "", 0, extractor.name, extractor.version,
            [f"{pdf_label}: pypdf extraction failed: {detail[:2_000]}"], False,
        )

    reading_text = payload.get("reading_text")
    layout_text = payload.get("layout_text")
    page_count = payload.get("page_count")
    incomplete_pages = payload.get("incomplete_pages", [])
    backend = payload.get("backend")
    backend_version = payload.get("backend_version")
    if (
        not isinstance(reading_text, str)
        or not isinstance(layout_text, str)
        or not isinstance(page_count, int)
        or isinstance(page_count, bool)
        or backend != extractor.name
        or page_count < 0
        or page_count > PDF_MAX_PAGES
        or not isinstance(incomplete_pages, list)
        or not all(type(page) is int and 1 <= page <= page_count for page in incomplete_pages)
        or len(reading_text) > PDF_MAX_OUTPUT_CHARS
        or len(layout_text) > PDF_MAX_OUTPUT_CHARS
    ):
        return PdfExtractionResult(
            "", "", 0, extractor.name, extractor.version,
            [f"{pdf_label}: pypdf extractor returned an invalid or oversized result"], False,
        )
    if not isinstance(backend_version, str) or not backend_version:
        backend_version = extractor.version
    warnings: list[str] = []
    if process.stderr.strip():
        warnings.append(f"{pdf_label}: pypdf warning: {single_line(process.stderr)[:2_000]}")
    if incomplete_pages:
        listed = ", ".join(str(page) for page in incomplete_pages[:20])
        more = f" and {len(incomplete_pages) - 20} more" if len(incomplete_pages) > 20 else ""
        warnings.append(
            f"{pdf_label}: pypdf left out page content it could not read; "
            f"the text may be incomplete on page(s) {listed}{more}"
        )
    if not reading_text.strip():
        warnings.append(f"{pdf_label}: pypdf reading-order pass produced no output")
    if not layout_text.strip():
        warnings.append(f"{pdf_label}: pypdf layout pass produced no output")
    return PdfExtractionResult(
        reading_text,
        layout_text,
        page_count,
        extractor.name,
        backend_version,
        warnings,
        True,
    )


def run_pdftotext(
    pdftotext_path: str,
    pdf_path: Path,
    pdf_label: str,
    *,
    layout: bool,
) -> tuple[str, list[str], bool]:
    args = [pdftotext_path, "-enc", "UTF-8"]
    if layout:
        args.append("-layout")
    args.extend([str(pdf_path), "-"])
    pass_name = "layout" if layout else "reading-order"
    try:
        result = subprocess.run(  # noqa: S603 - pdftotext path is resolved/configured explicitly, shell=False
            args,
            check=False,
            capture_output=True,
            text=True,
            timeout=120,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as exc:
        return "", [f"{pdf_label}: cannot run pdftotext: {exc}"], False
    except subprocess.TimeoutExpired:
        return "", [f"{pdf_label}: pdftotext {pass_name} pass timed out after 120 seconds"], False

    warnings: list[str] = []
    if result.stderr.strip():
        warnings.append(f"{pdf_label}: pdftotext {pass_name} warning: {single_line(result.stderr.strip())}")
    if result.returncode != 0:
        warnings.append(f"{pdf_label}: pdftotext {pass_name} pass exited with code {result.returncode}")
        return "", warnings, False
    if not result.stdout.strip():
        warnings.append(f"{pdf_label}: pdftotext {pass_name} pass produced no output")
        return result.stdout, warnings, True
    return result.stdout, warnings, True


def extract_pdf_text(pdftotext_path: str, pdf_path: Path, pdf_label: str) -> tuple[str, list[str], bool]:
    """Return (raw pdftotext output, warnings, extractor_ran).

    ``extractor_ran`` is True when pdftotext executed and exited 0, even when
    it produced no text — that distinction feeds the scanned-PDF (needs OCR)
    heuristic, which must not fire for environment or execution failures.
    """
    reading_text, warnings, reading_ran = run_pdftotext(pdftotext_path, pdf_path, pdf_label, layout=False)
    layout_text, layout_warnings, layout_ran = run_pdftotext(pdftotext_path, pdf_path, pdf_label, layout=True)
    warnings.extend(layout_warnings)
    if layout_ran and layout_text.strip():
        PDF_LAYOUT_TEXT_CACHE[pdf_label] = layout_text
    if reading_ran:
        return reading_text, warnings, True
    if layout_ran:
        return layout_text, warnings, True
    return "", warnings, False


def run_poppler_extractor(pdf_path: Path, pdf_label: str, extractor: PdfExtractor) -> PdfExtractionResult:
    try:
        size_bytes = pdf_path.stat().st_size
    except OSError as exc:
        return PdfExtractionResult(
            "", "", 0, extractor.name, extractor.version,
            [f"{pdf_label}: cannot inspect PDF before extraction: {exc}"], False,
        )
    if size_bytes > PDF_MAX_INPUT_BYTES:
        return PdfExtractionResult(
            "", "", 0, extractor.name, extractor.version,
            [f"{pdf_label}: PDF size {size_bytes} bytes exceeds extraction limit {PDF_MAX_INPUT_BYTES}"], False,
        )
    if not extractor.executable:
        return PdfExtractionResult(
            "", "", 0, extractor.name, extractor.version,
            [f"{pdf_label}: Poppler extractor executable is unavailable"], False,
        )
    reading_text, warnings, extractor_ran = extract_pdf_text(extractor.executable, pdf_path, pdf_label)
    layout_text = PDF_LAYOUT_TEXT_CACHE.get(pdf_label, reading_text)
    if len(reading_text) > PDF_MAX_OUTPUT_CHARS or len(layout_text) > PDF_MAX_OUTPUT_CHARS:
        return PdfExtractionResult(
            "", "", 0, extractor.name, extractor.version,
            [*warnings, f"{pdf_label}: Poppler extracted text exceeds {PDF_MAX_OUTPUT_CHARS} characters per pass"],
            False,
        )
    page_count = max(reading_text.count("\f"), layout_text.count("\f"), 1 if extractor_ran else 0)
    if page_count > PDF_MAX_PAGES:
        return PdfExtractionResult(
            "", "", page_count, extractor.name, extractor.version,
            [*warnings, f"{pdf_label}: PDF has {page_count} pages; extraction limit is {PDF_MAX_PAGES}"],
            False,
        )
    return PdfExtractionResult(
        reading_text,
        layout_text,
        page_count,
        extractor.name,
        extractor.version,
        warnings,
        extractor_ran,
    )


def extract_pdf(
    pdf_path: Path,
    pdf_label: str,
    extractor: PdfExtractor | str,
) -> PdfExtractionResult:
    if isinstance(extractor, str):
        # Backwards-compatible library API: a string has historically meant a
        # resolved pdftotext executable path.
        extractor = PdfExtractor(name="poppler", version="unknown", executable=extractor)
    if extractor.name == "pypdf":
        return run_pypdf_extractor(pdf_path, pdf_label, extractor)
    if extractor.name == "poppler":
        return run_poppler_extractor(pdf_path, pdf_label, extractor)
    raise RuntimeError(f"Unsupported PDF extractor: {extractor.name}")


def normalize_pdf_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\f", "\n\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"-\n\s*(?=[a-z])", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    lines = [line.strip() for line in text.splitlines()]
    cleaned: list[str] = []
    previous_blank = False
    for line in lines:
        if re.fullmatch(r"arXiv:\d{4}\.\d{4,5}v\d+(?:\s+\[[^\]]+\])?(?:\s+\d{1,2}\s+\w{3}\s+\d{4})?", line, re.IGNORECASE):
            continue
        blank = not line
        if blank and previous_blank:
            continue
        cleaned.append(line)
        previous_blank = blank
    return "\n".join(cleaned).strip()


def meaningful_pdf_lines(text: str) -> list[str]:
    lines: list[str] = []
    for line in text.splitlines():
        clean = single_line(line)
        if not clean:
            continue
        if re.fullmatch(r"\d+", clean):
            continue
        lines.append(clean)
    return lines


def is_pdf_metadata_line(line: str) -> bool:
    lower = line.lower()
    return (
        lower.startswith("arxiv:")
        or lower.startswith("copyright")
        or lower.startswith("published as ")
        or lower.startswith("published ")
        or lower.startswith("contents")
        or "@" in line
    )


def is_likely_author_or_affiliation_line(line: str) -> bool:
    lower = line.lower()
    return (
        line.count(",") >= 2
        or " university" in f" {lower}"
        or " institute" in f" {lower}"
        or " systems" in f" {lower}"
        or " laboratory" in f" {lower}"
        or " school " in f" {lower} "
        or re.search(r"\b[A-Z][a-z]+ [A-Z][a-z]+\d", line) is not None
        or re.search(r"\b[A-Z][a-z]+(?:\s+[A-Z]\.)?\s+[A-Z][A-Za-z.'-]+\s+\d\b", line) is not None
    )


def truncate_inline_abstract(line: str) -> tuple[str, bool]:
    match = re.search(r"(?:^|\s+)Abstract\b", line, flags=re.IGNORECASE)
    if match is None:
        return line, False
    return line[: match.start()].strip(), True


def has_letter_spaced_pdf_title_signal(text: str) -> bool:
    first_fragments = list(re.finditer(r"\b([A-Z])\s+([A-Z]{2,})(?=[-\s]|$)", text))
    hyphen_fragments = list(re.finditer(r"(?<=-)([A-Z])\s+([A-Z]{2,})(?=[-\s]|$)", text))
    if hyphen_fragments:
        return True
    return any(
        text[left.end() : right.start()].strip() == ""
        for left, right in zip(first_fragments, first_fragments[1:], strict=False)
    )


def collapse_letter_spaced_pdf_title(text: str) -> tuple[str, bool]:
    if not has_letter_spaced_pdf_title_signal(text):
        return text, False
    original = text
    collapsed = re.sub(r"\b([A-Z])\s+([A-Z]{2,})(?=[-\s]|$)", r"\1\2", text)
    collapsed = re.sub(r"(?<=-)([A-Z])\s+([A-Z]{2,})(?=[-\s]|$)", r"\1\2", collapsed)
    return collapsed, collapsed != original


def infer_pdf_title(text: str, source_id: str) -> tuple[str, str]:
    """Return (title, confidence) where confidence is 'high', 'low', or 'none'."""
    lines = meaningful_pdf_lines(text)
    search_limit = min(len(lines), 80)
    start_index: int | None = None
    for index in range(search_limit):
        line = lines[index]
        normalized = re.sub(r"\s+", "", line).lower()
        if normalized in {"abstract", "a bstract", "introduction", "contents"}:
            break
        if len(line) < 8 or is_pdf_metadata_line(line):
            continue
        line, truncated = truncate_inline_abstract(line)
        if len(line) < 8:
            if truncated:
                break
            continue
        start_index = index
        break
    if start_index is None:
        return source_id, "none"

    first_line, truncated_inline = truncate_inline_abstract(lines[start_index])
    title_lines = [first_line]
    for line in lines[start_index + 1 : min(len(lines), start_index + 4)]:
        normalized = re.sub(r"\s+", "", line).lower()
        if normalized in {"abstract", "a bstract", "contents", "introduction", "1introduction"}:
            break
        line, truncated = truncate_inline_abstract(line)
        if truncated:
            if line:
                truncated_inline = True
                title_lines.append(line)
            break
        if is_pdf_metadata_line(line) or is_likely_author_or_affiliation_line(line):
            break
        title_lines.append(line)
    title = " ".join(title_lines)
    title = re.sub(r"\s+", " ", title).strip(" -")
    title, collapsed_spaced_caps = collapse_letter_spaced_pdf_title(title)
    if not title:
        return source_id, "none"
    if truncated_inline or collapsed_spaced_caps:
        confidence = "low"
    elif len(title_lines) >= 2 or len(title) > 20:
        confidence = "high"
    else:
        confidence = "low"
    return title, confidence


def provider_identity_metadata(record: dict[str, Any]) -> tuple[str, list[str]] | None:
    provenance = record.get("provenance")
    if not isinstance(provenance, dict):
        return None
    if provenance.get("retrieved_by") not in {"fetch_sources.py/arxiv", "fetch_sources.py/openalex"}:
        return None
    title = provenance.get("title")
    if not isinstance(title, str) or not title.strip():
        return None
    authors_value = provenance.get("authors")
    authors = [
        single_line(author)
        for author in authors_value
        if isinstance(author, str) and author.strip()
    ] if isinstance(authors_value, list) else []
    return single_line(title), unique_values(authors)


def extract_pdf_abstract_details(text: str) -> PdfAbstractExtraction:
    lines = meaningful_pdf_lines(text)
    start: int | None = None
    for index, line in enumerate(lines[:200]):
        normalized = re.sub(r"[^a-z]", "", line.lower())
        if normalized == "abstract":
            start = index + 1
            break
    if start is None:
        return PdfAbstractExtraction(None, "none")

    abstract_lines: list[str] = []
    stopped_on_heading = False
    for line in lines[start:]:
        normalized = re.sub(r"\s+", " ", line).strip()
        heading_key = re.sub(r"[^a-z0-9]", "", normalized.lower())
        if heading_key in {"1introduction", "introduction", "contents"}:
            stopped_on_heading = True
            break
        if re.match(r"^\d+(\.\d+)*\s+[A-Z][A-Za-z0-9 ,:;()/-]{3,}$", normalized):
            stopped_on_heading = True
            break
        abstract_lines.append(normalized)
        if len(" ".join(abstract_lines)) > 3000:
            break
    abstract = normalize_markdown_spacing(" ".join(abstract_lines))
    if abstract:
        return PdfAbstractExtraction(abstract, "high")
    if stopped_on_heading:
        for line in lines[start + 1 : start + 200]:
            candidate = re.sub(r"\s+", " ", line).strip()
            heading_key = re.sub(r"[^a-z0-9]", "", candidate.lower())
            if heading_key in {"abstract", "contents", "references"}:
                continue
            if re.match(r"^\d+(\.\d+)*\s+[A-Z][A-Za-z0-9 ,:;()/-]{3,}$", candidate):
                continue
            if len(candidate) >= 80 and len(re.findall(r"[.!?](?:\s|$)", candidate)) >= 2:
                return PdfAbstractExtraction(normalize_markdown_spacing(candidate), "low", recovered_by_fallback=True)
    return PdfAbstractExtraction(None, "none")


def extract_pdf_abstract(text: str) -> str | None:
    return extract_pdf_abstract_details(text).text


def extract_pdf_outline(text: str) -> list[tuple[int, str]]:
    outline: list[tuple[int, str]] = []
    seen: set[str] = set()
    for line in meaningful_pdf_lines(text):
        clean = single_line(line)
        match = re.match(r"^(?P<num>\d+(?:\.\d+)*)\.?\s+(?P<title>[A-Z][A-Za-z0-9 ,:;()/-]{3,})$", clean)
        if match:
            title = single_line(match.group("title"))
            if title.lower() in {"introduction", "abstract"}:
                pass
            level = min(6, 1 + match.group("num").count("."))
        elif re.match(r"^[A-Z][A-Z0-9 ,:;()/-]{8,}$", clean) and len(clean) <= 100:
            title = clean.title()
            level = 2
        else:
            continue
        key = title.lower()
        if key not in seen:
            outline.append((level, title))
            seen.add(key)
        if len(outline) >= 80:
            break
    return outline


def extract_pdf_media(text: str) -> list[MediaReference]:
    media: list[MediaReference] = []
    pattern = re.compile(r"\b(?P<kind>Figure|Table)\s+(?P<label>[A-Za-z0-9.:-]+)\s*[:.-]\s*(?P<caption>.+)")
    for line in meaningful_pdf_lines(text):
        match = pattern.search(line)
        if not match:
            continue
        media.append(
            MediaReference(
                kind=match.group("kind").lower(),
                caption=single_line(match.group("caption")),
                label=single_line(match.group("label")),
                graphics=None,
            )
        )
        if len(media) >= 50:
            break
    return media


def normalize_pdf_record(
    project_root: Path,
    record: dict[str, Any],
    extractor: PdfExtractor | str,
    *, _extraction: PdfExtractionResult | None = None,
) -> NormalizedSource:
    source_id = str(record.get("id", "unknown"))
    warnings = manifest_warnings(record)
    raw_pdf = raw_pdf_value(record)
    if not raw_pdf:
        raise RuntimeError(f"{source_id}: raw PDF path not found")

    pdf_path = safe_workspace_path(project_root, raw_pdf)
    if pdf_path is None or not pdf_path.is_file():
        raise RuntimeError(f"{source_id}: raw PDF file not found: {raw_pdf}")

    extraction = _extraction if _extraction is not None else extract_pdf(pdf_path, raw_pdf, extractor)
    extracted_text = extraction.reading_text
    warnings.extend(extraction.warnings)
    if not extraction.extractor_ran:
        detail = "; ".join(extraction.warnings) or "extractor did not complete successfully"
        raise RuntimeError(f"{source_id}: PDF extraction failed using {extraction.backend}: {detail}")
    # Both supported backends preserve the page count explicitly. Poppler's
    # form feeds remain accepted by the backwards-compatible string API.
    page_count = max(1, extraction.page_count, extracted_text.count("\f"))
    normalized_text = normalize_pdf_text(extracted_text)
    title, title_confidence = infer_pdf_title(normalized_text, source_id)
    extracted_title = title
    title_source = "pdf_inference"
    authors: list[str] = []
    provider_identity = provider_identity_metadata(record)
    if provider_identity is not None:
        title, authors = provider_identity
        title_source = "provider"
    abstract_result = extract_pdf_abstract_details(normalized_text)
    abstract = abstract_result.text
    outline = extract_pdf_outline(normalized_text)
    layout_text = extraction.layout_text or extracted_text
    media = extract_pdf_media(normalize_pdf_text(layout_text))
    links = extract_links(normalized_text)

    needs_ocr = extraction.extractor_ran and len(normalized_text) < PDF_MIN_CHARS_PER_PAGE * page_count
    if needs_ocr:
        warnings.append(
            f"{source_id}: extracted {len(normalized_text)} character(s) across {page_count} page(s); "
            "likely a scanned or image-only PDF (needs OCR)"
        )
    if len(normalized_text) < PDF_MIN_USEFUL_CHARS:
        warnings.append(f"{source_id}: {extraction.backend} produced no useful text")
        if not normalized_text.strip():
            normalized_text = "None extracted."
    if title == source_id:
        warnings.append(f"{source_id}: title inferred from source ID")
    if abstract_result.recovered_by_fallback:
        warnings.append(f"{source_id}: abstract recovery fallback used after PDF heading reordering")
    if not abstract:
        warnings.append(f"{source_id}: abstract not extracted from PDF text")
    if not outline:
        warnings.append(f"{source_id}: outline not extracted from PDF text")

    return NormalizedSource(
        record=record,
        extraction_method="pdf_text",
        title=title,
        authors=authors,
        abstract=abstract,
        outline=outline,
        extracted_text=normalized_text,
        media=media,
        links=links,
        bibliography_files=[],
        included_paths=[],
        warnings=unique_values(warnings),
        title_confidence=title_confidence,
        abstract_confidence=abstract_result.confidence,
        needs_ocr=needs_ocr,
        title_source=title_source,
        extracted_title=extracted_title,
        pdf_extractor=extraction.backend,
        pdf_extractor_version=extraction.backend_version,
    )


def normalize_link_record(record: dict[str, Any]) -> NormalizedSource:
    source_id = str(record.get("id", "unknown"))
    url = record_url(record)
    kind = record.get("kind")
    method = "link_stub" if kind == "repo_link" else "web_stub"
    title = link_title(record)
    warnings = manifest_warnings(record)
    if not url:
        warnings.append(f"{source_id}: URL not found")
    if kind == "repo_link":
        abstract = "Repository link stub. Network content has not been fetched."
        outline = [(2, "Repository URL"), (2, "Raw link evidence")]
    else:
        abstract = "Web link stub. Network content has not been fetched."
        outline = [(2, "Web URL"), (2, "Raw link evidence")]

    return NormalizedSource(
        record=record,
        extraction_method=method,
        title=title,
        authors=[],
        abstract=abstract,
        outline=outline,
        extracted_text="None extracted.",
        media=[],
        links=[url] if url else [],
        bibliography_files=[],
        included_paths=[],
        warnings=unique_values(warnings),
    )


def normalize_html_matching_text(text: str) -> str:
    """Normalize matching text without changing retained source evidence."""
    return " ".join(text.translate(HTML_MATCHING_HYPHENS).casefold().split())


@dataclass(frozen=True)
class HTMLClassificationBlock:
    """One parsed text region, retaining form association and example context."""

    text: str
    tag: str
    form_id: int | None
    is_example: bool
    is_control: bool = False


@dataclass(frozen=True)
class HTMLClassificationContext:
    """Bounded observations; incomplete views cannot establish whole-page content."""

    blocks: tuple[HTMLClassificationBlock, ...]
    password_form_ids: tuple[int, ...]
    degraded: bool
    truncated: bool

    @property
    def title(self) -> str:
        """Actual unprotected title text, excluding inferred source titles."""
        return " ".join(block.text for block in self.blocks if block.tag == "title" and not block.is_example)

    @property
    def body_text(self) -> str:
        """Body and protected example text, excluding primary titles."""
        return " ".join(block.text for block in self.blocks if block.tag != "title" or block.is_example)


@dataclass(frozen=True)
class _HTMLContextFrame:
    """Lexical ancestry and exclusions, without inferring browser visibility."""

    tag: str
    block_tag: str
    form_id: int | None
    suppressed: bool
    is_example: bool
    disabled: bool
    in_head: bool
    is_control: bool


class _HTMLClassificationCollector:
    """Collect context from existing parser callbacks without building a DOM."""

    def __init__(self) -> None:
        self.blocks: list[HTMLClassificationBlock] = []
        self.password_form_ids: set[int] = set()
        self.degraded = False
        self.truncated = False
        self._stack: list[_HTMLContextFrame] = []
        self._parts: list[str] = []
        self._pending_key: tuple[str, int | None, bool, bool] | None = None
        self._retained_chars = 0
        self._normalized_chars = 0
        self._form_count = 0
        self._title_count = 0
        self._finished = False
        self._input_started = False
        self._strip_initial_bom = False

    def begin(self, data: str) -> None:
        """Start a feed, recognizing only a stream-initial BOM as an encoding marker."""
        self._finished = False
        if data and not self._input_started:
            self._input_started = True
            self._strip_initial_bom = data.startswith("\ufeff")

    def _key(self) -> tuple[str, int | None, bool, bool] | None:
        if not self._stack:
            return ("body", None, False, False)
        frame = self._stack[-1]
        if frame.suppressed or (frame.in_head and frame.block_tag != "title"):
            return None
        return frame.block_tag, frame.form_id, frame.is_example, frame.is_control

    def _flush(self) -> None:
        text = normalize_html_matching_text("".join(self._parts))
        self._parts.clear()
        if not text or self._pending_key is None:
            return
        remaining = HTML_CONTEXT_MAX_CHARS - self._normalized_chars - bool(self.blocks)
        if len(self.blocks) >= HTML_CONTEXT_MAX_BLOCKS or remaining <= 0:
            self.truncated = True
            return
        if len(text) > remaining:
            text = text[:remaining]
            self.truncated = True
        tag, form_id, is_example, is_control = self._pending_key
        self._normalized_chars += len(text) + bool(self.blocks)
        self.blocks.append(HTMLClassificationBlock(text, tag, form_id, is_example, is_control))

    def start(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._finished = False
        if self.truncated:
            return
        if tag in HTML_BLOCK_TAGS or tag in HTML_CONTEXT_BOUNDARY_TAGS:
            self._flush()
        if self.truncated:
            return
        if tag not in HTML_VOID_TAGS and len(self._stack) >= HTML_CONTEXT_MAX_DEPTH:
            self._flush()
            self.truncated = True
            return
        attributes: dict[str, str | None] = {}
        ambiguous_attributes = False
        for name, value in attrs:
            if name in {"hidden", "aria-hidden", "disabled", "type", "form"}:
                if name in attributes:
                    ambiguous_attributes = True
                    self.degraded = True
                attributes[name] = value
        parent = self._stack[-1] if self._stack else None
        suppressed = bool(parent and parent.suppressed) or tag in HTML_SKIP_TAGS or "hidden" in attributes
        suppressed |= (attributes.get("aria-hidden") or "").strip().casefold() == "true"
        is_example = bool(parent and parent.is_example) or tag in HTML_CONTEXT_EXAMPLE_TAGS
        is_control = bool(parent and parent.is_control) or tag in HTML_CONTROL_TAGS
        disabled = bool(parent and parent.disabled) or (
            tag in {"fieldset", "input", "button", "select", "textarea", "option", "optgroup"}
            and "disabled" in attributes
        )
        form_id = parent.form_id if parent else None
        if tag == "form":
            if self._form_count >= HTML_CONTEXT_MAX_FORMS:
                self.truncated = True
                return
            self._form_count += 1
            if any(frame.tag == "form" for frame in self._stack):
                self.degraded = True
                form_id = None
            else:
                form_id = self._form_count
        block_tag = tag if tag in HTML_BLOCK_TAGS or tag in HTML_CONTEXT_BOUNDARY_TAGS else (
            parent.block_tag if parent else "body"
        )
        in_head = bool(parent and parent.in_head) or tag == "head"
        if tag == "title" and not suppressed and not is_example:
            self._title_count = min(2, self._title_count + 1)
            self.degraded |= self._title_count > 1
        if (
            tag == "input" and (attributes.get("type") or "").strip().casefold() == "password"
            and form_id is not None and not suppressed and not is_example and not disabled
            and not in_head and not ambiguous_attributes and "form" not in attributes
            and not any(frame.tag in {"a", "button", "select", "option"} for frame in self._stack)
        ):
            self.password_form_ids.add(form_id)
        if tag not in HTML_VOID_TAGS:
            self._stack.append(
                _HTMLContextFrame(tag, block_tag, form_id, suppressed, is_example, disabled, in_head, is_control)
            )

    def end(self, tag: str) -> None:
        self._finished = False
        if self.truncated:
            return
        if tag in HTML_VOID_TAGS:
            if tag in HTML_BLOCK_TAGS:
                self._flush()
            return
        index = next((index for index in range(len(self._stack) - 1, -1, -1) if self._stack[index].tag == tag), None)
        if index is None:
            self.degraded = True
            self._flush()
            return
        before = self._key()
        if index != len(self._stack) - 1:
            self.degraded = True
        del self._stack[index:]
        if tag in HTML_BLOCK_TAGS or tag in HTML_CONTEXT_BOUNDARY_TAGS or before != self._key():
            self._flush()

    def data(self, data: str) -> None:
        self._finished = False
        if self._strip_initial_bom and data:
            data = data.removeprefix("\ufeff")
            self._strip_initial_bom = False
        if self.truncated:
            return
        key = self._key()
        if key is None:
            return
        if key != self._pending_key:
            self._flush()
        if self.truncated:
            return
        self._pending_key = key
        remaining = HTML_CONTEXT_MAX_CHARS - self._retained_chars
        sample = data[:remaining]
        if sample:
            self._parts.append(sample)
            self._retained_chars += len(sample)
        if len(data) > remaining:
            self._flush()
            self.truncated = True

    def finish(self) -> None:
        self._flush()
        self.degraded |= bool(self._stack)
        self._finished = True

    def snapshot(self, *, degraded: bool = False) -> HTMLClassificationContext:
        return HTMLClassificationContext(
            tuple(self.blocks), tuple(sorted(self.password_form_ids)),
            self.degraded or degraded or not self._finished, self.truncated,
        )


class HTMLContentExtractor(HTMLParser):
    """Deterministic stdlib extraction of title, outline, links, and body text.

    Boundaries: no JS rendering, no remote asset fetching. Content inside
    script/style/nav (and other non-content tags) is dropped.
    Separate bounded classification observations retain actual text regions,
    protected examples, form signals, and incomplete-context qualifications
    without changing the extracted evidence or inferring CSS visibility.

    Digits and signs in <sup> and <sub> are written raised and lowered, in the body text and the outline. An
    element that is not closed before the next block stays as read. A <math> formula is written in one line that
    keeps its parts apart, without its annotations; a broken one stays as read, without them, too. The copy of a
    formula that KaTeX or MathJax show beside its MathML is left out. Blanks between elements are kept as one.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.outline: list[tuple[int, str]] = []
        self.links: list[str] = []
        self.text_chunks: list[str] = []
        self.meta_description: str | None = None
        self.unbalanced_skip_tags = False
        self._skip_depth = 0
        self._in_title = False
        self._heading_level: int | None = None
        self._heading_parts: list[str] = []
        self._classification = _HTMLClassificationCollector()
        self.first_heading_as_read: str | None = None
        self._open_shifts: list[tuple[str, int, int]] = []  # element, its first text chunk and first heading part
        self._chunks_as_read: dict[int, str] = {}
        self._heading_as_read: dict[int, str] = {}
        self._raised_chunks: tuple[int, int] | None = None  # the last raised ones, which a fraction may start with
        self._math_depth = 0
        self._formula: list[_raised_digits.Element] = []  # the open elements; none if the formula stays as read
        self._formula_start = 0, 0  # its first text chunk and first heading part
        self._annotation_depth = 0
        self._apart = False  # what comes next would be read as a part of the formula before it
        self._blank_skipped = False  # blanks between two elements, of which one is kept before the next text
        self._line_due = False  # a heading, which is a block, started or ended since the last text
        self._heading_line: int | None = None  # the chunk of a line written for one
        self._copy: list[Any] | None = None  # the open copy of a formula: element, depth, kind, start, ``_apart``
        self._copy_ahead: tuple[int, int, int, int] | None = None  # a copy whose MathML may still come
        self._formula_end: int | None = None

    def feed(self, data: str) -> None:
        self._classification.begin(data)
        super().feed(data)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._classification.start(tag, attrs)
        if tag in HTML_SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag in HTML_BLOCK_TAGS:
            self._end_runs()
        else:
            if tag in HTML_SHIFT_TAGS:
                del self._open_shifts[: -(HTML_MAX_OPEN_SHIFTS - 1)]  # a page that never closes them costs no more
                self._open_shifts.append((tag, len(self.text_chunks), len(self._heading_parts)))
            if self._math_depth or tag.rpartition(":")[2] == "math":
                self._open_in_formula(tag, attrs)
            self._open_copy(tag, attrs)
        if tag == "title":
            self._in_title = True
            return
        if tag in {"h1", "h2", "h3"}:
            self._flush_heading()
            self._heading_level = int(tag[1])
            self._line_due = True
            return
        if tag == "a":
            href = next((value for name, value in attrs if name == "href" and value), None)
            if href and href.startswith(("http://", "https://")) and len(self.links) < HTML_MAX_LINKS:
                if href not in self.links:
                    self.links.append(href)
        if tag == "meta" and self.meta_description is None:
            attributes = {name: value for name, value in attrs if value is not None}
            if attributes.get("name", "").lower() == "description" and attributes.get("content", "").strip():
                self.meta_description = " ".join(attributes["content"].split())
        if tag in HTML_BLOCK_TAGS:
            self._break_line()

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        self._classification.end(tag)
        if tag in HTML_SHIFT_TAGS and not self._skip_depth:
            self._open_shifts.pop()  # an empty element holds no digits
        if self._math_depth and not self._skip_depth:
            self._close_in_formula(tag)
        if self._copy is not None and not self._skip_depth:
            self._close_copy(tag)
        if tag in HTML_SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)

    def handle_endtag(self, tag: str) -> None:
        self._classification.end(tag)
        if tag in HTML_SKIP_TAGS:
            if self._skip_depth == 0:
                self.unbalanced_skip_tags = True
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth:
            return
        if tag in HTML_BLOCK_TAGS:
            self._end_runs()
        else:
            if tag in HTML_SHIFT_TAGS:
                self._close_shift(tag)
            if self._math_depth:
                self._close_in_formula(tag)
            if self._copy is not None:
                self._close_copy(tag)
        if tag == "title":
            self._in_title = False
            return
        if tag in {"h1", "h2", "h3"}:
            self._flush_heading()
            self._line_due = True
            return
        if tag in HTML_BLOCK_TAGS:
            self._break_line()

    def handle_data(self, data: str) -> None:
        self._classification.data(data)
        if self._skip_depth:
            return
        if not data.strip():
            # In a formula blanks only lay out the source. Elsewhere they part words and numbers: "<b>10</b> <b>20</b>".
            self._blank_skipped = self._blank_skipped or not self._math_depth
            return
        if self._in_title:
            self.title_parts.append(data)
            return
        if not self._annotation_depth:
            self._keep_blank(data)
        index = len(self.text_chunks)
        if self._annotation_depth:  # it repeats the formula, in a notation that reads as other numbers
            if self._heading_level is not None:
                self._heading_as_read[len(self._heading_parts)] = data
                self._heading_parts.append("")
            self._chunks_as_read[index] = data
            self.text_chunks.append("")
            return
        if self._heading_level is not None:
            self._heading_parts.append(data)
        if self._apart:
            self._apart = False
            if _raised_digits.reads_on(data[:1]):
                self._chunks_as_read[index] = data
                data = " " + data
        if self._formula:
            self._formula[-1].parts.append(index)
        self.text_chunks.append(data)

    def _end_runs(self) -> None:
        """Nothing raised, lowered or of a formula goes on into another block: what is open there was not closed."""
        self._open_shifts.clear()
        self._raised_chunks = None
        self._math_depth = self._annotation_depth = 0
        self._formula = []
        self._apart = False
        self._copy = self._copy_ahead = self._formula_end = None

    def _break_line(self) -> None:
        """The line of a block tag."""
        self._drop_heading_line()
        self._line_due = False
        self.text_chunks.append("\n")

    def _drop_heading_line(self) -> None:
        """A heading's line that nothing has followed, but an empty formula or a left out copy, gives way to another."""
        if self._heading_line is not None and self._only_blanks(self._heading_line + 1, len(self.text_chunks)):
            self.text_chunks[self._heading_line] = ""
        self._heading_line = None

    def _keep_blank(self, data: str = "") -> None:
        """What parts the last text from the next one, ``data``: one blank for those that stood between them, and the
        line of a heading where none is written yet. Normalizing collapses what is too much.
        """
        line_in_data = "\n" in data[: len(data) - len(data.lstrip())]
        if line_in_data:
            self._drop_heading_line()
        if self._line_due:
            self._line_due = False
            before = next((chunk for chunk in reversed(self.text_chunks) if chunk not in ("", " ")), "")
            if before and not line_in_data and "\n" not in before[len(before.rstrip()) :]:
                self._heading_line = len(self.text_chunks)
                self._chunks_as_read[self._heading_line] = ""
                self.text_chunks.append("\n")
        if self._blank_skipped:
            self._blank_skipped = False
            self._chunks_as_read[len(self.text_chunks)] = ""  # the classification of a page reads none
            self.text_chunks.append(" ")

    def _open_copy(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._copy is not None:
            self._copy[1] += tag == self._copy[0]
            return
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split() if tag == "span" else []
        behind = HTML_COPY_BEHIND_FORMULA in classes
        hidden_line = tag == "nobr" and attributes.get("aria-hidden") == "true"  # MathJax 2
        if behind or hidden_line or HTML_COPY_AHEAD_OF_FORMULA in (tag, *classes):
            self._keep_blank()
            self._copy = [tag, 1, behind, (len(self.text_chunks), len(self._heading_parts)), self._apart]

    def _close_copy(self, tag: str) -> None:
        element, depth, behind, (first, heading_first), apart = self._copy
        if tag != element:
            return
        self._copy[1] = depth - 1
        if depth > 1:
            return
        self._copy = None
        copy = first, len(self.text_chunks), heading_first, len(self._heading_parts)
        if not behind:
            self._copy_ahead = copy
        elif self._formula_end is not None and self._only_blanks(self._formula_end, first):
            self._leave_out(*copy)
            self._apart = apart
            self._formula_end = None  # a formula has one copy

    def _only_blanks(self, start: int, end: int) -> bool:
        return all(self.text_chunks[index] in ("", " ") for index in range(start, end))

    def _leave_out(self, first: int, end: int, heading_first: int, heading_end: int) -> None:
        """Store nothing of these chunks. The classification of a page still reads them."""
        for parts, start, stop, as_read in (
            (self.text_chunks, first, end, self._chunks_as_read),
            (self._heading_parts, heading_first, heading_end, self._heading_as_read),
        ):
            for index in range(start, stop):
                as_read.setdefault(index, parts[index])
                parts[index] = ""

    def _open_in_formula(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        name = tag.rpartition(":")[2]  # also "mml:math"
        if not self._math_depth:
            self._keep_blank()
            self._math_depth = 1
            self._formula = [_raised_digits.Element(name)]
            self._formula_start = len(self.text_chunks), len(self._heading_parts)
            return
        if name == "math":
            self._math_depth += 1
        if name in HTML_MATH_ANNOTATIONS:
            self._annotation_depth += 1
        elif not self._annotation_depth and self._formula and tag not in HTML_VOID_TAGS:
            if len(self._formula) >= HTML_MAX_FORMULA_DEPTH:
                self._formula = []
                return
            element = _raised_digits.Element(name, attrs)
            self._formula[-1].parts.append(element)
            self._formula.append(element)

    def _close_in_formula(self, tag: str) -> None:
        name = tag.rpartition(":")[2]
        if name in HTML_MATH_ANNOTATIONS:
            self._annotation_depth = max(0, self._annotation_depth - 1)
            return
        if name == "math":
            self._math_depth -= 1
            if not self._math_depth:
                # Every element inside was closed, and the formula has a line that a copy would repeat.
                written = len(self._formula) == 1 and self._write_formula(self._formula[0])
                self._formula_end = len(self.text_chunks) if written else None
                self._formula, self._annotation_depth, self._copy_ahead = [], 0, None
                return
        if self._annotation_depth or not self._formula:
            return
        if self._formula[-1].name == name:
            self._formula.pop()
        elif any(element.name == name for element in self._formula):
            self._formula = []

    def _write_formula(self, formula: _raised_digits.Element) -> bool:
        """Write a formula in its line. ``False`` if it has none: it is broken, or holds no text."""
        written = _raised_digits.formula_text(formula, self.text_chunks)
        first, heading_first = self._formula_start
        text = "" if written is None else _raised_digits.visible(written.text)
        if not text.strip():
            return False
        if self._copy_ahead is not None and self._only_blanks(self._copy_ahead[1], first):
            self._leave_out(*self._copy_ahead)
        if text == "".join(self.text_chunks[first:]):
            return True
        if written.leads:
            before = next((self.text_chunks[i] for i in range(first - 1, -1, -1) if self.text_chunks[i]), "")
            text = " " + text if before[-1:].isdigit() else text
        # The line takes the place of the first chunk, so that every chunk keeps its place.
        for parts, start, as_read in (
            (self.text_chunks, first, self._chunks_as_read),
            (self._heading_parts, heading_first, self._heading_as_read),
        ):
            for index in range(start, len(parts)):
                as_read.setdefault(index, parts[index])
                parts[index] = "" if index > start else text
        self._apart = written.trails
        return True

    def _close_shift(self, tag: str) -> None:
        opened = next((i for i in range(len(self._open_shifts) - 1, -1, -1) if self._open_shifts[i][0] == tag), None)
        if opened is None:
            return
        _, first, heading_first = self._open_shifts[opened]
        del self._open_shifts[opened:]
        _raised_digits.set_off(
            self._heading_parts, heading_first, len(self._heading_parts), tag, self._heading_as_read
        )
        chunks = first, len(self.text_chunks)
        if not _raised_digits.set_off(self.text_chunks, *chunks, tag, self._chunks_as_read):
            return
        if tag == "sup":
            self._raised_chunks = chunks
        elif self._raised_chunks is not None:
            _raised_digits.join_fraction(self.text_chunks, self._raised_chunks, chunks)

    def chunks_as_read(self) -> list[str]:
        """The text chunks with the digits as the page has them, which the classification of a page reads."""
        if not self._chunks_as_read:
            return self.text_chunks
        return [self._chunks_as_read.get(index, chunk) for index, chunk in enumerate(self.text_chunks)]

    def _flush_heading(self) -> None:
        if self._heading_level is None:
            return
        heading = " ".join(" ".join(self._heading_parts).split())
        if self.first_heading_as_read is None:  # which stands even where the outline gets no line from it
            parts = [self._heading_as_read.get(index, part) for index, part in enumerate(self._heading_parts)]
            self.first_heading_as_read = " ".join(" ".join(parts).split()) or None
        if heading and len(self.outline) < HTML_MAX_OUTLINE_ENTRIES:
            self.outline.append((self._heading_level + 1, heading))
        self._heading_level = None
        self._heading_parts = []
        self._heading_as_read = {}
        self._open_shifts.clear()

    def goahead(self, end: bool) -> None:
        """Qualify residual markup after base closure assembles deferred input."""
        if end:
            # Drain complete tokens before EOF can discard unfinished markup.
            # Base close owns input buffering; feed need not have parsed it yet.
            super().goahead(False)
            pending = self.rawdata
            self._classification.degraded |= (
                re.match(r"<[A-Za-z]", pending) is not None
                or pending.startswith(("<!", "<?"))
                or (pending.startswith("</") and len(pending) > 2)
            )
        super().goahead(end)

    def close(self) -> None:  # noqa: D102 - inherited behavior plus heading flush
        super().close()
        self._flush_heading()
        if self._skip_depth:
            self.unbalanced_skip_tags = True
        self._classification.finish()

    def classification_context(self, *, degraded: bool = False) -> HTMLClassificationContext:
        """Return qualified parser observations separately from extracted evidence."""
        return self._classification.snapshot(degraded=degraded or self.unbalanced_skip_tags)


def normalize_html_body_text(chunks: list[str]) -> str:
    text = "".join(chunks)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    collapsed: list[str] = []
    previous_blank = True
    for line in lines:
        blank = not line
        if blank and previous_blank:
            continue
        collapsed.append(line)
        previous_blank = blank
    return "\n".join(collapsed).strip()


def strip_html_tags(text: str) -> str:
    return re.sub(r"<[^>]*>", " ", text)


def read_html_text(html_path: Path, relative_path: str) -> tuple[str, list[str]]:
    warnings: list[str] = []
    try:
        snapshot = _bounded_bytes(html_path)
        if snapshot is not None:
            data = snapshot[:HTML_MAX_BYTES + 1]
        else:
            with html_path.open("rb") as handle:
                data = handle.read(HTML_MAX_BYTES + 1)
    except OSError as exc:
        return "", [f"{relative_path}: cannot read HTML file: {exc}"]
    if len(data) > HTML_MAX_BYTES:
        warnings.append(
            f"{relative_path}: HTML file exceeds {HTML_MAX_BYTES} bytes; extraction truncated"
        )
        data = data[:HTML_MAX_BYTES]
    return data.decode("utf-8", errors="replace"), warnings


def html_context_from_text(raw_html: str) -> HTMLClassificationContext:
    """Provide bounded parsed observations for callers without an extraction context."""
    if len(raw_html) > HTML_MAX_BYTES or len(raw_html.encode("utf-8", errors="replace")) > HTML_MAX_BYTES:
        return HTMLClassificationContext((), (), True, True)
    extractor = HTMLContentExtractor()
    try:
        extractor.feed(raw_html)
        extractor.close()
    except Exception:
        return extractor.classification_context(degraded=True)
    return extractor.classification_context()


def html_shell_messages(text: str) -> list[str]:
    """Split whole normalized messages without discarding quotes or explanatory clauses."""
    return [part.strip() for part in re.split(r"[.!?]+", text) if part.strip()]


def html_shell_message_allowed(message: str, block: HTMLClassificationBlock) -> bool:
    """Allow finite companion notices without making them independent shell evidence."""
    return (
        message in HTML_GATEWAY_MESSAGES or message in HTML_AUTHENTICATION_MESSAGES
        or message in HTML_RETRY_MESSAGES or message in HTML_SHELL_NOTICES
        or html_authentication_label(message, block)
    )


def html_gateway_shell(context: HTMLClassificationContext) -> bool:
    """Recognize thin gateway messages only when every retained region is shell text."""
    if context.degraded or context.truncated or len(context.body_text) >= HTML_GATEWAY_MAX_CHARS:
        return False
    primary_message = False
    for block in context.blocks:
        if block.is_example:
            return False
        for message in html_shell_messages(block.text):
            if message in HTML_GATEWAY_MESSAGES:
                primary_message |= not block.is_control
            elif not html_shell_message_allowed(message, block):
                return False
    return primary_message


def html_authentication_label(message: str, block: HTMLClassificationBlock) -> bool:
    """Allow narrow corroborating labels without promoting them to primary messages."""
    if message == "password required":
        return True
    if message not in HTML_AUTHENTICATION_LABELS:
        return False
    return block.is_control or block.form_id is not None or (
        message in HTML_AUTHENTICATION_ACTIONS and block.tag in {"title", "h1", "h2", "h3", "h4", "h5", "h6"}
    )


def html_authentication_form_cue(
    message: str, block: HTMLClassificationBlock, context: HTMLClassificationContext
) -> bool:
    """Associate authentication cues with eligible credential forms, never unrelated controls."""
    if not context.password_form_ids or message not in HTML_AUTHENTICATION_FORM_CUES or block.is_example:
        return False
    if block.form_id in context.password_form_ids:
        return True
    return block.form_id is None and not block.is_control and block.tag in {"title", "h1", "h2", "h3", "h4", "h5", "h6"}


def html_authentication_shell(context: HTMLClassificationContext) -> bool:
    """Require a thin access directive or corroborated form, with no independent document content."""
    if context.degraded or context.truncated or len(context.body_text) >= HTML_AUTHENTICATION_MAX_CHARS:
        return False
    primary_message = False
    for block in context.blocks:
        if block.is_example:
            return False
        for message in html_shell_messages(block.text):
            primary_message |= html_authentication_form_cue(message, block, context)
            if message in HTML_AUTHENTICATION_MESSAGES:
                primary_message |= not block.is_control
            elif not html_shell_message_allowed(message, block):
                return False
    return primary_message


def html_unusable_evidence_reasons(
    title: str, body_text: str, raw_html: str, *, context: HTMLClassificationContext | None = None
) -> list[str]:
    """Combine legacy refusals with qualified parser-based shell observations."""
    reasons: list[str] = []
    visible = normalize_markdown_spacing(body_text)
    haystack = single_line(f"{title} {visible}").lower()
    raw_lower = raw_html.lower()

    if re.search(r"\b404\b|page not found|not found", haystack):
        reasons.append("html_error_page:not_found")
    elif len(visible) < 1000 and (
        re.search(r"service unavailable|temporarily unavailable|down for maintenance|maintenance (?:mode|in progress)|error page|official .* unavailable", haystack)
        or re.fullmatch(r"(?:(?:scheduled|site|website|server) )?maintenance(?: page)?[.!]?", title.strip().lower())
    ):
        reasons.append("html_error_page:official_error_page")

    if context is None:
        context = html_context_from_text(raw_html)
    if html_gateway_shell(context):
        reasons.append("html_error_page:official_error_page")

    script_count = len(re.findall(r"<script\b", raw_lower))
    javascript_required = re.search(
        r"(enable|requires?|need).{0,80}javascript|javascript.{0,80}(required|disabled|enable)",
        f"{raw_lower}\n{haystack}",
    )
    content_thin = len(visible) < 200
    if (javascript_required and content_thin) or (script_count >= 2 and content_thin):
        reasons.append("html_javascript_shell")
    if html_authentication_shell(context):
        reasons.append("html_authentication_shell")
    return unique_values(reasons)


def normalize_html_record(project_root: Path, record: dict[str, Any]) -> NormalizedSource:
    source_id = record_id(record)
    warnings = manifest_warnings(record)
    provenance = record.get("provenance")
    if isinstance(provenance, dict):
        # This flag describes an override applied by this normalization, not an input authority.
        provenance.pop("evidence_usability_override_applied", None)
    raw_path = html_raw_path(record)
    html_path = safe_workspace_path(project_root, raw_path) if raw_path else None
    if raw_path is None or html_path is None or not html_path.is_file():
        warnings.append(f"{source_id}: raw HTML file not found: {raw_path or '<missing>'}")
        return NormalizedSource(
            record=record,
            extraction_method="html_text",
            title=source_id,
            authors=[],
            abstract=None,
            outline=[],
            extracted_text="None extracted.",
            media=[],
            links=[],
            bibliography_files=[],
            included_paths=[],
            warnings=unique_values(warnings),
        )

    text, read_warnings = read_html_text(html_path, raw_path)
    warnings.extend(read_warnings)
    extractor = HTMLContentExtractor()
    parse_failed = False
    try:
        extractor.feed(text)
        extractor.close()
        body_text = normalize_html_body_text(extractor.text_chunks)
        text_as_read = normalize_html_body_text(extractor.chunks_as_read())
    except Exception as exc:  # html.parser is lenient; guard against pathological input
        parse_failed = True
        warnings.append(f"{raw_path}: malformed HTML markup ({exc}); degraded to tag-stripped text")
        body_text = text_as_read = normalize_html_body_text([strip_html_tags(text)])
    if extractor.unbalanced_skip_tags:
        warnings.append(f"{raw_path}: malformed HTML markup (unbalanced script/style/nav tags)")

    title = " ".join(" ".join(extractor.title_parts).split())
    title_confidence = "high"
    if not title:
        first_heading = next((heading for _, heading in extractor.outline), None)
        title = first_heading or PurePosixPath(raw_path).stem
        title_confidence = "low" if first_heading else "none"
        warnings.append(f"{raw_path}: no <title> element; title inferred from {'first heading' if first_heading else 'file name'}")
    context = extractor.classification_context(degraded=parse_failed or bool(read_warnings))
    # What makes a page unusable is judged on its digits as read, whatever way they are written in the record.
    title_as_read = title if title_confidence == "high" else extractor.first_heading_as_read or PurePosixPath(raw_path).stem
    unusable_reasons = html_unusable_evidence_reasons(title_as_read, text_as_read, text, context=context)
    classification_version = HTML_USABILITY_VERSION if text or not read_warnings else None
    if unusable_reasons:
        set_record_unusable_evidence(record, [*record_unusable_evidence_reasons(record), *unusable_reasons])
        effective_reasons = record_unusable_evidence_reasons(record)
        for reason in unusable_reasons:
            if reason in effective_reasons:
                warnings.append(f"{source_id}: unusable evidence: {reason}")
            elif reason in OVERRIDABLE_EVIDENCE_USABILITY_REASONS:
                warnings.append(f"{source_id}: evidence usability override cleared: {reason}")
    if not body_text:
        warnings.append(f"{raw_path}: no visible body text extracted")
        body_text = "None extracted."

    return NormalizedSource(
        record=record,
        extraction_method="html_text",
        title=title,
        authors=[],
        abstract=extractor.meta_description,
        outline=extractor.outline,
        extracted_text=body_text,
        media=[],
        links=extractor.links,
        bibliography_files=[],
        included_paths=[],
        warnings=unique_values(warnings),
        title_confidence=title_confidence,
        html_usability_version=classification_version,
    )


def normalize_docx_record(project_root, record):
    extractor = load_workspace_module(_SCRIPT_DIR, "_docx_capture")
    revision = load_workspace_module(_SCRIPT_DIR, "_evidence_revision")
    paths = [name for name in record_raw_paths(record) if PurePosixPath(name).suffix.lower() == ".docx"]
    warnings = manifest_warnings(record)
    data, reason = None, None
    try:
        if len(paths) != 1:
            raise extractor.DocxInvalid("docx_original_selection_ambiguous")
        path = project_root / paths[0]
        observed = path.lstat()
        if observed.st_size > extractor.MAX_BYTES:
            raise extractor.DocxInvalid("docx_container_invalid_or_large")
        raw = _bounded_bytes(path)
        if raw is None:
            raw = revision.read_observed_file(project_root, paths[0], revision.observation(observed))
        data = extractor.extract(raw)
    except (ValueError, OSError) as error:
        reason = str(error) if isinstance(error, extractor.DocxInvalid) else "docx_input_invalid_or_changed"
        set_record_unusable_evidence(record, [*record_unusable_evidence_reasons(record), reason])
        warnings.append(reason)
    return NormalizedSource(record=record, extraction_method="docx_text_tables",
        title=PurePosixPath(paths[0]).stem if paths else record_id(record), authors=[], abstract=None, outline=[],
        extracted_text=data["text"] if data else "None extracted.", media=[], links=[], bibliography_files=[],
        included_paths=[], warnings=unique_values(warnings), title_confidence="none", title_source="file_name",
        capture_status="content_extracted" if data else "partial", needs_ocr=reason == "docx_image_only_requires_ocr",
        structured=data["structured"] if data else None)


def escape_table_cell(value: str) -> str:
    cell = " ".join(value.split()).replace("|", "\\|")
    if len(cell) > TABLE_MAX_CELL_CHARS:
        cell = cell[: TABLE_MAX_CELL_CHARS - 1] + "…"
    return cell


def infer_table_delimiter(sample: str, suffix: str) -> str:
    try:
        return csv.Sniffer().sniff(sample, delimiters=",\t;|").delimiter
    except csv.Error:
        return "\t" if suffix == ".tsv" else ","


def read_table_text(table_path: Path, relative_path: str) -> tuple[str, bool, list[str]]:
    warnings: list[str] = []
    try:
        snapshot = _bounded_bytes(table_path)
        if snapshot is not None:
            data = snapshot[:TABLE_MAX_BYTES + 1]
        else:
            with table_path.open("rb") as handle:
                data = handle.read(TABLE_MAX_BYTES + 1)
    except OSError as exc:
        return "", False, [f"{relative_path}: cannot read table file: {exc}"]
    truncated = len(data) > TABLE_MAX_BYTES
    if truncated:
        warnings.append(
            f"{relative_path}: table file exceeds {TABLE_MAX_BYTES} bytes; row scan truncated"
        )
        data = data[:TABLE_MAX_BYTES]
    text = data.decode("utf-8-sig", errors="replace")
    if truncated:
        # Drop the (likely partial) final line so the reader never sees torn rows.
        text = text[: text.rfind("\n") + 1] if "\n" in text else ""
    return text, truncated, warnings


def render_sample_table(header: list[str], sample_rows: list[list[str]]) -> list[str]:
    header_cells = [escape_table_cell(cell) or " " for cell in header]
    lines = [
        "| " + " | ".join(header_cells) + " |",
        "|" + "|".join("------" for _ in header_cells) + "|",
    ]
    for row in sample_rows:
        cells = [escape_table_cell(cell) for cell in row[: len(header_cells)]]
        cells.extend("" for _ in range(len(header_cells) - len(cells)))
        lines.append("| " + " | ".join(cells) + " |")
    return lines


def table_header_problem(header: list[str]) -> str | None:
    """Why ``header`` cannot name a table's columns, or ``None`` when it can.

    A structured view keys every row by its column name, so the names have to be usable
    as keys: present, non-empty, and distinct. An empty name gives a pointer nothing to
    say, and a repeated one makes `rows/41/price` ambiguous — the last column of that
    name would silently win, and an anchor would cite a value the reader cannot locate
    in the file. Both are refusals rather than repairs (no `price_2` invention), because
    a synthesized name addresses a column the source never had.
    """
    if not header:
        return "the table has no header row"
    if any(not cell for cell in header):
        return "the header has an empty column name"
    seen: set[str] = set()
    duplicates: list[str] = []
    for cell in header:
        if cell in seen and cell not in duplicates:
            duplicates.append(cell)
        seen.add(cell)
    if duplicates:
        return "the header repeats column name(s): " + ", ".join(duplicates)
    return None


def table_structured_skip_reason(
    header: list[str],
    header_problem: str | None,
    truncated: bool,
    ragged_rows: int,
) -> str | None:
    """Why this table gets no structured view, or ``None`` when it earns one.

    Fail-closed, and deliberately the only authority on the question: a table that
    cannot be addressed faithfully gets no sidecar at all rather than a partial one.
    Skipping costs nothing a reader had — the record still renders its sample table, so
    the source degrades to exactly the quote-form behaviour it has today — whereas a
    half-truthful sidecar would let an anchor claim the file says something it does not.

    Truncation is the subtle one. `read_table_text` stops at `TABLE_MAX_BYTES`, so every
    row past the ceiling is invisible to the parse; a sidecar built from what was read
    would look complete and address `rows/N` positions that mean nothing in the real
    file. The ceiling is inherited, not escapable, so the honest move is to decline.
    """
    if truncated:
        return (
            f"the row scan stopped at the {TABLE_MAX_BYTES}-byte read ceiling, so a "
            "structured view could only cover part of the table"
        )
    if ragged_rows:
        return f"{ragged_rows} row(s) do not match the {len(header)}-column header"
    return header_problem


def normalize_table_record(project_root: Path, record: dict[str, Any]) -> NormalizedSource:
    source_id = record_id(record)
    warnings = manifest_warnings(record)
    raw_path = table_raw_path(record)
    table_path = safe_workspace_path(project_root, raw_path) if raw_path else None
    if raw_path is None or table_path is None or not table_path.is_file():
        warnings.append(f"{source_id}: raw table file not found: {raw_path or '<missing>'}")
        return NormalizedSource(
            record=record,
            extraction_method="table_text",
            title=source_id,
            authors=[],
            abstract=None,
            outline=[],
            extracted_text="None extracted.",
            media=[],
            links=[],
            bibliography_files=[],
            included_paths=[],
            warnings=unique_values(warnings),
        )

    text, truncated, read_warnings = read_table_text(table_path, raw_path)
    warnings.extend(read_warnings)
    suffix = PurePosixPath(raw_path).suffix.lower()
    title = PurePosixPath(raw_path).name
    if not text.strip():
        warnings.append(f"{raw_path}: table file has no parseable rows")
        return NormalizedSource(
            record=record,
            extraction_method="table_text",
            title=title,
            authors=[],
            abstract=None,
            outline=[],
            extracted_text="None extracted.",
            media=[],
            links=[],
            bibliography_files=[],
            included_paths=[],
            warnings=unique_values(warnings),
        )

    delimiter = infer_table_delimiter(text[:8192], suffix)
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    header: list[str] = []
    # Seeded from the empty header rather than from `None`, so "the loop never found a
    # header" is a refusal by default instead of an acceptance by default. Fail-closed
    # has to survive the paths nobody reached, or it is only a convention.
    header_problem: str | None = table_header_problem(header)
    sample_rows: list[list[str]] = []
    # Every row, header-keyed, for the structured view — the uncapped complement to the
    # 20-row, 80-char-per-cell sample the body renders. `collecting` mirrors the three
    # conditions `table_structured_skip_reason` weighs, so that it is False by the end of
    # the loop for exactly the tables that get no sidecar; it exists only so a table
    # already known to be unemittable stops paying for rows nothing will read.
    structured_rows: list[dict[str, str]] = []
    collecting = not truncated and header_problem is None
    row_count = 0
    ragged_rows = 0
    first_ragged_line: int | None = None
    for line_number, row in enumerate(reader, start=1):
        if not header:
            # Recomputed, never latched: a leading blank line leaves `header` empty and
            # brings this branch round again, and a verdict carried over from that
            # non-header would disqualify the real header on the next line — emitting
            # `rows: []` for a table that has rows, the one outcome fail-closed forbids.
            # Safe to recompute because no data row can have been seen yet: `ragged_rows`
            # is only ever counted once `header` is non-empty, which ends this branch.
            header = [cell.strip() for cell in row]
            header_problem = table_header_problem(header)
            collecting = not truncated and header_problem is None
            continue
        row_count += 1
        if len(row) != len(header):
            ragged_rows += 1
            if first_ragged_line is None:
                first_ragged_line = line_number
            collecting = False
            structured_rows = []
        elif collecting:
            # Cells verbatim: `escape_table_cell`'s whitespace collapse and 80-char
            # ellipsis are render-time concessions to a Markdown table, and applying them
            # here would make an anchor's `expected` match a truncation of the evidence
            # rather than the evidence. No type inference either — CSV is untyped, so
            # "007" stays "007" and canonical equality compares it as the string it is.
            structured_rows.append(dict(zip(header, row, strict=True)))
        if len(sample_rows) < TABLE_SAMPLE_ROWS:
            sample_rows.append(row)
    if ragged_rows:
        warnings.append(
            f"{raw_path}: {ragged_rows} row(s) do not match the {len(header)}-column header "
            f"(first at line {first_ragged_line})"
        )
    structured_skip_reason = table_structured_skip_reason(
        header, header_problem, truncated, ragged_rows
    )
    structured: dict[str, Any] | None = None
    if structured_skip_reason is None:
        structured = {"columns": list(header), "rows": structured_rows}
    else:
        warnings.append(f"{raw_path}: no structured view emitted: {structured_skip_reason}")

    delimiter_label = "tab" if delimiter == "\t" else f"`{delimiter}`"
    row_count_label = f"at least {row_count} (truncated)" if truncated else str(row_count)
    text_lines = [
        f"Columns ({len(header)}): " + ", ".join(escape_table_cell(cell) for cell in header),
        f"Delimiter: {delimiter_label}",
        f"Data rows: {row_count_label}",
        "",
        f"Sample rows (first {len(sample_rows)}):",
        "",
        *render_sample_table(header, sample_rows),
    ]
    return NormalizedSource(
        record=record,
        extraction_method="table_text",
        title=title,
        authors=[],
        abstract=f"Tabular data with {len(header)} column(s) and {row_count_label} data row(s).",
        outline=[(2, "Columns"), (2, "Sample Rows")],
        extracted_text="\n".join(text_lines),
        media=[],
        links=[],
        bibliography_files=[],
        included_paths=[],
        warnings=unique_values(warnings),
        structured=structured,
    )


def artifact_dir_for_record(project_root: Path, config: dict[str, Any], record: dict[str, Any]) -> tuple[Path | None, str]:
    metadata = record_metadata(record)
    expected = f"{codebase_output_dir(config)}/{safe_source_id(record_id(record))}"
    relative = metadata.get("codebase_output_dir")
    if not isinstance(relative, str) or not relative.strip():
        relative = expected
    if relative.strip().replace("\\", "/").rstrip("/") != expected:
        return None, relative
    path = safe_workspace_path(project_root, relative)
    if path is None:
        return None, relative
    return path, relative


def codebase_artifact_path_is_contained(artifact_dir: Path, path: Path) -> bool:
    """Reject symlinks and paths resolving outside one deposited artifact root."""

    if artifact_dir.is_symlink() or path.is_symlink():
        return False
    try:
        relative = path.relative_to(artifact_dir)
        resolved_root = artifact_dir.resolve()
        resolved = path.resolve()
    except (OSError, ValueError):
        return False
    current = artifact_dir
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            return False
    return resolved == resolved_root or resolved_root in resolved.parents


def codebase_artifact_root_is_contained(project_root: Path, artifact_dir: Path) -> bool:
    try:
        relative = artifact_dir.relative_to(project_root)
        resolved_project = project_root.resolve()
        resolved_artifact = artifact_dir.resolve()
    except (OSError, ValueError):
        return False
    current = project_root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            return False
    return resolved_artifact == resolved_project or resolved_project in resolved_artifact.parents


def artifact_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def preferred_artifact_file(artifact_dir: Path, artifact_files: list[Path]) -> Path | None:
    indexed = {path.relative_to(artifact_dir).as_posix(): path for path in artifact_files}
    for filename in (*CODEBASE_JSON_ARTIFACTS, *CODEBASE_TEXT_ARTIFACTS):
        candidate = indexed.get(filename)
        if candidate is not None:
            return candidate
    return artifact_files[0] if artifact_files else None


def codebase_manifest_errors(
    manifest: Any,
    *,
    project_root: Path,
    source_id: str,
    artifact_dir: Path,
    artifact_files: list[Path],
) -> tuple[list[str], list[dict[str, Any]], dict[str, Any] | None]:
    errors: list[str] = []
    checksums: list[dict[str, Any]] = []
    if not isinstance(manifest, dict):
        return ["artifact manifest must be a JSON object"], checksums, None
    if manifest.get("schema_version") != CODEBASE_ARTIFACT_MANIFEST_SCHEMA_VERSION:
        errors.append(
            f"artifact manifest schema_version must be {CODEBASE_ARTIFACT_MANIFEST_SCHEMA_VERSION!r}"
        )
    if manifest.get("artifact_kind") != "codebase_evidence":
        errors.append("artifact manifest artifact_kind must be 'codebase_evidence'")
    if manifest.get("source_id") != source_id:
        errors.append(f"artifact manifest source_id must match {source_id!r}")
    generated_at = manifest.get("generated_at")
    if not isinstance(generated_at, str) or not generated_at.strip():
        errors.append("artifact manifest generated_at must be a non-empty string")
    producer = manifest.get("producer")
    if not isinstance(producer, dict) or not all(
        isinstance(producer.get(field), str) and producer[field].strip()
        for field in ("name", "version")
    ):
        errors.append("artifact manifest producer must name the external worker and version")

    invocation = manifest.get("invocation")
    if not isinstance(invocation, dict):
        errors.append("artifact manifest invocation must be an object")
    else:
        argv = invocation.get("argv")
        if not isinstance(argv, list) or not argv or not all(
            isinstance(item, str) and item.strip() for item in argv
        ):
            errors.append("artifact manifest invocation.argv must be a non-empty structured string list")
        if invocation.get("executed_by") != "external_worker":
            errors.append("artifact manifest invocation.executed_by must be 'external_worker'")
        for field in ("plugins_enabled", "hooks_enabled", "network_access"):
            if invocation.get(field) is not False:
                errors.append(f"artifact manifest invocation.{field} must be false")

    declared = manifest.get("files")
    declared_by_path: dict[str, dict[str, Any]] = {}
    if not isinstance(declared, list) or not declared:
        errors.append("artifact manifest files must be a non-empty list")
    else:
        if len(declared) > CODEBASE_MAX_ARTIFACT_FILES:
            errors.append(
                f"artifact manifest files exceed limit {CODEBASE_MAX_ARTIFACT_FILES}"
            )
        for index, item in enumerate(declared[: CODEBASE_MAX_ARTIFACT_FILES + 1]):
            if not isinstance(item, dict):
                errors.append(f"artifact manifest files[{index}] must be an object")
                continue
            relative_text = item.get("path")
            if not isinstance(relative_text, str) or not relative_text.strip():
                errors.append(f"artifact manifest files[{index}].path must be non-empty")
                continue
            normalized = relative_text.strip().replace("\\", "/")
            relative = PurePosixPath(normalized)
            if relative.is_absolute() or ".." in relative.parts or normalized == CODEBASE_ARTIFACT_MANIFEST:
                errors.append(f"artifact manifest files[{index}].path is unsafe: {relative_text!r}")
                continue
            if normalized in declared_by_path:
                errors.append(f"artifact manifest repeats file path {normalized!r}")
                continue
            declared_by_path[normalized] = item

    actual_by_path = {
        path.relative_to(artifact_dir).as_posix(): path
        for path in artifact_files
    }
    if set(declared_by_path) != set(actual_by_path):
        missing = sorted(set(actual_by_path) - set(declared_by_path))
        extra = sorted(set(declared_by_path) - set(actual_by_path))
        if missing:
            errors.append("artifact manifest omits deposited file(s): " + ", ".join(missing))
        if extra:
            errors.append("artifact manifest lists missing file(s): " + ", ".join(extra))
    for relative, path in sorted(actual_by_path.items()):
        item = declared_by_path.get(relative)
        if item is None:
            continue
        try:
            size_bytes = path.stat().st_size
            checksum = artifact_sha256(path)
        except OSError as exc:
            errors.append(f"cannot verify deposited artifact {relative}: {exc}")
            continue
        if item.get("size_bytes") != size_bytes:
            errors.append(f"artifact manifest size mismatch for {relative}")
        if item.get("sha256") != checksum:
            errors.append(f"artifact manifest checksum mismatch for {relative}")
        checksums.append(
            {
                "path": relative_label(project_root, path),
                "sha256": checksum,
                "size_bytes": size_bytes,
            }
        )

    provenance = None
    if isinstance(producer, dict) and isinstance(invocation, dict) and isinstance(generated_at, str):
        provenance = {
            "trust": "self_asserted_external_worker",
            "producer": {
                "name": producer.get("name"),
                "version": producer.get("version"),
            },
            "generated_at": generated_at,
            "invocation": {
                "argv": invocation.get("argv"),
                "executed_by": invocation.get("executed_by"),
                "plugins_enabled": invocation.get("plugins_enabled"),
                "hooks_enabled": invocation.get("hooks_enabled"),
                "network_access": invocation.get("network_access"),
            },
        }
    return errors, checksums, provenance


def inspect_codebase_artifact_bundle(
    project_root: Path,
    artifact_dir: Path | None,
    source_id: str,
) -> CodebaseArtifactIntake:
    if artifact_dir is None or not artifact_dir.exists():
        return CodebaseArtifactIntake("missing", [], None, None, [], None, [])
    artifact_label = relative_label(project_root, artifact_dir)
    if (
        not artifact_dir.is_dir()
        or artifact_dir.is_symlink()
        or not codebase_artifact_root_is_contained(project_root, artifact_dir)
    ):
        return CodebaseArtifactIntake(
            "invalid",
            [],
            None,
            None,
            [],
            None,
            [f"{artifact_label}: codebase artifact root must be a regular in-workspace directory"],
        )

    warnings: list[str] = []
    artifact_files: list[Path] = []
    manifest_path: Path | None = None
    total_bytes = 0
    seen_files = 0
    seen_entries = 0
    unsafe = False
    for path in _walk_paths(artifact_dir):
        seen_entries += 1
        if seen_entries > CODEBASE_MAX_ARTIFACT_ENTRIES:
            warnings.append(
                f"{artifact_label}: artifact entries exceed limit {CODEBASE_MAX_ARTIFACT_ENTRIES}"
            )
            unsafe = True
            break
        relative = path.relative_to(artifact_dir)
        relative_text = relative.as_posix()
        if any(part.startswith(".") for part in relative.parts):
            warnings.append(f"{artifact_label}/{relative_text}: hidden codebase artifact refused")
            unsafe = True
            continue
        if path.is_symlink() or (path.exists() and not codebase_artifact_path_is_contained(artifact_dir, path)):
            warnings.append(f"{artifact_label}/{relative_text}: symlinked or escaping codebase artifact refused")
            unsafe = True
            continue
        if not path.is_file():
            continue
        seen_files += 1
        if seen_files > CODEBASE_MAX_ARTIFACT_FILES:
            warnings.append(
                f"{artifact_label}: artifact file count exceeds limit {CODEBASE_MAX_ARTIFACT_FILES}"
            )
            unsafe = True
            break
        try:
            total_bytes += path.stat().st_size
        except OSError as exc:
            warnings.append(f"{artifact_label}/{relative_text}: cannot stat codebase artifact: {exc}")
            unsafe = True
            continue
        if total_bytes > CODEBASE_MAX_ARTIFACT_BYTES:
            warnings.append(
                f"{artifact_label}: artifact bytes exceed limit {CODEBASE_MAX_ARTIFACT_BYTES}"
            )
            unsafe = True
            break
        if relative_text == CODEBASE_ARTIFACT_MANIFEST:
            manifest_path = path
            continue
        if path.suffix.lower() not in CODEBASE_SUPPORTED_ARTIFACT_SUFFIXES:
            warnings.append(f"{artifact_label}/{relative_text}: executable or unsupported artifact refused")
            unsafe = True
            continue
        artifact_files.append(path)

    artifact_files.sort(key=lambda path: path.relative_to(artifact_dir).as_posix())
    artifact_paths = [relative_label(project_root, path) for path in artifact_files]
    checksums: list[dict[str, Any]] = []
    for path in artifact_files:
        try:
            checksums.append(
                {
                    "path": relative_label(project_root, path),
                    "sha256": artifact_sha256(path),
                    "size_bytes": path.stat().st_size,
                }
            )
        except OSError as exc:
            warnings.append(f"{relative_label(project_root, path)}: cannot hash codebase artifact: {exc}")
            unsafe = True

    preferred = preferred_artifact_file(artifact_dir, artifact_files)
    if manifest_path is None:
        if unsafe:
            status = "invalid"
            preferred = None
        else:
            status = "legacy_unbound"
            warnings.append(
                f"{artifact_label}: artifact-manifest.json is missing; artifact remains legacy/unbound evidence"
            )
        return CodebaseArtifactIntake(status, artifact_paths, preferred, None, checksums, None, warnings)

    manifest_label = relative_label(project_root, manifest_path)
    try:
        manifest = json.loads(_bounded_text(manifest_path))
    except (OSError, json.JSONDecodeError) as exc:
        warnings.append(f"{manifest_label}: invalid codebase artifact manifest: {exc}")
        return CodebaseArtifactIntake("invalid", artifact_paths, None, manifest_label, checksums, None, warnings)
    errors, verified_checksums, provenance = codebase_manifest_errors(
        manifest,
        project_root=project_root,
        source_id=source_id,
        artifact_dir=artifact_dir,
        artifact_files=artifact_files,
    )
    warnings.extend(f"{manifest_label}: {error}" for error in errors)
    if unsafe or errors or preferred is None:
        return CodebaseArtifactIntake("invalid", artifact_paths, None, manifest_label, checksums, provenance, warnings)
    return CodebaseArtifactIntake(
        "validated",
        artifact_paths,
        preferred,
        manifest_label,
        verified_checksums,
        provenance,
        warnings,
    )


def json_summary(value: Any) -> str | None:
    if not isinstance(value, dict):
        return None
    for key in ("summary", "description", "overview", "abstract"):
        item = value.get(key)
        if isinstance(item, str) and item.strip():
            return normalize_markdown_spacing(item)
    return None


def json_outline(value: Any) -> list[tuple[int, str]]:
    if isinstance(value, dict):
        keys = [key for key in value if isinstance(key, str) and key not in {"summary", "description", "overview"}]
        return [(2, key.replace("_", " ").title()) for key in keys[:20]]
    if isinstance(value, list):
        return [(2, "List Items")]
    return []


def json_warnings(value: Any) -> list[str]:
    if not isinstance(value, dict):
        return []
    warnings = value.get("warnings") or value.get("parse_warnings")
    if not isinstance(warnings, list):
        return []
    return [warning for warning in warnings if isinstance(warning, str) and warning.strip()]


def read_codebase_artifact(project_root: Path, artifact_path: Path) -> tuple[str, str | None, list[tuple[int, str]], list[str], list[str]]:
    relative_path = relative_label(project_root, artifact_path)
    try:
        text = _bounded_text(artifact_path, errors="ignore")
    except OSError as exc:
        return "None extracted.", None, [], [], [f"{relative_path}: cannot read codebase artifact: {exc}"]
    if artifact_path.suffix.lower() == ".json":
        try:
            value = json.loads(text)
        except json.JSONDecodeError as exc:
            return text or "None extracted.", None, [], extract_links(text), [f"{relative_path}: invalid JSON: {exc}"]
        rendered = json.dumps(value, indent=2, sort_keys=True)
        summary = json_summary(value) or "Structured codebase adapter artifact."
        return rendered, summary, json_outline(value), extract_links(rendered), json_warnings(value)
    normalized = normalize_markdown_spacing(text)
    summary = next((line.strip("# ") for line in normalized.splitlines() if line.strip()), None)
    return normalized or "None extracted.", summary, extract_pdf_outline(normalized), extract_links(normalized), []


def normalize_execution_record(project_root: Path, config: dict[str, Any], record: dict[str, Any]) -> NormalizedSource:
    """Preserve all observations and receipt claims without assigning evaluator authority."""
    report = _execution_evidence.inspect_execution(project_root, config, record)
    metadata = record.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}
        record["metadata"] = metadata
    metadata["execution_evidence"] = report
    warnings = manifest_warnings(record)
    if not report["valid"]:
        warnings.append("Execution evidence refused: " + report["reason"])
    warnings.append("Observed outcomes and structural validation do not establish independent verification; receipt authority is evaluated under current host policy.")
    paths = [f"sources/evidence/{safe_source_id(record_id(record))}/{path}" for path in report.get("originals", {})]
    return NormalizedSource(
        record=record, extraction_method="execution_evidence" if report["valid"] else "execution_stub",
        title=record.get("title") or record_id(record), authors=[], abstract="Execution observations, hypotheses, and separately bound verification receipts.",
        outline=[(2, "Execution Evidence")], extracted_text=json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False),
        media=[], links=[], bibliography_files=[], included_paths=paths, warnings=unique_values(warnings),
    )


def normalize_market_record(project_root: Path, config: dict[str, Any], record: dict[str, Any]) -> NormalizedSource:
    """Keep exact scalar observations and the delegated slice's completeness limits."""
    report = _market_evidence.inspect_market(project_root, config, record)
    metadata = record.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}
        record["metadata"] = metadata
    metadata["market_evidence"] = report
    warnings = manifest_warnings(record)
    if not report["valid"]:
        warnings.append("Market evidence refused: " + report["reason"])
    else:
        warnings.extend("Market coverage gap: " + gap for gap in report["completeness"]["gaps"])
    warnings.append("Provider identity, completeness and feed claims are unverified; host usage authority and temporal availability are evaluated separately.")
    return NormalizedSource(
        record=record, extraction_method="market_evidence" if report["valid"] else "market_stub",
        title=record.get("title") or record_id(record), authors=[], abstract="Delegated filings and price observations with explicit scope and coverage gaps.",
        outline=[(2, "Market Observations")], extracted_text=json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False),
        media=[], links=[], bibliography_files=[], warnings=unique_values(warnings),
        included_paths=[f"sources/evidence/{safe_source_id(record_id(record))}/{path}" for path in report.get("originals", {})],
        structured=report.get("data") if report["valid"] else None,
    )


def normalize_qualified_packet(project_root: Path, config: dict[str, Any], record: dict[str, Any]) -> NormalizedSource:
    """Render only after original-byte validation, retaining loss-explicit qualifications."""
    report = _qualified_packet.inspect_packet(project_root, config, record)
    metadata = record.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}
        record["metadata"] = metadata
    metadata["qualified_context"] = report
    metadata["codebase_intake_status"] = "validated" if report["valid"] else "invalid"
    metadata["codebase_execution_scope"] = "external_worker_only"
    original = report.get("original") or {}
    delivery = report.get("delivery_manifest") or {}
    manifest = delivery.get("provenance") or {}
    paths = [original["path"]] if "path" in original else []
    metadata["codebase_artifact_paths"] = paths
    metadata["codebase_artifact_manifest"] = delivery.get("path")
    metadata["codebase_artifact_checksums"] = [{"path": original["path"], "sha256": original["sha256"], "size_bytes": original["bytes"]}] if original else []
    metadata["codebase_artifact_provenance"] = {"trust": "self_asserted_external_worker", **{key: manifest.get(key) for key in ("producer", "generated_at", "invocation")}} if manifest else None
    warnings = manifest_warnings(record)
    if not report["valid"] or not report.get("policy_satisfied"):
        warnings.append("Qualified packet refused: " + report.get("reason", report.get("policy_reason", "invalid")))
    warnings.append("Packet validation is structural; worker authentication and host live reconciliation are not established.")
    if report.get("omitted_fields"):
        warnings.append("Opaque selected-file content is omitted from this rendering; original bytes remain referenced with their digest and omitted JSON pointers.")
    return NormalizedSource(
        record=record, extraction_method="codebase_context" if report["valid"] else "codebase_stub",
        title=codebase_title(record), authors=[], abstract="Qualified codebase context with explicit producer qualifications and host validation limits.",
        outline=[(2, "Qualified Context")], extracted_text=json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False),
        media=[], links=[record_url(record)] if record_url(record) else [], bibliography_files=[],
        included_paths=paths, warnings=unique_values(warnings),
    )


def normalize_codebase_record(project_root: Path, config: dict[str, Any], record: dict[str, Any]) -> NormalizedSource:
    try:
        profiled = _qualified_packet.profile_for(config, record) is not None
    except _qualified_packet.IntakeInvalid:
        profiled = True
    if profiled:
        return normalize_qualified_packet(project_root, config, record)
    source_id = record_id(record)
    metadata = record.setdefault("metadata", {})
    if not isinstance(metadata, dict):
        metadata = {}
        record["metadata"] = metadata
    warnings = manifest_warnings(record)
    provider = metadata.get("codebase_tool") if isinstance(metadata.get("codebase_tool"), str) else None
    if provider is None:
        provider = codebase_provider_from_config(config)
        if provider:
            metadata["codebase_tool"] = provider
    artifact_dir, artifact_dir_label = artifact_dir_for_record(project_root, config, record)
    expected_artifact_dir = f"{codebase_output_dir(config)}/{safe_source_id(source_id)}"
    if artifact_dir is None and artifact_dir_label != expected_artifact_dir:
        warnings.append(
            f"{source_id}: codebase_output_dir {artifact_dir_label!r} does not match reserved path "
            f"{expected_artifact_dir!r}; refusing artifact lookup"
        )
    intake = inspect_codebase_artifact_bundle(project_root, artifact_dir, source_id)
    metadata["codebase_artifact_paths"] = intake.artifact_paths
    metadata["codebase_intake_status"] = intake.status
    metadata["codebase_execution_scope"] = "external_worker_only"
    metadata["codebase_artifact_manifest"] = intake.manifest_path
    metadata["codebase_artifact_checksums"] = intake.checksums
    metadata["codebase_artifact_provenance"] = intake.provenance
    warnings.extend(intake.warnings)
    title = codebase_title(record)
    links = [record_url(record)] if record_url(record) else []

    raw_intake = metadata.get("codebase_intake")
    if isinstance(raw_intake, dict) and raw_intake.get("bounded") is False:
        warnings.append(
            f"{source_id}: raw code snapshot exceeds the inventory bound and cannot be normalized"
        )
        intake.preferred_artifact = None
        metadata["codebase_intake_status"] = "invalid"

    artifact = intake.preferred_artifact
    if artifact is None:
        if intake.status == "invalid" or metadata["codebase_intake_status"] == "invalid":
            warnings.append(
                f"{source_id}: deposited codebase artifact failed bounded nonexecution/provenance validation"
            )
        else:
            warnings.append(
                f"{source_id}: no codebase adapter artifact found at {artifact_dir_label}. "
                "Have a separately authorized external worker deposit an inert artifact and manifest there."
            )
        return NormalizedSource(
            record=record,
            extraction_method="codebase_stub",
            title=title,
            authors=[],
            abstract=(
                "Codebase architecture stub. Adapter output has not been recorded as a validated "
                "external-worker artifact."
            ),
            outline=[(2, "Codebase Evidence"), (2, "Adapter Artifact")],
            extracted_text=f"No validated codebase artifact found under `{artifact_dir_label}`.",
            media=[],
            links=[link for link in links if link],
            bibliography_files=[],
            included_paths=[],
            warnings=unique_values(warnings),
        )

    extracted_text, abstract, outline, artifact_links, artifact_warnings = read_codebase_artifact(project_root, artifact)
    warnings.extend(artifact_warnings)
    return NormalizedSource(
        record=record,
        extraction_method="codebase_context",
        title=title,
        authors=[],
        abstract=abstract or "Codebase architecture context extracted from a local adapter artifact.",
        outline=outline or [(2, "Codebase Adapter Artifact")],
        extracted_text=extracted_text,
        media=[],
        links=unique_values([link for link in [*links, *artifact_links] if link]),
        bibliography_files=[],
        included_paths=intake.artifact_paths,
        warnings=unique_values(warnings),
    )


def raw_paths(record: dict[str, Any], included_paths: list[str]) -> list[str]:
    paths: list[str] = []
    value = record.get("raw_paths")
    if isinstance(value, list):
        paths.extend(path for path in value if isinstance(path, str))
    for key in ("latex_root", "raw_pdf"):
        path = record.get(key)
        if isinstance(path, str):
            paths.append(path)
    paths.extend(included_paths)
    return unique_values(paths)


def status_for(source: NormalizedSource) -> str:
    if source.capture_status is not None:
        return source.capture_status
    if source.adapter_status is not None:
        # The adapter's own verdict wins. Status is inferred from the body everywhere
        # else, but a rendering that capped or dropped payload content looks complete
        # from the outside — only the adapter knows it is `partial`.
        return source.adapter_status
    if source.extraction_method in {"link_stub", "web_stub", "codebase_stub", "execution_stub", "market_stub"}:
        return "stubbed"
    if source.extraction_method in {"codebase_context", "execution_evidence", "market_evidence"}:
        return "content_extracted" if source.extracted_text and source.extracted_text != "None extracted." else "partial"
    if not source.extracted_text or source.extracted_text == "None extracted.":
        # A scanned/image-only PDF still produced a usable (degraded) record
        # that an orchestrator can route to OCR; reserve `failed` for broken
        # extraction paths.
        return "partial" if source.needs_ocr else "failed"
    if source.extraction_method in {"pdf_text", "html_text", "table_text"}:
        return "content_extracted"
    if not source.abstract or any("include file not found" in warning for warning in source.warnings):
        return "partial"
    return "content_extracted"


def confidence_for(source: NormalizedSource) -> str:
    status = status_for(source)
    if source.needs_ocr:
        return "low"
    if source.extraction_method in {"codebase_context", "execution_evidence", "market_evidence"}:
        return "medium"
    if source.extraction_method in {"codebase_stub", "execution_stub", "market_stub"}:
        return "low"
    if source.extraction_method == "link_stub":
        return "high"
    if source.extraction_method == "web_stub":
        return "medium"
    if source.extraction_method == "table_text" and status == "content_extracted":
        return "high"
    if source.extraction_method in {"pdf_text", "html_text"} and status == "content_extracted":
        return "medium"
    if status == "content_extracted" and source.title and source.abstract and source.outline:
        return "high"
    if status in {"content_extracted", "partial"}:
        return "medium"
    return "low"


def arxiv_id_from_record(record: dict[str, Any]) -> str | None:
    provenance = record.get("provenance")
    if isinstance(provenance, dict) and isinstance(provenance.get("arxiv_id"), str):
        return provenance["arxiv_id"]
    metadata = record.get("metadata")
    if isinstance(metadata, dict) and isinstance(metadata.get("arxiv_id"), str):
        return metadata["arxiv_id"]
    source_id = record.get("id")
    if isinstance(source_id, str) and source_id.startswith("paper:"):
        value = source_id.removeprefix("paper:")
        if re.match(r"^\d{4}\.\d{4,5}v\d+$", value):
            return value
    raw_pdf = raw_pdf_value(record)
    if raw_pdf:
        stem = PurePosixPath(raw_pdf).stem
        if re.match(r"^\d{4}\.\d{4,5}v\d+$", stem):
            return stem
    return None


def academic_metadata_from_record(record: dict[str, Any]) -> dict[str, Any] | None:
    provenance = record.get("provenance")
    if not isinstance(provenance, dict):
        return None
    field_map = {
        "academic_provider": "provider",
        "academic_source_type": "source_type",
        "venue": "venue",
        "publication_year": "publication_year",
        "oa_status": "oa_status",
        "peer_review_status": "peer_review_status",
        "arxiv_id": "arxiv_id",
        "openalex_work_id": "openalex_work_id",
        "doi": "doi",
    }
    academic: dict[str, Any] = {}
    for source_key, target_key in field_map.items():
        value = provenance.get(source_key)
        if isinstance(value, str) and value.strip():
            academic[target_key] = value.strip()
        elif source_key == "publication_year" and isinstance(value, int) and not isinstance(value, bool):
            academic[target_key] = value
    return academic or None


def standards_metadata_from_record(record: dict[str, Any]) -> dict[str, Any] | None:
    provenance = record.get("provenance")
    if not isinstance(provenance, dict):
        return None
    standards = provenance.get("standards")
    if not isinstance(standards, dict):
        return None
    return dict(standards)


def content_hash(source: NormalizedSource) -> str:
    material = "\n\n".join(
        [
            source.title or "",
            "\n".join(source.authors),
            source.abstract or "",
            source.extracted_text,
        ]
    )
    return "sha256:" + hashlib.sha256(material.encode("utf-8")).hexdigest()


def frontmatter_for(
    source: NormalizedSource,
    manifest_path: str,
    output_path: Path,
    date_text: str,
    manifest_records: list[dict[str, Any]] | None = None,
    project_root: Path | None = None,
    normalized_at: str | None = None,
    structured_view: dict[str, str] | None = None,
    created_date: str | None = None,
    read_created_date: bool = True,
) -> dict[str, Any]:
    record = source.record
    metadata = record_metadata(record)
    academic = academic_metadata_from_record(record)
    standards = standards_metadata_from_record(record)
    created = (existing_created_date(output_path) if read_created_date else created_date) or date_text
    normalized_at = normalized_at or timestamp_utc()
    url = record_url(record)
    venue = academic.get("venue") if academic else None
    doi = academic.get("doi") if academic else None
    openalex_id = academic.get("openalex_work_id") if academic else None
    arxiv_id = arxiv_id_from_record(record)
    unusable_reasons = record_unusable_evidence_reasons(record)
    native_html = source.extraction_method == "html_text" and record.get("kind") == "html" and not source.adapter_name
    if native_html and source.html_usability_version is not None and (
        not valid_html_usability_version(source.html_usability_version)
        or source.html_usability_version != HTML_USABILITY_VERSION
    ):
        raise ValueError("The native HTML writer cannot stamp an invalid or unsupported classification revision.")
    frontmatter: dict[str, Any] = {
        "type": "normalized_source",
        "normalized_format": NORMALIZED_FORMAT_VERSION,
        "source_id": record.get("id"),
        "source_kind": record.get("kind"),
        **({"host_capture": metadata.get("host_capture")} if record.get("kind") == "host_capture" else {}),
        **({"host_capture_normalization_version": 1}
           if record.get("kind") == "host_capture" and metadata.get("host_capture", {}).get("schema_version") == "evidence-host-capture/v2" else {}),
        "status": status_for(source),
        "evidence_usable": not unusable_reasons,
        "unusable_evidence_reasons": unusable_reasons or None,
        **({"html_usability_version": source.html_usability_version}
           if native_html and source.html_usability_version is not None else {}),
        "created": created,
        "updated": date_text,
        "normalized_at": normalized_at,
        "raw_paths": raw_paths(record, source.included_paths),
        "manifest_path": manifest_path,
        # An adapter-produced record names the adapter as its producer, not this
        # script: the content is the adapter's, and staleness for these records is
        # decided by comparing this identity to the configured one.
        "normalizer": {
            "name": source.adapter_name or NORMALIZER_NAME,
            "version": source.adapter_version if source.adapter_name else NORMALIZER_VERSION,
        },
        "parse_warnings": source.warnings,
        "title": source.title,
        "title_source": source.title_source,
        "extracted_title": source.extracted_title,
        "authors": source.authors,
        "venue": venue or ("arXiv" if arxiv_id else None),
        "date": None,
        "doi": doi,
        "openalex_id": openalex_id,
        "arxiv_id": arxiv_id,
        "url": url,
        "raw_pdf": raw_pdf_value(record),
        "latex_root": record.get("latex_root") if isinstance(record.get("latex_root"), str) else None,
        "entrypoint": record.get("entrypoint") if isinstance(record.get("entrypoint"), str) else None,
        "repo_full_name": repo_full_name(record),
        "codebase_repo": codebase_repo(record) if is_codebase_record(record) else None,
        "codebase_revision": metadata.get("codebase_revision") if isinstance(metadata.get("codebase_revision"), str) else None,
        "codebase_tool": metadata.get("codebase_tool") if isinstance(metadata.get("codebase_tool"), str) else None,
        "codebase_artifact_paths": metadata.get("codebase_artifact_paths") if isinstance(metadata.get("codebase_artifact_paths"), list) else None,
        "qualified_context": metadata.get("qualified_context") if isinstance(metadata.get("qualified_context"), dict) else None,
        "execution_evidence": metadata.get("execution_evidence") if isinstance(metadata.get("execution_evidence"), dict) else None,
        **({"market_evidence": metadata["market_evidence"]} if "market_evidence" in metadata else {}),
        "codebase_intake_status": metadata.get("codebase_intake_status")
        if isinstance(metadata.get("codebase_intake_status"), str)
        else None,
        "codebase_execution_scope": metadata.get("codebase_execution_scope")
        if isinstance(metadata.get("codebase_execution_scope"), str)
        else None,
        "codebase_artifact_manifest": metadata.get("codebase_artifact_manifest")
        if isinstance(metadata.get("codebase_artifact_manifest"), str)
        else None,
        "codebase_artifact_checksums": metadata.get("codebase_artifact_checksums")
        if isinstance(metadata.get("codebase_artifact_checksums"), list)
        else None,
        "codebase_artifact_provenance": metadata.get("codebase_artifact_provenance")
        if isinstance(metadata.get("codebase_artifact_provenance"), dict)
        else None,
        "provider": codebase_provider(record) if is_codebase_record(record) else link_provider(record) if source.extraction_method in {"link_stub", "web_stub"} else None,
        "fetch_status": "artifact_recorded" if source.extraction_method == "codebase_context" else "not_fetched" if source.extraction_method in {"link_stub", "web_stub", "codebase_stub"} else None,
        "extraction_method": source.extraction_method,
        "pdf_extractor": {
            "name": source.pdf_extractor,
            "version": source.pdf_extractor_version,
        }
        if source.pdf_extractor
        else None,
        # How much of the payload this rendering actually contains. Grounding is by
        # containment, so capped-away content is citable but never quotable; this is
        # what makes that visible instead of silent.
        "rendered_coverage": source.rendered_coverage,
        # The uncapped complement to that coverage: where `rendered_coverage` measures
        # what the body lost, this binds the file that lost nothing. Passed in rather
        # than derived from `source`, because the digest can only be computed from bytes
        # that are already on disk — see `write_normalized_source`.
        "structured_view": structured_view,
        "content_hash": content_hash(source),
        "raw_fingerprint": record_raw_fingerprint(record),
        "references_source_ids": matched_reference_source_ids(source, manifest_records, project_root) or None,
        "academic": academic,
        "standards": standards,
        "provenance": record.get("provenance") if isinstance(record.get("provenance"), dict) else None,
        "needs_ocr": True if source.needs_ocr else None,
        "language": None if source.extraction_method == "docx_text_tables" else "en",
        "confidence": confidence_for(source),
        "title_confidence": source.title_confidence if source.extraction_method == "pdf_text" else None,
        "abstract_confidence": source.abstract_confidence if source.extraction_method == "pdf_text" else None,
    }
    return frontmatter


def render_yaml(frontmatter: dict[str, Any]) -> str:
    class AliasFreeDumper(yaml.SafeDumper):
        def ignore_aliases(self, _data):
            return True

    return yaml.dump(
        frontmatter,
        Dumper=AliasFreeDumper,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
    ).strip()


def render_citation_metadata(source: NormalizedSource) -> list[str]:
    record = source.record
    metadata = record_metadata(record)
    lines: list[str] = []
    repo = repo_full_name(record)
    codebase = codebase_repo(record) if is_codebase_record(record) else None
    url = record_url(record)
    if codebase and not repo:
        lines.append(f"- Codebase: {codebase}")
    if repo:
        lines.append(f"- Repository: {repo}")
    if url:
        lines.append(f"- URL: {url}")
    tool = metadata.get("codebase_tool")
    if isinstance(tool, str) and tool.strip():
        lines.append(f"- Codebase tool: {tool}")
    artifact_paths = metadata.get("codebase_artifact_paths")
    if isinstance(artifact_paths, list) and artifact_paths:
        lines.append("- Codebase artifacts: " + ", ".join(f"`{path}`" for path in artifact_paths if isinstance(path, str)))
    if source.title and not url:
        lines.append(f"- Title: {source.title}")
    if source.authors:
        lines.append(f"- Authors: {', '.join(source.authors)}")
    arxiv_id = arxiv_id_from_record(record)
    if arxiv_id:
        lines.append("- Venue: arXiv")
        lines.append(f"- arXiv ID: {arxiv_id}")
    raw_pdf = raw_pdf_value(record)
    if raw_pdf:
        lines.append(f"- Raw PDF: `{raw_pdf}`")
    return lines or ["None recorded."]


def render_outline(outline: list[tuple[int, str]]) -> list[str]:
    if not outline:
        return ["None extracted."]
    lines: list[str] = []
    for level, title in outline:
        indent = "  " * max(0, level - 2)
        lines.append(f"{indent}- {title}")
    return lines


def render_media(media: list[MediaReference]) -> list[str]:
    if not media:
        return ["- None recorded."]
    lines: list[str] = []
    for item in media:
        details: list[str] = []
        if item.label:
            details.append(f"label `{item.label}`")
        if item.graphics:
            details.append("graphics " + ", ".join(f"`{graphic}`" for graphic in item.graphics))
        suffix = f" ({'; '.join(details)})" if details else ""
        caption = item.caption or "No caption extracted."
        lines.append(f"- {item.kind.title()}: {caption}{suffix}")
    return lines


def render_links(source: NormalizedSource) -> list[str]:
    lines: list[str] = []
    lines.extend(f"- {link}" for link in source.links)
    if source.bibliography_files:
        lines.append("- Bibliography files: " + ", ".join(f"`{value}`" for value in source.bibliography_files))
    return lines or ["- None recorded."]


def render_raw_paths(paths: list[str]) -> list[str]:
    return [f"- `{path}`" for path in paths] if paths else ["- None recorded."]


def render_warnings(warnings: list[str]) -> list[str]:
    return [f"- {warning}" for warning in warnings] if warnings else ["- None recorded."]


def render_markdown(source: NormalizedSource, frontmatter: dict[str, Any]) -> str:
    title = source.title or str(source.record.get("id", "Untitled source"))
    paths = frontmatter.get("raw_paths")
    raw_path_lines = render_raw_paths(paths if isinstance(paths, list) else [])
    sections = [
        "---",
        render_yaml(frontmatter),
        "---",
        "",
        f"# {title}",
        "",
        "## Citation Metadata",
        "",
        *render_citation_metadata(source),
        "",
        "## Abstract",
        "",
        source.abstract or "None extracted.",
        "",
        "## Outline",
        "",
        *render_outline(source.outline),
        "",
        "## Extracted Text",
        "",
        source.extracted_text or "None extracted.",
        "",
        "## Figures and Tables",
        "",
        *render_media(source.media),
        "",
        "## Links",
        "",
        *render_links(source),
        "",
        "## Raw Source Paths",
        "",
        *raw_path_lines,
        "",
        "## Parse Warnings",
        "",
        *render_warnings(source.warnings),
        "",
    ]
    return "\n".join(sections)


def normalized_output_path(source: NormalizedSource, normalized_root: Path) -> Path:
    return normalized_output_path_for_record(source.record, normalized_root)


def structured_view_path_for_record(output_path: Path) -> Path:
    """The sidecar belonging to a record file, named the way the record is.

    Both names are built from the same `safe_source_id`, so the sidecar can be found
    from the record without re-reading the record — which matters on the cleanup path,
    where the record may be the malformed thing being removed.
    """
    return output_path.with_name(output_path.stem + STRUCTURED_VIEW_SUFFIX)


def render_structured_view(payload: dict[str, Any]) -> bytes:
    """The exact bytes a structured-view sidecar holds, for a given payload.

    Deterministic by construction: keys sorted, two-space indent, one trailing newline,
    UTF-8, no ASCII escaping. The record binds these bytes by digest, so the same payload
    has to render identically on every machine and every run — otherwise re-normalizing
    an unchanged source would produce a different hash and invalidate a binding nothing
    had a reason to change. Sorted keys also make the file diffable, which is the whole
    argument for indenting a machine-read artifact at all.
    """
    text = json.dumps(
        payload,
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
        separators=(",", ": "),
        allow_nan=False,
    )
    return (text + "\n").encode("utf-8")


def declared_structured_path(sidecar: Path, project_root: Path | None) -> str:
    """The sidecar's location as the record declares it.

    Workspace-relative and POSIX-spelled, like every other path in the frontmatter, so a
    reader resolves them all the same way. The contract requires the declaration to be a
    relative, traversal-free tail of the sidecar's canonical location; when the caller
    did not say where the workspace root is, the bare filename is the longest tail that
    is still certainly relative.
    """
    if project_root is not None:
        try:
            return sidecar.resolve().relative_to(Path(project_root).resolve()).as_posix()
        except ValueError:
            pass
    return sidecar.name


def sync_structured_view(
    payload: dict[str, Any] | None,
    normalized_root: Path,
    source_id: str,
    *,
    project_root: Path | None = None,
    operation_control: OperationControl | None = None,
) -> dict[str, str] | None:
    """Put a record's structured-view sidecar into the state ``payload`` describes.

    Both directions live in one function because the contract makes them one decision.
    A sidecar no record declares is a violation, so bytes may never be written without
    the binding this returns for the frontmatter; and a regenerated record that stops
    declaring a view must take its now-stale sidecar with it, or leave behind a file
    every consumer in the package is blind to (they all glob `*.md`).

    Written with the same dot-prefixed temporary plus `Path.replace` as the record, so a
    reader never observes half a sidecar: the digest a record binds either matches the
    file or the file is not there.

    Returns the `{path, content_hash}` block to stamp, or ``None`` when the record binds
    no structured view. Native tabular emission is the second caller.
    """
    sidecar = expected_structured_path(normalized_root, source_id)
    checkpoint(operation_control, "before_sidecar_publication")
    if payload is None:
        sidecar.unlink(missing_ok=True)
        return None
    data = render_structured_view(payload)
    sidecar.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = sidecar.with_name(f".{sidecar.name}.tmp")
    temporary_path.write_bytes(data)
    checkpoint(operation_control, "before_sidecar_replace")
    temporary_path.replace(sidecar)
    return {
        "path": declared_structured_path(sidecar, project_root),
        "content_hash": structured_view_content_hash(data),
    }


def write_normalized_source(
    source: NormalizedSource,
    normalized_root: Path,
    manifest_path: str,
    date_text: str,
    manifest_records: list[dict[str, Any]] | None = None,
    project_root: Path | None = None,
    force: bool = False,
    normalized_at: str | None = None,
    operation_control: OperationControl | None = None,
) -> tuple[Path, str]:
    output_path = normalized_output_path(source, normalized_root)
    existed = output_path.exists()
    if existed and not force:
        return output_path, "skipped_existing"
    # Sidecar first, record second. `frontmatter_for` has to stamp a digest of bytes,
    # which means those bytes exist before the record that binds them does; and it makes
    # the worst outcome of an interrupted write an undeclared sidecar — inert, detected
    # by the contract, collected on the adapter failure path — rather than a record
    # pointing at a file that was never written.
    structured_view = sync_structured_view(
        source.structured,
        normalized_root,
        record_id(source.record),
        project_root=project_root,
        operation_control=operation_control,
    )
    frontmatter = frontmatter_for(
        source,
        manifest_path,
        output_path,
        date_text,
        normalized_at=normalized_at,
        manifest_records=manifest_records,
        project_root=project_root,
        structured_view=structured_view,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.with_name(f".{output_path.name}.tmp")
    temporary_path.write_text(render_markdown(source, frontmatter), encoding="utf-8", newline="\n")
    checkpoint(operation_control, "before_record_replace")
    temporary_path.replace(output_path)
    return output_path, "updated" if existed else "created"


def render_normalized_artifacts(source: NormalizedSource, normalized_root: Path, manifest_path: str,
    date_text: str, *, manifest_records=None, project_root=None, normalized_at=None) -> list[tuple[Path, bytes | None]]:
    """Render sidecar/record once, preserving the captured prior creation date."""
    output = normalized_output_path(source, normalized_root)
    sidecar = structured_view_path_for_record(output)
    structured = render_structured_view(source.structured) if source.structured is not None else None
    descriptor = {"path": declared_structured_path(sidecar, project_root),
                  "content_hash": structured_view_content_hash(structured)} if structured is not None else None
    created = existing_created_date(output)
    frontmatter = frontmatter_for(source, manifest_path, output, date_text, manifest_records=manifest_records,
        project_root=project_root, normalized_at=normalized_at, structured_view=descriptor,
        created_date=created, read_created_date=False)
    return [(sidecar, structured), (output, render_markdown(source, frontmatter).encode("utf-8"))]


def method_count_key(method: str) -> str:
    if method == "link":
        return "links"
    if method == "table":
        return "tables"
    return method


def empty_summary(
    selected_count: int,
    skipped_unsupported: int,
    selector: str,
) -> dict[str, int | str]:
    return {
        "selector": selector,
        "selected": selected_count,
        "planned": 0,
        "created": 0,
        "updated": 0,
        "dry_run": 0,
        "would_create": 0,
        "would_update": 0,
        "skipped_existing": 0,
        "skipped_unsupported": skipped_unsupported,
        "stale": 0,
        "partial": 0,
        "failed": 0,
        "latex": 0,
        "pdf": 0,
        "links": 0,
        "html": 0,
        "tables": 0,
        "codebase": 0,
        "adapter": 0,
        "execution": 0,
    }


LOG_HEADER = "# Research Wiki Activity Log\n\n"


def append_log_entry(log_path: Path, entry: str) -> None:
    """Append a rendered log entry atomically under the workspace log lock.

    Concurrent inventory/normalize/lint runs can append to log.md at the same
    time; the shared lock plus append-only writes keep entries from
    interleaving or clobbering each other.
    """
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with workspace_lock(log_path.parent / ".locks" / "log.lock", purpose="activity log append"):
        handle = log_path.open("a+", encoding="utf-8")
        try:
            handle.seek(0)
            content = handle.read()
            if not content:
                prefix = LOG_HEADER
            elif content.endswith("\n\n"):
                prefix = ""
            elif content.endswith("\n"):
                prefix = "\n"
            else:
                prefix = "\n\n"
            handle.seek(0, 2)
            handle.write(prefix + entry + "\n")
        finally:
            handle.close()


def append_normalization_log(project_root: Path, data: dict[str, Any]) -> None:
    append_log_entry(project_root / "log.md", render_normalization_log_entry(data))


def render_normalization_log_entry(data: dict[str, Any]) -> str:
    date_text = str(data["timestamp"]).split("T", 1)[0]
    summary = data["summary"]
    return (
        f"## [{date_text}] normalize | Source normalization run\n\n"
        f"- Manifest: `{data['manifest']}`\n"
        f"- Selector: `{summary['selector']}`\n"
        f"- Selected: {summary['selected']}\n"
        f"- Planned: {summary['planned']}\n"
        "- Results: "
        f"created={summary['created']} "
        f"updated={summary['updated']} "
        f"dry_run={summary['dry_run']} "
        f"skipped_existing={summary['skipped_existing']} "
        f"stale={summary['stale']} "
        f"failed={summary['failed']}\n"
        "- Methods: "
        f"latex={summary['latex']} "
        f"pdf={summary['pdf']} "
        f"links={summary['links']} "
        f"html={summary['html']} "
        f"tables={summary['tables']} "
        f"codebase={summary['codebase']} "
        f"execution={summary.get('execution', 0)} "
        f"adapter={summary['adapter']}\n"
    )


def print_summary(summary: dict[str, int | str]) -> None:
    print(
        "summary "
        f"selector={summary['selector']} "
        f"selected={summary['selected']} "
        f"planned={summary['planned']} "
        f"created={summary['created']} "
        f"updated={summary['updated']} "
        f"dry_run={summary['dry_run']} "
        f"would_create={summary['would_create']} "
        f"would_update={summary['would_update']} "
        f"skipped_existing={summary['skipped_existing']} "
        f"skipped_unsupported={summary['skipped_unsupported']} "
        f"stale={summary['stale']} "
        f"latex={summary['latex']} "
        f"pdf={summary['pdf']} "
        f"links={summary['links']} "
        f"html={summary['html']} "
        f"tables={summary['tables']} "
        f"codebase={summary['codebase']} "
        f"execution={summary.get('execution', 0)} "
        f"adapter={summary['adapter']} "
        f"partial={summary['partial']} "
        f"failed={summary['failed']}",
        file=sys.stderr,
    )


def normalization_report_summary(summary: dict[str, int | str]) -> dict[str, Any]:
    method_keys = ("latex", "pdf", "links", "html", "tables", "codebase", "adapter", "execution")
    if "market" in summary:
        method_keys += ("market",)
    if "host_text" in summary:
        method_keys += ("host_text",)
    if "docx" in summary:
        method_keys += ("docx",)
    skipped_existing = int(summary["skipped_existing"])
    skipped_unsupported = int(summary["skipped_unsupported"])
    return {
        "selected": int(summary["selected"]),
        "planned": int(summary["planned"]),
        "created": int(summary["created"]),
        "updated": int(summary["updated"]),
        "skipped": skipped_existing + skipped_unsupported,
        "skipped_existing": skipped_existing,
        "skipped_unsupported": skipped_unsupported,
        "stale": int(summary["stale"]),
        "partial": int(summary["partial"]),
        "failed": int(summary["failed"]),
        "dry_run": int(summary["dry_run"]),
        "would_create": int(summary["would_create"]),
        "would_update": int(summary["would_update"]),
        "methods": {key: int(summary[key]) for key in method_keys},
    }


def build_normalization_report(
    *,
    timestamp: str,
    manifest_path: str,
    normalized_dir: str,
    dry_run: bool,
    force: bool,
    selector: str,
    summary: dict[str, int | str],
    warnings: list[str],
    actions: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "schema_version": NORMALIZATION_REPORT_SCHEMA_VERSION,
        "document_type": NORMALIZATION_REPORT_DOCUMENT_TYPE,
        "timestamp": timestamp,
        "manifest": manifest_path,
        "normalized_dir": normalized_dir,
        "dry_run": dry_run,
        "force": force,
        "selector": selector,
        "summary": normalization_report_summary(summary),
        "warnings": unique_values(warnings),
        "actions": actions,
    }


def relative_output_path(project_root: Path, output_path: Path) -> str:
    return output_path.relative_to(project_root).as_posix()


def verify_adapter_output(
    project_root: Path,
    output_path: Path,
    records: list[dict[str, Any]],
    normalized_root: Path,
    *,
    config: dict[str, Any] | None = None,
) -> None:
    """Hold this script's own adapter rendering to the published record contract.

    Lint checks foreign records because it cannot trust their writer. Here the writer is
    this script, so a violation is a bug in the rendering above rather than in the
    adapter's content — and shipping it would put a non-conforming record into the
    workspace under the package's own name. The written files are removed so a failed
    action never leaves evidence behind.

    The sidecar goes with the record, and has to: nothing else would ever collect it.
    Every consumer in this package enumerates normalized evidence by globbing `*.md`,
    and `workspace_gc.py` sweeps `runs/`, so a structured view whose record was just
    removed would sit in `sources/normalized/` unread and uncollected — and the contract
    would rightly report it as a sidecar no record declares, on every run, until someone
    deleted it by hand.
    """
    violations = validate_normalized_record(
        output_path,
        manifest_by_id=records_by_source_id(records),
        normalized_root=normalized_root,
        project_root=project_root,
        config=config,
    )
    if not violations:
        return
    output_path.unlink(missing_ok=True)
    structured_view_path_for_record(output_path).unlink(missing_ok=True)
    first = violations[0]
    field = f" (field: {first.field})" if first.field else ""
    raise AdapterError(
        f"{relative_output_path(project_root, output_path)}: adapter output did not satisfy the record "
        f"contract — {first.code}{field}: {first.message}"
    )


def _normalization_diagnostic(render: Callable[[str, Any], None] | None, text: str) -> None:
    if render is not None:
        render("diagnostic", text)


def _bounded_bytes_available() -> bool:
    return _bounded_context_active()


def _normalization_operation(
    args: argparse.Namespace,
    *,
    render: Callable[[str, Any], None] | None = None,
    max_sources: int | None = None,
    allow_external: bool = True,
    max_manifest_bytes: int | None = None,
    max_manifest_records: int | None = None,
    plan_only: bool = False,
    observed_utc: str | None = None,
    operation_control: OperationControl | None = None,
    max_entries: int = 10_000,
    max_input_bytes: int = 16_777_216,
) -> dict[str, Any]:
    checkpoint(operation_control, "before_input_capture")
    json_output = args.format == "json"
    project_root = Path(args.project_root).resolve()
    config = load_config(project_root)

    require_host_intake(config)
    manifest_path_text, normalized_dir_text = source_paths(config)
    manifest_path = project_root / manifest_path_text
    normalized_root = project_root / normalized_dir_text
    if max_sources is not None:
        checked = [manifest_path, normalized_root]
        if args.append_log and not args.dry_run:
            checked.extend((project_root / "log.md", project_root / ".locks" / "log.lock"))
        if any(not path.resolve().is_relative_to(project_root) for path in checked):
            raise ScriptRefusal("SOURCE_SCOPE_INVALID", "Normalization paths leave the selected workspace.",
                                exit_code=2, recoverable=False, details={"field": "workspace_paths"})
    if max_manifest_bytes is not None and manifest_path.exists() and manifest_path.stat().st_size > max_manifest_bytes:
        _input_refusal("manifest_bytes")
    records = load_manifest(manifest_path)
    if max_manifest_records is not None and len(records) > max_manifest_records:
        _input_refusal("manifest_records")
    date_text = observed_utc.split("T", 1)[0] if observed_utc else today_utc()
    run_timestamp = observed_utc or timestamp_utc()
    normalized_at = run_timestamp
    configured_adapters = normalization_config(config)["adapters"]
    eligible = eligible_records(project_root, records, configured_adapters)
    selected_pdf_extractor_name = pdf_extractor_name(config, args.pdf_extractor)
    selected, skipped_unsupported, selector = select_eligible_records(
        args,
        records,
        eligible,
        normalized_root,
        pdf_extractor=selected_pdf_extractor_name,
        adapters=configured_adapters,
    )
    # Selection is capped before extraction and artifact writes. Manifest loading
    # and freshness inspection remain separate work, not bounded by this cap.
    if max_sources is not None and len(selected) > max_sources:
        raise ScriptRefusal("SOURCE_NORMALIZATION_LIMIT", "Normalization exceeds the selected source cap.",
                            exit_code=2, recoverable=False, details={"limit": max_sources},
                            remediation="Select fewer source IDs or explicitly increase the finite source cap.")
    if max_sources is not None:
        for item in selected:
            checkpoint(operation_control, "before_source_capture")
            if item.method in {"execution", "market"}:
                raise ScriptRefusal("SOURCE_BOUNDED_EXECUTION_UNSUPPORTED", "Nested evidence closure cannot share the caller's snapshot budget.",
                                    exit_code=2, recoverable=False, details={"field": "nested_closure"})
            if item.method == "codebase":
                try:
                    profiled = _qualified_packet.profile_for(config, item.record) is not None
                except _qualified_packet.IntakeInvalid:
                    profiled = True
                if profiled:
                    raise ScriptRefusal("SOURCE_BOUNDED_EXECUTION_UNSUPPORTED", "Qualified packet reads cannot share the caller's pinned snapshot.",
                                        exit_code=2, recoverable=False, details={"field": "qualified_snapshot"})
        for item in selected:
            paths = record_raw_paths(item.record)
            if item.record.get("kind") == "host_capture":
                if len(paths) != 1:
                    raise ScriptRefusal("SOURCE_SCOPE_INVALID", "A host capture must declare one direct original.",
                                        exit_code=2, recoverable=False)
                paths.append(paths[0] + ".provenance.yml")
            paths.extend(value for name in ("raw_pdf", "latex_root")
                         if isinstance(value := item.record.get(name), str))
            paths.append(normalized_output_path_for_record(item.record, normalized_root))
            if item.method == "codebase":
                paths.append(codebase_output_dir(config))
            if any(not (project_root / path).resolve().is_relative_to(project_root) for path in paths):
                raise ScriptRefusal("SOURCE_SCOPE_INVALID", "A selected source leaves the workspace scope.",
                                    exit_code=2, recoverable=False, details={"field": "selected_source_paths"})
            for path in paths:
                checkpoint(operation_control, "before_path_capture")
                resolved = project_root / path
                if resolved.is_dir():
                    if normalized_root.resolve().is_relative_to(resolved.resolve()):
                        raise ScriptRefusal("SOURCE_SCOPE_INVALID", "Normalization outputs overlap a selected input tree.",
                                            exit_code=2, recoverable=False)
                    _capture_tree(resolved)
                elif resolved.is_file():
                    # Pin and bound every selected direct input before any extraction.
                    _bounded_bytes(resolved)
                else:
                    plan_absent_input(resolved)
    summary = empty_summary(len(selected), skipped_unsupported, selector)
    actions: list[dict[str, Any]] = []
    report_warnings: list[str] = []
    planned_effects: list[dict[str, Any]] = []

    # Per-source observability for unsupported records: without this, a source the
    # normalizer cannot process (for example, a bare Markdown file) is dropped
    # silently and the manifest looks healthy while the evidence never reaches
    # retrieval. Name each skipped source and its kind so callers can re-deliver it
    # in a supported format.
    eligible_ids = set(eligible_by_source_id(eligible))
    for record in records:
        source_id = record_id(record)
        if source_id in eligible_ids:
            continue
        kind = record.get("kind") or "unknown"
        report_warnings.append(
            f"{source_id}: kind '{kind}' is not a supported normalization input; "
            "skipped (no content extracted)"
        )
        if not json_output:
            _normalization_diagnostic(render, f"skipped unsupported source_id={source_id} kind={kind}")

    actionable: list[tuple[EligibleRecord, Path, bool, bool]] = []
    for item in selected:
        checkpoint(operation_control, "before_record_selection")
        method_key = method_count_key(item.method)
        summary[method_key] = int(summary.get(method_key, 0)) + 1
        output_path = normalized_output_path_for_record(item.record, normalized_root)
        existed = output_path.exists()
        desired_pdf_extractor = selected_pdf_extractor_name if item.method == "pdf" else None
        stale = existed and is_stale(
            item.record,
            output_path,
            pdf_extractor=desired_pdf_extractor,
            adapter=staleness_adapter(item, configured_adapters),
            effective_method=item.method,
        )
        if existed and not args.force and not stale:
            if plan_only:
                planned_effects.extend(plan_preserved_effect(project_root, path) for path in (
                    output_path, structured_view_path_for_record(output_path)))
            summary["skipped_existing"] += 1
            output_text = relative_output_path(project_root, output_path)
            actions.append(
                {
                    "source_id": record_id(item.record),
                    "method": item.method,
                    "action": "skipped_existing",
                    "output": output_text,
                    "status": "skipped_existing",
                    "stale": False,
                    "warnings": [],
                }
            )
            if not json_output:
                _normalization_diagnostic(render,
                    "skipped existing "
                    f"{output_text} "
                    f"source_id={record_id(item.record)} method={item.method}",
                )
            continue
        if stale:
            summary["stale"] += 1
        actionable.append((item, output_path, existed, stale))
        summary["planned"] += 1

    if args.dry_run:
        for item, output_path, existed, stale in actionable:
            action = "would_update" if existed else "would_create"
            text_action = action.replace("_", " ")
            reason = " (stale: source or extraction profile changed)" if stale else ""
            summary["dry_run"] += 1
            if existed:
                summary["would_update"] += 1
            else:
                summary["would_create"] += 1
            output_text = relative_output_path(project_root, output_path)
            actions.append(
                {
                    "source_id": record_id(item.record),
                    "method": item.method,
                    "action": action,
                    "output": output_text,
                    "status": "planned",
                    "stale": stale,
                    "warnings": [],
                }
            )
            if not json_output:
                _normalization_diagnostic(render,
                    f"{text_action}{reason} {output_text} "
                    f"source_id={record_id(item.record)} method={item.method}",
                )
        if args.append_log:
            warning = "--append-log skipped during --dry-run"
            if json_output:
                report_warnings.append(warning)
            else:
                _normalization_diagnostic(render, f"warning: {warning}")
        report = build_normalization_report(timestamp=run_timestamp, manifest_path=manifest_path_text,
            normalized_dir=normalized_dir_text, dry_run=True, force=args.force, selector=selector,
            summary=summary, warnings=report_warnings, actions=actions)
        if max_sources is not None:
            _recheck_inputs()
        checkpoint(operation_control, "before_report_return")
        if render is not None:
            render("report", (report, summary))
        return report

    external_needed = any(
        item.method == ADAPTER_METHOD or (item.method == "pdf" and selected_pdf_extractor_name == "poppler")
        for item, _, _, _ in actionable
    )
    if external_needed and (max_sources is not None or not allow_external):
        raise ScriptRefusal("SOURCE_BOUNDED_EXECUTION_UNSUPPORTED", "Configured external execution cannot enforce these input/output bounds.",
                            exit_code=2, recoverable=False,
                            remediation="Use a supported native path or a separately qualified bounded host executor.")

    resolved_pdf_extractor = (
        resolve_pdf_extractor(selected_pdf_extractor_name)
        if any(item.method == "pdf" for item, _, _, _ in actionable)
        else None
    )

    for item, output_path, _existed, stale in actionable:
        try:
            checkpoint(operation_control, "before_extraction")
            source = (normalize_selected_record(project_root, config, item, resolved_pdf_extractor)
                if operation_control is None else _controlled_normalize_source(
                    project_root, config, item, resolved_pdf_extractor, operation_control,
                    max_entries=max_entries, max_input_bytes=max_input_bytes))
            checkpoint(operation_control, "after_extraction")
            if max_sources is not None:
                _recheck_inputs()
            # The selection loop already decided to (re)write this record, so force the write.
            if plan_only:
                checkpoint(operation_control, "before_rendering")
                artifacts = render_normalized_artifacts(source, normalized_root, manifest_path_text, date_text,
                    normalized_at=normalized_at, manifest_records=records, project_root=project_root)
                prepared_effects = [plan_file_effect(project_root, path, data) for path, data in artifacts]
                planned_effects.extend(prepared_effects)
                write_action = "updated" if _existed else "created"
            else:
                checkpoint(operation_control, "before_publication")
                output_path, write_action = write_normalized_source(
                source,
                normalized_root,
                manifest_path_text,
                date_text,
                normalized_at=normalized_at,
                manifest_records=records,
                project_root=project_root,
                force=True,
                operation_control=operation_control,
            )
            if item.method == ADAPTER_METHOD and not plan_only:
                verify_adapter_output(project_root, output_path, records, normalized_root, config=config)
            if max_sources is not None and not plan_only:
                _release_owned_output(output_path)
                _release_owned_output(structured_view_path_for_record(output_path))
        except Exception as exc:
            if isinstance(exc, ScriptRefusal) and exc.error_code.startswith("OPERATION_"):
                raise
            if isinstance(exc, _qualified_packet.PacketValidatorUnavailable):
                # An unavailable validator is the environment's state: refuse, and record nothing about the packet.
                raise _qualified_packet.validator_refusal(exc) from exc
            if plan_only:
                planned_effects.extend(plan_preserved_effect(project_root, path) for path in (
                    output_path, structured_view_path_for_record(output_path)))
            summary["failed"] += 1
            output_text = relative_output_path(project_root, output_path)
            actions.append(
                {
                    "source_id": record_id(item.record),
                    "method": item.method,
                    "action": "failed",
                    "output": output_text,
                    "status": "failed",
                    "stale": stale,
                    "warnings": [],
                    "error": str(exc),
                    "pdf_extractor": {
                        "name": resolved_pdf_extractor.name,
                        "version": resolved_pdf_extractor.version,
                    }
                    if item.method == "pdf" and resolved_pdf_extractor is not None
                    else None,
                }
            )
            if not json_output:
                _normalization_diagnostic(render,
                    "failed "
                    f"{output_text} "
                    f"source_id={record_id(item.record)} method={item.method} error={exc}",
                )
            continue

        summary[write_action] += 1
        status = status_for(source)
        if status == "partial":
            summary["partial"] += 1
        elif status == "failed":
            summary["failed"] += 1
        reason = " (stale: source or extraction profile changed)" if stale else ""
        output_text = relative_output_path(project_root, output_path)
        report_warnings.extend(source.warnings)
        actions.append(
            {
                "source_id": record_id(item.record),
                "method": item.method,
                "action": write_action,
                "output": output_text,
                "status": status,
                "stale": stale,
                "warnings": source.warnings,
                "pdf_extractor": {
                    "name": source.pdf_extractor,
                    "version": source.pdf_extractor_version,
                }
                if source.pdf_extractor
                else None,
                # Which external tool produced this record, so a report reader can tell
                # without opening the record itself.
                "adapter": {
                    "name": source.adapter_name,
                    "version": source.adapter_version,
                }
                if source.adapter_name
                else None,
            }
        )
        if not json_output:
            _normalization_diagnostic(render,
                f"{write_action}{reason} {output_text} "
                f"source_id={record_id(item.record)} method={item.method} status={status}",
            )
            for warning in source.warnings:
                _normalization_diagnostic(render, f"warning: {warning}")

    if args.append_log and not plan_only:
        checkpoint(operation_control, "before_activity_publication")
        append_normalization_log(
            project_root,
            {
                "timestamp": run_timestamp,
                "manifest": manifest_path_text,
                "summary": summary,
            },
        )

    report = build_normalization_report(timestamp=run_timestamp, manifest_path=manifest_path_text,
        normalized_dir=normalized_dir_text, dry_run=False, force=args.force, selector=selector,
        summary=summary, warnings=report_warnings, actions=actions)
    if plan_only:
        if args.append_log:
            planned_effects.append(plan_activity_effect(project_root, render_normalization_log_entry({
                "timestamp": run_timestamp, "manifest": manifest_path_text, "summary": summary})))
        _recheck_inputs()
        checkpoint(operation_control, "before_plan_return")
        return {"report": report, "effects": planned_effects, "inputs": plan_input_state(),
                "selected_records": [item.record for item in selected],
                "strict_refusals": [], "clock_utc": run_timestamp}
    if render is not None:
        render("report", (report, summary))
    checkpoint(operation_control, "before_report_return")
    return report


def _controlled_normalize_source(project_root, config, item, extractor, control, *, max_entries, max_input_bytes):
    """Extract in a bounded process with no publication capability in its route."""
    with tempfile.TemporaryDirectory(prefix="evidence-normalize-") as temporary:
        request_path = Path(temporary) / "request.json"
        result_path = Path(temporary) / "result.json"
        request = {"project_root": str(project_root), "config": config, "item": asdict(item),
                   "pdf_extractor": asdict(extractor) if extractor is not None else None,
                   "max_entries": max_entries, "max_input_bytes": max_input_bytes}
        raw = json.dumps(request, ensure_ascii=False, allow_nan=False).encode("utf-8")
        if len(raw) > 67_108_864:
            raise ScriptRefusal("SOURCE_NORMALIZATION_LIMIT", "Extraction request exceeds its byte cap.",
                                exit_code=2, recoverable=False)
        request_path.write_bytes(raw)
        result = control.run([sys.executable, str(_SCRIPT_DIR / "_normalization_worker.py"),
                              str(request_path), str(result_path)])
        if result != 0 or not result_path.is_file() or result_path.stat().st_size > 67_108_864:
            raise ScriptRefusal("SOURCE_EXTRACTION_FAILED", "The bounded native extractor did not produce a valid result.",
                                exit_code=2, recoverable=False)
        value = json.loads(result_path.read_text(encoding="utf-8"))
        item.record.clear()
        item.record.update(value["record"])
        value["record"] = item.record
        value["media"] = [MediaReference(**media) for media in value["media"]]
        value["outline"] = [tuple(entry) for entry in value["outline"]]
        return NormalizedSource(**value)


def run_normalization_report(
    project_root: str | Path,
    *,
    source_ids: Sequence[str] | None = None,
    all_sources: bool = False,
    dry_run: bool = False,
    force: bool = False,
    append_log: bool = False,
    pdf_extractor: str | None = None,
    max_sources: int = 128,
    allow_external: bool = False,
    max_manifest_bytes: int = 1_048_576,
    max_manifest_records: int = 1000,
    max_entries: int = 10_000,
    max_input_bytes: int = 16_777_216,
    operation_control: OperationControl | None = None,
) -> dict[str, Any]:
    """Return the canonical report, retaining failed-source verdicts as data.

    None selects pending sources; all_sources explicitly selects all eligible
    records. A supplied ID list is nonempty, finite and mutually exclusive with
    all_sources. The cap bounds selected sources before extraction/writes, not
    manifest scan work. Dry runs execute no extractors or configured tools.
    Config/manifest and selected inputs have finite byte/traversal bounds.
    Configured adapters/Poppler currently refuse bounded API execution even
    with opt-in: timeout and post-capture checks cannot enforce output bounds.
    An optional host control bounds native extraction in a child process and
    checks cancellation before publication. Earlier committed artifacts remain
    observable when a later checkpoint stops the operation.
    """
    invalid = (not isinstance(project_root, (str, Path))
        or any(type(value) is not bool for value in (all_sources, dry_run, force, append_log, allow_external))
        or type(max_sources) is not int or not 1 <= max_sources <= 1000
        or type(max_manifest_bytes) is not int or not 1 <= max_manifest_bytes <= 16_777_216
        or type(max_manifest_records) is not int or not 1 <= max_manifest_records <= 10_000
        or type(max_entries) is not int or not 1 <= max_entries <= 100_000
        or type(max_input_bytes) is not int or not 1 <= max_input_bytes <= 67_108_864
        or (pdf_extractor is not None and (type(pdf_extractor) is not str or pdf_extractor not in PDF_EXTRACTORS)))
    if source_ids is not None:
        invalid = invalid or (type(source_ids) not in (list, tuple) or not 1 <= len(source_ids) <= max_sources
            or all_sources or any(type(value) is not str or not value.strip() or len(value) > 4096 for value in source_ids))
    if invalid:
        raise ScriptRefusal("SOURCE_NORMALIZATION_REQUEST_INVALID", "Normalization arguments are invalid or unbounded.",
                            exit_code=2, recoverable=False)
    args = argparse.Namespace(project_root=project_root, source_id=list(source_ids or ()), all=all_sources,
        dry_run=dry_run, force=force, append_log=append_log, pdf_extractor=pdf_extractor, format="json")
    try:
        checkpoint(operation_control, "before_input_capture")
        with _bounded_inputs(Path(project_root), max_entries=max_entries, max_input_bytes=max_input_bytes):
            return _normalization_operation(args, max_sources=max_sources, allow_external=allow_external,
                max_manifest_bytes=max_manifest_bytes, max_manifest_records=max_manifest_records,
                operation_control=operation_control, max_entries=max_entries, max_input_bytes=max_input_bytes)
    except LockUnavailableError as exc:
        raise ScriptRefusal(exc.error_code, str(exc), exit_code=2, details=exc.details) from exc
    except NormalizationConfigError as exc:
        raise ScriptRefusal(exc.error_code, exc.message, exit_code=2, remediation=exc.remediation,
                            text_line=exc.message) from exc
    except SystemExit as exc:
        if callable(getattr(exc, "to_envelope", None)):
            raise
        raise ScriptRefusal.from_system_exit(exc, exit_code=2) from exc


def prepare_normalization_effects(project_root: str | Path, arguments: dict[str, Any], *, observed_utc: str,
                                  operation_control: OperationControl | None = None) -> dict[str, Any]:
    """Extract/render the bounded canonical native plan without publication."""
    fields = {"source_ids", "all_sources", "dry_run", "force", "append_log", "pdf_extractor", "max_sources",
              "allow_external", "max_manifest_bytes", "max_manifest_records", "max_entries", "max_input_bytes"}
    validate_plan_clock(observed_utc)
    if type(arguments) is not dict or set(arguments) != fields:
        raise ScriptRefusal("SOURCE_NORMALIZATION_REQUEST_INVALID", "Normalization arguments are invalid.", exit_code=2, recoverable=False)
    invalid = (any(type(arguments[key]) is not bool for key in ("all_sources", "dry_run", "force", "append_log", "allow_external"))
        or arguments["allow_external"] is not False
        or any(type(arguments[key]) is not int or not 1 <= arguments[key] <= limit for key, limit in (
            ("max_sources", 1000), ("max_manifest_bytes", 16_777_216), ("max_manifest_records", 10_000),
            ("max_entries", 100_000), ("max_input_bytes", 67_108_864)))
        or arguments["pdf_extractor"] not in (None, "pypdf", "poppler"))
    identifiers = arguments["source_ids"]
    if identifiers is not None:
        invalid = invalid or (type(identifiers) is not list or not 1 <= len(identifiers) <= arguments["max_sources"]
            or arguments["all_sources"] or any(type(value) is not str or not value.strip() or len(value) > 4096 for value in identifiers))
    if invalid:
        raise ScriptRefusal("SOURCE_NORMALIZATION_REQUEST_INVALID", "Normalization arguments are invalid or unbounded.", exit_code=2, recoverable=False)
    args = argparse.Namespace(project_root=project_root, source_id=identifiers or [], all=arguments["all_sources"],
        dry_run=arguments["dry_run"], force=arguments["force"], append_log=arguments["append_log"],
        pdf_extractor=arguments["pdf_extractor"], format="json")
    checkpoint(operation_control, "before_input_capture")
    with _bounded_inputs(Path(project_root), max_entries=arguments["max_entries"], max_input_bytes=arguments["max_input_bytes"]):
        try:
            value = _normalization_operation(args, max_sources=arguments["max_sources"], allow_external=False,
                max_manifest_bytes=arguments["max_manifest_bytes"], max_manifest_records=arguments["max_manifest_records"],
                plan_only=True, observed_utc=observed_utc, operation_control=operation_control,
                max_entries=arguments["max_entries"], max_input_bytes=arguments["max_input_bytes"])
            if arguments["dry_run"]:
                return {"report": value, "effects": [], "inputs": plan_input_state(), "selected_records": [],
                        "strict_refusals": [], "clock_utc": observed_utc}
            return value
        except LockUnavailableError as error:
            raise ScriptRefusal(error.error_code, str(error), exit_code=2, details=error.details) from error
        except NormalizationConfigError as error:
            raise ScriptRefusal(error.error_code, error.message, exit_code=2, remediation=error.remediation,
                                text_line=error.message) from error
        except SystemExit as error:
            if callable(getattr(error, "to_envelope", None)):
                raise
            raise ScriptRefusal.from_system_exit(error, exit_code=2) from error


def _render_normalization(event: str, value: Any, *, json_output: bool) -> None:
    if event == "diagnostic":
        print(value, file=sys.stderr)
    else:
        report, summary = value
        if json_output:
            print(json.dumps(report, indent=2, sort_keys=False))
        else:
            print_summary(summary)


def run_normalization(args: argparse.Namespace) -> int:
    """Compatibility command adapter using the same canonical effect engine."""
    report = _normalization_operation(args,
        render=lambda event, value: _render_normalization(event, value, json_output=args.format == "json"))
    return 1 if report["summary"]["failed"] else 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    json_mode = args.format == "json"
    try:
        return run_normalization(args)
    except ScriptRefusal as exc:
        return emit_refusal(exc, json_mode=json_mode)
    except LockUnavailableError as exc:
        emit_error(str(exc), json_mode=json_mode, error_code=exc.error_code, details=exc.details)
        return 2
    except NormalizationConfigError as exc:
        # A misconfigured adapter section is a fatal setup error, not a per-source
        # failure: it is read before any record is selected. Report it through the
        # shared envelope so a host gets the code and remediation instead of a
        # traceback.
        emit_error(
            exc.message,
            json_mode=json_mode,
            error_code=exc.error_code,
            remediation=exc.remediation,
        )
        return 2
    except SystemExit as exc:
        return handle_system_exit(exc, json_mode=json_mode, default_exit_code=2)


if __name__ == "__main__":
    raise SystemExit(main())
