#!/usr/bin/env python3
"""Quote text folding, location anchors and the verdict on one quote."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

RESULT_VERIFIED = "verified"
RESULT_QUOTE_NOT_FOUND = "quote_not_found"
RESULT_QUOTE_AMBIGUOUS = "quote_ambiguous"
RESULT_ANCHOR_NOT_FOUND = "anchor_not_found"
RESULT_QUOTE_NOT_AT_ANCHOR = "quote_not_at_anchor"

_QUOTE_NORMALIZATION_TRANSLATION = str.maketrans(
    {
        "‘": "'",  # left single quotation mark
        "’": "'",  # right single quotation mark / apostrophe
        "‚": "'",  # single low-9 quotation mark
        "‛": "'",  # single high-reversed-9 quotation mark
        "“": '"',  # left double quotation mark
        "”": '"',  # right double quotation mark
        "„": '"',  # double low-9 quotation mark
        "‟": '"',  # double high-reversed-9 quotation mark
        "­": "",  # soft hyphen
        "‐": "-",  # hyphen
        "‑": "-",  # non-breaking hyphen
        "‒": "-",  # figure dash
        "–": "-",  # en dash
        "—": "-",  # em dash
    }
)
# In front of the line feed that ends a line, a carriage return may stand.
_LINE_BREAK_HYPHEN_RE = re.compile(r"-[ \t\r]*\n[ \t]*")
# The second run of blanks belongs to the separator, so one run cannot be split two ways.
_PAGE_NAME = r"(?:page|p\.)[ \t]*(?:[:#-][ \t]*)?(\d+)"
_PAGE_ANCHOR_RE = re.compile(rf"(?im)^[ \t]*(?:<!--[ \t]*)?{_PAGE_NAME}(?:[ \t]*-->)?[ \t\r]*$")
_PAGE_NAME_RE = re.compile(_PAGE_NAME, re.IGNORECASE)
# The title is taken run by run, never rescanning blanks; a heading of only blanks keeps the last as its title.
_HEADING_RE = re.compile(r"(?m)^(#{1,6})[ \t]+(?=[^ \t\n]|[ \t]$)(.(?:[ \t]*+[^ \t\n]++)*+)[ \t]*$")
# More marks in a row than Unicode's stream-safe form allows, with what NFKC turns into marks. Other signs that are
# neither ASCII nor a part of a word are found, too, which does no harm.
_MANY_MARKS = re.compile(r"(?:[^\w\s\x00-\x7f]|[\uff9e\uff9f]){31,}+")
# How a quote can match a text, in the order tried; ``_quote_forms`` gives the form of a text for each.
_MATCH_TYPES = ("exact", "normalized", "normalized_dehyphenated")


def _nfkc(value: str) -> str:
    """The NFKC form of a text, in a time that grows with its length and not with the square of it.

    ``unicodedata.normalize`` puts the marks behind a letter in order step by step, which takes minutes for some
    hundred thousand of them. Long runs are put in order here first; that leaves the result as it is.
    """
    if isinstance(value, str):
        value = _MANY_MARKS.sub(_in_order, value)
    return unicodedata.normalize("NFKC", value)


def _in_order(match: re.Match[str]) -> str:
    """A run of marks, each taken apart, and all that belong to one letter sorted as NFKC sorts them."""
    apart = {sign: unicodedata.normalize("NFKD", sign) for sign in set(match.group())}
    found: list[str] = []
    marks: list[str] = []
    for sign in "".join([apart[sign] for sign in match.group()]):
        if unicodedata.combining(sign):
            marks.append(sign)
            continue
        found += [*sorted(marks, key=unicodedata.combining), sign]
        marks = []
    return "".join([*found, *sorted(marks, key=unicodedata.combining)])


def _plain(value: str) -> str:
    return _nfkc(value).translate(_QUOTE_NORMALIZATION_TRANSLATION)


def _folded(value: str) -> str:
    return " ".join(value.split()).casefold()


def normalize_quote_text(value: str, *, dehyphenate_line_breaks: bool = False) -> str:
    """Normalize whitespace, case, and common PDF/Unicode extraction artifacts.

    NFKC folds compatibility variants (ligatures, full-width forms); curly
    quotes/apostrophes, dashes, and the soft hyphen are mapped to plain ASCII.
    Callers evaluate both retained-hyphen and dehyphenated line-break variants so
    legitimate compound words and extraction-wrapped words remain distinguishable.
    """
    return _folded(_LINE_BREAK_HYPHEN_RE.sub("" if dehyphenate_line_breaks else "-", _plain(value)))


def _quote_forms(value: str) -> tuple[str, str, str]:
    """The forms a text or quote is compared in, one for each of ``_MATCH_TYPES``.

    The last two are what ``normalize_quote_text`` returns without and with
    ``dehyphenate_line_breaks``. They are the same object when no hyphen ends a line, so a
    caller can tell that the third comparison would repeat the second.
    """
    plain = _plain(value)
    kept = _folded(_LINE_BREAK_HYPHEN_RE.sub("-", plain))
    if _LINE_BREAK_HYPHEN_RE.search(plain) is None:
        return value, kept, kept
    return value, kept, _folded(_LINE_BREAK_HYPHEN_RE.sub("", plain))


def quote_match(text: str, quote: str) -> dict[str, Any]:
    """Count a quote in a text as it is written or, if it is not there, with both texts folded.

    Counts matches that do not overlap, and gives no verdict. An empty quote matches.
    """
    exact_count = text.count(quote)
    if exact_count:
        return {"match_type": "exact", "occurrence_count": exact_count}
    forms = zip(_MATCH_TYPES, _quote_forms(text), _quote_forms(quote), strict=True)
    for match_type, text_form, quote_form in list(forms)[1:]:
        count = text_form.count(quote_form) if quote_form else 0
        if count:
            return {"match_type": match_type, "occurrence_count": count}
    return {"match_type": None, "occurrence_count": 0}


# A line that names a page: where it starts and ends, and the number.
_Marker = tuple[int, int, str]


def _page_markers(body: str) -> list[_Marker]:
    return [(marker.start(), marker.end(), marker.group(1)) for marker in _PAGE_ANCHOR_RE.finditer(body)]


def _headings(body: str) -> list[tuple[re.Match[str], str]]:
    """The headings of a body, each with its normalized title."""
    return [(heading, normalize_quote_text(heading.group(2))) for heading in _HEADING_RE.finditer(body)]


# A span is where a part of a body starts and ends. A caller that asks for many parts of one body passes its markers and
# headings, which are then looked for once.
def _page_span(
    body: str,
    location_hint: str,
    markers: list[_Marker] | None = None,
    headings: list[tuple[re.Match[str], str]] | None = None,
) -> tuple[tuple[int, int] | None, dict[str, Any]] | None:
    requested = _PAGE_NAME_RE.fullmatch(location_hint.strip())
    if requested is None:
        return None
    page_number = requested.group(1)
    markers = _page_markers(body) if markers is None else markers
    if all(number != page_number for *_, number in markers):
        # Where no line of its own names the page, a heading that is nothing but its name does: "## Page 3".
        named = [
            (heading.start(), heading.end(), name.group(1))
            for heading, title in (_headings(body) if headings is None else headings)
            if (name := _PAGE_NAME_RE.fullmatch(title)) is not None
        ]
        markers = sorted([*markers, *named])
    matching = [index for index, (*_, number) in enumerate(markers) if number == page_number]
    if len(matching) != 1:
        status = "not_found" if not matching else "ambiguous"
        return None, {"type": "page", "label": f"page {page_number}", "status": status}
    index = matching[0]
    end = markers[index + 1][0] if index + 1 < len(markers) else len(body)
    return (markers[index][1], end), {"type": "page", "label": f"page {page_number}", "status": "matched"}


def page_anchor(body: str, location_hint: str) -> tuple[str | None, dict[str, Any]] | None:
    found = _page_span(body, location_hint)
    return None if found is None else (_part(body, found[0]), found[1])


def _part(body: str, span: tuple[int, int] | None) -> str | None:
    return None if span is None else body[span[0] : span[1]]


def _section_span(
    body: str, location_hint: str, headings: list[tuple[re.Match[str], str]] | None = None
) -> tuple[tuple[int, int] | None, dict[str, Any]]:
    hint = normalize_quote_text(location_hint)
    headings = _headings(body) if headings is None else headings
    matching = []
    for index, (heading, title) in enumerate(headings):
        # Empty text is part of every text, so a blank heading or hint would match anything.
        if hint and title and (hint in title or title in hint):
            matching.append((index, heading))
    if len(matching) != 1:
        status = "not_found" if not matching else "ambiguous"
        return None, {"type": "section", "label": location_hint, "status": status}
    index, heading = matching[0]
    level = len(heading.group(1))
    end = len(body)
    for next_heading, _ in headings[index + 1 :]:
        if len(next_heading.group(1)) <= level:
            end = next_heading.start()
            break
    return (heading.start(), end), {
        "type": "section",
        "label": heading.group(2).strip(),
        "status": "matched",
    }


def section_anchor(body: str, location_hint: str) -> tuple[str | None, dict[str, Any]]:
    span, anchor = _section_span(body, location_hint)
    return _part(body, span), anchor


def resolve_anchor(
    frontmatter: dict[str, Any],
    body: str,
    location_hint: str | None,
) -> tuple[str | None, dict[str, Any]]:
    """Select what a location hint names: the title, a page or one section; without a hint, the whole body.

    A page is named by a line that holds nothing else, "Page 3", or by a heading that does, "## Page 3", where no such
    line is. A section matches when its heading contains the hint or the hint contains the heading. Returns the selected
    text, or ``None`` when nothing or more than one part matches, and a description. Does not look for a quote.
    """
    if not location_hint:
        return body, {"type": None, "label": None, "status": "not_requested"}
    normalized_hint = normalize_quote_text(location_hint)
    if normalized_hint in {"title", "normalized title", "document title"}:
        title = frontmatter.get("title")
        if isinstance(title, str) and title.strip():
            return title, {"type": "title", "label": "normalized title", "status": "matched"}
        return None, {"type": "title", "label": "normalized title", "status": "not_found"}
    page = page_anchor(body, location_hint)
    if page is not None:
        return page
    return section_anchor(body, location_hint)


def verify_quote(
    frontmatter: dict[str, Any],
    body: str,
    quote: str,
    location_hint: str | None,
) -> dict[str, Any]:
    """Decide whether ``quote`` verifies in ``body`` at ``location_hint``, and say why not.

    Pure: the record's frontmatter (only its ``title`` is read) and body come in as values and
    the verdict comes out as one dict, so the per-entry check in a workspace and a caller with no
    workspace run the same code. ``location_hint`` is ``None`` or empty for the whole body.

    The verdict is ``result`` (one of this module's ``RESULT_*`` strings) with ``message`` and
    ``remediation`` written for a person, the located ``anchor`` (``type``, ``label``,
    ``status``), the quote's ``match_type`` and ``occurrence_count`` inside that scope, and
    ``global_occurrence_count`` over the whole body:

    - ``verified``: exactly one occurrence inside the located scope;
    - ``quote_ambiguous``: several occurrences inside it;
    - ``quote_not_at_anchor``: none inside it, but some in the body;
    - ``quote_not_found``: none anywhere in the body;
    - ``anchor_not_found``: the hint selected no part, or more than one; the scope count is 0
      and ``match_type`` is the whole-body match.

    The quote is taken as given: it is not stripped and a blank one is not refused. A blank
    quote matches everywhere, so a caller that must not accept one refuses it first.
    """
    anchor_text, anchor = resolve_anchor(frontmatter, body, location_hint)
    global_match = quote_match(body, quote)
    verdict: dict[str, Any] = {
        "anchor": anchor,
        "global_occurrence_count": global_match["occurrence_count"],
    }
    if anchor_text is None:
        verdict["result"] = RESULT_ANCHOR_NOT_FOUND
        verdict["match_type"] = global_match["match_type"]
        verdict["occurrence_count"] = 0
        verdict["message"] = "The requested page/section anchor was not uniquely resolved in the normalized record."
        verdict["remediation"] = "Correct the location_hint to a retained page marker, section heading, or normalized title."
        return verdict
    scoped_match = quote_match(anchor_text, quote)
    verdict.update(scoped_match)
    if scoped_match["occurrence_count"] == 1:
        verdict["result"] = RESULT_VERIFIED
        verdict["message"] = "Quote maps to one retained occurrence at the requested anchor."
        verdict["remediation"] = "No remediation required."
    elif scoped_match["occurrence_count"] > 1:
        verdict["result"] = RESULT_QUOTE_AMBIGUOUS
        verdict["message"] = "Quote occurs more than once within the selected evidence scope."
        verdict["remediation"] = "Add a more specific page/section anchor or lengthen the quote without changing its meaning."
    elif global_match["occurrence_count"]:
        verdict["result"] = RESULT_QUOTE_NOT_AT_ANCHOR
        verdict["message"] = "Quote exists in the normalized record but not at the requested anchor."
        verdict["remediation"] = "Correct the location_hint or quote so both identify the same retained evidence span."
    else:
        verdict["result"] = RESULT_QUOTE_NOT_FOUND
        verdict["message"] = "Quote was not found in the normalized record after whitespace/case normalization."
        verdict["remediation"] = "Use a verbatim retained quote or correct the cited source; do not paraphrase inside quote fields."
    return verdict
