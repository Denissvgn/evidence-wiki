"""Real host execution, authenticated receipts and bounded interruption."""

from __future__ import annotations

import copy
import json
import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import FrozenInstanceError, dataclass, field, replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

import pytest

from evidence_wiki import agent_execution
from evidence_wiki._process_groups import ProcessGroupOwnership, ProcessGroupOwnershipError
from evidence_wiki.agent_execution import (
    BoundedSubprocessExecutor,
    ExecutionAttempt,
    ExecutionError,
    ExecutionProfile,
    ExecutionRole,
    validate_observation,
)
from evidence_wiki.workflow_contracts import validate_result
from tests.test_workflow_contracts import job


def profile(**changes):
    fields = {
        "profile_ref": "local-host", "total_steps": 5, "currency": "EUR", "pricing_ref": "local-process/v1",
        "roles": (ExecutionRole("researcher", "host_worker", "registered-controller", "local-process", "prompt/v1"),),
        "model_calls": 0, "tool_calls": 5, "tokens": 0, "cost_limit": "0", "cleanup_timeout_seconds": 0.2,
    }
    return ExecutionProfile(**(fields | changes))


def attempt(selected=None, *, attempt_id="attempt-1", nonce="nonce-1", timeout=5, **changes):
    selected = selected or profile()
    now = datetime.now(timezone.utc)
    basis = job()
    basis.update(issued_utc=(now - timedelta(seconds=1)).isoformat(),
                 deadline_utc=(now + timedelta(seconds=10)).isoformat(), timeout_seconds=timeout)
    basis.update(changes.pop("job_changes", {}))
    return ExecutionAttempt.create(attempt_id=attempt_id, nonce=nonce, run_id="run-1", binding_id="binding-1",
                                   profile=selected, config_ref="researcher", job=basis,
                                   input_document={"packet": "bounded-evidence"}, **changes)


def executor(tmp_path, script, selected=None, **changes):
    if os.name != "posix":
        pytest.skip("The reference executor requires POSIX process groups.")
    return BoundedSubprocessExecutor(selected or profile(),
                                    commands={"researcher": (sys.executable, "-c", script)}, cwd=tmp_path, **changes)


