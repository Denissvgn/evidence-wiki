"""A research session reads which of its sources are marked as retracted and pays for no review of a claim on one."""

import importlib
import json
import threading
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

    assert (final["terminal"], final["outcome"], final["reason"], done) == (
        True, "abstained", "insufficient_evidence", ["generate"]), final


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


def test_a_premise_counts_as_its_own_question_was_accepted(answered):
    retractions = owner("_retractions")
    items = " | ".join(sorted(retractions.seen_items("web:a", {"status": "retracted", "notices": [RETRACTED]})))
    answered.page.write_text("---\ntype: question\nstatus: answered\nhuman_reviews:\n  - policy: retracted_source\n"
        f"    verdict: accepted\n    reviewed_by: auditor\n    accepted_notices: '{items}'\n---\n", encoding="utf-8")
    derived = {**answered.claim, "id": "derived", "question_slug": "other", "premises": ["c"], "evidence": []}
    direct = {**answered.claim, "id": "direct", "question_slug": "other"}

    rows = execution_retractions.flagged_evidence(
        answered.session, [derived, direct], inventory=[answered.claim, derived, direct])

    assert [row["claim_id"] for row in rows] == ["direct"]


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
    assert execution_retractions.without_work_in_vain(answered.session, {}, action) is action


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


@pytest.fixture
def held(answered):
    """The same, with the claim in the claims file of a strict workspace."""
    (answered.root / "AGENTS.md").write_text("Retain exact observations.\n", encoding="utf-8")
    digest = "sha256:" + native.hashlib.sha256((answered.root / "AGENTS.md").read_bytes()).hexdigest()
    checks = ("support", "source_suitability", "scope", "time", "units", "counterevidence")
    config = {"integrations": {"retractions": {"enabled": True}}, "strict_evidence": {
        "schema_version": "evidence-strict-policy/v1", "policy_id": "local", "revision": "1",
        "assurance": "artifact_checked", "claims_path": "claims.json", "instructions": {"AGENTS.md": digest},
        "rubric": {"id": "r", "revision": "1", "criteria": dict.fromkeys(checks, "Review it.")},
        "human_review": False, "max_source_age_seconds": 3600, "max_review_age_seconds": 3600}}
    (answered.root / "research.yml").write_text(json.dumps(config), encoding="utf-8")
    claim = {"id": "c", "question_slug": "q", "qualification": "supported", "text": "It was 0.74.", "scope": "Study.",
        "time": "Then.", "units": "None.", "premises": [], "derivation": None, "limitations": ["Synthetic."],
        "evidence": [{"source_id": "web:a", "record_sha256": digest, "observed_at": "2026-12-28T00:00:00+00:00",
            "capture": "primary", "quote": "It was 0.74.", "location_hint": None, "anchor": None}]}
    (answered.root / "claims.json").write_text(json.dumps({"schema_version": "evidence-strict-claims/v1",
        "questions": [{"slug": "q", "original_id": "q", "question": "What was it?"}], "claims": [claim]}),
        encoding="utf-8")
    answered.claim, answered.config = claim, config
    return answered


def sources_of(monkeypatch, *names):
    monkeypatch.setattr(native, "_sources", lambda session: ([{"source_id": name} for name in names], []))


EVALUATE = {"operation": "evaluate", "purpose": "evaluate", "claim_id": "c"}
DRAFT = {"operation": "generate", "purpose": "generate"}


@pytest.mark.parametrize("action", [
    EVALUATE,
    {"operation": "evaluate", "purpose": "retry", "retry_purpose": "evaluate", "claim_id": "c"},
    {"operation": "adjudicate", "purpose": "adjudicate", "claim_id": "c"},
    {"operation": "evaluate", "purpose": "semantic_adjudicate", "claim_id": "c"},
    {"operation": "examine", "kind": "coverage", "question_slug": "q", "claim_id": None},
    {"operation": "examine", "kind": "counterevidence", "question_slug": "q", "claim_id": "c"},
    {"operation": "generate", "purpose": "coverage", "examination_instruction": {"claims": [{"id": "c"}]}},
    {"operation": "evaluate", "purpose": "counterevidence", "claim_id": "c",
        "examination_instruction": {"claims": [{"id": "c"}]}},
])
def test_no_work_on_a_marked_claim_is_paid_for(held, monkeypatch, action):
    sources_of(monkeypatch, "web:a", "web:b")
    assert execution_retractions.marked_claims(held.session) == {"c": "q"}
    assert execution_retractions.paid_in_vain(held.session, action) == ("abstained", "unsupported_claim")

    sources_of(monkeypatch, "web:a")

    assert execution_retractions.paid_in_vain(held.session, action) == ("abstained", "insufficient_evidence")


