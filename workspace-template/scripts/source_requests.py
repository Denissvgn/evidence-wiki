#!/usr/bin/env python3
"""Manage the structured source-request artifact for fetch agents.

When research stalls on missing evidence, scout output and blocked questions
become structured requests in ``sources/source-requests.jsonl`` (configurable
via ``sources.source_requests_path``). Fetch agents consume open requests,
deliver files into ``raw/`` per ``docs/source-delivery.md``, and mark requests
fulfilled with the manifest record that satisfied them. This closes the
acquisition loop without the workspace doing any fetching itself.

Each JSONL line is one request record (schema version 1.0)::

    {
      "schema_version": "1.0",
      "request_id": "req-1a2b3c4d5e",
      "kind": "paper",                    # built-in, or pack:<pack-name>/<kind-id>
      "query_or_identifier": "arXiv:2601.00001",
      "rationale": "Blocks the benchmark question.",
      "priority": "high",                 # high|medium|low
      "question_slugs": ["which-benchmarks"],
      "status": "open",                   # open|fulfilled
      "created_at": "2026-06-10T12:00:00Z",
      "updated_at": "2026-06-10T12:00:00Z",
      "source_id": null,                   # manifest id set once fulfilment commits
      "scope": {"facet_id": "benchmarks"}  # optional; omitted when unscoped
    }

``scope`` is an open string→string mapping stating machine-readably what would
satisfy the request. It is stored and matched, never interpreted: ``facet_id``
is the convention coverage-manifest tooling uses, not a schema this script
knows. The field is absent — not empty — on requests recorded without
``--scope``, so unscoped records stay byte-identical to what earlier versions
wrote.

Subcommands:

- ``add``: append one validated request. ``--kind`` accepts a built-in kind or
  one declared by the active domain pack. Referenced ``--question-slug`` values
  must exist as question pages. Re-adding the same kind, query, and scope while
  an open request exists is an idempotent no-op for existing question links.
  Additional validated question links merge under the request lock outside active
  managed sessions; issued managed scopes are never rebound.
- ``list``: read-only listing with optional repeatable ``--status``, ``--kind``,
  and ``--scope`` filters.
- ``fulfill``: link a delivered manifest ``--source-id`` to a request. Outside a
  delegated acquisition order that link is written here — ``status: fulfilled``
  and the request's ``source_id`` — while inside one it is claimed instead, as
  described below. Fulfilling an already-fulfilled request with the same source
  id is a no-op; with a different source id it is an error, and inside an order a
  claim already filed for the request settles both cases exactly as a stored
  fulfilment would, because until acceptance the claim is the only record of this
  action's bookkeeping. A request and a delivery that both declare scope must
  agree about every key they share; ``--match-scope`` adds caller-asserted keys
  and ``--require-scope`` upgrades a key the delivery never states from tolerated
  to refused.

Inside a pending **delegated acquisition** work order — one declaring
``phase: acquisition`` and ``acquisition_mode: delegated``, the kind an external
acquirer executes — ``fulfill`` writes nothing to this file. It files a claim at
``runs/order-claims/<orchestration_id>/<action_id>.json``, and the orchestration
controller commits that claim during the verification pass in which it accepts the
acquisition submission; a refused or failed submission commits nothing. Bookkeeping
the controller has not checked yet is not durable state: a fulfilment written while
the order was still pending would stand even after the submission carrying it was
thrown away. Until acceptance the record therefore still reads ``status: "open"``
with ``source_id: null``, so a mid-order ``list --status open`` keeps returning a
claimed request as open. Every ``fulfill`` report carries a ``contingent`` boolean
saying which of the two paths ran; text output appends
``(claimed, pending acceptance)`` when it is true, and the ``log.md`` entry says
the fulfilment was claimed and is committed when the order is accepted.
``record-attempt-failure`` is not contingent: it still records the attempt audit
durably, and only its "already fulfilled" refusal consults the claim ledger.

``add`` and ``fulfill`` serialize through the shared workspace lock helper while
preserving atomic append/replace writes, so concurrent readers always see complete
lines. ``fulfill`` is not the only writer of a fulfilment, though: the
orchestration controller writes one too, under the same lock, when it commits a
claim — and inside a delegated acquisition order it is the only one that does,
because ``fulfill`` has written none.

Exit codes:

- ``0``: success (including duplicate-add and same-source refulfill no-ops).
- ``2``: validation error, unknown request/source id, malformed artifact,
  unreadable workspace, or an unreadable claim ledger — which is refused rather
  than read as "nothing was claimed", since that would admit a second claim over
  one already filed. ``plan-fetch`` likewise refuses while any coverage manifest
  cannot be read or is not valid, rather than plan as if no source policy were
  declared.
"""

from __future__ import annotations

import os

# Refuse before importing any sibling module, which would write its bytecode into the workspace.
if os.name == "nt":
    raise SystemExit(
        "refused (PLATFORM_UNSUPPORTED): EvidenceWiki runs on Linux and macOS; native Windows is not supported."
    )

import argparse
import hashlib
import json
import re
import shlex
import stat
import sys
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from typing import Any
from urllib.parse import unquote, urlparse

try:
    import yaml
except ImportError as exc:  # pragma: no cover - environment guard
    raise SystemExit("PyYAML is required to read research.yml") from exc


SCHEMA_VERSION = "1.0"
DEFAULT_REQUESTS_PATH = "sources/source-requests.jsonl"
ATTEMPT_AUDIT_FILENAME = "source-request-attempts.jsonl"
ATTEMPT_EVENT_TYPE = "source_request_attempt_failed"
# A detail is operator context, not a payload. Long connector diagnostics are truncated
# rather than refused: losing the tail of a message is a smaller harm than refusing to
# record that the attempt failed at all.
MAX_ATTEMPT_DETAIL_LENGTH = 500
ATTEMPT_EVENT_REQUIRED_FIELDS = (
    "event_id",
    "request_id",
    "orchestration_id",
    "action_id",
    "failure_code",
    "recorded_at",
)
REQUEST_PRIORITIES = ("high", "medium", "low")
REQUEST_STATUSES = ("open", "fulfilled")
EXIT_OK = 0
EXIT_INVALID = 2
LOG_HEADER = "# Research Wiki Activity Log\n\n"
ARXIV_ID_RE = re.compile(r"\b\d{4}\.\d{4,5}(?:v\d+)?\b", re.IGNORECASE)
ARXIV_VERSIONED_ID_RE = re.compile(r"^\d{4}\.\d{4,5}v\d+$", re.IGNORECASE)
DOI_RE = re.compile(r"^10\.\S+/.+", re.IGNORECASE)
OPENALEX_WORK_ID_RE = re.compile(r"\b(W\d+)\b", re.IGNORECASE)
SAFE_OUTPUT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))
from _delegation_gate import (
    DelegationGateError,
    is_contingent_acquisition_order,
    live_pending_orders,
    require_sanctioned_mutation,
)
from _evidence_usage import current_view
from _normalized_contract import STRUCTURED_VIEW_SUFFIX, safe_source_id, split_record
from _orchestration_config import OrchestrationConfigError, is_delegated, orchestration_config
from _order_claims import (
    OrderClaimError,
    claims_path,
    fulfilment_claim,
    load_claims,
    record_fulfilment_claim,
)
from _owner_paths import checked_path
from _request_kinds import BUILTIN_REQUEST_KINDS, RequestKindError, validate_kind
from _request_scope import (
    RequestScopeError,
    conflict_details,
    format_scope,
    normalize_scope,
    parse_scope_pairs,
    scope_equal,
    scope_match,
)
from _script_errors import (
    ScriptRefusal,
    emit_error,
    emit_refusal,
    handle_system_exit,
    is_refusal,
    json_mode_requested,
    remediation_for,
)
from _usage_gate import normalized_relative, read_workspace_file, require_host_intake, source_decision
from _workspace_locks import LockUnavailableError, workspace_lock
from _workspace_module_loader import load_workspace_module
from _yaml_safe import _LOADER_FAILURES, _failure_text
from source_failure_taxonomy import ATTEMPT_FAILURE_CODES, is_attempt_failure_code

# The kind vocabulary moved to _request_kinds so `pack validate` and this command
# validate against one definition. Kept as a module attribute because other scripts
# and tests read source_requests.REQUEST_KINDS.
REQUEST_KINDS = BUILTIN_REQUEST_KINDS
MAX_PUBLIC_ARGUMENT_BYTES = 1_048_576
MAX_PUBLIC_ITEMS = 256


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Manage structured source requests for fetch agents.",
    )
    parser.add_argument(
        "--project-root",
        default=".",
        help="Research workspace root containing research.yml. Defaults to current directory.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    add_parser = subparsers.add_parser("add", help="Record one open source request.")
    add_parser.add_argument(
        "--kind",
        required=True,
        # Deliberately not an argparse `choices` list: the valid set depends on the
        # workspace's domain pack, and argparse answers an unknown choice with a usage
        # dump on stderr rather than the shared error envelope. Validating in the command
        # keeps the refusal machine-readable under `--format json` with a stable
        # REQUEST_KIND_INVALID / REQUEST_KIND_UNDECLARED code, matching the precedent set
        # by `record-attempt-failure --failure-code` below.
        help=(
            f"Requested evidence kind: {', '.join(BUILTIN_REQUEST_KINDS)}, or a kind the active "
            "domain pack declares as pack:<pack-name>/<kind-id>."
        ),
    )
    add_parser.add_argument(
        "--query-or-identifier",
        "--query",
        dest="query_or_identifier",
        required=True,
        help="What to fetch: arXiv ID, DOI, URL, or a search query.",
    )
    add_parser.add_argument(
        "--rationale",
        required=True,
        help="Why the evidence is needed, tied to workspace gaps.",
    )
    add_parser.add_argument(
        "--priority",
        choices=REQUEST_PRIORITIES,
        default="medium",
        help="Request priority. Defaults to medium.",
    )
    add_parser.add_argument(
        "--question-slug",
        action="append",
        dest="question_slugs",
        default=None,
        help="Slug of a question page this request unblocks. Repeatable.",
    )
    add_parser.add_argument(
        "--scope",
        action="append",
        dest="scope",
        default=None,
        help=(
            "Machine-readable key=value statement of what would satisfy this request, "
            "e.g. --scope facet_id=supplier_quote. Repeatable."
        ),
    )
    add_parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Report format. Defaults to text.",
    )

    list_parser = subparsers.add_parser("list", help="List recorded source requests.")
    list_parser.add_argument(
        "--status",
        action="append",
        choices=REQUEST_STATUSES,
        default=None,
        help="Only include requests with the given status. Repeatable.",
    )
    list_parser.add_argument(
        "--kind",
        action="append",
        dest="kind",
        default=None,
        # Config-dependent, so validated in the command rather than by argparse choices.
        help="Only include requests of the given kind, built-in or pack-declared. Repeatable.",
    )
    list_parser.add_argument(
        "--scope",
        action="append",
        dest="scope",
        default=None,
        help=(
            "Only include requests whose scope declares this exact key=value pair. "
            "Repeatable; every given pair must match."
        ),
    )
    list_parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Output format. Defaults to text.",
    )

    fulfill_parser = subparsers.add_parser("fulfill", help="Mark a request fulfilled by a delivered source.")
    fulfill_parser.add_argument("--request-id", required=True, help="Request to fulfill.")
    fulfill_parser.add_argument(
        "--source-id",
        required=True,
        help="Manifest source id of the delivered evidence.",
    )
    fulfill_parser.add_argument(
        "--match-scope",
        action="append",
        dest="match_scope",
        default=None,
        help=(
            "Assert a key=value scope pair for this fulfilment, checked against both the request's "
            "own scope and the delivered source's provenance scope. Repeatable."
        ),
    )
    fulfill_parser.add_argument(
        "--require-scope",
        action="store_true",
        help=(
            "Refuse the fulfilment unless the delivered source's provenance scope states every key "
            "the request declares and every key --match-scope asserts. Without it, a key the "
            "delivery never states is tolerated; keys both sides state must always agree."
        ),
    )
    fulfill_parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Report format. Defaults to text.",
    )

    attempt_parser = subparsers.add_parser(
        "record-attempt-failure",
        help="Record that one acquisition attempt for a request produced no evidence.",
    )
    attempt_parser.add_argument("--request-id", required=True, help="Open request the attempt was for.")
    attempt_parser.add_argument(
        "--failure-code",
        required=True,
        # Deliberately not an argparse `choices` list, unlike `add --kind`. The caller
        # here is an external acquirer driving this command programmatically, and argparse
        # answers an invalid choice with a usage dump on stderr rather than the shared
        # error envelope. Validating in the command keeps the failure machine-readable
        # under `--format json` with a stable ATTEMPT_FAILURE_CODE_INVALID code.
        help=f"Why the attempt produced nothing: {', '.join(ATTEMPT_FAILURE_CODES)}. See docs/source-delivery.md.",
    )
    attempt_parser.add_argument(
        "--orchestration-id",
        required=True,
        help="Session the attempt belongs to; attempts are counted per session.",
    )
    attempt_parser.add_argument(
        "--action-id",
        required=True,
        help="Work order the attempt was executed under.",
    )
    attempt_parser.add_argument(
        "--detail",
        default=None,
        help=f"Optional operator context, truncated to {MAX_ATTEMPT_DETAIL_LENGTH} characters.",
    )
    attempt_parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Report format. Defaults to text.",
    )

    plan_parser = subparsers.add_parser("plan-fetch", help="Plan provider commands for one source request.")
    plan_parser.add_argument("--request-id", required=True, help="Open source request to plan.")
    plan_parser.add_argument(
        "--candidate-id",
        action="append",
        default=[],
        help=(
            "Limit the plan to one selected candidate linked to the request. Repeat for an explicitly bounded "
            "managed work-order scope. When omitted, all selected request candidates are planned."
        ),
    )
    plan_parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Report format. Defaults to text.",
    )
    return parser.parse_args(argv)


