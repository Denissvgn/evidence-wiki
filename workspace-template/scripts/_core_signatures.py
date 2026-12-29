#!/usr/bin/env python3
"""Sign and verify workspace handoff correlation blocks."""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Any

HANDOFF_FIELDS = ("task_id", "requested_by", "chain_run_id")
SIGNATURE_PREFIX = "hmac-sha256:"
HANDOFF_SIGNATURE_INVALID = "HANDOFF_SIGNATURE_INVALID"

STATUS_VERIFIED = "verified"
STATUS_INVALID = "invalid"
STATUS_UNSIGNED = "unsigned"
STATUS_UNCONFIGURED = "unconfigured"


@dataclass(frozen=True)
class HandoffSignatureVerification:
    """What a verification found: a ``status``, and an error for a signature that is missing or wrong."""

    status: str
    error_code: str | None = None
    message: str | None = None
    details: dict[str, Any] | None = None


def canonical_handoff_payload(handoff: dict[str, Any]) -> bytes:
    """Return the deterministic byte payload covered by the HMAC."""
    values = {field: handoff.get(field, "") if isinstance(handoff.get(field), str) else "" for field in HANDOFF_FIELDS}
    return json.dumps(values, ensure_ascii=True, separators=(",", ":"), sort_keys=False).encode("utf-8")


def sign_handoff(handoff: dict[str, Any], secret: str) -> str:
    """The HMAC-SHA256 signature of ``task_id``, ``requested_by`` and ``chain_run_id``.

    Covers no other field. One of the three that is missing or not text counts as empty, so a number there is not
    covered either. Does not refuse an empty secret.
    """
    digest = hmac.new(secret.encode("utf-8"), canonical_handoff_payload(handoff), hashlib.sha256).hexdigest()
    return f"{SIGNATURE_PREFIX}{digest}"


def signature_details(status: str, *, signature_present: bool, configured: bool) -> dict[str, Any]:
    """The three fields that a verification returns as its ``details``. Checks nothing."""
    return {
        "handoff_signature_status": status,
        "handoff_signature_configured": configured,
        "handoff_signature_present": signature_present,
    }


def verify_handoff_signature(
    handoff: dict[str, Any] | None,
    signature: str | None,
    secret: str | None,
) -> HandoffSignatureVerification:
    """Compare a signature with the one that ``sign_handoff`` gives for the same handoff and secret.

    The ``status`` is ``verified``, ``invalid``, ``unsigned`` without a signature, or ``unconfigured`` without a
    handoff or a secret. Says nothing about what ``sign_handoff`` does not cover or about who holds the secret, and
    accepts an empty one. Raises ``TypeError`` for a signature with characters outside ASCII and ``ValueError`` for a
    secret with an unpaired surrogate.
    """
    if not handoff:
        return HandoffSignatureVerification(
            STATUS_UNCONFIGURED,
            details=signature_details(STATUS_UNCONFIGURED, signature_present=bool(signature), configured=bool(secret)),
        )
    if secret is None:
        return HandoffSignatureVerification(
            STATUS_UNCONFIGURED,
            details=signature_details(STATUS_UNCONFIGURED, signature_present=bool(signature), configured=False),
        )
    if not signature:
        return HandoffSignatureVerification(
            STATUS_UNSIGNED,
            error_code=HANDOFF_SIGNATURE_INVALID,
            message="Handoff signature verification failed.",
            details=signature_details(STATUS_UNSIGNED, signature_present=False, configured=True),
        )

    expected = sign_handoff(handoff, secret)
    status = STATUS_VERIFIED if hmac.compare_digest(signature, expected) else STATUS_INVALID
    if status == STATUS_VERIFIED:
        return HandoffSignatureVerification(
            status,
            details=signature_details(status, signature_present=True, configured=True),
        )
    return HandoffSignatureVerification(
        status,
        error_code=HANDOFF_SIGNATURE_INVALID,
        message="Handoff signature verification failed.",
        details=signature_details(status, signature_present=True, configured=True),
    )
