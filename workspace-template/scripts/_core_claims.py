#!/usr/bin/env python3
"""Checks on claims a model wrote: their quotes, their numbers, and what other sources lack.

``check_claims`` decides for each claim whether its quotes stand whole in the sources they name, whether its
numbers are in the evidence or follow from a recorded calculation, and whether the sources said to lack a quote
lack it. ``check_numbers`` does the second for texts without quotes. ``compare_rounds`` checks an earlier and a
later version of the claims and says what became of every earlier finding.

Nothing here reads a file, a clock or a network, and no result says that a claim is true: whether a claim means
the same as its quote, and whether a source is any good, are listed as not checked. ``schemas`` gives the shape
of every request and result, ``FINDINGS`` what each code means and what to do next, and ``LIMITS`` the bounds.
``FINDINGS``, ``LIMITS`` and ``REFUSALS`` also hold what the checks on answers in ``_core_answers`` report and accept.
``LIMITS`` and ``REFUSALS`` hold the bounds and refusals of the search for passages in ``_core_passages``, too.

The texts in a result come from the claims and the sources. Whoever shows them to a model treats them as data.
"""

from __future__ import annotations

import ast
import re
import unicodedata
from bisect import bisect_left
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal
from functools import cached_property, lru_cache
from itertools import islice
from typing import Any

import _computation_expression
import _core_numbers
import _core_quotes
import _core_requests
import _core_words
from _core_numbers import (
    BEFORE_AMOUNT,
    CURRENCIES,
    CURRENCY_CODES,
    MONTHS,
    NAMED,
    NUMBER_WORDS,
    OPEN_SCALE,
    OPEN_SCALES,
    PERCENT_SIGNS,
    PERCENT_WORDS,
    POINT_WORDS,
    RAISED,
    ROUNDED,
    SAME,
    SCALE_WORDS,
    SPACELESS,
    THOUSANDS,
    UNCLEAR,
    NotRead,
    Number,
    NumberIndex,
    by_scale,
    compare_numbers,
    count_behind_month,
    digits_of,
    full_year,
    has_names_with_digits,
    has_number_words,
    has_small_number_words,
    is_endless_fraction,
    not_read,
    number_meant,
    parts_of_list,
    read_numbers,
    rounds_to,
    times_apart,
    turned,
    two_years,
    with_letter,
)

LIMITS = {
    "sources": 64,
    "texts_per_source": 64,
    "text_bytes": 4 << 20,  # all texts of all sources, or all that passages are looked for in, in UTF-8
    # For every quote the size of the texts it is looked for in, and 4 KiB for each of them; for every number of a text
    # 4 KiB for each text of its sources, which are gone through once.
    "search_bytes": 128 << 20,
    "claims": 256,
    "quotes": 1024,
    "numbers": 1024,
    "evidence_per_claim": 16,
    "absent_from_per_quote": 16,
    "calculations_per_claim": 16,
    "inputs_per_calculation": 16,
    "operations_per_calculation": 16,
    "statements": 64,
    "statement_characters": 65_536,
    "claim_characters": 4096,
    "quote_characters": 4096,
    "id_characters": 256,
    "facts": 512,
    "values_per_fact": 64,
    "fact_characters": 8192,  # a text, a value, and the finished line of a fact
    "fact_bytes": 1 << 20,  # all lines of the facts, in UTF-8
    "answer_characters": 65_536,
    "answer_units": 2048,
    "answer_numbers": 512,  # fewer than elsewhere, because each may be looked for in every fact
    "citations": 16_384,  # the numbers that the citations of an answer name
    "calculations_per_answer": 64,
    "query_characters": 4096,
    "passage_width": 4096,
    "passages": 16,
}

LEVELS = ("note", "unclear", "problem")
FINDINGS = {
    code: {"level": level, "rule": rule, "next_step": next_step, "meaning": meaning}
    for code, level, rule, next_step, meaning in (
        ("claim_blank", "problem", "exact", "fix_claim", "The claim has no text."),
        ("evidence_missing", "problem", "exact", "find_evidence", "The claim comes without a quote."),
        ("source_unknown", "problem", "exact", "fix_quote", "No source of the request has this id."),
        ("quote_blank", "problem", "exact", "fix_quote", "The quote has no text."),
        ("quote_not_found", "problem", "exact", "fix_quote", "The source does not hold the quote."),
        ("quote_not_in_given_part", "unclear", "exact", "find_evidence",
         "The source is incomplete, and the part given does not hold the quote whole."),
        ("quote_cuts_number", "problem", "exact", "fix_quote",
         "The quote starts or ends inside a number, leaves out its sign, percent sign, power, scale word or factor, or has a "
         "raised digit as a plain one or the reverse, as 106 for 10⁶. A dash in front of a number can be taken for its sign, "
         "as in the town –12 km north."),
        ("quote_cuts_word", "problem", "exact", "fix_quote",
         "The quote starts or ends inside a word, or cuts what a hyphen or a raised digit joins, as COVID from COVID-19 or 5 km "
         "from 5 km². The number of a note behind the sign of a unit is taken for a power, as in 12 km²."),
        ("quote_may_cut_number", "unclear", "guess", "fix_quote",
         "What stands beside a number at an end of the quote may belong to it, as in 1 200, 2.4 m or 12 miles², or the number is "
         "one end of a range, as in 5–10%, 5 mg-10 mg or 28 Dec.–5 Jan."),
        ("quote_short", "unclear", "guess", "fix_quote",
         "The quote has fewer than 3 words or 12 characters, in a script without blanks 6, and is no whole sentence or line."),
        ("quote_ambiguous", "unclear", "exact", "fix_location",
         "The quote stands more than once in the first text that holds it in the form that match names, or at the location "
         "named."),
        ("quote_not_at_location", "problem", "exact", "fix_location", "The source holds the quote, but not at the location named."),
        ("location_not_found", "problem", "exact", "fix_location",
         "The location named does not select exactly one part of the source. A quote that the source does not hold is not "
         "reported beside it."),
        ("location_not_in_given_part", "unclear", "exact", "find_evidence",
         "The source is incomplete, and the part given has no such location. A quote that it does not hold is not reported "
         "beside it."),
        ("quote_follows_negation", "unclear", "guess", "fix_quote", "The words in front of the quote may reverse its meaning."),
        ("quote_stops_before_negation", "unclear", "guess", "fix_quote",
         "The words right behind the quote may reverse its meaning."),
        ("comparison_text_present", "problem", "exact", "fix_claim", "A source said to lack the quote holds it."),
        ("comparison_unclear", "unclear", "guess", "ask_person",
         "A source said to lack the quote holds its words, with its numbers in another notation."),
        ("comparison_unknown", "unclear", "exact", "find_evidence",
         "A source said to lack the quote is incomplete, and the part given does not hold it."),
        ("comparison_numbers_only", "note", "exact", "ask_person",
         "A source said to lack the quote holds the same words with other numbers."),
        ("number_only_in_source", "note", "exact", "fix_quote",
         "The number is in a source the claim names, but in no quote that stands whole where it is said to."),
        ("number_from_calculation", "note", "exact", "ask_person",
         "The number is the result of a recorded calculation. Whether that is the right calculation is not checked."),
        ("number_rounded", "note", "guess", "none",
         "A quote, a source or a cited fact has a more exact number that rounds to this one, or a year in the century or decade "
         "that it names."),
        ("number_unclear", "unclear", "guess", "check_number",
         "The evidence has a number that may be this one, with another sign, unit, scale or notation, as 10 inches for 25.4 cm or "
         "a table in millions for a number in full, or in a name, or a year that may be in the century or decade it names. Or the "
         "number follows in an uncertain way: from two times, or from a calculation that takes or gives a number with another "
         "sign, as -25% for a fall by 25%, gives one of another kind, such as points or a plain number for a percentage, gives it "
         "only in the thousands, millions or billions that a table may count in, where its inputs have no unit or scale of their "
         "own, or fits only one of two ways to read its numbers. A fraction that no decimal gives exactly, such as ⅓, is "
         "unclear, too, where it is not found."),
        ("number_may_be_a_word", "unclear", "guess", "check_number",
         "The evidence does not have the number in digits, but a quote or cited fact may say it in words, in Chinese, English, "
         "French, German, Japanese, Russian or Spanish: \"two hundred\" for 200, \"two weeks\" for 14 days, or \"one in four\" for "
         "25%. Or it is a whole number from 0 to 12 and no source is incomplete."),
        ("number_looks_computed", "unclear", "guess", "record_calculation",
         "The number is not in the evidence in digits, but could follow from numbers in the quotes or cited facts, as 75% from "
         "25%."),
        ("number_not_in_given_part", "unclear", "exact", "find_evidence",
         "The number was not found in the evidence in digits, and a source named is incomplete."),
        ("number_not_found", "problem", "guess", "fix_claim",
         "The number was looked for in digits and is neither in the evidence nor in a calculation from it. The source may "
         "still write it in words. A source whose id is unknown was not searched."),
        ("calculation_wrong", "problem", "exact", "fix_claim",
         "The calculation gives another result: the number is wrong, or the calculation is. 25% counts as 25. A result that has "
         "only another sign is number_unclear, if no other calculation gives the number: a fall is (old - new) / old * 100."),
        ("calculation_input_not_found", "problem", "exact", "record_calculation",
         "An input of the calculation is not in the quote or fact it names in digits, or not clearly one number there, or that "
         "quote is missing or does not stand where it is said to."),
        ("calculation_not_allowed", "problem", "exact", "record_calculation",
         "The calculation cannot be read or done. Its result and each input must be one number in digits, not a time or a range "
         "such as 8:30 or 5 to 7. It may use only its inputs, all of them, + - * /, brackets and some numbers: 100 and 1000; 2, "
         "3, 4, 7, 10, 12, 24, 52, 60 and 365 to multiply or divide something by; and the number of inputs to divide by, for an "
         "average. Every step has an input in it: a * 60 * 24, not 60 * 24 * a. It is also refused if it divides by zero, has "
         "more than 16 operations, or takes something from itself or divides it by itself, as in a - a."),
        ("calculation_unused", "problem", "exact", "record_calculation",
         "The text does not hold the result of the calculation in digits, and has a number that neither the evidence nor "
         "another calculation shows."),
        ("calculation_not_needed", "unclear", "exact", "drop_calculation",
         "The text does not hold the result of the calculation in digits. The evidence or another calculation shows every "
         "number that the text has in digits, so the text has the result in words, or nothing needs the calculation, or it "
         "contradicts the text."),
        ("answer_blank", "problem", "exact", "fix_claim", "The answer has no text besides citations."),
        ("sentence_uncited", "problem", "guess", "fix_claim", "The sentence or table row cites no fact."),
        ("citation_unknown", "problem", "exact", "fix_claim", "The citation names a number that no fact has."),
        ("number_in_other_fact", "problem", "exact", "fix_claim",
         "No cited fact has the number in digits, but a fact the sentence does not cite has it, or it follows by a recorded "
         "calculation from one."),
    )
}  # fmt: skip

# "False positives" and "Fehlalarme" are results of a test, not a verdict.
_NO_TEST_RESULT = "(?![ -]?(?:positi|negati|n[ée]gati|alarm))"
# Regular expressions for words beside a quote that may reverse it, in English, Russian, German, French and Spanish.
NEGATIONS = (
    r"no(?!\.\s?\d)", "not", "never", "none", "neither", "nor", "without", "cannot", "fails? to", "failed to", "failure to",
    "lack(?:s|ed)? of", "lack(?:s|ed)? evidence", "rather than", "instead of", "unlikely", "untrue", "unproven", "myth",
    f"(?:false(?:ly)?|falsch|fals[oa]s?|faux|fausses?){_NO_TEST_RESULT}", "wrong that", "unwahr",
    "неверно", "ложн\\w+", "опроверг\\w+", "widerlegt",
    "den(?:y|ies|ied)", "refut(?:e|es|ed)", "disprov(?:e|es|ed)", "rul(?:e|es|ed) out", "не", "нет", "ни", "без", "никогда",
    "nicht", "kein(?:e[mnrs]?)?", "nie(?:mals)?", "ohne", "weder", "statt", "(?-i:ne)", "pas(?!-de-)", "aucune?", "jamais",
    "sans(?! (?:doute|surprise))", "nunca", "jamás", "[Ss]in(?! (?:embargo|duda|taxes))", "ning(?:ún|una?)", "tampoco",
)  # fmt: skip
# Words that a full stop follows without ending the sentence, then those of which that is so only if a small letter or
# a digit comes next, and those that need a digit: "e.g. North", "5 p.m. on", "no. 5".
ABBREVIATIONS = frozenset(
    "dr mr mrs ms prof st vs etc e.g i.e fig figs approx al inc ltd co jr sr dept est ca cf eq ref refs vol pp sec ch ed eds"
    " u.s u.k z.b d.h i.d.r u.a bzw vgl ggf evtl sog bspw mio mrd tsd mln bln str ex т.е т.д т.п т.к т.н г гг руб долл млн млрд тыс др им ул см стр"
    " рис табл напр".split()
)
_ABBREVIATIONS_WITHIN = frozenset("a.m p.m corp ph.d min max avg incl excl inkl exkl env usw u.s.a мин макс".split())
_ABBREVIATIONS_OF_DIGITS = frozenset(
    "no nos nr jan feb mar apr jun jul aug sep sept oct nov dec dez okt mär янв фев февр мар апр июн июл авг сен сент окт ноя нояб дек".split()
).union(name[:-1].casefold() for names in MONTHS for name in names if name[-1] == ".")
# A number with a point is an ordinal behind one of these words, in front of a month, and in front of "und 2.".
_BEFORE_ORDINAL = re.compile(
    r"(?<!\w)(?<!\bi )(?:am|vom|zum|zur|im|beim|den|dem|der|des|das|die|jede[mnrs]?|\d{1,2}\. (?:und|oder|bis|sowie))\s{1,2}\d{1,2}\Z",
    re.IGNORECASE,
)
_AFTER_ORDINAL = re.compile(
    r"\s{1,2}(?:(?:Januar|Februar|März|Mai|Juni|Juli|Oktober|Dezember)\b|(?:April|August|September|November)\s{1,2}\d{4}(?!\d)"
    r"|(?:und|oder|bis|sowie)\s(?:(?:zum|zur|am|im|den|dem|der)\s)?\d{1,2}\.)"
)
_NEGATION = re.compile(rf"\b(?:{'|'.join(NEGATIONS)})\b|n['’]t\b|\bn['’](?=[^\W\d_])", re.IGNORECASE)
# What reverses a statement from behind it: the denial of its verb, or a verdict on it. "3 ports without a cable" does not,
# and neither does a contrast as in "150 tonnes in 2025, not 140". A German denial can stand further behind.
_NEGATION_BEHIND = re.compile(
    r"(?<!,)(?<!,\s)\b(?:(?P<far>nicht|nie|niemals|keine[mnrs]?)|not|pas|не(?=\s(?:\d|[ав]\b|на\b|к\b|из\b)))\b"
    r"|\b(?:never|cannot|никогда|не(?!\s(?:\d|[ав]\b|на\b|к\b|из\b))|jamais|nunca|jamás)\b|n['’]t\b"
    # The Spanish "no" stands in front of a verb: "no está demostrado". Behind a comma it is a contrast: ", no los sueldos".
    r"|(?<!,)(?<!,\s)\bno\s(?:est[áa]n?|es|son|fue(?:ron)?|eran?|ha[ny]?|hay|se|puede[n]?|pudo|tiene[n]?|existe[n]?|funciona|queda|qued[óo]|lo|la|los|las|le)\b"
    r"|\b(?:absent|untrue|wrong|incorrect|denied|refuted|disproved|disproven|unproven|rejected|ruled\sout"
    r"|(?:in|under)\sno\s(?:way|case|circumstances?|event)|at\sno\s(?:time|point)|by\sno\smeans"
    rf"|(?:false|falsch|faux|fausses?|fals[oa]s?){_NO_TEST_RESULT}|unwahr|widerlegt|fehlt|fehlen|desmentid[oa]s?"
    r"|неверн\w+|ложн\w+|опроверг\w+|отсутству\w+)\b",
    re.IGNORECASE,
)
# "The vaccine causes" | "no harm", and the Spanish "Los precios" | "no subieron". "No. 5" is a number, and "no more than" none.
# The Portuguese "no" is "in the": "no ano passado", "no final de maio".
_NO_BEHIND = re.compile(
    r"\s+no\s+(?!(?:more|less|fewer|later|earlier|other|matter|doubt|s[óo]lo|solamente|obstante|menos|m[áa]s)\b)"
    r"(?!(?:ano|mês|dia|país|mundo|início|período|primeiro|segundo|último|caso|(?:final|total)\s(?:d[eao]s?|dest[ea]))\b)(?=[^\W\d_])"
)
_NEXT_STATEMENT = re.compile(r"\s*(?:and|und|et|y|и)\b", re.IGNORECASE)
_JAPANESE_DENIAL = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]{0,4}?(?:ない|なかった|なく|ません|無い)")
# A denial in brackets is one of what stands in them.
_IN_BRACKETS = re.compile(r"\([^()]*\)|（[^（）]*）")
_CLAUSE_END = re.compile(
    r"[;:—]|\s–\s|,\s+(?:but|however|yet|while|whereas|но|однако|а|aber|mais|pero)\b|\b(?:but|however)\b", re.IGNORECASE
)
_SPACELESS = re.compile(f"[{SPACELESS}]")
_RAISED_DIGITS = "¹²³⁴⁵⁶⁷⁸⁹⁰"
_LOWERED_DIGITS = "₀₁₂₃₄₅₆₇₈₉"
_SCRIPT_RUN = re.compile(f"[{_RAISED_DIGITS}]+|[{_LOWERED_DIGITS}]+")
# Other plain digits for the raised and lowered ones. What is normalized from them differs only where one of these stood.
_OTHER_DIGITS = {ord(digit): str((unicodedata.digit(digit) + 1) % 10) for digit in _RAISED_DIGITS + _LOWERED_DIGITS}
_LETTER = rf"[^\W\d_{_RAISED_DIGITS}{_LOWERED_DIGITS}]"
# It shows where a word may be broken, and is no end of one. Normalizing takes it away.
_SOFT_HYPHEN = "\u00ad"
_HYPHENS = f"-‐‑－﹣{_SOFT_HYPHEN}"
_INSIDE_WORDS = f"{_HYPHENS}−"  # the minus sign as in "m−2"

# What stands directly beside a word or number and belongs to neither: the number of a note, a dash, and the hyphen of
# "Ein- und Ausfuhr". A normalized form shows them as digits and hyphens like any other. The text as written tells which
# they are, and these signs take their places in what is normalized from it (``_Text.marked``). Plain digits behind a
# year may be decimals after all.
_NOTE, _PERHAPS_A_NOTE, _LONE_DASH, _LONE_DASH_AT_LINE_END = "\x10", "\x11", "\x12", "\x13"
# The same for the dash of a range that would else join two words, "5 mg-10 mg". A quote that ends there has one side of it.
_RANGE, _RANGE_AT_LINE_END = "\x14", "\x15"
_NOTES, _RANGES = f"{_NOTE}{_PERHAPS_A_NOTE}", f"{_RANGE}{_RANGE_AT_LINE_END}"
_APART = f"{_NOTES}{_LONE_DASH}{_LONE_DASH_AT_LINE_END}{_RANGES}"
# The end of a line with the blanks around it, which normalizing takes away behind a hyphen.
_BLANK = "[ \t\u00a0\u00ad\u2000-\u200a\u202f\u205f\u3000]"
_LINE_BREAK = rf"(?:{_BLANK}*+\n{_BLANK}*+)"
# In the text as written two signs give way to others, which show the search what they are. A hyphen that breaks a word
# at the end of a line becomes a letter that no text has; between two digits it is the dash of a range. An en dash
# behind one of these prefixes becomes a hyphen, "non–small cell lung cancer": they turn a word around or place it in
# time.
_JOINT, _HYPHEN_FOR_DASH = "\u3164", "﹣"
_BROKEN_WORD = re.compile(
    rf"[-‐‑－﹣](?:(?<=[^\W\d_][\s\S]){_LINE_BREAK}(?=[^\W_])|(?<=\d[\s\S]){_LINE_BREAK}(?=[^\W\d_]))"
)
_PREFIXES = ("ex|не", "non|pre|pré|não|pós|экс", "anti|post|semi|анти|пост", "nicht", "pseudo|псевдо")  # by length
_LAST_LETTERS = "".join(sorted({name[-1] for names in _PREFIXES for name in names.split("|")}))  # asked for first
_DASH_OF_PREFIX = re.compile(
    rf"[–‒](?<=(?i:[{_LAST_LETTERS}])[\s\S])(?:"
    + "|".join(rf"(?<=(?<!{_LETTER})(?i:{names})[\s\S])" for names in _PREFIXES)
    + ")"
)
_IN_A_NOTE = re.compile(f"(?<=[{_NOTES}])[{_NOTES}]")
# What the signs can stand for: digits and what parts two notes, a hyphen or dash with its line break, the end of a tag.
_MAY_BE_APART = re.compile(rf"[-‐‑－﹣–—‒⁻−\d{_RAISED_DIGITS},>{_JOINT}\n]")

