#!/usr/bin/env python3
"""Structured-view sidecars: pointer resolution and canonical equality for grounding anchors.

Grounding by quote proves a record contains a sentence. For structured evidence — a JSON
price series, a CSV price history — that is provenance without relevance: a containment
check is satisfied by any line of the cited section, whatever value the claim asserts.
Anchor-form grounding closes that gap by naming one field and one value::

    grounding:
      - claim: "Current supplier price is 23.99 EUR"
        source_id: data--keepa--b0abc123
        anchor:
          pointer: "supplier_quote/price"
          expected: "23.99 EUR"

Anchors resolve against the **structured-view sidecar** — ``sources/normalized/<safe
source id>.structured.json``, the complete uncapped JSON rendering the normalizer emits
beside the ``.md`` record and binds to it through the record's ``structured_view: {path,
content_hash}`` frontmatter block. Resolving there rather than against the raw payload
keeps pointers facet-shaped instead of provider-payload-shaped, and keeps this module
format-free: it always reads exactly one JSON object, whatever the source kind was.

Three deterministic steps decide an anchor: load the sidecar under its hash binding,
resolve an RFC 6901 pointer to one value, and compare that value with ``expected`` by
canonical **equality** — never containment, which is the weakness anchors exist to
remove. This module owns the first step and asks the portable core for the other two,
so a caller that already holds the parsed document reaches the same verdict.

Failures are returned as typed results rather than raised. Each maps to one stable
per-entry ``result`` in the verifier's report, because a bad anchor is a finding about
one grounding entry, not a failure of the run that found it.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))
import _core_structured
from _workspace_module_loader import load_workspace_module

# `_normalized_contract` does not import this module, so binding it at import time is
# safe and keeps the filesystem-safe id rule in exactly one place: a sidecar that did
# not sit beside its record under the same safe id could not be found by source id.
_normalized_contract = load_workspace_module(_SCRIPT_DIR, "_normalized_contract")
safe_source_id = _normalized_contract.safe_source_id

# Per-entry verification results. These strings are machine-readable API — hosts switch
# on them — so they are never renamed, only added to.
RESULT_STRUCTURED_VIEW_MISSING = "structured_view_missing"
RESULT_STRUCTURED_VIEW_CORRUPT = "structured_view_corrupt"

# Pointer resolution, scalar rendering and the equality check live in the portable core;
# each name is bound by assignment so it remains a name this module defines for its callers.
RESULT_ANCHOR_POINTER_NOT_FOUND = _core_structured.RESULT_ANCHOR_POINTER_NOT_FOUND
RESULT_ANCHOR_TARGET_NOT_SCALAR = _core_structured.RESULT_ANCHOR_TARGET_NOT_SCALAR
RESULT_ANCHOR_VALUE_MISMATCH = _core_structured.RESULT_ANCHOR_VALUE_MISMATCH
POINTER_FAILURE_INVALID_POINTER = _core_structured.POINTER_FAILURE_INVALID_POINTER
POINTER_FAILURE_INVALID_ESCAPE = _core_structured.POINTER_FAILURE_INVALID_ESCAPE
POINTER_FAILURE_MISSING_MEMBER = _core_structured.POINTER_FAILURE_MISSING_MEMBER
POINTER_FAILURE_INVALID_INDEX = _core_structured.POINTER_FAILURE_INVALID_INDEX
POINTER_FAILURE_INDEX_OUT_OF_RANGE = _core_structured.POINTER_FAILURE_INDEX_OUT_OF_RANGE
POINTER_FAILURE_NON_CONTAINER = _core_structured.POINTER_FAILURE_NON_CONTAINER
PointerFailureKind = _core_structured.PointerFailureKind
PointerResolution = _core_structured.PointerResolution
_json_type_name = _core_structured._json_type_name
normalize_pointer = _core_structured.normalize_pointer
unescape_token = _core_structured.unescape_token
is_array_index_token = _core_structured.is_array_index_token
resolve_pointer = _core_structured.resolve_pointer
is_scalar = _core_structured.is_scalar
canonical_scalar = _core_structured.canonical_scalar
parse_decimal = _core_structured.parse_decimal
expected_matches = _core_structured.expected_matches


ANCHOR_RESULTS = (
    RESULT_STRUCTURED_VIEW_MISSING,
    RESULT_STRUCTURED_VIEW_CORRUPT,
    RESULT_ANCHOR_POINTER_NOT_FOUND,
    RESULT_ANCHOR_TARGET_NOT_SCALAR,
    RESULT_ANCHOR_VALUE_MISMATCH,
)

STRUCTURED_VIEW_FIELD = "structured_view"
SIDECAR_SUFFIX = ".structured.json"
# Bound from the contract, not restated: it owns the digest format a binding is written
# in, and a second copy here is a second place for the writer's idea of a valid digest to
# drift from the reader's.
CONTENT_HASH_RE = _normalized_contract.CONTENT_HASH_RE


@dataclass(frozen=True)
class SidecarLoad:
    """A structured view that loaded, or the reason it did not."""

    ok: bool
    result: str | None = None
    detail: str | None = None
    document: dict[str, Any] | None = None


@dataclass(frozen=True)
class AnchorResolution:
    """The whole verdict on one anchor: load, resolve, compare.

    ``result`` is one of the module's ``RESULT_*`` constants when ``ok`` is false and
    ``None`` when it is true. ``detail`` is written for a human and is populated on
    every path, so a caller can use it as its report message either way. ``pointer``
    carries the normalized pointer; ``resolved`` the canonical rendering of the target,
    when one was reached.
    """

    ok: bool
    result: str | None = None
    detail: str | None = None
    pointer: str | None = None
    resolved: str | None = None


# Same reason as `CONTENT_HASH_RE`: the contract computes the digest a record binds, and
# this module verifies it, so both have to be the same line of code.
content_hash = _normalized_contract.content_hash


def sidecar_path(normalized_root: Path, source_id: str) -> Path:
    """Where the structured view for ``source_id`` must live to be resolvable by id."""
    return normalized_root / f"{safe_source_id(source_id)}{SIDECAR_SUFFIX}"


def structured_view_binding(frontmatter: Any) -> tuple[str, str] | None:
    """The record's declared ``(path, content_hash)`` binding, or ``None`` when it declares none.

    A record that declares nothing and a record that declares a malformed block are the
    same case for a reader: neither offers a structured view to resolve against. Whether
    a malformed declaration is *also* a contract violation is `_normalized_contract`'s
    question, reported by `normalize_verify.py`, not this reader's.
    """
    if not isinstance(frontmatter, dict):
        return None
    block = frontmatter.get(STRUCTURED_VIEW_FIELD)
    if not isinstance(block, dict):
        return None
    declared_path = block.get("path")
    declared_hash = block.get("content_hash")
    if not isinstance(declared_path, str) or not declared_path.strip():
        return None
    if not isinstance(declared_hash, str) or not declared_hash.strip():
        return None
    return declared_path.strip(), declared_hash.strip()


def load_sidecar(frontmatter: dict[str, Any], path: Path) -> SidecarLoad:
    """Read the structured view bound to a normalized record, or say why it cannot be trusted.

    Checks run in the order a reader would ask them, each with its own reason: is a view
    declared at all, is the file there, do its bytes match the digest the record binds
    them to, and is what it holds exactly one JSON object. The hash check is what makes
    an anchor's evidence the record's own — without it the sidecar is an unattested file
    that happens to sit next to one.

    The caller chooses which file to read (normally `sidecar_path`); agreement between
    that location and the declared ``path`` is a contract question `normalize_verify.py`
    answers over the whole workspace, not a per-anchor one.
    """
    binding = structured_view_binding(frontmatter)
    if binding is None:
        return SidecarLoad(
            False,
            RESULT_STRUCTURED_VIEW_MISSING,
            "The normalized record declares no structured_view block with a path and a content_hash, "
            "so it carries no structured view an anchor can resolve against.",
        )
    declared_path, declared_hash = binding
    if not path.is_file():
        return SidecarLoad(
            False,
            RESULT_STRUCTURED_VIEW_MISSING,
            f"The record declares a structured view at {declared_path}, "
            "but no sidecar file is present at the record's structured-view location.",
        )
    if CONTENT_HASH_RE.fullmatch(declared_hash) is None:
        return SidecarLoad(
            False,
            RESULT_STRUCTURED_VIEW_CORRUPT,
            "The record's structured_view.content_hash is not a sha256:<64 lowercase hex digits> "
            f"digest: {declared_hash!r}.",
        )
    try:
        data = path.read_bytes()
    except OSError as exc:
        return SidecarLoad(
            False,
            RESULT_STRUCTURED_VIEW_CORRUPT,
            f"The structured view at {declared_path} could not be read: {exc.strerror or exc}.",
        )
    actual_hash = content_hash(data)
    if actual_hash != declared_hash:
        return SidecarLoad(
            False,
            RESULT_STRUCTURED_VIEW_CORRUPT,
            f"The structured view at {declared_path} hashes to {actual_hash}, "
            f"not the {declared_hash} its record binds it to.",
        )
    try:
        document = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return SidecarLoad(
            False,
            RESULT_STRUCTURED_VIEW_CORRUPT,
            f"The structured view at {declared_path} is not valid UTF-8 JSON: {exc}.",
        )
    if not isinstance(document, dict):
        return SidecarLoad(
            False,
            RESULT_STRUCTURED_VIEW_CORRUPT,
            f"The structured view at {declared_path} must hold exactly one JSON object; "
            f"it holds a JSON {_json_type_name(document)}.",
        )
    return SidecarLoad(True, document=document)


def resolve_anchor(
    frontmatter: dict[str, Any],
    sidecar: Path,
    pointer: str,
    expected: Any,
    *,
    loaded: SidecarLoad | None = None,
) -> AnchorResolution:
    """Decide one anchor end to end: load the structured view, resolve, compare.

    Returns the first failure, so a report names the earliest thing that was wrong
    rather than a symptom of it, or ``ok=True`` when the pointer reached a scalar equal
    to ``expected``.

    ``loaded`` lets a caller supply a sidecar this function would otherwise read itself.
    Reading and hashing are per *source*, not per claim, so a verifier checking several
    anchors against one record can bind the file once and pass the same result in — the
    binding is enforced exactly as strictly either way, just not re-enforced per entry.
    The parameter is named ``sidecar`` rather than ``sidecar_path`` because this module
    also exports a ``sidecar_path()`` function, which the old name shadowed.
    """
    normalized_pointer = normalize_pointer(pointer)
    if loaded is None:
        loaded = load_sidecar(frontmatter, sidecar)
    if not loaded.ok:
        return AnchorResolution(False, loaded.result, loaded.detail, normalized_pointer, None)
    # The verdict on a loaded document is the core's, so a workspace and a caller holding
    # only the parsed document read the same reasons.
    verdict = _core_structured.verify_anchor(loaded.document, pointer, expected)
    ok = verdict["result"] == _core_structured.RESULT_VERIFIED
    return AnchorResolution(
        ok,
        None if ok else verdict["result"],
        verdict["message"],
        verdict["pointer"],
        verdict["resolved"],
    )
