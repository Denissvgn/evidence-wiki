#!/usr/bin/env python3
"""Bounded, inert filing and price deliveries with exact decimal observations."""

from __future__ import annotations

import hashlib
from decimal import InvalidOperation  # noqa: F401 -- stays importable from this stem
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfoNotFoundError  # noqa: F401 -- stays importable from this stem

import _core_bounds
import _core_market
import _core_records
from _core_bounds import (  # noqa: F401 -- also read via this stem
    EvidenceInvalid,
    bounded_list,
    digest,
    exact_object,
    name,
    timestamp,
)
from _normalized_contract import safe_source_id
from _record_artifacts import capture_artifacts
from _workspace_module_loader import load_workspace_module

PROFILE = _core_records.MARKET_PROFILE
SCHEMA = _core_market.SCHEMA
RECORD = _core_market.RECORD
MAX_PAGES = _core_market.MAX_PAGES
MAX_OBSERVATIONS = _core_market.MAX_OBSERVATIONS
MAX_LISTINGS = _core_market.MAX_LISTINGS
ROUTES = _core_market.ROUTES

require = _core_bounds.require
profile_for = _core_records.market_profile_for
profile_description = _core_market.profile_description
text = _core_market.text
day = _core_market.day
decimal = _core_market.decimal
provider_document = _core_market.provider_document
reference = _core_market.reference
listings = _core_market.listings
scope = _core_market.scope
filing_observations = _core_market.filing_observations
price_observations = _core_market.price_observations
validate_closure = _core_market.validate_closure
scalar_bytes = _core_market.scalar_bytes
validate_captured = _core_market.validate_captured
qualify_cutoff = _core_market.qualify_cutoff


def inspect_market(root: Path, config: dict[str, Any], record: dict[str, Any]) -> dict[str, Any]:
    try:
        require(profile_for(record) is not None, "market_profile_not_selected")
        usage = load_workspace_module(Path(__file__).resolve().parent, "_usage_gate")
        files = usage.original_artifacts(root, config, record)
        if files is None:
            files = capture_artifacts(root, f"sources/evidence/{safe_source_id(record['id'])}")
        return validate_closure(record["id"], files)
    except EvidenceInvalid as exc:
        reason = str(exc)
    except (OSError, KeyError, ValueError, TypeError, AttributeError, RecursionError):
        reason = "invalid_market_evidence"
    return {"schema_version": "market-evidence-validation/v1", "profile": PROFILE, "source_id": record.get("id"),
            "valid": False, "reason": reason, "authority": "not_evaluated"}


def normalized_issues(root: Path | None, config: dict[str, Any], record: dict[str, Any], normalized: dict[str, Any]) -> list[str]:
    try:
        if profile_for(record, normalized) is None:
            return []
    except EvidenceInvalid as exc:
        return [str(exc)]
    if root is None:
        return ["market_original_context_required"]
    report = inspect_market(root, config, record)
    if report != normalized.get("market_evidence"):
        return ["market_normalized_binding_mismatch"]
    if not report["valid"]:
        return [report["reason"]]
    rendered = scalar_bytes(report)
    structured = normalized.get("structured_view")
    if not isinstance(structured, dict) or structured.get("content_hash") != "sha256:" + hashlib.sha256(rendered).hexdigest():
        return ["market_structured_binding_mismatch"]
    return []


def consumer_issues(root: Path | None, config: dict[str, Any], record: dict[str, Any], normalized: dict[str, Any]) -> list[str]:
    issues = normalized_issues(root, config, record, normalized)
    if issues:
        return issues
    if normalized.get("market_evidence") is None:
        return []
    usage = load_workspace_module(Path(__file__).resolve().parent, "_usage_gate")
    if not usage.configured(config):
        return ["usage_authority_required"]
    return list(normalized["market_evidence"]["completeness"]["gaps"])
