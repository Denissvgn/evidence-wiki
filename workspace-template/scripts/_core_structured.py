#!/usr/bin/env python3
"""RFC 6901 pointer resolution and scalar rendering for structured-view anchors."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

RESULT_ANCHOR_POINTER_NOT_FOUND = "anchor_pointer_not_found"

# Internal pointer-walk failure kinds.  ``PointerResolution.result`` remains the
# public anchor result (``RESULT_ANCHOR_POINTER_NOT_FOUND`` among them); these additive
# values let internal consumers distinguish a genuinely absent object member from
# malformed or otherwise unresolvable traversal without parsing the human-readable
# ``detail`` string.
POINTER_FAILURE_INVALID_POINTER = "invalid_pointer"
POINTER_FAILURE_INVALID_ESCAPE = "invalid_escape"
POINTER_FAILURE_MISSING_MEMBER = "missing_mapping_member"
POINTER_FAILURE_INVALID_INDEX = "invalid_array_index"
POINTER_FAILURE_INDEX_OUT_OF_RANGE = "array_index_out_of_range"
POINTER_FAILURE_NON_CONTAINER = "non_container_traversal"
PointerFailureKind = Literal[
    "invalid_pointer",
    "invalid_escape",
    "missing_mapping_member",
    "invalid_array_index",
    "array_index_out_of_range",
    "non_container_traversal",
]

# A plain decimal literal, deliberately narrower than what `Decimal` itself parses.
_DECIMAL_LITERAL_RE = re.compile(r"^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$")
# RFC 6901 array steps are decimal indices with no leading zeros; `-` (the append
# token) and signed forms have no referent and are rejected with them.
_ARRAY_INDEX_RE = re.compile(r"^(?:0|[1-9][0-9]*)$")
# In a reference token `~` is legal only as `~0` or `~1`; anything else is malformed.
_INVALID_ESCAPE_RE = re.compile(r"~(?![01])")

_JSON_TYPE_NAMES = {
    dict: "object",
    list: "array",
    str: "string",
    bool: "boolean",
    int: "number",
    float: "number",
    type(None): "null",
}


@dataclass(frozen=True)
class PointerResolution:
    """A pointer that reached a value, or the reason it reached none.

    ``pointer`` is always the normalized form of what was asked for, so a report can
    echo the pointer that was actually walked rather than the author's shorthand.
    ``value`` is meaningful only when ``ok``: ``None`` is itself a resolvable value.
    Failure metadata is additive and internal-facing: it identifies the failed token
    and container without changing the public anchor result or human detail.
    ``traversed_array`` remains true after any successful array step, including when a
    later mapping step is where the walk ultimately fails.
    """

    ok: bool
    pointer: str
    value: Any = None
    result: str | None = None
    detail: str | None = None
    failure_kind: PointerFailureKind | None = None
    failed_token_index: int | None = None
    container_path: str | None = None
    container_kind: str | None = None
    traversed_array: bool = False


def _json_type_name(value: Any) -> str:
    """Name a value the way the JSON document that carried it would."""
    return _JSON_TYPE_NAMES.get(type(value), type(value).__name__)


def normalize_pointer(pointer: Any) -> str:
    """The RFC 6901 form of an author's pointer.

    The leading ``/`` is optional because the CR's own example writes
    ``supplier_quote/price``; it is prepended when absent. The empty pointer is left
    empty: under the RFC it refers to the whole document, while ``/`` refers to the
    member whose key is the empty string, so the two must not be conflated.
    """
    text = pointer if isinstance(pointer, str) else ""
    if text == "" or text.startswith("/"):
        return text
    return "/" + text


def unescape_token(token: str) -> str | None:
    """Decode one reference token, or ``None`` when its ``~`` escaping is invalid.

    ``~1`` becomes ``/`` before ``~0`` becomes ``~``. The reverse order would decode
    ``~01`` to ``/`` instead of the literal ``~1`` the RFC requires, which is the
    classic way to build a pointer that silently addresses the wrong field.
    """
    if _INVALID_ESCAPE_RE.search(token) is not None:
        return None
    return token.replace("~1", "/").replace("~0", "~")


def is_array_index_token(token: str) -> bool:
    """Whether one decoded reference token could address an array member.

    Published rather than re-spelled by each caller: a second copy of "what an array
    step looks like" is a second place to drift from the walk in
    :func:`resolve_pointer`, and a reporter that disagreed with the walk would name the
    wrong pointers. A token this accepts is still an ordinary mapping key whenever the
    document carries it as one; only the container the walk actually reaches decides.
    """
    return _ARRAY_INDEX_RE.fullmatch(token) is not None


def _pointer_prefix(tokens: list[str], depth: int) -> str:
    """How far the walk got, named the way the pointer named it."""
    if depth == 0:
        return "the document root"
    return "/" + "/".join(tokens[:depth])


def _pointer_not_found(
    pointer: str,
    detail: str,
    *,
    failure_kind: PointerFailureKind,
    failed_token_index: int | None,
    container_path: str | None,
    container_kind: str | None,
    traversed_array: bool,
) -> PointerResolution:
    return PointerResolution(
        ok=False,
        pointer=pointer,
        result=RESULT_ANCHOR_POINTER_NOT_FOUND,
        detail=detail,
        failure_kind=failure_kind,
        failed_token_index=failed_token_index,
        container_path=container_path,
        container_kind=container_kind,
        traversed_array=traversed_array,
    )


def resolve_pointer(obj: Any, pointer: str) -> PointerResolution:
    """Walk an RFC 6901 pointer into a parsed structured view.

    Object steps match a key exactly: no case folding, no prefix or fuzzy matching. An
    anchor is a *reference*, and a reference that can select a neighbouring field is the
    coincidental-match failure anchors exist to remove. Array steps are decimal indices
    only, so ``01``, ``+1``, ``-1`` and the RFC's ``-`` append token — which by
    definition has no referent — are all rejected rather than guessed at.
    """
    normalized = normalize_pointer(pointer)
    if not isinstance(pointer, str):
        # Entry parsing rejects a non-string pointer outright; reaching here means a
        # caller skipped it. Say so rather than silently reading it as the root pointer.
        return _pointer_not_found(
            normalized,
            f"A pointer must be a string; got a {_json_type_name(pointer)}.",
            failure_kind=POINTER_FAILURE_INVALID_POINTER,
            failed_token_index=None,
            container_path=None,
            container_kind=_json_type_name(obj),
            traversed_array=False,
        )
    if normalized == "":
        return PointerResolution(ok=True, pointer=normalized, value=obj)
    tokens = normalized.split("/")[1:]
    current = obj
    traversed_array = False
    for depth, raw_token in enumerate(tokens):
        token = unescape_token(raw_token)
        location = _pointer_prefix(tokens, depth)
        if token is None:
            return _pointer_not_found(
                normalized,
                f"Reference token {raw_token!r} is not valid RFC 6901 escaping: "
                "inside a token, ~ is written ~0 and / is written ~1.",
                failure_kind=POINTER_FAILURE_INVALID_ESCAPE,
                failed_token_index=depth,
                container_path=location,
                container_kind=_json_type_name(current),
                traversed_array=traversed_array,
            )
        if isinstance(current, dict):
            if token not in current:
                return _pointer_not_found(
                    normalized,
                    f"The structured view has no key {token!r} at {location}.",
                    failure_kind=POINTER_FAILURE_MISSING_MEMBER,
                    failed_token_index=depth,
                    container_path=location,
                    container_kind="object",
                    traversed_array=traversed_array,
                )
            current = current[token]
            continue
        if isinstance(current, list):
            traversed_array = True
            if not is_array_index_token(token):
                return _pointer_not_found(
                    normalized,
                    f"{location} is a JSON array, so step {token!r} must be a decimal index "
                    "without a sign or leading zeros.",
                    failure_kind=POINTER_FAILURE_INVALID_INDEX,
                    failed_token_index=depth,
                    container_path=location,
                    container_kind="array",
                    traversed_array=traversed_array,
                )
            index = int(token)
            if index >= len(current):
                return _pointer_not_found(
                    normalized,
                    f"{location} is a JSON array of {len(current)} entries, so index {index} has no referent.",
                    failure_kind=POINTER_FAILURE_INDEX_OUT_OF_RANGE,
                    failed_token_index=depth,
                    container_path=location,
                    container_kind="array",
                    traversed_array=traversed_array,
                )
            current = current[index]
            continue
        return _pointer_not_found(
            normalized,
            f"{location} resolves to a JSON {_json_type_name(current)}, "
            f"so step {token!r} has nothing to resolve against.",
            failure_kind=POINTER_FAILURE_NON_CONTAINER,
            failed_token_index=depth,
            container_path=location,
            container_kind=_json_type_name(current),
            traversed_array=traversed_array,
        )
    return PointerResolution(
        ok=True,
        pointer=normalized,
        value=current,
        traversed_array=traversed_array,
    )


def is_scalar(value: Any) -> bool:
    """True for the JSON values an anchor may cite: string, number, boolean, null."""
    return value is None or isinstance(value, (str, int, float, bool))


def canonical_scalar(value: Any) -> str | None:
    """Canonical rendering of a scalar, or ``None`` when the value is not one.

    ``bool`` is tested before the number branch deliberately: Python makes ``bool`` a
    subclass of ``int``, so a number-first branch renders ``True`` as ``"1"`` and would
    let an anchor expecting the number one match a boolean field.
    """
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, (int, float, str)):
        return str(value)
    return None


def parse_decimal(text: Any) -> Decimal | None:
    """Read a plain decimal literal, or ``None`` when the text is not one.

    The literal gate is narrower than ``Decimal``'s own parser, which also accepts
    ``NaN``, ``sNaN``, ``Infinity`` and ``_`` digit grouping. None of those is a value a
    source record states, and admitting them would let an anchor claim to have compared
    something the evidence never said. ``Decimal("NaN") == Decimal("NaN")`` is already
    false, so this changes no verdict — it just refuses to depend on that accident.
    """
    if not isinstance(text, str):
        return None
    candidate = text.strip()
    if _DECIMAL_LITERAL_RE.fullmatch(candidate) is None:
        return None
    try:
        value = Decimal(candidate)
    except InvalidOperation:  # pragma: no cover - the literal gate already excludes these
        return None
    return value if value.is_finite() else None
