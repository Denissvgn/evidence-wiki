"""Conformance cases for ``_core_bounds``: inputs and the intended outcome of each.

The stem holds the small checkers every evidence contract is built from: ``timestamp``,
``name``, ``digest``, ``exact_object``, ``bounded_list`` and ``require``, the two patterns they
use and the error they raise. Each is a pure function of its arguments. A value case names no
value; capture stores what the basis returns. A refusal case names the class reference and
message it expects and, as ``guard``, the expression or statement of the stem the exception
comes from. The vectors of every name but ``require`` were first captured from
``_evidence_authority``, which defined them before they moved here, and part of those of
``require`` from ``_temporal_contract`` and ``_market_evidence``, which had their own copies;
each keeps its id, and that stem's ledger retires it there. Comments say why an input was chosen.
"""

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from tests._conformance_cases import Cases

CASES = Cases("_core_bounds")
INVALID = "stem.EvidenceInvalid"
UTC = timezone.utc

# ----------------------------------------------------------------------------- constants
for name in ("DIGEST_RE", "NAME_RE"):
    CASES.constant(name)

CASES.exclude("EvidenceInvalid", "exception-class: every refusal vector of this stem raises it, and each records its attributes")

# ----------------------------------------------------------------------------- timestamp
TS_RE = ('not re.fullmatch(\n        r"\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}(?:\\.\\d{1,6})?(?:Z|[+-]\\d{2}:\\d{2})", value\n    )')
TS_TYPE = ("not isinstance(value, str)", 1)
TS_LENGTH = "len(value) > 40"
TS_PARSE = 'datetime.fromisoformat(value.replace("Z", "+00:00"))'
TS_UTC = 'datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)'
NO_ZONE = "timestamp_requires_explicit_timezone"
for slug, text in (("hour-twenty-four", "2026-01-02T24:00:00Z"), ("offset-minute-sixty", "2026-01-02T03:04:05+01:60"),
                   ("zulu", "2026-01-02T03:04:05Z"), ("fraction-one-digit", "2026-01-02T03:04:05.5Z"),
                   ("fraction-six-digits", "2026-01-02T03:04:05.123456Z"), ("fraction-with-offset", "2026-01-02T03:04:05.000001+05:30"),
                   ("offset-zero", "2026-01-02T03:04:05+00:00"), ("offset-negative-zero", "2026-01-02T03:04:05-00:00"),
                   ("offset-positive", "2026-01-02T03:04:05+05:30"), ("offset-negative", "2026-01-02T03:04:05-08:00"),
                   ("offset-largest-positive", "2026-01-02T03:04:05+23:59"), ("offset-largest-negative", "2026-01-02T03:04:05-23:59"),
                   ("leap-day", "2024-02-29T12:00:00Z"), ("end-of-year", "2026-12-31T23:59:59Z"),
                   ("midnight", "2026-01-01T00:00:00Z"), ("earliest", "0001-01-01T00:00:00Z"),
                   ("earliest-at-zero-offset", "0001-01-01T00:00:00+00:00"), ("earliest-with-negative-offset", "0001-01-01T00:00:00-01:00"),
                   ("latest", "9999-12-31T23:59:59.999999Z"), ("latest-with-positive-offset", "9999-12-31T23:59:59+01:00"),
                   ("offset-moves-the-day", "2026-01-01T00:30:00+01:00"), ("length-of-the-longest-form", "2026-01-02T03:04:05.123456+05:30")):
    CASES.value("timestamp", slug, args=[text])
