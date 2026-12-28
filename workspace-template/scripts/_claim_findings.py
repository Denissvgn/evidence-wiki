#!/usr/bin/env python3
"""What the checks on claims find in grounded claims.

``verify_quotes`` asks whether a quote stands in its record. ``_core_claims.check_claims`` also asks whether it stands
there whole, what stands in front of it and whether the numbers of the claim are in the evidence. This module hands
grounded claims to that check and words the answer. One kind of finding also blocks, and it does so through the quote
check, which asks ``QuoteCuts`` here: a quote that cuts a number or a word. No result, verdict, reason or exit code
depends on any other finding, and what cannot be checked is reported with its reason; nothing here ends a command.

A quote is looked for as the quote check looks for it: in the body of its record, and in the title only for a location
hint that means the title. The title is given beside the body all the same, so that a number that stands in it is found.
"""

from __future__ import annotations

import json
import re
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from types import ModuleType
from typing import Any

import _core_claims
import _core_numbers
import _core_quotes

# The findings on which something depends: the quote check does not verify a quote that has one.
BLOCKING = ("quote_cuts_number", "quote_cuts_word")
NOTICE = (
    "One kind of finding blocks, through the quote check: a quote that cuts a number or a word does not verify. All "
    "other findings are information: no result, verdict, reason or exit code depends on them. "
    "verified and ship do not mean that nothing was found, and no finding does not mean that a claim is true: "
    "whether a claim means the same as its quote, and whether a source is right, are not checked."
)
# Why a claim, or the numbers of a claim, were not checked, beside the refusals of the check itself.
REASONS = {
    "anchor_evidence": "An entry with an anchor has no quote, so it cannot be checked this way.",
    "anchored_numbers": "The claim also rests on an anchor, whose value is not read here, so its numbers were not checked.",
    "computed_values": "The claim states calculated values, which this check does not read, so its numbers were not checked.",
    "premises": "The claim also rests on other claims, so its numbers were not checked.",
    "no_quote": "The claim has no quote to check.",
    "source_not_normalized": "A quoted source has no normalized record.",
    "record_unreadable": "The normalized record of a quoted source could not be read.",
    "grounding_invalid": "The grounding of the question is invalid.",
    "verification_failed": "The quote check of the question could not run.",
    "evidence_invalid": "The evidence of the claim is invalid.",
    "check_failed": "The check could not be run.",
}
# Returns the frontmatter and body of a source's normalized record, or ``None`` if it has none.
RecordReader = Callable[[str], "tuple[dict[str, Any], str] | None"]
# Whether usage restrictions are configured for a source with this record.
Restriction = Callable[[str, "dict[str, Any]"], bool]
# Warnings with which the normalizer says that it left text out of a record.
_TEXT_LEFT_OUT = (
    "extraction truncated", "row scan truncated", "may be incomplete", "include file not found",
    "include depth exceeded", "include path resolves outside", "cannot read include file",
    "row(s) do not match the", "content is omitted from this rendering",
)  # fmt: skip
# A table record shows a sample of the rows: these lines say how many there are and how many it shows.
_TABLE_ROWS = re.compile(r"^Data rows: (\d+)$.*?^Sample rows \(first (\d+)\):$", re.MULTILINE | re.DOTALL)
# So many groups of claims are looked at for the one that fits a request best.
_LOOK_AHEAD = 256


def record_reader(
    path_of: Callable[[str], Path], read: Callable[[Path], tuple[dict[str, Any], str]]
) -> RecordReader:
    """A reader that finds and reads records as its caller does, and returns ``None`` for a source without one."""
    def record(source_id: str) -> tuple[dict[str, Any], str] | None:
        path = path_of(source_id)
        return read(path) if path.is_file() else None

    return record