def test_work_that_can_lead_to_a_release_is_paid_for(held, monkeypatch):
    sources_of(monkeypatch, "web:a", "web:b")

    for action in (DRAFT, {**EVALUATE, "claim_id": "other"}, {"operation": "examine", "kind": "coverage",
            "question_slug": "other"}, {"operation": "resolve"}, {"operation": "terminal"}):
        assert execution_retractions.paid_in_vain(held.session, action) is None, action


@pytest.mark.parametrize("action", [
    DRAFT, {"operation": "repair", "purpose": "repair"},
    {"operation": "generate", "purpose": "retry", "retry_purpose": "generate"},
    {"operation": "prepare", "refresh_request_id": "r"},
    # A calculation is interpreted for a draft.
    {"operation": "calculate"}, {"operation": "generate", "purpose": "calculation"},
])
def test_nothing_is_drafted_where_every_source_is_marked(held, monkeypatch, action):
    sources_of(monkeypatch, "web:a")

    assert execution_retractions.paid_in_vain(held.session, action) == ("abstained", "insufficient_evidence")


@pytest.mark.parametrize("damage", ["store", "setting"])
def test_nothing_is_paid_for_while_the_records_cannot_be_read(held, monkeypatch, damage):
    sources_of(monkeypatch, "web:b")
    if damage == "store":
        (held.root / "sources/retractions.jsonl").write_text("half a line\n", encoding="utf-8")
    else:
        held.config["integrations"]["retractions"] = {"enable": True}
        (held.root / "research.yml").write_text(json.dumps(held.config), encoding="utf-8")

    for action in (DRAFT, EVALUATE, {"operation": "calculate"}, {"operation": "prepare", "refresh_request_id": "r"}):
        assert execution_retractions.paid_in_vain(held.session, action) == ("abstained", "mechanical_failure")
    assert execution_retractions.paid_in_vain(held.session, {"operation": "prepare"}) is None


@pytest.mark.parametrize("action", [EVALUATE, DRAFT])
def test_the_next_action_of_a_session_is_not_one_paid_for_in_vain(held, monkeypatch, action):
    sources_of(monkeypatch, "web:a")
    monkeypatch.setattr(native, "_owner_action", lambda *_, **__: {**action, "original_id": "q", "reason": "next"})
    monkeypatch.setattr(native, "_terminal_action",
        lambda session, view, outcome, reason: {"operation": "terminal", "reason": reason})
    held.session.execution = SimpleNamespace(profile=SimpleNamespace(readability=None, artifact_delivery=None))

    chosen = native._action(held.session, {"execution": {"pending": None}}, [])

    assert chosen == {"operation": "terminal", "reason": "insufficient_evidence"}


def test_no_reservation_is_made_for_a_marked_claim(held, monkeypatch):
    sources_of(monkeypatch, "web:a", "web:b")
    monkeypatch.setattr(native, "require_machine_compatible", lambda session: None)
    policy = {"allowed_effects": ["model"], "host_capability_refs": {"model": "grant"}}
    held.session.policy = SimpleNamespace(to_dict=lambda: policy)
    held.session.context = SimpleNamespace(require_grant=lambda name: None)
    held.session.execution = SimpleNamespace(profile=SimpleNamespace())

    with pytest.raises(Exception) as refusal:
        native.reserve(held.session, "request", EVALUATE, {})

    assert refusal.value.error_code == "RESEARCH_SOURCE_SCOPE_UNSUPPORTED"


def test_a_marked_question_is_not_examined(monkeypatch):
    from evidence_wiki import coverage_gate

    monkeypatch.setattr(execution_retractions, "marked_claims", lambda session: {"c": "marked"})
    monkeypatch.setattr(coverage_gate, "observe", lambda root, question_slug, source_ids: {
        "basis_id": question_slug, "claims": [{"id": "c"}]})
    monkeypatch.setattr(coverage_gate, "current_objections", lambda *_, **__: {"state": "not_blocked"})
    registry = SimpleNamespace(scopes=[SimpleNamespace(task_role="coverage")],
        select=lambda role: SimpleNamespace(config_ref=role))
    session = SimpleNamespace(root="x", execution=SimpleNamespace(profile=SimpleNamespace(role_scopes=registry)))
    view = {"accounting": {"original_outcomes": [{"original_id": "q",
        "questions": [{"slug": "marked"}, {"slug": "good"}]}]}, "execution": {"source_bindings": []}}

    asked = coverage_gate.next_examination(session, view, [], original_ids=["q"])

    assert (asked["kind"], asked["question_slug"]) == ("coverage", "good")


