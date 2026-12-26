"""Numbers are read as a text writes them, and a number of a claim matches one of its evidence only for certain."""

from __future__ import annotations

import random
import re
import time
from decimal import Decimal
from pathlib import Path

import pytest

from tests._script_loader import load_isolated_module_uncached

SCRIPTS = Path(__file__).resolve().parents[1] / "workspace-template" / "scripts"
N = load_isolated_module_uncached("_core_numbers_under_test", SCRIPTS / "_core_numbers.py")


def read(text):
    return [(number.text, number.kind, number.value) for number in N.read_numbers(text)]


def one(text):
    numbers = N.read_numbers(text)
    assert len(numbers) == 1, numbers
    return numbers[0]


def relation(claim, evidence):
    """The relation of the first number of a claim to the numbers of a text, with the words that show it."""
    found = N.NumberIndex(evidence).relation(N.read_numbers(claim)[0])
    return {found[0]: evidence[slice(*found[1])]} if found else {}


@pytest.mark.parametrize(
    "text, value",
    [
        ("24", "24"), ("-2.4", "-2.4"), ("−2.4", "-2.4"), ("+7", "7"), (".05", "0.05"), ("3.0", "3"), ("3,5", "3.5"),
        ("1,200", "1200"), ("1.234.567", "1234567"), ("1,234.56", "1234.56"), ("1.234,56", "1234.56"),
        ("1\u202f200", "1200"), ("1'200", "1200"), ("1.234", "1.234"), ("1,234", "1234"), ("0,125", "0.125"),
        ("2.4 million", "2400000"), ("2,4 млн", "2400000"), ("5 тысяч", "5000"), ("٣٫٥", "3.5"), ("5kg", "5"), ("21st", "21"),
    ],
)  # fmt: skip
def test_a_number_is_read_with_its_sign_and_scale(text, value):
    number = one(text)
    assert (number.kind, number.value, number.firm) == ("number", Decimal(value), True)


@pytest.mark.parametrize("text", ["12%", "12 %", "12 percent", "12 per cent", "12 процентов"])
def test_a_percentage_is_a_kind_of_its_own(text):
    assert read(text) == [(text, "percent", 12)]


def test_percentage_points_are_no_percentage():
    assert read("2.4 percentage points") == [("2.4 percentage points", "points", Decimal("2.4"))]


@pytest.mark.parametrize(
    "text, others",
    [
        ("1.234", ["1234"]),
        ("1,234", ["1.234"]),
        ("2.4 m", ["2400000"]),
        ("10²", ["100"]),
        ("2.4 million", ["2.4"]),
        ("24", []),
    ],
)
def test_other_readings_stay_open(text, others):
    assert one(text).others == tuple(map(Decimal, others))


def test_other_numbers_of_a_text_settle_the_decimal_sign():
    assert read("1.234 and 0,5")[0] == ("1.234", "number", 1234)
    assert read("1,234 and 0.5")[0] == ("1,234", "number", 1234)
    assert read("1.234 and 0.5")[0] == ("1.234", "number", Decimal("1.234"))
    assert read("1.234 and 0.5 and 0,5")[0] == ("1.234", "number", Decimal("1.234"))
    assert not any(number.others for number in N.read_numbers("1.234 and 0.5"))


@pytest.mark.parametrize(
    "text, value",
    [
        ("25 December 2026", (2026, 12, 25)), ("25th of December, 2026", (2026, 12, 25)), ("Dec 25, 2026", (2026, 12, 25)),
        ("25 декабря 2026", (2026, 12, 25)), ("2026-12-25", (2026, 12, 25)), ("2026/12/25", (2026, 12, 25)),
        ("25.12.2026", (2026, 12, 25)), ("25.12.26", (2026, 12, 25)), ("May 2020", (2020, 5, None)),
        ("25 December", (None, 12, 25)), ("12/25/2026", (2026, 12, 25)),
    ],
)  # fmt: skip
def test_a_date_is_read_in_every_form(text, value):
    number = one(text)
    assert (number.kind, number.value, number.others, number.text) == ("date", value, (), text)


def test_a_date_with_two_readings_keeps_both():
    number = one("03/04/2026")
    assert (number.value, number.others) == ((2026, 4, 3), ((2026, 3, 4),))


@pytest.mark.parametrize(
    "text",
    [
        "32.12.2026", "2026-13-25", "2026-12-32", "2026-0-5", "25:12", "99:99", "13:30 pm", "0:30 am", "12:60", "0 of May", "10:15:61",
        "123:45", "x10:15", "_10:15", "1.10:15", "x2026-12-25", "2026-12-25x", "2026-12-25-1", "2026-12-25_", "2026-12-251",
        "25.12.2026x", "x25.12.2026", "25.12.26.1", "125.12.26", "25.12.261", "5/12/2026/1", "1/5/12/2026", "25-12-2026", "2026.12.25",
        "XMay 5", "Mayor 5",
    ],
)  # fmt: skip
def test_what_no_calendar_or_clock_has_is_no_date_or_time(text):
    assert all(number.kind == "number" for number in N.read_numbers(text))


