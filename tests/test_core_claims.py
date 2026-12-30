"""What a claim's quotes, numbers and comparisons are found to be, and that nothing passes for more than it is."""

from __future__ import annotations

import copy
import hashlib
import itertools
import json
import keyword
import os
import random
import subprocess
import sys
import time
import warnings
from decimal import ROUND_UP, Decimal, localcontext
from pathlib import Path

import pytest

from tests._script_loader import load_isolated_module_uncached

SCRIPTS = Path(__file__).resolve().parents[1] / "workspace-template" / "scripts"
C = load_isolated_module_uncached("_core_claims_under_test", SCRIPTS / "_core_claims.py")
TASK = "Search takes 2.4 seconds on the project list. There were 24 tests. Two customers asked for a faster filter."
SEARCH = "Search takes 2.4 seconds on the project list."
SCORES = "Accuracy was 81.4 for North and 79 for South."


def source(name, *texts, complete=True):
    return {"id": name, "complete": complete, "texts": list(texts)}


def quote(name, text, location=None, absent=()):
    return {"source": name, "quote": text, "location": location, "absent_from": list(absent)}


def claim(text, *evidence, calculations=(), name="c"):
    return {"id": name, "text": text, "evidence": list(evidence), "calculations": list(calculations)}


def calculation(result, expression, **inputs):
    return {
        "result": result,
        "expression": expression,
        "inputs": {name: {"evidence_index": 0, "number": number} for name, number in inputs.items()},
    }


def request(operation, sources, **fields):
    return {"schema_version": f"evidence-{operation.replace('_', '-')}-request/v1", "sources": sources, **fields}


def answer(operation, given):
    """The result of a request; every one fits its schema and is the same when asked again."""
    before = copy.deepcopy(given)
    result = getattr(C, operation)(given)
    assert given == before, "the request was changed"
    assert C._core_requests.shape_refusal(json.loads(json.dumps(result)), C.schemas()[operation]["result"]) is None
    return result


def check(sources, *claims):
    result = answer("check_claims", request("check_claims", sources, claims=list(claims)))
    assert result["refusal"] is None
    return result["claims"]


def codes(checked):
    return [finding["code"] for finding in checked["findings"]]


def one(evidence_text, claim_text, quoted, **options):
    """The codes for one claim with one quote from one text."""
    calculations = options.pop("calculations", ())
    return codes(
        check(
            [source("s", evidence_text, **options)], claim(claim_text, quote("s", quoted), calculations=calculations)
        )[0]
    )


# ------------------------------------------------------------------------ quotes


@pytest.mark.parametrize(
    "text, quoted, expected",
    [
        ("The mean rose by 12.4 degrees in May.", "2.4 degrees in May", ["quote_cuts_number"]),
        ("It fell to -2.4 degrees at night.", "2.4 degrees at night", ["quote_cuts_number"]),
        ("In all 1,200 patients took part.", "200 patients took part", ["quote_cuts_number"]),
        ("It rose from 7 to 12.4 at noon.", "It rose from 7 to 12", ["quote_cuts_number"]),
        ("The response was 12% in arm A.", "The response was 12", ["quote_cuts_number"]),
        ("The firm earned 2.4 million in May.", "The firm earned 2.4", ["quote_cuts_number"]),
        ("Доход вырос до 2,4 млн рублей.", "Доход вырос до 2,4", ["quote_cuts_number"]),
        ("The drug was ineffective in mice.", "effective in mice", ["quote_cuts_word"]),
        ("They do not differ, and it can't be.", "They do not differ, and it can", ["quote_cuts_word"]),
        ("the cafe\u0301 on the corner", "on the cafe", ["quote_not_found"]),
        ("we met at the cafe\u0301 on Monday", "we met at the cafe", ["quote_cuts_word"]),
        ("There is no evidence that coffee causes cancer.", "coffee causes cancer", ["quote_follows_negation"]),
        ("Нет доказательств, что кофе вызывает рак.", "кофе вызывает рак", ["quote_follows_negation"]),
        ("It isn't true, but coffee causes cancer.", "coffee causes cancer", []),
        ("There is no bread. Later coffee causes cancer.", "coffee causes cancer", []),
        ("The mean rose by 12.4 degrees in May.", "The mean  rose by 12.4 DEGREES", []),
        ("The evi-\ndence shows growth this year.", "evidence shows growth", []),
        ("The evi-\u00a0\ndence shows growth this year.", "evidence shows growth", []),
        ("The mean rose by 12.4 degrees in May.", "the mean sank by 12.4", ["quote_not_found"]),
        ("The mean rose by 12.4 degrees in May.", " \u00ad\n", ["quote_blank"]),
        ("There were 24 tests and more.", "24", ["quote_short"]),
        ("Two customers asked for it.", "customers", ["quote_short"]),
        ("We saw 12.4 degrees in May.", ".4 degrees in May", ["quote_cuts_number"]),
        ("The mean rose by 12.4 degrees.", "The mean rose by 12.", ["quote_cuts_number"]),
        ("The mean rose by 12. Then more.", "The mean rose by 12.", []),
        ("All of the big cats ran.", "the big cat", ["quote_cuts_word"]),
        ("All of the bigger cats ran.", "the big cats", ["quote_not_found"]),
        ("All of the big cats ran.", "the big cats", []),
        ("All of the big cat ran.", "the big cat", ["quote_short"]),
        ("All of the thousand cats ran.", "thousand cats", ["quote_short"]),
        ("It is not a b c d e f g h coffee causes cancer.", "coffee causes cancer", ["quote_follows_negation"]),
        ("It is not a b c d e f g h i coffee causes cancer.", "coffee causes cancer", []),
        ("In the 19 2005 words were written.", "2005 words were written", []),
        ("数数数", "数数", ["quote_short"]),
        ("a list\nTotal:  85.15\nand more", "Total: 85.15", []),
        ("That is all. Yes! It is.", "Yes!", []),
        ("The rate is 12. The rate is 12. Then more.", "The rate is 12", ["quote_ambiguous"]),
        ("It was 12.4 degrees. Now 2.4 degrees is right.", "2.4 degrees is right", []),
        ("Бюджет 1 200 рублей на год", "200 рублей на год", ["quote_may_cut_number"]),
        ("Бюджет 1\u202f200 рублей на год", "200 рублей на год", ["quote_may_cut_number"]),
        ("数据显示温度上升了百分之五。", "温度上升了百分", []),
        ("ผลการทดลองแสดงให้เห็นว่าอุณหภูมิสูงขึ้น", "แสดงให้เห็นว่า", []),
        ('{"delta":-2.4,"unit":"C" here}', '2.4,"unit":"C" here', ["quote_cuts_number"]),
        ("|-2.4| points are there", "2.4| points are there", ["quote_cuts_number"]),
        ("On pages 12-24 there are words.", "24 there are words", ["quote_may_cut_number"]),
        ("It rose by 5 pct in May.", "It rose by 5", ["quote_cuts_number"]),
        ("It rose by 5 pp in May.", "It rose by 5", ["quote_cuts_number"]),
        ("It rose by 5‰ in May.", "It rose by 5", ["quote_cuts_number"]),
        ("It fell by a factor of 10⁻³ in all.", "It fell by a factor of 10", ["quote_may_cut_number"]),
        ("It is called model-3 and has 10⁻³ of it.", "IT is called model", ["quote_cuts_word"]),
        ("2.4 degrees in May it was.", "4 degrees in May", ["quote_cuts_number"]),
        ("1 200 francs were paid.", "200 francs were paid", ["quote_may_cut_number"]),
        ("It fell by a factor of 10^-3 in all.", "It fell by a factor of 10", ["quote_cuts_number"]),
        ("It fell by a factor of 10^{-3} in all.", "It fell by a factor of 10", ["quote_cuts_number"]),
        ("It stands on the pages 10-30 there.", "It STANDS on the pages 10", ["quote_may_cut_number"]),
        # The two numbers of a range belong together.
        ("Output rose by 5–10% in the whole year.", "10% in the whole year", ["quote_may_cut_number"]), ("Output rose by 5–10% in the whole year.", "Output rose by 5", ["quote_may_cut_number"]), ("Output rose by 5% – 10% in it.", "Output rose by 5%", ["quote_may_cut_number"]),
        ("Output rose by 5--10% in it.", "Output rose by 5", ["quote_may_cut_number"]), ("Output rose by 5 -- 10% in it.", "Output rose by 5", ["quote_may_cut_number"]), ("The change was −0.52–-0.11 in it.", "The change was −0.52", ["quote_may_cut_number"]), ("The change was -0.52---0.11 in it.", "The change was -0.52", ["quote_may_cut_number"]),
        ("Output rose by 5 to 10% in the whole year.", "10% in the whole year", ["quote_may_cut_number"]), ("Output rose by 5 bis 10% in it.", "Output rose by 5", ["quote_may_cut_number"]), ("It lay between 5 and 10% in the whole year.", "10% in the whole year", ["quote_may_cut_number"]), ("It lay between 5 and 10% in it.", "It lay between 5", ["quote_may_cut_number"]),
        ("It cost $5-$10 in the whole year.", "$10 in the whole year", ["quote_may_cut_number"]), ("Sales rose by 5% to 412 million euros.", "Sales rose by 5%", []), ("Sales rose by 5% to $412 million in all.", "$412 million in all", []), ("It had 5 cars and 10% in the whole year.", "10% in the whole year", []),
        ("It fell to a low. -10% in the whole year", "-10% in the whole year", []), ("The plan costs 5-million euros in all.", "The plan costs 5", ["quote_cuts_number"]),
        # The mark of a footnote is one in a normalized text too.
        ("We saw this in the US¹ and more.", "WE SAW this in the US", []), ("We saw this in the US¹ and more.", "We saw this\nin the US", []), ("We saw this in the US¹² and more.", "WE SAW this in the US", []), ("In all 45¹ people came late.", "IN ALL there were 45", ["quote_not_found"]), ("In May they had 45¹ people.", "IN MAY they had 45", ["quote_may_cut_number"]),
        ("It is 5 km² of land in all.", "IT IS 5 KM", ["quote_cuts_word"]), ("It has 10² parts in all.", "IT HAS 10", ["quote_cuts_number"]), ("We saw this in the US¹ and more.", "WE SAW this in the US and more", ["quote_not_found"]), ("We saw this in the US1 and more.", "WE SAW this in the US", ["quote_cuts_word"]),
        ("The authors¹² saw\nthat it rose in 2019¹³ and more.", "The authors¹² saw that it rose in 2019", ["quote_may_cut_number"]), ("The authors¹² saw\nthat it rose in 2019¹³ and more.", "The authors12 saw that it rose in 2019", ["quote_may_cut_number"]),
        ("The US¹² saw a risk—smokers had\na lower one—in 2019.¹³ However, it fell.", "smokers had a lower one-in 2019", []), ("The US¹² saw that\nit rose in 2019.¹³ However, it fell.", "The US12 saw that it rose in 2019", []),
        ("They say the rate of insects fell. Later the rate of insects12 fell.", "the rate of insects", ["quote_ambiguous"]),
        ("They say it is ineffective there. Here it is an effective12 drug.", "effective", ["quote_short"]),
        # Two dashes that each end a line leave the signs out of step with the form without them.
        ("—\n–\n\nIt was mea-\nsured in a2 people here.", "measured in a", ["quote_cuts_word"]), ("—\n\nIt was mea-\nsured in insects12 here.", "measured in insects", []),
        # A Japanese dot between two digits is a decimal point, or parts a list.
        ("物価は前年より２・４％上昇したと発表した。", "４％上昇したと発表した", ["quote_may_cut_number"]), ("今年は1・2年生が参加したという発表だった。", "今年は1", ["quote_short", "quote_may_cut_number"]),
        ("It fell by a factor of 10³ in all.", "It fell by a factor of 10", ["quote_cuts_number"]),
        ("It took about 3½ hours in all.", "It took about 3", ["quote_cuts_number"]),
        ("It rose by 5 ppl in May.", "It rose by 5", []),
        ("The sum was 2.4 bn in May.", "The sum was 2.4", ["quote_cuts_number"]),
        ("The sum was 2.4 tn in May.", "The sum was 2.4", ["quote_may_cut_number"]),
        ("The sum was 2.4 bnd in May.", "The sum was 2.4", []),
        ("1'200 francs were paid.", "200 francs were paid", ["quote_cuts_number"]),
        ("In all 1'200 francs were paid.", "200 francs were paid", ["quote_cuts_number"]),
        ("In all 1'2000 francs were paid.", "2000 francs were paid", ["quote_cuts_number"]),
        ("In 24万元 of them it rose", "In 24", ["quote_short", "quote_may_cut_number"]),
        ("1’200 francs were paid.", "200 francs were paid", ["quote_cuts_number"]),
        ("The sum was 120'000 francs.", "The sum was 120", ["quote_cuts_number"]),
        ("The sum was 120 000 francs.", "The sum was 120", ["quote_may_cut_number"]),
        ("The sum was 1 120 000 francs.", "The sum was 1 120", ["quote_may_cut_number"]),
        ("The sum was 120 0000 francs.", "The sum was 120", []),
        ("We saw in 2005 100 words.", "We saw in 2005", []),
        ("दवा निष्प्रभावी है और सस्ती है", "प्रभावी है और सस्ती है", ["quote_cuts_word"]),
        ("we met at the cafe\u0301s of Paris", "we met at the cafe\u0301", ["quote_cuts_word"]),
        ("we met at the cafe\u0301 of Paris", "we met at the cafe\u0301", []),
        ("There is no proof that it works. So it works here.", "it works", ["quote_ambiguous", "quote_short"]),
        ("No proof that it works here. And it works here.", "it works here", ["quote_ambiguous"]),
    ],
)
def test_a_quote_counts_only_where_it_stands_whole(text, quoted, expected):
    assert one(text, "x", quoted) == expected


@pytest.mark.parametrize("quoted", ["area declined since 2019", "area declined since 2019."])
@pytest.mark.parametrize(
    "behind, expected",
    [
        # A note, as far as the text shows. They may be decimals all the same.
        *((behind, ["quote_may_cut_number"]) for behind in ("13 However, more is known.", "13\nHowever, more is known.", "13 “More is known,” he said.", "13\n\nmore than ever", "13\n## Results", "13\n- one more", "13", "13,14 However, more is known.", "13–15 However, more is known.", "5 Ma by lead.")),
        # Raised digits are the number of a note.
        *((behind, []) for behind in ("¹³ However, more is known.", "¹³ (However, more is known.)", "¹³")),
        # A bracket, a number or a small letter shows that they are decimals.
        *((behind, ["quote_cuts_number"]) for behind in ("13 (However, more is known.)", "13 [Table 1]", "13\n(Table 1)", "13 12 countries met it.", "13\n12 countries met it.", "13, 14 However, more is known.", "13 more than ever")),
    ],
)  # fmt: skip
def test_plain_digits_behind_a_year_may_be_decimals(quoted, behind, expected):
    for front in ("The area declined since 2019.", "The area\ndeclined since 2019."):
        for asked in (quoted, quoted.upper(), quoted.replace(" ", "  ", 1), quoted.replace(" ", "\n", 1)):
            assert one(front + behind, "x", asked) == expected, (front, asked)


def test_the_dash_of_a_range_may_end_a_line():
    for text in ("In all of it 5-\n10 people came by.", "In all of it 5–\n10 people came by."):
        for quoted in ("10 people came by", "10 PEOPLE came by", "In all of it 5", "In all of  it 5"):
            checked = check([source("s", text)], claim("x", quote("s", quoted)))[0]
            assert codes(checked) == ["quote_may_cut_number"], (text, quoted)
            assert checked["evidence"][0]["match"] == ("exact" if quoted in text else "normalized")


def test_what_joins_two_parts_of_a_word_changes_no_place():
    text = "First line.\nThe use of non-\nsmokers and non–small cells was planned. It was so."
    for quoted, match in (("use of non-\nsmokers and", "exact"), ("and non–small cells was", "exact"), ("use of non-smokers and", "normalized"), ("and non-small cells was", "normalized")):
        evidence = check([source("s", text)], claim("x", quote("s", quoted)))[0]["evidence"][0]
        assert evidence["match"] == match
        place = evidence["position"]
        assert (place is None) == (match == "normalized")
        if place is not None:
            assert text[place["start"] : place["end"]] == quoted
            assert (place["line"], evidence["sentence"]) == (2 if "use" in quoted else 3, text[12:-11])
    for quoted in ("smokers and non", "small cells was planned"):
        checked = check([source("s", text)], claim("x", quote("s", quoted)))[0]
        assert codes(checked) == ["quote_cuts_word"]
        assert (checked["evidence"][0]["match"], checked["evidence"][0]["sentence"]) == ("exact", text[12:-11])


def test_the_sentence_of_a_quote_ends_where_the_next_one_starts():
    checked = check([source("s", "他来了。她走了！我看见了。")], claim("x", quote("s", "她走了！")))[0]
    assert (codes(checked), checked["evidence"][0]["sentence"]) == ([], "她走了！")


def test_a_quote_missing_from_an_incomplete_source_is_never_called_wrong():
    assert one("The drug was ineffective in", "x", "a quite different text", complete=False) == [
        "quote_not_in_given_part"
    ]
    assert one("The drug was ineffective in", "x", "effective in", complete=False) == ["quote_not_in_given_part"]
    assert one("", "x", "any quote at all", complete=False) == ["quote_not_in_given_part"]


def test_a_position_is_an_exact_slice_and_comes_with_its_sentence():
    text = "First line.\nDr. Smith saw 12.4 degrees, e.g. in May. Then nothing."
    evidence = check([source("s", "other", text)], claim("x", quote("s", "saw 12.4 degrees")))[0]["evidence"][0]
    place = evidence["position"]
    assert text[place["start"] : place["end"]] == "saw 12.4 degrees"
    assert (place["text_index"], place["line"], evidence["match"]) == (1, 2, "exact")
    assert evidence["sentence"] == "Dr. Smith saw 12.4 degrees, e.g. in May."


def test_a_quote_that_matches_only_when_normalized_has_no_position():
    evidence = check([source("s", TASK)], claim("x", quote("s", SEARCH.upper())))[0]["evidence"][0]
    assert (evidence["match"], evidence["position"]) == ("normalized", None)
    assert evidence["sentence"] == SEARCH.lower()


def test_a_quote_in_several_texts_of_a_source_is_no_finding():
    checked = check([source("s", "nothing", TASK, SEARCH)], claim("x", quote("s", SEARCH)))[0]
    assert codes(checked) == []
    assert (checked["evidence"][0]["position"]["text_index"], checked["evidence"][0]["also_in_texts"]) == (1, [2])


REPEATED = "# One\nThe rate is 12 here.\n# Two\nThe rate is 12 here.\nAn ineffective drug.\n"


@pytest.mark.parametrize(
    "quoted, location, expected",
    [
        ("The rate is 12", None, ["quote_ambiguous"]),
        ("The rate is 12", {"hint": "One"}, []),
        ("The rate is 12", {"text_index": 0, "start": 30, "end": 60}, []),
        ("the RATE is 12", {"text_index": 0, "start": 30, "end": 60}, []),
        ("An ineffective drug", {"hint": "One"}, ["quote_not_at_location"]),
        ("The rate is 12", {"hint": "Three"}, ["location_not_found"]),
        ("The rate is 12", {"hint": ""}, ["location_not_found"]),
        ("The rate is 12", {"hint": "title"}, ["location_not_found"]),
        ("The rate is 12", {"text_index": 1, "start": 0, "end": 5}, ["location_not_found"]),
        ("The rate is 12", {"text_index": 0, "start": 5, "end": 5}, ["location_not_found"]),
        ("The rate is 12", {"text_index": 0, "start": 0, "end": 5000}, ["location_not_found"]),
    ],
)
def test_a_location_names_the_place_of_a_quote(quoted, location, expected):
    assert codes(check([source("s", REPEATED)], claim("x", quote("s", quoted, location)))[0]) == expected


@pytest.mark.parametrize("quoted", ["effective drug of all", "EFFECTIVE drug of all"])
def test_the_edge_of_a_passage_hides_no_cut(quoted):
    text = "An ineffective drug of all the tested ones."
    start = text.index("effective")
    location = {"text_index": 0, "start": start, "end": start + 30}
    found = codes(check([source("s", text)], claim("x", quote("s", quoted, location)))[0])
    assert found in (["quote_cuts_word"], ["quote_not_at_location"])


@pytest.mark.parametrize("cut", ["12.4 degrees was", "2.4 degrees was", "4 degrees was", ".4 degrees was"])
def test_a_passage_that_starts_inside_a_number_does_not_make_it_whole(cut):
    text = "It is said that 12.4 degrees was right"
    start = text.index(cut)
    location = {"text_index": 0, "start": start, "end": len(text)}
    for quoted in (cut, cut.upper()):
        found = codes(check([source("s", text)], claim("x", quote("s", quoted, location)))[0])
        assert (found == []) is cut.startswith("12"), (quoted, found)


@pytest.mark.parametrize(
    "quoted", ["said that it was 1", "said that it was 12", "said that it was 12.", "said that it wa"]
)
def test_a_passage_that_ends_inside_a_number_or_word_does_not_make_it_whole(quoted):
    text = "It is said that it was 12.4 degrees"
    location = {"text_index": 0, "start": 0, "end": text.index(quoted) + len(quoted)}
    for written in (quoted, quoted.upper()):
        assert codes(check([source("s", text)], claim("x", quote("s", written, location)))[0]), written
    location["end"] = text.index("12") + 1
    assert codes(check([source("s", text)], claim("x", quote("s", "SAID THAT IT WAS", location)))[0]) == []


def test_a_sign_in_front_of_a_currency_belongs_to_the_number():
    text = "Net income was -$3 million in the year, after $5 million in the one before. And -US$7 million here."
    for quoted, expected in (
        ("$3 million in the year", ["quote_cuts_number"]), ("3 million in the year", ["quote_cuts_number"]), ("-$3 million in the year", []),
        ("$5 million in the one", []), ("5 million in the one", []), ("US$7 million here", ["quote_cuts_number"]), ("$7 million here", ["quote_cuts_number"]), ("7 million here", ["quote_cuts_number"]), ("-US$7 million here", []),
    ):  # fmt: skip
        assert one(text, "It was so.", quoted) == expected, quoted
        assert one(text, "It was so.", quoted.upper()) == expected, quoted
    assert one(text, "Net income was $3 million.", text) == ["number_unclear"]
    assert one(text, "Net income was −$3 million.", text) == []
    given = calculation("$8 million", "b - a", a="-$3 million", b="$5 million")
    assert one(text, "It was $8 million less.", text, calculations=[given]) == ["number_from_calculation"]
    text = "Net income was -€ 3 million in the year, after € 5 million in the one before. And -USD 7 million here, with USD 9 million there."
    for quoted, expected in (
        ("€ 3 million in the year", ["quote_cuts_number"]), ("3 million in the year", ["quote_cuts_number"]), ("-€ 3 million in the year", []),
        ("€ 5 million in the one", []), ("5 million in the one", []), ("USD 7 million here", ["quote_cuts_number"]), ("7 million here", ["quote_cuts_number"]), ("-USD 7 million here", []), ("USD 9 million there", []), ("9 million there", []),
    ):  # fmt: skip
        assert one(text, "It was so.", quoted) == expected, quoted
        assert one(text, "It was so.", quoted.upper()) == expected, quoted
    assert one(text, "Net income was € 3 million.", text) == ["number_unclear"]
    assert one(text, "Net income was −€3 million.", text) == []
    text = "Result: －＄12 million then, and －１２ million for １０－１５ plants."
    for quoted, expected in (("＄12 million then", ["quote_cuts_number"]), ("12 million then", ["quote_cuts_number"]), ("－＄12 million then", []), ("１２ million for", ["quote_cuts_number"]), ("１５ plants", ["quote_short"])):
        assert one(text, "It was so.", quoted) == expected, quoted


def test_a_quote_that_stands_only_inside_a_longer_word_elsewhere_is_not_found():
    text = "# One\nA new pump.\n# Two\nAn inefficient pump."
    for location, expected in (({"hint": "One"}, "quote_not_found"), ({"hint": "Two"}, "quote_cuts_word"), (None, "quote_cuts_word")):
        assert codes(check([source("s", text)], claim("x", quote("s", "efficient pump", location)))[0]) == [expected]
    given = [source("s", text, complete=False)]
    assert codes(check(given, claim("x", quote("s", "efficient pump", {"hint": "One"})))[0]) == ["quote_not_in_given_part"]


@pytest.mark.parametrize(
    "text, first, last, inside, outside",
    [
        # Normalizing joins what stands on both sides of the edge; the word there belongs to the location, no more.
        ("Costs rose for the equip-\nment in May.", "\nment", None, "equipment in May", "Costs rose for"),
        ("Costs rose for the equip-\nment in May.", "ment", None, "equipment in May", "Costs rose for"),
        ("Costs rose for the equip-\nment in May.", "Costs", "\nment", "rose for the equipment", "in May"),
        # An edge inside a word of the text as it is written stays where it is.
        ("Costs rose for the equipment in May.", "ment", None, "IN MAY", "THE EQUIPMENT IN MAY"),
        ("Costs rose for the equipment in May.", "Costs", "ment", "COSTS ROSE FOR THE", "THE EQUIPMENT"),
        ("Costs rose for the equip-\nment in May.", "Costs", "ment", "rose for the equipment", "in May"),
        ("Pumps were tested in the cafe\u0301 on Monday.", "\u0301", None, "CAFÉ ON MONDAY", "PUMPS WERE TESTED"),
        ("Pumps were tested in the cafe\u0301 on Monday.", "Pumps", "\u0301", "IN THE CAFÉ", "ON MONDAY"),
        ("Costs rose for equip-\nment", "Costs", "ment", "rose for equipment", "never"),
        # Without blanks the character at the edge belongs to it, no more.
        ("配管の試験は終わりましたか\u3099川の水位は下がった", "\u3099", None, "\u304c川の水位は下がった", "配管の試験は"),
        ("配管の試験は終わりましたか\u3099川の水位は下がった", "配管", "\u3099", "終わりました\u304c", "川の水位は下がった"),
        ("他们昨天使用equip-\nment在水中工作得很好", "ment", None, "equipment在水中", "他们昨天使用"),
        ("他们昨天使用equip-\nment在水中工作得很好", "他们", "ment", "使用equipment", "在水中工作得很好"),
        ("Costs rose,equip-\nment,or pumps", "ment", None, "equipment,or pumps", "Costs rose"),
        ("Costs rose,equip-\nment,or pumps", "Costs", "ment", "Costs rose,equipment", "or pumps"),
        ("नमूने का परा-\nवर्तन मापा गया", "वर्तन", None, "परावर्तन मापा गया", "नमूने का"),
        ("नमूने का परा-\nवर्तन मापा गया", "नमूने", "वर्तन", "नमूने का परावर्तन", "मापा गया"),
        ("नमूने का परावर्तन मापा गया", "वर्तन", None, "मापा गया", "परावर्तन मापा गया"),
    ],
)  # fmt: skip
def test_the_word_at_the_edge_of_a_location_belongs_to_it(text, first, last, inside, outside):
    location = {"text_index": 0, "start": text.index(first), "end": text.index(last) if last else len(text)}
    assert codes(check([source("s", text)], claim("x", quote("s", inside, location)))[0]) in ([], ["quote_short"])
    assert codes(check([source("s", text)], claim("x", quote("s", outside, location)))[0])[0] in ("quote_not_at_location", "quote_not_found")


def test_a_position_in_a_named_part_counts_from_the_start_of_the_text():
    texts = "The rate is 12 here.", "# One\nother\n# Two\nThe rate is 12 here."
    for location in ({"hint": "Two"}, {"text_index": 1, "start": 12, "end": 38}):
        evidence = check([source("s", *texts)], claim("x", quote("s", "rate is 12", location)))[0]["evidence"][0]
        assert (evidence["position"]["text_index"], evidence["position"]["line"]) == (1, 4)
        assert texts[1][evidence["position"]["start"] :] == "rate is 12 here."
        assert evidence["also_in_texts"] == []


def test_lines_are_counted_in_a_long_text():
    text = "\n".join(f"line {number} of the text" for number in range(1, 12_001))
    for number in (1, 2_979, 2_980, 6_000, 12_000):
        evidence = check([source("s", text)], claim("x", quote("s", f"line {number} of the")))[0]["evidence"][0]
        assert evidence["position"]["line"] == number


def test_a_cut_quote_comes_with_the_sentence_that_shows_it():
    checked = check(
        [source("s", "One. An ineffective drug of all. Two.")], claim("x", quote("s", "effective drug of all"))
    )[0]
    evidence = checked["evidence"][0]
    assert (evidence["match"], evidence["position"]) == ("exact", None)
    assert evidence["sentence"] == "An ineffective drug of all."


def test_a_section_named_title_is_not_what_a_title_hint_means():
    given = claim("x", quote("s", "The rate is 12", {"hint": "Title"}))
    assert codes(check([source("s", "# Title\nThe rate is 12 here.")], given)[0]) == ["location_not_found"]


def test_a_hint_that_two_texts_have_selects_nothing():
    checked = check(
        [source("s", "# One\nThe rate is 12", "# One\nmore")], claim("x", quote("s", "The rate is 12", {"hint": "One"}))
    )[0]
    assert codes(checked) == ["location_not_found"]


def test_a_hint_that_one_text_has_twice_selects_no_part_of_another_text():
    twice, once = "# One\nThe rate is 12 here.\n# One\nmore", "# One\nThe rate is 12 there."
    for texts in ((twice, once), (once, twice)):
        given = claim("x", quote("s", "The rate is 12 there", {"hint": "One"}))
        for complete in (True, False):
            assert codes(check([source("s", *texts, complete=complete)], given)[0]) == ["location_not_found"]


