"""Conformance cases for ``_core_numbers``: inputs and the intended outcome of each.

The stem reads numbers, percentages, dates and times out of a text, with their places, and says
whether two of them are the same. A value case names no value; capture stores what the basis
returns. Nothing here is refused: what is no number, date or time is simply not returned. Digits
and words are judged by the interpreter's Unicode tables, whose version capture records.
``NumberIndex`` is not a dataclass: the harness builds it as a receiver by name and records no state
of it, so its vectors freeze only what it answers.
Comments say why an input was chosen.
"""

from decimal import Decimal

from tests._conformance_cases import Cases, new, obj

CASES = Cases("_core_numbers")


def D(value):
    return Decimal(value)


# ----------------------------------------------------------------------------- constants
for name in ("SAME", "ROUNDED", "UNCLEAR", "NAMED", "SCALE_WORDS", "OPEN_SCALES", "PERCENT_SIGNS", "PERCENT_WORDS",
             "POINT_WORDS", "MONTHS", "NUMBER_WORDS", "SPACELESS", "RAISED", "OPEN_SCALE", "CURRENCIES", "CURRENCY_CODES", "BEFORE_AMOUNT",
             "BASIS_POINTS", "THOUSANDS"):
    CASES.constant(name)

# ----------------------------------------------------------------------------- Number
CASES.value("Number", "defaults", args=["5", 2, 3, "number", D(5)])
CASES.value("Number", "every-field", args=["1.234 m", 0, 7, "number", D("1.234"), (D(1234),), 3, False, "m",
                                           (D(1234), 0), (D(1),), (D(234),), ("length", D(1)), ((12, 34, None),),
                                           754, ".", True])


# ----------------------------------------------------------------------------- read_numbers
def read(slug, text):
    CASES.value("read_numbers", slug, args=[text])


read("empty", "")
read("no-numbers", "The shop was closed for the whole week.")
read("integers-in-order-with-places", "We sold 24 boxes and 7 crates, then 0.")
read("leading-zeros", "Room 007 and 00.")
read("ordinals-and-units-glued-on", "On the 21st he ran 5km in 24h.")

# Signs.
read("sign-hyphen-minus", "-5 degrees")
read("sign-minus-and-dash-and-plus", "from −5 to –6 or +7")
read("sign-after-a-blank-makes-a-negative", "five -3 and (-4) and [−2]")
read("no-sign-after-a-word-bracket-or-percent", "a-3 b)-4 c]-5 6-7 8%-9%")
read("dash-after-per-mille-is-a-range", "5‰-7‰")
read("only-the-last-of-two-signs", "--5 +-6")
# A carriage return in front of a line feed belongs to the line end; places are those of the text as it is given.
for slug, end in (("windows-line-ends", "\r\n"), ("two-returns-in-front-of-line-feeds", "\r\r\n")):
    read(f"numbers-with-{slug}", "It cost 5\nmillion in 3 March\n2020.\n\n1\n200 of them, 12.4\n%.".replace("\n", end))
read("sign-apart-from-its-digits-is-none", "10 - 3")
read("sign-before-a-currency-sign-counts", "-$3 and $-4")
read("sign-before-every-currency-sign", "\u2212\u20ac5.50, (-\u00a32), +$3, -\u00a54, -\u20bd6, -\u20b97")
read("sign-before-a-dollar-of-a-country", "-US$3 million, \u2212A$3, -C$4, -S$5, -NZ$6, -HK$7")
read("sign-before-a-currency-and-a-point", "-$.5")
read("currency-without-a-sign-is-not-part-of-the-number", "US$3 and US$-3")
read("dash-between-two-amounts-is-no-sign", "$5-$10, a-$10, 5%-$10 and - $10")
# One blank may stand behind the currency. A letter code needs it or stands right in front of the digits.
read("sign-before-a-currency-and-a-blank", "-\u20ac 5, -$\u00a03, -US$\u202f4, -\u00a3\u2009.5 and -USD\u00a06")
read("sign-before-every-currency-code", ", ".join(f"-{code} 2" for code in (
    "USD EUR GBP CHF JPY CNY RMB RUB INR AUD CAD NZD HKD SGD SEK NOK DKK PLN CZK HUF BRL MXN ZAR KRW").split()))
read("currency-code-without-a-sign-is-not-part-of-the-number", "USD 3 and USD -3")
read("full-width-sign-before-a-currency", "\uff0d$3, \uff0b$4 and \uff0d\uff04\uff13")
read("sign-before-a-full-width-currency-sign", "-\uff045, -\uffe16 and \uff0d\uffe5\uff15\uff10\uff10")
read("sign-before-an-amount-with-a-scale", "-CHF 2.5 million and -\u20ac 5 000")
read("sign-apart-from-the-currency-is-lost", "- $3 and - USD 4")
read("sign-two-blanks-or-a-line-break-from-its-amount-is-lost", "-\u20ac  5 and -$\n3")
read("sign-before-what-is-no-currency-code-is-lost", "-usd 3, -ABC 4 and -US $5")
read("a-currency-code-may-touch-the-digits-behind-a-sign", "-USD5")
read("negative-zero", "-0 and -0.0%")

# Grouping and decimal signs.
read("point-decimal", "3.5 and 0.050 and .05")
read("comma-decimal", "3,5 kg")
read("point-without-integer-signed", "-.5 and +.25")
read("comma-groups", "1,200 and 12,000,000")
read("point-groups", "1.234.567 people")
read("comma-groups-point-decimal", "1,234,567.89")
read("point-groups-comma-decimal", "1.234.567,89")
read("apostrophe-groups", "1'200 and 1’000’000")
read("no-break-space-groups", "1\u00a0200 or 12\u202f000,5 or 1\u2009000 or 1\u066c000")
read("plain-blank-groups-are-not-firm", "1 200 roubles")
read("plain-blank-groups-with-a-decimal", "1 000,5")
read("plain-blank-before-four-digits-does-not-group", "in 2020 500 people and 12 34 and 1 0000")
read("arabic-digits-and-decimal-sign", "٣٫٥ and ١٢٣")
read("devanagari-digits", "१२३ लोग")
read("thousand-or-decimal-with-a-point", "1.234")
read("thousand-or-decimal-with-a-comma", "1,234")
read("negative-thousand-or-decimal", "-1.234%")
read("zero-before-three-decimals-is-a-decimal", "0,125 and 0.125")
read("four-digits-before-a-comma-is-a-decimal", "1234,567")
# What the other numbers of a text show of its decimal sign.
read("text-with-a-point-decimal", "1.234 and 0.5")
read("text-with-a-comma-decimal", "1.234 and 0,5")
read("text-with-both-decimal-signs", "1.234 and 0.5 and 0,5")
read("comma-groups-show-a-point-decimal", "1.234 and 1,000,000")
read("point-groups-show-a-comma-decimal", "1,234 and 1.000.000")
read("grouped-decimal-shows-the-sign", "1.234 and 2,000.5")
read("four-decimals-show-the-sign", "1,234 and 2.0000")
read("a-comma-grouped-number-under-a-point-decimal", "1,234 and 0.5")
# Digits that are no number.
read("version-is-no-number", "release 3.14.7 and 1.234.56")
read("bad-mix-of-signs-is-split-at-commas", "12,34.5 and 1,234.567.890")
read("split-fields-keep-their-signs", "-12,34.5 then +1,23,456")
read("empty-fields-of-a-split-are-skipped", "0.123.456 and ,5,120")
read("digits-at-the-limit", "1234567890123456789012345678")
read("digits-over-the-limit", "12345678901234567890123456789")
read("too-many-digits-in-commas-reads-the-fields", "1234567890123456789012345,6789")

# Percent and points.
read("percent-signs", "12% or 12 % or 12％")
read("percent-words", "12 percent, 13 Percent, 14 per cent, 15 pct, 16 Prozent, 17 pour cent, 18 pourcent")
read("percent-words-russian", "1 процент, 2 процента, 5 процентов")
read("per-mille", "5‰ and 12,5 ‰")
read("percentage-points", "2.4 percentage points, 1 percentage point, 3 pp and 4PP")
read("percent-words-spanish", "3 por ciento, 4 Por Ciento")
read("point-words-german-french-spanish", "1 Prozentpunkt, 2 Prozentpunkte, 3 Prozentpunkten, 4 point de pourcentage, "
     "5 points de pourcentage, 6 punto porcentual, 7 puntos porcentuales")
read("point-words-russian", "1 процентный пункт, 2 процентных пункта, 5 процентных пунктов, 3 процентного пункта, "
     "4 процентными пунктами, 6 процентным пунктам, 7 процентном пункте")
read("point-abbreviation-russian", "3,5 п.п. и 4 п. п. в год")
read("point-abbreviation-needs-its-points", "3,5 п.п или 3,5 пупс")
read("point-word-must-end", "3 Prozentpunktes and 3 points")
# "pp" is also how pages are written.
read("pages-read-as-points", "see 12 pp.")
read("percent-word-must-end", "12 percentage of them")
read("unit-behind-a-hyphen-is-read", "a 5-percent and 5-million plan")
read("unit-on-the-next-line-is-read", "up 5\npercent")
read("unit-two-blanks-away-is-not-read", "5  %")

# Scale words and letters.
read("scale-words-english", "2 thousand, 2.4 million, 3 Billion, 1 trillion")
read("scale-words-russian", "5 тысяч, 2,4 млн, 3 млрд, 1 трлн")
read("scale-word-abbreviated-with-a-point", "7 тыс. рублей")
read("scale-word-must-end", "5 millionaires")
read("scale-words-german", "3 Millionen")
read("scale-words-french", "2 milliards")
read("scale-words-spanish", "6 millones")
read("scale-word-spanish-of-two-words", "3 mil millones")
# "3 mil" is 3000 in Spanish and 3 million in English.
read("mil-alone-is-no-scale", "3 mil")
# A German "Billion" is read as the English one, its plural as the German number.
read("billion-and-its-german-plural", "1 Billion and 2 Billionen")
read("scale-word-negative-thousand-or-decimal", "-1.234 million")
read("scale-word-comma-reading", "1,234 million")
read("scale-letters-stay-open-but-behind-money", "$50M, 3 k, 4 K, 2.4 m, 7 b, 1 t, 2 tn, 6 mn")
read("scale-abbreviations-are-scale-words", "3 Tsd, 9 Mio, 4 mln, 5 MRD, 8 bn, 6 bln")
read("scale-letter-must-end", "5 km and 5 m3 and 5 m²")
read("digits-beside-half-width-katakana", "\uff715\uff72")
read("digits-beside-an-ideograph-past-the-basic-plane", "\U0002000b24")
read("scale-characters", "1.2億, 3万元, 5百万, 2千万, 4百, 6千, 7萬, 8百萬, 9千萬, 3亿")
read("scale-letter-with-thousand-or-decimal", "1.234k")

# Exponents, powers and fractions.
read("exponent", "1e5 or 2E3")
read("exponent-signed", "1.5e-3 and 1.5E+3 and 1.5e−3")
read("exponent-signed-with-a-unit-behind", "1.5e-3s")
read("exponent-without-a-sign-with-letters-behind-is-a-name", "5e3a")
read("exponent-of-four-digits-is-a-name", "1.5e-1234 and 2e1234")
read("exponent-with-a-percent", "2e2%")
read("power-superscript", "10² cells")
read("power-negative-superscript", "10⁻³ and 10⁺²")
read("power-caret", "10^6 and 2^{10} and 10^-3 and 10^−3 and 2^+3")
read("power-of-a-negative-number", "-2²")
read("power-of-four-digits-is-not-read", "10^2026 and 10¹²³⁴")
read("power-of-three-superscripts", "10¹²")
read("power-zero-to-zero-has-no-other-reading", "0^0")
read("power-that-is-infinite-has-no-other-reading", "0^-1")
read("power-of-a-large-number", "9999999999999999999999999999^999 and 10^999")
read("power-with-a-unit-behind", "10² m")
read("exponent-without-a-sign-before-a-power-is-a-name", "2e3²")
# An exponent counts for every reading. Per mille divides the value but not the other readings.
read("other-reading-of-a-power-takes-the-exponent", "2e+3²")
read("other-reading-of-a-scale-takes-the-exponent", "1.5e3 million and 1.5e3 m")
read("thousand-or-decimal-with-an-exponent", "1.234e3 and 1,234e3")
read("other-reading-of-per-mille-is-not-divided", "1.234‰")
# A fraction that a decimal can be is a part of the value, another one stands behind it.
read("fraction-characters", "3½ cups and 2¾")
read("fraction-negative", "-3½")
read("fraction-that-no-decimal-is", "3⅓ cups")
read("caret-that-is-no-power", "10^n")
read("name-behind-a-caret-or-letters", "10^ and 120x80 and 1m2")

# Rows of a CSV file or a list.
read("row-between-fields", "INV,5,120,USD")
read("row-of-numbers", "10,20,30")
read("row-in-brackets", "[5,120]")
read("row-after-a-comma", ",5,120")
read("row-before-a-closing-bracket", "5,120] and")
read("row-before-a-further-field", "5,120,x")
read("comma-and-a-blank-is-no-row", "5,120, and")
read("comma-at-the-end-is-no-row", "5,120,")
read("parentheses-make-no-row", "(5,120)")
read("four-digits-make-no-row", "[1234,567]")
read("row-with-signs", "x,-5,120,USD")
read("row-with-a-plus", "[+5,120]")
# The fields of a row lose what stands behind the last one.
read("row-drops-a-percent-sign", "10,20,30%")
read("row-drops-a-scale-word", "x,5,120 million")
# With decimals the commas mostly group thousands: a field or the end of the line must stand on both sides.
read("row-with-a-decimal-field", "INV,5,119.6,USD")
read("row-with-a-decimal-field-at-the-end", "INV,3,125.00")
read("row-with-a-decimal-field-at-a-line-start", "a\n5,120.5,b")
read("row-with-a-decimal-field-before-a-crlf", "b,5,120.5\r\na")
read("row-with-a-decimal-field-and-a-sign", "a,-5,120.5,b")
read("row-with-a-currency-and-a-sign", "a,-$5,120,b")
read("decimals-in-brackets-group-thousands", "[5,120.5] and [5,120.5, 6]")
read("decimals-after-a-blank-group-thousands", "x 5,120.5,y and 5,120.5,not")
read("decimals-alone-on-a-line-group-thousands", "1,234.50\nnext")
read("decimals-before-a-comma-and-a-blank-group-thousands", "5,120.5, that is")

# Names, addresses, markers.
read("digits-in-names", "GPT-4, H2O, dom1, v1.2.3, 4f3a, PO-2101, model‐7 and x‑9")
read("digits-after-an-en-dash-are-read", "GPT–4")
read("year-behind-a-hyphenated-prefix-is-a-number", "in mid-2020 and the post-2008 years")
read("digits-glued-to-an-abbreviation-are-no-number", "ca.500, Rs.500, No.5")
read("digits-after-two-points-are-read", "wait..5")
read("point-digits-inside-a-name-are-no-number", "a.5 and a-.5")
read("digits-beside-spaceless-letters-are-read", "共5人と合計24")
read("web-addresses-are-blanked", "See https://example.org/2020/05 and ftp://10.0.0.1:21/x, then 7.")
read("web-address-in-capitals-is-blanked", "HTTPS://EXAMPLE.ORG/5")
read("address-ends-at-chinese-text", "见https://e.org/a81，北方99分")
read("address-scheme-of-31-characters", "abcdefghijklmnopqrstuvwxyzabcde://x/5")
read("address-scheme-of-32-characters", "abcdefghijklmnopqrstuvwxyzabcdef://x/5")
read("address-without-a-scheme-is-read", "www.example.org/5")
read("list-markers", "1. Add 5\n2) Cut 6\n  12. Sew 7")
read("heading-markers", "## 3. Goal 7\n## 4 Next\n### 2.1 Part\n#6 seed")
read("dotted-section-number-as-a-marker", "3.1. Scope of 9")
read("marker-without-a-blank-is-a-number", "1.x")
read("marker-of-four-digits-is-a-number", "2024. It rained")
read("heading-with-a-year", "# 2024 report")
read("number-and-point-inside-a-line", "We had 5. Then 6) more")
read("markers-after-crlf", "1. a\r\n2. b 3\r\n")
read("tab-and-non-ascii-around-numbers", "Ø\t42\té")
read("lone-surrogate-beside-a-number", "\ud800 5 \udc00")

# Full-width digits and signs.
read("full-width-integer-and-percent", "共１２％と３４人")
read("full-width-comma-between-two-numbers", "１０，２０ and 3，5 and 共5，另300人")
read("full-width-comma-before-four-digits", "１，２３４５")
read("full-width-point-at-the-end-of-a-number", "第１．次")
read("full-width-point-between-half-and-full-width", "1．１")
read("full-width-point-between-half-width-digits-inside-a-line", "は1．10")
read("full-width-point-inside-a-line-is-a-decimal", "は１２．５％")
# Behind the first number of a line the point may be the marker of a list.
read("full-width-point-behind-the-first-number-of-a-line", "１．１０人")
read("full-width-point-behind-the-first-number-of-a-later-line", "は\n\u3000１２．５％")
read("full-width-point-behind-eight-blanks", "        １．５")
read("full-width-point-behind-nine-blanks", "         １．５")
read("full-width-point-behind-a-zero-is-a-decimal", "０．６２")
read("full-width-point-behind-three-digits-is-a-decimal", "１２３．５")
read("full-width-marker-before-a-grouped-number", "１．５，０００人")
read("full-width-marker-before-a-grouped-number-with-an-ascii-comma", "１．５,000人")
read("full-width-comma-after-one-digit-is-no-group", "１．５，０人")
read("full-width-marker-before-a-year", "１．2024年")
read("full-width-point-twice", "１．２．３")
read("full-width-thousand-or-decimal", "１．２３４人")
read("full-width-digits-at-the-limit-behind-a-point", "１．" + "２" * 27)
read("full-width-digits-over-the-limit-behind-a-point", "１．" + "２" * 28)
read("full-width-minus-between-digits", "１－５")
# The stem's own mark for an open point is an ordinary character in a text.
read("own-mark-in-a-text", "1\ufdd02 and １．２\ufdd03")
read("non-ascii-text-without-full-width-signs", "Grüße 5")

# Dates in digits.
read("date-year-first", "on 2026-12-25 and 2026/1/5")
read("date-year-first-before-a-time", "2026-12-25T09:15:00Z")
read("date-year-first-before-a-t-without-digits", "2026-12-25Tx and 2026-12-25T")
read("date-behind-its-own-sign-is-none", "-2026-12-25 and /2026/12/25")
read("date-year-first-followed-by-more", "2026-12-25-1 2026-12-25x 2026-12-25_ 2026-12-251")
read("date-year-first-with-points-is-no-date", "2026.12.25")
read("date-day-first-with-points", "25.12.2026 and 5.1.2026")
read("date-with-slashes-has-two-readings", "03/04/2026")
read("date-with-slashes-of-equal-day-and-month", "04/04/2026")
read("date-with-slashes-month-first", "12/25/2026")
read("date-with-slashes-that-continue", "5/12/2026/1 and 1/5/12/2026")
read("date-with-hyphens-day-first-is-no-date", "25-12-2026")
read("date-two-digit-year", "25.12.26 and 01.12.26.")
# Two digits from 69 on are of the last century, those from 30 to 68 can be too.
read("date-two-digit-year-of-the-last-century", "24.12.85")
read("date-two-digit-year-at-the-turn-of-the-century", "24.12.68, 24.12.69 and 01.01.00")
read("date-two-digit-year-needs-two-digits-each", "1.12.26")
read("date-two-digit-year-followed-by-more", "01.12.26.1 and 01.12.26x")
read("date-inside-a-name", "x25.12.2026 and 25.12.2026x and _1.12.2026 and .1.12.2026")
read("date-month-out-of-range", "2026-13-25 and 2026-00-05 and 31.13.2026")
read("date-day-out-of-range", "32.12.2026 and 2026-12-00 and 2026-12-32")
read("date-day-the-month-does-not-have", "31.02.2024")
read("date-that-looks-like-a-version", "10.10.10")
read("date-beside-chinese-letters", "截至2026-12-25日と25.12.2026に")
read("date-before-a-year-mark-is-none", "1/5/2026年")

# Times.
read("time-with-and-without-seconds", "at 14:30 and 09:15:04")
read("time-with-a-fraction-of-a-second", "10:15:04.250 sharp")
read("time-halves", "2:30 pm, 12:05 a.m., 12:00 PM, 9:00am")
read("time-hour-limits", "0:05 and 24:00 and 24:59 and 25:00")
read("time-minute-and-second-limits", "10:59 and 10:60 and 10:15:60 and 10:15:61")
read("time-half-limits", "1:05 am and 12:05 pm and 13:05 am and 0:05 am")
read("time-of-three-digit-hour", "100:05 and 012:05")
read("time-inside-a-name-or-a-ratio", "x10:15 _10:15 a:10:15 1.10:15 xT10:15")
read("time-followed-by-more", "10:15:04:05 and 10:150")
read("time-beside-japanese-letters", "午前10:15に")
read("ratio-that-reads-as-a-time", "a scale of 1:10")

# Dates with the name of a month: English.
read("day-month-year", "25 December 2026")
read("day-ordinal-of-month", "25th of December, 2026")
read("month-day-year", "Dec 25, 2026 and May 5th 2026")
read("month-and-year", "in May 2020, in Sept. 2020 and in June of the year")
read("day-and-month", "25 December and May 24")
read("month-alone-is-no-date", "It was May.")
read("month-name-in-capitals-or-small-letters-is-none", "DECEMBER 2020 and december 2020")
read("month-name-inside-a-word", "XMay 5, x_May 5, Mayor 5, May5")
read("day-before-out-of-range", "32 May 2020 and 0 May")
read("day-after-out-of-range", "May 32 and May 0")
read("day-before-a-month-wins-over-the-one-behind", "12 May 13")
read("day-behind-a-decimal-is-none", "3.5 May and 1,5 June 2020")
read("day-two-blanks-before-of", "25th  of May")
read("day-two-blanks-behind-of-is-none", "25th of  May 2020")
read("day-behind-a-colon-or-inside-a-name-is-none", "7:12 May 2020 and v5 June 2020")
read("number-behind-may-that-is-no-day", "In May 5,000, in May 2.5 mm, in May 5% and in May 5 million came")
read("day-behind-may-before-a-word", "In May 5 people and May 5 millionaires")
read("comma-year-behind-a-day", "May 5,2020")
read("year-of-five-digits-is-none", "5 May 20201")
read("year-three-blanks-away-is-none", "May   2020")
read("year-behind-a-comma-and-two-blanks", "May,  2020 and June,   2021")
# The point behind the whole name of a month ends a sentence, that of a short name does not.
read("full-stop-after-a-whole-month-name-ends-a-sentence", "He left in May. 2019 was hard.")
read("full-stop-after-a-day-and-month-ends-a-sentence", "It ends on 5 May. 2019 was hard.")
read("full-stop-after-a-month-is-not-part-of-the-date", "It is due on 5 May.")
read("no-day-behind-a-month-that-ends-a-sentence", "in June. 5 came")
read("full-stop-after-a-month-in-other-languages", "am 8. Mai. 2019, 5 März. 2019, in Juni. 2019, июля. 2019")
read("short-names-keep-their-point", "Sept. 2019, Mar. 2019, Jun. 5, 2019, Dez. 2019, янв. 2019, janv. 2019")
# A short name that is listed in small letters keeps its point with a capital too.
read("capitalised-short-name-keeps-its-point-and-year", "Janv. 2020, Окт. 2020, Dic. 2020 and 5 Déc. 2020")
# A year is from 1000 to 2999.
read("years-at-both-ends", "May 999, June 1000, July 2999, August 3000")
read("count-behind-a-month-is-read-as-a-year", "In May 1500 people came. We met in March, 1200 came.")
read("abbreviated-month-with-a-point", "5 Mar. and Mar. 5 and Dec. 2020")
read("name-of-a-mission", "NASA's Mars 2020")
read("french-planet-with-a-day", "5 Mars 2020")
read("month-and-time", "May 24 10:13 and at 10:15 May 2020")
read("month-after-a-date", "25.12.2026 May 2020")
read("month-between-chinese-dates", "5 May 2025年8月")

