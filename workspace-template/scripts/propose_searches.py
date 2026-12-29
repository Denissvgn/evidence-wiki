#!/usr/bin/env python3
"""Propose searches for missing evidence.

``propose`` stores searches for the questions without an accepted source and for the required coverage facets without
one: their exact words, the service that would get them and the most results. It needs no model and no network.
``list`` shows what is stored. A person approves one search with its exact words, or rejects it. ``run`` sends an
approved search once and unchanged, through ``discover_sources.py`` with all its switches and limits. See
``docs/search-proposals.md`` for what an approval protects against and what it does not.

The store is ``sources/discovery/search-proposals.jsonl``. Lines are only added to it, under a workspace lock.
"""

from __future__ import annotations

import os

# Refuse before importing any sibling module, which would write its bytecode into the workspace.
if os.name == "nt":
    raise SystemExit(
        "refused (PLATFORM_UNSUPPORTED): EvidenceWiki runs on Linux and macOS; native Windows is not supported."
    )

import argparse
import contextlib
import json
import shlex
import sys
import uuid
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path, PurePosixPath
from types import ModuleType
from typing import Any
from urllib.parse import parse_qs, urlsplit

try:
    import yaml
except ImportError as exc:  # pragma: no cover - environment guard
    raise SystemExit("PyYAML is required to read research.yml") from exc

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import _search_proposals as searches
from _owner_paths import checked_path
from _script_errors import ScriptRefusal, emit_refusal, is_refusal, json_mode_requested
from _workspace_locks import workspace_lock
from _workspace_module_loader import load_workspace_module

EXIT_OK = 0
EXIT_INVALID = 2
REPORT_VERSION = "search-proposals/v1"
STORE = "sources/discovery/search-proposals.jsonl"
# With the locks of the whole workspace, which no review of a claim depends on. Neither does one on the store.
LOCK = ".locks/search-proposals.lock"
_MOST_STORE_BYTES = 64 * 1024 * 1024
# The settings of a general search that decide who gets a query, and in which form.
_SEARCH_SETTINGS = ("provider", "endpoint", "query_param", "params", "results_path", "command", "fixture_path")
# The questions that still wait for evidence.
_WAITING = ("open", "in_progress", "blocked")
NOTICE = (
    "These are proposals. Proposing sent nothing. A search is sent only after a person approves its exact words, and "
    "what it finds is a candidate, not evidence. Proposals are made from words: a good source can need other words."
)
_DECISION_NOTICES = {
    "approve": "Nothing was sent. The approval counts for one sending of these words to this service.",
    "reject": "Nothing was sent, and this search is not proposed again.",
    "run": "The search was sent once and its approval is used. What it found are candidates to review, not evidence.",
}

_SIBLING_CACHE: dict[str, ModuleType] = {}


def load_sibling_module(stem: str) -> ModuleType:
    if stem not in _SIBLING_CACHE:
        _SIBLING_CACHE[stem] = load_workspace_module(_SCRIPT_DIR, stem)
    return _SIBLING_CACHE[stem]


def _refusal(code: str, message: str, **details: Any) -> ScriptRefusal:
    return ScriptRefusal(code, message, exit_code=EXIT_INVALID, details=details or None)


def timestamp_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------- the store


def _store_events(root: Path) -> list[Any]:
    path = checked_path(root, STORE, field="search_proposals", kind="file")
    try:
        if not path.exists():
            return []
        if path.stat().st_size > _MOST_STORE_BYTES:
            raise ValueError("it is too large")
        text = path.read_text(encoding="utf-8")
        if text and not text.endswith("\n"):
            raise ValueError("its last line is not complete")
        return [json.loads(line) for line in text.split("\n") if line.strip()]
    except (OSError, ValueError, RecursionError) as exc:
        raise _store_invalid(exc) from exc


def _store_invalid(exc: Exception) -> ScriptRefusal:
    why = exc if type(exc) is ValueError else type(exc).__name__
    return _refusal("SEARCH_STORE_INVALID", f"{STORE} cannot be read: {why}.")


def read_store(root: Path) -> dict[str, dict[str, Any]]:
    """Every stored proposal by its id, with its status."""
    events = _store_events(root)
    try:
        return searches.fold(events)
    except ValueError as exc:
        raise _store_invalid(exc) from exc


def _append(root: Path, events: Sequence[dict[str, Any]]) -> None:
    """Add events to the store, on the disk when this returns. The caller holds the lock and has read the store.

    What cannot be written whole is taken back, so that half a line does not damage the store.
    """
    path = checked_path(root, STORE, field="search_proposals", kind="file")
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n" for event in events)
    try:
        with open(path, "ab") as handle:
            size = os.fstat(handle.fileno()).st_size
            try:
                handle.write(text.encode("utf-8"))
                handle.flush()
                os.fsync(handle.fileno())
            except BaseException:
                os.ftruncate(handle.fileno(), size)
                raise
    except OSError as exc:
        raise _refusal("SEARCH_STORE_NOT_WRITTEN", f"{STORE} cannot be written: {type(exc).__name__}.") from exc


