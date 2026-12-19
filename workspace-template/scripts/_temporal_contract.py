#!/usr/bin/env python3
"""Opt-in source clocks and independently authenticated public availability."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import _core_bounds
import _core_temporal
from _core_bounds import (  # noqa: F401 -- also read via this stem
    EvidenceInvalid,
    bounded_list,
    digest,
    exact_object,
    name,
    timestamp,
)
from _evidence_authority import verify_attestation

SOURCE_SCHEMA = _core_temporal.SOURCE_SCHEMA
AVAILABILITY_SCHEMA = _core_temporal.AVAILABILITY_SCHEMA
REQUEST_SCHEMA = _core_temporal.REQUEST_SCHEMA
RESULT_SCHEMA = "evidence-temporal-result/v1"
MODES = _core_temporal.MODES
BOUNDS = _core_temporal.BOUNDS

require = _core_bounds.require
claim = _core_temporal.claim
interval = _core_temporal.interval
source_times = _core_temporal.source_times
availability_receipt = _core_temporal.availability_receipt
request_document = _core_temporal.request_document
qualify_time = _core_temporal.qualify_time


def authenticate_availability(body: dict[str, Any], record: dict[str, Any], trust: dict[str, Any], now: datetime) -> dict[str, Any]:
    """Only an independently controlled host-selected availability principal can qualify public time."""
    payload = availability_receipt(body, record)
    authentication = verify_attestation(body["receipt"], "availability", trust, now)
    require(authentication["authenticated"], authentication["reason"])
    supplier = trust["policy"]["principals"].get(payload["asserting_principal"])
    require(supplier is not None and supplier["controller"] != authentication["controller"], "availability_verifier_not_independent")
    require(timestamp(payload["available_at"]) <= timestamp(authentication["issued_at"]), "availability_receipt_precedes_publication")
    return authentication