CASES.value("timestamp", "keyword-argument", kwargs={"value": "2026-01-02T03:04:05Z"})
# Text the pattern refuses: each is one thing wrong with an otherwise good timestamp.
for slug, text in (("empty", ""), ("date-only", "2026-01-02"), ("no-zone", "2026-01-02T03:04:05"),
                   ("no-zone-with-fraction", "2026-01-02T03:04:05.123"), ("lowercase-t", "2026-01-02t03:04:05Z"),
                   ("lowercase-z", "2026-01-02T03:04:05z"), ("space-separator", "2026-01-02 03:04:05Z"),
                   ("seven-fraction-digits", "2026-01-02T03:04:05.1234567Z"), ("empty-fraction", "2026-01-02T03:04:05.Z"),
                   ("offset-without-colon", "2026-01-02T03:04:05+0100"), ("offset-one-hour-digit", "2026-01-02T03:04:05+1:00"),
                   ("offset-hour-only", "2026-01-02T03:04:05+01"), ("offset-with-seconds", "2026-01-02T03:04:05+01:00:00"),
                   ("double-zone", "2026-01-02T03:04:05ZZ"), ("zone-and-offset", "2026-01-02T03:04:05Z+00:00"),
                   ("two-digit-year", "26-01-02T03:04:05Z"), ("five-digit-year", "12026-01-02T03:04:05Z"),
                   ("one-digit-month", "2026-1-02T03:04:05Z"), ("no-seconds", "2026-01-02T03:04Z"),
                   ("compact-form", "20260102T030405Z"), ("trailing-space", "2026-01-02T03:04:05Z "),
                   ("leading-space", " 2026-01-02T03:04:05Z"), ("trailing-lf", "2026-01-02T03:04:05Z\n"),
                   ("trailing-cr", "2026-01-02T03:04:05Z\r"), ("trailing-crlf", "2026-01-02T03:04:05Z\r\n"),
                   ("leading-lf", "\n2026-01-02T03:04:05Z"), ("embedded-lf", "2026-01-02T03:04:05\nZ"),
                   ("embedded-tab", "2026-01-02\t03:04:05Z"), ("embedded-nul", "2026-01-02T03:04:05\x00Z"),
                   ("letters", "yyyy-mm-ddThh:mm:ssZ"), ("negative-year", "-001-01-02T03:04:05Z"),
                   ("plus-sign-year", "+026-01-02T03:04:05Z"), ("lone-surrogate", "2026-01-02T03:04:05Z\ud800"),
                   ("lone-surrogate-alone", "\ud800"), ("non-ascii-letter", "2026-01-02T03:04:05É"),
                   ("minus-sign-offset", "2026-01-02T03:04:05−01:00"), ("emoji", "\U0001f600")):
    CASES.refusal("timestamp", f"pattern-{slug}", args=[text], raises=INVALID, message=NO_ZONE, guard=TS_RE)
# The text is long, so the length bound refuses it first; the pattern refuses it too, so it is named as the backstop.
for slug, text in (("forty-one-characters", "2026-01-02T03:04:05.123456Z" + " " * 14), ("very-long", "x" * 1_000),
                   ("long-with-a-good-prefix", "2026-01-02T03:04:05Z" + "0" * 100)):
    CASES.refusal("timestamp", f"length-{slug}", args=[text], raises=INVALID, message=NO_ZONE, guard=TS_LENGTH,
                  backstop=TS_RE)
# Exactly 40 characters is not over the bound; only the pattern refuses it.
CASES.refusal("timestamp", "pattern-forty-characters", args=["2026-01-02T03:04:05.123456Z" + " " * 13], raises=INVALID,
              message=NO_ZONE, guard=TS_RE)
CASES.refusal("timestamp", "pattern-the-longest-form-plus-one", args=["2026-01-02T03:04:05.123456+05:30" + "0"], raises=INVALID,
              message=NO_ZONE, guard=TS_RE)
# Anything that is not text is refused before the length or the pattern is looked at.
for slug, item in (("none", None), ("int", 20260102), ("zero", 0), ("true", True), ("false", False), ("float", 1.5),
                   ("bytes", b"2026-01-02T03:04:05Z"), ("bytearray", bytearray(b"2026-01-02T03:04:05Z")),
                   ("list", ["2026-01-02T03:04:05Z"]), ("tuple", ("2026-01-02T03:04:05Z",)), ("dict", {"a": 1}),
                   ("empty-list", []), ("decimal", Decimal("1")), ("set", {"x"}),
                   ("datetime", datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)), ("path", Path("2026-01-02T03:04:05Z"))):
    CASES.refusal("timestamp", f"type-{slug}", args=[item], raises=INVALID, message=NO_ZONE, guard=TS_TYPE)
# The pattern accepts any decimal digit, so these pass it and the parser refuses them.
for slug, text in (("month-thirteen", "2026-13-02T03:04:05Z"), ("month-zero", "2026-00-02T03:04:05Z"),
                   ("day-zero", "2026-01-00T03:04:05Z"), ("day-thirty-two", "2026-01-32T03:04:05Z"),
                   ("february-thirty", "2026-02-30T03:04:05Z"), ("not-a-leap-day", "2026-02-29T03:04:05Z"),
                   ("century-not-a-leap-year", "1900-02-29T03:04:05Z"), ("minute-sixty", "2026-01-02T03:60:05Z"), ("second-sixty", "2026-01-02T03:04:60Z"),
                   ("second-sixty-one", "2026-01-02T03:04:61Z"), ("year-zero", "0000-01-02T03:04:05Z"),
                   ("offset-twenty-four-hours", "2026-01-02T03:04:05+24:00"), ("offset-negative-twenty-four-hours", "2026-01-02T03:04:05-24:00"),
                   ("offset-hundred-hours", "2026-01-02T03:04:05+99:99"),
                   ("arabic-indic-digits", "٢٠٢٦-01-02T03:04:05Z"),
                   ("fullwidth-digits", "２０２６-01-02T03:04:05Z"),
                   ("devanagari-digits-in-the-time", "2026-01-02T०३:04:05Z")):
    CASES.refusal("timestamp", f"parser-{slug}", args=[text], raises=INVALID, message="invalid_timestamp", guard=TS_PARSE)
