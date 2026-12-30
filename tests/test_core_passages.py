"""Which passages of some texts are picked for a question, and that each is an exact and honest slice of its text."""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import random
import re
import subprocess
import sys
import time
import tracemalloc
import unicodedata
from collections import Counter
from pathlib import Path

import pytest

from evidence_wiki import retrieval_excerpts
from tests._script_loader import load_isolated_module_uncached

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "workspace-template" / "scripts"
P = load_isolated_module_uncached("_core_passages_under_test", SCRIPTS / "_core_passages.py")
C = P._core_claims
LIMITS = C.LIMITS


def request(texts, query, width=128, count=3):
    return {
        "schema_version": "evidence-find-passages-request/v1",
        "texts": list(texts),
        "query": query,
        "width": width,
        "count": count,
    }


def sha(text):
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def fits(result):
    """Whether a result fits its schema, also after it went through JSON."""
    schema = P.schemas()["find_passages"]["result"]
    return P._core_requests.shape_refusal(json.loads(json.dumps(result)), schema) is None


def find(texts, query, width=128, count=3):
    """The result of a request. Every one fits its schema, its passages are slices of the texts that do not overlap,
    and the request is not changed."""
    given = request(texts, query, width, count)
    before = copy.deepcopy(given)
    result = P.find_passages(given)
    assert given == before, "the request was changed"
    assert fits(result)
    assert result["refusal"] is None
    assert result["texts"] == [{"sha256": sha(text), "characters": len(text)} for text in texts]
    assert result["whole"] is (sum(len(text) for text in texts) <= width * count)
    taken = []
    for passage in result["passages"]:
        text = texts[passage["text_index"]]
        start, end = passage["start"], passage["end"]
        assert 0 <= start < end <= len(text)
        assert passage["text"] == text[start:end]
        assert passage["sha256"] == sha(text[start:end])
        assert passage["line"] == text[:start].count("\n") + 1
        assert result["whole"] or end - start <= width
        assert all(
            not (other == passage["text_index"] and start < last and first < end) for other, first, last in taken
        )
        taken.append((passage["text_index"], start, end))
    if result["whole"]:
        assert taken == [(index, 0, len(text)) for index, text in enumerate(texts) if text]
    else:
        assert len(taken) <= count
    return result


def places(result):
    return [(passage["text_index"], passage["start"], passage["end"]) for passage in result["passages"]]