@pytest.mark.parametrize(
    "text, expected",
    [
        ("at 10:15 May 2020", [("10:15", "time"), ("May 2020", "date")]),
        ("25.12.2026 May 2020", [("25.12.2026", "date"), ("May 2020", "date")]),
        ("May 24 10:13", [("May 24", "date"), ("10:13", "time")]),
        ("32 May 2020", [("32", "number"), ("May 2020", "date")]),
        ("0 May 31, 2020", [("0", "number"), ("May 31, 2020", "date")]),
        ("May 32 1 May", [("32", "number"), ("1 May", "date")]),
        ("20-25 May 2020", [("20", "number"), ("25 May 2020", "date")]),
        ("Due:25 December", [("25 December", "date")]),
        ("24:00 or 23:59:60", [("24:00", "time"), ("23:59:60", "time")]),
    ],
)
def test_dates_and_times_stand_beside_each_other(text, expected):
    assert [(found, kind) for found, kind, _ in read(text)] == expected


@pytest.mark.parametrize(
    "text, value",
    [("14:30", (14, 30, None)), ("2:30 pm", (14, 30, None)), ("12:05 a.m.", (0, 5, None)), ("09:15:04", (9, 15, 4))],
)
def test_a_time_is_read_with_its_half_of_the_day(text, value):
    assert (one(text).kind, one(text).value) == ("time", value)


def test_a_time_stamp_is_a_date_and_a_time():
    assert read("2026-12-25T09:15:00Z") == [("2026-12-25", "date", (2026, 12, 25)), ("09:15:00", "time", (9, 15, 0))]


@pytest.mark.parametrize(
    "text", ["GPT-4", "H2O", "dom1", "v1.2.3", "3.14.7", "4f3a", "PO-2101", "https://example.org/5", "1" * 29]
)
def test_digits_in_names_and_addresses_are_no_numbers(text):
    assert read(text) == []
    assert N.has_names_with_digits(text)


@pytest.mark.parametrize("text", ["1. Add\n2) Cut\n## 3. Goal\n## 4 Next", "plain words", "24 and 2026-12-25 at 14:30"])
def test_markers_words_and_numbers_are_no_names(text):
    assert not N.has_names_with_digits(text)


def test_the_markers_of_lists_and_headings_are_no_numbers():
    assert read("1. Add 5\n2) Cut 6\n## 3. Goal 7") == [("5", "number", 5), ("6", "number", 6), ("7", "number", 7)]


def test_the_fields_of_a_row_are_numbers_of_their_own():
    assert read("INV,5,120,USD") == [("5", "number", 5), ("120", "number", 120)]
    assert read("10,20,30") == [("10", "number", 10), ("20", "number", 20), ("30", "number", 30)]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("x,5,120\n", ["5", "120"]),
        ("5,120,x", ["5", "120"]),
        ("5,120, and", ["5,120"]),
        ("5,120,", ["5,120"]),
        ("(5,120)", ["5,120"]),
        ("1234,567", ["1234,567"]),
        ("9" * 28, ["9" * 28]),
    ],
)
def test_commas_separate_fields_only_beside_other_fields(text, expected):
    assert [number.text for number in N.read_numbers(text)] == expected


@pytest.mark.parametrize(
    "text, values",
    [
        ("1,234.5", ["1234.5"]), ("1.234,5", ["1234.5"]), ("12,34.5", ["12", "34.5"]), ("1,234.567.890", ["1", "234567890"]),
        ("1234,567", ["1234.567"]), ("0,123", ["0.123"]), ("0.123.456", []), ("1.234.567", ["1234567"]), ("1.234.56", []),
        (",5,120", ["5", "120"]), ("5,120,USD", ["5", "120"]), ("5,120, and", ["5120"]), ("5,120", ["5120"]), ("5,120]", ["5", "120"]), ("5,120] and", ["5", "120"]),
    ],
)  # fmt: skip
def test_signs_between_digits_group_or_separate_them(text, values):
    assert [str(number.value) for number in N.read_numbers(text)] == values


def test_a_number_ends_where_what_belongs_to_it_ends():
    found = [words for words, _, _ in read("12 percent of 2.4 million cars, 5 процентов за 3 дня")]
    assert found == ["12 percent", "2.4 million", "5 процентов", "3"]
    assert one("10¹²").others == (Decimal(10) ** 12,)
    assert [one(text).places for text in ("1.234", "1,234", "3,5", "2.40")] == [3, 0, 1, 2]


