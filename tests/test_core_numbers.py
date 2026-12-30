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
        ("März 2020", (2020, 3, None)), ("1er juin 2019", (2019, 6, 1)), ("5 août 2025", (2025, 8, 5)), ("mars 2020", (2020, 3, None)),
        ("8 de abril de 2024", (2024, 4, 8)), ("8 de abril", (None, 4, 8)), ("noviembre de 2018", (2018, 11, None)),
        ("mayo del 2019", (2019, 5, None)), ("ноябре 2018", (2018, 11, None)),
        ("2025年8月5日", (2025, 8, 5)), ("2025年 8月 5日", (2025, 8, 5)), ("2025年8月", (2025, 8, None)), ("8月5日", (None, 8, 5)),
        ("２０２５年８月", (2025, 8, None)),
    ],
)  # fmt: skip
def test_a_date_is_read_in_every_form(text, value):
    number = one(text)
    assert (number.kind, number.value, number.others, number.text) == ("date", value, (), text)


@pytest.mark.parametrize(
    "text, value, others, firm",
    [
        ("am 25. Dezember 2026", (2026, 12, 25), (), True), ("Montag 25. Dezember 2026", (2026, 12, 25), (), True), ("(25. Dezember)", (None, 12, 25), (), True),
        ("am 8. April 2024", (2024, 4, 8), (), True), ("Montag, 8. April 2024", (2024, 4, 8), (), True), ("vom 3. bis 8. August 2024", (2024, 8, 8), (), True),
        ("Stand: 8. April 2024", (2024, 4, 8), (), True), ("stieg auf 8. September 2024", (2024, 9, 8), (), True), ("am 08. Mai", (None, 5, 8), (), True),
        # An English sentence can end in front of a name that German has too.
        ("fell to 8. April 2024", (2024, 4, 8), ((2024, 4, None),), True), ("Scores were 12, 10, 8. April 2024", (2024, 4, 8), ((2024, 4, None),), True),
        ("Score 8. April 2024 had the best", (2024, 4, 8), ((2024, 4, None),), True), ("Score 8. April 2024 " + "x " * 30 + "the best", (2024, 4, 8), (), True), ("Sizes: 7, 8. November 2024", (2024, 11, 8), ((2024, 11, None),), True), ("Am 7., 8. November 2024", (2024, 11, 8), (), True), ("7, 8. Mai 2024", (2024, 5, 8), (), True), ("Bonn 53113, 8. April 2024", (2024, 4, 8), (), True), ("Bonn 113, 8. April 2024", (2024, 4, 8), (), True), ("Sizes: 17, 8. November 2024", (2024, 11, 8), ((2024, 11, None),), True),
        ("fell to 8. Mai 2024", (2024, 5, 8), (), True), ("the case. " + "x " * 60 + "8. April 2024", (2024, 4, 8), (), True),
        ("am 8. Jan. 2024", (2024, 1, 8), (), True), ("am 8. Sept 2024", (2024, 9, 8), (), True), ("8. Dez. 2024", (2024, 12, 8), (), True), ("am 8. Okt.", (None, 10, 8), (), True),
        ("am 8. Mai. Es", (None, 5, 8), (), True), ("am 8. Mai.", (None, 5, 8), (), True),
        ("8. Feb. 2024", (2024, 2, 8), (), True), ("fell to 8. Nov. 2024", (2024, 11, 8), ((2024, 11, None),), True),
        # At the start of a line it is an item of a list if the line before has the number before it.
        ("8. Mai 2024", (2024, 5, 8), (), True), ("8. Mai", (None, 5, 8), (), True), ("ab\n## 8. Mai 2024", (2024, 5, 8), (), True),
        ("7. x\n8. Mai 2024", (2024, 5, 8), ((2024, 5, None),), True), ("7) x\n\n ## 8. Mai 2024", (2024, 5, 8), ((2024, 5, None),), True),
        ("7. x\n8. Mai", (None, 5, 8), (), False), ("7. x\n8. April 2024", (2024, 4, 8), ((2024, 4, None),), True), ("6. x\n8. Mai 2024", (2024, 5, 8), (), True),
        ("1. x\n1. Mai 2024", (2024, 5, 1), ((2024, 5, None),), True), ("7. am 8. Mai 2024", (2024, 5, 8), (), True), ("7. x\r\n\r\n8. Mai 2024", (2024, 5, 8), ((2024, 5, None),), True), ("9. x\n8. Mai 2024", (2024, 5, 8), (), True), ("10. x\n8. Mai 2024", (2024, 5, 8), (), True), ("6. x\n8. Mai 2024", (2024, 5, 8), (), True),
        ("7. x\ny\n- z\n8. Mai 2024", (2024, 5, 8), ((2024, 5, None),), True), ("7. x\n5. y\n8. Mai 2024", (2024, 5, 8), (), True),
        ("7. am 8. Mai 2024\n9. x", (2024, 5, 8), (), True), ("Am 7. Tag\n8. Mai 2024", (2024, 5, 8), (), True), ("7. x\nam 8. Mai 2024", (2024, 5, 8), (), True), 
        ("32. Mai 2024", (2024, 5, None), (), True), ("am 32. Mai 2024", (2024, 5, None), (), True),
    ],
)  # fmt: skip
def test_a_german_day_is_certain_where_its_point_is_nothing_else(text, value, others, firm):
    date = N.read_numbers(text)[-1]
    assert (date.kind, date.value, date.others, date.firm) == ("date", value, others, firm)


def test_the_items_of_a_list_stand_within_two_thousand_characters():
    for length, days in ((1990, 1), (2010, 0)):
        text = "7. " + "x" * length + "\n8. Mai 2024"
        assert sum(bool(date.others) for date in N.read_numbers(text)) == days, length


def test_a_german_day_can_be_an_item_of_a_list():
    # The first one, one behind further points, and one before another item.
    for text, days in (("1. Januar 2024: A\n- a\n2. Februar 2024: B\n  goes on\n3. x\n\n9. Mai 2024", 2), ("4. Mai 2024: A\n3. Mai 2024: B", 0), ("8. Mai 2024: A\n9. x\n8. Juni 2024", 1),
                       # Items further in belong to the item before them.
                       ("1. Januar 2024: A\n   1. a\n   2. b\n   3. c\n2. Februar 2024: B", 2), ("## 1. Januar 2024\n### 5. a\n## 2. Februar 2024", 2), ("1. Januar 2024: A\n5. b\n2. Februar 2024: B", 0), ("  1. a\n2. Februar 2024", 0), (" 8. a\n 9. b\n10. Mai 2024", 1), (" 1. Januar 2024: A\n2. Februar 2024: B", 2), ("1. a\n\t3. b\n2. Februar 2024", 1), ("# 1. a\n## 3. b\n# 2. Februar 2024", 1), ("1. a\n  2. Februar 2024", 1)):
        assert sum(bool(date.others) for date in N.read_numbers(text)) == days, text
    text = "1. Januar 2024: A\n\n2. Februar 2024: B\n7. Mai: C"
    assert [(date.others, date.firm) for date in N.read_numbers(text)] == [(((2024, 1, None),), True), (((2024, 2, None),), True), ((), True)]


def test_a_date_with_two_readings_keeps_both():
    number = one("03/04/2026")
    assert (number.value, number.others) == ((2026, 4, 3), ((2026, 3, 4),))