# A time that leaves the years 1 to 9999 when it is converted to UTC is refused like any other invalid time.
for slug, text in (("first-with-positive-offset", "0001-01-01T00:00:00+01:00"), ("last-with-negative-offset", "9999-12-31T23:59:59.999999-01:00")):
    CASES.value("timestamp", f"in-range-in-utc-{slug}", args=[text.replace("T00", "T01").replace("T23", "T22")])
    CASES.refusal("timestamp", f"out-of-range-in-utc-{slug}", args=[text], raises=INVALID, message="invalid_timestamp", guard=TS_UTC)
for slug, text in (("first-by-a-minute", "0001-01-01T00:00:00+00:01"), ("first-by-the-widest-offset", "0001-01-01T23:58:59+23:59"),
                   ("last-by-a-minute", "9999-12-31T23:59:00-00:01"), ("last-by-the-widest-offset", "9999-12-31T00:01:00-23:59")):
    CASES.refusal("timestamp", f"out-of-range-in-utc-{slug}", args=[text], raises=INVALID, message="invalid_timestamp", guard=TS_UTC)

# ----------------------------------------------------------------------------- name
NAME_TYPE = ("not isinstance(value, str)", 2)
NAME_RE = "NAME_RE.fullmatch(value) is None"
BAD_NAME = "invalid_identity"
for slug, text in (("one-letter", "a"), ("one-digit", "0"), ("upper-and-lower", "AbC"), ("digits-first", "7up"),
                   ("every-allowed-punctuation", "a._:@/-"), ("with-slashes", "team/principal"), ("email-like", "a@b.c"),
                   ("colon-separated", "ns:key:1"), ("dashes", "a-b-c"), ("ends-in-punctuation", "a---"),
                   ("two-hundred-fifty-six-characters", "a" * 256), ("two-hundred-fifty-six-mixed", "A" + "._:@/-" * 42 + "z" * 3),
                   ("two-hundred-fifty-five-characters", "a" * 255), ("all-digits", "1234567890"),
                   ("digest-like", "sha256:" + "a" * 64)):
    CASES.value("name", slug, args=[text])
CASES.value("name", "keyword-argument", kwargs={"value": "principal-1"})
for slug, text in (("empty", ""), ("two-hundred-fifty-seven-characters", "a" * 257), ("very-long", "a" * 1_000),
                   ("starts-with-dot", ".a"), ("starts-with-dash", "-a"), ("starts-with-underscore", "_a"),
                   ("starts-with-colon", ":a"), ("starts-with-at", "@a"), ("starts-with-slash", "/a"),
                   ("single-dot", "."), ("space", "a b"), ("leading-space", " a"), ("trailing-space", "a "),
                   ("tab", "a\tb"), ("lf", "a\nb"), ("cr", "a\rb"), ("crlf", "a\r\nb"), ("trailing-lf", "a\n"),
                   ("trailing-cr", "a\r"), ("trailing-crlf", "a\r\n"), ("only-lf", "\n"), ("nul", "a\x00b"),
                   ("backslash", "a\\b"), ("plus", "a+b"), ("star", "a*b"), ("hash", "a#b"), ("percent", "a%b"),
                   ("question-mark", "a?b"), ("comma", "a,b"), ("semicolon", "a;b"), ("quote", 'a"b'), ("equals", "a=b"),
                   ("non-ascii-letter", "café"), ("non-ascii-first", "éa"), ("cjk", "日本"),
                   ("emoji", "a\U0001f600"), ("fullwidth-letter", "ａ"), ("arabic-indic-digit", "٢"),
                   ("zero-width-space", "a​b"), ("nonbreaking-space", "a b"), ("lone-surrogate", "a\ud800"),
                   ("lone-surrogate-alone", "\ud800"), ("delete-character", "a\x7fb")):
    CASES.refusal("name", f"text-{slug}", args=[text], raises=INVALID, message=BAD_NAME, guard=NAME_RE)
for slug, item in (("none", None), ("int", 5), ("zero", 0), ("true", True), ("float", 1.5), ("bytes", b"abc"),
                   ("bytearray", bytearray(b"abc")), ("list", ["a"]), ("tuple", ("a",)), ("dict", {"a": 1}),
                   ("empty-list", []), ("set", {"a"}), ("path", Path("a")), ("decimal", Decimal("1"))):
    CASES.refusal("name", f"type-{slug}", args=[item], raises=INVALID, message=BAD_NAME, guard=NAME_TYPE)