def test_a_range_holds_two_numbers():
    assert read("5-10 or 2019–2020") == [
        ("5", "number", 5),
        ("10", "number", 10),
        ("2019", "number", 2019),
        ("2020", "number", 2020),
    ]


@pytest.mark.parametrize(
    "claim, evidence, expected",
    [
        ("24", "2.4 seconds", {}),
        ("1,200 users", "1200 users", {"same": "1200"}),
        (".05", "0.050", {"same": "0.050"}),
        ("2 of 3", "x1 a2 2", {"same": "2"}),
        ("2.4 million", "2,400,000 rows", {"same": "2,400,000"}),
        ("about 12", "12.4 degrees", {"rounded": "12.4"}),
        ("1,000 users", "1,049 users", {"rounded": "1,049"}),
        ("2 million", "2,049,113 rows", {"rounded": "2,049,113"}),
        ("1,000 users", "1,400 users", {}),
        ("2.4", "2.49", {}),
        ("0%", "0.4%", {"unclear": "0.4%"}),
        ("100%", "99.5%", {"unclear": "99.5%"}),
        ("99%", "99.4%", {"rounded": "99.4%"}),
        ("12%", "12 patients", {"unclear": "12"}),
        ("12%", "a share of 0.12", {"unclear": "0.12"}),
        ("2.4", "-2.4", {"unclear": "-2.4"}),
        ("1,234 or so", "1.234", {"unclear": "1.234"}),
        ("2,400,000", "2.4 m", {"unclear": "2.4"}),
        ("25 December 2026", "on 2026-12-25", {"same": "2026-12-25"}),
        ("December 2026", "on 25 Dec 2026", {"same": "25 Dec 2026"}),
        ("25 December 2026", "in Dec 2026", {"unclear": "Dec 2026"}),
        ("24 December 2026", "on 2026-12-25", {}),
        ("3 April 2026", "on 03/04/2026", {"unclear": "03/04/2026"}),
        ("03/04/2026", "on 03/04/2026", {"same": "03/04/2026"}),
        ("25 December 2026", "am 25. Dezember 2026", {"unclear": "25. Dezember 2026"}),
        ("25 December", "am 25. Dezember", {"unclear": "25"}),
        ("in 2026", "on 25 December 2026", {"same": "2026"}),
        ("the 25th", "on 25 December 2026", {"unclear": "25 December 2026"}),
        ("09:15", "at 09:15:42", {"same": "09:15:42"}),
        ("09:15:42", "at 09:15", {}),
        ("120", "INV,5,120,USD", {"same": "120"}),
        ("5", "10,5,120", {"same": "5"}),
        ("5", "https://example.org/5", {"named": "5"}),
        ("8080", "http://localhost:8080/", {"named": "8080"}),
        ("7", "GPT-7", {"named": "7"}),
        ("17", "v17", {"named": "17"}),
        ("3.14", "3.14.7", {"named": "3.14"}),
        ("14.7", "3.14.7", {}),
        ("3", "3.14.7", {"named": "3"}),
        ("81", "The score fell to\n81. Then it rose", {"named": "81"}),
        ("24", "## 24 customers left", {"named": "24"}),
        ("24", "GPT-24 has 24 layers", {"same": "24"}),
        ("24%", "GPT-24", {}),
        ("85", '"url":"http://a.b/c","count":85', {"same": "85"}),
        ("200", '"durations":[100,200,300]', {"same": "200"}),
        ("200", "100,200,300", {"unclear": "100,200,300"}),
        ("24", "客は24人でした", {"same": "24"}),
        ("24", "النتيجة ٢٤ ريال", {"same": "٢٤"}),
        ("1.5e-3", "1.5e-5", {}),
        ("1.5e-3", "0.0015", {"same": "0.0015"}),
        ("0.0015", "1.5e-3", {"same": "1.5e-3"}),
        ("1500", "1.5e3", {"same": "1.5e3"}),
        ("1.5M", "1.5B", {"unclear": "1.5"}),
        ("1.5M", "1.5M", {"same": "1.5"}),
        ("1.5M", "1.5", {"unclear": "1.5"}),
        ("10²", "10³", {"unclear": "10³"}),
        ("10²", "10²", {"same": "10²"}),
        ("10²", "100", {"unclear": "100"}),
        ("3 million", "2.6 million", {"rounded": "2.6 million"}),
        ("3 million", "2.4 million", {}),
        ("0.5%", "5‰", {"same": "5‰"}),
        ("5‰", "5%", {}),
        ("999999999999999999999999999.9", "1000000000000000000000000000", {}),
        ("12,345", "12,340", {}),
        ("1e999", "1e999", {"same": "1e999"}),
        ("9e998", "1e999", {}),
        ("7000", "5 thouſand", {}),
        ("5,120", "INV,5,120,USD", {"named": "5,120"}),
        ("1.2340", "1,234 and 1.5", {}),
        ("1,200,300", "1,200,300.4", {"rounded": "1,200,300.4"}),
        ("1,234 or 1.5", "1,234.4", {"rounded": "1,234.4"}),
        ("1.234 or 1.5", "1.2344", {"rounded": "1.2344"}),
        ("1200", "1249", {"rounded": "1249"}),
        ("1200", "1251", {}),
        ("1200", "1150", {"rounded": "1150"}),
        ("1200", "1149", {}),
        ("5.4", "on 5 May 2026", {}),
        ("3147", "3.14.7", {}),
        ("25 December", "25 % of it", {}),
        ("1.2340", "1,234 and 1.5 and 2,5", {"unclear": "1,234"}),
        ("1.2340", "1,234 and 2,5", {"same": "1,234"}),
        ("5,120", "INV,5,120,USD and 5,120", {"same": "5,120"}),
        ("1,200", '"sizes":[1,200],"n":2', {"named": "1,200"}),
        ("5", "INV,-5,120,USD", {"unclear": "-5"}),
        ("-5", "INV,-5,120,USD", {"same": "-5"}),
        ("5", "x -5,6,7 y", {"unclear": "-5"}),
        ("7", "x -5,6,7 y", {"same": "7"}),
        ("12", "120x80 pixels", {}),
        ("1.2", "1,200m2 of it", {}),
        ("2", "24h7", {}),
        ("24", "24h", {"same": "24"}),
        ("1.5e-3", "1.5e-5s", {}),
        ("1.5e-5", "1.5e-5s", {"same": "1.5e-5"}),
        ("1.5", "1.5e-1234", {"named": "1.5"}),
        ("10⁻³", "10⁻⁵", {"unclear": "10⁻⁵"}),
        ("10⁻³", "10⁻³", {"same": "10⁻³"}),
        ("10⁻³", "0.001", {"unclear": "0.001"}),
        ("0.001", "10⁻³", {"unclear": "10⁻³"}),
        ("10² m", "10³ m", {"unclear": "10³"}),
        ("1.5E−3", "1.5E−5", {}),
        ("1.5E−3", "1.5e-3", {"same": "1.5e-3"}),
        ("1.5", "1.5E−1234", {"named": "1.5"}),
        ("3千元", "3百元", {"unclear": "3"}),
        ("1,200", '"sizes":[1,200], cost 1,200 million', {"unclear": "1,200 million"}),
        ("1,200", '"sizes":[1,200], cost 1,200 users', {"same": "1,200"}),
        ("100", "100.5 " * 40 + "100,", {"same": "100"}),
        ("5%", "15% " * 20 + "5%,3%", {"same": "5%"}),
        ("10² m", "10² m", {"same": "10²"}),
        ("25", "5² cells", {"unclear": "5²"}),
        ("3½", "3¼", {"unclear": "3¼"}),
        ("10^6", "10⁶", {"same": "10⁶"}),
        ("10^{-3}", "10⁻³", {"same": "10⁻³"}),
        ("10^6", "10^5", {"unclear": "10^5"}),
        ("10^6", "1000000", {"unclear": "1000000"}),
        ("10", "10^6", {"unclear": "10^6"}),
        ("10", "10^n", {"named": "10"}),
        ("10", "10^2026", {"named": "10"}),
        ("3½", "3½", {"same": "3½"}),
        ("3.5", "3½", {"unclear": "3½"}),
        ("5 m", "5M", {"unclear": "5"}),
        ("5k", "5 K", {"same": "5"}),
        ("24万", "24亿元", {"unclear": "24"}),
        ("24万", "24万元", {"same": "24"}),
        ("240000", "24万元", {"unclear": "24"}),
        ("2,4 Mio.", "2,4 Mrd.", {"unclear": "2,4"}),
        ("14", "13,7 Sekunden und 1.5 Meter", {"rounded": "13,7"}),
        ("1000", "on 5 May 1003", {}),
        ("1000", "953", {"rounded": "953"}),
        ("1000", "950", {}),
        ("-1000", "-1,049", {"rounded": "-1,049"}),
        ("1000", "-1,049", {}),
        ("1.5 k", "1.49", {"unclear": "1.49"}),
        ("1.5 k", "1.49 k", {"rounded": "1.49"}),
        ("2", "2.5", {"rounded": "2.5"}),
        ("3", "2.5", {"rounded": "2.5"}),
        ("2", "1.5", {"rounded": "1.5"}),
        ("1", "1.5", {}),
        ("0 errors", "0 or 5", {"same": "0"}),
        ("3 parts", "3,5", {"unclear": "3,5"}),
        ("25%", "on 25 December 2026", {}),
        ("2026%", "on 25 December 2026", {"unclear": "2026"}),
        ("the 31st", "on 31 December", {"unclear": "31 December"}),
        ("the 1st", "on 1 December", {"unclear": "1 December"}),
        ("2 million", "2.04 million", {"rounded": "2.04 million"}),
        ("1200", "1.234,5 und 0,5", {"rounded": "1.234,5"}),
        ("1000", "1,052 users", {"rounded": "1,052"}),
        ("1000", "1,053 users", {}),
        ("-2.4", "x -2.4", {"same": "-2.4"}),
        ("1", "x1 " * 300 + "1", {"same": "1"}),
        ("-1", "1 " * 300 + "-1", {"same": "-1"}),
    ],
)
def test_a_number_matches_only_for_certain(claim, evidence, expected):
    assert relation(claim, evidence) == expected