@pytest.mark.parametrize(
    "text",
    [
        "32.12.2026", "2026-13-25", "2026-12-32", "2026-0-5", "25:12", "99:99", "13:30 pm", "0:30 am", "12:60", "0 of May", "10:15:61",
        "123:45", "x10:15", "_10:15", "1.10:15", "x2026-12-25", "2026-12-25x", "2026-12-25-1", "2026-12-25_", "2026-12-251",
        "25.12.2026x", "x25.12.2026", "25.12.26.1", "125.12.26", "25.12.261", "5/12/2026/1", "1/5/12/2026", "25-12-2026", "2026.12.25",
        "XMay 5", "Mayor 5", "8月", "2025年", "2025年13月", "32. Mai", "8. April", "8. enero", "8. may", "8. mai", "8月32日", "0月5日", "12025年8月", "令和7年8月", "Dezember", "noviembre de 20189",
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
        ("It fell to 8. April was better.", [("8", "number")]), ("Am 8. April.", [("8", "number")]), ("Am 8. Okt 2020", [("8", "number"), ("2020", "number")]),
        ("It fell to 8. January 2024 was better.", [("8", "number"), ("January 2024", "date")]),
        ("10. März und 11. März 2020", [("10. März", "date"), ("11. März 2020", "date")]),
        ("8.5.2019年3月", [("8.5", "number"), ("2019年3月", "date")]),
        ("2025年8月5日 10:30", [("2025年8月5日", "date"), ("10:30", "time")]),
        ("5 May 2025年8月", [("5 May", "date"), ("2025年8月", "date")]),
        ("10:12月5日", [("10:12", "time"), ("5", "number")]),
        # A number behind the name of a month is a day only in English, and only if nothing makes it another number.
        ("In May 5,000 came", [("5,000", "number")]), ("In May 50,000 came", [("50,000", "number")]), ("In May 2.5 mm fell", [("2.5", "number")]),
        ("5‰-7‰", [("5‰", "percent"), ("7‰", "percent")]), ("In May 5% left", [("5%", "percent")]), ("In May 5 % left", [("5 %", "percent")]), ("In May 5‰ left", [("5‰", "percent")]), ("In May 5 percent left", [("5 percent", "percent")]),
        ("In May 5 million came", [("5 million", "number")]), ("In May 5 millionaires came", [("May 5", "date")]), ("In May 5k came", [("5", "number")]), ("In May 5 people", [("May 5", "date")]),
        ("On May 5,2020", [("May 5,2020", "date")]), ("On May 5,20201", [("5,20201", "number")]), ("On May 5, 2020", [("May 5, 2020", "date")]), ("In May,2020", [("May,2020", "date")]),
        ("On May 5th", [("May 5th", "date")]), ("May 5th, 2020", [("May 5th, 2020", "date")]), ("May 5thousand", [("5thousand", "number")]), ("On May 5. It", [("May 5", "date")]), ("May 5, 6", [("May 5", "date"), ("6", "number")]),
        ("Im April 20 Fälle", [("20", "number")]), ("im April 20 Fälle", [("20", "number")]), ("In April 20 cases", [("April 20", "date")]), ("Tim April 20", [("April 20", "date")]),
        ("Im Mai 20 Fälle", [("20", "number")]), ("En mayo 20 casos", [("20", "number")]), ("5 Mars 2020", [("5 Mars 2020", "date")]),
        # The point behind the whole name of a month ends a sentence, that of a short name does not.
        ("in March. 1200 came", [("1200", "number")]), ("in Sept. 2019", [("Sept. 2019", "date")]), ("in Mar. 2019", [("Mar. 2019", "date")]), ("in May. 2019 was", [("2019", "number")]), ("июля. 2019", [("2019", "number")]),
        ("am 8. Mai. 2019 war", [("8. Mai", "date"), ("2019", "number")]), ("in June. 5 came", [("5", "number")]), ("on Jun. 5, 2019", [("Jun. 5, 2019", "date")]), ("5 März. 2019", [("5 März", "date"), ("2019", "number")]),
        ("in March 5000 came", [("5000", "number")]), ("in March 1200", [("March 1200", "date")]), ("8月0日", [("8", "number"), ("0", "number")]),
        # Chinese and Japanese letters stand beside a date or time without a blank.
        ("午前10:15に", [("10:15", "time")]), ("截至2026-12-25日", [("2026-12-25", "date")]), ("は25.12.2026に", [("25.12.2026", "date")]), ("は25.12.26に", [("25.12.26", "date")]),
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


def test_a_day_with_a_point_is_no_marker_of_a_list():
    text = "8. Mai war es.\n9. April 2024 auch.\n10. April was not.\n11. Mais 5\n12. January 2024\n32. Mai 2024\n2.3. Mai 2024\n3) Mai 2024\n10. April 20245"
    assert [(found, value) for found, _, value in read(text)] == [
        ("8. Mai", (None, 5, 8)), ("9. April 2024", (2024, 4, 9)), ("5", Decimal(5)), ("January 2024", (2024, 1, None)),
        *[("Mai 2024", (2024, 5, None))] * 3, ("20245", Decimal(20245))]  # fmt: skip


@pytest.mark.parametrize(
    "text, claims",
    [
        ("In January and February 2020", {"January 2020": "January", "February 2020": "same", "January 2019": None, "March 2020": None}),
        ("In January, February and March 2020", {"January 2020": "January", "February 2020": "February"}),
        ("Von Januar bis März 2020", {"January 2020": "Januar", "February 2020": None}), ("Entre enero y marzo de 2020", {"January 2020": "enero"}),
        ("5 January to 3 March 2020", {"January 2020": "January"}), ("January rose. March 2020 fell", {"January 2020": "January"}),
        ("Im Mai waren es 30 (Stand: 30.06.2023)", {"May 2023": "Mai", "June 2023": "same", "May 2022": None, "April 2023": None}), ("5月有30例（截至2023年6月30日）", {"May 2023": "5月"}),
        ("Im März 2023 waren es 20 (März 2022: 10), im Mai 30", {"May 2023": "Mai", "May 2022": "Mai", "May 2021": None}), ("January 2020 rose, March 2021 fell", {"March 2020": None, "January 2021": None}),
        ("January was cold, and then came March 2020", {"January 2020": "January"}), ("January 2019 to March 2020", {"January 2020": None}),
        ("March 2020 and January", {"January 2020": "January"}), ("XJanuary and March 2020", {"January 2020": None}),
        ("It began in April 2020. In May they came, in 2021 not. June", {"May 2020": "May", "May 2021": "May", "June 2021": "June", "June 2020": "June"}),
        ("Vom 5. Mai bis 8. Juni 2020", {"May 2020": "Mai"}), ("В 2020 году в январе", {"January 2020": "январе"}),
        ("2024年1月至6月", {"June 2024": "6月", "January 2024": "same", "May 2024": None}), ("2024年1月、2月、3月", {"February 2024": "2月", "March 2024": "3月"}),
        ("2024年4月から9月まで、10月", {"September 2024": "9月", "October 2024": "10月"}), ("1月和2024年6月", {"January 2024": "1月"}), ("6月, June came. 2024", {"June 2024": "6月"}), ("2024年5月6月", {"June 2024": "6月", "May 2024": "same"}),
        ("2024年1月。6月", {"June 2024": "6月"}), ("２０２４年１月至６月", {"June 2024": "６月"}), ("2024年1-6月", {"January 2024": "1", "June 2024": "6月", "March 2024": "2024"}),
        ("2024年1、2月", {"January 2024": "1", "February 2024": "2月"}), ("2024年11-12月", {"January 2024": "2024", "November 2024": "11"}),
        # A year in no date that can be read leaves the month open.
        ("nell'ottobre 2020", {"October 2020": "2020", "October 2021": None}), ("in 2020, and 5 of them", {"5 October 2020": "2020", "6 October 2020": None}),
        ("in 2.2020 and 2020.5", {"October 2020": None}), ("May 2020, June 2021", {"May 2021": None, "June 2020": None}),
        ("12020 came. In June", {"June 2020": None, "June 1202": None}), ("2.2020 came. In June", {"June 2020": None}), ("2020,5 came. In June", {"June 2020": None}),
        ("January 5 to March 3, 2020", {"January 2020": "January"}),
    ],
)  # fmt: skip
def test_a_month_may_have_its_year_from_the_one_beside_it(text, claims):
    index = N.NumberIndex(text)
    for claim, shown in claims.items():
        found = index.relation(one(claim))
        if shown in (None, "same"):
            assert (found and found[0]) == shown, claim
        else:
            assert found[0] == "unclear" and text[slice(*found[1])] == shown, claim


@pytest.mark.parametrize(
    "text, numbers",
    [
        ("＋０．６２℃", {"＋０．６２": "0.62"}), ("－１．５", {"－１．５": "-1.5"}), ("0．62", {"0．62": "0.62"}), ("９，３８５地点", {"９，３８５": "9385"}),
        ("１，２３４．５", {"１，２３４．５": "1234.5"}), ("１０，２０", {"１０": "10", "２０": "20"}), ("3，5", {"3": "3", "5": "5"}),
        ("１，２３４５", {"１": "1", "２３４５": "2345"}), ("共5，另300人", {"5": "5", "300": "300"}), ("5，300", {"5": "5", "300": "300"}),
        ("第１．次", {"１": "1"}), ("１２％", {"１２％": "12"}), ("１．2024年", {"１": "1", "2024": "2024"}), ("は１．2024", {"１": "1", "2024": "2024"}),
        ("１．１０人", {"１．１０": "1.10"}), ("は\n １２．５", {"１２．５": "12.5"}), ("は１２．５", {"１２．５": "12.5"}), ("０．６２", {"０．６２": "0.62"}),
        ("1．10人", {"1．10": "1.10"}), ("は1．10", {"1．10": "1.10"}), ("１．２．３", {}), ("１２３．５", {"１２３．５": "123.5"}),
        ("１．５，０００人", {"１": "1", "５，０００": "5000"}), ("１．５,000人", {"１": "1", "５,000": "5000"}), ("１．５，０人", {"１．５": "1.5", "０": "0"}), ("＋5", {"＋5": "5"}), ("－5", {"－5": "-5"}), ("１－５", {"１": "1", "５": "5"}),
    ],
)  # fmt: skip
def test_full_width_signs_belong_to_a_number_only_between_its_digits(text, numbers):
    assert {number.text: str(number.value) for number in N.read_numbers(text)} == numbers
    assert all(text[number.start : number.end] == number.text for number in N.read_numbers(text))


def test_the_sign_for_an_open_point_is_an_ordinary_character_of_a_text():
    for text in ("1\ufdd02\ufdd03", "1\ufdd02", "\ufdd0", "１．２\ufdd03", "\n１．２３ 1\ufdd02"):
        numbers = N.read_numbers(text)
        assert all(text[number.start : number.end] == number.text and "\ufdd0" not in number.text for number in numbers), text
        assert N.NumberIndex(text).relation(one("7")) is None
    assert [number.text for number in N.read_numbers("1\ufdd02")] == ["1", "2"]


def test_a_full_width_point_behind_the_first_number_of_a_line_leaves_a_marker_open():
    for text, others in (
        ("１．１０人", [1, 10]), ("は\n\u3000１２．５％", [12, 5]), ("1．10人", [1, 10]), ("０．６２", []), ("１２３．５", []), ("は１．１０人", []),
    ):  # fmt: skip
        assert list(one(text).others) == others, text
    assert (one("１．１０人").places, one("は１．１０人").places) == (2, 2)
    assert [str(number.value) for number in N.read_numbers("１．" + "２" * 27)] == ["1." + "2" * 27] and not N.read_numbers("１．" + "２" * 28)
    for claim, text, relation in (
        ("は１２．５％", "１２．５％が", "same"), ("１２．５％が", "は１２．５％", "same"), ("12.5%", "１２．５％が", "same"), ("5%", "１２．５％が", "unclear"),
        ("1.234 und 0,5", "１．２３４人", "same"), ("10", "１．１０人", "unclear"), ("2024", "１．２０２４年", "unclear"), ("は１．１０人", "10人", None), ("は１．１１人", "１．１０人", None),
    ):  # fmt: skip
        found = N.NumberIndex(text).relation(N.read_numbers(claim)[0])
        assert (found and found[0]) == relation, (claim, text)


@pytest.mark.parametrize(
    "text, claims",
    [
        ("Vom 5. bis 8. Mai 2020", {"5 May 2020": "5", "8 May 2020": "same", "6 May 2020": None, "5 May 2021": None, "5 June 2020": None}),
        ("Del 5 al 8 de mayo de 2020", {"5 May 2020": "5"}), ("2025年8月5日至8日", {"8 August 2025": "8", "9 August 2025": None}),
        ("Vom 5. bis 8. Mai, 2020", {"5 May": "5", "5 May 2020": "5"}), ("5, 6 and 7 May 2020 and 9", {"6 May 2020": "6", "9 May 2020": "9"}),
        # What stands in another date is no day of this one.
        ("5 May 2020 and 8 June 2020", {"8 May 2020": None, "5 June 2020": None}), ("5 May and 8 June 2020", {"5 May 2020": "5 May", "8 May 2020": None}), ("8. června 2020", {"8 June 2020": "8. června 2020"}),
        ("8 May 2020: 30% and 12 % rain, 7", {"30 May 2020": None, "12 May 2020": None, "7 May 2020": "7"}),
        # It can also be a version.
        ("2020.03.18は", {"18 March 2020": "2020.03.18", "March 2020": "2020.03.18", "18 April 2020": None, "17 March 2020": None}), ("2020. 3. 18. napján", {"18 March 2020": "2020. 3. 18"}),
        ("Vom 5. bis 8. Mai. Das war 2020", {"5 May 2020": "5"}), ("5. bis 8. Mai 2020", {"5 May 2020": "5"}), ("8 May 2020\n5 of them", {"5 May 2020": "5"}),
        ("8 May 2020: 5.6 and 7:3", {"5 May 2020": None, "6 May 2020": None, "7 May 2020": None, "3 May 2020": None}),
        ("1.2020.3.18", {"18 March 2020": None}), ("v2020.3.18", {"18 March 2020": None}), ("2020.3.18.1", {"18 March 2020": None}), ("2020.3.181", {"18 March 2020": None}),
        ("Am 5. trafen sich die Delegierten zunächst in Bonn und danach am 12. Mai 2020 in Köln", {"5 May 2020": "5"}), ("5 " + "x" * 97 + " 8 May 2020", {"5 May 2020": "5"}), ("5 " + "x" * 98 + " 8 May 2020", {"5 May 2020": None}),
        ("8 May 2020 " + "x" * 98 + "12", {"1 May 2020": None}), ("8 May 2020 " + "x" * 98 + "12 9 May 2020", {"1 May 2020": None, "12 May 2020": "12"}), ("8 May 2020 " + "x" * 98 + "5", {"5 May 2020": "5"}), ("8 May 2020 " + "x" * 99 + "5", {"5 May 2020": None}), ("1.5 and 2:7 on 8 May 2020", {"5 May 2020": None, "7 May 2020": None}),
    ],
)  # fmt: skip
def test_a_day_may_have_its_month_from_a_date_beside_it(text, claims):
    index = N.NumberIndex(text)
    for claim, shown in claims.items():
        found = index.relation(one(claim))
        if shown in (None, "same"):
            assert (found and found[0]) == shown, claim
        else:
            assert found[0] == "unclear" and text[slice(*found[1])] == shown, claim


def test_the_first_day_that_has_its_month_from_a_date_beside_it_is_shown():
    assert N.NumberIndex("5 and 8 May 2020. 5 and 9 May 2020").relation(one("5 May 2020")) == ("unclear", (0, 1))


def test_percentages_and_points_are_known_in_several_languages():
    for text, kind in (("3,5 por ciento", "percent"), ("3,5 pour cent", "percent"), ("3,5 Prozent.", "percent"), ("3,5 процента", "percent"), ("3,5 Prozentpunkten", "points"), ("3,5 points de pourcentage", "points"),
                       ("3,5 puntos porcentuales", "points"), ("3,5 процентными пунктами", "points"), ("3,5 п.п.", "points"), ("3,5 п. п. в год", "points"), ("3,5 п.п", "number"), ("3,5 пупс", "number"), ("3,5 Prozentpunktes", "number"), ("3,5 points", "number")):
        assert N.read_numbers(text)[0].kind == kind, text


def test_a_sign_may_stand_in_front_of_the_currency():
    for text, written, value in (
        ("a loss of -$3 million", "-$3 million", "-3000000"), ("−€5.50", "−€5.50", "-5.50"), ("(-£2)", "-£2", "-2"), ("+$3", "+$3", "3"), ("-$.5", "-$.5", "-0.5"),
        ("a loss of -US$3 million", "-US$3 million", "-3000000"), ("−A$3", "−A$3", "-3"), ("-HK$3", "-HK$3", "-3"), ("US$3", "3", "3"), ("US$-3", "-3", "-3"), ("$5-$10", "5", "5"),
        ("a loss of -€ 5.2 million", "-€ 5.2 million", "-5200000"), ("−US$\u00a03", "−US$\u00a03", "-3"), ("-USD 3 million", "-USD 3 million", "-3000000"), ("–EUR\u202f3", "–EUR\u202f3", "-3"), ("－$3", "－$3", "-3"), ("－￥５００", "－￥５００", "-500"),
        ("USD 3", "3", "3"), ("USD -3", "-3", "-3"), ("-usd 3", "3", "3"), ("-ABC 3", "3", "3"), ("-€  3", "3", "3"), ("€5 - € 10", "5", "5"), ("a-€ 10", "10", "10"), ("a-$10", "10", "10"), ("- $10", "10", "10"), ("5%-$10", "5%", "5"), ("$-3", "-3", "-3"),
    ):  # fmt: skip
        number = N.read_numbers(text)[0]
        assert (number.text, number.value, text[number.start : number.end]) == (written, Decimal(value), written), text
    assert N.number_meant(one("-3"), N.read_numbers("a loss of -$3 million")).text == "-$3 million"
    assert N.NumberIndex("so -US$3 million").relation(one("-$3 million")) == ("same", (3, 16))
    assert N.NumberIndex("so -US$ 3 million").relation(one("-$3 million")) == N.NumberIndex("so -USD 3 million.").relation(one("-$3 million")) == ("same", (3, 17))
    assert N.NumberIndex("so -€ 3 million").relation(one("€3 million")) == ("unclear", (3, 15))
    assert N.number_meant(one("-3"), N.read_numbers("a loss of -USD 3 million")).text == "-USD 3 million"
    text = "It was $4, then -$3 million and $5."
    index = N.NumberIndex(text)
    for claim, relation, shown in (("$3 million", "unclear", "-$3 million"), ("-$3 million", "same", "-$3 million"), ("$5", "same", "5"), ("-$5", "unclear", "5")):
        found = index.relation(one(claim))
        assert (found[0], text[slice(*found[1])]) == (relation, shown), claim


def test_two_digits_of_a_year_stand_for_the_near_one():
    assert [one(text).value[0] for text in ("24.12.85", "24.12.69", "24.12.68", "24.12.26", "24.12.00")] == [1985, 1969, 2068, 2026, 2000]


def test_an_exponent_counts_for_every_reading():
    number = one("1.5e3 m")
    assert (number.value, number.others, number.places) == (Decimal(1500), (Decimal(1500000000),), -2)
    assert one("1.234e3").swapped == (Decimal(1234000), -3)
    assert (one("1,234e3").value, one("1,234e3").others) == (Decimal(1234000), (Decimal(1234),))


def test_the_fields_of_a_row_may_have_decimals():
    for text, fields in (("3,125.00,EUR", ["3", "125.00"]), ("INV,3,125.00", ["3", "125.00"]), ("a\n5,120.5,b", ["5", "120.5"]), ("b,5,120.5\r\na", ["5", "120.5"]), ("a,-5,120.5,b", ["-5", "120.5"])):
        assert [number.text for number in N.read_numbers(text)] == fields, text
        index = N.NumberIndex(text)
        assert all(index.relation(one(field))[0] == "same" for field in fields) and index.relation(one("5120.5")) is None
    # Elsewhere the commas group thousands, also in brackets.
    for text in ("5,120.5 of them", "CI [5,120.5 to 6]", "[5,120.5]", "[5,120.5, 6]", "It was 5,120.5,not less", "5,120.5", "so 5,120.5, that is", "[4;5,120.5]"):
        assert N.NumberIndex(text).relation(one("5,120.5"))[0] == "same", text
        assert "5,120.5" in [number.text for number in N.read_numbers(text)], text


def test_a_number_can_be_turned():
    for text, back in (("3", "-3"), ("-3", "3"), ("+3", "-3"), ("＋3", "-3"), ("－3", "3"), ("−3.5%", "3.5%"), ("$3", "-3"), ("1,234", "-1,234")):
        number = N.turned(N.read_numbers(text)[0])
        assert (number.text, number.value) == (back, one(back).value) and N.turned(number).value == N.read_numbers(text)[0].value, text
    assert N.turned(one("1,234")).others == (Decimal("-1.234"),) and N.turned(one("1,234")).swapped == (Decimal("-1.234"), 3)


def test_a_letter_behind_a_number_can_be_read_as_a_scale():
    for text, value, places in (("$50M", "50000000", -6), ("-1.5bn", "-1500000000", -8), ("1.2億", "120000000", -7), ("5 t", "5000000000000", -12), ("50", "50", 0), ("10²", "10", 0), ("50 million", "50000000", -6)):
        number = N.by_scale(one(text))
        assert (number.value, number.places, number.mark) == (Decimal(value), places, "^2" if text == "10²" else ""), text
    assert N.by_scale(one("1.234k")).swapped == (Decimal(1234000), -3)


def test_digits_that_are_a_thousand_or_a_decimal_keep_both_readings():
    for text, value, swapped in (
        ("1.234", "1.234", ("1234", 0)),
        ("1,234", "1234", ("1.234", 3)),
        ("-1.234%", "-1.234", ("-1234", 0)),
        ("1.234 million", "1234000", ("1234000000", -6)),
        ("1,234 million", "1234000000", ("1234000", -3)),
        ("は１．２３４", "1.234", ("1234", 0)),
        ("0.234", "0.234", None),
        ("０．２３４", "0.234", None),
        ("12.34", "12.34", None),
        ("1.234.567", "1234567", None),
        ("1\u202f234", "1234", None),
    ):
        number = one(text)
        assert (number.value, number.swapped) == (Decimal(value), swapped and (Decimal(swapped[0]), swapped[1])), text
    assert N.read_numbers("0.234 and 0,5 and 0.5")[0].swapped is None
    # A text that shows its decimal sign leaves nothing open.
    assert [number.swapped for number in N.read_numbers("1.234 and 0.5")] == [None, None]
    assert [number.swapped is None for number in N.read_numbers("1.234 and 0.5 and 0,5")] == [False, True, True]
    assert [N.NumberIndex(text).decimal_sign for text in ("1.234", "1.234 and 0.5", "1.234 and 0,5", "0.5 0,5")] == [None, ".", ",", None]


MEANT = [
    ("3.5", "up 3.5% on it", "3.5%"), ("3.5", "up 3,5 % on it", "3,5 %"), ("0.4", "by 0.4 percentage points", "0.4 percentage points"),
    ("13", "about 13 million of them", "13 million"), ("3,827", "at 3,827 m above", "3,827"), ("3.5", "3.5 or 3.5%", "3.5"),
    ("5", "5% of 5 million", None), ("5", "5 million, or 5 m", None), ("5", "5 m or 5 k", None), ("5", "5% and 5 percent", "5 percent"),
    ("5", "5 percent and 5%", "5 percent"), ("5", "5% and 5 pp", None), ("5", "5.0% or 5%", "5%"), ("5", "5% or 5.0%", "5%"),
    ("5.0", "5% or 5.0%", "5.0%"), ("5.00", "5.0% or 5%", "5%"), ("10", "10² of it", None), ("1.5", "1.5e3 of it", None),
    ("3.5", "-3.5%", None), ("3.5", "GPT-3.5", None), ("5", "15% or 5.1%", None), ("5%", "5 of it", "5"), ("5%", "5 percentage points and 5", "5 percentage points"), ("5 pp", "5% and 5", "5%"), ("5 pp", "5 or so", "5"), ("5%", "5 m", None), ("5%", "50 pp", None), ("5%", "5 pp and 5 or 5 k", "5 pp"), ("5%", "0.05", None),
    ("5m", "5% of it", None), ("2", "in May 2020", None), ("1", "1 744 %", None), ("1.234", "1.234 and 0,5", "1.234"), ("1234", "1.234% and 0,5", "1.234%"),
    ("3.5", "は３．５％", "３．５％"), ("３．５", "は3.5%", "3.5%"), ("7", "2 and 3", None),
    ("1.234", "1234 and 1.234 and 0,5", "1.234"),
]  # fmt: skip


@pytest.mark.parametrize("given, text, meant", MEANT)
def test_digits_stand_for_the_only_number_that_has_them(given, text, meant):
    [given] = N.read_numbers(f"は{given}")
    found = N.number_meant(given, N.read_numbers(text))
    assert (found and found.text) == meant


@pytest.mark.parametrize("given, text, meant", MEANT)
def test_an_index_finds_the_same_number_that_is_meant(given, text, meant):
    [given] = N.read_numbers(f"は{given}")
    index = N.NumberIndex(text)
    found, listed = index.meant(given), N.number_meant(given, N.read_numbers(text))
    assert found is index.meant(given)
    assert (found is None) == (listed is None)
    if found is not None:
        assert (found.kind, found.mark, found.value, found.swapped) == (listed.kind, listed.mark, listed.value, listed.swapped)


@pytest.mark.parametrize("text, first", [("January and May 2020, or January and June 2020", 0), ("2020年2月、1月。2020年3月、1月", 8)])
def test_the_first_month_that_has_its_year_from_another_is_shown(text, first):
    kind, (start, _) = N.NumberIndex(text).relation(one("January 2020"))
    assert (kind, start) == ("unclear", first)


def test_an_index_does_not_mix_up_numbers_that_differ_in_what_stands_behind_them():
    index = N.NumberIndex("12 of 7% and 5 k")
    for given, meant in (("12", "12"), ("12 k", None), ("7%", "7%"), ("7", "7%"), ("7 k", None), ("5", "5"), ("5 k", "5"), ("5%", None)):
        found = index.meant(one(given))
        assert (found and found.text) == meant, given


def test_an_index_knows_a_number_that_is_a_word_or_the_year_of_a_date():
    assert N.number_meant(one("2020"), N.read_numbers("three of them in May 2020")) is None
    index = N.NumberIndex("three of them in May 2020")
    assert index.meant(one("3")).value == 3 and index.meant(one("2020")).value == 2020 and index.meant(one("4")) is None


def test_many_ways_to_write_a_number_are_gone_through_once(monkeypatch):
    ways = [f"{'0' * zeros}5.{'0' * places}" for zeros in range(12) for places in range(1, 12)]
    index, read, count = N.NumberIndex(" ".join(f"{way}%" for way in ways)), N.NumberIndex._number, []
    monkeypatch.setattr(N.NumberIndex, "_number", lambda self, at: count.append(at) or read(self, at))
    for way in ways * 3:
        assert index.meant(one(way)).value == 5
    assert len(count) < 4 * len(ways)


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
        ("25 December 2026", "am 25. Dezember 2026", {"same": "25. Dezember 2026"}),
        ("25 December", "am 25. Dezember", {"same": "25. Dezember"}),
        ("November 2018", "entre noviembre de 2018 y mayo", {"same": "noviembre de 2018"}),
        ("November 2018", "in November 2019 und Oktober 2018", {}),
        ("5 August", "8月5日に", {"same": "8月5日"}),
        ("8 May", "8月5日に", {}),
        ("8 April 2024", "am 8. April 2024", {"same": "8. April 2024"}),
        ("8 April 2024", "It fell to 8. April 2024 was better", {"unclear": "8. April 2024"}),
        ("April 2024", "It fell to 8. April 2024 was better", {"same": "8. April 2024"}),
        ("8", "It fell to 8. April 2024 was better", {"unclear": "8. April 2024"}),
        ("9 April 2024", "It fell to 8. April 2024 was better", {"unclear": "8. April 2024"}),
        ("9 May 2024", "It fell to 8. April 2024 was better", {}),
        ("am 2. Februar 2024", "2. Februar 2024: Bericht B", {"same": "2. Februar 2024"}),
        ("am 2. Februar 2024", "1. Januar 2024: A\n2. Februar 2024: B", {"unclear": "2. Februar 2024"}),
        ("im Februar 2024", "1. Januar 2024: A\n2. Februar 2024: B", {"same": "2. Februar 2024"}),
        ("2. Februar 2024: B", "2. Februar 2024: Bericht B", {"same": "2. Februar 2024"}),
        ("2. Februar 2024: B", "am 2. Februar 2024", {"same": "2. Februar 2024"}),
        ("2. Februar 2024: B", "im Februar 2024", {"unclear": "Februar 2024"}),
        ("am 8. Mai", "8. Mai war besser", {"same": "8. Mai"}),
        ("am 8. Mai", "7. A\n8. Mai war besser", {"unclear": "8. Mai"}),
        ("in January 2020", "Janvier 2020 : 30 cas", {"same": "Janvier 2020"}),
        ("in January 2020", "Январь 2020: 30", {"same": "Январь 2020"}),
        ("in October 2020", "Okt. 2020: 30", {"same": "Okt. 2020"}),
        ("in October 2020", "Окт. 2020: 30", {"same": "Окт. 2020"}),
        ("in January 2020", "Janv. 2020 : 30", {"same": "Janv. 2020"}),
        ("in December 2020", "Dic. 2020: 30", {"same": "Dic. 2020"}),
        ("in January 2020", "30 cas, janv. 2020", {"same": "janv. 2020"}),
        ("in March 2020", "en mars 2020", {"same": "mars 2020"}),
        ("5 March 2020", "le 5 Mars 2020", {"same": "5 Mars 2020"}),
        ("in January 2020", "janv 2020", {"unclear": "2020"}),
        # The name of a mission needs only its year.
        ("Mars 2020", "launched on 30 July 2020", {"unclear": "2020"}),
        ("Mars 2020", "launched on 30 July 2021", {}),
        ("in March 2020", "launched on 30 July 2020", {}),
        ("5 September 2020", "Sep 5, 2020", {"same": "Sep 5, 2020"}),
        ("in March 2020", "NASA's Mars 2020 rover", {"unclear": "Mars 2020"}),
        ("in March 2020", "in Mar. 2020", {"same": "Mar. 2020"}),
        ("in August 2020", "three years ago. 2020 was", {"unclear": "2020"}),
        ("20", "Im Mai 20 Fälle", {"same": "20"}),
        ("20", "En mayo 20 casos", {"same": "20"}),
        ("20 May", "May 20 was", {"same": "May 20"}),
        ("8. Mai war besser", "am 8. Mai", {"same": "8. Mai"}),
        ("9. Mai war besser", "am 8. Mai", {}),
        ("2025", "٢٠٢٥-٠٨-٠٥", {"same": "٢٠٢٥"}),
        ("は３．５", "GPT-3.5 is", {"named": "3.5"}),
        ("2 February 2024", "1. January 2024: A\n2. February 2024: B", {"unclear": "February 2024"}),
        ("January 2024", "1. January 2024: A", {"same": "January 2024"}),
        ("2025", "２０２５年８月の", {"same": "２０２５"}),
        ("２０２５", "2025年8月の", {"same": "2025"}),
        ("は１．２３４", "は１．２３４ 3,5", {"same": "１．２３４"}),
        ("は1.234", "は１．２３４ 3,5", {"same": "１．２３４"}),
        ("は１ ２００．５", "は１ ２００．５", {"same": "１ ２００．５"}),
        ("0.62", "＋０．６２℃", {"same": "＋０．６２"}),
        ("0.26", "＋０．６２℃", {}),
        ("9,385", "９，３８５地点", {"same": "９，３８５"}),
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
        ("3½", "3¼", {}),
        ("3⅓", "3⅔", {"unclear": "3⅔"}),
        ("10^6", "10⁶", {"same": "10⁶"}),
        ("10^{-3}", "10⁻³", {"same": "10⁻³"}),
        ("10^6", "10^5", {"unclear": "10^5"}),
        ("10^6", "1000000", {"unclear": "1000000"}),
        ("10", "10^6", {"unclear": "10^6"}),
        ("10", "10^n", {"named": "10"}),
        ("10", "10^2026", {"named": "10"}),
        ("3½", "3½", {"same": "3½"}),
        ("3.5", "3½", {"same": "3½"}),
        ("5 m", "5M", {"unclear": "5"}),
        ("5k", "5 K", {"same": "5"}),
        ("24万", "24亿元", {"unclear": "24"}),
        ("24万", "24万元", {"same": "24"}),
        ("240000", "24万元", {"unclear": "24"}),
        ("价格为5万", "總計5萬元", {"same": "5"}), ("總計5億", "共5亿", {"same": "5"}), ("5百萬", "5百万", {"same": "5"}), ("5萬", "5亿", {"unclear": "5"}),
        ("2,4 Mio.", "2,4 Mrd.", {}),
        ("2,4 Mio.", "2,4", {"unclear": "2,4"}),
        ("14", "13,7 Sekunden und 1.5 Meter", {"rounded": "13,7"}),
        ("1000", "on 5 May 1003", {}),
        ("1000", "953", {"rounded": "953"}),
        ("1000", "950", {}),
        ("-1000", "-1,049", {"rounded": "-1,049"}),
        ("1000", "-1,049", {"unclear": "-1,049"}),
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
    assert N.NumberIndex("Two tn or two tn").relation(one("2")) == ("unclear", (0, 3))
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
    "text", ["two tn", "two B", "two 万", "two halves", "two quarters", "five two", "two five", "two third"]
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
        ("2026 m", "25.12.2026", "unclear"),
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


@pytest.mark.parametrize("claim", ["2M", "2⅓", "2 m", "2²"])
def test_a_number_word_never_confirms_what_stands_behind_a_number(claim):
    assert relation(claim, "It was two at the most") == {"unclear": "two"}
    assert relation(claim, "It was two tn at the most") == {"unclear": "two"}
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
    " ＋０．６２ ９，３８５ ．， ＋ － Mai 2025年8月5日 8月 年 月 日"
).split(" ") + ["8. Mai", "noviembre de 2018", "31. Dezember 2019", " de "]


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
                f"{day} de {({3: 'marzo', 4: 'abril', 5: 'mayo'})[month]} de {year}",
                f"am {day}. {({3: 'März', 4: 'April', 5: 'Mai'})[month]} {year}",
                f"{year}年{month}月{day}日",
                f"{month}月{day}日",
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
    ["1", "1,", "1 ", "1.", "1:", "1/1/", "-", " ", "\n", "1 May 2020 ", "10:15:04 ", "http://1 ", "three", "٣", "１，", "１．", "＋", "8月", "8月5日", "1. Mai ", "\n1. ", "de ", "1万", "½", "1 ½ ", "1 h ", "1h", "8 Uhr ", "8.30 ", "0915 ", "1 to ", "1 kg ", "1 to 1 kg ", "1 min 1 s ", "at 7 am ", "12,50,", "1 abcdef "],
)
def test_an_awkward_text_takes_linear_time(piece):
    text = piece * (400_000 // len(piece))
    started = time.process_time()
    index = N.NumberIndex(text)
    for wanted in ("77123", "3", "5 June 2021", "11:11", "7 Uhr", "77 km", "0.017 min", "61 s", "1.0007 t"):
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


# Pairs of a claim, its evidence and a claim that is wrong.
TIMES = [
    ("8:30", "um 8.30 Uhr", "9:30"), ("14.05 Uhr", "um 14:05 Uhr", "15.04 Uhr"), ("18:00", "um 18 Uhr", "19:00"), ("20 Uhr", "um 20:00", "21 Uhr"),
    ("7:45", "um 7 Uhr 45.", "7:54"), ("8 Uhr", "von 8 bis 18 Uhr", "7 Uhr"), ("13:00", "von 13 bis 18 Uhr", "14:00"), ("13.15 Uhr", "um 13:15 am Montag", "13.51 Uhr"),
    ("14:05", "à 14h05", "14:50"), ("19:30", "a las 19.30 horas", "18:30"), ("19:00", "at 7 p.m.", "20:00"), ("7:30 p.m.", "at 7.30pm", "8:30 p.m."),
    ("7.30 am", "at 7:30 a. m.", "7.50 am"), ("9:15", "at 0915 hours", "9:51"), ("14:30", "午後2時30分に", "15:30"), ("14:00", "14時に", "16:00"), ("14:30", "下午2点半", "15:30"),
    ("5 p.m.", "from 9 a.m. to 5 p.m.", "6 p.m."), ("7 p.m.", "from 7 to 9 p.m.", "8 p.m."), ("8 o'clock", "at 8:00", "9 o'clock"), ("0:00", "12 a.m.", "1:00"), ("8 Uhr 5", "8:05 Uhr", "8 Uhr 6"),
    # Words for the half of the day.
    ("19 Uhr", "um 7 Uhr abends", "7 Uhr morgens"), ("17:00", "a las 5 de la tarde", "a las 5 de la mañana"), ("19:00", "в 7 часов вечера", "в 7 утра"), ("7 p.m.", "at 7 in the evening", "at 7 in the morning"),
    ("14:30", "at 2:30 in the afternoon", "02:30"), ("à 8 heures du soir", "20h00", "8 heures du matin"), ("22:00", "10 Uhr nachts", "10 Uhr vormittags"), ("15:00", "à 3 heures de l'après-midi", "03:00"), ("8:15", "um 8:15 Uhr am Morgen", "20:15"),
    ("夜12時", "0:00", "1:00"), ("昼の12時", "12:00", "11:00"), ("夜2時", "午前2時", "午後3時"), ("晚上12点", "00:00", "晚上11点"), ("中午11点半", "11:30", "10:30"), ("深夜1時", "01:00", "午後11時"), ("夕方5時", "17:00", "5 a.m."), ("朝7時", "07:00", "19:00"), ("凌晨12点", "0:00", "12 p.m."), ("下午3点", "15:00", "3 a.m."), ("中午1点", "13:00", "1 a.m."), ("早上8点", "8 a.m.", "晚上8点"),
    ("20h30", "à 20 h 30", "21h30"), ("午後10時", "午前10時から午後10時まで", "午後11時"), ("1:40.91", "in 1:40.91", "1:40.81"),
]  # fmt: skip
PERHAPS = [
    ("14:30", "at 2:30", "15:30"), ("2:30 pm", "at 2:30", "3:30 pm"), ("14:05", "The train at 14.05", "14:50"), ("8.30", "at 8:30", "9.31"),
    ("19:00", "à 19 h", "18:00"), ("19:30", "в 19 часов 30 минут", "18:30"),
    ("8:30", "um 8 Uhr 30 begann es", "9:30"), ("2:03:23", "in 2h 03m 23s", "2:03:32"), ("2:03:23", "in 2 hours, 3 minutes and 23 seconds", "2:03:32"), ("3:43", "in 3 min 43 s", "3:34"),
    ("14:30", "at 1430 hours", "14:33"), ("14 h", "at 14:00", "15 h"), ("19", "at 7 p.m.", "18"), ("7 a.m.", "waren 7 am Ende", "8 a.m."), ("0:00", "um 24 Uhr", "1:00"),
    ("8 p.m.", "at eight", "9 p.m."), ("20:00", "at 8", "21:00"), ("12:00", "12 Uhr abends", "13:00"), ("8 Uhr abends", "um 8 Uhr", "9 Uhr abends"), ("13:00", "夜1時", "14:00"),
    # Lengths of time and results, which have a colon too.
    ("90分", "1時間30分", "80分"), ("3分26秒", "3:26", "4分27秒"), ("90 Minuten", "1 Std. 30 Min.", "80 Minuten"), ("90 минут", "1 ч. 30 мин.", "80 минут"), ("225 seconds", "in 3:45", "235 seconds"), ("3:45", "in 225 seconds", "3:46"), ("1:40.91", "1 min 40.91 s", "1:40.81"),
    ("24:22", "24-22", "24:23"), ("1:20", "1 to 20", "1:21"), ("20-18", "20:18", "21-19"),
    # A whole number and a fraction.
    ("90 minutes", "in 1½ hours", "80 minutes"), ("35 mm", "3½ cm", "45 mm"), ("30 months", "2½ years", "40 months"), ("90 minutes", "in 1 ½ hours", "80 minutes"), ("1½", "1 1/2 cups", "1¾"), ("90 minutes", "1 1/2 hours", "80 minutes"), ("120 months", "10¹ years", "130 months"),
    ("250 mg/l", "0.25 g/l", "350 mg/l"), ("2.3万亿", "は2兆3000億", "2.4万亿"),
    # The same amount in another unit.
    ("0.9 seconds", "in 900 ms", "0.8 seconds"), ("250 ms", "in 0.25 s", "520 ms"), ("1.5 kg", "of 1500 g", "15 kg"), ("2,500 g and 0.5", "of 2.5 kg", "25,000 g and 0.5"), ("2.5 m", "of 250 cm", "25 m"),
    ("1.5 hours", "in 90 minutes", "2.6 hours"), ("45 minutes", "in 0.75 hours", "75 minutes"), ("3 days", "in 72 hours", "13 days"), ("24 months", "for 2 years", "42 months"), ("105 minutes", "in 1 hour 45 minutes", "145 minutes"),
    ("105 minutes", "in 1 h 45", "145 minutes"), ("125 minutes", "in 2h05", "152 minutes"), ("1.5–2 hours", "in 90–120 minutes", "2.6–3 hours"), ("1,200 MW and 0.5", "of 1.2 GW", "12,000 MW and 0.5"), ("2,048 MB", "of 2 GB", "2,480 MB"),
    ("1.5 million kg", "of 1.5 thousand tonnes", "1.4 million kg"), ("1,5 t", "von 1.500 kg", "2,6 t"), ("0,75 kg", "von 750 g", "7,5 kg"), ("500 ml", "von 0,5 Litern", "50 ml"), ("800 grammes", "de 0,8 kg", "80 grammes"),
    ("2500 метров", "в 2,5 км", "5200 метров"), ("1500メートル", "長さ1.5キロメートル", "5100メートル"), ("30 min", "for ½ h", "50 min"), ("3 km", "of 3,245 m", "4 km"), ("90-minute", "a 1.5-hour film", "80-minute"), ("1.2 t", "1 200 kg", "2.1 t"),
    ("1.23兆", "は1兆2,300億", "1.32兆"), ("1.2兆", "は1兆2,340億", "1.3兆"), ("12,300億", "は1兆2,300億", "13,200億"), ("15.5", "of 15 ½ inches", "15.2"), ("1,250,000", "of 12,50,000", "1,520,000"),
]  # fmt: skip
NOTATIONS = [
    ("0.5", "add ½ cup", "0.7"), ("¼", "add 0.25 cups", "¾"), ("13¾", "13.75 inches", "13¼"), ("0.75 percentage points", "by ¾ percentage points", "0.57 percentage points"), ("5.5%", "by 5½%", "5.2%"), ("-0.5", "by -½", "-0.7"),
    ("2.5 million", "of 2½ million", "2.2 million"), ("1兆2,300億", "は1兆2,300億", "1兆3,200億"), ("35,000", "は3万5000人", "53,000"), ("3万5千", "は35,000人", "3万8千"), ("120,000,000", "は1億2,000万人", "102,000,000"), ("-35,000", "は -3万5000", "-53,000"),
    ("1,29 Milliarden", "von 1,29 Mrd. Euro", "1,29 Millionen"), ("1,29 Mrd.", "von 1,29 Milliarden", "1,29 Mio."), ("1200 Mio.", "von 1,2 Mrd Euro", "1300 Mio."), ("45.300.000", "von 45,3 Mio. Euro", "45.400.000"), ("12.500 und 0,5", "von 12,5 Tsd. Kunden", "125.000 und 0,5"),
    ("$1,200 million", "was $1.2bn", "$1,300 million"), ("340 mln", "of 340 million", "340 bln"), ("0.25 percentage points", "by 25 basis points", "0.52 percentage points"), ("25 Basispunkte", "um 0,25 Prozentpunkte", "52 Basispunkte"),
]  # fmt: skip


@pytest.mark.parametrize("claim, evidence, wrong", TIMES + NOTATIONS)
def test_other_notations_are_the_same_number(claim, evidence, wrong):
    assert list(relation(claim, evidence)) == ["same"]
    assert relation(wrong, evidence) == {}


@pytest.mark.parametrize("claim, evidence, wrong", PERHAPS)
def test_what_may_be_the_same_time_or_amount_is_unclear(claim, evidence, wrong):
    assert list(relation(claim, evidence)) == ["unclear"]
    assert relation(wrong, evidence) == {}


def test_the_number_of_a_claim_is_no_list():
    for evidence in ("6 of 8", "4,8 % und 6,2 %", "5,8 und 6"):
        assert relation("8,6 %", evidence) == {}, evidence
        assert N.compare_numbers(one("8,6"), N.read_numbers(evidence)[0]) is None, evidence
    assert relation("38", "417,38") == {"unclear": "417,38"} and relation("100,200,300", "100, 200 and 300") == {"unclear": "100, 200 and 300"}
    assert relation("4,5 млн", "96,3 млн, 215,4 тыс") == {}
    number = one("8,6")
    assert (number.others, number.fields) == ((8, 6), (8, 6)) and N.turned(number).fields == (-8, -6)


def test_a_unit_written_out_is_its_letter_and_a_joined_time_a_length():
    for claim, evidence, expected in (
        ("6,87 Metern", "6,87 m weit", "same"), ("6,87 m", "6,87 Metern", "same"), ("5 tonnes", "5 t of it", "same"), ("-5 m", "-5 metres", "same"), ("5 metres", "-5 m", "unclear"), ("5 metres", "$5 m", "unclear"), ("5 m", "$5 m", "same"), ("5 metres", "5 m euros", "unclear"), ("5 metres", "5 m EUR", "unclear"), ("5 m euros", "5 metres", "unclear"), ("5 metres", "5M", "unclear"), ("5 metres", "5 t", "unclear"), ("3⅓ hours", "3 hours", "unclear"), ("3⅓ metres", "3 metres", "unclear"),
        ("1.500 Metern", "1,5 m", "unclear"), ("6.9 metres", "6.87 m", "unclear"), ("5 million", "5 m", "unclear"), ("4 hours 21 minutes", "in 4h21", "same"), ("4h21", "in 4 hours 21 minutes", "same"), ("4 hours 21 minutes", "at 4:21", "unclear"), ("4 hours 21 minutes", "in 4h22", None), ("4h21", "um 4 Uhr 21 Gäste", "unclear"),
    ):  # fmt: skip
        numbers, index = N.read_numbers(evidence), N.NumberIndex(evidence)
        for wanted in N.read_numbers(claim)[-1:]:
            found = index.relation(wanted)
            assert (found and found[0]) == expected, (claim, evidence)
            assert expected in [N.compare_numbers(wanted, seen) for seen in numbers], (claim, evidence)


def test_a_list_without_blanks_is_one_in_a_claim_too():
    for claim, evidence, expected in (
        ("trials [12,15]", "trials 12 and 15", True), ("Groups 1,2 and 3", "Groups 1, 2 and 3", True), ("sections 13,14", "sections 13 and 14", True), ("Gruppen 1,2 und 3", "2 von 1", True), ("les 5,6 et 7", "5 ou 6", True), ("Groups 4,5 and 7", "groups 4 and 6", False), ("trials [12,15]", "trial 12", False), ("trials [12,15]", "trials 12 and 15; 2,5 %", True), ("Groups 5,6 and 7", "groups 4,5 and 6", True),
        ("grupos 1,2 y 3", "1 a 2", True), ("группы 1,2 и 3", "1 из 2", True), ("rows 13,14", "13 and 15", False), ("rows 13,14", "13 and 14, but 2,5 %", False), ("13,14 %", "13 and 14", False), ("13,14 kg", "13 and 14", False),
        ("about 8,6", "6 of 8", False), ("um 3,6 und 9 %", "3 und 6", True), ("um 3,6 und 9 %", "3 und 6; 0,5", False), ("um 3,6 und 9", "3 von 5; 0,5", False), ("um 3,6 und 9", "3 von 6; 0,5", True), ("um 8,6 und 9", "8 von 5; 0,5", False), ("1,02", "1 of 2", False),
    ):  # fmt: skip
        found = N.NumberIndex(evidence).relation(N.read_numbers(claim)[0])
        assert (found and found[0]) == ("unclear" if expected else None), (claim, evidence)


def test_a_list_in_the_evidence_is_no_certain_decimal():
    for claim, evidence, expected, shown in (
        ("12.2", "trials [12,15]", None, None), ("12", "trials [12,15]", "unclear", "12,15"), ("1", "trials 1,2 and 3", "unclear", "1,2"), ("1.2", "trials 1,2 and 3", "unclear", "1,2"), ("trials [12,15]", "trials [12,15]", "same", "12,15"), ("12,15 %", "trials [12,15]", "unclear", "12,15"),
        ("12.2", "trials [12,15], 3,5 of it", "unclear", "12,15"), ("12.3", "trials [12,15], 3,5 of it", None, None), ("12,2", "trials [12,15], rate 12,15 of it", "rounded", "12,15"), ("rate 12,15", "[12,15], rate 12,15 of it", "same", "12,15"), ("1500", "[12,15] of 1.500", "unclear", "1.500"), ("2", "trials [1,2,3]", "same", "2"), ("200", "sizes [1,200]", "same", "200"), ("1200", "1,200 and 300", "same", "1,200"), ("12,15 and 0.5", "[12,15]", "unclear", "12,15"),
    ):  # fmt: skip
        numbers, index = N.read_numbers(evidence), N.NumberIndex(evidence)
        found = index.relation(N.read_numbers(claim)[0])
        assert (found and found[0], found and evidence[slice(*found[1])]) == (expected, shown), (claim, evidence)
        relations = [N.compare_numbers(N.read_numbers(claim)[0], number) for number in numbers]
        assert next((name for name in ("same", "rounded", "unclear") if name in relations), None) == expected, (claim, evidence)
    assert N.NumberIndex("[12,15], rate 12,15 of it").relation(one("rate 12,15")) == ("same", (14, 19))


def test_what_stands_in_brackets_lets_no_wrong_number_pass():
    for claim, evidence in (
        ("-12.2", "95% CI [-12,15]"), ("-12.15", "95% CI [-12,15]"), ("-3.4", "CI [−3,4]"), ("0.1", "the range [0,1]"), ("12.2", "trials [ 12,15 ]"), ("12.2", "trials (12,15)"), ("12,2", "Quote (12,15); 3,5"), ("12.2%", "95% CI [12,15 %]"), ("12.2%", "95% CI (12,15%)"), ("12.2", "95% CI 12,15"), ("12.2", "CI: 12,15"),
        ("1990.2", "[1990,2000]"), ("5.1", "(5,10)"), ("10.5", "[10,5]"), ("10.5", "(10,5)"), ("12.2", "{12,15}"), ("12.2", "[12,15)"), ("3.5", "]3,5["), ("3.1", "F(3,12) = 4.2"), ("3120", "F(3,120) = 4.2"), ("12.2", "[12,15 mm]"), ("1.3", "[1.2,3.4]"), ("1.5", "[1,2; 3,4]"), ("2.3", "[1,2–3,4]"), ("5.12", "[05,12]"),
    ):  # fmt: skip
        found = N.NumberIndex(evidence).relation(one(claim))
        assert found is None or found[0] in ("unclear", "named"), (claim, evidence)
        assert not {"same", "rounded"} & {N.compare_numbers(one(claim), seen) for seen in N.read_numbers(evidence)}, (claim, evidence)


def test_what_stands_in_brackets_is_found_in_other_ways_to_write_it():
    for claim, evidence, expected in (
        ("from -12 to 15", "95% CI [-12,15]", "unclear"), ("-12 to -5", "[-12,-5]", "same"), ("0 to 1", "range [0,1]", "unclear"), ("[-12,15]", "CI from -12 to 15", "unclear"), ("[-12,15]", "[-12,15]", "same"), ("[-12,15]", "[-12, 15]", "unclear"), ("[-12, 15]", "[-12,15]", "unclear"), ("[-12;15]", "[-12,15]", "unclear"),
        ("(12,15)", "Quote 12,15", "unclear"), ("12,15", "Quote (12,15)", "unclear"), ("12,2", "Quote (12,15)", "unclear"), ("(12,2)", "Quote 12,15", "unclear"), ("12 % to 15 %", "CI [12,15 %]", "unclear"), ("[12,15 %]", "12 % to 15 %", "unclear"), ("12 %", "[12,15]%", "unclear"), ("[12,15 %]", "12 % to 14 %", None),
        ("p (0,05)", "p = 0,05", "same"), ("(45,0)", "45,0 of them", "same"), ("(74,3)", "74,3; 1,5", "unclear"), ("74,3", "(74,3); 1,5", "same"), ("74,3", "(74,3)", "unclear"), ("1.2 to 3.4", "[1.2; 3.4]", "same"), ("1.2", "[1.2,3.4]", "same"), ("3,4", "KI [1,2; 3,4]", "same"), ("1,2", "KI [1,2; 3,4]", "same"), ("1,2", "KI 1,2–3,4", "same"), ("[1.2, 3.4]", "KI [1,2; 3,4]", "same"),
        ("12-15", "[12-15]", "same"), ("[3,5]", "refs 3 and 5", "unclear"), ("120", "F(3,120) = 4.2", "unclear"), ("3,120", "the town (3,120)", "same"), ("3120", "the town (3,120)", "same"), ("45.12", "(45.12,-3.50)", "same"), ("2000", "[1990,2000]", "unclear"), ("CI 12,15", "12 to 15", "unclear"), ("12,15 Euro", "(12,15 Euro)", "same"), ("12,2 Euro", "(12,15 Euro)", "rounded"),
        ("100 to 250", "95% CI (100,250)", "unclear"), ("120.25", "95% CI (120,250)", "unclear"), ("1,234", "n (1,234)", "same"), ("1234", "CI 1,234–1,567", "same"), ("0,75", "r (0,75); 2,5", "same"), ("0,75", "r (0,75)", "unclear"),
        ("12,15", "(12,15 [3])", "same"), ("12,15", "x [3] 12,15 [4]", "same"), ("12,05", "[12,05]", "same"), ("0,14 [0,1]", "0,14", "same"), ("0,1", "Anteil [0,12]", "unclear"),
    ):  # fmt: skip
        found = N.NumberIndex(evidence).relation(N.read_numbers(claim)[0])
        assert (found and found[0]) == expected, (claim, evidence)


def test_two_decimals_with_an_and_are_no_list_where_a_text_or_a_word_shows_it():
    for claim, evidence, expected in (
        ("1,3", "zwischen 1,25 und 30 Euro", "rounded"), ("1.3", "zwischen 1,25 und 30 Euro", "rounded"), ("1,3", "entre 1,25 et 30 euros", "rounded"), ("1,3", "entre 1,25 y 30 euros", "rounded"), ("1,3", "между 1,25 и 30", "rounded"), ("1.3", "between about €1,25 and 30", "rounded"), ("1,5", "zwischen 1,5 und 10 Metern", "same"),
        ("1,2", "Werte 1,2 und 5; im Mittel 3,1", "same"), ("1,2", "Werte 1,2 und 5", "unclear"), ("1,3", "Werte 1,25 und 30", "unclear"), ("1,3", "Werte 1,25 und 30; 3,1", "rounded"), ("1.3", "[1,25]", None),
        ("Gruppen 1,2 und 3 um 2,5 %", "Gruppen 1, 2 und 3 um 2,5 %", "unclear"), ("Gruppen 1,2 und 3 um 2,5 %", "Gruppen 1 und 3 um 3,5 %", None), ("1,3 Millionen", "zwischen 1,25 und 30 Millionen", "unclear"), ("1,4 Millionen", "zwischen 1,25 und 30 Millionen", None), ("1,3 Millionen", "1,25 Tausend", None), ("zwischen 1,2 und 3", "1, 2 und 3; 0,5", None),
    ):  # fmt: skip
        found = N.NumberIndex(evidence).relation(N.read_numbers(claim)[0])
        assert (found and found[0]) == expected, (claim, evidence)


def test_the_parts_of_a_list_keep_the_sign_of_the_first():
    for text, parts in (("-5,10 and 12", [-5, 10]), ("[−3,4]", [-3, 4]), ("[12,15 %]", [12, 15]), ("(5,3)", [5, 3]), ("F(3,120)", [3, 120]), ("12,15", []), ("1 234,5", [])):
        assert [part.value for part in N.parts_of_list(N.read_numbers(text)[0])] == parts, text


def test_hours_behind_a_comma_are_hours():
    for text, seconds in (("2 h, 3 h and 4 h", None), ("2 h and 3 h", None), ("2 h 3 h", None), ("2 h, 30 patients", None), ("2 h, 5 min", 7500), ("2 hours and 5 minutes", 7500), ("5 min, 3 s", 303), ("5 min and 3 people", None), ("2 h 30", 9000)):
        assert N.read_numbers(text)[0].seconds == seconds, text
    assert relation("2:03", "walks of 2 h, 3 h and 4 h") == {} and list(relation("3:00", "walks of 2 h, 3 h and 4 h")) == ["unclear"]


def test_what_several_numbers_say_together_is_shown_with_all_of_them():
    for claim, evidence, shown in (
        ("90分", "作業は1時間30分かかった。", "1時間30分"), ("24:22", "Endstand 24-22.", "24-22"), ("90 minutes", "It took 1 h 30 min.", "1 h 30 min"), ("3:45", "in 3 min 45 s flat", "3 min 45 s"), ("4h21", "in 4 hours 21 minutes", "4 hours 21 minutes"), ("sections 13,14", "See 13 and 14.", "13 and 14"), ("sections 13,14", "See 13 of them, and then all 14.", "13"),
        ("8:30", "um 8 Uhr 30 Gäste", "8 Uhr 30"), ("8:00", "um 8 Uhr 30 Gäste", "8"), ("14:00", "à 14 h le", "14"), ("5 p.m.", "at 5 in the evening, or 5", "5"), ("2:03:23", "1.5; 2h 03m 23s", "2h 03m 23s"),
    ):  # fmt: skip
        relation_, place = N.NumberIndex(evidence).relation(N.read_numbers(claim)[0])
        assert relation_ in ("unclear", "same") and evidence[slice(*place)] == shown, (claim, evidence)


def test_a_date_is_read_before_the_time_behind_it():
    assert read("2026-1-2 o'clock") == [("2026-1-2", "date", (2026, 1, 2))]
    assert read("on 2026-12-05 at 5 p.m.")[1] == ("5 p.m.", "time", (17, 0, None))


def test_a_point_in_front_of_three_digits_is_open_unless_a_text_shows_its_sign():
    for claim, evidence, expected in (
        ("1.500 Mio.", "1,5 Mio.", "unclear"), ("1.500 kg", "1,5 kg", "unclear"), ("1.500 kg", "1.5 kg", "same"), ("3.200", "3,2; 2,75", "unclear"), ("1.500", "1,5000", "unclear"), ("1.500", "1½", "unclear"), ("1.500", "1500", "unclear"), ("1.500", "1500 und 0.5", "unclear"),
        ("1.500", "1.500", "same"), ("1.500 %", "1.500%", "same"), ("1.500 und 0,5", "1,5", None), ("1.500 und 0,5", "1.500", "same"), ("1.500 and 0.5", "1.5", "same"), ("1.500", "2,5", None), ("1,500", "1500", "same"), ("1,500", "1.5", "unclear"),
        ("1.234", "1,2344", "unclear"), ("1.234", "1.2344", "rounded"), ("1.500", "1.498 Gäste", "unclear"), ("1500", "1.498 Gäste", "unclear"), ("1.500", "1498", "unclear"), ("1.500", "1398", None), ("12", "12.345", "unclear"), ("12", "12,345", None),
        # The same where the evidence has the open point.
        ("1,5 kg", "1.500 kg", "unclear"), ("1.5 kg", "1.500 kg", "unclear"), ("1,5 Mio.", "1.500 Mio.", "unclear"), ("1,50", "1.500", "unclear"), ("1,2 kg", "1.234 kg", "unclear"), ("1.2", "1.234 and 0.5", "rounded"), ("1.5", "1.500 of 12.75", "same"), ("1,5", "1.500 und 2,25", None),
        ("1,2 %", "1.234 %", "unclear"), ("1.234 %", "1.234%", "same"), ("1.500 m", "1.500 Metern", "same"), ("1,5 Metern", "1.500 m", "unclear"), ("1,6", "1.500", None), ("1500", "1,500", "same"),
    ):  # fmt: skip
        wanted, seen = N.read_numbers(claim)[0], N.read_numbers(evidence)[0]
        found = N.NumberIndex(evidence).relation(wanted)
        assert (found and found[0]) == expected == N.compare_numbers(wanted, seen), (claim, evidence)


def test_two_times_with_the_same_digits_are_told_apart():
    ways = {"午前{}時": 0, "上午{}点": 0, "{} a.m.": 0, "{}am": 0, "{} Uhr morgens": 0, "{} heures du matin": 0, "a las {} de la mañana": 0, "в {} утра": 0, "at {} in the morning": 0, "早上{}点": 0,
            "午後{}時": 12, "下午{}点": 12, "{} p.m.": 12, "{}pm": 12, "{} Uhr abends": 12, "{} heures du soir": 12, "a las {} de la tarde": 12, "в {} вечера": 12, "at {} in the evening": 12, "晚上{}点": 12}  # fmt: skip
    for one_way, start in ways.items():
        for other_way, end in ways.items():
            text = f"{one_way.format(10)}, {other_way.format(10)}"
            index = N.NumberIndex(text)
            for claim, hour in (("10:00 a.m.", 0), ("22:00", 12), ("午前10時", 0), ("10 Uhr abends", 12)):
                found = index.relation(one(claim))
                assert (found and found[0]) == ("same" if hour in (start, end) else None), (claim, text)


def test_a_unit_or_currency_behind_digits_rules_out_a_time():
    for text in ("7.30 euros", "7.30 Franken", "8.25 m", "7.30 points", "8.30 kg", "8.30 元", "$8.30", "-€5.50", "-$8.30", "-USD 7.45", "− € 8.30", "-US$8.30", "8.30 %", "8.30 minutes", "at 8 kg", "um 8 %", "at 8.5"):
        assert not N.read_numbers(text)[0].times, text
        assert relation("7:30", text) == relation("8.30 Uhr", text) == {}, text
    for text in ("8.30", "8.30 h", "8.30 с", "at 8", "waren 8 am Ende"):
        assert N.read_numbers(text)[0].times, text


def test_a_count_beside_the_part_of_a_day_stays_one():
    for text in ("We had 7 in the morning", "за 3 дня", "в 3 дня", "2 ночи"):
        assert [number.kind for number in N.read_numbers(text)] == ["number"], text


def test_a_scale_word_is_compared_with_a_scale_word():
    for claim, evidence, expected in (
        ("2.4 million", "2.4 billion", None), ("2.4 million", "2.4", "unclear"), ("2.4", "2.4 million", "unclear"), ("2.4 million", "2.4 bn", None), ("1.234 Millionen", "1234 Millionen", "unclear"),
        ("2.4 million", "2.4M", "unclear"), ("2.4 million", "2.4B", "unclear"), ("3 million", "2,3 million", None),
    ):  # fmt: skip
        found = N.NumberIndex(evidence).relation(one(claim))
        assert (found and found[0]) == expected == N.compare_numbers(one(claim), one(evidence)), (claim, evidence)
    assert not N.NumberIndex("45 Mio.").has_without_scale(one("45 Milliarden")) and N.NumberIndex("45,000").has_without_scale(one("45 million"))


@pytest.mark.parametrize(
    "text, times",
    [
        ("8.30 Uhr", [(8, 30)]), ("um 8 Uhr 30 Gäste", []), ("um 8 Uhr 30, dann", [(8, 30)]), ("8 Uhr 14.05", [(8, 0)]), ("25 Uhr", []), ("8.75 Uhr", []), ("2,5 Uhr", []), ("7am", [(7, 0)]), ("7 am.", [(7, 0)]),
        ("waren 7 am Ende", []), ("um 8 Uhr 5 Gäste", []), ("8 Uhr 5, dann", [(8, 5)]), ("um 7 abends", [(19, 0)]), ("de 5 a 8 de la mañana", [(5, 0), (8, 0)]), ("from 10 to 6 in the evening", [(10, 0), (18, 0)]), ("8 h 30 du soir", [(20, 30)]), ("3 часа дня", [(15, 0)]), ("1:40.91", [(0, 1)]), ("08:15,12", [(8, 15)]), ("1:40,91 min", [(0, 1)]), ("61:00.5", []), ("um 7 am Montag", []), ("at 7 am Monday", [(7, 0)]), ("13 pm", []), ("5 pm2", []), ("24h7", []), ("24 h", []), ("14 h 05", []), ("19.30 horas", []), ("las 19.30 h", [(19, 30)]),
        ("1430 hours", []), ("0930 hours", [(9, 30)]), ("98点", []), ("午後8点", [(20, 0)]), ("2点30分", [(2, 30)]), ("14時間", []), ("14時30分間", [(14, 0)]), ("10 to 6 pm", [(10, 0), (18, 0)]), ("7 to 9 p.m.", [(19, 0), (21, 0)]),
        ("7 to 9 a.m.", [(7, 0), (9, 0)]), ("A8 Uhr", []), ("1.8 Uhr", []), ("8h30m", [(8, 30)]), ("12H30", [(12, 30)]), ("C12H22", []), ("午前0:30", [(0, 30)]), ("午後2:30", [(14, 30)]), ("8 Uhr 30", [(8, 30)]), ("13:15 am Montag", [(13, 15)]),
    ],
)  # fmt: skip
def test_a_word_makes_a_number_a_time(text, times):
    assert [number.value[:2] for number in N.read_numbers(text) if number.kind == "time"] == times


def test_a_time_of_twelve_hours_can_be_in_the_other_half_of_the_day():
    for text, others in (("2:30", [(14, 30, None)]), ("12:30", [(0, 30, None)]), ("02:30", []), ("14:30", []), ("2:30 am", []), ("2:30:05", []), ("8 Uhr", [(20, 0, None)]), ("24:00", [(0, 0, None)])):
        assert list(one(text).others) == others, text


def test_a_rounded_number_may_have_another_sign_blanks_or_be_a_share():
    for claim, evidence, expected in (
        ("2.4%", "-2.41%", "unclear"), ("$1.2 million", "-$1.23 million", "unclear"), ("-2.4%", "2.41%", "unclear"), ("-2.4%", "-2.41%", "rounded"), ("2.5%", "-2.41%", None), ("2.4", "-2.41%", None),
        ("1200", "1 249", "unclear"), ("13 000", "12 950", "unclear"), ("13 000", "12950", "unclear"), ("1200", "1 251", None), ("1200", "-1 249", "unclear"), ("1200 %", "1 249 %", "unclear"), ("4", "3 ½", "unclear"),
        ("88.2%", "0.8823", "unclear"), ("88%", "0.8823", "unclear"), ("88.23%", "0.8823", "unclear"), ("88.3%", "0.8823", None), ("88.2%", "-0.8823", "unclear"), ("0.88", "88.23%", "unclear"), ("0.88 m", "88.23%", None), ("2", "180%", None), ("33%", "⅓", "unclear"),
    ):  # fmt: skip
        wanted, seen = one(claim), one(evidence)
        found = N.NumberIndex(evidence).relation(wanted)
        assert (found and found[0]) == expected == N.compare_numbers(wanted, seen), (claim, evidence)


def test_a_year_of_two_digits_is_a_doubt():
    assert relation("2026", "Opened: 25.12.26.") == {"unclear": "25.12.26"} and relation("2025", "Opened: 25.12.26.") == {}
    assert N.compare_numbers(one("2026"), one("25.12.26")) == "unclear" and relation("2026", "25.12.2026") == {"same": "2026"}


def test_the_german_billion_may_be_a_trillion():
    for claim, evidence, expected in (("1 trillion", "1 Billion", "unclear"), ("1 billion", "1 Billion", "same"), ("1 trillion", "1 billion", None), ("1 Billion", "1 trillion", "unclear"), ("2 trillion", "1 Billion", None), ("1 trillion", "1 Billionen", "same")):
        found = N.NumberIndex(evidence).relation(one(claim))
        assert (found and found[0]) == expected == N.compare_numbers(one(claim), one(evidence)), (claim, evidence)


def test_a_scale_word_may_stand_behind_a_hyphen():
    for text, value, written in (
        ("the $5-million plan", 5_000_000, "5-million"), ("a $1.9-trillion package", 1_900_000_000_000, "1.9-trillion"), ("5-Millionen-Programm", 5_000_000, "5-Millionen"), ("das 3-Mio.-Euro-Projekt", 3_000_000, "3-Mio"), ("a 5-million-year-old rock", 5_000_000, "5-million"),
        ("5-m boat", 5, "5"), ("5-k run", 5, "5"), ("a 5-millionth part", 5, "5"),
    ):  # fmt: skip
        number = one(text)
        assert (number.kind, number.value, number.text) == ("number", value, written), text
    assert read("a 5-percent rise") == [("5-percent", "percent", 5)] and read("5-Prozent-Hürde") == [("5-Prozent", "percent", 5)]
    assert relation("$5-million plan", "$5-billion plan") == {} and relation("$5-million plan", "costs $5 million") == {"same": "5 million"}


def test_a_currency_code_may_touch_the_digits():
    for text, value in (("EUR5 million", 5_000_000), ("USD100", 100), ("100USD", 100), ("-USD5", -5), ("−EUR5.5 million", -5_500_000), ("(GBP7)", 7), ("CHF1,200", 1200)):
        assert one(text).value == value, text
        assert not N.has_names_with_digits(text), text
    for text in ("CAD2024", "DKK1", "ZAR1", "BRL49653", "eur5", "XEUR5", "EURO5", "IUSD100", "USDA100"):
        assert read(text) == [], text
    assert relation("€5 million", "It cost EUR5 million") == {"same": "5 million"} and relation("EUR5 million", "EUR7 million") == {}
    assert relation("-$5", "a loss of -EUR5 in all") == {"same": "-EUR5"} and relation("€5.30", "at EUR5.30") == {"same": "5.30"}
    assert not one("EUR8.30").times


def test_a_year_may_stand_behind_a_prefix():
    for prefix in ("mid", "Mid", "early", "late", "pre", "post", "mi"):
        assert read(f"in {prefix}-2021 it") == [("2021", "number", 2021)], prefix
        assert relation(f"in {prefix}-2021 it", f"in {prefix}-2020 it") == {}, prefix
    for text in ("COVID-19", "Expo-2020", "Boeing-747", "amid-2021", "mid-20", "mid-2021.5", "mid-20210", "mid-3021", "pre-1700", "pre-5"):
        assert read(text) == [], text


def test_a_fraction_that_no_decimal_is_can_be_found():
    for claim, evidence, expected in (("⅓", "⅓ of them", {"same": "⅓"}), ("⅓", "1/3 of them", {"same": "1/3"}), ("⅓", "11/3 and 1/30 and 1/3/4", {}), ("⅓", "it was 2 1/3", {"unclear": "2 1/3"}), ("⅓", "⅔ of them", {}), ("0.33", "⅓ of them", {"rounded": "⅓"}), ("½", "1/2 of them", {"same": "1/2"}), ("½", "0.5", {"same": "0.5"}), ("⅓ million", "333,333", {})):
        assert relation(claim, evidence) == expected, (claim, evidence)
    assert N.is_endless_fraction(one("⅓")) and N.is_endless_fraction(one("-⅔")) and not N.is_endless_fraction(one("½")) and not N.is_endless_fraction(one("3⅓"))


def test_a_day_behind_a_month_may_be_a_count():
    for text, count in (("In March 12 patients came", 12), ("In May 20 people", 20), ("on March 12, it", None), ("on March 12 it was", None), ("on March 12 and later", None), ("12 March patients", None), ("In March 12th patients", None), ("March 12, 2020 patients", None), ("In May 2020 patients", None)):
        found = N.count_behind_month(N.read_numbers(text)[0], text)
        assert (found and found.value) == count, text
        assert found is None or text[found.start : found.end] == str(count)
    assert N.has_small_number_words("Twelve came") and N.has_small_number_words("zwölf") and N.has_small_number_words("十人") and not N.has_small_number_words("eine Person, one of them")


def test_german_words_for_large_numbers_are_seen():
    for text in ("zweihundert Personen", "dreitausend", "dreiundzwanzig", "fünfzehn", "hunderttausend", "neunzehnhundert", "deux cents", "двести", "两百人", "两千五百人", "一千两百人", "兩千人"):
        assert N.has_number_words(text), text
    for text in ("ein Jahrhundert", "die Zwanziger", "zwei Personen", "acht geben", "两个人", "两月"):
        assert not N.has_number_words(text), text


def test_parts_and_large_amounts_in_words_are_seen():
    for text in (
        "A third of them left.", "a tenth", "Two thirds left", "Thousands came", "hundreds of people", "tens of thousands", "Dozens left", "tenfold", "a two-fold rise", "quadrupled",
        "Tausende kamen", "Hunderte Menschen", "ein Drittel", "vierfach", "des milliers", "une centaine", "un tiers", "un dixième", "ein Fünftel", "una tercera parte", "miles de personas", "cientos", "un tercio", "сотни людей", "миллионы", "треть", "数千人", "何百人",
    ):  # fmt: skip
        assert N.has_number_words(text), text
    for text in ("The third place", "a third man came", "It is miles away", "several folders", "einfach", "Er war einmal", "le dixième jour", "первый раз", "以上です"):
        assert not N.has_number_words(text), text


def test_a_number_in_full_may_stand_in_a_table_without_its_zeros():
    for text, number, expected in (
        ("Revenue | 412.3 | 2,345 |", "412,300,000", True), ("Revenue | 1,234 |", "1,234,000", True), ("Revenue | 412.3 |", "412,400,000", False), ("It had 412.3 pages", "412,300,000", False),
        ("Table 2", "2,000", False), ("Table 25", "25,000,000", False), ("Revenue | 412.3 |", "412,300,001", False), ("Revenue | 412.3 |", "412,300,000%", False),
    ):  # fmt: skip
        assert N.NumberIndex(text).has_without_scale(one(number)) is expected, (text, number)


def test_a_text_names_the_scale_of_its_numbers():
    for text, expected in (
        ("Revenue ($m)", {6}), ("in thousands", {3}), ("in millions, except per share", {6}), ("(millions)", {6}), ("$ thousands", {3}), ("USD bn", {9}), ("USDm", {6}), ("$ m", {6}), ("in € m", {6}), ("m€", {6}), ("in £k and $bn", {3, 9}), ("($000s)", {3}), ("in 000s", {3}),
        ("Umsatz in Mio. €", {6}), ("Umsatz, Mio. €", {6}), ("TEUR", {3}), ("Umsatz in T€", {3}), ("en millones de euros", {6}), ("en miles de euros", {3}), ("en milliers", {3}), ("тыс. руб.", {3}), ("売上高（百万円）", {6}), ("亿元", {8}),
        ("Thousands of dollars", {3}), ("USD, millions", {6}), ("(£ 000)", {3}), ("в миллионах рублей", {6}), ("Umsatz Mio. €", {6}), ("T€ 4.911", {3}), ("m€ 4.91", {6}), ("(miles de euros)", {3}), ("en milliers d'euros", {3}),
        ("North: CHF 1'200'000. South: CHF 3’400’000.", set()), ("two billion dollars", set()), ("a million dollars", set()), ("deux millions d'euros", set()), ("Distance in miles", set()), ("(miles)", set()), ("Class B $4.91", set()), ("Product K $491", set()), ("5 miles de euros", set()),
        ("5 million people", set()), ("5 million euros", set()), ("$5 million", set()), ("It cost $5m", set()), ("5 m€", set()), ("850 T€", set()), ("24万人", set()), ("The $5-million plan", set()),
        ("A million people live there", set()), ("in a million years", set()), ("in T cells", set()), ("length in m", set()), ("It is 5 miles", set()), ("the man in the mill", set()),
    ):  # fmt: skip
        assert N._scales_named(text) == expected, text


def test_only_digits_of_one_number_make_up_a_composed_one():
    for text, values in (
        ("1兆2,300億5,000万", ["1230050000000"]), ("3万500", ["30500"]), ("3千5百", ["3500"]), ("2万5", ["2", "5"]), ("3万20000", ["3", "20000"]), ("5千5百万", ["5", "5"]), ("3万2024年", ["3", "2024"]), ("3万5,", ["3", "5"]),
        ("1.5万2000", ["1.5", "2000"]), ("3万", ["3"]), ("は３万５０００人", ["35000"]), ("3 ½", ["3.5"]), ("in 2020 ½", ["2020"]), ("3 ⅓", ["3.3333333333333333333333333333"]),
    ):  # fmt: skip
        assert [str(int(number.value)) if number.value == int(number.value) else str(number.value) for number in N.read_numbers(text)] == values, text
    assert N.number_meant(one("3½ million"), N.read_numbers("3.5 million")).text == "3.5 million" and N.NumberIndex("は3万5000人").meant(one("35000")).text == "3万5000"
    assert N.NumberIndex("x 1兆2,300億 y").relation(one("1兆2,300億")) == ("same", (2, 10))


def test_units_that_belong_to_something_else_name_no_amount():
    for text in ("5 km·h", "5 kmh", "5 m^2", "5 minus 3", "5 Metropolen"):
        assert N.read_numbers(text)[0].unit is None, text
    for claim, evidence in (("5000 m", "at 5 kmh"), ("1.5 kg", "of 1500 ml"), ("1.5 kg", "of 1500 in all"), ("1.5", "of 1500 g"), ("60 minutes", "in 1 hour 45 minutes")):
        assert relation(claim, evidence) == {}, (claim, evidence)
    for kind, size, *_ in N._UNIT_TABLE:
        assert Decimal(size) in N._SIZES[kind]
    for _, _, signs, _ in N._UNIT_TABLE:
        for sign in signs.split():
            assert one(f"5 {sign}").unit == N._unit_of(sign), sign


def test_times_in_words_are_seen():
    wanted = one("12:00")
    for text in ("at noon", "at half past eight", "at eight", "um acht Uhr", "um acht", "from eight to six", "в восемь", "к восьми", "halb neun", "Viertel nach neun", "à minuit", "huit heures", "las ocho y media", "в восемь часов", "полдень", "正午", "午後三時"):
        assert N.not_read(f"es {text} x").has_words_for(wanted), text
    for text in ("eight of them", "Vormittag", "Mittagessen", "acht Stunden", "半分", "at 8:00", "в два раза", "after two years"):
        assert not N.not_read(f"es {text} x").has_words_for(wanted), text


NOTATION_PIECES = [
    *(piece for pair in (*TIMES, *PERHAPS, *NOTATIONS) for piece in pair), "8,6", "8", "6", "417,38", "38", "12,50,000", "1430 hours", "2 h", "7", "19", "kg", "h", "Uhr", "p.m.", "½", "万", "30", "5", "-", "to", "9:58", "598 s", "5400 s",
]  # fmt: skip


def test_an_index_finds_other_notations_like_comparing_does():
    choose = random.Random(17)  # noqa: S311

    def text(most):
        between = choose.choice([["; "], [" ", "; ", ", ", "\n"], [" ", "", ",", "-", "\n"]])
        return "".join(
            choose.choice(NOTATION_PIECES) + choose.choice(between) for _ in range(choose.randrange(1, most))
        )

    seen = set()
    for _ in range(4000):
        evidence, claim = text(7), text(3)
        numbers, index = N.read_numbers(evidence), N.NumberIndex(evidence)
        assert all(one.end <= other.start for one, other in zip(numbers, numbers[1:], strict=False)), evidence
        words = "eight" in evidence
        for wanted in [*N.read_numbers(claim), *numbers]:
            if "date" in [number.kind for number in (wanted, *numbers)] or words:
                continue
            relations = {N.compare_numbers(wanted, number) for number in numbers}
            closest = next((name for name in ("same", "rounded", "unclear") if name in relations), None)
            found = index.relation(wanted)
            if closest is None and wanted.fields and found is not None and found[0] == "unclear":
                continue  # both parts of a list
            assert (found and found[0] != "named" and found[0] or None) == closest, (evidence, wanted)
            seen.add(closest)
    assert seen == {"same", "rounded", "unclear", None}


def test_words_for_a_place_are_read_in_five_languages():
    words = N._ordinal_words()
    for value, written in (
        (1, "first erste ersten premier première primero primera primer первый первая первого"), (2, "second zweite deuxième seconde segundo второй второе"), (3, "third dritten troisième tercer tercera третий третья третьего"),
        (5, "fifth fünften cinquième quinto пятый пятого"), (7, "seventh siebte septième séptimo седьмой"), (11, "eleventh elfte onzième undécimo decimoprimero одиннадцатый"), (13, "thirteenth dreizehnte treizième decimotercer тринадцатая"),
        (19, "nineteenth neunzehnten dix-neuvième decimonoveno девятнадцатого"), (20, "twentieth zwanzigste vingtième vigésimo двадцатый"), (21, "twenty-first einundzwanzigsten vingt-et-unième"), (22, "twenty-second zweiundzwanzigste vingt-deuxième"),
        (30, "thirtieth dreißigste dreissigsten trentième trigésimo тридцатого"), (48, "forty-eighth achtundvierzigste quarante-huitième"), (50, "fiftieth fünfzigste cinquantième пятидесятый"), (99, "ninety-ninth neunundneunzigste"), (100, "hundredth hundertste centième сотый"),
    ):  # fmt: skip
        for word in written.split():
            for form in (word, word.capitalize(), word.upper() if "ß" not in word else word):
                found = words.fullmatch(form)
                assert found is not None and found.lastgroup == f"n{value}", form
    for phrase, value in (("twenty first", 21), ("vingt et unième", 21), ("двадцать первого", 21), ("vigésimo primero", 21), ("девяносто девятый", 99)):
        assert words.fullmatch(phrase).lastgroup == f"n{value}", phrase
    for word in ("acht", "neun", "пяти", "last", "zehn", "ninety", "onze", "firstly", "minutes"):
        assert words.fullmatch(word) is None, word
    assert sorted(N._ordinals()) == list(range(1, 101))


def test_a_number_of_a_century_is_read_with_roman_and_other_signs():
    roman = "I II III IV V VI VII VIII IX X XI XII XIII XIV XV XVI XVII XVIII XIX XX XXI XXII XXIX XXX".split()
    assert [N._roman(written) for written in roman] == [*range(1, 23), 29, 30]
    assert N._roman("ХIХ") == 19  # with the Russian letter
    assert {N._roman(written) for written in ("IIX", "VX", "IIII", "IXI", "VV", "XIIX", "IVI")} == {0}
    ones = "一二三四五六七八九"
    for value in range(1, 100):
        ten, one = divmod(value, 10)
        written = ("" if not ten else "十" if ten == 1 else ones[ten - 1] + "十") + (ones[one - 1] if one else "")
        assert N._in_signs(written) == value, written
    assert N._in_signs("一二") == 0


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("the 18th and 19th centuries", {(1700, 1800), (1800, 1900)}), ("a late 19th-century house", {(1800, 1900)}), ("im 18. und 19. Jahrhundert", {(1700, 1800), (1800, 1900)}), ("Ende des 19. Jh. gebaut", {(1800, 1900)}),
        ("aux XVIIIe et XIXe siècles", {(1700, 1800), (1800, 1900)}), ("au 19e siècle", {(1800, 1900)}), ("en los siglos XVIII y XIX", {(1700, 1800), (1800, 1900)}), ("en el siglo diecinueve", {(1800, 1900)}), ("s. XIX", {(1800, 1900)}),
        ("в XVIII–XIX веках", {(1700, 1800), (1800, 1900)}), ("в 19 веке", {(1800, 1900)}), ("в 19-м веке", {(1800, 1900)}), ("19世紀", {(1800, 1900)}), ("二十一世纪", {(2000, 2100)}), ("the nineteenth century", {(1800, 1900)}),
        ("the eighteenth and nineteenth centuries", {(1700, 1800), (1800, 1900)}), ("au dix-neuvième siècle", {(1800, 1900)}), ("im neunzehnten Jahrhundert", {(1800, 1900)}), ("двадцатого века", {(1900, 2000)}), ("the 1st century", {(0, 100)}),
        ("the '80s", {(80, 89)}), ("the 1800s", {(1800, 1899)}), ("the 1990s", {(1990, 1999)}), ("the nineties", {(90, 99)}), ("in den neunziger Jahren", {(90, 99)}), ("in den 90er Jahren", {(90, 99)}),
        ("les années 90", {(90, 99)}), ("les années soixante-dix", {(70, 79)}), ("les années soixante", {(60, 69)}), ("los años noventa", {(90, 99)}), ("в 90-х годах", {(90, 99)}), ("90年代", {(90, 99)}), ("九十年代", {(90, 99)}),
        ("on 3 May 1876", {(1876, 1876)}), ("12,345 of 3.1876 and 18760", set()), ("in the 22nd century", set()), ("over nine centuries", set()), ("IIX века", set()), ("19 people a century later", set()),
    ],
)  # fmt: skip
def test_the_years_centuries_and_decades_of_a_text(text, expected):
    assert {period.years for period in N._periods_in(text)} == expected
    for period in N._periods_in(text):
        assert text[period.start : period.end].strip() == text[period.start : period.end] != ""


