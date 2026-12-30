"""What a text says in words and in forms of its own: amounts, shares, places, days, and numbers that have a name."""

from __future__ import annotations

import decimal
import time
from decimal import Decimal
from pathlib import Path

import pytest

from tests._script_loader import load_isolated_module_uncached
from tests.test_core_decimal_settings import narrow

SCRIPTS = Path(__file__).resolve().parents[1] / "workspace-template" / "scripts"
CLAIMS = load_isolated_module_uncached("_core_words_under_test", SCRIPTS / "_core_claims.py")
W, N = CLAIMS._core_words, CLAIMS._core_numbers


def one(text):
    """The only number of a text."""
    (number,) = N.read_numbers(text)
    return number


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a day", [("time", 86400, "1")]), ("two weeks", [("time", 604800, "2")]), ("a fortnight", [("time", 604800, "2")]), ("half an hour", [("time", 3600, "0.5")]), ("an hour and a half", [("time", 3600, "1.5")]), ("two and a half years", [("months", 12, "2.5")]),
        ("a full day", [("time", 86400, "1")]), ("three quarters of an hour", [("time", 3600, "0.75")]), ("twenty-four hours", [("time", 3600, "24")]), ("a two-week trip", [("time", 604800, "2")]), ("a day-long trip", [("time", 86400, "1")]), ("a couple of days", [("time", 86400, "2")]),
        ("daily", [("time", 86400, "1")]), ("quarterly", [("months", 1, "3")]), ("half a kilometre", [("length", 1000, "0.5")]), ("five km", [("length", 1000, "5")]), ("a decade", [("months", 120, "1")]), ("two millennia", [("months", 12000, "2")]),
        ("eine halbe Stunde", [("time", 3600, "0.5")]), ("eineinhalb Jahre", [("months", 12, "1.5")]), ("eine Viertelstunde", [("time", 3600, "0.25")]), ("eine zweiwöchige Reise", [("time", 604800, "2")]), ("halbstündig", [("time", 3600, "0.5")]), ("ein Jahrzehnt", [("months", 120, "1")]),
        ("une demi-heure", [("time", 3600, "0.5")]), ("trois quarts d'heure", [("time", 3600, "0.75")]), ("un an et demi", [("months", 12, "1.5")]), ("une journée", [("time", 86400, "1")]), ("media hora", [("time", 3600, "0.5")]), ("hora y media", [("time", 3600, "1.5")]), ("once días", [("time", 86400, "11")]),
        ("полчаса", [("time", 3600, "0.5")]), ("полтора года", [("months", 12, "1.5")]), ("два с половиной часа", [("time", 3600, "2.5")]), ("сутки", [("time", 86400, "1")]), ("за час", [("time", 3600, "1")]), ("двухнедельный", [("time", 604800, "2")]), ("полугодовой", [("months", 12, "0.5")]),
        ("半年", [("months", 12, "0.5")]), ("一个半小时", [("time", 3600, "1.5")]), ("两年半", [("months", 12, "2.5")]), ("一時間半", [("time", 3600, "1.5")]), ("十二小时", [("time", 3600, "12")]), ("每天", [("time", 86400, "1")]),
        ("once a man", []), ("a few days", []), ("another day", []), ("at", []), ("the hour", []), ("today", []), ("Monday", []), ("an amount", []), ("some weeks", []), ("eintönig", []), ("半分", []),
    ],
)  # fmt: skip
def test_an_amount_in_words_is_read_with_its_unit(text, expected):
    found = W._amounts_said(f"it was {text} there" if text.isascii() else text)
    assert [(kind, size, str(count)) for kind, size, count, *_ in found] == expected


