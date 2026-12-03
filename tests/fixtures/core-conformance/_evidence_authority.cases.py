"""Conformance cases for ``_evidence_authority``: inputs and the intended outcome of each.

The small checkers (``timestamp``, ``name``, ``digest``, ``exact_object``, ``bounded_list``),
the observation builder and the policy summary are pure functions of their arguments. So is
the verifier of an authenticated envelope: with no host bridge loaded the question of which
controllers may sign is answered without reading anything, so correctly signed receipts
(authenticated, or refused at any later check) are covered by value vectors, and only the
refusal that a host bridge can make is declared unreached as stateful. The loader of the
host trust policy reads the policy from a file after its first three statements; it is
covered up to that point only, and what lies beyond is declared unreached as effectful. The
function that reads the trust file is excluded. A value case names no value; capture stores what the basis returns. A refusal
case names the class reference and message it expects and, as ``guard``, the expression or
statement of the stem the exception comes from. Inputs that need a digest or a
signature are built here from the bytes the stem documents, never copied from a vector.
Comments say why an input was chosen.
"""

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from tests._conformance_cases import Cases

CASES = Cases("_evidence_authority")
INVALID = "stem.EvidenceInvalid"
UTC = timezone.utc


def cid(domain, value):
    """The content identity the stem documents, built from the standard library alone."""
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return "sha256:" + hashlib.sha256(domain.encode("utf-8") + b"\x00" + (text + "\n").encode("utf-8")).hexdigest()