# ----------------------------------------------------------------------------- digest
DIGEST_TYPE = ("not isinstance(value, str)", 3)
DIGEST_RE = "DIGEST_RE.fullmatch(value) is None"
BAD_DIGEST = "invalid_digest"
HEX = "0123456789abcdef" * 4
for slug, text in (("zeros", "sha256:" + "0" * 64), ("all-hex-digits", "sha256:" + HEX), ("letters", "sha256:" + "f" * 64),
                   ("mixed", "sha256:" + "a1" * 32)):
    CASES.value("digest", slug, args=[text])
CASES.value("digest", "keyword-argument", kwargs={"value": "sha256:" + "9" * 64})
for slug, text in (("empty", ""), ("prefix-only", "sha256:"), ("no-prefix", "0" * 64), ("sixty-three-digits", "sha256:" + "0" * 63),
                   ("sixty-five-digits", "sha256:" + "0" * 65), ("very-long", "sha256:" + "0" * 1_000),
                   ("uppercase-digits", "sha256:" + "A" * 64), ("one-uppercase-digit", "sha256:" + "0" * 63 + "F"),
                   ("uppercase-prefix", "SHA256:" + "0" * 64), ("mixed-case-prefix", "Sha256:" + "0" * 64),
                   ("wrong-algorithm", "sha512:" + "0" * 64), ("sha1-prefix", "sha1:" + "0" * 64),
                   ("non-hex-letter", "sha256:" + "g" * 64), ("one-non-hex-letter", "sha256:" + "0" * 63 + "z"),
                   ("leading-space", " sha256:" + "0" * 64), ("trailing-space", "sha256:" + "0" * 64 + " "),
                   ("trailing-lf", "sha256:" + "0" * 64 + "\n"), ("trailing-cr", "sha256:" + "0" * 64 + "\r"),
                   ("trailing-crlf", "sha256:" + "0" * 64 + "\r\n"), ("embedded-lf", "sha256:\n" + "0" * 64),
                   ("embedded-tab", "sha256:" + "0" * 32 + "\t" + "0" * 31), ("embedded-nul", "sha256:" + "0" * 63 + "\x00"),
                   ("double-colon", "sha256::" + "0" * 64), ("dash-instead-of-colon", "sha256-" + "0" * 64),
                   ("fullwidth-digit", "sha256:" + "０" * 64), ("arabic-indic-digit", "sha256:" + "٠" * 64),
                   ("non-ascii-letter", "sha256:" + "0" * 63 + "é"), ("lone-surrogate", "sha256:" + "0" * 63 + "\ud800"),
                   ("emoji", "sha256:" + "0" * 63 + "\U0001f600"), ("two-digests", "sha256:" + "0" * 64 + "sha256:" + "0" * 64)):
    CASES.refusal("digest", f"text-{slug}", args=[text], raises=INVALID, message=BAD_DIGEST, guard=DIGEST_RE)
for slug, item in (("none", None), ("int", 5), ("true", True), ("float", 1.5), ("bytes", b"sha256:" + b"0" * 64),
                   ("bytearray", bytearray(b"x")), ("list", ["sha256:" + "0" * 64]), ("tuple", ("a",)), ("dict", {"a": 1}),
                   ("empty-list", []), ("set", {"a"}), ("path", Path("a")), ("decimal", Decimal("1"))):
    CASES.refusal("digest", f"type-{slug}", args=[item], raises=INVALID, message=BAD_DIGEST, guard=DIGEST_TYPE)

# ----------------------------------------------------------------------------- exact_object
OBJECT_TYPE = "not isinstance(value, dict)"
OBJECT_MISSING = "not required <= value.keys()"
OBJECT_EXTRA = "value.keys() - required - optional"
BAD_FIELDS = "invalid_object_fields"
CASES.value("exact_object", "required-only", args=[{"a": 1, "b": 2}, {"a", "b"}])
CASES.value("exact_object", "required-given-as-a-frozenset", args=[{"a": 1}, frozenset({"a"})])
CASES.value("exact_object", "empty-object-and-no-requirements", args=[{}, set()])
CASES.value("exact_object", "empty-object-and-only-optional-fields", args=[{}, set(), {"a", "b"}])
CASES.value("exact_object", "required-and-all-optional", args=[{"a": 1, "b": 2, "c": 3}, {"a"}, {"b", "c"}])
CASES.value("exact_object", "required-and-some-optional", args=[{"a": 1, "c": 3}, {"a"}, {"b", "c"}])
CASES.value("exact_object", "optional-given-as-a-frozenset", args=[{"a": 1, "b": 2}, {"a"}, frozenset({"b"})])
CASES.value("exact_object", "optional-by-keyword", args=[{"a": 1, "b": 2}, {"a"}], kwargs={"optional": {"b"}})
CASES.value("exact_object", "every-argument-by-keyword", kwargs={"value": {"a": 1}, "required": {"a"}, "optional": set()})
CASES.value("exact_object", "key-order-is-kept", args=[{"z": 1, "a": 2, "m": 3}, {"a", "m", "z"}])
CASES.value("exact_object", "values-are-not-looked-at", args=[{"a": None, "b": [1, {"c": 2}], "d": b"x"}, {"a", "b", "d"}])
CASES.value("exact_object", "non-ascii-and-line-ending-keys", args=[{"é": 1, "a\r\nb": 2, "\U0001f600": 3}, {"é", "a\r\nb", "\U0001f600"}])
CASES.value("exact_object", "lone-surrogate-key", args=[{"\ud800": 1}, {"\ud800"}])
CASES.value("exact_object", "non-text-keys-compare-by-value", args=[dict([(1, "a"), (True, "b")]), {1}])
CASES.value("exact_object", "tuple-key", args=[{(1, 2): "a"}, {(1, 2)}])
CASES.value("exact_object", "many-fields", args=[{f"k{number}": number for number in range(300)}, {f"k{number}" for number in range(300)}])
CASES.value("exact_object", "many-fields-and-optional", args=[{f"k{number}": number for number in range(300)},
                                                              {f"k{number}" for number in range(150)}, {f"k{number}" for number in range(150, 300)}])