def test_shares_factors_and_days_in_words():
    for text, expected in (
        ("One in four people", {"0.25"}), ("three out of five patients", {"0.6"}), ("one in every ten", {"0.1"}), ("Nine out of 10 adults", {"0.9"}), ("one person in four", {"0.25"}), ("one in a thousand", {"0.001"}), ("one in 10,000", {"0.0001"}), ("every fourth patient", {"0.25"}),
        ("jeder vierte Mensch", {"0.25"}), ("Einer von vier Menschen", {"0.25"}), ("Un adulte sur quatre", {"0.25"}), ("Uno de cada cuatro", {"0.25"}), ("cinco de cada ocho", {"0.625"}), ("каждый четвёртый", {"0.25"}), ("Один из четырёх", {"0.25"}), ("四人に一人", {"0.25"}), ("每四个人中就有一人", {"0.25"}),
        ("one of the four", {"0.25"}), ("a dose of 50 mg", set()), ("an average of 12 days", set()), ("one in 2019", set()), ("five in four", set()), ("four", set()), ("in four cities", set()), ("every day", set()),
    ):  # fmt: skip
        assert set(map(str, W._shares_said(text))) == expected, text
    for text, expected in (("fourfold", {300, 400}), ("quadrupled", {300, 400}), ("vervierfacht", {300, 400}), ("4 times", {300, 400}), ("quatre fois", {300, 400}), ("cuatro veces", {300, 400}), ("в четыре раза", {300, 400}), ("四倍", {300, 400}), ("by a factor of 2.5", {150, 250}), ("in four", set()),
                           ("fourfold in a year", {300, 400}), ("vierfach im Jahr", {300, 400}), ("four times a day", set()), ("vier mal am tag", set()), ("quatre fois par jour", set()), ("четыре раза в день", set())):
        assert set(W.Words(text).rises) == expected, text
    for text, expected in (
        ("on the fifth of May", {(None, 5, 5)}), ("on May the fifth", {(None, 5, 5)}), ("am ersten Mai", {(None, 5, 1)}), ("le premier mai", {(None, 5, 1)}), ("le cinq mai", {(None, 5, 5)}), ("el cinco de mayo", {(None, 5, 5)}), ("пятого мая", {(None, 5, 5)}),
        ("the twenty-fourth of December", {(None, 12, 24)}), ("五月五日", {(None, 5, 5)}), ("十二月二十四日", {(None, 12, 24)}), ("二〇〇八年五月", {(2008, 5, None)}), ("令和3年4月", {(2021, 4, None)}), ("平成元年一月八日", {(1989, 1, 8)}),
        ("on Christmas Eve", {(None, 12, 24)}), ("on Christmas Day", {(None, 12, 25)}), ("Heiligabend", {(None, 12, 24)}), ("on New Year's Eve", {(None, 12, 31)}), ("元旦", {(None, 1, 1)}), ("in May", set()), ("it may be", set()), ("the fifth man", set()),
    ):  # fmt: skip
        assert W._days_said(text) == expected, text


def test_tenths_groups_and_forms_of_their_own():
    for text, expected in (
        ("three hundredths of a second", {"0.03"}), ("quatre dixièmes de point", {"0.4"}), ("drei Zehntel", {"0.3"}), ("две десятых", {"0.2"}), ("三成", {"0.3"}), ("3割", {"0.3"}), ("三割五分", {"0.35"}), ("打七折", {"0.7", "0.3"}), ("8.5折", {"0.85", "0.15"}), ("the top decile", {"0.1"}),
        ("完成", set()), ("tenth", set()),
    ):  # fmt: skip
        assert set(map(str, W._tenths_said(text.lower()))) == expected, text
    for text, expected in (("une quinzaine de maisons", {15}), ("два десятка", {20}), ("trois douzaines d'huîtres", {36}), ("medio centenar", {100}), ("half a dozen", {12}), ("two dozen", {24}), ("Zwei Dutzend", {24}), ("a score of people", {20}), ("a score of 45", set()), ("the score of the match", set()), ("the main hall", set())):
        assert W._groups_said(text) == expected, text
    for text, expected in (
        ("2.5 × 10⁴ copies", {"25000"}), ("3 x 10^11 stars", {"300000000000"}), ("1,5 · 10^-3 g", {"0.0015"}), ("at 48°30′ north", {"48.5"}), ("48° 30' 36\"", {"48.51"}), ("3.5 lakh families", {"350000"}), ("2 crore", {"20000000"}), ("1,50,000 lakh", {"15000000000"}),
        ("令和5年", {"2023"}), ("昭和三十九年", {"1964"}), ("平成元年", {"1989"}), ("Super Bowl XXXIV", {"34"}), ("Ludwig XIV. baute", {"14"}), ("25ベーシスポイント", {"0.25"}), ("25个基点", {"0.25"}), ("a CD and a DVD", set()), ("95% CI", set()), ("XV", {"15"}), ("昭和39年", {"1964"}), ("民国38年", {"1949"}), ("3 x 10 m", set()), ("IIX", set()), ("I am", set()),
    ):  # fmt: skip
        assert {format(value.normalize(), "f") for value in W._worked_out(text).values()} == expected, text


