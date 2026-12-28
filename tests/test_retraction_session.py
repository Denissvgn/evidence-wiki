"""A research session reads which of its sources are marked as retracted and pays for no review of a claim on one."""

import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from evidence_wiki import execution_continuations as continuations
from evidence_wiki import execution_retractions
from evidence_wiki import execution_session as native
from evidence_wiki.pack_discovery import owner
from evidence_wiki.workspace import Workspace
from tests import test_execution_session as reference
from tests.test_retraction_check import Workspace as Files

RETRACTED = {"type": "retraction", "doi": "10.1000/notice", "date": "2026-12-01", "asserted_by": "publisher"}


def record(source_id, status="retracted", notices=(RETRACTED,), doi="10.1000/x"):
    return json.dumps({"source_id": source_id, "doi": doi, "status": status, "checked_at": "2026-12-28T00:00:00Z",
        "reason": None, "notices": list(notices)}) + "\n"


def give_doi(root, source_id, doi="10.1000/x"):
    path = root / "sources" / "manifest.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    path.write_text("".join(json.dumps({**row, "doi": doi} if row["id"] == source_id else row) + "\n" for row in rows),
        encoding="utf-8")


def cited(root):
    claims = json.loads((root / "docs/research-claims.json").read_bytes())["claims"]
    return [item["source_id"] for claim in claims for item in claim["evidence"]]


def attempts(session):
    return [row["data"] for row in native.retained(session) if row["kind"] == "execution_attempt"]


def test_a_claim_on_a_retracted_source_costs_no_review_and_is_repaired_from_another(tmp_path, monkeypatch):
    root, policy, execution, context = reference.fixture.__wrapped__(
        tmp_path, monkeypatch, SimpleNamespace(param={"second_source": True}))
    rows = [json.loads(line) for line in (root / "sources/manifest.jsonl").read_text().splitlines()]
    second = next(row["id"] for row in rows if "raw/web/second.html" in row["raw_paths"])
    first = next(row["id"] for row in rows if row["id"] != second)
    Files(root).configure({"enabled": True})
    give_doi(root, first)
    (root / "sources" / "retractions.jsonl").write_text(record(first), encoding="utf-8")
    # The reference worker cites the first source whatever it is shown. Its repair takes what it is given.
    command = execution.executor._commands["researcher"]
    wrapper = ("import json,subprocess,sys; incoming=sys.stdin.read(); job=json.loads(incoming)['input']; "
        "result=subprocess.run(" + repr(list(command)) + ",input=incoming,text=True,capture_output=True,check=True); "
        "output=json.loads(result.stdout); shown=job['sources'][0]; "
        "output['proposal']['inventory']['claims'][0]['evidence'][0].update(source_id=shown['source_id'], "
        "record_sha256=shown['record_sha256'], quote='A second study measured solar reflectance as 0.74.') "
        "if job['purpose']=='repair' else None; "
        "output.update(coverage_links=[{'slug':'q','facet_id':'primary','source_ids':[shown['source_id']]}]) "
        "if job['purpose']=='repair' else None; print(json.dumps(output))")
    execution.executor._commands["researcher"] = (*command[:-1], wrapper)
    context = replace(context, grants=context.grants | {"coverage_session.examine", "coverage_observation.observe",
        "retrieval_operations.search"})

    with context.activate(), Workspace.open(root) as workspace:
        with workspace.research.session(policy, run_id="retracted", execution=execution) as session:
            final = session.run_until_terminal(
                request_id="drive", expected_basis_id=session.current()["basis_id"], max_steps=64)
            done = attempts(session)

    assert [row["purpose"] for row in done] == ["generate", "repair", "evaluate"], final
    for row in done[:2]:
        assert [source["source_id"] for source in row["attempt"]["input"]["sources"]] == [second]
    assert done[1]["attempt"]["input"]["defects"] == [{"code": "source_retracted", "claim_ids": ["observation"],
        "failed_evidence": [{"claim_id": "observation", "evidence_index": 0, "source_id": first, "result": "retracted",
            "notices": [{key: RETRACTED[key] for key in ("type", "doi", "date")}]}]}]
    assert final["outcome"] == "accepted", final
    assert cited(root) == [second]


