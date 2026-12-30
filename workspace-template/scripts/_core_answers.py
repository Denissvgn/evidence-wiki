#!/usr/bin/env python3
"""Facts numbered for a prompt, and checks on an answer that cites them by number.

``number_facts`` gives each fact a number and one line. ``check_answer`` finds the sentences, table rows and
headings of an answer and what each of them cites, and checks whether its numbers are in the facts it cites or
follow from a recorded calculation.

Nothing here reads a file, a clock or a network, and no result says that an answer is true: whether a sentence
follows from the fact it cites, and whether an important fact was left out, are listed as not checked. ``schemas``
gives the shape of every request and result; ``FINDINGS``, ``LIMITS`` and ``REFUSALS`` are in ``_core_claims``.

The texts in a result come from the facts and the answer. Whoever shows them to a model treats them as data.
"""

from __future__ import annotations

import bisect
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from functools import cached_property
from typing import Any

import _core_claims
import _core_numbers
import _core_requests
import _core_words
from _core_claims import LIMITS
from _core_numbers import (
    NAMED,
    PERCENT_SIGNS,
    PERCENT_WORDS,
    POINT_WORDS,
    ROUNDED,
    SAME,
    SPACELESS,
    UNCLEAR,
    NotRead,
    Number,
    NumberIndex,
    compare_numbers,
    not_read,
    read_numbers,
)

# The characters that str.splitlines breaks a text at.
_BREAKS = "\n\x0b\x0c\r\x1c\x1d\x1e\x85\u2028\u2029"
_BREAK = re.compile(f"[{_BREAKS}]")
_ONE_LINE = str.maketrans(_BREAKS, " " * len(_BREAKS))
_BLANK_RUN = re.compile(r"\s++")

_CLOSEST = (SAME, ROUNDED, UNCLEAR, NAMED)
# Names of values that are percentages, such as "accuracy_pct" and "share_per_cent", or percentage points. One word may
# be a part of another, as in "Prozentpunkte". Several stand alone, because "cost_per_center" is no percentage.
_PERCENT, _POINTS = (
    "|".join(
        word if word.isalpha() else rf"(?<![^\W\d_]){r'[\W_]+'.join(map(re.escape, word.split()))}(?![^\W\d_])"
        for word in words
        if word != "pp"
    )
    for words in (PERCENT_WORDS, POINT_WORDS)
)
_NAMES_PERCENT = re.compile(f"(?:[{PERCENT_SIGNS}]|{_PERCENT})(?!il)", re.IGNORECASE)
_NAMES_POINTS = re.compile(
    rf"(?:[{PERCENT_SIGNS}]|{_PERCENT})[^\W_]*[\W_]*(?:point|pts|punkt|пункт)|{_POINTS}|(?<![^\W\d_])ppt?(?![^\W\d_])",
    re.IGNORECASE,
)

# HTML that ends a line, and HTML that does not. Any other tag stays as it is, and so does "p <p 0.05>".
_TAG = re.compile(r"</?([a-z][a-z0-9]{0,9})(?:\s[^<>=]*+=[^<>]*+)?\s?/?>", re.IGNORECASE)
_BLOCK_TAGS = frozenset(
    "p br hr div ul ol li dl dt dd tr table thead tbody blockquote section article h1 h2 h3 h4 h5 h6".split()
)
_OTHER_TAGS = frozenset("b strong i em u s del ins mark code kbd small span font a cite sup sub td th".split())
_ENTITIES = {"&nbsp;": " ", "&bull;": "•", "&middot;": "·", "&ndash;": "–", "&mdash;": "–"}
_ENTITY = re.compile("|".join(_ENTITIES))
_UNSEEN = str.maketrans("\u200b\u2060\ufeff", "   ")
# A backslash in front of a sign that Markdown would read. In front of the point behind a number, the point comes first.
_ESCAPED_POINT = re.compile(r"(?<=\d)\\([.)])")
_ESCAPE = re.compile(r"\\(?=[\[\]().%$~\-+!|])")
# Two blanks or a backslash at the end of a line end it for the reader, too.
_HARD_BREAK = re.compile(rf"(?<=\S)(?:\\| (?=  *+[{_BREAKS}]))(?= *+[{_BREAKS}])")
_CODE = re.compile(rf"`([^`{_BREAKS}]+)`")

# [1], [1, 2], [1;2], [1-3] and [1–3], on one line, with the address of a link: [1](https://...) or [[1]](#facts). Models
# also write 【1】, 【1†source】, ［1］ and the mark of a footnote, [^1].
_BLANK = rf"[^\S{_BREAKS}]*+"
_LIST = rf"{_BLANK}\^?\d{{1,4}}(?:{_BLANK}[,;\-–]{_BLANK}\^?\d{{1,4}})*+{_BLANK}"
_NUMBERS = rf"(?:\[{_LIST}\]|［{_LIST}］|【{_LIST}(?:†[^【】{_BREAKS}]{{0,64}}+)?】)"
_LINK = (
    r"\((?=[a-z][a-z0-9+.-]*+://|mailto:|www\.|[#/<]|\.\.?/)(?:[^()\s]++|\([^()\s]*+\))*+"
    rf"(?:{_BLANK}\"[^\"{_BREAKS}]*+\")?\)"
)
_CITATION = re.compile(rf"\[({_NUMBERS})\](?i:{_LINK})|({_NUMBERS})(?i:{_LINK})?")
# What may stand between two citations at one place: "[1], [2] and [3]".
_JOINT = re.compile(rf"{_BLANK}(?:(?:[,;、，；&+\-–]|and|und|et|y|и|と){_BLANK})?")
# Brackets and signs for raised text around nothing but citations.
_AROUND = re.compile(
    "|".join(
        rf"{start}[\s,;]*+{end}" for start, end in ((r"\(", r"\)"), (r"\[", r"\]"), (r"\^", r"\^"), "（）", "【】")
    )
)

