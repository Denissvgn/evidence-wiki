"""What a research session does with a source that is marked as retracted.

A claim that rests on such a source is not published, so nothing about it is paid for: no review, no examination, no
draft where no other source is left. The claim gets a repair from another source where one is permitted, and whoever
drafts or repairs is not shown a flagged source. The workspace's ``integrations.retractions`` switches this; while it
is off, a session behaves as without this module.
"""

from __future__ import annotations

from pathlib import Path

from .pack_discovery import owner

RETRACTED_REASON = "source_retracted"


def _switched_on(session):
    """The workspace's root and configuration where it asks for this check, else None.

    Gates are also computed from retained facts alone, for a session object that has no workspace.
    """
    root = getattr(session, "root", None)
    if root is None:
        return None
    root = Path(root)
    config = owner("_evidence_policies").load_config(root)
    return (root, config) if owner("_retractions").is_enabled(config) else None


def flagged_evidence(session, claims, *, inventory=None):
    """The evidence of these claims, and of their premises in ``inventory``, that keeps them from being released."""
    workspace = _switched_on(session)
    if workspace is None:
        return []
    return owner("_retractions").flagged_evidence(
        *workspace, claims, inventory=claims if inventory is None else inventory)


def unflagged(session, sources):
    """Those of ``sources`` that are not marked. A worker is shown no other to draft or repair from."""
    workspace = _switched_on(session)
    if workspace is None:
        return list(sources)
    flagged = owner("_retractions").flagged_states(*workspace, [source["source_id"] for source in sources])
    return [source for source in sources if source["source_id"] not in flagged]


def retraction_defect(rows):
    """Which evidence of which claims is marked, and by which notices."""
    return {"code": RETRACTED_REASON, "claim_ids": list(dict.fromkeys(row["claim_id"] for row in rows)),
        "failed_evidence": rows}


def marked_claims(session):
    """The claims of the claims file that rest on a marked source, with the question of each."""
    workspace = _switched_on(session)
    if workspace is None:
        return {}
    root, config = workspace
    strict = owner("_strict_evidence")
    try:
        path = root / strict.resolve_policy(root, config)["claims_path"]
        claims = strict.claims_document(strict.json_document(path.read_bytes()))["claims"]
    except (Exception, SystemExit):  # without a readable claims file no claim is held
        return {}
    ids = {row["claim_id"] for row in flagged_evidence(session, claims)}
    return {claim["id"]: claim["question_slug"] for claim in claims if claim["id"] in ids}


def held_premises(session, claims, marked):
    """Those of ``marked`` that no repair can settle.

    A repair of a workspace with calculations keeps every direct source premise as it is, so neither such a claim nor
    one that rests on it can leave its source.
    """
    workspace = _switched_on(session)
    if workspace is None or workspace[1].get("computation") is None:
        return set()
    held = {claim["id"] for claim in claims
        if claim["id"] in marked and not claim.get("premises") and not claim.get("calculations")}
    for _claim in claims:
        held |= {claim["id"] for claim in claims if held & set(claim.get("premises") or [])}
    return held & set(marked)


def unreadable(session):
    """Whether the switch is on but what it needs cannot be read, so that publication would refuse every answer."""
    workspace = _switched_on(session)
    if workspace is None:
        return False
    retractions = owner("_retractions")
    try:
        retractions.settings(workspace[1])
    except ValueError:
        return True
    return bool(retractions.load_store(workspace[0])[1])


def no_source_left(session):
    """Whether every permitted source is marked."""
    from .execution_session import _sources

    packets, _bindings = _sources(session)
    return bool(packets) and not unflagged(session, packets)


def paid_in_vain(session, action):
    """Why paid work on ``action`` could lead to no release, as ``(outcome, reason)``, or None where it can.

    It takes the next action of a session and the action of a reservation alike.
    """
    if _switched_on(session) is None:
        return None
    operation = action["operation"]
    purpose = action.get("retry_purpose") or action.get("purpose") or action.get("kind") or operation
    paid = operation in {"generate", "repair", "evaluate", "adjudicate", "examine", "calculate"}
    if not paid and not action.get("refresh_request_id"):
        return None
    if unreadable(session):
        return "abstained", "mechanical_failure"
    # A calculation is chosen for a draft. So is the preparation of a refresh, which is already planned for money.
    if purpose in {"generate", "repair", "calculate", "calculation"} or action.get("refresh_request_id"):
        return ("abstained", "insufficient_evidence") if no_source_left(session) else None
    marked = marked_claims(session)
    if purpose in {"coverage", "counterevidence"} or operation == "examine":
        examined = {claim["id"] for claim in (action.get("examination_instruction") or {}).get("claims", [])}
        concerned = bool(examined & set(marked)) or action.get("question_slug") in marked.values()
    else:
        concerned = purpose in {"evaluate", "adjudicate", "semantic_adjudicate"} and action.get("claim_id") in marked
    if not concerned:
        return None
    return "abstained", "insufficient_evidence" if no_source_left(session) else "unsupported_claim"


def without_work_in_vain(session, view, action):
    """End the session where the next action would be paid for and could lead to no release.

    The claims that are picked for a first review are sorted out before. This is for what is chosen on other ways:
    a retry, an investigation, a new draft, and a store or setting that cannot be read.
    """
    vain = paid_in_vain(session, action)
    if vain is None:
        return action
    from .execution_session import _terminal_action

    return _terminal_action(session, view, *vain)
