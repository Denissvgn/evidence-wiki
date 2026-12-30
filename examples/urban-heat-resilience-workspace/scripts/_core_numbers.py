#!/usr/bin/env python3
"""Numbers, percentages, dates and times as a text writes them, and whether two of them are the same.

A number is read once, with its sign, its percent sign and its scale word. Where a text leaves its reading
open (``1.234`` can be a thousand or a decimal, ``2.4 m`` a length or millions), the number keeps the other
readings, and a match with one of those is ``unclear``, never ``same``. Digits inside a name (``GPT-4``,
``3.14.7``), web addresses and the markers of lists and headings are no numbers. A number that a text has only
there is ``named`` in it. The month of a date and the parts of a time are not even that: a time stamp would
otherwise stand beside almost any count.

``8.30 Uhr``, ``14h05`` and ``7 p.m.`` are times too. What may be one (``8.30``, ``14 h``, ``2h 03m 23s``) stays a
number that may be that time, and one with a unit may be the same amount in another unit (``900 ms`` and ``0.9 s``);
such a match is ``unclear``.
"""

from __future__ import annotations

import bisect
import functools
import itertools
import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Context, Decimal
from fractions import Fraction
from typing import Any

SAME, ROUNDED, UNCLEAR, NAMED = "same", "rounded", "unclear", "named"

SCALE_WORDS = {
    "thousand": 3, "million": 6, "billion": 9, "trillion": 12,
    "тысяча": 3, "тысячи": 3, "тысяч": 3, "тыс": 3, "миллион": 6, "миллиона": 6, "миллионов": 6, "млн": 6,
    "миллиард": 9, "миллиарда": 9, "миллиардов": 9, "млрд": 9, "триллион": 12, "триллиона": 12, "триллионов": 12, "трлн": 12,
    "tausend": 3, "millionen": 6, "milliarde": 9, "milliarden": 9, "billionen": 12,
    "mille": 3, "millions": 6, "milliard": 9, "milliards": 9,
    "millón": 6, "millones": 6, "mil millones": 9, "billón": 12, "billones": 12,
    "tsd": 3, "mio": 6, "mln": 6, "mrd": 9, "bn": 9, "bln": 9,
}  # fmt: skip
# What can be a scale and can be something else, as "m" for metres. A German "Billion" is read as the English one, and
# "3 mil", which is 3000 in Spanish and 3 million in English, is left open.
OPEN_SCALES = {
    "k": 3, "m": 6, "mn": 6, "b": 9, "t": 12, "tn": 12,
    "百": 2, "千": 3, "万": 4, "萬": 4, "百万": 6, "百萬": 6, "千万": 7, "千萬": 7, "亿": 8, "億": 8,
    "兆": 12, "万亿": 12, "萬億": 12,
}  # fmt: skip
_LARGE_SIGNS = "百千万萬亿億兆"
_SIMPLIFIED = str.maketrans("萬億", "万亿")  # each two is one sign, in the traditional and the simplified script
PERCENT_SIGNS = "%％"
CURRENCIES = "$€£¥₽₹＄￡￥"
CURRENCY_CODES = "USD|EUR|GBP|CHF|JPY|CNY|RMB|RUB|INR|AUD|CAD|NZD|HKD|SGD|SEK|NOK|DKK|PLN|CZK|HUF|BRL|MXN|ZAR|KRW"
# Those that can stand right in front of the digits, as in "EUR5 million". Left out are those that mostly make a name with
# a digit: CAD2024 is a program, DKK1 and ZAR1 are genes, and BRL49653 is a drug.
_JOINED_CODES = "|".join(code for code in CURRENCY_CODES.split("|") if code not in ("CAD", "DKK", "BRL", "ZAR"))
# What can stand between a sign and its amount: "-€5", "-€ 5", "-US$5", "-USD 5" and "-USD5".
BEFORE_AMOUNT = (
    rf"(?:(?:(?:US|[ACS]|NZ|HK)?\$|[{CURRENCIES[1:]}])[ \u00a0\u202f\u2009]?|(?:{CURRENCY_CODES})[ \u00a0\u202f\u2009]"
    rf"|(?:{_JOINED_CODES}))"
)
PERCENT_WORDS = (
    "percent", "pct", "per cent", "процент", "процента", "процентов", "prozent", "pour cent", "pourcent", "por ciento",
)  # fmt: skip
_PER_MILLE_WORDS = ("per mille", "per mill", "per mil", "promille", "pour mille", "por mil", "промилле")
POINT_WORDS = (
    "percentage point", "percentage points", "pp", "prozentpunkt", "prozentpunkte", "prozentpunkten",
    "point de pourcentage", "points de pourcentage", "punto porcentual", "puntos porcentuales",
    "процентный пункт", "процентного пункта", "процентных пункта", "процентных пунктов", "процентными пунктами",
    "процентным пунктам", "процентном пункте", "п.п.", "п. п.",
)  # fmt: skip
# Hundredths of a percentage point.
BASIS_POINTS = (
    "basis point", "basis points", "bps", "basispunkt", "basispunkte", "basispunkten", "point de base",
    "points de base", "punto básico", "puntos básicos",
    "базисный пункт", "базисного пункта", "базисных пункта", "базисных пунктов",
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
# Those that a decimal can be: ½ is 0.5.
_DECIMAL_FRACTIONS = {
    sign: _ARITHMETIC.divide(part.numerator, part.denominator)
    for sign in _FRACTIONS
    if (part := Fraction(unicodedata.numeric(sign)).limit_denominator(10)).denominator in (2, 4, 5, 8, 10)
}
# The others have no end: ⅓ is 0.333... None of them is ever taken for a number that the evidence lacks.
_ENDLESS_FRACTIONS = {
    sign: _ARITHMETIC.divide(part.numerator, part.denominator).quantize(Decimal("1e-28"), context=_ARITHMETIC)
    for sign in _FRACTIONS
    if sign not in _DECIMAL_FRACTIONS and (part := Fraction(unicodedata.numeric(sign)).limit_denominator(10))
}
_FRACTION_VALUES = _DECIMAL_FRACTIONS | _ENDLESS_FRACTIONS
RAISED = rf"(?:[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]|\^\{{?[-+−]?\d|[{_FRACTIONS}])"
_NO_GROUPS = str.maketrans("", "", _FIXED_BLANKS + " ")
_DIGITS_ONLY = str.maketrans("", "", _FIXED_BLANKS + " " + _SEPARATORS)


def _any_of(words: Iterable[str]) -> str:
    return "|".join(sorted(words, key=len, reverse=True))


# A number with what may belong to it: sign, exponent, power, and a percent sign or a word that makes it another
# number. All patterns start with the character they look for, so that a long text is skipped through quickly; what
# stands before it, a sign included, is asked for once that character is read. A digit after a letter, after "GPT-"
# or after a point starts no number, but a script without blanks between words may have its letters there.
_LETTER = rf"[^\W\d_{SPACELESS}]"
_GROUPED = rf"(?:[{_FIXED_BLANKS} ]\d{{3}})+(?!\d)(?:[{_SEPARATORS}]\d+)?"
_WORD_START = r"(?<![^\W_])"
_SIGN = rf"(?:(?<![\w)\]{PERCENT_SIGNS}‰])|(?<={_WORD_START}(?:{_JOINED_CODES})))(?P<sign>[{_SIGNS}])"  # "-USD5" is read as "USD-5"
# What a number can stand right behind, although it ends in a letter: "EUR5", "mid-2021".
_YEAR_PREFIXES = tuple(
    "".join(f"[{letter.upper()}{letter}]" for letter in prefix)
    for prefix in ("mi", "mid", "pre", "late", "post", "early")
)
_BEHIND_LETTERS = (
    rf"(?<=[0-9]-to-[0-9])|(?<=illion-to-[0-9])|(?<={_WORD_START}(?:{_JOINED_CODES})\d)|(?<={_WORD_START}(?:{_JOINED_CODES})[{_SIGNS}]\d)"
    rf"|(?:{'|'.join(f'(?<={_WORD_START}{prefix}[-‐‑][0-9])' for prefix in _YEAR_PREFIXES)})"
    r"(?:(?<=1)(?=[89]\d\d(?!\d|[.,]\d))|(?<=2)(?=0\d\d(?!\d|[.,]\d)))"
)
_UNIT = _any_of(map(re.escape, [*PERCENT_WORDS, *_PER_MILLE_WORDS, *POINT_WORDS, *BASIS_POINTS, *SCALE_WORDS]))
OPEN_SCALE = (
    rf"(?:(?i:{_any_of(scale for scale in OPEN_SCALES if scale.isascii())})\b"
    rf"|{_any_of(scale for scale in OPEN_SCALES if not scale.isascii())})"
)
# An exponent with a sign may have a unit right behind it, as in "1.5e-3s". Without one, "5e3a" is a name.
_REST = (
    rf"(?:[eE](?P<exponent>[-+−–]\d{{1,3}}(?!\d)|\d{{1,3}}(?![^\W_])))?(?![eE][-+−–]?\d)"
    rf"(?P<power>[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]{{1,3}}+(?![⁰¹²³⁴⁵⁶⁷⁸⁹])|\^\{{?[-+−]?\d{{1,3}}(?!\d)\}}?|[{_FRACTIONS}])?(?!\^|{_LETTER}+\d)"
    rf"(?P<unit>\s?(?:[{PERCENT_SIGNS}‰]|(?i:{_UNIT})(?!\w)|{OPEN_SCALE})|[-‐‑](?i:{_UNIT})(?!\w))?"  # "$5-million"
)
_BEFORE_UNIT = "-‐‑" + "".join(filter(str.isspace, map(chr, range(0x3001))))
# The digits are taken all or not at all: "120x80" is a name and not the number 12.
_NUMBERS = (
    re.compile(
        rf"(?P<body>\d(?<!\d\d)(?:(?<!{_LETTER}\d)(?<!{_LETTER}[-‐‑]\d)|{_BEHIND_LETTERS})(?<!(?<!\.)\.\d)(?:(?<={_SIGN}\d)|)"
        rf"(?>\d{{0,2}}{_GROUPED}|\d*(?:[{_SEPARATORS}]\d+)*)){_REST}"
    ),
    re.compile(rf"(?P<body>\.(?<![\w.]\.)(?<!{_LETTER}[-‐‑]\.)(?:(?<={_SIGN}\.)|)\d++){_REST}"),
    re.compile(
        rf"(?P<body>[{''.join(_FRACTION_VALUES)}](?<!{_LETTER}[\s\S])(?<!\d[\s\S])(?<!\d[ {_FIXED_BLANKS}][\s\S])"
        rf"(?:(?<={_SIGN}[\s\S])|)){_REST}"
    ),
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
    r"|(?<=#[ \t])\d{1,3}(?:\.\d{1,3})*(?=[ \t]))|\b24/7\b(?!/)"  # "24/7" says "always"
)
# The fields of a row such as "INV,5,120.5,USD" or "[5,120]"; the digits alone would read as 5,120.
_FIELD = re.compile(r",\S")
_ROW = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?(?!\d)")
# What goes on with a list such as "1,2 and 3".
_LIST_GOES_ON = re.compile(rf",?\s(?:and|or|und|oder|et|ou|y|o|и|или|&)\s(\d+)(?!\d|[.,]\d|\s?[{PERCENT_SIGNS}])")
# What stands around a list such as "[12,15]", "(12,15)" or "[12,15 %]", and in front of an interval: "95% CI 12,15".
_INTERVAL = r"\b(?:CI|KI|IC|ДИ)\b\s?[:=]?\s?"
_LIST_OPENS = re.compile(rf"(?P<interval>{_INTERVAL})?(?P<bracket>(?P<letter>[^\W\d_])?[\[({{\]])?\s{{0,2}}\Z")
_LIST_CLOSES = re.compile(rf"\s{{0,2}}(?P<unit>(?:[{PERCENT_SIGNS}‰$€£]|[^\W\d_]{{1,6}})\s?)?(?P<bracket>[\])}}\[])")
# In front of two decimals: "zwischen 1,25 und 30 Euro".
_BETWEEN = re.compile(
    r"\b(?:zwischen|between|entre|между|von|vom|from|de|desde|от|с)\s"
    r"(?:(?:rund|etwa|circa|ca\.|about|around|roughly|some|environ|un[oa]s|около|примерно)\s)?"
    rf"(?:{BEFORE_AMOUNT})?\Z",
    re.IGNORECASE,
)
# Behind the first of two decimals: "KI 1,2–3,4", "KI [1,2; 3,4]".
_SECOND_BOUND = re.compile(rf"\s?(?:[-–—;/]|,\s|(?:to|and|bis|und|à|et|al?|y|до|и)\s)\s?[{_SIGNS}]?\d")
_PERHAPS_LISTS = (
    re.compile(rf"(?P<body>\d(?<!\d\d)\d{{0,3}},\d{{1,4}})(?!\d)(?={_LIST_CLOSES.pattern}|{_LIST_GOES_ON.pattern})"),
    re.compile(rf"{_INTERVAL}[\[({{]?\s?[{_SIGNS}]?(?P<body>\d{{1,4}},\d{{1,4}})(?!\d)"),
)
_WHOLE_FIELDS = re.compile(r"[1-9]\d{0,2}(?:,[1-9]\d{0,2})+")
# Indian numbers group two digits, as "12,50,000" does. That can also be a row of three.
_BY_TWO = re.compile(r"\d{1,2}(?:,\d{2})+,\d{3}(?:\.\d+)?")
_LEADING = re.compile(rf"[\d{_SEPARATORS}{_FIXED_BLANKS} ^{{}}+\-−]*\Z")
_LEADING_TO_UNIT = re.compile(rf"[\d{_SEPARATORS}{_FIXED_BLANKS} ^{{}}+\-−–eE⁻⁺⁰¹²³⁴⁵⁶⁷⁸⁹]*\Z")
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
_SIGN_AND_CODE = re.compile(rf"[{_SIGNS}＋－](?:{_JOINED_CODES})")
_SIGN_AND_CURRENCY = re.compile(rf"\A([{_SIGNS}]){BEFORE_AMOUNT}")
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
_CJK_NUMERALS = "〇零一二三四五六七八九十百千"
_SMALL_WORDS = (
    "eine?|zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn|elf|zwölf|une?|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|onze|douze"
    "|uno?|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce"
    "|один|одна|два|две|три|четыре|пять|шесть|семь|восемь|девять|десять|одиннадцать|двенадцать|полтор[аы]"
)
# Those for 2 to 12 by their number. The Spanish "once" is left out: it mostly is the English one.
_WORDS_BY_NUMBER = {
    2: "two|zwei|deux|dos|два|две|двое", 3: "three|drei|trois|tres|три|трое", 4: "four|vier|quatre|cuatro|четыре",
    5: "five|fünf|cinq|cinco|пять", 6: "six|sechs|seis|шесть", 7: "seven|sieben|(?-i:sept)|siete|семь", 8: "eight|acht|huit|ocho|восемь",
    9: "nine|neun|neuf|nueve|девять", 10: "ten|zehn|dix|diez|десять", 11: "eleven|elf|onze|одиннадцать",
    12: "twelve|zwölf|douze|doce|двенадцать",
}  # fmt: skip
_CJK_DIGITS_TO_TWELVE = ("[二两兩]", "三", "四", "五", "六", "七", "八", "九", "十", "十一", "十二")
_WORDS_FOR = {
    number: re.compile(rf"\b(?:{words})\b|(?<![{_CJK_NUMERALS}]){sign}(?![{_CJK_NUMERALS}])", re.IGNORECASE)
    for (number, words), sign in zip(_WORDS_BY_NUMBER.items(), _CJK_DIGITS_TO_TWELVE, strict=True)
}
_WORDS_TO_TWELVE = re.compile(
    rf"\b(?:{'|'.join(_WORDS_BY_NUMBER.values())})\b|(?<![{_CJK_NUMERALS}])[二两兩三四五六七八九十]十?[一二]?(?=[人件つ名个個年月日倍回次歳岁台本匹枚社国])",
    re.IGNORECASE,
)
# Those that can be a part of a longer word, and those that stand alone.
_TENS_INSIDE = (
    r"zwanzig(?!er)|drei(?:ß|ss)ig(?!er)|(?:vier|fünf|sech|sieb|acht|neun)zig(?!er)|(?:drei|vier|fünf|sech|sieb|acht|neun)zehn|надцат[ьи](?<!одиннадцат[ьи])(?<!двенадцат[ьи])"
)
_TENS_ALONE = (
    r"seize\b(?!\s(?:the|an?|on|upon|it|them|this|any|all|control|power|assets|property|their|his|her)\b)|dix-(?:sept|huit|neuf)\b"
    r"|(?:treize|quatorze|quinze|vingts?|trente|quarante|cinquante|soixante|(?:sept|huit|non)ante)\b"
    r"|(?:trece|catorce|quince|dieci\w+|veint\w+|treinta|(?:cuar|cincu|ses|set|och|nov)enta|cien)\b"
    r"|(?:двадцати|тридцати|сорока|(?:пят|шест|сем|восьм)идесяти|девяноста|ста)(?=лет|дневн|час|минут|метров|процент|тысяч|миллион)"
    r"|(?:двадцат[ьи]|тридцат[ьи]|сорока?|девяност[оа]|ст[оа])\b|(?:пят|шест|сем|восем|восьм)[ьи]десяти?\b"
)
# These three are for a text in small letters, which takes half the time that ignoring the case of its letters does, and what
# starts a word stands behind one \b for the same reason.
_WHOLE_IN_WORDS = re.compile(
    rf"\b(?:(?:{_any_of(_TENS)}){_APART}(?:{_any_of(_UNITS)})\b|(?:{_NUMBER_WORD}|several){_APART}{_LARGE}\b"
    rf"|{_NUMBER_WORD}{_APART}and{_APART}(?:a|one|three){_APART}(?:half|quarters?){_APART}{_LARGE}\b"
    r"|(?:medi[oa]|cuarto\sde)\s(?:millón|millar)|(?:demi-|quart\sde\s)(?:million|milliard)|(?:пол|четверть\s)(?:миллиона|миллиарда|тысячи)\b"
    rf"|{_LARGE}{_APART}(?:and{_APART})?{_NUMBER_WORD}\b|(?:an?|half(?:{_APART}an?)?){_APART}{_LARGE}\b"
    rf"|(?:{_SMALL_WORDS}|eine[mnrs])\s+(?:{_SCALE_WORD}|mil)\b|{_TENS_ALONE}|dutzend|douzaines?|docenas?|дюжин"
    r"|(?:deux|trois|quatre|cinq|sept|huit|neuf)\s+cents?\b"
    r"|cent\b(?<!\d[\s-]cent)(?<!\bpour\scent)(?<!\bper[\s-]cent)(?<!\b(?:one|red)\scent)(?<!\ba\scent)(?<!\b(?:each|last)\scent)(?<!\bevery\scent)"
    r"|mille\b(?<!\d\smille)(?<!\bpour\smille)(?<!\bper\smille)|quinient[oa]s\b|\w{2,6}cient[oa]s\b|ciento\b(?<!\bpor\sciento)"
    r"|mil\s(?<!\bpor\smil\s)(?<!\d\smil\s)(?=\w{3,}s\b)|двести|двухсот|двумстам|триста|тр[её]хсот|четыреста|четыр[её]хсот|(?:пят|шест|сем|восем|восьм|девят)[ьи]сот|тысяч(?!елет)(?<!\d\sтысяч))"
    rf"|{_TENS_INSIDE}|(?:viertel|halbe[nr]?|dreiviertel)\s?(?:million|milliarde)|hundert(?<!jahrhundert)(?<!\d\shundert)|tausend(?<!jahrtausend)(?<!\d\stausend)|\d\smil\s\d"
    r"|(?<![\d月〇零一二三四五六七八九十百千])(?![一二][〇零一二三四五六七八九]{3}年)"
    r"(?:[一二三四五六七八九十百千][〇零一二两兩三四五六七八九十百千]+(?![月〇零一二两兩三四五六七八九十百千])|[两兩][百千]|[一二两兩三四五六七八九十百千][万萬亿億])",
)
# The same for percentages and decimals. Left out are "the first half of 2023", "a third trial", "double-blind", "twice
# daily", "Halbjahr", "cuarto trimestre", "上半年" and the like.
_NAMED_PARTS = "third|quarter|fourth|fifth|sixth|eighth|tenth"
_NO_PERIOD = r"(?!\s(?:of\s)?(?:growth|the\s(?:year|month|century)|[12]\d{3}))"
_PART_IN_WORDS = re.compile(
    rf"\b(?:(?:{_NUMBER_WORD}|{_SMALL_WORDS}|{_TENS_ALONE})[\s-]{{1,3}}(?:{_any_of(PERCENT_WORDS)})\b"
    rf"|half\s(?<!\bfirst\shalf\s)(?<!\bsecond\shalf\s)(?<!\blatter\shalf\s)(?<!\blast\shalf\s)(?:of|the|all|an?|its|their)\b{_NO_PERIOD}"
    r"|(?:about|around|nearly|almost|roughly|over|than|under|in|by|one|and\sa)[\s-]half\b(?!-)|halve[sd]\b"
    rf"|one[\s-](?:{_NAMED_PARTS})\b|(?:two|three|four|five|seven|nine)[\s-](?:{_NAMED_PARTS})s\b"
    rf"|an?\s(?:{_NAMED_PARTS})\b(?=\s(?:of|the|to|or|and|were|was|are|is|had|have|has|said|say|did|do|more|less|fewer|higher|lower)\b|\s?[.,;:)]|$){_NO_PERIOD}"
    r"|twice\s(?:as|the|its|their|that)\b|(?:doubl|tripl)(?:ed|ing)\b|double\s(?:the|that|its|their)\b"
    r"|halb(?:e[rsnm]?|iert\w*)?\b(?!\sjahr)|drittel|(?:drei)?viertel\b|doppelt"
    r"|moitié(?<!\bpremière\smoitié)(?<!\bseconde\smoitié)(?<!\bdeuxième\smoitié)|et\sdemie?\b|(?:un|deux)\stiers\b|(?:un|trois)\squarts?\b|un\s(?:cinqu|six|hui?t|dix|cent|mill)ième\b|(?:doubl|tripl)é"
    r"|mitad\b(?<!\bprimera\smitad)(?<!\bsegunda\smitad)(?!\sdel?\s(?:año|[12]\d{3}))|y\smedi[oa]\b|tercios?\b|tres\scuart[oa]s\b|(?:tercera|cuarta|quinta|sexta|octava|décima|centésima)\sparte\b"
    r"|duplic|triplic|(?:половин(?<!\bперв\w\w\sполовин)(?<!\bвтор\w\w\sполовин)|четверт[ьи]\b(?<!\bперв\w\w\sчетверт\w)(?<!\bвтор\w\w\sчетверт\w))|трет[ьи]\b|вдвое|втрое|удво|полтор)"
    rf"|(?:{_TENS_INSIDE})[\s-]{{1,3}}(?:{_any_of(PERCENT_WORDS)})\b"
    r"|hälfte(?<!\bersten\shälfte)(?<!\bzweiten\shälfte)|einhalb|(?:fünf|sechs|sieb|acht|neun|zehn|hunders|tausends)tel\b|prozentig(?<=[^\W\d_]prozentig)|verdoppel|dreifach"
    r"|翻了?(?:一番|倍)|翻番|倍増|一倍|[减減]半|半減|半分|半数|一半|[过過]半|分[之の][一二三四五六七八九十]|[二三四五六七八九十]分之",
)
# Amounts in a text in small letters that are no one number: "thousands", "tens of", "threefold", "Hunderte". The Spanish
# "miles" is the English one without "de" behind it.
_AMOUNTS_IN_WORDS = re.compile(
    r"\b(?:hundreds|thousands|millions|billions|trillions|dozens|tens\sof)\b|\bquadrupl(?:ed?|ing)\b"
    rf"|\b(?:{_any_of((*_UNITS[1:], 'ten', 'twenty', 'hundred', 'thousand'))})[\s-]?fold\b"
    r"|\b(?:hunderte|tausende|dutzende|millionen|milliarden)\b|\b(?:zwei|vier|fünf|sechs|sieben|acht|neun|zehn|hundert|tausend)fach"
    r"|\b(?:dizaines?|vingtaines?|trentaines?|cinquantaines?|soixantaines?|centaines?|milliers?|milliards?)\b"
    r"|\b(?:cientos|centenares|miles\sde|millares|millones|decenas)\b|\bcuadruplic"
    r"|\b(?:десятк(?:и|ов|ами|ах)|сот(?:ни|ен|нями|нях)|миллион(?:ы|ов|ами|ах)|миллиард(?:ы|ов|ами|ах))\b"
    r"|[数數何几幾上][十百千万萬亿億]|成千上万"
)
# And for times: "noon", "half past eight", "acht Uhr", "las ocho y media".
_TIME_IN_WORDS = re.compile(
    rf"\b(?:noon|midday|midnight|half\spast|quarter\s(?:past|to)|at\s{_NUMBER_WORD}\b"
    rf"|{_NUMBER_WORD}\s(?:o['’]clock\b|[ap]\.?\s?m\b|in\sthe\s|at\snight)"
    rf"|(?:{_SMALL_WORDS}|{_TENS_ALONE}|{_TENS_INSIDE})\s(?:uhr|heures?|час(?:а|ов)?|утра|вечера|ночи|дня|horas?|de\sla\s(?:tarde|mañana|noche|madrugada))\b"
    r"|halb\s(?:eins|zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn|elf|zwölf)\b|viertel\s(?:vor|nach)\b|mittags?\b"
    r"|midi\b|minuit\b|et\s(?:demie|quart)\b|medianoche|medio\s?d[ií]a|y\s(?:media|cuarto)\b"
    rf"|las?\s(?:{_SMALL_WORDS})\b|(?:um|gegen|ab)\s(?:{_SMALL_WORDS})\b"
    rf"|(?:from|until|till|by|before|after|around|about)\s{_NUMBER_WORD}\b(?!\s\w+s\b)"
    rf"|[вк]\s(?:{_SMALL_WORDS}|восьми|семи|шести|пяти|девяти|десяти)\b(?!\sраз)"
    r"|(?:в\sполовине|половина|без\s(?:четверти|пяти|десяти|двадцати))\s\w+|полдень|полудн|полноч)"
    r"|mitternacht|正午|零時|零点|[一二三四五六七八九十][時时点點]",
)


@dataclass(frozen=True)
class NotRead:
    """What a text may say without a number that is read: whole numbers, parts and times in words, such as "two
    hundred", "zwei Drittel" and "noon", and years such as 2021 in "2020/21", with the one in front of them, and
    "二〇二〇年", with none."""

    whole: bool
    part: bool
    time: bool
    text: str
    years: frozenset[tuple[int | None, int]]

    @functools.cached_property
    def _times(self) -> _Times:
        return _times_in(self.text)

    @functools.cached_property
    def _apart(self) -> list[Decimal]:
        """How many seconds lie between times of the text, in order. Each number asks for a few of them."""
        return sorted(_times_apart(self._times))

    def has_times_apart(self, number: Number, text: str, apart: Callable[[], list[Decimal]] | None = None) -> bool:
        """Whether a number of ``text`` is how far two times or lengths of time are apart: 14 hours for "8:00 to 22:00".

        It needs a unit of time, or a word such as "faster", behind it. ``apart`` gives the seconds between the times of more
        texts, as ``times_apart`` does.
        """
        if number.kind not in ("number", "time"):
            return False
        measured = [measure for measure in _measures(number) if measure[0] == "time"]
        if number.kind == "time" or not measured:
            if _FASTER.match(text, number.end) is None:
                return False
            if number.kind == "number":
                measured = [("time", Decimal(size), number.value.copy_abs(), number.places) for size in (1, 60, 3600)]
        between = self._apart if apart is None else apart()  # only here: working it out reads the text again
        for _, size, value, places in measured:
            half = Decimal((0, (5,), -(places or 0) - 1))
            low, high = (
                _amount(size, end) for end in (_ARITHMETIC.subtract(value, half), _ARITHMETIC.add(value, half))
            )
            first = bisect.bisect_left(between, low)
            for seconds in itertools.takewhile(
                lambda one, most=high: one <= most, itertools.islice(between, first, None)
            ):
                measure = _ARITHMETIC.divide(seconds, size or Decimal(1))
                if measure == value or rounds_to(measure, value, places or 0, whole_zeros=False):
                    return True
        return False

    @functools.cached_property
    def _small_words(self) -> frozenset[int]:
        """Which numbers from 2 to 12 the text has as a word."""
        return frozenset(value for value, words in _WORDS_FOR.items() if words.search(self.text))

    def has_count_in_words(self, count: Number) -> bool:
        """Whether the text has a count as a word: just that one up to 12, and any words for a whole number above."""
        return count.value in self._small_words if count.value <= 12 else self.has_words_for(count)

    def has_year(self, number: Number) -> bool:
        return _A_YEAR.fullmatch(number.text) is not None and any(number.value == year for _, year in self.years)

    def has_words_for(self, number: Number) -> bool:
        """Whether some of the words could stand for a number."""
        if number.kind in ("date", "time"):
            return number.kind == "time" and self.time
        return self.whole if number.kind == "number" and number.value == number.value.to_integral_value() else self.part


# What a number in words needs, by its size, in a text in small letters.
_SAYS_TENS = re.compile(rf"{_any_of(_TENS)}|\b(?:{_TENS_ALONE})|{_TENS_INSIDE}|dozen|dutzend|douzaine|docena|дюжин|\bscore\b|десят|十")
_SAYS_HUNDREDS = re.compile(
    r"hundred|hundert|\bcents?\b|\bcien(?:to)?\b|cient[oa]s|quinient|\bст[оа]\b|двести|двухсот|двумстам|триста|четыреста|сот|dozen|dutzend|douzaine|docena|дюжин|百"
)
_SAYS_THOUSANDS = re.compile(r"thousand|tausend|\bmille\b|\bmil\b|millier|millar|тысяч|[千万萬]")
_SAYS_FIFTEEN_HUNDRED = re.compile(
    r"(?:\bten|eleven|twelve|teen|ty(?:[\s-](?:one|two|three|four|five|six|seven|eight|nine))?|zehn|\belf|zwölf|onze|douze|treize|quatorze|quinze|seize|dix-sept|dix-huit|dix-neuf|vingt)[\s-]?(?:hundred|hundert|cents?\b)"
)
_SAYS_MILLIONS = re.compile(r"mill?i(?:on|ard)|billion|trillion|mill[oó]n|миллион|миллиард|триллион|[万萬亿億兆]")
# "Nineteen fifty-four", "twenty twenty" and "nineteen oh five".
_SAYS_A_YEAR = re.compile(
    r"\b(?:ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen|twenty)[\s-]{1,2}"
    r"(?:hundred|oh|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen|(?:twen|thir|for|fif|six|seven|eigh|nine)ty)\b"
)


def _may_say(said: NotRead, number: Number) -> bool:
    """Whether some of the words of a text could stand for a number of this size: "sixteen guests" do not for 1954. For a
    century or decade they have to be able to stand for a year in it: "nineteen fifty-four" for the 1950s."""
    if number.kind != "number":
        return said.has_words_for(number)
    small = said.text.lower()
    if isinstance(number, _NumberOfYears):
        return any(way.search(small) is not None for way in (_SAYS_A_YEAR, _SAYS_THOUSANDS, _SAYS_FIFTEEN_HUNDRED))
    if _A_YEAR.fullmatch(number.text) and _SAYS_A_YEAR.search(small) is not None:
        return True
    readings = [value.copy_abs() for value in (number.value, *(number.swapped or ())[:1])]  # "250.000" can be 250,000
    if said.whole and any(value > 12 and value == value.to_integral_value() and _says_one_of_size(small, value) for value in readings):
        return True
    return said.part and number.value != number.value.to_integral_value()


def _says_one_of_size(small: str, value: Decimal) -> bool:
    if value < 100:
        return _SAYS_TENS.search(small) is not None
    ways = (
        (_SAYS_HUNDREDS, _SAYS_THOUSANDS) if value < 1000
        else (_SAYS_THOUSANDS, _SAYS_FIFTEEN_HUNDRED) if value < 10_000
        else (_SAYS_THOUSANDS,) if value < 100_000
        else (_SAYS_THOUSANDS, _SAYS_MILLIONS) if value < 1_000_000  # also "half a million"
        else (_SAYS_MILLIONS,)
    )  # fmt: skip
    return any(way.search(small) is not None for way in ways)


def not_read(text: str) -> NotRead:
    years: set[tuple[int | None, int]] = {(None, int(year.translate(_CJK_DIGITS))) for year in _CJK_YEAR.findall(text)}
    for first, last in _TWO_YEARS.findall(text):
        if (year := _second_year(int(first), last)) is not None:
            years.add((int(first), year))
    small = text.lower()
    return NotRead(
        whole=_WHOLE_IN_WORDS.search(small) is not None,
        part=_PART_IN_WORDS.search(small) is not None,
        time=_TIME_IN_WORDS.search(small) is not None,
        years=frozenset(years),
        text=text,
    )


# The first times of day, lengths of time and pairs of hours such as "20 h à 9 h" of a text, each time in its readings.
_Times = tuple[list[frozenset[Decimal]], list[frozenset[Decimal]], list[tuple[frozenset[Decimal], frozenset[Decimal]]]]


def _times_in(text: str) -> _Times:
    clocks: dict[frozenset[Decimal], None] = {}
    lengths: dict[frozenset[Decimal], None] = {}
    pairs: list[tuple[frozenset[Decimal], frozenset[Decimal]]] = []
    last: tuple[int, frozenset[Decimal]] | None = None
    for number in read_numbers(text):
        measured = frozenset(_amount(size, value) for kind, size, value, _ in _measures(number) if kind == "time")
        if measured:
            lengths.setdefault(measured)
        times = frozenset(
            Decimal(_in_seconds(*time)) for time in (_times_of(number) if number.kind != "date" else ())
        )
        if not times:
            last = None
        elif number.kind == "time" or not measured:
            clocks.setdefault(times)
        elif last is not None and _HOURS_TO_HOURS.fullmatch(text, last[0], number.start) and len(pairs) < _MOST_TIMES:
            pairs.append((last[1], times))
        last = (number.end, times) if times else None
    return list(clocks)[:_MOST_TIMES], list(lengths)[:_MOST_TIMES], pairs


def _times_apart(times: _Times) -> set[Decimal]:
    """How many seconds lie between two of some times of the day, over midnight too, or between two lengths of time."""
    clocks, lengths, pairs = times
    found = set()
    for one, other in [*itertools.combinations(clocks, 2), *pairs]:
        apart = _all_apart(one, other)
        found |= apart | {_ARITHMETIC.subtract(Decimal(86_400), seconds) for seconds in apart}
    return found.union(*itertools.starmap(_all_apart, itertools.combinations(lengths, 2)))


def times_apart(texts: Iterable[NotRead]) -> list[Decimal]:
    """How many seconds lie between the first times of some texts, also between those of two of them, in order."""
    same = zip(((), (), ()), *(text._times for text in texts), strict=True)
    clocks, lengths, pairs = (list(dict.fromkeys(itertools.chain(*of)))[:_MOST_TIMES] for of in same)
    return sorted(_times_apart((clocks, lengths, pairs)))


def _all_apart(one: frozenset[Decimal], other: frozenset[Decimal]) -> set[Decimal]:
    return {_ARITHMETIC.subtract(first, second).copy_abs() for first in one for second in other} - {Decimal(0)}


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
    r"(\d{1,4})(?:([-/.])(\d{1,2})\2(\d{1,4})(?!\d)"
    r"|:(\d{2})(?::(\d{2})(?:\.\d+)?|(?:\.|,(?=\d{1,2}\s?(?:min|s|h|мин|с)\b))(\d{1,2})(?!\d|[.,]\d))?(?![\d:])"
    r"(?:\s?([ap])(?:\.\s?)?m\b\.?)?)",
    re.IGNORECASE,
)
# What stands between two numbers that share the word behind the second one: "8 bis 18 Uhr", "90–120 minutes".
_BY = r"(?:\s?[×xX]\s?|\s(?:by|mal|sur|par|por|на)\s)"  # "24 by 36 inches"
_RANGE = r"(?:\s?[-–—~～〜至到]\s?|から|\s(?:to|and|or|until|till|bis|und|oder|à|et|ou|al?|y|o|до|и|или)\s(?:las?\s)?)"
# Words for the half of the day behind a time, and in front of one in Chinese and Japanese.
_PERIODS = {
    "morning": r"in\sthe\smorning|morgens|vormittags|früh|am\s(?:Morgen|Vormittag)|du\smatin"
    r"|de\sla\s(?:mañana|madrugada)|утра",
    "noon": r"mittags|am\sMittag|del\smediod[ií]a|дня",  # "11 часов дня" is 11:00
    "afternoon": r"in\sthe\safternoon|nachmittags|am\sNachmittag|de\sl['’]après-midi|de\sla\starde",
    "evening": r"in\sthe\sevening|abends|am\sAbend|du\ssoir|вечера",
    "night": r"at\snight|nachts|in\sder\sNacht|de\sla\s(?:noche|nuit)|ночи",
}
_PERIOD_BEHIND = re.compile(  # also "8:15 Uhr abends"
    r"(?:\s?(?:[Uu]hr|h|heures?|horas?))?\s"
    rf"(?:{'|'.join(f'(?P<{period}>{words})' for period, words in _PERIODS.items())})\b"
)
_PERIOD_BEFORE = re.compile(
    r"(?:(?P<a>凌晨)|(?P<morning>午前|上午|早上|清晨|朝)|(?P<noon>中午|昼)|(?P<afternoon>午後|下午)|(?P<evening>夕方|傍晚)"
    r"|(?P<night>晚上|深夜|夜中|夜|晚))の?\s?\Z"
)
_A_PERIOD = rf"(?=\s(?:{'|'.join(_PERIODS.values())})\b)"
# Times that a word or letter behind the hour or the minutes shows: "8.30 Uhr", "8 Uhr 30", "14h05", "7 p.m.", "0915
# hours", "14時30分", "2点半". The sentence or a part of it ends behind "8 Uhr 30", for in "um 8 Uhr 30 Gäste" the 30 is
# a count.
_WORDED_CLOCK = re.compile(
    rf"\d(?<![^\W{SPACELESS}]\d)(?<!\d[.,:/]\d)(?<!\.\d)(?:(?P<hundreds>\d{{3}})\s?(?:hours|hrs|h|[Uu]hr)\b"
    r"|\d?(?:\.(?P<minute>\d\d))?(?:[hH](?P<joined>\d\d)(?:\s?m(?:in|n)?\b|m(?=\d\ds))?(?:(?P<second>\d\d)s)?(?!\w)"
    r"|\s?(?:(?P<half>[aApP])(?:\.\s?[mM]\b\.?|[mM]\b)|o['’]clock\b|(?<=\.\d\d\s)(?P<of_las>h|hrs?|horas?)\b"
    rf"|(?:(?:h|hours?|heures?|horas?|час(?:а|ов)?)\b(?:\s(?P<minutes>\d\d)\b)?)?{_A_PERIOD}"
    r"|[Uu]hr\b(?:\s(?P<behind>\d\d?)(?=[ \t]*(?:\Z|[\n;!?)–-]|[.,:](?!\d)))|(?!\s\d\d?(?![\d.,:])))"
    r"|(?P<sign>[時时点點])(?![間间])(?:(?P<signed>\d{1,2})分(?!間)|(?P<and_half>半)|(?P<even>[钟鐘整]))?)))"
)
_LAS = re.compile(r"\b[Ll]as?\s\Z")  # "19.30 horas" alone can be a length of time
_FIRST_HOUR = re.compile(rf"(?<![^\W{SPACELESS}])(?<!\d[.,:/])(\d{{1,2}})(?:\.(\d\d))?{_RANGE}\Z")
# "7 in the evening" is a time behind one of these, and else perhaps a count.
_BEFORE_HOUR = re.compile(
    r"\b(?:at|from|until|till|by|before|after|around|about|since"
    r"|um|gegen|ab|bis|las?|à|vers|dès|в|к|до|около|после)\s\Z",
    re.IGNORECASE,
)
_DAYS_OR_NIGHTS = re.compile(r"\s(?:дня|ночи)\b")
# In "7 am" the "am" can be the German word ("waren 7 am Ende"), unless one of these stands beside it.
_ENGLISH_BEFORE = re.compile(
    r"\b(?:at|from|until|till|by|before|after|around|about|since|between|to|past)\s\Z", re.IGNORECASE
)
_ENGLISH_BEHIND = re.compile(
    r"\s*(?:\Z|[.,;:!?)\]–-])|\s(?:and|to|on|until|till|the|every|each|local|sharp|or|for|but|when|with|by"
    r"|today|daily|yesterday|tomorrow|GMT|UTC|[ECPB][SED]?T|CES?T)\b"
)
_ENDS = rf"(?![^\W{SPACELESS}])"
_HOURS = (
    rf"(?:(?:h|hrs?|hours?|[Uu]hr|Std|Stunden?|heures?|horas?|час(?:а|ов|ам|ами|ах|у)?|ч)\b\.?{_ENDS}|小时|小時|時間)"
)
_MINUTES = rf"(?:(?:m|mins?|Min|mn|minutes?|Minuten?|minutos?|минут\w?|мин)\b\.?{_ENDS}|分[钟鐘間]?)"
_SECONDS = rf"(?:(?:s|secs?|seconds?|Sekunden?|Sek|secondes?|segundos?|секунд\w?|сек|с)\b\.?{_ENDS}|秒)"
# Behind a comma or an "and" a unit has to follow: "2 h, 3 h and 4 h" are three.
_AND = (
    rf"\s?(?:(?:,\s?(?:(?:and|und|et|y|и)\s)?|(?:and|und|et|y|и)\s)"
    rf"(?=\d{{1,2}}(?:[.,]\d{{1,2}})?[\s-]?(?:{_MINUTES}|{_SECONDS})))?"
)
_START = rf"\d(?<![^\W{SPACELESS}]\d)(?<!\d[.,:/]\d)(?<!\.\d)"
# A length of time, or a time: "2h 03m 23s", "14 h 05", "19 часов 30 минут", "9 min 58.3 s", "14 h".
_LENGTH_OF_TIME = re.compile(
    rf"(?P<first>{_START}\d{{0,2}})[\s-]?(?:(?P<hours>{_HOURS})(?:{_AND}(?P<minute>\d{{1,2}})(?!\d|[.,:]\d|[\s-]?{_HOURS})"
    rf"(?P<minutes>[\s-]?{_MINUTES}(?:{_AND}(?P<second>\d{{1,2}}(?:[.,]\d{{1,2}})?)(?!\d|[.,:]\d)[\s-]?{_SECONDS})?)?)?"
    rf"|{_MINUTES}{_AND}(?P<only_second>\d{{1,2}}(?:[.,]\d{{1,2}})?)(?!\d|[.,:]\d)\s?{_SECONDS})"
)
# A result or a ratio, which is written with a colon too: "24-22", "1 to 20".
_TWO_NUMBERS = re.compile(
    rf"(?P<first>{_START}\d?)(?:\s?[-–—]\s?|\s(?:to|zu|à|a|к)\s)"
    rf"(?P<only_second>\d\d)(?!\w|[.,:]\d|\s?[{PERCENT_SIGNS}‰])"
)
# So many times of a text are compared with each other.
_MOST_TIMES = 16
_AFTER_CURRENCY = re.compile(rf"(?:[{CURRENCIES}]|\b(?:{CURRENCY_CODES}))[-−–]?\s?[-−–]?\Z")
# What stands behind the time that one is ahead of another.
_FASTER = re.compile(
    r"\s(?:faster|slower|quicker|earlier|later|longer|shorter|sooner|ahead|behind|schneller|langsamer|früher|später|länger|kürzer"
    r"|(?:de\s)?(?:plus|moins)\s(?:vite|rapide|tôt|tard|long|court|lent)|más\s(?:rápid|tempran|tarde|larg|cort|lent)|antes|después"
    r"|быстрее|медленнее|раньше|позже|дольше|короче)"
)
# "4h21", which is also how long something takes.
_JOINED_TIME = re.compile(r"\d{1,2}[hH]\d\d")
_CLOCK_DIGITS = re.compile(r"\d+")
_GERMAN_BEHIND = re.compile(r"\s(?:[A-ZÄÖÜ]\w|\d)")
_SIGN_BEFORE = re.compile(rf"(?<![\w)\]{PERCENT_SIGNS}‰])[{_SIGNS}]\Z")