def load_config(project_root: Path) -> dict[str, Any]:
    config_path = project_root / "research.yml"
    if not config_path.exists():
        raise SystemExit(f"Missing config: {config_path}")
    try:
        config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise SystemExit(f"Invalid YAML in {config_path}: {exc}") from exc
    if not isinstance(config, dict):
        raise SystemExit(f"Invalid config: {config_path}")
    return config


def validate_generated_sources_path(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SystemExit(f"research.yml {label} must be a non-empty workspace-relative path")
    normalized = value.strip().replace("\\", "/")
    parsed = urlparse(normalized)
    if "://" in normalized or parsed.scheme:
        raise SystemExit(f"research.yml {label} must be a workspace-relative path, not a URL: {value}")
    path = PurePosixPath(normalized)
    if path.is_absolute() or ".." in path.parts:
        raise SystemExit(f"research.yml {label} must be a workspace-relative path without '..': {value}")
    relative = path.as_posix()
    if relative != "sources" and not relative.startswith("sources/"):
        raise SystemExit(f"research.yml {label} must be under the generated sources/ directory: {value}")
    return relative


def requests_path(project_root: Path, config: dict[str, Any]) -> Path:
    sources_config = config.get("sources") if isinstance(config.get("sources"), dict) else {}
    value = sources_config.get("source_requests_path", DEFAULT_REQUESTS_PATH)
    return project_root / validate_generated_sources_path(value, "sources.source_requests_path")


def integrations_config(config: dict[str, Any]) -> dict[str, Any]:
    integrations = config.get("integrations")
    return integrations if isinstance(integrations, dict) else {}


def load_requests(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    if not path.is_file():
        return records
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SystemExit(f"Invalid JSONL in {path}:{line_number}: {exc}") from exc
        if not isinstance(record, dict):
            raise SystemExit(f"Invalid request record in {path}:{line_number}: expected JSON object")
        for field in ("created_at", "updated_at"):
            normalized = normalize_timestamp_utc(record.get(field))
            if normalized is not None:
                record[field] = normalized
        records.append(record)
    return records


def normalize_query(value: str) -> str:
    return " ".join(value.split()).casefold()


def timestamp_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_timestamp_utc(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError):  # in UTC a time can fall outside the years 1 to 9999
        return None


def normalize_timestamp_utc(value: Any) -> str | None:
    parsed = parse_timestamp_utc(value)
    return parsed.strftime("%Y-%m-%dT%H:%M:%SZ") if parsed is not None else None


def request_time_sort_key(record: dict[str, Any]) -> tuple[datetime, str]:
    parsed = parse_timestamp_utc(record.get("created_at")) or datetime.max.replace(tzinfo=timezone.utc)
    return parsed, str(record.get("request_id", ""))


def generate_request_id(kind: str, query: str, created_at: str, existing_count: int) -> str:
    material = f"{kind}\n{normalize_query(query)}\n{created_at}\n{existing_count}"
    return "req-" + hashlib.sha1(material.encode("utf-8"), usedforsecurity=False).hexdigest()[:10]


def questions_directory(project_root: Path, config: dict[str, Any]) -> Path:
    wiki_config = config.get("wiki") if isinstance(config.get("wiki"), dict) else {}
    wiki_root = wiki_config.get("root") if isinstance(wiki_config.get("root"), str) else "wiki"
    return project_root / wiki_root / "questions"


def validate_question_slugs(project_root: Path, config: dict[str, Any], slugs: list[str]) -> list[str]:
    questions_dir = questions_directory(project_root, config)
    cleaned: list[str] = []
    for slug in slugs:
        value = slug.strip()
        if not value:
            raise SystemExit("--question-slug must be a non-empty slug")
        if not (questions_dir / f"{value}.md").is_file():
            try:
                label = questions_dir.relative_to(project_root).as_posix()
            except ValueError:
                label = questions_dir.as_posix()
            raise SystemExit(f"Unknown question slug: {value} (no page under {label}/)")
        if value not in cleaned:
            cleaned.append(value)
    return cleaned


def manifest_path(project_root: Path, config: dict[str, Any]) -> Path:
    sources_config = config.get("sources") if isinstance(config.get("sources"), dict) else {}
    manifest_value = sources_config.get("manifest_path", "sources/manifest.jsonl")
    return project_root / validate_generated_sources_path(manifest_value, "sources.manifest_path")


def iter_manifest_records(project_root: Path, config: dict[str, Any]):
    """Yield every well-formed manifest record. Malformed lines are skipped, not fatal."""
    manifest = manifest_path(project_root, config)
    if not manifest.is_file():
        return
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict) and isinstance(record.get("id"), str):
            yield record


def manifest_source_ids(project_root: Path, config: dict[str, Any]) -> set[str]:
    return {record["id"] for record in iter_manifest_records(project_root, config)}


def manifest_record_by_id(project_root: Path, config: dict[str, Any], source_id: str) -> dict[str, Any] | None:
    """Return one full manifest record, including its merged ``provenance`` object.

    Sidecar fields reach consumers through the manifest record that
    ``source_inventory.py`` builds, so scope matching never re-reads a
    ``.provenance.yml`` from disk and never disagrees with the inventoried view.
    """
    for record in iter_manifest_records(project_root, config):
        if record["id"] == source_id:
            return record
    return None


def source_provenance_scope(project_root: Path, config: dict[str, Any], source_id: str) -> dict[str, str]:
    """Return the scope a delivered source declares, or an empty mapping when unstamped."""
    record = manifest_record_by_id(project_root, config, source_id)
    if record is None:
        return {}
    provenance = record.get("provenance")
    if not isinstance(provenance, dict):
        return {}
    return normalize_scope(provenance.get("scope"))


def render_request_line(record: dict[str, Any]) -> str:
    return json.dumps(record, sort_keys=True, separators=(",", ":"))


def source_requests_lock_path(path: Path) -> Path:
    return path.parent / ".locks" / "source-requests.lock"


def _append_request_unlocked(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(render_request_line(record) + "\n")


def append_request(path: Path, record: dict[str, Any]) -> None:
    """Append one request line under the workspace mutation lock."""
    with workspace_lock(source_requests_lock_path(path), purpose="source request mutation"):
        _append_request_unlocked(path, record)


def _write_requests_unlocked(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = "".join(render_request_line(record) + "\n" for record in records)
    # Unique temp name so concurrent writers cannot steal each other's temp file;
    # the final rename stays atomic on POSIX (same filesystem).
    tmp_path = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    tmp_path.write_text(content, encoding="utf-8", newline="\n")
    tmp_path.replace(path)


def write_requests(path: Path, records: list[dict[str, Any]]) -> None:
    with workspace_lock(source_requests_lock_path(path), purpose="source request mutation"):
        _write_requests_unlocked(path, records)


def workspace_delegates_acquisition(config: dict[str, Any]) -> bool:
    """Return whether research.yml declares an external acquirer.

    A malformed section is reported through this script's own error envelope rather than
    silently reading as "not delegated": treating a broken declaration as absent would
    quietly reopen the out-of-band path the gate exists to close.
    """
    try:
        return is_delegated(orchestration_config(config))
    except OrchestrationConfigError as exc:
        raise SystemExit(f"Invalid research.yml: {exc.message}") from exc


def contingent_order(sanctioning: dict[str, Any] | None) -> dict[str, Any] | None:
    """The sanctioning order, when it is one whose bookkeeping the controller commits.

    ``None`` means write through: an ungated workspace, no live session, or an order of a
    kind that has no acquisition submission coming to commit anything on its behalf.
    """
    if sanctioning is None:
        return None
    return sanctioning if is_contingent_acquisition_order(sanctioning.get("work_order")) else None


def claimed_fulfilment(
    project_root: Path, order: dict[str, Any], request_id: str
) -> dict[str, Any] | None:
    """This action's claim for one request, or ``None``.

    A ledger that cannot be read is never reported as "nothing was claimed": that would
    admit a second, contradicting claim over the top of one already filed.
    """
    try:
        claims = load_claims(claims_path(project_root, order["orchestration_id"], order["action_id"]))
    except OrderClaimError as exc:
        raise SystemExit(f"Unreadable order claims: {exc.message}") from exc
    return fulfilment_claim(claims, request_id)


def require_in_order_request_mutation(
    project_root: Path, config: dict[str, Any], request_id: str
) -> dict[str, Any] | None:
    """Gate the mutation and hand back the order that sanctioned it, if any.

    ``None`` means no order is in play -- an ungated workspace, or no live session -- and
    the caller writes through as it always has.
    """
    return require_sanctioned_mutation(
        project_root,
        workspace_delegates_acquisition(config),
        request_id=request_id,
        error_code="SOURCE_REQUEST_FULFILL_DELEGATED",
        subject=f"source request {request_id}",
        remediation=(
            "Fulfil or record an attempt against this request while executing the delegated acquisition "
            "work order that scopes it, or finish the active session first."
        ),
    )


def request_attempt_audit_path(project_root: Path, config: dict[str, Any]) -> Path:
    """Return the append-only attempt audit beside the request store."""
    return requests_path(project_root, config).with_name(ATTEMPT_AUDIT_FILENAME)


def generate_attempt_event_id() -> str:
    """Return a fresh attempt-event identity.

    Random rather than content-derived, unlike ``generate_request_id``. A request id
    hashes its content so that re-adding the same request is an idempotent no-op; an
    attempt has no such dedup semantics — two throttled attempts on one request in the
    same second are two events. Deriving the id from (request, timestamp, count) made it
    collide exactly then, and `event_id` is the identity the controller fingerprints, so a
    collision would hide one attempt behind another. This matches the candidate lifecycle
    audit, which is the precedent for an append-only event store here.
    """
    return f"attempt-{uuid.uuid4().hex}"


def bounded_attempt_detail(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if len(text) <= MAX_ATTEMPT_DETAIL_LENGTH:
        return text
    return text[: MAX_ATTEMPT_DETAIL_LENGTH - 1] + "…"


def load_attempt_events(path: Path) -> list[dict[str, Any]]:
    """Load every recorded attempt-failure event.

    Readers are deliberately tolerant of **unknown keys** while strict about the fields
    they rely on. The event shape is expected to grow — a structured request scope is the
    next likely addition — and a reader written today must not refuse events written by a
    later version of this package. Writers stay strict: nothing here emits an unknown key.

    A malformed line is fatal rather than skipped. This is an audit whose absence is
    evidence: silently dropping an unreadable event would let a request look
    never-attempted, which is exactly the claim the audit exists to disprove.
    """
    events: list[dict[str, Any]] = []
    if not path.exists():
        return events
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            event = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise SystemExit(f"Invalid JSONL in {path.name} line {line_number}: {exc}") from exc
        if not isinstance(event, dict):
            raise SystemExit(f"Invalid attempt event in {path.name} line {line_number}: expected a JSON object")
        missing = [field for field in ATTEMPT_EVENT_REQUIRED_FIELDS if not isinstance(event.get(field), str)]
        if missing:
            raise SystemExit(
                f"Invalid attempt event in {path.name} line {line_number}: "
                f"missing or non-string {', '.join(missing)}"
            )
        events.append(event)
    return events


def attempt_failures_by_request(
    events: list[dict[str, Any]],
    orchestration_id: str | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Group attempt failures by request id, oldest first, optionally for one session.

    The session filter is how a router counts attempts per session rather than for all
    time: a new session gets a fresh look at every request, so a host-side fix is applied
    by starting one rather than by editing this append-only audit. Callers that want the
    whole history — lint, an operator report — pass no filter.
    """
    grouped: dict[str, list[dict[str, Any]]] = {}
    for event in events:
        if orchestration_id is not None and event.get("orchestration_id") != orchestration_id:
            continue
        grouped.setdefault(str(event["request_id"]), []).append(event)
    return grouped


def append_attempt_event(path: Path, event: dict[str, Any]) -> None:
    """Append one attempt event. Called while holding the source-request lock."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, sort_keys=False) + "\n")


def append_log_entry(log_path: Path, entry: str) -> None:
    """Append a rendered log entry under the shared workspace lock."""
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


def request_summary(record: dict[str, Any]) -> str:
    question_slugs = record.get("question_slugs")
    slugs = ", ".join(question_slugs) if isinstance(question_slugs, list) and question_slugs else "none"
    summary = (
        f"[{record.get('priority', '?')}] {record.get('request_id', '?')} ({record.get('kind', '?')}, "
        f"{record.get('status', '?')}): {record.get('query_or_identifier', '?')} | questions: {slugs}"
    )
    scope = format_scope(record.get("scope"))
    return f"{summary} | scope: {scope}" if scope else summary


def find_open_duplicate(
    records: list[dict[str, Any]],
    kind: str,
    query: str,
    scope: dict[str, str] | None = None,
) -> dict[str, Any] | None:
    """Return the open request this one would duplicate, or None.

    Scope is part of the identity, not decoration: the same query template asked for
    two candidates is two requests, and collapsing them would silently drop the second
    ask. Both sides unscoped counts as equal, so unscoped callers keep today's behavior.
    """
    normalized = normalize_query(query)
    for record in records:
        if (
            record.get("status") == "open"
            and record.get("kind") == kind
            and isinstance(record.get("query_or_identifier"), str)
            and normalize_query(record["query_or_identifier"]) == normalized
            and scope_equal(record.get("scope"), scope)
        ):
            return record
    return None


def acquisition_plan_context(config: dict[str, Any]) -> dict[str, Any]:
    acquisition = integrations_config(config).get("acquisition")
    if not isinstance(acquisition, dict):
        return {"enabled": False, "providers": [], "target_root": None}
    providers = acquisition.get("providers")
    if isinstance(providers, list):
        provider_ids = [provider for provider in providers if isinstance(provider, str)]
    else:
        provider_ids = []
    return {
        "enabled": acquisition.get("enabled") is True,
        "providers": provider_ids,
        "target_root": acquisition.get("target_root") if isinstance(acquisition.get("target_root"), str) else None,
    }


def provider_allowed(acquisition: dict[str, Any], provider: str) -> bool:
    return bool(acquisition.get("enabled")) and provider in (acquisition.get("providers") or [])


def command_route(
    *,
    provider: str,
    route: str,
    confidence: str,
    reason: str,
    allowed_by_config: bool,
    command_argv: list[str],
) -> dict[str, Any]:
    return {
        "provider": provider,
        "route": route,
        "confidence": confidence,
        "reason": reason,
        "allowed_by_config": allowed_by_config,
        "command": shlex.join(command_argv),
        "command_argv": command_argv,
    }


def arxiv_id_from_query(value: str) -> tuple[str, bool] | None:
    candidate = value.strip()
    if candidate.lower().startswith("arxiv:"):
        candidate = candidate.split(":", 1)[1].strip()
    parsed = urlparse(candidate)
    if parsed.scheme in {"http", "https"} and parsed.netloc.lower().endswith("arxiv.org"):
        candidate = unquote(parsed.path.rsplit("/", 1)[-1])
        if candidate.lower().endswith(".pdf"):
            candidate = candidate[:-4]
    match = ARXIV_ID_RE.search(candidate)
    if match is None:
        return None
    arxiv_id = match.group(0).lower()
    return arxiv_id, ARXIV_VERSIONED_ID_RE.match(arxiv_id) is not None


def doi_from_query(value: str) -> str | None:
    candidate = value.strip()
    if candidate.lower().startswith("doi:"):
        candidate = candidate.split(":", 1)[1].strip()
    else:
        parsed = urlparse(candidate)
        if parsed.scheme in {"http", "https"} and parsed.netloc.lower() in {"doi.org", "dx.doi.org"}:
            candidate = unquote(parsed.path.lstrip("/"))
    return candidate if DOI_RE.match(candidate) else None


def openalex_work_id_from_value(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    match = OPENALEX_WORK_ID_RE.search(value.strip())
    return match.group(1).upper() if match else None


def paper_metadata(candidate: dict[str, Any]) -> dict[str, Any] | None:
    value = candidate.get("paper")
    return value if isinstance(value, dict) else None


def paper_provider_id(paper: dict[str, Any], provider: str) -> str | None:
    provider_ids = paper.get("provider_ids")
    if isinstance(provider_ids, dict):
        value = provider_ids.get(provider)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def paper_arxiv_match(paper: dict[str, Any]) -> tuple[str, bool] | None:
    for value in (paper.get("arxiv_id"), paper_provider_id(paper, "arxiv")):
        if isinstance(value, str) and value.strip():
            match = arxiv_id_from_query(value)
            if match is not None:
                return match
    return None


def paper_openalex_work_id(paper: dict[str, Any]) -> str | None:
    for value in (paper_provider_id(paper, "openalex"), paper.get("landing_page_url")):
        work_id = openalex_work_id_from_value(value)
        if work_id is not None:
            return work_id
    return None


def paper_doi(paper: dict[str, Any]) -> str | None:
    for value in (paper.get("doi"), paper_provider_id(paper, "doi")):
        if isinstance(value, str) and value.strip():
            doi = doi_from_query(value)
            if doi is not None:
                return doi
    return None


ACQUISITION_DISABLED_WARNING = (
    "Acquisition is disabled; do not run provider fetch commands until explicitly enabled."
)
UNSUPPORTED_KIND_WARNING = "No provider-backed plan is available for this kind; use manual delivery."
PROVIDER_NOT_ALLOWLISTED_PREFIX = (
    "Provider route is not allow-listed by integrations.acquisition.providers: "
)


def plan_warnings(acquisition: dict[str, Any], routes: list[dict[str, Any]]) -> list[str]:
    warnings: list[str] = []
    if not acquisition.get("enabled"):
        warnings.append(ACQUISITION_DISABLED_WARNING)
    disabled = sorted({route["provider"] for route in routes if not route["allowed_by_config"]})
    if acquisition.get("enabled") and disabled:
        warnings.append(PROVIDER_NOT_ALLOWLISTED_PREFIX + ", ".join(disabled))
    return warnings


# --- Selected-candidate routes -------------------------------------
# `plan-fetch` includes acquisition guidance for discovery candidates that were
# explicitly selected for the request (discover_sources.py candidates select).
# A selected candidate carries status "selected" and
# selected_for_request_id == the request id (legacy selected_request_id is still
# accepted). Planning stays read-only: it suggests
# the exact provider command (or manual-delivery target) for each candidate type
# and never fetches.
CANDIDATE_STORE_RELATIVE = ("sources", "discovery", "candidates.jsonl")
DEFAULT_COVERAGE_DIR = "sources/coverage"
# Trust tiers ordered best (rank 0) to worst; mirrors docs/source-discovery.md.
TRUST_TIERS = (
    "official_primary",
    "primary_non_official",
    "secondary_reputable",
    "secondary_unknown",
    "unsafe_or_unusable",
)
TRUST_TIER_RANK = {tier: index for index, tier in enumerate(TRUST_TIERS)}
# Current discovery records may use the finer OEH vocabulary documented in
# source-discovery.md. Map it onto the same policy ordering so plan-fetch does
# not misclassify an academic-primary record as an unknown/worst tier.
TRUST_TIER_RANK.update(
    {
        "official_secondary": 1,
        "academic_primary": 1,
        "vendor_primary": 1,
        "implementation_primary": 1,
        "aggregator": 2,
        "unknown": 3,
        "rejected": 4,
    }
)
# A selected candidate at a worse tier than this triggers a review warning. A
# request may override it with an optional `min_trust_tier` field.
DEFAULT_MIN_TRUST_TIER = "secondary_reputable"
SOURCE_POLICY_MIN_TRUST_TIER = {
    "official_primary": "official_primary",
    "official_vendor": "official_primary",
    "official_standards_registry": "official_primary",
    "standards_body_primary": "official_primary",
    "canonical_repository": "official_primary",
    "primary_or_official": "primary_non_official",
    "academic_indexed": "secondary_reputable",
    "openalex_or_arxiv": "secondary_reputable",
    "domain_pack_allowed": "secondary_reputable",
    "manual_review_required": "secondary_unknown",
}
CANDIDATE_POLICY_DEFAULTS = {
    "paper": {
        "evidence_path": "academic_method_existence",
        "source_policy": "academic_indexed",
        "freshness_policy": "publication_identity",
        "identity_policy": "citation_id_resolves",
    },
    "code_repository": {
        "evidence_path": "github_implementation",
        "source_policy": "canonical_repository",
        "freshness_policy": "release_snapshot",
        "identity_policy": "repo_ref_resolves",
    },
    "official_legal": {
        "evidence_path": "legal_current_figure",
        "source_policy": "official_primary",
        "freshness_policy": "current_legal_figure",
        "identity_policy": "official_domain_match",
    },
    "standards_registry_entry": {
        "evidence_path": "standards_registry_reference",
        "source_policy": "official_standards_registry",
        "freshness_policy": "current_standard_reference",
        "identity_policy": "standard_designation_matches_registry",
    },
    "harmonised_standard_reference": {
        "evidence_path": "standards_registry_reference",
        "source_policy": "official_standards_registry",
        "freshness_policy": "current_product_requirement",
        "identity_policy": "registry_entry_matches_product_requirement",
    },
    "product_requirement_guidance": {
        "evidence_path": "product_requirement_profile",
        "source_policy": "official_primary",
        "freshness_policy": "current_product_requirement",
        "identity_policy": "official_domain_match",
    },
    "geospatial_standard_register_entry": {
        "evidence_path": "standards_registry_reference",
        "source_policy": "official_standards_registry",
        "freshness_policy": "current_standard_reference",
        "identity_policy": "standard_designation_matches_registry",
    },
    "official_web": {
        "evidence_path": "vendor_product_spec",
        "source_policy": "official_primary",
        "freshness_policy": "current_product_spec",
        "identity_policy": "official_domain_match",
    },
    "dataset": {
        "evidence_path": "academic_method_existence",
        "source_policy": "manual_review_required",
        "freshness_policy": "manual_review",
        "identity_policy": "origin_url_matches_candidate",
    },
    "publisher_page": {
        "evidence_path": "academic_method_existence",
        "source_policy": "manual_review_required",
        "freshness_policy": "manual_review",
        "identity_policy": "origin_url_matches_candidate",
    },
    "supplemental_material": {
        "evidence_path": "academic_method_existence",
        "source_policy": "manual_review_required",
        "freshness_policy": "manual_review",
        "identity_policy": "origin_url_matches_candidate",
    },
    "project_page": {
        "evidence_path": "vendor_product_spec",
        "source_policy": "manual_review_required",
        "freshness_policy": "manual_review",
        "identity_policy": "origin_url_matches_candidate",
    },
    "web_page": {
        "evidence_path": "vendor_product_spec",
        "source_policy": "manual_review_required",
        "freshness_policy": "manual_review",
        "identity_policy": "origin_url_matches_candidate",
    },
}
DEFAULT_CANDIDATE_POLICY = CANDIDATE_POLICY_DEFAULTS["web_page"]
# Manual-delivery target root by candidate source_type (docs/source-delivery.md).
MANUAL_DELIVERY_ROOT = {
    "paper": "raw/papers/",
    "publisher_page": "raw/web/",
    "official_web": "raw/web/",
    "official_legal": "raw/links/",
    "standards_registry_entry": "raw/web/",
    "harmonised_standard_reference": "raw/web/",
    "product_requirement_guidance": "raw/web/",
    "geospatial_standard_register_entry": "raw/web/",
    "dataset": "raw/data/",
    "project_page": "raw/web/",
    "supplemental_material": "raw/other/",
    "web_page": "raw/links/",
}
WEB_FETCH_SOURCE_TYPES = {
    "official_legal",
    "official_web",
    "publisher_page",
    "project_page",
    "web_page",
    "standards_registry_entry",
    "harmonised_standard_reference",
    "product_requirement_guidance",
    "geospatial_standard_register_entry",
}


def candidate_store_path(project_root: Path, config: dict[str, Any] | None = None) -> Path:
    default = "/".join(CANDIDATE_STORE_RELATIVE)
    integrations = config.get("integrations") if isinstance(config, dict) else {}
    integrations = integrations if isinstance(integrations, dict) else {}
    discovery = integrations.get("discovery")
    discovery = discovery if isinstance(discovery, dict) else {}
    value = discovery.get("candidate_store_path", default)
    relative = validate_generated_sources_path(value, "integrations.discovery.candidate_store_path")
    if not relative.lower().endswith(".jsonl"):
        raise SystemExit("integrations.discovery.candidate_store_path must use the .jsonl extension")
    return project_root / relative


def coverage_dir_path(project_root: Path, config: dict[str, Any]) -> Path:
    sources_config = config.get("sources") if isinstance(config.get("sources"), dict) else {}
    value = sources_config.get("coverage_dir", DEFAULT_COVERAGE_DIR)
    return project_root / validate_generated_sources_path(value, "sources.coverage_dir")


def selected_candidate_request_id(candidate: dict[str, Any]) -> str | None:
    for key in ("selected_for_request_id", "selected_request_id"):
        value = candidate.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def candidate_policy_defaults(source_type: Any) -> dict[str, str]:
    if isinstance(source_type, str):
        return CANDIDATE_POLICY_DEFAULTS.get(source_type, DEFAULT_CANDIDATE_POLICY)
    return DEFAULT_CANDIDATE_POLICY


def candidate_policy_fields(candidate: dict[str, Any]) -> dict[str, str]:
    defaults = candidate_policy_defaults(candidate.get("source_type"))
    fields: dict[str, str] = {}
    for key, default in defaults.items():
        value = candidate.get(key)
        fields[key] = value.strip() if isinstance(value, str) and value.strip() else default
    return fields


def load_selected_candidates(
    project_root: Path,
    config: dict[str, Any],
    request_id: str,
    candidate_ids: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Return discovery candidates selected for this request (status "selected"
    and selected_for_request_id == request_id, accepting legacy selected_request_id).
    Unscoped planning stays lenient because it never rewrites the store. An
    explicit managed candidate scope is strict and must resolve unambiguously."""
    requested: list[str] = []
    for raw_candidate_id in candidate_ids or []:
        candidate_id = raw_candidate_id.strip() if isinstance(raw_candidate_id, str) else ""
        if not candidate_id or candidate_id != raw_candidate_id:
            raise SystemExit("--candidate-id must be a non-empty identifier without surrounding whitespace")
        if candidate_id in requested:
            raise SystemExit(f"Duplicate --candidate-id: {candidate_id}")
        requested.append(candidate_id)
    if len(requested) > 256:
        raise SystemExit("plan-fetch accepts at most 256 explicitly scoped --candidate-id values")

    path = candidate_store_path(project_root, config)
    if not path.exists():
        if requested:
            raise SystemExit(f"Unknown candidate id: {requested[0]}")
        return []
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        try:
            record = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if not isinstance(record, dict):
            continue
        records.append(record)

    if not requested:
        return [
            record
            for record in records
            if record.get("status") == "selected" and selected_candidate_request_id(record) == request_id
        ]

    records_by_id: dict[str, dict[str, Any]] = {}
    duplicate_ids: set[str] = set()
    for record in records:
        candidate_id = record.get("candidate_id")
        if not isinstance(candidate_id, str) or not candidate_id:
            continue
        if candidate_id in records_by_id:
            duplicate_ids.add(candidate_id)
        else:
            records_by_id[candidate_id] = record

    selected: list[dict[str, Any]] = []
    for candidate_id in requested:
        if candidate_id in duplicate_ids:
            raise SystemExit(f"Candidate id is ambiguous in the candidate store: {candidate_id}")
        record = records_by_id.get(candidate_id)
        if record is None:
            raise SystemExit(f"Unknown candidate id: {candidate_id}")
        if record.get("status") != "selected":
            raise SystemExit(
                f"Candidate {candidate_id} has status {record.get('status')!r}; plan-fetch requires selected candidates"
            )
        linked_request_id = selected_candidate_request_id(record)
        if linked_request_id != request_id:
            linked = linked_request_id or "none"
            raise SystemExit(
                f"Candidate {candidate_id} is linked to request {linked}, not requested plan {request_id}"
            )
        selected.append(record)
    return selected


def candidate_string_list(candidate: dict[str, Any], *keys: str) -> list[str]:
    for key in keys:
        value = candidate.get(key)
        if isinstance(value, list):
            return [item.strip() for item in value if isinstance(item, str) and item.strip()]
    return []


def selected_candidate_is_official_web(candidate: dict[str, Any], source_type: Any, url: str) -> bool:
    if not url or source_type not in WEB_FETCH_SOURCE_TYPES:
        return False
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        return False
    return (
        candidate.get("official_source") is True
        or candidate.get("trust_tier") == "official_primary"
        or source_type in {"official_legal", "official_web"}
    )


def append_optional_arg(argv: list[str], flag: str, value: Any) -> None:
    if isinstance(value, str) and value.strip():
        argv.extend([flag, value.strip()])


def web_candidate_command(candidate: dict[str, Any], request_id: str, url: str, source_type: Any) -> list[str]:
    argv = [
        "python3",
        "scripts/fetch_sources.py",
        "--format",
        "json",
        "web",
        "get",
        "--url",
        url,
        "--request-id",
        request_id,
    ]
    append_optional_arg(argv, "--candidate-id", candidate.get("candidate_id"))
    append_optional_arg(argv, "--source-type", source_type)
    append_optional_arg(argv, "--publisher", candidate.get("publisher"))
    append_optional_arg(argv, "--jurisdiction", candidate.get("jurisdiction"))
    append_optional_arg(argv, "--terms-url", candidate.get("terms_url"))
    for area in candidate_string_list(candidate, "evidence_areas", "supported_evidence_areas"):
        argv.extend(["--evidence-area", area])
    return argv


def is_github_url(url: str) -> bool:
    host = urlparse(url).netloc.lower().split("@")[-1].split(":")[0]
    return host == "github.com" or host.endswith(".github.com")


def string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item.strip()]


def policy_min_trust_tier(source_policy: Any) -> str:
    if isinstance(source_policy, str):
        return SOURCE_POLICY_MIN_TRUST_TIER.get(source_policy, DEFAULT_MIN_TRUST_TIER)
    return DEFAULT_MIN_TRUST_TIER


def request_min_trust_tier(request: dict[str, Any]) -> str:
    threshold = request.get("min_trust_tier")
    if threshold not in TRUST_TIER_RANK:
        threshold = DEFAULT_MIN_TRUST_TIER
    return threshold


def trust_tier_below(tier: Any, threshold: str) -> bool:
    return TRUST_TIER_RANK.get(tier, len(TRUST_TIERS)) > TRUST_TIER_RANK.get(threshold, len(TRUST_TIERS))


def strictest_min_trust_tier(facets: list[dict[str, Any]], fallback: str | None = None) -> str | None:
    tiers = [
        facet["policy_min_trust_tier"]
        for facet in facets
        if facet.get("policy_min_trust_tier") in TRUST_TIER_RANK
    ]
    if not tiers:
        return fallback
    return min(tiers, key=lambda tier: TRUST_TIER_RANK[tier])


def is_missing(path: Path, error: OSError) -> bool:
    """Whether ``error`` says that ``path`` does not exist, and not that a link on its way leads nowhere."""
    return isinstance(error, FileNotFoundError) and not any(
        step.is_symlink() and not step.exists() for step in (path, *path.parents)
    )


def coverage_manifest_files(directory: Path) -> tuple[list[Path], dict[Path, str]]:
    """The manifest paths under ``directory``, and the directories that could not be listed, with why."""
    unlisted: dict[Path, str] = {}

    def record_unlisted(error: OSError) -> None:
        path = Path(error.filename)
        if not is_missing(path, error):
            unlisted[path] = error.strerror or type(error).__name__

    paths: list[Path] = []
    try:
        for parent, _, names in os.walk(directory, onerror=record_unlisted):
            paths.extend(Path(parent) / name for name in names if name.endswith((".yml", ".yaml")))
    except ValueError as exc:  # a configured path the system cannot express, such as one with a NUL
        unlisted[directory] = str(exc)
    return sorted(paths, key=lambda path: path.as_posix()), unlisted


def coverage_policy_facet_summary(path: Path, project_root: Path, document: dict[str, Any], facet: dict[str, Any]) -> dict[str, Any]:
    """What the plan reports of one facet; ``document`` has passed ``validate_manifest``."""
    return {
        "coverage_manifest": relative_label(project_root, path),
        "question_slug": document.get("question_slug"),
        "facet_id": facet["facet_id"].strip(),
        "description": facet.get("description"),
        "required": facet.get("required") is True,
        "evidence_path": facet["evidence_path"],
        "source_policy": facet["source_policy"],
        "freshness_policy": facet.get("freshness_policy"),
        "identity_policy": facet.get("identity_policy"),
        "min_sources": facet["min_sources"],
        "accepted_source_ids": string_list(facet.get("accepted_source_ids")),
        "blocking_request_ids": string_list(facet.get("blocking_request_ids")),
        "facet_verdict": facet.get("facet_verdict"),
        "policy_min_trust_tier": policy_min_trust_tier(facet["source_policy"]),
    }


def coverage_manifest_validator(config: dict[str, Any]) -> Callable[[dict[str, Any]], str | None]:
    """A check that says why a document breaks the coverage manifest schema, or None when it does not."""
    coverage = load_workspace_module(_SCRIPT_DIR, "coverage_manifest")
    try:
        policies = coverage.merged_policy_vocabularies(config)
    except coverage.CoverageManifestError as exc:
        raise ScriptRefusal(exc.error_code, exc.message, exit_code=EXIT_INVALID, details=exc.details) from exc
    except TypeError as exc:  # the reader sorts and joins section names it expects to be text
        message = f"domain_pack.policy_vocabularies is not valid: {_failure_text(exc)}"
        raise ScriptRefusal("CONFIG_INVALID", message, exit_code=EXIT_INVALID) from exc

    def problem(document: dict[str, Any]) -> str | None:
        try:
            coverage.validate_manifest(document, policy_vocabularies=policies)
            # The plan reports facets as JSON, which cannot hold an integer past the digit limit.
            json.dumps([document["required_facets"], document["optional_facets"]])
        except Exception as exc:
            # Each sibling script has its own refusal class. The other two come from the
            # validator joining or looking up a value of a type it does not expect.
            if not is_refusal(exc) and not isinstance(exc, (TypeError, ValueError)):
                raise
            reason = (getattr(exc, "details", None) or {}).get("reason")
            return f"invalid manifest: {_failure_text(exc)}" + (f" ({reason})" if reason else "")
        return None

    return problem


def refuse_unusable_manifests(project_root: Path, unusable: dict[Path, str]) -> None:
    manifests = [
        {"path": relative_label(project_root, path), "reason": unusable[path]}
        for path in sorted(unusable, key=lambda path: path.as_posix())
    ]
    named = "; ".join(f"{manifest['path']}: {manifest['reason']}" for manifest in manifests)
    raise ScriptRefusal(
        "COVERAGE_MANIFEST_INVALID",
        f"Cannot plan a fetch while a coverage manifest that may set its source policy is unreadable or invalid: {named}",
        exit_code=EXIT_INVALID,
        remediation=(
            "Repair or restore every coverage manifest named here, or declare the domain-pack policy it uses, "
            "then run plan-fetch again before fetching."
        ),
        details={"manifests": manifests},
    )


def linked_policy_facets(project_root: Path, config: dict[str, Any], request_id: str) -> list[dict[str, Any]]:
    """The coverage facets that name ``request_id``, from every manifest.

    Only its content says which requests a manifest covers, so one that cannot be read may hold
    a stricter policy for this request, and one that is not valid is not used in part. Either
    refuses the plan, whichever request it is for.
    """
    facets: list[dict[str, Any]] = []
    validator = None
    paths, unusable = coverage_manifest_files(coverage_dir_path(project_root, config))
    for path in paths:
        try:
            if not stat.S_ISREG(path.stat().st_mode):
                continue
            document = yaml.safe_load(path.read_text(encoding="utf-8"))
        except OSError as exc:
            if not is_missing(path, exc):
                unusable[path] = exc.strerror or type(exc).__name__
            continue
        except (*_LOADER_FAILURES, OverflowError) as exc:  # a base-60 number too large for a float overflows
            unusable[path] = f"invalid YAML: {_failure_text(exc)}"
            continue
        if document is None or document == {}:
            continue
        if not isinstance(document, dict):
            unusable[path] = "not a YAML mapping"
            continue
        validator = validator or coverage_manifest_validator(config)
        problem = validator(document)
        if problem is not None:
            unusable[path] = problem
            continue
        for facet in (*document["required_facets"], *document["optional_facets"]):
            if request_id in (blocking_id.strip() for blocking_id in facet["blocking_request_ids"]):
                facets.append(coverage_policy_facet_summary(path, project_root, document, facet))
    if unusable:
        refuse_unusable_manifests(project_root, unusable)
    return facets


def candidate_metadata_output_id(route: dict[str, Any], request_id: str, provider_identity: str) -> str:
    """Return a deterministic, path-safe identifier for one candidate route."""
    candidate_id = route.get("candidate_id")
    normalized = candidate_id.strip() if isinstance(candidate_id, str) else ""
    if not normalized or SAFE_OUTPUT_ID_RE.fullmatch(normalized) is None:
        identity = normalized or provider_identity.strip()
        digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
        normalized = f"candidate-{digest}"
    return f"{request_id}-{normalized}"


def candidate_acquisition_route(
    candidate: dict[str, Any], acquisition: dict[str, Any], request_id: str
) -> dict[str, Any]:
    """Map one selected candidate to an explicit acquisition route: a provider
    fetch command for arXiv/OpenAlex/GitHub candidates, or a manual-delivery
    target for URL/official-legal/dataset candidates. Never invents provider
    syntax — manual candidates get a delivery target, not a fake command."""
    url = candidate.get("url") if isinstance(candidate.get("url"), str) else ""
    source_type = candidate.get("source_type")
    paper = paper_metadata(candidate)
    provider_budget = candidate.get("provider_budget") if isinstance(candidate.get("provider_budget"), dict) else None
    candidate_network_io = candidate.get("network_io_executed") is True or (
        provider_budget is not None and provider_budget.get("network_io_executed") is True
    )
    policy_fields = candidate_policy_fields(candidate)
    route: dict[str, Any] = {
        "candidate_id": candidate.get("candidate_id"),
        "title": candidate.get("title"),
        "url": url,
        "source_type": source_type,
        "discovery_provider": candidate.get("provider"),
        "trust_tier": candidate.get("trust_tier"),
        "official_source": candidate.get("official_source"),
        "recommended_action": candidate.get("recommended_action"),
        "license": candidate.get("license"),
        "terms_url": candidate.get("terms_url"),
        "evidence_path": policy_fields["evidence_path"],
        "source_policy": policy_fields["source_policy"],
        "freshness_policy": policy_fields["freshness_policy"],
        "identity_policy": policy_fields["identity_policy"],
        "paper": paper,
        "candidate_network_io_executed": candidate_network_io,
        "provider_budget": provider_budget,
    }

    if source_type == "paper" and paper is not None:
        paper_route = paper_acquisition_route(route, paper, acquisition, request_id)
        if paper_route is not None:
            return paper_route

    arxiv_match = arxiv_id_from_query(url) if url else None
    doi = doi_from_query(url) if url else None

    if arxiv_match is not None:
        arxiv_id, is_versioned = arxiv_match
        if is_versioned:
            candidate_id = route.get("candidate_id")
            argv = arxiv_download_argv(
                arxiv_id,
                file_format="source",
                request_id=request_id,
                candidate_id=candidate_id.strip() if isinstance(candidate_id, str) and candidate_id.strip() else None,
            )
            route.update(provider="arxiv", provider_backed=True, route="download-source", confidence="high",
                         reason="Selected paper candidate is a versioned arXiv id; download its source bundle.")
            add_arxiv_pdf_companion(route, arxiv_id, request_id)
        else:
            argv = [
                "python3", "scripts/fetch_sources.py", "--format", "json", "arxiv",
                "search", "--id-list", arxiv_id, "--max-results", "5",
            ]
            route.update(provider="arxiv", provider_backed=True, route="search-by-id", confidence="high",
                         reason="Selected paper candidate is an unversioned arXiv id; search by id and pick the version.")
        return _finish_provider_route(route, acquisition, argv)

    if doi is not None:
        output_id = candidate_metadata_output_id(route, request_id, doi)
        argv = [
            "python3", "scripts/fetch_sources.py", "--format", "json", "openalex",
            "get", "--id-or-doi", doi,
            "--output", f"raw/papers/openalex-{output_id}-metadata.json",
            "--request-id", request_id,
        ]
        append_candidate_id_arg(argv, route)
        route.update(provider="openalex", provider_backed=True, route="get-by-doi", confidence="high",
                     reason="Selected candidate carries a DOI; inspect the OpenAlex work, then download-pdf if open access.")
        return _finish_provider_route(route, acquisition, argv)

    if source_type == "code_repository" or (url and is_github_url(url)):
        argv = [
            "python3", "scripts/fetch_sources.py", "--format", "json", "github",
            "repo-metadata", "--url", url, "--request-id", request_id,
        ]
        append_candidate_id_arg(argv, route)
        route.update(provider="github", provider_backed=True, route="repo-metadata", confidence="high",
                     reason="Selected repository candidate; snapshot repo metadata (add release-metadata or "
                            "download-archive --ref for release/source evidence). No clone, no code execution.")
        return _finish_provider_route(route, acquisition, argv)

    if selected_candidate_is_official_web(candidate, source_type, url):
        argv = web_candidate_command(candidate, request_id, url, source_type)
        route.update(
            provider="web",
            provider_backed=True,
            route="get",
            confidence="high",
            reason=(
                "Selected official HTTPS web candidate; capture it through the allow-listed web provider with "
                "bounded transport and provenance."
            ),
        )
        return _finish_provider_route(route, acquisition, argv)

    # Everything else is manual delivery: datasets, supplemental material, and
    # non-official URL candidates. Emit a delivery target, not a fake provider
    # command.
    target_root = MANUAL_DELIVERY_ROOT.get(source_type, "raw/other/")
    if source_type == "official_legal":
        reason = (
            "Selected official legal source is not eligible for contracted web acquisition, usually because the "
            "URL is missing or not HTTPS. Manually deliver the official URL into "
            f"{target_root} (or an HTML snapshot into raw/web/) with a provenance sidecar."
        )
    else:
        reason = f"Selected {source_type or 'web'} candidate; manually deliver the URL/file into {target_root}."
    route.update(
        provider="manual",
        provider_backed=False,
        route="manual-delivery",
        confidence="medium",
        reason=reason,
        allowed_by_config=True,
        command="",
        command_argv=[],
        manual_delivery={
            "target_root": target_root,
            "url": url,
            "note": (
                "Deliver with a .provenance.yml sidecar (origin_url, retrieved_at, license), then run "
                f"source_inventory.py and source_requests.py fulfill --request-id {request_id} "
                "--source-id <manifest-id> (see docs/source-delivery.md)."
            ),
        },
    )
    return route


def paper_acquisition_route(
    route: dict[str, Any],
    paper: dict[str, Any],
    acquisition: dict[str, Any],
    request_id: str,
) -> dict[str, Any] | None:
    arxiv_match = paper_arxiv_match(paper)
    work_id = paper_openalex_work_id(paper)
    doi = paper_doi(paper)
    arxiv_allowed = provider_allowed(acquisition, "arxiv")
    openalex_allowed = provider_allowed(acquisition, "openalex")

    # Prefer the arXiv source+PDF path when it is authorized. When a merged
    # candidate retains both identities but only OpenAlex is authorized, route
    # through the retained OpenAlex/DOI identity instead of emitting a command
    # the same plan marks disallowed.
    if arxiv_match is not None and (
        arxiv_allowed or not (openalex_allowed and (work_id is not None or doi is not None))
    ):
        arxiv_id, is_versioned = arxiv_match
        if is_versioned:
            candidate_id = route.get("candidate_id")
            argv = arxiv_download_argv(
                arxiv_id,
                file_format="source",
                request_id=request_id,
                candidate_id=candidate_id.strip() if isinstance(candidate_id, str) and candidate_id.strip() else None,
            )
            route.update(provider="arxiv", provider_backed=True, route="download-source", confidence="high",
                         reason="Selected paper metadata carries a versioned arXiv id; download its source bundle.")
            add_arxiv_pdf_companion(route, arxiv_id, request_id)
        else:
            argv = [
                "python3", "scripts/fetch_sources.py", "--format", "json", "arxiv",
                "search", "--id-list", arxiv_id, "--max-results", "5",
            ]
            route.update(provider="arxiv", provider_backed=True, route="search-by-id", confidence="high",
                         reason="Selected paper metadata carries an unversioned arXiv id; search by id and pick the version.")
        return _finish_provider_route(route, acquisition, argv)

    if work_id is not None:
        if paper.get("open_access") is True and isinstance(paper.get("pdf_url"), str) and paper["pdf_url"].strip():
            argv = [
                "python3", "scripts/fetch_sources.py", "--format", "json", "openalex",
                "download-pdf", "--work-id", work_id, "--request-id", request_id,
            ]
            append_candidate_id_arg(argv, route)
            route.update(provider="openalex", provider_backed=True, route="download-pdf", confidence="high",
                         reason="Selected OpenAlex paper metadata exposes an open-access PDF; download it by work id.")
        else:
            argv = [
                "python3", "scripts/fetch_sources.py", "--format", "json", "openalex",
                "get", "--id-or-doi", work_id,
                "--output", f"raw/papers/openalex-{work_id}-metadata.json",
                "--request-id", request_id,
            ]
            append_candidate_id_arg(argv, route)
            route.update(provider="openalex", provider_backed=True, route="get", confidence="high",
                         reason="Selected OpenAlex paper metadata is metadata-only or not open access; snapshot the work metadata before manual delivery or alternate acquisition.")
        return _finish_provider_route(route, acquisition, argv)

    if doi is not None:
        output_id = candidate_metadata_output_id(route, request_id, doi)
        argv = [
            "python3", "scripts/fetch_sources.py", "--format", "json", "openalex",
            "get", "--id-or-doi", doi,
            "--output", f"raw/papers/openalex-{output_id}-metadata.json",
            "--request-id", request_id,
        ]
        append_candidate_id_arg(argv, route)
        route.update(provider="openalex", provider_backed=True, route="get-by-doi", confidence="high",
                     reason="Selected paper metadata carries a DOI; inspect the OpenAlex work, then download-pdf if open access.")
        return _finish_provider_route(route, acquisition, argv)

    title = paper.get("title")
    if isinstance(title, str) and title.strip():
        argv = [
            "python3", "scripts/fetch_sources.py", "--format", "json", "openalex",
            "resolve", "--entity", "works", "--query", title.strip(), "--max-results", "5",
        ]
        route.update(provider="openalex", provider_backed=True, route="resolve", confidence="medium",
                     reason="Selected paper metadata has no provider id; resolve the title in OpenAlex before fetching.")
        return _finish_provider_route(route, acquisition, argv)

    return None


def _finish_provider_route(
    route: dict[str, Any], acquisition: dict[str, Any], argv: list[str]
) -> dict[str, Any]:
    route["allowed_by_config"] = provider_allowed(acquisition, route["provider"])
    route["command"] = shlex.join(argv)
    route["command_argv"] = argv
    route["manual_delivery"] = None
    return route


def append_candidate_id_arg(argv: list[str], route: dict[str, Any]) -> None:
    candidate_id = route.get("candidate_id")
    if isinstance(candidate_id, str) and candidate_id.strip():
        argv.extend(["--candidate-id", candidate_id.strip()])


def arxiv_download_argv(
    arxiv_id: str,
    *,
    file_format: str,
    request_id: str,
    candidate_id: str | None = None,
) -> list[str]:
    argv = [
        "python3",
        "scripts/fetch_sources.py",
        "--format",
        "json",
        "arxiv",
        "download",
        "--id",
        arxiv_id,
        "--format",
        file_format,
        "--request-id",
        request_id,
    ]
    if candidate_id:
        argv.extend(["--candidate-id", candidate_id])
    return argv


def add_arxiv_pdf_companion(route: dict[str, Any], arxiv_id: str, request_id: str) -> None:
    candidate_id = route.get("candidate_id")
    argv = arxiv_download_argv(
        arxiv_id,
        file_format="pdf",
        request_id=request_id,
        candidate_id=candidate_id.strip() if isinstance(candidate_id, str) and candidate_id.strip() else None,
    )
    route["companion_commands"] = [
        {
            "description": "paired arXiv PDF archival artifact",
            "command": shlex.join(argv),
            "command_argv": argv,
        }
    ]


def candidate_trust_warnings(
    request: dict[str, Any], candidates: list[dict[str, Any]]
) -> tuple[list[str], str]:
    """Warn for selected candidates whose trust tier is below the request's
    required threshold, and for any selected candidate discovery recommended
    rejecting. Returns (warnings, the threshold tier applied)."""
    threshold = request_min_trust_tier(request)
    threshold_rank = TRUST_TIER_RANK[threshold]
    warnings: list[str] = []
    for candidate in candidates:
        tier = candidate.get("trust_tier")
        rank = TRUST_TIER_RANK.get(tier, len(TRUST_TIERS))  # unknown tier sorts worst
        if rank > threshold_rank:
            warnings.append(
                f"Selected candidate {candidate.get('candidate_id')} has trust tier {tier!r}, below the "
                f"required {threshold!r}; review before acquiring."
            )
    warnings.extend(candidate_recommendation_warnings(candidates))
    return warnings, threshold


def candidate_recommendation_warnings(candidates: list[dict[str, Any]]) -> list[str]:
    warnings: list[str] = []
    for candidate in candidates:
        if candidate.get("recommended_action") == "reject":
            warnings.append(
                f"Selected candidate {candidate.get('candidate_id')} was discovery-ranked recommended_action "
                "'reject'; confirm it is appropriate before acquiring."
            )
    return warnings


def academic_candidate_warnings(candidates: list[dict[str, Any]]) -> list[str]:
    warnings: list[str] = []
    for candidate in candidates:
        if candidate.get("source_type") != "paper":
            continue
        candidate_id = candidate.get("candidate_id")
        paper = paper_metadata(candidate) or {}
        candidate_license_known = candidate.get("license") is not None
        paper_license_known = paper.get("license") is not None
        if not candidate_license_known or not paper_license_known:
            warnings.append(
                f"Selected academic candidate {candidate_id} has unknown license metadata; review terms before reusable output."
            )
        if paper.get("resolution_status") == "uncertain":
            warnings.append(
                f"Selected academic candidate {candidate_id} has uncertain resolution; resolve provider identity before fetching."
            )
        if paper and paper.get("open_access") is False:
            warnings.append(
                f"Selected academic candidate {candidate_id} is not open access according to provider metadata; inspect metadata and use manual delivery if needed."
            )
        elif paper and paper.get("resolution_status") == "metadata_only":
            warnings.append(
                f"Selected academic candidate {candidate_id} has metadata-only provider data; inspect the record before attempting PDF acquisition."
            )
    return warnings


def attach_policy_context_to_candidate_routes(
    routes: list[dict[str, Any]],
    policy_facets: list[dict[str, Any]],
    fallback_min_trust_tier: str,
    request_id: str,
) -> list[str]:
    warnings: list[str] = []
    for route in routes:
        if not policy_facets:
            route["policy_facets"] = []
            route["policy_alignment"] = "request_min_trust_tier"
            route["policy_min_trust_tier"] = fallback_min_trust_tier
            continue

        evidence_path = route.get("evidence_path")
        matching_facets = [facet for facet in policy_facets if facet.get("evidence_path") == evidence_path]
        route["policy_facets"] = matching_facets
        if not matching_facets:
            route["policy_alignment"] = "no_matching_evidence_path"
            route["policy_min_trust_tier"] = None
            warnings.append(
                f"Selected candidate {route.get('candidate_id')} evidence_path {evidence_path!r} "
                f"does not match any linked coverage facet for request {request_id}; review before acquiring."
            )
            continue

        threshold = strictest_min_trust_tier(matching_facets, fallback_min_trust_tier)
        route["policy_min_trust_tier"] = threshold
        if threshold is not None and trust_tier_below(route.get("trust_tier"), threshold):
            route["policy_alignment"] = "below_min_trust"
            policies = ", ".join(sorted({str(facet.get("source_policy")) for facet in matching_facets}))
            warnings.append(
                f"Selected candidate {route.get('candidate_id')} has trust tier {route.get('trust_tier')!r}, "
                f"below linked facet policy {policies} requiring at least {threshold!r}; review before acquiring."
            )
        else:
            route["policy_alignment"] = "matched"
    return warnings


def plan_routes_for_request(record: dict[str, Any], acquisition: dict[str, Any]) -> tuple[str, list[dict[str, Any]], list[str]]:
    query = record.get("query_or_identifier") if isinstance(record.get("query_or_identifier"), str) else ""
    request_id = record.get("request_id") if isinstance(record.get("request_id"), str) else ""
    if record.get("status") == "fulfilled":
        source_id = record.get("source_id")
        return "already_fulfilled", [], [f"Request {request_id} is already fulfilled by source {source_id}."]
    if record.get("kind") != "paper":
        return "unsupported", [], [UNSUPPORTED_KIND_WARNING]

    arxiv_match = arxiv_id_from_query(query)
    if arxiv_match is not None:
        arxiv_id, is_versioned = arxiv_match
        if not is_versioned:
            route = command_route(
                provider="arxiv",
                route="search-by-id",
                confidence="high",
                reason=(
                    "Request contains an unversioned arXiv identifier; search by id-list and choose the exact "
                    "version before downloading."
                ),
                allowed_by_config=provider_allowed(acquisition, "arxiv"),
                command_argv=[
                    "python3",
                    "scripts/fetch_sources.py",
                    "--format",
                    "json",
                    "arxiv",
                    "search",
                    "--id-list",
                    arxiv_id,
                    "--max-results",
                    "5",
                ],
            )
            return "ready", [route], plan_warnings(acquisition, [route])

        route = command_route(
            provider="arxiv",
            route="download-source",
            confidence="high",
            reason="Request contains a versioned arXiv identifier; download the source bundle with the request id.",
            allowed_by_config=provider_allowed(acquisition, "arxiv"),
            command_argv=arxiv_download_argv(arxiv_id, file_format="source", request_id=request_id),
        )
        add_arxiv_pdf_companion(route, arxiv_id, request_id)
        return "ready", [route], plan_warnings(acquisition, [route])

    doi = doi_from_query(query)
    if doi is not None:
        route = command_route(
            provider="openalex",
            route="get-by-doi",
            confidence="high",
            reason=(
                "Request contains a DOI; inspect the OpenAlex work, then use openalex download-pdf with the "
                "returned work id when an open-access PDF is available."
            ),
            allowed_by_config=provider_allowed(acquisition, "openalex"),
            command_argv=[
                "python3",
                "scripts/fetch_sources.py",
                "--format",
                "json",
                "openalex",
                "get",
                "--id-or-doi",
                doi,
                "--output",
                f"raw/papers/openalex-{request_id}-metadata.json",
                "--request-id",
                request_id,
            ],
        )
        return "ready", [route], plan_warnings(acquisition, [route])

    routes = [
        command_route(
            provider="arxiv",
            route="search",
            confidence="medium",
            reason="Request looks like a paper search query; inspect arXiv candidates before downloading.",
            allowed_by_config=provider_allowed(acquisition, "arxiv"),
            command_argv=[
                "python3",
                "scripts/fetch_sources.py",
                "--format",
                "json",
                "arxiv",
                "search",
                "--query",
                query,
                "--max-results",
                "5",
            ],
        ),
        command_route(
            provider="openalex",
            route="resolve",
            confidence="medium",
            reason="Request looks like a paper search query; inspect OpenAlex candidates before downloading.",
            allowed_by_config=provider_allowed(acquisition, "openalex"),
            command_argv=[
                "python3",
                "scripts/fetch_sources.py",
                "--format",
                "json",
                "openalex",
                "resolve",
                "--entity",
                "works",
                "--query",
                query,
                "--max-results",
                "5",
            ],
        ),
    ]
    warnings = plan_warnings(acquisition, routes)
    warnings.append("Ambiguous query; inspect provider results before choosing a download command.")
    return "ambiguous", routes, warnings


def relative_label(project_root: Path, path: Path) -> str:
    try:
        return path.relative_to(project_root).as_posix()
    except ValueError:
        return path.as_posix()


def run_add(args: argparse.Namespace, *, _config: dict[str, Any] | None = None) -> dict[str, Any]:
    project_root = Path(args.project_root).expanduser().resolve()
    config = load_config(project_root) if _config is None else _config
    path = requests_path(project_root, config)

    # Both raise before the lock is taken, so an unusable kind or scope costs nothing.
    kind = validate_kind(args.kind, config)
    scope = parse_scope_pairs(getattr(args, "scope", None))

    query = args.query_or_identifier.strip()
    if not query:
        raise SystemExit("--query-or-identifier must be a non-empty string")
    rationale = args.rationale.strip()
    if not rationale:
        raise SystemExit("--rationale must be a non-empty string")
    question_slugs = validate_question_slugs(project_root, config, args.question_slugs or [])

    with workspace_lock(source_requests_lock_path(path), purpose="source request mutation"):
        records = load_requests(path)
        duplicate = find_open_duplicate(records, kind, query, scope)
        created = duplicate is None
        if duplicate is not None:
            missing = [slug for slug in question_slugs if slug not in (duplicate.get("question_slugs") or [])]
            if not missing:
                return {
                    "schema_version": SCHEMA_VERSION, "action": "add", "created": False,
                    "duplicate_of": duplicate.get("request_id"), "request": duplicate,
                    "requests_path": relative_label(project_root, path),
                }
            if live_pending_orders(project_root):
                raise SystemExit("Existing request links are frozen by an active managed session; preserve its issued scope.")
            now = timestamp_utc()
            duplicate["question_slugs"] = list(dict.fromkeys([*(duplicate.get("question_slugs") or []), *missing]))
            duplicate["updated_at"] = now
            _write_requests_unlocked(path, records)
            record = duplicate
        else:
            now = timestamp_utc()
            record = {
                "schema_version": SCHEMA_VERSION,
                "request_id": generate_request_id(kind, query, now, len(records)),
                "kind": kind, "query_or_identifier": query, "rationale": rationale,
                "priority": args.priority, "question_slugs": question_slugs, "status": "open",
                "created_at": now, "updated_at": now, "source_id": None,
            }
            if scope:
                record["scope"] = scope
            _append_request_unlocked(path, record)
    append_log_entry(
        project_root / "log.md",
        (
            f"## [{now.split('T', 1)[0]}] source-request | {'Recorded source request' if created else 'Linked source request to questions'}\n\n"
            f"- Request: `{record['request_id']}` ({record['kind']}, {record['priority']}).\n"
            f"- Needs: {query}\n"
            f"- Questions: {', '.join(question_slugs) if question_slugs else 'none'}.\n"
        ),
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "action": "add",
        "created": created,
        **({"duplicate_of": record["request_id"], "updated": True} if not created else {}),
        "request": record,
        "requests_path": relative_label(project_root, path),
    }


def matches_scope_filter(record: dict[str, Any], scope_filter: dict[str, str]) -> bool:
    """Return whether a record declares every filter pair exactly.

    AND over the given pairs with exact string equality and no operators — the same
    matching-never-interpreting rule scope obeys everywhere else. A record without the
    key never matches; there is no "unset" wildcard to reason about.
    """
    if not scope_filter:
        return True
    record_scope = normalize_scope(record.get("scope"))
    return all(record_scope.get(key) == value for key, value in scope_filter.items())


def run_list(args: argparse.Namespace, *, _config: dict[str, Any] | None = None) -> dict[str, Any]:
    project_root = Path(args.project_root).expanduser().resolve()
    config = load_config(project_root) if _config is None else _config
    path = requests_path(project_root, config)

    # Validated against the same registry `add` writes through, so a filter can never
    # silently return nothing because of a kind this workspace would have refused.
    raw_kinds = getattr(args, "kind", None)
    kinds = list(dict.fromkeys(validate_kind(value, config) for value in raw_kinds)) if raw_kinds else None
    scope_filter = parse_scope_pairs(getattr(args, "scope", None))

    records = load_requests(path)
    statuses = list(dict.fromkeys(args.status)) if args.status else None
    selected = [
        record
        for record in records
        if (statuses is None or record.get("status") in statuses)
        and (kinds is None or record.get("kind") in kinds)
        and matches_scope_filter(record, scope_filter)
    ]
    selected.sort(key=request_time_sort_key)
    counts = {status: 0 for status in REQUEST_STATUSES}
    for record in records:
        status = record.get("status")
        if isinstance(status, str):
            counts[status] = counts.get(status, 0) + 1
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": timestamp_utc(),
        "requests_path": relative_label(project_root, path),
        "filter_statuses": statuses,
        "filter_kinds": kinds,
        "filter_scope": scope_filter or None,
        "counts": {"total": len(records), **counts},
        "requests": selected,
    }


def check_fulfill_scope(
    request: dict[str, Any],
    source_id: str,
    source_scope: dict[str, str],
    asserted_scope: dict[str, str],
    *,
    require_scope: bool,
) -> None:
    """Refuse a fulfilment whose scope evidence contradicts the request. Never writes.

    Three layers, each answering a different failure:

    1. **Contradiction** — keys the request and the delivery both declare must agree.
       Unconditional, because it cannot fire unless both sides opted into scope: a
       workspace that never passed ``--scope`` sees exactly today's behavior.
    2. **Assertion** (``--match-scope``) — what the caller claims this fulfilment is,
       checked against the request *and* the delivery, so a caller cannot talk a
       facet-X request into accepting facet-Y evidence.
    3. **Absence** (``--require-scope``) — a key the delivery never states, whether the
       request declared it or the caller asserted it. Tolerated by default, since no
       pre-scope delivery stamps scope; refused on request by hosts whose pipeline does,
       which closes the hole where omitting scope evades layers 1 and 2. Asserted keys
       belong in this set: layer 2 can only catch an assertion the delivery *disagrees*
       with, so without this an explicit ``--match-scope`` claim against an unstamped
       source would be accepted with nothing verified, and no flag could ask otherwise.

    ``REQUEST_SCOPE_MISMATCH`` and ``REQUEST_SCOPE_MISSING`` stay distinct codes: the
    first is a mis-pairing to investigate, the second a delivery pipeline to fix. Each
    refusal carries that code's registered remediation rather than the scope module's
    parse-oriented default, which would tell someone holding a mis-paired delivery to
    check their ``key=value`` syntax.
    """
    request_id = str(request.get("request_id", ""))
    request_scope = normalize_scope(request.get("scope"))

    conflicts, _ = scope_match(request_scope, source_scope)
    if conflicts:
        raise RequestScopeError(
            "REQUEST_SCOPE_MISMATCH",
            (
                f"Request {request_id} cannot be fulfilled by source {source_id}: they disagree about "
                f"scope {', '.join(conflicts)} "
                f"(request {format_scope({key: request_scope[key] for key in conflicts})}; "
                f"source {format_scope({key: source_scope[key] for key in conflicts})})."
            ),
            remediation=remediation_for("REQUEST_SCOPE_MISMATCH"),
            details={
                "request_id": request_id,
                "source_id": source_id,
                "conflicts": conflict_details(request_scope, source_scope, conflicts),
            },
        )

    for label, other in (("request " + request_id, request_scope), ("source " + source_id, source_scope)):
        asserted_conflicts, _ = scope_match(asserted_scope, other)
        if asserted_conflicts:
            raise RequestScopeError(
                "REQUEST_SCOPE_MISMATCH",
                (
                    f"--match-scope contradicts the scope of {label}: "
                    f"asserted {format_scope({key: asserted_scope[key] for key in asserted_conflicts})}, "
                    f"recorded {format_scope({key: other[key] for key in asserted_conflicts})}."
                ),
                remediation=remediation_for("REQUEST_SCOPE_MISMATCH"),
                details={
                    "request_id": request_id,
                    "source_id": source_id,
                    "option": "--match-scope",
                    "conflicts": [
                        {"key": key, "asserted_value": asserted_scope[key], "recorded_value": other[key]}
                        for key in asserted_conflicts
                    ],
                },
            )

    if require_scope:
        # An asserted key is a claim the caller made on the command line; a request key
        # is one the workspace recorded. Under --require-scope the delivery must state
        # both, so neither can be verified by silence. Values that disagree were already
        # refused above, so the union never hides a conflict behind a merge.
        required = {**request_scope, **asserted_scope}
        _, missing = scope_match(required, source_scope)
        if missing:
            raise RequestScopeError(
                "REQUEST_SCOPE_MISSING",
                (
                    f"Source {source_id} declares no provenance scope for {', '.join(missing)}; "
                    "--require-scope needs the delivery to state every scope key "
                    f"request {request_id} declares or --match-scope asserts."
                ),
                remediation=remediation_for("REQUEST_SCOPE_MISSING"),
                details={
                    "request_id": request_id,
                    "source_id": source_id,
                    "missing_keys": missing,
                    "request_scope": request_scope,
                    "asserted_scope": asserted_scope,
                    "source_scope": source_scope,
                },
            )


def run_fulfill(args: argparse.Namespace, *, _config: dict[str, Any] | None = None,
                _current_use=None) -> dict[str, Any]:
    project_root = Path(args.project_root).expanduser().resolve()
    config = load_config(project_root) if _config is None else _config
    if _current_use is None:
        require_host_intake(config)
    else:
        _current_use()
    path = requests_path(project_root, config)

    request_id = args.request_id.strip()
    source_id = args.source_id.strip()
    if not request_id or not source_id:
        raise SystemExit("--request-id and --source-id must be non-empty strings")
    asserted_scope = parse_scope_pairs(getattr(args, "match_scope", None), option="--match-scope")

    with workspace_lock(source_requests_lock_path(path), purpose="source request mutation"):
        records = load_requests(path)
        target = next((record for record in records if record.get("request_id") == request_id), None)
        if target is None:
            raise SystemExit(f"Unknown request id: {request_id} (no record in {relative_label(project_root, path)})")
        if target.get("status") == "fulfilled":
            if target.get("source_id") == source_id:
                # Reachable on a replay after the controller committed a claim, so it
                # carries the same flag the contingent paths do rather than omitting it.
                return {
                    "schema_version": SCHEMA_VERSION,
                    "action": "fulfill",
                    "updated": False,
                    "contingent": False,
                    "request": target,
                    "requests_path": relative_label(project_root, path),
                }
            raise SystemExit(
                f"Request {request_id} is already fulfilled by source {target.get('source_id')}; "
                "record a new request instead of relinking it."
            )
        # Gated here rather than at the top of the command: the idempotent re-fulfil above
        # returns without touching anything, and refusing a no-op would break a delegate
        # replaying its own action.
        contingent = contingent_order(require_in_order_request_mutation(project_root, config, request_id))
        if contingent is not None:
            # Inside a delegated acquisition order this is a claim the controller commits
            # when it accepts the submission, so the already-claimed cases answer exactly
            # as the already-fulfilled cases above do -- against the claim rather than the
            # store, which is the only record of this action's bookkeeping until then.
            claim = claimed_fulfilment(project_root, contingent, request_id)
            if claim is not None and claim.get("source_id") != source_id:
                raise SystemExit(
                    f"Request {request_id} is already fulfilled by source {claim.get('source_id')}; "
                    "record a new request instead of relinking it."
                )
            if claim is not None:
                # The same no-op an identical re-fulfil against the store is. A delegate
                # replaying its own action must not be refused, must not be told it changed
                # something it did not, and must not leave a second entry behind.
                # The same projection the first call reported, for the same reason: the
                # commit writes `status` and `source_id` and leaves `updated_at` alone, so
                # stamping the claim's own time here would make a replay disagree with the
                # call it is replaying -- and with the record that eventually lands.
                projected = dict(target)
                projected["status"] = "fulfilled"
                projected["source_id"] = source_id
                return {
                    "schema_version": SCHEMA_VERSION,
                    "action": "fulfill",
                    "updated": False,
                    "contingent": True,
                    "request": projected,
                    "requests_path": relative_label(project_root, path),
                }
        if source_id not in manifest_source_ids(project_root, config):
            raise SystemExit(
                f"Unknown source id: {source_id} (not in the manifest). "
                "Run source_inventory.py after delivering the files, then fulfill."
            )
        # After manifest membership so an unknown source is reported as such rather than as
        # an unscoped delivery, and before any mutation so a refusal leaves the request open.
        check_fulfill_scope(
            target,
            source_id,
            source_provenance_scope(project_root, config, source_id),
            asserted_scope,
            require_scope=bool(getattr(args, "require_scope", False)),
        )

        if getattr(args, "_before_write", None) is not None:
            args._before_write()
        if _current_use is not None:
            _current_use()

        now = timestamp_utc()
        if contingent is not None:
            try:
                record_fulfilment_claim(
                    project_root,
                    contingent["orchestration_id"],
                    contingent["action_id"],
                    request_id=request_id,
                    source_id=source_id,
                    claimed_at=now,
                )
            except OrderClaimError as exc:
                # Reachable only by a race -- the read above normally converts this first --
                # but OrderClaimError is not caught by main(), so leaving it would surface a
                # traceback where every other unreadable-ledger path produces an envelope.
                raise SystemExit(f"Unreadable order claims: {exc.message}") from exc
            # What the caller is shown, not what the store holds: the durable record stays
            # open until the controller commits, which is the whole point of the claim.
            # `updated_at` keeps its issued value because that is what the commit will
            # leave: the commit writes `status` and `source_id` and nothing else, so that
            # a replay after an interrupted finalization can revert exactly that delta and
            # prove the rest of the record never moved. Projecting a stamp here that never
            # lands would be the report describing a record the controller will not write.
            target = dict(target)
            target["status"] = "fulfilled"
            target["source_id"] = source_id
        else:
            target["status"] = "fulfilled"
            target["source_id"] = source_id
            target["updated_at"] = now
            _write_requests_unlocked(path, records)
    claimed_note = " (claimed; committed when the order is accepted)" if contingent is not None else ""
    append_log_entry(
        project_root / "log.md",
        (
            f"## [{now.split('T', 1)[0]}] source-request | Fulfilled source request\n\n"
            f"- Request: `{request_id}` fulfilled by `{source_id}`{claimed_note}.\n"
            f"- Questions: {', '.join(target.get('question_slugs') or []) or 'none'}.\n"
        ),
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "action": "fulfill",
        "updated": True,
        "contingent": contingent is not None,
        "request": target,
        "requests_path": relative_label(project_root, path),
    }


def run_record_attempt_failure(args: argparse.Namespace) -> dict[str, Any]:
    project_root = Path(args.project_root).expanduser().resolve()
    config = load_config(project_root)
    path = requests_path(project_root, config)
    audit_path = request_attempt_audit_path(project_root, config)

    request_id = args.request_id.strip()
    orchestration_id = args.orchestration_id.strip()
    action_id = args.action_id.strip()
    failure_code = args.failure_code.strip()
    if not request_id or not orchestration_id or not action_id:
        raise SystemExit("--request-id, --orchestration-id, and --action-id must be non-empty strings")
    if not is_attempt_failure_code(failure_code):
        raise SystemExit(
            f"Unknown attempt failure code: {failure_code}. "
            f"Use one of: {', '.join(ATTEMPT_FAILURE_CODES)}"
        )

    with workspace_lock(source_requests_lock_path(path), purpose="source request mutation"):
        records = load_requests(path)
        target = next((record for record in records if record.get("request_id") == request_id), None)
        if target is None:
            raise SystemExit(f"Unknown request id: {request_id} (no record in {relative_label(project_root, path)})")
        if target.get("status") == "fulfilled":
            # A fulfilled request has evidence; recording an attempt failure against it
            # would put the audit and the store in disagreement about what happened.
            raise SystemExit(
                f"Request already fulfilled: {request_id} was fulfilled by source "
                f"{target.get('source_id')}; a fulfilled request has no failed attempt to record."
            )
        attempt_order = contingent_order(
            require_in_order_request_mutation(project_root, config, request_id)
        )
        # A claim is a fulfilment the controller has not committed yet. It contradicts an
        # attempt failure exactly as a committed one does -- the request was answered, so
        # there is no failed attempt to record against it -- and it is refused in the same
        # words, so the two states classify as one recoverable code.
        if attempt_order is not None:
            claim = claimed_fulfilment(project_root, attempt_order, request_id)
            if claim is not None:
                raise SystemExit(
                    f"Request already fulfilled: {request_id} was fulfilled by source "
                    f"{claim.get('source_id')}; a fulfilled request has no failed attempt to record."
                )
        now = timestamp_utc()
        event: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "event_type": ATTEMPT_EVENT_TYPE,
            "event_id": generate_attempt_event_id(),
            "request_id": request_id,
            "orchestration_id": orchestration_id,
            "action_id": action_id,
            "failure_code": failure_code,
            "detail": bounded_attempt_detail(getattr(args, "detail", None)),
            "recorded_at": now,
        }
        append_attempt_event(audit_path, event)

    append_log_entry(
        project_root / "log.md",
        (
            f"## [{now.split('T', 1)[0]}] source-request | Recorded a failed acquisition attempt\n\n"
            f"- Request: `{request_id}` failed with `{failure_code}`.\n"
            f"- Action: `{action_id}` of orchestration `{orchestration_id}`.\n"
        ),
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "action": "record-attempt-failure",
        "recorded": True,
        "event": event,
        "request": target,
        "attempts_path": relative_label(project_root, audit_path),
    }


def run_plan_fetch(args: argparse.Namespace) -> dict[str, Any]:
    project_root = Path(args.project_root).expanduser().resolve()
    config = load_config(project_root)
    path = requests_path(project_root, config)
    records = load_requests(path)

    request_id = args.request_id.strip()
    if not request_id:
        raise SystemExit("--request-id must be a non-empty string")
    target = next((record for record in records if record.get("request_id") == request_id), None)
    if target is None:
        raise SystemExit(f"Unknown request id: {request_id} (no record in {relative_label(project_root, path)})")

    acquisition = acquisition_plan_context(config)
    plan_status, routes, warnings = plan_routes_for_request(target, acquisition)

    # Fold in explicitly selected discovery candidates. These are
    # authoritative — a reviewer picked them — so when present they supersede the
    # heuristic query routing for an unsupported/ambiguous request.
    selected = load_selected_candidates(project_root, config, request_id, args.candidate_id)
    candidate_routes = [
        candidate_acquisition_route(candidate, acquisition, request_id) for candidate in selected
    ]
    policy_facets = linked_policy_facets(project_root, config, request_id)
    policy_source = "coverage_manifest" if policy_facets else "request_min_trust_tier"
    fallback_min_trust_tier = request_min_trust_tier(target)
    policy_warnings = attach_policy_context_to_candidate_routes(
        candidate_routes,
        policy_facets,
        fallback_min_trust_tier,
        request_id,
    )
    warnings = list(warnings)
    if candidate_routes:
        # Selected candidate routes are the only executable acquisition plan.
        # Heuristic request-level routes intentionally lack candidate
        # provenance and must not remain as competing commands after review.
        routes = []
        if plan_status in ("unsupported", "ambiguous"):
            plan_status = "ready"
        # The "no provider-backed plan / use manual delivery" note is stale once
        # explicit candidate routes exist; drop it to avoid contradicting "ready".
        warnings = [warning for warning in warnings if warning != UNSUPPORTED_KIND_WARNING]
        if not acquisition.get("enabled"):
            warnings.append(ACQUISITION_DISABLED_WARNING)
        disabled = sorted(
            {route["provider"] for route in candidate_routes if route.get("provider_backed") and not route["allowed_by_config"]}
        )
        if acquisition.get("enabled") and disabled:
            warnings.append(PROVIDER_NOT_ALLOWLISTED_PREFIX + ", ".join(disabled))
    if policy_facets:
        min_trust_tier = strictest_min_trust_tier(policy_facets, fallback_min_trust_tier) or fallback_min_trust_tier
        warnings.extend(policy_warnings)
        warnings.extend(candidate_recommendation_warnings(selected))
    else:
        trust_warnings, min_trust_tier = candidate_trust_warnings(target, selected)
        warnings.extend(trust_warnings)
    warnings.extend(academic_candidate_warnings(selected))
    warnings = list(dict.fromkeys(warnings))  # de-duplicate, preserving order

    return {
        "schema_version": SCHEMA_VERSION,
        "action": "plan-fetch",
        "generated_at": timestamp_utc(),
        "request": target,
        "acquisition": acquisition,
        "plan_status": plan_status,
        "network_io_executed": False,
        "min_trust_tier": min_trust_tier,
        "policy_source": policy_source,
        "policy_facets": policy_facets,
        "selected_candidate_count": len(selected),
        "routing_basis": "selected_candidates" if candidate_routes else "request_heuristic",
        "routes": routes,
        "candidate_routes": candidate_routes,
        "warnings": warnings,
    }


def _argument_invalid(field: str, code: str = "REQUEST_ARGUMENT_INVALID") -> None:
    raise ScriptRefusal(code, "Source request arguments are invalid.", recoverable=False,
        details={"field": field}, remediation="Supply bounded strings, valid choices and explicit scope mappings.",
        exit_code=EXIT_INVALID)


def _argument_text(value: Any, field: str, maximum: int = 4096) -> str:
    if type(value) is not str or not value.strip() or len(value) > maximum or "\0" in value:
        _argument_invalid(field)
    return value


def _argument_list(value: Any, field: str, *, maximum: int = 4096) -> list[str] | None:
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or len(value) > MAX_PUBLIC_ITEMS:
        _argument_invalid(field)
    return [_argument_text(item, field, maximum) for item in value]


def _argument_scope(value: Any, field: str) -> list[str] | None:
    if value is None:
        return None
    if type(value) is not dict or len(value) > MAX_PUBLIC_ITEMS:
        _argument_invalid(field, "REQUEST_SCOPE_INVALID")
    pairs = []
    for key, item in value.items():
        key = _argument_text(key, field, 128)
        item = _argument_text(item, field)
        if "=" in key:
            _argument_invalid(field, "REQUEST_SCOPE_INVALID")
        pairs.append(key + "=" + item)
    # Preserve the canonical key, duplicate and whitespace rules.
    parse_scope_pairs(pairs)
    return pairs


def _public_arguments(project_root: str | Path, **fields: Any) -> SimpleNamespace:
    if not isinstance(project_root, (str, Path)) or not str(project_root) or "\0" in str(project_root):
        _argument_invalid("project_root")
    fields["project_root"] = str(project_root)
    try:
        raw = json.dumps(fields, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, UnicodeError, RecursionError):
        _argument_invalid("arguments")
    if len(raw) > MAX_PUBLIC_ARGUMENT_BYTES:
        _argument_invalid("arguments")
    return SimpleNamespace(**fields)


def _path_refused(field: str) -> None:
    raise ScriptRefusal("WORKSPACE_PATH_REFUSED", "The configured workspace path cannot be used.",
        exit_code=EXIT_INVALID, recoverable=False, details={"field": field, "reason": "configured_path_invalid"},
        remediation="Use ordinary workspace-relative paths without linked or escaped data, metadata or locks.")


def _checked_lock_paths(project_root: Path, lock_path: Path, field: str) -> None:
    for suffix in ("", ".holder.json", ".exclusive"):
        checked_path(project_root, lock_path.with_name(lock_path.name + suffix), field=field, kind="file")
    checked_path(project_root, lock_path.with_name(lock_path.name + ".exclusive.removal-guard"),
                 field=field, kind="directory")


def _checked_tree(project_root: Path, value: str | Path, field: str, *, bound_bytes: bool = False) -> None:
    root = checked_path(project_root, value, field=field, kind="directory")
    pending, count = [root], 0
    total = 0
    while pending:
        directory = pending.pop()
        checked_path(project_root, directory, field=field, kind="directory")
        # A concurrent writer may remove an entry after it is listed, such as a
        # renamed-away temporary file. A path that no longer exists cannot be a
        # link or an escape, so it is skipped rather than reported as an error.
        try:
            children = list(directory.iterdir())
        except FileNotFoundError:
            continue
        for child in children:
            count += 1
            if count > 4096:
                _path_refused(field)
            checked_path(project_root, child, field=field)
            if child.is_dir():
                pending.append(child)
            elif bound_bytes:
                try:
                    size = child.stat().st_size
                except FileNotFoundError:
                    continue
                total += size
                if size > 16 * 1024 * 1024 or total > 64 * 1024 * 1024:
                    _path_refused(field)


def _checked_records(path: Path, field: str, reader):
    if not path.exists():
        return []
    if path.stat().st_size > 8 * 1024 * 1024:
        _path_refused(field)
    records = list(reader())
    if len(records) > 4096:
        _path_refused(field)
    return records


def _checked_source_inputs(project_root: Path, config: dict[str, Any], source_ids: list[str] | None) -> None:
    sources = config.get("sources") if isinstance(config.get("sources"), dict) else {}
    try:
        normalized = project_root / validate_generated_sources_path(sources.get("normalized_dir", "sources/normalized"),
                                                                   "sources.normalized_dir")
    except (SystemExit, TypeError, ValueError):
        _path_refused("normalized_dir")
    checked_path(project_root, normalized, field="normalized_dir", kind="directory")
    if not source_ids:
        return
    selected = set(source_ids)
    for identifier in selected:
        stem = safe_source_id(identifier)
        checked_path(project_root, normalized / (stem + ".md"), field="normalized_record", kind="file")
        checked_path(project_root, normalized / (stem + STRUCTURED_VIEW_SUFFIX), field="normalized_sidecar", kind="file")
    records = _checked_records(manifest_path(project_root, config), "source_manifest",
                               lambda: iter_manifest_records(project_root, config))
    for record in records:
        if record.get("id") not in selected:
            continue
        raw_paths = record.get("raw_paths", [])
        if not isinstance(raw_paths, list) or len(raw_paths) > MAX_PUBLIC_ITEMS:
            _path_refused("source_inputs")
        for value in raw_paths:
            if type(value) is not str:
                _path_refused("source_inputs")
            checked_path(project_root, value, field="source_input")
            checked_path(project_root, value + ".provenance.yml", field="source_sidecar", kind="file")
        metadata = [record, record.get("metadata"), record.get("provenance")]
        additional = record.get("additional_provenance", [])
        if not isinstance(additional, list) or len(additional) > MAX_PUBLIC_ITEMS:
            _path_refused("source_metadata")
        metadata.extend(additional)
        for document in metadata:
            if not isinstance(document, dict):
                continue
            for key in ("normalized_path", "metadata_path", "sidecar_path", "record_path"):
                if key in document and document[key] is not None:
                    if type(document[key]) is not str:
                        _path_refused("source_metadata")
                    checked_path(project_root, document[key], field="source_metadata", kind="file")


def _checked_request_paths(project_root: Path, config: dict[str, Any], *, question_slugs: list[str] | None = None,
                           source_ids: list[str] | None = None) -> None:
    """Qualify actual configured paths for new APIs without altering CLI policy."""
    try:
        request_store = requests_path(project_root, config)
        source_manifest = manifest_path(project_root, config)
        coverage = coverage_dir_path(project_root, config)
        questions = questions_directory(project_root, config)
    except (SystemExit, ValueError, TypeError):
        _path_refused("configured_stores")
    checked_path(project_root, request_store, field="source_requests_path", kind="file")
    checked_path(project_root, source_manifest, field="manifest_path", kind="file")
    checked_path(project_root, coverage, field="coverage_dir", kind="directory")
    checked_path(project_root, questions, field="questions_dir", kind="directory")
    slugs = list(question_slugs or [])
    records = _checked_records(request_store, "source_requests", lambda: load_requests(request_store))
    for record in records:
        linked = record.get("question_slugs", [])
        if linked is None:
            continue
        if not isinstance(linked, list) or len(linked) > MAX_PUBLIC_ITEMS:
            _path_refused("question_links")
        if any(type(slug) is not str or SAFE_OUTPUT_ID_RE.fullmatch(slug.strip()) is None for slug in linked):
            _path_refused("question_links")
        slugs.extend(linked)
    for slug in dict.fromkeys(slugs):
        checked_path(project_root, questions / (slug.strip() + ".md"), field="question", kind="file")
    checked_path(project_root, project_root / "log.md", field="log", kind="file")
    _checked_lock_paths(project_root, source_requests_lock_path(request_store), "request_lock")
    _checked_lock_paths(project_root, project_root / ".locks/log.lock", "log_lock")
    for name in ("workspace-system.yml", ".evidence-wiki.yml", "domain-packs/.evidence-wiki-state.yml",
                 "domain-packs/.evidence-wiki-transaction.yml"):
        checked_path(project_root, name, field="workspace_metadata", kind="file")
    _checked_tree(project_root, "runs", "control_tree")
    _checked_source_inputs(project_root, config, source_ids)


def _checked_request_config(project_root: str | Path, *, question_slugs: list[str] | None = None,
                            source_ids: list[str] | None = None) -> tuple[Path, dict[str, Any]]:
    supplied = Path(project_root).expanduser().absolute()
    root = checked_path(supplied, supplied, field="project_root", kind="directory")
    checked_path(root, "research.yml", field="research_config", kind="file")
    config = load_config(root)
    _checked_request_paths(root, config, question_slugs=question_slugs, source_ids=source_ids)
    return root, config


def _public_seam(*, write: bool):
    def decorate(operation):
        @wraps(operation)
        def call(*args, **kwargs):
            try:
                return operation(*args, **kwargs)
            except (DelegationGateError, RequestKindError, RequestScopeError) as exc:
                raise ScriptRefusal(exc.error_code, exc.message, remediation=exc.remediation,
                                    details=exc.details, exit_code=EXIT_INVALID) from exc
            except LockUnavailableError as exc:
                raise ScriptRefusal(exc.error_code, str(exc), details=exc.details,
                                    exit_code=EXIT_INVALID) from exc
            except SystemExit as exc:
                raise ScriptRefusal.from_system_exit(exc, exit_code=EXIT_INVALID) from exc
            except OSError:
                code = "REQUEST_MUTATION_UNCERTAIN" if write else "REQUEST_INPUT_UNREADABLE"
                details = {"commit_outcome": "unknown"} if write else {}
                raise ScriptRefusal(code, "Source request operation did not return a complete result.",
                    recoverable=False, details=details, exit_code=EXIT_INVALID,
                    remediation="Inspect current request state before retrying; preserve retained owner records.") from None
        return call
    return decorate


@_public_seam(write=True)
def run_add_request(project_root: str | Path, *, kind: str, query_or_identifier: str, rationale: str,
                    priority: str = "medium", question_slugs: list[str] | None = None,
                    scope: dict[str, str] | None = None) -> dict[str, Any]:
    """Record one request through the canonical engine, without parser or rendering."""
    if type(priority) is not str or priority not in REQUEST_PRIORITIES:
        _argument_invalid("priority", "REQUEST_PRIORITY_INVALID")
    slugs = _argument_list(question_slugs, "question_slugs", maximum=128)
    if any(SAFE_OUTPUT_ID_RE.fullmatch(value.strip()) is None for value in slugs or []):
        _argument_invalid("question_slugs")
    arguments = _public_arguments(project_root, kind=_argument_text(kind, "kind", 256),
        query_or_identifier=_argument_text(query_or_identifier, "query_or_identifier"),
        rationale=_argument_text(rationale, "rationale"), priority=priority, question_slugs=slugs,
        scope=_argument_scope(scope, "scope"))
    root, config = _checked_request_config(project_root, question_slugs=slugs)
    arguments.project_root = str(root)
    return run_add(arguments, _config=config)


@_public_seam(write=False)
def run_list_requests(project_root: str | Path, *, statuses: list[str] | None = None,
                      kinds: list[str] | None = None, scope: dict[str, str] | None = None) -> dict[str, Any]:
    """List requests with the same kind registry and scope matcher as the CLI."""
    selected = _argument_list(statuses, "statuses", maximum=32)
    if any(value not in REQUEST_STATUSES for value in selected or []):
        _argument_invalid("statuses", "REQUEST_STATUS_INVALID")
    arguments = _public_arguments(project_root, status=selected,
        kind=_argument_list(kinds, "kinds", maximum=256), scope=_argument_scope(scope, "scope"))
    root, config = _checked_request_config(project_root)
    arguments.project_root = str(root)
    return run_list(arguments, _config=config)


@_public_seam(write=True)
def run_link_request(project_root: str | Path, *, request_id: str, question_slugs: list[str],
                     scope: dict[str, str] | None = None, _before_write=None) -> dict[str, Any]:
    """Link an existing open request with exactly unchanged declared scope."""
    arguments = _public_arguments(project_root,
        request_id=_argument_text(request_id, "request_id", 128),
        question_slugs=_argument_list(question_slugs, "question_slugs", maximum=128),
        scope=_argument_scope(scope, "scope"))
    root, config = _checked_request_config(project_root, question_slugs=question_slugs)
    path = requests_path(root, config)
    slugs = validate_question_slugs(root, config, question_slugs)
    if not slugs:
        _argument_invalid("question_slugs")
    declared = parse_scope_pairs(arguments.scope)
    with workspace_lock(source_requests_lock_path(path), purpose="source request mutation"):
        records = load_requests(path)
        target = next((row for row in records if row.get("request_id") == request_id), None)
        if target is None or target.get("status") != "open":
            raise SystemExit("Request linking requires an existing open request.")
        if normalize_scope(target.get("scope")) != declared:
            raise SystemExit("Request link scope must equal the retained declared scope.")
        require_in_order_request_mutation(root, config, request_id)
        missing = [slug for slug in slugs if slug not in (target.get("question_slugs") or [])]
        if missing and live_pending_orders(root):
            raise SystemExit("Existing request links are frozen by an active managed session.")
        if _before_write is not None:
            _before_write()
        if not missing:
            return {"schema_version": SCHEMA_VERSION, "action": "link", "updated": False,
                "request": target, "requests_path": relative_label(root, path)}
        now = timestamp_utc()
        target["question_slugs"] = list(dict.fromkeys([*(target.get("question_slugs") or []), *missing]))
        target["updated_at"] = now
        _write_requests_unlocked(path, records)
    append_log_entry(root / "log.md", f"## [{now.split('T', 1)[0]}] source-request | Linked source request\n\n"
        f"- Request: `{request_id}`\n- Questions: {', '.join(missing)}.\n")
    return {"schema_version": SCHEMA_VERSION, "action": "link", "updated": True,
        "request": target, "requests_path": relative_label(root, path)}


@_public_seam(write=True)
def run_fulfill_current_request(project_root: str | Path, *, request_id: str, source_id: str,
                                match_scope: dict[str, str] | None = None, _before_write=None) -> dict[str, Any]:
    """Own authenticated current-use bookkeeping through the complete native commit."""
    arguments = _public_arguments(project_root,
        request_id=_argument_text(request_id, "request_id", 128),
        source_id=_argument_text(source_id, "source_id", 512),
        match_scope=_argument_scope(match_scope, "match_scope"), require_scope=True)
    root, config = _checked_request_config(project_root, source_ids=[source_id])
    arguments.project_root, arguments._before_write = str(root), _before_write
    normalized_path = normalized_relative(config, source_id)
    original = read_workspace_file(root, normalized_path)
    metadata, _body, error = split_record(original.decode("utf-8"))
    if error or metadata is None:
        raise SystemExit("Current fulfillment requires a valid normalized record.")
    manifest = next((row for row in iter_manifest_records(root, config) if row.get("id") == source_id), None)
    if manifest is None:
        raise SystemExit("Current fulfillment requires a manifest source.")
    with current_view(root, config) as view:
        def require_current():
            view.revalidate(root, config)
            if read_workspace_file(root, normalized_path) != original:
                raise SystemExit("Current fulfillment source changed before bookkeeping.")
            decision = source_decision(root, config, source_id, [manifest, metadata], view=view,
                normalized=original, uses=["retrieval"], purpose="research")
            if decision.get("eligible") is not True or decision.get("complete") is not True:
                raise SystemExit("Current fulfillment source permission is unavailable.")
        require_current()
        return run_fulfill(arguments, _config=config, _current_use=require_current)


@_public_seam(write=True)
def run_fulfill_request(project_root: str | Path, *, request_id: str, source_id: str,
                        match_scope: dict[str, str] | None = None, require_scope: bool = False,
                        _before_write=None) -> dict[str, Any]:
    """Preserve canonical scope checks, locking and delegated contingent claims."""
    if type(require_scope) is not bool:
        _argument_invalid("require_scope")
    arguments = _public_arguments(project_root,
        request_id=_argument_text(request_id, "request_id", 256), source_id=_argument_text(source_id, "source_id", 512),
        match_scope=_argument_scope(match_scope, "match_scope"), require_scope=require_scope)
    root, config = _checked_request_config(project_root, source_ids=[arguments.source_id.strip()])
    arguments.project_root = str(root)
    arguments._before_write = _before_write
    return run_fulfill(arguments, _config=config)


def render_text_report(report: dict[str, Any]) -> str:
    if report.get("action") == "add":
        if report["created"]:
            lines = ["Recorded source request:", f"  {request_summary(report['request'])}"]
        elif report.get("updated"):
            lines = ["Linked additional questions to the existing open request:", f"  {request_summary(report['request'])}"]
        else:
            lines = [
                f"Duplicate of open request {report['duplicate_of']}; nothing recorded:",
                f"  {request_summary(report['request'])}",
            ]
        return "\n".join(lines) + "\n"
    if report.get("action") == "fulfill":
        verb = "Fulfilled" if report["updated"] else "Already fulfilled (no-op)"
        if report.get("contingent"):
            # The durable record still reads `open`; the summary below is the projection
            # the controller will commit, not what the store says right now.
            verb = f"{verb} (claimed, pending acceptance)"
        return f"{verb}:\n  {request_summary(report['request'])}\n"
    if report.get("action") == "record-attempt-failure":
        event = report["event"]
        lines = [
            f"Recorded attempt failure {event['failure_code']}:",
            f"  {request_summary(report['request'])}",
            f"  Action: {event['action_id']} of orchestration {event['orchestration_id']}",
        ]
        if event.get("detail"):
            lines.append(f"  Detail: {event['detail']}")
        lines.append(f"  Audit: {report['attempts_path']}")
        return "\n".join(lines) + "\n"
    if report.get("action") == "plan-fetch":
        lines = [
            f"Fetch plan for {report['request'].get('request_id', '?')}: {report['plan_status']}",
            f"Network I/O executed: {str(report['network_io_executed']).lower()}",
        ]
        if report["routes"]:
            lines.append("")
            lines.extend(f"- {route['provider']} {route['route']}: {route['command']}" for route in report["routes"])
        candidate_routes = report.get("candidate_routes") or []
        if candidate_routes:
            lines.append("")
            lines.append(f"Selected candidates ({report.get('selected_candidate_count', len(candidate_routes))}):")
            for route in candidate_routes:
                if route["provider"] == "manual":
                    target = route.get("manual_delivery", {}).get("target_root", "raw/")
                    detail = f"manual delivery to {target} <- {route['url']}"
                else:
                    detail = route["command"]
                lines.append(f"- [{route['trust_tier']}] {route['candidate_id']} ({route['provider']} {route['route']}): {detail}")
        if report["warnings"]:
            lines.append("")
            lines.extend(f"Warning: {warning}" for warning in report["warnings"])
        return "\n".join(lines).rstrip() + "\n"
    counts = report["counts"]
    lines = [
        "Source Requests",
        "===============",
        f"File: {report['requests_path']}",
        f"Total: {counts['total']} (open: {counts.get('open', 0)}, fulfilled: {counts.get('fulfilled', 0)})",
    ]
    if report["requests"]:
        lines.append("")
        lines.extend(f"- {request_summary(record)}" for record in report["requests"])
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    json_mode = json_mode_requested(argv, default_json=args.format == "json")
    try:
        if args.command == "add":
            report = run_add(args)
        elif args.command == "list":
            report = run_list(args)
        elif args.command == "fulfill":
            report = run_fulfill(args)
        elif args.command == "record-attempt-failure":
            report = run_record_attempt_failure(args)
        else:
            report = run_plan_fetch(args)
    except (DelegationGateError, RequestKindError, RequestScopeError) as exc:
        emit_error(
            exc.message,
            json_mode=json_mode,
            error_code=exc.error_code,
            remediation=exc.remediation,
            details=exc.details,
        )
        return EXIT_INVALID
    except LockUnavailableError as exc:
        emit_error(str(exc), json_mode=json_mode, error_code=exc.error_code, details=exc.details)
        return EXIT_INVALID
    except ScriptRefusal as refusal:
        return emit_refusal(refusal, json_mode=json_mode)
    except SystemExit as exc:
        return handle_system_exit(exc, json_mode=json_mode, default_exit_code=EXIT_INVALID)
    if args.format == "json":
        print(json.dumps(report, indent=2, sort_keys=False))
    else:
        sys.stdout.write(render_text_report(report))
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
