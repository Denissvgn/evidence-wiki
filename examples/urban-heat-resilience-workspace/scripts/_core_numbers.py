#!/usr/bin/env python3
"""Numbers, percentages, dates and times as a text writes them, and whether two of them are the same.

A number is read once, with its sign, its percent sign and its scale word. Where a text leaves its reading
open (``1.234`` can be a thousand or a decimal, ``2.4 m`` a length or millions), the number keeps the other
readings, and a match with one of those is ``unclear``, never ``same``. Digits inside a name (``GPT-4``,
``3.14.7``), web addresses and the markers of lists and headings are no numbers. A number that a text has only
there is ``named`` in it. The month of a date and the parts of a time are not even that: a time stamp would
otherwise stand beside almost any count.
"""

from __future__ import annotations

import bisect
import functools
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Context, Decimal
from typing import Any

SAME, ROUNDED, UNCLEAR, NAMED = "same", "rounded", "unclear", "named"

SCALE_WORDS = {
    "thousand": 3, "million": 6, "billion": 9, "trillion": 12,
    "тысяча": 3, "тысячи": 3, "тысяч": 3, "тыс": 3, "миллион": 6, "миллиона": 6, "миллионов": 6, "млн": 6,
    "миллиард": 9, "миллиарда": 9, "миллиардов": 9, "млрд": 9, "триллион": 12, "триллиона": 12, "триллионов": 12, "трлн": 12,
    "tausend": 3, "millionen": 6, "milliarde": 9, "milliarden": 9, "billionen": 12,
    "mille": 3, "millions": 6, "milliard": 9, "milliards": 9,
    "millón": 6, "millones": 6, "mil millones": 9, "billón": 12, "billones": 12,
}  # fmt: skip
# What can be a scale and can be something else, as "m" for metres. A German "Billion" is read as the English one, and
# "3 mil", which is 3000 in Spanish and 3 million in English, is left open.
OPEN_SCALES = {
    "k": 3, "m": 6, "mn": 6, "mio": 6, "b": 9, "bn": 9, "mrd": 9, "t": 12, "tn": 12,
    "百": 2, "千": 3, "万": 4, "萬": 4, "百万": 6, "百萬": 6, "千万": 7, "千萬": 7, "亿": 8, "億": 8,
}  # fmt: skip
PERCENT_SIGNS = "%％"
CURRENCIES = "$€£¥₽₹＄￡￥"
CURRENCY_CODES = "USD|EUR|GBP|CHF|JPY|CNY|RMB|RUB|INR|AUD|CAD|NZD|HKD|SGD|SEK|NOK|DKK|PLN|CZK|HUF|BRL|MXN|ZAR|KRW"
# What can stand between a sign and its amount: "-€5", "-€ 5", "-US$5" and "-USD 5".
BEFORE_AMOUNT = (
    rf"(?:(?:(?:US|[ACS]|NZ|HK)?\$|[{CURRENCIES[1:]}])[ \u00a0\u202f\u2009]?|(?:{CURRENCY_CODES})[ \u00a0\u202f\u2009])"
)
PERCENT_WORDS = (
    "percent", "pct", "per cent", "процент", "процента", "процентов", "prozent", "pour cent", "pourcent", "por ciento",
)  # fmt: skip
POINT_WORDS = (
    "percentage point", "percentage points", "pp", "prozentpunkt", "prozentpunkte", "prozentpunkten",
    "point de pourcentage", "points de pourcentage", "punto porcentual", "puntos porcentuales",
    "процентный пункт", "процентного пункта", "процентных пункта", "процентных пунктов", "процентными пунктами",
    "процентным пунктам", "процентном пункте", "п.п.", "п. п.",
)  # fmt: skip
# English, Russian, German, French and Spanish, each name once. One in small letters also counts with a capital ("mai" is
# French and German), and a short one that is written here with a point only with it ("Okt. 2020"). Those that end a
# sentence as another word are left out, such as "ago." and "mar.".
MONTHS = (
    ("January", "Jan", "января", "январь", "январе", "янв.", "Januar", "janvier", "janv.", "enero", "ene."),
    ("February", "Feb", "февраля", "февраль", "феврале", "фев.", "февр.", "Februar", "février", "févr.", "febrero", "feb."),
    ("March", "Mar", "марта", "март", "марте", "März", "Mär.", "mars", "marzo"),
    ("April", "Apr", "апреля", "апрель", "апреле", "апр.", "avril", "avr.", "abril", "abr."),
    ("May", "мая", "май", "мае", "mai", "mayo"),
    ("June", "Jun", "июня", "июнь", "июне", "Juni", "juin", "junio", "jun."),
    ("July", "Jul", "июля", "июль", "июле", "Juli", "juillet", "juil.", "julio", "jul."),
    ("August", "Aug", "августа", "август", "августе", "авг.", "août", "agosto"),
    ("September", "Sept", "Sep", "сентября", "сентябрь", "сентябре", "сент.", "сен.", "septembre", "septiembre", "sept.", "sep."),
    ("October", "Oct", "октября", "октябрь", "октябре", "окт.", "Oktober", "Okt.", "octobre", "octubre", "oct."),
    ("November", "Nov", "ноября", "ноябрь", "ноябре", "нояб.", "ноя.", "novembre", "noviembre", "nov."),
    ("December", "Dec", "декабря", "декабрь", "декабре", "дек.", "Dezember", "Dez.", "décembre", "déc.", "diciembre", "dic."),
)  # fmt: skip
NUMBER_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    "hundred": 100,
}  # fmt: skip

# Thai, Lao, Tibetan, Burmese, Khmer, Japanese and Chinese are written without blanks between words.
SPACELESS = (
    "\u0e00-\u0eff\u0f00-\u0fff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff\uff66-\uff9f"
    "\U00020000-\U0003ffff"
)

# Whatever the caller's own context is. Nothing here needs more than about sixty digits to be exact.
_ARITHMETIC = Context(
    prec=100, rounding=ROUND_HALF_EVEN, Emin=-999_999, Emax=999_999, capitals=1, clamp=0, flags=[], traps=[]
)
# A longer run of digits is an identifier.
_MAX_DIGITS = 28
# Blanks and marks that group thousands. A plain blank does so only perhaps.
_FIXED_BLANKS = "\u00a0\u202f\u2009'’\u066c"
# A full-width point behind the first number of a line: a decimal, or the marker of a list ("１．１０人"). This character
# stands for it here, and a text that has it already gets another one in its place.
_PERHAPS_POINT = "\ufdd0"
_SEPARATORS = f".,\u066b{_PERHAPS_POINT}"
_SIGNS = "-−–+"
_SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺−–", "0123456789-+--")
_FRACTIONS = "¼½¾⅐⅑⅒⅓⅔⅕⅖⅗⅘⅙⅚⅛⅜⅝⅞"
RAISED = rf"(?:[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]|\^\{{?[-+−]?\d|[{_FRACTIONS}])"
_NO_GROUPS = str.maketrans("", "", _FIXED_BLANKS + " ")
_DIGITS_ONLY = str.maketrans("", "", _FIXED_BLANKS + " " + _SEPARATORS)


def _any_of(words: Iterable[str]) -> str:
    return "|".join(sorted(words, key=len, reverse=True))