# The signs of a quotation, and what a list item starts with: a sign, a number or a letter.
_QUOTED = re.compile(r"\s*+(?:>\s*+)*+")
_COUNTED = r"\d{1,3}(?:\.\d{1,3})*"
_CHINESE = "一二三四五六七八九十"
_ITEM = re.compile(
    rf"(?:(?:[-*+–—−‐]|{_COUNTED}[.)]|\({_COUNTED}\)|[A-Za-z][.)]|\([A-Za-z]\)|\(?[ivxIVX]{{2,4}}\))(?=\s)|[-–—−‐](?=[^\W\d_])"
    rf"|[•◦‣●○∙⁃·・→⇒]|\d{{1,3}}(?:[、．](?!\d)|[.)](?=[{SPACELESS}]))|[（(](?:\d{{1,3}}|[{_CHINESE}]{{1,3}})[)）]"
    rf"|[{_CHINESE}]{{1,3}}、|\d{{1,2}}\ufe0f?\u20e3|[\u2460-\u24ff\u2776-\u2793])\s*+"
)
_COUNT = re.compile(_COUNTED)
# The number reader takes what stands behind an address at the start of a line for the start of that line.
_LINE_OF_ADDRESS = re.compile(rf"[{_BREAKS}](?={_BLANK}[a-z][a-z0-9+.-]{{0,30}}://)", re.IGNORECASE)
# The name of what a line is about: "**North:** ...". Such a line starts a new one.
_NAMED_LINE = re.compile(r"(\*\*|__)(?:(?!\1).){1,80}(?:[:：]\1|\1\s?[:：])")
_HEADING = re.compile(r"#{1,6}\s")
# The number of a section or an item: "## 3. Results", "**1. North**", "**1.** North".
_HEADING_LABEL = re.compile(rf"#{{1,6}}\s\s*+(?:\*\*|__)?({_COUNTED}(?:(?=\s)|[.)](?=\s|\*\*|__)))")
_BOLD_LABEL = re.compile(rf"(?:\*\*|__)({_COUNTED}[.)])(?=\s|\*\*|__)")
_UNDERLINE = re.compile(r"[\s>]*+(?:={3,}+|-{3,}+)\s*+")
_FENCE = re.compile(r"(?:```|~~~)[`~]*+([^`~]*+)")
# A line that is only bold, with any signs behind it.
_BOLD = re.compile(r"(\*{2,3}|_{2,3})((?:(?!\1).)+)\1(\W*+)")
_SENTENCE_ENDS = (".", "!", "?", "…", "。", "！", "？")
# What may stand behind the end of a sentence.
_CLOSERS = " \t\u00a0\u202f*_~`\"'”’»“‘«)]」』”）"
# Emphasis behind the end of a sentence, as in "**Done.** Next", closes it like a bracket.
_CLOSED = re.compile(r"[.!?…。！？][\"'”’»“‘«)\]」』）*_~`]*+")
_AS_BRACKETS, _AS_WIDE_BRACKETS = str.maketrans("*_~`", "))))"), str.maketrans("*_~`", "））））")
# A sentence that is only emphasized words, as "**Speed.**" and "**Speed**." are.
_EMPHASIZED = re.compile(
    rf"(\*{{1,3}}|_{{1,3}})(?=[^\W_])((?:(?!\1)[^\d{_BREAKS}]){{1,60}})(?:(?<=[.!?…。！？])\1|\1[.!?…。！？])\s*+"
)
_SPACELESS_WORDS = re.compile(f"[{SPACELESS}]{{5}}|[{_CHINESE}百千万億兆]")
# Words that only introduce a citation, in brackets behind a sentence, "North leads. (see [1])", or without: "See [1]."
_REFERS = (
    r"(?:[\s,;:：.*_]*+(?i:see|also|cf|compare|e\.g|sources?|refs?|references?|facts?|for\s(?:more\s)?(?:details|information)|for\smore"
    r"|siehe|auch|vgl|quellen?|voir|aussi|véase|ver|también|fuentes?|см|также|источники?|出典|参考|を?参照)(?![^\W\d_]))++[\s,;:：.*_]*+"
)
_ONLY_REFERS = re.compile(rf"[*_]*+[(（]?{_REFERS}[)）]?[*_\s.]*+")
_REFERS_BEHIND = re.compile(rf"[.!?…。！？][\"'”’»“‘«)\]」』）]*+\s*+[*_]*+[(（]{_REFERS}[)）][*_]*+\.?+")


# --------------------------------------------------------------------------- facts


def _line(fact: dict[str, Any]) -> str:
    """A fact as one line. A line break becomes a blank, so that no text can add what looks like another fact."""
    if "text" in fact:
        words = fact["text"]
    else:
        # The names in sorted order, as canonical_bytes has them: requests with the same hash give the same lines.
        words = "; ".join(f"{name}: {_written(fact['values'][name])}" for name in sorted(fact["values"]))
    # Other blanks stay as they are: a no-break or thin blank in "1 200" groups thousands.
    return _BLANK_RUN.sub(lambda run: " " if _BREAK.search(run.group()) else run.group(), words).strip()


def _written(value: str | int | bool | None) -> str:
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