# German days, with a point.
read("german-day-month-year", "am 25. Dezember 2026")
read("german-day-without-a-year", "am 08. Mai.")
read("german-shared-month-needs-a-year", "Am 8. April und am 8. April 2024")
read("german-shared-month-abbreviated", "am 8. Jan. 2024 und am 8. Sept 2024")
read("german-point-before-another-language", "It fell. 8. enero, 8. may, 8. mai")
read("german-day-out-of-range", "am 32. Mai 2024")
read("german-month-without-a-point-behind-the-day", "am 8 Mai 2024")
read("german-day-after-an-english-word", "It fell to 8. April 2024 was better.")
read("english-word-within-a-hundred-before", "the" + " x" * 48 + " 8. April 2024")
read("english-word-further-than-a-hundred-before", "the" + " x" * 49 + " 8. April 2024")
read("english-word-within-sixty-behind", "8. April 2024" + " x" * 28 + " the")
read("english-word-further-than-sixty-behind", "8. April 2024" + " x" * 29 + " the")
read("capitalised-english-word-does-not-count", "The 8. April 2024 The")
read("list-of-numbers-before-a-german-day", "Scores were 12, 10, 8. April 2024")
read("german-only-month-after-an-english-word", "fell to 8. Mai 2024")
# At the start of a line the day can be the number of a list item.
read("german-day-behind-the-item-before", "7. x\n8. Mai 2024")
read("german-day-before-the-item-behind", "8. Mai 2024: A\n9. x")
read("german-day-without-a-year-as-an-item", "7. x\n8. Mai")
read("german-day-as-an-item-behind-the-same-number", "1. Januar 2024: A\n1. Mai 2024")
read("german-day-behind-an-item-two-numbers-before", "6. x\n8. Mai 2024")
read("german-days-that-are-items-of-one-list", "1. Januar 2024: A\n\n2. Februar 2024: B\n7. Mai: C")
read("german-day-items-further-in-are-passed-over", "1. Januar 2024: A\n   1. a\n   2. b\n2. Februar 2024: B")
read("german-day-in-headings", "## 1. Januar 2024\n### 5. a\n## 2. Februar 2024")
read("german-day-with-a-tab-indented-item-between", "1. a\n\t3. b\n2. Februar 2024")
read("german-day-behind-a-heading-mark", "ab\n## 8. Mai 2024")
read("german-day-behind-an-item-with-a-bracket", "7) x\n\n ## 8. Mai 2024")
read("german-day-inside-a-line-is-no-item", "7. am 8. Mai 2024")
read("german-day-behind-eight-blanks-is-an-item", "7. x\n        8. Mai 2024")
read("german-day-behind-nine-blanks-is-no-item", "7. x\n         8. Mai 2024")
read("german-day-two-thousand-after-the-item", "7. " + "x" * 1996 + "\n8. Mai 2024")
read("german-day-more-than-two-thousand-after-the-item", "7. " + "x" * 1997 + "\n8. Mai 2024")
read("german-im-before-an-english-month", "Im April 20 Fälle, im April 20, In April 20, Tim April 20")
read("month-first-only-in-english", "Im Mai 20 Fälle, en mayo 20 casos")

# Other languages.
read("russian-dates", "25 декабря 2026, 25-го декабря, в ноябре 2018, янв. 2020")
read("spanish-dates", "8 de abril de 2024, noviembre de 2018, mayo del 2019, 8 de abril")
read("french-dates", "1er juin 2019, 5 août 2025, mars 2020, janv. 2020")
read("capitalised-form-of-a-small-name", "Mai 2020, Août 2020, Январь 2020")
read("month-of-a-language-not-listed", "8. června 2020")
read("cjk-full-date", "2025年8月5日 and 2025年 8月 5日")
read("cjk-year-and-month", "2025年8月")
read("cjk-month-and-day", "8月5日に")
read("cjk-month-alone-is-no-date", "8月だけ")
read("cjk-year-alone-is-no-date", "2025年")
read("cjk-out-of-range", "13月5日 and 0月5日 and 8月32日 and 2025年13月")
read("cjk-day-zero-is-no-date", "8月0日 and 2025年8月0日")
read("cjk-year-of-five-digits", "12025年8月")
read("cjk-full-width", "２０２５年８月５日")
read("cjk-date-before-a-time", "2025年8月5日 10:30")
read("cjk-date-behind-a-time", "10:30 2025年8月")
read("cjk-month-overlapping-a-time", "10:12月5日")
read("cjk-date-overlapping-a-date-in-digits", "8.5.2019年3月")
read("several-kinds-in-one-text", "On 2026-12-25 at 14:30 we sold 12% more, about 2.4 million.")


# Times of day that a word or a letter shows.
read('time-german', 'um 8.30 Uhr')
read('time-german-minutes-behind-the-word', 'um 8 Uhr 30, dann')
read('time-german-a-count-behind-the-word-is-no-minute', 'um 8 Uhr 30 Gäste')
read('time-french', 'à 14h05')
read('time-spanish', 'a las 19.30 horas')
read('time-spanish-hours-alone-can-be-a-length', '19.30 horas')
read('time-english-half-of-the-day', 'at 7 p.m. and 7.30pm')
read('time-english-o-clock', "at 8 o'clock")
read('time-four-digits-with-a-zero-in-front', 'at 0915 hours')
read('time-four-digits-that-count-hours', '1430 hours')
read('time-japanese', '午後2時30分に')
read('time-chinese', '下午2点半')
read('time-chinese-points-of-a-score-are-none', '5点 and 98点')
read('time-russian', 'в 7 часов вечера')
read('time-hour-or-minute-out-of-range', '25 Uhr, 8.75 Uhr and 13 pm')
read('time-am-as-a-german-word', 'waren 7 am Ende')
read('time-am-in-english', 'at 7 am Monday')
read('time-with-a-colon-before-the-german-am', '13:15 am Montag')
read('a-count-beside-a-part-of-the-day', 'We had 7 in the morning')
# The part of the day says which half it is.
read('time-in-the-evening', 'um 7 abends')
read('time-at-night', '夜12時 and 10 Uhr nachts')
read('two-times-share-a-word', '8 bis 18 Uhr')
read('two-times-share-a-part-of-the-day', 'from 10 to 6 p.m. and 7 to 9 p.m.')
read('time-of-either-half-of-the-day', '2:30, 14:30, 02:30 and 24:00')
read('time-of-minutes-and-seconds', 'in 1:40.91')
# Digits that stay a number and may be a time or a length of time.
read('number-that-may-be-a-time', 'at 8.30 and at 8')
read('number-with-a-unit-or-currency-is-no-time', '7.30 euros, at 8 kg and $8.30')
read('length-of-time-in-several-parts', 'in 2h 03m 23s')
read('length-of-time-japanese', '1時間30分')
read('two-numbers-of-a-result-may-be-a-time', '24-22 and 1 to 20')
# Units behind numbers.
read('unit-of-length-in-each-language', '5 km, 6 Metern, 7 mètres, 8 metros, 9 метров, 10メートル, 11公里')
read('units-of-the-other-measures', '1 kg, 2 l, 3 m², 4 ha, 5 days, 6 months, 7 years, 8 GB, 9 kW, 10 kWh, 11 GHz, 12 ms')
# One unit of each size, so that no size of the table can change unnoticed.
read("every-size-of-length-units", "1 nm, 2 µm, 3 mm, 4 cm, 5 m, 6 km")
read("every-size-of-mass-units", "1 µg, 2 mg, 3 g, 4 kg, 5 t")
read("every-size-of-volume-units", "1 ml, 2 cl, 3 l, 4 m³")
read("every-size-of-area-units", "1 m², 2 ha, 3 km²")
read("every-size-of-time-units", "1 ms, 2 s, 3 min, 4 h, 5 days, 6 weeks")
read("every-size-of-months-units", "1 month, 2 years")
read("every-size-of-data-units", "1 kB, 2 MB, 3 GB, 4 TB, 5 PB")
read("every-size-of-power-units", "1 kW, 2 MW, 3 GW, 4 TW")
read("every-size-of-energy-units", "1 kWh, 2 MWh, 3 GWh, 4 TWh")
read("every-size-of-frequency-units", "1 kHz, 2 MHz, 3 GHz")
read('unit-shared-by-a-range', '90–120 minutes')
read('unit-that-belongs-to-something-else', '5 km·h, 5 kmh, 5 m^2 and 5 minus 3')
read('a-letter-behind-an-amount-of-money-is-its-scale', '$5 m and 5 m euros')
# Numbers that several signs make up, and fractions.
read('composed-japanese-numbers', '1兆2,300億 and 3万5000人')
read('composed-number-negative', 'は -3万5000')
read('parts-that-make-no-composed-number', '2万5, 3万20000, 3万2024年')
read('whole-number-and-fraction-with-a-blank', '3 ½ and 1 1/2 cups')
read('fraction-alone', 'add ½ cup, -¾')
read('endless-fraction-alone', '⅓ of it')
read('basis-points', '25 basis points')
read('basis-points-german', '25 Basispunkte')
read('open-scales-of-a-trillion', '1.2兆 and 3万亿')
# Lists. 8,6 is a decimal. In brackets, behind "CI", or in front of "and" and a larger number, such
# digits are a list, or can be one, and have no certain value.
read('digits-with-a-comma-that-may-be-a-list', '8,6')
read('list-in-square-brackets', 'trials [12,15]')
read('list-before-and', 'Groups 1,2 and 3')
read('digits-that-do-not-go-up-are-no-shown-list', 'rows 8,6 and 9')
read('indian-grouping-read-as-a-row', '12,50,000')
read('decimal-sign-shown-by-the-text', '1.500 and 0,5')
read("two-fields-that-can-group-are-no-list", "1,200 and 300")
read("a-list-needs-a-larger-number-behind-and", "Groups 5,6 and 4")
read("a-list-shows-no-decimal-sign", "1.234 and [12,15]")
read("a-signed-amount-is-no-time", "-\u20ac5.50, -$8.30, -USD 7.45, \u2212 \u20ac 8.30 and -US$8.30")
read("a-date-and-a-time-word-behind-it", "on 2026-12-05 at 5 p.m.")
read('list-in-brackets-with-a-sign', '95% CI [-12,15]')
read('unit-interval-is-a-list', 'the range [0,1]')
read('pair-in-round-brackets', '(12,15)')
# In round brackets a pair that does not rise, or starts at 0, is a decimal where a decimal comma shows.
read('falling-pair-in-round-brackets-alone', '(74,3)')
read('falling-pair-in-round-brackets-beside-a-decimal', '(74,3); 1,5')
read('pair-that-ends-in-zero-is-a-decimal', '(45,0)')
read('pair-with-a-percent-sign-inside-square-brackets', 'CI [12,15 %]')
read('pair-with-a-percent-sign-in-round-brackets', '(12,15%)')
read('pair-with-a-currency-word-in-round-brackets', '(12,15 Euro)')
read('interval-behind-a-confidence-word', '95% CI 12,15')
read('first-bound-of-an-interval-is-a-decimal', 'KI 1,2–3,4')
read('french-outward-brackets', ']3,5[')
read('brackets-of-a-reference-close-nothing', '(12,15 [3])')
read('pair-with-a-zero-in-front-of-the-second-is-a-decimal', '[12,05]')
read('thousands-called-like-a-function-are-two-numbers', 'F(3,120) = 4.2')
read('thousands-in-brackets-stay-one-number', 'the town (3,120)')
read('fields-of-four-digits-in-brackets-are-a-list', '[1234,1235]')
read('fields-of-five-digits-are-no-list', '[12345,12346]')
read('list-before-and-under-a-decimal-comma', 'Gruppen 1,2 und 3 stiegen um 2,5 %')
read('no-list-behind-between', 'zwischen 1,25 und 30 Euro')
# A unit has to follow a comma or an "and" for it to join two numbers into one length of time.
read('hours-behind-a-comma-are-hours', 'walks of 2 h, 3 h and 4 h')
read('a-count-behind-a-comma-is-no-minute', '2 h, 30 patients')
read('minutes-behind-a-comma-with-their-unit', '2 h, 5 min')
read('time-of-noon-in-russian', 'в 3 часа дня, в 11 часов дня')
read('twelve-and-one-beside-a-part-of-the-day', '12 in the morning, 12 in the afternoon, 1 in the evening')
read('minutes-and-seconds-may-be-a-time', 'in 3 min 45 s')
read('minutes-or-seconds-past-59-make-no-time', '2 h 75 min and 3 min 75 s')
read('hours-minutes-and-seconds-with-a-decimal', 'It took 7 h 25 min 32.5 s.')
read('minutes-and-seconds-with-a-decimal', 'It took 50 min 39.3 s.')
read('time-with-a-fraction-out-of-range', '61:00.5 and 1:60.5')
read('minutes-written-in-two-ways-are-no-number', '8.30h15')
read('first-of-two-shared-times-past-24-is-none', '30 bis 18 Uhr')
read('a-date-is-read-before-the-time-word-behind-it', "2026-1-2 o'clock")

# A scale word or a percent word may stand behind a hyphen, a single letter may not.
read('hyphen-before-a-scale-word', 'the $5-million plan')
read('hyphen-before-a-scale-word-behind-decimals', 'a $1.9-trillion package')
read('hyphen-before-a-german-scale-word', '5-Millionen-Programm')
read('hyphen-before-a-scale-abbreviation', 'das 3-Mio.-Euro-Projekt')
read('hyphen-before-a-scale-word-and-an-age', 'a 5-million-year-old rock')
read('hyphen-before-a-percent-word', '5-Prozent-Anteil')
read('no-break-hyphen-before-a-scale-word', '5‑million')
read('dash-before-a-scale-word-is-no-hyphen', '5–million')
read('hyphen-before-a-single-letter', 'a 5-m boat and a 5-k run')
read('hyphen-before-a-longer-word', 'a 5-millionth part')
read('range-joined-by-hyphens', 'the 5-to-7-million plan')
read('word-joined-by-hyphens-to-digits', 'a-to-7 guide')

# A currency code right in front of the digits, but not one that mostly makes a name with them.
read('currency-code-that-touches-its-amount', 'EUR5 million')
read('currency-code-on-either-side-of-the-digits', 'USD100 and 100USD')
read('currency-code-behind-a-minus-sign', '−EUR5.5 million')
read('currency-code-before-groups-and-in-brackets', 'CHF1,200 (GBP7)')
read('every-currency-code-that-may-touch-digits', 'USD2 EUR2 GBP2 CHF2 JPY2 CNY2 RMB2 RUB2 INR2 AUD2 NZD2 HKD2 SGD2 SEK2 NOK2 PLN2 CZK2 HUF2 MXN2 KRW2')
read('currency-codes-that-make-names', 'CAD2024, DKK1, ZAR1 and BRL49653')
read('letters-that-are-no-currency-code', 'eur5, XEUR5, EURO5, IUSD100 and USDA100')
read('amount-behind-a-code-is-no-time', 'EUR8.30')

# A year from 1800 to 2099 may stand behind a prefix and a hyphen.
read('year-behind-every-prefix', 'mid-2021, Mid-2022, early-2023, late-1999, pre-1800, post-2008 and mi-2024')
read('hyphen-behind-a-name-with-digits', 'COVID-19, Expo-2020 and Boeing-747')
read('word-that-ends-like-a-prefix', 'amid-2021')
read('prefix-before-what-is-no-year', 'mid-20, mid-20210, mid-3021, pre-1700 and mid-2021.5')

# Behind an amount of money the letters k, m, mn, b, bn, t and tn are scales.
read('letter-scale-behind-a-currency-sign', '$4.9m')
read('letter-scale-behind-a-code-and-a-blank', 'EUR 1.2 bn')
read('letter-scale-behind-a-signed-sign', '-£2.4tn')
read('letter-scale-of-thousands-behind-a-code', 'USD100K')
read('letter-scale-before-a-currency', '45 M€ and 5 m euros')
read('letter-scale-before-a-slash', '€5m/year')
read('letter-before-a-power-is-a-unit', '€5 m²')
read('letter-before-a-blank-and-a-slash', '€5 m / year')
read('letter-before-per', '€30 t per hour')
read('letter-that-starts-a-word', 'a $20 T-shirt and $20 B&B')
read('two-letters-that-are-no-scale', '$4.9mm')
read('letter-before-a-code-with-its-own-amount', '100 m CHF 5')

read('fraction-without-an-end-with-a-sign', '-⅔')
read('fraction-without-an-end-behind-a-number', '2 ⅓')
read('fraction-without-an-end-with-a-scale', '⅓ million')
read('composed-numbers-that-overlap', '２ 1/3 ½3')
read('date-two-digit-year-from-30-on-can-be-either', '01.01.29 and 01.01.30')
read('date-two-digit-year-of-no-day', '31.13.58')
read('billion-in-small-letters-is-one-size', '1 billion')

read('currency-code-before-the-sign', 'USD-5')
read('every-letter-that-is-a-scale-behind-money', '$2k, $3m, $4mn, $5b, $6t and $7tn')
read('every-word-that-keeps-a-letter-a-unit', '$2 m per, $3 m pro, $4 m par, $5 m por, $6 m je, $7 m за')
read('every-sign-that-keeps-a-letter-a-unit', '$2 m-s, $3 m&m, $4 m.p.h., $5 m ·s, $6 m ³')
read('letter-on-the-next-line-is-no-scale', '$5\nm')

read('every-fraction-without-an-end', '⅐ ⅑ ⅓ ⅔ ⅙ ⅚')

read('year-behind-a-prefix-in-capitals', 'MID-2021 and Early-1999')
read('longer-word-in-capitals-is-no-prefix', 'AMID-2021')
read('second-amount-behind-to', 'the 5-million-to-9-million plan')
read('number-behind-a-scale-word-and-to', 'a million-to-1 chance')
# A capital T in front of a currency is mostly a thousand, behind one a trillion.
read('thousands-before-a-euro-sign', '850 T\u20ac')
read('thousands-before-a-currency-code', '850 T EUR and 1.2 T CHF')
read('capital-t-before-a-dollar-sign', '850 T $')
read('capital-t-behind-a-currency', '\u20ac850 T')
read('small-t-before-a-euro-sign', '850 t \u20ac')
read('thousands-joined-to-a-code-are-no-scale', '850 TEUR and 850 TCHF')

# ----------------------------------------------------------------------------- Numbers for the functions that take them
def n(text, value, *, kind="number", others=(), places=0, firm=True, mark="", swapped=None, fields=(), bare=(),
      unit=None, times=(), seconds=None, decimal=None, listed=False, start=0):
    def number(one):
        return Decimal(one) if type(one) is str else one

    return obj("Number", text=text, start=start, end=start + len(text), kind=kind, value=number(value),
               others=tuple(map(number, others)), places=places, firm=firm, mark=mark,
               swapped=None if swapped is None else (number(swapped[0]), swapped[1]), fields=tuple(map(number, fields)),
               bare=tuple(map(number, bare)), unit=None if unit is None else (unit[0], number(unit[1])), times=times,
               seconds=seconds, decimal=decimal, listed=listed)


def pct(text, value, **fields):
    return n(text, value, kind="percent", **fields)


def date(text, year, month, day, **fields):
    return n(text, (year, month, day), kind="date", **fields)


def time(text, hour, minute, second=None):
    return n(text, (hour, minute, second), kind="time")


# ----------------------------------------------------------------------------- by_scale
def scaled(slug, number):
    CASES.value("by_scale", slug, args=[number])


scaled("million-letter", n('50', '50', others=('5.0E+7',), mark='M'))
scaled("billion-letter-negative-decimal", n("-1.5", "-1.5", others=("-1500000000",), places=1, mark="b", decimal="."))
scaled("metres-letter", n('2.4', '2.4', others=('2.4E+6',), places=1, mark='m', unit=('length', '1'), decimal='.'))
scaled("thousand-or-decimal", n('1.234', '1.234', others=('1234', '1234'), places=3, mark='k', swapped=('1234', 0)))
scaled("scale-character", n('1.2', '1.2', others=('1.2E+8',), places=1, mark='億', decimal='.'))
scaled("start-is-kept", n('5', '5', others=('5E+12',), mark='T', start=7))
scaled("no-mark", n("50", "50"))
scaled("power-is-no-scale", n("10²", "10", mark="^2", others=("100",)))
scaled("power-and-letter-together-are-no-scale", n('10²', '10', others=('100', '1.0E+7'), mark='^2m', unit=('length', '1')))
scaled("scale-word-has-no-mark", n('50 million', '5.0E+7', others=('50',), places=-6, bare=('50',)))


# ----------------------------------------------------------------------------- turned
def turn(slug, number):
    CASES.value("turned", slug, args=[number])


turn("a-sign-is-put-before", n("3", "3", start=4))
turn("a-hyphen-is-taken-off", n("-3", "-3"))
turn("a-minus-sign-is-taken-off", n('−3.5%', '-3.5', kind='percent', places=1, decimal='.'))
turn("zero", n("0", "0"))
turn("the-sign-before-a-currency-is-taken-off", n("-$3", "-3"))
turn("other-readings-and-the-swapped-one", n("1,234", "1234", others=("1.234",), swapped=("1.234", 3)))
turn("a-plus-becomes-a-minus", n("+3", "3"))
turn("a-plus-before-a-currency-becomes-a-minus", n("+$3", "3"))
turn("a-full-width-minus-is-taken-off", n("\uff0d3", "-3"))
turn("a-full-width-plus-becomes-a-minus", n("\uff0b3", "3"))

# ----------------------------------------------------------------------------- not_read
def unread(slug, text):
    CASES.value("not_read", slug, args=[text])