# A number with what may belong to it: sign, exponent, power, and a percent sign or a word that makes it another
# number. Both patterns start with the character they look for, so that a long text is skipped through quickly; what
# stands before it, a sign included, is asked for once that character is read. A digit after a letter, after "GPT-"
# or after a point starts no number, but a script without blanks between words may have its letters there.
_LETTER = rf"[^\W\d_{SPACELESS}]"
_GROUPED = rf"(?:[{_FIXED_BLANKS} ]\d{{3}})+(?!\d)(?:[{_SEPARATORS}]\d+)?"
_SIGN = rf"(?<![\w)\]{PERCENT_SIGNS}‰])(?P<sign>[{_SIGNS}])"
_UNIT = _any_of(map(re.escape, [*PERCENT_WORDS, *POINT_WORDS, *SCALE_WORDS]))
OPEN_SCALE = (
    rf"(?:(?i:{_any_of(scale for scale in OPEN_SCALES if scale.isascii())})\b"
    rf"|{_any_of(scale for scale in OPEN_SCALES if not scale.isascii())})"
)
# An exponent with a sign may have a unit right behind it, as in "1.5e-3s". Without one, "5e3a" is a name.
_REST = (
    rf"(?:[eE](?P<exponent>[-+−–]\d{{1,3}}(?!\d)|\d{{1,3}}(?![^\W_])))?(?![eE][-+−–]?\d)"
    rf"(?P<power>[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]{{1,3}}+(?![⁰¹²³⁴⁵⁶⁷⁸⁹])|\^\{{?[-+−]?\d{{1,3}}(?!\d)\}}?|[{_FRACTIONS}])?(?!\^|{_LETTER}+\d)"
    rf"(?P<unit>\s?(?:[{PERCENT_SIGNS}‰]|(?i:{_UNIT})(?!\w)|{OPEN_SCALE}))?"
)
# The digits are taken all or not at all: "120x80" is a name and not the number 12.
_NUMBERS = (
    re.compile(
        rf"(?P<body>\d(?<!{_LETTER}\d)(?<!\d\d)(?<!{_LETTER}[-‐‑]\d)(?<!(?<!\.)\.\d)(?:(?<={_SIGN}\d)|)"
        rf"(?>\d{{0,2}}{_GROUPED}|\d*(?:[{_SEPARATORS}]\d+)*)){_REST}"
    ),
    re.compile(rf"(?P<body>\.(?<![\w.]\.)(?<!{_LETTER}[-‐‑]\.)(?:(?<={_SIGN}\.)|)\d++){_REST}"),
)
# The same for a long text: (match without its sign, digits, sign) of each.
_SCANS = tuple(
    re.compile("(" + re.sub(r"\?P<(?:exponent|power|unit)>", "?:", pattern.pattern) + ")") for pattern in _NUMBERS
)
_RAISED = re.compile(RAISED)
# An address ends where a script without blanks or its punctuation goes on.
_ADDRESS = re.compile(
    rf"(?<![a-z0-9+.-])[a-z][a-z0-9+.-]{{0,30}}://[^\s\"'<>|\\^`{{}}{SPACELESS}\u3000-\u303f\uff00-\uffef]+",
    re.IGNORECASE,
)
# German writes a day with a point, as in "8. Mai". Of the names it shares with other languages that holds only with a
# year behind them. Such a day is no marker of a list.
_GERMAN_MONTHS = ("Januar", "Februar", "März", "Mär", "Mai", "Juni", "Juli", "Oktober", "Okt", "Dezember", "Dez")
_SHARED_MONTHS = ("April", "August", "September", "November", "Jan", "Feb", "Apr", "Aug", "Sept", "Sep", "Nov")
_GERMAN_DAY = (
    rf"(?:0?[1-9]|[12]\d|3[01])\.[ \t]{{1,2}}(?:(?:{_any_of(_GERMAN_MONTHS)})\b"
    rf"|((?:{_any_of(_SHARED_MONTHS)})\.?[ \t]{{1,2}}\d{{4}}(?!\d)))"
)
_A_GERMAN_DAY = re.compile(_GERMAN_DAY)
_MARKER = re.compile(
    rf"(?m)^[ \t]*(?:#{{1,6}}[ \t]+)?(?!{_GERMAN_DAY})(?:\d{{1,3}}(?:\.\d{{1,3}})*[.)](?=[ \t])"
    r"|(?<=#[ \t])\d{1,3}(?:\.\d{1,3})*(?=[ \t]))"
)
# The fields of a row such as "INV,5,120.5,USD" or "[5,120]"; the digits alone would read as 5,120.
_FIELD = re.compile(r",\S")
_ROW = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?(?!\d)")
_LEADING = re.compile(rf"[\d{_SEPARATORS}{_FIXED_BLANKS} ^{{}}+\-−]*\Z")
_RUN = re.compile(r"\d+(?:[.,]\d+)*")
# Full-width signs that belong to the number beside them: a point between digits of one width, and a comma, which mostly
# stands between two numbers, in front of three full-width digits.
_WIDE_SIGN = re.compile(
    rf"(?<=[0-9])．(?=[0-9])|(?<=[０-９])．(?=[０-９])|[＋－](?={BEFORE_AMOUNT}?\d)|(?<=[０-９])，(?=[０-９]{{3}}(?!\d))"
)
# The one or two digits in front of such a point where they start a line; "０．６" is no marker. One is "１．５，０００人".
_FIRST_NUMBER = re.compile(r"(?m)^[ \t\u3000]{0,8}[1-9１-９][0-9０-９]?\Z")
_BEHIND_MARKER = re.compile(r"．\d{1,3}[,，]\d{3}")
_WIDE = re.compile("[０-９．，＋－]")
_WIDE_DIGITS = {ord("０") + digit: str(digit) for digit in range(10)}
_WIDE_SIGNS = {ord("．"): ".", ord("，"): ",", ord("＋"): "+", ord("－"): "-"}
_HALF_WIDTH = _WIDE_DIGITS | _WIDE_SIGNS | {ord(_PERHAPS_POINT): "."}
_BODY = re.compile(rf"[{_SIGNS}]?{BEFORE_AMOUNT}?([\d{_SEPARATORS}{_FIXED_BLANKS} ]+)")
# "-$3" is read as "$-3", which has the same length.
_BEFORE_CURRENCY = re.compile(rf"(?<![\w)\]{PERCENT_SIGNS}‰])([{_SIGNS}])({BEFORE_AMOUNT})(?=\.?\d)")

