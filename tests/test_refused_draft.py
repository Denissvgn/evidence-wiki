"""A draft that admission refuses for a quote is repaired where the policy permits it."""

import json
from types import SimpleNamespace

import pytest
import yaml

from evidence_wiki import Workspace, history_operations
from evidence_wiki import execution_continuations as continuations
from evidence_wiki import execution_session as native
from evidence_wiki.pack_discovery import owner
from tests.test_unaccepted_source_review import prepared

# The first source of the reference session says "Measured solar reflectance was 0.74."
CUT = "Measured solar reflectance was 0.7"
CLAIMS = "output['proposal']['inventory']['claims']"
MISQUOTE = f"{CLAIMS}[0]['evidence'][0].update(quote={CUT!r})"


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


def test_a_refused_draft_is_repaired_after_a_crash_between_its_two_records(tmp_path, monkeypatch):
    root, policy, execution, context = prepared(tmp_path, monkeypatch, f"{MISQUOTE} if purpose == 'generate' else None", {})
    keep = native.append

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
    assert [row["purpose"] for row in made] == ["generate", "repair", "evaluate"]
    assert settled(rows) == ["draft_refused", "generate", "evaluate"]
    assert sum(row["kind"] == "execution_application_failed" for row in rows) == 1
    repair = made[1]["attempt"]["input"]
    assert [claim["id"] for claim in repair["refused_claims"]] == ["observation"]
    (defect,) = repair["defects"]
    assert defect["claim_ids"] == ["observation"]
    assert [(row["result"], row["cut"], row["quote"]) for row in defect["failed_evidence"]] == [("quote_cut", "number", CUT)]
    assert native.DRAFT_REFUSED in repair["instructions"]
    assert "target_claim_id" not in made[1] and made[1]["refused_attempt_id"] == made[0]["attempt"]["attempt_id"]


def test_where_disagreement_is_resolved_a_refused_first_draft_is_drafted_again(tmp_path, monkeypatch):
    # The repair worker of the reference session declares no coverage links, so the redraft is given them here.
    changes = (f"{MISQUOTE} if purpose == 'generate' else None; claims={CLAIMS}; "
        "output.update(coverage_links=[{'slug':'q','facet_id':'primary',"
        "'source_ids':[claims[0]['evidence'][0]['source_id']]}]) if purpose == 'repair' else None")
    root, policy, execution, context = prepared(
        tmp_path, monkeypatch, changes, {"role_isolation": True, "repair": True, "disagreement": True})
    # The profile demands the protected handoff of a targeted repair, which a redraft is not.
    assert execution.profile.input_handoff is not None
    with context.activate(), Workspace.open(root) as workspace:
        with workspace.research.session(policy, run_id="redraft", execution=execution) as session:
            final = session.run_until_terminal(
                request_id="drive", expected_basis_id=session.current()["basis_id"], max_steps=32)
            rows = native.retained(session)

    assert final["outcome"] == "accepted", final
    made = attempts(rows)
    assert [row["purpose"] for row in made] == ["generate", "repair", "evaluate", "evaluate"]
    repair = made[1]["attempt"]["input"]
    assert "repair_scope" not in repair and "target_claim_id" not in made[1] and "disagreement" not in made[1]
    assert [claim["id"] for claim in repair["refused_claims"]] == ["observation"]
    assert settled(rows) == ["draft_refused", "generate", "evaluate", "evaluate"]