def test_a_look_up_leaves_an_open_session_open_and_its_retraction_is_seen_next(tmp_path, monkeypatch):
    root, policy, execution, context = reference.fixture.__wrapped__(tmp_path, monkeypatch)
    source_id = json.loads((root / "sources/manifest.jsonl").read_text())["id"]
    Files(root).configure({"enabled": True})
    give_doi(root, source_id)
    store = root / "sources" / "retractions.jsonl"

    with context.activate(), Workspace.open(root) as workspace:
        with workspace.research.session(policy, run_id="looked-up", execution=execution) as session:
            for index in range(16):
                step = session.advance(request_id=f"step-{index}", expected_basis_id=session.current()["basis_id"])
                assert not step["terminal"], step
                if any(row["kind"] == "execution_applied" for row in native.retained(session)):
                    break
            basis = session.current()["basis_id"]
            store.write_text(record(source_id, "none_recorded", ()), encoding="utf-8")
            assert session.current()["basis_id"] == basis
            assert session.next()["actions"][0]["operation"] == "evaluate"
            store.write_text(record(source_id), encoding="utf-8")
            final = session.advance(request_id="after", expected_basis_id=basis)
            done = [row["purpose"] for row in attempts(session)]

    assert (final["terminal"], final["outcome"], done) == (True, "abstained", ["generate"]), final


def test_look_up_records_are_no_part_of_any_basis():
    revision = owner("_evidence_revision")
    files = {"research.yml": b"a", "log.md": b"b", "index.md": b"c", "runs/x": b"d", "sources/manifest.jsonl": b"e"}
    before = native._basis_of(SimpleNamespace(files=files))
    drafts = owner("_draft_admission")
    capture = SimpleNamespace(files=files, directories=("sources",))
    controls = {"files": [], "new_directories": []}
    admitted = drafts.dependencies(capture, "docs/claims.json", [], controls)
    # The identities as they were computed before there was such a file.
    assert before == revision.content_id("research-session-input-basis/v1", {
        name: "sha256:" + native.hashlib.sha256(raw).hexdigest() for name, raw in files.items()
        if name != "log.md" and not name.startswith("runs/")})
    assert admitted == revision.content_id("evidence-draft-inputs/v1", {
        "files": {name: drafts.file_hash(raw) for name, raw in files.items()}, "directories": ["sources"]})

    files["sources/retractions.jsonl"] = b"looked up"

    assert native._basis_of(SimpleNamespace(files=files)) == before
    assert drafts.dependencies(capture, "docs/claims.json", [], controls) == admitted


@pytest.fixture
def answered(tmp_path):
    """A workspace with one question, whose only source is marked, and a claim about it."""
    root = tmp_path / "workspace"
    for name in ("sources", "wiki/questions"):
        (root / name).mkdir(parents=True)
    (root / "research.yml").write_text("integrations:\n  retractions:\n    enabled: true\n", encoding="utf-8")
    (root / "sources/manifest.jsonl").write_text(
        json.dumps({"id": "web:a", "kind": "web", "doi": "10.1000/x"}) + "\n", encoding="utf-8")
    (root / "sources/retractions.jsonl").write_text(record("web:a"), encoding="utf-8")
    page = root / "wiki/questions/q.md"
    page.write_text("---\ntype: question\nstatus: open\n---\n", encoding="utf-8")
    claim = {"id": "c", "question_slug": "q", "premises": [], "evidence": [{"source_id": "web:a"}]}
    return SimpleNamespace(root=root, page=page, claim=claim, session=SimpleNamespace(root=root))


@pytest.mark.parametrize("status", ["retracted", "concern"])
def test_a_retraction_and_a_concern_both_rule_a_claim_out(answered, status):
    (answered.root / "sources/retractions.jsonl").write_text(record("web:a", status), encoding="utf-8")

    (row,) = execution_retractions.flagged_evidence(answered.session, [answered.claim])

    assert (row["claim_id"], row["source_id"], row["result"]) == ("c", "web:a", status)
    assert execution_retractions.unflagged(answered.session, [{"source_id": "web:a"}, {"source_id": "web:b"}]) == [
        {"source_id": "web:b"}]


def test_a_claim_that_rests_on_a_marked_premise_is_ruled_out(answered):
    derived = {**answered.claim, "id": "derived", "premises": ["c"], "evidence": []}

    rows = execution_retractions.flagged_evidence(answered.session, [derived], inventory=[answered.claim, derived])

    assert [row["claim_id"] for row in rows] == ["derived"]


def test_an_acceptance_counts_on_an_answered_question_only(answered):
    retractions = owner("_retractions")
    items = " | ".join(sorted(retractions.seen_items("web:a", {"status": "retracted", "notices": [RETRACTED]})))
    review = ("human_reviews:\n  - policy: retracted_source\n    verdict: accepted\n    reviewed_by: auditor\n"
        f"    accepted_notices: '{items}'\n")
    for status, ruled_out in (("open", True), ("answered", False)):
        answered.page.write_text(f"---\ntype: question\nstatus: {status}\n{review}---\n", encoding="utf-8")
        assert bool(execution_retractions.flagged_evidence(answered.session, [answered.claim])) is ruled_out


