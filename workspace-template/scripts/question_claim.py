#!/usr/bin/env python3
"""Claim and release question task records for unattended research runs.

Multiple research agents can work one backlog. A claim marks a question
``in_progress`` with ``claimed_by`` (agent identifier) and ``claimed_at``
(quoted ISO 8601 UTC timestamp) so a second agent never duplicates the work
and an orchestrator can audit who holds what. ``question_status.py
--format json`` exposes both fields per question.

Subcommands:

- ``claim --slug SLUG --agent-id ID``: transition ``open`` to ``in_progress``
  and write the claim fields atomically (write-temp-rename under a stable
  per-question workspace lock). Re-claiming a question already held by the
  same agent is an idempotent no-op. A question held by another agent is
  refused with exit 3 and a machine-readable refusal naming the holder.
- ``claim --slug SLUG --agent-id ID --steal --if-older-than HOURS``:
  orchestrator-mediated stale-claim recovery. Transfers the claim only when
  the existing claim is older than HOURS (or its timestamp is unparseable).
  Stealing is never automatic; both flags must be explicit.
- ``release --slug SLUG --agent-id ID``: transition ``in_progress`` back to
  ``open`` and clear the claim fields. Releasing a question claimed by
  another agent is refused with exit 3. Releasing an already-open question
  is an idempotent no-op.

Resolution to ``answered``/``blocked``/``deferred``/``rejected`` is handled by
``question_resolve.py`` under the same stable per-question lock. This script
only manages the claim lifecycle between ``open`` and ``in_progress``.

Exit codes:

- ``0``: transition applied or idempotent no-op.
- ``2``: invalid usage, unknown slug, non-question page, unreadable
  workspace, or a status that cannot be claimed/released.
- ``3``: claim conflict (held by another agent, or stale-steal threshold not
  met).
"""

from __future__ import annotations

import os

# Refuse before importing any sibling module, which would write its bytecode into the workspace.
if os.name == "nt":
    raise SystemExit(
        "refused (PLATFORM_UNSUPPORTED): EvidenceWiki runs on Linux and macOS; native Windows is not supported."
    )

import argparse
import json
import math
import sys
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from typing import Any

try:
    import yaml
except ImportError as exc:  # pragma: no cover - environment guard
    raise SystemExit("PyYAML is required to manage question claims") from exc


SCHEMA_VERSION = "1.0"
EXIT_OK = 0
EXIT_INVALID = 2
EXIT_CONFLICT = 3
LOG_HEADER = "# Research Wiki Activity Log\n\n"

_SIBLING_CACHE: dict[str, ModuleType] = {}
_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))
from _script_errors import ScriptRefusal, emit_refusal, json_mode_requested
from _workspace_locks import LockUnavailableError, workspace_lock
from _workspace_module_loader import load_workspace_module
from _yaml_safe import _LOADER_FAILURES, _failure_text


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Claim and release question task records for multi-agent research runs.",
    )
    parser.add_argument(
        "--project-root",
        default=".",
        help="Research workspace root containing research.yml. Defaults to current directory.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    claim_parser = subparsers.add_parser("claim", help="Claim an open question (open -> in_progress).")
    claim_parser.add_argument("--slug", required=True, help="Question page slug (file name without .md).")
    claim_parser.add_argument("--agent-id", required=True, help="Identifier of the claiming agent.")
    claim_parser.add_argument(
        "--steal",
        action="store_true",
        help="Take over a stale claim held by another agent. Requires --if-older-than.",
    )
    claim_parser.add_argument(
        "--if-older-than",
        type=float,
        default=None,
        metavar="HOURS",
        help="With --steal: only transfer claims older than this many hours.",
    )
    claim_parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Report format. Defaults to text.",
    )

    release_parser = subparsers.add_parser("release", help="Release a claim (in_progress -> open).")
    release_parser.add_argument("--slug", required=True, help="Question page slug (file name without .md).")
    release_parser.add_argument("--agent-id", required=True, help="Identifier of the releasing agent.")
    release_parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Report format. Defaults to text.",
    )
    return parser.parse_args(argv)


def load_sibling_module(stem: str) -> ModuleType:
    """Load a sibling workspace script as a module so its logic is reused directly."""
    if stem not in _SIBLING_CACHE:
        _SIBLING_CACHE[stem] = load_workspace_module(_SCRIPT_DIR, stem)
    return _SIBLING_CACHE[stem]