def size(value):
    return len((json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8"))


# ----------------------------------------------------------------------------- constants
for name in ("TRUST_SCHEMA", "AUTH_SCHEMA", "TRUST_ENV", "MAX_TRUST_BYTES", "DIGEST_RE", "NAME_RE", "ROLES"):
    CASES.constant(name)

CASES.exclude("EvidenceInvalid", "exception-class: every refusal vector of this stem raises it, and each records its attributes")

# ----------------------------------------------------------------------------- timestamp
TS_RE = ('not re.fullmatch(\n        r"\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}(?:\\.\\d{1,6})?(?:Z|[+-]\\d{2}:\\d{2})", value\n    )')
TS_TYPE = ("not isinstance(value, str)", 1)
TS_LENGTH = "len(value) > 40"
TS_PARSE = 'datetime.fromisoformat(value.replace("Z", "+00:00"))'
TS_UTC = "parsed.astimezone(timezone.utc)"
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
# The parsed time is converted to UTC outside the try block, so a time that leaves the supported years escapes as it is.
for slug, text in (("earliest-pushed-back", "0001-01-01T00:00:00+00:01"), ("earliest-pushed-back-a-day", "0001-01-01T12:00:00+13:00"),
                   ("latest-pushed-forward", "9999-12-31T23:59:59-00:01"), ("latest-pushed-forward-an-hour", "9999-12-31T23:59:59.999999-01:00")):
    CASES.refusal("timestamp", f"conversion-{slug}", args=[text], raises="builtins.OverflowError",
                  message="date value out of range", guard=TS_UTC)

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

# ----------------------------------------------------------------------------- observed_execution
STARTED = "2026-01-02T03:04:05Z"
FINISHED = "2026-01-02T03:04:06Z"
EARLIER = "2026-01-02T03:04:04Z"
SINCE = "timestamp(finished_at) < timestamp(started_at)"
EXIT = "type(exit_code) is not int"
BOUND = "len(canonical_bytes(value)) > 65000"
CANONICAL = "canonical_bytes(value)"


def run(**changes):
    return {"operation": "evaluate", "basis": {"b": 1}, "result": {"r": [1, 2]}, "started_at": STARTED,
            "finished_at": FINISHED, "exit_code": 0, **changes}


def padded(target, character="x", where="result"):
    """A result whose observation is exactly ``target`` canonical bytes long, built from the bytes the stem documents."""
    fixed = {"schema_version": "evidence-execution-observation/v1", "operation": "evaluate", "basis": {"b": 1}, "result": {"r": [1, 2]},
             "started_at": STARTED, "finished_at": FINISHED, "exit_code": 0, "trust": "local_observation", "authenticated": False}
    fixed[where] = {"pad": ""}
    room = target - size(fixed)
    width = len(character.encode("utf-8"))
    # Only the end is made of the wide character: the edge is where the byte count meets the bound, not the whole text.
    wide = min(room // width, 16)
    return {"pad": "x" * (room - wide * width) + character * wide}


CASES.value("observed_execution", "plain", kwargs=run())
CASES.value("observed_execution", "empty-basis-and-result", kwargs=run(basis={}, result={}))
CASES.value("observed_execution", "finished-the-same-instant", kwargs=run(finished_at=STARTED))
CASES.value("observed_execution", "finished-one-microsecond-later", kwargs=run(started_at="2026-01-02T03:04:05.000000Z",
                                                                                finished_at="2026-01-02T03:04:05.000001Z"))
CASES.value("observed_execution", "same-instant-written-with-an-offset", kwargs=run(started_at="2026-01-02T03:04:05Z",
                                                                                     finished_at="2026-01-02T04:04:05+01:00"))
CASES.value("observed_execution", "later-instant-with-an-earlier-looking-text", kwargs=run(started_at="2026-01-02T03:04:05Z",
                                                                                            finished_at="2026-01-02T00:04:06-04:00"))
CASES.value("observed_execution", "timestamps-are-kept-as-written", kwargs=run(started_at="2026-01-02T03:04:05.5+00:00",
                                                                                finished_at="2026-01-02T03:04:07.250000-00:00"))
CASES.value("observed_execution", "exit-code-nonzero", kwargs=run(exit_code=1))
CASES.value("observed_execution", "exit-code-negative", kwargs=run(exit_code=-9))
CASES.value("observed_execution", "exit-code-large", kwargs=run(exit_code=2**40))
CASES.value("observed_execution", "operation-one-letter", kwargs=run(operation="a"))
CASES.value("observed_execution", "operation-with-punctuation", kwargs=run(operation="ns:op@1/x-y._z"))
CASES.value("observed_execution", "operation-longest-name", kwargs=run(operation="o" * 256))
CASES.value("observed_execution", "positional-and-keyword-order", kwargs={"exit_code": 3, "finished_at": FINISHED, "started_at": STARTED,
                                                                          "result": {"z": 1, "a": 2}, "basis": {"y": 1, "b": 2},
                                                                          "operation": "evaluate"})
CASES.value("observed_execution", "nested-basis-and-result", kwargs=run(basis={"a": [{"b": [None, True, 1.5, "é"]}]},
                                                                         result={"z": {"y": {"x": []}}, "a": 0}))
CASES.value("observed_execution", "text-with-line-endings", kwargs=run(basis={"text": "a\r\nb\nc\rd\te"}, result={"text": "é\U0001f600 "}))
CASES.value("observed_execution", "key-order-does-not-change-the-identity", kwargs=run(basis={"b": 1, "a": 2}, result={"d": 1, "c": 2}))
CASES.value("observed_execution", "key-order-does-not-change-the-identity-reversed", kwargs=run(basis={"a": 2, "b": 1}, result={"c": 2, "d": 1}))
CASES.value("observed_execution", "basis-need-not-be-a-dict", kwargs=run(basis=[1, 2], result="done"))
CASES.value("observed_execution", "basis-and-result-none", kwargs=run(basis=None, result=None))
CASES.value("observed_execution", "numbers-in-the-result", kwargs=run(result={"int": 1, "float": 1.0, "bool": True, "neg": -0.0, "big": 10**30}))
CASES.value("observed_execution", "at-the-size-bound-in-four-byte-characters", kwargs=run(result=padded(65000, "\U0001f600")))
EXECUTION_BOUND = "execution_observation_bound"
EXECUTION_INVALID = "execution_observation_invalid"
# The basis counts towards the bound as well as the result.
CASES.refusal("observed_execution", "one-over-the-size-bound-with-the-text-in-the-basis", kwargs=run(basis=padded(65001, where="basis")),
              raises=INVALID, message=EXECUTION_BOUND, guard=BOUND)
CASES.refusal("observed_execution", "one-over-the-size-bound-in-four-byte-characters", kwargs=run(result=padded(65001, "\U0001f600")),
              raises=INVALID, message=EXECUTION_BOUND, guard=BOUND)
CASES.refusal("observed_execution", "finished-one-second-before-started", kwargs=run(finished_at=EARLIER), raises=INVALID,
              message=EXECUTION_INVALID, guard=SINCE)
CASES.refusal("observed_execution", "finished-one-microsecond-before-started", kwargs=run(started_at="2026-01-02T03:04:05.000001Z",
                                                                                           finished_at="2026-01-02T03:04:05.000000Z"),
              raises=INVALID, message=EXECUTION_INVALID, guard=SINCE)
CASES.refusal("observed_execution", "finished-earlier-though-the-text-looks-later", kwargs=run(started_at="2026-01-02T03:04:05Z",
                                                                                               finished_at="2026-01-02T04:04:04+01:00"),
              raises=INVALID, message=EXECUTION_INVALID, guard=SINCE)
CASES.refusal("observed_execution", "finished-years-before-started", kwargs=run(started_at="9999-12-31T23:59:59Z",
                                                                                finished_at="0001-01-01T00:00:00Z"),
              raises=INVALID, message=EXECUTION_INVALID, guard=SINCE)
for slug, code in (("true", True), ("false", False), ("float", 0.0), ("text", "0"), ("none", None), ("bytes", b"0"),
                   ("decimal", Decimal("0")), ("list", [0])):
    CASES.refusal("observed_execution", f"exit-code-{slug}", kwargs=run(exit_code=code), raises=INVALID,
                  message=EXECUTION_INVALID, guard=EXIT)
# Both the order of the times and the exit code are wrong: the first check refuses, the second would refuse the same way.
CASES.refusal("observed_execution", "finished-before-started-and-exit-code-text", kwargs=run(finished_at=EARLIER, exit_code="1"),
              raises=INVALID, message=EXECUTION_INVALID, guard=SINCE, backstop=EXIT)
for slug, text in (("empty", ""), ("space", "a b"), ("leading-dot", ".a"), ("lf", "a\nb"), ("trailing-lf", "a\n"), ("crlf", "a\r\nb"),
                   ("non-ascii", "é"), ("lone-surrogate", "a\ud800"), ("two-hundred-fifty-seven", "o" * 257)):
    CASES.refusal("observed_execution", f"operation-{slug}", kwargs=run(operation=text), raises=INVALID, message=BAD_NAME,
                  guard=NAME_RE)
for slug, item in (("none", None), ("int", 1), ("bytes", b"evaluate"), ("list", ["evaluate"])):
    CASES.refusal("observed_execution", f"operation-type-{slug}", kwargs=run(operation=item), raises=INVALID, message=BAD_NAME,
                  guard=NAME_TYPE)
# The operation is checked before the times, and the times before the exit code.
CASES.refusal("observed_execution", "operation-before-times", kwargs=run(operation="", started_at="never", finished_at="never"),
              raises=INVALID, message=BAD_NAME, guard=NAME_RE)
CASES.refusal("observed_execution", "started-is-not-a-timestamp", kwargs=run(started_at="2026-01-02"), raises=INVALID, message=NO_ZONE,
              guard=TS_RE)
CASES.refusal("observed_execution", "finished-is-not-a-timestamp", kwargs=run(finished_at="2026-01-02T03:04:06"), raises=INVALID,
              message=NO_ZONE, guard=TS_RE)
CASES.refusal("observed_execution", "finished-is-not-text", kwargs=run(finished_at=None), raises=INVALID, message=NO_ZONE,
              guard=TS_TYPE)
CASES.refusal("observed_execution", "started-is-not-text", kwargs=run(started_at=20260102), raises=INVALID, message=NO_ZONE,
              guard=TS_TYPE)
CASES.refusal("observed_execution", "finished-is-not-a-date", kwargs=run(finished_at="2026-02-30T03:04:06Z"), raises=INVALID,
              message="invalid_timestamp", guard=TS_PARSE)
CASES.refusal("observed_execution", "started-is-not-a-date", kwargs=run(started_at="2026-13-01T03:04:05Z"), raises=INVALID,
              message="invalid_timestamp", guard=TS_PARSE)
CASES.refusal("observed_execution", "finished-out-of-range-in-utc", kwargs=run(finished_at="0001-01-01T00:00:00+00:01"),
              raises="builtins.OverflowError", message="date value out of range", guard=TS_UTC)
CASES.refusal("observed_execution", "started-out-of-range-in-utc", kwargs=run(started_at="9999-12-31T23:59:59-00:01"),
              raises="builtins.OverflowError", message="date value out of range", guard=TS_UTC)
# What cannot be written as canonical JSON is refused by the writer, as it is.
CASES.refusal("observed_execution", "basis-holds-nan", kwargs=run(basis={"x": float("nan")}), raises="builtins.ValueError",
              message="Out of range float values are not JSON compliant: nan", guard=CANONICAL)
CASES.refusal("observed_execution", "result-holds-infinity", kwargs=run(result={"x": [float("inf")]}), raises="builtins.ValueError",
              message="Out of range float values are not JSON compliant: inf", guard=CANONICAL)
CASES.refusal("observed_execution", "result-holds-a-set", kwargs=run(result={"x": {1}}), raises="builtins.TypeError",
              message="Object of type set is not JSON serializable", guard=CANONICAL)
CASES.refusal("observed_execution", "basis-holds-bytes", kwargs=run(basis=b"x"), raises="builtins.TypeError",
              message="Object of type bytes is not JSON serializable", guard=CANONICAL)
CASES.refusal("observed_execution", "result-holds-a-decimal", kwargs=run(result=Decimal("1")), raises="builtins.TypeError",
              message="Object of type Decimal is not JSON serializable", guard=CANONICAL)
CASES.refusal("observed_execution", "result-holds-a-path", kwargs=run(result=Path("a")), raises="builtins.TypeError",
              message="Object of type PosixPath is not JSON serializable", guard=CANONICAL)
CASES.refusal("observed_execution", "result-keys-of-two-kinds", kwargs=run(result={1: "a", "b": "c"}), raises="builtins.TypeError",
              message="'<' not supported between instances of 'str' and 'int'", guard=CANONICAL)
CASES.refusal("observed_execution", "basis-holds-a-lone-surrogate", kwargs=run(basis="\ud800"), raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\ud800' in position 32: surrogates not allowed",
              guard=CANONICAL)
CASES.refusal("observed_execution", "result-holds-an-integer-over-the-digit-limit", kwargs=run(result=10**4300),
              raises="builtins.ValueError",
              message="Exceeds the limit (4300 digits) for integer string conversion; use sys.set_int_max_str_digits() to increase the limit",
              guard=CANONICAL)
CASES.value("observed_execution", "result-holds-an-integer-at-the-digit-limit", kwargs=run(result=10**4299))

# ----------------------------------------------------------------------------- authority_basis
BASIS_POLICY = ('trust["policy"]', 1)
BASIS_RETURN = ('return {"policy_id": policy["policy_id"], "policy_revision": policy["policy_revision"],\n'
                '            "content_hash": trust["content_hash"], "expires_at": policy["expires_at"]}')


def trust_policy(**changes):
    policy = {"policy_id": "policy-1", "policy_revision": "rev-1", "not_before": "2025-12-31T00:00:00Z",
              "expires_at": "2026-02-01T00:00:00Z",
              "principals": {"alice": {"controller": "ctl-1", "roles": ["evaluator", "generator"], "keys": {"key-1": "ab" * 32}}},
              "revoked_keys": [], "revoked_envelopes": []}
    policy.update(changes)
    return policy


def trust(**changes):
    return {"policy": trust_policy(**changes), "content_hash": "sha256:" + "1" * 64}


CASES.value("authority_basis", "whole-policy", args=[trust()])
CASES.value("authority_basis", "keys-are-not-returned", args=[{"policy": {"policy_id": "p", "policy_revision": "r", "expires_at": "e",
                                                                          "principals": {"alice": {"keys": {"k": "00" * 32}}}},
                                                               "content_hash": "h"}])
CASES.value("authority_basis", "values-are-not-checked", args=[{"policy": {"policy_id": None, "policy_revision": 7, "expires_at": [1]},
                                                                "content_hash": b"x"}])
CASES.value("authority_basis", "text-values", args=[{"policy": {"policy_id": "café\r\n", "policy_revision": "\U0001f600",
                                                                "expires_at": "\ud800"}, "content_hash": "a\nb"}])
CASES.value("authority_basis", "key-order-of-the-result-is-fixed", args=[{"content_hash": "h", "policy": {"expires_at": "e", "policy_revision": "r", "policy_id": "p"}}])
CASES.value("authority_basis", "empty-text-values", args=[{"policy": {"policy_id": "", "policy_revision": "", "expires_at": ""}, "content_hash": ""}])
CASES.value("authority_basis", "keyword-argument", kwargs={"trust": trust()})
CASES.refusal("authority_basis", "no-policy", args=[{"content_hash": "h"}], raises="builtins.KeyError", message="'policy'",
              guard=BASIS_POLICY)
CASES.refusal("authority_basis", "empty-trust", args=[{}], raises="builtins.KeyError", message="'policy'", guard=BASIS_POLICY)
CASES.refusal("authority_basis", "trust-is-none", args=[None], raises="builtins.TypeError",
              message="'NoneType' object is not subscriptable", guard=BASIS_POLICY)
CASES.refusal("authority_basis", "trust-is-a-list", args=[[1]], raises="builtins.TypeError",
              message="list indices must be integers or slices, not str", guard=BASIS_POLICY)
CASES.refusal("authority_basis", "trust-is-text", args=["policy"], raises="builtins.TypeError",
              message="string indices must be integers, not 'str'", guard=BASIS_POLICY)
CASES.refusal("authority_basis", "policy-is-none", args=[{"policy": None, "content_hash": "h"}], raises="builtins.TypeError",
              message="'NoneType' object is not subscriptable", guard=BASIS_RETURN)
CASES.refusal("authority_basis", "policy-is-empty", args=[{"policy": {}, "content_hash": "h"}], raises="builtins.KeyError",
              message="'policy_id'", guard='policy["policy_id"]')
CASES.refusal("authority_basis", "no-revision", args=[{"policy": {"policy_id": "p", "expires_at": "e"}, "content_hash": "h"}],
              raises="builtins.KeyError", message="'policy_revision'", guard='policy["policy_revision"]')
CASES.refusal("authority_basis", "no-content-hash", args=[{"policy": {"policy_id": "p", "policy_revision": "r", "expires_at": "e"}}],
              raises="builtins.KeyError", message="'content_hash'", guard='trust["content_hash"]')
CASES.refusal("authority_basis", "no-expiry", args=[{"policy": {"policy_id": "p", "policy_revision": "r"}, "content_hash": "h"}],
              raises="builtins.KeyError", message="'expires_at'", guard=('policy["expires_at"]', 2))
CASES.refusal("authority_basis", "first-missing-field-is-the-one-named", args=[{"policy": {}}], raises="builtins.KeyError",
              message="'policy_id'", guard='policy["policy_id"]')

# ----------------------------------------------------------------------------- verify_attestation
NOW = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
PAYLOAD = {"claim": "x", "n": [1, 2]}
PAYLOAD_ID = cid("evidence-authenticated-payload/v1", PAYLOAD)
ZERO_SIGNATURE = "0" * 64


def auth(**changes):
    value = {"schema_version": "evidence-authentication/v1", "scheme": "hmac-sha256", "principal": "alice", "key_id": "key-1",
             "role": "evaluator", "policy_id": "policy-1", "policy_revision": "rev-1", "issued_at": "2026-01-01T00:00:00Z",
             "expires_at": "2026-01-02T00:00:00Z", "signature": ZERO_SIGNATURE}
    value.update(changes)
    return value


def envelope(payload=PAYLOAD, **changes):
    return {"payload": payload, "authentication": auth(**changes)}


def verify(slug, env, role="evaluator", host=..., now=NOW):
    CASES.value("verify_attestation", slug, args=[env, role, trust() if host is ... else host, now])


# What the envelope looks like before any authentication is read.
verify("authentication-absent", {"payload": PAYLOAD})
verify("authentication-none", {"payload": PAYLOAD, "authentication": None})
verify("payload-is-empty", {"payload": {}})
verify("payload-with-text-of-every-kind", {"payload": {"t": "a\r\nb\nc\rd", "u": "é\U0001f600", "n": None, "f": 1.5}})
verify("authentication-absent-and-no-trust", {"payload": PAYLOAD}, host=None)
verify("authentication-absent-and-no-role", {"payload": PAYLOAD}, role=None)
verify("authentication-absent-key-order", {"payload": {"b": 1, "a": 2}})
for slug, env in (("not-a-dict", [PAYLOAD]), ("none", None), ("text", "payload"), ("empty", {}), ("no-payload", {"authentication": auth()}),
                  ("extra-field", {"payload": PAYLOAD, "authentication": None, "x": 1}), ("only-extra-field", {"x": 1}),
                  ("tuple", (PAYLOAD,)), ("capitalised-payload", {"Payload": PAYLOAD})):
    verify(f"envelope-{slug}", env)
for slug, item in (("none", None), ("list", [1]), ("text", "x"), ("int", 1), ("tuple", ()), ("true", True)):
    verify(f"payload-{slug}", {"payload": item})
# The payload is hashed before it is looked at any further, so a payload JSON cannot write is a failed authentication.
for slug, item in (("nan", {"x": float("nan")}), ("infinity", {"x": float("inf")}), ("set", {"x": {1}}), ("bytes", {"x": b"a"}),
                   ("decimal", {"x": Decimal("1")}), ("mixed-key-kinds", {1: "a", "b": "c"}), ("lone-surrogate", {"x": "\ud800"}),
                   ("non-text-key", {(1, 2): 1}), ("huge-integer", {"x": 10**4300})):
    verify(f"payload-cannot-be-written-{slug}", {"payload": item, "authentication": auth()})
verify("payload-integer-at-the-digit-limit", {"payload": {"x": 10**4299}})
# Every part of the authentication is closed.
base_fields = list(auth())
for field in base_fields:
    missing = auth()
    del missing[field]
    verify(f"authentication-lacks-{field.replace('_', '-')}", {"payload": PAYLOAD, "authentication": missing})
verify("authentication-has-an-extra-field", {"payload": PAYLOAD, "authentication": {**auth(), "extra": 1}})
verify("authentication-is-empty", {"payload": PAYLOAD, "authentication": {}})
for slug, item in (("list", [1]), ("text", "x"), ("int", 0), ("true", True), ("empty-list", [])):
    verify(f"authentication-{slug}", {"payload": PAYLOAD, "authentication": item})
# Contract, scheme and role.
verify("schema-version-other", envelope(schema_version="evidence-authentication/v2"))
verify("schema-version-empty", envelope(schema_version=""))
verify("schema-version-not-text", envelope(schema_version=1))
verify("schema-version-trailing-lf", envelope(schema_version="evidence-authentication/v1\n"))
verify("scheme-other", envelope(scheme="hmac-sha512"))
verify("scheme-uppercase", envelope(scheme="HMAC-SHA256"))
verify("scheme-not-text", envelope(scheme=None))
verify("role-differs-from-the-one-asked", envelope(role="generator"))
verify("role-asked-is-none", envelope(), role=None)
verify("role-asked-is-other", envelope(), role="generator")
verify("role-differs-in-case", envelope(role="Evaluator"))
verify("role-differs-by-a-trailing-space", envelope(role="evaluator "))
verify("role-differs-by-a-trailing-crlf", envelope(role="evaluator\r\n"))
verify("role-is-not-text", envelope(role=1), role=1)
verify("role-is-a-lone-surrogate", envelope(role="\ud800"), role="evaluator")
# The four names are checked in order, each by the name rule.
for field in ("principal", "key_id", "policy_id", "policy_revision"):
    slug = field.replace("_", "-")
    verify(f"{slug}-empty", envelope(**{field: ""}))
    verify(f"{slug}-with-a-space", envelope(**{field: "a b"}))
    verify(f"{slug}-with-a-trailing-lf", envelope(**{field: "a\n"}))
    verify(f"{slug}-not-text", envelope(**{field: None}))
    verify(f"{slug}-non-ascii", envelope(**{field: "café"}))
    verify(f"{slug}-lone-surrogate", envelope(**{field: "a\ud800"}))
    verify(f"{slug}-too-long", envelope(**{field: "a" * 257}))
    verify(f"{slug}-longest-name", envelope(**{field: "a" * 256}))
verify("names-are-checked-in-order", envelope(principal="", key_id="", policy_id="", policy_revision=""))
verify("later-name-is-the-bad-one", envelope(policy_revision=""))
# The signature is 64 lowercase hexadecimal digits.
for slug, item in (("empty", ""), ("sixty-three-digits", "0" * 63), ("sixty-five-digits", "0" * 65), ("uppercase", "A" * 64),
                   ("one-uppercase-digit", "0" * 63 + "F"), ("not-hex", "g" * 64), ("trailing-lf", "0" * 64 + "\n"),
                   ("trailing-crlf", "0" * 64 + "\r\n"), ("leading-space", " " + "0" * 63), ("prefixed", "hmac-sha256:" + "0" * 64),
                   ("none", None), ("int", 0), ("bytes", b"0" * 64), ("list", ["0" * 64]), ("non-ascii-digit", "٠" * 64),
                   ("fullwidth-digit", "０" * 64), ("lone-surrogate", "0" * 63 + "\ud800"), ("embedded-nul", "0" * 63 + "\x00")):
    verify(f"signature-{slug}", envelope(signature=item))
# The two times.
for field in ("issued_at", "expires_at"):
    slug = field.replace("_", "-")
    verify(f"{slug}-not-text", envelope(**{field: None}))
    verify(f"{slug}-without-a-zone", envelope(**{field: "2026-01-01T00:00:00"}))
    verify(f"{slug}-a-date-that-does-not-exist", envelope(**{field: "2026-02-30T00:00:00Z"}))
    verify(f"{slug}-with-a-trailing-lf", envelope(**{field: "2026-01-01T00:00:00Z\n"}))
    verify(f"{slug}-lone-surrogate", envelope(**{field: "\ud800"}))
verify("issued-at-is-checked-before-expires-at", envelope(issued_at="x", expires_at="y"))
# The validity window is closed at its start and open at its end.
verify("now-at-the-start", envelope(issued_at="2026-01-01T12:00:00Z", expires_at="2026-01-02T00:00:00Z"), host=None)
verify("now-one-microsecond-before-the-start", envelope(issued_at="2026-01-01T12:00:00.000001Z", expires_at="2026-01-02T00:00:00Z"),
       host=None)
verify("now-one-microsecond-before-the-end", envelope(issued_at="2026-01-01T00:00:00Z", expires_at="2026-01-01T12:00:00.000001Z"),
       host=None)
verify("now-at-the-end", envelope(issued_at="2026-01-01T00:00:00Z", expires_at="2026-01-01T12:00:00Z"), host=None)
verify("now-one-second-after-the-end", envelope(issued_at="2026-01-01T00:00:00Z", expires_at="2026-01-01T11:59:59Z"), host=None)
verify("now-days-before-the-start", envelope(issued_at="2026-02-01T00:00:00Z", expires_at="2026-03-01T00:00:00Z"), host=None)
verify("window-given-with-offsets", envelope(issued_at="2026-01-01T13:00:00+01:00", expires_at="2026-01-02T13:00:00+13:00"), host=None)
verify("window-at-the-start-given-with-an-offset", envelope(issued_at="2026-01-01T13:00:00+01:00", expires_at="2026-01-02T00:00:00Z"),
       host=None)
verify("window-at-the-end-given-with-an-offset", envelope(issued_at="2026-01-01T00:00:00Z", expires_at="2026-01-01T13:00:00+01:00"),
       host=None)
verify("empty-window", envelope(issued_at="2026-01-01T12:00:00Z", expires_at="2026-01-01T12:00:00Z"), host=None)
verify("window-ends-before-it-starts", envelope(issued_at="2026-01-02T00:00:00Z", expires_at="2026-01-01T00:00:00Z"), host=None)
verify("now-given-in-another-offset", envelope(issued_at="2026-01-01T07:00:00Z", expires_at="2026-01-01T07:00:01Z"), host=None,
       now=datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone(timedelta(hours=5))))
verify("now-in-another-offset-after-the-end", envelope(issued_at="2026-01-01T00:00:00Z", expires_at="2026-01-01T11:00:00Z"), host=None,
       now=datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone(timedelta(hours=-5))))
verify("now-has-no-zone", envelope(), now=datetime(2026, 1, 1, 12, 0, 0))
verify("now-is-text", envelope(), now="2026-01-01T12:00:00Z")
verify("now-is-none", envelope(), now=None)
verify("now-is-a-date", envelope(), now=datetime(2026, 1, 1).date())
# Past the window, a missing trust file is reported before anything is compared with it.
verify("no-trust", envelope(), host=None)
verify("trust-is-empty", envelope(), host={})
verify("trust-is-text", envelope(), host="trust")
verify("trust-has-no-policy", envelope(), host={"content_hash": "h"})
verify("trust-policy-is-none", envelope(), host={"policy": None})
verify("trust-policy-is-a-list", envelope(), host={"policy": []})
verify("trust-policy-lacks-the-id", envelope(), host={"policy": {"policy_revision": "rev-1"}})
verify("trust-policy-lacks-the-revision", envelope(), host={"policy": {"policy_id": "policy-1"}})
# The policy named by the envelope is the one trusted.
verify("policy-id-differs", envelope(policy_id="policy-2"))
verify("policy-revision-differs", envelope(policy_revision="rev-2"))
verify("policy-id-differs-in-case", envelope(policy_id="Policy-1"))
verify("policy-revision-and-id-differ", envelope(policy_id="policy-2", policy_revision="rev-2"))
verify("trust-policy-id-is-not-text", envelope(), host=trust(policy_id=None))
verify("trust-policy-id-is-a-list", envelope(), host=trust(policy_id=["policy-1"]))
# The receipt must lie inside the validity of the policy: closed on both ends.
verify("receipt-starts-at-the-policy-start", envelope(issued_at="2025-12-31T00:00:00Z"), host=trust(principals={}))
verify("receipt-starts-one-microsecond-before-the-policy", envelope(issued_at="2025-12-30T23:59:59.999999Z"), host=trust(principals={}))
verify("receipt-ends-at-the-policy-end", envelope(expires_at="2026-02-01T00:00:00Z"), host=trust(principals={}))
verify("receipt-ends-one-microsecond-after-the-policy", envelope(expires_at="2026-02-01T00:00:00.000001Z"), host=trust(principals={}))
verify("receipt-ends-a-day-after-the-policy", envelope(expires_at="2026-02-02T00:00:00Z"), host=trust(principals={}))
verify("receipt-starts-a-day-before-the-policy", envelope(issued_at="2025-12-30T00:00:00Z"), host=trust(principals={}))
verify("receipt-inside-the-policy", envelope(), host=trust(principals={}))
verify("policy-bounds-given-with-offsets", envelope(), host=trust(not_before="2025-12-31T01:00:00+01:00",
                                                                     expires_at="2026-01-02T01:00:00+01:00", principals={}))
verify("policy-bounds-equal-the-receipt", envelope(), host=trust(not_before="2026-01-01T00:00:00Z",
                                                                   expires_at="2026-01-02T00:00:00Z", principals={}))
verify("policy-start-is-not-a-timestamp", envelope(), host=trust(not_before="yesterday"))
verify("policy-end-is-not-a-timestamp", envelope(), host=trust(expires_at="2026-02-30T00:00:00Z"))
verify("policy-start-is-none", envelope(), host=trust(not_before=None))
verify("policy-lacks-the-start", envelope(), host={"policy": {"policy_id": "policy-1", "policy_revision": "rev-1", "expires_at": "2026-02-01T00:00:00Z"}})
verify("policy-lacks-the-end", envelope(), host={"policy": {"policy_id": "policy-1", "policy_revision": "rev-1", "not_before": "2025-12-31T00:00:00Z"}})
# Who may sign, and for which role.
verify("principals-lacks-the-name", envelope(principal="bob"))
verify("principals-is-empty", envelope(), host=trust(principals={}))
verify("principal-settings-are-empty", envelope(), host=trust(principals={"alice": {}}))
verify("principal-settings-are-none", envelope(), host=trust(principals={"alice": None}))
verify("principal-settings-are-an-empty-list", envelope(), host=trust(principals={"alice": []}))
verify("principal-settings-are-zero", envelope(), host=trust(principals={"alice": 0}))
verify("principal-settings-are-text", envelope(), host=trust(principals={"alice": "settings"}))
verify("principal-settings-are-a-list", envelope(), host=trust(principals={"alice": [1]}))
verify("principal-settings-lack-roles", envelope(), host=trust(principals={"alice": {"controller": "c", "keys": {"key-1": "ab" * 32}}}))
verify("roles-lack-the-role", envelope(), host=trust(principals={"alice": {"controller": "c", "roles": ["generator"], "keys": {"key-1": "ab" * 32}}}))
verify("roles-are-empty", envelope(), host=trust(principals={"alice": {"controller": "c", "roles": [], "keys": {"key-1": "ab" * 32}}}))
verify("roles-differ-in-case", envelope(), host=trust(principals={"alice": {"controller": "c", "roles": ["Evaluator"], "keys": {"key-1": "ab" * 32}}}))
verify("roles-is-text-containing-the-role", envelope(role="eval"), role="eval",
       host=trust(principals={"alice": {"controller": "c", "roles": "evaluator", "keys": {"key-1": "ab" * 32}}}))
verify("roles-is-text-not-containing-the-role", envelope(), host=trust(principals={"alice": {"controller": "c", "roles": "generator", "keys": {"key-1": "ab" * 32}}}))
verify("roles-is-none", envelope(), host=trust(principals={"alice": {"controller": "c", "roles": None, "keys": {"key-1": "ab" * 32}}}))
verify("roles-is-a-set-holding-the-role", envelope(), host=trust(principals={"alice": {"controller": "c", "roles": {"evaluator"}, "keys": {"key-1": "ab" * 32}}}))
verify("principal-settings-lack-keys", envelope(), host=trust(principals={"alice": {"controller": "c", "roles": ["evaluator"]}}))
verify("keys-lack-the-key", envelope(key_id="key-2"))
verify("keys-are-empty", envelope(), host=trust(principals={"alice": {"controller": "c", "roles": ["evaluator"], "keys": {}}}))
verify("keys-are-none", envelope(), host=trust(principals={"alice": {"controller": "c", "roles": ["evaluator"], "keys": None}}))
verify("keys-are-a-list-holding-the-key", envelope(), host=trust(principals={"alice": {"controller": "c", "roles": ["evaluator"], "keys": ["key-1"]}}))
verify("keys-differ-in-case", envelope(key_id="Key-1"))
verify("principal-is-a-prefix-of-another", envelope(principal="alic"), host=trust(principals={"alice": {"controller": "c", "roles": ["evaluator"], "keys": {"key-1": "ab" * 32}}}))
verify("principals-is-a-list", envelope(), host=trust(principals=["alice"]))
verify("principals-is-none", envelope(), host=trust(principals=None))
verify("policy-lacks-principals", envelope(), host={"policy": {k: v for k, v in trust_policy().items() if k != "principals"}})
verify("another-principal-holds-the-role", envelope(principal="bob"), host=trust(principals={
    "alice": {"controller": "c", "roles": ["generator"], "keys": {"key-1": "ab" * 32}},
    "bob": {"controller": "c", "roles": ["generator"], "keys": {"key-1": "ab" * 32}}}))
# Revocations.
verify("key-is-revoked", envelope(), host=trust(revoked_keys=["key-1"]))
verify("key-is-revoked-among-others", envelope(), host=trust(revoked_keys=["a", "b", "key-1", "c"]))
verify("other-key-is-revoked", envelope(), host=trust(revoked_keys=["key-2"]))
verify("envelope-is-revoked", envelope(), host=trust(revoked_envelopes=[PAYLOAD_ID]))
verify("envelope-is-revoked-among-others", envelope(), host=trust(revoked_envelopes=["sha256:" + "0" * 64, PAYLOAD_ID]))
verify("other-envelope-is-revoked", envelope(), host=trust(revoked_envelopes=["sha256:" + "0" * 64]))
verify("key-and-envelope-are-both-revoked", envelope(), host=trust(revoked_keys=["key-1"], revoked_envelopes=[PAYLOAD_ID]))
verify("revoked-keys-is-none", envelope(), host=trust(revoked_keys=None))
verify("revoked-envelopes-is-none", envelope(), host=trust(revoked_envelopes=None))
verify("revoked-keys-is-text-containing-the-key", envelope(), host=trust(revoked_keys="my-key-1-here"))
verify("revoked-keys-lack-from-the-policy", envelope(), host={"policy": {k: v for k, v in trust_policy().items() if k != "revoked_keys"}})
verify("revoked-envelopes-lack-from-the-policy", envelope(), host={"policy": {k: v for k, v in trust_policy().items() if k != "revoked_envelopes"}})
verify("revoked-key-differs-in-case", envelope(), host=trust(revoked_keys=["KEY-1"]))
verify("revoked-envelope-differs-in-the-payload", envelope(payload={"claim": "y"}), host=trust(revoked_envelopes=[PAYLOAD_ID]))
verify("payload-key-order-does-not-change-the-id", envelope(payload={"n": [1, 2], "claim": "x"}), host=trust(revoked_envelopes=[PAYLOAD_ID]))
# The signature itself: the stored key is hexadecimal, and the signature must be the one computed from the payload and the metadata.
for slug, secret in (("sixty-four-zeros", "00" * 32), ("short", "ab"), ("empty", ""), ("uppercase-hex", "AB" * 32), ("spaces-between-bytes", "ab cd ef"),
                     ("odd-length", "abc"), ("not-hex", "zz" * 4), ("non-ascii", "éé"), ("none", None), ("int", 7),
                     ("long", "ab" * 4096), ("lone-surrogate", "\ud800"), ("bytes", b"abcd"), ("list", ["ab"])):
    verify(f"key-material-{slug}", envelope(), host=trust(principals={"alice": {"controller": "c", "roles": ["evaluator"], "keys": {"key-1": secret}}}))
verify("signature-mismatch", envelope())
verify("signature-mismatch-with-another-payload", envelope(payload={"other": 1}))
verify("signature-mismatch-with-an-empty-payload", envelope(payload={}))
verify("signature-mismatch-with-text-in-the-payload", envelope(payload={"t": "a\r\nb", "u": "é\U0001f600"}))
verify("signature-mismatch-with-the-role-generator", envelope(role="generator"), role="generator")
verify("signature-mismatch-with-a-long-name", envelope(key_id="k" * 256), host=trust(principals={"alice": {"controller": "c", "roles": ["evaluator"], "keys": {"k" * 256: "ab" * 32}}}))
verify("signature-mismatch-at-the-window-start", envelope(issued_at="2026-01-01T12:00:00Z"))
verify("signature-mismatch-with-the-longest-key", envelope(), host=trust(principals={"alice": {"controller": "c", "roles": ["evaluator"], "keys": {"key-1": "ab" * 64}}}))
verify("signature-mismatch-with-a-controller-that-is-not-text", envelope(), host=trust(principals={"alice": {"controller": None, "roles": ["evaluator"], "keys": {"key-1": "ab" * 32}}}))
verify("signature-mismatch-with-several-principals", envelope(principal="bob", key_id="key-9"), host=trust(principals={
    "alice": {"controller": "c", "roles": ["evaluator"], "keys": {"key-1": "ab" * 32}},
    "bob": {"controller": "d", "roles": ["evaluator", "generator"], "keys": {"key-8": "cd" * 32, "key-9": "ef" * 32}}}))
# Receipts signed as the stem documents, with the signature computed here from the standard library alone.
KEY = "ab" * 32
DOMAIN = b"evidence-attestation/v1\x00"


def mac(key, message):
    return hmac.new(bytes.fromhex(key), message, hashlib.sha256).hexdigest()


def body(payload, metadata, **json_options):
    options = {"sort_keys": True, "separators": (",", ":"), "ensure_ascii": False, "allow_nan": False}
    options.update(json_options)
    return json.dumps({"payload": payload, "authentication": metadata}, **options)


def sign(payload=PAYLOAD, key=KEY, domain=DOMAIN, text=None, **changes):
    """An envelope whose signature covers the domain, the payload and every field but the signature."""
    metadata = auth(**changes)
    del metadata["signature"]
    message = domain + (text(payload, metadata) if text else body(payload, metadata) + "\n").encode("utf-8")
    return {"payload": payload, "authentication": {**metadata, "signature": mac(key, message)}}


def altered(envelope, **changes):
    """The same envelope after it was signed, with some authentication fields replaced."""
    return {"payload": envelope["payload"], "authentication": {**envelope["authentication"], **changes}}


def holder(key=KEY, controller="ctl-1", roles=("evaluator", "generator"), key_id="key-1"):
    return {"alice": {"controller": controller, "roles": list(roles), "keys": {key_id: key}}}


# A receipt signed as documented is authenticated, and the result names its principal, controller, role, times and authority.
verify("signed-receipt", sign())
verify("signed-receipt-for-the-role-generator", sign(role="generator"), role="generator")
verify("signed-receipt-of-an-empty-payload", sign(payload={}))
verify("signed-receipt-of-another-payload", sign(payload={"claim": "y", "list": [True, None, 1.5]}))
verify("signed-receipt-with-text-in-the-payload", sign(payload={"t": "a\r\nb\tc", "u": "\u00e9\U0001f600"}))
verify("signed-receipt-with-unordered-payload-keys", sign(payload={"n": [1, 2], "claim": "x"}))
verify("signed-receipt-with-another-key", sign(key="01" * 32), host=trust(principals=holder("01" * 32)))
verify("signed-receipt-with-the-longest-key", sign(key="cd" * 64), host=trust(principals=holder("cd" * 64)))
verify("signed-receipt-with-another-key-id", sign(key_id="key-2"), host=trust(principals=holder(key_id="key-2")))
verify("signed-receipt-with-the-longest-names", sign(principal="p" * 256, key_id="k" * 256, policy_id="i" * 256, policy_revision="r" * 256),
       host=trust(policy_id="i" * 256, policy_revision="r" * 256,
                  principals={"p" * 256: {"controller": "ctl-1", "roles": ["evaluator"], "keys": {"k" * 256: KEY}}}))
verify("signed-receipt-among-several-principals", sign(principal="bob", key_id="key-9", key="ef" * 32), host=trust(principals={
    "alice": {"controller": "c", "roles": ["evaluator"], "keys": {"key-1": KEY}},
    "bob": {"controller": "d", "roles": ["generator", "evaluator"], "keys": {"key-8": "cd" * 32, "key-9": "ef" * 32}}}))
verify("signed-receipt-with-offsets", sign(issued_at="2026-01-01T13:00:00+01:00", expires_at="2026-01-02T13:00:00.5+13:00"))
verify("signed-receipt-at-the-window-start", sign(issued_at="2026-01-01T12:00:00Z", expires_at="2026-01-02T00:00:00Z"))
verify("signed-receipt-one-microsecond-before-the-window-end", sign(issued_at="2026-01-01T00:00:00Z", expires_at="2026-01-01T12:00:00.000001Z"))
verify("signed-receipt-as-long-as-the-policy", sign(issued_at="2025-12-31T00:00:00Z", expires_at="2026-02-01T00:00:00Z"),
       now=datetime(2026, 1, 15, tzinfo=UTC))
verify("signed-receipt-with-other-keys-revoked", sign(), host=trust(revoked_keys=["key-2", "key-3"]))
verify("signed-receipt-with-other-envelopes-revoked", sign(), host=trust(revoked_envelopes=["sha256:" + "0" * 64]))
verify("signed-receipt-with-a-trust-that-lacks-the-content-hash", sign(), host={"policy": trust_policy()})
# The signature covers the domain: any other prefix is another message.
verify("signed-with-the-next-domain-version", sign(domain=b"evidence-attestation/v2\x00"))
verify("signed-without-the-domain-terminator", sign(domain=b"evidence-attestation/v1"))
verify("signed-with-the-payload-identity-domain", sign(domain=b"evidence-authenticated-payload/v1\x00"))
verify("signed-without-any-domain", sign(domain=b""))
# The signature covers the canonical text of the payload and the metadata, newline included.
verify("signed-over-text-without-the-newline", sign(text=lambda payload, metadata: body(payload, metadata)))
verify("signed-over-text-with-two-newlines", sign(text=lambda payload, metadata: body(payload, metadata) + "\n\n"))
verify("signed-over-text-with-spaces-after-separators",
       sign(text=lambda payload, metadata: body(payload, metadata, separators=(", ", ": ")) + "\n"))
verify("signed-over-text-with-keys-in-input-order", sign(text=lambda payload, metadata: body(payload, metadata, sort_keys=False) + "\n"))
verify("signed-over-text-with-escaped-non-ascii", sign(payload={"u": "\u00e9"}, text=lambda payload, metadata: body(payload, metadata, ensure_ascii=True) + "\n"))
verify("signed-over-the-payload-alone", sign(text=lambda payload, metadata: json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n"))
verify("signed-over-the-metadata-and-an-empty-signature",
       sign(text=lambda payload, metadata: body(payload, {**metadata, "signature": ""}) + "\n"))
# Another key signs another message, however close the key is.
verify("signed-with-another-key-than-the-policy-holds", sign(key="cd" * 32))
verify("signed-with-a-key-one-digit-away", sign(key="ab" * 31 + "ac"))
verify("signed-with-the-key-of-another-key-id", sign(key="cd" * 32), host=trust(principals={"alice": {
    "controller": "c", "roles": ["evaluator"], "keys": {"key-1": KEY, "key-2": "cd" * 32}}}))
# Every field that is signed, changed after signing: the receipt no longer matches its signature.
SIGNED = sign()
TWO_HOLDERS = trust(principals={**holder(), "bob": holder()["alice"]})
verify("signature-is-of-another-payload", {"payload": {"claim": "y"}, "authentication": SIGNED["authentication"]})
verify("principal-changed-after-signing", altered(SIGNED, principal="bob"), host=TWO_HOLDERS)
verify("key-id-changed-after-signing", altered(SIGNED, key_id="key-2"), host=trust(principals={"alice": {
    "controller": "ctl-1", "roles": ["evaluator", "generator"], "keys": {"key-1": KEY, "key-2": KEY}}}))
verify("role-changed-after-signing", altered(SIGNED, role="generator"), role="generator")
verify("issued-at-changed-after-signing", altered(SIGNED, issued_at="2026-01-01T00:00:01Z"))
verify("expires-at-changed-after-signing", altered(SIGNED, expires_at="2026-01-01T23:59:59Z"))
verify("issued-at-respelled-after-signing", altered(SIGNED, issued_at="2026-01-01T00:00:00+00:00"))
verify("signature-first-digit-changed", altered(SIGNED, signature=("1" if SIGNED["authentication"]["signature"][0] != "1" else "2")
                                                + SIGNED["authentication"]["signature"][1:]))
verify("signature-last-digit-changed", altered(SIGNED, signature=SIGNED["authentication"]["signature"][:-1]
                                               + ("1" if SIGNED["authentication"]["signature"][-1] != "1" else "2")))
verify("signature-is-of-the-previous-receipt", altered(SIGNED, signature=sign(issued_at="2026-01-01T00:00:01Z")["authentication"]["signature"]))
# A signature that is right does not make up for any earlier check, and each of those is told apart from a bad signature.
verify("signed-receipt-not-yet-valid", sign(issued_at="2026-01-01T12:00:00.000001Z"))
verify("signed-receipt-expires-at-now", sign(expires_at="2026-01-01T12:00:00Z"))
verify("signed-receipt-expired", sign(issued_at="2025-12-31T00:00:00Z", expires_at="2026-01-01T11:59:59Z"))
verify("signed-receipt-for-another-policy", sign(policy_id="policy-2"))
verify("signed-receipt-for-another-policy-revision", sign(policy_revision="rev-2"))
verify("signed-receipt-starts-before-the-policy", sign(issued_at="2025-12-30T23:59:59Z"))
verify("signed-receipt-ends-after-the-policy", sign(expires_at="2026-02-01T00:00:01Z"), now=datetime(2026, 1, 15, tzinfo=UTC))
verify("signed-receipt-of-an-unknown-principal", sign(principal="bob"))
verify("signed-receipt-with-a-key-that-is-not-held", sign(key_id="key-2"))
verify("signed-receipt-for-a-role-the-principal-lacks", sign(role="usage"), role="usage")
verify("signed-receipt-with-a-revoked-key", sign(), host=trust(revoked_keys=["key-1"]))
verify("signed-receipt-with-a-revoked-envelope", sign(), host=trust(revoked_envelopes=[PAYLOAD_ID]))
verify("signed-receipt-and-no-trust", sign(), host=None)
verify("signed-receipt-for-another-role-than-asked", sign(role="generator"))

# A time that leaves the supported years once converted is not caught by the verifier.
CASES.refusal("verify_attestation", "issued-out-of-range-in-utc", args=[envelope(issued_at="0001-01-01T00:00:00+00:01"), "evaluator", trust(), NOW],
              raises="builtins.OverflowError", message="date value out of range", guard=TS_UTC)
CASES.refusal("verify_attestation", "policy-start-out-of-range-in-utc", args=[envelope(), "evaluator", trust(not_before="0001-01-01T00:00:00+00:01"), NOW],
              raises="builtins.OverflowError", message="date value out of range", guard=TS_UTC)
CASES.refusal("verify_attestation", "expires-out-of-range-in-utc", args=[envelope(expires_at="9999-12-31T23:59:59-00:01"), "evaluator", trust(), NOW],
              raises="builtins.OverflowError", message="date value out of range", guard=TS_UTC)

# ----------------------------------------------------------------------------- load_trust
# Only the selection in the configuration is checked before the policy is read from the host's file.
ROOT = Path("/conformance-root-that-is-never-read")
BEYOND_TRUST = "effectful: a configuration whose selection is valid goes on to read the host trust file"


def load(slug, config, **kw):
    CASES.refusal("load_trust", slug, args=[ROOT, config, NOW], beyond=BEYOND_TRUST, **kw)


SELECTION = {"policy_id": "policy-1", "policy_revision": "rev-1"}
for slug, config in (("empty", {}), ("selection-none", {"evidence_trust": None}), ("selection-list", {"evidence_trust": [SELECTION]}),
                     ("selection-text", {"evidence_trust": "policy-1"}), ("selection-empty", {"evidence_trust": {}}),
                     ("selection-lacks-the-revision", {"evidence_trust": {"policy_id": "p"}}),
                     ("selection-lacks-the-id", {"evidence_trust": {"policy_revision": "r"}}),
                     ("other-key-only", {"other": SELECTION}), ("key-differs-in-case", {"Evidence_Trust": SELECTION})):
    load(f"selection-{slug}", config, raises=INVALID, message="invalid_object_fields",
         guard=OBJECT_TYPE if slug in ("empty", "selection-none", "selection-list", "selection-text", "other-key-only", "key-differs-in-case") else OBJECT_MISSING)
load("selection-has-an-extra-field", {"evidence_trust": {**SELECTION, "extra": 1}}, raises=INVALID, message="invalid_object_fields",
     guard=OBJECT_EXTRA)
load("selection-has-an-extra-field-and-lacks-one", {"evidence_trust": {"policy_id": "p", "extra": 1}}, raises=INVALID,
     message="invalid_object_fields", guard=OBJECT_MISSING)
for slug, value in (("empty", ""), ("with-a-space", "a b"), ("with-a-trailing-lf", "a\n"), ("non-ascii", "café"),
                    ("lone-surrogate", "a\ud800"), ("starts-with-a-dot", ".a"), ("too-long", "a" * 257)):
    load(f"policy-id-{slug}", {"evidence_trust": {**SELECTION, "policy_id": value}}, raises=INVALID, message=BAD_NAME, guard=NAME_RE)
    load(f"policy-revision-{slug}", {"evidence_trust": {**SELECTION, "policy_revision": value}}, raises=INVALID, message=BAD_NAME,
         guard=NAME_RE)
for slug, value in (("none", None), ("int", 1), ("bytes", b"a"), ("list", ["a"])):
    load(f"policy-id-{slug}", {"evidence_trust": {**SELECTION, "policy_id": value}}, raises=INVALID, message=BAD_NAME, guard=NAME_TYPE)
    load(f"policy-revision-{slug}", {"evidence_trust": {**SELECTION, "policy_revision": value}}, raises=INVALID, message=BAD_NAME,
         guard=NAME_TYPE)
load("policy-id-is-checked-before-the-revision", {"evidence_trust": {"policy_id": "", "policy_revision": ""}}, raises=INVALID,
     message=BAD_NAME, guard=NAME_RE)
load("config-is-none", None, raises="builtins.AttributeError", message="'NoneType' object has no attribute 'get'",
     guard='config.get("evidence_trust")')
load("config-is-a-list", [SELECTION], raises="builtins.AttributeError", message="'list' object has no attribute 'get'",
     guard='config.get("evidence_trust")')
load("config-is-text", "evidence_trust", raises="builtins.AttributeError", message="'str' object has no attribute 'get'",
     guard='config.get("evidence_trust")')
load("config-is-a-set", {"evidence_trust"}, raises="builtins.AttributeError", message="'set' object has no attribute 'get'",
     guard='config.get("evidence_trust")')

# ----------------------------------------------------------------------------- names without vectors
CASES.refusal_only("load_trust", "every configuration whose selection is valid goes on to read the host trust file from disk")
CASES.exclude("read_host_policy", "effectful: asks the host for the trust file's location and reads the file through directory descriptors")
CASES.unreached("raw = read_host_policy(project_root)", "effectful: reads the host trust file")
CASES.unreached("try:\n        policy = exact_object(strict_json(raw), {", "effectful: parses what was read from the host trust file")
CASES.unreached('if (policy["schema_version"] != TRUST_SCHEMA', "effectful: checks what was read from the host trust file")
CASES.unreached('if not timestamp(policy["not_before"]) <= now < timestamp(policy["expires_at"]):',
                "effectful: checks what was read from the host trust file")
CASES.unreached('principals = policy["principals"]', "effectful: checks what was read from the host trust file")
CASES.unreached("if not isinstance(principals, dict) or not 1 <= len(principals) <= 128:",
                "effectful: checks what was read from the host trust file")
CASES.unreached("seen_keys: set[str] = set()", "effectful: checks what was read from the host trust file")
CASES.unreached("secret_controllers: dict[str, str] = {}", "effectful: checks what was read from the host trust file")
CASES.unreached("for principal, settings in principals.items():", "effectful: checks what was read from the host trust file")
CASES.unreached('for key_id in bounded_list(policy["revoked_keys"], maximum=4096):', "effectful: checks what was read from the host trust file")
CASES.unreached('for identifier in bounded_list(policy["revoked_envelopes"], maximum=4096):',
                "effectful: checks what was read from the host trust file")
CASES.unreached('scopes = policy.get("strict_workspaces", {})', "effectful: checks what was read from the host trust file")
CASES.unreached("if not isinstance(scopes, dict) or len(scopes) > 128:", "effectful: checks what was read from the host trust file")
CASES.unreached("if scopes:", "effectful: loads a sibling script for what was read from the host trust file")
CASES.unreached('return {"policy": policy, "content_hash"', "effectful: returns what was read from the host trust file")
CASES.unreached('raise EvidenceInvalid("authentication_controller_not_selected")',
                "stateful: refused only while a host bridge is loaded and its selection names another controller for the role")
