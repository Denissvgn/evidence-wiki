#!/usr/bin/env python3
"""Look up in Crossref whether the sources of a workspace were retracted, and report what is stored.

Without ``--live`` the command reads ``sources/retractions.jsonl`` and sends nothing. With ``--live`` it asks
``api.crossref.org`` about each source that has a DOI, and only the DOI leaves the machine. Both need
``integrations.retractions.enabled``; ``--live`` also needs ``allow_network``.
"""

from __future__ import annotations

import os

# Refuse before importing any sibling module, which would write its bytecode into the workspace.
if os.name == "nt":
    raise SystemExit(
        "refused (PLATFORM_UNSUPPORTED): EvidenceWiki runs on Linux and macOS; native Windows is not supported."
    )

import argparse
import http.client
import json
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

SCHEMA_VERSION = "1.0"
EXIT_OK = 0
EXIT_FLAGGED = 1
EXIT_INVALID = 2
HOST = "api.crossref.org"
USER_AGENT = "evidence-wiki"
MAX_ANSWER_BYTES = 8 * 1024 * 1024
TIMEOUT_SECONDS = 30.0
SECONDS_BETWEEN_REQUESTS = 1.0

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from _workspace_module_loader import load_workspace_module

_script_errors = load_workspace_module(_SCRIPT_DIR, "_script_errors")
emit_error = _script_errors.emit_error
handle_system_exit = _script_errors.handle_system_exit
json_mode_requested = _script_errors.json_mode_requested
retractions = load_workspace_module(_SCRIPT_DIR, "_retractions")
transport = load_workspace_module(_SCRIPT_DIR, "_acquisition_transport")
_locks = load_workspace_module(_SCRIPT_DIR, "_workspace_locks")


class Refusal(Exception):
    def __init__(self, error_code: str, message: str, remediation: str) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.remediation = remediation


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check the sources of a workspace for retraction notices.")
    parser.add_argument("--project-root", default=".", help="Workspace root containing research.yml.")
    parser.add_argument("--format", choices=("json",), default="json", help="Report format. Defaults to json.")
    parser.add_argument("--source-id", action="append", default=None, help="Limit to one source id. Repeatable.")
    parser.add_argument("--live", action="store_true", help="Ask Crossref now, sending the DOI of each source.")
    return parser.parse_args(argv)


def timestamp_utc() -> str:
    return datetime.now(timezone.utc).strftime(retractions.TIME_FORMAT)


def look_up(doi: str) -> tuple[str, list[dict[str, Any]], str | None]:
    """Status, notices and reason from one request for one DOI."""
    try:
        downloaded = transport.bounded_download(
            f"https://{HOST}/works/{quote(doi, safe='')}",
            allowed_domains=[HOST],
            max_bytes=MAX_ANSWER_BYTES,
            timeout=TIMEOUT_SECONDS,
            headers={"User-Agent": USER_AGENT},
            expected_content_types=("application/json",),
        )
    except transport.AcquisitionTransportError as exc:
        return "unknown", [], "not_found" if "HTTP 404" in exc.message else "network"
    except (http.client.HTTPException, OSError, ValueError):  # a broken response the transport does not name
        return "unknown", [], "network"
    return retractions.read_answer(downloaded.content, doi)


def stamp_utc() -> str:
    return datetime.now(timezone.utc).strftime(retractions.STAMP_FORMAT)


def read_whole_store(project_root: Path) -> dict[str, dict[str | None, dict[str, Any]]]:
    """The stored records, only where all of the file can be read: writing drops whatever was not."""
    records, problems = retractions.load_store(project_root)
    if problems:
        raise Refusal(
            "RETRACTION_STORE_INVALID",
            f"Nothing is written: {'; '.join(problems[:5])}. A retraction may be hidden in it.",
            f"Repair {retractions.STORE_PATH}, or restore it from a copy, and look up again.",
        )
    return records