# Units by what they measure, each with its size, its signs and its names in the languages above, Chinese and Japanese.
# A unit of data also has the size that counts by 1024. Of two names that start alike the longer one comes first.
_UNIT_TABLE = (
    ("speed", "1000", "km/h kph км/ч 公里/小时",
     r"kilomet(?:er|re)s? (?:per|an) hour|kilometern? pro stunde|stundenkilometern?|kilomètres? (?:par |à l['’])heure|kilómetros? por hora"
     r"|километр\w{0,3} в час"),
    ("speed", "3600", "m/s м/с 米/秒",
     r"met(?:er|re)s? per second|metern? pro sekunde|mètres? par seconde|metros? por segundo|метр\w{0,3} в секунду"),
    ("speed", "1609.344", "mph", r"miles? (?:per|an) hour|meilen pro stunde|miles? par heure|millas? por hora|мил\w{1,2} в час"),
    ("speed", "1852", "kn", r"knots?|knoten|nœuds?|nudos?|узл\w{1,3}"),
    ("volume", "0.001", "ml mL мл 毫升 ミリリットル", r"millilit(?:er|re)s?|millilitern?|mililitros?|миллилитр\w{0,3}"),
    ("volume", "0.01", "cl", "centilit(?:er|re)s?"),
    ("volume", "1", "l L л 升 リットル", r"lit(?:er|re)s?|litern|litros?|литр\w{0,3}"),
    ("volume", "1000", "m³ m3 м³ м3 立方米",
     r"cubic met(?:er|re)s?|kubikmetern?|mètres? cubes?|metros? cúbicos?|кубическ\w{2,3} метр\w{0,3}"),
    ("volume", "0.1", "dl dL дл", r"decilit(?:er|re)s?|dezilitern?|décilitres?|decilitros?|децилитр\w{0,3}"),
    ("volume", "100", "hl hL гл", r"hectolit(?:er|re)s?|hektolitern?|hectolitros?|гектолитр\w{0,3}"),
    ("volume", "158.987294928", "bbl 桶 バレル", r"barrels?|barils?|barriles?|баррел\w{1,3}"),
    ("volume", "3.785411784", "gal ガロン 加仑", r"gallons?|gallonen|galon(?:es)?|галлон\w{0,3}"),
    ("area", "1", "m² m2 qm м² м2 平方米 平方メートル",
     r"square met(?:er|re)s?|quadratmetern?|mètres? carrés?|metros? cuadrados?|квадратн\w{2,3} метр\w{0,3}|кв\.? м"),
    ("area", "100", "", r"сот(?:ок|ки|ка|ках)"),
    ("area", "666.6666666666666666666666667", "亩 畝", ""),
    ("area", "3.305785123966942148760330579", "坪", ""),
    ("area", "10000", "ha га 公顷 ヘクタール", r"hectares?|hektar|hectáreas?|гектар\w{0,3}"),
    ("area", "1000000", "km² km2 км² км2 平方公里 平方キロメートル",
     r"square kilomet(?:er|re)s?|quadratkilometern?|kilomètres? carrés?|kilómetros? cuadrados?|квадратн\w{2,3} километр\w{0,3}|кв\.? км"),
    ("area", "0.09290304", "ft² ft2 sqft 平方英尺", r"square f(?:oo|ee)t|sq\.? ?ft|quadratfuß|pieds? carrés?|pies? cuadrados?|квадратн\w{2,3} фут\w{0,3}"),
    ("area", "4046.8564224", "エーカー 英亩", r"acres?|акр\w{0,3}"),
    ("area", "2589988.110336", "mi² mi2 平方英里", r"square miles?|sq\.? ?mi|quadratmeilen?|milles? carrés?|millas? cuadradas?|квадратн\w{2,3} мил\w{1,3}"),
    ("length", "1e-9", "nm нм", "nanomet(?:er|re)s?"),
    ("length", "1e-6", "µm μm мкм", "micromet(?:er|re)s?|mikrometern?"),
    ("length", "0.001", "mm мм 毫米 ミリメートル",
     r"millimet(?:er|re)s?|millimetern?|millimètres?|milímetros?|миллиметр\w{0,3}"),
    ("length", "0.01", "cm см 厘米 センチメートル センチ",
     r"centimet(?:er|re)s?|zentimetern?|centimètres?|centímetros?|сантиметр\w{0,3}"),
    ("length", "1", "m м 米 メートル", r"met(?:er|re)s?|metern|mètres?|metros?|метр\w{0,3}"),
    ("length", "1000", "km Km км 公里 千米 キロメートル",
     r"kilomet(?:er|re)s?|kilometern|kilomètres?|kilómetros?|километр\w{0,3}"),
    ("length", "0.0254", "インチ 英寸", r"inch(?:es)?|zoll|pouces?|pulgadas?|дюйм\w{0,3}"),
    ("length", "0.3048", "ft フィート 英尺", r"f(?:oo|ee)t|fuß|pieds?|pies?|фут\w{0,3}"),
    ("length", "1.8288", "", r"fathoms?"),
    ("length", "1066.8", "", r"верст(?:а|ы|у)?|вёрст(?:ы|ам|ах)?"),
    ("length", "0.9144", "yd yds ヤード", r"yards?|yardas?|ярд\w{0,3}"),
    ("length", "1852", "海里", r"nautical miles?|seemeilen?|milles? (?:marin|nautique)s?|millas? náuticas?|морск\w{2,3} мил\w{1,3}"),
    ("length", "1609.344", "mi マイル 英里", r"miles?|meilen?|millas?|мил(?:я|и|ь|ю|ям|ями|ях|ей|е)"),
    ("mass", "1e-6", "µg μg mcg мкг 微克", r"micrograms?|mikrogramm|microgrammes?|microgramos?|микрограмм\w{0,3}"),
    ("mass", "0.001", "mg мг 毫克 ミリグラム", r"milligrams?|milligramm|milligrammes?|miligramos?|миллиграмм\w{0,3}"),
    ("mass", "1", "g г 克 グラム", r"grams?|gramm|grammes?|gramos?|грамм\w{0,3}"),
    ("mass", "1000", "kg Kg кг 公斤 千克 キログラム", r"kilograms?|kilos?|kilogramm|kilogrammes?|kilogramos?|килограмм\w{0,3}"),
    ("mass", "500", "斤", r"pfund|livres?"),
    ("mass", "50000", "", r"zentnern?"),
    ("mass", "100000", "ц 公担", r"quintaux|quintal(?:es)?|doppelzentnern?|центнер\w{0,3}"),
    ("mass", "16380.4964", "", r"пуд\w{0,3}"),
    ("mass", "1000000", "t т 吨 噸 トン", r"tonnes?|tonnen?|toneladas?|тонн\w{0,3}"),
    ("mass", "907184.74", "", "tons?"),
    ("mass", "28.349523125", "oz オンス 盎司", r"ounces?|unzen?|onces?|onzas?|унци\w{1,2}"),
    ("mass", "453.59237", "lb lbs ポンド 磅", r"pounds?|libras?|фунт\w{0,3}"),
    ("mass", "6350.29318", "", "stone"),
    ("time", "0.001", "ms мс 毫秒 ミリ秒", r"milliseconds?|millisekunden?|millisecondes?|milisegundos?|миллисекунд\w{0,3}"),
    ("time", "1", "s sec secs с сек 秒 秒間", r"seconds?|sekunden?|secondes?|segundos?|секунд\w{0,3}"),
    ("time", "60", "min mins mn мин 分 分钟 分鐘 分間", r"minutes?|minuten?|minütig\w{0,2}|minutos?|минут\w{0,3}"),
    ("time", "3600", "h hr hrs Std ч 小时 小時 時間",
     r"hours?|stunden?|stündig\w{0,2}|heures?|horas?|час(?:а|ов|ам|ами|ах|у)?|часов\w{2,3}"),
    ("time", "86400", "天 日間", r"days?|tage?n?|tägig\w{0,2}|jours?|journées?|días?|день|дня|дней|дням|днями|дневн\w{2,3}|сут\w{2,3}"),
    ("time", "604800", "周 週間", r"weeks?|wochen?|wöchig\w{0,2}|semaines?|semanas?|недел\w{1,3}|недельн\w{2,3}"),
    ("months", "1", "个月 個月 か月 ヶ月 カ月", r"months?|monate?n?|monatig\w{0,2}|mois|mes(?:es)?|месяц\w{0,3}|месячн\w{2,3}"),
    ("months", "12", "年間 yr yrs", r"years?|jahre?n?|jährig\w{0,2}|ans|années?|años?|год\w{0,2}|лет|летн\w{2,3}"),
    ("months", "120", "", r"decades?|jahrzehnte?n?|décennies?|décadas?|десятилети\w{1,2}"),
    ("months", "1200", "", r"centur(?:y|ies)|jahrhunderte?n?|siècles?|siglos?|столети\w{1,2}|век(?:ов|а|ами|ах)?"),
    ("months", "12000", "", r"millenni(?:um|a|ums)|jahrtausende?n?|millénaires?|milenios?|тысячелети\w{1,2}"),
    ("data", "1000", "kB KB КБ", "kilobytes?"),
    ("data", "1e6", "MB МБ", "megabytes?"),
    ("data", "1e9", "GB ГБ", "gigabytes?"),
    ("data", "1e12", "TB ТБ", "terabytes?"),
    ("data", "1e15", "PB ПБ", "petabytes?"),
    ("power", "1000", "kW кВт", "kilowatts?"),
    ("power", "1e6", "MW МВт", "megawatts?"),
    ("power", "1e9", "GW ГВт", "gigawatts?"),
    ("power", "1e12", "TW ТВт", "terawatts?"),
    ("power", "745.69987", "hp bhp", "horsepower"),
    ("power", "735.49875", "PS л.с 马力 馬力", r"pferdestärken?|лошадин\w{2,3} сил\w{0,2}|л\. с\."),
    ("energy", "1000", "kWh кВт·ч", "kilowatt[ -]?(?:hours?|stunden?)"),
    ("energy", "1e6", "MWh", "megawatt[ -]?(?:hours?|stunden?)"),
    ("energy", "1e9", "GWh", "gigawatt[ -]?(?:hours?|stunden?)"),
    ("energy", "1e12", "TWh", "terawatt[ -]?(?:hours?|stunden?)"),
    ("energy", "0.2777777777777777777777777778", "kJ кДж", r"kilojoules?|килоджоул\w{1,3}"),
    ("energy", "277.7777777777777777777777778", "MJ МДж", r"megajoules?|мегаджоул\w{1,3}"),
    ("energy", "1.162222222222222222222222222", "kcal ккал", r"kilocalories?|kilokalorien?|calories?|kalorien?|calorías?|(?:кило)?калори\w{1,2}"),
    ("pressure", "1000", "kPa кПа", "kilopascals?"),
    ("pressure", "100", "hPa mbar гПа", "hectopascals?|millibars?"),
    ("pressure", "100000", "bar бар", "bars?"),
    ("pressure", "6894.757", "psi", "pounds per square inch"),
    ("pressure", "133.322", "mmHg", "millimet(?:er|re)s of mercury"),
    ("frequency", "1000", "kHz кГц", "kilohertz"),
    ("frequency", "1e6", "MHz МГц", "megahertz"),
    ("frequency", "1e9", "GHz ГГц", "gigahertz"),
    ("celsius", "1", "°C ℃", r"° C|degrees? (?:[cC]elsius|centigrade)|(?:grad|degrés?|grados?) [cC]elsius|градус\w{0,3} (?:по )?[цЦ]ельси\w"),
    ("fahrenheit", "1", "°F ℉", r"° F|(?:degrees?|grad|degrés?|grados?) [fF]ahrenheit|градус\w{0,3} (?:по )?[фФ]аренгейт\w"),
)  # fmt: skip
# Units that have two sizes: a kilobyte, a "Pfund", which can also be the English pound, the American ton and the British gallon.
_OTHER_SIZE = {
    ("mass", Decimal(500)): ("mass", Decimal("453.59237")), ("mass", Decimal("907184.74")): ("mass", Decimal(1_000_000)),
    ("volume", Decimal("3.785411784")): ("volume", Decimal("4.54609")),
}  # fmt: skip
# Units of the other system: an amount given in both is mostly rounded, as "3 feet (90 cm)" is.
_IMPERIAL = frozenset(
    (kind, Decimal(size)) for kind, size in (
        ("speed", "1609.344"), ("speed", "1852"), ("volume", "3.785411784"), ("volume", "158.987294928"), ("area", "666.6666666666666666666666667"),
        ("area", "3.305785123966942148760330579"), ("mass", "16380.4964"), ("length", "1.8288"), ("length", "1066.8"), ("area", "0.09290304"), ("area", "4046.8564224"),
        ("area", "2589988.110336"), ("length", "0.0254"), ("length", "0.3048"), ("length", "0.9144"), ("length", "1852"),
        ("length", "1609.344"), ("mass", "28.349523125"), ("mass", "453.59237"), ("mass", "6350.29318"), ("power", "745.69987"), ("power", "735.49875"),
        ("energy", "1.162222222222222222222222222"), ("pressure", "6894.757"),
    )
)  # fmt: skip


