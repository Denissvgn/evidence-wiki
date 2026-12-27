"""Conformance cases for ``_core_requests``: inputs and the intended outcome of each.

The stem builds the closed JSON schemas that describe a request, says what is wrong with a value
by code, JSON pointer and limit, and names requests and texts by their hashes. A value case names
no value; capture stores what the basis returns. A refusal case names the class reference and
message it expects and, as ``guard``, the expression the exception comes from: the stem refuses a
request with a returned value, so an exception is one that a call outside what the stem builds, or
a value with no hash, lets escape. Comments say why an input was chosen.
"""

from decimal import Decimal

from tests._conformance_cases import Cases

CASES = Cases("_core_requests")

TEXT_ENCODE = 'value.encode("utf-8")'
CANONICAL = "canonical_bytes(value)"

# The schemas as the stem's builders return them, written out so that a case does not depend on a builder.
NULL = {"type": "null"}
BOOLEAN = {"type": "boolean"}


def string(**limits):
    return {"type": "string", "minLength": 0, **limits}


def whole(least=0, most=9):
    return {"type": "integer", "minimum": least, "maximum": most}


def record(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def mapping(shape, *, name=4, most=3, least=0, names=None):
    return {"type": "object", "propertyNames": names or string(maxLength=name), "minProperties": least,
            "maxProperties": most, "additionalProperties": shape}


def array(items, most=None, least=0):
    return {"type": "array", "items": items, "minItems": least} | ({} if most is None else {"maxItems": most})


def either(*shapes):
    return {"anyOf": list(shapes)}


# ----------------------------------------------------------------------------- constants
for name in ("NULL", "BOOLEAN", "MAX_INTEGER"):
    CASES.constant(name)

# ----------------------------------------------------------------------------- builders
CASES.value("record", "no-fields")
# The order of ``required`` and of the fields is the order of the arguments, not a sorted one.
CASES.value("record", "fields-in-the-order-given", kwargs={"zeta": NULL, "alpha": BOOLEAN, "имя": string()})

CASES.value("mapping", "least-is-zero-unless-given", args=[BOOLEAN], kwargs={"name": 8, "most": 2})
CASES.value("mapping", "every-argument", args=[whole()], kwargs={"name": 0, "most": 5, "least": 2})

CASES.value("listing", "without-a-most", args=[BOOLEAN])
CASES.value("listing", "least-without-a-most", args=[BOOLEAN], kwargs={"least": 2})
CASES.value("listing", "most-and-least", args=[NULL, 5, 1])
CASES.value("listing", "most-zero-is-kept", args=[NULL, 0])

CASES.value("text", "without-limits")
CASES.value("text", "most-and-least", args=[5, 1])
CASES.value("text", "most-zero-is-kept", args=[0])
CASES.value("text", "least-without-a-most", kwargs={"least": 3})

CASES.value("integer", "from-zero-to-the-largest-kept-exactly")
CASES.value("integer", "both-bounds", args=[-3, 3])
CASES.value("integer", "most-only", kwargs={"most": 7})

CASES.value("choice", "none")
CASES.value("choice", "one", args=["a"])
CASES.value("choice", "several-in-the-order-given", args=["b", "a", "b"])

CASES.value("either", "none")
CASES.value("either", "several-in-the-order-given", args=[string(), NULL, BOOLEAN])

CASES.value("described", "adds-a-description", args=[string(), "A name."])
CASES.value("described", "replaces-a-description-in-its-place", args=[{"description": "old", "type": "null"}, "new"])

CASES.value("explained", "several-meanings-in-their-order",
            args=["What to do.", {"keep": "leave it", "drop": "remove it"}])
CASES.value("explained", "one-meaning", args=["Mode:", {"a": "the only one"}])
CASES.value("explained", "no-meanings", args=["Lead.", {}])

CASES.value("document", "names-the-dialect-first", args=[record(a=NULL)])
CASES.value("document", "a-dialect-of-the-shape-wins", args=[{"$schema": "other", "type": "null"}])

CASES.value("version", "request", args=["check_claims", "request"])
CASES.value("version", "result-of-a-name-with-several-underscores", args=["find_the_best_passages", "result"])
CASES.value("version", "parts-are-not-checked", args=["a b", ""])

CASES.value("request_version", "one-choice-with-a-description", args=["check_claims"])

CASES.value("refusal", "without-a-limit", args=["field_type", "/a"])
CASES.value("refusal", "with-a-limit", args=["too_long", "", 5])
CASES.value("refusal", "a-limit-of-zero", args=["out_of_range", "/n", 0])


# ----------------------------------------------------------------------------- shape_refusal
def check(slug, value, schema, *path):
    CASES.value("shape_refusal", slug, args=[value, schema, *path])


# Types: each type is exactly itself.
check("null-is-null", None, NULL)
check("false-is-not-null", False, NULL)
check("true-is-a-boolean", True, BOOLEAN)
check("zero-is-not-a-boolean", 0, BOOLEAN)
check("true-is-not-an-integer", True, whole())
check("a-whole-float-is-not-an-integer", 1.0, whole())
check("a-decimal-is-not-an-integer", Decimal(1), whole())
check("bytes-are-not-a-string", b"a", string())
check("a-tuple-is-not-an-array", (), array(NULL))
check("an-array-is-not-an-object", [], record())
check("an-object-is-not-an-array", {}, array(NULL))
check("path-given-by-the-caller", 1, string(), "/request/name")

# Integers.
check("integer-at-the-minimum", -2, whole(-2, 2))
check("integer-below-the-minimum", -3, whole(-2, 2))
check("integer-at-the-maximum", 2, whole(-2, 2))
check("integer-above-the-maximum", 3, whole(-2, 2))
check("integer-at-the-largest-kept-exactly", 9007199254740991, whole(0, 9007199254740991))
check("integer-past-the-largest-kept-exactly", 9007199254740992, whole(0, 9007199254740991))
check("a-very-large-integer", 10**40, whole())

# Strings.
check("string-of-the-enum", "b", {"type": "string", "enum": ["a", "b"]})
check("string-not-of-the-enum", "A", {"type": "string", "enum": ["a", "b"]})
# A choice is answered by its values alone: neither a length nor a surrogate is looked at.
check("surrogate-against-an-enum", "\ud800", {"type": "string", "enum": ["a"]})
check("string-at-the-least-length", "ab", string(minLength=2))
check("string-below-the-least-length", "a", string(minLength=2))
check("string-at-the-most-length", "abc", string(maxLength=3))
check("string-over-the-most-length", "abcd", string(maxLength=3))
# Lengths count code points: one astral character, two for a letter with a combining mark.
check("an-astral-character-counts-once", "\U0001f600", string(maxLength=1))
check("a-combining-mark-counts", "e\u0301", string(maxLength=1))
check("blanks-and-line-breaks-count", " \t\r\n", string(maxLength=3))
check("any-unicode-text-without-limits", "Grüße 数\x00", string())
check("a-lone-surrogate", "a\ud800b", string())
check("a-surrogate-pair-as-two-code-points", "\ud83d" + "\ude00", string())
# The length is judged before the characters are.
check("too-long-and-a-surrogate", "a\udc00", string(maxLength=1))

# Arrays: the size first, then the items in order.
check("array-at-the-least-size", [None], array(NULL, least=1))
check("array-below-the-least-size", [], array(NULL, least=1))
check("array-at-the-most-size", [None, None], array(NULL, 2))
check("array-over-the-most-size-before-its-items", [1, 1, 1], array(NULL, 2))
check("array-first-wrong-item", [None, 1, 2], array(NULL))
check("array-path-of-a-nested-item", [[None], [None, 0]], array(array(NULL)), "/rows")

# Records.
PAIR = record(b=whole(), a=string(maxLength=2))
check("record-that-fits", {"a": "x", "b": 1}, PAIR)
check("record-without-fields", {}, record())
# Fields are missing and wrong in the order of the schema, not of the object and not sorted.
check("record-first-missing-field-of-the-schema", {}, PAIR)
check("record-second-field-missing", {"b": 1}, PAIR)
check("record-first-wrong-field-of-the-schema", {"a": 1, "b": "x"}, PAIR)
check("record-missing-beats-unknown", {"b": 1, "c": 1}, PAIR)
check("record-unknown-beats-a-wrong-value", {"b": "x", "a": 1, "c": 1}, PAIR)
check("record-nested-path", {"outer": [{"inner": {"b": 1, "a": "abc"}}]},
      record(outer=array(record(inner=PAIR))))
# A field name of the schema goes into the path as it is, without the escapes of a JSON pointer.
check("record-field-name-is-not-escaped", {"a/b~": 1}, record(**{"a/b~": NULL}))
check("record-missing-field-name-is-not-escaped", {}, record(**{"a/b~": NULL}))

# The version of a request is judged before the rest of its object.
VERSIONED = record(name=string(), schema_version={"type": "string", "enum": ["this"]})
check("version-other-with-fields-missing", {"schema_version": "other"}, VERSIONED)
check("version-other-with-an-unknown-field", {"schema_version": "other", "more": 1}, VERSIONED)
check("version-of-the-wrong-type", {"schema_version": 1, "name": 1}, VERSIONED, "/sub")
check("version-right-then-a-field-missing", {"schema_version": "this"}, VERSIONED)
check("version-absent-is-a-missing-field", {"name": "n"}, VERSIONED)
check("version-absent-after-another-missing-field", {}, VERSIONED)
check("a-version-the-schema-does-not-know", {"schema_version": 1}, record())

# Unknown fields: the first in sorted order is named, where its name can be repeated.
ONE = record(a=NULL)
check("unknown-first-in-sorted-order", {"a": None, "z": 1, "b": 1}, ONE)
check("unknown-name-is-escaped", {"a": None, "x/~y": 1}, ONE)
check("unknown-empty-name", {"a": None, "": 1}, ONE)
check("unknown-name-of-256-characters", {"a": None, "n" * 256: 1}, ONE)
check("unknown-name-of-257-characters", {"a": None, "n" * 257: 1}, ONE)
# A long name that sorts first hides a short one behind it: the path is that of the object.
check("unknown-long-name-before-a-short-one", {"a": None, "b" * 257: 1, "z": 1}, ONE, "/at")
check("unknown-name-with-a-surrogate", {"a": None, "\ud800": 1}, ONE, "/at")
check("unknown-name-that-is-no-text", {"a": None, 1: 1}, ONE, "/at")
check("unknown-name-beside-one-that-is-no-text", {"a": None, 1: 1, "z": 1}, ONE)

# Mappings: the number of names, then each name in sorted order, its value behind it.
FLAGS = mapping(BOOLEAN, name=4, most=2, least=1)
check("mapping-that-fits", {"b": True, "a": False}, FLAGS)
check("mapping-below-the-least-number", {}, FLAGS)
check("mapping-over-the-most-number-before-its-names", {1: 1, 2: 2, 3: 3}, FLAGS)
check("mapping-name-that-is-no-text", {1: True}, FLAGS)
# One name that is no text refuses before the names are sorted.
check("mapping-a-name-that-is-no-text-beside-others", {"a": 1, None: True}, FLAGS, "/m")
check("mapping-name-at-the-most-length", {"abcd": True}, FLAGS)
check("mapping-name-over-the-most-length", {"abcde": True}, FLAGS, "/m")
check("mapping-name-with-a-surrogate", {"\ud800": True}, FLAGS)
check("mapping-name-below-the-least-length", {"": True}, mapping(BOOLEAN, names=string(minLength=1, maxLength=4)))
check("mapping-name-that-is-not-of-an-enum", {"c": True},
      mapping(BOOLEAN, names={"type": "string", "enum": ["a", "b"]}))
check("mapping-first-wrong-value-in-sorted-order", {"b": 1, "a": 1}, FLAGS)
check("mapping-a-value-before-a-later-name", {"a": 1, "zzzzz": True}, FLAGS)
check("mapping-a-name-before-a-later-value", {"aaaaa": True, "b": 1}, FLAGS)
check("mapping-name-is-escaped-in-the-path", {"a/~b": 1}, FLAGS, "/m")
check("mapping-nested-path", {"x": {"y": [3]}}, mapping(mapping(array(whole(0, 2)))))

# One of several shapes.
check("either-first-type-that-fits", None, either(string(), NULL))
check("either-second-type-that-fits", "a", either(NULL, string()))
check("either-no-type-fits", 1.5, either(NULL, string()), "/place")
check("either-of-nothing", None, either())
check("either-true-is-no-integer", True, either(whole(), NULL))
check("either-the-fitting-shape-refuses", "abc", either(NULL, string(maxLength=2)), "/place")
# Of two shapes of one type that is no object, the first one alone judges.
check("either-of-two-strings-judges-by-the-first", "b", either({"type": "string", "enum": ["a"]}, string()))
SPOTS = either(NULL, record(hint=string(maxLength=3)), record(start=whole(), end=whole()))
check("either-the-record-that-fits", {"start": 1, "end": 2}, SPOTS)
check("either-the-record-that-knows-most-fields", {"end": -1, "start": 1}, SPOTS, "/place")
check("either-a-field-short-of-the-second-record", {"start": 1}, SPOTS)
check("either-a-tie-goes-to-the-first-record", {}, SPOTS)
check("either-a-tie-with-a-field-of-each", {"hint": "a", "start": 1}, SPOTS)
check("either-unknown-fields-only", {"other": 1}, SPOTS)
# A mapping among the shapes has no fields to count, so a record that knows a field is chosen before it.
check("either-a-mapping-takes-an-object", {}, either(NULL, mapping(BOOLEAN)))
check("either-with-a-mapping-given-null", None, either(NULL, mapping(BOOLEAN)))
check("either-a-mapping-refuses-its-value", {"a": 4}, either(NULL, mapping(whole(0, 3))))
CHOSEN = mapping(whole(0, 3))
check("either-a-record-that-knows-a-field-beats-a-mapping", {"id": "1"}, either(CHOSEN, record(id=whole())))
check("either-a-record-before-a-mapping-wins-a-tie", {"x": 1}, either(record(id=whole()), CHOSEN))
check("either-a-mapping-before-a-record-wins-a-tie", {"x": 1}, either(CHOSEN, record(id=whole())))
# An either among the shapes has no type of its own, and the lookup of it escapes.
CASES.refusal("shape_refusal", "either-inside-either", args=[1, either(either(NULL, BOOLEAN), whole())],
              raises="builtins.KeyError", message="'type'", guard='shape["type"]')

# ----------------------------------------------------------------------------- repeated_id
CASES.value("repeated_id", "no-items", args=[[], "/rows"])
CASES.value("repeated_id", "all-different", args=[[{"id": "a"}, {"id": "A"}, {"id": "a "}], "/rows"])
CASES.value("repeated_id", "first-repeat-is-named",
            args=[[{"id": "a"}, {"id": "b"}, {"id": "b"}, {"id": "a"}], "/rows"])
CASES.value("repeated_id", "empty-path", args=[[{"id": "x", "n": 1}, {"id": "x", "n": 2}], ""])

# ----------------------------------------------------------------------------- hashes
CASES.value("text_sha256", "empty", args=[""])
CASES.value("text_sha256", "ascii", args=["The store opens at nine."])
CASES.value("text_sha256", "non-ascii", args=["Grüße 数"])
# Line breaks are hashed as they are written.
CASES.value("text_sha256", "crlf-is-not-lf", args=["a\r\nb"])
CASES.value("text_sha256", "lf", args=["a\nb"])
CASES.refusal("text_sha256", "a-lone-surrogate", args=["\ud800"], raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\ud800' in position 0: surrogates not allowed",
              guard=(TEXT_ENCODE, 2))

CASES.value("record_sha256", "keys-in-one-order", args=[{"a": 1, "b": "é"}])
CASES.value("record_sha256", "keys-in-the-other-order", args=[{"b": "é", "a": 1}])
CASES.value("record_sha256", "a-string-is-not-its-text-hash", args=["a"])
CASES.value("record_sha256", "null", args=[None])
CASES.refusal("record_sha256", "nan", args=[float("nan")], raises="builtins.ValueError",
              message="Out of range float values are not JSON compliant: nan", guard=CANONICAL)
CASES.refusal("record_sha256", "a-lone-surrogate", args=["\ud800"], raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\ud800' in position 1: surrogates not allowed",
              guard=CANONICAL)

# ----------------------------------------------------------------------------- result
CASES.value("result", "answered", args=["check_claims", {"a": 1}, None])
CASES.value("result", "answered-with-fields-in-their-order", args=["find_passages", [], None],
            kwargs={"outcome": "found", "passages": [], "count": 0})
CASES.value("result", "refused-request-is-not-hashed",
            args=["check_claims", {"a": "\ud800"}, {"code": "text_not_unicode", "path": "/a", "limit": None}],
            kwargs={"outcome": "refused"})
CASES.value("result", "a-field-replaces-one-of-the-result", args=["x", 1, None],
            kwargs={"request_sha256": "mine", "schema_version": 2})
CASES.refusal("result", "answered-request-with-no-canonical-form", args=["x", float("nan"), None],
              raises="builtins.ValueError", message="Out of range float values are not JSON compliant: nan",
              guard=CANONICAL)
