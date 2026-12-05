"""Conformance cases for ``verify_quotes``: inputs and the intended outcome of each.

Quote matching is the core of the stem: ``normalize_quote_text`` decides which spellings of
a quotation count as the same text, ``quote_match`` decides how a quotation is found in a
record, and the three anchor functions decide which part of the record a location hint
selects. A value case names no value; capture stores what the basis returns. A refusal
case names the class reference and message it expects and, as ``guard``, the expression
or statement of the stem the exception comes from.

What the stem does with the file system, the clock, the environment and the process
(reading the config and the pages, the command line) is excluded as ``effectful``; the
functions that check their arguments before the first such read are covered up to that
read, and the statements from it on are declared unreached. Loading a sibling script is not
such a read, so the functions that name the question page, the normalized-records
directory, a record and its sidecar are covered: a configuration they refuse is refused
with ``SystemExit`` by the sibling that validates it. Every pure function is covered. Whatever depends on the interpreter's Unicode tables (compatibility
folding, case folding, which characters count as white space) is frozen as the tables of
the interpreter that captured the vectors; the capture records its version. Comments say
why an input was chosen.
"""

from decimal import Decimal
from pathlib import Path

from tests._conformance_cases import Cases

CASES = Cases("verify_quotes")

NORMALIZE = 'unicodedata.normalize("NFKC", value)'
COUNT = "text.count(quote)"
PAGE_REQUEST = 'location_hint.strip()'
FULLMATCH = 're.fullmatch(r"(?:page|p\\.)[ \\t]*[:#-]?[ \\t]*(\\d+)", location_hint.strip(), re.IGNORECASE)'
PAGE_MARKERS = "_PAGE_ANCHOR_RE.finditer(body)"
HEADINGS = "_HEADING_RE.finditer(body)"
TITLE = 'frontmatter.get("title")'


def norm(slug, value):
    """One input through ``normalize_quote_text``, with line-break hyphens kept and then removed."""
    CASES.value("normalize_quote_text", slug, args=[value])
    CASES.value("normalize_quote_text", f"{slug}-dehyphenated", args=[value], kwargs={"dehyphenate_line_breaks": True})


# ----------------------------------------------------------------------------- constants
for name in ("SCHEMA_VERSION", "EXIT_OK", "EXIT_NOT_VERIFIED", "EXIT_INVALID", "RESULT_VERIFIED", "RESULT_QUOTE_NOT_FOUND",
             "RESULT_SOURCE_NOT_NORMALIZED", "RESULT_QUOTE_AMBIGUOUS", "RESULT_ANCHOR_NOT_FOUND",
             "RESULT_QUOTE_NOT_AT_ANCHOR", "RESULT_STRUCTURED_VIEW_MISSING", "RESULT_STRUCTURED_VIEW_CORRUPT",
             "RESULT_ANCHOR_POINTER_NOT_FOUND", "RESULT_ANCHOR_TARGET_NOT_SCALAR", "RESULT_ANCHOR_VALUE_MISMATCH",
             "GROUNDING_FORM_QUOTE", "GROUNDING_FORM_ANCHOR", "GROUNDING_FORMS", "ANCHOR_ENTRY_FIELDS", "ANCHOR_POLICY",
             "GROUNDING_QUOTE_INVALID", "GROUNDING_ANCHOR_INVALID", "ANCHOR_REMEDIATION", "ANCHOR_REMEDIATION_FALLBACK"):
    CASES.constant(name)

# ----------------------------------------------------------------------------- normalize_quote_text
# Nothing to normalize, and the plainest inputs.
for slug, value in (("empty", ""), ("plain", "hello world"), ("single-character", "a"), ("digits-and-marks", "Table 3: 12.5% (n=40)"),
                    ("already-normal", "the quick brown fox"), ("ascii-punctuation", "a,b;c:d!e?f(g)[h]{i}<j>"),
                    ("ascii-apostrophe-and-quote", "it's \"fine\""), ("ascii-hyphen", "well-known"),
                    ("ascii-control", "a\x00b\x7fc"), ("trailing-newline", "a\n"), ("leading-newline", "\na")):
    norm(slug, value)

# Case: casefold, not lower. Where the two differ the folded form wins.
for slug, value in (("upper", "HELLO WORLD"), ("mixed-case", "HeLLo WoRLd"), ("sharp-s", "Stra\u00dfe"),
                    ("capital-sharp-s", "STRA\u1e9eE"), ("final-sigma", "\u03a3\u0391\u03a3"), ("lowercase-final-sigma", "\u03c2"),
                    ("dotted-capital-i", "\u0130stanbul"), ("dotless-i", "\u0131I"), ("long-s", "\u017f"),
                    ("greek-tonos", "\u0386"), ("iota-with-dialytika-and-tonos", "\u0390"), ("titlecase-digraph", "\u01c5"),
                    ("cherokee", "\u13a0\uab70"), ("deseret", "\U00010400"), ("latin-small-n-preceded-by-apostrophe", "\u0149"),
                    ("cyrillic", "\u041f\u0420\u0418\u0412\u0415\u0422"), ("ascii-i-is-not-turkish", "I")):
    norm(f"case-{slug}", value)

# Whitespace: ``str.split`` decides, after NFKC has turned the compatibility spaces into U+0020.
WHITESPACE = (("space", " "), ("tab", "\t"), ("lf", "\n"), ("cr", "\r"), ("crlf", "\r\n"), ("vertical-tab", "\x0b"),
              ("form-feed", "\x0c"), ("file-separator", "\x1c"), ("group-separator", "\x1d"), ("record-separator", "\x1e"),
              ("unit-separator", "\x1f"), ("next-line", "\x85"), ("no-break-space", "\xa0"), ("ogham-space", "\u1680"),
              ("en-quad", "\u2000"), ("em-quad", "\u2001"), ("en-space", "\u2002"), ("em-space", "\u2003"),
              ("three-per-em", "\u2004"), ("four-per-em", "\u2005"), ("six-per-em", "\u2006"), ("figure-space", "\u2007"),
              ("punctuation-space", "\u2008"), ("thin-space", "\u2009"), ("hair-space", "\u200a"),
              ("line-separator", "\u2028"), ("paragraph-separator", "\u2029"), ("narrow-no-break-space", "\u202f"),
              ("medium-math-space", "\u205f"), ("ideographic-space", "\u3000"))
for slug, space in WHITESPACE:
    norm(f"ws-{slug}-between", f"a{space}b")
    norm(f"ws-{slug}-around-doubled", f"{space}{space}a{space}{space}b{space}{space}")
norm("ws-mixed-run", " \t\r\n\x0b\x0c\u00a0\u2028 a \r\n\t b \u3000\n")
norm("ws-only", " \t\r\n\u00a0\u3000")
norm("ws-one-space-only", " ")
norm("ws-between-three-words", "one  two\tthree\nfour")
# Characters that look blank but are not white space for ``split``: they are kept, so the text differs from its spaced form.
NOT_WHITESPACE = (("zero-width-space", "\u200b"), ("zero-width-non-joiner", "\u200c"), ("zero-width-joiner", "\u200d"),
                  ("word-joiner", "\u2060"), ("byte-order-mark", "\ufeff"), ("mongolian-vowel-separator", "\u180e"),
                  ("left-to-right-mark", "\u200e"), ("right-to-left-override", "\u202e"), ("braille-blank", "\u2800"),
                  ("hangul-filler", "\u3164"), ("nul", "\x00"), ("delete", "\x7f"), ("zero-width-no-break-space-pair", "\ufeff\u200b"),
                  ("variation-selector", "\ufe0f"), ("object-replacement", "\ufffc"), ("replacement-character", "\ufffd"),
                  ("combining-grapheme-joiner", "\u034f"), ("invisible-separator", "\u2063"))
for slug, mark in NOT_WHITESPACE:
    norm(f"invisible-{slug}-inside", f"a{mark}b")
    norm(f"invisible-{slug}-around", f"{mark}a b{mark}")

# Hyphens and dashes: five are mapped to U+002D; NFKC maps two more (and U+2011 reaches the table as U+2010).
for slug, dash in (("hyphen", "\u2010"), ("non-breaking-hyphen", "\u2011"), ("figure-dash", "\u2012"), ("en-dash", "\u2013"),
                   ("em-dash", "\u2014")):
    norm(f"dash-{slug}-tight", f"a{dash}b")
    norm(f"dash-{slug}-spaced", f"a {dash} b")
    norm(f"dash-{slug}-before-line-break", f"a{dash}\nb")
    norm(f"dash-{slug}-doubled", f"a{dash}{dash}b")
for slug, dash in (("small-hyphen-minus", "\ufe63"), ("fullwidth-hyphen-minus", "\uff0d")):  # NFKC maps these, the table does not
    norm(f"dash-{slug}-tight", f"a{dash}b")
    norm(f"dash-{slug}-before-line-break", f"a{dash}\nb")
for slug, dash in (("horizontal-bar", "\u2015"), ("minus-sign", "\u2212"), ("hyphen-bullet", "\u2043"), ("armenian-hyphen", "\u058a"),
                   ("hebrew-maqaf", "\u05be"), ("two-em-dash", "\u2e3a"), ("wave-dash", "\u301c"), ("tilde", "~"),
                   ("underscore", "_"), ("double-ascii-hyphen", "--"), ("ascii-hyphen-minus", "-")):  # none of these is a hyphen here
    norm(f"dash-kept-{slug}", f"a{dash}b")
    norm(f"dash-kept-{slug}-before-line-break", f"a{dash}\nb")

# The soft hyphen is deleted, and a deleted hyphen is no longer a line-break hyphen.
norm("soft-hyphen-inside-word", "co\u00adoperate")
norm("soft-hyphen-doubled", "co\u00ad\u00adoperate")
norm("soft-hyphen-alone", "\u00ad")
norm("soft-hyphen-at-ends", "\u00adword\u00ad")
norm("soft-hyphen-before-line-break", "ex\u00ad\nample")
norm("soft-hyphen-after-hyphen-before-line-break", "ex-\u00ad\nample")
norm("soft-hyphen-after-line-break", "ex-\n\u00adample")
norm("soft-hyphen-between-spaces", "a \u00ad b")

# Quotes and apostrophes: eight are mapped to ASCII. Their look-alikes are not.
for slug, quote, plain in (("left-single", "\u2018", "'"), ("right-single", "\u2019", "'"), ("single-low-9", "\u201a", "'"),
                           ("single-high-reversed-9", "\u201b", "'"), ("left-double", "\u201c", '"'),
                           ("right-double", "\u201d", '"'), ("double-low-9", "\u201e", '"'),
                           ("double-high-reversed-9", "\u201f", '"')):
    norm(f"quote-{slug}", f"it{quote}s {quote}x{quote}")
    norm(f"quote-{slug}-next-to-ascii", f"{quote}{plain}{quote}")
for slug, quote in (("fullwidth-apostrophe", "\uff07"), ("fullwidth-quotation-mark", "\uff02")):  # NFKC maps these two
    norm(f"quote-{slug}", f"it{quote}s")
for slug, quote in (("single-left-angle", "\u2039"), ("single-right-angle", "\u203a"), ("double-left-angle", "\u00ab"),
                    ("double-right-angle", "\u00bb"), ("prime", "\u2032"), ("double-prime", "\u2033"), ("grave", "`"),
                    ("acute", "\u00b4"), ("modifier-apostrophe", "\u02bc"), ("corner-bracket", "\u300c"),
                    ("low-9-reversed", "\u2e42"), ("heavy-comma-ornament", "\u275d"), ("ascii-backtick-pair", "``")):
    norm(f"quote-not-mapped-{slug}", f"it{quote}s {quote}x{quote}")

# Ligatures, width forms and the other compatibility characters NFKC folds; ones it keeps.
for slug, text in (("fi", "\ufb01le"), ("fl", "\ufb02ow"), ("ff", "\ufb00"), ("ffi", "o\ufb03ce"), ("ffl", "ba\ufb04e"),
                   ("long-s-t", "\ufb05"), ("st", "\ufb06"), ("ij", "\u0133"), ("capital-ij", "\u0132"),
                   ("dz-digraph", "\u01c6"), ("lj-titlecase", "\u01c8"), ("arabic-ligature", "\ufdfa"),
                   ("fullwidth-latin", "\uff21\uff22\uff23"), ("fullwidth-digits", "\uff11\uff12\uff13"),
                   ("fullwidth-punctuation", "\uff01\uff1f"), ("halfwidth-katakana", "\uff76\uff80\uff76\uff85"),
                   ("halfwidth-voiced-kana", "\uff8a\uff9e\uff8a\uff9f"), ("circled-digit", "\u2460"),
                   ("superscript-two", "x\u00b2"), ("subscript-two", "H\u2082O"), ("roman-numeral-four", "\u2163"),
                   ("trade-mark", "x\u2122"), ("degree-celsius", "20\u2103"), ("square-kg", "5\u338f"),
                   ("one-half", "\u00bd"), ("fraction-slash", "1\u20442"), ("ohm-sign", "\u2126"), ("angstrom-sign", "\u212b"),
                   ("kelvin-sign", "\u212a"), ("math-bold-a", "\U0001d400"), ("math-bold-zero", "\U0001d7ce"),
                   ("two-dot-leader", "\u2025"), ("one-dot-leader", "\u2024"), ("ae-ligature", "\u00e6"),
                   ("oe-ligature", "\u0153"), ("capital-oe-ligature", "\u0152"), ("eszett-is-not-compatibility", "\u00df"),
                   ("micro-sign", "\u00b5"), ("ordinal-indicator", "1\u00aa"), ("numero", "\u2116"), ("narrow-nbsp-number", "1\u202f000")):
    norm(f"compat-{slug}", text)

# Ellipses: NFKC spells them out.
norm("ellipsis-character", "wait\u2026 what")
norm("ellipsis-three-periods", "wait... what")
norm("ellipsis-two-dot-leader-and-period", "wait\u2025.")
norm("ellipsis-midline", "a \u22ef b")
norm("ellipsis-bracketed", "a [\u2026] b")
norm("ellipsis-at-end-before-hyphen-break", "a\u2026-\nb")

# Unicode normalization form: composed and decomposed spellings meet, marks are never stripped.
norm("form-composed-e-acute", "caf\u00e9")
norm("form-decomposed-e-acute", "cafe\u0301")
norm("form-without-accent", "cafe")
norm("form-capital-decomposed", "E\u0301COLE")
norm("form-mark-with-no-composite", "x\u0301")
norm("form-lone-combining-mark", "\u0301")
norm("form-mark-after-space", "a \u0301b")
norm("form-two-marks-already-ordered", "a\u0323\u0301")
norm("form-two-marks-reordered", "a\u0301\u0323")
norm("form-mark-after-composed", "\u00e0\u0301")
norm("form-umlaut", "o\u0308")
norm("form-tilde", "n\u0303")
norm("form-ring", "A\u030a")
norm("form-hangul-jamo", "\u1112\u1161\u11ab")
norm("form-hangul-syllable", "\ud55c")
norm("form-devanagari-virama", "\u0915\u094d\u0937")
norm("form-arabic-harakat", "\u0628\u064e")
norm("form-ligature-then-mark", "\ufb01\u0301")
norm("form-canonical-singleton-kelvin-then-mark", "\u212a\u0301")
norm("form-cjk-compatibility-ideograph", "\uf900")
norm("form-greek-ypogegrammeni", "\u1f80")
norm("form-vietnamese-stacked", "\u1ec7")
norm("form-vietnamese-decomposed", "e\u0323\u0302")
norm("form-case-and-accent", "\u00c9COLE")

# Line-break hyphenation: a hyphen, optional blanks, one line feed, optional blanks. Only a line feed ends the line.
HYPHEN_BREAKS = (("plain", "well-\nknown"), ("space-after-hyphen", "well- \nknown"), ("tab-after-hyphen", "well-\t\nknown"),
                 ("blanks-around-the-break", "well-\t \n \tknown"), ("space-before-next-line", "well-\n known"),
                 ("tab-before-next-line", "well-\n\tknown"), ("two-line-feeds", "well-\n\nknown"),
                 ("two-line-feeds-with-blanks", "well-\n \n known"), ("crlf", "well-\r\nknown"), ("cr", "well-\rknown"),
                 ("cr-before-lf", "well-\r\n\nknown"), ("line-separator", "well-\u2028known"),
                 ("paragraph-separator", "well-\u2029known"), ("next-line", "well-\x85known"),
                 ("vertical-tab", "well-\x0bknown"), ("form-feed", "well-\x0cknown"), ("hyphen-after-the-break", "well\n-known"),
                 ("space-before-hyphen", "well -\nknown"), ("double-hyphen", "well--\nknown"),
                 ("hyphen-at-end", "well-\n"), ("hyphen-at-start", "-\nwell"), ("hyphen-alone-with-line-feed", "-\n"),
                 ("hyphen-alone", "-"), ("hyphen-space-alone", "- \n"), ("hyphen-at-end-no-line-feed", "well-"),
                 ("several-breaks", "ex-\nam-\nple"), ("several-breaks-with-blanks", "ex- \n am- \n ple"),
                 ("break-after-digits", "1990-\n1995"), ("break-before-capital", "Non-\nPlayer"),
                 ("no-break-space-before-line-feed", "well-\u00a0\nknown"), ("no-break-space-after-line-feed", "well-\n\u00a0known"),
                 ("ideographic-space-after-hyphen", "well-\u3000\nknown"), ("zero-width-space-after-hyphen", "well-\u200b\nknown"),
                 ("zero-width-space-after-break", "well-\n\u200bknown"), ("hyphen-then-comma", "well-,\nknown"),
                 ("with-quote-and-case", "\u201cNon-\nPlayer\u201d"), ("en-dash-break", "a\u2013\nb"), ("em-dash-break", "a\u2014\nb"),
                 ("hyphen-char-break", "a\u2010\nb"), ("minus-break", "a\u2212\nb"), ("three-lines", "a-\nb-\nc"),
                 ("break-with-trailing-space-at-end", "a- \n "), ("break-in-sentence", "A well-\nknown fact. Another well-\nknown one."),
                 ("break-next-to-soft-hyphen", "a\u00ad-\nb"), ("break-then-hyphen", "a-\n-b"), ("break-between-hyphens", "-\n-"),
                 ("hyphen-run-before-break", "a---\nb"), ("blanks-only-after-hyphen-then-text", "a-   b"))
for slug, text in HYPHEN_BREAKS:
    norm(f"break-{slug}", text)

# Lone surrogates, non-BMP characters, very long inputs.
for slug, text in (("lone-high-surrogate", "\ud800"), ("lone-low-surrogate", "\udfff"), ("surrogate-inside-word", "a\ud800b"),
                   ("low-then-high-surrogate", "\udfff\ud800"), ("two-surrogates-that-do-not-join", "\U0001f600"),
                   ("surrogate-before-hyphen-break", "\ud800-\n\udfff"), ("surrogate-and-case", "A\ud800B"),
                   ("astral-emoji", "\U0001f600"), ("astral-letters-and-case", "\U00010400\U00010428"),
                   ("highest-code-point", "\U0010ffff"), ("noncharacter", "\ufffe\uffff"), ("private-use", "\ue000"),
                   ("emoji-with-joiner", "\U0001f468\u200d\U0001f469"), ("emoji-with-selector", "\u2764\ufe0f")):
    norm(f"text-{slug}", text)
norm("long-letters", "ab" * 300)
norm("long-spaced-words", "a  " * 200)
norm("long-only-white-space", " \t\n\u00a0" * 200)
norm("long-line-break-hyphens", "ab-\n" * 200)
norm("long-hyphen-followed-by-a-blank-run", "a-" + " " * 500 + "b")
norm("long-hyphen-run-then-break", "-" * 300 + "\n")
norm("long-ligatures-expand", "\ufb03" * 200)
norm("long-case-expands", "Stra\u00dfe " * 150)
norm("long-soft-hyphens", "a\u00ad" * 300)
CASES.value("normalize_quote_text", "long-single-line", args=["x" * 1_000])
# The flag is a truth value, not a bool.
for slug, flag in (("true", True), ("false", False), ("one", 1), ("zero", 0), ("none", None), ("empty-text", ""),
                   ("text", "no"), ("empty-list", []), ("list", [0])):
    CASES.value("normalize_quote_text", f"flag-{slug}-with-break", args=["ex-\nample"], kwargs={"dehyphenate_line_breaks": flag})
    CASES.value("normalize_quote_text", f"flag-{slug}-without-break", args=["ex-ample"], kwargs={"dehyphenate_line_breaks": flag})
for slug, value, kind in (("none", None, "None"), ("int", 5, "int"), ("bytes", b"ab", "bytes"), ("list", ["ab"], "list"),
                          ("tuple", ("ab",), "tuple"), ("float", 1.5, "float"), ("bool", True, "bool"), ("dict", {"a": 1}, "dict")):
    CASES.refusal("normalize_quote_text", f"not-text-{slug}", args=[value], raises="builtins.TypeError",
                  message=f"normalize() argument 2 must be str, not {kind}", guard=NORMALIZE)
    CASES.refusal("normalize_quote_text", f"not-text-{slug}-dehyphenated", args=[value],
                  kwargs={"dehyphenate_line_breaks": True}, raises="builtins.TypeError",
                  message=f"normalize() argument 2 must be str, not {kind}", guard=NORMALIZE)

