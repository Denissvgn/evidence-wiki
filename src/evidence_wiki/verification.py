"""Building blocks for checking quotes, locations and records without a workspace.

Five functions, each running one function of the packaged workspace scripts on
the values it is given and returning plain data (dicts, lists, tuples, strings,
numbers, booleans and ``None``). None opens a workspace or reads a file. They are
parts of a check, not the check: each docstring says what it does not decide.

Every call loads the packaged scripts through the same route as every other
library operation, which revalidates them on disk. That costs roughly half a
millisecond per call, and tens of milliseconds per call under an active host
selection, where the script tree is hashed again; a host checking thousands of
quotes should expect it.

Verdicts are in the results. A refusal that carries an error envelope, or a
script exit, arrives as :class:`evidence_wiki.errors.EvidenceWikiError`. The
exception raised for an argument of the wrong type is unspecified.

Matching folds text with the interpreter's Unicode tables, so normalised
results are fixed per Python minor version.

Under an active :class:`~evidence_wiki.host_context.HostContext` each function
needs a grant named for it (``verification.quote_match``); no path is scoped.
"""

from typing import Any as _Any

from ._facades._base import call_seam as _call_seam
from ._script_host import load_packaged_script as _load_packaged_script
from ._script_host import shared_assets_root as _shared_assets_root

__all__ = [
    "anchor_value_matches",
    "quote_match",
    "resolve_location_hint",
    "resolve_pointer",
    "split_record",
]


def _call(stem: str, seam: str, /, *args: _Any) -> _Any:
    return _call_seam(lambda name: _load_packaged_script(_shared_assets_root(), name), stem, seam, *args)


def quote_match(text: str, *, quote: str) -> dict[str, _Any]:
    """Find ``quote`` in ``text``.

    Returns ``{"match_type", "occurrence_count"}``. ``match_type`` is
    ``"exact"``, ``"normalized"`` (case, whitespace, dashes, quotation marks and
    Unicode compatibility forms folded), ``"normalized_dehyphenated"`` (also
    joining words a line break split), or ``None`` with a count of zero when the
    quote is not there. The first kind that matches decides, and the count is
    that kind's count. The set of ``match_type`` values is open: it may gain
    values and no value will be renamed.

    Does not decide whether a quote is verified. The workspace's verdict also
    requires exactly one occurrence inside the claimed location, and an empty
    quote is not rejected here (``quote=""`` is an exact match with a count one
    more than the length of ``text``).
    """
    return _call("verify_quotes", "quote_match", text, quote)


def resolve_location_hint(
    frontmatter: dict[str, _Any],
    body: str,
    *,
    location_hint: str | None,
) -> tuple[str | None, dict[str, _Any]]:
    """Select the part of a record body a location hint names.

    The hint names the normalized title, a page marker (``page 3``, ``p. 3``) or
    a section heading of ``body``. Returns ``(selected_text, description)``.
    ``selected_text`` is ``None`` when the hint matches nothing or more than one
    part. ``description`` is ``{"type", "label", "status"}``:

    * ``status`` is ``"not_requested"``, ``"matched"``, ``"not_found"`` or
      ``"ambiguous"``; the set is closed.
    * ``type`` is ``None``, ``"title"``, ``"page"`` or ``"section"``; the set is
      open (it may gain values and no value will be renamed).

    With no hint the whole body is selected. Does not decide whether a quote is
    in the selected text. It splits nothing: the workspace splits a record with
    a different splitter than :func:`split_record` (a heading after a form feed
    is found there and not in a body :func:`split_record` returned), so the
    location a workspace finds can differ from the one found here.
    """
    return _call("verify_quotes", "resolve_anchor", frontmatter, body, location_hint)


def resolve_pointer(document: _Any, pointer: str) -> dict[str, _Any]:
    """Walk a JSON pointer (RFC 6901) through ``document``.

    The leading ``/`` is optional. Returns a dict. Its contract is ``ok``
    (whether the pointer reached a value), ``pointer`` (the normalized pointer),
    ``value`` (the value reached, meaningful only when ``ok``; ``None`` is itself
    a value) and, when ``ok`` is false, ``result`` and ``detail`` saying why.
    Other keys may appear and should be ignored.

    Does not decide whether an anchor holds. The workspace's anchor verdict also
    binds the structured view to its record by hash, which no check on an
    arbitrary object performs.
    """
    from dataclasses import asdict

    return asdict(_call("_structured_view", "resolve_pointer", document, pointer))


def anchor_value_matches(value: _Any, *, expected: _Any) -> bool:
    """Whether a scalar equals the value an anchor expects.

    Equality, never containment. Text is compared after the folding
    :func:`quote_match` applies, numbers as decimals, and booleans and null by
    their JSON spelling.

    Does not decide why it is false: a ``value`` that is not a scalar, an
    ``expected`` that cannot match a scalar and a plain mismatch all return
    ``False``.
    """
    return _call("_structured_view", "expected_matches", value, expected)


def split_record(text: str) -> tuple[dict[str, _Any] | None, str, str | None]:
    """Split a normalized record into ``(frontmatter, body, error)``.

    Line endings are normalised to ``\\n`` first, so the body is not byte for
    byte what ``text`` held. ``frontmatter`` is ``None`` and ``error`` says why
    when there is no readable frontmatter mapping. ``error`` is one of
    ``"missing YAML frontmatter"``, ``"unterminated YAML frontmatter"``,
    ``"frontmatter must be a mapping"`` (these three are closed) or a string that
    starts with ``"invalid YAML frontmatter: "`` (that prefix is fixed; the rest
    is the parser's text).

    Does not validate the record; for that the workspace checks the sections,
    the format version and the manifest as well.
    """
    return _call("_normalized_contract", "split_record", text)