def test_reference_executor_refuses_unsupported_platform_before_directory_access(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from evidence_wiki import agent_execution
    selected = profile()
    path = tmp_path / "absent"
    monkeypatch.setattr(agent_execution, "os", SimpleNamespace(name="nt"))
    with pytest.raises(ExecutionError, match="execution_process_boundary_unsupported"):
        BoundedSubprocessExecutor(selected, commands={}, cwd=path)
    assert not path.exists()


def test_live_executor_retains_exact_first_receipt_without_regeneration(tmp_path):
    host = executor(tmp_path, "import time; time.sleep(0.05); print('{}')")
    selected = attempt(host.profile)
    first = host.invoke(selected)
    expected = copy.deepcopy(first)
    first["reason"] = "caller-mutated"
    assert host._attempts[selected.attempt_id].finished.wait(2)
    host.poll(selected)
    retained = host._dispatch_observation(selected)
    assert retained == expected and retained["sequence"] == 1
    assert host.authenticate(retained, selected) == expected
    retained["reason"] = "caller-mutated-again"
    assert host._dispatch_observation(selected) == expected
    with pytest.raises(ExecutionError, match="conflict"):
        host._dispatch_observation(attempt(host.profile, nonce="different"))


def test_retention_exhaustion_or_new_host_never_infers_dispatch(tmp_path):
    host = executor(tmp_path, "print('{}')")
    selected = attempt(host.profile)
    host._dispatch_retained_bytes = 8 * 1024 * 1024 - 1
    assert host.invoke(selected)["sequence"] == 1
    assert host._attempts[selected.attempt_id].finished.wait(2)
    assert host.poll(selected)["sequence"] == 2
    assert host._dispatch_observation(selected) is None
    restarted = executor(tmp_path, "print('{}')")
    assert restarted._dispatch_observation(selected) is None


def final(host, value, timeout=4):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        observed = host.poll(value)
        if observed["state"] != "running":
            return observed
        time.sleep(0.01)
    pytest.fail("The actual bounded process did not settle.")


class LocalMeter:
    def finalize(self, value, summary):
        return {"seconds": summary["seconds"], "model_calls": 0, "tool_calls": 1, "tokens": 0, "cost": "0"}


def test_process_dispatch_input_correlation_and_host_measured_receipt(tmp_path):
    script = "import json,sys; v=json.load(sys.stdin); print(json.dumps({'packet':v['input']['packet']}))"
    host, value = executor(tmp_path, script, meter=LocalMeter()), attempt()
    first = host.invoke(value)
    assert first["state"] in {"running", "succeeded"}
    observed = final(host, value)
    assert observed["state"] == "succeeded" and observed["output"] == {"packet": "bounded-evidence"}
    assert observed["final_accounting"] and observed["observed_usage"]["cost"] == "0"
    assert host.authenticate(observed, value) == observed
    assert observed["completed_utc"] and observed["output_sha256"]
    assert observed["observed_usage"]["seconds"] >= 0
    assert not observed["cancellation_confirmed"]


def test_default_worker_cost_and_token_claims_cannot_become_measured_usage(tmp_path):
    host = executor(tmp_path, "print('{\"cost\":\"0\",\"tokens\":0,\"model_calls\":0}')")
    value = attempt()
    host.invoke(value)
    observed = final(host, value)
    assert observed["output"]["cost"] == "0"
    assert observed["observed_usage"]["cost"] is None and observed["observed_usage"]["tokens"] is None
    assert observed["observed_usage"]["model_calls"] is None and not observed["final_accounting"]


def test_deadline_enforced_without_polling_or_cooperative_worker(tmp_path):
    marker = tmp_path / "after-timeout"
    script = f"import time,pathlib; time.sleep(2); pathlib.Path({str(marker)!r}).write_text('unexpected'); print('{{}}')"
    host, value = executor(tmp_path, script), attempt(timeout=1)
    host.invoke(value)
    time.sleep(1.25)
    observed = host.poll(value)
    assert observed["state"] == "expired" and observed["reason"] == "deadline_expired"
    assert not marker.exists() and not observed["cancellation_confirmed"]
    assert host.authenticate(observed, value) == observed


def test_real_cancellation_confirms_exit_and_preserves_unknown_accounting(tmp_path):
    host, value = executor(tmp_path, "import time; time.sleep(20)"), attempt()
    host.invoke(value)
    observed = host.cancel(value)
    assert observed["state"] == "cancelled" and observed["cancellation_confirmed"]
    assert observed["completed_utc"] and not observed["final_accounting"]
    assert host.cancel(value)["state"] == "cancelled"


def test_completion_racing_cancel_retains_observed_completion(tmp_path):
    host, value = executor(tmp_path, "print('{}')"), attempt()
    host.invoke(value)
    final(host, value)
    observed = host.cancel(value)
    assert observed["state"] == "succeeded" and not observed["cancellation_confirmed"]


def test_background_descendant_is_stopped_after_leader_exit(tmp_path):
    marker = tmp_path / "descendant-write"
    child = f"import time,pathlib; time.sleep(0.5); pathlib.Path({str(marker)!r}).write_text('unexpected')"
    script = f"import subprocess; subprocess.Popen([{sys.executable!r},'-c',{child!r}]); print('{{}}')"
    host, value = executor(tmp_path, script), attempt()
    host.invoke(value)
    assert final(host, value)["state"] == "succeeded"
    time.sleep(0.6)
    assert not marker.exists()


def test_duplicate_dispatch_is_idempotent_and_altered_attempt_conflicts(tmp_path):
    marker = tmp_path / "dispatches"
    script = f"import pathlib; p=pathlib.Path({str(marker)!r}); p.write_text(p.read_text()+'x' if p.exists() else 'x'); print('{{}}')"
    host, value = executor(tmp_path, script), attempt()
    host.invoke(value)
    final(host, value)
    host.invoke(value)
    assert marker.read_text() == "x"
    with pytest.raises(ExecutionError, match="attempt_conflict"):
        host.invoke(replace(value, nonce="changed-nonce"))


def test_serial_execution_and_total_attempt_bound(tmp_path):
    selected = profile(total_steps=1)
    host = executor(tmp_path, "import time;time.sleep(0.1);print('{}')", selected)
    value = attempt(selected)
    host.invoke(value)
    with pytest.raises(ExecutionError, match="step_limit"):
        host.invoke(attempt(selected, attempt_id="another"))
    final(host, value)
    with pytest.raises(ExecutionError, match="step_limit"):
        host.invoke(attempt(selected, attempt_id="another"))


class _DescheduledEvent(threading.Event):
    """Model a watcher thread that is descheduled as it reaches ``finished.set()``."""

    def set(self):
        time.sleep(0.3)
        super().set()


def test_terminal_observation_admits_the_next_serial_invoke(tmp_path, monkeypatch):
    @dataclass
    class Running(agent_execution._Running):
        finished: Any = field(default_factory=_DescheduledEvent)

    monkeypatch.setattr(agent_execution, "_Running", Running)
    selected = profile(total_steps=2)
    host = executor(tmp_path, "print('{}')", selected)
    first = attempt(selected)
    host.invoke(first)
    assert final(host, first)["state"] == "succeeded"
    second = attempt(selected, attempt_id="attempt-2", nonce="nonce-2")
    assert host.invoke(second)["state"] in {"running", "succeeded"}
    assert final(host, second)["state"] == "succeeded"


def test_no_environment_or_receipt_key_inheritance(tmp_path, monkeypatch):
    monkeypatch.setenv("EXAMPLE_SECRET", "host-sensitive-value")
    script = "import json,os,sys;v=json.load(sys.stdin);print(json.dumps({'secret':os.getenv('EXAMPLE_SECRET'),'fields':sorted(v)}))"
    host, value = executor(tmp_path, script), attempt()
    host.invoke(value)
    output = final(host, value)["output"]
    assert output["secret"] is None
    assert not any("key" in field for field in output["fields"])
    with pytest.raises(ExecutionError, match="environment_refused"):
        executor(tmp_path, "print('{}')", environment={"API_TOKEN": "explicit-sensitive-value"})


@pytest.mark.parametrize("mutation", ["output", "run_id", "attempt_id", "nonce", "observed_usage", "authentication"])
def test_tamper_replay_and_cross_host_authentication_refuse(tmp_path, mutation):
    host, value = executor(tmp_path, "print('{}')"), attempt()
    host.invoke(value)
    observed = final(host, value)
    altered = copy.deepcopy(observed)
    if mutation == "output":
        altered[mutation] = {"invented": True}
    elif mutation == "observed_usage":
        altered[mutation]["cost"] = "0"
    elif mutation == "authentication":
        altered[mutation] = "0" * 64
    else:
        altered[mutation] = "another"
    with pytest.raises(ExecutionError):
        host.authenticate(altered, value)
    with pytest.raises(ExecutionError):
        host.authenticate(observed, replace(value, nonce="different-nonce"))
    different = executor(tmp_path, "print('{}')")
    with pytest.raises(ExecutionError):
        different.authenticate(observed, value)


def test_historical_receipt_authentication_does_not_relax_live_result_gate(tmp_path):
    host, value = executor(tmp_path, "print('{}')"), attempt()
    host.invoke(value)
    observed = final(host, value)
    assert host.authenticate(observed, value)["state"] == "succeeded"
    from tests.test_workflow_contracts import result

    after_expiry = (datetime.fromisoformat(value.job["deadline_utc"]) + timedelta(seconds=1)).isoformat()
    with pytest.raises(Exception, match="Workflow contract"):
        validate_result(result(value.job), job=value.job, now_utc=after_expiry)
    assert host.authenticate(observed, value) == observed


@pytest.mark.parametrize("script,reason", [
    ("print('not-json')", "output_invalid"), ("print('{\"a\":1,\"a\":2}')", "output_invalid"),
    ("print('{\"n\":NaN}')", "output_invalid"), ("print('[]')", "output_invalid"),
    ("print('x'*1000000)", "output_limit"), ("raise RuntimeError('private worker failure')", "worker_failed"),
])
def test_invalid_or_unbounded_worker_output_fails_finitely(tmp_path, script, reason):
    host, value = executor(tmp_path, script, max_output_bytes=1024), attempt()
    host.invoke(value)
    observed = final(host, value)
    assert observed["state"] == "failed" and observed["reason"] == reason
    assert observed["output"] is None
    assert "private worker failure" not in json.dumps(observed)


@pytest.mark.skipif(os.name != "posix", reason="The reference executor requires POSIX process groups.")
def test_missing_host_after_restart_never_redispatches_on_poll_or_cancel(tmp_path):
    selected, value = profile(), attempt()
    host = BoundedSubprocessExecutor(selected, commands={}, cwd=tmp_path)
    assert host.poll(value)["reason"] == "dispatch_not_observed"
    assert host.cancel(value)["reason"] == "dispatch_not_observed"
    assert host.invoke(value)["reason"] == "executor_unavailable"


def test_stalled_meter_is_bounded_and_late_measurement_is_not_accepted(tmp_path):
    class StalledMeter:
        def finalize(self, value, summary):
            time.sleep(0.5)
            return LocalMeter().finalize(value, summary)

    host, value = executor(tmp_path, "print('{}')", meter=StalledMeter()), attempt()
    started = time.monotonic()
    host.invoke(value)
    observed = final(host, value)
    assert time.monotonic() - started < 0.5 and not observed["final_accounting"]
    time.sleep(0.5)
    assert not host.poll(value)["final_accounting"]


def test_profiles_attempts_and_observations_are_detached_and_immutable(tmp_path):
    selected, value = profile(), attempt()
    with pytest.raises(FrozenInstanceError):
        selected.total_steps = 0
    detached = value.job
    detached["payload"]["question"] = "changed"
    assert value.job != detached
    host = executor(tmp_path, "print('{}')")
    host.invoke(value)
    observed = final(host, value)
    detached = validate_observation(observed)
    detached["observed_usage"]["cost"] = "changed"
    assert observed["observed_usage"]["cost"] is None
    with pytest.raises(ExecutionError):
        validate_observation(observed | {"new_field": True})


@pytest.mark.parametrize("changes", [
    {"total_steps": 0}, {"total_steps": True}, {"currency": "eur"}, {"cost_limit": "-1"},
    {"cleanup_timeout_seconds": float("nan")}, {"model_calls": 51},
    {"roles": (ExecutionRole("same", "host_worker", "c", "m", "p"),) * 2},
])
def test_invalid_frozen_profile_refuses(changes):
    with pytest.raises(ExecutionError):
        profile(**changes)


def test_role_prompt_controller_and_job_budget_bind_before_dispatch(tmp_path):
    host = executor(tmp_path, "print('{}')")
    for changes in ({"controller_ref": "forged"}, {"prompt_version": "changed"},
                    {"budgets": {"model_calls": 1, "tool_calls": 5, "tokens": 0, "cost": "0"}}):
        with pytest.raises(ExecutionError):
            host.invoke(attempt(job_changes=changes))
    with pytest.raises(ExecutionError, match="profile_mismatch"):
        host.invoke(attempt(profile(total_steps=3)))


def test_reference_executor_refuses_unsupported_platform_before_dispatch(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from evidence_wiki import agent_execution as execution

    monkeypatch.setattr(execution, "os", SimpleNamespace(name="nt"))
    with pytest.raises(ExecutionError, match="execution_process_boundary_unsupported"):
        BoundedSubprocessExecutor(profile(), commands={}, cwd=tmp_path)


def _kill_group(process):
    agent_execution.BoundedSubprocessExecutor._kill(None, SimpleNamespace(process=process))


def _deny_group_signals(monkeypatch, denied):
    actual = os.killpg

    def killpg(group, selected_signal):
        if denied():
            raise PermissionError(1, "Operation not permitted")
        actual(group, selected_signal)

    monkeypatch.setattr(os, "killpg", killpg)
    return actual


def _leader_exiting_under_denial(monkeypatch):
    """Deny group signals to a leader that exits, unreaped, as the first one is sent."""
    process = subprocess.Popen(["/bin/cat"], stdin=subprocess.PIPE, start_new_session=True)  # noqa: S603 -- fixed test child.
    actual = os.killpg

    def killpg(group, selected_signal):
        if process.returncode is None:
            process.stdin.close()
            os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOWAIT)
            raise PermissionError(1, "Operation not permitted")
        actual(group, selected_signal)

    monkeypatch.setattr(os, "killpg", killpg)
    return process


@pytest.mark.skipif(os.name != "posix", reason="process groups are POSIX-only")
def test_kill_accepts_a_group_holding_only_its_exited_unreaped_leader():
    # macOS itself answers EPERM for this group; other kernels deliver the signal.
    process = subprocess.Popen(["/bin/sleep", "0"], start_new_session=True)  # noqa: S603 -- fixed test child.
    os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOWAIT)
    assert process.returncode is None
    _kill_group(process)
    assert process.wait(timeout=5) == 0


