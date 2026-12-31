"""Conformance cases for ``_core_claims``: inputs, each of which is answered with a value.

The stem checks claims against their quotes and sources. No request raises: a refusal is a value with a code
and a place, so every case here is a value case. ``sentences`` splits a text, ``check_claims``,
``check_numbers`` and ``compare_rounds`` answer requests, ``schemas`` and the constants are what a caller reads
about them. Every text is made up.

The codes of ``FINDINGS`` that only the checks on answers report, and the refusals ``too_many_units`` and
``too_many_citations``, cannot come from this stem's operations; ``FINDINGS:value`` and ``REFUSALS:value``
freeze their tables, and the vectors of ``_core_answers`` their use.
"""

from tests._conformance_cases import Cases

CASES = Cases("_core_claims")


# ----------------------------------------------------------------------------- building requests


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


def checked(slug, sources, *claims):
    CASES.value("check_claims", slug, args=[request("check_claims", sources, claims=list(claims))])


def quoted(slug, text, words, location=None, complete=True, claimed="x"):
    """One claim with one quote from one text."""
    checked(slug, [source("s", text, complete=complete)], claim(claimed, quote("s", words, location)))


def stated(slug, text, claimed, words=None, *calculations, complete=True):
    """One claim whose quote is the whole text, or ``words`` of it, with its calculations."""
    checked(
        slug,
        [source("s", text, complete=complete)],
        claim(claimed, quote("s", words or text), calculations=calculations),
    )


def numbers_of(slug, sources, *statements):
    rows = [{"id": name, "text": text, "source_ids": list(names)} for name, text, names in statements]
    CASES.value("check_numbers", slug, args=[request("check_numbers", sources, statements=rows)])


def rounds(slug, before, after, sources):
    CASES.value("compare_rounds", slug, args=[request("compare_rounds", sources, before=before, after=after)])


# ----------------------------------------------------------------------------- constants and schemas

for name in ("LIMITS", "LEVELS", "NEGATIONS", "ABBREVIATIONS", "DOUBTED"):
    CASES.constant(name)
CASES.value("schemas", "texts-with-ranges-of-units")
CASES.constant("REFUSALS", "corrected-texts")
# The command ``describe`` prints the texts of ``_GAPS``, and no function of the stem returns them.
for name in ("FINDINGS", "_GAPS"):
    CASES.constant(name, "texts-with-other-forms")

# The schemas are built once, while the module is loaded; what ``schemas`` returns holds what these return.
for helper in ("_calculation_shape", "_request_schemas", "_result_shape", "_outcome_shape", "_finding_shape",
               "_number_shape", "_result_schemas"):
    CASES.unreached(f"def {helper}(", "unreachable: runs only while the module is loaded")


# ----------------------------------------------------------------------------- sentences


def split(slug, text, *bounds):
    CASES.value("sentences", slug, args=[text, *bounds])


split("empty", "")
split("only-blanks", "  \n ")
split("four-signs", "One. Two! Three? Four")
split("ellipsis-and-runs", "Wait… then?! Go on.")
split("abbreviations-and-initials", "Dr. Lee came, e.g. with J. K. Poe. He left.")
split("a-point-inside-a-number", "It is 2.4 litres. Then")
split("a-unit-letter-before-a-point", "It is 2.4 m. Then")
split("line-break-empty-line", "a line\nstill the same\n\nanother")
split("list-items-headings-and-table-rows", "Lead\n- one\n* two\n# three\n| four |\n1) five. Six")
split("list-numbers", "1.2. Two. 99. It is")
split("chinese", "他昨天来了。她今天走了！我们看见了？好")
split("japanese-particle-goes-on", "「北。」と書いた。「南。」南は。")
split("japanese-words-that-start-a-sentence", "「北。」しかし南。（北。）また南。「北。」でも南。「北。」が答え。")
split("closing-quote-after-the-point", 'She said "no." Then left.')
split("quoted-question-goes-on", "“Is it?” he asked. “It is!” She left.")
split("quoted-point-before-a-small-letter", "He wrote “done.” and left.")
split("german-and-french-closing-marks", "„Es ist so.“ Dann. »Ja.« Nein. « Oui.\u00a0» Non.")
split("left-out-words", "North [...] is … the ... fastest. South... Then")
split("two-points-before-a-small-letter", "It goes on.. and on. End")
split("word-before-a-question-mark", "Is it no? See.")
split("abbreviation-before-a-digit", "On Jan. 5 it ran. In Jan. North")
split("abbreviation-within-before-small-and-digit", "It ran at 5 p.m. on Monday. It ended at 6 p.m. North won.")
split("single-letters-before-a-small-letter", "It lost 0.6 m w.e. over a year. It lost 0.5 m w.e. North did not.")
split("french-short-month-before-a-digit", "Ouvert le 3 janv. 2024 au public. Fin")
split("spanish-short-month-before-a-digit-and-a-word", "Abrió el 3 dic. 2024 al fin. Volvió en dic. Luego cerró.")
split("abbreviations-of-thousands-and-millions", "Rund 5 Tsd. Euro. It was 5 mln. Shares of 3 bln. Dollars. Fin")
split("russian-abbreviations", "Это напр. 5 долл. США, т.н. север. Всё")
split("german-ordinal-after-a-word", "Am 14. März, im 3. Quartal. Ende.")
split("german-ordinal-before-a-month", "Berlin, 3. Oktober 2025. Ende")
split("german-ordinal-before-a-month-with-a-year", "Berlin, 3. August 2025. Ende")
split("german-ordinals-joined", "Im 1. und 2. Quartal. Ende.")
split("number-before-a-month-without-a-year", "It fell to 14. August was better.")
split("english-i-am-is-no-ordinal", "I am 30. He is 40.")
split("three-digits-are-no-ordinal", "Es sind im 300. Teil")
split("crlf-and-tab", "One.\r\nTwo.\r\n\r\n\tThree")
split("lone-surrogate", "A \ud800. B")
split("from-a-start", "One. Two. Three.", 5)
split("between-two-places", "One. Two. Three.", 2, 11)
# The two places are read like those of a slice.
split("start-behind-the-length", "One. Two.", 20)
split("start-behind-the-end", "One. Two.", 6, 3)
split("start-at-the-end", "One. Two.", 4, 4)
split("end-past-the-text", "abc. def", 0, 100)
split("negative-start", "abc. def", -3)
split("negative-end", "abc. def. Ghi", 0, -4)
split("negative-start-before-the-text", "abc. def", -100)


# ----------------------------------------------------------------------------- requests that are refused

SMALL = [source("s", "x")]
ONE = [claim("x", quote("s", "x"))]


def refused(slug, given, operation="check_claims"):
    CASES.value(operation, slug, args=[given])


def limited(**fields):
    return {**request("check_claims", SMALL, claims=ONE), **fields}


def placed(**location):
    return limited(claims=[claim("x", quote("s", "x", location))])


def summed(**fields):
    given = {**calculation("1", "a", a="1"), **fields}
    return limited(claims=[claim("x", quote("s", "x"), calculations=[given])])


def bound(slug, most, make):
    """The last size that passes a limit and the first that does not."""
    refused(f"{slug}-at-the-limit", make(most))
    refused(f"{slug}-past-the-limit", make(most + 1))


refused("request-not-an-object", [])
refused("request-null", None)
refused("request-without-a-field", {})
refused("claims-missing", request("check_claims", SMALL))
refused("unknown-field", limited(extra=1))
refused("unknown-field-with-slash-and-tilde", limited(**{"a~/b": 1, "z": 2}))
refused("unknown-field-with-a-long-name", limited(**{"z" * 257: 1}))
refused("claims-of-another-type", limited(claims=None))
refused("version-of-another-operation", limited(schema_version="evidence-check-numbers-request/v1", claims=1))
refused("location-of-another-type", limited(claims=[claim("x", quote("s", "x", "page 1"))]))
refused("location-with-a-wrong-field", placed(hint="a", start=0))
refused("location-span-without-an-end", placed(text_index=0, start=0))
refused("half-a-surrogate-pair", limited(sources=[source("s", "a \udc00")]))
refused("source-without-texts", limited(sources=[source("s")]))
refused("source-with-an-empty-id", limited(sources=[source("", "x")]))
refused("claim-with-an-empty-id", limited(claims=[claim("x", name="")]))
refused("negative-start", placed(text_index=0, start=-1, end=1))
refused("repeated-source-id", limited(sources=[source("s", "x"), source("s", "y")], claims=[claim("x"), claim("y")]))
refused("repeated-claim-id", limited(claims=[claim("x"), claim("y")]))
refused("input-name-that-is-no-text", summed(inputs={1: {"evidence_index": 0, "number": "1"}}))

bound("sources", 64, lambda size: limited(sources=[source("s", "x")] + [source(str(n), "") for n in range(size - 1)]))
bound("texts-of-a-source", 64, lambda size: limited(sources=[source("s", "x", *[""] * (size - 1))]))
bound("claims", 256, lambda size: limited(claims=[claim("x", name=str(n)) for n in range(size)]))
bound("claim-characters", 4096, lambda size: limited(claims=[claim("x" * size)]))
bound("quote-characters", 4096, lambda size: limited(claims=[claim("x", quote("s", "y" * size))]))
bound("id-characters", 256, lambda size: limited(sources=[source("s" * size, "x")], claims=[claim("x")]))
bound("evidence-of-a-claim", 16, lambda size: limited(claims=[claim("x", *[quote("s", " ")] * size)]))
bound("sources-that-lack-a-quote", 16, lambda size: limited(claims=[claim("x", quote("s", " ", None, ["s"] * size))]))
bound(
    "calculations-of-a-claim",
    16,
    lambda size: limited(claims=[claim("x", calculations=[calculation("1", "a", a="1")] * size)]),
)
bound(
    "inputs-of-a-calculation",
    16,
    lambda size: summed(inputs={f"a{n}": {"evidence_index": 0, "number": "1"} for n in range(size)}),
)
bound("input-name-characters", 64, lambda size: summed(inputs={"a" * size: {"evidence_index": 0, "number": "1"}}))
bound("evidence-index", 15, lambda size: summed(inputs={"a": {"evidence_index": size, "number": "1"}}))
bound("input-number-characters", 128, lambda size: summed(inputs={"a": {"evidence_index": 0, "number": "1" * size}}))
bound("result-characters", 128, lambda size: summed(result="1" * size))
bound("expression-characters", 1024, lambda size: summed(expression="a" * size))
bound("hint-characters", 512, lambda size: placed(hint="h" * size))
bound("text-index", 63, lambda size: placed(text_index=size, start=0, end=1))
bound("start-and-end", 4 << 20, lambda size: placed(text_index=0, start=size, end=size))
# One letter of two bytes and the rest of one byte: the bytes are counted, not the characters.
bound(
    "bytes-of-all-texts",
    (4 << 20) - 2,
    lambda size: request("check_claims", [source("s", "é" + "x" * size)], claims=[claim("x")]),
)
bound("numbers", 1024, lambda size: limited(claims=[claim("1 " * size, quote("s", "1"))], sources=[source("s", "1")]))


def quotes(count):
    """Claims of sixteen quotes each, ``count`` quotes in all."""
    words = quote("s", "one two three")
    return [claim("x", *[words] * min(16, count - at), name=str(at)) for at in range(0, count, 16)]


for slug, more in (("quotes-at-the-limit", []), ("quotes-past-the-limit", [claim("x", quote("s", " "), name="more")])):
    refused(
        slug,
        request("compare_rounds", [source("s", "one two three")], before=quotes(512), after=quotes(512) + more),
        "compare_rounds",
    )

# A quote is counted once for every source it names, repeats included, and 4 KiB for each text of that source.
for slug, count in (("quote-search-below-the-limit", 30), ("quote-search-past-the-limit", 31)):
    given = quote("s", " ", None, ["s"] * 16)
    checked(
        slug,
        [source("s", *[""] * 64)],
        *(claim("x", *[given] * min(16, count - at), name=str(at)) for at in range(0, count, 16)),
    )

# 4096 bytes for each of 128 texts and each of 256 numbers are 128 MiB to the byte. One text more is too much.
HALVES = [source("a", *[""] * 63, "7"), source("b", *[""] * 64)]
numbers_of("number-search-at-the-limit", HALVES, ("a", "7 " * 256, ["a", "b"]))
numbers_of("number-search-past-the-limit", [*HALVES, source("c", "")], ("a", "7 " * 256, ["a", "b", "c"]))
numbers_of("a-source-named-again-by-a-statement-counts-once", [source("s", *[""] * 63, "7")],
           ("a", "7 " * 9, ["s"] * 64))

# What is refused first when a request breaks several limits.
numbers_of("many-numbers-before-much-search", [source(n, *[""] * 64) for n in "abc"], ("a", "7 " * 1025, list("abc")))
refused(
    "many-quotes-before-much-search",
    request("check_claims", [source("s", *[""] * 64)], claims=quotes(1025)),
)

numbers_of("refused-unknown-source-id", SMALL, ("a", "x", ["s"]), ("b", "x", ["s", "nope"]))
numbers_of("refused-repeated-statement-id", SMALL, ("a", "x", []), ("a", "y", ["nope"]))
numbers_of("refused-empty-source-id-of-a-statement", SMALL, ("a", "x", [""]))
numbers_of("statements-at-the-limit", [], *((str(n), "", []) for n in range(64)))
numbers_of("statements-past-the-limit", [], *((str(n), "", []) for n in range(65)))
numbers_of("statement-characters-at-the-limit", [], ("a", "x" * 65_536, []))
numbers_of("statement-characters-past-the-limit", [], ("a", "x" * 65_537, []))
numbers_of("statement-sources-past-the-limit", SMALL, ("a", "x", ["s"] * 65))

refused("refused-empty-request", {}, "compare_rounds")
refused("repeated-earlier-claim-id", request("compare_rounds", [], before=[claim("x")] * 2, after=[claim("y")] * 2),
        "compare_rounds")
refused("repeated-later-claim-id", request("compare_rounds", [], before=[claim("x")], after=[claim("y")] * 2),
        "compare_rounds")


# ----------------------------------------------------------------------------- the frame of a result

TEAM = "The office printer needs 3.6 minutes for the annual report. We counted 48 complaints. Two teams asked for another."
PRINT = "The office printer needs 3.6 minutes for the annual report."
SCORES = "The pass rate was 72.5 in North and 58 in South."

checked("no-claim-is-refused", [])
checked("sources-without-texts-to-speak-of", [source("s", "é", ""), source("t", "x", complete=False)], claim("x"))
checked("blank-claim-without-evidence", [], claim(" \n"))
checked("claim-without-evidence-with-numbers", [source("s", TEAM)], claim("It took 48 minutes."))
checked(
    "outcome-is-the-highest-of-all-claims",
    [source("s", TEAM)],
    claim("3.6 minutes", quote("s", PRINT), name="a"),
    claim("48 complaints", quote("s", PRINT), name="b"),
    claim("7 minutes", quote("s", PRINT), name="c"),
    claim("99 minutes", quote("s", PRINT), name="d"),
)
checked("outcome-note", [source("s", TEAM)], claim("48 complaints", quote("s", PRINT)))
checked("outcome-unclear", [source("s", TEAM)], claim("7 minutes", quote("s", PRINT)))
checked(
    "findings-of-quotes-in-order-then-of-calculations-then-of-numbers",
    [source("s", TEAM)],
    claim(
        "Staff waited 99 minutes and 48 times.",
        quote("nope", " ", None, ["gone", "s"]),
        quote("s", "Staff were happy with it.", None, ["s"]),
        quote("s", PRINT),
        calculations=[calculation("99", "a +", a="3.6"), calculation("1", "b", b="12")],
    ),
)
checked(
    "everything-checked-and-every-gap-named",
    [source("s", SCORES)],
    claim(
        "Half of the GPT-4 runs, 温度: 14.5",
        quote("s", SCORES, None, ["s"]),
        quote("s", "温度", None, []),
        calculations=[calculation("14.5", "a - b", a="72.5", b="58")],
    ),
)
checked("quote-only-and-nothing-else", [source("s", SCORES)], claim("Plain words", quote("s", SCORES)))


# ----------------------------------------------------------------------------- quotes that are found

SNOW = "First line.\nDr. Lee saw 4.5 cm of snow, e.g. in May. Then it thawed."
checked("exact-in-the-second-text", [source("s", "other words", SNOW)], claim("x", quote("s", "saw 4.5 cm of snow")))
quoted("only-after-normalizing-case", TEAM, PRINT.upper())
quoted("only-after-normalizing-blanks", TEAM, "The office  printer\tneeds 3.6\r\nminutes")
quoted("only-after-normalizing-marks-and-ligatures", "A “ﬁrst – result” was posted today.", '"first - result" was')
quoted("only-after-joining-a-hyphenated-word", "The mea-\nsurement shows a clear rise.", "measurement shows a clear rise")
quoted("hyphen-at-a-line-end-kept", "A well-\nknown old problem stays.", "well-known old problem")
quoted("german-sharp-s-folds", "Wir sahen die große Straße dort.", "DIE GROSSE STRASSE DORT")
quoted("chinese-sentence-around", "他昨天来了。她今天走了！我看见了。", "她今天走了！")
quoted("japanese-sentence-around", "雨は降らなかった。川の水位は下がった。", "川の水位は下がった")
quoted("thai-has-no-word-boundaries", "ผลการทดลองแสดงให้เห็นว่าอุณหภูมิสูงขึ้น", "แสดงให้เห็นว่า")
checked(
    "also-in-other-texts",
    [source("s", "nothing", PRINT, TEAM)],
    claim("x", quote("s", PRINT)),
)
checked(
    "lines-counted-past-the-first-block",
    [source("s", "x" * 65_536 + "\n\nThe rate is 12 here.")],
    claim("x", quote("s", "The rate is 12")),
)
# Windows line ends make no difference. A place is one of the text as it is given, and a quote is exact only with them.
WINDOWS = "One line.\r\nThe mea-\r\nsurement shows 5\r\nmillion cells.\r\n\r\nPage 3\r\nThe rate is 12 here.\r\n"
quoted("windows-line-end-in-the-quote", WINDOWS, "shows 5\r\nmillion cells")
quoted("windows-line-end-only-in-the-text", WINDOWS, "shows 5\nmillion cells")
quoted("windows-line-end-inside-a-word", WINDOWS, "The measurement shows 5 million")
quoted("windows-line-end-behind-a-hyphen-hides-no-cut", WINDOWS, "surement shows 5 million")
quoted("windows-line-end-hides-no-scale-word", WINDOWS, "measurement shows 5")
quoted("windows-line-ends-and-a-page", WINDOWS, "The rate is 12 here.", {"hint": "page 3"})
quoted("windows-line-ends-and-a-span", WINDOWS, "The rate is 12",
       {"text_index": 0, "start": WINDOWS.index("The rate"), "end": len(WINDOWS)})
quoted("two-returns-in-front-of-a-line-feed", "It was mea-\r\r\nsured in 24 cells.", "was measured in 24 cells")
checked(
    "also-in-other-texts-in-other-forms",
    [source("s", PRINT.upper(), PRINT, "nothing", PRINT.replace(" ", "\n"), PRINT + "x", TEAM)],
    claim("x", quote("s", PRINT)),
)
quoted("sentence-cut-off-at-its-reach", "word " * 210 + "a quote of words " + "more " * 210, "a quote of words")


# ----------------------------------------------------------------------------- quotes that are not found whole

