"""Controlled owner seams check lifetime and durable prefixes, not native qualification."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from evidence_wiki import execution_session as native
from evidence_wiki import readability_execution as execution
from evidence_wiki import readability_probes as probes
from evidence_wiki import research_execution
from evidence_wiki.errors import UsageError
from evidence_wiki.mutation_contracts import canonical, detached


@pytest.mark.parametrize("partial", [True, False, None])
def test_resolution_preserves_unsupported_siblings_and_requires_explicit_partial_policy(partial):
    original = {"questions": [{"slug": slug, "status": status} for slug, status in
        [("ready", "claimed"), ("empty", "claimed"), ("rejected", "claimed"), ("unknown", "claimed"), ("done", "answered")]]}
    strict = {"claims": [{"claim": {"question_slug": slug}, "accepted": accepted} for slug, accepted in
        [("ready", True), ("rejected", False), ("unknown", None), ("done", True)]]}
    before = detached(original)
    assert native._resolution_targets(original, strict, allow_partial=partial) == (
        ["ready"] if partial is True else ["ready", "empty", "rejected", "unknown"])
    assert original == before
    original["questions"][0]["status"] = "answered"
    assert native._resolution_targets(original, strict, allow_partial=True) == []


@pytest.mark.parametrize("checked", [None, "2026-10-01T11:59:59Z", "2026-10-01T12:00:20Z", "2026-10-01T12:02:00Z"])
def test_retained_application_clock_requires_actual_completed_job_and_probe_interval(checked):
    attempt = SimpleNamespace(job={"issued_utc": "2026-10-01T11:59:50Z", "deadline_utc": "2026-10-01T12:01:30Z"})
    probe = {"observed_utc": "2026-10-01T12:00:00Z", "expires_utc": "2026-10-01T12:00:20Z"}
    receipt = {"completed_utc": "2026-10-01T11:59:55Z"}
    assert execution._application_checked_at({"checked_utc": checked}, probe, attempt, receipt, "2026-10-01T12:01:00Z") is None
    assert execution._application_checked_at({"checked_utc": "2026-10-01T12:00:10Z"}, probe, attempt, receipt,
        "2026-10-01T12:01:00Z") == "2026-10-01T12:00:10Z"
    assert execution._application_checked_at({"checked_utc": "2026-10-01T12:00:10Z"}, probe, attempt,
        {"completed_utc": "2026-10-01T12:00:11Z"}, "2026-10-01T12:01:00Z") is None


@pytest.fixture
def witness(monkeypatch):
    records = []
    session = SimpleNamespace(execution=SimpleNamespace(profile=SimpleNamespace(sha256="profile"),
        qualifications=SimpleNamespace(sha256="registry")))
    now = datetime.now(timezone.utc)
    probe = {"observed_utc": now.isoformat(), "expires_utc": (now + timedelta(seconds=30)).isoformat()}
    monkeypatch.setattr(native, "retained", lambda *_: detached(records))
    owner = probes._ProbeObservation(session, "operation", "basis", {"semantic_basis_id": "domain"}, probe, records)
    token = probes._ACTIVE.set(owner)
    try:
        yield session, owner, records, probe
    finally:
        probes._ACTIVE.reset(token)


def test_owner_requires_exact_request_and_original_clock_bytes(witness):
    session, owner, _records, original = witness
    assert owner.retention(session)["probe"] == original
    copy = owner.retention(session)
    copy["probe"]["expires_utc"] = "2099-01-01T00:00:00Z"
    assert owner.retention(session)["probe"] == original
    with pytest.raises(UsageError) as wrong:
        owner.require_request(session, "other-operation")
    assert wrong.value.details["reason"] == "probe_observation_request_mismatch"


@pytest.mark.parametrize("boundary", ["wait", "idempotent_append"])
def test_even_no_result_change_wait_and_idempotent_append_invalidate_observation(witness, boundary):
    session, owner, records, _probe = witness
    if boundary == "wait":
        assert research_execution.bounded_host_call(lambda: None, (), 1) == (None, None)
    else:
        records.append({"request_id": "same", "kind": "same", "data": {}, "event_ref": "existing-event"})
        owner._records = detached(records)
        assert native.append(session, "same", "same", {}) == {"event_id": records[0].get("event_ref")}
    with pytest.raises(UsageError):
        owner.require(session)


@pytest.mark.parametrize("change", ["expired", "records", "profile", "registry"])
def test_witness_cannot_survive_expiry_or_current_owner_change(witness, monkeypatch, change):
    session, owner, records, probe = witness
    if change == "expired":
        future = datetime.fromisoformat(probe["expires_utc"])
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return future
        monkeypatch.setattr(probes, "datetime", Clock)
    elif change == "records":
        records.append({"changed": True})
    else:
        selected = session.execution.profile if change == "profile" else session.execution.qualifications
        selected.sha256 = "changed"
    with pytest.raises(UsageError):
        owner.require(session)


@pytest.fixture
def preparation(monkeypatch):
    records, calls = [], {"callback": 0, "identity": 0}
    deadline = datetime.now(timezone.utc) + timedelta(seconds=30)
    attempt = {"job": {"id": "operation", "deadline_utc": deadline.isoformat()},
        "nonce": "fixed-nonce", "input": {"raw": "exact input"}}
    attempt_record = {"attempt": attempt, "purpose": "readability", "reservation": {"seconds": "30"},
        "readability_parent": {"order_seed": "fixed-seed", "binding": {"context_id": "fixed-context"}}}
    session = SimpleNamespace(binding={}, execution=SimpleNamespace(profile=SimpleNamespace(total_steps=10),
        attempt=lambda document: SimpleNamespace(document=lambda: detached(document), attempt_id=document["job"]["id"])))
    view = {"basis_id": "basis", "execution": {"steps_used": 0}}
    @contextmanager
    def gate(*_a, **_k):
        yield
    class Witness:
        def require_request(self, current, request):
            assert current is session and request == "operation"
        def consume(self, current):
            assert current is session
            return {"probe": {"original_time": "unchanged"}, "domain_ref": "domain"}
    @contextmanager
    def prepared(current, request):
        calls["callback"] += 1
        yield Witness()
    @contextmanager
    def held(current):
        yield SimpleNamespace(native_current=lambda: detached(view), _native_observation=object())
    def build(*_a):
        calls["identity"] += 1
        return detached(attempt_record)
    monkeypatch.setattr(native, "retained", lambda *_: detached(records))
    monkeypatch.setattr(native, "gate", gate)
    monkeypatch.setattr(native, "_begin", lambda *_: None)
    monkeypatch.setattr(native, "deadline", lambda *_: deadline)
    monkeypatch.setattr(probes, "prepared", prepared)
    monkeypatch.setattr(execution, "_held_current", held)
    monkeypatch.setattr(execution, "_next_from_owned", lambda *_: {"operation": "evaluate", "purpose": "readability"})
    monkeypatch.setattr(execution, "_prepare_reservation", build)
    monkeypatch.setattr(execution, "_admit_input_dispatch", lambda *_: None)
    monkeypatch.setattr(execution, "_commit_current", lambda *_: None)
    # Prefix mechanics use a tiny owner seam; full typed/HMAC persistence has
    # separate tests with real ExecutionAttempt and ResearchExecution codecs.
    monkeypatch.setattr(execution, "stored_preparation", lambda value, _owner: detached(value))
    monkeypatch.setattr(execution, "restored_preparation", lambda value, _owner: detached(value))
    journal = object.__new__(research_execution.ResearchExecution)
    journal._observer_key = b"o" * 32
    session.execution.seal_record = lambda current, kind, identity, data, **_k: journal.seal_record(
        current, kind, identity, data, records=records)
    return session, records, calls, attempt_record


@pytest.mark.parametrize("fault", [1, 2, 3])
@pytest.mark.parametrize("written", [False, True])
def test_interruption_after_each_append_never_regenerates_identity_or_reinvokes(preparation, monkeypatch, fault, written):
    session, records, calls, exact = preparation
    count = 0
    def append(_session, kind, request_id, data):
        nonlocal count
        count += 1
        if count == fault and not written:
            raise RuntimeError("Controlled before-write interruption")
        records.append(session.execution.seal_record(session, kind, request_id, data))
        if count == fault:
            raise RuntimeError("Controlled after-write interruption")
    monkeypatch.setattr(native, "append", append)
    with pytest.raises(RuntimeError):
        execution.prepare_step(session, "operation", "basis")
    if not records:
        assert calls == {"callback": 1, "identity": 1}
        return
    intent = records[0]["data"]
    assert canonical(intent["readability_preparation"]["attempt_record"]) == canonical(exact)
    before = dict(calls)
    if records[-1]["kind"] == "execution_attempt":
        attempt, action = execution.prepare_step(session, "operation", "basis")
        assert attempt.document() == exact["attempt"] and action["operation"] == "reconcile"
    else:
        with pytest.raises(UsageError) as refused:
            execution.prepare_step(session, "operation", "basis")
        assert refused.value.details["reason"] == "commit_prefix_requires_reconciliation"
    assert calls == before


def test_probe_only_and_unsupported_old_intent_refuse_before_callback_or_randomness(preparation):
    session, records, calls, _exact = preparation
    records.append({"kind": "execution_readability_probe", "request_id": native.child_id("operation", "readability_probe"), "data": {}})
    with pytest.raises(UsageError):
        execution.prepare_step(session, "operation", "basis")
    assert calls == {"callback": 0, "identity": 0}


@pytest.mark.parametrize("selection", ["terminal", "complete", "repair"])
def test_fresh_selection_loss_returns_finite_refusal_without_reservation(preparation, monkeypatch, selection):
    session, records, calls, _exact = preparation
    terminal = {"operation": "terminal", "reason": "budget_exhausted", "decision": {"outcome": "stop_budget"}}
    action = terminal if selection == "terminal" else None if selection == "complete" else {"operation": "repair"}
    monkeypatch.setattr(execution, "_next_from_owned", lambda *_: detached(action))
    monkeypatch.setattr(native, "_terminal_action", lambda *_: terminal)
    attempt, result = execution.prepare_step(session, "operation", "basis")
    assert attempt is None and result == terminal
    assert records == [] and calls == {"callback": 1, "identity": 0}


@pytest.mark.parametrize("loss", ["budget", "unknown_usage", "qualification", "unsupported"])
def test_current_selection_refusal_preserves_native_hard_policy_classification(monkeypatch, loss):
    from evidence_wiki.run_policy import RunPolicy
    from tests.test_run_policy import observation, policy_document

    policy = RunPolicy(policy_document())
    observed_policy = observation(policy)
    if loss == "budget":
        observed_policy["spent"]["seconds"] = policy.to_dict()["budgets"]["seconds"]
    elif loss == "unknown_usage":
        observed_policy["spent"]["model_calls"] = None
    fresh = {"qualification": {"state": "unknown" if loss == "qualification" else "qualified"}}
    session = SimpleNamespace(policy=policy, execution=SimpleNamespace(profile=SimpleNamespace(readability=object())))
    held = SimpleNamespace(require=lambda *_: None,
        document=lambda: {"global_blockers": ["current_state_unavailable"], "verdict": "abstain"},
        native_current=lambda: fresh)
    monkeypatch.setattr(native, "policy_observation", lambda *_: observed_policy)
    monkeypatch.setattr(native, "retained", lambda *_: [])
    monkeypatch.setattr(native, "execution_budget_overrun", lambda *_: False)
    monkeypatch.setattr(native, "_terminal_action", lambda _s, actual, outcome, reason: {
        "operation": "terminal", "outcome": outcome, "reason": reason, "same_current": actual is fresh})
    result = execution._next_from_owned(session, {}, [], held)
    expected = {"budget": ("stop_budget", "budget_exhausted"), "unknown_usage": ("stop_budget", "usage_unknown"),
        "qualification": ("blocked_external", "qualification_unknown"), "unsupported": ("abstained", "unsupported_claim")}
    assert (result["outcome"], result["reason"]) == expected[loss] and result["same_current"]


def test_extant_attempt_public_route_polls_without_any_probe_or_reservation(preparation, monkeypatch):
    session, records, calls, exact = preparation
    records.append({"kind": "execution_attempt", "data": exact})
    session.context = SimpleNamespace(require_grant=lambda *_: None)
    session.execution.profile.readability = object()
    session.execution.profile.calibration = None
    seen = []
    monkeypatch.setattr(native, "_complete_advance", lambda _s, _r, _b, action, attempt: seen.append(action["operation"]))
    native.advance(session, request_id="operation", expected_basis_id="basis")
    assert seen == ["reconcile"] and calls == {"callback": 0, "identity": 0}


def test_probe_application_without_marker_recovers_exact_history_without_current_approval(monkeypatch):
    from evidence_wiki.mutation_contracts import digest
    from evidence_wiki.readability_contracts import OUTPUT
    from tests.test_readability_context import context
    _brief, packet, binding = context()
    output = {"schema_version": OUTPUT, "context_id": packet["context_id"], "input_sha256": digest(packet),
        "state": "issues", "issues": []}
    parent = {"binding": binding, "plan_sha256": "plan"}
    attempt = SimpleNamespace(attempt_id="old", config_ref="readability", input_document={"packet": packet},
        worker_document=lambda: {"exact": "retained worker bytes"})
    result = {"state": "issues", "issues": [], "output_sha256": digest(output),
        "substance_sha256": binding["substance_sha256"], "packet_sha256": binding["packet_sha256"]}
    records = [{"kind": "execution_input_handoff", "data": {"attempt_id": "old",
        "boundary": "native_readability_stdin_complete", "worker_sha256": digest(attempt.worker_document()).removeprefix("sha256:")}},
        {"kind": "execution_application", "data": {"attempt_id": "old", "operation": "readability", "original_id": "original", "result": result}}]
    session = SimpleNamespace(execution=SimpleNamespace(profile=SimpleNamespace(readability=SimpleNamespace(sha256="plan", max_output_bytes=65536))))
    monkeypatch.setattr(native, "retained", lambda *_: detached(records))
    writes = []
    monkeypatch.setattr(native, "append", lambda _s, kind, _id, data: writes.append((kind, data)))
    monkeypatch.setattr(probes, "prepared", lambda *_: pytest.fail("Historical marker recovery called a provider"))
    observed = {"state": "succeeded", "final_accounting": True, "observed_usage": {"model_calls": 1},
        "reason": "completed", "output": output}
    assert execution._recover_applied_marker(session, {"purpose": "readability", "readability_parent": parent,
        "original_id": "original"}, attempt, observed)
    assert writes == [("execution_applied", {"attempt_id": "old", "operation": "readability", "original_id": "original", "profile_ref": "readability"})]
    records[1]["data"]["result"]["output_sha256"] = "substituted"
    with pytest.raises(UsageError):
        execution._recover_applied_marker(session, {"purpose": "readability", "readability_parent": parent,
            "original_id": "original"}, attempt, observed)
    assert len(writes) == 1


@pytest.mark.parametrize("crossing", ["probe_expiry", "journal_change"])
def test_closed_preparation_is_not_approval_during_fresh_commit(witness, monkeypatch, crossing):
    session, owner, records, probe = witness
    session._check = lambda *_a, **_k: None
    future = datetime.fromisoformat(probe["expires_utc"])
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return future
    def fresh_current(_session):
        if crossing == "probe_expiry":
            monkeypatch.setattr(probes, "datetime", Clock)
        else:
            records.append({"current": "changed"})
        return {}
    monkeypatch.setattr(native, "current", fresh_current)
    monkeypatch.setattr(native, "append", lambda *_a, **_k: pytest.fail("Commit wrote after current invalidation"))
    with pytest.raises(UsageError):
        execution._commit_current(session, owner, SimpleNamespace(finish=lambda: None), {})


def test_closed_preparation_source_change_is_refused_before_commit(witness, monkeypatch):
    session, owner, _records, _probe = witness
    session._check = lambda *_a, **_k: None
    monkeypatch.setattr(native, "current", lambda *_: {})
    monkeypatch.setattr(native, "append", lambda *_a, **_k: pytest.fail("Commit wrote after source change"))
    def changed():
        raise UsageError("CURRENT_SOURCE_CHANGED", "Controlled owner found changed bytes.")
    with pytest.raises(UsageError) as refused:
        execution._commit_current(session, owner, SimpleNamespace(finish=changed), {})
    assert refused.value.error_code == "CURRENT_SOURCE_CHANGED"


def test_new_application_job_expiry_during_full_closing_refuses_before_writes(preparation, monkeypatch):
    session, records, _calls, _exact = preparation
    end = datetime.now(timezone.utc) + timedelta(seconds=5)
    attempt = SimpleNamespace(attempt_id="attempt", config_ref="readability", job={"deadline_utc": end.isoformat()},
        input_document={"packet": {}}, worker_document=lambda: {"exact": "worker"})
    from evidence_wiki.mutation_contracts import digest
    records.append({"kind": "execution_input_handoff", "data": {"attempt_id": "attempt",
        "worker_sha256": digest(attempt.worker_document()).removeprefix("sha256:")}})
    row = {"purpose": "readability", "readability_parent": {"basis_id": "basis", "binding": {}, "order_seed": "00"},
        "original_id": "original"}
    session._check = lambda *_a, **_k: None
    session.execution.profile.readability = SimpleNamespace(config_ref="readability", max_input_bytes=524288, max_output_bytes=65536)
    monkeypatch.setattr(execution, "owned", lambda *_: (row, attempt, {"output": {}}))
    monkeypatch.setattr(execution, "_recover_applied_marker", lambda *_: False)
    monkeypatch.setattr(execution, "_model_observed", lambda *_: None)
    monkeypatch.setattr(execution, "_eligible", lambda *_: None)
    monkeypatch.setattr(execution, "qualification", lambda *_: {"state": "qualified"})
    monkeypatch.setattr(execution, "reduce", lambda *_a, **_k: {})
    monkeypatch.setattr(execution, "project", lambda *_: {})
    monkeypatch.setattr(native, "_document", lambda *_: {"state": {"current": "answering"}})
    monkeypatch.setattr(native, "owner", lambda *_: SimpleNamespace(TERMINAL_STATES={"complete"}))
    monkeypatch.setattr(native, "deadline", lambda *_: end + timedelta(seconds=60))
    @contextmanager
    def prepared(current, request):
        def require_request(owned_session, owned_request):
            assert owned_session is current and owned_request == request
        yield SimpleNamespace(require_request=require_request,
            consume=lambda *_: pytest.fail("Expired application consumed an observation"))
    monkeypatch.setattr(probes, "prepared", prepared)
    @contextmanager
    def held(_session):
        yield SimpleNamespace(_basis_id="basis", _native_observation=object(), _native_view={},
            bind_readability_eligibility=lambda: None, document=lambda: {})
    monkeypatch.setattr(execution, "_held_current", held)
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return end
    monkeypatch.setattr(execution, "_commit_current", lambda *_: monkeypatch.setattr(execution, "datetime", Clock))
    monkeypatch.setattr(native, "append", lambda *_a, **_k: pytest.fail("Expired new application wrote a journal row"))
    with pytest.raises(UsageError) as expired:
        execution.apply(session, "attempt")
    assert expired.value.details["reason"] == "application_deadline_expired"


def expired():
    return UsageError("READABILITY_REFUSED", "Readability operation refused.", details={"reason": "qualification_probe_expired"}, recoverable=False)


def renew_late(monkeypatch, session, records, calls, probe):
    """The first final check finds its probe too old; ``outcomes`` decides the later ones.

    ``order`` lists what happens from the second host call on. Checks and writes must hold the gate.
    """
    outcomes, checked, order, late, held = [expired()], [], [], [], []
    @contextmanager
    def gate(*_a, **_k):
        held.append(True)
        try:
            yield
        finally:
            held.pop()
    def commit(_session, witness, inputs, view):
        assert held
        checked.append((witness, view, inputs))
        order.append("check")
        if len(checked) == 2 and late:
            monkeypatch.setattr(execution, "datetime", late[0])
        if outcomes:
            raise outcomes.pop(0)
    @contextmanager
    def renewed(current, spent):
        assert current is session and not held
        calls["callback"] += 1
        order[:] = ["host"]
        yield SimpleNamespace(spent=spent, consume=lambda _session: {"probe": probe, "domain_ref": "domain"})
    def append(_session, kind, identity, data):
        assert held
        order.append(kind)
        records.append({"kind": kind, "request_id": identity, "data": data})
    session.context = SimpleNamespace(require_grant=order.append)
    monkeypatch.setattr(native, "require_machine_compatible", lambda *_: order.append("machine"))
    monkeypatch.setattr(native, "gate", gate)
    monkeypatch.setattr(native, "append", append)
    monkeypatch.setattr(execution, "_commit_current", commit)
    monkeypatch.setattr(probes, "renewed", renewed)
    return outcomes, checked, order, late


def clock_at(moment):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return moment
    return Clock


@pytest.fixture
def renewal(preparation, monkeypatch):
    session, records, calls, exact = preparation
    return session, records, calls, exact, *renew_late(monkeypatch, session, records, calls, {"original_time": "renewed"})


def test_an_expired_probe_is_renewed_once_and_keeps_the_prepared_step(renewal):
    session, records, calls, exact, _outcomes, checked, order, _late = renewal
    attempt, action = execution.prepare_step(session, "operation", "basis")
    assert attempt.document() == exact["attempt"] and action["operation"] == "evaluate"
    assert calls == {"callback": 2, "identity": 1}
    assert order == ["host", "research_session.host_job.evaluate", "machine", "check",
        "execution_advance", "execution_readability_probe", "execution_attempt"]
    assert records[1]["data"]["probe"] == {"original_time": "renewed"}
    assert records[0]["data"]["readability_preparation"]["probe_record"] == records[1]["data"]
    (first, view, inputs), (second, same, again) = checked
    assert second.spent is first and same == view and again is inputs is not None


def test_a_job_that_ends_during_the_second_check_is_not_stored(renewal):
    session, records, _calls, exact, _outcomes, checked, _order, late = renewal
    late.append(clock_at(datetime.fromisoformat(exact["attempt"]["job"]["deadline_utc"])))
    with pytest.raises(UsageError) as refused:
        execution.prepare_step(session, "operation", "basis")
    assert refused.value.details["reason"] == "application_deadline_expired" and records == [] and len(checked) == 2


def test_a_second_expired_probe_refuses_and_stores_nothing(renewal):
    session, records, calls, _exact, outcomes, *_rest = renewal
    outcomes.append(expired())
    with pytest.raises(UsageError) as refused:
        execution.prepare_step(session, "operation", "basis")
    assert refused.value.details["reason"] == "qualification_probe_expired"
    assert records == [] and calls == {"callback": 2, "identity": 1}


@pytest.mark.parametrize("error", [
    UsageError("READABILITY_REFUSED", "Readability operation refused.", details={"reason": "current_qualification_or_basis_changed"}),
    UsageError("CURRENT_SOURCE_CHANGED", "Controlled owner found changed bytes.", details={"reason": "qualification_probe_expired"}),
    ValueError("qualification_probe_expired")])
def test_no_other_refusal_is_answered_with_a_new_probe(renewal, error):
    session, records, calls, _exact, outcomes, *_rest = renewal
    outcomes[:] = [error]
    with pytest.raises(type(error)) as refused:
        execution.prepare_step(session, "operation", "basis")
    assert refused.value is error
    assert records == [] and calls == {"callback": 1, "identity": 1}


@pytest.fixture
def application(preparation, monkeypatch):
    """A completed review whose first final check finds its probe too old."""
    from evidence_wiki.mutation_contracts import digest
    session, records, calls, _exact = preparation
    now = datetime.now(timezone.utc)
    attempt = SimpleNamespace(attempt_id="attempt", config_ref="readability", input_document={"packet": {}},
        job={"issued_utc": (now - timedelta(seconds=60)).isoformat(), "deadline_utc": (now + timedelta(seconds=60)).isoformat()},
        worker_document=lambda: {"exact": "worker"})
    records.append({"kind": "execution_input_handoff", "data": {"attempt_id": "attempt",
        "worker_sha256": digest(attempt.worker_document()).removeprefix("sha256:")}})
    row = {"purpose": "readability", "readability_parent": {"basis_id": "basis", "binding": {}, "order_seed": "00"},
        "original_id": "original"}
    receipt = {"output": {}, "completed_utc": (now - timedelta(seconds=30)).isoformat()}
    session._check = lambda *_a, **_k: None
    session.policy = None
    session.execution.profile.readability = SimpleNamespace(config_ref="readability", max_input_bytes=524288, max_output_bytes=65536)
    asked, state = [], {"qualification": "qualified"}
    def observation(_policy, _profile, checked_utc, *, domain, probe):
        asked.append((checked_utc, domain, probe))
        return {"state": state["qualification"]}
    session.execution.qualifications = SimpleNamespace(readability_observation=observation)
    reduced = []
    monkeypatch.setattr(execution, "owned", lambda *_: (row, attempt, receipt))
    monkeypatch.setattr(execution, "_recover_applied_marker", lambda *_: False)
    monkeypatch.setattr(execution, "_model_observed", lambda *_: None)
    monkeypatch.setattr(execution, "_eligible", lambda *_: None)
    monkeypatch.setattr(execution, "qualification", lambda *_: {"state": "qualified"})
    monkeypatch.setattr(execution, "reduce", lambda *_a, **_k: reduced.append(True) or {"state": "issues", "issues": []})
    monkeypatch.setattr(execution, "project", lambda *_: {})
    monkeypatch.setattr(execution, "observe_domain", lambda *_: {"semantic_basis_id": "domain"})
    monkeypatch.setattr(native, "_document", lambda *_: {"state": {"current": "answering"}})
    monkeypatch.setattr(native, "owner", lambda *_: SimpleNamespace(TERMINAL_STATES={"complete"}))
    @contextmanager
    def prepared(current, request):
        calls["callback"] += 1
        yield SimpleNamespace(require_request=lambda *_: None, consume=lambda *_: pytest.fail("An expired probe was used"))
    monkeypatch.setattr(probes, "prepared", prepared)
    @contextmanager
    def held(_session):
        yield SimpleNamespace(_basis_id="basis", _native_observation="inputs", _native_view={"basis_id": "basis"},
            bind_readability_eligibility=lambda: None, document=lambda: {})
    monkeypatch.setattr(execution, "_held_current", held)
    probe = {"observed_utc": (now - timedelta(seconds=5)).isoformat(), "expires_utc": (now + timedelta(seconds=25)).isoformat()}
    outcomes, checked, order, late = renew_late(monkeypatch, session, records, calls, probe)
    monkeypatch.setattr(execution, "readability_credential", lambda *_: order.append("credential"))
    return SimpleNamespace(session=session, records=records, calls=calls, outcomes=outcomes, checked=checked, order=order,
        late=late, probe=probe, asked=asked, reduced=reduced, state=state, attempt=attempt)


def test_an_application_whose_probe_expired_is_checked_again_under_a_renewed_one(application):
    case = application
    execution.apply(case.session, "attempt")
    assert case.order == ["host", "check", "credential", "execution_readability_probe", "execution_application", "execution_applied"]
    assert case.calls["callback"] == 2 and case.reduced == [True]
    (first, view, inputs), (second, same, again) = case.checked
    assert second.spent is first and same == view == {"basis_id": "basis"} and again == inputs == "inputs"
    stored = {row["kind"]: row["data"] for row in case.records}
    assert stored["execution_readability_probe"]["probe"] == case.probe
    assert case.asked == [(stored["execution_application"]["checked_utc"], {"semantic_basis_id": "domain"}, case.probe)]


@pytest.mark.parametrize("second,reason", [("expired", "qualification_probe_expired"),
    ("changed", "current_qualification_or_basis_changed"), ("outside_probe", "current_qualification_or_basis_changed"),
    ("unqualified", "current_qualification_or_basis_changed"), ("job_over", "application_deadline_expired"),
    ("other_result", "application_replay_changed")])
def test_a_renewed_application_that_fails_its_check_stores_nothing(application, second, reason):
    case = application
    if second == "expired":
        case.outcomes.append(expired())
    elif second == "changed":
        case.outcomes.append(UsageError("READABILITY_REFUSED", "Readability operation refused.", details={"reason": reason}))
    elif second == "outside_probe":
        case.probe["expires_utc"] = case.probe["observed_utc"]
    elif second == "unqualified":
        case.state["qualification"] = "unknown"
    elif second == "job_over":
        case.late.append(clock_at(datetime.fromisoformat(case.attempt.job["deadline_utc"])))
    else:
        case.records.append({"kind": "execution_application", "data": {"attempt_id": "attempt", "result": "another"}})
    before = list(case.records)
    with pytest.raises(UsageError) as refused:
        execution.apply(case.session, "attempt")
    assert refused.value.details["reason"] == reason
    assert case.records == before and case.calls["callback"] == 2


@pytest.fixture
def host(monkeypatch):
    """A spent witness of a session whose host answers, and every request the host received."""
    from evidence_wiki import run_policy
    records, requests = [], []
    state = {"deadline": datetime.now(timezone.utc) + timedelta(seconds=600), "during": lambda: None, "gated": False,
        "denied": None, "policy_failure": None, "overrun": False}
    def required(name):
        assert state["gated"]
        if state["denied"] == name:
            raise UsageError("DENIED", "Controlled refusal.", details={"reason": name})
    configuration = dict.fromkeys(("execution_profile_sha256", "config_ref", "controller_ref", "model_ref", "prompt_version",
        "model_revision", "model_settings_sha256", "rubric_sha256", "suite_sha256", "split_ref", "reference_assessment_ref",
        "domain_descriptor_sha256"), "selected") | {"active": True, "execution_kind": "model"}
    def answer(request):
        assert not state["gated"], "the host was called while the workspace was locked"
        requests.append(request)
        state["during"]()
        return {"request": request, "configuration": configuration}
    plan = SimpleNamespace(probe_lifetime_seconds=30, probe_seconds=5, config_ref="readability",
        selected_profile=lambda *_: required("profile"))
    session = SimpleNamespace(policy=SimpleNamespace(to_dict=dict), context=SimpleNamespace(require_grant=required),
        _check=lambda operation, **_k: required(operation),
        execution=SimpleNamespace(profile=SimpleNamespace(sha256="profile", readability=plan),
            qualifications=SimpleNamespace(sha256="registry"), executor=SimpleNamespace(qualification_configuration=answer)))
    @contextmanager
    def gate(_session):
        state["gated"] = True
        try:
            yield
        finally:
            state["gated"] = False
    monkeypatch.setattr(native, "gate", gate)
    monkeypatch.setattr(native, "retained", lambda *_: detached(records))
    monkeypatch.setattr(native, "deadline", lambda *_: state["deadline"])
    monkeypatch.setattr(native, "require_machine_compatible", lambda *_: required("machine"))
    monkeypatch.setattr(native, "current", lambda *_: {})
    monkeypatch.setattr(native, "policy_observation", lambda *_: {})
    monkeypatch.setattr(native, "execution_budget_overrun", lambda *_: state["overrun"])
    monkeypatch.setattr(run_policy, "_owner_observation", lambda *_: {})
    monkeypatch.setattr(run_policy, "_hard_policy_failure", lambda *_: state["policy_failure"])
    monkeypatch.setattr(native, "_document", lambda *_: {"state": {"current": state.get("run", "answering")}})
    monkeypatch.setattr(native, "owner", lambda *_: SimpleNamespace(TERMINAL_STATES={"complete"}))
    monkeypatch.setattr("evidence_wiki.service_authentication.readability_credential", lambda *_: required("credential"))
    past = datetime.now(timezone.utc) - timedelta(seconds=40)
    spent = probes._ProbeObservation(session, "operation", "basis", {"semantic_basis_id": "domain"},
        {"observed_utc": past.isoformat(), "expires_utc": (past + timedelta(seconds=30)).isoformat()}, records)
    spent._consumed = True
    return session, spent, records, requests, state


def reason_of(refused):
    return refused.value.details["reason"]


def test_a_renewed_probe_is_a_fresh_host_observation_of_the_same_domain(host):
    session, spent, _records, requests, _state = host
    with probes.renewed(session, spent) as fresh:
        fresh.require_request(session, "operation")
        probe = fresh.retention(session)["probe"]
        assert probe["reasons"] == [] and probe["configuration"]["active"] is True
        assert probe["semantic_basis_id"] == "domain" and fresh._basis == "basis"
        life = datetime.fromisoformat(probe["expires_utc"]) - datetime.fromisoformat(probe["observed_utc"])
        assert life == timedelta(seconds=30)
        with pytest.raises(UsageError) as nested, probes.renewed(session, spent):
            pytest.fail("a probe was renewed inside another one")
        assert reason_of(nested) == "probe_observation_nested"
    assert [row["request_id"] for row in requests] == ["operation"]
    with pytest.raises(UsageError):
        fresh.require(session)


def test_a_renewed_probe_cannot_be_renewed_again(host):
    session, spent, _records, requests, _state = host
    with probes.renewed(session, spent) as fresh:
        pass
    with pytest.raises(UsageError) as refused, probes.renewed(session, fresh):
        pytest.fail("a probe was renewed twice")
    assert reason_of(refused) == "qualification_probe_expired" and len(requests) == 1


@pytest.mark.parametrize("change,reason", [("live_witness", "probe_observation_not_owned"), ("other_session", "probe_observation_not_owned"),
    ("journal", "probe_observation_not_owned"), ("run_ended", "run_terminal"), ("session_over", "qualification_probe_expired"),
    ("clock_back", "qualification_probe_expired"), ("policy", "preterminal_policy_not_eligible"),
    ("budget", "preterminal_policy_not_eligible")])
def test_nothing_is_asked_when_a_renewal_cannot_help(host, change, reason):
    session, spent, records, requests, state = host
    if change == "live_witness":
        spent._consumed = False
    elif change == "other_session":
        spent._session = object()
    elif change == "journal":
        records.append({"kind": "another process"})
    elif change == "run_ended":
        state["run"] = "complete"
    elif change == "clock_back":
        ahead = datetime.now(timezone.utc) + timedelta(seconds=20)
        spent._probe_bytes = canonical({"observed_utc": ahead.isoformat(), "expires_utc": (ahead + timedelta(seconds=30)).isoformat()})
    elif change == "policy":
        state["policy_failure"] = ("stop_budget", "budget_exhausted")
    elif change == "budget":
        state["overrun"] = True
    else:
        state["deadline"] = datetime.now(timezone.utc)
    with pytest.raises(UsageError) as refused, probes.renewed(session, spent):
        pytest.fail("a changed session received a new probe")
    assert reason_of(refused) == reason and requests == []


def test_a_clock_that_catches_up_during_the_checks_still_gives_no_new_probe(host, monkeypatch):
    session, spent, _records, requests, _state = host
    now = datetime.now(timezone.utc)
    ahead = now + timedelta(seconds=1)
    spent._probe_bytes = canonical({"observed_utc": ahead.isoformat(), "expires_utc": (ahead + timedelta(seconds=30)).isoformat()})
    monkeypatch.setattr(probes, "datetime", clock_at(now))
    monkeypatch.setattr(native, "current", lambda *_: monkeypatch.setattr(probes, "datetime", clock_at(now + timedelta(seconds=3))) or {})
    with pytest.raises(UsageError) as refused, probes.renewed(session, spent):
        pytest.fail("a probe from the future was renewed")
    assert reason_of(refused) == "qualification_probe_expired" and requests == []


@pytest.mark.parametrize("right", ["advance", "research_session.host_job.evaluate", "machine", "profile", "credential"])
def test_the_second_host_call_needs_every_right_of_the_first(host, right):
    session, spent, _records, requests, state = host
    state["denied"] = right
    with pytest.raises(UsageError) as refused, probes.renewed(session, spent):
        pytest.fail("the host was asked without " + right)
    assert reason_of(refused) == right and requests == []


@pytest.mark.parametrize("change", ["journal", "profile", "registry"])
def test_a_change_during_the_second_host_call_is_refused(host, change):
    session, spent, records, _requests, state = host
    def during():
        if change == "journal":
            records.append({"kind": "written by the host"})
        else:
            selected = session.execution.profile if change == "profile" else session.execution.qualifications
            selected.sha256 = "changed"
    state["during"] = during
    with probes.renewed(session, spent) as fresh, pytest.raises(UsageError) as refused:
        fresh.require_request(session, "operation")
    assert reason_of(refused) == "probe_observation_not_owned"
