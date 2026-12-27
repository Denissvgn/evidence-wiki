"""Current permitted evidence for native review and bounded worker proposals."""

from __future__ import annotations

import json
from contextlib import nullcontext
from pathlib import Path

from .errors import ConfigError
from .mutation_contracts import detached, digest
from .pack_discovery import owner
from .research_session_contracts import refuse
from .retrieval_excerpts import SMALLEST, USUAL, places_of, spans, widened
from .retrieval_operations import _documents, _ScopedView
from .review_context import MAX_TEXT

# The most bytes of source packets in one worker's input.
WORKER_BYTES = 196_608
# The same for a repair under a protected handoff of 30 seconds, and less for a shorter one. It checks permissions and the
# whole workspace twice for each 4,096 bytes that it writes, so its time grows with the input.
HANDOFF_BYTES = 32_768
# A journal record holds so many bytes, and an attempt is one record.
RECORD_BYTES = 262_144
# The most bytes of one source. A review attempt holds every source that its claim cites whole. The difference is left for
# the claim, the rubric, the job and the bindings; ``review_fits`` measures whether it is enough.
REVIEWED_BYTES = 229_376
# What an attempt has beside its input and the original question: instructions, job, reservation and references.
JOB_BYTES = 8_192
SOURCE_VIEW = "research-worker-source/v2"
PASSAGES = (" The content and further_passages of a source are exact slices of its body at the stated character offsets, and"
    " body_characters is its length. A source with context_complete false is not shown whole: do not treat something as absent"
    " because no passage shows it.")
CITED_TOGETHER = (f" The sources that one claim and its premises cite may have at most {REVIEWED_BYTES} bytes together,"
    " and less where its quotes are long, because a reviewer gets them whole.")


def size_of(value):
    """The bytes of a value in canonical JSON, also where one text is longer than a retained document may hold."""
    return len(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())


def _source_bounds(session):
    """The most bytes of one source and of all together, by what the session does with whole sources.

    Assembled review packets, semantic judging and coverage examination send whole sources in published formats with a
    lower limit for one text, some of them more than once.
    """
    profile = getattr(getattr(session, "execution", None), "profile", None)
    scopes = getattr(getattr(profile, "role_scopes", None), "scopes", ())
    if (getattr(profile, "review_delivery", None) is not None or getattr(profile, "semantic_judging", None) is not None
            or any({"coverage.propose", "objection.propose"} & set(scope.capabilities) for scope in scopes)):
        return 65_536, WORKER_BYTES
    return REVIEWED_BYTES, 32 * REVIEWED_BYTES