def test_a_line_that_marks_a_page_comes_before_a_heading_in_another_text():
    line, heading = "Page 3\nThe rate is 12 here.", "## Page 3\nThe rate is 12 there."
    for texts, quoted, expected in (
        ((line, heading), "The rate is 12 here", []), ((heading, line), "The rate is 12 here", []), ((heading, line), "The rate is 12 there", ["quote_not_at_location"]),
        ((heading, "nothing"), "The rate is 12 there", []), ((heading, heading), "The rate is 12 there", ["location_not_found"]), ((line, line), "The rate is 12 here", ["location_not_found"]),
    ):  # fmt: skip
        assert codes(check([source("s", *texts)], claim("x", quote("s", quoted, {"hint": "page 3"})))[0]) == expected, texts


def test_every_other_text_with_the_quote_is_listed_in_whatever_form_it_has_it():
    quoted = 'He said "the inter-national drug works" twice.'
    texts = (
        "He said “the inter-national drug works” twice.", quoted, "nothing of it", quoted.upper(),
        'He said "the inter-\nnational drug works" twice.', 'He said "the inter-national drug works" twice, 12.4.', quoted,
    )  # fmt: skip
    evidence = check([source("s", *texts)], claim("x", quote("s", quoted)))[0]["evidence"][0]
    assert (evidence["match"], evidence["position"]["text_index"]) == ("exact", 1)
    assert evidence["also_in_texts"] == [0, 3, 4, 6]
    # A copy that is cut there is none, and a named location makes the question pointless.
    assert check([source("s", "The rate is 12 here", "The rate is 12.4 here")], claim("x", quote("s", "The rate is 12")))[0]["evidence"][0]["also_in_texts"] == []
    given = quote("s", quoted, {"text_index": 1, "start": 0, "end": len(quoted)})
    assert check([source("s", *texts)], claim("x", given))[0]["evidence"][0]["also_in_texts"] == []


def windows(text):
    return text.replace("\n", "\r\n")


def in_windows(text, place):
    """Where a place of a text is once its line feeds have carriage returns in front of them."""
    return place + text.count("\n", 0, place)


def test_windows_line_ends_change_no_finding():
    choose = random.Random(17)  # noqa: S311
    pieces = [
        "inter-\nnational", "COVID-\n19", "5\nmillion", "5 mg-\n10 mg", "risk—\nlow", "12.4", "smokers", "the drug", "works", "# One", "\nPage 3\n",
        "\n## Page 4\n", "- item", "not", "$3 million", "1\n200", "3 March\n2020", "insects12", ".\n\n", ".", "\n", "\n", "1. ", "|", "2019.13\nHowever",
    ]  # fmt: skip
    different = found_some = 0
    for _ in range(700):
        text = " ".join(choose.choice(pieces) for _ in range(choose.randrange(2, 14)))
        start = choose.randrange(len(text) - 1)
        end = min(len(text), start + choose.randrange(4, 40))
        quoted = text[start:end]
        location = choose.choice([None, None, {"hint": "page 3"}, {"hint": "One"}, {"text_index": 0, "start": start, "end": end}])
        evidence = quote("s", quoted, location, ["other"])
        number = choose.choice(["It was 5 million.", "It was 12.", "In March 2020 it was 200.", "It was 10 mg of 12.4."])
        plain = check([source("s", text), source("other", text[::-1] + text)], claim(number, evidence))[0]
        moved = location
        if location and "start" in location:
            moved = {"text_index": 0, "start": in_windows(text, start), "end": in_windows(text, end)}
        for asked in (windows(quoted), quoted):
            there = [source("s", windows(text)), source("other", windows(text[::-1] + text))]
            other = check(there, claim(number, {**evidence, "quote": asked, "location": moved}))[0]
            place, given = other["evidence"][0]["position"], plain["evidence"][0]["position"]
            exact = other["evidence"][0]["match"] == "exact"
            if asked == quoted and "\n" in quoted:  # its line ends are others, so it is not found as written
                assert not exact and place is None
                different += given is not None
                continue
            assert codes(other) == codes(plain), (text, quoted, location)
            assert [row["found"] for row in other["numbers"]] == [row["found"] for row in plain["numbers"]]
            if place is not None:  # a slice of the text as given, which is what the quote says
                assert there[0]["texts"][0][place["start"] : place["end"]] == asked
                assert place == {**given, "start": in_windows(text, given["start"]), "end": in_windows(text, given["end"])}
                assert other["evidence"][0]["sentence"] in there[0]["texts"][0]
                found_some += 1
            assert (place is None) is (given is None) and exact is (plain["evidence"][0]["match"] == "exact")
            for finding in other["findings"]:
                if finding["seen"] is not None:
                    where = finding["seen"]
                    texts = {one["id"]: one["texts"][0] for one in there}
                    assert texts[where["source"]][where["start"] : where["end"]] == where["text"]
    assert different > 20 and found_some > 150


def test_a_place_between_a_carriage_return_and_its_line_feed_raises_nothing():
    text = "One line.\r\nTwo lines.\r\r\nThree lines.\r\n"
    for start in range(len(text)):
        for end in {start + 1, min(start + 2, len(text)), len(text)}:
            location = {"text_index": 0, "start": start, "end": end}
            checked = check([source("s", text)], claim("x", quote("s", "Two lines.", location)))[0]
            assert set(codes(checked)) <= {"quote_not_at_location", "location_not_found", "quote_short", "quote_not_found"}
            whole = start <= 11 and end >= 21
            assert (checked["evidence"][0]["position"] is not None) is whole, (start, end)


def test_the_numbers_of_a_text_with_windows_line_ends_have_their_places():
    text = "It cost 5\r\nmillion.\r\r\nIn 3 March\r\n2020 it was 12.4."
    result = answer("check_numbers", request("check_numbers", [source("s", "5 million, 3 March 2020, 12.4")], statements=[{"id": "a", "text": text, "source_ids": ["s"]}]))
    rows = result["statements"][0]["numbers"]
    assert [row["found"] for row in rows] == ["source"] * 3
    assert [text[row["start"] : row["end"]] for row in rows] == [row["text"] for row in rows] == ["5\r\nmillion", "3 March\r\n2020", "12.4"]


HALVES = [
    (one, between, other)
    for one, other in (
        ("5 mg", "10 mg"), ("5mg", "10mg"), ("5 km", "10 km"), ("5 people", "10 people"), ("5 kg/m²", "10 kg/m²"), ("90 min", "2 h"), ("5 years", "10 years"),
        ("9am", "5pm"), ("9 a.m.", "5 p.m."), ("28 Jan", "5 Feb"), ("28 Dec.", "5 Jan."), ("28. Dez.", "5. Jan."), ("28 дек.", "5 янв."), ("Jan 28", "Feb 5"),
        ("Dec. 28", "Jan. 5"), ("5 USD", "10 USD"), ("5K", "10K"), ("5 million", "10 million"), ("5th", "8th"), ("5%", "10%"), ("$5M", "$10M"), ("5", "10 mg"),
        ("10 °C", "15 °C"), ("5°", "10°C"), ("5€", "10€"), ("5 €", "10 €"), ("9:00am", "5:00pm"), ("9am", "5:30pm"), ("5 mg", "10 mg/kg"), ("Dec 28, 2019", "Jan 5, 2020"), ("December 28th", "January 5th"), ("28th Dec", "5th Jan"),
        ("1 pill", "2 pills"), ("5 mg/kg/day", "10 mg/kg/day"), (".5 mg", "1 mg"), ("1 mg", ".5 mg"), ("5 euros", "10 euros"),
    )
    for between in ("-", "–", "\u2011", " – ", "-\n", " to ")
    if between != " – " or one not in ("5 people", "1 pill")  # there it may part two statements
]  # fmt: skip
HALVES += [("3", "- ", "5 years"), ("5", "-", "10"), ("5.", "–", "10. May")]


@pytest.mark.parametrize("first, between, second", HALVES)
def test_either_half_of_a_range_is_a_doubt_and_no_cut(first, between, second):
    text = f"It is said that {first}{between}{second} were seen there in all."
    for quoted in (f"It is said that {first}", f"{second} were seen there in all"):
        for asked in (quoted, quoted.swapcase(), quoted.replace(" ", "  ")):
            assert one(text, "x", asked) == ["quote_may_cut_number"], asked
    assert one(text, "x", text) == []
    if between.strip() and between != " to ":  # with the dash, which looks like a minus sign then
        dash = between.strip()
        for quoted in (f"It is said that {first}{between.rstrip()}", f"{dash}{between.partition(dash)[2]}{second} were seen there in all"):
            assert one(text, f"It was {dash}10 mg.", quoted)[0] == "quote_may_cut_number", quoted


@pytest.mark.parametrize(
    "first, between, second, cuts",
    [
        # a minus sign
        ("0.5", " -", "3.2 and", (None, "number")), ("5.1%", " -", "3.2%", (None, "number")), ("10 °C", " -", "15 °C", (None, "number")), ("from 10 to", " -", "5 mg", (None, "number")),
        ("in all", " -", "5 mg", (None, "number")), ("ca.", " -", "5 mg", (None, "number")), ("min.", "-", "20 °C", (None, "number")), ("5", "--", "10 mg", ("may", "number")), ("5 mg", "--", "10 mg", ("may", "may")), ("3", " -", "5 years", (None, "number")), ("-5.2 kg", " -", "3.4 kg", (None, "number")), ("−2.1 kg", "\t−", "3.4 kg", (None, "number")), ("point 7", " −", "420 m", (None, "number")),
        ("of 2019", "\n-", "3.4 kg", (None, "number")), ("2019.", " -", "5 years", (None, "number")),
        # one word or name
        ("COVID", "-", "19", ("word", "word")), ("28", "-", "Feb-2024", ("word", "word")), ("28-Feb", "-", "2024", ("word", "word")), ("on 28", "-", "Feb 5 people", ("word", "word")), ("737 MAX", "-", "8 jets", ("word", "word")),
        ("5 mg", "-", "based", ("word", "word")), ("10", "-", "year-old", ("word", "word")), ("5 W m", "-", "2", ("word", "word")), ("of COVID-19 COVID", "-", "19 COVID", ("word", "word")), ("Jan", "-", "Feb 2024", ("word", "word")),
        # two statements
        ("Model 3 car", "-", "5 cards", ("word", "word")), ("5 people", " – ", "10 refused", (None, None)), ("12 people", " – ", "5 people", (None, None)), ("5 people", " to ", "10 cities", (None, None)), ("5. A", " ", "0.6.0 release", (None, None)), ("5 people", " and ", "10 people", (None, None)),
    ],
)  # fmt: skip
def test_what_only_looks_like_a_range_is_none(first, between, second, cuts):
    text = f"It is said that {first}{between}{second} were seen there in all."
    for cut, quoted in zip(cuts, (f"It is said that {first}", f"{second} were seen there in all"), strict=True):
        for asked in (quoted, quoted.swapcase()):
            expected = {None: [], "may": ["quote_may_cut_number"]}.get(cut, [f"quote_cuts_{cut}"])
            assert one(text, "x", asked) == expected, asked


def test_the_units_of_a_range_are_known_in_every_letter_case():
    table = C._core_numbers._UNIT_TABLE
    signs = {row[0]: [] for row in table}
    for kind, _size, written, _names in table:
        signs[kind] += [sign for sign in written.split() if sign[0].isascii() and sign[-1] not in "²³23"]
    pairs = [(one, other) for found in signs.values() for one, other in itertools.pairwise(found)]
    assert len(pairs) > 30
    for one_unit, other_unit in pairs:
        for between in ("-", "–", " – "):
            text = f"It had 5 {one_unit}{between}10 {other_unit} in all of it."
            for quoted in (f"It had 5 {one_unit}", f"10 {other_unit} in all of it"):
                for asked in (quoted, quoted.swapcase(), quoted.replace(" ", "  ")):
                    assert [code for code in one(text, "x", asked) if code != "quote_short"] == ["quote_may_cut_number"], (text, asked)


def test_what_stands_in_front_of_the_first_number_hides_no_range():
    for front in ("Dose range:", '{"dose":', "Dose range: ", "(", "12(3):", "=", "at ", "Group 2:", "Day 1:", "12:30:1"):
        for between, unit in (("-", " mg"), ("-", ""), ("–", " mg")):
            text = f"The {front}5{unit}{between}10 mg was used in it."
            assert one(text, "x", f"The {front}5{unit}")[-1] == "quote_may_cut_number", text


def test_what_only_the_dash_of_a_range_keeps_from_being_cut_is_a_doubt():
    # Whatever the units are: a rule that lets a quote end at such a dash also has to say that it has one side only.
    units = ("mg", "m/s", "t/ha", "m/min", "B/s", "M/s", "k/day", "T/m", "million/year", "km/h", "cells", "Pillen", "GB", "MWh", "°C", "a.m.", "ml", "m²", "", "k", "Mio.", "dilution", "€", "USD", "Std", "µg/m³", "h", "Dec.", "th")  # fmt: skip
    choose, met = random.Random(23), 0  # noqa: S311
    for _ in range(4000):
        one_unit, other_unit = choose.choice(units), choose.choice(units)
        if choose.random() < 0.5:
            other_unit = one_unit
        gaps = [choose.choice(["", " ", " ", "\n", "\u00a0"]) if unit else "" for unit in (one_unit, other_unit)]
        front = choose.choice(["In all ", "Group 2:", "In 2019 ", "In all of it $", "At 9:30 ", "It was ", "COVID-19: "])
        sign = choose.choice(["-", "-", "\u2011", "-\n", "- \n  ", "- "])  # an en dash joins no words, whatever stands there
        numbers = [choose.choice(["5", "10", "1:10", "9:30", "2,5", ".5", "1,200"]) for _ in range(2)]
        first, second = f"{front}{numbers[0]}{gaps[0]}{one_unit}", f"{numbers[1]}{gaps[1]}{other_unit} in all of the runs"
        text = f"{first}{sign}{second}."
        source = C._Source({"id": "s", "complete": True, "texts": [text]})
        if (marked := source.texts[0].marked) is not None and any(sign in marked.raw for sign in C._NOTES):
            continue  # "10Pillen" at the start of a line may have the number of a note
        for quoted in (first, second, first + sign.rstrip(), sign.lstrip() + second):
            for asked in (quoted, quoted.replace(" ", "  "), quoted.upper()):
                hit = C._look_up(source, asked)[0]
                if hit is None:  # it is cut, or not found
                    continue
                place, form = hit.places[0][3][0], source.texts[0].form(hit.step)
                if C._cut(form, place, place + len(hit.needle)) is not None:
                    met += 1
                    assert "quote_may_cut_number" in one(text, "x", asked), (text, asked)
    assert met > 2000


@pytest.mark.parametrize("quoted", ["The absorptivity was 5000 M", "The absorptivity is 5 T", "It was 5 S", "It took 5 W m"])
def test_a_unit_with_a_power_of_minus_one_is_no_side_of_a_range(quoted):
    text = f"{quoted}-1 cm-1 at 280 nm, or {quoted}-1 min-1 there, or {quoted}-10 kg."
    for asked in (quoted, quoted.upper(), quoted.replace(" ", "  ")):
        assert "quote_cuts_word" in one(text, "x", asked), asked


def test_two_items_of_a_list_are_no_range():
    text = "- They lost 5 kg\n- 3 kg came back\n– 12 of them left in 2019\n– 2020 was better"
    for quoted in ("They lost 5 kg", "- They lost 5 kg", "3 kg came back", "- 3 kg came back", "12 of them left in 2019", "2020 was better"):
        assert [code for code in one(text, "x", quoted) if code != "quote_short"] == [], quoted


def test_a_negative_number_with_its_sign_is_no_half_of_a_range():
    for text, quoted in (("Mean change: -5.2 kg -3.4 kg in the arms", "-3.4 kg in the arms"), ("Weight\t−2.1 kg\t−3.4 kg\tin the arms", "−3.4 kg\tin the arms"), ("It was from -5 to -3 in the arms", "-3 in the arms"), ("It was −5–−3 in the arms", "−3 in the arms")):  # fmt: skip
        assert one(text, "x", quoted) == [], quoted


def test_a_whole_place_is_found_behind_many_cut_ones():
    for cut, rest, quoted, expected in (
        ("x1 ", "total 1 item", "1", ["quote_short"]),
        ("12.5 ", "then 12 is it", "12", ["quote_short"]),
        ("12% -12 (−12) 12 million 12,5 5.12 ", "then 12 is it", "12", ["quote_short"]),
        ("can't ", "be. So it can be", "can", ["quote_short"]),
        ("12.5 ", "it is 12. Then", "12.", ["quote_short"]),
        ("2.5 ", "it is .5 of it", ".5", ["quote_short"]),
        ("x1 ", "", "1", ["quote_cuts_word"]),
        ("e\u0301 ", "then e is it", "e", ["quote_short"]),
        ("e\u0301 ", "", "e", ["quote_cuts_word"]),
        ("insects12a ", "all insects12 fell", "insects", ["quote_short"]),
        ("insects12a ", "", "insects", ["quote_cuts_word"]),
        ("in 2019.5 km ", "in 2019.13 However", "in 2019", ["quote_short", "quote_may_cut_number"]),
        ("in 2019.5 km ", "in 2019.13 However", "IN 2019", ["quote_short", "quote_may_cut_number"]),
        ("in 2019.5 (1) ", "in 2019.¹³ However", "IN 2019", ["quote_short"]),
        ("in 2019.5 km ", "", "IN 2019", ["quote_cuts_number"]),
        ("risk-takers ", "the risk\u2014takers", "RISK", ["quote_short"]),
        ("risk-takers ", "", "RISK", ["quote_cuts_word"]),
        ("2019\u00b9\u00b3 ", "", "2019", ["quote_ambiguous", "quote_short", "quote_may_cut_number"]),
        ("1.2 \u00d7 10\u2076 ", "", "of  1.2", ["quote_not_found"]),
        ("of 1.2 \u00d7 10\u2076 ", "", "of  1.2", ["quote_cuts_number"]),
        ("(1.2) \u00b7 10\u2076 ", "is (1.2) of it", "(1.2)", ["quote_short"]),
        ("(1.2) \u00b7 10\u2076 ", "", "(1.2)", ["quote_cuts_number"]),
        ("3 \u00d7 4 ", "is 3 of it", "3", ["quote_short"]),
        ("3 \u00d7 4 ", "", "4", ["quote_cuts_number"]),
        ("3 x 4 ", "is 4 of it", "4", ["quote_short"]),
        ("10**9 ", "is 9 of it", "9", ["quote_short"]),
        ("2'4 ", "is 4 of it", "4", ["quote_short"]),
        ("5\u066a ", "is 5 of it", "5", ["quote_short"]),
        ("cm^2 ", "a cm of it", "cm", ["quote_short"]),
        ("cm^2 ", "", "CM", ["quote_cuts_word"]),
        ("non\u2013small ", "a small one", "small", ["quote_short"]),
        ("non\u2013small ", "", "small", ["quote_cuts_word"]),
        ("non-\nsmall ", "a small one", "small", ["quote_short"]),
        ("non-\nsmall ", "", "small", ["quote_cuts_word"]),
        ("non-\nsmall ", "", "non", ["quote_cuts_word"]),
        ("COVID- \n 19 ", "is 19 of it", "19", ["quote_short"]),
        ("Ein-\nund ", "of it", "und", ["quote_ambiguous", "quote_short"]),
        ("Ein-und ", "", "UND", ["quote_ambiguous", "quote_short"]),
    ):
        assert one(cut * 3_000 + rest, "x", quoted) == expected, (cut, quoted)
    assert one("x1 " * 5_000, "x", "x1 " * 30 + "x") == ["quote_cuts_word"]


@pytest.mark.parametrize("front", ["cities¹⁻³ with", "cities1–3 with", "the risk— \n with", "the risk‒which with", "the non-\n¹A with", "the <b>5 with"])
def test_a_quote_that_holds_a_note_or_a_dash_is_found_behind_many_cut_places(front):
    text = f"{front} insectsx " * 9 + f"{front} insects12 fell"  # the last place is whole, as the number is a note's
    for quoted in (f"{front} insects", f"{front.upper()} insects"):
        checked = check([source("s", text)], claim("x", quote("s", quoted)))[0]
        assert codes(checked) == []
        assert checked["evidence"][0]["match"] == ("exact" if quoted in text else "normalized")


def test_a_quote_behind_many_cut_places_counts_in_every_check():
    quoted = "The nightly job of the reconciliation service reported that the import"
    sources = [source("s", quoted + " is done"), source("o", (quoted + "er was busy\n") * 400 + quoted + " is done")]
    checked = check(sources, claim("x", quote("s", quoted, None, ["o"]), quote("o", quoted)))[0]
    assert codes(checked) == ["comparison_text_present"]
    assert checked["evidence"][0]["comparisons"][0]["status"] == "present"
    assert checked["evidence"][1]["position"]["line"] == 401


@pytest.mark.parametrize(
    "text, first, last, quoted, expected",
    [
        ("There is no evidence that coffee causes any cancer. More.", "coffee", None, "coffee causes any cancer", "quote_follows_negation"),
        ("There is no evidence that coffee causes any cancer. More.", "coffee", None, "COFFEE causes any cancer", "quote_follows_negation"),
        ("So the rate rose by 5 % in May", "the", " %", "the rate rose by 5", "quote_cuts_number"),
        ("So the rate rose by 5 % in May", "the", " %", "the rate ROSE by 5", "quote_cuts_number"),
        ("It was -2.4 degrees on the hill", "2.4", None, "2.4 degrees on the hill", "quote_cuts_number"),
        ("It was -2.4 degrees on the hill", "2.4", None, "2.4 DEGREES on the hill", "quote_cuts_number"),
        ("The sum was 120 000 francs", "The", " 000", "The SUM was 120", "quote_may_cut_number"),
        ("So the use of non-\nsmokers was planned", "smokers", None, "smokers was planned", "quote_cuts_word"),
        ("So the use of non-\nsmokers was planned", "So", "-", "the use of non", "quote_cuts_word"),
        ("It has non–small cell lung cancer", "small", None, "small cell lung cancer", "quote_cuts_word"),
        ("It has declined since 2019.13 However", "It", ".13", "It has declined since 2019", "quote_may_cut_number"),
        ("It has declined since 2019.13 However", "It", "13", "IT has declined since 2019.", "quote_may_cut_number"),
    ],
)  # fmt: skip
def test_what_stands_beside_a_location_still_counts(text, first, last, quoted, expected):
    location = {"text_index": 0, "start": text.index(first), "end": text.index(last) if last else len(text)}
    assert codes(check([source("s", text)], claim("x", quote("s", quoted, location)))[0]) == [expected]


@pytest.mark.parametrize(
    "quoted, start, end, expected",
    [
        ("one two three", "one", " four", []),
        ("ONE two three", "one", " four", []),
        ("two three four", "one", " four", ["quote_not_at_location"]),
        ("TWO three four", "one", " four", ["quote_not_at_location"]),
        ("two three four", "three", " five", ["quote_not_at_location"]),
        ("TWO three four", "three", " five", ["quote_not_at_location"]),
    ],
)
def test_what_stands_outside_a_location_is_not_at_it(quoted, start, end, expected):
    text = "Now zero one two three four five."
    location = {"text_index": 0, "start": text.index(start), "end": text.index(end)}
    assert codes(check([source("s", text)], claim("x", quote("s", quoted, location)))[0]) == expected


def test_the_sentence_around_a_quote_has_an_end():
    long = "word " * 1000
    checked = check([source("s", long + "a quote of words " + long)], claim("x", quote("s", "a quote of words")))[0]
    assert len(checked["evidence"][0]["sentence"]) == 2 * 1000 + len("a quote of words")


def test_a_quote_holds_all_of_a_number_with_large_signs():
    body = "売上高は1兆2,300億円、来場者は3万5000人だった。"
    for quoted, expected in (("1兆2,300億円", []), ("売上高は1兆", ["quote_cuts_number"]), ("2,300億円、来場者", ["quote_cuts_number"]), ("来場者は3万", ["quote_cuts_number"]), ("5000人だった", ["quote_cuts_number"]), ("来場者は3万5000人", [])):
        found = [code for code in codes(check([source("s", body)], claim("x", quote("s", quoted)))[0]) if code.startswith("quote_cuts")]
        assert found == expected, quoted


def test_the_quick_search_finds_the_same_whole_places():
    choose = random.Random(3)  # noqa: S311
    pieces = [
        "non-",
        "-19",
        "\u2011",
        "−2",
        "<",
        "~",
        "^6",
        "+",
        "×10⁶",
        "· 10⁶",
        "× 4",
        " x ",
        "х 3",
        "\\times ",
        "\\cdot 10^",
        "10**",
        "cm",
        "^{-3",
        "90s",
        "٪",
        "a.m.",
        "in.",
        ")",
        "]",
        "·",
        "・",
        " per\ncent",
        "\u00ad",
        "12",
        "12.4",
        ".",
        ",",
        "12",
        "1",
        "2",
        ".",
        ",",
        " ",
        "-",
        "−",
        "%",
        "$",
        "US$",
        "-€",
        "-€ ",
        "-USD ",
        "EUR 1",
        "－",
        " million",
        "²",
        "⁻³",
        "'120",
        "½",
        "x",
        "Ab",
        "e",
        "\u0301",
        "数",
        "兆",
        "2万",
        "3億5",
        "ก",
        "'t",
        "’t",
        "_",
        "(",
        "=",
        "½",
    ]
    for _ in range(9_000):
        text = "".join(choose.choice(pieces) for _ in range(choose.randrange(1, 9)))
        start = choose.randrange(len(text))
        needle = text[start : start + choose.randrange(1, 5)]
        at = text.find(needle)
        while at >= 0:
            quick = C._whole_place(needle, text.isascii()).match(text, at) is not None
            assert quick is (C._cut(text, at, at + len(needle)) is None), (text, needle, at)
            at = text.find(needle, at + 1)


NOTED = [
    "insects12", "insects¹²", "the US¹", "in 2019.13 However", "in 2019.13 km", "2019¹³", "45.¹³", "10⁶", "1.2 × 10⁶", "Ca²⁺", "\n1Excludes", "¹Excludes",
    "cities1,2", "cities¹,²", "risk—", "risk—\n", "–5", "5–10", "non-", "mea-\n", "—12", "insects¹²—", "<b>", ">5", " ", " ", "\n", ".", "smokers", "MW", "5€",
    "non–", "Non–\n", "COVID- \n ", "risk–\n", "low-and ", "low-\nor ", "x-y ", "19", "in 2019.13 (", "\n¹A ", "¹²In ", "¹⁰Be ", "1990s³", "3 × 4", "1.2 × 106", "(1)", "2'4", "5٪", "cm^-3",
    "a-\n¹Excl", "ies¹⁻³", "risk— \n saw", "risk‒which", "town--5", "5--10", "--3", "\n---\n", "‘1848’¹²", "2∙4", "2019^[3]^",
]  # fmt: skip


@pytest.mark.parametrize("own", list(C._APART))
def test_a_text_may_hold_the_signs_itself(own):
    text = f"The caf{own}e had 10⁶ cells of it. A{own} 2.4 degree rise was seen in insects12 {own} there."
    assert one(text, "x", "4  degree rise") == ["quote_cuts_number"]
    assert one(text, "x", "had  106 cells") == ["quote_cuts_number"]
    assert one(text, "x", "was  seen in insects") == []
    assert one(text, "x", f"insects12  {own} there") == []


def test_the_signs_for_notes_and_dashes_change_no_place():
    choose = random.Random(11)  # noqa: S311
    compared = signed = 0
    for _ in range(1_000):
        text = C._Text("".join(choose.choice(NOTED) for _ in range(choose.randrange(1, 7))))
        for step in range(3):
            form, beside = text.form(step), text.beside(step)
            if text.marked is None:
                assert beside is None
                continue
            signed += 1
            if beside is None:  # a few forms do not keep step, which is noticed
                continue
            compared += 1
            assert all(
                other in (one, *C._APART, "\u00ad") or one == C._JOINT for one, other in zip(form, beside, strict=True)
            ), (text.raw, step)
            start = choose.randrange(len(form))
            needle = form[start : start + choose.randrange(1, 9)]
            if step == 0:  # as the search makes it from a quote
                needle = C._Text(text.raw[start : start + len(needle)]).form(0)
            at = form.find(needle)
            while at >= 0:
                quick = C._whole_place(needle, beside.isascii(), True).match(beside, at) is not None
                assert quick is (C._cut_beside(beside, needle, at) is None), (text.raw, step, needle, at)
                at = form.find(needle, at + 1)
    assert compared > 0.98 * signed > 1_000


