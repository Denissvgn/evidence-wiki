"""A result of a judge is not lost because the checks before it is stored take longer than an observation lives."""

from __future__ import annotations

from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from evidence_wiki import execution_session as driver
from evidence_wiki.errors import UsageError


def refusal(code="RESEARCH_RESULT_INELIGIBLE"):
    return UsageError(code, "refused")


def observation(seconds, active=True, **faults):
    """An observation that is valid for some more seconds, or ran out some seconds ago."""
    now = datetime.now(timezone.utc)
    return {"kind": "execution_qualification_probe", "data": {"probe": {
        "observed_utc": (now - timedelta(seconds=60)).isoformat(), "expires_utc": (now + timedelta(seconds=seconds)).isoformat(),
        "configurations": {"judge": {"active": active}}, "reasons": [], **faults}}}


def register_intent():
    return {"kind": "execution_native", "data": {"reservation": {"attempt_id": driver.child_id("job", "register")}}}


VALID, RAN_OUT, WITHDRAWN, BEGUN = (observation, 600), (observation, -1), (observation, -1, False), (register_intent,)


def faulty(name):
    fault = ["qualification_probe_invalid"]
    return observation(-1, **{name: fault if name == "reasons" else {"judge": fault}})


class Run:
    """A session whose steps are played from a list: each entry is what one call adds to the records and how it ends."""

    def __init__(self, monkeypatch, *calls, calibration=True):
        self.records, self.calls, self.made = [observation(-500)], list(calls), 0
        self.session = SimpleNamespace(execution=SimpleNamespace(profile=SimpleNamespace(
            calibration=object() if calibration else None, review_services=None)))
        monkeypatch.setattr(driver, "retained", lambda session: list(self.records))
        monkeypatch.setattr(driver, "gate", lambda session, operation="advance": nullcontext())
        monkeypatch.setattr(driver, "_attempt_rows", lambda records: {})

    def play(self, *_args, **_kwargs):
        added, end = self.calls[self.made]
        self.made += 1
        self.records += [make(*arguments) for make, *arguments in added]
        if isinstance(end, BaseException):
            raise end
        return end


@pytest.mark.parametrize(("calls", "made", "ends"), [
    ([([RAN_OUT], refusal()), ([VALID], "applied")], 2, "applied"),
    ([([RAN_OUT], refusal("RESEARCH_SEMANTIC_BINDING_CHANGED")), ([VALID], "applied")], 2, "applied"),
    ([([RAN_OUT], refusal()), ([RAN_OUT], refusal())], 2, None),  # the second one is the last
    ([([VALID], refusal())], 1, None),  # refused for another reason
    ([([(faulty, "reasons")], refusal())], 1, None),
    ([([(faulty, "configuration_reasons")], refusal())], 1, None),
    ([([WITHDRAWN], refusal())], 1, None),
    ([([], refusal())], 1, None),  # an old observation of an earlier step says nothing
    ([([RAN_OUT, BEGUN], refusal())], 1, None),  # an effect that began is not repeated
], ids=["ran out", "another code", "twice", "still valid", "faulty", "faulty judge", "withdrawn", "none made", "effect began"])
def test_a_result_is_applied_once_more_only_when_its_observation_ran_out(monkeypatch, calls, made, ends):
    run = Run(monkeypatch, *calls)
    monkeypatch.setattr(driver, "_apply_owned", run.play)

    if ends is None:
        with pytest.raises(UsageError):
            driver._apply(run.session, "job")
    else:
        assert driver._apply(run.session, "job") == ends
    assert run.made == made


def test_a_run_without_observations_of_judges_repeats_nothing(monkeypatch):
    run = Run(monkeypatch, ([RAN_OUT], refusal()), calibration=False)
    monkeypatch.setattr(driver, "_apply_owned", run.play)

    with pytest.raises(UsageError):
        driver._apply(run.session, "job")
    assert run.made == 1