@pytest.mark.parametrize("claim", ["15 notes", "10 notes", "4 notes", "12 notes"])
def test_the_parts_of_a_time_stamp_confirm_no_count(claim):
    assert relation(claim, "2026-12-25 10:15:04 credit notes netted: 8") == {}


def test_digits_grouped_by_a_plain_blank_are_never_certain():
    for claim in ("1200 roubles", "200 roubles"):
        assert relation(claim, "1 200 рублей") == {"unclear": "1 200"}
    assert relation("1 200 roubles", "1 200 рублей") == {"same": "1 200"}
    assert relation("1200 roubles", "1\u202f200 рублей") == {"same": "1\u202f200"}


def test_the_first_place_in_a_text_is_given():
    text = "x12 then 12 % then 12.4 then -12 then 12 and 12"
    assert N.NumberIndex(text).relation(one("12")) == ("same", (text.index("12 and"), text.index("12 and") + 2))
    assert N.NumberIndex("-12 % or 12 % now").relation(one("12")) == ("unclear", (0, 5))


def test_a_number_word_is_found_as_a_whole_word():
    text = "Threefold gains, two_x, then Two, then THREE"
    assert N.NumberIndex("atwo, two").relation(one("2")) == ("same", (6, 9))
    assert N.NumberIndex("see atwo, two").relation(one("2")) == ("same", (10, 13))
    assert N.NumberIndex("Two bn or two bn").relation(one("2")) == ("unclear", (0, 3))
    assert N.NumberIndex("two").relation(one("2")) == ("same", (0, 3))
    assert N.NumberIndex(text).relation(one("2")) == ("same", (29, 32))
    assert N.NumberIndex(text).relation(one("3")) == ("same", (39, 44))
    assert N.NumberIndex(text).relation(one("4")) is None
    assert N.NumberIndex(text).relation(one("2.5")) is None
    assert N.NumberIndex("two or 2").relation(one("2")) == ("same", (7, 8))
    assert N.NumberIndex("Two, two").relation(one("2")) == ("same", (0, 3))
    assert N.NumberIndex("two, or 2.4").relation(one("2")) == ("same", (0, 3))