# ----------------------------------------------------------------------------- quote_match
# An exact occurrence wins and is counted as str.count counts: not overlapping, case sensitive.
for slug, text, quote in (
        ("exact-once", "the quick brown fox", "quick brown"), ("exact-whole-text", "quick", "quick"),
        ("exact-twice", "a b a", "a"), ("exact-three-times", "ab ab ab", "ab"), ("exact-overlapping-counts-once-per-start", "aaaa", "aa"),
        ("exact-overlap-odd", "aaa", "aa"), ("exact-at-the-start", "quick fox", "quick"), ("exact-at-the-end", "fox quick", "quick"),
        ("exact-inside-a-word", "example", "ample"), ("exact-single-character", "abc", "b"),
        ("exact-with-line-break", "a\nb", "a\nb"), ("exact-with-crlf", "a\r\nb", "a\r\nb"), ("exact-with-tab", "a\tb", "a\tb"),
        ("exact-non-ascii", "caf\u00e9 au lait", "caf\u00e9"), ("exact-curly-quote-kept", "it\u2019s", "it\u2019s"),
        ("exact-ligature-kept", "\ufb01le", "\ufb01le"), ("exact-with-hyphen-break-kept", "ex-\nample", "ex-\nample"),
        ("exact-uppercase-kept", "Hello", "Hello"), ("exact-with-surrogate", "a\ud800b", "\ud800"),
        ("exact-astral", "x\U0001f600y", "\U0001f600"), ("exact-decomposed-kept", "cafe\u0301", "cafe\u0301"),
        ("exact-nbsp-kept", "a\u00a0b", "a\u00a0b"), ("exact-trailing-space", "ab ", "b "),
        ("exact-only-white-space-quote", "a b", " "), ("exact-line-break-quote", "a\nb\nc", "\n"),
        ("exact-quote-is-the-text-with-a-break", "a-\nb", "a-\nb"),
        # An empty quote is found at every position, and the empty text holds one: the count is len + 1.
        ("exact-empty-quote", "abc", ""), ("exact-empty-quote-in-empty-text", "", ""), ("exact-empty-quote-one-character", "a", ""),
        ("exact-empty-quote-in-text-with-ligature", "\ufb01", ""),
        # Quote longer than the text, and the empty text.
        ("none-quote-longer-than-text", "ab", "abc"), ("none-empty-text", "", "a"), ("none-empty-text-white-space-quote", "", " "),
        ("none-white-space-quote-and-no-space-in-text", "abc", " "), ("none-line-feed-quote-and-none-in-text", "abc", "\n"),
        ("none-no-break-space-quote-vs-text-without", "abc", "\u00a0"), ("none-zero-width-quote", "abc", "\u200b"),
        ("none-quote-normalizes-to-nothing", "abc", "\u00ad"), ("none-quote-normalizes-to-nothing-in-empty-text", "", "\u00ad\u00a0")):
    CASES.value("quote_match", slug, args=[text, quote])
# Normalized matches: each rule alone makes the difference between a miss and a match.
for slug, text, quote in (
        ("normalized-case", "Hello World", "hello world"), ("normalized-case-reverse", "hello world", "HELLO WORLD"),
        ("normalized-sharp-s-folds", "Stra\u00dfe", "STRASSE"), ("normalized-sharp-s-text-side", "STRASSE", "stra\u00dfe"),
        ("normalized-final-sigma", "\u03c3\u03b1\u03c2", "\u03a3\u0391\u03a3"),
        ("normalized-spaces-collapse", "a    b", "a b"), ("normalized-spaces-in-the-quote", "a b", "a    b"),
        ("normalized-lf-in-text", "a\nb", "a b"), ("normalized-crlf-in-text", "a\r\nb", "a b"), ("normalized-cr-in-text", "a\rb", "a b"),
        ("normalized-crlf-in-quote", "a b", "a\r\nb"), ("normalized-tab", "a\tb", "a b"), ("normalized-nbsp", "a\u00a0b", "a b"),
        ("normalized-nbsp-in-quote", "a b", "a\u00a0b"), ("normalized-narrow-nbsp", "1\u202f000", "1 000"),
        ("normalized-ideographic-space", "a\u3000b", "a b"), ("normalized-line-separator", "a\u2028b", "a b"),
        ("normalized-paragraph-separator", "a\u2029b", "a b"), ("normalized-next-line", "a\x85b", "a b"),
        ("normalized-form-feed", "a\x0cb", "a b"), ("normalized-surrounding-space-in-quote", "quick fox", "  quick fox  "),
        ("normalized-surrounding-space-in-quote-in-text", "x quick fox y", "\tquick fox\n"),
        ("normalized-curly-single-in-text", "it\u2019s", "it's"), ("normalized-curly-single-in-quote", "it's", "it\u2019s"),
        ("normalized-left-single", "\u2018x\u2019", "'x'"), ("normalized-low-single", "\u201ax\u201b", "'x'"),
        ("normalized-curly-double", "\u201cquoted\u201d", '"quoted"'), ("normalized-low-double", "\u201ex\u201f", '"x"'),
        ("normalized-curly-double-in-quote", '"quoted"', "\u201cquoted\u201d"),
        ("normalized-en-dash", "a\u2013b", "a-b"), ("normalized-em-dash", "a\u2014b", "a-b"), ("normalized-hyphen-char", "a\u2010b", "a-b"),
        ("normalized-non-breaking-hyphen", "a\u2011b", "a-b"), ("normalized-figure-dash", "a\u2012b", "a-b"),
        ("normalized-dash-in-quote", "a-b", "a\u2014b"), ("normalized-fullwidth-hyphen", "a\uff0db", "a-b"),
        ("normalized-soft-hyphen", "co\u00adoperate", "cooperate"), ("normalized-soft-hyphen-in-quote", "cooperate", "co\u00adoperate"),
        ("normalized-ligature-fi", "\ufb01le", "file"), ("normalized-ligature-in-quote", "file", "\ufb01le"),
        ("normalized-ligature-ffl", "ba\ufb04e", "baffle"), ("normalized-fullwidth", "\uff21\uff22", "ab"),
        ("normalized-superscript", "x\u00b2", "x2"), ("normalized-roman-numeral", "\u2163", "iv"), ("normalized-circled-digit", "\u2460", "1"),
        ("normalized-trade-mark", "x\u2122", "xtm"), ("normalized-ellipsis-in-text", "wait\u2026", "wait..."),
        ("normalized-ellipsis-in-quote", "wait...", "wait\u2026"), ("normalized-composed-for-decomposed", "cafe\u0301", "caf\u00e9"),
        ("normalized-decomposed-for-composed", "caf\u00e9", "cafe\u0301"), ("normalized-hangul-jamo", "\ud55c", "\u1112\u1161\u11ab"),
        ("normalized-reordered-marks", "a\u0323\u0301", "a\u0301\u0323"), ("normalized-kelvin", "5 \u212a", "5 k"),
        ("normalized-everything-at-once", "\u201cThe  \ufb01rst\u00a0well\u2014known\u201d\r\nresult\u2026", '"the first well-known" result...'),
        ("normalized-twice", "A b a B", "a b"), ("normalized-three-times", "X X X", "x"),
        ("normalized-overlapping-counts-once-per-start", "AAAA", "aa"),
        ("normalized-inside-a-word", "EXAMPLE", "ample"), ("normalized-multiple-lines", "one\ntwo\nthree\nfour", "two three"),
        ("normalized-count-after-collapse", "a  b\ta\nb", "a b"),
        ("normalized-hyphen-break-kept-in-both", "ex-\nample", "ex-ample"), ("exact-when-both-carry-the-same-break", "ex-\nample", "ex-\nample"),
        ("normalized-hyphen-break-in-quote-only-spaces", "ex-ample", "ex- \nample"),
        ("normalized-hyphen-with-blanks-in-text", "ex-  \n   ample", "ex-ample"), ("normalized-hyphen-break-wins-over-dehyphenated", "ex-\nample and EXAMPLE", "example"),
        ("normalized-count-is-the-retained-reading-only", "ex-\nample, Example, Example", "example"),
        ("normalized-astral-case", "\U00010400", "\U00010428"), ("normalized-surrogate-and-case", "A\ud800B", "a\ud800b"),
        ("normalized-long-text", "Word " * 300, "word word"), ("normalized-long-count", "A " * 300, "a a"),
        # Dehyphenated: only when the retained-hyphen reading finds nothing.
        ("dehyphenated-break-in-text", "ex-\nample", "example"), ("dehyphenated-break-in-text-with-blanks", "ex- \t\n \tample", "example"),
        ("dehyphenated-two-breaks", "ex-\nam-\nple", "example"), ("dehyphenated-break-in-quote", "example", "ex-\nample"),
        ("dehyphenated-break-in-quote-with-blanks", "example", "ex- \n ample"), ("dehyphenated-twice", "ex-\nample. EX-\nAMPLE.", "example"),
        ("dehyphenated-case", "Ex-\nAmple", "EXAMPLE"), ("dehyphenated-with-surrounding-words", "an ex-\nample here", "an example here"),
        ("dehyphenated-en-dash-break", "ex\u2013\nample", "example"), ("dehyphenated-em-dash-break", "ex\u2014\nample", "example"),
        ("dehyphenated-hyphen-char-break", "ex\u2010\nample", "example"), ("dehyphenated-fullwidth-hyphen-break", "ex\uff0d\nample", "example"),
        ("dehyphenated-nbsp-around-break", "ex-\u00a0\n\u00a0ample", "example"),
        ("dehyphenated-digits", "1990-\n1995", "19901995"), ("dehyphenated-both-sides", "ex-\nample", "exam-\nple"),
        ("dehyphenated-two-breaks-one-quote", "ab-\ncd-\nef", "abcdef"), ("dehyphenated-quote-spans-break", "an ex-\nample of", "an example"),
        ("dehyphenated-hyphen-at-end-of-text", "ex-\nample-\n", "EXAMPLE"), ("retained-hyphen-at-end-of-text", "example-\n", "EXAMPLE"),
        ("retained-reading-wins-though-dehyphenated-counts-more", "Example ex-\nample", "example"),
        ("dehyphenated-long-text", "ab-\n" * 200, "abab")):
    CASES.value("quote_match", slug, args=[text, quote])
# Near misses: the rules above do not go further than they say.
for slug, text, quote in (
        ("miss-one-letter", "the quick brown fox", "the quack brown fox"), ("miss-extra-word", "the quick fox", "the quick brown fox"),
        ("miss-reordered", "the quick fox", "fox quick"), ("miss-paraphrase", "revenue grew", "sales increased"),
        ("miss-accent-dropped", "caf\u00e9", "cafe"), ("miss-accent-added", "cafe", "caf\u00e9"), ("miss-wrong-accent", "caf\u00e9", "caf\u00e8"),
        ("miss-hyphen-vs-space", "well-known", "well known"), ("miss-space-vs-hyphen", "well known", "well-known"),
        ("miss-hyphen-vs-nothing", "well-known", "wellknown"), ("miss-hyphen-break-vs-space", "ex-\nample", "ex ample"),
        ("miss-hyphen-break-with-a-blank-line", "ex-\n\nample", "example"), ("miss-hyphen-break-with-crlf", "ex-\r\nample", "example"),
        ("miss-hyphen-break-with-cr", "ex-\rample", "example"), ("miss-hyphen-break-line-separator", "ex-\u2028ample", "example"),
        ("miss-hyphen-break-zero-width-space", "ex-\u200b\nample", "example"), ("miss-hyphen-break-hyphen-after-line-feed", "ex\n-ample", "example"),
        ("miss-hyphen-break-with-a-space-before-hyphen", "ex -\nample", "example"), ("miss-hyphen-break-double-hyphen", "ex--\nample", "example"),
        ("miss-minus-sign-vs-hyphen", "a\u2212b", "a-b"), ("miss-horizontal-bar-vs-hyphen", "a\u2015b", "a-b"),
        ("miss-em-dash-vs-two-hyphens", "a\u2014b", "a--b"), ("miss-backtick-vs-apostrophe", "it`s", "it's"),
        ("miss-acute-vs-apostrophe", "it\u00b4s", "it's"), ("miss-prime-vs-apostrophe", "it\u2032s", "it's"),
        ("miss-angle-quote-vs-quote", "\u00abx\u00bb", '"x"'), ("miss-zero-width-space-inside", "ab", "a\u200bb"),
        ("miss-zero-width-space-in-text", "a\u200bb", "ab"), ("miss-word-joiner", "a\u2060b", "ab"),
        ("miss-bom", "\ufeffab", "xab"), ("miss-different-digit", "in 1990", "in 1991"), ("miss-different-number-format", "1,000", "1000"),
        ("miss-trailing-punctuation", "end.", "end!"), ("miss-case-and-letter", "Hello", "hellp"),
        ("miss-sharp-s-lower-vs-ss-prefix", "stra\u00dfe", "strase"), ("miss-turkish-dotless", "\u0131", "i"),
        ("normalized-dotted-capital-i-folds-to-i-and-a-mark", "\u0130", "i"), ("miss-lone-surrogate-absent", "ab", "\ud800"),
        ("miss-surrogate-differs", "a\ud800", "a\udfff"), ("miss-astral-differs", "\U0001f600", "\U0001f601"),
        ("miss-long-text", "x" * 600, "x" * 599 + "y"), ("miss-long-quote", "xy", "x" * 600),
        ("miss-normalizes-to-nothing", "abc", "\u200b" * 3 + "\u00ad"),
        ("miss-quote-only-hyphen-break", "abc", "-\n"), ("miss-normalized-quote-empty-white-space", "abc", " \t\n "),
        ("miss-normalized-quote-empty-soft-hyphen", "abc", "\u00ad"), ("miss-normalized-quote-empty-nbsp", "abc def", "\u00a0")):
    CASES.value("quote_match", slug, args=[text, quote])
CASES.value("quote_match", "exact-count-large", args=["a" * 600, "a"])
CASES.value("quote_match", "normalized-count-large", args=["A" * 600, "a"])
CASES.value("quote_match", "exact-quote-by-keyword", kwargs={"text": "a b a", "quote": "a"})
# Types the code does not check: a list or tuple counts like text, bytes count only bytes.
CASES.value("quote_match", "text-list-counts-members", args=[["a", "b", "a"], "a"])
CASES.value("quote_match", "text-tuple-counts-members", args=[("a", "b"), "b"])
CASES.value("quote_match", "text-bytes-and-quote-bytes", args=[b"abc abc", b"abc"])
for slug, text, quote, kind in (("text-none", None, "a", "NoneType"), ("text-int", 5, "a", "int"), ("text-float", 1.5, "a", "float")):
    CASES.refusal("quote_match", slug, args=[text, quote], raises="builtins.AttributeError",
                  message=f"'{kind}' object has no attribute 'count'", guard=COUNT)
for slug, quote, kind in (("quote-none", None, "None"), ("quote-int", 5, "int"), ("quote-bytes", b"a", "bytes"), ("quote-list", ["a"], "list")):
    CASES.refusal("quote_match", slug, args=["abc", quote], raises="builtins.TypeError",
                  message=f"count() argument 1 must be str, not {kind}", guard=COUNT)
CASES.refusal("quote_match", "text-bytes-and-quote-str", args=[b"abc", "a"], raises="builtins.TypeError",
              message="argument should be integer or bytes-like object, not 'str'", guard=COUNT)
CASES.refusal("quote_match", "text-bytes-and-quote-bytes-without-a-match", args=[b"abc", b"x"], raises="builtins.TypeError",
              message="normalize() argument 2 must be str, not bytes", guard=NORMALIZE)
CASES.refusal("quote_match", "text-list-without-a-match", args=[["a"], "x"], raises="builtins.TypeError",
              message="normalize() argument 2 must be str, not list", guard=NORMALIZE)

# ----------------------------------------------------------------------------- page_anchor
PAGES = ("Page 1\nFirst page text.\n\nPage 2\nSecond page text.\nPage 3\nThird page text.\n")
CASES.value("page_anchor", "first-page", args=[PAGES, "page 1"])
CASES.value("page_anchor", "middle-page", args=[PAGES, "page 2"])
CASES.value("page_anchor", "last-page-runs-to-the-end", args=[PAGES, "page 3"])
CASES.value("page_anchor", "page-absent", args=[PAGES, "page 4"])
CASES.value("page_anchor", "page-zero-absent", args=[PAGES, "page 0"])
# The label of a page that is not found or not unique is built from the number, not copied from the hint.
for slug, hint in (("capital", "Page 9"), ("upper", "PAGE 9"), ("p-dot", "p. 9"), ("p-dot-capital-tight", "P.9"), ("colon", "page: 9"),
                   ("hash", "page #9"), ("padded", "  page 9  "), ("leading-zero", "page 09"), ("tab", "page\t9")):
    CASES.value("page_anchor", f"label-of-a-missing-page-{slug}", args=[PAGES, hint])
for slug, hint in (("capital", "Page 2"), ("p-dot", "p. 2"), ("upper-tight", "P.2"), ("padded", " page:2 ")):
    CASES.value("page_anchor", f"label-of-an-ambiguous-page-{slug}", args=["Page 2\na\nPage 2\nb\n", hint])
CASES.value("page_anchor", "number-is-compared-as-text-not-as-a-prefix", args=["Page 10\nten\nPage 1\none\n", "page 1"])
CASES.value("page_anchor", "number-is-compared-as-text-not-as-a-prefix-ten", args=["Page 10\nten\nPage 1\none\n", "page 10"])
CASES.value("page_anchor", "leading-zeros-are-part-of-the-number", args=["Page 3\nx\nPage 03\ny\n", "page 03"])
CASES.value("page_anchor", "leading-zeros-in-the-hint-only", args=["Page 3\nx\n", "page 03"])
CASES.value("page_anchor", "leading-zeros-in-the-marker-only", args=["Page 03\nx\n", "page 3"])
CASES.value("page_anchor", "only-marker-in-body", args=["Page 1", "page 1"])
CASES.value("page_anchor", "marker-followed-by-nothing-but-a-line-feed", args=["Page 1\n", "page 1"])
CASES.value("page_anchor", "empty-body", args=["", "page 1"])
CASES.value("page_anchor", "body-without-markers", args=["Just text.\nMore text.\n", "page 1"])
CASES.value("page_anchor", "two-markers-for-the-same-page-are-ambiguous", args=["Page 2\na\nPage 2\nb\n", "page 2"])
CASES.value("page_anchor", "three-markers-for-the-same-page-are-ambiguous", args=["Page 2\na\nPage 2\nb\nPage 2\nc\n", "page 2"])
CASES.value("page_anchor", "ambiguous-page-among-others", args=["Page 1\na\nPage 2\nb\nPage 2\nc\nPage 3\nd\n", "page 2"])
CASES.value("page_anchor", "ambiguous-page-only-by-style", args=["Page 2\na\n<!-- page 2 -->\nb\n", "page 2"])
CASES.value("page_anchor", "ambiguity-does-not-depend-on-the-other-page", args=["Page 2\na\nPage 2\nb\nPage 3\nc\n", "page 3"])
CASES.value("page_anchor", "section-ends-at-the-next-marker-whatever-its-number", args=["Page 5\nfive\nPage 2\ntwo\n", "page 5"])
CASES.value("page_anchor", "marker-numbers-out-of-order", args=["Page 3\nthree\nPage 1\none\nPage 2\ntwo\n", "page 1"])
CASES.value("page_anchor", "text-before-the-first-marker-is-not-a-page", args=["Preface\nPage 1\none\n", "page 1"])
CASES.value("page_anchor", "text-after-the-marker-on-blank-lines", args=["Page 1\n\n\nbody\n\n\nPage 2\ntwo", "page 1"])
# What a hint may look like: the prefix, the optional separator, and blanks.
for slug, hint in (("lower", "page 7"), ("capital", "Page 7"), ("upper", "PAGE 7"), ("mixed", "pAgE 7"), ("p-dot", "p. 7"),
                   ("p-dot-capital", "P. 7"), ("p-dot-tight", "p.7"), ("page-tight", "page7"), ("page-many-spaces", "page    7"),
                   ("page-tab", "page\t7"), ("page-colon", "page: 7"), ("page-colon-tight", "page:7"), ("page-hash", "page #7"),
                   ("page-hash-tight", "page#7"), ("page-hyphen", "page-7"), ("page-hyphen-spaced", "page - 7"), ("page-space-then-hyphen", "page -7"),
                   ("p-dot-colon", "p.:7"), ("p-dot-hash", "p. #7"), ("p-dot-hyphen", "p.-7"), ("blanks-before-separator", "page \t: 7"),
                   ("padded", "  page 7  "), ("padded-with-line-feed", "\npage 7\n"), ("padded-with-tab", "\tp.7\t"),
                   ("padded-with-nbsp", "\u00a0page 7\u00a0"), ("padded-with-ideographic-space", "\u3000page 7\u3000"),
                   ("padded-with-crlf", "\r\npage 7\r\n")):
    CASES.value("page_anchor", f"hint-{slug}", args=["Page 6\nsix\nPage 7\nseven\nPage 8\neight\n", hint])
# Hints that are not page requests fall through (None), without looking at the body.
for slug, hint in (("empty", ""), ("white-space", " \t\n"), ("word-only", "page"), ("p-only", "p"), ("p-without-dot", "p 7"),
                   ("pg", "pg 7"), ("pages", "pages 7"), ("page-and-word", "page seven"), ("page-with-suffix", "page 7a"),
                   ("page-with-decimal", "page 7.5"), ("page-with-range", "page 7-8"), ("page-with-trailing-text", "page 7 of 9"),
                   ("page-with-leading-text", "see page 7"), ("page-with-two-separators", "page ::7"), ("page-colon-hash", "page:#7"),
                   ("page-line-feed", "page\n7"), ("page-cr", "page\r7"), ("page-nbsp", "page\u00a07"),
                   ("page-plus", "page +7"), ("page-fullwidth-p", "\uff50age 7"),
                   ("number-only", "7"), ("heading", "Introduction"),
                   ("title", "title"), ("section-number", "1.2"), ("roman", "page vii"), ("page-underscore", "page_7"),
                   ("page-dot-after-page", "page. 7"), ("p-dot-dot", "p..7"), ("page-comment", "<!-- page 7 -->")):
    CASES.value("page_anchor", f"not-a-page-request-{slug}", args=["Page 7\nseven\n", hint])
CASES.value("page_anchor", "not-a-page-request-leaves-a-bad-body-alone", args=[None, "Introduction"])
CASES.value("page_anchor", "not-a-page-request-leaves-a-bad-body-alone-int", args=[5, "see page 7"])
# Digits are Unicode digits, compared as text.
CASES.value("page_anchor", "arabic-indic-digit-matches-the-same-marker", args=["Page \u0663\nthree\n", "page \u0663"])
CASES.value("page_anchor", "arabic-indic-digit-is-not-the-ascii-digit", args=["Page 3\nthree\n", "page \u0663"])
CASES.value("page_anchor", "ascii-digit-is-not-the-arabic-indic-digit", args=["Page \u0663\nthree\n", "page 3"])
CASES.value("page_anchor", "fullwidth-digit-marker", args=["Page \uff13\nthree\n", "page \uff13"])
CASES.value("page_anchor", "mixed-digits-are-one-number", args=["Page 3\u0663\nthree\n", "page 3\u0663"])
CASES.value("page_anchor", "long-number", args=["Page " + "9" * 500 + "\nlong\n", "page " + "9" * 500])
# What a marker may look like: a line of its own, in a few spellings.
MARKERS = (("plain", "Page 3"), ("lower", "page 3"), ("upper", "PAGE 3"), ("p-dot", "p. 3"), ("p-dot-capital", "P. 3"),
           ("p-dot-tight", "p.3"), ("page-tight", "page3"), ("colon", "Page: 3"), ("colon-tight", "page:3"), ("hash", "Page #3"),
           ("hyphen", "Page - 3"), ("tab", "Page\t3"), ("many-spaces", "Page     3"), ("indented", "   Page 3"),
           ("indented-with-tab", "\tPage 3"), ("trailing-blanks", "Page 3   "), ("trailing-tab", "Page 3\t"),
           ("html-comment", "<!-- page 3 -->"), ("html-comment-tight", "<!--page 3-->"), ("html-comment-capital", "<!-- Page: 3 -->"),
           ("html-comment-indented", "  <!-- p. 3 -->  "), ("html-comment-open-only", "<!-- page 3"),
           ("html-comment-close-only", "page 3 -->"), ("html-comment-blanks", "<!--   p.3   -->"),
           ("html-comment-tab-after-open", "<!--\tpage 3-->"), ("html-comment-space-before-close", "<!-- page 3\t-->"))