unread("nothing", "The shop was closed for the whole week.")
unread("empty", "")
# Whole numbers in words.
unread("tens-and-a-unit", "twenty-one")
unread("number-word-before-a-large-one", "two hundred")
unread("large-word-before-a-number-word", "a hundred and five")
unread("a-half-before-a-large-word", "half a million")
unread("words-apart-across-a-line-break", "two\r\nhundred")
unread("small-word-of-another-language-before-a-scale-word", "deux millions")
unread("tens-word-german", "dreiundzwanzig")
unread("tens-word-french", "quarante")
unread("tens-word-spanish", "treinta")
unread("tens-word-russian", "двадцать")
unread("hundred-inside-a-german-word", "zweihundert")
unread("dozen-of-another-language", "ein Dutzend")
unread("hundreds-spanish", "doscientos")
unread("hundreds-russian", "двести")
unread("thousand-alone-russian", "тысячи")
unread("cent-after-a-french-number", "deux cents")
unread("mil-before-a-plural", "mil euros")
unread("mil-between-digits", "45 mil 300")
unread("chinese-numerals", "三百")
unread("chinese-numeral-before-a-myriad", "一万")
# What mostly says something else is left out.
unread("small-number-word-alone", "twelve of them")
unread("compound-with-a-small-number-word", "a two-year study")
unread("per-cent-is-no-hundred", "12 per cent")
unread("cents-behind-digits", "5 cent")
unread("century-in-german", "ein Jahrhundert")
unread("per-thousand-in-spanish", "3 por mil")
unread("chinese-month", "十一月")
unread("digits-with-a-scale-word", "12 thousand, 5 тысяч and 12 Tausend")
unread("vague-plurals", "thousands of them, hundreds more")
unread("an-english-cent", "not a cent, each cent, 12 per-cent")
# Percentages and decimals in words.
unread("percentage-in-words", "twenty-five percent")
unread("half-of", "half of them")
unread("about-half", "about half")
unread("thirds-counted", "two thirds")
unread("a-quarter-of", "a quarter of them")
unread("doubled", "It doubled.")
unread("twice-as", "twice as many")
unread("part-german", "zwei Drittel")
unread("part-french", "la moitié")
unread("part-spanish", "la mitad")
unread("part-russian", "половина")
unread("part-chinese", "三分之二")
unread("first-half-of-a-year", "the first half of 2023")
unread("half-of-the-year", "half of the year")
unread("third-as-an-order", "a third trial")
unread("half-inside-a-compound", "a double-blind half-life study")
unread("half-year-german-and-chinese", "im Halbjahr, 上半年")
unread("half-of-a-compound-behind-in", "in half-year results")
# Years.
unread("two-years-with-a-slash", "in 2020/21")
unread("two-years-with-a-dash", "2020–24")
unread("two-years-into-the-next-century", "1999/00")
unread("two-years-in-full-width", "２０２０/２１")
unread("second-year-not-later", "2020-19 and 2020/20")
unread("a-day-is-no-two-years", "2010-11-05")
unread("two-years-inside-a-longer-number", "12020-24 and 1.2020-24")
unread("chinese-year-in-numerals", "二〇二〇年")
unread("both-kinds-of-year", "2019/20 and 二〇二一年")
unread("lone-surrogate", "\ud800 half of \udc00")

# A German article before a scale word, and a share in one word.
unread('whole-german-article-before-a-million', 'von einer Million Euro')
unread('german-article-before-no-scale-word', 'eine Person')
unread('part-german-percent-in-one-word', 'der fünfprozentige Anteil')
unread('percent-word-behind-digits-is-not-in-words', '5-prozentig')

unread('time-in-capitals', 'UM ACHT UHR')
unread('part-words-in-capitals', 'HALF OF THEM')

# ----------------------------------------------------------------------------- NotRead
WORDS = frozenset({(2020, 2021), (None, 2019)})


def words(whole=False, part=False, time=False, text="", years=frozenset()):
    return new(whole, part, time, text, years)


CASES.value("NotRead", "nothing", args=[False, False, False, "", frozenset()])
CASES.value("NotRead", "every-field", args=[True, True, True, "half of 2019/20 by noon", frozenset({(2019, 2020)})])


def has_year(slug, number):
    CASES.value("NotRead.has_year", slug, args=[number], receiver=words(years=WORDS))


has_year("the-later-of-two-years", n("2021", "2021"))
has_year("a-year-with-none-in-front", n("2019", "2019"))
has_year("the-year-in-front-is-not-one-of-them", n("2020", "2020"))
has_year("not-written-as-a-year", n('2,021', '2021', others=('2.021',), swapped=('2.021', 3)))


def has_words(slug, number, **said):
    CASES.value("NotRead.has_words_for", slug, args=[number], receiver=words(**said))


has_words("a-whole-number-and-whole-words", n("200", "200"), whole=True)
has_words("a-whole-number-and-part-words-alone", n("200", "200"), part=True)
has_words("a-whole-number-written-with-decimals", n('2.0', '2.0', places=1, decimal='.'), whole=True)
has_words("a-decimal-and-part-words", n('0.5', '0.5', places=1, decimal='.'), part=True)
has_words("a-decimal-and-whole-words-alone", n('0.5', '0.5', places=1, decimal='.'), whole=True)
has_words("a-percentage-and-part-words", pct("50%", "50"), part=True)
has_words("a-percentage-and-whole-words-alone", pct("50%", "50"), whole=True)
has_words("points-and-part-words", n("5 pp", "5", kind="points"), part=True)
has_words("a-date", date("May 2020", 2020, 5, None), whole=True, part=True)
has_words("a-time-and-no-time-words", n('10:15', (10, 15, None), kind='time', others=((22, 15, None),)), whole=True, part=True)
has_words("a-time-and-time-words", n('10:15', (10, 15, None), kind='time', others=((22, 15, None),)), time=True)
has_words("a-whole-number-and-time-words-alone", n('200', '200'), time=True)


# Times in words.
unread('time-english', 'at half past eight')
unread('time-english-noon', 'at noon')
unread('time-german', 'um acht Uhr')
unread('time-french', 'à minuit')
unread('time-spanish', 'las ocho y media')
unread('time-russian', 'в восемь')
unread('time-japanese', '午後三時')
unread('a-meal-or-a-part-of-the-day-is-no-time', 'Vormittag und Mittagessen')
unread('a-number-word-that-counts-is-no-time', 'eight of them, after two years')
unread('a-time-in-digits-is-not-in-words', 'at 8:00')
unread('two-years-in-full-width-with-a-dash', '２０２０－２４')


def apart(slug, number, statement, text):
    CASES.value("NotRead.has_times_apart", slug, args=[number, statement], receiver=words(text=text))


apart('two-times-of-day', n('14', '14', unit=('time', '3600'), times=((14, 0, None),)),
      '14 hours', 'open from 8:00 to 22:00')
apart('not-how-far-they-are-apart', n('13', '13', unit=('time', '3600'), times=((13, 0, None),)),
      '13 hours', 'open from 8:00 to 22:00')
apart('over-midnight', n('8', '8', unit=('time', '3600'), times=((8, 0, None), (20, 0, None))),
      '8 hours', 'from 22:00 to 6:00')
apart('two-lengths-of-time', n('0.55', '0.55', places=2, unit=('time', '1'), decimal='.'),
      '0.55 seconds', '9.58 s, then 10.13 s')
apart('rounded-to-the-decimals-given', n('0.6', '0.6', places=1, unit=('time', '1'), decimal='.'),
      '0.6 seconds', '9.58 s, then 10.13 s')
apart('lengths-in-minutes-do-not-wrap-over-a-day', n('1420', '1420', unit=('time', '60')),
      '1420 minutes', '10 min, then 30 min')
# An hour count can also be a time, but only what is written as a time of day is compared over midnight.
apart('lengths-in-hours-do-not-wrap-over-a-day', n('23', '23', unit=('time', '3600'), times=((23, 0, None),)),
      '23 hours', '1 h, then 2 h')
apart('a-number-without-a-unit-or-such-a-word', n('14', '14'),
      '14', 'open from 8:00 to 22:00')
apart('a-number-with-a-word-such-as-faster', n('0.55', '0.55', places=2, times=((0, 55, None),), decimal='.'),
      '0.55 faster', '9.58 s, then 10.13 s')
apart('a-time-with-a-word-behind-it', n('1:05', (1, 5, None), kind='time', others=((13, 5, None),)),
      '1:05 ahead', 'in 3:45 and 4:50')
apart('a-time-without-such-a-word', n('1:05', (1, 5, None), kind='time', others=((13, 5, None),)),
      '1:05', 'in 3:45 and 4:50')
apart('a-percentage', n('14%', '14', kind='percent'),
      '14%', 'open from 8:00 to 22:00')
apart('a-date', n('5 May 2020', (2020, 5, 5), kind='date'),
      '5 May 2020', 'open from 8:00 to 22:00')
# Only the first sixteen lengths of a text are compared with each other.
apart('the-sixteenth-time-is-compared', n('15', '15', unit=('time', '60')),
      '15 minutes', '1 min, 2 min, 3 min, 4 min, 5 min, 6 min, 7 min, 8 min, 9 min, 10 min, 11 min, 12 min, 13 min, 14 min, 15 min, 16 min, 1000 min')
apart('the-seventeenth-time-is-not', n('999', '999', unit=('time', '60')),
      '999 minutes', '1 min, 2 min, 3 min, 4 min, 5 min, 6 min, 7 min, 8 min, 9 min, 10 min, 11 min, 12 min, 13 min, 14 min, 15 min, 16 min, 1000 min')
# Two hours joined as a range are times of the day.
apart('two-hours-joined-as-a-range-wrap', n('13', '13', unit=('time', '3600'), times=((13, 0, None),)),
      '13 hours', 'de 20 h à 9 h')
apart('two-hours-that-are-not-joined', n('13', '13', unit=('time', '3600'), times=((13, 0, None),)),
      '13 hours', '20 h, puis 9 h')
# Sixteen such pairs of a text are compared.
apart('the-sixteenth-pair-of-hours-is-compared', n('19', '19', unit=('time', '3600'), times=((19, 0, None),)),
      '19 hours', '1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 3 h à 8 h')
apart('the-seventeenth-pair-of-hours-is-not', n('19', '19', unit=('time', '3600'), times=((19, 0, None),)),
      '19 hours', '1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 1 h à 2 h; 3 h à 8 h')

def count(slug, number, **said):
    CASES.value("NotRead.has_count_in_words", slug, args=[number], receiver=words(**said))


# A count up to twelve needs its own word, a larger one any words for a whole number.
count('the-word-for-the-count', n('12', '12'), text='Twelve patients')
count('the-word-for-another-count', n('7', '7'), text='Two patients')
count('a-numeral-before-a-counter', n('3', '3'), text='三人')
count('a-longer-numeral-has-no-such-count', n('3', '3'), text='二十三人')
count('above-twelve-any-whole-words', n('30', '30'), text='Thirty patients', whole=True)
count('above-twelve-without-whole-words', n('30', '30'), text='Thirty patients')


def apart_of(slug, *texts):
    given = [obj("NotRead", whole=False, part=False, time=False, text=text, years=frozenset()) for text in texts]
    CASES.value("times_apart", slug, args=[given])


apart_of("times-of-two-texts", "It opens at 8:00.", "It closes at 22:00.")
apart_of("one-time-alone", "It opens at 8:00.")
apart_of("the-same-time-in-two-texts", "at 8:00", "at 8:00")
apart_of("lengths-of-time-of-two-texts", "9.58 s", "10.13 s")
apart_of("texts-without-times", "no time", "24 boxes")
# Only the first sixteen times of all texts are compared.
apart_of("the-sixteenth-time-of-two-texts-counts", '0:00, 1:00, 2:00, 3:00, 4:00, 5:00, 6:00, 7:00, 8:00, 9:00, 10:00, 11:00, 12:00, 13:00, 14:00', "at 23:30")
apart_of("the-seventeenth-time-of-two-texts-does-not", '0:00, 1:00, 2:00, 3:00, 4:00, 5:00, 6:00, 7:00, 8:00, 9:00, 10:00, 11:00, 12:00, 13:00, 14:00, 15:00', "at 23:30")

# ----------------------------------------------------------------------------- full_year and two_years
def full(slug, number, text):
    CASES.value("full_year", slug, args=[number, text])


def behind(digits, start, **fields):
    return n(digits, digits, start=start, **fields)


full("two-digits-behind-a-year", behind("24", 5), "2020-24")
full("two-digits-behind-a-slash", behind("00", 5), "1999/00")
full("other-readings-are-dropped", behind("21", 5, others=("7",)), "2020/21")
full("not-later-than-the-year", behind("19", 5), "2020-19")
full("a-blank-between", behind("24", 5), "2020 24")
full("no-year-in-front", n("24", "24"), "24")
full("three-digits", behind("245", 5), "2020-245")
full("a-percentage", pct("24%", "24", start=5), "2020-24%")
full("two-characters-that-are-not-digits", n(".5", "0.5", places=1, start=5), "2020-.5")

full("behind-a-full-width-dash", n('２４', '24', start=5), "２０２０－２４")

def years(slug, number, text):
    CASES.value("two_years", slug, args=[number, text])


years("a-year-behind-a-year", behind("2020", 5), "2019-2020")
years("the-order-is-not-checked", behind("2019", 5), "2020/2019")
years("a-blank-between", behind("2020", 5), "2019 2020")
years("no-year-in-front", n("2020", "2020"), "2020")
years("not-written-as-a-year", n('2,020', '2020', others=('2.020',), swapped=('2.020', 3), start=5), "2019-2,020")
turn("readings-without-the-scale-word-turn-too", n('1,234 million', '1.234E+9', others=('1.234E+6', '1.234', '1234'), places=-6, swapped=('1.234E+6', -3), bare=('1.234', '1234')))
turn("fields-of-a-list-turn-too", n('8,6', '8.6', others=('8', '6'), places=1, fields=('8', '6'), decimal=','))

# ----------------------------------------------------------------------------- with_letter
def lettered(slug, number):
    CASES.value("with_letter", slug, args=[number])


lettered('millions-of-money-as-written', n('4.9m', '4.9E+6', others=('4.9',), places=-5, bare=('4.9',), decimal='.', start=1))
lettered('capital-letter-of-money', n('50M', '5.0E+7', others=('50',), places=-6, bare=('50',), start=1))
lettered('capital-k-is-kept-small', n('4K', '4E+3', others=('4',), places=-3, bare=('4',), start=1))
lettered('two-letters-of-money', n('2.4tn', '2.4E+12', others=('2.4',), places=-11, bare=('2.4',), decimal='.', start=1))
lettered('letter-without-a-currency-stays', n('50', '50', others=('5.0E+7',), mark='M'))
lettered('scale-word-is-no-letter', n('5 million', '5E+6', others=('5',), places=-6, bare=('5',)))
lettered('amount-without-a-scale', n('50', '50', start=1))


# ----------------------------------------------------------------------------- is_endless_fraction
def endless(slug, number):
    CASES.value("is_endless_fraction", slug, args=[number])


endless('a-third', n('⅓', '0.3333333333333333333333333333', places=28))
endless('two-thirds-with-a-sign', n('-⅔', '-0.6666666666666666666666666667', places=28))
endless('a-half-is-a-decimal', n('½', '0.5', places=1))
endless('a-third-behind-a-number', n('3⅓', '3', others=('3.3333333333333333333333333333',), mark='⅓'))


# ----------------------------------------------------------------------------- count_behind_month
def behind_month(slug, date, text):
    CASES.value("count_behind_month", slug, args=[date, text])


behind_month('a-word-that-can-be-counted', n('March 12', (None, 3, 12), kind='date', start=3), 'In March 12 patients were enrolled')
behind_month('of-them-behind-the-day', n('March 12', (None, 3, 12), kind='date', start=3), 'In March 12 of them left')
behind_month('a-date-that-goes-on', n('March 12', (None, 3, 12), kind='date', start=3), 'on March 12 it was')
behind_month('a-comma-behind-the-day', n('March 12', (None, 3, 12), kind='date', start=3), 'on March 12, patients')
behind_month('a-day-with-an-ending', n('March 12th', (None, 3, 12), kind='date'), 'March 12th patients')
behind_month('a-day-before-its-month', n('12 March', (None, 3, 12), kind='date'), '12 March patients')
behind_month('a-date-with-a-year', n('March 12 2020', (2020, 3, 12), kind='date'), 'March 12 2020 patients')
behind_month('a-month-with-a-year', n('May 2020', (2020, 5, None), kind='date', start=3), 'In May 2020 patients')
behind_month('no-date', n('12', '12'), '12 patients')


# ----------------------------------------------------------------------------- number words
def small(slug, text):
    CASES.value("has_small_number_words", slug, args=[text])


def large(slug, text):
    CASES.value("has_number_words", slug, args=[text])


# Each word from two to twelve, so that none can drop out of a list unnoticed.
small('two-in-latin-letters-1', 'two')
small('two-in-latin-letters-2', 'zwei')
small('two-in-latin-letters-3', 'deux')
small('two-in-latin-letters-4', 'dos')
small('two-in-russian-letters-5', 'два')
small('two-in-russian-letters-6', 'две')
small('two-in-russian-letters-7', 'двое')
small('three-in-latin-letters-1', 'three')
small('three-in-latin-letters-2', 'drei')
small('three-in-latin-letters-3', 'trois')
small('three-in-latin-letters-4', 'tres')
small('three-in-russian-letters-5', 'три')
small('three-in-russian-letters-6', 'трое')
small('four-in-latin-letters-1', 'four')
small('four-in-latin-letters-2', 'vier')
small('four-in-latin-letters-3', 'quatre')
small('four-in-latin-letters-4', 'cuatro')
small('four-in-russian-letters-5', 'четыре')
small('five-in-latin-letters-1', 'five')
small('five-in-latin-letters-2', 'fünf')
small('five-in-latin-letters-3', 'cinq')
small('five-in-latin-letters-4', 'cinco')
small('five-in-russian-letters-5', 'пять')
small('six-in-latin-letters-1', 'six')
small('six-in-latin-letters-2', 'sechs')
small('six-in-latin-letters-3', 'seis')
small('six-in-russian-letters-4', 'шесть')
small('seven-in-latin-letters-1', 'seven')
small('seven-in-latin-letters-2', 'sieben')
small('seven-in-latin-letters-3', 'sept')
small('seven-in-latin-letters-4', 'siete')
small('seven-in-russian-letters-5', 'семь')
small('eight-in-latin-letters-1', 'eight')
small('eight-in-latin-letters-2', 'acht')
small('eight-in-latin-letters-3', 'huit')
small('eight-in-latin-letters-4', 'ocho')
small('eight-in-russian-letters-5', 'восемь')
small('nine-in-latin-letters-1', 'nine')
small('nine-in-latin-letters-2', 'neun')
small('nine-in-latin-letters-3', 'neuf')
small('nine-in-latin-letters-4', 'nueve')
small('nine-in-russian-letters-5', 'девять')
small('ten-in-latin-letters-1', 'ten')
small('ten-in-latin-letters-2', 'zehn')
small('ten-in-latin-letters-3', 'dix')
small('ten-in-latin-letters-4', 'diez')
small('ten-in-russian-letters-5', 'десять')
small('eleven-in-latin-letters-1', 'eleven')
small('eleven-in-latin-letters-2', 'elf')
small('eleven-in-latin-letters-3', 'onze')
small('eleven-in-russian-letters-4', 'одиннадцать')
small('twelve-in-latin-letters-1', 'twelve')
small('twelve-in-latin-letters-2', 'zwölf')
small('twelve-in-latin-letters-3', 'douze')
small('twelve-in-latin-letters-4', 'doce')
small('twelve-in-russian-letters-5', 'двенадцать')
small('two-as-a-chinese-numeral', '二人')
small('three-as-a-chinese-numeral', '三人')
small('four-as-a-chinese-numeral', '四人')
small('five-as-a-chinese-numeral', '五人')
small('six-as-a-chinese-numeral', '六人')
small('seven-as-a-chinese-numeral', '七人')
small('eight-as-a-chinese-numeral', '八人')
small('nine-as-a-chinese-numeral', '九人')
small('ten-as-a-chinese-numeral', '十人')
small('eleven-as-a-chinese-numeral', '十一人')
small('twelve-as-a-chinese-numeral', '十二人')
small("one-and-an-article-are-none", "eine Person, one of them")
small("spanish-eleven-is-left-out", "once again")
small("french-seven-with-a-capital-is-a-month", "Sept 5")
small("part-of-a-longer-word", "often")
small("a-longer-chinese-numeral", "二十三人")
small("a-chinese-numeral-before-no-counter", "三角")

large("hundreds-in-one-german-word", "zweihundert Personen")
large("capitals-are-read-too", "DREITAUSEND")
large("tens-in-one-german-word", "dreiundzwanzig")
large("a-german-teen", "fünfzehn")
large("french-hundreds", "deux cents")
large("a-russian-hundred", "двести")
large("a-century-is-no-number", "ein Jahrhundert")
large("a-decade-is-no-number", "die Zwanziger")
large("a-small-number-alone", "zwei Personen")

# A word that goes on with a date is not counted.
behind_month('a-date-before-the-word-and', n('May 2', (None, 5, 2), kind='date'), 'May 2 and')
behind_month('a-date-before-the-word-after', n('May 2', (None, 5, 2), kind='date'), 'May 2 after')
behind_month('a-date-before-the-word-because', n('May 2', (None, 5, 2), kind='date'), 'May 2 because')
behind_month('a-date-before-the-word-before', n('May 2', (None, 5, 2), kind='date'), 'May 2 before')
behind_month('a-date-before-the-word-but', n('May 2', (None, 5, 2), kind='date'), 'May 2 but')
behind_month('a-date-before-the-word-for', n('May 2', (None, 5, 2), kind='date'), 'May 2 for')
behind_month('a-date-before-the-word-from', n('May 2', (None, 5, 2), kind='date'), 'May 2 from')
behind_month('a-date-before-the-word-into', n('May 2', (None, 5, 2), kind='date'), 'May 2 into')
behind_month('a-date-before-the-word-over', n('May 2', (None, 5, 2), kind='date'), 'May 2 over')
behind_month('a-date-before-the-word-since', n('May 2', (None, 5, 2), kind='date'), 'May 2 since')
behind_month('a-date-before-the-word-than', n('May 2', (None, 5, 2), kind='date'), 'May 2 than')
behind_month('a-date-before-the-word-that', n('May 2', (None, 5, 2), kind='date'), 'May 2 that')
behind_month('a-date-before-the-word-the', n('May 2', (None, 5, 2), kind='date'), 'May 2 the')
behind_month('a-date-before-the-word-then', n('May 2', (None, 5, 2), kind='date'), 'May 2 then')
behind_month('a-date-before-the-word-this', n('May 2', (None, 5, 2), kind='date'), 'May 2 this')
behind_month('a-date-before-the-word-until', n('May 2', (None, 5, 2), kind='date'), 'May 2 until')
behind_month('a-date-before-the-word-was', n('May 2', (None, 5, 2), kind='date'), 'May 2 was')
behind_month('a-date-before-the-word-were', n('May 2', (None, 5, 2), kind='date'), 'May 2 were')
behind_month('a-date-before-the-word-when', n('May 2', (None, 5, 2), kind='date'), 'May 2 when')
behind_month('a-date-before-the-word-where', n('May 2', (None, 5, 2), kind='date'), 'May 2 where')
behind_month('a-date-before-the-word-which', n('May 2', (None, 5, 2), kind='date'), 'May 2 which')
behind_month('a-date-before-the-word-while', n('May 2', (None, 5, 2), kind='date'), 'May 2 while')
behind_month('a-date-before-the-word-who', n('May 2', (None, 5, 2), kind='date'), 'May 2 who')
behind_month('a-date-before-the-word-will', n('May 2', (None, 5, 2), kind='date'), 'May 2 will')
behind_month('a-date-before-the-word-with', n('May 2', (None, 5, 2), kind='date'), 'May 2 with')
behind_month('a-date-before-the-word-she', n('May 2', (None, 5, 2), kind='date'), 'May 2 she')
behind_month('a-date-before-the-word-they', n('May 2', (None, 5, 2), kind='date'), 'May 2 they')
behind_month('a-date-before-the-word-has', n('May 2', (None, 5, 2), kind='date'), 'May 2 has')
behind_month('a-date-before-the-word-had', n('May 2', (None, 5, 2), kind='date'), 'May 2 had')
# Each counter behind a Chinese or Japanese numeral.
small('numeral-before-counter-1', '三人')
small('numeral-before-counter-2', '三件')
small('numeral-before-counter-3', '三つ')
small('numeral-before-counter-4', '三名')
small('numeral-before-counter-5', '三个')
small('numeral-before-counter-6', '三個')
small('numeral-before-counter-7', '三年')
small('numeral-before-counter-8', '三月')
small('numeral-before-counter-9', '三日')
small('numeral-before-counter-10', '三倍')
small('numeral-before-counter-11', '三回')
small('numeral-before-counter-12', '三次')
small('numeral-before-counter-13', '三歳')
small('numeral-before-counter-14', '三岁')
small('numeral-before-counter-15', '三台')
small('numeral-before-counter-16', '三本')
small('numeral-before-counter-17', '三匹')
small('numeral-before-counter-18', '三枚')
small('numeral-before-counter-19', '三社')
small('numeral-before-counter-20', '三国')