@pytest.mark.parametrize(
    "text",
    [
        "twenty-two", "twenty two", "twenty–two", "twenty‑two", "two hundred", "two million", "two percent", "two per cent", "two-thirds",
        "two thirds", "two fourths", "two sixths", "two and a half", "two and three quarters", "one hundred and two", "a thousand two", "two point five",
        "five point two", "two percentage points", "minus two", "negative two", "two dozen", "two %",
    ],
)  # fmt: skip
def test_a_part_of_a_longer_number_is_no_number_word(text):
    assert relation("2", f"It was {text} of them") == {}
    assert relation("2", f"It was {text} of them, and two") == {"same": "two"}


@pytest.mark.parametrize(
    "text", ["two bn", "two B", "two 万", "two halves", "two quarters", "five two", "two five", "two third"]
)
def test_what_may_be_a_longer_number_is_unclear(text):
    assert relation("2", f"It was {text} of them") == {"unclear": "two"}
    assert relation("2", f"It was {text} of them, or 2.4") == {"rounded": "2.4"}


@pytest.mark.parametrize(
    "claim, text",
    [
        ("50", "In the last quarter fifty customers left"),
        ("20", "At that point twenty people left"),
        ("20", "In the first half twenty goals fell"),
        ("20", "In 2019 twenty people left"),
        ("2", "between one and two weeks"),
        ("2", "two or three weeks"),
        ("3", "two or three weeks"),
        ("2", "the two point guards"),
        ("20", "twenty-odd people"),
        ("100", "a hundred people"),
        ("100", "between one hundred and two hundred people"),
        ("100", "One hundred people"),
        ("100", "exactly One Hundred people"),
    ],
)
def test_a_number_word_counts_like_its_digits(claim, text):
    assert list(relation(claim, text)) == ["same"]


