#!/usr/bin/env python3
"""What a text says in words, and the numbers that it writes in a form of its own.

``_core_numbers`` reads digits. Writers restate a number in many other ways: "two weeks" for 14 days, "one in four" for
25 %, "the bicentenary" for 200 years, "5 ft 10 in" for 1.78 m, ``2.5 × 10⁴`` for 25,000 and "令和5年" for 2023. What is read
here is never taken for certain. It only keeps a right claim from being called wrong, so what comes of it is a doubt.

``Words`` is one text, and ``Said`` answers for several. English, French, German, Russian and Spanish are read, and
Chinese and Japanese as far as their signs go.
"""

from __future__ import annotations

import functools
import itertools
import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from _core_numbers import (
    _AFTER_CURRENCY,
    _ARITHMETIC,
    _CJK_DIGITS,
    _CURRENCY_BEHIND,
    _DEGREES,
    _MEASURE,
    _MONTH_NAME,
    _MONTH_NUMBERS,
    _SIGNS_OF_ONES,
    _SPACELESS_SIGNS,
    _SUPERSCRIPTS,
    _TENS,
    _UNIT_TABLE,
    _UNITS,
    _UNITS_BY_SIGN,
    _WORDS_BY_NUMBER,
    BEFORE_AMOUNT,
    NUMBER_WORDS,
    SPACELESS,
    Number,
    _amount,
    _any_of,
    _as_whole,
    _in_ascii,
    _in_signs,
    _in_unit,
    _is_year,
    _ordinal_words,
    _ranges_meant,
    _roman,
    _rounding_range,
    _unit_of,
    read_numbers,
    rounds_to,
)

# --------------------------------------------------------------------------- reading


# What a text says in words: "two weeks", "half an hour", "eineinhalb Jahre", "半年". First how many there are of a unit.
_COUNTS = {
    Decimal(1): r"an?|one|ein(?:e[nmrs]?)?|une?|un[oa]|од(?:ин|н[аоиу]|ного|ной|ним|ном)",
    Decimal(2): rf"{_WORDS_BY_NUMBER[2]}|двух|двумя?|a\s(?:couple|pair)\sof",
    Decimal(3): rf"{_WORDS_BY_NUMBER[3]}|тр[её]х|тр[её]м|тремя",
    Decimal(4): rf"{_WORDS_BY_NUMBER[4]}|четыр[её]х|четыр[её]м|четырьмя",
    Decimal(5): rf"{_WORDS_BY_NUMBER[5]}|пятью|пяти",
    Decimal(6): rf"{_WORDS_BY_NUMBER[6]}|шестью|шести",
    Decimal(7): rf"{_WORDS_BY_NUMBER[7]}|семью|семи",
    Decimal(8): rf"{_WORDS_BY_NUMBER[8]}|восемью|восьми",
    Decimal(9): rf"{_WORDS_BY_NUMBER[9]}|девятью|девяти",
    Decimal(10): rf"{_WORDS_BY_NUMBER[10]}|десятью|десяти",
    Decimal(11): rf"{_WORDS_BY_NUMBER[11]}|одиннадцати|once(?=\s(?:de\scada|pacientes|personas|segundos|minutos|horas|días|semanas|meses|años|décadas|siglos|veces)\b)|(?<=\bcada\s)once",
    Decimal(12): rf"{_WORDS_BY_NUMBER[12]}|двенадцати",
    Decimal("1.5"): "anderthalb|eineinhalb|полтор[аы]|полутора",
    Decimal("2.5"): "zweieinhalb", Decimal("3.5"): "dreieinhalb", Decimal("4.5"): "viereinhalb", Decimal("5.5"): "fünfeinhalb",
    **{Decimal(value): word for word, value in NUMBER_WORDS.items() if value > 12 and word != "hundred"},
}  # fmt: skip
_A_COUNT = "|".join(
    [rf"(?:{_any_of(_TENS)})[\s-]{{1,3}}(?:{_any_of(_UNITS)})", *(words for _, words in sorted(_COUNTS.items(), reverse=True))]
)
_COUNT_ALONE = re.compile(
    rf"(?<!\w)(?:(?:{_any_of(_TENS)})[\s-]{{1,3}}(?:{_any_of(_UNITS)})|{'|'.join(words for count, words in _COUNTS.items() if count > 1)})(?!\w)"
)
_PARTS_OF_ONE = {
    Decimal("0.5"): r"(?:an?\s|one\s)?half[\s-](?:an?[\s-]|the\s)?|(?:eine[nmrs]?\s)?halb(?:e[nmrs]?\s)?|(?:une?\s)?demie?[\s-]|medi[oa]\s|полу?\s?",
    Decimal("0.25"): r"(?:an?\s|one\s)?quarter[\s-](?:of\san?\s)?|(?:eine[nmrs]?\s)?viertel[\s-]?|(?:un\s)?quart\sd(?:['’]|e\s)|(?:un\s)?cuarto\sde\s|четверть\s",
    Decimal("0.75"): r"three[\s-]quarters?[\s-](?:of\san?\s)?|(?:eine[nmrs]?\s)?drei[\s-]?viertel[\s-]?|trois\squarts\sd(?:['’]|e\s)|tres\scuartos\sde\s|три\sчетверти\s",
}
_AND_A_PART = {
    Decimal("0.5"): r"and\s(?:a|one)[\s-]half|und\seine?\shalbe|et\sdemie?|y\smedi[oa]|с\sполовиной",
    Decimal("0.25"): r"and\sa\squarter|et\squart|y\scuarto|с\sчетвертью",
    Decimal("0.75"): r"and\sthree[\s-]quarters",
}
_ENTIRE = r"full|whole|entire|single|calendar|further|additional|more|ganze[nmrs]?|volle[nmrs]?|weitere[nmrs]?|enti[eè]re?|complet[eo]?|целы[йх]|полны[йх]"
_SAID_UNIT = (
    rf"(?:(?-i:{_any_of(re.escape(sign) for sign in _UNITS_BY_SIGN if sign not in _SPACELESS_SIGNS and len(sign) > 1)})"
    rf"|{'|'.join(row[3] for row in _UNIT_TABLE if row[3])}|an)"  # "un an et demi"
)
_JOINED_UNIT = r"(?:stünd|täg|wöch|monat|jähr)ig\w{0,2}|(?:час|днев|недел|месяч|лет|минут)\w{0,2}н\w{2,3}|годов\w{2,3}|летн\w{2,3}"
_OF_JOINED_UNITS = {
    "stünd": ("time", 3600), "täg": ("time", 86400), "wöch": ("time", 604800), "monat": ("months", 1), "jähr": ("months", 12),
    "час": ("time", 3600), "днев": ("time", 86400), "недел": ("time", 604800), "месяч": ("months", 1), "лет": ("months", 12),
    "минут": ("time", 60), "годов": ("months", 12),
}  # fmt: skip
# What happens each day takes place every 24 hours, and a fortnight has two weeks.
_SAID_ALONE = {
    ("time", 86400, 1): r"daily|täglich\w{0,2}|quotidien\w*|diari(?:[oa]s?|amente)|ежедневн\w+|сутки|毎日|每天|每日",
    ("time", 3600, 1): r"hourly|stündlich\w{0,2}|ежечасн\w+|毎時|每小时",
    ("time", 3600, 24): r"a?round[\s-]the[\s-]clock|(?:day|tag|jour|día)\s(?:and|und|et|y)\s(?:night|nacht|nuit|noche)|rund\sum\sdie\suhr|круглосуточн\w*|全天候|昼夜",
    ("time", 604800, 1): r"weekly|wöchentlich\w{0,2}|hebdomadaire\w*|semanal\w*|еженедельн\w+|毎週|每周|每週",
    ("time", 604800, 2): r"fortnights?|fortnightly|quinzaine|quincenal?\w*",
    ("months", 1, 1): r"monthly|monatlich\w{0,2}|mensuel\w*|mensual\w*|ежемесячн\w+|毎月|每月",
    ("months", 1, 3): r"quarterly|vierteljähr\w+|trimestriel\w*|trimestral\w*|ежеквартальн\w+",
    ("months", 1, 6): r"semi-?annual(?:ly)?|halbjähr\w+|semestriel\w*|semestral\w*|полугод\w+",
    ("months", 12, 1): r"yearly|annual(?:ly)?|jährlich\w{0,2}|annuel\w*|anual\w*|ежегодн\w+|毎年|每年",
}
# Russian has no article, and Spanish leaves it out in "hora y media".
_ONE_OF_A_UNIT = r"час|день|неделю|месяц|год|минуту|секунду|век|столетие|десятилетие|километр|метр|тонну|килограмм"
_SIGNS_OF_COUNTS = "一二两兩三四五六七八九十"
_UNITS_IN_SIGNS = {
    "日": ("time", 86400), "週": ("time", 604800), "星期": ("time", 604800), "钟头": ("time", 3600), "年": ("months", 12),
    "月": ("months", 1), "世纪": ("months", 1200), "世紀": ("months", 1200), "刻钟": ("time", 60), "刻鐘": ("time", 60),
    **{sign: (kind, size) for kind, size, signs, _ in _UNIT_TABLE for sign in signs.split() if sign in _SPACELESS_SIGNS},
}  # fmt: skip
_SAID = re.compile(
    rf"(?<!\w)(?:(?P<part>{'|'.join(_PARTS_OF_ONE.values())})(?P<of>{_SAID_UNIT})"
    rf"|(?P<count>{_A_COUNT})(?:[\s-](?P<and>{'|'.join(_AND_A_PART.values())}))?(?:\s(?:{_ENTIRE}))?[\s-](?P<unit>{_SAID_UNIT})"
    rf"(?:\s(?P<behind>{'|'.join(_AND_A_PART.values())}))?"
    rf"|(?P<stem>halb|полу|{_A_COUNT})(?P<joined>{_JOINED_UNIT})"
    rf"|(?P<alone>{'|'.join(_SAID_ALONE.values())})"
    rf"|(?P<one>{_ONE_OF_A_UNIT}|(?:hora|día|semana|mes|año|década|siglo)(?=\sy\smedi[oa]\b)|(?:minute|hour|day|week|month|year|decade|century)(?=[\s-]long\b))(?:\s(?P<more>y\smedi[oa]))?)"
    rf"(?![^\W{SPACELESS}])"
    rf"|(?P<cjk_half>半)(?!分(?![钟鐘間]))(?:[个個])?(?P<cjk_of>{_any_of(_UNITS_IN_SIGNS)})"
    rf"|(?P<quarter>四半世紀)|(?P<digits>\d{{1,3}})(?:\s(?P<digits_and>{'|'.join(_AND_A_PART.values())})\s(?P<digits_of>{_SAID_UNIT})(?!\w)"
    rf"|\s(?P<digits_unit>{_SAID_UNIT})\s(?P<digits_behind>{'|'.join(_AND_A_PART.values())})(?!\w)"
    rf"|[个個]?半(?P<digits_sign>{_any_of(_UNITS_IN_SIGNS)})|(?P<digits_half>{_any_of(_UNITS_IN_SIGNS)})の?半)"
    rf"|(?P<cjk>[{_SIGNS_OF_COUNTS}]{{1,3}})[个個]?(?P<cjk_and>半)?(?P<cjk_unit>{_any_of(_UNITS_IN_SIGNS)})(?P<cjk_behind>の?半)?"
    rf"|(?P<cjk_alone>毎[日時週月年]|每(?:天|日|小时|周|週|月|年))",
    re.IGNORECASE,
)
_SaidAmount = tuple[str, Decimal, Decimal, int, int]  # what it measures, the size of the unit, how many, and its place


