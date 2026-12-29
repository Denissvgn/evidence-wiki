"""A draft that admission refuses for a quote is repaired where the policy permits it."""

import json
from contextlib import nullcontext
from dataclasses import replace
from types import SimpleNamespace

import pytest
import yaml

from evidence_wiki import Workspace, execution_planning, execution_scheduling, history_operations
from evidence_wiki import execution_continuations as continuations
from evidence_wiki import execution_session as native
from evidence_wiki.pack_discovery import owner
from evidence_wiki.work_cycle_contracts import WorkProposal
from tests.test_unaccepted_source_review import prepared

# The first source of the reference session says "Measured solar reflectance was 0.74."
CUT = "Measured solar reflectance was 0.7"
CLAIMS = "output['proposal']['inventory']['claims']"
MISQUOTE = f"{CLAIMS}[0]['evidence'][0].update(quote={CUT!r})"
# The disagreement repair worker of the reference session declares no coverage links, so a redraft is given them.
LINKS = (f"output.update(coverage_links=[{{'slug':'q','facet_id':'primary',"
    f"'source_ids':[{CLAIMS}[0]['evidence'][0]['source_id']]}}])")


class Crash(BaseException):
    """The process ends between two records."""


def settled(rows):
    return [row["data"]["operation"] for row in rows if row["kind"] == "execution_applied"]


def attempts(rows):
    return [row["data"] for row in rows if row["kind"] == "execution_attempt"]


def claims_file(root):
    policy = yaml.safe_load((root / "research.yml").read_text())["strict_evidence"]
    return root / policy["claims_path"]


def advance(session, request_id):
    return session.advance(request_id=request_id, expected_basis_id=session.current()["basis_id"])


def finish(session):
    return session.run_until_terminal(request_id="drive", expected_basis_id=session.current()["basis_id"], max_steps=32)


def test_a_refused_draft_is_repaired_after_a_crash_between_its_two_records_and_a_failed_redraft(tmp_path, monkeypatch):
    changes = (f"{MISQUOTE} if purpose == 'generate' else None; "
        "(open('failed-once','w').close(), sys.exit(3)) "
        "if purpose == 'repair' and not __import__('os').path.exists('failed-once') else None")
    root, policy, execution, context = prepared(tmp_path, monkeypatch, changes, {})
    keep, points, picked = native.append, continuations.repair_points, []

    def watched(action, claims, records):
        picked.append([claim["id"] for claim in claims])
        return points(action, claims, records)

    monkeypatch.setattr(continuations, "repair_points", watched)

    def crash(session, kind, request_id, data):
        if kind == "execution_applied" and data["operation"] == "draft_refused":
            raise Crash
        return keep(session, kind, request_id, data)

    with context.activate(), Workspace.open(root) as workspace:
        with workspace.research.session(policy, run_id="refused", execution=execution) as session:
            with monkeypatch.context() as patch, pytest.raises(Crash):
                patch.setattr(native, "append", crash)
                for index in range(16):
                    assert not advance(session, f"step-{index}")["terminal"]
            rows = native.retained(session)
        assert settled(rows) == []
        assert [row["data"]["owner_reason"] for row in rows if row["kind"] == "execution_application_failed"] == [
            "mechanical_grounding_unmatched"]
        assert not claims_file(root).exists()

    with context.activate(), Workspace.open(root) as workspace:
        with workspace.research.session(policy, run_id="refused", execution=execution) as session:
            final = finish(session)
            rows = native.retained(session)

    assert final["outcome"] == "accepted", final
    made = attempts(rows)
    # The paid draft is not asked for again, and no reviewer sees the refused one.
    assert [row["purpose"] for row in made] == ["generate", "repair", "retry", "evaluate"]
    assert settled(rows) == ["draft_refused", "generate", "evaluate"]
    # The retry is of the same redraft: it is told the same, and the passages are picked by the refused claims,
    # which are the only ones there are.
    assert made[2]["refused_attempt_id"] == made[0]["attempt"]["attempt_id"]
    assert made[2]["attempt"]["input"]["refused_claims"] == made[1]["attempt"]["input"]["refused_claims"]
    assert picked == [["observation"], ["observation"]]
    assert sum(row["kind"] == "execution_application_failed" for row in rows) == 1
    repair = made[1]["attempt"]["input"]
    assert [claim["id"] for claim in repair["refused_claims"]] == ["observation"]
    (defect,) = repair["defects"]
    assert defect["claim_ids"] == ["observation"]
    assert [(row["result"], row["cut"], row["quote"]) for row in defect["failed_evidence"]] == [("quote_cut", "number", CUT)]
    assert native.DRAFT_REFUSED in repair["instructions"]
    assert "target_claim_id" not in made[1] and made[1]["refused_attempt_id"] == made[0]["attempt"]["attempt_id"]