scaled('thousands-in-front-of-a-currency', n('850', '850', others=('8.50E+5', '8.50E+14'), mark='T€'))
lettered('thousands-mark-stays', n('850', '850', others=('8.50E+5', '8.50E+14'), mark='T€'))
apart_of('no-texts')
behind_month('a-capitalised-plural', n('March 12', (None, 3, 12), kind='date', start=3), 'In March 12 Americans died')
behind_month('a-capitalised-singular', n('March 12', (None, 3, 12), kind='date', start=3), 'In March 12 America voted')

# ----------------------------------------------------------------------------- parts_of_list
def parts(slug, number):
    CASES.value("parts_of_list", slug, args=[number])


parts("a-list-before-and", n('1,2', '1.2', others=('1', '2'), places=1, firm=False, fields=('1', '2'), decimal=',', listed=True, start=7))
parts("a-list-in-square-brackets", n('12,15', '12.15', others=('12', '15'), places=2, firm=False, fields=('12', '15'), listed=True, start=8))
parts("the-first-part-keeps-its-minus", n('-5,10', '-5.10', others=('-5', '-10'), places=2, firm=False, fields=('-5', '-10'), decimal=',', listed=True))
parts("a-list-in-round-brackets", n('5,3', '5.3', others=('5', '3'), places=1, firm=False, fields=('5', '3'), decimal=',', listed=True, start=1))
parts("thousands-called-like-a-function", n('3,120', '3120', others=('3.120', '3', '120'), firm=False, swapped=('3.120', 3), fields=('3', '120'), decimal=',', listed=True, start=2))
parts("a-decimal-has-no-parts", n('8,6', '8.6', others=('8', '6'), places=1, fields=('8', '6'), decimal=','))
parts("an-uncertain-number-without-fields", n('1 200', '1200', others=('1', '200'), firm=False))
parts("a-list-of-percentages-keeps-the-percent-sign", n('12,15 %', '12.15', kind='percent', others=('12', '15'), places=2, firm=False, fields=('12', '15'), decimal=',', listed=True, start=4))

# ----------------------------------------------------------------------------- number_meant
def meant(slug, given, numbers):
    CASES.value("number_meant", slug, args=[given, numbers])


TWENTY_FIVE = n("25", "25")
meant("no-numbers", TWENTY_FIVE, [])
meant("the-same-number", TWENTY_FIVE, [n("24", "24"), n("25", "25", start=6)])
meant("the-same-wins-over-one-that-goes-on", TWENTY_FIVE, [pct("25%", "25"), n("25", "25", start=6)])
meant("the-percentage-with-its-digits", TWENTY_FIVE, [pct("25%", "25")])
meant("the-points-with-its-digits", TWENTY_FIVE, [n("25 pp", "25", kind="points")])
meant("the-scale-word-with-its-digits", TWENTY_FIVE, [n('25 million', '2.5E+7', others=('25',), places=-6, bare=('25',))])
meant("the-unit-letter-with-its-digits", TWENTY_FIVE, [n('25', '25', others=('2.5E+7',), mark='m', unit=('length', '1'))])
meant("a-mark-that-is-not-letters-does-not-go-on", TWENTY_FIVE, [n("25²", "25", mark="^2", others=("625",))])
meant("two-numbers-that-go-on", TWENTY_FIVE,
      [pct("25%", "25"), n('25 million', '2.5E+7', others=('25',), places=-6, bare=('25',))])
meant("two-kinds-that-go-on", TWENTY_FIVE, [pct("25%", "25"), n("25 pp", "25", kind="points")])
meant("one-number-written-twice-fewest-places", TWENTY_FIVE,
      [n('25.00%', '25.00', kind='percent', places=2, decimal='.'), n('25.0%', '25.0', kind='percent', places=1, decimal='.')])
meant("as-many-places-as-given-comes-first", n('25.00', '25.00', places=2, decimal='.'),
      [n('25.0%', '25.0', kind='percent', places=1, decimal='.'), n('25.00%', '25.00', kind='percent', places=2, decimal='.')])
meant("a-tie-goes-to-the-text-that-sorts-first", TWENTY_FIVE,
      [pct("25 percent", "25", start=8), pct("25%", "25")])
meant("the-same-in-two-places-takes-the-fewest-places", TWENTY_FIVE,
      [n('25.0', '25.0', places=1, decimal='.'), n("25", "25", start=9)])
meant("other-digits-do-not-go-on", n("5", "5"), [pct("15%", "15"), n('5.1%', '5.1', kind='percent', places=1, decimal='.')])
meant("other-value-with-the-same-digits-does-not-go-on", n("5", "5"), [pct("50%", "50")])
meant("an-exponent-does-not-go-on", n('1.5', '1.5', places=1, decimal='.'), [n('1.5e3', '1.5E+3', places=-2, decimal='.')])
meant("another-sign-does-not-go-on", n('3.5', '3.5', places=1, decimal='.'), [n('-3.5%', '-3.5', kind='percent', places=1, decimal='.')])
meant("a-percentage-given-takes-a-plain-number", pct("5%", "5"), [n("5", "5")])
FIVE_PERCENT, FIVE_POINTS = pct("5%", "5"), n("5 pp", "5", kind="points")
meant("a-percentage-given-takes-points-before-a-plain-number", FIVE_PERCENT,
      [n("5", "5"), n("5 pp", "5", kind="points", start=4)])
meant("points-given-take-a-percentage-before-a-plain-number", FIVE_POINTS, [n("5", "5"), pct("5%", "5", start=4)])
meant("points-given-take-a-plain-number", FIVE_POINTS, [n("5", "5")])
meant("a-percentage-given-takes-no-marked-number", FIVE_PERCENT, [n('5', '5', others=('5E+6',), mark='m', unit=('length', '1'))])
meant("a-percentage-given-takes-a-plain-number-beside-a-marked-one", FIVE_PERCENT,
      [n('5', '5', others=('5E+3',), mark='k'), n("5", "5", start=4)])
meant("a-percentage-given-takes-no-other-value", FIVE_PERCENT, [n("50 pp", "50", kind="points")])
meant("a-percentage-given-takes-no-share", FIVE_PERCENT, [n('0.05', '0.05', places=2, times=((0, 5, None),), decimal='.')])
meant("a-given-amount-finds-the-one-with-the-sign-first", n("-3", "-3"),
      [n('-$3 million', '-3E+6', others=('-3',), places=-6, bare=('-3',))])
meant("a-mark-given-takes-only-its-own", n('5', '5', others=('5E+6',), mark='m', unit=('length', '1')), [pct("5%", "5")])
meant("another-reading-of-given-goes-on", n('1.234', '1.234', others=('1234',), places=3, swapped=('1234', 0)),
      [n('1.234%', '1234', kind='percent', decimal=',')])
meant("an-exact-match-of-the-spelling", n('1.234', '1.234', others=('1234',), places=3, swapped=('1234', 0)),
      [n('1.234', '1234', decimal=','), n('1.234%', '1.234', kind='percent', others=('1234',), places=3, swapped=('1234', 0), start=8)])
meant("digits-beside-blanks-and-signs", n("1000", "1000"),
      [n('1 000 million', '1.000E+9', others=('1E+6', '0E+6', '1', '0', '1000'), places=-6, firm=False, bare=('1', '0', '1000'))])
meant("full-width-given", n('３．５', '3.5', others=('3', '5'), places=1), [n('3.5%', '3.5', kind='percent', places=1, decimal='.')])
meant("a-number-whose-text-starts-with-no-digit", n("5", "5"), [n("x5", "5", mark="m")])
meant("dates-and-times-are-left-out", n("2020", "2020"),
      [date("May 2020", 2020, 5, None), time("20:20", 20, 20)])
meant("numbers-as-a-tuple", TWENTY_FIVE, (pct("25%", "25"),))

meant("a-given-amount-finds-the-one-with-a-code", n("-3", "-3"),
      [n('-USD 3 million', '-3E+6', others=('-3',), places=-6, bare=('-3',))])

meant("a-composed-number-by-its-value", n('35000', '35000'), [n('3万5000', '35000', start=1)])
meant("a-fraction-by-its-value", n('3½ million', '3.5E+6', others=('3.5',), places=-5, bare=('3.5',)), [n('3.5 million', '3.5E+6', others=('3.5',), places=-5, bare=('3.5',), decimal='.')])

meant("a-decimal-does-not-stand-for-a-list", n('12,15', '12.15', others=('12', '15'), places=2, fields=('12', '15'), decimal=','), [n('12,15', '12.15', others=('12', '15'), places=2, firm=False, fields=('12', '15'), listed=True, start=8)])


# ----------------------------------------------------------------------------- rounds_to
def rounds(slug, exact, short, places, **kwargs):
    CASES.value("rounds_to", slug, args=[Decimal(exact), Decimal(short), places], kwargs=kwargs or None)


rounds("to-one-decimal", "2.41", "2.4", 1)
rounds("half-up", "2.45", "2.5", 1)
rounds("half-even", "2.45", "2.4", 1)
rounds("past-the-half", "2.46", "2.4", 1)
rounds("the-same-number-is-not-rounded", "2.4", "2.4", 1)
rounds("the-same-number-written-longer", "2.40", "2.4", 1)
rounds("exact-zero", "0", "0.1", 1)
rounds("to-zero", "0.4", "0", 0)
rounds("to-zero-half-even", "0.5", "0", 0)
rounds("negative", "-2.41", "-2.4", 1)
rounds("negative-half", "-2.45", "-2.5", 1)
rounds("opposite-signs", "-2.41", "2.4", 1)
rounds("millions", "2049113", "2000000", -6)
rounds("millions-half-up", "2500000", "3000000", -6)
rounds("millions-past-the-half", "2500001", "2000000", -6)
rounds("an-order-of-magnitude-apart-by-one", "9.6", "10", 0)
rounds("two-orders-of-magnitude-apart", "1e20", "3", 0)
rounds("zero-is-of-any-order-of-magnitude", "0.004", "0.00", 2)
rounds("whole-zeros-from-a-hundred", "105", "100", 0)
rounds("whole-zeros-not-below-a-hundred", "92", "90", 0)
rounds("whole-zeros-hundreds", "1234", "1200", 0)
rounds("whole-zeros-more-than-five-percent-below", "1000", "950", 0)
rounds("whole-zeros-just-within-five-percent-above", "1052", "1000", 0)
rounds("whole-zeros-just-over-five-percent-above", "1053", "1000", 0)
rounds("negative-to-zero", "-0.4", "0", 0)
rounds("whole-zeros-too-far-although-it-rounds", "1300", "1000", 0)
rounds("whole-zeros-within-but-does-not-round", "1155", "1100", 0)
rounds("whole-zeros-none-in-the-short-number", "1234.6", "1234", 0)
rounds("whole-zeros-only-without-decimals", "105", "100", 1)
rounds("whole-zeros-negative", "-1049", "-1000", 0)
rounds("whole-zeros-ruled-out", "96.4", "100", 0, whole_zeros=False)
rounds("plain-rounding-without-whole-zeros", "99.6", "100", 0, whole_zeros=False)
rounds("short-with-a-fraction-and-no-places", "1200.4", "1200.5", 0)
# The arithmetic has its own precision, above the usual 28 digits.
rounds("longer-than-the-usual-precision", "1234567890123456789012345678.45", "1234567890123456789012345678.5", 1)
rounds("longer-than-the-stems-precision", "1" * 101 + ".4", "1" * 101, 0)


# Zeros at the end of a number with a scale count as they do without one.
rounds('millions-ending-in-a-zero', '8.48E+8', '8.50E+8', -6)
rounds('millions-ending-in-a-zero-too-far', '7.9E+8', '8.50E+8', -6)
rounds('millions-with-a-zero-behind-the-point', '2.48E+6', '2.50E+6', -4)
rounds('thousands-ending-in-a-zero', '848000', '8.50E+5', -3)

# ----------------------------------------------------------------------------- compare_numbers
def compare(slug, wanted, seen):
    CASES.value("compare_numbers", slug, args=[wanted, seen])


TWELVE = n("12", "12")
compare("same-spelling", TWELVE, n("12", "12", start=5))
compare("same-value-written-differently", n('0.5', '0.5', places=1, decimal='.'), n(".50", "0.50", places=2))
compare("same-spelling-read-otherwise", n('1.234', '1.234', others=('1234',), places=3, swapped=('1234', 0)), n('1.234', '1234', decimal=','))
compare("same-spelling-beside-blanks", n("1 200", "1200", others=("1", "200"), firm=False),
        n("1\n200", "1200", others=("1", "200"), firm=False))
# Blanks of any kind are alike in a spelling, although only a no-break space groups for certain.
compare("same-spelling-with-a-plain-and-a-no-break-space", n("1\u00a0200", "1200"),
        n("1 200", "1200", others=("1", "200"), firm=False))
compare("same-full-width-spelling", pct("１２％", "12"), pct("12%", "12"))
compare("another-number", TWELVE, n("13", "13"))
compare("negative-and-positive", n('2.4', '2.4', places=1, decimal='.'), n('-2.4', '-2.4', places=1, decimal='.'))
compare("same-value-with-another-mark", n('1.5', '1.5', others=('1.5E+6',), places=1, mark='M', decimal='.'),
        n("1.5", "1.5", others=("1500000000",), places=1, mark="B", decimal="."))
compare("same-value-without-the-mark", n('1.5', '1.5', places=1, decimal='.'),
        n('1.5', '1.5', others=('1.5E+6',), places=1, mark='M', decimal='.'))
compare("rounded", n("12", "12"), n('12.4', '12.4', places=1, decimal='.'))
compare("rounded-with-the-same-mark", n('14', '14', others=('1.4E+7',), mark='m', unit=('length', '1')), n('13.7', '13.7', others=('1.37E+7',), places=1, mark='m', unit=('length', '1'), decimal='.'))
compare("rounded-with-another-mark", n('1.5', '1.5', others=('1.5E+3',), places=1, mark='k', decimal='.'),
        n('1.49', '1.49', places=2, times=((1, 49, None), (13, 49, None)), decimal='.'))
compare("rounded-the-other-way-is-nothing", n('12.4', '12.4', places=1, decimal='.'), n("12", "12"))
compare("rounded-to-nothing-is-unclear", pct("0%", "0"), n('0.4%', '0.4', kind='percent', places=1, decimal='.'))
compare("rounded-to-all-is-unclear", pct("100%", "100"), n('99.5%', '99.5', kind='percent', places=1, decimal='.'))
compare("rounded-to-all-below-zero-is-unclear", pct("-100%", "-100"), n('-99.5%', '-99.5', kind='percent', places=1, decimal='.'))
compare("rounded-to-a-hundred-that-is-no-percentage", n("100", "100"), n('99.5', '99.5', places=1, decimal='.'))
compare("rounded-to-ninety-nine-percent", pct("99%", "99"), n('99.4%', '99.4', kind='percent', places=1, decimal='.'))
compare("rounded-but-not-certain", n("1 000", "1000", others=("1", "0"), firm=False), n("1049", "1049"))
compare("rounded-against-one-not-certain", n("1000", "1000"),
        n("1 049", "1049", others=("1", "49"), firm=False))
compare("an-open-reading-matches", n('1,234', '1234', others=('1.234',), swapped=('1.234', 3)), n('1.234', '1.234', others=('1234',), places=3, swapped=('1234', 0)))
compare("an-uncertain-number-that-matches", n("1200", "1200"), n("1 200", "1200", others=("1", "200"), firm=False))
compare("points-and-percentage", n('2.4 pp', '2.4', kind='points', places=1, decimal='.'), n('2.4%', '2.4', kind='percent', places=1, decimal='.'))
compare("points-and-number", n('2.4 pp', '2.4', kind='points', places=1, decimal='.'), n('2.4', '2.4', places=1, decimal='.'))
compare("percentage-and-its-number", pct("12%", "12"), n("12", "12"))
compare("percentage-and-its-share", pct("12%", "12"), n('0.12', '0.12', places=2, times=((0, 12, None),), decimal='.'))
compare("share-and-its-percentage", n('0.12', '0.12', places=2, times=((0, 12, None),), decimal='.'), pct("12%", "12"))
compare("negative-share-and-percentage", n('-0.12', '-0.12', places=2, times=((0, 12, None),), decimal='.'), pct("12%", "12"))
compare("points-and-a-share", n("12 pp", "12", kind="points"), n('0.12', '0.12', places=2, times=((0, 12, None),), decimal='.'))
compare("percentage-and-another-number", pct("12%", "12"), n("13", "13"))
compare("date-and-date", date("May 2020", 2020, 5, None), date("5 May 2020", 2020, 5, 5))
compare("date-and-number", date("May 2020", 2020, 5, None), n("2020", "2020"))
compare("number-and-the-year-of-a-date", n("2020", "2020"), date("May 2020", 2020, 5, None))
compare("number-with-a-mark-and-the-year-of-a-date", n('2020', '2020', others=('2.020E+9',), mark='m', unit=('length', '1')), date("May 2020", 2020, 5, None))
compare("number-and-the-day-of-a-date", n("25", "25"), date("25 December 2026", 2026, 12, 25))
compare("number-and-the-day-of-another-reading", n("4", "4"),
        date("03/04/2026", 2026, 4, 3, others=((2026, 3, 4),)))
compare("number-and-the-month-of-a-date", n("12", "12"), date("25 December 2026", 2026, 12, 25))
compare("number-and-a-date-without-a-year", n("2020", "2020"), date("25 December", None, 12, 25))
compare("percentage-and-the-year-of-a-date", pct("2026%", "2026"), date("25 December 2026", 2026, 12, 25))
compare("time-and-time-to-the-minute", n('10:15', (10, 15, None), kind='time', others=((22, 15, None),)), time("10:15:04", 10, 15, 4))
compare("time-and-the-same-second", time("10:15:04", 10, 15, 4), time("10:15:04", 10, 15, 4))
compare("time-with-seconds-and-one-without", time("10:15:04", 10, 15, 4), n('10:15', (10, 15, None), kind='time', others=((22, 15, None),)))
compare("time-and-another-second", time("10:15:04", 10, 15, 4), time("10:15:05", 10, 15, 5))
compare("time-and-another-minute", n('10:15', (10, 15, None), kind='time', others=((22, 15, None),)), n('10:16', (10, 16, None), kind='time', others=((22, 16, None),)))
compare("time-and-another-hour", n('10:15', (10, 15, None), kind='time', others=((22, 15, None),)), n('11:15', (11, 15, None), kind='time', others=((23, 15, None),)))
compare("time-and-number", n('10:15', (10, 15, None), kind='time', others=((22, 15, None),)), n("10", "10"))
compare("number-and-time", n("10", "10"), n('10:15', (10, 15, None), kind='time', others=((22, 15, None),)))

DECEMBER = date("25 December 2026", 2026, 12, 25)
compare("date-same-spelling", DECEMBER, date("25 December 2026", 2026, 12, 25, start=4))
compare("date-written-differently", DECEMBER, date("2026-12-25", 2026, 12, 25))
compare("date-without-a-day-fits", date("December 2026", 2026, 12, None), DECEMBER)
compare("date-without-a-year-fits", date("25 December", None, 12, 25), DECEMBER)
compare("date-with-more-than-is-seen-is-unclear", DECEMBER, date("Dec 2026", 2026, 12, None))
compare("date-another-day", date("24 December 2026", 2026, 12, 24), DECEMBER)
SLASHES = date("03/04/2026", 2026, 4, 3, others=((2026, 3, 4),))
compare("date-ambiguous-same-spelling", SLASHES, SLASHES)
compare("date-ambiguous-written-differently", SLASHES,
        date("3/4/2026", 2026, 4, 3, others=((2026, 3, 4),)))
compare("date-one-reading-of-two", date("3 April 2026", 2026, 4, 3), SLASHES)
compare("date-neither-reading", date("5 April 2026", 2026, 4, 5), SLASHES)
# A date that is perhaps none does not confirm, and needs no evidence of its own.
compare("date-seen-that-is-not-certain", date("8 May", None, 5, 8), date("8. Mai", None, 5, 8, firm=False))
compare("date-same-spelling-but-not-as-certain", date("8. Mai", None, 5, 8), date("8. Mai", None, 5, 8, firm=False))
compare("date-same-spelling-with-another-reading", date("8. April 2024", 2024, 4, 8),
        date("8. April 2024", 2024, 4, 8, others=((2024, 4, None),)))
compare("date-wanted-that-may-be-only-a-month",
        date("8. April 2024", 2024, 4, 8, others=((2024, 4, None),)), date("5 April 2024", 2024, 4, 5))

# A year is not rounded: both numbers must be written as years are, from 1800 to 2099.
compare("a-year-is-not-rounded", n("2020", "2020"), n("2019", "2019"))
compare("a-year-with-a-group-sign-is-rounded", n('2,000', '2000', others=('2.000',), swapped=('2.000', 3)), n("1998", "1998"))
compare("rounded-from-a-number-that-is-no-year", n("2000", "2000"), n('1,998', '1998', others=('1.998',), swapped=('1.998', 3)))
compare("the-lowest-year", n("1900", "1900"), n("1899", "1899"))
compare("below-the-years", n("1800", "1800"), n("1799", "1799"))
compare("above-the-years", n("2100", "2100"), n("2099", "2099"))

# Other notations: each with one that is right and one that is not.
compare('a-time-and-the-same-with-a-word', n('8:30', (8, 30, None), kind='time', others=((20, 30, None),)),
        n('8.30 Uhr', (8, 30, None), kind='time', others=((20, 30, None),), start=3))
compare('a-time-and-another-with-a-word', n('9:30', (9, 30, None), kind='time', others=((21, 30, None),)),
        n('8.30 Uhr', (8, 30, None), kind='time', others=((20, 30, None),), start=3))
compare('a-time-by-the-part-of-the-day', n('19 Uhr', (19, 0, None), kind='time'),
        n('7 Uhr', (19, 0, None), kind='time', start=3))
compare('a-time-by-the-other-part-of-the-day', n('7 Uhr', (7, 0, None), kind='time'),
        n('7 Uhr', (19, 0, None), kind='time', start=3))