def _locked(root: Path) -> Any:
    checked_path(root, LOCK, field="search_proposals_lock", kind="file")
    return workspace_lock(root / LOCK, purpose="search proposals")


def _event(kind: str, proposal_id: str, **fields: Any) -> dict[str, Any]:
    return {
        "schema_version": searches.SCHEMA_VERSION, "event": kind, "proposal_id": proposal_id,
        "recorded_at": timestamp_utc(), **fields,
    }


# --------------------------------------------------------------------------- the workspace


def open_workspace(project_root: str | Path) -> tuple[Path, dict[str, Any]]:
    root = Path(project_root).expanduser().resolve()
    try:
        return root, load_sibling_module("discover_sources").load_config(root)
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise _refusal("CONFIG_INVALID", f"research.yml cannot be read: {type(exc).__name__}") from exc


def _address(url: str) -> str | None:
    """A URL without what stands before the host or after the path: both can hold a key."""
    try:
        parts = urlsplit(url)
        port = f":{parts.port}" if parts.port else ""
    except ValueError:
        return None
    return f"{parts.scheme}://{parts.hostname}{port}{parts.path}" if parts.hostname else None


def _general_search(settings: dict[str, Any], discover: ModuleType) -> str | None:
    """Who gets a query of the configured general search, or ``None`` if none is configured."""
    kind = discover.selected_search_provider(settings)
    if kind == "http":
        return _address(str(settings.get("endpoint") or ""))
    if kind == "command":
        try:
            command = discover.build_search_command(settings.get("command"), "")
        except ValueError:  # an open quotation mark
            return None
        return f"command: {PurePosixPath(command[0]).name}"
    return f"file: {settings.get('fixture_path')}" if kind == "fixture" else None