JUNE = "The total rose by 17.6 points in June."
quoted("not-found", JUNE, "the total sank by 17.6")
quoted("not-found-in-the-given-part", JUNE, "the total sank by 17.6", complete=False)
quoted("empty-source-that-is-incomplete", "", "any quote at all", complete=False)
quoted("blank", JUNE, " \u00ad\n")
checked("blank-and-source-unknown", [], claim("x", quote("", "")))
quoted("only-a-hyphen-and-a-line-break", "no dash here", "-\n")
quoted("cut-inside-a-number-at-the-start", JUNE, "7.6 points in June")
quoted("cut-before-a-decimal-point-at-the-start", JUNE, ".6 points in June")
quoted("cut-behind-a-decimal-point-at-the-end", JUNE, "The total rose by 17.")
quoted("cut-before-a-decimal-point-at-the-end", "It rose from 5 to 17.6 at noon.", "It rose from 5 to 17")
quoted("a-full-point-after-a-number-cuts-nothing", "The total rose by 17. Then more.", "The total rose by 17.")
quoted("cut-thousands-with-a-comma", "In all 1,300 visitors came by.", "300 visitors came by")
quoted("cut-minus-sign", "It fell to -4.5 degrees at night.", "4.5 degrees at night")
quoted("a-quote-that-starts-behind-the-dash-of-a-range", "On pages 12-24 there are words.", "24 there are words")
quoted("cut-thousands-with-an-apostrophe", "In all 1'300 visitors came by.", "300 visitors came by")
quoted("cut-apostrophe-group-behind-the-end", "The sum was 120’000 francs.", "The sum was 120")
INCOME = "Net income was -$3 million in the year, after $5 million in the one before. And -US$7 million here."
for slug, words in (
    ("cut-minus-in-front-of-a-currency-sign", "$3 million in the year"),
    ("cut-minus-and-currency-sign", "3 million in the year"),
    ("minus-and-currency-sign-kept", "-$3 million in the year"),
    ("amount-without-a-minus", "$5 million in the one"),
    ("cut-minus-in-front-of-currency-letters", "US$7 million here"),
    ("cut-minus-and-currency-letters", "$7 million here"),
    ("cut-minus-letters-and-currency-sign", "7 million here"),
    ("cut-minus-in-front-of-a-currency-only-after-normalizing", "$3 MILLION in the year"),
):
    quoted(slug, INCOME, words)
BLANKS = ("Net income was -€ 3 million in the year, after € 5 million in the one before. And -USD 7 million here, "
          "with USD 9 million there.")
for slug, words in (
    ("cut-minus-in-front-of-a-currency-sign-and-blank", "€ 3 million in the year"),
    ("cut-minus-currency-sign-and-blank", "3 million in the year"),
    ("minus-currency-sign-and-blank-kept", "-€ 3 million in the year"),
    ("currency-sign-and-blank-without-a-minus", "5 million in the one"),
    ("cut-minus-in-front-of-a-currency-code", "USD 7 million here"),
    ("cut-minus-and-currency-code", "7 million here"),
    ("cut-minus-and-currency-code-only-after-normalizing", "7 MILLION here"),
    ("currency-code-without-a-minus", "9 million there"),
):
    quoted(slug, BLANKS, words)
quoted("cut-minus-in-front-of-a-full-width-currency-sign", "The result was -＄12 million then.", "＄12 million then")
quoted("cut-minus-in-front-of-a-pound-code", "The result was -GBP 12 million then.", "GBP 12 million then")
stated("cut-full-width-minus-in-front-of-a-currency", "Result: －$12 million then.", "It was $12 million.",
       "$12 million then")
stated("cut-full-width-minus", "Result: －12 million then.", "It was 12 million.", "12 million then")
quoted("currency-letters-without-a-minus-cut-nothing", "It cost US$7 million then.", "$7 million then")
quoted("cut-minus-in-front-of-a-euro-sign", "The result was -€12 million then.", "€12 million then")
quoted("a-range-of-per-mille-values-may-be-cut", "Shares of 5‰-12‰ were found.", "12‰ were found")
quoted("cut-percent-sign", "The share was 12% in the first group.", "The share was 12")
quoted("cut-percent-word", "It rose by 5 pct in May.", "It rose by 5")
quoted("cut-scale-word", "The firm earned 3.5 million in May.", "The firm earned 3.5")
quoted("cut-russian-scale-word", "Доход вырос до 2,4 млн рублей.", "Доход вырос до 2,4")
# Raised digits are a power behind 10, behind one digit, behind a unit and behind a single letter. Elsewhere they are the
# mark of a footnote, which cuts no word and may belong to a number.
quoted("a-footnote-mark-behind-a-word-cuts-nothing", "We saw this in the US¹ and more.", "We saw this in the US")
quoted("a-footnote-mark-behind-a-year-may-belong-to-it", "Sales grew by a lot in 2023¹ and later.", "by a lot in 2023")
quoted("a-power-behind-one-digit-is-cut", "The area is the side, 3² of them.", "the side, 3")
quoted("a-power-behind-a-unit-word-cuts-the-word", "It covers all of 12 metres² of land.", "It covers all of 12 metres")
quoted("a-power-behind-a-single-letter-cuts-it", "The value of R² was high in it.", "The value of R")
quoted("a-footnote-mark-is-no-cut-after-normalizing", "We saw this in the US¹ and more.", "WE SAW this in the US")
quoted("a-footnote-mark-is-no-cut-behind-a-line-break-in-the-quote", "We found that it fell in May² and more.",
       "We found that it fell\nin May")
quoted("a-footnote-mark-is-no-cut-in-a-named-section", "# One\nWe saw this in the US¹ and more.\n# Two\nNothing.",
       "WE SAW this in the US", {"hint": "One"})
quoted("a-word-is-still-cut-in-front-of-a-footnote-mark", "We saw this in the US¹ and more.", "WE SAW this in the U")
quoted("a-power-is-still-a-cut-after-normalizing", "It covers all of 12 metres² of land.", "IT COVERS all of 12 metres")
quoted("a-power-of-ten-is-still-a-cut-after-normalizing", "It fell by a factor of 10³ in all.",
       "IT FELL by a factor of 10")
SALES_JA = "売上高は1兆2,300億円、来場者は3万5000人だった。"
quoted("a-japanese-number-of-two-units-kept-whole", SALES_JA, "来場者は3万5000人")
quoted("cut-behind-a-japanese-large-sign", SALES_JA, "売上高は1兆")
quoted("cut-in-front-of-the-rest-of-a-japanese-number", SALES_JA, "5000人だった")
quoted("cut-fraction", "It took about 3½ hours in all.", "It took about 3")
quoted("cut-raised-power", "It fell by a factor of 10^-3 in all.", "It fell by a factor of 10")
quoted("cut-superscript-power", "It fell by a factor of 10³ in all.", "It fell by a factor of 10")
# Normalizing turns the raised minus into a plain one, which alone cuts nothing.
quoted("raised-minus-power-hidden-by-normalizing", "It fell by a factor of 10⁻³ in all.", "It fell by a factor of 10")
quoted("cut-inside-a-word-at-the-start", "The method was inefficient in tests.", "efficient in tests")
quoted("cut-inside-a-word-at-the-end", "All of the bigger boxes came.", "All of the big")
quoted("cut-off-not", "They agree, and we can't be sure.", "They agree, and we can")
quoted("cut-before-a-combining-mark", "we met at the cafe\u0301 on Monday", "we met at the cafe")
quoted("a-combining-mark-that-ends-the-quote", "we met at the cafe\u0301 of the park", "we met at the cafe\u0301")
quoted("cut-word-in-a-script-with-blanks-and-marks", "दवा निष्प्रभावी है और सस्ती है", "प्रभावी है और सस्ती है")
quoted("cut-only-after-normalizing", "An inefficient drug of all the tested ones.", "EFFICIENT drug of all")
quoted("cut-in-an-incomplete-source", "One. An inefficient drug of all. Two.", "efficient drug of all", complete=False)

# What may belong to a number at an end of a quote.
quoted("may-cut-a-group-in-front", "Бюджет 4 500 рублей на год", "500 рублей на год")
quoted("may-cut-a-group-behind", "The sum was 120 000 francs.", "The sum was 120")
quoted("may-cut-groups-behind-two", "The sum was 1 120 000 francs.", "The sum was 1 120")
quoted("four-digits-behind-are-no-group", "The sum was 120 0000 francs.", "The sum was 120")
quoted("a-year-in-front-of-a-number-is-no-group", "We saw in 2005 100 words.", "We saw in 2005")
quoted("cut-short-scale-word", "The sum was 3.5 bn in May.", "The sum was 3.5")
quoted("may-cut-an-open-scale", "The sum was 3.5 tn in May.", "The sum was 3.5")
quoted("may-cut-a-unit-letter", "The wall is 2.4 m high.", "The wall is 2.4")
quoted("may-have-hidden-a-power-after-normalizing", "It fell by a factor of 10⁻³ in all.", "IT fell by a factor of 10")
quoted("no-power-hidden-without-a-raised-one", "It stands on page 10 there.", "It STANDS on page 10")
quoted("a-quote-that-ends-inside-a-range-after-normalizing", "It stands on the pages 10-30 there.",
       "It STANDS on the pages 10")

# A quote that ends inside a range, or starts inside one, may cut a number. With a word between the two numbers both have
# the same unit, or only the second one has any.
ROSE = "Sales rose by 5–10% in the whole year."
for slug, text, words in (
    ("may-cut-a-range-in-front", ROSE, "10% in the whole year"),
    ("may-cut-a-range-behind", ROSE, "Sales rose by 5"),
    ("may-cut-a-range-with-a-blank-around-the-dash", "Sales rose by 5 - 10% in the year.", "10% in the year"),
    ("may-cut-a-range-with-a-minus-sign-as-dash", "The range was 5−10 in all.", "10 in all"),
    ("may-cut-a-range-with-a-word-and-the-same-unit", "Sales rose by 5% to 10% in the year.", "10% in the year"),
    ("may-cut-a-range-of-money", "It grew from $5 million–$10 million then.", "It grew from $5 million"),
    ("may-cut-a-range-whose-second-number-has-the-unit", "It rose 5 to 10% in all.", "10% in all"),
    ("two-units-across-a-word-are-no-range", "Sales rose by 5% to 412 million.", "Sales rose by 5%"),
    ("may-cut-between-two-numbers", "It was between 5 and 10% of all.", "10% of all"),
    ("and-without-between-is-no-range", "It had 5 and 10% of all.", "10% of all"),
    ("may-cut-a-range-of-another-language", "Subieron de 5 a 10 puntos en todo.", "10 puntos en todo"),
    ("an-article-in-front-of-a-number-with-a-hyphen-is-no-range", "In 2005 a 42-percent cut was made.",
     "a 42-percent cut was made"),
    ("an-article-behind-a-year-is-no-range", "In 2005 a 42 percent cut was made.", "42 percent cut was made"),
    ("may-cut-a-range-of-two-years", "Subió de 2005 a 2010 en total.", "2010 en total"),
    ("may-cut-a-japanese-range", "参加者は5〜10人だったという。", "10人だったという"),
    ("may-cut-a-japanese-range-with-a-word", "気温は5から10度だったという。", "10度だったという"),
):
    quoted(slug, text, words)

def both(slug, text, words):
    """A quote as the text has it, and the same one with a blank more, which only a normalized form of the text holds."""
    quoted(slug, text, words)
    quoted(f"{slug}-normalized", text, words.replace(" ", "  ", 1))


# The number of a note stands glued to a word once the tags around it are gone. It cuts nothing, unlike digits that belong
# to a name, and the power of a unit.
for slug, text, words in (
    ("a-note-number-glued-to-a-word", "We found a decline in insects12 in all regions.", "a decline in insects"),
    ("two-note-numbers-glued-to-a-word", "Numbers were lower in cities1,2.", "Numbers were lower in cities"),
    ("a-note-number-glued-to-a-russian-word", "Там стало меньше насекомых12 в лесу.", "стало меньше насекомых"),
    ("a-raised-note-behind-a-long-word", "We used the default parameters¹² in it.", "used the default parameters"),
    ("a-plain-note-behind-a-word-that-ends-like-a-unit", "We used the default parameters12 in it.",
     "used the default parameters"),
    ("a-raised-note-behind-a-word-that-ends-like-a-unit", "We measured the trunk diameter³ of it.",
     "measured the trunk diameter"),
    ("a-note-behind-a-german-word-that-ends-like-a-unit", "Sie prüften alle Parameter¹ der Studie.",
     "Sie prüften alle Parameter"),
    ("a-note-behind-a-french-word-that-ends-like-a-unit", "On a vu tous les paramètres¹² ici.",
     "a vu tous les paramètres"),
    ("a-note-behind-a-russian-word-that-ends-like-a-unit", "Мы видели много параметров12 модели.",
     "видели много параметров"),
    ("a-note-too-large-for-a-power-behind-a-unit", "We walked for 12 miles¹² there.", "We walked for 12 miles"),
    ("a-note-behind-a-second-that-is-no-unit", "They were gone within a second² there.", "gone within a second"),
    ("cut-digit-that-belongs-to-a-short-name", "This is how the CO2 level rose.", "This is how the CO"),
    ("cut-number-with-a-point-behind-a-name", "We saw it in version1.5 of them.", "We saw it in version"),
    ("cut-four-digits-behind-a-name", "We used the sample1234 in it.", "We used the sample"),
    ("cut-plain-power-of-a-unit", "An area of 3 metres2 was used.", "An area of 3 metres"),
    ("cut-plain-power-of-a-spanish-unit", "Mide unos 5 centímetros2 en todo.", "Mide unos 5 centímetros"),
    ("cut-power-of-a-portuguese-unit", "São 5 quilômetros² de terra.", "São 5 quilômetros"),
    ("cut-plain-power-of-a-russian-unit", "Тут всего 5 километров2 земли.", "Тут всего 5 километров"),
    ("cut-power-of-a-second", "It fell at 9.8 metres per second² there.", "9.8 metres per second"),
    ("cut-plain-power-of-a-second", "It fell at 9.8 metres per second2 there.", "9.8 metres per second"),
    ("cut-power-of-a-german-second", "Es fiel mit 9,8 Metern pro Sekunde² herab.", "9,8 Metern pro Sekunde"),
    ("cut-negative-power-of-a-unit", "The forcing was 2.7 W m⁻² in all.", "forcing was 2.7 W m"),
    ("cut-negative-power-with-a-minus-sign", "The forcing was 2.7 W m\u22122 in all.", "forcing was 2.7 W m"),
    ("cut-negative-power-behind-a-caret", "It has 10 cm^-3 of them.", "It has 10 cm"),
    ("cut-power-of-a-letter-behind-a-caret", "The value of R^2 was high in it.", "The value of R"),
    ("a-note-behind-a-caret", "All of the insects^12 fell there.", "All of the insects"),
    ("a-note-in-brackets-behind-a-caret", "It has declined since 2019^[3]^ in all.", "It has declined since 2019"),
    ("a-note-behind-a-single-quotation-mark", "He named ‘the crisis of 1848’¹² in it.", "the crisis of 1848"),
    ("a-note-behind-a-decade", "It was so in the 1990s³ and later.", "It was so in the 1990s"),
    ("cut-charge-of-an-ion", "The levels of Ca²⁺ fell there.", "The levels of Ca"),
    # It also stands in front of a word. The mass of an isotope is none, and neither is the number that starts a name.
    ("a-raised-note-in-front-of-a-word", "¹Excludes people in care homes.", "Excludes people in care homes"),
    ("a-raised-note-in-front-of-a-word-inside-a-line", "Notes: ¹As of May they are out.", "As of May they are out"),
    ("a-raised-note-in-front-of-a-number", "¹2019 data are not final yet.", "2019 data are not final"),
    ("a-raised-note-in-front-of-an-article", "¹A total of 12 people came by.", "A total of 12 people"),
    ("a-raised-note-in-front-of-a-russian-letter", "¹В 2019 году их стало больше.", "В 2019 году их стало"),
    ("two-raised-digits-in-front-of-a-short-word", "¹²In 2019 there were more of them.", "In 2019 there were more"),
    ("a-plain-note-that-starts-a-text", "1Excludes people in care homes.", "Excludes people in care homes"),
    ("a-plain-note-that-starts-a-line", "Totals\n12Excludes people in care homes.", "Excludes people in care homes"),
    ("cut-number-that-starts-a-name", "3D printing is used in all of it.", "D printing is used"),
    ("cut-mass-of-carbon", "The ¹⁴C dating shows an age.", "C dating shows an age"),
    ("cut-mass-of-helium", "The ³He level shows an age.", "He level shows an age"),
):
    both(slug, text, words)

# Plain digits behind a year and its full stop may be the number of a note or the decimals of an amount. What stands around
# them tells which they are, and leaves a doubt where they seem to be a note.
SINCE = "The area has declined since 2019.13 However, more is known."
POWER_PLANTS = "The plants produce 1850.5 MW of power."
for slug, text, words in (
    ("may-cut-note-number-behind-a-year", SINCE, "has declined since 2019"),
    ("may-cut-note-number-behind-a-year-and-its-full-stop", SINCE, "has declined since 2019."),
    ("may-cut-note-number-behind-a-year-ends-the-text", "The area has declined since 2019.13", "has declined since 2019"),
    ("may-cut-note-number-behind-a-year-ends-a-paragraph", "It declined since 2019.13\n\nmore than ever.",
     "It declined since 2019"),
    ("may-cut-note-number-in-front-of-a-heading", "It declined since 2019.13\n## Results", "It declined since 2019"),
    ("may-cut-note-number-in-front-of-a-quotation-mark", "It declined since 2019.13 “We need more,” he said.",
     "It declined since 2019"),
    ("may-cut-note-number-behind-an-early-year", "They were free in 1776.13 However, the war went on.",
     "They were free in 1776"),
    ("may-cut-note-number-behind-a-date", "It fell until the 5.10.2019.13 More is known.", "until the 5.10.2019"),
    ("may-cut-note-number-behind-a-date-and-its-full-stop", "It fell until the 5.10.2019.13 More is known.",
     "until the 5.10.2019."),
    ("may-cut-note-number-behind-a-russian-year", "Число падает с 2019.13 Однако известно больше.", "Число падает с 2019"),
    ("cut-amount-in-front-of-a-small-letter", "It costs us 1999.95 euros in all.", "It costs us 1999"),
    ("cut-amount-with-its-full-stop", "It costs us 1999.95 euros in all.", "It costs us 1999."),
    ("cut-amount-in-front-of-a-scale-word", "Output reached 1850.5 Million tonnes.", "Output reached 1850"),
    ("cut-amount-in-front-of-a-currency-code", "It costs us 1999.95 EUR in all.", "It costs us 1999"),
    ("cut-amount-in-front-of-a-currency", "The mean fee was 1850.50 Euro there.", "The mean fee was 1850"),
    ("cut-amount-in-front-of-a-currency-and-its-country", "The mean fee was 1850.50 US dollars there.",
     "The mean fee was 1850"),
    ("cut-amount-in-front-of-a-unit-with-capitals", POWER_PLANTS, "The plants produce 1850"),
    ("cut-amount-with-its-full-stop-in-front-of-a-unit", POWER_PLANTS, "The plants produce 1850."),
    ("cut-amount-behind-a-currency-sign", "It costs us $2019.13 In all it is more.", "It costs us $2019"),
    ("cut-amount-behind-a-currency-code", "The mean fee was EUR 1999.95\nPayment is due.", "mean fee was EUR 1999"),
    ("cut-amount-behind-an-abbreviated-currency", "The mean fee is Fr. 1850.50 For all of it.",
     "The mean fee is Fr. 1850"),
    ("cut-amount-behind-a-colon", "The fee in all: 1999.95\nIt is due.", "The fee in all: 1999"),
    ("cut-amount-alone-in-its-line", "The fee in all\n1999.95\nIt is due.", "The fee in all\n1999"),
    ("cut-amount-with-a-tolerance", "The hill is 1850.5 ± 3 high.", "The hill is 1850"),
    ("cut-amount-with-its-error-in-brackets", "The methane rose to 1922.5 [±3.3] ppb.", "The methane rose to 1922"),
    ("cut-amount-in-front-of-a-bracket", "The intake was 1850.5 (SD 320.4) kcal.", "The intake was 1850"),
    ("cut-amount-in-front-of-another-one", "The two of them are 1850.5 1900.2 in all.", "The two of them are 1850"),
    ("cut-amount-in-a-script-without-capitals", "यह सब 1850.5 रुपये का है।", "यह सब 1850"),
):
    both(slug, text, words)

