"""Conformance cases for ``_evidence_revision``: inputs and the intended outcome of each.

The canonical byte form and the content identity built on it are the pure core of the
stem: they define every identity the capture code records. A value case names no value;
capture stores what the basis returns. A refusal case names the class reference and
message it expects and, as ``guard``, the expression the exception comes from. The rest
of the stem reads the file system, and is excluded for that reason. Comments say why an
input was chosen.
"""

from decimal import Decimal
from pathlib import Path

from tests._conformance_cases import Cases, new, obj

CASES = Cases("_evidence_revision")

DUMPS = 'json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)'
ENCODED = '(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\\n").encode("utf-8")'
DOMAIN = 'domain.encode("utf-8")'
NESTED =[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[["leaf"]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]
EMPTY_REVISION = new({}, ())
FILES = {"b/two.txt": b"two\r\n", "a.txt": b"one", "é.bin": bytes(range(256))}
SCHEMA = "evidence-workspace-revision/v1"


def deep(depth):
    """A list nested ``depth`` levels with one string inside."""
    result = ["leaf"]
    for _ in range(depth - 1):
        result = [result]
    return result


def deep_dict(depth):
    result = {"leaf": 1}
    for _ in range(depth - 1):
        result = {"k": result}
    return result


# ----------------------------------------------------------------------------- constants
for name in ("SCHEMA_VERSION", "MAX_FILES", "MAX_ENTRIES", "MAX_BYTES", "MAX_FILE_BYTES", "MAX_ATTEMPTS", "MAX_DEPTH",
             "MAX_PINNED_DIRECTORIES", "EXCLUDED_ROOTS"):
    CASES.constant(name)

# ----------------------------------------------------------------------------- canonical_bytes
CASES.value("canonical_bytes", "none", args=[None])
CASES.value("canonical_bytes", "true", args=[True])
CASES.value("canonical_bytes", "false", args=[False])
CASES.value("canonical_bytes", "empty-dict", args=[{}])
CASES.value("canonical_bytes", "empty-list", args=[[]])
CASES.value("canonical_bytes", "empty-string", args=[""])
CASES.value("canonical_bytes", "empty-tuple", args=[()])
CASES.value("canonical_bytes", "tuple-is-an-array", args=[(1, "a", None)])
CASES.value("canonical_bytes", "list-keeps-its-order", args=[[3, 1, 2]])
CASES.value("canonical_bytes", "no-spaces-after-separators", args=[{"a": [1, 2], "b": {"c": None}}])
# Integers: sign, zero, the 64-bit edges and beyond, and a bool, which is not rendered as a number.
for slug, number in (("zero", 0), ("negative", -7), ("int64-max", 2**63 - 1), ("int64-min", -(2**63)),
                     ("uint64-limit", 2**64), ("thirty-digits", 10**30), ("negative-large", -(10**40))):
    CASES.value("canonical_bytes", f"int-{slug}", args=[number])
CASES.value("canonical_bytes", "bool-is-not-an-int", args=[[True, 1, False, 0]])
# The integer-to-text limit is 4,300 digits: the largest value passes, one digit more is refused.
CASES.value("canonical_bytes", "int-at-the-text-digit-limit", args=[10**4299])
CASES.value("canonical_bytes", "negative-int-at-the-text-digit-limit", args=[-(10**4299)])
CASES.refusal("canonical_bytes", "int-over-the-text-digit-limit", args=[10**4300], raises="builtins.ValueError",
              message="Exceeds the limit (4300 digits) for integer string conversion; use sys.set_int_max_str_digits() "
                      "to increase the limit", guard=DUMPS)
# Floats keep Python's shortest repr: an integral float keeps its point, exponents switch at 1e16 and 1e-4.
for slug, number in (("integral", 1.0), ("tenth", 0.1), ("third", 1 / 3), ("negative-zero", -0.0), ("zero", 0.0),
                     ("below-exponent-switch", 9999999999999998.0), ("at-exponent-switch", 1e16),
                     ("small-plain", 0.0001), ("small-exponent", 0.00001), ("smallest-subnormal", 5e-324),
                     ("largest", 1.7976931348623157e308), ("smallest-normal", 2.2250738585072014e-308),
                     ("integral-beyond-int-range", 1e22), ("negative-exponent", -1.5e-7), ("sum-noise", 0.1 + 0.2)):
    CASES.value("canonical_bytes", f"float-{slug}", args=[number])
CASES.value("canonical_bytes", "int-float-and-bool-side-by-side", args=[[1, 1.0, True, -0.0, 0, False]])
for slug, number in (("nan", float("nan")), ("infinity", float("inf")), ("negative-infinity", float("-inf"))):
    CASES.refusal("canonical_bytes", f"float-{slug}", args=[number], raises="builtins.ValueError",
                  message=f"Out of range float values are not JSON compliant: {repr(number)}", guard=DUMPS)
CASES.refusal("canonical_bytes", "nan-deep-inside", args=[{"a": [{"b": [float("nan")]}]}], raises="builtins.ValueError",
              message="Out of range float values are not JSON compliant: nan", guard=DUMPS)
# Text: quotes, backslash, every control character class, and the characters JSON leaves raw.
CASES.value("canonical_bytes", "str-ascii", args=["plain text"])
CASES.value("canonical_bytes", "str-quote-and-backslash", args=['a"b\\c/d'])
CASES.value("canonical_bytes", "str-lf", args=["a\nb"])
CASES.value("canonical_bytes", "str-cr", args=["a\rb"])
CASES.value("canonical_bytes", "str-crlf", args=["a\r\nb"])
CASES.value("canonical_bytes", "str-tab", args=["a\tb"])
CASES.value("canonical_bytes", "str-backspace-and-form-feed", args=["\b\f"])
CASES.value("canonical_bytes", "str-nul", args=["a\x00b"])
CASES.value("canonical_bytes", "str-every-c0-control", args=["".join(chr(code) for code in range(0x20))])
CASES.value("canonical_bytes", "str-del-stays-raw", args=["\x7f"])
CASES.value("canonical_bytes", "str-c1-control-stays-raw", args=["\x85\x9f"])
CASES.value("canonical_bytes", "str-line-and-paragraph-separator", args=["  "])
CASES.value("canonical_bytes", "str-latin-non-ascii", args=["café"])
CASES.value("canonical_bytes", "str-nfd-is-not-folded-to-nfc", args=["café"])
CASES.value("canonical_bytes", "str-cjk", args=["日本語"])
CASES.value("canonical_bytes", "str-astral-emoji", args=["\U0001f600"])
CASES.value("canonical_bytes", "str-byte-order-mark", args=["﻿"])
CASES.value("canonical_bytes", "str-noncharacters", args=["￾￿"])
CASES.value("canonical_bytes", "str-zero-width-and-bidi", args=["​‮"])
CASES.value("canonical_bytes", "str-escaped-looking-text", args=["\\u00e9 and \\n"])
CASES.value("canonical_bytes", "str-long-ascii", args=["x" * 1_000])
# A lone surrogate is encoded by json without complaint (ensure_ascii is off) and refused by the UTF-8 step.
CASES.refusal("canonical_bytes", "str-lone-surrogate", args=["\ud800"], raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\ud800' in position 1: surrogates not allowed",
              guard=ENCODED)
CASES.refusal("canonical_bytes", "str-lone-low-surrogate-after-text", args=["ab\udfff"],
              raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\udfff' in position 3: surrogates not allowed",
              guard=ENCODED)
CASES.refusal("canonical_bytes", "key-lone-surrogate", args=[{"\ud800": 1}], raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\ud800' in position 2: surrogates not allowed",
              guard=ENCODED)
CASES.value("canonical_bytes", "str-lowest-astral-character", args=["\U00010000"])
# Keys: sorted by code point (not UTF-16 unit, not locale), compared as text.
CASES.value("canonical_bytes", "keys-sorted", args=[{"b": 1, "a": 2, "c": 3}])
CASES.value("canonical_bytes", "keys-reverse-insertion-order", args=[{"z": 1, "y": 2, "x": 3, "w": 4}])
CASES.value("canonical_bytes", "keys-upper-before-lower", args=[{"b": 1, "B": 2, "a": 3, "A": 4}])
CASES.value("canonical_bytes", "keys-digit-text-sorts-as-text", args=[{"10": 1, "9": 2, "2": 3, "1": 4}])
CASES.value("canonical_bytes", "keys-prefix-sorts-first", args=[{"ab": 1, "a": 2, "": 3, "abc": 4}])
CASES.value("canonical_bytes", "keys-non-ascii-after-ascii", args=[{"é": 1, "z": 2, "日": 3, "a": 4}])
# U+FFFF is above every BMP unit but below the astral plane by code point; UTF-16 would put the astral key first.
CASES.value("canonical_bytes", "keys-astral-after-bmp-by-code-point", args=[{"\U0001f600": 1, "￿": 2, "퟿": 3}])
CASES.value("canonical_bytes", "keys-with-escapes", args=[{'q"uote': 1, "back\\slash": 2, "line\nfeed": 3, "tab\t": 4}])
CASES.value("canonical_bytes", "keys-empty-string", args=[{"": 1}])
CASES.value("canonical_bytes", "keys-nested-sorted-independently", args=[{"b": {"d": 1, "c": 2}, "a": {"f": 3, "e": 4}}])
CASES.value("canonical_bytes", "keys-inside-list-sorted", args=[[{"b": 1, "a": 2}, {"d": 3, "c": 4}]])
CASES.value("canonical_bytes", "same-dict-two-insertion-orders-agree", args=[{"a": 1, "b": 2}])
CASES.value("canonical_bytes", "same-dict-two-insertion-orders-agree-reversed", args=[{"b": 2, "a": 1}])
# Non-text keys are converted by json before sorting: all of one kind sort together, mixed kinds do not compare.
CASES.value("canonical_bytes", "keys-int-become-text", args=[{2: "a", 1: "b", 10: "c"}])
CASES.value("canonical_bytes", "keys-bool-become-text", args=[{True: "a", False: "b"}])
CASES.value("canonical_bytes", "keys-none-becomes-null", args=[{None: 1}])
CASES.value("canonical_bytes", "keys-float-become-text", args=[{1.5: "a", 0.25: "b"}])
CASES.value("canonical_bytes", "keys-negative-zero-float", args=[{-0.0: 1}])
CASES.refusal("canonical_bytes", "keys-int-and-str-do-not-compare", args=[{1: "a", "b": "c"}],
              raises="builtins.TypeError", message="'<' not supported between instances of 'str' and 'int'", guard=DUMPS)
CASES.refusal("canonical_bytes", "keys-bool-and-str-do-not-compare", args=[{True: "a", "b": "c"}],
              raises="builtins.TypeError", message="'<' not supported between instances of 'str' and 'bool'",
              guard=DUMPS)
CASES.refusal("canonical_bytes", "keys-none-and-str-do-not-compare", args=[{None: "a", "b": "c"}],
              raises="builtins.TypeError", message="'<' not supported between instances of 'str' and 'NoneType'",
              guard=DUMPS)
CASES.refusal("canonical_bytes", "key-decimal", args=[{Decimal("1"): 1}], raises="builtins.TypeError",
              message="keys must be str, int, float, bool or None, not decimal.Decimal", guard=DUMPS)
CASES.refusal("canonical_bytes", "key-bytes", args=[{b"a": 1}], raises="builtins.TypeError",
              message="keys must be str, int, float, bool or None, not bytes", guard=DUMPS)
CASES.refusal("canonical_bytes", "key-tuple", args=[{(1, 2): 1}], raises="builtins.TypeError",
              message="keys must be str, int, float, bool or None, not tuple", guard=DUMPS)
# 1 and True are one dict key, so only one entry survives to be written.
CASES.value("canonical_bytes", "keys-one-and-true-collapse", args=[dict([(1, "first"), (True, "second")])])
# Nesting.
CASES.value("canonical_bytes", "nested-mixed", args=[{"z": [1, {"y": [True, None, 1.5, "é"]}], "a": {"b": {"c": []}}}])
CASES.value("canonical_bytes", "nested-list-written-out", args=[NESTED])
CASES.value("canonical_bytes", "nested-list-depth-100", args=[deep(100)])
CASES.value("canonical_bytes", "nested-dict-depth-100", args=[deep_dict(100)])
CASES.value("canonical_bytes", "nested-empty-containers", args=[{"a": [], "b": {}, "c": [[], {}], "d": [{}]}])
CASES.value("canonical_bytes", "wide-dict", args=[{f"key{number:03d}": number for number in range(59, -1, -1)}])
# Types the codec cannot write are refused, each by json itself.
CASES.refusal("canonical_bytes", "decimal-value", args=[Decimal("1.5")], raises="builtins.TypeError",
              message="Object of type Decimal is not JSON serializable", guard=DUMPS)
CASES.refusal("canonical_bytes", "bytes-value", args=[b"abc"], raises="builtins.TypeError",
              message="Object of type bytes is not JSON serializable", guard=DUMPS)
CASES.refusal("canonical_bytes", "bytearray-value", args=[bytearray(b"abc")], raises="builtins.TypeError",
              message="Object of type bytearray is not JSON serializable", guard=DUMPS)
CASES.refusal("canonical_bytes", "set-value", args=[{1, 2}], raises="builtins.TypeError",
              message="Object of type set is not JSON serializable", guard=DUMPS)
CASES.refusal("canonical_bytes", "frozenset-value", args=[frozenset({1})], raises="builtins.TypeError",
              message="Object of type frozenset is not JSON serializable", guard=DUMPS)
CASES.refusal("canonical_bytes", "decimal-inside-a-list", args=[[1, [Decimal("2")]]], raises="builtins.TypeError",
              message="Object of type Decimal is not JSON serializable", guard=DUMPS)
CASES.refusal("canonical_bytes", "dataclass-value", args=[obj("WorkspaceRevision", files={}, directories=())],
              raises="builtins.TypeError", message="Object of type WorkspaceRevision is not JSON serializable",
              guard=DUMPS)
# What the call leaves behind: arguments are not changed by it.
CASES.value("canonical_bytes", "argument-is-left-alone", args=[{"b": [2, 1], "a": {"d": 1, "c": 2}}])

# ----------------------------------------------------------------------------- content_id
CASES.value("content_id", "empty-domain-and-none", args=["", None])
CASES.value("content_id", "ascii-domain", args=["evidence-workspace-revision/v1", {"files": []}])
CASES.value("content_id", "schema-domain-and-empty-dict", args=[SCHEMA, {}])
CASES.value("content_id", "domain-names-are-separate-identities-a", args=["domain-a", {"k": 1}])
CASES.value("content_id", "domain-names-are-separate-identities-b", args=["domain-b", {"k": 1}])
CASES.value("content_id", "value-key-order-does-not-change-it", args=["d", {"a": 1, "b": 2}])
CASES.value("content_id", "value-key-order-does-not-change-it-reversed", args=["d", {"b": 2, "a": 1}])
CASES.value("content_id", "int-and-float-and-bool-differ-int", args=["d", 1])
CASES.value("content_id", "int-and-float-and-bool-differ-float", args=["d", 1.0])
CASES.value("content_id", "int-and-float-and-bool-differ-bool", args=["d", True])
CASES.value("content_id", "keyword-arguments", kwargs={"domain": "d", "value": [1, 2]})
CASES.value("content_id", "non-ascii-domain", args=["domäne/日本語/\U0001f600", [1]])
CASES.value("content_id", "domain-with-crlf-and-tab", args=["a\r\nb\tc", "x"])
CASES.value("content_id", "domain-with-lf", args=["a\nb", "x"])
CASES.value("content_id", "domain-with-cr", args=["a\rb", "x"])
# The separator is a NUL byte, so a domain that ends in NUL and one that does not are different inputs.
CASES.value("content_id", "domain-with-trailing-nul", args=["d\x00", "x"])
CASES.value("content_id", "domain-with-embedded-nul", args=["d\x00e", "x"])
CASES.value("content_id", "domain-without-nul-same-value", args=["d", "x"])
CASES.value("content_id", "long-domain", args=["d" * 1_000, "x"])
CASES.value("content_id", "string-value-with-lone-nul-and-controls", args=["d", "\x00\x1f\x7f"])
CASES.value("content_id", "string-value-non-ascii", args=["d", "é"])
CASES.value("content_id", "string-value-nfd", args=["d", "é"])
CASES.value("content_id", "string-value-crlf", args=["d", "a\r\nb"])
CASES.value("content_id", "nested-value", args=["d", {"z": [1, {"y": None}], "a": deep(20)}])
CASES.value("content_id", "newline-is-part-of-the-hashed-bytes", args=["d", ""])
CASES.value("content_id", "large-value", args=["d", {f"k{number}": [number] * 4 for number in range(40)}])
CASES.refusal("content_id", "domain-lone-surrogate", args=["\ud800", 1], raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\ud800' in position 0: surrogates not allowed",
              guard=DOMAIN)
CASES.refusal("content_id", "domain-lone-surrogate-after-text", args=["ab\udfff", 1],
              raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\udfff' in position 2: surrogates not allowed",
              guard=DOMAIN)
CASES.refusal("content_id", "domain-bytes", args=[b"d", 1], raises="builtins.AttributeError",
              message="'bytes' object has no attribute 'encode'", guard=DOMAIN)
CASES.refusal("content_id", "domain-none", args=[None, 1], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'encode'", guard=DOMAIN)
CASES.refusal("content_id", "domain-int", args=[7, 1], raises="builtins.AttributeError",
              message="'int' object has no attribute 'encode'", guard=DOMAIN)
CASES.refusal("content_id", "value-nan", args=["d", float("nan")], raises="builtins.ValueError",
              message="Out of range float values are not JSON compliant: nan", guard=DUMPS)
CASES.refusal("content_id", "value-infinity", args=["d", float("inf")], raises="builtins.ValueError",
              message="Out of range float values are not JSON compliant: inf", guard=DUMPS)
CASES.refusal("content_id", "value-decimal", args=["d", Decimal("1")], raises="builtins.TypeError",
              message="Object of type Decimal is not JSON serializable", guard=DUMPS)
CASES.refusal("content_id", "value-set", args=["d", {1}], raises="builtins.TypeError",
              message="Object of type set is not JSON serializable", guard=DUMPS)
CASES.refusal("content_id", "value-mixed-key-kinds", args=["d", {1: "a", "b": "c"}], raises="builtins.TypeError",
              message="'<' not supported between instances of 'str' and 'int'", guard=DUMPS)
CASES.refusal("content_id", "value-lone-surrogate", args=["d", "\ud800"], raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\ud800' in position 1: surrogates not allowed",
              guard=ENCODED)
CASES.refusal("content_id", "value-int-over-the-text-digit-limit", args=["d", 10**4300], raises="builtins.ValueError",
              message="Exceeds the limit (4300 digits) for integer string conversion; use sys.set_int_max_str_digits() "
                      "to increase the limit", guard=DUMPS)
CASES.value("content_id", "value-int-at-the-text-digit-limit", args=["d", 10**4299])

# ----------------------------------------------------------------------------- WorkspaceRevision
# The dataclass stores both fields exactly as given and checks nothing.
CASES.value("WorkspaceRevision", "plain-fields", args=[{"a": b"x"}, (".",)])
CASES.value("WorkspaceRevision", "empty-fields", args=[{}, ()])
CASES.value("WorkspaceRevision", "fields-by-keyword", kwargs={"files": {"b": b"", "a": b"\r\n"}, "directories": ("z", "a")})
CASES.value("WorkspaceRevision", "unchecked-field-types", args=["not a mapping", None])
# The manifest, identity and description of a revision are pure functions of its two fields.
CASES.value("WorkspaceRevision.manifest", "empty", receiver=EMPTY_REVISION)
CASES.value("WorkspaceRevision.manifest", "files-sorted-by-name", receiver=new(FILES, (".", "a", "b")))
CASES.value("WorkspaceRevision.manifest", "directories-keep-their-order", receiver=new({}, ("z", ".", "a")))
CASES.value("WorkspaceRevision.manifest", "empty-file-and-line-endings",
            receiver=new({"empty": b"", "cr": b"\r", "lf": b"\n", "crlf": b"\r\n"}, (".",)))
CASES.value("WorkspaceRevision.manifest", "non-ascii-names", receiver=new({"日本.txt": b"x", "é/ü.txt": b"y"}, (".", "é")))
CASES.value("WorkspaceRevision.manifest", "binary-content-hash", receiver=new({"all": bytes(range(256))}, (".",)))
CASES.value("WorkspaceRevision.manifest", "directories-given-as-a-list", receiver=new({}, ["b", "a"]))
CASES.refusal("WorkspaceRevision.manifest", "non-bytes-content", receiver=new({"a": "text"}, (".",)),
              raises="builtins.TypeError", message="Strings must be encoded before hashing",
              guard="hashlib.sha256(data).hexdigest()")
CASES.refusal("WorkspaceRevision.manifest", "non-text-names-do-not-sort", receiver=new({"a": b"x", 1: b"y"}, (".",)),
              raises="builtins.TypeError", message="'<' not supported between instances of 'int' and 'str'",
              guard="sorted(self.files.items())")
CASES.value("WorkspaceRevision.revision_id", "empty", receiver=EMPTY_REVISION)
CASES.value("WorkspaceRevision.revision_id", "with-files", receiver=new(FILES, (".", "a", "b")))
CASES.value("WorkspaceRevision.revision_id", "insertion-order-is-not-an-input",
            receiver=new({"a.txt": b"one", "b/two.txt": b"two\r\n", "é.bin": bytes(range(256))}, (".", "a", "b")))
CASES.value("WorkspaceRevision.revision_id", "file-content-changes-it", receiver=new({"a": b"1"}, (".",)))
CASES.value("WorkspaceRevision.revision_id", "file-content-changes-it-other", receiver=new({"a": b"2"}, (".",)))
CASES.value("WorkspaceRevision.describe", "empty", receiver=EMPTY_REVISION)
CASES.value("WorkspaceRevision.describe", "with-files", receiver=new(FILES, (".", "a", "b")))
CASES.value("WorkspaceRevision.describe", "one-file", receiver=new({"only": b"x"}, (".",)))
CASES.refusal("WorkspaceRevision.describe", "non-bytes-content", receiver=new({"a": None}, (".",)),
              raises="builtins.TypeError", message="object supporting the buffer API required",
              guard="hashlib.sha256(data).hexdigest()")


# ----------------------------------------------------------------------------- refuse
# The error each capture failure is raised as: the code decides whether it can be retried and what to do next.
REFUSAL = "stem.ScriptRefusal"
for slug, code in (("changed", "EVIDENCE_REVISION_CHANGED"), ("limit", "EVIDENCE_REVISION_LIMIT"),
                   ("unsafe", "EVIDENCE_REVISION_UNSAFE"), ("unsupported", "EVIDENCE_REVISION_UNSUPPORTED"),
                   ("invalid", "EVIDENCE_REVISION_INVALID"), ("unknown", "SOMETHING_ELSE"), ("empty", ""),
                   ("lowercase-changed", "evidence_revision_changed"), ("changed-with-trailing-space", "EVIDENCE_REVISION_CHANGED "),
                   ("changed-with-trailing-lf", "EVIDENCE_REVISION_CHANGED\n"), ("non-ascii", "é"), ("lone-surrogate", "\ud800")):
    CASES.value("refuse", f"code-{slug}", args=[code, "Workspace changed during capture."])
CASES.value("refuse", "message-empty", args=["EVIDENCE_REVISION_LIMIT", ""])
CASES.value("refuse", "message-crlf", args=["EVIDENCE_REVISION_LIMIT", "a\r\nb"])
CASES.value("refuse", "message-lf-cr-and-tab", args=["EVIDENCE_REVISION_LIMIT", "a\nb\rc\td"])
CASES.value("refuse", "message-non-ascii", args=["EVIDENCE_REVISION_LIMIT", "café 日本 \U0001f600"])
CASES.value("refuse", "message-lone-surrogate", args=["EVIDENCE_REVISION_LIMIT", "\ud800"])
CASES.value("refuse", "message-long", args=["EVIDENCE_REVISION_LIMIT", "x" * 1_000])
CASES.value("refuse", "no-details", args=["EVIDENCE_REVISION_UNSAFE", "m"])
CASES.value("refuse", "one-detail", args=["EVIDENCE_REVISION_UNSAFE", "m"], kwargs={"path": "a/b"})
# The order of the keyword arguments is part of the vector: the details keep it.
CASES.value("refuse", "details-keep-their-order", args=["EVIDENCE_REVISION_UNSAFE", "m"], kwargs={"z": 1, "a": 2, "m": 3})
CASES.value("refuse", "details-keep-the-reverse-order", args=["EVIDENCE_REVISION_UNSAFE", "m"], kwargs={"m": 3, "a": 2, "z": 1})
CASES.value("refuse", "details-with-a-non-ascii-name", args=["EVIDENCE_REVISION_UNSAFE", "m"], kwargs={"é": 1})
CASES.value("refuse", "details-with-a-non-ascii-name-after-ascii", args=["EVIDENCE_REVISION_UNSAFE", "m"], kwargs={"b": 1, "日本": 2, "a": 3})
CASES.value("refuse", "details-of-every-kind", args=["EVIDENCE_REVISION_LIMIT", "m"], kwargs={
    "none": None, "flag": True, "number": 3, "ratio": 0.5, "text": "é\r\n", "raw": b"\x00\xff",
    "items": [1, (2,), {"k": "v"}], "decimal": Decimal("1.50"), "location": Path("a/b"), "members": {2, 1}})
CASES.value("refuse", "details-with-the-capture-bounds", args=["EVIDENCE_REVISION_LIMIT", "Workspace exceeds the capture bound."],
            kwargs={"max_files": 10_000, "max_bytes": 256 * 1024 * 1024, "max_file_bytes": 16 * 1024 * 1024})
CASES.value("refuse", "keyword-code-and-message", kwargs={"code": "EVIDENCE_REVISION_CHANGED", "message": "m"})
CASES.value("refuse", "code-is-not-checked-to-be-text", args=[7, "m"])
CASES.value("refuse", "message-is-not-checked-to-be-text", args=["EVIDENCE_REVISION_LIMIT", None])

# ----------------------------------------------------------------------------- windows_refusal
# A native read failure is translated into a capture error by the text of the failure alone.
for slug, error in (("changed", ValueError("usage_workspace_changed")),
                    ("bound-exceeded", ValueError("usage_workspace_bound_exceeded")),
                    ("other-reason", ValueError("usage_something_else")), ("no-arguments", ValueError()),
                    ("empty-message", ValueError("")), ("two-arguments", ValueError("usage_workspace_changed", 1)),
                    ("number-argument", ValueError(7)), ("trailing-space", ValueError("usage_workspace_changed ")),
                    ("uppercase", ValueError("USAGE_WORKSPACE_CHANGED")), ("prefix-only", ValueError("usage_workspace_")),
                    ("trailing-crlf", ValueError("usage_workspace_changed\r\n")), ("non-ascii", ValueError("usage_workspace_é")),
                    ("lone-surrogate", ValueError("\ud800")), ("long", ValueError("x" * 1_000)),
                    ("key-error-quotes-its-text", KeyError("usage_workspace_changed")),
                    ("os-error", OSError("usage_workspace_bound_exceeded")),
                    ("plain-exception", Exception("usage_workspace_changed")),
                    ("runtime-error", RuntimeError("usage_workspace_bound_exceeded"))):
    CASES.value("windows_refusal", slug, args=[error])
CASES.value("windows_refusal", "keyword-argument", kwargs={"error": ValueError("usage_workspace_changed")})

# ----------------------------------------------------------------------------- capture_workspace
# Only the argument check runs before the directory tree is read: it refuses a bad attempt count, and a good one
# goes on to read the tree. The root named here is never opened.
ROOT = Path("/conformance-root-that-is-never-read")
ATTEMPTS = "Capture attempts must be between one and three."
NOT_AN_INT = "type(max_attempts) is not int"
OUT_OF_RANGE = "not 1 <= max_attempts <= MAX_ATTEMPTS"
BEYOND = "effectful: every count that passes the check goes on to read the directory tree"
for slug, attempts in (("zero", 0), ("four", 4), ("negative", -1), ("huge", 10**30), ("true", True), ("false", False),
                       ("float-integral", 1.0), ("float", 2.5), ("text", "2"), ("none", None), ("decimal", Decimal("2")),
                       ("list", [2]), ("bytes", b"2")):
    CASES.refusal("capture_workspace", f"attempts-{slug}", args=[ROOT], kwargs={"max_attempts": attempts},
                  raises=REFUSAL, message=ATTEMPTS, beyond=BEYOND,
                  # False is a bool and below one, but the second operand is not evaluated once the first refuses it.
                  guard=OUT_OF_RANGE if type(attempts) is int else NOT_AN_INT)
CASES.refusal("capture_workspace", "root-is-not-looked-at-first", args=[None], kwargs={"max_attempts": "1"}, raises=REFUSAL,
              message=ATTEMPTS, guard=NOT_AN_INT,
              beyond=BEYOND)

# ----------------------------------------------------------------------------- observe_tree
# Only the conversion of the root to text runs before the tree is read: a root that is not a path is refused there,
# and every path goes on to read the directory tree. No root named here is ever opened.
FSPATH = "os.fspath(root)"
FSPATH_BEYOND = "effectful: every root that is a path goes on to read the directory tree"
for slug, root, kind in (("none", None, "NoneType"), ("int", 5, "int"), ("list", ["a"], "list"), ("dict", {}, "dict"),
                         ("bool", True, "bool"), ("float", 1.5, "float")):
    CASES.refusal("observe_tree", f"root-{slug}-is-not-a-path", args=[root], raises="builtins.TypeError",
                  message=f"expected str, bytes or os.PathLike object, not {kind}", guard=FSPATH, beyond=FSPATH_BEYOND)
# ----------------------------------------------------------------------------- names without vectors
CASES.refusal_only("observe_tree", "every root that is a path goes on to read the directory tree from disk")
CASES.refusal_only("capture_workspace", "every call that passes the argument check goes on to read a directory tree from disk")
CASES.exclude("observation", "unencodable: takes an os.stat_result, which has no encoding")
CASES.exclude("read_observed_file", "effectful: reads one file from disk through directory descriptors and compares it with a stat observation")
CASES.exclude("capture_windows_files", "effectful: reads and pins every file of a directory tree on disk and loads a platform module")
CASES.exclude("WorkspaceRevision.materialize", "unencodable: returns a context manager, which has no encoding, and writes a temporary directory tree")
# What the argument check lets through to the file system.
CASES.unreached("root = Path(root).expanduser().resolve()", "effectful: resolves the root against the file system")
CASES.unreached("for attempt in range(max_attempts):", "effectful: every attempt captures the directory tree from disk")
CASES.unreached('raise AssertionError("bounded capture loop must return or refuse")',
                "effectful: reached only after attempts that capture the directory tree from disk")
CASES.unreached("file_count = 0", "effectful: reached only by roots that are paths, which go on to read the directory tree")
CASES.unreached("byte_count = 0", "effectful: reached only by roots that are paths, which go on to read the directory tree")
CASES.unreached("entry_count = 0", "effectful: reached only by roots that are paths, which go on to read the directory tree")
CASES.unreached("while pending:", "effectful: every pass lists and stats a directory on disk")
CASES.unreached(("return result", 2), "effectful: reached only after the directory tree was read")
# Private helpers that only the excluded names use.
CASES.unreached("class _DirectoryPins", "excluded: read_observed_file, an effectful name, uses it; capture_workspace builds it only in attempts declared effectful")
CASES.unreached("def _write_read_only(", "excluded: WorkspaceRevision.materialize, an unencodable name, is its only caller")