@pytest.mark.parametrize(
    "unit",
    ["¹,", "a¹", "¹a", "1¹", "—1", "—\n", "— ", "-a", "1·", "1^", ">1", "1,", "5 per ", "<a ", "<a =", "2019.1 ", "2019.1, 1 ", "2019.1 (", "insects12 ", "45.¹³ ", "a–", "non–", "a-\n", "- \n ", "-and ", "-\nor ", "1×", "1 x ", "\\times ", "(1) × ", "m^-3 ", "1'", "1٪", "¹A ", "a--", "1--", "1’¹", "1^[", "1a-", "1 mg-", "1 mg-2 mg ", "1 -", "1.-", "Jan 28-Feb 5 ", "9am-5pm ", "1 kg-1 km ", "1 mg-\n"],
)  # fmt: skip
def test_signs_beside_words_and_numbers_take_no_time(unit):
    text = unit * (200_000 // len(unit)) + "¹⁺ We saw 12.4 degrees in May."
    started = time.process_time()
    for quoted in ("4  degrees in May", unit.strip()[:2], unit.strip()[-1]):
        one(text, "x", quoted)
    assert time.process_time() - started < 20


def test_quotes_agree_with_the_verdict_on_one_quote():
    """The same quotes are missing, and the same locations, as for ``verify_quote``; only whole words are asked for on top."""
    choose = random.Random(5)  # noqa: S311
    pieces = [
        "alpha",
        "Beta",
        "ﬁnd",
        "“x”",
        "12.4",
        "-2.4",
        "1,200",
        "no",
        "\u00ad",
        "-\n",
        "-\u3000\n",
        "\u00a0",
        "\ufe32\n",
        "\n\n",
        " ",
        "  ",
    ]
    pieces += [".", ",", "größe", "データ", "e\u0301", "(", "–", "it"]

    def text(size):
        return "".join(choose.choice(pieces) + choose.choice(["", "", " "]) for _ in range(size))

    named = {"anchor_not_found": "location_not_found", "quote_not_at_anchor": "quote_not_at_location"}
    same = {"quote_not_found", *named.values()}
    seen = set()
    for _ in range(3000):
        body = "".join(f"{head}{text(choose.randrange(1, 7))}\n" for head in ("# One\n", "page 1\n", "# Two\n"))
        start = choose.randrange(len(body))
        quoted = body[start : start + choose.randrange(1, 12)] if choose.random() < 0.8 else text(2)
        quoted = quoted.swapcase() if choose.random() < 0.3 else quoted
        hint = choose.choice([None, "One", "Two", "page 1", "Three"])
        if not C._core_quotes.normalize_quote_text(quoted):
            continue
        verdict = C._core_quotes.verify_quote({}, body, quoted, hint)["result"]
        verdict = named.get(verdict, verdict)
        found = codes(check([source("s", body)], claim("x", quote("s", quoted, hint and {"hint": hint})))[0])
        if verdict == "quote_not_at_location" and "quote_not_found" in found:
            # Elsewhere it stands only inside a longer word or number.
            assert {"quote_cuts_word", "quote_cuts_number"} & set(codes(check([source("s", body)], claim("x", quote("s", quoted)))[0]))
            continue
        assert [code for code in found if code in same] == ([verdict] if verdict in same else []), (body, quoted, hint)
        seen.add(verdict)
    assert seen == same | {"verified", "quote_ambiguous"}


# ------------------------------------------------------------------------ numbers


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Search takes 2.4 seconds.", []),
        ("Search takes 42 seconds.", ["number_not_found"]),
        ("Search takes 4.2 seconds.", ["number_not_found"]),
        ("Search takes 24 seconds.", ["number_only_in_source"]),
        ("Search takes about 2 seconds.", ["number_rounded"]),
        ("Search takes -2.4 seconds.", ["number_unclear"]),
        ("Search takes 7 seconds.", ["number_may_be_a_word"]),
        ("Search takes 13 seconds.", ["number_not_found"]),
        ("Search doubled, says GPT-4.", []),
    ],
)
def test_a_number_is_looked_for_in_the_quote_and_then_in_the_source(text, expected):
    assert one(TASK, text, SEARCH) == expected


def test_a_number_word_of_the_quote_counts_like_the_number():
    assert one(TASK, "2 customers want it.", "Two customers asked for a faster filter.") == []
    assert one(TASK, "2 customers want it.", "There were 24 tests.") == ["number_only_in_source"]


@pytest.mark.parametrize(
    "text, quoted, expected",
    [
        ("It took 20 seconds.", "It took twenty-four seconds.", ["number_may_be_a_word"]),
        ("2 customers left.", "two million customers left it", ["number_may_be_a_word"]),
        ("100 customers left.", "three hundred customers left", ["number_may_be_a_word"]),
        ("It rose by 50%.", "fifty customers left the shop", ["number_not_found"]),
        ("1 customer complained.", "No one complained about it", ["number_may_be_a_word"]),
        ("It took 20 seconds.", "It took twenty whole seconds.", []),
        ("It cost $2M.", "It cost two dollars at the most", ["number_not_found"]),
        ("50 customers left.", "In the last quarter fifty customers left.", []),
        ("20 B cells", "there were twenty B cells in it", ["number_unclear"]),
        ("It lost 1.5E−3 in all.", "It lost 1.5E−5 in all.", ["number_not_found"]),
        ("The loss was 1.5e-3.", "the loss was 1.5e-5 here", ["number_not_found"]),
        ("The loss was 0.0015.", "the loss was 1.5e-3 here", []),
        ("It cost $1.5M.", "It cost $1.5B in all.", ["number_not_found"]),
        ("There were 10² of them.", "10³ of them were there", ["number_unclear"]),
        ("There were 10 of them.", "10^6 of them were there", ["number_unclear"]),
        ("There were 10^6 of them.", "10⁶ of them were there", []),
        ("It was ٢٤ in all.", "كان المجموع ٢٤ ريال في التقرير", []),
        ("There were 24 guests.", "客は24人でした、とても多い", []),
        ("売上は99です", "売上は24ですという報告", ["number_not_found"]),
        ("7 users left.", "All users of GPT-7 have left", ["number_unclear"]),
        ("Use 8080 for it.", "open http://localhost:8080/ in it", ["number_unclear"]),
    ],
)
def test_only_the_same_number_confirms_one(text, quoted, expected):
    assert one(quoted, text, quoted) == expected


# Correct claims whose number the evidence has in a way that is not read, each with a wrong one beside the same kind of evidence.
@pytest.mark.parametrize(
    "text, quoted, expected",
    [
        ("200 were left.", "There were two hundred left.", ["number_may_be_a_word"]),
        ("2,500 of them left.", "Two thousand five hundred of them left.", ["number_may_be_a_word"]),
        ("1,000 people came.", "A thousand people came to it.", ["number_may_be_a_word"]),
        ("36 plants closed.", "Three dozen plants closed in it.", ["number_may_be_a_word"]),
        ("It cost 2.5 million.", "It cost two and a half million euros.", ["number_may_be_a_word"]),
        ("50% of the plants closed.", "Half of the plants closed in it.", ["number_may_be_a_word"]),
        ("67% agreed.", "Two thirds of them agreed to it.", ["number_may_be_a_word"]),
        ("23 people came.", "Es waren dreiundzwanzig Personen da.", ["number_may_be_a_word"]),
        ("200 people came.", "Es waren zweihundert Personen da.", ["number_may_be_a_word"]),
        ("23 people came.", "Пришло двадцать три человека тогда.", ["number_may_be_a_word"]),
        ("200 people came.", "Их было двести в тот день.", ["number_may_be_a_word"]),
        ("23 people came.", "Ils étaient vingt-trois à venir.", ["number_may_be_a_word"]),
        ("23 people came.", "Eran veintitrés en la sala aquel día.", ["number_may_be_a_word"]),
        ("23 people came.", "大会には二十三人が参加したという。", ["number_may_be_a_word"]),
        ("35 were left.", "There were 24 left in the third quarter.", ["number_not_found"]),
        ("It rose by 35 per cent.", "It rose by 12 per cent in all.", ["number_not_found"]),
        ("Es waren 35.", "Im 19. Jahrhundert waren es 24.", ["number_not_found"]),
        ("It rose to 35 million.", "It rose to 24 million in all.", ["number_not_found"]),
        ("35 stayed.", "Some of them, one or two, left; 24 stayed.", ["number_not_found"]),
        ("50% were women.", "About half were women in it.", ["number_may_be_a_word"]),
        ("33% said yes.", "One third said yes, one-fifth said no.", ["number_may_be_a_word"]),
        ("25% agreed.", "Twenty-five percent agreed to it.", ["number_may_be_a_word"]),
        ("20 % stimmten zu.", "Zwanzig Prozent stimmten zu am Ende.", ["number_may_be_a_word"]),
        ("50 % согласились.", "Пятьдесят процентов согласились с этим.", ["number_may_be_a_word"]),
        ("He waited 2.5 years.", "Er wartete zweieinhalb Jahre darauf.", ["number_may_be_a_word"]),
        ("30年前に始まった。", "それは三十年前に始まったという。", ["number_may_be_a_word"]),
        ("It enrolled 35 patients.", "A two-year study enrolled 24 patients.", ["number_not_found"]),
        ("They had 35.", "They had two six-month courses for 24.", ["number_not_found"]),
        ("35 % entfielen darauf.", "In der ersten Hälfte 2023 waren es 12 %.", ["number_not_found"]),
        ("35 % entfielen darauf.", "Vor einem halben Jahr waren es 12 %.", ["number_not_found"]),
        ("Рост 35 %.", "В первой половине года рост был 12 %.", ["number_not_found"]),
        ("Revenue rose by 35%.", "Revenue rose by 12% in the first half of 2023.", ["number_not_found"]),
        ("35% improved.", "In a double-blind trial, 12% improved.", ["number_not_found"]),
        ("Es besserten sich 35 %.", "In einer Doppelblindstudie besserten sich 12 %.", ["number_not_found"]),
        ("35人が参加した。", "十一月に24人が参加したという。", ["number_not_found"]),
        ("It was in May 2021.", "There were two hundred left in it.", ["number_not_found"]),
        # The two digits behind a year are a year.
        ("It grew in 2020-24.", "It grew in 2020–2024 by a lot.", []),
        ("It grew in 2020-25.", "It grew in 2020–2024 by a lot.", ["number_not_found"]),
        ("It grew in 2021.", "It grew in 2020/21 by a lot.", ["number_unclear"]),
        ("It grew in 2022.", "It grew in 2020/21 by a lot.", ["number_not_found"]),
        ("It grew in 2019–2020.", "It grew in 2019/20 by a lot.", []),
        ("It ran in 2010–2011.", "It began on 2010-11-05 with 24 people.", ["number_not_found"]),
        ("In 2020 it grew.", "二〇二〇年に大きく増えたという。", ["number_unclear"]),
        # A year is not rounded, a count is.
        ("It grew in 2020.", "It grew in 2019 by a lot.", ["number_unclear"]),
        ("It grew in 2000.", "It grew from 1998 on by a lot.", ["number_unclear"]),
        ("About 2,000 people came.", "In all 1,998 people came to it.", ["number_rounded"]),
        ("About 2000 people came.", "In all 1,998 people came to it.", ["number_rounded"]),
        ("It grew in 2020.", "It grew in May 2019 by a lot.", ["number_not_found"]),
        # A table can say in its head that its numbers are thousands or millions.
        ("It earned $1.2 million.", "Revenue | 1,234 | 2,345 |", ["number_unclear"]),
        ("It earned $1.23 billion.", "Revenue | 1,234 | 2,345 |", ["number_unclear"]),
        ("It earned $1.2M.", "Revenue | 1,234 | 2,345 |", ["number_unclear"]),
        ("It earned $1.3 million.", "Revenue | 1,234 | 2,345 |", ["number_not_found"]),
        ("It sold 2 million units.", "It sold 5 million units in 2019.", ["number_not_found"]),
        ("It has 1 million readers.", "It has 1,024 pages and 5 million readers.", ["number_not_found"]),
        ("It earned $1.2 million.", "Revenue (in thousands) 1,234 Costs 987", ["number_unclear"]),
        # Scale words of other languages.
        ("It was 3 million euros.", "Es waren 3 Millionen Euro im Jahr.", []),
        ("It was 3 billion euros.", "C'était 3 milliards d'euros en tout.", []),
        ("It was 3 billion euros.", "Fueron 3 mil millones de euros en total.", []),
        ("It was 3 billion euros.", "Es waren 3 Millionen Euro im Jahr.", ["number_not_found"]),
        # Times, which can be written in words too.
        ("It opens at 7 p.m.", "The doors open at 19:00 today.", []),
        ("It opens at 8 p.m.", "The doors open at 19:00 today.", ["number_not_found"]),
        ("Es öffnet um 8 Uhr.", "Es öffnet um acht Uhr am Morgen.", ["number_may_be_a_word"]),
        ("Доходы выше расходов на 4,5 млн.", "Доходы 96,3 млн, расходы 91,8 млн. Пришло 215,4 тыс. человек.", ["number_looks_computed"]),
        ("It raised $3,000.", "It raised $3 mil in May of it.", ["number_unclear"]),
    ],
)  # fmt: skip
def test_what_is_not_read_is_a_doubt_and_no_mistake(text, quoted, expected):
    assert one(quoted, text, quoted) == expected


@pytest.mark.parametrize(
    ("quoted", "code", "right", "wrong"),
    [
        ("The whole thing took a day in the end.", "may_be_a_word", ["It took 24 hours.", "It took 1,440 minutes."], ["It took 36 hours.", "It took 24 weeks."]),
        ("The whole thing took two weeks in the end.", "may_be_a_word", ["It took 14 days.", "It took 336 hours."], ["It took 21 days.", "It took 14 months."]),
        ("The whole thing took a fortnight in the end.", "may_be_a_word", ["It took 14 days."], ["It took 15 days."]),
        ("The whole thing took half an hour in the end.", "may_be_a_word", ["It took 30 minutes.", "It took 1,800 seconds."], ["It took 45 minutes."]),
        ("The whole thing took an hour and a half in the end.", "may_be_a_word", ["It took 90 minutes.", "It took 1.5 hours."], ["It took 80 minutes."]),
        ("The whole thing took a quarter of an hour in the end.", "may_be_a_word", ["It took 15 minutes."], ["It took 25 minutes."]),
        ("The whole thing took thirty-six hours in the end.", "may_be_a_word", ["It took 1.5 days."], ["It took 2.5 days."]),
        ("The whole thing took two decades in the end.", "may_be_a_word", ["It took 20 years.", "It took 240 months."], ["It took 25 years."]),
        ("The whole thing took a year and a half in the end.", "may_be_a_word", ["It took 18 months."], ["It took 15 months."]),
        ("They met daily in the hall.", "may_be_a_word", ["They met every 24 hours."], ["They met every 48 hours."]),
        ("It was a week-long test of it.", "may_be_a_word", ["It was a 168-hour test."], ["It was a 48-hour test."]),
        ("It is half a kilometre away from the river.", "may_be_a_word", ["It is 500 m away."], ["It is 250 m away."]),
        ("It weighs a tonne in the end.", "may_be_a_word", ["It weighs 1,000 kg."], ["It weighs 1,500 kg."]),
        ("Das Ganze dauerte am Ende anderthalb Stunden.", "may_be_a_word", ["Es dauerte 90 Minuten."], ["Es dauerte 75 Minuten."]),
        ("Das Ganze dauerte am Ende eine Dreiviertelstunde.", "may_be_a_word", ["Es dauerte 45 Minuten."], ["Es dauerte 35 Minuten."]),
        ("Es war eine zweijährige Studie an Kindern.", "may_be_a_word", ["Die Studie dauerte 24 Monate."], ["Die Studie dauerte 18 Monate."]),
        ("Le tout a duré deux heures et demie au total.", "may_be_a_word", ["Cela a duré 150 minutes."], ["Cela a duré 130 minutes."]),
        ("Le tout a duré un quart d'heure au total.", 'may_be_a_word', ['Cela a duré 15 minutes.'], ['Cela a duré 25 minutes.']),
        ("Todo aquello duró hora y media al final.", "may_be_a_word", ["Duró 90 minutos."], ["Duró 100 minutos."]),
        ("Todo aquello duró once días al final.", "may_be_a_word", ["Duró 264 horas."], ["Duró 284 horas."]),
        ("Всё это заняло полтора года в итоге.", "may_be_a_word", ["Это заняло 18 месяцев."], ["Это заняло 15 месяцев."]),
        ("Всё это заняло сутки в итоге.", "may_be_a_word", ["Это заняло 24 часа."], ["Это заняло 34 часа."]),
        ("Это был трёхдневный семинар для врачей.", "may_be_a_word", ["Семинар шёл 72 часа."], ["Семинар шёл 82 часа."]),
        ("整个过程总共花了一个半小时。", "may_be_a_word", ["花了90分钟。"], ["花了80分钟。"]),
        ("全部で二年半かかったということです。", "may_be_a_word", ["30か月かかった。"], ["40か月かかった。"]),
        ("One in four people left the town.", "may_be_a_word", ["25% of them left.", "The share was 0.25."], ["35% of them left.", "The share was 0.35."]),
        ("Three out of five patients relapsed.", "may_be_a_word", ["60% relapsed."], ["65% relapsed."]),
        ("Nine out of 10 adults agree with it.", "may_be_a_word", ["90% agree."], ["95% agree."]),
        ("The risk is one in a thousand each year.", "may_be_a_word", ["The risk is 0.1%."], ["The risk is 1.5%."]),
        ("Every third patient relapsed within a year.", "may_be_a_word", ["33% relapsed."], ["43% relapsed."]),
        ("Jeder vierte Mensch raucht in dieser Region.", "may_be_a_word", ["25 % rauchen."], ["35 % rauchen."]),
        ("Un adulte sur quatre fume dans cette région.", "may_be_a_word", ["25 % fument."], ["35 % fument."]),
        ("Uno de cada cuatro adultos fuma en esta región.", "may_be_a_word", ["El 25 % fuma."], ["El 35 % fuma."]),
        ("Каждый четвёртый взрослый курит в этом регионе.", "may_be_a_word", ["Курят 25 %."], ["Курят 35 %."]),
        ("この地域では成人の四人に一人が喫煙している。", "may_be_a_word", ["25%が喫煙する。"], ["35%が喫煙する。"]),
        ("该地区每四个成年人中就有一人吸烟。", "may_be_a_word", ["25%的人吸烟。"], ["35%的人吸烟。"]),
        ("It is the thirteenth largest city of the country.", "may_be_a_word", ["It is the 13th largest city."], ["It is the 14th largest city."]),
        ("Das zwanzigste Treffen fand im Herbst statt.", "may_be_a_word", ["Es war das 20. Treffen."], []),
        ('Le vingt-deuxième anniversaire a été fêté.', 'may_be_a_word', ["C'était le 22e anniversaire."], []),
        ("The meeting is on the fifth of May there.", "may_be_a_word", ["The meeting is on 5 May."], ["The meeting is on 15 May."]),
        ("La reunión es el cinco de mayo allí.", "may_be_a_word", ["La reunión es el 5 de mayo."], ["La reunión es el 15 de mayo."]),
        ("It closed on Christmas Eve for good.", "may_be_a_word", ["It closed on 24 December."], ["It closed on 26 December."]),
        ("It is 10 inches long in all.", "unclear", ["It is 25.4 cm long.", "It is 25 cm long."], ["It is 35 cm long."]),
        ("It is 30 miles away from here.", "unclear", ["It is 48 km away.", "It is 50 km away."], ["It is 60 km away."]),
        ("It is 3 feet high in all of it.", "unclear", ["It is 90 cm high.", "It is 0.91 m high."], ["It is 120 cm high."]),
        ("It weighs 1,450 pounds in all of it.", "unclear", ["It weighs 658 kg."], ["It weighs 958 kg.", "It weighs 490,000 grams."]),
        ("It covers 1,000 acres in all of it.", "unclear", ["It covers 405 hectares."], ["It covers 505 hectares."]),
        ("It drove at 62 mph on the road.", "unclear", ["It drove at 100 km/h."], ["It drove at 130 km/h.", "It drove at 1,000 km/h."]),
        ("It was 98.6 °F in the room.", "unclear", ["It was 37 °C."], ["It was 47 °C."]),
        ("It was 5 °F in the room there.", "unclear", ["It was -15 °C."], ["It was 15 °C."]),
        ("It rose by 2.7 °F within a century.", "unclear", ["It rose by 1.5 °C."], ["It rose by 2.5 °C."]),
        ("They use 1 kWh of it in all.", "unclear", ["They use 3.6 MJ."], ["They use 4.6 MJ."]),
        ("It runs for 3 months in all of it.", "unclear", ["It runs for 90 days.", "It runs for 13 weeks."], ["It runs for 80 days."]),
        ("It runs for 365 days in all of it.", "unclear", ["It runs for 52 weeks.", "It runs for 12 months."], ["It runs for 62 weeks.", "It runs for 14 months."]),
        ("He is 6 ft 2 in tall by now.", "unclear", ["He is 1.88 m tall.", "He is 188 cm tall."], ["He is 1.68 m tall."]),
        ('He is 6\'2" tall by now.', 'unclear', ['He is 1.88 m tall.'], ['He is 1.68 m tall.']),
        ("The baby weighed 7 lb 4 oz at birth.", "unclear", ["It weighed 3.3 kg."], ["It weighed 4.3 kg."]),
        ("It took 2 years and 6 months in all.", "unclear", ["It took 30 months.", "It took 2.5 years."], ["It took 26 months.", "It took 3.5 years."]),
        ("Elle mesure 1 m 85 depuis des années.", "unclear", ["Elle mesure 1,85 m."], ["Elle mesure 1,65 m."]),
        ("The rate is 2.5% in all of them.", "unclear", ["The rate is 25 per 1,000."], ["The rate is 35 per 1,000."]),
        ("The rate is 5% in all of them.", "unclear", ["It hits 1 in 20 people."], ["It hits 1 in 30 people."]),
        ("It costs $0.99 in all shops.", "unclear", ["It costs 99 cents."], ["It costs 89 cents."]),
        ("It costs 99 cents in all shops.", "unclear", ["It costs $0.99."], ["It costs $0.89."]),
        ("25% of patients relapsed within a year.", "looks_computed", ["75% did not relapse."], ["65% did not relapse."]),
        ("They found 40 in May, 50 in June and 60 in July.", "looks_computed", ["In all they found 150."], ["In all they found 160."]),
        ("There were twelve men and nine women in it.", "looks_computed", ["There were 21 people."], ["There were 31 people."]),
        ("It was built in 1876 by hand.", "rounded", ["It is a 19th-century house.", "It was built in the 19th century.", "Es stammt aus dem 19. Jahrhundert.", "Il date du 19e siècle.", "Он построен в 19 веке.", "それは19世紀のものだ。"], ["It was built in the 18th century.", "It has 19 rooms.", "It was built in the 1700s."]),
        ("It was built in 1996 by hand.", "rounded", ["It was built in the 1990s.", "Es stammt aus den 1990er Jahren.", "Il date des années 1990.", "Он построен в 1990-х годах.", "1990年代のものだ。"], ["It was built in the 1980s.", "It was built in the 2000s."]),
    ],
)  # fmt: skip
def test_a_number_that_the_quote_gives_in_another_way_is_no_mistake(quoted, code, right, wrong):
    for text in right:
        found = one(quoted, text, quoted)
        assert found[-1] == f"number_{code}", text
        assert set(found) <= {f"number_{code}", "number_may_be_a_word"}, text
    for text in wrong:
        assert "number_not_found" in one(quoted, text, quoted), text


@pytest.mark.parametrize(
    ("quoted", "right", "wrong"),
    [
        ("Revenue ($m): 412.3 in 2024.", ["It earned $412,300,000.", "It earned $412 million."], ["It earned $512,300,000.", "It earned $512 million."]),
        ("Revenue in millions of dollars: 412.3 in 2024 and 398.1 in 2023.", ["It earned $412,300,000.", "It earned $398 million."], ["It earned $388 million.", "It earned $422,300,000."]),
        ("| Revenue ($M) | 2024 |\n| | 914.37 |", ["It earned $914,400,000.", "It earned $914 million."], ["It earned $924,400,000."]),
        ("Members (thousands): 5 in 2024.", ["It has 5,000 members."], ["It has 6,000 members."]),
        ("Umsatz in Mio. €: 412,3 im Jahr 2024.", ["Es waren 412.300.000 Euro.", "Es waren 412,3 Mio. Euro."], ["Es waren 422.300.000 Euro."]),
        ("Es waren 4.912 T€ im Jahr.", ["Es waren 4,9 Mio. Euro.", "Es waren 4.912.000 Euro."], ["Es waren 5,9 Mio. Euro.", "Es waren 4.812.000 Euro."]),
        ("Es waren TEUR 850 im Jahr.", ["Es waren 850.000 Euro."], ["Es waren 950.000 Euro."]),
        ("Der Umsatz lag bei 35.430,6 TEUR im Jahr.", ["Es waren 35.430.600 Euro.", "Es waren 35,4 Mio. Euro."], ["Es waren 36.430.600 Euro."]),
        ("Der Umsatz lag bei 7.784,157 Mio. Euro im Jahr.", ["Es waren 7.784.157 TEUR.", "Es waren T€ 7.784.157."], ["Es waren 7.884.157 TEUR."]),
        ("Der Umsatz lag bei 940,277 Mio. Euro im Jahr.", ["Es waren 940,3 Mio. Euro.", "It was 940.3 million euros."], ["Es waren 950,3 Mio. Euro."]),
        ("It sold 12,345 of them in all.", [], ["It sold 13 of them.", "It sold 12.4 million of them."]),
        ("There were 412.3 tonnes and 98 people.", [], ["It earned $412,300,000."]),
    ],
)  # fmt: skip
def test_a_number_in_the_scale_of_its_table_is_no_mistake(quoted, right, wrong):
    for text in right:
        assert one(quoted, text, quoted) == ["number_unclear"], text
    for text in wrong:
        assert one(quoted, text, quoted) == ["number_not_found"], text


def test_a_whole_source_gives_its_numbers_in_the_scale_that_it_names():
    table = "Revenue ($m)\n2024 | 412.3 | 398.1\n2023 | 1,234 | 87"
    for text, sources, expected in (
        ("It earned $412 million.", table, "number_unclear"), ("It earned $412,300,000.", table, "number_unclear"), ("It earned $422 million.", table, "number_not_found"),
        # Without a scale that is named there, a long text would have a number for almost anything.
        ("It earned $412 million.", table.replace("($m)", ""), "number_not_found"), ("It is 25.4 cm long.", "It is 10 inches long.", "number_unclear"),
        # It has a year of almost every century, too.
        ("It dates from the 19th century.", "It was built in 1876.", "number_unclear"), ("It dates from the 18th century.", "It was built in 1876.", "number_not_found"),
    ):  # fmt: skip
        given = request("check_numbers", [source("s", sources)], statements=[{"id": "a", "text": text, "source_ids": ["s"]}])
        found = answer("check_numbers", given)["statements"][0]["findings"]
        assert [finding["code"] for finding in found] == [expected], text


def test_all_numbers_of_several_quotes_can_add_up():
    parts = ["In May 41 of them came.", "In June 50 of them came.", "In July 2024 60 of them came."]
    quotes = [quote("s", part) for part in parts]
    for text, expected in (("In all 151 came.", ["number_looks_computed"]), ("In all 161 came.", ["number_not_found"])):
        checked = check([source("s", " ".join(parts))], claim(text, *quotes))[0]
        assert codes(checked) == expected, text


@pytest.mark.parametrize(
    ("quoted", "right", "wrong"),
    [
        ("The driver had a blood alcohol level of 1.2 per mille.", ["It was 0.12%."], ["It was 1.4%."]),
        ("Rendez-vous à deux heures et demie de l'après-midi.", ["Rendez-vous à 14 h 30."], []),
        ("All of the water samples held microplastics.", ["They were in 100% of the samples."], ["They were in 90% of the samples."]),
        ("None of the water samples held microplastics.", ["They were in 0% of the samples."], []),
        ("今年以来，约三成的订单来自海外。", ["海外订单约占30%。"], ["海外订单约占40%。"]),
        ("会员购票可享受七折优惠。", ["会员买票能便宜30%。"], ["会员买票能便宜40%。"]),
        ("The desk is staffed round the clock.", ["It is open 24 hours a day."], ["It is open 34 hours a day."]),
        ("Das Zentrum stammt aus den frühen Achtzigerjahren.", ["Gebaut wurde es Anfang der 1980er-Jahre."], ["Gebaut wurde es Anfang der 1970er-Jahre."]),
        ("The galaxy contains an estimated 3 × 10^11 stars.", ["It has 300 billion stars."], ["It has 30 billion stars."]),
        ("It has some 25,000 copies per millilitre.", ["It has 2.5 × 10^4 copies."], ["It has 2.5 × 10^5 copies."]),
        ("The relative risk of stroke was 0.80 in the treatment group.", ["The risk was 20% lower."], ["The risk was 30% lower."]),
        ("The index stood at 112 at the end of it.", ["It was up by 12%."], ["It was up by 22%."]),
        ("Une quinzaine de maisons ont été endommagées.", ["Environ 15 maisons sont abîmées."], ["Environ 25 maisons sont abîmées."]),
        ("Два десятка спасателей искали туристов.", ["Их искали 20 спасателей."], ["Их искали 30 спасателей."]),
        ("The novelist is a sprightly octogenarian by now.", ["She is in her 80s."], ["She is in her 70s."]),
        ("この監督は来月、還暦を迎えるという。", ["監督は来月60歳になる。"], ["監督は来月70歳になる。"]),
        ("The town will mark its bicentenary in June.", ["It is the town's 200th anniversary."], ["It is the town's 300th anniversary."]),
        ("They celebrated their golden wedding anniversary.", ["They have been married for 50 years."], ["They have been married for 60 years."]),
        ("They won the downhill by three hundredths of a second.", ["The margin was 0.03 seconds."], ["The margin was 0.3 seconds."]),
        ("Rund eine Viertelmillion Besucher kam zum Fest.", ["Es kamen 250.000 Besucher."], []),
        ("The print run was one and a quarter million copies.", ["It was 1.25 million copies."], []),
        ("The scheme has given houses to 3.5 lakh families.", ["It gave houses to 350,000 families."], ["It gave houses to 3,500,000 families."]),
        ("The lighthouse lies at 48°30′ north of it.", ["The latitude is 48.5° N."], ["The latitude is 48.3° N."]),
        ("この制度は令和3年4月に始まったという。", ["It was launched in April 2021."], ["It was launched in April 2020."]),
        ("大桥于二〇〇八年五月正式通车了。", ["大桥在2008年5月通车。"], ["大桥在2009年5月通车。"]),
        ("Super Bowl XXXIV was decided on the final play.", ["Super Bowl 34 was close."], ["Super Bowl 36 was close."]),
        ("They won in two hours, nineteen minutes and forty-eight seconds.", ["Their time was 2:19:48."], ["Their time was 2:29:48."]),
        ("Los termómetros marcaron ocho grados bajo cero.", ["Se registraron −8 °C."], []),
        ("空港から市内まではバスで1時間半かかる。", ["所要時間は90分だ。"], ["所要時間は80分だ。"]),
        ("他在这所学校任教了半个世纪之久。", ["他教了50年书。"], ["他教了60年书。"]),
        ("The rise was 2.7 °F over the last century.", ["It warmed by 1.5 °C."], ["It warmed by 2.5 °C."]),
        ("The highest temperature of the year was 35 °C.", ["It was 95 °F."], ["It was 63 °F."]),
        ("Consumer prices were unchanged from the month before.", ["The change was 0.0%."], ["The change was 0.4%."]),
    ],
)  # fmt: skip
def test_what_writers_say_for_a_number_is_no_mistake(quoted, right, wrong):
    for text in right:
        found = one(quoted, text, quoted)
        assert set(found) <= {"number_unclear", "number_may_be_a_word", "number_looks_computed", "number_rounded"}, (text, found)
    for text in wrong:
        assert "number_not_found" in one(quoted, text, quoted), text