def usage_restriction(root: Path, config: dict[str, Any], load_gate: Callable[[], ModuleType]) -> Restriction:
    """Whether usage restrictions are configured for a source: in the workspace, its record or its manifest entry.

    ``load_gate`` returns the script that reads usage declarations; it is asked only when a finding would show a
    text of a source. What cannot be read counts as restricted.
    """
    declared_in_manifest: set[str] | None = None

    def restricted(source_id: str, frontmatter: dict[str, Any]) -> bool:
        nonlocal declared_in_manifest
        try:
            gate = load_gate()

            def declares(documents: list[dict[str, Any]]) -> bool:
                return bool(gate.claims(documents, ["retrieval", "export"])[2] or gate.requires_authority(documents))

            if gate.configured(config) or declares([frontmatter]):
                return True
            if declared_in_manifest is None:
                sources = config.get("sources") if isinstance(config.get("sources"), dict) else {}
                manifest = Path(root) / sources.get("manifest_path", "sources/manifest.jsonl")
                lines = manifest.read_text(encoding="utf-8").splitlines() if manifest.is_file() else []
                entries = [json.loads(line) for line in lines if line.strip()]
                declared_in_manifest = {entry.get("id") for entry in entries if declares([entry])}
            return source_id in declared_in_manifest
        except (Exception, SystemExit):
            return True

    return restricted


def _reason(code: str, source_id: str | None = None, message: str | None = None) -> dict[str, Any]:
    reason = {"code": code, "message": message or REASONS[code]}
    return reason if source_id is None else {**reason, "source_id": source_id}


def _title_hint(hint: str) -> bool:
    return _core_quotes.resolve_anchor({}, "", hint)[1]["type"] == "title"


def _complete(frontmatter: dict[str, Any], body: str) -> bool:
    """Whether a record holds the whole text of its source, as far as the record itself says."""
    # A LaTeX record is also called partial when it only has no abstract.
    named_partial = frontmatter.get("status") == "partial" and not (
        frontmatter.get("extraction_method") == "latex" and body.strip()
    )
    if named_partial or frontmatter.get("status") in ("stubbed", "failed") or frontmatter.get("needs_ocr") is True:
        return False
    coverage = frontmatter.get("rendered_coverage")
    if isinstance(coverage, dict):
        total, rendered = coverage.get("total_values"), coverage.get("rendered_values")
        if isinstance(total, int) and isinstance(rendered, int) and rendered < total:
            return False
    warnings = frontmatter.get("parse_warnings")
    if isinstance(warnings, list) and any(left in str(warning) for warning in warnings for left in _TEXT_LEFT_OUT):
        return False
    if frontmatter.get("extraction_method") == "table_text":
        rows = _TABLE_ROWS.search(body)
        return rows is not None and rows[1] == rows[2] and "\u2026" not in body  # no row left out, no cell cut
    return True


@dataclass(frozen=True)
class _Record:
    body: str
    title: str | None
    complete: bool
    frontmatter: dict[str, Any]

    @property
    def texts(self) -> list[str]:
        return [self.body] if self.title is None else [self.body, self.title]


def _as_record(frontmatter: dict[str, Any], body: str, complete: bool) -> _Record:
    title = frontmatter.get("title")
    named = title if isinstance(title, str) and title.strip() else None
    return _Record(body, named, complete, frontmatter)


class _Records:
    """The records of one run, each asked for once."""

    def __init__(self, read_record: RecordReader, restricted: Restriction | None) -> None:
        self._read, self._restricted = read_record, restricted
        self._records: dict[str, tuple[_Record | None, str | None]] = {}
        self._hidden: dict[str, bool] = {}
        self._sizes: dict[str, int] = {}

    def get(self, source_id: str) -> tuple[_Record | None, str | None]:
        """The record of a source, or why there is none."""
        if source_id not in self._records:
            try:
                record = self._read(source_id)
                if record is None:
                    self._records[source_id] = None, "source_not_normalized"
                else:
                    frontmatter, body = record
                    self._records[source_id] = _as_record(frontmatter, body, _complete(frontmatter, body)), None
            except (Exception, SystemExit):
                self._records[source_id] = None, "record_unreadable"
        return self._records[source_id]

    def size(self, source_id: str) -> int:
        """The bytes of the texts of a source, as the check counts them."""
        if source_id not in self._sizes:
            self._sizes[source_id] = sum(len(text.encode("utf-8", "surrogatepass")) for text in self.get(source_id)[0].texts)
        return self._sizes[source_id]

    def hidden(self, source_id: str) -> bool:
        """Whether a finding must not show a text of this source."""
        if self._restricted is None:
            return False
        if source_id not in self._hidden:
            self._hidden[source_id] = self._restricted(source_id, self.get(source_id)[0].frontmatter)
        return self._hidden[source_id]