@pytest.mark.skipif(os.name != "posix", reason="process groups are POSIX-only")
def test_kill_accepts_a_denial_explained_by_a_leader_that_is_exiting(monkeypatch):
    process = _leader_exiting_under_denial(monkeypatch)
    _kill_group(process)
    assert process.returncode == 0


@pytest.mark.skipif(os.name != "posix", reason="process groups are POSIX-only")
def test_kill_reports_a_denial_while_the_leader_keeps_running(monkeypatch):
    process = subprocess.Popen(["/bin/sleep", "30"], start_new_session=True)  # noqa: S603 -- fixed test child.
    actual = _deny_group_signals(monkeypatch, lambda: True)
    try:
        with pytest.raises(PermissionError):
            _kill_group(process)
        assert process.returncode is None
    finally:
        actual(process.pid, signal.SIGKILL)
        process.wait(timeout=5)


@pytest.mark.skipif(os.name != "posix", reason="process groups are POSIX-only")
def test_kill_reports_a_denial_that_outlives_its_exited_leader(monkeypatch):
    process = subprocess.Popen(["/bin/sleep", "0"], start_new_session=True)  # noqa: S603 -- fixed test child.
    os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOWAIT)
    _deny_group_signals(monkeypatch, lambda: True)
    with pytest.raises(PermissionError):
        _kill_group(process)
    assert process.returncode == 0


