"""A claim that coverage rules out is linked, repaired or abandoned before a review is paid for."""

from dataclasses import replace
from types import SimpleNamespace

import pytest

from evidence_wiki import Workspace
from evidence_wiki import execution_session as native
from tests import test_execution_session as reference

COVERAGE_GRANTS = {"coverage_session.examine", "coverage_observation.observe", "retrieval_operations.search"}


def prepared(tmp_path, monkeypatch, changes, options):
    """A session's workspace, policy and execution, with workers whose output ``changes`` edits."""
    root, policy, execution, context = reference.fixture.__wrapped__(tmp_path, monkeypatch, SimpleNamespace(param=options))
    for config_ref in {"researcher", "repairer"} & set(execution.executor._commands):
        command = execution.executor._commands[config_ref]
        wrapper = ("import json,subprocess,sys; incoming=sys.stdin.read(); purpose=json.loads(incoming)['input']['purpose']; "
            "result=subprocess.run(" + repr(list(command)) + ",input=incoming,text=True,capture_output=True,check=True); "
            "output=json.loads(result.stdout); " + changes + "; print(json.dumps(output))")
        execution.executor._commands[config_ref] = (*command[:-1], wrapper)
    context = replace(context, grants=context.grants | COVERAGE_GRANTS)
    return root, policy, execution, context


def drive(tmp_path, monkeypatch, changes, *, until=None, admitted=None, **options):
    """Run one session whose workers' output ``changes`` edits, and return what it retained.

    It runs to its end, or until it has dispatched work with the purpose ``until``. ``admitted`` is called with the
    workspace once the first draft is admitted, before anything else happens to it.
    """
    root, policy, execution, context = prepared(tmp_path, monkeypatch, changes, options)

    def retained_attempts(session):
        return [row["data"] for row in native.retained(session) if row["kind"] == "execution_attempt"]

    with context.activate(), Workspace.open(root) as workspace:
        with workspace.research.session(policy, run_id="linking", execution=execution) as session:
            for index in range(16 if admitted else 0):
                final = session.advance(request_id=f"draft-{index}", expected_basis_id=session.current()["basis_id"])
                assert not final["terminal"], final
                if any(row["kind"] == "execution_applied" for row in native.retained(session)):
                    admitted(root)
                    break
            if until is None:
                final = session.run_until_terminal(request_id="drive", expected_basis_id=session.current()["basis_id"], max_steps=64)
            for index in range(16 if until else 0):
                final = session.advance(request_id=f"step-{index}", expected_basis_id=session.current()["basis_id"])
                assert not final["terminal"], final
                if until in {row["purpose"] for row in retained_attempts(session)}:
                    break
            attempts = retained_attempts(session)
            originals = session.current()["accounting"]["original_outcomes"]
            proposed = session.search_proposals()
            return SimpleNamespace(final=final, attempts=attempts, proposed=proposed, purposes=[row["purpose"] for row in attempts],
                limits=policy.to_dict()["continuation_limits"],
                questions={question["slug"]: question["status"] for row in originals for question in row["questions"]})


def source_of(attempt):
    return attempt["attempt"]["input"]["sources"][0]["source_id"]


def test_a_worker_that_forgot_its_links_repairs_them_before_the_review(tmp_path, monkeypatch):
    run = drive(tmp_path, monkeypatch, "output.update(coverage_links=[]) if purpose == 'generate' else None")

    assert run.final["outcome"] == "accepted", run.final
    assert run.purposes == ["generate", "repair", "evaluate"]
    assert run.proposed["originals"] == run.proposed["proposals"] == []
    repair = run.attempts[1]
    assert repair["attempt"]["input"]["defects"] == [{"code": "strict_coverage_required", "claim_ids": ["observation"],
        "coverage_verdict": "blocked", "failed_facets": ["primary"], "accepted_source_ids": [],
        "unaccepted_source_ids": [source_of(repair)]}]