for slug, marker in MARKERS:
    CASES.value("page_anchor", f"marker-{slug}", args=[f"intro\n{marker}\nbody three\nPage 4\nbody four\n", "page 3"])
for slug, marker in (("in-a-sentence", "see page 3"), ("with-trailing-text", "Page 3 of 10"), ("with-leading-text", "On Page 3"),
                     ("with-period", "Page 3."), ("heading", "# Page 3"), ("list-item", "- Page 3"), ("quoted", "> Page 3"),
                     ("two-numbers", "Page 3 4"), ("no-number", "Page"), ("pg", "pg 3"), ("p-no-dot", "p 3"), ("decimal", "Page 3.1"),
                     ("range", "Page 3-4"), ("letter-suffix", "Page 3a"), ("double-separator", "Page ::3"), ("negative", "Page -3 -"),
                     ("comment-with-text", "<!-- page 3 note -->"), ("comment-doubled-open", "<!-- <!-- page 3 -->"),
                     ("two-spaces-in-comment-close", "<!-- page 3 --> x"), ("code-fence", "```page 3"), ("not-at-line-start", "x Page 3"),
                     ("non-breaking-space-prefix", "\u00a0Page 3"), ("non-breaking-space-before-number", "Page\u00a03"),
                     ("fullwidth-letters", "\uff30\uff41\uff47\uff45 3"), ("crlf-terminated", "Page 3\r"), ("form-feed-prefix", "\x0cPage 3")):
    CASES.value("page_anchor", f"not-a-marker-{slug}", args=[f"intro\n{marker}\nbody\n", "page 3"])
# Line ends: only a line feed ends a marker line; a carriage return belongs to the line.
CASES.value("page_anchor", "crlf-body-has-no-markers", args=["Page 1\r\none\r\nPage 2\r\ntwo\r\n", "page 1"])
CASES.value("page_anchor", "crlf-body-with-an-lf-marker-among-them", args=["Page 1\r\none\nPage 2\ntwo\r\n", "page 2"])
CASES.value("page_anchor", "cr-only-body-has-no-markers", args=["Page 1\rone\rPage 2\rtwo\r", "page 2"])
CASES.value("page_anchor", "line-separator-body-has-no-markers", args=["Page 1\u2028one\u2028Page 2\u2028two", "page 1"])
CASES.value("page_anchor", "crlf-inside-a-page-is-kept", args=["Page 1\nline one\r\nline two\r\nPage 2\ntwo\n", "page 1"])
CASES.value("page_anchor", "tabs-and-non-ascii-inside-a-page", args=["Page 1\n\tcaf\u00e9\t\u65e5\u672c\n\nPage 2\n", "page 1"])
CASES.value("page_anchor", "lone-surrogate-inside-a-page", args=["Page 1\na\ud800b\nPage 2\n", "page 1"])
CASES.value("page_anchor", "marker-on-the-last-line-without-a-line-feed", args=["Page 1\none\nPage 2", "page 2"])
CASES.value("page_anchor", "marker-at-the-very-start-and-end", args=["Page 1\nPage 2\nPage 3", "page 2"])
CASES.value("page_anchor", "adjacent-markers-leave-a-page-with-only-a-line-feed", args=["Page 1\nPage 2\nx\n", "page 1"])
CASES.value("page_anchor", "html-comment-marker-ends-the-previous-page", args=["Page 1\none\n<!-- page 2 -->\ntwo\n", "page 1"])
CASES.value("page_anchor", "p-dot-marker-ends-the-previous-page", args=["Page 1\none\np. 2\ntwo\n", "page 1"])
CASES.value("page_anchor", "heading-between-pages-stays-in-the-page", args=["Page 1\n# Heading\nbody\nPage 2\nx\n", "page 1"])
CASES.value("page_anchor", "unrelated-marker-like-line-does-not-end-the-page", args=["Page 1\nsee page 2\nPage 2\nx\n", "page 1"])
CASES.value("page_anchor", "many-pages", args=["".join(f"Page {number}\ntext {number}\n" for number in range(1, 61)), "page 50"])
CASES.value("page_anchor", "many-pages-last", args=["".join(f"Page {number}\ntext {number}\n" for number in range(1, 61)), "page 60"])
CASES.value("page_anchor", "many-pages-absent", args=["".join(f"Page {number}\ntext {number}\n" for number in range(1, 61)), "page 61"])
CASES.value("page_anchor", "long-body-before-the-marker", args=["x\n" * 300 + "Page 1\nend\n", "page 1"])
CASES.value("page_anchor", "keyword-arguments", kwargs={"body": PAGES, "location_hint": "p.2"})
CASES.value("page_anchor", "marker-in-the-hint-is-not-a-request", args=[PAGES, "<!-- page 2 -->"])
CASES.refusal("page_anchor", "hint-none", args=[PAGES, None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'strip'", guard=(PAGE_REQUEST, 1))
CASES.refusal("page_anchor", "hint-int", args=[PAGES, 7], raises="builtins.AttributeError",
              message="'int' object has no attribute 'strip'", guard=(PAGE_REQUEST, 1))
CASES.refusal("page_anchor", "hint-list", args=[PAGES, ["page 1"]], raises="builtins.AttributeError",
              message="'list' object has no attribute 'strip'", guard=(PAGE_REQUEST, 1))
CASES.refusal("page_anchor", "hint-bytes", args=[PAGES, b"page 1"], raises="builtins.TypeError",
              message="cannot use a string pattern on a bytes-like object", guard=FULLMATCH)
for slug, body, kind in (("none", None, "NoneType"), ("int", 5, "int"), ("list", ["Page 1"], "list")):
    CASES.refusal("page_anchor", f"body-{slug}", args=[body, "page 1"], raises="builtins.TypeError",
                  message=f"expected string or bytes-like object, got '{kind}'", guard=PAGE_MARKERS)
CASES.refusal("page_anchor", "body-bytes", args=[b"Page 1\nx", "page 1"], raises="builtins.TypeError",
              message="cannot use a string pattern on a bytes-like object", guard=PAGE_MARKERS)

# ----------------------------------------------------------------------------- section_anchor
DOC = (
    "Preamble line.\n"
    "# Introduction\n"
    "Intro text.\n"
    "## Background\n"
    "Background text.\n"
    "### Detail\n"
    "Detail text.\n"
    "## Methods\n"
    "Methods text.\n"
    "# Results\n"
    "Results text.\n"
    "## Summary of results\n"
    "Summary text.\n"
)
for slug, hint in (("top-level-with-children", "Introduction"), ("child-with-grandchild", "Background"), ("leaf", "Detail"),
                   ("second-child", "Methods"), ("second-top-level-is-ambiguous-with-a-child", "Results"), ("last-child-runs-to-the-end", "Summary")):
    CASES.value("section_anchor", f"matches-{slug}", args=[DOC, hint])
for slug, hint in (("upper", "INTRODUCTION"), ("lower", "introduction"), ("padded", "  Introduction  "), ("padded-with-line-feed", "\nIntroduction\n"),
                   ("fullwidth", "\uff29ntroduction")):
    CASES.value("section_anchor", f"hint-normalization-{slug}", args=[DOC, hint])
DOC_SUMMARY = "# Alpha\na\n## Summary of results\nx\n# Beta\ny\n"
for slug, hint in (("inner-spaces-collapse", "Summary   of\tresults"), ("inner-line-feed", "Summary\nof\nresults"),
                   ("nbsp", "Summary\u00a0of\u00a0results"), ("ideographic-space", "Summary\u3000of\u3000results"),
                   ("line-separator", "summary\u2028of results"), ("crlf", "Summary\r\nof results")):
    CASES.value("section_anchor", f"hint-normalization-{slug}", args=[DOC_SUMMARY, hint])
CASES.value("section_anchor", "label-is-the-heading-text-not-the-hint", args=[DOC, "bACKGROUND"])
CASES.value("section_anchor", "hint-inside-the-heading-text", args=[DOC, "Intro"])
CASES.value("section_anchor", "hint-inside-the-heading-text-unique-word", args=[DOC, "Methods"])
CASES.value("section_anchor", "heading-text-inside-the-hint", args=[DOC, "Methods section of the paper"])
CASES.value("section_anchor", "heading-text-inside-a-longer-hint-with-case", args=[DOC, "THE DETAIL PART"])
CASES.value("section_anchor", "equal-heading-and-hint", args=["# Alpha\nx\n", "Alpha"])
CASES.value("section_anchor", "hint-is-a-substring-of-two-headings-ambiguous", args=[DOC, "result"])
CASES.value("section_anchor", "hint-is-a-substring-of-two-headings-and-one-equal", args=["# Data\na\n# Data sources\nb\n", "Data"])
CASES.value("section_anchor", "hint-contains-two-headings-ambiguous", args=[DOC, "Methods and Results"])
CASES.value("section_anchor", "hint-contains-one-heading-and-equals-another", args=["# Data\na\n## Data and Methods\nb\n", "Data and Methods"])
CASES.value("section_anchor", "same-heading-twice-ambiguous", args=["# Same\na\n# Same\nb\n", "Same"])
CASES.value("section_anchor", "same-heading-at-two-levels-ambiguous", args=["# Same\na\n## Same\nb\n", "same"])
CASES.value("section_anchor", "headings-that-differ-only-by-case-are-ambiguous", args=["# ALPHA\na\n# alpha\nb\n", "Alpha"])
CASES.value("section_anchor", "headings-that-differ-only-by-spacing-are-ambiguous", args=["# a  b\nx\n# a b\ny\n", "a b"])
CASES.value("section_anchor", "no-heading-matches", args=[DOC, "Conclusion"])
CASES.value("section_anchor", "no-heading-matches-body-has-none", args=["Just text.\n", "Introduction"])
CASES.value("section_anchor", "no-heading-matches-empty-body", args=["", "Introduction"])
CASES.value("section_anchor", "empty-hint-matches-nothing", args=[DOC, ""])
CASES.value("section_anchor", "white-space-hint-matches-nothing", args=[DOC, " \t\n"])
CASES.value("section_anchor", "hint-that-normalizes-to-nothing-matches-nothing", args=[DOC, "\u00ad\u00a0"])
CASES.value("section_anchor", "not-found-label-is-the-raw-hint", args=[DOC, "  Not  There\n"])
CASES.value("section_anchor", "ambiguous-label-is-the-raw-hint", args=[DOC, "  Result \r\n"])
CASES.value("section_anchor", "hint-is-not-matched-by-the-body-text", args=[DOC, "Methods text"])
CASES.value("section_anchor", "hint-is-not-matched-by-a-line-that-is-not-a-heading", args=["Preamble\n#Hash\nbody\n", "Hash"])
# Heading syntax: one to six hashes, then blanks, then text; at the start of a line.
for slug, line in (("one-hash", "# Title"), ("two-hashes", "## Title"), ("three-hashes", "### Title"), ("four-hashes", "#### Title"),
                   ("five-hashes", "##### Title"), ("six-hashes", "###### Title"), ("tab-after-hashes", "#\tTitle"),
                   ("many-blanks-after-hashes", "#     Title"), ("trailing-blanks", "# Title   "), ("trailing-tab", "# Title\t"),
                   ("closing-hashes-are-part-of-the-text", "# Title #"), ("closing-hashes-spaced", "## Title ##"),
                   ("inner-spaces", "# A   Title"), ("markup-in-the-text", "# **Title**"), ("link-in-the-text", "# [Title](x)"),
                   ("non-ascii-text", "# T\u00edtulo"), ("cjk-text", "# \u7d50\u679c"), ("text-with-hash", "# Title #2"),
                   ("text-with-tab", "# A\tTitle"), ("crlf-terminated", "# Title\r"), ("crlf-terminated-with-trailing-blank", "# Title \r"),
                   ("nbsp-in-the-text", "# A\u00a0Title"), ("curly-quote-in-the-text", "# It\u2019s a Title"),
                   ("dash-in-the-text", "# A \u2013 Title"), ("ligature-in-the-text", "# Of\ufb01ce")):
    hint = {"non-ascii-text": "t\u00edtulo", "cjk-text": "\u7d50\u679c", "ligature-in-the-text": "office"}.get(slug, "title")
    CASES.value("section_anchor", f"heading-{slug}", args=[f"{line}\nbody\n", hint])
for slug, line in (("seven-hashes", "####### Title"), ("no-space", "#Title"), ("indented", " # Title"), ("tab-indented", "\t# Title"),
                   ("indented-by-nbsp", "\u00a0# Title"), ("hash-only", "#"), ("hash-and-blank-only", "# "), ("hash-and-one-blank-then-nothing", "#\t"),
                   ("setext-underline", "Title\n====="), ("in-a-quote", "> # Title"), ("in-a-list", "- # Title"), ("html-heading", "<h1>Title</h1>"),
                   ("hash-in-the-middle", "x # Title"), ("escaped", "\\# Title"), ("fullwidth-hash", "\uff03 Title"),
                   ("hash-then-nbsp", "#\u00a0Title"), ("hash-then-ideographic-space", "#\u3000Title")):
    CASES.value("section_anchor", f"not-a-heading-{slug}", args=[f"{line}\nbody\n", "title"])
# Empty or blank heading text: the pattern needs one character that is not a line feed, even a carriage return or a no-break space.
CASES.value("section_anchor", "heading-with-two-blanks-then-nothing-matches-every-hint", args=["## \t\nbody\n", "anything"])
CASES.value("section_anchor", "heading-inside-a-code-fence-is-still-a-heading", args=["```\n# Title\n```x\n", "title"])
CASES.value("section_anchor", "heading-with-only-a-carriage-return-matches-every-hint", args=["# \r\nbody\n", "anything"])
CASES.value("section_anchor", "heading-with-only-a-no-break-space-matches-every-hint", args=["# \u00a0\nbody\n", "anything"])
CASES.value("section_anchor", "heading-with-only-a-zero-width-space-does-not-match-every-hint", args=["# \u200b\nbody\n", "anything"])
CASES.value("section_anchor", "heading-with-only-a-soft-hyphen-matches-every-hint", args=["# \u00ad\nbody\n", "anything"])
CASES.value("section_anchor", "blank-heading-and-a-real-one-are-ambiguous", args=["# \u00a0\na\n# Real\nb\n", "Real"])
CASES.value("section_anchor", "blank-heading-and-no-real-one-gives-the-blank-section", args=["# Real\nb\n# \u00a0\nc\n", "none of them"])
CASES.value("section_anchor", "empty-hint-is-not-matched-by-a-blank-heading", args=["# \u00a0\nbody\n", ""])
# Section extent: from the heading to the next heading of the same or a higher level.
CASES.value("section_anchor", "extent-keeps-deeper-headings", args=["# A\na\n## B\nb\n### C\nc\n# D\nd\n", "A"])
CASES.value("section_anchor", "extent-ends-at-a-same-level-heading", args=["## A\na\n### B\nb\n## C\nc\n", "A"])
CASES.value("section_anchor", "extent-ends-at-a-higher-level-heading", args=["## A\na\n# B\nb\n", "A"])
CASES.value("section_anchor", "extent-skips-a-deeper-heading-then-ends-at-a-same-level-one", args=["## A\na\n### x\n#### y\n## C\nc\n", "A"])
CASES.value("section_anchor", "extent-of-a-deeper-heading-ends-at-a-shallower-one", args=["# P\n## A\na\n# Q\nq\n", "A"])
CASES.value("section_anchor", "extent-of-the-last-heading-runs-to-the-end", args=["# A\na\n# B\nb\nlast line", "B"])
CASES.value("section_anchor", "extent-of-a-heading-with-no-body", args=["# A\n# B\nb\n", "A"])
CASES.value("section_anchor", "extent-of-the-only-heading", args=["# A\n", "A"])
CASES.value("section_anchor", "extent-of-the-only-heading-no-line-feed", args=["# A", "A"])
CASES.value("section_anchor", "extent-excludes-text-before-the-heading", args=["before\n\n## A\na\n", "A"])
CASES.value("section_anchor", "extent-level-six-then-level-six", args=["###### A\na\n###### B\nb\n", "A"])
CASES.value("section_anchor", "extent-level-one-keeps-level-six", args=["# A\na\n###### B\nb\n", "A"])
CASES.value("section_anchor", "extent-level-six-ends-at-level-one", args=["###### A\na\n# B\nb\n", "A"])
CASES.value("section_anchor", "extent-ignores-earlier-headings", args=["# A\na\n## B\nb\n## C\nc\n", "C"])
CASES.value("section_anchor", "extent-keeps-crlf-lines", args=["# A\r\nline\r\n## B\r\nx\r\n# C\r\ny\r\n", "A"])
CASES.value("section_anchor", "extent-crlf-heading-label-is-stripped", args=["# Title\r\nbody\r\n", "Title"])
CASES.value("section_anchor", "extent-with-lone-surrogate", args=["# A\na\ud800\n# B\n", "A"])
CASES.value("section_anchor", "extent-with-non-ascii", args=["# A\ncaf\u00e9 \u65e5\u672c\n# B\n", "A"])
CASES.value("section_anchor", "label-is-the-stripped-heading-text", args=["#   Padded title   \nbody\n", "padded"])
CASES.value("section_anchor", "label-keeps-inner-spaces-and-case", args=["# A   Mixed CASE\nbody\n", "mixed case"])
CASES.value("section_anchor", "hint-with-ligature-and-heading-without", args=["# Office hours\nbody\n", "O\ufb03ce"])
CASES.value("section_anchor", "hint-with-curly-quote-and-heading-with-ascii", args=["# It's here\nbody\n", "it\u2019s"])
CASES.value("section_anchor", "hint-with-en-dash-and-heading-with-hyphen", args=["# Well-known\nbody\n", "well\u2013known"])
CASES.value("section_anchor", "hint-decomposed-and-heading-composed", args=["# Caf\u00e9\nbody\n", "cafe\u0301"])
CASES.value("section_anchor", "hint-sharp-s-and-heading-ss", args=["# STRASSE\nbody\n", "stra\u00dfe"])
CASES.value("section_anchor", "hint-with-ellipsis-and-heading-with-periods", args=["# Wait...\nbody\n", "wait\u2026"])
CASES.value("section_anchor", "hint-with-soft-hyphen", args=["# Cooperate\nbody\n", "co\u00adoperate"])
CASES.value("section_anchor", "heading-accent-differs-from-hint", args=["# Caf\u00e9\nbody\n", "cafe"])
CASES.value("section_anchor", "heading-with-a-line-break-hyphen-is-not-dehyphenated", args=["# ex-\nample\nbody\n", "example"])
CASES.value("section_anchor", "hint-with-a-line-break-hyphen-keeps-the-hyphen", args=["# ex-ample\nbody\n", "ex-\nample"])
CASES.value("section_anchor", "hint-is-a-lone-surrogate", args=["# A\ud800B\nbody\n", "\ud800"])
CASES.value("section_anchor", "hint-is-astral", args=["# \U0001f600 party\nbody\n", "\U0001f600"])
# Headings of one length, so that none contains another.
PARTS = "".join(f"## Part {a}{b}{c}\ntext {a}{b}{c}\n" for a in "abc" for b in "abc" for c in "abc")
CASES.value("section_anchor", "many-headings", args=[PARTS, "Part bbc"])
CASES.value("section_anchor", "many-headings-last", args=[PARTS, "Part ccc"])
CASES.value("section_anchor", "many-headings-prefix-is-ambiguous", args=[PARTS, "Part bb"])
CASES.value("section_anchor", "many-headings-hint-is-in-none", args=[PARTS, "Part zzz"])
CASES.value("section_anchor", "long-section", args=["# A\n" + "line\n" * 300 + "# B\nb\n", "A"])
CASES.value("section_anchor", "keyword-arguments", kwargs={"body": DOC, "location_hint": "Methods"})
CASES.refusal("section_anchor", "hint-none", args=[DOC, None], raises="builtins.TypeError",
              message="normalize() argument 2 must be str, not None", guard=NORMALIZE)
CASES.refusal("section_anchor", "hint-int", args=[DOC, 7], raises="builtins.TypeError",
              message="normalize() argument 2 must be str, not int", guard=NORMALIZE)
CASES.refusal("section_anchor", "hint-bytes", args=[DOC, b"Methods"], raises="builtins.TypeError",
              message="normalize() argument 2 must be str, not bytes", guard=NORMALIZE)
for slug, body, kind in (("none", None, "NoneType"), ("int", 5, "int"), ("list", ["# A"], "list")):
    CASES.refusal("section_anchor", f"body-{slug}", args=[body, "Methods"], raises="builtins.TypeError",
                  message=f"expected string or bytes-like object, got '{kind}'", guard=HEADINGS)
CASES.refusal("section_anchor", "body-bytes", args=[b"# A\nx", "A"], raises="builtins.TypeError",
              message="cannot use a string pattern on a bytes-like object", guard=HEADINGS)
CASES.refusal("section_anchor", "body-none-with-an-empty-hint", args=[None, ""], raises="builtins.TypeError",
              message="expected string or bytes-like object, got 'NoneType'", guard=HEADINGS)

# ----------------------------------------------------------------------------- resolve_anchor
FRONT = {"title": "A Study of Heat"}
BODY = "Page 1\nOne.\nPage 2\nTwo.\n# Heading\nUnder heading.\n## Child\nChild text.\n"
# No hint: the body is returned whole, whatever the body or the front matter is.
for slug, hint in (("none", None), ("empty", ""), ("zero", 0), ("empty-list", []), ("false", False)):
    CASES.value("resolve_anchor", f"no-hint-{slug}", args=[FRONT, BODY, hint])
CASES.value("resolve_anchor", "no-hint-returns-a-body-that-is-not-text", args=[None, None, None])
CASES.value("resolve_anchor", "no-hint-returns-the-body-unchanged", args=[{}, "  body \r\n", ""])
CASES.value("resolve_anchor", "no-hint-keyword-arguments", kwargs={"frontmatter": {}, "body": "b", "location_hint": None})
# A hint made only of blanks is still a hint, and finds nothing.
CASES.value("resolve_anchor", "blank-hint-is-a-hint", args=[FRONT, BODY, "   "])
CASES.value("resolve_anchor", "blank-hint-with-line-feed-is-a-hint", args=[FRONT, BODY, "\n"])
CASES.value("resolve_anchor", "invisible-hint-is-a-hint", args=[FRONT, BODY, "\u00ad"])
# Title hints.
for slug, hint in (("title", "title"), ("capital", "Title"), ("upper", "TITLE"), ("normalized-title", "normalized title"),
                   ("normalized-title-capital", "Normalized Title"), ("document-title", "document title"),
                   ("document-title-upper", "DOCUMENT TITLE"), ("padded", "  title  "), ("inner-spaces", "document   title"),
                   ("inner-tab", "normalized\ttitle"), ("inner-line-feed", "document\ntitle"), ("nbsp-inside", "document\u00a0title"),
                   ("fullwidth", "\uff34\uff29\uff34\uff2c\uff45"), ("padded-with-nbsp", "\u00a0title\u00a0")):
    CASES.value("resolve_anchor", f"title-hint-{slug}", args=[FRONT, BODY, hint])
for slug, hint in (("plural", "titles"), ("with-colon", "title:"), ("page-title", "page title"), ("the-title", "the title"),
                   ("document", "document"), ("normalized", "normalized"), ("title-document", "title document"),
                   ("title-hyphen", "doc-title"), ("two-words-with-hyphen", "normalized-title"),
                   ("title-split-by-a-line-break-hyphen", "ti-\ntle"), ("document-title-split-by-a-line-break-hyphen", "docu-\nment title"),
                   ("title-with-a-hyphen-and-a-blank-line", "ti-\n\ntle")):
    CASES.value("resolve_anchor", f"not-a-title-hint-{slug}", args=[FRONT, BODY, hint])
for slug, frontmatter in (("padded-title-is-returned-as-it-is", {"title": "  Padded Title \n"}),
                          ("title-with-line-break", {"title": "Two\nLines"}), ("title-non-ascii", {"title": "Caf\u00e9 \u65e5\u672c"}),
                          ("title-with-surrogate", {"title": "a\ud800"}), ("extra-fields-are-ignored", {"title": "T", "author": "A", "page": 1}),
                          ("title-single-character", {"title": "x"}), ("title-only-markup", {"title": "# Heading"}),
                          ("title-only-a-zero-width-space-is-not-blank", {"title": "\u200b"})):
    CASES.value("resolve_anchor", f"title-found-{slug}", args=[frontmatter, BODY, "title"])
for slug, frontmatter in (("missing", {}), ("none", {"title": None}), ("empty", {"title": ""}), ("blank", {"title": "   "}),
                          ("only-line-feed", {"title": "\n"}), ("only-no-break-space", {"title": "\u00a0"}),
                          ("only-ideographic-space", {"title": "\u3000"}), ("int", {"title": 5}), ("float", {"title": 1.5}),
                          ("bool", {"title": True}), ("bytes", {"title": b"T"}), ("list", {"title": ["T"]}), ("dict", {"title": {"a": "T"}}),
                          ("other-key-case", {"Title": "T"}), ("other-key-name", {"name": "T"})):
    CASES.value("resolve_anchor", f"title-not-found-{slug}", args=[frontmatter, BODY, "title"])
CASES.value("resolve_anchor", "title-hint-wins-over-a-heading-of-that-name", args=[FRONT, "# Title\nx\n", "title"])
CASES.value("resolve_anchor", "title-hint-needs-no-body", args=[FRONT, None, "title"])
CASES.value("resolve_anchor", "title-hint-not-found-needs-no-body", args=[{}, None, "document title"])
CASES.value("resolve_anchor", "title-hint-keyword-arguments", kwargs={"frontmatter": FRONT, "body": "", "location_hint": "TITLE"})
# Page hints: a request that finds nothing is returned as it is, never retried as a section.
CASES.value("resolve_anchor", "page-hint-found", args=[FRONT, BODY, "page 1"])
CASES.value("resolve_anchor", "page-hint-found-p-dot", args=[FRONT, BODY, "p.2"])
CASES.value("resolve_anchor", "page-hint-found-capital", args=[FRONT, BODY, "Page 2"])
CASES.value("resolve_anchor", "page-hint-not-found", args=[FRONT, BODY, "page 9"])
CASES.value("resolve_anchor", "page-hint-not-found-is-not-retried-as-a-section", args=[FRONT, "# Page 9\nx\n", "page 9"])
CASES.value("resolve_anchor", "page-hint-ambiguous", args=[FRONT, "Page 1\na\nPage 1\nb\n", "page 1"])
CASES.value("resolve_anchor", "page-hint-ambiguous-is-not-retried-as-a-section", args=[FRONT, "Page 1\na\nPage 1\nb\n# Page 1\nc\n", "page 1"])
CASES.value("resolve_anchor", "page-hint-padded", args=[FRONT, BODY, "  page 1  "])
CASES.value("resolve_anchor", "page-hint-needs-no-front-matter", args=[None, BODY, "page 1"])
CASES.value("resolve_anchor", "page-hint-in-a-body-without-markers", args=[FRONT, "no markers", "page 1"])
CASES.value("resolve_anchor", "page-hint-keyword-arguments", kwargs={"frontmatter": {}, "body": BODY, "location_hint": "page 2"})
# Section hints: everything that is not the title or a page request.
CASES.value("resolve_anchor", "section-hint-found", args=[FRONT, BODY, "Heading"])
CASES.value("resolve_anchor", "section-hint-child", args=[FRONT, BODY, "child"])
CASES.value("resolve_anchor", "section-hint-found-by-containment", args=[FRONT, BODY, "Head"])
CASES.value("resolve_anchor", "section-hint-not-found", args=[FRONT, BODY, "Missing"])
CASES.value("resolve_anchor", "section-hint-ambiguous", args=[FRONT, "# Same\na\n# Same\nb\n", "Same"])
CASES.value("resolve_anchor", "section-hint-needs-no-front-matter", args=[None, BODY, "Heading"])
CASES.value("resolve_anchor", "section-hint-page-lookalike-is-a-section", args=[FRONT, "# page one\nx\n", "page one"])
CASES.value("resolve_anchor", "section-hint-p-without-dot-is-a-section", args=[FRONT, "# p 3\nx\n", "p 3"])
CASES.value("resolve_anchor", "section-hint-page-with-text-is-a-section", args=[FRONT, "# Page 3 summary\nx\n", "page 3 summary"])
CASES.value("resolve_anchor", "section-hint-blank-body", args=[FRONT, "", "Heading"])
CASES.value("resolve_anchor", "section-hint-title-word-inside-a-longer-hint", args=[FRONT, "# Title page\nx\n", "title page"])
CASES.value("resolve_anchor", "section-hint-keyword-arguments", kwargs={"frontmatter": {}, "body": BODY, "location_hint": "Child"})
CASES.value("resolve_anchor", "section-hint-with-unicode-normalization", args=[FRONT, "# \u00c9tude\nx\n", "e\u0301tude"])
CASES.value("resolve_anchor", "section-hint-with-curly-quote", args=[FRONT, "# It's\nx\n", "It\u2019s"])
CASES.value("resolve_anchor", "section-hint-with-lone-surrogate", args=[FRONT, "# a\ud800\nx\n", "a\ud800"])
for slug, hint, kind in (("int", 5, "int"), ("float", 1.5, "float"), ("bytes", b"title", "bytes"), ("list", ["title"], "list"),
                         ("true", True, "bool"), ("dict", {"a": 1}, "dict")):
    CASES.refusal("resolve_anchor", f"hint-not-text-{slug}", args=[FRONT, BODY, hint], raises="builtins.TypeError",
                  message=f"normalize() argument 2 must be str, not {kind}", guard=NORMALIZE)
for slug, frontmatter, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "title: x", "str"), ("int", 5, "int")):
    CASES.refusal("resolve_anchor", f"title-hint-front-matter-{slug}", args=[frontmatter, BODY, "title"],
                  raises="builtins.AttributeError", message=f"'{kind}' object has no attribute 'get'", guard=TITLE)