class _Fact:
    """One fact and its line, whose numbers are read once, and only if one is looked for."""

    def __init__(self, given: dict[str, Any], line: str, among: list[_Fact]) -> None:
        """``among`` are all facts of the request."""
        self.id: str = given["id"]
        self.line = line
        self._given: dict[str, Any] = given.get("values", {})
        self._among = among
        among.append(self)

    @cached_property
    def _numbers(self) -> NumberIndex:
        return NumberIndex(self.line)

    @cached_property
    def _percentages(self) -> NumberIndex | None:
        """The plain numbers whose name says that they are percentages or percentage points, written as such."""
        found = []
        for name, value in self._given.items():
            unit = "pp" if _NAMES_POINTS.search(name) else "%" if _NAMES_PERCENT.search(name) else None
            number = None if unit is None else _core_claims._one_number(str(value))
            if number is not None and number.kind == "number":
                found.append(f"{number.text} {unit}")
        return NumberIndex("; ".join(found)) if found else None

    @cached_property
    def not_read(self) -> NotRead:
        return not_read(self.line)

    @cached_property
    def words(self) -> _core_words.Words:
        return _core_words.Words(self.line)

    def has_without_scale(self, number: Number) -> bool:
        return self._numbers.has_without_scale(number)

    def relation(self, number: Number) -> str | None:
        """The closest relation that some number of the fact has to another number."""
        indexes = [self._numbers]
        if number.kind in ("percent", "points") and self._percentages is not None:
            indexes.append(self._percentages)
        found = [relation[0] for index in indexes if (relation := index.relation(number)) is not None]
        return min(found, key=_CLOSEST.index, default=None)

    def has(self, number: Number) -> bool:
        return self.relation(number) == SAME

    def meant(self, given: Number) -> Number | None:
        """The number of the fact that a number of a calculation stands for, as a percentage if its name says so."""
        share = None if self._percentages is None else self._percentages.meant(given)
        return self._numbers.meant(given) if share is None else share

    def has_alone(self, number: Number) -> bool:
        """Whether a number stands in the fact without a word behind it that says what it counts."""
        return self._numbers._has_alone(number)

    @cached_property
    def scales(self) -> frozenset[int]:
        """The scales that the fact names for numbers without one, as in "Revenue ($m)"."""
        return _core_numbers._scales_named(self.line)

    @property
    def decimal_sign(self) -> str | None:
        """The decimal sign that the fact shows or, if it shows none, the only one that the facts show."""
        own = self._numbers.decimal_sign
        signs = {fact._numbers.decimal_sign for fact in self._among} - {None} if own is None else {own}
        return signs.pop() if len(signs) == 1 else None


# --------------------------------------------------------------------------- the answer


@dataclass(frozen=True, slots=True)
class _Citation:
    """One citation of an answer: its place, the numbers it names, and whether a number has no fact."""

    start: int
    end: int
    numbers: tuple[int, ...]
    unknown: bool


@dataclass(slots=True)
class _Unit:
    """A heading, lead-in, table row or sentence of an answer, with the citations that belong to it."""

    kind: str
    start: int
    end: int
    citations: list[_Citation] = field(default_factory=list)
    head: _Unit | None = None  # the head of the table that a row is in

    @property
    def cited(self) -> list[_Citation]:
        """The citations that count for the unit: its own or, for a row without one, those in the head of its table."""
        return self.citations or ([] if self.head is None else self.head.citations)

    @property
    def cites(self) -> list[int]:
        return list(dict.fromkeys(number for citation in self.cited for number in citation.numbers))


@dataclass(frozen=True, slots=True)
class _Answer:
    """What is read from an answer. ``bare`` is its text without citations, list markers and fence words."""

    units: list[_Unit]
    numbers: list[Number]
    bare: str


def _without_markup(answer: str) -> str:
    """The answer with blanks or line breaks for HTML, and without escapes. Every other character keeps its place."""
    text = answer
    if "<!--" in text:
        parts, at = [], 0
        while (start := text.find("<!--", at)) >= 0 and (end := text.find("-->", start + 4)) >= 0:
            comment = "".join(sign if sign in _BREAKS else " " for sign in text[start : end + 3])
            parts += [text[at:start], comment]
            at = end + 3
        text = "".join([*parts, text[at:]])
    if "<" in text:
        lines = text.splitlines(keepends=True)
        text = "".join(_without_tags(*line) for line in zip(lines, _in_tables(lines), strict=True))
    text = _ENTITY.sub(lambda match: _ENTITIES[match.group()].ljust(len(match.group())), text).translate(_UNSEEN)
    lines = text.splitlines(keepends=True)
    broken = zip(lines, _in_tables(lines), strict=True)
    text = "".join(line if in_table else _HARD_BREAK.sub("\n", line) for line, in_table in broken)
    return _ESCAPE.sub(" ", _ESCAPED_POINT.sub(r"\1 ", text))


def _in_tables(lines: list[str]) -> list[bool]:
    """Which lines are in a table: those that start with ``|``, and those with ``|`` next to a rule."""
    found, at = [line.lstrip(" \t>").startswith("|") for line in lines], 0
    while at < len(lines):
        end = at
        while end < len(lines) and "|" in lines[end]:
            end += 1
        if any(map(_is_rule, lines[at:end])):
            found[at:end] = [True] * (end - at)
        at = end + 1
    return found


def _without_tags(line: str, in_table: bool) -> str:
    """A line without its HTML. A row of a table stays on its line."""

    def written(match: re.Match[str]) -> str:
        name = match[1].lower()
        if name not in _BLOCK_TAGS and name not in _OTHER_TAGS:
            return match.group()
        return ("" if in_table or name in _OTHER_TAGS else "\n\n").ljust(len(match.group()))

    return _TAG.sub(written, line)


def _citations(text: str, facts: int) -> list[_Citation] | None:
    """The citations of an answer in order, or ``None`` if they name more numbers than the limit.

    A range has both its ends and the facts between them, so a wide one costs no more than the facts there are.
    Inside code, ``scores[1]`` is none, but ``[1]`` alone is.
    """
    code = [match.span() for match in _CODE.finditer(text) if _CITATION.sub("", match[1]).strip()]
    code_starts = [start for start, _ in code]
    found, named = [], 0
    for match in _CITATION.finditer(text):
        span = bisect.bisect_right(code_starts, match.start()) - 1
        if (span >= 0 and match.start() < code[span][1]) or _is_picture(text, match):
            continue
        numbers: dict[int, None] = {}
        unknown = False
        for item in re.split("[,;]", (match[1] or match[2])[1:-1].partition("†")[0].replace("^", "")):
            ends = [int(end) for end in re.split("[-–]", item)]
            low, high = min(ends), max(ends)
            between = range(max(low + 1, 1), min(high, facts + 1))
            listed = (low,) if low == high else (low, *between, high)
            named += len(listed)
            if named > LIMITS["citations"]:
                return None
            numbers.update(dict.fromkeys(listed))
            unknown = unknown or low < 1 or high > facts
        found.append(_Citation(match.start(), match.end(), tuple(numbers), unknown))
    return found


