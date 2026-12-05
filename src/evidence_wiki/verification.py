"""Verification functions that need no workspace.

Each function here runs one function of the packaged workspace scripts on the
values it is given. None opens a workspace, and none reads a research
configuration, a manifest or a source from one. They are the same functions the
workspace tooling calls, so a host that checks quotes, anchors and normalized
records for itself gets the verdicts the workspace would reach.

Refusals arrive as the packaged function raises them, with two exceptions that
follow every other library operation: a refusal that carries an error envelope
becomes the matching :mod:`evidence_wiki.errors` exception, and a script exit
becomes a typed error rather than ending the process. Ordinary Python errors
from a bad argument, ``ValueError`` subclasses and their reason strings
included, are not translated.

Under an active :class:`~evidence_wiki.host_context.HostContext` each function
needs a grant of its own name (for example ``verification.quote_match``); no path
is scoped.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

from ._facades._base import call_seam
from ._script_host import load_packaged_script, shared_assets_root

# The first three names resolve on access (see ``__getattr__``), which the checker cannot see.
__all__ = [  # noqa: F822
    "ComputationInvalid",
    "Evaluator",
    "Value",
    "anchor_expected_matches",
    "expression_references",
    "quote_match",
    "resolve_pointer",
    "resolve_text_anchor",
    "split_record",
    "validate_document",
]

_QUOTES = "verify_quotes"
_STRUCTURED = "_structured_view"
_RECORDS = "_normalized_contract"
_EXPRESSIONS = "_computation_expression"

# Names of the expression module re-exported as they are, resolved on access.
_EXPRESSION_NAMES = frozenset({"ComputationInvalid", "Evaluator", "Value"})


def _packaged(stem: str) -> ModuleType:
    return load_packaged_script(shared_assets_root(), stem)


def _call(stem: str, seam: str, /, *args: Any, **kwargs: Any) -> Any:
    return call_seam(_packaged, stem, seam, *args, **kwargs)


def quote_match(text: str, quote: str) -> dict[str, Any]:
    """Find ``quote`` in ``text``.

    Returns ``{"match_type", "occurrence_count"}``. ``match_type`` is ``"exact"``,
    ``"normalized"`` (case, whitespace, dashes, quotation marks and Unicode
    compatibility forms folded) or ``"normalized_dehyphenated"`` (also joining
    words a line break split), or ``None`` with a count of zero when the quote
    is not there. The first kind that matches decides.
    """
    return _call(_QUOTES, "quote_match", text, quote)


def resolve_text_anchor(
    frontmatter: dict[str, Any],
    body: str,
    location_hint: str | None,
) -> tuple[str | None, dict[str, Any]]:
    """Select the part of a record a quote is claimed to be in.

    ``location_hint`` names the normalized title, a page marker (``page 3``,
    ``p. 3``) or a section heading of ``body``. Returns the selected text, or
    ``None`` when the hint matches nothing or more than one part, and a
    description ``{"type", "label", "status"}`` whose status is
    ``"not_requested"``, ``"matched"``, ``"not_found"`` or ``"ambiguous"``.
    With no hint the whole body is selected.
    """
    return _call(_QUOTES, "resolve_anchor", frontmatter, body, location_hint)


def resolve_pointer(obj: Any, pointer: str) -> Any:
    """Walk an RFC 6901 JSON pointer through ``obj``.

    Returns a result object with ``ok``, the normalized ``pointer`` and, when
    the walk reaches a value, ``value``; otherwise ``result`` and ``detail``
    say why it did not.
    """
    return _call(_STRUCTURED, "resolve_pointer", obj, pointer)


def anchor_expected_matches(target: Any, expected: Any) -> bool:
    """Whether a scalar a pointer reached equals the value an anchor expects.

    Equality, never containment. Text is compared after the same folding
    :func:`quote_match` applies, numbers as decimals, and booleans and null by
    their JSON spelling. A target that is not a scalar never matches.
    """
    return _call(_STRUCTURED, "expected_matches", target, expected)


def split_record(text: str) -> tuple[dict[str, Any] | None, str, str | None]:
    """Split a normalized record into ``(frontmatter, body, error)``.

    ``frontmatter`` is ``None`` and ``error`` names the reason when the record
    has no readable YAML frontmatter mapping.
    """
    return _call(_RECORDS, "split_record", text)


def validate_document(
    path: Path,
    frontmatter: dict[str, Any],
    body: str,
    *,
    manifest_by_id: Mapping[str, dict[str, Any]],
    normalized_root: Path,
    config: dict[str, Any] | None = None,
) -> list[Any]:
    """Validate a parsed normalized record without a workspace.

    Returns the list of violations, empty when the record passes; each has
    ``code``, ``message``, ``field``, ``expected``, ``actual`` and
    ``remediation`` and a ``to_dict()``. A record that declares evidence only a
    workspace can authenticate is never reported clean for it. A qualified
    packet, an execution or market evidence profile, a host capture or
    configured usage evidence returns a violation whose message is
    ``packet_original_context_required``, ``execution_original_context_required``,
    ``market_original_context_required``,
    ``host_capture_original_or_qualifications_invalid`` or
    ``usage_original_context_required``.

    ``path`` names the record and ``normalized_root`` is the directory its
    structured-view sidecar is expected in; that sidecar is the only thing read
    from disk. ``manifest_by_id`` maps source ids to their manifest entries, and
    ``config`` carries the usage settings, if any.
    """
    return _call(
        _RECORDS, "validate_document", path, frontmatter, body,
        manifest_by_id=manifest_by_id, normalized_root=normalized_root, project_root=None, config=config,
    )


def expression_references(expression: str) -> set[str]:
    """Names and dotted fields an expression reads, without evaluating it.

    Raises :class:`ComputationInvalid` when the expression is not a valid
    bounded expression.
    """
    return _call(_EXPRESSIONS, "references", expression)


def __getattr__(name: str) -> Any:
    """Resolve the expression evaluator and its value and error types on access.

    ``Evaluator(policy).evaluate(expression, environment)`` returns a ``Value``
    and ``Evaluator.render`` turns one into a plain mapping; both raise
    ``ComputationInvalid``, a ``ValueError``, with a bounded reason code. The
    classes are the packaged ones, so every access returns the same objects.
    """
    if name in _EXPRESSION_NAMES:
        return getattr(_packaged(_EXPRESSIONS), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | _EXPRESSION_NAMES)