@pytest.mark.parametrize(
    ("quoted", "claims"),
    [
        # A part of a century or decade that the claim names has to fit, and an amount is no year.
        ("The museum was founded in 1887 by the town.", {"It is of the early 19th century.": "not_found", "It is of the late 19th century.": "rounded", "It is of the 19th century.": "rounded", "It is of the first half of the 19th century.": "not_found"}),
        ("The factory closed in 1999 for good.", {"It closed at the beginning of the 1990s.": "not_found", "It closed in the late 1990s.": "rounded", "Es schloss Anfang der 1990er Jahre.": "not_found", "Она закрылась в конце 1990-х годов.": "rounded"}),
        ("It lies on a hill 1520 metres high and dates from 1712.", {"It dates from the 16th century.": "not_found", "It dates from the 18th century.": "rounded"}),
        ("The village has 1850 inhabitants and a church of 1732.", {"The church is of the 19th century.": "unclear"}),
        ("It was made in 1750 BC by hand.", {"It is of the 18th century.": "unclear", "It is of the 18th century BC.": "rounded", "It is of the 17th century BC.": "not_found"}),
        ("It was made in 1790 v. Chr. by hand.", {"It is of the early 18th century BC.": "rounded", "It is of the late 18th century BC.": "not_found", "Es ist aus dem 18. Jahrhundert v. Chr.": "rounded"}),
        # And a year has to be at an end of the part that the quote names.
        ("It was built in the second half of the 19th century.", {"It was built after 1850.": "unclear", "It was built after 1860.": "not_found"}),
        ("It was built in the first quarter of the 19th century.", {"It was built before 1825.": "unclear", "It was built before 1850.": "not_found"}),
        ("Output peaked in the mid-seventies there.", {"Output peaked around 1975.": "unclear", "Output peaked around 1977.": "not_found"}),
        ("It will melt by the end of the 21st century.", {"It will melt by 2100.": "unclear", "It will melt by 2026.": "not_found", "It will melt by 2050.": "not_found"}),
        # A tonne has one size, and an English ton another one, too.
        ("The truck weighs 2 tonnes in all.", {"It weighs 4,400 pounds.": "unclear", "It weighs 4,000 pounds.": "not_found", "It weighs 2,000 kg.": "unclear"}),
        ("The truck weighs 2 tons in all.", {"It weighs 4,400 pounds.": "unclear", "It weighs 4,000 pounds.": "unclear", "It weighs 2,000 kg.": "unclear", "It weighs 3,000 kg.": "not_found"}),
        # Words with two meanings.
        ("The mean pain score of 62 patients was low.", {"20% of them relapsed.": "not_found", "20 of them relapsed.": "not_found"}),
        ("They got weekly injections, measured hourly.", {"52% of them responded.": "not_found", "24% of them responded.": "not_found"}),
        ("All patients were followed, and 82% recovered.", {"100% of them recovered.": "not_found"}),
        ("They were given a dose of 50 mg of it.", {"2% of them had nausea.": "not_found"}),
        ("The result was significant there (p = 0.04).", {"96% of them improved.": "not_found"}),
        ("The 95% CI was wide in this study of it.", {"101 patients took part.": "not_found"}),
        ("Of its rooms 5 are closed at the moment.", {"It covers 500 m².": "not_found"}),
        ("They take it three times a day with water.", {"It rose by 200%.": "not_found"}),
        # An amount for another time, and what a factor makes of a number.
        ("The factory produces 1.2 million cars a year.", {"It makes 100,000 cars a month.": "unclear", "It makes 200,000 cars a month.": "not_found", "It makes 100,000 cars a week.": "not_found"}),
        ("The annual rent is $12,000 for the shop.", {"The rent is $1,000 a month.": "unclear", "The rent is $1,100 a month.": "not_found", "The rent is $1,000.": "not_found"}),
        ("Es sind 2.000 Stück im Monat gebaut worden.", {"Jährlich sind es 24.000 Stück.": "unclear", "Jährlich sind es 26.000 Stück.": "not_found"}),
        ("每年生产1200万辆汽车。", {"每月生产100万辆。": "unclear", "每月生产200万辆。": "not_found"}),
        ("It has 96 musicians, twice as many as before.", {"It had 48 musicians before.": "looks_computed", "It had 32 musicians before.": "not_found"}),
        ("Sales tripled from $10 million last year.", {"Sales reached $30 million.": "looks_computed", "Sales reached $20 million.": "not_found"}),
        ("Der Umsatz hat sich auf 40 Mio. Euro verdoppelt.", {"Zuvor waren es 20 Mio. Euro.": "looks_computed", "Zuvor waren es 30 Mio. Euro.": "not_found"}),
        ("Staff was halved from 120 last year.", {"Staff fell to 60.": "looks_computed", "Staff fell to 50.": "not_found"}),
        # A part of a total, both readings of a number, and two dimensions with one unit.
        ("Half of the 600 patients were women.", {"300 of them were women.": "looks_computed", "280 of them were women.": "not_found"}),
        ("60% of the 300 patients were women.", {"180 of them were women.": "looks_computed", "160 of them were women.": "not_found"}),
        ("Zwei Drittel der 1.200 Gäste kamen.", {"Es kamen 800 Gäste.": "looks_computed", "Es kamen 900 Gäste.": "not_found"}),
        ("Von 1.200 Befragten stimmten 300 zu.", {"25 % stimmten zu.": "looks_computed", "35 % stimmten zu.": "not_found"}),
        ("It covers 120 square kilometres and has 60,000 inhabitants.", {"There are 500 of them per km².": "looks_computed", "There are 50 of them per km².": "not_found"}),
        ("1964年に東京で開かれた大会だ。", {"昭和39年に開かれた。": "unclear", "昭和49年に開かれた。": "not_found"}),
    ],
)  # fmt: skip
def test_what_only_looks_like_the_number_does_not_excuse_it(quoted, claims):
    for text, expected in claims.items():
        assert one(quoted, text, quoted) == [f"number_{expected}"], text


@pytest.mark.parametrize(
    ("quoted", "claims"),
    [
        # The quote names another part of the century, or has another year, too.
        ("The abbey was rebuilt in the first half of the nineteenth century.", {"It was rebuilt in the second half of the 19th century.": "unclear", "It was rebuilt in the early 19th century.": None, "It was rebuilt in the 19th century.": None}),
        ("Goethe wurde 1749 geboren und starb 1832.", {"Er starb im 19. Jahrhundert.": "unclear", "Er starb im 17. Jahrhundert.": "not_found"}),
        ("The house was built in 1876 and restored in 1890.", {"It was built in the 19th century.": "rounded"}),
        ("The house was built in the late 19th century.", {"It was built in 1801.": "not_found", "It was built in 1900.": "unclear"}),
        # Words for a number of another size, and a century that is no sum.
        ("En 1945 il y avait seize invités à la fête.", {"C'était en 1954.": "not_found", "C'était en 61.": "may_be_a_word"}),
        ("It has sixteen chapels and was built in 1450 there.", {"It is of the 16th century.": "not_found"}),
        ("It was built in nineteen fifty-four by hand.", {"It is of the 20th century.": "may_be_a_word", "It is of the 1950s.": "may_be_a_word"}),
        ("The village had a population of about 1850.", {"It is of the 19th century.": "unclear"}),
        ("It has 12 chapels and 4 towers and is of 1450.", {"It is of the 16th century.": "not_found", "It has 16 of them.": "looks_computed"}),
        ("Von den 2.400 Beschäftigten arbeiten 600 in Teilzeit.", {"1.800 arbeiten in Vollzeit.": "looks_computed", "1.700 arbeiten in Vollzeit.": "not_found"}),
        ("Die Zahl der Einwohner wuchs von 1,2 auf 1,8 Millionen.", {"Sie wuchs um 600.000 Einwohner.": "looks_computed", "Sie wuchs um 500.000 Einwohner.": "not_found"}),
        ("Revenue rose 20% to $360 million in 2023.", {"It had been $300 million.": "looks_computed", "It had been $288 million.": "not_found", "It grew by $60 million.": "looks_computed", "It grew by $72 million.": "not_found"}),
        # Numbers with one scale word, and what follows from a part, a change or a length of time.
        ("Revenue rose from $1.2 to $1.5 billion in 2025.", {"It rose by 25%.": "looks_computed", "It rose by $300 million.": "looks_computed", "It rose by 35%.": "not_found"}),
        ("Der Umsatz stieg von 1,2 auf 1,5 Millionen Euro.", {"Er stieg um 25 %.": "looks_computed", "Er stieg um 52 %.": "not_found"}),
        ("Revenue rose 20% to $60 million in all.", {"It was $50 million before.": "looks_computed", "It was $45 million before.": "not_found"}),
        ("Von den 1.200 Beschäftigten arbeitet ein Viertel in Teilzeit.", {"900 von ihnen arbeiten in Vollzeit.": "looks_computed", "800 von ihnen arbeiten in Vollzeit.": "not_found"}),
        ("The bridge was completed in 1876 after nine years of work.", {"Work began in 1867.": "looks_computed", "Work began in 1868.": "not_found"}),
        ("The contract is valid for two years from 1 March 2021.", {"It expires on 1 March 2023.": "unclear", "It expires on 1 March 2024.": "not_found"}),
        ("参加者600人のうち3分の2が女性だった。", {"400人が女性だった。": "looks_computed", "350人が女性だった。": "not_found"}),
        ("公司营业收入3.5亿元，同比增长两成。", {"同比增长20%。": "may_be_a_word", "同比增长30%。": "not_found"}),
        ("A pint of beer costs £4.80, up a fifth in two years.", {"It costs 20% more.": "may_be_a_word", "It costs 25% more.": "not_found"}),
    ],
)  # fmt: skip
def test_what_a_quote_says_beside_the_number_counts(quoted, claims):
    for text, expected in claims.items():
        assert one(quoted, text, quoted) == ([] if expected is None else [f"number_{expected}"]), text


def test_another_quote_with_another_year_leaves_a_doubt():
    def of(*quotes):
        given = claim("It was built in the 19th century.", *(quote("s", quoted) for quoted in quotes))
        return codes(check([source("s", " ".join(quotes))], given)[0])

    assert of("The church was restored in 1876.", "It is a fine church in the town.") == ["number_rounded"]
    assert of("The church was restored in 1876.", "The church was built in 1750.") == ["number_unclear"]
    assert of("The church was restored in 1876.", "The roof was mended in 1881.") == ["number_rounded"]


def test_a_year_at_the_turn_of_two_centuries():
    quoted = "The house was built in 1899 for the mayor."
    assert one(quoted, "It is of the turn of the 19th and 20th centuries.", quoted) == ["number_rounded"] * 2
    assert one(quoted, "It is of the turn of the 18th and 19th centuries.", quoted) == ["number_not_found"] * 2


def test_a_word_for_a_number_may_go_over_a_line():
    for gap in ("\n", "\u00a0", "\t", "\r\n", " \n"):
        quoted = f"The trial lasted twenty{gap}four hours in all."
        assert one(quoted, "The trial lasted 24 hours.", quoted) == ["number_may_be_a_word"], repr(gap)


def test_a_small_negative_number_needs_its_word_in_the_quote():
    assert one("It fell to eight degrees below zero there.", "It was -8 °C.", "It fell to eight degrees below zero there.") == ["number_may_be_a_word"]
    assert one("There were 300 and 400 of them in all.", "It was -3 °C.", "There were 300 and 400 of them in all.") == ["number_not_found"]


def test_the_mark_of_a_footnote_cuts_nothing():
    for text, quoted, expected in (
        ("We saw this in the US¹ and more.", "We saw this in the US", []), ("We found that it fell in May² and more.", "We found that it fell in May", []),
        ("It covers all of 12 metres² of land.", "It covers all of 12 metres", ["quote_cuts_word"]), ("It has about 5 cm³ of it in all.", "It has about 5 cm", ["quote_cuts_word"]),
        ("The value of R² was high in it.", "The value of R", ["quote_cuts_word"]), ("The mass is about 5 GeV² in all.", "The mass is about 5 GeV", ["quote_cuts_word"]), ("Sales rose a lot in Q1¹ and later.", "Sales rose a lot in Q1", ["quote_may_cut_number"]), ("Оно занимает всего 12 метров² земли.", "Оно занимает всего 12 метров", ["quote_cuts_word"]),
    ):  # fmt: skip
        assert one(text, "It was so.", quoted) == expected, quoted
    text = "Revenue grew strongly¹ and by 12 percent in 2023². It covers 12 km² and 10³ units, and 3² of them."
    for quoted, expected in (
        ("Revenue grew strongly", []), ("and by 12 percent in 2023", ["quote_may_cut_number"]), ("It covers 12 km", ["quote_cuts_word"]),
        ("It covers 12 km² and 10", ["quote_cuts_number"]), ("km² and 10³ units, and 3", ["quote_cuts_number"]), ("² and 10³ units", ["quote_cuts_word"]),
    ):  # fmt: skip
        assert one(text, "It was so.", quoted) == expected, quoted


def test_digits_in_a_name_elsewhere_in_the_source_are_unclear():
    text = "All of the users have left. They had GPT-7."
    checked = check([source("s", text)], claim("7 users left.", quote("s", "All of the users have left.")))[0]
    assert [(finding["code"], finding["seen"]["text"]) for finding in checked["findings"]] == [("number_unclear", "7")]
    assert [row["found"] for row in checked["numbers"]] == ["unclear"]


def test_a_number_of_a_cut_or_missing_quote_does_not_count():
    assert one("The mean rose by 12.4 degrees in May.", "It rose by 2.4.", "2.4 degrees in May") == [
        "quote_cuts_number",
        "number_not_found",
    ]
    assert one("Nothing of the kind.", "It rose by 2.4.", "it rose by 2.4 degrees") == [
        "quote_not_found",
        "number_not_found",
    ]


def test_a_number_that_could_follow_from_the_quote_asks_for_the_calculation():
    assert one(SCORES, "North is 2.4 points ahead.", SCORES) == ["number_looks_computed"]
    assert one(SCORES, "North is 3 % ahead.", SCORES) == ["number_looks_computed"]


@pytest.mark.parametrize("number", ["160.4", "2.4", "1.03", "103 %", "3.04 %"])
def test_sums_differences_ratios_and_changes_of_two_numbers_could_follow(number):
    assert one(SCORES, f"It is {number} then.", SCORES) == ["number_looks_computed"]


def test_the_first_sixteen_numbers_of_the_quotes_are_combined():
    numbers = [str(5000 + 2**power) for power in range(17)]
    for count, expected in ((16, "number_looks_computed"), (17, "number_not_found")):
        text = "It was " + "; ".join(numbers[:count]) + " in all."
        wanted = int(numbers[0]) + int(numbers[count - 1])
        assert one(text, f"It was {wanted} in all.", text) == [expected]


@pytest.mark.parametrize(
    "text, number, expected",
    [
        ("It was 60.4 here and 39.5 there.", "100", "number_looks_computed"),
        ("It was 60.4 here and 39.5 there.", "99.9", "number_looks_computed"),
        ("It was 39.5 here and 60.4 there.", "20.9", "number_looks_computed"),
        ("It was 39.5 here and 60.4 there.", "-20.9", "number_looks_computed"),
        ("It was 39.5 here and 60.4 there.", "99.8", "number_not_found"),
        ("It was 5.2 here and 5.4 there.", "0", "number_may_be_a_word"),
        ("It was 5.2 here and 5.4 there.", "12", "number_may_be_a_word"),
        ("It was 5.2 here and 5.4 there.", "13", "number_not_found"),
        ("It was 5.2 here and 5.4 there.", "7.7", "number_not_found"),
    ],
)
def test_a_result_of_two_numbers_is_told_from_a_wrong_one(text, number, expected):
    assert one(text, f"It was {number} in all.", text) == [expected]


def test_a_sum_that_only_rounds_to_whole_zeros_does_not_count():
    text = "It was 60.4 here and 36 there."
    assert one(text, "It was 100 in all.", text) == ["number_not_found"]
    given = [calculation("100", "a + b", a="60.4", b="36")]
    assert "calculation_wrong" in one(text, "It was 100 in all.", text, calculations=given)


@pytest.mark.parametrize(
    "quoted, claimed, expected",
    [
        ("There were two hundred left.", "200 were left.", "number_may_be_a_word"), ("Two thirds of them left.", "67% left.", "number_may_be_a_word"), ("Trois personnes sont restées.", "3 were left.", "number_may_be_a_word"),
        ("It opens at noon every day.", "It opens at 12:00.", "number_may_be_a_word"), ("Revenue | 1,234 | 2,345 |", "It earned $1.2 million.", "number_unclear"), ("Revenue | 412.3 | 2,345 |", "It earned $412,300,000.", "number_unclear"),
        ("It rose in 2020/21 again.", "It rose in 2021.", "number_unclear"), ("It ran in 2019 and in 2020 again.", "It ran in 2019-20.", None), ("It ran from 8:00 to 22:00.", "It ran for 14 hours.", "number_unclear"),
        ("Many were left there.", "3 were left.", "number_not_in_given_part"), ("Many were left there.", "200 were left.", "number_not_in_given_part"), ("Many were left there.", "In March 12 patients were left.", "number_not_in_given_part"),
        ("Many were left there.", "It opens at 12:00.", "number_not_in_given_part"),
    ],
)  # fmt: skip
def test_an_incomplete_source_hides_nothing_that_the_quote_shows(quoted, claimed, expected):
    found = one(quoted, claimed, quoted, complete=False)
    assert [code for code in found if code != "quote_short"] == ([] if expected is None else [expected])


def test_a_number_missing_from_an_incomplete_source_is_never_called_wrong():
    assert one("It takes long, very", "It takes 24 seconds.", "It takes long", complete=False) == [
        "number_not_in_given_part"
    ]


def test_a_finding_shows_the_number_and_where_a_source_has_it():
    checked = check([source("s", "x", "one\n" + TASK)], claim("Search takes 24 seconds.", quote("s", SEARCH)))[0]
    finding = checked["findings"][0]
    assert finding["place"] == {"path": "/claims/0/text", "start": 13, "end": 15, "text": "24"}
    assert finding["seen"] == {"source": "s", "text_index": 1, "start": 61, "end": 63, "line": 2, "text": "24"}
    assert checked["numbers"] == [{"text": "24", "start": 13, "end": 15, "kind": "number", "found": "source"}]


def test_the_first_source_and_text_with_a_number_is_shown():
    sources = [source("a", "none", "x 77 y 77"), source("b", "77")]
    for names, place in ((("a", "b"), ("a", 1, 2)), (("b", "a"), ("b", 0, 0))):
        seen = check(sources, claim("It was 77.", *(quote(name, "another text here") for name in names)))[0][
            "findings"
        ][-1]["seen"]
        assert (seen["source"], seen["text_index"], seen["start"]) == place


# ------------------------------------------------------------------------ calculations


@pytest.mark.parametrize(
    "text, given, expected",
    [
        ("North is 2.4 points ahead.", calculation("2.4", "a - b", a="81.4", b="79"), ["number_from_calculation"]),
        ("North is 3 % ahead.", calculation("3 %", "(a - b) / b * 100", a="81.4", b="79"), ["number_from_calculation"]),
        ("Together 160.4.", calculation("160.4", "-(-a - b)", a="81.4", b="79"), ["number_from_calculation"]),
        (
            "North is 99 points ahead.",
            calculation("99", "a - b", a="81.4", b="79"),
            ["calculation_wrong", "number_not_found"],
        ),
        (
            "North is 2.4 points ahead.",
            calculation("2.4", "a - b", a="81.5", b="79"),
            ["calculation_input_not_found", "number_looks_computed"],
        ),
        # A result that the text lacks matters only where a number of it has no support.
        ("North is ahead.", calculation("2.4", "a - b", a="81.4", b="79"), ["calculation_not_needed"]),
        ("North has 81.4, South 79.", calculation("2.4", "a - b", a="81.4", b="79"), ["calculation_not_needed"]),
        ("North has about 81.", calculation("2.4", "a - b", a="81.4", b="79"), ["calculation_not_needed", "number_rounded"]),
        ("North is three ahead.", calculation("2.4", "a - b", a="81.4", b="79"), ["calculation_not_needed"]),
        ("North is 81.4 ahead.", calculation("2.4", "a - b", a="81.4", b="79"), ["calculation_not_needed"]),
        ("North has 81.4 %.", calculation("2.4", "a - b", a="81.4", b="79"), ["calculation_unused", "number_unclear"]),
        ("North is 98 ahead.", calculation("2.4", "a - b", a="81.4", b="79"), ["calculation_unused", "number_not_found"]),
        (
            "Together about 100.",
            calculation("100", "a + 1000 / a", a="81.4"),
            ["calculation_wrong", "number_not_found"],
        ),
    ],
)
def test_a_calculation_is_done_again(text, given, expected):
    assert one(SCORES, text, SCORES, calculations=[given]) == expected


@pytest.mark.parametrize(
    "expression, inputs",
    [
        ("90", {}),
        ("100 - 10", {}),
        ("a * 0 + 90", {"a": "79"}),
        ("max(a, 90)", {"a": "79"}),
        ("90 if a > 0 else 0", {"a": "79"}),
        ("a - a + 100", {"a": "79"}),
        ("a + 60", {"a": "79"}),
        ("a - 2", {"a": "79"}),
        ("60 / a", {"a": "79"}),
        ("a * 5", {"a": "79"}),
        ("a / 5", {"a": "79"}),
        ("a + 3", {"a": "79"}),
        ("10 - a", {"a": "79"}),
        ("a / 1", {"a": "79"}),
        ("a * (2 * 60)", {"a": "79"}),
        ("(a + b) * 2 / 5", {"a": "79", "b": "81.4"}),
        ("(a + b) / 2 + 2", {"a": "79", "b": "81.4"}),
        ("a / a * 100", {"a": "79"}),
        ("a + 1000 / 100", {"a": "79"}),
        ("a ** 2", {"a": "79"}),
        ("a % 100", {"a": "79"}),
        ("a", {"a": "79", "b": "81.4"}),
        ("a + b", {"a": "79"}),
        ("a +", {"a": "79"}),
        ("a / (a - 1000 / a)" + " + a" * 20, {"a": "79"}),
        ("a", {"a": "about"}),
        ("a", {"a": "14:30"}),
        ("a", {"a b": "79"}),
    ],
)
def test_a_calculation_cannot_be_made_to_fit(expression, inputs):
    given = calculation("90 %", expression)
    given["inputs"] = {name: {"evidence_index": 0, "number": number} for name, number in inputs.items()}
    assert one(SCORES, "Cut by 90 %.", SCORES, calculations=[given]) == ["calculation_not_allowed", "number_not_found"]


RACE = "Lind won in 1:58.42, ahead of Roth (1:58.97)."


@pytest.mark.parametrize(
    "text, quoted, expected",
    [
        ("Lind won by 0.55 seconds.", RACE, True), ("Lind won by 0.6 s.", RACE, True), ("Lind won by 0.65 seconds.", RACE, False), ("Lind was 0.55 faster.", RACE, True), ("Lind had 0.55 points.", RACE, False), ("Lind won by 0.55.", RACE, False), ("Lind won by 0.55 minutes.", RACE, False),
        ("It is open for 14 hours a day.", "It is open from 8:00 to 22:00.", True), ("It is open for 15 hours a day.", "It is open from 8:00 to 22:00.", False), ("It has 14 rooms.", "It is open from 8:00 to 22:00.", False), ("It is open for 840 minutes.", "It is open from 8:00 to 22:00.", True),
        ("It is open for 13 hours a day.", "It is open from 21:00 to 10:00.", True), ("Es dauert 45 Minuten.", "Von 8.15 bis 9.00 Uhr ist Pause.", True), ("Es dauert 55 Minuten.", "Von 8.15 bis 9.00 Uhr ist Pause.", False),
        ("The trip is 23 minutes faster.", "The trip takes 1 h 52 min instead of 2 h 15 min.", True), ("The trip is 23 minutes faster.", "The trip takes 1:52 instead of 2:15.", True), ("The trip is 32 minutes faster.", "The trip takes 1 h 52 min instead of 2 h 15 min.", False), ("The trip is 0:23 faster.", "The trip takes 1:52 instead of 2:15.", True),
        ("It took 23 hours.", "It took 1 h, then 2 h.", False), ("It took 22 hours.", "It took 1 h 30 min, then 3 h 30 min.", False), ("C'est ouvert 13 heures.", "C'est ouvert de 20 h à 9 h.", True), ("C'est ouvert 13 heures.", "C'est ouvert de 20 h 30 à 9 h 30.", True), ("It took 13 hours.", "It took 20 h, then 9 h.", False),
        ("Er war 23 schneller.", "Er brauchte 1:52 statt 2:15.", True), ("Er war 23 stark.", "Er brauchte 1:52 statt 2:15.", False), ("It took 23 kg.", "The trip takes 1:52 instead of 2:15.", False),
    ],
)  # fmt: skip
def test_how_far_two_times_are_apart_is_a_doubt(text, quoted, expected):
    assert one(quoted, text, quoted) == ["number_unclear" if expected else "number_not_found"]


def test_a_list_is_a_doubt_only_if_all_its_parts_are_in_the_evidence():
    text = "Group 4 failed. Group 5 did not. Group 6 was closed on 3 May."
    for quoted, expected in ((["Group 4 failed.", "Group 5 did not."], ["number_unclear"]), (["Group 4 failed."], ["number_unclear"]), (["Group 6 was closed on 3 May."], ["number_unclear"])):
        assert codes(check([source("s", text)], claim("Groups 4,5 and 6 were seen.", *(quote("s", part) for part in quoted)))[0])[:1] == expected, quoted
    assert one("Groups 4 and 6 failed.", "Groups 4,5 and 6 failed.", "Groups 4 and 6 failed.") == ["number_not_found"]
    assert one("Trials 12 and 15 passed.", "Trials [12,15] passed.", "Trials 12 and 15 passed.") == ["number_unclear"]


def test_two_times_may_stand_in_two_quotes():
    both = "It opens at 8:00. It closes at 22:00."
    quotes = [quote("s", part) for part in ("It opens at 8:00.", "It closes at 22:00.")]
    for hours, expected in ((14, ["number_unclear"]), (15, ["number_not_found"])):
        assert codes(check([source("s", both)], claim(f"It is open for {hours} hours.", *quotes))[0]) == expected
    apart = [quote("s", "It takes 5 h"), quote("s", "30 people came in.")]
    text = "It takes 5 h\nand more. 30 people came in."
    assert codes(check([source("s", text)], claim("It takes 330 minutes.", *apart))[0])[-1] == "number_not_found"


def test_what_the_evidence_may_have_in_another_form_is_a_doubt():
    for text, quoted, expected in (
        ("In March 12 patients were enrolled.", "Twelve patients were enrolled in March.", ["number_unclear"]), ("In March 12 patients were enrolled.", "Im März kamen zwölf Personen.", ["number_unclear"]), ("In March 14 patients were enrolled.", "In March 40 patients were enrolled.", ["number_not_found"]),
        ("In March 12 patients were enrolled.", "In March 40 patients were enrolled.", ["number_not_found"]), ("In March 14 patients were enrolled.", "It had 14 patients in March.", ["number_unclear"]), ("It ends on March 12.", "It ends on March 15 for all.", ["number_not_found"]),
        ("⅓ of users left.", "⅔ of users left.", ["number_unclear"]), ("⅓ of users left.", "1/3 of all users left.", []), ("⅓ of users left.", "Here 33% of users left.", ["number_unclear"]), ("⅓ of users left.", "Here a third of users left.", ["number_may_be_a_word"]),
        ("In all 116 came.", "It was 58 here and 58 there.", ["number_looks_computed"]), ("In all 116 came.", "It was 58 here and more there.", ["number_not_found"]), ("In all 116 came.", "It was 58 here and 58% there.", ["number_looks_computed"]),
        ("Sales fell by 2.4%.", "Sales changed by -2.41% in 2024.", ["number_unclear"]), ("It cost EUR5 million.", "It cost EUR7 million in all.", ["number_not_found"]), ("The $5-million plan starts.", "The $5-billion plan starts.", ["number_not_found"]), ("In mid-2021 it closed.", "In mid-2020 it closed.", ["number_not_found"]),
    ):  # fmt: skip
        assert one(quoted, text, quoted) == expected, (text, quoted)


def test_the_sum_of_two_equal_numbers_may_come_from_two_quotes():
    quotes = [quote("s", part) for part in ("It was 58 here.", "It was 58 there.")]
    assert codes(check([source("s", "It was 58 here. It was 58 there.")], claim("In all 116.", *quotes))[0]) == ["number_looks_computed"]


