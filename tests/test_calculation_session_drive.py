"""An automatic calculation drive binds generated references and earns independent acceptance.

Each test runs a complete native research drive, so this module forms a suite group of its own.
"""

from types import SimpleNamespace

import pytest

from evidence_wiki import Workspace
from evidence_wiki.errors import EvidenceWikiError
from tests import test_calculation_execution_fixture as configured


@pytest.mark.parametrize("preloaded", [False, True])
def test_automatic_calculation_generated_refs_and_native_independent_acceptance(tmp_path, monkeypatch, preloaded):
    root, policy, execution, context = configured.fixture.__wrapped__(tmp_path, monkeypatch,
        SimpleNamespace(param={"calculation":True, "calculated_generation":True, "role_isolation":True,
            "simulated_model_usage":True, "preloaded_calculation_premise":preloaded}))
    with context.activate(), Workspace.open(root) as workspace:
        with workspace.research.session(policy, run_id="computed-cycle", execution=execution) as session:
            before = session.current()
            assert before["qualification"]["state"] == "qualified", before["qualification"]
            result = session.run_until_terminal(request_id="calculate-drive", expected_basis_id=before["basis_id"], max_steps=64)
            assert result["terminal"] and result["outcome"] == "accepted", (result, session.current()["canonical_release"], workspace.strict.check())
            claims = workspace.strict.check()["claims"]
            derived = next(row for row in claims if row["claim"]["id"] == "derived")
            assert derived["accepted"]
            assert derived["claim"]["calculations"][0]["expected"] == "6"
            records = execution.records(session)
            assert len([row for row in records if row["kind"] == "execution_calculation_selection"]) == 1
            attempts = [row["data"] for row in records if row["kind"] == "execution_attempt"]
            assert any(row["purpose"] == "calculation" for row in attempts)
            reviews = [row for row in attempts if row["purpose"] == "evaluate" and row.get("claim_id") == "derived"]
            assert len(reviews) == 2
            for row in reviews:
                assert row["attempt"]["job"]["schema_version"] == "research-host-job/v4"
                packet = row["attempt"]["input"]["packet"]
                assert packet["schema_version"] == "research-review-context/v2" and packet["manifest"]["context_complete"]
                assert packet["claim"]["calculations"][0]["expected"] == "6"
            count = len(attempts)
            before_new = len(records)
            with pytest.raises(EvidenceWikiError) as refused:
                session.calculate(request_id="new-after-terminal")
            assert refused.value.details["reason"] == "calculation_run_terminal"
            assert len(execution.records(session)) == before_new
            replay = session.run_until_terminal(request_id="calculate-drive", expected_basis_id=before["basis_id"], max_steps=64)
            assert replay["historical"] and replay["outcome"] == "accepted"
            assert len([row for row in execution.records(session) if row["kind"] == "execution_attempt"]) == count