CASES.value("exact_object", "optional-overlapping-required", args=[{"a": 1}, {"a"}, {"a"}])
for slug, item in (("none", None), ("list", [("a", 1)]), ("tuple", (("a", 1),)), ("string", "a"), ("int", 1), ("true", True),
                   ("bytes", b"a"), ("set", {"a"}), ("empty-list", []), ("float", 1.5), ("decimal", Decimal("1")),
                   ("path", Path("a")), ("datetime", datetime(2026, 1, 1))):
    CASES.refusal("exact_object", f"not-a-dict-{slug}", args=[item, {"a"}], raises=INVALID, message=BAD_FIELDS, guard=OBJECT_TYPE)
CASES.refusal("exact_object", "empty-object-with-a-requirement", args=[{}, {"a"}], raises=INVALID, message=BAD_FIELDS, guard=OBJECT_MISSING)
CASES.refusal("exact_object", "one-required-field-missing", args=[{"a": 1}, {"a", "b"}], raises=INVALID, message=BAD_FIELDS,
              guard=OBJECT_MISSING)
CASES.refusal("exact_object", "every-required-field-missing", args=[{"x": 1}, {"a", "b"}, {"x"}], raises=INVALID,
              message=BAD_FIELDS, guard=OBJECT_MISSING)
CASES.refusal("exact_object", "required-field-missing-among-optional", args=[{"b": 1}, {"a"}, {"b"}], raises=INVALID,
              message=BAD_FIELDS, guard=OBJECT_MISSING)
CASES.refusal("exact_object", "case-differs", args=[{"A": 1}, {"a"}], raises=INVALID, message=BAD_FIELDS, guard=OBJECT_MISSING, backstop=OBJECT_EXTRA)
CASES.refusal("exact_object", "trailing-space-differs", args=[{"a ": 1}, {"a"}], raises=INVALID, message=BAD_FIELDS,
              guard=OBJECT_MISSING, backstop=OBJECT_EXTRA)
CASES.refusal("exact_object", "line-ending-differs", args=[{"a\r\n": 1}, {"a"}], raises=INVALID, message=BAD_FIELDS,
              guard=OBJECT_MISSING, backstop=OBJECT_EXTRA)
CASES.refusal("exact_object", "composed-and-decomposed-differ", args=[{"é": 1}, {"é"}], raises=INVALID, message=BAD_FIELDS,
              guard=OBJECT_MISSING, backstop=OBJECT_EXTRA)
CASES.refusal("exact_object", "bool-is-not-the-text-key", args=[{True: 1}, {"True"}], raises=INVALID, message=BAD_FIELDS,
              guard=OBJECT_MISSING, backstop=OBJECT_EXTRA)
# Missing and unexpected at once: the missing check refuses first, and the unexpected one would refuse it identically.
CASES.refusal("exact_object", "missing-and-unexpected", args=[{"x": 1}, {"a"}], raises=INVALID, message=BAD_FIELDS,
              guard=OBJECT_MISSING, backstop=OBJECT_EXTRA)
CASES.refusal("exact_object", "one-unexpected-field", args=[{"a": 1, "b": 2}, {"a"}], raises=INVALID, message=BAD_FIELDS,
              guard=OBJECT_EXTRA)
CASES.refusal("exact_object", "unexpected-field-beside-optional", args=[{"a": 1, "b": 2, "c": 3}, {"a"}, {"b"}], raises=INVALID,
              message=BAD_FIELDS, guard=OBJECT_EXTRA)
CASES.refusal("exact_object", "unexpected-field-with-no-requirements", args=[{"a": 1}, set()], raises=INVALID, message=BAD_FIELDS,
              guard=OBJECT_EXTRA)
