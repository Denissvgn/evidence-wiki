"""Conformance cases for ``_core_quotes``: inputs and the intended outcome of each.

Quote matching is the whole stem: ``normalize_quote_text`` decides which spellings of a
quotation count as the same text, ``quote_match`` decides how a quotation is found in a
record, the three anchor functions decide which part of the record a location hint
selects, and ``verify_quote`` puts them together into the verdict on one quote. A value
case names no value; capture stores what the basis returns. A refusal case names the class
reference and message it expects and, as ``guard``, the expression of the stem the
exception comes from. Whatever depends on the interpreter's Unicode tables (compatibility
folding, case folding, which characters count as white space) is frozen as the tables of
the interpreter that captured the vectors; the capture records its version. The vectors of
everything but ``verify_quote`` were first captured from ``verify_quotes``, which defined
this code before it moved here; each keeps its id, and that stem's ledger retires it there.
Comments say why an input was chosen.
"""

from tests._conformance_cases import Cases

CASES = Cases("_core_quotes")

NORMALIZE = 'unicodedata.normalize("NFKC", value)'
COUNT = "text.count(quote)"
PAGE_REQUEST = 'location_hint.strip()'
FULLMATCH = "_PAGE_NAME_RE.fullmatch(location_hint.strip())"
PAGE_MARKERS = "_PAGE_ANCHOR_RE.finditer(body)"
HEADINGS = "_HEADING_RE.finditer(body)"
TITLE = 'frontmatter.get("title")'


def norm(slug, value):
    """One input through ``normalize_quote_text``, with line-break hyphens kept and then removed."""
    CASES.value("normalize_quote_text", slug, args=[value])
    CASES.value("normalize_quote_text", f"{slug}-dehyphenated", args=[value], kwargs={"dehyphenate_line_breaks": True})

# ----------------------------------------------------------------------------- constants
for name in ("RESULT_VERIFIED", "RESULT_QUOTE_NOT_FOUND", "RESULT_QUOTE_AMBIGUOUS",
             "RESULT_ANCHOR_NOT_FOUND", "RESULT_QUOTE_NOT_AT_ANCHOR"):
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
# More than thirty marks in a row are put in order before NFKC does it, with the same result: a cedilla goes in front of
# an acute, one sign can hold two marks, and a sign that is no mark ends what is sorted.
norm("form-many-marks-in-a-row", "a" + "\u0301\u0327" * 16)
norm("form-many-marks-in-a-row-that-fall-apart", "a" + "\u0344\u0327" * 16 + "b")
norm("form-many-marks-in-a-row-around-another-sign", "a" + "\u0301\u0327" * 8 + "\u2026" + "\u0301\u0327" * 8)
norm("form-thirty-marks-in-a-row", "a" + "\u0301\u0327" * 15)