def _with_capitals(names: str) -> str:
    """The pattern of some names in small letters for names with a first capital too, which is faster than any case."""
    return re.sub(r"(?:\A|(?<=\|))[^\W\d_]", lambda letter: f"[{letter[0]}{letter[0].upper()}]", names)


_UNITS_BY_SIGN = {sign: row for row in _UNIT_TABLE for sign in row[2].split()}
_KINDS_BY_SIGN = {sign.casefold(): row[0] for sign, row in _UNITS_BY_SIGN.items()}
_SPACELESS_SIGNS = [sign for sign in _UNITS_BY_SIGN if re.match(f"[{SPACELESS}]", sign)]
# A unit behind a number, or behind the second one of a range: "90–120 minutes".
_MEASURE = re.compile(
    rf"(?:(?<=[^\W\d_])\.)?(?:{_RANGE}\d[\d.,]*|(?:{_BY}\d[\d.,]*){{1,2}})?[\s-]?(?:(?:US|U\.S\.|imperial|metric|short|long)\s)?"
    rf"((?:{_any_of(re.escape(sign) for sign in _UNITS_BY_SIGN if sign not in _SPACELESS_SIGNS)}"
    rf"|{'|'.join(_with_capitals(row[3]) for row in _UNIT_TABLE if row[3])}){_ENDS}(?!\s?[·⋅*^])|{_any_of(_SPACELESS_SIGNS)})"
)
_CURRENCY_WORDS = "euros?|dollars?|francs?|franken|pesos?|pounds?|yen|rub\\w+|руб\\w*"
# Letters that are a scale behind an amount of money: "$4.9m", "EUR 1.2bn", "45 M€". With a blank and "per" or a power behind
# them they can be a unit, "€5 m²" and "€30 t per hour", and in "a $20 T-shirt" the letter is a part of a word.
_MONEY_SCALES = frozenset(("k", "m", "mn", "b", "tn", "t"))
_LAST_LETTERS = re.compile(r"(?<=[\d\s])\s?([A-Za-z]{1,2})\Z")
_CURRENCY_OF_SCALE = re.compile(
    rf"\s?(?:[{CURRENCIES}](?!\s?\d)|(?:(?i:{_CURRENCY_WORDS})|{CURRENCY_CODES})(?!\w|\s?\d))"
)
# "850 T€" are mostly 850,000, and "$1.2T" is a trillion. This is the mark of such a number.
THOUSANDS = "T€"
_OF_THOUSANDS = re.compile(r"\s?(?:€|EUR\b|CHF\b)")
_PER_UNIT = re.compile(r"[-‐‑&.][^\W\d_]|\s?(?:[/·^²³]|(?:per|pro|par|por|je|за)\b)", re.IGNORECASE)
_NEAR_CURRENCY = re.compile(rf"[{CURRENCIES}]|{CURRENCY_CODES}")
_LAST_DIGIT = re.compile(r"\d")
_MONEY_LETTER = re.compile(r"[kmbtKMBT](?<=[\d\s][kmbtKMBT])[nN]?\b")
_CURRENCY_BEHIND = re.compile(rf"\s?(?:[{CURRENCIES}]|(?:(?i:{_CURRENCY_WORDS})|{CURRENCY_CODES})(?!\w))")
_HOURS_TO_HOURS = re.compile(rf"(?:\s?(?:{_HOURS}|{_MINUTES}))?{_RANGE}")
# Digits that can be a time: "8.30", "0915", "1430 hours", "5 in the afternoon", "7 am", "at 8". An amount of money
# and one with another unit than hours are none.
_NO_TIME = (
    rf"\s?(?:[{PERCENT_SIGNS}‰{CURRENCIES}元円]"
    rf"|(?:(?i:{_UNIT}|{_CURRENCY_WORDS}|points?|punkte?n?|puntos?|пункт\w*)|{CURRENCY_CODES}"
    rf"|{_any_of(re.escape(sign) for sign in _UNITS_BY_SIGN if sign not in ('с', *_UNITS_BY_SIGN['h'][2].split(), *_SPACELESS_SIGNS))}"
    rf"|{'|'.join(_with_capitals(row[3]) for row in _UNIT_TABLE if row[1] != '3600' and row[3])})(?!\w))"
)
_DIGITS_OF_A_TIME = re.compile(
    rf"{_START}(?<![{CURRENCIES}]\d)(?<![{CURRENCIES}]\s\d)(?<!(?:{CURRENCY_CODES})\s\d)"
    rf"(?<![{CURRENCIES}][{_SIGNS}]\d)(?<![{CURRENCIES}]\s[{_SIGNS}]\d)(?<!(?:{CURRENCY_CODES})\s[{_SIGNS}]\d)"
    rf"(?:\d?\.\d\d(?!\d|[.,]\d|{_NO_TIME})"
    rf"|(?<=0)\d{{3}}(?!\w|[.,]\d)|\d{{3}}\s?(?:hours|hrs|h|local|GMT|UTC)\b"
    rf"|\d?(?:\sam\b|{_A_PERIOD})|(?:(?<=[Aa]t\s\d)|(?<=[Uu]m\s\d)|(?<=las\s\d))\d?(?!\w|[.,:]\d|{_NO_TIME}))"
)
# Units whose sign can also be a scale, as in "6.87 m".
_LETTERS_OF_UNITS = {("length", Decimal(1)): "m", ("speed", Decimal(3600)): "m", ("mass", Decimal(1_000_000)): "t"}
# The sizes of the units for each kind of measure.
_SIZES: dict[str, list[Decimal]] = {}
for _kind, _size, _, _ in _UNIT_TABLE:
    _SIZES.setdefault(_kind, []).append(Decimal(_size))