CASES.refusal("resolve_anchor", "page-hint-body-none", args=[FRONT, None, "page 1"], raises="builtins.TypeError",
              message="expected string or bytes-like object, got 'NoneType'", guard=PAGE_MARKERS)
CASES.refusal("resolve_anchor", "section-hint-body-none", args=[FRONT, None, "Heading"], raises="builtins.TypeError",
              message="expected string or bytes-like object, got 'NoneType'", guard=HEADINGS)
CASES.refusal("resolve_anchor", "section-hint-body-int", args=[FRONT, 5, "Heading"], raises="builtins.TypeError",
              message="expected string or bytes-like object, got 'int'", guard=HEADINGS)
CASES.refusal("resolve_anchor", "blank-hint-body-none", args=[FRONT, None, "  "], raises="builtins.TypeError",
              message="expected string or bytes-like object, got 'NoneType'", guard=HEADINGS)

# ----------------------------------------------------------------------------- VerifyQuotesError
# The constructor fills in what the shared refusal type needs: exit code 2, no recoverable flag, no remediation,
# a text line that is the bare message, and an empty details mapping for a missing or empty one.
CASES.value("VerifyQuotesError", "code-and-message", args=["SLUG_INVALID", "bad slug"])
CASES.value("VerifyQuotesError", "details", args=["PAGE_INVALID", "m"], kwargs={"details": {"slug": "q", "index": 1}})
CASES.value("VerifyQuotesError", "empty-details-become-a-fresh-mapping", args=["C", "m"], kwargs={"details": {}})
CASES.value("VerifyQuotesError", "none-details-become-a-fresh-mapping", args=["C", "m"], kwargs={"details": None})
CASES.value("VerifyQuotesError", "exit-code", args=["C", "m"], kwargs={"exit_code": 1})
CASES.value("VerifyQuotesError", "exit-code-zero", args=["C", "m"], kwargs={"exit_code": 0})
CASES.value("VerifyQuotesError", "recoverable-true", args=["C", "m"], kwargs={"recoverable": True})
CASES.value("VerifyQuotesError", "recoverable-false", args=["C", "m"], kwargs={"recoverable": False})
CASES.value("VerifyQuotesError", "remediation", args=["C", "m"], kwargs={"remediation": "Fix it."})
CASES.value("VerifyQuotesError", "every-option-in-order", args=["C", "m"], kwargs={
    "details": {"b": 1, "a": 2}, "exit_code": 3, "recoverable": True, "remediation": "r"})
CASES.value("VerifyQuotesError", "every-option-reordered", args=["C", "m"], kwargs={
    "remediation": "r", "recoverable": False, "exit_code": 4, "details": {"a": [1]}})
CASES.value("VerifyQuotesError", "message-with-line-breaks-and-non-ascii", args=["C", "a\r\nb\u00e9\u65e5"])
CASES.value("VerifyQuotesError", "empty-code-and-message", args=["", ""])
CASES.value("VerifyQuotesError", "message-with-lone-surrogate", args=["C", "a\ud800"])
CASES.value("VerifyQuotesError", "exit-code-is-made-an-int", args=["C", "m"], kwargs={"exit_code": 2.9})
CASES.value("VerifyQuotesError", "exit-code-true-is-one", args=["C", "m"], kwargs={"exit_code": True})
CASES.value("VerifyQuotesError", "code-and-message-are-not-checked", args=[None, 5])
CASES.value("VerifyQuotesError", "details-of-another-type-are-kept-when-true", args=["C", "m"], kwargs={"details": [1]})
CASES.value("VerifyQuotesError", "empty-list-details-become-a-mapping", args=["C", "m"], kwargs={"details": []})

# ----------------------------------------------------------------------------- validate_slug
for slug, value in (("plain", "abc"), ("padded", "  abc \n"), ("inner-space", "a b"), ("dash-and-underscore", "a-b_c"),
                    ("dot-inside", "a.b"), ("dot-at-end", "a."), ("two-dots-inside", "a..b"), ("non-ascii", "caf\u00e9"),
                    ("cjk", "\u65e5\u672c"), ("digits", "123"), ("colon", "a:b"), ("tab-inside", "a\tb"), ("line-feed-inside", "a\nb"),
                    ("nbsp-padded", "\u00a0abc\u00a0"), ("ideographic-padded", "\u3000abc\u3000"), ("zero-width-space-is-kept", "\u200b"),
                    ("zero-width-space-then-dot", "\u200b.x"), ("lone-surrogate", "\ud800"), ("hash", "#a"), ("tilde", "~a"),
                    ("single-character", "a"), ("long", "x" * 500), ("question-mark", "a?b"), ("percent-encoded-slash", "a%2Fb"),
                    ("fullwidth-slash-is-not-a-slash", "a\uff0fb"), ("division-slash-is-not-a-slash", "a\u2215b"),
                    ("fullwidth-backslash-is-not-a-backslash", "a\uff3cb"), ("fullwidth-dot-start", "\uff0ea"),
                    ("dot-after-padding-inside", "a .b"), ("dash-start", "-a"), ("underscore-start", "_a")):
    CASES.value("validate_slug", f"valid-{slug}", args=[value])
CASES.value("validate_slug", "valid-by-keyword", kwargs={"slug": " keyword "})
for slug, value, guard in (("empty", "", "not clean_slug"), ("spaces", "   ", "not clean_slug"), ("line-feed", "\n", "not clean_slug"),
                           ("tab-and-crlf", "\t\r\n", "not clean_slug"), ("nbsp-only", "\u00a0", "not clean_slug"),
                           ("ideographic-only", "\u3000", "not clean_slug"), ("form-feed-only", "\x0c", "not clean_slug"),
                           ("next-line-only", "\x85", "not clean_slug"),
                           ("slash-inside", "a/b", '"/" in clean_slug'), ("slash-first", "/a", '"/" in clean_slug'),
                           ("slash-last", "a/", '"/" in clean_slug'), ("slash-only", "/", '"/" in clean_slug'),
                           ("path-with-parent", "a/../x", '"/" in clean_slug'), ("slash-after-padding", " a/b ", '"/" in clean_slug'),
                           ("backslash-inside", "a\\b", r'"\\" in clean_slug'), ("backslash-only", "\\", r'"\\" in clean_slug'),
                           ("backslash-first", "\\a", r'"\\" in clean_slug'), ("backslash-last", "a\\", r'"\\" in clean_slug'),
                           ("hidden", ".hidden", 'clean_slug.startswith(".")'), ("dot", ".", 'clean_slug.startswith(".")'),
                           ("dotdot", "..", 'clean_slug.startswith(".")'), ("hidden-after-padding", "  .x  ", 'clean_slug.startswith(".")'),
                           ("hidden-after-nbsp", "\u00a0.x", 'clean_slug.startswith(".")'), ("dot-config", ".git", 'clean_slug.startswith(".")'),
                           ("dot-with-line-feed", "\n.x", 'clean_slug.startswith(".")')):
    CASES.refusal("validate_slug", f"invalid-{slug}", args=[value], raises="stem.VerifyQuotesError",
                  message=f"invalid question slug: {value}", guard=guard)
CASES.refusal("validate_slug", "invalid-empty-bytes", args=[b""], raises="stem.VerifyQuotesError",
              message="invalid question slug: b''", guard="not clean_slug")
for slug, value, kind in (("none", None, "NoneType"), ("int", 5, "int"), ("list", ["a"], "list"), ("path", Path("a"), "PosixPath")):
    CASES.refusal("validate_slug", f"not-text-{slug}", args=[value], raises="builtins.AttributeError",
                  message=f"'{kind}' object has no attribute 'strip'", guard="slug.strip()")
CASES.refusal("validate_slug", "slash-and-backslash", args=["a/b\\c"], raises="stem.VerifyQuotesError",
              message="invalid question slug: a/b\\c", guard='"/" in clean_slug', backstop=r'"\\" in clean_slug')
# Text tests on bytes raise a TypeError at the first of them; the four tests are one condition.
CASES.refusal("validate_slug", "bytes-have-no-slash-test", args=[b"abc"], raises="builtins.TypeError",
              message="a bytes-like object is required, not 'str'",
              guard=r'not clean_slug or "/" in clean_slug or "\\" in clean_slug or clean_slug.startswith(".")')

# ----------------------------------------------------------------------------- the paths of the workspace
# These only join and validate names; the scripts that know the layout are loaded from the scripts directory. A
# configuration that names a path the workspace must not use is refused with SystemExit by the script that validates it.
WS = Path("ws")
EXIT = "builtins.SystemExit"
QUESTIONS = "question_status.questions_directory(project_root, config)"
SOURCE_PATHS = "normalize.source_paths(config)"
for slug, root, config, value in (
        ("default", WS, {}, "q1"), ("slug-is-stripped", WS, {}, " q1 \n"), ("slug-keeps-its-dots-inside", WS, {}, "a.b"),
        ("slug-ending-in-the-suffix", WS, {}, "q1.md"), ("slug-non-ascii", WS, {}, "caf\u00e9"), ("slug-with-a-colon", WS, {}, "a:b"),
        ("slug-with-spaces-inside", WS, {}, "a b"), ("root-is-absolute", Path("/ws"), {}, "q1"), ("root-is-empty", Path(""), {}, "q1"),
        ("root-has-several-parts", Path("a/b"), {}, "q1"),
        ("wiki-root-set", WS, {"wiki": {"root": "docs/w"}}, "q1"), ("wiki-root-padded", WS, {"wiki": {"root": "  w  "}}, "q1"),
        ("wiki-root-with-a-backslash", WS, {"wiki": {"root": "docs\\w"}}, "q1"), ("wiki-root-with-a-trailing-slash", WS, {"wiki": {"root": "w/"}}, "q1"),
        ("wiki-root-with-a-dot", WS, {"wiki": {"root": "./w"}}, "q1"), ("wiki-root-is-one-dot", WS, {"wiki": {"root": "."}}, "q1"),
        ("wiki-without-a-root", WS, {"wiki": {}}, "q1"), ("wiki-root-is-not-text", WS, {"wiki": {"root": 5}}, "q1"),
        ("wiki-root-is-none", WS, {"wiki": {"root": None}}, "q1"), ("wiki-is-none", WS, {"wiki": None}, "q1"),
        ("wiki-is-text", WS, {"wiki": "docs"}, "q1"), ("wiki-is-a-list", WS, {"wiki": [{"root": "docs"}]}, "q1"),
        ("other-keys-are-not-read", WS, {"sources": {"normalized_dir": "x"}, "other": 1}, "q1")):
    CASES.value("question_path", slug, args=[root, config, value])
CASES.value("question_path", "by-keyword", kwargs={"project_root": WS, "config": {}, "slug": "q1"})
for slug, value, guard in (("empty-slug", "", "not clean_slug"), ("blank-slug", " \t ", "not clean_slug"), ("slug-with-a-slash", "a/b", '"/" in clean_slug'),
                           ("slug-with-a-backslash", "a\\b", r'"\\" in clean_slug'), ("hidden-slug", ".q", 'clean_slug.startswith(".")')):
    CASES.refusal("question_path", f"invalid-{slug}", args=[WS, {}, value], raises="stem.VerifyQuotesError",
                  message=f"invalid question slug: {value}", guard=guard)