@functools.lru_cache(maxsize=1024)
def _said_by(ways: str, word: str) -> Any:
    """What a word stands for in one of the tables above."""
    tables: dict[str, dict[Any, str]] = {"count": _COUNTS, "part": _PARTS_OF_ONE, "and": _AND_A_PART, "alone": _SAID_ALONE}
    return next((value for value, words in tables[ways].items() if re.fullmatch(words, word, re.IGNORECASE)), None)


def _count_said(words: str) -> Decimal:
    """What "two", "anderthalb" and "twenty-four" are."""
    if words.casefold() == "once":  # met only in front of or behind a Spanish word
        return Decimal(11)
    count = _said_by("count", words)
    return functools.reduce(_ARITHMETIC.add, (_said_by("count", word) for word in re.split(r"[\s-]+", words))) if count is None else count


def _unit_said(written: str) -> tuple[str, Decimal]:
    return ("months", Decimal(12)) if written.casefold() == "an" else _unit_of(written)


def _amounts_said(text: str) -> list[_SaidAmount]:
    """The amounts with a unit that a text has in words."""
    return [
        (*_amount_said({name: said for name, said in match.groupdict().items() if said is not None}), *match.span())
        for match in _SAID.finditer(text)
    ]


def _amount_said(said: dict[str, str]) -> tuple[str, Decimal, Decimal]:
    """What the named parts of a match of ``_SAID`` say together."""
    if "part" in said:
        return *_unit_said(said["of"]), _said_by("part", said["part"])
    if "count" in said:
        more = [_said_by("and", said[name]) for name in ("and", "behind") if name in said]
        return *_unit_said(said["unit"]), functools.reduce(_ARITHMETIC.add, more, _count_said(said["count"]))
    if "stem" in said:
        stem, joined = said["stem"].casefold(), said["joined"].casefold()
        kind, size = next(unit for start, unit in _OF_JOINED_UNITS.items() if joined.startswith(start))
        return kind, Decimal(size), Decimal("0.5") if stem in ("halb", "полу") else _count_said(stem)
    if "alone" in said or "cjk_alone" in said:
        kind, size, count = _said_by("alone", said.get("alone") or said["cjk_alone"])
        return kind, Decimal(size), Decimal(count)
    if "one" in said:
        return *_unit_of(said["one"]), Decimal("1.5") if "more" in said else Decimal(1)
    if "quarter" in said:
        return "months", Decimal(12), Decimal(25)
    if "digits" in said:
        part = said.get("digits_and") or said.get("digits_behind")
        count = _ARITHMETIC.add(Decimal(_in_ascii(said["digits"])), _said_by("and", part) if part else Decimal("0.5"))
        if (unit := said.get("digits_of") or said.get("digits_unit")) is not None:
            return *_unit_said(unit), count
        kind, size = _UNITS_IN_SIGNS[said.get("digits_sign") or said["digits_half"]]
        return kind, Decimal(size), count
    kind, size = _UNITS_IN_SIGNS[said.get("cjk_of") or said["cjk_unit"]]
    whole = _in_signs(said["cjk"].translate(_TWO_IN_SIGNS)) if "cjk" in said else 0
    count = _ARITHMETIC.add(whole, Decimal("0.5") if {"cjk_half", "cjk_and", "cjk_behind"} & said.keys() else 0)
    quarters = (said.get("cjk_of") or said["cjk_unit"])[0] == "刻"  # of an hour, which are minutes here
    return kind, Decimal(size), _ARITHMETIC.multiply(count, 15) if quarters else count


# A height of two numbers, of which the second one has no unit that is one elsewhere: "5 ft 10 in", "5'10", "1 m 85".
_HEIGHT = re.compile(
    r"(?<![\w.,])(?:(?P<feet>\d{1,2})(?:\s?(?:ft\.?|feet|foot)[\s-](?:and\s)?|-(?:foot|ft)-|\s?['′’]\s?)(?P<inches>\d{1,2}(?:\.\d)?)(?!\d|['′’]\d|\s?(?:ft|feet))"
    r"|(?P<metres>[12])\s?m\s?(?P<centimetres>\d\d)(?!\d|[.,]\d|\s?m))",
    re.IGNORECASE,
)
_BETWEEN_TWO_UNITS = re.compile(r",?\s?(?:(?:and|und|et|y|и)\s)?")


def _amounts_of_two(text: str, numbers: list[Number], said: list[_SaidAmount]) -> list[_SaidAmount]:
    """The amounts that a text gives with two units, each in the smaller one: "2 years and 6 months", "7 lb 4 oz"."""
    found: list[_SaidAmount] = []
    for match in _HEIGHT.finditer(text):
        large, small, size, factor = ("feet", "inches", "0.0254", 12) if match["feet"] else ("metres", "centimetres", "0.01", 100)
        count = _ARITHMETIC.add(int(match[large]) * factor, Decimal(match[small]))
        found.append(("length", Decimal(size), count, *match.span()))
    parts = list(said)
    for number in numbers:
        if number.unit is not None and number.kind == "number" and (unit := _MEASURE.match(text, number.end)) is not None:
            parts.append((*number.unit, number.value.copy_abs(), number.start, unit.end()))
    whole: _SaidAmount | None = None
    for part in sorted(parts, key=lambda part: part[3]):
        kind, size, count, start, end = part
        if whole is not None and whole[0] == kind and size < whole[1] and _BETWEEN_TWO_UNITS.fullmatch(text, whole[4], start):
            whole = kind, size, _ARITHMETIC.add(_in_unit(size, _amount(whole[1], whole[2])), count), whole[3], end
            found.append(whole)
        else:
            whole = part
    return found


_TWO_IN_SIGNS = str.maketrans("两兩", "二二")
# "One in four", "three out of five patients", "un adulte sur quatre", "jeder vierte", "四人に一人" and "每四人中就有一人". The
# whole can stand in digits, and a year is none.
_WHOLES = {
    Decimal(100): r"(?:an?\s|one\s)?hundred|hundert|cent|cien|ста", Decimal(1000): r"(?:an?\s|one\s)?thousand|tausend|mille|mil|тысячи",
    Decimal(1_000_000): r"(?:an?\s|one\s)?million|einer\smillion|un\smillion|un\smillón|миллиона",
}  # fmt: skip
_A_WHOLE = rf"(?:{'|'.join(_WHOLES.values())}|{_A_COUNT}|\d{{1,3}}(?:[,.\s]?000){{0,3}}|\d{{1,3}})(?!\w|[.,]\d)"
_OF_EACH = r"\s(?:(?:every|each|the|den|der|les|cada|los|las)\s)?"
_SHARE_IN_WORDS = re.compile(
    rf"(?<!\w)(?:(?P<part>{_A_COUNT}|\d{{1,3}})(?:\s[^\W\d_]++){{0,3}}?\s(?:in|out\sof|aus|unter|sur|de(?=\scada)|на){_OF_EACH}(?P<whole>{_A_WHOLE})"
    rf"|(?P<part_of>{_A_COUNT}|\d{{1,3}})\s(?:of|von|de|из){_OF_EACH}(?P<whole_of>{_A_WHOLE}))"
    rf"|(?P<ten>[{_SIGNS_OF_COUNTS}]{{1,3}})人[にの中](?:うち)?(?P<of_ten>[{_SIGNS_OF_COUNTS}]{{1,3}})人"
    rf"|每(?P<each>[{_SIGNS_OF_COUNTS}]{{1,3}})[个個名位人][^。，,]{{0,8}}?(?:有|就)[^。，,]{{0,3}}?(?P<of_each>[{_SIGNS_OF_COUNTS}]{{1,3}})"
)
_EACH = re.compile(r"\b(?:every|jede[rsnm]?|кажд\w{2,3}|cada)\s")


# "Three hundredths", "quatre dixièmes", "三成", "3割" and "七折", which leaves 70 %, and parts of a group that is ordered.
_TENTHS = re.compile(
    rf"(?<!\w)(?P<count>{_A_COUNT})[\s-]?(?:(?P<tenths>tenths?|zehntel|dixièmes?|décimas?|десят(?:ых|ая))"
    r"|(?P<hundredths>hundredths?|hundertstel|centièmes?|centésimas?|сот(?:ых|ая))"
    r"|(?P<thousandths>thousandths?|tausendstel|millièmes?|milésimas?|тысячн(?:ых|ая)))(?!\w)"
    rf"|(?P<signs>[{_SIGNS_OF_ONES}两兩]|\d(?:\.\d)?)(?P<of_ten>[成割折])(?:(?P<more>[{_SIGNS_OF_ONES}\d])分)?"
)
_PARTS_IN_ORDER = {Decimal("0.1"): r"d[eé]ciles?|dezil\w*", Decimal("0.2"): r"quintiles?|quintil\w*", Decimal("0.25"): r"quartiles?|quartil\w*"}


