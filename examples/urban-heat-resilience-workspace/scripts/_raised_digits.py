#!/usr/bin/env python3
"""Keep the meaning of raised and lowered numbers and of formulas: "10" with a raised "6" is not 106.

The readers of web pages, Word documents and LaTeX sources write the digits and signs of a superscript or
subscript as the raised or lowered characters of Unicode. Only a text of digits, signs, commas, full stops,
dashes and blanks is written so; everything else, such as "th" or "[3]", stays as it was read.

A formula of a web page (MathML) is written in one line that keeps its parts apart: "10⁶", "2^n", "1/2",
"√(a+b)".
"""

from __future__ import annotations

import re
from typing import NamedTuple

_DASHES = "‐‑‒–—―−-"  # the hyphen last, so that a character class takes it as itself
_WHOLE = re.compile(rf"[0-9+,.\s{_DASHES}]+")
# A dash between two numbers is a range, not a sign. The minus sign "−" is one wherever it stands.
_RANGE = re.compile(r"(?<=[0-9])\s*[-‐‑‒–]+\s*(?=[0-9])")
_NUMBER = re.compile(r"\s*([0-9]+)\s*")
# By the name of the HTML element. An em dash and a horizontal bar are no signs and stay.
_TABLES = {
    "sup": str.maketrans("0123456789+-‐‑‒–−", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁻⁻⁻⁻"),
    "sub": str.maketrans("0123456789+-‐‑‒–−", "₀₁₂₃₄₅₆₇₈₉₊₋₋₋₋₋₋"),
}
_PLAIN = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉", "01234567890123456789")
# Invisible times, function application and their like, which formulas put between their parts.
_INVISIBLE = "\u2061\u2062\u2063\u2064"
_ANY_DIGIT = r"[\d⁰¹²³⁴⁵⁶⁷⁸⁹₀-₉]"
_INVISIBLE_BETWEEN_DIGITS = re.compile(rf"(?<={_ANY_DIGIT})[{_INVISIBLE}]+(?={_ANY_DIGIT})")
_ANY_INVISIBLE = re.compile(f"[{_INVISIBLE}]")
_ORDINALS = frozenset({"st", "nd", "rd", "th"})


def _shifted(text: str, tag: str) -> str:
    """``text`` as the content of a ``sup`` or ``sub`` element, with as many characters as it had."""
    if _WHOLE.fullmatch(text) is None:
        return text
    pieces, done = [], 0
    for between in _RANGE.finditer(text):
        pieces += [text[done : between.start()].translate(_TABLES[tag]), between.group()]
        done = between.end()
    return "".join([*pieces, text[done:].translate(_TABLES[tag])])


def set_off(parts: list[str], start: int, end: int, tag: str, as_read: dict[int, str]) -> bool:
    """Write ``parts[start:end]``, the content of one element, as raised or lowered characters.

    Each part keeps its length. ``as_read`` gets what a changed part was before its first change.
    ``False`` if nothing changes.
    """
    written = "".join(parts[start:end])
    shifted = _shifted(written, tag)
    if shifted == written:
        return False
    done = 0
    for index in range(start, end):
        length = len(parts[index])
        as_read.setdefault(index, parts[index])
        parts[index] = shifted[done : done + length]
        done += length
    return True


def join_fraction(parts: list[str], above: tuple[int, int], below: tuple[int, int]) -> None:
    """Write "1/2" as plain digits where a raised and a lowered number stand on the two sides of a fraction line.

    ``above`` and ``below`` are the parts that ``set_off`` changed, with the line between them: at most the line
    and a blank in front of it. A blank keeps a number in front apart.
    """
    if below[0] - above[1] > 2 or "".join(parts[above[1] : below[0]]).strip() not in ("/", "⁄"):
        return
    spans = range(*above), range(*below)
    if any(_NUMBER.fullmatch("".join(parts[index] for index in span).translate(_PLAIN)) is None for span in spans):
        return
    for span in spans:
        for index in span:
            parts[index] = parts[index].translate(_PLAIN)
    for index in range(above[1], below[1]):  # a blank of its own around the line goes
        parts[index] = parts[index] if parts[index].strip() else ""
    if above[0] and parts[above[0] - 1][-1:].isdecimal():
        parts[above[0]] = " " + parts[above[0]]


# --------------------------------------------------------------------------- formulas


class Element:
    """An element of a formula with what is in it: elements, and the places of texts among the chunks of a page."""

    __slots__ = ("name", "parts", "without_line")

    def __init__(self, name: str, attrs: list[tuple[str, str | None]] = ()) -> None:
        self.name = name
        self.parts: list[Element | int] = []
        # A "fraction" without its line is a binomial coefficient or two lines, and no division.
        self.without_line = any(key == "linethickness" and (value or "").strip().startswith("0") for key, value in attrs)


class Written(NamedTuple):
    """An element in one line."""

    text: str
    leads: bool = False  # a number in front would be read into it, so that a blank belongs between them
    trails: bool = False  # the same for a number behind it
    compound: bool = False  # a fraction or a root, which takes brackets as the base of a script
    raised: bool = False  # it ends in a raised part


# How many elements these need; with another number the formula is broken.
_PARTS = {"msup": 2, "msub": 2, "msubsup": 3, "mfrac": 2, "mroot": 2, "munder": 2, "mover": 2, "munderover": 3}
_SCRIPTS = {"msup": ("sup",), "msub": ("sub",), "msubsup": ("sub", "sup")}
# Their parts stand apart, so that no two numbers run together.
_APART = frozenset({"munder", "mover", "munderover", "mtable", "mtr", "mlabeledtr"})
_ONE_NUMBER = re.compile(r"[-−+]?\d+(?:[.,]\d+)*")


def _in_brackets(text: str) -> bool:
    """Whether one pair of brackets holds the whole text."""
    if not (text.startswith("(") and text.endswith(")")):
        return False
    depth = 0
    for place, character in enumerate(text):
        depth += (character == "(") - (character == ")")
        if not depth:
            return place == len(text) - 1
    return False


def _grouped(text: str) -> str:
    """A text that stays one thing: a single word or number as it is, anything longer in brackets."""
    one = not text or text.isalpha() or _ONE_NUMBER.fullmatch(text) or _in_brackets(text)
    return text if one else f"({text})"


def reads_on(character: str) -> bool:
    """Whether a character would be read as a part of a fraction, a root or a spelled script in front of it."""
    return character.isalnum() or bool(character) and character in "([{√"


def visible(text: str) -> str:
    """A formula's line without its invisible operators; between two digits one leaves a blank."""
    return _ANY_INVISIBLE.sub("", _INVISIBLE_BETWEEN_DIGITS.sub(" ", text))


def _trimmed(text: str) -> str:
    return text.strip().strip(_INVISIBLE).strip()


def _script(base: str, text: str, tag: str) -> str:
    """What a superscript or subscript of a formula becomes behind its base."""
    if tag == "sup" and text in _ORDINALS and (not base or base[-1].isdecimal()):
        return text  # "5th" is an ordinal and no power, also with the "5" outside the formula
    shifted = _shifted(text, tag)
    if shifted != text or not any(character.isalnum() for character in text):  # a prime or a star stays glued
        return shifted
    return ("^" if tag == "sup" else "_") + _grouped(text)


def _in_a_row(pieces: list[Written], between: str = "") -> Written:
    pieces = [piece for piece in pieces if piece.text]
    if len(pieces) < 2:
        return pieces[0] if pieces else Written("")
    text, seen = [], []  # ``seen`` are the pieces that show: an invisible operator keeps nothing apart
    for piece in pieces:
        shows = piece.text.strip(_INVISIBLE)
        if shows and seen:
            before = seen[-1]
            apart = piece.leads and before.text[-1].isdigit() or before.trails and reads_on(shows[0])
            text.append(between or (" " if apart else ""))
        if shows:
            seen.append(piece)
        text.append(piece.text)
    if not seen:
        return Written("".join(text))
    return Written("".join(text), leads=seen[0].leads, trails=seen[-1].trails, raised=seen[-1].raised)


def formula_text(element: Element, chunks: list[str]) -> Written | None:
    """A formula in one line, or ``None`` if an element of it has not the number of parts it needs."""
    pieces = []
    for part in element.parts:
        piece = Written(chunks[part]) if isinstance(part, int) else formula_text(part, chunks)
        if piece is None:
            return None
        pieces.append(piece)
    name = element.name
    if name in _PARTS and (len(pieces) != _PARTS[name] or any(isinstance(part, int) for part in element.parts)):
        return None
    if name in _SCRIPTS:
        base = pieces[0]
        text = _trimmed(base.text)
        if base.compound or base.raised and name != "msub":  # "(x²)³" is not x²³
            text = f"({text})"
        scripts = [
            _script(text, _trimmed(piece.text), tag) for piece, tag in zip(pieces[1:], _SCRIPTS[name], strict=True)
        ]
        text += "".join(scripts)
        spelled = scripts[-1].startswith(("^", "_"))
        return Written(text, base.leads, spelled and text[-1:].isalnum(), raised=name != "msub")
    if name == "mfrac" and not element.without_line:
        top, bottom = (_grouped(_trimmed(piece.text)) for piece in pieces)
        return Written(f"{top}/{bottom}", leads=True, trails=not bottom.endswith(")"), compound=True)
    if name == "msqrt":
        inside = _grouped(_trimmed(_in_a_row(pieces).text))
        return Written(f"√{inside}", trails=not inside.endswith(")"), compound=True)
    if name == "mroot" and _NUMBER.fullmatch(pieces[1].text):
        inside = _grouped(_trimmed(pieces[0].text))
        index = pieces[1].text.strip().translate(_TABLES["sup"])
        return Written(f"{index}√{inside}", leads=True, trails=not inside.endswith(")"), compound=True)
    if name in _APART or name == "mfrac":
        row = _in_a_row([piece._replace(text=piece.text.strip()) for piece in pieces], " ")
        return row._replace(leads=True, trails=True)  # what stands apart inside stands apart outside, too
    return _in_a_row(pieces)