CASES.refusal("exact_object", "unexpected-non-text-key", args=[{"a": 1, 2: 3}, {"a"}], raises=INVALID, message=BAD_FIELDS,
              guard=OBJECT_EXTRA)
CASES.refusal("exact_object", "unexpected-empty-text-key", args=[{"a": 1, "": 2}, {"a"}], raises=INVALID, message=BAD_FIELDS,
              guard=OBJECT_EXTRA)
CASES.refusal("exact_object", "unexpected-lone-surrogate-key", args=[{"a": 1, "\ud800": 2}, {"a"}], raises=INVALID,
              message=BAD_FIELDS, guard=OBJECT_EXTRA)
CASES.refusal("exact_object", "optional-not-listed-as-required", args=[{"a": 1, "b": 2, "z": 3}, {"a"}, {"b"}], raises=INVALID,
              message=BAD_FIELDS, guard=OBJECT_EXTRA)
# Arguments the stem does not name: a list cannot be compared with the keys of the object, and a set of lists cannot be built.
CASES.refusal("exact_object", "required-given-as-a-list", args=[{"a": 1}, ["a"]], raises="builtins.TypeError",
              message="'<=' not supported between instances of 'list' and 'dict_keys'", guard=OBJECT_MISSING)
CASES.refusal("exact_object", "required-is-none", args=[{"a": 1}, None], raises="builtins.TypeError",
              message="'<=' not supported between instances of 'NoneType' and 'dict_keys'", guard=OBJECT_MISSING)
CASES.refusal("exact_object", "optional-is-none", args=[{"a": 1, "b": 2}, {"a"}, None], raises="builtins.TypeError",
              message="unsupported operand type(s) for -: 'set' and 'NoneType'", guard=OBJECT_EXTRA)
CASES.refusal("exact_object", "optional-given-as-a-list", args=[{"a": 1, "b": 2}, {"a"}, ["b"]], raises="builtins.TypeError",
              message="unsupported operand type(s) for -: 'set' and 'list'", guard=OBJECT_EXTRA)

# ----------------------------------------------------------------------------- bounded_list
LIST_TYPE = "not isinstance(value, list)"
LIST_BOUND = "minimum <= len(value) <= maximum"
BAD_BOUND = "invalid_list_bound"
CASES.value("bounded_list", "empty", args=[[]])
CASES.value("bounded_list", "one-item", args=[[1]])
CASES.value("bounded_list", "mixed-items-are-not-looked-at", args=[[None, "a\r\nb", b"x", {"k": [1]}, 1.5, True]])
CASES.value("bounded_list", "at-the-default-maximum", args=[list(range(256))])
CASES.value("bounded_list", "keyword-argument", kwargs={"value": [1, 2]})
CASES.value("bounded_list", "maximum-by-keyword", args=[[1, 2, 3]], kwargs={"maximum": 3})
CASES.value("bounded_list", "minimum-and-maximum-by-keyword", args=[[1, 2]], kwargs={"minimum": 2, "maximum": 2})
CASES.value("bounded_list", "keywords-in-the-other-order", args=[[1, 2]], kwargs={"maximum": 5, "minimum": 1})
CASES.value("bounded_list", "empty-with-maximum-zero", args=[[]], kwargs={"maximum": 0})
CASES.value("bounded_list", "empty-at-the-minimum-zero", args=[[]], kwargs={"minimum": 0})
CASES.value("bounded_list", "at-the-minimum", args=[[1, 2, 3]], kwargs={"minimum": 3, "maximum": 10})
CASES.value("bounded_list", "above-the-minimum", args=[[1, 2, 3, 4]], kwargs={"minimum": 3, "maximum": 10})
CASES.value("bounded_list", "at-a-maximum-of-one", args=[["only"]], kwargs={"maximum": 1})
CASES.value("bounded_list", "at-a-large-maximum", args=[list(range(300))], kwargs={"maximum": 300})
CASES.value("bounded_list", "negative-minimum-lets-empty-pass", args=[[]], kwargs={"minimum": -5})
CASES.value("bounded_list", "float-bounds-compare-as-numbers", args=[[1, 2]], kwargs={"minimum": 1.5, "maximum": 2.5})
CASES.value("bounded_list", "bool-bounds-compare-as-integers", args=[[1]], kwargs={"minimum": True, "maximum": True})
CASES.value("bounded_list", "decimal-bounds-compare-as-numbers", args=[[1, 2]], kwargs={"minimum": Decimal("2"), "maximum": Decimal("2")})
CASES.value("bounded_list", "huge-maximum", args=[[1]], kwargs={"maximum": 10**30})
CASES.value("bounded_list", "huge-negative-minimum", args=[[1]], kwargs={"minimum": -(10**30)})
CASES.value("bounded_list", "nested-lists-count-once", args=[[[1, 2, 3], [4]]], kwargs={"maximum": 2})
for slug, item in (("none", None), ("tuple", (1, 2)), ("empty-tuple", ()), ("string", "ab"), ("bytes", b"ab"), ("dict", {"a": 1}),
                   ("set", {1}), ("int", 3), ("true", True), ("float", 1.5), ("bytearray", bytearray(b"ab")),
                   ("frozenset", frozenset({1})), ("path", Path("a")), ("decimal", Decimal("1"))):
    CASES.refusal("bounded_list", f"not-a-list-{slug}", args=[item], raises=INVALID, message=BAD_BOUND, guard=LIST_TYPE)