def test_a_refused_first_draft_is_drafted_again_where_disagreement_is_resolved_and_work_planned(tmp_path, monkeypatch):
    changes = f"{MISQUOTE} if purpose == 'generate' else None; {LINKS} if purpose == 'repair' else None"
    root, policy, execution, context = prepared(
        tmp_path, monkeypatch, changes, {"role_isolation": True, "repair": True, "disagreement": True, "planner": True})
    context = replace(context, grants=context.grants | {"research_session.run_cycle"})
    # The profile demands the protected handoff of a targeted repair, which a redraft is not.
    assert execution.profile.input_handoff is not None
    with context.activate(), Workspace.open(root) as workspace:
        with workspace.research.session(policy, run_id="redraft", execution=execution) as session:
            final = session.run_cycle(request_id="drive", planner_config_ref="planner", max_steps=32)
            rows = native.retained(session)

    assert final["outcome"] == "accepted", final
    made = attempts(rows)
    # No planner can name a repair without a target claim, so that one is not planned.
    assert [row["purpose"] for row in made] == ["plan", "generate", "repair", "plan", "evaluate", "plan", "evaluate"]
    repair = made[2]["attempt"]["input"]
    assert "repair_scope" not in repair and "target_claim_id" not in made[2] and "disagreement" not in made[2]
    assert [claim["id"] for claim in repair["refused_claims"]] == ["observation"]
    assert [item for item in settled(rows) if item != "plan"] == ["draft_refused", "generate", "evaluate", "evaluate"]


def test_a_refused_targeted_repair_is_repeated_up_to_the_two_repairs_of_its_claim(tmp_path, monkeypatch):
    # The first draft and both targeted repairs are misquoted. The redraft says more than the source does, so
    # both reviewers fail it and the repairs after it have a target claim.
    changes = ("targeted='repair_scope' in json.loads(incoming)['input']; "
        f"{MISQUOTE} if purpose == 'generate' or targeted else None; "
        f"({CLAIMS}[0].update(text='Solar reflectance is always 0.74.'), {LINKS}) "
        "if purpose == 'repair' and not targeted else None")
    root, policy, execution, context = prepared(tmp_path, monkeypatch, changes,
        {"role_isolation": True, "repair": True, "disagreement": True, "repair_cycles": 4})
    context = replace(context, grants=context.grants
        | {"research_session.repair_progress", "repair_progress_owner.current"})
    with context.activate(), Workspace.open(root) as workspace:
        with workspace.research.session(policy, run_id="targeted", execution=execution) as session:
            final = finish(session)
            rows = native.retained(session)
            progress = session.repair_progress()

    assert (final["outcome"], final["reason"]) == ("abstained", "unsupported_claim"), final
    made = attempts(rows)
    assert [row["purpose"] for row in made] == ["generate", "repair", "evaluate", "evaluate", "repair", "repair"]
    first, second = made[4], made[5]
    assert first["target_claim_id"] == second["target_claim_id"] == "observation"
    assert second["refused_attempt_id"] == first["attempt"]["attempt_id"]
    assert first["disagreement"]["cycle_ref"] != second["disagreement"]["cycle_ref"]
    asked, again = first["attempt"]["input"], second["attempt"]["input"]
    evidence = again["repair_scope"]["defect_evidence"]
    assert "refused_draft" not in asked["repair_scope"]["defect_evidence"]
    assert evidence["refused_draft"] == again["defects"][-1] and native.REPAIR_REFUSED in again["instructions"]
    assert again["defects"][:-1] == asked["defects"]
    assert evidence["first_pass_criteria"] == asked["repair_scope"]["defect_evidence"]["first_pass_criteria"]
    # The redraft is no repair of a claim, and a refused repair changed nothing.
    assert [(row["claim_id"], row["state"]) for row in progress["rows"]] == [
        ("observation", "application_retained")] * 2
    assert progress["selected_repair_cycles"] == 2 and progress["repairs_used"] == 3


