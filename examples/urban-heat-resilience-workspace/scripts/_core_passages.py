#!/usr/bin/env python3
"""The parts of some texts that fit a question: one excerpt of a body, or a few passages of several texts.

``excerpt`` returns one window of one body, the one that shows the most telling words of a query.
``find_passages`` returns up to a number of passages of several texts, none of which overlaps another.
``split_words`` gives the words of a text in the form in which they are compared. ``schemas`` gives the shape of the
request and the result of ``find_passages``; ``LIMITS`` and ``REFUSALS`` are in ``_core_claims``.

Nothing here reads a file, a clock or a network. Passages are chosen by the words they share with the question, and
no result says that one of them answers it. The texts in a result come from the request. Whoever shows them to a
model treats them as data.
"""

from __future__ import annotations

import bisect
import math
import re
from collections import Counter, deque
from collections.abc import Callable, Container, Iterable, Iterator
from functools import lru_cache
from typing import Any

import _core_claims
import _core_quotes
import _core_requests
from _core_claims import LIMITS
from _core_numbers import SPACELESS

# Characters per part of a text when counting how widely a word is spread.
_PART = 512
# A shorter rest beside a passage is not looked at again.
_SMALLEST_REST = 32
# So many words of a question are looked for inside other words, and none that is shorter than this.
_MOST_PARTS, _SHORTEST_PART = 128, 3
# A longer word is not shown for a part of it whose place in it is not known.
_LONGEST_SHOWN = 128
# So many different words are remembered with the parts in them.
_REMEMBERED = 4096
# A passage gives up so many characters at each of its ends at most, so that it does not end inside a word or number.
_MOST_TRIMMED = 128
# One blank or line end at an end of a part of a text, if there is one.
# Signs that choose between pictures of one character and are no part of a word that is looked for.
_VARIATIONS = re.compile("[\ufe00-\ufe0f\U000e0100-\U000e01ef]")

# Called with some words, it yields (start, end, word) of their matches, in the order of both starts and ends.
_Matches = Callable[[Container[Any]], Iterator[tuple[int, int, Any]]]


# --------------------------------------------------------------------------- words


@lru_cache(maxsize=1)
def _patterns() -> tuple[re.Pattern[str], re.Pattern[str], re.Pattern[str]]:
    """What a word is, what its pieces are, and what one character with its marks is. Made when first needed.

    A piece is a run of characters of a script without blanks, or a run of others that starts with a word character.
    """
    marks = _core_claims._marks() + "\uff9e\uff9f"  # the voicing signs of half-width katakana belong to a character too
    return (
        re.compile(rf"\w[\w{marks}]*+"),
        re.compile(rf"([{SPACELESS}][{SPACELESS}{marks}]*+)|(?![{SPACELESS}])\w[^{SPACELESS}]*+"),
        re.compile(rf"[\s\S][{marks}]*+"),
    )


def _compared(word: str) -> str:
    """The form in which a word is compared: NFKC, then without letter case."""
    if word.isascii():
        return word.lower()  # the same, and much faster
    return _core_quotes._nfkc(_VARIATIONS.sub("", word)).casefold()


def _words(text: str, alone: Container[str] = ()) -> Iterator[tuple[int, int, str]]:
    """(start, end, compared form) of every word of a text, in the order of both starts and ends.

    A word is a run of letters, digits, ``_`` and combining marks that starts with none of the marks. Scripts without
    blanks have no word ends: a run of their characters, each with its marks, counts as its overlapping pairs, and a
    run of one as that one. The characters in ``alone`` count by themselves in every run as well.
    """
    word_of, piece_of, character_of = _patterns()
    for match in word_of.finditer(text):
        word = match.group()
        if word.isascii() or _core_claims._SPACELESS.search(word) is None:
            yield match.start(), match.end(), _compared(word)
            continue
        for piece in piece_of.finditer(text, match.start(), match.end()):
            if piece[1] is None:
                yield *piece.span(), _compared(piece[0])
                continue
            starts = [character.start() for character in character_of.finditer(text, *piece.span())] + [piece.end()]
            for start, end, end_of_pair in zip(starts, starts[1:], [*starts[2:], None], strict=False):
                if len(starts) == 2 or (alone and _compared(text[start:end]) in alone):
                    yield start, end, _compared(text[start:end])
                if end_of_pair is not None:
                    yield start, end_of_pair, _compared(text[start:end_of_pair])


