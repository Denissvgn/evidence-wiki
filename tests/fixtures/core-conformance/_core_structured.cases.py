"""Conformance cases for ``_core_structured``: inputs and the intended outcome of each.

Pointer walking, scalar rendering, equality and the verdict on one anchor are pure
functions of a parsed document, a pointer and an expected value, and they are the whole
stem. A value case names no value; capture stores what the basis returns. A refusal case
names the class reference and message it expects and, as ``guard``, the expression the
exception comes from. The pointer, scalar and equality vectors were first captured from
``_structured_view``, which defined this code before it moved here; each keeps its id,
and that stem's ledger retires it there. Comments say why an input was chosen.
"""

from decimal import Decimal

from tests._conformance_cases import Cases

CASES = Cases("_core_structured")

DOC = {
    "supplier_quote": {"price": "23.99 EUR", "amount": 23.99, "count": 3, "ok": True, "none": None, "tags": ["a", "b"]},
    "items": [{"sku": "x1", "qty": 2}, {"sku": "x2", "qty": 0}, [10, 20]],
    "a/b": "slash key",
    "m~n": "tilde key",
    "": "empty key",
    " ": "space key",
    "0": "digit key",
    "01": "padded digit key",
    "-": "dash key",
    "~1": "literal tilde one",
    "é": "accent key",
    "line\nfeed": "lf key",
    "crlf\r\n": "crlf key",
    "\ud800": "lone surrogate key",
    "list": ["zero", "one", "two"],
    "nested": {"a": {"b": {"c": [{"d": "deep"}]}}},
    "empty_object": {},
    "empty_array": [],
}
TEXT_DIGITS = 4300  # the longest integer that converts to text by default

SEARCH = "_INVALID_ESCAPE_RE.search(token)"
FULLMATCH = "_ARRAY_INDEX_RE.fullmatch(token)"
TO_TEXT = "str(value)"
TO_INDEX = "int(token)"


def nested_lists(depth):
    """``["x"]`` inside ``depth - 1`` further single-entry lists."""
    result = ["x"]
    for _ in range(depth - 1):
        result = [result]
    return result

# ----------------------------------------------------------------------------- constants
for name in ("RESULT_ANCHOR_POINTER_NOT_FOUND", "RESULT_ANCHOR_TARGET_NOT_SCALAR", "RESULT_ANCHOR_VALUE_MISMATCH",
             "POINTER_FAILURE_INVALID_POINTER", "POINTER_FAILURE_INVALID_ESCAPE", "POINTER_FAILURE_MISSING_MEMBER",
             "POINTER_FAILURE_INVALID_INDEX", "POINTER_FAILURE_INDEX_OUT_OF_RANGE", "POINTER_FAILURE_NON_CONTAINER", "PointerFailureKind",
             "RESULT_VERIFIED", "ANCHOR_VERDICT_REMEDIATION"):
    CASES.constant(name)

# ----------------------------------------------------------------------------- dataclasses
CASES.value("PointerResolution", "ok-with-defaults", args=[True, "/a"], kwargs={"value": 1})
CASES.value("PointerResolution", "every-field", args=[False, "/a/0"], kwargs={
    "value": None, "result": "anchor_pointer_not_found", "detail": "d", "failure_kind": "invalid_index",
    "failed_token_index": 1, "container_path": "/a", "container_kind": "array", "traversed_array": True})
CASES.value("PointerResolution", "value-is-any-type", args=[True, ""], kwargs={"value": {"x": [Decimal("1.0")]}})

# ----------------------------------------------------------------------------- normalize_pointer
for slug, pointer in (("empty", ""), ("root-slash", "/"), ("rooted", "/a/b"), ("unrooted", "a/b"), ("single-token", "a"),
                      ("double-slash", "//"), ("unrooted-empty-token", "a//b"), ("trailing-slash", "a/"),
                      ("leading-space-is-not-stripped", " /a"), ("tilde", "~0~1"), ("non-ascii", "é/日本"),
                      ("crlf", "a\r\nb"), ("lf-first", "\n"), ("tab", "\t/a"), ("lone-surrogate", "\ud800"),
                      ("astral", "\U0001f600/x"), ("digits", "0"), ("dash", "-"), ("dot", "."), ("backslash", "\\a")):
    CASES.value("normalize_pointer", slug, args=[pointer])
# Anything that is not text reads as the empty pointer.
for slug, other in (("none", None), ("int", 5), ("float", 1.5), ("bool", True), ("bytes", b"/a"), ("list", ["a"]),
                    ("tuple", ("a",)), ("dict", {"a": 1}), ("decimal", Decimal("1"))):
    CASES.value("normalize_pointer", f"non-text-{slug}", args=[other])

# ----------------------------------------------------------------------------- unescape_token
for slug, token in (("empty", ""), ("plain", "abc"), ("tilde-zero", "~0"), ("tilde-one", "~1"), ("tilde-zero-one", "~01"),
                    ("tilde-one-zero", "~10"), ("tilde-one-one", "~11"), ("tilde-zero-zero", "~00"),
                    ("both", "a~1b~0c"), ("many", "~1~0~1~0"), ("tilde-zero-before-text", "~0abc"),
                    ("slash-is-kept", "a/b"), ("non-ascii", "é~1日"), ("crlf", "a\r\n~1"), ("tab", "\t~0"),
                    ("lone-surrogate", "\ud800~1"), ("astral", "\U0001f600~0"), ("long", "~1" * 10_000),
                    ("double-escape-is-single-pass", "~01~10")):
    CASES.value("unescape_token", slug, args=[token])
for slug, token in (("lone-tilde", "~"), ("tilde-two", "~2"), ("trailing-tilde", "a~"), ("tilde-letter", "~a"),
                    ("tilde-tilde", "~~0"), ("tilde-minus", "~-"), ("tilde-space", "~ "), ("tilde-newline", "~\n"),
                    ("tilde-fullwidth-zero", "~０"), ("tilde-arabic-zero", "~٠"), ("late-bad-escape", "~0~1~0~"),
                    ("bad-escape-after-long-prefix", "x" * 10_000 + "~9")):
    CASES.value("unescape_token", f"invalid-{slug}", args=[token])