def test_how_a_century_or_decade_relates_to_years():
    for wanted, seen, expected in (
        ((1800, 1900), (1876, 1876), "rounded"), ((1800, 1900), (1890, 1899), "rounded"), ((1800, 1900), (1900, 1900), "unclear"), ((1800, 1900), (1800, 1800), "unclear"), ((1800, 1900), (1901, 1901), None), ((1800, 1900), (1800, 1899), "unclear"),
        ((1800, 1900), (1800, 1900), "same"), ((1800, 1900), (1700, 1800), None), ((1800, 1900), (90, 99), "unclear"), ((1800, 1899), (1876, 1876), "unclear"), ((1800, 1899), (1804, 1804), "rounded"), ((1800, 1899), (1800, 1900), "unclear"),
        ((1990, 1999), (1996, 1996), "rounded"), ((1990, 1999), (1990, 1990), "rounded"), ((1990, 1999), (1989, 1989), None), ((1990, 1999), (1900, 2000), None), ((1990, 1999), (90, 99), "unclear"), ((1990, 1999), (80, 89), None),
        ((90, 99), (1996, 1996), "unclear"), ((90, 99), (1986, 1986), None), ((90, 99), (1999, 1999), "unclear"), ((90, 99), (1990, 1999), "unclear"), ((90, 99), (90, 99), "same"), ((90, 99), (1900, 2000), None),
    ):  # fmt: skip
        assert N._compare_years(wanted, N._Period(0, 4, seen)) == expected, (wanted, seen)
    # Of a year that may count something, no more is certain.
    assert N._compare_years((1800, 1900), N._Period(0, 4, (1876, 1876), certain=False)) == "unclear"
    for part, year, expected in (
        ((0, 35), 1815, "rounded"), ((0, 35), 1840, "unclear"), ((0, 35), 1887, None), ((65, 100), 1887, "rounded"), ((65, 100), 1850, "unclear"), ((65, 100), 1812, None), ((30, 70), 1850, "rounded"), ((30, 70), 1899, None),
        ((0, 50), 1849, "rounded"), ((0, 50), 1851, None), ((50, 100), 1851, "rounded"), ((50, 100), 1849, None), ((-10, 10), 1799, "rounded"), ((-10, 10), 1855, None), ((0, 100), 1855, "rounded"),
    ):  # fmt: skip
        assert N._compare_years((1800, 1900), N._Period(0, 4, (year, year)), part) == expected, (part, year)
    # The years before Christ count backwards.
    for part, year, expected in (((0, 35), 1790, "rounded"), ((0, 35), 1710, None), ((65, 100), 1710, "rounded"), ((65, 100), 1790, None), (None, 1750, "rounded")):
        assert N._compare_years((1700, 1800), N._Period(0, 4, (year, year), early=True), part) == expected, (part, year)
    for part, year, expected in (((0, 35), 1991, "rounded"), ((0, 35), 1999, None), ((65, 100), 1998, "rounded"), ((65, 100), 1991, None), ((30, 70), 1995, "rounded")):
        assert N._compare_years((1990, 1999), N._Period(0, 4, (year, year)), part) == expected, (part, year)
        assert N._compare_years((90, 99), N._Period(0, 4, (year, year)), part) == (expected and "unclear"), (part, year)