def test_german_words_for_numbers_are_named_as_not_checked():
    for text, expected in (("Es waren zweihundert Personen.", True), ("Es waren dreiundzwanzig Personen.", True), ("Es war im letzten Jahrhundert.", False), ("Es waren 300 Millionen.", False)):
        checked = check([source("s", "Es kamen 300 Millionen.")], claim(text, quote("s", "Es kamen 300 Millionen.")))[0]
        assert ("numbers_in_words" in checked["not_checked"]) is expected, text


def test_a_spanish_no_behind_a_quote_denies_it():
    for behind, expected in ((" no está demostrado.", True), (" no es cierto.", True), (" no se ha probado.", True), (", no solo aquí.", False), (" in no more than ten cases.", False)):
        text = f"Que la vacuna causa autismo{behind}"
        assert ("quote_stops_before_negation" in one(text, "La vacuna causa autismo.", "Que la vacuna causa autismo")) is expected, text


def test_the_text_about_calculations_names_every_reason():
    meaning = C.FINDINGS["calculation_not_allowed"]["meaning"]
    assert all(words in meaning for words in ("zero", str(C.LIMITS["operations_per_calculation"]), "a - a", *map(str, C._ONLY_FACTORS), *map(str, C._FACTORS)))
    for expression in ("a / (a - a)", "a - a", "a / 0", "a" + " + a" * 17):
        given = calculation("1", expression, a="81.4")
        assert "calculation_not_allowed" in one(SCORES, "North has 81.4.", SCORES, calculations=[given]), expression


@pytest.mark.parametrize(
    "result, expression, inputs",
    [
        ("1.5", "a / 60", ["90"]), ("5400", "60 * a", ["90"]), ("2160", "a * 24", ["90"]), ("12.9", "a / 7", ["90"]), ("7.5", "a / 12", ["90"]), ("32850", "a * 365", ["90"]), ("45", "a / 2", ["90"]), ("270", "a * 3", ["90"]), ("22.5", "a / 4", ["90"]), ("900", "10 * a", ["90"]), ("4680", "a * 52", ["90"]),
        ("81", "(a + b + c) / 3", ["80", "81.5", "81.5"]), ("80.8", "(a + b) / 2", ["80", "81.5"]),
    ],
)  # fmt: skip
def test_a_calculation_may_change_units_and_take_an_average(result, expression, inputs):
    text = "The runs scored 80, 81.5 and 81.5 in 90 minutes."
    given = calculation(result, expression, **dict(zip("abc", inputs, strict=False)))
    assert one(text, f"It was {result}.", text, calculations=[given]) == ["number_from_calculation"]


@pytest.mark.parametrize(
    "expression",
    ["1if a else b", "a is b", "a if a else b", "100(a)", "100 (a)", "a b", "(a - b", "a - b)", "a - b +", "* a", "+a - b", "a // b", "a ** b", "a.b", "a - b # c", "a - 0x10", "a - 1e2", "()", "a,", "a\\\n- b", "é - a"],
)  # fmt: skip
def test_what_is_no_arithmetic_is_never_parsed(expression):
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert one(SCORES, "x", SCORES, calculations=[calculation("2.4", expression, a="81.4", b="79")]) == [
            "calculation_not_allowed"
        ]


@pytest.mark.parametrize(
    "text, claimed, given",
    [
        ("It rose to 3.6%, up from 3.5%.", "Up by 0.1 percentage points.", calculation("0.1", "a - b", a="3.6", b="3.5")),
        ("It rose to 3.6%, up from 3.5%.", "Up by 0.1 percentage points.", calculation("0.1 percentage points", "a - b", a="3.6%", b="3.5")),
        ("Sales were 150 million, then 200 million.", "Up 50 million.", calculation("50", "b - a", a="150", b="200 million")),
        ("Lima is at 150 msnm and Puno at 3827 msnm.", "Puno lies 3,677 m higher.", calculation("3,677", "a - b", a="3827", b="150")),
        ("Von 22.414 Personen sind 11.736 Frauen und 10.618 Männer, also 47,4 %.", "Es fehlen 60 Personen.", calculation("60", "a - (b + c)", a="22.414", b="11.736", c="10.618")),
        ("Es waren 1.250 von 2.500 Orten.", "That is 50%.", calculation("50%", "a / b * 100", a="1.250", b="2.500")),
        ("Es waren 1.250 und 1.300 Orte, also 9,5 %.", "Together 2,550 places.", calculation("2,550", "a + b", a="1.250", b="1.300")),
        ("Es waren 1.250 und 1.300 Orte, also 9,5 %.", "Zusammen 2.550 Orte.", calculation("2.550", "a + b", a="1.250", b="1.300")),
        ("Es waren 1.250 und 1.300 Orte.", "Zusammen 2.550 Orte.", calculation("2.550", "a + b", a="1.250", b="1.300")),
        ("Es waren 1.250 und 1.300 Orte, also 9,5 %.", "Together 2.55 thousand places.", calculation("2.55 thousand", "a + b", a="1.250", b="1.300")),
        ("It was $150M, then $200M.", "Up by $50M.", calculation("50", "b - a", a="150", b="200")),
        ("It was $12M in 4 quarters.", "That is $3M each.", calculation("3M", "a / b", a="12M", b="4")),
        ("It was 12M of 15M.", "That is 80%.", calculation("80%", "a / b * 100", a="12", b="15")),
        ("It rose from 12 m to 15 metres.", "By 3 m.", calculation("3", "b - a", a="12", b="15")),
        ("Er wog 50 t und 70 Tonnen.", "Together 120 t.", calculation("120", "a + b", a="50", b="70")),
        ("There were 4.8 of 100.", "It is 5.0% or 5%.", calculation("5", "a / b * 100", a="4.8", b="100")),
        ("There were 4.8 of 100.", "It is 5% or 5.0%.", calculation("5", "a / b * 100", a="4.8", b="100")),
        ("There were 12 cases in 48 towns.", "That is 25%.", calculation("25", "100 * (a / b)", a="12", b="48")),
        ("There were 12 cases in 48 towns.", "That is 25%.", calculation("25", "100 / b * a", a="12", b="48")),
        ("It was $100M, then $200M.", "It is 2 times as much.", calculation("2", "b / a", a="100", b="200")),
        ("There were 12 cases in 48 towns, then 6.", "Down by 12.5 percentage points.", calculation("12.5", "a / b * 100 - c / b * 100", a="12", b="48", c="6")),
        ("There were 12 cases in 48 towns.", "That is 25%.", calculation("25", "a / b * 100", a="12", b="48")),
        ("It was 20.0% in June and 35.4% in July.", "Together 55.4%.", calculation("55.4", "a + b", a="20.0", b="35.4")),
        ("It was 60% of them.", "The other 40% were not.", calculation("40", "100 - a", a="60")),
    ],
    ids=["points", "one with its sign", "millions", "metres", "thousands", "share of thousands", "another decimal sign", "the same decimal sign",
         "both as they are written", "scale", "letters", "a letter that is given", "letters of the inputs", "metres of one input", "tonnes", "places", "places the other way", "hundred first", "a hundred divided", "a ratio of letters", "points of shares", "share", "sum", "rest"],
)  # fmt: skip
def test_a_calculation_takes_a_number_as_the_text_means_it(text, claimed, given):
    assert set(one(text, claimed, text, calculations=[given])) <= {"number_from_calculation"}


@pytest.mark.parametrize(
    "text, claimed, given, code",
    [
        ("It rose to 3.6%, up from 3.5%.", "Up by 0.2 percentage points.", calculation("0.2", "a - b", a="3.6", b="3.5"), "calculation_wrong"),
        ("It rose to 3.6%, up from 3.5%.", "Up by 0.1 percentage points.", calculation("0.1", "a - b", a="3.7", b="3.6"), "calculation_input_not_found"),
        ("It was $150M and then $200B.", "Up by $50M.", calculation("50", "b - a", a="150", b="200"), "calculation_wrong"),
        ("It was 12M of 15B.", "That is 80%.", calculation("80%", "a / b * 100", a="12", b="15"), "calculation_wrong"),
        ("It was 150 k and then 200 k.", "Up by 50 m.", calculation("50", "b - a", a="150", b="200"), "calculation_unused"),
        ("The dose was 1.250 mg, then 1.500 mg, placebo 0.5 mg.", "Together 2750 mg.", calculation("2750", "a + b", a="1.250", b="1.500"), "calculation_wrong"),
        ("There were 1.500 kg and 2 bags, 0.5 left.", "That is 750 kg each.", calculation("750", "a / b", a="1.500", b="2"), "calculation_wrong"),
        ("Es waren 1.250 und 1.300 Orte.", "Together 2,550 places, 0.5 of all.", calculation("2,551", "a + b", a="1.250", b="1.300"), "calculation_wrong"),
        ("There were 1250 and 1300.", "Together 2.550 of them, 0.5 more.", calculation("2.550", "a + b", a="1250", b="1300"), "calculation_wrong"),
        ("5% of 5 million.", "It is 10.", calculation("10", "a + a", a="5"), "calculation_input_not_found"),
        ("Von 22.414 Personen sind 11.736 Frauen und 10.618 Männer.", "Es fehlen 61 Personen.", calculation("61", "a - (b + c)", a="22.414", b="11.736", c="10.618"), "calculation_wrong"),
        ("It rose to 3.6%, up from 3.5%.", "By 0.1% or 0.1 points or 0.1 pp.", calculation("0.1", "a - b", a="3.6", b="3.5"), None),
        ("It rose to 3.6%, up from 3.5%.", "By 0.1% or 0.1 pp.", calculation("0.1", "a - b", a="3.6", b="3.5"), "calculation_unused"),
        ("It was $1.2B, then $300M.", "Together $301.2B.", calculation("301.2B", "a + b", a="1.2B", b="300M"), "calculation_wrong"),
        ("It was $1.2B, then $300M.", "Together $301.2.", calculation("301.2", "a + b", a="1.2B", b="300M"), "calculation_wrong"),
        ("It was $100M, then $300M.", "Together $400B.", calculation("400B", "a + b", a="100M", b="300M"), "calculation_wrong"),
        ("It was $1.2B, then $300M.", "That is 0.4% of it.", calculation("0.4", "a / b * 100", a="1.2B", b="300M"), "calculation_wrong"),
        ("It was $1.2B for 4 of them.", "That is $0.3M each.", calculation("0.3M", "a / b", a="1.2B", b="4"), "calculation_wrong"),
        ("There were 5 m of 3 t.", "Together 8 of them.", calculation("8", "a + b", a="5 m", b="3 t"), "calculation_wrong"),
        ("It was $1.2B, then $300M.", "That is 5 times as much.", calculation("5", "a / b", a="1.2B", b="300M"), "calculation_wrong"),
        ("It was 1e+250T, then 1T.", "Together 3T.", calculation("3T", "a + b", a="1e+250T", b="1T"), "calculation_wrong"),
    ],
    ids=["wrong", "not there",  "two letters", "letters of the inputs", "another unit", "a settled decimal sign", "a settled decimal sign in a share", "a wrong sum of thousands", "a settled decimal sign in the claim", "two meanings", "wrong thousands", "the plain one", "two meanings of the result",
         "two scales added", "two scales added, no letter", "a scale in the claim that is not that of the numbers", "a share of two scales", "a part with another scale", "two units added", "two scales divided", "too large by scale"],
)  # fmt: skip
def test_a_calculation_is_not_made_right_by_another_reading(text, claimed, given, code):
    found = one(text, claimed, text, calculations=[given])
    assert code in found if code else not any(name.startswith("calculation") for name in found)


@pytest.mark.parametrize(
    "text, quoted, claimed, given, expected",
    [
        # Nothing shows the decimal sign, and only as thousands do the numbers fit.
        ("Von 22.414 sind 11.736 und 10.618.", None, "Es fehlen 60.", calculation("60", "a - (b + c)", a="22.414", b="11.736", c="10.618"), "number_unclear"),
        # The text around the quote shows it: once it is a comma, once a point.
        ("Von 22.414 sind 11.736 und 10.618. Das sind 0,3 %.", "Von 22.414 sind 11.736 und 10.618.", "Es fehlen 60.", calculation("60", "a - (b + c)", a="22.414", b="11.736", c="10.618"), "number_from_calculation"),
        ("The dose was 1.250 mg, then 1.500 mg. Placebo: 0.5 mg.", "The dose was 1.250 mg, then 1.500 mg.", "Together 2750 mg.", calculation("2750", "a + b", a="1.250", b="1.500"), "number_unclear"),
        ("Es waren 1.250 g, dann 1.500 g. Placebo: 0,5 g.", "Es waren 1.250 g, dann 1.500 g.", "Together 2.75 g.", calculation("2.75", "a + b", a="1.250", b="1.500"), "number_unclear"),
        # A comma in the claim fits a comma in the evidence, and nothing else shows it.
        ("There were 1250 and 1300, 0.5 each.", None, "Zusammen 2.550.", calculation("2.550", "a + b", a="1250", b="1300"), "number_unclear"),
        ("Es waren 1250 und 1300, je 0,5.", None, "Zusammen 2.550.", calculation("2.550", "a + b", a="1250", b="1300"), "number_from_calculation"),
        # 50 is no difference of 150M and 200M, and 50M none of 150 and 200, however the calculation writes them.
        ("It was $150M and then $200M.", None, "It rose by $50.", calculation("50", "b - a", a="150", b="200"), ["calculation_wrong", "number_not_found"]),
        ("It was €150k and then €200k.", None, "It rose by €50.", calculation("50", "b - a", a="150k", b="200k"), ["calculation_wrong", "number_not_found"]),
        ("It was $150 and then $200.", None, "It rose by $50M.", calculation("50M", "b - a", a="150", b="200"), "number_unclear"),
        # Behind a currency a letter is a scale.
        ("It was $100M, then $50M.", None, "Together $150 million.", calculation("150 million", "a + b", a="100M", b="50M"), "number_from_calculation"),
        ("It was $100M, then $50M.", None, "Together $150 million.", calculation("150", "a + b", a="100", b="50"), "number_from_calculation"),
        ("It was $100 million, then $50 million.", None, "Together $150M.", calculation("150M", "a + b", a="100 million", b="50 million"), "number_from_calculation"),
        ("It was $100 million, then $50 million.", None, "Together $150M.", calculation("150", "a + b", a="100", b="50"), "number_from_calculation"),
        ("It was $100m, then $50 million.", None, "Together $150 million.", calculation("150 million", "a + b", a="100m", b="50 million"), "number_from_calculation"),
        ("It was $1.2B, then $300M.", None, "Together $1.5B.", calculation("1.5B", "a + b", a="1.2B", b="300M"), "number_from_calculation"),
        ("It was $1.24B, then $300M.", None, "Together $1.5B.", calculation("1.5B", "a + b", a="1.24B", b="300M"), "number_from_calculation"),
        ("It was $1.2B, then $300M.", None, "It was 4 times as much.", calculation("4", "a / b", a="1.2B", b="300M"), "number_from_calculation"),
        ("１.２億円と3000万円だった。", None, "合計は1.5億円だった。", calculation("1.5億", "a + b", a="１.２億", b="3000万"), "number_unclear"),
        ("Three sold at $1.234M each, 0,5 more.", None, "Together $3.702 million.", calculation("3.702 million", "a * b", a="3", b="1.234M"), "number_from_calculation"),
        ("It was $150M for 1000 people.", None, "That is $150,000 each.", calculation("150,000", "a / b", a="150M", b="1000"), "number_from_calculation"),
        ("It was $150M for 3 of them.", None, "That is 50 each.", calculation("50", "a / b", a="150M", b="3"), ["calculation_wrong", "number_not_found"]),
        ("It was 5 m for 2 t.", None, "That is 2.5 each.", calculation("2.5", "a / b", a="5 m", b="2 t"), "number_unclear"),
        ("It was 150 m for 3 of them.", None, "That is 50 each.", calculation("50", "a / b", a="150 m", b="3"), "number_from_calculation"),
        ("It was $150M for 3 of them.", None, "That is $50M each.", calculation("50", "a / b", a="150", b="3"), "number_from_calculation"),
        ("It was $150 and then $200.", None, "Up by $50M.", calculation("50", "b - a", a="150", b="200"), "number_unclear"),
        ("It was 12M of 1000.", None, "That is 1.2%.", calculation("1.2%", "a / b * 100", a="12", b="1000"), "number_unclear"),
        # Metres and tonnes beside a scale.
        ("Laying costs €2k per metre for 150 m.", None, "That makes €300k.", calculation("300", "a * b", a="2", b="150"), "number_from_calculation"),
        ("The pipe cost €30k for 150 m.", None, "That is €0.2k per metre.", calculation("0.2k", "a / b", a="30k", b="150 m"), "number_from_calculation"),
        ("The pipe cost €30k for 150 m.", None, "That is €200 per metre.", calculation("200", "a / b", a="30k", b="150 m"), "number_from_calculation"),
        ("5 t 共3万元。", None, "每吨0.6万元。", calculation("0.6万", "a / b", a="3万", b="5 t"), "number_from_calculation"),
        ("It cost $30B for 150 m people.", None, "That is $200 each.", calculation("200", "a / b", a="30B", b="150 m"), "number_unclear"),
        # The factor between two scales, written out.
        ("It cost $30B for 150M people.", None, "That is $200 each.", calculation("200", "a * 1000 / b", a="30B", b="150M"), "number_unclear"),
        ("It was $1.2B, then $300M.", None, "Together $1.5B.", calculation("1.5B", "a + b / 1000", a="1.2B", b="300M"), "number_unclear"),
        ("It was $1.2B, then $300M.", None, "Together $1,500M.", calculation("1,500M", "a * 1000 + b", a="1.2B", b="300M"), "number_unclear"),
        ("It was $150M for 3M people.", None, "That is $50 each.", calculation("50", "a / b", a="150M", b="3M"), "number_from_calculation"),
        ("It sold 3 at $50M each.", None, "Together $150M.", calculation("150M", "a * b", a="3", b="50M"), "number_from_calculation"),
        # What is left of two percentages may be one, and their difference is one of points.
        ("It was 60% and 50%.", None, "The other 10% stayed.", calculation("10", "a - b", a="60", b="50"), "number_unclear"),
        ("It was 60% and 50%.", None, "The other 10% stayed.", calculation("10%", "a - b", a="60", b="50"), "number_unclear"),
        ("It was 33.2%, up from 29.8%.", None, "It rose by 3.4 percentage points.", calculation("3.4%", "a - b", a="33.2%", b="29.8%"), "number_from_calculation"),
        ("Es waren 60,5 % und 46,6 %.", None, "Der Abstand beträgt 13,9 Prozentpunkte.", calculation("13,9 %", "a - b", a="60,5 %", b="46,6 %"), "number_from_calculation"),
        ("Было 60,5 % и 46,6 %.", None, "Разница — 13,9 процентных пункта.", calculation("13,9 %", "a - b", a="60,5 %", b="46,6 %"), "number_from_calculation"),
        ("It was 33.2%, up from 29.8%.", None, "It rose by 3.4 points.", calculation("3.4%", "a - b", a="33.2%", b="29.8%"), "number_unclear"),
        ("It was 33.2%, up from 29.8%.", None, "It rose by 3.4%.", calculation("3.4 pp", "a - b", a="33.2%", b="29.8%"), "number_unclear"),
        # A relative change is no difference in points, and the reverse.
        ("It was 3.6%, up from 3.5%.", None, "It rose by 2.9 percentage points.", calculation("2.9", "(a - b) / b * 100", a="3.6%", b="3.5%"), "number_unclear"),
        ("It was 3.6%, up from 3.5%.", None, "It rose by 2.9%.", calculation("2.9%", "(a - b) / b * 100", a="3.6%", b="3.5%"), "number_from_calculation"),
        ("It was 9 of 50, then 12 of 50.", None, "It rose by 6 percentage points.", calculation("6", "(a - b) / n * 100", a="12", b="9", n="50"), "number_from_calculation"),
        # A table leaves the percent signs out, so nothing shows whether the numbers are percentages or counts.
        ("CPI 3.6 3.5", None, "It rose by 0.1 percentage points.", calculation("0.1", "a - b", a="3.6%", b="3.5%"), "number_unclear"),
        ("Rate (%) 2020 6.1 2021 5.3", None, "It fell by 0.8 percentage points.", calculation("0.8 percentage points", "a - b", a="6.1", b="5.3"), "number_unclear"),
        ("Rate (%) 2020 6.1 2021 5.3", None, "It fell by 0.8 percentage points.", calculation("0.8", "a - b", a="6.1", b="5.3"), "number_unclear"),
        ("Rate (%) 2020 6.1 2021 5.3", None, "It fell by 0.8 percentage points.", calculation("0.8%", "a - b", a="6.1", b="5.3"), "number_unclear"),
        ("Anteil in % Gas 12,1 Kohle 23,4", None, "Es sind 35,5 %.", calculation("35,5 %", "a + b", a="12,1", b="23,4"), "number_unclear"),
        ("The index stood at 103.2.", None, "It is 3.2% above.", calculation("3.2%", "a - 100", a="103.2"), "number_unclear"),
        ("There were 61 samples, then 31.", None, "Together 92% samples.", calculation("92", "a + b", a="61", b="31"), "number_unclear"),
        ("There were 61 samples, then 31.", None, "Together 92 percentage points.", calculation("92", "a + b", a="61", b="31"), "number_unclear"),
        ("Of 20 patients, 5 left.", None, "That is 25%.", calculation("25%", "a / (b / 100)", a="5", b="20"), "number_from_calculation"),
        # A result of another kind than the number of the text is a doubt, even if the evidence has that number.
        ("It rose from 29.8% to 33.2%. Exports grew by 3.4%.", None, "The rate rose by 3.4%.", calculation("3.4 pp", "a - b", a="33.2%", b="29.8%"), "number_unclear"),
        ("It rose from 29.8% to 33.2%. Exports grew by 3.4%.", None, "The rate rose by 3.4%.", calculation("3.4%", "a - b", a="33.2%", b="29.8%"), "number_unclear"),
        ("It was 3.6%, up from 3.5%, or 2.9 percentage points in all.", None, "It rose by 2.9 percentage points.", calculation("2.9%", "(a - b) / b * 100", a="3.6%", b="3.5%"), "number_unclear"),
        ("Coal 20, gas 15 (percent). Exports grew by 5%.", None, "Coal led gas by 5%.", calculation("5", "a - b", a="20", b="15"), "number_unclear"),
        ("12 boys and 18 girls sat the test; 30% passed.", None, "30% of them were there.", calculation("30%", "a + b", a="12", b="18"), "number_unclear"),
        ("Es waren 1.250 % und 1.500 %. Exporte wuchsen um 250 %.", None, "Es stieg um 250 %.", calculation("250 pp", "b - a", a="1.250 %", b="1.500 %"), "number_unclear"),
        ("It is -3.5% now, not 1%.", None, "It is 4.5.", calculation("4.5", "a + b", a="3.5", b="1"), "number_unclear"),
        ("Of 200 people 50 left. 25 dogs stayed.", None, "25 people left.", calculation("25%", "a / b * 100", a="50", b="200"), "number_unclear"),
        ("Es waren 60,5 % und 46,6 %.", None, "Der Abstand beträgt 13,9 Punkte.", calculation("13,9 %", "a - b", a="60,5 %", b="46,6 %"), "number_unclear"),
        ("Было 60,5 % и 46,6 %.", None, "Разница — 13,9 п.п. в год.", calculation("13,9 п. п.", "a - b", a="60,5 %", b="46,6 %"), "number_from_calculation"),
        ("It was 60% and 50%.", None, "The other 10% stayed.", calculation("10", "(a - b) * 1000 / 1000", a="60", b="50"), "number_unclear"),
        ("It was 60%.", None, "The other 40% stayed.", calculation("40", "100 - a", a="60"), "number_from_calculation"),
    ],
    ids=["open", "comma around", "point around", "comma around, read with a point", "comma in the claim only", "comma in both", "no letter in the claim", "no letter in the claim, given", "a letter only in the claim",
         "a word in the claim", "a word in the claim, left out", "a letter in the claim", "a letter in the claim, left out", "a small letter and a word", "two letters", "two letters, rounded", "two letters in a ratio", "two signs", "a letter and thousands", "a letter for each of many", "a letter of one input left out", "two units in a ratio", "a unit left out", "a letter for each of three", "a letter only in the claim, left out", "a letter of one input",
         "a price per metre times metres", "a price per metre", "a price per metre without its scale", "a price per tonne", "a small letter as a scale", "a factor between two scales", "a factor in a sum", "a factor before a sum",
         "a ratio of letters", "a letter in a product",
         "left or difference", "with its sign", "a difference of percentages", "a difference in German", "a difference in Russian", "points without a word", "a percentage for points", "a relative change as points", "a relative change",
         "points of counts", "percentages of a table", "a table without signs", "a table without signs, plain result", "a table without signs, percent for points", "a German table", "an index", "a sum of counts", "a sum of counts as points",
         "a share by a hundredth", "points where the text has a percentage", "a difference where the text has a percentage", "a relative change where the text has points", "a table and the same percentage elsewhere", "counts and the same percentage elsewhere", "a doubt by an open reading", "a sign left out", "a percentage where the text has a count", "points without their whole word", "a Russian abbreviation", "a thousand is no hundred", "rest of a hundred"],
)  # fmt: skip
def test_a_calculation_that_fits_only_by_an_open_reading_is_unclear(text, quoted, claimed, given, expected):
    expected = [expected] if isinstance(expected, str) else expected
    assert one(text, claimed, quoted or text, calculations=[given]) == expected


@pytest.mark.parametrize(
    "text, claimed, expected",
    [
        ("１２．５％が賛成した。", "調査では１２．５％が賛成した。", []), ("平均気温\n２５．３\n２６．１", "平均気温は２５．３度だった。", []), ("１．１０人が参加した。", "10人が参加した。", ["number_unclear"]),
        ("Vom 5. bis 8. Mai 2020 fielen 30 mm.", "Am 5. Mai 2020 fielen 30 mm.", ["number_unclear"]), ("Im Januar des Jahres 2020: 30.", "Im Januar 2020: 30.", ["number_unclear"]),
        ("It began in May 2020. In June, 30 joined.", "In June 2020, 30 joined.", ["number_unclear"]), ("It began in May 2020. In June 2021, 30 joined.", "In June 2020, 30 joined.", ["number_not_found"]),
        ("Stand 8. April 2024: 30.", "Am 8. April 2024 waren es 30.", []), ("It fell to 8. April 2024 was better.", "It was better on 8 April 2024.", ["number_unclear"]),
    ],
)  # fmt: skip
def test_a_date_or_a_decimal_that_the_evidence_leaves_open_is_unclear(text, claimed, expected):
    assert one(text, claimed, text) == expected


def test_the_start_of_a_quote_is_not_that_of_a_list():
    text = "7. Mai war kalt.\nAm 8. Mai 2024 stieg der Wert auf 30."
    assert one(text, "Am 8. Mai 2024 waren es 30.", "8. Mai 2024 stieg der Wert auf 30.") == []


def test_a_number_from_one_calculation_needs_no_other():
    used, unneeded = calculation("2.4", "a - b", a="81.4", b="79"), calculation("160.4", "a + b", a="81.4", b="79")
    assert one(SCORES, "North is 2.4 ahead.", SCORES, calculations=[unneeded, used]) == ["calculation_not_needed", "number_from_calculation"]


def test_a_certain_calculation_outweighs_a_doubtful_one():
    text = "It rose from 25% to 30%."
    doubtful, right = calculation("20 pp", "(a - b) / b * 100", a="30%", b="25%"), calculation("20%", "(a - b) / b * 100", a="30%", b="25%")
    assert one(text, "It rose by 20%.", text, calculations=[doubtful]) == ["number_unclear"]
    for given in ([doubtful, right], [right, doubtful]):
        assert one(text, "It rose by 20%.", text, calculations=given) == ["number_from_calculation"]
    # A doubt counts for more than an open reading.
    text = "Es waren 1.250 % und 1.500 %. Exporte wuchsen um 250 %."
    open_one, doubtful = calculation("250 %", "b - a + 0 * a", a="1.250 %", b="1.500 %"), calculation("250 pp", "b - a", a="1.250 %", b="1.500 %")
    open_one["expression"] = "(b - a) / 100 * 100"
    assert one(text, "Es stieg um 250 %.", text, calculations=[open_one]) == []
    assert one(text, "Es stieg um 250 %.", text, calculations=[open_one, doubtful]) == ["number_unclear"]


def test_a_loss_may_be_given_without_its_sign():
    text = "The result went from -$3 million to -$5 million, and the share from -2.5% to -4%."
    given = calculation("$2 million", "b - a", a="$3 million", b="$5 million")
    assert one(text, "The loss grew by $2 million.", text, calculations=[given]) == ["number_unclear"]
    wide = calculation("2", "b + a", a="－3", b="5")
    assert one("It was 3 and 5.", "It was 2 less.", "It was 3 and 5.", calculations=[wide]) == ["number_unclear"]
    given = calculation("$2 million", "a - b", a="-$3 million", b="-$5 million")
    assert one(text, "The loss grew by $2 million.", text, calculations=[given]) == ["number_from_calculation"]
    given = calculation("1.5 percentage points", "b - a", a="2.5", b="4%")
    assert one(text, "The fall was 1.5 percentage points larger.", text, calculations=[given]) == ["number_unclear"]
    given = calculation("$3 million", "b - a", a="$3 million", b="$5 million")
    assert one(text, "The loss grew by $3 million.", text, calculations=[given])[0] == "calculation_wrong"
    # The other sign is a doubt, even if the evidence has the number of the text for something else.
    text = "The result went from -$3 million to $5 million. Costs fell by $2 million."
    given = calculation("$2 million", "b - a", a="$3 million", b="$5 million")
    assert one(text, "The result improved by $2 million.", text, calculations=[given]) == ["number_unclear"]
    text = "The result went from -$3 million to -$5 million, and the share from -2.5% to -4%."
    given = calculation("$2 million", "b - a", a="$4 million", b="$6 million")
    assert one(text, "The loss grew by $2 million.", text, calculations=[given])[0] == "calculation_input_not_found"