def test_a_worker_that_never_links_its_source_costs_no_review(tmp_path, monkeypatch):
    run = drive(tmp_path, monkeypatch, "output.update(coverage_links=[])")

    assert run.final["outcome"] == "abstained", run.final
    assert run.limits["repair_cycles"] > 0
    assert run.purposes == ["generate"] + ["repair"] * run.limits["repair_cycles"]
    # The session ends for want of a source for a required facet, so it says what to search for.
    assert {target["facet_id"] for row in run.proposed["proposals"] for target in row["targets"]} == {None, "primary"}


def test_a_targeted_repair_is_told_which_sources_it_may_quote(tmp_path, monkeypatch):
    run = drive(tmp_path, monkeypatch, "output.update(coverage_links=[])", role_isolation=True, repair=True, disagreement=True)

    assert run.final["outcome"] in {"abstained", "rejected"}, run.final
    assert "evaluate" not in run.purposes and run.purposes[:2] == ["generate", "repair"]
    repair = run.attempts[1]["attempt"]["input"]
    evidence = repair["repair_scope"]["defect_evidence"]
    assert evidence["first_pass_criteria"] == [] and evidence["native_failures"] == ["strict_coverage_required"]
    assert evidence["coverage"] == {"code": "strict_coverage_required", "claim_ids": ["observation"],
        "accepted_source_ids": [], "unaccepted_source_ids": [source_of(run.attempts[1])]}


def test_a_coverage_worker_may_link_the_source_before_the_review(tmp_path, monkeypatch):
    run = drive(tmp_path, monkeypatch, "output.update(coverage_links=[])", until="evaluate",
        role_isolation=True, coverage_examination=True, simulated_model_usage=True)

    assert run.purposes == ["generate", "coverage", "evaluate"]


@pytest.mark.parametrize("qualification", ["insufficient_evidence", "supported"])
def test_a_ruled_out_question_costs_nothing_more_and_keeps_the_other_answer(tmp_path, monkeypatch, qualification):
    # The second claim could be linked in a repair, but that would draft the good claim again as well.
    gap = ("gap=json.loads(json.dumps(output['proposal']['inventory']['claims'][0])); "
        "gap.update(id='gap',question_slug='refinement',qualification='" + qualification + "',text='No independent observation was retained.'); "
        "output['proposal']['inventory']['claims'].append(gap)")
    run = drive(tmp_path, monkeypatch, gap, derived_partial=True, allow_partial=True)

    assert run.purposes == ["generate", "evaluate"]
    assert run.attempts[1]["claim_id"] == "observation"
    assert run.questions == {"q": "answered", "refinement": run.questions["refinement"]}
    assert run.questions["refinement"] != "answered"


def coverage_of(**facet):
    values = {"facet_id": "f", "required": True, "facet_verdict": "blocked", "accepted_source_ids": [],
        "blocking_request_ids": [], "policy_results": [], **facet}
    return {"coverage_verdict": "blocked", "coverage_facets": [values], "failed_facets": ["f"]}


@pytest.mark.parametrize(("coverage", "qualification", "expected"), [
    (coverage_of(), "supported", True),
    (coverage_of(facet_verdict="pass", accepted_source_ids=["web:other"]), "supported", True),
    (coverage_of(), "insufficient_evidence", False),
    (coverage_of(), "contested", False),
    (coverage_of(blocking_request_ids=["req-1"]), "supported", False),
    (coverage_of(policy_results=[{"policy": "p", "verdict": "fail"}]), "supported", False),
    ({"coverage_verdict": None, "coverage_facets": [], "failed_facets": []}, "supported", False),
])
def test_a_repair_is_paid_for_only_where_links_or_quotes_can_help(coverage, qualification, expected):
    from evidence_wiki.execution_continuations import worker_can_fix

    assert worker_can_fix(coverage, {"qualification": qualification}) is expected


def test_defects_name_only_sources_the_worker_was_given():
    from evidence_wiki.execution_continuations import coverage_defect

    coverage = coverage_of(facet_verdict="pass", accepted_source_ids=["web:a", "web:hidden"])
    assert coverage_defect(coverage, [{"id": "c"}], ["web:a", "web:b"]) == {"code": "strict_coverage_required",
        "claim_ids": ["c"], "accepted_source_ids": ["web:a"], "unaccepted_source_ids": ["web:b"]}