def test_no_redraft_is_paid_for_once_a_source_is_withdrawn(tmp_path, monkeypatch):
    options = {"second_claim": True}
    root, policy, execution, context = prepared(tmp_path, monkeypatch, MISQUOTE, options)
    with context.activate(), Workspace.open(root) as workspace:
        with workspace.research.session(policy, run_id="withdrawn", execution=execution) as session:
            for index in range(16):
                assert not advance(session, f"step-{index}")["terminal"]
                if settled(native.retained(session)):
                    break

    options["authority"].revoke(owner("_evidence_usage"), options["second"])
    with context.activate(), Workspace.open(root) as workspace:
        with workspace.research.session(policy, run_id="withdrawn", execution=execution) as session:
            final = finish(session)
            rows = native.retained(session)

    # Strict evidence approves no claim of a workspace with a withdrawn source, so a redraft could not count.
    assert (final["outcome"], final["reason"]) == ("abstained", "unsupported_claim"), final
    assert [row["purpose"] for row in attempts(rows)] == ["generate"]
    assert settled(rows) == ["draft_refused"]
    assert not claims_file(root).exists()


# --------------------------------------------------------------------------- the pieces


def observed(identifier, reason="mechanical_grounding_unmatched", code="DRAFT_ADMISSION_REFUSED"):
    return {"kind": "execution_native_observation", "data": {
        "observation": {"attempt_id": native.child_id(identifier, "admit")}, "error_code": code, "owner_reason": reason}}


def applied(identifier, operation, original_id="q"):
    return {"kind": "execution_applied",
        "data": {"attempt_id": identifier, "operation": operation, "original_id": original_id}}


def test_only_the_refusal_of_a_quote_or_anchor_is_a_refused_draft():
    assert native._admission_refused([observed("a")], "a")
    assert not native._admission_refused([observed("a")], "b")
    assert not native._admission_refused([observed("a", reason="source_record_revision_changed")], "a")
    assert not native._admission_refused([observed("a", reason=None, code="NATIVE_EFFECT_FAILED")], "a")


def test_a_refused_draft_is_outstanding_until_a_later_one_is_admitted():
    records = [applied("a", "draft_refused"), applied("x", "generate", "other"), applied("y", "evaluate")]
    assert native._refused_draft(records, "q") == "a"
    assert native._refused_draft(records, "other") is None
    assert native._refused_draft([*records, applied("b", "draft_refused")], "q") == "b"
    assert native._refused_draft([*records, applied("b", "generate")], "q") is None


def test_the_history_does_not_show_a_refused_draft_as_applied():
    inventory = {"claims": []}
    records = [{"kind": "execution_application", "sequence": index, "data": {"attempt_id": identifier, "operation": "generate",
        "original_id": "q", "proposal": {"inventory": inventory}}} for index, identifier in enumerate(("a", "b"))]
    records += [applied("a", "draft_refused"), applied("b", "generate")]

    assert [item["applied"] for item in history_operations._items(records)] == [False, True]


def repairable(*, cycles=1, effects=("revise",), registry=None):
    allowed = {"continuation_limits": {"repair_cycles": cycles}, "allowed_effects": list(effects),
        "host_capability_refs": {"revise": "grant"}}
    return SimpleNamespace(policy=SimpleNamespace(to_dict=lambda: allowed),
        execution=SimpleNamespace(profile=SimpleNamespace(role_scopes=registry)))


@pytest.mark.parametrize(("session", "used", "failing", "repaired"), [
    (repairable(), 0, True, True),
    (repairable(), 1, True, False),
    (repairable(effects=()), 0, True, False),
    (repairable(registry=SimpleNamespace(scopes=[])), 0, True, False),
    # A worker that was given no failing source has nothing to repair.
    (repairable(), 0, False, False),
])
def test_a_refused_draft_is_repaired_only_where_a_repair_is_left(monkeypatch, session, used, failing, repaired):
    records = [applied("a", "draft_refused"), {"kind": "execution_attempt", "data": {"attempt": {"attempt_id": "a"}}}]
    monkeypatch.setattr(native, "_sources", lambda session: ([], []))
    monkeypatch.setattr(native, "_sources_approved", lambda session: True)
    monkeypatch.setattr(continuations, "refused_draft",
        lambda *args: ([], {"failed_evidence": [{}] if failing else []}))

    action = native._draft_repair(session, {"usage": {"repair_cycles": used}}, records, "q")

    assert (action is not None) is repaired
    assert action is None or (action["operation"], action["refused_attempt_id"]) == ("repair", "a")