# A hyphen joins what stands on both sides of it to one word. A dash does not.
COVID = "In May the COVID-19 deaths fell."
RISK = "They took the risk—smokers had a lower risk."
for slug, text, words in (
    ("cut-behind-the-hyphen-of-a-word", "All non-smokers had a lower risk.", "smokers had a lower risk"),
    ("cut-behind-the-typographic-hyphen-of-a-word", "All non\u2010smokers had a lower risk.", "smokers had a lower risk"),
    ("cut-behind-the-fixed-hyphen-of-a-word", "All non\u2011smokers had a lower risk.", "smokers had a lower risk"),
    ("cut-behind-the-hyphen-of-a-russian-word", "Кто-то из больных умер в мае.", "то из больных умер"),
    ("cut-in-front-of-the-hyphen-of-a-word", "It is the well-known one of them.", "It is the well"),
    ("cut-number-behind-the-hyphen-of-a-name", COVID, "19 deaths fell"),
    ("cut-in-front-of-the-hyphen-of-a-name", COVID, "In May the COVID"),
    ("cut-behind-the-hyphen-that-a-quote-ends-with", COVID, "In May the COVID-"),
    ("cut-number-in-front-of-a-hyphen-and-a-word", "They follow a 5-year plan there.", "They follow a 5"),
    ("an-em-dash-in-front-of-a-word", RISK, "smokers had a lower risk"),
    ("an-em-dash-behind-a-word", RISK, "They took the risk"),
    ("an-en-dash-between-two-words", "They took the risk–smokers had a lower risk.", "smokers had a lower risk"),
    ("two-hyphens-between-two-words", "They took the risk--smokers had a lower risk.", "smokers had a lower risk"),
    ("cut-behind-the-en-dash-of-a-prefix", "It is a non–small cell lung cancer.", "small cell lung cancer"),
    ("cut-behind-the-en-dash-of-a-prefix-and-a-name", "The pre–COVID-19 levels were lower.", "COVID-19 levels were lower"),
    ("cut-word-behind-a-hyphen-that-ends-a-line", "All non-\nsmokers had a lower risk.", "smokers had a lower risk"),
    ("cut-number-behind-a-hyphen-that-ends-a-line", "In May the COVID-\n19 deaths fell.", "19 deaths fell"),
    ("a-dash-that-ends-a-line", "They took the risk—\nsmokers had a lower risk.", "smokers had a lower risk"),
    # A soft hyphen inside a word is no end of the word.
    ("cut-behind-a-soft-hyphen", "The drug was in\u00adeffective in mice.", "effective in mice"),
    ("cut-in-front-of-a-soft-hyphen", "The drug was in\u00adeffective in mice.", "The drug was in"),
):
    both(slug, text, words)
# This one stands for a word that comes later.
quoted("a-hyphen-in-front-of-a-blank", "Die Ein- und Ausfuhr sank im Mai.", "Die Ein- und Ausfuhr")
both("a-hyphen-in-front-of-and", "Die Ein-\nund Ausfuhr sank im Mai.", "und Ausfuhr sank im Mai")

# A percent or scale word belongs to its number, also with a note behind it and with the end of a line in it.
for slug, text, words in (
    ("cut-scale-word-with-a-raised-note", "The plan cost 5 million¹ in May.", "The plan cost 5"),
    ("cut-scale-word-with-a-plain-note", "The plan cost 5 million12 in May.", "The plan cost 5"),
    ("cut-percent-word-with-a-raised-note", "The prices rose by 5 percent¹ in May.", "The prices rose by 5"),
    ("cut-percent-word-of-two-lines", "The prices rose by 5 per\ncent in May.", "The prices rose by 5"),
    ("cut-percent-word-on-the-next-line", "The prices rose by 5 \npercent in May.", "The prices rose by 5"),
    ("a-scale-word-without-its-note", "The plan cost 5 million¹ in May.", "The plan cost 5 million"),
):
    both(slug, text, words)
quoted("a-capital-word-behind-an-empty-line-is-no-scale-word", "It was in 2005\n\nMillion is the name of a town.",
       "It was in 2005")

# So does a sign directly in front of it, of its currency or of its decimal point, and a plus sign behind it.
for name, sign in (("less-than", "<"), ("more-than", ">"), ("at-most", "≤"), ("at-least", "≥"), ("about", "≈"),
                   ("tilde", "~"), ("plus-minus", "±"), ("caret", "^"), ("less-than-or-equal", "<=")):
    both(f"cut-sign-in-front-{name}", f"It was seen in {sign}1% of patients.", "1% of patients")
NIGHT = "5 degrees at night"
for slug, text, words in (
    ("cut-raised-minus", "It was \u207b5 degrees at night.", NIGHT),
    ("cut-typographic-hyphen-as-a-minus", "It was \u20105 degrees at night.", NIGHT),
    ("cut-fixed-hyphen-as-a-minus", "It was \u20115 degrees at night.", NIGHT),
    ("cut-minus-behind-an-opening-quotation-mark", 'He wrote "-5 degrees at night" down.', NIGHT),
    ("cut-minus-in-front-of-a-leading-point", "We found r = −.45, p < .001.", ".45, p < .001"),
    ("cut-minus-currency-sign-and-leading-point", "The value fell by -$.45 in May.", ".45 in May"),
    ("cut-minus-behind-a-currency-sign", "It cost $-5 million in May.", "5 million in May"),
    ("cut-less-than-in-front-of-a-leading-point", "We found p <.05 in all tests.", ".05 in all tests"),
    ("cut-tilde-in-front-of-a-currency-sign", "It cost about ~$5 in all of May.", "$5 in all of May"),
    ("cut-tilde-and-currency-sign", "It cost about ~$5 in all of May.", "5 in all of May"),
    ("cut-percent-sign-in-front", "Enflasyon %12,5 olarak durdu.", "12,5 olarak durdu"),
    ("cut-minus-behind-an-abbreviation", "The min.-20 °C of the night was low.", "20 °C of the night"),
    ("cut-arabic-percent-sign", "The share was 5٪ in May of it.", "The share was 5"),
    ("cut-plus-sign-behind-a-number", "People aged 65+ were asked.", "People aged 65"),
    ("an-arrow-in-front-of-a-number", "They wrote ->5 people came in all.", "5 people came in all"),
    ("marks-of-struck-out-text-around-a-number", "They wrote ~~5 people~~ in all.", "5 people"),
    ("a-tag-in-front-of-a-number", "They wrote <b>5 people</b> in all.", "5 people"),
    # What stands in front of a dash decides whether it is a minus sign.
    ("a-range-behind-a-quotation-mark", 'In all "5"-10 people came by.', "10 people came by"),
    ("a-range-behind-bold-marks", "In all **5**–10 people came by.", "10 people came by"),
    ("an-em-dash-in-front-of-a-number", "El pueblo —12 kilómetros al norte— es bello.", "12 kilómetros al norte"),
    ("two-hyphens-in-front-of-a-number", "It is a town--5 miles from the coast.", "5 miles from the coast"),
    ("cut-minus-behind-a-hyphen", "Growth was --3.1% in all of May.", "3.1% in all of May"),
    ("cut-minus-behind-the-dash-of-a-range", "The odds fell (95% CI \u22120.52\u2013-0.11) in it.", "0.11) in it"),
    ("cut-in-a-range-with-two-hyphens", "It was about 5--10% of all of them.", "10% of all of them"),
    ("may-cut-in-front-of-two-hyphens", "It was about 5--10% of all of them.", "It was about 5"),
    ("cut-minus-behind-two-hyphens", "The odds fell (95% CI -0.52--0.11) in it.", "0.11) in it"),
    ("cut-minus-behind-three-hyphens", "The odds fell (95% CI -0.52---0.11) in it.", "0.11) in it"),
    ("may-cut-in-front-of-three-hyphens", "The change was -0.52---0.11 in it.", "The change was -0.52"),
    ("cut-minus-behind-a-percent-sign-and-hyphens", "The odds fell (95% CI -5.2%---1.1%) in it.", "1.1%) in it"),
    ("cut-minus-behind-a-degree-sign-and-hyphens", "It was kept at -20°C--80°C in it.", "80°C in it"),
    ("cut-power-behind-a-power-and-hyphens", "It had 10²--10³ cells in it.", "10³ cells in it"),
    ("a-line-of-hyphens-in-front-of-a-number", "It was so\n-----\n5 people died there.", "5 people died there"),
    ("cut-factor-in-front-of-a-bullet-sign", "We counted 1.2 ∙ 10⁶ cells in it.", "We counted 1.2"),
    ("cut-power-behind-a-bullet-sign", "We counted 1.2 ∙ 10⁶ cells in it.", "10⁶ cells in it"),
    ("cut-raised-digits-behind-a-quotation-mark", "The ‘¹⁴C dating’ shows an age.", "C dating"),
    ("cut-raised-digits-and-hyphen-behind-a-quotation-mark", "The ‘¹⁴-C dating’ shows an age.",
     "C dating"),
    ("cut-in-front-of-a-raised-digit-inside-a-name", "The 5-HT²A receptor was blocked.", "The 5-HT"),
    ("cut-behind-a-raised-digit-inside-a-name", "The 5-HT²A receptor was blocked.", "A receptor was blocked"),
    # A point in front of a digit belongs to the number, unless it ends what stands in front of it.
    ("cut-behind-a-leading-point", "The rate rose .5 percent in May.", "5 percent in May"),
    ("a-full-stop-behind-a-bracket", "More is known (see Table 2).15 patients died.", "15 patients died"),
    ("a-full-stop-behind-a-percent-sign", "It rose by 5%.15 patients died.", "15 patients died"),
    ("a-full-stop-behind-a-quotation-mark", "He called it “safe”.15 patients died in May.", "15 patients died"),
    # Between two digits these are decimal or thousands signs, too. A Japanese dot can also part a list.
    ("cut-behind-a-middle-dot", "Mortality fell by 2·4% in 2019.", "4% in 2019"),
    ("cut-in-front-of-a-middle-dot", "Mortality fell by 2·4% in 2019.", "Mortality fell by 2"),
    ("cut-behind-a-dot-operator", "Mortality fell by 2\u22194% in 2019.", "4% in 2019"),
    ("cut-behind-a-full-width-full-stop", "The price rose by 2．4% in 2019.", "4% in 2019"),
    ("cut-behind-a-full-width-comma", "In all 1，200 patients took part.", "200 patients took part"),
    ("cut-behind-an-arabic-decimal-sign", "In all ۲٫۴ degrees were seen.", "۴ degrees were seen"),
    ("cut-behind-an-arabic-thousands-sign", "In all ١٬٢٠٠ patients came.", "٢٠٠ patients came"),
    ("cut-behind-an-apostrophe-as-decimal-sign", "El paro subió un 2'4% en mayo.", "4% en mayo"),
    ("may-cut-behind-a-japanese-dot", "The price rose by 2・4% in 2019.", "4% in 2019"),
):
    both(slug, text, words)

# Between two numbers with units of one kind, or two days, a hyphen or dash is that of a range, and so is a word. A quote
# with one side of the range is a doubt.
for name, first, between, second in (
    ("units", "5 mg", "-", "10 mg"),
    ("units-of-one-kind", "90 min", "–", "2 h"),
    ("units-with-slashes", "5 mg/kg/day", "-", "10 mg/kg/day"),
    ("units-that-go-on", "5 mg", "-", "10 mg/kg"),
    ("units-like-a-scale", "5 m/s", "-", "10 m/s"),
    ("units-in-the-next-line", "5\nmg", "-", "10\nmg"),
    ("a-line-end", "5 mg", "-\n", "10 mg"),
    ("blanks-around-the-dash", "5 mg", " – ", "10 mg"),
    ("a-word-between", "5 mg", " to ", "10 mg"),
    ("units-in-capitals", "5 GB", "-", "10 TB"),
    ("a-colon-in-front", "group 2:5 mg", "-", "10 mg"),
    ("degree-signs", "5°", "–", "10°C"),
    ("currency-signs", "5€", "–", "10€"),
    ("currency-signs-and-blanks", "5 €", "–", "10 €"),
    ("currency-words", "5 euros", "-", "10 euros"),
    ("singular-and-plural", "1 pill", "-", "2 pills"),
    ("counted-things", "5 people", "-", "10 people"),
    ("clock-times", "9am", "-", "5pm"),
    ("clock-times-with-points", "9 a.m.", "–", "5 p.m."),
    ("clock-times-with-minutes", "9:00am", "-", "5:30pm"),
    ("ordinals", "5.", "–", "10. Mai"),
    ("days", "28 Dec.", "–", "5 Jan."),
    ("days-behind-months", "Jan 28", "-", "Feb 5"),
    ("days-with-years", "Dec 28, 2019", "-", "Jan 5, 2020"),
    ("days-with-ordinals", "28th Dec", "-", "5th Jan"),
    ("one-unit-only", "3", "- ", "5 years"),
):
    both(f"start-of-a-range-with-{name}", f"It is said that {first}{between}{second} were seen.", f"It is said that {first}")
    both(f"end-of-a-range-with-{name}", f"They say {first}{between}{second} were seen there.", f"{second} were seen there")
DOSES = "They took 5 mg-10 mg of it each day."
both("both-sides-of-a-range-with-units", DOSES, "They took 5 mg-10 mg of it")
both("first-side-of-a-range-with-its-dash", DOSES, "They took 5 mg-")
both("second-side-of-a-range-with-its-dash", DOSES, "-10 mg of it each day")
# These are none: a minus sign, a name, a power of minus one, units of two kinds, two statements and the items of a list.
LOSSES = "Mean change: -5.2 kg -3.4 kg in the arms."
for slug, text, words in (
    ("cut-minus-behind-a-unit-and-a-blank", LOSSES, "3.4 kg in the arms"),
    ("a-negative-number-with-its-sign-behind-a-unit", LOSSES, "-3.4 kg in the arms"),
    ("cut-minus-of-the-next-line", "It was so in all of 2019\n-3.4 kg in the arms.", "3.4 kg in the arms"),
    ("cut-name-behind-the-same-name", "Of COVID-19 COVID-19 deaths are a part.", "19 deaths are a part"),
    ("cut-power-of-minus-one", "The absorptivity was 5000 M-1 cm-1 at 280 nm.", "The absorptivity was 5000 M"),
    ("cut-between-two-things-that-are-not-alike", "The Model 3 car-5 cards bundle is new.", "The Model 3 car"),
    ("cut-day-of-a-date-with-hyphens", "It is said that 28-Feb-2024 was cold.", "It is said that 28"),
    ("two-hyphens-behind-a-unit", "They took 5 mg--10 mg of it.", "10 mg of it"),
    ("two-statements-with-a-dash", "We asked 12 people – 5 people refused.", "We asked 12 people"),
    ("a-range-beside-a-step-and-an-amount", "They took 5 mg-10 mg of it, in step 5.-10 mg.", "10 mg of it"),
    ("a-step-and-a-dash-in-front-of-an-amount", "It is written in step 5. – 10 mg of it.", "10 mg of it"),
    ("items-of-a-list-with-units", "- They lost 5 kg\n- 3 kg came back\n", "3 kg came back"),
):
    both(slug, text, words)

# A number and what it is multiplied with are one number, and so are a number and its power. A dot between two numbers is a
# product only in front of a power of ten.
TILES = "We used tiles of 3 × 4 cm in it."
CELLS = "We counted 1.2 × 10⁶ cells in it."
FEW = "We counted 1.2 × 10\u22126 of them in it."
for slug, text, words in (
    ("cut-in-front-of-a-power-of-ten", CELLS, "We counted 1.2"),
    ("cut-behind-the-factor-of-a-power-of-ten", CELLS, "10⁶ cells in it"),
    ("a-number-with-its-power-of-ten", CELLS, "counted 1.2 × 10⁶ cells"),
    ("cut-in-front-of-a-letter-and-a-power-of-ten", "We counted 1.2 x 10^6 cells in it.", "We counted 1.2"),
    ("cut-in-front-of-a-dot-and-a-power-of-ten", "We counted 1.2·10⁶ cells in it.", "We counted 1.2"),
    ("cut-in-front-of-asterisks-and-a-power-of-ten", "We counted 1.2*10**6 cells in it.", "We counted 1.2"),
    ("cut-in-front-of-a-flat-power-of-ten", FEW, "We counted 1.2"),
    ("cut-behind-the-factor-of-a-flat-power-of-ten", FEW, "10\u22126 of them"),
    ("cut-in-front-of-a-power-of-ten-behind-a-bracket", "We saw (1.2 ± 0.3) × 10⁶ cells in it.", "We saw (1.2 ± 0.3)"),
    ("cut-in-front-of-a-factor", TILES, "We used tiles of 3"),
    ("cut-behind-a-factor", TILES, "4 cm in it"),
    ("cut-in-front-of-a-power-that-lost-its-sign", "We counted 1.2 × 106 cells in it.", "We counted 1.2"),
    ("cut-in-front-of-a-formula-sign", "We counted 1.2 \\times 10^6 cells in it.", "We counted 1.2"),
    ("cut-in-front-of-a-russian-letter-as-sign", "Всего было 1,2 х 10¹² клеток.", "Всего было 1,2"),
    ("a-dot-that-parts-two-things", "It was 28 December 2026 · 12 minutes to read", "It was 28 December 2026"),
    ("cut-behind-a-caret", "The hole has 10^6 solar masses.", "6 solar masses"),
    ("cut-in-front-of-two-asterisks", "The hole has 10**6 solar masses.", "The hole has 10"),
    ("cut-in-front-of-a-letter-as-power", "There are 2^n of them in all.", "There are 2"),
):
    both(slug, text, words)

# A quote with a plain digit where the text has a raised or lowered one says another number: 10⁶ is not 106. That holds in
# both directions beside a digit and behind the point of a number, and not beside letters or behind a year.
POWER = "There were 10⁶ cells in it."
MOLAR = "A dose of 10⁻⁶ M was used."
AGE = "The mean age was 45.¹³ However, more is known."
for slug, text, words in (
    ("a-power-quoted-as-it-is", POWER, "10⁶ cells in it"),
    ("a-power-retyped-with-plain-digits", POWER, "106 cells in it"),
    ("a-plain-number-quoted-as-a-power", "There were 106 cells in it.", "10⁶ cells in it"),
    ("a-raised-minus-quoted-as-it-is", MOLAR, "a dose of 10⁻⁶ M"),
    ("a-raised-minus-retyped", MOLAR, "10\u22126 M was used"),
    ("a-minus-quoted-as-a-raised-one", "A dose of 10\u22126 M was used.", "10⁻⁶ M was used"),
    ("a-raised-digit-in-front-of-a-number-retyped", "There were ¹12 people in all.", "112 people in all"),
    ("a-lowered-digit-in-front-of-a-number-retyped", "The log₁₀2 of it is small.", "log102 of it is"),
    ("a-lowered-digit-behind-a-number-retyped", "It is given in base 101₂ here.", "given in base 1012"),
    ("cut-lowered-digit-behind-a-number", "It is given in base 101₂ here.", "given in base 101"),
    ("a-lowered-digit-behind-letters-retyped", "The CO₂ level rose in May.", "CO2 level rose in May"),
    ("lowered-digits-with-a-point-retyped", "The PM₂.₅ level rose in May.", "PM2.5 level rose in May"),
    ("plain-digits-with-a-point-quoted-as-lowered-ones", "The PM2.5 level rose in May.", "PM₂.₅ level rose in May"),
    ("a-note-behind-a-word-retyped", "All insects¹² fell there.", "insects12 fell there"),
    ("a-note-behind-a-year-and-its-full-stop-retyped", "It declined since 2019.¹³ However, more is known.",
     "declined since 2019.13 However"),
    ("a-note-behind-a-year-retyped", "Cases rose in 2019¹³ and after.", "rose in 201913 and"),
    ("a-note-behind-a-number-and-its-full-stop-retyped", AGE, "mean age was 45.13"),
    ("a-note-behind-a-number-retyped-with-the-next-word", AGE, "mean age was 45.13 However"),
    ("a-note-behind-a-number-and-a-comma-retyped", "The mean age was 45,¹³ which is low.", "mean age was 45,13"),
    ("a-decimal-quoted-as-a-note", "The mean age was 45.13 However, more is known.", "mean age was 45.¹³"),
    ("a-note-behind-an-amount-retyped", "The fee was $2019.¹³ However, more is known.", "The fee was $2019.13"),
    ("a-number-in-front-of-its-full-stop-and-a-note", AGE, "mean age was 45"),
    ("a-number-and-its-full-stop-in-front-of-a-note", AGE, "mean age was 45."),
    ("a-number-with-its-full-stop-and-its-note", AGE, "mean age was 45.¹³"),
    ("cut-inside-a-note", AGE, "mean age was 45.¹"),
    ("a-power-at-another-place-of-the-quote", "It was 106 and 10⁶ there.", "10⁶ and 106 there"),
    ("a-power-retyped-beside-the-plain-number", "There were 10⁶ cells. Later there were 106 cells.",
     "there were 106 cells"),
    ("a-note-and-a-stop-in-front-of-another", "The authors¹² saw that it rose in 2019¹³ and after.",
     "The authors¹² saw that it rose in 2019"),
    ("a-retyped-note-and-a-stop-in-front-of-another", "The authors¹² saw that it rose in 2019¹³ and after.",
     "The authors12 saw that it rose in 2019"),
):
    both(slug, text, words)