def split_words(text: str) -> list[str]:
    """The words of a text in order, with repeats, in the form in which they are compared."""
    return [word for _start_of, _end, word in _words(text)]


class _Part:
    """A word of a question that is looked for inside other words, and which of the others hold it."""

    def __init__(self, number: int, term: str, terms: Iterable[str]) -> None:
        self.number, self.term = number, term
        self.as_written = re.compile(re.escape(term), re.IGNORECASE)
        self.holders = frozenset(other for other in terms if term in other and other != term)


def _parts(text: str, parts: list[_Part]) -> Iterator[tuple[int, int, int]]:
    """(start, end, number) of the parts that stand inside the words of a text, in the order of starts and ends.

    ``parts`` come with the longest first. In each word the first place of a part counts, and none that lies inside
    another. A part is looked for in the compared form of a word. A place there need not be the same place in the
    text, as with "ß" or "ﬁ", so it is looked for once more in the word as written, without regard to letter case.
    Where it is not found there, the whole word is its place, unless that is very long.
    """
    known: dict[str, list[tuple[int, int, int]]] = {}
    for start, end, compared in _words(text):
        word = text[start:end]
        if word not in known:
            if len(known) >= _REMEMBERED:
                known.clear()
            found, hits = set(), []
            for part in parts:
                if part.term in compared and part.holders.isdisjoint(found):
                    found.add(part.term)
                    place = part.as_written.search(word)
                    if place is not None:
                        hits.append((place.start(), -place.end(), part.number))
                    elif len(word) <= _LONGEST_SHOWN:
                        hits.append((0, -len(word), part.number))
            known[word], last = [], 0
            for first, stop, number in sorted(hits):
                if -stop > last:
                    last = -stop
                    known[word].append((first, last, number))
        for first, stop, number in known[word]:
            yield start + first, start + stop, number


# --------------------------------------------------------------------------- the search for the best window


def _held(matches: Iterable[tuple[int, int, Any]]) -> Counter[Any]:
    """In how many parts of a text each word of some matches stands."""
    held: Counter[Any] = Counter()
    seen: dict[Any, int] = {}
    for start, _end, word in matches:
        if seen.get(word) != start // _PART:
            seen[word] = start // _PART
            held[word] += 1
    return held


def _weights(held: Counter[Any], total: int) -> dict[Any, int]:
    """The weight of each word: the fewer of ``total`` parts hold it, the more. Whole weights keep scores exact."""
    return {word: round(1000 * math.log(1 + (total - parts + 0.5) / (parts + 0.5))) for word, parts in held.items()}


def _telling(weights: dict[Any, int], words: Iterable[Any]) -> set[Any]:
    """The words that count at least half as much as the rarest of them."""
    rarest = max(weights[word] for word in words)
    return {word for word in words if weights[word] * 2 >= rarest}


