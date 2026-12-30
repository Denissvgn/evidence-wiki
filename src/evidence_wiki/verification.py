"""Building blocks for checking quotes, locations and records without a workspace.

Eight functions, each running one function of the packaged workspace scripts on
the values it is given. None opens a workspace or reads a file the caller names.
Five are parts of a check, not the check: each docstring says what it does not
decide. :func:`verify_quote` and :func:`verify_anchor` give the verdict on one
quote or one anchor that the workspace gives for a grounding entry, once the
record text or the parsed structured view is in hand.
:func:`validate_normalized_record` gives the contract violations of one
normalized record that can be decided without its workspace.

Results are dicts, lists, tuples, strings, numbers, booleans and ``None``, with
exceptions that carry what the input holds: the selected text that
:func:`resolve_location_hint` returns is the caller's own object when it is the
title or the whole body (a ``str`` subclass comes back as that subclass), the
``value`` that :func:`resolve_pointer` returns is the object found in the
document (not a copy), and the frontmatter values :func:`split_record` returns
are what YAML safe loading produces, which include dates, timestamps, bytes and
sets.

Every call loads the packaged scripts through the same route as every other
library operation, which revalidates them on disk; the first call reads the
package's own script files. That costs roughly half a millisecond per call, and
tens of milliseconds per call under an active host selection, where the script
tree is hashed again; a host checking thousands of quotes should expect it. The
process-wide lock that serializes script loading is held while the packaged
scripts load; it is not held while the rest of a function runs.

Verdicts are in the results. A refusal that carries an error envelope, or a
script exit, arrives as :class:`evidence_wiki.errors.EvidenceWikiError`. The
exception raised for an argument of the wrong type is unspecified.

Matching folds text with the interpreter's Unicode tables, so normalised
results are fixed per Python minor version.

Under an active :class:`~evidence_wiki.host_context.HostContext` each function
needs a grant named for it (``verification.quote_match``); no path is scoped.
"""

import dataclasses as _dataclasses
from collections.abc import Mapping as _Mapping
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
    "validate_normalized_record",
    "verify_anchor",
    "verify_quote",
]