# Two dashes that each end a line, and a word that goes on in the next one.
quoted("dashes-that-end-lines-hide-no-cut", "—\n–\n\nIt was mea-\nsured in a2 people here.", "measured in a")
quoted("a-dash-that-ends-a-line-hides-no-note", "—\n\nIt was mea-\nsured in insects12 here.", "measured in insects")

# Quotes of too few words.
quoted("short", TEAM, "Two teams")
quoted("short-number", TEAM, "48")
quoted("short-but-a-whole-line", "a list\nTotal:  95.5\nand more", "Total: 95.5")
quoted("short-but-a-whole-line-with-a-full-stop", "a list\nTotal 95.\nand more", "Total 95")
quoted("short-but-a-whole-sentence", "That is all. Yes, we can! It is.", "Yes, we can!")
quoted("short-chinese", "数数数", "数数")
quoted("long-enough-chinese", "温度在五月上升了很多。然后下降。", "温度在五月上升了很多")
quoted("three-words-of-twelve-characters", "We saw big cats run.", "saw big cats")
quoted("three-words-of-eleven-characters", "We all ran far off.", "all ran far")
quoted("two-words-of-twelve-characters", "We saw orange boats today.", "orange boats")

# Words beside a quote that may reverse it: first in front of it.
GLUE = "the glue holds in heavy rain"
quoted("follows-a-negation", f"There is no sign that {GLUE}.", GLUE)
quoted("follows-a-contracted-negation", f"It doesn't follow that {GLUE}.", GLUE)
quoted("follows-a-negating-verb", f"The report rules out that {GLUE}.", GLUE)
quoted("follows-a-russian-negation", "Нет доказательств, что клей держится под дождём.", "клей держится под дождём")
quoted("negation-ended-by-but", f"It is not true, but {GLUE}.", GLUE)
quoted("negation-ended-by-a-semicolon", f"It is not true; {GLUE}.", GLUE)
quoted("negation-in-the-sentence-before", f"There is no tape. Later {GLUE}.", GLUE)
quoted("negation-eight-words-before", f"It is not a b c d e f g h {GLUE}.", GLUE)
quoted("negation-nine-words-before", f"It is not a b c d e f g h i {GLUE}.", GLUE)
quoted("negation-ended-by-a-dash", f"The tape is not new — {GLUE}.", GLUE)
quoted("negation-ended-by-a-german-but", f"Es ist nicht neu, aber {GLUE}.", GLUE)
quoted("negation-in-brackets-is-of-what-stands-there", "The valve (without a seal) held the pressure well.",
       "held the pressure well")
quoted("follows-a-verdict", f"It is a myth that {GLUE}.", GLUE)
quoted("follows-a-german-negation", "Es wurde nie gezeigt, dass die Pumpe gut hilft.", "dass die Pumpe gut hilft")
quoted("follows-a-french-negation-with-an-apostrophe", "Les essais n'ont montré que la pompe aide beaucoup.",
       "la pompe aide beaucoup")
quoted("follows-a-french-verdict", "Il est faux que la pompe aide beaucoup.", "la pompe aide beaucoup")
quoted("follows-a-spanish-negation", "No hay pruebas de que la bomba ayude mucho.", "que la bomba ayude mucho")
quoted("a-number-sign-is-no-negation", "See room No. 5 where the pump runs all day.", "where the pump runs all day")
quoted("false-positives-are-no-negation", "Fewer false positives were seen in the May test.", "were seen in the May test")
quoted("a-false-positive-behind-a-quote-is-no-negation", "The test gave 5 false positives in May.", "The test gave 5")
quoted("a-false-alarm-behind-a-quote-is-no-negation", "The scanner raised 5 false alarms in May.", "The scanner raised 5")
quoted("a-german-false-positive-behind-a-quote-is-no-negation", "Die Prüfung ergab 5 falsch-positive Werte im Mai.",
       "Die Prüfung ergab 5")
quoted("a-spanish-however-is-no-negation", "Sin embargo la bomba ayuda mucho hoy.", "la bomba ayuda mucho hoy")

# Then right behind it: the denial of its verb, or a verdict on it.
SAVES = "The pump saves power"


def behind(slug, text, words=SAVES):
    quoted(slug, text, words)


behind("stops-before-a-denial", "The pump saves power was not shown in the test.")
behind("stops-before-a-contracted-denial", "The pump saves power, it isn't proven.")
behind("stops-before-a-verdict", "The pump saves power is false.")
behind("stops-before-a-denial-between-commas", "The pump saves power, never tested before.")
behind("a-contrast-behind-a-comma-denies-nothing", "The pump saves power, not water.")
behind("a-denial-of-the-next-statement", "The pump saves power and the valve does not.")
behind("a-denial-in-the-next-sentence", "The pump saves power. The valve does not.")
behind("a-denial-in-brackets-behind-the-quote", "The pump saves power (which is not new).")
behind("a-denial-behind-a-semicolon", "The pump saves power; it does not need water.")
behind("a-thing-without-another-denies-nothing", "The pump saves power without a fan.")
behind("a-denial-three-words-behind", "The pump saves power as we had not seen.")
behind("a-denial-four-words-behind", "The pump saves power as we had really not seen.")
behind("a-german-denial-six-words-behind", "Der Preis wird im Jahr 2025 nach dem Plan nicht steigen.", "Der Preis wird")
behind("a-german-denial-seven-words-behind", "Der Preis wird im Mai 2025 nach dem neuen Plan nicht steigen.",
       "Der Preis wird")
behind("a-german-denial-behind-a-comma-belongs-to-the-next-statement",
       "Der Eintritt ist frei, eine Anmeldung ist nicht nötig.", "Der Eintritt ist frei")
behind("stops-before-a-french-verdict", "L'idée que la pompe aide est fausse.", "que la pompe aide")
behind("stops-before-a-spanish-verdict", "La idea de que la bomba ayuda es falsa.", "que la bomba ayuda")
behind("stops-before-a-russian-verdict", "То, что насос помогает, неверно.", "что насос помогает")
behind("stops-before-a-japanese-denial", "ポンプが故障したことは確認されていない。", "ポンプが故障したことは確認されてい")
behind("no-japanese-denial-behind-the-quote", "ポンプが故障したことは確認されていた。", "ポンプが故障したことは確認されてい")
behind("a-denial-behind-a-quote-that-stands-twice", "The pump saves power was not shown. The pump saves power was not shown.")

# A quote that stands more than once.
quoted("ambiguous", "The rate is 12. The rate is 12. Then more.", "The rate is 12")
quoted("ambiguous-and-short", "It holds. No proof that it works. So it works here.", "it works")

# Many places where the quote is only a part of something longer, before or without a whole one.
for slug, cut, rest, words in (
    ("digit-behind-many-cut-places", "x1 ", "total 1 item", "1"),
    ("number-behind-many-decimals", "12.5 ", "then 12 is it", "12"),
    ("number-behind-many-signs-and-units", "12% -12 (−12) 12 million 12,5 5.12 1'120 ", "then 12 is it", "12"),
    ("thousands-behind-many-cut-places", "1'300 ", "then 300 is it", "300"),
    ("word-behind-many-cut-places", "can't scan ", "be. So it can be", "can"),
    ("number-and-point-behind-many-decimals", "12.5 ", "it is 12. Then", "12."),
    ("point-and-number-behind-many-decimals", "2.5 ", "it is .5 of it", ".5"),
    ("point-behind-many-decimals", "1.5 ", "it is. So", "."),
    ("letter-behind-many-accented-ones", "e\u0301 ", "then e is it", "e"),
    ("mark-that-stands-nowhere-inside-a-text", "a\u0301 ", "a \u0301 alone", "\u0301"),
    ("digit-behind-many-amounts-with-a-minus", "-$12 -US$12 -A$12 -NZ$12 -HK$12 -€12 ", "then 12 is it", "12"),
    ("dollar-amount-behind-many-with-a-minus", "-$12 -US$12 -HK$12 -S$12 -C$12 ", "then $12 was paid", "$12"),
    ("word-with-a-footnote-mark-behind-many-longer-words", "fellow ", "it fell¹ then", "fell"),
    ("unit-with-a-power-behind-many-longer-words", "kms ", "of 12 km² there", "km"),
    ("euro-amount-behind-many-with-a-minus", "-€12 ", "then €12 was paid", "€12"),
    ("number-behind-many-that-start-behind-a-large-sign", "3万5000人、", "あと5000人が残った。", "5000"),
    ("number-ending-in-a-large-sign-behind-many-that-go-on", "3万5000人、", "あと3万 が残った。", "3万"),
    ("large-sign-behind-many-inside-numbers", "3万5000人、", "万が一の話。", "万"),
    ("digit-behind-many-amounts-with-a-minus-and-a-blank", "-€ 12 -US$ 12 -USD 12 -CHF\u00a012 -NZ$\u202f12 ",
     "then 12 is it", "12"),
    ("code-amount-behind-many-with-a-minus", "-USD 12 ", "then USD 12 was paid", "USD 12"),
    ("word-with-a-note-number-behind-many-longer-words", "insects ", "all insect12 fell", "insect"),
    ("word-with-a-note-number-behind-many-names", "insects12a ", "all insects12 fell", "insects"),
    ("year-with-a-note-number-behind-many-amounts", "in 2019.5 km ", "in 2019.13 However", "in 2019"),
    ("year-with-a-note-number-behind-many-amounts-normalized", "in 2019.5 km ", "in 2019.13 However", "IN 2019"),
    ("year-and-full-stop-with-a-note-number-behind-many-amounts", "2019.5 km, ", "since 2019.13 However", "2019."),
    ("number-behind-many-with-a-leading-point", ".5 percent, ", "then 5 percent", "5 percent"),
    ("point-and-number-behind-many-with-a-minus", "−.45 or ", "then .45 is it", ".45"),
    ("number-behind-many-with-a-sign", "<1% ~1% ≥1% ", "then 1% is it", "1%"),
    ("number-behind-many-with-a-middle-dot", "2·4 ", "then 4 is it", "4"),
    ("word-behind-many-hyphens", "non-smokers ", "the smokers", "smokers"),
    ("word-in-front-of-a-dash-behind-many-hyphens", "risk-takers ", "the risk—takers", "risk"),
    ("word-before-a-dash-behind-many-hyphens-normalized", "risk-takers ", "the risk—takers", "RISK"),
    ("word-behind-many-soft-hyphens", "in\u00adeffective ", "an effective drug", "effective"),
    ("word-in-front-of-many-soft-hyphens", "in\u00adeffective ", "it is in it", "in"),
    ("number-behind-many-with-a-power-of-ten", "1.2 × 10⁶ ", "then 1.2 is it", "1.2"),
    ("power-behind-many-with-a-factor", "1.2 × 10⁶ ", "then 10⁶ is it", "10⁶"),
    ("power-behind-many-plain-numbers", "106 cells, ", "or 10⁶ cells then", "10⁶  cells"),
    ("plain-number-behind-many-powers", "10⁶ cells, ", "or 106 cells then", "106  cells"),
    ("word-and-number-behind-many-and-another-number", "insects1 fells, ", "insects2 fell, insects1 fell too",
     "insects1 fell"),
    ("bracket-behind-many-with-a-power-of-ten", "(1.2 ± 0.3) × 10⁶ ", "then (1.2 ± 0.3) is it", "(1.2 ± 0.3)"),
    ("hyphen-at-the-end-behind-many-hyphens", "risk-takers ", "the risk- or loss-takers", "risk-"),
):
    quoted(slug, cut * 5 + rest, words)
for slug, cut, words in (
    ("cut-at-every-one-of-many-places", "x1 ", "1"),
    ("cut-at-every-one-of-many-places-with-accents", "e\u0301 ", "e"),
    ("cut-at-every-one-of-many-amounts-normalized", "in 2019.5 km ", "IN 2019"),
    ("cut-at-every-one-of-many-hyphens-normalized", "risk-takers ", "RISK"),
    ("cut-at-every-one-of-many-powers-of-ten-normalized", "of 1.2 × 10⁶ ", "of  1.2"),
    ("a-note-at-every-one-of-many-years", "2019¹³ ", "2019"),
    ("a-power-retyped-at-every-one-of-many-places", "10⁶ cells, ", "106  cells"),
):
    quoted(slug, cut * 6, words)


# "no" as the very next word denies, unless it counts or compares.
for slug, text, words in (
    ("stops-before-no", "The vaccine causes no harm at all.", "The vaccine causes"),
    ("no-more-than-denies-nothing", "The vaccine causes no more than mild pain.", "The vaccine causes"),
    ("a-number-sign-behind-a-quote-denies-nothing", "See the pump in room No. 5 today.", "See the pump in room"),
    ("a-no-that-ends-the-sentence-denies-nothing", "The answer of the jury was no.", "The answer of the jury was"),
    ("stops-before-a-spanish-no", "Los precios no subieron este año.", "Los precios"),
    ("a-spanish-contrast-behind-a-comma-denies-nothing", "La reforma sube las pensiones, no los sueldos.",
     "La reforma sube las pensiones"),
    ("stops-before-a-spanish-no-without-a-comma", "Que la reforma suba las pensiones según ellos no es cierto.",
     "Que la reforma suba las pensiones"),
    ("a-portuguese-in-the-is-no-denial", "A taxa subiu 5% no ano passado.", "A taxa subiu 5%"),
    ("stops-before-a-spanish-no-further-behind", "Que la vacuna causa autismo según ellos no está demostrado.",
     "Que la vacuna causa autismo"),
):
    quoted(slug, text, words)

# ----------------------------------------------------------------------------- locations

PARTS = "# One\nThe rate is 12 here.\n# Two\nThe rate is 12 here.\nAn inefficient pump.\n"
RATE = "The rate is 12"


def at(slug, words, location, text=PARTS, complete=True):
    quoted(slug, text, words, location, complete)


def span(start, end, index=0):
    return {"text_index": index, "start": start, "end": end}


at("no-location-and-twice", RATE, None)
at("section", RATE, {"hint": "One"})
at("span", RATE, span(30, 60))
at("span-and-only-after-normalizing", "the RATE is 12", span(30, 60))
at("quote-not-at-the-location", "An inefficient pump", {"hint": "One"})
at("quote-not-at-the-location-after-normalizing", "AN INEFFICIENT PUMP", {"hint": "One"})
# Elsewhere the source holds these words only inside a longer word, which is not holding them.
at("quote-only-cut-elsewhere-is-not-found-at-the-location", "efficient pump", {"hint": "One"})
at("quote-only-cut-elsewhere-is-not-found-in-the-given-part", "efficient pump", {"hint": "One"}, complete=False)
quoted("quote-only-a-cut-number-elsewhere-is-not-found-at-the-location", "# One\nNo figures.\n# Two\nWe saw 312 birds there.",
       "12 birds there", {"hint": "One"})
COUNTS = "# Counts\nThere were 10⁶ cells in it.\n# Other\nThere were 106 cells in it.\n"
at("a-power-retyped-in-the-named-section", "There were 106 cells", {"hint": "Counts"}, COUNTS)
at("a-plain-number-in-the-named-section", "There were 106 cells", {"hint": "Other"}, COUNTS)
NOTED = "# Text\nInsects declined in all\nforests12 of it.\n# Costs\nThe fee was\n1999.95 euros.\n"
at("a-note-number-in-the-named-section", "insects declined in all forests", {"hint": "Text"}, NOTED)
at("cut-amount-in-the-named-section", "the fee was 1999", {"hint": "Costs"}, NOTED)
at("quote-nowhere-with-a-location", "a quite different text", {"hint": "One"})
at("quote-only-cut-at-the-location", "efficient pump", {"hint": "Two"})
at("no-such-heading", RATE, {"hint": "Three"})
at("no-such-heading-and-no-such-quote", "a quite different text", {"hint": "Three"})
at("no-such-heading-hides-that-the-quote-is-cut", "efficient pump", {"hint": "Three"})
at("hint-that-two-sections-have", RATE, {"hint": "o"})
at("blank-hint", RATE, {"hint": ""})
at("hint-that-means-the-title", RATE, {"hint": "title"})
at("heading-called-title", RATE, {"hint": "Title"}, "# Title\nThe rate is 12 here.")
at("no-such-text", RATE, span(0, 5, 1))
at("empty-span", RATE, span(5, 5))
at("end-past-the-text", RATE, span(0, 5000))
at("page-marker", RATE, {"hint": "p. 3"}, "Page 2\nThe rate is 9.\n<!-- page: 3 -->\nThe rate is 12 here.\n")
at("no-such-page", RATE, {"hint": "page 7"}, "Page 2\nThe rate is 12 here.\n")
PAGE_LINE, PAGE_HEADING = "Page 3\nThe rate is 12 here.", "## Page 3\nThe rate is 12 there."
at("page-that-only-a-heading-names", RATE, {"hint": "page 3"}, "Page 2\nThe rate is 9.\n" + PAGE_HEADING)
checked("page-line-comes-before-a-heading-of-another-text", [source("s", PAGE_HEADING, PAGE_LINE)],
        claim("x", quote("s", "rate is 12 here", {"hint": "page 3"}), quote("s", "rate is 12 there", {"hint": "page 3"})))
at("heading-not-in-the-given-part", RATE, {"hint": "Three"}, complete=False)
at("page-not-in-the-given-part", RATE, {"hint": "page 7"}, complete=False)
at("title-hint-of-an-incomplete-source", RATE, {"hint": "title"}, complete=False)
at("twice-in-an-incomplete-source", RATE, {"hint": "o"}, complete=False)
at("span-of-an-incomplete-source", RATE, span(0, 5000), complete=False)
checked(
    "hint-that-two-texts-have",
    [source("s", "# One\nThe rate is 12", "# One\nmore")],
    claim("x", quote("s", RATE, {"hint": "One"})),
)
checked(
    "hint-that-one-text-has-twice-and-another-once",
    [source("s", "# One\nmore\n# One\nmore", "# One\nThe rate is 12")],
    claim("x", quote("s", RATE, {"hint": "One"})),
)
checked(
    "named-part-of-the-second-text",
    [source("s", "The rate is 12 here.", "# One\nother\n# Two\nThe rate is 12 here.")],
    claim("x", quote("s", "rate is 12 here", {"hint": "Two"}), quote("s", "rate is 12 here", span(12, 38, 1))),
)
checked(
    "the-same-location-twice",
    [source("s", PARTS)],
    claim(
        "x",
        quote("s", RATE, {"hint": "One"}),
        quote("s", RATE, {"hint": "One"}),
        quote("s", RATE, span(30, 60)),
        quote("s", RATE, span(30, 60)),
    ),
)
NOW = "Now zero one two three four five."
at("quote-inside-a-span", "ONE two three", span(NOW.index("one"), NOW.index(" four")), NOW)
at("quote-past-the-end-of-a-span", "two three four", span(NOW.index("one"), NOW.index(" four")), NOW)
at("quote-before-the-start-of-a-span", "TWO three four", span(NOW.index("three"), NOW.index(" five")), NOW)
at("span-that-starts-on-a-blank", "zero one two three", span(3, len(NOW) - 6), "Ok.  " + NOW)
at("span-that-is-only-a-blank", "one two three", span(3, 4), "One. Two one two three.")