compare('a-time-and-a-number-that-may-be-it', n('14:05', (14, 5, None), kind='time'),
        n('14.05', '14.05', places=2, times=((14, 5, None),), decimal='.', start=13))
compare('a-time-and-a-number-that-is-another', n('14:50', (14, 50, None), kind='time'),
        n('14.05', '14.05', places=2, times=((14, 5, None),), decimal='.', start=13))
compare('a-time-and-one-of-the-other-half', n('14:30', (14, 30, None), kind='time'),
        n('2:30', (2, 30, None), kind='time', others=((14, 30, None),), start=3))
compare('a-length-and-minutes-and-seconds', n('225', '225', unit=('time', '1')),
        n('3:45', (3, 45, None), kind='time', others=((15, 45, None),), start=3))
compare('another-length-than-minutes-and-seconds', n('235', '235', unit=('time', '1')),
        n('3:45', (3, 45, None), kind='time', others=((15, 45, None),), start=3))
compare('hours-of-a-length-and-the-joined-time', n('4', '4', unit=('time', '3600'), times=((4, 21, None), (16, 21, None)), seconds=15660),
        n('4h21', (4, 21, None), kind='time', others=((16, 21, None),)))
compare('a-joined-time-and-the-hours-of-a-length', n('4h21', (4, 21, None), kind='time', others=((16, 21, None),)),
        n('4', '4', unit=('time', '3600'), times=((4, 21, None), (16, 21, None)), seconds=15660))
compare('hours-of-another-length-than-the-joined-time', n('4', '4', unit=('time', '3600'), times=((4, 21, None), (16, 21, None)), seconds=15660),
        n('4h22', (4, 22, None), kind='time', others=((16, 22, None),)))
compare('an-amount-in-another-unit', n('0.9', '0.9', places=1, unit=('time', '1'), decimal='.'),
        n('900', '900', unit=('time', '0.001')))
compare('another-amount-in-another-unit', n('0.8', '0.8', places=1, unit=('time', '1'), decimal='.'),
        n('900', '900', unit=('time', '0.001')))
compare('bytes-counted-by-1024', n('2', '2', unit=('data', '1E+9')),
        n('2,048', '2048', others=('2.048',), swapped=('2.048', 3), unit=('data', '1E+6')))
compare('a-unit-written-out-and-its-letter', n('6,87', '6.87', others=('6', '87'), places=2, fields=('6', '87'), unit=('length', '1'), decimal=','),
        n('6,87', '6.87', others=('6', '87', '6.87E+6'), places=2, mark='m', fields=('6', '87'), unit=('length', '1'), decimal=','))
compare('a-unit-and-the-letter-of-another', n('5', '5', unit=('length', '1')),
        n('5', '5', others=('5E+12',), mark='t', unit=('mass', '1000000')))
compare('metres-and-money', n('5', '5', unit=('length', '1')),
        n('5', '5', others=('5E+6',), mark='m', start=1))
compare('a-decimal-and-its-fraction', n('0.5', '0.5', places=1, decimal='.'),
        n('½', '0.5', places=1))
compare('a-decimal-and-another-fraction', n('0.7', '0.7', places=1, decimal='.'),
        n('½', '0.5', places=1))
compare('a-composed-number-and-its-digits', n('35,000', '35000', others=('35.000',), swapped=('35.000', 3)),
        n('3万5000', '35000', start=1))
compare('a-composed-number-and-other-digits', n('53,000', '53000', others=('53.000',), swapped=('53.000', 3)),
        n('3万5000', '35000', start=1))
compare('a-scale-character-and-a-more-exact-number', n('1.2', '1.2', others=('1.2E+12',), places=1, mark='兆', decimal='.'),
        n('1兆2,340億', '1234000000000', start=1))
compare('a-scale-character-and-a-number-that-is-not-it', n('1.3', '1.3', others=('1.3E+12',), places=1, mark='兆', decimal='.'),
        n('1兆2,340億', '1234000000000', start=1))
compare('basis-points-and-percentage-points', n('0.25 percentage points', '0.25', kind='points', places=2, decimal='.'),
        n('25 basis points', '0.25', kind='points', others=('25',), places=2))
compare('basis-points-of-another-size', n('0.52 percentage points', '0.52', kind='points', places=2, decimal='.'),
        n('25 basis points', '0.25', kind='points', others=('25',), places=2))
compare('an-abbreviated-scale-word', n('1,29 Milliarden', '1.29E+9', others=('1', '29', '1.29'), places=-7, fields=('1', '29'), bare=('1', '29', '1.29'), decimal=','),
        n('1,29 Mrd', '1.29E+9', others=('1', '29', '1.29'), places=-7, fields=('1', '29'), bare=('1', '29', '1.29'), decimal=','))
compare('an-abbreviated-scale-word-of-another-size', n('1,29 Millionen', '1.29E+6', others=('1', '29', '1.29'), places=-4, fields=('1', '29'), bare=('1', '29', '1.29'), decimal=','),
        n('1,29 Mrd', '1.29E+9', others=('1', '29', '1.29'), places=-7, fields=('1', '29'), bare=('1', '29', '1.29'), decimal=','))
compare('two-scale-words', n('2.4 million', '2.4E+6', others=('2.4',), places=-5, bare=('2.4',), decimal='.'),
        n('2.4 billion', '2.4E+9', others=('2.4',), places=-8, bare=('2.4',), decimal='.'))
compare('a-scale-word-and-none', n('2.4 million', '2.4E+6', others=('2.4',), places=-5, bare=('2.4',), decimal='.'),
        n('2.4', '2.4', places=1, decimal='.'))
# A point in front of three digits is open unless a text shows its decimal sign, on either side.
compare('open-point-in-the-claim', n('1.500', '1.500', others=('1500',), places=3, swapped=('1500', 0), unit=('mass', '1000')),
        n('1,5', '1.5', others=('1', '5'), places=1, fields=('1', '5'), unit=('mass', '1000'), decimal=','))
compare('open-point-in-the-evidence', n('1,5', '1.5', others=('1', '5'), places=1, fields=('1', '5'), unit=('mass', '1000'), decimal=','),
        n('1.500', '1.500', others=('1500',), places=3, swapped=('1500', 0), unit=('mass', '1000')))
compare('open-point-where-the-evidence-shows-its-sign', n('1.500', '1.500', others=('1500',), places=3, swapped=('1500', 0), unit=('mass', '1000')),
        n('1.5', '1.5', places=1, unit=('mass', '1000'), decimal='.'))
compare('open-point-rounded-as-thousands', n('1500', '1500'),
        n('1.498', '1.498', others=('1498',), places=3, swapped=('1498', 0)))
compare('open-point-as-thousands-too-far', n('1.500', '1.500', others=('1500',), places=3, swapped=('1500', 0)),
        n('1398', '1398'))
# Only the evidence can hold a list.
compare('the-parts-of-a-claim-are-no-list', n('8,6', '8.6', others=('8', '6'), places=1, fields=('8', '6'), decimal=','),
        n('6', '6'))
compare('a-part-of-a-list-of-the-claim', n('13,14', '13.14', others=('13', '14'), places=2, decimal=',', start=9),
        n('13', '13', start=9))
compare('a-field-of-an-indian-number', n('1,250,000', '1250000', others=('1', '250', '0'), fields=('1', '250', '0'), decimal='.'),
        n('12', '12', others=('1250000',)))
# A list in the evidence has no certain value as a decimal.
compare('a-decimal-and-a-list-of-the-evidence', n('12.2', '12.2', places=1, decimal='.'),
        n('12,15', '12.15', others=('12', '15'), places=2, firm=False, fields=('12', '15'), listed=True, start=8))
compare('a-part-of-a-list-of-the-evidence', n('12', '12'),
        n('12,15', '12.15', others=('12', '15'), places=2, firm=False, fields=('12', '15'), listed=True, start=8))
compare('a-list-and-the-same-list', n('12,15', '12.15', others=('12', '15'), places=2, firm=False, fields=('12', '15'), listed=True, start=8),
        n('12,15', '12.15', others=('12', '15'), places=2, firm=False, fields=('12', '15'), listed=True, start=8))
compare('a-decimal-written-like-a-list-of-the-evidence', n('12,15', '12.15', others=('12', '15'), places=2, fields=('12', '15'), decimal=',', start=5),
        n('12,15', '12.15', others=('12', '15'), places=2, firm=False, fields=('12', '15'), listed=True, start=8))
compare('a-list-that-can-be-a-decimal-under-a-decimal-comma', n('12.2', '12.2', places=1, decimal='.'),
        n('12,15', '12.15', others=('12', '15'), places=2, firm=False, fields=('12', '15'), decimal=',', listed=True, start=8))
compare('a-decimal-that-the-list-cannot-be-under-a-decimal-comma', n('12.3', '12.3', places=1, decimal='.'),
        n('12,15', '12.15', others=('12', '15'), places=2, firm=False, fields=('12', '15'), decimal=',', listed=True, start=8))
compare('a-negative-decimal-and-a-list-in-brackets', n('-12.2', '-12.2', places=1, decimal='.'),
        n('-12,15', '-12.15', others=('-12', '-15'), places=2, firm=False, fields=('-12', '-15'), listed=True, start=8))
compare('a-part-of-a-list-with-a-sign', n('-12', '-12'),
        n('-12,15', '-12.15', others=('-12', '-15'), places=2, firm=False, fields=('-12', '-15'), listed=True, start=8))
compare('a-tenth-and-the-unit-interval', n('0.1', '0.1', places=1, decimal='.'),
        n('0,1', '0.1', others=('0', '1'), places=1, firm=False, fields=('0', '1'), decimal=',', listed=True, start=11))
compare('a-decimal-that-a-pair-in-round-brackets-rounds-to', n('12,2', '12.2', others=('12', '2'), places=1, fields=('12', '2'), decimal=','),
        n('12,15', '12.15', others=('12', '15'), places=2, firm=False, fields=('12', '15'), decimal=',', listed=True, start=7))
compare('a-decimal-equal-to-a-pair-in-round-brackets', n('12,15', '12.15', others=('12', '15'), places=2, fields=('12', '15'), decimal=','),
        n('12,15', '12.15', others=('12', '15'), places=2, firm=False, fields=('12', '15'), decimal=',', listed=True, start=7))
compare('a-decimal-and-a-pair-under-a-decimal-comma', n('74,3', '74.3', others=('74', '3'), places=1, fields=('74', '3'), decimal=','),
        n('74,3', '74.3', others=('74', '3'), places=1, fields=('74', '3'), decimal=',', start=1))
# A decimal with a scale word is also compared as written with a decimal that has none.
compare('a-scaled-decimal-and-the-decimal-without-its-scale', n('1,3 Millionen', '1.3E+6', others=('1', '3', '1.3'), places=-5, fields=('1', '3'), bare=('1', '3', '1.3'), decimal=','),
        n('1,25', '1.25', others=('1', '25'), places=2, fields=('1', '25'), decimal=',', start=9))
compare('a-scaled-decimal-that-is-too-far-without-its-scale', n('1,4 Millionen', '1.4E+6', others=('1', '4', '1.4'), places=-5, fields=('1', '4'), bare=('1', '4', '1.4'), decimal=','),
        n('1,25', '1.25', others=('1', '25'), places=2, fields=('1', '25'), decimal=',', start=9))
# Rounded and with another sign, or as a share.
compare('rounded-with-the-other-sign', n('2.4%', '2.4', kind='percent', places=1, decimal='.'),
        n('-2.41%', '-2.41', kind='percent', places=2, decimal='.'))
compare('other-sign-and-no-rounding', n('2.5%', '2.5', kind='percent', places=1, decimal='.'),
        n('-2.41%', '-2.41', kind='percent', places=2, decimal='.'))
compare('share-rounded-as-a-percentage', n('88.2%', '88.2', kind='percent', places=1, decimal='.'),
        n('0.8823', '0.8823', places=4, decimal='.'))
compare('share-that-rounds-otherwise', n('88.3%', '88.3', kind='percent', places=1, decimal='.'),
        n('0.8823', '0.8823', places=4, decimal='.'))
compare('year-of-two-digits', n('2026', '2026'),
        n('25.12.26', (2026, 12, 25), kind='date'))
compare('year-of-two-digits-in-the-last-century', n('1958', '1958'),
        n('12.03.58', (2058, 3, 12), kind='date', others=((1958, 3, 12),)))
compare('another-year-than-the-two-digits', n('1959', '1959'),
        n('12.03.58', (2058, 3, 12), kind='date', others=((1958, 3, 12),)))
compare('trillion-and-a-german-billion', n('1 trillion', '1E+12', others=('1',), places=-12, bare=('1',)),
        n('1 Billion', '1E+9', others=('1E+12', '1'), places=-9, bare=('1',)))
compare('trillion-and-a-billion-in-small-letters', n('1 trillion', '1E+12', others=('1',), places=-12, bare=('1',)),
        n('1 billion', '1E+9', others=('1',), places=-9, bare=('1',)))
compare('money-with-a-letter-and-without-a-currency', n('50M', '5.0E+7', others=('50',), places=-6, bare=('50',), start=1),
        n('50', '50', others=('5.0E+7',), mark='M'))
compare('signed-amount-in-a-sign-and-a-code', n('-$5', '-5'),
        n('-EUR5', '-5'))

compare('blank-group-spelled-alike-with-and-without-a-currency', n('-$5 000', '-5000', others=('-5', '-0'), firm=False),
        n('-5 000', '-5000', others=('-5', '-0'), firm=False))
compare('blank-group-spelled-otherwise-with-a-currency', n('-$5 000', '-5000', others=('-5', '-0'), firm=False),
        n('-5,000', '-5000', others=('-5.000',), swapped=('-5.000', 3)))

# Letters beside a currency in one of two numbers only, and thousands in front of one.
compare('letter-with-a-currency-in-one-number-only', n('4.9m', '4.9E+6', others=('4.9',), places=-5, bare=('4.9',), decimal='.', start=1),
        n('4.91', '4.91', others=('4.91E+6',), places=2, mark='m', unit=('length', '1'), decimal='.'))
compare('letter-of-money-and-a-number-without-a-scale', n('412m', '4.12E+8', others=('412',), places=-6, bare=('412',), start=1),
        n('412.3', '412.3', places=1, decimal='.'))
compare('letter-of-money-and-a-number-that-rounds-otherwise', n('412m', '4.12E+8', others=('412',), places=-6, bare=('412',), start=1),
        n('413.3', '413.3', places=1, decimal='.'))
compare('scale-word-and-a-letter-without-a-currency', n('4.9 million', '4.9E+6', others=('4.9',), places=-5, bare=('4.9',), decimal='.'),
        n('4.91', '4.91', others=('4.91E+6',), places=2, mark='M', decimal='.'))
compare('scale-word-and-a-letter-that-rounds-otherwise', n('4.9 million', '4.9E+6', others=('4.9',), places=-5, bare=('4.9',), decimal='.'),
        n('4.96', '4.96', others=('4.96E+6',), places=2, mark='M', decimal='.'))
compare('thousands-mark-and-the-number-in-full', n('850', '850', others=('8.50E+5', '8.50E+14'), mark='T€'),
        n('850,000', '850000', others=('850.000',), swapped=('850.000', 3)))
compare('thousands-mark-and-another-number', n('850', '850', others=('8.50E+5', '8.50E+14'), mark='T€'),
        n('860,000', '860000', others=('860.000',), swapped=('860.000', 3)))

# ----------------------------------------------------------------------------- digits_of
for slug, body in (("separators-and-outer-zeros", "0,001.200"), ("blanks-of-every-kind", "1\u00a0200\u202f000\u2009000\u066c000 0\u201900'1"),
                   ("arabic-separator", "٣٫٥"), ("own-mark", "1\ufdd050"), ("only-zeros", "0.00"), ("empty", ""),
                   ("a-sign-is-kept", "-5"), ("full-width-digits", "１２０"), ("non-ascii-without-digits", "é"),
                   ("line-break-is-kept", "1\r\n2"), ("tab-is-kept", "\t10"), ("superscript-is-no-decimal", "²5"),
                   ("lone-surrogate", "\ud8005")):
    CASES.value("digits_of", slug, args=[body])


CASES.value("digits_of", "a-fraction", args=["½"])
CASES.value("digits_of", "a-fraction-without-an-end", args=["⅓"])

# ----------------------------------------------------------------------------- has_names_with_digits
def names(slug, text):
    CASES.value("has_names_with_digits", slug, args=[text])


names("empty", "")
names("plain-words", "No digits here.")
names("numbers-only", "24 boxes, 12% and 2.4 million")
names("dates-and-times", "on 2026-12-25 at 14:30 and 5 May 2020")
names("name-with-digits", "We used GPT-4.")
names("composed-numbers-and-fractions", "3万5000人 and 3 ½ cups")
names("signed-amounts", "-$3, −€5.50 and US$-4")
names("signed-amounts-with-blanks-and-codes", "-\u20ac 5, -USD 6 and \uff0d$7")
names("year-behind-a-hyphenated-prefix", "It began in mid-2020.")
names("version", "release 3.14.7")
names("address", "see https://example.org/5")
names("address-without-digits", "see https://example.org/")
names("list-and-heading-markers", "1. Add\n2) Cut\n## 3. Goal\r\n## 4 Next")
names("full-width-numbers", "１２％と１．１０人")
names("superscript-in-a-unit", "an area in m²")
names("number-too-long", "1" * 29)
names("lone-surrogate-beside-a-name", "\ud800 H2O")

names("currency-code-that-touches-its-amount", "EUR5 million")
names("code-that-makes-a-name", "CAD2024")

# ----------------------------------------------------------------------------- helpers that only NumberIndex calls
CASES.value("_fields", "each-field-with-its-first-place", args=["5,120,5"])
CASES.value("_fields", "empty-fields-are-skipped", args=[",-5,,7,"])
CASES.value("_fields", "empty", args=[""])


def span(slug, short, places):
    CASES.value("_rounding_range", slug, args=[Decimal(short), places])


span("one-decimal", "2.4", 1)
span("negative", "-2.4", 1)
span("zero", "0", 0)
span("negative-zero", "-0", 0)
span("millions", "2E+6", -6)
span("whole-without-zeros", "1234", 0)
span("below-a-hundred-with-a-zero", "90", 0)
span("a-hundred", "100", 0)
span("thousand-bounded-by-five-percent", "1000", 0)
span("zeros-narrower-than-five-percent", "1230", 0)
span("negative-with-zeros", "-1200", 0)
span("zeros-with-decimals", "1000", 1)

span('millions-ending-in-a-zero', '8.50E+8', -6)
span('millions-with-a-zero-behind-the-point', '2.50E+6', -4)

# ----------------------------------------------------------------------------- helpers that only the loading calls
CASES.value("_any_of", "longest-first-and-ties-as-given", args=[["b", "aa", "a", "ccc", "bb"]])
CASES.value("_word_beside", "letters-of-either-case", args=[r"\b(?:two)\s\Z"])

# ----------------------------------------------------------------------------- not covered


# ----------------------------------------------------------------------------- NumberIndex
def look(slug, text, wanted):
    CASES.value("NumberIndex.relation", slug, args=[wanted], receiver=new(text))


look("empty-text", '',
     n('24', '24'))
look("other-digits", '2.4 seconds',
     n('24', '24'))
look("same-grouping-differs", '1200 users',
     n('1,200', '1200', others=('1.200',), swapped=('1.200', 3)))
look("same-outer-zeros", '0.050',
     n('.05', '0.05', places=2))
look("same-not-inside-a-name", 'x1 a2 2',
     n('2', '2'))
look("same-scale-word", '2,400,000 rows',
     n('2.4 million', '2.4E+6', others=('2.4',), places=-5, bare=('2.4',), decimal='.'))
look("same-negative", 'x -2.4',
     n('-2.4', '-2.4', places=1, decimal='.'))
look("same-percent-and-per-mille", '5‰',
     n('0.5%', '0.5', kind='percent', places=1, decimal='.'))
look("same-exponent-written-out", '0.0015',
     n('1.5e-3', '0.0015', places=4, decimal='.'))
look("same-power-written-in-two-ways", '10⁶',
     n('10^6', '10', others=('1000000',), mark='^6'))
look("same-glued-unit", '24h',
     n('24', '24'))
look("same-full-width", '９，３８５地点',
     n('9,385', '9385', others=('9.385',), swapped=('9.385', 3)))
look("same-open-point-in-full-width", 'は１．２３４ 3,5',
     n('１．２３４', '1.234', others=('1234',), places=3, swapped=('1234', 0), start=1))
look("same-arabic-year", '٢٠٢٥-٠٨-٠٥',
     n('2025', '2025'))
look("same-blank-grouped-as-written", '1 200 рублей',
     n('1 200', '1200', others=('1', '200',), firm=False))
look("same-no-break-grouped", '1\u202f200 рублей',
     n('1200', '1200'))
look("first-place-of-the-same", 'x12 then 12 % then 12.4 then -12 then 12 and 12',
     n('12', '12'))
look("rounded", '12.4 degrees',
     n('12', '12'))
look("rounded-to-whole-zeros", '1,049 users',
     n('1,000', '1000', others=('1.000',), swapped=('1.000', 3)))
look("rounded-millions", '2,049,113 rows',
     n('2 million', '2E+6', others=('2',), places=-6, bare=('2',)))
look("rounded-too-far", '1,400 users',
     n('1,000', '1000', others=('1.000',), swapped=('1.000', 3)))
look("rounded-at-the-lower-end", '1150',
     n('1200', '1200'))
look("rounded-past-the-lower-end", '1149',
     n('1200', '1200'))
look("rounded-at-the-half", '2.5',
     n('2', '2'))
look("rounded-past-both-halves", '1.5',
     n('1', '1'))
look("rounded-negative", '-1,049',
     n('-1000', '-1000'))
look("rounded-against-the-other-sign", '-1,049',
     n('1000', '1000'))
look("rounded-with-a-mark", '1.49 k',
     n('1.5', '1.5', others=('1.5E+3',), places=1, mark='k', decimal='.'))
look("rounded-without-the-mark-is-unclear", '1.49',
     n('1.5', '1.5', others=('1.5E+3',), places=1, mark='k', decimal='.'))
look("rounded-to-nothing-is-unclear", '0.4%',
     n('0%', '0', kind='percent'))
look("rounded-percentage", '99.4%',
     n('99%', '99', kind='percent'))
look("rounded-first-in-the-text", '12.3 then 11.8',
     n('12', '12'))
look("rounded-with-the-other-sign-before-a-mark", '-2.9 and 3.2 m and 3.1%',
     n('3', '3'))
look("rounded-beside-a-name-with-a-sign", '-3.14.7 and 1199.6',
     n('1200', '1200'))
look("rounded-in-a-blank-group", '1 249',
     n('1200', '1200'))
look("rounded-wanted-from-a-blank-group", '1049',
     n('1 000', '1000', others=('1', '0',), firm=False))
look("rounded-in-a-row", 'INV,5,999,USD',
     n('1000', '1000'))
look("rounded-not-a-year-of-a-date", 'on 5 May 2026',
     n('2000', '2000'))
look("unclear-percentage-and-count", '12 patients',
     n('12%', '12', kind='percent'))
look("unclear-percentage-and-share", 'a share of 0.12',
     n('12%', '12', kind='percent'))