def _is_picture(text: str, match: re.Match[str]) -> bool:
    """Whether what looks like a citation is a picture, as in ``![1](x.png)``. In ``North wins![1]`` it is none."""
    start, end = match.start(), match.end(1 if match[2] is None else 2)
    if text[start - 1 : start] != "!" or text[end : end + 1] != "(":
        return False
    before = text[max(0, start - 2) : start - 1]
    return not before.isalnum() and before not in tuple(_CLOSERS.strip())


def _joined(text: str, bare: str, citations: list[_Citation]) -> tuple[str, list[_Citation]]:
    """The bare text and the citations when what joins or encloses nothing but citations is a part of these."""
    starts, found = [citation.start for citation in citations], list(citations)
    gaps = [(one.end, other.start) for one, other in zip(citations, citations[1:], strict=False)]
    bare = _blanked(bare, [gap for gap in gaps if gap[1] - gap[0] <= 16 and _JOINT.fullmatch(bare, *gap)])
    around = [match.span() for match in _AROUND.finditer(bare)]
    around = [
        (start, end) for start, end in around if bisect.bisect_left(starts, start) < bisect.bisect_left(starts, end)
    ]
    for start, end in around:
        first, last = bisect.bisect_left(starts, start), bisect.bisect_left(starts, end) - 1
        found[first] = replace(found[first], start=start)
        found[last] = replace(found[last], end=end)
    return _blanked(bare, around), found


def _blanked(text: str, places: Iterable[tuple[int, int]]) -> str:
    """The text with blanks at some places, which are in order. Every other character keeps its place."""
    parts, at = [], 0
    for start, end in places:
        parts += [text[at:start], " " * (end - start)]
        at = end
    return "".join([*parts, text[at:]])


def _is_rule(line: str) -> bool:
    """Whether a line is the rule under the head of a table, such as ``--- | :---:``."""
    signs = line.strip().lstrip(" \t>")
    return "|" in signs and "-" in signs and set(signs) <= set("|:- \t")


def _is_sign(character: str) -> bool:
    """Whether a character is a picture sign such as ✅, or what joins or varies such signs."""
    return unicodedata.category(character) == "So" or character in "\ufe0f\u200d"


def _ends_a_sentence(words: str) -> bool:
    end = len(words)
    while end and (words[end - 1] in _CLOSERS or _is_sign(words[end - 1])):
        end -= 1
    return words[:end].endswith(_SENTENCE_ENDS)


def _is_label(words: str) -> bool:
    """Whether a sentence is a label such as "**Speed.**": emphasized, without a digit, and three words at most.

    In a script without blanks it has four characters at most, and none of a number.
    """
    match = _EMPHASIZED.fullmatch(words)
    return match is not None and len(match[2].split()) <= 3 and _SPACELESS_WORDS.search(match[2]) is None


def _is_bold_line(words: str) -> bool:
    match = _BOLD.fullmatch(words)
    return match is not None and not _ends_a_sentence(match[2] + match[3])


def _has_text(words: str) -> bool:
    return any(map(str.isalnum, words))


def _count_of(match: re.Match[str]) -> tuple[int, ...] | None:
    """The number in a marker or label, as ``(1, 2)`` for "1.2.", or nothing if it has none."""
    written = _COUNT.search(match.group())
    return None if written is None else tuple(map(int, written.group().split(".")))


class _Front:
    """What stands in front of the words of a line: the signs of a quotation, a marker, picture signs, a label."""

    def __init__(self, line: str) -> None:
        self._line = line
        self._start = _QUOTED.match(line).end()
        self._marker = _ITEM.match(line, self._start)
        at = self._start if self._marker is None else self._marker.end()
        self._item = self._marker is not None or _NAMED_LINE.match(line, at) is not None
        if at < len(line) and _is_sign(line[at]):
            self._item = True
            while at < len(line) and (_is_sign(line[at]) or line[at].isspace()):
                at += 1
        self._end = at
        self._label = _HEADING_LABEL.match(line, at) or _BOLD_LABEL.match(line, at)

    def counts(self) -> list[tuple[int, ...]]:
        found = [_count_of(match) for match in (self._marker, self._label) if match is not None]
        return [count for count in found if count is not None]

    def read(self, bare: str, counted: set[tuple[int, ...]]) -> tuple[int, bool, tuple[int, int] | None]:
        """Where the words start, whether the line starts something new, and the place of a number that is a label.

        ``bare`` is the line without its citations, and ``counted`` has the numbers in front of all lines.
        """
        if self._marker is not None and not self._is_one(self._marker, bare, counted):
            return self._start, True, None
        if self._label is None:
            return self._end, self._item, None
        return self._end, True, self._label.span(1) if self._is_one(self._label, bare, counted) else None

    def _is_one(self, match: re.Match[str], bare: str, counted: set[tuple[int, ...]]) -> bool:
        """Whether a marker or label is one, and not the number that the line is about.

        A number is a label if it is part of a count: 1, or next to another one, or the first below one, as 1.1 is
        below 1. In "99. That is the score" and in "1. [1]" it is none.
        """
        rest = bare[match.end() :]
        if _has_text(match.group()) and not _has_text(rest) and rest != self._line[match.end() :]:
            return False
        count = _count_of(match)
        if count is None:
            return True
        above, last = count[:-1], count[-1]
        return (last <= 1 and (not above or above in counted)) or not counted.isdisjoint(
            ((*above, last - 1), (*above, last + 1))
        )


def _may_be_underlined(answer: str, bare: str, start: int, end: int) -> bool:
    """Whether a line above ``===`` or ``---`` is a heading: it ends neither like a sentence nor with a citation."""
    words = answer[start:end].rstrip(" \t*_")
    cited = words.endswith(("]", "】", "］")) and bare[start + len(words) - 1] == " "
    return not cited and not _ends_a_sentence(bare[start:end])