def store(project_root: Path, record: dict[str, Any]) -> None:
    """Keep the answer for one source and DOI unless what is stored counts for more.

    Neither an outage, nor an older answer that arrives late, nor a changed DOI field may lose a retraction.
    """
    path = project_root / retractions.STORE_PATH
    # Outside sources/, so that neither the lock nor a half-written file becomes part of what reviews rest on.
    locks = project_root / ".locks"
    with _locks.workspace_lock(locks / "retractions.lock", purpose="retraction record"):
        records = read_whole_store(project_root)
        source_id, doi = record["source_id"], record["doi"]
        own = records.get(source_id, {})
        flagged = {other: line for other, line in own.items() if line["status"] in retractions.FLAGGED}
        earlier = own.get(doi)
        if earlier is not None:
            if retractions.newest([earlier, record]) is earlier:
                return
            # A failed look-up does not take back that Crossref answered for this DOI, which ended an older flag.
            answered = earlier["status"] != "unknown" and not retractions.ran_ahead(earlier)
            if record["status"] == "unknown" and answered and set(flagged) - {doi}:
                return
        records[source_id] = {**flagged, doi: record}
        content = "".join(
            json.dumps(records[key][other], sort_keys=True, separators=(",", ":")) + "\n"
            for key in sorted(records) for other in sorted(records[key], key=str)
        ).encode("utf-8")
        if len(content) > retractions.MAX_STORE_BYTES:
            raise Refusal(
                "RETRACTION_STORE_INVALID",
                f"Nothing is written: {retractions.STORE_PATH} would exceed {retractions.MAX_STORE_BYTES} bytes.",
                "Remove the lines of sources that the workspace no longer holds.",
            )
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = locks / f"{path.name}.{uuid.uuid4().hex}.tmp"
        try:
            with temporary.open("wb") as handle:
                handle.write(content)
                handle.flush()
                try:
                    os.fsync(handle.fileno())
                except OSError:  # pragma: no cover - fsync can be unavailable on unusual filesystems
                    pass
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def build_report(project_root: Path, args: argparse.Namespace) -> dict[str, Any]:
    path = project_root / "research.yml"
    if not path.is_file():
        raise Refusal("CONFIG_INVALID", f"Missing config: {path}", "Run the command in a workspace.")
    policies = retractions.sibling("_evidence_policies")
    try:
        config = policies.load_config(project_root)
        switch = retractions.settings(config)
    except ValueError as exc:
        raise Refusal("CONFIG_INVALID", str(exc), f"Correct {retractions.SWITCH} in research.yml.") from exc
    if args.live and not (switch.enabled and switch.allow_network):
        raise Refusal(
            "RETRACTION_LOOKUP_DISABLED",
            f"Live retraction look-up needs {retractions.SWITCH}.enabled and .allow_network.",
            f"A person turns both on in research.yml under {retractions.SWITCH}; no other switch does it.",
        )
    dois = retractions.source_dois(project_root, config)
    records = read_whole_store(project_root) if args.live else retractions.load_store(project_root)[0]
    if args.source_id:
        selected = list(dict.fromkeys(value.strip() for value in args.source_id if value.strip()))
        unknown_ids = [source_id for source_id in selected if source_id not in dois and source_id not in records]
        if unknown_ids:
            raise Refusal(
                "SOURCE_NOT_FOUND",
                f"Not in the manifest or the normalized records: {', '.join(unknown_ids)}",
                "Pass source ids as source_inventory.py lists them.",
            )
    else:
        selected = sorted({source_id for source_id, doi in dois.items() if doi is not None} | set(records))

    failed: dict[str, str] = {}
    answers: dict[str, dict[str, Any]] = {}
    last_request = None
    if args.live:
        for source_id in selected:
            doi = dois.get(source_id)
            if not doi:
                continue
            if doi not in answers:
                if last_request is not None:
                    time.sleep(max(0.0, SECONDS_BETWEEN_REQUESTS - (time.monotonic() - last_request)))
                last_request = time.monotonic()
                # Stamped before the request: an answer that is slow to arrive is not the newer one.
                asked_at = stamp_utc()
                status, notices, reason = look_up(doi)
                answers[doi] = {"doi": doi, "status": status, "checked_at": asked_at, "notices": notices,
                                "reason": reason}
            if answers[doi]["reason"]:
                failed[source_id] = answers[doi]["reason"]
            store(project_root, {"source_id": source_id, **answers[doi]})

    records, problems = retractions.load_store(project_root)
    now = datetime.now(timezone.utc)
    results = []
    for source_id in selected:
        found = retractions.current_state(source_id, records, dois, switch.max_age_days, now)
        row = {"source_id": source_id, **{key: found[key] for key in ("doi", "status", "reason", "checked_at")},
               "notices": found["notices"]}
        if found["status"] in retractions.FLAGGED:
            row["notices_id"] = retractions.notices_id(retractions.seen_items(source_id, found))
        if source_id in failed:
            row["lookup_failed"] = failed[source_id]
        results.append(row)
    counts = {status: sum(row["status"] == status for row in results) for status in retractions.STATUSES}
    counts["total"] = len(results)
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": timestamp_utc(),
        "enabled": switch.enabled,
        "mode": "live" if args.live else "stored",
        "network_io_executed": bool(answers),
        "counts": counts,
        "store_problems": problems[:20],
        "results": results,
        "note": retractions.NOTE,
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    json_mode = json_mode_requested(argv, default_json=True)
    try:
        report = build_report(Path(args.project_root).expanduser().resolve(), args)
    except Refusal as exc:
        emit_error(exc.message, json_mode=json_mode, error_code=exc.error_code, remediation=exc.remediation)
        return EXIT_INVALID
    except _locks.LockUnavailableError as exc:
        emit_error(str(exc), json_mode=json_mode, error_code=_locks.LOCK_UNAVAILABLE,
                   remediation=_locks.LOCK_REMEDIATION)
        return EXIT_INVALID
    except SystemExit as exc:
        return handle_system_exit(exc, json_mode=json_mode, default_exit_code=EXIT_INVALID)
    sys.stdout.write(json.dumps(report, indent=2) + "\n")
    flagged = sum(report["counts"][status] for status in retractions.FLAGGED)
    # A store that is not read whole may hide a retraction.
    return EXIT_FLAGGED if flagged or report["store_problems"] else EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