for slug, token, kind in (("none", None, "NoneType"), ("int", 5, "int"), ("list", ["~"], "list")):
    CASES.refusal("unescape_token", f"not-text-{slug}", args=[token], raises="builtins.TypeError",
                  message=f"expected string or bytes-like object, got '{kind}'", guard=SEARCH)
CASES.refusal("unescape_token", "bytes", args=[b"~0"], raises="builtins.TypeError",
              message="cannot use a string pattern on a bytes-like object", guard=SEARCH)

# ----------------------------------------------------------------------------- is_array_index_token
for slug, token in (("zero", "0"), ("one", "1"), ("nine", "9"), ("ten", "10"), ("large", "9" * 30), ("zero-then-digits-no", "1" + "0" * 400)):
    CASES.value("is_array_index_token", f"index-{slug}", args=[token])
for slug, token in (("empty", ""), ("leading-zero", "01"), ("double-zero", "00"), ("plus", "+1"), ("minus", "-1"),
                    ("append-token", "-"), ("space-before", " 1"), ("space-after", "1 "), ("trailing-lf", "1\n"),
                    ("trailing-crlf", "1\r\n"), ("leading-lf", "\n1"), ("tab", "1\t"), ("decimal-point", "1.0"),
                    ("exponent", "1e2"), ("hex", "0x1"), ("underscore", "1_0"), ("letter", "a"), ("arabic-indic-digit", "١"),
                    ("fullwidth-digit", "１"), ("superscript", "²"), ("lone-surrogate", "\ud800"), ("astral", "\U0001f600"),
                    ("tilde", "~0"), ("slash", "1/2"), ("zero-padded-long", "0" * 50 + "1")):
    CASES.value("is_array_index_token", f"not-index-{slug}", args=[token])
for slug, token, kind in (("none", None, "NoneType"), ("int", 1, "int"), ("list", ["1"], "list")):
    CASES.refusal("is_array_index_token", f"not-text-{slug}", args=[token], raises="builtins.TypeError",
                  message=f"expected string or bytes-like object, got '{kind}'", guard=FULLMATCH)
CASES.refusal("is_array_index_token", "bytes", args=[b"1"], raises="builtins.TypeError",
              message="cannot use a string pattern on a bytes-like object", guard=FULLMATCH)

# ----------------------------------------------------------------------------- is_scalar
for slug, scalar in (("string", "a"), ("empty-string", ""), ("int", 0), ("negative-int", -5), ("huge-int", 10**40),
                     ("float", 1.5), ("nan", float("nan")), ("infinity", float("inf")), ("negative-zero", -0.0),
                     ("true", True), ("false", False), ("none", None), ("lone-surrogate", "\ud800")):
    CASES.value("is_scalar", f"scalar-{slug}", args=[scalar])
for slug, other in (("list", []), ("list-of-scalars", [1]), ("dict", {}), ("dict-with-keys", {"a": 1}), ("tuple", (1,)),
                    ("empty-tuple", ()), ("bytes", b"a"), ("bytearray", bytearray(b"a")),
                    ("set", {1}), ("frozenset", frozenset({1}))):
    CASES.value("is_scalar", f"not-scalar-{slug}", args=[other])

# ----------------------------------------------------------------------------- canonical_scalar
for slug, scalar in (("true", True), ("false", False), ("none", None), ("zero", 0), ("int", 42), ("negative-int", -7),
                     ("int-64-bit-max", 2**63 - 1), ("large-int", 10**30), ("float", 1.5), ("integral-float", 1.0),
                     ("float-tenth", 0.1), ("float-third", 1 / 3), ("negative-zero", -0.0), ("float-zero", 0.0),
                     ("float-exponent", 1e22), ("float-small-exponent", 1e-7), ("float-largest", 1.7976931348623157e308),
                     ("float-smallest", 5e-324), ("float-nan", float("nan")), ("float-infinity", float("inf")),
                     ("float-negative-infinity", float("-inf")), ("float-below-exponent-switch", 9999999999999998.0),
                     ("float-at-exponent-switch", 1e16), ("string", "abc"), ("empty-string", ""), ("string-spaces", "  a  "),
                     ("string-lf", "a\nb"), ("string-cr", "a\rb"), ("string-crlf", "a\r\nb"), ("string-tab", "a\tb"),
                     ("string-non-ascii", "café 日本"), ("string-astral", "\U0001f600"), ("string-lone-surrogate", "\ud800"),
                     ("string-nul", "\x00"), ("string-looks-like-number", "1.50"), ("string-looks-like-bool", "true"),
                     ("string-nfd", "é"), ("int-at-text-digit-limit", 10**(TEXT_DIGITS - 1)),
                     ("negative-int-at-text-digit-limit", -(10**(TEXT_DIGITS - 1)))):
    CASES.value("canonical_scalar", f"scalar-{slug}", args=[scalar])
for slug, other in (("list", []), ("list-of-scalars", [1, "a"]), ("dict", {}), ("dict-with-keys", {"a": 1}),
                    ("tuple", (1,)), ("bytes", b"1"), ("bytearray", bytearray(b"1")),
                    ("set", {1}), ("frozenset", frozenset({1}))):
    CASES.value("canonical_scalar", f"not-scalar-{slug}", args=[other])
CASES.refusal("canonical_scalar", "int-over-text-digit-limit", args=[10**TEXT_DIGITS], raises="builtins.ValueError",
              message="Exceeds the limit (4300 digits) for integer string conversion; use sys.set_int_max_str_digits() "
                      "to increase the limit", guard=TO_TEXT)
CASES.refusal("canonical_scalar", "negative-int-over-text-digit-limit", args=[-(10**TEXT_DIGITS)],
              raises="builtins.ValueError",
              message="Exceeds the limit (4300 digits) for integer string conversion; use sys.set_int_max_str_digits() "
                      "to increase the limit", guard=TO_TEXT)