def attempt(identifier, *, cycle=None, claim_id="c", sources=(), defects=(), **data):
    if cycle is not None:
        data.update(target_claim_id=claim_id,
            disagreement={"claim_id": claim_id, "action": "repair", "cycle_ref": cycle})
    return {"kind": "execution_attempt", "data": {**data, "attempt": {"attempt_id": identifier,
        "input": {"sources": list(sources), "defects": list(defects)}}}}


@pytest.mark.parametrize(("earlier", "approved", "repaired"), [
    ([], True, True),
    ([attempt("x", cycle="one")], True, False),
    # A retry belongs to the cycle of the attempt that it repeats, and another claim has its own two.
    ([attempt("x", cycle="refused")], True, True),
    ([attempt("x", cycle="one", claim_id="other")], True, True),
    # A redraft could not count.
    ([], False, False),
])
def test_one_claim_has_two_repairs_and_none_where_no_claim_can_be_approved(monkeypatch, earlier, approved, repaired):
    records = [*earlier, attempt("a", cycle="refused"), applied("a", "draft_refused")]
    monkeypatch.setattr(native, "_sources", lambda session: ([], []))
    monkeypatch.setattr(native, "_sources_approved", lambda session: approved)
    monkeypatch.setattr(continuations, "refused_draft", lambda *args: ([], {"failed_evidence": [{}]}))

    action = native._draft_repair(repairable(cycles=8), {"usage": {"repair_cycles": 1}}, records, "q")

    assert (action is not None) is repaired
    assert action is None or (action["claim_id"], action["target_claim_id"]) == ("c", "c")