def _request(batch: list[dict[str, Any]], records: _Records) -> dict[str, Any]:
    sources = {entry["source_id"]: records.get(entry["source_id"])[0] for claim in batch for _, entry in claim["quotes"]}

    def location(entry: dict[str, Any]) -> dict[str, Any] | None:
        record, hint = sources[entry["source_id"]], entry.get("location_hint")
        if hint:
            if record.title is not None and _title_hint(hint):
                return {"text_index": 1, "start": 0, "end": len(record.title)}
            if record.title is not None and _core_quotes.resolve_anchor({}, record.title, hint)[0] is not None:
                # A title such as "Page 2" would count as a second page with this name.
                part = _core_quotes.resolve_anchor({}, record.body, hint)[0]
                start = record.body.find(part) if part else -1
                if start >= 0:
                    return {"text_index": 0, "start": start, "end": start + len(part)}
            return {"hint": hint}
        # Without a location a quote is looked for in the body only. The body is named as the part to search where the
        # title holds the quote as well; naming it always would make the check copy the body for nothing.
        if record.title is None or not record.body:
            return None
        if not _core_quotes.quote_match(record.title, entry["quote"])["occurrence_count"]:
            return None
        return {"text_index": 0, "start": 0, "end": len(record.body)}

    return {
        "schema_version": "evidence-check-claims-request/v1",
        "sources": [
            {"id": source_id, "complete": record.complete, "texts": record.texts}
            for source_id, record in sources.items()
        ],
        "claims": [
            {
                "id": str(index),
                "text": claim["text"],
                "evidence": [
                    {"source": entry["source_id"], "quote": entry["quote"], "location": location(entry), "absent_from": []}
                    for _, entry in claim["quotes"]
                ],
                "calculations": [],
            }
            for index, claim in enumerate(batch)
        ],
    }


class QuoteCuts:
    """Whether quotes of one record cut a number or a word. What is made of the record serves every quote asked about.

    The record is taken as all there is, also where it says that text is missing from it: a quote verifies against the
    text that is retained, so what that text cuts is cut, whatever the whole source may hold elsewhere.
    """

    def __init__(self, frontmatter: dict[str, Any], body: str) -> None:
        self._record = _as_record(frontmatter, body, True)
        self._source: _core_claims._Source | None = None

    @cached_property
    def incomplete(self) -> bool:
        """Whether the record says that text of its source is missing from it."""
        return not _complete(self._record.frontmatter, self._record.body)

    def of(self, entry: dict[str, Any]) -> str | None:
        """``number`` or ``word`` for a quote of this record that stands nowhere whole, else ``None``.

        ``None`` also if the check cannot run, for a limit of the check or a text it cannot read. ``claim_checks``
        then says why.
        """
        source_id = entry["source_id"]
        try:
            # The quote alone: the claim beside it and its numbers say nothing about where the quote ends.
            request = _request([{"text": "", "quotes": [(0, entry)]}], {source_id: (self._record, None)})
            refused, sources = _core_claims._prepared("check_claims", request)
            if refused is not None:
                return None
            self._source = self._source or sources[source_id]
            given = request["claims"][0]["evidence"][0]
            found = _core_claims._Evidence(given, "", {source_id: self._source}).findings
        except Exception:
            return None
        cuts = [finding["code"] for finding in found if finding["code"] in BLOCKING]
        return cuts[0].removeprefix("quote_cuts_") if cuts else None