# ----------------------------------------------------------------------------- parse_decimal
for slug, text in (("integer", "5"), ("zero", "0"), ("signed-plus", "+5"), ("signed-minus", "-5"), ("fraction", "1.50"),
                   ("trailing-dot", "5."), ("leading-dot", ".5"), ("signed-leading-dot", "-.5"), ("exponent", "1e5"),
                   ("exponent-capital", "1E5"), ("exponent-plus", "1e+5"), ("exponent-minus", "1e-5"),
                   ("fraction-and-exponent", "-.5e3"), ("trailing-dot-exponent", "5.e2"), ("negative-zero", "-0"),
                   ("negative-zero-fraction", "-0.00"), ("leading-zeros", "007"), ("long-integer", "9" * 400),
                   ("long-fraction", "0." + "1" * 400), ("exponent-at-decimal-limit", "1e999999999"),
                   ("exponent-beyond-context-limit", "1e1000000000"), ("small-exponent-beyond-context-limit", "1e-1000000000"),
                   ("zero-with-exponent", "0e5"), ("surrounding-spaces", "  1.5  "), ("surrounding-lf", "\n1.5\n"),
                   ("surrounding-crlf", "\r\n1.5\r\n"), ("surrounding-tab", "\t1.5\t"), ("surrounding-nbsp", " 1.5 "),
                   ("surrounding-ideographic-space", "　1.5　"), ("surrounding-line-separator", " 1.5 ")):
    CASES.value("parse_decimal", f"literal-{slug}", args=[text])
for slug, text in (("empty", ""), ("spaces-only", "   "), ("nan", "NaN"), ("signaling-nan", "sNaN"), ("infinity", "Infinity"),
                   ("inf", "inf"), ("negative-infinity", "-Infinity"), ("nan-lowercase", "nan"), ("hex", "0x10"),
                   ("underscore", "1_000"), ("inner-space", "1 000"), ("two-dots", "1.2.3"), ("lone-dot", "."),
                   ("lone-sign", "+"), ("sign-then-dot", "-."), ("double-sign", "--1"), ("exponent-without-digits", "1e"),
                   ("exponent-sign-only", "1e+"), ("exponent-first", "e5"), ("dotted-exponent", "1e5.5"),
                   ("comma", "1,5"), ("currency-suffix", "23.99 EUR"), ("currency-prefix", "$5"), ("percent", "5%"),
                   ("arabic-indic-digit", "١"), ("fullwidth-digit", "１"), ("superscript-digit", "²"),
                   ("fullwidth-sign", "＋1"), ("minus-sign-char", "−1"), ("zero-width-space", "1​"),
                   ("lone-surrogate", "\ud800"), ("exponent-too-large", "1e999999999999999999999"),
                   ("exponent-too-small", "1e-999999999999999999999"), ("zero-with-huge-exponent", "0e99999999999999999999"),
                   ("embedded-lf", "1\n2"), ("embedded-nul", "1\x00"), ("word", "five"), ("leading-zero-hex", "00x1")):
    CASES.value("parse_decimal", f"not-a-literal-{slug}", args=[text])
for slug, other in (("none", None), ("int", 5), ("float", 1.5), ("bool", True), ("decimal", Decimal("1")), ("bytes", b"1"),
                    ("list", ["1"])):
    CASES.value("parse_decimal", f"non-text-{slug}", args=[other])