CASES.refusal("question_path", "slug-is-none", args=[WS, {}, None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'strip'", guard="slug.strip()")
for slug, wiki_root, message in (
        ("empty", "", "research.yml wiki.root must be a non-empty workspace-relative path"),
        ("blank", "  ", "research.yml wiki.root must be a non-empty workspace-relative path"),
        ("url", "https://example.com/w", "research.yml wiki.root must be a workspace-relative path, not a URL: https://example.com/w"),
        ("scheme", "file:w", "research.yml wiki.root must be a workspace-relative path, not a URL: file:w"),
        ("drive", "c:\\w", "research.yml wiki.root must be a workspace-relative path, not a URL: c:\\w"),
        ("absolute", "/w", "research.yml wiki.root must be a workspace-relative path, not an absolute path: /w"),
        ("backslash-absolute", "\\w", "research.yml wiki.root must be a workspace-relative path, not an absolute path: \\w"),
        ("parent", "../w", "research.yml wiki.root must be a workspace-relative path without '..': ../w"),
        ("parent-inside", "a/../w", "research.yml wiki.root must be a workspace-relative path without '..': a/../w")):
    CASES.refusal("question_path", f"wiki-root-{slug}", args=[WS, {"wiki": {"root": wiki_root}}, "q1"], raises=EXIT, message=message,
                  guard=QUESTIONS)
CASES.refusal("question_path", "config-is-none", args=[WS, None, "q1"], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=QUESTIONS)
CASES.refusal("question_path", "config-is-a-list", args=[WS, [], "q1"], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard=QUESTIONS)
CASES.refusal("question_path", "project-root-is-text", args=["ws", {}, "q1"], raises="builtins.TypeError",
              message="unsupported operand type(s) for /: 'str' and 'str'", guard=QUESTIONS)
CASES.refusal("question_path", "slug-is-checked-before-the-configuration", args=[WS, {"wiki": {"root": ""}}, ""],
              raises="stem.VerifyQuotesError", message="invalid question slug: ", guard="not clean_slug")

for slug, config in (
        ("default", {}), ("sources-without-the-directory", {"sources": {}}), ("sources-is-none", {"sources": None}),
        ("sources-is-empty-text", {"sources": ""}), ("sources-is-zero", {"sources": 0}),
        ("directory-set", {"sources": {"normalized_dir": "sources/n"}}), ("directory-is-sources-itself", {"sources": {"normalized_dir": "sources"}}),
        ("directory-with-a-trailing-slash", {"sources": {"normalized_dir": "sources/n/"}}),
        ("directory-with-several-trailing-slashes", {"sources": {"normalized_dir": "sources/n//"}}),
        ("directory-with-a-backslash", {"sources": {"normalized_dir": "sources\\n"}}),
        ("directory-padded", {"sources": {"normalized_dir": "  sources/n  "}}), ("directory-with-a-dot", {"sources": {"normalized_dir": "sources/./n"}}),
        ("directory-nested", {"sources": {"normalized_dir": "sources/a/b/c"}}),
        ("manifest-set", {"sources": {"manifest_path": "sources/m.jsonl"}}),
        ("manifest-outside-the-sources", {"sources": {"manifest_path": "manifest.jsonl"}}),
        ("other-keys-are-not-read", {"wiki": {"root": "x"}, "other": 1})):
    CASES.value("normalized_root", slug, args=[WS, config])
for root_slug, root in (("absolute", Path("/ws")), ("empty", Path("")), ("several-parts", Path("a/b"))):
    CASES.value("normalized_root", f"project-root-is-{root_slug}", args=[root, {}])
CASES.value("normalized_root", "by-keyword", kwargs={"project_root": WS, "config": {"sources": {"normalized_dir": "sources/k"}}})
for slug, config, message in (
        ("sources-is-text", {"sources": "sources"}, "research.yml sources must be a mapping"),
        ("sources-is-a-list", {"sources": ["sources"]}, "research.yml sources must be a mapping"),
        ("sources-is-a-number", {"sources": 5}, "research.yml sources must be a mapping"),
        ("directory-outside-the-sources", {"sources": {"normalized_dir": "elsewhere"}},
         "research.yml sources.normalized_dir must be under the generated sources/ directory: elsewhere"),
        ("directory-is-a-prefix-of-sources", {"sources": {"normalized_dir": "sourcesx/n"}},
         "research.yml sources.normalized_dir must be under the generated sources/ directory: sourcesx/n"),
        ("directory-is-under-another-folder", {"sources": {"normalized_dir": "docs/sources/n"}},
         "research.yml sources.normalized_dir must be under the generated sources/ directory: docs/sources/n"),
        ("directory-is-empty", {"sources": {"normalized_dir": ""}}, "research.yml sources.normalized_dir must be a non-empty workspace-relative path"),
        ("directory-is-not-text", {"sources": {"normalized_dir": 5}}, "research.yml sources.normalized_dir must be a non-empty workspace-relative path"),
        ("directory-is-none", {"sources": {"normalized_dir": None}}, "research.yml sources.normalized_dir must be a non-empty workspace-relative path"),
        ("directory-is-absolute", {"sources": {"normalized_dir": "/sources/n"}},
         "research.yml sources.normalized_dir must be a workspace-relative path, not an absolute path: /sources/n"),
        ("directory-is-a-url", {"sources": {"normalized_dir": "https://x/sources"}},
         "research.yml sources.normalized_dir must be a workspace-relative path, not a URL: https://x/sources"),
        ("directory-leaves-the-workspace", {"sources": {"normalized_dir": "sources/../x"}},
         "research.yml sources.normalized_dir must be a workspace-relative path without '..': sources/../x"),
        ("manifest-is-empty", {"sources": {"manifest_path": " "}}, "research.yml sources.manifest_path must be a non-empty workspace-relative path"),
        ("manifest-is-absolute", {"sources": {"manifest_path": "/m.jsonl"}},
         "research.yml sources.manifest_path must be a workspace-relative path, not an absolute path: /m.jsonl"),
        ("manifest-leaves-the-workspace", {"sources": {"manifest_path": "../m.jsonl"}},
         "research.yml sources.manifest_path must be a workspace-relative path without '..': ../m.jsonl")):
    CASES.refusal("normalized_root", slug, args=[WS, config], raises=EXIT, message=message, guard=SOURCE_PATHS)
CASES.refusal("normalized_root", "config-is-none", args=[WS, None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=SOURCE_PATHS)
CASES.refusal("normalized_root", "config-is-a-list", args=[WS, []], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard=SOURCE_PATHS)
CASES.refusal("normalized_root", "project-root-is-text", args=["ws", {}], raises="builtins.TypeError",
              message="unsupported operand type(s) for /: 'str' and 'str'", guard="project_root / normalized_rel")

IDS = (("plain", "abc"), ("manifest-id", "data:keepa-b0abc123"), ("upper-is-lowered", "Data:Keepa-B0ABC123"), ("with-a-slash", "a/b"),
       ("with-spaces", "a b  c"), ("non-ascii", "caf\u00e9"), ("empty-is-source", ""))
for target in ("normalized_record_path", "structured_view_path"):
    ROOT_CALL = ("normalized_root(project_root, config)", 2 if target == "structured_view_path" else 1)
    for slug, value in IDS:
        CASES.value(target, f"id-{slug}", args=[WS, {}, value])
    CASES.value(target, "directory-set", args=[WS, {"sources": {"normalized_dir": "sources/n"}}, "a:b"])
    CASES.value(target, "directory-with-a-trailing-slash", args=[WS, {"sources": {"normalized_dir": "sources/n/"}}, "a:b"])
    CASES.value(target, "directory-is-sources-itself", args=[WS, {"sources": {"normalized_dir": "sources"}}, "a"])
    CASES.value(target, "project-root-is-absolute", args=[Path("/ws"), {}, "a"])
    CASES.value(target, "by-keyword", kwargs={"project_root": WS, "config": {}, "source_id": "a"})
    CASES.refusal(target, "directory-outside-the-sources", args=[WS, {"sources": {"normalized_dir": "elsewhere"}}, "a"], raises=EXIT,
                  message="research.yml sources.normalized_dir must be under the generated sources/ directory: elsewhere",
                  guard=ROOT_CALL)
    CASES.refusal(target, "sources-is-text", args=[WS, {"sources": "x"}, "a"], raises=EXIT, message="research.yml sources must be a mapping",
                  guard=ROOT_CALL)
    CASES.refusal(target, "config-is-none", args=[WS, None, "a"], raises="builtins.AttributeError",
                  message="'NoneType' object has no attribute 'get'",
                  guard=ROOT_CALL)
    CASES.refusal(target, "id-is-none", args=[WS, {}, None], raises="builtins.AttributeError",
                  message="'NoneType' object has no attribute 'lower'",
                  guard="_structured_view.sidecar_path(root, source_id)" if target == "structured_view_path" else "normalize.safe_source_id(source_id)")
    CASES.refusal(target, "id-is-a-number", args=[WS, {}, 5], raises="builtins.AttributeError",
                  message="'int' object has no attribute 'lower'",
                  guard="_structured_view.sidecar_path(root, source_id)" if target == "structured_view_path" else "normalize.safe_source_id(source_id)")
    CASES.refusal(target, "project-root-is-text", args=["ws", {}, "a"], raises="builtins.TypeError",
                  message="unsupported operand type(s) for /: 'str' and 'str'", guard="project_root / normalized_rel")

# ----------------------------------------------------------------------------- split_page
FM = "---\ntitle: A Study\nyear: 2020\n---\nBody text.\n"
for slug, text in (
        ("empty", ""), ("body-only", "Just a body.\nSecond line."), ("single-line-body", "one"), ("blank-first-line", "\n---\na: 1\n---\nbody"),
        ("opening-only", "---"), ("opening-only-with-newline", "---\n"), ("opening-and-yaml-but-no-closing", "---\na: 1\nbody"),
        ("opening-with-blanks", "  ---  \na: 1\n---\nbody"), ("opening-with-tab", "\t---\t\na: 1\n---\nbody"),
        ("opening-is-four-dashes", "----\na: 1\n---\nbody"), ("opening-has-text", "--- x\na: 1\n---\nbody"),
        ("opening-is-two-dashes", "--\na: 1\n---\nbody"), ("document-start-with-comment", "--- # c\na: 1\n---\nbody"),
        ("standard", FM), ("no-trailing-newline", "---\na: 1\n---\nbody"), ("empty-body", "---\na: 1\n---"),
        ("empty-body-with-newline", "---\na: 1\n---\n"), ("empty-frontmatter", "---\n---\nbody"), ("blank-frontmatter", "---\n\n\n---\nbody"),
        ("comment-frontmatter", "---\n# only a comment\n---\nbody"), ("body-with-more-rules", "---\na: 1\n---\nbody\n---\nmore\n---\n"),
        ("closing-with-blanks", "---\na: 1\n  ---  \nbody"), ("closing-with-tab", "---\na: 1\n---\t\nbody"),
        ("document-end-marker-is-not-a-closing", "---\na: 1\n...\nbody"),
        ("first-closing-wins", "---\na: 1\n---\nb: 2\n---\nbody"),
        ("body-keeps-blank-lines", "---\na: 1\n---\n\n\nbody\n\n"), ("body-trailing-newlines-are-dropped-once", "---\na: 1\n---\nbody\n\n\n"),
        ("crlf-lines", "---\r\na: 1\r\n---\r\nbody\r\nmore\r\n"), ("cr-only-lines", "---\ra: 1\r---\rbody\rmore"),
        ("mixed-line-ends", "---\r\na: 1\n---\rbody\r\nmore\nend"), ("crlf-without-frontmatter-is-untouched", "no\r\nfront\r\nmatter"),
        ("tab-after-a-comment-marker", "---\na: 1 #\tnote\n---\nbody"),
        ("scalar-frontmatter", "---\njust text\n---\nbody"), ("list-frontmatter", "---\n- a\n- b\n---\nbody"),
        ("number-frontmatter", "---\n42\n---\nbody"), ("null-frontmatter", "---\nnull\n---\nbody"), ("tilde-frontmatter", "---\n~\n---\nbody"),
        ("string-frontmatter-is-not-a-mapping", "---\n'a: 1'\n---\nbody"), ("true-frontmatter", "---\ntrue\n---\nbody"),
        ("nested", "---\nouter:\n  inner:\n    - 1\n    - two\n  flag: true\n---\nbody"),
        ("types", "---\nint: 1\nfloat: 1.5\nbool: false\nnone: null\nstr: text\nquoted: '1'\nlist: [1, 2]\nmap: {a: b}\n---\nbody"),
        ("special-floats", "---\nnan: .nan\ninf: .inf\nneg: -.inf\nzero: -0.0\n---\nbody"),
        ("large-int", "---\nbig: 123456789012345678901234567890\n---\nbody"), ("octal-and-hex", "---\no: 0o17\nh: 0x1F\nb: 0b11\n---\nbody"),
        ("yaml-1-1-booleans", "---\na: yes\nb: no\nc: on\nd: off\n---\nbody"), ("date", "---\nwhen: 2020-01-31\n---\nbody"),
        ("datetime", "---\nwhen: 2020-01-31 12:30:45\n---\nbody"), ("binary", "---\nblob: !!binary aGk=\n---\nbody"),
        ("set", "---\ns: !!set {a, b}\n---\nbody"), ("omap-is-a-list", "---\no: !!omap [a: 1, b: 2]\n---\nbody"),
        ("anchors-and-aliases", "---\nbase: &b {x: 1}\nuse: *b\n---\nbody"), ("merge-key", "---\nbase: &b {x: 1}\nuse:\n  <<: *b\n  y: 2\n---\nbody"),
        ("multiline-string", "---\ntext: |\n  one\n  two\nfolded: >\n  a\n  b\n---\nbody"),
        ("duplicate-keys-last-wins", "---\na: 1\na: 2\n---\nbody"), ("non-string-keys", "---\n1: a\ntrue: b\n2.5: c\n---\nbody"),
        ("non-ascii", "---\ntitle: Caf\u00e9 \u65e5\u672c\nemoji: \U0001f600\n---\nbody \u00e9"),
        ("unicode-escapes", '---\nt: "caf\\u00e9 \\U0001f600"\n---\nbody'),
        ("keys-keep-order", "---\nz: 1\na: 2\nm: 3\n---\nbody"),
        ("line-separator-ends-a-line", "---\na: 1\u2028---\nbody"), ("line-separator-inside-the-body", "---\na: 1\n---\nx\u2028y\u2029z"),
        ("next-line-ends-a-line", "---\na: 1\x85---\nbody"), ("vertical-tab-ends-a-line", "---\na: 1\x0b---\nbody"),
        ("form-feed-ends-a-line", "---\na: 1\n---\x0cbody"), ("file-separator-ends-a-line", "---\na: 1\n---\x1cbody"),
        ("nbsp-first-line-is-stripped", "\u00a0---\na: 1\n---\nbody"), ("zero-width-space-first-line-is-not", "\u200b---\na: 1\n---\nbody"),
        ("bom-first-line-is-not-stripped", "\ufeff---\na: 1\n---\nbody"),
        ("lone-surrogate-in-the-body", "---\na: 1\n---\nbody \ud800"), ("lone-surrogate-without-frontmatter", "\ud800"),
        ("long-body", "---\na: 1\n---\n" + "line\n" * 300), ("long-frontmatter", "---\n" + "".join(f"k{n}: {n}\n" for n in range(100)) + "---\nbody"),
        ("long-line", "---\nt: " + "x" * 600 + "\n---\nbody")):
    CASES.value("split_page", slug, args=[text])
CASES.value("split_page", "keyword-argument", kwargs={"text": FM})
YAML_ERROR = "raise VerifyQuotesError(\"PAGE_INVALID\", f\"Invalid frontmatter YAML: {exc}\") from exc"
SAFE_LOAD = 'safe_load_current("\\n".join(lines[1:closing]))'
CASES.refusal("split_page", "text-none", args=[None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'splitlines'", guard="text.splitlines()")
CASES.refusal("split_page", "text-int", args=[5], raises="builtins.AttributeError",
              message="'int' object has no attribute 'splitlines'", guard="text.splitlines()")
CASES.refusal("split_page", "text-list", args=[["---", "a: 1", "---"]], raises="builtins.AttributeError",
              message="'list' object has no attribute 'splitlines'", guard="text.splitlines()")
CASES.value("split_page", "text-bytes-are-split-as-bytes-and-never-equal-the-rule", args=[b"---\na: 1\n---\nbody"])
CASES.value("split_page", "text-bytes-without-frontmatter", args=[b"body"])
# Invalid YAML is a refusal with the parser's text; the message is worded by the YAML library and frozen as it is.
PREFIX = "Invalid frontmatter YAML: "
for slug, text, message in (
        ("unclosed-flow-sequence", "---\na: [1, 2\n---\nbody",
         PREFIX + 'while parsing a flow sequence\n  in "<unicode string>", line 1, column 4:\n    a: [1, 2\n       ^\n'
                  "expected ',' or ']', but got '<stream end>'\n"
                  '  in "<unicode string>", line 1, column 9:\n    a: [1, 2\n            ^'),
        ("bad-indentation", "---\na: 1\n b: 2\n---\nbody",
         PREFIX + 'mapping values are not allowed here\n  in "<unicode string>", line 2, column 3:\n     b: 2\n      ^'),
        ("nested-mapping-value", "---\na: b: c\n---\nbody",
         PREFIX + 'mapping values are not allowed here\n  in "<unicode string>", line 1, column 5:\n    a: b: c\n        ^'),
        ("tab-as-indentation", "---\na:\n\t- b\n---\nbody",
         PREFIX + "while scanning for the next token\nfound character '\\t' that cannot start any token\n"
                  '  in "<unicode string>", line 2, column 1:\n    \t- b\n    ^'),
        ("python-tag", "---\na: !!python/object:os.system x\n---\nbody",
         PREFIX + "could not determine a constructor for the tag 'tag:yaml.org,2002:python/object:os.system'\n"
                  '  in "<unicode string>", line 1, column 4:\n    a: !!python/object:os.system x\n       ^'),
        ("unknown-tag", "---\na: !foo bar\n---\nbody",
         PREFIX + "could not determine a constructor for the tag '!foo'\n"
                  '  in "<unicode string>", line 1, column 4:\n    a: !foo bar\n       ^'),
        ("undefined-alias", "---\na: *x\n---\nbody",
         PREFIX + "found undefined alias 'x'\n  in \"<unicode string>\", line 1, column 4:\n    a: *x\n       ^"),
        ("unterminated-quote", "---\na: 'x\n---\nbody",
         PREFIX + 'while scanning a quoted scalar\n  in "<unicode string>", line 1, column 4:\n    a: \'x\n       ^\n'
                  'found unexpected end of stream\n  in "<unicode string>", line 1, column 6:\n    a: \'x\n         ^'),
        ("block-mapping-ends-in-a-colon", "---\n: : :\n---\nbody",
         PREFIX + 'while parsing a block mapping\nexpected <block end>, but found \':\'\n'
                  '  in "<unicode string>", line 1, column 1:\n    : : :\n    ^'),
        ("incompatible-version", "---\n%YAML 9.9\na: 1\n---\nbody",
         PREFIX + 'found incompatible YAML document (version 1.* is required)\n'
                  '  in "<unicode string>", line 1, column 1:\n    %YAML 9.9\n    ^'),
        ("control-character", "---\na: \x00\n---\nbody",
         PREFIX + 'unacceptable character #x0000: special characters are not allowed\n  in "<unicode string>", position 3'),
        ("four-dashes-are-not-a-closing", "---\na: 1\n----\nbody\n---\nend",
         PREFIX + 'while scanning a simple key\n  in "<unicode string>", line 2, column 1:\n    ----\n    ^\n'
                  "could not find expected ':'\n"
                  '  in "<unicode string>", line 3, column 1:\n    body\n    ^'),
        ("tab-after-a-colon", "---\na:\tb\n---\nbody",
         PREFIX + "while scanning for the next token\nfound character '\\t' that cannot start any token\n"
                  '  in "<unicode string>", line 1, column 3:\n    a:\tb\n      ^'),
        ("version-directive-without-a-document", "---\n%YAML 1.1\n---\nbody",
         PREFIX + "expected '<document start>', but found '<stream end>'\n"
                  '  in "<unicode string>", line 1, column 10:\n    %YAML 1.1\n             ^'),
        ("unhashable-key", "---\n1: a\ntrue: b\n? [x]\n: c\n---\nbody",
         PREFIX + 'while constructing a mapping\n  in "<unicode string>", line 1, column 1:\n    1: a\n    ^\n'
                  'found unhashable key\n  in "<unicode string>", line 3, column 3:\n    ? [x]\n      ^')):
    CASES.refusal("split_page", f"invalid-yaml-{slug}", args=[text], raises="stem.VerifyQuotesError", message=message,
                  guard=SAFE_LOAD)
# Errors that are not YAML errors escape unchanged: the library's own wording.
CASES.refusal("split_page", "impossible-date-escapes", args=["---\nd: 2020-13-45\n---\nbody"], raises="builtins.ValueError",
              message="month must be in 1..12, not 13", guard=SAFE_LOAD)
CASES.refusal("split_page", "impossible-day-escapes", args=["---\nd: 2020-02-31\n---\nbody"], raises="builtins.ValueError",
              message="day 31 must be in range 1..29 for month 2 in year 2020", guard=SAFE_LOAD)
CASES.refusal("split_page", "bad-int-tag-escapes", args=["---\na: !!int abc\n---\nbody"], raises="builtins.ValueError",
              message="invalid literal for int() with base 10: 'abc'", guard=SAFE_LOAD)
CASES.refusal("split_page", "lone-surrogate-in-the-frontmatter-escapes", args=["---\na: \ud800\n---\nbody"],
              raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\ud800' in position 3: surrogates not allowed", guard=SAFE_LOAD)

# ----------------------------------------------------------------------------- anchor_entry_fields
ANCHOR = {"pointer": "/supplier_quote/price", "expected": "23.99 EUR"}
GROUNDING_MESSAGE = "Question q1 grounding[0] "
CASES.value("anchor_entry_fields", "plain", args=[{"anchor": ANCHOR}, "q1", 0])
CASES.value("anchor_entry_fields", "other-keys-of-the-item-are-ignored", args=[{"anchor": ANCHOR, "claim": "c", "source_id": "s", "x": 1}, "q1", 0])
CASES.value("anchor_entry_fields", "location-hint-null-is-absent", args=[{"anchor": ANCHOR, "location_hint": None}, "q1", 0])
CASES.value("anchor_entry_fields", "slug-and-index-are-not-used-on-success", args=[{"anchor": ANCHOR}, None, None])
CASES.value("anchor_entry_fields", "pointer-is-stored-as-written", args=[{"anchor": {"pointer": "  /a b  ", "expected": "x"}}, "q1", 0])
CASES.value("anchor_entry_fields", "pointer-with-trailing-space-token", args=[{"anchor": {"pointer": "/a/ ", "expected": "x"}}, "q1", 0])
CASES.value("anchor_entry_fields", "pointer-without-leading-slash", args=[{"anchor": {"pointer": "a/b", "expected": "x"}}, "q1", 0])
CASES.value("anchor_entry_fields", "pointer-escapes", args=[{"anchor": {"pointer": "/a~1b/~0c", "expected": "x"}}, "q1", 0])
CASES.value("anchor_entry_fields", "pointer-non-ascii", args=[{"anchor": {"pointer": "/caf\u00e9/\u65e5\u672c", "expected": "x"}}, "q1", 0])
CASES.value("anchor_entry_fields", "pointer-line-break-inside", args=[{"anchor": {"pointer": "/a\r\nb", "expected": "x"}}, "q1", 0])
CASES.value("anchor_entry_fields", "pointer-nbsp-only-is-blank", args=[{"anchor": {"pointer": "/\u00a0", "expected": "x"}}, "q1", 0])
CASES.value("anchor_entry_fields", "pointer-lone-surrogate", args=[{"anchor": {"pointer": "/\ud800", "expected": "x"}}, "q1", 0])
CASES.value("anchor_entry_fields", "pointer-zero-width-space-is-not-blank", args=[{"anchor": {"pointer": "\u200b", "expected": "x"}}, "q1", 0])
CASES.value("anchor_entry_fields", "pointer-long", args=[{"anchor": {"pointer": "/" + "k/" * 300, "expected": "x"}}, "q1", 0])
CASES.value("anchor_entry_fields", "keys-in-either-order", args=[{"anchor": {"expected": "x", "pointer": "/p"}}, "q1", 0])
for slug, expected in (("string", "23.99 EUR"), ("empty-string", ""), ("blank-string", "  "), ("string-looks-like-a-number", "23.990"),
                       ("string-with-line-break", "a\r\nb"), ("string-non-ascii", "caf\u00e9"), ("string-lone-surrogate", "\ud800"),
                       ("string-long", "x" * 500), ("float", 23.99), ("float-integral", 1.0), ("float-negative-zero", -0.0),
                       ("float-large", 1e22), ("float-small", 1e-7), ("float-tenth", 0.1), ("float-nan", float("nan")),
                       ("float-infinity", float("inf")), ("float-negative-infinity", float("-inf")), ("int", 3), ("int-zero", 0),
                       ("int-negative", -7), ("int-large", 10**30), ("int-at-the-text-digit-limit", 10**4299), ("bool-true", True),
                       ("bool-false", False)):
    CASES.value("anchor_entry_fields", f"expected-{slug}", args=[{"anchor": {"pointer": "/p", "expected": expected}}, "q1", 0])
CASES.refusal("anchor_entry_fields", "expected-int-over-the-text-digit-limit",
              args=[{"anchor": {"pointer": "/p", "expected": 10**4300}}, "q1", 0], raises="builtins.ValueError",
              message="Exceeds the limit (4300 digits) for integer string conversion; use sys.set_int_max_str_digits() "
                      "to increase the limit", guard="_structured_view.canonical_scalar(expected)")
ANCHOR_NOT_MAPPING = GROUNDING_MESSAGE + "anchor must be a mapping of pointer and expected, not a {}."
for slug, anchor, kind in (("missing", None, "NoneType"), ("string", "pointer", "str"), ("empty-string", "", "str"), ("list", [ANCHOR], "list"),
                           ("int", 5, "int"), ("bool", True, "bool"), ("float", 1.5, "float"), ("tuple", ("a",), "tuple")):
    CASES.refusal("anchor_entry_fields", f"anchor-is-{slug}", args=[{"anchor": anchor}, "q1", 0], raises="stem.VerifyQuotesError",
                  message=ANCHOR_NOT_MAPPING.format(kind), guard="not isinstance(anchor, dict)")
CASES.refusal("anchor_entry_fields", "anchor-key-absent", args=[{}, "q1", 0], raises="stem.VerifyQuotesError",
              message=ANCHOR_NOT_MAPPING.format("NoneType"), guard="not isinstance(anchor, dict)")
CASES.refusal("anchor_entry_fields", "anchor-error-names-slug-and-index", args=[{"anchor": None}, "caf\u00e9 q", 12],
              raises="stem.VerifyQuotesError",
              message="Question caf\u00e9 q grounding[12] anchor must be a mapping of pointer and expected, not a NoneType.",
              guard="not isinstance(anchor, dict)")
CASES.refusal("anchor_entry_fields", "anchor-error-with-slug-that-has-a-line-break", args=[{"anchor": 1}, "a\r\nb", 0],
              raises="stem.VerifyQuotesError",
              message="Question a\r\nb grounding[0] anchor must be a mapping of pointer and expected, not a int.",
              guard="not isinstance(anchor, dict)")
LOCATION = GROUNDING_MESSAGE + ("cannot carry location_hint beside anchor; a location_hint locates a quote in the record body.")
for slug, hint in (("text", "page 2"), ("empty", ""), ("blank", "   "), ("int", 5), ("false", False), ("list", [])):
    CASES.refusal("anchor_entry_fields", f"location-hint-{slug}-beside-anchor", args=[{"anchor": ANCHOR, "location_hint": hint}, "q1", 0],
                  raises="stem.VerifyQuotesError", message=LOCATION, guard='item.get("location_hint") is not None')
CASES.refusal("anchor_entry_fields", "location-hint-is-checked-before-the-anchor-keys",
              args=[{"anchor": {"pointer": "/p", "expected": "x", "extra": 1}, "location_hint": "p"}, "q1", 0],
              raises="stem.VerifyQuotesError", message=LOCATION, guard='item.get("location_hint") is not None')
CASES.refusal("anchor_entry_fields", "anchor-is-checked-before-location-hint", args=[{"anchor": "x", "location_hint": "p"}, "q1", 0],
              raises="stem.VerifyQuotesError", message=ANCHOR_NOT_MAPPING.format("str"), guard="not isinstance(anchor, dict)")
for slug, anchor, keys in (("one", {**ANCHOR, "extra": 1}, "extra"), ("two-sorted", {**ANCHOR, "zeta": 1, "alpha": 2}, "alpha, zeta"),
                           ("case-differs", {"Pointer": "/p", "expected": "x"}, "Pointer"),
                           ("only-unknown", {"path": "/p"}, "path"), ("empty-key", {**ANCHOR, "": 1}, ""),
                           ("non-ascii-key", {**ANCHOR, "\u00e9": 1}, "\u00e9"), ("non-text-key", {**ANCHOR, 1: "x"}, "1"),
                           ("mixed-text-and-number-keys-sort-as-text", {**ANCHOR, 10: "x", 9: "y", "a": 1}, "10, 9, a"),
                           ("none-key", {**ANCHOR, None: 1}, "None"), ("true-key", {**ANCHOR, True: 1}, "True"),
                           ("value-null-still-counts", {**ANCHOR, "extra": None}, "extra"),
                           ("lone-surrogate-key", {**ANCHOR, "\ud800": 1}, "\ud800")):
    CASES.refusal("anchor_entry_fields", f"unsupported-keys-{slug}", args=[{"anchor": anchor}, "q1", 3], raises="stem.VerifyQuotesError",
                  message=f"Question q1 grounding[3] anchor has unsupported key(s): {keys}.", guard=("unknown", 2))
CASES.refusal("anchor_entry_fields", "unsupported-keys-are-checked-before-the-pointer", args=[{"anchor": {"x": 1}}, "q1", 0],
              raises="stem.VerifyQuotesError", message=GROUNDING_MESSAGE + "anchor has unsupported key(s): x.", guard=("unknown", 2))
POINTER = GROUNDING_MESSAGE + "anchor is missing a non-empty pointer."
for slug, anchor, guard in (("missing", {"expected": "x"}, "not isinstance(pointer, str)"), ("none", {"pointer": None, "expected": "x"}, "not isinstance(pointer, str)"),
                            ("int", {"pointer": 5, "expected": "x"}, "not isinstance(pointer, str)"),
                            ("list", {"pointer": ["a"], "expected": "x"}, "not isinstance(pointer, str)"),
                            ("bytes", {"pointer": b"/a", "expected": "x"}, "not isinstance(pointer, str)"),
                            ("bool", {"pointer": True, "expected": "x"}, "not isinstance(pointer, str)"),
                            ("empty-anchor", {}, "not isinstance(pointer, str)"),
                            ("empty", {"pointer": "", "expected": "x"}, "not pointer.strip()"),
                            ("spaces", {"pointer": "   ", "expected": "x"}, "not pointer.strip()"),
                            ("line-breaks", {"pointer": "\r\n\t", "expected": "x"}, "not pointer.strip()"),
                            ("nbsp", {"pointer": "\u00a0", "expected": "x"}, "not pointer.strip()"),
                            ("ideographic-space", {"pointer": "\u3000", "expected": "x"}, "not pointer.strip()"),
                            ("next-line", {"pointer": "\x85", "expected": "x"}, "not pointer.strip()"),
                            ("is-checked-before-expected", {"pointer": "", "expected": None}, "not pointer.strip()")):
    CASES.refusal("anchor_entry_fields", f"pointer-{slug}", args=[{"anchor": anchor}, "q1", 0], raises="stem.VerifyQuotesError",
                  message=POINTER, guard=guard)
EXPECTED = GROUNDING_MESSAGE + "anchor.expected must be a string, number, or boolean naming the value the cited field holds."
CASES.refusal("anchor_entry_fields", "expected-missing", args=[{"anchor": {"pointer": "/p"}}, "q1", 0], raises="stem.VerifyQuotesError",
              message=EXPECTED, guard="expected is None", backstop="not isinstance(expected, (str, int, float, bool))")
CASES.refusal("anchor_entry_fields", "expected-null", args=[{"anchor": {"pointer": "/p", "expected": None}}, "q1", 0],
              raises="stem.VerifyQuotesError", message=EXPECTED, guard="expected is None",
              backstop="not isinstance(expected, (str, int, float, bool))")
for slug, expected in (("list", ["x"]), ("empty-list", []), ("dict", {"a": 1}), ("tuple", ("x",)), ("bytes", b"x"),
                       ("decimal", Decimal("1.5")), ("set", {1}), ("bytearray", bytearray(b"x"))):
    CASES.refusal("anchor_entry_fields", f"expected-{slug}", args=[{"anchor": {"pointer": "/p", "expected": expected}}, "q1", 0],
                  raises="stem.VerifyQuotesError", message=EXPECTED, guard="not isinstance(expected, (str, int, float, bool))")
for slug, item, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "anchor", "str"), ("int", 5, "int")):
    CASES.refusal("anchor_entry_fields", f"item-is-{slug}", args=[item, "q1", 0], raises="builtins.AttributeError",
                  message=f"'{kind}' object has no attribute 'get'", guard=('item.get("anchor")', 1))
CASES.unreached(("raise _grounding_invalid(", 6), "unreachable: the scalar check above admits only a string, int, float or bool, "
                "and canonical_scalar answers every one of those with text, so it never returns None here")

# ----------------------------------------------------------------------------- quote_entry_fields
CASES.value("quote_entry_fields", "quote-only", args=[{"quote": "the text"}, "q1", 0])
CASES.value("quote_entry_fields", "quote-is-stripped", args=[{"quote": "  the text \r\n"}, "q1", 0])
CASES.value("quote_entry_fields", "quote-keeps-inner-white-space", args=[{"quote": "a  b\n c"}, "q1", 0])
CASES.value("quote_entry_fields", "quote-nbsp-padding-is-stripped", args=[{"quote": "\u00a0x\u3000"}, "q1", 0])
CASES.value("quote_entry_fields", "quote-zero-width-space-is-kept", args=[{"quote": "\u200bx\u200b"}, "q1", 0])
CASES.value("quote_entry_fields", "quote-non-ascii-and-surrogate", args=[{"quote": "caf\u00e9 \ud800"}, "q1", 0])
CASES.value("quote_entry_fields", "quote-long", args=[{"quote": "x" * 600}, "q1", 0])
CASES.value("quote_entry_fields", "with-location-hint", args=[{"quote": "q", "location_hint": "page 2"}, "q1", 0])
CASES.value("quote_entry_fields", "location-hint-is-stripped", args=[{"quote": "q", "location_hint": "  Methods \n"}, "q1", 0])
CASES.value("quote_entry_fields", "location-hint-null-is-absent", args=[{"quote": "q", "location_hint": None}, "q1", 0])
for slug, hint in (("empty", ""), ("spaces", "   "), ("line-feed", "\n"), ("nbsp", "\u00a0"), ("ideographic-space", "\u3000")):
    CASES.value("quote_entry_fields", f"location-hint-{slug}-is-absent", args=[{"quote": "q", "location_hint": hint}, "q1", 0])
CASES.value("quote_entry_fields", "location-hint-zero-width-space-is-kept", args=[{"quote": "q", "location_hint": "\u200b"}, "q1", 0])
CASES.value("quote_entry_fields", "fields-are-in-order", args=[{"location_hint": "h", "quote": "q", "anchor": None, "claim": "c"}, "q1", 0])
CASES.value("quote_entry_fields", "slug-and-index-are-not-used-on-success", args=[{"quote": "q"}, None, None])
CASES.value("quote_entry_fields", "anchor-is-ignored", args=[{"quote": "q", "anchor": {"pointer": "/p"}}, "q1", 0])
QUOTE_MISSING = "Question q1 grounding[0] is missing non-empty quote."
for slug, item, guard in (("missing", {}, "not isinstance(quote, str)"), ("none", {"quote": None}, "not isinstance(quote, str)"),
                          ("int", {"quote": 5}, "not isinstance(quote, str)"), ("bool", {"quote": True}, "not isinstance(quote, str)"),
                          ("list", {"quote": ["a"]}, "not isinstance(quote, str)"), ("bytes", {"quote": b"a"}, "not isinstance(quote, str)"),
                          ("dict", {"quote": {"a": 1}}, "not isinstance(quote, str)"),
                          ("empty", {"quote": ""}, "not quote.strip()"), ("spaces", {"quote": "   "}, "not quote.strip()"),
                          ("line-breaks", {"quote": "\r\n\t"}, "not quote.strip()"), ("nbsp", {"quote": "\u00a0"}, "not quote.strip()"),
                          ("form-feed", {"quote": "\x0c"}, "not quote.strip()"),
                          ("checked-before-location-hint", {"quote": "", "location_hint": 5}, "not quote.strip()")):
    CASES.refusal("quote_entry_fields", f"quote-{slug}", args=[item, "q1", 0], raises="stem.VerifyQuotesError", message=QUOTE_MISSING,
                  guard=guard)
for slug, hint in (("int", 5), ("zero", 0), ("true", True), ("false", False), ("list", ["page 2"]), ("empty-list", []), ("dict", {"a": 1}),
                   ("bytes", b"page 2"), ("float", 1.5)):
    CASES.refusal("quote_entry_fields", f"location-hint-{slug}", args=[{"quote": "q", "location_hint": hint}, "q1", 4],
                  raises="stem.VerifyQuotesError", message="Question q1 grounding[4] location_hint must be a string when present.",
                  guard="not isinstance(location_hint, str)")
CASES.refusal("quote_entry_fields", "error-names-slug-and-index", args=[{}, "q\u00e9\n2", 99], raises="stem.VerifyQuotesError",
              message="Question q\u00e9\n2 grounding[99] is missing non-empty quote.", guard="not isinstance(quote, str)")
for slug, item, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "quote", "str")):
    CASES.refusal("quote_entry_fields", f"item-is-{slug}", args=[item, "q1", 0], raises="builtins.AttributeError",
                  message=f"'{kind}' object has no attribute 'get'", guard=('item.get("quote")', 1))

# ----------------------------------------------------------------------------- grounding_entries
QUOTE_ITEM = {"claim": "The price is 23.99.", "source_id": "src-1", "quote": "23.99 EUR"}
ANCHOR_ITEM = {"claim": "The price is 23.99.", "source_id": "src-2", "anchor": {"pointer": "/price", "expected": 23.99}}
CASES.value("grounding_entries", "no-field", args=[{}, "q1"])
CASES.value("grounding_entries", "field-null", args=[{"grounding": None}, "q1"])
CASES.value("grounding_entries", "empty-list", args=[{"grounding": []}, "q1"])
CASES.value("grounding_entries", "one-quote-entry", args=[{"grounding": [QUOTE_ITEM]}, "q1"])
CASES.value("grounding_entries", "one-anchor-entry", args=[{"grounding": [ANCHOR_ITEM]}, "q1"])
CASES.value("grounding_entries", "quote-and-anchor-entries-keep-their-order", args=[{"grounding": [ANCHOR_ITEM, QUOTE_ITEM, ANCHOR_ITEM]}, "q1"])
CASES.value("grounding_entries", "quote-entry-with-location-hint", args=[{"grounding": [{**QUOTE_ITEM, "location_hint": " page 2 "}]}, "q1"])
CASES.value("grounding_entries", "claim-and-source-are-stripped", args=[{"grounding": [{"claim": "  c \n", "source_id": "\ts ", "quote": " q "}]}, "q1"])
CASES.value("grounding_entries", "extra-keys-are-dropped", args=[{"grounding": [{**QUOTE_ITEM, "note": "x", "id": 3}]}, "q1"])
CASES.value("grounding_entries", "other-frontmatter-is-ignored", args=[{"title": "T", "grounding": [QUOTE_ITEM], "year": 1}, "q1"])
CASES.value("grounding_entries", "quote-with-null-anchor-is-a-quote", args=[{"grounding": [{**QUOTE_ITEM, "anchor": None}]}, "q1"])
CASES.value("grounding_entries", "anchor-with-null-quote-is-an-anchor", args=[{"grounding": [{**ANCHOR_ITEM, "quote": None}]}, "q1"])
CASES.value("grounding_entries", "anchor-with-null-location-hint-is-an-anchor", args=[{"grounding": [{**ANCHOR_ITEM, "location_hint": None}]}, "q1"])
CASES.value("grounding_entries", "quote-with-blank-location-hint", args=[{"grounding": [{**QUOTE_ITEM, "location_hint": "  "}]}, "q1"])
CASES.value("grounding_entries", "anchor-expected-is-canonical-text", args=[{"grounding": [
    {**ANCHOR_ITEM, "anchor": {"pointer": "/a", "expected": True}}, {**ANCHOR_ITEM, "anchor": {"pointer": "/b", "expected": 3}},
    {**ANCHOR_ITEM, "anchor": {"pointer": "/c", "expected": 1.0}}, {**ANCHOR_ITEM, "anchor": {"pointer": "/d", "expected": "x"}}]}, "q1"])
CASES.value("grounding_entries", "claim-and-source-non-ascii-and-surrogate", args=[{"grounding": [{"claim": "caf\u00e9 \u65e5\u672c", "source_id": "s\ud800", "quote": "q"}]}, "q1"])
CASES.value("grounding_entries", "many-entries", args=[{"grounding": [{**QUOTE_ITEM, "claim": f"claim {number}"} for number in range(15)]}, "q1"])
CASES.value("grounding_entries", "slug-is-not-used-on-success", args=[{"grounding": [QUOTE_ITEM]}, None])
CASES.value("grounding_entries", "keyword-arguments", kwargs={"frontmatter": {"grounding": [QUOTE_ITEM]}, "slug": "q"})
INVALID_LIST = "Question q1 has invalid grounding: expected a list of claim/source/quote or claim/source/anchor entries."
for slug, raw in (("dict", {"claim": "c"}), ("string", "grounding"), ("int", 5), ("true", True), ("empty-string", ""), ("zero", 0),
                  ("false", False), ("empty-dict", {}), ("tuple", (QUOTE_ITEM,)), ("float", 1.5), ("bytes", b"x")):
    CASES.refusal("grounding_entries", f"grounding-is-{slug}", args=[{"grounding": raw}, "q1"], raises="stem.VerifyQuotesError",
                  message=INVALID_LIST, guard="not isinstance(raw, list)")
for slug, item in (("none", None), ("string", "quote"), ("list", [QUOTE_ITEM]), ("int", 3)):
    CASES.refusal("grounding_entries", f"entry-is-{slug}", args=[{"grounding": [item]}, "q1"], raises="stem.VerifyQuotesError",
                  message="Question q1 grounding[0] must be a mapping.", guard="not isinstance(item, dict)")
CASES.refusal("grounding_entries", "second-entry-is-not-a-mapping", args=[{"grounding": [QUOTE_ITEM, None]}, "q1"],
              raises="stem.VerifyQuotesError", message="Question q1 grounding[1] must be a mapping.", guard="not isinstance(item, dict)")
for field in ("claim", "source_id"):
    other = {"claim": "c", "source_id": "s", "quote": "q"}
    for slug, value, guard in (("missing", None, "not isinstance(value, str)"), ("null", None, "not isinstance(value, str)"),
                               ("int", 5, "not isinstance(value, str)"), ("list", ["c"], "not isinstance(value, str)"),
                               ("bool", True, "not isinstance(value, str)"), ("bytes", b"c", "not isinstance(value, str)"),
                               ("empty", "", "not value.strip()"), ("spaces", "   ", "not value.strip()"),
                               ("line-breaks", "\r\n", "not value.strip()"), ("nbsp", "\u00a0", "not value.strip()")):
        item = {key: item_value for key, item_value in other.items() if not (slug == "missing" and key == field)}
        if slug != "missing":
            item[field] = value
        CASES.refusal("grounding_entries", f"{field.replace('_', '-')}-{slug}", args=[{"grounding": [item]}, "q1"], raises="stem.VerifyQuotesError",
                      message=f"Question q1 grounding[0] is missing non-empty {field}.", guard=guard)
CASES.refusal("grounding_entries", "claim-is-checked-before-source", args=[{"grounding": [{"quote": "q"}]}, "q1"],
              raises="stem.VerifyQuotesError", message="Question q1 grounding[0] is missing non-empty claim.",
              guard="not isinstance(value, str)")
CASES.refusal("grounding_entries", "source-is-checked-before-the-form", args=[{"grounding": [{"claim": "c"}]}, "q1"],
              raises="stem.VerifyQuotesError", message="Question q1 grounding[0] is missing non-empty source_id.",
              guard="not isinstance(value, str)")
CASES.refusal("grounding_entries", "claim-error-names-the-second-entry", args=[{"grounding": [QUOTE_ITEM, {"source_id": "s"}]}, "q2"],
              raises="stem.VerifyQuotesError", message="Question q2 grounding[1] is missing non-empty claim.",
              guard="not isinstance(value, str)")
BOTH = "Question q1 grounding[0] carries both quote and anchor; an entry must carry exactly one form."
NEITHER = "Question q1 grounding[0] carries neither quote nor anchor; an entry must carry exactly one form."
CASES.refusal("grounding_entries", "both-quote-and-anchor", args=[{"grounding": [{**QUOTE_ITEM, "anchor": {"pointer": "/p", "expected": 1}}]}, "q1"],
              raises="stem.VerifyQuotesError", message=BOTH, guard="has_quote == has_anchor")
CASES.refusal("grounding_entries", "both-with-an-empty-quote-and-an-empty-anchor", args=[{"grounding": [{"claim": "c", "source_id": "s", "quote": "", "anchor": {}}]}, "q1"],
              raises="stem.VerifyQuotesError", message=BOTH, guard="has_quote == has_anchor")
CASES.refusal("grounding_entries", "both-with-falsy-values", args=[{"grounding": [{"claim": "c", "source_id": "s", "quote": 0, "anchor": ""}]}, "q1"],
              raises="stem.VerifyQuotesError", message=BOTH, guard="has_quote == has_anchor")
CASES.refusal("grounding_entries", "neither-form", args=[{"grounding": [{"claim": "c", "source_id": "s"}]}, "q1"],
              raises="stem.VerifyQuotesError", message=NEITHER, guard="has_quote == has_anchor")
CASES.refusal("grounding_entries", "neither-form-with-nulls", args=[{"grounding": [{"claim": "c", "source_id": "s", "quote": None, "anchor": None}]}, "q1"],
              raises="stem.VerifyQuotesError", message=NEITHER, guard="has_quote == has_anchor")
CASES.refusal("grounding_entries", "neither-form-with-a-location-hint", args=[{"grounding": [{"claim": "c", "source_id": "s", "location_hint": "p"}]}, "q1"],
              raises="stem.VerifyQuotesError", message=NEITHER, guard="has_quote == has_anchor")
CASES.refusal("grounding_entries", "neither-form-names-slug-and-index", args=[{"grounding": [QUOTE_ITEM, {"claim": "c", "source_id": "s"}]}, "q\u00e9"],
              raises="stem.VerifyQuotesError", message="Question q\u00e9 grounding[1] carries neither quote nor anchor; an entry must carry exactly one form.",
              guard="has_quote == has_anchor")
CASES.refusal("grounding_entries", "empty-quote-is-a-quote-that-is-missing", args=[{"grounding": [{"claim": "c", "source_id": "s", "quote": ""}]}, "q1"],
              raises="stem.VerifyQuotesError", message=QUOTE_MISSING, guard="not quote.strip()")
CASES.refusal("grounding_entries", "empty-anchor-is-an-anchor-that-is-missing-its-pointer", args=[{"grounding": [{"claim": "c", "source_id": "s", "anchor": {}}]}, "q1"],
              raises="stem.VerifyQuotesError", message=POINTER, guard="not isinstance(pointer, str)")
CASES.refusal("grounding_entries", "anchor-string-is-not-a-mapping", args=[{"grounding": [{"claim": "c", "source_id": "s", "anchor": ""}]}, "q1"],
              raises="stem.VerifyQuotesError", message=ANCHOR_NOT_MAPPING.format("str"), guard="not isinstance(anchor, dict)")
CASES.refusal("grounding_entries", "anchor-with-location-hint", args=[{"grounding": [{**ANCHOR_ITEM, "location_hint": "p"}]}, "q1"],
              raises="stem.VerifyQuotesError", message=LOCATION, guard='item.get("location_hint") is not None')
CASES.refusal("grounding_entries", "anchor-with-an-extra-key", args=[{"grounding": [{**ANCHOR_ITEM, "anchor": {**ANCHOR, "extra": 1}}]}, "q1"],
              raises="stem.VerifyQuotesError", message=GROUNDING_MESSAGE + "anchor has unsupported key(s): extra.", guard=("unknown", 2))
CASES.refusal("grounding_entries", "anchor-expected-is-a-list", args=[{"grounding": [{**ANCHOR_ITEM, "anchor": {"pointer": "/p", "expected": [1]}}]}, "q1"],
              raises="stem.VerifyQuotesError", message=EXPECTED, guard="not isinstance(expected, (str, int, float, bool))")
CASES.refusal("grounding_entries", "anchor-expected-is-too-large", args=[{"grounding": [{**ANCHOR_ITEM, "anchor": {"pointer": "/p", "expected": 10**4300}}]}, "q1"],
              raises="builtins.ValueError",
              message="Exceeds the limit (4300 digits) for integer string conversion; use sys.set_int_max_str_digits() to increase the limit",
              guard="_structured_view.canonical_scalar(expected)")
CASES.refusal("grounding_entries", "quote-location-hint-is-not-text", args=[{"grounding": [{**QUOTE_ITEM, "location_hint": 5}]}, "q1"],
              raises="stem.VerifyQuotesError", message="Question q1 grounding[0] location_hint must be a string when present.",
              guard="not isinstance(location_hint, str)")
CASES.refusal("grounding_entries", "a-bad-entry-after-good-ones", args=[{"grounding": [QUOTE_ITEM, ANCHOR_ITEM, {**QUOTE_ITEM, "quote": " "}]}, "q1"],
              raises="stem.VerifyQuotesError", message="Question q1 grounding[2] is missing non-empty quote.", guard="not quote.strip()")
for slug, frontmatter, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "grounding", "str")):
    CASES.refusal("grounding_entries", f"frontmatter-is-{slug}", args=[frontmatter, "q1"], raises="builtins.AttributeError",
                  message=f"'{kind}' object has no attribute 'get'", guard='frontmatter.get("grounding")')