YEARS = "Output was 120 tonnes in 2024 and 90 tonnes in 2025. North scored 81.4 and South 79."


@pytest.mark.parametrize(
    "text, result, expression, expected",
    [
        ("Output fell by 25%.", "25%", "(new - old) / old * 100", ["number_unclear"]),
        ("Output fell by 25%.", "-25%", "(new - old) / old * 100", ["number_unclear"]),
        ("Output fell by 25%.", "25%", "(old - new) / old * 100", ["number_from_calculation"]),
        ("Output changed by -25%.", "-25%", "(new - old) / old * 100", ["number_from_calculation"]),
        ("Output changed by -25%.", "25%", "(old - new) / old * 100", ["number_unclear"]),
        ("Output fell by 35%.", "35%", "(new - old) / old * 100", ["calculation_wrong", "number_not_found"]),
        ("Output fell by 35%.", "-35%", "(new - old) / old * 100", ["calculation_wrong", "number_not_found"]),
        ("Output fell by 61%.", "25%", "(new - old) / old * 100", ["calculation_wrong", "number_not_found"]),
        ("Output fell a lot.", "-25%", "(new - old) / old * 100", ["calculation_not_needed"]),
        ("Output fell a lot.", "25%", "(new - old) / old * 100", ["calculation_wrong"]),
    ],
)
def test_a_result_with_the_other_sign_is_a_doubt_and_no_mistake(text, result, expression, expected):
    assert one(YEARS, text, YEARS, calculations=[calculation(result, expression, new="90", old="120")]) == expected


def test_a_calculation_with_the_other_sign_is_wrong_beside_a_right_one():
    text = "Arm A: 100; arm B: 75."
    pair = [calculation("25", expression, a="100", b="75") for expression in ("a - b", "b - a")]
    for given, wrong in ((pair, 1), (pair[::-1], 0)):
        found = check([source("s", text)], claim("It changed by 25.", quote("s", text), calculations=given))[0]
        assert codes(found) == ["calculation_wrong", "number_from_calculation"]
        assert found["findings"][0]["place"]["path"] == f"/claims/0/calculations/{wrong}"
    assert one(text, "It changed by 25.", text, calculations=[pair[0]] * 2) == ["number_from_calculation"]
    assert one(text, "It changed by 25.", text, calculations=[pair[1]] * 2) == ["number_unclear"]
    # One that is right as stated, but not as the claim has it, is not.
    as_stated = calculation("-25", "b - a", a="100", b="75")
    assert one(text, "It fell by 25.", text, calculations=[as_stated]) == ["number_unclear"]
    assert one(text, "It fell by 25.", text, calculations=[as_stated, pair[0]]) == ["calculation_not_needed", "number_from_calculation"]
    table = "Revenue ($m): North 4.91, South 2.31"
    pair = [calculation("$7.2 million", expression, a="4.91", b="2.31") for expression in ("(a + b) * 1000 * 1000", "a + b")]
    assert one(table, "It is $7.2 million.", table, calculations=pair) == ["calculation_wrong", "number_from_calculation"]


def test_a_number_that_the_quote_has_is_doubted_if_its_calculation_gives_the_other_sign():
    text = "It scored 25 here, 100 there and 75 elsewhere."
    given = calculation("25", "b - a", a="100", b="75")
    assert one(text, "It is 25 better.", text, calculations=[given]) == ["number_unclear"]


@pytest.mark.parametrize(
    "text, claimed, expression, expected",
    [
        ("Revenue ($m): North 4.91, South 2.31", "$7.2 million", "a + b", ["number_unclear"]), ("Revenue ($m): North 4.91, South 2.31", "$7,220,000", "a + b", ["number_unclear"]),
        ("Revenue ($m): North 4.91, South 2.31", "$7.2 million", "(a + b) * 1000 * 1000", ["number_from_calculation"]), ("Revenue ($m): North 4.91, South 2.31", "$7.3 million", "a + b", ["calculation_wrong", "number_not_found"]),
        ("Revenue: North 4.91, South 2.31", "$2.6 billion", "a - b", ["number_unclear"]), ("Revenue ($m): North 4.91, South 2.31", "$2.6 billion", "a - b", ["calculation_wrong", "number_not_found"]), ("Revenue ($m): North 4.91, South 2.31", "$2.6 million less", "b - a", ["number_unclear"]),
        # They count something, or have a scale of their own.
        ("It sold 4.91 tonnes and 2.31 tonnes.", "7.2 million", "a + b", ["calculation_wrong", "number_not_found"]), ("It sold 4.91 million and 2.31 million.", "7.2 billion", "a + b", ["calculation_wrong", "number_looks_computed"]),
    ],
)  # fmt: skip
def test_a_calculation_may_take_the_numbers_of_a_table_without_its_scale(text, claimed, expression, expected):
    numbers = {"a": "4.91", "b": "2.31"} if "million" not in text else {"a": "4.91 million", "b": "2.31 million"}
    stated = claimed.removesuffix(" less")
    found = one(text, f"It is {claimed}.", text, calculations=[calculation(stated, expression, **numbers)])
    assert found[0] == expected[0] and len(found) == len(expected), found


@pytest.mark.parametrize(
    "text, claimed, result, expression, inputs, expected",
    [
        # The number stands in the quote as well, or a more exact one does.
        ("There are 3 million users. Arm A: 1; arm B: 2.", "There are 3 million users.", "3 million", "a + b", ("1", "2"), ["number_unclear"]), ("There are 3.04 million users. Arm A: 1; arm B: 2.", "There are 3 million users.", "3 million", "a + b", ("1", "2"), ["number_unclear"]),
        # The inputs are full numbers, the result has no scale, or the quote names another one.
        ("It was $4.6 billion. North: $1,200,000. South: $3,400,000.", "It was $4.6 billion.", "$4.6 billion", "a + b", ("1,200,000", "3,400,000"), ["calculation_wrong"]), ("In 2000 it was so. Counts: 1, 3.", "In 2000 it was so.", "2000", "(a + b) / 2", ("1", "3"), ["calculation_wrong"]),
        ("Index: 100; 125.", "Growth was 25 million.", "25 million", "(b - a) / a * 100", ("100", "125"), ["calculation_wrong", "number_not_found"]), ("Index: 10; 5.", "It was 2 million.", "2 million", "a / b", ("10", "5"), ["calculation_wrong", "number_not_found"]),
        ("North: CHF 1'200'000. South: CHF 3'400'000.", "It was CHF 4.6 billion.", "CHF 4.6 billion", "a + b", ("1'200'000", "3'400'000"), ["calculation_wrong", "number_not_found"]),
        ("Revenue ($m): North 5,000; South 2,310.", "It was $7.31 billion.", "$7.31 billion", "a + b", ("5,000", "2,310"), ["number_unclear"]), ("Revenue ($m): North 12.5; South 7.5.", "It was $20,000,000.", "$20,000,000", "a + b", ("12.5", "7.5"), ["number_unclear"]),
        ("Umsatz in T€: Nord 4.911; Süd 2.309.", "Es waren 7,22 Millionen Euro.", "7,22 Millionen Euro", "a + b", ("4.911", "2.309"), ["number_unclear"]),
        ("Revenue in $m: 100; 125.", "It rose by $25 thousand.", "$25 thousand", "b - a", ("100", "125"), ["calculation_wrong", "number_not_found"]), ("Revenue in $m: 100; 125.", "It rose by $25 million.", "$25 million", "b - a", ("100", "125"), ["number_unclear"]),
    ],
)  # fmt: skip
def test_only_numbers_that_can_be_from_a_table_have_its_scale(text, claimed, result, expression, inputs, expected):
    given = calculation(result, expression, **dict(zip("ab", inputs, strict=True)))
    assert one(text, claimed, text, calculations=[given]) == expected


def test_a_reading_that_cannot_be_computed_is_passed_over():
    # As decimals the two differ and as thousands too, but 1.000 - 1 is nothing to divide by only as a decimal.
    given = calculation("5", "a / (b - c)", a="4,995", b="1,000", c="1")
    assert one("4,995 of 1,000 and 1.", "It is 5.", "4,995 of 1,000 and 1.", calculations=[given]) == ["number_from_calculation"]
    given["result"] = "7"
    assert "calculation_wrong" in one("4,995 of 1,000 and 1.", "It is 7.", "4,995 of 1,000 and 1.", calculations=[given])
    given = calculation("5", "a / (b - c)", a="4.995", b="1.000", c="1")
    assert "calculation_not_allowed" in one("4.995 of 1.000 and 1.", "It is 5.", "4.995 of 1.000 and 1.", calculations=[given])


def test_a_calculation_with_many_ways_to_write_a_number_takes_no_long_time():
    ways = " ".join(f"{'0' * zeros}5.{'0' * places}%" for zeros in range(11) for places in range(1, 19))
    given = calculation("80", "+".join("abcdefghijklmnop"), **dict.fromkeys("abcdefghijklmnop", "5"))
    claims = [claim("It is 80%.", quote("s", ways), calculations=[given] * 16, name=str(number)) for number in range(32)]
    started = time.process_time()
    assert all(codes(row) == ["number_from_calculation"] for row in check([source("s", ways)], *claims))
    assert time.process_time() - started < 5


def test_a_result_of_many_digits_is_compared_exactly():
    text = "It fell from 3 to 2 of them."
    for result, expected in (("." + "9" * 28, "calculation_wrong"), ("1", "number_from_calculation")):
        found = one(text, f"By {result} it fell.", text, calculations=[calculation(result, "a - b", a="3", b="2")])
        assert expected in found


def test_a_calculation_is_rounded_only_to_the_decimals_of_its_result():
    rounded = calculation("81", "a", a="81.4")
    assert one(SCORES, "About 81 or so.", SCORES, calculations=[rounded]) == ["number_from_calculation"]
    # 160.4 is 200 rounded to hundreds, which a source may be, but no calculation gives.
    hundreds = calculation("200", "a + b", a="81.4", b="79")
    found = one(SCORES, "Together 200.", SCORES, calculations=[hundreds])
    assert found == ["calculation_wrong", "number_not_found"]


@pytest.mark.parametrize("operations, expected", [(16, "number_from_calculation"), (17, "calculation_not_allowed")])
def test_a_calculation_has_a_limit_of_operations(operations, expected):
    value = Decimal("81.4") + 79 * operations
    given = calculation(str(value), "a" + " + b" * operations, a="81.4", b="79")
    assert one(SCORES, f"It is {value}.", SCORES, calculations=[given])[0] == expected


@pytest.mark.parametrize(
    "stated, expected",
    [
        ("31.26 million", "number_from_calculation"),
        ("31.3 million", "number_from_calculation"),
        ("31 million", "number_from_calculation"),
        ("31.2 million", "calculation_wrong"),
        ("32 million", "calculation_wrong"),
        ("31260000", "number_from_calculation"),
        ("31300000", "calculation_wrong"),  # without a scale word a whole number is exact
    ],
)
def test_a_result_with_a_scale_word_may_be_rounded_to_the_decimals_it_shows(stated, expected):
    text = "Sales rose from 100.4 million to 131.66 million euros in the year."
    given = calculation(stated, "to - from", **{"to": "131.66 million", "from": "100.4 million"})
    assert one(text, f"Sales rose by {stated}.", text, calculations=[given])[0] == expected


def test_a_calculation_on_a_quote_that_may_be_in_a_missing_part_is_no_problem():
    quoted = "It went from 120 to 150 then."
    right, wrong = calculation("30", "a - b", a="150", b="120"), calculation("31", "a - b", a="150", b="120")
    missing = calculation("30", "a - b", a="150", b="121")
    for location in (None, {"hint": "page 7"}):
        for given, more in ((right, []), (wrong, ["calculation_wrong"]), (missing, ["calculation_input_not_found"])):
            claims = [claim(f"It is {given['result']} more.", quote("s", quoted, location), calculations=[given])]
            checked = check([source("s", "Another part.", complete=False)], *claims)[0]
            unclear = "quote_not_in_given_part" if location is None else "location_not_in_given_part"
            assert codes(checked) == [unclear, *more, "number_not_in_given_part"], (location, given)
            assert checked["outcome"] == ("problem" if more else "unclear")
    whole = check([source("s", "Another part.")], claim("It is 30 more.", quote("s", quoted), calculations=[right]))[0]
    assert codes(whole) == ["quote_not_found", "calculation_input_not_found", "number_not_found"]


@pytest.mark.parametrize("result", ["about", "", "2.4 and 5", "14:30"])
def test_the_result_of_a_calculation_is_one_number(result):
    given = calculation(result, "a", a="79")
    assert one(SCORES, "x", SCORES, calculations=[given]) == ["calculation_not_allowed"]


def test_the_order_of_the_inputs_does_not_decide_which_fault_is_reported():
    faults = {"a": {"evidence_index": 1, "number": "1"}, "b": {"evidence_index": 0, "number": "about"}}
    for inputs in (faults, dict(reversed(faults.items()))):
        given = {"result": "1", "expression": "a + b", "inputs": inputs}
        assert one(SCORES, "x", SCORES, calculations=[given]) == ["calculation_input_not_found"]


def test_a_division_by_zero_is_a_finding():
    assert (
        one(
            "It was 5 and then 0 again.",
            "x 7",
            "It was 5 and then 0",
            calculations=[calculation("7", "a / b", a="5", b="0")],
        )[0]
        == "calculation_not_allowed"
    )


def test_an_input_counts_only_from_a_quote_that_stands_in_its_source():
    given = {**calculation("2.4", "a - b", a="81.4", b="79")}
    checked = check([source("s", "Nothing.")], claim("2.4 points ahead", quote("s", SCORES), calculations=[given]))[0]
    assert "calculation_input_not_found" in codes(checked)
    given["inputs"]["a"]["evidence_index"] = 7
    checked = check([source("s", SCORES)], claim("2.4 points ahead", quote("s", SCORES), calculations=[given]))[0]
    assert "calculation_input_not_found" in codes(checked)


# ------------------------------------------------------------------------ comparisons


@pytest.mark.parametrize(
    "other, complete, status, expected",
    [
        ("Total: 85.15 for all", True, "present", ["comparison_text_present"]),
        ("TOTAL:  85.15 for all", True, "present", ["comparison_text_present"]),
        ("Total: 185.15 for all", True, "absent", ["comparison_numbers_only"]),
        ("Total: 0 for all, 85.15 in part", True, "absent", ["comparison_numbers_only"]),
        ("Subtotal: 12 for all", True, "absent", []),
        ("Nothing like it", True, "absent", []),
        ("In whole: 12 for all of us, and no Total: at all", True, "absent", []),
        ("Total: 12 in part and for all of us", True, "absent", []),
        ("Nothing like it", False, "unknown", ["comparison_unknown"]),
        ("Total: 185.15 for all", False, "unknown", ["comparison_unknown"]),
        ("Total: 85.15 for all", False, "present", ["comparison_text_present"]),
    ],
)
def test_another_source_lacks_a_quote_only_if_it_is_whole(other, complete, status, expected):
    sources = [source("a", "Total: 85.15 for all of us"), source("b", other, complete=complete)]
    checked = check(sources, claim("They differ.", quote("a", "Total: 85.15 for all", None, ["b"])))[0]
    assert codes(checked) == expected
    assert [row["status"] for row in checked["evidence"][0]["comparisons"]] == [status]
    assert "cause_of_difference" in checked["not_checked"]


def test_the_same_number_in_another_notation_is_unclear():
    sources = [source("a", "Total: 1085.15 for all"), source("b", "x\nTotal: 1,085.15 for all")]
    checked = check(sources, claim("They differ.", quote("a", "Total: 1085.15 for all", None, ["b"])))[0]
    assert codes(checked) == ["comparison_unclear"]
    assert checked["findings"][0]["place"]["path"] == "/claims/0/evidence/0/absent_from/0"
    seen = {"source": "b", "text_index": 0, "start": 2, "end": 25, "line": 2, "text": "Total: 1,085.15 for all"}
    assert checked["findings"][0]["seen"] == seen


def test_a_comparison_shows_where_the_other_source_has_the_text():
    text = "credit notes netted: 8"
    sources = [source("a", text), source("b", "x", "one\n" + text), source("c", text.capitalize())]
    rows = check(sources, claim("Only a.", quote("a", text, None, ["b", "c"])))[0]["evidence"][0]["comparisons"]
    assert rows == [
        {"source": "b", "status": "present", "position": {"text_index": 1, "start": 4, "end": 26, "line": 2}},
        {"source": "c", "status": "present", "position": None},
    ]
    checked = check(sources, claim("Only a.", quote("a", " ", None, ["b"])))[0]
    assert checked["evidence"][0]["comparisons"] == [{"source": "b", "status": "not_checked", "position": None}]
    assert codes(checked) == ["quote_blank"]


@pytest.mark.parametrize(
    "other, expected",
    [
        ("7 of 1,085.15 rows, 12 left", ["comparison_unclear"]),
        ("7 of 1,085.16 rows, 12 left", ["comparison_numbers_only"]),
        ("7 of rows, 12 left", []),
        ("7 of 5 rows, 12 leftovers", []),
        ("7 of 5 rows, 12 left; 7 of 1,085.15 rows, 12 left", ["comparison_unclear"]),
    ],
)
def test_all_numbers_of_a_quote_are_compared_at_the_place_of_its_words(other, expected):
    quoted = "7 of 1085.15 rows, 12 left"
    checked = check([source("a", quoted), source("b", other)], claim("x", quote("a", quoted, None, ["b"])))[0]
    assert codes(checked) == expected


def test_a_quote_without_words_is_not_compared_by_its_numbers():
    sources = [source("a", "12.4; 13.5; 14.6"), source("b", "1; 2; 3")]
    assert codes(check(sources, claim("x", quote("a", "12.4; 13.5; 14.6", None, ["b"])))[0]) == []


@pytest.mark.parametrize(
    "other, expected, seen",
    [
        ("Subtotal: 99 for all; Total: 13 for all", "comparison_numbers_only", "Total: 13 for all"),
        ("Total: 13 for allies; Total: 14 for all", "comparison_numbers_only", "Total: 14 for all"),
        ("Total: 1 085.15 for all", "comparison_numbers_only", "Total: 1 085.15 for all"),
        ("Total: 12.0 for all", "comparison_unclear", "Total: 12.0 for all"),
        ("See. TOTAL:   13\n\nfor  all", "comparison_numbers_only", "TOTAL:   13\n\nfor  all"),
        ("99, 98 and Total: 13 for all, 97", "comparison_numbers_only", "Total: 13 for all"),
        ("Total: 13 for all, Total: 12.0 for all", "comparison_unclear", "Total: 12.0 for all"),
        ("Total: 120 for all, Total: 14 for all", "comparison_numbers_only", "Total: 120 for all"),
    ],
)
def test_a_comparison_shows_whole_words_and_whole_numbers(other, expected, seen):
    sources = [source("a", "Total: 12 for all"), source("b", other)]
    findings = check(sources, claim("x", quote("a", "Total: 12 for all", None, ["b"])))[0]["findings"]
    assert [(finding["code"], finding["seen"]["text"]) for finding in findings] == [(expected, seen)]


@pytest.mark.parametrize(
    "quoted, other, seen",
    [
        ("12 große Straßen", "Wir sahen 13 GROSSE STRASSEN dort", "13 GROSSE STRASSEN"),
        ("im Café 12 Gäste", "Dort im Cafe\u0301 13 Ga\u0308ste", "im Cafe\u0301 13 Ga\u0308ste"),
        ("12 of 13 rows on 14 days", "5 12 of 15 rows on 16 days 7", "12 of 15 rows on 16 days"),
        ("12 数据", "有13 数据显示", "13 数据"),
        ("row 12 row", "row 7 row 12.0 row 8", "row 12.0 row"),
    ],
)
def test_a_comparison_shows_the_words_as_the_other_source_has_them(quoted, other, seen):
    sources = [source("a", quoted), source("b", other)]
    findings = check(sources, claim("x", quote("a", quoted, None, ["b"])))[0]["findings"]
    assert [finding["seen"]["text"] for finding in findings if finding["code"].startswith("comparison")] == [seen]


@pytest.mark.parametrize("rows, expected", [(25, "comparison_numbers_only"), (26, "comparison_unclear")])
def test_too_many_ways_to_write_numbers_leave_a_comparison_open(rows, expected):
    """Each row has the digits of the quote and another last number; forty numbers of each are compared."""
    other = "; ".join("row " + "1 a " * 39 + f"10{'0' * row} b" for row in range(rows))
    quoted = "row " + "1 a " * 39 + "1 b"
    findings = check([source("a", quoted), source("b", other)], claim("x", quote("a", quoted, None, ["b"])))[0][
        "findings"
    ]
    assert [(finding["code"], finding["seen"] is None) for finding in findings] == [(expected, rows == 26)]


def test_the_words_of_a_quote_are_found_wherever_a_reader_finds_them():
    """The places come from strings of characters; going through the text piece by piece finds the same ones."""
    choose = random.Random(17)  # noqa: S311
    pieces = ["total: ", "Total: ", " of ", " rows", "a ", "x", "; ", "\n", " - ", "ß", "12", "12.0", "1,085.15", "1085.15", "1 200", "120", "7", "数", "é", "e\u0301", "'s", "("]  # fmt: skip
    counted = dict.fromkeys(("notation", "numbers", None), 0)

    def tokens(text):
        parts = C._DIGITS.split(text)
        return [C._fold(words) for words in parts[::2]], parts[1::2]

    for _ in range(4000):
        text = "".join(choose.choice(pieces) for _ in range(choose.randrange(1, 25)))
        start = choose.randrange(len(text))
        quoted = "".join(
            choose.choice(["12", "120", "7"]) if part.isdecimal() and choose.random() < 0.4 else part
            for part in C._DIGITS.split(text[start : start + choose.randrange(2, 24)])
        )
        (words, mine), (between, numbers) = tokens(quoted), tokens(text)
        words[0], words[-1] = words[0].lstrip(), words[-1].rstrip()
        between[0], between[-1] = " " + between[0], between[-1] + " "
        expected = None
        for at in range(len(numbers) - len(mine) + 1) if mine and any(map(str.isalpha, "".join(words))) else ():
            found = between[at : at + len(words)]
            if found[1:-1] != words[1:-1]:
                continue
            if C._ends_with_words(found[0], words[0]) and C._starts_with_words(found[-1], words[-1]):
                others = numbers[at : at + len(mine)]
                alike = list(map(C.digits_of, mine)) == list(map(C.digits_of, others))
                alike = alike and all(map(C._same_number_otherwise, mine, others, strict=True))
                expected = "notation" if alike or expected == "notation" else "numbers"
        kind, span = (
            C._SameWords(quoted).look(C._Text(text)) if C._core_quotes.normalize_quote_text(quoted) else (None, None)
        )
        assert kind == expected, (text, quoted)
        assert (span is None) is (kind is None)
        counted[kind] += 1
    assert min(counted.values()) > 100


def test_one_other_source_with_the_text_is_enough():
    sources = [source("a", "credit notes netted: 8"), source("b", "nothing"), source("c", "credit notes netted: 8")]
    checked = check(sources, claim("Only a.", quote("a", "credit notes netted: 8", None, ["b", "c", "d"])))[0]
    assert [(finding["code"], finding["place"]["path"][-1]) for finding in checked["findings"]] == [
        ("comparison_text_present", "1"),
        ("source_unknown", "2"),
    ]
    assert [row["status"] for row in checked["evidence"][0]["comparisons"]] == ["absent", "present", "not_checked"]


def test_a_number_of_a_compared_source_is_not_called_wrong():
    sources = [source("a", "Total: 85.15 for all"), source("b", "Total: 185.15 for all")]
    checked = check(sources, claim("85.15 with it, 185.15 without.", quote("a", "Total: 85.15 for all", None, ["b"])))[
        0
    ]
    assert codes(checked) == ["comparison_numbers_only", "number_only_in_source"]


# ------------------------------------------------------------------------ claims


def test_a_blank_claim_and_one_without_evidence_are_findings():
    checked = check([], claim(" "), claim("It was 5.", name="d"))
    assert [codes(row) for row in checked] == [["claim_blank", "evidence_missing"], ["evidence_missing"]]
    assert checked[1]["numbers"] == []
    assert "numbers" in checked[1]["not_checked"]


def test_a_source_nobody_gave_is_a_finding():
    assert codes(check([], claim("x", quote("nope", "some words here")))[0]) == ["source_unknown"]
    assert codes(check([], claim("x", quote("", "some words here")))[0]) == ["source_unknown"]


def test_the_outcome_is_the_highest_level():
    sources = [source("s", TASK)]
    rows = [claim("2.4 seconds", quote("s", SEARCH), name="a"), claim("24 seconds", quote("s", SEARCH), name="b")]
    rows += [claim("7 seconds", quote("s", SEARCH), name="c"), claim("99 seconds", quote("s", SEARCH), name="d")]
    outcomes = ["no_findings", "note", "unclear", "problem"]
    assert [row["outcome"] for row in check(sources, *rows)] == outcomes
    for size, outcome in enumerate(outcomes, 1):
        assert answer("check_claims", request("check_claims", sources, claims=rows[:size]))["outcome"] == outcome


def test_a_doubt_about_a_number_of_a_quote_points_to_its_place_in_the_source():
    text = "Intro.\n\nSearch takes 2.4 seconds on the list of projects."
    for stated, seen in (("It takes 2.4 %.", "2.4"), ("It takes about 2 seconds.", "2.4")):
        finding = check([source("s", "Another text.", text)], claim(stated, quote("s", "takes 2.4 seconds on the list")))[0]["findings"][-1]
        assert finding["code"] in ("number_unclear", "number_rounded")
        shown = finding["seen"]
        assert (shown["source"], shown["text_index"], shown["line"], shown["text"]) == ("s", 1, 3, seen)
        assert text[shown["start"] : shown["end"]] == seen
    # The place of a quote that stands there in another form is not known.
    finding = check([source("s", text)], claim("It takes 2.4 %.", quote("s", "TAKES 2.4 seconds on the list")))[0]["findings"][-1]
    assert (finding["code"], finding["seen"]) == ("number_unclear", None)


def test_the_kind_and_the_place_of_a_number_have_plain_names():
    given = claim("It rose by 2.4 percentage points, 5 % and 160.4 on 3 May 2020 at 14:30.", quote("s", SCORES))
    rows = check([source("s", SCORES)], given)[0]["numbers"]
    assert [row["kind"] for row in rows] == ["percentage_points", "percent", "number", "date", "time"]
    assert rows[2]["found"] == "maybe_computed"  # 81.4 + 79
    kinds = C.schemas()["check_claims"]["result"]["properties"]["claims"]["items"]["properties"]["numbers"]["items"]["properties"]
    assert {row["kind"] for row in rows} == set(kinds["kind"]["enum"])


def test_only_numbers_in_words_that_were_not_read_are_listed():
    for text, expected in (("It cost 5 million.", False), ("It cost five million.", True), ("Two of 5 million.", True)):
        row = check([source("s", "x")], claim(text, quote("s", "x")))[0]
        assert ("numbers_in_words" in row["not_checked"]) is expected, text