# ----------------------------------------------------------------------------- resolve_pointer
# The empty pointer is the whole document; "/" is the member whose key is empty.
CASES.value("resolve_pointer", "empty-pointer-is-the-document", args=[DOC, ""])
CASES.value("resolve_pointer", "empty-pointer-on-scalar-document", args=["text", ""])
CASES.value("resolve_pointer", "empty-pointer-on-none-document", args=[None, ""])
CASES.value("resolve_pointer", "empty-pointer-on-list-document", args=[[1, [2]], ""])
CASES.value("resolve_pointer", "slash-is-the-empty-key", args=[DOC, "/"])
CASES.value("resolve_pointer", "string-member", args=[DOC, "/supplier_quote/price"])
CASES.value("resolve_pointer", "unrooted-pointer-is-prefixed", args=[DOC, "supplier_quote/price"])
CASES.value("resolve_pointer", "number-member", args=[DOC, "/supplier_quote/amount"])
CASES.value("resolve_pointer", "int-member", args=[DOC, "/supplier_quote/count"])
CASES.value("resolve_pointer", "bool-member", args=[DOC, "/supplier_quote/ok"])
CASES.value("resolve_pointer", "none-member-is-a-value", args=[DOC, "/supplier_quote/none"])
CASES.value("resolve_pointer", "subtree-member", args=[DOC, "/supplier_quote"])
CASES.value("resolve_pointer", "empty-object-member", args=[DOC, "/empty_object"])
CASES.value("resolve_pointer", "empty-array-member", args=[DOC, "/empty_array"])
CASES.value("resolve_pointer", "array-first", args=[DOC, "/list/0"])
CASES.value("resolve_pointer", "array-last", args=[DOC, "/list/2"])
CASES.value("resolve_pointer", "array-of-objects", args=[DOC, "/items/1/sku"])
CASES.value("resolve_pointer", "array-in-array", args=[DOC, "/items/2/1"])
CASES.value("resolve_pointer", "array-multi-digit-index", args=[[*range(12)], "/11"])
CASES.value("resolve_pointer", "array-index-ten-is-not-one-then-zero", args=[[*range(12)], "/10"])
CASES.value("resolve_pointer", "deep-member", args=[DOC, "/nested/a/b/c/0/d"])
CASES.value("resolve_pointer", "slash-escaped-key", args=[DOC, "/a~1b"])
CASES.value("resolve_pointer", "tilde-escaped-key", args=[DOC, "/m~0n"])
CASES.value("resolve_pointer", "escaped-tilde-then-one-is-literal", args=[DOC, "/~01"])
CASES.value("resolve_pointer", "digit-key-on-object", args=[DOC, "/0"])
CASES.value("resolve_pointer", "padded-digit-key-on-object", args=[DOC, "/01"])
CASES.value("resolve_pointer", "dash-key-on-object", args=[DOC, "/-"])
CASES.value("resolve_pointer", "space-key", args=[DOC, "/ "])
CASES.value("resolve_pointer", "non-ascii-key", args=[DOC, "/é"])
CASES.value("resolve_pointer", "lf-key", args=[DOC, "/line\nfeed"])
CASES.value("resolve_pointer", "crlf-key", args=[DOC, "/crlf\r\n"])
CASES.value("resolve_pointer", "lone-surrogate-key", args=[DOC, "/\ud800"])
CASES.value("resolve_pointer", "astral-key", args=[{"\U0001f600": 1}, "/\U0001f600"])
CASES.value("resolve_pointer", "nested-empty-key", args=[{"": {"": 1}}, "//"])
CASES.value("resolve_pointer", "trailing-slash-reaches-the-empty-key", args=[{"a": {"": "x"}}, "/a/"])
CASES.value("resolve_pointer", "traversed-array-then-object", args=[DOC, "/items/0/qty"])
CASES.value("resolve_pointer", "object-only-path-has-not-traversed-an-array", args=[DOC, "/nested/a"])
CASES.value("resolve_pointer", "key-case-is-exact", args=[{"Key": 1, "key": 2}, "/key"])
CASES.value("resolve_pointer", "object-in-array-key-is-a-token", args=[[{"0": "zero"}], "/0/0"])
CASES.value("resolve_pointer", "list-document", args=[["a", ["b"]], "/1/0"])
CASES.value("resolve_pointer", "keyword-arguments", kwargs={"obj": DOC, "pointer": "/list/1"})
CASES.value("resolve_pointer", "depth-64", args=[{"k": {"k": {"k": {"k": {"k": {"k": {"k": {"k": 1}}}}}}}}, "/k/k/k/k/k/k/k/k"])
CASES.value("resolve_pointer", "deep-array-chain", args=[nested_lists(9), "/0" * 9])
CASES.value("resolve_pointer", "deep-array-chain-200", args=[nested_lists(200), "/0" * 200])
CASES.value("resolve_pointer", "deep-array-chain-then-missing-key", args=[nested_lists(30), "/0" * 30 + "/x"])
CASES.value("resolve_pointer", "wide-object", args=[{f"k{number}": number for number in range(500)}, "/k499"])
CASES.value("resolve_pointer", "long-key", args=[{"x" * 10_000: 1}, "/" + "x" * 10_000])
CASES.value("resolve_pointer", "float-value-with-nan", args=[{"n": float("nan")}, "/n"])
CASES.value("resolve_pointer", "tuple-document-root", args=[(1, 2), ""])
# Failures, one kind each: the pointer, the container, the token and the detail text are all recorded.
CASES.value("resolve_pointer", "missing-key-at-root", args=[DOC, "/nope"])
CASES.value("resolve_pointer", "missing-key-deep", args=[DOC, "/nested/a/x"])
CASES.value("resolve_pointer", "missing-key-after-array", args=[DOC, "/items/0/nope"])
CASES.value("resolve_pointer", "missing-key-case-differs", args=[DOC, "/Nested"])
CASES.value("resolve_pointer", "missing-key-prefix-only", args=[DOC, "/supplier_quote/pri"])
CASES.value("resolve_pointer", "missing-key-trailing-space", args=[DOC, "/supplier_quote/price "])
CASES.value("resolve_pointer", "missing-key-non-ascii", args=[DOC, "/é"])
CASES.value("resolve_pointer", "missing-key-crlf-detail", args=[DOC, "/a\r\nb"])
CASES.value("resolve_pointer", "missing-key-lone-surrogate-detail", args=[DOC, "/\udfff"])
CASES.value("resolve_pointer", "missing-key-in-empty-object", args=[DOC, "/empty_object/a"])
CASES.value("resolve_pointer", "missing-empty-key", args=[{"a": 1}, "/"])
CASES.value("resolve_pointer", "missing-key-unescaped-in-detail", args=[DOC, "/a~1c"])
CASES.value("resolve_pointer", "invalid-escape-lone-tilde", args=[DOC, "/a~"])
CASES.value("resolve_pointer", "invalid-escape-tilde-two", args=[DOC, "/~2"])
CASES.value("resolve_pointer", "invalid-escape-after-valid-step", args=[DOC, "/nested/a~9"])
CASES.value("resolve_pointer", "invalid-escape-after-array-step", args=[DOC, "/list/0/~"])
CASES.value("resolve_pointer", "invalid-escape-checked-before-the-member-lookup", args=[{"~": 1}, "/~"])
CASES.value("resolve_pointer", "invalid-escape-on-a-scalar-container", args=[DOC, "/supplier_quote/price/~x"])
CASES.value("resolve_pointer", "invalid-index-leading-zero", args=[DOC, "/list/01"])
CASES.value("resolve_pointer", "invalid-index-plus", args=[DOC, "/list/+1"])
CASES.value("resolve_pointer", "invalid-index-minus", args=[DOC, "/list/-1"])
CASES.value("resolve_pointer", "invalid-index-append-token", args=[DOC, "/list/-"])
CASES.value("resolve_pointer", "invalid-index-empty", args=[DOC, "/list/"])
CASES.value("resolve_pointer", "invalid-index-word", args=[DOC, "/list/first"])
CASES.value("resolve_pointer", "invalid-index-decimal-point", args=[DOC, "/list/1.0"])
CASES.value("resolve_pointer", "invalid-index-space", args=[DOC, "/list/ 1"])
CASES.value("resolve_pointer", "invalid-index-trailing-lf", args=[DOC, "/list/1\n"])
CASES.value("resolve_pointer", "invalid-index-arabic-indic-digit", args=[DOC, "/list/١"])
CASES.value("resolve_pointer", "invalid-index-on-empty-array", args=[DOC, "/empty_array/x"])
CASES.value("resolve_pointer", "invalid-index-in-nested-array", args=[DOC, "/items/2/x"])
CASES.value("resolve_pointer", "invalid-index-escaped-slash", args=[DOC, "/list/1~1"])
CASES.value("resolve_pointer", "invalid-index-root-array", args=[["a"], "/x"])
CASES.value("resolve_pointer", "index-at-length", args=[DOC, "/list/3"])
CASES.value("resolve_pointer", "index-far-beyond-length", args=[DOC, "/list/99"])
CASES.value("resolve_pointer", "index-into-empty-array", args=[DOC, "/empty_array/0"])
CASES.value("resolve_pointer", "index-at-length-in-nested-array", args=[DOC, "/items/2/2"])
CASES.value("resolve_pointer", "index-one-past-a-single-entry", args=[["only"], "/1"])
CASES.value("resolve_pointer", "index-huge", args=[DOC, "/list/" + "9" * 30])
CASES.value("resolve_pointer", "index-at-the-text-digit-limit", args=[DOC, "/list/1" + "0" * (TEXT_DIGITS - 1)])
CASES.refusal("resolve_pointer", "index-over-the-text-digit-limit", args=[DOC, "/list/1" + "0" * TEXT_DIGITS],
              raises="builtins.ValueError",
              message="Exceeds the limit (4300 digits) for integer string conversion: value has 4301 digits; use "
                      "sys.set_int_max_str_digits() to increase the limit", guard=TO_INDEX)