@pytest.mark.parametrize(
    "text, expected",
    [("several hundred", None), ("a few hundred", None), ("hundred", None), ("two hundred", None), ("twenty-one hundred", None), ("one hundred thousand", None), ("a hundred and one", None), ("a hundred twenty", None), ("half a hundred", "unclear"), ("a quarter of a hundred", "unclear")],
)  # fmt: skip
def test_a_rough_hundred_is_no_number(text, expected):
    assert next(iter(relation("100", f"It was {text} of them")), None) == expected


@pytest.mark.parametrize(
    "text, claim, shown",
    [
        ("15,120 then INV,5,120,USD", "5", (16, 17)),
        ("15,120 then INV,5,120,USD", "120", (18, 21)),
        ("5,1200 then INV,-5,120,USD", "-5", (16, 18)),
        ("5,120 then INV,5,120,USD", "5", (15, 16)),
        ("x 1'200 then 200", "200", (13, 16)),
        ("x 10^2 then 2", "2", (12, 13)),
        ("GPT-4 then 4", "4", (11, 12)),
        ("9 on 5 May 2026", "2026", (11, 15)),
        ("110,20,30 then 10,20,30", "10", (15, 17)),
        ("10,20,301 then 10,20,30", "30", (21, 23)),
        ("x12" + " " * 40 + "12", "12", (43, 45)),
    ],
)
def test_the_place_shown_is_where_the_number_stands(text, claim, shown):
    assert N.NumberIndex(text).relation(one(claim)) == ("same", shown)


@pytest.mark.parametrize(
    "claim, evidence, expected",
    [
        ("2026", "25.12.2026", "same"),
        ("25", "25.12.2026", "unclear"),
        ("12", "25.12.2026", None),
        ("2026 %", "25.12.2026", None),
        ("25.12.2026", "2026", None),
        ("10", "10:15", None),
        ("10:15", "10:15:04", "same"),
        ("10:15:04", "10:15:04", "same"),
        ("10:15:04", "10:15", None),
        ("10:15:04", "10:15:05", None),
        ("10:15", "10:16", None),
        ("10:15", "11:15", None),
        ("10:15", "10", None),
        ("1200", "1 200", "unclear"),
        ("1 200", "1200", "unclear"),
        ("1 200", "1 200", "same"),
        ("1 200", "1\u202f200", "same"),
    ],
)
def test_numbers_dates_and_times_are_compared_by_what_they_share(claim, evidence, expected):
    assert N.compare_numbers(one(claim), one(evidence)) == expected


@pytest.mark.parametrize(
    "text, kinds",
    [
        ("24:00", ["time"]), ("24:59", ["time"]), ("25:00", []), ("10:60", []), ("10:59", ["time"]), ("10:15:60", ["time"]), ("10:15:61", []),
        ("0:05", ["time"]), ("1:05 am", ["time"]), ("12:05 am", ["time"]), ("13:05 am", []), ("0:05 am", []), ("100:05", []),
        ("x10:15", []), ("_10:15", []), ("2026-12-25T10:15", ["date", "time"]), ("xT10:15", []), ("a:10:15", []), ("1.10:15", []),
        ("1.1.2026", ["date"]), ("31.12.2026", ["date"]), ("32.12.2026", []), ("0.12.2026", []), ("31.13.2026", []), ("31.0.2026", []),
        ("1.12.2026_", []), ("1/12/2026/", []), ("1.12.2026x", []), ("x1.12.2026", []), ("_1.12.2026", []), (".1.12.2026", []),
        ("01.12.26", ["date"]), ("1.12.26", []), ("01.12.26.1", []), ("01.12.26.", ["date"]), ("2026-12-25-1", []), ("2026-12-251", []),
        ("2026/12/25", ["date"]), ("2026.12.25", []), ("1-12-2026", []), ("012:05", []), ("see x10:15", []), ("see x_10:15", []), ("see x1.12.2026", []), ("see x_1.12.2026", []),
        ("see .1.12.2026", []), ("2026-12-25x and", []), ("1.12.2026x and", []), ("1/12/2026/ and", []), ("01.12.26x and", []),
        ("see XMay 5", []), ("see x_May 5", []), ("May 1", ["date"]), ("May 0", []), ("1 May", ["date"]), ("0 May", []),
    ],
)  # fmt: skip
def test_dates_and_times_end_where_a_calendar_and_a_clock_end(text, kinds):
    assert [number.kind for number in N.read_numbers(text) if number.kind in ("date", "time")] == kinds