look("unclear-share-and-percentage", '12% of them',
     n('0.12', '0.12', places=2, times=((0, 12, None),), decimal='.'))
look("unclear-sign", '-2.4',
     n('2.4', '2.4', places=1, decimal='.'))
look("unclear-decimal-or-thousand", '1.234',
     n('1,234', '1234', others=('1.234',), swapped=('1.234', 3)))
look("unclear-scale-letter", '2.4 m',
     n('2,400,000', '2400000', others=('2', '400', '0'), fields=('2', '400', '0'), decimal='.'))
look("unclear-two-scale-letters", '1.5B',
     n('1.5', '1.5', others=('1.5E+6',), places=1, mark='M', decimal='.'))
look("unclear-powers", '10³',
     n('10²', '10', others=('100',), mark='^2'))
look("unclear-power-and-its-number", '100',
     n('10²', '10', others=('100',), mark='^2'))
look("unclear-blank-group", '1 200',
     n('1200', '1200'))
look("unclear-part-of-a-blank-group", '1 200',
     n('200', '200'))
look("unclear-first-place", '-12 % or 12 % now',
     n('12', '12'))
look("unclear-row-field-with-a-sign", 'INV,-5,120,USD',
     n('5', '5'))
look("unclear-three-fields-that-can-be-one-number", '100,200,300',
     n('200', '200'))
look("unclear-full-width-point-behind-a-first-number", '１．１０人',
     n('10', '10'))
look("nothing-for-a-time-and-a-number", '10:15',
     n('10', '10'))
look("nothing-for-a-huge-difference", '1e999',
     n('9e998', '9E+998', places=-998))
look("row-field", 'INV,5,120,USD',
     n('120', '120'))
look("row-field-with-a-sign", 'INV,-5,120,USD',
     n('-5', '-5'))
look("row-field-behind-the-first-has-no-sign", 'x -5,6,7 y',
     n('7', '7'))
look("row-written-as-one-number-is-only-named", 'INV,5,120,USD',
     n('5,120', '5120', others=('5.120',), swapped=('5.120', 3)))
look("row-and-the-same-as-one-number", 'INV,5,120,USD and 5,120',
     n('5,120', '5120', others=('5.120',), swapped=('5.120', 3)))
look("list-that-is-no-number", '"sizes":[1,200],"n":2',
     n('1,200', '1200', others=('1.200',), swapped=('1.200', 3)))
look("list-and-the-number-with-a-scale", '"sizes":[1,200], cost 1,200 million',
     n('1,200', '1200', others=('1.200',), swapped=('1.200', 3)))
look("list-behind-other-text", '"durations":[100,200,300]',
     n('200', '200'))
look("row-found-behind-a-longer-run", '15,120 then INV,5,120,USD',
     n('5', '5'))
look("row-found-behind-a-longer-row", '5,1200 then INV,-5,120,USD',
     n('-5', '-5'))
look("place-behind-a-grouped-number", "x 1'200 then 200",
     n('200', '200'))
look("place-behind-a-power", 'x 10^2 then 2',
     n('2', '2'))
look("place-behind-a-name", 'GPT-4 then 4',
     n('4', '4'))
look("place-of-a-year-in-a-date", '9 on 5 May 2026',
     n('2026', '2026'))
look("place-behind-a-longer-row", '110,20,30 then 10,20,30',
     n('10', '10'))
look("place-far-behind-a-name", 'x12                                        12',
     n('12', '12'))
look("place-after-more-tries-than-are-made-one-by-one", '100.5 100.5 100.5 100.5 100.5 100.5 100.5 100.5 100.5 100.5 100.5 100.5 100.5 100.5 100.5 100.5 100.5 100,',
     n('100', '100'))
look("place-after-many-percentages", '15% 15% 15% 15% 15% 15% 15% 15% 15% 15% 15% 15% 15% 15% 15% 15% 15% 5%,3%',
     n('5%', '5', kind='percent'))
look("word", 'three parts',
     n('3', '3'))
look("word-capitalised", 'Twelve people came',
     n('12', '12'))
look("word-in-capitals", 'THREE',
     n('3', '3'))
look("word-hundred-as-a-hundred", 'a hundred people',
     n('100', '100'))
look("word-hundred-in-title-case", 'exactly One Hundred people',
     n('100', '100'))
look("word-for-one-is-not-looked-for", 'one of them',
     n('1', '1'))
look("word-not-for-a-percentage", 'two of them',
     n('2%', '2', kind='percent'))
look("word-not-for-a-decimal", 'two',
     n('2.5', '2.5', places=1, decimal='.'))
look("word-behind-a-mark-is-unclear", 'two at the most',
     n('2', '2', others=('2E+6',), mark='m', unit=('length', '1')))
look("word-inside-a-word", 'atwo, two_x, twofold, two',
     n('2', '2'))
look("word-may-be-a-scale", 'two tn',
     n('2', '2'))
look("word-may-be-a-part-before", 'five two',
     n('2', '2'))
look("word-half-a-hundred", 'half a hundred',
     n('100', '100'))
look("word-a-quarter-of-a-hundred", 'a quarter of a hundred',
     n('100', '100'))
look("word-hundred-before-and-a-number", 'a hundred and four',
     n('100', '100'))
look("word-part-behind-a-ten", 'twenty-four',
     n('4', '4'))
look("word-ten-before-a-unit", 'twenty-four',
     n('20', '20'))
look("word-before-a-scale", 'two million',
     n('2', '2'))
look("word-behind-a-scale", 'a thousand and two',
     n('2', '2'))
look("word-behind-minus", 'minus two',
     n('2', '2'))
look("word-first-unclear-then-certain", 'two tn and two',
     n('2', '2'))
look("word-first-of-two-unclear", 'Two tn or two tn',
     n('2', '2'))
look("word-closer-than-rounded-digits", 'two, or 2.4',
     n('2', '2'))
look("word-no-closer-than-equal-digits", 'two or 2',
     n('2', '2'))
look("word-unclear-behind-rounded-digits", 'two tn or 2.4',
     n('2', '2'))
look("named-in-an-address", 'https://example.org/5',
     n('5', '5'))
look("named-behind-a-hyphen", 'GPT-7',
     n('7', '7'))
look("named-behind-letters", 'v17',
     n('17', '17'))
look("named-first-parts-of-a-version", '3.14.7',
     n('3.14', '3.14', places=2, times=((3, 14, None), (15, 14, None)), decimal='.'))
look("named-first-part-of-a-version", '3.14.7',
     n('3', '3'))
look("not-named-as-a-later-part-of-a-version", '3.14.7',
     n('14.7', '14.7', places=1, decimal='.'))
look("not-named-without-its-point", '3.14.7',
     n('3147', '3147'))
look("named-as-a-marker", 'It fell to\n81. Then it rose',
     n('81', '81'))
look("named-behind-a-caret", '10^n',
     n('10', '10'))
look("named-before-a-long-exponent", '1.5e-1234',
     n('1.5', '1.5', places=1, decimal='.'))
look("named-full-width-claim", 'GPT-3.5 is',
     n('３．５', '3.5', others=('3', '5'), places=1, start=1))
look("not-named-for-a-percentage", 'GPT-24',
     n('24%', '24', kind='percent'))
look("number-as-the-day-of-a-date-is-not-named", '05.05.2026 x',
     n('5', '5'))
look("number-wins-over-name", 'GPT-24 has 24 layers',
     n('24', '24'))
look("date-same", 'on 2026-12-25',
     n('25 December 2026', (2026, 12, 25), kind='date'))
look("date-without-a-day", 'on 25 Dec 2026',
     n('December 2026', (2026, 12, None), kind='date'))
look("date-only-a-month-is-unclear", 'in Dec 2026',
     n('25 December 2026', (2026, 12, 25), kind='date'))
look("date-another-day", 'on 2026-12-25',
     n('24 December 2026', (2026, 12, 24), kind='date'))
look("date-without-a-year", 'am 25. Dezember',
     n('25 December', (None, 12, 25), kind='date'))
look("date-without-a-day-or-year-seen", 'May 2019',
     n('8 May', (None, 5, 8), kind='date'))
look("date-two-readings", 'on 03/04/2026',
     n('3 April 2026', (2026, 4, 3), kind='date'))
look("date-first-unclear-then-same", '03/04/2026 or 3 April 2026',
     n('3 April 2026', (2026, 4, 3), kind='date'))
look("date-first-of-two-unclear", 'Dec 2026 and December 2026',
     n('25 December 2026', (2026, 12, 25), kind='date'))
look("date-in-chinese", '8月5日に',
     n('5 August', (None, 8, 5), kind='date'))
look("date-german-item", '1. Januar 2024: A\n2. Februar 2024: B',
     n('2. Februar 2024', (2024, 2, 2), kind='date', start=3))
look("date-german-certain-in-one-of-two-places", '7. x\n8. Mai y\nam 8. Mai',
     n('8 May', (None, 5, 8), kind='date'))
look("date-german-point-may-end-a-sentence", 'It fell to 8. April 2024 was better',
     n('9 April 2024', (2024, 4, 9), kind='date'))
look("time-to-the-minute", 'at 10:15:04',
     n('10:15', (10, 15, None), kind='time', others=((22, 15, None),)))
look("time-to-the-second", 'at 10:15:04',
     n('10:15:04', (10, 15, 4), kind='time'))
look("time-needs-its-second", 'at 10:15',
     n('10:15:04', (10, 15, 4), kind='time'))
look("time-another", 'at 11:15',
     n('10:15', (10, 15, None), kind='time', others=((22, 15, None),)))
look("number-as-the-year-of-a-date", 'on 25 December 2026',
     n('2026', '2026'))
look("number-as-the-day-of-a-date", 'on 25 December 2026',
     n('25', '25', start=4))
look("number-as-the-last-day", 'on 31 December',
     n('31', '31', start=4))
look("number-past-the-days", 'on 31 December',
     n('32', '32'))
look("number-zero-is-no-day", 'on 31 December',
     n('0', '0'))
look("number-with-decimals-is-no-day", 'on 3 May',
     n('2.5', '2.5', places=1, decimal='.'))
look("percentage-and-the-year-of-a-date", 'on 25 December 2026',
     n('2026%', '2026', kind='percent'))
look("percentage-and-the-day-of-a-date", 'on 25 December 2026',
     n('25%', '25', kind='percent'))
look("number-as-part-of-a-time-stamp", '2026-12-25 10:15:04',
     n('15', '15'))
look("month-with-the-year-of-its-neighbour", 'In January and February 2020',
     n('January 2020', (2020, 1, None), kind='date'))
look("month-in-another-year", 'In January and February 2020',
     n('January 2019', (2019, 1, None), kind='date'))
look("month-after-a-date", 'March 2020 and January',
     n('January 2020', (2020, 1, None), kind='date'))
look("month-inside-a-word-is-none", 'XJanuary and March 2020',
     n('January 2020', (2020, 1, None), kind='date'))
look("month-chinese-range", '2024年1-6月',
     n('January 2024', (2024, 1, None), kind='date'))
look("month-chinese-last-of-a-range", '2024年1月至6月',
     n('June 2024', (2024, 6, None), kind='date'))
look("month-year-only-as-a-word-apart", "nell'ottobre 2020",
     n('October 2020', (2020, 10, None), kind='date'))
look("month-without-a-year-in-the-text", "nell'ottobre 2020",
     n('October 2021', (2021, 10, None), kind='date'))
look("month-and-year-apart", '6月, June came. 2024',
     n('June 2024', (2024, 6, None), kind='date'))
look("month-not-listed-leaves-the-year", 'three years ago. 2020 was',
     n('August 2020', (2020, 8, None), kind='date'))
look("day-with-the-month-of-its-neighbour", 'Vom 5. bis 8. Mai 2020',
     n('5 May 2020', (2020, 5, 5), kind='date'))
look("day-in-chinese-range", '2025年8月5日至8日',
     n('8 August 2025', (2025, 8, 8), kind='date'))
look("day-another", 'Vom 5. bis 8. Mai 2020',
     n('6 May 2020', (2020, 5, 6), kind='date'))
look("day-beside-a-time-and-a-date", 'At 14:30 on 5 and 8 May 2020',
     n('5 May 2020', (2020, 5, 5), kind='date'))
# Days count up to 100 characters behind a date. Here these end inside 12.5, which is no day.
look("day-cut-from-a-decimal-is-none", '8 May 2020 ' + 'x' * 96 + ' 12.5 kg',
     n('12 May 2020', (2020, 5, 12), kind='date'))
look("day-of-a-month-without-a-year", 'Vom 5. bis 8. Mai',
     n('5 May', (None, 5, 5), kind='date'))
look("day-close-enough", '5 xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx 8 May 2020',
     n('5 May 2020', (2020, 5, 5), kind='date'))
look("day-too-far", '5 xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx 8 May 2020',
     n('5 May 2020', (2020, 5, 5), kind='date'))
look("day-close-behind", '8 May 2020 xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx5',
     n('5 May 2020', (2020, 5, 5), kind='date'))
look("day-too-far-behind", '8 May 2020 xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx5',
     n('5 May 2020', (2020, 5, 5), kind='date'))
look("day-cut-by-the-end-of-the-reach", '8 May 2020 xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx12',
     n('1 May 2020', (2020, 5, 1), kind='date'))
look("day-of-two-dates-of-one-month", '5 and 8 May 2020. 5 and 9 May 2020',
     n('5 May 2020', (2020, 5, 5), kind='date'))
look("day-with-a-year-and-no-listed-month", '8. června 2020',
     n('8 June 2020', (2020, 6, 8), kind='date'))
look("day-and-year-apart", 'in 2020, and 5 of them',
     n('5 October 2020', (2020, 10, 5), kind='date'))
look("day-that-is-not-there", 'in 2020, and 5 of them',
     n('6 October 2020', (2020, 10, 6), kind='date'))
look("day-without-a-year-as-a-number", 'May 2019 had 5',
     n('5 May', (None, 5, 5), kind='date'))
look("day-without-a-year-only-rounded", 'May 2019 had 5.2',
     n('5 May', (None, 5, 5), kind='date'))
look("date-year-first-with-points", '2020.03.18は',
     n('18 March 2020', (2020, 3, 18), kind='date'))
look("month-year-first-with-points", '2020. 3. 18. napján',
     n('March 2020', (2020, 3, None), kind='date'))
look("date-inside-a-version-is-none", 'v2020.3.18',
     n('18 March 2020', (2020, 3, 18), kind='date'))
look("mission-name-with-its-year", 'launched on 30 July 2020',
     n('Mars 2020', (2020, 3, None), kind='date', firm=False))
look("mission-name-with-another-year", 'launched on 30 July 2021',
     n('Mars 2020', (2020, 3, None), kind='date', firm=False))
look("month-does-not-take-a-year-from-a-date", 'launched on 30 July 2020',
     n('March 2020', (2020, 3, None), kind='date'))
look("day-search-passes-over-a-time", '10:15 on 8 May 2020',
     n('5 May 2021', (2021, 5, 5), kind='date'))
look("date-nowhere", 'no dates here',
     n('5 June 2021', (2021, 6, 5), kind='date'))

# A sign before a currency counts, and the place shown starts at it.
look("amount-of-the-other-sign-is-unclear", 'a loss of -$3 million',
     n('3 million', '3E+6', others=('3',), places=-6, bare=('3',)))
look("amount-with-its-sign-before-a-dollar-of-a-country", 'so -US$3 million',
     n('-$3 million', '-3E+6', others=('-3',), places=-6, bare=('-3',)))
look("place-of-a-sign-behind-its-currency-starts-at-the-sign", '$-3 and', n('-3', '-3'))
look("sign-counts-across-a-blank-behind-the-currency", 'a loss of -€ 5', n('5', '5'))
look("amount-with-its-sign-before-a-code", 'so -USD 3 million.',
     n('-$3 million', '-3E+6', others=('-3',), places=-6, bare=('-3',)))
look("amount-with-its-sign-before-a-blank", 'so -US$ 3 million',
     n('-$3 million', '-3E+6', others=('-3',), places=-6, bare=('-3',)))
look("place-starts-at-a-full-width-sign-before-the-currency", '\uff0d$3 and', n('-3', '-3'))
look("row-field-behind-a-code-with-its-sign", 'x -USD 5,120,x', n('-5', '-5'))
look("row-field-with-a-decimal", 'INV,5,119.6,USD', n('119.6', '119.6', places=1, decimal='.'))
look("row-fields-with-decimals-are-not-one-number", 'INV,5,120.5,USD', n('5120.5', '5120.5', places=1, decimal='.'))
look("decimals-in-brackets-are-one-number", '[5,120.5]', n('5,120.5', '5120.5', places=1, decimal='.'))
look("percentage-and-points-are-unclear", 'it was 5 percentage points', n('5%', '5', kind='percent'))

# A year of the text is not rounded to the year that is asked for.
look("year-next-to-another-year-is-unclear", 'in 2019 it', n('2020', '2020'))
look("year-rounded-from-a-number-that-is-no-year", 'in 2019, and 2,019 of them', n('2020', '2020'))


# Other notations: each with one that is right and one that is not.
look('time-with-a-word', 'um 8.30 Uhr',
     n('8:30', (8, 30, None), kind='time', others=((20, 30, None),)))
look('another-time-with-a-word', 'um 8.30 Uhr',
     n('9:30', (9, 30, None), kind='time', others=((21, 30, None),)))
look('time-by-the-part-of-the-day', 'um 7 Uhr abends',
     n('19 Uhr', (19, 0, None), kind='time'))
look('time-by-the-other-part-of-the-day', 'um 7 Uhr abends',
     n('7 Uhr', (7, 0, None), kind='time'))
look('number-that-may-be-the-time', 'The train at 14.05',
     n('14:05', (14, 5, None), kind='time'))
look('number-that-is-another-time', 'The train at 14.05',
     n('14:50', (14, 50, None), kind='time'))
look('time-that-the-number-may-be', 'at 14:00',
     n('14', '14', unit=('time', '3600'), times=((14, 0, None),)))
look('hour-as-a-word', 'at eight',
     n('8 p.m.', (20, 0, None), kind='time'))
look('hour-of-a-word-that-is-another', 'at eight',
     n('9 p.m.', (21, 0, None), kind='time'))
look('number-and-a-time-without-minutes', 'at 7 p.m.',
     n('19', '19'))
look('time-without-minutes-and-a-number', 'around 7 of them',
     n('7 p.m.', (19, 0, None), kind='time'))
look('time-four-digits-with-hours', 'at 1430 hours',
     n('14:30', (14, 30, None), kind='time'))
look('length-of-time-in-several-parts', 'in 2 hours, 3 minutes and 23 seconds',
     n('2:03:23', (2, 3, 23), kind='time'))
look('minutes-and-seconds-as-a-length', 'in 3:45',
     n('225', '225', unit=('time', '1')))
look('a-result-with-a-colon', '24-22',
     n('24:22', (24, 22, None), kind='time', others=((0, 22, None),)))
look('hours-of-a-length-in-a-joined-time', 'in 4h21',
     n('4', '4', unit=('time', '3600'), times=((4, 21, None), (16, 21, None)), seconds=15660))
look('joined-time-and-the-length-written-out', 'in 4 hours 21 minutes',
     n('4h21', (4, 21, None), kind='time', others=((16, 21, None),)))
look('joined-time-of-another-length', 'in 4 hours 22 minutes',
     n('4h21', (4, 21, None), kind='time', others=((16, 21, None),)))
look('amount-in-another-unit', 'in 900 ms',
     n('0.9', '0.9', places=1, unit=('time', '1'), decimal='.'))
look('another-amount-in-another-unit', 'in 900 ms',
     n('0.8', '0.8', places=1, unit=('time', '1'), decimal='.'))
look('amount-in-the-unit-behind-a-range', 'in 90–120 minutes',
     n('1.5', '1.5', places=1, unit=('time', '3600'), decimal='.'))
look('amount-in-a-unit-of-a-composed-number', '長さ1万5000メートル',
     n('15', '15', unit=('length', '1000')))
look('amount-of-money-is-no-metres', '$5 m',
     n('5', '5', unit=('length', '1')))
look('bytes-counted-by-1024', 'of 2 GB',
     n('2,048', '2048', others=('2.048',), swapped=('2.048', 3), unit=('data', '1E+6')))
look('unit-written-out-for-its-letter', '6,87 m weit',
     n('6,87', '6.87', others=('6', '87'), places=2, fields=('6', '87'), unit=('length', '1'), decimal=','))
look('unit-letter-for-a-unit-written-out', '6,87 Metern',
     n('6,87', '6.87', others=('6', '87', '6.87E+6'), places=2, mark='m', fields=('6', '87'), unit=('length', '1'), decimal=','))
look('unit-letter-in-a-row-is-not-the-same', 'x,5 t,7',
     n('5', '5', unit=('mass', '1000000')))
look('fraction-for-a-decimal', 'add ½ cup',
     n('0.5', '0.5', places=1, decimal='.'))
look('fraction-for-another-decimal', 'add ½ cup',
     n('0.7', '0.7', places=1, decimal='.'))
look('composed-number-for-its-digits', 'は3万5000人',
     n('35,000', '35000', others=('35.000',), swapped=('35.000', 3)))
look('composed-number-as-it-is-written', 'x 1兆2,300億 y',
     n('1兆2,300億', '1230000000000', start=1))
look('composed-number-behind-a-currency', 'of -$3万5000',
     n('-35,000', '-35000', others=('-35.000',), swapped=('-35.000', 3)))
look('scale-character-and-a-more-exact-number', 'は1兆2,340億',
     n('1.2', '1.2', others=('1.2E+12',), places=1, mark='兆', decimal='.'))
look('parts-of-a-list-that-the-text-has', 'sections 13 and 14',
     n('13,14', '13.14', others=('13', '14'), places=2, fields=('13', '14'), decimal=','))
look('parts-of-a-list-under-a-decimal-comma', '13 and 14, but 2,5 %',
     n('13,14', '13.14', others=('13', '14'), places=2, fields=('13', '14'), decimal=','))
look('decimal-of-a-claim-is-no-list', '6 of 8',
     n('8,6 %', '8.6', kind='percent', others=('8', '6'), places=1, fields=('8', '6'), decimal=','))
look('field-of-an-indian-number', 'of 12,50,000',
     n('1,250,000', '1250000', others=('1', '250', '0'), fields=('1', '250', '0'), decimal='.'))
look('open-point-in-the-claim', '1,5 kg',
     n('1.500', '1.500', others=('1500',), places=3, swapped=('1500', 0), unit=('mass', '1000')))
look('open-point-where-the-text-shows-its-sign', '1.5 kg',
     n('1.500', '1.500', others=('1500',), places=3, swapped=('1500', 0), unit=('mass', '1000')))
look('open-point-in-the-text', '1.500 kg',
     n('1,5', '1.5', others=('1', '5'), places=1, fields=('1', '5'), unit=('mass', '1000'), decimal=','))
look('open-point-written-alike', '1.500 kg',
     n('1.500', '1.500', others=('1500',), places=3, swapped=('1500', 0), unit=('mass', '1000')))
look('open-point-rounded-as-thousands', '1.498 Gäste',
     n('1500', '1500'))
look('two-scale-words', '2.4 billion',
     n('2.4 million', '2.4E+6', others=('2.4',), places=-5, bare=('2.4',), decimal='.'))