@pytest.mark.parametrize(
    "text, quoted, expected",
    [
        # behind the quote
        ("That the drug reduces mortality was not supported by the data.", "the drug reduces mortality", "quote_stops_before_negation"),
        ("That the drug reduces mortality is false.", "the drug reduces mortality", "quote_stops_before_negation"),
        ("The filter may be rinsed under water in no circumstances.", "The filter may be rinsed under water", "quote_stops_before_negation"),
        ("The drug works. That was not known before.", "The drug works", None),
        ("The device has 3 ports without a cable.", "The device has 3 ports", None),
        ("The device has 3 ports; it does not need a cable.", "The device has 3 ports", None),
        ("The device has 3 ports (which are not in use).", "The device has 3 ports", None),
        ("The device has 3 ports and one of them is not in use.", "The device has 3 ports", None),
        ("The plant made 150 tonnes in 2025, not 140.", "The plant made 150 tonnes in 2025", None),
        ("La hausse a eu lieu en mai, pas en juin.", "La hausse a eu lieu en mai", None),
        ("The bank lent 5 million at no interest.", "The bank lent 5 million", None),
        ("The team built it in no time.", "The team built it", None),
        ("Der Strompreis wird 2025 nicht erhöht.", "Der Strompreis wird 2025", "quote_stops_before_negation"),
        ("Der Strompreis wird 2025 nach Angaben der Regierung nicht erhöht.", "Der Strompreis wird 2025", "quote_stops_before_negation"),
        ("Der Eintritt ist frei, eine Anmeldung ist nicht nötig.", "Der Eintritt ist frei", None),
        ("Die Firma baut 300 Häuser und will sie nicht verkaufen.", "Die Firma baut 300 Häuser", None),
        ("The test gave 5 false positives in May.", "The test gave 5", None),
        ("The scanner raised 5 false alarms in May.", "The scanner raised 5", None),
        ("Die Prüfung ergab 5 falsch-positive Werte im Mai.", "Die Prüfung ergab 5", None),
        ("The firm builds 300 houses and does not sell them.", "The firm builds 300 houses", None),
        ("Die Annahme, dass das Mittel hilft, ist falsch.", "dass das Mittel hilft", "quote_stops_before_negation"),
        ("L'idée que le vaccin protège est fausse.", "le vaccin protège", "quote_stops_before_negation"),
        ("La idea de que el café cura es falsa.", "el café cura", "quote_stops_before_negation"),
        ("То, что кофе лечит рак, неверно.", "что кофе лечит рак", "quote_stops_before_negation"),
        ("То, что кофе лечит рак, не доказано.", "что кофе лечит рак", "quote_stops_before_negation"),
        ("Цены выросли на 5 % в 2025 году, не в 2024.", "Цены выросли на 5 % в 2025 году", None),
        ("The drug, never tested, is popular in Asia now.", "The drug", "quote_stops_before_negation"),
        ("Les vaccins de 2020 ne sont pas en cause.", "Les vaccins de 2020", "quote_stops_before_negation"),
        ("La vacuna de 2020 nunca causó daño alguno.", "La vacuna de 2020", "quote_stops_before_negation"),
        ("Рост цен в 2025 году не ожидается.", "Рост цен в 2025 году", "quote_stops_before_negation"),
        ("2025年は台風が発生していない。", "2025年は台風が発生してい", "quote_stops_before_negation"),
        ("2025年は台風が発生していた。", "2025年は台風が発生してい", None),
        # in front of it
        ("Les vaccins ne sont pas responsables de l'autisme.", "responsables de l'autisme", "quote_follows_negation"),
        ("Kein Hinweis darauf, dass Kaffee Krebs auslöst.", "dass Kaffee Krebs auslöst", "quote_follows_negation"),
        ("Es wurde nie gezeigt, dass Kaffee Krebs auslöst.", "dass Kaffee Krebs auslöst", "quote_follows_negation"),
        ("No hay pruebas de que el café cause cáncer.", "que el café cause cáncer", "quote_follows_negation"),
        ("Es ist falsch, dass das Mittel gut hilft.", "das Mittel gut hilft", "quote_follows_negation"),
        ("Il est faux que le vaccin protège tout.", "le vaccin protège tout", "quote_follows_negation"),
        ("Es falso que el café cure todo.", "el café cure todo", "quote_follows_negation"),
        ("Неверно, что кофе лечит рак.", "кофе лечит рак", "quote_follows_negation"),
        ("It is a myth that coffee cures cancer.", "coffee cures cancer", "quote_follows_negation"),
        ("The number of false positives fell by 3% in 2024.", "fell by 3% in 2024", None),
        ("Die Zahl der Falsch-Positiven sank um 3 % im Mai.", "sank um 3 % im Mai", None),
        ("Los valores (sin corrección) eran más altos en Puno.", "eran más altos en Puno", None),
        ("Sin embargo, los precios subieron un 3 %.", "los precios subieron un 3 %", None),
        ("Sin pruebas de que el fármaco baja la presión.", "el fármaco baja la presión", "quote_follows_negation"),
        ("Sans surprise, les prix ont augmenté.", "les prix ont augmenté", None),
        ("Le Pas-de-Calais a perdu 3 000 habitants.", "a perdu 3 000 habitants", None),
        ("In the NE region sales rose by 5%.", "sales rose by 5%", None),
        ("Highway No. 5 is 40 km long today.", "is 40 km long today", None),
        ("It does not rain here — the average is 3 mm a year.", "the average is 3 mm a year", None),
    ],
    ids=lambda value: value[:40] if isinstance(value, str) else None,
)  # fmt: skip
def test_words_beside_a_quote_that_may_reverse_it(text, quoted, expected):
    found = codes(check([source("s", text)], claim("x", quote("s", quoted)))[0])
    beside = [code for code in found if code in ("quote_follows_negation", "quote_stops_before_negation")]
    assert beside == ([expected] if expected else [])


def test_a_request_without_a_claim_is_refused_and_not_reported_as_without_findings():
    sources = [source("s", TASK)]
    for given in (request("check_claims", sources, claims=[]), request("check_numbers", sources, statements=[])):
        operation = "check_claims" if "claims" in given else "check_numbers"
        result = answer(operation, given)
        assert (result["refusal"]["code"], result["outcome"]) == ("too_few", "refused")
    # A round may have lost or gained all of its claims. If none is left, that is no good end.
    good = [claim("2.4 seconds", quote("s", SEARCH))]
    for before, after, outcome in ((good, [], "unclear"), ([], good, "no_findings"), (good, good, "no_findings")):
        result = answer("compare_rounds", request("compare_rounds", sources, before=before, after=after))
        assert (result["refusal"], result["outcome"]) == (None, outcome)
    nothing = answer("compare_rounds", request("compare_rounds", sources, before=[], after=[]))
    assert (nothing["refusal"]["code"], nothing["refusal"]["path"], nothing["outcome"]) == ("too_few", "/after", "refused")


def test_a_result_says_what_was_and_what_was_not_checked():
    sources = [source("s", SCORES)]
    given = calculation("2.4", "a - b", a="81.4", b="79")
    full = check(sources, claim("Half of GPT-4: 2.4", quote("s", SCORES, None, ["s"]), calculations=[given]))[0]
    assert full["checked"] == ["quotes", "comparisons", "numbers", "calculations"]
    assert full["not_checked"] == [
        "meaning", "quality_of_sources", "hedges", "negation_in_other_languages", "cause_of_difference", "choice_of_calculation",
        "units", "numbers_in_words", "numbers_in_names",
    ]  # fmt: skip
    bare = check(sources, claim("Plain words", quote("s", SCORES)))[0]
    assert (bare["checked"], bare["not_checked"]) == (
        ["quotes"],
        ["meaning", "quality_of_sources", "hedges", "negation_in_other_languages"],
    )


def test_a_result_names_the_contents_it_is_about():
    given = request("check_claims", [source("s", "é", "")], claims=[claim("x", quote("s", "é"))])
    result = answer("check_claims", given)
    assert result["sources"] == [
        {
            "id": "s",
            "complete": True,
            "texts": [
                {"sha256": "sha256:" + hashlib.sha256("é".encode()).hexdigest(), "characters": 1},
                {"sha256": "sha256:" + hashlib.sha256(b"").hexdigest(), "characters": 0},
            ],
        }
    ]
    other = copy.deepcopy(given)
    other["claims"][0]["evidence"][0]["absent_from"] = ["s"]
    changed = answer("check_claims", other)
    assert changed["request_sha256"] != result["request_sha256"]
    assert changed["claims"][0]["claim_sha256"] != result["claims"][0]["claim_sha256"]


# ------------------------------------------------------------------------ numbers of texts without quotes


def test_numbers_of_a_text_are_looked_for_in_the_sources_it_names():
    sources = [source("title", "Speed up 7 pages"), source("text", TASK)]
    statements = [
        {"id": "a", "text": "## 1. Goal\n1. Cut latency by 90%.\n2. Tell 2 customers.", "source_ids": ["title", "text"]},
        {"id": "b", "text": "There are 7 pages and 24 tests.", "source_ids": ["text"]},
        {"id": "c", "text": "", "source_ids": []},
    ]
    result = answer("check_numbers", request("check_numbers", sources, statements=statements))
    assert [codes(row) for row in result["statements"]] == [["number_not_found"], ["number_may_be_a_word"], []]
    assert result["statements"][0]["findings"][0]["place"]["path"] == "/statements/0/text"
    assert result["outcome"] == "problem"
    assert [row["found"] for row in result["statements"][1]["numbers"]] == ["nowhere", "source"]


# ------------------------------------------------------------------------ two rounds


def became(before, after, sources=None):
    sources = sources or [source("s", TASK)]
    result = answer(
        "compare_rounds", request("compare_rounds", sources, before=[before], after=[after] if after else [])
    )
    return [(fate["finding"]["code"], fate["became"]) for row in result["claims"] for fate in row["earlier"]], result


@pytest.mark.parametrize(
    "text, expected, outcome",
    [
        ("Search takes 2.4 seconds.", "corrected", "no_findings"),
        ("Search takes 24 seconds.", "weaker", "note"),
        ("Search takes 3 seconds.", "weaker", "unclear"),
        ("Search takes 98 seconds.", "open", "problem"),
        ("Search takes 99 seconds now.", "open", "problem"),
        ("Search is slow.", "removed", "unclear"),
    ],
)
def test_a_deleted_number_is_no_repair(text, expected, outcome):
    fates, result = became(claim("Search takes 99 seconds.", quote("s", SEARCH)), claim(text, quote("s", SEARCH)))
    assert fates == [("number_not_found", expected)]
    assert (result["outcome"], result["removed_findings"]) == (outcome, int(expected == "removed"))


def test_nobody_can_tell_which_number_was_kept_when_fewer_came_than_went():
    before = claim("Between 98 and 99 seconds.", quote("s", SEARCH))
    assert (
        became(before, claim("It takes 2.4 seconds.", quote("s", SEARCH)))[0] == [("number_not_found", "removed")] * 2
    )
    fates, _ = became(before, claim("Between 2.4 and 99 seconds.", quote("s", SEARCH)))
    assert fates == [("number_not_found", "corrected"), ("number_not_found", "open")]


@pytest.mark.parametrize(
    "evidence, expected",
    [
        ([quote("s", SEARCH)], "corrected"),
        ([quote("s", "customers")], "weaker"),
        ([quote("s", "another invented text")], "open"),
        ([quote("t", "the customer will cancel")], "open"),
        ([], "removed"),
    ],
)
def test_a_quote_is_repaired_by_a_better_one(evidence, expected):
    fates, _ = became(claim("x", quote("s", "the customer will cancel")), claim("x", *evidence))
    assert fates == [("quote_not_found", expected)]


def test_a_number_takes_the_place_only_of_one_of_its_kind():
    before = claim("Up 99 % in 98 days.", quote("s", SEARCH))
    fates, _ = became(before, claim("Up 2.4 in 2.4 days.", quote("s", SEARCH)))
    assert fates == [("number_not_found", "removed"), ("number_not_found", "corrected")]


def test_a_comparison_that_was_taken_out_is_removed():
    sources = [source("s", TASK), source("t", TASK)]
    before = claim("x", quote("s", SEARCH, None, ["t"]))
    assert became(before, claim("x", quote("s", SEARCH)), sources)[0] == [("comparison_text_present", "removed")]
    assert became(before, before, sources)[0] == [("comparison_text_present", "open")]


def test_a_calculation_is_found_by_its_place_in_the_list():
    sources = [source("s", SCORES)]
    before = claim("2.4 ahead", quote("s", SCORES), calculations=[calculation("2.4", "a * 0", a="79")])
    after = claim("2.4 ahead", quote("s", SCORES), calculations=[calculation("2.4", "a - b", a="81.4", b="79")])
    assert became(before, after, sources)[0][0] == ("calculation_not_allowed", "corrected")
    assert became(before, claim("2.4 ahead", quote("s", SCORES)), sources)[0][0] == (
        "calculation_not_allowed",
        "removed",
    )


def test_missing_evidence_and_blank_claims_are_followed_too():
    assert became(claim(" "), claim("x", quote("s", SEARCH)))[0] == [
        ("claim_blank", "corrected"),
        ("evidence_missing", "corrected"),
    ]
    assert became(claim("x"), claim("y"))[0] == [("evidence_missing", "open")]
    assert became(claim("x"), None)[0] == [("evidence_missing", "removed")]


HERE = "# One\nThe rate is 12 here.\n# Two\nNothing like it.\n"
RATE = "The rate is 12"
SAME = claim("x", quote("s", RATE, {"hint": "One"}), quote("s", RATE, {"hint": "Two"}))
WRONG, RIGHT = calculation("24", "a * 100 / 100 / 1000", a="12"), calculation("12", "a * 100 / 100", a="12")


@pytest.mark.parametrize(
    "before, after, expected",
    [
        # Taking the evidence away repairs no number.
        (claim("99 seconds", quote("s", RATE)), claim("99 seconds"), [("number_not_found", "open")]),
        # The same quote at two places stays two quotes.
        (SAME, SAME, [("quote_not_at_location", "open")]),
        (SAME, {**SAME, "text": "y"}, [("quote_not_at_location", "open")]),
        (SAME, {**SAME, "evidence": SAME["evidence"][::-1]}, [("quote_not_at_location", "open")]),
        # A comparison that is no longer made is not repaired.
        (claim("x", quote("s", RATE, None, ["t"])), claim("x", quote("s", " ", None, ["t"])), [("comparison_text_present", "open")]),
        # Calculations in another order stay the same calculations.
        (claim("12 or 24", quote("s", RATE), calculations=[WRONG, RIGHT]), claim("24 or 12", quote("s", RATE), calculations=[RIGHT, WRONG]), [("calculation_wrong", "open"), ("number_not_found", "open")]),
        # Evidence that stands nowhere is as good as none.
        (claim("x"), claim("x", quote("s", "not in there at all")), [("evidence_missing", "open")]),
        (claim("x"), claim("x", quote("s", RATE, {"hint": "Three"})), [("evidence_missing", "open")]),
        (claim("x"), claim("x", quote("s", RATE)), [("evidence_missing", "corrected")]),
        (claim(" ", quote("s", RATE)), claim("99 of them", quote("s", RATE)), [("claim_blank", "open")]),
        # A copy of the quote beside it hides neither the wrong place nor the comparison.
        (claim("x", quote("s", RATE, {"hint": "Two"})), claim("x", quote("s", RATE, {"hint": "One"}), quote("s", RATE, {"hint": "Two"}, ["s"])), [("quote_not_at_location", "open")]),
        (claim("x", quote("s", RATE, None, ["t"])), claim("x", quote("s", RATE), quote("s", RATE, None, ["t", "s"])), [("comparison_text_present", "open")]),
        (claim("x", quote("s", RATE, None, ["t"])), claim("x", quote("s", RATE), quote("s", RATE, {"hint": "One"}, ["s", "t"])), [("comparison_text_present", "open")]),
        (claim("x", quote("s", RATE, None, ["t"])), claim("x", quote("s", RATE), quote("t", RATE, None, ["t"])), [("comparison_text_present", "removed")]),
        # A quote or number that is written once less is still there.
        (claim("x", quote("s", "not there"), quote("s", "not there")), claim("x", quote("s", "not there")), [("quote_not_found", "open")] * 2),
        (claim("99 and 99", quote("s", RATE)), claim("99 of them", quote("s", RATE)), [("number_not_found", "open")] * 2),
    ],
)  # fmt: skip
def test_only_a_repair_counts_as_one(before, after, expected):
    assert became(before, after, [source("s", HERE), source("t", RATE + " here.")])[0] == expected


@pytest.mark.parametrize(
    "location, expected",
    [
        ({"hint": "Three"}, "location_not_in_given_part"),
        ({"hint": "page 3"}, "location_not_in_given_part"),
        # What is there twice, can never be found or is no place in the texts, no other part would help with.
        ({"hint": "o"}, "location_not_found"),
        ({"hint": ""}, "location_not_found"),
        ({"hint": "title"}, "location_not_found"),
        ({"text_index": 1, "start": 0, "end": 5}, "location_not_found"),
        ({"text_index": 0, "start": 0, "end": 5000}, "location_not_found"),
    ],
    ids=["heading", "page", "twice", "blank", "title", "no-text", "beyond"],
)
def test_a_location_that_an_incomplete_source_does_not_have(location, expected):
    given = claim("x", quote("s", RATE, location))
    checked = check([source("s", HERE, complete=False)], given)[0]
    assert codes(checked) == [expected]
    assert codes(check([source("s", HERE)], given)[0]) == ["location_not_found"]


@pytest.mark.parametrize(
    "location, complete, expected",
    [
        ({"hint": "Three"}, False, "open"),
        ({"hint": "One"}, False, "corrected"),
        (None, False, "open"),
    ],
    ids=["same", "found", "dropped"],
)
def test_a_location_of_an_incomplete_source_is_followed(location, complete, expected):
    sources = [source("s", HERE, complete=complete)]
    before = claim("x", quote("s", RATE, {"hint": "Three"}))
    after = claim("x", quote("s", RATE if location else "not there", location))
    assert became(before, after, sources)[0] == [("location_not_in_given_part", expected)]


def test_a_location_that_the_whole_source_lacks_is_weaker_in_a_part_of_it():
    sources = [source("s", HERE), source("t", HERE, complete=False)]
    before = claim("x", quote("s", RATE, {"hint": "Three"}))
    after = claim("x", quote("t", RATE, {"hint": "Three"}))
    assert became(before, after, sources)[0] == [("location_not_found", "weaker")]


@pytest.mark.parametrize("name", sorted({*keyword.kwlist, *keyword.softkwlist} - {"_"}))
def test_an_input_may_be_named_like_a_word_of_the_language(name):
    given = calculation("2.4", f"{name} - b", **{name: "81.4", "b": "79"})
    assert one(SCORES, "North is 2.4 ahead.", SCORES, calculations=[given]) == ["number_from_calculation"]
    given = calculation("3", f"({name} - b) * 100 / 100", **{name: "81.4", "b": "79"})
    assert "calculation_wrong" in one(SCORES, "North is 3 ahead.", SCORES, calculations=[given])


@pytest.mark.parametrize(
    "expression",
    ["a - b  # c", "a.real - b", "a ** b"],
    ids=["comment", "attribute", "power"],
)
def test_an_expression_that_was_not_allowed_still_is_not(expression):
    given = calculation("2.4", expression, a="81.4", b="79")
    assert "calculation_not_allowed" in one(SCORES, "North is 2.4 ahead.", SCORES, calculations=[given])


@pytest.mark.parametrize("around", [" {}", "{} ", "\n{}\n", "\t {}"])
def test_blanks_around_an_expression_do_not_matter(around):
    given = calculation("2.4", around.format("a - b"), a="81.4", b="79")
    assert one(SCORES, "North is 2.4 ahead.", SCORES, calculations=[given]) == ["number_from_calculation"]


def test_an_input_is_taken_with_its_scale_word_and_percent_sign():
    text = "Sales were 150 million and then 200 million, a margin of 25%."
    given = calculation("50 million", "b - a", a="150 million", b="200 million")
    assert one(text, "Up 50 million.", text, calculations=[given]) == ["number_from_calculation"]
    assert one(text, "Up 50.", text, calculations=[given]) == ["calculation_unused", "number_not_found"]
    given = calculation("2500", "a * 100", a="25%")
    assert one(text, "A sum of 2500.", text, calculations=[given]) == ["number_from_calculation"]


@pytest.mark.parametrize("marker", ["Page 3", "p. 3", "<!-- page: 3 -->"], ids=["word", "short", "comment"])
def test_a_hint_finds_a_page_by_every_marker_that_its_description_names(marker):
    schema = C.schemas()["check_claims"]["request"]["properties"]["claims"]["items"]["properties"]
    hint = schema["evidence"]["items"]["properties"]["location"]["anyOf"][1]["properties"]["hint"]
    assert f'"{marker}"' in hint["description"]
    text = f"Page 2\nThe rate is 9.\n{marker}\nThe rate is 12 here.\n"
    for written in ("page 3", "p. 3"):
        assert codes(check([source("s", text)], claim("x", quote("s", RATE, {"hint": written})))[0]) == []
    assert codes(
        check([source("s", "A page 3 of it.\nThe rate is 12 here.")], claim("x", quote("s", RATE, {"hint": "page 3"})))[
            0
        ]
    ) == ["location_not_found"]


def test_every_claim_of_both_rounds_has_a_row():
    sources = [source("s", TASK)]
    before = [
        claim("99 or 98", quote("s", SEARCH), name="a"),
        claim("x", quote("s", SEARCH), name="b"),
        claim("gone", name="c"),
    ]
    after = [
        claim("new", quote("s", TASK), quote("s", SEARCH), name="d"),
        before[1],
        claim("7", quote("s", SEARCH), name="a"),
    ]
    result = answer("compare_rounds", request("compare_rounds", sources, before=before, after=after))
    assert [(row["id"], row["state"], row["outcome"]) for row in result["claims"]] == [
        ("a", "changed", "unclear"), ("b", "same", "no_findings"), ("c", "removed", None), ("d", "added", "no_findings"),
    ]  # fmt: skip
    first = result["claims"][0]
    assert (first["number_count"], first["quote_count"]) == ({"before": 2, "after": 1}, {"before": 1, "after": 1})
    assert result["claims"][3]["number_count"] == {"before": 0, "after": 0}
    assert result["claims"][2]["quote_count"] == {"before": 0, "after": 0}
    assert result["claims"][3]["quote_length"] == {"before": 0, "after": len(TASK) + len(SEARCH)}
    assert result["claims"][0]["findings"][0]["place"]["path"] == "/after/2/text"
    assert result["claims"][0]["earlier"][0]["finding"]["place"]["path"] == "/before/0/text"


# ------------------------------------------------------------------------ requests


T, U = source("t", TASK), source("u", "Search takes 5 seconds on the project list.")
CASES = {
    "source_unknown": ([T], claim("x", quote("nope", SEARCH))),
    "quote_blank": ([T], claim("x", quote("t", " "))),
    "quote_not_found": ([T], claim("x", quote("t", "the customer will cancel"))),
    "quote_not_in_given_part": ([source("t", TASK, complete=False)], claim("x", quote("t", "the customer will cancel"))),
    "quote_cuts_number": ([T], claim("x", quote("t", "4 seconds on the project list"))),
    "quote_cuts_word": ([T], claim("x", quote("t", "conds on the project list"))),
    "quote_may_cut_number": ([source("t", "It cost 1 200 francs in all")], claim("x", quote("t", "200 francs in all"))),
    "quote_follows_negation": ([source("t", "It is not true that tea cures a cold")], claim("x", quote("t", "tea cures a cold"))),
    "quote_stops_before_negation": ([source("t", "That tea cures a cold was not shown")], claim("x", quote("t", "tea cures a cold"))),
    "quote_ambiguous": ([source("t", TASK + TASK)], claim("x", quote("t", SEARCH))),
    "quote_not_at_location": ([source("t", HERE)], claim("x", quote("t", RATE, {"hint": "Two"}))),
    "location_not_found": ([source("t", HERE)], claim("x", quote("t", RATE, {"hint": "Three"}))),
    "location_not_in_given_part": ([source("t", HERE, complete=False)], claim("x", quote("t", RATE, {"hint": "Three"}))),
    "quote_short": ([T], claim("x", quote("t", "tests"))),
    "comparison_text_present": ([T, source("u", TASK)], claim("x", quote("t", SEARCH, None, ["u"]))),
    "comparison_numbers_only": ([T, U], claim("x", quote("t", SEARCH, None, ["u"]))),
    "comparison_unclear": ([T, source("u", TASK.replace("2.4", "2.40"))], claim("x", quote("t", SEARCH, None, ["u"]))),
    "comparison_unknown": ([T, source("u", "x", complete=False)], claim("x", quote("t", SEARCH, None, ["u"]))),
    "number_from_calculation": ([source("t", SCORES)], claim("2.4 ahead", quote("t", SCORES), calculations=[calculation("2.4", "a - b", a="81.4", b="79")])),
    "number_rounded": ([T], claim("About 2 seconds.", quote("t", SEARCH))),
    "number_only_in_source": ([T], claim("24 tests", quote("t", SEARCH))),
    "number_unclear": ([T], claim("2.4 %", quote("t", SEARCH))),
    "number_looks_computed": ([source("t", SCORES)], claim("2.4 ahead", quote("t", SCORES))),
    "number_may_be_a_word": ([T], claim("7 seconds", quote("t", SEARCH))),
    "number_not_in_given_part": ([source("t", TASK, complete=False)], claim("98 seconds", quote("t", SEARCH))),
    "number_not_found": ([T], claim("98 seconds", quote("t", SEARCH))),
    "calculation_not_allowed": ([T], claim("x", quote("t", SEARCH), calculations=[calculation("1", "a / a", a="2.4")])),
    "calculation_unused": ([source("t", SCORES)], claim("98 ahead", quote("t", SCORES), calculations=[calculation("2.4", "a - b", a="81.4", b="79")])),
    "calculation_not_needed": ([source("t", SCORES)], claim("x", quote("t", SCORES), calculations=[calculation("2.4", "a - b", a="81.4", b="79")])),
    "calculation_input_not_found": ([T], claim("x", quote("t", SEARCH), calculations=[calculation("3.4", "a + b", a="2.4", b="1")])),
    "calculation_wrong": ([source("t", SCORES)], claim("x", quote("t", SCORES), calculations=[calculation("3", "a - b", a="81.4", b="79")])),
    "claim_blank": ([T], claim(" ", quote("t", SEARCH))),
    "evidence_missing": ([T], claim("x")),
}  # fmt: skip


# The codes that only the checks on answers report; tests/test_core_answers.py reaches them.
ANSWER_CODES = {"answer_blank", "sentence_uncited", "citation_unknown", "number_in_other_fact"}


@pytest.mark.parametrize("code", list(CASES))
def test_every_finding_is_reached_and_described(code):
    """Each code has a case here, and its description comes from the one table."""
    assert set(CASES) == set(C.FINDINGS) - ANSWER_CODES
    sources, given = CASES[code]
    assert code in codes(check(sources, given)[0])
    assert C.FINDINGS[code]["level"] in C.LEVELS
    assert C.FINDINGS[code]["meaning"].endswith(".")
    schema = C.schemas()["check_claims"]["result"]["properties"]["claims"]["items"]["properties"]["findings"]["items"]
    assert schema["properties"]["code"]["enum"] == list(C.FINDINGS)


def limited(**fields):
    base = request("check_claims", [source("s", "x")], claims=[claim("x", quote("s", "x"))])
    return {**base, **fields}