# Line-break hyphenation: a hyphen, optional blanks, one line feed, optional blanks. Only a line feed ends the line.
HYPHEN_BREAKS = (("plain", "well-\nknown"), ("space-after-hyphen", "well- \nknown"), ("tab-after-hyphen", "well-\t\nknown"),
                 ("blanks-around-the-break", "well-\t \n \tknown"), ("space-before-next-line", "well-\n known"),
                 ("tab-before-next-line", "well-\n\tknown"), ("two-line-feeds", "well-\n\nknown"),
                 ("two-line-feeds-with-blanks", "well-\n \n known"), ("cr", "well-\rknown"), ("line-separator", "well-\u2028known"),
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
CASES.value("normalize_quote_text", "break-cr-before-lf", args=["well-\r\n\nknown"])
# A carriage return in front of a line feed belongs to the end of the line.
for slug, text in (("windows", "well-\r\nknown"), ("windows-with-blanks", "well- \r\n\t known"), ("two-returns", "well-\r\r\nknown"),
                   ("windows-in-front-of-an-empty-line", "well-\r\n\r\nknown"), ("windows-several", "ex-\r\nam-\r\nple")):
    norm(f"line-break-{slug}", text)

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
        ("dehyphenated-windows-line-end", "ex-\r\nample", "example"), ("dehyphenated-two-returns", "ex-\r\r\nample", "example"),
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
        ("miss-hyphen-break-with-a-blank-line", "ex-\n\nample", "example"),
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
# A run of blanks belongs to one side of the separator, however long it is.
for slug, hint in (("many-blanks-before-the-number", "page" + " \t" * 200 + "7"), ("many-blanks-on-both-sides", "p." + " " * 300 + "#" + "\t" * 300 + "7"),
                   ("many-blanks-then-no-number", "page" + " " * 300 + "seven"), ("separator-between-blanks-twice", "page : : 7"),
                   ("many-blanks-then-two-separators", "page" + " " * 300 + ":" + " " * 300 + "- 7")):
    CASES.value("page_anchor", f"hint-{slug}", args=["Page 6\nsix\nPage 7\nseven\nPage 8\neight\n", hint])
for slug, marker in (("many-blanks-before-the-number", "Page" + " \t" * 200 + "7"), ("many-blanks-on-both-sides", "<!--" + " " * 200 + "p." + " " * 200 + "-" + "\t" * 200 + "7" + " " * 200 + "-->" + " " * 200),
                     ("many-blanks-then-no-number", "Page" + " " * 300 + "seven"), ("only-many-blanks", " " * 300), ("many-blanks-then-text", "Page 7" + " " * 300 + "x"),
                     ("separator-between-blanks-twice", "Page : : 7")):
    CASES.value("page_anchor", f"marker-with-{slug}", args=[f"intro\n{marker}\nbody\nPage 8\neight\n", "page 7"])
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
                     ("with-period", "Page 3."), ("list-item", "- Page 3"), ("quoted", "> Page 3"),
                     ("two-numbers", "Page 3 4"), ("no-number", "Page"), ("pg", "pg 3"), ("p-no-dot", "p 3"), ("decimal", "Page 3.1"),
                     ("range", "Page 3-4"), ("letter-suffix", "Page 3a"), ("double-separator", "Page ::3"), ("negative", "Page -3 -"),
                     ("comment-with-text", "<!-- page 3 note -->"), ("comment-doubled-open", "<!-- <!-- page 3 -->"),
                     ("two-spaces-in-comment-close", "<!-- page 3 --> x"), ("code-fence", "```page 3"), ("not-at-line-start", "x Page 3"),
                     ("non-breaking-space-prefix", "\u00a0Page 3"), ("non-breaking-space-before-number", "Page\u00a03"),
                     ("fullwidth-letters", "\uff30\uff41\uff47\uff45 3"), ("form-feed-prefix", "\x0cPage 3")):
    CASES.value("page_anchor", f"not-a-marker-{slug}", args=[f"intro\n{marker}\nbody\n", "page 3"])
# A heading that is nothing but the name of a page marks it where no line does.
for slug, body in (("heading", "intro\n# Page 3\nbody\n"), ("heading-of-a-lower-level", "intro\n### p. 3\nbody\n"),
                   ("heading-in-front-of-other-pages", "# Page 2\ntwo\n# Page 3\nthree\n# Page 4\nfour\n"),
                   ("heading-in-front-of-a-line", "# Page 3\nthree\nPage 4\nfour\n"),
                   ("heading-beside-a-line-for-the-page", "# Page 3\nthree\nPage 3\nmore\n"),
                   ("two-headings", "# Page 3\nthree\n# Page 3\nmore\n"), ("heading-with-more-words", "# Page 3 of 9\nthree\n"),
                   ("heading-of-a-longer-number", "# Page 30\nthree\n"), ("windows-line-end", "intro\r\nPage 3\r\nbody\r\nPage 4\r\n"),
                   ("two-returns", "intro\nPage 3\r\r\nbody\n"), ("windows-line-end-behind-a-comment", "<!-- page 3 -->\r\nbody\r\n")):
    CASES.value("page_anchor", f"page-by-{slug}", args=[body, "page 3"])
# Line ends: a carriage return alone ends no line.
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
              message="'NoneType' object has no attribute 'strip'", guard=PAGE_REQUEST)
CASES.refusal("page_anchor", "hint-int", args=[PAGES, 7], raises="builtins.AttributeError",
              message="'int' object has no attribute 'strip'", guard=PAGE_REQUEST)
CASES.refusal("page_anchor", "hint-list", args=[PAGES, ["page 1"]], raises="builtins.AttributeError",
              message="'list' object has no attribute 'strip'", guard=PAGE_REQUEST)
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
# However long a run of blanks is, it belongs to the heading's text only when text follows it on the line.
for slug, line in (("many-blanks-before-the-text", "#" + " \t" * 200 + "Title"), ("many-blanks-after-the-text", "# Title" + " \t" * 200),
                   ("many-blanks-inside-the-text", "# A" + " \t" * 200 + "Title" + " " * 300), ("many-short-runs-inside-the-text", "#" + " a" * 200 + " Title"),
                   ("one-character-text", "# T"), ("one-character-text-and-blanks", "# T \t "),
                   ("many-blanks-then-a-carriage-return", "# Title" + " " * 300 + "\r")):
    CASES.value("section_anchor", f"heading-with-{slug}", args=[f"{line}\nbody\n# Next\nn\n", "title"])