def _check(batch: list[dict[str, Any]], records: _Records) -> None:
    """Give every claim of a batch its findings, or the reason it has none.

    A request that the check refuses, for a limit of one claim or of all together, is halved until the claim
    that cannot be checked is alone.
    """
    try:
        result = _core_claims.check_claims(_request(batch, records))
        refused = result["refusal"]
        reason = None
        if refused is not None:
            limit = "" if refused["limit"] is None else f" The limit is {refused['limit']}."
            reason = _reason(refused["code"], message=_core_claims.REFUSALS[refused["code"]] + limit)
    except Exception as exc:  # a finding is information: a fault here must not end the command that reports it
        reason = _reason("check_failed", message=f"{REASONS['check_failed']} It failed with {type(exc).__name__}.")
    if reason is not None:
        if len(batch) > 1:
            half = len(batch) // 2
            _check(batch[:half], records)
            _check(batch[half:], records)
        else:
            batch[0]["reasons"].append(reason)
        return
    for claim, row in zip(batch, result["claims"], strict=True):
        claim["findings"], claim["gaps"] = row["findings"], row["not_checked"]


def _prepare(claim: dict[str, Any], records: _Records) -> bool:
    """Set what a claim is checked with. ``False`` if it cannot be checked, with the reasons on the claim."""
    claim["quotes"] = [(index, entry) for index, entry in claim["evidence"] if entry.get("form") != "anchor"]
    anchored = len(claim["quotes"]) != len(claim["evidence"])
    claim["numbers_unread"] = [*(["anchored_numbers"] if anchored else []), *claim["unread"]]
    if not claim["quotes"]:
        claim["reasons"].append(_reason("anchor_evidence" if anchored else "no_quote"))
        return False
    claim["sources"] = tuple(sorted({entry["source_id"] for _, entry in claim["quotes"]}))
    for source_id in claim["sources"]:
        missing = records.get(source_id)[1]
        if missing is not None:
            claim["reasons"].append(_reason(missing, source_id))
    return not claim["reasons"]


def _cost(claim: dict[str, Any], records: _Records) -> dict[str, int]:
    """What a claim counts toward the limits of a request, apart from the texts of its sources."""
    texts = {source_id: len(records.get(source_id)[0].texts) for source_id in claim["sources"]}
    numbers = len(_core_numbers.read_numbers(claim["text"])) if isinstance(claim["text"], str) else 0
    searched = sum(records.size(entry["source_id"]) + 4096 * texts[entry["source_id"]] for _, entry in claim["quotes"])
    return {
        "claims": 1,
        "quotes": len(claim["quotes"]),
        "numbers": numbers,
        "search_bytes": searched + 4096 * numbers * sum(texts.values()),
    }


class _Room:
    """The claims of one request, and how much of the limits of the check they use."""

    def __init__(self, records: _Records) -> None:
        self._records = records
        self.claims: list[dict[str, Any]] = []
        self.sources: set[str] = set()
        self._used = dict.fromkeys(("claims", "quotes", "numbers", "search_bytes", "text_bytes"), 0)

    def added(self, names: tuple[str, ...]) -> int:
        return sum(self._records.size(name) for name in names if name not in self.sources)

    def fits(self, names: tuple[str, ...], cost: dict[str, int]) -> bool:
        """Whether a claim on these sources has room. A request with no claim yet takes any."""
        limits = _core_claims.LIMITS
        return not self.claims or (
            len(self.sources.union(names)) <= limits["sources"]
            and self._used["text_bytes"] + self.added(names) <= limits["text_bytes"]
            and all(self._used[key] + amount <= limits[key] for key, amount in cost.items())
        )

    def add(self, claim: dict[str, Any], names: tuple[str, ...], cost: dict[str, int]) -> None:
        self._used["text_bytes"] += self.added(names)
        self.sources.update(names)
        for key, amount in cost.items():
            self._used[key] += amount
        self.claims.append(claim)


def _next_group(window: list[tuple[tuple[str, ...], deque]], room: _Room) -> int | None:
    """Of the groups with room for a claim, the one whose text brings the most claims for each byte it adds."""
    missing = [frozenset(names) - room.sources for names, _ in window]
    brought: dict[frozenset[str], int] = {}
    for lacked, (_, waiting) in zip(missing, window, strict=True):
        brought[lacked] = brought.get(lacked, 0) + len(waiting)
    best, value = None, 0.0
    for position, (lacked, (names, waiting)) in enumerate(zip(missing, window, strict=True)):
        if not room.fits(names, waiting[0][1]):
            continue
        if not lacked:
            return position
        score = brought[lacked] / max(1, room.added(names))
        if best is None or score > value:
            best, value = position, score
    return best