def _tenths_said(text: str) -> list[Decimal]:
    found = []
    for match in _TENTHS.finditer(text):
        if match["count"] is not None:
            shift = 1 if match["tenths"] else 2 if match["hundredths"] else 3
            found.append(_count_said(match["count"]).scaleb(-shift, _ARITHMETIC))
            continue
        signs = match["signs"].translate(_TWO_IN_SIGNS)
        tenths = Decimal(_in_ascii(signs)) if signs[0].isdecimal() else Decimal(_in_signs(signs))
        more = match["more"] and Decimal(_in_ascii(match["more"]) if match["more"].isdecimal() else _in_signs(match["more"]))
        share = _ARITHMETIC.add(_ARITHMETIC.divide(tenths, 10), _ARITHMETIC.divide(more or 0, 100))
        found += [share, _ARITHMETIC.subtract(1, share)] if match["of_ten"] == "折" else [share]
    return found + [share for share, words in _PARTS_IN_ORDER.items() if re.search(rf"\b(?:{words})\b", text)]


# "Half of", "zwei Drittel", "tres cuartos", "三分の二".
_PARTS_BY_NAME = {
    2: r"half|hälfte|moitié|mitad|половин[аыеу]|半数|一半", 3: r"thirds?|drittel|tiers|tercios?|tercera\sparte|треть|трети",
    4: r"quarters?|fourths?|viertel|quarts?|cuartos?|cuarta\sparte|четверть|четверти", 5: r"fifths?|fünftel|cinquièmes?|quintos?|quinta\sparte|пятых|пятая", 6: r"sixths?|sechstel|sixièmes?|sexta\sparte",
    8: r"eighths?|achtel|huitièmes?|octavos?|octava\sparte",
}  # fmt: skip
_PART_BY_NAME = re.compile(
    rf"(?<!\w)(?:(?P<count>{_A_COUNT})[\s-]?)?(?:{'|'.join(f'(?P<n{under}>{words})' for under, words in _PARTS_BY_NAME.items())})(?![^\W{SPACELESS}])"
    rf"|(?P<under>[{_SIGNS_OF_COUNTS}]{{1,3}}|\d{{1,3}})分[之の](?P<over>[{_SIGNS_OF_COUNTS}]{{1,3}}|\d{{1,3}})"
)
# "Half" is a part without a number in front, as is "le tiers" and "четверть", but "third" and "Viertel" are none.
_STANDS_ALONE = re.compile(r"half|hälfte|moitié|mitad|половин|半|一半|tiers|quart\b|\w+\sparte|трет|четверт")
# In front of a part of a year or of a game: "the second half", "le dernier quart".
_IN_ORDER = re.compile(
    r"\b(?:first|second|third|fourth|last|latter|final|next|this|each|per|erste[nrsm]?|zweite[nrsm]?|dritte[nrsm]?|vierte[nrsm]?|letzte[nrsm]?|jede[rsnm]?"
    r"|premi(?:er|ère)|deuxième|seconde?|troisième|quatrième|derni(?:er|ère)|primera?|segund[oa]|tercera?|último|última|перв\w+|втор\w+|трет\w+|четв[её]рт\w+|последн\w+)\s\Z"
)
_Part = tuple[Decimal, int, int]  # with its place


def _parts_by_name(text: str) -> list[_Part]:
    """The parts that a text in small letters names, as two thirds, with their places."""
    found = []
    for match in _PART_BY_NAME.finditer(text):
        if match["under"] is not None:
            over, under = (_in_signs_or_digits(match[name]) for name in ("over", "under"))
        elif match["count"] is None and (
            not _STANDS_ALONE.match(match.group()) or _IN_ORDER.search(text, max(0, match.start() - 14), match.start()) is not None
        ):
            continue
        else:
            over, under = _count_said(match["count"] or "one"), next(Decimal(part) for part in _PARTS_BY_NAME if match[f"n{part}"])
        if 0 < over < under:
            found.append((_ARITHMETIC.divide(over, under), *match.span()))
    return found


def _in_signs_or_digits(written: str) -> Decimal:
    return Decimal(_in_ascii(written)) if written[0].isdecimal() else Decimal(_in_signs(written.translate(_TWO_IN_SIGNS)))


def _shares_said(text: str) -> list[Decimal]:
    """The shares that a text has in words, as 0.25 for "one in four"."""
    pairs: list[tuple[Any, Any]] = []
    text = text.lower()
    for match in _SHARE_IN_WORDS.finditer(text):
        if match["part"] or match["part_of"]:
            pairs.append((_how_many(match["part"] or match["part_of"]), _how_many(match["whole"] or match["whole_of"])))
        else:
            one, other = (match["of_ten"], match["ten"]) if match["ten"] else (match["of_each"], match["each"])
            pairs.append((_in_signs(one.translate(_TWO_IN_SIGNS)), _in_signs(other.translate(_TWO_IN_SIGNS))))
    for match in _EACH.finditer(text):  # "every fourth patient"
        if (place := _ordinal_words(small=True).match(text, match.end())) is not None:
            pairs.append((1, int(place.lastgroup[1:])))
    return [_ARITHMETIC.divide(part, whole) for part, whole in pairs if part and whole and part < whole] + _tenths_said(text)


# What multiplies: "fourfold", "4 times", "vervierfacht", "cuatro veces", "в четыре раза", "4倍". Twice and three times as much
# have words of their own.
_TIMES_AS_MUCH = re.compile(
    rf"(?<!\w)(?:(?P<count>{_A_COUNT}|\d{{1,4}}(?:[.,]\d+)?)(?:[\s-]?fold(?!\w)|-?fach\w{{0,2}}(?!\w)|\s(?:times|fois|veces|раза?|mal)(?!\w)"
    r"(?!\s(?:an?|per|each|every|daily|weekly|monthly|in\san?|pro|am|im|täglich|wöchentlich|par|por|al|a\sla|в)\b))"  # "three times a day"
    rf"|factor\sof\s(?P<factor>{_A_COUNT}|\d{{1,4}}(?:[.,]\d+)?)(?!\w)|ver(?P<ver>{_A_COUNT})fach\w*"
    rf"|(?P<four>quadrupl\w*|cuadruplic\w*|вчетверо)|(?P<five>quintupl\w*|quintuplic\w*|впятеро)|(?P<ten>décupl\w*))"
    rf"|(?P<signs>[{_SIGNS_OF_COUNTS}]{{1,3}}|\d{{1,4}}(?:\.\d+)?)倍"
)


# "Twice as many", "doubled", "halved": what is so many times something else, but not "double rooms" and "twice a year".
_TWICE = re.compile(
    r"\b(?:twice\s(?:as|the|that|those|this|these|its|their|his|her|what|more)|double\s(?:the|that|this|its|their|what)|doubl(?:ed|es|ing)|halv(?:ed?|es|ing)|verdoppel\w*|doppelt\sso|das\sdoppelte|zweimal\sso|halbier\w*"
    r"|deux\sfois\s(?:plus|moins)|le\sdouble|doubl(?:é\w*|er|ait)|(?:el|al)\sdoble|dobl(?:ó|aron?|ad[oa]s?)|duplic\w+|вдвое|удво[иея]\w*)\b|(?:reduced|cut|fell|dropped)\sby\shalf|翻了?一?番|倍[增増]|[减減]半|半[减減]"
)
_THRICE = re.compile(
    r"\b(?:thrice\s(?:as|the|that)|triple\s(?:the|that|its|their|what)|tripl(?:ed|es|ing)|trebl(?:ed|es|ing)|verdreifach\w*|dreimal\sso|trois\sfois\s(?:plus|moins)|tripl(?:é\w*|er|ait)"
    r"|(?:el|al)\striple|triplic\w+|втрое|утро[ие]\w*)\b"
)
# Behind "four times" and in front of it, where it says how much and not how often.
_THAN_THAT = re.compile(r"\s(?:as|more|less|fewer|higher|lower|larger|bigger|smaller|greater|the|that|those|its|their|his|her|what|plus|moins|más|menos|so|больше|меньше|выше|ниже)\b")
_BY_SO_MUCH = re.compile(r"\b(?:by|um|auf\sdas|в)\s\Z")


def _factors_said(text: str) -> list[tuple[Decimal, bool]]:
    """The factors that a text in small letters has, in words or with digits: 4 for "fourfold" and for "4 times". And whether
    each surely says how much and not how often."""
    factors = []
    for match in _TIMES_AS_MUCH.finditer(text):
        written = match["count"] or match["factor"] or match["ver"] or match["signs"]
        if written is None:
            factors.append((Decimal({"four": 4, "five": 5, "ten": 10}[match.lastgroup]), True))
            continue
        if written[0].isdecimal():
            factor = Decimal(_in_ascii(written).replace(",", "."))
        else:
            factor = Decimal(_in_signs(written.translate(_TWO_IN_SIGNS))) if match["signs"] else _count_said(written)
        often = match["count"] is not None and match.group().endswith(("times", "fois", "veces", "раз", "раза", "mal"))
        factors.append((factor, not often or _THAN_THAT.match(text, match.end()) is not None or _BY_SO_MUCH.search(text, max(0, match.start() - 9), match.start()) is not None))
    return factors


def _how_many(written: str) -> Decimal | None:
    """The number that a word or some digits say, and nothing for a year."""
    if written[0].isdecimal():
        digits = re.sub(r"\D", "", written)
        return None if _is_year(digits) else Decimal(digits)
    whole = next((value for value, words in _WHOLES.items() if re.fullmatch(words, written, re.IGNORECASE)), None)
    return whole or _count_said(written)


