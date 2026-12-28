#!/usr/bin/env python3
"""Retraction notices of cited sources: the switch, the stored answers, and what they mean for an answer.

``check_retractions.py`` asks Crossref and writes ``sources/retractions.jsonl``. Everything here only reads: lint,
publication readiness and the review verb of ``question_resolve.py`` take from it what is stored, so all of them say
the same about a source. Nothing recorded for a source does not show that the source is sound.
"""

from __future__ import annotations

import os

# Refuse before importing any sibling module, which would write its bytecode into the workspace.
if os.name == "nt":
    raise SystemExit(
        "refused (PLATFORM_UNSUPPORTED): EvidenceWiki runs on Linux and macOS; native Windows is not supported."
    )

import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from _workspace_module_loader import load_workspace_module

_SCRIPT_DIR = Path(__file__).resolve().parent
_SIBLINGS: dict[str, Any] = {}

SWITCH = "integrations.retractions"
STORE_PATH = "sources/retractions.jsonl"
#: The policy under which a person accepts an answer that rests on a flagged source.
REVIEW_POLICY = "retracted_source"
DEFAULT_MAX_AGE_DAYS = 30
MAX_STORE_BYTES = 8 * 1024 * 1024
MAX_NOTICES = 100
MAX_DOI_LENGTH = 256
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
#: A stored answer is stamped finer than a second, because of two answers the later one counts.
STAMP_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"
#: In place of a DOI where the source has a DOI field that holds none that can be sent.
UNUSABLE_DOI = ""
FLAGGED = ("retracted", "concern")
STATUSES = (*FLAGGED, "none_recorded", "unknown")
RETRACTION_TYPES = frozenset({"retraction", "withdrawal", "removal"})
CONCERN_TYPES = frozenset({"expression_of_concern", "partial_retraction"})
REINSTATEMENT_TYPE = "reinstatement"
# Some publishers say it only in the title. asserted_by of such a notice is "title"; it has no DOI and no date.
TITLE_MARKS = {"retracted": "retraction", "withdrawn": "withdrawal", "removed": "removal"}
_TITLE_MARK = re.compile(
    r"\s*(retracted|withdrawn|removed)(?:(?:\s+(?:article|chapter|paper|book))?\s*:|\s*$)", re.IGNORECASE
)
#: Why a status is unknown. The last three come from a look-up, the others from reading what is stored.
UNKNOWN_REASONS = (
    "no_doi", "unusable_doi", "not_looked_up", "doi_changed", "stale", "record_invalid", "not_found", "network", "answer_invalid",
)
NOTE = (
    "none_recorded means that Crossref listed no retraction or notice of concern for the DOI when it was asked. "
    "It does not show that the source is sound."
)
_DOI = re.compile(r"10\.\d{4,9}/[!-~]+")
_TOKEN = re.compile(r"[a-z][a-z0-9_-]{0,39}")


def sibling(stem: str) -> Any:
    return load_workspace_module(_SCRIPT_DIR, stem, cache=_SIBLINGS)


@dataclass(frozen=True)
class Settings:
    enabled: bool
    allow_network: bool
    max_age_days: int


def settings(config: Any) -> Settings:
    """The switch of this workspace; off where the section is absent. A section that cannot be read is an error.

    Reading a mistyped section as "off" would let a retracted source pass without a word.
    """
    integrations = config.get("integrations") if isinstance(config, dict) else None
    if not isinstance(integrations, dict) or "retractions" not in integrations:
        return Settings(False, False, DEFAULT_MAX_AGE_DAYS)
    section = integrations["retractions"]
    if not isinstance(section, dict):
        raise ValueError(f"{SWITCH} must be a mapping")
    unknown = sorted(str(key) for key in set(section) - {"enabled", "allow_network", "max_age_days"})
    if unknown:
        raise ValueError(f"{SWITCH} has unknown keys: {', '.join(unknown)}")
    enabled, allow_network = section.get("enabled", False), section.get("allow_network", False)
    if type(enabled) is not bool or type(allow_network) is not bool:
        raise ValueError(f"{SWITCH}.enabled and {SWITCH}.allow_network must be true or false")
    max_age = section.get("max_age_days", DEFAULT_MAX_AGE_DAYS)
    if type(max_age) is not int or not 1 <= max_age <= 3650:
        raise ValueError(f"{SWITCH}.max_age_days must be an integer from 1 to 3650")
    return Settings(enabled, allow_network, max_age)