CASES.value("resolve_pointer", "non-container-string", args=[DOC, "/supplier_quote/price/x"])
CASES.value("resolve_pointer", "non-container-number", args=[DOC, "/supplier_quote/amount/x"])
CASES.value("resolve_pointer", "non-container-int", args=[DOC, "/supplier_quote/count/0"])
CASES.value("resolve_pointer", "non-container-bool", args=[DOC, "/supplier_quote/ok/x"])
CASES.value("resolve_pointer", "non-container-null", args=[DOC, "/supplier_quote/none/x"])
CASES.value("resolve_pointer", "non-container-after-array", args=[DOC, "/list/0/x"])
CASES.value("resolve_pointer", "non-container-document-string", args=["text", "/x"])
CASES.value("resolve_pointer", "non-container-document-none", args=[None, "/x"])
CASES.value("resolve_pointer", "non-container-document-int", args=[5, "/0"])
CASES.value("resolve_pointer", "non-container-tuple", args=[{"t": (1, 2)}, "/t/0"])
CASES.value("resolve_pointer", "non-container-bytes", args=[{"b": b"ab"}, "/b/0"])
CASES.value("resolve_pointer", "non-container-detail-quotes-the-token", args=[DOC, "/supplier_quote/price/a\r\nb"])
# A pointer that is not text: the failure names its type and reads as the empty pointer.
for slug, other in (("none", None), ("int", 5), ("float", 1.5), ("bool", False), ("list", ["a"]), ("dict", {"a": 1}),
                    ("bytes", b"/a"), ("tuple", ("a",))):
    CASES.value("resolve_pointer", f"pointer-not-text-{slug}", args=[DOC, other])
CASES.value("resolve_pointer", "pointer-not-text-names-the-document-kind-array", args=[[1], None])
CASES.value("resolve_pointer", "pointer-not-text-names-the-document-kind-string", args=["s", 7])
CASES.value("resolve_pointer", "pointer-not-text-names-the-document-kind-none", args=[None, 7])
CASES.value("resolve_pointer", "pointer-not-text-names-the-document-kind-number", args=[1.5, 7])
CASES.value("resolve_pointer", "pointer-not-text-names-the-document-kind-boolean", args=[True, 7])
CASES.value("resolve_pointer", "argument-is-left-alone", args=[{"b": [2, 1], "a": {"d": 1}}, "/b/0"])

# ----------------------------------------------------------------------------- expected_matches
# Booleans and null: the expected value must spell the same word, case and surrounding space aside.
for target in (True, False, None):
    word = {True: "true", False: "false", None: "null"}[target]
    for slug, expected in (("word", word), ("upper", word.upper()), ("title", word.title()), ("spaces", f"  {word}\t"),
                           ("crlf", f"\r\n{word}\r\n"), ("nbsp", f" {word} "), ("inner-space", word[:2] + " " + word[2:])):
        CASES.value("expected_matches", f"{word}-target-expected-{slug}", args=[target, expected])
