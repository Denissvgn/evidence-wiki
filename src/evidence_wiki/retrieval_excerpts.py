"""Inert exact body excerpts; owner selection and permission remain separate."""

from __future__ import annotations

import bisect
import re
from itertools import accumulate

from .pack_discovery import owner

# Widths of one passage in characters. Omitted text that is shorter than SMALLEST is not worth a passage of its own.
SMALLEST, USUAL, WIDEST = 128, 768, 4096


def excerpt(body: str, query: str, *, width: int = 1200) -> dict:
    return owner("_core_passages").excerpt(body, query, width=width)


def _free(body: str, shown: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """The stretches of a body between the shown ones, in order."""
    edges = [0, *(edge for span in shown for edge in span), len(body)]
    return [(low, high) for low, high in zip(edges[::2], edges[1::2], strict=True) if low < high]


def _joined(body: str, shown: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """The same stretches in order, where a short gap between two of them, or beside one, is shown as well."""
    result: list[tuple[int, int]] = []
    for low, high in sorted(shown):
        if low < SMALLEST:
            low = 0
        if len(body) - high < SMALLEST:
            high = len(body)
        if result and low - result[-1][1] < SMALLEST:
            low = result.pop()[0]
        result.append((low, high))
    return result


def places_of(body: str, quotes: list[str]) -> list[list[tuple[int, int]]]:
    """Where each quote stands in a body, up to four times, however the blanks between its words are written."""
    words = [match.span() for match in re.finditer(r"\S+", body)]
    text = " ".join(body[start:end] for start, end in words)
    starts = list(accumulate((end - start + 1 for start, end in words), initial=0))

    def original(at):
        word = bisect.bisect_right(starts, at) - 1
        return words[word][0] + at - starts[word]

    result = []
    for quote in quotes:
        wanted, found = " ".join(quote.split()), []
        at = text.find(wanted) if wanted else -1
        while at >= 0 and len(found) < 4:
            found.append((original(at), original(at + len(wanted) - 1) + 1))
            at = text.find(wanted, at + len(wanted))
        result.append(found)
    return result


def spans(body: str, question: str, *, characters: int, places=(), words: str = "") -> list[tuple[int, int]]:
    """Where the parts of a body stand that ``characters`` have room for, the one picked first in front.

    A body that fits is one part. Otherwise ``places`` ``(start, end)`` come first, in at most half of the room: the
    beginning of each that has room for the smallest passage, then as many whole ones as fit. Passages with ``words``
    get what they leave of that half, at least a small part of the rest. Passages with the words of the question take
    what remains, and what they leave shows the body from its beginning. Short gaps are shown too, so slightly more than
    ``characters`` can come back, but not where only the smallest passage was asked for. The same input gives the same
    parts.
    """
    if len(body) <= characters:
        return [(0, len(body))]
    width = min(WIDEST, max(USUAL, characters // 8), characters)
    shown: list[tuple[int, int]] = []
    first = None

    def show(found, room):
        """Show the parts of some stretches that are not shown yet, and return how many characters they have."""
        nonlocal shown, first
        used = 0
        for start, end in found:
            for low, high in _free(body, shown):
                low, high = max(low, start), min(high, end, max(low, start) + room - used)
                if low < high:
                    shown = sorted([*shown, (low, high)])
                    used += high - low
                    first = low if first is None else first
        return used

    def search(query, room, most):
        """Passages of at most ``most`` characters that together about fill the room."""
        free = [stretch for stretch in _free(body, shown) if stretch[1] - stretch[0] >= SMALLEST][:64]
        if not free or room < SMALLEST:
            return []
        count = max(1, round(room / most))
        found = owner("_core_passages").find_passages({"schema_version": "evidence-find-passages-request/v1",
            "texts": [body[low:high] for low, high in free], "query": query[:4096],
            "width": min(WIDEST, max(SMALLEST, room // count)), "count": min(16, count)})
        # A query without a word points to nothing. Every other refusal is a mistake made here.
        if found["refusal"] is not None and found["refusal"]["code"] != "too_short":
            raise ValueError("passage_request_refused")
        return [(free[row["text_index"]][0] + row["start"], free[row["text_index"]][0] + row["end"]) for row in found["passages"]]

    left = characters
    room = characters // 2
    places = list(places)[:room // SMALLEST]
    if places:
        begun = min(2 * SMALLEST, room // len(places))
        # A short place shows what stands around it as well.
        before = [begun // 4 if end - start < begun // 2 else 0 for start, end in places]
        used = show([(max(0, start - lead), start - lead + begun) for (start, _end), lead in zip(places, before, strict=True)], room)
        used += show(sorted(places, key=lambda place: place[1] - place[0]), room - used)
        room, left = room - used, left - used
    if words:
        room = max(room, min(USUAL, left // 4))
        left -= show(search(words, room, min(width, max(SMALLEST, room // 4))), room)
    while found := search(question, left, width):
        left -= show(found, left)
    show(_free(body, shown), left)
    joined = _joined(body, shown) if characters > SMALLEST else shown
    return sorted(joined, key=lambda span: not span[0] <= first < span[1])


def widened(body: str, shown: list[tuple[int, int]], more: int) -> list[tuple[int, int]]:
    """The same parts with ``more`` characters that follow them, the first one served first."""
    bounds = sorted(start for start, _end in shown) + [len(body)]
    result = []
    for start, end in shown:
        added = min(more, bounds[bisect.bisect_left(bounds, end)] - end)
        result.append((start, end + added))
        more -= added
    first = result[0][0]
    return sorted(_joined(body, result), key=lambda span: not span[0] <= first < span[1])