# ----------------------------------------------------------------------------- count_by_form
for slug, results in (("empty", []), ("quote", [{"form": "quote"}]), ("anchor", [{"form": "anchor"}]),
                      ("both", [{"form": "quote"}, {"form": "anchor"}, {"form": "anchor"}]),
                      ("unknown-form-is-not-counted", [{"form": "other"}, {"form": "quote"}]), ("form-missing", [{}, {"result": "verified"}]),
                      ("form-none", [{"form": None}]), ("form-case-matters", [{"form": "Quote"}, {"form": "ANCHOR"}]),
                      ("form-with-space", [{"form": " quote"}]), ("form-not-text", [{"form": 1}, {"form": True}, {"form": 2.5}]),
                      ("form-bytes", [{"form": b"quote"}]),
                      ("not-dicts-are-skipped", [None, 5, "quote", ["anchor"], ("quote",), {"form": "quote"}]),
                      ("extra-keys-are-ignored", [{"form": "quote", "result": "verified", "x": 1}]),
                      ("tuple-of-results", ({"form": "quote"}, {"form": "anchor"})),
                      ("set-of-text-is-not-dicts", {"quote", "anchor"}),
                      ("frozenset", frozenset({"quote"})), ("string-is-a-sequence-of-characters", "quote"),
                      ("dict-is-iterated-by-key", {"form": "quote"}), ("many", [{"form": "quote"}] * 30 + [{"form": "anchor"}] * 20),
                      ("non-ascii-form", [{"form": "quot\u00e9"}])):
    CASES.value("count_by_form", slug, args=[results])