# What stands beside a location still counts.
NEG = "There is no evidence that coffee causes any cancer. More."
at("negation-in-front-of-a-span", "coffee causes any cancer", span(NEG.index("coffee"), len(NEG)), NEG)
FIVE = "So the rate rose by 5 % in May"
at("percent-sign-behind-a-span", "the rate rose by 5", span(3, FIVE.index(" %")), FIVE)
at("percent-sign-behind-a-span-after-normalizing", "the rate ROSE by 5", span(3, FIVE.index(" %")), FIVE)
COLD = "It was -2.4 degrees on the hill"
at("minus-in-front-of-a-span", "2.4 DEGREES on the hill", span(COLD.index("2.4"), len(COLD)), COLD)
WHOLE = "It is said that 12.4 degrees was right"
at("span-that-starts-inside-a-number", "4 degrees was right", span(WHOLE.index("4 d"), len(WHOLE)), WHOLE)
at("span-that-ends-inside-a-word", "said that 12.4 degr", span(0, WHOLE.index("ees was")), WHOLE)

# Where normalizing joins a span to what stands beside it, the word there belongs to the span, and no more.
CAFE = "Pumps were tested in the cafe\u0301 on Monday."
at("quote-in-front-of-a-span-that-starts-at-a-combining-mark", "PUMPS WERE TESTED",
   span(CAFE.index("\u0301"), len(CAFE)), CAFE)
at("quote-behind-a-span-that-ends-before-a-combining-mark", "ON MONDAY", span(0, CAFE.index("\u0301")), CAFE)
WRAPPED = "Costs rose for the equip-\nment in May."
at("quote-in-front-of-a-span-that-starts-inside-a-line-break-hyphen", "Costs rose for",
   span(WRAPPED.index("\n"), len(WRAPPED)), WRAPPED)
at("quote-in-front-of-a-span-that-starts-behind-a-line-break-hyphen", "Costs rose for",
   span(WRAPPED.index("ment"), len(WRAPPED)), WRAPPED)
at("word-at-the-start-belongs-to-a-span-inside-a-line-break-hyphen", "equipment in May",
   span(WRAPPED.index("\n"), len(WRAPPED)), WRAPPED)
at("word-at-the-start-belongs-to-a-span-behind-a-line-break-hyphen", "equipment in May",
   span(WRAPPED.index("ment"), len(WRAPPED)), WRAPPED)
at("end-word-of-a-span-that-ends-inside-a-line-break-hyphen", "rose for the equipment",
   span(0, WRAPPED.index("\nment")), WRAPPED)
at("quote-behind-a-span-that-ends-inside-a-line-break-hyphen", "in May", span(0, WRAPPED.index("\nment")), WRAPPED)
ENDS = "Costs rose for equip-\nment"
at("word-at-the-end-of-the-text-belongs-to-the-span", "rose for equipment", span(0, ENDS.index("ment")), ENDS)
at("start-word-of-a-span-that-starts-at-a-combining-mark", "CAFÉ ON MONDAY",
   span(CAFE.index("\u0301"), len(CAFE)), CAFE)
at("end-word-of-a-span-that-ends-before-a-combining-mark", "TESTED IN THE CAFÉ",
   span(0, CAFE.index("\u0301")), CAFE)
# An edge inside a word of the text as it is written stays where it is.
PLAIN = WRAPPED.replace("-\n", "")
at("quote-inside-a-span-that-starts-inside-a-word", "IN MAY", span(PLAIN.index("ment"), len(PLAIN)), PLAIN)
at("word-in-front-of-a-span-that-starts-inside-it-is-outside", "THE EQUIPMENT IN MAY",
   span(PLAIN.index("ment"), len(PLAIN)), PLAIN)
at("word-behind-a-span-that-ends-inside-it-is-outside", "THE EQUIPMENT", span(0, PLAIN.index("ment")), PLAIN)
# Without blanks between words only the character at such an edge belongs to the span.
KANA = "配管の試験は終わりましたか\u3099川の水位は下がった"
KANA_START, KANA_END = span(KANA.index("\u3099"), len(KANA)), span(0, KANA.index("\u3099"))
at("japanese-quote-in-front-of-a-span-that-starts-at-a-voicing-mark", "配管の試験は", KANA_START, KANA)
at("japanese-character-at-the-start-belongs-to-the-span", "\u304c川の水位は下がった", KANA_START, KANA)
at("japanese-character-at-the-end-belongs-to-the-span", "終わりました\u304c", KANA_END, KANA)
at("japanese-quote-behind-a-span-that-ends-at-a-voicing-mark", "川の水位は下がった", KANA_END, KANA)
CHINESE = "他们昨天使用equip-\nment在水中工作得很好"
at("latin-word-in-chinese-text-belongs-to-the-span", "equipment在水中", span(CHINESE.index("ment"), len(CHINESE)), CHINESE)
at("chinese-quote-in-front-of-a-span-inside-a-latin-word", "他们昨天使用", span(CHINESE.index("ment"), len(CHINESE)), CHINESE)
COMMAS = "Costs rose,equip-\nment,or pumps"
at("punctuation-bounds-the-word-at-the-start-of-a-span", "equipment,or pumps", span(COMMAS.index("ment"), len(COMMAS)), COMMAS)
at("punctuation-bounds-the-word-at-the-end-of-a-span", "Costs rose,equipment", span(0, COMMAS.index("ment")), COMMAS)
# A vowel sign is a part of its word.
HINDI = "नमूने का परा-\nवर्तन मापा गया"
at("hindi-word-with-a-vowel-sign-belongs-to-the-span", "परावर्तन मापा गया", span(HINDI.index("वर्तन"), len(HINDI)), HINDI)
at("hindi-quote-in-front-of-a-span-inside-a-line-break-hyphen", "नमूने का", span(HINDI.index("वर्तन"), len(HINDI)), HINDI)
JOINED = HINDI.replace("-\n", "")
at("hindi-word-in-front-of-a-span-that-starts-inside-it-is-outside", "परावर्तन मापा गया",
   span(JOINED.index("वर्तन"), len(JOINED)), JOINED)


# ----------------------------------------------------------------------------- comparisons

TOTAL = "Total: 85.15 for all"


def lacks(slug, other, words=TOTAL, mine=None, complete=True, claimed="They differ."):
    checked(
        slug,
        [source("a", mine or words + " of us"), source("b", other, complete=complete)],
        claim(claimed, quote("a", words, None, ["b"])),
    )


lacks("comparison-present", "Total: 85.15 for all here")
lacks("comparison-present-after-normalizing", "TOTAL:  85.15 for all here")
lacks("comparison-other-numbers", "Total: 185.15 for all")
lacks("comparison-absent", "Nothing like it")
lacks("comparison-other-words-between-the-numbers", "Total: 12 in part and for all of us")
lacks("comparison-unknown", "Nothing like it", complete=False)
lacks("comparison-present-in-an-incomplete-source", TOTAL, complete=False)
lacks("comparison-other-numbers-of-an-incomplete-source", "Total: 185.15 for all", complete=False)
lacks("comparison-other-notation", "x\nTotal: 1,085.15 for all", "Total: 1085.15 for all")
lacks("comparison-other-notation-with-decimals", "Total: 12.0 for all", "Total: 12 for all")
lacks("comparison-thousands-with-a-blank", "Total: 1 085.15 for all", "Total: 12 for all")
lacks("comparison-other-notation-after-other-numbers", "Total: 13 for all, Total: 12.0 for all", "Total: 12 for all")
lacks("comparison-first-place-of-other-numbers", "Total: 120 for all, Total: 14 for all", "Total: 12 for all")
lacks("comparison-the-same-other-numbers-twice", "Total: 120 for all. Total: 120 for all", "Total: 12 for all")
lacks("comparison-whole-words-only", "Total: 13 for allies; Total: 14 for all", "Total: 12 for all")
lacks("comparison-word-in-front-goes-on", "Subtotal: 12 for all", "Total: 12 for all")
lacks("comparison-shown-as-the-other-writes-it", "See. TOTAL:   13\n\nfor  all", "Total: 12 for all")
lacks("comparison-german-folding", "Wir sahen 13 GROSSE STRASSEN dort", "12 große Straßen")
lacks("comparison-composed-and-decomposed-accents", "Dort im Cafe\u0301 13 Ga\u0308ste", "im Café 12 Gäste")
lacks("comparison-chinese", "有13 数据显示", "12 数据", "12 数据")
lacks("comparison-many-soft-hyphens-hide-the-words", "ro" + "\u00ad" * 20 + "w 12 is it", "row 7", "row 7")
lacks("comparison-words-without-blanks-around", "see(row) 12 (end)", "(row) 7 (end)", "(row) 7 (end)")
lacks("comparison-word-right-behind-a-number", "7rows 12 rows", "rows 3", "rows 3")
lacks("comparison-quote-that-starts-with-a-number", "7 of 1,085.16 rows, 12 left", "7 of 1085.15 rows, 12 left")
lacks("comparison-all-numbers-of-a-quote", "7 of 1,085.15 rows, 12 left", "7 of 1085.15 rows, 12 left")
lacks("comparison-a-word-that-the-other-lacks", "7 of 5 columns, 12 left", "7 of 5 rows, 12 left")
lacks("comparison-a-piece-between-numbers-that-the-other-lacks", "rows and columns 7 of 12", "7 of 5 rows and 12")
lacks("comparison-numbers-that-are-none", "build 1.2.4 passed", "build 1.2.3 passed")
lacks("comparison-quote-of-numbers-only", "1; 2; 3", "12.4; 13.5; 14.6")
lacks("comparison-quote-without-numbers", "nothing", "all is well here")
checked(
    "comparison-the-same-words-with-other-numbers-twice",
    [source("a", "row 12 row 13 row"), source("b", "row 7 row 8 row")],
    claim("x", quote("a", "row 12 row", None, ["b"]), quote("a", "row 13 row", None, ["b"])),
)
checked(
    "comparison-position-in-the-second-text",
    [source("a", "credit notes netted: 8"), source("b", "x", "one\ncredit notes netted: 8"),
     source("c", "Credit notes netted: 8")],
    claim("Only a.", quote("a", "credit notes netted: 8", None, ["b", "c"])),
)
checked(
    "comparison-blank-quote-and-unknown-source",
    [source("a", "x")],
    claim("x", quote("a", " ", None, ["a", "gone"])),
)
checked(
    "comparison-one-source-with-the-text-is-enough",
    [source("a", "credit notes netted: 8"), source("b", "nothing"), source("c", "credit notes netted: 8")],
    claim("Only a.", quote("a", "credit notes netted: 8", None, ["b", "c", "d"])),
)
checked(
    "comparison-numbers-of-the-compared-source-count",
    [source("a", TOTAL), source("b", "Total: 185.15 for all")],
    claim("85.15 with it, 185.15 without.", quote("a", TOTAL, None, ["b"])),
)
checked(
    "comparison-with-the-source-of-the-quote-itself",
    [source("a", TOTAL)],
    claim("x", quote("a", TOTAL, None, ["a"])),
)


def ways(count):
    """Rows with the digits of a quote of 128 numbers, each of them written another way."""
    return "; ".join("row " + "1 a " * 127 + f"10{'0' * row} b" for row in range(count))


# 1024 numbers of another source are compared, and then the comparison stays open.
for slug, count in (("comparison-ways-to-write-numbers-at-the-limit", 8),
                    ("comparison-ways-to-write-numbers-past-the-limit", 9)):
    lacks(slug, ways(count), "row " + "1 a " * 127 + "1 b", "row " + "1 a " * 127 + "1 b")


# More than a thousand different pieces between numbers are searched another way.
LETTERS = "abcdefghijk"
MANY = " 1 ".join([a + b + c for a in LETTERS for b in LETTERS for c in LETTERS][:1002]) + " 1"
lacks("comparison-among-more-than-a-thousand-pieces", MANY, "2 aab 2", "2 aab 2")


# ----------------------------------------------------------------------------- numbers of claims


def number(slug, claimed, words=PRINT, text=TEAM, complete=True):
    checked(slug, [source("s", text, complete=complete)], claim(claimed, quote("s", words)))


number("in-the-quote", "Printing takes 3.6 minutes.")
number("only-in-the-source", "There were 48 minutes.")
number("rounded-in-the-quote", "About 4 minutes.")
number("rounded-in-the-source", "About 500 pages.", text=TEAM + " The manual has 498 pages.")
number("unclear-sign", "It takes -3.6 minutes.")
number("unclear-percent-sign", "It takes 3.6 %.")
number("unclear-loss-without-its-sign", "Net income was $3 million.", INCOME, INCOME)
number("minus-sign-in-front-of-a-currency", "Net income was −$3 million.", INCOME, INCOME)
number("unclear-loss-given-without-its-sign-across-a-blank", "Net income was € 3 million.", BLANKS, BLANKS)
number("loss-with-its-sign-in-front-of-a-currency-without-a-blank", "Net income was −€3 million.", BLANKS, BLANKS)
number("loss-with-a-full-width-sign-and-currency", "損失：－＄3億でした。", "損失：$3億でした。", "損失：$3億でした。")
number("loss-with-a-currency-code-only-in-the-source", "It was -USD 7 million.", "Net income was -€ 3 million", BLANKS)
number("loss-only-in-the-source-is-shown-with-its-sign", "Net income was -US$7 million.",
       "Net income was -$3 million in the year", INCOME)
number("unclear-in-the-source", "It takes -48 minutes.")
number("unclear-digits-in-a-name", "7 users left.", "All of the users have left.",
       "All of the users have left. They had GPT-7.")
number("may-be-a-word", "7 minutes.")
number("may-be-a-word-up-to-twelve", "12 minutes.")
number("may-be-a-word-zero", "0 minutes.", "It was 5.2 here and 5.4 there.", "It was 5.2 here and 5.4 there.")
number("thirteen-is-not-found", "13 minutes.")
number("number-not-found", "Printing takes 98 minutes.")
number("not-in-the-given-part", "Printing takes 98 minutes.", complete=False)
number("word-number-of-the-claim-and-names", "Two of GPT-4 doubled.")
COST = "In all it cost 5 million."
number("a-scale-word-that-was-read-is-no-number-in-words", "It cost 5 million.", COST, COST)
number("a-number-in-words-is-not-read", "It cost five million.", COST, COST)
number("a-number-in-words-beside-one-that-was-read", "Two of 5 million.", COST, COST)
for slug, claimed in (("german-number-word", "Drei Menschen starben."),
                      ("german-number-word-in-one-word", "Zweihundert Personen kamen."),
                      ("french-number-word", "Trois personnes sont venues."),
                      ("russian-number-word", "Пришли три человека."),
                      ("spanish-number-word", "Vinieron tres personas."),
                      ("german-word-for-one-is-not-listed", "Ein Mensch starb."),
                      ("part-in-words", "A third of them left."), ("large-amount-in-words", "Thousands of them left."),
                      ("multiple-in-words", "The sum grew tenfold."), ("german-part-in-words", "Ein Fünftel ging fort."),
                      ("french-part-in-words", "Un dixième est parti."),
                      ("spanish-part-in-words", "La tercera parte se fue."),
                      ("ordinal-that-is-no-part", "The third of them left.")):
    number(f"a-claim-with-a-{slug}", claimed, COST, COST)
number("word-number-of-the-quote", "2 teams want it.", "Two teams asked for another.")
number("date-in-the-quote", "It opened on 3 May 2024.", "The hall opened on 3 May 2024.",
       "The hall opened on 3 May 2024.")
# The month belongs to the date: the year alone would be in the evidence.
number("russian-short-month-with-a-capital", "В Окт. 2020 было тихо.", "В марте 2020 было тихо.",
       "В марте 2020 было тихо.")
number("french-short-month-with-a-capital", "Ouvert en Janv. 2020.", "Ouvert en mars 2020.", "Ouvert en mars 2020.")
number("date-not-found", "It opened on 4 June 2023.", "The hall opened on 3 May 2024.",
       "The hall opened on 3 May 2024.")
number("time-not-found", "It opened at 15:45.", "The hall opened at 14:30.", "The hall opened at 14:30.")
number("date-not-in-the-given-part", "On 4 June 2023.", PRINT, complete=False)
number("german-thousands-and-decimals", "Es kamen 2500 Besucher, 12,5 % mehr.",
       "Es kamen 2.500 Besucher, also 12,5 % mehr.", "Es kamen 2.500 Besucher, also 12,5 % mehr.")
number("russian-scale-word", "Доход составил 2400000 рублей.", "Доход вырос до 2,4 млн рублей.",
       "Доход вырос до 2,4 млн рублей.")
number("full-width-digits", "調査では１２．５％が賛成した。", "会員の１２．５％が賛成した。", "会員の１２．５％が賛成した。")
number("full-width-digits-not-found", "売上は９９億円でした。", "売上は２４億円でした。", "売上は２４億円でした。")
number("several-numbers-in-order", "In 48 cases 3.6 of 99 took 7 minutes.")
number("number-of-a-cut-quote-does-not-count", "It rose by 7.6.", "7.6 points in June", JUNE)
number("number-of-a-missing-quote-does-not-count", "It rose by 17.6.", "it rose by 17.6 points", JUNE)


def said(slug, claimed, words, text=None, complete=True):
    """A claim whose quote is ``words``, from a source that holds only them unless ``text`` says more."""
    number(slug, claimed, words, text or words, complete)


# Number words are not read. Where a quote has some that could stand for a number, the number is a doubt.
said("whole-number-in-words", "200 were left.", "There were two hundred left.")
said("whole-number-in-german-words", "23 people came.", "Es waren dreiundzwanzig Personen da.")
said("whole-number-in-russian-words", "200 people came.", "Их было двести в тот день.")
said("whole-number-in-french-words", "23 people came.", "Ils étaient vingt-trois à venir.")
said("whole-number-in-spanish-words", "23 people came.", "Eran veintitrés en la sala aquel día.")
said("whole-number-in-japanese-words", "大会には23人が参加した。", "大会には二十三人が参加したという。")
said("percentage-in-words", "50% of the plants closed.", "Half of the plants closed in it.")
said("whole-number-in-words-is-no-reason-to-doubt-a-percentage", "67% agreed.", "Two hundred agreed to it.")
said("part-in-words-is-no-reason-to-doubt-a-whole-number", "200 agreed.", "Half of them agreed to it.")
said("a-phrase-that-counts-nothing-is-no-number-word", "It enrolled 35 patients.", "A two-year study enrolled 24 patients.")
said("number-words-do-not-doubt-a-date", "It opened on 4 June 2023.", "It opened after two hundred days.")
said("number-words-in-the-source-outside-the-quote", "200 were left.", "Many left.",
     "There were two hundred left. Many left.")

# An incomplete source hides nothing that the quote shows, but its missing part may have a small number.
said("number-words-beside-a-part-of-a-source", "200 were left.", "There were two hundred left.", complete=False)
said("small-number-in-words-beside-a-part-of-a-source", "3 were left.", "Trois personnes sont restées.", complete=False)
said("small-number-that-the-missing-part-may-have", "3 were left.", "Many were left there.", complete=False)
said("number-without-its-scale-beside-a-part-of-a-source", "It earned $1.2 million.", "Revenue | 1,234 | 2,345 |", complete=False)

# A table can give its numbers in thousands or millions and say so only in its head.
said("number-that-a-table-has-without-its-scale", "It earned $1.2 million.", "Revenue | 1,234 | 2,345 |")
said("number-without-its-scale-before-a-capital", "It was $1.2 million.", "Name 1,234 Berlin")
said("counted-things-are-no-number-without-its-scale", "It was $1.2 million.", "It had 1,234 pages in all.")
said("number-without-a-scale-word-is-not-looked-for-without-one", "It was 1200000.", "Revenue | 1,234 |")
said("table-in-the-source-outside-the-quote", "It earned $1.2 million.", "Revenue rose.",
     "Revenue rose. | 1,234 | 2,345 |")

