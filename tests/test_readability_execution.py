"""Actual protected reference controllers use explicitly simulated model meters.

Each test runs a complete native research drive and forms a suite group of its own.
The material-repair case and the hostile drive run in test_readability_execution_material.py.
"""

import json
from html import unescape
from types import SimpleNamespace

import pytest

from evidence_wiki import Workspace, readability_execution
from evidence_wiki import execution_session as native
from tests.test_execution_session import fixture


def drive_report(session, terminal):
    """Complete terminal, current qualification and pending work, and every retained failure record."""
    view = session.current()
    rows = native.retained(session)
    return json.dumps({"terminal": terminal, "qualification": view["qualification"], "pending": view["execution"]["pending"],
        "failures": [row for row in rows if row["kind"].endswith(("_failed", "_unknown"))],
        "last_kinds": [row["kind"] for row in rows[-12:]]}, sort_keys=True, default=repr)


def outlive_first_probes(monkeypatch):
    """Let every first probe run out at the final check, as on a slow host; return the requests this met."""
    final_check, late = readability_execution._commit_current, []
    def check(session, witness, *arguments):
        if not witness._renewal:
            probe = json.loads(witness._probe_bytes)
            witness._probe_bytes = json.dumps(probe | {"expires_utc": probe["observed_utc"]}).encode()
            late.append(witness._request_id)
        return final_check(session, witness, *arguments)
    monkeypatch.setattr(readability_execution, "_commit_current", check)
    return late


def qualified_readability(tmp_path, monkeypatch, derived, material, *, slow=False):
    root, policy, execution, context = fixture.__wrapped__(tmp_path, monkeypatch, SimpleNamespace(param={
        "role_isolation": True, "simulated_model_usage": True, "disagreement": True,
        "readability": True, "readability_material": material, "derived_partial": derived, "allow_partial": True}))
    late = outlive_first_probes(monkeypatch) if slow else []
    with context.activate(), Workspace.open(root) as workspace:
        with workspace.research.session(policy, run_id="readable", execution=execution) as session:
            before = session.current()
            terminal = session.run_until_terminal(request_id="drive", expected_basis_id=before["basis_id"], max_steps=64)
            report = drive_report(session, terminal)
            assert terminal["terminal"], report
            if not derived:
                assert terminal["outcome"] == "accepted", report
            records = native.retained(session)
            applications = [row["data"] for row in records if row["kind"] == "execution_application"
                and row["data"].get("operation") == "readability"]
            assert applications and not applications[-1]["result"]["issues"], (applications, terminal)
            probes = [row["data"]["probe"] for row in records if row["kind"] == "execution_readability_probe"]
            assert len(probes) >= 2 and all(row["observed_utc"] < row["expires_utc"] and row["reasons"] == [] for row in probes)
            assert len(late) == (len(probes) if slow else 0)
            captured = json.loads((execution.executor._cwd / "readability-input.json").read_text())
            encoded = json.dumps(captured)
            assert "readability-controller" not in encoded and "runner-key" not in encoded
            assert "reviewer-secret" not in encoded and "current_owned_pass" not in encoded
            assert any(row["kind"] == "execution_input_handoff" and row["data"]["boundary"] == "native_readability_stdin_complete" for row in records)
            for operation in ("invoke", "invoke_readability_guarded", "qualification_configuration", "poll", "cancel", "authenticate"):
                monkeypatch.setattr(execution.executor, operation, lambda *_a, **_k: pytest.fail("Brief read invoked an external callback."))
            read = session.brief()
            artifact = session.brief(format="markdown")
            assert session.brief() == read and session.brief(format="markdown") == artifact
            assert read["readability"]["state"] == "observed", read
            assert read["readability"]["scope"] == "finite_scalar_preservation"
            assert "## Original question" in artifact["markdown"] and "#### Findings" in artifact["markdown"]
            assert native.retained(session) == records
            if derived:
                assert read["verdict"] == "partial" and session.current()["accounting"]["accepted_count"] == 0
                assert read["original_outcomes"][0]["questions"][1]["outcome"] == "abstain"
            if material:
                repairs = [row["data"] for row in records if row["kind"] == "execution_attempt" and row["data"].get("purpose") == "repair"]
                assert len(repairs) == 1 and repairs[0]["target_claim_id"] == "observation"
                assert "This is a single retained measurement." in read["original_outcomes"][0]["eligible_questions"][0]["claims"][0]["limitations"]
                assert "This is a single retained measurement." in unescape(artifact["markdown"])
                applied_reviews = [row["data"] for row in records if row["kind"] == "execution_applied" and row["data"].get("operation") == "evaluate"]
                assert len({row["strict_basis_id"] for row in applied_reviews}) >= 2


@pytest.mark.parametrize("derived,material", [(False, False), (True, False)])
def test_native_qualified_readability_keeps_scope_and_obtains_current_brief(tmp_path, monkeypatch, derived, material):
    # The derived drive also has every first probe run out, so both writes of a review use a renewed one.
    qualified_readability(tmp_path, monkeypatch, derived, material, slow=derived)