class ClaimError(ScriptRefusal):
    """A refused transition with a machine-readable error code.

    Every helper in this file raises this, and two callers consume it: ``main``,
    which renders it as the error envelope on stderr, and the ``run_claim`` /
    ``run_release`` seams, which let it reach an embedding host as an exception.
    Subclassing the shared refusal is what makes those one thing rather than two —
    the seam does not translate, it just lets the raise through.

    The positional signature stays ``(exit_code, error_code, message)`` because
    roughly fifteen raise sites here and the helpers ``question_resolve.py`` and
    ``verify_quotes.py`` call use it. ``details`` and ``remediation`` are new and
    default to ``None``, which is exactly what ``error_envelope`` was already
    given for both: a raise site that names neither produces the same envelope
    bytes it always did, and only the seam — which knows the action, slug, and
    agent id a bare helper cannot — fills ``details`` in.
    """

    def __init__(
        self,
        exit_code: int,
        error_code: str,
        message: str,
        *,
        recoverable: bool | None = None,
        remediation: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            error_code,
            message,
            exit_code=exit_code,
            recoverable=recoverable,
            remediation=remediation,
            details=details,
        )


def compared_name(name: str) -> str:
    """The name of a person or agent as it is compared: without its case, letter width and number of blanks.

    It keeps an agent from accepting its own work under a name that only looks different by chance. A name proves
    nothing, and other look-alikes stay different.
    """
    return " ".join(unicodedata.normalize("NFKC", name).casefold().split())


def timestamp_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_timestamp(value: Any) -> datetime | None:
    """Parse a claimed_at value (quoted string or YAML-parsed datetime) to aware UTC."""
    if hasattr(value, "isoformat") and not isinstance(value, str):
        text = str(value.isoformat())
    elif isinstance(value, str) and value.strip():
        text = value.strip()
    else:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError):  # in UTC a time can fall outside the years 1 to 9999
        return None


def claim_age_hours(claimed_at: Any) -> float | None:
    parsed = parse_timestamp(claimed_at)
    if parsed is None:
        return None
    return (datetime.now(timezone.utc) - parsed).total_seconds() / 3600


def split_frontmatter_lines(text: str) -> tuple[list[str], list[str], list[str]] | None:
    """Split page text into (frontmatter lines, opening fence, rest) preserving bytes.

    Returns None when the page has no well-formed frontmatter block.
    """
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    closing = next((index for index in range(1, len(lines)) if lines[index].strip() == "---"), None)
    if closing is None:
        return None
    return lines[1:closing], lines[: 1], lines[closing:]


def frontmatter_mapping(frontmatter_lines: list[str]) -> dict[str, Any]:
    try:
        data = yaml.safe_load("\n".join(frontmatter_lines)) or {}
    except _LOADER_FAILURES as exc:
        raise ClaimError(EXIT_INVALID, "PAGE_INVALID", f"question page has invalid frontmatter YAML: {_failure_text(exc)}") from exc
    if not isinstance(data, dict):
        raise ClaimError(EXIT_INVALID, "PAGE_INVALID", "question page frontmatter must be a mapping")
    return data


def render_scalar(value: str, quote: bool) -> str:
    """Render a frontmatter scalar that reloads as the string it was given.

    ``claimed_by`` carries ``--agent-id`` verbatim, so this is host input on the first
    write of a question's lifecycle. Emitting it raw let an id retype itself on the way
    back (``007`` to an int, ``true`` to a bool, ``null`` to None, padding silently
    stripped) and, for an id starting with ``-`` or containing ``: ``, made the page stop
    being YAML at all — which strands the question, since the release path has to read the
    page it can no longer parse. Interpolating into ``"..."`` was no safer: it escapes
    nothing, so an id containing a quote or backslash breaks the same way.

    ``question_resolve.py`` states the same property for the fields it writes; both ask
    the loader rather than predicting it, so neither can drift from YAML's actual rules.
    """
    if not value:
        return '""'
    if not quote:
        try:
            if yaml.safe_load(f"probe: {value}") == {"probe": value}:
                return value
        except _LOADER_FAILURES:
            pass
    # `ensure_ascii=False`: a double-quoted YAML scalar carries literal UTF-8, so escaping
    # it would only make the page harder for the human who opens it.
    return json.dumps(value, ensure_ascii=False)


def set_frontmatter_field(lines: list[str], key: str, rendered_value: str) -> list[str]:
    """Replace a top-level scalar field line, or append it, preserving all other lines."""
    prefix = f"{key}:"
    for index, line in enumerate(lines):
        if line.startswith(prefix):
            lines = list(lines)
            lines[index] = f"{key}: {rendered_value}"
            return lines
    return [*lines, f"{key}: {rendered_value}"]