CASES.value("section_anchor", "blanks-on-the-next-line-are-not-in-the-heading", args=["#\n  Title\nbody\n", "title"])
CASES.value("section_anchor", "heading-inside-a-code-fence-is-still-a-heading", args=["```\n# Title\n```x\n", "title"])
CASES.value("section_anchor", "heading-with-only-a-zero-width-space-does-not-match-every-hint", args=["# \u200b\nbody\n", "anything"])
# A heading whose text is empty once normalized (only blanks or soft hyphens) matches no hint, and is passed over when a real one matches.
for slug, line in (("two-blanks", "## \t"), ("many-blanks", "#" + " \t" * 200), ("a-carriage-return", "# \r"), ("a-no-break-space", "# \u00a0"),
                   ("a-soft-hyphen", "# \u00ad")):
    CASES.value("section_anchor", f"heading-of-only-{slug}-matches-no-hint", args=[f"{line}\nbody\n", "anything"])
CASES.value("section_anchor", "blank-heading-before-the-one-that-matches", args=["# \u00a0\na\n# Real\nb\n", "Real"])
CASES.value("section_anchor", "blank-heading-after-the-one-that-matches-ends-its-section", args=["# Real\nb\n# \u00a0\nc\n", "Real"])
CASES.value("section_anchor", "deeper-blank-heading-stays-in-the-section", args=["# Real\nb\n## \u00a0\nc\n# Next\nd\n", "Real"])
CASES.value("section_anchor", "blank-heading-beside-headings-that-do-not-match", args=["# Real\nb\n# \u00a0\nc\n", "none of them"])
CASES.value("section_anchor", "blank-heading-beside-two-that-match", args=["# \u00a0\na\n# Part 1\nb\n# Part 2\nc\n", "Part"])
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
CASES.value("resolve_anchor", "page-hint-that-a-heading-names", args=[FRONT, "# Page 9\nx\n", "page 9"])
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

# ----------------------------------------------------------------------------- verify_quote
# The verdict on one quote: the scope resolve_anchor locates, the quote counted inside it, and
# the quote counted over the whole body. FRONT and BODY are the resolve_anchor inputs above.
for slug, quote, hint in (
        ("whole-body", "Under heading.", None), ("whole-body-empty-hint", "Under heading.", ""),
        ("page", "Two.", "page 2"), ("page-p-dot", "Two.", "p. 2"), ("section", "Child text.", "Child"),
        ("section-with-a-child-section", "Child text.", "Heading"), ("title", "Study of Heat", "title"),
        ("case-and-space-are-folded", "under   HEADING.", None), ("line-break-in-the-quote", "Under\nheading.", None),
        ("twice-in-the-body", "Page", None), ("twice-in-the-body-at-a-page", "Page", "page 2"),
        ("elsewhere-in-the-body", "One.", "page 2"), ("on-another-page-of-a-section", "One.", "Heading"),
        ("nowhere", "Absent text.", None), ("nowhere-with-a-page", "Absent text.", "page 1"),
        ("page-that-is-missing", "Two.", "page 9"), ("section-that-is-missing", "Two.", "Zebra"),
        ("nowhere-at-a-page-that-is-missing", "Absent text.", "page 9"),
        ("section-hint-that-contains-a-heading", "Two.", "No such heading"),
        ("blank-hint", "Two.", "   "), ("quote-is-blank", "", None), ("quote-is-blank-on-a-page", "", "page 2"),
        ("quote-is-only-spaces", "   ", None)):
    CASES.value("verify_quote", f"front-and-body-{slug}", args=[FRONT, BODY, quote, hint])