CASES.value("expected_matches", "true-target-expected-true-bool", args=[True, True])
CASES.value("expected_matches", "false-target-expected-false-bool", args=[False, False])
CASES.value("expected_matches", "none-target-expected-none", args=[None, None])
CASES.value("expected_matches", "true-target-expected-false-bool", args=[True, False])
CASES.value("expected_matches", "false-target-expected-true-bool", args=[False, True])
CASES.value("expected_matches", "true-target-expected-one-int", args=[True, 1])
CASES.value("expected_matches", "false-target-expected-zero-int", args=[False, 0])
CASES.value("expected_matches", "true-target-expected-one-float", args=[True, 1.0])
CASES.value("expected_matches", "none-target-expected-python-none-word", args=[None, "None"])
CASES.value("expected_matches", "none-target-expected-empty", args=[None, ""])
CASES.value("expected_matches", "none-target-expected-false", args=[None, False])
CASES.value("expected_matches", "true-target-expected-yes", args=[True, "yes"])
CASES.value("expected_matches", "true-target-expected-t", args=[True, "t"])
CASES.value("expected_matches", "true-target-expected-non-ascii-case", args=[True, "TRUEı"])
# Case folding is not lower-casing: the long s folds to "s" but lower-cases to itself, so only folding
# makes "falſe" spell false. No character folds to a letter of "true" or "null" while lower-casing
# to something else, so the same comparison on true and null has no input of this kind.
CASES.value("expected_matches", "false-target-expected-long-s", args=[False, "falſe"])
CASES.value("expected_matches", "false-target-expected-long-s-upper-and-spaces", args=[False, "  FALſE\n"])
CASES.value("expected_matches", "true-target-expected-long-s-in-false", args=[True, "falſe"])
CASES.value("expected_matches", "none-target-expected-long-s-in-false", args=[None, "falſe"])
# Numbers compare as Decimals, so the spelling does not matter and units do.
for slug, target, expected in (("same-text", 23.99, "23.99"), ("trailing-zero", 23.99, "23.990"), ("float", 23.99, 23.99),
                               ("units", 23.99, "23.99 EUR"), ("different-value", 23.99, "23.98"),
                               ("int-text", 3, "3"), ("int-text-fraction-zero", 3, "3.0"), ("int-float", 3, 3.0),
                               ("int-int", 3, 3), ("int-other-int", 3, 4), ("int-exponent", 100, "1e2"),
                               ("int-capital-exponent", 100, "1E+2"), ("int-signed", 3, "+3"), ("negative", -3, "-3.0"),
                               ("negative-vs-positive", -3, "3"), ("zero-negative-zero", 0, "-0"),
                               ("negative-zero-float", -0.0, "0"), ("zero-float-text", 0.0, "0.00"),
                               ("tenth", 0.1, "0.1"), ("tenth-as-float", 0.1, 0.1), ("noise-sum", 0.1 + 0.2, "0.3"),
                               ("noise-sum-exact", 0.1 + 0.2, "0.30000000000000004"), ("third", 1 / 3, "0.3333333333333333"),
                               ("large-float", 1e22, "1e22"), ("large-float-plain", 1e22, "10000000000000000000000"),
                               ("small-float", 1e-7, "0.0000001"), ("smallest-float", 5e-324, "5e-324"),
                               ("surrounding-space", 3, " 3 "), ("surrounding-crlf", 3, "\r\n3\r\n"),
                               ("leading-dot", 0.5, ".5"), ("trailing-dot", 5, "5."), ("empty-expected", 3, ""),
                               ("word-expected", 3, "three"), ("hex-expected", 16, "0x10"), ("underscore-expected", 1000, "1_000"),
                               ("nan-expected", 3, "NaN"), ("infinity-expected", 3, "Infinity"),
                               ("arabic-digit-expected", 1, "١"), ("fullwidth-digit-expected", 1, "１"),
                               ("expected-none", 3, None), ("expected-true", 1, True), ("expected-false", 0, False),
                               ("expected-huge-exponent", 3, "1e999999999999999999999"),
                               ("int-huge", 10**30, "1" + "0" * 30), ("int-huge-vs-float", 10**30, 1e30),
                               ("nan-target", float("nan"), "nan"), ("nan-target-expected-nan", float("nan"), float("nan")),
                               ("nan-target-expected-number", float("nan"), "1"), ("nan-target-expected-zero", float("nan"), 0),
                               ("infinity-target", float("inf"), "inf"), ("infinity-target-expected-infinity", float("inf"), float("inf")),
                               ("infinity-target-expected-number", float("inf"), "1e999"),
                               ("negative-infinity-target", float("-inf"), "-Infinity"),
                               ("negative-infinity-target-expected-number", float("-inf"), "-1"),
                               ("int-at-text-digit-limit", 10**(TEXT_DIGITS - 1), "1" + "0" * (TEXT_DIGITS - 1)),
                               ("huge-exponent-expected-vs-huge-target", 10**30, "1e30"),
                               ("exponent-beyond-context", 3, "1e1000000000")):
    CASES.value("expected_matches", f"number-{slug}", args=[target, expected])
# Text compares after the codebase's own normalization of both sides.
for slug, target, expected in (("equal", "abc", "abc"), ("case", "ABC", "abc"), ("different", "abc", "abd"), ("empty", "", ""),
                               ("empty-vs-text", "", "a"), ("units", "23.99 EUR", "23.99 EUR"),
                               ("units-vs-bare-number", "23.99 EUR", 23.99), ("contained", "abc", "b"), ("container", "b", "abc"),
                               ("whitespace-collapsed", "a   b", "a b"), ("lf-vs-space", "a\nb", "a b"), ("crlf-vs-space", "a\r\nb", "a b"),
                               ("tab-vs-space", "a\tb", "a b"), ("cr-vs-space", "a\rb", "a b"),
                               ("surrounding-whitespace", "  a  ", "a"), ("nbsp", "a b", "a b"),
                               ("curly-apostrophe", "it’s", "it's"), ("curly-double-quotes", "“q”", '"q"'),
                               ("en-dash", "a–b", "a-b"), ("em-dash", "a—b", "a-b"),
                               ("accent", "café", "CAFÉ"), ("decomposed-accent", "café", "café"),
                               ("accent-dropped", "café", "cafe"), ("sharp-s", "straße", "STRASSE"),
                               ("ligature", "ﬁle", "file"), ("fullwidth", "ＡＢ", "ab"), ("roman-numeral", "Ⅳ", "iv"),
                               ("circled-digit", "①", "1"), ("non-ascii-equal", "日本", "日本"),
                               ("astral-equal", "\U0001f600", "\U0001f600"), ("astral-different", "\U0001f600", "\U0001f601"),
                               ("turkish-dotless", "I", "ı"), ("lone-surrogate-equal", "\ud800", "\ud800"),
                               ("lone-surrogate-different", "\ud800", "\udfff"), ("nul", "a\x00b", "a\x00b"),
                               ("zero-width-space", "a​b", "ab"), ("expected-number-int", "5", 5),
                               ("expected-number-float", "1.5", 1.5), ("expected-bool-true", "true", True),
                               ("expected-bool-capital", "True", True), ("expected-none", "null", None),
                               ("expected-none-word", "None", None), ("expected-bool-vs-text-no", "yes", True),
                               ("expected-list", "a", ["a"]), ("expected-dict", "a", {"a": 1}), ("expected-bytes", "a", b"a"),
                               ("expected-tuple", "a", ("a",)),
                               ("repeated-equal", "x" * 64, "x" * 64), ("repeated-differs-at-the-end", "x" * 64, "x" * 63 + "y")):
    CASES.value("expected_matches", f"text-{slug}", args=[target, expected])