# How often a year something takes place, or a day if hourly: "52 times a year" for "weekly".
_HOW_OFTEN = {
    12: r"monthly|monatlich\w*|mensuel\w*|mensual\w*|ежемесячн\w+|every\smonth|毎月|每月", 24: r"hourly|stündlich\w*|every\shour|ежечасн\w+", 26: r"fortnightly|biweekly|every\s(?:two\sweeks|other\sweek)",
    52: r"weekly|wöchentlich\w*|hebdomadaire\w*|semanal\w*|еженедельн\w+|(?:each|every|jede)\s(?:week|woche)|毎週|每周", 365: r"daily|täglich\w*|quotidien\w*|(?:each|every)\sday|jeden\stag|ежедневн\w+|毎日|每天",
}  # fmt: skip
_TIMES_BEHIND = re.compile(
    r"\s?(?:times|issues?|editions?|weeks|days|months|mal|ausgaben|wochen|tage|fois|numéros|veces|números|раз\b|выпуск\w*|回|次|号)", re.IGNORECASE
)
# What names a percentage and no number: "a majority" for 50 %.
_NAMED_SHARES = {10: r"(?:double|two)[\s-](?:digit|figure)|zweistellig\w*|deux\schiffres|dos\s(?:dígitos|cifras)|двузначн\w+|两位数|二桁|2桁", 50: r"majorit\w+|mehrheit\w*|mayoría|большинств\w+|[过過]半"}
# Numbers that have a name: how old an octogenarian is, how many years a bicentenary closes, and from where on a number has two
# digits.
_NAMED_NUMBERS = {
    10: r"(?:double|two)[\s-](?:digit|figure)|zweistellig\w*|deux\schiffres|dos\s(?:dígitos|cifras)|двузначн\w+|两位数|二桁|2桁", 13: r"teen(?:s|age\w*)\b", 19: r"teen(?:s|age\w*)\b",
    25: r"silver\s(?:wedding|jubilee|anniversary)|silber(?:hochzeit|ne\w?\s\w+)|noces\sd['’]argent|bodas\sde\splata|серебрян\w+\s(?:свадьб|юбиле)\w+|[銀银]婚",
    30: r"而立", 40: r"quadrag[eé]n\w+|不惑", 50: r"quinquag[eé]n\w+|cinquantenaire|cincuentenario|golden\s(?:wedding|jubilee|anniversary)|goldene\w?\shochzeit|noces\sd['’]or|bodas\sde\soro|золот\w+\s(?:свадьб|юбиле)\w+|金婚|知天命",
    60: r"sexag[eé]n\w+|diamond\s(?:wedding|jubilee|anniversary)|diamantene\w?\shochzeit|noces\sde\sdiamant|bodas\sde\sdiamante|花甲|[還还][暦历]",
    70: r"septuag[eé]n\w+|古稀", 77: r"喜寿", 80: r"octog[eé]n\w+|傘寿|耄耋", 88: r"米寿", 90: r"nonag[eé]n\w+|卒寿", 99: r"白寿",
    100: r"centen(?:ary|arian|aire|ario|nial)\w*|hundertjahr\w*|столети\w+|столетн\w+|(?:three|triple)[\s-](?:digit|figure)|dreistellig\w*|三位数",
    150: r"sesquicentenn?\w+", 200: r"bicentenn?\w+|zweihundertjahr\w*|двухсотлет\w+", 300: r"t(?:ri|er)centenn?\w+|dreihundertjahr\w*|тр[её]хсотлет\w+",
    500: r"quincentenn?\w+|fünfhundertjahr\w*|пятисотлет\w+",
    1000: r"millenni?\w+|millénaires?|milenari\w+|тысячелет\w+|four[\s-]figure|vierstellig\w*", 10_000: r"five[\s-]figure|fünfstellig\w*",
    100_000: r"six[\s-]figure|sechsstellig\w*", 1_000_000: r"seven[\s-]figure|siebenstellig\w*",
}  # fmt: skip
# How many are together, which a number can multiply: "два десятка", "trois douzaines".
_GROUPS_OF = {
    8: r"huitaines?", 10: r"dizaines?|decenas?|десят(?:ок|ка|ке|ков)", 12: r"dozens?|dutzend|douzaines?|docenas?|дюжин\w*", 15: r"quinzaines?|quincenas?", 20: r"vingtaines?|veintenas?|(?<=\ba\s)score\sof(?!\s\d)", 30: r"trentaines?|treintenas?",
    40: r"quarantaines?|cuarentenas?", 50: r"cinquantaines?|cincuentenas?", 60: r"soixantaines?", 100: r"centaines?|centenar(?:es)?|centenas?|сот(?:ня|ни|ен)", 1000: r"milliers?|millar(?:es)?",
}  # fmt: skip
_A_GROUP = re.compile(
    rf"(?<!\w)(?:(?P<times>{_A_COUNT})\s)?(?:{'|'.join(f'(?P<n{value}>{words})' for value, words in _GROUPS_OF.items())})(?!\w)"
)
_ALL_OF_THEM = re.compile(
    r"\b(?:all|every|each|entire\w*|whole|always|complete\w*|unanim\w*|alle[nrsm]?|jede[rsnm]?|sämtlich\w*|ganze\w?|vollständig\w*|einstimmig\w*"
    r"|tou(?:s|tes?|t)|enti[eè]r\w*|tod[oa]s?|enter[oa]s?|вс(?:е|ех|ем|еми|его|я|ю|ё)|кажд\w+|полност\w+|единогласн\w+)\b|全(?:部|员|員|体|體|て|都)|[们們人者員员家]都|皆|すべて|所有",
    re.IGNORECASE,
)
_NONE_OF_THEM = re.compile(
    r"\b(?:none|no|nobody|never|kein\w*|niemand\w*|aucun\w*|nul\w*|personne|ningun\w*|ningún|nadie|ни|нет|никто|никак\w+"
    r"|unchanged|flat|unverändert\w*|inchangé\w*|sin\scambios|без\sизменений)\b|没有|無|なし|ない|横ばい|持平|不变",
    re.IGNORECASE,
)


_NAME_OF_NUMBER, _NAME_OF_SHARE, _NAME_OF_OFTEN = (
    {value: re.compile(rf"(?<![^\W{SPACELESS}])(?:{words})") for value, words in names.items()} for names in (_NAMED_NUMBERS, _NAMED_SHARES, _HOW_OFTEN)
)
_MAY_BE_GROUPS = frozenset(
    int(product) for size in _GROUPS_OF for count in _COUNTS if (product := _ARITHMETIC.multiply(count, size)) == product.to_integral_value()
)
# One of these stands in every name of a group, which is seen faster than by looking for the names.
_OF_GROUPS = ("aine", "dozen", "dutzend", "ocena", "ecena", "quincena", "einten", "enten", "десят", "дюжин", "сот", "millier", "millar", "score of")


def _groups_said(text: str) -> frozenset[int]:
    """How many a text says with the word for a group: 15 for "une quinzaine", and 20 for "два десятка"."""
    small = text.lower()
    if not any(part in small for part in _OF_GROUPS):
        return frozenset()
    found = set()
    for match in _A_GROUP.finditer(small):
        size = next(value for value in _GROUPS_OF if match[f"n{value}"] is not None)
        found.add(size if match["times"] is None else int(_ARITHMETIC.multiply(_count_said(match["times"]), size)))
    return frozenset(found)


# "2.5 × 10⁴", "3 x 10^11", "48°30′", "3.5 lakh" and "令和5年".
_TIMES_POWER_OF_TEN = re.compile(
    r"(?<![\w.,])(?P<factor>\d{1,4}(?:[.,]\d{1,9})?)\s?[×xX·⋅∙*]\s?10(?:\^\{?(?P<plain>[-−–+]?\d{1,2})\}?|(?P<raised>[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]{1,2}))(?!\d)"
)
_DEGREES_AND_MINUTES = re.compile(r"(?<![\d.,])(?P<degrees>\d{1,3})\s?°\s?(?P<minutes>[0-5]?\d)\s?['′’](?:\s?(?P<seconds>[0-5]?\d)\s?(?:[\"″”]|''))?")
# "Super Bowl XXXIV", "Ludwig XIV.", but not CI, CV and the like, which are other things.
_ROMAN_ALONE = re.compile(r"\b(?:[IVXLC]{3,9}|XV|XX|L[VX])\b")
_BASIS_POINTS_IN_SIGNS = re.compile(r"(?<![\d.,])(?P<points>\d{1,4}(?:\.\d{1,2})?)\s?(?:ベーシスポイント|[个個]?基点|bps?\b)")
_INDIAN_SCALE = re.compile(r"(?<![\w.,])(?P<number>\d{1,3}(?:,\d{2,3})*(?:\.\d{1,4})?)\s(?P<scale>lakhs?|crores?)\b", re.IGNORECASE)
_YEAR_OF_AN_ERA = re.compile(rf"(?P<era>明治|大正|昭和|平成|令和|民[国國])\s?(?P<year>元|\d{{1,2}}|[{_SIGNS_OF_COUNTS}]{{1,3}})年")
_ANOTHER_FORM = re.compile(r"[×·⋅∙°年点]|\d\s?[*xX]\s?10[\^⁻⁺⁰¹²³⁴⁵⁶⁷⁸⁹]|\b[IVXLC]{2}|lakh|crore|ポイント|\dbps?\b|\sbps?\b", re.IGNORECASE)
_BEFORE_AN_ERA = {"明治": 1867, "大正": 1911, "昭和": 1925, "平成": 1988, "令和": 2018, "民国": 1911, "民國": 1911}