def _blocks(answer: str, bare: str) -> tuple[list[list[Any]], list[tuple[int, int]]]:
    """The headings, table rows and paragraphs of an answer as ``[kind, start, end, line]``, and what is no text.

    ``bare`` is the answer with blanks for its citations. A paragraph goes on until a line without letters and
    digits, a heading, a table, a list item or a code fence. A line with only citations is part of a paragraph
    or starts one. No text are the signs in front of lines and the word of a code fence.
    """
    lines, at = [], 0
    for line in answer.splitlines(keepends=True):
        lines.append((at, line.rstrip(_BREAKS)))
        at += len(line)
    rules = [_is_rule(line) for _, line in lines]
    blocks: list[list[Any]] = []
    hidden: list[tuple[int, int]] = []
    paragraph: list[Any] | None = None  # the block that a plain line goes on with
    single = False  # whether it is one plain line, which a line under it can make a heading
    tabled = headed = under_rule = False
    fronts = [_Front(line) for _, line in lines]
    counted = {count for front in fronts for count in front.counts()}
    for number, (offset, line) in enumerate(lines):
        plain = bare[offset : offset + len(line)]
        front, item, label = fronts[number].read(plain, counted)
        start = offset + front
        end = max(start, offset + len(line.rstrip()))
        words = bare[start:end]
        hidden.append((offset, start))
        if label is not None:
            hidden.append((offset + label[0], offset + label[1]))
            words = _blanked(plain, [label])[front : end - offset]
        under_rule = rules[number] or (under_rule and "|" in words)
        header = not tabled and "|" in words and number + 1 < len(lines) and rules[number + 1]
        tabled = header or under_rule or words.startswith("|")
        fence = _FENCE.fullmatch(words)
        if fence is not None:
            if len(fence[1].split()) <= 1:
                hidden.append((start, end))
            else:
                blocks.append(["text", start, end, offset])
            paragraph = None
            continue
        cites = bare[start:end] != answer[start:end]
        named = _has_text(words)
        headed = (header and (named or cites)) or (headed and tabled and not header)
        if header and headed:
            kind = "head"  # with nothing but citations, too: "|  | [1] | [2] |"
        elif not named:
            if paragraph is not None and single and _UNDERLINE.fullmatch(line):
                if _may_be_underlined(answer, bare, paragraph[1], paragraph[2]):
                    paragraph[0] = "heading"
            if not cites or tabled:
                paragraph = None
                continue
            kind = None
        elif _HEADING.match(words):
            kind = "heading"
        elif tabled:
            kind = "row" if headed else "row without head"
        else:
            kind = "heading" if not cites and _is_bold_line(words) else None
        if kind is not None:
            blocks.append([kind, start, end, offset])
            paragraph = None
        elif paragraph is None or item:
            paragraph = ["text", start, end, offset]
            blocks.append(paragraph)
            single = not item and named
        else:
            paragraph[2] = end
            single = False
    return blocks, hidden


def _units(bare: str, blocks: list[list[Any]], citations: list[_Citation]) -> tuple[list[_Unit], list[tuple[int, int]]]:
    """The units of the blocks in order, and for each block where its units start and end in that list.

    A label such as "**Speed.**" is a unit together with the sentence behind it, whose citations are then those of both.
    """
    starts = [citation.start for citation in citations]

    def cites(start: int, end: int) -> bool:
        return bisect.bisect_left(starts, start) < bisect.bisect_left(starts, end)

    units: list[_Unit] = []
    ranges = []
    head = None
    for kind, start, end, _ in blocks:
        first = len(units)
        labeled = False
        if kind == "text":
            # A line break inside a paragraph ends no sentence, even where a citation was all that the line had.
            part = bare[start:end].translate(_ONE_LINE)
            if not part.isascii():
                part = "".join(" " if _is_sign(sign) or sign in "†‡" else sign for sign in part)
            part = _CLOSED.sub(
                lambda match: match.group().translate(
                    _AS_BRACKETS if match.group()[0] in ".!?…" else _AS_WIDE_BRACKETS
                ),
                part,
            )
            # The sentence ends behind such words, with the sign that stood in front of them.
            part = _REFERS_BEHIND.sub(
                lambda match, at=start: (
                    match.group()[0].rjust(len(match.group()))
                    if cites(at + match.start(), at + match.end())
                    else match.group()
                ),
                part,
            )
            spans = [(start + left, start + right) for left, right in _core_claims.sentences(part)]
        else:
            spans = [(start, end)]
        for (left, right), behind in zip(spans, [*(left for left, _ in spans[1:]), end], strict=False):
            words = bare[left:right]
            goes_on, named = len(units) > first, _has_text(words)
            if goes_on and named and _ONLY_REFERS.fullmatch(words) and cites(left, behind):  # "See [1]."
                units[-1].end = right
                continue
            if goes_on and (not named or (labeled and not cites(units[-1].start, left))):
                units[-1].end = right  # a full stop behind a citation, for example, or what a label is about
            elif kind == "head" or named:
                units.append(_Unit("heading" if kind == "head" else kind.removesuffix(" without head"), left, right))
            else:
                continue
            if kind == "text":
                labeled = (labeled and not named) or _is_label(words)
                units[-1].kind = _kind_of(bare[units[-1].start : right])
        if kind == "head":
            head = units[-1]
        elif kind == "row":
            units[-1].head = head
        ranges.append((first, len(units)))
    return units, ranges


def _kind_of(words: str) -> str:
    ended = words.replace("*", " ").replace("_", " ").rstrip().endswith((":", "："))
    return "lead_in" if ended else "sentence"