CASES.value("count_by_form", "keyword-argument", kwargs={"results": [{"form": "anchor"}]})
for slug, results, kind in (("none", None, "NoneType"), ("int", 5, "int"), ("float", 1.5, "float")):
    CASES.refusal("count_by_form", f"results-is-{slug}", args=[results], raises="builtins.TypeError",
                  message=f"'{kind}' object is not iterable", guard=("results", 2))

# ----------------------------------------------------------------------------- report_results
Q1 = {"slug": "q1", "grounding": [{"form": "quote", "result": "verified"}, {"form": "anchor", "result": "anchor_value_mismatch"}]}
Q2 = {"slug": "q2", "grounding": [{"form": "quote", "result": "quote_not_found"}]}
for slug, questions in (("empty", []), ("one-question", [Q1]), ("two-questions-keep-their-order", [Q1, Q2]), ("same-question-twice", [Q1, Q1]),
                        ("question-without-grounding", [{"slug": "q"}]), ("question-with-empty-grounding", [{"slug": "q", "grounding": []}]),
                        ("not-dict-questions-are-skipped", [None, 5, "q1", [Q1], Q2]), ("not-dict-results-are-skipped", [{"grounding": [None, 5, "x", [1], {"a": 1}]}]),
                        ("grounding-dict-is-iterated-by-key", [{"grounding": {"a": 1}}]),
                        ("grounding-string-is-iterated-by-character", [{"grounding": "abc"}]),
                        ("grounding-tuple", [{"grounding": ({"x": 1},)}]), ("results-are-the-same-objects-in-order", [{"grounding": [{"b": 1}, {"a": 2}]}]),
                        ("tuple-of-questions", (Q1, Q2)), ("question-dict-with-other-keys", [{"slug": "q", "grounding": [{"k": 1}], "other": [{"z": 1}]}]),
                        ("many-questions", [{"grounding": [{"n": number}]} for number in range(40)])):
    CASES.value("report_results", slug, args=[questions])
CASES.value("report_results", "keyword-argument", kwargs={"questions": [Q2]})
for slug, questions, kind in (("none", None, "NoneType"), ("int", 5, "int")):
    CASES.refusal("report_results", f"questions-is-{slug}", args=[questions], raises="builtins.TypeError",
                  message=f"'{kind}' object is not iterable", guard=("questions", 4))
for slug, grounding, kind in (("none", None, "NoneType"), ("int", 5, "int"), ("float", 1.5, "float")):
    CASES.refusal("report_results", f"grounding-is-{slug}", args=[[{"grounding": grounding}]], raises="builtins.TypeError",
                  message=f"'{kind}' object is not iterable", guard=('question.get("grounding", [])', 1))

# ----------------------------------------------------------------------------- failed_results
VERIFIED = {"form": "quote", "result": "verified"}
for slug, results in (("empty", []), ("all-verified", [VERIFIED, {"result": "verified"}]), ("one-failed", [VERIFIED, {"form": "quote", "result": "quote_not_found"}]),
                      ("all-failed-keep-their-order", [{"result": "b"}, {"result": "a"}, {"result": "c"}]),
                      ("result-missing-fails", [{"form": "quote"}]), ("result-none-fails", [{"result": None}]),
                      ("result-case-matters", [{"result": "Verified"}, {"result": "VERIFIED"}]),
                      ("result-with-space-fails", [{"result": "verified "}]), ("result-not-text-fails", [{"result": True}, {"result": 1}, {"result": ["verified"]}]),
                      ("not-dicts-are-skipped", [None, 5, "verified", ["x"], {"result": "x"}]), ("empty-dict-fails", [{}]),
                      ("tuple", ({"result": "x"}, VERIFIED)), ("set-has-no-dicts", {"verified"}), ("string-has-no-dicts", "abc"),
                      ("many", [{"result": "verified"}] * 30 + [{"result": "x"}] * 30)):
    CASES.value("failed_results", slug, args=[results])
CASES.value("failed_results", "keyword-argument", kwargs={"results": [{"result": "x"}]})
for slug, results, kind in (("none", None, "NoneType"), ("int", 5, "int")):
    CASES.refusal("failed_results", f"results-is-{slug}", args=[results], raises="builtins.TypeError",
                  message=f"'{kind}' object is not iterable", guard=("results", 7))

# ----------------------------------------------------------------------------- grounding_failure_error_code
ANCHOR_FAILED = {"form": "anchor", "result": "anchor_value_mismatch"}
QUOTE_FAILED = {"form": "quote", "result": "quote_not_found"}
for slug, results in (("no-results", []), ("one-quote-failure", [QUOTE_FAILED]), ("two-quote-failures", [QUOTE_FAILED, QUOTE_FAILED]),
                      ("one-anchor-failure", [ANCHOR_FAILED]), ("anchor-failure-last", [QUOTE_FAILED, ANCHOR_FAILED]),
                      ("anchor-failure-first", [ANCHOR_FAILED, QUOTE_FAILED]), ("verified-anchor-does-not-choose", [{"form": "anchor", "result": "verified"}, QUOTE_FAILED]),
                      ("only-verified-entries", [VERIFIED, {"form": "anchor", "result": "verified"}]),
                      ("failure-without-form-is-a-quote-failure", [{"result": "x"}]), ("failure-with-unknown-form", [{"form": "other", "result": "x"}]),
                      ("failure-with-form-case-differing", [{"form": "Anchor", "result": "x"}]),
                      ("anchor-failure-without-result-key", [{"form": "anchor"}]), ("not-dicts-are-skipped", [None, 5, "anchor", ANCHOR_FAILED]),
                      ("not-dicts-alone", [None, "anchor"]), ("tuple", (QUOTE_FAILED, ANCHOR_FAILED)),
                      ("whole-result-list-with-all-kinds", [VERIFIED, {"form": "anchor", "result": "verified"}, QUOTE_FAILED]),
                      ("anchor-failure-in-a-long-list", [QUOTE_FAILED] * 30 + [ANCHOR_FAILED])):
    CASES.value("grounding_failure_error_code", slug, args=[results])
CASES.value("grounding_failure_error_code", "keyword-argument", kwargs={"results": [ANCHOR_FAILED]})
CASES.refusal("grounding_failure_error_code", "results-is-none", args=[None], raises="builtins.TypeError",
              message="'NoneType' object is not iterable", guard=("results", 7))

# ----------------------------------------------------------------------------- is_top_level_field
for slug, line in (("key-and-value", "title: A study"), ("key-only", "title:"), ("key-and-no-space", "title:value"), ("underscore-and-digits", "key_1-a: x"),
                   ("upper-case", "Title: x"), ("digit-start", "1key: x"), ("hyphen-start", "-key: x"), ("underscore-start", "_key: x"),
                   ("value-with-colon", "a: b: c"), ("key-then-tab", "a:\tb"), ("key-then-line-feed", "a:\n"), ("key-then-crlf", "a:\r\n"),
                   ("one-character-key", "a:"), ("long-key", "k" * 300 + ": v")):
    CASES.value("is_top_level_field", f"field-{slug}", args=[line])
for slug, line in (("empty", ""), ("indented", "  title: x"), ("tab-indented", "\ttitle: x"), ("list-item", "- title: x"), ("list-item-plain", "- item"),
                   ("comment", "# title: x"), ("no-colon", "title"), ("colon-first", ":x"), ("space-before-colon", "title : x"),
                   ("space-in-key", "a b: c"), ("dot-in-key", "a.b: c"), ("non-ascii-key", "caf\u00e9: x"), ("cjk-key", "\u65e5\u672c: x"),
                   ("quoted-key", '"a": x'), ("flow", "{a: b}"), ("continuation-text", "  more text"), ("document-marker", "---"),
                   ("blank", "   "), ("line-feed", "\n"), ("key-after-line-feed", "\na: b"), ("surrogate-key", "\ud800: x"),
                   ("fullwidth-letter-key", "\uff41: x"), ("nbsp-before-key", "\u00a0a: x"), ("slash-key", "a/b: c"), ("colon-colon", "::"),
                   ("long-no-colon", "k" * 300)):
    CASES.value("is_top_level_field", f"not-field-{slug}", args=[line])
for slug, line, kind in (("none", None, "NoneType"), ("int", 5, "int"), ("list", ["a: b"], "list")):
    CASES.refusal("is_top_level_field", f"line-is-{slug}", args=[line], raises="builtins.TypeError",
                  message=f"expected string or bytes-like object, got '{kind}'", guard='re.match(r"^[A-Za-z0-9_-]+:\\s*", line)')
CASES.refusal("is_top_level_field", "line-is-bytes", args=[b"a: b"], raises="builtins.TypeError",
              message="cannot use a string pattern on a bytes-like object", guard='re.match(r"^[A-Za-z0-9_-]+:\\s*", line)')

# ----------------------------------------------------------------------------- remove_frontmatter_field_block
PAGE = ["title: A study", "grounding:", "  - claim: c", "    source_id: s", "", "# a comment", "year: 2020", "verified_by: me",
        "tags:", "  - a", "  - b"]
for slug, lines, key in (
        ("middle-block", PAGE, "grounding"), ("block-to-the-end", PAGE, "tags"), ("first-line", PAGE, "title"), ("scalar-field", PAGE, "year"),
        ("key-absent", PAGE, "missing"), ("key-is-a-prefix-of-another", PAGE, "ground"), ("key-is-longer-than-another", PAGE, "groundings"),
        ("key-case-matters", PAGE, "Title"), ("key-needs-the-colon-directly", ["a : 1", "b: 2"], "a"), ("empty-list", [], "a"),
        ("empty-key-matches-a-line-starting-with-a-colon", [":x", "a: 1", ": y", "  more"], ""), ("key-with-regex-characters", ["a.b: 1", "axb: 2"], "a.b"),
        ("key-with-regex-star", ["a*: 1", "aaa: 2"], "a*"), ("two-blocks", ["a: 1", "  x", "b: 2", "a: 3", "  y", "c: 4"], "a"),
        ("adjacent-blocks", ["a: 1", "a: 2", "b: 3"], "a"), ("block-removes-blank-and-comment-lines", ["a:", "", "# c", "  x", "b: 1"], "a"),
        ("block-ends-at-a-top-level-line-without-space", ["a:", "  x", "b:y", "c: 1"], "a"),
        ("block-continues-through-list-items", ["a:", "- x", "- y", "b: 1"], "a"),
        ("block-continues-through-a-document-marker", ["a:", "---", "b: 1"], "a"),
        ("indented-key-is-not-a-start", ["  a: 1", "a: 2"], "a"), ("key-in-the-middle-of-a-line-is-not-a-start", ["x a: 1", "b: 2"], "a"),
        ("line-with-only-the-prefix", ["a:"], "a"), ("only-line-is-removed", ["a: 1"], "a"), ("only-continuation-lines-remain-after-an-absent-key", ["  x", "  y"], "a"),
        ("non-ascii-key", ["caf\u00e9: 1", "b: 2"], "caf\u00e9"), ("non-ascii-continuation", ["a:", "  caf\u00e9", "b: 1"], "a"),
        ("lone-surrogate-line", ["a: 1", "\ud800", "b: 2"], "a"), ("lone-surrogate-key", ["\ud800: 1", "b: 2"], "\ud800"),
        ("line-breaks-inside-lines", ["a: 1\r", "  x\n", "b: 2"], "a"), ("tuple-of-lines", ("a: 1", "  x", "b: 2"), "a"),
        ("the-key-is-not-text", ["a: 1", "None: 2"], None), ("key-int", ["5: x", "a: 1"], 5),
        ("long", [f"k{number}: {number}" for number in range(100)], "k50"), ("long-block", ["a:"] + ["  x"] * 150 + ["b: 1"], "a")):
    CASES.value("remove_frontmatter_field_block", slug, args=[lines, key])
CASES.value("remove_frontmatter_field_block", "keyword-arguments", kwargs={"lines": ["a: 1", "b: 2"], "key": "b"})
for slug, lines, kind in (("none", None, "NoneType"), ("int", 5, "int")):
    CASES.refusal("remove_frontmatter_field_block", f"lines-is-{slug}", args=[lines, "a"], raises="builtins.TypeError",
                  message=f"object of type '{kind}' has no len()", guard=("len(lines)", 2))
CASES.refusal("remove_frontmatter_field_block", "line-is-not-text", args=[[5, "a: 1"], "a"], raises="builtins.AttributeError",
              message="'int' object has no attribute 'startswith'", guard="line.startswith(prefix)")
CASES.refusal("remove_frontmatter_field_block", "continuation-line-is-not-text", args=[["a: 1", None], "a"], raises="builtins.TypeError",
              message="expected string or bytes-like object, got 'NoneType'", guard="is_top_level_field(lines[index])")

# ----------------------------------------------------------------------------- set_frontmatter_scalar
for slug, lines, key, value in (
        ("appends-a-new-field", ["title: A"], "verified_by", "agent-1"), ("replaces-an-existing-field-and-moves-it-last", ["verified_by: old", "title: A"], "verified_by", "new"),
        ("replaces-a-block", ["grounding_verified_at: x", "  y", "title: A"], "grounding_verified_at", "2026-01-01T00:00:00Z"),
        ("empty-lines", [], "k", "v"), ("empty-value", ["a: 1"], "k", ""), ("quotes-and-backslash", [], "k", 'a "q" \\ b'),
        ("non-ascii-is-escaped", [], "k", "caf\u00e9 \u65e5\u672c"), ("astral-is-escaped-as-a-pair", [], "k", "\U0001f600"),
        ("line-breaks-are-escaped", [], "k", "a\r\nb\tc"), ("control-characters-are-escaped", [], "k", "\x00\x1f\x7f"),
        ("lone-surrogate-is-escaped", [], "k", "\ud800"), ("slash-is-not-escaped", [], "k", "a/b"), ("line-separator-is-escaped", [], "k", "a\u2028b"),
        ("none-value", [], "k", None), ("int-value", [], "k", 5), ("float-value", [], "k", 1.5), ("integral-float-value", [], "k", 1.0),
        ("nan-value", [], "k", float("nan")), ("infinity-value", [], "k", float("inf")), ("true-value", [], "k", True),
        ("list-value", [], "k", [1, "a", None]), ("dict-value-keeps-order", [], "k", {"b": 1, "a": [2]}), ("tuple-value-is-a-list", [], "k", (1, 2)),
        ("large-int-value", [], "k", 10**30), ("long-value", [], "k", "x" * 500), ("key-is-not-validated", [], "a b: c", "v"),
        ("key-is-empty", ["a: 1"], "", "v"), ("other-fields-are-kept-in-order", ["z: 1", "a: 2", "m: 3"], "k", "v"),
        ("duplicate-field-blocks-are-all-removed", ["k: 1", "  x", "m: 2", "k: 3"], "k", "v"), ("lines-argument-is-not-changed", ["k: 1", "m: 2"], "k", "v"),
        ("tuple-lines", ("k: 1", "m: 2"), "k", "v"), ("int-key", ["a: 1"], 5, "v")):
    CASES.value("set_frontmatter_scalar", slug, args=[lines, key, value])
CASES.value("set_frontmatter_scalar", "keyword-arguments", kwargs={"lines": ["a: 1"], "key": "b", "value": "c"})
CASES.refusal("set_frontmatter_scalar", "value-is-a-set", args=[[], "k", {1}], raises="builtins.TypeError",
              message="Object of type set is not JSON serializable", guard="json.dumps(value)")
CASES.refusal("set_frontmatter_scalar", "value-is-bytes", args=[[], "k", b"x"], raises="builtins.TypeError",
              message="Object of type bytes is not JSON serializable", guard="json.dumps(value)")
CASES.refusal("set_frontmatter_scalar", "value-holds-a-decimal", args=[[], "k", [Decimal("1.5")]], raises="builtins.TypeError",
              message="Object of type Decimal is not JSON serializable", guard="json.dumps(value)")
CASES.refusal("set_frontmatter_scalar", "value-is-a-path", args=[[], "k", Path("a")], raises="builtins.TypeError",
              message="Object of type PosixPath is not JSON serializable", guard="json.dumps(value)")
CASES.refusal("set_frontmatter_scalar", "value-has-a-non-text-key", args=[[], "k", {(1, 2): "x"}], raises="builtins.TypeError",
              message="keys must be str, int, float, bool or None, not tuple", guard="json.dumps(value)")
CASES.refusal("set_frontmatter_scalar", "lines-is-none", args=[None, "k", "v"], raises="builtins.TypeError",
              message="object of type 'NoneType' has no len()", guard=("len(lines)", 2))