def test_with_the_switch_off_nothing_is_ruled_out(answered):
    (answered.root / "research.yml").write_text("integrations: {}\n", encoding="utf-8")

    assert execution_retractions.flagged_evidence(answered.session, [answered.claim]) == []
    assert execution_retractions.unflagged(answered.session, [{"source_id": "web:a"}]) == [{"source_id": "web:a"}]
    action = {"operation": "evaluate", "claim_id": "c"}
    assert execution_retractions.without_flagged_review(answered.session, {}, action) is action


@pytest.mark.parametrize("operation", ["evaluate", "adjudicate"])
def test_a_retry_that_was_chosen_before_the_mark_is_not_paid_for(answered, monkeypatch, operation):
    real = execution_retractions.owner
    strict = SimpleNamespace(prepare_review=lambda root, claim: {"snapshot": {"claim": answered.claim, "premises": []}})
    monkeypatch.setattr(execution_retractions, "owner",
        lambda name: strict if name == "strict_evidence" else real(name))
    monkeypatch.setattr(native, "_terminal_action", lambda session, view, outcome, reason: (outcome, reason))

    ended = execution_retractions.without_flagged_review(
        answered.session, {}, {"operation": operation, "claim_id": "c"})

    assert ended == ("abstained", "unsupported_claim")


@pytest.mark.parametrize(("others", "qualification", "codes"), [
    (["web:a", "web:b"], "supported", ["source_retracted"]),
    (["web:a", "web:b"], "contested", []),
    (["web:a"], "supported", []),
])
def test_a_repair_needs_another_source_and_a_claim_that_it_can_settle(answered, others, qualification, codes):
    allowed = {"continuation_limits": {"repair_cycles": 1}, "allowed_effects": ["revise"],
        "host_capability_refs": {"revise": "grant"}}
    session = SimpleNamespace(root=answered.root, policy=SimpleNamespace(to_dict=lambda: allowed),
        execution=SimpleNamespace(profile=SimpleNamespace(role_scopes=None)))
    claim = {**answered.claim, "qualification": qualification}
    flagged = execution_retractions.flagged_evidence(session, [claim])

    defects = native._repair_defects(session, {"usage": {"repair_cycles": 0}}, [{"claim": claim, "reasons": []}],
        [{"source_id": name} for name in others], flagged)

    assert [defect["code"] for defect in defects] == codes


@pytest.mark.parametrize(("sources", "repair"), [(["web:a", "web:b"], True), (["web:a"], False)])
def test_where_disagreement_is_resolved_the_claim_fails_the_gate(answered, monkeypatch, sources, repair):
    context = SimpleNamespace(check_owner=lambda **_: None, check=lambda *_, **__: None,
        document=lambda: {"manifest": {"context_complete": True}})
    monkeypatch.setattr(continuations, "create_review_context", lambda **_: context)
    monkeypatch.setattr(native, "_complete_context_kwargs", lambda session, prepared: {})
    monkeypatch.setattr(native, "_review_basis", lambda prepared: "basis")
    scopes = SimpleNamespace(scopes=[SimpleNamespace(task_role="repair")])
    policy = {"allowed_effects": ["model"], "host_capability_refs": {"model": "grant"}}
    session = SimpleNamespace(root=answered.root, policy=SimpleNamespace(to_dict=lambda: policy),
        execution=SimpleNamespace(profile=SimpleNamespace(role_scopes=scopes, disagreement=None)))
    view = {"qualification": {"state": "qualified"}, "authority": {"terminal_grants_available": True},
        "execution": {"accounting": None, "steps_used": 0, "steps_limit": 1},
        "usage": {"repair_cycles": 0, "adjudication_cycles": 0, "acquisition_attempts": 0}}
    prepared = {"snapshot": {"claim": answered.claim, "premises": []}, "rubric": {},
        "result": {"claims": [{"claim": answered.claim, "observation": {"reasons": []}}]}}

    gates = continuations.current_gates(session, view, prepared, [{"source_id": name} for name in sources])

    assert (gates["mechanical"], gates["repair_available"]) == ("fail", repair)


def test_a_targeted_repair_is_told_which_notices_rule_its_source_out(answered, monkeypatch):
    monkeypatch.setattr(continuations, "project_claim", lambda *_, **__: {"reviews": []})
    session = SimpleNamespace(root=answered.root, execution=SimpleNamespace(records=lambda session: []))
    prepared = {"snapshot": {"claim": answered.claim, "premises": []},
        "result": {"claims": [{"claim": answered.claim, "observation": {"reasons": []}}]}}

    evidence = continuations.repair_evidence(session, "c", prepared, [{"source_id": "web:a"}])

    assert evidence["retraction"]["code"] == "source_retracted"
    assert [row["source_id"] for row in evidence["retraction"]["failed_evidence"]] == ["web:a"]