def test_which_part_of_a_century_or_decade_is_named():
    for text, digits, expected in (
        ("in the early 19th century", "19", (0, 35)), ("at the beginning of the 19th century", "19", (0, 35)), ("in the first half of the 19th century", "19", (0, 50)), ("in the second half of the 1990s", "1990", (50, 100)), ("in the mid-1990s", "1990", (30, 70)), ("in the late 1990s", "1990", (65, 100)),
        ("Anfang des 19. Jahrhunderts", "19", (0, 35)), ("in der zweiten Hälfte des 19. Jahrhunderts", "19", (50, 100)), ("Ende der 1990er Jahre", "1990", (65, 100)), ("im späten 19. Jahrhundert", "19", (65, 100)), ("Mitte der 1990er", "1990", (30, 70)), ("au début du 19e siècle", "19", (0, 35)),
        ("à la fin des années 90", "90", (65, 100)), ("dans la première moitié du 19e siècle", "19", (0, 50)), ("a finales del siglo 19", "19", (65, 100)), ("a mediados de los años 90", "90", (30, 70)), ("в начале 19 века", "19", (0, 35)), ("во второй половине 19 века", "19", (50, 100)), ("в конце 1990-х годов", "1990", (65, 100)),
        ("in the first quarter of the 19th century", "19", (0, 25)), ("im dritten Viertel des 19. Jahrhunderts", "19", (50, 75)), ("dans le dernier tiers du 19e siècle", "19", (66, 100)), ("в последней четверти 19 века", "19", (75, 100)), ("in the closing years of the 19th century", "19", (65, 100)),
        ("19世紀初頭", "19", (0, 35)), ("19世紀の後半", "19", (50, 100)), ("19世纪末", "19", (65, 100)), ("1990年代半ば", "1990", (30, 70)), ("at the turn of the 20th century", "20", (-10, 10)), ("at the turn of the 19th and 20th centuries", "19", (90, 110)), ("at the turn of the 19th and 20th centuries", "20", (-10, 9)),
        ("um die Wende vom 19. zum 20. Jahrhundert", "19", (90, 110)), ("um die Wende vom 19. zum 20. Jahrhundert", "20", (-10, 9)), ("на рубеже 19 и 20 веков", "19", (90, 110)), ("на рубеже 19–20 веков", "20", (-10, 9)), ("the turn of the 19th century and 20 others", "19", (-10, 10)), ("in the 19th century", "19", None), ("In the end, 19th-century houses fell", "19", None),
        ("a late meal, 1990s style", "1990", None),
    ):  # fmt: skip
        start = text.index(digits)
        assert N._part_named(text, start, start + len(digits)) == expected, text