@pytest.mark.parametrize(
    "piece",
    ["four times ", "twice as ", "three times a week ", "100 a month ", "a month 100 ", "up 25% to 50 ", "a third to ", "1.2 to ", "1.5 million to ", "in '86 ", "in 476 ", "3分の2", "月租3", "1 March 2021 ", "a ", "half a ", "one in ", "two of ", "1st and ", "19th-", "XIX et ", "X", "5' ", "7 lb ", "two and a half ", "three quarters of ", "siglo ", "siglo XIX y ", "first and ", "twenty-", "一", "一人", "每一", "十人に", "半", "1990s ", "90年代", "полу", "zwei", "every first ", "May ", "the fifth of ", "25 per ", "25 per 1,000 ", "1876 ", "5 cents ", "5 kilometres per ", "im 1. und ", "25% ", "4-fold ", "2 years and ", "2 × 10^", "2°5′", "IV", "XL ", "3 lakh ", "三", "三成", "two dozen ", "mid ", "half of the ", "昭和三", "五月", "2 and a half "],
)  # fmt: skip
def test_reading_words_takes_linear_time(piece):
    text = piece * (60_000 // len(piece))
    said, index, started = W.Said((W.Words(text),)), N.NumberIndex(text), time.process_time()
    for wanted in map(one, ("14 days", "25%", "19 people", "0.25", "300%", "5 May", "36 hours", "9:30", "120", "0%", "1975")):
        said.in_words(wanted), said.in_another_form(wanted), said.adds_up_to(wanted), index.relation(wanted)
    said.beside(one("5"), text)
    said.beside(one("5"), "It makes 5 a month.")
    N._years_named(text)
    for claim in ("the late 19th century", "the 90s", "the 5th century"):
        number = N._with_years(N.read_numbers(claim)[0], claim)
        index._in_years(number), index._has_years_elsewhere(number)
    assert time.process_time() - started < 20


def test_for_which_time_an_amount_is_given():
    month, year, day = 2_629_800, 31_557_600, 86_400
    for text, expected in (
        ("100,000 cars a month", month), ("$100 per month", month), ("$100/month", month), ("$100 monthly", month), ("2.000 Stück im Monat", month), ("monatlich rund 2.000 Stück", month), ("100 par mois", month), ("100 al mes", month), ("100 штук в месяц", month), ("每月100台", month), ("毎月100台", month),
        ("1,200 cars a year", year), ("1,200 p. a.", year), ("annual sales of $1,200", year), ("an annual output of about 1,200 cars", year), ("1.200 pro Jahr", year), ("1200 par an", year), ("1200 al año", year), ("1200 в год", year), ("每年1200台", year), ("1,000 a day", day), ("1 000 par jour", day),
        ("60 litres per minute", 60), ("1 litre per second", 1), ("9 € je Stunde", 3600), ("$1,200 per quarter", 7_889_400), ("7,000 a week", 604_800),
        ("100 a. month", None), ("100 cars. A month later", None), ("100 of the cars that were sold here in the past for a month", None), ("100 a monthly", month), ("100 people", None), ("a year with 100 people", None), ("$100 a yearling", None),
    ):  # fmt: skip
        number = next(one for one in N.read_numbers(text) if one.kind != "time")
        assert W._time_of(number, text) == expected, text


def test_the_factors_of_a_text():
    for text, value, expected in (
        ("It has 96 of them, twice as many as before.", 96, {48, 192}), ("Sales doubled to 40.", 40, {20, 80}), ("Sales tripled to 60.", 60, {20, 180}), ("It rose fourfold to 80.", 80, {20, 320}), ("Es hat sich auf 40 verdoppelt.", 40, {20, 80}), ("Elles ont triplé, à 60.", 60, {20, 180}),
        ("Se duplicó a 40.", 40, {20, 80}), ("Они выросли втрое, до 60.", 60, {20, 180}), ("Staff was halved from 120.", 120, {60, 240}), ("人口倍増で80人。", 80, {40, 160}), ("It has 96 of them.", 96, set()), ("Doublet of 96.", 96, set()), ("It has 96 double rooms.", 96, set()), ("It meets twice a year, all 96.", 96, set()), ("They won the double before 96.", 96, set()), ("They met four times, all 96.", 96, set()), ("It is four times as much as 96.", 96, {24, 384}), ("It is four times those of May, when it had 96.", 96, {24, 384}), ("Утром пришло 96.", 96, set()),
        ("It has double the 96.", 96, {48, 192}), ("Es ist doppelt so viel wie 96.", 96, {48, 192}), ("Es el doble de 96.", 96, {48, 192}), ("C'est le double de 96.", 96, {48, 192}), ("It is twice this, 96.", 96, {48, 192}), ("Es sind zweimal so viele wie 96.", 96, {48, 192}),
    ):  # fmt: skip
        assert {found for found in W.Words(text).sums["number"] if found != value} == expected, text


def test_the_first_and_the_last_year_of_each_era():
    for era, first, last, of_last in (("明治", 1868, 1912, 45), ("大正", 1912, 1926, 15), ("昭和", 1926, 1989, 64), ("平成", 1989, 2019, 31), ("令和", 2019, 2026, 8), ("民国", 1912, 1949, 38), ("民國", 1912, 1949, 38)):
        assert W.Words(f"{era}元年に").forms == [first] == W.Words(f"{era}1年に").forms, era
        assert W.Words(f"{era}{of_last}年に").forms == [last], era


def test_how_often_something_takes_place_is_no_number_of_things():
    def beside(claim, text):
        return W.Said((W.Words(text),)).beside(next(one for one in N.read_numbers(claim)), claim)

    for claim, text, expected in (
        ("52 times a year", "a weekly paper", True), ("52 issues", "a weekly paper", True), ("53 times a year", "a weekly paper", False), ("52 copies", "a weekly paper", False), ("365 times a year", "a daily report", True), ("365 people", "a daily commute", False), ("26 issues", "a fortnightly", True), ("24 times a day", "hourly buses", True),
        ("12 issues", "a monthly", True), ("52 Ausgaben", "die wöchentliche Zeitung", True), ("52 numéros", "un hebdomadaire", True), ("52回", "毎週開かれる", True), ("52 times", "a daily report", False),
    ):  # fmt: skip
        assert beside(claim, text) is expected, (claim, text)
    # A majority is a percentage and no number of people.
    for claim, expected in (("50%", True), ("50 members", False), ("49%", False)):
        assert W.Said((W.Words("a majority voted for it"),)).in_words(N.read_numbers(claim)[0]) is expected, claim


def test_an_amount_for_another_time():
    for claim, text, expected in (
        ("It makes 100 a month.", "It makes 1,200 a year.", True), ("It makes 1,200 a year.", "It makes 100 a month.", True), ("It makes 101 a month.", "It makes 100 a month.", False), ("It makes 101 a month.", "It makes 1,200 a year.", False), ("It makes 23 a week.", "It makes 1,200 a year.", True), ("It makes 1,215 a year.", "It makes 100 a month.", False), ("It makes 100 of them.", "It makes 1,200 a year.", False), ("It makes 100 a month.", "It makes 1,200 of them.", False), ("It makes 100 a month.", "It made 1,200 of them in 2023.", True),
        ("It makes 400 a month.", "In the first quarter it made 1,200.", True), ("A year's rent is $1,200.", "The rent is $100 a month.", True), ("It made 1,200 in 2023.", "It makes 100 a month.", True), ("Heating costs 1,800 euros a year.", "The rent is 900 euros a month plus 150 euros for heating.", True), ("Im Vierteljahr sind es 150 Euro.", "Es sind 50 Euro im Monat.", True),
        ("年租金为36000元。", "月租为3000元。", True), ("会費は年6,000円です。", "会費は月500円です。", True), ("会費は年7,000円です。", "会費は月500円です。", False), ("104 times a year", "It comes out twice a week.", True), ("52 times a year", "It comes out twice a week.", False), ("156 times a year", "It comes out three times a week.", True), ("52 times a year", "It comes out once a week.", True), ("14 pills a week", "He takes two pills a day.", True), ("15 pills a week", "He takes two pills a day.", False), ("週に350台を生産する。", "毎日50台を生産する。", True), ("週に360台を生産する。", "毎日50台を生産する。", False),
    ):  # fmt: skip
        assert W.Said((W.Words(text),)).beside(next(one for one in N.read_numbers(claim) if one.kind == "number"), claim) is expected, (claim, text)


def test_a_rate_may_have_another_whole():
    for claim, text, expected in (
        ("2.5 per 100 people", "25 per 1,000 people", True), ("2.5 per 1,000 people", "250 per 100,000 people", True), ("3.5 per 1,000 people", "250 per 100,000 people", False), ("2,5 von 1.000 Menschen", "250 von 100.000 Menschen", True), ("25 per 1,000 people", "2.5% of them", True),
        ("25 per 1,000 people", "It was in 2.5 of them", False), ("25 people", "250 per 100,000 people", False),
    ):  # fmt: skip
        assert W.Said((W.Words(text),)).beside(N.read_numbers(claim)[0], claim) is expected, (claim, text)


def test_all_of_them_in_signs_needs_its_word():
    for text, expected in (("他们都同意", True), ("全部同意", True), ("全員が賛成", True), ("すべて賛成", True), ("首都很大", False), ("京都に行く", False), ("安全第一", False), ("全国大会", False), ("都市の人口", False)):
        assert (W._ALL_OF_THEM.search(text) is not None) is expected, text


def test_parts_by_name_with_their_places():
    for text, expected in (
        ("two thirds of it", [("2/3", "two thirds")]), ("a fifth more", [("1/5", "a fifth")]), ("half of it and a quarter", [("1/2", "half"), ("1/4", "a quarter")]), ("zwei drittel", [("2/3", "zwei drittel")]), ("tres cuartos", [("3/4", "tres cuartos")]), ("三分の二", [("2/3", "三分の二")]), ("3分の2", [("2/3", "3分の2")]), ("四分之一", [("1/4", "四分之一")]),
        ("la moitié et le tiers", [("1/2", "moitié"), ("1/3", "tiers")]), ("la tercera parte", [("1/3", "tercera parte")]), ("четверть людей", [("1/4", "четверть")]),
        ("the third quarter", []), ("a third", [("1/3", "a third")]), ("in third place", []), ("im dritten viertel", []), ("ein viertel", [("1/4", "ein viertel")]), ("the second half", []), ("im ersten quartal", []), ("die zweite hälfte", []), ("le dernier quart", []), ("three thirds", []), ("a halfling", []), ("in two", []),
    ):  # fmt: skip
        found = W._parts_by_name(text)
        assert [(str(value), text[start:end]) for value, start, end in found] == [(str(N._ARITHMETIC.divide(Decimal(part.split("/")[0]), Decimal(part.split("/")[1]))), words) for part, words in expected], text
    assert W._tenths_said("增长两成") == [Decimal("0.2")] == W._tenths_said("增长2成")


def test_what_can_be_worked_out_from_a_text():
    def sums(text):
        return {f"{value:.4f}".rstrip("0").rstrip(".") for value in W.Words(text).sums["number"]}

    for text, right, wrong in (
        # A part of a total, what is left, and of what it is the part. Years are no total.
        ("Half of the 600 left.", {"300", "1200"}, set()), ("A quarter of the 1,200 left.", {"300", "900", "4800"}, set()), ("30% of the 200 km are paved.", {"60", "140"}, set()), ("Half of it was done in 2018.", set(), {"1009", "4036"}), ("300, a quarter, left.", {"1200"}, set()),
        # Before and after a change.
        ("It rose 25% to 50.", {"40"}, {"62.5"}), ("It rose 25% from 40.", {"50", "10"}, {"30", "32"}), ("It fell 25% from 40.", {"30", "10"}, {"50"}), ("It fell 20% to 40.", {"50", "10"}, {"33.3333", "48", "32", "8"}), ("Sales rose 20% to 360 in all.", {"300", "60"}, {"288", "72", "450", "432"}),
        ("It has 1,200 people, 25% of them women.", {"300", "900"}, {"1600", "960", "1500"}), ("More than 20% of the 300 left.", {"60", "240"}, {"360", "250"}), ("It rose 25% in the years in which they built the bridge over the wide river, and then it was at 40.", {"50", "32"}, {"30"}), ("50, up 25% on the year.", {"40"}, {"62.5"}), ("The price of 40 rose by 25%.", {"50", "32"}, {"30"}), ("Der Umsatz stieg um 25 % auf 50.", {"40", "10"}, {"37.5"}), ("Le prix a baissé d'un tiers à 40.", {"60", "20"}, {"30"}), ("增长25%至50。", {"40", "10"}, {"37.5"}), ("The rent of 40 was raised 25%.", {"50", "10"}, {"30"}), ("Sie verteuerten sich um 25 % auf 50.", {"40"}, {"37.5"}), ("The price was slashed 25% to 30.", {"40", "10"}, {"24"}), ("Es sind 25 % mehr als 40.", {"50"}, set()), ("It fell by a third to 40.", {"60", "20"}, {"30"}), ("It rose 25%. It had been at 48.", {"60", "38.4"}, {"36"}),
        # Years that lie as far apart as the text says.
        ("It closed in 1876 after nine years.", {"1867", "1885"}, {"1866"}), ("It opened in 1998, a year earlier than planned.", {"1997", "1999"}, set()), ("Er wurde am 12. Mai 1950 geboren und starb drei Jahre später.", {"1953"}, {"1954"}), ("Se abrió el 1 de junio de 1980 y cerró diez años después.", {"1990"}, {"1991"}), ("In 1998 it was $5 a year.", set(), {"1997", "1999"}), ("In 1998 it was more than in the previous year.", {"1997"}, {"1999"}), ("It opened in 1998 and closed the following year.", {"1999"}, {"1997"}), ("Two decades after 1950.", {"1970", "1930"}, set()),
        # Two numbers in words, and factors.
        ("Of the twenty, three left.", {"17", "23"}, set()), ("It has 96, twice as many as before.", {"48", "192"}, set()),
    ):  # fmt: skip
        found = sums(text)
        assert right <= found, (text, right - found)
        assert not wrong & found, (text, wrong & found)


def test_numbers_that_share_the_scale_of_the_next_one():
    for text, expected in (
        ("from 1.2 to 1.5 million", {"1200000"}), ("from $1.2 to $1.5 billion", {"1200000000"}), ("1.2, 1.4 and 1.5 million", {"1200000", "1400000"}), ("1,2 bis 1,5 Millionen", {"1200000"}), ("1.2 million and 1.5 million", set()), ("1.2 of the 1.5 million", set()), ("1.2, 7 men and 1.5 million", set()), ("1.2 and 7% and 1.5 million", set()), ("12 people and 1.5 million", set()), ("1.2 and 1.5", set()),
        ("5 km to 1.5 million", set()), ("1.200 von 5", {"1200"}),
    ):  # fmt: skip
        assert {format(value, "f").rstrip("0").rstrip(".") if "." in format(value, "f") else format(value, "f") for value in W.Words(text).other_values} == expected, text


def test_a_day_some_years_after_another_one():
    for claim, text, expected in (
        ("1 March 2023", "valid for two years from 1 March 2021", True), ("1 March 2023", "valid for 2 years from 1 March 2021", True), ("1 March 2024", "valid for two years from 1 March 2021", False), ("2 March 2023", "valid for two years from 1 March 2021", False), ("March 2023", "the two years to March 2021", False), ("1 March 2022", "valid for 12 months from 1 March 2021", True), ("28 February 2023", "valid for two years from 1 March 2021", True), ("27 February 2023", "valid for two years from 1 March 2021", False), ("31 December 2022", "valid for two years from 1 January 2021", True),
        ("30 September 2025", "three months before 31 December 2025", True), ("30 September 2025", "three months before 30 December 2025", True), ("29 September 2025", "three months before 31 December 2025", False), ("1 March 2021", "valid for two years from 1 March 2021", False),
    ):  # fmt: skip
        number = N.read_numbers(claim)[0]
        assert number.kind == "date" and W.Said((W.Words(text),)).in_another_form(number) is expected, (claim, text)


def test_the_decimal_settings_of_a_program_stay_out():
    pairs = (
        ("36 hours", "It took one and a half days."), ("90 minutes", "Es dauerte anderthalb Stunden."), ("45分", "三刻钟。"), ("150分钟", "用了两个半小时。"), ("150 minutes", "It took 2 and a half hours."), ("1.78 m", "He is 5 ft 10 in tall."), ("30 months", "It took 2 years and 6 months."), ("25%", "One in four left."), ("35%", "3割5分が帰った。"), ("30%", "打七折出售。"),
        ("67%", "Two thirds left."), ("300%", "It rose fourfold."), ("48", "It has 96, twice as many as before."), ("24", "Two dozen left."), ("25,000", "There are 2.5 × 10⁴ of them."), ("48.51", "It lies at 48°30′36″ N."), ("1964", "昭和39年に開かれた。"), ("0.25%", "上调25个基点。"), ("300", "Half of the 600 left."), ("900", "A quarter of the 1.200 left."), ("50", "It rose 20% to 60."), ("60", "It fell by a third to 40."),
        ("300,000", "It rose by a quarter, from 1.2 to 1.5 million."), ("1867", "It was done in 1876 after nine years."), ("1997", "It was more in 1998 than in the previous year."), ("1999", "It opened in 1998 and closed the following year."), ("17", "Of the twenty, three left."), ("18", "They had 4, 6 and 8."), ("75%", "It was 25% of them."), ("15%", "The index stood at 115."), ("20%", "The relative risk was 0.80."), ("1 March 2023", "It is valid for two years from 1 March 2021."),
        ("100 a month", "It is 1,200 a year."), ("104 times a year", "It comes out twice a week."), ("2.5 per 100", "It is 25 per 1,000."), ("by 1.5 °C", "It rose by 2.7 °F."), ("$0.99", "It costs 99 cents."), ("99 cents", "It costs $0.99."),
    )  # fmt: skip

    def answers(words, numbers):
        found = []
        for claim, given in pairs:
            number = numbers.read_numbers(claim)[0]
            said = words.Said((words.Words(given),))
            found.append((said.in_words(number), said.in_another_form(number), said.adds_up_to(number), said.beside(number, claim)))
        return found

    expected = answers(W, N)
    assert all(map(any, expected)), [pair for pair, found in zip(pairs, expected, strict=True) if not any(found)]
    with decimal.localcontext(narrow()):
        fresh = load_isolated_module_uncached("_core_words_with_other_settings", SCRIPTS / "_core_claims.py")
        assert answers(fresh._core_words, fresh._core_numbers) == expected