# Years: two digits behind another year, two years with a slash, Chinese digits, and no rounding.
said("two-digits-behind-a-year-are-a-year", "It grew in 2020-24.", "It grew in 2020–2024 by a lot.")
said("two-digits-behind-a-year-that-are-wrong", "It grew in 2020-25.", "It grew in 2020–2024 by a lot.")
said("two-years-that-the-quote-writes-with-a-slash", "It grew in 2019–2020.", "It grew in 2019/20 by a lot.")
said("later-year-of-two-that-the-quote-writes-with-a-slash", "It grew in 2021.", "It grew in 2020/21 by a lot.")
said("a-year-behind-the-two-that-the-quote-writes", "It grew in 2022.", "It grew in 2020/21 by a lot.")
said("a-year-in-chinese-digits", "In 2020 it grew.", "二〇二〇年に大きく増えたという。")
said("a-year-is-not-rounded", "It grew in 2020.", "It grew in 2019 by a lot.")
said("a-year-of-the-source-is-not-rounded", "It grew in 2020.", "It grew a lot.", "It grew a lot. It was 2019 then.")
said("a-count-with-a-comma-is-rounded", "About 2,000 people came.", "In all 1,998 people came to it.")

# German, French and Spanish scale words are read. "3 mil" stays open.
said("german-scale-word", "It was 3 million euros.", "Es waren 3 Millionen Euro im Jahr.")
said("french-scale-word", "It was 3 billion euros.", "C'était 3 milliards d'euros en tout.")
said("spanish-scale-words-of-two-parts", "It was 3 billion euros.", "Fueron 3 mil millones de euros en total.")
said("mil-alone-is-left-open", "It raised $3,000.", "It raised $3 mil in May of it.")

# Notations of one number, and what only may be it. Each with a wrong number beside the same evidence.
for slug, claimed, words in (
    # A point in front of three digits is open unless a text shows its decimal sign.
    ("an-open-point-in-the-source", "It weighs 1,5 kg.", "It weighs 1.500 kg."),
    ("an-open-point-in-the-claim", "It weighs 1.500 kg.", "It weighs 1,5 kg."),
    ("an-open-point-written-as-the-source-does", "It weighs 1.500 kg.", "It weighs 1.500 kg."),
    ("an-open-point-settled-by-the-source", "It weighs 1,5 kg.", "It weighs 1.500 kg, or 0.5 more."),
    ("a-wrong-number-beside-an-open-point", "It weighs 1,6 kg.", "It weighs 1.500 kg."),
    ("a-decimal-comma-is-no-list", "The share is 8,6 %.", "The shares are 6 of 8 in all."),
    # Times of day.
    ("a-time-in-another-notation", "Doors open at 7 p.m.", "Doors open at 19:00."),
    ("a-wrong-time", "Doors open at 8 p.m.", "Doors open at 19:00."),
    ("a-half-of-the-day-in-german-words", "Es beginnt um 19 Uhr.", "Es beginnt um 7 Uhr abends."),
    ("the-other-half-of-the-day", "Es beginnt um 8 Uhr morgens.", "Es beginnt um 8 Uhr abends."),
    ("a-time-that-may-be-of-either-half-of-the-day", "It starts at 2:30 p.m.", "It starts at 2:30."),
    ("a-wrong-time-of-either-half-of-the-day", "It starts at 3:30 p.m.", "It starts at 2:30."),
    ("a-time-that-the-quote-has-in-words", "Es beginnt um 8 Uhr.", "Es beginnt um acht am Morgen."),
    ("midnight-in-japanese", "午前0時に始まる。", "夜12時に始まる。"),
    ("a-wrong-hour-for-midnight-in-japanese", "午後1時に始まる。", "夜12時に始まる。"),
    ("the-second-of-two-times-of-day", "It opens at 22:00.", "It is open from 10 a.m. to 10 p.m."),
    ("a-time-that-neither-of-two-is", "It opens at 11:00.", "It is open from 10 a.m. to 10 p.m."),
    # Lengths of time, results and scores.
    ("a-length-of-time-in-short", "It took 4 hours 21 minutes.", "It took 4h21 in all."),
    ("a-wrong-length-of-time", "It took 4 hours 42 minutes.", "It took 4h21 in all."),
    ("a-japanese-length-of-time-as-minutes", "It took 90 minutes.", "作業は1時間30分かかった。"),
    ("a-wrong-japanese-length-of-time", "It took 80 minutes.", "作業は1時間30分かかった。"),
    ("a-result-of-a-race", "She swam it in 1:40.91.", "She swam it in 1:40.91 today."),
    ("a-wrong-result-of-a-race", "She swam it in 1:40.81.", "She swam it in 1:40.91 today."),
    ("a-score-written-with-a-colon", "They won 24:22.", "They won the match 24-22."),
    ("a-wrong-score", "They won 24:23.", "They won the match 24-22."),
    # The same amount in another unit.
    ("a-time-in-another-unit", "It took 0.9 seconds.", "It took 900 ms in all."),
    ("a-wrong-time-in-another-unit", "It took 0.8 seconds.", "It took 900 ms in all."),
    ("a-mass-in-another-unit", "It weighs 1.5 kg.", "It weighs 1500 g in all."),
    ("a-wrong-mass-in-another-unit", "It weighs 15 kg.", "It weighs 1500 g in all."),
    ("a-unit-written-out", "It runs 6,87 Metern.", "It runs 6,87 m in all."),
    ("a-wrong-number-with-a-unit-written-out", "It runs 6,78 Metern.", "It runs 6,87 m in all."),
    ("basis-points-as-percentage-points", "It is 0.25 percentage points.", "It rose by 25 basis points."),
    ("wrong-percentage-points-for-basis-points", "It is 0.52 percentage points.", "It rose by 25 basis points."),
    # Fractions, Japanese numbers and short scale words.
    ("a-fraction-sign-as-a-decimal", "Add 0.5 cups.", "Add ½ cup of it."),
    ("a-wrong-decimal-for-a-fraction", "Add 0.7 cups.", "Add ½ cup of it."),
    ("a-length-of-time-with-a-fraction", "It took 90 minutes.", "It took 1½ hours in all."),
    ("a-wrong-length-of-time-with-a-fraction", "It took 80 minutes.", "It took 1½ hours in all."),
    ("a-japanese-number-of-two-units", "会社に35,000人がいる。", "会社に3万5000人がいる。"),
    ("a-wrong-japanese-number-of-two-units", "会社に53,000人がいる。", "会社に3万5000人がいる。"),
    ("a-short-german-scale-word", "Es kostet 1,29 Milliarden.", "Es kostet 1,29 Mrd. Euro."),
    ("a-wrong-scale-beside-a-short-german-one", "Es kostet 1,29 Millionen.", "Es kostet 1,29 Mrd. Euro."),
    ("a-list-without-blanks-in-the-claim", "Trials [12,15] passed.", "Trials 12 and 15 passed."),
    ("a-wrong-list-without-blanks-in-the-claim", "The rows 13,16 passed.", "Rows 12 and 15 passed."),
):
    said(slug, claimed, words)

# A list such as "[12,15]" in a source has no certain value as a decimal.
for slug, claimed, words in (
    ("a-part-of-a-list-in-the-source", "Trial 12 passed.", "The trials [12,15] passed."),
    ("a-decimal-near-a-list-in-the-source", "Trial 12.2 passed.", "The trials [12,15] passed."),
    ("a-part-of-a-list-of-the-source-without-brackets", "Trial 1 passed.", "The trials 1,2 and 3 passed."),
    ("a-list-written-as-the-source-does", "Trials [12,15] passed.", "The trials [12,15] passed."),
    # An amount of money is no time, also with a sign in front of it.
    ("an-amount-with-a-minus-is-no-time", "Doors open at 5:50.", "The result was -€5.50 then."),
    ("a-date-is-read-before-the-time-behind-it", "It opened on 2 January 2026.", "It opened 2026-1-2 o'clock."),
):
    said(slug, claimed, words)
# A pair in brackets or behind "CI" has no certain value as a decimal, so it lets no wrong one pass as rounded.
BOUNDS = "The 95% CI [-12,15] was wide."
for slug, claimed, words in (
    ("a-decimal-that-the-bounds-of-an-interval-only-look-like", "The effect was -12.2.", BOUNDS),
    ("the-bounds-of-an-interval-written-apart", "It ran from -12 to 15.", BOUNDS),
    ("a-decimal-of-a-range-from-nought-to-one", "The share is 0.1.", "It lies in the range [0,1]."),
    ("a-wrong-decimal-of-a-range-from-nought-to-one", "The share is 0.3.", "It lies in the range [0,1]."),
    ("a-pair-behind-ci-in-round-brackets", "The value was 120.25.", "The 95% CI (120,250) was given."),
    ("a-decimal-in-round-brackets-where-the-text-shows-a-comma", "The effect was 74,3 points.",
     "Der Wert (74,3) stieg um 1,5 an."),
    # "zwischen" and the like in front say that two decimals with an "und" are no list.
    ("two-decimals-behind-between-are-rounded", "Es sind 1,3 Euro.", "Es kostet zwischen 1,25 und 30 Euro."),
    ("a-wrong-decimal-behind-between", "Es sind 1,4 Euro.", "Es kostet zwischen 1,25 und 30 Euro."),
    ("two-numbers-with-an-and-without-between-may-be-a-list", "Es sind 1,3 Euro.", "Die Werte 1,25 und 30 gelten."),
    ("hours-behind-commas-are-no-minutes", "It took 2:03 in all.", "It had walks of 2 h, 3 h and 4 h."),
):
    said(slug, claimed, words)
for slug, claimed, texts in (
    ("an-interval-whose-bounds-two-quotes-have", "The CI [-3,4] was reported.",
     ["The low was -3 there.", "The high was 4 there."]),
    ("an-interval-of-percentages-whose-bounds-two-quotes-have", "The CI [12,15 %] was reported.",
     ["The low was 12 % there.", "The high was 15 % there."]),
):
    checked(slug, [source("s", *texts)], claim(claimed, *(quote("s", part) for part in texts)))

# Each part in a text of its own, so that no text has the list.
GROUPS = ["Group 4 failed.", "Group 5 did not.", "Group 6 was closed on 3 May."]
for slug, claimed, quotes_of_it in (
    ("a-list-whose-parts-two-quotes-have", "Groups 4,5 and 6 were seen.", ["Group 4 failed.", "Group 5 did not."]),
    ("a-list-whose-parts-only-the-source-has", "Groups 4,5 and 6 were seen.", ["Group 6 was closed on 3 May."]),
    ("a-list-with-a-part-that-is-nowhere", "Groups 4,7 and 6 were seen.", ["Group 4 failed.", "Group 5 did not."]),
):
    checked(slug, [source("s", *GROUPS)], claim(claimed, *(quote("s", part) for part in quotes_of_it)))

# A number with a unit of time may be how far two times of the quotes are apart, which no calculation gets.
RACE = "Lind won in 1:58.42, ahead of Roth (1:58.97)."
TRIP = "The trip takes 1 h 52 min instead of 2 h 15 min."
for slug, claimed, words in (
    ("seconds-between-two-results", "Lind won by 0.55 seconds.", RACE),
    ("wrong-seconds-between-two-results", "Lind won by 0.65 seconds.", RACE),
    ("a-difference-of-times-without-a-unit-of-time", "Lind had 0.55 points.", RACE),
    ("hours-between-two-times-of-day", "It is open for 14 hours a day.", "It is open from 8:00 to 22:00."),
    ("hours-across-midnight", "It is open for 13 hours a day.", "It is open from 21:00 to 10:00."),
    ("minutes-between-two-lengths-of-time", "The trip is 23 minutes faster.", TRIP),
    ("hours-between-two-hours-of-the-day", "C'est ouvert 13 heures.", "C'est ouvert de 20 h à 9 h."),
    ("two-lengths-of-time-are-not-compared-over-midnight", "It took 23 hours.", "It took 1 h, then 2 h."),
    ("wrong-minutes-between-two-lengths-of-time", "The trip is 32 minutes faster.", TRIP),
):
    said(slug, claimed, words)
BOTH_TIMES = "It opens at 8:00. It closes at 22:00."
for slug, claimed in (("times-of-two-quotes-are-compared", "It is open for 14 hours."),
                      ("a-number-that-two-times-of-two-quotes-are-not-apart", "It is open for 15 hours.")):
    checked(
        slug,
        [source("s", BOTH_TIMES)],
        claim(claimed, quote("s", "It opens at 8:00."), quote("s", "It closes at 22:00.")),
    )
RESULTS = ["Lind took 1:58.42 in all.", "Roth took 1:58.97 in all."]
checked("seconds-between-the-results-of-two-texts", [source("s", *RESULTS)],
        claim("Lind won by 0.55 seconds.", *(quote("s", part) for part in RESULTS)))

# A finding about a number points to its place in the source, where the quote stands there as written.
checked(
    "place-of-a-doubtful-number-of-a-quote-in-the-second-text",
    [source("s", "Another text.", "Intro.\n\nPrinting takes 3.6 minutes on this floor.")],
    claim("It takes 3.6 %.", quote("s", "takes 3.6 minutes on this floor")),
)
number("no-place-for-a-number-of-a-quote-found-only-after-normalizing", "It takes 3.6 %.", PRINT.upper())

checked(
    "number-in-the-second-of-two-quotes",
    [source("s", TEAM)],
    claim("48 complaints", quote("s", PRINT), quote("s", "We counted 48 complaints.")),
)
checked(
    "first-source-and-text-with-a-number",
    [source("a", "none", "x 77 y 77"), source("b", "77")],
    claim("It was 77.", quote("b", "another text here"), quote("a", "another text here")),
)
checked(
    "best-relation-over-all-texts-of-a-source",
    [source("s", "-77", "about 77.4", "then 77", "more 77")],
    claim("It was 77.", quote("s", "about")),
)

# Numbers that could follow from two numbers of the quotes.
for slug, claimed in (
    ("computed-sum", "It is 130.5 then."),
    ("computed-difference", "It is 14.5 then."),
    ("computed-ratio", "It is 1.25 then."),
    ("computed-ratio-in-percent", "It is 125 % then."),
    ("computed-change-in-percent", "It is 25 % then."),
    ("computed-with-a-sign", "It is -14.5 then."),
    ("computed-rounded", "It is 131 then."),
    ("a-sum-rounded-to-hundreds-is-not-computed", "It is 100 then."),
    ("two-computed-numbers", "14.5 and 130.5"),
):
    stated(slug, SCORES, claimed)
stated("zero-is-not-computed", SCORES, "It is 0 then.")
# Two places with the same number add up; one place is not added to itself.
stated("zero-and-twice-the-same-number-in-the-quote", "It was 0 here, 58 there and 58.0 elsewhere.",
       "It is 116 then, not 58.5.")
stated("one-number-is-not-added-to-itself", "It was 58 here.", "It is 116 then.")
checked("the-same-quote-twice-is-one-place", [source("s", "It was 58 here.")],
        claim("It is 116 then.", quote("s", "It was 58 here."), quote("s", "It was 58 here.")))
checked("two-quotes-with-the-same-number-are-two-places", [source("s", "It was 58 here. And 58 there.")],
        claim("It is 116 then.", quote("s", "It was 58 here."), quote("s", "And 58 there.")))
SIXTEEN = "It was " + "; ".join(str(5000 + 2**power) for power in range(17)) + " in all."
stated("computed-with-the-sixteenth-number", SIXTEEN, f"It was {5001 + 5000 + 2**15}.")
stated("not-computed-with-the-seventeenth-number", SIXTEEN, f"It was {5001 + 5000 + 2**16}.")
checked(
    "computed-from-two-quotes",
    [source("s", SCORES, "Also 7 more.")],
    claim("It is 65 then.", quote("s", SCORES), quote("s", "Also 7 more.")),
)


# Right claims that are doubts, and wrong ones that must not pass, through the whole check.
for slug, claimed, words in (
    ("rounded-with-another-sign", "Sales fell by 2.4%.", "Sales changed by -2.41%."),
    ("not-rounded-with-another-sign", "Sales fell by 2.4%.", "Sales changed by -2.51%."),
    ("rounded-against-a-number-with-blanks", "About 1200 people came.", "In all 1 249 people came."),
    ("too-far-from-a-number-with-blanks", "About 1100 people came.", "In all 1 249 people came."),
    ("a-share-as-a-rounded-percentage", "The share was 88.2%.", "The share was 0.8823 in all."),
    ("a-wrong-percentage-for-a-share", "The share was 87.2%.", "The share was 0.8823 in all."),
    ("a-year-that-the-quote-has-with-two-digits", "It was in 2026.", "It was on 25.12.26 then."),
    ("a-wrong-year-for-two-digits", "It was in 2027.", "It was on 25.12.26 then."),
    ("a-trillion-against-the-german-billion", "It is 1 trillion.", "Es ist 1 Billion in all."),
    ("an-amount-behind-a-hyphen", "It is a $5-billion plan.", "It is a $5-million plan."),
    ("an-amount-behind-a-hyphen-written-apart", "It is a $5-million plan.", "It is a $5 million plan."),
    ("a-currency-code-glued-to-the-digits", "It costs €5 million.", "It costs EUR5 million."),
    ("a-wrong-amount-behind-a-glued-code", "It costs EUR7 million.", "It costs EUR5 million."),
    ("a-wrong-year-behind-a-prefix", "It began in mid-2020.", "It began in mid-2021."),
    ("a-fraction-found-as-written", "⅓ of users left.", "1/3 of users left."),
    ("a-fraction-that-may-be-said-in-words", "⅓ of users left.", "A third of users left."),
    ("another-fraction", "⅓ of users left.", "⅔ of users left."),
    ("a-rounding-of-letters-behind-money", "It raised $4.9 million.", "It raised $4.91m in all."),
    ("a-wrong-amount-beside-letters-behind-money", "It raised $5.9 million.", "It raised $4.9m in all."),
    ("a-letter-behind-money-that-is-a-unit-with-a-power", "It covers 5 million.", "It covers €5 m² of it."),
    # A date that the evidence lacks can be a month and a count.
    ("a-count-behind-a-month-that-the-quote-has-in-words", "In March 12 patients were enrolled.",
     "Twelve patients were enrolled in March."),
    ("a-count-behind-a-month-that-the-quote-has-in-digits", "In March 12 patients were enrolled.",
     "12 patients were enrolled in March."),
    ("another-word-than-the-count-behind-a-month", "In March 12 patients were enrolled.",
     "Nine patients were enrolled in March."),
    ("a-count-behind-a-month-of-them", "In March 12 of them left.", "Twelve of them left in March."),
    ("the-word-for-the-day-behind-a-month", "On June 7 voters chose him.",
     "On June 9 voters chose him over seven rivals."),
    ("another-word-than-the-day-behind-a-month", "On June 7 voters chose him.",
     "On June 9 voters chose him over two rivals."),
):
    said(slug, claimed, words)

