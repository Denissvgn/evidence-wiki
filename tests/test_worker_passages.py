"""What a worker sees of long sources, and that a session with one still ends with a reviewed answer."""

import json
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from evidence_wiki import execution_continuations as continuations
from evidence_wiki import execution_evidence as evidence
from evidence_wiki import execution_planning as planning
from evidence_wiki import execution_session as native
from evidence_wiki import refresh_session, repair_progress_owner, resolution_evidence, review_context
from evidence_wiki.agent_execution import ExecutionError
from evidence_wiki.errors import EvidenceWikiError
from evidence_wiki.execution_disagreement import material_basis
from evidence_wiki.mutation_contracts import canonical, digest
from evidence_wiki.pack_discovery import owner
from evidence_wiki.run_policy import RunPolicy
from tests import test_draft_admission
from tests.test_execution_disagreement import material
from tests.test_run_policy import policy_document
from tests.test_unaccepted_source_review import drive

ANSWER = "The retained observation is this one. Measured solar reflectance was 0.74."
SHOWN = ("shown=[text for source in json.loads(incoming)['input']['sources'] "
    "for text in [source['content'], *(part['text'] for part in source['further_passages'])]]")


def packet(name, body):
    return {"source_id": name, "record_sha256": "sha256:" + "a" * 64, "metadata": {"title": name}, "content": body,
        "source_binding": {"source_id": name, "extent_ref": name, "closure_id": "sha256:" + "b" * 64}}