# Several matches inside the located scope, and a hint that selects more than one part.
CASES.value("verify_quote", "twice-in-the-section", args=[{}, "# A\nx y x\n# B\nz\n", "x", "A"])
CASES.value("verify_quote", "twice-in-the-section-once-elsewhere", args=[{}, "# A\nx y x\n# B\nx\n", "x", "A"])
CASES.value("verify_quote", "section-heading-repeated", args=[{}, "# A\nx\n# A\ny\n", "x", "A"])
CASES.value("verify_quote", "page-marker-repeated", args=[{}, "Page 1\nx\nPage 1\ny\n", "x", "page 1"])
# A title hint reads only the front matter's title; without one the anchor is not found.
CASES.value("verify_quote", "title-missing", args=[{}, BODY, "Two.", "title"])
CASES.value("verify_quote", "title-blank", args=[{"title": "  "}, BODY, "Two.", "title"])
CASES.value("verify_quote", "title-not-text", args=[{"title": 5}, BODY, "Two.", "title"])
CASES.value("verify_quote", "title-holds-the-quote-the-body-lacks", args=[{"title": "Heat Study"}, "Body.", "Heat Study", "title"])
# Front matter is read only for a title hint.
CASES.value("verify_quote", "front-matter-none-without-a-hint", args=[None, BODY, "Two.", None])
CASES.value("verify_quote", "front-matter-none-with-a-page-hint", args=[None, BODY, "Two.", "page 2"])
# A blank heading neither gives a place to a quote nor takes one from the section the hint names.
CASES.value("verify_quote", "quote-only-under-a-blank-heading", args=[{}, "# \u00a0\nx\n", "x", "Results"])
CASES.value("verify_quote", "quote-under-the-named-heading-beside-a-blank-one", args=[{}, "# \u00a0\ny\n# Results\nx\n", "x", "Results"])
# The whole body, empty or with a line-break hyphen.
CASES.value("verify_quote", "empty-body", args=[{}, "", "x", None])
CASES.value("verify_quote", "empty-body-blank-quote", args=[{}, "", "", None])
CASES.value("verify_quote", "line-break-hyphen-in-the-body", args=[{}, "A well-\nknown fact.\n", "well-known fact", None])
CASES.value("verify_quote", "windows-line-end-inside-a-word", args=[{}, "A well-\r\nknown fact.\r\n", "wellknown fact", None])
CASES.value("verify_quote", "windows-line-ends-and-a-page", args=[{}, "Page 1\r\nOne.\r\nPage 2\r\nTwo.\r\n", "Two.", "page 2"])
CASES.value("verify_quote", "line-break-hyphen-joins-a-word", args=[{}, "A well-\nknown fact.\n", "wellknown fact", None])
CASES.value("verify_quote", "keyword-arguments", kwargs={"frontmatter": FRONT, "body": BODY, "quote": "Two.", "location_hint": "page 2"})
CASES.refusal("verify_quote", "body-none", args=[FRONT, None, "Two.", None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'count'", guard=COUNT)
CASES.refusal("verify_quote", "quote-none", args=[FRONT, BODY, None, None], raises="builtins.TypeError",
              message="count() argument 1 must be str, not None", guard=COUNT)
CASES.refusal("verify_quote", "hint-not-text", args=[FRONT, BODY, "Two.", 5], raises="builtins.TypeError",
              message="normalize() argument 2 must be str, not int", guard=NORMALIZE)
CASES.refusal("verify_quote", "title-hint-front-matter-none", args=[None, BODY, "Two.", "title"], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=TITLE)
CASES.refusal("verify_quote", "page-hint-body-none", args=[FRONT, None, "Two.", "page 2"], raises="builtins.TypeError",
              message="expected string or bytes-like object, got 'NoneType'", guard=PAGE_MARKERS)

# ----------------------------------------------------------------------------- ledger
CASES.restate("page_anchor:hint-bytes", "the page request pattern takes a run of blanks in one way only, so the text of the guard changed; guards were [[\"re.fullmatch(r\\\"(?:page|p\\\\.)[ \\\\t]*[:#-]?[ \\\\t]*(\\\\d+)\\\", location_hint.strip(), re.IGNORECASE)\", null]]")

BLANK = "withdrawn: a heading without visible text now matches no hint, so the frozen anchor no longer holds"
for vector_id in (
    "section_anchor:heading-with-two-blanks-then-nothing-matches-every-hint",
    "section_anchor:heading-with-only-many-blanks-matches-every-hint",
    "section_anchor:heading-with-only-two-blanks-matches-every-hint",
    "section_anchor:heading-with-only-a-carriage-return-matches-every-hint",
    "section_anchor:heading-with-only-a-no-break-space-matches-every-hint",
    "section_anchor:heading-with-only-a-soft-hyphen-matches-every-hint",
    "section_anchor:blank-heading-and-a-real-one-are-ambiguous",
    "section_anchor:blank-heading-and-no-real-one-gives-the-blank-section",
):
    CASES.retire(vector_id, BLANK)
RETURNS = "withdrawn: a carriage return in front of a line feed belongs to the end of the line now"
for vector_id in ("normalize_quote_text:break-crlf", "normalize_quote_text:break-crlf-dehyphenated",
                  "normalize_quote_text:break-cr-before-lf-dehyphenated", "quote_match:miss-hyphen-break-with-crlf",
                  "page_anchor:not-a-marker-crlf-terminated", "page_anchor:crlf-body-has-no-markers"):
    CASES.retire(vector_id, RETURNS)
for vector_id in ("page_anchor:not-a-marker-heading", "resolve_anchor:page-hint-not-found-is-not-retried-as-a-section"):
    CASES.retire(vector_id, "withdrawn: a heading that is nothing but the name of a page marks it where no line does")
CASES.restate("page_anchor:hint-bytes", "the pattern of a page request has a name now, so the text of the guard changed; guards were [[\"re.fullmatch(r\\\"(?:page|p\\\\.)[ \\\\t]*(?:[:#-][ \\\\t]*)?(\\\\d+)\\\", location_hint.strip(), re.IGNORECASE)\", null]]")