CASES.refusal("bounded_list", "one-over-the-default-maximum", args=[list(range(257))], raises=INVALID, message=BAD_BOUND,
              guard=LIST_BOUND)
CASES.refusal("bounded_list", "one-over-a-maximum", args=[[1, 2, 3, 4]], kwargs={"maximum": 3}, raises=INVALID,
              message=BAD_BOUND, guard=LIST_BOUND)
CASES.refusal("bounded_list", "one-over-a-maximum-of-zero", args=[[1]], kwargs={"maximum": 0}, raises=INVALID,
              message=BAD_BOUND, guard=LIST_BOUND)
CASES.refusal("bounded_list", "one-over-a-large-maximum", args=[list(range(301))], kwargs={"maximum": 300}, raises=INVALID,
              message=BAD_BOUND, guard=LIST_BOUND)
CASES.refusal("bounded_list", "empty-below-the-minimum", args=[[]], kwargs={"minimum": 1}, raises=INVALID, message=BAD_BOUND,
              guard=LIST_BOUND)
CASES.refusal("bounded_list", "one-below-the-minimum", args=[[1, 2]], kwargs={"minimum": 3, "maximum": 10}, raises=INVALID,
              message=BAD_BOUND, guard=LIST_BOUND)
CASES.refusal("bounded_list", "minimum-above-maximum-and-length-between", args=[[1, 2, 3]], kwargs={"minimum": 4, "maximum": 2},
              raises=INVALID, message=BAD_BOUND, guard=LIST_BOUND)
CASES.refusal("bounded_list", "minimum-above-maximum-at-the-minimum", args=[[1, 2]], kwargs={"minimum": 2, "maximum": 1},
              raises=INVALID, message=BAD_BOUND, guard=LIST_BOUND)
CASES.refusal("bounded_list", "negative-maximum", args=[[]], kwargs={"maximum": -1}, raises=INVALID, message=BAD_BOUND,
              guard=LIST_BOUND)
CASES.refusal("bounded_list", "float-minimum-above-the-length", args=[[1]], kwargs={"minimum": 1.5}, raises=INVALID,
              message=BAD_BOUND, guard=LIST_BOUND)
CASES.refusal("bounded_list", "float-maximum-below-the-length", args=[[1, 2]], kwargs={"maximum": 1.5}, raises=INVALID,
              message=BAD_BOUND, guard=LIST_BOUND)
CASES.refusal("bounded_list", "nan-maximum", args=[[1]], kwargs={"maximum": float("nan")}, raises=INVALID, message=BAD_BOUND,
              guard=LIST_BOUND)
CASES.refusal("bounded_list", "nan-minimum", args=[[]], kwargs={"minimum": float("nan")}, raises=INVALID, message=BAD_BOUND,
              guard=LIST_BOUND)
CASES.refusal("bounded_list", "maximum-is-text", args=[[1]], kwargs={"maximum": "3"}, raises="builtins.TypeError",
              message="'<=' not supported between instances of 'int' and 'str'", guard=LIST_BOUND)
CASES.refusal("bounded_list", "maximum-is-none", args=[[1]], kwargs={"maximum": None}, raises="builtins.TypeError",
              message="'<=' not supported between instances of 'int' and 'NoneType'", guard=LIST_BOUND)
CASES.refusal("bounded_list", "minimum-is-none", args=[[1]], kwargs={"minimum": None}, raises="builtins.TypeError",
              message="'<=' not supported between instances of 'NoneType' and 'int'", guard=LIST_BOUND)
CASES.refusal("bounded_list", "minimum-is-text", args=[[1]], kwargs={"minimum": "0"}, raises="builtins.TypeError",
              message="'<=' not supported between instances of 'str' and 'int'", guard=LIST_BOUND)


# ----------------------------------------------------------------------------- require
# A condition is judged by its truth value alone; the reason is handed to the error as it is.
REQUIRE = "not condition"
for slug, condition in (("true", True), ("one", 1), ("text", "x"), ("non-empty-list", [0]), ("non-empty-dict", {"a": None}),
                        ("negative-one", -1), ("nan-is-true", float("nan"))):
    CASES.value("require", f"holds-{slug}", args=[condition, "strict_schema_shape_invalid"])