# ----------------------------------------------------------------------------- render_text
HEADER = ["Grounding Verification", "======================", ""]
for slug, report in (
        ("empty-report", {}), ("no-questions", {"questions": []}),
        ("question-without-grounding", {"questions": [{"slug": "q1", "all_verified": True}]}),
        ("verified-question", {"questions": [{"slug": "q1", "all_verified": True, "grounding": [
            {"source_id": "s1", "form": "quote", "result": "verified", "claim": "A claim."}]}]}),
        ("not-verified-question", {"questions": [{"slug": "q1", "all_verified": False, "grounding": [
            {"source_id": "s1", "form": "anchor", "result": "anchor_value_mismatch", "claim": "A claim."}]}]}),
        ("all-verified-missing-is-not-verified", {"questions": [{"slug": "q1"}]}),
        ("all-verified-truthy-text-is-verified", {"questions": [{"slug": "q1", "all_verified": "no"}]}),
        ("all-verified-zero-is-not-verified", {"questions": [{"slug": "q1", "all_verified": 0}]}),
        ("form-missing-defaults-to-quote", {"questions": [{"slug": "q", "grounding": [{"source_id": "s", "result": "r", "claim": "c"}]}]}),
        ("form-empty-defaults-to-quote", {"questions": [{"slug": "q", "grounding": [{"form": "", "source_id": "s", "result": "r", "claim": "c"}]}]}),
        ("form-none-defaults-to-quote", {"questions": [{"slug": "q", "grounding": [{"form": None, "source_id": "s", "result": "r", "claim": "c"}]}]}),
        ("form-is-shown-as-written", {"questions": [{"slug": "q", "grounding": [{"form": "Other Form", "source_id": "s", "result": "r", "claim": "c"}]}]}),
        ("form-not-text", {"questions": [{"slug": "q", "grounding": [{"form": 5, "source_id": "s", "result": "r", "claim": "c"}]}]}),
        ("missing-fields-show-none", {"questions": [{"grounding": [{}]}]}), ("question-without-slug", {"questions": [{"all_verified": True}]}),
        ("several-questions-and-entries", {"questions": [
            {"slug": "q1", "all_verified": True, "grounding": [
                {"source_id": "s1", "form": "quote", "result": "verified", "claim": "One."},
                {"source_id": "s2", "form": "anchor", "result": "verified", "claim": "Two."}]},
            {"slug": "q2", "all_verified": False, "grounding": [{"source_id": "s3", "result": "quote_not_found", "claim": "Three."}]}]}),
        ("claim-with-trailing-white-space-is-trimmed-at-the-end", {"questions": [{"slug": "q", "grounding": [
            {"source_id": "s", "result": "r", "claim": "c   \n\n"}]}]}),
        ("claim-with-line-break-inside", {"questions": [{"slug": "q", "grounding": [{"source_id": "s", "result": "r", "claim": "a\r\nb"}]}]}),
        ("claim-empty", {"questions": [{"slug": "q", "grounding": [{"source_id": "s", "result": "r", "claim": ""}]}]}),
        ("claim-only-white-space-is-trimmed", {"questions": [{"slug": "q", "grounding": [{"source_id": "s", "result": "r", "claim": " \t"}]}]}),
        ("claim-with-trailing-nbsp-is-trimmed", {"questions": [{"slug": "q", "grounding": [{"source_id": "s", "result": "r", "claim": "c\u00a0"}]}]}),
        ("non-ascii-and-surrogate", {"questions": [{"slug": "caf\u00e9", "grounding": [{"source_id": "s\u65e5", "result": "r", "claim": "\ud800"}]}]}),
        ("values-that-are-not-text", {"questions": [{"slug": 5, "all_verified": True, "grounding": [{"source_id": None, "form": "quote", "result": 1.5, "claim": ["c"]}]}]}),
        ("other-report-keys-are-ignored", {"schema_version": "1.0", "counts": {"questions": 1}, "questions": []}),
        ("not-dict-results-do-not-appear-when-grounding-is-empty", {"questions": [{"slug": "q", "grounding": []}]}),
        ("many-entries", {"questions": [{"slug": "q", "grounding": [{"source_id": f"s{n}", "result": "r", "claim": f"c{n}"} for n in range(20)]}]})):
    CASES.value("render_text", slug, args=[report])
CASES.value("render_text", "keyword-argument", kwargs={"report": {"questions": []}})
CASES.refusal("render_text", "report-is-none", args=[None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=('report.get("questions", [])', 3))
CASES.refusal("render_text", "report-is-a-list", args=[[]], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard=('report.get("questions", [])', 3))
CASES.refusal("render_text", "questions-is-none", args=[{"questions": None}], raises="builtins.TypeError",
              message="'NoneType' object is not iterable", guard=('report.get("questions", [])', 3))
CASES.refusal("render_text", "questions-is-an-int", args=[{"questions": 5}], raises="builtins.TypeError",
              message="'int' object is not iterable", guard=('report.get("questions", [])', 3))
CASES.refusal("render_text", "grounding-is-none", args=[{"questions": [{"slug": "q", "grounding": None}]}], raises="builtins.TypeError",
              message="'NoneType' object is not iterable", guard=('question.get("grounding", [])', 2))
FORM_LINE = "form = result.get(\"form\") or GROUNDING_FORM_QUOTE"
# The next statement would refuse the same input in the same words, so it stands as the backstop.
RESULT_LINE = """lines.append(f"  - {result.get('source_id')} [{form}]: {result.get('result')} - {result.get('claim')}")"""
CASES.refusal("render_text", "result-is-not-a-mapping", args=[{"questions": [{"slug": "q", "grounding": [None]}]}],
              raises="builtins.AttributeError", message="'NoneType' object has no attribute 'get'", guard=FORM_LINE,
              backstop=RESULT_LINE)
CASES.refusal("render_text", "result-is-text", args=[{"questions": [{"slug": "q", "grounding": ["r"]}]}], raises="builtins.AttributeError",
              message="'str' object has no attribute 'get'", guard=FORM_LINE, backstop=RESULT_LINE)

# ----------------------------------------------------------------------------- render_report
REPORT = {"schema_version": "1.0", "questions": [{"slug": "q1", "all_verified": True, "grounding": [
    {"source_id": "s1", "form": "quote", "result": "verified", "claim": "A claim."}]}], "counts": {"verified": 1}}
CASES.value("render_report", "json", args=[REPORT, "json"])
CASES.value("render_report", "text", args=[REPORT, "text"])
CASES.value("render_report", "json-keeps-key-order", args=[{"z": 1, "a": {"y": 2, "b": 3}, "m": [3, 1, 2]}, "json"])
CASES.value("render_report", "json-escapes-non-ascii", args=[{"t": "caf\u00e9 \u65e5\u672c \U0001f600"}, "json"])
CASES.value("render_report", "json-escapes-control-characters", args=[{"t": "a\r\nb\tc\x00\x1f\x7f \u2028"}, "json"])
CASES.value("render_report", "json-escapes-a-lone-surrogate", args=[{"t": "\ud800"}, "json"])
CASES.value("render_report", "json-empty-report", args=[{}, "json"])
CASES.value("render_report", "json-empty-containers", args=[{"a": [], "b": {}}, "json"])
CASES.value("render_report", "json-indents-by-two", args=[{"a": {"b": {"c": [1, [2, [3]]]}}}, "json"])
CASES.value("render_report", "json-scalar-report", args=["text", "json"])
CASES.value("render_report", "json-none-report", args=[None, "json"])
CASES.value("render_report", "json-list-report", args=[[1, 2], "json"])
CASES.value("render_report", "json-keeps-nan-and-infinity-as-words", args=[{"n": float("nan"), "i": float("inf"), "m": float("-inf")}, "json"])
CASES.value("render_report", "json-floats-and-ints", args=[{"f": 1.0, "e": 1e22, "t": 0.1, "i": 10**30, "z": -0.0, "b": True, "n": None}, "json"])
CASES.value("render_report", "json-tuple-is-an-array", args=[{"t": (1, 2)}, "json"])
CASES.value("render_report", "json-non-text-keys-become-text", args=[{1: "a", 2.5: "b", None: "d"}, "json"])
CASES.value("render_report", "json-true-key-becomes-text", args=[{True: "c", False: "d"}, "json"])
CASES.value("render_report", "json-long", args=[{"items": list(range(50))}, "json"])
CASES.value("render_report", "text-empty-report", args=[{}, "text"])
CASES.value("render_report", "text-format-is-case-sensitive-json", args=[REPORT, "JSON"])
CASES.value("render_report", "text-format-is-case-sensitive-text", args=[{}, "Text"])
for slug, output_format in (("empty", ""), ("xml", "xml"), ("none", None), ("int", 5), ("json-with-space", "json "), ("list", ["json"]),
                            ("bytes", b"json"), ("yaml", "yaml")):
    CASES.value("render_report", f"format-{slug}-is-rendered-as-text", args=[{"questions": []}, output_format])
CASES.value("render_report", "keyword-arguments", kwargs={"report": {"questions": []}, "output_format": "text"})
CASES.refusal("render_report", "json-set", args=[{"a": {1}}, "json"], raises="builtins.TypeError",
              message="Object of type set is not JSON serializable", guard="json.dumps(report, indent=2, sort_keys=False)")
CASES.refusal("render_report", "json-bytes", args=[{"a": b"x"}, "json"], raises="builtins.TypeError",
              message="Object of type bytes is not JSON serializable", guard="json.dumps(report, indent=2, sort_keys=False)")
CASES.refusal("render_report", "json-decimal", args=[[Decimal("1.5")], "json"], raises="builtins.TypeError",
              message="Object of type Decimal is not JSON serializable", guard="json.dumps(report, indent=2, sort_keys=False)")
CASES.refusal("render_report", "json-tuple-key", args=[{(1, 2): "x"}, "json"], raises="builtins.TypeError",
              message="keys must be str, int, float, bool or None, not tuple", guard="json.dumps(report, indent=2, sort_keys=False)")
CASES.refusal("render_report", "json-path", args=[{"p": Path("a")}, "json"], raises="builtins.TypeError",
              message="Object of type PosixPath is not JSON serializable", guard="json.dumps(report, indent=2, sort_keys=False)")
CASES.refusal("render_report", "text-report-is-none", args=[None, "text"], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=('report.get("questions", [])', 3))
CASES.refusal("render_report", "unknown-format-report-is-text", args=["abc", "xml"], raises="builtins.AttributeError",
              message="'str' object has no attribute 'get'", guard=('report.get("questions", [])', 3))

# ----------------------------------------------------------------------------- names that read or change what is outside their arguments
CASES.exclude("load_sibling_module", "effectful: loads the named sibling script from the scripts directory and keeps the module in a cache")
CASES.exclude("parse_args", "unencodable: returns an argparse.Namespace, which has no encoding; it also reads the process arguments when none are given")
CASES.exclude("timestamp_utc", "effectful: reads the clock")
CASES.exclude("workspace_relative", "effectful: resolves the path against the file system and the working directory")
CASES.exclude("normalized_record_content", "effectful: reads the record file from disk")
CASES.exclude("EvidenceCache", "unencodable: instances are plain objects holding two caches, which have no encoding")
CASES.exclude("EvidenceCache.record", "effectful: reads the record file once and keeps it in the cache")
CASES.exclude("EvidenceCache.sidecar", "effectful: reads and hashes the sidecar file once and keeps it in the cache")
CASES.exclude("verify_question", "effectful: its first statement finds the question file and its next one reads it")
CASES.exclude("build_grounding_report", "effectful: its first statement reads research.yml")
CASES.exclude("build_report", "effectful: its only statement builds the report from the files on disk")
CASES.exclude("stamp_question_verification", "effectful: loads a sibling script, locks, reads and rewrites the question page")
CASES.exclude("resolved_project_root", "effectful: expands the home directory and resolves the path against the file system")
CASES.exclude("run_verify", "effectful: its first statement resolves the project root against the file system, then reads and may rewrite the workspace")
CASES.exclude("main", "effectful: reads the process arguments, the workspace and the clock, writes the report and decides the exit status")

# ----------------------------------------------------------------------------- load_config
# The path is joined before the file is looked at, so a root that cannot be joined is refused without any read.
CASES.refusal_only("load_config", "every call that gets past the path join looks for research.yml on disk")
LOAD_CONFIG_BEYOND = "effectful: every root that can be joined goes on to look for research.yml on disk"
for slug, root, kind in (("text", "workspace", "str"), ("none", None, "NoneType"), ("int", 5, "int"), ("bytes", b"workspace", "bytes"),
                         ("list", ["workspace"], "list"), ("float", 1.5, "float")):
    CASES.refusal("load_config", f"project-root-is-{slug}", args=[root], raises="builtins.TypeError",
                  message=f"unsupported operand type(s) for /: '{kind}' and 'str'", guard='project_root / "research.yml"',
                  beyond=LOAD_CONFIG_BEYOND)
CASES.unreached("if not path.is_file():", "effectful: looks for research.yml on disk")
CASES.unreached("document = yaml.safe_load(", "effectful: reads research.yml from disk")
CASES.unreached("if not isinstance(document, dict):", "effectful: checks what research.yml held")
CASES.unreached("return document", "effectful: returns what research.yml held")

# ----------------------------------------------------------------------------- write_verification_metadata
CASES.refusal_only("write_verification_metadata", "a report that passes both checks goes on to read research.yml and rewrite the question pages")
WRITE_BEYOND = "effectful: a verified report and a verifier id go on to read research.yml and rewrite the question pages"
REQUIRED = "--verified-by is required when --write is set."
VERIFIED_REPORT = {"overall_result": "verified", "questions": []}
for slug, verified_by in (("none", None), ("empty", ""), ("spaces", "   "), ("line-breaks", "\r\n\t"), ("nbsp", "\u00a0"), ("int", 5),
                          ("list", ["agent"]), ("bytes", b"agent"), ("true", True), ("zero", 0)):
    CASES.refusal("write_verification_metadata", f"verifier-{slug}", args=[Path("work"), verified_by, VERIFIED_REPORT],
                  raises="stem.VerifyQuotesError", message=REQUIRED, guard="not verified_by", beyond=WRITE_BEYOND)
CASES.refusal("write_verification_metadata", "verifier-is-checked-before-the-report", args=[Path("work"), "", {}],
              raises="stem.VerifyQuotesError", message=REQUIRED, guard="not verified_by", beyond=WRITE_BEYOND)
NOT_VERIFIED = "All grounding entries must verify before verifier metadata is written."
ANCHOR_BAD = {"form": "anchor", "result": "anchor_value_mismatch", "claim": "c"}
QUOTE_BAD = {"form": "quote", "result": "quote_not_found", "claim": "c"}
for slug, report in (("empty-report", {}), ("not-verified-without-questions", {"overall_result": "not_verified", "questions": []}),
                     ("verdict-case-matters", {"overall_result": "Verified", "questions": []}),
                     ("verdict-with-space", {"overall_result": "verified ", "questions": []}),
                     ("verdict-true", {"overall_result": True, "questions": []}),
                     ("question-without-grounding", {"overall_result": "not_verified", "questions": [{"slug": "q1"}]}),
                     ("quote-failure", {"overall_result": "not_verified", "questions": [{"slug": "q1", "grounding": [QUOTE_BAD]}]}),
                     ("verified-entries-are-listed-only-if-failed", {"overall_result": "not_verified", "questions": [
                         {"slug": "q1", "grounding": [{"form": "quote", "result": "verified"}, QUOTE_BAD]}]}),
                     ("not-dict-questions-are-skipped", {"overall_result": "x", "questions": [None, 5, {"grounding": [QUOTE_BAD]}]}),
                     ("questions-missing", {"overall_result": "x"}), ("failure-lists-keep-their-order", {"overall_result": "x", "questions": [
                         {"grounding": [{"result": "b"}]}, {"grounding": [{"result": "a"}]}]})):
    CASES.refusal("write_verification_metadata", f"quote-code-{slug}", args=[Path("work"), "agent-1", report], raises="stem.VerifyQuotesError",
                  message=NOT_VERIFIED, guard='report.get("overall_result") != RESULT_VERIFIED', beyond=WRITE_BEYOND)
for slug, report in (("anchor-failure", {"overall_result": "not_verified", "questions": [{"slug": "q1", "grounding": [ANCHOR_BAD]}]}),
                     ("anchor-and-quote-failures", {"overall_result": "not_verified", "questions": [
                         {"slug": "q1", "grounding": [QUOTE_BAD]}, {"slug": "q2", "grounding": [ANCHOR_BAD]}]}),
                     ("anchor-failure-beside-verified-quote", {"overall_result": "x", "questions": [
                         {"grounding": [{"form": "quote", "result": "verified"}, ANCHOR_BAD]}]})):
    CASES.refusal("write_verification_metadata", f"anchor-code-{slug}", args=[Path("work"), "agent-1", report], raises="stem.VerifyQuotesError",
                  message=NOT_VERIFIED, guard='report.get("overall_result") != RESULT_VERIFIED', beyond=WRITE_BEYOND)
CASES.refusal("write_verification_metadata", "report-is-none", args=[Path("work"), "agent-1", None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=('report.get("overall_result")', 1), beyond=WRITE_BEYOND)
CASES.refusal("write_verification_metadata", "report-is-a-list", args=[Path("work"), "agent-1", []], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard=('report.get("overall_result")', 1), beyond=WRITE_BEYOND)
CASES.refusal("write_verification_metadata", "questions-is-not-iterable", args=[Path("work"), "agent-1", {"overall_result": "x", "questions": 5}],
              raises="builtins.TypeError", message="'int' object is not iterable", guard=("questions", 4), beyond=WRITE_BEYOND)
CASES.unreached(("config = load_config(project_root)", 2), "effectful: reads research.yml from disk")
CASES.unreached(('for question in report.get("questions", []):', 1), "effectful: rewrites the question pages on disk")

# ----------------------------------------------------------------------------- verify_entry and verify_anchor_entry
# Both check the shape of the entry before the first read of the record file; the rest of each reads the workspace.
CASES.refusal_only("verify_entry", "an entry that has the fields it needs goes on to look for its normalized record on disk")
CASES.refusal_only("verify_anchor_entry", "an entry that has the fields it needs goes on to look for its normalized record on disk")
ENTRY_BEYOND = "effectful: an entry that has its fields goes on to look for the normalized record on disk"
for slug, entry, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "quote", "str"), ("int", 5, "int")):
    CASES.refusal("verify_entry", f"entry-is-{slug}", args=[Path("work"), {}, entry], raises="builtins.AttributeError",
                  message=f"'{kind}' object has no attribute 'get'", guard='entry.get("form") == GROUNDING_FORM_ANCHOR', beyond=ENTRY_BEYOND)
for slug, entry in (("empty", {}), ("form-quote", {"form": "quote"}), ("form-none", {"form": None}), ("form-case-differs", {"form": "ANCHOR"}),
                    ("form-list", {"form": ["anchor"]}), ("form-with-claim-only", {"claim": "c", "quote": "q"}),
                    ("form-anchor-text-with-space", {"form": "anchor ", "claim": "c"}), ("anchor-field-only", {"anchor": {"pointer": "/p"}})):
    CASES.refusal("verify_entry", f"quote-entry-{slug}", args=[Path("work"), {}, entry], raises="builtins.KeyError",
                  message="'source_id'", guard=('entry["source_id"]', 2), beyond=ENTRY_BEYOND)
CASES.refusal("verify_entry", "anchor-entry-without-source", args=[Path("work"), {}, {"form": "anchor"}], raises="builtins.KeyError",
              message="'source_id'", guard=('entry["source_id"]', 1), beyond=ENTRY_BEYOND)
CASES.refusal("verify_entry", "anchor-entry-without-anchor", args=[Path("work"), {}, {"form": "anchor", "source_id": "s"}],
              raises="builtins.KeyError", message="'anchor'", guard=('entry["anchor"]', 2), beyond=ENTRY_BEYOND)
CASES.refusal("verify_anchor_entry", "entry-is-empty", args=[Path("work"), {}, {}], raises="builtins.KeyError", message="'source_id'",
              guard=('entry["source_id"]', 1), beyond=ENTRY_BEYOND)
CASES.refusal("verify_anchor_entry", "entry-has-source-only", args=[Path("work"), {}, {"source_id": "s"}], raises="builtins.KeyError",
              message="'anchor'", guard=('entry["anchor"]', 2), beyond=ENTRY_BEYOND)
CASES.refusal("verify_anchor_entry", "entry-is-none", args=[Path("work"), {}, None], raises="builtins.TypeError",
              message="'NoneType' object is not subscriptable", guard=('entry["source_id"]', 1), beyond=ENTRY_BEYOND)
CASES.refusal("verify_anchor_entry", "entry-is-a-list", args=[Path("work"), {}, []], raises="builtins.TypeError",
              message="list indices must be integers or slices, not str", guard=('entry["source_id"]', 1), beyond=ENTRY_BEYOND)
CASES.refusal("verify_anchor_entry", "entry-is-text", args=[Path("work"), {}, "anchor"], raises="builtins.TypeError",
              message="string indices must be integers, not 'str'", guard=('entry["source_id"]', 1), beyond=ENTRY_BEYOND)
ENTRY_TAIL = "effectful: reads the normalized record and the structured-view sidecar from disk"
for fragment in ("record_path, record_label = normalized_record_path(project_root, config, source_id)",
                 "result: dict[str, Any] = {", "if not record_path.is_file():"):
    CASES.unreached((fragment, 1), ENTRY_TAIL)
    CASES.unreached((fragment, 2), ENTRY_TAIL)
CASES.unreached("sidecar, sidecar_label = structured_view_path(", ENTRY_TAIL)
CASES.unreached(("cache = cache or EvidenceCache()", 1), ENTRY_TAIL)
CASES.unreached("frontmatter, _ = cache.record(record_path)", ENTRY_TAIL)
CASES.unreached("resolution = _structured_view.resolve_anchor(", ENTRY_TAIL)
CASES.unreached('result["resolved"] = resolution.resolved', ENTRY_TAIL)
CASES.unreached('result["pointer"] = resolution.pointer', ENTRY_TAIL)
CASES.unreached('result["message"] = resolution.detail', ENTRY_TAIL)
CASES.unreached("if resolution.ok:", ENTRY_TAIL)
CASES.unreached('result["result"] = resolution.result', ENTRY_TAIL)
CASES.unreached('result["remediation"] = ANCHOR_REMEDIATION.get(', ENTRY_TAIL)
CASES.unreached(("return result", 3), ENTRY_TAIL)
CASES.unreached("frontmatter, body = cache.record(record_path)", ENTRY_TAIL)
CASES.unreached("anchor_text, anchor = resolve_anchor(", ENTRY_TAIL)
CASES.unreached('result["anchor"] = anchor', ENTRY_TAIL)
CASES.unreached("global_match = quote_match(", ENTRY_TAIL)
CASES.unreached('result["global_occurrence_count"]', ENTRY_TAIL)
CASES.unreached("if anchor_text is None:", ENTRY_TAIL)
CASES.unreached("scoped_match = quote_match(", ENTRY_TAIL)
CASES.unreached("result.update(scoped_match)", ENTRY_TAIL)
CASES.unreached('if scoped_match["occurrence_count"] == 1:', ENTRY_TAIL)
CASES.unreached(("return result", 6), ENTRY_TAIL)

