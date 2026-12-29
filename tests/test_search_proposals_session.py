"""Searches that are proposed or rejected while a research session is open leave it open."""

from types import SimpleNamespace

from evidence_wiki import execution_session as native
from evidence_wiki.pack_discovery import owner
from evidence_wiki.workspace import Workspace
from tests import test_execution_session as reference
from tests._script_loader import load_script

PROPOSE = load_script("search_proposals_in_a_session", "propose_searches.py")


def test_a_proposal_and_a_decision_leave_an_open_session_open_through_its_draft(tmp_path, monkeypatch):
    root, policy, execution, context = reference.fixture.__wrapped__(tmp_path, monkeypatch)

    with context.activate(), Workspace.open(root) as workspace:
        with workspace.research.session(policy, run_id="searched", execution=execution) as session:
            decided = False
            for index in range(16):
                step = session.advance(request_id=f"step-{index}", expected_basis_id=session.current()["basis_id"])
                assert not step["terminal"], step
                kinds = {row["kind"] for row in native.retained(session)}
                if "execution_applied" in kinds:
                    break
                if "execution_attempt" in kinds and not decided:
                    # The draft is paid for and not admitted yet.
                    basis = session.current()["basis_id"]
                    proposals = PROPOSE.run_propose(root, agent_id="agent")["proposals"]
                    PROPOSE.run_reject(root, proposal_id=proposals[0]["proposal_id"], reviewer="Ana")
                    assert session.current()["basis_id"] == basis
                    decided = True
            assert decided and (root / PROPOSE.STORE).read_text(encoding="utf-8").count('"rejected"') == 1
            assert session.next()["actions"][0]["operation"] == "evaluate"


def test_the_store_of_proposals_is_no_part_of_what_a_session_or_a_draft_rests_on():
    files = {"research.yml": b"a", "sources/manifest.jsonl": b"b"}
    drafts, controls = owner("_draft_admission"), {"files": [], "new_directories": []}
    capture = SimpleNamespace(files=files, directories=("sources",))

    def identities():
        return native._basis_of(capture), drafts.dependencies(capture, "docs/claims.json", [], controls)

    before = identities()
    files[PROPOSE.STORE] = b"{}\n"
    assert identities() == before
    files["sources/source-requests.jsonl"] = b"{}\n"
    assert not set(identities()) & set(before)