def sources(session, observed):
    """Reuse retrieval eligibility before exposing complete native source packets."""
    view = _ScopedView(session.root)
    records = view.manifest()
    frozen = session.policy.to_dict()
    native = frozen["scope"].get("source_scope_kind") == "native_extent"
    selected = list(records) if native else [key for key in records if key in frozen["scope"]["source_scope"]]
    scopes = []
    if native:
        declaration = (observed.requirements or {}).get("request", {}).get("payload", {}).get("authority", {})
        originals = declaration.get("source_scope", [])
        for value in frozen["scope"]["source_scope"]:
            path = owner("_owner_paths").checked_path(session.root, Path(value), field="source_extent")
            if (not path.is_relative_to(session.root)
                    or not any(Path(item).is_absolute() and path.is_relative_to(Path(item)) for item in originals)):
                refuse("SOURCE_SCOPE_UNSUPPORTED")
            if path.exists():
                session.context.require_path(path)
                scopes.append((path, path.is_dir()))
    extents = {}
    if native:
        for identifier in selected:
            record = records[identifier]
            paths = [path.relative_to(session.root).as_posix()
                for path in owner("source_inventory").raw_fingerprint_paths(session.root, record)]
            matches = []
            for scope in scopes:
                matched = False
                try:
                    owner("_draft_admission").original_source_paths(session.root, observed.capture, record, [scope], paths)
                    matched = True
                except ConfigError:
                    raise
                except (Exception, SystemExit):
                    matched = False
                if matched:
                    matches.append(str(scope[0]))
            if matches:
                extents[identifier] = sorted(matches)[0]
        selected = list(extents)
    if len(selected) > 32:
        refuse("SOURCE_LIMIT")
    most, most_together = _source_bounds(session)
    total = 0
    packets, bindings = [], []
    usage = owner("_evidence_usage")
    context = usage.current_view(session.root, view.config) if usage.configured(view.config) else nullcontext(None)
    with context as live:
        _docs, facts, _unprocessed, _unknown = _documents(view, selected, usage_view=live)
        for fact in facts.values():
            identifier = fact["source_id"]
            extent = extents[identifier] if native else identifier
            raw = view.files[fact["document"].path]
            if len(raw) > most:
                refuse("SOURCE_LIMIT")
            metadata, body, error = owner("_normalized_contract").split_record(raw.decode("utf-8"))
            if error:
                continue
            binding = {"source_id": identifier, "extent_ref": extent, "closure_id": fact["source_revision"]}
            bindings.append(binding)
            packets.append({**detached({"source_id": identifier, "record_sha256": fact["normalized_sha256"],
                "metadata": metadata, "source_binding": binding}), "content": body})
            size = size_of(packets[-1])
            total += size + 1
            if size > REVIEWED_BYTES or total >= most_together:
                refuse("SOURCE_LIMIT")
        view.recheck_scope()
        view.finish()
        if live is not None:
            live.revalidate(session.root, view.config)
    return packets, bindings


def worker_space(*others):
    """The bytes for sources that a worker's attempt leaves when its record also holds ``others``."""
    return min(WORKER_BYTES, RECORD_BYTES - JOB_BYTES - sum(size_of(other) for other in others))