def _worked_out(text: str) -> dict[int, Decimal]:
    """The numbers that a text writes in a form of its own, by their places: 25,000 for "2.5 × 10⁴", 48.5 for "48°30′"."""
    do, found = _ARITHMETIC, {}
    for match in _TIMES_POWER_OF_TEN.finditer(text):
        power = (match["plain"] or match["raised"]).translate(_SUPERSCRIPTS)
        found[match.start()] = Decimal(_in_ascii(match["factor"]).replace(",", ".")).scaleb(int(power), do)
    for match in _DEGREES_AND_MINUTES.finditer(text):
        minutes = do.add(int(match["minutes"]), do.divide(int(match["seconds"] or 0), 60))
        found[match.start()] = do.add(int(match["degrees"]), do.divide(minutes, 60))
    for match in _ROMAN_ALONE.finditer(text):
        if value := _roman(match.group()):
            found[match.start()] = Decimal(value)
    for match in _BASIS_POINTS_IN_SIGNS.finditer(text):
        found[match.start()] = Decimal(_in_ascii(match["points"])).scaleb(-2, do)
    for match in _INDIAN_SCALE.finditer(text):
        shift = 5 if match["scale"].casefold().startswith("lakh") else 7
        found[match.start()] = Decimal(_in_ascii(match["number"]).replace(",", "")).scaleb(shift, do)
    for match in _YEAR_OF_AN_ERA.finditer(text):
        year = 1 if match["year"] == "元" else int(match["year"]) if match["year"].isdecimal() else _in_signs(match["year"])
        found[match.start()] = Decimal(_BEFORE_AN_ERA[match["era"]] + year)
    return found


@functools.lru_cache(maxsize=16)
def _powers_of(text: str) -> dict[int, Decimal]:
    """For each number of "2.5 × 10⁴" the product, and for that of 昭和39年 its year, by its place in the text."""
    found = {}
    for match in _TIMES_POWER_OF_TEN.finditer(text):
        product = _worked_out(match.group())[0]
        found |= {match.start(): product, match.group().rindex("10") + match.start(): product}
    for match in _YEAR_OF_AN_ERA.finditer(text):
        found[match.start("year")] = _worked_out(match.group())[0]
    return found


def _full_product(number: Number, text: str) -> Number | None:
    """The product with a power of ten, or the year of an era such as 昭和39年, that a number of ``text`` is a part of, as one
    number."""
    product = _powers_of(text).get(number.start)
    if product is None:
        return None
    return Number(format(product, "f"), number.start, number.end, "number", product, places=-product.as_tuple().exponent)


# Days with a name, and the ones that a text has in words: "the fifth of May", "am ersten Mai", "cinco de mayo", "五月五日".
_NAMED_DAYS = {
    (1, 1): r"new\syear['’]?s\sday|neujahr|(?:jour|premier)\sde\sl['’]an|año\snuevo|元旦|元日",
    (12, 24): r"christmas\seve|heilig(?:er\s)?abend|réveillon\sde\snoël|veille\sde\snoël|nochebuena|平安夜|クリスマスイブ",
    (12, 25): r"christmas(?:\sday)?(?!\seve)|(?:erste[rn]?\s)?weihnachts(?:feier)?tag|jour\sde\snoël|navidad|圣诞节|聖誕節|クリスマス(?!イブ)",
    (12, 31): r"new\syear['’]?s\seve|silvester|saint-sylvestre|nochevieja|大晦日",
}
_DATE_IN_SIGNS = re.compile(
    rf"(?:(?P<year>[一二][〇零○一二三四五六七八九]{{3}})年|(?P<era>明治|大正|昭和|平成|令和)(?P<of_era>元|\d{{1,2}}|[{_SIGNS_OF_COUNTS}]{{1,3}})年)?"
    rf"(?P<month>\d{{1,2}}|[{_SIGNS_OF_COUNTS}]{{1,2}})月(?:(?P<day>\d{{1,2}}|[{_SIGNS_OF_COUNTS}]{{1,3}})日)?"
)


def _number_in_signs(written: str | None) -> int | None:
    if written is None:
        return None
    return 1 if written == "元" else int(written) if written.isdecimal() else _in_signs(written)


def _days_said(text: str) -> set[tuple[int | None, int, int | None]]:
    """The days and months that a text has in words, in signs or by their name, each as the year, the month and the day."""
    found: set[tuple[int | None, int, int | None]] = {
        (None, *day) for day, words in _NAMED_DAYS.items() if re.search(rf"(?<!\w)(?:{words})", text, re.IGNORECASE)
    }
    for match in _DATE_IN_SIGNS.finditer(text):
        year = None if match["year"] is None else int(match["year"].replace("○", "〇").translate(_CJK_DIGITS))
        if match["era"] is not None:
            year = _BEFORE_AN_ERA[match["era"]] + _number_in_signs(match["of_era"])
        found.add((year, _number_in_signs(match["month"]), _number_in_signs(match["day"])))
    for name in _MONTH_NAME.finditer(text):
        month = _MONTH_NUMBERS[name.group().rstrip(".").lower()]
        before = re.search(r"((?:\w+[\s-])?(\w+))(?:\s(?:of|de))?\s\Z", re.sub(r"\s(?:of|de)\s\Z", " ", text[max(0, name.start() - 40) : name.start()]))
        behind = re.match(r"\s(?:the\s)?((\w+)(?:[\s-]\w+)?)", text[name.end() : name.end() + 40])
        for written in filter(None, (before, behind)):
            places = [place for word in written.groups() if (place := _ordinal_words().fullmatch(word)) is not None]
            found |= {(None, month, int(places[0].lastgroup[1:]))} if places else set()
        if before is not None and (count := _said_by("count", before[2])) is not None:
            found.add((None, month, int(count)))  # "le cinq mai", "cinco de mayo"
    return found


# --------------------------------------------------------------------------- asking


@dataclass(frozen=True)
class Words:
    """What one text says in words and in forms of its own. Each part is read once, and only if it is asked for."""

    text: str

    @functools.cached_property
    def small(self) -> str:
        return self.text.lower()

    @functools.cached_property
    def numbers(self) -> list[Number]:
        return read_numbers(self.text)

    @functools.cached_property
    def values(self) -> list[Decimal]:
        """The numbers of the text without their signs, to add or divide. Dates and times are none."""
        return [number.value.copy_abs() for number in self.numbers if number.kind not in ("date", "time")]

    @functools.cached_property
    def other_values(self) -> list[Decimal]:
        """What numbers such as "1.200" are as thousands, where the text does not show its decimal sign, and those that share the
        scale of the next one, such as 1.2 in "from 1.2 to 1.5 million"."""
        whole = [whole.value.copy_abs() for number in self.numbers if (whole := _as_whole(number)) is not None]
        return whole + _with_the_next_scale(self.numbers, self.text)

    @functools.cached_property
    def amounts(self) -> list[_SaidAmount]:
        return _amounts_said(self.text)

    @functools.cached_property
    def amounts_of_two(self) -> list[_SaidAmount]:
        return _amounts_of_two(self.text, self.numbers, self.amounts)

    @functools.cached_property
    def shares(self) -> list[Decimal]:
        return _shares_said(self.text)

    @functools.cached_property
    def parts_by_name(self) -> list[_Part]:
        return _parts_by_name(self.small)

    @functools.cached_property
    def parts(self) -> list[_Part]:
        """The parts such as two thirds and the percentages, with their places. Of each a part of a total can be taken."""
        percents = [(_ARITHMETIC.divide(one.value, 100), one.start, one.end) for one in self.numbers if one.kind == "percent" and 0 < one.value < 100]
        return [*self.parts_by_name, *percents]

    @functools.cached_property
    def factors(self) -> list[tuple[Decimal, bool]]:
        return _factors_said(self.small)

    @functools.cached_property
    def rates(self) -> dict[int, tuple[Decimal, int]]:
        return _rates_in(self.text)

    @functools.cached_property
    def timed(self) -> tuple[list[tuple[Decimal, int]], list[Decimal]]:
        """The amounts of the text with the time for which it gives them, in seconds, also 2 and a week for "twice a week", and
        the other ones."""
        counts = [number for number in self.numbers if number.kind == "number"]
        if _OF_TIMES.search(self.small) is None:
            return [], [number.value.copy_abs() for number in counts]
        times = [_time_of(number, self.text) for number in counts]
        given = [(number.value.copy_abs(), size) for number, size in zip(counts, times, strict=True) if size is not None]
        for match in _SO_OFTEN.finditer(self.small):
            count = Decimal(1 if match["once"] else 2) if match["count"] is None else _count_said(match["count"])
            given.append((count, int(match.lastgroup[1:])))
        for count in itertools.islice(_COUNT_ALONE.finditer(self.small), _MOST_ADDED):  # "two pills a day"
            if (time := _TIME_OF_AN_AMOUNT.match(self.small, count.end())) is not None:
                given.append((_count_said(count.group()), int(time.lastgroup[1:])))
        return given, [number.value.copy_abs() for number, size in zip(counts, times, strict=True) if size is None]

    @functools.cached_property
    def rises(self) -> list[Decimal]:
        """The rises that the text has as a factor, in percent, and the factors themselves: 300 and 400 for "fourfold"."""
        return [_ARITHMETIC.subtract(_ARITHMETIC.multiply(factor, 100), less) for factor, _ in self.factors for less in (100, 0)]

    @functools.cached_property
    def groups(self) -> frozenset[int]:
        return _groups_said(self.text)

    @functools.cached_property
    def forms(self) -> list[Decimal]:
        """The numbers that the text writes in a form of its own, as 25,000 in "2.5 × 10⁴"."""
        return list(_worked_out(self.text).values()) if _ANOTHER_FORM.search(self.text) is not None else []

    @functools.cached_property
    def places(self) -> frozenset[int]:
        """What the words for a place stand for: 13 for "the thirteenth largest city"."""
        return frozenset(int(word.lastgroup[1:]) for word in _ordinal_words(small=True).finditer(self.small))

    @functools.cached_property
    def days(self) -> set[tuple[int | None, int, int | None]]:
        return _days_said(self.text)

    @functools.cached_property
    def runs_of_digits(self) -> int:
        return len(_RUN_OF_DIGITS.findall(self.text))

    @functools.cached_property
    def sums(self) -> dict[str, list[Decimal]]:
        """What all numbers of the text add up to, and two of them in words, what a part of one of them is, as half of 600, or a
        factor makes of it, what it was before a change, and a year that lies some years before or behind another one. And for
        percentages what all of them add up to and what each one, or a share in words, leaves of 100 %."""
        if self.runs_of_digits > 3 * _MOST_ADDED:  # too many numbers, which are not read for this
            return {}
        do, found = _ARITHMETIC, {kind: _total((self,), kind) for kind in ("number", "percent")}
        percents = [number.value for number in self.numbers if number.kind == "percent" and 0 < number.value < 100]
        percents += [do.multiply(share, 100) for share in self.shares]
        if _RATIO.search(self.text) is not None:
            percents += [do.multiply(number.value, 100) for number in self.numbers if _is_ratio(number)]
        if _INDEX.search(self.text) is not None:
            percents += [number.value for number in self.numbers if number.kind == "number" and 20 < number.value < 400]
        found["percent"] += [do.subtract(100, value).copy_abs() for value in percents[:_MOST_ADDED]]
        words = [_count_said(word.group()) for word in itertools.islice(_COUNT_ALONE.finditer(self.small), _MOST_ADDED)]
        for one, other in itertools.combinations(words, 2):
            found["number"] += [do.add(one, other), do.subtract(one, other).copy_abs()]
        counts = [number for number in self.numbers if number.kind == "number"]
        others = [number for number in counts if not _is_year(number.text)]
        totals = [number.value.copy_abs() for number in others] + self.other_values
        changes = [(*part, ways) for part in self.parts[:_MOST_PARTS] if (ways := _change_by(*part, self.small))]
        changed = {start for _, start, _, _ in changes}
        for part in [*self.shares, *(share for share, start, _ in self.parts if start not in changed)][:_MOST_PARTS]:
            for total in totals[:_MOST_PARTS]:  # what a part of it is, what is left, and of what it is the part
                found["number"] += [do.multiply(part, total), do.multiply(do.subtract(1, part), total), do.divide(total, part)]
        found["number"] += _around_a_change(changes, others, self.small)
        found["number"] += _years_apart(self.numbers, self.amounts, self.small)
        factors = [factor for factor, much in self.factors if factor > 1 and much]
        factors += [Decimal(size) for size, words in ((2, _TWICE), (3, _THRICE)) if words.search(self.small) is not None]
        for factor in factors[:_MOST_ADDED]:  # "96, twice as many as before"
            found["number"] += [way(value, factor) for value in self.values[:_MOST_ADDED] for way in (do.multiply, do.divide)]
        return found