def _windows(
    matches: _Matches, weights: dict[Any, int], anchors: Container[Any], low: int, high: int, width: int
) -> Iterator[tuple[int, int]]:
    """Yield (score, start) of the window that each match of a word of ``anchors`` opens, in order.

    ``matches`` yields the matches between ``low`` and ``high``. A window opens a third of its width before its match,
    but not before ``low``, and no later than the last window that ends at ``high``. Its score adds up the weights of
    the words whose matches lie whole in it, and each repeat counts half as much as the one before.
    """
    latest, lead = max(low, high - width), width // 3
    shown: Counter[Any] = Counter()
    window: deque[tuple[int, Any]] = deque()
    score = 0
    entering = matches(weights)
    upcoming = next(entering, None)
    for position, _end, _word in matches(anchors):
        start = max(low, min(position - lead, latest))
        while window and window[0][0] < start:
            word = window.popleft()[1]
            shown[word] -= 1
            score -= weights[word] >> shown[word]
        while upcoming is not None and upcoming[1] <= start + width:
            if upcoming[0] >= start:
                word = upcoming[2]
                score += weights[word] >> shown[word]
                shown[word] += 1
                window.append((upcoming[0], word))
            upcoming = next(entering, None)
        yield score, start


# --------------------------------------------------------------------------- one excerpt


