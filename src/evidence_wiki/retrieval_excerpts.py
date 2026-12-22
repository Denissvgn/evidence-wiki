"""Inert exact body excerpts; owner selection and permission remain separate."""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter, deque

# Characters per part of the body when counting how widely a word is spread.
_PART = 512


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
    lead = width // 3

    def matches(words):
        # Reads the body again for each use: a list could far outgrow a source that repeats one word.
        for match in re.finditer(r'\w+', body):
            if (word := match.group().lower()) in words:
                yield match.start(), match.end(), word

    wanted = {term.lower() for term in terms}
    held, seen = Counter(), {}
    for start, _end, word in matches(wanted):
        if seen.get(word) != start // _PART:
            seen[word] = start // _PART
            held[word] += 1
    if not held:
        # Text without spaces, and parts of words, match only as substrings.
        found = min((match.start() for term in terms
            if (match := re.search(re.escape(term), body, re.IGNORECASE)) is not None), default=0)
        return max(0, min(found - lead, latest))
    total = len(body) // _PART + 1
    weights = {word: round(1000 * math.log(1 + (total - parts + 0.5) / (parts + 0.5)))
        for word, parts in held.items()}
    rarest = max(weights.values())
    telling = {word for word, weight in weights.items() if weight * 2 >= rarest}
    shown, window = Counter(), deque()
    score, best, chosen = 0, -1, 0
    entering = matches(wanted)
    upcoming = next(entering)
    for position, _end, _word in matches(telling):
        start = max(0, min(position - lead, latest))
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
        if score > best:
            best, chosen = score, start
    return chosen


def excerpt(body: str, query: str, *, width: int = 1200) -> dict:
    if (type(body) is not str or len(body.encode('utf-8')) > 16_777_216
            or type(query) is not str or not 1 <= len(query) <= 4096
            or type(width) is not int or not 128 <= width <= 4096):
        raise ValueError('excerpt_input_bound')
    terms = re.findall(r'\w+', query, re.UNICODE)[:128]
    start = _start(body, terms, width)
    end = min(len(body), start + width)
    text = body[start:end]
    return {'text': text, 'start_char': start, 'end_char': end,
        'start_line': body.count('\n', 0, start) + 1,
        'end_line': body.count('\n', 0, max(start, end - 1)) + 1,
        'prefix_omitted': start > 0, 'suffix_omitted': end < len(body),
        'excerpt_sha256': 'sha256:' + hashlib.sha256(text.encode('utf-8')).hexdigest(),
        'location_basis': 'exact_normalized_body', 'original_location': 'not_inferred',
        'semantic_adequacy': 'not_evaluated'}
