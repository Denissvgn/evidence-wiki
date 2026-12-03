"""Conformance cases for ``_market_evidence``: inputs and the intended outcome of each.

The stem validates a closure of delivered provider files (a record, the provider's pages, a
usage policy and a universe) for filing and price evidence, keeping every decimal as text and
reporting each hole in the delivery as a named gap. Every validator is a function of its
arguments: the field checks (``text``, ``day``, ``decimal``), the readers of the provider's
bytes, the per-section validators (``listings``, ``scope``, ``filing_observations``,
``price_observations``), the closure validator, the scalar rendering and the two comparisons
against a qualified interval. They are covered completely; ``validate_closure`` is called with
whole closures built here from literals, with digests computed by the standard library.

The price validator constructs a ``ZoneInfo`` from the request's time-zone name, which is a
library read of the zone database and is not a read by the stem; the names used here (and the
instants that go with them) are the ones that every zone source resolves the same way.

``inspect_market`` reads the workspace (or the host's state directory) once a record is selected
and a usage claim is acceptable; ``normalized_issues`` and ``consumer_issues`` depend on its
report. They are covered up to that point only: every refusal and every report that can be
produced without a read has a vector, and the statements that need a valid report (which only a
read of the original artifacts can supply) are declared unreached as effectful. A comment says
why each input was chosen.
"""

import hashlib
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from tests._conformance_cases import Cases

CASES = Cases("_market_evidence")

T0 = "2024-01-01T00:00:00Z"
BAR_T = "2024-01-02T14:30:00Z"
BAR_END = "2024-01-02T14:31:00Z"
DA = "sha256:" + hashlib.sha256(b"a").hexdigest()
DB = "sha256:" + hashlib.sha256(b"b").hexdigest()
ROOT = Path("conformance-root-that-is-never-read")
HOST = {"evidence_usage": {"state_id": "host"}}
PROFILE = "market_evidence/v1"
BAD_TEXT = "invalid_market_text"
BAD_FIELDS = "invalid_object_fields"
BAD_BOUND = "invalid_list_bound"
BAD_IDENTITY = "invalid_identity"
BAD_STAMP = "timestamp_requires_explicit_timezone"
BAD_DECIMAL = "invalid_market_decimal"
RAISES = "stem.EvidenceInvalid"


def utc(*parts):
    return datetime(*parts, tzinfo=timezone.utc)


def refuse(target, slug, reason, guard, *args, kw=None, **more):
    CASES.refusal(target, slug, args=list(args), kwargs=kw, raises=RAISES, message=reason, guard=guard, **more)