@dataclass(frozen=True)
class Said:
    """What several texts say in words and in forms of their own, for questions about all of them at once."""

    texts: tuple[Words, ...]

    @functools.cached_property
    def _amounts(self) -> list[_SaidAmount]:
        return [one for text in self.texts for one in text.amounts]

    @functools.cached_property
    def _amounts_of_two(self) -> list[_SaidAmount]:
        return [one for text in self.texts for one in text.amounts_of_two]

    @functools.cached_property
    def _shares(self) -> list[Decimal]:
        return [one for text in self.texts for one in text.shares]

    @functools.cached_property
    def _parts_by_name(self) -> list[Decimal]:
        return [share for text in self.texts for share, _, _ in text.parts_by_name]

    @functools.cached_property
    def _rises(self) -> frozenset[Decimal]:
        return frozenset(one for text in self.texts for one in text.rises)

    @functools.cached_property
    def _groups(self) -> frozenset[int]:
        return frozenset(one for text in self.texts for one in text.groups)

    @functools.cached_property
    def _places(self) -> frozenset[int]:
        return frozenset(one for text in self.texts for one in text.places)

    @functools.cached_property
    def _forms(self) -> list[Decimal]:
        return [one for text in self.texts for one in text.forms]

    @functools.cached_property
    def _numbers(self) -> list[tuple[Number, str]]:
        return [(number, text.text) for text in self.texts for number in text.numbers]

    @functools.cached_property
    def _sums(self) -> dict[str, list[Decimal]]:
        found = {kind: _total(self.texts, kind) if len(self.texts) > 1 else [] for kind in ("number", "percent")}
        for text in self.texts:
            for kind, sums in text.sums.items():
                found[kind] += sums
        return found

    def in_words(self, number: Number) -> bool:
        """Whether a text has a number in words that are read: "two weeks" for 14 days, "one in four" for 25 %, "nineteenth"
        for 19, and "the fifth of May" for 5 May."""
        if number.kind == "date":
            return self._has_day(*number.value)
        if number.kind == "time":
            return False
        if number.kind == "percent" or (number.kind == "number" and 0 < number.value < 1):
            size = 100 if number.kind == "percent" else 1
            if any(_is_share(number, _ARITHMETIC.multiply(share, size)) for share in (*self._shares, *self._parts_by_name)):
                return True
        if number.kind == "percent":
            if number.value in (0, 100):
                words = _ALL_OF_THEM if number.value else _NONE_OF_THEM
                given = any(one.kind == "percent" for one, _ in self._numbers)
                return not given and any(words.search(text.text) is not None for text in self.texts)
            return self._has_name(number.value, _NAME_OF_SHARE) or (number.value > 100 and number.value in self._rises)
        if number.kind != "number":
            return False
        if self._has_name(number.value, _NAME_OF_NUMBER) or (number.value in _MAY_BE_GROUPS and number.value in self._groups):
            return True
        if 12 < number.value <= 100 and number.value in self._places:
            return True
        return number.unit is not None and _is_one_of(number, self._amounts)

    def _has_name(self, value: Decimal, names: dict[int, re.Pattern[str]]) -> bool:
        """Whether a text calls a number by a name that it has, as "the bicentenary" does for 200."""
        name = names.get(value)
        return name is not None and any(name.search(text.small) is not None for text in self.texts)

    def _has_day(self, year: int | None, month: int, day: int | None) -> bool:
        return any(
            month == other and day in (None, seen) and (year in (None, own) or str(year) in text.text)
            for text in self.texts
            for own, other, seen in text.days
        )

    def in_another_form(self, number: Number) -> bool:
        """Whether a text has a number with two units, as in "5 ft 10 in", as a product with a power of ten, in degrees and
        minutes, in lakh, in basis points, in Roman numerals or as the year of an era."""
        if number.kind == "date":
            return self._is_months_from_a_day(*number.value)
        if (number.unit is not None or number.kind == "time") and _is_one_of(number, self._amounts_of_two):
            return True
        return number.kind != "time" and _is_one(number, self._forms)

    def _is_months_from_a_day(self, year: int | None, month: int, day: int | None) -> bool:
        """Whether a day is so many months or years from one of the texts as they say, or the last one of that time: 1 March 2023
        and 28 February 2023 for "two years from 1 March 2021"."""
        days = [one.value for one, _ in self._numbers if one.kind == "date" and None not in one.value]
        if year is None or day is None or not days:
            return False
        apart = {_ARITHMETIC.multiply(size, count) for kind, size, count, *_ in self._amounts if kind == "months"}
        apart |= {_ARITHMETIC.multiply(one.unit[1], one.value) for one, _ in self._numbers if one.kind == "number" and one.unit and one.unit[0] == "months"}
        mine = (year, month, day)
        return any(
            _months_between(one, other) in apart for other in days for one in (mine, *(_day_after(*mine) if mine > other else ()))
        )

    def adds_up_to(self, number: Number) -> bool:
        """Whether all numbers of a text or of all texts add up to a number, or it is what a percentage leaves of 100."""
        return _is_one(number, self._sums.get(number.kind, []))

    def beside(self, number: Number, text: str) -> bool:
        """Whether what stands beside a number of ``text`` gives it another meaning that a text has: as a part of a rate, "25 per
        1,000" for 2.5 %, as a change of temperature, "by 1.5 °C" for 2.7 °F, for another time, "100 a month" for 1,200 a year,
        or as money, "99 cents" for $0.99."""
        rate, degrees = _rates_in(text).get(number.start), _change_of_degrees(number, text)
        if rate is not None and self._has_rate(*rate):
            return True
        if degrees is not None:
            scale, low, high = degrees
            if any(one.unit is not None and one.unit[0] == scale and low <= one.value.copy_abs() <= high for one, _ in self._numbers):
                return True
        if self._has_for_another_time(number, text):
            return True
        if number.kind == "number" and _TIMES_BEHIND.match(text, number.end) is not None and self._has_name(number.value, _NAME_OF_OFTEN):
            return True
        money = _in_other_money(number, text)
        return money is not None and any(
            one.value == money[0] and one.kind == "number" and (_CENTS_BEHIND.match(of, one.end) if money[1] else one.places == 2)
            for one, of in self._numbers
        )

    def _has_for_another_time(self, number: Number, text: str) -> bool:
        """Whether an amount per month, or per another time, is one of the texts per year. One of both has to say its time
        itself, and for the other one those count that its text names somewhere."""
        if number.kind != "number":
            return False
        own = _time_of(number, text)
        mine = _times_named(text.lower()) if own is None else {own}
        given = [one for words in self.texts for one in words.timed[0]] if mine else []
        if own is not None:
            for words in self.texts:
                times = _times_named(words.small) | {size for _, size in words.timed[0]}
                given += [(value, size) for value in words.timed[1] for size in times]
        exact = _rounding_range(number.value.copy_abs(), number.places)
        # A year has 52 weeks or 365.25 days, and a month 30 days or a little more.
        about = tuple(_ARITHMETIC.multiply(end, some) for end, some in zip(exact, (Decimal("0.985"), Decimal("1.015")), strict=True))
        for value, size in given:
            for time in mine - {size}:
                low, high = exact if (time < _A_MONTH) == (size < _A_MONTH) else about
                if low <= _ARITHMETIC.divide(_ARITHMETIC.multiply(value, time), size) <= high:
                    return True
        return False

    def _has_rate(self, share: Decimal, places: int) -> bool:
        short = share.quantize(Decimal(1).scaleb(-places, _ARITHMETIC), context=_ARITHMETIC)
        if any(rate == share for text in self.texts for rate, _ in text.rates.values()):  # "2.5 per 100"
            return True
        return any(_ARITHMETIC.multiply(one, 100) == share for one in self._shares) or any(
            one.value == share or rounds_to(share, one.value, one.places) or rounds_to(one.value, short, places)
            for one, _ in self._numbers
            if one.kind == "percent"
        )


