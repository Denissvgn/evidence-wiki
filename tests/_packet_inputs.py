"""Qualified-context packets for the conformance cases, read from ``tests/fixtures/qualified-context-packets``.

The packets are conformance documents of the published llm-wiki-engine validator, copied from its
distribution's own cases (their origin and licence are recorded in ``fixture-provenance.yml``). A cases
file asks for one by name and gets the bytes the validator reads: the document as compact JSON with
sorted keys and one line feed. Nothing here validates a packet.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

FILE = Path(__file__).resolve().parent / "fixtures" / "qualified-context-packets" / "packets.json"


@cache
def _packets() -> dict:
    return json.loads(FILE.read_text(encoding="utf-8"))["packets"]


def names() -> list[str]:
    return sorted(_packets())


def document(name: str) -> dict:
    """A fresh copy of the packet's document, for a case that edits it."""
    return json.loads(json.dumps(_packets()[name]["document"]))


def encode(value: dict) -> bytes:
    """The canonical bytes of a packet document, as the engine writes and reads them."""
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


def packet(name: str) -> bytes:
    return encode(_packets()[name]["document"])