def handoff_space(packets, seconds):
    """The bytes for sources in a repair whose handoff has so many seconds, but enough to show a part of each source."""
    beside = sum(size_of(_row(packet, [(0, 0)])) + SMALLEST for packet in packets)
    # Any passage may be picked, and each source gets the same share: reserve for the heaviest character of all.
    heaviest = max((size_of(character) - 2 for character in set().union(*(packet["content"] for packet in packets))), default=0)
    return max(HANDOFF_BYTES * seconds // 30, beside + len(packets) * SMALLEST * heaviest)


def _row(packet, shown):
    """One source as a worker sees it, with the part that was picked first in ``content``.

    A part that is longer than one text may be in a retained document is cut into adjacent ones.
    """
    body = packet["content"]
    parts = [(low, min(end, low + MAX_TEXT)) for start, end in shown for low in range(start, max(end, start + 1), MAX_TEXT)]
    first, others = parts[0], sorted(parts[1:])

    def place(start, end):
        return {"start_char": start, "end_char": end, "start_line": body.count("\n", 0, start) + 1,
            "end_line": body.count("\n", 0, max(start, end - 1)) + 1}

    content = body[slice(*first)]
    span = {**place(*first), "prefix_omitted": first[0] > 0, "suffix_omitted": first[1] < len(body),
        "excerpt_sha256": owner("_core_requests").text_sha256(content), "location_basis": "exact_normalized_body",
        "original_location": "not_inferred", "semantic_adequacy": "not_evaluated"}
    further = [{**place(*part), "text": body[slice(*part)]} for part in others]
    return {**packet, "schema_version": SOURCE_VIEW, "content": content, "excerpt": span, "further_passages": further,
        "body_characters": len(body), "context_complete": shown == [(0, len(body))], "semantic_adequacy": "not_evaluated",
        "excerpt_ref": digest({"source_id": packet["source_id"], "record_sha256": packet["record_sha256"],
            "source_binding": packet["source_binding"], "excerpt": span, "further_passages": further})}


def _focus(packet, quotes, words):
    """Where a repair looks in one source: the places of the quotes, and the words to look for.

    The words of a quote that does not stand there join the other words.
    """
    body = packet["content"]
    chosen = [(quote, hint) for source_id, quote, hint in quotes if source_id == packet["source_id"]][:16]
    found = places_of(body, [quote for quote, _hint in chosen]) if chosen else []
    missing = [quote for (quote, _hint), at in zip(chosen, found, strict=True) if not at]
    # One place of every quote comes before a second one of any.
    places = [at[turn] for turn in range(4) for at in found if turn < len(at)]
    for hint in dict.fromkeys(hint for _quote, hint in chosen if hint):
        part, _anchor = owner("_core_quotes").resolve_anchor(packet["metadata"], body, hint)
        start = body.find(part) if part else -1
        if start >= 0 and not any(start <= place[0] < start + len(part) for place in places):
            places.append((start, start))
    # One search for all of them, with each word once: a query has 4,096 characters.
    return places, " ".join(dict.fromkeys(" ".join([*words, *missing]).split()))


def proposal_sources(packets, query, *, space=WORKER_BYTES, quotes=(), words=()):
    """Show a worker each source whole where all fit into ``space`` bytes, else passages of the longer ones.

    Sources that need less than an equal share are whole, and the others share what these leave equally. A repair gives
    ``quotes`` as ``(source_id, quote, location_hint)`` and ``words``, texts whose words are looked for in every source.
    Both come before the words of ``query``. Record identity and exact offsets stay in every row.
    """
    space = min(space, WORKER_BYTES)
    rows = [_row(packet, [(0, len(packet["content"]))]) for packet in packets]
    sizes = [size_of(row) + 1 for row in rows]
    if sum(sizes) + 1 <= space:
        return rows
    # What a row has beside its text, with offsets as long as they can get.
    fixed = [size - size_of(packet["content"]) + 2 for size, packet in zip(sizes, packets, strict=True)]
    left = space - 1 - sum(fixed)
    order = sorted(range(len(rows)), key=lambda index: (sizes[index] - fixed[index], index))
    for done, index in enumerate(order):
        share = left // (len(order) - done)
        if sizes[index] - fixed[index] > share:
            rows[index] = _fitted(packets[index], query, fixed[index] + share - 1, *_focus(packets[index], quotes, words))
        left -= size_of(rows[index]) + 1 - fixed[index]
    return rows


def _fitted(packet, query, most, places, words):
    """The row of a source with about as much of its text as ``most`` bytes have room for."""
    body = packet["content"]
    empty = size_of(_row(packet, [(0, 0)]))
    room = most - empty

    def weighed(shown):
        """A row, the bytes it leaves, and the bytes that a character of its text takes with the places."""
        row = _row(packet, shown)
        size = size_of(row)
        return row, most - size, (size - empty) / sum(end - start for start, end in shown)

    # A passage has about 110 bytes beside its text. A search takes long, so the first one should fit.
    weight = size_of(body) / max(1, len(body)) + 110 / max(USUAL, min(4096, room // 8))
    characters = max(SMALLEST, min(len(body) - 1, int(room / weight)))
    while characters < len(body):
        shown = spans(body, query, characters=characters, places=places, words=words)
        row, spare, weight = weighed(shown)
        if spare >= 0:
            # Text that is lighter than the average leaves room for what follows the passages.
            for _again in range(3):
                more = int(spare / weight) - SMALLEST
                if more < SMALLEST:
                    break
                wider, left, heavier = weighed(widened(body, shown, more))
                if left < 0:
                    spare, weight = spare // 2, max(weight, heavier)
                    continue
                shown = widened(body, shown, more)
                row, spare, weight = wider, left, heavier
            return row
        if characters == SMALLEST:
            break
        characters = max(SMALLEST, characters + int(spare / weight) - SMALLEST)
    refuse("SOURCE_LIMIT")