_PERCENT = f"{PERCENT_SIGNS}﹪٪"  # with two that no number is read with
# What changes a number that ends in front of it, and what may do so. Blanks may stand between, with one line break.
_GAP = r"[^\S\n]{0,20}+\n?[^\S\n]{0,20}+"
_AMOUNT_WORDS = "|".join(
    re.escape(word).replace(r"\ ", r"\s+")
    for word in sorted([*PERCENT_WORDS, *_core_numbers._PER_MILLE_WORDS, *POINT_WORDS, *SCALE_WORDS], key=len, reverse=True)
)
# "3 × 4" and "1.2 × 10⁶" are one number. The letter x is a sign between two blanks, "3 x 4"; in "5 x1" it is a name.
# Other signs, and the blank that an invisible one leaves, make a product only with a power of ten, as in "1.2 · 10⁶":
# there is "2026 · 12 min read". In text that lost the place of the power, its minus sign still shows it: "1.2 · 10−6".
_POWER = rf"(?:[⁻⁺]?[{_RAISED_DIGITS}]|\^|\*\*)"
_DOTS = "·∙⋅"
_SECOND_FACTOR = re.compile(
    rf"(?:\s?(?:×|\\times)\s?|\s[xXхХ]\s)\d|\s?(?:[xXхХ{_DOTS}*]|\\cdot)\s?10(?:{_POWER}|[-−–]\d)"
)
# The same from behind: a sign as one character, with what a look back from it has to show, and perhaps a blank. Also
# the sign of a power, "10**6"; "^" is one of the signs directly in front of a number.
_FIRST_FACTOR = r"(?:(?<=[\d)\]][\s\S])|(?<=[\d)\]]\s[\s\S]))"
_BEFORE_FACTOR = (
    rf"(?:×{_FIRST_FACTOR}|s(?<=\\times))", rf"(?:[×xXхХ]{_FIRST_FACTOR}|s(?<=\\times))\s", r"\d\*\*",
)  # fmt: skip
_BEFORE_POWER_OF_TEN = tuple(rf"(?:[xXхХ{_DOTS}*]{_FIRST_FACTOR}|t(?<=\\cdot)){blank}" for blank in ("", r"\s"))
_BEHIND_FACTOR, _BEHIND_DOT = (
    re.compile("|".join(f"(?<={sign})" for sign in signs)) for signs in (_BEFORE_FACTOR, _BEFORE_POWER_OF_TEN)
)
_BEHIND_BLANK = re.compile(r"(?<=\d\s)")
_POWER_OF_TEN = re.compile(rf"10(?:(?P<raised>{_POWER})|[-−–]\d)")
_FLAT_POWER_OF_TEN = re.compile(r"10[-−+]?\d")
_FLAT_SECOND_FACTOR = re.compile(rf"(?:\s?(?:[xXхХ{_DOTS}*]|\\cdot)\s?|(?<=\d)\s){_FLAT_POWER_OF_TEN.pattern}")
_CARET = re.compile(r"\^(?=[^\s\[])")  # "2019^[3]^" has the number of a note
_BELONGS_TO_NUMBER = re.compile(
    rf"[+＋](?!\d)|{_CARET.pattern}|\*\*[-+−]?\d|(?![{_RAISED_DIGITS}]){RAISED}|\s10{_POWER}|{_SECOND_FACTOR.pattern}"
    rf"|(?:{_GAP}|[-‐‑])(?:[{_PERCENT}‰]|(?={_LETTER})(?i:{_AMOUNT_WORDS})(?!{_LETTER}))"
)
_MAY_BELONG_TO_NUMBER = re.compile(rf"\s?{OPEN_SCALE}|[ \u00a0\u202f\u2009]\d{{3}}(?!\d)|{_NOTE}|[・･](?=\d)")
_PERHAPS_DECIMALS = re.compile(rf"\.?{_PERHAPS_A_NOTE}")
# "can" is a part of "can't", and "m" of "m⁻²" and "m^-2". Without the minus sign only units and single letters have a
# power.
_BELONGS_TO_WORD = re.compile(rf"['’][tT](?!{_LETTER})|⁻[{_RAISED_DIGITS}]|\^\{{?[-−]\d")
_MORE_NUMBER_WORDS = frozenset(
    "half twice double doubled triple tripled quarter dozen thousand million billion".split()
)
# Behind the end of a sentence may come closing quotation marks, of which some languages open with what others close.
_SENTENCE_END = re.compile(
    r"(?<![.!?…])[.!?…]+(?:[\"'”’»“‘«)\]]|[ \u00a0\u202f]»(?!\w))*(?=\s|$)"
    # A particle goes on with the sentence, as in 「…。」と; しかし starts one.
    r"|[。！？]++(?:[」』”’）]++(?!と(?!ころ|くに|はいえ|りわけ)|って|など|から|[のがを]|に(?!もかか)|や(?!はり)|は(?!い)|で(?![もは])|も(?![しち]))|(?![」』”’）]))"
    r"|\n[ \t]*\n|\n(?=[ \t]*(?:[-*•#|]|\d{1,3}[.)]\s))"
)
_QUOTATION_MARK = re.compile("[\"'”’»“‘«]")
_NEXT = re.compile(r"\s*+(\S?)")
_POINTS = f".,{_DOTS}‧．，٫٬'’"
_POINT_OF_NUMBER = re.compile(r"\d[.,]")
_DECIMAL = re.compile(rf"\d[{_POINTS}]\d")
# A sign directly in front of a number: a minus sign, a comparison, "about", a power, or the percent sign of Turkish.
# The dash of a range is none. Its first number may end in a sign, as in "5°–10°C" and "5€–10€", in "a.m." or "p.m.",
# or in a full stop, a quotation mark or an asterisk behind its last digit; the same mark in front of the dash of "-5 is
# the one that opens. An arrow, "->5", and the marks of "~~5~~" are none either, and neither are two hyphens behind a
# word, "town--5", and three behind anything but a number and its sign. Elsewhere the last one may be a minus sign, as in
# "-20°C--80°C".
_HYPHEN_AS_SIGN = (
    rf"(?<!(?<!°){_LETTER}-)(?<!(?<!°)[^\d{_RAISED_DIGITS}{_PERCENT}‰°{CURRENCIES}]--)(?<!\A--)-"
)
_SIGN = re.compile(
    rf"(?:[<＜≤≥≦≧⩽⩾≲≳≈≃≅±∓^＾]|(?<![-=])[>＞]|(?<=[<>])=|(?<!\d)[{_PERCENT}]"
    rf"|(?:{_HYPHEN_AS_SIGN}|(?<!~)~|[‐‑‒–−⁻－﹣～〜∼])"
    rf"(?<![\w)\]{_PERCENT}‰°℃℉′″{_NOTES}][\s\S])(?<!(?i:[ap]\.m\.)[\s\S])"
    rf"(?<!\d[.\"'”’»*{CURRENCIES}][\s\S])(?<!\d\*\*[\s\S])(?<!\d\s[{CURRENCIES}][\s\S]))"
)
# A decimal point with nothing in front of it, as in ".5 percent", and not the full stop in "(see Table 2).15 patients".
# A quotation mark or an asterisk directly behind something closes it.
_LEADING_POINT = re.compile(
    rf"(?<![\w.,)\]{_PERCENT}‰”’{_NOTES}])(?<![^\s=(:\[{{][\"'*»])[.,]"
)
_NUMBER_AT_START = re.compile(r"[.,]?\d")
_AMOUNT, _CURRENCY_BEFORE = (re.compile(BEFORE_AMOUNT + end, re.IGNORECASE) for end in (r"\d", r"\Z"))
_LETTERS_OF_CURRENCY = re.compile(r"(?:US|[ACS]|NZ|HK)\Z", re.IGNORECASE)
# The same for a pattern that looks back: all of one entry have the same length, from one character to four.
_LETTERS_IN_FRONT = ("(?i:[ACS])", "(?i:US|NZ|HK)")
_BLANK_IN_AMOUNT = "[ \u00a0\u202f\u2009]"
_CURRENCIES_IN_FRONT = (
    f"[{CURRENCIES}]",
    rf"(?:[{CURRENCIES}]{_BLANK_IN_AMOUNT}|{_LETTERS_IN_FRONT[0]}\$)",
    rf"(?:{_LETTERS_IN_FRONT[0]}\${_BLANK_IN_AMOUNT}|{_LETTERS_IN_FRONT[1]}\$|(?i:{CURRENCY_CODES}))",
    rf"(?:{_LETTERS_IN_FRONT[1]}\$|(?i:{CURRENCY_CODES})){_BLANK_IN_AMOUNT}",
)
# The number of a note in raised digits, and what makes them a power instead: 10 or one digit in front of them, a unit,
# or a single letter. "Ca²⁺" has a charge, and "CO²" is how many write the gas. In front of a word they are a note's,
# too, but "¹⁴C" and "³He" are isotopes.
_RAISED_NOTE = re.compile(
    rf"(?<![{_RAISED_DIGITS}])(?<![{_RAISED_DIGITS}][,–⁻-])[{_RAISED_DIGITS}]++(?:[,–⁻-][{_RAISED_DIGITS}]++)*+(?![⁺⁻])"
)
_BASE_AT_END = re.compile(r"(?:(?<![\w.,])|(?<=(?<![^\W\d_])[xXхХ])|(?<=\\times)|(?<=\\cdot))(?:\d|10)\Z")
_UNIT_AT_END = re.compile(
    r"(?<![^\W\d_])(?:(?!(?<=\d0)s)[^\W\d_]"  # not the "s" of "the 1990s"
    r"|[kcdmnµμh]m|ft|in|yd|mi|sec|min|hr|[kmµμ]g|ml|[km]w|k?pa|mol|hz|[kmgt]?ev|ha|px|pixels?"
    r"|км|см|мм|дм|га|сек|кг|feet|inch(?:es)?|yards?|miles?|deg|arc(?:min|sec)|(?-i:[CNS]O|[CN]H|PO)"
    r"|(?:(?:k|ch|qu)il[oóô]|[cz]ent[ií]|mill?[ií]|mi[ck]r[oóô]|nan[oóô]|d[eé][cz][ií]|d[eé][ck][aáâ]|he[ck]t[oóô])?"
    r"(?:met(?:er|re)[ns]?|mètres?|metr(?:os?|i))"
    r"|(?:кило|санти|милли|микро|нано|деци|дека|гекто)?метр(?:ами?|ах?|ов|ом|[уые])?"
    r"|(?:(?<=\bper\s)|(?<=\bpar\s)|(?<=\bpor\s)|(?<=\bpro\s)|(?<=\bв\s)|(?<=/))"
    r"(?:second[eo]?s?|segundos?|sekunden?|секунд[уы]?))\Z",
    re.IGNORECASE,
)
# Behind these a raised 2 is the number of a note as often as a power: square miles are mostly written in words or as "mi²".
_MOSTLY_WITHOUT_POWER = frozenset(("feet", "inch", "inches", "yard", "yards", "mile", "miles"))
# Of a word with one or two letters they tell whether it can be the symbol of an isotope: "¹⁰Be", "²³Na" and "¹³¹I" can,
# "¹²In" and "¹I" cannot. I, U and W have no isotope with fewer than three digits.
_ONE_DIGIT, _TWO_DIGITS = (
    rf"(?<=(?<![{_RAISED_DIGITS}]){digits})" for digits in (f"[{_RAISED_DIGITS}]", f"[{_RAISED_DIGITS}]{{2}}")
)
_NOTE_IN_FRONT = re.compile(
    rf"\d|{_LETTER}{{3}}|(?:{_ONE_DIGIT}|{_TWO_DIGITS})(?![HDBCNOFPSKVY]){_LETTER}(?!\w)"
    rf"|(?:{_ONE_DIGIT}|{_TWO_DIGITS}(?<=¹[\s\S])(?!Ne(?!{_LETTER})))(?!(?:He|Li|Be)(?!{_LETTER})){_LETTER}{{2}}"
)
# The same in plain digits, as text without its tags and the text of a PDF file have it: "insects12" behind a word of
# four or more letters, "since 2019.13 However" behind a year, and "1Excludes" at the start of a line.
_PLAIN_NOTE = re.compile(
    rf"\d(?<!\d\d)(?:(?<=[^\W\d_{SPACELESS}]{{4}}\d)(?<!\\times\d)\d{{0,2}}(?:[,–-]\d{{1,3}})*(?!\w|[.,]\d|\^)"
    rf"|(?<=(?:1\d|20)\d\d\.\d)\d{{0,2}}(?:[,–-]\d{{1,3}})*(?=\s|\Z)|(?<!\w\d)\d?(?={_LETTER}{{4}}))"
)
_LINE_START, _LINE_END = re.compile(r"(?:\A|\n)[^\S\n]*\Z"), re.compile(r"[^\S\n]*(?:\n|\Z)")
# A year and its full stop, also in "5.10.2019.", but no amount of money and no value as in "Price: 1999.95".
_YEAR_AT_END = re.compile(
    rf"(?:(?<![\d.,:|=<>~±≤≥≈{CURRENCIES}])(?<![:|={CURRENCIES}]\s)(?<!(?:{CURRENCY_CODES}))(?<!(?:{CURRENCY_CODES})\s)"
    rf"(?<!\b(?:Fr|Rs)\s)(?<!\b(?:Fr|Rs)\.\s)|(?<![\d.,])\d{{1,2}}\.\d{{1,2}}\.)(?:1\d|20)\d\d[.,]\Z",
    re.IGNORECASE,
)
# What makes the digits behind it decimals although it starts with a capital.
_CAPITAL_UNITS = (
    rf"(?:(?:{CURRENCY_CODES}|(?i:{_AMOUNT_WORDS}|euros?|dollars?|pounds?|pfund|francs?|franken|rubel|kronen|pesos?|yen"
    rf")|(?:{_LETTER}[\w.]{{0,20}}\s){{1,2}}(?:dollars|pounds|francs|pesos|rupees|kron\w+)"
    r"|(?:Quadrat|Kubik)?(?i:kilo|zenti|milli|mega|giga)?(?i:metern?|gramm|liter|watt|tonnen?|hektar(?:en?)?|stunden?))"
    rf"(?!{_LETTER})|(?:[KMGTPE]?(?:W[hp]?|Hz|B|bit|eV|Pa|J|VA?|N|g|t|L|Bq|Sv|Gy|cal)|[KCFTÅΩ]|DM)(?!\w))"
)
_OPENING = r"(?:[\"'“”„«»‘’¿¡*_]++\s?+)?+"
# What such digits may be the number of a note in front of: the end of the text or the paragraph, a heading, a list, a
# table, or a word with a capital. A bracket or a number shows an amount: "1850.5 (SD 320.4)".
_BEHIND_NOTE = re.compile(
    rf"[^\S\n]*+(?:\Z|\n[^\S\n]*+(?:\Z|[\n#|>*•–-]))"
    rf"|(?!{_GAP}{_OPENING}{_CAPITAL_UNITS}){_GAP}{_OPENING}(?P<letter>{_LETTER})"
)
# What joins nothing to a word or number: a dash, and a hyphen in front of "and" and the like, "Ein- und Ausfuhr", also
# without its blank. In front of a number an en dash may be a minus sign, which stays as it is.
_JOINS_NOTHING = re.compile(
    rf"[-‐‑－﹣–‒—](?:(?<=—)|(?<=[–‒])(?={_LINE_BREAK}|{_LETTER}|(?<=[\w{_NOTES}][\s\S])\w)"
    rf"|(?={_LINE_BREAK}?(?:and|or|und|oder|bzw\.?|et|ou|или)\s)"
    rf"|(?={_LINE_BREAK}?[yoи]\s)(?<={_LETTER}{{2}}[\s\S]))"  # but "the x-y plane"
    rf"(?:({_LINE_BREAK})(?=\S)|(?!{_LINE_BREAK}))"
)
# The end of a tag is no "more than": "<td>5 people".
_TAG = re.compile(r"(</?[A-Za-z][A-Za-z0-9]*(?:\s[^<>=]*+=[^<>]*+|\s?/)?)>")
_MIDDLE_DOT_BEFORE = re.compile(r"\d[・･]\Z")
# Thousands with a blank: "1 " in front of "200", or "120" in front of " 000".
_THREE_DIGITS = re.compile(r"\d{3}(?!\d)")
_PLAIN_GROUP_BEFORE = re.compile(r"(?<![\d.,])\d{1,3}[ \u00a0\u202f\u2009]\Z")
_PLAIN_GROUP_AFTER = re.compile(r"(?<![\d.,])\d{1,3}(?:[ \u00a0\u202f\u2009]\d{3})*\Z")
_FLAT_POWER, _RAISED_POWER = re.compile(r"[-−+]\d"), re.compile("[⁻⁺][⁰¹²³⁴⁵⁶⁷⁸⁹]")
# The two numbers of a range with what stands between them: "5–10%", "$5 million – $10 million", "5 to 10%", "5% to 10%",
# "between 5 and 10", "5 mg-10 mg", "28 Dec.–5 Jan.". In "rose by 5% to 10 million" there is none: with a word between
# them both have units of one kind, or only the second one has any. A dash with a blank in front of it alone is a minus
# sign, and one at the start of a line is that of a list.
_DASH_SIGNS = f"-‐‑–—−~～〜{_APART}"
_DASHES = f"[{_DASH_SIGNS}]{{1,3}}"  # "5--10", "−5–-3", "-5---3"
_DASH = rf"(?:{_DASHES}(?:{_SOFT_HYPHEN}+|{_LINE_BREAK}|\s)?|(?P<apart>[^\S\n]{_DASHES}\s)|から)"
_TO = r"\s(?:to|bis|до|à|a(?!\s\d+-))\s"  # "de 5 a 10", but not "in 2005 a 42-percent cut"
_AND = r"\s(?:and|und|et|y|и)\s"
_COUNT = r"[.,]?\d(?:[\d.,]*\d)?(?::\d\d)?"  # also "9:00"
_LARGE_SIGNS = "百千万萬亿億兆"
_SCALES_IN_RANGE = (*PERCENT_WORDS, *POINT_WORDS, *SCALE_WORDS, *filter(str.isascii, OPEN_SCALES))
# Any other word behind a number: a unit, what is counted, the name of a month, "p.m.", or the end of an ordinal.
_UNIT_LETTER, _UNIT_ENDS = (rf"[^\W\d_{_RAISED_DIGITS}{_LOWERED_DIGITS}{SPACELESS}]", rf"(?![^\W{SPACELESS}])\.?")
_OWN_UNIT = rf"(?:[ap]\.m\.|[°µμ]?{_UNIT_LETTER}{{1,16}}+(?:/{_UNIT_LETTER}{{1,8}}+){{0,3}}[²³]?{_UNIT_ENDS})"
_UNIT_IN_RANGE = (
    rf"(?:\s?(?:[{_PERCENT}‰{CURRENCIES}]|(?:{'|'.join(sorted(_SCALES_IN_RANGE, key=len, reverse=True))})(?!/{_LETTER}){_UNIT_ENDS}"
    rf"|[{_LARGE_SIGNS}]|°(?!{_LETTER})|{_OWN_UNIT}))?"
)
_WITHOUT_A_KIND = frozenset((*_SCALES_IN_RANGE, *_PERCENT, "‰", *CURRENCIES, *_LARGE_SIGNS))
_MONTH_NAMES = frozenset(name.rstrip(".").casefold() for names in MONTHS for name in names)
_KINDS_OF_UNITS = {
    "day": _MONTH_NAMES,
    "hour": ("am", "pm", "a.m", "p.m"),
    "place": ("st", "nd", "rd", "th"),
    "degree": ("°", "°c", "°f"),
}
_PLURALS = ("s", "es", "e", "n", "en", "er", "a", "а", "и", "ы", "я", "ов")
_MONEY_WORD = re.compile(rf"{CURRENCY_CODES}|{_core_numbers._CURRENCY_WORDS}", re.IGNORECASE)
_MONEY = rf"(?:[{CURRENCIES}]\s?|(?:{CURRENCY_CODES})\s?)?"
_MONTH = rf"(?:{'|'.join(sorted(_MONTH_NAMES, key=len, reverse=True))})\b"
_NTH = rf"(?:(?P<nth>\.)|(?:st|nd|rd|th)(?=\s{_MONTH}))?"  # "28. Dez.", "28th Dec"
_FIRST_OF_RANGE = re.compile(
    rf"(?:(?P<between>\b(?:between|zwischen|entre|между)\s)?(?P<number>{_MONEY}{_COUNT})){_NTH}(?P<unit>{_UNIT_IN_RANGE})"
    rf"(?:{_DASH}|(?P<to>{_TO})|(?P<and>{_AND})){_MONEY}\Z",
    re.IGNORECASE,
)
_SECOND_OF_RANGE = re.compile(
    rf"(?:{_DASH}|(?P<to>{_TO})|(?P<and>{_AND}))(?P<number>{_MONEY}{_COUNT}){_NTH}(?P<unit>{_UNIT_IN_RANGE})", re.IGNORECASE
)
_AMOUNT_AT_START = re.compile(rf"(?P<number>{_MONEY}{_COUNT}){_NTH}(?P<unit>{_UNIT_IN_RANGE})", re.IGNORECASE)
_AMOUNT_AT_END = re.compile(
    rf"(?P<between>\b(?:between|zwischen|entre|между)\s)?(?P<number>{_MONEY}(?<![\d.,]){_COUNT}){_NTH}(?P<unit>{_UNIT_IN_RANGE})\Z",
    re.IGNORECASE,
)
# The same for days as English writes them: "Dec. 28–Jan. 5", "Dec 28, 2019-Jan 5, 2020".
_DAY = rf"\b{_MONTH}\.?\s\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s\d{{4}})?(?!\d)"
_DAY_AT_START, _DAY_AT_END = (re.compile(pattern, re.IGNORECASE) for pattern in (_DAY, rf"{_DAY}\Z"))
_FIRST_DAY = re.compile(rf"{_DAY}(?:{_DASH}|{_TO})\Z", re.IGNORECASE)
_SECOND_DAY = re.compile(rf"(?:{_DASH}|{_TO}){_DAY}", re.IGNORECASE)
# A hyphen or dash behind a number with a unit, an ordinal or a day, and in front of another number or day, with what
# stands in front of it from the last digit on. It seems to join words or to be a sign: "5 mg-10 mg", "28 Dec.–5 Jan.". Of
# two dashes the second one can be a minus sign.
_DASH_OF_RANGE = re.compile(
    rf"(?P<front>\d(?!\d){_NTH}(?:\s?(?P<unit>{_OWN_UNIT})|(?<=\.)))[-‐‑–‒—−](?P<end>{_LINE_BREAK})?"
    rf"(?={_MONEY}{_COUNT}{_NTH.replace('?P<nth>', '?P<other_nth>')}(?:\s?(?P<other>{_OWN_UNIT}))?)"
    rf"|(?P<day>\d(?!\d)(?:st|nd|rd|th)?)[-‐‑](?P<day_end>{_LINE_BREAK})?(?=[^\W\d_])(?={_DAY})",
    re.IGNORECASE,
)
_BEHIND_RANGE = re.compile(rf"[{_RANGES}]{_SOFT_HYPHEN}*{_MONEY}\Z", re.IGNORECASE)
_LONGEST_LINE_BREAK = 32
# A number that ends a name, as in "COVID-19 COVID-19", has no unit behind it.
_NUMBER_OF_NAME = re.compile(rf"{_LETTER}[-‐‑]{_LINE_BREAK}?\d{{1,8}}\Z")
_YEAR = re.compile(r"(?:1[89]|20)\d\d")
# 1兆2,300億 and 3万5000 go on behind each of these signs.
_PART_BEHIND = re.compile(rf"\d[{_LARGE_SIGNS}](?=\d)")
_LIST_MARKER = re.compile(r"\d{1,3}(?:\.\d{1,3})*\.")
_BLANKS = re.compile(r"\s*+")
_LAST_WORD = re.compile(r"[^\s(\[«“\"]*\Z")
# "m w.e. over", "м в.э. в год", "s.n.m. y": single letters with points between them, which only a small letter goes on.
_SINGLE_LETTERS = re.compile(r"(?:[^\W\d_]\.)+[^\W\d_]")
# A run of digits with what separates or groups them. It starts at the start of its digits, and nothing is read twice.
_DIGITS = re.compile(
    r"(\d(?<!\d\d)(?<!\d[.,]\d)(?:\d{0,2}(?:[ \u00a0\u202f\u2009]\d{3}){1,6}(?!\d)(?:[.,]\d++)?|\d*+(?:[.,]\d++)*+))"
)