def remove_frontmatter_field(lines: list[str], key: str) -> list[str]:
    prefix = f"{key}:"
    return [line for line in lines if not line.startswith(prefix)]


def apply_frontmatter_edits(
    text: str,
    set_fields: dict[str, tuple[str, bool]],
    remove_fields: tuple[str, ...] = (),
) -> str:
    parts = split_frontmatter_lines(text)
    if parts is None:
        raise ClaimError(EXIT_INVALID, "PAGE_INVALID", "question page has no frontmatter block")
    frontmatter_lines, opening, rest = parts
    for key in remove_fields:
        frontmatter_lines = remove_frontmatter_field(frontmatter_lines, key)
    for key, (value, quote) in set_fields.items():
        frontmatter_lines = set_frontmatter_field(frontmatter_lines, key, render_scalar(value, quote))
    return "\n".join([*opening, *frontmatter_lines, *rest])


def write_page_atomic(path: Path, content: str) -> None:
    # Unique temp name so concurrent writers cannot steal each other's temp file;
    # the final rename stays atomic on POSIX (same filesystem).
    tmp_path = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with tmp_path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            try:
                os.fsync(handle.fileno())
            except OSError:  # pragma: no cover - fsync can be unavailable on unusual filesystems
                pass
        tmp_path.replace(path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:  # pragma: no cover - best effort cleanup
                pass


def append_log_entry(log_path: Path, entry: str) -> None:
    """Append a rendered log entry under the shared workspace lock."""
    lock_path = log_path.parent / ".locks" / "log.lock"
    with workspace_lock(lock_path, purpose="activity log append"):
        with log_path.open("a+", encoding="utf-8") as handle:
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


def question_page_path(project_root: Path, slug: str) -> Path:
    question_status = load_sibling_module("question_status")
    config = question_status.load_config(project_root)
    questions_dir = question_status.questions_directory(project_root, config)
    clean_slug = slug.strip()
    if not clean_slug or "/" in clean_slug or "\\" in clean_slug or clean_slug.startswith("."):
        raise ClaimError(EXIT_INVALID, "SLUG_INVALID", f"invalid question slug: {slug}")
    path = questions_dir / f"{clean_slug}.md"
    if not path.is_file():
        try:
            label = questions_dir.relative_to(project_root).as_posix()
        except ValueError:
            label = questions_dir.as_posix()
        raise ClaimError(EXIT_INVALID, "SLUG_UNKNOWN", f"unknown question slug: {clean_slug} (no page under {label}/)")
    return path


def question_lock_path(page_path: Path) -> Path:
    return page_path.parent / ".locks" / f"{page_path.stem}.lock"


def question_lock(page_path: Path):
    """Hold a stable per-question lock that survives page temp-file replacement."""
    lock_path = question_lock_path(page_path)
    return workspace_lock(lock_path, purpose=f"question mutation {page_path.stem}")


def holder_block(frontmatter: dict[str, Any]) -> dict[str, Any]:
    claimed_by = frontmatter.get("claimed_by")
    claimed_at = frontmatter.get("claimed_at")
    parsed = parse_timestamp(claimed_at)
    return {
        "claimed_by": claimed_by if isinstance(claimed_by, str) and claimed_by.strip() else None,
        "claimed_at": parsed.strftime("%Y-%m-%dT%H:%M:%SZ") if parsed else None,
    }


def transition_claim(page_path: Path, agent_id: str, steal: bool, if_older_than: float | None) -> dict[str, Any]:
    """Apply the claim transition under a stable workspace lock for this question."""
    if if_older_than is not None and (not math.isfinite(float(if_older_than)) or if_older_than <= 0):
        raise ClaimError(EXIT_INVALID, "VALUE_INVALID", "Claim recovery requires a finite positive age threshold.")
    with question_lock(page_path):
        text = page_path.read_text(encoding="utf-8")
        parts = split_frontmatter_lines(text)
        if parts is None:
            raise ClaimError(EXIT_INVALID, "PAGE_INVALID", "question page has no frontmatter block")
        frontmatter = frontmatter_mapping(parts[0])
        if frontmatter.get("type") != "question":
            raise ClaimError(EXIT_INVALID, "PAGE_INVALID", "page is not a question task record")
        status = frontmatter.get("status")
        holder = holder_block(frontmatter)

        if status == "in_progress":
            if holder["claimed_by"] == agent_id:
                return {"applied": False, "outcome": "already_claimed_by_agent", "holder": holder}
            age = claim_age_hours(frontmatter.get("claimed_at"))
            if not steal:
                raise ClaimError(
                    EXIT_CONFLICT,
                    "CLAIM_HELD",
                    f"question is already claimed by {holder['claimed_by'] or '<unrecorded agent>'} "
                    f"(claimed_at: {holder['claimed_at'] or 'unrecorded'})",
                )
            if if_older_than is None:
                raise ClaimError(EXIT_INVALID, "STEAL_THRESHOLD_REQUIRED", "--steal requires --if-older-than HOURS")
            if age is None:
                raise ClaimError(EXIT_CONFLICT, "CLAIM_NOT_STALE", "Claim age is unknown; inspect and restore its ownership record.")
            if age < if_older_than:
                raise ClaimError(
                    EXIT_CONFLICT,
                    "CLAIM_NOT_STALE",
                    f"claim held by {holder['claimed_by'] or '<unrecorded agent>'} is {age:.1f}h old; "
                    f"refusing to steal before {if_older_than:g}h",
                )
            outcome = "stolen"
        elif status == "open":
            if steal:
                raise ClaimError(EXIT_INVALID, "STEAL_NOT_APPLICABLE", "--steal applies only to in_progress questions")
            outcome = "claimed"
        else:
            raise ClaimError(
                EXIT_INVALID,
                "STATUS_NOT_CLAIMABLE",
                f"cannot claim a question with status '{status}'; only open (or stale in_progress with --steal)",
            )

        now = timestamp_utc()
        updated = apply_frontmatter_edits(
            text,
            {
                "status": ("in_progress", False),
                "claimed_by": (agent_id, False),
                "claimed_at": (now, True),
                "updated": (now.split("T", 1)[0], False),
            },
        )
        write_page_atomic(page_path, updated)
        return {
            "applied": True,
            "outcome": outcome,
            "previous_holder": holder if outcome == "stolen" else None,
            "holder": {"claimed_by": agent_id, "claimed_at": now},
        }


def transition_release(page_path: Path, agent_id: str) -> dict[str, Any]:
    """Apply the release transition under a stable workspace lock for this question."""
    with question_lock(page_path):
        text = page_path.read_text(encoding="utf-8")
        parts = split_frontmatter_lines(text)
        if parts is None:
            raise ClaimError(EXIT_INVALID, "PAGE_INVALID", "question page has no frontmatter block")
        frontmatter = frontmatter_mapping(parts[0])
        if frontmatter.get("type") != "question":
            raise ClaimError(EXIT_INVALID, "PAGE_INVALID", "page is not a question task record")
        status = frontmatter.get("status")
        holder = holder_block(frontmatter)

        if status == "open" and holder["claimed_by"] is None:
            return {"applied": False, "outcome": "already_open", "holder": holder}
        if status != "in_progress" and status != "open":
            raise ClaimError(
                EXIT_INVALID,
                "STATUS_NOT_RELEASABLE",
                f"cannot release a question with status '{status}'; only in_progress claims are releasable",
            )
        if holder["claimed_by"] is not None and holder["claimed_by"] != agent_id:
            raise ClaimError(
                EXIT_CONFLICT,
                "CLAIM_HELD",
                f"claim is held by {holder['claimed_by']}; agents never downgrade others' claims. "
                "Use claim --steal --if-older-than for orchestrator-mediated recovery.",
            )

        updated = apply_frontmatter_edits(
            text,
            {
                "status": ("open", False),
                "updated": (timestamp_utc().split("T", 1)[0], False),
            },
            remove_fields=("claimed_by", "claimed_at"),
        )
        write_page_atomic(page_path, updated)
        return {"applied": True, "outcome": "released", "previous_holder": holder, "holder": None}


def render_log(action: str, slug: str, agent_id: str, outcome: str) -> str:
    date_text = datetime.now(timezone.utc).date().isoformat()
    return (
        f"## [{date_text}] claim | Question {action}\n\n"
        f"- Question: `{slug}` ({outcome}).\n"
        f"- Agent: {agent_id}.\n"
    )


def build_report(action: str, slug: str, agent_id: str, result: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "action": action,
        "ok": True,
        "slug": slug,
        "agent_id": agent_id,
        "applied": result["applied"],
        "outcome": result["outcome"],
        "holder": result.get("holder"),
        "previous_holder": result.get("previous_holder"),
    }


def render_text_report(report: dict[str, Any]) -> str:
    holder = report.get("holder")
    holder_text = f" (held by {holder['claimed_by']} since {holder['claimed_at']})" if holder else ""
    return f"{report['outcome']}: {report['slug']}{holder_text}\n"


def resolved_project_root(value: str | Path) -> Path:
    """Resolve a caller-supplied project root the way this command always has."""
    return Path(value).expanduser().resolve()


def _run_transition(
    project_root: str | Path,
    action: str,
    slug: str,
    agent_id: str,
    *,
    steal: bool = False,
    if_older_than: float | None = None,
) -> dict[str, Any]:
    """Apply one claim-lifecycle transition and return the report ``main`` prints.

    ``run_claim`` and ``run_release`` are the two seams a host calls; this is the
    body they share, because the two verbs differ only in which transition runs
    and which flags are meaningful.

    The ``log.md`` append is deliberately *inside* this function, exactly where
    ``main`` used to perform it: after the page is written and before the report
    is built. A claim is a workspace mutation, and the audit entry is part of the
    mutation rather than part of printing it. Were the append left in ``main``, a
    host calling this seam would move a question between agents and leave no
    trace of it in the one file this package exists to keep honest, while the CLI
    doing the identical thing wrote the entry — the audit log would then depend on
    which door the caller came through. It must not.

    ``result["applied"]`` still guards the append, so an idempotent no-op (a
    re-claim by the holder, a release of an already-open question) writes nothing,
    just as before.
    """
    root = resolved_project_root(project_root)
    slug = slug.strip()
    agent_id = agent_id.strip()
    try:
        if not agent_id:
            raise ClaimError(EXIT_INVALID, "AGENT_ID_INVALID", "--agent-id must be a non-empty string")
        if action == "claim" and if_older_than is not None and not steal:
            raise ClaimError(EXIT_INVALID, "STEAL_FLAG_REQUIRED", "--if-older-than requires --steal")
        page_path = question_page_path(root, slug)
        if action == "claim":
            result = transition_claim(page_path, agent_id, steal, if_older_than)
        else:
            result = transition_release(page_path, agent_id)
    except ClaimError as error:
        # A helper raising this cannot know which verb it was called under, so the
        # operation it belongs to is stamped here. This is the same detail block
        # `main` used to attach while rendering; anything a raise site named itself
        # is kept, so a future coded refusal can carry its own detail without
        # having to know that the seam also stamps one.
        error.details = {"action": action, "slug": slug, "agent_id": agent_id, **(error.details or {})}
        raise
    except LockUnavailableError as error:
        raise ScriptRefusal(
            error.error_code,
            str(error),
            exit_code=EXIT_INVALID,
            details=error.details,
        ) from error
    except SystemExit as exc:
        # An unreadable workspace reaches here as SystemExit(str); from_system_exit
        # re-raises anything else untouched.
        raise ScriptRefusal.from_system_exit(exc, exit_code=EXIT_INVALID) from exc

    if result["applied"]:
        append_log_entry(root / "log.md", render_log(action, slug, agent_id, result["outcome"]))
    return build_report(action, slug, agent_id, result)


def run_claim(
    project_root: str | Path,
    *,
    slug: str,
    agent_id: str,
    steal: bool = False,
    if_older_than: float | None = None,
) -> dict[str, Any]:
    """Claim a question (``open`` -> ``in_progress``), returning the CLI's JSON report.

    Keyword arguments mirror the ``claim`` subcommand's flags one for one.
    Refusals are raised as ``ScriptRefusal`` (here always a ``ClaimError``, which
    is one) instead of printed, so the caller decides how to render them;
    ``tests/test_seam_conformance.py`` holds this and the CLI to each other.
    """
    return _run_transition(
        project_root,
        "claim",
        slug,
        agent_id,
        steal=steal,
        if_older_than=if_older_than,
    )


def run_release(project_root: str | Path, *, slug: str, agent_id: str) -> dict[str, Any]:
    """Release a claim (``in_progress`` -> ``open``), returning the CLI's JSON report."""
    return _run_transition(project_root, "release", slug, agent_id)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    json_mode = json_mode_requested(argv, default_json=args.format == "json")
    try:
        if args.command == "claim":
            report = run_claim(
                args.project_root,
                slug=args.slug,
                agent_id=args.agent_id,
                steal=args.steal,
                if_older_than=args.if_older_than,
            )
        else:
            report = run_release(args.project_root, slug=args.slug, agent_id=args.agent_id)
    except ScriptRefusal as refusal:
        return emit_refusal(refusal, json_mode=json_mode)

    if args.format == "json":
        print(json.dumps(report, indent=2, sort_keys=False))
    else:
        sys.stdout.write(render_text_report(report))
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