look('abbreviated-scale-word', 'von 1,29 Mrd. Euro',
     n('1,29 Milliarden', '1.29E+9', others=('1', '29', '1.29'), places=-7, fields=('1', '29'), bare=('1', '29', '1.29'), decimal=','))
look('basis-points', 'by 25 basis points',
     n('0.25 percentage points', '0.25', kind='points', places=2, decimal='.'))
look('a-unit-rules-out-a-time', '7.30 euros',
     n('7:30', (7, 30, None), kind='time', others=((19, 30, None),)))
look('number-behind-a-name-may-still-be-a-time', 'A-1 to 20',
     n('1:20', (1, 20, None), kind='time', others=((13, 20, None),)))
look('the-same-written-time-twice', 'at 1430 hours, at 1430 hours',
     n('14:30', (14, 30, None), kind='time'))
look('a-unit-behind-a-name-names-no-amount', 'A5 kg 7 and 1.5 kg',
     n('1500', '1500', unit=('mass', '1')))
look('amount-in-a-row-is-not-seen', 'x,5,120 kg',
     n('5000', '5000', unit=('mass', '1')))
look('a-word-between-number-and-unit-names-no-amount', '1.5 big kilometres',
     n('1500', '1500', others=('1.500E+9',), mark='m', unit=('length', '1')))
look('a-part-of-a-length-is-no-amount-of-its-own', '1 h 30 min',
     n('1800', '1800', unit=('time', '1')))
look('digits-that-do-not-go-up-are-no-parts-of-a-list', '8 and 6',
     n('8,6', '8.6', others=('8', '6'), places=1, fields=('8', '6'), decimal=','))

# A list in the text has no certain value as a decimal.
look('list-in-the-text-is-no-certain-decimal', 'trials [12,15]',
     n('12.2', '12.2', places=1, decimal='.'))
look('part-of-a-list-shows-the-whole-list', 'trials [12,15]',
     n('12', '12'))
look('list-and-the-same-list', 'trials [12,15]',
     n('12,15', '12.15', others=('12', '15'), places=2, firm=False, fields=('12', '15'), listed=True, start=8))
look('list-that-can-be-a-decimal-under-a-decimal-comma', 'trials [12,15], 3,5 of it',
     n('12.2', '12.2', places=1, decimal='.'))
look('decimal-written-like-a-list-is-shown-at-its-own-place', '[12,15], rate 12,15 of it',
     n('12,15', '12.15', others=('12', '15'), places=2, fields=('12', '15'), decimal=',', start=5))
# A list of a claim is a doubt only where the text has all of its parts.
look('parts-of-a-list-that-stand-apart-show-the-first', 'See 13 of them, and then all 14.',
     n('13,14', '13.14', others=('13', '14'), places=2, fields=('13', '14'), decimal=',', start=9))
look('list-of-a-claim-with-a-part-missing', 'groups 4 and 6',
     n('4,5', '4.5', others=('4', '5'), places=1, firm=False, fields=('4', '5'), decimal=',', listed=True, start=7))
look('list-of-a-claim-and-a-list-of-the-text', 'groups 4,5 and 6',
     n('5,6', '5.6', others=('5', '6'), places=1, firm=False, fields=('5', '6'), decimal=',', listed=True, start=7))
look('list-of-a-claim-under-a-decimal-comma', 'trials 12 and 15; 2,5 %',
     n('12,15', '12.15', others=('12', '15'), places=2, firm=False, fields=('12', '15'), listed=True, start=8))
# What several numbers say together is shown with all of them.
look('length-of-time-japanese-is-shown-whole', '作業は1時間30分かかった。',
     n('90', '90', unit=('time', '60')))
look('time-with-a-possible-count-is-shown-whole', 'um 8 Uhr 30 Gäste',
     n('8:30', (8, 30, None), kind='time', others=((20, 30, None),)))
look('hour-alone-is-shown-alone', 'um 8 Uhr 30 Gäste',
     n('8:00', (8, 0, None), kind='time', others=((20, 0, None),)))
look('full-stop-behind-a-length-is-left-out', 'It took 1 h 30 min.',
     n('90', '90', unit=('time', '60')))

look('negative-amount-is-no-time', 'a loss of -€5.50',
     n('5:50', (5, 50, None), kind='time', others=((17, 50, None),)))
look('date-before-a-time-word-is-kept', "on 2026-1-2 o'clock",
     n('2 January 2026', (2026, 1, 2), kind='date'))

# What stands in brackets lets no wrong decimal pass, and is found in other ways to write it.
look('negative-interval-is-no-certain-decimal', '95% CI [-12,15]',
     n('-12.2', '-12.2', places=1, decimal='.'))
look('negative-interval-and-the-same-interval', '95% CI [-12,15]',
     n('-12,15', '-12.15', others=('-12', '-15'), places=2, firm=False, fields=('-12', '-15'), listed=True, start=1))
look('negative-interval-and-one-of-its-ends', '95% CI [-12,15]',
     n('15', '15'))
look('unit-interval-is-not-a-tenth', 'the range [0,1]',
     n('0.1', '0.1', places=1, decimal='.'))
look('pair-in-round-brackets-may-be-the-decimal-asked-for', 'Quote (12,15)',
     n('12,2', '12.2', others=('12', '2'), places=1, fields=('12', '2'), decimal=','))
look('falling-pair-under-a-decimal-comma-is-a-decimal', '(74,3); 1,5',
     n('74,3', '74.3', others=('74', '3'), places=1, fields=('74', '3'), decimal=','))
look('thousand-in-brackets-stays-one-number', 'the town (3,120)',
     n('3120', '3120'))
look('function-arguments-are-two-numbers', 'F(3,120) = 4.2',
     n('120', '120'))
look('enumeration-behind-between-is-a-decimal', 'zwischen 1,25 und 30 Euro',
     n('1,3', '1.3', others=('1', '3'), places=1, fields=('1', '3'), decimal=','))
look('enumeration-without-a-decimal-comma-is-a-list', 'Werte 1,25 und 30',
     n('1,3', '1.3', others=('1', '3'), places=1, fields=('1', '3'), decimal=','))
look('enumeration-under-a-decimal-comma-is-a-decimal', 'Werte 1,25 und 30; 3,1',
     n('1,3', '1.3', others=('1', '3'), places=1, fields=('1', '3'), decimal=','))
look('scaled-decimal-for-one-without-its-scale', 'zwischen 1,25 und 30 Millionen',
     n('1,3 Millionen', '1.3E+6', others=('1', '3', '1.3'), places=-5, fields=('1', '3'), bare=('1', '3', '1.3'), decimal=','))
look('scaled-decimal-too-far-from-one-without-its-scale', 'zwischen 1,25 und 30 Millionen',
     n('1,4 Millionen', '1.4E+6', others=('1', '4', '1.4'), places=-5, fields=('1', '4'), bare=('1', '4', '1.4'), decimal=','))
look('list-of-a-claim-under-a-decimal-comma-with-all-parts', 'Gruppen 1, 2 und 3 um 2,5 %',
     n('1,2', '1.2', others=('1', '2'), places=1, fields=('1', '2'), decimal=',', listed=None, start=8))
look('list-of-a-claim-under-a-decimal-comma-without-a-part', 'Gruppen 1 und 3 um 3,5 %',
     n('1,2', '1.2', others=('1', '2'), places=1, fields=('1', '2'), decimal=',', listed=None, start=8))
# A comma no longer joins hours and the number of the next hours into hours and minutes.
look('hours-behind-a-comma-make-no-minutes', 'walks of 2 h, 3 h and 4 h',
     n('2:03', (2, 3, None), kind='time', others=((14, 3, None),)))
look('hours-behind-a-comma-are-still-hours', 'walks of 2 h, 3 h and 4 h',
     n('3:00', (3, 0, None), kind='time', others=((15, 0, None),)))

def unscaled(slug, text, wanted):
    CASES.value("NumberIndex.has_without_scale", slug, args=[wanted], receiver=new(text))


def scale(written, value, places, start=0):
    return n(written, value, places=places, start=start, others=(written.split()[0],))


MILLION = n('1.2 million', '1.2E+6', others=('1.2',), places=-5, bare=('1.2',), decimal='.')
unscaled("a-table-in-thousands", "Revenue | 1,234 |", MILLION)
unscaled("a-table-in-millions", "1.2", MILLION)
unscaled("too-far-to-round", "1,234", n('1.3 million', '1.3E+6', others=('1.3',), places=-5, bare=('1.3',), decimal='.'))
unscaled("a-counted-thing", "1,234 pages", MILLION)
unscaled("a-word-behind-a-hyphen", "a 1,234-page report", MILLION)
unscaled("a-word-with-a-capital-behind", "1,234 Total", MILLION)
unscaled("no-year-of-the-text", "in 2019", n('2 million', '2E+6', others=('2',), places=-6, bare=('2',)))
unscaled("the-same-digits-beside-a-year", "in 2019 and 2,019", n('2 million', '2E+6', others=('2',), places=-6, bare=('2',)))
unscaled("a-number-without-a-scale-word", "1,234", n('1,200,000', '1200000', others=('1', '200', '0'), fields=('1', '200', '0'), decimal='.'))
unscaled("a-percentage", "5", pct("5%", "5"))
unscaled("a-scale-letter-counts-as-a-scale", "1,234", n('1.2', '1.2', others=('1.2E+6',), places=1, mark='M', decimal='.'))
unscaled("a-value-below-one-thousandth", "0.5", n('0.5 thousand', '5E+2', others=('0.5',), places=-2, bare=('0.5',), decimal='.'))
unscaled("another-sign", "1,234", n('-1.2 million', '-1.2E+6', others=('-1.2',), places=-5, bare=('-1.2',), decimal='.'))
unscaled("the-same-sign", "-1,234", n('-1.2 million', '-1.2E+6', others=('-1.2',), places=-5, bare=('-1.2',), decimal='.'))
# A number with a scale of its own does not lack one.
unscaled("a-number-with-a-scale-of-its-own", "1.2 thousand", MILLION)
unscaled("empty-text", "", MILLION)


unscaled("a-scale-letter-behind-a-currency", "1,234", n('1.2bn', '1.2E+9', others=('1.2',), places=-8, bare=('1.2',), decimal='.', start=1))
unscaled("a-unit-is-no-scale", "1,234", n('1.2', '1.2', places=1, unit=('mass', '1000'), decimal='.'))
unscaled("a-number-with-an-abbreviated-scale", "45 Mio.", n('45 Milliarden', '4.5E+10', others=('45',), places=-9, bare=('45',)))

def stands(slug, text, given):
    CASES.value("NumberIndex.meant", slug, args=[given], receiver=new(text))


stands("percentage", 'up 3.5% on it',
       n('3.5', '3.5', places=1, decimal='.'))
stands("percentage-with-a-comma", 'up 3,5 % on it',
       n('3.5', '3.5', places=1, decimal='.'))
stands("number-itself", '3.5 or 3.5%',
       n('3.5', '3.5', places=1, decimal='.'))
stands("two-that-go-on", '5% of 5 million',
       n('5', '5'))
stands("million", 'about 13 million',
       n('13', '13'))
stands("one-value-written-twice", '5% and 5 percent',
       n('5', '5'))
stands("places-as-given", '5% or 5.0%',
       n('5.0', '5.0', places=1, decimal='.'))
stands("power-does-not-go-on", '10² of it',
       n('10', '10'))
stands("name-only", 'GPT-3.5',
       n('3.5', '3.5', places=1, decimal='.'))
stands("other-digits", '2 and 3',
       n('7', '7'))
stands("no-digits-at-all", 'nothing',
       n('7', '7'))
stands("the-spelling-first", '1234 and 1.234 and 0,5',
       n('1.234', '1.234', others=('1234',), places=3, swapped=('1234', 0)))
stands("spelled-percentage", '5 % or 5%',
       n('5%', '5', kind='percent'))
stands("another-spelling-of-a-percentage", '5 percent',
       n('5%', '5', kind='percent'))
stands("by-value", '1200',
       n('1,200', '1200', others=('1.200',), swapped=('1.200', 3)))
stands("word", 'three of them',
       n('3', '3'))
stands("year-of-a-date", 'in May 2020',
       n('2020', '2020'))
stands("part-of-a-date-only", 'on 25 December',
       n('25', '25'))
stands("mark-given-without-it", '12 of them',
       n('12', '12', others=('1.2E+4',), mark='k'))
stands("number-given-takes-a-letter", 'and 5 k',
       n('5', '5'))
stands("full-width-given", '3.5%',
       n('３．５', '3.5', others=('3', '5'), places=1, start=1))
stands("row-field", 'INV,5,120,USD',
       n('120', '120'))
stands("time-given", 'at 10:15',
       n('10:15', (10, 15, None), kind='time', others=((22, 15, None),)))
stands("percentage-given-takes-the-points", '5 percentage points and 5', n('5%', '5', kind='percent'))
stands("percentage-given-takes-a-plain-number", '5 of it', n('5%', '5', kind='percent'))
stands("points-given-take-the-percentage", '5% and 5', n('5 pp', '5', kind='points'))
stands("percentage-given-takes-no-marked-number", '5 m', n('5%', '5', kind='percent'))
stands("amount-of-the-other-sign-is-not-the-one-meant", 'a loss of -$3 million', n('3', '3'))
stands("amount-with-its-sign", 'a loss of -$3 million', n('-3', '-3'))
stands("amount-with-its-sign-before-a-code", 'a loss of -USD 3 million', n('-3', '-3'))
stands("a-composed-number", "は3万5000人", n('35000', '35000'))
stands("a-composed-number-given", "35,000 of them", n('3万5000', '35000'))
stands("a-list-given-finds-the-list", "trials [12,15]", n('12,15', '12.15', others=('12', '15'), places=2, firm=False, fields=('12', '15'), listed=True, start=8))
stands("a-decimal-given-does-not-find-a-list", "trials [12,15]", n('12,15', '12.15', others=('12', '15'), places=2, fields=('12', '15'), decimal=','))

CASES.value("NumberIndex.has", "same", receiver=new('24 boxes'),
            args=[n('24', '24')])
CASES.value("NumberIndex.has", "rounded-is-not", receiver=new('24.4 boxes'),
            args=[n('24', '24')])
CASES.value("NumberIndex.has", "word", receiver=new('three boxes'),
            args=[n('3', '3')])
CASES.value("NumberIndex.has", "unclear-word-is-not", receiver=new('two tn'),
            args=[n('2', '2')])
CASES.value("NumberIndex.has", "named-is-not", receiver=new('GPT-7'),
            args=[n('7', '7')])
CASES.value("NumberIndex.has", "date", receiver=new('5 May 2020'),
            args=[n('5 May 2020', (2020, 5, 5), kind='date')])
CASES.value("NumberIndex.has", "nothing", receiver=new(''),
            args=[n('9', '9')])

# The decimal sign that the numbers of a text show.
CASES.value("NumberIndex.decimal_sign", "none-without-numbers", receiver=new('no numbers'))
CASES.value("NumberIndex.decimal_sign", "open", receiver=new('1.234 and 1,234'))
CASES.value("NumberIndex.decimal_sign", "point", receiver=new('1.234 and 0.5'))
CASES.value("NumberIndex.decimal_sign", "comma", receiver=new('1.234 and 0,5'))
CASES.value("NumberIndex.decimal_sign", "not-shown-by-a-list", receiver=new("1.500 and [12,15]"))
CASES.value("NumberIndex.decimal_sign", "both", receiver=new('0.5 and 0,5'))
CASES.value("NumberIndex.decimal_sign", "not-shown-by-a-date-or-marker", receiver=new('1. a on 05.05.2026'))


# Rounded and with another sign, with blanks between the digits, or as a share.
look('rounded-percentage-with-the-other-sign', '-2.41%',
     n('2.4%', '2.4', kind='percent', places=1, decimal='.'))
look('rounded-percentage-with-its-own-sign', '-2.41%',
     n('-2.4%', '-2.4', kind='percent', places=1, decimal='.'))
look('other-sign-and-another-rounding', '-2.41%',
     n('2.5%', '2.5', kind='percent', places=1, decimal='.'))
look('rounded-not-in-a-blank-group-too-far', '1 251',
     n('1200', '1200'))
look('rounded-from-a-fraction-behind-a-number', '3 ½',
     n('4', '4'))
look('share-as-a-percentage', '0.8823',
     n('88.2%', '88.2', kind='percent', places=1, decimal='.'))
look('share-as-a-negative-percentage', '-0.8823',
     n('88.2%', '88.2', kind='percent', places=1, decimal='.'))
look('share-that-rounds-to-something-else', '0.8823',
     n('88.3%', '88.3', kind='percent', places=1, decimal='.'))
look('percentage-as-a-share', '88.23%',
     n('0.88', '0.88', places=2, decimal='.'))
look('length-is-no-share', '88.23%',
     n('0.88', '0.88', others=('8.8E+5',), places=2, mark='m', unit=('length', '1'), decimal='.'))
# A date whose year has two digits.
look('year-of-a-date-with-two-digits', 'Signed 25.12.26.',
     n('2026', '2026'))
look('another-year-than-the-date-has', 'Signed 25.12.26.',
     n('2025', '2025'))
look('year-of-a-date-with-slashes', 'Signed 25/12/26.',
     n('2026', '2026'))
look('day-of-a-date-with-hyphens', 'Signed 25-12-26.',
     n('25 December 2026', (2026, 12, 25), kind='date'))
look('another-day-than-the-date-with-hyphens', 'Signed 25-12-26.',
     n('24 December 2026', (2026, 12, 24), kind='date'))
look('date-with-two-different-signs', 'Signed 25/12-26.',
     n('2026', '2026'))
look('digits-that-are-no-day-and-month', 'Signed 13/13/26.',
     n('2026', '2026'))
look('year-of-the-last-century-in-two-digits', 'Born 12.03.58.',
     n('1958', '1958'))
look('german-billion-for-a-trillion', '1 Billion',
     n('1 trillion', '1E+12', others=('1',), places=-12, bare=('1',)))
look('german-billion-for-another-trillion', '1 Billion',
     n('2 trillion', '2E+12', others=('2',), places=-12, bare=('2',)))
# A fraction without an end, written in digits.
look('third-written-in-digits', '1/3 of them',
     n('⅓', '0.3333333333333333333333333333', places=28))
look('third-inside-other-digits', '11/3, 1/30 and 1/3/4',
     n('⅓', '0.3333333333333333333333333333', places=28))
look('third-is-not-two-thirds', '⅔ of them',
     n('⅓', '0.3333333333333333333333333333', places=28))
# Letters as scales of money, currency codes and hyphens.
look('letter-of-money-rounds-a-scale-word', '$4.91 million',
     n('4.9m', '4.9E+6', others=('4.9',), places=-5, bare=('4.9',), decimal='.', start=1))
look('letter-of-money-and-another-amount', '$5.1 million',
     n('4.9m', '4.9E+6', others=('4.9',), places=-5, bare=('4.9',), decimal='.', start=1))
look('amount-with-a-letter-behind-a-code-and-a-blank', 'EUR 1.2 bn in all',
     n('1,200,000,000', '1200000000', others=('1', '200', '0', '0'), fields=('1', '200', '0', '0'), decimal='.'))
look('amount-with-a-letter-before-its-currency', 'a 45 M€ fund',
     n('45,000,000', '45000000', others=('45', '0', '0'), fields=('45', '0', '0'), decimal='.'))
look('letter-far-from-any-currency', 'a 5 m pole',
     n('5,000,000', '5000000', others=('5', '0', '0'), fields=('5', '0', '0'), decimal='.'))
look('letter-scale-in-the-claim-without-a-currency-there', '$50M',
     n('50', '50', others=('5.0E+7',), mark='M'))
look('sign-and-code-give-the-same-amount', 'EUR5 million',
     n('5 million', '5E+6', others=('5',), places=-6, bare=('5',), start=1))
look('signed-code-gives-the-same-amount', '-EUR5',
     n('-$5', '-5'))
look('scale-word-behind-a-hyphen', 'a $5-million plan',
     n('5 million', '5E+6', others=('5',), places=-6, bare=('5',), start=1))
look('another-scale-behind-a-hyphen', 'a $5-billion plan',
     n('5 million', '5E+6', others=('5',), places=-6, bare=('5',), start=1))
look('year-behind-a-prefix-that-differs', 'since mid-2020',
     n('2021', '2021'))
# A point in front of three digits against a blank, and other kinds that round alike.
look('rounded-blank-group-against-a-point', '12.345',
     n('12 000', '12000', others=('12', '0'), firm=False))
look('rounded-point-group-against-a-blank', '134 957',
     n('135.000', '135.000', others=('135000',), places=3, swapped=('135000', 0)))
look('rounded-blank-group-and-another-thousand', '13.456',
     n('12 000', '12000', others=('12', '0'), firm=False))
look('rounded-percentage-in-a-blank-group', '1 249 %',
     n('1200 %', '1200', kind='percent'))
look('rounded-percentage-in-thousands', '1.498 %',
     n('1.500 %', '1.500', kind='percent', others=('1500',), places=3, swapped=('1500', 0)))
look('negative-rounded-from-a-positive', '2.41%',
     n('-2.4%', '-2.4', kind='percent', places=1, decimal='.'))
look('rounded-amount-with-the-other-sign', 'a loss of -$1.23 million',
     n('1.2 million', '1.2E+6', others=('1.2',), places=-5, bare=('1.2',), decimal='.', start=1))
# A letter is a scale beside a currency, and is open where one text leaves the currency out.
look('letter-of-money-against-one-without-a-currency', '4.91m',
     n('4.9m', '4.9E+6', others=('4.9',), places=-5, bare=('4.9',), decimal='.', start=1))
look('letter-without-a-currency-against-money', '$4.91m',
     n('4.9', '4.9', others=('4.9E+6',), places=1, mark='m', unit=('length', '1'), decimal='.'))
look('letter-of-money-against-a-number-without-a-scale', '412.3',
     n('412m', '4.12E+8', others=('412',), places=-6, bare=('412',), start=1))
look('number-without-a-scale-against-money-with-a-letter', '$4.91m',
     n('4.9', '4.9', places=1, decimal='.'))
look('number-without-a-scale-against-money-that-rounds-otherwise', '$4.96m',
     n('4.9', '4.9', places=1, decimal='.'))
look('scale-word-against-a-letter', '4.91M',
     n('4.9 million', '4.9E+6', others=('4.9',), places=-5, bare=('4.9',), decimal='.'))
look('scale-word-against-a-letter-that-rounds-otherwise', '4.96M',
     n('4.9 million', '4.9E+6', others=('4.9',), places=-5, bare=('4.9',), decimal='.'))
look('number-in-full-against-a-letter', '412.3M',
     n('412,000,000', '412000000', others=('412', '0', '0'), fields=('412', '0', '0'), decimal='.'))
look('letter-that-is-also-a-unit-against-a-scale-word', '4.91 million',
     n('4.9', '4.9', others=('4.9E+6',), places=1, mark='m', unit=('length', '1'), decimal='.'))
look('letter-that-is-also-a-unit-and-rounds-otherwise', '4.96 million',
     n('4.9', '4.9', others=('4.9E+6',), places=1, mark='m', unit=('length', '1'), decimal='.'))
# Amounts with a scale word rounded to tens.
look('millions-rounded-to-tens', '848 million',
     n('850 million', '8.50E+8', others=('850',), places=-6, bare=('850',)))