# A target that is not a scalar never matches, whatever is expected.
for slug, target in (("list", ["a"]), ("empty-list", []), ("dict", {"a": 1}), ("empty-dict", {}), ("tuple", ("a",)),
                     ("bytes", b"a"), ("set", {1})):
    CASES.value("expected_matches", f"target-not-scalar-{slug}", args=[target, "a"])
    CASES.value("expected_matches", f"target-not-scalar-{slug}-and-expected-the-same", args=[target, target])
CASES.value("expected_matches", "target-not-scalar-decimal", args=[Decimal("1"), "a"])
# An expected value that is not a scalar never matches either.
for slug, expected in (("list", ["a"]), ("empty-list", []), ("dict", {"a": 1}), ("tuple", (1,)), ("bytes", b"1"),
                       ("set", {1})):
    for kind, target in (("string", "a"), ("int", 1), ("bool", True), ("none", None)):
        CASES.value("expected_matches", f"expected-not-scalar-{slug}-target-{kind}", args=[target, expected])
for kind, target in (("string", "a"), ("bool", True), ("none", None)):
    CASES.value("expected_matches", f"expected-not-scalar-decimal-target-{kind}", args=[target, Decimal("1")])
CASES.value("expected_matches", "keyword-arguments", kwargs={"target": 3, "expected": "3.0"})
CASES.refusal("expected_matches", "target-int-over-text-digit-limit", args=[10**TEXT_DIGITS, "1"], raises="builtins.ValueError",
              message="Exceeds the limit (4300 digits) for integer string conversion; use sys.set_int_max_str_digits() "
                      "to increase the limit", guard=TO_TEXT)
CASES.refusal("expected_matches", "expected-int-over-text-digit-limit", args=[1, 10**TEXT_DIGITS], raises="builtins.ValueError",
              message="Exceeds the limit (4300 digits) for integer string conversion; use sys.set_int_max_str_digits() "
                      "to increase the limit", guard=TO_TEXT)
CASES.refusal("expected_matches", "target-negative-int-over-text-digit-limit", args=[-(10**TEXT_DIGITS), "1"],
              raises="builtins.ValueError",
              message="Exceeds the limit (4300 digits) for integer string conversion; use sys.set_int_max_str_digits() "
                      "to increase the limit", guard=TO_TEXT)

CASES.unreached(("return False", 2), "unreachable: Decimal(str(target)) cannot fail for the int and float targets that reach it; "
                "a number's text is always a valid decimal literal, and an integer too long for text is refused earlier")

# ----------------------------------------------------------------------------- verify_anchor
# The document is already parsed: nothing is read, and the same inputs a loaded sidecar gets in
# _structured_view.resolve_anchor decide the same way here.
for slug, pointer, expected in (
        ("string-equal", "/supplier_quote/price", "23.99 EUR"), ("string-case-and-space", "supplier_quote/price", " 23.99  eur "),
        ("number-text", "/supplier_quote/amount", "23.99"), ("number-float", "/supplier_quote/amount", 23.99),
        ("number-trailing-zero", "/supplier_quote/amount", "23.990"), ("int", "/supplier_quote/count", "3.0"),
        ("bool-true", "/supplier_quote/ok", "TRUE"), ("bool-python", "/supplier_quote/ok", True),
        ("null", "/supplier_quote/none", "null"), ("null-python", "/supplier_quote/none", None),
        ("array-member", "/list/1", "one"), ("array-of-objects", "/items/1/qty", 0), ("array-of-objects-text", "/items/0/qty", "2"),
        ("escaped-key", "/a~1b", "SLASH KEY"), ("empty-key", "/", "empty key"), ("non-ascii-key", "/é", "ACCENT KEY"),
        ("crlf-key", "/crlf\r\n", "crlf key"), ("lone-surrogate-key", "/\ud800", "lone surrogate key"),
        ("deep", "/nested/a/b/c/0/d", "deep")):
    CASES.value("verify_anchor", f"verified-{slug}", args=[DOC, pointer, expected])
for slug, pointer, expected in (
        ("string", "/supplier_quote/price", "23.98 EUR"), ("string-contained", "/supplier_quote/price", "23.99"),
        ("number", "/supplier_quote/amount", "23.98"), ("number-with-units", "/supplier_quote/amount", "23.99 EUR"),
        ("bool", "/supplier_quote/ok", "false"), ("bool-vs-number", "/supplier_quote/ok", 1), ("null", "/supplier_quote/none", "None"),
        ("empty-expected", "/supplier_quote/price", ""), ("empty-key-vs-null", "/", "null"),
        ("crlf-in-expected-message", "/supplier_quote/price", "a\r\nb"), ("non-ascii-in-expected-message", "/supplier_quote/price", "日本"),
        ("lone-surrogate-in-expected-message", "/supplier_quote/price", "\ud800")):
    CASES.value("verify_anchor", f"mismatch-{slug}", args=[DOC, pointer, expected])
# An expected value no scalar can equal is named by its JSON type in the message.
for slug, expected in (("list", ["23.99 EUR"]), ("dict", {"a": 1}), ("bytes", b"x"), ("tuple", ("a",))):
    CASES.value("verify_anchor", f"mismatch-expected-not-scalar-{slug}", args=[DOC, "/supplier_quote/price", expected])
for slug, pointer in (("object", "/supplier_quote"), ("array", "/list"), ("document", ""), ("empty-object", "/empty_object"),
                      ("empty-array", "/empty_array"), ("nested-array", "/items/2")):
    CASES.value("verify_anchor", f"target-not-scalar-{slug}", args=[DOC, pointer, "x"])