def is_enabled(config: Any) -> bool:
    """Whether the switch is on. A section that cannot be read counts as on: lint reports it."""
    try:
        return settings(config).enabled
    except ValueError:
        return True


def sendable_doi(value: Any) -> str | None:
    """A DOI and nothing else, or ``None``. It is the only thing of a workspace that a look-up sends."""
    if isinstance(value, str) and len(value) <= MAX_DOI_LENGTH and _DOI.fullmatch(value):
        return value
    return None


def parsed_time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    for pattern in (STAMP_FORMAT, TIME_FORMAT):
        try:
            return datetime.strptime(value, pattern).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _token(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    token = value.strip().lower().replace(" ", "_")
    return token if _TOKEN.fullmatch(token) else None


def _date_of(value: Any) -> str | None:
    """``updated.date-parts`` of a notice as an ISO date; ``None`` where it states no whole date."""
    parts = value.get("date-parts") if isinstance(value, dict) else None
    first = parts[0] if isinstance(parts, list) and parts else None
    if not isinstance(first, list) or len(first) != 3 or not all(type(part) is int for part in first):
        return None
    try:
        return date(*first).isoformat()
    except (ValueError, OverflowError):
        return None


def status_of(notices: list[dict[str, Any]]) -> str:
    """What the listed notices make of a work. Corrections, errata and new versions change nothing."""
    retractions = [notice for notice in notices if notice["type"] in RETRACTION_TYPES]
    reinstatements = [notice for notice in notices if notice["type"] == REINSTATEMENT_TYPE]
    if retractions:
        # Only a reinstatement that is certainly the later of the two softens a retraction.
        retracted_on = [notice["date"] for notice in retractions]
        reinstated_on = [notice["date"] for notice in reinstatements if notice["date"]]
        if not (reinstated_on and all(retracted_on) and max(reinstated_on) >= max(retracted_on)):
            return "retracted"
    if retractions or reinstatements or any(notice["type"] in CONCERN_TYPES for notice in notices):
        return "concern"
    return "none_recorded"


def read_answer(payload: bytes, doi: str) -> tuple[str, list[dict[str, Any]], str | None]:
    """Status, notices and the reason for ``unknown`` from one answer of ``/works/{doi}``.

    The answer is data of another party. Whatever is not as expected makes it ``unknown``, except that a retraction
    or a concern that can be read is kept: an odd entry beside it must not hide it.
    """
    invalid = ("unknown", [], "answer_invalid")
    try:
        message = json.loads(payload.decode("utf-8"))["message"]
        if not isinstance(message["DOI"], str) or message["DOI"].lower() != doi.lower():
            return invalid
        listed = message.get("updated-by", [])
        titles = message.get("title")
        # A notice carries such a title too; ``update-to`` tells it from the work that it is about.
        marked = None if "update-to" in message or not isinstance(titles, list) else next(
            (match for title in titles if isinstance(title, str) and (match := _TITLE_MARK.match(title))), None
        )
    except (ValueError, KeyError, TypeError, RecursionError, AttributeError):
        return invalid
    if not isinstance(listed, list):
        return invalid
    notices: list[dict[str, Any]] = []
    damaged = len(listed) > MAX_NOTICES
    for entry in listed:
        kind = _token(entry.get("type")) if isinstance(entry, dict) else None
        if kind is None:
            damaged = True
            continue
        notice_doi = entry.get("DOI")
        notice = {
            "type": kind.replace("-", "_"),
            "doi": sendable_doi(notice_doi.lower()) if isinstance(notice_doi, str) else None,
            "date": _date_of(entry.get("updated")),
            "asserted_by": _token(entry.get("source")),
        }
        if notice not in notices:
            notices.append(notice)
    if marked:
        notices.insert(0, {"type": TITLE_MARKS[marked.group(1).lower()], "doi": None, "date": None,
                           "asserted_by": "title"})
    # The notices that decide come first, so that the cap never drops one of them.
    notices.sort(key=lambda notice: notice["type"] not in RETRACTION_TYPES | CONCERN_TYPES | {REINSTATEMENT_TYPE})
    status = status_of(notices)
    if damaged and status not in FLAGGED:
        return invalid
    return status, notices[:MAX_NOTICES], None


def _stored_record(value: dict[str, Any]) -> dict[str, Any]:
    """One stored line, checked. A line that cannot be read as written stands for ``unknown``."""
    source_id, doi = value["source_id"], sendable_doi(value.get("doi"))
    status, reason = value.get("status"), value.get("reason")
    notices = value.get("notices")
    checked_at = value.get("checked_at")
    valid = (
        doi is not None
        and status in STATUSES
        and (reason is None or reason in UNKNOWN_REASONS)
        and parsed_time(checked_at) is not None
        and isinstance(notices, list)
        and len(notices) <= MAX_NOTICES
        and all(
            isinstance(notice, dict)
            and set(notice) == {"type", "doi", "date", "asserted_by"}
            and _token(notice["type"]) == notice["type"]
            and (notice["doi"] is None or sendable_doi(notice["doi"]) is not None)
            and (notice["date"] is None or _iso_date(notice["date"]))
            and (notice["asserted_by"] is None or _token(notice["asserted_by"]) == notice["asserted_by"])
            for notice in notices
        )
    )
    if not valid:
        return {"source_id": source_id, "doi": doi, "status": "unknown", "checked_at": None, "notices": [],
                "reason": "record_invalid"}
    return {"source_id": source_id, "doi": doi, "status": status, "checked_at": checked_at, "notices": notices,
            "reason": reason}


def _iso_date(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def load_store(project_root: Path) -> tuple[dict[str, dict[str | None, dict[str, Any]]], list[str]]:
    """The stored lines per source id and DOI, and what of the file cannot be read.

    Where anything cannot be read, a retraction may be hidden in it: lint blocks and no look-up writes. A source has
    one line. It has more only where its DOI changed after a retraction or concern was recorded: that record stays.
    """
    path = project_root / STORE_PATH
    try:
        with path.open("rb") as handle:
            payload = handle.read(MAX_STORE_BYTES + 1)
    except FileNotFoundError:
        return {}, []
    except OSError as exc:
        return {}, [f"{STORE_PATH} cannot be read: {exc.strerror}"]
    if len(payload) > MAX_STORE_BYTES:
        return {}, [f"{STORE_PATH} is larger than {MAX_STORE_BYTES} bytes and is not read"]
    records: dict[str, dict[str | None, dict[str, Any]]] = {}
    problems: list[str] = []
    for number, line in enumerate(payload.split(b"\n"), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line.decode("utf-8"))
        except (ValueError, RecursionError):
            value = None
        if not (isinstance(value, dict) and isinstance(value.get("source_id"), str) and value["source_id"]):
            problems.append(f"{STORE_PATH} line {number} is not a record of a source")
            continue
        record = _stored_record(value)
        if record["checked_at"] is None:
            problems.append(f"{STORE_PATH} line {number} cannot be read as written")
        own = records.setdefault(record["source_id"], {})
        earlier = own.get(record["doi"])
        own[record["doi"]] = record if earlier is None else newest([earlier, record])
    return records, problems


def ran_ahead(record: dict[str, Any]) -> bool:
    """Whether the record is dated more than a day after now: its clock was wrong."""
    checked_at = parsed_time(record["checked_at"])
    return checked_at is not None and checked_at - datetime.now(timezone.utc) > timedelta(days=1)


def _rank(record: dict[str, Any]) -> tuple[datetime, int]:
    # Such a date says nothing about which answer is newer, and would otherwise hide every later one.
    checked_at = None if ran_ahead(record) else parsed_time(record["checked_at"])
    checked_at = checked_at or datetime.min.replace(tzinfo=timezone.utc)
    return checked_at, {"retracted": 2, "concern": 1}.get(record["status"], 0)


def newest(records: list[dict[str, Any]]) -> dict[str, Any]:
    """The record that counts among several for one DOI.

    The later answer wins, and a flagged one a tie. A failed look-up never replaces a retraction or concern. A record
    dated ahead of now ranks below every other.
    """
    answers = [record for record in records if record["status"] != "unknown"]
    best = max(answers, key=_rank, default=None)
    if best is not None and best["status"] in FLAGGED:
        return best
    return max([*([best] if best else []), *(r for r in records if r["status"] == "unknown")], key=_rank)


def _shown(record: dict[str, Any], reason: str | None) -> dict[str, Any]:
    return {**{key: record[key] for key in ("status", "doi", "checked_at", "notices")}, "reason": reason}


def state(
    own: dict[str | None, dict[str, Any]] | None,
    doi: str | None,
    max_age_days: int,
    now: datetime,
    elsewhere: Iterable[dict[str, Any]] = (),
) -> dict[str, Any]:
    """What is known today about a source whose metadata names ``doi``.

    ``own`` are the lines stored for the source, ``elsewhere`` those of other sources for the same DOI. A retraction
    or concern does not age, and it stands after a change or removal of the DOI (``doi_changed``) until Crossref has
    answered for the DOI that the source has now. ``none_recorded`` holds for ``max_age_days``.
    """
    own = own or {}

    def unknown(reason: str, checked_at: str | None = None) -> dict[str, Any]:
        return {"status": "unknown", "reason": reason, "doi": doi or None, "checked_at": checked_at, "notices": []}

    found = [*([own[doi]] if doi and doi in own else []), *elsewhere]
    current = newest(found) if found else None
    if current is not None and current["status"] in FLAGGED:
        return _shown(current, None)
    held = [record for other, record in own.items() if other != doi and record["status"] in FLAGGED]
    if held:
        flag = newest(held)
        if current is None or current["status"] == "unknown" or _rank(current)[0] <= _rank(flag)[0]:
            return _shown(flag, "doi_changed")
    if doi == UNUSABLE_DOI:
        return unknown("unusable_doi")
    if current is None:
        if not own:
            return unknown("no_doi" if doi is None else "not_looked_up")
        return unknown("record_invalid" if None in own else "doi_changed")
    if current["reason"] == "record_invalid":
        return unknown("record_invalid")
    if current["status"] == "none_recorded":
        age = (now - parsed_time(current["checked_at"])).total_seconds()
        if not -86400 <= age <= max_age_days * 86400:
            return unknown("stale", current["checked_at"])
    return _shown(current, current["reason"])


def current_state(
    source_id: str,
    records: dict[str, dict[str | None, dict[str, Any]]],
    dois: dict[str, str | None] | None,
    max_age_days: int,
    now: datetime,
) -> dict[str, Any]:
    """``state`` of a source from the whole store. A DOI counts for every source that names it.

    Where the DOIs cannot be read (``dois`` is None), a flagged record of the source stands.
    """
    own = records.get(source_id, {})
    if dois is None:
        flagged = [record for record in own.values() if record["status"] in FLAGGED]
        return _shown(newest(flagged), None) if flagged else state(own, None, max_age_days, now)
    doi = dois.get(source_id)
    elsewhere = [lines[doi] for other, lines in records.items() if other != source_id and doi and doi in lines]
    return state(own, doi, max_age_days, now, elsewhere)


def source_dois(project_root: Path, config: dict[str, Any]) -> dict[str, str | None]:
    """The DOI of every source of the manifest and the normalized records, as citation checks find it.

    ``None`` for a source without a DOI, ``UNUSABLE_DOI`` for one whose DOI field holds something else.
    """
    policies = sibling("_evidence_policies")
    inputs = policies.load_policy_inputs(project_root, config)
    dois: dict[str, str | None] = {}
    for source_id in sorted(set(inputs.manifest_records) | set(inputs.normalized_records)):
        field = policies.source_value(inputs, source_id, ("doi",))
        if field is None or (isinstance(field, str) and not field.strip()):
            dois[source_id] = sendable_doi(policies.citation_ids(inputs, source_id).get("doi"))
            continue
        # A query or fragment would be cut off in silence, or sent along.
        plain = isinstance(field, str) and "?" not in field and "#" not in field
        doi = sendable_doi(policies.normalize_citation_identifier("doi", field)) if plain else None
        dois[source_id] = doi or UNUSABLE_DOI
    return dois


def deciding_notices(notices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The notices that decide a status, one for each type, DOI and date, retractions first.

    The date counts too: many notices carry the DOI of the work itself.
    """
    deciding = RETRACTION_TYPES | CONCERN_TYPES | {REINSTATEMENT_TYPE}
    found: dict[tuple[str, str, str], dict[str, Any]] = {}
    for notice in notices:
        if notice["type"] in deciding:
            found.setdefault((notice["type"], notice["doi"] or "-", notice["date"] or "-"), notice)
    return [found[key] for key in sorted(found, key=lambda key: (key[0] not in RETRACTION_TYPES, key))]


def seen_items(source_id: str, found: dict[str, Any]) -> set[str]:
    """What a person accepts: each deciding notice by type, DOI and date, and that the source is retracted if it is.

    A later look-up that finds the same leaves an acceptance valid. A new notice, or a retraction after a concern,
    is an item that the acceptance does not hold.
    """
    items = {
        f"{source_id} {notice['type']} {notice['doi'] or '-'} {notice['date'] or '-'}"
        for notice in deciding_notices(found["notices"])
    }
    if found["status"] == "retracted":
        items.add(f"{source_id} retracted")
    return items


def notices_id(items: Iterable[str]) -> str:
    """The short name of what a person read, which an acceptance has to repeat."""
    return hashlib.sha256(ITEM_SEPARATOR.join(sorted(items)).encode("utf-8")).hexdigest()[:12]


ACCEPTED_FIELD = "accepted_notices"
ITEM_SEPARATOR = " | "


def covered(entries: Any, items: Iterable[str]) -> bool:
    """Whether the accepted reviews among ``entries`` hold every one of ``items``."""
    wanted = set(items)
    if not wanted or not isinstance(entries, list):
        return False
    accepted: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("policy") != REVIEW_POLICY or entry.get("verdict") != "accepted":
            continue
        if isinstance(entry.get(ACCEPTED_FIELD), str):
            accepted.update(entry[ACCEPTED_FIELD].split(ITEM_SEPARATOR))
    return wanted <= accepted


def _current_dois(project_root: Path, config: dict[str, Any]) -> dict[str, str | None] | None:
    try:
        return source_dois(project_root, config)
    except (Exception, SystemExit):  # a damaged input must not hide a stored retraction
        return None


def cited_sources(project_root: Path, frontmatter: dict[str, Any], page: Path) -> set[str]:
    """What an answer cites, as the export has it: the page, its answer page and its grounding entries."""
    export = sibling("export_answers")
    _answer_page, _summary, ids = export.resolve_answer(page, frontmatter, project_root, page.stem, [])
    grounding = frontmatter.get("grounding")
    quoted = [entry.get("source_id") for entry in grounding if isinstance(entry, dict)] \
        if isinstance(grounding, list) else []
    return {
        value.strip()
        for value in (*export.string_list(frontmatter.get("source_ids")), *ids, *quoted)
        if isinstance(value, str) and value.strip()
    }


def question_pages(project_root: Path, config: dict[str, Any]) -> list[Path]:
    directory = sibling("question_status").questions_directory(project_root, config)
    return sorted(directory.glob("*.md")) if directory.is_dir() else []


def cited_findings(
    project_root: Path, config: dict[str, Any], pages: Iterable[Path] | None = None, *, now: datetime | None = None
) -> list[dict[str, Any]]:
    """One row per source that an answered question among ``pages`` cites, with what is known about it.

    Call it only where the switch is on and readable.
    """
    questions = sibling("question_status")
    citing: dict[str, list[tuple[str, dict[str, Any], Path]]] = {}
    for page in question_pages(project_root, config) if pages is None else pages:
        try:
            frontmatter = questions.load_frontmatter(page)
        except (OSError, UnicodeError, SystemExit, ValueError):
            continue  # lint reports a page it cannot read
        if not frontmatter or frontmatter.get("type") != "question" or frontmatter.get("status") != "answered":
            continue
        for source_id in cited_sources(project_root, frontmatter, page):
            citing.setdefault(source_id, []).append((page.stem, frontmatter, page))
    if not citing:
        return []
    dois = _current_dois(project_root, config)
    records, _problems = load_store(project_root)
    max_age = settings(config).max_age_days
    moment = now or datetime.now(timezone.utc)
    rows = []
    for source_id in sorted(citing):
        found = current_state(source_id, records, dois, max_age, moment)
        items = seen_items(source_id, found) if found["status"] in FLAGGED else set()
        rows.append({
            "source_id": source_id,
            **found,
            "questions": [
                {"slug": slug, "page": page, "accepted": covered(frontmatter.get("human_reviews"), items)}
                for slug, frontmatter, page in citing[source_id]
            ],
        })
    return rows


def flagged_sources(project_root: Path, config: dict[str, Any], page: Path) -> list[dict[str, Any]]:
    """The flagged sources of a question with what a review would accept now, one entry for each.

    Empty where the switch is off or unreadable, so that reviews then behave as without this module.
    """
    try:
        switch = settings(config)
    except ValueError:
        return []
    frontmatter = sibling("question_status").load_frontmatter(page) if switch.enabled else None
    if not frontmatter:
        return []
    records, _problems = load_store(project_root)
    dois = _current_dois(project_root, config)
    flagged = []
    for source_id in sorted(cited_sources(project_root, frontmatter, page)):
        found = current_state(source_id, records, dois, switch.max_age_days, datetime.now(timezone.utc))
        if found["status"] in FLAGGED:
            items = seen_items(source_id, found)
            flagged.append({"source_id": source_id, "notices_id": notices_id(items), "items": sorted(items),
                            "description": describe({"source_id": source_id, **found}, [page.stem])})
    return flagged


def flagged_states(project_root: Path, config: dict[str, Any], source_ids: Iterable[str]) -> dict[str, dict[str, Any]]:
    """Those of the sources that are retracted or have a notice of concern now; none while the switch is off."""
    try:
        switch = settings(config)
    except ValueError:
        return {}
    if not switch.enabled:
        return {}
    records, _problems = load_store(project_root)
    dois = _current_dois(project_root, config)
    now = datetime.now(timezone.utc)
    states = {
        source_id: current_state(source_id, records, dois, switch.max_age_days, now) for source_id in set(source_ids)
    }
    return {source_id: found for source_id, found in states.items() if found["status"] in FLAGGED}


def flagged_evidence(
    project_root: Path, config: dict[str, Any], claims: list[dict[str, Any]], *, inventory: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """One row for each piece of evidence that keeps a strict claim from being released, its premises' included.

    As at publication, a flagged source does not count against an answered question whose reviews accept its notices. A
    premise is judged by its own question as well.
    """
    by_id = {claim["id"]: claim for claim in inventory}

    def pieces(claim: dict[str, Any]) -> list[tuple[dict[str, Any], str]]:
        found, waiting, seen = [], [claim], set()
        while waiting:
            current = waiting.pop(0)
            if current["id"] not in seen:
                seen.add(current["id"])
                found += [(evidence, current["question_slug"]) for evidence in current["evidence"]]
                waiting += [by_id[name] for name in current.get("premises", []) if name in by_id]
        return found

    cited = [(claim, pieces(claim)) for claim in claims]
    flagged = flagged_states(
        project_root, config, [evidence["source_id"] for _claim, found in cited for evidence, _slug in found])
    if not flagged:
        return []
    questions = sibling("question_status")
    directory = questions.questions_directory(project_root, config)

    def reviews(slug: str) -> Any:
        page = directory / f"{slug}.md"
        frontmatter = (questions.load_frontmatter(page) if page.is_file() else None) or {}
        return frontmatter.get("human_reviews") if frontmatter.get("status") == "answered" else None

    rows = []
    for claim, found in cited:
        for index, (evidence, slug) in enumerate(found):
            state_now = flagged.get(evidence["source_id"])
            if state_now is None or any(
                covered(reviews(name), seen_items(evidence["source_id"], state_now)) for name in {claim["question_slug"], slug}
            ):
                continue
            rows.append({
                "claim_id": claim["id"], "evidence_index": index, "source_id": evidence["source_id"],
                "result": state_now["status"],
                "notices": [{key: notice[key] for key in ("type", "doi", "date")}
                            for notice in deciding_notices(state_now["notices"])[:10]],
            })
    return rows


def describe(row: dict[str, Any], slugs: list[str]) -> str:
    """The source, the notices that decide, their dates, the id to accept them by, and who cites the source."""
    notices = deciding_notices(row["notices"])
    named = "; ".join(
        f"{notice['type']} notice {notice['doi'] or 'without DOI'} of {notice['date'] or 'no stated date'}"
        + (f", asserted by {notice['asserted_by']}" if notice["asserted_by"] else "")
        for notice in notices[:10]
    )
    if len(notices) > 10:
        named += f"; and {len(notices) - 10} more (check_retractions.py --source-id {row['source_id']} lists them)"
    what = "is retracted" if row["status"] == "retracted" else "has a notice of concern"
    moved = ", found before the DOI of the source changed" if row.get("reason") == "doi_changed" else ""
    return (
        f"{row['source_id']} {what} (DOI {row['doi']}{moved}): {named or 'no notice listed'}. "
        f"Notices id {notices_id(seen_items(row['source_id'], row))}. "
        f"Cited by the answered question(s) {', '.join(slugs)}."
    )


def summary(rows: list[dict[str, Any]], limit: int = 50) -> dict[str, Any]:
    """The counts of the plain readiness report. It holds no verdict; lint is what decides."""
    unknown = [{"source_id": row["source_id"], "reason": row["reason"]} for row in rows if row["status"] == "unknown"]
    return {
        "cited_sources": len(rows),
        "counts": {status: sum(row["status"] == status for row in rows) for status in STATUSES},
        "accepted_by_review": sum(
            row["status"] in FLAGGED and all(question["accepted"] for question in row["questions"]) for row in rows
        ),
        "unknown": unknown[:limit],
        "unknown_omitted": max(0, len(unknown) - limit),
        "note": NOTE,
    }