def _give_out(
    citations: list[_Citation], units: list[_Unit], blocks: list[list[Any]], ranges: list[tuple[int, int]]
) -> None:
    """Give every citation to one unit, and let the unit reach over it.

    It is the last unit of its block that starts before it, or else the first one of the block. A block without a
    unit gives its citations to the unit before it.
    """
    if not units:
        return
    starts = [unit.start for unit in units]  # as they are before any unit reaches further
    block_starts = [start for _, start, _, _ in blocks]
    for citation in citations:
        block = bisect.bisect_right(block_starts, citation.start) - 1
        first, last = ranges[block] if block >= 0 and citation.start < blocks[block][2] else (0, 0)
        if first < last:
            place = max(first, bisect.bisect_right(starts, citation.start, first, last) - 1)
        else:
            place = max(0, bisect.bisect_right(starts, citation.start) - 1)
        unit = units[place]
        unit.citations.append(citation)
        unit.start, unit.end = min(unit.start, citation.start), max(unit.end, citation.end)


def _apart(bare: str, blocks: list[list[Any]], citations: list[_Citation]) -> str:
    """The text with a NUL in front of it, for the line break in front of each block, and for each citation.

    So no date is read across two blocks, as from a heading that ends in "May" and a line under it that starts with 5,
    and no number is taken for the marker of a list item: the markers are gone already.
    """
    signs = ["\x00", *bare]
    for _, _, _, line in blocks:
        signs[line] = "\x00"
    for citation in citations:
        signs[citation.start + 1] = "\x00"
    return _LINE_OF_ADDRESS.sub("\x00", "".join(signs))


def _read(answer: str, facts: int) -> tuple[dict[str, Any] | None, _Answer | None]:
    """Why an answer is refused, or what is read from it."""
    text = _without_markup(answer)
    citations = _citations(text, facts)
    if citations is None:
        return _core_requests.refusal("too_many_citations", "/answer", LIMITS["citations"]), None
    bare = _blanked(text, ((citation.start, citation.end) for citation in citations))
    bare, citations = _joined(text, bare, citations)
    blocks, hidden = _blocks(text, bare)
    bare = _blanked(bare, hidden)
    units, ranges = _units(bare, blocks, citations)
    if len(units) > LIMITS["answer_units"]:
        return _core_requests.refusal("too_many_units", "/answer", LIMITS["answer_units"]), None
    bare = _apart(bare, blocks, citations)
    # All numbers at once, because the whole text shows how it writes decimals.
    numbers = [replace(number, start=number.start - 1, end=number.end - 1) for number in read_numbers(bare)]
    if len(numbers) > LIMITS["answer_numbers"]:
        return _core_requests.refusal("too_many_numbers", "/answer", LIMITS["answer_numbers"]), None
    _give_out(citations, units, blocks, ranges)
    return None, _Answer(units, numbers, bare)


# --------------------------------------------------------------------------- judging


# The result of a calculation, how certain it is, and the numbers of the facts its inputs are from.
_Results = list[tuple[Number, str, frozenset[int]]]


class _Scope(_core_claims._Numbers):
    """Where the numbers of a unit are looked for: in the facts it cites, then in the others."""

    def __init__(self, facts: dict[int, _Fact], scope: tuple[int, ...], results: _Results) -> None:
        inside = frozenset(scope)
        super().__init__([], [(result, standing) for result, standing, used in results if used <= inside], [])
        self._facts, self._scope, self._inside = facts, scope, inside
        self._elsewhere = [
            (result, used) for result, standing, used in results if standing == SAME and not used <= inside
        ]
        self._against = [
            result
            for result, standing, used in results
            if standing in _core_claims._BESIDE_A_RIGHT_ONE and not used <= inside
        ]

    def _without_scale(self, number: Number) -> bool:
        return any(self._facts[fact].has_without_scale(number) for fact in self._scope)

    @cached_property
    def _not_read(self) -> list[NotRead]:
        return [self._facts[fact].not_read for fact in self._scope]

    @cached_property
    def _said(self) -> _core_words.Said:
        return _core_words.Said(tuple(self._facts[fact].words for fact in self._scope))

    def _judge(self, number: Number) -> tuple[str, str | None, dict[str, Any] | None]:
        """Where a number was found, the code of the finding this leads to, and the fact that shows it."""
        calculated = self._calculated(number)
        if calculated == _core_claims.DOUBTED:
            return "unclear", "number_unclear", None
        close: dict[str, int] = {}
        for fact in self._scope:
            found = self._facts[fact].relation(number)
            if found is not None:
                close.setdefault(found, fact)
            if found == SAME:
                break
        if not close.keys().isdisjoint((SAME, ROUNDED)):
            if any(compare_numbers(number, result) == SAME for result in self._against):
                return "unclear", "number_unclear", None  # a calculation from other facts speaks against it
        if SAME in close:
            return "evidence", None, None
        if calculated == SAME:
            return "calculation", "number_from_calculation", None
        for relation in (ROUNDED, UNCLEAR):
            if relation in close:
                if relation == ROUNDED and _core_claims._has_years_elsewhere(number, (self._facts[fact]._numbers for fact in self._scope)):
                    return UNCLEAR, "number_unclear", {"fact_number": close[relation]}
                return relation, f"number_{relation}", {"fact_number": close[relation]}
        if calculated is not None:
            return "unclear", "number_unclear", None
        other = self._other_fact(number)
        if other is not None:
            return "other_fact", "number_in_other_fact", {"fact_number": other}
        if NAMED in close:
            return "unclear", "number_unclear", {"fact_number": close[NAMED]}
        return self._judge_missing(number)

    def _other_fact(self, number: Number) -> int | None:
        """The first fact outside the scope that has the number, or that a calculation with this result uses."""
        for name, fact in self._facts.items():
            if name not in self._inside and fact.has(number):
                return name
        for result, used in self._elsewhere:
            if compare_numbers(number, result) == SAME:
                return min(used - self._inside)
        return None