# A letter whose currency only one of the two texts has is read both ways, so a rounding is a doubt.
for slug, claimed, words in (
    ("a-letter-whose-currency-only-the-claim-has", "It raised $4.9m in all.", "Sales in $ were 4.91m in all."),
    ("a-wrong-amount-beside-a-letter-without-a-currency", "It raised $4.9m in all.", "Sales in $ were 5.02m in all."),
    ("a-scale-that-the-head-of-a-table-has", "It raised $412m in all.", "Revenue ($m) | 412.3 |"),
    ("another-amount-than-the-table-has", "It raised $412m in all.", "Revenue ($m) | 413.3 |"),
    ("a-scale-word-against-a-letter", "It raised 4.9 million.", "It raised 4.91M in all."),
    ("a-scale-word-against-another-letter", "It raised 4.9 million.", "It raised 4.91B in all."),
    ("thousands-written-as-t-and-euro", "It cost €850,000.", "It cost 850 T€ in all."),
    ("another-amount-than-thousands-of-euro", "It cost €851,000.", "It cost 850 T€ in all."),
    # The zeros at the end of a number count as rounded, with a scale as without one.
    ("about-an-amount-rounded-to-tens", "It raised about $850m.", "It raised $848m in all."),
    ("an-amount-too-far-to-be-rounded-to-tens", "It raised about $850m.", "It raised $806m in all."),
    ("an-amount-with-three-decimals-is-exact", "It sold $2.500 billion.", "It sold $2.475 billion at 4.5%."),
    ("an-amount-rounded-to-three-decimals", "It sold $2.500 billion.", "It sold $2.4996 billion at 4.5%."),
    ("decimals-of-a-scale-count-as-written", "It raised 2.50 million.", "It raised 2.48 million in all."),
    # Decades.
    ("a-year-of-a-decade-named-short", "It began in 1990.", "It began in the mid-90s."),
    ("a-year-outside-a-decade-named-short", "It began in 1980.", "It began in the mid-90s."),
    ("a-decade-named-with-two-digits", "It grew in the 90s.", "It grew in the 1990s."),
    ("a-year-of-a-date-with-points", "It began in 1998.", "It began on 3.5.98 there."),
    ("another-year-than-that-of-a-date-with-points", "It began in 1999.", "It began on 3.5.98 there."),
    ("a-count-of-a-people-behind-a-month", "In March 12 Americans left.", "Twelve Americans left in March."),
    ("another-count-of-a-people-behind-a-month", "In March 12 Americans left.", "Nine Americans left in March."),
    ("a-year-behind-a-prefix-in-capitals", "It began in MID-2020.", "It began in MID-2021."),
    ("the-second-amount-behind-two-hyphens", "It was 9 million.", "It was a 5-million-to-9-million plan."),
    ("another-amount-than-behind-two-hyphens", "It was 8 million.", "It was a 5-million-to-9-million plan."),
):
    said(slug, claimed, words)

# ----------------------------------------------------------------------------- numbers of statements

numbers_of("no-statement-is-refused", [])
numbers_of("statement-without-numbers-or-sources", [], ("a", "", []))
numbers_of(
    "found-and-not-found-in-the-named-sources",
    [source("title", "Faster printing on 7 floors"), source("text", TEAM)],
    ("a", "## 1. Goal\n1. Cut waiting by 90%.\n2. Tell 2 teams.", ["title", "text"]),
    ("b", "There are 7 floors and 48 complaints, about 4 minutes each.", ["text", "text"]),
    ("c", "Half of the GPT-4 staff agree.", []),
)
numbers_of("not-in-the-given-part", [source("s", "x", complete=False)], ("a", "It took 98 minutes.", ["s"]))
numbers_of(
    "complete-only-if-every-named-source-is",
    [source("s", "x"), source("t", "y", complete=False)],
    ("a", "It took 98 minutes.", ["s", "t"]),
    ("b", "It took 98 minutes.", ["s"]),
)
# Without quotes no source is looked at for number words, tables in thousands or years with a slash.
numbers_of("number-words-of-a-source-are-not-looked-at", [source("s", "There were two hundred left.")],
           ("a", "200 were left.", ["s"]))
numbers_of("a-table-without-scales-in-a-source-is-not-looked-at", [source("s", "Revenue | 1,234 | 2,345 |")],
           ("a", "It earned $1.2 million.", ["s"]))
numbers_of("two-digits-behind-a-year-are-a-year", [source("s", "It grew in 2020–2024 by a lot.")],
           ("a", "It grew in 2020-24.", ["s"]))
numbers_of("two-years-that-a-source-writes-with-a-slash", [source("s", "It grew in 2019/20 by a lot.")],
           ("a", "It grew in 2019–2020.", ["s"]))
numbers_of("outcome-unclear", SMALL, ("a", "It took 7 minutes.", ["s"]))
numbers_of("no-findings", [source("s", "7 floors")], ("a", "7 floors", ["s"]))
numbers_of("nothing-is-computed-without-quotes", [source("s", SCORES)], ("a", "It is 14.5 then.", ["s"]))


# One source is asked about numbers that are written alike and differ in one respect: what it answers for the
# first of them is not the answer for the second.
numbers_of("a-number-written-with-a-zero-in-front", [source("s", "The car has a GPT-7 assistant.")],
           ("a", "We tested 7 of them.", ["s"]), ("b", "They met in room 07.", ["s"]))
numbers_of("the-same-hour-in-the-other-half-of-the-day", [source("s", "The bus left at 20:00.")],
           ("a", "Er kam um 8 Uhr morgens.", ["s"]), ("b", "Er ging um 8 Uhr abends.", ["s"]))
numbers_of("an-hour-with-and-without-its-half-of-the-day", [source("s", "Er kam um 19 Uhr.")],
           ("a", "Sie kam um 7 Uhr morgens.", ["s"]), ("b", "Er kam um 7 Uhr.", ["s"]))
numbers_of("a-day-that-is-certain-and-one-that-is-not", [source("s", "7. Treffen\n8. Mai")],
           ("a", "Der Termin ist am 8. Mai.", ["s"]), ("b", "7. Termin\n8. Mai", ["s"]))
numbers_of("the-same-digits-with-another-scale-letter", [source("s", "利益は5百万円。")],
           ("a", "利益は5百万。", ["s"]), ("b", "Sales reached 5M.", ["s"]))
numbers_of("the-same-digits-with-another-unit", [source("s", "It took 1.5 hours.")],
           ("a", "It took 90 minutes and weighed 90 kg.", ["s"]))
numbers_of("digits-with-and-without-a-time-of-day", [source("s", "We left at 8:00.")],
           ("a", "We saw 8 cars.", ["s"]), ("b", "We met at 8.", ["s"]))
numbers_of("the-same-hours-in-two-lengths-of-time", [source("s", "It took 150 min.")],
           ("a", "The walk took 2 h 05.", ["s"]), ("b", "The climb took 2 h 5.", ["s"]))
numbers_of("the-same-digits-as-a-list-and-as-a-decimal", [source("s", "Gruppen 1 und 2; 3,5 %.")],
           ("a", "Der Anteil war 1,2; sonst 2,5 %.", ["s"]), ("b", "Gruppen 1,2 und 3 stiegen um 2,5 %.", ["s"]))
numbers_of("the-same-list-with-and-without-a-decimal-comma", [source("s", "The mean was 1.25.")],
           ("a", "Die Werte [1,2] sind gemessen.", ["s"]), ("b", "Die Werte [1,2] und 0,5 sind gemessen.", ["s"]))

# ----------------------------------------------------------------------------- calculations

DIFF = calculation("14.5", "a - b", a="72.5", b="58")


def summed_up(slug, claimed, *calculations, text=SCORES, words=None, complete=True):
    stated(slug, text, claimed, words, *calculations, complete=complete)


summed_up("calculation-right", "North is 14.5 points ahead.", DIFF)
summed_up("calculation-change-in-percent", "North is 25 % ahead.", calculation("25 %", "(a - b) / b * 100", a="72.5", b="58"))
summed_up("calculation-with-unary-minus", "Together 130.5.", calculation("130.5", "-(-a - b)", a="72.5", b="58"))
summed_up("calculation-rounded-to-its-decimals", "About 73 or so.", calculation("73", "a", a="72.5"))
summed_up("calculation-not-rounded-to-whole-zeros", "Together 100.",
          calculation("100", "a + b", a="72.5", b="58"))
summed_up("calculation-wrong", "North is 99 points ahead.", calculation("99", "a - b", a="72.5", b="58"))
# A result that the text lacks is a problem only if some number of the text has no support.
summed_up("calculation-not-needed-in-a-text-without-numbers", "North is ahead.", DIFF)
summed_up("calculation-not-needed-where-the-quote-shows-every-number", "North had 72.5 and South 58.", DIFF)
summed_up("calculation-not-needed-beside-one-that-is-used", "North is 14.5 ahead.",
          calculation("130.5", "a + b", a="72.5", b="58"), DIFF)
summed_up("calculation-unused-beside-a-number-that-is-not-found", "North is 98 ahead.", DIFF)
summed_up("calculation-not-needed-beside-a-rounded-number", "North has about 73.", DIFF)
summed_up("calculation-unused-beside-a-number-only-in-the-source", "North had 7.", DIFF,
          text=SCORES + " Of 7 halls, one is new.", words=SCORES)
summed_up("calculation-input-not-in-the-quote", "North is 14.5 points ahead.", calculation("14.5", "a - b", a="72.6", b="58"))
summed_up("calculation-input-of-a-quote-that-is-none", "14.5 ahead", {
    "result": "14.5",
    "expression": "a - b",
    "inputs": {"a": {"evidence_index": 7, "number": "72.5"}, "b": {"evidence_index": 0, "number": "58"}},
})
summed_up("calculation-input-of-a-quote-that-does-not-stand", "14.5 ahead", DIFF, text="Nothing.", words=SCORES)
summed_up("first-fault-goes-by-the-names-in-order", "x", {
    "result": "1",
    "expression": "b + a",
    "inputs": {"b": {"evidence_index": 0, "number": "about"}, "a": {"evidence_index": 1, "number": "1"}},
})
for slug, result in (("result-that-is-a-word", "about"), ("result-that-is-empty", ""),
                     ("result-of-two-numbers", "14.5 and 5"), ("result-that-is-a-time", "14:30"),
                     ("result-that-is-a-range", "5 to 7")):
    summed_up(f"calculation-{slug}", "x", calculation(result, "a", a="72.5"))
summed_up("calculation-input-name-that-is-none", "x", calculation("14.5", "a", **{"a b": "72.5"}))
summed_up("calculation-input-number-that-is-none", "x", calculation("14.5", "a", a="about"))
for slug, expression in (
    ("an-unknown-name", "a - c"),
    ("a-sign-that-is-none", "a $ b"),
    ("two-operands-in-a-row", "a b"),
    ("a-call", "a (b)"),
    ("empty-brackets", "a - () - b"),
    ("a-closing-bracket-too-many", "a - b)"),
    ("an-opening-bracket-too-many", "(a - b"),
    ("a-unary-plus", "+a - b"),
    ("a-power", "a ** b"),
    ("an-end-after-a-sign", "a - b +"),
    ("a-number-with-a-leading-zero", "a - b * 007"),
    ("an-allowed-factor-that-is-added", "a - b + 10"),
    ("a-number-that-is-no-factor", "(a - b) * 5"),
    ("an-input-divided-by-one", "(a - b) / 1"),
    ("factors-multiplied-with-each-other", "(a - b) * (2 * 60)"),
    ("an-average-that-adds-its-count", "(a + b) / 2 + 2"),
    ("a-difference-with-itself", "a - b + (a - a)"),
    ("a-share-of-itself", "a / a * b"),
    ("an-operation-on-constants-only", "a - b + 100 * 1000"),
    ("a-negated-constant", "a - b + -100"),
    ("no-input-at-all", "100"),
    ("an-input-left-out", "a * 100"),
    ("blank", " "),
):
    summed_up(f"not-allowed-{slug}", "Cut by 14.5.", calculation("14.5", expression, a="72.5", b="58"))
for slug, expression in (
    ("a-blank-in-front", " a - b"),
    ("a-blank-behind", "a - b "),
    ("a-line-break", "a -\nb"),
    ("a-line-break-within-brackets", "(a -\nb)"),
):
    summed_up(f"calculation-with-{slug}", "North is 14.5 points ahead.",
              calculation("14.5", expression, a="72.5", b="58"))
summed_up("calculation-with-a-line-break-inside-a-number", "North is 14.5 points ahead.",
          calculation("14.5", "a - b * 10\n0 / 100", a="72.5", b="58"))
summed_up("calculation-input-named-like-a-word-of-the-language", "North is 14.5 points ahead.",
          calculation("14.5", "from - b", **{"from": "72.5", "b": "58"}))
for slug, operations in (("sixteen-operations", 16), ("seventeen-operations", 17)):
    summed_up(f"calculation-with-{slug}", f"It is {72.5 + 58 * operations}.",
              calculation(str(72.5 + 58 * operations), "a" + " + b" * operations, a="72.5", b="58"))
summed_up("calculation-that-divides-by-zero", "It is 7.", calculation("7", "a / b", a="5", b="0"),
          text="It was 5 and then 0 again.")
summed_up("a-certain-calculation-beside-a-wrong-one", "It rose by $50.",
          calculation("50", "b - a", a="150", b="200"), calculation("50", "c - d", c="70", d="20"),
          text="It was $150M and then $200M. Of 70 seats 20 are free.")
summed_up("a-certain-calculation-beside-an-uncertain-one", "It rose by 50.",
          calculation("50", "b - a", a="150", b="200"), calculation("50", "c - d", c="70", d="20"),
          text="It was 150M and then 200M. Of 70 seats 20 are free.")
# A result with the other sign is a doubt: "it fell by 25%" for -25%. Beside a calculation that gives the number it is wrong.
FALL = "Output was 120 in 2024 and 90 in 2025."
for slug, claimed, given in (
    ("a-fall-given-as-a-negative-change", "Output fell by 25%.", [("25%", "(b - a) / a * 100")]),
    ("a-fall-whose-result-has-the-sign", "Output fell by 25%.", [("-25%", "(b - a) / a * 100")]),
    ("a-fall-whose-result-has-the-sign-beside-a-right-one", "Output fell by 25%.",
     [("-25%", "(b - a) / a * 100"), ("25%", "(a - b) / a * 100")]),
    ("a-negative-result-without-its-sign", "Output changed by -25%.", [("25%", "(a - b) / a * 100")]),
    ("a-result-that-is-wrong-with-either-sign", "Output fell by 35%.", [("35%", "(b - a) / a * 100")]),
    ("a-result-with-the-other-sign-beside-a-right-one", "Output fell by 25%.",
     [("25%", "(b - a) / a * 100"), ("25%", "(a - b) / a * 100")]),
):
    summed_up(slug, claimed, *(calculation(result, expression, a="120", b="90") for result, expression in given), text=FALL)
# So is one that fits only with the scale of the table that its inputs are from, if the quote names no other one.
for slug, claimed, words, first, second in (
    ("a-sum-in-the-scale-of-a-table", "$7.2 million", "Revenue ($m): North 4.91; South 2.31.", "4.91", "2.31"),
    ("a-sum-in-a-scale-that-no-one-names", "$7.2 billion", "Revenue: North 4.91; South 2.31.", "4.91", "2.31"),
    ("a-wrong-sum-in-another-scale-than-that-of-the-table", "$7.2 billion", "Revenue ($m): North 4.91; South 2.31.", "4.91", "2.31"),
    ("a-sum-in-full-of-a-table-in-millions", "$20,000,000", "Revenue ($m): North 12.5; South 7.5.", "12.5", "7.5"),
    ("a-sum-of-full-thousands-in-millions", "$7.31 billion", "Revenue ($m): North 5,000; South 2,310.", "5,000", "2,310"),
    ("a-sum-in-thousands-of-euros", "7,22 Millionen Euro", "Umsatz in T€: Nord 4.911; Süd 2.309.", "4.911", "2.309"),
    ("a-wrong-sum-of-full-numbers", "$4.6 billion", "North: $1,200,000. South: $3,400,000.", "1,200,000", "3,400,000"),
    ("a-wrong-sum-of-full-numbers-with-apostrophes", "CHF 4.6 billion", "Nord: CHF 1'200'000. Süd: CHF 3'400'000.", "1'200'000", "3'400'000"),
    ("a-wrong-sum-beside-a-smaller-amount-in-words", "$4.6 billion", "It lost a thousand dollars. North: 1,200,000. South: 3,400,000.", "1,200,000", "3,400,000"),
    ("a-wrong-sum-of-numbers-that-count-something", "7.2 million", "It sold 4.91 tonnes and 2.31 tonnes.", "4.91", "2.31"),
):
    summed_up(slug, f"It was {claimed} in all.", calculation(claimed, "a + b", a=first, b=second), text=words)
summed_up("a-ratio-that-has-no-scale", "Growth was 25 million.", calculation("25 million", "(b - a) / a * 100", a="100", b="125"),
          text="Index: 100; 125.")
TABLE = "| | Revenue ($m) | | North | 4.91 | | South | 2.31 |"
summed_up("a-sum-from-a-table-whose-head-has-the-scale", "Together $7.22m.",
          calculation("$7.22m", "a + b", a="4.91", b="2.31"), text=TABLE)
summed_up("a-wrong-sum-from-a-table-whose-head-has-the-scale", "Together $7.32m.",
          calculation("$7.32m", "a + b", a="4.91", b="2.31"), text=TABLE)
summed_up("letters-without-money-may-be-scales", "Together 1.5B.", calculation("1.5B", "a + b", a="1.2B", b="300M"),
          text="It was 1.2B, then 300M.")
summed_up("letters-behind-money-are-scales", "It rose by $50M.", calculation("50M", "b - a", a="150M", b="200M"),
          text="It was $150M and then $200M.")

SALES = "Sales were 150 million and then 200 million, a margin of 25%."
MORE = calculation("50 million", "b - a", a="150 million", b="200 million")
summed_up("result-with-its-scale-word", "Up 50 million.", MORE, text=SALES)
summed_up("result-that-the-text-has-only-with-a-scale-word", "Up 50 million.",
          calculation("50", "b - a", a="150 million", b="200 million"), text=SALES)
summed_up("result-that-the-text-has-without-its-scale-word", "Up 50.", MORE, text=SALES)
summed_up("plain-result-of-plain-numbers-beside-a-scale-word", "Up 50 million.",
          calculation("50", "b - a", a="25", b="75"), text="Sales were 25 and then 75 units.")
summed_up("input-with-its-percent-sign", "A sum of 2500.", calculation("2500", "a * 100", a="25%"), text=SALES)
for slug, result in (("rounded-to-one-decimal", "31.3 million"), ("rounded-to-another-figure", "31.2 million"),
                     ("written-in-full", "31260000"), ("written-in-full-and-rounded", "31300000")):
    summed_up(f"result-{slug}", f"Sales rose by {result}.",
              calculation(result, "new - old", new="131.66 million", old="100.4 million"),
              text="Sales rose from 100.4 million to 131.66 million euros in the year.")

PERCENT = "It was 60% and then 50% of them."
summed_up("percent-of-a-product-with-a-hundred", "That is 25%.", calculation("25", "100 * a / b", a="12", b="48"),
          text="There were 12 cases in 48 towns.")
summed_up("percent-of-a-sum-of-counts-is-doubted", "Together 92% samples.", calculation("92", "a + b", a="61", b="31"),
          text="There were 61 samples, then 31.")
summed_up("points-of-a-difference-of-percentages", "Down 10 percentage points.",
          calculation("10", "a - b", a="60", b="50"), text=PERCENT)
summed_up("percent-left-of-two-percentages-is-doubted", "The other 10% stayed.", calculation("10", "a - b", a="60", b="50"),
          text=PERCENT)
summed_up("percent-left-is-doubted-also-with-its-sign", "The other 10% stayed.", calculation("10%", "a - b", a="60", b="50"),
          text=PERCENT)
summed_up("percent-left-of-a-hundred", "The other 40% stayed.", calculation("40", "100 - a", a="60"), text=PERCENT)
summed_up("percent-of-a-sum-of-percentages", "Together 110%.", calculation("110", "a + b", a="60", b="50"),
          text=PERCENT)

