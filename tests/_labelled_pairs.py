"""Claims with the quotes they rest on, drafted from openly licensed texts, and copies with one planted error each.

``tests/fixtures/labelled-pairs`` holds the pairs and the passages. A quote is a slice of a passage: the
number of the passage, its start and its end. The errors are planted here, without the scripts under test:
places found with their own rules would hide what those rules overlook.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import unicodedata
from functools import cache
from pathlib import Path
from typing import Any, NamedTuple

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "labelled-pairs"
# Pairs that a rule was changed for. They say nothing about how often the changed rule is right.
TUNED: frozenset[str] = frozenset()
# Planted errors that are none: the claim still says in words what the minus sign says.
STILL_RIGHT = {("glaciers.ru-20", "minus")}
TWINS = [("prices-2026-09.en", "prices-2026-10.en"), ("climate-2023.en", "climate-2024.en"), ("insects-2017.en", "insects-2024.en")]

LETTER = r"[^\W\d_\u3040-\u30ff\u4e00-\u9fff]"
NUMBER = re.compile(r"(?<!\d)\d+(?:[.,\u00a0\u202f\u2009 '’]\d{3}(?!\d))*(?:[.,]\d+)?")
PERCENT_WORD = r"(?:%|％|percent\b|per cent\b|Prozent\b|pour cent\b|por ciento\b|процент\w*|パーセント)"
PERCENT = re.compile(rf"(\d)\s?{PERCENT_WORD}(?!\s?(?:point|Punkt))")
POINTS = r"percentage points?|points?\b|Prozentpunkte?n?\b|points? de pourcentage|puntos porcentuales|процентн\w+ пункт\w*"
SCALE = r"millions?\b|billions?\b|Millionen\b|млн\b"
UNIT = re.compile(rf"\s?(?:{POINTS}|{PERCENT_WORD}|{SCALE})")
# What stands behind a number that has its unit already, also where the unit comes at the end of a range.
MEASURED = re.compile(
    rf"(?:\s?(?:to|bis|auf|à|a|до|and|und|et|y|и|[-–~～])\s?[-–−]?[\d.,]+)?\s?(?:{POINTS}|{PERCENT_WORD}|°|℃)")
MONTHS = {
    "en": "January February March April May June July August September October November December",
    "de": "Januar Februar März April Mai Juni Juli August September Oktober November Dezember",
    "fr": "janvier février mars avril mai juin juillet août septembre octobre novembre décembre",
    "es": "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre",
    "ru": "января февраля марта апреля мая июня июля августа сентября октября ноября декабря",
}


class Pair(NamedTuple):
    id: str
    text: str
    language: str
    kind: str
    claim: str
    quotes: tuple[str, ...]
    calculations: tuple[dict[str, Any], ...]
    wrong: tuple[str, str, tuple[str, ...]] | None


@cache
def passages(text: str) -> tuple[str, ...]:
    return tuple(json.loads((FIXTURE / "passages" / f"{text}.json").read_text(encoding="utf-8")))


@cache
def pairs() -> tuple[Pair, ...]:
    found = []
    for line in (FIXTURE / "pairs.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)

        def cut(places: list[list[int]], text: str = row["text"]) -> tuple[str, ...]:
            return tuple(passages(text)[number][start:end] for number, start, end in places)

        wrong = row.get("wrong")
        found.append(Pair(
            row["id"], row["text"], row["language"], row["kind"], row["claim"], cut(row["quotes"]),
            tuple(row.get("calculations", ())),
            (wrong["kind"], wrong["claim"], cut(wrong.get("quotes", row["quotes"]))) if wrong else None))
    return tuple(found)


def edges(row: dict[str, Any]) -> int:
    """How many quotes of a pair, as it is stored, start or end inside a passage."""
    return sum(start > 0 or end < len(passages(row["text"])[number]) for number, start, end in row["quotes"])


def with_units(pair: Pair) -> list[dict[str, Any]]:
    """The calculations with each number as the claim or the quote writes it, percent sign and scale word included."""
    def whole(number: str, text: str) -> str:
        at = re.search(rf"(?<![\d.,]){re.escape(number)}(?!\d|[.,]\d)", text)
        unit = UNIT.match(text, at.end()) if at else None
        return text[at.start():unit.end()] if at and unit else number

    return [{**calculation, "result": whole(calculation["result"], pair.claim), "inputs": {
        name: {**given, "number": whole(given["number"], pair.quotes[given["evidence_index"]])}
        for name, given in calculation["inputs"].items()}} for calculation in pair.calculations]


def _digits(text: str) -> str:
    return re.sub(r"\D", "", unicodedata.normalize("NFKC", text))


def numbers(text: str) -> list[tuple[int, int]]:
    """The places of the numbers in a text, those in names and units, as in AR6, 30B or m2, left out."""
    return [found.span() for found in NUMBER.finditer(text)
            if not re.search(rf"{LETTER}-?$", text[:found.start()]) and not re.match(rf"-?{LETTER}", text[found.end():])]


def _year(text: str) -> bool:
    return len(text) == 4 and text.isdigit() and text[:2] in ("18", "19", "20")


def planted(pair: Pair) -> list[tuple[str, str, tuple[str, ...]]]:  # noqa: C901 -- one short block for each error.
    """``(error, claim, quotes)`` for each error that fits the pair; the same on every run."""
    claim, quotes = pair.claim, pair.quotes
    chance = random.Random(hashlib.sha256(pair.id.encode()).digest())  # noqa: S311 -- repeatable, not secret.
    places = numbers(claim)
    known = {_digits(found) for quote in quotes for found in NUMBER.findall(quote)}
    known |= {_digits(claim[start:end]) for start, end in places}
    known |= {found.rstrip("0") for found in known}
    errors = []

    def plant(error: str, start: int, end: int, new: str, cut: tuple[str, ...] = quotes) -> None:
        errors.append((error, claim[:start] + new + claim[end:], cut))

    def is_new(number: str) -> bool:
        return _digits(number) not in known and _digits(number).rstrip("0") not in known

    counts = [place for place in places if not _year(claim[slice(*place)])]
    chance.shuffle(counts)

    changed = [(start, end, claim[start:at] + digit + claim[at + 1:end]) for start, end in counts
               for at in range(start, end) if claim[at].isdigit() for digit in "123456789"]
    changed = [change for change in changed if is_new(change[2])]
    if changed:
        plant("digit changed", *chance.choice(changed))

    turned = []
    for start, end in counts:
        at = [place for place in range(start, end) if claim[place].isdigit()]
        for one, two in zip(at, at[1:], strict=False):
            new = claim[start:one] + claim[two] + claim[one + 1:two] + claim[one] + claim[two + 1:end]
            if is_new(new) and not (one == start and claim[two] == "0"):
                turned.append((start, end, new))
    if turned:
        plant("digits in the wrong order", *chance.choice(turned))

    years = [(start, end, str(int(claim[start:end]) + step)) for start, end in places if _year(claim[start:end])
             for step in (-10, -3, -2, -1, 1, 2, 3, 10) if str(int(claim[start:end]) + step) not in known]
    if years:
        plant("another year", *chance.choice(years))

    names = MONTHS.get(pair.language, "").split()
    held = " ".join([claim, *quotes]).lower()
    months = [(found.start(), found.end(), name) for found in re.finditer(rf"\b(?:{'|'.join(names) or '(?!)'})\b", claim)
              if found[0] not in ("May", "mai", "mars", "марта", "a") for name in names if name.lower() not in held]
    if months:
        plant("another month", *chance.choice(months))

    signs = [found.start() for found in re.finditer(r"(?<!\w)[-−–](?=\d)", claim)]
    if signs:
        at = chance.choice(signs)
        plant("minus", at, at + 1, "")

    percents = [found for found in PERCENT.finditer(claim) if not MEASURED.match(claim, found.end())]
    if percents:
        found = chance.choice(percents)
        plant("no percent sign", found.end(1), found.end(), "")
    plain = [place for place in counts if not MEASURED.match(claim, place[1])]
    if plain:
        start, end = chance.choice(plain)
        plant("percent sign added", start, end, claim[start:end] + "%")

    cuts = []
    for start, end in counts:
        for number, quote in enumerate(quotes):
            for found in NUMBER.finditer(quote):
                rest = re.sub(r"^\D+", "", found[0][1:])
                if found[0] == claim[start:end] and rest and is_new(rest):
                    shorter = quote[found.end() - len(rest):]
                    cuts.append((start, end, rest, (*quotes[:number], shorter, *quotes[number + 1:])))
    if cuts:
        plant("quote cut in a number", *chance.choice(cuts))
    words = [number for number, quote in enumerate(quotes) if re.match(rf"{LETTER}{{6}}", quote)]
    if words:
        number = chance.choice(words)
        errors.append(("quote cut in a word", claim, (*quotes[:number], quotes[number][2:], *quotes[number + 1:])))
    if pair.wrong:
        errors.append(pair.wrong)
    return [error for error in errors if (pair.id, error[0]) not in STILL_RIGHT]