CASES.value("verify_anchor", "target-not-scalar-checked-before-expected", args=[DOC, "/list", ["a"]])
CASES.value("verify_anchor", "target-tuple-is-named-by-type", args=[{"t": (1,)}, "/t", "x"])
for slug, pointer in (("missing-key", "/nope"), ("missing-deep", "/nested/x/y"), ("invalid-escape", "/a~"),
                      ("invalid-index", "/list/01"), ("index-out-of-range", "/list/3"), ("non-container", "/supplier_quote/price/x"),
                      ("unrooted-missing", "nope")):
    CASES.value("verify_anchor", f"pointer-{slug}", args=[DOC, pointer, "x"])
for slug, pointer in (("none", None), ("int", 5), ("list", ["a"])):
    CASES.value("verify_anchor", f"pointer-not-text-{slug}", args=[DOC, pointer, "x"])
# Any parsed JSON value is a document: an array, a scalar at the root, or nothing at all.
CASES.value("verify_anchor", "list-document", args=[[1, 2], "/1", 2])
CASES.value("verify_anchor", "scalar-document-root", args=["text", "", "text"])
CASES.value("verify_anchor", "scalar-document-has-no-members", args=["text", "/a", "x"])
CASES.value("verify_anchor", "none-document-root-is-null", args=[None, "", None])
CASES.value("verify_anchor", "none-document-has-no-members", args=[None, "/a", "x"])
CASES.value("verify_anchor", "keyword-arguments", kwargs={"document": DOC, "pointer": "/list/2", "expected": "TWO"})
CASES.value("verify_anchor", "target-int-at-text-digit-limit", args=[{"n": 10**(TEXT_DIGITS - 1)}, "/n", "1" + "0" * (TEXT_DIGITS - 1)])
CASES.refusal("verify_anchor", "target-int-over-text-digit-limit", args=[{"n": 10**TEXT_DIGITS}, "/n", "1"],
              raises="builtins.ValueError",
              message="Exceeds the limit (4300 digits) for integer string conversion; use sys.set_int_max_str_digits() "
                      "to increase the limit", guard=TO_TEXT)
CASES.refusal("verify_anchor", "expected-int-over-text-digit-limit", args=[{"n": 1}, "/n", 10**TEXT_DIGITS],
              raises="builtins.ValueError",
              message="Exceeds the limit (4300 digits) for integer string conversion; use sys.set_int_max_str_digits() "
                      "to increase the limit", guard=TO_TEXT)
CASES.refusal("verify_anchor", "index-over-text-digit-limit", args=[DOC, "/list/1" + "0" * TEXT_DIGITS, "x"],
              raises="builtins.ValueError",
              message="Exceeds the limit (4300 digits) for integer string conversion: value has 4301 digits; use "
                      "sys.set_int_max_str_digits() to increase the limit", guard=TO_INDEX)

# ----------------------------------------------------------------------------- decimals
# A Decimal is a number like any other: a program that reads JSON may ask for them.
AMOUNTS = {"price": Decimal("23.990"), "count": Decimal("3"), "large": Decimal("1E+3"), "small": Decimal("0.00000001"),
           "none": Decimal("NaN"), "endless": Decimal("Infinity"), "below": Decimal("-0")}
for name, value in AMOUNTS.items():
    CASES.value("is_scalar", f"a-decimal-{name}", args=[value])
    CASES.value("canonical_scalar", f"a-decimal-{name}", args=[value])
for slug, target, expected in (
    ("a-decimal-and-its-text", Decimal("23.990"), "23.990"), ("a-decimal-and-a-shorter-text", Decimal("23.990"), "23.99"),
    ("a-decimal-and-a-float", Decimal("0.1"), 0.1), ("a-float-and-a-decimal", 0.1, Decimal("0.1")),
    ("a-decimal-and-an-integer", Decimal("3"), 3), ("an-integer-and-a-decimal", 3, Decimal("3.0")),
    ("a-decimal-and-a-truth-value", Decimal("1"), True), ("a-truth-value-and-a-decimal", True, Decimal("1")),
    ("two-decimals", Decimal("1.50"), Decimal("1.5")), ("two-decimals-that-differ", Decimal("1.50"), Decimal("1.6")),
    ("a-decimal-that-is-no-number-and-itself", Decimal("NaN"), Decimal("NaN")), ("a-text-and-a-decimal", "1.5", Decimal("1.5")),
    ("a-large-decimal-and-its-digits", Decimal("1E+3"), "1000"), ("a-decimal-and-nothing", Decimal("1"), None),
):
    CASES.value("expected_matches", slug, args=[target, expected])
CASES.value("resolve_pointer", "a-decimal-holds-nothing", args=[{"d": Decimal("1.5")}, "/d/x"])
CASES.value("resolve_pointer", "a-document-that-is-a-decimal", args=[Decimal("1.5"), ""])
CASES.value("resolve_pointer", "a-pointer-that-is-a-decimal", args=[DOC, Decimal("1")])
CASES.value("resolve_pointer", "a-pointer-that-is-no-text-into-a-decimal", args=[Decimal("1"), 7])
for slug, expected in (("a-decimal", Decimal("23.99")), ("text", "23.990"), ("another-decimal", Decimal("24"))):
    CASES.value("verify_anchor", f"a-decimal-of-the-document-and-{slug}", args=[AMOUNTS, "/price", expected])

# ----------------------------------------------------------------------------- ledger
for vector_id in ("is_scalar:not-scalar-decimal", "canonical_scalar:not-scalar-decimal", "resolve_pointer:non-container-decimal",
                  "resolve_pointer:pointer-not-text-decimal", "resolve_pointer:pointer-not-text-names-the-document-kind-other",
                  "expected_matches:text-expected-decimal", "expected_matches:target-not-scalar-decimal-and-expected-the-same",
                  "expected_matches:expected-not-scalar-decimal-target-int", "verify_anchor:mismatch-expected-not-scalar-decimal"):
    CASES.retire(vector_id, "withdrawn: a Decimal is a number like any other now")