def filler(characters, topic):
    """Prose without a word of the questions that are asked here."""
    lines = (f"Paragraph {index} describes {topic} and names no result.\n" for index in range(characters // 30))
    return "".join(lines)[:characters]


def parts(row):
    return [(row["excerpt"], row["content"]), *((part, part["text"]) for part in row["further_passages"])]


def visible(row, text):
    return any(text in shown for _place, shown in parts(row))


@pytest.mark.parametrize("count", [1, 5, 32])
def test_the_space_goes_to_whole_short_sources_and_what_they_leave_to_the_long_one(count):
    long = filler(150_000, "the site") + ANSWER + filler(70_000, "the instruments")
    packets = [packet("long", long), *(packet(f"short-{index}", filler(2_000, "a visit")) for index in range(count - 1))]
    rows = evidence.proposal_sources(packets, "What solar reflectance was measured?")

    assert rows == evidence.proposal_sources(packets, "What solar reflectance was measured?")
    assert [row["source_id"] for row in rows] == [item["source_id"] for item in packets]
    assert 0.97 * evidence.WORKER_BYTES < len(canonical(rows)) <= evidence.WORKER_BYTES
    assert all(row["context_complete"] and row["content"] == item["content"] for row, item in zip(rows[1:], packets[1:], strict=True))
    row = rows[0]
    assert not row["context_complete"] and row["body_characters"] == len(long) and visible(row, ANSWER)
    places = [(place["start_char"], place["end_char"]) for place, _text in parts(row)]
    assert places[1:] == sorted(places[1:])
    places.sort()
    assert all(earlier[1] <= later[0] for earlier, later in zip(places, places[1:], strict=False))
    for place, text in parts(row):
        assert text == long[place["start_char"]:place["end_char"]]
        assert place["start_line"] == long.count("\n", 0, place["start_char"]) + 1


@pytest.mark.parametrize("count", [5, 32])
def test_long_sources_share_the_space_equally(count):
    packets = [packet(f"long-{index}", filler(100_000 + index, "the site") + ANSWER + filler(100_000, "the site")) for index in range(count)]
    rows = evidence.proposal_sources(packets, "What solar reflectance was measured?")

    sizes = [len(canonical(row)) for row in rows]
    assert sum(sizes) <= evidence.WORKER_BYTES and min(sizes) > 0.9 * max(sizes)
    assert all(visible(row, ANSWER) for row in rows)


def test_a_whole_source_that_is_too_long_for_one_text_comes_in_adjacent_parts():
    body = filler(150_000, "the site")
    row, = evidence.proposal_sources([packet("long", body)], "What was measured?")

    assert row["context_complete"] and "".join(text for _place, text in parts(row)) == body
    assert max(len(text) for _place, text in parts(row)) == evidence.MAX_TEXT


@pytest.mark.parametrize("body", ["\u71b1" * 90_000, '"\\\n' * 70_000], ids=["three-bytes", "escaped"])
def test_the_limit_counts_bytes_and_a_question_without_a_match_shows_the_beginning(body):
    row, = evidence.proposal_sources([packet("long", body)], "?")

    assert 0.9 * evidence.WORKER_BYTES < len(canonical([row])) <= evidence.WORKER_BYTES
    assert row["excerpt"]["start_char"] == 0 and not row["context_complete"]


def test_passages_behind_a_long_first_one_stand_in_the_order_of_the_body():
    dense = "".join(f"Measured solar reflectance in run {index} was 0.7.\n" for index in range(1_700))
    body = filler(120_000, "the site") + dense + filler(20_000, "the site")
    row, = evidence.proposal_sources([packet("long", body)], "What solar reflectance was measured?", space=150_000)

    starts = [part["start_char"] for part in row["further_passages"]]
    assert row["excerpt"]["start_char"] > 0 and starts[0] == 0 and starts == sorted(starts) and len(starts) > 1


def test_text_that_is_lighter_than_the_average_still_fills_the_space():
    body = "\u71b1" * 60_000 + "solar reflectance measured plain text. " * 4_000
    rows = evidence.proposal_sources([packet("a", body), packet("b", body)], "What solar reflectance was measured?")
    assert 0.95 * evidence.WORKER_BYTES < len(canonical(rows)) <= evidence.WORKER_BYTES


def crowded(characters, title):
    return [{**packet(f"source-{index}", filler(characters, "the site")), "metadata": {"title": "x" * title}} for index in range(32)]


def test_sources_are_refused_only_where_no_passage_of_each_fits():
    packets = crowded(5_000, 1_000)
    rows = evidence.proposal_sources(packets, "What was measured?", space=65_536)
    assert len(canonical(rows)) <= 65_536 and all(len(row["content"]) >= 128 for row in rows)
    with pytest.raises(EvidenceWikiError) as refused:
        evidence.proposal_sources(crowded(5_000, 7_000), "What was measured?")
    assert refused.value.error_code == "RESEARCH_SOURCE_LIMIT"
    # A handoff gets less where it has less time, but always enough for a part of each source.
    assert evidence.handoff_space(packets[:4], 30) == evidence.HANDOFF_BYTES == 2 * evidence.handoff_space(packets[:4], 15)
    assert all(row["content"] for row in evidence.proposal_sources(packets, "?", space=evidence.handoff_space(packets, 1)))


def test_a_planner_gets_the_room_that_its_attempt_leaves_and_the_same_view_when_it_is_checked(monkeypatch):
    monkeypatch.setattr(planning, "configured", lambda session, config_ref: None)
    action = {"config_ref": "planner", "owner_action": {"operation": "generate", "original_id": "q"}}
    original = {"original_id": "q", "original_text": "What was measured?"}
    # Short sources with long metadata, which need more than half of a record.
    for packets, notes in ((crowded(100, 4_000), 0), ([packet("long", filler(220_000, "the site"))], 90_000)):
        view = {"qualification": {"state": "qualified"}, "basis_id": "sha256:" + "c" * 64,
            "accounting": {"original_outcomes": [{**original, "notes": "n" * (notes // 2), "more": "n" * (notes // 2)}]}}
        document = planning.packet(None, action, view, packets, original)
        assert len(canonical(document)) + 8_192 <= 262_144 + 1_000
        assert planning.shown_sources(packets, original, json.loads(canonical(document))) == document["sources"]


def test_a_repair_shows_the_quote_its_section_and_what_the_review_objects_to():
    drift = "The ledger lists a drift of the pyranometer by eleven percent."
    quote = "Albedo came out  at 0.74 overall."
    body = ("# Setup\n" + filler(60_000, "the site") + ANSWER + filler(60_000, "the site") + quote.replace("  ", "\n") + "\n# Appendix\n"
        + filler(50_000, "the site") + drift + filler(20_000, "the site"))
    space = 20_000
    first, = evidence.proposal_sources([packet("long", body)], "What solar reflectance was measured?", space=space)
    assert visible(first, ANSWER) and not visible(first, drift) and not visible(first, "at 0.74 overall")

    claim = {"id": "c", "text": "Reflectance is always 0.74.", "evidence": [
        {"source_id": "long", "quote": quote, "location_hint": "Appendix", "anchor": None}]}
    review = {"verdicts": {"support": "fail"}, "rationale": "The pyranometer had a drift by then."}
    records = [{"kind": "execution_application", "data": {"attempt_id": "review", "operation": "evaluate", "claim_id": "c",
        "envelope": {"payload": {"body": {"review": review}}}}}]
    for defect in ({"attempt_id": "review", "claim_id": "c"}, {"review_ref": digest(review), "profile_ref": "a"}):
        points = continuations.repair_points({"claim_id": "c", "defects": [defect]}, [claim, {**claim, "id": "other", "text": "Unrelated."}], records)
        assert points == {"quotes": [("long", quote, "Appendix")], "words": [review["rationale"], claim["text"]]}
    row, = evidence.proposal_sources([packet("long", body)], "What solar reflectance was measured?", space=space, **points)
    assert len(canonical([row])) <= space
    for text in (ANSWER, "at 0.74 overall", "# Appendix", drift):
        assert visible(row, text), text


@pytest.mark.parametrize(("count", "length", "whole"), [(16, 1_000, 14), (3, 4_000, 3), (2, 12_000, 1)])
def test_a_repair_shows_where_every_quote_stands_and_as_many_whole_as_fit(count, length, whole):
    body = filler(100_000, "the site")
    quotes = [("long", body[start:start + length].strip(), None) for start in range(300, 100_000, 100_000 // count)][:count]
    row, = evidence.proposal_sources([packet("long", body)], "What was measured?", space=32_768, quotes=quotes,
        words=["The claim says that it is always 0.74."])
    assert all(visible(row, quote[:200]) for _source, quote, _hint in quotes)
    assert sum(visible(row, quote) for _source, quote, _hint in quotes) >= whole


def test_the_words_of_an_objection_get_a_passage_beside_long_quotes():
    drift = "The ledger lists a drift of the pyranometer by eleven percent."
    body = filler(100_000, "the site") + drift + filler(20_000, "the site")
    row, = evidence.proposal_sources([packet("long", body)], "What was measured?", space=32_768,
        quotes=[("long", body[20_000:50_000], None)], words=["The pyranometer had a drift."])
    assert visible(row, body[20_000:20_200]) and visible(row, drift)


@pytest.mark.parametrize("seconds", [1, 2, 5, 10, 30])
@pytest.mark.parametrize("count", [1, 6, 32])
def test_a_handoff_has_room_for_whatever_passage_is_picked(seconds, count):
    heavy = filler(200, "the site") + "\u71b1\u6ce2\u89c0\u6e2c\u7d50\u679c\u3002" * 3_000
    bodies = [heavy, filler(90_000, "the site"), "Short.", '"\\\n' * 9_000]
    packets = [{**packet(f"source-{index}", bodies[index % 4]), "metadata": {"title": "x" * 300}} for index in range(count)]
    space = evidence.handoff_space(packets, seconds)
    rows = evidence.proposal_sources(packets, "\u89c0\u6e2c\u7d50\u679c", space=space, words=["No result."])
    assert len(canonical(rows)) <= space and all(row["content"] for row in rows)


def test_a_repair_with_many_texts_searches_each_source_a_few_times(monkeypatch):
    core, searches = owner("_core_passages"), []
    real = core.find_passages
    monkeypatch.setattr(core, "find_passages", lambda request: searches.append(request) or real(request))
    packets = [packet(f"long-{index}", filler(60_000, "the site")) for index in range(8)]
    quotes = [(f"long-{index % 8}", f"This sentence number {index} stands nowhere.", None) for index in range(16)]
    evidence.proposal_sources(packets, "What was measured?", quotes=quotes, words=[f"Objection {index} names the site." for index in range(20)])
    assert len(searches) <= 4 * len(packets)


def test_a_quote_that_almost_matches_everywhere_is_looked_for_quickly():
    body = "a " * 114_000
    started = time.process_time()
    rows = evidence.proposal_sources([packet("long", body)], "What was measured?", space=65_536,
        quotes=[("long", "a " * 2_047 + f"z{index}", None) for index in range(16)])
    assert rows and time.process_time() - started < 15


def test_other_ways_to_deliver_whole_sources_keep_their_limit():
    def bounds(**selected):
        values = {"review_delivery": None, "semantic_judging": None, "role_scopes": None, **selected}
        return evidence._source_bounds(SimpleNamespace(execution=SimpleNamespace(profile=SimpleNamespace(**values))))

    critic = SimpleNamespace(scopes=[SimpleNamespace(capabilities=("model", "objection.propose"))])
    assert bounds()[0] == evidence.REVIEWED_BYTES
    assert bounds(review_delivery=object()) == bounds(semantic_judging=object()) == bounds(role_scopes=critic) == (65_536, 196_608)


@pytest.fixture
def long_claim(monkeypatch):
    """What follows the admission of a claim with nine long quotes from a source just inside its limit."""
    snapshot, rubric, sources = material()
    claim = snapshot["claim"]
    cited = {**claim["evidence"][0], "location_hint": None, "anchor": None}
    source = {**next(row for row in sources if row["source_id"] == cited["source_id"]), "content": filler(219_500, "the site")}
    claim["evidence"] = [{**cited, "quote": source["content"][start:start + 4_090]} for start in range(0, 36_900, 4_100)]
    prepared = {"snapshot": snapshot, "rubric": rubric, "result": {"basis_id": "sha256:" + "b" * 64, "claims": []}}
    slug, original_id = snapshot["question"]["slug"], snapshot["question"]["original_id"]
    observed = SimpleNamespace(strict={"state": "observed", "result": {"claims": [{"claim": claim, "reasons": []}]}}, policy=None,
        computation=None, config={}, questions=[{"slug": slug, "status": "open"}], finish=lambda: None)
    profile = SimpleNamespace(role_scopes=None, review_services=None, total_steps=9, disagreement=None, semantic_judging=None,
        review_delivery=None, calibration=None, readability=None)
    session = SimpleNamespace(root=None, run_id=None, policy=RunPolicy(policy_document()),
        execution=SimpleNamespace(profile=profile, ledger=lambda *_args: None))
    view = {"qualification": {"state": "qualified", "reason": "qualified_scoped_profiles"}, "policy_compatible": True,
        "authority": {"terminal_grants_available": True}, "execution": {"steps_used": 0, "pending": None},
        "usage": {"claims": 1, "sources": 1, "repair_cycles": 0}, "accounting": {"original_outcomes": [{"original_id": original_id,
            "original_text": "What was observed?", "accepted": False, "questions": [{"slug": slug}]}]}}
    owners = SimpleNamespace(prepare_review=lambda *_args: prepared)
    monkeypatch.setattr(native, "owner", lambda _name: owners)
    monkeypatch.setattr(continuations, "owner", lambda _name: owners)
    monkeypatch.setattr(native, "ResearchObservation", lambda *_args, **_kwargs: observed)
    monkeypatch.setattr(native, "_sources", lambda *_args: ([source], []))
    monkeypatch.setattr(native, "deadline", lambda _session: datetime.max.replace(tzinfo=timezone.utc))
    monkeypatch.setattr(native, "policy_observation", lambda *_args: {"selected_outcomes": []})
    monkeypatch.setattr(native, "_terminal_action", lambda _session, _view, outcome, reason: (outcome, reason))
    monkeypatch.setattr(refresh_session, "next_action", lambda *_args: None)
    return session, view, prepared, source


def test_a_claim_that_no_review_can_hold_ends_before_a_reviewer_is_called(long_claim):
    session, view, prepared, source = long_claim
    records = [{"kind": "execution_prepared", "data": {"original_id": view["accounting"]["original_outcomes"][0]["original_id"]}}]
    assert native._owner_action(session, view, records) == ("abstained", "unsupported_claim")

    claim, original_id = prepared["snapshot"]["claim"], prepared["snapshot"]["question"]["original_id"]
    with pytest.raises(ExecutionError, match="disagreement_material_unreviewable") as refused:
        continuations.claim_action(session, view, claim["id"], original_id, [source])
    assert native._disagreement_refusal(session, view, refused.value) == ("abstained", "unsupported_claim")

    # With fewer quotes the same source goes to a reviewer.
    del claim["evidence"][3:]
    action = native._owner_action(session, view, records)
    assert (action["operation"], action["claim_id"]) == ("evaluate", claim["id"])


@pytest.mark.parametrize("copies", [1, 6])
def test_what_reads_a_session_later_does_not_fail_on_such_a_claim(long_claim, monkeypatch, copies):
    session, view, prepared, source = long_claim
    claim = prepared["snapshot"]["claim"]
    # With more sources than one document can hold, not even the packet can be built.
    sources = [{**source, "source_id": f"source-{index}"} for index in range(copies)]
    claim["evidence"] = [{**item, "source_id": f"source-{index % copies}"} for index, item in enumerate(claim["evidence"])]
    prepared["snapshot"]["source_revisions"] = dict.fromkeys((row["source_id"] for row in sources), "sha256:" + "e" * 64)
    prepared["result"]["claims"] = [{"claim": claim, "accepted": False, "review": {"state": "missing"}}]
    session.execution.profile.disagreement = SimpleNamespace(adjudicator_config_ref=None)
    question = {"original_id": prepared["snapshot"]["question"]["original_id"], "unresolved_claims": [claim]}
    assert resolution_evidence._local_rejection(session, view, question, SimpleNamespace(packets=lambda: sources)) is False

    selection, fresh = repair_progress_owner.review_selection(session, claim_id=claim["id"], prepared=prepared, packets=sources,
        view=view, records=[])
    assert (selection["native_accepted"], fresh) == (False, "unknown")
    assert material_basis(prepared["snapshot"], prepared["rubric"], sources).startswith("sha256:")


@pytest.mark.parametrize("letter", ["a", "\u71b1", '"'], ids=["plain", "three bytes", "escaped"])
def test_the_digest_of_a_claims_material_holds_any_number_of_whole_sources(long_claim, letter):
    _session, _view, prepared, source = long_claim
    claim = prepared["snapshot"]["claim"]
    text = letter * (229_000 // len(canonical(letter)[1:-1]))
    sources = [{**source, "source_id": f"source-{index}", "content": text + str(index)} for index in range(16)]
    claim["evidence"] = [{**claim["evidence"][0], "source_id": row["source_id"]} for row in sources]
    before = material_basis(prepared["snapshot"], prepared["rubric"], sources)
    sources[3]["content"] += "!"
    assert before != material_basis(prepared["snapshot"], prepared["rubric"], sources)


def test_an_investigation_needs_room_for_two_packets_and_the_first_passes(long_claim):
    session, _view, prepared, source = long_claim
    del prepared["snapshot"]["claim"]["evidence"][3:]
    half = {**source, "content": source["content"][:100_000]}
    assert continuations.review_fits(session, prepared, [source], "What was observed?")
    assert not continuations.review_fits(session, prepared, [source], "What was observed?", findings=[])
    assert not continuations.review_fits(session, prepared, [source], "What was observed? " * 2_000)
    assert continuations.review_fits(session, prepared, [half], "What was observed?", findings=[])
    assert not continuations.review_fits(session, prepared, [half], "What was observed?", findings=[{"rationale": "r" * 60_000}])


def test_every_version_of_a_review_context_is_kept_out_of_selected_material():
    versions = [value for name, value in vars(review_context).items() if name.startswith(("REVIEW_CONTEXT", "CONTEXT_BINDING"))]
    assert "research-review-context/v5" in versions and "research-review-context-binding/v5" in versions
    for version in versions:
        with pytest.raises((Exception, SystemExit)) as refused:
            owner("_review_dependencies")._semantic_value({"nested": [{"schema_version": version}]})
        assert "custody_unsupported" in str(refused.value) + str(getattr(refused.value, "details", "")), version


def test_a_session_answers_from_late_in_a_long_source_and_repairs_what_its_review_objects_to(tmp_path, monkeypatch):
    place = "The pyranometer drifted by eleven percent."
    body = filler(190_000, "the site") + ANSWER + "\n" + filler(27_000, "the instruments") + place + "\n" + filler(3_000, "the site")
    assert len(body) > 200 * 1024
    monkeypatch.setattr(test_draft_admission, "CAPTURED", body.encode())
    # The writer can quote only what it was shown.
    run = drive(tmp_path, monkeypatch, SHOWN + "; quote=output['proposal']['inventory']['claims'][0]['evidence'][0]['quote']; "
        "assert any(quote in text for text in shown)", repair=True, objection="The pyranometer drifted, so no universal value follows.")

    assert run.final["outcome"] == "accepted", run.final
    assert run.purposes == ["generate", "evaluate", "repair", "evaluate"]
    first, reviewed, repair, _again = (attempt["attempt"]["input"] for attempt in run.attempts)
    assert "is not shown whole" in first["instructions"] and not first["sources"][0]["context_complete"]
    assert visible(first["sources"][0], ANSWER) and not visible(first["sources"][0], place)
    assert visible(repair["sources"][0], ANSWER) and visible(repair["sources"][0], place)
    assert "pyranometer" not in json.dumps({**repair, "sources": []})
    source, = reviewed["packet"]["sources"]
    assert reviewed["packet"]["schema_version"] == "research-review-context/v5" and reviewed["packet"]["manifest"]["context_complete"]
    assert body.strip() in "".join(source["content_parts"])
    # What is set aside for the rest of a record is enough.
    for attempt in run.attempts:
        beside = evidence.size_of(attempt) - evidence.size_of(attempt["attempt"]["input"]) - evidence.size_of(attempt.get("review_context", {}))
        assert beside + 1_000 < evidence.JOB_BYTES


def test_a_targeted_repair_shows_the_place_of_the_objection(tmp_path, monkeypatch):
    place = "The pyranometer drifted by eleven percent."
    body = ANSWER + "\n" + filler(216_000, "the site") + place + "\n" + filler(3_000, "the site")
    monkeypatch.setattr(test_draft_admission, "CAPTURED", body.encode())
    run = drive(tmp_path, monkeypatch, "None", until="repair", repair=True, role_isolation=True, disagreement=True,
        objection="The pyranometer drifted, so no universal value follows.")

    inputs = {attempt["purpose"]: attempt["attempt"]["input"] for attempt in run.attempts}
    first, repair = (inputs[purpose]["sources"][0] for purpose in ("generate", "repair"))
    assert visible(first, ANSWER) and not visible(first, place)
    assert visible(repair, ANSWER) and visible(repair, place)
    assert len(canonical(inputs["repair"]["sources"])) <= evidence.HANDOFF_BYTES
    assert "pyranometer" not in json.dumps({**inputs["repair"], "sources": []})