def _deny_after_exit(monkeypatch, denials):
    """Deny group signals that follow a reaped leader, as a kernel tearing the group down does."""
    actual, asked = os.killpg, []

    def killpg(group, selected_signal):
        asked.append(group)
        if denials is None or len(asked) <= denials:
            raise PermissionError(1, "Operation not permitted")
        actual(group, selected_signal)

    monkeypatch.setattr(os, "killpg", killpg)
    return asked


@pytest.mark.skipif(os.name != "posix", reason="process groups are POSIX-only")
def test_kill_waits_out_repeated_denials_while_an_exited_leaders_group_disappears(monkeypatch):
    process = subprocess.Popen(["/bin/sleep", "0"], start_new_session=True)  # noqa: S603 -- fixed test child.
    process.wait(timeout=5)
    asked = _deny_after_exit(monkeypatch, 5)
    _kill_group(process)
    assert asked == [process.pid] * 6


def test_a_finished_worker_keeps_its_result_through_repeated_denials(tmp_path, monkeypatch):
    host = executor(tmp_path, "print('{}')")
    selected = attempt(host.profile)
    asked = _deny_after_exit(monkeypatch, 5)
    host.invoke(selected)
    observed = final(host, selected)
    assert observed["state"] == "succeeded" and observed["reason"] == "completed"
    assert len(asked) == 6