def test_what_looks_like_a_year_can_be_an_amount():
    for text, expected in (
        ("in 1876", [(True, False)]), ("built in 1876 by hand", [(True, False)]), ("1876, in May", [(False, False)]), ("(1876)", [(False, False)]), ("dates from 1712.", [(True, False)]), ("built: 1876", [(True, False)]), ("starb 1832.", [(True, False)]), ("im Mai 1876", [(True, False)]), ("in May 1876", [(True, False)]), ("from 1876 to 1881.", [(False, False), (False, False)]), ("1876–1881", [(False, False), (False, False)]),
        ("a population of about 1850.", [(False, False)]), ("rose by 1850.", [(False, False)]), ("fell from 1890 to 1850.", [(False, False), (False, False)]), ("between 1810 and 1850.", [(False, False), (False, False)]), ("Call 030-1850.", [(False, False)]), ("stieg um 1850.", [(False, False)]), ("about 450.", []), ("Around 450 were killed.", []),
        ("Of 1850 who voted", [(False, False)]), ("He sold 1850 there", [(False, False)]), ("Es kamen 1850 die nicht zahlten", [(False, False)]), ("in 985 by", [(True, False)]), ("in 985 cases", []), ("985 people", []), ("in '78 there", [(True, False)]), ("一七五〇年に", [(True, False)]), ("в 1876 г. и", [(True, False)]), ("в 1876 году", [(True, False)]), ("1876年", [(True, False)]), ("wurde 1893 gebaut", [(True, False)]), ("built in 1876 there", [(True, False)]), ("seit 1876 die Stadt", [(True, False)]), ("1876 die Stadt", [(False, False)]), ("en 1876 la ville", [(True, False)]),
        ("has 1850 inhabitants", [(False, False)]), ("In 1876 Bell came", [(False, False)]), ("1520 metres high", []), ("1520 m high", []), ("$1850 a year", []), ("1850 € im Monat", []), ("in 1750 BC", [(True, True)]), ("1750 v. Chr.", [(True, True)]), ("en 1750 av. J.-C.", [(True, True)]),
        ("в 1750 году до н. э.", [(True, True)]), ("紀元前1750年", [(True, True)]), ("公元前1750年", [(True, True)]), ("in 1750. BC is far", [(True, False)]),
        ("in 1750 or 1740 BC", [(True, True), (True, True)]), ("1750–1700 v. Chr.", [(True, True), (True, True)]), ("in 1994 the BC Lions won", [(True, False)]), ("in 1994 in Vancouver, BC", [(True, False)]),
        ("im 18. Jahrhundert v. Chr.", [(True, True)]), ("in the 18th century BC", [(True, True)]), ("au XVIIIe siècle av. J.-C.", [(True, True)]), ("el siglo XVIII a. C.", [(True, True)]), ("в XVIII веке до н. э.", [(True, True)]), ("the 1750s BC", [(True, True)]),
    ):  # fmt: skip
        assert [(period.certain, period.early) for period in N._periods_in(text)] == expected, text


