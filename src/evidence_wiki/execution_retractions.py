"""What a research session does with a source that is marked as retracted.

A claim that rests on such a source is not published, so no review of it is paid for. The claim gets a repair from
another source where one is permitted, and whoever drafts or repairs is not shown a flagged source. The workspace's
``integrations.retractions`` switches this; while it is off, a session behaves as without this module.
"""

from __future__ import annotations

from .pack_discovery import owner

RETRACTED_REASON = "source_retracted"


def _switched_on(session):
    """The workspace's root and configuration where it asks for this check, else None.

    Gates are also computed from retained facts alone, for a session object that has no workspace.
    """
    root = getattr(session, "root", None)
    if root is None:
        return None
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


def without_flagged_review(session, view, action):
    """End the session where ``action`` would pay for a look at a flagged claim.

    The claims that are picked for a first review are sorted out before. This is for a retry or an investigation,
    which was chosen before the mark was recorded.
    """
    if (action["operation"] not in {"evaluate", "adjudicate"} or not action.get("claim_id")
            or _switched_on(session) is None):
        return action
    snapshot = owner("strict_evidence").prepare_review(session.root, action["claim_id"])["snapshot"]
    claims = [snapshot["claim"], *snapshot["premises"]]
    if not flagged_evidence(session, claims):
        return action
    from .execution_session import _terminal_action

    return _terminal_action(session, view, "abstained", "unsupported_claim")