def _batches(claims: list[dict[str, Any]], records: _Records) -> Iterator[list[dict[str, Any]]]:
    """The claims in few requests within the limits of the check, those on the same texts together.

    The check indexes the texts of a source once for each request, so a request takes on claims whose sources it
    holds, or else those that add the most claims for their text. A claim over a limit by itself goes alone.
    """
    groups: dict[tuple[str, ...], deque] = {}
    for claim in claims:
        groups.setdefault(claim["sources"], deque()).append((claim, _cost(claim, records)))
    pending = list(groups.items())
    while pending:
        room = _Room(records)
        while pending:
            position = _next_group(pending[:_LOOK_AHEAD], room) if room.claims else 0
            if position is None:
                break
            names, waiting = pending[position]
            while waiting and room.fits(names, waiting[0][1]):
                claim, cost = waiting.popleft()
                room.add(claim, names, cost)
            if not waiting:
                del pending[position]
        yield room.claims


def _check_all(claims: Iterable[dict[str, Any]], records: _Records) -> None:
    """Check the claims of all questions. What a claim is found to have does not depend on the claims beside it."""
    checkable = []
    for claim in claims:
        claim["findings"], claim["gaps"], claim["reasons"] = None, [], []
        try:
            if _prepare(claim, records):
                checkable.append(claim)
        except Exception as exc:  # entries of another shape than the quote check leaves
            claim["quotes"], claim["numbers_unread"] = [], []
            claim["reasons"] = [_reason("check_failed", message=f"{REASONS['check_failed']} It failed with {type(exc).__name__}.")]
    for batch in _batches(checkable, records):
        _check(batch, records)


def _findings(
    claim: dict[str, Any], records: _Records, evidence_path: str, text_path: str
) -> list[dict[str, Any]]:
    """The findings of one claim, with each place named in the terms of the report that carries them."""
    found = []
    for finding in claim["findings"]:
        # A place is /claims/<n>/<field> or /claims/<n>/evidence/<quote>/<field>.
        _, _, _, *parts = finding["place"]["path"].split("/")
        code = finding["code"]
        if code == "quote_not_at_location":
            entry = claim["quotes"][int(parts[1])][1]
            record = records.get(entry["source_id"])[0]
            # The quote check says "not at the location" of a quote that the body holds. One that only the title holds
            # is not found, as it is without the title beside the body.
            if not _core_quotes.quote_match(record.body, entry["quote"])["occurrence_count"]:
                code = "quote_not_found" if record.complete else "quote_not_in_given_part"
                parts = [*parts[:2], "quote"]
        if parts == ["text"]:
            if claim["numbers_unread"]:
                continue
            path = text_path
        elif parts[0] == "evidence" and len(parts) > 2:
            path = "/".join(["", evidence_path, str(claim["quotes"][int(parts[1])][0]), *parts[2:]])
        else:
            path = "/".join(["", *parts])
        seen = finding["seen"]
        if seen is not None and seen.get("text") is not None and records.hidden(seen["source"]):
            seen = {**seen, "text": None}  # the place stays; the text of a restricted source is not shown here
        known = _core_claims.FINDINGS[code]
        found.append({
            "code": code,
            "level": known["level"],
            "rule": known["rule"],
            "message": known["meaning"],
            "next_step": known["next_step"],
            "place": {**finding["place"], "path": path},
            "seen": seen,
        })
    return found


def _row(claim: dict[str, Any], records: _Records, evidence_path: str, text_path: str) -> dict[str, Any]:
    if claim["findings"] is None:
        return {"status": "not_checked", "reasons": claim["reasons"], "findings": [], "not_checked": []}
    gaps = claim["gaps"]
    return {
        "status": "partly_checked" if claim["numbers_unread"] else "checked",
        "reasons": [_reason(code) for code in claim["numbers_unread"]],
        "findings": _findings(claim, records, evidence_path, text_path),
        # What the check says it says nothing about; ``numbers`` as well where they were left alone here.
        "not_checked": [*gaps, "numbers"] if claim["numbers_unread"] and "numbers" not in gaps else list(gaps),
    }