def test_a_lasting_denial_settles_the_attempt_as_unknown_instead_of_running(tmp_path, monkeypatch):
    host = executor(tmp_path, "print('{}')")
    selected = attempt(host.profile)
    _deny_after_exit(monkeypatch, None)
    host.invoke(selected)
    observed = final(host, selected)
    assert observed["state"] == "unknown" and observed["reason"] == "executor_observation_unknown"
    assert observed["output"] is None and not observed["final_accounting"]
    assert host._attempts[selected.attempt_id].finished.is_set()


def _waiting_worker(tmp_path, ending="print('{}')", **changes):
    """A worker that runs until the returned file exists and then ends by itself."""
    release = tmp_path / "release"
    script = f"import pathlib,sys,time\nwhile not pathlib.Path({str(release)!r}).exists(): time.sleep(0.01)\n{ending}"
    return executor(tmp_path, script, **changes), release


def _deny_own_group_signals(monkeypatch):
    """Deny every group signal of the calling thread; the host's own threads keep theirs."""
    actual, caller = os.killpg, threading.get_ident()

    def killpg(group, selected_signal):
        if threading.get_ident() == caller:
            raise PermissionError(1, "Operation not permitted")
        actual(group, selected_signal)

    monkeypatch.setattr(os, "killpg", killpg)