def _call(stem: str, seam: str, /, *args: _Any, **kwargs: _Any) -> _Any:
    return _call_seam(lambda name: _load_packaged_script(_shared_assets_root(), name), stem, seam, *args, **kwargs)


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

    ``location_hint`` is required; pass ``None`` or ``""`` to select the whole
    body. Returns ``(selected_text, description)``. ``selected_text`` is ``None``
    when the hint matches nothing or more than one part. ``description`` is
    ``{"type", "label", "status"}``:

    * ``status`` is ``"not_requested"``, ``"matched"``, ``"not_found"`` or
      ``"ambiguous"``; the set is closed.
    * ``type`` is ``None``, ``"title"``, ``"page"`` or ``"section"``; the set is
      open (it may gain values and no value will be renamed).

    A hint is read in this order:

    * a title hint is one that folds (as :func:`quote_match` folds) to exactly
      ``title``, ``normalized title`` or ``document title``. It does not match the
      title's own words. The selected text is ``frontmatter["title"]``, not text
      of ``body``, and the title must be a non-blank string or the hint is
      ``"not_found"``;
    * a page hint is ``page N`` or ``p. N`` (``N`` digits; ``:``, ``#`` or ``-``
      may follow the word). It selects what follows a marker line such as
      ``<!-- page: N -->``, ``Page N`` or ``p. N`` up to the next marker. The marker
      must stand alone on its line. Where no such line carries the number, a
      heading that is nothing but the page's name, ``## Page N``, is its marker,
      and the page ends at the next marker or heading of this kind. A number that
      nothing carries is ``"not_found"``, and one that two markers carry is
      ``"ambiguous"``;
    * any other hint names a section: it matches a heading (``#`` to ``######``)
      whose folded text equals the folded hint, contains it, or is contained in
      it, so ``part`` selects ``# Counterpart``. Several matching headings are
      ``"ambiguous"``, and a heading whose folded text is empty matches no hint.
      The section runs to the next heading of the same or a higher level.

    Page numbers are compared as digit text: ``page 03`` does not match ``Page 3``.
    The title and, for an empty hint, the body are returned as the caller's own
    objects (a ``str`` subclass comes back as that subclass); other selections
    are new strings.

    Does not decide whether a quote is in the selected text. It splits nothing:
    the workspace splits a record with a different splitter than
    :func:`split_record`, so the location a workspace finds can differ from the
    one found here. With empty or missing frontmatter the workspace uses the whole
    text, delimiters included, as the body; its line splitting drops a trailing
    newline and breaks on characters other than the form feed (``\v``,
    ``\x1c``, U+2028 and others), so a heading after one of them is found there
    and not in a body :func:`split_record` returned.
    """
    return _call("verify_quotes", "resolve_anchor", frontmatter, body, location_hint)


def resolve_pointer(document: _Any, pointer: str) -> dict[str, _Any]:
    """Walk a JSON pointer (RFC 6901) through ``document``.

    The leading ``/`` is optional. Returns a dict. Its contract is ``ok``
    (whether the pointer reached a value), ``pointer`` (the normalized pointer),
    ``value`` (the value reached, meaningful only when ``ok``; ``None`` is itself
    a value) and, when ``ok`` is false, ``result`` and ``detail`` saying why.
    ``value`` is the object found in ``document`` itself, not a copy: changing it
    changes the document, and any object (a subclass, a self-referencing
    structure) comes back as it is. Other keys may appear, may change and should
    be ignored.

    Does not decide whether an anchor holds. The workspace's anchor verdict also
    binds the structured view to its record by hash, which no check on an
    arbitrary object performs.
    """
    result = _call("_structured_view", "resolve_pointer", document, pointer)
    return {field.name: getattr(result, field.name) for field in _dataclasses.fields(result)}


def anchor_value_matches(value: _Any, *, expected: _Any) -> bool:
    """Whether a scalar equals the value an anchor expects.

    Equality, never containment. The rule is chosen by the type of ``value``,
    which is the evidence; ``expected`` is the assertion about it:

    * text: both sides folded the way :func:`quote_match` folds for a
      ``"normalized"`` match (case, whitespace, dashes, quotation marks, Unicode
      compatibility forms). Line-break hyphens are not joined, so
      ``("exten-\\nded", expected="extended")`` is ``False`` although
      :func:`quote_match` finds that quote as ``"normalized_dehyphenated"``;
    * a number (``int``, ``float`` or ``Decimal``): both sides as decimals, so
      ``(23.99, expected="23.990")`` is ``True`` but ``("23.990", expected=23.99)``
      is ``False``, a text ``value`` being compared as text;
    * a boolean or ``None``: ``expected`` must read as ``true``, ``false`` or
      ``null`` (``True`` or ``"TRUE"`` for ``True``); ``(True, expected=1)`` is
      ``False``.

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
    is the parser's text). Empty frontmatter is the empty mapping.

    The frontmatter is what YAML safe loading produces, unconverted, so it is
    not always JSON data. Values may be ``datetime.date`` (``d: 2024-01-02``),
    ``datetime.datetime`` (a timestamp), ``bytes`` (``!!binary``), ``set``
    (``!!set``) or, for ``!!omap``, a list of tuples; keys may be integers,
    floats, booleans, ``None``, dates or other hashable scalars; and a YAML alias
    can make a structure that contains itself. Shared aliases are the same object.

    Frontmatter values the YAML loader cannot build are reported as an
    ``invalid YAML frontmatter`` error, not raised: a decimal integer
    (underscores included) longer than the interpreter's limit for integer text
    (4,300 digits by default), an impossible date or timestamp (``2024-02-30``,
    ``2024-01-02 25:00:00``), nesting deeper than the parser can follow, aliases
    that written out in full add more than 100,000 values and characters (or ten
    times the length of the frontmatter, where that is more; where a node contains
    itself, each list and mapping inside it counts in full), a merge key in
    frontmatter where a node contains itself, and a value with an explicit tag it
    does not fit (``!!timestamp x``, ``!!bool x``).
    What the loader raises is reported this way when it is a ``yaml.YAMLError``,
    :class:`ValueError`, :class:`TypeError`, :class:`KeyError`,
    :class:`AttributeError`, :class:`IndexError`, :class:`RecursionError` or
    :class:`OverflowError` (a base-60 float too large to hold). Any other
    exception, :class:`MemoryError` and :class:`KeyboardInterrupt` among them,
    propagates. The text after the prefix is the loader's own wording,
    which differs between PyYAML builds and Python versions, cut to 500
    characters and ended with ``...`` when it is longer. Hexadecimal or binary
    integers are not refused; they come back as ints, possibly very large.

    Does not validate the record; for that the workspace checks the sections,
    the format version and the manifest as well. The workspace's own splitter
    differs in more than the form feed: it reads a missing, unterminated or
    non-mapping frontmatter as empty and refuses invalid YAML, where this reports
    each as an ``error``.
    """
    return _call("_normalized_contract", "split_record", text)


def verify_quote(
    frontmatter: dict[str, _Any],
    body: str,
    *,
    quote: str,
    location_hint: str | None,
) -> dict[str, _Any]:
    """Decide whether ``quote`` verifies in ``body`` at ``location_hint``, and say why not.

    The check the workspace applies to a quote entry once it holds the record's
    frontmatter and body: :func:`resolve_location_hint` selects the part the hint
    names (``location_hint`` is required; ``None`` or ``""`` selects the whole
    body), and :func:`quote_match` finds the quote inside it and, separately,
    inside the whole body. Only ``frontmatter["title"]`` is read, and only for a
    title hint.

    Returns a dict. Its contract is:

    * ``result``: ``"verified"`` (exactly one occurrence inside the selected
      part), ``"quote_ambiguous"`` (several inside it), ``"quote_not_at_anchor"``
      (none inside it, some elsewhere in the body), ``"quote_not_found"`` (none
      in the body) or ``"anchor_not_found"`` (the hint selected no part, or more
      than one; ``occurrence_count`` is then ``0`` and ``match_type`` is the
      whole-body match). The set of ``result`` values is open: it may gain
      values and no value will be renamed;
    * ``anchor``: the description :func:`resolve_location_hint` returns;
    * ``match_type`` and ``occurrence_count``: the match inside the selected part,
      as :func:`quote_match` reports it;
    * ``global_occurrence_count``: the number of occurrences in the whole body
      for the first kind of match that finds any, which may differ from
      ``occurrence_count`` in kind;
    * ``message`` and ``remediation``: sentences for a person. Their wording may
      change; switch on ``result``.

    The quote is taken as given: it is not stripped and an empty one is not
    refused. An empty quote matches everywhere, so it verifies only when the
    selected part is empty and is ``"quote_ambiguous"`` otherwise; a caller that
    must not accept one refuses it first, as the workspace does when it reads a
    grounding entry.

    Does not read the record. The workspace reads it, splits it with a different
    splitter than :func:`split_record` (see :func:`resolve_location_hint`) and
    answers ``source_not_normalized`` when no record exists.
    """
    return _call("_core_quotes", "verify_quote", frontmatter, body, quote, location_hint)


def verify_anchor(document: _Any, pointer: str, *, expected: _Any) -> dict[str, _Any]:
    """Decide whether ``pointer`` reaches a scalar in ``document`` that equals ``expected``.

    The check the workspace applies to an anchor entry once it holds the parsed
    structured view: :func:`resolve_pointer` walks the pointer, and
    :func:`anchor_value_matches` compares what it reached with ``expected``.
    Equality, never containment: the cited field must equal the value, which is
    what separates an anchor from a quote. Nothing is read and ``document`` is
    not changed.

    Returns a dict. Its contract is:

    * ``result``: ``"verified"``, ``"anchor_pointer_not_found"`` (the pointer is
      invalid or names nothing), ``"anchor_target_not_scalar"`` (it reaches an
      object or an array) or ``"anchor_value_mismatch"`` (it reaches a scalar
      that does not equal ``expected``, or ``expected`` is itself an object or an
      array, which no scalar can equal). The first failure is reported. The set
      of ``result`` values is open: it may gain values and no value will be
      renamed;
    * ``pointer``: the normalized pointer that was walked, as
      :func:`resolve_pointer` reports it;
    * ``resolved``: the canonical text of the scalar reached (``"23.99"``,
      ``"true"``, ``"null"``), or ``None`` when none was reached;
    * ``message`` and ``remediation``: sentences for a person. Their wording may
      change; switch on ``result``.

    Does not bind ``document`` to a record. The workspace first checks that its
    structured view sidecar hashes to the digest the record declares, and answers
    ``structured_view_missing`` or ``structured_view_corrupt`` when it does not;
    a document that arrives here has not been checked against anything, and this
    never returns either of those.
    """
    return _call("_core_structured", "verify_anchor", document, pointer, expected)


def validate_normalized_record(
    text: str,
    *,
    usage_configured: bool,
    manifest_by_id: _Mapping[str, dict[str, _Any]] | None = None,
    config: dict[str, _Any] | None = None,
) -> list[dict[str, _Any]]:
    """Report how one normalized record breaks the contract, as far as that is decidable without its workspace.

    ``text`` is the whole record. ``manifest_by_id`` maps source ids to the
    workspace manifest's entries; the record's own entry is the one its
    ``source_id`` names; a record whose id has no entry is refused unless the id
    is a ``manual:`` one, so leaving the manifest out refuses every inventoried
    record. ``config`` is the
    workspace configuration; only its codebase-analysis intake profile is read.
    ``usage_configured`` states whether usage control is configured for the
    workspace the record comes from (``evidence_usage`` in its configuration, or a
    host state directory); it must be a :class:`bool`. Neither mapping is changed.

    Returns a list of violations, each a dict with ``code``, ``message``,
    ``field``, ``expected``, ``actual`` and ``remediation``, in the order the
    workspace reports them. ``code`` is one of the
    ``NORMALIZED_CONTRACT_*`` codes of ``docs/normalized-source-format.md``; the
    set is open. ``message``, ``expected``, ``actual`` and ``remediation`` are for
    a person, and their wording may change. A record without usable YAML
    frontmatter gets one violation, ``NORMALIZED_CONTRACT_FRONTMATTER_MISSING``.

    Fails closed. A record that declares host capture, a qualified context packet,
    execution or market evidence, or usage claims, in itself or in its manifest
    entry, can only be accepted against original evidence the workspace holds, so
    it gets a violation saying so (``packet_original_context_required`` and the
    like) or the reason its declaration is unsupported. An empty list therefore
    says only that nothing decidable here is wrong.

    Does not read the structured-view sidecar a ``structured_view`` block binds,
    look for a sidecar the record does not declare, or check that the record lives
    at the path its ``source_id`` resolves to: those checks read the workspace.
    Otherwise, when ``usage_configured`` agrees with the workspace, the result is
    the one the workspace's own record validation gives with no project root.
    """
    violations = _call("_core_records", "validate_normalized_record", text, manifest_by_id=manifest_by_id,
                       config=config, usage_configured=usage_configured)
    return [violation.to_dict() for violation in violations]