# How far a sentence is looked for on each side of a quote.
_SENTENCE_REACH = 1000
# So many places of a quote are looked at one by one before the text is searched for whole places only.
_FEW_PLACES = 4
# So many numbers of another source are compared with those of a quote that have the same digits.
_MOST_COMPARED_NUMBERS = 1024
_BLOCK = 1 << 16
# How far the other number of a range is looked for.
_LONGEST_AMOUNT = 48

_ARITHMETIC = Context(
    prec=100, rounding=ROUND_HALF_EVEN, Emin=-999_999, Emax=999_999, capitals=1, clamp=0, flags=[], traps=[]
)
_POLICY = {"mode": "rounded", "precision": 28, "scale": None, "rounding": "ROUND_HALF_EVEN"}
_FACTORS = (100, 1000)
# These only multiply and divide: parts, quarters and tens, days of a week, weeks and months of a year, hours, minutes, days.
_ONLY_FACTORS = (2, 3, 4, 7, 10, 12, 24, 52, 60, 365)


# --------------------------------------------------------------------------- texts


def sentences(text: str, start: int = 0, end: int | None = None) -> list[tuple[int, int]]:
    """Where the sentences between two places of a text start and end, without the blanks around them.

    A sentence ends at ``.``, ``!``, ``?``, ``…`` or their Chinese and Japanese forms, at an empty line, and before
    the item of a list, a heading or a table row. The point of an abbreviation, an initial, a decimal, a list number
    or an ordinal as in "am 14. März" does not end one. The two places are read like those of a slice.
    """
    start, end, _ = slice(start, end).indices(len(text))
    if start >= end:
        return []
    found, at = [], start
    first = _BLANKS.match(text, at, end).end()  # once for each sentence, however many points it has
    for match in _SENTENCE_END.finditer(text, start, end):
        if match.group()[0] in ".!?…" and _goes_on(text, at, first, match, end):
            continue
        found.append((at, match.end()))
        at = match.end()
        first = _BLANKS.match(text, at, end).end()
    found.append((at, end))
    trimmed = [_trimmed(text, *span) for span in found]
    return [span for span in trimmed if span[0] < span[1]]


def _goes_on(text: str, start: int, first: int, match: re.Match[str], end: int) -> bool:
    """Whether a sentence goes on behind a sign that can end it. It starts at ``start``, its first word at ``first``."""
    signs, after = match.group(), _NEXT.match(text, match.end(), end)[1]
    quoted = _QUOTATION_MARK.search(signs) is not None
    if after.islower() and (quoted or signs[0] == "…" or signs[:2] == ".."):
        return True  # "Is it?" he asked; "North [...] is the fastest"
    if signs[0] != ".":
        return False
    if _LIST_MARKER.fullmatch(text, first, match.end()):
        return True
    if quoted:  # a point inside quotation marks ends their sentence
        return False
    last = _LAST_WORD.search(text, max(start, match.start() - 16), match.start()).group().lower()
    return (
        last in ABBREVIATIONS
        or (len(last) == 1 and last.isalpha())
        or (last in _ABBREVIATIONS_WITHIN and (after.islower() or after.isdecimal()))
        or (after.islower() and _SINGLE_LETTERS.fullmatch(last) is not None)
        or (last in _ABBREVIATIONS_OF_DIGITS and after.isdecimal())
        or (last.isdecimal() and len(last) <= 2 and _is_ordinal(text, start, match.start(), match.end()))
    )


def _is_ordinal(text: str, start: int, point: int, end: int) -> bool:
    """Whether a number with a point behind it is an ordinal, as German writes them."""
    before = _BEFORE_ORDINAL.search(text, max(start, point - 16), point)
    return before is not None or _AFTER_ORDINAL.match(text, end) is not None


def _trimmed(text: str, start: int, end: int) -> tuple[int, int]:
    part = text[start:end]
    return start + len(part) - len(part.lstrip()), end - len(part) + len(part.rstrip()) if part.strip() else start


class _Text:
    """One text of a source and what is made of it, each once: its forms, its numbers, its lines.

    ``raw`` is the text as it is written, with a line feed alone where ``given`` has a carriage return in front of it, so
    that no rule sees a difference. Every place is one in ``raw``, except where a request gives it or a result shows it.
    """

    def __init__(self, given: str) -> None:
        self.given = given
        self.raw, self._returns = _core_numbers._with_line_feeds(given)
        self._forms: tuple[str, str, str] | None = None
        self._numbers: NumberIndex | None = None
        self._lines: str | None = None
        self._breaks: list[int] = [0]
        self._between: _BetweenNumbers | None = None
        self._markers: list[re.Match[str]] | None = None
        self._headings: list[tuple[re.Match[str], str]] | None = None
        self._powers: tuple[tuple[int, ...], ...] | None = None

    def powers(self, step: int) -> tuple[int, ...]:
        """The places in a normalized form where the text, or the quote, has a raised or lowered digit beside a digit.

        Normalizing makes "10⁶" to "106", "¹12" to "112" and "log₁₀2" to "log102", which say other numbers. A sign may
        stand between, as in "10⁻⁶", and the point behind a number, as in "45.¹³". Beside letters only, as in "CO₂", and
        behind a year and its full stop they change no number.
        """
        if step == 0:
            return ()
        if self._powers is None:

            def other(run: re.Match[str]) -> str:
                start, end = run.span()
                start -= self.raw[max(0, start - 1) : start] in ("⁺", "⁻", "₊", "₋")
                beside = self.raw[max(0, start - 1) : start].isdecimal() or self.raw[end : end + 1].isdecimal()
                if _POINT_OF_NUMBER.match(self.raw, max(0, start - 2), start):
                    beside = beside or not _is_year(self.raw, start)
                return run.group().translate(_OTHER_DIGITS) if beside else run.group()

            changed = _SCRIPT_RUN.sub(other, self.raw)
            forms = () if changed == self.raw else _core_quotes._quote_forms(changed)
            self._powers = tuple(
                tuple(place for place, pair in enumerate(zip(self.form(kind), form, strict=True)) if pair[0] != pair[1])
                for kind, form in enumerate(forms)
            ) or ((), (), ())
        return self._powers[step]

    def form(self, step: int) -> str:
        """The text in the form of a step of the search. The places in the first are those of the text as written."""
        if step == 0:
            return self._as_written
        if self._forms is None:
            self._forms = _core_quotes._quote_forms(self.raw)
        return self._forms[step]

    @cached_property
    def _with_hyphens(self) -> str:
        """The text as written, with a hyphen for a dash behind a prefix."""
        return self.raw if self.raw.isascii() else _DASH_OF_PREFIX.sub(_HYPHEN_FOR_DASH, self.raw)

    @cached_property
    def _as_written(self) -> str:
        """The same with letters for a hyphen that breaks a word at the end of a line."""
        return _BROKEN_WORD.sub(lambda found: _JOINT * len(found[0]), self._with_hyphens)

    @cached_property
    def marked(self) -> _Text | None:
        """The same text with signs for the numbers of notes and for dashes, or ``None`` if it has neither.

        Every sign takes the place of one character, in the text and in its forms.
        """

        def note(found: re.Match[str]) -> str:
            if not _is_note(self.raw, *found.span()):
                return found[0]
            behind_a_year = found[0][0].isdecimal() and self.raw[found.start() - 1 : found.start()] == "."
            perhaps = behind_a_year or _may_be_power(self.raw, found.start())
            return (_PERHAPS_A_NOTE if perhaps else _NOTE) * len(found[0])

        def dash(found: re.Match[str]) -> str:
            return _LONE_DASH_AT_LINE_END + _SOFT_HYPHEN * len(found[1]) if found[1] else _LONE_DASH

        def dash_of_range(found: re.Match[str]) -> str:
            front, end = found["front"] or found["day"], found["end"] or found["day_end"] or ""
            if len(end) > _LONGEST_LINE_BREAK or not _is_dash_of_range(found):
                return found[0]
            return front + (_RANGE_AT_LINE_END if end else _RANGE) + _SOFT_HYPHEN * len(end)

        text = _PLAIN_NOTE.sub(note, self._with_hyphens)
        text = _DASH_OF_RANGE.sub(dash_of_range, text)
        if not text.isascii():
            text = _RAISED_NOTE.sub(note, text)
        text = _TAG.sub(rf"\1{_LONE_DASH}", _JOINS_NOTHING.sub(dash, text))
        return None if text == self._with_hyphens else _Text(text)

    def beside(self, step: int) -> str | None:
        """A form with these signs, which tell what stands beside a place of the form, or ``None`` if there are none."""
        return None if self.marked is None else _in_step(self.marked, step, self.form(step))

    @property
    def numbers(self) -> NumberIndex:
        if self._numbers is None:
            self._numbers = NumberIndex(self.raw)
        return self._numbers

    def named_part(self, hint: str, *, headings: bool = True) -> tuple[tuple[int, int] | None, str]:
        """Where the page or section that ``resolve_anchor`` selects starts and ends, and the status of the hint.

        A title is no part of a text, so a hint that means the title is never found, and no more of a text would help.
        Without ``headings`` a page counts only where a line of its own marks it.
        """
        if not hint or _core_quotes.resolve_anchor({}, "", hint)[1]["type"] == "title":
            return None, "never"
        if self._markers is None or self._headings is None:
            self._markers, self._headings = _core_quotes._page_markers(self.raw), _core_quotes._headings(self.raw)
        page = _core_quotes._page_span(self.raw, hint, self._markers, self._headings if headings else [])
        span, anchor = _core_quotes._section_span(self.raw, hint, self._headings) if page is None else page
        return span, anchor["status"]

    def has_line(self, words: str) -> bool:
        """Whether a line of the text, normalized, is exactly these words, whatever full stop ends it."""
        if self._lines is None:
            plain = _core_quotes._plain(self.raw)
            self._lines = "\n".join(["", *(" ".join(line.split()) for line in plain.split("\n")), ""]).casefold()
        return any(f"\n{words}{end}\n" in self._lines for end in ("", ".", "!", "?"))

    @property
    def between_numbers(self) -> _BetweenNumbers:
        if self._between is None:
            self._between = _BetweenNumbers(self.raw)
        return self._between

    def line(self, place: int) -> int:
        """The number of the line a place is in, counted from 1."""
        block = place // _BLOCK
        while len(self._breaks) <= block:
            start = (len(self._breaks) - 1) * _BLOCK
            self._breaks.append(self._breaks[-1] + self.raw.count("\n", start, start + _BLOCK))
        return self._breaks[block] + self.raw.count("\n", block * _BLOCK, place) + 1

    def place(self, given: int) -> int:
        """The place in ``raw`` of one in the text as given."""
        return given - bisect_left(range(len(self._returns)), given, key=lambda index: self._returns[index] + index)

    def shown(self, start: int, end: int) -> str:
        """A part of the text as given."""
        return self.given[self._as_given(start) : self._as_given(end)]

    def position(self, index: int, start: int, end: int) -> dict[str, int]:
        """A place as a result shows it."""
        return {
            "text_index": index,
            "start": self._as_given(start),
            "end": self._as_given(end),
            "line": self.line(start),
        }

    def _as_given(self, place: int) -> int:
        return place + bisect_left(self._returns, place)


class _Part:
    """A part of a text that a quote names as its location, with the rest of the sentences at its ends."""

    def __init__(self, index: int, text: _Text, start: int, end: int) -> None:
        self.index = index
        first, last = _around(text.raw, start, start + 1)[0], _around(text.raw, end - 1, end)[1]
        self._raw, self._text = (text.raw, start, end), text
        self._before, self._inside = _Text(text.raw[first:start]), _Text(text.raw[first:end])
        self._whole, self._reach = _Text(text.raw[first:last]), slice(first, last)

    @cached_property
    def _marked(self) -> _Text | None:
        return None if self._text.marked is None else _Text(self._text.marked.raw[self._reach])

    def beside(self, step: int) -> str | None:
        """``_Text.beside`` for the form that ``region`` gives."""
        if step == 0:
            return self._text.beside(0)
        return None if self._marked is None else _in_step(self._marked, step, self._whole.form(step))

    def powers(self, step: int) -> tuple[int, ...]:
        """``_Text.powers`` of the form that ``region`` gives."""
        return self._whole.powers(step)

    def region(self, step: int) -> tuple[str, int, int]:
        """A form that shows what stands beside the part, and where the part starts and ends in it.

        In the form as written that is the whole text. Where normalizing joins the part to what stands beside it, the
        whole word there counts as well. In a script without blanks that is the character.
        """
        if step == 0:
            return self._text.form(0), *self._raw[1:]
        form, before, inside = self._whole.form(step), self._before.form(step), self._inside.form(step)
        start, end = _shared(form, before), _shared(form, inside)
        raw, first, last = self._raw
        if _in_a_word(form, start) and not _in_a_word(raw, first):
            while start and _joined(form[start - 1], form[start]):
                start -= 1
        if _in_a_word(form, end) and not _in_a_word(raw, last):
            end += 1
            while end < len(form) and _joined(form[end - 1], form[end]):
                end += 1
        return form, start, end


def _in_step(marked: _Text, step: int, form: str) -> str | None:
    """A form of a text with signs, if every place in it is the same as in the form without them."""
    beside = marked.form(step)
    if step == 2:  # it has no hyphen that stands at the end of a line, and so no dash there
        beside = beside.replace(_LONE_DASH_AT_LINE_END, "").replace(_RANGE_AT_LINE_END, "")
    return beside if len(beside) == len(form) else None


def _in_a_word(text: str, at: int) -> bool:
    """Whether a place stands between two letters, of which the first may have a mark such as a vowel sign."""
    if not 0 < at < len(text) or not text[at].isalnum():
        return False
    return text[at - 1].isalnum() or unicodedata.category(text[at - 1])[0] == "M"


def _shared(one: str, other: str) -> int:
    """How many characters two texts have in common at their start."""
    low, high = 0, min(len(one), len(other))
    while low < high:
        middle = (low + high + 1) // 2
        if one[low:middle] == other[low:middle]:
            low = middle
        else:
            high = middle - 1
    return low


class _Source:
    """One source: its texts, and the parts of them that quotes name as their location."""

    def __init__(self, given: dict[str, Any]) -> None:
        self.id: str = given["id"]
        self.complete: bool = given["complete"]
        self.texts = [_Text(text) for text in given["texts"]]
        self._hinted: dict[str, _Part | None] = {}
        self._parts: dict[tuple[int, int, int], _Part] = {}

    def selected(self, location: dict[str, Any]) -> _Part | None:
        """The one part of the source that a location selects."""
        if "text_index" in location:
            index, start, end = location["text_index"], location["start"], location["end"]
            if index >= len(self.texts) or not start < end <= len(self.texts[index].given):
                return None
            start, end = map(self.texts[index].place, (start, end))
            return self._part(index, start, max(end, start + 1))
        hint = location["hint"]
        if hint not in self._hinted:
            named = [(index, *text.named_part(hint, headings=False)) for index, text in enumerate(self.texts)]
            if all(status == "not_found" for *_, status in named):
                named = [(index, *text.named_part(hint)) for index, text in enumerate(self.texts)]
            parts = [(index, *span) for index, span, _ in named if span is not None]
            once = len(parts) == 1 and all(status != "ambiguous" for *_, status in named)
            self._hinted[hint] = self._part(*parts[0]) if once else None
        return self._hinted[hint]

    def lacks(self, hint: str) -> bool:
        """Whether no text has a page or section that a hint names, not even one of several."""
        return all(text.named_part(hint)[1] == "not_found" for text in self.texts)

    def _part(self, index: int, start: int, end: int) -> _Part:
        if (index, start, end) not in self._parts:
            self._parts[index, start, end] = _Part(index, self.texts[index], start, end)
        return self._parts[index, start, end]

    def seen(self, index: int, start: int, end: int) -> dict[str, Any]:
        text = self.texts[index]
        return {"source": self.id, **text.position(index, start, end), "text": text.shown(start, end)}


# --------------------------------------------------------------------------- findings


def _finding(
    code: str, path: str, place: tuple[int, int, str] | None = None, seen: dict[str, Any] | None = None
) -> dict[str, Any]:
    start, end, text = (None, None, None) if place is None else place
    known = FINDINGS[code]
    return {
        "code": code,
        "level": known["level"],
        "rule": known["rule"],
        "next_step": known["next_step"],
        "place": {"path": path, "start": start, "end": end, "text": text},
        "seen": seen,
    }