look('millions-rounded-to-tens-too-far', '790 million',
     n('850 million', '8.50E+8', others=('850',), places=-6, bare=('850',)))
look('millions-with-decimals-are-not-rounded-to-tens', '2.48 million',
     n('2.50 million', '2.50E+6', others=('2.50',), places=-4, bare=('2.50',), decimal='.'))
# Thousands in front of a currency.
look('thousands-mark-for-the-number-in-full', '850,000',
     n('850', '850', others=('8.50E+5', '8.50E+14'), mark='T€'))
look('thousands-mark-rounded-from-a-number-in-full', '848,000',
     n('850', '850', others=('8.50E+5', '8.50E+14'), mark='T€'))
look('thousands-mark-and-a-number-too-far', '860,000',
     n('850', '850', others=('8.50E+5', '8.50E+14'), mark='T€'))
look('scale-word-for-a-thousands-mark', '850 T€',
     n('850 thousand', '8.50E+5', others=('850',), places=-3, bare=('850',)))
look('thousands-mark-written-alike', '850 T€',
     n('850', '850', others=('8.50E+5', '8.50E+14'), mark='T€'))
# A decade, and a date with points and a year of two digits.
look('year-of-a-decade', 'in the mid-90s',
     n('1990', '1990'))
look('year-of-a-german-decade', 'die 90er Jahre',
     n('1990', '1990'))
look('year-of-a-french-decade', 'les années 90',
     n('1990', '1990'))
look('year-of-a-spanish-decade', 'los años 90',
     n('1990', '1990'))
look('two-digits-of-a-decade-with-its-century', 'in the 1990s',
     n('90', '90'))
look('year-of-another-decade', 'in the 90s',
     n('1980', '1980'))
look('year-inside-a-decade', 'in the 90s',
     n('1995', '1995'))
look('year-of-a-decade-of-another-century', 'in the 1990s',
     n('1890', '1890'))
look('digits-that-name-no-decade', '90 seconds',
     n('1990', '1990'))
look('year-of-a-date-with-points-and-two-digits', 'Born 3.5.98.',
     n('1998', '1998'))
look('day-of-a-date-with-points-and-two-digits', 'Born 3.5.98.',
     n('3 May 1998', (1998, 5, 3), kind='date'))
look('points-inside-a-longer-row-are-no-date', 'version 2.3.5.98',
     n('1998', '1998'))

CASES.exclude("NumberIndex", "covered-through: NumberIndex.relation builds one for every vector")
CASES.unreached("def _has_alone(", "unreachable: no public name of the stem asks for it, only the checks on calculations with a table do")
CASES.unreached("key=lambda way: (-len(way), way)",
                "unreachable: sorts the month names while the module is loaded, and no call sorts them again")


# ----------------------------------------------------------------------------- centuries, decades and other units
def years(text, value, *, years, part=None, early=False, **fields):
    """The number of a century or decade, with the years that it names."""
    return obj("_NumberOfYears", **dict(n(text, value, **fields).fields), years=years, part=part, early=early)


look("a-century-holds-a-year", "It was built in 1876.",
     years('19', '19', start=4, years=(1800, 1900)))
look("a-century-does-not-hold-a-year", "It was built in 1876.",
     years('18', '18', start=4, years=(1700, 1800)))
look("a-century-with-the-first-year-of-the-next", "It was built in 1900.",
     years('19', '19', start=4, years=(1800, 1900)))
look("a-century-and-an-amount-like-a-year", "It lies 1520 metres high.",
     years('16', '16', start=4, years=(1500, 1600)))
look("a-century-and-a-sum-of-money", "It cost $1850 then.",
     years('19', '19', start=4, years=(1800, 1900)))
look("a-century-and-people-like-a-year", "It has 1850 inhabitants.",
     years('19', '19', start=4, years=(1800, 1900)))
look("a-century-in-roman-numerals", "Il date du XIXe siècle.",
     years('19', '19', start=4, years=(1800, 1900)))
look("a-century-in-other-roman-numerals", "Il date du XVIIIe siècle.",
     years('19', '19', start=4, years=(1800, 1900)))
look("no-roman-numeral-of-a-century", "Il date du IIXe siècle.",
     years('19', '19', start=4, years=(1800, 1900)))
look("a-century-in-words", "It is of the nineteenth century.",
     years('19', '19', start=4, years=(1800, 1900)))
look("a-century-in-german-words", "Es ist aus dem einundzwanzigsten Jahrhundert.",
     years('21', '21', start=4, years=(2000, 2100)))
look("a-century-in-french-words", "Il date du vingtième siècle.",
     years('20', '20', start=4, years=(1900, 2000)))
look("a-century-in-spanish-words", "Es del siglo diecinueve.",
     years('19', '19', start=4, years=(1800, 1900)))
look("a-siglo-in-roman-numerals", "Es de los siglos XVIII y XIX.",
     years('19', '19', start=4, years=(1800, 1900)))
look("a-siglo-in-digits", "Es de los siglos 18 y 19.",
     years('19', '19', start=4, years=(1800, 1900)))
look("a-century-in-russian", "Он из девятнадцатого века.",
     years('19', '19', start=4, years=(1800, 1900)))
look("a-century-in-signs", "それは十九世紀のものだ。",
     years('19', '19', start=4, years=(1800, 1900)))
look("a-century-in-signs-of-ten", "それは二十世紀のものだ。",
     years('20', '20', start=4, years=(1900, 2000)))
look("a-century-in-digits-and-signs", "それは19世紀のものだ。",
     years('19', '19', start=4, years=(1800, 1900)))
look("the-first-of-two-centuries", "It is of the 18th and 19th centuries.",
     years('18', '18', start=4, years=(1700, 1800)))
look("a-century-beyond-the-21st", "It will be in the 35th century.",
     years('19', '19', start=4, years=(1800, 1900)))
look("a-decade-in-a-century", "It is of the 1870s.",
     years('19', '19', start=4, years=(1800, 1900)))
look("a-century-is-no-decade", "It is of the 19th century.",
     years('1870', '1870', unit=('time', '1'), start=4, years=(1870, 1879)))
look("a-decade-holds-a-year", "It was built in 1996.",
     years('1990', '1990', unit=('time', '1'), start=4, years=(1990, 1999)))
look("a-decade-does-not-hold-a-year", "It was built in 1986.",
     years('1990', '1990', unit=('time', '1'), start=4, years=(1990, 1999)))
look("a-decade-in-words", "It was in the nineties.",
     years('1990', '1990', unit=('time', '1'), start=4, years=(1990, 1999)))
look("a-decade-in-french-words", "C'était dans les années soixante-dix.",
     years('1970', '1970', unit=('time', '1'), start=4, years=(1970, 1979)))
look("a-decade-behind-its-word", "C'était dans les années 90.",
     years('1990', '1990', unit=('time', '1'), start=4, years=(1990, 1999)))
look("a-short-decade-and-a-year", "It was built in 1996.",
     years('90', '90', unit=('time', '1'), start=7, years=(90, 99)))
look("a-short-decade-and-another-year", "It was built in 1986.",
     years('90', '90', unit=('time', '1'), start=7, years=(90, 99)))
look("a-short-decade-and-a-century", "It is of the 20th century.",
     years('90', '90', unit=('time', '1'), start=7, years=(90, 99)))
look("the-1800s-hold-1876", "It was built in 1876.",
     years('1800', '1800', unit=('time', '1'), start=4, years=(1800, 1899)))
look("the-1800s-hold-1805", "It was built in 1805.",
     years('1800', '1800', unit=('time', '1'), start=4, years=(1800, 1899)))
look("an-age-in-a-decade", "She was 24 years old then.",
     years('20', '20', unit=('time', '1'), start=7, years=(20, 29)))
look("an-early-century-and-a-short-year", "It fell in 476 to them.",
     years('5', '5', start=4, years=(400, 500)))
look("the-late-part-holds-a-year", "It was built in 1887.",
     years('19', '19', start=9, years=(1800, 1900), part=(65, 100)))
look("the-early-part-does-not-hold-it", "It was built in 1887.",
     years('19', '19', start=10, years=(1800, 1900), part=(0, 35)))
look("near-the-early-part", "It was built in 1845.",
     years('19', '19', start=10, years=(1800, 1900), part=(0, 35)))
look("the-second-half-does-not-hold-it", "It was built in 1845.",
     years('19', '19', start=23, years=(1800, 1900), part=(50, 100)))
look("the-first-half-and-the-second", "It is of the second half of the nineteenth century.",
     years('19', '19', start=22, years=(1800, 1900), part=(0, 50)))
look("the-late-part-and-the-early-in-digits", "It is of the early 19th century.",
     years('19', '19', start=9, years=(1800, 1900), part=(65, 100)))
look("the-late-part-and-both", "It is of the early 19th century and the late 19th century.",
     years('19', '19', start=9, years=(1800, 1900), part=(65, 100)))
look("the-late-part-and-no-part", "It is of the 19th century.",
     years('19', '19', start=9, years=(1800, 1900), part=(65, 100)))
look("a-part-behind-signs", "It was built in 1887.",
     years('19', '19', years=(1800, 1900), part=(50, 100)))
look("a-part-in-german", "Es wurde 1887 gebaut.",
     years('19', '19', start=11, years=(1800, 1900), part=(0, 35)))
look("the-turn-of-a-century", "It was built in 1899.",
     years('20', '20', start=16, years=(1900, 2000), part=(-10, 10)))
look("the-turn-that-can-be-the-next", "It was built in 1899.",
     years('19', '19', start=16, years=(1800, 1900), part=(-10, 10)))
look("the-first-of-two-at-a-turn", "It was built in 1899.",
     years('19', '19', start=16, years=(1800, 1900), part=(90, 110)))
look("a-decade-with-a-part", "It was built in 1999.",
     years('1990', '1990', unit=('time', '1'), start=10, years=(1990, 1999), part=(0, 35)))
look("a-year-inside-and-one-outside", "It was built in 1750 and restored in 1876.",
     years('19', '19', start=4, years=(1800, 1900)))
look("a-year-inside-and-a-century-outside", "It is of the 18th century and was restored in 1876.",
     years('19', '19', start=4, years=(1800, 1900)))
look("a-year-inside-and-its-century", "It was built in the 20th century, in 1957.",
     years('1950', '1950', unit=('time', '1'), start=4, years=(1950, 1959)))
look("a-year-inside-and-a-part-outside", "It was built in the early 20th century and restored in 1957.",
     years('1950', '1950', unit=('time', '1'), start=4, years=(1950, 1959)))
look("a-short-decade-inside-and-one-outside", "It was built in the 80s and restored in 1996.",
     years('90', '90', unit=('time', '1'), start=7, years=(90, 99)))
look("a-decade-and-another-one-without-its-century", "It formed in the seventies and split up in 1985.",
     years('1980', '1980', unit=('time', '1'), start=4, years=(1980, 1989)))
look("a-century-and-nineteen-rooms", "It has nineteen rooms.",
     years('19', '19', start=4, years=(1800, 1900)))
look("an-ending-behind-a-year", "Он построен в 1876 г. там.",
     years('19', '19', start=4, years=(1800, 1900)))
look("a-german-year-in-front-of-its-verb", "Es wurde 1893 gebaut.",
     years('19', '19', start=4, years=(1800, 1900)))
look("before-christ-in-both", "It is of the fifth century BC.",
     years('5', '5', start=4, years=(400, 500), early=True))
look("before-christ-in-one", "It was made in 1750 BC.",
     years('18', '18', start=4, years=(1700, 1800)))
look("before-christ-counts-backwards", "It was made in 1790 BC.",
     years('18', '18', start=10, years=(1700, 1800), part=(0, 35), early=True))
look("before-christ-in-signs", "紀元前1750年のものだ。",
     years('18', '18', start=4, years=(1700, 1800), early=True))
look("a-year-at-the-end-of-a-century", "It is of the 19th century.",
     n('1900', '1900'))
look("a-year-inside-a-century", "It is of the 19th century.",
     n('1850', '1850'))
look("a-year-in-the-middle-of-a-decade", "It was in the mid-seventies.",
     n('1975', '1975'))
look("a-year-in-the-middle-of-a-century", "It is of the middle of the 19th century.",
     n('1850', '1850'))
look("a-year-at-an-end-of-a-half", "It is of the second half of the 19th century.",
     n('1850', '1850'))
look("a-year-at-no-end-of-the-late-part", "It is of the late 19th century.",
     n('1801', '1801'))
look("the-year-2100-ends-a-century", "It will melt by the end of the 21st century.",
     n('2100', '2100'))
look("a-year-with-a-short-form", "It was in '86 there.",
     n('1986', '1986'))
look("a-century-of-years-and-a-year", "It was in the 1900s.",
     n('1950', '1950'))
look("an-amount-in-inches", "It is 10 inches long.",
     n('25.4', '25.4', places=1, unit=('length', '0.01'), decimal='.'))
look("an-amount-of-round-miles", "It is 30 miles away.",
     n('50', '50', unit=('length', '1000')))
look("an-amount-of-pfund", "Es wiegt 2 Pfund.",
     n('1', '1', unit=('mass', '1000')))
look("an-amount-of-pounds-in-pfund", "Es wiegt 2 Pfund.",
     n('0.9', '0.9', places=1, unit=('mass', '1000'), decimal='.'))
look("an-amount-of-tons", "It weighs 2 tons.",
     n('2,000', '2000', others=('2.000',), swapped=('2.000', 3), unit=('mass', '1000')))
look("an-amount-of-months-in-days", "It took 2 months.",
     n('60', '60', unit=('time', '86400')))
look("an-amount-of-days-in-months", "It took 60 days.",
     n('2', '2', unit=('months', '1')))
look("a-temperature-in-the-other-scale", "It was 68 °F.",
     n('20', '20', unit=('celsius', '1')))
look("a-temperature-in-the-first-scale", "It was 20 °C.",
     n('68', '68', unit=('fahrenheit', '1')))
look("a-temperature-below-zero", "It was 14 °F.",
     n('-10', '-10', unit=('celsius', '1')))
look("dimensions-share-a-unit", "It is 24 by 36 inches.",
     n('61', '61', unit=('length', '0.01')))
look("a-comma-of-three-digits-as-decimals", "It was 940,277 Mio. Euro.",
     n('940.3 million', '9.403E+8', others=('940.3',), places=-5, bare=('940.3',), decimal='.'))
look("a-comma-with-a-unit-as-decimals", "It weighs 1,249 kg.",
     n('1.25', '1.25', places=2, unit=('mass', '1000'), decimal='.'))
look("always-is-no-number", "It is open 24/7 there.",
     n('24', '24'))
look("per-mille-in-words", "It is 5 per mille.",
     n('0.5%', '0.5', kind='percent', places=1, decimal='.'))
look("a-megabyte-in-kilobytes", "It has 2 MB.",
     n('2048', '2048', unit=('data', '1000')))

CASES.value("_with_years", "the-first-of-two-centuries", args=[n('18', '18', start=4), "the 18th and 19th centuries"])
CASES.value("_with_years", "a-decade-with-a-part", args=[n('1980', '1980', unit=('time', '1'), start=9), "the late 1980s"])
CASES.value("_with_years", "a-number-of-people", args=[n('19', '19'), "19 people"])
CASES.value("_with_years", "a-siglo-in-digits", args=[n('19', '19', start=9), "el siglo 19"])
CASES.value("_with_unit_of_years", "years-in-signs", args=[n('50', '50'), "50年かかった"])
CASES.value("_with_unit_of_years", "a-decade-in-signs", args=[n('50', '50'), "50年代の家"])
CASES.value("_with_unit_of_years", "a-year-in-signs", args=[n('1950', '1950'), "1950年の家"])
CASES.value("_with_unit_of_years", "a-number-alone", args=[n('50', '50'), "50 of them"])

CASES.value("_may_say", "tens-for-forty-five", args=[obj("NotRead", whole=True, part=False, time=False, text="forty-five guests", years=frozenset()), n('45', '45')])
CASES.value("_may_say", "tens-for-a-year", args=[obj("NotRead", whole=True, part=False, time=False, text="forty-five guests", years=frozenset()), n('1954', '1954')])
CASES.value("_may_say", "hundreds-for-240", args=[obj("NotRead", whole=True, part=False, time=False, text="two hundred guests", years=frozenset()), n('240', '240')])
CASES.value("_may_say", "hundreds-for-forty-five", args=[obj("NotRead", whole=True, part=False, time=False, text="two hundred guests", years=frozenset()), n('45', '45')])
CASES.value("_may_say", "thousands-for-2450", args=[obj("NotRead", whole=True, part=False, time=False, text="two thousand guests", years=frozenset()), n('2,450', '2450', others=('2.450',), swapped=('2.450', 3))])
CASES.value("_may_say", "fifteen-hundred-for-1500", args=[obj("NotRead", whole=True, part=False, time=False, text="fifteen hundred guests", years=frozenset()), n('1500', '1500')])
CASES.value("_may_say", "thousands-for-45000", args=[obj("NotRead", whole=True, part=False, time=False, text="two thousand guests", years=frozenset()), n('45,000', '45000', others=('45.000',), swapped=('45.000', 3))])
CASES.value("_may_say", "hundreds-for-45000", args=[obj("NotRead", whole=True, part=False, time=False, text="two hundred guests", years=frozenset()), n('45,000', '45000', others=('45.000',), swapped=('45.000', 3))])
CASES.value("_may_say", "half-a-million-for-500000", args=[obj("NotRead", whole=True, part=True, time=False, text="half a million guests", years=frozenset()), n('500,000', '500000', others=('500.000',), swapped=('500.000', 3))])
CASES.value("_may_say", "half-a-million-for-a-year", args=[obj("NotRead", whole=True, part=True, time=False, text="half a million guests", years=frozenset()), n('1954', '1954')])
CASES.value("_may_say", "thousands-for-millions", args=[obj("NotRead", whole=True, part=False, time=False, text="two thousand guests", years=frozenset()), n('45,000,000', '45000000', others=('45', '0', '0'), fields=('45', '0', '0'), decimal='.')])
CASES.value("_may_say", "nineteen-fifty-four", args=[obj("NotRead", whole=True, part=False, time=False, text="in nineteen fifty-four", years=frozenset()), n('1954', '1954')])
CASES.value("_may_say", "nineteen-fifty", args=[obj("NotRead", whole=False, part=False, time=False, text="in nineteen fifty", years=frozenset()), n('1950', '1950')])
CASES.value("_may_say", "a-viertelmillion-in-both-readings", args=[obj("NotRead", whole=True, part=False, time=False, text="eine Viertelmillion Gäste", years=frozenset()), n('250.000', '250.000', others=('250000',), places=3, swapped=('250000', 0))])
CASES.value("_may_say", "a-part-for-a-percentage", args=[obj("NotRead", whole=False, part=True, time=False, text="a third of them", years=frozenset()), n('33%', '33', kind='percent')])
CASES.value("_may_say", "a-part-for-decimals", args=[obj("NotRead", whole=False, part=True, time=False, text="half of them", years=frozenset()), n('0.5', '0.5', places=1, decimal='.')])
CASES.value("_may_say", "no-words", args=[obj("NotRead", whole=False, part=False, time=False, text="some guests", years=frozenset()), n('45', '45')])
CASES.value("_may_say", "words-for-a-time", args=[obj("NotRead", whole=False, part=False, time=True, text="at half past seven", years=frozenset()), n('7:30', (7, 30, None), kind='time', others=((19, 30, None),))])

CASES.value("_in_thousands", "behind-the-number", args=[n('7.784.157', '7784157', decimal=','), "7.784.157 TEUR"])
CASES.value("_in_thousands", "in-front-of-the-number", args=[n('68.982', '68.982', others=('68982',), places=3, swapped=('68982', 0), start=3), "T€ 68.982"])
CASES.value("_in_thousands", "no-thousands", args=[n('68.982', '68.982', others=('68982',), places=3, swapped=('68982', 0)), "68.982 EUR"])
CASES.value("_in_thousands", "a-percentage", args=[n('68 %', '68', kind='percent'), "68 % T€"])

CASES.value("_roman", "too-large", args=["CCCC"])
CASES.value("_may_say", "a-year-in-words-for-a-century", args=[obj("NotRead", whole=True, part=False, time=False, text="in nineteen fifty-four", years=frozenset()), years('20', '20', start=4, years=(1900, 2000))])
CASES.value("_may_say", "a-few-words-for-a-century", args=[obj("NotRead", whole=True, part=False, time=False, text="two hundred people", years=frozenset()), years('16', '16', start=4, years=(1500, 1600))])
read("full-width-sign-point-comma-and-degrees", "＋０．６２℃ －１．５ ９，３８５地点 １，２３４．５")
CASES.value("_is_in_full", "a-number-with-decimals", args=[n('412.5', '412.5', places=1, decimal='.'), 1])
CASES.value("_is_in_full", "thousands-in-full", args=[n('412,000', '412000', others=('412.000',), swapped=('412.000', 3)), 3])
CASES.value("_with_years", "the-turn-of-two-centuries", args=[n('19', '19', start=16), "the turn of the 19th and 20th centuries"])
CASES.value("_with_years", "the-second-of-two-at-a-turn", args=[n('20', '20', start=25), "the turn of the 19th and 20th centuries"])
look("a-century-in-one-sign", "それは九世紀のものだ。",
     years('9', '9', start=4, years=(800, 900)))
look("tons-of-the-claim", "It weighs 6,614 pounds.",
     n('3', '3', unit=('mass', '907184.74')))
CASES.value("compare_numbers", "a-comma-of-three-digits-as-decimals", args=[n('940.3 million', '9.403E+8', others=('940.3',), places=-5, bare=('940.3',), decimal='.'), n('940,277 Mio', '9.40277E+11', others=('9.40277E+8', '940.277', '940277'), places=-6, swapped=('9.40277E+8', -3), bare=('940.277', '940277'))])
unscaled("a-number-in-full-and-a-table-in-millions", "Revenue ($m): 412.3", n('412,300,000', '412300000', others=('412', '300', '0'), fields=('412', '300', '0'), decimal='.'))
unscaled("a-number-in-full-with-decimals", "Revenue ($m): 412.3", n('412.5', '412.5', places=1, decimal='.'))
unscaled("a-number-in-both-readings", "Umsatz in Tausend: 370", n('370.000', '370.000', others=('370000',), places=3, swapped=('370000', 0)))
unscaled("a-number-in-front-of-a-year", "Revenue ($m): 412.3 in 2024", n('412,300,000', '412300000', others=('412', '300', '0'), fields=('412', '300', '0'), decimal='.'))
CASES.value("NumberIndex.has_without_scale", "only-scales-that-are-named", args=[n('412,300,000', '412300000', others=('412', '300', '0'), fields=('412', '300', '0'), decimal='.')], kwargs={"named_only": True}, receiver=new("Revenue: 412.3"))
CASES.value("NumberIndex.has_without_scale", "a-scale-that-is-named", args=[n('412,300,000', '412300000', others=('412', '300', '0'), fields=('412', '300', '0'), decimal='.')], kwargs={"named_only": True}, receiver=new("Revenue ($m): 412.3"))

# ----------------------------------------------------------------------------- ledger
CASES.retire("read_numbers:full-width-sign-point-comma", "withdrawn: the sign for degrees Celsius is read as a unit now")