def test_a_number_behind_many_longer_ones_is_shown_at_its_own_place():
    text = "15% " * 20 + "5%,3%"
    assert N.NumberIndex(text).relation(one("5%")) == ("same", (80, 82))


@pytest.mark.parametrize("claim", ["2M", "2½", "2 m", "2²"])
def test_a_number_word_never_confirms_what_stands_behind_a_number(claim):
    assert relation(claim, "It was two at the most") == {"unclear": "two"}
    assert relation(claim, "It was two bn at the most") == {"unclear": "two"}
    assert relation(claim, "It was twenty-two at the most") == {}


def test_a_number_word_is_no_percentage():
    assert relation("2 %", "It was two of them") == {}


def test_the_word_one_counts_nothing():
    assert relation("1", "No one came, one by one") == {}


@pytest.mark.parametrize(
    "exact, short, places, expected",
    [
        ("2.41", "2.4", 1, True), ("2.45", "2.5", 1, True), ("2.45", "2.4", 1, True), ("2.46", "2.4", 1, False),
        ("2.4", "2.4", 1, False), ("1234", "1200", 0, True), ("1300", "1000", 0, False), ("0.4", "0", 0, True), ("0", "0.1", 1, False),
        ("1e20", "3", 0, False),
        ("1000", "950", 0, False), ("1052", "1000", 0, True), ("1053", "1000", 0, False), ("99.4", "99", 0, True), ("105", "100", 0, True),
    ],
)  # fmt: skip
def test_rounding_goes_half_up_or_half_even(exact, short, places, expected):
    assert N.rounds_to(Decimal(exact), Decimal(short), places) is expected


def test_rounding_to_whole_zeros_can_be_ruled_out():
    assert not N.rounds_to(Decimal("96.4"), Decimal(100), 0, whole_zeros=False)
    assert N.rounds_to(Decimal("99.6"), Decimal(100), 0, whole_zeros=False)


PIECES = (
    "2.4 -2.4 −5 +3 --4 1,200 1.234 1.234,56 12% 12 percent 1\u202f200 2,4 млн m ² .05 -.5 ..5 {:.2f} 10,20,30 INV,5,120,USD GPT-4 dom1"
    " v1.2.3 5-10 21st 5kg 4f3a 0 100 1049 x _7 7_ ) ( % / - : , . ' a е 数 2026-12-25 14:30 December May"
).split(" ")


def test_a_long_text_is_read_like_a_short_one():
    """An index finds its numbers with other patterns than ``read_numbers``; both have to give the same ones."""
    source = random.Random(7)  # noqa: S311
    for _ in range(4000):
        text = "".join(
            source.choice(PIECES) + source.choice(["", " ", ",", "\n"]) for _ in range(source.randrange(1, 9))
        )
        numbers = N.read_numbers(text)
        for number in numbers:
            assert text[number.start : number.end] == number.text
        index = N.NumberIndex(text)
        for number in numbers:
            assert index.has(number), (text, number)


CLOSE = [0, 1, 1.5, 2, 2.4, 9.5, 99.5, 100, 1000, 1200, 20_000, 1e6, 2.5e6]
STEPS = [0, 0, 0.001, 0.01, 0.03, 0.05, 0.0526, 0.06, -0.001, -0.01, -0.03, -0.0476, -0.05, -0.06]
AFTER = ["", "", "", "", " m", "M", "k", " million", "%", " %", "²", "½", " pp", "‰", "e3", "e-3"]


def test_an_index_finds_what_comparing_with_every_number_finds():
    """The tables of an index stand for ``compare_numbers`` with each number that the reader sees."""
    choose = random.Random(13)  # noqa: S311

    def close():
        value = choose.choice(CLOSE) * (1 + choose.choice(STEPS)) + choose.choice([0, 0, 0.5, 0.05, -0.5, 5, 50])
        grouped = "," if choose.random() < 0.25 else ""
        return f"{value:{grouped}.{choose.randrange(4)}f}{choose.choice(AFTER)}"

    seen = set()
    for turn in range(3000):
        write = close if turn % 2 else lambda: choose.choice(PIECES)
        between = ["; "] if turn % 2 else [" ", " ", ",", "\n", "; "]
        texts = ["".join(write() + choose.choice(between) for _ in range(choose.randrange(1, 9))) for _ in "ab"]
        text, claim = texts
        numbers = [number for number in N.read_numbers(text) if number.kind not in ("date", "time")]
        dates = [number for number in N.read_numbers(text) if number.kind == "date"]
        if dates:
            continue
        index = N.NumberIndex(text)
        for wanted in N.read_numbers(claim) + numbers:
            if wanted.kind in ("date", "time"):
                continue
            relations = {N.compare_numbers(wanted, number) for number in numbers}
            closest = next((name for name in ("same", "rounded", "unclear") if name in relations), None)
            found = index.relation(wanted)
            assert (found and found[0] != "named" and found[0] or None) == closest, (text, wanted)
            if closest is not None:
                shown = [number for number in N.read_numbers(text) if number.start == found[1][0]]
                assert shown and N.compare_numbers(wanted, shown[0]) == closest, (text, wanted)
            seen.add(closest)
    assert seen == {"same", "rounded", "unclear", None}