@pytest.mark.parametrize(("fault", "approved"), [
    (None, True),
    (ValueError("source_not_permitted"), False),
    # A damaged record must end the run, too, and not stop it for good.
    (yaml.YAMLError("front matter"), False),
    (UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte"), False),
])
def test_no_claim_can_be_approved_where_a_source_is_withdrawn_or_its_record_damaged(monkeypatch, fault, approved):
    def qualify(*_args, **_options):
        if fault is not None:
            raise fault

    scripts = {
        "_evidence_usage": SimpleNamespace(configured=lambda config: True, current_view=lambda root, config: nullcontext()),
        "_strict_evidence": SimpleNamespace(configuration=lambda root: {}),
        "_publication_usage": SimpleNamespace(qualify_capture=qualify, EvidenceInvalid=ValueError),
        "_evidence_revision": SimpleNamespace(capture_workspace=lambda root: SimpleNamespace(files={})),
    }
    monkeypatch.setattr(native, "owner", scripts.__getitem__)

    assert native._sources_approved(SimpleNamespace(root=".")) is approved


def test_the_retry_of_a_redraft_is_no_second_repair_cycle():
    first = attempt("b", refused_attempt_id="a")["data"]
    retried = attempt("c", refused_attempt_id="a")["data"]
    assert native._cycle(first) == native._cycle(retried) == "a"
    assert native._cycle(attempt("d", cycle="one", refused_attempt_id="a")["data"]) == "one"


def test_a_scheduled_retry_of_a_redraft_stays_a_redraft():
    previous = attempt("b", refused_attempt_id="a", purpose="repair", original_id="q")
    previous["data"]["attempt"].update(config_ref="researcher", job={"operation": "generate"})
    records = [previous, {"kind": "execution_observation", "data": {"attempt_id": "b", "observation": {
        "final_accounting": True, "state": "failed", "reason": "worker_failed", "observed_utc": "2026-01-01T00:00:00Z"}}}]
    profile = SimpleNamespace(schedule=SimpleNamespace(failover=(), retry_reasons=("worker_failed",), backoff_seconds=1))
    pending_work = {"attempt_id": "b", "reservation_occupied": False, "cancellation_requested": False}

    assert execution_scheduling.retry_work(profile, records, pending_work)["refused_attempt_id"] == "a"


def quiet(monkeypatch):
    """A session and its view in which nothing but what a test adds decides the next action."""
    monkeypatch.setattr(native, "execution_budget_overrun", lambda session, records: False)
    monkeypatch.setattr(native, "deadline", lambda session: native.ordered(native.datetime.max.replace(
        tzinfo=native.timezone.utc)))
    session = SimpleNamespace(policy=SimpleNamespace(to_dict=lambda: {"human_review": False, "required_evaluators": []}),
        execution=SimpleNamespace(profile=SimpleNamespace(role_scopes=None, review_services=None, total_steps=8),
            ledger=lambda session, records: None))
    view = {"qualification": {"state": "qualified", "reason": None}, "policy_compatible": True,
        "authority": {"terminal_grants_available": True}, "execution": {"steps_used": 0, "pending": None},
        "usage": {"claims": None, "sources": None}, "accounting": {"original_outcomes": [{"original_id": "q"}]}}
    return session, view


@pytest.mark.parametrize(("withdrawn", "reason"), [(False, "unsupported_claim"), (True, "insufficient_evidence")])
def test_without_a_repair_nothing_else_happens_to_a_refused_draft_not_even_a_refresh(monkeypatch, withdrawn, reason):
    from evidence_wiki import execution_retractions, refresh_session

    session, view = quiet(monkeypatch)
    monkeypatch.setattr(execution_retractions, "no_source_left", lambda session: withdrawn)
    monkeypatch.setattr(native, "_draft_repair", lambda *args: None)
    monkeypatch.setattr(native, "_terminal_action", lambda session, view, outcome, reason: (outcome, reason))
    monkeypatch.setattr(refresh_session, "next_action", lambda *args: pytest.fail("refresh asked"))

    assert native._owner_action(session, view, [applied("a", "draft_refused")]) == ("abstained", reason)


def test_a_refusal_that_admission_already_gave_is_settled_even_after_the_attempts_deadline(monkeypatch):
    session, view = quiet(monkeypatch)
    view["execution"]["pending"] = {"attempt_id": "a", "applied": False, "deadline_utc": "2000-01-01T00:00:00+00:00"}

    assert native._owner_action(session, view, [observed("a")])["operation"] == "admit"


def test_a_settled_refusal_is_not_applied_again(monkeypatch):
    monkeypatch.setattr(native, "retained", lambda session: [applied("a", "draft_refused")])
    monkeypatch.setattr(native, "_apply_renewed", lambda *args: pytest.fail("applied again"))
    session = SimpleNamespace(execution=SimpleNamespace(profile=SimpleNamespace(review_services=None)))

    assert native._apply(session, "a") is None


def test_a_planner_is_not_asked_about_a_repair_without_a_target_claim(monkeypatch):
    records = [{"kind": "execution_cycle", "data": {"planner_config_ref": "planner"}}]
    monkeypatch.setattr(execution_planning, "configured", lambda *_: None)
    view = {"qualification": {"state": "qualified"}}
    for action in ({"operation": "repair", "purpose": "repair"}, {"operation": "repair", "purpose": "retry"}):
        assert execution_planning.proposed_action(None, view, records, action) is action
    # What a planner would have to answer is refused.
    with pytest.raises(Exception, match="claim_reference_required"):
        WorkProposal.from_dict({"schema_version": "research-work-proposal/v1", "basis_id": "sha256:" + "0" * 64,
            "candidates": [{"candidate_id": "next", "operation": "repair", "original_id": "q", "claim_id": None,
                "evidence_refs": [{"source_id": "web:a", "source_binding_id": "sha256:" + "0" * 64,
                    "excerpt_ref": "sha256:" + "0" * 64}], "rationale": "Exact permitted action"}]})


class Answers:
    """The owner scripts a refused draft is read with, on a plain directory of records."""

    def __init__(self, root, held):
        real = continuations.owner
        verifier = real("verify_quotes")
        config = verifier.load_config(root)
        entry = real("_strict_evidence").grounding_entry
        self.scripts = {
            "_strict_evidence": SimpleNamespace(configuration=lambda root: config, resolve_policy=lambda *a: {},
                grounding_entry=entry),
            "_draft_admission": SimpleNamespace(held_claims=lambda capture, policy: held),
            "_evidence_revision": SimpleNamespace(capture_workspace=lambda root: None)}
        self.real = real

    def __call__(self, name):
        return self.scripts.get(name) or self.real(name)


def claim(identifier, quote, *, source="web:a", slug="q", premises=()):
    return {"id": identifier, "question_slug": slug, "premises": list(premises), "text": f"Claim {identifier}.",
        "evidence": [{"source_id": source, "quote": quote, "location_hint": None, "anchor": None}]}


def packet(source_id, record="1"):
    return {"source_id": source_id, "record_sha256": record}


def refused(tmp_path, monkeypatch, claims, *, held=(), sources=("web:a", "web:b"), read=None):
    (tmp_path / "sources/normalized").mkdir(parents=True)
    (tmp_path / "research.yml").write_text("project:\n  name: Refused\n")
    verifier = continuations.owner("verify_quotes")
    config = verifier.load_config(tmp_path)
    for source_id in ("web:a", "web:b"):
        path, _label = verifier.normalized_record_path(tmp_path, config, source_id)
        path.write_text(f"---\nsource_id: {source_id}\n---\nThe mean rose by 2.4 degrees. It rained. It rained.\n")
    monkeypatch.setattr(continuations, "owner", Answers(tmp_path, list(held)))
    records = [{"kind": "execution_application", "data": {"attempt_id": "a", "original_id": "q",
        "proposal": {"inventory": {"claims": claims}}}},
        attempt("a", sources=[packet(source) for source in (sources if read is None else read)])]
    view = {"accounting": {"original_outcomes": [{"original_id": "q", "questions": [{"slug": "q"}]}]}}
    return continuations.refused_draft(SimpleNamespace(root=tmp_path), records, view, "a",
        [packet(source) for source in sources])


def test_the_defects_of_a_refused_draft_say_what_did_not_verify(tmp_path, monkeypatch):
    kept = claim("held", "Snow fell.")
    claims = [claim("missing", "Snow fell."), claim("twice", "It rained."), claim("cut", "4 degrees."),
        claim("right", "The mean rose by 2.4 degrees."), claim("elsewhere", "Snow fell.", slug="other"), kept]

    shown, defect = refused(tmp_path, monkeypatch, claims, held=[kept])

    # The claims of the original's questions are shown; what the claims file already holds was not judged.
    assert [item["id"] for item in shown] == ["missing", "twice", "cut", "right", "held"]
    assert [(row["claim_id"], row["result"], row.get("cut")) for row in defect["failed_evidence"]] == [
        ("missing", "quote_not_found", None), ("twice", "quote_ambiguous", None), ("cut", "quote_cut", "number")]
    assert defect["claim_ids"] == ["missing", "twice", "cut"]


def test_a_claim_that_names_a_source_no_longer_permitted_is_left_out_with_all_that_rests_on_it(tmp_path, monkeypatch):
    gone = claim("gone", "Snow fell.", source="web:b")
    gone["evidence"].append(claim("x", "Hail fell.")["evidence"][0])
    claims = [gone, claim("rests", "Snow fell.", premises=["gone"]), claim("stays", "Snow fell.")]

    shown, defect = refused(tmp_path, monkeypatch, claims, sources=("web:a",))

    assert [item["id"] for item in shown] == ["stays"]
    # Also the quote of the permitted source that the left-out claim has is not repeated.
    assert [row["claim_id"] for row in defect["failed_evidence"]] == ["stays"]
    assert "Hail" not in json.dumps([shown, defect])


def test_nothing_of_a_draft_is_repeated_once_its_worker_read_a_source_that_is_gone(tmp_path, monkeypatch):
    # The quote of the permitted source may well be a sentence of the other one, which the worker had also read.
    claims = [claim("stays", "Hail fell."), claim("gone", "Snow fell.", source="web:b")]

    shown, defect = refused(tmp_path, monkeypatch, claims, sources=("web:a",), read=("web:a", "web:b"))

    assert shown == []
    assert defect["failed_evidence"] == [
        {"claim_id": "stays", "evidence_index": 0, "source_id": "web:a", "result": "quote_not_found"}]
    assert "Hail" not in json.dumps(defect)


def test_a_source_that_changed_counts_as_gone():
    read = {"sources": [packet("web:a"), packet("web:b")]}
    assert not continuations.source_withdrawn(read, [packet("web:a"), packet("web:b"), packet("web:c")])
    assert continuations.source_withdrawn(read, [packet("web:a")])
    assert continuations.source_withdrawn(read, [packet("web:a"), packet("web:b", "2")])


def test_a_redraft_is_asked_for_what_the_refused_draft_was_asked_for():
    review = {"claim_id": "c", "operation": "evaluate", "passed": False}
    coverage = {"code": "strict_coverage_required", "claim_ids": ["c"],
        "accepted_source_ids": ["web:a", "web:b"], "unaccepted_source_ids": []}
    row = {"claim_id": "c", "evidence_index": 0, "source_id": "web:a", "result": "quote_cut", "cut": "number",
        "quote": "4 degrees."}
    held = {"code": "strict_grounding_failed", "claim_ids": ["c"], "failed_evidence": [row]}
    asked = [review, coverage, held]
    read = [packet("web:a"), packet("web:b")]
    records = [attempt("a", sources=read, defects=asked),
        # The redraft was asked for the same and for its own refused quotes, which the next one does not repeat.
        attempt("b", sources=read, defects=[*asked, {"code": "strict_grounding_failed"}], refused_attempt_id="a")]

    assert continuations.earlier_defects(records, "a", read) == asked
    assert continuations.earlier_defects(records, "b", read) == asked
    stripped = continuations.earlier_defects(records, "a", [packet("web:a")])
    assert stripped == [review, {**coverage, "accepted_source_ids": ["web:a"]},
        {**held, "failed_evidence": [{"claim_id": "c", "evidence_index": 0, "source_id": "web:a", "result": "quote_cut"}]}]


def test_a_repeated_targeted_repair_keeps_the_readability_findings_it_was_asked_to_repair():
    findings = [{"code": "unclear_scope", "field": "/text"}]
    records = [attempt("a")]
    records[0]["data"]["attempt"]["input"]["repair_scope"] = {"defect_evidence": {"presentation_findings": findings}}
    evidence = {"native_failures": []}

    continuations.add_refusal(evidence, records, "a", {"code": "strict_grounding_failed"})

    assert evidence == {"native_failures": [], "refused_draft": {"code": "strict_grounding_failed"},
        "presentation_findings": findings}


def test_the_claims_shown_again_fit_their_bound():
    big = [{"id": name, "text": "x" * (continuations.REFUSED_CLAIM_BYTES * 2 // 3)} for name in ("a", "b")]
    small = [{"id": "a", "text": "x"}, {"id": "b", "text": "y"}]

    assert continuations.claims_shown_again(small, {"claim_ids": ["a"]}) == small
    assert continuations.claims_shown_again(big, {"claim_ids": ["b"]}) == [big[1]]
    assert continuations.claims_shown_again(big, {"claim_ids": ["a", "b"]}) == []


@pytest.mark.parametrize(("action", "code"), [
    ({"operation": "repair", "purpose": "repair", "target_claim_id": "c", "claim_id": "c"}, "RESEARCH_PROTECTED_HANDOFF_UNSUPPORTED"),
    ({"operation": "repair", "purpose": "repair", "target_claim_id": "c", "claim_id": "c", "refused_attempt_id": "a"},
     "RESEARCH_PROTECTED_HANDOFF_UNSUPPORTED"),
    # The redraft of a refused first draft has no target and passes on to the next check.
    ({"operation": "repair", "purpose": "repair", "refused_attempt_id": "a"}, "RESEARCH_HOST_CAPABILITY_UNAVAILABLE"),
])
def test_a_targeted_repair_still_needs_the_protected_handoff(monkeypatch, action, code):
    monkeypatch.setattr(native, "require_machine_compatible", lambda session: None)
    monkeypatch.setattr(native, "owner", lambda name: SimpleNamespace(
        configured=lambda config: True, configuration=lambda root: {}))
    frozen = {"allowed_effects": ["model"], "host_capability_refs": {"model": "grant"}}
    session = SimpleNamespace(root=".", policy=SimpleNamespace(to_dict=lambda: frozen),
        context=SimpleNamespace(require_grant=lambda grant: None),
        execution=SimpleNamespace(executor=object(),
            profile=SimpleNamespace(review_delivery=None, disagreement=object(), input_handoff=None)))

    with pytest.raises(Exception) as refusal:
        native.reserve(session, "request", action, {})

    assert refusal.value.error_code == code
