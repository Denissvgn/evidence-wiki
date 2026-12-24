#!/usr/bin/env python3
"""Bounded, content-free checks of identities, digests, times, objects and lists."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,255}$")


class EvidenceInvalid(ValueError):
    """A bounded, content-free reason that an evidence contract cannot be used."""


def require(condition: Any, reason: str) -> None:
    if not condition:
        raise EvidenceInvalid(reason)


def timestamp(value: Any) -> datetime:
    if not isinstance(value, str) or len(value) > 40 or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})", value
    ):
        raise EvidenceInvalid("timestamp_requires_explicit_timezone")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except (ValueError, OverflowError) as exc:  # in UTC a time can fall outside the years 1 to 9999
        raise EvidenceInvalid("invalid_timestamp") from exc


def name(value: Any) -> str:
    if not isinstance(value, str) or NAME_RE.fullmatch(value) is None:
        raise EvidenceInvalid("invalid_identity")
    return value


def digest(value: Any) -> str:
    if not isinstance(value, str) or DIGEST_RE.fullmatch(value) is None:
        raise EvidenceInvalid("invalid_digest")
    return value


def exact_object(value: Any, required: set[str], optional: set[str] = frozenset()) -> dict[str, Any]:
    if not isinstance(value, dict) or not required <= value.keys() or value.keys() - required - optional:
        raise EvidenceInvalid("invalid_object_fields")
    return value


def bounded_list(value: Any, *, maximum: int = 256, minimum: int = 0) -> list[Any]:
    if not isinstance(value, list) or not minimum <= len(value) <= maximum:
        raise EvidenceInvalid("invalid_list_bound")
    return value