def sha(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def blob(value):
    return json.dumps(value).encode()


def without(mapping, *keys):
    return {key: value for key, value in mapping.items() if key not in keys}


def member(path, data, role="input"):
    return {"path": path, "content_hash": sha(data), "size_bytes": len(data), "role": role}


def ref(path, data):
    return {"path": path, "content_hash": sha(data)}


# ----------------------------------------------------------------------------- shapes of the inputs
def listing(**changes):
    item = {"issuer_id": "iss", "listing_id": "lst", "provider_id": "prv", "venue": "XNAS", "symbol": "AAA",
            "issuer_name": "Alpha", "valid_from": T0, "valid_to": None, "currency": "USD", "status": "active",
            "status_at": T0}
    item.update(changes)
    return item


def members():
    return {"p.json": {"content_hash": DA}, "u.json": {"content_hash": DB}}


def pref(**changes):
    value = {"path": "p.json", "content_hash": DA}
    value.update(changes)
    return value


def universe(**changes):
    value = {"as_of": T0, "coverage": "complete", "listing_ids": [], "artifact": pref(path="u.json", content_hash=DB)}
    value.update(changes)
    return value


def action(kind="spin-off", **changes):
    value = {"listing_id": "lst", "type": kind, "effective_at": T0, "ratio": None, "amount": None, "currency": None,
             "artifact": pref()}
    value.update(changes)
    return value


def scope_value(**changes):
    value = {"provider": "sec", "retrieved_at": T0, "policy_reference": None, "durable_slice_id": "slice",
             "retrieval_instructions": "get", "conflicts": [], "excluded": [], "universe": universe(),
             "corporate_action_coverage": "complete", "corporate_actions": []}
    value.update(changes)
    return value


def policy(**changes):
    value = {"policy_id": "pol", "policy_revision": "r1", "artifact": pref()}
    value.update(changes)
    return value


def fact(**changes):
    value = {"end": "2023-12-31", "val": 100, "accn": "A1", "fy": 2023, "fp": "FY", "form": "10-K", "filed": "2024-02-01"}
    value.update(changes)
    return value


def filing_request(**changes):
    value = {"issuer_id": "iss", "cik": "0000000042", "taxonomy": "us-gaap", "tag": "Assets", "units": ["USD"],
             "periods": [{"start": None, "end": "2023-12-31"}], "accessions": []}
    value.update(changes)
    return value


def filing_page(**changes):
    value = {"cik": 42, "taxonomy": "us-gaap", "tag": "Assets", "entityName": "Alpha", "units": {"USD": [fact()]}}
    value.update(changes)
    return value


def expected_bar(**changes):
    value = {"listing_id": "lst", "symbol": "AAA", "start": BAR_T, "end": BAR_END}
    value.update(changes)
    return value


def price_request(**changes):
    value = {"symbols": ["AAA"], "start": "2024-01-02T00:00:00Z", "end": "2024-01-03T00:00:00Z", "timeframe": "1Min",
             "feed": "iex", "delay": "delayed", "currency": "USD", "adjustment": "raw", "asof": "-",
             "session": "regular", "calendar": "XNYS", "timezone": "America/New_York",
             "expected_bars": [expected_bar()]}
    value.update(changes)
    return value


def provenance(**changes):
    value = {"retrieved_at": "2024-01-03T00:00:00Z",
             "universe": {"as_of": T0, "coverage": "complete", "listing_ids": ["lst"], "artifact": None},
             "corporate_action_coverage": "complete", "corporate_actions": []}
    value.update(changes)
    return value


def bar(**changes):
    value = {"t": BAR_T, "o": "1", "h": "2", "l": "1", "c": "1.5", "v": 10, "n": 3, "vw": "1.2"}
    value.update(changes)
    return value


def price_page(bars=None, **changes):
    value = {"bars": {"AAA": [bar()] if bars is None else bars}, "next_page_token": None}
    value.update(changes)
    return value


def price_call(request=None, pages=None, identities=None, prov=None, gaps=None):
    return [price_request() if request is None else request, [price_page()] if pages is None else pages,
            [listing()] if identities is None else identities, provenance() if prov is None else prov,
            set() if gaps is None else gaps]


def filing_call(request=None, pages=None, identities=None, gaps=None):
    return [filing_request() if request is None else request, [filing_page()] if pages is None else pages,
            [listing()] if identities is None else identities, set() if gaps is None else gaps]


# ----------------------------------------------------------------------------- constants
for _constant in ("PROFILE", "SCHEMA", "RECORD", "MAX_PAGES", "MAX_OBSERVATIONS", "MAX_LISTINGS", "ROUTES"):
    CASES.constant(_constant)

# ----------------------------------------------------------------------------- profile_description
CASES.value("profile_description", "description")

# ----------------------------------------------------------------------------- require
CASES.value("require", "true-passes", args=[True, "r"])
CASES.value("require", "truthy-int-passes", args=[1, "r"])
CASES.value("require", "empty-reason-is-not-checked", args=[True, ""])
refuse("require", "false-refuses-with-the-reason", "some_reason", "raise EvidenceInvalid(reason)", False, "some_reason")
refuse("require", "zero-refuses", "zero", "raise EvidenceInvalid(reason)", 0, "zero")
refuse("require", "none-refuses", "none", "raise EvidenceInvalid(reason)", None, "none")
refuse("require", "empty-string-refuses", "empty", "raise EvidenceInvalid(reason)", "", "empty")

# ----------------------------------------------------------------------------- text
TEXT_RULE = "isinstance(value, str) and 0 < len(value) <= maximum and not any(ord(c) < 32 for c in value)"
CASES.value("text", "one-character", args=["a"])
CASES.value("text", "default-maximum-256", args=["a" * 256])
refuse("text", "over-default-maximum", BAD_TEXT, TEXT_RULE, "a" * 257)
CASES.value("text", "maximum-given-and-met", args=["abc"], kwargs={"maximum": 3})
refuse("text", "maximum-given-and-passed", BAD_TEXT, TEXT_RULE, "abcd", kw={"maximum": 3})
CASES.value("text", "maximum-4096", args=["b" * 4096], kwargs={"maximum": 4096})
refuse("text", "over-maximum-4096", BAD_TEXT, TEXT_RULE, "b" * 4097, kw={"maximum": 4096})
CASES.value("text", "maximum-1024", args=["c" * 1024], kwargs={"maximum": 1024})
refuse("text", "over-maximum-1024", BAD_TEXT, TEXT_RULE, "c" * 1025, kw={"maximum": 1024})
CASES.value("text", "maximum-positional", args=["xy", 2])
refuse("text", "maximum-positional-passed", BAD_TEXT, TEXT_RULE, "xyz", 2)
refuse("text", "empty", BAD_TEXT, TEXT_RULE, "")
refuse("text", "empty-with-large-maximum", BAD_TEXT, TEXT_RULE, "", kw={"maximum": 4096})
for _slug, _value in (("none", None), ("int", 5), ("bytes", b"a"), ("list", ["a"]), ("true", True), ("float", 1.5)):
    refuse("text", f"not-text-{_slug}", BAD_TEXT, TEXT_RULE, _value)
# Every code point below 32 is refused, the first one outside the range is not.
for _slug, _char in (("nul", "\x00"), ("tab", "\t"), ("lf", "\n"), ("cr", "\r"), ("us", "\x1f")):
    refuse("text", f"control-{_slug}-alone", BAD_TEXT, TEXT_RULE, _char)
refuse("text", "control-in-the-middle", BAD_TEXT, TEXT_RULE, "a\nb")
refuse("text", "crlf-at-the-end", BAD_TEXT, TEXT_RULE, "a\r\n")
refuse("text", "control-after-a-long-prefix", BAD_TEXT, TEXT_RULE, "a" * 255 + "\x01")
CASES.value("text", "space-is-the-first-allowed", args=[" "])
CASES.value("text", "delete-is-allowed", args=["\x7f"])
CASES.value("text", "non-ascii", args=["é日本\U0001f600"])
CASES.value("text", "lone-surrogate", args=["\ud800"])
CASES.value("text", "surrogate-pair-as-two-code-points", args=["\ud83d" + "\ude00"])
CASES.value("text", "length-is-in-code-points", args=["é" * 256])
refuse("text", "code-points-over-the-maximum", BAD_TEXT, TEXT_RULE, "é" * 257)

# ----------------------------------------------------------------------------- day
DAY_SHAPE = 'isinstance(value, str) and re.fullmatch(r"\\d{4}-\\d{2}-\\d{2}", value) is not None'
DAY_PARSE = "date.fromisoformat(value)"
BAD_DAY = "invalid_market_date"
CASES.value("day", "ordinary", args=["2024-05-17"])
CASES.value("day", "leap-day", args=["2024-02-29"])
CASES.value("day", "first-valid-day", args=["0001-01-01"])
CASES.value("day", "last-valid-day", args=["9999-12-31"])
CASES.value("day", "century-leap-day", args=["2000-02-29"])
refuse("day", "not-a-leap-year", BAD_DAY, DAY_PARSE, "2023-02-29")
refuse("day", "century-not-a-leap-year", BAD_DAY, DAY_PARSE, "1900-02-29")
refuse("day", "month-thirteen", BAD_DAY, DAY_PARSE, "2024-13-01")
refuse("day", "month-zero", BAD_DAY, DAY_PARSE, "2024-00-10")
refuse("day", "day-zero", BAD_DAY, DAY_PARSE, "2024-01-00")
refuse("day", "day-thirty-two", BAD_DAY, DAY_PARSE, "2024-01-32")
refuse("day", "year-zero", BAD_DAY, DAY_PARSE, "0000-01-01")
refuse("day", "april-thirty-one", BAD_DAY, DAY_PARSE, "2024-04-31")
# What the pattern alone refuses (``date.fromisoformat`` accepts these spellings).
refuse("day", "compact-form", BAD_DAY, DAY_SHAPE, "20240229")
refuse("day", "week-form", BAD_DAY, DAY_SHAPE, "2024-W01-1")
refuse("day", "trailing-lf", BAD_DAY, DAY_SHAPE, "2024-02-29\n")
refuse("day", "leading-space", BAD_DAY, DAY_SHAPE, " 2024-02-29")
refuse("day", "one-digit-month", BAD_DAY, DAY_SHAPE, "2024-2-29")
refuse("day", "two-digit-year", BAD_DAY, DAY_SHAPE, "24-02-29")
refuse("day", "empty", BAD_DAY, DAY_SHAPE, "")
refuse("day", "slashes", BAD_DAY, DAY_SHAPE, "2024/02/29")
refuse("day", "a-datetime", BAD_DAY, DAY_SHAPE, "2024-02-29T00:00:00Z")
refuse("day", "arabic-indic-digits-match-the-pattern", BAD_DAY, DAY_PARSE, "٢٠٢٤-٠٢-٢٩")
for _slug, _value in (("none", None), ("int", 20240229), ("bytes", b"2024-02-29"), ("list", ["2024-02-29"])):
    refuse("day", f"not-text-{_slug}", BAD_DAY, DAY_SHAPE, _value)

# ----------------------------------------------------------------------------- decimal
TYPE_RULE = "type(value) in {int, str, Decimal}"
LEN_RULE = "len(raw) <= 128"
FINITE = "number.is_finite()"
DIGITS = "len(number.as_tuple().digits) <= 64"
EXPONENT = "abs(number.as_tuple().exponent) <= 32"
PARSE = "Decimal(raw)"
BAD_BOUND_DECIMAL = "market_decimal_bound"
CASES.value("decimal", "int", args=[5])
CASES.value("decimal", "negative-int", args=[-5])
CASES.value("decimal", "zero-int", args=[0])
CASES.value("decimal", "str-keeps-trailing-zeros", args=["1.50"])
CASES.value("decimal", "str-integer", args=["10"])
CASES.value("decimal", "str-negative-zero", args=["-0"])
CASES.value("decimal", "str-negative-fraction", args=["-0.25"])
CASES.value("decimal", "str-plus-sign", args=["+3"])
CASES.value("decimal", "decimal-keeps-scale", args=[Decimal("2.500")])
CASES.value("decimal", "decimal-from-exponent-form", args=[Decimal("1E+2")])
CASES.value("decimal", "exponent-text-is-written-out", args=["1.5E+3"])
CASES.value("decimal", "small-exponent-text", args=["1E-3"])
CASES.value("decimal", "whitespace-is-stripped-by-the-parser", args=[" 7 "])
CASES.value("decimal", "underscores-are-accepted-by-the-parser", args=["1_0"])
CASES.value("decimal", "non-ascii-digits", args=["١٢٣"])
CASES.value("decimal", "leading-zeros", args=["000012"])
CASES.value("decimal", "exponent-at-the-positive-limit", args=["1E+32"])
CASES.value("decimal", "exponent-at-the-negative-limit", args=["1E-32"])
CASES.value("decimal", "fraction-at-the-scale-limit", args=["0." + "0" * 31 + "1"])
CASES.value("decimal", "sixty-four-digits", args=["9" * 64])
CASES.value("decimal", "sixty-four-digits-as-int", args=[10 ** 63])
CASES.value("decimal", "raw-text-at-128-characters", args=["0" * 128])
refuse("decimal", "exponent-over-the-positive-limit", BAD_BOUND_DECIMAL, EXPONENT, "1E+33")
refuse("decimal", "exponent-over-the-negative-limit", BAD_BOUND_DECIMAL, EXPONENT, "1E-33")
refuse("decimal", "fraction-over-the-scale-limit", BAD_BOUND_DECIMAL, EXPONENT, "0." + "0" * 32 + "1")
refuse("decimal", "sixty-five-digits", BAD_BOUND_DECIMAL, DIGITS, "9" * 65)
refuse("decimal", "sixty-five-digits-as-int", BAD_BOUND_DECIMAL, DIGITS, 10 ** 64)
refuse("decimal", "sixty-five-digits-with-a-point", BAD_BOUND_DECIMAL, DIGITS, "1" * 33 + "." + "1" * 32)
CASES.refusal("decimal", "raw-text-over-128-characters", args=["0" * 129], raises=RAISES, message=BAD_BOUND_DECIMAL,
              guard=LEN_RULE)
CASES.refusal("decimal", "wide-text-with-few-digits", args=[" " * 100 + "1" + " " * 28], raises=RAISES,
              message=BAD_BOUND_DECIMAL, guard=LEN_RULE)
refuse("decimal", "nan", BAD_BOUND_DECIMAL, FINITE, "NaN")
refuse("decimal", "signalling-nan", BAD_BOUND_DECIMAL, FINITE, "sNaN")
refuse("decimal", "infinity", BAD_BOUND_DECIMAL, FINITE, "Infinity")
refuse("decimal", "negative-infinity", BAD_BOUND_DECIMAL, FINITE, "-Inf")
refuse("decimal", "decimal-nan", BAD_BOUND_DECIMAL, FINITE, Decimal("NaN"))
refuse("decimal", "decimal-infinity", BAD_BOUND_DECIMAL, FINITE, Decimal("Infinity"))
refuse("decimal", "decimal-too-many-digits", BAD_BOUND_DECIMAL, DIGITS, Decimal("1" * 65))
refuse("decimal", "not-a-number", BAD_DECIMAL, PARSE, "abc")
refuse("decimal", "empty-text", BAD_DECIMAL, PARSE, "")
refuse("decimal", "two-points", BAD_DECIMAL, PARSE, "1.2.3")
refuse("decimal", "comma", BAD_DECIMAL, PARSE, "1,5")
refuse("decimal", "exponent-beyond-the-parser", BAD_DECIMAL, PARSE, "1e99999999999999999999999")
for _slug, _value in (("float", 1.5), ("float-integral", 1.0), ("true", True), ("false", False), ("none", None),
                      ("bytes", b"1"), ("list", [1]), ("tuple", (1,))):
    refuse("decimal", f"type-{_slug}", BAD_DECIMAL, TYPE_RULE, _value)
CASES.refusal("decimal", "int-beyond-the-interpreter-text-limit", args=[10 ** 4300], raises="builtins.ValueError",
              message="Exceeds the limit (4300 digits) for integer string conversion; use sys.set_int_max_str_digits() to increase the limit",
              guard="str(value)")

# ----------------------------------------------------------------------------- provider_document
COMMON_PARSE = "json_document(data)"
CASES.value("provider_document", "empty-object", args=[b"{}"])
CASES.value("provider_document", "floats-stay-exact-decimals", args=[b'{"a": 1.50, "b": 2, "c": -0.0, "d": 1e2}'])
CASES.value("provider_document", "nested-values", args=[b'{"a": [1, 2.5, {"b": null, "c": true}], "d": "\\u00e9"}'])
CASES.value("provider_document", "integers-stay-integers", args=[b'{"big": 123456789012345678901234567890}'])
CASES.value("provider_document", "exponent-beyond-float-range-stays-a-decimal", args=[b'{"a": 1e400}'])
CASES.value("provider_document", "non-ascii-text", args=['{"é": "日本"}'.encode()])
refuse("provider_document", "not-json", "invalid_evidence_json", COMMON_PARSE, b"not json")
refuse("provider_document", "empty-bytes", "invalid_evidence_json", COMMON_PARSE, b"")
refuse("provider_document", "invalid-utf8", "invalid_evidence_json", COMMON_PARSE, b'{"a": "\xff"}')
refuse("provider_document", "duplicate-keys", "invalid_evidence_json", COMMON_PARSE, b'{"a": 1, "a": 2}')
refuse("provider_document", "nan-constant", "invalid_evidence_json", COMMON_PARSE, b'{"a": NaN}')
refuse("provider_document", "infinity-constant", "invalid_evidence_json", COMMON_PARSE, b'{"a": -Infinity}')
refuse("provider_document", "list-is-not-a-document", "invalid_evidence_document", COMMON_PARSE, b"[]")
refuse("provider_document", "number-is-not-a-document", "invalid_evidence_document", COMMON_PARSE, b"1")
refuse("provider_document", "null-is-not-a-document", "invalid_evidence_document", COMMON_PARSE, b"null")
refuse("provider_document", "byte-order-mark", "invalid_evidence_json", COMMON_PARSE, b'\xef\xbb\xbf{"a": 1}')
refuse("provider_document", "too-deep", "invalid_evidence_json", COMMON_PARSE, b'{"a": ' + b"[" * 65 + b"]" * 65 + b"}")
CASES.value("provider_document", "deep-at-the-common-limit", args=[b'{"a": ' + b"[" * 64 + b"]" * 64 + b"}"])

CASES.refusal("provider_document", "decimal-exponent-beyond-the-decimal-parser", args=[b'{"a": 1e99999999999999999999999}'],
              raises="stem.InvalidOperation", message="[<class 'decimal.InvalidOperation'>]",
              guard="json.loads(data, parse_float=Decimal, parse_int=int,\n"
                    "                           parse_constant=lambda _value: (_ for _ in ()).throw(EvidenceInvalid(\"invalid_market_decimal\")))")

# ----------------------------------------------------------------------------- profile_for
UNSUPPORTED = "unsupported_market_profile"
ALL_MATCH = "all(choice == PROFILE for choice in choices)"
CASES.value("profile_for", "nothing-selects-a-profile", args=[{}])
CASES.value("profile_for", "record-with-other-fields", args=[{"id": "s", "kind": "other", "metadata": {"x": 1}}])
CASES.value("profile_for", "kind-selects", args=[{"kind": "market_evidence"}])
CASES.value("profile_for", "metadata-profile-selects", args=[{"metadata": {"market_profile": PROFILE}}])
CASES.value("profile_for", "normalized-profile-selects", args=[{}, {"market_evidence": {"profile": PROFILE}}])
CASES.value("profile_for", "all-three-agree",
            args=[{"kind": "market_evidence", "metadata": {"market_profile": PROFILE}},
                  {"market_evidence": {"profile": PROFILE, "other": 1}}])
CASES.value("profile_for", "metadata-and-kind-agree", args=[{"kind": "market_evidence", "metadata": {"market_profile": PROFILE}}])
CASES.value("profile_for", "kind-and-normalized-agree", args=[{"kind": "market_evidence"}, {"market_evidence": {"profile": PROFILE}}])
CASES.value("profile_for", "empty-normalized-selects-nothing", args=[{}, {}])
CASES.value("profile_for", "normalized-without-the-key-selects-nothing", args=[{}, {"structured_view": {}}])
CASES.value("profile_for", "normalized-none-selects-nothing", args=[{}, None])
CASES.value("profile_for", "normalized-market-evidence-none-is-no-choice", args=[{}, {"market_evidence": None}])
CASES.value("profile_for", "metadata-none-is-empty", args=[{"metadata": None}])
CASES.value("profile_for", "metadata-empty", args=[{"metadata": {}}])
CASES.value("profile_for", "metadata-list-is-ignored", args=[{"metadata": ["market_profile"]}])
CASES.value("profile_for", "metadata-string-is-ignored", args=[{"metadata": "market_profile"}])
CASES.value("profile_for", "metadata-list-ignored-beside-kind", args=[{"metadata": ["x"], "kind": "market_evidence"}])
CASES.value("profile_for", "kind-in-another-case-is-not-selected", args=[{"kind": "Market_Evidence"}])
CASES.value("profile_for", "kind-in-metadata-is-not-selected", args=[{"metadata": {"kind": "market_evidence"}}])
CASES.value("profile_for", "profile-key-elsewhere-is-not-selected", args=[{"market_profile": "other"}])
refuse("profile_for", "metadata-profile-other", UNSUPPORTED, ALL_MATCH, {"metadata": {"market_profile": "market_evidence/v2"}})
refuse("profile_for", "metadata-profile-none", UNSUPPORTED, ALL_MATCH, {"metadata": {"market_profile": None}})
refuse("profile_for", "metadata-profile-empty", UNSUPPORTED, ALL_MATCH, {"metadata": {"market_profile": ""}})
refuse("profile_for", "metadata-profile-list", UNSUPPORTED, ALL_MATCH, {"metadata": {"market_profile": [PROFILE]}})
refuse("profile_for", "metadata-profile-other-beside-kind", UNSUPPORTED, ALL_MATCH,
       {"kind": "market_evidence", "metadata": {"market_profile": "x"}})
refuse("profile_for", "normalized-profile-other", UNSUPPORTED, ALL_MATCH, {}, {"market_evidence": {"profile": "x"}})
refuse("profile_for", "normalized-profile-missing", UNSUPPORTED, ALL_MATCH, {}, {"market_evidence": {}})
refuse("profile_for", "normalized-market-evidence-not-a-dict", UNSUPPORTED, ALL_MATCH, {}, {"market_evidence": "x"})
refuse("profile_for", "normalized-market-evidence-false", UNSUPPORTED, ALL_MATCH, {}, {"market_evidence": False})
refuse("profile_for", "normalized-market-evidence-list", UNSUPPORTED, ALL_MATCH, {}, {"market_evidence": [PROFILE]})
refuse("profile_for", "kind-agrees-but-normalized-does-not", UNSUPPORTED, ALL_MATCH,
       {"kind": "market_evidence"}, {"market_evidence": {"profile": "x"}})
refuse("profile_for", "normalized-agrees-but-metadata-does-not", UNSUPPORTED, ALL_MATCH,
       {"metadata": {"market_profile": "x"}}, {"market_evidence": {"profile": PROFILE}})
CASES.refusal("profile_for", "record-is-a-list", args=[[]], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard='record.get("metadata")',
              backstop='record.get("kind") == "market_evidence"')
CASES.refusal("profile_for", "record-is-none", args=[None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard='record.get("metadata")',
              backstop='record.get("kind") == "market_evidence"')
CASES.refusal("profile_for", "normalized-is-a-non-empty-list", args=[{}, [1]], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard='normalized.get("market_evidence") is not None')
CASES.refusal("profile_for", "normalized-is-a-non-empty-string", args=[{}, "x"], raises="builtins.AttributeError",
              message="'str' object has no attribute 'get'", guard='normalized.get("market_evidence") is not None')
CASES.value("profile_for", "normalized-is-an-empty-list-and-falsy", args=[{}, []])

# ----------------------------------------------------------------------------- reference
MISSING_PATH = "path in members"
DIGEST_EQUAL = 'digest(value["content_hash"]) == members[path]["content_hash"]'
BINDING = "market_artifact_binding_mismatch"
CASES.value("reference", "bound-artifact", args=[pref(), members(), set()])
CASES.value("reference", "second-member", args=[pref(path="u.json", content_hash=DB), members(), set()])
CASES.value("reference", "used-keeps-earlier-paths", args=[pref(), members(), {"u.json"}])
CASES.value("reference", "already-used-stays-one-entry", args=[pref(), members(), {"p.json"}])
CASES.value("reference", "path-with-non-ascii-name", args=[pref(path="é.json"), {"é.json": {"content_hash": DA}}, set()])
CASES.value("reference", "path-at-the-text-limit", args=[pref(path="p" * 256), {"p" * 256: {"content_hash": DA}}, set()])
CASES.value("reference", "member-with-more-fields", args=[pref(), {"p.json": {"content_hash": DA, "role": "input"}}, set()])
refuse("reference", "path-over-the-text-limit", BAD_TEXT, 'text(value["path"])', pref(path="p" * 257),
       {"p" * 257: {"content_hash": DA}}, set())
refuse("reference", "path-empty", BAD_TEXT, 'text(value["path"])', pref(path=""), {"": {"content_hash": DA}}, set())
refuse("reference", "path-not-text", BAD_TEXT, 'text(value["path"])', pref(path=5), members(), set())
refuse("reference", "path-with-a-control", BAD_TEXT, 'text(value["path"])', pref(path="p\n"), {"p\n": {"content_hash": DA}}, set())
refuse("reference", "value-not-an-object", BAD_FIELDS, 'exact_object(value, {"path", "content_hash"})', "p.json", members(), set())
refuse("reference", "value-is-none", BAD_FIELDS, 'exact_object(value, {"path", "content_hash"})', None, members(), set())
refuse("reference", "missing-hash", BAD_FIELDS, 'exact_object(value, {"path", "content_hash"})',
       without(pref(), "content_hash"), members(), set())
refuse("reference", "missing-path", BAD_FIELDS, 'exact_object(value, {"path", "content_hash"})',
       without(pref(), "path"), members(), set())
refuse("reference", "extra-field", BAD_FIELDS, 'exact_object(value, {"path", "content_hash"})',
       pref(size_bytes=1), members(), set())
refuse("reference", "extra-field-of-any-name", BAD_FIELDS, 'exact_object(value, {"path", "content_hash"})',
       pref(x=1), members(), set())
refuse("reference", "path-not-a-member", BINDING, MISSING_PATH, pref(path="x.json"), members(), set())
refuse("reference", "no-members", BINDING, MISSING_PATH, pref(), {}, set())
refuse("reference", "hash-of-another-member", BINDING, DIGEST_EQUAL, pref(content_hash=DB), members(), set())
refuse("reference", "hash-differs-in-the-last-digit", BINDING, DIGEST_EQUAL, pref(content_hash=DA[:-1] + "0"), members(), set())
refuse("reference", "invalid-hash-of-a-member", "invalid_digest", 'digest(value["content_hash"])', pref(content_hash="sha256:zz"),
       members(), set())
refuse("reference", "uppercase-hash", "invalid_digest", 'digest(value["content_hash"])',
       pref(content_hash=DA.upper().replace("SHA256", "sha256")), members(), set())
refuse("reference", "hash-not-text", "invalid_digest", 'digest(value["content_hash"])', pref(content_hash=5), members(), set())
# A path that is no member is refused as a binding mismatch before its hash is looked at.
refuse("reference", "unknown-path-with-an-invalid-hash", BINDING, MISSING_PATH, pref(path="x.json", content_hash="bad"),
       members(), set())

# ----------------------------------------------------------------------------- listings
LISTING_FIELDS = ('exact_object(item, {"issuer_id", "listing_id", "provider_id", "venue", "symbol", "issuer_name",\n'
                  '                            "valid_from", "valid_to", "currency", "status", "status_at"})')
LISTINGS_BOUND = "bounded_list(value, maximum=MAX_LISTINGS)"
LISTING_NAME = "name(item[key])"
CURRENCY_RULE = 're.fullmatch(r"[A-Z]{3}", text(item["currency"])) is not None'
STATUS_RULE = 'item["status"] in {"active", "inactive", "delisted", "unknown"}'
INTERVAL_RULE = "end is None or start < end"
DUPLICATE_RULE = "key not in seen"
CASES.value("listings", "each-status-is-accepted-delisted", args=[[listing(status="delisted")], set()])
CASES.value("listings", "unknown-status-is-a-gap", args=[[listing(status="unknown")], set()])
CASES.value("listings", "sixty-four-listings",
            args=[[listing(listing_id=f"l{index}") for index in range(64)], set()])
refuse("listings", "sixty-five-listings", BAD_BOUND, LISTINGS_BOUND, [0] * 65, set())
refuse("listings", "item-not-an-object", BAD_FIELDS, LISTING_FIELDS, ["x"], set())
for _key in ("issuer_id", "listing_id", "provider_id", "venue", "symbol"):
    refuse("listings", f"{_key.replace('_', '-')}-not-an-identity", BAD_IDENTITY, LISTING_NAME, [listing(**{_key: " bad"})], set())
refuse("listings", "identity-empty", BAD_IDENTITY, LISTING_NAME, [listing(venue="")], set())
refuse("listings", "first-identity-checked-is-the-issuer", BAD_IDENTITY, LISTING_NAME,
       [listing(issuer_id="!", listing_id="!", symbol="!")], set())
refuse("listings", "issuer-name-empty", BAD_TEXT, 'text(item["issuer_name"])', [listing(issuer_name="")], set())
refuse("listings", "issuer-name-not-text", BAD_TEXT, 'text(item["issuer_name"])', [listing(issuer_name=None)], set())
for _slug, _currency in (("lowercase", "usd"), ("two-letters", "US"), ("four-letters", "USDX"), ("digit", "US1"),
                         ("padded", " US"), ("non-ascii", "ÀBC")):
    refuse("listings", f"currency-{_slug}", "invalid_market_currency", CURRENCY_RULE, [listing(currency=_currency)], set())
refuse("listings", "currency-with-a-trailing-lf", BAD_TEXT, 'text(item["currency"])', [listing(currency="USD\n")], set())
for _slug, _status in (("paused", "paused"), ("uppercase", "ACTIVE"), ("empty", ""), ("none", None), ("int", 1)):
    refuse("listings", f"status-{_slug}", "invalid_listing_status", STATUS_RULE, [listing(status=_status)], set())
CASES.refusal("listings", "status-unhashable", args=[[listing(status=["active"])], set()], raises="builtins.TypeError",
              message="cannot use 'list' as a set element (unhashable type: 'list')", guard=STATUS_RULE)
for _key in ("valid_from", "status_at"):
    refuse("listings", f"{_key.replace('_', '-')}-without-a-zone", BAD_STAMP, (f'timestamp(item["{_key}"])', 1), [listing(**{_key: "2024-01-01T00:00:00"})], set())
refuse("listings", "valid-to-without-a-zone", BAD_STAMP, ('timestamp(item["valid_to"])', 1), [listing(valid_to="2024-01-02T00:00:00")], set())
refuse("listings", "status-at-impossible-date", "invalid_timestamp", ('timestamp(item["status_at"])', 1),
       [listing(status_at="2024-13-01T00:00:00Z")], set())
refuse("listings", "interval-empty", "invalid_ticker_interval", INTERVAL_RULE, [listing(valid_to=T0)], set())
refuse("listings", "interval-empty-in-another-offset", "invalid_ticker_interval", INTERVAL_RULE,
       [listing(valid_to="2024-01-01T01:00:00+01:00")], set())
# valid_from is read before valid_to, and status_at after both; the first bad one decides.
refuse("listings", "status-at-is-checked-before-the-interval", BAD_STAMP, ('timestamp(item["status_at"])', 1),
       [listing(valid_to=T0, status_at="z")], set())
# The same key is (listing, start text, venue, symbol); a change in any one of them is a different interval.
refuse("listings", "same-interval-twice", "duplicate_listing_interval", DUPLICATE_RULE, [listing(), listing()], set())
CASES.value("listings", "other-start-text-is-not-a-duplicate",
            args=[[listing(), listing(valid_from="2024-01-01T00:00:00+00:00")], set()])
CASES.value("listings", "other-venue-is-not-a-duplicate-and-conflicts",
            args=[[listing(), listing(venue="XNYS")], set()])
CASES.value("listings", "other-symbol-is-not-a-duplicate-and-is-no-conflict",
            args=[[listing(), listing(symbol="BBB")], set()])
# A listing seen again with a different issuer, provider, venue or currency is a conflict of identity.
for _key, _other in (("issuer_id", "iss2"), ("provider_id", "prv2"), ("currency", "EUR")):
    CASES.value("listings", f"conflict-in-{_key.replace('_', '-')}",
                args=[[listing(), listing(valid_from="2024-02-01T00:00:00Z", **{_key: _other})], set()])
CASES.value("listings", "conflict-in-venue", args=[[listing(), listing(valid_from="2024-02-01T00:00:00Z", venue="XNYS")], set()])
CASES.value("listings", "no-conflict-when-only-the-name-and-status-change",
            args=[[listing(), listing(valid_from="2024-02-01T00:00:00Z", issuer_name="B", status="inactive")], set()])
CASES.value("listings", "no-conflict-between-different-listing-ids",
            args=[[listing(), listing(listing_id="other", issuer_id="iss2", provider_id="p2", venue="V", currency="EUR")], set()])
CASES.value("listings", "conflict-and-unknown-status-together",
            args=[[listing(status="unknown"), listing(valid_from="2024-02-01T00:00:00Z", currency="EUR")], set()])
CASES.value("listings", "two-listings-with-a-gap-and-a-conflict", args=[[listing(status="unknown"), listing(valid_from="2024-02-01T00:00:00Z")], set()])

# ----------------------------------------------------------------------------- scope
SCOPE_FIELDS = ('exact_object(value, {"provider", "retrieved_at", "policy_reference", "durable_slice_id", "retrieval_instructions",\n'
                '                         "conflicts", "excluded", "universe", "corporate_action_coverage", "corporate_actions"})')
POLICY_FIELDS = 'exact_object(value["policy_reference"], {"policy_id", "policy_revision", "artifact"})'
UNIVERSE_FIELDS = 'exact_object(value["universe"], {"as_of", "coverage", "listing_ids", "artifact"})'
ACTION_FIELDS = 'exact_object(action, {"listing_id", "type", "effective_at", "ratio", "amount", "currency", "artifact"})'
LISTS_BOUND = "bounded_list(value[key], maximum=128)"
ITEM_TEXT = "text(item, 1024)"
UNIVERSE_COVERAGE = 'universe["coverage"] in {"complete", "partial", "survivors-only", "unknown", "not-applicable"}'
UNIVERSE_IDS = "bounded_list(universe[\"listing_ids\"], maximum=MAX_LISTINGS)"
UNIVERSE_UNIQUE = "len(set(name(item) for item in identities)) == len(identities)"
CORPORATE_COVERAGE = 'value["corporate_action_coverage"] in {"complete", "partial", "unknown", "not-applicable"}'
ACTIONS_BOUND = 'bounded_list(value["corporate_actions"], maximum=256)'


def scoped(value, used=None, gaps=None, known=None):
    return [value, members() if known is None else known, set() if used is None else used, set() if gaps is None else gaps]


CASES.value("scope", "instructions-at-the-limit", args=scoped(scope_value(retrieval_instructions="i" * 4096)))
CASES.value("scope", "conflicts-at-the-count-limit", args=scoped(scope_value(conflicts=["c"] * 128)))
CASES.value("scope", "excluded-at-the-count-limit", args=scoped(scope_value(excluded=["c"] * 128)))
CASES.value("scope", "conflict-text-at-the-limit", args=scoped(scope_value(conflicts=["c" * 1024])))
CASES.value("scope", "excluded-text-at-the-limit", args=scoped(scope_value(excluded=["c" * 1024])))
CASES.value("scope", "universe-without-artifact-is-a-gap", args=scoped(scope_value(universe=universe(artifact=None))))
CASES.value("scope", "universe-not-applicable-without-artifact-is-no-gap",
            args=scoped(scope_value(universe=universe(coverage="not-applicable", artifact=None))))
for _coverage in ("partial", "survivors-only", "unknown"):
    CASES.value("scope", f"universe-{_coverage}-is-a-gap", args=scoped(scope_value(universe=universe(coverage=_coverage))))
CASES.value("scope", "universe-listing-ids-at-the-limit",
            args=scoped(scope_value(universe=universe(listing_ids=[f"l{index}" for index in range(64)]))))
for _coverage in ("partial", "unknown"):
    CASES.value("scope", f"corporate-action-coverage-{_coverage}-is-a-gap",
                args=scoped(scope_value(corporate_action_coverage=_coverage)))
CASES.value("scope", "dividend-of-zero", args=scoped(scope_value(corporate_actions=[action("dividend", amount="0", currency="USD")])))
CASES.value("scope", "dividend-negative-zero", args=scoped(scope_value(corporate_actions=[action("dividend", amount="-0", currency="USD")])))
CASES.value("scope", "actions-at-the-count-limit", args=scoped(scope_value(corporate_actions=[action() for _ in range(256)]), used={"p.json"}))
refuse("scope", "actions-over-the-count-limit", BAD_BOUND, ACTIONS_BOUND, *scoped(scope_value(corporate_actions=[0] * 257)))
refuse("scope", "not-an-object", BAD_FIELDS, SCOPE_FIELDS, *scoped("x"))
refuse("scope", "provider-not-an-identity", BAD_IDENTITY, 'name(value["provider"])', *scoped(scope_value(provider="a b")))
refuse("scope", "retrieved-at-without-a-zone", BAD_STAMP, 'timestamp(value["retrieved_at"])',
       *scoped(scope_value(retrieved_at="2024-01-01T00:00:00")))
refuse("scope", "slice-not-an-identity", BAD_IDENTITY, 'name(value["durable_slice_id"])', *scoped(scope_value(durable_slice_id="")))
refuse("scope", "instructions-over-the-limit", BAD_TEXT, 'text(value["retrieval_instructions"], 4096)',
       *scoped(scope_value(retrieval_instructions="i" * 4097)))
# The earlier fields are checked first.
refuse("scope", "provider-before-retrieved-at", BAD_IDENTITY, 'name(value["provider"])',
       *scoped(scope_value(provider="!", retrieved_at="x", durable_slice_id="!")))
refuse("scope", "retrieved-at-before-slice", BAD_STAMP, 'timestamp(value["retrieved_at"])',
       *scoped(scope_value(retrieved_at="x", durable_slice_id="!")))
refuse("scope", "slice-before-instructions", BAD_IDENTITY, 'name(value["durable_slice_id"])',
       *scoped(scope_value(durable_slice_id="!", retrieval_instructions="")))
refuse("scope", "policy-not-an-object", BAD_FIELDS, POLICY_FIELDS, *scoped(scope_value(policy_reference="p")))
refuse("scope", "policy-id-not-an-identity", BAD_IDENTITY, 'name(policy["policy_id"])',
       *scoped(scope_value(policy_reference=policy(policy_id="a b"))))
refuse("scope", "policy-revision-not-an-identity", BAD_IDENTITY, 'name(policy["policy_revision"])',
       *scoped(scope_value(policy_reference=policy(policy_revision=""))))
refuse("scope", "policy-artifact-unbound", BINDING, 'reference(policy["artifact"], members, used)',
       *scoped(scope_value(policy_reference=policy(artifact=pref(path="x.json")))))
refuse("scope", "policy-artifact-not-an-object", BAD_FIELDS, 'reference(policy["artifact"], members, used)',
       *scoped(scope_value(policy_reference=policy(artifact=None))))
refuse("scope", "conflicts-not-a-list", BAD_BOUND, LISTS_BOUND, *scoped(scope_value(conflicts="x")))
refuse("scope", "conflicts-over-the-count-limit", BAD_BOUND, LISTS_BOUND, *scoped(scope_value(conflicts=["c"] * 129)))
refuse("scope", "excluded-over-the-count-limit", BAD_BOUND, LISTS_BOUND, *scoped(scope_value(excluded=["c"] * 129)))
refuse("scope", "conflict-over-the-text-limit", BAD_TEXT, ITEM_TEXT, *scoped(scope_value(conflicts=["c" * 1025])))
refuse("scope", "excluded-over-the-text-limit", BAD_TEXT, ITEM_TEXT, *scoped(scope_value(excluded=["c" * 1025])))
refuse("scope", "conflicts-are-checked-before-excluded", BAD_BOUND, LISTS_BOUND,
       *scoped(scope_value(conflicts="x", excluded=["c"] * 129)))
refuse("scope", "universe-not-an-object", BAD_FIELDS, UNIVERSE_FIELDS, *scoped(scope_value(universe=[])))
refuse("scope", "universe-as-of-without-a-zone", BAD_STAMP, ('timestamp(universe["as_of"])', 1),
       *scoped(scope_value(universe=universe(as_of="2024-01-01"))))
for _slug, _coverage in (("other", "everything"), ("uppercase", "COMPLETE"), ("none", None), ("empty", "")):
    refuse("scope", f"universe-coverage-{_slug}", "invalid_universe_coverage", UNIVERSE_COVERAGE,
           *scoped(scope_value(universe=universe(coverage=_coverage))))
CASES.refusal("scope", "universe-coverage-unhashable", args=scoped(scope_value(universe=universe(coverage=["complete"]))),
              raises="builtins.TypeError", message="cannot use 'list' as a set element (unhashable type: 'list')",
              guard=UNIVERSE_COVERAGE)
refuse("scope", "universe-ids-not-a-list", BAD_BOUND, UNIVERSE_IDS, *scoped(scope_value(universe=universe(listing_ids="a"))))
refuse("scope", "universe-ids-over-the-limit", BAD_BOUND, UNIVERSE_IDS,
       *scoped(scope_value(universe=universe(listing_ids=[f"l{index}" for index in range(65)]))))
refuse("scope", "universe-id-not-an-identity", BAD_IDENTITY, "name(item)", *scoped(scope_value(universe=universe(listing_ids=["a b"]))))
refuse("scope", "universe-id-twice", "duplicate_universe_listing", UNIVERSE_UNIQUE,
       *scoped(scope_value(universe=universe(listing_ids=["a", "b", "a"]))))
refuse("scope", "universe-artifact-unbound", BINDING, 'reference(universe["artifact"], members, used)',
       *scoped(scope_value(universe=universe(artifact=pref(path="x.json")))))
refuse("scope", "universe-artifact-not-an-object", BAD_FIELDS, 'reference(universe["artifact"], members, used)',
       *scoped(scope_value(universe=universe(artifact="u.json"))))
refuse("scope", "universe-coverage-is-checked-before-the-ids", "invalid_universe_coverage", UNIVERSE_COVERAGE,
       *scoped(scope_value(universe=universe(coverage="x", listing_ids="a"))))
refuse("scope", "universe-ids-are-checked-before-the-artifact", BAD_BOUND, UNIVERSE_IDS,
       *scoped(scope_value(universe=universe(listing_ids="a", artifact=pref(path="x.json")))))
for _slug, _coverage in (("other", "everything"), ("none", None), ("survivors", "survivors-only")):
    refuse("scope", f"corporate-action-coverage-{_slug}", "invalid_corporate_action_coverage", CORPORATE_COVERAGE,
           *scoped(scope_value(corporate_action_coverage=_coverage)))
CASES.refusal("scope", "corporate-action-coverage-unhashable", args=scoped(scope_value(corporate_action_coverage=[])),
              raises="builtins.TypeError", message="cannot use 'list' as a set element (unhashable type: 'list')",
              guard=CORPORATE_COVERAGE, backstop='value["corporate_action_coverage"] in {"partial", "unknown"}')
refuse("scope", "action-not-an-object", BAD_FIELDS, ACTION_FIELDS, *scoped(scope_value(corporate_actions=["x"])))
refuse("scope", "action-listing-not-an-identity", BAD_IDENTITY, 'name(action["listing_id"])',
       *scoped(scope_value(corporate_actions=[action(listing_id="a b")])))
refuse("scope", "action-effective-at-without-a-zone", BAD_STAMP, 'timestamp(action["effective_at"])',
       *scoped(scope_value(corporate_actions=[action(effective_at="2024-01-01")])))
for _slug, _kind in (("other", "merger"), ("none", None), ("uppercase", "SPLIT")):
    refuse("scope", f"action-type-{_slug}", "invalid_corporate_action", 'action["type"] in {"split", "dividend", "spin-off"}',
           *scoped(scope_value(corporate_actions=[action(_kind)])))
CASES.refusal("scope", "action-type-unhashable", args=scoped(scope_value(corporate_actions=[action(["split"])])),
              raises="builtins.TypeError", message="cannot use 'list' as a set element (unhashable type: 'list')",
              guard='action["type"] in {"split", "dividend", "spin-off"}')
refuse("scope", "action-artifact-unbound", BINDING, 'reference(action["artifact"], members, used)',
       *scoped(scope_value(corporate_actions=[action(artifact=pref(path="x.json"))])))
refuse("scope", "action-artifact-missing-hash", BAD_FIELDS, 'reference(action["artifact"], members, used)',
       *scoped(scope_value(corporate_actions=[action(artifact={"path": "p.json"})])))
SPLIT_RULE = 'Decimal(decimal(action["ratio"])) > 0 and action["amount"] is None and action["currency"] is None'
refuse("scope", "split-ratio-zero", "invalid_split_ratio", SPLIT_RULE, *scoped(scope_value(corporate_actions=[action("split", ratio="0")])))
refuse("scope", "split-ratio-negative-zero", "invalid_split_ratio", SPLIT_RULE, *scoped(scope_value(corporate_actions=[action("split", ratio="-0")])))
refuse("scope", "split-with-an-amount", "invalid_split_ratio", SPLIT_RULE, *scoped(scope_value(corporate_actions=[action("split", ratio="2", amount="1")])))
refuse("scope", "split-with-a-currency", "invalid_split_ratio", SPLIT_RULE,
       *scoped(scope_value(corporate_actions=[action("split", ratio="2", currency="USD")])))
refuse("scope", "split-ratio-none", BAD_DECIMAL, 'decimal(action["ratio"])', *scoped(scope_value(corporate_actions=[action("split")])))
refuse("scope", "split-ratio-out-of-bounds", BAD_BOUND_DECIMAL, 'decimal(action["ratio"])',
       *scoped(scope_value(corporate_actions=[action("split", ratio="1E+33")])))
DIVIDEND_RULE = 'Decimal(decimal(action["amount"])) >= 0'
refuse("scope", "dividend-negative", "invalid_dividend", DIVIDEND_RULE,
       *scoped(scope_value(corporate_actions=[action("dividend", amount="-0.01", currency="USD")])))
refuse("scope", "dividend-with-a-ratio", "invalid_dividend", ('action["ratio"] is None', 1),
       *scoped(scope_value(corporate_actions=[action("dividend", ratio="2", amount="1", currency="USD")])))
refuse("scope", "dividend-ratio-is-checked-before-the-amount", "invalid_dividend", ('action["ratio"] is None', 1),
       *scoped(scope_value(corporate_actions=[action("dividend", ratio="2", amount="x", currency="usd")])))
refuse("scope", "dividend-lowercase-currency", "invalid_dividend", 're.fullmatch(r"[A-Z]{3}", text(action["currency"])) is not None',
       *scoped(scope_value(corporate_actions=[action("dividend", amount="1", currency="usd")])))
refuse("scope", "dividend-currency-none", BAD_TEXT, 'text(action["currency"])',
       *scoped(scope_value(corporate_actions=[action("dividend", amount="1")])))
refuse("scope", "dividend-amount-none", BAD_DECIMAL, 'decimal(action["amount"])',
       *scoped(scope_value(corporate_actions=[action("dividend", currency="USD")])))
refuse("scope", "dividend-amount-nan", BAD_BOUND_DECIMAL, 'decimal(action["amount"])',
       *scoped(scope_value(corporate_actions=[action("dividend", amount="NaN", currency="USD")])))
SPIN_RULE = 'action["ratio"] is None and action["amount"] is None and action["currency"] is None'
refuse("scope", "spin-off-with-a-ratio", "invalid_spin_off", SPIN_RULE, *scoped(scope_value(corporate_actions=[action(ratio="1")])))
refuse("scope", "spin-off-with-a-currency", "invalid_spin_off", SPIN_RULE, *scoped(scope_value(corporate_actions=[action(currency="USD")])))
refuse("scope", "spin-off-with-falsy-values", "invalid_spin_off", SPIN_RULE,
       *scoped(scope_value(corporate_actions=[action(ratio=0)])))

# ----------------------------------------------------------------------------- filing_observations
FILING_FIELDS = 'exact_object(request, {"issuer_id", "cik", "taxonomy", "tag", "units", "periods", "accessions"})'
CIK_RULE = 'isinstance(request["cik"], str) and re.fullmatch(r"\\d{10}", request["cik"]) is not None'
UNITS_BOUND = 'bounded_list(request["units"], maximum=16, minimum=1)'
UNITS_UNIQUE = "len(set(name(unit) for unit in units)) == len(units)"
PERIODS_BOUND = 'bounded_list(request["periods"], maximum=64, minimum=1)'
PERIOD_FIELDS = 'exact_object(period, {"start", "end"})'
PERIOD_ORDER = 'day(period["start"]) <= period["end"]'
ACCESSIONS_BOUND = 'bounded_list(request["accessions"], maximum=128)'
ACCESSIONS_UNIQUE = "len(set(text(item) for item in accessions)) == len(accessions)"
ONE_PAGE = "len(pages) == 1"
PAGE_IDENTITY = ('type(page.get("cik")) is int and f"{page[\'cik\']:010d}" == request["cik"]\n'
                 '            and page.get("taxonomy") == request["taxonomy"] and page.get("tag") == request["tag"]')
FACT_DICT = "isinstance(fact, dict)"
FACT_FY = 'type(fact.get("fy")) is int and 1900 <= fact["fy"] <= 9999'
FACT_ORDER = 'day(start) <= end'
UNITS_DICT = "isinstance(values, dict) and len(values) <= 32"
FACTS_BOUND = "bounded_list(facts, maximum=MAX_OBSERVATIONS)"
EXAMINED = "examined <= MAX_OBSERVATIONS"
BAD_FISCAL = "invalid_fiscal_period"


def filed(request=None, pages=None, identities=None, gaps=None):
    return filing_call(request, pages, identities, gaps)


def one_fact(**changes):
    return [filing_page(units={"USD": [fact(**changes)]})]


CASES.value("filing_observations", "left-out-fact-needs-no-other-field",
            args=filed(pages=[filing_page(units={"USD": [{"end": "2022-12-31"}]})]))
CASES.value("filing_observations", "two-facts-for-two-accessions",
            args=filed(request=filing_request(accessions=["A1", "A2"]),
                       pages=[filing_page(units={"USD": [fact(accn="A1"), fact(accn="A2", val=7)]})]))
CASES.value("filing_observations", "no-accession-filter-keeps-every-accession",
            args=filed(pages=[filing_page(units={"USD": [fact(accn="A1"), fact(accn="A2", val=7)]})]))
CASES.value("filing_observations", "same-fact-twice-is-a-gap",
            args=filed(pages=[filing_page(units={"USD": [fact(), fact()]})]))
CASES.value("filing_observations", "same-key-other-value-is-a-gap",
            args=filed(pages=[filing_page(units={"USD": [fact(), fact(val=101, form="10-K/A")]})]))
CASES.value("filing_observations", "missing-observation-for-a-unit",
            args=filed(request=filing_request(units=["USD", "EUR"])))
CASES.value("filing_observations", "missing-observation-for-a-period",
            args=filed(request=filing_request(periods=[{"start": None, "end": "2023-12-31"}, {"start": None, "end": "2022-12-31"}])))
CASES.value("filing_observations", "missing-observation-for-a-period-start",
            args=filed(request=filing_request(periods=[{"start": None, "end": "2023-12-31"}, {"start": "2023-01-01", "end": "2023-12-31"}])))
CASES.value("filing_observations", "units-at-the-limit-of-sixteen",
            args=filed(request=filing_request(units=[f"u{index}" for index in range(16)])))
CASES.value("filing_observations", "periods-at-the-limit-of-sixty-four",
            args=filed(request=filing_request(periods=[{"start": None, "end": f"2023-{1 + index // 28:02d}-{1 + index % 28:02d}"} for index in range(64)])))
CASES.value("filing_observations", "accessions-at-the-limit-of-128",
            args=filed(request=filing_request(accessions=[f"a{index}" for index in range(128)])))
CASES.value("filing_observations", "accession-at-the-text-limit",
            args=filed(request=filing_request(accessions=["a" * 256])))
CASES.value("filing_observations", "fiscal-year-lowest", args=filed(pages=one_fact(fy=1900)))
CASES.value("filing_observations", "fiscal-year-highest", args=filed(pages=one_fact(fy=9999)))
CASES.value("filing_observations", "start-equal-to-end-in-the-request",
            args=filed(request=filing_request(periods=[{"start": "2023-12-31", "end": "2023-12-31"}]), pages=one_fact(start="2023-12-31")))
CASES.value("filing_observations", "units-at-the-limit-of-32",
            args=filed(pages=[filing_page(units={f"u{index}": [] for index in range(32)})]))
CASES.value("filing_observations", "facts-at-the-limit-of-4096-all-left-out",
            args=filed(pages=[filing_page(units={"EUR": [{"end": "2023-12-31"}] * 4096})], gaps={"requested_filing_observation_missing"}))
# The most a page can yield is one observation per fact examined, so the examined bound is the one that can refuse; the
# result bound is met exactly when every one of 4,096 facts is kept. Short names keep the vector small.
_lean_fact = {"end": "2023-12-31", "val": 1, "accn": "a", "fy": 2023, "fp": "F", "form": "K", "filed": "2024-02-01"}
CASES.value("filing_observations", "facts-at-the-limit-of-4096-all-kept",
            args=filed(request=filing_request(issuer_id="i", taxonomy="t", tag="g", units=["U"]),
                       pages=[filing_page(taxonomy="t", tag="g", entityName="e", units={"U": [_lean_fact] * 4096})], identities=[]))
refuse("filing_observations", "request-not-an-object", BAD_FIELDS, FILING_FIELDS, *filed(request="x"))
refuse("filing_observations", "issuer-not-an-identity", BAD_IDENTITY, 'name(request["issuer_id"])', *filed(request=filing_request(issuer_id="a b")))
for _slug, _cik in (("nine-digits", "000000042"), ("eleven-digits", "00000000042"), ("letters", "00000000ab"), ("empty", ""),
                    ("with-a-trailing-lf", "0000000042\n"), ("with-a-sign", "+000000042")):
    refuse("filing_observations", f"cik-{_slug}", "invalid_filing_cik", CIK_RULE, *filed(request=filing_request(cik=_cik)))
refuse("filing_observations", "taxonomy-not-an-identity", BAD_IDENTITY, 'name(request["taxonomy"])', *filed(request=filing_request(taxonomy="a b")))
refuse("filing_observations", "tag-not-an-identity", BAD_IDENTITY, 'name(request["tag"])', *filed(request=filing_request(tag="")))
refuse("filing_observations", "units-empty", BAD_BOUND, UNITS_BOUND, *filed(request=filing_request(units=[])))
refuse("filing_observations", "units-over-the-limit", BAD_BOUND, UNITS_BOUND, *filed(request=filing_request(units=[f"u{index}" for index in range(17)])))
refuse("filing_observations", "unit-not-an-identity", BAD_IDENTITY, ("name(unit)", 1), *filed(request=filing_request(units=["a b"])))
refuse("filing_observations", "unit-twice", "duplicate_filing_unit", UNITS_UNIQUE, *filed(request=filing_request(units=["USD", "USD"])))
refuse("filing_observations", "periods-empty", BAD_BOUND, PERIODS_BOUND, *filed(request=filing_request(periods=[])))
refuse("filing_observations", "periods-over-the-limit", BAD_BOUND, PERIODS_BOUND,
       *filed(request=filing_request(periods=[{"start": None, "end": "2023-12-31"}] * 65)))
refuse("filing_observations", "period-not-an-object", BAD_FIELDS, PERIOD_FIELDS, *filed(request=filing_request(periods=["x"])))
refuse("filing_observations", "period-end-not-a-day", "invalid_market_date", 'day(period["end"])',
       *filed(request=filing_request(periods=[{"start": None, "end": "2023-02-30"}])))
refuse("filing_observations", "period-start-not-a-day", "invalid_market_date", 'day(period["start"])',
       *filed(request=filing_request(periods=[{"start": "x", "end": "2023-12-31"}])))
refuse("filing_observations", "period-starts-long-after-its-end", BAD_FISCAL, PERIOD_ORDER,
       *filed(request=filing_request(periods=[{"start": "2025-06-01", "end": "2023-12-31"}])))
refuse("filing_observations", "accessions-over-the-limit", BAD_BOUND, ACCESSIONS_BOUND,
       *filed(request=filing_request(accessions=[f"a{index}" for index in range(129)])))
refuse("filing_observations", "accession-over-the-text-limit", BAD_TEXT, "text(item)", *filed(request=filing_request(accessions=["a" * 257])))
refuse("filing_observations", "accession-twice", "duplicate_filing_revision", ACCESSIONS_UNIQUE, *filed(request=filing_request(accessions=["A1", "A1"])))
refuse("filing_observations", "no-pages", "filing_route_does_not_paginate", ONE_PAGE, *filed(pages=[]))
for _slug, _changes in (("cik-differs", {"cik": 43}), ("cik-missing", {"cik": None}), ("cik-as-text", {"cik": "0000000042"}),
                        ("cik-as-bool", {"cik": True}), ("cik-as-float", {"cik": 42.0}), ("cik-too-long", {"cik": 12345678901}),
                        ("cik-negative", {"cik": -42}), ("taxonomy-differs", {"taxonomy": "dei"}), ("taxonomy-missing", {"taxonomy": None}),
                        ("tag-differs", {"tag": "Liabilities"}), ("tag-missing", {"tag": None})):
    refuse("filing_observations", f"provider-{_slug}", "filing_provider_identity_mismatch", PAGE_IDENTITY, *filed(pages=[filing_page(**_changes)]))
# A bool formats as the integer it stands for, so only the type check refuses it when the request names that integer.
refuse("filing_observations", "provider-cik-bool-formats-as-the-requested-cik", "filing_provider_identity_mismatch", PAGE_IDENTITY,
       *filed(request=filing_request(cik="0000000001"), pages=[filing_page(cik=True)]))
CASES.value("filing_observations", "provider-cik-one-as-an-int", args=filed(request=filing_request(cik="0000000001"), pages=[filing_page(cik=1)]))
refuse("filing_observations", "page-without-an-entity-name", BAD_TEXT, 'text(page.get("entityName"))', *filed(pages=[without(filing_page(), "entityName")]))
refuse("filing_observations", "entity-name-over-the-limit", BAD_TEXT, 'text(page.get("entityName"))', *filed(pages=[filing_page(entityName="n" * 257)]))
CASES.value("filing_observations", "entity-name-at-the-limit", args=filed(pages=[filing_page(entityName="n" * 256)]))
refuse("filing_observations", "page-without-units", "invalid_filing_units", UNITS_DICT, *filed(pages=[without(filing_page(), "units")]))
refuse("filing_observations", "units-over-the-limit-of-32", "invalid_filing_units", UNITS_DICT,
       *filed(pages=[filing_page(units={f"u{index}": [] for index in range(33)})]))
refuse("filing_observations", "unit-key-not-an-identity", BAD_IDENTITY, ("name(unit)", 2), *filed(pages=[filing_page(units={"a b": []})]))
refuse("filing_observations", "facts-not-a-list", BAD_BOUND, FACTS_BOUND, *filed(pages=[filing_page(units={"USD": {}})]))
refuse("filing_observations", "facts-over-the-limit", BAD_BOUND, FACTS_BOUND, *filed(pages=[filing_page(units={"EUR": [0] * 4097})]))
refuse("filing_observations", "examined-over-the-limit-across-units", "market_observation_bound", EXAMINED,
       *filed(pages=[filing_page(units={"EUR": [{"end": "2023-12-31"}] * 4096, "GBP": [{"end": "2023-12-31"}]})]))
refuse("filing_observations", "fact-not-an-object", "invalid_filing_fact", FACT_DICT, *filed(pages=[filing_page(units={"USD": ["x"]})]))
refuse("filing_observations", "fact-without-an-end", "invalid_market_date", 'day(fact.get("end"))',
       *filed(pages=[filing_page(units={"USD": [without(fact(), "end")]})]))
refuse("filing_observations", "fact-start-not-a-day", "invalid_market_date", "day(start)", *filed(pages=one_fact(start="x")))
refuse("filing_observations", "fact-starts-long-after-its-end", BAD_FISCAL, FACT_ORDER, *filed(pages=one_fact(start="2025-06-01")))
refuse("filing_observations", "fact-without-an-accession", BAD_TEXT, 'text(fact.get("accn"))', *filed(pages=[filing_page(units={"USD": [without(fact(), "accn")]})]))
refuse("filing_observations", "fact-accession-over-the-limit", BAD_TEXT, 'text(fact.get("accn"))', *filed(pages=one_fact(accn="a" * 257)))
for _slug, _year in (("below-1900", 1899), ("above-9999", 10000), ("as-text", "2023"), ("as-float", 2023.0), ("as-bool", True), ("none", None), ("zero", 0), ("negative", -1)):
    refuse("filing_observations", f"fiscal-year-{_slug}", "invalid_fiscal_year", FACT_FY, *filed(pages=one_fact(fy=_year)))
for _slug, _value in (("none", None), ("float", 1.5), ("bool", True), ("text", "abc"), ("empty", ""), ("list", [1])):
    refuse("filing_observations", f"fact-value-{_slug}", BAD_DECIMAL, 'decimal(fact.get("val"))', *filed(pages=one_fact(val=_value)))
refuse("filing_observations", "fact-value-out-of-bounds", BAD_BOUND_DECIMAL, 'decimal(fact.get("val"))', *filed(pages=one_fact(val="1E+33")))
refuse("filing_observations", "fact-form-empty", BAD_TEXT, 'text(fact.get("form"))', *filed(pages=one_fact(form="")))
refuse("filing_observations", "fact-filed-not-a-day", "invalid_market_date", 'day(fact.get("filed"))', *filed(pages=one_fact(filed="2024-02-30")))
refuse("filing_observations", "fact-fiscal-period-empty", BAD_TEXT, 'text(fact.get("fp"))', *filed(pages=one_fact(fp="")))
refuse("filing_observations", "fact-frame-empty", BAD_TEXT, "text(item[\"frame\"])", *filed(pages=one_fact(frame="")))
refuse("filing_observations", "fact-frame-not-text", BAD_TEXT, "text(item[\"frame\"])", *filed(pages=one_fact(frame=5)))
# Within one fact the fields are read in a fixed order: value, form, filing date, fiscal period, frame.
refuse("filing_observations", "value-is-read-before-the-form", BAD_DECIMAL, 'decimal(fact.get("val"))', *filed(pages=one_fact(val=None, form="")))
refuse("filing_observations", "form-is-read-before-the-filing-date", BAD_TEXT, 'text(fact.get("form"))', *filed(pages=one_fact(form="", filed="x")))
refuse("filing_observations", "filing-date-is-read-before-the-fiscal-period", "invalid_market_date", 'day(fact.get("filed"))',
       *filed(pages=one_fact(filed="x", fp="")))
refuse("filing_observations", "year-is-read-before-the-value", "invalid_fiscal_year", FACT_FY, *filed(pages=one_fact(fy=1, val=None)))
refuse("filing_observations", "accession-is-read-before-the-year", BAD_TEXT, 'text(fact.get("accn"))', *filed(pages=one_fact(accn="", fy=1)))
refuse("filing_observations", "request-is-checked-before-the-pages", BAD_FIELDS, FILING_FIELDS, *filed(request="x", pages=[]))
refuse("filing_observations", "periods-are-checked-before-the-page-count", BAD_BOUND, PERIODS_BOUND, *filed(request=filing_request(periods=[]), pages=[]))
refuse("filing_observations", "page-count-is-checked-before-the-identity", "filing_route_does_not_paginate", ONE_PAGE,
       *filed(pages=[filing_page(cik=1), filing_page()]))
refuse("filing_observations", "identity-is-checked-before-the-entity-name", "filing_provider_identity_mismatch", PAGE_IDENTITY,
       *filed(pages=[filing_page(cik=1, entityName="")]))
refuse("filing_observations", "entity-name-is-checked-before-the-units", BAD_TEXT, 'text(page.get("entityName"))',
       *filed(pages=[filing_page(entityName="", units=[])]))
CASES.refusal("filing_observations", "page-is-not-a-dict", args=filed(pages=["x"]), raises="builtins.AttributeError",
              message="'str' object has no attribute 'get'", guard='page.get("cik")')

# ----------------------------------------------------------------------------- price_observations
PRICE_FIELDS = ('exact_object(request, {"symbols", "start", "end", "timeframe", "feed", "delay", "currency", "adjustment",\n'
                '                           "asof", "session", "calendar", "timezone", "expected_bars"})')
SYMBOLS_BOUND = 'bounded_list(request["symbols"], maximum=MAX_LISTINGS, minimum=1)'
SYMBOLS_UNIQUE = "len(set(name(symbol) for symbol in symbols)) == len(symbols)"
REQUEST_INTERVAL = ("start < end", 2)
REQUEST_TEXT = "text(request[key])"
DELAY_RULE = 'request["delay"] in {"real-time", "delayed", "end-of-day", "unknown"}'
PRICE_CURRENCY = 're.fullmatch(r"[A-Z]{3}", text(request["currency"])) is not None'
ADJ_SUBSET = 'set(adjustments) <= {"raw", "split", "dividend", "spinoff", "all"}'
ADJ_UNIQUE = "len(set(adjustments)) == len(adjustments)"
ADJ_COMBINED = 'len(adjustments) == 1 or not set(adjustments) & {"raw", "all"}'
ASOF_DAY = 'day(request["asof"])'
ZONE = 'ZoneInfo(request["timezone"])'
EXPECTED_BOUND = 'bounded_list(request["expected_bars"], maximum=MAX_OBSERVATIONS, minimum=1)'
EXPECTED_FIELDS = 'exact_object(item, {"listing_id", "symbol", "start", "end"})'
EXPECTED_SYMBOL = 'item["symbol"] in symbols'
EXPECTED_INTERVAL = "start <= left < right <= end"
EXPECTED_UNIQUE = "key not in by_key"
BARS_DICT = 'isinstance(bars, dict) and len(bars) <= MAX_LISTINGS'
BARS_SYMBOL = ("symbol in symbols", 2)
BARS_BOUND = "bounded_list(observations, maximum=MAX_OBSERVATIONS)"
BAR_FIELDS = 'exact_object(bar, {"t", "o", "h", "l", "c", "v", "n", "vw"})'
BAR_REQUESTED = "key in by_key"
BAR_COUNT = 'type(bar["n"]) is int and bar["n"] >= 0 and Decimal(values["v"]) >= 0'
BAR_OHLC = ('Decimal(values["l"]) <= min(Decimal(values["o"]), Decimal(values["c"]))\n'
            '                        and Decimal(values["h"]) >= max(Decimal(values["o"]), Decimal(values["c"]))\n'
            '                        and Decimal(values["l"]) >= 0')
RESULT_BOUND = ("len(result) <= MAX_OBSERVATIONS", 2)


def priced(request=None, pages=None, identities=None, prov=None, gaps=None, **changes):
    request = price_request(**changes) if request is None else request
    return price_call(request, pages, identities, prov, gaps)


def at(hour, minute=0, second=0, day=2):
    return f"2024-01-{day:02d}T{hour:02d}:{minute:02d}:{second:02d}Z"


CASES.value("price_observations", "bar-at-the-ohlc-edges-all-equal", args=priced(pages=[price_page([bar(o="3", h="3", l="3", c="3")])]))
CASES.value("price_observations", "same-bar-twice-is-a-gap", args=priced(pages=[price_page([bar(), bar(o="1.1")])]))
CASES.value("price_observations", "two-symbols",
            args=priced(price_request(symbols=["AAA", "BBB"],
                                      expected_bars=[expected_bar(), expected_bar(listing_id="lstb", symbol="BBB")]),
                        [{"bars": {"AAA": [bar()], "BBB": [bar()]}, "next_page_token": None}],
                        [listing(), listing(listing_id="lstb", symbol="BBB")],
                        provenance(universe={"as_of": T0, "coverage": "complete", "listing_ids": ["lst", "lstb"], "artifact": None})))
CASES.value("price_observations", "symbols-at-the-limit-of-64",
            args=priced(price_request(symbols=[f"s{index}" for index in range(64)],
                                      expected_bars=[expected_bar(symbol="s0")]),
                        [{"bars": {f"s{index}": [] for index in range(64)}, "next_page_token": None}]))
CASES.value("price_observations", "symbols-listed-in-bars-at-the-limit-of-64",
            args=priced(price_request(symbols=[f"s{index}" for index in range(64)],
                                      expected_bars=[expected_bar(symbol="s0")]),
                        [{"bars": {f"s{index}": [] for index in range(64)}, "next_page_token": None}]))
# --- delay
for _delay in ("real-time", "delayed", "end-of-day"):
    CASES.value("price_observations", f"delay-{_delay}", args=priced(delay=_delay))
for _slug, _delay in (("other", "slow"), ("uppercase", "DELAYED"), ("none", None), ("empty", "")):
    refuse("price_observations", f"delay-{_slug}", "invalid_feed_delay", DELAY_RULE, *priced(delay=_delay))
CASES.refusal("price_observations", "delay-unhashable", args=priced(delay=["delayed"]), raises="builtins.TypeError",
              message="cannot use 'list' as a set element (unhashable type: 'list')", guard=DELAY_RULE)
# --- adjustment
for _adjustment in ("raw", "all", "split", "dividend", "spinoff", "split,dividend", "dividend,spinoff,split", "split,dividend,spinoff"):
    CASES.value("price_observations", f"adjustment-{_adjustment.replace(',', '-')}", args=priced(adjustment=_adjustment))
refuse("price_observations", "adjustment-unknown-word", "invalid_price_adjustment", ADJ_SUBSET, *priced(adjustment="bogus"))
refuse("price_observations", "adjustment-split-twice", "invalid_price_adjustment", ADJ_UNIQUE, *priced(adjustment="split,split"))
refuse("price_observations", "adjustment-raw-with-split", "invalid_price_adjustment", ADJ_COMBINED, *priced(adjustment="raw,split"))
refuse("price_observations", "adjustment-all-with-split", "invalid_price_adjustment", ADJ_COMBINED, *priced(adjustment="all,split"))
refuse("price_observations", "adjustment-dividend-with-all", "invalid_price_adjustment", ADJ_COMBINED, *priced(adjustment="dividend,all"))
refuse("price_observations", "adjustment-raw-with-all", "invalid_price_adjustment", ADJ_COMBINED, *priced(adjustment="raw,all"))
refuse("price_observations", "adjustment-empty", BAD_TEXT, 'text(request["adjustment"])', *priced(adjustment=""))
# --- currency
for _slug, _currency in (("lowercase", "usd"), ("two-letters", "US"), ("four-letters", "USDX"), ("digit", "U5D")):
    refuse("price_observations", f"currency-{_slug}", "invalid_market_currency", PRICE_CURRENCY, *priced(currency=_currency))
refuse("price_observations", "currency-empty", BAD_TEXT, 'text(request["currency"])', *priced(currency=""))
# --- the plain text fields
for _key in ("timeframe", "feed", "session", "calendar", "timezone"):
    CASES.value("price_observations", f"{_key}-at-the-text-limit", args=priced(**({_key: "x" * 256} if _key != "timezone" else {})))
    refuse("price_observations", f"{_key}-over-the-text-limit", BAD_TEXT, REQUEST_TEXT, *priced(**{_key: "x" * 257}))
    refuse("price_observations", f"{_key}-empty", BAD_TEXT, REQUEST_TEXT, *priced(**{_key: ""}))
    refuse("price_observations", f"{_key}-not-text", BAD_TEXT, REQUEST_TEXT, *priced(**{_key: 5}))
    refuse("price_observations", f"{_key}-with-a-control", BAD_TEXT, REQUEST_TEXT, *priced(**{_key: "a\tb"}))
# --- the request itself
refuse("price_observations", "request-not-an-object", BAD_FIELDS, PRICE_FIELDS, *priced(request="x"))
refuse("price_observations", "symbols-empty", BAD_BOUND, SYMBOLS_BOUND, *priced(symbols=[]))
refuse("price_observations", "symbols-over-the-limit", BAD_BOUND, SYMBOLS_BOUND, *priced(symbols=[f"s{index}" for index in range(65)]))
refuse("price_observations", "symbol-not-an-identity", BAD_IDENTITY, "name(symbol)", *priced(symbols=["a b"]))
refuse("price_observations", "symbol-twice", "duplicate_requested_symbol", SYMBOLS_UNIQUE, *priced(symbols=["AAA", "AAA"]))
refuse("price_observations", "start-without-a-zone", BAD_STAMP, 'timestamp(request["start"])', *priced(start="2024-01-02T00:00:00"))
refuse("price_observations", "end-without-a-zone", BAD_STAMP, 'timestamp(request["end"])', *priced(end="2024-01-03T00:00:00"))
refuse("price_observations", "interval-empty", "invalid_market_request_interval", REQUEST_INTERVAL, *priced(end="2024-01-02T00:00:00Z"))
refuse("price_observations", "interval-empty-in-another-offset", "invalid_market_request_interval", REQUEST_INTERVAL,
       *priced(end="2024-01-02T01:00:00+01:00"))
CASES.value("price_observations", "interval-one-second", args=priced(price_request(end="2024-01-02T00:00:01Z", expected_bars=[
    expected_bar(start="2024-01-02T00:00:00Z", end="2024-01-02T00:00:01Z")]), [price_page([bar(t="2024-01-02T00:00:00Z")])]))
# The fields are read in order: symbols, interval, the five texts, delay, currency, adjustment, asof, zone, expected bars.
refuse("price_observations", "symbols-before-the-interval", BAD_BOUND, SYMBOLS_BOUND, *priced(symbols=[], start="x"))
refuse("price_observations", "interval-before-the-texts", BAD_STAMP, 'timestamp(request["start"])', *priced(start="x", timeframe=""))
refuse("price_observations", "texts-before-the-delay", BAD_TEXT, REQUEST_TEXT, *priced(timeframe="", delay="x"))
refuse("price_observations", "delay-before-the-currency", "invalid_feed_delay", DELAY_RULE, *priced(delay="x", currency="x"))
refuse("price_observations", "currency-before-the-adjustment", "invalid_market_currency", PRICE_CURRENCY, *priced(currency="x", adjustment="bogus"))
refuse("price_observations", "adjustment-before-the-asof", "invalid_price_adjustment", ADJ_SUBSET, *priced(adjustment="bogus", asof="x"))
refuse("price_observations", "asof-before-the-zone", "invalid_market_date", ASOF_DAY, *priced(asof="x", timezone="Not/AZone"))
refuse("price_observations", "zone-before-the-expected-bars", "invalid_market_timezone", ZONE, *priced(timezone="Not/AZone", expected_bars=[]))
# --- asof
refuse("price_observations", "asof-empty", "invalid_market_date", ASOF_DAY, *priced(asof=""))
# --- time zones: names that every zone database resolves the same way
for _slug, _zone, _reason in (("unknown-name", "Not/AZone", "ZoneInfoNotFoundError"), ("unknown-region", "Atlantis/Poseidonis", ""),
                              ("single-unknown-word", "Nowhere", ""), ("with-a-space", "America/New York", ""),
                              ("non-ascii", "日本", ""), ("directory-name", "America", ""), ("parent-segment", "../x", "ValueError"),
                              ("dot-dot", "..", "ValueError"), ("absolute", "/etc/localtime", "ValueError"),
                              ("trailing-slash", "America/New_York/", "ValueError"), ("double-slash", "America//New_York", "ValueError"),
                              ("dot-segment", "./UTC", "ValueError"), ("single-dot", ".", "ValueError")):
    refuse("price_observations", f"zone-{_slug}", "invalid_market_timezone", ZONE, *priced(timezone=_zone))
# The zone is not used to read the bars: instants are read as written. A spring-forward day, a local time that does not
# exist, an ambiguous local time written with each of its two offsets, and times without any offset.
_spring = {"start": "2024-03-10T00:00:00Z", "end": "2024-03-11T00:00:00Z"}
CASES.value("price_observations", "nonexistent-local-time-with-an-offset-is-read-as-written",
            args=priced(price_request(**_spring, expected_bars=[expected_bar(start="2024-03-10T07:30:00Z", end="2024-03-10T07:31:00Z")]),
                        [price_page([bar(t="2024-03-10T02:30:00-05:00")])], None, provenance(retrieved_at="2024-03-11T00:00:00Z")))
_fall = {"start": "2024-11-03T04:00:00Z", "end": "2024-11-04T00:00:00Z"}
CASES.value("price_observations", "ambiguous-local-time-twice-with-one-offset-is-a-duplicate",
            args=priced(price_request(**_fall, expected_bars=[expected_bar(start="2024-11-03T05:30:00Z", end="2024-11-03T05:31:00Z")]),
                        [price_page([bar(t="2024-11-03T01:30:00-04:00"), bar(t="2024-11-03T05:30:00Z")])],
                        None, provenance(retrieved_at="2024-11-04T00:00:00Z")))
for _slug, _local in (("nonexistent", "2024-03-10T02:30:00"), ("ambiguous", "2024-11-03T01:30:00")):
    refuse("price_observations", f"{_slug}-local-time-as-the-request-start-has-no-offset", BAD_STAMP, 'timestamp(request["start"])',
           *priced(start=_local))
    refuse("price_observations", f"{_slug}-local-time-as-the-request-end-has-no-offset", BAD_STAMP, 'timestamp(request["end"])',
           *priced(end=_local))
    refuse("price_observations", f"{_slug}-local-time-as-a-bar-time-has-no-offset", BAD_STAMP, 'timestamp(bar["t"])',
           *priced(pages=[price_page([bar(t=_local)])]))
    refuse("price_observations", f"{_slug}-local-time-as-an-expected-start-has-no-offset", BAD_STAMP, ('timestamp(item["start"])', 1),
           *priced(expected_bars=[expected_bar(start=_local)]))
# --- expected bars
CASES.value("price_observations", "expected-bar-at-the-start-and-end-of-the-request",
            args=priced(price_request(expected_bars=[expected_bar(start="2024-01-02T00:00:00Z", end="2024-01-03T00:00:00Z")]),
                        [price_page([bar(t="2024-01-02T00:00:00Z")])]))
refuse("price_observations", "expected-bars-empty", BAD_BOUND, EXPECTED_BOUND, *priced(expected_bars=[]))
refuse("price_observations", "expected-bar-not-an-object", BAD_FIELDS, EXPECTED_FIELDS, *priced(expected_bars=["x"]))
refuse("price_observations", "expected-bar-listing-not-an-identity", BAD_IDENTITY, 'name(item["listing_id"])',
       *priced(expected_bars=[expected_bar(listing_id="a b")]))
refuse("price_observations", "expected-bar-symbol-not-requested", "unexpected_bar_symbol", EXPECTED_SYMBOL,
       *priced(expected_bars=[expected_bar(symbol="BBB")]))
refuse("price_observations", "expected-bar-listing-is-read-before-the-symbol", BAD_IDENTITY, 'name(item["listing_id"])',
       *priced(expected_bars=[expected_bar(listing_id="a b", symbol="BBB")]))
refuse("price_observations", "expected-bar-symbol-is-read-before-the-times", "unexpected_bar_symbol", EXPECTED_SYMBOL,
       *priced(expected_bars=[expected_bar(symbol="BBB", start="x")]))
refuse("price_observations", "expected-bar-end-without-a-zone", BAD_STAMP, ('timestamp(item["end"])', 1),
       *priced(expected_bars=[expected_bar(end="2024-01-02T14:31:00")]))
refuse("price_observations", "expected-bar-starts-before-the-request", "invalid_expected_bar_interval", EXPECTED_INTERVAL,
       *priced(expected_bars=[expected_bar(start="2024-01-01T23:59:59Z")]))
refuse("price_observations", "expected-bar-empty", "invalid_expected_bar_interval", EXPECTED_INTERVAL,
       *priced(expected_bars=[expected_bar(end=BAR_T)]))
refuse("price_observations", "expected-bar-empty-in-another-offset", "invalid_expected_bar_interval", EXPECTED_INTERVAL,
       *priced(expected_bars=[expected_bar(end="2024-01-02T09:30:00-05:00")]))
refuse("price_observations", "expected-bar-twice", "duplicate_expected_bar", EXPECTED_UNIQUE,
       *priced(expected_bars=[expected_bar(), expected_bar()]))
# --- the universe and the corporate actions in the provenance
CASES.value("price_observations", "universe-not-applicable-is-a-gap",
            args=priced(prov=provenance(universe={"as_of": T0, "coverage": "not-applicable", "listing_ids": ["lst"], "artifact": None})))
CASES.value("price_observations", "universe-without-listings-is-a-gap",
            args=priced(prov=provenance(universe={"as_of": T0, "coverage": "complete", "listing_ids": [], "artifact": None})))
CASES.value("price_observations", "universe-observed-at-the-request-start-is-no-gap",
            args=priced(prov=provenance(universe={"as_of": "2024-01-02T00:00:00Z", "coverage": "complete", "listing_ids": ["lst"], "artifact": None})))
CASES.value("price_observations", "universe-observed-in-another-offset-before-the-start",
            args=priced(prov=provenance(universe={"as_of": "2024-01-01T23:00:00-01:00", "coverage": "complete", "listing_ids": ["lst"], "artifact": None})))
refuse("price_observations", "universe-observed-without-a-zone", BAD_STAMP, ('timestamp(universe["as_of"])', 2),
       *priced(prov=provenance(universe={"as_of": "2024-01-01", "coverage": "complete", "listing_ids": ["lst"], "artifact": None})))
CASES.value("price_observations", "corporate-action-coverage-not-applicable-is-a-gap",
            args=priced(prov=provenance(corporate_action_coverage="not-applicable")))
for _coverage in ("partial", "unknown", "complete"):
    CASES.value("price_observations", f"corporate-action-coverage-{_coverage}-is-no-gap-here",
                args=priced(prov=provenance(corporate_action_coverage=_coverage)))
CASES.value("price_observations", "action-of-a-listing-outside-the-universe",
            args=priced(identities=[listing(), listing(listing_id="outside")],
                        prov=provenance(corporate_actions=[action("split", listing_id="outside", ratio="2")])))
CASES.value("price_observations", "action-of-a-universe-listing-with-no-identity",
            args=priced(prov=provenance(universe={"as_of": T0, "coverage": "complete", "listing_ids": ["lst", "ghost"], "artifact": None},
                                        corporate_actions=[action("split", listing_id="ghost", ratio="2")])))
CASES.value("price_observations", "action-of-a-known-universe-listing", args=priced(prov=provenance(corporate_actions=[action("split", ratio="2")])))
CASES.value("price_observations", "dividend-currency-differs-from-one-of-two-identities",
            args=priced(identities=[listing(), listing(valid_from="2024-02-01T00:00:00Z", currency="EUR")],
                        prov=provenance(corporate_actions=[action("dividend", amount="1", currency="USD")])))
CASES.value("price_observations", "split-with-another-currency-listing-is-no-gap",
            args=priced(identities=[listing(currency="EUR")], prov=provenance(corporate_actions=[action("split", ratio="2")])))
CASES.refusal("price_observations", "provenance-without-a-universe", args=priced(prov={}), raises="builtins.KeyError",
              message="'universe'", guard='provenance["universe"]')
CASES.refusal("price_observations", "provenance-without-the-corporate-action-coverage",
              args=priced(prov=without(provenance(), "corporate_action_coverage")), raises="builtins.KeyError",
              message="'corporate_action_coverage'", guard='provenance["corporate_action_coverage"]')
CASES.refusal("price_observations", "provenance-without-the-corporate-actions",
              args=priced(prov=without(provenance(), "corporate_actions")), raises="builtins.KeyError",
              message="'corporate_actions'", guard='provenance["corporate_actions"]')
CASES.refusal("price_observations", "universe-without-its-coverage",
              args=priced(prov=provenance(universe={"as_of": T0, "listing_ids": []})), raises="builtins.KeyError",
              message="'coverage'", guard='universe["coverage"] == "not-applicable"')
CASES.refusal("price_observations", "universe-without-its-listing-ids",
              args=priced(prov=provenance(universe={"as_of": T0, "coverage": "partial"})), raises="builtins.KeyError",
              message="'listing_ids'", guard=('universe["listing_ids"]', 2),
              backstop=('universe["listing_ids"]', 4))
CASES.refusal("price_observations", "universe-without-its-observation-time",
              args=priced(prov=provenance(universe={"coverage": "complete", "listing_ids": ["lst"]})), raises="builtins.KeyError",
              message="'as_of'", guard=('universe["as_of"]', 2))
# Action fields are read only when the corporate actions are walked.
CASES.refusal("price_observations", "action-without-a-listing",
              args=priced(prov=provenance(corporate_actions=[{"type": "split"}])), raises="builtins.KeyError",
              message="'listing_id'", guard=('action["listing_id"]', 2))
CASES.refusal("price_observations", "dividend-without-a-currency",
              args=priced(prov=provenance(corporate_actions=[{"listing_id": "lst", "type": "dividend"}])), raises="builtins.KeyError",
              message="'currency'", guard=('action["currency"]', 4))
# --- pages
CASES.refusal("price_observations", "page-is-not-a-dict", args=priced(pages=["x"]), raises="builtins.AttributeError",
              message="'str' object has no attribute 'get'", guard='page.get("bars")')
CASES.refusal("price_observations", "page-is-a-number", args=priced(pages=[5]), raises="builtins.TypeError",
              message="argument of type 'int' is not a container or iterable", guard='"next_page_token" not in page')
refuse("price_observations", "page-without-bars", "invalid_price_response", BARS_DICT, *priced(pages=[{"next_page_token": None}]))
refuse("price_observations", "bars-over-the-limit-of-64-symbols", "invalid_price_response", BARS_DICT,
       *priced(price_request(symbols=[f"s{index}" for index in range(64)], expected_bars=[expected_bar(symbol="s0")]),
               [{"bars": {f"s{index}": [] for index in range(65)}, "next_page_token": None}]))
refuse("price_observations", "bars-for-an-unrequested-symbol", "unrequested_price_symbol", BARS_SYMBOL,
       *priced(pages=[{"bars": {"ZZZ": [bar()]}, "next_page_token": None}]))
refuse("price_observations", "unrequested-symbol-with-no-bars", "unrequested_price_symbol", BARS_SYMBOL,
       *priced(pages=[{"bars": {"ZZZ": []}, "next_page_token": None}]))
refuse("price_observations", "bars-of-a-symbol-not-a-list", BAD_BOUND, BARS_BOUND, *priced(pages=[{"bars": {"AAA": {}}, "next_page_token": None}]))
refuse("price_observations", "bar-not-an-object", BAD_FIELDS, BAR_FIELDS, *priced(pages=[price_page(["x"])]))
refuse("price_observations", "bar-not-expected-time", "unrequested_price_bar", BAR_REQUESTED, *priced(pages=[price_page([bar(t=at(14, 31))])]))
for _key in ("o", "h", "l", "c", "v"):
    for _slug, _value in (("none", None), ("float", 1.5), ("text", "abc"), ("bool", True)):
        refuse("price_observations", f"bar-{_key}-{_slug}", BAD_DECIMAL, "decimal(bar[key])", *priced(pages=[price_page([bar(**{_key: _value})])]))
    refuse("price_observations", f"bar-{_key}-out-of-bounds", BAD_BOUND_DECIMAL, "decimal(bar[key])",
           *priced(pages=[price_page([bar(**{_key: "1E+33"})])]))
refuse("price_observations", "bar-vwap-not-a-decimal", BAD_DECIMAL, 'decimal(bar["vw"])', *priced(pages=[price_page([bar(vw="abc")])]))
refuse("price_observations", "bar-vwap-out-of-bounds", BAD_BOUND_DECIMAL, 'decimal(bar["vw"])', *priced(pages=[price_page([bar(vw="1E+33")])]))
refuse("price_observations", "bar-open-is-read-before-the-others", BAD_DECIMAL, "decimal(bar[key])", *priced(pages=[price_page([bar(o="x", v=None)])]))
for _slug, _count in (("negative", -1), ("float", 3.0), ("text", "3"), ("bool", True), ("none", None)):
    refuse("price_observations", f"bar-count-{_slug}", "invalid_bar_count", BAR_COUNT, *priced(pages=[price_page([bar(n=_count)])]))
refuse("price_observations", "bar-volume-negative", "invalid_bar_count", BAR_COUNT, *priced(pages=[price_page([bar(v="-1")])]))
refuse("price_observations", "bar-volume-slightly-negative", "invalid_bar_count", BAR_COUNT, *priced(pages=[price_page([bar(v="-0.0001")])]))
refuse("price_observations", "bar-count-is-read-before-the-bounds", "invalid_bar_count", BAR_COUNT,
       *priced(pages=[price_page([bar(n=-1, l="9")])]))
refuse("price_observations", "bar-low-above-open", "invalid_ohlc_bounds", BAR_OHLC, *priced(pages=[price_page([bar(o="1", h="3", l="1.5", c="2")])]))
refuse("price_observations", "bar-low-above-close", "invalid_ohlc_bounds", BAR_OHLC, *priced(pages=[price_page([bar(o="2", h="3", l="1.5", c="1")])]))
refuse("price_observations", "bar-high-below-open", "invalid_ohlc_bounds", BAR_OHLC, *priced(pages=[price_page([bar(o="3", h="2", l="1", c="1.5")])]))
refuse("price_observations", "bar-high-below-close", "invalid_ohlc_bounds", BAR_OHLC, *priced(pages=[price_page([bar(o="1.5", h="2", l="1", c="3")])]))
CASES.value("price_observations", "bar-low-exactly-zero", args=priced(pages=[price_page([bar(o="0", h="1", l="0", c="0")])]))
refuse("price_observations", "bar-low-negative", "invalid_ohlc_bounds", BAR_OHLC, *priced(pages=[price_page([bar(o="1", h="2", l="-1", c="1.5")])]))
refuse("price_observations", "bar-low-slightly-negative", "invalid_ohlc_bounds", BAR_OHLC, *priced(pages=[price_page([bar(o="0", h="1", l="-0.0001", c="0")])]))
# --- identity of the listing at the bar's time
def listing_at(**changes):
    return priced(identities=[listing(**changes)])


CASES.value("price_observations", "listing-valid-from-the-bar-time", args=listing_at(valid_from=BAR_T))
CASES.value("price_observations", "listing-valid-from-a-second-after-the-bar-time", args=listing_at(valid_from=at(14, 30, 1)))
CASES.value("price_observations", "listing-valid-until-the-bar-time-is-not-valid-at-it", args=listing_at(valid_to=BAR_T))
CASES.value("price_observations", "listing-valid-until-a-second-before-the-bar-time", args=listing_at(valid_to=at(14, 29, 59)))
CASES.value("price_observations", "listing-of-another-symbol", args=listing_at(symbol="BBB"))
CASES.value("price_observations", "listing-of-another-id-than-expected", args=listing_at(listing_id="other"))
CASES.value("price_observations", "two-listings-valid-at-once", args=priced(identities=[listing(), listing(listing_id="lstb")]))
CASES.value("price_observations", "two-listings-one-valid-at-the-bar-time",
            args=priced(identities=[listing(valid_to="2024-01-02T00:00:00Z"), listing(listing_id="lstb", valid_from="2024-01-02T00:00:00Z")]))
# With a mapping date the whole UTC day decides which listing the symbol meant.
MAP = {"asof": "2024-01-02"}
MAP_FROM = "2024-01-02T00:00:00Z"
MAP_TO = "2024-01-03T00:00:00Z"
CASES.value("price_observations", "mapping-day-listing-valid-all-day", args=priced(**MAP))
CASES.value("price_observations", "mapping-day-listing-valid-since-before", args=priced(identities=[listing(valid_from="2023-06-01T00:00:00Z", valid_to=MAP_TO)], **MAP))
CASES.value("price_observations", "mapping-day-listing-valid-from-midnight",
            args=priced(identities=[listing(valid_from=MAP_FROM)], **MAP))
CASES.value("price_observations", "mapping-day-listing-valid-from-the-next-midnight",
            args=priced(identities=[listing(valid_from=MAP_TO)], **MAP))
CASES.value("price_observations", "mapping-day-listing-valid-until-midnight",
            args=priced(identities=[listing(valid_to=MAP_FROM)], **MAP))
CASES.value("price_observations", "mapping-day-listing-valid-until-the-next-midnight",
            args=priced(identities=[listing(valid_to=MAP_TO)], **MAP))
CASES.value("price_observations", "mapping-day-before-the-listing-existed", args=priced(identities=[listing(valid_from="2024-01-05T00:00:00Z")], **MAP))
CASES.value("price_observations", "mapping-day-listing-still-ambiguous-with-an-open-end",
            args=priced(identities=[listing(valid_from="2024-01-02T12:00:00Z", valid_to=None)], **MAP))
# --- completeness of a bar
CASES.value("price_observations", "bar-ends-exactly-at-the-retrieval", args=priced(prov=provenance(retrieved_at=BAR_END)))
refuse("price_observations", "retrieval-time-without-a-zone", BAD_STAMP, 'timestamp(provenance["retrieved_at"])',
       *priced(prov=provenance(retrieved_at="2024-01-03T00:00:00")))
CASES.refusal("price_observations", "provenance-without-the-retrieval-time",
              args=priced(prov=without(provenance(), "retrieved_at")), raises="builtins.KeyError", message="'retrieved_at'",
              guard='provenance["retrieved_at"]')
# --- what is missing and what is outside the universe
CASES.value("price_observations", "no-bars-and-an-empty-universe",
            args=priced(pages=[], prov=provenance(universe={"as_of": T0, "coverage": "complete", "listing_ids": [], "artifact": None})))
# --- bounds of 4,096: the least valid request, bar and expected bar; a count that is refused before its items are read has
# placeholder items
_stamp = lambda n: (datetime(2024, 1, 2, tzinfo=timezone.utc) + timedelta(seconds=n)).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
LEAN_STAMP = _stamp(0)


def lean_request(expected):
    return {"symbols": ["A"], "start": "2024-01-02T00:00:00Z", "end": "2024-01-03T00:00:00Z", "timeframe": "t", "feed": "f",
            "delay": "delayed", "currency": "USD", "adjustment": "raw", "asof": "-", "session": "s", "calendar": "c",
            "timezone": "UTC", "expected_bars": expected}


def lean_expected(n):
    return {"listing_id": "l", "symbol": "A", "start": _stamp(n), "end": _stamp(n + 1)}


def lean_bar(n=0):
    return {"t": _stamp(n), "o": "1", "h": "1", "l": "1", "c": "1", "v": 0, "n": 0, "vw": None}


def lean(expected, pages, gaps):
    universe_of_one = {"as_of": T0, "coverage": "complete", "listing_ids": ["l"], "artifact": None}
    return [lean_request(expected), pages, [listing(listing_id="l", symbol="A")], provenance(universe=universe_of_one), gaps]


def lean_page(bars):
    return {"bars": {"A": bars}, "next_page_token": None}


REPEATED = "duplicate_or_conflicting_price_bar"
CASES.value("price_observations", "bars-and-results-at-the-limit-of-4096",
            args=lean([lean_expected(0)], [lean_page([lean_bar()] * 4096)], {REPEATED}))
CASES.value("price_observations", "expected-bars-at-the-limit-of-4096",
            args=lean([lean_expected(n) for n in range(4096)], [], {"requested_price_observation_missing", "universe_member_observation_missing"}))
refuse("price_observations", "expected-bars-over-the-limit", BAD_BOUND, EXPECTED_BOUND, *lean([0] * 4097, [], set()))
refuse("price_observations", "bars-of-a-symbol-over-the-limit", BAD_BOUND, BARS_BOUND, *lean([lean_expected(0)], [lean_page([0] * 4097)], set()))
refuse("price_observations", "results-over-the-limit-across-pages", "market_observation_bound", RESULT_BOUND,
       *lean([lean_expected(0)], [lean_page([lean_bar()] * 4096), lean_page([lean_bar()])], {REPEATED}))

# ----------------------------------------------------------------------------- validate_closure
SEC = "sec-company-concept"
ALPACA = "alpaca-stock-bars"
RECORD = "market-record.json"
POLICY_BYTES = b'{"policy": "p"}'
UNIVERSE_BYTES = b'{"universe": "u"}'
CLOSURE_SCHEMA = "market-evidence/v1"


def page_bytes(route, index=0, token=None):
    if route == SEC:
        return blob(filing_page())
    return blob({"bars": {"AAA": [bar()]} if index == 0 else {"AAA": []}, "next_page_token": token})


def model(route=SEC, pages=None, tokens=None, request=None, listings_=None, prov=None, with_policy=True, with_universe=True,
          record=None, source="src"):
    """A closure's record and its files: ``pages`` are the provider files, ``tokens`` the token each page is asked with."""
    pages = [page_bytes(route)] if pages is None else pages
    tokens = [None] + [None] * (len(pages) - 1) if tokens is None else tokens
    files = {f"page{index}.json": data for index, data in enumerate(pages)}
    if with_policy:
        files["policy.json"] = POLICY_BYTES
    if with_universe:
        files["universe.json"] = UNIVERSE_BYTES
    provider = "sec" if route == SEC else "alpaca"
    scope_changes = {
        "provider": provider, "retrieved_at": "2024-06-01T00:00:00Z",
        "policy_reference": policy(artifact=ref("policy.json", POLICY_BYTES)) if with_policy else None,
        "universe": universe(listing_ids=["lst"], artifact=ref("universe.json", UNIVERSE_BYTES) if with_universe else None)}
    scope_changes.update(prov or {})
    document = {"schema_version": CLOSURE_SCHEMA, "profile": PROFILE, "source_id": source, "route": route,
                "request": (filing_request() if route == SEC else price_request()) if request is None else request,
                "artifacts": None,
                "pages": [{"artifact": ref(f"page{index}.json", data), "request_token": tokens[index]} for index, data in enumerate(pages)],
                "listings": [listing()] if listings_ is None else listings_,
                "provenance": scope_value(**scope_changes)}
    document.update(record or {})
    return {"record": document, "files": files}


def built(shape, artifacts="auto", record_bytes=None, drop=(), add=None):
    files = dict(shape["files"])
    record = dict(shape["record"])
    if artifacts == "auto":
        record["artifacts"] = [member(path, data) for path, data in sorted(files.items())]
    else:
        record["artifacts"] = artifacts
    result = {RECORD: blob(record) if record_bytes is None else record_bytes}
    result.update({path: data for path, data in files.items() if path not in drop})
    result.update(add or {})
    return result


def closed(source="src", **kwargs):
    build_args = {key: kwargs.pop(key) for key in ("artifacts", "record_bytes", "drop", "add") if key in kwargs}
    return [source, built(model(source=source, **kwargs), **build_args)]


def bad(slug, reason, guard, source="src", **kwargs):
    refuse("validate_closure", slug, reason, guard, *closed(source, **kwargs))


MEMBERS_CALL = 'validate_members(document["artifacts"], files, RECORD)'
LISTINGS_CALL = 'listings(document["listings"], gaps)'
SCOPE_CALL = 'scope(document["provenance"], members, used, gaps)'
RECORD_FIELDS = ('exact_object(json_document(files[RECORD]), {"schema_version", "profile", "source_id", "route", "request",\n'
                 '                                                         "artifacts", "pages", "listings", "provenance"})')
PAGES_BOUND = 'bounded_list(document["pages"], maximum=MAX_PAGES, minimum=1)'
PAGE_FIELDS = 'exact_object(page, {"artifact", "request_token"})'
CHAIN = 'token == previous and (index == 0 or token is not None) and token not in tokens'
SCHEMA_RULE = 'document["schema_version"] == SCHEMA and document["profile"] == PROFILE'
PAGE_REF = 'reference(page["artifact"], members, used)'
PROVIDER_DOC = "provider_document(files[path])"
FILING_CALL = 'filing_observations(document["request"], pages, identities, gaps)'
PRICE_CALL = 'price_observations(document["request"], pages, identities, provenance, gaps)'


def chain(count, last=None, prefix="t"):
    """Pages that ask for the token the page before gave."""
    pages = [blob({"bars": {"AAA": [bar()] if index == 0 else []}, "next_page_token": f"{prefix}{index + 1}" if index + 1 < count else last})
             for index in range(count)]
    return pages, [None] + [f"{prefix}{index}" for index in range(1, count)]


CASES.value("validate_closure", "prices-with-a-continuation-are-incomplete",
            args=closed(route=ALPACA, pages=[blob({"bars": {"AAA": [bar()]}, "next_page_token": "more"})]))
CASES.value("validate_closure", "prices-sixteen-pages", args=closed(route=ALPACA, pages=chain(16)[0], tokens=chain(16)[1]))
CASES.value("validate_closure", "prices-token-at-the-text-limit",
            args=closed(route=ALPACA, pages=chain(2, prefix="k" * 4095)[0], tokens=chain(2, prefix="k" * 4095)[1]))
CASES.value("validate_closure", "prices-continuation-at-the-text-limit",
            args=closed(route=ALPACA, pages=[blob({"bars": {"AAA": [bar()]}, "next_page_token": "k" * 4096})]))
CASES.value("validate_closure", "gaps-are-reported-sorted",
            args=closed(with_policy=False, with_universe=False, listings_=[listing(status="unknown")],
                        prov={"conflicts": ["c"], "excluded": ["e"], "corporate_action_coverage": "partial"}))
CASES.value("validate_closure", "files-are-listed-in-path-order",
            args=[ "src", dict(reversed(list(built(model()).items())))])
# --- the record
refuse("validate_closure", "record-missing", "market_record_missing", "RECORD in files", "src", {"page0.json": b"{}"})
refuse("validate_closure", "no-files", "market_record_missing", "RECORD in files", "src", {})
refuse("validate_closure", "record-not-json", "invalid_evidence_json", "json_document(files[RECORD])", "src", {RECORD: b"x"})
refuse("validate_closure", "record-is-a-list", "invalid_evidence_document", "json_document(files[RECORD])", "src", {RECORD: b"[]"})
refuse("validate_closure", "record-is-empty", BAD_FIELDS, RECORD_FIELDS, "src", {RECORD: b"{}"})
bad("schema-version-other", "unsupported_market_schema", SCHEMA_RULE, record={"schema_version": "market-evidence/v2"})
bad("profile-other", "unsupported_market_schema", SCHEMA_RULE, record={"profile": "market_evidence/v2"})
bad("profile-is-the-schema-name", "unsupported_market_schema", SCHEMA_RULE, record={"profile": "market-evidence/v1"})
bad("source-id-differs", "market_source_identity_mismatch", 'document["source_id"] == source_id', record={"source_id": "other"})
for _slug, _route in (("other", "yahoo"), ("none", None), ("uppercase", "SEC-COMPANY-CONCEPT"), ("list", [SEC]), ("empty", "")):
    bad(f"route-{_slug}", "unsupported_market_route", 'document["route"] in ROUTES', record={"route": _route})
bad("schema-is-checked-before-the-source-id", "unsupported_market_schema", SCHEMA_RULE,
    record={"schema_version": "x", "source_id": "other", "route": "x"})
bad("source-id-is-checked-before-the-route", "market_source_identity_mismatch", 'document["source_id"] == source_id',
    record={"source_id": "other", "route": "x"})
bad("route-is-checked-before-the-members", "unsupported_market_route", 'document["route"] in ROUTES',
    record={"route": "x"}, artifacts=[])
# --- the members
bad("artifacts-not-a-list", BAD_BOUND, MEMBERS_CALL, artifacts="x")
bad("member-content-differs", "artifact_content_mismatch", MEMBERS_CALL,
    artifacts=[member("page0.json", b"other"), member("policy.json", POLICY_BYTES), member("universe.json", UNIVERSE_BYTES)])
bad("member-listed-without-its-file", "artifact_membership_mismatch", MEMBERS_CALL,
    artifacts=[member("page0.json", page_bytes(SEC)), member("policy.json", POLICY_BYTES), member("universe.json", UNIVERSE_BYTES),
               member("ghost.json", b"x")])
bad("file-delivered-without-a-member", "artifact_closure_incomplete", MEMBERS_CALL, add={"extra.json": b"{}"})
bad("members-are-checked-before-the-listings", "artifact_closure_incomplete", MEMBERS_CALL, add={"extra.json": b"{}"},
    listings_="x")
# --- listings and scope as the record gives them
bad("listings-refused", BAD_BOUND, LISTINGS_CALL, listings_="x")
bad("listing-refused", "invalid_listing_status", LISTINGS_CALL, listings_=[listing(status="paused")])
bad("listings-are-checked-before-the-scope", BAD_BOUND, LISTINGS_CALL, listings_="x", prov={"provider": "!"})
bad("scope-refused", BAD_IDENTITY, SCOPE_CALL, prov={"provider": "a b"})
bad("scope-policy-unbound", BINDING, 'reference(policy["artifact"], members, used)',
    prov={"policy_reference": policy(artifact=ref("policy.json", b"other"))})
bad("scope-is-checked-before-the-pages", BAD_IDENTITY, SCOPE_CALL, prov={"provider": "a b"}, pages=[])
# --- the pages
bad("no-pages", BAD_BOUND, PAGES_BOUND, pages=[], tokens=[])
bad("pages-over-the-limit-of-sixteen", BAD_BOUND, PAGES_BOUND, route=ALPACA, pages=chain(17)[0], tokens=chain(17)[1])
bad("page-not-an-object", BAD_FIELDS, PAGE_FIELDS, record={"pages": ["x"]})
bad("token-empty", BAD_TEXT, "text(token, 4096)", route=ALPACA, tokens=[""])
bad("token-over-the-text-limit", BAD_TEXT, "text(token, 4096)", route=ALPACA, tokens=["k" * 4097])
bad("first-page-with-a-token", "market_pagination_chain_invalid", CHAIN, route=ALPACA, tokens=["t"])
bad("second-page-asks-for-another-token", "market_pagination_chain_invalid", CHAIN, route=ALPACA,
    pages=chain(2)[0], tokens=[None, "other"])
bad("token-asked-again", "market_pagination_chain_invalid", CHAIN, route=ALPACA,
    pages=[blob({"bars": {"AAA": [bar()]}, "next_page_token": "t"}), blob({"bars": {"AAA": []}, "next_page_token": "t"}),
           blob({"bars": {"AAA": []}, "next_page_token": None})], tokens=[None, "t", "t"])
bad("page-artifact-unbound", BINDING, PAGE_REF, record={"pages": [{"artifact": ref("page0.json", b"other"), "request_token": None}]})
bad("page-not-json", "invalid_evidence_json", PROVIDER_DOC, pages=[b"nope"])
bad("page-is-a-list", "invalid_evidence_document", PROVIDER_DOC, pages=[b"[]"])
CASES.refusal("validate_closure", "page-with-a-decimal-exponent-beyond-the-parser",
              args=closed(route=ALPACA, pages=[b'{"bars": {}, "x": 1e99999999999999999999999}']), raises="stem.InvalidOperation",
              message="[<class 'decimal.InvalidOperation'>]", guard=PROVIDER_DOC)
bad("continuation-not-text", BAD_TEXT, "text(previous, 4096)", route=ALPACA, pages=[blob({"bars": {}, "next_page_token": 5})])
bad("continuation-over-the-text-limit", BAD_TEXT, "text(previous, 4096)", route=ALPACA,
    pages=[blob({"bars": {}, "next_page_token": "k" * 4097})])
bad("pages-are-checked-before-the-provider", BAD_BOUND, PAGES_BOUND, pages=[], tokens=[], prov={"provider": "alpaca"})
# --- the provider and the route
bad("filing-provider-is-prices-provider", "market_provider_route_mismatch", 'provenance["provider"] == "sec"', prov={"provider": "alpaca"})
bad("filing-provider-other", "market_provider_route_mismatch", 'provenance["provider"] == "sec"', prov={"provider": "other"})
bad("prices-provider-is-filing-provider", "market_provider_route_mismatch", 'provenance["provider"] == "alpaca"', route=ALPACA, prov={"provider": "sec"})
bad("prices-provider-in-another-case", "market_provider_route_mismatch", 'provenance["provider"] == "alpaca"', route=ALPACA, prov={"provider": "Alpaca"})
bad("provider-is-checked-before-the-observations", "market_provider_route_mismatch", 'provenance["provider"] == "sec"',
    prov={"provider": "alpaca"}, request="x")
bad("filing-request-refused", BAD_FIELDS, FILING_CALL, request="x")
bad("filing-over-two-pages", "filing_route_does_not_paginate", FILING_CALL,
    pages=[blob({**filing_page(), "next_page_token": "t1"}), page_bytes(SEC)], tokens=[None, "t1"])
bad("filing-page-of-another-tag", "filing_provider_identity_mismatch", FILING_CALL, pages=[blob(filing_page(tag="Other"))])
bad("prices-request-refused", BAD_FIELDS, PRICE_CALL, route=ALPACA, request="x")
bad("prices-bar-not-expected", "unrequested_price_bar", PRICE_CALL, route=ALPACA,
    pages=[blob({"bars": {"AAA": [bar(t=at(15))]}, "next_page_token": None})])
bad("prices-unknown-zone", "invalid_market_timezone", PRICE_CALL, route=ALPACA, request=price_request(timezone="Not/AZone"))
# --- members nobody refers to
bad("member-not-referenced", "market_unreferenced_artifacts", "set(members) == used", add={"spare.json": b"{}"},
    artifacts=[member("page0.json", page_bytes(SEC)), member("policy.json", POLICY_BYTES), member("universe.json", UNIVERSE_BYTES),
               member("spare.json", b"{}")])
bad("members-are-checked-last", "filing_provider_identity_mismatch", FILING_CALL, pages=[blob(filing_page(tag="Other"))],
    add={"spare.json": b"{}"},
    artifacts=[member("page0.json", blob(filing_page(tag="Other"))), member("policy.json", POLICY_BYTES),
               member("universe.json", UNIVERSE_BYTES), member("spare.json", b"{}")])
bad("policy-not-referenced", "market_unreferenced_artifacts", "set(members) == used", with_policy=False,
    artifacts=[member("page0.json", page_bytes(SEC)), member("universe.json", UNIVERSE_BYTES),
               member("policy.json", POLICY_BYTES)], add={"policy.json": POLICY_BYTES})

# ----------------------------------------------------------------------------- scalar_bytes
CASES.value("scalar_bytes", "empty-data", args=[{"data": {}}])
CASES.value("scalar_bytes", "keys-are-sorted-and-indented", args=[{"data": {"b": [1, 2, {"z": None, "a": True}], "a": "x"}}])
CASES.value("scalar_bytes", "other-keys-of-the-report-are-ignored", args=[{"data": {"a": 1}, "valid": True, "reason": "x"}])
CASES.value("scalar_bytes", "text-is-not-escaped-to-ascii", args=[{"data": {"é": "日本\U0001f600"}}])
CASES.value("scalar_bytes", "controls-are-escaped", args=[{"data": {"a": "x\ny\t\x00\x7f"}}])
CASES.value("scalar_bytes", "separators-are-compact-after-the-comma-only", args=[{"data": {"a": [1, 2], "b": {"c": 3}}}])
CASES.value("scalar_bytes", "empty-containers", args=[{"data": {"a": [], "b": {}}}])
CASES.value("scalar_bytes", "numbers", args=[{"data": {"i": 10 ** 20, "f": 1.5, "neg": -0.0, "e": 1e-07}}])
CASES.value("scalar_bytes", "list-data", args=[{"data": [1, "a"]}])
CASES.value("scalar_bytes", "scalar-data", args=[{"data": "text"}])
CASES.refusal("scalar_bytes", "report-without-data", args=[{}], raises="builtins.KeyError", message="'data'", guard=('report["data"]', 1))
CASES.refusal("scalar_bytes", "not-a-finite-number", args=[{"data": {"a": float("nan")}}], raises="builtins.ValueError",
              message="Out of range float values are not JSON compliant: nan",
              guard='json.dumps(report["data"], ensure_ascii=False, indent=2, sort_keys=True,\n'
                    '                       separators=(",", ": "), allow_nan=False)')
CASES.refusal("scalar_bytes", "infinite-number", args=[{"data": [float("inf")]}], raises="builtins.ValueError",
              message="Out of range float values are not JSON compliant: inf",
              guard='json.dumps(report["data"], ensure_ascii=False, indent=2, sort_keys=True,\n'
                    '                       separators=(",", ": "), allow_nan=False)')
CASES.refusal("scalar_bytes", "value-without-a-json-form", args=[{"data": {"a": Decimal("1")}}], raises="builtins.TypeError",
              message="Object of type Decimal is not JSON serializable",
              guard='json.dumps(report["data"], ensure_ascii=False, indent=2, sort_keys=True,\n'
                    '                       separators=(",", ": "), allow_nan=False)')
CASES.refusal("scalar_bytes", "set-in-the-data", args=[{"data": {"a": {1}}}], raises="builtins.TypeError",
              message="Object of type set is not JSON serializable",
              guard='json.dumps(report["data"], ensure_ascii=False, indent=2, sort_keys=True,\n'
                    '                       separators=(",", ": "), allow_nan=False)')
CASES.refusal("scalar_bytes", "keys-of-mixed-types-cannot-be-sorted", args=[{"data": {1: "a", "b": 2}}], raises="builtins.TypeError",
              message="'<' not supported between instances of 'str' and 'int'",
              guard='json.dumps(report["data"], ensure_ascii=False, indent=2, sort_keys=True,\n'
                    '                       separators=(",", ": "), allow_nan=False)')
CASES.refusal("scalar_bytes", "lone-surrogate-cannot-be-encoded", args=[{"data": {"a": "\ud800"}}], raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\ud800' in position 10: surrogates not allowed",
              guard='(json.dumps(report["data"], ensure_ascii=False, indent=2, sort_keys=True,\n'
                    '                       separators=(",", ": "), allow_nan=False) + "\\n").encode("utf-8")')

# ----------------------------------------------------------------------------- validate_captured
def rendering(data):
    return (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True, separators=(",", ": "), allow_nan=False) + "\n").encode("utf-8")


DATA = {"route": "r", "observations": [], "gaps": []}
REPORT = {"profile": PROFILE, "valid": True, "data": DATA}
RENDERED = rendering(DATA)


def captured(report=None, structured="ok", files="ok", path=None, metadata=None):
    report = REPORT if report is None else report
    meta = {"market_evidence": report}
    if structured == "ok":
        meta["structured_view"] = {"path": "x", "content_hash": sha(rendering(report["data"] if isinstance(report, dict) and "data" in report else {}))}
    elif structured is not None:
        meta["structured_view"] = structured
    meta = metadata if metadata is not None else meta
    held = {"scalar.json": RENDERED} if files == "ok" else files
    return [report, meta, held, path]


BINDING_PROFILE = 'profile_for({}, metadata) == PROFILE'
BINDING_REPORT = 'metadata.get("market_evidence") == report'
NORMALIZED_MISMATCH = "market_normalized_binding_mismatch"
STRUCTURED_MISMATCH = "market_structured_binding_mismatch"
CASES.value("validate_captured", "bound-without-a-record-path", args=captured())
CASES.value("validate_captured", "bound-with-a-record-path", args=captured(files={"rec.json": RENDERED}, path="rec.json"))
CASES.value("validate_captured", "record-path-file-compactly-written-with-the-same-content",
            args=captured(files={"scalar.json": RENDERED, "rec.json": blob(DATA)}, path="rec.json"))
CASES.value("validate_captured", "rendering-may-be-any-file-of-the-closure",
            args=captured(files={"a.json": b"{}", "z.bin": RENDERED}))
CASES.value("validate_captured", "record-path-equal-in-value-with-a-float-for-an-int",
            args=captured(report={"profile": PROFILE, "data": {"n": 1}}, files={"rec.json": b'{"n": 1.0}', "s.json": rendering({"n": 1})}, path="rec.json"))
refuse("validate_captured", "metadata-without-the-report", NORMALIZED_MISMATCH, BINDING_PROFILE, REPORT,
       {"structured_view": {"content_hash": sha(RENDERED)}}, {"s.json": RENDERED}, None, backstop=BINDING_REPORT)
refuse("validate_captured", "metadata-report-is-none", NORMALIZED_MISMATCH, BINDING_PROFILE, REPORT,
       {"market_evidence": None}, {"s.json": RENDERED}, None, backstop=BINDING_REPORT)
refuse("validate_captured", "metadata-is-empty", NORMALIZED_MISMATCH, BINDING_PROFILE, REPORT, {}, {"s.json": RENDERED}, None,
       backstop=BINDING_REPORT)
refuse("validate_captured", "metadata-report-differs", NORMALIZED_MISMATCH, BINDING_REPORT, REPORT,
       {"market_evidence": {**REPORT, "valid": False}, "structured_view": {"content_hash": sha(RENDERED)}}, {"s.json": RENDERED}, None)
refuse("validate_captured", "report-differs-from-metadata-in-the-data", NORMALIZED_MISMATCH, BINDING_REPORT,
       {**REPORT, "data": {**DATA, "route": "other"}},
       {"market_evidence": REPORT, "structured_view": {"content_hash": sha(RENDERED)}}, {"s.json": RENDERED}, None)
refuse("validate_captured", "metadata-profile-other", "unsupported_market_profile", "profile_for({}, metadata)", {**REPORT, "profile": "x"},
       {"market_evidence": {**REPORT, "profile": "x"}}, {"s.json": RENDERED}, None)
refuse("validate_captured", "metadata-profile-missing", "unsupported_market_profile", "profile_for({}, metadata)", {"data": DATA},
       {"market_evidence": {"data": DATA}}, {"s.json": RENDERED}, None)
CASES.refusal("validate_captured", "report-without-data", args=[{"profile": PROFILE}, {"market_evidence": {"profile": PROFILE}}, {}, None],
              raises="builtins.KeyError", message="'data'", guard=("scalar_bytes(report)", 2))
refuse("validate_captured", "no-structured-view", STRUCTURED_MISMATCH, ("isinstance(structured, dict)", 2), REPORT,
       {"market_evidence": REPORT}, {"s.json": RENDERED}, None)
refuse("validate_captured", "structured-view-not-an-object", STRUCTURED_MISMATCH, ("isinstance(structured, dict)", 2), REPORT,
       {"market_evidence": REPORT, "structured_view": "x"}, {"s.json": RENDERED}, None)
refuse("validate_captured", "structured-view-without-a-hash", STRUCTURED_MISMATCH,
       'structured.get("content_hash") == file_binding(rendered)["content_hash"]', REPORT,
       {"market_evidence": REPORT, "structured_view": {"path": "x"}}, {"s.json": RENDERED}, None)
refuse("validate_captured", "structured-view-hash-differs", STRUCTURED_MISMATCH,
       'structured.get("content_hash") == file_binding(rendered)["content_hash"]', REPORT,
       {"market_evidence": REPORT, "structured_view": {"content_hash": sha(RENDERED + b" ")}}, {"s.json": RENDERED}, None)
refuse("validate_captured", "structured-view-hash-of-the-compact-rendering", STRUCTURED_MISMATCH,
       'structured.get("content_hash") == file_binding(rendered)["content_hash"]', REPORT,
       {"market_evidence": REPORT, "structured_view": {"content_hash": sha(blob(DATA))}}, {"s.json": RENDERED}, None)
refuse("validate_captured", "rendering-not-among-the-files", STRUCTURED_MISMATCH, "rendered in files.values()", *captured(files={"s.json": b"{}"}))
refuse("validate_captured", "no-files", STRUCTURED_MISMATCH, "rendered in files.values()", *captured(files={}))
refuse("validate_captured", "rendering-without-its-final-line-feed", STRUCTURED_MISMATCH, "rendered in files.values()",
       *captured(files={"s.json": RENDERED[:-1]}))
refuse("validate_captured", "record-path-not-among-the-files", "market_temporal_scalar_mismatch", "record_path in files",
       *captured(path="missing.json"))
refuse("validate_captured", "record-path-empty", "market_temporal_scalar_mismatch", "record_path in files", *captured(path=""))
refuse("validate_captured", "record-path-file-differs", "market_temporal_scalar_mismatch", 'json_document(files[record_path]) == report["data"]',
       *captured(files={"scalar.json": RENDERED, "rec.json": b'{"route": "other"}'}, path="rec.json"))
refuse("validate_captured", "record-path-file-is-the-whole-report", "market_temporal_scalar_mismatch",
       'json_document(files[record_path]) == report["data"]',
       *captured(files={"scalar.json": RENDERED, "rec.json": blob(REPORT)}, path="rec.json"))
refuse("validate_captured", "record-path-file-not-json", "invalid_evidence_json", "json_document(files[record_path])",
       *captured(files={"scalar.json": RENDERED, "rec.json": b"x"}, path="rec.json"))
refuse("validate_captured", "record-path-file-is-a-list", "invalid_evidence_document", "json_document(files[record_path])",
       *captured(files={"scalar.json": RENDERED, "rec.json": b"[]"}, path="rec.json"))
refuse("validate_captured", "binding-is-checked-before-the-structured-view", NORMALIZED_MISMATCH, BINDING_REPORT, REPORT,
       {"market_evidence": {**REPORT, "valid": False}}, {}, "missing.json")
refuse("validate_captured", "structured-view-is-checked-before-the-record-path", STRUCTURED_MISMATCH, ("isinstance(structured, dict)", 2), REPORT,
       {"market_evidence": REPORT}, {}, "missing.json")

# ----------------------------------------------------------------------------- qualify_cutoff
CUTOFF = utc(2024, 1, 5)
OBSERVED = utc(2024, 1, 7)
RETRIEVED = "2024-01-05T00:00:00Z"
NOT_COMPLETE = "market_scope_incomplete"
RETRIEVAL_TIMES = ('times["available"] <= retrieved <= observed and (times["retrieved"] is None or times["retrieved"] == retrieved)')
MEASURED_REQUIRED = 'measured is not None and all(value is not None for value in measured)'
BARS_INSIDE = ('all(measured[0] <= timestamp(item["start"]) < timestamp(item["end"]) <= measured[1]\n'
               '                    and timestamp(item["end"]) <= times["published"] for item in data["observations"])')
IDENTITY_BEFORE = ('timestamp(data["provenance"]["universe"]["as_of"]) <= cutoff\n'
                   '                and all(timestamp(item["status_at"]) <= cutoff for item in data["listings"])\n'
                   '                and all(timestamp(item["effective_at"]) <= cutoff for item in data["provenance"]["corporate_actions"])')
FILINGS_INSIDE = ('all(date.fromisoformat(item["period_end"]) <= measured[1].date()\n'
                  '                    and (item["period_start"] is None or measured[0].date() <= date.fromisoformat(item["period_start"]))\n'
                  '                    and date.fromisoformat(item["filed_date"]) <= times["published"].date() for item in data["observations"])')


def q_report(route=ALPACA, complete=True, observations=(), listings_=(), actions=(), retrieved=RETRIEVED, as_of=T0):
    return {"completeness": {"complete": complete},
            "data": {"route": route, "provenance": {"retrieved_at": retrieved, "universe": {"as_of": as_of},
                                                    "corporate_actions": list(actions)},
                     "observations": list(observations), "listings": list(listings_)}}


_UNSET = object()


def q_times(available=None, retrieved=None, measurement=_UNSET, published=None):
    return {"available": utc(2024, 1, 4) if available is None else available, "retrieved": retrieved,
            "measurement": (utc(2024, 1, 1), utc(2024, 1, 10)) if measurement is _UNSET else measurement,
            "published": utc(2024, 1, 6) if published is None else published}


def q_bar(start="2024-01-02T10:00:00Z", end="2024-01-02T10:01:00Z"):
    return {"start": start, "end": end}


def q_fact(period_start="2024-01-02", period_end="2024-01-03", filed_date="2024-01-02"):
    return {"period_start": period_start, "period_end": period_end, "filed_date": filed_date}


def q(report=None, times=None, cutoff=CUTOFF, observed=OBSERVED):
    return [q_report() if report is None else report, q_times() if times is None else times, cutoff, observed]


CASES.value("qualify_cutoff", "prices-without-observations", args=q())
CASES.value("qualify_cutoff", "prices-inside-the-interval", args=q(q_report(observations=[q_bar()])))
CASES.value("qualify_cutoff", "filings-without-observations", args=q(q_report(route=SEC)))
CASES.value("qualify_cutoff", "filings-inside-the-interval", args=q(q_report(route=SEC, observations=[q_fact()])))
CASES.value("qualify_cutoff", "another-route-is-judged-as-filings", args=q(q_report(route="other", observations=[q_fact()])))
CASES.value("qualify_cutoff", "measurement-given-as-a-list", args=q(times=q_times(measurement=[utc(2024, 1, 1), utc(2024, 1, 10)])))
CASES.value("qualify_cutoff", "observations-need-no-published-time-when-there-are-none", args=q(times=without(q_times(), "published")))
CASES.value("qualify_cutoff", "retrieval-equal-to-the-availability-time", args=q(times=q_times(available=utc(2024, 1, 5))))
CASES.value("qualify_cutoff", "retrieval-equal-to-the-observation-time", args=q(observed=utc(2024, 1, 5)))
CASES.value("qualify_cutoff", "retrieval-equal-to-the-recorded-retrieval", args=q(times=q_times(retrieved=utc(2024, 1, 5))))
CASES.value("qualify_cutoff", "recorded-retrieval-in-another-offset-is-the-same-instant",
            args=q(times=q_times(retrieved=datetime(2024, 1, 5, 5, 0, tzinfo=timezone(timedelta(hours=5))))))
CASES.value("qualify_cutoff", "retrieval-in-another-offset",
            args=q(q_report(retrieved="2024-01-04T19:00:00-05:00")))
# the bounds of a price bar
CASES.value("qualify_cutoff", "bar-starts-at-the-start-of-the-interval",
            args=q(q_report(observations=[q_bar(start="2024-01-01T00:00:00Z", end="2024-01-01T00:01:00Z")])))
CASES.value("qualify_cutoff", "bar-ends-at-the-end-of-the-interval",
            args=q(q_report(observations=[q_bar(start="2024-01-09T23:59:00Z", end="2024-01-10T00:00:00Z")]),
                   times=q_times(published=utc(2024, 1, 10))))
CASES.value("qualify_cutoff", "bar-ends-at-the-published-time",
            args=q(q_report(observations=[q_bar(end="2024-01-06T00:00:00Z", start="2024-01-05T23:00:00Z")])))
CASES.value("qualify_cutoff", "all-bars-are-judged",
            args=q(q_report(observations=[q_bar(), q_bar(start="2024-01-03T10:00:00Z", end="2024-01-03T10:01:00Z")])))
CASES.value("qualify_cutoff", "identity-observed-at-the-cutoff",
            args=q(q_report(as_of=RETRIEVED, listings_=[{"status_at": RETRIEVED}], actions=[{"effective_at": RETRIEVED}])))
CASES.value("qualify_cutoff", "identity-in-another-offset-at-the-cutoff",
            args=q(q_report(as_of="2024-01-05T05:00:00+05:00")))
# the bounds of a filing
CASES.value("qualify_cutoff", "filing-period-ends-on-the-last-day-of-the-interval",
            args=q(q_report(route=SEC, observations=[q_fact(period_end="2024-01-10")])))
CASES.value("qualify_cutoff", "filing-period-starts-on-the-first-day-of-the-interval",
            args=q(q_report(route=SEC, observations=[q_fact(period_start="2024-01-01", period_end="2024-01-02")])))
CASES.value("qualify_cutoff", "filing-filed-on-the-published-day",
            args=q(q_report(route=SEC, observations=[q_fact(filed_date="2024-01-06")]), times=q_times(published=utc(2024, 1, 6, 23, 59))))
CASES.value("qualify_cutoff", "filing-without-a-period-start", args=q(q_report(route=SEC, observations=[q_fact(period_start=None)])))
CASES.value("qualify_cutoff", "filing-end-day-is-the-local-date-of-the-interval-end",
            args=q(q_report(route=SEC, observations=[q_fact(period_end="2024-01-10")]),
                   times=q_times(measurement=(utc(2024, 1, 1), datetime(2024, 1, 10, 2, 0, tzinfo=timezone(timedelta(hours=5)))))))
CASES.value("qualify_cutoff", "filing-start-day-is-the-local-date-of-the-interval-start",
            args=q(q_report(route=SEC, observations=[q_fact(period_start="2024-01-01", period_end="2024-01-02")]),
                   times=q_times(measurement=(datetime(2024, 1, 1, 23, 0, tzinfo=timezone(timedelta(hours=-5))), utc(2024, 1, 10)))))
CASES.value("qualify_cutoff", "filing-filed-day-is-the-local-date-of-the-published-time",
            args=q(q_report(route=SEC, observations=[q_fact(filed_date="2024-01-06")]),
                   times=q_times(published=datetime(2024, 1, 6, 2, 0, tzinfo=timezone(timedelta(hours=5))))))
refuse("qualify_cutoff", "scope-incomplete", NOT_COMPLETE, 'report["completeness"]["complete"]', *q(q_report(complete=False)))
refuse("qualify_cutoff", "scope-incomplete-is-checked-first", NOT_COMPLETE, 'report["completeness"]["complete"]',
       *q(q_report(complete=False, retrieved="x"), q_times(measurement=None)))
refuse("qualify_cutoff", "completeness-flag-is-not-a-bool-but-falsy", NOT_COMPLETE, 'report["completeness"]["complete"]',
       *q({"completeness": {"complete": 0}, "data": q_report()["data"]}))
CASES.value("qualify_cutoff", "completeness-flag-truthy-non-bool", args=q({"completeness": {"complete": 1}, "data": q_report()["data"]}))
refuse("qualify_cutoff", "retrieval-without-a-zone", BAD_STAMP, 'timestamp(data["provenance"]["retrieved_at"])', *q(q_report(retrieved="2024-01-05")))
refuse("qualify_cutoff", "retrieval-before-availability", "market_retrieval_time_mismatch", RETRIEVAL_TIMES,
       *q(times=q_times(available=utc(2024, 1, 5, 0, 0, 1))))
refuse("qualify_cutoff", "retrieval-after-the-observation-time", "market_retrieval_time_mismatch", RETRIEVAL_TIMES,
       *q(observed=utc(2024, 1, 4, 23, 59, 59)))
refuse("qualify_cutoff", "recorded-retrieval-differs", "market_retrieval_time_mismatch", RETRIEVAL_TIMES,
       *q(times=q_times(retrieved=utc(2024, 1, 5, 0, 0, 1))))
refuse("qualify_cutoff", "recorded-retrieval-differs-by-the-offset", "market_retrieval_time_mismatch", RETRIEVAL_TIMES,
       *q(times=q_times(retrieved=datetime(2024, 1, 5, 0, 0, tzinfo=timezone(timedelta(hours=5))))))
refuse("qualify_cutoff", "retrieval-is-checked-before-the-measurement", "market_retrieval_time_mismatch", RETRIEVAL_TIMES,
       *q(times=q_times(available=utc(2024, 1, 6), measurement=None)))
refuse("qualify_cutoff", "measurement-missing", "market_measurement_interval_required", MEASURED_REQUIRED, *q(times=q_times(measurement=None)))
refuse("qualify_cutoff", "measurement-start-missing", "market_measurement_interval_required", MEASURED_REQUIRED,
       *q(times=q_times(measurement=(None, utc(2024, 1, 10)))))
refuse("qualify_cutoff", "measurement-end-missing", "market_measurement_interval_required", MEASURED_REQUIRED,
       *q(times=q_times(measurement=(utc(2024, 1, 1), None))))
refuse("qualify_cutoff", "measurement-both-missing", "market_measurement_interval_required", MEASURED_REQUIRED,
       *q(times=q_times(measurement=(None, None))))
CASES.value("qualify_cutoff", "measurement-empty-passes-the-presence-check-without-observations", args=q(times=q_times(measurement=())))
CASES.refusal("qualify_cutoff", "measurement-empty-fails-when-a-bar-needs-it", args=q(q_report(observations=[q_bar()]), q_times(measurement=())),
              raises="builtins.IndexError", message="tuple index out of range", guard=BARS_INSIDE)
CASES.refusal("qualify_cutoff", "times-without-the-availability", args=q(times=without(q_times(), "available")), raises="builtins.KeyError",
              message="'available'", guard='times["available"]')
CASES.refusal("qualify_cutoff", "times-without-the-recorded-retrieval", args=q(times=without(q_times(), "retrieved")), raises="builtins.KeyError",
              message="'retrieved'", guard='times["retrieved"] is None')
CASES.refusal("qualify_cutoff", "times-without-the-measurement", args=q(times=without(q_times(), "measurement")), raises="builtins.KeyError",
              message="'measurement'", guard='times["measurement"]')
CASES.refusal("qualify_cutoff", "naive-availability-time", args=q(times=q_times(available=datetime(2024, 1, 4))), raises="builtins.TypeError",
              message="can't compare offset-naive and offset-aware datetimes", guard=RETRIEVAL_TIMES)
CASES.refusal("qualify_cutoff", "report-without-data", args=[{"completeness": {"complete": True}}, q_times(), CUTOFF, OBSERVED],
              raises="builtins.KeyError", message="'data'", guard=('report["data"]', 3))
CASES.refusal("qualify_cutoff", "report-without-completeness", args=[{}, q_times(), CUTOFF, OBSERVED],
              raises="builtins.KeyError", message="'completeness'", guard='report["completeness"]["complete"]')
OUTSIDE_BAR = "market_bar_outside_qualified_interval"
refuse("qualify_cutoff", "bar-starts-before-the-interval", OUTSIDE_BAR, BARS_INSIDE,
       *q(q_report(observations=[q_bar(start="2023-12-31T23:59:59Z", end="2024-01-02T00:00:00Z")])))
refuse("qualify_cutoff", "bar-ends-after-the-interval", OUTSIDE_BAR, BARS_INSIDE,
       *q(q_report(observations=[q_bar(start="2024-01-09T00:00:00Z", end="2024-01-10T00:00:01Z")]), times=q_times(published=utc(2024, 1, 11))))
refuse("qualify_cutoff", "bar-is-empty", OUTSIDE_BAR, BARS_INSIDE, *q(q_report(observations=[q_bar(end="2024-01-02T10:00:00Z")])))
refuse("qualify_cutoff", "bar-is-reversed", OUTSIDE_BAR, BARS_INSIDE, *q(q_report(observations=[q_bar(end="2024-01-02T09:00:00Z")])))
refuse("qualify_cutoff", "bar-ends-after-publication", OUTSIDE_BAR, BARS_INSIDE,
       *q(q_report(observations=[q_bar(start="2024-01-05T23:00:00Z", end="2024-01-06T00:00:01Z")])))
refuse("qualify_cutoff", "one-bar-of-two-is-outside", OUTSIDE_BAR, BARS_INSIDE,
       *q(q_report(observations=[q_bar(), q_bar(start="2023-12-30T00:00:00Z", end="2023-12-30T00:01:00Z")])))
refuse("qualify_cutoff", "bar-without-an-end-time", BAD_STAMP, ('timestamp(item["end"])', 2),
       *q(q_report(observations=[{"start": "2024-01-02T10:00:00Z", "end": "2024-01-02T10:01:00"}])))
CASES.refusal("qualify_cutoff", "bars-without-a-published-time", args=q(q_report(observations=[q_bar()]), without(q_times(), "published")),
              raises="builtins.KeyError", message="'published'", guard=('times["published"]', 1))
FUTURE = "market_future_identity_or_adjustment"
refuse("qualify_cutoff", "universe-observed-after-the-cutoff", FUTURE, IDENTITY_BEFORE, *q(q_report(as_of="2024-01-05T00:00:01Z")))
refuse("qualify_cutoff", "listing-status-after-the-cutoff", FUTURE, IDENTITY_BEFORE,
       *q(q_report(listings_=[{"status_at": "2024-01-05T00:00:01Z"}])))
refuse("qualify_cutoff", "second-listing-status-after-the-cutoff", FUTURE, IDENTITY_BEFORE,
       *q(q_report(listings_=[{"status_at": T0}, {"status_at": "2024-01-05T00:00:01Z"}])))
refuse("qualify_cutoff", "action-effective-after-the-cutoff", FUTURE, IDENTITY_BEFORE,
       *q(q_report(actions=[{"effective_at": "2024-01-05T00:00:01Z"}])))
refuse("qualify_cutoff", "second-action-effective-after-the-cutoff", FUTURE, IDENTITY_BEFORE,
       *q(q_report(actions=[{"effective_at": T0}, {"effective_at": "2024-01-05T00:00:01Z"}])))
refuse("qualify_cutoff", "cutoff-is-compared-after-conversion-to-utc", FUTURE, IDENTITY_BEFORE,
       *q(q_report(as_of="2024-01-05T00:00:01+00:00")))
refuse("qualify_cutoff", "bars-are-checked-before-the-identity", OUTSIDE_BAR, BARS_INSIDE,
       *q(q_report(observations=[q_bar(end="2024-01-02T09:00:00Z")], as_of="2025-01-01T00:00:00Z")))
refuse("qualify_cutoff", "identity-without-a-zone", BAD_STAMP, 'timestamp(data["provenance"]["universe"]["as_of"])',
       *q(q_report(as_of="2024-01-01")))
refuse("qualify_cutoff", "listing-without-a-status-time", BAD_STAMP, ('timestamp(item["status_at"])', 2),
       *q(q_report(listings_=[{"status_at": "x"}])))
refuse("qualify_cutoff", "action-without-an-effective-time", BAD_STAMP, 'timestamp(item["effective_at"])',
       *q(q_report(actions=[{"effective_at": "x"}])))
OUTSIDE_FILING = "market_filing_outside_qualified_interval"
refuse("qualify_cutoff", "filing-period-ends-after-the-interval", OUTSIDE_FILING, FILINGS_INSIDE,
       *q(q_report(route=SEC, observations=[q_fact(period_end="2024-01-11")])))
refuse("qualify_cutoff", "filing-period-starts-before-the-interval", OUTSIDE_FILING, FILINGS_INSIDE,
       *q(q_report(route=SEC, observations=[q_fact(period_start="2023-12-31", period_end="2024-01-02")])))
refuse("qualify_cutoff", "filing-filed-after-the-published-day", OUTSIDE_FILING, FILINGS_INSIDE,
       *q(q_report(route=SEC, observations=[q_fact(filed_date="2024-01-07")])))
refuse("qualify_cutoff", "one-filing-of-two-is-outside", OUTSIDE_FILING, FILINGS_INSIDE,
       *q(q_report(route=SEC, observations=[q_fact(), q_fact(filed_date="2024-02-01")])))
refuse("qualify_cutoff", "other-route-filing-outside", OUTSIDE_FILING, FILINGS_INSIDE,
       *q(q_report(route="other", observations=[q_fact(filed_date="2024-02-01")])))
refuse("qualify_cutoff", "filing-end-day-after-the-local-date-of-the-interval-end", OUTSIDE_FILING, FILINGS_INSIDE,
       *q(q_report(route=SEC, observations=[q_fact(period_end="2024-01-10")]),
          q_times(measurement=(utc(2024, 1, 1), datetime(2024, 1, 9, 23, 0, tzinfo=timezone(timedelta(hours=-5)))))))
CASES.refusal("qualify_cutoff", "filing-period-end-not-a-day-is-a-value-error", args=q(q_report(route=SEC, observations=[q_fact(period_end="x")])),
              raises="builtins.ValueError", message="Invalid isoformat string: 'x'",
              guard='date.fromisoformat(item["period_end"])')
CASES.refusal("qualify_cutoff", "filing-period-start-not-a-day", args=q(q_report(route=SEC, observations=[q_fact(period_start="y")])),
              raises="builtins.ValueError", message="Invalid isoformat string: 'y'", guard='date.fromisoformat(item["period_start"])')
CASES.refusal("qualify_cutoff", "filing-filed-date-not-a-day", args=q(q_report(route=SEC, observations=[q_fact(filed_date="z")])),
              raises="builtins.ValueError", message="Invalid isoformat string: 'z'", guard='date.fromisoformat(item["filed_date"])')
CASES.refusal("qualify_cutoff", "filing-without-a-published-time", args=q(q_report(route=SEC, observations=[q_fact()]), without(q_times(), "published")),
              raises="builtins.KeyError", message="'published'", guard='times["published"].date()')

# ----------------------------------------------------------------------------- inspect_market
# A selected record reads the original artifacts through the usage gate. What a call can show without any read:
# the profile is not selected, the profile is not the supported one, the configuration cannot be searched, or the record
# claims no retrieval use. Everything that would read the workspace or the host state is declared below.
NOT_SELECTED = 'require(profile_for(record) is not None, "market_profile_not_selected")'
SELECTED = {"id": "s", "kind": "market_evidence"}
CASES.value("inspect_market", "record-without-a-profile", args=[ROOT, HOST, {}])
CASES.value("inspect_market", "record-with-an-id-and-no-profile", args=[ROOT, HOST, {"id": "s"}])
CASES.value("inspect_market", "record-id-of-any-type-is-reported", args=[ROOT, HOST, {"id": 5}])
CASES.value("inspect_market", "profile-other", args=[ROOT, HOST, {"id": "s", "metadata": {"market_profile": "other"}}])
CASES.value("inspect_market", "profile-none-in-metadata", args=[ROOT, HOST, {"id": "s", "metadata": {"market_profile": None}}])
CASES.value("inspect_market", "configuration-is-none", args=[ROOT, None, dict(SELECTED)])
CASES.value("inspect_market", "configuration-is-a-number", args=[ROOT, 5, dict(SELECTED)])
CASES.value("inspect_market", "retrieval-use-denied-by-the-record", args=[ROOT, HOST, {**SELECTED, "retrieval_eligible": False}])
CASES.value("inspect_market", "retrieval-use-claim-not-boolean", args=[ROOT, HOST, {**SELECTED, "retrieval_eligible": "yes"}])
CASES.value("inspect_market", "selected-by-metadata-profile-and-denied",
            args=[ROOT, HOST, {"id": "s", "metadata": {"market_profile": PROFILE}, "retrieval_eligible": False}])
# A configuration that holds the usage-state key but is not a mapping fails on attribute access before anything is read;
# that failure is reported as invalid evidence, whereas a record that is not a mapping fails the same way outside the try.
CASES.value("inspect_market", "configuration-naming-the-usage-state-is-a-list", args=[ROOT, ["evidence_usage"], dict(SELECTED)])
CASES.refusal("inspect_market", "record-is-a-list", args=[ROOT, HOST, []], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard='record.get("id")',
              beyond="effectful: once a record is selected the function goes on to read the workspace or the host state directory")
CASES.refusal("inspect_market", "record-is-none", args=[ROOT, HOST, None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard='record.get("id")',
              beyond="effectful: once a record is selected the function goes on to read the workspace or the host state directory")

# ----------------------------------------------------------------------------- normalized_issues
NO_REPORT = {"schema_version": "market-evidence-validation/v1", "profile": PROFILE, "source_id": "s", "valid": False,
             "reason": "market_profile_not_selected", "authority": "not_evaluated"}
CASES.value("normalized_issues", "no-profile-anywhere", args=[ROOT, HOST, {"id": "s"}, {}])
CASES.value("normalized_issues", "no-profile-with-no-root", args=[None, HOST, {"id": "s"}, {}])
CASES.value("normalized_issues", "normalized-market-evidence-none-selects-nothing", args=[ROOT, HOST, {"id": "s"}, {"market_evidence": None}])
CASES.value("normalized_issues", "unsupported-profile-in-the-record", args=[ROOT, HOST, {"metadata": {"market_profile": "x"}}, {}])
CASES.value("normalized_issues", "unsupported-profile-is-reported-before-the-root", args=[None, HOST, {"metadata": {"market_profile": "x"}}, {}])
CASES.value("normalized_issues", "unsupported-profile-in-the-normalized-record", args=[ROOT, HOST, {"id": "s"}, {"market_evidence": {"profile": "x"}}])
CASES.value("normalized_issues", "unsupported-normalized-value-not-a-dict", args=[ROOT, HOST, {"id": "s"}, {"market_evidence": "x"}])
CASES.value("normalized_issues", "selected-without-a-root", args=[None, HOST, {"id": "s", "kind": "market_evidence"}, {}])
CASES.value("normalized_issues", "selected-by-the-normalized-record-without-a-root",
            args=[None, HOST, {"id": "s"}, {"market_evidence": {"profile": PROFILE}}])
CASES.value("normalized_issues", "report-differs-from-the-normalized-record",
            args=[ROOT, HOST, {"id": "s"}, {"market_evidence": {"profile": PROFILE}}])
CASES.value("normalized_issues", "normalized-record-lacks-the-report-the-record-selects",
            args=[ROOT, None, {"id": "s", "kind": "market_evidence"}, {"market_evidence": {"profile": PROFILE, "valid": True}}])
CASES.value("normalized_issues", "invalid-report-equal-to-the-normalized-record-gives-its-reason",
            args=[ROOT, HOST, {"id": "s"}, {"market_evidence": NO_REPORT}])
CASES.value("normalized_issues", "invalid-report-of-a-record-with-no-id",
            args=[ROOT, HOST, {}, {"market_evidence": {**NO_REPORT, "source_id": None}}])
CASES.value("normalized_issues", "invalid-report-for-an-unsearchable-configuration",
            args=[ROOT, None, SELECTED, {"market_evidence": {**NO_REPORT, "reason": "invalid_market_evidence"}}])
CASES.value("normalized_issues", "invalid-report-for-a-denied-record-gives-its-reason",
            args=[ROOT, HOST, {**SELECTED, "retrieval_eligible": False},
                  {"market_evidence": {**NO_REPORT, "reason": "invalid_market_evidence"}}])
CASES.value("normalized_issues", "report-with-another-reason-differs",
            args=[ROOT, HOST, {"id": "s"}, {"market_evidence": {**NO_REPORT, "reason": "other"}}])
CASES.value("normalized_issues", "report-with-another-source-id-differs",
            args=[ROOT, HOST, {"id": "s"}, {"market_evidence": {**NO_REPORT, "source_id": "t"}}])
CASES.refusal("normalized_issues", "normalized-record-is-a-non-empty-list", args=[ROOT, HOST, {"id": "s"}, [1]], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard='normalized.get("market_evidence") is not None',
              beyond="effectful: a selected record goes on to inspect_market, which reads the workspace or the host state directory")
CASES.refusal("normalized_issues", "record-is-a-list", args=[ROOT, HOST, [], {}], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard='record.get("metadata")',
              beyond="effectful: a selected record goes on to inspect_market, which reads the workspace or the host state directory")

# ----------------------------------------------------------------------------- consumer_issues
CASES.value("consumer_issues", "nothing-market", args=[ROOT, HOST, {"id": "s"}, {}])
CASES.value("consumer_issues", "nothing-market-with-no-root", args=[None, HOST, {"id": "s"}, {}])
CASES.value("consumer_issues", "market-evidence-none", args=[ROOT, HOST, {"id": "s"}, {"market_evidence": None}])
CASES.value("consumer_issues", "unsupported-profile", args=[ROOT, HOST, {"metadata": {"market_profile": "x"}}, {}])
CASES.value("consumer_issues", "selected-without-a-root", args=[None, HOST, SELECTED, {}])
CASES.value("consumer_issues", "report-differs", args=[ROOT, HOST, {"id": "s"}, {"market_evidence": {"profile": PROFILE}}])
CASES.value("consumer_issues", "invalid-report-gives-its-reason", args=[ROOT, HOST, {"id": "s"}, {"market_evidence": NO_REPORT}])
CASES.value("consumer_issues", "invalid-report-is-reported-whatever-the-configuration",
            args=[ROOT, {}, {"id": "s"}, {"market_evidence": NO_REPORT}])

# ----------------------------------------------------------------------------- what no vector can execute
CASES.unreached('parse_constant=lambda _value: (_ for _ in ()).throw(EvidenceInvalid("invalid_market_decimal")))',
                "unreachable: the common parser has already refused every non-finite constant in the same bytes")
CASES.unreached('raise EvidenceInvalid("invalid_market_provider_json") from exc',
                "unreachable: the second parse reads bytes the common parser has just accepted with the same grammar, and its only "
                "other failure is an arithmetic error that this clause does not catch")
CASES.unreached("if files is None:", "effectful: a call returns from the usage gate only after reading the workspace or the host state directory")
CASES.unreached('return validate_closure(record["id"], files)',
                "effectful: reached only with the original files, which come from the artifact tree or the host store")
CASES.unreached(("rendered = scalar_bytes(report)", 1),
                "effectful: reached only with a valid report, which inspect_market can give only after reading the original artifacts")
CASES.unreached('structured = normalized.get("structured_view")',
                "effectful: reached only with a valid report, which inspect_market can give only after reading the original artifacts")
CASES.unreached('if not isinstance(structured, dict) or structured.get("content_hash") != "sha256:" + hashlib.sha256(rendered).hexdigest():',
                "effectful: reached only with a valid report, which inspect_market can give only after reading the original artifacts")
CASES.unreached(("return []", 2), "effectful: the closing return of normalized_issues follows a valid report, which needs the artifact read")
CASES.unreached(('usage = load_workspace_module(Path(__file__).resolve().parent, "_usage_gate")', 2),
                "effectful: reached only when normalized_issues reports no issue for a present market report, which needs a valid report")
CASES.unreached("if not usage.configured(config):", "effectful: configured reads the host state directory from the environment and follows a valid report")
CASES.unreached('return list(normalized["market_evidence"]["completeness"]["gaps"])',
                "effectful: reached only with a valid report, which inspect_market can give only after reading the original artifacts")

# gaps the validators report, one vector each where no other vector shows them
CASES.value("filing_observations", "listing-of-another-issuer-is-a-gap", args=filed(identities=[listing(issuer_id="other")]))
CASES.value("price_observations", "delay-unknown-is-a-gap", args=priced(delay="unknown"))
CASES.value("price_observations", "universe-observed-a-second-after-the-request-start-is-a-gap",
            args=priced(prov=provenance(universe={"as_of": "2024-01-02T00:00:01Z", "coverage": "complete", "listing_ids": ["lst"], "artifact": None})))
CASES.value("price_observations", "bar-ends-a-second-after-the-retrieval", args=priced(prov=provenance(retrieved_at=at(14, 30, 59))))