def _day_after(year: int, month: int, day: int) -> list[tuple[int, int, int]]:
    try:
        following = date(year, month, day) + timedelta(days=1)
    except ValueError:  # 30 February
        return []
    return [(following.year, following.month, following.day)]


def _months_between(one: tuple[int, int, int], other: tuple[int, int, int]) -> int | None:
    """How many whole months two days are apart, or nothing if there are some days more. Two last days of a month are."""
    if one[2] != other[2] and not (_is_last_of_month(one) and _is_last_of_month(other)):
        return None
    return abs((one[0] - other[0]) * 12 + one[1] - other[1]) or None


def _is_last_of_month(day: tuple[int, int, int]) -> bool:
    return any(following[2] == 1 for following in _day_after(*day))


_RATIO = re.compile(
    r"\b(?:risks?|ratios?|odds|hazard|RR|OR|HR|aOR|factors?|multiples?|risiko\w*|verhältnis\w*|faktor\w*|risques?|rapport|facteurs?|riesgos?|razón|cociente|риск\w*|отношени\w+|коэффициент\w*)\b|リスク|倍率|比|风险|風險",
    re.IGNORECASE,
)
_INDEX = re.compile(r"\b(?:ind(?:ex|ices|exes|ice)|índice|индекс)\b|指[数數]", re.IGNORECASE)


def _is_ratio(number: Number) -> bool:
    """Whether a number can be what one value is of another, as in "a relative risk of 0.80"."""
    return number.kind == "number" and number.places > 0 and number.unit is None and not number.mark and 0 < number.value < 4


# What stands between two numbers of which the second one has the scale of both: "from $1.2 to $1.5 billion".
_SCALE_FOLLOWS = re.compile(
    rf"\s?(?:[-–—~～〜至到,/]|\b(?:to|and|or|auf|bis|und|oder|à|et|ou|al?|y|o|до|и|или)\b)\s?(?:{BEFORE_AMOUNT})?", re.IGNORECASE
)


def _with_the_next_scale(numbers: list[Number], text: str) -> list[Decimal]:
    """The numbers of a text that share the scale word behind the next one, in full."""
    found, shift = [], None
    for number, behind in zip(reversed(numbers), [None, *reversed(numbers)], strict=False):
        if number.bare:
            shift = number.value.adjusted() - number.bare[-1].adjusted() if number.value else None
        elif shift and number.kind == "number" and number.unit is None and _SCALE_FOLLOWS.fullmatch(text, number.end, behind.start):
            found.append(number.value.copy_abs().scaleb(shift, _ARITHMETIC))
        else:
            shift = None
    return found


# What makes a percentage or part a rise or a fall, in front of it, "rose by 20%", and right behind it, "20% more". "More than
# 20%" is none.
_RISES_BY, _FALLS_BY = (
    re.compile(rf"(?:\b(?:{words})\b|[{signs}])[^.;\d]{{0,28}}\Z")
    for words, signs in (
        (r"rose|rises?|risen|rising|gr[eo]w\w*|increas\w*|gain\w*|climb\w*|jump\w*|surg\w*|soar\w*|up|added|raised|hiked|lifted|boosted|expand\w*|stieg\w*|gestiegen|steig\w*|anstieg\w*|wuchs\w*|gewachsen|wächst|zunahm\w*|zugenommen|erhöh\w*|verteuer\w*|plus|augment\w*|major\w*|hausse|progress\w*|accru\w*"
         r"|aument\w*|subi\w*|crec\w*|alza|encarec\w*|вырос\w*|рост\w*|увелич\w*|повыс\w*|подн\w*|подорож\w*", "+增升涨上"),
        (r"f[ae]ll\w*|drop\w*|declin\w*|decreas\w*|down|cut|cuts|cutting|lowered|trimmed|slashed|reduc\w*|shr[aiu]nk\w*|lost|slid\w*|plung\w*|slump\w*|fiel\w*|gefallen|sank\w*|gesunken|sink\w*|rückgang\w*|minus|gekürzt|gesenkt|senkt\w*|reduzier\w*|verbillig\w*|baiss\w*|recul\w*|dimin\w*|chut\w*"
         r"|cay\w*|caí\w*|baj\w*|disminu\w*|reduj\w*|descen\w*|упал\w*|сниз\w*|сократ\w*|паден\w*|уменьш\w*|подешев\w*", "−减減降跌落"),
    )
)
_RISES_THEN, _FALLS_THEN = (
    re.compile(rf"\s?(?:[^\W\d_]+\s)?(?:(?:{words})\b|[{signs}])")
    for words, signs in (
        (r"more|higher|rise|increase|growth|gain|jump|mehr|höher|anstieg|wachstum|plus|de\splus|de\shausse|más|больше|выше", "增升涨上多高"),
        (r"less|fewer|lower|drop|decline|decrease|fall|cut|weniger|niedriger|rückgang|minus|de\smoins|de\sbaisse|menos|меньше|ниже", "减減降跌落少低"),
    )
)
# Between the percentage and the number beside it: whether that is the one before the change, "up 20% from 50", or the one
# behind it, "up 20% to 60" and "60, up 20%".
_FROM_THE_OLD = re.compile(r"\b(?:from|von|vom|gegenüber|de|desde|depuis|frente|с|со|от|compared|than|als|que|чем)\b|[从從比]")
_THE_NEW_IS = re.compile(r"[-+(,]|\b(?:up|down|plus|minus|hausse|baisse|más|menos|рост\w*)\b|[増增减減]")
_NEXT_SENTENCE = re.compile(r"[.;。；!?]\s|[。；]|\n")
_Change = tuple[Decimal, int, int, list[Decimal]]  # a part with its place, and by what a number is multiplied


def _change_by(part: Decimal, start: int, end: int, small: str) -> list[Decimal]:
    """By what a percentage or part multiplies a number if it is a rise or a fall by it, and nothing if it is neither."""
    front = small[max(0, start - 48) : start]
    ways = []
    if _RISES_BY.search(front) is not None or _RISES_THEN.match(small, end) is not None:
        ways.append(_ARITHMETIC.add(1, part))
    if _FALLS_BY.search(front) is not None or _FALLS_THEN.match(small, end) is not None:
        ways.append(_ARITHMETIC.subtract(1, part))
    return ways


def _around_a_change(changes: list[_Change], numbers: list[Number], small: str) -> list[Decimal]:
    """What a number was before a change by a percentage or part, or is after it, and by how much it changed: 50 and 10 for
    "up 20% to 60". Of a number that does not stand beside the change it is not known which of both it is."""
    found, do = [], _ARITHMETIC
    for _, start, end, ways in changes:
        for number in numbers[:_MOST_PARTS]:
            behind = number.start >= end
            between = small[end : number.start] if behind else small[number.end : start]
            is_old = is_new = True
            if len(between) <= 48 and _NEXT_SENTENCE.search(between) is None:
                beside = re.split(r"\d", between)[-1 if behind else 0]  # "by a quarter, from 1.2 to 1.5 million"
                is_old = _FROM_THE_OLD.search(beside) is not None if behind else _THE_NEW_IS.search(beside) is None
                is_new = not is_old or not behind
            value = number.value.copy_abs()
            others = [do.multiply(value, way) for way in ways if is_old] + [do.divide(value, way) for way in ways if is_new]
            found += [result for other in others for result in (other, do.subtract(value, other).copy_abs())]
    return found


_THE_YEAR_BEFORE = re.compile(
    r"\b(?:(?:previous|prior|preceding|last)\syear|year[\s-](?:on|over)[\s-]year|vorjahr\w*|année\sprécédente|año\s(?:anterior|previo)|предыдущ\w+\sгод\w*|прошл\w+\sгод\w*)|同比|前年|上年|去年|昨年"
)
_THE_YEAR_AFTER = re.compile(r"\b(?:(?:following|next)\syear|folgejahr\w*|année\ssuivante|año\ssiguiente|следующ\w+\sгод\w*)|翌年|次年|明年|来年")
_BEFORE_OR_AFTER = re.compile(
    r"\s?(?:earlier|before|ago|later|after|older|younger|zuvor|davor|früher|später|danach|plus\st[ôa]\w+|auparavant|après|avant|antes|después|más\starde|раньше|ранее|назад|спустя|позже|前|后|後)"
)


def _years_apart(numbers: list[Number], amounts: list[_SaidAmount], small: str) -> list[Decimal]:
    """The years that lie as far from one of a text, or from that of a day, as it says in words: 1867 for "in 1876 after nine
    years"."""
    years = [number.value for number in numbers if number.kind == "number" and _is_year(number.text)]
    years += [Decimal(number.value[0]) for number in numbers if number.kind == "date" and number.value[0] is not None]
    years = years[:_MOST_PARTS]
    if not years:
        return []
    apart = {
        _ARITHMETIC.divide(_ARITHMETIC.multiply(size, count), 12)
        for kind, size, count, _, end in amounts
        if kind == "months" and size >= 12 and (count > 1 or _BEFORE_OR_AFTER.match(small, end))
    }
    found = [way(year, some) for year in years for some in apart for way in (_ARITHMETIC.add, _ARITHMETIC.subtract)]
    found += [_ARITHMETIC.subtract(year, 1) for year in years if _THE_YEAR_BEFORE.search(small)]
    return found + [_ARITHMETIC.add(year, 1) for year in years if _THE_YEAR_AFTER.search(small)]


_MOST_ADDED = 24  # so many numbers of a text are added up
_MOST_PARTS = 12  # and of so many something else is worked out
_RUN_OF_DIGITS = re.compile(r"\d+")


def _total(texts: tuple[Words, ...], kind: str) -> list[Decimal]:
    """What all numbers of a kind in some texts add up to, without years, if there are more than two and not too many."""
    if sum(text.runs_of_digits for text in texts) > 3 * _MOST_ADDED:
        return []
    found = (number.value for text in texts for number in text.numbers if number.kind == kind and not _is_year(number.text))
    values = list(itertools.islice(found, _MOST_ADDED + 1))
    return [functools.reduce(_ARITHMETIC.add, values)] if 2 < len(values) <= _MOST_ADDED else []