def _with_unneeded(findings: list[dict[str, Any]], rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The findings about a text, where a result that it lacks is only unclear if none of its numbers needs one.

    ``rows`` say where each of its numbers was found.
    """
    if any(row["found"] not in ("evidence", "calculation", ROUNDED) for row in rows):
        return findings
    return [
        _finding("calculation_not_needed", finding["place"]["path"])
        if finding["code"] == "calculation_unused"
        else finding
        for finding in findings
    ]


def _rank(level: str) -> int:
    return LEVELS.index(level) if level in LEVELS else -1


def _outcome(findings: Iterable[dict[str, Any]]) -> str:
    """The highest level among some findings, or ``no_findings``."""
    return max((finding["level"] for finding in findings), key=_rank, default="no_findings")


# --------------------------------------------------------------------------- quotes


def _is_word_character(character: str) -> bool:
    """Whether a character is a part of a word, in a script that has blanks between words. An accent is one, too."""
    letter = character.isalnum() or unicodedata.category(character)[0] == "M"
    return letter and _SPACELESS.match(character) is None


def _joined(left: str, right: str) -> bool:
    """Whether two neighbouring characters belong to one word."""
    if not left or not right:
        return False
    return unicodedata.category(right)[0] == "M" or (_is_word_character(left) and _is_word_character(right))


def _splits(text: str, place: int) -> str | None:
    """What a cut between two characters goes through: ``number`` for 12|4, 12.|4 or 12|.4, ``word``, or nothing."""
    left, right = text[max(0, place - 1) : place], text[place : place + 1]
    if (left.isdecimal() and right.isdecimal()) or _DECIMAL.fullmatch(text, max(0, place - 2), place + 1):
        return "number"
    if left and _DECIMAL.fullmatch(text, place - 1, place + 2):
        return "number"
    if not _joined(left, right):
        return None
    return "number" if left.isnumeric() and right.isnumeric() else "word"


def _is_inside_a_word(text: str, place: int) -> bool:
    """Whether a hyphen at a place joins what stands beside it to one word, as in "non-smokers", "COVID-19" and "m−2".

    Between two digits it is the dash of a range.
    """
    if not 0 < place < len(text) - 1 or text[place] not in _INSIDE_WORDS:
        return False
    left, sign, right = text[place - 1 : place + 2]
    if not (_is_word_character(left) and _is_word_character(right)):
        return False
    if sign == "−":
        return right.isdecimal() and not left.isdecimal()
    return sign == _SOFT_HYPHEN or not (left.isdecimal() and right.isdecimal())


def _is_unit(passage: str) -> bool:
    """Whether a passage ends with a unit or a single letter, of which there are powers."""
    return _UNIT_AT_END.search(passage[-16:]) is not None


def _is_year(text: str, end: int) -> bool:
    """Whether a year with its full stop, or a comma, ends at a place."""
    return _YEAR_AT_END.search(text, max(0, end - 11), end) is not None


def _is_note(raw: str, start: int, end: int) -> bool:
    """Whether digits beside a word or a number are the number of a note, as the text as written shows."""
    raised, before = raw[start] in _RAISED_DIGITS, raw[max(0, start - 1) : start]
    if _joined(before, raw[end : end + 1]):  # "5-HT²A"
        return False
    if before.isdecimal():
        return _BASE_AT_END.search(raw, max(0, start - 2), start) is None
    if _POINT_OF_NUMBER.match(raw, max(0, start - 2), start):
        return raised or (_is_year(raw, start) and not _are_decimals(raw, start, end))
    if before and _is_word_character(before):
        unit = _UNIT_AT_END.search(raw, max(0, start - 16), start)
        return unit is None or (len(unit[0]) > 1 and raw[start] not in "²³⁴234") or _may_be_power(raw, start)  # "12 miles⁵"
    if raised:
        # Behind "‘the crisis of 1848’¹²" it is no decimal, "48’12".
        behind = raw[end : end + 1] or " "
        closed = before in ("'", "’", "‘") and behind not in _HYPHENS and not _is_word_character(behind)
        return closed or (before not in ("⁻", "⁺") and _NOTE_IN_FRONT.match(raw, end) is not None)
    return raw[end : end + 1].isupper() and _LINE_START.search(raw, max(0, start - 9), start) is not None


def _may_be_power(raw: str, start: int) -> bool:
    """Whether a digit at a place can be a power as well as the number of a note, as in "12 miles²"."""
    unit = _UNIT_AT_END.search(raw, max(0, start - 16), start) if raw[start] in "²³⁴234" else None
    return unit is not None and unit[0].casefold() in _MOSTLY_WITHOUT_POWER


def _are_decimals(raw: str, start: int, end: int) -> bool:
    """Whether digits behind what looks like a year make an amount of it: "1850.5 MW", not "since 2019.13 However"."""
    behind = _BEHIND_NOTE.match(raw, end)
    if behind is None or not (behind["letter"] or "A").isupper():
        return True
    # A line with nothing else is the cell of a table. The year is four digits and its full stop.
    return _LINE_START.search(raw, max(0, start - 14), start - 5) is not None and _LINE_END.match(raw, end) is not None


def _cut(text: str, start: int, end: int) -> str | None:
    """What a passage of a text cuts at one of its ends: ``number``, ``word`` or nothing.

    The number of a note is cut off like any other digits here. ``_Text.beside`` tells which digits are one.
    """
    wounds = {_splits(text, start), _splits(text, end)}
    last = text[end - 1]
    # A hyphen may stand beside the passage, or be its first or last character.
    hyphens = {start - 1, end} | ({start, end - 1} if end - start > 1 else set())
    if any(_is_inside_a_word(text, place) for place in hyphens):
        wounds.add("word")
    if start and text[start].isdecimal() and _LEADING_POINT.match(text, start - 1):
        wounds.add("number")
    number = _NUMBER_AT_START.match(text, start, end) is not None
    if start and (number or _AMOUNT.match(text, start, end)):
        front = _CURRENCY_BEFORE if number else _LETTERS_OF_CURRENCY
        before = front.search(text, max(0, start - 4), start) if number or text[start] == "$" else None
        sign = (start if before is None else before.start()) - 1
        if sign >= 0 and _SIGN.match(text, sign):  # "-|3", "-|$3", "-$|3" or "-US|$3"
            wounds.add("number")
    if number and _BEHIND_FACTOR.match(text, start):
        wounds.add("number")
    if (power := _POWER_OF_TEN.match(text, start, end)) is not None:
        # With a blank only, "in 2019 10-12 people" would be a product as well.
        if _BEHIND_DOT.match(text, start) or (power["raised"] and _BEHIND_BLANK.match(text, start)):
            wounds.add("number")
    if last.isdecimal() and _BELONGS_TO_NUMBER.match(text, end):
        wounds.add("number")
    if last in ")]" and _SECOND_FACTOR.match(text, end):  # "(1.2 ± 0.3)" of "(1.2 ± 0.3) × 10⁶"
        wounds.add("number")
    if any(place > 1 and _PART_BEHIND.match(text, place - 2) for place in (start, end)):
        wounds.add("number")
    power_behind = _CARET.match(text, end) is not None and _is_unit(text[start:end])
    if last.isalpha() and (power_behind or _BELONGS_TO_WORD.match(text, end)):
        wounds.add("word")
    return "number" if "number" in wounds else "word" if "word" in wounds else None


def _seen_beside(beside: str, passage: str, start: int) -> str:
    """A form with signs, of which a passage at a place has none for the notes that it holds itself."""
    end = start + len(passage)
    if not any(sign in beside[start:end] for sign in _NOTES):
        return beside
    inside = [own if sign in _NOTES else sign for sign, own in zip(beside[start:end], passage, strict=True)]
    return "".join([beside[:start], *inside, beside[end:]])


def _cut_beside(beside: str, passage: str, start: int) -> str | None:
    """``_cut`` for a place of a passage in a form with signs, which cut nothing, but no part of a note is whole."""
    end = start + len(passage)
    if any(_IN_A_NOTE.match(beside, place) for place in (start, end)):
        return "number"
    return _cut(_seen_beside(beside, passage, start), start, end)


def _may_cut_number(text: str, start: int, end: int) -> bool:
    """Whether what stands beside a passage may belong to a number at one of its ends, as in 1 200, 2.4 m or 5–10 %."""
    if _PERHAPS_DECIMALS.match(text, end):  # "since 2019|.13 However" and "since 2019.|13 However"
        return True
    if any(sign in text[end - 1 : end + 1] + text[start] for sign in _RANGES):
        return True
    if _BEHIND_RANGE.search(text, max(0, start - 2 * _LONGEST_LINE_BREAK), start):
        return True
    before = _THREE_DIGITS.match(text, start) and _PLAIN_GROUP_BEFORE.search(text, max(0, start - 5), start)
    before = before or (text[start].isdecimal() and _MIDDLE_DOT_BEFORE.search(text, max(0, start - 2), start))
    after = _MAY_BELONG_TO_NUMBER.match(text, end) if text[end - 1].isdecimal() else None
    if after and after.group()[-1].isdecimal():  # digits, which make a group of thousands only after three or fewer
        after = _PLAIN_GROUP_AFTER.search(text, max(start, end - 20), end)
    # Where a passage takes in the dash of a range, that looks like a sign: "-10 mg" of "5 mg-10 mg".
    before = before or _is_second_of_range(text, start)
    if not before and text[start] in _DASH_SIGNS:
        before = _goes_on_as_range(text, start - text[max(0, start - 1) : start].isspace())
    after = after or _goes_on_as_range(text, end)
    if not after and text[end - 1] in _DASH_SIGNS:
        after = _is_second_of_range(text, end + text[end : end + 1].isspace())
    return bool(before or after)


def _is_second_of_range(text: str, start: int) -> bool:
    """Whether the second number or day of a range starts at a place."""
    low = max(0, start - _LONGEST_AMOUNT)
    if (second := _AMOUNT_AT_START.match(text, start)) is not None:
        first = _FIRST_OF_RANGE.search(text, low, start)
        return first is not None and _is_range(first, first, second)
    return _DAY_AT_START.match(text, start) is not None and _FIRST_DAY.search(text, low, start) is not None


def _goes_on_as_range(text: str, end: int) -> bool:
    """Whether the first number or day of a range ends at a place."""
    low = max(0, end - _LONGEST_AMOUNT)
    if (second := _SECOND_OF_RANGE.match(text, end)) is not None:
        first = _AMOUNT_AT_END.search(text, low, end)
        return first is not None and _is_range(first, second, second)
    return _SECOND_DAY.match(text, end) is not None and _DAY_AT_END.search(text, low, end) is not None


def _is_range(first: re.Match[str], between: re.Match[str], second: re.Match[str]) -> bool:
    """Whether two numbers with what stands between them are a range, and no change to a value."""
    one, other = (match["unit"].strip().strip(".") for match in (first, second))
    if between["and"] and not first["between"]:
        return False
    if first["nth"] and not second["nth"]:  # "vom 5. bis 10. Mai"
        return False
    if (between["to"] or "").strip().casefold() == "a" and _YEAR.fullmatch(first["number"] + first["unit"]):
        if _YEAR.fullmatch(second["number"]) is None:
            return False  # "In 2005 a 42 percent cut was made", but "de 2005 a 2010"
    if not one:
        return True
    known = one.casefold() in _WITHOUT_A_KIND
    if between["apart"] and not (known or "/" in one or _kind_of_unit(one)):
        return False  # "We asked 12 patients – 5 patients refused."
    return _are_alike(one, other) or (known and not (between["to"] or between["and"]))


def _is_dash_of_range(found: re.Match[str]) -> bool:
    """Whether a dash that ``_DASH_OF_RANGE`` finds joins no word and is no sign."""
    text = found.string
    if found["day"] is not None:
        return _DAY_AT_END.search(text, max(0, found.start() - 24), found.end("day")) is not None
    if found["nth"] and not found["other_nth"]:
        return False
    one, other = ((found[name] or "").strip(".") for name in ("unit", "other"))
    if one and _kind_of_unit(one) is None and _NUMBER_OF_NAME.search(text, max(0, found.start() - 16), found.start() + 1):
        return False
    return not one or _are_alike(one, other)


def _are_alike(one: str, other: str) -> bool:
    """Whether two units can stand in one range: "5 mg-10 mg", "1 pill-2 pills", "28 Dec.–5 Jan.", "9am-5pm", "90 min–2 h"."""
    others = (other,) if "/" in one else (other, other.partition("/")[0])  # "5 kph-10 km/h", "5 mg-10 mg/kg"
    one_kind = _kind_of_unit(one)
    if one_kind is not None and one_kind in map(_kind_of_unit, others):
        return True
    one = one.casefold()
    return any(
        one == other or (len(one) > 2 and other.startswith(one) and other[len(one) :] in _PLURALS)
        for other in map(str.casefold, others)
    )


@lru_cache(maxsize=1024)
def _kind_of_unit(written: str) -> str | None:
    """What a unit measures, or what else a word behind a number says about it. A normalized form has "gb" for "GB"."""
    plain = written.casefold()
    for kind, names in _KINDS_OF_UNITS.items():
        if plain in names:
            return kind
    if _MONEY_WORD.fullmatch(plain) is not None:
        return "money"
    if (measure := _core_numbers._MEASURE.fullmatch(written)) is not None:
        return _core_numbers._unit_of(measure[1])[0]
    return _core_numbers._KINDS_BY_SIGN.get(plain) if written == plain else None


def _hides_power(raw: str, form: str, end: int) -> bool:
    """Whether a passage of a normalized form ends in a number that may have a power: "10-3" was "10⁻³" perhaps."""
    number = form[end - 1].isdecimal() and _FLAT_POWER.match(form, end) is not None
    return number and _RAISED_POWER.search(raw) is not None


def _parts_a_product(form: str, start: int, end: int, powers: tuple[int, ...]) -> bool:
    """Whether a passage holds only one side of "1.2 × 10⁶", which is "1.2 × 106" in a normalized form.

    ``powers`` are the places of raised digits there.
    """
    behind = _FLAT_SECOND_FACTOR.match(form, end) if form[end - 1].isdecimal() or form[end - 1] in ")]" else None
    front = _FLAT_POWER_OF_TEN.match(form, start)
    if not (_BEHIND_DOT.match(form, start) or _BEHIND_BLANK.match(form, start)):
        front = None
    places = [found.end() - 1 for found in (behind, front) if found]
    return any(powers[at : at + 1] == (place,) for place in places for at in [bisect_left(powers, place)])


@dataclass(frozen=True, slots=True)
class _Hit:
    """A quote that stands whole in some texts: the form it matches in, and the number, form and places of each.

    The second form is the one that shows what stands beside the places, which may have signs (``_Text.beside``).
    ``others`` are the numbers of the texts behind the first one, and of those that hold it in a later form only.
    """

    step: int
    needle: str
    places: list[tuple[int, str, str, list[int]]]
    others: list[int]


@dataclass(frozen=True, slots=True)
class _Broken:
    """The first place where a quote is only a part of a longer word or number, and the text it is in."""

    text: _Text
    step: int
    needle: str
    form: str
    start: int
    wound: str


def _retypes(powers: tuple[int, ...], own: tuple[int, ...], start: int, length: int) -> bool:
    """Whether a place and the quote differ in which digits beside a digit are raised or lowered: 10⁶ is not 106.

    ``powers`` are the places of the text that have one, ``own`` those of the quote.
    """
    first = bisect_left(powers, start)
    last = bisect_left(powers, start + length, first)
    return last - first != len(own) or any(powers[first + index] - start != place for index, place in enumerate(own))


def _occurrences(
    text: str,
    needle: str,
    start: int,
    end: int,
    powers: tuple[int, ...],
    own: tuple[int, ...],
    beside: str | None = None,
) -> tuple[list[int], tuple[int, str] | None]:
    """The first two whole places of a passage, and its first cut place with what it cuts.

    What a place cuts shows in the form (``_cut``), or in ``beside``, the same form with signs for notes and dashes.
    Whether the quote retypes a power there, or parts a number from its power of ten, shows only in text and quote as
    written, which ``powers`` and ``own`` carry over.
    """
    whole: list[int] = []
    broken: tuple[int, str] | None = None
    looked, at = 0, text.find(needle, start, end)
    while at >= 0 and len(whole) < 2:
        looked += 1
        if _retypes(powers, own, at, len(needle)) or (powers and _parts_a_product(text, at, at + len(needle), powers)):
            wound = "number"
        else:
            wound = _cut(text, at, at + len(needle)) if beside is None else _cut_beside(beside, needle, at)
        if wound is None:
            whole.append(at)
        elif broken is None:
            broken = at, wound
        # Whole places are counted as quote_match counts them, without overlap.
        rest = at + (len(needle) if wound is None else 1)
        if looked < _FEW_PLACES:
            at = text.find(needle, rest, end)
        else:
            seen = text if beside is None else beside
            pattern = _whole_place(needle, seen.isascii(), beside is not None)
            match = pattern.search(seen, rest, end)
            while match is not None and not text.startswith(needle, match.start()):  # a sign stands for any digit
                match = pattern.search(seen, match.start() + 1, end)
            at = -1 if match is None else match.start()
    return whole, broken


def _may_say_more(text: str, needle: str, at: int, end: int) -> bool:
    """Whether a form with signs can show whole places of a passage, whose first place without them is a cut one.

    It can if something at an end of that place or near it may be a note or a dash, or if there are other places.
    """
    stop = at + len(needle)
    near = _MAY_BE_APART.search(text, max(0, at - 6), at + 1) or _MAY_BE_APART.search(text, stop - 1, stop + 2)
    return near is not None or text.find(needle, at + 1, end) >= 0


@lru_cache(maxsize=64)
def _whole_place(needle: str, plain: bool, signs: bool = False) -> re.Pattern[str]:
    """A pattern for the places where ``_cut``, or ``_cut_beside`` in a form with ``signs``, finds a passage whole.

    It starts with the passage itself, which a long text is searched for in one go; what must not stand in front of it is
    asked for afterwards, by looking back over its whole length. ``plain`` says that the text has only ASCII characters
    and so no combining marks.
    """
    pieces, back = [re.escape(character) for character in needle], rf"[\s\S]{{{len(needle)}}}"
    word, letter = r"[^\W_]", r"[^\W\d_]"
    quick, slow = [], []  # what is told at a glance is asked for first
    if needle[-1].isdecimal():
        quick.append(rf"(?![{_POINTS}]?\d|[{_PERCENT}‰]|{_SECOND_FACTOR.pattern})")
        slow.append(f"(?!{_BELONGS_TO_NUMBER.pattern})")
    elif needle[-1] in ")]":
        slow.append(f"(?!{_SECOND_FACTOR.pattern})")
    elif needle[-1] in _POINTS + _LARGE_SIGNS and needle[-2:-1].isdecimal():
        quick.append(r"(?!\d)")
    if not plain:
        # A class is quick below U+10000. Above, its ranges are tried one by one, so it is asked for only there.
        low, high = _ranges_of_marks()
        mark = f"(?:[{low}]|(?=[\U00010000-\U0010ffff])[{high}])"
        word, letter = (rf"(?:[^\W{digit}_{SPACELESS}]|(?![{SPACELESS}]){mark})" for digit in ("", r"\d"))
        quick.append(f"(?!{mark})")
    if signs:
        for place, character in enumerate(needle):
            if character.isspace() or _MAY_BE_APART.match(character):  # a sign may take its place, or was one's
                pieces[place] = r"[\s\S]" if character == _JOINT else f"[{pieces[place]}{_APART}{_SOFT_HYPHEN}]"
        quick += [f"(?!{_IN_A_NOTE.pattern})", rf"(?<![{_NOTES}]{{2}}[\s\S]{{{len(needle) - 1}}})"]
    if _is_word_character(needle[-1]):
        quick.append(f"(?!{word})")
    if unicodedata.category(needle[0])[0] == "M":
        quick.append(rf"(?<![\s\S]{back})")
    elif _is_word_character(needle[0]):
        quick.append(rf"(?<!{word}{back})")
    # A hyphen inside a word (``_is_inside_a_word``) stands beside the passage or is its first or last character.
    opens, closes = (len(needle) > 1 and character in _INSIDE_WORDS for character in (needle[0], needle[-1]))
    first, last = needle[int(opens)], needle[-1 - closes]
    if _is_word_character(first):
        left = rf"(?:{letter}[{_INSIDE_WORDS}]|\d{_SOFT_HYPHEN})" if first.isdecimal() else f"{word}[{_HYPHENS}]"
        quick.append(rf"(?<!{left}[\s\S]{{{len(needle) - opens}}})")
    if _is_word_character(last):
        right = rf"[{_HYPHENS}]{letter}|{_SOFT_HYPHEN}\d" if last.isdecimal() else rf"[{_HYPHENS}]{word}|−\d"
        quick.append(f"(?!{right})")
        if closes:  # asked for in front of the hyphen
            pieces.insert(-1, quick.pop())
    if needle in tuple(_POINTS + _LARGE_SIGNS):
        quick.append(rf"(?!(?<=\d{pieces[0]})\d)")
    elif needle[0] in _POINTS and needle[1].isdecimal():
        quick.append(rf"(?<!\d{back})")
    if needle[0].isdecimal():
        quick += [rf"(?<!\d[{_POINTS}{_LARGE_SIGNS}]{back})", rf"(?<!{_LEADING_POINT.pattern}{back})"]
    if needle[-1].isalpha():
        slow.append(f"(?!{_BELONGS_TO_WORD.pattern}{f'|{_CARET.pattern}' if _is_unit(needle) else ''})")
    if (number := _NUMBER_AT_START.match(needle)) or _AMOUNT.match(needle):
        currencies = _CURRENCIES_IN_FRONT if number else _LETTERS_IN_FRONT if needle[0] == "$" else ()
        quick.append(rf"(?<!{_SIGN.pattern}{back})")
        slow += [rf"(?<!{_SIGN.pattern}{currency}{back})" for currency in currencies]
    in_front = list(_BEFORE_FACTOR) if number else []
    if (power := _POWER_OF_TEN.match(needle)) is not None:
        in_front += [*_BEFORE_POWER_OF_TEN, *([r"\d\s"] if power["raised"] else ())]
    quick += [f"(?<!{sign}{back})" for sign in in_front]
    return re.compile("".join([*pieces, *quick, *slow]))


@lru_cache(maxsize=1)
def _ranges_of_marks() -> tuple[str, str]:
    """All combining marks, below U+10000 and above, each as the inside of a character class."""
    found = []
    for looked_at in (range(0x300, 0x10000), (*range(0x10000, 0x20000), *range(0xE0100, 0xE01F0))):
        places = dict.fromkeys(place for place in looked_at if unicodedata.category(chr(place))[0] == "M")
        starts = [place for place in places if place - 1 not in places]
        ends = [place for place in places if place + 1 not in places]
        found.append("".join(f"{chr(start)}-{chr(end)}" for start, end in zip(starts, ends, strict=True)))
    return found[0], found[1]


def _marks() -> str:
    """All combining marks, as the inside of a character class."""
    return "".join(_ranges_of_marks())


def _look_up(
    source: _Source, quote: str, part: _Part | None = None, *, in_all_texts: bool = False
) -> tuple[_Hit | None, _Broken | None]:
    """Look for a quote as ``quote_match`` does, form by form, but only where it stands whole.

    ``part`` limits the search to a part of one text; what stands beside the part still shows what a quote cuts. With
    ``in_all_texts`` the texts that lack the quote in the form in which it is found are searched in the later ones, too.
    """
    broken: _Broken | None = None
    steps = _by_form(source, quote, part)
    for step, needle, places, cut in steps:
        broken = broken or cut
        if places:
            others = [index for index, *_ in places[1:]]
            if in_all_texts and len(places) < len(source.texts):
                others += [index for _, _, more, _ in steps for index, *_ in more]
            return _Hit(step, needle, places, sorted(others)), broken
    return None, broken


def _by_form(
    source: _Source, quote: str, part: _Part | None
) -> Iterator[tuple[int, str, list[tuple[int, str, str, list[int]]], _Broken | None]]:
    """For each form: its number, the quote in it, the texts with whole places (``_Hit``), and the first cut place.

    A text that has a whole place in one form is not searched in the later ones. The number of a note and a dash seem to
    belong to what they stand beside. Where they may be what cuts a quote, the same form of the text is gone through once
    more with signs for them.
    """
    given = _Text(quote)
    needles = [given.form(step) for step in range(3)]
    found: set[int] = set()
    for step, needle in enumerate(needles):
        if not needle:
            continue
        places = []
        broken: _Broken | None = None
        for index, text in enumerate(source.texts):
            if index in found or (part is not None and index != part.index):
                continue
            form, start, end = (text.form(step), 0, len(text.form(step))) if part is None else part.region(step)
            if part is None and step and needle == needles[step - 1] and form == text.form(step - 1):
                continue  # the text and the quote are the same as in the step before
            where = text if part is None else part
            powers = where.powers(step), given.powers(step)
            whole, cut = _occurrences(form, needle, start, end, *powers)
            seen = form
            if cut is not None and len(whole) < 2 and _may_say_more(form, needle, cut[0], end):
                beside = where.beside(step)
                more = [] if beside is None else _occurrences(form, needle, start, end, *powers, beside)[0]
                if len(more) > len(whole):
                    seen, whole = beside, more
            shown = form if step else text.raw
            if not step and (text.given is not text.raw or given.given is not given.raw):
                # As written means that the line ends are the same, too.
                whole = [at for at in whole if text.shown(at, at + len(needle)) == quote]
                cut = cut if cut is not None and text.shown(cut[0], cut[0] + len(needle)) == quote else None
            if whole:
                found.add(index)
                places.append((index, shown, seen, whole))
            if cut is not None and broken is None:
                broken = _Broken(text, step, needle, shown, *cut)
        yield step, needle, places, broken


def _around(text: str, start: int, end: int) -> tuple[int, int]:
    """Where the sentence, or the sentences, that a passage is in start and end."""
    reach = max(0, start - _SENTENCE_REACH), min(len(text), end + _SENTENCE_REACH)
    touched = [span for span in sentences(text, *reach) if span[0] < end and span[1] > start]
    return (min(touched[0][0], start), max(touched[-1][1], end)) if touched else (start, end)


def _is_short(quote: str, sentence: str, text: _Text) -> bool:
    """Whether a quote is too short to prove anything and is no whole sentence or line either."""
    packed = len(_SPACELESS.findall(quote))
    if len(_SPACELESS.sub(" ", quote).split()) + packed // 2 >= 3 and len(quote) + packed >= 12:
        return False
    bare = _core_quotes.normalize_quote_text(quote).strip(" .!?")
    return _core_quotes.normalize_quote_text(sentence).strip(" .!?") != bare and not text.has_line(bare)


def _follows_negation(sentence_before: str) -> bool:
    clause = _CLAUSE_END.split(_IN_BRACKETS.sub(" ", sentence_before))[-1]
    return any(len(clause[match.end() :].split()) <= 8 for match in _NEGATION.finditer(clause))


def _stops_before_negation(sentence_behind: str) -> bool:
    """Whether one of the first words behind a quote may reverse it: "the drug works" | "was not shown"."""
    if _JAPANESE_DENIAL.match(sentence_behind) or _NO_BEHIND.match(sentence_behind):
        return True
    clause = re.split(r"[(（]", _CLAUSE_END.split(sentence_behind)[0])[0]
    found = _NEGATION_BEHIND.search(clause)
    if found is None or _NEXT_STATEMENT.match(clause):
        return False
    # Behind a comma, too, the denial of a verb mostly is another one's: "Der Eintritt ist frei, eine Anmeldung ist nicht nötig".
    front = clause[: found.start()]
    return len(front.split()) <= (6 if found["far"] is not None and "," not in front else 3)


class _Evidence:
    """The check of one quote: its part of the result, its findings, and whether it stands whole in its source."""

    def __init__(self, given: dict[str, Any], path: str, sources: dict[str, _Source]) -> None:
        self.given, self.path, self.stands = given, path, False
        self.may_stand = False  # it is not in the given part of a source that is incomplete
        self.findings: list[dict[str, Any]] = []
        self.quote = _core_numbers._with_line_feeds(given["quote"])[0]
        self._text: _Text | None = None  # the one that the quote stands in
        self._at: tuple[_Source, int, int] | None = None  # where it stands there as written, or stands first
        self._same_words: _SameWords | None = None
        self.result: dict[str, Any] = {
            "source": given["source"],
            "quote_sha256": _core_requests.text_sha256(given["quote"]),
            "match": None,
            "position": None,
            "sentence": None,
            "also_in_texts": [],
            "comparisons": [],
        }
        source = sources.get(given["source"])
        if source is None:
            self._note("source_unknown", "source")
        blank = not _core_quotes.normalize_quote_text(self.quote)
        if blank:
            self._note("quote_blank", "quote")
        elif source is not None:
            self._check(source)
        for index, other in enumerate(given["absent_from"]):
            self._compare(sources.get(other), f"absent_from/{index}", other, blank)

    @cached_property
    def numbers(self) -> NumberIndex:
        return NumberIndex(self.quote)

    @property
    def place(self) -> tuple[str, str, tuple[int, int] | None]:
        """The source, the quote and, if it stands there as written, where."""
        return self.given["source"], self.quote, None if self._at is None else self._at[1:]

    def seen(self, start: int, end: int) -> dict[str, Any] | None:
        """The place in the source of a part of the quote, if the quote stands there as written."""
        return None if self._at is None else self._at[0].seen(self._at[1], self._at[2] + start, self._at[2] + end)

    def meant(self, given: Number) -> Number | None:
        """The number of the quote that a number of a calculation stands for."""
        return self.numbers.meant(given)

    def has_alone(self, number: Number) -> bool:
        """Whether a number stands in the quote without a word behind it that says what it counts."""
        return self.numbers._has_alone(number)

    @cached_property
    def scales(self) -> frozenset[int]:
        """The scales that the quote names for numbers without one, as in "Revenue ($m)"."""
        return _core_numbers._scales_named(self.quote)

    @property
    def decimal_sign(self) -> str | None:
        """The decimal sign that the quote shows or, if it shows none, its text."""
        return self.numbers.decimal_sign or (None if self._text is None else self._text.numbers.decimal_sign)

    def _note(self, code: str, field: str, seen: dict[str, Any] | None = None) -> None:
        self.findings.append(_finding(code, f"{self.path}/{field}", seen=seen))

    def _check(self, source: _Source) -> None:
        location = self.given["location"]
        part = None if location is None else source.selected(location)
        misplaced = location is not None and part is None
        if misplaced:
            unseen = not source.complete and "hint" in location and source.lacks(location["hint"])
            self._note("location_not_in_given_part" if unseen else "location_not_found", "location")
        hit, broken = _look_up(source, self.given["quote"], part, in_all_texts=part is None)
        if part is not None and hit is None and broken is None and _look_up(source, self.given["quote"])[0] is not None:
            self._note("quote_not_at_location", "location")
            return
        self.may_stand = hit is None and not source.complete
        if hit is not None:
            self.stands = True
            self._describe(source, hit, misplaced)
        elif not misplaced:
            self._missing(source, broken)

    def _describe(self, source: _Source, hit: _Hit, misplaced: bool) -> None:
        index, form, beside, places = hit.places[0]
        text = self._text = source.texts[index]
        start, end = places[0], places[0] + len(hit.needle)
        first, last = _around(form, start, end)
        if hit.step == 0:
            self._at = source, index, start
        self.result["match"] = _core_quotes._MATCH_TYPES[hit.step]
        self.result["also_in_texts"] = hit.others
        once = len(places) == 1
        if once:
            self.result["sentence"] = form[first:last] if hit.step else text.shown(first, last)
            if hit.step == 0:
                self.result["position"] = text.position(index, start, end)
        elif not misplaced:
            self._note("quote_ambiguous", "quote")
        if _is_short(self.quote, form[first:last], text):
            self._note("quote_short", "quote")
        seen = _seen_beside(beside, hit.needle, start)
        if _may_cut_number(seen, start, end) or (hit.step and _hides_power(text.raw, form, end)):
            self._note("quote_may_cut_number", "quote")
        if once and _follows_negation(form[first:start]):
            self._note("quote_follows_negation", "quote")
        if once and _stops_before_negation(form[end:last]):
            self._note("quote_stops_before_negation", "quote")

    def _missing(self, source: _Source, broken: _Broken | None) -> None:
        if broken is not None:
            first, last = _around(broken.form, broken.start, broken.start + len(broken.needle))
            self.result["match"] = _core_quotes._MATCH_TYPES[broken.step]
            self.result["sentence"] = broken.form[first:last] if broken.step else broken.text.shown(first, last)
        if not source.complete:
            self._note("quote_not_in_given_part", "quote")
        elif broken is None:
            self._note("quote_not_found", "quote")
        else:
            self._note(f"quote_cuts_{broken.wound}", "quote")

    def _compare(self, other: _Source | None, field: str, name: str, blank: bool) -> None:
        """Whether a source said to lack the quote lacks it."""
        row: dict[str, Any] = {"source": name, "status": "not_checked", "position": None}
        self.result["comparisons"].append(row)
        if other is None:
            self._note("source_unknown", field)
            return
        if blank:
            return
        hit, _ = _look_up(other, self.given["quote"])
        if hit is not None:
            index, _, _, places = hit.places[0]
            row["status"] = "present"
            if hit.step == 0:
                row["position"] = other.texts[index].position(index, places[0], places[0] + len(hit.needle))
            self._note("comparison_text_present", field)
            return
        if self._same_words is None:
            self._same_words = _SameWords(self.quote)
        found: dict[str | None, dict[str, Any] | None] = {}
        for index, text in enumerate(other.texts):
            kind, span = self._same_words.look(text)
            found.setdefault(kind, span and other.seen(index, *span))
        if "notation" in found:
            row["status"] = "unclear"
            self._note("comparison_unclear", field, found["notation"])
        elif not other.complete:
            row["status"] = "unknown"
            self._note("comparison_unknown", field)
        else:
            row["status"] = "absent"
            if "numbers" in found:
                self._note("comparison_numbers_only", field, found["numbers"])


class _BetweenNumbers:
    """A text as its numbers and the words between them, to find the words of a quote with any numbers.

    Each different piece of words has a character of its own, so the places of a quote are found as a string in a
    string. The same is done for the numbers and for their digits.
    """

    def __init__(self, text: str) -> None:
        self._text = text
        parts = _DIGITS.split(text)
        words, numbers = parts[::2], parts[1::2]
        folded = {piece: _fold(piece) for piece in dict.fromkeys(words)}
        # Beside the ends of the text stands nothing that a word could go on with.
        folded_words = [folded[piece] for piece in words]
        folded_words[0], folded_words[-1] = f" {folded_words[0]}", f"{folded_words[-1]} "
        self._words, self._pieces = _as_characters(folded_words)
        self._numbers, self._different = _as_characters(numbers)
        digits = [digits_of(number) for number in self._different]
        self._digits, self._runs = _as_characters([digits[ord(number)] for number in self._numbers])
        self._last: tuple[tuple[str, ...], list[int]] | None = None

    def places(self, words: tuple[str, ...]) -> list[int]:
        """The numbers at which a quote with these words between its numbers starts."""
        if self._last is None or self._last[0] != words:
            self._last = words, self._places(words)
        return self._last[1]

    def _places(self, words: tuple[str, ...]) -> list[int]:
        codes = {piece: chr(code) for code, piece in enumerate(self._pieces)}
        inner = "".join(codes.get(piece, "") for piece in words[1:-1])
        if len(inner) < len(words) - 2:
            return []
        starts = {code for piece, code in codes.items() if _ends_with_words(piece, words[0])}
        ends = {code for piece, code in codes.items() if _starts_with_words(piece, words[-1])}
        found: list[int] = []
        if len(starts) > 1000 and len(ends) > 1000:
            looked_for = [(inner, 0)]
        elif len(starts) <= len(ends):
            looked_for = [(code + inner, 1) for code in starts]
        else:
            looked_for = [(inner + code, 0) for code in ends]
        for wanted, before in looked_for:
            at = self._words.find(wanted, 1 - before)
            while at >= 0:
                first = at + before - 1  # the piece in front of the first number
                last = first + len(words) - 1
                if last < len(self._words) and self._words[first] in starts and self._words[last] in ends:
                    found.append(first)
                at = self._words.find(wanted, at + 1)
        return sorted(found)

    def numbers(self, place: int, count: int) -> str:
        """Some numbers from a place on, as characters."""
        return self._numbers[place : place + count]

    def written(self, numbers: str) -> list[str]:
        return [self._different[ord(number)] for number in numbers]

    def with_digits(self, places: list[int], numbers: tuple[str, ...]) -> list[int]:
        """Those of some places whose numbers have the digits of these."""
        codes = {digits: chr(code) for code, digits in enumerate(self._runs)}
        wanted, count = "".join(codes.get(digits_of(number), "") for number in numbers), len(numbers)
        return [at for at in places if self._digits[at : at + count] == wanted] if len(wanted) == count else []

    def span(self, place: int, words: tuple[str, ...]) -> tuple[int, int]:
        """Where a quote found at a place starts and ends in the text."""
        spans = [match.span() for match in islice(_DIGITS.finditer(self._text), max(0, place - 1), place + len(words))]
        before = spans.pop(0)[1] if place else 0
        start, end = spans[0][0], spans[len(words) - 2][1]
        after = spans[len(words) - 1][0] if len(spans) >= len(words) else len(self._text)
        return (
            start - _length_of(words[0], self._text[max(before, start - 8192) : start], at_end=True),
            end + _length_of(words[-1], self._text[end : min(after, end + 8192)], at_end=False),
        )


def _length_of(words: str, piece: str, *, at_end: bool) -> int:
    """How much of the text at one end of a piece the words of a quote are, or nothing if that is hard to tell."""
    if not words.strip():
        return 0
    loosely = r"\s*+".join(map(re.escape, words.split()))
    if at_end:
        match = re.compile(rf"{loosely}\s*\Z", re.IGNORECASE).search(piece)
    else:
        match = re.compile(rf"\s*{loosely}", re.IGNORECASE).match(piece)
    if match is not None:
        return match.end() - match.start()
    # Normalizing can change the number of characters a little, as for an accent that is one of its own.
    for length in range(max(1, len(words) - 16), min(len(piece), len(words) + 16) + 1):
        if _fold(piece[-length:] if at_end else piece[:length]).strip() == words.strip():
            return length
    return 0


def _as_characters(things: list[str]) -> tuple[str, list[str]]:
    """A string with one character for each thing, and the different things by the number of their character.

    A text within the limit cannot have more different things than there are characters: beyond the first few thousand
    each takes four bytes or more.
    """
    codes: dict[str, str] = {}
    for thing in things:
        if thing not in codes:
            codes[thing] = chr(len(codes))
    return "".join([codes[thing] for thing in things]), list(codes)


def _fold(words: str) -> str:
    """Words between two numbers as the normalized form of a text has them, with a blank for the blanks at their ends."""
    return _core_quotes.normalize_quote_text(f"|{words}|")[1:-1]


def _ends_with_words(piece: str, words: str) -> bool:
    """Whether a piece ends with whole words. A piece that is nothing else has a number in front of it."""
    if not piece.endswith(words):
        return False
    if not words or not _is_word_character(words[0]):
        return True
    return len(piece) > len(words) and not _joined(piece[-len(words) - 1], words[0])


def _starts_with_words(piece: str, words: str) -> bool:
    if not piece.startswith(words):
        return False
    if not words or not _is_word_character(words[-1]):
        return True
    return len(piece) > len(words) and not _joined(words[-1], piece[len(words)])


class _SameWords:
    """The words of a quote with any numbers in the place of its own."""

    def __init__(self, quote: str) -> None:
        pieces = _DIGITS.split(quote)
        words = [_fold(piece) for piece in pieces[::2]]
        words[0], words[-1] = words[0].lstrip(), words[-1].rstrip()
        self._words, self._numbers = tuple(words), tuple(pieces[1::2])
        self._usable = bool(self._numbers) and any(re.search(r"[^\W\d_]", piece) for piece in words)

    def look(self, text: _Text) -> tuple[str | None, tuple[int, int] | None]:
        """What a text has at a place with these words, and the first such place.

        ``notation`` are the same numbers written differently, and ``numbers`` are only others.
        """
        if not self._usable or not all(words.strip() in text.form(1) for words in self._words):
            return None, None
        between, count = text.between_numbers, len(self._numbers)
        places = between.places(self._words)
        looked: set[str] = set()
        left = _MOST_COMPARED_NUMBERS
        for place in between.with_digits(places, self._numbers):
            numbers = between.numbers(place, count)
            if numbers in looked:
                continue
            looked.add(numbers)
            left -= count
            if left < 0:
                return "notation", None  # too many ways to write them to compare all, so nothing is certain
            if all(map(_same_number_otherwise, self._numbers, between.written(numbers), strict=True)):
                return "notation", between.span(place, self._words)
        return ("numbers", between.span(places[0], self._words)) if places else (None, None)


@lru_cache(maxsize=4096)
def _same_number_otherwise(mine: str, other: str) -> bool:
    """Whether two runs of digits can be one number."""
    if mine == other:
        return True
    one, another = _one_number(mine), _one_number(other)
    return one is not None and another is not None and compare_numbers(one, another) in (SAME, UNCLEAR)


# --------------------------------------------------------------------------- calculations


_TOKEN = re.compile(r"\s*(?:([-+*/])|(\()|(\))|([A-Za-z][A-Za-z0-9_]*|\d+(?![A-Za-z_\d])))")
_HUNDRED = re.compile(r"(?<!\w)100(?!\d)")
_THOUSAND = re.compile(r"(?<!\w)1000(?!\d)")
_SCALES = {THOUSANDS, *OPEN_SCALES, *(scale.upper() for scale in OPEN_SCALES)}
_TIMES_A_HUNDRED = re.compile(r"\*[\s(]*100(?!\d)|(?<!\w)100[\s)]*[*/]|/\s*\([^()]*/\s*100\s*\)")
# How the result of a calculation stands for a number of the text, beside ``same`` and ``unclear``: it is of another kind,
# such as percentage points for a percentage, or comes from a number with the other sign. That is a doubt even where the
# evidence has the number of the text.
DOUBTED = "doubted"
# The same doubt for a calculation that gives the number only with the other sign or in the scale of its table, and for one
# whose own result has the other sign, as -25% for "fell by 25%". Beside one that gives the number as it is, the first is
# wrong and the second not used.
_ALMOST, _OPPOSITE = "almost", "opposite"
_BESIDE_A_RIGHT_ONE = {_ALMOST: "calculation_wrong", _OPPOSITE: "calculation_unused"}


def _neutral(expression: str, names: dict[str, str]) -> str | None:
    """The expression with each input's name replaced by its neutral one, or nothing if it is not arithmetic.

    It must be made of names of inputs, whole numbers, ``+ - * /`` and parentheses, in an order that can be one.
    Anything else is not handed to the parser of the language, which has more to say about it than an error. No name
    of an input reaches it either, so that a name such as ``from`` is one like any other.
    """
    expression = " ".join(expression.split())
    parts, copied, at, operand_next = [], 0, 0, True
    while at < len(expression):
        token = _TOKEN.match(expression, at)
        if token is None:
            return None
        sign, opening, closing, operand = token.groups()
        if operand is not None:
            if not operand_next or not (operand.isdecimal() or operand in names):
                return None
            if operand in names:
                parts += [expression[copied : token.start(4)], names[operand]]
                copied = token.end(4)
        if (opening and not operand_next) or (closing and operand_next) or (sign and operand_next and sign != "-"):
            return None
        operand_next = bool(sign or opening)
        at = token.end()
    return None if operand_next else "".join([*parts, expression[copied:]])


def _operations(node: ast.AST, inputs: set[str], count: int = 0) -> int | None:
    """How many operations an expression has, or nothing if one of them is not allowed.

    Allowed are ``+ - * /`` and a minus sign on the inputs, 100 and 1000. The numbers of ``_ONLY_FACTORS`` may only
    multiply and divide, and ``count``, the number of inputs, only divide. Every operation has an input on one side at
    least, and nothing is subtracted from or divided by itself. That keeps out the plain ways to write down any figure,
    not every way.
    """
    if isinstance(node, ast.Name):
        inputs.add(node.id)
        return 0
    if isinstance(node, ast.Constant):
        return 0 if type(node.value) is int and node.value in _FACTORS else None
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        parts = [node.operand]
    elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
        parts = [node.left, node.right]
        if isinstance(node.op, (ast.Sub, ast.Div)) and _shape(node.left) == _shape(node.right):
            return None
    else:
        return None
    used: set[str] = set()
    counts = [0 if _only_factor(node, part, count) else _operations(part, used, count) for part in parts]
    inputs |= used
    return None if None in counts or not used else 1 + sum(count for count in counts if count is not None)


def _only_factor(node: ast.AST, part: ast.AST, count: int) -> bool:
    """Whether one side of an operation is a number that may only multiply or divide the other."""
    if not isinstance(node, ast.BinOp) or not isinstance(part, ast.Constant) or type(part.value) is not int:
        return False
    if isinstance(node.op, ast.Div) and part is node.right:
        return part.value in _ONLY_FACTORS or part.value == count > 1
    return isinstance(node.op, ast.Mult) and part.value in _ONLY_FACTORS


def _shape(node: ast.AST) -> tuple[Any, ...]:
    """An expression without its places in the text, to compare two of them."""
    named = node.id if isinstance(node, ast.Name) else node.value if isinstance(node, ast.Constant) else None
    return type(node), named, *(_shape(child) for child in ast.iter_child_nodes(node))


def _calculation(
    given: dict[str, Any], numbers: list[Number], evidence: dict[int, Any], key: str
) -> tuple[str | None, Number | None, str]:
    """The code for what is wrong with a calculation, or the number of the text that it gives, and how certain that is.

    ``numbers`` are those of the text. ``evidence`` holds for each text that an input may name by ``key`` something that
    tells with ``meant`` which of its numbers is meant, and with ``decimal_sign`` how it writes decimals.
    """
    stated = _one_number(given["result"])
    # In sorted order, so that which fault is reported first does not depend on the order of the object.
    neutral = {name: f"v{index}" for index, name in enumerate(sorted(given["inputs"]))}
    if stated is None or not all(map(_computation_expression.NAME.fullmatch, neutral)):
        return "calculation_not_allowed", None, UNCLEAR
    expression = _neutral(given["expression"], neutral)
    if expression is None:
        return "calculation_not_allowed", None, UNCLEAR
    try:
        tree = _computation_expression.parse(expression)
    except ValueError, RecursionError:
        return "calculation_not_allowed", None, UNCLEAR
    used: set[str] = set()
    operations = _operations(tree.body, used, len(neutral))
    if (
        operations is None
        or operations > LIMITS["operations_per_calculation"]
        or not used
        or used != set(neutral.values())
    ):
        return "calculation_not_allowed", None, UNCLEAR
    inputs: dict[str, tuple[Number, Any]] = {}
    of_percents, open_signs, signs_turned = False, False, False
    for name, plain in neutral.items():
        source = given["inputs"][name]
        number, shown = _one_number(source["number"]), evidence.get(source[key])
        if number is None:
            return "calculation_not_allowed", None, UNCLEAR
        meant = None if shown is None else shown.meant(number)
        if meant is None and shown is not None and (other := shown.meant(turned(number))) is not None:
            meant, signs_turned = turned(other), True  # "a loss of 3" for -3
        if meant is None:
            return "calculation_input_not_found", None, UNCLEAR
        inputs[plain] = meant, shown
        of_percents |= bool({number.kind, meant.kind} & {"percent", "points"})
        open_signs |= number.kind != "number" and meant.kind == "number"  # the evidence does not show the sign
    named = number_meant(stated, numbers)
    result_turned = named is None and (named := number_meant(turned(stated), numbers)) is not None  # "fell by 25%" for -25%
    standing = SAME if named is None else _may_stand_for(stated, named, of_percents, expression)
    standing = DOUBTED if signs_turned or result_turned else standing
    try:
        relation = _gives_with_money(expression, inputs, stated if named is None else named)
        if relation is None and named is not None and _gives_perhaps(expression, inputs, named):
            relation, standing = UNCLEAR, _ALMOST
        if result_turned and relation is not None:
            standing = _ALMOST if _gives_with_money(expression, inputs, stated) is None else _OPPOSITE
        if relation is None and named is not None and compare_numbers(stated, named) != SAME:
            named, relation = None, _gives_with_money(expression, inputs, stated)
    except _computation_expression.ComputationInvalid:  # a division by zero, or a number too large
        return "calculation_not_allowed", None, UNCLEAR
    if relation is None:
        return "calculation_wrong", None, UNCLEAR
    if named is None:
        return "calculation_unused", None, UNCLEAR
    in_doubt = standing == DOUBTED or standing in _BESIDE_A_RIGHT_ONE
    return None, named, standing if in_doubt or relation == SAME and not open_signs else UNCLEAR


def _calculations(
    given: list[dict[str, Any]], numbers: list[Number], evidence: dict[int, Any], key: str
) -> list[tuple[str | None, Number | None, str]]:
    """``_calculation`` for each of several."""
    found = [_calculation(calculation, numbers, evidence, key) for calculation in given]
    certain = [number for _, number, standing in found if number is not None and standing == SAME]
    return [
        (_BESIDE_A_RIGHT_ONE[standing], None, UNCLEAR)
        if standing in _BESIDE_A_RIGHT_ONE and any(compare_numbers(number, other) == SAME for other in certain)
        else (code, number, standing)
        for code, number, standing in found
    ]


def _may_stand_for(stated: Number, named: Number, of_percents: bool, expression: str) -> str:
    """How far a result can stand for a number of the text that has the same digits.

    ``of_percents`` says that some input is a percentage. Without one, a sum or a difference is one of percentages only
    if the evidence leaves the signs out, as tables do. Between two percentages lie percentage points, and "3.4%"
    may be written for them; but "by 3.4%" in the text is mostly wrong then, although what is left of two percentages can
    be one ("the other 10%"). A share is no number of points. Whether a scale fits, the calculation itself shows.
    """
    if named.kind == "number":
        return SAME if stated.kind == "number" else DOUBTED
    if stated.kind == "points" and named.kind == "percent":
        return DOUBTED
    shares = _TIMES_A_HUNDRED.search(expression) is not None
    if not of_percents:
        return SAME if shares else DOUBTED
    if named.kind == "points":
        return DOUBTED if shares else SAME
    return DOUBTED if "-" in expression and _HUNDRED.search(expression) is None else SAME


def _gives(expression: str, inputs: dict[str, tuple[Number, Any]], stated: Number) -> str | None:
    """Whether an expression gives a number, perhaps rounded: ``same``, or ``unclear`` if only by an open reading.

    Digits such as 22.414 are a thousand or a decimal. A text that shows its decimal sign leaves nothing open. A quote
    that shows none is read as the text around it writes, and else with a point; the other reading is tried as well, but
    what fits only by it is not certain. ``inputs`` are numbers, each with what holds it.
    """
    as_written = {
        name: _read(number, held.decimal_sign if number.swapped else None) for name, (number, held) in inputs.items()
    }
    readings = [as_written, *({name: _read(number, sign) for name, (number, _) in inputs.items()} for sign in ".,")]
    found = None
    for place, reading in enumerate(readings):
        if reading in readings[:place]:
            continue
        values = {name: _computation_expression.Value(value) for name, (value, _) in reading.items()}
        try:
            value = _computation_expression.Evaluator(_POLICY).evaluate(expression, values).value
        except _computation_expression.ComputationInvalid:
            if not place:
                raise
            continue
        for sign in ".," if stated.swapped else ".":
            result, places = _read(stated, sign)
            if value == result or rounds_to(value, result, places, whole_zeros=False):
                # The text itself may have a comma as its decimal sign if the evidence has one.
                if not place and (sign == "." or {held.decimal_sign for _, held in inputs.values()} == {","}):
                    return SAME
                found = UNCLEAR
    return found


def _gives_with_letters(expression: str, inputs: dict[str, tuple[Number, Any]], stated: Number) -> str | None:
    """Whether an expression gives a number as all are written and with letters such as B and M read as scales.

    What fits only one way is not certain. $150M and $200M differ by $50 only as they are written, and $1.2B and $300M
    are $1.5B only as scales. As they are written, numbers of two scales give nothing, unless a factor of 1000 turns one
    into the other. The letters m and t can also be units: €30k for 150 m are €0.2k each.
    """
    letters = {number.mark for number in (stated, *(number for number, _ in inputs.values()))} & _SCALES
    if not letters:
        return _gives(expression, inputs, stated)
    scales, sums = letters - {"m", "t"}, not {"*", "/"} & set(expression)
    written = None
    if len(letters if sums else scales) < 2 or _THOUSAND.search(expression) is not None:
        written = _gives(expression, inputs, stated)
    if written is not None and letters in ({"m"}, {"t"}):
        return written
    if any(_gives_by_scale(expression, inputs, stated, read) for read in (letters, scales) if read):
        return written or UNCLEAR
    return written and UNCLEAR


def _is_plain(number: Number) -> bool:
    return not number.mark and with_letter(number) is number


def _gives_with_money(expression: str, inputs: dict[str, tuple[Number, Any]], stated: Number) -> str | None:
    """The same for amounts of money such as $50M, too, whose letters are scales wherever that gives the result.

    What does not fit so may fit as it is written: with a factor of 1000 that turns one scale into another, with the same
    letter in both parts of a ratio, "$150M for 3M people", or with inputs from a table that names the scale elsewhere.
    """
    found = _gives_with_letters(expression, inputs, stated)
    # "It rose by $50" for $150M and $200M leaves the letter out, and only the evidence has it.
    left_out = _is_plain(stated) and any(with_letter(number) is not number for number, _ in inputs.values())
    if found == UNCLEAR or (found is None and (not left_out or _THOUSAND.search(expression) is not None)):
        plain = {name: (with_letter(number), seen) for name, (number, seen) in inputs.items()}
        written = _gives_with_letters(expression, plain, with_letter(stated))
        found = written if found is not None and written is not None else found or (written and UNCLEAR)
    return found


def _gives_perhaps(expression: str, inputs: dict[str, tuple[Number, Any]], named: Number) -> bool:
    """Whether a number of the text may follow from a calculation that gives another one.

    The result may have the other sign: "it fell by 25%" is right for -25%, and "it rose by 25%" is wrong. Or the inputs are
    from a table that counts in thousands or millions: 4.91 and 2.31 are "$7.2 million".
    """
    return any(
        _gives(expression, scaled, by_scale(meant)) is not None
        for meant in (named, turned(named))
        for scaled in _in_thousands_or_more(inputs, meant)
    ) or (_gives_with_money(expression, inputs, turned(named)) is not None)


def _in_thousands_or_more(
    inputs: dict[str, tuple[Number, Any]], named: Number
) -> Iterator[dict[str, tuple[Number, Any]]]:
    """The inputs with each scale that the table they are from may count in, if they can be from one.

    They have no scale themselves, and no word behind them says what they count. A quote that names a scale, as in "Revenue
    ($m)", leaves only that. Without one, full numbers of thousands are not from such a table. A ratio or a percentage has
    no scale, and does not fit then. ``named`` is what they should give, which has to be a number of thousands or more.
    """
    told = frozenset().union(*(held.scales for _, held in inputs.values()))
    in_full = _core_numbers._is_in_full(named, 1 if told else 2) and not _YEAR.fullmatch(named.text)
    if by_scale(named) is named and not named.bare and not in_full:
        return
    for number, held in inputs.values():
        if number.kind != "number" or number.bare or number.mark or not held.has_alone(number):
            return
        if not told and _core_numbers._is_in_full(number, 1):
            return
    for shift in sorted(told) or (3, 6, 9, 12):
        yield {name: (_core_numbers._times(number, shift), held) for name, (number, held) in inputs.items()}


def _gives_by_scale(expression: str, inputs: dict[str, tuple[Number, Any]], stated: Number, letters: set[str]) -> bool:
    """Whether an expression gives a number if some letters are read as scales."""
    scaled = {name: (_scaled(number, letters), held) for name, (number, held) in inputs.items()}
    try:
        return _gives(expression, scaled, _scaled(stated, letters)) is not None
    except _computation_expression.ComputationInvalid:  # too large only with its scales
        return False


def _scaled(number: Number, letters: set[str]) -> Number:
    return by_scale(number) if number.mark in letters else number


def _read(number: Number, sign: str | None) -> tuple[Decimal, int]:
    """The value and the decimals of a number where ``sign`` is the decimal sign, if its own text leaves that open."""
    return number.swapped if sign == "," and number.swapped else (number.value, number.places)


def _one_number(text: str) -> Number | None:
    numbers = read_numbers(text)
    return numbers[0] if len(numbers) == 1 and numbers[0].kind in ("number", "percent", "points") else None


# --------------------------------------------------------------------------- numbers


def _has_years_elsewhere(number: Number, indexes: Iterable[_core_numbers.NumberIndex]) -> bool:
    """Whether a number is a century or decade, and some text has a year that is not in it: one quote says when a church was
    built, and another one when it was restored."""
    return isinstance(number, _core_numbers._NumberOfYears) and any(index._has_years_elsewhere(number) for index in indexes)


# The codes for a number that no rule finds, with a source that is complete and with one that is not.
_MISSING = ("number_not_found", "number_not_in_given_part")


def _kind_of(number: Number) -> str:
    """The kind of a number as results name it."""
    return "percentage_points" if number.kind == "points" else number.kind


class _Numbers:
    """Where the numbers of a text are looked for: in quotes first, then in the whole of some sources."""

    def __init__(self, near: list[_Evidence], results: list[tuple[Number, str]], sources: list[_Source]) -> None:
        """``near`` are the quotes, and ``results`` those of calculations, each with how certain it is."""
        self._near, self._results = near, results
        self._complete = all(source.complete for source in sources)
        self._texts = [(source, index, text) for source in sources for index, text in enumerate(source.texts)]
        self._results_of_two: dict[Decimal, None] | None = None

    def judge(self, number: Number, text: str) -> tuple[str, str | None, dict[str, Any] | None]:
        """Where a number of a text was found, the code of the finding this leads to, and the place in a source for it."""
        number = _core_numbers._with_unit_of_years(number, text)
        found = self._judge(_core_numbers._with_years(number, text))
        missing = found[1] in _MISSING
        if missing and (year := full_year(number, text)) is not None:
            return self._judge(year)
        if missing and (parts := parts_of_list(number)):  # perhaps each in another quote
            if all(self._judge(part)[0] in ("evidence", "source", UNCLEAR) for part in parts):
                return UNCLEAR, "number_unclear", None
        if missing and self._has_times_apart(number, text):
            return UNCLEAR, "number_unclear", None  # a calculation takes no times
        if missing and (count := count_behind_month(number, text)) is not None:
            code = self._judge(count)[1]
            in_words = code == "number_may_be_a_word" and any(near.has_count_in_words(count) for near in self._not_read)
            if in_words or code not in ("number_may_be_a_word", *_MISSING):
                return UNCLEAR, "number_unclear", None  # "In March 12 patients"
        if missing and is_endless_fraction(number):
            return UNCLEAR, "number_unclear", None
        for full in (_core_numbers._in_thousands(number, text), _core_words._full_product(number, text)) if missing else ():
            if full is not None and self._judge(full)[1] not in _MISSING:
                return UNCLEAR, "number_unclear", None
        if missing and self._said.beside(number, text):
            return UNCLEAR, "number_unclear", None
        if found[1] == "number_unclear" and (years := two_years(number, text)) is not None:
            if any(years in near.years for near in self._not_read):  # "2019-2020" for "2019/20"
                return "evidence", None, None
        return found

    def _has_times_apart(self, number: Number, text: str) -> bool:
        """Whether a number is how far two times of the evidence are apart, in one quote or in two."""
        near = self._not_read
        return any(one.has_times_apart(number, text) for one in near) or (
            len(near) > 1 and near[0].has_times_apart(number, text, lambda: self._times_apart)
        )

    @cached_property
    def _times_apart(self) -> list[Decimal]:
        return times_apart(self._not_read)

    def _judge(self, number: Number) -> tuple[str, str | None, dict[str, Any] | None]:
        calculated = self._calculated(number)
        if calculated == DOUBTED:
            return UNCLEAR, "number_unclear", None
        close: dict[str, dict[str, Any] | None] = {}
        for quoted in self._near:
            found = quoted.numbers.relation(number)
            if found is not None:
                close.setdefault(found[0], quoted.seen(*found[1]))
        if SAME in close:
            return "evidence", None, None
        if calculated == SAME:
            return "calculation", "number_from_calculation", None
        for relation in (ROUNDED, UNCLEAR):
            if relation in close or relation == calculated:
                if relation == ROUNDED and _has_years_elsewhere(number, (quoted.numbers for quoted in self._near)):
                    return UNCLEAR, "number_unclear", close.get(relation)
                return relation, f"number_{relation}", close.get(relation)
        return self._judge_in_sources(number)

    def _calculated(self, number: Number) -> str | None:
        """Whether a calculation gives a number, and how certain that is."""
        found = {standing for result, standing in self._results if compare_numbers(number, result) == SAME}
        if not found.isdisjoint(_BESIDE_A_RIGHT_ONE):
            return DOUBTED
        return next((standing for standing in (SAME, DOUBTED, UNCLEAR) if standing in found), None)

    def _judge_in_sources(self, number: Number) -> tuple[str, str | None, dict[str, Any] | None]:
        places: dict[str, tuple[_Source, int, tuple[int, int]]] = {}
        for source, index, text in self._texts:
            nearest = text.numbers.relation(number)
            if nearest is not None:
                # A long source has a year of almost every century.
                century = nearest[0] == ROUNDED and isinstance(number, _core_numbers._NumberOfYears)
                places.setdefault(UNCLEAR if century else nearest[0], (source, index, nearest[1]))
            if SAME in places:
                break
        for relation, found, code in (
            (SAME, "source", "number_only_in_source"),
            (ROUNDED, ROUNDED, "number_rounded"),
            (UNCLEAR, UNCLEAR, "number_unclear"),
            (NAMED, UNCLEAR, "number_unclear"),
        ):
            if relation in places:
                source, index, span = places[relation]
                return found, code, source.seen(index, *span)
        return self._judge_missing(number)

    def _judge_missing(self, number: Number) -> tuple[str, str, None]:
        """What a number is that the evidence does not have in any form.

        What a quote may have in another way comes first, also where a source is incomplete.
        """
        plain = number.kind not in ("date", "time")
        years = isinstance(number, _core_numbers._NumberOfYears)
        if plain and not years and self._could_follow(number):  # no century is a sum
            return "maybe_computed", "number_looks_computed", None
        if plain and (self._without_scale(number) or any(text.has_year(number) for text in self._not_read)):
            return UNCLEAR, "number_unclear", None
        if self._said.in_another_form(number):
            return UNCLEAR, "number_unclear", None
        found, code = ("nowhere", "number_not_found") if self._complete else ("unknown", "number_not_in_given_part")
        if self._said.in_words(number) or (number.times and any(text.time for text in self._not_read)):
            return found, "number_may_be_a_word", None
        whole = number.kind == "number" and number.value == number.value.to_integral_value()
        if whole and number.value.copy_abs() <= 12:
            # The part of a source that is missing may have a small number, too, so there a quote has to have its word.
            count = turned(number) if number.value < 0 else number  # "ocho grados bajo cero"
            in_words = any(text.has_count_in_words(count) for text in self._not_read) or (self._complete and count is number)
        else:
            in_words = any(_core_numbers._may_say(text, number) for text in self._not_read)
        return found, "number_may_be_a_word" if in_words else code, None

    def _without_scale(self, number: Number) -> bool:
        return any(quoted.numbers.has_without_scale(number) for quoted in self._near) or any(
            text.numbers.has_without_scale(number, named_only=True) for _, _, text in self._texts
        )

    @cached_property
    def _not_read(self) -> list[NotRead]:
        return [not_read(quoted.quote) for quoted in self._near]

    @cached_property
    def _said(self) -> _core_words.Said:
        """What the quotes say in words and in forms of their own."""
        return _core_words.Said(tuple(_core_words.Words(quoted.quote) for quoted in self._near))

    def _first_numbers(self, count: int) -> dict[Decimal, int]:
        """The first different numbers of the quotes, without their signs, and how often each stands there. Later quotes are
        not read if they are enough."""
        first: Counter[Decimal] = Counter()
        for text in self._said.texts:
            first.update(text.values)
            if len(first) >= count:
                break
        return dict(islice(first.items(), count))

    def _could_follow(self, number: Number) -> bool:
        """Whether two numbers of the quotes add up to, differ by or divide to a number, or change by it in percent, all numbers
        of a quote or of all quotes add up to it, or it is what a percentage leaves of 100."""
        if self._results_of_two is None:
            pool, do = self._first_numbers(16), _ARITHMETIC
            if len(pool) < 16:  # "Von 1.200 Befragten stimmten 300 zu."
                more = dict.fromkeys(value for text in self._said.texts for value in text.other_values)
                pool |= {value: 1 for value in islice(more, 16 - len(pool)) if value not in pool}
            # Two that are equal add up as well: "58 here and 58 there".
            found = {do.multiply(value, 2): None for value, places in pool.items() if places > 1}
            for left in pool:
                for right in pool:
                    if left == right:
                        continue
                    found |= dict.fromkeys((do.add(left, right), do.subtract(left, right).copy_abs()))
                    if right:
                        ratio, change = do.divide(left, right), do.divide(do.subtract(left, right), right).copy_abs()
                        found |= dict.fromkeys((ratio, do.multiply(ratio, 100), do.multiply(change, 100)))
            self._results_of_two = found
        for one in filter(None, (number, _core_numbers._as_whole(number))):  # "1.800" can be 1,800
            wanted = one.value.copy_abs()
            if wanted and (
                wanted in self._results_of_two
                or any(rounds_to(value, wanted, one.places, whole_zeros=False) for value in self._results_of_two)
                or self._said.adds_up_to(one)
            ):
                return True
        return False

    def check(
        self, text: str, path: str, quiet: tuple[str, ...] = ()
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Every number of a text with where it was found, and the findings."""
        rows, findings = [], []
        for number in read_numbers(text):
            found, code, seen = self.judge(number, text)
            rows.append(
                {
                    "text": number.text,
                    "start": number.start,
                    "end": number.end,
                    "kind": _kind_of(number),
                    "found": found,
                }
            )
            if code is not None and code not in quiet:
                findings.append(_finding(code, path, (number.start, number.end, number.text), seen))
        return rows, findings


def _has_words(text: str) -> bool:
    return has_number_words(text) or has_small_number_words(text)


def _unchecked(text: str, numbers: bool, *more: str) -> list[str]:
    """What the check of a text says nothing about."""
    known = NUMBER_WORDS.keys() | _MORE_NUMBER_WORDS
    words = known & set(re.findall(r"[a-z]+", text.lower()))
    if numbers and (words or _has_words(text)):  # "million" in "5 million" was read
        for number in read_numbers(text):
            text = text[: number.start] + " " * (number.end - number.start) + text[number.end :]
        words = known & set(re.findall(r"[a-z]+", text.lower()))
    return [
        "meaning",
        "quality_of_sources",
        *more,
        *(["units"] if numbers else []),
        *(["numbers_in_words"] if words or _has_words(text) else []),
        *(["numbers_in_names"] if has_names_with_digits(text) else []),
    ]


# --------------------------------------------------------------------------- claims


def _check_claim(claim: dict[str, Any], path: str, sources: dict[str, _Source]) -> dict[str, Any]:
    text, findings = claim["text"], []
    if not text.strip():
        findings.append(_finding("claim_blank", f"{path}/text"))
    if not claim["evidence"]:
        findings.append(_finding("evidence_missing", f"{path}/evidence"))
    evidence = [_Evidence(given, f"{path}/evidence/{index}", sources) for index, given in enumerate(claim["evidence"])]
    findings += [finding for item in evidence for finding in item.findings]
    # Only a quote that stands whole in its source shows a number.
    near = {index: item for index, item in enumerate(evidence) if item.stands}
    # A quote that may stand in the part of a source that is not given shows none, but is no fault of a calculation.
    perhaps = {index: item for index, item in enumerate(evidence) if item.may_stand}
    stated = read_numbers(text)
    results: list[tuple[Number, str]] = []
    judged = _calculations(claim["calculations"], stated, near | perhaps, "evidence_index")
    for index, (given, (code, number, standing)) in enumerate(zip(claim["calculations"], judged, strict=True)):
        if code is not None:
            findings.append(_finding(code, f"{path}/calculations/{index}"))
        elif number is not None and perhaps.keys().isdisjoint(
            source["evidence_index"] for source in given["inputs"].values()
        ):
            results.append((number, standing))
    compared = any(given["absent_from"] for given in claim["evidence"])
    rows: list[dict[str, Any]] = []
    if evidence:
        names = [given["source"] for given in claim["evidence"]] + [
            name for given in claim["evidence"] for name in given["absent_from"]
        ]
        named = [sources[name] for name in dict.fromkeys(names) if name in sources]
        places = {item.place: item for item in reversed(near.values())}  # the same quote given twice is one place
        rows, found = _Numbers(list(places.values())[::-1], results, named).check(text, f"{path}/text")
        findings += found
    findings = _with_unneeded(findings, rows)
    checks = {"quotes": evidence, "comparisons": compared, "numbers": rows, "calculations": claim["calculations"]}
    gaps = {
        "hedges": evidence,
        "negation_in_other_languages": evidence,
        "cause_of_difference": compared,
        "numbers": stated and not evidence,
        "choice_of_calculation": claim["calculations"],
        "words_in_scripts_without_spaces": any(_SPACELESS.search(item.quote) for item in evidence),
    }
    return {
        "id": claim["id"],
        "claim_sha256": _core_requests.record_sha256(claim),
        "outcome": _outcome(findings),
        "findings": findings,
        "evidence": [item.result for item in evidence],
        "numbers": rows,
        "checked": [name for name, applies in checks.items() if applies],
        "not_checked": _unchecked(text, bool(rows), *(name for name, applies in gaps.items() if applies)),
    }


def check_claims(request: Any) -> dict[str, Any]:
    """Check claims against the quotes they come with and the sources those are from.

    ``request`` and the result are JSON values with the shapes ``schemas()["check_claims"]`` gives. For each claim
    the result holds findings, each with a code of ``FINDINGS``, its place and one next step; where every quote
    stands, with the sentence around it; where every number was found; and what was and was not checked. The best
    outcome is ``no_findings``. A request of the wrong form or over a limit is refused with a code and a place in
    ``refusal``; no request raises.
    """
    refused, sources = _prepared("check_claims", request)
    if refused is not None:
        return _core_requests.result("check_claims", request, refused, outcome="refused", sources=[], claims=[])
    claims = [_check_claim(claim, f"/claims/{index}", sources) for index, claim in enumerate(request["claims"])]
    outcome = _outcome(finding for claim in claims for finding in claim["findings"])
    return _core_requests.result(
        "check_claims", request, None, outcome=outcome, sources=_described(sources), claims=claims
    )


def check_numbers(request: Any) -> dict[str, Any]:
    """Check whether the numbers of texts without quotes are in the sources named for each text.

    The request and the result have the shapes ``schemas()["check_numbers"]`` gives. A number found anywhere in a
    source is no finding, and a long source holds many numbers. Whether it means the same there is not checked. The
    sources are searched for digits and for single English number words such as "twenty": ``200`` is not found where
    one has "two hundred".
    """
    refused, sources = _prepared("check_numbers", request)
    if refused is not None:
        return _core_requests.result("check_numbers", request, refused, outcome="refused", sources=[], statements=[])
    statements = []
    for index, given in enumerate(request["statements"]):
        named = [sources[name] for name in dict.fromkeys(given["source_ids"])]
        rows, findings = _Numbers([], [], named).check(
            given["text"], f"/statements/{index}/text", quiet=("number_only_in_source",)
        )
        statements.append(
            {
                "id": given["id"],
                "text_sha256": _core_requests.text_sha256(given["text"]),
                "outcome": _outcome(findings),
                "findings": findings,
                "numbers": rows,
                "checked": ["numbers"] if rows else [],
                "not_checked": _unchecked(given["text"], bool(rows)),
            }
        )
    outcome = _outcome(finding for statement in statements for finding in statement["findings"])
    return _core_requests.result(
        "check_numbers", request, None, outcome=outcome, sources=_described(sources), statements=statements
    )


def compare_rounds(request: Any) -> dict[str, Any]:
    """Check an earlier and a later version of some claims, and say what became of every earlier finding.

    The request and the result have the shapes ``schemas()["compare_rounds"]`` gives. Both versions are checked
    here, so nobody has to trust an earlier result. A finding is ``corrected`` if nothing is left to report at its
    place, ``weaker`` or ``open`` if something of a lower or of at least the same level is, and ``removed`` if the
    place itself is gone. With a removed finding the outcome is at least ``unclear``: a number that was deleted is
    no repair. Whether a new number or quote says the same as the one it replaced is not checked.
    """
    refused, sources = _prepared("compare_rounds", request)
    if refused is not None:
        return _core_requests.result(
            "compare_rounds", request, refused, outcome="refused", sources=[], removed_findings=0, claims=[]
        )
    later = {claim["id"]: (index, claim) for index, claim in enumerate(request["after"])}
    rows = []
    for index, claim in enumerate(request["before"]):
        path = f"/before/{index}"
        place = later.pop(claim["id"], None)
        rows.append(
            _Round(claim, path, *((None, "") if place is None else (place[1], f"/after/{place[0]}")), sources).row()
        )
    rows += [_Round(None, "", claim, f"/after/{index}", sources).row() for index, claim in later.values()]
    removed = sum(fate["became"] == "removed" for row in rows for fate in row["earlier"])
    outcome = max(
        _outcome(finding for row in rows for finding in row["findings"]),
        "unclear" if removed or not request["after"] else "no_findings",
        key=_rank,
    )
    return _core_requests.result(
        "compare_rounds",
        request,
        None,
        outcome=outcome,
        sources=_described(sources),
        removed_findings=removed,
        claims=rows,
    )


class _Round:
    """One claim in two versions, of which one can be missing."""

    def __init__(
        self,
        before: dict[str, Any] | None,
        before_path: str,
        after: dict[str, Any] | None,
        after_path: str,
        sources: dict[str, _Source],
    ) -> None:
        self._before, self._after = before, after
        self._before_path, self._after_path = before_path, after_path
        self._earlier = None if before is None else _check_claim(before, before_path, sources)
        self._later = None if after is None else _check_claim(after, after_path, sources)

    def row(self) -> dict[str, Any]:
        before, after, earlier, later = self._before, self._after, self._earlier, self._later
        state = "added" if before is None else "removed" if after is None else "same" if before == after else "changed"

        def both(count: Callable[[dict[str, Any]], int]) -> dict[str, int]:
            return {"before": 0 if before is None else count(before), "after": 0 if after is None else count(after)}

        return {
            "id": (before or after or {})["id"],
            "state": state,
            "claim_sha256": {
                "before": None if earlier is None else earlier["claim_sha256"],
                "after": None if later is None else later["claim_sha256"],
            },
            "earlier": [
                {"finding": finding, "became": self._became(finding)}
                for finding in (earlier or {"findings": []})["findings"]
            ],
            "outcome": None if later is None else later["outcome"],
            "findings": [] if later is None else later["findings"],
            "number_count": both(lambda claim: len(read_numbers(claim["text"]))),
            "quote_count": both(lambda claim: len(claim["evidence"])),
            "quote_length": both(lambda claim: sum(len(given["quote"]) for given in claim["evidence"])),
        }

    def _became(self, finding: dict[str, Any]) -> str:
        if self._before is None or self._after is None or self._later is None:
            return "removed"
        left = self._left_at_its_place(finding, self._before, self._after, self._later)
        if left is None:
            return "removed"
        if not left:
            return "corrected"
        return "open" if _rank(_outcome(left)) >= _rank(finding["level"]) else "weaker"

    def _left_at_its_place(
        self, finding: dict[str, Any], before: dict[str, Any], after: dict[str, Any], later: dict[str, Any]
    ) -> list[dict[str, Any]] | None:
        """The later findings at the place an earlier one was about, or ``None`` if the place is gone.

        Where the later claim is not checked for what the finding was about, the finding itself is what is left.
        """
        place, path = finding["place"], finding["place"]["path"].removeprefix(self._before_path).split("/")[1:]

        def at(*paths: str) -> list[dict[str, Any]]:
            return [
                left
                for left in later["findings"]
                if left["place"]["path"] in {self._after_path + name for name in paths}
            ]

        if path[0] == "text" and place["start"] is not None:
            old, new = read_numbers(before["text"]), read_numbers(after["text"])
            mine = next(index for index, number in enumerate(old) if number.start == place["start"])
            keys = [[(number.kind, number.value) for number in numbers] for numbers in (old, new)]
            index = _successors(keys[0], keys[1], [lambda key: key], lambda key: key[0])[mine]
            if index is None:
                return None
            return (
                [left for left in at("/text") if left["place"]["start"] == new[index].start]
                if after["evidence"]
                else [finding]
            )
        if path[0] == "evidence" and len(path) > 1:
            mine = before["evidence"][int(path[1])]
            same = [
                lambda given: given,
                *(lambda given, fields=fields: [given[field] for field in fields] for fields in _QUOTED),
            ]
            index = _successors(before["evidence"], after["evidence"], same)[int(path[1])]
            if path[2] != "absent_from":
                here = f"/evidence/{index}"
                return None if index is None else at(f"{here}/source", f"{here}/quote", f"{here}/location")
            # The comparison may now stand beside another copy of the quote.
            name = mine["absent_from"][int(path[3])]
            copies = [
                number
                for number, given in enumerate(after["evidence"])
                if name in given["absent_from"]
                and (number == index or all(given[field] == mine[field] for field in ("source", "quote")))
            ]
            if not copies:
                return None
            left = []
            for number in [index] if index in copies else copies:
                other = after["evidence"][number]["absent_from"].index(name)
                if later["evidence"][number]["comparisons"][other]["status"] == "not_checked":
                    left.append(finding)
                left += at(f"/evidence/{number}/absent_from/{other}")
            return left
        if path[0] == "calculations":
            index = _successors(before["calculations"], after["calculations"], [lambda given: given])[int(path[1])]
            return None if index is None else at(f"/calculations/{index}")
        if path[0] == "evidence":
            return [
                left for left in later["findings"] if left["place"]["path"].startswith(f"{self._after_path}/evidence")
            ]
        return at("/text")


# What makes two quotes the same one, from closer to looser.
_QUOTED = (("source", "quote", "location"), ("source", "quote"))


def _successors(
    old: list[Any], new: list[Any], same: list[Callable[[Any], Any]], kind: Callable[[Any], Any] = lambda _: None
) -> list[int | None]:
    """For each old thing the new thing that stands in its place, if one does.

    First come the things that are the same, by the first of the ``same`` keys and then by the next. The rest are put
    in order against the new ones of their kind, but only if at least as many came as went; with fewer, nobody can tell
    which one was meant. A thing that is there once less than before is still there.
    """
    found: list[int | None] = [None] * len(old)
    free = list(range(len(new)))
    for key in same:
        for index, thing in enumerate(old):
            if found[index] is None:
                found[index] = next((other for other in free if key(new[other]) == key(thing)), None)
                free = [other for other in free if other != found[index]]
    for wanted in dict.fromkeys(kind(thing) for thing in old):
        gone = [index for index, thing in enumerate(old) if found[index] is None and kind(thing) == wanted]
        came = [other for other in free if kind(new[other]) == wanted]
        if len(came) >= len(gone):
            for index, other in zip(gone, came, strict=False):
                found[index] = other
    for index, thing in enumerate(old):
        for key in same if found[index] is None else ():
            if found[index] is None:
                found[index] = next((other for other in range(len(new)) if key(new[other]) == key(thing)), None)
    return found


# --------------------------------------------------------------------------- requests


def schemas() -> dict[str, dict[str, Any]]:
    """The JSON Schemas of the request and the result of ``check_claims``, ``check_numbers`` and ``compare_rounds``."""
    return {operation: {"request": request, "result": _RESULTS[operation]} for operation, request in _REQUESTS.items()}


def _calculation_shape(**taken_from: dict[str, Any]) -> dict[str, Any]:
    """The shape of a calculation. ``taken_from`` says where the number of each input is from."""
    record, text, described = _core_requests.record, _core_requests.text, _core_requests.described
    one_input = record(
        **taken_from,
        number=described(
            text(128),
            "The number in digits, as it is written where it is taken from, with its minus sign if it has one. 25% counts as 25 "
            "and 150 million as 150000000. Without percent sign or scale word, it stands for the number written with these "
            "digits alone, else for the only one there that has them. For a single English number word from two to ninety, "
            "write the digits, as 5 for five.",
        ),
    )
    return described(
        record(
            result=described(
                text(128),
                "The number that the text states, in digits as it is written there, with its minus sign if it has one, as in 25% "
                "or 150 million. "
                "Without percent sign or scale word, it stands for the number written with these digits alone, else for the only "
                "one that has them, for a percentage only where the inputs are percentages or the expression multiplies by "
                "100. It may be what the expression gives, rounded to the decimals it shows, as 31.3 million for 31260000, but "
                "not to whole tens or hundreds, as 1,300 for 1260.",
            ),
            expression=described(
                text(1024),
                "How the result follows from the inputs: their names, + - * /, parentheses and the numbers 100 "
                'and 1000, such as "(new - old) / old * 100" for a rise and "(old - new) / old * 100" for a fall. The numbers '
                "2, 3, 4, 7, 10, 12, 24, 52, 60 and 365 may multiply or divide something that has an input, as in a * 60 * 24, "
                'and the number of inputs may divide, for an average such as "(a + b + c) / 3". Numbers of a table that counts in '
                'millions become full ones with 1000 twice: "(a + b) * 1000 * 1000".',
            ),
            inputs=described(
                _core_requests.mapping(one_input, name=64, most=LIMITS["inputs_per_calculation"]),
                "The numbers of the expression by name. A name starts with a letter and holds ASCII letters, digits "
                "and _. The expression uses every one of them.",
            ),
        ),
        "How one number of the text follows from numbers of the evidence.",
    )


def _request_schemas() -> dict[str, dict[str, Any]]:
    record, listing, text, integer, described = (
        _core_requests.record,
        _core_requests.listing,
        _core_requests.text,
        _core_requests.integer,
        _core_requests.described,
    )
    given = text(LIMITS["id_characters"], 1)
    # The model writes these, so an empty one is a finding and no refusal.
    named = text(LIMITS["id_characters"])
    place = integer(0, LIMITS["text_bytes"])
    texts = listing(text(LIMITS["text_bytes"]), LIMITS["texts_per_source"], 1)
    location = described(
        _core_requests.either(
            described(_core_requests.NULL, "No location: the quote may stand anywhere in the source."),
            described(
                record(
                    hint=described(
                        text(512),
                        'A page, as "page 3" or "p. 3", which is found by a line that holds nothing but its marker, '
                        'such as "Page 3", "p. 3" or "<!-- page: 3 -->"; or a section, by the words of a heading that '
                        "starts with #, a part of them, or words that contain them. A heading that is nothing but the name of a "
                        "page, such as \"## Page 3\", marks it where no line without # does. The source must have exactly one "
                        "such part in all of its texts. For texts that are one page each, give text_index, start and end "
                        "instead.",
                    )
                ),
                "The page or the section that the quote is said to stand in.",
            ),
            described(
                record(
                    text_index=described(
                        integer(0, LIMITS["texts_per_source"] - 1), "Which of the source's texts, counted from 0."
                    ),
                    start=described(place, "Where the part starts, in Unicode code points from 0."),
                    end=described(place, "Where the part ends, not included, in Unicode code points."),
                ),
                "The part of one text that the quote is said to stand in.",
            ),
        ),
        "Where the quote is said to stand in its source.",
    )
    evidence = record(
        source=described(named, "The id of the source that the quote is from."),
        quote=described(text(LIMITS["quote_characters"]), "Words copied from the source."),
        location=location,
        absent_from=described(
            listing(named, LIMITS["absent_from_per_quote"]),
            "Ids of sources that are said to lack this quote, for a claim of a difference; otherwise empty.",
        ),
    )
    calculation = _calculation_shape(
        evidence_index=described(
            integer(0, LIMITS["evidence_per_claim"] - 1), "Which quote of this claim has the number, counted from 0."
        )
    )
    claims = listing(
        described(
            record(
                id=described(given, "Your name for the claim, different for every claim of a list."),
                text=described(text(LIMITS["claim_characters"]), "What is claimed."),
                evidence=described(
                    listing(evidence, LIMITS["evidence_per_claim"]), "The quotes that the claim rests on."
                ),
                calculations=described(
                    listing(calculation, LIMITS["calculations_per_claim"]),
                    "For numbers of the claim that are not in a quote but follow from numbers in them.",
                ),
            ),
            "One claim with what it rests on.",
        ),
        LIMITS["claims"],
    )
    statements = listing(
        record(
            id=described(given, "Your name for the statement, different for every one."),
            text=described(text(LIMITS["statement_characters"]), "The text whose numbers are looked for."),
            source_ids=described(
                listing(given, LIMITS["sources"]), "Ids of the sources that the numbers of the text should be in."
            ),
        ),
        LIMITS["statements"],
        1,
    )
    fields = {
        "check_claims": {"claims": described({**claims, "minItems": 1}, "The claims to check, at least one.")},
        "check_numbers": {"statements": described(statements, "Texts without quotes, at least one.")},
        "compare_rounds": {
            "before": described(claims, "The claims as they were."),
            "after": described(
                claims,
                "The claims as they are now. A claim is matched to an earlier one by its id. One of the two lists may be empty.",
            ),
        },
    }
    source = record(
        id=described(given, "Your name for the source, different for every one. Quotes and statements use it."),
        complete=described(
            _core_requests.BOOLEAN,
            "true if texts hold the whole source. With false, a quote, a number or a hinted page or section that is "
            "not found is reported as unclear, not as a problem, and whether the source lacks a quote is unknown unless the "
            "part given holds it.",
        ),
        texts=described(
            texts,
            "The text of the source, in one string or in several. A quote must stand in one of them. A location names a "
            "string by text_index; a hint finds a page only where a line marks it.",
        ),
    )
    sources = described(listing(source, LIMITS["sources"]), "The sources that the request refers to.")
    purposes = {
        "check_claims": "Decides for each claim whether its quotes stand whole in the sources they name, whether "
        "its numbers are in the evidence or follow from a calculation, and whether the sources said to lack a quote "
        "lack it. Use it on claims that a model wrote with quotes. It does not check that a claim means the same as "
        "its quote, or that a source is any good.",
        "check_numbers": "Decides whether the numbers of texts without quotes are in the sources named for each "
        "text. Use it on summaries and other text that quotes nothing. A number found anywhere in a source passes; "
        "whether it means the same there is not checked. Digits are looked for, and single English number words such as "
        "twenty: 200 is not found where a source has two hundred.",
        "compare_rounds": "Checks an earlier and a later version of some claims and says what became of every "
        "earlier finding. Use it after a model revised claims that check_claims found fault with. It does not check "
        "that a new number or quote says the same as the one it replaced.",
    }
    return {
        operation: _core_requests.document(
            described(
                record(schema_version=_core_requests.request_version(operation), sources=sources, **own),
                purposes[operation],
            )
        )
        for operation, own in fields.items()
    }


def _result_shape(operation: str, **fields: Any) -> dict[str, Any]:
    """The shape of a result: its version, why the request was refused, its hash, and the fields of its own."""
    record, choice, either, described, null = (
        _core_requests.record,
        _core_requests.choice,
        _core_requests.either,
        _core_requests.described,
        _core_requests.NULL,
    )
    name = _core_requests.version(operation, "result")
    limit = either(_core_requests.integer(-_core_requests.MAX_INTEGER), null)
    refused = record(
        code=choice(*REFUSALS),
        path=described(_core_requests.text(), "A JSON pointer to the place in the request."),
        limit=described(limit, "The limit that was broken, if the code has one."),
    )
    return _core_requests.document(
        record(
            schema_version=described(
                choice(name),
                f"Always {name}. A later version of the package may add codes, words and fields to results under this "
                "name; another meaning gets another name.",
            ),
            refusal=described(either(refused, null), "null, or why the request was not answered."),
            request_sha256=described(
                either(_DIGEST, null), "The SHA-256 of the request as canonical JSON; null if the request was refused."
            ),
            **fields,
        )
    )


def _outcome_shape(lead: str) -> dict[str, Any]:
    return _core_requests.explained(
        lead,
        {
            "no_findings": "there is none, which does not mean that the text is true",
            "note": "nothing is wrong, something is worth knowing",
            "unclear": "something may be wrong",
            "problem": "something is wrong",
            "refused": "the request was not answered",
        },
    )


def _finding_shape(seen: dict[str, Any]) -> dict[str, Any]:
    """The shape of a finding. ``seen`` is the shape of the place that shows what was found."""
    record, choice, either, described, explained, null = (
        _core_requests.record,
        _core_requests.choice,
        _core_requests.either,
        _core_requests.described,
        _core_requests.explained,
        _core_requests.NULL,
    )
    text, natural = _core_requests.text(), _core_requests.integer()
    place = record(
        path=described(text, "A JSON pointer to the field of the request that the finding is about."),
        start=described(
            either(natural, null), "Where in that text it starts, in Unicode code points from 0; null for the field."
        ),
        end=described(
            either(natural, null), "Where it ends, not included, in Unicode code points; null for the field."
        ),
        text=described(either(text, null), "The text from start to end; null for the field."),
    )
    return record(
        code=choice(*FINDINGS),
        level=explained(
            "How serious it is.",
            {
                "note": "nothing is wrong, it is worth knowing",
                "unclear": "it may be wrong",
                "problem": "it is wrong by the rule that found it",
            },
        ),
        rule=explained(
            "What kind of rule found it.",
            {"exact": "it follows from the texts", "guess": "a rule of thumb, which can be mistaken"},
        ),
        next_step=explained(
            "What to do next.",
            {
                "fix_claim": "change the claim, statement or answer, or a calculation of it that is wrong",
                "fix_quote": "change the quote or its source",
                "fix_location": "add, change or drop the location",
                "find_evidence": "bring the missing part of a source, or other evidence",
                "check_number": "compare the number with the evidence, and write it as the evidence does or correct it",
                "record_calculation": "add or correct a calculation",
                "drop_calculation": "leave the calculation out, write its result in digits, or correct the text that contradicts it",
                "ask_person": "let a person judge",
                "none": "nothing",
            },
        ),
        place=described(place, "Where in the request the finding is."),
        seen=described(either(seen, null), "What shows what was found, or null."),
    )


def _number_shape(found: dict[str, str]) -> dict[str, Any]:
    """The shape of a number of a text. ``found`` says where it can have been found, each with what that means."""
    described, natural = _core_requests.described, _core_requests.integer()
    return _core_requests.record(
        text=_core_requests.text(),
        start=described(natural, "Where the number starts in its text, in Unicode code points from 0."),
        end=described(natural, "Where it ends, not included, in Unicode code points."),
        kind=_core_requests.explained(
            "What was read.",
            {
                "number": "a plain number",
                "percent": "a percentage",
                "percentage_points": "percentage points",
                "date": "a date",
                "time": "a time of day, or a length of time written like one, as 1:40.91",
            },
        ),
        found=_core_requests.explained("Where the number was found.", found),
    )


def _result_schemas() -> dict[str, dict[str, Any]]:
    """The shapes of the results. They name no limit, so a raised limit of a request changes no result's version."""
    record, listing, choice, either, described, explained = (
        _core_requests.record,
        _core_requests.listing,
        _core_requests.choice,
        _core_requests.either,
        _core_requests.described,
        _core_requests.explained,
    )
    text, natural, null = _core_requests.text(), _core_requests.integer(), _core_requests.NULL
    digest = _DIGEST
    position = {
        "text_index": described(natural, "Which of the source's texts, counted from 0."),
        "start": described(natural, "Where it starts in that text, in Unicode code points from 0."),
        "end": described(natural, "Where it ends, not included, in Unicode code points."),
        "line": described(_core_requests.integer(1), "The line it starts in, counted from 1."),
    }
    finding = _finding_shape(record(source=text, **position, text=text))
    comparison = record(
        source=described(text, "The id of the source said to lack the quote."),
        status=explained(
            "Whether the source lacks the quote.",
            {
                "absent": "the quote was not found there, by the rules of match",
                "present": "it holds the quote",
                "unclear": "it holds the words with its numbers in another notation",
                "unknown": "it is incomplete, and the part given does not hold the quote",
                "not_checked": "the request has no such source, or the quote is blank",
            },
        ),
        position=described(either(record(**position), null), "Where it holds the quote exactly as written, or null."),
    )
    matched = _core_requests.explained(
        "How the quote was found.",
        dict(
            zip(
                _core_quotes._MATCH_TYPES,
                (
                    "as written",
                    "after Unicode forms, curly and straight quote marks, hyphens and dashes, blanks and letter case were "
                    "made alike, but not « » or a minus sign",
                    "as normalized, with words joined that a hyphen breaks at the end of a line",
                ),
                strict=True,
            )
        ),
    )
    evidence = record(
        source=text,
        quote_sha256=digest,
        match=described(
            either(matched, null),
            "Also set for a quote that was found only cut, except where the location named was not found. null if the quote was "
            "not found, or stands only outside the location named.",
        ),
        position=described(
            either(record(**position), null),
            "Where the quote stands, if it was found exactly as written and only once: at the location named or, without one, in "
            "the first text that holds it as written; else null.",
        ),
        sentence=described(
            either(text, null),
            "The sentence around the quote, at most 1,000 characters to each side, in the form in which it was found, or null.",
        ),
        also_in_texts=described(
            listing(natural),
            "The other texts of the source that hold the quote whole, in the form that match names or a looser one, counted "
            "from 0. Empty where the location named was found.",
        ),
        comparisons=listing(comparison),
    )
    number = _number_shape(
        {
            "evidence": "in a quote of the claim that stands whole where it is said to",
            "calculation": "it is the result of a recorded calculation",
            "rounded": "a quote or source has a more exact number that rounds to it",
            "unclear": "it may be in a quote or source or follow from them, as the finding number_unclear says",
            "source": "in a source that is named, but in no such quote",
            "maybe_computed": "not found, but it could follow from numbers of the quotes",
            "unknown": "not found, and a source is incomplete",
            "nowhere": "not found",
        }
    )
    judged = {
        "findings": listing(finding),
        "numbers": listing(number),
        "checked": described(
            listing(
                explained(
                    "What was checked.",
                    {
                        "quotes": "the quotes against their sources",
                        "comparisons": "the sources said to lack a quote",
                        "numbers": "the numbers of the text",
                        "calculations": "the recorded calculations",
                    },
                )
            ),
            "What was checked.",
        ),
        "not_checked": described(listing(choice(*_GAPS)), "What the check says nothing about."),
    }
    own_outcome = _outcome_shape("The highest level among its findings.")
    counts = record(before=natural, after=natural)
    round_of = record(
        id=text,
        state=explained(
            "What became of the claim.",
            {
                "same": "it is unchanged",
                "changed": "it is different",
                "removed": "only the earlier version has it",
                "added": "only the later version has it",
            },
        ),
        claim_sha256=record(before=either(digest, null), after=either(digest, null)),
        earlier=listing(
            record(
                finding=finding,
                became=explained(
                    "What became of this earlier finding.",
                    {
                        "corrected": "nothing is left to report at its place",
                        "weaker": "something of a lower level is",
                        "open": "something of at least the same level is",
                        "removed": "its place is gone",
                    },
                ),
            )
        ),
        outcome=described(either(own_outcome, null), "That of the later version; null if the claim was removed."),
        findings=described(listing(finding), "The findings about the later version."),
        number_count=described(counts, "How many numbers in digits the claim's text has."),
        quote_count=described(counts, "How many quotes the claim has."),
        quote_length=described(counts, "How many characters its quotes have together."),
    )
    sources = listing(
        record(id=text, complete=_core_requests.BOOLEAN, texts=listing(record(sha256=digest, characters=natural)))
    )
    highest = "The highest level among all findings."
    own = {
        "check_claims": {
            "outcome": _outcome_shape(highest),
            "claims": listing(
                record(
                    id=text,
                    claim_sha256=digest,
                    outcome=own_outcome,
                    evidence=listing(evidence),
                    **judged,
                )
            ),
        },
        "check_numbers": {
            "outcome": _outcome_shape(highest),
            "statements": listing(record(id=text, text_sha256=digest, outcome=own_outcome, **judged)),
        },
        "compare_rounds": {
            "outcome": _outcome_shape(
                "The highest level among the findings about the later claims, and unclear at least if an earlier "
                "finding was removed or no claim is left."
            ),
            "removed_findings": described(natural, "How many earlier findings have no place any more."),
            "claims": listing(round_of),
        },
    }
    return {operation: _result_shape(operation, sources=sources, **fields) for operation, fields in own.items()}


# Every reason to refuse a request, and what it means.
REFUSALS = {
    "field_missing": "A field that the request must have is missing.",
    "field_unknown": "An object has a field that is not allowed there.",
    "field_type": "A value is of another type than its field takes.",
    "value_not_allowed": "A text is none of the values that its field takes.",
    "name_not_allowed": "A name in an object is not one that can be used there, for example as it is too long.",
    "too_short": "A text is shorter than its limit, or holds nothing that can be worked with.",
    "too_long": "A text, or the line that a fact becomes, is longer than its limit.",
    "too_few": "A list or object has fewer entries than it needs.",
    "too_many": "A list or object has more entries than its limit.",
    "out_of_range": "A whole number is below or above its limits.",
    "id_repeated": "Two entries of a list have the same id.",
    "id_unknown": "A statement names a source id that no source has.",
    "text_not_unicode": "A text holds half of a surrogate pair.",
    "too_much_text": "The texts together take more bytes than the limit.",
    "too_much_search": "The quotes and numbers ask for more searching than the limit: every quote is looked for in all of "
    "its source. Spread the claims over several requests, or give only the part of a source that they need.",
    "too_many_quotes": "The claims have more quotes than the limit.",
    "too_many_numbers": "The claims, statements or answer have more numbers than the limit.",
    "too_many_units": "The answer has more headings, table rows and sentences than the limit.",
    "too_many_citations": "The citations of the answer name more numbers than the limit.",
}
# What a check can say nothing about, as ``not_checked`` names it.
_GAPS = {
    "meaning": "Whether a text means the same as what it is checked against.",
    "quality_of_sources": "Whether the sources or facts are right.",
    "hedges": "Whether words around a quote, such as may or about, change what it says.",
    "negation_in_other_languages": "Words that may reverse a quote are looked for in front of it in English, French, German, "
    "Russian and Spanish, and right behind it in these and in Japanese, in no other language.",
    "cause_of_difference": "Why sources differ, or whether the difference is what the claim says.",
    "numbers": "The numbers of a claim that has no quote were not looked for.",
    "choice_of_calculation": "Whether a recorded calculation is the right one for its number.",
    "words_in_scripts_without_spaces": "Where words start and end in scripts written without blanks.",
    "units": "Whether a number that was found has the same unit and stands for the same thing.",
    "numbers_in_words": "Numbers and amounts that the checked text writes as words, such as \"twenty\", \"a third\" or "
    "\"thousands\". Not every such word is noticed, and none in languages other than Chinese, English, French, German, "
    "Japanese, Russian and Spanish.",
    "numbers_in_names": "Digits that are part of a name, an address or the like, such as FY2024, Q3 or 10x10.",
    "omissions": "Whether an important fact was left out.",
    "headings": "Whether a heading or lead-in that cites nothing is supported by the facts.",
    "relevance": "Whether a passage answers the question.",
    "whole_words": "The words of the question were found only inside other words.",
}
_DIGEST = {**_core_requests.text(), "pattern": "^sha256:[0-9a-f]{64}$"}
_REQUESTS = _request_schemas()
_RESULTS = _result_schemas()


def _prepared(operation: str, request: Any) -> tuple[dict[str, Any] | None, dict[str, _Source]]:
    """Why a request is refused, or its sources by their ids."""
    refused = _core_requests.shape_refusal(request, _REQUESTS[operation])
    for field in ("sources", "claims", "before", "after", "statements"):
        if refused is None and field in request:
            refused = _core_requests.repeated_id(request[field], f"/{field}")
    if refused is None and operation == "compare_rounds" and not (request["before"] or request["after"]):
        refused = _core_requests.refusal("too_few", "/after", 1)
    refused = refused or _over_a_limit(request)
    return refused, {} if refused else {given["id"]: _Source(given) for given in request["sources"]}


def _over_a_limit(request: dict[str, Any]) -> dict[str, Any] | None:
    size = {given["id"]: sum(len(text.encode("utf-8")) for text in given["texts"]) for given in request["sources"]}
    claims = [claim for field in ("claims", "before", "after") for claim in request.get(field, ())]
    evidence = [given for claim in claims for given in claim["evidence"]]
    statements = request.get("statements", ())
    for index, statement in enumerate(statements):
        for number, name in enumerate(statement["source_ids"]):
            if name not in size:
                return _core_requests.refusal("id_unknown", f"/statements/{index}/source_ids/{number}")
    count = {given["id"]: len(given["texts"]) for given in request["sources"]}
    numbers = 0
    searched = sum(
        size[name] + 4096 * count[name]
        for given in evidence
        for name in (given["source"], *given["absent_from"])
        if name in size
    )
    for given in (*claims, *statements):
        found = len(read_numbers(given["text"]))
        names = set(given.get("source_ids", ())) or {
            name for item in given.get("evidence", ()) for name in (item["source"], *item["absent_from"])
        }
        numbers += found
        searched += 4096 * found * sum(count.get(name, 0) for name in names)
        if numbers > LIMITS["numbers"]:
            return _core_requests.refusal("too_many_numbers", "", LIMITS["numbers"])
    for code, path, amount, limit in (
        ("too_much_text", "/sources", sum(size.values()), "text_bytes"),
        ("too_many_quotes", "", len(evidence), "quotes"),
        ("too_much_search", "", searched, "search_bytes"),
    ):
        if amount > LIMITS[limit]:
            return _core_requests.refusal(code, path, LIMITS[limit])
    return None


def _described(sources: dict[str, _Source]) -> list[dict[str, Any]]:
    """Which contents the ids of a request stood for."""
    return [
        {
            "id": source.id,
            "complete": source.complete,
            "texts": [
                {"sha256": _core_requests.text_sha256(text.given), "characters": len(text.given)} for text in source.texts
            ],
        }
        for source in sources.values()
    ]