def test_an_address_ends_where_chinese_text_goes_on():
    text = "见https://e.org/a81，北方99分。见https://e.org/b82北方98分"
    assert [number.text for number in N.read_numbers(text)] == ["99", "98"]


def test_looking_a_date_up_agrees_with_comparing_every_date():
    choose = random.Random(11)  # noqa: S311

    def date():
        day, month, year = choose.randrange(1, 14), choose.choice([3, 4, 5]), choose.choice([2024, 2025, 2026])
        name = {3: "March", 4: "April", 5: "May"}[month]
        return choose.choice(
            [
                f"{day} {name} {year}",
                f"{name} {day}, {year}",
                f"{day} {name}",
                f"{name} {day}",
                f"{name} {year}",
                f"{year}-{month:02}-{day:02}",
                f"{day:02}/{month:02}/{year}",
                f"{day:02}.{month:02}.{year}",
            ]
        )

    seen = {}
    for _ in range(3000):
        text = "; ".join(date() for _ in range(choose.randrange(1, 7)))
        dates, index = N.read_numbers(text), N.NumberIndex(text)
        for _ in range(4):
            wanted = one(date())
            relations = [N.compare_numbers(wanted, other) for other in dates]
            closest = next((name for name in ("same", "unclear") if name in relations), None)
            found = index.relation(wanted)
            if closest is not None:
                first = dates[relations.index(closest)]
                assert found == (closest, (first.start, first.end)), (text, wanted)
            else:  # the day alone, with its year behind it, can still make it unclear
                assert found is None or found[0] == "unclear", (text, wanted)
            seen[closest] = seen.get(closest, 0) + 1
    assert min(seen[name] for name in ("same", "unclear", None)) > 500


@pytest.mark.parametrize(
    "piece",
    ["1", "1,", "1 ", "1.", "1:", "1/1/", "-", " ", "\n", "1 May 2020 ", "10:15:04 ", "http://1 ", "three", "٣"],
)
def test_an_awkward_text_takes_linear_time(piece):
    text = piece * (400_000 // len(piece))
    started = time.process_time()
    index = N.NumberIndex(text)
    for wanted in ("77123", "3", "5 June 2021", "11:11"):
        index.relation(one(wanted))
    # A quadratic search over 400,000 characters takes minutes.
    assert time.process_time() - started < 20


@pytest.mark.parametrize(
    "text",
    [
        " ".join(f"1.4950{index:05d} m" for index in range(30_000)),
        " ".join(f"-1.4950{index:05d}" for index in range(30_000)),
        " ".join(f"1.550000{index:05d}" for index in range(30_000)),
        ",".join(f'"a{index}":[{index},0,1.5]' for index in range(30_000)),
        ",".join(map(str, range(70_000))),
        " ".join(f"{index:,}" for index in range(10**6, 10**6 + 40_000)),
        "1.55 " * 80_000 + "1.5,",
        "twenty-four " * 40_000,
    ],
    ids=["marks", "signs", "just too large", "lists", "one row", "groups", "one place", "words"],
)
def test_many_numbers_are_looked_up_without_reading_the_text_again(text):
    started = time.process_time()
    index = N.NumberIndex(text)
    ways = [
        f"1.5{'0' * zeros}{after}" for zeros in range(20) for after in ("", " k", " %", " m", "²", "e1", "e2", " pp")
    ]
    for wanted in (*ways, *(str(number) for number in range(100_000, 100_100))):
        index.relation(one(wanted))
    # Reading every number again for each one that is looked for takes minutes.
    assert time.process_time() - started < 20


def test_the_word_lists_are_single_words_a_reader_can_find():
    for word in N.SCALE_WORDS:
        assert one(f"2 {word} x").value == 2 * 10 ** N.SCALE_WORDS[word]
    for number, names in enumerate(N.MONTHS, 1):
        for name in names:
            assert one(f"3 {name} 2020").value == (2020, number, 3)
    for word, value in N.NUMBER_WORDS.items():
        assert re.fullmatch("[a-z]+", word)
        found = N.NumberIndex(f"so {word} so").relation(one(str(value)))
        assert found == (None if word in ("one", "hundred") else ("same", (3, 3 + len(word))))