def allowed_services(config: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """The services that discovery may use for a query, and why each other one is not used."""
    discover = load_sibling_module("discover_sources")
    discovery = discover.integrations_config(config).get("discovery")
    try:
        listed = discover.require_discovery_enabled(config, "search").get("providers", [])
    except discover.DiscoverSourcesError as exc:
        if exc.error_code != "DISCOVERY_DISABLED":
            raise
        return [], [{"provider": name, "reason": "discovery_disabled"} for name in searches.PROVIDERS]
    if load_sibling_module("_usage_gate").configured(config):
        # Discovery refuses there, so an approval could never be used.
        return [], [{"provider": name, "reason": "sources_managed_by_host"} for name in searches.PROVIDERS]
    addresses = {
        "openalex": f"{discover.OPENALEX_API_URL}{discover.OPENALEX_WORKS_PATH}",
        "arxiv": discover.ARXIV_API_URL,
        "github": f"{discover.GITHUB_API_URL}{discover.GITHUB_SEARCH_REPOSITORIES_PATH}",
    }
    settings = discover.search_provider_config(discovery)
    addresses["search"] = _general_search(settings, discover)
    found, unused = [], []
    for name in searches.PROVIDERS:
        if name not in listed:
            unused.append({"provider": name, "reason": "not_in_allow_list"})
        elif addresses[name] is None:
            unused.append({"provider": name, "reason": "no_search_configured"})
        else:
            digest = None
            if name == "search":
                try:
                    digest = searches.content_id("settings-", {key: settings.get(key) for key in _SEARCH_SETTINGS})
                except (TypeError, ValueError) as exc:
                    raise _refusal(
                        "CONFIG_INVALID", "integrations.discovery.search holds a value that is no text, number or list of "
                        "them, such as a date. Put it in quotation marks.",
                    ) from exc
            found.append({"provider": name, "service": addresses[name], "service_digest": digest})
    return found, unused


def missing_evidence(
    root: Path, config: dict[str, Any], question_slugs: Sequence[str] | None = None
) -> tuple[list[dict[str, Any]], list[str]]:
    """The questions and required facets without an accepted source, and the questions whose coverage is unreadable.

    A question has one if it names a source or one of its facets accepted one. A source that is marked as retracted or
    has a notice of concern does not count. Without ``question_slugs``, only the questions that still wait for evidence
    are looked at.
    """
    status, coverage = load_sibling_module("question_status"), load_sibling_module("coverage_manifest")
    directory = status.questions_directory(root, config)
    questions = {row["slug"]: row for row in status.collect_questions(directory)}
    if question_slugs is None:
        chosen = sorted((row for row in questions.values() if row["status"] in _WAITING), key=status.status_sort_key)
    else:
        unknown = sorted(set(question_slugs) - set(questions))
        if unknown:
            raise _refusal("QUESTION_UNKNOWN", f"Unknown question slug: {', '.join(unknown)}")
        chosen = [questions[slug] for slug in dict.fromkeys(question_slugs)]
    looked_at = []
    for question in chosen:
        frontmatter = status.load_frontmatter(directory / question["path"]) or {}
        summary = coverage.coverage_summary_for_question(root, config, question["slug"], frontmatter)
        named = frontmatter.get("source_ids")
        named = {name for name in named if isinstance(name, str)} if isinstance(named, list) else set()
        looked_at.append((question, summary, named | coverage.accepted_source_ids(summary["coverage_facets"])))
    marked = set(load_sibling_module("_retractions").flagged_states(
        root, config, set().union(*(sources for _question, _summary, sources in looked_at))
    ))
    targets, unreadable = [], []
    for question, summary, sources in looked_at:
        if summary["coverage_status"] in ("invalid", "missing"):
            unreadable.append(question["slug"])
        target = {
            "question_slug": question["slug"], "question_text": question["question"], "facet": None,
            "description": None, "evidence_path": None, "source_policy": None, "facets": summary["coverage_facets"],
        }
        if sources <= marked:
            targets.append(target)
        for facet in summary["coverage_facets"]:
            accepted = coverage.accepted_source_ids([facet])
            if facet["required"] and (facet["facet_verdict"] != "pass" or accepted and accepted <= marked):
                targets.append({
                    **target, "facet": facet["facet_id"],
                    **{key: facet[key] for key in ("description", "evidence_path", "source_policy")},
                })
    return targets, unreadable


# --------------------------------------------------------------------------- propose and list


def _proposed(
    root: Path, config: dict[str, Any], stored: dict[str, dict[str, Any]], question_slugs: Sequence[str] | None
) -> dict[str, Any]:
    """The searches for the missing evidence: those to add to the store, and those that it has already."""
    services, unused = allowed_services(config)
    targets, unreadable = missing_evidence(root, config, question_slugs)
    new: dict[str, dict[str, Any]] = {}
    known: dict[str, dict[str, Any]] = {}
    links, left_out = [], 0
    for target in targets:
        for search in searches.proposals_for(target, services):
            identifier = search["proposal_id"]
            link = {
                "question_slug": target["question_slug"], "facet_id": target["facet"],
                "request_kind": searches.request_kind(target, search["provider"]),
            }
            if identifier in stored:
                known[identifier] = stored[identifier]
                if link not in stored[identifier]["targets"]:
                    links.append({**search, "target": link})
                continue
            if identifier not in new and len(new) == searches.MOST_PER_CALL:
                left_out += 1
                continue
            row = new.setdefault(identifier, {**search, "status": None, "targets": []})
            if link not in row["targets"]:
                row["targets"].append(link)
                links.append({**search, "target": link})
    return {
        "new": list(new.values()), "known": list(known.values()), "links": links, "targets": len(targets),
        "left_out": left_out, "coverage_unreadable": unreadable, "services_not_used": unused,
    }


def _report(action: str, found: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "schema_version": REPORT_VERSION,
        "action": action,
        "missing_evidence": found["targets"],
        "proposals": rows,
        "known": found["known"],
        "left_out": found["left_out"],
        "coverage_unreadable": found["coverage_unreadable"],
        "services_not_used": found["services_not_used"],
        "store": STORE,
        "notice": NOTICE,
    }


def _seam(operation: Callable[..., dict[str, Any]]) -> Callable[..., dict[str, Any]]:
    """An operation that refuses with refusals only, also where a script it uses has another kind of coded error."""

    @wraps(operation)
    def call(*args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            return operation(*args, **kwargs)
        except (Exception, SystemExit) as exc:
            if is_refusal(exc):  # by its shape: every script has a refusal class of its own
                raise
            if isinstance(getattr(exc, "error_code", None), str):
                raise _as_refusal(exc) from exc
            if isinstance(exc, SystemExit):
                raise ScriptRefusal.from_system_exit(exc, exit_code=EXIT_INVALID) from exc
            raise

    return call


def _as_refusal(exc: Any, note: str = "", **details: Any) -> ScriptRefusal:
    """The coded error of a sibling script, which has classes of its own, with a note before it and more details."""
    return ScriptRefusal(
        exc.error_code, f"{note} {exc}".strip(), exit_code=EXIT_INVALID, recoverable=getattr(exc, "recoverable", None),
        remediation=getattr(exc, "remediation", None), details={**(getattr(exc, "details", None) or {}), **details},
    )


@_seam
def run_missing_evidence(project_root: str | Path, *, question_slugs: Sequence[str] | None = None) -> dict[str, Any]:
    """The searches that ``propose`` would store, with those that are stored. Writes and sends nothing."""
    root, config = open_workspace(project_root)
    found = _proposed(root, config, read_store(root), question_slugs)
    return _report("preview", found, [{**row, "status": "not_stored"} for row in found["new"]])


@_seam
def run_propose(
    project_root: str | Path, *, question_slugs: Sequence[str] | None = None, agent_id: str | None = None
) -> dict[str, Any]:
    """Store searches for the missing evidence. A search that is stored already is not proposed again."""
    root, config = open_workspace(project_root)
    proposer = _name(agent_id, "--agent-id") if agent_id is not None else None
    with _locked(root):
        found = _proposed(root, config, read_store(root), question_slugs)
        if found["links"]:
            _append(root, [_event("proposed", **link, proposed_by=proposer) for link in found["links"]])
        rows = read_store(root)
    found["known"] = [rows[row["proposal_id"]] for row in found["known"]]
    return _report("propose", found, _with_command(config, [rows[row["proposal_id"]] for row in found["new"]]))


@_seam
def run_list(
    project_root: str | Path, *, statuses: Sequence[str] | None = None, question_slugs: Sequence[str] | None = None
) -> dict[str, Any]:
    root, config = open_workspace(project_root)
    rows = list(read_store(root).values())
    counts = {status: sum(row["status"] == status for row in rows) for status in searches.STATUSES}
    selected = [
        row for row in rows
        if (statuses is None or row["status"] in statuses) and (
            question_slugs is None or {target["question_slug"] for target in row["targets"]} & set(question_slugs)
        )
    ]
    try:
        selected = _with_command(config, selected)
    except (Exception, SystemExit) as exc:  # a fault in the settings hides the command, not what is stored
        if not isinstance(getattr(exc, "error_code", None), str):
            raise
    return {
        "schema_version": REPORT_VERSION, "action": "list", "counts": counts,
        "proposals": selected,
        "store": STORE, "notice": NOTICE,
    }


def _with_command(config: dict[str, Any], rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The searches, each with the whole command that gets its words, if ``research.yml`` still has that command.

    It is not stored, since a command line can hold a key.
    """
    service = next((one for one in allowed_services(config)[0] if one["provider"] == "search"), None)
    if service is None or not service["service"].startswith("command: "):
        return rows
    return [
        {**row, "command": shlex.join(_approved_request(config, row))}
        if row["service_digest"] == service["service_digest"] else row
        for row in rows
    ]


# --------------------------------------------------------------------------- approve and reject


def _stored(rows: dict[str, dict[str, Any]], proposal_id: str) -> dict[str, Any]:
    if proposal_id not in rows:
        raise _refusal("SEARCH_PROPOSAL_UNKNOWN", f"No stored search has the id {proposal_id!r}.")
    return rows[proposal_id]


def _refuse_in_session(root: Path) -> None:
    """Refuse while a managed session is live: an agent works then, with orders that name what it may change."""
    live = load_sibling_module("_delegation_gate").live_pending_orders(root)
    if live:
        names = [entry["orchestration_id"] for entry in live]
        raise _refusal(
            "SEARCH_SESSION_ACTIVE", "A managed session is active, so no search is approved or sent.",
            orchestration_ids=names,
        )


def _agents(root: Path, config: dict[str, Any], row: dict[str, Any]) -> set[str]:
    """The names under which agents proposed a search, worked on its questions or own a run."""
    status = load_sibling_module("question_status")
    directory = status.questions_directory(root, config)
    names = list(row["proposed_by"])
    for slug in {target["question_slug"] for target in row["targets"]}:
        page = directory / f"{slug}.md"
        frontmatter = (status.load_frontmatter(page) if page.is_file() else None) or {}
        names += [frontmatter.get("claimed_by"), frontmatter.get("answered_by")]
    for path in sorted(root.glob("runs/*/run-state.json")):
        try:
            state = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            continue
        names.append(state.get("agent_id") if isinstance(state, dict) else None)
    compared = load_sibling_module("question_claim").compared_name
    return {compared(name) for name in names if isinstance(name, str)}


def _checked_query(query: str) -> str:
    if not isinstance(query, str) or not query.strip() or query != query.strip() or query.startswith("-") or (
        len(query) > searches.MOST_QUERY_CHARACTERS
    ):
        raise _refusal(
            "VALUE_INVALID",
            f"--query must be one line of 1 to {searches.MOST_QUERY_CHARACTERS} characters, without a blank at its "
            "ends and without a hyphen at its start.",
        )
    hidden = searches.hidden_sign(query)
    if hidden is not None:
        raise _refusal("VALUE_INVALID", f"--query holds a sign that nobody sees: {hidden}.", sign=hidden)
    return query


def _log(root: Path, title: str, row: dict[str, Any], *lines: str) -> list[str]:
    """Write to the activity log what is in the store already. A log that cannot be written gives a warning."""
    try:
        load_sibling_module("source_requests").append_log_entry(root / "log.md", "\n".join([
            f"## [{timestamp_utc()[:10]}] search-proposal | {title}", "",
            f"- Search: `{row['proposal_id']}` ({row['provider'] or 'no service'}): {row['query']}", *lines, "",
        ]))
    except Exception as exc:
        return [f"log.md could not be written ({type(exc).__name__}). {STORE} holds what was done."]
    return []


@_seam
def run_approve(
    project_root: str | Path, *, proposal_id: str, reviewer: str, review_ref: str | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    """Record that a person approves one sending of a search. Other words are stored as another proposal first."""
    root, config = open_workspace(project_root)
    reviewer = _name(reviewer, "--reviewer")
    reference = _name(review_ref, "--review-ref") if review_ref is not None else None
    if query is not None:
        query = _checked_query(query)
    _refuse_in_session(root)
    allowed_services(config)  # a fault in the settings refuses before the approval is stored
    with _locked(root):
        rows = read_store(root)
        row = _stored(rows, proposal_id)
        if row["provider"] is None:
            raise _refusal("SEARCH_HAS_NO_SERVICE", f"{proposal_id} names no service, so there is nothing to send.")
        if load_sibling_module("question_claim").compared_name(reviewer) in _agents(root, config, row):
            raise _refusal("REVIEWER_INVALID", f"{reviewer} is an agent of this workspace and cannot approve a search.")
        events = []
        if query is not None and query != row["query"]:
            search = searches.proposal(row, query, row["max_results"])
            # Whoever proposed the first words cannot approve the others either.
            events += [
                _event("proposed", **search, target=target, proposed_by=proposer)
                for target in row["targets"] for proposer in row["proposed_by"] or [None]
            ]
            row = rows.get(search["proposal_id"], {**search, "status": "proposed"})
        if row["status"] == "approved":
            raise _refusal("SEARCH_ALREADY_DECIDED", f"{row['proposal_id']} is approved already and was not sent yet.")
        events.append(_event(
            "approved", **{key: row[key] for key in searches.SEARCH_FIELDS},
            approval_id=f"approval-{uuid.uuid4().hex}", reviewer=reviewer, review_ref=reference,
        ))
        _append(root, events)
        row = read_store(root)[row["proposal_id"]]
    warnings = _log(root, "Approved one search", row, f"- Reviewer: {reviewer}.")
    return _decision("approve", _with_command(config, [row])[0], warnings)


@_seam
def run_reject(
    project_root: str | Path, *, proposal_id: str, reviewer: str, review_ref: str | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    """Record that a search is not wanted. It also takes back an approval that was not used."""
    root, _config = open_workspace(project_root)
    fields = {
        "reviewer": _name(reviewer, "--reviewer"),
        "review_ref": _name(review_ref, "--review-ref") if review_ref is not None else None,
        "reason": _name(reason, "--reason") if reason is not None else None,
    }
    with _locked(root):
        row = _stored(read_store(root), proposal_id)
        if row["status"] in ("rejected", "sent"):
            raise _refusal("SEARCH_ALREADY_DECIDED", f"{proposal_id} is {row['status']} already.")
        _append(root, [_event("rejected", proposal_id, **fields)])
        row = read_store(root)[proposal_id]
    return _decision("reject", row, _log(root, "Rejected a search", row, f"- Reviewer: {fields['reviewer']}."))


def _decision(action: str, row: dict[str, Any], warnings: list[str], **more: Any) -> dict[str, Any]:
    return {
        "schema_version": REPORT_VERSION, "action": action, "proposals": [row], **more, "warnings": warnings,
        "store": STORE, "notice": _DECISION_NOTICES[action],
    }


# --------------------------------------------------------------------------- send


def _source_request(root: Path, config: dict[str, Any], row: dict[str, Any]) -> str:
    """The open source request that a search answers: one for its facet, or a new one for all its questions.

    A question whose page is gone is left out. If none is left, the first one is refused.
    """
    requests = load_sibling_module("source_requests")
    pages = requests.questions_directory(root, config)
    targets = [target for target in row["targets"] if (pages / f"{target['question_slug']}.md").is_file()]
    targets = targets or row["targets"][:1]
    slugs = list(dict.fromkeys(target["question_slug"] for target in targets))
    facets, kind = {target["facet_id"] for target in targets}, targets[0]["request_kind"]
    facet = facets.pop() if len(facets) == 1 else None
    if facet is not None and len(slugs) == 1:
        for record in requests.load_requests(requests.requests_path(root, config)):
            scope = record.get("scope")
            if record.get("status") == "open" and record.get("kind") == kind and (
                slugs[0] in (record.get("question_slugs") or [])
                and isinstance(scope, dict) and scope.get("facet_id") == facet
            ):
                return record["request_id"]
    report = requests.run_add_request(
        root, kind=kind, query_or_identifier=row["query"],
        rationale=f"Approved search {row['proposal_id']} for missing evidence.",
        question_slugs=slugs, scope={"facet_id": facet} if facet is not None else None,
    )
    return report["request"]["request_id"]


def _approved_request(config: dict[str, Any], row: dict[str, Any]) -> str | list[str]:
    """The whole request that an approved search makes with settings that were compared with the approval."""
    discover = load_sibling_module("discover_sources")
    query, limit = row["query"], row["max_results"]
    if row["provider"] == "arxiv":
        return discover.arxiv_search_url(query, limit)
    if row["provider"] == "openalex":
        return discover.openalex_search_url(query, limit)
    if row["provider"] == "github":
        return discover.github_search_url(query, limit)
    settings = discover.search_provider_config(discover.integrations_config(config)["discovery"])
    kind = discover.selected_search_provider(settings)
    if kind == "command":
        return discover.build_search_command(settings.get("command"), query)
    if kind == "fixture":
        return discover.validate_search_relative_path(settings.get("fixture_path"), "fixture_path").as_posix()
    return discover.http_search_url(settings, {"query": query})


def _is_the_approved_request(
    row: dict[str, Any], provider: str, request: str | list[str], approved: str | list[str]
) -> bool:
    """Whether a request is the approved one, sign by sign.

    The words, the address and the limit of a URL are looked at by themselves too. So a mistake in the code that
    builds both requests is found.
    """
    if provider != row["provider"] or request != approved:
        return False
    if isinstance(request, list) or row["service"].startswith("file: "):
        return True
    asked = parse_qs(urlsplit(request).query, keep_blank_values=True)
    words = ("all:" if provider == "arxiv" else "") + row["query"]
    if _address(request) != row["service"] or [words] not in asked.values():
        return False
    limit = {"arxiv": "max_results", "openalex": "per_page", "github": "per_page"}.get(provider)
    return limit is None or asked.get(limit) == [str(row["max_results"])]


def _arguments(root: Path, row: dict[str, Any], request_id: str, run_id: str | None) -> list[str]:
    # With "=" a text that starts like an option stays a text.
    shared = [f"--query={row['query']}", f"--request-id={request_id}", f"--max-results={row['max_results']}"]
    command = {"search": ["search", "--exact", "--execute"], "github": ["github"]}.get(
        row["provider"], ["academic", f"--provider={row['provider']}"]
    )
    run = [f"--run-id={run_id}"] if run_id is not None and command[0] == "academic" else []
    return [f"--project-root={root}", *command, *shared, *run]


@_seam
def run_send(project_root: str | Path, *, proposal_id: str, run_id: str | None = None) -> dict[str, Any]:
    """Send an approved search once, as it was approved. What it finds is stored as candidates.

    The approval is used up right before the request goes out, on the disk. So a crash, a failed request or a second
    call at the same time never sends it again without a new approval. What fails before that leaves the approval.
    """
    root, config = open_workspace(project_root)
    _refuse_in_session(root)
    discover = load_sibling_module("discover_sources")
    row = _approved(read_store(root), proposal_id)
    approval_id = row["approval"]["approval_id"]
    # Discovery asks these again. Asked first, they refuse before a source request is added.
    discover.require_host_intake(config)
    discovery = discover.require_discovery_enabled(config, row["provider"])
    discover.require_discovery_provider_allowed(row["provider"], discovery, (row["provider"],))
    service = next((one for one in allowed_services(config)[0] if one["provider"] == row["provider"]), None)
    if service is None or searches.proposal(service, row["query"], row["max_results"])["proposal_id"] != proposal_id:
        raise _refusal(
            "SEARCH_SERVICE_CHANGED",
            f"{proposal_id} was approved for {row['service']}, and research.yml has other settings for it now.",
        )
    approved = _approved_request(config, row)
    request_id = _source_request(root, config, row)
    used = []

    def use_approval(provider: str, request: str | list[str]) -> None:
        if used:
            raise _refusal("SEARCH_REQUEST_DIFFERS", "One approval is for one request, so another one was not sent.")
        if not _is_the_approved_request(row, provider, request, approved):
            raise _refusal("SEARCH_REQUEST_DIFFERS", "The request is not the approved one, so it was not sent.")
        with _locked(root):
            current = _approved(read_store(root), proposal_id)
            if current["approval"]["approval_id"] != approval_id:
                raise _refusal("SEARCH_NOT_APPROVED", f"The approval of {proposal_id} changed, so it was not sent.")
            _append(root, [_event("sending", proposal_id, approval_id=approval_id, request_id=request_id)])
        used.append(approval_id)

    def finish(outcome: str, candidates: int | None, error_code: str | None) -> dict[str, Any]:
        with _locked(root):
            stored = read_store(root)[proposal_id]
            if any(sent["approval_id"] == approval_id and sent["outcome"] == "unknown" for sent in stored["sendings"]):
                _append(root, [_event(
                    "finished", proposal_id, approval_id=approval_id, outcome=outcome, candidates=candidates,
                    error_code=error_code,
                )])
            return read_store(root)[proposal_id]

    discover.REQUEST_GUARD = use_approval
    try:
        report = discover.run_discovery_command(discover.parse_args(_arguments(root, row, request_id, run_id)))
        if not used:  # pragma: no cover - every transport asks the guard
            raise _refusal("SEARCH_REQUEST_DIFFERS", "Discovery reported a result, but no request was seen.")
        row = finish("received", report["count"], None)
    except BaseException as exc:
        code = getattr(exc, "error_code", None)
        if not used:
            if isinstance(code, str):
                raise _as_refusal(exc, approval_used=False, request_id=request_id) from exc
            raise
        with contextlib.suppress(Exception):  # then the outcome stays unknown, and the approval is used all the same
            finish("failed", None, code if isinstance(code, str) else type(exc).__name__)
        if not isinstance(exc, (Exception, SystemExit)):
            raise
        # The caller must not take this for a search that can simply be run again.
        used_up = "The search was sent and its approval is used."
        if isinstance(code, str):
            raise _as_refusal(exc, used_up, approval_used=True, request_id=request_id) from exc
        raise _refusal(
            "DISCOVERY_RESPONSE_INVALID", f"{used_up} The answer could not be read: {type(exc).__name__}.",
            approval_used=True, request_id=request_id,
        ) from exc
    finally:
        discover.REQUEST_GUARD = None
    warnings = _log(
        root, "Sent one approved search", row, f"- Request: `{request_id}`.", f"- Candidates: {report['count']}."
    )
    return _decision(
        "run", row, warnings, request_id=request_id, candidates_path=report["candidates_path"],
        candidate_ids=[candidate["candidate_id"] for candidate in report["candidates"]],
    )


def _approved(rows: dict[str, dict[str, Any]], proposal_id: str) -> dict[str, Any]:
    row = _stored(rows, proposal_id)
    if row["status"] != "approved":
        used = " Its approval was used." if row["status"] == "sent" else ""
        raise _refusal("SEARCH_NOT_APPROVED", f"{proposal_id} is {row['status']}, not approved.{used}")
    return row


def _name(value: str, option: str) -> str:
    """The name of a person or agent, or a reference: one line."""
    name = value.strip() if isinstance(value, str) else ""
    if not name or len(name) > 256 or searches.hidden_sign(name) is not None:
        raise _refusal("VALUE_INVALID", f"{option} must be 1 to 256 characters that can be seen.")
    return name


# --------------------------------------------------------------------------- output


def _search_lines(row: dict[str, Any]) -> list[str]:
    lines = [f"{row['proposal_id']} {row['status']}", f"  words: {row['query']}"]
    if row["provider"] is None:
        lines.append("  no allowed service fits: search yourself, or allow a service and propose again")
    else:
        lines.append(f"  sent to: {row['provider']} ({row['service']}), at most {row['max_results']} results")
        if row.get("command"):
            lines.append(f"  by the command: {row['command']}")
    for target in row["targets"]:
        facet = f", facet {target['facet_id']}" if target["facet_id"] else ""
        lines.append(f"  for: question {target['question_slug']}{facet}")
    if row.get("approval"):
        reference = f" ({row['approval']['review_ref']})" if row["approval"]["review_ref"] else ""
        lines.append(f"  approved by {row['approval']['reviewer']}{reference} at {row['approval']['approved_at']}")
    if row.get("rejection"):
        reason = f": {row['rejection']['reason']}" if row["rejection"]["reason"] else ""
        lines.append(f"  rejected by {row['rejection']['reviewer']} at {row['rejection']['rejected_at']}{reason}")
    for sent in row.get("sendings", ()):
        result = f"{sent['candidates']} candidates" if sent["outcome"] == "received" else sent["outcome"]
        error = f" ({sent['error_code']})" if sent["error_code"] else ""
        lines.append(f"  sent at {sent['sent_at']} for {sent['request_id']}: {result}{error}")
    return lines


def render_text(report: dict[str, Any]) -> str:
    lines: list[str] = []
    for row in report["proposals"]:
        lines += _search_lines(row)
    if report["action"] in ("propose", "preview"):
        lines.append(
            f"missing evidence: {report['missing_evidence']}, new proposals: {len(report['proposals'])}, "
            f"known: {len(report['known'])}, left out: {report['left_out']}"
        )
        lines += [f"known: {row['proposal_id']} {row['status']}: {row['query']}" for row in report["known"]]
        lines += [f"not used: {row['provider']} ({row['reason']})" for row in report["services_not_used"]]
        if report["coverage_unreadable"]:
            lines.append(f"coverage unreadable: {', '.join(report['coverage_unreadable'])}")
    elif report["action"] == "run":
        lines += [f"  candidate: {identifier}" for identifier in report["candidate_ids"]]
        lines.append(f"review them: scripts/discover_sources.py candidates list --request-id {report['request_id']}")
    elif report["action"] == "list":
        lines.append(", ".join(f"{status}={count}" for status, count in report["counts"].items()))
    lines += [f"warning: {warning}" for warning in report.get("warnings", ())]
    lines.append(report["notice"])
    # The words come from questions and other people's pages: none of them may move the cursor or forge a line.
    return "\n".join(map(searches.shown, lines)) + "\n"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--project-root", default=argparse.SUPPRESS, help="Research workspace root. Defaults to '.'.")
    common.add_argument("--format", choices=("json", "text"), default="text", help="Output format. Defaults to text.")
    parser = argparse.ArgumentParser(description="Propose searches for missing evidence.")
    parser.add_argument("--project-root", default=".", help="Research workspace root containing research.yml.")
    commands = parser.add_subparsers(dest="command", required=True)
    propose = commands.add_parser("propose", parents=[common], help="Store searches for missing evidence.")
    propose.add_argument("--agent-id", help="Who proposes. This name cannot approve the search.")
    approve = commands.add_parser("approve", parents=[common], help="Record a person's approval of one search.")
    approve.add_argument("--query", help="Other words. They are stored as a proposal of their own, approved.")
    reject = commands.add_parser("reject", parents=[common], help="Record that a search is not wanted.")
    reject.add_argument("--reason", help="Why, in one line.")
    run = commands.add_parser("run", parents=[common], help="Send one approved search, once.")
    run.add_argument("--run-id", help="Active run whose budget counts a search of arxiv or openalex.")
    for command in (approve, reject, run):
        command.add_argument("--proposal-id", required=True, help="Id of a stored search.")
    for command in (approve, reject):
        command.add_argument("--reviewer", required=True, help="The person who decides. Recorded, not authenticated.")
        command.add_argument("--review-ref", help="Where the decision was made, such as the id of a ticket.")
    listed = commands.add_parser("list", parents=[common], help="Show the stored searches. Writes nothing.")
    listed.add_argument("--status", action="append", choices=searches.STATUSES, help="Only this status. Repeatable.")
    for command in (propose, listed):
        command.add_argument("--slug", action="append", help="Only this question. Repeatable.")
    return parser.parse_args(argv)


def run_command(args: argparse.Namespace) -> dict[str, Any]:
    if args.command == "propose":
        return run_propose(args.project_root, question_slugs=args.slug, agent_id=args.agent_id)
    decided = {"proposal_id": getattr(args, "proposal_id", None)}
    if args.command == "approve":
        return run_approve(
            args.project_root, **decided, reviewer=args.reviewer, review_ref=args.review_ref, query=args.query
        )
    if args.command == "reject":
        return run_reject(
            args.project_root, **decided, reviewer=args.reviewer, review_ref=args.review_ref, reason=args.reason
        )
    if args.command == "run":
        return run_send(args.project_root, **decided, run_id=args.run_id)
    return run_list(args.project_root, statuses=args.status, question_slugs=args.slug)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    json_mode = json_mode_requested(argv, default_json=args.format == "json")
    try:
        report = run_command(args)
    except Exception as exc:
        # Recognized by shape: a sibling script has a refusal class of its own.
        refusal = exc if is_refusal(exc) else _refusal(
            "WORKSPACE_UNREADABLE", f"The workspace could not be read: {type(exc).__name__}"
        )
        return emit_refusal(refusal, json_mode=json_mode)
    if args.format == "json":
        sys.stdout.write(json.dumps(report, indent=2, sort_keys=False) + "\n")
    else:
        sys.stdout.write(render_text(report))
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
