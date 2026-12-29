"""Seam-conformance cases for ``propose_searches.py``.

Proposing, approving and rejecting write, so the command and the seam get a copy of one prepared workspace each. What
each of them records at that moment, a time or an identifier, is declared volatile. One refusal comes from another
script and has to reach the caller as that script raised it.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from tests._script_loader import load_script
from tests._seam_question_fixture import add_questions, twin_copies
from tests.seam_cases import REFUSAL, SUCCESS, SeamCase

SCRIPT = "propose_searches.py"


def _settings(workspace: Path, **sections: dict) -> None:
    path = workspace / "research.yml"
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    path.write_text(yaml.safe_dump({**config, **sections}), encoding="utf-8", newline="\n")


def cases(workspace: Path) -> tuple[SeamCase, ...]:
    discovery = {"enabled": True, "providers": ["openalex"], "candidate_store_path": "sources/discovery/candidates.jsonl"}
    _settings(workspace, integrations={"discovery": discovery})
    add_questions(workspace, ("glacier-depth", "bus-fare"))
    propose_cli, propose_seam = twin_copies(workspace, "propose")
    script = load_script("seam_case_propose_searches", SCRIPT)
    shared, unknown = str(workspace), "search-of-nobody"
    stored = script.run_propose(shared)["proposals"][0]["proposal_id"]
    approve_cli, approve_seam = twin_copies(workspace, "approve")
    reject_cli, reject_seam = twin_copies(workspace, "reject")
    guarded, _unused = twin_copies(workspace, "guarded")
    script.run_approve(guarded, proposal_id=stored, reviewer="Ana")
    _settings(Path(guarded), evidence_usage={"state_id": "host"})

    return (
        SeamCase(
            name="propose_stores_the_searches",
            argv=("propose", "--project-root", propose_cli, "--slug", "glacier-depth", "--format", "json"),
            call=lambda module: module.run_propose(propose_seam, question_slugs=["glacier-depth"]),
            expect=SUCCESS,
            volatile=("proposals.0.proposed_at",),
            note="on twin copies: a second call on one workspace finds the searches stored",
        ),
        SeamCase(
            name="approval_of_a_search",
            argv=("approve", "--project-root", approve_cli, "--proposal-id", stored, "--reviewer", "Ana", "--format", "json"),
            call=lambda module: module.run_approve(approve_seam, proposal_id=stored, reviewer="Ana"),
            expect=SUCCESS,
            volatile=("proposals.0.approval.approval_id", "proposals.0.approval.approved_at"),
        ),
        SeamCase(
            name="rejection_of_a_search",
            argv=("reject", "--project-root", reject_cli, "--proposal-id", stored, "--reviewer", "Ana", "--format", "json"),
            call=lambda module: module.run_reject(reject_seam, proposal_id=stored, reviewer="Ana"),
            expect=SUCCESS,
            volatile=("proposals.0.rejection.rejected_at",),
        ),
        SeamCase(
            name="list_shows_what_is_stored",
            argv=("list", "--project-root", shared, "--status", "proposed", "--format", "json"),
            call=lambda module: module.run_list(shared, statuses=["proposed"]),
            expect=SUCCESS,
        ),
        SeamCase(
            name="approval_of_an_unknown_search",
            argv=("approve", "--project-root", shared, "--proposal-id", unknown, "--reviewer", "Ana", "--format", "json"),
            call=lambda module: module.run_approve(shared, proposal_id=unknown, reviewer="Ana"),
            expect=REFUSAL,
            error_code="SEARCH_PROPOSAL_UNKNOWN",
        ),
        SeamCase(
            name="rejection_without_a_name",
            argv=("reject", "--project-root", shared, "--proposal-id", stored, "--reviewer", " ", "--format", "json"),
            call=lambda module: module.run_reject(shared, proposal_id=stored, reviewer=" "),
            expect=REFUSAL,
            error_code="VALUE_INVALID",
        ),
        SeamCase(
            name="sending_without_an_approval",
            argv=("run", "--project-root", shared, "--proposal-id", stored, "--format", "json"),
            call=lambda module: module.run_send(shared, proposal_id=stored),
            expect=REFUSAL,
            error_code="SEARCH_NOT_APPROVED",
        ),
        SeamCase(
            name="refusal_of_another_script",
            argv=("run", "--project-root", guarded, "--proposal-id", stored, "--format", "json"),
            call=lambda module: module.run_send(guarded, proposal_id=stored),
            expect=REFUSAL,
            error_code="EVIDENCE_USAGE_REFUSED",
            note="an approved search, in a workspace whose host manages the sources",
        ),
    )