def test_a_redraft_goes_without_a_withdrawn_source_and_ends_the_run_when_refused_without_a_cycle(tmp_path, monkeypatch):
    # The draft quotes two sources and misquotes the first. The second is withdrawn before the redraft.
    options = {"second_claim": True, "repair_cycles": 1}
    changes = (f"{MISQUOTE}; claims={CLAIMS}; "
        "claims[:]=[claim for claim in claims if claim['id'] != 'supplement'] if purpose == 'repair' else claims; "
        "output.update(coverage_links=[{'slug':'q','facet_id':'primary',"
        "'source_ids':[claims[0]['evidence'][0]['source_id']]}]) if purpose == 'repair' else None")
    root, policy, execution, context = prepared(tmp_path, monkeypatch, changes, options)
    with context.activate(), Workspace.open(root) as workspace:
        with workspace.research.session(policy, run_id="twice", execution=execution) as session:
            for index in range(16):
                assert not advance(session, f"step-{index}")["terminal"]
                if settled(native.retained(session)):
                    break

    options["authority"].revoke(owner("_evidence_usage"), options["second"])
    with context.activate(), Workspace.open(root) as workspace:
        with workspace.research.session(policy, run_id="twice", execution=execution) as session:
            final = finish(session)
            rows = native.retained(session)

    assert (final["outcome"], final["reason"]) == ("abstained", "unsupported_claim"), final
    made = attempts(rows)
    assert [row["purpose"] for row in made] == ["generate", "repair"]
    assert settled(rows) == ["draft_refused", "draft_refused"]
    assert not claims_file(root).exists()
    draft, repair = made[0]["attempt"]["input"], made[1]["attempt"]["input"]
    assert len(draft["sources"]) == 2
    # The withdrawn source is gone, and with it the whole claim that quoted it: its words may come from there.
    assert [claim["id"] for claim in repair["refused_claims"]] == ["observation"]
    assert [source["source_id"] for source in repair["sources"]] == [repair["refused_claims"][0]["evidence"][0]["source_id"]]
    assert "emissivity" not in json.dumps({key: repair[key] for key in ("refused_claims", "defects")})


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
    monkeypatch.setattr(continuations, "refused_draft",
        lambda *args: ([], {"failed_evidence": [{}] if failing else []}))

    action = native._draft_repair(session, {"usage": {"repair_cycles": used}}, records, "q")

    assert (action is not None) is repaired
    assert action is None or (action["operation"], action["refused_attempt_id"]) == ("repair", "a")


def test_without_a_repair_nothing_else_happens_to_a_refused_draft_not_even_a_refresh(monkeypatch):
    from evidence_wiki import refresh_session

    monkeypatch.setattr(native, "_draft_repair", lambda *args: None)
    monkeypatch.setattr(native, "_terminal_action", lambda session, view, outcome, reason: (outcome, reason))
    monkeypatch.setattr(native, "execution_budget_overrun", lambda session, records: False)
    monkeypatch.setattr(refresh_session, "next_action", lambda *args: pytest.fail("refresh asked"))
    session = SimpleNamespace(policy=SimpleNamespace(to_dict=lambda: {"human_review": False, "required_evaluators": []}),
        execution=SimpleNamespace(profile=SimpleNamespace(role_scopes=None, review_services=None, total_steps=8),
            ledger=lambda session, records: None))
    view = {"qualification": {"state": "qualified", "reason": None}, "policy_compatible": True,
        "authority": {"terminal_grants_available": True}, "execution": {"steps_used": 0, "pending": None},
        "usage": {"claims": None, "sources": None}, "accounting": {"original_outcomes": [{"original_id": "q"}]}}
    records = [applied("a", "draft_refused")]
    monkeypatch.setattr(native, "deadline", lambda session: native.ordered(native.datetime.max.replace(
        tzinfo=native.timezone.utc)))

    assert native._owner_action(session, view, records) == ("abstained", "unsupported_claim")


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


def refused(tmp_path, monkeypatch, claims, *, held=(), sources=("web:a", "web:b")):
    (tmp_path / "sources/normalized").mkdir(parents=True)
    (tmp_path / "research.yml").write_text("project:\n  name: Refused\n")
    verifier = continuations.owner("verify_quotes")
    config = verifier.load_config(tmp_path)
    for source_id in ("web:a", "web:b"):
        path, _label = verifier.normalized_record_path(tmp_path, config, source_id)
        path.write_text(f"---\nsource_id: {source_id}\n---\nThe mean rose by 2.4 degrees. It rained. It rained.\n")
    monkeypatch.setattr(continuations, "owner", Answers(tmp_path, list(held)))
    records = [{"kind": "execution_application", "data": {"attempt_id": "a", "original_id": "q",
        "proposal": {"inventory": {"claims": claims}}}}]
    view = {"accounting": {"original_outcomes": [{"original_id": "q", "questions": [{"slug": "q"}]}]}}
    return continuations.refused_draft(SimpleNamespace(root=tmp_path), records, view, "a",
        [{"source_id": source} for source in sources])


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