# How each number word is looked for. "one" is left out, because it mostly is no number ("no one", "one of them"), and
# "hundred" counts only as "a hundred" or "one hundred", not in "several hundred".
_WORDS_OF_NUMBERS = {Decimal(value): (word,) for word, value in NUMBER_WORDS.items() if word not in ("one", "hundred")}
_WORDS_OF_NUMBERS[Decimal(100)] = ("a hundred", "one hundred")
_UNITS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
_TENS = ("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
_FRACTION_WORDS = (
    "third",
    "fourth",
    "fifth",
    "sixth",
    "seventh",
    "eighth",
    "ninth",
    "tenth",
    "hundredth",
    "thousandth",
    "millionth",
)
_NUMBER_WORD, _SCALE_WORD = rf"(?:{_any_of(NUMBER_WORDS)})", rf"(?:hundred|{_any_of(SCALE_WORDS)})"
_APART = r"[\s\-‐‑–]+"


# Number words that are not read, in the languages of the lists above: words from 13 on, and smaller ones in front of a
# large one. Left out is what mostly says something else: "a two-year study", "per cent", "a few cents", "Jahrhundert",
# "por mil", "十一月", and digits with a scale word.
_LARGE = rf"(?:{_SCALE_WORD}|dozen)"
_SMALL_WORDS = (
    "eine?|zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn|elf|zwölf|une?|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|onze|douze"
    "|uno?|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce"
    "|один|одна|два|две|три|четыре|пять|шесть|семь|восемь|девять|десять|одиннадцать|двенадцать|полтор[аы]"
)
_TENS_OF_OTHERS = (
    r"zwanzig(?!er)|drei(?:ß|ss)ig(?!er)|(?:vier|fünf|sech|sieb|acht|neun)zig(?!er)|(?:drei|vier|fünf|sech|sieb|acht|neun)zehn"
    r"|\b(?:treize|quatorze|quinze|vingts?|trente|quarante|cinquante|soixante|(?:sept|huit|non)ante)\b"
    r"|\b(?:trece|catorce|quince|dieci\w+|veint\w+|treinta|(?:cuar|cincu|ses|set|och|nov)enta|cien)\b"
    r"|(?<!один)(?<!две)надцат[ьи]|\b(?:двадцат[ьи]|тридцат[ьи]|сорока?|девяност[оа]|ст[оа])\b|\b(?:пят|шест|сем|восем|восьм)[ьи]десяти?\b"
)
_WHOLE_IN_WORDS = re.compile(
    rf"\b(?:{_any_of(_TENS)}){_APART}(?:{_any_of(_UNITS)})\b|\b(?:{_NUMBER_WORD}|several){_APART}{_LARGE}\b"
    rf"|\b{_LARGE}{_APART}(?:and{_APART})?{_NUMBER_WORD}\b|\b(?:an?|half(?:{_APART}an?)?){_APART}{_LARGE}\b"
    rf"|\b(?:{_SMALL_WORDS})\s+(?:{_SCALE_WORD}|mil)\b|{_TENS_OF_OTHERS}|(?<!jahr)(?<!\d\s)(?:hundert|tausend)|\b(?:dutzend|douzaines?|docenas?|дюжин)"
    r"|\b(?:deux|trois|quatre|cinq|sept|huit|neuf)\s+cents?\b|(?<!\d[\s-])(?<!\bpour\s)(?<!\bper[\s-])(?<!\b(?:one|red)\s)(?<!\ba\s)(?<!\b(?:each|last)\s)(?<!\bevery\s)\bcent\b"
    r"|(?<!\d\s)(?<!\bpour\s)(?<!\bper\s)\bmille\b|\b(?:quinient[oa]s|\w{2,6}cient[oa]s)\b|(?<!\bpor\s)\bciento\b"
    r"|(?<!\bpor\s)(?<!\d\s)\bmil\s(?=\w{3,}s\b)|\d\smil\s\d"
    r"|\b(?:двести|двухсот|двумстам|триста|тр[её]хсот|четыреста|четыр[её]хсот|(?:пят|шест|сем|восем|восьм|девят)[ьи]сот)|(?<!\d\s)\bтысяч(?!елет)"
    r"|(?<![\d月〇零一二三四五六七八九十百千])(?![一二][〇零一二三四五六七八九]{3}年)"
    r"(?:[一二三四五六七八九十百千][〇零一二三四五六七八九十百千]+(?![月〇零一二三四五六七八九十百千])|[一二两兩三四五六七八九十百千][万萬亿億])",
    re.IGNORECASE,
)
# The same for percentages and decimals. Left out are "the first half of 2023", "a third trial", "double-blind", "twice
# daily", "Halbjahr", "cuarto trimestre", "上半年" and the like.
_NAMED_PARTS = "third|quarter|fourth|fifth|sixth|eighth|tenth"
_NO_PERIOD = r"(?!\s(?:of\s)?(?:growth|the\s(?:year|month|century)|[12]\d{3}))"
_PART_IN_WORDS = re.compile(
    rf"(?:\b{_NUMBER_WORD}|\b(?:{_SMALL_WORDS})|{_TENS_OF_OTHERS})[\s-]{{1,3}}(?:{_any_of(PERCENT_WORDS)})\b"
    rf"|(?<!\bfirst\s)(?<!\bsecond\s)(?<!\blatter\s)(?<!\blast\s)\bhalf\s(?:of|the|all|an?|its|their)\b{_NO_PERIOD}"
    r"|\b(?:about|around|nearly|almost|roughly|over|than|under|in|by|one|and\sa)[\s-]half\b(?!-)|\bhalve[sd]\b"
    rf"|\bone[\s-](?:{_NAMED_PARTS})\b|\b(?:two|three|four|five|seven|nine)[\s-](?:{_NAMED_PARTS})s\b"
    rf"|\ba\s(?:{_NAMED_PARTS})\b(?=\s(?:of|the|to|or|and|were|was|are|is|had|have|has|said|say|did|do|more|less|fewer|higher|lower)\b|\s?[.,;:)]|$){_NO_PERIOD}"
    r"|\btwice\s(?:as|the|its|their|that)\b|\b(?:doubl|tripl)(?:ed|ing)\b|\bdouble\s(?:the|that|its|their)\b"
    r"|(?<!\bersten\s)(?<!\bzweiten\s)hälfte|einhalb|\bhalb(?:e[rsnm]?|iert\w*)?\b(?!\sjahr)|\bdrittel|\b(?:drei)?viertel\b"
    r"|\bdoppelt|verdoppel|dreifach"
    r"|(?<!\bpremière\s)(?<!\bseconde\s)(?<!\bdeuxième\s)\bmoitié|\bet\sdemie?\b|\b(?:un|deux)\stiers\b|\b(?:un|trois)\squarts?\b|\b(?:doubl|tripl)é"
    r"|(?<!\bprimera\s)(?<!\bsegunda\s)\bmitad\b(?!\sdel?\s(?:año|[12]\d{3}))|\by\smedi[oa]\b|\btercios?\b|\btres\scuart[oa]s\b|\bcuarta\sparte\b"
    r"|\bduplic|\btriplic"
    r"|(?<!\bперв\w\w\s)(?<!\bвтор\w\w\s)\b(?:половин|четверт[ьи]\b)|\bтрет[ьи]\b|\bвдвое|\bвтрое|\bудво|\bполтор"
    r"|半分|半数|一半|[过過]半|分[之の][一二三四五六七八九十]|[二三四五六七八九十]分之",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class NotRead:
    """What a text may say without a number that is read: whole numbers and parts in words, such as "two hundred" and
    "zwei Drittel", and years such as 2021 in "2020/21", with the one in front of them, and "二〇二〇年", with none."""

    whole: bool
    part: bool
    years: frozenset[tuple[int | None, int]]

    def has_year(self, number: Number) -> bool:
        return _is_year(number.text) and any(number.value == year for _, year in self.years)

    def has_words_for(self, number: Number) -> bool:
        """Whether some of the words could stand for a number."""
        if number.kind in ("date", "time"):
            return False
        return self.whole if number.kind == "number" and number.value == number.value.to_integral_value() else self.part


def not_read(text: str) -> NotRead:
    years: set[tuple[int | None, int]] = {(None, int(year.translate(_CJK_DIGITS))) for year in _CJK_YEAR.findall(text)}
    for first, last in _TWO_YEARS.findall(text):
        if (year := _second_year(int(first), last)) is not None:
            years.add((int(first), year))
    return NotRead(
        whole=_WHOLE_IN_WORDS.search(text) is not None,
        part=_PART_IN_WORDS.search(text) is not None,
        years=frozenset(years),
    )


def two_years(number: Number, text: str) -> tuple[int, int] | None:
    """The year in front of a year and that year itself, as in "2019-2020". ``number`` is from ``text``."""
    before = _YEAR_BEFORE.search(text, max(0, number.start - 7), number.start)
    return (int(before[1]), int(number.value)) if before is not None and _is_year(number.text) else None


def full_year(number: Number, text: str) -> Number | None:
    """The year that two digits behind another one stand for, as in "2020-24" or "1999/00". ``number`` is from ``text``."""
    before = _YEAR_BEFORE.search(text, max(0, number.start - 7), number.start)
    if before is None or number.kind != "number" or len(number.text) != 2 or not number.text.isdecimal():
        return None
    year = _second_year(int(before[1]), number.text)
    return None if year is None else replace(number, text=str(year), value=Decimal(year), others=())


def _second_year(first: int, last: str) -> int | None:
    """The later year with these last digits in the century of the first, or the first of the next one behind its last."""
    year = first - first % 100 + int(last) + (100 if first % 100 == 99 and last in ("00", "００") else 0)
    return year if year > first else None


def _word_beside(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


# What makes a number word a part of another number: "million and two", "minus two", "one point two" ...
_PART_BEFORE = _word_beside(
    rf"\b(?:{_SCALE_WORD}{_APART}(?:and{_APART})?|(?:minus|negative){_APART}|{_NUMBER_WORD}{_APART}point{_APART})\Z"
)
# ... "two million", "two percent", "two thirds", "two point five", "two and a half".
_PART_AFTER = _word_beside(
    rf"\s?[{PERCENT_SIGNS}‰]|{_APART}(?:(?:{_SCALE_WORD}|{_any_of([*PERCENT_WORDS, *POINT_WORDS])}|dozen|(?:{_any_of(_FRACTION_WORDS)})s"
    rf"|point{_APART}{_NUMBER_WORD}|and{_APART}(?:an?|{_NUMBER_WORD}){_APART}(?:half|quarter|{_any_of(_FRACTION_WORDS)})s?)\b)"
)
# "twenty-four" is neither 20 nor 4, and "a hundred and four" neither 100 nor 4.
_TENS_BEFORE = _word_beside(rf"\b(?:{_any_of(_TENS)}){_APART}\Z")
_UNIT_AFTER = _word_beside(rf"{_APART}(?:{_any_of(_UNITS)})\b")
_REST_AFTER = _word_beside(rf"{_APART}(?:and{_APART})?{_NUMBER_WORD}\b(?!{_APART}{_SCALE_WORD})")
# What may do so: "two bn", "two halves", "twenty second", "two three", "half a hundred".
_MAYBE_BEFORE = _word_beside(rf"\b{_NUMBER_WORD}{_APART}\Z")
_MAYBE_AFTER = _word_beside(
    rf"{_APART}(?:{OPEN_SCALE}|(?:quarters|halves|first|second|{_any_of(_FRACTION_WORDS)}|{_NUMBER_WORD})\b)"
)
_HALF_BEFORE = _word_beside(rf"\b(?:half|quarter){_APART}(?:of{_APART})?\Z")

# A letter or digit beside a date or time that makes it a part of a name.
_JOINED = re.compile(rf"[^\W{SPACELESS}]")
_CLOCK = re.compile(
    r"(\d{1,4})(?:([-/.])(\d{1,2})\2(\d{1,4})(?!\d)|:(\d{2})(?::(\d{2})(?:\.\d+)?)?(?![\d:])(?:\s?([ap])\.?m\b\.?)?)",
    re.IGNORECASE,
)
_MONTH_NUMBERS = {name.rstrip(".").lower(): number for number, names in enumerate(MONTHS, 1) for name in names}
# One list of names, so that a long text is skipped through quickly.
_MONTH_NAME = re.compile(
    "|".join(
        re.escape(way) if way[-1] == "." else rf"{way}\b\.?"
        for way in sorted(
            {way for names in MONTHS for name in names for way in (name, name[0].upper() + name[1:])},
            key=lambda way: (-len(way), way),
        )
    )
)
# The day stands behind the month only in English: "Im Mai 20 Fälle" holds no date, nor does "Im April 20 Fälle".
_ENGLISH_MONTHS = frozenset(name for names in MONTHS for name in names[:3] if name.isascii())
_DAY_BEFORE = re.compile(r"(?<!\w)(?<!\d[.,:])(\d{1,2})(?:st|nd|rd|th|-го|er|(\.))?\s{1,2}(?:of\s|de\s)?\Z")
_GERMAN_IN = re.compile(r"\b[Ii]m\s\Z")
# "In May 5,000 people", "In May 2.5 mm", "In May 5 million" and "In May 5% of them" hold no day; "May 5,2020" does.
_DAY_AFTER = re.compile(
    rf"\s{{1,2}}(\d{{1,2}})(?:(?:st|nd|rd|th)\b|(?!\d|{_LETTER}|[.,]\d(?!\d{{3}}(?!\d))|\s?[{PERCENT_SIGNS}‰]|\s(?i:{_UNIT})(?!\w)))"
)
_YEAR_AFTER = re.compile(r"(?:,\s{0,2}|\s{1,2}|\sdel?\s)([12]\d{3})(?!\d)")
_YEAR_BEFORE = re.compile(r"(?<![\d.,])([12１２]\d{3})[-–—/－]\Z")
_WORD_BEHIND = re.compile(r"[ \t\u00a0\u202f\u2009-]{0,3}([^\W\d_])")
_CJK_YEAR = re.compile(r"(?<![〇零一二三四五六七八九])([一二][〇零一二三四五六七八九]{3})年")
_CJK_DIGITS = str.maketrans("〇零一二三四五六七八九", "00123456789")
_TWO_YEARS = re.compile(r"(?<![\d.,])([12１２]\d{3})[-–—/－](\d\d)(?![-–/.－]?\d)")  # "2010-11-05" is a day
# "Jan. 2020" is a date, and "It was in January. 2020 was better" holds none.
_SHORT_MONTHS = frozenset(
    way.rstrip(".")
    for names in MONTHS
    for name in names
    if name[-1] == "." or (name in names[1:3] and name.isascii())
    for way in (name, name[0].upper() + name[1:])
)
# The point of a German day can be that of a list, if the item before or behind has the same number or the next one, and
# in front of a name that English has too it can end a sentence: "It fell to 8. April 2024 was better."
_LINE_START = re.compile(r"(?m)^[ \t#]*\Z")
_ITEM = re.compile(r"(?m)^([ \t#]*)(\d{1,3})[.)][ \t]")
_INSET = {ord("\t"): "    ", ord("#"): "    "}
_ENGLISH_WORD = re.compile(r"\b(?:the|of|and|were|is|are|it|to|by|at|for|from|than|with|on)\b|(?<!\d)\d{1,2},\s{1,2}\Z")
# "2025年8月5日", "2025年8月" and "8月5日"; "8月" alone is no date.
_CJK_DATE = re.compile(r"(?<!\d)(?:(\d{4})年\s?)?(\d{1,2})月(?:\s?(\d{1,2})日)?")
# Each month of "1-6月" and "1、2月" too.
_CJK_MONTH = re.compile(r"(?<!\d)(\d{1,2})(?=(?:\s?[-–—~～〜至到、]\s?\d{1,2}){0,12}月)月?")
# A number that can be a day of the date beside it: "5. bis 8. Mai", "8月5日至8日".
_DAY_ALONE = re.compile(rf"(?<!\d)(?<!\d[.,:/])(\d{{1,2}})(?!\d|[.,:/]\d|\s?[{PERCENT_SIGNS}])")
_CLOSE = 100
# What can be a date or a version: "2020.03.18", "2020. 3. 18".
_YEAR_FIRST = re.compile(r"(?<![\w.])([12]\d{3})\.\s?(\d{1,2})\.\s?(\d{1,2})(?!\d|\.\d)")
# A day and, shortly after it, a year: a date whose month is written in a language not listed.
_DAY_AND_YEAR = re.compile(r"(?<!\d)(\d{1,2})(?!\d)[^\d\n]{1,24}(\d{4})(?!\d)")


@dataclass(frozen=True, slots=True)
class Number:
    """One number of a text. ``kind`` is ``number``, ``percent``, ``points``, ``date`` or ``time``.

    ``value`` is its reading: a ``Decimal``, for a date ``(year, month, day)`` and for a time ``(hour, minute,
    second)`` with ``None`` for what is not written. ``others`` are readings the text leaves open, ``places``
    the decimals it is written with, and ``firm`` is false when not even ``value`` is certain. ``mark`` is what stands
    after it and can make it another number, as in ``2.4 m``, ``10²`` or ``3½``. A power is written in it as in ``^2``.
    ``swapped`` are the value and the decimals that digits such as ``1.234`` have with ``,`` as the decimal sign, where the
    text shows no decimal sign; ``value`` is then read with ``.``.
    """

    text: str
    start: int
    end: int
    kind: str
    value: Any
    others: tuple[Any, ...] = ()
    places: int = 0
    firm: bool = True
    mark: str = ""
    swapped: tuple[Decimal, int] | None = None


# --------------------------------------------------------------------------- reading


def read_numbers(text: str) -> list[Number]:
    """Every number of a text in order, with its place."""
    plain = _plain(text)
    clean, moments = _without_moments(plain)
    matches = [match for pattern in _NUMBERS for match in pattern.finditer(clean)]
    decimal = _decimal_sign({match["body"] for match in matches})
    found = [
        number
        for match in matches
        for number in _numbers_of(match, decimal, _is_row(clean, match.start("body"), match["body"]))
    ]
    numbers = sorted([*moments, *found], key=lambda number: number.start)
    if plain != text:
        numbers = [_as_written(number, text) for number in numbers]
    return numbers


def _as_written(number: Number, text: str) -> Number:
    """A number as a text has it, with the sign that stands in front of its currency."""
    start = _start_of(number.start, text)
    return replace(number, start=start, text=text[start : number.end])


def _start_of(place: int, text: str) -> int:
    """Where a number starts that ``_plain`` has at a place: there, or at the sign in front of its currency."""
    if text[place] in CURRENCIES or text[place].isspace():
        while text[place] not in f"{_SIGNS}＋－":
            place -= 1
    return place


def number_meant(given: Number, numbers: Iterable[Number]) -> Number | None:
    """Which number of a text ``given`` stands for, as that text has it. ``numbers`` are those of the text.

    That is the same number or, where there is none, the only one that has its digits and goes on with a percent sign, a
    scale word or a unit: ``25`` stands for ``25%`` or ``25 million``. ``3.4%`` stands for ``3.4 percentage points`` too,
    and for ``3.4`` where the text says no more. Of several ways to write that number, the one with as many decimals as
    ``given`` counts, then the one with the fewest.
    """
    numbers = [number for number in numbers if number.kind not in ("date", "time")]
    found = [number for number in numbers if compare_numbers(given, number) == SAME] or _going_on(given, numbers)
    return min(found, key=lambda number: (number.places != given.places, number.places, number.text), default=None)


def by_scale(number: Number) -> Number:
    """A number with a letter such as the M of ``$50M`` read as its scale, which is one of the readings of it."""
    shift = OPEN_SCALES.get(number.mark.casefold())
    if shift is None:
        return number
    swapped = number.swapped and (number.swapped[0].scaleb(shift, _ARITHMETIC), number.swapped[1] - shift)
    value = number.value.scaleb(shift, _ARITHMETIC)
    return replace(number, value=value, places=number.places - shift, mark="", swapped=swapped)


def turned(number: Number) -> Number:
    """The number with the other sign, as a loss of 3 is written for -3."""
    text = number.text.lstrip(f"{_SIGNS}＋－")
    if number.text[0] in f"+＋{text[0]}":
        text = f"-{text}"
    others = tuple(other.copy_negate() for other in number.others)
    swapped = number.swapped and (number.swapped[0].copy_negate(), number.swapped[1])
    return replace(number, text=text, value=number.value.copy_negate(), others=others, swapped=swapped)


def _going_on(given: Number, numbers: Iterable[Number]) -> list[Number]:
    """The ways to write the only number that has the digits of ``given`` and goes on in another way."""
    if given.mark:
        return []
    readings, digits = {given.value, *given.others}, _digits_in(given)
    found: dict[tuple[Any, ...], list[Number]] = {}
    for number in numbers:
        if _digits_in(number) == digits and not readings.isdisjoint((number.value, *number.others)):
            found.setdefault((number.kind, number.mark, number.value), []).append(number)
    if given.kind == "number":
        ways = [
            one
            for one in found.values()
            if one[0].kind != "number" or one[0].mark.isalpha() or one[0].text[-1:].isalpha()
        ]
    else:
        signs = [one for one in found.values() if one[0].kind != "number"]
        ways = signs or [one for one in found.values() if not one[0].mark]
    return ways[0] if len(ways) == 1 else []


def _digits_in(number: Number) -> str:
    """The digits of a number as ``digits_of`` gives them, without its exponent, sign and unit."""
    body = _BODY.match(number.text.translate(_HALF_WIDTH))
    return "" if body is None else digits_of(body[1])


def has_names_with_digits(text: str) -> bool:
    """Whether some digits of a text are no number, date or time but part of a name or an address."""
    rest = list(_blanked(_MARKER, text))
    for number in read_numbers(text):
        rest[number.start : number.end] = " " * (number.end - number.start)
    return any(character.isdigit() for character in rest)


def _blanked(pattern: re.Pattern[str], text: str) -> str:
    return pattern.sub(lambda match: " " * len(match.group()), text)


def _plain(text: str) -> str:
    """The text as its numbers are looked for: in half width, and each sign directly before its digits."""
    return _BEFORE_CURRENCY.sub(r"\2\1", _in_half_width(text))


def _in_half_width(text: str) -> str:
    """The text with its full-width digits, and the full-width signs that belong to them, as ASCII. No place changes."""
    if text.isascii():
        return text
    text = text.replace(_PERHAPS_POINT, "\ufffd")
    if _WIDE.search(text) is None:
        return text
    return _WIDE_SIGN.sub(_sign_in_half_width, text).translate(_WIDE_DIGITS)


def _sign_in_half_width(match: re.Match[str]) -> str:
    sign, start = match.group(), match.start()
    if sign == "．" and _FIRST_NUMBER.search(match.string, max(0, start - 10), start) is not None:
        return sign if _BEHIND_MARKER.match(match.string, start) else _PERHAPS_POINT
    return _WIDE_SIGNS[ord(sign)]


def _without_labels(text: str) -> str:
    """The text with blanks for its web addresses and for the numbers in front of list items and headings."""
    return _blanked(_MARKER, _blanked(_ADDRESS, text) if "://" in text else text)


def _without_moments(text: str) -> tuple[str, list[Number]]:
    """The text with blanks for its labels, dates and times, and those dates and times in order."""
    bare = _without_labels(text)
    found = _moments_of(bare, text)
    return _with_blanks(bare, found), found


def _with_blanks(text: str, moments: list[Number]) -> str:
    parts, at = [], 0
    for moment in moments:
        parts += [text[at : moment.start], " " * (moment.end - moment.start)]
        at = moment.end
    return "".join(parts) + text[at:] if parts else text


def _moments_of(text: str, written: str) -> list[Number]:
    """The dates and times of a text without its labels. ``written`` is the same text with them."""
    found = [moment for match in _CLOCK.finditer(text) if (moment := _clock(match)) is not None]
    clocks, end = [(moment.start, moment.end) for moment in found], 0
    for match in _CJK_DATE.finditer(text):
        after = bisect.bisect_left(clocks, (match.start(),))
        free = (after == 0 or clocks[after - 1][1] <= match.start()) and (
            after == len(clocks) or match.end() <= clocks[after][0]
        )
        if free and (date := _cjk_date(match)) is not None:
            found.append(date)
    clocks = sorted((moment.start, moment.end) for moment in found)
    for name in _MONTH_NAME.finditer(text):
        # A named date lies between two of the others.
        after = bisect.bisect_left(clocks, (name.start(),))
        earliest = max(end, clocks[after - 1][1] if after else 0)
        date = _named_date(text, name, earliest, clocks[after][0] if after < len(clocks) else len(text))
        if date is not None:
            found.append(date)
            end = date.end
    return _with_open_days(sorted(found, key=lambda number: number.start), written)


def _with_open_days(moments: list[Number], text: str) -> list[Number]:
    """The dates and times, those German days that may be none with what is left of the date without them."""
    items: list[tuple[int, int, int]] | None = None  # where the items of lists start, how far in, and their numbers
    for place, date in enumerate(moments):
        if date.kind != "date" or (german := _A_GERMAN_DAY.match(text, date.start)) is None:
            continue
        (year, month, day), start, end = date.value, date.start, date.end
        listed = False
        if _LINE_START.search(text, max(0, start - 8), start) is not None:
            if items is None:
                items = [(item.start(), len(item[1].translate(_INSET)), int(item[2])) for item in _ITEM.finditer(text)]
            own = bisect.bisect_right(items, (start, len(text))) - 1
            for step in (-1, 1):  # the item before this line, and the one behind, without those further in
                other = own + step
                while 0 <= other < len(items) and abs(items[other][0] - start) <= 2000:
                    if items[other][1] <= items[own][1] + 1:  # " 9." stands above "10."
                        listed |= 0 <= step * (items[other][2] - day) <= 1
                        break
                    other += step
        around = (max(0, start - 100), start), (end, end + 60)
        if listed or (german[1] and any(_ENGLISH_WORD.search(text, *part) is not None for part in around)):
            others = () if year is None else ((year, month, None),)
            moments[place] = replace(date, others=others, firm=year is not None)
    return moments


def _clock(match: re.Match[str]) -> Number | None:
    """The date or time that digits with ``-``, ``/``, ``.`` or ``:`` between them are, if they are one."""
    first, sign, second, third, minute, seconds, half = match.groups()
    text, start, end = match.string, match.start(), match.end()
    before = text[max(0, start - 2) : start]
    joined = _JOINED.match(before[-1:]) is not None
    if minute is not None:
        hour = int(first)
        if (
            (joined and not (before[-1:] == "T" and before[:-1].isdigit()))
            or before[-1:] in (":", ".")
            or len(first) > 2
        ):
            return None
        if hour > 24 or int(minute) > 59 or int(seconds or 0) > 60 or (half and not 1 <= hour <= 12):
            return None
        if half:
            hour = hour % 12 + (12 if half.lower() == "p" else 0)
        return Number(match.group(), start, end, "time", (hour, int(minute), None if seconds is None else int(seconds)))
    after = text[end : end + 2]
    goes_on = _JOINED.match(after) is not None or after[:1] == "年"  # the year of the next date
    if joined or (before[-1:] and before[-1:] == sign):
        return None
    if len(first) == 4 and sign in "-/" and len(third) <= 2:
        if (goes_on or after[:1] == "-") and not (after[:1] == "T" and after[1:].isdigit()):
            return None
        year, pairs = int(first), [(int(second), int(third))]
    elif len(first) <= 2 and sign in "./" and len(third) == 4 and not goes_on and after[:1] != "/":
        year, pairs = int(third), [(int(second), int(first))]
        if sign == "/":  # the month may also come first
            pairs = list(dict.fromkeys([*pairs, (int(first), int(second))]))
    elif (
        sign == "."
        and len(first) == len(second) == len(third) == 2
        and not goes_on
        and not (after[:1] == "." and after[1:].isalnum())
    ):
        year, pairs = (2000 if int(third) < 69 else 1900) + int(third), [(int(second), int(first))]
    else:
        return None
    dates = [(year, month, day) for month, day in pairs if 1 <= month <= 12 and 1 <= day <= 31]
    return Number(match.group(), start, end, "date", dates[0], tuple(dates[1:])) if dates else None


def _cjk_date(match: re.Match[str]) -> Number | None:
    year, month, day = (None if part is None else int(part) for part in match.groups())
    if (year is None and day is None) or not 1 <= (month or 0) <= 12 or (day is not None and not 1 <= day <= 31):
        return None
    return Number(match.group(), match.start(), match.end(), "date", (year, month, day))


def _named_date(text: str, name: re.Match[str], earliest: int, latest: int) -> Number | None:
    """The date around the name of a month, between two places: with a day before or after it, or with only a year."""
    start, end, day, year = name.start(), name.end(), None, None
    ended = name.group()[-1] == "." and name.group()[:-1] not in _SHORT_MONTHS
    if start < earliest or end > latest or text[start - 1 : start].isalnum() or text[start - 1 : start] == "_":
        return None
    before, after = _DAY_BEFORE.search(text, max(earliest, start - 12), start), _DAY_AFTER.match(text, end, latest)
    if before and 1 <= int(before[1]) <= 31:
        start, day = before.start(), int(before[1])
    elif after and not ended and 1 <= int(after[1]) <= 31 and name.group().rstrip(".") in _ENGLISH_MONTHS:
        if _GERMAN_IN.search(text, max(0, start - 4), start) is None:
            end, day = after.end(), int(after[1])
    if ended:
        end -= 1
    elif (match := _YEAR_AFTER.match(text, end, latest)) is not None:
        end, year = match.end(), int(match[1])
    if start < name.start() and before and before[2]:  # a day with a point
        shared = name.group().rstrip(".") in _SHARED_MONTHS
        if name.group().rstrip(".") not in _GERMAN_MONTHS and (year is None or not shared):
            start, day = name.start(), None  # the point ends a sentence
    if day is None and year is None:
        return None
    firm = day is not None or not name.group().startswith("Mars")  # "NASA's Mars 2020"
    month = _MONTH_NUMBERS[name.group().rstrip(".").lower()]
    return Number(text[start:end], start, end, "date", (year, month, day), firm=firm)


def _decimal_sign(bodies: Iterable[str]) -> str | None:
    """Which of ``.`` and ``,`` is the decimal sign of a text, if its numbers show it without a contradiction."""
    point = comma = False
    for body in bodies:
        if _POINT_DECIMAL.fullmatch(body):
            point = True
        elif _COMMA_DECIMAL.fullmatch(body):
            comma = True
        if point and comma:
            return None
    return "." if point else "," if comma else None


_POINT_DECIMAL = re.compile(r"\d{1,3}(?:,\d{3})+\.\d+|\d{1,3}(?:,\d{3}){2,}|0\.\d+|\d+\.(?:\d{1,2}|\d{4,})")
_COMMA_DECIMAL = re.compile(r"\d{1,3}(?:\.\d{3})+,\d+|\d{1,3}(?:\.\d{3}){2,}|0,\d+|\d+,(?:\d{1,2}|\d{4,})")
_GROUPS = re.compile(r"\d{1,3}(?:[.,]\d{3})+")
# Digits that are a thousand or a decimal, as in "1.234".
_THOUSAND_OR_DECIMAL = re.compile(r"[^\D0]\d{0,2}([.,])\d{3}")


def _reading(body: str, decimal: str | None) -> tuple[Decimal, list[Decimal], int] | None:
    """What digits with separators are: their value, other values they can have, and their decimals.

    ``None`` for digits that are no number, such as ``3.14.7``, or too many for the arithmetic.
    """
    bare = body.translate(_NO_GROUPS).replace("\u066b", ",")
    if _PERHAPS_POINT in bare:
        parts = bare.split(_PERHAPS_POINT)
        if not all(map(str.isdecimal, parts)) or len(bare) - 1 > _MAX_DIGITS:
            return None
        return Decimal(".".join(parts)), [Decimal(part) for part in parts], len(parts[1])
    marks = [character for character in bare if character in ".,"]
    if len(bare) - len(marks) > _MAX_DIGITS:
        return None
    pieces = [Decimal(piece) for piece in body.split(" ") if piece.isdigit()] if " " in body else []
    if not marks:
        return Decimal(bare), pieces, 0
    last = max(bare.rfind("."), bare.rfind(","))
    if len(set(marks)) == 2:
        whole, fraction = bare[:last], bare[last + 1 :]
        if bare.count(bare[last]) > 1 or _GROUPS.fullmatch(whole) is None:
            return None
        return Decimal(f"{whole.replace('.', '').replace(',', '')}.{fraction}"), [], len(fraction)
    parts = bare.split(marks[0])
    grouped = 1 <= len(parts[0]) <= 3 and parts[0][:1] != "0" and all(len(part) == 3 for part in parts[1:])
    if len(parts) > 2:
        # Three fields or more with commas can also be a list.
        fields = [Decimal(part) for part in parts] if marks[0] == "," else []
        return (Decimal("".join(parts)), fields, 0) if grouped else None
    fraction = Decimal(f"{parts[0] or 0}.{parts[1]}")
    if not grouped or bare != body:
        fields = [Decimal(part) for part in parts if part] if marks[0] == "," else []
        return fraction, pieces + fields, len(parts[1])
    whole = Decimal("".join(parts))
    if decimal is not None:
        return (fraction, [], 3) if marks[0] == decimal else (whole, [], 0)
    return (fraction, [whole], 3) if marks[0] == "." else (whole, [fraction], 0)


def _swapped(body: str, decimal: str | None) -> tuple[Decimal, int] | None:
    """What digits such as ``1.234`` are with ``,`` as the decimal sign, where the text does not show its own."""
    match = None if decimal is not None else _THOUSAND_OR_DECIMAL.fullmatch(body)
    if match is None:
        return None
    return (Decimal(body.replace(".", "")), 0) if match[1] == "." else (Decimal(body.replace(",", ".")), 3)


def _is_row(text: str, start: int, body: str) -> bool:
    """Whether the commas of a run of digits separate the fields of a row, as in a CSV file or a JSON list.

    With decimals they mostly group thousands, also in brackets: "[1,234.5 to 1,367.8]". Such a run is part of a row only
    if a field or the end of the line stands on both sides of it.
    """
    if "," not in body or _ROW.fullmatch(body) is None:
        return False
    before, after = text[max(0, start - 1) : start], text[start + len(body) : start + len(body) + 2]
    if "." in body:
        if before and before in _SIGNS:
            before = text[max(0, start - 2) : start - 1]
        ends = after[:1] in ("", "\r", "\n") or _FIELD.match(after) is not None
        return ends and before in ("", ",", "\n") and "," in (before, after[:1])
    return before in (",", "[") or after[:1] == "]" or (after[:1] == "," and after[1:].strip() != "")


def _fields(row: str) -> dict[str, int]:
    """The fields of a row, each with its first place in it. Only the first one can have a sign in front of it."""
    found: dict[str, int] = {}
    at = 0
    for field in row.split(","):
        if field:
            found.setdefault(field, at)
        at += len(field) + 1
    return found


def _numbers_of(match: re.Match[str], decimal: str | None, row: bool) -> list[Number]:
    """The number a match holds, the numbers of a row such as ``10,20,30``, or none if its digits are a name."""
    body, sign = match["body"], match["sign"] or ""
    reading = None if row else _reading(body, decimal)
    if reading is None:
        found, start = [], match.start("body") - len(sign)
        for field in (sign + body).split(",") if "," in body else ():
            single = _reading(field.lstrip(_SIGNS), ".") if field else None
            if single is not None:
                value = single[0].copy_negate() if field[0] in "-−–" else single[0]
                found.append(Number(field, start, start + len(field), "number", value, tuple(single[1]), single[2]))
            start += len(field) + 1
        return found
    value, others, places = reading
    swapped = _swapped(body, decimal)
    end, mark, kind, shift = match.end("body"), "", "number", int((match["exponent"] or "0").translate(_SUPERSCRIPTS))
    if shift:
        value, places = value.scaleb(shift, _ARITHMETIC), places - shift
        others = [other.scaleb(shift, _ARITHMETIC) for other in others]
        swapped = swapped and (swapped[0].scaleb(shift, _ARITHMETIC), swapped[1] - shift)
        shift = 0
    written = (match["unit"] or "").strip()
    unit = written.casefold()
    if match["exponent"]:
        end = match.end("exponent")
    if match["power"]:
        mark, end = match["power"], match.end("power")
        if mark in _FRACTIONS:
            others = [*others, _ARITHMETIC.add(value, Decimal(unicodedata.numeric(mark)))]
        else:
            power = int(mark.strip("^{}").translate(_SUPERSCRIPTS))
            mark, others = f"^{power}", [*others, _ARITHMETIC.power(value, power)]
    if unit in POINT_WORDS:
        kind, end = "points", match.end()
    elif unit in PERCENT_WORDS or unit in (*PERCENT_SIGNS, "‰"):
        kind, end, shift = "percent", match.end(), shift - (unit == "‰")
    elif unit in SCALE_WORDS:
        others, shift, end = [*others, value], shift + SCALE_WORDS[unit], match.end()
    elif unit in OPEN_SCALES:
        mark += written if unit in ("m", "b", "t") else unit  # "5 m" is not "5M"
        others = [*others, value.scaleb(OPEN_SCALES[unit], _ARITHMETIC)]
    value, places = value.scaleb(shift, _ARITHMETIC), places - shift
    if swapped is not None:
        swapped = swapped[0].scaleb(shift, _ARITHMETIC), swapped[1] - shift
    if sign and sign != "+":
        value, others = value.copy_negate(), [other.copy_negate() for other in others]
        swapped = swapped and (swapped[0].copy_negate(), swapped[1])
    open_ones = tuple(other for other in others if other.is_finite())
    start = match.start("body") - len(sign)
    written = match.string[start:end]
    return [Number(written, start, end, kind, value, open_ones, places, " " not in body, mark, swapped)]


# --------------------------------------------------------------------------- comparing


def rounds_to(exact: Decimal, short: Decimal, places: int, *, whole_zeros: bool = True) -> bool:
    """Whether ``short``, written with ``places`` decimals, is another number than ``exact`` but ``exact`` rounded.

    Half up and half even both count. ``places`` is negative for a number of millions. A whole number from 100 that
    ends in zeros also counts when it is ``exact`` rounded to those zeros and at most 5 % away, unless
    ``whole_zeros`` is false.
    """
    if exact == short or not exact or (short and abs(exact.adjusted() - short.adjusted()) > 1):
        return False
    if _rounded(exact, short, places):
        return True
    if not whole_zeros or places != 0 or short.copy_abs() < 100:
        return False
    digits = str(int(short.copy_abs()))
    zeros = len(digits) - len(digits.rstrip("0"))
    away = _ARITHMETIC.multiply(_ARITHMETIC.subtract(exact, short).copy_abs(), 20)
    return zeros > 0 and away <= exact.copy_abs() and _rounded(exact, short, -zeros)


def _rounded(exact: Decimal, short: Decimal, places: int) -> bool:
    step = Decimal((0, (1,), -places))
    return any(exact.quantize(step, mode, _ARITHMETIC) == short for mode in (ROUND_HALF_UP, ROUND_HALF_EVEN))


def compare_numbers(wanted: Number, seen: Number) -> str | None:
    """How a number of a claim relates to one of its evidence: ``same``, ``rounded``, ``unclear`` or ``None``."""
    if wanted.kind == "date":
        return _compare_dates(wanted, seen) if seen.kind == "date" else None
    if wanted.kind == "time":
        # Without seconds a time is any second of its minute.
        minute = seen.kind == "time" and wanted.value[:2] == seen.value[:2]
        return SAME if minute and wanted.value[2] in (None, seen.value[2]) else None
    if seen.kind == "date":
        if wanted.kind != "number":
            return None
        if seen.value[0] == wanted.value:
            return UNCLEAR if wanted.mark else SAME  # "2020 m" is no year
        return UNCLEAR if any(wanted.value == reading[2] for reading in (seen.value, *seen.others)) else None
    if seen.kind == "time":
        return None
    if (wanted.kind, wanted.mark, _spelled(wanted)) == (seen.kind, seen.mark, _spelled(seen)):
        return SAME  # even if the rest of one text shows another decimal sign than that of the other
    mine = {value.copy_abs() for value in (wanted.value, *wanted.others)}
    theirs = {value.copy_abs() for value in (seen.value, *seen.others)}
    if wanted.firm and seen.firm and wanted.kind == seen.kind:
        # "1.5 M" and "1.5 B" are read as 1.5 and are not the same.
        alike = SAME if wanted.mark == seen.mark else UNCLEAR
        if wanted.value == seen.value:
            return alike
        if rounds_to(seen.value, wanted.value, wanted.places):
            years = not wanted.mark and _is_year(wanted.text) and _is_year(seen.text)
            exact = years or _says_all_or_nothing(wanted)
            return ROUNDED if alike == SAME and not exact else UNCLEAR
    if mine & theirs:
        return UNCLEAR
    if {wanted.kind, seen.kind} == {"percent", "number"}:
        percents, numbers = (mine, theirs) if wanted.kind == "percent" else (theirs, mine)
        if any(number.scaleb(2, _ARITHMETIC) in percents for number in numbers):
            return UNCLEAR
    return None


def _spelled(number: Number) -> tuple[str, ...]:
    """A number as it is written, whatever the width of its digits, signs and blanks."""
    return tuple((number.text if number.text.isascii() else number.text.translate(_HALF_WIDTH)).split())


def _says_all_or_nothing(wanted: Number) -> bool:
    """Whether a rounded number says something else than the exact one, as "0 %" does for 0.4 % and "100 %" for 99.6 %."""
    return not wanted.value or (wanted.kind == "percent" and wanted.value.copy_abs() == 100)


def _is_year(text: str) -> bool:
    """Whether a number is written as a year is. 2020 does not stand for 2019, but "2,000" does for "1,998"."""
    return len(text) == 4 and text.isdecimal() and 1800 <= int(text) < 2100


def _rounding_range(short: Decimal, places: int) -> tuple[Decimal, Decimal]:
    """The smallest and the largest number that can round to ``short``, by the rules of ``rounds_to``."""
    size, do = short.copy_abs(), _ARITHMETIC
    half = Decimal((0, (5,), -places - 1))
    low, high = do.subtract(size, half), do.add(size, half)
    if places == 0 and size >= 100 and (zeros := len(str(int(size))) - len(str(int(size)).rstrip("0"))):
        half = Decimal((0, (5,), zeros - 1))
        low = do.max(do.subtract(size, half), do.divide(do.multiply(size, 20), Decimal(21)))
        high = do.min(do.add(size, half), do.divide(do.multiply(size, 20), Decimal(19)))
    return (high.copy_negate(), low.copy_negate()) if short.is_signed() and size else (low, high)


def _compare_dates(wanted: Number, seen: Number) -> str | None:
    if _spelled(wanted) == _spelled(seen) and (wanted.others, wanted.firm) == (seen.others, seen.firm):
        return SAME
    pairs = [(mine, theirs) for mine in (wanted.value, *wanted.others) for theirs in (seen.value, *seen.others)]
    if seen.firm and all(_fits(mine, theirs) for mine, theirs in pairs):
        return SAME  # also if ``wanted`` is perhaps no date, for then it needs no evidence
    return UNCLEAR if any(_fits(mine, theirs) or _fits(theirs, mine) for mine, theirs in pairs) else None


def _fits(wanted: tuple[int | None, ...], seen: tuple[int | None, ...]) -> bool:
    return all(part is None or part == other for part, other in zip(wanted, seen, strict=True))


# --------------------------------------------------------------------------- looking up


def digits_of(body: str) -> str:
    """The digits of a number without separators and outer zeros, which every way to write it shares."""
    return _in_ascii(body.translate(_DIGITS_ONLY)).strip("0") or "0"


def _in_ascii(text: str) -> str:
    if text.isascii():
        return text
    return "".join(str(unicodedata.decimal(character, character)) for character in text)


# Numbers by what they have in common, and for each the first way to write one in each group.
_Table = dict[tuple[Any, ...], dict[int, int]]


class _Moments:
    """The dates and times of a text, each way to write one once, by what another one has in common with them."""

    def __init__(self, moments: list[Number]) -> None:
        first: dict[tuple[Any, ...], Number] = {}
        for moment in moments:
            first.setdefault((moment.text, moment.others, moment.firm), moment)  # "8. Mai" is not everywhere certain
        self.all = moments
        self.dates = [moment for moment in first.values() if moment.kind == "date"]
        self._by_day: dict[int | None, Number] = {}
        # The dates of a text by year, month and day, by month and day, and by year and month.
        self._by_date: dict[tuple[Any, ...], list[Number]] = {}
        self._by_time: dict[tuple[int | None, ...], Number] = {}
        for moment in first.values():
            if moment.kind == "time":
                self._by_time.setdefault(moment.value, moment)
                self._by_time.setdefault(moment.value[:2], moment)
                continue
            for year, month, day in (moment.value, *moment.others):
                self._by_day.setdefault(day, moment)
                for key in ((year, month, day), ("day", month, day), ("month", year, month)):
                    self._by_date.setdefault(key, []).append(moment)

    def with_day(self, value: Decimal) -> Number | None:
        """The first date on some day of a month."""
        return self._by_day.get(int(value)) if value == value.to_integral_value() and 1 <= value <= 31 else None

    def like(self, wanted: Number) -> list[Number]:
        """The dates or times that can have a relation to ``wanted``, in the order of the text."""
        if wanted.kind == "time":
            seen = self._by_time.get(wanted.value[:2] if wanted.value[2] is None else wanted.value)
            return [] if seen is None else [seen]
        keys: list[tuple[Any, ...]] = []
        for year, month, day in (wanted.value, *wanted.others):
            keys += [(year, month, day), (None, month, day), (year, month, None)]
            # Only a date without a year can be one of any year, and only one without a day any day of its month.
            keys += [("day", month, day)] if year is None else [("month", year, month)] if day is None else []
        found = {date.start: date for key in keys for date in self._by_date.get(key, ())}
        return [found[start] for start in sorted(found)]


class NumberIndex:
    """The numbers of a text of any length, found by their digits.

    The text is gone through once. Each distinct way in which it writes a number is read when a number with the same
    digits is looked for, or once for all numbers that are looked for as rounded. Every answer then comes from a table,
    so it takes the same time in any text.
    """

    def __init__(self, text: str) -> None:
        self._raw = text
        self.text = text = _plain(text)
        self._clean, moments = _without_moments(text)
        self._moments = _Moments(moments)
        # Ways to write a number: (match, digits, row or date it is part of, its place in that). Each group is in the
        # order of the text.
        found = [
            [(sign + match, body) for match, body, sign in dict.fromkeys(scan.findall(self._clean))] for scan in _SCANS
        ]
        self._decimal = _decimal_sign(body for group in found for _, body in group)
        lists = {body for group in found for _, body in group if "," in body and _reading(body, None) is None}
        longer = dict.fromkeys(
            written[: written.index(body) + len(body)] for group in found for written, body in group if body in lists
        )
        rows, only_rows = self._find_rows()
        years = [(str(date.value[0]), date.text) for date in self._moments.dates]
        groups: list[list[tuple[str, str, str | None, int]]] = [
            *(
                [(written, body, None, 0) for written, body in group if not (body in lists or written in only_rows)]
                for group in found
            ),
            *(
                [(field, field.lstrip(_SIGNS), row, at) for row in of for field, at in _fields(row).items()]
                for of in (longer, rows)
            ),
            [
                (date[at : at + 4], date[at : at + 4], date, at)
                for year, date in dict.fromkeys(years)
                if (at := _in_ascii(date).find(year)) >= 0
            ],
        ]
        self._written = [entry for group in groups for entry in group]
        self._group = [number for number, group in enumerate(groups) for _ in group]
        self._years = len(groups) - 1  # the group of the years of dates
        self._by_digits: dict[str, list[int]] = {}
        raised = _RAISED.search(self._clean) is not None
        for index, (written, body, _, _) in enumerate(self._written):
            digits = [digits_of(body)]
            if "," in body or " " in body or _PERHAPS_POINT in body:
                digits += [digits_of(part) for part in re.split(f"[, {_PERHAPS_POINT}]", body)]
            if raised and _RAISED.search(written) is not None and (number := self._number(index)) is not None:
                digits += [digits_of(format(other.copy_abs(), "f")) for other in number.others]
            for key in dict.fromkeys(digits):
                self._by_digits.setdefault(key, []).append(index)
        self._tables: dict[str, tuple[_Table, _Table]] = {}
        self._different: dict[str, list[Number]] = {}
        self._meant: dict[tuple[str, str, str], Number | None] = {}
        self._parts: dict[tuple[int | None, int, int | None], tuple[int, int]] | None = None
        self._sizes: dict[tuple[str, int, str | None], tuple[list[Decimal], list[int]]] | None = None
        self._places: dict[int, tuple[int, int]] = {}
        self._words: dict[Decimal, tuple[str, tuple[int, int]] | None] = {}
        self._known: dict[tuple[Any, ...], tuple[str, tuple[int, int]] | None] = {}
        self._starts: dict[str, int] = {}
        self._names: tuple[str, set[str]] | None = None
        self._unnamed: dict[tuple[int, int], re.Match[str]] | None = None

    def _find_rows(self) -> tuple[list[str], set[str]]:
        """The rows of the text with their signs, and what is written like a number but is a row wherever it stands."""
        rows: dict[str, None] = {}
        inside, outside = set(), set()
        if _ROW.search(self._clean) is not None:
            for match in _NUMBERS[0].finditer(self._clean):
                body = match["body"]
                if "," not in body or _ROW.fullmatch(body) is None:
                    continue
                sign = match["sign"] or ""
                if _is_row(self._clean, match.start(), body):
                    rows[sign + body] = None
                    inside.add(sign + match.group())
                else:
                    outside.add(sign + match.group())
        return list(rows), inside - outside

    def _word(self, value: Decimal) -> tuple[str, tuple[int, int]] | None:
        """The English word for a whole number: ``same`` with its first place, or ``unclear`` if it may be a part of
        another number everywhere.

        It is found as "three", "Three" or "THREE", not in "twenty-three", "three million" or "three percent". There
        is none for 1, because "one" mostly is no number, and 100 is "a hundred" or "one hundred".
        """
        if value not in _WORDS_OF_NUMBERS:
            return None
        if value not in self._words:
            places: dict[str, tuple[int, int]] = {}
            ways = [
                way
                for word in _WORDS_OF_NUMBERS[value]
                for way in (word, word.capitalize(), word.title(), word.upper())
            ]
            for word in dict.fromkeys(ways):
                at = self.text.find(word)
                while at >= 0:
                    end = at + len(word)
                    relation = self._relation_of_word(int(value), at, end)
                    if relation is not None and (relation not in places or at < places[relation][0]):
                        places[relation] = at, end
                    at = -1 if relation == SAME else self.text.find(word, end)
            self._words[value] = next(((name, places[name]) for name in (SAME, UNCLEAR) if name in places), None)
        return self._words[value]

    def _relation_of_word(self, value: int, at: int, end: int) -> str | None:
        """Whether a number word that stands at a place is that number, may be a part of another one, or is one."""
        before, after = self.text[max(0, at - 40) : at], self.text[end : end + 40]
        if any(character.isalnum() or character == "_" for character in (before[-1:], after[:1])):
            return None
        if _PART_BEFORE.search(before) or _PART_AFTER.match(after):
            return None
        if (value in (*range(10), 100) and _TENS_BEFORE.search(before)) or (
            20 <= value < 100 and _UNIT_AFTER.match(after)
        ):
            return None
        if value == 100 and _REST_AFTER.match(after):
            return None
        maybe = _MAYBE_BEFORE.search(before) or _MAYBE_AFTER.match(after)
        return UNCLEAR if maybe or (value == 100 and _HALF_BEFORE.search(before)) else SAME

    def has(self, wanted: Number) -> bool:
        """Whether the text has the same number."""
        found = self.relation(wanted)
        return found is not None and found[0] == SAME

    @property
    def decimal_sign(self) -> str | None:
        """The decimal sign that the numbers of the text show, if they show one."""
        return self._decimal

    def meant(self, given: Number) -> Number | None:
        """The number of the text that ``given``, read alone, stands for: as ``number_meant`` finds it, a word or a year."""
        key = given.kind, given.mark, given.text
        if key not in self._meant:
            digits = _digits_in(given)
            ways = self._table(digits)[0].get((given.kind, given.mark, _spelled(given)))
            if ways is not None:
                found = self._number(min(ways.values()))
            elif digits in self._by_digits:
                found = number_meant(given, self._values_with(digits))
            else:
                found = None
            self._meant[key] = given if found is None and self.has(given) else found  # or as a word: "three"
        return self._meant[key]

    def _values_with(self, digits: str) -> list[Number]:
        """The numbers with some digits, each value once, however many ways the text has to write it."""
        if digits not in self._different:
            found: dict[tuple[Any, ...], Number] = {}
            for index in self._by_digits[digits]:
                number = self._number(index)
                if number is not None:
                    found.setdefault((number.kind, number.mark, number.value), number)
            self._different[digits] = list(found.values())
        return self._different[digits]

    def relation(self, wanted: Number) -> tuple[str, tuple[int, int]] | None:
        """The closest relation that some number of the text has to ``wanted``, and the first place of it.

        ``same`` is closer than ``rounded``, and that than ``unclear``. A number word counts like digits. ``named`` comes
        last: the digits stand in the text only in a name, an address or a marker.
        """
        key = (wanted.text, wanted.kind, wanted.value, wanted.others, wanted.places, wanted.firm, wanted.mark)
        if key not in self._known:
            found = self._moment(wanted) if wanted.kind in ("date", "time") else self._closest(wanted)
            if wanted.kind == "number" and (word := self._word(wanted.value)) is not None:
                # "2.4 m" and "10²" are not what a word says.
                relation = UNCLEAR if wanted.mark else word[0]
                if found is None or (relation == SAME and found[0] != SAME):
                    found = relation, word[1]
            if wanted.kind == "number" and found is None and (name := self._name(wanted)) is not None:
                found = NAMED, name
            self._known[key] = found
        return self._known[key]

    def _name(self, wanted: Number) -> tuple[int, int] | None:
        """The first place where the digits of a number stand, although not as a number of the text."""
        if self._names is None:
            text = self._undated
            runs = {_in_ascii(run) for run in _RUN.findall(text)}
            # "3" and "3.14" are parts of "3.14.7".
            parts = [run.split(".", 3) for run in runs if run.count(".") > 1]
            self._names = text, runs | {".".join(part[:size]) for part in parts for size in (1, 2, 3)}
        plain = wanted.text.translate(_HALF_WIDTH).strip(_SIGNS)
        if _in_ascii(plain) not in self._names[1]:
            return None
        match = re.compile(rf"(?<!\d)(?<!\d[.,]){re.escape(plain)}(?!\d)").search(self._names[0])
        return None if match is None else match.span()

    def _closest(self, wanted: Number) -> tuple[str, tuple[int, int]] | None:
        readings = [reading.copy_abs() for reading in (wanted.value, *wanted.others)]
        same, _ = self._table(digits_of(format(readings[0], "f")))
        found = [same.get((wanted.kind, wanted.mark, wanted.value), {})] if wanted.firm else []
        found.append(same.get((wanted.kind, wanted.mark, _spelled(wanted)), {}))
        if (place := self._first(found)) is not None:
            return SAME, place
        rounded, nearly = self._rounded_from(wanted) if wanted.firm else ({}, {})
        if (place := self._first([rounded])) is not None:
            return ROUNDED, place
        found = [nearly]
        for reading in readings:
            _, unclear = self._table(digits_of(format(reading, "f")))
            found += [unclear.get((kind, reading), {}) for kind in ("number", "percent", "points")]
            if wanted.kind != "points":  # 12 % is 0.12
                other, shift = ("number", -2) if wanted.kind == "percent" else ("percent", 2)
                found.append(unclear.get((other, reading.scaleb(shift, _ARITHMETIC)), {}))
        if (place := self._first(found)) is not None:
            return UNCLEAR, place
        date = self._moments.with_day(wanted.value) if wanted.kind == "number" else None
        return None if date is None else (UNCLEAR, (date.start, date.end))

    def _first(self, found: Iterable[dict[int, int]]) -> tuple[int, int] | None:
        """The first place of some ways to write a number, given as the first way of each group."""
        firsts: dict[int, int] = {}
        for ways in found:
            for group, index in ways.items():
                firsts[group] = min(index, firsts.get(group, index))
        for index in firsts.values():
            if index not in self._places:
                start, end = self._place(index)
                self._places[index] = _start_of(start, self._raw), end
        return min((self._places[index] for index in firsts.values()), default=None)

    def has_without_scale(self, wanted: Number) -> bool:
        """Whether the text has a number without its scale, as a table in thousands has 1,234 for "1.2 million".

        A word behind the number says what it counts, so "1,234 pages" is none. One with a capital can start the next
        field of a table.
        """
        scaled = by_scale(wanted)
        if wanted.kind != "number" or not (scaled.text[-1].isalpha() or (wanted.mark and scaled is not wanted)):
            return False
        for shift in (3, 6, 9):
            value = scaled.value.scaleb(-shift, _ARITHMETIC)
            if value.copy_abs() < 1:
                break
            # With the text of a year, so that no year of the text counts: 2 million is not the 2019 of "in 2019".
            smaller = replace(scaled, text="2000", value=value, places=scaled.places + shift, mark="")
            for index in self._rounded_from(smaller)[0].values():
                behind = _WORD_BEHIND.match(self.text, self._place(index)[1])
                if behind is None or behind[1].isupper():
                    return True
        return False

    def _number(self, index: int) -> Number | None:
        """The number that a way to write one is."""
        written, body, row, _ = self._written[index]
        match = _NUMBERS[body.startswith(".")].search(written)
        numbers = [] if match is None else _numbers_of(match, self._decimal if row is None else ".", False)
        return numbers[0] if numbers else None

    def _table(self, digits: str) -> tuple[_Table, _Table]:
        """The numbers with some digits: by what makes two of them the same, and by each of their readings.

        Each entry has the first way to write such a number for each group.
        """
        if digits not in self._tables:
            same: _Table = {}
            unclear: _Table = {}
            for index in self._by_digits.get(digits, ()):
                number, group = self._number(index), self._group[index]
                if number is None:
                    continue
                keys: list[tuple[Any, ...]] = [(number.kind, number.mark, _spelled(number))]
                if number.firm:
                    keys.append((number.kind, number.mark, number.value))
                for key in keys:
                    same.setdefault(key, {}).setdefault(group, index)
                for reading in (number.value, *number.others):
                    unclear.setdefault((number.kind, reading.copy_abs()), {}).setdefault(group, index)
            self._tables[digits] = same, unclear
        return self._tables[digits]

    def _rounded_from(self, wanted: Number) -> tuple[dict[int, int], dict[int, int]]:
        """The first number of each group that rounds to ``wanted``, and the first that does so except for its mark."""
        if self._sizes is None:
            self._sizes = self._by_size()
        low, high = _rounding_range(wanted.value, wanted.places)
        ends = [end == wanted.value or rounds_to(end, wanted.value, wanted.places) for end in (low, high)]
        alike: dict[int, int] = {}
        nearly: dict[int, int] = {}
        for group in range(self._group[-1] + 1 if self._group else 0):
            for mark, found in ((wanted.mark, alike), (None, nearly)):
                sizes, indexes = self._sizes.get((wanted.kind, group, mark), ([], []))
                start = (bisect.bisect_left if ends[0] else bisect.bisect_right)(sizes, low)
                end = (bisect.bisect_right if ends[1] else bisect.bisect_left)(sizes, high)
                ways = indexes[start:end]
                if found is alike and not wanted.mark and _is_year(wanted.text):
                    ways = [index for index in ways if not _is_year(self._written[index][0])]
                if ways:
                    found[group] = min(ways)
        return ({}, nearly) if _says_all_or_nothing(wanted) else (alike, nearly)

    def _by_size(self) -> dict[tuple[str, int, str | None], tuple[list[Decimal], list[int]]]:
        """The certain numbers in the order of their size, by kind, group and mark, and with any mark under ``None``."""
        found: dict[tuple[str, int], dict[str, list[tuple[Decimal, int]]]] = {}
        for index, (written, body, row, _) in enumerate(self._written):
            if " " in body or (row is not None and "," not in row):  # no certain number, or the year of a date
                continue
            kind, mark = "number", ""
            if written == body:
                reading = _reading(body, self._decimal if row is None else ".")
                value = None if reading is None else reading[0]
            else:
                number = self._number(index)
                value = None if number is None else number.value
                kind, mark = (kind, mark) if number is None else (number.kind, number.mark)
            if value is not None:
                found.setdefault((kind, self._group[index]), {}).setdefault(mark, []).append((value, index))
        sizes: dict[tuple[str, int, str | None], tuple[list[Decimal], list[int]]] = {}
        for (kind, group), marks in found.items():
            for ways in marks.values():
                ways.sort()
            every = (
                next(iter(marks.values()))
                if len(marks) == 1
                else sorted(way for ways in marks.values() for way in ways)
            )
            for mark, ways in (*marks.items(), (None, every)):
                sizes[kind, group, mark] = [value for value, _ in ways], [index for _, index in ways]
        return sizes

    def _place(self, index: int) -> tuple[int, int]:
        """Where a way to write a number stands first."""
        written, body, row, inside = self._written[index]
        if row is not None:
            start = self._row(row) + inside
            return start, start + len(written)
        pattern, plain = _NUMBERS[body.startswith(".")], written.lstrip(_SIGNS)
        signed = len(written) - len(plain)

        def stands(at: int) -> bool:
            # A number that starts earlier can go on to here, as "1'200" does over "200".
            start = _LEADING.search(self._clean, max(0, at - 64), at + signed).start()
            for match in pattern.finditer(self._clean, start, at + len(written) + 24):
                if match.start() >= at + signed:
                    whole = match.start() == at + signed and match.group() == plain
                    return (
                        whole
                        and (match["sign"] is not None) == bool(signed)
                        and not _is_row(self._clean, match.start(), body)
                    )
            return False

        # The same characters can stand inside a longer number or a name first. After a few places the text is searched
        # for them with a digit or letter on neither side.
        first = at = self._clean.find(written)
        for _ in range(16):
            if stands(at):
                break
            at = self._clean.find(written, at + 1)
        else:
            after = r"(?!\d|[.,]\d)" if written[-1].isdecimal() else ""
            alone = re.compile(
                rf"{re.escape(written)}{after}(?<!{_LETTER}[\s\S]{{{len(written)}}})(?<!\d[\s\S]{{{len(written)}}})"
            )
            at = next((match.start() for match in alone.finditer(self._clean, at) if stands(match.start())), first)
        number = self._number(index)
        return at, at + (len(written) if number is None else number.end)

    def _row(self, row: str) -> int:
        """Where a row, or a date, stands first."""
        if row not in self._starts:
            digits = row.lstrip(_SIGNS)
            first = at = self.text.find(row)
            while at >= 0:
                start, end = at + len(row) - len(digits), at + len(row)
                alone = not (self.text[max(0, at - 1) : at].isdecimal() or self.text[end : end + 1].isdecimal())
                if alone and (_ROW.fullmatch(digits) is None or _is_row(self._clean, start, digits)):
                    first = at
                    break
                at = self.text.find(row, at + 1)
            self._starts[row] = first
        return self._starts[row]

    def _moment(self, wanted: Number) -> tuple[str, tuple[int, int]] | None:
        unclear = None
        for seen in self._moments.like(wanted):
            relation = compare_numbers(wanted, seen)
            if relation == SAME:
                return SAME, (seen.start, seen.end)
            if relation is not None and unclear is None:
                unclear = seen.start, seen.end
        if unclear is None and wanted.kind == "date":
            unclear = self._apart(*wanted.value)
            if unclear is None and not wanted.firm and wanted.value[0] is not None:
                unclear = self._whole(wanted.value[0])  # "Mars 2020" may be a name and a year
        return None if unclear is None else (UNCLEAR, unclear)

    def _apart(self, year: int | None, month: int, day: int | None) -> tuple[int, int] | None:
        """A place that leaves open whether the text has a date, because its parts stand there, but not as one date.

        A month without a year of its own can be one of any year in the text, and a day without a month one of the month
        of a date close to it. Where a year stands in no date that can be read, the month may stand beside it in other
        words or in another language.
        """
        if self._parts is None:
            self._parts = {}
            self._find_months()
            self._find_days()
        place = self._parts.get((year, month, day))
        if place is None and day is None and year is not None and self._whole(year) is not None:
            place = self._parts.get((None, month, None))
        if place is None and day is not None:
            place = self._parts.get((None, month, day)) or self._day(year, day)
        if place is None and year is not None and (day is None or self._whole(day, dates=False)):
            place = self._whole(year, dates=False)
        return place

    def _whole(self, value: int, *, dates: bool = True) -> tuple[int, int] | None:
        """The first place of a whole number, or of one that stands in no date."""
        ways = self._table(digits_of(str(value)))[0].get(("number", "", Decimal(value)), {})
        return self._first([{group: index for group, index in ways.items() if dates or group != self._years}])

    @functools.cached_property
    def _undated(self) -> str:
        """The text with blanks for its dates and times."""
        return _with_blanks(self.text, self._moments.all)

    def _find_months(self) -> None:
        """The months that have no year of their own, and dates such as "2020.03.18", which can be versions."""
        for match in _YEAR_FIRST.finditer(self.text):
            year, month, day = map(int, match.groups())
            for date in ((year, month, day), (year, month, None)):
                self._parts.setdefault(date, match.span())
        dates = [date for date in self._moments.all if date.kind == "date" and date.value[0] is not None]
        starts = [date.start for date in dates]
        found = [
            (name.start(), name.end(), _MONTH_NUMBERS[name.group().rstrip(".").lower()])
            for name in _MONTH_NAME.finditer(self.text)
            if not self.text[max(0, name.start() - 1) : name.start()].isalnum()
        ]
        found += [(sign.start(), sign.end(), int(sign[1])) for sign in _CJK_MONTH.finditer(self.text)]
        for start, end, month in sorted(found):
            at = bisect.bisect_right(starts, start) - 1
            if at < 0 or start >= dates[at].end:
                self._parts.setdefault((None, month, None), (start, end))

    def _find_days(self) -> None:
        """The days without a month of their own that stand close to a date, in its month."""
        seen: dict[tuple[int | None, int], int] = {}  # up to where the text was gone through for a month
        for date in self._moments.all:
            if date.kind != "date":
                continue
            year, month, _ = date.value
            start, end = max(0, date.start - _CLOSE, seen.get((year, month), 0)), date.end + _CLOSE
            for day in _DAY_ALONE.finditer(self._undated, start, end):
                if not self._undated[day.end() : day.end() + 1].isdecimal():  # the end may be inside a number
                    self._parts.setdefault((year, month, int(day[1])), day.span())
            seen[year, month] = end - 2

    def _day(self, year: int | None, day: int) -> tuple[int, int] | None:
        """The first place of a day with its year after it, or of the day alone if no year is asked for."""
        if year is None:
            found = self._closest(Number(str(day), 0, 0, "number", Decimal(day)))
            return found[1] if found is not None and found[0] == SAME else None
        if self._unnamed is None:
            self._unnamed = {}
            for match in _DAY_AND_YEAR.finditer(self._undated):
                self._unnamed.setdefault((int(match[2]), int(match[1])), match)
        match = self._unnamed.get((year, day))
        return None if match is None else match.span()