def _calculations(
    given: list[dict[str, Any]], stated: list[Number], facts: dict[int, _Fact]
) -> tuple[_Results, list[dict[str, Any]]]:
    """The results of the calculations that hold, and the findings about the others."""
    results: _Results = []
    findings = []
    judged = _core_claims._calculations(given, stated, facts, "fact_number")
    for index, (calculation, (code, number, standing)) in enumerate(zip(given, judged, strict=True)):
        used = frozenset(source["fact_number"] for source in calculation["inputs"].values())
        if code is not None:
            findings.append(_core_claims._finding(code, f"/calculations/{index}"))
        elif number is not None:
            results.append((number, standing, used))
    return results, findings


def _judge(
    answer: str, read: _Answer, facts: dict[int, _Fact], results: _Results
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Every number of an answer with where it was found, and the findings about its units."""
    starts = [unit.start for unit in read.units]
    numbers_of: list[list[Number]] = [[] for _ in read.units]
    outside: list[Number] = []  # every number should be in a unit; one that is not would be judged with all facts
    for number in read.numbers:
        place = bisect.bisect_right(starts, number.start) - 1
        (numbers_of[place] if place >= 0 and number.start < read.units[place].end else outside).append(number)
    every = tuple(facts)
    scopes: dict[tuple[int, ...], _Scope] = {}
    rows: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []

    def found_at(code: str, start: int, end: int, seen: dict[str, Any] | None = None) -> None:
        findings.append(_core_claims._finding(code, "/answer", (start, end, answer[start:end]), seen))

    for unit, numbers in zip([*read.units, None], [*numbers_of, outside], strict=True):
        for citation in [] if unit is None else unit.citations:
            if citation.unknown:
                found_at("citation_unknown", citation.start, citation.end)
        if unit is not None and unit.kind in ("sentence", "row") and not unit.cited:
            found_at("sentence_uncited", unit.start, unit.end)
        if not numbers:
            continue
        citations = [] if unit is None else unit.cited
        cited = {number for citation in citations for number in citation.numbers if number in facts}
        scope = tuple(sorted(cited)) or every
        if scope not in scopes:
            scopes[scope] = _Scope(facts, scope, results)
        for number in numbers:
            found, code, seen = scopes[scope].judge(number, answer)
            rows.append(
                {
                    "text": answer[number.start : number.end],
                    "start": number.start,
                    "end": number.end,
                    "kind": _core_claims._kind_of(number),
                    "found": found,
                }
            )
            if code is not None:
                found_at(code, number.start, number.end, seen)
    return sorted(rows, key=lambda row: row["start"]), findings


# --------------------------------------------------------------------------- requests


def schemas() -> dict[str, dict[str, Any]]:
    """The JSON Schemas of the request and the result of ``number_facts`` and ``check_answer``."""
    return {operation: {"request": request, "result": _RESULTS[operation]} for operation, request in _REQUESTS.items()}


def _request_schemas() -> dict[str, dict[str, Any]]:
    record, listing, text, integer, either, described = (
        _core_requests.record,
        _core_requests.listing,
        _core_requests.text,
        _core_requests.integer,
        _core_requests.either,
        _core_requests.described,
    )
    given = text(LIMITS["id_characters"], 1)
    written = text(LIMITS["fact_characters"])
    value = either(_core_requests.NULL, written, integer(-_core_requests.MAX_INTEGER), _core_requests.BOOLEAN)
    values = {
        **_core_requests.mapping(value, name=LIMITS["id_characters"], most=LIMITS["values_per_fact"], least=1),
        "propertyNames": text(LIMITS["id_characters"], 1),
    }
    name = described(given, "Your name for the fact, different for every one.")
    facts = described(
        listing(
            either(
                described(
                    record(id=name, text=described(written, "The fact in words, not blank.")), "A fact as a text."
                ),
                described(
                    record(
                        id=name,
                        values=described(
                            values,
                            "The fact as named values: text, whole numbers, true, false or null. Write a decimal as "
                            "text. A name such as share_pct or change_pp says that its number is a percentage or "
                            "percentage points.",
                        ),
                    ),
                    "A fact as named values.",
                ),
            ),
            LIMITS["facts"],
        ),
        "The facts, which are numbered from 1 in this order.",
    )
    calculation = _core_claims._calculation_shape(
        fact_number=described(integer(1, LIMITS["facts"]), "The number of the fact that has this number.")
    )
    fields = {
        "number_facts": {},
        "check_answer": {
            "answer": described(
                text(LIMITS["answer_characters"]),
                "The answer in plain text or Markdown. It cites facts by their numbers, as [1], [1, 2] or [1-3]; "
                "【1】, 【1†name】, ［1］ and [^1] count too.",
            ),
            "calculations": described(
                listing(calculation, LIMITS["calculations_per_answer"]),
                "For numbers of the answer that are not in a fact but follow from numbers of facts.",
            ),
        },
    }
    purposes = {
        "number_facts": "Gives each fact a number and writes it as one line. Use it before a model is asked to "
        "answer from facts: put prompt_text into the prompt and have the answer cite the numbers. It does not check "
        "the facts.",
        "check_answer": "Decides for each sentence and table row of an answer whether it cites a fact, and whether "
        "its numbers are in the facts it cites or follow from a calculation. Use it on an answer to the facts that "
        "number_facts numbered, with the same facts. It does not check that a sentence follows from the fact it "
        "cites, or that no important fact was left out.",
    }
    return {
        operation: _core_requests.document(
            described(
                record(schema_version=_core_requests.request_version(operation), facts=facts, **own),
                purposes[operation],
            )
        )
        for operation, own in fields.items()
    }


def _result_schemas() -> dict[str, dict[str, Any]]:
    """The shapes of the results. Like those of the claims, they name no limit of a request."""
    record, listing, choice, described, explained = (
        _core_requests.record,
        _core_requests.listing,
        _core_requests.choice,
        _core_requests.described,
        _core_requests.explained,
    )
    text, natural, positive = _core_requests.text(), _core_requests.integer(), _core_requests.integer(1)
    digest = _core_claims._DIGEST
    unit = record(
        kind=explained(
            "What part of the answer it is.",
            {
                "heading": "a heading or the head of a table",
                "lead_in": "a sentence that ends with a colon",
                "row": "a table row",
                "sentence": "any other sentence",
            },
        ),
        start=described(natural, "Where the part starts in the answer, in Unicode code points from 0."),
        end=described(natural, "Where it ends, not included, in Unicode code points."),
        cites=described(
            listing(natural),
            "The numbers that the part cites; a table row without a citation has those of the head of its table.",
        ),
    )
    number = _core_claims._number_shape(
        {
            "evidence": "in a cited fact, or in any fact where none is cited",
            "calculation": "it is the result of a recorded calculation",
            "rounded": "a cited fact has a more exact number that rounds to it",
            "unclear": "it may be in a fact or follow from one, as the finding number_unclear says",
            "other_fact": "in a fact that is not cited, or the result of a calculation that uses one",
            "maybe_computed": "not found, but it could follow from numbers of the cited facts",
            "nowhere": "not found",
        }
    )
    seen = record(fact_number=described(positive, "The fact that shows what was found."))
    checked = explained(
        "What was checked.",
        {
            "citations": "what the parts of the answer cite",
            "numbers": "the numbers of the answer",
            "calculations": "the recorded calculations",
        },
    )
    return {
        "number_facts": _core_claims._result_shape(
            "number_facts",
            facts=listing(record(fact_number=positive, id=text, text=text)),
            prompt_text=text,
        ),
        "check_answer": _core_claims._result_shape(
            "check_answer",
            outcome=_core_claims._outcome_shape("The highest level among the findings."),
            facts=listing(record(fact_number=positive, id=text, sha256=digest)),
            findings=listing(_core_claims._finding_shape(seen)),
            units=listing(unit),
            numbers=listing(number),
            checked=described(listing(checked), "What was checked."),
            not_checked=described(listing(choice(*_core_claims._GAPS)), "What the check says nothing about."),
        ),
    }


_REQUESTS = _request_schemas()
_RESULTS = _result_schemas()


def _prepared(operation: str, request: Any) -> tuple[dict[str, Any] | None, dict[int, _Fact]]:
    """Why a request is refused, or its facts by their numbers."""
    refused = _core_requests.shape_refusal(request, _REQUESTS[operation])
    refused = refused or _core_requests.repeated_id(request["facts"], "/facts")
    if refused:
        return refused, {}
    facts: dict[int, _Fact] = {}
    among: list[_Fact] = []
    for index, given in enumerate(request["facts"]):
        line = _line(given)
        if not any(map(str.isalnum, line)):
            return _core_requests.refusal("too_short", f"/facts/{index}", 1), {}
        if len(line) > LIMITS["fact_characters"]:
            return _core_requests.refusal("too_long", f"/facts/{index}", LIMITS["fact_characters"]), {}
        facts[index + 1] = _Fact(given, line, among)
    if sum(len(fact.line.encode("utf-8")) for fact in facts.values()) > LIMITS["fact_bytes"]:
        return _core_requests.refusal("too_much_text", "/facts", LIMITS["fact_bytes"]), {}
    return None, facts


def number_facts(request: Any) -> dict[str, Any]:
    """Number some facts for a prompt and write each as one line.

    ``request`` and the result are JSON values with the shapes ``schemas()["number_facts"]`` gives. A fact is a
    text or named values. ``prompt_text`` holds the lines to put into a prompt; an answer to it cites them by
    their numbers and is checked by ``check_answer`` with the same facts. No request raises.
    """
    refused, facts = _prepared("number_facts", request)
    if refused is not None:
        return _core_requests.result("number_facts", request, refused, facts=[], prompt_text="")
    rows = [{"fact_number": number, "id": fact.id, "text": f"[{number}] {fact.line}"} for number, fact in facts.items()]
    return _core_requests.result(
        "number_facts", request, None, facts=rows, prompt_text="\n".join(row["text"] for row in rows)
    )


def check_answer(request: Any) -> dict[str, Any]:
    """Check an answer against the numbered facts that it cites.

    ``request`` and the result are JSON values with the shapes ``schemas()["check_answer"]`` gives. The result
    holds the headings, lead-ins, table rows and sentences of the answer with what each cites; findings, each with
    a code of ``FINDINGS``, its place and one next step; where every number was found; and what was and was not
    checked. A number found in a fact is not checked to mean the same there. The best outcome is ``no_findings``.
    A request of the wrong form or over a limit is refused; no request raises.
    """
    refused, facts = _prepared("check_answer", request)
    read = None
    if refused is None:
        refused, read = _read(request["answer"], len(facts))
    if read is None:
        return _core_requests.result(
            "check_answer",
            request,
            refused,
            outcome="refused",
            facts=[],
            findings=[],
            units=[],
            numbers=[],
            checked=[],
            not_checked=[],
        )
    results, findings = _calculations(request["calculations"], read.numbers, facts)
    if not read.units:
        findings.append(_core_claims._finding("answer_blank", "/answer"))
    rows, found = _judge(request["answer"], read, facts, results)
    findings = _core_claims._with_unneeded(findings + found, rows)
    calculated = bool(request["calculations"])
    checks = {"citations": True, "numbers": rows, "calculations": calculated}
    return _core_requests.result(
        "check_answer",
        request,
        None,
        outcome=_core_claims._outcome(findings),
        facts=[
            {"fact_number": number, "id": fact.id, "sha256": _core_requests.text_sha256(fact.line)}
            for number, fact in facts.items()
        ],
        findings=findings,
        units=[
            {
                "kind": unit.kind,
                "start": unit.start,
                "end": unit.end,
                "cites": unit.cites,
            }
            for unit in read.units
        ],
        numbers=rows,
        checked=[name for name, applies in checks.items() if applies],
        not_checked=_core_claims._unchecked(
            read.bare,
            bool(rows),
            "omissions",
            *(
                ["headings"]
                if any(unit.kind in ("heading", "lead_in") and not unit.cites for unit in read.units)
                else []
            ),
            *(["choice_of_calculation"] if calculated else []),
        ),
    )