@pytest.mark.parametrize("owned", [False, True])
@pytest.mark.parametrize("ending,state,reason,output", [
    ("print('{}')", "succeeded", "completed", {}), ("sys.exit(3)", "failed", "worker_failed", None),
])
def test_a_denied_cancel_leaves_the_worker_its_own_result(tmp_path, monkeypatch, owned, ending, state, reason, output):
    host, release = _waiting_worker(tmp_path, ending)
    selected = attempt(host.profile)
    host.invoke(selected)
    if owned:
        ProcessGroupOwnership(host._attempts[selected.attempt_id].process, lambda _process: False)
    with monkeypatch.context() as denied:
        _deny_own_group_signals(denied)
        with pytest.raises(ProcessGroupOwnershipError if owned else PermissionError):
            host.cancel(selected)
    assert host.poll(selected)["state"] == "running"
    release.touch()
    observed = final(host, selected)
    assert (observed["state"], observed["reason"], observed["output"]) == (state, reason, output)
    assert not observed["cancellation_confirmed"]
    assert host.authenticate(observed, selected) == observed


def test_a_worker_that_ends_by_itself_during_a_denied_cancel_is_not_cancelled(tmp_path, monkeypatch):
    host, release = _waiting_worker(tmp_path)
    selected = attempt(host.profile)
    host.invoke(selected)
    process, actual = host._attempts[selected.attempt_id].process, os.killpg

    def killpg(group, selected_signal):
        if process.returncode is None:
            release.touch()
            process.wait(timeout=5)
            raise PermissionError(1, "Operation not permitted")
        actual(group, selected_signal)

    monkeypatch.setattr(os, "killpg", killpg)
    host.cancel(selected)
    observed = final(host, selected)
    assert process.returncode == 0
    assert observed["state"] == "succeeded" and observed["output"] == {}
    assert not observed["cancellation_confirmed"]


def test_a_cancel_after_a_denied_one_still_stops_and_confirms(tmp_path, monkeypatch):
    host, _release = _waiting_worker(tmp_path)
    selected = attempt(host.profile)
    host.invoke(selected)
    with monkeypatch.context() as denied:
        _deny_own_group_signals(denied)
        with pytest.raises(PermissionError):
            host.cancel(selected)
    host.cancel(selected)
    observed = final(host, selected)
    assert observed["state"] == "cancelled" and observed["reason"] == "cancellation_requested"
    assert observed["cancellation_confirmed"] and observed["output"] is None
    assert host._attempts[selected.attempt_id].process.returncode == -signal.SIGKILL


def test_a_denied_cancel_leaves_the_deadline_in_charge(tmp_path, monkeypatch):
    host, _release = _waiting_worker(tmp_path, selected=profile(cleanup_timeout_seconds=2))
    selected = attempt(host.profile, timeout=3)
    host.invoke(selected)
    _deny_own_group_signals(monkeypatch)
    with pytest.raises(PermissionError):
        host.cancel(selected)
    observed = final(host, selected, timeout=8)
    assert observed["state"] == "expired" and observed["reason"] == "deadline_expired"
    assert not observed["cancellation_confirmed"]


def test_a_worker_left_running_by_a_denied_deadline_can_still_be_stopped(tmp_path, monkeypatch):
    host, _release = _waiting_worker(tmp_path)
    selected = attempt(host.profile, timeout=1)
    with monkeypatch.context() as patch:
        _deny_group_signals(patch, lambda: True)
        host.invoke(selected)
        observed = final(host, selected, timeout=8)
        process = host._attempts[selected.attempt_id].process
        assert observed["state"] == "unknown" and process.poll() is None
        with pytest.raises(PermissionError):
            host.cancel(selected)
    observed = host.cancel(selected)
    assert process.wait(timeout=5) == -signal.SIGKILL
    assert observed["state"] == "unknown" and not observed["cancellation_confirmed"]


def _first_stop_in_flight(monkeypatch):
    """Let the first group signal take effect only when the next one is sent."""
    actual, sent = os.killpg, threading.Event()

    def killpg(group, selected_signal):
        if sent.is_set():
            return actual(group, selected_signal)
        sent.set()

    monkeypatch.setattr(os, "killpg", killpg)
    return sent