def test_a_year_at_the_turn_of_a_named_part_of_a_decade_or_century():
    for text, claim, expected in (
        ("in the mid-seventies", "1975", "unclear"), ("in the mid-1970s", "1975", "unclear"), ("Mitte der 1970er Jahre", "1975", "unclear"), ("au milieu des années 70", "1975", "unclear"), ("a mediados de los años 70", "1975", "unclear"), ("в середине 1970-х годов", "1975", "unclear"), ("1970年代半ば", "1975", "unclear"),
        ("in the seventies", "1975", None), ("in the 1970s", "1975", None), ("in the mid-1970s", "1973", None), ("in the mid-1970s", "1985", None), ("in the 1970s", "1979", "unclear"),
        ("in the second half of the 18th century", "1750", "unclear"), ("in the second half of the eighteenth century", "1750", "unclear"), ("in the 18th century", "1750", None), ("в первой половине XIX века", "1850", "unclear"), ("en el siglo XVI", "1501", "unclear"), ("en el siglo XVI", "1600", "unclear"), ("en el siglo XVI", "1550", None),
        ("around the turn of the twentieth century", "1900", "unclear"), ("in the 18th century", "1850", None), ("in '86", "1986", "unclear"), ("in '86", "1987", None), ("'86'", "1986", None),
    ):  # fmt: skip
        found = N.NumberIndex(text).relation(one(claim))
        assert (found and found[0]) == expected, (text, claim)