def test_a_premise_that_a_calculation_keeps_is_not_repaired(held):
    held.config["computation"] = {}
    (held.root / "research.yml").write_text(json.dumps(held.config), encoding="utf-8")
    premise = {**held.claim, "calculations": []}
    derived = {**premise, "id": "derived", "premises": ["c"], "evidence": []}
    free = {**premise, "id": "free", "calculations": [{"result_id": "r"}]}

    assert execution_retractions.held_premises(held.session, [derived, premise, free], {"c", "derived", "free"}) == {
        "c", "derived"}
    allowed = {"continuation_limits": {"repair_cycles": 1}, "allowed_effects": ["revise"],
        "host_capability_refs": {"revise": "grant"}}
    session = SimpleNamespace(root=held.root, policy=SimpleNamespace(to_dict=lambda: allowed),
        execution=SimpleNamespace(profile=SimpleNamespace(role_scopes=None)))
    flagged = execution_retractions.flagged_evidence(session, [premise])
    assert native._repair_defects(session, {"usage": {"repair_cycles": 0}}, [{"claim": premise, "reasons": []}],
        [{"source_id": "web:a"}, {"source_id": "web:b"}], flagged) == []


def test_a_look_up_changes_nothing_that_a_refresh_compares():
    from evidence_wiki import refresh_owner

    files = {"research.yml": b"a"}
    before = refresh_owner._material(files)
    files["sources/retractions.jsonl"] = b"looked up"

    assert refresh_owner._material(files) == before


def test_a_look_up_is_no_other_material_but_everything_else_is(tmp_path):
    revision = owner("_evidence_revision")
    (tmp_path / "sources").mkdir()
    (tmp_path / "sources/manifest.jsonl").write_text("{}\n", encoding="utf-8")
    before = revision.capture_workspace(tmp_path)
    assert revision.same_material(before, revision.capture_workspace(tmp_path))

    # What check_retractions.py and propose_searches.py write, with the folders they may have to make.
    for name in ("sources/retractions.jsonl", "sources/discovery/search-proposals.jsonl", ".locks/retractions.lock", "log.md"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("looked up\n", encoding="utf-8")
    looked_up = revision.capture_workspace(tmp_path)
    assert looked_up.revision_id != before.revision_id
    assert revision.same_material(before, looked_up)

    (tmp_path / "wiki").mkdir()
    assert not revision.same_material(before, revision.capture_workspace(tmp_path))
    (tmp_path / "wiki").rmdir()
    (tmp_path / "sources/discovery/candidates.jsonl").write_text("{}\n", encoding="utf-8")
    assert not revision.same_material(before, revision.capture_workspace(tmp_path))


@pytest.mark.parametrize("name", ["execution_handoff.NativeHandoffLease", "readability_handoff.ReadabilityHandoffLease"])
def test_a_look_up_while_an_input_is_handed_over_does_not_stop_it(tmp_path, monkeypatch, name):
    module = importlib.import_module("evidence_wiki." + name.split(".")[0])
    lease = object.__new__(getattr(module, name.split(".")[1]))
    nothing = SimpleNamespace(require=lambda *_: None, held=lambda *_: None)
    lease.session = SimpleNamespace(root=tmp_path, _check=lambda *_, **__: None, context=SimpleNamespace(require_grant=lambda _: None))
    lease._view, lease._config = SimpleNamespace(revalidate=lambda *_: None), None
    lease._owned = lease._admission = nothing
    lease._thread, lease._stage = threading.get_ident(), None
    monkeypatch.setattr(lease, "_time_check", lambda: None)
    monkeypatch.setattr(native, "_document", lambda session: {"state": {"current": "running"}})
    monkeypatch.setattr(module, "qualification", lambda *_: {"state": "qualified"}, raising=False)
    (tmp_path / "sources").mkdir()
    lease._capture = owner("_evidence_revision").capture_workspace(tmp_path)

    (tmp_path / "sources/retractions.jsonl").write_text("looked up\n", encoding="utf-8")
    lease.checkpoint()

    (tmp_path / "sources/manifest.jsonl").write_text("{}\n", encoding="utf-8")
    with pytest.raises(Exception) as refused:
        lease.checkpoint()
    assert "material_changed" in f"{refused.value} {vars(refused.value)}".casefold()


@pytest.mark.parametrize(("left", "reason"), [([], "insufficient_evidence"), (["web:b"], "unsupported_claim")])
def test_a_refused_draft_ends_the_run_for_the_reason_that_holds(answered, monkeypatch, left, reason):
    packets = [{"source_id": name} for name in ["web:a", *left]]
    monkeypatch.setattr(native, "_sources", lambda session: (packets, []))

    assert native._unrepaired(answered.session) == reason