def _is_one(number: Number, values: list[Decimal]) -> bool:
    return any(
        value == number.value or rounds_to(value, number.value, number.places, whole_zeros=False) for value in values
    )


# What stands between the two numbers of a rate: "25 per 1,000", "3 of 40 patients", "250 Fälle je 100.000", "1 sur 20".
_BETWEEN_A_RATE = re.compile(
    r"(?:\s[^\W\d_]+){0,3}?\s(?:per|in|out\sof|of|pro|je|auf|von|pour|sur|por|por\scada|de|de\scada|на|из)\s(?:(?:every|each|the)\s)?",
    re.IGNORECASE,
)
_CENTS_BEHIND = re.compile(r"[\s-]?(?:¢|(?:cents?|ct|pence|p|centimes?|céntimos?|centavos?|коп\w*)\b)", re.IGNORECASE)


# How long the times are for which an amount is given: "100,000 cars a month", "$1,200 per year", "12 % p. a.".
_A_MONTH = 2_629_800
_PER_TIME = {
    1: r"seconds?|sekunde|seconde|segundo|секунду", 60: r"min(?:utes?)?|minute|minuto|минуту", 3600: r"h(?:ours?|rs?)?|stunde|heure|hora|час",
    86_400: r"days?|tag|jour|día|день|сутки", 604_800: r"weeks?|woche|semaine|semana|неделю", 2_629_800: r"months?|monat|mois|mes|месяц",
    7_889_400: r"quarters?|quartal|trimestre|квартал", 31_557_600: r"years?|yrs?|jahr|an|année|año|год",
}  # fmt: skip
_TIMELY = {
    3600: r"hourly|stündlich\w*|horaires?|ежечасн\w+", 86_400: r"daily|täglich\w*|quotidien\w*|diari[oa]\w*|ежедневн\w+", 604_800: r"weekly|wöchentlich\w*|hebdomadaire\w*|semanal\w*|еженедельн\w+",
    2_629_800: r"monthly|monatlich\w*|mensuel\w*|mensual\w*|ежемесячн\w+", 7_889_400: r"quarterly|vierteljährlich\w*|trimestriel\w*|trimestral\w*|ежеквартальн\w+",
    31_557_600: r"annual(?:ly)?|yearly|p\.\s?a\.|jährlich\w*|annuel\w*|anual\w*|ежегодн\w+",
}  # fmt: skip
_TIME_OF_AN_AMOUNT = re.compile(
    r"[^.;:\d]{0,32}?(?:(?:\s?/\s?|\b(?:an?|per|each|every|pro|je|im|am|in\sder|par|por|al|a\sla|в)\s)(?:"
    + "|".join(f"(?P<t{size}>{words})" for size, words in _PER_TIME.items())
    + r")(?!\w)|\b(?:" + "|".join(f"(?P<l{size}>{words})" for size, words in _TIMELY.items()) + r")(?!\w))",
    re.IGNORECASE,
)
# The same in front of the amount: "an annual output of 1.2 million", "a year's rent is", "im Monat 50 Euro", "每年生产1200万辆", "月租3000元".
_TIME_IN_FRONT = re.compile(
    r"\b(?:" + "|".join(f"(?P<l{size}>{words})" for size, words in _TIMELY.items())
    + r"|(?:(?:a|one|each)\s(?:" + "|".join(f"(?P<g{size}>{words})" for size, words in _PER_TIME.items()) + r")['’]s)"
    + r"|(?:per|each|every|pro|je|im|par|al|в)\s(?:" + "|".join(f"(?P<f{size}>{words})" for size, words in _PER_TIME.items()) + r"))"
    + rf"(?:\s[^\W\d_]++){{0,4}}\s{BEFORE_AMOUNT}?\Z"
    r"|(?:[每毎一](?:(?P<c86400>[天日])|(?P<c604800>周|週)|(?P<c2629800>个?月|[かヶ]月)|(?P<c31557600>年))|(?<![\d一二三四五六七八九十个個か])(?:(?P<d86400>日に)|(?P<d604800>[周週]に?)|(?P<d2629800>月)|(?P<d31557600>年)))[^。，,、\d]{0,8}\Z",
    re.IGNORECASE,
)
# What else says for which time the amounts of a text are: "in the first quarter", "in 2023".
_IN_A_QUARTER, _IN_A_YEAR = re.compile(r"quarter|quartal|vierteljahr|trimestre|квартал|季度"), re.compile(r"\b(?:year|jahr|année|año|году?)\b|年|(?<!\d)(?:19|20)\d\d(?!\d)")
# "Twice a week", "three times a month".
_SO_OFTEN = re.compile(
    rf"\b(?:(?P<once>once|einmal|une\sfois|una\svez)|(?P<twice>twice|zweimal)|(?P<count>{_A_COUNT})\s?(?:times|mal|fois|veces|раза?))\s(?:an?|per|each|every|pro|je|im|am|in\sder|par|por|al|a\sla|в)\s(?:"
    + "|".join(f"(?P<t{size}>{words})" for size, words in _PER_TIME.items()) + r")(?!\w)"
)


def _time_of(number: Number, text: str) -> int | None:
    """For how many seconds a text gives an amount: those of a month for "100,000 cars a month"."""
    found = _TIME_OF_AN_AMOUNT.match(text, number.end) or _TIME_IN_FRONT.search(text, max(0, number.start - 60), number.start)
    return None if found is None else int(found.lastgroup[1:])


# One of these stands in every such expression, which is seen faster than by looking for them beside each number.
_OF_TIMES = re.compile(
    "|".join(("sec", "sek", "seg", "min", "hour", "hr", r"\bh\b", "stund", "heur", "hora", "day", "tag", "tägl", "jour", "día", "diari", "dai", "week", "woch", "wöch", "sema", "hebdo", "month", "monat", "mois", "mens", "mes", "quart", "vierteljähr", "trimest", "year", "yr", "jahr", "jähr", "ann", "anual", " an", r"p\.\s?a\.", "año",
              "секунд", "минут", "час", "день", "дневн", "сутки", "недел", "месяц", "месячн", "квартал", "год", "[天日周週月年]"))
)  # fmt: skip


@functools.lru_cache(maxsize=16)
def _times_named(small: str) -> frozenset[int]:
    """The times that a text in small letters names for its amounts anywhere: "in the first quarter", "in 2023"."""
    return frozenset((*([7_889_400] if _IN_A_QUARTER.search(small) else ()), *([31_557_600] if _IN_A_YEAR.search(small) else ())))


@functools.lru_cache(maxsize=16)
def _rates_in(text: str) -> dict[int, tuple[Decimal, int]]:
    """The rates of a text such as "25 per 1,000" in percent, with the decimals they have, by the place of both numbers."""
    found: dict[int, tuple[Decimal, int]] = {}
    for part, whole in itertools.pairwise(read_numbers(text)):
        if part.kind == whole.kind == "number" and 0 < part.value < whole.value and not _is_year(whole.text):
            if _BETWEEN_A_RATE.fullmatch(text, part.end, whole.start) is not None:
                share = _ARITHMETIC.divide(_ARITHMETIC.multiply(part.value, 100), whole.value)
                rate = share, max(0, part.places + whole.value.adjusted() - 2)
                found |= {part.start: rate, whole.start: rate}
    return found


_BEFORE_A_CHANGE = re.compile(r"\b(?:by|um|de|en|на|of)\s(?:(?:about|around|up\sto|rund|etwa|environ|unos|около|примерно|только)\s)?\Z", re.IGNORECASE)
_BEHIND_A_CHANGE = re.compile(r"[^.;]{0,24}?\b(?:warmer|cooler|colder|hotter|higher|lower|above|below|more|less|rise|increase|drop|warming|wärmer|kälter|höher|über|unter|de\splus|más|теплее|холоднее|выше|ниже)\b", re.IGNORECASE)


def _change_of_degrees(number: Number, text: str) -> tuple[str, Decimal, Decimal] | None:
    """The other scale and the range there of a change of temperature in ``text``: 1.5 °C are 2.7 °F in "rose by 1.5 °C"."""
    if number.unit is None or number.unit[0] not in _DEGREES:
        return None
    if _BEFORE_A_CHANGE.search(text, max(0, number.start - 24), number.start) is None and not _BEHIND_A_CHANGE.match(text, number.end):
        return None
    low, high = _rounding_range(number.value.copy_abs(), number.places)
    if number.unit[0] == "celsius":
        return "fahrenheit", *(_ARITHMETIC.multiply(end, Decimal("1.8")) for end in (low, high))
    return "celsius", *(_ARITHMETIC.divide(end, Decimal("1.8")) for end in (low, high))


def _in_other_money(number: Number, text: str) -> tuple[Decimal, bool] | None:
    """What an amount of ``text`` is in dollars, euros or the like if it is in cents, or in cents, and whether it is in cents
    then: 0.99 for "99 cents", and 99 for "$0.99"."""
    if number.kind != "number" or number.value <= 0:
        return None
    if _CENTS_BEHIND.match(text, number.end) is not None:
        return number.value.scaleb(-2, _ARITHMETIC), False
    if number.places != 2:
        return None
    before = _AFTER_CURRENCY.search(text, max(0, number.start - 5), number.start)
    if before is None and _CURRENCY_BEHIND.match(text, number.end) is None:
        return None
    return number.value.scaleb(2, _ARITHMETIC), True


def _is_one_of(number: Number, amounts: list[_SaidAmount]) -> bool:
    """Whether a number can be one of some amounts, in its own unit or in another."""
    return bool(amounts) and any(
        (kind, size) == (other, unit) and low <= count <= high
        for kind, size, low, high in _ranges_meant(number, own=True)
        for other, unit, count, *_ in amounts
    )


def _is_share(number: Number, share: Decimal) -> bool:
    """Whether a number is a share, perhaps rounded."""
    return number.value == share or rounds_to(share, number.value, number.places)