BIG = "x" * (C.LIMITS["text_bytes"] // 2)


@pytest.mark.parametrize(
    "given, code, path",
    [
        (limited(claims=None), "field_type", "/claims"),
        (limited(schema_version="evidence-check-claims-request/v2"), "value_not_allowed", "/schema_version"),
        (limited(sources=[source("s", "x"), source("s", "y")]), "id_repeated", "/sources/1/id"),
        (limited(claims=[claim("x"), claim("y")]), "id_repeated", "/claims/1/id"),
        (limited(sources=[source("s")]), "too_few", "/sources/0/texts"),
        (limited(sources=[source("s", BIG, BIG, "é")]), "too_much_text", "/sources"),
        (limited(claims=[claim("x" * 4097)]), "too_long", "/claims/0/text"),
        (limited(claims=[claim("1 " * 1025)]), "too_many_numbers", ""),
        (limited(claims=[claim("x", *[quote("s", "x")] * 16, name=str(index)) for index in range(65)]), "too_many_quotes", ""),
        (limited(sources=[source("s", BIG)], claims=[claim("x", *[quote("s", "x")] * 16, name=str(index)) for index in range(5)]), "too_much_search", ""),
        (limited(sources=[source(str(index), *["x"] * 64) for index in range(64)], claims=[claim("1 2 " * 20, quote("0", "x", None, map(str, range(16))))]), "too_much_search", ""),
    ],
)  # fmt: skip
def test_a_request_over_a_limit_is_refused_by_name(given, code, path):
    result = answer("check_claims", given)
    assert (result["refusal"]["code"], result["refusal"]["path"]) == (code, path)
    assert (result["outcome"], result["claims"], result["sources"], result["request_sha256"]) == (
        "refused",
        [],
        [],
        None,
    )


def placed(**location):
    return limited(claims=[claim("x", quote("s", "x", location))])


def summed(**fields):
    given = {**calculation("1", "a", a="1"), **fields}
    return limited(claims=[claim("x", quote("s", "x"), calculations=[given])])


@pytest.mark.parametrize(
    "request_with, most",
    [
        (lambda size: placed(hint="h" * size), 512),
        (lambda size: placed(text_index=size, start=0, end=1), 63),
        (lambda size: summed(result="1" * size), 128),
        (lambda size: summed(expression="a" * size), 1024),
        (lambda size: summed(inputs={"a" * size: {"evidence_index": 0, "number": "1"}}), 64),
        (lambda size: summed(inputs={"a": {"evidence_index": size, "number": "1"}}), 15),
        (lambda size: summed(inputs={"a": {"evidence_index": 0, "number": "1" * size}}), 128),
        (lambda size: summed(inputs={f"a{index}": {"evidence_index": 0, "number": "1"} for index in range(size)}), 16),
        (lambda size: limited(claims=[claim("x", quote("s", "x" * size))]), 4096),
        (lambda size: limited(claims=[claim("x", *[quote("s", "x")] * size)]), 16),
        (lambda size: limited(sources=[source("s" * size, "x")]), 256),
        (lambda size: limited(sources=[source("s", *["x"] * size)]), 64),
        (lambda size: limited(sources=[source(str(index), "x") for index in range(size)]), 64),
        (lambda size: limited(claims=[claim("x", name=str(index)) for index in range(size)]), 256),
    ],
)  # fmt: skip
def test_every_limit_of_a_field_is_the_last_size_that_passes(request_with, most):
    assert answer("check_claims", request_with(most))["refusal"] is None
    assert answer("check_claims", request_with(most + 1))["refusal"] is not None


def test_a_request_at_a_limit_is_answered():
    most = C.LIMITS["numbers"]
    sources = [source("s", "x" * C.LIMITS["text_bytes"])]
    assert len(check(sources, claim("7 " * most, quote("s", "x")))[0]["numbers"]) == most
    assert C.schemas()["check_claims"]["request"]["properties"]["claims"]["maxItems"] == C.LIMITS["claims"]


def test_the_work_of_a_request_is_counted_for_every_text_and_quote():
    """A tiny text costs a search, too: 4 KiB for each quote and each number."""
    sources = [source(str(index), *["x"] * 64) for index in range(17)]
    texts = 64 * 17
    fits = C.LIMITS["search_bytes"] // (texts * 4097)
    for count, expected in ((fits, None), (fits + 1, "too_much_search")):
        quotes = [quote("0", "x", None, map(str, range(1, 17)))] * count
        claims = [claim("x", *quotes[index : index + 16], name=str(index)) for index in range(0, count, 16)]
        refused = C._over_a_limit(request("check_claims", sources, claims=claims))
        assert (refused and refused["code"]) == expected
    searched = 4097 * texts
    fits = (C.LIMITS["search_bytes"] - searched) // (texts * 4096)
    for count, expected in ((fits, None), (fits + 1, "too_much_search")):
        given = claim("7 " * count, quote("0", "x", None, map(str, range(1, 17))))
        refused = C._over_a_limit(request("check_claims", sources, claims=[given]))
        assert (refused and refused["code"]) == expected


def test_a_source_named_twice_by_a_statement_is_searched_once():
    sources = [source("s", *["x"] * 64)]
    for names in (["s"], ["s"] * 64):
        given = request("check_numbers", sources, statements=[{"id": "a", "text": "1 2 3 4 5 6 7 8 9", "source_ids": names}])
        assert answer("check_numbers", given)["refusal"] is None, len(names)


def test_a_statement_may_name_only_given_sources():
    given = request("check_numbers", [], statements=[{"id": "a", "text": "x", "source_ids": ["nope"]}])
    assert answer("check_numbers", given)["refusal"] == {
        "code": "id_unknown",
        "path": "/statements/0/source_ids/0",
        "limit": None,
    }
    refused = answer("compare_rounds", {})
    assert (refused["refusal"]["code"], refused["claims"], refused["removed_findings"]) == ("field_missing", [], 0)


VALUES = [
    None,
    1,
    -1,
    1.5,
    True,
    "",
    [],
    {},
    10**30,
    "\ud800",
    [None],
    {"": 1},
    "9" * 4000,
    "1e999",
    "\x00",
    float("nan"),
]
WORDS = (
    "credit notes 2.4 24 12.4 -2.4 1,200 12% 85.15 25.12.2026 10:15:04 not Dr. \n - 1. # page 2 ; 数据 größe three % "
    "٢٤ ½ 10² 1.5e-3 1e999 9e9999999999 0⁰ thouſand тᲃсяч 1’200 000 [5,120] 5‰ http://a.b/5 v1.2.3 e\u0301 \u0301 İ ß "
    + "9"
    * 60
).split(" ")


def test_no_request_raises():
    choose = random.Random(11)  # noqa: S311

    def text(size):
        return " ".join(choose.choice(WORDS) for _ in range(choose.randrange(size)))

    def damaged(value):
        if choose.random() < 0.006:
            return choose.choice(VALUES)
        if isinstance(value, dict):
            return {
                (choose.choice(["\ud800", "", "x" * 300, "a~/b"]) if choose.random() < 0.003 else key): damaged(item)
                for key, item in value.items()
            }
        return [damaged(item) for item in value] if isinstance(value, list) else value

    answered = 0
    for _ in range(3000):
        names = ["a", "b"]
        sources = [source(name, text(20), complete=choose.random() < 0.7) for name in names]

        def claims(sources=sources):
            rows = []
            for name in "xy":
                body = choose.choice(sources)
                start = choose.randrange(len(body["texts"][0]) + 1)
                given = quote(
                    body["id"],
                    body["texts"][0][start : start + choose.randrange(40)],
                    None,
                    [item for item in ("a", "b") if choose.random() < 0.4],
                )
                given["location"] = choose.choice(
                    [None, None, {"hint": "page 2"}, {"text_index": 0, "start": start, "end": start + 9}]
                )
                expression = choose.choice(["a - b", "a / b * 100", "a", "1", "a -", "a / b"])
                sums = [calculation(choose.choice(WORDS), expression, a=choose.choice(WORDS), b=choose.choice(WORDS))]
                rows.append(
                    claim(text(8), *[given] * choose.randrange(3), calculations=sums * choose.randrange(2), name=name)
                )
            return rows

        operation = choose.choice(["check_claims", "check_numbers", "compare_rounds"])
        fields = {
            "check_claims": {"claims": claims()},
            "check_numbers": {"statements": [{"id": "t", "text": text(9), "source_ids": names}]},
            "compare_rounds": {"before": claims(), "after": claims()},
        }[operation]
        given = damaged(request(operation, sources, **fields))
        result = getattr(C, operation)(given)
        assert C._core_requests.shape_refusal(result, C.schemas()[operation]["result"]) is None
        json.dumps(result, ensure_ascii=False).encode()
        answered += result["refusal"] is None
    assert answered > 1000


def test_the_decimal_settings_of_the_caller_change_nothing():
    text = "It fell from 81.4 to 79, by 2.4 or 2.948 %, from 123456789012345678901234567890.5 to 1/3."
    sums = [calculation("2.9 %", "(a - b) / a * 100", a="81.4", b="79"), calculation("81", "a / b", a="81.4", b="79")]
    given = request("check_claims", [source("s", text)], claims=[
        claim("By 3 %, 2.95 %, 160.4 and 123456789012345678901234567890.4", quote("s", text), calculations=sums)
    ])  # fmt: skip
    expected = answer("check_claims", given)
    with localcontext(prec=2, rounding=ROUND_UP, Emax=3, Emin=-3) as host:
        host.traps = dict.fromkeys(host.traps, True)
        host.clear_flags()
        assert answer("check_claims", given) == expected
        assert not any(host.flags.values())


def test_the_same_request_gives_the_same_bytes_in_another_process():
    text = "1 200 a, 1.2 thousand b, 12.5 and 12,5 and 12.49, 1200 c, 1,2 тыс, 12 %, 12 of 1.234, 2,345 on 3 May and 3.5.2026"
    rows = [
        claim(f"It was {number}.", quote("s", "12.5 and 12,5", None, ["t"]), name=number)
        for number in ("1200", "12", "12.4", "0.12", "2.3", "3 May 2026")
    ]
    given = request("check_claims", [source("s", text), source("t", text.replace("5", "6"))], claims=rows)
    code = (
        "import json, sys, _core_claims; sys.stdout.write(json.dumps(_core_claims.check_claims(json.load(sys.stdin))))"
    )
    outputs = {
        subprocess.run(
            [sys.executable, "-c", code],
            input=json.dumps(given), capture_output=True, text=True, check=True, timeout=120,
            env={**os.environ, "PYTHONHASHSEED": seed, "PYTHONPATH": str(SCRIPTS)},
        ).stdout
        for seed in ("0", "1", "2")
    }  # fmt: skip
    assert outputs == {json.dumps(answer("check_claims", given))}


@pytest.mark.parametrize(
    "piece", ["1", "1,", "1 ", "1/1/", " ", "\n", "-\n", ". ", "no ", "x1 ", "1 May 2020 ", "a", "数", "Total: 1 "]
)
def test_an_awkward_source_takes_linear_time(piece):
    text = piece * (400_000 // len(piece))
    given = claim(
        "It was 5 on 3 May 2020, or 7 % and 1,234.",
        quote("s", (piece * 9).strip() + "Total: 5", None, ["t"]),
        quote("t", piece * 3),
    )
    started = time.process_time()
    check([source("s", text), source("t", text)], given)
    # A quadratic search over 400,000 characters takes minutes.
    assert time.process_time() - started < 20


PLACES = [f"24 {a}{b}{c}{d}" for a in "abcdefgh" for b in "abcdefgh" for c in "abcdefgh" for d in "abcdefgh"]
AWKWARD = {
    "an address": ("a." * 200_000 + " http://b", ["It was 5."], ["not here at all"], None),
    "many units": (" ".join(PLACES * 12), ["2.4% 240% 0.24% 0.024% " * 60], ["24 aaaa"], None),
    "names": (" ".join(f"x{number} " * 257 for number in range(100, 300)), ["; ".join(map(str, range(100, 300)))], ["x100 x100"], None),
    "numbers behind names": (" ".join(f"x{number} " * 257 + str(number) for number in range(100, 300)), ["; ".join(map(str, range(100, 300)))], ["x100 x100"], None),
    "nearly the same words": ("1 a " * 100_000, ["x"], ["1 a " * (20 + size) + "2 a a" for size in range(16)], None),
    "points": ("x" + "." * 4000 + "y", ["x"] * 16, ["." * (4000 - size) for size in range(16)], None),
    "headings": ("# a\n" * 50_000, ["x"] * 16, ["a b c"] * 16, [{"hint": f"h{index}"} for index in range(16)]),
    "quotes of numbers": (" ".join(map(str, range(1000, 1700))), ["7.77 8.88"] * 16, [" ".join(map(str, range(1000 + size, 1700))) for size in range(16)], None),
    "times": (" ".join(f"14:30:00.{index:06d}" for index in range(26_000)), ["14:30:01 " * 200], ["14:30:00.000001"], None),
    "a long quote cut often": ("x1 " * 130_000, ["x"] * 4, ["x1 " * (300 + size) + "x" for size in range(16)], None),
    "passages": ("words and 12 more. " * 21_000, ["x"], ["WORDS and"] * 16, [{"text_index": 0, "start": index, "end": 398_000} for index in range(16)]),
    "many notations": (" ".join(f"ax 24.{'0' * size}{end} b" for size in range(20) for end in range(1000)) + " ax 2.4 b ax 240 b" * 5_000, ["x"], ["ax 24 b", "ax 240 b", "ax 0.24 b"], None),
    "versions": ("1." * 200_000, ["3 and 7 and 1.1"], ["1.1.1"], None),
}  # fmt: skip


@pytest.mark.parametrize("name", list(AWKWARD))
def test_an_awkward_request_takes_linear_time(name):
    text, texts, quoted, locations = AWKWARD[name]
    evidence = [quote("s", item, locations and locations[index], ["t"]) for index, item in enumerate(quoted)]
    claims = [claim(item, *evidence, name=str(index)) for index, item in enumerate(texts)]
    started = time.process_time()
    checked = check([source("s", text), source("t", text)], *claims)
    assert time.process_time() - started < 20
    assert any(number in item for item in texts for number in "0123456789") is bool(checked[0]["numbers"])


@pytest.mark.parametrize(
    "text, expected",
    [
        ("One. Two! Three? Four", ["One.", "Two!", "Three?", "Four"]),
        ("Dr. Smith came, e.g. J. Doe. He left.", ["Dr. Smith came, e.g. J. Doe.", "He left."]),
        ("It is 2.4 m. Then", ["It is 2.4 m. Then"]),
        ("a\nb\n\nc", ["a\nb", "c"]),
        ("Lead\n- one\n- two\n1. three. Four", ["Lead", "- one", "- two", "1. three.", "Four"]),
        ("他来了。她走了！", ["他来了。", "她走了！"]),
        ('He said "no." Then left.', ['He said "no."', "Then left."]),
        ("The answer is no. See no. 5 of it.", ["The answer is no.", "See no. 5 of it."]),
        ("  ", []),
        # The point of an ordinal, by the word in front of it or the month behind it.
        ("Am 14. März, im 3. Quartal. Ende.", ["Am 14. März, im 3. Quartal.", "Ende."]),
        ("Berlin, 3. Oktober 2025. Ende", ["Berlin, 3. Oktober 2025.", "Ende"]),
        ("Berlin, 3. August 2025. Ende", ["Berlin, 3. August 2025.", "Ende"]),
        ("It fell to 14. August was better.", ["It fell to 14.", "August was better."]),
        ("It rose to 79. Then it fell.", ["It rose to 79.", "Then it fell."]),
        ("I am 30. He is 40.", ["I am 30.", "He is 40."]),
        ("Im 1. und 2. Quartal. Ende.", ["Im 1. und 2. Quartal.", "Ende."]),
        ("Jeder 3. Nutzer, bis zur 3. Runde. Ende.", ["Jeder 3. Nutzer, bis zur 3. Runde.", "Ende."]),
        ("Es stieg bis 79. North ist besser. Nach 5. Das", ["Es stieg bis 79.", "North ist besser.", "Nach 5.", "Das"]),
        # Abbreviations, some only in front of a small letter or a digit.
        ("On Jan. 5 it ran. In Jan. North", ["On Jan. 5 it ran.", "In Jan.", "North"]),
        ("Ouvert en Janv. 2020. Fermé en déc. Puis rien", ["Ouvert en Janv. 2020.", "Fermé en déc.", "Puis rien"]),
        ("Abierto en abr. 2020 y cerrado en dic. 2021.", ["Abierto en abr. 2020 y cerrado en dic. 2021."]),
        (
            "It ran at 5 p.m. on Monday. It ended at 6 p.m. North won.",
            ["It ran at 5 p.m. on Monday.", "It ended at 6 p.m.", "North won."],
        ),
        (
            "It lost −0.58 m w.e. over a year. Es sind 3827 m s.n.m. y más. It lost 0.6 m w.e. North did not.",
            ["It lost −0.58 m w.e. over a year.", "Es sind 3827 m s.n.m. y más.", "It lost 0.6 m w.e.", "North did not."],
        ),
        (
            "Это –0,58 м в.э. в год. It is version a.bc. or b.",
            ["Это –0,58 м в.э. в год.", "It is version a.bc.", "or b."],
        ),
        (
            "Das ist z.B. North, d.h. 5 Mio. Euro, vgl. Nr. 5. Ende",
            ["Das ist z.B. North, d.h. 5 Mio. Euro, vgl. Nr. 5.", "Ende"],
        ),
        ("Voir p. ex. North, env. 5 km. Fin", ["Voir p. ex. North, env. 5 km.", "Fin"]),
        ("Это напр. 5 долл. США, т.н. север. Всё", ["Это напр. 5 долл. США, т.н. север.", "Всё"]),
        # What is left out, and what a quotation ends.
        (
            "“North [...] is … the ... fastest.” South... Then",
            ["“North [...] is … the ... fastest.”", "South...", "Then"],
        ),
        ("“Is it?” he asked. “It is!” She left.", ["“Is it?” he asked.", "“It is!”", "She left."]),
        (
            "„Es ist so.“ Dann. ‚Gut.‘ »Ja.« Nein. « Oui.\u00a0» Non.",
            ["„Es ist so.“", "Dann.", "‚Gut.‘", "»Ja.«", "Nein.", "« Oui.\u00a0»", "Non."],
        ),
        ("「北は首位。」と言った。「南。」南は。", ["「北は首位。」と言った。", "「南。」", "南は。"]),
        (
            "「北。」が答え。「北。」しかし南。（北。）また南。「北。」でも南。「北。」やはり南。「北。」とはいえ南。",
            [
                "「北。」が答え。",
                "「北。」",
                "しかし南。",
                "（北。）",
                "また南。",
                "「北。」",
                "でも南。",
                "「北。」",
                "やはり南。",
                "「北。」",
                "とはいえ南。",
            ],
        ),
        (
            "Take “etc.” Then go. Es war 2025. Mai",
            ["Take “etc.”", "Then go.", "Es war 2025.", "Mai"],
        ),
        ("1.2. Two. 99. It is", ["1.2. Two.", "99. It is"]),
        ("Es sind im 300. Teil", ["Es sind im 300.", "Teil"]),
        ("Kim 30. Teil", ["Kim 30.", "Teil"]),
    ],
)
def test_sentences_end_where_a_reader_sees_it(text, expected):
    assert [text[start:end] for start, end in C.sentences(text)] == expected


def test_dates_of_many_years_are_not_compared_with_each_other():
    text = "; ".join(f"29 May {year}" for _ in range(50) for year in range(1000, 2750))
    claims = [
        claim(" ".join(f"29 May {year};" for year in range(at, at + 25)), quote("s", "x"), name=str(at))
        for at in range(2750, 3000, 25)
    ]
    started = time.process_time()
    assert {number["found"] for checked in check([source("s", text)], *claims) for number in checked["numbers"]} == {
        "nowhere"
    }
    assert time.process_time() - started < 5


def test_the_places_between_which_sentences_are_looked_for_are_those_of_a_slice():
    text = "One. Two. Three"
    for start, end, expected in ((0, None, ["One.", "Two.", "Three"]), (5, 9, ["Two."]), (6, 3, []), (0, 100, ["One.", "Two.", "Three"]), (-5, None, ["Three"]), (99, None, []), (4, 5, [])):
        assert [text[first:last] for first, last in C.sentences(text, start, end)] == expected, (start, end)


def test_blanks_in_front_of_a_sentence_are_gone_through_once():
    text = "x! " + " " * 400_000 + "a. " * 40_000
    started = time.process_time()
    assert len(C.sentences(text)) == 2
    # Going through them again for every point takes much longer.
    assert time.process_time() - started < 5


@pytest.mark.parametrize("expression", ["a -\nb", "\na\r\n-\tb\n", "(a\n- b)"])
def test_a_line_break_in_an_expression_does_not_matter(expression):
    given = calculation("2.4", expression, a="81.4", b="79")
    assert one(SCORES, "North is 2.4 ahead.", SCORES, calculations=[given]) == ["number_from_calculation"]


@pytest.mark.parametrize(
    "text, claimed, expected",
    [
        ("It cost EUR4.91 million.", "It cost EUR4.9m.", ["number_rounded"]), ("It cost $4.91 million.", "It cost $4.9m.", ["number_rounded"]), ("It cost $1,234 in all.", "It cost $1.2k.", ["number_rounded"]), ("It cost £2,412 billion.", "It cost £2.4tn.", ["number_rounded"]),
        ("It cost $4.9 billion.", "It cost $4.9m.", ["number_not_found"]), ("It cost $4.9 million.", "It cost $4.9m.", []), ("Revenue was $5M in all.", "Revenue was 5M.", []), ("It cost 4,9 M€ in all.", "It cost €4.9M.", []), ("It has 5.1 m² of it.", "It costs €5 m².", ["number_rounded"]),
        ("It cost €4.91 million.", "It cost €4.9 m per year.", ["number_unclear"]), ("It cost $20 in all.", "The $20 T-shirt.", ["number_unclear"]),
        ("Er starb am 12.03.58 dort.", "Er starb 1958.", ["number_unclear"]), ("Er starb am 12.03.58 dort.", "Er starb mid-1958.", ["number_unclear"]), ("Er starb am 12.03.58 dort.", "Er starb 1959.", ["number_not_found"]), ("Er starb am 12.03.58 dort.", "Er starb am 12. März 1958.", ["number_unclear"]),
        ("It was on 25/12/26 there.", "It was in 2026.", ["number_unclear"]), ("It was on 25-12-26 there.", "It was in 2026.", ["number_unclear"]), ("It was on 25/12/26 there.", "It was in 2027.", ["number_not_found"]), ("It was on 25/12/26 there.", "It was on 25 December 2026.", ["number_unclear"]), ("It was on 25/12/26 there.", "It was on 26 December 2026.", ["number_not_found"]),
        ("Er sprach von einer Million Euro.", "Der 1-Million-Euro-Plan.", ["number_may_be_a_word"]), ("Es war der fünfprozentige Anteil.", "Es war der 5-Prozent-Anteil.", ["number_may_be_a_word"]), ("Es war der Anteil.", "Es war der 5-Prozent-Anteil.", ["number_not_found"]),
        ("Es kamen 12.345 dorthin.", "Rund 12 000 kamen.", ["number_unclear"]), ("Es kamen 134 957 dorthin.", "Rund 135.000 kamen.", ["number_unclear"]), ("En total 20 827 llegaron.", "Unos 21.000 llegaron.", ["number_unclear"]), ("Es kamen 12.345 dorthin.", "Rund 13 000 kamen.", ["number_not_found"]),
        ("On June 9 voters chose him over two rivals.", "On June 7 voters chose him.", ["number_not_found"]), ("On June 9 voters chose him over seven rivals.", "On June 7 voters chose him.", ["number_unclear"]), ("Twenty-five patients were enrolled in March.", "In March 25 patients were enrolled.", ["number_unclear"]),
        ("In March twelve of them left.", "In March 12 of them left.", ["number_unclear"]), ("Twelve Americans died in March.", "In March 12 Americans died.", ["number_unclear"]), ("Ten Americans died in March.", "In March 12 Americans died.", ["number_not_found"]), ("It rose from 5 to 7 million there.", "The 5-to-7-million plan.", []), ("The 5-to-7-billion plan failed.", "The 5-to-7-million plan.", ["number_not_found"]), ("It was a 5-million-to-7-million plan.", "A 5-million-to-9-million plan.", ["number_not_found"]), ("It was a 5-million-to-7-million plan.", "A 5-million-to-7-million plan.", []),
        ("It closed in MID-2020 there.", "It closed MID-2021.", ["number_not_found"]), ("It closed in mid-2021 there.", "It closed MID-2021.", []),
    ],
)  # fmt: skip
def test_what_a_letter_a_short_year_a_word_or_a_blank_may_stand_for(text, claimed, expected):
    assert one(text, claimed, text) == expected


@pytest.mark.parametrize(
    "text, quoted, cut",
    [
        ("Sales rose by 5% to 10% in May.", "Sales rose by 5%", True), ("It cost $5 million to $10 million.", "It cost $5 million", True), ("It cost $5 million–$10 million.", "It cost $5 million", True), ("It cost $5 million to $10 million in May.", "$10 million in May", True), ("It took them 5〜10 days.", "It took them 5", True),
        ("It took them 5～10 days.", "It took them 5", True), ("その費用は全部で5から10円だった。", "その費用は全部で5", True), ("It fell by about 5−10 points.", "It fell by about 5", True), ("It rose from 5 percent to 10 percent.", "It rose from 5 percent", True), ("El precio subió de 5 a 10 euros.", "El precio subió de 5", True),
        ("Sales rose by 5% to 412 million.", "Sales rose by 5%", False), ("Rose by 5% to 412 million in May.", "412 million in May", False), ("It was cut in 2005. A 42-percent cut came.", "It was cut in 2005.", False), ("In all it fell in 2005 a 42-percent cut.", "In all it fell in 2005", False), ("The north had 5 and 10 left.", "The north had 5", False),
        ("In 2005 a 42 percent cut was made.", "42 percent cut was made", False), ("In all it fell in 2005 a 42 percent cut.", "In all it fell in 2005", False), ("Los precios de 2005 a 2010 subieron.", "Los precios de 2005", True),
    ],
)  # fmt: skip
def test_a_quote_that_ends_inside_a_range_is_seen(text, quoted, cut):
    assert ("quote_may_cut_number" in one(text, "It rose.", quoted)) is cut


@pytest.mark.parametrize(
    "text, quoted, denied",
    [
        ("Los precios en mayo no subieron.", "Los precios en mayo", True), ("El nuevo tratamiento no tuvo efecto.", "El nuevo tratamiento", True), ("El nuevo fármaco no redujo nada.", "El nuevo fármaco", True), ("The vaccine causes no harm.", "The vaccine causes", True),
        ("Please see the rule No. 5 there.", "Please see the rule", False), ("Please see the rule no. 5 there.", "Please see the rule", False), ("The answer was no.", "The answer was", False), ("In all it costs no more than ten.", "In all it costs", False), ("Los precios en mayo no sólo subieron.", "Los precios en mayo", False),
        ("La reforma sube las pensiones, no los sueldos.", "La reforma sube las pensiones", False), ("La norma afecta a los coches, no las motos.", "La norma afecta a los coches", False), ("La cifra oficial es de mayo, no es de junio.", "La cifra oficial es de mayo", False), ("La norma afecta a los coches no lo dice.", "La norma afecta a los coches", True),
        ("A taxa subiu 5% no ano passado.", "A taxa subiu 5%", False), ("A taxa subiu muito no final de maio.", "A taxa subiu muito", False), ("A taxa subiu muito no primeiro mês.", "A taxa subiu muito", False), ("The board has made no final decision.", "The board has made", True), ("The state has set no total ban.", "The state has set", True),
    ],
)  # fmt: skip
def test_no_as_the_next_word_denies_a_quote(text, quoted, denied):
    assert ("quote_stops_before_negation" in one(text, "It rose.", quoted)) is denied


@pytest.mark.parametrize(
    "text, listed",
    [
        ("Drei Menschen starben.", True), ("Trois personnes sont mortes.", True), ("Murieron tres personas.", True), ("Погибли три человека.", True), ("三人が死亡した。", True), ("Three people died.", True),
        ("A man died.", False), ("Es war ein Mann.", False), ("He once left in Sept. of that year.", False), ("Es waren nur wenige.", False), ("統一された。", False),
    ],
)  # fmt: skip
def test_small_numbers_in_words_are_named_as_not_checked(text, listed):
    checked = check([source("s", "x y")], claim(text, quote("s", "x y")))[0]
    assert ("numbers_in_words" in checked["not_checked"]) is listed


def test_the_same_quote_given_twice_is_one_place():
    here = quote("s", "It was 58 here.")
    again = [quote("s", "It was 58 here.", {"text_index": index, "start": 0, "end": 15}) for index in (0, 1)]
    assert codes(check([source("s", "It was 58 here.")], claim("It is 116 then.", here, here))[0]) == ["number_not_found"]
    for sources, quotes in (([source("s", "It was 58 here.", "It was 58 here.")], again), ([source("s", "It was 58 here."), source("t", "It was 58 here.")], [here, quote("t", "It was 58 here.")])):
        assert "number_looks_computed" in codes(check(sources, claim("It is 116 then.", *quotes))[0])


@pytest.mark.parametrize(
    "text, claimed, expected",
    [
        ("AUM: 4.21B (USD) in all.", "It has $4.2B.", ["number_unclear"]), ("| Raised ($) | 4.91m |", "It raised $4.9m.", ["number_unclear"]), ("It cost 4.91m US dollars.", "It cost $4.9m.", ["number_unclear"]), ('{"raised_usd": "4.91M"}', "It raised $4.9M.", ["number_unclear"]), ("It cost $4.91m in all.", "It cost 4.9m.", ["number_unclear"]),
        ("| Revenue ($m) | 412.3 |", "Revenue was $412m.", ["number_unclear"]), ("| Revenue ($m) | 413.3 |", "Revenue was $412m.", ["number_not_found"]), ("It lost -$4.91m in all.", "It lost 4.9m.", ["number_unclear"]), ("It cost $4.91bn in all.", "It cost $4.9m.", ["number_not_found"]), ("It cost 5.02M in all.", "It cost $4.9M.", ["number_not_found"]),
        ("It has 4.91M users.", "It has 4.9 million users.", ["number_unclear"]), ("| Raised ($) | 4.91M |", "It raised $4.9 million.", ["number_unclear"]), ("It has 4.91 million users.", "It has 4.9M users.", ["number_unclear"]), ("It has 4.91B users.", "It has 4.9 million users.", ["number_not_found"]),
        # rounded to tens or hundreds, with a scale as without one
        ("It earned $848m.", "It earned about $850m.", ["number_rounded"]), ("It was $118k.", "About $120k.", ["number_rounded"]), ("It was €1,480 million.", "About €1,500 million.", ["number_rounded"]),
        ("848 million people.", "850 million people.", ["number_rounded"]), ("806 million people.", "850 million people.", ["number_not_found"]), ("848 million people.", "853 million people.", ["number_not_found"]),
        ("Es waren 848 TEUR.", "Rund 850 TEUR.", ["number_rounded"]), ("2.48 million people.", "2.50 million people.", ["number_not_found"]),
        ("It sold $2.475 billion of notes at 4.5%.", "It sold $2.500 billion of notes at 4.5%.", ["number_not_found"]), ("It sold $2.4996 billion of notes at 4.5%.", "It sold $2.500 billion of notes at 4.5%.", ["number_rounded"]),
        ("It sold $2.475 billion at 4.5%.", "It sold $2.500 billion.", ["number_not_found"]), ("Es kostet 2.475 Mio. Euro.", "Es kostet 2.500 Mio. Euro.", ["number_unclear"]),
        ("Es waren 850.000 Euro.", "Es waren 850 T€.", ["number_unclear"]), ("Es waren 850 T EUR.", "Es waren 850.000 Euro.", ["number_unclear"]), ("Es waren 850 TEUR.", "Es waren 850.000 Euro.", ["number_unclear"]), ("Es waren 850 T€.", "Es waren 851.000 Euro.", ["number_not_found"]), ("It is $1.2 trillion.", "It is $1.2T.", []),
        ("The boom came in the mid-90s.", "The mid-1990s boom.", ["number_unclear"]), ("The boom came in the late '90s.", "The late 1990s boom.", ["number_unclear"]), ("The boom came in the mid-90s.", "The mid-1980s boom.", ["number_not_found"]), ("Es kam in den 90er Jahren.", "Es kam in den 1990er Jahren.", ["number_unclear"]),
        ("Es öffnete am 3.5.98 dort.", "Es öffnete 1998.", ["number_unclear"]),
    ],
)  # fmt: skip
def test_a_letter_is_read_alike_where_only_one_text_has_the_currency(text, claimed, expected):
    assert one(text, claimed, text) == expected


def test_a_calculation_takes_the_scale_from_the_head_of_a_table():
    table = "| | Revenue ($m) | | North | 4.91 | | South | 2.31 |"
    given = calculation("$7.22m", "a + b", a="4.91", b="2.31")
    assert one(table, "Together $7.22m.", table, calculations=[given]) == ["number_unclear"]
    given = calculation("$7.32m", "a + b", a="4.91", b="2.31")
    assert "calculation_wrong" in one(table, "Together $7.32m.", table, calculations=[given])


def test_no_text_raises():
    chosen = random.Random(5)  # noqa: S311 - a fixed order
    pieces = "0 1 2 5 12 58 200 000 1,200 1.200 12,345 1.5 1958 ½ ⅓ ½3 1/3 25/12/26 12.03.58 8:30 １２ ２ ３．５ ² ⁻¹ ^2 ×10 - – − + ＋ － 〜 / : . , ' ( ) [ ] $ € EUR USD % ％ percent pp k m bn t 万 億 兆 円 から 年 kg h Uhr T T€ TEUR 90s mid-90s 1990s 3.5.98 9e998 1e999 million Million- -prozentig to and between of no nicht two zwölf zweihundert half March mid- '90s".split()  # fmt: skip
    blanks = ["", "", "", " ", " ", "\n", "\u00a0", "\u202f", "\u3000"]
    texts = ["２ 1/3 ½3"]
    for _ in range(1500):
        text = "".join(chosen.choice(pieces) + chosen.choice(blanks) for _ in range(chosen.randrange(1, 14))).strip()
        texts.append(text)
    for text, other in itertools.pairwise(texts):
        for number in C.read_numbers(text):
            assert text[number.start : number.end] == number.text, text
        check([source("s", other)], claim(text, quote("s", other[chosen.randrange(len(other)) :].strip() or "x")))
        statement = {"id": "a", "text": text, "source_ids": ["s"]}
        answer("check_numbers", request("check_numbers", [source("s", other)], statements=[statement]))