_SIZES["data by 1024"] = [Decimal(1024 ** (size.adjusted() // 3)) for size in _SIZES["data"]]
# One number that several signs make up, as "1兆2,300億" and "3万5000", or a whole number and a fraction with a blank.
_COMPOSED = re.compile(
    rf"\d(?<![^\W{SPACELESS}]\d)(?<![.,]\d)\d*(?:,\d{{3}})*(?:百|[千百]?[万萬]|千|[億亿兆])"
    rf"(?:\d+(?:,\d{{3}})*(?:[千百]?[万萬]|[百千億亿])?)++(?!\.\d|[{PERCENT_SIGNS}年月日時时点點:])"
    rf"|\d(?<![^\W{SPACELESS}]\d)(?<!\d[.,'’]\d)\d?[ \u00a0\u202f\u2009][{''.join(_FRACTION_VALUES)}]"
)
# "1 1/2". Written apart they can also be two numbers.
_MIXED = re.compile(
    rf"\d(?<![^\W{SPACELESS}]\d)(?<!\d[.,'’/]\d)\d?[ \u00a0\u202f\u2009]"
    r"(?:1/[2-68]|2/[35]|3/[458]|[45]/[568]|7/8)(?![\d/]|[.,]\d)"
)
_PART_OF_COMPOSED = re.compile(r"([\d,]+)(\D*)")
# A date with two digits for a year from this one on is mostly of the century before.
_LATE_YEAR = 2030
# "the mid-90s", "die 90er", "les années 90", and "the 1990s".
_DECADE_ALONE = re.compile(r"[2-9]0")
_DECADE = re.compile(
    r"(?<![\d.,])\b(19|20|)(\d0)(?:(?=(?:s|er|ern|[-‐‑](?:е|х|ые|ых))\b|年代)|(?<=\bannées\s\d\d)\b|(?<=\baños\s\d\d)\b"
    r"|(?<=\bannées\s\d\d\d\d)\b|(?<=\baños\s\d\d\d\d)\b)"
)
# "25/12/26", "25-12-26" and "3.5.98", which are not read as dates.
_SHORT_DATE = re.compile(r"(?<![\w./-])(\d{1,2})([/.-])(\d{1,2})\2(\d\d)(?![\w/-]|\.\d)")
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
    rf"\s{{1,2}}(\d{{1,2}})(?:(?:st|nd|rd|th)\b|(?!\d|{_LETTER}|[.,]\d(?!\d{{3}}(?!\d))|\s?[{PERCENT_SIGNS}‰]|[\s-](?i:{_UNIT})(?!\w)))"
)
# A word behind a day that can be what is counted: "In March 12 patients". A date goes on with one of the others.
_COUNTED = re.compile(
    r"\sof\s(?:the|them|us|these|those|our|its|their)\b|\s(?!(?:and|at|as|after|because|before|but|by|for|from|if|in|into|is|it|of|on|or|over|since|so|than|that|the|then|this|to|until|was"
    r"|were|when|where|which|while|who|will|with|he|she|they|we|has|had)\b)(?:[a-z]{3,}|[A-Z][a-z]{2,}s\b)"
)
_YEAR_AFTER = re.compile(r"(?:,\s{0,2}|\s{1,2}|\sdel?\s)([12]\d{3})(?!\d)")
_YEAR_BEFORE = re.compile(r"(?<![\d.,])([12１２]\d{3})[-–—/－]\Z")
_WORD_BEHIND = re.compile(r"[ \t\u00a0\u202f\u2009-]{0,3}([^\W\d_]+)")
# Words behind a number that do not say what it counts: "412.3 in 2024", "4.91 im Jahr 2023", "412.3 against 398.1".
_COUNTS_NOTHING = frozenset(
    "in for from as at by on against compared versus vs up down over during since until before after while but was were is are"
    " had has this last next the a an year total respectively"
    " im für von bei gegenüber auf nach vor seit während war waren ist sind lag lagen wurde wurden statt"
    " en au aux pour par sur dans contre depuis avant après pendant est était sont étaient soit cette"
    " para por al frente desde durante antes después fue fueron es son este esta el la"
    " в за на по от с со против после перед был было были это году".split()
)
# In a text that names its scale these do so neither: "4.91 and 2.31", "von 4,91 bis 5,02".
_JOINS_NUMBERS = frozenset("and or to und oder bis zu et ou à y o a и или до".split())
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
# So close the parts of a list stand to each other.
_BESIDE = 8
# What can be a date or a version: "2020.03.18", "2020. 3. 18".
_YEAR_FIRST = re.compile(r"(?<![\w.])([12]\d{3})\.\s?(\d{1,2})\.\s?(\d{1,2})(?!\d|\.\d)")
# A day and, shortly after it, a year: a date whose month is written in a language not listed.
_DAY_AND_YEAR = re.compile(r"(?<!\d)(\d{1,2})(?!\d)[^\d\n]{1,24}(\d{4})(?!\d)")


# Words that put something in its place, as in "the nineteenth century" and "der zwanzigste Mai", for each language: those
# of the first nineteen, those of the tens, what stands in front of a smaller one there, as "twenty" does in "twenty-first",
# with "_" for a blank, and how they end.
_ORDINALS_OF_A_LANGUAGE = (
    (
        "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth"
        " sixteenth seventeenth eighteenth nineteenth",
        "twentieth thirtieth fortieth fiftieth sixtieth seventieth eightieth ninetieth",
        "twenty[_-] thirty[_-] forty[_-] fifty[_-] sixty[_-] seventy[_-] eighty[_-] ninety[_-]",
        "",
    ),
    (
        "erst zweit dritt viert fünft sechst siebt acht neunt zehnt elft zwölft dreizehnt vierzehnt fünfzehnt sechzehnt"
        " siebzehnt achtzehnt neunzehnt",
        "zwanzigst drei(?:ß|ss)igst vierzigst fünfzigst sechzigst siebzigst achtzigst neunzigst",
        "",
        "e[nrsm]?",
    ),
    (
        "premi(?:er|ère) (?:deuxièm|second)e troisième quatrième cinquième sixième septième huitième neuvième dixième onzième"
        " douzième treizième quatorzième quinzième seizième dix-septième dix-huitième dix-neuvième",
        "vingtième trentième quarantième cinquantième soixantième",
        "vingt[_-](?:et[_-])? trente[_-](?:et[_-])? quarante[_-](?:et[_-])? cinquante[_-](?:et[_-])? soixante[_-](?:et[_-])?",
        "",
    ),
    (
        "primer[oa]? segund[oa] tercer[oa]? cuart[oa] quint[oa] sext[oa] s[ée]ptim[oa] octav[oa] noven[oa] décim[oa]"
        " (?:undécim|decimoprimer)[oa] (?:duodécim|decimosegund)[oa] decimotercer[oa]? decimocuart[oa] decimoquint[oa]"
        " decimosext[oa] decimos[ée]ptim[oa] decimoctav[oa] decimonoven[oa]",
        "vigésim[oa] trigésim[oa] cuadragésim[oa] quincuagésim[oa] sexagésim[oa]",
        "vigésim[oa]_ trigésim[oa]_",
        "",
    ),
    (
        "перв втор трет четв[её]рт пят шест седьм восьм девят десят одиннадцат двенадцат тринадцат четырнадцат пятнадцат"
        " шестнадцат семнадцат восемнадцат девятнадцат",
        "двадцат тридцат сороков пятидесят шестидесят семидесят восьмидесят девяност",
        "двадцать_ тридцать_ сорок_ пятьдесят_ шестьдесят_ семьдесят_ восемьдесят_ девяносто_",
        "(?:[ыио]й|[ая]я|[ое]е|ые|ь[яеию]|ь?[ео]го|ь?[ео]му|ь?им|[ыо]м|ь?ем|ую|ых|ь?их)",
    ),
)
_GERMAN_UNITS = "einund zweiund dreiund vierund fünfund sechsund siebenund achtund neunund".split()


def _ordinals() -> dict[int, str]:
    """The pattern of the words for each place from 1 to 100."""
    found: dict[int, list[str]] = {}
    for ones, tens, fronts, ending in _ORDINALS_OF_A_LANGUAGE:
        units, in_front = ones.split(), [front.replace("_", " ") for front in fronts.split()]
        for value, word in enumerate(units, 1):
            found.setdefault(value, []).append(word + ending)
        for ten, word in enumerate(tens.split(), 2):
            found.setdefault(ten * 10, []).append(word + ending)
            for value, unit in enumerate(units[:9], 1):
                if ten - 2 < len(in_front):
                    unit = "unième" if unit.startswith("premi") else unit
                    found.setdefault(ten * 10 + value, []).append(in_front[ten - 2] + unit + ending)
                elif not fronts:
                    found.setdefault(ten * 10 + value, []).append(_GERMAN_UNITS[value - 1] + word + ending)
    found[100] = ["hundredth", "hundertste[nrsm]?", "centième", "centésim[oa]", "сот(?:ый|ая|ое|ого|ой|ую)"]
    return {value: "|".join(words) for value, words in found.items()}


@functools.cache
def _ordinal_words(*, small: bool = False) -> re.Pattern[str]:
    """A word that puts something in its place, in a group with the number of that. For a text in ``small`` letters it is
    faster."""
    ways = sorted(_ordinals().items(), reverse=True)
    words = "|".join(f"(?P<n{value}>{words})" for value, words in ways)
    return re.compile(rf"(?<!\w)(?:{words})(?!\w)", 0 if small else re.IGNORECASE)


# Centuries and decades. "The 1800s" are mostly a century, and with two digits a decade can be of any one.
_CENTURY = r"(?:centur(?:y|ies)\b|Jahrhundert|Jhd?t?s?\b|siècles?\b|век(?:а|е|у|ом|ов|ах|и)?\b|столети|вв?\.)"
_A_CENTURY = re.compile(rf"{_CENTURY}|\bsiglos?\s")
_AND_CENTURY = r"-?(?:(?:\s(?:and|or|to|until|und|oder|bis|zum|et|ou|au|и|или|до)\s(?:(?:the|du|le|zum)\s)?|\s?[-–/]\s?|,\s)(?:(?:early|mid|late)[\s-])?"
_PLACE = r"(?:st|nd|rd|th|\.|er|e|è|ème|ᵉ|-?(?:й|го|м|х|е|ый|ого|ом))"
_ROMAN = "[IVXХ]{1,6}"  # the last one is the Russian letter
_NUMBER_OF_CENTURY = re.compile(
    rf"(?<![\d.,])(?P<digits>\d{{1,2}})(?=(?:{_PLACE}?{_AND_CENTURY}\d{{1,2}}){{0,3}})?{_PLACE}?-?[\s-]{_CENTURY}|\s?(?:[-–~〜～至到]\s?\d{{1,2}}\s?)?世[紀纪])"
    rf"|\b(?P<roman>{_ROMAN})(?=(?:{_PLACE}?{_AND_CENTURY}{_ROMAN}){{0,3}})?{_PLACE}?-?[\s-]{_CENTURY})"
    rf"|\b[Ss](?:iglos?|\.)\s(?P<siglo>\d{{1,2}}\b|{_ROMAN}\b)(?:\s?(?:y|al?|[-–])\s?(?P<other_siglo>\d{{1,2}}\b|{_ROMAN}\b))?"
    r"|(?<![〇零一二三四五六七八九十])(?P<signs>[一二三四五六七八九十]{1,3})(?=世[紀纪])"
)
_DECADE_NAMED = re.compile(
    r"(?<![\d.,])(?P<digits>(?:1\d|20)?\d0)(?=['’]?s\b|er(?:n|[\s-]Jahre\w?)?\b|[-‐‑](?:е|х|ые|ых)\b|年代)"
    r"|\b(?:années|años)\s['’]?(?P<behind>(?:1\d|20)?\d0)\b"
)
_TENS_OF_DECADES = (
    "twenties|zwanziger|(?:années|ann\\.) vingt|años veinte|двадцатые|двадцатых|二十年代",
    "thirties|drei(?:ß|ss)iger|années trente|años treinta|тридцатые|тридцатых|三十年代",
    "forties|vierziger|années quarante|años cuarenta|сороковые|сороковых|四十年代",
    "fifties|fünfziger|années cinquante|años cincuenta|пятидесятые|пятидесятых|五十年代",
    "sixties|sechziger|années soixante|años sesenta|шестидесятые|шестидесятых|六十年代",
    "seventies|siebziger|années soixante-dix|años setenta|семидесятые|семидесятых|七十年代",
    "eighties|achtziger|années quatre-vingts?|años ochenta|восьмидесятые|восьмидесятых|八十年代",
    "nineties|neunziger|années quatre-vingt-dix|años noventa|девяностые|девяностых|九十年代",
)
_DECADE_IN_WORDS = re.compile(
    "|".join(rf"(?<![^\W{SPACELESS}])(?P<n{ten}0>{words})(?:n|jahre\w?)?(?![^\W{SPACELESS}]|-dix\b)" for ten, words in enumerate(_TENS_OF_DECADES, 2)),
    re.IGNORECASE,
)
_A_YEAR = re.compile(r"(?<![\d.,])(?:1\d|20)\d\d(?!\d|[.,]\d|(?:s|er)\b)")
_EARLIER_YEAR = re.compile(r"(?<![\d.,])[1-9]\d\d(?!\d|[.,]\d|\w)")
_SHORT_YEAR = re.compile(r"(?<!\w)['’](\d\d)(?!\w|['’])")  # "in '86"
_ROMAN_SIGNS = {"I": 1, "V": 5, "X": 10, "Х": 10, "L": 50, "C": 100}
_SIGNS_OF_ONES = "一二三四五六七八九"


def _roman(written: str) -> int:
    """The number up to 399 that is written with I, V, X, L and C, or 0 where they make none, as IIX does."""
    values = [_ROMAN_SIGNS[sign] for sign in written]
    value = sum(-one if one < other else one for one, other in zip(values, [*values[1:], 0], strict=True))
    ones = ("", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX")
    tens = [sign.translate({ord("I"): "X", ord("V"): "L", ord("X"): "C"}) for sign in ones]
    if not 0 < value < 400:
        return 0
    return value if "C" * (value // 100) + tens[value // 10 % 10] + ones[value % 10] == written.replace("Х", "X") else 0


def _in_signs(written: str) -> int:
    """The number up to 99 that 十九 or 二十一 is."""
    tens, ten, ones = written.rpartition("十")
    values = [_SIGNS_OF_ONES.find(part) + 1 for part in (tens, ones)]
    if not ten:
        return values[1] if len(ones) == 1 else 0
    return (values[0] if tens else 1) * 10 + (values[1] if ones else 0)


# The first and the last year of a century or decade, below 100 for a decade without its century.
_Years = tuple[int, int]


def _century(number: int) -> _Years | None:
    """1900 can be of the 19th century and of the 20th."""
    return (number * 100 - 100, number * 100) if 1 <= number <= 21 else None


def _decade(digits: str) -> _Years:
    first = int(digits)
    return first, first + (99 if len(digits) == 4 and digits[2:] == "00" else 9)


def _periods_named(text: str) -> Iterator[tuple[int, int, _Years]]:
    """The centuries and decades that a text names with digits, each with the place of these."""
    for match in _NUMBER_OF_CENTURY.finditer(text):
        for group in ("digits", "siglo", "other_siglo"):
            if match[group] is not None and match[group].isdecimal() and (years := _century(int(match[group]))) is not None:
                yield *match.span(group), years
    for match in _DECADE_NAMED.finditer(text):
        group = "digits" if match["digits"] is not None else "behind"
        yield *match.span(group), _decade(_in_ascii(match[group]))


@dataclass(frozen=True, slots=True, order=True)
class _Period:
    """A year, decade or century of a text with its place. A year is not ``certain`` if the word behind it may say what the number
    counts, as in "1850 inhabitants", and one of the time before Christ is ``early``."""

    start: int
    end: int
    years: _Years
    certain: bool = True
    early: bool = False


# Words that make a number a year: "1876 году", "1876 г.".
_IS_A_YEAR = re.compile(r"\s?(?:年|г(?:г|од\w{0,2})?\b)")
# Behind a year, but not behind an amount, stand also these: "built in 1876 there", "1876 die Stadt".
_BEHIND_A_YEAR = _COUNTS_NOTHING | _JOINS_NUMBERS | frozenset(
    "there here then when where again also only already still through under near with within without because although however so not no"
    " he she it they we who which whose his her its their"
    " mit dort hier dann als wo auch nur wieder schon noch nicht kein keine er sie es wir die der das dem den des ein eine einen sein seine ihr ihre"
    " avec là ici alors quand où il elle ils elles nous on qui que le les un une des du de son sa ses leur"
    " con allí aquí entonces cuando donde los las un una unos se su sus no que quien del de"
    " там здесь тогда когда где также только снова уже ещё он она оно они не его её их который которая".split()
)
# In front of a year, but not in front of an amount: "since 1876", "founded 1876". Left out are "about", "from", "by" and the
# like, which stand before both, and a bracket.
_A_YEAR_FOLLOWS = re.compile(
    r"\b(?:in|since|until|till|during|years?|early|late|mid|spring|summer|autumn|winter|built|founded|born|died|established|opened|erected|completed|dat(?:es|ing|ed)\sfrom|dates\sback\sto"
    r"|anno|jahr(?:e|en)?|seit|frühjahr|frühling|sommer|herbst|ende|anfang|mitte|wurden?|waren?|ist|sind|starb(?:en)?|geboren|gestorben|gegründet|erbaut|gebaut|errichtet|eröffnet"
    r"|en|depuis|dès|année|an|printemps|été|automne|hiver|fondée?|construite?|née?|morte?|date\sde|año|primavera|verano|otoño|invierno|nacid[oa]|fundad[oa]|construid[oa]"
    r"|в|во|году|года|начале|конце|весной|летом|осенью|зимой):?\s\Z",
    re.IGNORECASE,
)
_VERB_FOLLOWS = re.compile(r"\b(?:wurden?|waren?|ist|sind)\s\Z")  # "wurde 1893 gebaut"
# What stands between a year or century and the words for the time before Christ: "the 5th century BC", "490 oder 480 v. Chr.".
_ENDING = r"(?:th|st|nd|rd|er|e|ème|s)?\b"
_TO_BEFORE_CHRIST = (
    rf"(?:\.?\s?(?:[-–—/]|(?:\d{{1,4}}|[ivx]{{1,5}}){_ENDING}|(?:and|or|to|und|oder|bis|et|ou|y|o|a|и|или|по|century|centuries|jahrhunderts?|jahren?|jh|siècles?"
    r"|siglos?|век\w{0,3}|вв?|год\w{0,2}|гг?)\b))"
)
_BEFORE_CHRIST = re.compile(
    rf"{_ENDING}(?:{_TO_BEFORE_CHRIST}{{1,5}}\.?)?\s?(?:\bbce?\b|\bb\.\s?c\.|\bv\.\s?(?:chr\b|u\.\s?z)|\bvor\schristus|\bav(?:ant|\.)\s?j(?:ésus|\.)?[\s-]{{0,2}}c"
    r"|\ba\.\s?(?:de\s)?c\.|\bantes\sde\scristo|\bдо\s(?:н\.\s?э|нашей\sэры))",
    re.IGNORECASE,
)
_BEFORE_CHRIST_IN_SIGNS = re.compile(r"(?:紀元前|公元前|前)\s?\Z")


def _is_early(text: str, start: int, end: int) -> bool:
    """Whether a year or century is one before Christ."""
    return _BEFORE_CHRIST.match(text, end) is not None or _BEFORE_CHRIST_IN_SIGNS.search(text, max(0, start - 4), start) is not None


def _year_at(match: re.Match[str]) -> _Period | None:
    """The year that three or four digits are, or nothing if they are an amount: "1520 metres", "$1850". With three digits it
    needs a word for a time in front."""
    text, start, end = match.string, match.start(), match.end()
    early = _is_early(text, start, end)
    certain = early or _IS_A_YEAR.match(text, end) is not None
    if not certain:
        if _MEASURE.match(text, end) or _CURRENCY_BEHIND.match(text, end) or _AFTER_CURRENCY.search(text, max(0, start - 5), start):
            return None
        behind = _WORD_BEHIND.match(text, end)
        certain = _names_a_time(text, start) and (behind is None or behind[1].casefold() in _BEHIND_A_YEAR)
        certain = certain or (behind is not None and behind[1].islower() and _VERB_FOLLOWS.search(text, max(0, start - 8), start) is not None)
    return _Period(start, end, (int(match.group()),) * 2, certain, early) if certain or end - start == 4 else None


def _names_a_time(text: str, end: int) -> bool:
    """Whether what stands in front of a number makes it a year: "since", "founded in", "May"."""
    if _A_YEAR_FOLLOWS.search(text, max(0, end - 24), end) is not None:
        return True
    return any(month.end() >= end - 2 for month in _MONTH_NAME.finditer(text, max(0, end - 14), end))


def _periods_in(text: str) -> list[_Period]:
    """The years, decades and centuries of a text, also those with Roman numerals and in words, in the order of their places."""
    found = [year for form in (_A_YEAR, _EARLIER_YEAR) for match in form.finditer(text) if (year := _year_at(match)) is not None]
    found += [_Period(*match.span(), (int(match[1]),) * 2) for match in _SHORT_YEAR.finditer(text)]
    found += [_Period(*match.span(1), (int(match[1].translate(_CJK_DIGITS)),) * 2) for match in _CJK_YEAR.finditer(text)]
    found += [_Period(start, end, years) for start, end, years in _periods_named(text)]
    for match in _NUMBER_OF_CENTURY.finditer(text):
        for group in ("roman", "siglo", "other_siglo"):
            if match[group] and not match[group].isdecimal() and (years := _century(_roman(match[group]))) is not None:
                found.append(_Period(*match.span(group), years))
        if match["signs"] and (years := _century(_in_signs(match["signs"]))) is not None:
            found.append(_Period(*match.span("signs"), years))
    for match in _DECADE_IN_WORDS.finditer(text):
        found.append(_Period(*match.span(), _decade(match.lastgroup[1:])))
    if _A_CENTURY.search(text) is not None:
        for match in _centuries_in_words().finditer(text):
            words = [(word.start(), word.end(), int(word.lastgroup[1:])) for word in _ordinal_words().finditer(match.group())]
            if match["siglo"] and match["siglo"].casefold() in _SIGLOS:
                words = [(match.start("siglo") - match.start(), len(match.group()), _SIGLOS.index(match["siglo"].casefold()) + 4)]
            for start, end, number in words:
                if (years := _century(number)) is not None:
                    found.append(_Period(match.start() + start, match.start() + end, years))
    return sorted(replace(period, early=_is_early(text, period.start, period.end)) if period.years[1] > period.years[0] else period for period in found)


# Spanish counts its centuries with the words for numbers from the fourth one on.
_SIGLOS = (
    "cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciséis diecisiete dieciocho diecinueve veinte"
    " veintiuno"
).split()


@functools.cache
def _centuries_in_words() -> re.Pattern[str]:
    word = "|".join(words for value, words in sorted(_ordinals().items(), reverse=True) if value <= 21)
    return re.compile(
        rf"(?<!\w)(?:{word})(?:-?\s(?:and|or|to|und|oder|bis|et|ou|и|или)\s(?:(?:the|du|le|zum)\s)?(?:(?:early|mid|late)[\s-])?(?:{word}))?[\s-]{_CENTURY}"
        r"|\bsiglos?\s(?P<siglo>\w+)",
        re.IGNORECASE,
    )


@functools.lru_cache(maxsize=16)
def _years_named(text: str) -> dict[int, tuple[_Years, tuple[int, int] | None, bool]]:
    """The centuries and decades that a text names with digits, by their places, each with the part of it that is named."""
    plain = _plain(text)
    return {
        start: (years, _part_named(plain, start, end), _is_early(plain, start, end)) for start, end, years in _periods_named(plain)
    }


def _with_unit_of_years(number: Number, text: str) -> Number:
    """A number of ``text`` with years as its unit, if it is a length of time such as "50年" and no year."""
    if number.unit is None and number.kind == "number" and number.value < 1000 and text[number.end : number.end + 1] == "年":
        return number if text[number.end + 1 : number.end + 2] in ("代", "级", "級") else replace(number, unit=("months", Decimal(12)))
    return number


def _with_years(number: Number, text: str) -> Number:
    """A number of ``text`` with the years that it names, if it is the number of a century or decade."""
    named = _years_named(text).get(number.start) if number.kind == "number" else None
    if named is None:
        return number
    years, part, early = named
    return _NumberOfYears(
        number.text, number.start, number.end, number.kind, number.value, number.others, number.places, number.firm, number.mark,
        unit=number.unit if number.unit is not None and number.unit[0] == "time" else None, times=number.times, seconds=number.seconds, decimal=number.decimal, years=years, part=part, early=early,
    )  # fmt: skip


_TURN = (-10, 10)
# Which part of a decade or century a word in front of it names, from where to where in hundredths of it: "early 19th century",
# "Ende der 1990er Jahre", and in Chinese and Japanese behind it. The first ones have an exact end.
_PARTS_OF_A_PERIOD = (
    ((0, 50), r"first\shalf|erste\w?\shälfte|première\smoitié|primera\smitad|перв\w+\sполовин\w+", "前半|上半"),
    ((50, 100), r"(?:second|latter)\shalf|zweite\w?\shälfte|(?:seconde|deuxième)\smoitié|segunda\smitad|втор\w+\sполовин\w+", "後半|后半|下半"),
    ((0, 25), r"first\squarter|erste\w?\sviertel|premier\squart|primer\scuarto|перв\w+\sчетверт\w+", ""),
    ((25, 50), r"second\squarter|zweite\w?\sviertel|deuxième\squart|segundo\scuarto|втор\w+\sчетверт\w+", ""),
    ((50, 75), r"third\squarter|dritte\w?\sviertel|troisième\squart|tercer\scuarto|трет\w+\sчетверт\w+", ""),
    ((75, 100), r"(?:last|final|fourth)\squarter|(?:letzte|vierte)\w?\sviertel|(?:dernier|quatrième)\squart|último\scuarto|последн\w+\sчетверт\w+", ""),
    ((0, 34), r"first\sthird|erste\w?\sdrittel|premier\stiers|primer\stercio|перв\w+\sтрет\w+", ""),
    ((33, 67), r"(?:second|middle)\sthird|(?:zweite|mittlere)\w?\sdrittel|deuxième\stiers|segundo\stercio|втор\w+\sтрет\w+", ""),
    ((66, 100), r"(?:last|final)\sthird|letzte\w?\sdrittel|dernier\stiers|último\stercio|последн\w+\sтрет\w+", ""),
    ((0, 35), r"first\s(?:decades?|years)|early|beginnings?|start|opening|dawn|anfang|beginn|früh\w*|début|principios|comienzos|inicios|начал\w*|ранн\w*", "初頭|初期|初め|初|前期"),
    ((30, 70), r"mid|middle|mitte|milieu|mediados|середин\w*", "中頃|中期|半ば|中葉|中叶"),
    ((65, 100), r"(?:last|final)\s(?:decades?|years)|late|later|end|close|closing|ende|ausgang|spät\w*|fin|finales|fines|кон(?:ец|ц\w*)|поздн\w*", "末|後期|后期"),
    (_TURN, r"turn|wende|tournant|рубеж\w*", ""),
)  # fmt: skip
_EXACT_PARTS = frozenset(part for part, *_ in _PARTS_OF_A_PERIOD[:9])
_TO_A_PERIOD = r"[\s-]{1,2}(?:(?:of|the|der|des|den|dem|du|de|la|le|les|los|las|del|el|siglo|années|años|years|decades?|century|jahre|jahrzehnte|décennies|décadas?|годы|десятилетия)\s){0,4}['’]?\Z"
_PART_IN_FRONT = re.compile(
    rf"\b(?:{'|'.join(f'(?P<p{place}>{words})' for place, (_, words, _) in enumerate(_PARTS_OF_A_PERIOD))}){_TO_A_PERIOD}", re.IGNORECASE
)
_PART_BEHIND_SIGNS = re.compile(
    rf"(?:年代|世[紀纪])の?(?:{'|'.join(f'(?P<p{place}>{signs})' for place, (_, _, signs) in enumerate(_PARTS_OF_A_PERIOD) if signs)})"
)


# The end of the first and the start of the second one: "the turn of the 19th and 20th centuries".
_TURN_OF_TWO = re.compile(
    r"\b(?:turn|wende|tournant|рубеж\w*)\s(?:(?:of|the|vom|des|der|du)\s){0,2}(?P<one>\d{1,2}|[IVXХ]{1,6})(?:st|nd|rd|th|\.|er|e|-?(?:го|й))?"
    r"\s?(?:and|to|und|zum|et|и|[-–/])\s?(?:(?:the|zum|du|des)\s)?(?P<other>\d{1,2}(?!\d)|[IVXХ]{1,6})",
    re.IGNORECASE,
)


def _part_named(text: str, start: int, end: int) -> tuple[int, int] | None:
    """Which part of the decade or century at a place a text names, in hundredths of it."""
    two = _TURN_OF_TWO.search(text, max(0, start - 48), end + 32)
    if two is not None and start in (two.start("one"), two.start("other")):
        return (90, 110) if start == two.start("one") else (-10, 9)
    found = _PART_IN_FRONT.search(text, max(0, start - 48), start) or _PART_BEHIND_SIGNS.match(text, end)
    return None if found is None else _PARTS_OF_A_PERIOD[int(found.lastgroup[1:])][0]


def _have_common(one: tuple[int, int], other: tuple[int, int]) -> bool:
    return one[0] < other[1] and other[0] < one[1]


def _names_part_before(text: str, start: int, part: tuple[int, int]) -> bool:
    """Whether a text names such a part further in front of a century: "founded in the early and rebuilt in the late 19th"."""
    front = text[max(0, start - 80) : start]
    return any(_have_common(other, part) and re.search(rf"\b(?:{words})\b", front, re.IGNORECASE) for other, words, _ in _PARTS_OF_A_PERIOD)


def _from_the_start(part: tuple[int, int], period: _Period) -> tuple[int, int]:
    """A part of a century or decade with the lower years first: those before Christ count backwards."""
    return (100 - part[1], 100 - part[0]) if period.early else part


def _ends_a_part(year: int, period: _Period, part: tuple[int, int] | None) -> bool:
    """Whether a year is the first or the last one of a decade or century, or of the exact part of it that a text names, or in
    the middle for "the mid-seventies". 1990 also ends the 1980s."""
    (first, last), size = period.years, period.years[1] - period.years[0]
    since = (year - first) % 100 if last < 100 else year - first
    limits = (0, 1, size, size + (size == 9))
    if part is None:
        return since in limits
    ends = part if part in _EXACT_PARTS else (50,) if part == (30, 70) else ()
    low, high = _from_the_start(part, period)
    if since in limits and (part == _TURN or size * low - 100 <= since * 100 <= size * high + 100):
        return True
    return any(since in (end, end + 1) for end in ends) if size > 9 else since == 5 and 50 in ends


def _compare_years(wanted: _Years, seen: _Period, part: tuple[int, int] | None = None) -> str | None:
    """How a century or decade of a claim, or a part of it, relates to a year, a decade or a century of its evidence."""
    (first, last), (start, end) = wanted, seen.years
    if wanted == seen.years:
        return SAME
    size, short = last - first, last < 100 or end < 100  # a decade without its century is one of any
    if short:
        first, last, start, end = (year % 100 for year in (first, last, start, end))
        if size > 9 or not first <= start <= end <= last:
            return UNCLEAR if size > 9 >= end - start else None
    if end - start > size + 1:
        return None
    # Twice the middle of the evidence, which lies in the period, in the part of it that is named, or close to that.
    middle, (low, high) = start + end, _from_the_start(part or (0, 100), seen)
    low, high = first * 2 + size * low // 50, first * 2 + size * high // 50 + (part is not None)
    if not low <= middle <= high:
        if part == _TURN and first * 2 + size * 9 // 5 <= middle <= first * 2 + size * 11 // 5:
            return UNCLEAR  # "the turn of the 19th century" can be the one to the 20th
        near = 0 if part in _EXACT_PARTS else size // 3
        return UNCLEAR if part is not None and low - near <= middle <= high + near else None
    if short or not seen.certain or end - start > 9:
        return UNCLEAR
    # 1900 can be of either century, and "the 1800s" for 1876 only if they are no decade.
    if first % 100 == 0 and ((size == 99 and start > first + 9) or (size > 9 and part is None and start in (first, last))):
        return UNCLEAR
    return ROUNDED


# An hour, a minute and a second, if one is written.
_Time = tuple[int, int, Decimal | int | None]


@dataclass(frozen=True, slots=True)
class Number:
    """One number of a text. ``kind`` is ``number``, ``percent``, ``points``, ``date`` or ``time``.

    ``value`` is its reading: a ``Decimal``, for a date ``(year, month, day)`` and for a time ``(hour, minute,
    second)`` with ``None`` for what is not written. ``others`` are readings the text leaves open, ``places``
    the decimals it is written with, and ``firm`` is false when not even ``value`` is certain. ``mark`` is what stands
    after it and can make it another number, as in ``2.4 m``, ``10²`` or ``3½``. A power is written in it as in ``^2``.
    ``swapped`` are the value and the decimals that digits such as ``1.234`` have with ``,`` as the decimal sign, where the
    text shows no decimal sign; ``value`` is then read with ``.``.

    Of ``others``, ``fields`` are those of a list, as 8 and 6 for ``8,6``, which the number of a claim does not mean,
    and ``bare`` those without the scale word. ``decimal`` is the decimal sign that its text shows.
    ``unit`` is what a unit behind the number measures and its size, ``times`` are those that a number may be, and
    ``listed`` says that it is a list such as "[12,15]" or can be one, and
    ``None`` that it is a decimal but in a claim perhaps a list, as in "Gruppen 1,2 und 3 stiegen um 2,5 %". ``seconds`` is how long a time or length of time is that it is a part of.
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
    fields: tuple[Decimal, ...] = ()
    bare: tuple[Decimal, ...] = ()
    unit: tuple[str, Decimal] | None = None
    times: tuple[_Time, ...] = ()
    seconds: Decimal | int | None = None
    decimal: str | None = None
    listed: bool | None = False


@dataclass(frozen=True, slots=True)
class _NumberOfYears(Number):
    """The number of a century or a decade: the 19 of "19th century" and the 1990 of "the 1990s".

    ``years`` are the first and the last one that it names, below 100 for a decade without its century, ``part`` is the part of
    them in hundredths, as in "the early 19th century", and ``early`` says that they are before Christ.
    """

    years: _Years = (0, 0)
    part: tuple[int, int] | None = None
    early: bool = False


# --------------------------------------------------------------------------- reading


def read_numbers(text: str) -> list[Number]:
    """Every number of a text in order, with its place."""
    lines, returns = _with_line_feeds(text)
    numbers = _numbers_in(lines)
    return [_as_given(number, text, returns) for number in numbers] if returns else numbers


# A carriage return in front of a line feed belongs to the end of a line. The rules look for line feeds alone.
_RETURNS = re.compile(r"(?<!\r)\r++(?=\n)")


def _with_line_feeds(text: str) -> tuple[str, list[int]]:
    """A text without the carriage returns in front of its line feeds, and for each of them where its line feed is then.

    ``place + bisect_left(returns, place)`` is where a place of that text is in the text as given.
    """
    returns: list[int] = []
    if "\r\n" not in text:
        return text, returns
    for run in _RETURNS.finditer(text):
        returns += [run.start() - len(returns)] * len(run.group())
    return _RETURNS.sub("", text), returns


def _as_given(number: Number, text: str, returns: list[int]) -> Number:
    start, end = (place + bisect.bisect_left(returns, place) for place in (number.start, number.end))
    return replace(number, start=start, end=end, text=text[start:end])


def _numbers_in(text: str) -> list[Number]:
    plain = _plain(text)
    clean, moments, composed = _without_moments(plain)
    matches = [match for pattern in _NUMBERS for match in pattern.finditer(clean)]
    decimal = _decimal_sign({match["body"] for match in matches if "," not in match["body"] or not _list_kind(match)})
    times: dict[int, tuple[tuple[_Time, ...], Any]] = {}
    for start, moments_of_it, seconds in _perhaps_times(clean):
        before, known = times.get(start, ((), None))
        times[start] = (*before, *moments_of_it), seconds if known is None else known
    found = []
    for match in matches:
        start = match.start("body")
        numbers = _numbers_of(match, decimal, _is_row(clean, start, match["body"]), money=_kind_of_money(match))
        if len(numbers) == 1 and ((unit := _unit_behind(match)) is not None or start in times):
            moment, seconds = times.get(start, ((), None))
            numbers = [replace(numbers[0], unit=unit, times=moment, seconds=seconds)]
        if len(numbers) == 1 and "," in match["body"] and (kind := _list_kind(match)):
            if _list_kind_in(match, decimal):
                numbers = [_as_list(numbers[0], kind, decimal)]
            elif kind == _ENUMERATED:
                numbers = [replace(numbers[0], listed=None)]
        found += numbers
    numbers = sorted([*moments, *composed, *found], key=lambda number: number.start)
    if plain != text:
        numbers = [_as_written(number, text) for number in numbers]
    return numbers


# Digits with a comma that are a list and hardly a decimal, and those that can well be either. Those of "1,2 and 3", and
# those in round brackets that do not rise or start at 0, as in "(74,3)" and "(0,75)", are decimals in a text that shows a
# decimal comma elsewhere.
_LIST, _LIST_OR_DECIMAL, _ENUMERATED, _FALLING = 1, 2, 3, 4
# In the same place, a number whose letter is a scale.
_AMOUNT_OF_MONEY, _THOUSANDS_OF_MONEY = 5, 6


def _list_kind(match: re.Match[str]) -> int:
    """Whether digits such as ``1,2`` are a list: in brackets, in "1,2 and 3" or behind "95% CI". 0 for a plain decimal.

    Round brackets hold a decimal as often, "(12,15 Euro)" is one, and so may "[0,12]" be.
    """
    text, end, body = match.string, match.end("body"), match["body"]
    first, _, second = body.partition(",")
    if not (first.isdecimal() and second.isdecimal()) or max(len(first), len(second)) > 4:
        return 0
    if second[0] == "0" and len(second) > 1:
        return 0  # 12,05
    start = match.start("body") - len(match["sign"] or "")
    opens, closes = _LIST_OPENS.search(text, max(0, start - 14), start), _LIST_CLOSES.match(text, end)
    bracket = opens["bracket"] and opens["bracket"][-1]
    if closes is not None and (bracket == "]" or (closes["bracket"] == "[" and bracket != "[")):
        closes = closes if text[start - 1] == "]" and closes.group() == "[" else None  # "]12,15[", not "(12,15 [3])"
    interval = opens["interval"] and _SECOND_BOUND.match(text, end) is None
    if _ROW.fullmatch(body) is not None:  # 3,120 is a thousand, but "F(3,120)" and "CI (120,250)" have two numbers
        called = bracket == "(" and opens["letter"] and closes and closes["bracket"] == ")"
        return _LIST_OR_DECIMAL if called or interval else 0
    if bracket and closes is not None and not (bracket == "(" and closes["unit"]):
        both_round = bracket == "(" and closes["bracket"] == ")"
        if both_round and (first == "0" or int(first) >= int(second)) and match["sign"] is None:
            return _FALLING if second != "0" else 0  # "(45,0)"
        return _LIST_OR_DECIMAL if both_round or closes["unit"] or first == "0" else _LIST
    if interval:
        return _LIST_OR_DECIMAL
    following = _LIST_GOES_ON.match(text, end)
    if following is None or not _is_ascending(body) or int(second) >= int(following[1]):
        return 0
    return 0 if _BETWEEN.search(text, max(0, start - 24), start) else _ENUMERATED


def _list_kind_in(match: re.Match[str], decimal: str | None) -> int:
    """The same in a text that shows some decimal sign."""
    kind = _list_kind(match)
    return 0 if kind in (_ENUMERATED, _FALLING) and decimal == "," else kind


def _special_kind(match: re.Match[str], decimal: str | None) -> int:
    """What a number is that is read in another way than its characters alone: a list, an amount of money, or 0."""
    return _kind_of_money(match) or (_list_kind_in(match, decimal) if "," in match["body"] else 0)


def _as_list(number: Number, kind: int, decimal: str | None) -> Number:
    """A number with a comma that is a list, or can be one: then none of its readings is certain."""
    fields = number.fields or tuple(part.value for part in _parts_in(number))
    others = number.others if number.fields else (*number.others, *fields)
    sign = decimal if kind == _LIST else ","
    return replace(number, fields=fields, others=others, firm=False, decimal=sign, listed=True)


def is_endless_fraction(number: Number) -> bool:
    """Whether a number is a fraction such as ⅓, which its evidence may have as "a third" or 33 %."""
    return number.text.lstrip(_SIGNS)[:1] in _ENDLESS_FRACTIONS


def count_behind_month(date: Number, text: str) -> Number | None:
    """The count that a date in ``text`` may be instead, as the 12 of "In March 12 patients were enrolled"."""
    year, _, day = date.value if date.kind == "date" else (0, 0, None)
    if year is not None or day is None or not date.text[-1].isdecimal() or _COUNTED.match(text, date.end) is None:
        return None
    digits = str(day)
    return Number(digits, date.end - len(digits), date.end, "number", Decimal(day))


def has_small_number_words(text: str) -> bool:
    """Whether a text has one of the words for 2 to 12 in some of the languages, such as "zwölf"."""
    return _WORDS_TO_TWELVE.search(text) is not None


def has_number_words(text: str) -> bool:
    """Whether a text has numbers in words in some of the languages, such as "zweihundert", "a third" or "thousands"."""
    small = text.lower()
    return any(words.search(small) is not None for words in (_WHOLE_IN_WORDS, _PART_IN_WORDS, _AMOUNTS_IN_WORDS))


def parts_of_list(number: Number) -> list[Number]:
    """The parts of a number that is a list, or can be one, as 1 and 2 for the ``1,2`` of "1,2 and 3"."""
    return _parts_in(number) if number.listed is not False and number.kind in ("number", "percent") else []


def _parts_in(number: Number) -> list[Number]:
    behind = " %" if number.kind == "percent" else ""
    digits = re.match(rf"[{_SIGNS}]?[\d,]+", number.text.translate(_HALF_WIDTH)).group()
    values = [(part, Decimal(part.translate(_SUPERSCRIPTS))) for part in digits.split(",") if part.strip(_SIGNS)]
    return [Number(part + behind, 0, 0, number.kind, value) for part, value in values]


def _is_ascending(body: str) -> bool:
    """Whether digits with commas can be a list such as ``13,14``: whole numbers, each larger than the one before."""
    fields = list(map(int, body.split(","))) if _WHOLE_FIELDS.fullmatch(body) else []
    return bool(fields) and all(one < other for one, other in zip(fields, fields[1:], strict=False))


def _as_written(number: Number, text: str) -> Number:
    """A number as a text has it, with the sign that stands in front of its currency."""
    start = _start_of(number.start, text)
    return replace(number, start=start, text=text[start : number.end])


def _start_of(place: int, text: str) -> int:
    """Where a number starts that ``_plain`` has at a place: there, or at the sign in front of its currency."""
    if (
        text[place] in CURRENCIES
        or text[place].isspace()
        or _SIGN_AND_CODE.fullmatch(text, max(0, place - 3), place + 1)
    ):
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
    shift = 3 if number.mark == THOUSANDS else OPEN_SCALES.get(number.mark.casefold())
    if shift is None:
        return number
    return replace(_times(number, shift), mark="")


# A scale that a text names for the numbers of a table: "Revenue ($m)", "in thousands", "Mio. €", "TEUR", "百万円". A word needs
# "in", a bracket or a currency beside it, and a letter a currency. "A million dollars", "in T cells" and "Class B $5" name none.
_SCALES_OF_TABLES = {
    **SCALE_WORDS, "thousands": 3, "billions": 9, "trillions": 12, "тысячах": 3, "миллионах": 6, "миллиардах": 9,
}  # fmt: skip
_SHORT_SCALES = ("тыс", "млн", "млрд", "трлн", "tsd", "mio", "mln", "mrd", "bn", "bln")
_A_CURRENCY = rf"(?:[{CURRENCIES}]|(?:{CURRENCY_CODES}|{_CURRENCY_WORDS})\b)"
_NAMED_SCALE = re.compile(
    rf"(?:\b(?:in|en|в)\s|[(\[/]\s?|[{CURRENCIES}],?\s?|\b(?:{CURRENCY_CODES}),?\s)(?P<word>{_any_of(_SCALES_OF_TABLES)})(?!\w)"
    rf"|\b(?<!\d[\s‐‑-])(?P<beside>{_any_of(_SHORT_SCALES)}|(?<!\w\s)(?:{_any_of(_SCALES_OF_TABLES)}))"
    rf"\.?\s?(?:(?:of|de)\s|d['’])?{_A_CURRENCY}"
    rf"|(?:[{CURRENCIES}]|\b(?:{CURRENCY_CODES}))\s?(?P<letter>k|mn|m|bn|b|tn|t)(?!\w)"
    rf"|\b(?<!\d\s)(?P<front>k|mn|m|bn|b)(?:[{CURRENCIES}]|\s[{CURRENCIES}](?!\s?\d))"
    rf"|(?P<thousands>\b(?<!\d\s)T\s?(?:€|EUR\b|CHF\b)|(?<!\d)[{CURRENCIES}'’(]\s?000s?\b|\bin\s000s?\b"
    rf"|\ben\s(?:miles|milliers)\b|\b(?<!\w\s)(?:miles|milliers)\s(?:de\s|d['’]){_A_CURRENCY})"
    rf"|(?<![\d{_LARGE_SIGNS}])(?P<sign>[{_LARGE_SIGNS}]+)(?=[円圓圆元人])",
    re.IGNORECASE,
)


# A text without any of these names no scale, which is seen faster than by looking for one.
_OF_SCALES = (
    *("thous", "mill", "bill", "trill", "tausend", "tsd", "mio", "mln", "mrd", "bln", "bn", "mil", "mille", "тыс", "мил", "млн", "млрд", "трил", "трлн"),
    *(f"{before}000" for before in " ('’" + CURRENCIES), *_LARGE_SIGNS,
)  # fmt: skip


def _scales_named(text: str) -> frozenset[int]:
    """The scales, as powers of ten, that a text names for its numbers without one."""
    found = set()
    small = text.lower()
    if not any(part in small for part in _OF_SCALES) and _NEAR_CURRENCY.search(text) is None:
        return frozenset()
    for match in _NAMED_SCALE.finditer(text):
        name = (match[match.lastgroup or 0]).casefold()
        found.add(3 if match["thousands"] else _SCALES_OF_TABLES.get(name) or OPEN_SCALES.get(name))
    return frozenset(found - {None})


# "7.784.157 TEUR" and "T€ 68.982".
_THOUSANDS_OF_EUROS = r"(?:T\s?€|T\s?EUR|[kK]€|KEUR|TCHF|TUSD)"
_THOUSANDS_BEHIND, _THOUSANDS_BEFORE, _THOUSANDS_NAMED = (
    re.compile(rf"\s?{_THOUSANDS_OF_EUROS}(?!\w)"),
    re.compile(rf"(?<!\w){_THOUSANDS_OF_EUROS}\s?\Z"),
    re.compile(rf"(?<![^\W\d_]){_THOUSANDS_OF_EUROS}(?!\w)"),
)


def _in_thousands(number: Number, text: str) -> Number | None:
    """An amount that ``text`` gives in thousands of euros, in full."""
    if number.kind != "number" or number.bare:
        return None
    behind = _THOUSANDS_BEHIND.match(text, number.end)
    if behind is None and _THOUSANDS_BEFORE.search(text, max(0, number.start - 7), number.start) is None:
        return None
    return replace(_times(number, 3), mark="")


def _times(number: Number, shift: int) -> Number:
    """A number of a table that counts in thousands or more, in full."""
    swapped = number.swapped and (number.swapped[0].scaleb(shift, _ARITHMETIC), number.swapped[1] - shift)
    value = number.value.scaleb(shift, _ARITHMETIC)
    return replace(number, value=value, places=number.places - shift, swapped=swapped)


def _is_in_full(number: Number, digits: int) -> bool:
    """Whether a number is one of thousands or millions in digits, 412,300,000, that a table may have without its zeros.

    ``digits`` says how many it has in front of them at least.
    """
    if number.kind != "number" or number.mark or number.places or not number.firm:
        return False
    written = str(int(number.value.copy_abs()))
    return written.endswith("000") and len(written.rstrip("0")) >= digits


def with_letter(number: Number) -> Number:
    """An amount of money such as ``$50M`` as it is written: 50, with a letter that is perhaps no scale."""
    letter = None if number.mark or not number.bare else _LAST_LETTERS.search(number.text)
    if letter is None or letter[1].casefold() not in _MONEY_SCALES:
        return number
    shift = OPEN_SCALES[letter[1].casefold()]
    return replace(
        number,
        text=number.text[: letter.start()],
        end=number.start + letter.start(),
        value=number.value.scaleb(-shift, _ARITHMETIC),
        others=(number.value,),
        places=number.places + shift,
        mark=letter[1] if letter[1].casefold() in ("m", "b", "t") else letter[1].casefold(),
        bare=(),
        swapped=None,
    )


def turned(number: Number) -> Number:
    """The number with the other sign, as a loss of 3 is written for -3."""
    text = number.text.lstrip(f"{_SIGNS}＋－")
    if number.text[0] in f"+＋{text[0]}":
        text = f"-{text}"
    others, fields, bare = (
        tuple(other.copy_negate() for other in readings) for readings in (number.others, number.fields, number.bare)
    )
    swapped = number.swapped and (number.swapped[0].copy_negate(), number.swapped[1])
    value = number.value.copy_negate()
    return replace(number, text=text, value=value, others=others, swapped=swapped, fields=fields, bare=bare)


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
    text = number.text.translate(_HALF_WIDTH)
    if _COMPOSED.match(text.lstrip(_SIGNS)) or any(sign in _FRACTION_VALUES for sign in text):
        return digits_of(format(number.value.copy_abs(), "f"))
    body = _BODY.match(text)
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


def _without_moments(text: str) -> tuple[str, list[Number], list[Number]]:
    """The text with blanks for its labels, dates, times and composed numbers, and those dates and times in order, and
    those numbers."""
    bare = _without_labels(text)
    found = _moments_of(bare, text)
    clean = _with_blanks(bare, found)
    composed: list[Number] = []
    for pattern in (*([_MIXED] if "/" in clean else []), *([] if clean.isascii() else [_COMPOSED])):
        more = [one for match in pattern.finditer(clean) if (one := _composed(match)) is not None]
        clean = _with_blanks(clean, more)  # none overlaps with one that was read before
        composed += more
    return clean, found, sorted(composed, key=lambda number: number.start)


def _composed(match: re.Match[str]) -> Number | None:
    """The number that "3万5000" or "3 ½" is, or nothing where the parts are not those of one number."""
    text, start, end = match.string, match.start(), match.end()
    if text[end - 1] in _FRACTION_VALUES:
        whole, part = Decimal(match.group()[:-2]), _FRACTION_VALUES[text[end - 1]]
        value, others, firm = _ARITHMETIC.add(whole, part), (whole, part), False  # "3 ½-inch screws" are three
    elif "/" in match.group():
        whole, over, under = map(Decimal, re.findall(r"\d+", match.group()))
        part = _ARITHMETIC.divide(over, under).quantize(Decimal("1e-28"), context=_ARITHMETIC).normalize(_ARITHMETIC)
        value, others, firm = _ARITHMETIC.add(whole, part), (whole, part, over, under), False
    else:
        value, others, firm, most = Decimal(0), (), True, Decimal("Infinity")
        for digits, scale in _PART_OF_COMPOSED.findall(match.group()):
            reading = _reading(digits, ".")
            if reading is None or reading[2] or not reading[0] or (not scale and len(digits) == 1):
                return None
            size = Decimal(1).scaleb(OPEN_SCALES[scale] if scale else 0, _ARITHMETIC)
            amount = _ARITHMETIC.multiply(reading[0], size)
            if amount >= most:
                return None
            value, most = _ARITHMETIC.add(value, amount), size
    if _SIGN_BEFORE.search(text, max(0, start - 2), start) is not None:
        start -= 1
        if text[start] != "+":
            value, others = value.copy_negate(), tuple(other.copy_negate() for other in others)
    places = max(0, -value.as_tuple().exponent)
    measure = _MEASURE.match(text, end)
    unit = None if measure is None else _unit_of(measure[1])
    return Number(text[start:end], start, end, "number", value, others, places, firm, unit=unit)


def _unit_behind(match: re.Match[str]) -> tuple[str, Decimal] | None:
    """What the unit behind a number measures, and its size. A letter such as the m in "5 m" is one too."""
    scale = match["unit"] is None or match["unit"].strip(_BEFORE_UNIT).casefold() in SCALE_WORDS
    if not scale and (
        _AFTER_CURRENCY.search(match.string, max(0, match.start() - 5), match.start()) is not None
        or _CURRENCY_BEHIND.match(match.string, match.end()) is not None
    ):
        return None  # "$5 m", "5 m euros"
    measure = _MEASURE.match(match.string, match.end() if scale else match.start("unit"))
    return None if measure is None else _unit_of(measure[1])


@functools.lru_cache(maxsize=1024)
def _unit_of(written: str) -> tuple[str, Decimal]:
    row = _UNITS_BY_SIGN.get(written) or next(
        row for row in _UNIT_TABLE if row[3] and re.fullmatch(row[3], written, re.IGNORECASE) is not None
    )
    return row[0], Decimal(row[1])


@functools.lru_cache(maxsize=64)
def _before_unit(kind: str, size: Decimal) -> re.Pattern[str]:
    """The last sign of a number, perhaps with a scale word or the rest of a range behind it, in front of a unit."""
    index = _SIZES[kind].index(size)
    row = [row for row in _UNIT_TABLE if row[0] == kind.removesuffix(" by 1024")][index]
    unit = rf"(?:{'|'.join(filter(None, (_any_of(map(re.escape, row[2].split())), _with_capitals(row[3]))))})"
    return re.compile(
        rf"[\d{_FRACTIONS}⁰¹²³⁴⁵⁶⁷⁸⁹](?![\d{_FRACTIONS}⁰¹²³⁴⁵⁶⁷⁸⁹])"
        rf"(?=[\s-]?{unit}|\s[^\W\d_]{{2,12}}\.?\s{unit}|{_RANGE}\d[\d.,]*[\s-]?{unit}|(?:{_BY}\d[\d.,]*){{1,2}}[\s-]?{unit})"
    )


def _number_before(text: str, start: int, hit: re.Match[str]) -> re.Match[str] | None:
    """The number whose last sign is a hit. It starts at ``start`` or later."""
    for pattern in (_NUMBERS[2], _NUMBERS[0]) if hit.group() in _FRACTION_VALUES else _NUMBERS[:2]:
        for match in pattern.finditer(text, start, hit.end() + 24):
            if match.end() >= hit.end():
                if match.start() <= hit.start():
                    return match
                break
    return None


# Where a number starts, the times that it may be, and how many seconds the length of time is that it is a part of.
_PerhapsTime = tuple[int, tuple[_Time, ...], Decimal | int | None]


def _perhaps_times(text: str) -> Iterator[_PerhapsTime]:
    """Where the numbers of a text without its times start that may be one, the times, and for a length of time how many
    seconds it is."""
    for pattern, read in _WAYS_TO_WRITE_A_TIME:
        for match in pattern.finditer(text):
            yield from read(match)


def _length_of_time(match: re.Match[str]) -> Iterator[_PerhapsTime]:
    first = int(match["first"])
    if match["hours"] is None:
        yield from _minutes_and_seconds(match)
        return
    minute, second = int(match["minute"] or 0), _seconds_in(match["second"] or "0")
    if minute > 59 or second > 59:
        return
    # "1 h 30" is 90 minutes, and "8 Uhr 30" is no length of time.
    timed = match["minutes"] or (match["minute"] and len(match["minute"]) == 2 and match["hours"][1:] != "hr")
    seconds = _in_seconds(first, minute, second) if timed else None
    times: tuple[_Time, ...] = ()
    if first <= 24:
        time = first, minute, second if match["second"] else None
        times = (time, *_other_half(time, match["first"]))
        if match["minute"] and not match["minutes"]:  # "8 h 30 Gäste"
            times += tuple((hour, 0, None) for hour, _, _ in times)
    for part in ("first", "minute", "second"):
        if match[part] is not None and (times or seconds):
            yield match.start(part), times, seconds


def _minutes_and_seconds(match: re.Match[str], *, timed: bool = True) -> Iterator[_PerhapsTime]:
    """ "3 min 45 s" can be written 3:45, and so can "3-45"."""
    first, second = int(match["first"]), _seconds_in(match["only_second"])
    if second >= 60:
        return
    times: tuple[_Time, ...] = _colon_times(first, second)
    if not timed:
        times = times[:1] if first <= 24 else ()
    for part in ("first", "only_second") if times else ():
        yield match.start(part), times, _in_seconds(0, first, second) if timed else None


def _is_of_several(match: re.Match[str]) -> bool:
    """Whether a time or length of time is written with more than one number."""
    return any(match[name] is not None for name in ("minute", "only_second") if name in match.re.groupindex)


def _two_numbers(match: re.Match[str]) -> Iterator[_PerhapsTime]:
    return _minutes_and_seconds(match, timed=False)


def _seconds_in(digits: str) -> Decimal | int:
    return int(digits) if digits.isdecimal() else Decimal(_in_ascii(digits).replace(",", "."))


def _in_seconds(hours: int, minutes: int, seconds: Decimal | int | None) -> Decimal | int:
    whole = hours * 3600 + minutes * 60
    return _ARITHMETIC.add(whole, seconds) if isinstance(seconds, Decimal) else whole + (seconds or 0)


def _colon_times(first: int, second: Decimal | int) -> tuple[_Time, ...]:
    """What "3:45" and "3:45.6" are if they are minutes and seconds: that, and the same digits as a time of the day."""
    whole = int(second)
    as_minutes = first // 60, first % 60, second
    part = None if second == whole else _ARITHMETIC.subtract(second, whole)
    return ((first, whole, part), as_minutes) if first <= 24 else (as_minutes,)


def _digits_of_a_time(match: re.Match[str]) -> Iterator[_PerhapsTime]:
    digits = _CLOCK_DIGITS.findall(match.group())
    if len(digits[0]) == 4:
        digits = [digits[0][:2], digits[0][2:]]
    hour, minute = int(digits[0]), int(digits[1]) if len(digits) > 1 else 0
    if hour <= 24 and minute < 60:
        yield (
            match.start(),
            _with_period((hour, minute, None), digits[0], _period(match.string, match.start(), match.end())),
            None,
        )


_WAYS_TO_WRITE_A_TIME = (
    (_LENGTH_OF_TIME, _length_of_time),
    (_DIGITS_OF_A_TIME, _digits_of_a_time),
    (_TWO_NUMBERS, _two_numbers),
)


def _other_half(time: _Time, hour: str) -> tuple[_Time, ...]:
    """The same time in the other half of the day, where the hour as it is written does not say which."""
    if time[0] == 24:
        return ((0, *time[1:]),)
    if not 1 <= time[0] <= 12 or time[2] is not None or (len(hour) == 2 and not int(hour[0])):
        return ()
    return (((time[0] + 12) % 24, *time[1:]),)


def _with_blanks(text: str, moments: list[Number]) -> str:
    parts, at = [], 0
    for moment in moments:
        parts += [text[at : moment.start], " " * (moment.end - moment.start)]
        at = moment.end
    return "".join(parts) + text[at:] if parts else text


def _moments_of(text: str, written: str) -> list[Number]:
    """The dates and times of a text without its labels. ``written`` is the same text with them."""
    found = [moment for match in _CLOCK.finditer(text) if (moment := _clock(match)) is not None]
    if worded := _worded_clocks(text):
        found = _together(found, worded)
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


def _together(found: list[Number], more: list[Number]) -> list[Number]:
    """Some dates and times and those of the others that do not overlap with one of them, in order."""
    starts, kept, end = [moment.start for moment in found], [], 0
    for moment in sorted(more, key=lambda number: number.start):
        after = bisect.bisect_left(starts, moment.end)
        if moment.start >= end and (after == 0 or found[after - 1].end <= moment.start):
            kept.append(moment)
            end = moment.end
    return sorted([*found, *kept], key=lambda number: number.start)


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
    first, sign, second, third, minute, seconds, fraction, half = match.groups()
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
        if half == "a" and not 1 <= hour <= 12 and text[end - 3 : end] == " am" and _GERMAN_BEHIND.match(text, end):
            half, end = None, end - 3  # "13:15 am Montag"
        if fraction and not half:  # "1:40.91"
            if hour > 59 or int(minute) > 59:
                return None
            times = _colon_times(hour, _seconds_in(f"{minute}.{fraction}"))[::-1]
            return Number(match.group(), start, end, "time", times[0], times[1:])
        if hour > 24 or int(minute) > 59 or int(seconds or 0) > 60 or (half and not 1 <= hour <= 12):
            return None
        time = hour, int(minute), None if seconds is None else int(seconds)
        times = _with_period(time, first, half.lower() if half else _period(text, start, end))
        return Number(text[start:end], start, end, "time", times[0], times[1:])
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
        if year >= _LATE_YEAR:  # 12.03.58 is hardly in 2058
            both = Number(match.group(), start, end, "date", (year, int(second), int(first)))
            later = both.value if 1 <= int(second) <= 12 and 1 <= int(first) <= 31 else None
            return later and replace(both, others=((year - 100, *later[1:]),))
    else:
        return None
    dates = [(year, month, day) for month, day in pairs if 1 <= month <= 12 and 1 <= day <= 31]
    return Number(match.group(), start, end, "date", dates[0], tuple(dates[1:])) if dates else None


def _period(text: str, start: int, end: int) -> str | None:
    """The part of the day that words beside a time name, as in "午後2時" and "8 Uhr abends"."""
    found = _PERIOD_BEHIND.match(text, end)
    if found is None and not text.isascii():
        found = _PERIOD_BEFORE.search(text, max(0, start - 4), start)
    return None if found is None else found.lastgroup


def _with_period(time: _Time, digits: str, period: str | None) -> tuple[_Time, ...]:
    """A time in a part of the day, or in ``a`` or ``p`` for a.m. and p.m., and then the others that it may be."""
    hour, rest = time[0], time[1:]
    if hour > 12 or period is None:
        return time, *_other_half(time, digits)
    early, late = hour % 12, hour % 12 + 12
    if period == "a" or (period == "morning" and hour < 12):
        hours = (early,)
    elif period == "p" or (period == "afternoon" and hour < 12) or (period == "evening" and 3 <= hour < 12):
        hours = (late,)
    elif period == "night" and hour in (0, 12):
        hours = (0,)
    elif period == "night":  # "2 at night", "10 at night"
        hours = (early, late) if hour < 6 else (late,)
    elif period == "noon":
        hours = (hour,) if hour >= 10 else (late, early)
    else:  # "12 in the morning", "12 in the afternoon", "12 in the evening", "1 in the evening"
        hours = (early, late) if period == "morning" or (period == "evening" and hour in (0, 12)) else (late, early)
    return tuple((hour, *rest) for hour in hours)


def _worded_clocks(text: str) -> list[Number]:
    """The times that a word shows and, in front of one, the one that shares that word, as in "8 bis 18 Uhr"."""
    found: list[Number] = []
    known: dict[tuple[str, str | None], tuple[_Time, ...]] = {}
    for match in _WORDED_CLOCK.finditer(text):
        written, start, end = match.group(), match.start(), match.end()
        if written.endswith(" am") and not (
            _ENGLISH_BEFORE.search(text, max(0, start - 9), start) or _ENGLISH_BEHIND.match(text, end)
        ):
            continue
        if match["of_las"] is not None and _LAS.search(text, max(0, start - 5), start) is None:
            continue
        period = match["half"].lower() if match["half"] else _period(text, start, end)
        if (written, period) not in known:
            known[written, period] = _worded_clock(match, period)
        times = known[written, period]
        first = None if match["sign"] else _FIRST_HOUR.search(text, max(0, start - 16), start)
        counted = written.isdecimal() and (
            _DAYS_OR_NIGHTS.match(text, end)
            or (first is None and _BEFORE_HOUR.search(text, max(0, start - 8), start) is None)
        )
        if not times or counted:  # "7 in the evening" can be so many
            continue
        if first is not None and match["joined"] is None:
            found += _sharing_hour(first, period, times[0])
        found.append(Number(written, start, end, "time", times[0], times[1:]))
    return found


def _worded_clock(match: re.Match[str], period: str | None) -> tuple[_Time, ...]:
    """The time that a match is and the others that it can be, or none if it is no time."""
    digits, half = _CLOCK_DIGITS.match(match.group()).group(), match["half"]
    if match["hundreds"] is not None:
        if digits[0] != "0":
            return ()  # "1430 hours" can be so many
        digits, minute = digits[:2], digits[2:]
    else:
        names = "minute", "joined", "behind", "signed", "minutes"
        ways = [way for name in names if (way := match[name]) is not None]
        if len(ways) > 1:
            return ()
        minute = ways[0] if ways else "30" if match["and_half"] else "0"
    hour, minute = int(digits), int(minute)
    if hour > 24 or minute > 59 or (half and not 1 <= hour <= 12):
        return ()
    if match["sign"] in ("点", "點") and not (period or match["signed"] or match["and_half"] or match["even"]):
        return ()  # points of a score
    return _with_period((hour, minute, match["second"] and int(match["second"])), digits, period)


def _sharing_hour(first: re.Match[str], period: str | None, time: _Time) -> list[Number]:
    """The first time of two that share a word."""
    if int(first[1]) > 24 or int(first[2] or 0) > 59:
        return []
    early = int(first[1]), int(first[2] or 0), None
    others = _other_half(early, first[1])
    if period and others:  # "10 to 6 p.m." starts in the morning, "7 to 9 p.m." mostly not
        morning, evening = sorted((early, *others))
        in_the_morning = period in ("a", "morning") or evening > time
        early, others = (morning, (evening,)) if in_the_morning else (evening, (morning,))
    start, end = first.start(), first.end(2) if first[2] else first.end(1)
    return [Number(first.string[start:end], start, end, "time", early, others)]


def _cjk_date(match: re.Match[str]) -> Number | None:
    year, month, day = (None if part is None else int(part) for part in match.groups())
    if (year is None and day is None) or not 1 <= (month or 0) <= 12 or (day is not None and not 1 <= day <= 31):
        return None
    return Number(match.group(), match.start(), match.end(), "date", (year, month, day))


def _named_date(text: str, name: re.Match[str], earliest: int, latest: int) -> Number | None:
    """The date around the name of a month, between two places: with a day before or after it, or with only a year."""
    start, end, written, day, year = name.start(), name.end(), name.group(), None, None
    month = written.rstrip(".")
    ended = written[-1] == "." and written[:-1] not in _SHORT_MONTHS
    if start < earliest or end > latest or text[start - 1 : start].isalnum() or text[start - 1 : start] == "_":
        return None
    before = _DAY_BEFORE.search(text, max(earliest, start - 12), start)
    if before and 1 <= int(before[1]) <= 31:
        start, day = before.start(), int(before[1])
    elif not ended and month in _ENGLISH_MONTHS:
        after = _DAY_AFTER.match(text, end, latest)
        if after and 1 <= int(after[1]) <= 31 and _GERMAN_IN.search(text, max(0, start - 4), start) is None:
            end, day = after.end(), int(after[1])
    if ended:
        end -= 1
    elif (match := _YEAR_AFTER.match(text, end, latest)) is not None:
        end, year = match.end(), int(match[1])
    if start < name.start() and before and before[2]:  # a day with a point
        if month not in _GERMAN_MONTHS and (year is None or month not in _SHARED_MONTHS):
            start, day = name.start(), None  # the point ends a sentence
    if day is None and year is None:
        return None
    firm = day is not None or not written.startswith("Mars")  # "NASA's Mars 2020"
    return Number(text[start:end], start, end, "date", (year, _MONTH_NUMBERS[month.lower()], day), firm=firm)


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


def _reading(body: str, decimal: str | None) -> tuple[Decimal, list[Decimal], int, list[Decimal]] | None:
    """What digits with separators are: their value, other values they can have, their decimals, and which of the other
    values are those of a list.

    ``None`` for digits that are no number, such as ``3.14.7``, or too many for the arithmetic.
    """
    if body in _FRACTION_VALUES:
        return _FRACTION_VALUES[body], [], -_FRACTION_VALUES[body].as_tuple().exponent, []
    bare = body.translate(_NO_GROUPS).replace("\u066b", ",")
    if _PERHAPS_POINT in bare:
        parts = bare.split(_PERHAPS_POINT)
        if not all(map(str.isdecimal, parts)) or len(bare) - 1 > _MAX_DIGITS:
            return None
        return Decimal(".".join(parts)), [Decimal(part) for part in parts], len(parts[1]), []
    marks = [character for character in bare if character in ".,"]
    if len(bare) - len(marks) > _MAX_DIGITS:
        return None
    pieces = [Decimal(piece) for piece in body.split(" ") if piece.isdigit()] if " " in body else []
    if not marks:
        return Decimal(bare), pieces, 0, []
    last = max(bare.rfind("."), bare.rfind(","))
    if len(set(marks)) == 2:
        whole, fraction = bare[:last], bare[last + 1 :]
        if bare.count(bare[last]) > 1 or _GROUPS.fullmatch(whole) is None:
            return None
        return Decimal(f"{whole.replace('.', '').replace(',', '')}.{fraction}"), [], len(fraction), []
    parts = bare.split(marks[0])
    grouped = 1 <= len(parts[0]) <= 3 and parts[0][:1] != "0" and all(len(part) == 3 for part in parts[1:])
    if len(parts) > 2:
        # Three fields or more with commas can also be a list.
        fields = [Decimal(part) for part in parts] if marks[0] == "," else []
        return (Decimal("".join(parts)), fields, 0, fields) if grouped else None
    fraction = Decimal(f"{parts[0] or 0}.{parts[1]}")
    if not grouped or bare != body:
        fields = [Decimal(part) for part in parts if part] if marks[0] == "," else []
        return fraction, pieces + fields, len(parts[1]), fields
    whole = Decimal("".join(parts))
    if decimal is not None:
        return (fraction, [], 3, []) if marks[0] == decimal else (whole, [], 0, [])
    return (fraction, [whole], 3, []) if marks[0] == "." else (whole, [fraction], 0, [])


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


def _by_two(row: str) -> tuple[Decimal, ...]:
    """The number that a row such as "12,50,000" can be, which each of its fields then stands for."""
    return () if _BY_TWO.fullmatch(row) is None else (Decimal(row.replace(",", "")),)


def _kind_of_money(match: re.Match[str]) -> int:
    """Whether the letter behind a number is its scale, because a currency stands beside it: "$4.9m". In "850 T€" it mostly
    stands for a thousand."""
    text, unit = match.string, match["unit"]
    if unit is None or unit.strip().casefold() not in _MONEY_SCALES or match["power"] or match["exponent"]:
        return 0
    if "\n" in unit or (unit[0].isspace() and _PER_UNIT.match(text, match.end())):
        return 0
    start = match.start("body")
    if _AFTER_CURRENCY.search(text, max(0, start - 5), start) is not None:
        return _AMOUNT_OF_MONEY
    if _CURRENCY_OF_SCALE.match(text, match.end()) is None:
        return 0
    thousands = unit.strip() == "T" and _OF_THOUSANDS.match(text, match.end()) is not None
    return _THOUSANDS_OF_MONEY if thousands else _AMOUNT_OF_MONEY


def _numbers_of(match: re.Match[str], decimal: str | None, row: bool, *, money: int = 0) -> list[Number]:
    """The number a match holds, the numbers of a row such as ``10,20,30``, or none if its digits are a name.

    ``money`` says whether the letter behind it is a scale, as ``_kind_of_money`` does.
    """
    body, sign = match["body"], match["sign"] or ""
    reading = None if row else _reading(body, decimal)
    if reading is None:
        found, start, others = [], match.start("body") - len(sign), _by_two(body)
        for field in (sign + body).split(",") if "," in body else ():
            single = _reading(field.lstrip(_SIGNS), ".") if field else None
            if single is not None:
                value = single[0].copy_negate() if field[0] in "-−–" else single[0]
                found.append(
                    Number(
                        field,
                        start,
                        start + len(field),
                        "number",
                        value,
                        (*single[1], *others),
                        single[2],
                        decimal=decimal,
                    )
                )
            start += len(field) + 1
        return found
    value, others, places, fields = reading
    bare: list[Decimal] = []
    swapped = _swapped(body, decimal)
    end, mark, kind, shift = match.end("body"), "", "number", int((match["exponent"] or "0").translate(_SUPERSCRIPTS))
    if shift:
        value, places = value.scaleb(shift, _ARITHMETIC), places - shift
        others, fields = ([other.scaleb(shift, _ARITHMETIC) for other in readings] for readings in (others, fields))
        swapped = swapped and (swapped[0].scaleb(shift, _ARITHMETIC), swapped[1] - shift)
        shift = 0
    written = (match["unit"] or "").strip(_BEFORE_UNIT)
    unit = written.casefold()
    if match["exponent"]:
        end = match.end("exponent")
    if match["power"]:
        mark, end = match["power"], match.end("power")
        if mark in _DECIMAL_FRACTIONS:
            value, mark = _ARITHMETIC.add(value, _DECIMAL_FRACTIONS[mark]), ""
            others, fields, swapped, places = [], [], None, -value.as_tuple().exponent
        elif mark in _FRACTIONS:
            others = [*others, _ARITHMETIC.add(value, _ENDLESS_FRACTIONS[mark])]
        else:
            power = int(mark.strip("^{}").translate(_SUPERSCRIPTS))
            mark, others = f"^{power}", [*others, _ARITHMETIC.power(value, power)]
    if unit in POINT_WORDS:
        kind, end = "points", match.end()
    elif unit in PERCENT_WORDS or unit in (*PERCENT_SIGNS, "‰", *_PER_MILLE_WORDS):
        kind, end, shift = "percent", match.end(), shift - (unit == "‰" or unit in _PER_MILLE_WORDS)
    elif unit in BASIS_POINTS:
        kind, end, shift, others = "points", match.end(), shift - 2, [*others, value]
    elif money == _THOUSANDS_OF_MONEY:
        mark = THOUSANDS
        others = [*others, *(one.scaleb(scale, _ARITHMETIC) for one in (value, *others) for scale in (3, OPEN_SCALES[unit]))]
    elif unit in SCALE_WORDS or money:
        shift = shift + (OPEN_SCALES[unit] if money else SCALE_WORDS[unit])
        end, bare = match.end(), [*others, value]
        others = [*(other.scaleb(shift, _ARITHMETIC) for other in others if other not in fields), *bare]
        if written == "Billion":  # 10**12 in German, and with a capital in an English title 10**9
            others.insert(0, value.scaleb(12, _ARITHMETIC))
    elif unit in OPEN_SCALES:
        mark += written if unit in ("m", "b", "t") else unit.translate(_SIMPLIFIED)  # "5 m" is not "5M"
        others = [*others, value.scaleb(OPEN_SCALES[unit], _ARITHMETIC)]
    value, places = value.scaleb(shift, _ARITHMETIC), places - shift
    if swapped is not None:
        swapped = swapped[0].scaleb(shift, _ARITHMETIC), swapped[1] - shift
    if sign and sign != "+":
        value = value.copy_negate()
        others, fields, bare = ([other.copy_negate() for other in readings] for readings in (others, fields, bare))
        swapped = swapped and (swapped[0].copy_negate(), swapped[1])
    open_ones = tuple(other for other in others if other.is_finite())
    start = match.start("body") - len(sign)
    written = match.string[start:end]
    firm = " " not in body
    lists = tuple(fields), tuple(bare)
    return [Number(written, start, end, kind, value, open_ones, places, firm, mark, swapped, *lists, decimal=decimal)]


# --------------------------------------------------------------------------- comparing


def rounds_to(exact: Decimal, short: Decimal, places: int, *, whole_zeros: bool = True) -> bool:
    """Whether ``short``, written with ``places`` decimals, is another number than ``exact`` but ``exact`` rounded.

    Half up and half even both count. ``places`` is negative for a number of millions. A number that is written as a
    whole one from 100 and ends in zeros, as "850" and "850 million", also counts when it is ``exact`` rounded to those
    zeros and at most 5 % away, unless ``whole_zeros`` is false.
    """
    if exact == short or not exact or (short and abs(exact.adjusted() - short.adjusted()) > 1):
        return False
    if _rounded(exact, short, places):
        return True
    if not whole_zeros or (whole := _written_whole(short, places)) < 100:
        return False
    digits = str(whole)
    zeros = len(digits) - len(digits.rstrip("0"))
    away = _ARITHMETIC.multiply(_ARITHMETIC.subtract(exact, short).copy_abs(), 20)
    return zeros > 0 and away <= exact.copy_abs() and _rounded(exact, short, places - zeros)


def _written_whole(number: Decimal, places: int) -> int:
    """The whole number that a number is written with: 850 for 850 million, which has -6 ``places``.

    It is 0 for one with decimals, as 2.50 million, which has -4.
    """
    return 0 if places > 0 or places % 3 else int(number.copy_abs().scaleb(places, _ARITHMETIC))


def _rounded(exact: Decimal, short: Decimal, places: int) -> bool:
    step = Decimal((0, (1,), -places))
    return any(exact.quantize(step, mode, _ARITHMETIC) == short for mode in (ROUND_HALF_UP, ROUND_HALF_EVEN))


def compare_numbers(wanted: Number, seen: Number) -> str | None:
    """How a number of a claim relates to one of its evidence: ``same``, ``rounded``, ``unclear`` or ``None``.

    Only the evidence can hold a list: 8,6 in a claim is not 8 and 6.
    """
    if _is_length_of(wanted, seen) or _is_length_of(seen, wanted):
        return SAME
    found = _compare_readings(wanted, seen)
    if found is None and "date" not in (wanted.kind, seen.kind):
        if _may_be_one_time(wanted, seen) or _may_be_one_amount(wanted, seen):
            return UNCLEAR
    return found


def _compare_readings(wanted: Number, seen: Number) -> str | None:
    if wanted.kind == "date":
        return _compare_dates(wanted, seen) if seen.kind == "date" else None
    if wanted.kind == "time":
        return SAME if seen.kind == "time" and _is_time(wanted.value, seen.value) else None
    if seen.kind == "date":
        if wanted.kind != "number":
            return None
        if seen.value[0] == wanted.value:
            return UNCLEAR if wanted.mark or _is_short_year(seen) else SAME  # "2020 m" is no year
        if _is_short_year(seen) and _is_year(wanted.text) and int(wanted.value) % 100 == seen.value[0] % 100:
            return UNCLEAR  # 12.03.58 can be in 1958
        return UNCLEAR if any(wanted.value == reading[2] for reading in (seen.value, *seen.others)) else None
    if seen.kind == "time":
        return None
    if _way_of(wanted) == _way_of(seen):
        return SAME  # even if the rest of one text shows another decimal sign than that of the other
    mine = {value.copy_abs() for value in _readings(wanted) if not (seen.bare and value in wanted.bare)}
    theirs = {value.copy_abs() for value in (seen.value, *seen.others) if not (wanted.bare and value in seen.bare)}
    if wanted.firm and seen.firm and wanted.kind == seen.kind:
        # "1.5 M" and "1.5 B" are read as 1.5 and are not the same.
        # 1.500 is not certainly 1.5, on either side.
        shown = not _is_open_point(seen) and (not _is_open_point(wanted) or seen.decimal == ".")
        shown = shown or (wanted.swapped is not None and wanted.swapped == seen.swapped)
        alike = SAME if wanted.mark == seen.mark and shown else UNCLEAR
        if wanted.value == seen.value:
            letter = _LETTERS_OF_UNITS.get(wanted.unit) if wanted.unit == seen.unit else None
            named = {wanted.mark, seen.mark} == {"", letter}
            return SAME if named and shown else alike  # "6.87 metres" for "6.87 m"
        if rounds_to(seen.value, wanted.value, wanted.places, whole_zeros=not _has_decimals(wanted, seen.decimal)):
            years = not wanted.mark and _is_year(wanted.text) and _is_year(seen.text)
            exact = years or _says_all_or_nothing(wanted.kind, wanted.value)
            return ROUNDED if alike == SAME and not exact else UNCLEAR
        if (scaled := _by_open_scale(wanted)) is not None and rounds_to(seen.value, scaled.value, scaled.places):
            return UNCLEAR
    if (
        wanted.kind == seen.kind
        and not (wanted.listed or seen.listed)
        and any(
            rounds_to(
                exact.value.copy_abs(),
                short.value.copy_abs(),
                short.places,
                whole_zeros=not _has_decimals(short, seen.decimal),
            )
            for short in (wanted, _as_whole(wanted))
            for exact in (seen, _as_whole(seen))
            if short is not None and exact is not None
        )
    ):
        # "fell by 2.4 %" for -2.41 %, "1200" or "1.200" for "1 249", and 1.500 for 1.498, both thousands.
        return UNCLEAR
    if wanted.kind == seen.kind == "number" and wanted.firm and seen.firm and _rounds_by_letter(wanted, seen):
        return UNCLEAR
    if wanted.kind == seen.kind and wanted.firm and (fraction := _as_fraction(seen)) is not None:
        # "940.3 million" for "940,277 Mio.", and 1.25 kg for "1,249 kg", but not 1.2 or 12 for "12,345"
        if (seen.bare or (seen.unit and _has_fraction(wanted))) and any(rounds_to(fraction, short.value, short.places) for short in (wanted, _as_whole(wanted)) if short is not None):
            return UNCLEAR
    if (unscaled := _unscaled(wanted)) is not None and seen.kind == "number" and seen.firm:
        # "1,3 Millionen" for "zwischen 1,25 und 30 Millionen"
        if seen.text[-1].isdecimal() and not seen.mark and rounds_to(seen.value, unscaled.value, unscaled.places):
            return UNCLEAR
    if wanted.kind == seen.kind and (wanted.listed or seen.listed):
        # What can be a list can be the more exact number, or the rounded one, as well.
        if all(number.firm or _is_perhaps_decimal(number) for number in (wanted, seen)):
            if rounds_to(seen.value, wanted.value, wanted.places):
                return UNCLEAR
    if mine & theirs:
        return UNCLEAR
    if {wanted.kind, seen.kind} == {"percent", "number"}:
        percents, numbers = (mine, theirs) if wanted.kind == "percent" else (theirs, mine)
        if any(number.scaleb(2, _ARITHMETIC) in percents for number in numbers):
            return UNCLEAR
        short = _as_share(wanted)
        if short is not None and seen.firm and rounds_to(seen.value.copy_abs(), short.value.copy_abs(), short.places):
            return UNCLEAR  # "88.2 %" for 0.8823
    return None


def _has_decimals(number: Number, decimal: str | None) -> bool:
    """Whether a number with a scale has decimals, as 2.500 million does, whose zeros say that it is exact.

    Where that is open, the decimal sign tells that the evidence shows.
    """
    if number.swapped is not None:
        return _is_open_point(number) and decimal == "."
    return _unscaled(number) is not None


def _unscaled(number: Number) -> Number | None:
    """A decimal with a scale word as it is written, without that word."""
    if not number.bare or not number.firm or not number.value:
        return None
    value = number.bare[-1]
    places = number.places + number.value.adjusted() - value.adjusted()
    return replace(number, value=value, places=places) if places > 0 else None


def _as_share(number: Number) -> Number | None:
    """A percentage as the number that it is, and a decimal without a unit as a percentage: 88.2 % is 0.882."""
    plain = number.kind == "number" and number.places > 0 and number.unit is None
    if number.listed or not (plain or number.kind == "percent"):
        return None
    kind, shift = ("number", -2) if number.kind == "percent" else ("percent", 2)
    return replace(number, kind=kind, value=number.value.scaleb(shift, _ARITHMETIC), places=number.places - shift)


def _is_perhaps_decimal(number: Number) -> bool:
    """Whether a number is a list that can well be a decimal, also because its text shows a decimal comma elsewhere."""
    return bool(number.listed) and number.decimal == ","


def _is_open_point(number: Number) -> bool:
    """Whether a number is like ``1.500`` in a text that does not show whether that is 1.5 or 1500."""
    return number.swapped is not None and number.places > number.swapped[1]


def _as_whole(number: Number) -> Number | None:
    """A number such as ``1.500`` read as 1500."""
    return replace(number, value=number.swapped[0], places=number.swapped[1]) if _is_open_point(number) else None


def _has_fraction(number: Number) -> bool:
    """Whether a number is written with decimals, also in front of a scale word."""
    return number.places > 0 or _unscaled(number) is not None


def _as_fraction(number: Number) -> Decimal | None:
    """A number such as ``1,250`` read with a decimal comma, in a text that does not show whether it is 1.25 or 1250."""
    return number.swapped[0] if number.firm and number.swapped is not None and not _is_open_point(number) else None


def _by_open_scale(wanted: Number) -> Number | None:
    """A number such as 1.2兆 or 4.9M read with its scale, for its evidence can be more exact, as 1兆2,340億 is."""
    scaled = by_scale(wanted)
    return None if scaled is wanted else scaled


def _is_read_alike(wanted: Number, kind: str) -> bool:
    """Whether a number is compared with those of a text whose letter is left out (``letter``) or a scale (``scaled``)."""
    if wanted.kind != "number" or not wanted.firm:
        return False
    if kind == "scaled":
        return not wanted.mark and wanted.value.adjusted() > 1
    return kind == "letter" and with_letter(wanted) is wanted


def _rounds_by_letter(wanted: Number, seen: Number) -> bool:
    """Whether a number is rounded if letters are read alike in both: "$4.9m" and "4.91m", or "4.9 million" and "4.91M".

    Beside a currency a letter is a scale, and elsewhere it is open. What needs its scale in one of them only is compared
    as it is written, too.
    """
    short, exact = with_letter(wanted), with_letter(seen)
    pairs = [(short, exact)] if (short is wanted) != (exact is seen) else []
    if not wanted.mark and (scaled := _by_open_scale(seen)) is not None:
        pairs.append((wanted, scaled))
    return any(rounds_to(one.value.copy_abs(), other.value.copy_abs(), other.places) for other, one in pairs)


def _readings(wanted: Number) -> list[Decimal]:
    """What a number of a claim can be."""
    return [wanted.value, *(other for other in wanted.others if other not in wanted.fields)]


def _is_time(wanted: _Time, seen: _Time) -> bool:
    """Whether a time is another one. Without seconds it is any second of its minute."""
    return wanted[:2] == seen[:2] and wanted[2] in (None, seen[2])


def _is_length_of(time: Number, part: Number) -> bool:
    """Whether a number is a part of the length of time that is written as in "4h21"."""
    if time.kind != "time" or part.seconds is None or part.kind != "number":
        return False
    hour, minute, _ = time.value
    return part.seconds == hour * 3600 + minute * 60 and _JOINED_TIME.fullmatch(time.text) is not None


def _times_of(number: Number) -> tuple[_Time, ...]:
    return (number.value, *number.others) if number.kind == "time" else number.times


def _hours_alone(number: Number) -> set[int]:
    """The hour of a time without minutes, as it is and as it is written: 19 and 7 for "7 p.m."."""
    digits = _CLOCK_DIGITS.findall(number.text)
    alone = number.kind == "time" and len(digits) == 1 and len(digits[0]) <= 2 and not number.value[1]
    return {number.value[0], int(digits[0])} if alone else set()


def _may_be_one_time(wanted: Number, seen: Number) -> bool:
    if any(_is_time(mine, theirs) for mine in _times_of(wanted) for theirs in _times_of(seen)):
        return True
    # "7 to 9 in the evening" for "7 p.m."
    time, number = (wanted, seen) if wanted.kind == "time" else (seen, wanted)
    plain = number.kind == "number" and number.firm and not number.mark
    return plain and number.value in _hours_alone(time)


def _measures(number: Number) -> list[tuple[str, Decimal, Decimal, int | None]]:
    """What a number measures, the size of its unit, its value, and its decimals: once for each way to read it.

    A time, and each part of a length of time such as "1 h 30 min", are seconds, with a size of their own.
    """
    seconds = number.seconds
    if number.kind == "time":
        hour, minute, second = number.value
        seconds = _in_seconds(hour, minute, second)
    if seconds is not None:
        found = [("time", Decimal(0), Decimal(seconds), None)]
        if number.kind == "time" and second is None and ":" in number.text:  # "3:45" can be minutes and seconds
            found.append(("time", Decimal(0), Decimal(hour * 60 + minute), None))
        return found
    if number.unit is None or number.kind != "number":
        return []
    kind, size = number.unit
    sizes = [(kind, size)]
    if kind == "data":
        sizes.append(("data by 1024", Decimal(1024 ** (size.adjusted() // 3))))
    elif number.unit in _OTHER_SIZE:
        sizes.append(_OTHER_SIZE[number.unit])
    ways = [(number.value, number.places), *([number.swapped] if number.swapped else [])]
    return [(kind, size, _size_of(value, kind), places) for kind, size in sizes for value, places in ways]


def _size_of(value: Decimal, kind: str) -> Decimal:
    """A number as an amount: without its sign, which only degrees keep."""
    return value if kind in _DEGREES else value.copy_abs()


def _amount(size: Decimal, value: Decimal) -> Decimal:
    return _ARITHMETIC.multiply(value, size or Decimal(1))


# Degrees have a zero of their own, and a month has 28 to 31 days.
_DEGREES = ("celsius", "fahrenheit")
_DAYS_OF_A_MONTH, _SECONDS_OF_A_DAY = Decimal("30.4375"), Decimal(86_400)


def _in_other_kinds(kind: str, low: Decimal, high: Decimal) -> Iterator[tuple[str, Decimal, Decimal]]:
    """The kinds of units that measure the same in another way, each with what a range of amounts is there."""
    do = _ARITHMETIC
    if kind == "months":
        first, last = (do.multiply(end, _DAYS_OF_A_MONTH) for end in (low, high))
        first = do.max(do.subtract(first, 3), do.multiply(first, Decimal("0.9")))
        last = do.min(do.add(last, Decimal("1.5")), do.multiply(last, Decimal("1.05")))
        yield "time", do.multiply(first, _SECONDS_OF_A_DAY), do.multiply(last, _SECONDS_OF_A_DAY)
    elif kind == "time":
        first, last = (do.divide(end, _SECONDS_OF_A_DAY) for end in (low, high))
        yield "months", do.divide(do.subtract(first, Decimal("1.5")), _DAYS_OF_A_MONTH), do.divide(do.add(last, 3), _DAYS_OF_A_MONTH)
    elif kind == "celsius":
        first, last = (do.multiply(end, Decimal("1.8")) for end in (low, high))
        yield "fahrenheit", do.add(first, 32), do.add(last, 32)
    elif kind == "fahrenheit":
        yield "celsius", *(do.divide(do.subtract(end, 32), Decimal("1.8")) for end in (low, high))


def _about(value: Decimal, places: int | None) -> tuple[Decimal, Decimal]:
    """The smallest and the largest number that a rounded one stands for where units of two systems meet: 50 km are also 30
    miles, and 90 cm 3 feet. So round a number as 50, 75 and 90 is may be 5 % off."""
    low, high = (value, value) if places is None else _rounding_range(value, places)
    whole = 0 if places is None else _written_whole(value, places)
    if whole < 10 or whole % 5:
        return low, high
    do, twenty = _ARITHMETIC, _ARITHMETIC.multiply(value, 20)
    return do.min(low, do.divide(twenty, 21)), do.max(high, do.divide(twenty, 19))


def _ranges_meant(wanted: Number, *, own: bool = False) -> Iterator[tuple[str, Decimal, Decimal, Decimal]]:
    """Each kind of unit and its size in which a number can be the amount of a claim, with the smallest and the largest one.

    The unit of the claim is one of them only with ``own``.
    """
    for kind, size, value, places in _measures(wanted):
        near, about = ((value, value) if places is None else _rounding_range(value, places)), _about(value, places)
        for unit in _sizes_of(kind):
            foreign = ((kind, unit) in _IMPERIAL) != ((kind, size) in _IMPERIAL)
            if unit != size or own:
                yield kind, unit, *(_in_unit(unit, _amount(size, end)) for end in (about if foreign else near))
            if (other := _OTHER_SIZE.get((kind, unit))) is not None:
                yield kind, unit, *(_in_unit(other[1], _amount(size, end)) for end in about)
        for other, *ends in _in_other_kinds(kind, *(_amount(size, end) for end in near)):
            for unit in _sizes_of(other):
                yield other, unit, *(_in_unit(unit, end) for end in ends)


def _sizes_of(kind: str) -> tuple[Decimal, ...]:
    """The sizes of the units of a kind. Lengths of time such as "1 h 30 min" have one of their own."""
    return *_SIZES[kind], *([Decimal(0)] if kind == "time" else [])


def _in_unit(unit: Decimal, amount: Decimal) -> Decimal:
    return _ARITHMETIC.divide(amount, unit or Decimal(1))


def _may_be_one_amount(wanted: Number, seen: Number) -> bool:
    """Whether two numbers can be one amount in different units, that of the claim perhaps rounded."""
    theirs = [(kind, size, value) for kind, size, value, _ in _measures(seen)]
    return bool(theirs) and any(
        (kind, size) == (other, unit) and low <= value <= high
        for kind, size, low, high in _ranges_meant(wanted)
        for other, unit, value in theirs
    )


def _is_short_year(date: Number) -> bool:
    """Whether a date has its year with two digits only, as "25.12.26" has."""
    return date.value[0] is not None and str(date.value[0]) not in _in_ascii(date.text)


def _spelled(number: Number) -> tuple[str, ...]:
    """A number as it is written, whatever the width of its digits, signs and blanks, without a currency in it."""
    text = number.text if number.text.isascii() else number.text.translate(_HALF_WIDTH)
    return tuple(_SIGN_AND_CURRENCY.sub(r"\1", text).split())


def _way_of(number: Number) -> tuple[Any, ...]:
    """What two numbers that are written alike have in common, as "50M" and "$50M"."""
    plain = with_letter(number)
    return plain.kind, plain.mark, bool(plain.listed), _spelled(plain)


def _says_all_or_nothing(kind: str, value: Decimal) -> bool:
    """Whether a rounded number says something else than the exact one, as "0 %" does for 0.4 % and "100 %" for 99.6 %."""
    return not value or (kind == "percent" and value.copy_abs() == 100)


def _is_year(text: str) -> bool:
    """Whether a number is written as a year is. 2020 does not stand for 2019, but "2,000" does for "1,998"."""
    return len(text) == 4 and text.isdecimal() and 1800 <= int(text) < 2100


def _rounding_range(short: Decimal, places: int, whole_zeros: bool = True) -> tuple[Decimal, Decimal]:
    """The smallest and the largest number that can round to ``short``, by the rules of ``rounds_to``."""
    size, do = short.copy_abs(), _ARITHMETIC
    half = Decimal((0, (5,), -places - 1))
    low, high = do.subtract(size, half), do.add(size, half)
    whole = str(_written_whole(size, places))
    if whole_zeros and len(whole) > 2 and (zeros := len(whole) - len(whole.rstrip("0"))):
        half = Decimal((0, (5,), zeros - places - 1))
        low = do.max(do.subtract(size, half), do.divide(do.multiply(size, 20), Decimal(21)))
        high = do.min(do.add(size, half), do.divide(do.multiply(size, 20), Decimal(19)))
    return (high.copy_negate(), low.copy_negate()) if short.is_signed() and size else (low, high)


@functools.lru_cache(maxsize=1024)
def _rounding(short: Decimal, places: int, whole_zeros: bool = True) -> tuple[Decimal, Decimal, bool, bool]:
    """The same range, and whether each of its ends rounds to ``short`` too. One number is looked for in many texts."""
    low, high = _rounding_range(short, places, whole_zeros)
    with_low, with_high = (
        end == short or rounds_to(end, short, places, whole_zeros=whole_zeros) for end in (low, high)
    )
    return low, high, with_low, with_high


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


def _in_order(places: dict[Decimal, tuple[int, int]]) -> tuple[list[Decimal], list[tuple[int, int]]]:
    values = sorted(places)
    return values, [places[value] for value in values]


def _pattern_of(body: str) -> re.Pattern[str]:
    return _NUMBERS[1 if body[0] == "." else 2 if body in _FRACTION_VALUES else 0]


def digits_of(body: str) -> str:
    """The digits of a number without separators and outer zeros, which every way to write it shares."""
    if body in _FRACTION_VALUES:
        body = str(_FRACTION_VALUES[body])
    return _in_ascii(body.translate(_DIGITS_ONLY)).strip("0") or "0"


def _in_ascii(text: str) -> str:
    if text.isascii():
        return text
    return "".join(str(unicodedata.decimal(character, character)) for character in text)


# Numbers by what they have in common, and for each the first way to write one in each group.
_Table = dict[tuple[Any, ...], dict[int, int]]
_NO_NUMBERS: tuple[_Table, _Table] = {}, {}


class _Moments:
    """The dates and times of a text, each way to write one once, by what another one has in common with them."""

    def __init__(self, moments: list[Number]) -> None:
        first: dict[tuple[Any, ...], Number] = {}
        for moment in moments:
            # "8. Mai" is not everywhere certain, and "10時" is another time behind 午前 than behind 午後.
            first.setdefault((moment.text, moment.value, moment.others, moment.firm), moment)
        self.all = moments
        self.dates = [moment for moment in first.values() if moment.kind == "date"]
        self._by_day: dict[int | None, Number] = {}
        self._by_short_year: dict[int, Number] = {}
        # The dates of a text by year, month and day, by month and day, and by year and month.
        self._by_date: dict[tuple[Any, ...], list[Number]] = {}
        # The times by their value and by what else they can be, each with and without its seconds.
        self._by_time: dict[tuple[int | None, ...], Number] = {}
        self._by_other_time: dict[tuple[int | None, ...], Number] = {}
        self.by_hour: dict[int, Number] = {}  # those that have no minutes
        self.by_seconds: dict[Decimal, tuple[int, int]] = {}
        self.joined: dict[Decimal, Number] = {}  # those written like "4h21", by their seconds
        for moment in first.values():
            if moment.kind == "time":
                self._by_time.setdefault(moment.value, moment)
                self._by_time.setdefault(moment.value[:2], moment)
                for other in moment.others:
                    self._by_other_time.setdefault(other, moment)
                    self._by_other_time.setdefault(other[:2], moment)
                for _, _, seconds, _ in _measures(moment):
                    self.by_seconds.setdefault(seconds, (moment.start, moment.end))
                if _JOINED_TIME.fullmatch(moment.text) is not None:
                    self.joined.setdefault(Decimal(moment.value[0] * 3600 + moment.value[1] * 60), moment)
                for hour in _hours_alone(moment):
                    self.by_hour.setdefault(hour, moment)
                continue
            if _is_short_year(moment):
                self._by_short_year.setdefault(moment.value[0] % 100, moment)
            for year, month, day in (moment.value, *moment.others):
                self._by_day.setdefault(day, moment)
                for key in ((year, month, day), ("day", month, day), ("month", year, month)):
                    self._by_date.setdefault(key, []).append(moment)

    def with_part(self, value: Decimal) -> Number | None:
        """The first date on some day of a month, or in a year that it has with two digits."""
        if value != value.to_integral_value() or not 1 <= value < 10_000:
            return None
        if value <= 31:
            return self._by_day.get(int(value))
        return self._by_short_year.get(int(value) % 100) if 1900 <= value < 2100 else None

    def like(self, wanted: Number) -> list[Number]:
        """The dates or times that can have a relation to ``wanted``, in the order of the text."""
        if wanted.kind != "date":
            keys = [time[:2] if time[2] is None else time for time in _times_of(wanted)]
            found = {
                time.start: time
                for key in keys
                for times in (self._by_time, self._by_other_time)
                if (time := times.get(key))
            }
            return [found[start] for start in sorted(found)]
        keys = []
        for year, month, day in (wanted.value, *wanted.others):
            keys += [(year, month, day), (None, month, day), (year, month, None)]
            # Only a date without a year can be one of any year, and only one without a day any day of its month.
            keys += [("day", month, day)] if year is None else [("month", year, month)] if day is None else []
        found = {date.start: date for key in keys for date in self._by_date.get(key, ())}
        return [found[start] for start in sorted(found)]


# Stands for the mark of a number such as ``1.500``, whose value is not certain.
_OPEN_POINT = "?"
# The numbers of a text in the order of their size with their ways, by kind, group and mark.
_Sizes = dict[str, dict[int, dict[str | None, tuple[list[Decimal], list[int]]]]]


class NumberIndex:
    """The numbers of a text of any length, found by their digits.

    The text is gone through once. Each distinct way in which it writes a number is read when a number with the same
    digits is looked for, or once for all numbers that are looked for as rounded. Every answer then comes from a table,
    so it takes the same time in any text.
    """

    def __init__(self, text: str) -> None:
        self._raw = text
        self.text = text = _plain(text)
        self._clean, moments, composed = _without_moments(text)
        self._moments = _Moments(moments)
        # Ways to write a number: (match, digits, row or date it is part of, its place in that). Each group is in the
        # order of the text.
        counts = [Counter(scan.findall(self._clean)) for scan in _SCANS]
        found = [[(sign + match, body) for match, body, sign in ways] for ways in counts]
        listed, only_listed = self._find_lists(counts[0])
        lists_only = only_listed - {written for written, kind in listed if kind >= _AMOUNT_OF_MONEY}
        self._decimal = _decimal_sign(body for group in found for written, body in group if written not in lists_only)
        if self._decimal == ",":
            listed = {way: body for way, body in listed.items() if way[1] not in (_ENUMERATED, _FALLING)}
            only_listed &= {written for written, _ in listed}
        lists = {body for group in found for _, body in group if "," in body and _reading(body, None) is None}
        longer = dict.fromkeys(
            written[: written.index(body) + len(body)] for group in found for written, body in group if body in lists
        )
        rows, only_rows = self._find_rows()
        years = [(str(date.value[0]), date.text) for date in self._moments.dates]
        firsts: dict[str, Number] = {}
        for number in composed:
            firsts.setdefault(number.text, number if text == self._raw else _as_written(number, self._raw))
        composed = list(firsts.values())
        groups: list[list[tuple[str, str, str | None, int]]] = [
            *(
                [
                    (written, body, None, 0)
                    for written, body in group
                    if not (body in lists or written in only_rows or written in only_listed)
                ]
                for group in found
            ),
            [(written, body, None, 0) for (written, _), body in listed.items()],
            *(
                [(field, field.lstrip(_SIGNS), row, at) for row in of for field, at in _fields(row).items()]
                for of in (longer, rows)
            ),
            [(number.text, "", None, 0) for number in composed],
            [
                (date[at : at + 4], date[at : at + 4], date, at)
                for year, date in dict.fromkeys(years)
                if (at := _in_ascii(date).find(year)) >= 0
            ],
        ]
        self._written = [entry for group in groups for entry in group]
        self._group = [number for number, group in enumerate(groups) for _ in group]
        self._years = len(groups) - 1  # the group of the years of dates
        # The lists that are written like a decimal, and how such lists are written.
        before = sum(map(len, groups[: len(found)]))
        self._lists = {before + place: kind for place, (_, kind) in enumerate(listed)}
        self._ways_of_lists = frozenset(written for written, _ in listed)
        self._composed = dict(
            zip(range(len(self._written) - len(groups[-1]) - len(composed), len(self._written)), composed, strict=False)
        )
        self._by_digits: dict[str, list[int]] = {}
        raised = _RAISED.search(self._clean) is not None
        for index, (written, body, row, _) in enumerate(self._written):
            digits = [digits_of(body)] if body else []
            if "," in body or " " in body or _PERHAPS_POINT in body:
                digits += [digits_of(part) for part in re.split(f"[, {_PERHAPS_POINT}]", body)]
            if (index in self._composed or (raised and _RAISED.search(written))) and (
                number := self._number(index)
            ) is not None:
                digits += [digits_of(format(value.copy_abs(), "f")) for value in (number.value, *number.others)]
            if row is not None and _BY_TWO.fullmatch(row.lstrip(_SIGNS)):
                digits.append(digits_of(row.lstrip(_SIGNS)))
            for key in dict.fromkeys(digits):
                self._by_digits.setdefault(key, []).append(index)
        self._tables: dict[str, tuple[_Table, _Table]] = {}
        self._different: dict[str, list[Number]] = {}
        self._meant: dict[tuple[str, str, str], Number | None] = {}
        self._parts: dict[tuple[int | None, int, int | None], tuple[int, int]] | None = None
        self._sizes: _Sizes | None = None
        self._kinds: set[str] = set()
        self._places: dict[int, tuple[int, int]] = {}
        self._words: dict[Decimal, tuple[str, tuple[int, int]] | None] = {}
        self._known: dict[tuple[Any, ...], tuple[str, tuple[int, int]] | None] = {}
        self._starts: dict[str, int] = {}
        self._names: tuple[str, set[str]] | None = None
        self._unnamed: dict[tuple[int, int], re.Match[str]] | None = None
        self._decades: dict[tuple[int, int], tuple[int, int]] | None = None
        self._periods: list[_Period] | None = None
        self._short_dates: dict[tuple[int, ...], tuple[int, int]] | None = None
        self._perhaps: dict[tuple[int | None, ...], tuple[int, int]] | None = None
        self._in_lengths: set[int] = set()
        self._lengths: dict[Decimal, tuple[int, int]] = {}
        self._amounts: dict[tuple[str, Decimal], tuple[list[Decimal], list[tuple[int, int]]]] = {}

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

    def _find_lists(self, counts: Counter[tuple[str, str, str]]) -> tuple[dict[tuple[str, int], str], set[str]]:
        """How the lists that could be decimals and the amounts of money with a letter are written, of which kind they are,
        with their digits, and which of these ways are that wherever they stand. ``counts`` says how often each way
        stands in the text."""
        inside: dict[tuple[str, int], str] = {}
        places: dict[tuple[str, str, str], set[int]] = {}
        for pattern in _PERHAPS_LISTS:
            for hit in pattern.finditer(self._clean):
                match = _NUMBERS[0].match(self._clean, hit.start("body"))
                if match is not None and match["body"] == hit["body"] and (kind := _list_kind(match)):
                    if not _is_row(self._clean, match.start("body"), match["body"]):
                        way = match.group(), match["body"], match["sign"] or ""
                        inside.setdefault((way[2] + way[0], kind), way[1])
                        places.setdefault(way, set()).add(match.start())
        for match in self._amounts_of_money():
            way = match.group(), match["body"], match["sign"] or ""
            inside.setdefault((way[2] + way[0], _kind_of_money(match)), way[1])
            places.setdefault(way, set()).add(match.start())
        return inside, {
            sign + written for (written, body, sign), at in places.items() if len(at) == counts[written, body, sign]
        }

    def _amounts_of_money(self) -> Iterator[re.Match[str]]:
        """The numbers of the text whose letter is a scale."""
        for hit in _MONEY_LETTER.finditer(self._clean):
            last = hit.start() - 1 if self._clean[hit.start() - 1].isdecimal() else hit.start() - 2
            if last < 0 or not self._clean[last].isdecimal():
                continue
            start = _LEADING.search(self._clean, max(0, last - 64), last + 1).start()
            if _CURRENCY_OF_SCALE.match(self._clean, hit.end()) is None:
                if _NEAR_CURRENCY.search(self._clean, max(0, start - 5), last) is None:
                    continue
            match = _number_before(self._clean, start, _LAST_DIGIT.match(self._clean, last))
            if match is not None and _kind_of_money(match):
                yield match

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
            ways = self._table(digits)[0].get(_way_of(given))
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
        years = (wanted.years, wanted.part, wanted.early) if type(wanted) is _NumberOfYears else None
        key = (
            *(wanted.text, wanted.kind, wanted.value, wanted.others, wanted.places, wanted.firm, wanted.mark),
            *(wanted.swapped, wanted.fields, wanted.unit, wanted.times, wanted.seconds, wanted.listed, wanted.decimal),
            years,
        )
        if key not in self._known:
            found = self._moment(wanted) if wanted.kind in ("date", "time") else self._closest(wanted)
            if years is not None and (found is None or found[0] != SAME or (wanted.part is not None and self._names_another_part(wanted))):
                found = self._in_years(wanted)  # 1989 rounds to 1990, but is not in the 1990s
            if wanted.kind == "number" and years is None and (word := self._word(wanted.value)) is not None:
                # "2.4 m" and "10²" are not what a word says.
                relation = UNCLEAR if wanted.mark else word[0]
                if found is None or (relation == SAME and found[0] != SAME):
                    found = relation, word[1]
            if (found is None or found[0] != SAME) and (place := self._in_digits(wanted)) is not None:
                found = SAME, place
            if (found is None or found[0] != SAME) and (place := self._with_unit(wanted)) is not None:
                found = SAME, place
            if found is None and (place := self._parts_of_list(wanted)) is not None:
                found = UNCLEAR, place
            if found is None and wanted.kind != "date" and (place := self._otherwise(wanted)) is not None:
                found = UNCLEAR, place
            if found is None and (place := self._in_short_date(wanted)) is not None:
                found = UNCLEAR, place
            if found is None and (place := self._in_decade(wanted) or self._at_a_turn(wanted)) is not None:
                found = UNCLEAR, place
            if wanted.kind == "number" and found is None and (name := self._name(wanted)) is not None:
                found = NAMED, name
            self._known[key] = found
        return self._known[key]

    def _otherwise(self, wanted: Number) -> tuple[int, int] | None:
        """The first place of a number that may be the same time as another one, or the same amount in another unit."""
        places = [(moment.start, moment.end) for moment in self._moments.like(wanted)]
        times = _times_of(wanted)
        if times:
            if self._perhaps is None:
                self._perhaps = self._find_times()
            places += [
                self._perhaps[key] for time in times if (key := time[:2] if time[2] is None else time) in self._perhaps
            ]
        if wanted.kind == "time":
            for hour in _hours_alone(wanted):
                word = self._word(Decimal(hour))
                places += [place for place in (self._whole(hour), word and word[1]) if place is not None]
        elif wanted.kind == "number" and wanted.firm and not wanted.mark and wanted.value in self._moments.by_hour:
            moment = self._moments.by_hour[int(wanted.value)]
            places.append((moment.start, moment.end))
        for kind, size, low, high in _ranges_meant(wanted):
            places += self._amounts_between(kind, size, low, high)
        return min(places, default=None)

    def _in_short_date(self, wanted: Number) -> tuple[int, int] | None:
        """The first place of a date such as "25/12/26" that can be the one looked for, or be in the year looked for."""
        if wanted.kind == "date" and wanted.value[0] is not None:
            year, *rest = wanted.value
        elif wanted.kind == "number" and _is_year(wanted.text) and wanted.value >= 1900:
            year, rest = int(wanted.value), []
        else:
            return None
        if self._short_dates is None:
            self._short_dates = {}
            for match in _SHORT_DATE.finditer(self.text):
                one, other = int(match[1]), int(match[3])
                if 1 <= min(one, other) <= 12 and max(one, other) <= 31:
                    key = int(match[4]), *sorted((one, other))
                    for part in (key, key[:1]):
                        self._short_dates.setdefault(part, match.span())
        return self._short_dates.get((year % 100, *sorted(part for part in rest if part is not None)))

    def _named_periods(self) -> list[_Period]:
        if self._periods is None:
            self._periods = _periods_in(self.text)
        return self._periods

    def _part_of(self, period: _Period) -> tuple[int, int] | None:
        """The part of a decade or century that the text names."""
        return None if period.years[0] == period.years[1] else _part_named(self.text, period.start, period.end)

    def _has_other_part(self, period: _Period, wanted: tuple[int, int] | None) -> bool:
        """Whether the text names another part of a decade or century than a claim: "early" for "late"."""
        part = None if wanted is None else self._part_of(period)
        return part is not None and not _have_common(part, wanted) and not _names_part_before(self.text, period.start, wanted)

    def _names_another_part(self, wanted: _NumberOfYears) -> bool:
        """Whether the text names the century or decade of a claim only with other parts than this."""
        same = [period for period in self._named_periods() if period.years == wanted.years]
        return bool(same) and all(self._has_other_part(period, wanted.part) for period in same)

    def _is_elsewhere(self, period: _Period, wanted: _Years, part: tuple[int, int] | None, early: bool) -> bool:
        """Whether a year, decade or century of the text, or the part of it that is named, has no year in common with a wanted
        one."""
        if _compare_years(wanted, period, part) is not None:
            return False
        (first, last), (start, end) = wanted, period.years
        if period.early != early or start == end:
            return True
        if (named := self._part_of(period)) is not None:
            low, high = _from_the_start(named, period)
            start, end = start + (end - start) * low // 100, start + (end - start) * high // 100
        if last < 100 or end < 100:  # a decade without its century
            return last - first < 10 > end - start and (end % 100 < first % 100 or start % 100 > last % 100)
        return end <= first or start >= last  # 1800 is of two centuries

    def _has_years_elsewhere(self, wanted: _NumberOfYears) -> bool:
        """Whether the text has a year, decade or century that is not in the one of a claim."""
        return any(self._is_elsewhere(period, wanted.years, wanted.part, wanted.early) for period in self._named_periods())

    def _in_years(self, wanted: _NumberOfYears) -> tuple[str, tuple[int, int]] | None:
        """The closest relation that a year, decade or century of the text has to one of a claim, and its first place.

        A year in it is no more than a doubt where the text has another year, too: "built in 1750 and restored in 1876".
        """
        found: dict[str, tuple[int, int]] = {}
        for period in self._named_periods():
            relation = _compare_years(wanted.years, period, wanted.part)
            if relation is not None:
                if period.early != wanted.early or (relation == SAME and self._has_other_part(period, wanted.part)):
                    relation = UNCLEAR
                found.setdefault(relation, (period.start, period.end))
        if not found and wanted.years[1] <= 1000:  # "476" for the 5th century, and 24 for "in her 20s"
            if (place := self._first_year_between(*map(Decimal, wanted.years))) is not None:
                found[UNCLEAR] = place
        if SAME not in found and ROUNDED in found and self._has_years_elsewhere(wanted):
            return UNCLEAR, found[ROUNDED]
        return next(((relation, found[relation]) for relation in (SAME, ROUNDED, UNCLEAR) if relation in found), None)

    def _at_a_turn(self, wanted: Number) -> tuple[int, int] | None:
        """The first place of a decade or century of which a year of a claim is the first or the last one, or where the part of it
        ends that the text names: 1975 for "the mid-seventies", and 1750 for "the second half of the 18th century"."""
        if len(wanted.text) != 4 or wanted.kind != "number" or not (_A_YEAR.fullmatch(wanted.text) or wanted.text == "2100"):
            return None
        if isinstance(wanted, _NumberOfYears):  # "the 1800s" say themselves which years they are
            return None
        year = int(wanted.value)
        for period in self._named_periods():
            first, last = period.years
            if first == last or not (first <= year % 100 <= last if last < 100 else first <= year <= last + 1):
                continue
            if _ends_a_part(year, period, self._part_of(period)):
                return period.start, period.end
        short = (match.span() for match in _SHORT_YEAR.finditer(self.text) if int(match[1]) == year % 100 and year >= 1900)
        return next(short, None)

    def _first_year_between(self, low: Decimal, high: Decimal) -> tuple[int, int] | None:
        """The first place of a number between two that can be a year or an age: no word behind it says what else it counts."""
        if not self._has_between(low, high):
            return None
        found = []
        for group, marks in self._sizes.get("number", {}).items():
            values, indexes = marks.get("", ([], []))
            ways = sorted(indexes[bisect.bisect_left(values, low) : bisect.bisect_right(values, high)])
            found += [{group: index} for index in ways if self._is_alone(index, joined=True) or self._is_age(index)][:1]
        return self._first(found)

    def _has_unit(self, index: int) -> bool:
        return _MEASURE.match(self._clean, self._place(index)[1]) is not None

    def _is_age(self, index: int) -> bool:
        behind = _MEASURE.match(self.text, self._place(index)[1])
        return behind is not None and _unit_of(behind[1]) == ("months", Decimal(12))

    def _in_decade(self, wanted: Number) -> tuple[int, int] | None:
        """The first place of a decade such as "the mid-90s" for 1990, or of "the 1990s" for 90."""
        text = wanted.text.lstrip("'’")
        if wanted.kind != "number" or not text.endswith("0") or not (_is_year(text) or _DECADE_ALONE.fullmatch(text)):
            return None
        if self._decades is None:
            self._decades = {}
            for match in _DECADE.finditer(self.text):
                self._decades.setdefault((len(match[1]), int(match[2])), match.span())
        return self._decades.get((2 if len(text) == 2 else 0, int(text[-2:])))

    def _in_digits(self, wanted: Number) -> tuple[int, int] | None:
        """The first place of a fraction such as ⅓ where it is written as "1/3"."""
        if wanted.text not in _FRACTION_VALUES:
            return None
        part = Fraction(unicodedata.numeric(wanted.text)).limit_denominator(10)
        written = re.compile(rf"(?<![\d/.,])(?<!\d\s){part.numerator}/{part.denominator}(?![\d/]|[.,]\d)").search(
            self._clean
        )
        return None if written is None else written.span()

    def _with_unit(self, wanted: Number) -> tuple[int, int] | None:
        """The first place of the same number with its unit written out or as a letter, or of the same length of time."""
        if wanted.seconds is not None:
            joined = self._moments.joined.get(Decimal(wanted.seconds))
            return None if joined is None else (joined.start, joined.end)
        if wanted.kind == "time" and _JOINED_TIME.fullmatch(wanted.text) is not None:
            if self._perhaps is None:
                self._perhaps = self._find_times()
            return self._lengths.get(Decimal(wanted.value[0] * 3600 + wanted.value[1] * 60))
        letter = None if wanted.unit is None else _LETTERS_OF_UNITS.get(wanted.unit)
        if letter is None or wanted.mark not in ("", letter) or not wanted.firm:
            return None
        same, _ = self._table(digits_of(format(wanted.value.copy_abs(), "f")))
        key = wanted.kind, "" if wanted.mark else letter, wanted.value
        shown = not _is_open_point(wanted) or self._decimal == "."
        place = self._first([same.get(key, {}) if shown else {}, same.get((*key, wanted.swapped), {})])
        if place is None or self._clean[max(0, place[0] - 1) : place[0]] == ",":  # a field of a row
            return None
        pattern = _NUMBERS[2 if self._clean[place[1] - 1] in _FRACTION_VALUES and place[1] - place[0] == 1 else 0]
        match = next(pattern.finditer(self._clean, place[0]), None)
        return place if match is not None and _unit_behind(match) == wanted.unit else None

    def _parts_of_list(self, wanted: Number) -> tuple[int, int] | None:
        """The place of a list such as 13,14 if the text has all its parts, or of the first one if they stand apart.

        What can be a decimal too is taken for a list only in a text without a decimal comma that has just these parts.
        """
        parts = parts_of_list(wanted)
        enough = (SAME, UNCLEAR)
        if not parts:
            if self._decimal == "," or wanted.kind != "number" or wanted.unit or not wanted.fields:
                return None
            if not _is_ascending(wanted.text):
                return None
            parts, enough = _parts_in(wanted), (SAME,)
        found = [self.relation(part) for part in parts]
        if any(one is None or one[0] not in enough for one in found):
            return None
        places = [one[1] for one in found]
        beside = all(0 <= other[0] - one[1] <= _BESIDE for one, other in itertools.pairwise(places))
        return (places[0][0], places[-1][1]) if beside else places[0]

    def _numbers_at(self, match: re.Match[str]) -> list[Number]:
        """The number that a match in the text is, or those of a row."""
        body = match["body"]
        row = _is_row(self._clean, match.start("body"), body)
        return _numbers_of(match, self._decimal, row, money=_kind_of_money(match))

    def _find_times(self) -> dict[tuple[int | None, ...], tuple[int, int]]:
        """The first number for each time that a number may be, with and without the seconds of it. The lengths of
        time are kept as amounts, those of the times as well."""
        lengths = dict(self._moments.by_seconds)
        found: dict[tuple[int | None, ...], tuple[int, int]] = {}
        for pattern, read in _WAYS_TO_WRITE_A_TIME:
            # For each way to write one, where the numbers of a length of time start in it.
            seen: dict[tuple[str, str | None], list[int]] = {}
            for match in pattern.finditer(self._clean):
                # The words in front of it, as in "at 8", and the part of the day behind it.
                written = match.group(), _period(self._clean, match.start(), match.end())
                parts = seen.get(written)
                if parts is not None:
                    self._in_lengths.update(match.start() + part for part in parts)
                    continue
                known, parts, whole = True, [], None
                for start, times, seconds in read(match):
                    number = _NUMBERS[0].match(self._clean, start)
                    numbers = [] if number is None else self._numbers_at(number)
                    if len(numbers) != 1:
                        known = False  # part of a name here, and perhaps not elsewhere
                        continue
                    alone = _start_of(numbers[0].start, self._raw), numbers[0].end
                    # What several numbers say together is shown with all of them.
                    whole = place = whole or (
                        alone[0],
                        max(alone[1], match.end() - (match.group()[-1] == ".")) if _is_of_several(match) else alone[1],
                    )
                    for time in times:
                        shown = alone if start == match.start() and time[1:] == (0, None) else place
                        for key in (time, time[:2]):
                            found[key] = min(shown, found.get(key, shown))
                    if seconds is not None:
                        parts.append(start - match.start())
                        self._in_lengths.add(start)
                        self._lengths[Decimal(seconds)] = min(place, self._lengths.get(Decimal(seconds), place))
                if known:
                    seen[written] = parts
        self._amounts["time", Decimal(0)] = _in_order(lengths | self._lengths)
        return found

    def _amounts_between(self, kind: str, unit: Decimal, low: Decimal, high: Decimal) -> list[tuple[int, int]]:
        """The first places of the numbers between two that stand in front of one unit."""
        if kind == "time" and self._perhaps is None:
            self._perhaps = self._find_times()
        if (kind, unit) not in self._amounts:
            # The text is gone through for a unit only if it has a number that fits.
            if not self._has_between(low, high):
                return []
            self._amounts[kind, unit] = self._find_amounts(kind, unit)
        values, places = self._amounts[kind, unit]
        return places[bisect.bisect_left(values, low) : bisect.bisect_right(values, high)]

    def _has_between(self, low: Decimal, high: Decimal) -> bool:
        if self._sizes is None:
            self._sizes = self._by_size()
        return any(
            bisect.bisect_left(sizes, first) < bisect.bisect_right(sizes, last)
            for kind in ("number", "open")
            for marks in self._sizes.get(kind, {}).values()
            for sizes in (marks[None][0],)
            for first, last in ((low, high), (high.copy_negate(), low.copy_negate()))
        )

    def _values_at(self, match: re.Match[str]) -> list[tuple[Decimal, int, int]]:
        """The values of the number that a match in the text is, with its place."""
        numbers = self._numbers_at(match)
        if len(numbers) != 1:
            return []
        number = numbers[0]
        values = [number.value, *(number.swapped or ())[:1]]
        return [(value, number.start, number.end) for value in values]

    def _find_amounts(self, kind: str, size: Decimal) -> tuple[list[Decimal], list[tuple[int, int]]]:
        """The amounts in front of a unit in the order of their size, with their first places."""
        found: dict[Decimal, tuple[int, int]] = {}
        measure = kind.removesuffix(" by 1024")
        base = _SIZES[measure][_SIZES[kind].index(size)]
        for number in self._composed.values():
            if number.unit == (measure, base):
                place, value = (_start_of(number.start, self._raw), number.end), _size_of(number.value, kind)
                found[value] = min(place, found.get(value, place))
        for hit in _before_unit(kind, size).finditer(self._clean):
            start = _LEADING_TO_UNIT.search(self._clean, max(0, hit.start() - 64), hit.start()).start()
            match = _number_before(self._clean, start, hit)
            if match is None or _unit_behind(match) != (measure, base):
                continue
            if kind == "time" and match.start("body") in self._in_lengths:
                continue
            for number, start_of, end in self._values_at(match):
                place, value = (_start_of(start_of, self._raw), end), _size_of(number, kind)
                found[value] = min(place, found.get(value, place))
        return _in_order(found)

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
        readings = [reading.copy_abs() for reading in _readings(wanted)]
        bare = {reading.copy_abs() for reading in wanted.bare}
        tables = [self._table(digits_of(format(reading, "f"))) for reading in readings]
        same, _ = tables[0]
        shown = not _is_open_point(wanted) or self._decimal == "."
        if same:
            found = [same.get((wanted.kind, wanted.mark, wanted.value), {})] if wanted.firm and shown else []
            if wanted.firm and wanted.swapped is not None:
                found.append(same.get((wanted.kind, wanted.mark, wanted.value, wanted.swapped), {}))
            found.append(same.get(_way_of(wanted), {}))
            if (place := self._first(found)) is not None:
                return SAME, place
        rounded, nearly = self._rounded_from(wanted) if wanted.firm else ({}, {})
        if rounded and shown and (place := self._first([rounded])) is not None:
            return ROUNDED, place
        found = [nearly]
        if wanted.firm and (scaled := _by_open_scale(wanted)) is not None:
            found += self._rounded_from(scaled)[1:]
        if (unscaled := _unscaled(wanted)) is not None:
            found.append(self._rounded_from(unscaled, scaled=False)[1])
        if not wanted.listed:
            found += self._rounded_otherwise(wanted)
        if wanted.firm or _is_perhaps_decimal(wanted):
            kinds = [*([f"list {wanted.kind}"] if self._lists else []), *([] if wanted.firm else [wanted.kind])]
            found += [self._rounded_from(wanted, kind=kind)[1] for kind in kinds]
        for reading, (_, unclear) in zip(readings, tables, strict=True):
            if not unclear:
                continue
            # Two scale words are compared with each other: 1.2 million is not 1.2 billion.
            numbers = ("number",) if reading in bare else ("number", "scaled") if bare else ("number", "scaled", "bare")
            found += [unclear.get((kind, reading), {}) for kind in (*numbers, "percent", "points")]
            if wanted.kind != "points":  # 12 % is 0.12
                others, shift = (numbers, -2) if wanted.kind == "percent" else (("percent",), 2)
                found += [unclear.get((other, reading.scaleb(shift, _ARITHMETIC)), {}) for other in others]
        if any(found) and (place := self._first(found)) is not None:
            return UNCLEAR, place
        date = self._moments.with_part(wanted.value) if wanted.kind == "number" else None
        return None if date is None else (UNCLEAR, (date.start, date.end))

    def _rounded_otherwise(self, wanted: Number) -> list[dict[int, int]]:
        """The numbers that round to ``wanted`` with the other sign, with blanks between their digits, or as a share."""
        if self._sizes is None:
            self._sizes = self._by_size()
        found = []
        whole = _as_whole(wanted)
        blanks, wholes = f"blank {wanted.kind}", f"whole {wanted.kind}"
        turns = (1, -1) if "-" in self._kinds or wanted.value.is_signed() else (1,)
        for short, kinds in ((wanted, (wanted.kind, blanks, wholes)), (whole, (wanted.kind, blanks, wholes))):
            for turn in turns if short is not None else ():
                for kind in kinds:
                    if kind in self._kinds and not (
                        turn == 1 and wanted.firm and short is wanted and kind == wanted.kind
                    ):
                        found.append(self._rounded_from(short, kind=kind, turned=turn == -1)[1])
        for short, kind in ((with_letter(wanted), "number"), (wanted, "letter"), (wanted, "scaled")):
            if kind == "number" and short is not wanted or kind in self._kinds and _is_read_alike(wanted, kind):
                found += [self._rounded_from(short, kind=kind, turned=turn == -1)[1] for turn in turns]
        if wanted.firm and f"comma {wanted.kind}" in self._kinds:
            for short in (wanted, whole) if whole is not None else (wanted,):
                scaled, every = self._rounded_from(short, kind=f"comma {wanted.kind}")
                measured = {group: index for group, index in every.items() if self._has_unit(index)} if _has_fraction(wanted) else {}
                found += [scaled, measured]  # 1.25 kg stands for "1,249 kg", but 1.2 not for "1,249"
        if (share := _as_share(wanted)) is not None and share.kind in self._kinds:
            for turn in turns:
                found.append(self._rounded_from(share, turned=turn == -1)[1])
        return found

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

    def has_without_scale(self, wanted: Number, *, named_only: bool = False) -> bool:
        """Whether the text has a number without its scale, as a table in thousands has 1,234 for "1.2 million" or 1,234,000.

        A word behind the number says what it counts, so "1,234 pages" is none. One with a capital can start the next
        field of a table. A long text has a number for almost anything, so there it can be ``named_only``: only the scales
        count that the text names.
        """
        if wanted.swapped is not None and (whole := _as_whole(wanted)) is not None:
            if self.has_without_scale(whole, named_only=named_only):
                return True  # "370.000"
        scaled = by_scale(wanted)
        by_word = wanted.kind == "number" and (scaled.text[-1].isalpha() or (wanted.mark and scaled is not wanted))
        in_full = wanted.kind == "number" and wanted.firm and not (wanted.mark or wanted.places or _is_year(wanted.text))
        if not (by_word or in_full):
            return False
        # The 2 of 2,000 stands in almost any text, so without a scale that is named there it takes more digits.
        guessed = () if named_only or not (by_word or _is_in_full(wanted, 3)) else (3, 6, 9)
        for shift in sorted({*guessed, *self._scales}) if self._scales else guessed:
            named = shift in self._scales
            value = scaled.value.scaleb(-shift, _ARITHMETIC)
            if value.copy_abs() < (Decimal("0.1") if named else 1):
                continue
            # With the text of a year, so that no year of the text counts: 2 million is not the 2019 of "in 2019". One in full
            # is rounded to its zeros: 914,400,000 stands for 914.37 in a table in millions.
            zeros = 0 if by_word else len(str(int(value.scaleb(shift, _ARITHMETIC).copy_abs()))) - len(_digits_in(wanted))
            smaller = replace(scaled, text="2000", value=value, places=scaled.places + shift - zeros, mark="")
            ways = [self._rounded_from(smaller, scaled=False, kind=kind)[0].values() for kind in ("number", "whole number", "blank number")]
            if any(map(self._is_alone, itertools.chain(*ways))):
                return True
        return False

    @functools.cached_property
    def _scales(self) -> frozenset[int]:
        """The scales that the text names for its numbers without one, as in "Revenue ($m)" and "893.202 TEUR"."""
        return _scales_named(self._raw) | ({3} if _THOUSANDS_NAMED.search(self._raw) is not None else frozenset())

    def _has_alone(self, number: Number) -> bool:
        """Whether the digits of a number stand somewhere in the text without a word behind them that says what they count."""
        return any(self._is_alone(index) for index in self._by_digits.get(_digits_in(number), ()))

    def _is_alone(self, index: int, *, joined: bool = False) -> bool:
        """Whether no word behind a number says what it counts. One such as "and" does so neither where the text names a
        scale, or if the number may be ``joined``."""
        behind = _WORD_BEHIND.match(self.text, self._place(index)[1])
        if behind is None or behind[1][0].isupper():
            return True
        word = behind[1].casefold()
        if word in _COUNTS_NOTHING:
            return True
        return (word in _JOINS_NUMBERS or "\u3040" <= word[0] <= "\u309f") and (joined or bool(self._scales))

    def _number(self, index: int) -> Number | None:
        """The number that a way to write one is."""
        if index in self._composed:
            return self._composed[index]
        written, body, row, _ = self._written[index]
        match, kind = _pattern_of(body).search(written), self._lists.get(index)
        decimal = self._decimal if row is None else "."
        money = kind if kind is not None and kind >= _AMOUNT_OF_MONEY else 0
        numbers = [] if match is None else _numbers_of(match, decimal, False, money=money)
        if not numbers:
            return None
        if row is None:
            return numbers[0] if kind is None or money else _as_list(numbers[0], kind, self._decimal)
        whole = _by_two(row.lstrip(_SIGNS)) if "," in row else ()
        return replace(numbers[0], others=(*numbers[0].others, *whole), decimal=self._decimal)

    def _table(self, digits: str) -> tuple[_Table, _Table]:
        """The numbers with some digits: by what makes two of them the same, and by each of their readings.

        Each entry has the first way to write such a number for each group.
        """
        if digits not in self._by_digits:
            return _NO_NUMBERS
        if digits not in self._tables:
            same: _Table = {}
            unclear: _Table = {}
            for index in self._by_digits[digits]:
                number, group = self._number(index), self._group[index]
                if number is None:
                    continue
                keys: list[tuple[Any, ...]] = [_way_of(number)]
                if number.firm:
                    if not _is_open_point(number):
                        keys.append((number.kind, number.mark, number.value))
                    if number.swapped is not None:
                        keys.append((number.kind, number.mark, number.value, number.swapped))
                for key in keys:
                    same.setdefault(key, {}).setdefault(group, index)
                for reading in (number.value, *number.others):
                    kind = number.kind if not number.bare else "bare" if reading in number.bare else "scaled"
                    unclear.setdefault((kind, reading.copy_abs()), {}).setdefault(group, index)
            self._tables[digits] = same, unclear
        return self._tables[digits]

    def _rounded_from(
        self, wanted: Number, *, scaled: bool = True, kind: str | None = None, turned: bool = False
    ) -> tuple[dict[int, int], dict[int, int]]:
        """The first number of each group that rounds to ``wanted``, and the first that does so except for its mark.

        Unless ``scaled``, the first ones are without a scale word. They are numbers of another ``kind`` if one is given,
        and with the other sign if it is ``turned``.
        """
        if self._sizes is None:
            self._sizes = self._by_size()
        kind = kind or wanted.kind
        value = wanted.value.copy_negate() if turned else wanted.value
        alike: dict[int, int] = {}
        nearly: dict[int, int] = {}
        if kind not in self._sizes:
            return alike, nearly
        low, high, with_low, with_high = _rounding(value, wanted.places, not _has_decimals(wanted, self._decimal))
        for group, marks in self._sizes[kind].items():
            for mark, found in ((wanted.mark, alike), (None, nearly), *([] if scaled else [(_OPEN_POINT, alike)])):
                if mark not in marks:
                    continue
                sizes, indexes = marks[mark]
                start = (bisect.bisect_left if with_low else bisect.bisect_right)(sizes, low)
                end = (bisect.bisect_right if with_high else bisect.bisect_left)(sizes, high)
                ways = indexes[start:end]
                if found is alike and not wanted.mark and _is_year(wanted.text):
                    ways = [index for index in ways if not _is_year(self._written[index][0])]
                if not scaled:
                    ways = [index for index in ways if self._written[index][0][-1].isdecimal()]
                if ways:
                    found[group] = min(*ways, found.get(group, ways[0]))
        return ({}, nearly) if _says_all_or_nothing(kind, value) else (alike, nearly)

    def _by_size(self) -> _Sizes:
        """The certain numbers in the order of their size, by kind, group and mark, and with any mark under ``None``.

        The kind ``open`` has the numbers that are not certain and the other readings where the decimal sign is open,
        ``blank number`` and ``blank percent`` those with blanks between their digits or in front of a fraction,
        ``whole number`` and ``whole percent`` those of the latter that are thousands, as 1500 for ``1.500``,
        ``comma number`` and ``comma percent`` those that are decimals, as 1.25 for ``1,250``, with "," as the mark of one
        without a scale word,
        and ``list number`` and ``list percent`` the lists that can be decimals. ``letter`` has amounts of money such as
        ``$4.9m`` without their scale, and ``scaled`` numbers such as ``4.9M`` with it.
        """
        found: dict[tuple[str, int], dict[str, list[tuple[Decimal, int]]]] = {}
        for index, (written, body, row, _) in enumerate(self._written):
            if row is not None and "," not in row:  # the year of a date
                continue
            kind, mark, others, whole, fraction, number = "number", "", None, None, None, None
            if written == body and index not in self._lists:
                reading = _reading(body, self._decimal if row is None else ".")
                value = None if reading is None else reading[0]
                if " " in body:
                    value, others = None, None if value is None else [value]
                elif self._decimal is None and row is None and (swapped := _swapped(body, None)) is not None:
                    others = [swapped[0]]
                    whole, fraction = (swapped[0], None) if swapped[1] == 0 else (None, swapped[0])
            else:
                number = self._number(index)
                value = None if number is None or not number.firm else number.value
                if number is not None:
                    kind, mark = number.kind, number.mark
                if number is not None and (number.swapped or not number.firm):
                    others = [*([] if number.firm else [number.value]), *(number.swapped or ())[:1]]
                    whole, fraction = number.swapped[0] if _is_open_point(number) else None, _as_fraction(number)
            if others and index not in self._lists and (" " in body or not body):
                found.setdefault((f"blank {kind}", self._group[index]), {}).setdefault("", []).append(
                    (others[0], index)
                )
            if others and kind == "number":
                found.setdefault(("open", self._group[index]), {}).setdefault("", []).extend(
                    (other, index) for other in others
                )
            if index in self._lists and number is not None and _is_perhaps_decimal(number):
                found.setdefault((f"list {kind}", self._group[index]), {}).setdefault("", []).append(
                    (number.value, index)
                )
            if whole is not None:
                found.setdefault((f"whole {kind}", self._group[index]), {}).setdefault(mark, []).append((whole, index))
            if fraction is not None:
                scaled = number is not None and number.bare
                ways = found.setdefault((f"comma {kind}", self._group[index]), {})
                ways.setdefault("" if scaled else ",", []).append((fraction, index))
            if value is not None and number is not None and kind == "number":
                for name, other in (("letter", with_letter(number)), ("scaled", by_scale(number))):
                    if other is not number:
                        ways = found.setdefault((name, self._group[index]), {}).setdefault(other.mark, [])
                        ways += [(value, index) for value in (other.value, *(other.swapped or ())[:1])]
            if value is not None:
                mark = _OPEN_POINT if whole is not None else mark
                found.setdefault((kind, self._group[index]), {}).setdefault(mark, []).append((value, index))
        # The kinds that the text has, and "-" if some number is negative.
        self._kinds = {kind for kind, _ in found}
        self._kinds |= (
            {"-"}
            if any(value.is_signed() for marks in found.values() for ways in marks.values() for value, _ in ways)
            else set()
        )
        sizes: _Sizes = {}
        for kind, group in sorted(found):
            marks = found[kind, group]
            for ways in marks.values():
                ways.sort()
            every = (
                next(iter(marks.values()))
                if len(marks) == 1
                else sorted(way for ways in marks.values() for way in ways)
            )
            for mark, ways in (*marks.items(), (None, every)):
                sized = sizes.setdefault(kind, {}).setdefault(group, {})
                sized[mark] = [value for value, _ in ways], [index for _, index in ways]
        return sizes

    def _place(self, index: int) -> tuple[int, int]:
        """Where a way to write a number stands first."""
        written, body, row, inside = self._written[index]
        if index in self._composed:
            return self._composed[index].start, self._composed[index].end
        if row is not None:
            start = self._row(row) + inside
            return start, start + len(written)
        pattern, plain = _pattern_of(body), written.lstrip(_SIGNS)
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
                        and (
                            written not in self._ways_of_lists
                            or _special_kind(match, self._decimal) == self._lists.get(index, 0)
                        )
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

        def is_apart(match: re.Match[str]) -> bool:
            at = bisect.bisect_right(starts, match.start()) - 1
            return at < 0 or match.start() >= dates[at].end

        found = [
            (name.start(), name.end(), _MONTH_NUMBERS[name.group().rstrip(".").lower()])
            for name in filter(is_apart, _MONTH_NAME.finditer(self.text))
            if not self.text[max(0, name.start() - 1) : name.start()].isalnum()
        ]
        found += [(sign.start(), sign.end(), int(sign[1])) for sign in filter(is_apart, _CJK_MONTH.finditer(self.text))]
        for start, end, month in sorted(found):
            self._parts.setdefault((None, month, None), (start, end))

    def _find_days(self) -> None:
        """The days without a month of their own that stand close to a date, in its month."""
        days = [(day.start(), day.end(), int(day[1])) for day in _DAY_ALONE.finditer(self._undated)]
        if not days:
            return
        starts = [start for start, _, _ in days]
        seen: dict[tuple[int | None, int], int] = {}  # up to where the days were gone through for a month
        for date in self._moments.all:
            if date.kind != "date":
                continue
            year, month, _ = date.value
            at, last = seen.get((year, month), 0), date.end + _CLOSE
            at = max(at, bisect.bisect_left(starts, date.start - _CLOSE))
            while at < len(days) and days[at][1] <= last:
                start, end, day = days[at]
                self._parts.setdefault((year, month, day), (start, end))
                at += 1
            seen[year, month] = at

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