def test_one_amount_in_two_systems_of_units():
    for claim, evidence, relation in (
        ("25.4 cm", "10 inches", "unclear"), ("10 inches", "25.4 cm", "unclear"), ("26.4 cm", "10 inches", None), ("8 km", "5 miles", "unclear"), ("50 km", "30 miles", "unclear"), ("51 km", "30 miles", None), ("90 cm", "3 ft", "unclear"), ("2.3 kg", "5 lbs", "unclear"), ("76 kg", "12 stone", "unclear"),
        ("405 ha", "1,000 acres", "unclear"), ("93 m²", "1,000 square feet", "unclear"), ("100 km/h", "62 mph", "unclear"), ("28 m/s", "100 km/h", "unclear"), ("3.8 litres", "1 gallon", "unclear"), ("110 kW", "150 PS", "unclear"), ("3.6 MJ", "1 kWh", "unclear"), ("2.1 bar", "30 psi", "unclear"), ("500 kcal", "2,092 kJ", "unclear"),
        ("37 °C", "98.6 °F", "unclear"), ("98.6 degrees Fahrenheit", "37 degrees Celsius", "unclear"), ("-15 °C", "5 °F", "unclear"), ("15 °C", "5 °F", None), ("-40 °C", "-40 °F", "same"), ("63 °F", "35 °C", None), ("38 °C", "98.6 °F", None), ("1.5 kg", "3 Pfund", "unclear"), ("1.36 kg", "3 Pfund", "unclear"), ("1.36 kg", "3 pounds", "unclear"), ("1.5 kg", "3 pounds", None),
        ("7.2 tonnes", "72 quintaux", "unclear"), ("120 000 litres", "1 200 hectolitres", "unclear"), ("100 ha", "1500亩", "unclear"), ("3,800 litres", "1,000 US gallons", "unclear"),
        ("90 days", "3 months", "unclear"), ("12 months", "365 days", "unclear"), ("26 weeks", "6 months", "unclear"), ("70 days", "3 months", None), ("20 years", "2 decades", "unclear"), ("490,000 grams", "1.450 Pfund", None), ("1,800 mph", "360 m/s", None),
    ):  # fmt: skip
        index = N.NumberIndex(f"it was {evidence} there")
        found, wanted = index.relation(one(claim)), one(claim)
        assert (found and found[0]) == relation == N.compare_numbers(wanted, one(evidence)), (claim, evidence)


def test_every_unit_is_known_by_its_own_names():
    for kind, size, _, names in N._UNIT_TABLE:
        for name in ("km/h", "miles per hour", "square feet", "nautical miles", "degrees Celsius", "° F", "Stundenkilometer", "mètres carrés", "квадратных метров"):
            if re.fullmatch(names, name) is not None:
                assert one(f"5 {name}").unit == (kind, Decimal(size)), name
    assert [one(f"5 {name}").unit for name in ("mètres carrés", "mètres cubes", "metres per second", "л.с.", "miles per hour", "miles")] == [
        ("area", Decimal(1)), ("volume", Decimal(1000)), ("speed", Decimal(3600)), ("power", Decimal("735.49875")), ("speed", Decimal("1609.344")), ("length", Decimal("1609.344")),
    ]  # fmt: skip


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


def test_a_year_is_not_rounded():
    for wanted, seen, relation in (("2020", "2019", "unclear"), ("2000", "1998", "unclear"), ("2000", "1,998", "rounded"), ("2,000", "1998", "rounded"), ("1500", "1498", "rounded"), ("2,020", "2,019", "rounded"), ("2020", "2020", "same")):
        assert N.compare_numbers(one(wanted), one(seen)) == relation, (wanted, seen)
        assert N.NumberIndex(f"in {seen} it").relation(one(wanted))[0] == relation, (wanted, seen)
    assert N.NumberIndex("in 2019, and 2,019 of them").relation(one("2020")) == ("rounded", (13, 18))


def test_two_digits_behind_a_year_are_a_year():
    for text, year in (("2020-24", 2024), ("in 2019–20", 2020), ("2020/21", 2021), ("1999/00", 2000), ("2020-19", None), ("2020/20", None), ("2020 24", None), ("12020-24", None), ("20.2020-24", None), ("2020-245", None)):
        number = N.read_numbers(text)[-1]
        found = N.full_year(number, text)
        assert (found and int(found.value)) == year, text
        assert found is None or (found.start, found.end, text[found.start : found.end]) == (number.start, number.end, number.text)
    assert N.full_year(one("24"), "24") is None
    for year, text, expected in ((2021, "in 2020/21", True), (2000, "1999/00", True), (2021, "２０２０/２１", True), (2024, "２０２０－２４", True), (2021, "2020/210", False), (2021, "2021/21", False), (1921, "2020/21", False), (21, "2020/21", False), (2022, "2020/21", False)):
        assert N.not_read(text).has_year(one(str(year))) is expected, (year, text)
    assert N.not_read("2019/20 and 二〇二一年").years == {(2019, 2020), (None, 2021)}
    assert N.not_read("一七五〇年").has_year(one("1750")) and not N.not_read("一七五〇年").has_year(one("1760"))
    assert N.not_read("二〇二〇年").has_year(one("2020")) and not N.not_read("2020/21").has_year(one("2,021"))
    for text, years in (("2019-2020", (2019, 2020)), ("2019 2020", None), ("1-2020", None), ("2019-2,020", None)):
        assert N.two_years(N.read_numbers(text)[-1], text) == years, text


def test_number_words_that_are_not_read_are_seen():
    whole, part = one("200"), one("50%")
    for text in ("two hundred", "A THOUSAND", "twenty-one", "half a million", "several dozen", "zweihundert", "Dreißig", "deux millions", "deux cents", "cent", "mille", "cien", "doscientas", "dos mil", "mil euros", "45 mil 300", "тысячи", "сорока", "сто", "пятьдесят", "三百", "二十", "一万", "二十三人"):
        unread = N.not_read(f"es {text} x")
        assert unread.has_words_for(whole) and not unread.has_words_for(one("May 2020")), text
    for text in ("two of them", "a third of", "a two-year study", "a one-time fee", "12 thousand", "3 mil", "mil-spec", "por mil habitantes", "pour mille", "5 тысяч", "12 Tausend", "12 per-cent", "двенадцать", "Jahrhundert", "die Zwanziger Jahre", "per cent", "pour cent", "por ciento", "5 cents", "a few cents", "not a cent", "each cent", "stock", "место", "十分", "一部", "十一月", "二〇二〇年", "5百万", "3千万", "third quarter"):
        assert not N.not_read(f"es {text} x").has_words_for(whole), text
    for text in ("half of", "one half", "two thirds", "a quarter of", "doubled", "twice as", "Hälfte", "ein halbes", "zwei Drittel", "doppelt", "la moitié", "trois quarts", "la mitad", "un tercio", "половина", "треть", "半分", "三分之二", "三分の二"):
        unread = N.not_read(f"es {text} x")
        assert unread.has_words_for(part) and unread.has_words_for(one("0.5")), text
    for text in ("the third quarter", "the first half of 2023", "a third trial", "half-life", "in half-year results", "double-blind", "twice daily", "two hundred", "behalf", "Halbjahr", "Doppelblindstudie", "Vierteljahr", "cuarto trimestre", "третий", "четверг", "четвертом", "上半年", "半導体"):
        assert not N.not_read(f"es {text} x").has_words_for(part), text


