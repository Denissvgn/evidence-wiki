#!/usr/bin/env python3
"""Sign and verify workspace handoff correlation blocks."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import _core_signatures

ENV_SECRET_NAME = "EVIDENCE_WIKI_HANDOFF_SECRET"  # noqa: S105 - environment variable name, not a secret
SIDECAR_SECRET_NAME = ".research-handoff-secret"  # noqa: S105 - sidecar filename, not a secret

# The signing and verification code lives in the portable core; each name is bound
# by assignment so it remains a name this stem defines for its callers.
HANDOFF_FIELDS = _core_signatures.HANDOFF_FIELDS
SIGNATURE_PREFIX = _core_signatures.SIGNATURE_PREFIX
HANDOFF_SIGNATURE_INVALID = _core_signatures.HANDOFF_SIGNATURE_INVALID
STATUS_VERIFIED = _core_signatures.STATUS_VERIFIED
STATUS_INVALID = _core_signatures.STATUS_INVALID
STATUS_UNSIGNED = _core_signatures.STATUS_UNSIGNED
STATUS_UNCONFIGURED = _core_signatures.STATUS_UNCONFIGURED
HandoffSignatureVerification = _core_signatures.HandoffSignatureVerification
canonical_handoff_payload = _core_signatures.canonical_handoff_payload
sign_handoff = _core_signatures.sign_handoff
signature_details = _core_signatures.signature_details
verify_handoff_signature = _core_signatures.verify_handoff_signature


def handoff_secret(project_root: Path) -> str | None:
    """Return the configured handoff secret, preferring the environment."""
    env_value = os.environ.get(ENV_SECRET_NAME)
    if env_value is not None:
        stripped = env_value.strip()
        return stripped or None

    sidecar = project_root / SIDECAR_SECRET_NAME
    if not sidecar.is_file():
        return None
    stripped = sidecar.read_text(encoding="utf-8").strip()
    return stripped or None


def project_handoff_verification(project_root: Path, project: dict[str, Any]) -> HandoffSignatureVerification:
    handoff = project.get("handoff") if isinstance(project.get("handoff"), dict) else None
    signature = project.get("handoff_signature") if isinstance(project.get("handoff_signature"), str) else None
    return verify_handoff_signature(handoff, signature, handoff_secret(project_root))