def _block(questions: Iterable[dict[str, Any]], budget: int | None) -> dict[str, Any]:
    """Count every claim and list those with something to say, as far as ``budget`` bytes reach."""
    names = ("claims", "checked", "partly_checked", "not_checked", *reversed(_core_claims.LEVELS), "questions_not_checked")
    counts = dict.fromkeys(names, 0)
    listed, omitted, used, gaps = [], 0, 0, {}
    for question in questions:
        counts["questions_not_checked"] += "reason" in question
        shown = []
        for row in question["claims"]:
            counts["claims"] += 1
            counts[row["status"]] += 1
            for gap in row["not_checked"]:
                gaps[gap] = gaps.get(gap, 0) + 1
            for finding in row["findings"]:
                counts[finding["level"]] += 1
            if row["status"] == "checked" and not row["findings"]:
                continue
            used += 0 if budget is None else len(json.dumps(row)) + len(question["slug"]) + 64
            if budget is not None and used > budget:
                omitted += 1
            else:
                shown.append(row)
        if shown or "reason" in question:
            listed.append({**question, "claims": shown})
    return {
        "blocking": list(BLOCKING),
        "notice": NOTICE,
        "counts": counts,
        "not_checked_counts": dict(sorted(gaps.items())),
        "omitted_claims": omitted,
        "questions": listed,
    }


def grounding_report(
    questions: Iterable[tuple[str, list[dict[str, Any]], str | None]],
    read_record: RecordReader,
    *,
    restricted: Restriction | None = None,
    budget: int | None = None,
) -> dict[str, Any]:
    """What the checks find in the grounding of questions, each given as slug, entries and the quote check's error.

    Entries of one question whose claim texts differ only in blanks and line breaks, or not at all, are one claim with
    several pieces of evidence. A place ``/grounding/<n>/<field>`` is about entry ``n`` of the question's grounding,
    and ``/claim`` about the claim text. The error is the code with which the quote check refused the question, or
    ``None``.
    """
    grouped = []
    for slug, entries, error in questions:
        question: dict[str, Any] = {"slug": slug, "claims": []}
        if error:
            code = {"GROUNDING_INVALID": "grounding_invalid", "PAGE_INVALID": "record_unreadable"}.get(
                error, "verification_failed"
            )
            question["reason"] = _reason(code)
        claims: dict[str, dict[str, Any]] = {}
        try:
            for index, entry in enumerate(entries):
                text = entry["claim"]
                claim = claims.setdefault(" ".join(text.split()), {"text": text, "evidence": [], "unread": []})
                claim["evidence"].append((index, entry))
        except Exception:  # entries of another shape than the quote check leaves, as a report read from a file may have
            question["reason"], claims = _reason("check_failed"), {}
        grouped.append((question, list(claims.values())))
    records = _Records(read_record, restricted)
    _check_all([claim for _, claims in grouped for claim in claims], records)
    for question, claims in grouped:
        question["claims"] = [
            {
                "claim": claim["text"],
                "grounding": [index for index, _ in claim["evidence"]],
                **_row(claim, records, "grounding", "/claim"),
            }
            for claim in claims
        ]
    return _block([question for question, _ in grouped], budget)


