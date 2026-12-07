#!/usr/bin/env python3
"""The canonical JSON byte profile and the domain-separated content identifiers built on it.

``canonical_bytes`` encodes a JSON value with sorted keys, no insignificant whitespace, unescaped
non-ASCII text, no NaN or infinity, and one trailing newline, as UTF-8. ``content_id`` is
``sha256:`` and the SHA-256 hex digest of the domain's UTF-8 bytes, a NUL byte and those canonical
bytes. Both depend only on the value, never on the machine, environment or clock.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_bytes(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def content_id(domain: str, value: Any) -> str:
    return "sha256:" + hashlib.sha256(domain.encode("utf-8") + b"\x00" + canonical_bytes(value)).hexdigest()