@pytest.mark.parametrize("stop,state", [("output_limit", "failed"), ("deadline_expired", "expired")])
def test_a_cancel_that_follows_another_stop_does_not_take_its_credit(tmp_path, monkeypatch, stop, state):
    script = "print('x' * 20000, flush=True)\n" if stop == "output_limit" else ""
    host = executor(tmp_path, f"import time\n{script}time.sleep(30)", profile(cleanup_timeout_seconds=5), max_output_bytes=10)
    selected = attempt(host.profile, timeout=1 if stop == "deadline_expired" else 8)
    sent = _first_stop_in_flight(monkeypatch)
    host.invoke(selected)
    assert sent.wait(5)
    observed = host.cancel(selected)
    assert host._attempts[selected.attempt_id].process.returncode == -signal.SIGKILL
    assert (observed["state"], observed["reason"]) == (state, stop)
    assert not observed["cancellation_confirmed"]


def test_a_cancel_keeps_its_credit_when_the_deadline_follows(tmp_path, monkeypatch):
    host, _release = _waiting_worker(tmp_path, selected=profile(cleanup_timeout_seconds=5))
    selected = attempt(host.profile, timeout=2)
    _first_stop_in_flight(monkeypatch)
    host.invoke(selected)
    observed = host.cancel(selected)
    assert host._attempts[selected.attempt_id].process.returncode == -signal.SIGKILL
    assert observed["state"] == "cancelled" and observed["cancellation_confirmed"]


@pytest.mark.parametrize("stop,state", [("cancellation_requested", "cancelled"), ("deadline_expired", "expired")])
def test_the_stop_that_follows_a_denied_output_limit_stop_names_the_end(tmp_path, monkeypatch, stop, state):
    host = executor(tmp_path, "import time\nprint('x' * 20000, flush=True)\ntime.sleep(30)",
                    profile(cleanup_timeout_seconds=5), max_output_bytes=10)
    selected = attempt(host.profile, timeout=3 if stop == "deadline_expired" else 8)
    actual, denied = os.killpg, threading.Event()

    def killpg(group, selected_signal):
        if denied.is_set():
            return actual(group, selected_signal)
        denied.set()
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(os, "killpg", killpg)
    host.invoke(selected)
    assert denied.wait(5)
    if state == "cancelled":
        host.cancel(selected)
    observed = final(host, selected, timeout=12)
    assert (observed["state"], observed["reason"]) == (state, stop)
    assert observed["cancellation_confirmed"] == (state == "cancelled")


def test_output_past_the_limit_read_after_the_deadline_stop_leaves_it_expired(tmp_path):
    # So little output is read only once the stopped worker's pipe has closed.
    host = executor(tmp_path, "import time\nprint('x' * 60, flush=True)\ntime.sleep(30)",
                    profile(cleanup_timeout_seconds=5), max_output_bytes=10)
    selected = attempt(host.profile, timeout=2)
    host.invoke(selected)
    observed = final(host, selected, timeout=12)
    assert len(host._attempts[selected.attempt_id].data) == 10
    assert observed["state"] == "expired" and observed["reason"] == "deadline_expired"


def test_an_exceeded_output_limit_outlives_denied_stops(tmp_path, monkeypatch):
    # The retained prefix is valid JSON, so only the kept reason refuses it.
    release = tmp_path / "release"
    host = executor(tmp_path, "import pathlib,time\nprint('{}' + ' ' * 20000, flush=True)\n"
                    f"while not pathlib.Path({str(release)!r}).exists(): time.sleep(0.01)", max_output_bytes=10)
    selected = attempt(host.profile)
    actual, denied = os.killpg, threading.Event()

    def killpg(group, selected_signal):
        process = host._attempts[selected.attempt_id].process
        if process.returncode is not None:
            return actual(group, selected_signal)
        if denied.is_set():
            release.touch()
            process.wait(timeout=5)
        denied.set()
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(os, "killpg", killpg)
    host.invoke(selected)
    assert denied.wait(5)
    host.cancel(selected)
    observed = final(host, selected)
    assert host._attempts[selected.attempt_id].process.returncode == 0
    assert observed["state"] == "failed" and observed["reason"] == "output_limit"
    assert observed["output"] is None and not observed["cancellation_confirmed"]