def _start(body: str, terms: list[str], width: int) -> int:
    """Return where the excerpt that shows the most telling query words starts.

    The fewer parts of the body hold a word, the more it counts, so words that recur
    throughout cannot keep the excerpt at the top. Each repeat counts half as much as
    the one before. An excerpt opens a third of its width before a telling word, one
    that counts at least half as much as the rarest, or earlier where the body ends too
    soon to fill it. Placed on a common word further up, it could end right after the
    match and lose the text that qualifies it. Whole weights keep the running score
    exact, so equal excerpts compare equal and the earliest wins.
    """
    latest = len(body) - width
    if latest <= 0:
        return 0

    def matches(words):
        # Reads the body again for each use: a list could far outgrow a source that repeats one word.
        for match in re.finditer(r"\w+", body):
            if (word := match.group().lower()) in words:
                yield match.start(), match.end(), word

    held = _held(matches({term.lower() for term in terms}))
    if not held:
        # Text without spaces, and parts of words, match only as substrings.
        found = min(
            (match.start() for term in terms if (match := re.search(re.escape(term), body, re.IGNORECASE)) is not None),
            default=0,
        )
        return max(0, min(found - width // 3, latest))
    weights = _weights(held, len(body) // _PART + 1)
    windows = _windows(matches, weights, _telling(weights, weights), 0, len(body), width)
    return max(windows, key=lambda window: window[0])[1]


def excerpt(body: str, query: str, *, width: int = 1200) -> dict[str, Any]:
    """The window of ``width`` characters of a body that shows the most telling of the first 128 words of a query.

    A body over 16 MiB, a query without 1 to 4096 characters and a width outside 128 to 4096 raise
    ``ValueError('excerpt_input_bound')``.
    """
    if (
        type(body) is not str
        or len(body.encode("utf-8")) > 16_777_216
        or type(query) is not str
        or not 1 <= len(query) <= 4096
        or type(width) is not int
        or not 128 <= width <= 4096
    ):
        raise ValueError("excerpt_input_bound")
    terms = re.findall(r"\w+", query, re.UNICODE)[:128]
    start = _start(body, terms, width)
    end = min(len(body), start + width)
    text = body[start:end]
    return {
        "text": text,
        "start_char": start,
        "end_char": end,
        "start_line": body.count("\n", 0, start) + 1,
        "end_line": body.count("\n", 0, max(start, end - 1)) + 1,
        "prefix_omitted": start > 0,
        "suffix_omitted": end < len(body),
        "excerpt_sha256": _core_requests.text_sha256(text),
        "location_basis": "exact_normalized_body",
        "original_location": "not_inferred",
        "semantic_adequacy": "not_evaluated",
    }


# --------------------------------------------------------------------------- several passages


class _Places:
    """The matches of the words of a question in one text, in order: where each starts, how long it is, which word."""

    def __init__(self, text: str, matches: Iterable[tuple[int, int, int]]) -> None:
        self.text = text
        self.written = _core_claims._Text(text)
        self.starts: list[int] = []
        self.lengths: list[int] = []
        self.words: list[int] = []
        for start, end, word in matches:
            self.starts.append(start)
            self.lengths.append(end - start)
            self.words.append(word)
        # The score of the window that each match opens where no end of a stretch is in its way.
        self.scores: list[int] = []

    def inside(self, low: int, high: int) -> tuple[int, int]:
        """The first match that lies whole between ``low`` and ``high``, and the one behind the last."""
        first = bisect.bisect_left(self.starts, low)
        last = bisect.bisect_left(self.starts, high, first)
        while last > first and self.starts[last - 1] + self.lengths[last - 1] > high:
            last -= 1
        return first, last

    def between(self, first: int, last: int) -> _Matches:
        """The matches from number ``first`` to the one before ``last``, as ``_windows`` takes them."""

        def matches(words: Container[int]) -> Iterator[tuple[int, int, int]]:
            for at in range(first, last):
                if self.words[at] in words:
                    yield self.starts[at], self.starts[at] + self.lengths[at], self.words[at]

        return matches


def _offers(places: _Places, weights: dict[int, int], low: int, high: int, width: int) -> Iterator[tuple[int, int]]:
    """Yield (score, start) of the windows of a stretch of a text among which its best one is, in order.

    Their best is the best of ``_windows`` for the matches that lie whole in the stretch, without going through all
    of them again. A window that lies inside the stretch, neither at its start nor at its end, is the same as in the
    whole text, and its score is known. All other matches open the first or the last window of the stretch.
    """
    first, last = places.inside(low, high)
    if first == last:
        return
    here = set(places.words[first:last])
    telling = _telling(weights, here)
    lead, latest = width // 3, max(low, high - width)
    # The matches before ``opened`` open the first window of the stretch, those from ``closing`` on the last one.
    opened = bisect.bisect_right(places.starts, low + lead, first, last)
    closing = bisect.bisect_left(places.starts, latest + lead, opened, last)

    def at_edge(start: int, anchors: range) -> Iterator[tuple[int, int]]:
        if any(places.words[at] in telling for at in anchors):
            shown = places.between(*places.inside(start, min(high, start + width)))
            # The first window holds all of them. There is none where no match is as short as the window.
            yield next(_windows(shown, weights, weights, start, start + width, width), (0, start))[0], start

    yield from at_edge(low, range(first, opened))
    if len(telling) < len(here):
        scores = [places.scores[at] if places.words[at] in telling else -1 for at in range(opened, closing)]
    else:
        scores = places.scores[opened:closing]
    best = max(scores, default=-1)
    if best >= 0:
        yield best, places.starts[opened + scores.index(best)] - lead
    yield from at_edge(latest, range(closing, last))


def _is_inside(text: str, place: int) -> bool:
    """Whether a place in a text has a character on both sides, neither a blank nor of a script without blanks."""
    beside = text[place - 1 : place + 1] if 0 < place < len(text) else " "
    return not any(map(str.isspace, beside)) and _core_claims._SPACELESS.search(beside) is None


def _cuts(text: str, start: int, end: int) -> bool:
    """Whether the check of quotes would say that a part of a text, without a blank at its ends, cuts something.

    A part that starts with the "million" of "5 million" or the 億 of 300億 leaves out its number, which no quote is told.
    One blank at most stands between the parts of a number, so a line of the text has to end with a line feed alone.
    """
    before = start - 1 if start and text[start - 1].isspace() else start
    start += start < end and text[start].isspace()
    end -= start < end and text[end - 1].isspace()
    if start == end:
        return False
    if before and text[before - 1].isdecimal():
        if text[before] in _core_claims._LARGE_SIGNS or _core_claims._BELONGS_TO_NUMBER.match(text, before):
            return True
    return _core_claims._cut(text, start, end) is not None or _core_claims._may_cut_number(text, start, end)


def _first_whole(text: str, near: range, far: range, cuts: Callable[[int], bool], blank: int) -> int | None:
    """The first place where nothing is cut, of those ``near`` an end of a passage and then of those farther out.

    Of both, one at a blank comes first, which stands ``blank`` characters from it. The one farther out comes before all
    without a blank where the end is inside a run, for it is the other end of that run.
    """
    near_blanks, far_blanks = (
        [place for place in places if text[place + blank : place + blank + 1].isspace()] for places in (near, far)
    )
    inside = bool(near) and _is_inside(text, near[0])
    ways = (near_blanks, far_blanks, near, far) if inside else (near_blanks, near, far_blanks, far)
    return next((place for places in ways for place in places if not cuts(place)), None)


def _whole_words(places: _Places, start: int, low: int, high: int, width: int) -> tuple[int, int]:
    """The window that starts at a place of a stretch, without parts of words and numbers at its ends.

    An end that lies inside a run without blanks, or cuts a number such as "1 200" or "5 million", moves inwards over no
    match to the next blank where nothing is cut, else outwards, as far as the width allows, else to a place between two
    signs. Where only a part of what a match belongs to would fit, as of "COVID-19" for the word COVID, the window starts
    later or, if that does not make enough room, leaves this match to another passage, unless it is the only one. An end
    stays where it is if nothing of this is near, as inside a longer run.
    """
    text, raw, place_in_raw = places.text, places.written.raw, places.written.place
    matches = range(*places.inside(start, min(high, start + width)))
    if not matches:
        return start, min(high, start + width)

    def cut_before(place: int) -> bool:
        return _cuts(raw, place_in_raw(place), len(raw))

    def cut_behind(place: int) -> bool:
        return _cuts(raw, 0, place_in_raw(place))

    def ends(matches: range) -> tuple[int, int | None, int]:
        """Where the matches start and end, and where the window starts for them, if it can start with nothing cut."""
        opens, closes = places.starts[matches[0]], places.starts[matches[-1]] + places.lengths[matches[-1]]
        if not (_is_inside(text, start) or cut_before(start)):
            return opens, start, closes
        inwards = range(start, min(opens, start + _MOST_TRIMMED) + 1)
        outwards = range(start - 1, max(low, start - _MOST_TRIMMED, closes - width) - 1, -1)
        return opens, _first_whole(text, inwards, outwards, cut_before, -1), closes

    def closing(begin: int, closes: int) -> int | None:
        """Where a window ends with nothing cut, if it can."""
        end = min(high, start + width, begin + width)
        if not (_is_inside(text, end) or cut_behind(end)):
            return end
        inwards = range(end, max(closes, end - _MOST_TRIMMED) - 1, -1)
        outwards = range(end + 1, min(high, begin + width, end + _MOST_TRIMMED) + 1)
        return _first_whole(text, inwards, outwards, cut_behind, 0)

    left = matches
    while left:
        opens, begin, closes = ends(left)
        if begin is None:
            if opens - start > _MOST_TRIMMED:
                break
            left = left[1:]
            continue
        end = closing(begin, closes)
        if end is not None:
            return begin, end
        end = min(high, start + width, begin + width)
        if end - closes > _MOST_TRIMMED:
            break
        later = _first_whole(text, range(end + 1, min(high, closes + _MOST_TRIMMED) + 1), range(0), cut_behind, 0)
        if later is not None:
            begin = _first_whole(text, range(max(begin, later - width), opens + 1), range(0), cut_before, -1)
            if begin is not None:
                return begin, later
        left = left[:-1]
    # With all matches: each end where nothing is cut, or else where it is.
    _opens, begin, closes = ends(matches)
    begin = start if begin is None else begin
    end = closing(begin, closes)
    return begin, min(high, start + width, begin + width) if end is None else end


def _picked(found: list[_Places], weights: dict[int, int], width: int, count: int) -> list[tuple[int, int, int]]:
    """(text, start, end) of up to ``count`` passages that do not overlap, in the order in which they are picked."""
    same: dict[int, int] = {}  # one object for each score, not one for each match
    for places in found:
        windows = _windows(places.between(0, len(places.starts)), weights, weights, 0, len(places.text), width)
        places.scores = [same.setdefault(score, score) for score, _start_of in windows]
    # Free stretches that have a match, each with its best window first: score, text and start, the last two negated
    # so that the earlier text and then the earlier place win a tie.
    free: list[tuple[int, int, int, int, int]] = []

    def offer(index: int, low: int, high: int) -> None:
        best = max(_offers(found[index], weights, low, high, width), key=lambda window: window[0], default=None)
        if best is not None:
            free.append((best[0], -index, -best[1], low, high))

    for index, places in enumerate(found):
        offer(index, 0, len(places.text))
    picked: list[tuple[int, int, int]] = []
    while free and len(picked) < count:
        top = max(free)
        free.remove(top)
        _score, index, start, low, high = top
        index, start = -index, -start
        start, end = _whole_words(found[index], start, low, high, width)
        picked.append((index, start, end))
        for left, right in ((low, start), (end, high)):
            if right - left >= _SMALLEST_REST:
                offer(index, left, right)
    return picked


def _request_shape() -> dict[str, Any]:
    text, integer, described = _core_requests.text, _core_requests.integer, _core_requests.described
    texts = _core_requests.listing(text(LIMITS["text_bytes"]), LIMITS["texts_per_source"], 1)
    shape = described(
        _core_requests.record(
            schema_version=_core_requests.request_version("find_passages"),
            texts=described(
                texts,
                "The texts to search, such as the pages of one source. The result names each by its place from 0. For a "
                "source of check_claims, give its texts in the same order: a passage's text_index, start and end are "
                "then a location in it. Search several sources one by one.",
            ),
            query=described(
                text(LIMITS["query_characters"], 1), "The question, or the words to look for: at least one."
            ),
            width=described(
                integer(128, LIMITS["passage_width"]),
                "The most characters of one passage. Texts of at most width times count characters in total come "
                "back whole, one passage each, however long one of them is.",
            ),
            count=described(
                integer(1, LIMITS["passages"]),
                "The most passages. Texts that come back whole are all returned, however many they are.",
            ),
        ),
        "Picks the passages of some texts that share the most telling words with a question, each an exact slice "
        "with its place, cut between words where that is possible. Use it to cut long texts down to what a model should read; "
        "texts that are short together come back whole. Passages are chosen by shared words; no result says that one of them "
        "answers the question.",
    )
    return _core_requests.document(shape)


def _result_shape() -> dict[str, Any]:
    record, listing, choice = _core_requests.record, _core_requests.listing, _core_requests.choice
    described = _core_requests.described
    text, natural, digest = _core_requests.text(), _core_requests.integer(), _core_claims._DIGEST
    passage = record(
        text_index=described(natural, "Which of the request's texts, counted from 0."),
        start=described(natural, "Where the passage starts in that text, in Unicode code points from 0."),
        end=described(natural, "Where it ends, not included, in Unicode code points."),
        line=described(_core_requests.integer(1), "The line it starts in, counted from 1."),
        text=text,
        sha256=digest,
        matched_words=described(
            listing(text),
            "The words of the question that stand whole in the passage, in the form in which they are compared. "
            "In scripts without blanks they are pairs of characters, or single ones that stand alone. Empty where only parts of "
            "words were found.",
        ),
    )
    return _core_claims._result_shape(
        "find_passages",
        whole=described(_core_requests.BOOLEAN, "true if every text came back whole."),
        texts=listing(record(sha256=digest, characters=natural)),
        passages=listing(passage),
        not_checked=described(listing(choice(*_core_claims._GAPS)), "What the search says nothing about."),
    )


_REQUEST = _request_shape()
_RESULT = _result_shape()


def schemas() -> dict[str, dict[str, Any]]:
    """The JSON Schemas of the request and the result of ``find_passages``."""
    return {"find_passages": {"request": _REQUEST, "result": _RESULT}}


def _prepared(request: Any) -> tuple[dict[str, Any] | None, dict[str, int]]:
    """Why a request is refused, or the words of its question, each with its number in their order."""
    refused = _core_requests.shape_refusal(request, _REQUEST)
    if refused:
        return refused, {}
    if sum(len(text.encode("utf-8")) for text in request["texts"]) > LIMITS["text_bytes"]:
        return _core_requests.refusal("too_much_text", "/texts", LIMITS["text_bytes"]), {}
    words = dict.fromkeys(split_words(request["query"]))
    if not words:
        return _core_requests.refusal("too_short", "/query", 1), {}
    return None, {word: number for number, word in enumerate(words)}


def find_passages(request: Any) -> dict[str, Any]:
    """Return the passages of some texts that fit a question best.

    ``request`` and the result are JSON values with the shapes ``schemas()["find_passages"]`` gives. Texts of at most
    ``width`` times ``count`` characters together come back whole. Else up to ``count`` passages of up to ``width``
    characters are picked, the best first: each an exact slice of its text, cut between words where that is possible, with its
    place, its line and the words of the question that stand whole in it. A word of the question that fewer parts of the texts hold counts more. Where
    none of the words stands in any text, the first 128 of 3 or more characters are looked for inside their words.
    A request of the wrong form or over a limit is refused; no request raises.
    """
    refused, wanted = _prepared(request)
    if refused is not None:
        return _core_requests.result(
            "find_passages", request, refused, whole=False, texts=[], passages=[], not_checked=[]
        )
    texts, width, count = request["texts"], request["width"], request["count"]
    # A question word of one character of a script without blanks would else be found only where nothing is beside it.
    alone = frozenset(word for word in wanted if _core_claims._SPACELESS.match(word) and _patterns()[2].fullmatch(word))
    found = [
        _Places(text, ((start, end, wanted[word]) for start, end, word in _words(text, alone) if word in wanted))
        for text in texts
    ]
    whole = sum(map(len, texts)) <= width * count
    by_parts = not whole and not any(places.starts for places in found)
    if by_parts:
        terms = [word for word in wanted if len(word) >= _SHORTEST_PART][:_MOST_PARTS]
        parts = [_Part(wanted[term], term, terms) for term in sorted(terms, key=len, reverse=True)]
        found = [_Places(text, _parts(text, parts)) for text in texts]
    if whole:
        picked = [(index, 0, len(text)) for index, text in enumerate(texts) if text]
    else:
        held: Counter[int] = Counter()
        for places in found:
            held.update(_held(places.between(0, len(places.starts))(range(len(wanted)))))
        weights = _weights(held, sum(len(text) // _PART + 1 for text in texts))
        picked = _picked(found, weights, width, count)
    words = list(wanted)
    passages = []
    for index, start, end in picked:
        part = texts[index][start:end]
        first, last = found[index].inside(start, end)
        # A part of a word is no word that stands there.
        matched = [] if by_parts else sorted(set(found[index].words[first:last]))
        passages.append(
            {
                "text_index": index,
                "start": start,
                "end": end,
                "line": found[index].written.line(found[index].written.place(start)),
                "text": part,
                "sha256": _core_requests.text_sha256(part),
                "matched_words": [words[number] for number in matched],
            }
        )
    spaceless = not whole and any(_core_claims._SPACELESS.search(text) for text in (request["query"], *texts))
    not_checked = [
        "relevance",
        *(["words_in_scripts_without_spaces"] if spaceless else []),
        *(["whole_words"] if by_parts and passages else []),
    ]
    return _core_requests.result(
        "find_passages",
        request,
        None,
        whole=whole,
        texts=[{"sha256": _core_requests.text_sha256(text), "characters": len(text)} for text in texts],
        passages=passages,
        not_checked=not_checked,
    )