# What a result stands for: a doubted one counts even where the evidence has the number of the text.
RATES = "It was 33.2%, up from 29.8%."
for slug, claimed, given, text in (
    ("percentage-for-percentage-points", "It rose by 3.4 percentage points.",
     calculation("3.4%", "a - b", a="33.2%", b="29.8%"), RATES),
    ("points-for-a-percentage", "It rose by 3.4%.", calculation("3.4 pp", "a - b", a="33.2%", b="29.8%"), RATES),
    ("points-for-a-percentage-that-the-evidence-has", "The rate rose by 3.4%.",
     calculation("3.4 pp", "a - b", a="33.2%", b="29.8%"), RATES + " Exports grew by 3.4%."),
    ("percentage-points-in-german", "Der Abstand beträgt 13,9 Prozentpunkte.",
     calculation("13,9 %", "a - b", a="60,5 %", b="46,6 %"), "Es waren 60,5 % und 46,6 %."),
    ("percentage-points-in-russian", "Разница — 13,9 п.п. в год.",
     calculation("13,9 п. п.", "a - b", a="60,5 %", b="46,6 %"), "Было 60,5 % и 46,6 %."),
    ("relative-change-as-points", "It rose by 2.9 percentage points.",
     calculation("2.9", "(a - b) / b * 100", a="3.6%", b="3.5%"), "It was 3.6%, up from 3.5%."),
    ("relative-change-as-percent", "It rose by 2.9%.",
     calculation("2.9%", "(a - b) / b * 100", a="3.6%", b="3.5%"), "It was 3.6%, up from 3.5%."),
    ("share-by-a-divisor-in-hundredths", "That is 25%.", calculation("25%", "a / (b / 100)", a="5", b="20"),
     "Of 20 patients, 5 left."),
    ("points-of-numbers-without-percent-signs", "It fell by 0.8 percentage points.",
     calculation("0.8", "a - b", a="6.1", b="5.3"), "Rate (%) 2020 6.1 2021 5.3"),
    ("inputs-given-as-percentages-of-a-table", "It rose by 0.1 percentage points.",
     calculation("0.1", "a - b", a="3.6%", b="3.5%"), "CPI 3.6 3.5"),
    ("sum-of-counts-as-points", "Together 92 percentage points.", calculation("92", "a + b", a="61", b="31"),
     "There were 61 samples, then 31."),
    ("percentage-where-the-text-has-a-count", "25 people left.", calculation("25%", "a / b * 100", a="50", b="200"),
     "Of 200 people 50 left. 25 dogs stayed."),
    # The signs that the inputs are given with are not in the evidence: the result is open, and no doubt.
    ("open-signs-leave-a-number-of-the-evidence-found", "It fell by 0.8 percentage points.",
     calculation("0.8", "a - b", a="6.1%", b="5.3%"), "It fell by 0.8 percentage points. The rate was 6.1, then 5.3."),
):
    summed_up(slug, claimed, given, text=text)

# An input with the other sign than the evidence writes, as a loss of 3 for -3, is taken and doubted.
LOSS = "The result went from -$3 million to -$5 million, and the share from -2.5% to -4%."
for slug, claimed, given in (
    ("loss-given-without-its-sign", "The loss grew by $2 million.",
     calculation("$2 million", "b - a", a="$3 million", b="$5 million")),
    ("loss-given-with-its-sign", "The loss grew by $2 million.",
     calculation("$2 million", "a - b", a="-$3 million", b="-$5 million")),
    ("percentage-given-without-its-sign", "The fall was 1.5 percentage points larger.",
     calculation("1.5 percentage points", "b - a", a="2.5", b="4%")),
    ("loss-given-without-its-sign-and-wrong", "The loss grew by $3 million.",
     calculation("$3 million", "b - a", a="$3 million", b="$5 million")),
    ("loss-that-the-evidence-does-not-have", "The loss grew by $2 million.",
     calculation("$2 million", "b - a", a="$4 million", b="$6 million")),
):
    summed_up(slug, claimed, given, text=LOSS)
summed_up("loss-given-with-a-plus-sign", "The loss grew by $2 million.",
          calculation("$2 million", "b - a", a="+$3 million", b="+$5 million"), text=LOSS)
summed_up("number-given-with-a-sign-that-the-evidence-lacks", "The result improved by $8 million.",
          calculation("$8 million", "b - a", a="-$3 million", b="$5 million"),
          text="The result went from $3 million to $5 million. Costs fell by $8 million.")

# Of several calculations for one number, a certain one counts first, then a doubted one, then an open one.
UP = "It rose from 25% to 30%."
DOUBTFUL = calculation("20 pp", "(a - b) / b * 100", a="30%", b="25%")
summed_up("a-certain-calculation-beside-a-doubted-one", "It rose by 20%.", DOUBTFUL,
          calculation("20%", "(a - b) / b * 100", a="30%", b="25%"), text=UP)
STEPS = "Es waren 1.250 % und 1.500 %. Exporte wuchsen um 250 %."
OPEN = calculation("250 %", "(b - a) / 100 * 100", a="1.250 %", b="1.500 %")
summed_up("an-open-calculation-beside-the-number-in-the-evidence", "Es stieg um 250 %.", OPEN, text=STEPS)
summed_up("a-doubted-calculation-counts-before-an-open-one", "Es stieg um 250 %.", OPEN,
          calculation("250 pp", "b - a", a="1.250 %", b="1.500 %"), text=STEPS)

# Digits such as 22.414 are a thousand or a decimal; a text that shows its decimal sign settles it.
GERMAN = "Von 22.414 sind 11.736 und 10.618."
MISSING = calculation("60", "a - (b + c)", a="22.414", b="11.736", c="10.618")
summed_up("thousands-only-by-an-open-reading", "Es fehlen 60.", MISSING, text=GERMAN)
summed_up("thousands-settled-by-a-comma-around-the-quote", "Es fehlen 60.", MISSING,
          text=GERMAN + " Das sind 0,3 %.", words=GERMAN)
summed_up("thousands-settled-by-a-point-around-the-quote", "Es fehlen 60.", MISSING,
          text=GERMAN + " Placebo: 0.5 mg.", words=GERMAN)
summed_up("a-comma-in-the-claim-and-none-in-the-evidence", "Zusammen 2.550.",
          calculation("2.550", "a + b", a="1250", b="1300"), text="There were 1250 and 1300, 0.5 each.")
summed_up("a-comma-in-the-claim-and-in-the-evidence", "Zusammen 2.550.",
          calculation("2.550", "a + b", a="1250", b="1300"), text="Es waren 1250 und 1300, je 0,5.")
summed_up("a-reading-that-divides-by-zero-is-passed-over", "It is 5.",
          calculation("5", "a / (b - c)", a="4,995", b="1,000", c="1"), text="4,995 of 1,000 and 1.")
summed_up("a-reading-that-divides-by-zero-and-no-other-fits", "It is 7.",
          calculation("7", "a / (b - c)", a="4,995", b="1,000", c="1"), text="4,995 of 1,000 and 1.")
summed_up("the-reading-as-written-divides-by-zero", "It is 5.",
          calculation("5", "a / (b - c)", a="4.995", b="1.000", c="1"), text="4.995 of 1.000 and 1.")
summed_up("thousands-of-a-quote-that-may-be-in-a-missing-part", "Es fehlen 60.", MISSING,
          text="Another part.", words=GERMAN, complete=False)

# Letters such as B and M are read as written and as scales; behind money they are scales where that gives the result.
for slug, claimed, given, text in (
    ("two-letters-as-scales", "Together $1.5B.", calculation("1.5B", "a + b", a="1.2B", b="300M"),
     "It was $1.2B, then $300M."),
    ("two-letters-added-as-written", "Together $301.2B.", calculation("301.2B", "a + b", a="1.2B", b="300M"),
     "It was $1.2B, then $300M."),
    ("letters-left-out-of-the-claim", "It rose by $50.", calculation("50", "b - a", a="150", b="200"),
     "It was $150M and then $200M."),
    ("one-letter-written-and-scaled", "That is $3M each.", calculation("3M", "a / b", a="12M", b="4"),
     "It was $12M in 4 quarters."),
    ("a-letter-that-may-be-a-unit", "That is 50 each.", calculation("50", "a / b", a="150 m", b="3"),
     "It was 150 m for 3 of them."),
    ("a-price-and-metres", "That is €0.2k per metre.", calculation("0.2k", "a / b", a="30k", b="150 m"),
     "The pipe cost €30k for 150 m."),
    ("a-factor-of-a-thousand-between-letters", "That is $200 each.", calculation("200", "a * 1000 / b", a="30B", b="150M"),
     "It cost $30B for 150M people."),
    ("a-ratio-of-one-scale", "It is 2 times as much.", calculation("2", "b / a", a="100", b="200"),
     "It was $100M, then $200M."),
    ("letters-that-fit-neither-way", "That is 80%.", calculation("80%", "a / b * 100", a="12", b="15"),
     "It was 12M of 15B."),
    ("too-large-as-a-scale", "Together 3T.", calculation("3T", "a + b", a="1e+250T", b="1T"),
     "It was 1e+250T, then 1T."),
):
    summed_up(slug, claimed, given, text=text)

# A quote that may stand in a part of the source that is not given is no fault of a calculation.
PART = "It went from 120 to 150 then."
for slug, location in (("quote-not-in-the-given-part", None), ("location-not-in-the-given-part", {"hint": "page 7"})):
    for kind, given in (("right", calculation("30", "a - b", a="150", b="120")),
                        ("wrong", calculation("31", "a - b", a="150", b="120")),
                        ("input-missing", calculation("30", "a - b", a="150", b="121"))):
        checked(
            f"{slug}-calculation-{kind}",
            [source("s", "Another part.", complete=False)],
            claim(f"It is {given['result']} more.", quote("s", PART, location), calculations=[given]),
        )


CASES.unreached(
    ("return None", 16),
    "unreachable: _neutral lets only names, whole numbers, + - * /, a leading minus and parentheses through, so "
    "the parser builds no other kind of node",
)
CASES.unreached(
    'return "".join(_ranges_of_marks())',
    "unreachable: no input of check_claims asks for it, only the scripts for passages and proposed searches do",
)


# 2, 3, 4, 7, 10, 12, 24, 52, 60 and 365 may multiply or divide, and the number of inputs may divide.
RUNS = "The runs scored 80, 81.5 and 81.5 in 90 minutes."
for slug, result, expression, inputs in (
    ("a-division-by-an-allowed-factor", "1.5", "a / 60", ["90"]),
    ("a-multiplication-by-an-allowed-factor", "5400", "60 * a", ["90"]),
    ("an-average-of-three-inputs", "81", "(a + b + c) / 3", ["80", "81.5", "81.5"]),
    ("a-division-by-the-count-of-the-inputs", "83", "(a + b + c + d + e) / 5", ["80", "81.5", "81.5", "90", "80"]),
):
    summed_up(f"calculation-with-{slug}", f"It was {result}.",
              calculation(result, expression, **dict(zip("abcde", inputs, strict=False))), text=RUNS)


# ----------------------------------------------------------------------------- two rounds

SEARCH = [source("s", TEAM)]


def two(slug, before, after, sources=SEARCH):
    rounds(slug, before if isinstance(before, list) else [before], after if isinstance(after, list) else [after], sources)


def printing(text, *evidence, name="c", calculations=()):
    return claim(text, *(evidence or [quote("s", PRINT)]), name=name, calculations=calculations)


two("no-claim-in-either-round-is-refused", [], [])
two("all-claims-gone-without-a-finding", printing("3.6 minutes"), [])
two("all-claims-new", [], printing("3.6 minutes"))
two("unchanged-and-fine", printing("3.6 minutes"), printing("3.6 minutes"))
OLD = printing("Printing takes 99 minutes.")
two("number-corrected", OLD, printing("Printing takes 3.6 minutes."))
two("number-weaker-note", OLD, printing("Printing takes 48 minutes."))
two("number-weaker-unclear", OLD, printing("Printing takes 7 minutes."))
two("number-open", OLD, printing("Printing takes 98 minutes now."))
two("number-removed", OLD, printing("Printing is slow."))
two("claim-removed", OLD, [])
two("claim-added", [], printing("Printing takes 99 minutes."))
two("number-that-lost-its-evidence-is-open", OLD, claim("Printing takes 99 minutes."))
two("fewer-numbers-came-than-went", printing("Between 98 and 99 minutes."), printing("It takes 3.6 minutes."))
two("as-many-numbers-came-as-went", printing("Between 98 and 99 minutes."), printing("Between 3.6 and 99 minutes."))
two("a-number-takes-the-place-of-one-of-its-kind", printing("Up 99 % in 98 days."), printing("Up 3.6 in 3.6 days."))
two("a-number-written-once-less-is-still-there", printing("99 and 99"), printing("99 of them"))
two("the-same-numbers-in-another-order", printing("99 and 98"), printing("98 and 99"))
UNKNOWN = claim("x", quote("s", "the printer will be replaced"))
two("quote-corrected", UNKNOWN, claim("x", quote("s", PRINT)))
two("quote-weaker", UNKNOWN, claim("x", quote("s", "complaints")))
two("quote-open", UNKNOWN, claim("x", quote("s", "another invented text")))
two("quote-of-another-source-is-open", UNKNOWN, claim("x", quote("t", "the printer will be replaced")))
two("quote-removed", UNKNOWN, claim("x"))
two("one-of-two-equal-quotes-removed", claim("x", quote("s", "not there"), quote("s", "not there")),
    claim("x", quote("s", "not there")))
two("source-unknown-corrected", claim("x", quote("nope", PRINT)), claim("x", quote("s", PRINT)))
two("evidence-missing-corrected", claim(" "), claim("x", quote("s", PRINT)))
two("evidence-missing-open", claim("x"), claim("y"))
two("evidence-missing-claim-removed", claim("x"), [])
two("evidence-missing-and-the-new-quote-fails", claim("x"), claim("x", quote("s", "not in there at all")))
two("blank-claim-still-blank", claim(" ", quote("s", PRINT)), claim("\n", quote("s", PRINT)))

HERE = "# One\nThe rate is 12 here.\n# Two\nNothing like it.\n"
BOTH = [source("s", HERE), source("t", RATE + " here.")]
TWICE = claim("x", quote("s", RATE, {"hint": "One"}), quote("s", RATE, {"hint": "Two"}))
two("same-quote-at-two-places", TWICE, {**TWICE, "text": "y"}, BOTH)
two("quotes-in-another-order", TWICE, {**TWICE, "evidence": TWICE["evidence"][::-1]}, BOTH)
two("location-dropped-from-a-quote", claim("x", quote("s", RATE, {"hint": "Two"})), claim("x", quote("s", RATE)), BOTH)
two("location-changed-to-one-that-is-not-there", claim("x", quote("s", RATE, {"hint": "Two"})),
    claim("x", quote("s", RATE, {"hint": "Three"})), BOTH)
two("comparison-removed", claim("x", quote("s", RATE, None, ["t"])), claim("x", quote("s", RATE)), BOTH)
two("comparison-open", claim("x", quote("s", RATE, None, ["t"])), claim("x", quote("s", RATE, None, ["t"])), BOTH)
two("comparison-of-a-blanked-quote-is-open", claim("x", quote("s", RATE, None, ["t"])),
    claim("x", quote("s", " ", None, ["t"])), BOTH)
two("comparison-moved-to-a-copy-of-the-quote", claim("x", quote("s", RATE, None, ["t"])),
    claim("x", quote("s", RATE), quote("s", RATE, {"hint": "One"}, ["s", "t"])), BOTH)
two("comparison-kept-beside-another-quote", claim("x", quote("s", RATE, None, ["t"])),
    claim("x", quote("s", RATE), quote("t", RATE, None, ["t"])), BOTH)
two("comparison-with-another-source-instead", claim("x", quote("s", RATE, None, ["u"])),
    claim("x", quote("s", RATE, None, ["t"])), [*BOTH, source("u", "x", complete=False)])

WRONG = calculation("24", "a * 100 / 100 / 1000", a="12")
RIGHT = calculation("12", "a * 100 / 100", a="12")
two("calculations-in-another-order", claim("12 or 24", quote("s", RATE), calculations=[WRONG, RIGHT]),
    claim("24 or 12", quote("s", RATE), calculations=[RIGHT, WRONG]), BOTH)
two("calculation-corrected", claim("12", quote("s", RATE), calculations=[WRONG]),
    claim("12", quote("s", RATE), calculations=[RIGHT]), BOTH)
two("unused-calculation-that-nothing-needs-any-more-is-weaker",
    claim("99 of them", quote("s", RATE), calculations=[RIGHT]),
    claim("Some of them", quote("s", RATE), calculations=[RIGHT]), BOTH)
two("calculation-removed", claim("12", quote("s", RATE), calculations=[WRONG]), claim("12", quote("s", RATE)), BOTH)

GIVEN = [source("s", HERE, complete=False), source("t", HERE)]
AWAY = claim("x", quote("s", RATE, {"hint": "Three"}))
two("location-of-an-incomplete-source-open", AWAY, AWAY, GIVEN)
two("location-of-an-incomplete-source-found", AWAY, claim("x", quote("s", RATE, {"hint": "One"})), GIVEN)
two("location-of-the-whole-source-weaker-in-a-part", claim("x", quote("t", RATE, {"hint": "Three"})), AWAY, GIVEN)

two(
    "every-claim-of-both-rounds-has-a-row",
    [printing("99 or 98", name="a"), printing("x", name="b"), claim("gone", name="c")],
    [claim("new", quote("s", TEAM), quote("s", PRINT), name="d"), printing("x", name="b"), printing("7", name="a")],
)
two(
    "removed-finding-beside-a-problem",
    [OLD, claim("x", name="gone")],
    [printing("Printing takes 98 minutes.")],
)


# What a quote says in words, in another unit or in a form of its own is a doubt.
said("a-share-in-words", "25% of them left.", "One in four of them left.")
said("another-share-in-words", "20% of them left.", "One in four of them left.")
said("a-day-in-words", "It took 24 hours.", "It took a day in all.")
said("another-unit", "It is 25.4 cm long.", "It is 10 inches long.")
said("feet-and-inches", "He is 1.78 m tall.", "He is 5 ft 10 in tall.")
said("a-power-of-ten-in-the-quote", "There are 25,000 of them.", "There are 2.5 × 10⁴ of them.")
said("a-power-of-ten-in-the-claim", "There are 2.5 × 10⁴ of them.", "There are 25,000 of them.")
said("an-era-in-the-claim", "昭和39年に開かれた。", "1964年に東京で開かれた大会だ。")
said("thousands-of-euros-in-the-claim", "Es waren 4.912 T€.", "Es waren 4.912.000 Euro im Jahr.")
said("an-amount-for-another-time", "It makes 100,000 cars a month.", "It makes 1.2 million cars a year.")
said("half-of-a-total", "300 of them left.", "Half of the 600 left.")
said("a-rise-between-numbers-with-one-scale", "It rose by 25%.", "It rose from 1.2 to 1.5 million.")
said("a-year-in-a-century", "It is of the 19th century.", "It was built in 1876 by hand.")
said("a-year-outside-the-part-of-a-century", "It is of the early 19th century.", "It was built in 1887 by hand.")
said("a-century-is-no-sum", "It is of the 16th century.", "It has twelve chapels and four towers of 1450.")
said("words-of-another-size", "It was in 1954.", "There were two hundred guests in 1945.")
checked("a-year-in-a-century-and-another-quote-with-another-year", [source("s", "The church was built in 1750. It was restored in 1876.")],
        claim("It was built in the 19th century.", quote("s", "It was restored in 1876."), quote("s", "The church was built in 1750.")))

# ----------------------------------------------------------------------------- ledger
TEXTS = "withdrawn: the texts in its value were corrected, so the frozen ones no longer hold"
for vector_id in ("FINDINGS:value", "REFUSALS:value", "schemas:all", "_GAPS:value"):
    CASES.retire(vector_id, TEXTS)
for vector_id in ("FINDINGS:corrected-texts", "schemas:corrected-texts", "_GAPS:corrected-texts"):
    CASES.retire(vector_id, TEXTS)
RANGE = "withdrawn: a quote with one side of a range whose numbers have units is a doubt now"
for slug in ("a-range-with-degree-signs", "a-range-with-currency-signs", "a-range-with-currency-signs-and-blanks",
             "a-range-behind-an-abbreviation", "a-range-of-ordinals"):
    CASES.retire(f"check_claims:{slug}", RANGE)
    CASES.retire(f"check_claims:{slug}-normalized", RANGE)
CASES.retire("check_claims:number-words-beside-an-incomplete-source",
             "withdrawn: a number that the quote may have in words is named also beside an incomplete source")
for vector_id in ("FINDINGS:texts-with-ranges-of-units", "_GAPS:texts-with-ranges-of-units"):
    CASES.retire(vector_id, TEXTS)
CASES.retire("check_claims:a-wrong-sum-beside-an-amount-in-words",
             "withdrawn: a word for a number excuses only numbers of its size now, and a thousand is no 4.6 billion")
