#!/usr/bin/env python3
"""RFC 6901 pointer resolution, scalar rendering and the verdict on one structured-view anchor."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Context, Decimal, InvalidOperation
from typing import Any, Literal

import _core_quotes

RESULT_VERIFIED = _core_quotes.RESULT_VERIFIED
RESULT_ANCHOR_POINTER_NOT_FOUND = "anchor_pointer_not_found"
RESULT_ANCHOR_TARGET_NOT_SCALAR = "anchor_target_not_scalar"
RESULT_ANCHOR_VALUE_MISMATCH = "anchor_value_mismatch"

# One remediation for each way an anchor can fail once its structured view is in hand,
# naming the edit that would fix that entry.
ANCHOR_VERDICT_REMEDIATION = {
    RESULT_ANCHOR_POINTER_NOT_FOUND: (
        "Correct the pointer to name a field the record's structured view actually carries; "
        "do not point at a field the evidence would have to grow."
    ),
    RESULT_ANCHOR_TARGET_NOT_SCALAR: (
        "Extend the pointer to the single field being claimed; an anchor cites one scalar "
        "value, never a subtree that merely contains it."
    ),
    RESULT_ANCHOR_VALUE_MISMATCH: (
        "Correct the expected value to what the cited field states, or anchor the claim to "
        "the field that carries it; never restate a value the evidence does not."
    ),
}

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
    Decimal: "number",
    type(None): "null",
}
# How a ``Decimal`` is written, whatever the caller's own context is.
_WRITTEN = Context(capitals=1)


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

    The leading ``/`` is optional, so that ``supplier_quote/price`` is accepted; it is
    prepended when absent. The empty pointer is left empty: under the RFC it refers to
    the whole document, while ``/`` refers to the member whose key is the empty string,
    so the two must not be conflated.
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
    """True for the JSON values an anchor may cite: string, number, boolean, null.

    A number may be a ``Decimal``, as ``json.loads(text, parse_float=Decimal)`` gives it.
    """
    return value is None or isinstance(value, (str, int, float, bool, Decimal))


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
    if isinstance(value, Decimal):
        return _WRITTEN.to_sci_string(value)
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


def _normalize_text(value: str) -> str:
    """Fold a string with the codebase's one deterministic text normalization."""
    return _core_quotes.normalize_quote_text(value)


def _decimal_matches(target: int | float | Decimal, expected_text: str) -> bool:
    expected_decimal = parse_decimal(expected_text)
    if expected_decimal is None:
        return False
    try:
        # `Decimal(str(target))`, never `Decimal(target)`: the float constructor would
        # compare against 0.1's full binary expansion rather than the 0.1 the record
        # says and every reader sees.
        target_decimal = target if isinstance(target, Decimal) else Decimal(str(target))
    except InvalidOperation:
        return False
    if not target_decimal.is_finite():
        # `json.loads` accepts JavaScript's `NaN`/`Infinity` extensions, so a non-finite
        # target can reach here from a real file. No expected value equals it.
        return False
    return target_decimal == expected_decimal


def expected_matches(target: Any, expected: Any) -> bool:
    """Whether a resolved target equals an anchor's ``expected``, after canonicalization.

    Equality, never containment. The rule is chosen by the *target*'s type, because the
    target is the evidence and ``expected`` is the assertion about it:

    - string → both sides through the codebase's one text normalization (NFKC, quote and
      dash folding, whitespace collapse, case folding), so a curly apostrophe in a
      record does not defeat a plain one in a claim;
    - number → both sides as ``Decimal``, so ``23.99``, ``"23.99"`` and ``"23.990"``
      agree while ``"23.99 EUR"`` correctly does not;
    - boolean / null → ``expected`` must canonicalize to ``true``, ``false`` or ``null``.

    A non-scalar target never matches; callers report it as its own result, since "the
    pointer cites a subtree" and "the value differs" are different mistakes.
    """
    target_canonical = canonical_scalar(target)
    if target_canonical is None:
        return False
    expected_text = canonical_scalar(expected)
    if expected_text is None:
        return False
    if isinstance(target, bool) or target is None:
        return expected_text.strip().casefold() == target_canonical
    if isinstance(target, (int, float, Decimal)):
        return _decimal_matches(target, expected_text)
    return _normalize_text(target) == _normalize_text(expected_text)


def verify_anchor(document: Any, pointer: str, expected: Any) -> dict[str, Any]:
    """Decide whether ``pointer`` reaches a scalar in ``document`` that equals ``expected``.

    Pure: ``document`` is a structured view already parsed (a JSON object in a workspace), and
    nothing is read. Containment is never consulted; the cited field must equal the expected
    value by canonical equality, which is what separates an anchor from a quote.

    The verdict is ``result`` (``verified`` or one of the ``anchor_*`` strings) with the
    ``pointer`` that was walked (the normalized form of what was asked), ``resolved`` (the
    canonical rendering of the scalar reached, ``None`` when none was), ``message`` and
    ``remediation`` written for a person. It reports the first failure:

    - ``anchor_pointer_not_found``: the pointer is invalid or names nothing;
    - ``anchor_target_not_scalar``: it reaches an object or an array;
    - ``anchor_value_mismatch``: it reaches a scalar not equal to ``expected``.

    It does not bind the document to a record: a workspace first checks that the sidecar's
    bytes hash to the digest the record declares, and a document that arrives here has not been
    checked against anything.
    """
    resolution = resolve_pointer(document, pointer)
    if not resolution.ok:
        result = resolution.result
        resolved = None
        message = resolution.detail
    else:
        target = resolution.value
        resolved = canonical_scalar(target)
        if resolved is None:
            result = RESULT_ANCHOR_TARGET_NOT_SCALAR
            message = (
                f"Pointer {resolution.pointer} resolves to a JSON {_json_type_name(target)}; "
                "an anchor must cite one scalar field, not a subtree."
            )
        elif not expected_matches(target, expected):
            result = RESULT_ANCHOR_VALUE_MISMATCH
            expected_text = canonical_scalar(expected)
            if expected_text is None:
                message = (
                    f"Pointer {resolution.pointer} resolves to {resolved!r}, but the anchor's expected value "
                    f"is a JSON {_json_type_name(expected)}, which no scalar field can equal."
                )
            else:
                message = (
                    f"Pointer {resolution.pointer} resolves to {resolved!r}, "
                    f"which is not equal to the expected {expected_text!r}."
                )
        else:
            result = RESULT_VERIFIED
            message = (
                f"Pointer {resolution.pointer} resolves to {resolved!r} in the record's structured view, "
                "equal to the anchor's expected value."
            )
    if result == RESULT_VERIFIED:
        remediation = "No remediation required."
    else:
        remediation = ANCHOR_VERDICT_REMEDIATION[result]
    return {
        "result": result,
        "pointer": resolution.pointer,
        "resolved": resolved,
        "message": message,
        "remediation": remediation,
    }