def strict_report(
    claims: Iterable[dict[str, Any]],
    entries_of: Callable[[dict[str, Any]], list[dict[str, Any]]],
    read_record: RecordReader,
    *,
    budget: int,
) -> dict[str, Any]:
    """What the checks find in the claims of a strict claims file, without any text of a claim or a source.

    Strict publication shows the content of accepted claims only, so a claim is named by its id here and a finding by
    its code and offsets. A place ``/evidence/<n>/<field>`` is about evidence ``n`` of the claim, ``/text`` about its
    text. ``entries_of`` returns the grounding entries of a claim as the quote check validates them.
    """
    questions: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
    for claim in claims:
        unread = [*(["computed_values"] if claim.get("calculations") else []), *(["premises"] if claim["premises"] else [])]
        try:
            entries, invalid = entries_of(claim), False
        except (Exception, SystemExit):
            entries, invalid = [], True
        prepared = {"text": claim["text"], "evidence": list(enumerate(entries)), "unread": unread, "invalid": invalid}
        questions.setdefault(claim["question_slug"], []).append((claim, prepared))
    records = _Records(read_record, None)
    _check_all([prepared for rows in questions.values() for _, prepared in rows], records)
    checked = []
    for slug, rows in questions.items():
        shown = []
        for claim, prepared in rows:
            row = _row(prepared, records, "evidence", "/text")
            if prepared["invalid"]:
                row["reasons"] = [_reason("evidence_invalid")]
            shown.append({
                "claim_id": claim["id"],
                "status": row["status"],
                "reasons": [{"code": reason["code"], "message": reason["message"]} for reason in row["reasons"]],
                "findings": [
                    {**{key: finding[key] for key in ("code", "level", "rule", "message", "next_step")},
                     "place": {key: finding["place"][key] for key in ("path", "start", "end")}}
                    for finding in row["findings"]
                ],
                "not_checked": row["not_checked"],
            })
        checked.append({"slug": slug, "claims": shown})
    return _block(checked, budget)


def beside_strict_publication(
    strict: ModuleType, verifier: ModuleType, root: Path, config: dict[str, Any], document: dict[str, Any]
) -> dict[str, Any] | None:
    """What the checks find in the strict claims, to stand beside a strict publication in ``document``.

    It is no part of the publication: no record, review or identity holds it, and nothing is decided on it. ``None``
    where the report would exceed the bound of a strict report. ``strict`` and ``verifier`` are the scripts that own
    the claims file and the quote check.
    """
    def size(value: Any) -> int:
        return len(json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8"))

    try:
        try:
            policy = strict.resolve_policy(root, config)
            path = Path(root) / policy["claims_path"]
            claims = strict.claims_document(strict.json_document(path.read_bytes()))["claims"]

            def entries_of(claim: dict[str, Any]) -> list[dict[str, Any]]:
                entries = [strict.grounding_entry(claim, evidence) for evidence in claim["evidence"]]
                return verifier.grounding_entries({"grounding": entries}, claim["question_slug"])

            read = record_reader(
                lambda source_id: verifier.normalized_record_path(root, config, source_id)[0],
                verifier.EvidenceCache().record,
            )
            block = strict_report(claims, entries_of, read, budget=max(0, strict.MAX_BYTES - size(document) - 4096))
        except (Exception, SystemExit):
            block = {**_block([], None), "reason": _reason("check_failed")}
        return block if size({**document, "claim_checks": block}) < strict.MAX_BYTES else None
    except (Exception, SystemExit):  # nothing here may end the command that reports the publication
        return None


def text_lines(block: dict[str, Any]) -> list[str]:
    """The block as lines of a text report."""
    counts = block["counts"]
    lines = [
        "Claim findings (only a cut number or word blocks, through the quote check)",
        ", ".join(f"{name}={counts[name]}" for name in counts),
    ]
    if block["not_checked_counts"]:
        gaps = ", ".join(f"{name}={count}" for name, count in block["not_checked_counts"].items())
        lines.append(f"Not checked, by number of claims: {gaps}")
    for question in block["questions"]:
        if "reason" in question:
            lines.append(f"- {question['slug']}: not checked ({question['reason']['code']})")
        for row in question["claims"]:
            where = f"- {question['slug']}: {row['claim']}"
            lines.append(where if row["status"] == "checked" else f"{where} [{row['status']}]")
            lines += [f"  - not checked ({reason['code']}): {reason['message']}" for reason in row["reasons"]]
            lines += [
                f"  - {finding['level']} {finding['code']} at {finding['place']['path']}: {finding['message']} "
                f"Next: {finding['next_step']}."
                for finding in row["findings"]
            ]
    lines.append(block["notice"])
    return lines