def test_a_number_can_have_its_scale_elsewhere():
    for wanted, text, expected in (
        ("1.2 million", "Revenue | 1,234 |", True), ("1.23 billion", "1,234", True), ("1.2 billion", "1,234,567", True), ("-1.2 million", "-1,234", True), ("1.3 million", "1,234", False),
        ("2 million", "in 2019", False), ("2 million", "in 2019 and 2,019", True), ("1.0 million", "1,024 pages", False), ("1.2 million", "1,234-page", False), ("1,200,000", "1,234", False), ("1.2M", "1,234", True), ("1.2 million", "1.234", True), ("€1.2bn", "1,234", True), ("1.2m", "in 2019", False), ("1.2 kg", "1,234", False), ("5%", "5", False), ("1.2 million", "", False),
    ):  # fmt: skip
        assert N.NumberIndex(text).has_without_scale(one(wanted)) is expected, (wanted, text)


def test_a_letter_behind_an_amount_of_money_is_its_scale():
    for text, written, value in (
        ("$4.9m", "4.9m", "4900000"), ("EUR 1.2 bn", "1.2 bn", "1.2E+9"), ("-£2.4tn", "-£2.4tn", "-2.4E+12"), ("USD100K", "100K", "100000"), ("45 M€", "45 M", "45000000"), ("5 m euros", "5 m", "5000000"), ("€5m/year", "5m", "5000000"),
        ("€5 m²", "5", "5"), ("€5 m / year", "5", "5"), ("€30 t per hour", "30", "30"), ("a $20 T-shirt", "20", "20"), ("$20 B&B", "20", "20"), ("5 m", "5", "5"), ("100 m CHF 5", "100", "100"),
    ):  # fmt: skip
        number = N.read_numbers(text)[0]
        assert (number.text, number.value) == (written, Decimal(value)), text


def test_an_index_finds_amounts_of_money_as_a_comparison_does():
    ways = ["$4.9m", "€4.91 million", "$1.2k", "$1,234", "4,9 M€", "5m euros", "$5 m per year", "$50M", "50M", "-$3.5m", "4.9m", "£2.4tn", "£2,412 billion", "5 t", "$20 T-shirt", "12 000", "12.345", "1958", "12.03.58"]  # fmt: skip
    for text in (f"{one_way} and {other}." for one_way in ways for other in ways):
        index, seen = N.NumberIndex(text), N.read_numbers(text)
        for way in ways:
            wanted = N.read_numbers(way)[0]
            kinds = {N.compare_numbers(wanted, number) for number in seen} - {None}
            best = next((kind for kind in ("same", "rounded", "unclear") if kind in kinds), None)
            found = index.relation(wanted)
            assert (found and found[0]) == best, (way, text)


def test_numbers_that_overlap_are_read_once():
    assert [number.text for number in N.read_numbers("２ 1/3 ½3")] == ["２ 1/3", "½"]


def test_times_are_worked_out_only_for_a_number_that_can_be_one(monkeypatch):
    unread, worked_out = N.not_read("from 8:00 to 22:00"), []
    monkeypatch.setattr(N, "_times_in", lambda text, read=N._times_in: worked_out.append(text) or read(text))
    assert not unread.has_times_apart(one("14%"), "14%") and not unread.has_times_apart(one("14"), "14 people")
    assert not worked_out and N.times_apart([]) == []
    assert unread.has_times_apart(N.read_numbers("14 hours")[0], "14 hours") and len(worked_out) == 1


def test_the_size_of_each_unit():
    """Each size is written here once more, from tables of units, so that a wrong one in the module is seen."""
    metric = {  # kind: the size of its first unit, and how many of that each other one has
        "speed": {"km/h": 1, "m/s": "3.6", "mph": "1.609344", "kn": "1.852"},
        "volume": {"l": 1, "ml": "0.001", "cl": "0.01", "dl": "0.1", "hl": 100, "m³": 1000, "barrels": "158.987294928", "gallons": "3.785411784"},
        "area": {"m²": 1, "сотки": 100, "ha": 10_000, "km²": 1_000_000, "sq ft": "0.09290304", "acres": "4046.8564224", "square miles": "2589988.110336", "坪": "3.305785123966942148760330579"},
        "length": {"m": 1, "nm": "1e-9", "µm": "1e-6", "mm": "0.001", "cm": "0.01", "km": 1000, "inches": "0.0254", "feet": "0.3048", "fathoms": "1.8288", "yards": "0.9144", "versts": None, "вёрст": "1066.8", "nautical miles": 1852, "miles": "1609.344"},
        "mass": {"g": 1, "mg": "0.001", "µg": "1e-6", "kg": 1000, "斤": 500, "Pfund": 500, "Zentner": 50_000, "Doppelzentner": 100_000, "пудов": "16380.4964", "t": 1_000_000, "tonnes": 1_000_000, "tons": "907184.74", "ounces": "28.349523125", "pounds": "453.59237", "stone": "6350.29318"},
        "time": {"s": 1, "ms": "0.001", "min": 60, "h": 3600, "days": 86_400, "weeks": 604_800},
        "months": {"months": 1, "years": 12, "decades": 120, "centuries": 1200, "millennia": 12_000},
        "power": {"kW": 1000, "MW": 1_000_000, "horsepower": "745.69987", "PS": "735.49875"},
        "energy": {"kWh": 1000, "MWh": 1_000_000, "kJ": "0.2777777777777777777777777778", "MJ": "277.7777777777777777777777778", "kcal": "1.162222222222222222222222222"},
        "pressure": {"kPa": 1000, "hPa": 100, "mbar": 100, "bar": 100_000, "psi": "6894.757", "mmHg": "133.322"},
    }
    for kind, units in metric.items():
        for unit, size in units.items():
            number = N.read_numbers(f"It has 7 {unit} in all.")[0]
            if size is None:
                assert number.unit is None, unit
            else:
                first = Decimal(1000) if kind == "speed" else Decimal(1)
                assert number.unit == (kind, Decimal(size) * first), unit
    assert N._OTHER_SIZE == {("mass", Decimal(500)): ("mass", Decimal("453.59237")), ("mass", Decimal("907184.74")): ("mass", Decimal(1_000_000)), ("volume", Decimal("3.785411784")): ("volume", Decimal("4.54609"))}


def test_a_unit_behind_the_last_of_some_dimensions_is_that_of_all():
    inches = ("length", Decimal("0.0254"))
    for text, units in (("24 by 36 inches", [inches] * 2), ("24 by 36 by 48 inches", [inches] * 3), ("24 × 36 × 48 inches", [inches] * 3), ("24x36 inches", None), ("24 and by 36 inches", [None, inches]), ("24 by 36", [None, None])):
        found = [number.unit for number in N.read_numbers(text)]
        assert units is None or found == units, text


def test_whether_words_can_be_a_number_of_a_size():
    def may(text, written):
        return N._may_say(N.not_read(text), one(written))

    for text, right, wrong in (
        ("sixteen guests", (), ("1954", "45", "245")), ("forty-five guests", ("45", "95"), ("1945", "245", "45000")), ("two hundred guests", ("200", "240"), ("45", "1945", "20000")), ("two hundred and forty-five", ("245", "45"), ("1945",)),
        ("two thousand guests", ("2000", "2,450", "45,000", "250"), ("45",)), ("fifteen hundred guests", ("1500", "150"), ("45",)), ("half a million", ("500,000", "2,000,000"), ("1954", "45", "245", "12,000")),
        ("nineteen fifty-four", ("1954", "1950"), ("245",)), ("nineteen fifty", ("1950",), ("50", "1,950")), ("twenty twenty", ("2020",), ("202",)), ("nineteen oh five", ("1905",), ("190",)), ("seventeen seventy-six", ("1776",), ("176",)), ("fourteen ninety-two", ("1492",), ("492",)), ("ten sixty-six", ("1066",), ("106",)), ("zweitausendfünfhundert", ("2.500", "2,500"), ("45",)), ("tres mil doscientas", ("3.200",), ("45",)), ("eine Viertelmillion", ("250.000", "250,000"), ("1954", "45")),
        ("seize invités", ("16", "61"), ("1954", "160")), ("mille neuf cent cinquante", ("1950", "50"), ()), ("dix-neuf cent cinquante", ("1950", "950"), ()), ("neunzehnhundertfünfzig", ("1950", "950", "50"), ("45.000.000",)), ("zweitausend", ("2000", "2.000"), ("45",)),
        ("mil novecientos cincuenta", ("1950", "50"), ()), ("тысяча девятьсот пятьдесят", ("1950", "50"), ()), ("四十五人", ("45",), ("245", "1945")), ("二百四十五人", ("245", "45"), ("1945",)), ("一万人", ("10,000", "1000"), ("45",)),
    ):  # fmt: skip
        for written in right:
            assert may(text, written), (text, written)
        for written in wrong:
            assert not may(text, written), (text, written)
    assert may("thirty-six hundred", "3,600") and may("twenty-five hundred", "2.5 thousand") and not may("thirty-six of them", "3,600")
    for claim, text, expected in (
        ("the 20th century", "in nineteen fifty-four", True), ("the 1950s", "in nineteen fifty-four", True), ("the 18th century", "siebzehnhundertfünfzig gebaut", True), ("the 18th century", "en mil setecientos cincuenta", True), ("the 18th century", "mille sept cent cinquante", True), ("the 18th century", "в тысяча семьсот пятидесятом", True), ("the 16th century", "sixteen chapels", False), ("the 16th century", "two hundred people", False),
    ):  # fmt: skip
        assert N._may_say(N.not_read(text), N._with_years(N.read_numbers(claim)[0], claim)) is expected, (claim, text)
    # A part in words can be any percentage or number with decimals, as before.
    assert may("a third of them", "33%") and may("a third of them", "45%") and not may("three of them", "33%")


def test_the_part_of_a_century_that_a_text_names_has_to_fit():
    late, early, first_half, second_half = "the late 19th century", "the early 19th century", "the first half of the 19th century", "the second half of the nineteenth century"
    for claim, evidence, expected in (
        (late, early, ["unclear"]), (late, late, ["same"]), (late, "the 19th century", ["same"]), (late, second_half, ["same"]), (early, second_half, ["unclear"]), (first_half, second_half, ["unclear"]), ("the 19th century", second_half, ["same"]),
        (late, "from the early 19th century to the late 19th century", ["same"]), (late, "the early 19th century, and rebuilt in 1885.", ["rounded"]), ("the middle of the 19th century", second_half, ["same"]), ("the late 1980s", "the early 1980s", ["unclear"]), ("the late 1980s", "the late eighties", ["unclear"]),
        ("the late 5th century BC", "the early fifth century BC", ["unclear"]), ("the late 5th century BC", "the late fifth century BC", ["same"]),
        # Another year, decade or century in the evidence leaves a doubt.
        ("the 19th century", "in 1876.", ["rounded"]), ("the 19th century", "in 1876 and in 1881.", ["rounded"]), ("the 19th century", "in 1876 and in 1750.", ["unclear"]), ("the 19th century", "in 1876, of the 18th century", ["unclear"]), ("the 1950s", "in 1957, in the 20th century", ["rounded"]),
        ("the 19th century", "in 985 and in 1876.", ["unclear"]), ("the 19th century", "一七五〇年, in 1876.", ["unclear"]), ("the 1980s", "in the seventies and in 1985.", ["unclear"]), ("the 1980s", "in the 70s and in 1985.", ["unclear"]), ("the 1980s", "in '78 and in 1985.", ["unclear"]), ("the 1980s", "in '84 and in 1985.", ["rounded"]), ("the 1970s", "in '78 and in 1985.", ["unclear"]),
        ("the 18th century", "in 1750 BC.", ["unclear"]), ("the 5th century", "in 476.", ["rounded"]), ("the 19th century", "in 1876 with 985 people.", ["rounded"]), ("the turn of the 19th century", "in 1899.", ["unclear"]), ("the turn of the 19th century", "in 1801.", ["rounded"]), ("the turn of the 19th century", "in 1850.", []),
        ("the early 19th century", "founded in the early and rebuilt in the late 19th century", ["same"]), ("the 1950s", "in 1957, in the early 20th century", ["unclear"]), ("the late 19th century", "in 1885 and in 1820.", ["unclear"]), ("the 19th century", "in 1876 and in 1750 BC.", ["unclear"]), ("the 19th century", "nineteen rooms", []),
    ):  # fmt: skip
        number = next(one for one in N.read_numbers(claim) if one.kind == "number")
        found = N.NumberIndex(evidence).relation(N._with_years(number, claim))
        assert ([] if found is None else [found[0]]) == expected, (claim, evidence)


def test_which_years_end_a_century_a_decade_or_a_part_of_one():
    for text, right, wrong in (
        ("the 19th century", (1800, 1801, 1900), (1802, 1850, 1899)), ("the 1970s", (1970, 1971, 1979, 1980), (1972, 1975, 1978, 1981)), ("the turn of the XIX and XX centuries", (1900,), (1800,)), ("the late 19th century", (1900,), (1800, 1801, 1875)), ("the early 19th century", (1800, 1801), (1900, 1825)), ("the mid-seventies", (1975,), (1970, 1974, 1976, 1979)),
        ("the first half of the 19th century", (1800, 1801, 1850, 1851), (1900, 1825)), ("the second half of the 19th century", (1850, 1851, 1900), (1800, 1801, 1875)), ("the last quarter of the 19th century", (1875, 1876, 1900), (1800, 1850)), ("the middle third of the 19th century", (1833, 1834, 1867), (1820, 1800, 1900)),
        ("the end of the 21st century", (2100,), (2000, 2050)), ("the turn of the 20th century", (1900, 1901, 2000), (1950,)), ("the turn of the 19th and 20th centuries", (1900,), (1800, 1850, 2000)), ("the late 1980s", (1989, 1990), (1980, 1981, 1985)), ("the early 1980s", (1980, 1981), (1989, 1990)),
    ):  # fmt: skip
        index = N.NumberIndex(text)
        for year in right:
            assert index._at_a_turn(one(str(year))) is not None, (text, year)
        for year in wrong:
            assert index._at_a_turn(one(str(year))) is None, (text, year)


def test_how_far_from_a_named_part_a_year_is_a_doubt():
    # A third of a century or decade around it, and nothing around a half, a quarter or a third.
    for years, part, near, far in (((1800, 1900), (0, 35), 1851, 1853), ((1800, 1900), (65, 100), 1849, 1847), ((1990, 1999), (0, 35), 1995, 1996), ((1800, 1900), (0, 50), 1850, 1851), ((1800, 1900), (33, 67), 1833, 1832), ((1800, 1900), (75, 100), 1875, 1874)):
        assert N._compare_years(years, N._Period(0, 4, (near, near)), part) is not None, (years, part, near)
        assert N._compare_years(years, N._Period(0, 4, (far, far)), part) is None, (years, part, far)