CASES.value("require", "reason-is-not-looked-at-when-the-condition-holds", args=[True, None])
for slug, condition in (("false", False), ("zero", 0), ("negative-zero", -0.0), ("empty-text", ""), ("empty-list", []),
                        ("empty-dict", {}), ("none", None), ("empty-tuple", ()), ("decimal-zero", Decimal("0"))):
    CASES.refusal("require", f"fails-{slug}", args=[condition, "invalid_list_bound"], raises=INVALID,
                  message="invalid_list_bound", guard=REQUIRE)
CASES.refusal("require", "keyword-arguments-fail", kwargs={"reason": "invalid_digest", "condition": False}, raises=INVALID,
              message="invalid_digest", guard=REQUIRE)
# The reason becomes the error's only argument, whatever it is.
for slug, reason, message in (("empty", "", ""), ("crlf", "a\r\nb", "a\r\nb"), ("non-ascii", "café 日本", "café 日本"),
                              ("lone-surrogate", "a\ud800", "a\ud800"), ("number", 7, "7"), ("none", None, "None"),
                              ("list", ["a", 1], "['a', 1]")):
    CASES.refusal("require", f"reason-{slug}", args=[False, reason], raises=INVALID, message=message, guard=REQUIRE)
# The vectors below were first captured from _temporal_contract, whose own copy of require had the same body.
for slug, condition in (("true", True), ("one", 1), ("text", "x"), ("list", [0]), ("dict", {"": 0}), ("tuple", (None,)),
                        ("minus-one", -1), ("float", 0.5), ("bytes", b"0"), ("object-instance", ValueError("x")),
                        ("false-text", "False")):
    CASES.value("require", f"truthy-{slug}", args=[condition, "reason"])
for slug, condition in (("false", False), ("zero", 0), ("none", None), ("empty-text", ""), ("empty-list", []), ("empty-dict", {}),
                        ("empty-tuple", ()), ("zero-float", 0.0), ("negative-zero", -0.0), ("empty-bytes", b""), ("empty-set", set())):
    CASES.refusal("require", f"falsy-{slug}", args=[condition, "named_reason"], raises=INVALID, message="named_reason", guard=REQUIRE)
CASES.refusal("require", "reason-with-text-of-every-kind", args=[False, "café\r\n\t\U0001f600\ud800"], raises=INVALID,
              message="café\r\n\t\U0001f600\ud800", guard=REQUIRE)
CASES.refusal("require", "empty-reason", args=[False, ""], raises=INVALID, message="", guard=REQUIRE)
CASES.refusal("require", "reason-is-not-text", args=[False, 5], raises=INVALID, message="5", guard=REQUIRE)
CASES.refusal("require", "reason-is-none", args=[False, None], raises=INVALID, message="None", guard=REQUIRE)
CASES.value("require", "keyword-arguments", kwargs={"condition": True, "reason": "x"})
CASES.refusal("require", "keyword-arguments-refused", kwargs={"condition": False, "reason": "x"}, raises=INVALID, message="x", guard=REQUIRE)

CASES.restate("require:keyword-arguments",
              "two vectors had this id: it now has the input of the one that moved here from _temporal_contract, whose reason is x "
              "where this stem's was invalid_digest; the condition holds in both, so neither reason is read")
# The vectors below were first captured from _market_evidence, whose own copy of require had the same body.
CASES.value("require", "true-passes", args=[True, "r"])
CASES.value("require", "truthy-int-passes", args=[1, "r"])
CASES.value("require", "empty-reason-is-not-checked", args=[True, ""])
CASES.refusal("require", "false-refuses-with-the-reason", args=[False, "some_reason"], raises=INVALID, message="some_reason", guard="raise EvidenceInvalid(reason)")
CASES.refusal("require", "zero-refuses", args=[0, "zero"], raises=INVALID, message="zero", guard="raise EvidenceInvalid(reason)")
CASES.refusal("require", "none-refuses", args=[None, "none"], raises=INVALID, message="none", guard="raise EvidenceInvalid(reason)")
CASES.refusal("require", "empty-string-refuses", args=["", "empty"], raises=INVALID, message="empty", guard="raise EvidenceInvalid(reason)")

# ----------------------------------------------------------------------------- ledger
OUT_OF_RANGE = "withdrawn: a time outside the years 1 to 9999 in UTC is now refused as an invalid time, so the frozen OverflowError no longer holds"
for vector_id in (
    "timestamp:conversion-earliest-pushed-back",
    "timestamp:conversion-earliest-pushed-back-a-day",
    "timestamp:conversion-latest-pushed-forward",
    "timestamp:conversion-latest-pushed-forward-an-hour",
):
    CASES.retire(vector_id, OUT_OF_RANGE)