def filler(length, word="filler"):
    """Whole words with a space behind each, of at most ``length`` characters."""
    return f"{word} " * (length // (len(word) + 1))


# --------------------------------------------------------------------------- one excerpt


def excerpt_inputs():
    """Bodies and queries of many kinds, built here so that they never change."""
    words = "roof ratio storm sensor panel value note list water field heat paint".split()
    prose = " ".join(f"The {words[n % 12]} of {words[(n * 5) % 7]} {n} was noted." for n in range(400))
    lines = "\r\n".join(f"line {n}: {words[(n * 7) % 12]} reading {n % 13}" for n in range(300))
    russian = (
        "Крыша нагревается летом. " * 120
        + "Отражательная способность крыши составила 0,61. "
        + "Далее список приборов. " * 90
    )
    chinese = "前言部分介绍研究背景。" * 150 + "屋顶的反射率为零点六一。" + "后面列出仪器清单。" * 120
    repeated = "ratio " * 900
    plain = "nothing to see here at all " * 60
    tail = "filler words only " * 200 + "the decisive ratio stands last"
    spread = ("alpha beta gamma. " * 30 + "delta epsilon. " + "alpha alpha beta. " * 40) * 3
    bodies = {
        "short": "One short body about the roof ratio.",
        "empty": "",
        "prose": prose,
        "lines": lines,
        "russian": russian,
        "chinese": chinese,
        "repeated": repeated,
        "plain": plain,
        "tail": tail,
        "spread": spread,
        "unicode": "İstanbul Straße ÉCOLE\n" * 100 + "Die Straße misst 3 km.\n" + "école d’été 𝔘𝔫𝔦𝔠𝔬𝔡𝔢 " * 100,
    }
    queries = [
        "ratio",
        "What was the ratio of the roof after the storm?",
        "atio",
        "sensor 317",
        "line 250 heat",
        "крыши способность",
        "反射率",
        "屋顶",
        "decisive last",
        "delta alpha epsilon",
        "Straße école",
        "straße İSTANBUL",
        "zzz qqq",
        "?!",
        "to",
        "a " * 200 + "ratio",
        "roof roof ROOF Roof",
    ]
    return [
        (name, body, query, width)
        for name, body in bodies.items()
        for query in queries
        for width in (128, 129, 500, 1200, 4096)
    ]


# What ``excerpt`` returned for these inputs while it was a function of the package.
EXCERPTS = "28e5a13b2a672e817f1e257fd66f258f2df905d450ba3b5929fda453d5d5a7b6"


@pytest.mark.parametrize("excerpt", [P.excerpt, retrieval_excerpts.excerpt], ids=["script", "package"])
def test_the_excerpt_is_the_same_as_before_it_moved(excerpt):
    values = [[name, query, width, excerpt(body, query, width=width)] for name, body, query, width in excerpt_inputs()]
    canonical = json.dumps(values, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    assert hashlib.sha256(canonical.encode("ascii")).hexdigest() == EXCERPTS


@pytest.mark.parametrize(
    "body, query, width",
    [
        (None, "a", 1200),
        (b"a", "a", 1200),
        ("a", "", 1200),
        ("a", "a" * 4097, 1200),
        ("a", 5, 1200),
        ("a", "a", 127),
        ("a", "a", 4097),
        ("a", "a", True),
        ("a", "a", 1200.0),
        ("x" * 16_777_217, "a", 1200),
    ],
    ids=[
        "no-body", "bytes", "no-query", "long-query", "number-as-query", "narrow", "wide", "true-as-width", "float-as-width", "long-body",
    ],
)  # fmt: skip
def test_the_excerpt_refuses_what_it_refused_before(body, query, width):
    with pytest.raises(ValueError, match="excerpt_input_bound"):
        P.excerpt(body, query, width=width)


# --------------------------------------------------------------------------- words


def test_the_excerpt_says_which_lines_it_shows_and_what_it_leaves_out():
    choose = random.Random(19)  # noqa: S311
    for _ in range(2000):
        body = "".join(
            choose.choice(["\n", "\n", "ratio", " ", "filler text "]) for _ in range(choose.randrange(1, 90))
        )
        given = P.excerpt(body, "ratio", width=128)
        start, end = given["start_char"], given["end_char"]
        assert given["text"] == body[start:end] and end - start == min(128, len(body))
        assert given["start_line"] == 1 + body[:start].count("\n")
        assert given["end_line"] == 1 + body[: max(start, end - 1)].count("\n")
        assert (given["prefix_omitted"], given["suffix_omitted"]) == (start != 0, end != len(body))


@pytest.mark.parametrize(
    "text, expected",
    [
        ("The roof, the ROOF!", ["the", "roof", "the", "roof"]),
        ("a_b 3.5 x-ray", ["a_b", "3", "5", "x", "ray"]),
        ("Straße ﬁle ２０２６ ½", ["strasse", "file", "2026", "1⁄2"]),
        ("cafe\u0301 café", ["café", "café"]),
        ("हिन्दी भाषा", ["हिन्दी", "भाषा"]),
        ("مَدْرَسَة", ["مَدْرَسَة"]),
        ("2026年第三季度", ["2026", "年第", "第三", "三季", "季度"]),
        ("第。三Q3度", ["第", "三", "q3", "度"]),
        ("\u0301 \u0301a", ["a"]),
        (" .,; ", []),
        ("", []),
    ],
)
def test_the_words_of_a_text(text, expected):
    assert P.split_words(text) == expected


def test_a_word_with_very_many_marks_is_compared_in_the_same_form():
    for count in (1, 15, 16, 40):
        marks = "\u0301\u0316" * count
        assert P.split_words("A" + marks) == [unicodedata.normalize("NFKC", "a" + marks)]


# --------------------------------------------------------------------------- the selection


def test_texts_that_just_fit_come_back_whole():
    assert find(["a" * 200, "b" * 56], "c", width=128, count=2)["whole"] is True
    assert find(["a" * 200, "b" * 57], "c", width=128, count=2)["whole"] is False


def test_texts_that_fit_come_back_whole():
    result = find(["The roof ratio was 0.61.", "", "  ", "Nothing else."], "roof ratio")
    assert result["whole"] is True
    assert places(result) == [(0, 0, 24), (2, 0, 2), (3, 0, 13)]
    assert [passage["matched_words"] for passage in result["passages"]] == [["roof", "ratio"], [], []]
    assert result["not_checked"] == ["relevance"]


def test_passages_come_in_the_order_of_their_score():
    clusters = ["alpha one.", "alpha beta gamma two.", "alpha beta three."]
    text = "".join(filler(600) + cluster for cluster in clusters) + filler(600)
    result = find([text], "gamma beta alpha", count=3)
    assert [passage["matched_words"] for passage in result["passages"]] == [
        ["gamma", "beta", "alpha"],
        ["beta", "alpha"],
        ["alpha"],
    ]
    for passage, cluster in zip(result["passages"], [clusters[1], clusters[2], clusters[0]], strict=True):
        assert cluster in passage["text"]


def test_passages_end_when_no_stretch_has_a_match():
    text = filler(900) + "alpha " + filler(900) + "alpha " + filler(900)
    assert len(find([text], "alpha", count=16)["passages"]) == 2
    assert len(find([text], "alpha", count=1)["passages"]) == 1
    assert places(find([filler(2000), filler(2000)], "absent", count=4)) == []


def test_a_tie_goes_to_the_earlier_text_and_then_to_the_earlier_place():
    text = filler(600) + "alpha " + filler(600) + "alpha " + filler(600)
    result = find([text, text], "alpha", count=4)
    first, second = text.index("alpha") - 128 // 3, text.rindex("alpha") - 128 // 3
    expected = [(0, first), (0, second), (1, first), (1, second)]
    assert [(index, start) for index, start, _end in places(result)] == expected


def test_a_word_that_an_earlier_passage_would_cut_is_left_to_the_next_one():
    # The first window would end inside the second "alpha".
    text = filler(595) + " alpha" + " " * 80 + "alpha " + filler(600)
    second = text.index("alpha", 610)
    result = find([text], "alpha", count=2)
    first, other = places(result)
    assert first[1] < first[2] == second - 1 and other[1] == second - 1
    assert [passage["matched_words"] for passage in result["passages"]] == [["alpha"], ["alpha"]]


def test_a_word_with_a_part_of_the_question_is_not_cut_either():
    # "arratio" and "rrat" stand inside "narration". The first window would start inside the word at 595.
    text = filler(595) + "narration" + " " * 39 + "narration " * 8 + filler(600)
    assert places(find([text], "arratio rrat", count=2)) == [(0, 605, 730), (0, 483, 605)]


def test_a_rest_of_a_stretch_shorter_than_32_characters_is_left_alone():
    # The first passage opens at character 31, or 32, a third of its width before the rare word.
    for opening in (31, 32):
        front = "alpha" + " " * (opening + 128 // 3 - len("alpha")) + "beta "
        text = front + filler(600) + ("alpha " + filler(600)) * 8
        first, second = places(find([text], "beta alpha", count=2))
        assert first[1] == opening
        if opening == 32:
            assert second == (0, 0, 32)
        else:
            assert second[1] > opening + 128


def whole_words(text, matches, start, low, high, width):
    """The window at ``start``, where an end inside a word gives up the part of it, or takes the rest of it in.

    An end goes to the next blank inwards, else to one outwards, else to the next place that is not inside a word, inwards
    or outwards, over 128 characters at most, and not over a match. A match whose word does not fit is left out, unless the
    window can start later. These texts have no numbers to cut.
    """
    shown = [match for match in matches if start <= match[0] and match[1] <= min(high, start + width)]

    def is_inside(place, kind):
        return 0 < place < len(text) and re.fullmatch(kind + kind, text[place - 1 : place + 1]) is not None

    def first(places, blank):
        at_blank = [place for place in places if text[place + blank : place + blank + 1].isspace()]
        return next((place for place in [*at_blank, *places] if not is_inside(place, r"\w")), None)

    def nearest(inwards, outwards, blank):
        found = [first(places, blank) for places in (inwards, outwards)]
        blanks = [place for place in found if place is not None and text[place + blank : place + blank + 1].isspace()]
        return next((place for place in [*blanks, *found] if place is not None), None)

    while shown:
        opens, closes, begin = shown[0][0], shown[-1][1], start
        if is_inside(start, r"\S"):
            outwards = range(start - 1, max(low, start - 128, closes - width) - 1, -1)
            begin = nearest(range(start, min(opens, start + 128) + 1), outwards, -1)
            if begin is None and opens - start <= 128:
                shown = shown[1:]
                continue
            begin = start if begin is None else begin
        end = min(high, start + width, begin + width)
        if not is_inside(end, r"\S"):
            return begin, end
        outwards = range(end + 1, min(high, begin + width, end + 128) + 1)
        whole = nearest(range(end, max(closes, end - 128) - 1, -1), outwards, 0)
        if whole is not None or end - closes > 128:
            return begin, end if whole is None else whole
        later = first(range(end + 1, min(high, closes + 128) + 1), 0)
        if later is not None and (begin := first(range(max(begin, later - width), opens + 1), -1)) is not None:
            return begin, later
        shown = shown[:-1]
    return start, min(high, start + width)


def reference(texts, query, width, count):
    """The passages by the plain rule, which looks through every stretch again. Words are runs of ``\\w``."""

    def words(text):
        return [(match.start(), match.end(), match.group().lower()) for match in re.finditer(r"\w+", text)]

    wanted = list(dict.fromkeys(word for _start, _end, word in words(query)))
    found = [[match for match in words(text) if match[2] in wanted] for text in texts]
    by_parts = not any(found)
    if by_parts:
        found = []
        for text in texts:
            matches = []
            for start, _end, word in words(text):
                hits = [(word.find(term), term) for term in wanted if len(term) >= 3 and term in word]
                for offset, term in sorted(hits):
                    # A part inside a longer one that is there, or at a place inside the place of one, does not count.
                    inside = any(
                        term in other or (place <= offset and offset + len(term) <= place + len(other))
                        for place, other in hits
                        if other != term
                    )
                    if not inside:
                        matches.append((start + offset, start + offset + len(term), term))
            found.append(matches)
    total = sum(len(text) // 512 + 1 for text in texts)
    held = Counter()
    for matches in found:
        held.update(word for word, _part in {(word, start // 512) for start, _end, word in matches})
    weights = {word: round(1000 * math.log(1 + (total - parts + 0.5) / (parts + 0.5))) for word, parts in held.items()}

    def best(index, low, high):
        inside = [match for match in found[index] if low <= match[0] and match[1] <= high]
        if not inside:
            return None
        rarest = max(weights[word] for _start, _end, word in inside)
        chosen = None
        for position, _end, word in inside:
            if weights[word] * 2 < rarest:
                continue
            start = max(low, min(position - width // 3, max(low, high - width)))
            shown = Counter(other for first, last, other in inside if first >= start and last <= start + width)
            score = sum(weights[other] >> repeat for other, number in shown.items() for repeat in range(number))
            if chosen is None or score > chosen[0]:
                chosen = score, start
        return chosen

    free = [(index, 0, len(text)) for index, text in enumerate(texts)]
    picked = []
    while len(picked) < count:
        offers = [(offer, stretch) for stretch in free if (offer := best(*stretch)) is not None]
        if not offers:
            break
        (_score, start), (index, low, high) = max(offers, key=lambda item: (item[0][0], -item[1][0], -item[0][1]))
        free.remove((index, low, high))
        start, end = whole_words(texts[index], found[index], start, low, high, width)
        picked.append((index, start, end))
        free += [(index, left, right) for left, right in ((low, start), (end, high)) if right - left >= 32]
    matched = [
        []
        if by_parts
        else [w for w in wanted if any(start <= a and b <= end and w == word for a, b, word in found[index])]
        for index, start, end in picked
    ]
    return picked, matched, by_parts


# Short and long words, some inside others, and one longer than the smallest width.
VOCABULARY = ["alpha", "beta", "gamma", "ratio", "ratios", "narration", "rat", "of", "a", "x" * 140]
QUERIES = [
    "alpha",
    "alpha beta gamma",
    "ratio of a",
    "atio rrati",
    "rat tio ati narr",
    "x" * 140 + " beta",
    "x" * 135,
    "delta of",
    "of a alpha ratios rat",
    "arratio rrat",  # in "narration" one stands inside the other
]


def random_text(choose, longest):
    common = choose.choice([0.02, 0.2, 0.8])
    words = [
        choose.choice(VOCABULARY) if choose.random() < common else choose.choice(["filler", "z", "yy"])
        for _ in range(choose.randrange(longest))
    ]
    return "".join(word + choose.choice([" ", " ", ". ", "\n", " " * 40]) for word in words)


def test_the_passages_are_those_of_the_plain_rule():
    choose = random.Random(11)  # noqa: S311
    picked_some = by_parts_some = 0
    for _ in range(600):
        texts = [random_text(choose, 260) for _ in range(choose.choice([1, 1, 2, 3]))]
        query, width, count = choose.choice(QUERIES), choose.choice([128, 130, 200, 400]), choose.randrange(1, 9)
        result = find(texts, query, width, count)
        if result["whole"]:
            continue
        picked, matched, by_parts = reference(texts, query, width, count)
        assert places(result) == picked, (texts, query, width, count)
        assert [passage["matched_words"] for passage in result["passages"]] == matched, (texts, query, width, count)
        assert ("whole_words" in result["not_checked"]) is (by_parts and bool(picked))
        picked_some += len(picked) > 1
        by_parts_some += by_parts and bool(picked)
    assert picked_some > 150 and by_parts_some > 20


def test_the_first_passage_of_one_text_is_its_excerpt_without_cut_words():
    choose = random.Random(13)  # noqa: S311
    compared = 0
    for _ in range(600):
        text = random_text(choose, 400)
        query, width, count = choose.choice(QUERIES), choose.choice([128, 131, 500]), choose.randrange(1, 4)
        stands = set(query.lower().split()) & set(re.findall(r"\w+", text.lower()))
        if len(text) <= width * count or not stands:
            continue
        passage = find([text], query, width, count)["passages"][0]
        excerpt = P.excerpt(text, query, width=width)
        start, end = excerpt["start_char"], excerpt["end_char"]
        assert start <= passage["start"] < passage["end"] <= end, (text, query, width)
        left_out = text[start : passage["start"]].split(), text[passage["end"] : end].split()
        assert max(map(len, left_out)) <= 1, (text, query, width)  # a part of one word at most
        compared += 1
    assert compared > 250


def is_cut(text, place):
    return 0 < place < len(text) and not text[place - 1].isspace() and not text[place].isspace()


@pytest.mark.parametrize("room", range(-6, 9))
def test_a_word_of_the_question_that_goes_on_behind_its_match_is_shown_whole_or_not_at_all(room):
    # The window of 128 characters starts 42 before "spring"; "COVID" would end ``room`` characters before its end.
    between = " it is said that"[: 128 - 42 - len("spring") - len("COVID") - room]
    between = between.ljust(128 - 42 - len("spring") - len("COVID") - room, "x")[:-1] + " "
    text = "word " * 60 + "spring" + between + "COVID-19 spread" + " more" * 60
    passage = find([text], "spring COVID", 128, 1)["passages"][0]
    assert not is_cut(text, passage["start"]) and not is_cut(text, passage["end"]), passage["text"]
    assert "spring" in passage["matched_words"] and len(passage["text"]) <= 128
    assert passage["text"].count("COVID-19") == ("covid" in passage["matched_words"])
    if room >= 0:  # the window starts later, for there is room in front of "spring"
        assert "covid" in passage["matched_words"]


def test_a_match_that_cannot_be_shown_whole_is_left_to_another_passage():
    text = "spring " + "x" * 114 + " COVID-19 spread in it" + " more" * 60
    first, second = find([text], "spring COVID", 128, 2)["passages"]
    assert (first["matched_words"], second["matched_words"]) == (["spring"], ["covid"])
    assert first["text"].split()[-1] == "x" * 114 and "COVID-19" in second["text"]


@pytest.mark.parametrize("width", [128, 150, 200, 240, 300])
def test_an_end_is_whole_although_the_match_is_part_of_a_longer_run(width):
    text = "Report. " * 5 + "part-" * 50 + "ferry and then " + "nothing more happened here " * 20
    passage = find([text], "ferry", width, 1)["passages"][0]
    assert passage["matched_words"] == ["ferry"] and not is_cut(text, passage["end"]), passage["text"]


@pytest.mark.parametrize("end", ["\n", "\r\n", "\r\r\n"])
@pytest.mark.parametrize(
    "before, behind", [("5 mg-", "10 mg"), ("28 Dec.–", "5 Jan."), ("3 ×", "4 cm"), ("5", "× 10⁶"), ("5", "million"), ("5", "to 10%"), ("5 to", "10%"), ("5 mg –", "10 mg")]
)  # fmt: skip
def test_no_end_of_a_passage_parts_what_a_line_end_breaks(before, behind, end):
    met = 0
    for room in range(60, 100):
        text = "word " * 40 + "steel " + "x" * (room % 7 + 1) + " it is" * (room // 6) + f" {before}{end}{behind} in all of it" + " more" * 60
        for query in ("steel", "steel more", "all more"):
            for passage in find([text], query, 128, 3)["passages"]:
                assert text[passage["start"] : passage["end"]] == passage["text"]
                shown = passage["text"].strip()
                # "5 to" and "3 ×" show that something goes on, and so does "to 10%".
                ends = [f" {before.rstrip('-–×to ')}", *([f" {before}"] if before[-1] in "-–" else [])]
                assert not shown.endswith(tuple(ends)), (room, query)
                assert not shown.startswith(behind) or behind == "to 10%", (room, query)
                met += f"{before}{end}{behind}" in shown
    assert met > 40


@pytest.mark.parametrize("end", ["\n", "\r\n"])
def test_a_line_end_parts_no_number_of_a_passage(end):
    choose = random.Random(19)  # noqa: S311
    for _ in range(300):
        words = []
        for _ in range(choose.randrange(70, 160)):
            words += ["5", "million"] if choose.random() < 0.06 else [choose.choice(["steel", "costs", "firms", "in", "the", "north"])]
        lines = [" ".join(words[at : at + 6]) for at in range(0, len(words), 6)]
        text = end.join(lines)
        for passage in find([text], choose.choice(["steel million", "costs firms"]), choose.randrange(128, 180), 2)["passages"]:
            assert text[passage["start"] : passage["end"]] == passage["text"]
            assert passage["line"] == text.count("\n", 0, passage["start"]) + 1
            shown = passage["text"].split()
            assert shown[0] != "million" and shown[-1] != "5", passage["text"]


def test_a_passage_starts_and_ends_with_whole_words_and_can_be_quoted():
    body = " ".join(f"In week {number} the kiln used 1,2{number:02} kWh, 3.{number}% more than before." for number in range(90))
    result = find([body], "How much energy did the kiln use in week 47?", 200, 6)
    assert len(result["passages"]) == 6
    for passage in result["passages"]:
        assert not is_cut(body, passage["start"]) and not is_cut(body, passage["end"]), passage["text"]
        location = {name: passage[name] for name in ("text_index", "start", "end")}
        given = {"source": "s", "quote": passage["text"].strip(), "location": location, "absent_from": []}
        checked = C.check_claims(
            {
                "schema_version": "evidence-check-claims-request/v1",
                "sources": [{"id": "s", "complete": True, "texts": [body]}],
                "claims": [{"id": "c", "text": "The kiln used energy.", "evidence": [given], "calculations": []}],
            }
        )
        assert checked["claims"][0]["findings"] == []


ENDS = {
    "English": ["the kiln", "used 1 200 000 kWh", "for $5.2 million", "-3 °C", "Wind", "in 2025,", "1,234.5 t", "well-known", "3.5%", "it's", "no. 5"],
    "Japanese": ["窯の", "費用は", "1兆2,300億円", "で、", "Windows搭載", "2025年", "12.5％", "電力量", "ﾃﾞｰﾀ", "3万5000人", "。"],
    "Russian": ["печь", "за 5 млн руб.", "1 200 кВт·ч", "в 2025 г.", "−3,5 °C", "2,4 %", "это", "не так"],
}


@pytest.mark.parametrize(
    "text, query, shown, left_out",
    [
        ("filler " * 85 + "alpha " + "x" * 77 + " 5 million and more " + "filler " * 85, "alpha", "x", "5"),
        ("filler " * 85 + "alpha " + "x" * 78 + " 5 % and more " + "filler " * 85, "alpha", "x", "5"),
        ("filler " * 85 + "alpha " + "x" * 75 + " 1 200 000 and more " + "filler " * 85, "alpha", "x", "1"),
        ("filler " * 85 + "cost 5 million " + "x" * 33 + " alpha " + "filler " * 85, "alpha", "x", "million"),
        ("窓" * 300 + "電力" + "の" * 78 + "1兆2,300億円です。" + "窓" * 300, "電力", "の", "1兆"),
        ("窓" * 300 + "1兆2,300億円" + "の" * 35 + "電力" + "窓" * 300, "電力", "の", "300億"),
        ("窓" * 300 + "1兆2,300億円" + "の" * 38 + "電力" + "窓" * 300, "電力", "の", "億"),
        ("窓" * 300 + "3万5000人" + "の" * 36 + "電力" + "窓" * 300, "電力", "の", "万5000"),
    ],
    ids=["a scale word", "a percent sign", "groups of digits", "behind its number", "Japanese end", "Japanese start",
         "at a large sign", "at a smaller sign"],
)
def test_a_passage_holds_all_of_a_number_or_nothing_of_it(text, query, shown, left_out):
    (passage,) = find([text], query, 128, 1)["passages"]
    assert query in passage["text"] and shown in passage["text"] and left_out not in passage["text"].split(query)[-1 if left_out in text.split(query)[1] else 0]


def test_a_number_that_a_match_belongs_to_is_not_cut():
    choose = random.Random(4)  # noqa: S311
    said = [
        "Sales reached $5.2 million in May.", "The firm employs 40 people.", "Costs fell to $3.75 million.", "It opened a plant.",
        "Der Umsatz stieg auf 1.234,5 Mio. Euro.", "The board met twice.", "Profit was 12.5 % higher.", "It borrowed €1.25 million.",
    ]  # fmt: skip
    seen = 0
    for _ in range(400):
        text = " ".join(choose.choice(said) for _ in range(30))
        query, width = choose.choice(["million", "How many million did it borrow?", "Umsatz Mio"]), choose.choice([128, 140, 200])
        for passage in find([text], query, width, 3)["passages"]:
            assert passage["end"] - passage["start"] <= width
            assert C._cut(text, passage["start"], passage["end"]) is None, passage["text"]
            seen += 1
    assert seen > 1000


def test_blanks_at_the_ends_of_a_window_take_no_time():
    text = "alpha 5" + " " * 1_000_000 + "million alpha" + " " * 1_000_000
    started = time.process_time()
    assert find([text], "alpha", 4096, 16)["passages"]
    assert time.process_time() - started < 20


@pytest.mark.parametrize("language", list(ENDS))
def test_every_passage_can_be_quoted_without_a_cut(language):
    choose = random.Random(7)  # noqa: S311
    blank = "" if language == "Japanese" else " "
    seen = 0
    for _ in range(150):
        text = blank.join(choose.choice(ENDS[language]) for _ in range(140))
        for passage in find([text], "kiln 窯の 電力量 печь", choose.choice([128, 131, 200]), 4)["passages"]:
            location = {name: passage[name] for name in ("text_index", "start", "end")}
            given = {"source": "s", "quote": passage["text"].strip(), "location": location, "absent_from": []}
            checked = C.check_claims(
                {
                    "schema_version": "evidence-check-claims-request/v1",
                    "sources": [{"id": "s", "complete": True, "texts": [text]}],
                    "claims": [{"id": "c", "text": "x", "evidence": [given], "calculations": []}],
                }
            )
            codes = {finding["code"] for finding in checked["claims"][0]["findings"]}
            assert not codes & {"quote_cuts_word", "quote_cuts_number", "quote_may_cut_number", "quote_not_at_location"}, passage
            seen += 1
    assert seen > 300


@pytest.mark.parametrize(
    "text",
    ["x" * 900 + " kiln " + "y" * 900, "窯" * 300 + "の電力" + "量" * 600, "kiln" + "-a" * 900, "a" * 300 + ",kiln," + "b" * 300],
    ids=["long runs", "no blanks", "one long word", "a long row"],
)
def test_a_run_without_blanks_is_cut_and_the_match_stays(text):
    result = find([text], "kiln 電力", 128, 2)
    assert result["passages"] and all(0 < len(passage["text"]) <= 128 for passage in result["passages"])
    assert result["passages"][0]["matched_words"]


def test_parts_of_words_count_only_where_no_word_stands_whole():
    text = filler(600) + "The narrations ran long. " + filler(600)
    result = find([text, filler(600)], "narration ON", count=2)
    ((_index, start, end),) = places(result)
    window = text.index("narrations") - 128 // 3, text.index("narrations") - 128 // 3 + 128
    assert window[0] < start < window[0] + 10 and window[1] - 10 < end < window[1]
    assert "narrations" in text[start:end] and text[start - 1] == text[end] == " "
    assert result["passages"][0]["matched_words"] == []
    assert result["not_checked"] == ["relevance", "whole_words"]
    # A word of less than 3 characters is not looked for inside other words.
    assert places(find([text], "ar", count=2)) == []
    assert places(find([text], "narr ran", count=2))
    assert find([text], "narr ran", count=2)["not_checked"] == ["relevance"]


@pytest.mark.parametrize(
    "written, query",
    [
        ("Die Hauptstraßenbahn fährt.", "strasse"),
        ("Die Hauptstraßenbahn fährt.", "STRAẞE"),
        ("The ﬁlesystem failed.", "file"),
        ("Code ＡＢＣＤＥ stands here.", "bcd"),
    ],
    ids=["eszett", "capital-eszett", "ligature", "full-width"],
)
def test_a_part_of_a_word_is_found_in_its_compared_form(written, query):
    text = "ß" * 100 + " " + filler(600) + written + " " + filler(600)
    result = find([text], query, count=2)
    assert written in result["passages"][0]["text"]
    assert result["not_checked"] == ["relevance", "whole_words"]


def test_a_part_inside_a_longer_one_that_is_there_does_not_count():
    """Else "xatioxnarratiox" would score twice, for "atio" and for "narratio", and win over the two words before it."""
    text = filler(600) + "xnarratiox " + filler(600) + "xatioxnarratiox " + filler(600)
    for query in ("atio narratio", "narratio atio"):
        first = find([text], query, count=1)["passages"][0]
        assert "xnarratiox " in first["text"] and "xatiox" not in first["text"], query


def test_only_the_first_128_parts_are_looked_for():
    many = [f"q{number}q" for number in range(100, 228)]
    text = filler(600) + "xneedlex " + filler(600)
    assert find([text], " ".join([*many[:127], "needle"]), count=1)["passages"]
    assert find([text], " ".join([*many, "needle"]), count=1)["passages"] == []


def test_a_part_without_a_place_of_its_own_stands_for_a_word_that_is_not_long():
    """The written "ﬁ" is one character, so where "il" starts in the word cannot be told."""
    for before, shown in ((40, True), (126, False)):
        word = "b" * before + "ﬁle"
        result = find([filler(600) + word + " " + filler(600)], "bfile", count=1)
        assert [word in passage["text"] for passage in result["passages"]] == ([True] if shown else []), before


def test_half_width_katakana_and_rare_characters_are_found_like_any_other():
    assert P.split_words("ﾊﾟｿｺﾝとﾃﾞｰﾀ") == P.split_words("パソコンとデータ")
    assert P.split_words("𠮷野家で") == ["𠮷野", "野家", "家で"]
    around = "これは長い文です。" * 60
    for query, words in (("データ", "ﾃﾞｰﾀ分析を行う。"), ("ﾃﾞｰﾀ", "データ分析を行う。"), ("𠮷野家", "昨日は𠮷野家で食べた。")):
        assert words in find([around + words + around], query, count=1)["passages"][0]["text"], query


def test_a_character_of_a_script_without_spaces_is_found_inside_a_run():
    text = filler(600) + "地下水位下降。" + filler(600) + "城市公园。" + filler(600)
    alone = find([text], "水", count=2)["passages"]
    assert [passage["matched_words"] for passage in alone] == [["水"]] and "地下水位" in alone[0]["text"]
    both = find([text], "水 公园", count=2)["passages"]
    assert sorted(passage["matched_words"] for passage in both) == [["公园"], ["水"]]
    assert P.split_words("地下水位") == ["地下", "下水", "水位"]


def test_memory_stays_bounded_where_many_parts_stand_in_every_word():
    stem = "abcdefghijklmnopqr"
    parts = sorted(
        {stem[a:b] for a in range(18) for b in range(a + 3, 19)} - {stem}, key=lambda part: (len(part), part)
    )
    given = request([" ".join(f"{stem}{number:05x}" for number in range(20_000))], " ".join(parts[:128]), 1200, 16)
    P.find_passages(request(["a b c"], "a", 128, 1))
    tracemalloc.start()
    try:
        assert len(P.find_passages(given)["passages"]) == 16
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 100 * len(given["texts"][0])


def test_a_part_far_inside_a_very_long_word_is_shown_where_it_stands():
    text = "b" * 3000 + "needle" + "c" * 3000
    ((_index, start, end),) = places(find([text], "NEEDLE", count=2))
    assert start == 3000 - 128 // 3 and "needle" in text[start:end]


# --------------------------------------------------------------------------- languages and forms

LANGUAGES = {
    "russian": (
        "Во введении описан выбор участка. ",
        "Отражательная способность крыши после бури составила 0,61. ",
        "отражательная способность крыши",
        ["отражательная", "способность", "крыши"],
    ),
    "greek": (
        "Η εισαγωγή περιγράφει τον χώρο. ",
        "Η ανακλαστικότητα της ΣΤΈΓΗΣ έπεσε στο 0,61. ",
        "ανακλαστικότητα στέγης",
        ["ανακλαστικότητα", "στέγησ"],
    ),
    "arabic": (
        "تصف المقدمة اختيار الموقع. ",
        "بلغت انعكاسية السقف بعد العاصفة 0.61. ",
        "انعكاسية السقف",
        ["انعكاسية", "السقف"],
    ),
    "hindi": (
        "भूमिका में स्थान का वर्णन है। ",
        "तूफ़ान के बाद छत की परावर्तकता 0.61 रही। ",
        "छत की परावर्तकता",
        ["छत", "की", "परावर्तकता"],
    ),
    "chinese": (
        "前言部分介绍研究背景。",
        "风暴之后屋顶的反射率为零点六一。",
        "屋顶反射率",
        ["屋顶", "反射", "射率"],
    ),
    "japanese": (
        "はじめに調査地点を説明する。",
        "嵐のあと屋根の反射率は零点六一だった。",
        "屋根の反射率",
        ["屋根", "根の", "の反", "反射", "射率"],
    ),
    "thai": (
        "บทนำอธิบายสถานที่ศึกษา ",
        "หลังพายุค่าการสะท้อนของหลังคาคือ 0.61 ",
        "การสะท้อนของหลังคา",
        None,
    ),
}


@pytest.mark.parametrize("language", list(LANGUAGES))
def test_a_question_in_any_script_finds_its_passage(language):
    introduction, answer, query, expected = LANGUAGES[language]
    text = introduction * 60 + answer + introduction * 60
    result = find([text], query, width=200, count=2)
    assert answer.strip() in result["passages"][0]["text"]
    if expected is not None:
        assert result["passages"][0]["matched_words"] == expected
    spaceless = language in ("chinese", "japanese", "thai")
    assert result["not_checked"] == ["relevance", *(["words_in_scripts_without_spaces"] if spaceless else [])]


def test_a_note_on_scripts_without_spaces_is_given_for_the_question_too():
    note = "words_in_scripts_without_spaces"
    assert note in find([filler(600)], "屋顶", count=1)["not_checked"]
    assert note not in find(["屋顶"], "屋顶", count=1)["not_checked"]


@pytest.mark.parametrize(
    "written, query, expected",
    [
        (unicodedata.normalize("NFD", "Die Höhe über Grund"), "höhe über", ["höhe", "über"]),
        ("Die Höhe über Grund", unicodedata.normalize("NFD", "höhe über"), ["höhe", "über"]),
        ("Es waren ２０２６ Stück", "2026", ["2026"]),
        (unicodedata.normalize("NFD", "屋根が高い"), "屋根が", ["屋根", "根が"]),
        ("屋根が高い", unicodedata.normalize("NFD", "屋根が"), ["屋根", "根が"]),
        ("Die STRASSE ist lang", "Straße", ["strasse"]),
        ("Die Stadt 葛\U000e0100城市 liegt hier", "葛城", ["葛城"]),
        ("Die Straße ist lang", "strasse", ["strasse"]),
    ],
    ids=[
        "decomposed-text",
        "decomposed-question",
        "full-width-digits",
        "decomposed-japanese-text",
        "decomposed-japanese-question",
        "capitals",
        "chosen-picture",
        "eszett",
    ],
)
def test_the_same_word_written_otherwise_is_found(written, query, expected):
    text = filler(600) + written + ". " + filler(600)
    passage = find([text], query, count=1)["passages"][0]
    assert written in passage["text"]
    assert passage["matched_words"] == expected


def test_a_passage_is_a_location_that_check_claims_takes():
    quote = "The ratio was 3 in the trial."
    text = f"Alpha group. {quote} " + filler(600) + f"Beta group. {quote} " + filler(600)
    second = find([text], "beta ratio", count=1)["passages"][0]
    assert second["start"] > 0 and text.index(quote) < second["start"]

    def codes(location):
        claims = [
            {
                "id": "c",
                "text": "The ratio was 3.",
                "evidence": [{"source": "s", "quote": quote, "location": location, "absent_from": []}],
                "calculations": [],
            }
        ]
        sources = [{"id": "s", "complete": True, "texts": [text]}]
        given = {"schema_version": "evidence-check-claims-request/v1", "sources": sources, "claims": claims}
        result = C.check_claims(given)
        assert result["refusal"] is None
        return [finding["code"] for finding in result["claims"][0]["findings"]], result["claims"][0]["evidence"][0]

    assert "quote_ambiguous" in codes(None)[0]
    found, evidence = codes({name: second[name] for name in ("text_index", "start", "end")})
    assert found == []
    assert evidence["position"]["start"] == text.rindex(quote)


# --------------------------------------------------------------------------- refusals


def changed(**fields):
    return {**request(["a text"], "a question"), **fields}


BIG = "x" * LIMITS["text_bytes"]
REFUSED = [
    (None, ("field_type", "", None)),
    ([], ("field_type", "", None)),
    ({}, ("field_missing", "/schema_version", None)),
    (changed(more=1), ("field_unknown", "/more", None)),
    (changed(schema_version="evidence-find-passages-request/v2"), ("value_not_allowed", "/schema_version", None)),
    (changed(texts=[]), ("too_few", "/texts", 1)),
    (changed(texts=["a"] * 65), ("too_many", "/texts", 64)),
    (changed(texts="a"), ("field_type", "/texts", None)),
    (changed(texts=["a", 1]), ("field_type", "/texts/1", None)),
    (changed(texts=["\ud800"]), ("text_not_unicode", "/texts/0", None)),
    (changed(texts=[BIG + "x"]), ("too_long", "/texts/0", LIMITS["text_bytes"])),
    (changed(texts=[BIG, "x"]), ("too_much_text", "/texts", LIMITS["text_bytes"])),
    (changed(texts=["é" * (LIMITS["text_bytes"] // 2 + 1)]), ("too_much_text", "/texts", LIMITS["text_bytes"])),
    (changed(query=""), ("too_short", "/query", 1)),
    (changed(query=" ?! \u0301"), ("too_short", "/query", 1)),
    (changed(query="a" * 4097), ("too_long", "/query", 4096)),
    (changed(query=None), ("field_type", "/query", None)),
    (changed(query="\udfff"), ("text_not_unicode", "/query", None)),
    (changed(width=127), ("out_of_range", "/width", 128)),
    (changed(width=4097), ("out_of_range", "/width", 4096)),
    (changed(width=True), ("field_type", "/width", None)),
    (changed(count=0), ("out_of_range", "/count", 1)),
    (changed(count=17), ("out_of_range", "/count", 16)),
    (changed(count=1.0), ("field_type", "/count", None)),
]


@pytest.mark.parametrize("given, expected", REFUSED, ids=[f"{n}-{row[1][0]}" for n, row in enumerate(REFUSED)])
def test_a_request_of_the_wrong_form_or_over_a_limit_is_refused_by_name(given, expected):
    result = P.find_passages(given)
    code, path, limit = expected
    assert result["refusal"] == {"code": code, "path": path, "limit": limit}
    assert fits(result)
    assert (result["request_sha256"], result["whole"]) == (None, False)
    assert (result["texts"], result["passages"], result["not_checked"]) == ([], [], [])


@pytest.mark.parametrize(
    "given",
    [
        changed(texts=[BIG]),
        changed(texts=[""] * 64),
        changed(query="a" * 4096),
        changed(width=128, count=1),
        changed(width=4096, count=16),
    ],
    ids=["most-text", "most-texts", "longest-question", "smallest", "largest"],
)
def test_a_request_at_a_limit_is_answered(given):
    result = P.find_passages(given)
    assert result["refusal"] is None
    assert fits(result)
    assert result["request_sha256"] == P._core_requests.record_sha256(given)


VALUES = [None, 1, -1, 1.5, True, "", " ", [], {}, 10**30, "\ud800", [None], {"": 1}, "9" * 9000, "\x00", float("nan")]
PIECES = [
    "word", "alpha", "Straße", "а", "数", "屋顶", "ก", "ิ", "ｶﾞ", "\u0301", "\ufe0f", "\U000e0100", "²", "½", "ﬁ", "ͺ",
    "_", "5", " ", " ", " ", "\t", "\n", "\r\n", "\u2028", ".", "?", "。", "\x00", "İ", "x" * 200,
]  # fmt: skip


def noise(choose, most):
    return "".join(choose.choice(PIECES) for _ in range(choose.randrange(most)))


def test_no_request_raises():
    choose = random.Random(5)  # noqa: S311

    def damaged(value):
        if choose.random() < 0.03:
            return choose.choice(VALUES)
        if isinstance(value, dict):
            return {
                (choose.choice(["\ud800", "", "x" * 300]) if choose.random() < 0.01 else key): damaged(item)
                for key, item in value.items()
            }
        return [damaged(item) for item in value] if isinstance(value, list) else value

    answered = 0
    for _ in range(3000):
        texts = [noise(choose, 120) for _ in range(choose.randrange(1, 4))]
        query = noise(choose, 8) + choose.choice([" a", " word", " 屋顶", " lpha", ""])
        result = P.find_passages(damaged(request(texts, query, 128, choose.randrange(1, 5))))
        assert fits(result)
        json.dumps(result, ensure_ascii=False).encode()
        for passage in result["passages"]:
            assert passage["text"] == texts[passage["text_index"]][passage["start"] : passage["end"]] or (
                result["request_sha256"] is not None  # a damaged request that is still a request
            )
        answered += result["refusal"] is None
    assert answered > 1500


def test_the_same_request_gives_the_same_bytes_in_another_process():
    clusters = "alpha beta. " + filler(500) + "gamma delta epsilon. " + filler(500) + "屋顶的反射率。 " + filler(500)
    given = [
        request([clusters, clusters], "epsilon delta gamma beta alpha 屋顶", count=6),
        request([clusters], "lph amm elt psil", count=4),
        request(["short"], "short", count=1),
    ]
    code = (
        "import json, sys, _core_passages; "
        "sys.stdout.write(json.dumps([_core_passages.find_passages(item) for item in json.load(sys.stdin)]))"
    )
    outputs = {
        subprocess.run(
            [sys.executable, "-c", code],
            input=json.dumps(given), capture_output=True, text=True, check=True, timeout=120,
            env={**os.environ, "PYTHONHASHSEED": seed, "PYTHONPATH": str(SCRIPTS)},
        ).stdout
        for seed in ("0", "1", "2")
    }  # fmt: skip
    assert outputs == {json.dumps([P.find_passages(item) for item in given])}


# --------------------------------------------------------------------------- time

# A quarter or so of the largest request, so that a part that takes quadratic time would show.
SIZE = 512 << 10
AWKWARD = {
    "blanks": (" " * SIZE, "a"),
    "one letter": ("a" * SIZE, "a"),
    "part of one letter": ("a" * SIZE, "aaa"),
    "marks": ("\u0301" * (SIZE // 2), "a"),
    # NFKC puts marks in order in quadratic time: more than half a minute for these.
    "marks behind a letter": ("a" + "\u0301\u0316" * 150_000, "a"),
    "voicing marks behind a letter": ("a" + "\uff9e\u0301" * 100_000, "a"),
    "one word of the question": ("a " * (SIZE // 2), "a"),
    "a rare word in each part": (("a " * 2000 + "q ") * (SIZE // 4002), "a q"),
    "many words": (" ".join(f"w{n}" for n in range(700)) * (SIZE // 4000), " ".join(f"w{n}" for n in range(700))),
    "parts of many words": (" ".join(f"x{n:x}yz" for n in range(60_000)), " ".join(f"{n:x}y" for n in range(256, 700))),
    "Chinese": ("屋顶的反射率" * (SIZE // 18), "屋顶反射"),
    "one Chinese character": ("的" * (SIZE // 3), "的的"),
    "two scripts in turn": ("a的" * (SIZE // 4), "的 a"),
    "punctuation": (".,;!?" * (SIZE // 5), "a"),
    "underscores": ("_" * SIZE, "_"),
}


@pytest.mark.parametrize("name", list(AWKWARD))
def test_an_awkward_text_takes_linear_time(name):
    text, query = AWKWARD[name]
    given = request([text], query, 1200, 16)
    started = time.process_time()
    result = P.find_passages(given)
    assert time.process_time() - started < 20
    assert result["refusal"] is None


# --------------------------------------------------------------------------- real questions


def test_three_passages_hold_at_least_as_many_answers_as_one_long_excerpt():
    """A question is skipped once its answer has left the documentation."""
    rows = json.loads((ROOT / "tests/fixtures/excerpt-placement/questions.json").read_text("utf-8"))["questions"]
    usable = in_passages = in_excerpt = 0
    for row in rows:
        path = ROOT / row["document"]
        body = path.read_text("utf-8") if path.is_file() else ""
        answer = re.search(r"\s+".join(map(re.escape, row["answer"].split())), body)
        if answer is None:
            continue
        usable += 1
        passages = find([body], row["question"], width=1200, count=3)["passages"]
        in_passages += any(p["start"] <= answer.start() and answer.end() <= p["end"] for p in passages)
        excerpt = P.excerpt(body, row["question"], width=4096)
        in_excerpt += excerpt["start_char"] <= answer.start() and answer.end() <= excerpt["end_char"]
    assert usable >= 40, f"only {usable} answers are still in the documentation"
    assert in_passages >= in_excerpt, f"{in_passages} answers in passages, {in_excerpt} in one excerpt"
