"""Conformance cases for ``_strict_contract``: inputs and the intended outcome of each.

The stem holds the closed contracts for evidence policies, claim sets and independent reviews. It
reads nothing but its arguments and its sibling scripts, so every function has value vectors and
refusal vectors, and the sibling script that owns the dependency contracts is loaded and called as
the code does.

* ``text`` and ``identifier`` are the two text rules every field goes through.
* ``validate_shape``, the generic checker, is defined in ``_core_shapes`` and only passed on here;
  its vectors are in that stem's file, and the ledger below retires them here. A refusal the
  checker raises for one of this stem's readers names the reader's call of it as its guard.
* ``document`` is the one reader of every version: the tree bounds, the shape, the canonical bytes
  and the byte bound. ``policy_document``, ``claims_document`` and ``review_document`` add the
  rules a shape cannot state: safe paths, text that is not only white space, premises that exist,
  bindings between a review and its observation and snapshot.
* ``artifact_id``, ``validate_document_shape`` and ``schema_documents`` are the identifier and the
  shapes of the documents.
* ``dependency_contract`` returns the sibling script as a module, which has no encoding; every
  other function reaches it, and its refusals are the vectors of the readers.

The documents are built from literals and small pure helpers in this file. A value case names no
value; capture stores what the basis returns. A refusal case names the class reference and message
it expects and, as ``guard``, the expression or statement of the stem the exception comes from.
Comments say why an input was chosen.
"""

import hashlib
import json
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from tests._conformance_cases import Cases

CASES = Cases("_strict_contract")
INVALID = "_evidence_authority.EvidenceInvalid"
UTC = timezone.utc

# ----------------------------------------------------------------------------- constants
for name in ("POLICY_SCHEMA", "CLAIMS_SCHEMA", "REVIEW_SCHEMA", "RESULT_SCHEMA", "CLAIMS_SCHEMA_V2", "REVIEW_SCHEMA_V2",
             "RESULT_SCHEMA_V2", "POLICY_SCHEMA_V2", "REVIEW_SCHEMA_V3", "RESULT_SCHEMA_V3", "SELECTIVE_MODE", "MAX_BYTES",
             "MAX_CLAIMS", "CHECKS", "QUALIFICATIONS", "FIELDS"):
    CASES.constant(name)

# ----------------------------------------------------------------------------- shapes and reasons
# validate_shape is _core_shapes's now. A refusal it raises in document names document's call of it as the guard;
# one it raises for policy_document, claims_document or review_document names that reader's call of document.
DOC_SHAPE = ("validate_shape(value, _validation_shapes()[schema])", 1)
# The same check again once the document has been read back: it refuses what the first one would.
DOC_SHAPE_AGAIN = ("validate_shape(value, _validation_shapes()[schema])", 2)
# Each reader's own call of document, the first occurrence being its definition.
POLICY_READ = ("document(value, schema)", 2)
CLAIMS_READ = ("document(value, schema)", 3)
REVIEW_READ = ("document(value, schema)", 5)
ENUM_REASON = "strict_schema_enum_invalid"
MISSING_REASON = "strict_schema_field_missing"
UNKNOWN_REASON = "strict_schema_unknown_field"
STRING_REASON = "strict_schema_string_bound"
PATTERN_REASON = "strict_schema_pattern_invalid"
INTEGER_REASON = "strict_schema_integer_bound"
INVENTORY = {"schema_version": "evidence-review-producer-inventory/v1", "paths": ["scripts/a.py"]}
CHECK_NAMES = ("support", "source_suitability", "scope", "time", "units", "counterevidence")
POLICY = {"schema_version": "evidence-strict-policy/v1", "policy_id": "p", "revision": "r", "assurance": "host_enforced",
          "claims_path": "c.md", "instructions": {"a.md": "sha256:" + "1" * 64},
          "rubric": {"id": "r", "revision": "1", "criteria": dict.fromkeys(CHECK_NAMES, "x")},
          "human_review": False, "max_source_age_seconds": 100, "max_review_age_seconds": 100}


def changed(**changes):
    return {**POLICY, **changes}


def without(key):
    return {name: item for name, item in POLICY.items() if name != key}


# ----------------------------------------------------------------------------- text
TEXT_SHAPE = "isinstance(value, str)"
TEXT_LENGTH = "0 < len(value) <= maximum"
TEXT_BLANK = "bool(value.strip())"
TEXT_SURROGATE = "not any(0xD800 <= ord(char) <= 0xDFFF for char in value)"
TEXT = "strict_text_invalid"
UNICODE = "strict_unicode_invalid"
for slug, item in (("one-letter", "a"), ("sentence", "A supported claim."), ("with-leading-and-trailing-space", "  a  "),
                   ("with-crlf-inside", "a\r\nb"), ("with-lf-and-cr-inside", "a\nb\rc"), ("with-tab-inside", "a\tb"),
                   ("with-nul", "\x00"), ("with-del", "\x7f"), ("non-ascii", "café"), ("cjk", "日本語"),
                   ("astral", "\U0001f600"), ("zero-width-space-is-not-blank", "​"), ("byte-order-mark-is-not-blank", "﻿"),
                   ("highest-bmp-below-the-surrogates", "퟿"), ("lowest-bmp-above-the-surrogates", ""),
                   ("lowest-astral", "\U00010000"), ("highest-code-point", "\U0010ffff"), ("noncharacters", "￿￾"),
                   ("combining-marks", "é"), ("line-separator-with-a-letter", "a "),
                   ("at-the-default-maximum", "x" * 4096), 
                   ("letter-after-whitespace-of-every-kind", " \t\r\n\x0b\x0c\x1c\x1d\x1e\x1f\x85\xa0      　a")):
    CASES.value("text", slug, args=[item])
CASES.value("text", "keyword-argument", kwargs={"value": "a"})
CASES.value("text", "maximum-by-keyword", args=["abc"], kwargs={"maximum": 3})
CASES.value("text", "maximum-given-positionally", args=["abc", 3])
CASES.value("text", "at-a-maximum-of-one", args=["a"], kwargs={"maximum": 1})
CASES.value("text", "length-counts-code-points", args=["éé"], kwargs={"maximum": 2})
CASES.value("text", "length-counts-astral-characters-once", args=["\U0001f600\U0001f600"], kwargs={"maximum": 2})
CASES.value("text", "float-maximum", args=["ab"], kwargs={"maximum": 2.5})
CASES.value("text", "bool-maximum", args=["a"], kwargs={"maximum": True})
CASES.value("text", "huge-maximum", args=["a"], kwargs={"maximum": 10**30})
CASES.value("text", "maximum-is-not-read-for-the-blank-check-order", args=["a" * 10], kwargs={"maximum": 10})
for slug, item in (("none", None), ("int", 5), ("zero", 0), ("true", True), ("float", 1.5), ("bytes", b"abc"), ("bytearray", bytearray(b"a")),
                   ("list", ["a"]), ("tuple", ("a",)), ("dict", {"a": 1}), ("set", {"a"}), ("decimal", Decimal("1")),
                   ("path", Path("a")), ("datetime", datetime(2026, 1, 1, tzinfo=UTC))):
    CASES.refusal("text", f"not-text-{slug}", args=[item], raises=INVALID, message=TEXT, guard=TEXT_SHAPE)
CASES.refusal("text", "not-text-empty-list", args=[[]], raises=INVALID, message=TEXT, guard=TEXT_SHAPE, backstop=TEXT_LENGTH)
CASES.refusal("text", "empty", args=[""], raises=INVALID, message=TEXT, guard=TEXT_LENGTH, backstop=TEXT_BLANK)
CASES.refusal("text", "one-over-the-default-maximum", args=["x" * 4097], raises=INVALID, message=TEXT, guard=TEXT_LENGTH)
CASES.refusal("text", "one-over-a-maximum", args=["abcd"], kwargs={"maximum": 3}, raises=INVALID, message=TEXT, guard=TEXT_LENGTH)
CASES.refusal("text", "one-over-a-maximum-of-one", args=["ab"], kwargs={"maximum": 1}, raises=INVALID, message=TEXT, guard=TEXT_LENGTH)
CASES.refusal("text", "any-text-over-a-maximum-of-zero", args=["a"], kwargs={"maximum": 0}, raises=INVALID, message=TEXT, guard=TEXT_LENGTH)
CASES.refusal("text", "negative-maximum", args=["a"], kwargs={"maximum": -1}, raises=INVALID, message=TEXT, guard=TEXT_LENGTH)
CASES.refusal("text", "float-maximum-below-the-length", args=["ab"], kwargs={"maximum": 1.5}, raises=INVALID, message=TEXT, guard=TEXT_LENGTH)
CASES.refusal("text", "nan-maximum", args=["a"], kwargs={"maximum": float("nan")}, raises=INVALID, message=TEXT, guard=TEXT_LENGTH)
CASES.refusal("text", "maximum-is-text", args=["a"], kwargs={"maximum": "5"}, raises="builtins.TypeError",
              message="'<=' not supported between instances of 'int' and 'str'", guard=TEXT_LENGTH)
CASES.refusal("text", "maximum-is-none", args=["a"], kwargs={"maximum": None}, raises="builtins.TypeError",
              message="'<=' not supported between instances of 'int' and 'NoneType'", guard=TEXT_LENGTH)
# Text that is only white space, by the rule of ``str.strip``: it is long enough, but there is nothing in it.
for slug, item in (("space", " "), ("spaces", " " * 4096), ("tab", "\t"), ("lf", "\n"), ("cr", "\r"), ("crlf", "\r\n"), ("vertical-tab", "\x0b"),
                   ("form-feed", "\x0c"), ("file-separator", "\x1c"), ("group-separator", "\x1d"), ("record-separator", "\x1e"),
                   ("unit-separator", "\x1f"), ("next-line", "\x85"), ("no-break-space", "\xa0"), ("ogham-space", " "),
                   ("en-quad", " "), ("line-separator", " "), ("paragraph-separator", " "),
                   ("narrow-no-break-space", " "), ("medium-mathematical-space", " "), ("ideographic-space", "　"),
                   ("mixed", " \t\r\n　"), ("every-kind", " \t\r\n\x0b\x0c\x1c\x1d\x1e\x1f\x85\xa0      　")):
    CASES.refusal("text", f"blank-{slug}", args=[item], raises=INVALID, message=TEXT, guard=TEXT_BLANK)
CASES.refusal("text", "blank-and-over-a-maximum", args=["   "], kwargs={"maximum": 2}, raises=INVALID, message=TEXT, guard=TEXT_LENGTH,
              backstop=TEXT_BLANK)
# A lone surrogate is refused by its own rule, whatever else is in the text, and at the edges of the range.
for slug, item in (("high-alone", "\ud800"), ("low-alone", "\udfff"), ("middle", "\udbff"), ("after-text", "a\ud800"), ("before-text", "\udc00a"),
                   ("inside-text", "café \ud83d tail"), ("low-then-high", "\ude00\ud83d"), ("last-of-many", "x" * 4095 + "\udfff"),
                   ("with-a-newline", "a\n\ud800")):
    CASES.refusal("text", f"surrogate-{slug}", args=[item], raises=INVALID, message=UNICODE, guard=TEXT_SURROGATE)
CASES.refusal("text", "surrogate-inside-white-space-only-is-not-blank-text", args=["\ud800  "], raises=INVALID, message=UNICODE,
              guard=TEXT_SURROGATE)

# ----------------------------------------------------------------------------- identifier
IDENTITY = "strict_identity_invalid"
IDENT_LENGTH = ("0 < len(value) <= maximum")
IDENT_PATTERN = 're.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value) is not None'
for slug, item in (("one-letter", "a"), ("one-digit", "0"), ("upper-and-lower", "AbC"), ("digit-first", "7up"), ("with-dots", "a.b.c"),
                   ("with-underscore", "a_b"), ("with-dashes", "a-b-c"), ("every-allowed-punctuation", "a._-"), ("ends-in-punctuation", "a..."),
                   ("at-the-maximum", "a" * 128), ("at-the-maximum-with-punctuation", "A" + "._-" * 42 + "z"), ("one-under-the-maximum", "a" * 127),
                   ("version-like", "v1.2.3-rc.1"), ("sha-like-text", "sha256-abc"), ("all-digits", "20260102")):
    CASES.value("identifier", slug, args=[item])
CASES.value("identifier", "keyword-argument", kwargs={"value": "claim-1"})
for slug, item in (("one-over-the-maximum", "a" * 129),):
    CASES.refusal("identifier", f"length-{slug}", args=[item], raises=INVALID, message=TEXT, guard=TEXT_LENGTH)
CASES.refusal("identifier", "length-empty", args=[""], raises=INVALID, message=TEXT, guard=TEXT_LENGTH, backstop=TEXT_BLANK)
for slug, item in (("none", None), ("int", 5), ("true", True), ("bytes", b"abc"), ("list", ["a"]), ("tuple", ("a",)), ("dict", {"a": 1}),
                   ("float", 1.5), ("decimal", Decimal("1")), ("path", Path("a"))):
    CASES.refusal("identifier", f"not-text-{slug}", args=[item], raises=INVALID, message=TEXT, guard=TEXT_SHAPE)
for slug, item in (("space", " "), ("tab", "\t"), ("crlf", "\r\n"), ("ideographic-space", "　"), ("spaces", " " * 128)):
    CASES.refusal("identifier", f"blank-{slug}", args=[item], raises=INVALID, message=TEXT, guard=TEXT_BLANK)
for slug, item in (("high", "\ud800"), ("after-letters", "ab\udfff"), ("before-letters", "\ud800ab")):
    CASES.refusal("identifier", f"surrogate-{slug}", args=[item], raises=INVALID, message=UNICODE, guard=TEXT_SURROGATE)
# Text of a good length that is not an identifier. A trailing line feed is not refused by the text rule: only the pattern sees it.
for slug, item in (("leading-dot", ".a"), ("leading-dash", "-a"), ("leading-underscore", "_a"), ("single-dot", "."), ("single-dash", "-"),
                   ("embedded-space", "a b"), ("leading-space", " a"), ("trailing-space", "a "), ("trailing-lf", "a\n"), ("trailing-cr", "a\r"),
                   ("trailing-crlf", "a\r\n"), ("embedded-lf", "a\nb"), ("embedded-tab", "a\tb"), ("embedded-nul", "a\x00b"),
                   ("slash", "a/b"), ("colon", "a:b"), ("at-sign", "a@b"), ("plus", "a+b"), ("backslash", "a\\b"), ("quote", 'a"b'),
                   ("non-ascii", "café"), ("non-ascii-first", "éa"), ("cjk", "日本"), ("astral", "a\U0001f600"),
                   ("fullwidth", "ａ"), ("arabic-indic-digit", "٢"), ("zero-width-space", "a​b"), ("no-break-space", "a b"),
                   ("del", "a\x7fb"), ("at-the-maximum-with-a-bad-character", "a" * 127 + "/"), ("whitespace-then-letters", " \t a")):
    CASES.refusal("identifier", f"pattern-{slug}", args=[item], raises=INVALID, message=IDENTITY, guard=IDENT_PATTERN)

# ----------------------------------------------------------------------------- artifact_id
ID_CALL = 'content_id(value["schema_version"], value)'
ART_VERSION = ('value["schema_version"]', 2)
CASES.value("artifact_id", "policy", args=[{"schema_version": "evidence-strict-policy/v1", "policy_id": "p"}])
CASES.value("artifact_id", "only-the-version", args=[{"schema_version": "evidence-strict-claims/v1"}])
CASES.value("artifact_id", "empty-version", args=[{"schema_version": ""}])
CASES.value("artifact_id", "key-order-does-not-change-it", args=[{"schema_version": "x", "a": 1, "b": 2}])
CASES.value("artifact_id", "key-order-does-not-change-it-reversed", args=[{"b": 2, "a": 1, "schema_version": "x"}])
CASES.value("artifact_id", "version-names-the-domain-a", args=[{"schema_version": "domain-a", "k": 1}])
CASES.value("artifact_id", "version-names-the-domain-b", args=[{"schema_version": "domain-b", "k": 1}])
CASES.value("artifact_id", "non-ascii-version", args=[{"schema_version": "café/日本/\U0001f600"}])
CASES.value("artifact_id", "version-with-line-endings", args=[{"schema_version": "a\r\nb\nc\r"}])
CASES.value("artifact_id", "version-with-a-nul", args=[{"schema_version": "a\x00"}])
CASES.value("artifact_id", "nested-document", args=[{"schema_version": "x", "list": [1, {"b": [None, True, 1.5]}], "text": "café\r\n"}])
CASES.value("artifact_id", "keyword-argument", kwargs={"value": {"schema_version": "x"}})
CASES.refusal("artifact_id", "no-version", args=[{"a": 1}], raises="builtins.KeyError", message="'schema_version'", guard=ART_VERSION)
CASES.refusal("artifact_id", "empty-dict", args=[{}], raises="builtins.KeyError", message="'schema_version'", guard=ART_VERSION)
CASES.refusal("artifact_id", "value-is-none", args=[None], raises="builtins.TypeError", message="'NoneType' object is not subscriptable",
              guard=ART_VERSION)
CASES.refusal("artifact_id", "value-is-a-list", args=[[1]], raises="builtins.TypeError",
              message="list indices must be integers or slices, not str", guard=ART_VERSION)
CASES.refusal("artifact_id", "value-is-text", args=["schema_version"], raises="builtins.TypeError",
              message="string indices must be integers, not 'str'", guard=ART_VERSION)
CASES.refusal("artifact_id", "version-is-none", args=[{"schema_version": None}], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'encode'", guard=ID_CALL)
CASES.refusal("artifact_id", "version-is-an-int", args=[{"schema_version": 1}], raises="builtins.AttributeError",
              message="'int' object has no attribute 'encode'", guard=ID_CALL)
CASES.refusal("artifact_id", "version-is-bytes", args=[{"schema_version": b"x"}], raises="builtins.AttributeError",
              message="'bytes' object has no attribute 'encode'", guard=ID_CALL)
CASES.refusal("artifact_id", "version-is-a-lone-surrogate", args=[{"schema_version": "\ud800"}], raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\ud800' in position 0: surrogates not allowed", guard=ID_CALL)
CASES.refusal("artifact_id", "document-holds-nan", args=[{"schema_version": "x", "a": float("nan")}], raises="builtins.ValueError",
              message="Out of range float values are not JSON compliant: nan", guard=ID_CALL)
CASES.refusal("artifact_id", "document-holds-a-set", args=[{"schema_version": "x", "a": {1}}], raises="builtins.TypeError",
              message="Object of type set is not JSON serializable", guard=ID_CALL)
CASES.refusal("artifact_id", "document-holds-a-lone-surrogate", args=[{"schema_version": "x", "a": "\ud800"}],
              raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\ud800' in position 6: surrogates not allowed", guard=ID_CALL)
CASES.refusal("artifact_id", "document-holds-keys-of-two-kinds", args=[{"schema_version": "x", 1: "a"}], raises="builtins.TypeError",
              message="'<' not supported between instances of 'int' and 'str'", guard=ID_CALL)

# ----------------------------------------------------------------------------- validate_document_shape
DOC_VERSION = ('value["schema_version"]', 3)
SHAPE_CALL = "validate_shape(value, shapes[version] if version in shapes else schema_documents()[version])"
SCHEMA_LOOKUP = "schema_documents()[version]"
PRODUCER = {"schema_version": "evidence-review-producer/v1", "manifest_id": "sha256:" + "a" * 64}
CASES.value("validate_document_shape", "policy-from-the-legacy-set", args=[POLICY])
CASES.value("validate_document_shape", "policy-with-the-largest-bounds", args=[changed(max_source_age_seconds=31536000, policy_id="a" * 128)])
CASES.value("validate_document_shape", "producer-from-the-complete-set", args=[PRODUCER])
CASES.value("validate_document_shape", "inventory-from-the-complete-set-through-the-sibling-contract", args=[INVENTORY])
CASES.value("validate_document_shape", "keyword-argument", kwargs={"value": POLICY})
CASES.refusal("validate_document_shape", "policy-lacks-a-field", args=[without("revision")], raises=INVALID, message=MISSING_REASON,
              guard=SHAPE_CALL)
CASES.refusal("validate_document_shape", "policy-has-an-extra-field", args=[changed(extra=1)], raises=INVALID, message=UNKNOWN_REASON, guard=SHAPE_CALL)
CASES.refusal("validate_document_shape", "policy-has-a-bad-identifier", args=[changed(policy_id="a\n")], raises=INVALID, message=PATTERN_REASON,
              guard=SHAPE_CALL)
CASES.refusal("validate_document_shape", "policy-age-over-the-bound", args=[changed(max_source_age_seconds=31536001)], raises=INVALID,
              message=INTEGER_REASON, guard=SHAPE_CALL)
CASES.refusal("validate_document_shape", "policy-assurance-unknown", args=[changed(assurance="x")], raises=INVALID, message=ENUM_REASON, guard=SHAPE_CALL)
CASES.refusal("validate_document_shape", "producer-digest-short", args=[{**PRODUCER, "manifest_id": "sha256:" + "a" * 63}], raises=INVALID,
              message=STRING_REASON, guard=SHAPE_CALL)
CASES.refusal("validate_document_shape", "producer-extra-field", args=[{**PRODUCER, "extra": 1}], raises=INVALID, message=UNKNOWN_REASON,
              guard=SHAPE_CALL)
CASES.refusal("validate_document_shape", "inventory-unsorted-paths", args=[{**INVENTORY, "paths": ["b", "a"]}], raises="builtins.ValueError",
              message="review_dependency_members_invalid", guard=SHAPE_CALL)
CASES.refusal("validate_document_shape", "inventory-empty-paths", args=[{**INVENTORY, "paths": []}], raises="builtins.ValueError",
              message="review_dependency_contract_invalid", guard=SHAPE_CALL)
CASES.refusal("validate_document_shape", "unknown-version", args=[{"schema_version": "nope/v1"}], raises="builtins.KeyError",
              message="'nope/v1'", guard=SCHEMA_LOOKUP)
CASES.refusal("validate_document_shape", "version-differs-in-case", args=[{**PRODUCER, "schema_version": "Evidence-Review-Producer/v1"}],
              raises="builtins.KeyError", message="'Evidence-Review-Producer/v1'", guard=SCHEMA_LOOKUP)
CASES.refusal("validate_document_shape", "version-is-none", args=[{"schema_version": None}], raises="builtins.KeyError", message="None",
              guard=SCHEMA_LOOKUP)
CASES.refusal("validate_document_shape", "version-is-an-int", args=[{"schema_version": 1}], raises="builtins.KeyError", message="1",
              guard=SCHEMA_LOOKUP)
CASES.refusal("validate_document_shape", "version-is-a-list", args=[{"schema_version": ["x"]}], raises="builtins.TypeError",
              message="cannot use 'list' as a dict key (unhashable type: 'list')", guard=SHAPE_CALL)
CASES.refusal("validate_document_shape", "no-version", args=[{"a": 1}], raises="builtins.KeyError", message="'schema_version'", guard=DOC_VERSION)
CASES.refusal("validate_document_shape", "value-is-none", args=[None], raises="builtins.TypeError", message="'NoneType' object is not subscriptable",
              guard=DOC_VERSION)
CASES.refusal("validate_document_shape", "value-is-a-list", args=[[1]], raises="builtins.TypeError",
              message="list indices must be integers or slices, not str", guard=DOC_VERSION)

# ----------------------------------------------------------------------------- schema_documents
CASES.value("schema_documents", "complete-set", args=[])


# ============================================================================= documents
# The four document readers (``document``, ``policy_document``, ``claims_document``,
# ``review_document``) read no file: they check a value already in memory. The documents
# below are built from literals and a few pure helpers, so that every input is a plain value.
H = "sha256:" + "1" * 64
STAMP = "2026-01-01T00:00:00Z"
POLICY_V1_ID = "evidence-strict-policy/v1"
POLICY_V2_ID = "evidence-strict-policy/v2"
CLAIMS_V1_ID = "evidence-strict-claims/v1"
CLAIMS_V2_ID = "evidence-strict-claims/v2"
REVIEW_V1_ID = "evidence-strict-review/v1"
REVIEW_V2_ID = "evidence-strict-review/v2"
REVIEW_V3_ID = "evidence-strict-review/v3"
MATERIAL_ID = "research-dependency-review-material/v1"
BASIS_ID = "evidence-review-dependency-basis/v1"
MAX_BYTES = 1_048_576
POLICY_V2 = {**POLICY, "schema_version": POLICY_V2_ID, "review_basis_mode": "claim_dependencies_v1"}
QUESTION = {"slug": "q1", "original_id": "o1", "question": "Q?"}
AUTHENTICATION = {"schema_version": "evidence-authentication/v1", "scheme": "hmac-sha256", "principal": "g",
                  "key_id": "k", "role": "generator", "policy_id": "t", "policy_revision": "1", "issued_at": STAMP,
                  "expires_at": STAMP, "signature": "0" * 64}


def canon(value):
    """The bytes the stem measures: sorted keys, no spaces, a final line feed."""
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def cid(domain, value):
    return "sha256:" + hashlib.sha256(domain.encode("utf-8") + b"\x00" + canon(value)).hexdigest()


def empty():
    return {"t": "mapping", "v": []}


def put(document, *steps):
    """A copy of ``document`` with the value at the path ``steps[:-1]`` replaced by ``steps[-1]``."""
    result = deepcopy(document)
    target = result
    for step in steps[:-2]:
        target = target[step]
    target[steps[-2]] = steps[-1]
    return result


def drop(document, *steps):
    result = deepcopy(document)
    target = result
    for step in steps[:-1]:
        target = target[step]
    del target[steps[-1]]
    return result


def make_claim(v2=False, **changes):
    claim = {"id": "c1", "question_slug": "q1", "qualification": "supported", "text": "t", "scope": "s",
             "time": "p", "units": "u", "evidence": [], "premises": [], "derivation": None, "limitations": []}
    if v2:
        claim["calculations"] = []
    return {**claim, **changes}


def make_evidence(**changes):
    return {"source_id": "s", "record_sha256": H, "observed_at": STAMP, "capture": "primary", "quote": "q",
            "location_hint": None, "anchor": None, **changes}


def make_anchored(**changes):
    return {**make_evidence(quote=None), "anchor": {"pointer": "/a", "expected": "1"}, **changes}


def make_calculation(**changes):
    return {"result_id": H, "pointer": "/graphs/g/outputs/o", "expected": "1", "form": "value", "unit": "m", "rounded": False, **changes}


def make_claims(*claims, v2=False, questions=None):
    return {"schema_version": CLAIMS_V2_ID if v2 else CLAIMS_V1_ID,
            "questions": [dict(QUESTION)] if questions is None else questions,
            "claims": list(claims) if claims else [make_claim(v2)]}


def make_review(version=1):
    """A complete version-1 or version-2 review of the claim ``c1``."""
    v2 = version == 2
    snapshot = {"policy": deepcopy(POLICY), "claim": make_claim(v2), "question": dict(QUESTION), "metadata": {}, "premises": [],
                "source_revisions": {}}
    if v2:
        snapshot["computation"] = None
    return {"schema_version": REVIEW_V2_ID if v2 else REVIEW_V1_ID, "basis_id": H, "claim_id": "c1",
            "generator": {"payload": {"schema_version": "evidence-strict-authorship/v1", "basis_id": H, "claim_id": "c1"},
                          "authentication": dict(AUTHENTICATION)},
            "verdicts": dict.fromkeys(CHECK_NAMES, "pass"), "rationale": "ok", "reviewed_at": STAMP,
            "observation": {"basis_id": H, "claim_id": "c1", "producer_id": H, "reasons": []}, "snapshot": snapshot}


def make_material():
    """A complete, closed review material: one claim, one question, no sources."""
    return {
        "claim_id": "claim",
        "claim_schema_version": "evidence-strict-claims/v2",
        "claims": [
            {
                "calculations": [],
                "derivation": None,
                "evidence": [],
                "id": "claim",
                "limitations": [],
                "premises": [],
                "qualification": "supported",
                "question_slug": "question",
                "scope": "Sample",
                "text": "Sample",
                "time": "Sample",
                "units": "Sample",
            },
        ],
        "dependency_basis_id": H,
        "global_material": {
            "dependency_id": H,
            "material": {
                "global_dependencies": [
                    {
                        "coordinate": "claims",
                        "kind": "claims_inventory",
                        "value": {
                            "ids": [],
                            "schema_version": "evidence-strict-claims/v2",
                        },
                    },
                    {
                        "coordinate": "coverage",
                        "kind": "effective_coverage",
                        "value": empty(),
                    },
                    {
                        "coordinate": "policy",
                        "kind": "effective_policy",
                        "value": empty(),
                    },
                    {
                        "coordinate": "requirements",
                        "kind": "effective_requirements",
                        "value": empty(),
                    },
                    {
                        "coordinate": "s",
                        "kind": "instruction_bytes",
                        "value": {
                            "path": "s",
                            "sha256": H,
                        },
                    },
                    {
                        "coordinate": "producer",
                        "kind": "producer",
                        "value": {
                            "manifest_id": H,
                            "schema_version": "evidence-review-producer/v1",
                        },
                    },
                    {
                        "coordinate": "qualification",
                        "kind": "qualification",
                        "value": {
                            "execution_profile_sha256": H,
                            "public_profile": {
                                "execution_profile": empty(),
                                "run_policy": empty(),
                            },
                            "run_policy_sha256": H,
                        },
                    },
                    {
                        "coordinate": "questions",
                        "kind": "questions_inventory",
                        "value": {
                            "ids": ["s"],
                        },
                    },
                    {
                        "coordinate": "s",
                        "kind": "source_bytes",
                        "value": {
                            "path": "s",
                            "sha256": H,
                        },
                    },
                    {
                        "coordinate": "sources",
                        "kind": "source_inventory",
                        "value": {
                            "sources": [
                                {
                                    "ancestor_revision_ids": [],
                                    "normalized_path": "s",
                                    "provenance_paths": [],
                                    "raw_paths": [],
                                    "source_id": "s",
                                    "source_revision": H,
                                },
                            ],
                        },
                    },
                    {
                        "coordinate": "s",
                        "kind": "workspace_material",
                        "value": {
                            "path": "s",
                            "sha256": H,
                        },
                    },
                ],
                "worker_semantics": {
                    "completeness": {
                        "complete": True,
                        "limitations": [],
                        "missing": [],
                        "omitted": [],
                        "scope_qualifiers": {
                            "computation_configured": True,
                            "global_dependency_coordinates": [],
                            "role_names": [],
                        },
                        "truncated": False,
                    },
                    "computation": None,
                    "coverage": empty(),
                    "instructions": [
                        {
                            "path": "s",
                            "sha256": H,
                            "text": "s",
                        },
                    ],
                    "policy": empty(),
                    "producer": {
                        "identity": {
                            "manifest_id": H,
                            "schema_version": "evidence-review-producer/v1",
                        },
                        "manifest": {
                            "members": [
                                {
                                    "path": "s",
                                    "sha256": H,
                                    "size_bytes": 6,
                                },
                            ],
                            "schema_version": "evidence-review-producer-manifest/v1",
                        },
                    },
                    "requirements": empty(),
                    "roles": [
                        {
                            "config_refs": ["s"],
                            "instructions": "s",
                            "output_contract": empty(),
                            "task_role": "critic",
                        },
                    ],
                    "rubric": empty(),
                },
            },
            "schema_version": "research-global-dependency-material/v1",
        },
        "local_context": {
            "completeness": {
                "complete": True,
                "limitations": [],
                "missing": [],
                "omitted": [],
                "scope_qualifiers": {
                    "claim_ids": [],
                    "counter_question_slugs": [],
                    "question_slugs": [],
                    "source_ids": [],
                },
                "truncated": False,
            },
            "counterevidence": {
                "limitations": [],
                "questions": [],
                "receipt_semantics": [],
                "search_completeness": "not_established",
                "slices": [],
                "state": "current_native_instruction",
            },
            "mechanical": [
                {
                    "accepted": False,
                    "claim_id": "s",
                    "evidence": [],
                    "mechanical_result": "verified",
                    "original_id": "s",
                    "premises": [],
                    "qualification": "supported",
                    "question_slug": "s",
                    "scope": "s",
                    "semantic_approval": "not_evaluated",
                    "time": "s",
                    "units": "s",
                },
            ],
            "mechanical_reasons": [
                {
                    "claim_id": "s",
                    "reasons": [],
                },
            ],
            "sources": [],
        },
        "producer_id": H,
        "questions": [
            {
                "body": "s",
                "canonical_mirrors": {
                    "answer_page": "s",
                    "coverage_manifest": "s",
                    "coverage_required": True,
                    "grounding": [],
                    "grounding_required": True,
                    "human_review_policies": [],
                    "human_review_required": False,
                    "source_ids": [],
                },
                "manifest_question": {
                    "original_id": "s",
                    "question": "s",
                    "slug": "question",
                },
                "path": "s",
                "semantic_frontmatter": empty(),
            },
        ],
        "schema_version": "research-dependency-review-material/v1",
    }


def seal(review):
    """Recompute, in place, every identifier a version-3 review derives from its material."""
    material = review["snapshot"]["semantic_material"]
    producer = material["global_material"]["material"]["worker_semantics"]["producer"]
    producer["identity"]["manifest_id"] = cid("evidence-review-producer-manifest/v1", producer["manifest"])
    material["producer_id"] = cid("evidence-review-producer/v1", producer["identity"])
    wrapper = material["global_material"]
    wrapper["dependency_id"] = cid("research-global-dependency-material/v1", {k: v for k, v in wrapper.items() if k != "dependency_id"})
    semantic = cid(MATERIAL_ID, {k: v for k, v in material.items() if k != "dependency_basis_id"})
    basis = review["dependency_basis"]
    basis["semantic_material_id"] = semantic
    basis["basis_id"] = cid(BASIS_ID, {k: v for k, v in basis.items() if k != "basis_id"})
    material["dependency_basis_id"] = basis["basis_id"]
    review["basis_id"] = basis["basis_id"]
    review["generator"]["payload"].update(basis_id=basis["basis_id"], semantic_material_id=semantic)
    review["observation"].update(basis_id=basis["basis_id"], producer_id=material["producer_id"])
    review["delivery"]["semantic_material_id"] = semantic
    return review


def make_review3():
    """A complete version-3 review: a dependency basis, a delivery and the material both name."""
    material = make_material()
    entries = [{"scope": "global", "kind": "workspace_material", "coordinate": f"d{number:02d}", "content_id": H}
               for number in range(12)]
    basis = {"schema_version": BASIS_ID, "review_basis_mode": "claim_dependencies_v1", "basis_id": H, "target_claim_id": "claim",
             "claim_schema_version": CLAIMS_V2_ID, "required_review_role": "evaluator", "computation_mode": "none",
             "premise_closure": [], "question_slugs": ["question"], "semantic_material_id": H, "dependencies": entries,
             "coverage": {"classification_complete": True, "reviewer_material_complete": True, "truncated": False,
                          "missing_coordinates": [], "unclassified_coordinates": []}}
    policy = {**POLICY_V2, "instructions": {"sample.md": H}}
    review = {"schema_version": REVIEW_V3_ID, "review_basis_mode": "claim_dependencies_v1", "basis_id": H,
              "observed_workspace_basis_id": H, "claim_id": "claim", "claim_schema_version": CLAIMS_V2_ID,
              "dependency_basis": basis,
              "generator": {"payload": {"schema_version": "evidence-strict-authorship/v2", "basis_id": H, "claim_id": "claim",
                                        "claim_schema_version": CLAIMS_V2_ID, "observed_workspace_basis_id": H,
                                        "semantic_material_id": H},
                            "authentication": dict(AUTHENTICATION)},
              "verdicts": dict.fromkeys(CHECK_NAMES, "pass"), "rationale": "ok",
              "reviewed_at": STAMP, "observation": {"basis_id": H, "claim_id": "claim", "producer_id": H, "reasons": []},
              "snapshot": {"policy": policy, "claim": deepcopy(material["claims"][0]),
                           "question": dict(material["questions"][0]["manifest_question"]), "metadata": empty(),
                           "question_body": "b", "premises": [], "premise_questions": [],
                           "source_revisions": {}, "computation": None, "semantic_material": material},
              "delivery": {"packet_sha256": H, "worker_input_sha256": H, "semantic_material_id": H, "assembly_receipt_id": H,
                           "attempt_id": "attempt-1", "attempt_content_sha256": H, "binding_sha256": H}}
    return seal(review)


def padded(review, size, *, keys=16):
    """``review`` with free-form metadata strings added until its canonical bytes are exactly ``size``."""
    def build(last):
        metadata = {f"k{number:02d}": "x" * 65536 for number in range(keys - 1)}
        metadata["z"] = "x" * last
        return put(review, "snapshot", "metadata", metadata)
    base = len(canon(build(0)))
    last = size - base
    assert 0 <= last <= 65536 and len(canon(build(last))) == size
    return build(last)



# ----------------------------------------------------------------------------- document
# One reader for every version. An unknown schema name is refused only after the tree walk has
# passed, so a value of any shape given the name "x" shows the tree bounds on their own.
DOC_DEPENDENCY = "dependency_contract().validate(schema, value)"
DOC_SET = "schema in {POLICY_SCHEMA_V2, REVIEW_SCHEMA_V3}"
DOC_DEPTH = "depth <= 16"
DOC_NODES = "nodes <= 65536"
DOC_OBJECT = "len(item) <= (4096 if schema == REVIEW_SCHEMA_V2 else 128)"
DOC_KEYS = "all(isinstance(key, str) for key in item)"
DOC_ARRAY = "len(item) <= 4096"
DOC_STRING = "len(item) <= 65536"
DOC_STRING_BYTES = "string_bytes <= MAX_BYTES"
DOC_SHAPE_LOOKUP = ("_validation_shapes()[schema]", 1)
DOC_CANONICAL = ("canonical_bytes(value)", 2)
DOC_BYTES = ("len(data) <= MAX_BYTES", 2)
DOC_FIELDS = "FIELDS[schema]"
TREE = "strict_tree_bound_exceeded"
TREE_OBJECT = "strict_object_bound_exceeded"
TREE_ARRAY = "strict_array_bound_exceeded"
TREE_STRING = "strict_string_bound_exceeded"
BYTES = "strict_document_bound_exceeded"
UNSUPPORTED = "strict_schema_unsupported"
CONTRACT = "review_dependency_contract_invalid"


def doc(slug, value, schema):
    CASES.value("document", slug, args=[value, schema])


def doc_no(slug, value, schema, message, guard, raises=INVALID, **kw):
    CASES.refusal("document", slug, args=[value, schema], raises=raises, message=message, guard=guard, **kw)


def passes_the_tree(slug, value, schema="x"):
    """A tree that passes is refused afterwards, when the unknown schema name is looked up."""
    doc_no(slug, value, schema, repr(schema), DOC_SHAPE_LOOKUP, raises="builtins.KeyError")


def nest_list(depth, leaf=0):
    result = leaf
    for _ in range(depth):
        result = [result]
    return result


def nest_dict(depth, leaf=0):
    result = leaf
    for _ in range(depth):
        result = {"k": result}
    return result


def count_nodes(value):
    """How many items the stem's tree walk visits: every value, and every key of an object."""
    total, pending = 0, [value]
    while pending:
        item = pending.pop()
        total += 1
        if isinstance(item, dict):
            pending.extend(part for pair in item.items() for part in pair)
        elif isinstance(item, list):
            pending.extend(item)
    return total


def flat_object(nodes):
    """An object of sixteen lists of zeros that the tree walk counts as exactly ``nodes`` items (keys included)."""
    members = nodes - 1 - 16 * 2
    result = {f"k{number}": [0] * (members // 16 + (number < members % 16)) for number in range(16)}
    assert count_nodes(result) == nodes
    return result


def keys(count):
    return {f"{number:x}": 0 for number in range(count)}


def interpreter_message(value):
    """The interpreter's own wording for refusing to encode ``value``; the stem adds none."""
    try:
        canon(value) if not isinstance(value, str) else value.encode("utf-8")
    except (UnicodeEncodeError, ValueError) as error:
        return str(error)
    raise AssertionError("the value encodes")


# What comes back is the canonical JSON reading of what went in.
LARGEST_POLICY = changed(max_source_age_seconds=31536000, max_review_age_seconds=1, policy_id="a" * 128, revision="Z" + "." * 127,
                         claims_path="c" * 1024, assurance="artifact_checked", human_review=True,
                         instructions={f"i{number}.md": "sha256:" + "f" * 64 for number in range(16)},
                         rubric={"id": "b" * 128, "revision": "9" + "_" * 127,
                                 "criteria": {**{name: "t" for name in CHECK_NAMES}, "support": "s" * 4096}})
doc("policy-version-1", POLICY, POLICY_V1_ID)
doc("policy-version-1-comes-back-with-sorted-keys", dict(reversed(list(POLICY.items()))), POLICY_V1_ID)
doc("policy-version-1-keeps-text-as-written", changed(rubric={"id": "r", "revision": "1", "criteria": {
    name: f"é日本\U0001f600\r\n\t{name}" for name in CHECK_NAMES}}), POLICY_V1_ID)
doc("claims-version-1", make_claims(), CLAIMS_V1_ID)
doc("claims-version-2", make_claims(v2=True), CLAIMS_V2_ID)
doc("review-version-1", make_review(1), REVIEW_V1_ID)
doc("review-version-2", make_review(2), REVIEW_V2_ID)
doc("review-version-1-with-free-form-metadata", put(make_review(1), "snapshot", "metadata", {
    "b": [1, 2.5, None, True, "é"], "a": {"deep": {"er": [[]]}}}), REVIEW_V1_ID)
doc("policy-version-2-goes-through-the-dependency-contract", POLICY_V2, POLICY_V2_ID)
doc("review-version-3-goes-through-the-dependency-contract", make_review3(), REVIEW_V3_ID)
CASES.value("document", "keyword-arguments", kwargs={"schema": POLICY_V1_ID, "value": POLICY})
CASES.value("document", "schema-before-value-by-keyword", kwargs={"schema": CLAIMS_V1_ID, "value": make_claims()})

# Schema names the stem does not know.
passes_the_tree("unknown-schema-name", {})
passes_the_tree("schema-name-none", {}, None)
passes_the_tree("schema-name-of-a-dependency-contract-the-legacy-set-lacks", POLICY, "evidence-strict-result/v3")
for slug, name in (("list", ["x"]), ("dict", {"a": 1})):
    doc_no(f"schema-name-{slug}-cannot-be-hashed", {}, name,
           f"cannot use '{type(name).__name__}' as a set element (unhashable type: '{type(name).__name__}')", DOC_SET, raises="builtins.TypeError")
# A set is looked up in the set of names as the frozenset it could be, and is refused one lookup later.
doc_no("schema-name-set-cannot-be-hashed", {}, {"x"}, "cannot use 'set' as a dict key (unhashable type: 'set')", DOC_SHAPE_LOOKUP,
       raises="builtins.TypeError")
# Shapes the legacy set holds that have no list of fields: the reader looks the fields up and finds none.
STATUS = {"schema_version": "evidence-strict-review-status/v1", "basis_id": H, "claims": [], "selection": "latest_matching_current_basis",
          "revocation_owner": "current_host_authority_and_source_usage", "authorized": False, "evidence_accepted": False}
MACHINE = {"schema_version": "evidence-machine-review-policy/v1", "compatible": True, "outcome": "machine_compatible",
           "reason": "ordinary_evaluator_route", "human_review": False, "questions": [], "policy_sha256": H, "authorized": False,
           "evidence_accepted": False}
doc_no("review-status-has-a-shape-but-no-field-list", STATUS, "evidence-strict-review-status/v1", "'evidence-strict-review-status/v1'",
       DOC_FIELDS, raises="builtins.KeyError")
doc_no("machine-review-policy-has-a-shape-but-no-field-list", MACHINE, "evidence-machine-review-policy/v1",
       "'evidence-machine-review-policy/v1'", DOC_FIELDS, raises="builtins.KeyError")
doc_no("review-status-is-held-to-its-shape-first", {**STATUS, "authorized": True}, "evidence-strict-review-status/v1",
       "strict_schema_constant_invalid", DOC_SHAPE)

# The tree walk. Depth counts the value as 1; a leaf inside n containers is at depth n + 1.
for depth in (15,):
    passes_the_tree(f"depth-{depth + 1}-in-lists", nest_list(depth))
passes_the_tree("depth-16-in-objects", nest_dict(15))
passes_the_tree("depth-16-in-an-object-in-a-list", nest_list(7, nest_dict(8)))
doc_no("depth-17-in-lists", nest_list(16), "x", TREE, DOC_DEPTH)
passes_the_tree("items-exactly-at-the-bound-counting-keys", flat_object(65536))
doc_no("items-one-over-the-bound-counting-keys", flat_object(65537), "x", TREE, DOC_NODES)

# Object size: 128 for every schema but the second review version, 4096 for that one.
passes_the_tree("object-with-128-keys", keys(128))
doc_no("object-with-129-keys-in-a-first-version-review", keys(129), REVIEW_V1_ID, TREE_OBJECT, DOC_OBJECT)
doc_no("object-with-129-keys-in-a-second-version-review", keys(129), REVIEW_V2_ID, "strict_schema_field_missing", DOC_SHAPE)
doc_no("object-with-4096-keys-in-a-second-version-review", keys(4096), REVIEW_V2_ID, "strict_schema_field_missing", DOC_SHAPE)
doc_no("object-with-4097-keys-in-a-second-version-review", keys(4097), REVIEW_V2_ID, TREE_OBJECT, DOC_OBJECT)
doc_no("object-with-129-keys-inside-a-second-version-review", put(make_review(2), "snapshot", "metadata", keys(129)), REVIEW_V2_ID,
       "strict_schema_object_bound", DOC_SHAPE, backstop=DOC_SHAPE_AGAIN)
doc_no("object-with-a-key-that-is-not-text", {1: "a"}, "x", TREE_OBJECT, DOC_KEYS)
# Array size is 4096 everywhere; a tuple is not an array and is not counted.
passes_the_tree("array-with-4096-items", [0] * 4096)
doc_no("array-with-4097-items", [0] * 4097, "x", TREE_ARRAY, DOC_ARRAY)
# String size: 65536 characters, keys included.
passes_the_tree("string-of-65536-characters", "x" * 65536)
doc_no("string-of-65537-characters", "x" * 65537, "x", TREE_STRING, DOC_STRING)
# The whole document, with its punctuation, against one mebibyte. (The strings alone are counted first and refused in the same
# words, so the same input is refused the same way whichever check runs.)
BIG = make_review(2)
doc_no("document-one-byte-over-the-byte-bound", padded(BIG, MAX_BYTES + 1), REVIEW_V2_ID, BYTES, DOC_BYTES)

# Past the tree walk the value is held to its schema; each kind of refusal of the shape checker reaches the reader.
doc_no("policy-lacks-a-field", without("revision"), POLICY_V1_ID, "strict_schema_field_missing", DOC_SHAPE)
doc_no("policy-has-an-extra-field", changed(extra=1), POLICY_V1_ID, "strict_schema_unknown_field", DOC_SHAPE)
doc_no("policy-has-another-version", changed(schema_version="evidence-strict-policy/v9"), POLICY_V1_ID, "strict_schema_constant_invalid",
       DOC_SHAPE)
doc_no("policy-is-a-list", [POLICY], POLICY_V1_ID, "strict_schema_type_invalid", DOC_SHAPE)
doc_no("policy-field-has-the-wrong-type", changed(human_review=1), POLICY_V1_ID, "strict_schema_type_invalid", DOC_SHAPE, backstop=DOC_SHAPE_AGAIN)
doc_no("policy-assurance-is-unknown", changed(assurance="none"), POLICY_V1_ID, "strict_schema_enum_invalid", DOC_SHAPE, backstop=DOC_SHAPE_AGAIN)
doc_no("policy-identifier-is-too-long", changed(policy_id="a" * 129), POLICY_V1_ID, "strict_schema_string_bound", DOC_SHAPE, backstop=DOC_SHAPE_AGAIN)
doc_no("claims-evidence-quote-is-neither-text-nor-none", make_claims(make_claim(evidence=[make_evidence(quote=5)])), CLAIMS_V1_ID,
       "strict_schema_shape_invalid", DOC_SHAPE, backstop=DOC_SHAPE_AGAIN)
doc_no("claims-have-no-question", make_claims(questions=[]), CLAIMS_V1_ID, "strict_schema_array_bound", DOC_SHAPE, backstop=DOC_SHAPE_AGAIN)
doc_no("claims-version-1-carry-a-version-2-field", make_claims(make_claim(calculations=[])), CLAIMS_V1_ID, "strict_schema_unknown_field", DOC_SHAPE, backstop=DOC_SHAPE_AGAIN)
doc_no("claims-version-2-lack-the-calculations", make_claims(make_claim(), v2=True), CLAIMS_V2_ID, "strict_schema_field_missing", DOC_SHAPE, backstop=DOC_SHAPE_AGAIN)
doc_no("review-version-2-lacks-the-computation", drop(make_review(2), "snapshot", "computation"), REVIEW_V2_ID, "strict_schema_field_missing",
       DOC_SHAPE, backstop=DOC_SHAPE_AGAIN)
doc_no("review-version-1-given-the-version-2-name", make_review(1), REVIEW_V2_ID, "strict_schema_constant_invalid", DOC_SHAPE)

# A lone surrogate cannot be encoded: the tree walk, which measures the bytes of every string, meets it first.
# Not-a-number is met later, when the canonical bytes are made.
DOC_ENCODE = 'item.encode("utf-8")'
doc_no("metadata-holds-a-lone-surrogate", put(make_review(1), "snapshot", "metadata", {"a": "\ud800"}), REVIEW_V1_ID,
       interpreter_message("\ud800"), DOC_ENCODE, raises="builtins.UnicodeEncodeError")
NAN_REVIEW = put(make_review(1), "snapshot", "metadata", {"a": float("nan")})
doc_no("metadata-holds-nan", NAN_REVIEW, REVIEW_V1_ID, interpreter_message(NAN_REVIEW), DOC_CANONICAL, raises="builtins.ValueError")
# The two versions that the dependency contract owns are refused by it, in its own words.
for slug, value in (("none", None), ("empty", {})):
    doc_no(f"policy-version-2-value-is-{slug}", value, POLICY_V2_ID, CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
doc_no("policy-version-2-lacks-the-basis-mode", drop(POLICY_V2, "review_basis_mode"), POLICY_V2_ID, CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
doc_no("policy-version-2-has-an-extra-field", {**POLICY_V2, "extra": 1}, POLICY_V2_ID, CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
doc_no("policy-version-2-holds-a-lone-surrogate", {**POLICY_V2, "claims_path": "\ud800"}, POLICY_V2_ID, "review_dependency_value_invalid",
       DOC_DEPENDENCY, raises="builtins.ValueError")
REVIEW3 = make_review3()
doc_no("review-version-3-has-an-extra-field", {**REVIEW3, "extra": 1}, REVIEW_V3_ID, CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
doc_no("review-version-3-is-none", None, REVIEW_V3_ID, CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
# The shape is checked before the canonical bytes are made: a document that fails both is refused for its shape.
doc_no("shape-is-seen-before-the-canonical-bytes", put(NAN_REVIEW, "rationale", ""), REVIEW_V1_ID, "strict_schema_string_bound", DOC_SHAPE)

# ----------------------------------------------------------------------------- policy_document
POLICY_SCHEMA_REQUIRE = "schema in {POLICY_SCHEMA, POLICY_SCHEMA_V2}"
POLICY_CLAIMS_PATH = 'artifact_path(value["claims_path"])'
POLICY_INSTRUCTION_PATH = "artifact_path(path)"
POLICY_CRITERION = "text(criterion)"
UNSAFE_PATH = "unsafe_artifact_path"


def pol(slug, value):
    CASES.value("policy_document", slug, args=[value])


def pol_no(slug, value, message, guard, raises=INVALID, **kw):
    CASES.refusal("policy_document", slug, args=[value], raises=raises, message=message, guard=guard, **kw)


def v2(policy):
    return {**policy, "schema_version": POLICY_V2_ID, "review_basis_mode": "claim_dependencies_v1"}


def criteria(**changes):
    return {"id": "rubric", "revision": "1", "criteria": {**dict.fromkeys(CHECK_NAMES, "x"), **changes}}


# Both versions are read the same way; what comes back is the canonical reading of the input.
pol("version-1", POLICY)
pol("version-2", POLICY_V2)
pol("version-1-at-its-largest-bounds", LARGEST_POLICY)
pol("version-1-with-human-review", changed(human_review=True))
pol("version-1-artifact-checked", changed(assurance="artifact_checked"))
pol("version-1-keys-come-back-sorted", dict(reversed(list(POLICY.items()))))
pol("version-1-ages-at-one", changed(max_source_age_seconds=1, max_review_age_seconds=1))
pol("version-2-ages-at-one", v2(changed(max_source_age_seconds=1, max_review_age_seconds=1)))
pol("version-1-identifiers-at-128", changed(policy_id="a" * 128, revision="9" * 128, rubric={**criteria(), "id": "b" * 128, "revision": "c" * 128}))
pol("version-1-identifier-with-every-allowed-punctuation", changed(policy_id="A.b_c-d", revision="0._-"))
pol("version-1-criterion-at-4096", changed(rubric=criteria(units="u" * 4096)))
pol("version-1-criterion-with-non-ascii-text", changed(rubric=criteria(scope="é日本\U0001f600")))
CASES.value("policy_document", "keyword-argument", kwargs={"value": POLICY})
for slug, path in (("one-name", "a"), ("two-names", "a/b"), ("non-ascii", "é/日本.md"), ("name-that-only-resembles-a-device", "com0"),
                   ("at-the-schema-bound", "c" * 1024)):
    pol(f"claims-path-{slug}", changed(claims_path=path))
pol("claims-path-version-2", v2(changed(claims_path="dir/claims.json")))
for slug, path in (("nested", "a/b/c.md"), ("of-4096-characters", "a" * 4096)):
    pol(f"instruction-path-{slug}", changed(instructions={path: "sha256:" + "1" * 64}))
pol("instruction-paths-both-safe", changed(instructions={"b.md": "sha256:" + "1" * 64, "a.md": "sha256:" + "2" * 64}))

# The version of the document decides what the reader is.
for slug, version in (("none", None), ("an-int", 1), ("claims-version", CLAIMS_V1_ID), ("unknown-version", "evidence-strict-policy/v3"),
                      ("trailing-line-feed", POLICY_V1_ID + "\n"), ("a-set", {"x"})):
    pol_no(f"schema-is-{slug}", changed(schema_version=version), UNSUPPORTED, POLICY_SCHEMA_REQUIRE)
for slug, version in (("a-list", ["evidence-strict-policy/v1"]), ("a-dict", {"a": 1})):
    pol_no(f"schema-is-{slug}-that-cannot-be-hashed", changed(schema_version=version),
           f"cannot use '{type(version).__name__}' as a set element (unhashable type: '{type(version).__name__}')", POLICY_SCHEMA_REQUIRE,
           raises="builtins.TypeError", backstop=DOC_SET)
pol_no("schema-is-missing", without("schema_version"), UNSUPPORTED, POLICY_SCHEMA_REQUIRE)
for slug, value in (("none", None), ("a-list-of-the-policy", [POLICY])):
    pol_no(f"value-is-{slug}", value, UNSUPPORTED, POLICY_SCHEMA_REQUIRE)
pol_no("value-is-empty", {}, UNSUPPORTED, POLICY_SCHEMA_REQUIRE)

# The claims path and every instruction path must be safe, relative, portable names.
for slug, path in (("absolute", "/claims.json"), ("parent-inside", "a/../b"), ("hidden", ".claims"), ("empty-name-inside", "a//b"),
                   ("backslash", "a\\b"), ("unit-separator", "a\x1fb"), ("trailing-line-feed", "claims.json\n"), ("trailing-space", "a "),
                   ("trailing-dot", "a."), ("device-con", "con"), ("device-con-with-an-extension", "con.txt"), ("device-lpt9", "Lpt9.md"),
                   ("unsafe-name-last-of-many", "a/b/c/..")):
    pol_no(f"claims-path-{slug}", changed(claims_path=path), UNSAFE_PATH, POLICY_CLAIMS_PATH)
for slug, path in (("absolute", "/a.md"), ("empty-name", "a//b.md"), ("over-4096-characters", "a" * 4097), ("empty", "")):
    pol_no(f"instruction-path-{slug}", changed(instructions={path: "sha256:" + "1" * 64}), UNSAFE_PATH, POLICY_INSTRUCTION_PATH)
pol_no("instruction-path-unsafe-among-safe-ones", changed(instructions={"a.md": "sha256:" + "1" * 64, "b.md": "sha256:" + "1" * 64, "c/..": "sha256:" + "1" * 64}),
       UNSAFE_PATH, POLICY_INSTRUCTION_PATH)
pol_no("claims-path-unsafe-version-2", v2(changed(claims_path="../claims.json")), UNSAFE_PATH, POLICY_CLAIMS_PATH)
pol_no("instruction-path-unsafe-version-2", v2(changed(instructions={"/a.md": "sha256:" + "1" * 64})), UNSAFE_PATH, POLICY_INSTRUCTION_PATH)
# A criterion the shape accepts (one character or more) can still be only white space.
for slug, name in (("support", "support"), ("units", "units")):
    pol_no(f"criterion-{slug}-is-blank", changed(rubric=criteria(**{name: "   "})), "strict_text_invalid", POLICY_CRITERION)
for slug, blank in (("tab", "\t"), ("no-break-space", "\xa0"), ("ideographic-space", "　")):
    pol_no(f"criterion-of-{slug}-only", changed(rubric=criteria(support=blank)), "strict_text_invalid", POLICY_CRITERION)
pol_no("criterion-blank-version-2", v2(changed(rubric=criteria(time=" "))), "strict_text_invalid", POLICY_CRITERION)
# What the shape or the dependency contract refuse is refused before the reader's own rules apply.
pol_no("lacks-a-field", without("claims_path"), "strict_schema_field_missing", POLICY_READ)
pol_no("has-an-extra-field", changed(extra=1), "strict_schema_unknown_field", POLICY_READ)
pol_no("policy-identifier-over-128", changed(policy_id="a" * 129), "strict_schema_string_bound", POLICY_READ)
pol_no("policy-identifier-empty", changed(policy_id=""), "strict_schema_string_bound", POLICY_READ)
pol_no("policy-identifier-starts-with-a-dot", changed(policy_id=".a"), "strict_schema_pattern_invalid", POLICY_READ)
pol_no("policy-identifier-ends-in-a-line-feed", changed(policy_id="a\n"), "strict_schema_pattern_invalid", POLICY_READ)
pol_no("claims-path-empty", changed(claims_path=""), "strict_schema_string_bound", POLICY_READ)
pol_no("claims-path-over-1024", changed(claims_path="c" * 1025), "strict_schema_string_bound", POLICY_READ)
pol_no("claims-path-is-not-text", changed(claims_path=5), "strict_schema_type_invalid", POLICY_READ)
pol_no("assurance-is-unknown", changed(assurance="none"), "strict_schema_enum_invalid", POLICY_READ)
pol_no("no-instructions", changed(instructions={}), "strict_schema_object_bound", POLICY_READ)
pol_no("seventeen-instructions", changed(instructions={f"i{number}.md": "sha256:" + "f" * 64 for number in range(17)}), "strict_schema_object_bound", POLICY_READ)
pol_no("instructions-is-a-list", changed(instructions=[]), "strict_schema_type_invalid", POLICY_READ)
pol_no("instruction-digest-too-short", changed(instructions={"a.md": "sha256:" + "1" * 63}), "strict_schema_string_bound", POLICY_READ)
pol_no("instruction-digest-in-capitals", changed(instructions={"a.md": "sha256:" + "A" * 64}), "strict_schema_pattern_invalid", POLICY_READ)
pol_no("rubric-lacks-a-criterion", changed(rubric={"id": "r", "revision": "1", "criteria": {name: "t" for name in CHECK_NAMES[:-1]}}),
       "strict_schema_field_missing", POLICY_READ)
pol_no("rubric-has-an-extra-criterion", changed(rubric={"id": "r", "revision": "1", "criteria": {**{name: "t" for name in CHECK_NAMES}, "x": "t"}}),
       "strict_schema_unknown_field", POLICY_READ)
pol_no("rubric-lacks-its-identifier", changed(rubric={"revision": "1", "criteria": criteria()["criteria"]}), "strict_schema_field_missing", POLICY_READ)
pol_no("criterion-empty", changed(rubric=criteria(scope="")), "strict_schema_string_bound", POLICY_READ)
pol_no("criterion-over-4096", changed(rubric=criteria(scope="s" * 4097)), "strict_schema_string_bound", POLICY_READ)
pol_no("criterion-is-not-text", changed(rubric=criteria(scope=None)), "strict_schema_type_invalid", POLICY_READ)
pol_no("human-review-is-an-int", changed(human_review=1), "strict_schema_type_invalid", POLICY_READ)
pol_no("source-age-is-zero", changed(max_source_age_seconds=0), "strict_schema_integer_bound", POLICY_READ)
pol_no("source-age-is-one-over-a-year", changed(max_source_age_seconds=31536001), "strict_schema_integer_bound", POLICY_READ)
pol_no("source-age-is-a-float", changed(max_source_age_seconds=1.0), "strict_schema_type_invalid", POLICY_READ)
pol_no("review-age-is-one-over-a-year", changed(max_review_age_seconds=31536001), "strict_schema_integer_bound", POLICY_READ)
pol_no("review-age-is-true", changed(max_review_age_seconds=True), "strict_schema_type_invalid", POLICY_READ)
pol_no("version-2-lacks-the-basis-mode", drop(v2(POLICY), "review_basis_mode"), CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
pol_no("version-2-has-another-basis-mode", {**v2(POLICY), "review_basis_mode": "other"}, CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
pol_no("version-1-has-a-basis-mode", {**POLICY, "review_basis_mode": "claim_dependencies_v1"}, "strict_schema_unknown_field", POLICY_READ)
pol_no("version-2-has-no-instructions", v2(changed(instructions={})), CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
pol_no("version-2-age-is-over-a-year", v2(changed(max_review_age_seconds=31536001)), CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
pol_no("version-2-identifier-over-128", v2(changed(policy_id="a" * 129)), CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
pol_no("version-2-holds-a-lone-surrogate", v2(changed(claims_path="a\ud800")), "review_dependency_value_invalid", DOC_DEPENDENCY, raises="builtins.ValueError")
# A lone surrogate in a version-1 document is met by the tree walk, which measures the bytes of every string.
pol_no("version-1-holds-a-lone-surrogate", changed(claims_path="a\ud800"), interpreter_message("a\ud800"),
       DOC_ENCODE, raises="builtins.UnicodeEncodeError")
pol_no("version-1-holds-a-lone-surrogate-in-a-criterion", changed(rubric=criteria(time="\udc00")), interpreter_message("\udc00"), DOC_ENCODE,
       raises="builtins.UnicodeEncodeError")
pol_no("claims-path-is-seen-before-a-blank-criterion", changed(claims_path="/abs", rubric=criteria(units=" ")), UNSAFE_PATH, POLICY_CLAIMS_PATH)
pol_no("instruction-path-is-seen-before-a-blank-criterion", changed(instructions={"/a.md": H}, rubric=criteria(units=" ")), UNSAFE_PATH,
       POLICY_INSTRUCTION_PATH)

# ----------------------------------------------------------------------------- claims_document
CLAIMS_SCHEMA_REQUIRE = "schema in {CLAIMS_SCHEMA, CLAIMS_SCHEMA_V2}"
CLAIMS_DUPLICATE_QUESTION = "slug not in slugs"
CLAIMS_QUESTION_TEXT = 'text(question["question"])'
CLAIMS_CALCULATION_KIND = ('claim["qualification"] == "inference"', 1)
CLAIMS_EXPECTED = 'text(calculation["expected"], 512)'
CLAIMS_UNIT = 'text(calculation["unit"], 128)'
CLAIMS_DUPLICATE_ID = 'claim["id"] not in ids'
CLAIMS_SLUG_KNOWN = 'claim["question_slug"] in slugs'
CLAIMS_FIELD = "text(claim[field])"
CLAIMS_NOTE = "text(note)"
CLAIMS_DUPLICATE_PREMISE = 'len(set(claim["premises"])) == len(claim["premises"])'
CLAIMS_PREMISES_NEEDED = 'bool(claim["premises"])'
CLAIMS_DERIVATION = 'text(claim["derivation"])'
CLAIMS_NO_DERIVATION = 'not claim["premises"] and claim["derivation"] is None'
CLAIMS_SOURCE = 'text(evidence["source_id"], 256)'
CLAIMS_OBSERVED = 'timestamp(evidence["observed_at"])'
CLAIMS_GROUNDING = '(evidence["quote"] is None) != (evidence["anchor"] is None)'
CLAIMS_QUOTE = 'text(evidence["quote"])'
CLAIMS_HINT = 'text(evidence["location_hint"], 512)'
CLAIMS_ANCHOR_HINT = 'evidence["location_hint"] is None'
CLAIMS_POINTER = 'text(anchor["pointer"], 512)'
CLAIMS_EXPECTED_ANCHOR = 'text(anchor["expected"], 512)'
CLAIMS_RESOLVED = 'set(claim["premises"]) <= resolved'


def cla(slug, value):
    CASES.value("claims_document", slug, args=[value])


def cla_no(slug, value, message, guard, raises=INVALID, **kw):
    CASES.refusal("claims_document", slug, args=[value], raises=raises, message=message, guard=guard, **kw)


def inference(v2=False, **changes):
    return make_claim(v2, **{"id": "c2", "qualification": "inference", "premises": ["c1"], "derivation": "Derived from c1.", **changes})


def at_limits():
    """Every list at its bound and every text at its bound: 100 questions, 100 claims, one claim with 32 premises and 16 calculations."""
    questions = [{"slug": f"q{number}", "original_id": f"o{number}", "question": "Q" * 4096 if number == 0 else "Q?"} for number in range(100)]
    evidence = [make_evidence(source_id="s" * 256, quote="q" * 4096, location_hint="h" * 512),
                make_anchored(source_id="s" * 256, anchor={"pointer": "p" * 512, "expected": "e" * 512})]
    evidence += [make_evidence(source_id=f"s{number}") for number in range(14)]
    claims = [make_claim(True, id=f"c{number}", question_slug="q0") for number in range(99)]
    claims[0] = make_claim(True, id="c0", question_slug="q0", text="t" * 4096,
                           evidence=evidence, limitations=["l" * 4096] + ["l"] * 15)
    calculations = [make_calculation(expected="x" * 512, unit="u" * 128)]
    calculations += [make_calculation(form="formatted", rounded=True) for _ in range(15)]
    claims.append(make_claim(True, id="c99", question_slug="q99", qualification="inference", premises=[f"c{number}" for number in range(32)],
                             derivation="d" * 4096, calculations=calculations))
    return make_claims(*claims, v2=True, questions=questions)


# What comes back is the canonical reading of the input, in either version.
cla("version-1", make_claims())
cla("version-2", make_claims(v2=True))
cla("version-1-no-claims", {"schema_version": CLAIMS_V1_ID, "questions": [dict(QUESTION)], "claims": []})
cla("version-1-keys-come-back-sorted", dict(reversed(list(make_claims().items()))))
cla("version-2-at-every-bound", at_limits())
CASES.value("claims_document", "keyword-argument", kwargs={"value": make_claims()})
for qualification in ("attributed", "contested"):
    cla(f"qualification-{qualification.replace('_', '-')}", make_claims(make_claim(qualification=qualification)))
cla("qualification-inference-with-a-premise", make_claims(make_claim(), inference()))
cla("inference-chain-of-three", make_claims(make_claim(), inference(), make_claim(id="c3", qualification="inference", premises=["c2", "c1"],
                                                                            derivation="From both.")))
cla("two-questions-two-claims", make_claims(make_claim(), make_claim(id="c2", question_slug="q2"), questions=[
    dict(QUESTION), {"slug": "q2", "original_id": "o1", "question": "Another?"}]))
cla("claim-text-with-non-ascii-and-line-ends", make_claims(make_claim(text="é日本\U0001f600\r\nb", scope="\n x \n", time="t u", units="\x00")))
for slug, stamp in (("with-z", "2026-12-31T23:59:59Z"), ("with-a-negative-offset", "2026-01-01T00:00:00-08:00"),
                    ("with-six-fraction-digits", "2026-01-01T00:00:00.123456+00:00")):
    cla(f"evidence-observed-{slug}", make_claims(make_claim(evidence=[make_evidence(observed_at=stamp)])))
for capture in ("primary", "unknown"):
    cla(f"evidence-capture-{capture}", make_claims(make_claim(evidence=[make_evidence(capture=capture)])))
cla("evidence-quote-without-a-hint", make_claims(make_claim(evidence=[make_evidence()])))
cla("evidence-quote-with-a-hint", make_claims(make_claim(evidence=[make_evidence(location_hint="page 3")])))
cla("evidence-anchored", make_claims(make_claim(evidence=[make_anchored()])))
cla("version-2-calculation", make_claims(make_claim(True), inference(True, calculations=[make_calculation()]), v2=True))
cla("version-2-calculations-formatted-and-rounded", make_claims(make_claim(True), inference(True, calculations=[
    make_calculation(form="formatted", rounded=True, pointer="/aggregations/a/groups/0/metrics/m")]), v2=True))
cla("version-2-no-calculations-on-a-supported-claim", make_claims(make_claim(True, calculations=[]), v2=True))
# The version of the document decides what the reader is.
for slug, version in (("none", None), ("an-int", 1), ("policy-version", POLICY_V1_ID), ("unknown-version", "evidence-strict-claims/v3"),
                      ("version-zero", "evidence-strict-claims/v0"), ("upper-case", "EVIDENCE-STRICT-CLAIMS/V1"),
                      ("trailing-line-feed", CLAIMS_V1_ID + "\n"), ("a-set", {"x"})):
    cla_no(f"schema-is-{slug}", {**make_claims(), "schema_version": version}, UNSUPPORTED, CLAIMS_SCHEMA_REQUIRE)
for slug, version in (("a-list", [CLAIMS_V1_ID]), ("a-dict", {"a": 1})):
    cla_no(f"schema-is-{slug}-that-cannot-be-hashed", {**make_claims(), "schema_version": version},
           f"cannot use '{type(version).__name__}' as a set element (unhashable type: '{type(version).__name__}')", CLAIMS_SCHEMA_REQUIRE,
           raises="builtins.TypeError", backstop=DOC_SET)
for slug, value in (("none", None), ("a-list", [make_claims()]), ("empty", {})):
    cla_no(f"value-is-{slug}", value, UNSUPPORTED, CLAIMS_SCHEMA_REQUIRE)

# Questions: a repeated name, and text that is only white space.
cla_no("question-slug-repeated", make_claims(questions=[dict(QUESTION), {**QUESTION, "original_id": "o2"}]), "strict_duplicate_question", CLAIMS_DUPLICATE_QUESTION)
cla("question-slugs-differing-by-case-are-two", make_claims(make_claim(question_slug="Q1"), questions=[dict(QUESTION), {**QUESTION, "slug": "Q1"}]))
cla_no("question-is-blank", make_claims(questions=[{**QUESTION, "question": "   "}]), "strict_text_invalid", CLAIMS_QUESTION_TEXT)
cla_no("second-question-is-blank", make_claims(questions=[dict(QUESTION), {"slug": "q2", "original_id": "o2", "question": "\t"}]),
       "strict_text_invalid", CLAIMS_QUESTION_TEXT)
cla_no("first-question-blank-before-a-repeated-slug", make_claims(questions=[{**QUESTION, "question": " "}, dict(QUESTION)]), "strict_text_invalid",
       CLAIMS_QUESTION_TEXT)
cla_no("repeated-slug-is-seen-before-blank-text", make_claims(questions=[dict(QUESTION), {**QUESTION, "question": " "}]), "strict_duplicate_question",
       CLAIMS_DUPLICATE_QUESTION)

# Claims: names, the question each answers, and the four texts.
cla_no("claim-id-repeated", make_claims(make_claim(), make_claim()), "strict_duplicate_claim", CLAIMS_DUPLICATE_ID)
cla_no("claim-ids-differing-by-case-are-two-and-the-slug-is-unknown", make_claims(make_claim(), make_claim(id="C1", question_slug="Q1")),
       "strict_claim_scope_invalid", CLAIMS_SLUG_KNOWN)
cla_no("claim-names-an-unknown-question", make_claims(make_claim(question_slug="nope")), "strict_claim_scope_invalid", CLAIMS_SLUG_KNOWN)
for field in ("text", "scope", "time", "units"):
    cla_no(f"claim-{field}-is-blank", make_claims(make_claim(**{field: "   "})), "strict_text_invalid", CLAIMS_FIELD)
cla_no("claim-unknown-question-is-seen-before-blank-text", make_claims(make_claim(question_slug="nope", text=" ")), "strict_claim_scope_invalid", CLAIMS_SLUG_KNOWN)
cla_no("claim-repeated-id-is-seen-before-an-unknown-question", make_claims(make_claim(), make_claim(question_slug="nope")), "strict_duplicate_claim",
       CLAIMS_DUPLICATE_ID)
for note, slug in (("   ", "blank"),):
    cla_no(f"limitation-is-{slug}", make_claims(make_claim(limitations=["fine", note])), "strict_text_invalid", CLAIMS_NOTE)
# Premises and derivation.
cla_no("premise-listed-twice", make_claims(make_claim(), make_claim(id="c2", qualification="inference", premises=["c1", "c1"], derivation="d")),
       "strict_duplicate_premise", CLAIMS_DUPLICATE_PREMISE)
cla_no("premise-listed-twice-on-a-claim-that-is-not-an-inference", make_claims(make_claim(), make_claim(id="c2", premises=["c1", "c1"])),
       "strict_duplicate_premise", CLAIMS_DUPLICATE_PREMISE)
cla_no("inference-without-premises", make_claims(make_claim(qualification="inference", derivation="d")), "strict_inference_premises_missing",
       CLAIMS_PREMISES_NEEDED)
cla_no("inference-without-a-derivation", make_claims(make_claim(), inference(derivation=None)), "strict_text_invalid", CLAIMS_DERIVATION)
cla_no("inference-with-a-blank-derivation", make_claims(make_claim(), inference(derivation="  ")), "strict_text_invalid", CLAIMS_DERIVATION)
for qualification in ("attributed", "contested"):
    name = qualification.replace("_", "-")
    cla_no(f"{name}-claim-with-a-premise", make_claims(make_claim(), make_claim(id="c2", qualification=qualification, premises=["c1"])),
           "strict_unexpected_derivation", CLAIMS_NO_DERIVATION)
    cla_no(f"{name}-claim-with-a-derivation", make_claims(make_claim(qualification=qualification, derivation="d")), "strict_unexpected_derivation",
           CLAIMS_NO_DERIVATION)
cla_no("claim-with-a-blank-derivation-that-is-not-an-inference", make_claims(make_claim(derivation=" ")), "strict_unexpected_derivation", CLAIMS_NO_DERIVATION)
cla_no("claim-with-an-empty-derivation-that-is-not-an-inference", make_claims(make_claim(derivation="")), "strict_schema_shape_invalid", CLAIMS_READ)
cla_no("premise-defined-later", make_claims(make_claim(id="c1", qualification="inference", premises=["c2"], derivation="d"), make_claim(id="c2")),
       "strict_premise_missing_or_cyclic", CLAIMS_RESOLVED)
cla_no("premise-is-the-claim-itself", make_claims(make_claim(qualification="inference", premises=["c1"], derivation="d")),
       "strict_premise_missing_or_cyclic", CLAIMS_RESOLVED)
cla_no("premise-is-nowhere", make_claims(make_claim(), make_claim(id="c2", qualification="inference", premises=["nowhere"], derivation="d")),
       "strict_premise_missing_or_cyclic", CLAIMS_RESOLVED)
cla_no("two-inferences-that-need-each-other", make_claims(
    make_claim(id="a", qualification="inference", premises=["b"], derivation="d"),
    make_claim(id="b", qualification="inference", premises=["a"], derivation="d")), "strict_premise_missing_or_cyclic", CLAIMS_RESOLVED)
cla_no("premise-of-a-later-claim-is-resolved-only-by-earlier-ones", make_claims(
    make_claim(id="a"), make_claim(id="b", qualification="inference", premises=["a", "c"], derivation="d"), make_claim(id="c")),
       "strict_premise_missing_or_cyclic", CLAIMS_RESOLVED)

# Evidence.
cla_no("evidence-source-is-blank", make_claims(make_claim(evidence=[make_evidence(source_id="  ")])), "strict_text_invalid", CLAIMS_SOURCE)
for slug, stamp, message in (("without-a-zone", "2026-01-01T00:00:00", "timestamp_requires_explicit_timezone"),
                             ("date-only", "2026-01-01", "timestamp_requires_explicit_timezone"),
                             ("with-a-space-for-the-t", "2026-01-01 00:00:00Z", "timestamp_requires_explicit_timezone"),
                             ("with-seven-fraction-digits", "2026-01-01T00:00:00.1234567Z", "timestamp_requires_explicit_timezone"),
                             ("with-arabic-indic-digits", "٢٠٢٦-01-01T00:00:00Z", "invalid_timestamp"),
                             ("in-month-thirteen", "2026-13-01T00:00:00Z", "invalid_timestamp"),
                             ("on-february-thirtieth", "2026-02-30T00:00:00Z", "invalid_timestamp"),
                             ("at-minute-sixty", "2026-01-01T00:60:00Z", "invalid_timestamp")):
    cla_no(f"evidence-observed-{slug}", make_claims(make_claim(evidence=[make_evidence(observed_at=stamp)])), message, CLAIMS_OBSERVED)
cla_no("evidence-with-neither-quote-nor-anchor", make_claims(make_claim(evidence=[make_evidence(quote=None)])), "strict_grounding_form_invalid", CLAIMS_GROUNDING)
cla_no("evidence-with-both-quote-and-anchor", make_claims(make_claim(evidence=[make_evidence(anchor={"pointer": "/a", "expected": "1"})])),
       "strict_grounding_form_invalid", CLAIMS_GROUNDING)
cla_no("evidence-with-an-empty-quote-and-no-anchor", make_claims(make_claim(evidence=[make_evidence(quote="")])), "strict_schema_shape_invalid", CLAIMS_READ)
cla_no("evidence-quote-is-blank", make_claims(make_claim(evidence=[make_evidence(quote="   ")])), "strict_text_invalid", CLAIMS_QUOTE)
cla_no("evidence-hint-is-blank", make_claims(make_claim(evidence=[make_evidence(location_hint=" ")])), "strict_text_invalid", CLAIMS_HINT)
cla_no("evidence-anchored-with-a-hint", make_claims(make_claim(evidence=[make_anchored(location_hint="page 3")])), "strict_anchor_location_invalid",
       CLAIMS_ANCHOR_HINT)
cla_no("evidence-anchored-with-an-empty-hint", make_claims(make_claim(evidence=[make_anchored(location_hint="")])), "strict_schema_shape_invalid",
       CLAIMS_READ)
cla_no("evidence-anchor-pointer-is-blank", make_claims(make_claim(evidence=[make_anchored(anchor={"pointer": "  ", "expected": "1"})])),
       "strict_text_invalid", CLAIMS_POINTER)
cla_no("evidence-anchor-expected-is-blank", make_claims(make_claim(evidence=[make_anchored(anchor={"pointer": "/a", "expected": "  "})])),
       "strict_text_invalid", CLAIMS_EXPECTED_ANCHOR)
cla_no("evidence-time-is-seen-before-the-grounding", make_claims(make_claim(evidence=[make_evidence(observed_at="2026-01-01", quote=None)])),
       "timestamp_requires_explicit_timezone", CLAIMS_OBSERVED)
cla_no("evidence-source-is-seen-before-the-time", make_claims(make_claim(evidence=[make_evidence(source_id=" ", observed_at="2026-01-01")])),
       "strict_text_invalid", CLAIMS_SOURCE)
# Calculations of the second version.
cla_no("calculation-on-a-supported-claim", make_claims(make_claim(True, calculations=[make_calculation()]), v2=True),
       "strict_computation_requires_inference", CLAIMS_CALCULATION_KIND)
for qualification in ("attributed",):
    cla_no(f"calculation-on-a-{qualification.replace('_', '-')}-claim", make_claims(make_claim(True, qualification=qualification, calculations=[make_calculation()]), v2=True),
           "strict_computation_requires_inference", CLAIMS_CALCULATION_KIND)
cla_no("calculation-on-a-claim-that-is-also-a-repeat", make_claims(make_claim(True), make_claim(True, calculations=[make_calculation()]), v2=True),
       "strict_computation_requires_inference", CLAIMS_CALCULATION_KIND)
cla_no("calculation-expected-is-blank", make_claims(make_claim(True), inference(True, calculations=[make_calculation(expected="  ")]), v2=True),
       "strict_text_invalid", CLAIMS_EXPECTED)
cla_no("calculation-unit-is-blank", make_claims(make_claim(True), inference(True, calculations=[make_calculation(unit="  ")]), v2=True),
       "strict_text_invalid", CLAIMS_UNIT)
cla_no("second-calculation-is-blank", make_claims(make_claim(True), inference(True, calculations=[make_calculation(), make_calculation(unit="\n")]), v2=True),
       "strict_text_invalid", CLAIMS_UNIT)
# What the shape refuses is refused before the reader's own rules apply.
cla_no("lacks-the-questions", drop(make_claims(), "questions"), "strict_schema_field_missing", CLAIMS_READ)
cla_no("has-an-extra-field", {**make_claims(), "extra": 1}, "strict_schema_unknown_field", CLAIMS_READ)
cla_no("no-question", make_claims(questions=[]), "strict_schema_array_bound", CLAIMS_READ)
cla_no("hundred-and-one-questions", make_claims(questions=[{"slug": f"q{number}", "original_id": "o", "question": "Q"} for number in range(101)]),
       "strict_schema_array_bound", CLAIMS_READ)
cla_no("hundred-and-one-claims", make_claims(*[make_claim(id=f"c{number}") for number in range(101)]), "strict_schema_array_bound", CLAIMS_READ)
cla_no("question-slug-is-not-an-identifier", make_claims(questions=[{**QUESTION, "slug": "a b"}]), "strict_schema_pattern_invalid", CLAIMS_READ)
cla_no("question-text-is-empty", make_claims(questions=[{**QUESTION, "question": ""}]), "strict_schema_string_bound", CLAIMS_READ)
cla_no("claim-id-is-empty", make_claims(make_claim(id="")), "strict_schema_string_bound", CLAIMS_READ)
cla_no("claim-qualification-is-unknown", make_claims(make_claim(qualification="probable")), "strict_schema_enum_invalid", CLAIMS_READ)
cla_no("claim-text-is-empty", make_claims(make_claim(text="")), "strict_schema_string_bound", CLAIMS_READ)
cla_no("claim-derivation-is-a-number", make_claims(make_claim(derivation=5)), "strict_schema_shape_invalid", CLAIMS_READ)
cla_no("claim-limitations-are-seventeen", make_claims(make_claim(limitations=["a"] * 17)), "strict_schema_array_bound", CLAIMS_READ)
cla_no("claim-premises-are-thirty-three", make_claims(make_claim(premises=[f"p{number}" for number in range(33)])), "strict_schema_array_bound", CLAIMS_READ)
cla_no("claim-evidence-is-seventeen", make_claims(make_claim(evidence=[make_evidence()] * 17)), "strict_schema_array_bound", CLAIMS_READ)
cla_no("evidence-capture-is-unknown", make_claims(make_claim(evidence=[make_evidence(capture="full")])), "strict_schema_enum_invalid", CLAIMS_READ)
cla_no("evidence-digest-is-short", make_claims(make_claim(evidence=[make_evidence(record_sha256="sha256:" + "1" * 63)])), "strict_schema_string_bound", CLAIMS_READ)
cla_no("evidence-digest-is-in-capitals", make_claims(make_claim(evidence=[make_evidence(record_sha256="sha256:" + "A" * 64)])),
       "strict_schema_pattern_invalid", CLAIMS_READ)
cla_no("evidence-source-over-256", make_claims(make_claim(evidence=[make_evidence(source_id="s" * 257)])), "strict_schema_string_bound", CLAIMS_READ)
cla_no("evidence-time-over-40-characters", make_claims(make_claim(evidence=[make_evidence(observed_at="2026-01-01T00:00:00.123456+00:00" + "0" * 9)])),
       "strict_schema_string_bound", CLAIMS_READ)
cla_no("evidence-quote-is-a-number", make_claims(make_claim(evidence=[make_evidence(quote=5)])), "strict_schema_shape_invalid", CLAIMS_READ)
cla_no("evidence-lacks-the-anchor", make_claims(make_claim(evidence=[drop(make_evidence(), "anchor")])), "strict_schema_field_missing", CLAIMS_READ)
cla_no("version-2-lacks-the-calculations", make_claims(make_claim(), v2=True), "strict_schema_field_missing", CLAIMS_READ)
cla_no("version-1-has-calculations", make_claims(make_claim(calculations=[])), "strict_schema_unknown_field", CLAIMS_READ)
cla_no("calculations-are-seventeen", make_claims(make_claim(True), inference(True, calculations=[make_calculation()] * 17), v2=True),
       "strict_schema_array_bound", CLAIMS_READ)
cla_no("calculation-pointer-is-not-a-pointer", make_claims(make_claim(True), inference(True, calculations=[make_calculation(pointer="/x")]), v2=True),
       "strict_schema_pattern_invalid", CLAIMS_READ)
cla_no("calculation-form-is-unknown", make_claims(make_claim(True), inference(True, calculations=[make_calculation(form="raw")]), v2=True),
       "strict_schema_enum_invalid", CLAIMS_READ)
cla_no("calculation-rounded-is-an-int", make_claims(make_claim(True), inference(True, calculations=[make_calculation(rounded=0)]), v2=True),
       "strict_schema_type_invalid", CLAIMS_READ)
cla_no("claim-holds-a-lone-surrogate", make_claims(make_claim(text="a\ud800")), interpreter_message("a\ud800"), DOC_ENCODE, raises="builtins.UnicodeEncodeError")
cla_no("question-holds-a-lone-surrogate", make_claims(questions=[{**QUESTION, "question": "\udfff"}]), interpreter_message("\udfff"), DOC_ENCODE,
       raises="builtins.UnicodeEncodeError")

# ----------------------------------------------------------------------------- review_document
REVIEW_SCHEMA_REQUIRE = "schema in {REVIEW_SCHEMA, REVIEW_SCHEMA_V2}"
REVIEW_RATIONALE = 'text(value["rationale"])'
REVIEW_TIME = 'timestamp(value["reviewed_at"])'
REVIEW_BASIS = 'observation["basis_id"] == value["basis_id"]'
REVIEW_CLAIM = 'observation["claim_id"] == value["claim_id"]'
REVIEW_POLICY_V3 = ('policy_document(value["snapshot"]["policy"])', 1)
REVIEW_POLICY = ('policy_document(value["snapshot"]["policy"])', 2)
REVIEW_SNAPSHOT_CLAIM = 'value["snapshot"]["claim"]["id"] == value["claim_id"]'
OTHER = "sha256:" + "2" * 64
COMPUTATION = {"schema_version": "evidence-computation-result/v1", "definition_id": H, "definition": {
    "version": "1.0", "arithmetic": {"mode": "exact", "precision": 28, "scale": None, "rounding": "ROUND_HALF_EVEN"},
    "clock": {"as_of": None, "timezone": "UTC", "ambiguous": "refuse", "nonexistent": "refuse", "search_days": 1},
    "tables": {}, "aggregations": {}, "graphs": {}, "invariants": {}, "cadence": {}},
    "configuration_id": H, "input_id": H, "engine_id": H,
    "clock": {"as_of": None, "timezone": {"name": "UTC", "provider": "system", "sha256": "a" * 64}, "schedules": []},
    "status": "passed", "sources": [], "records": [], "aggregations": {}, "graphs": {}, "invariants": [], "findings": [], "limits": [],
    "operations": 0, "lineage": {}, "result_id": H}


def rev(slug, value):
    CASES.value("review_document", slug, args=[value])


def rev_no(slug, value, message, guard, raises=INVALID, **kw):
    CASES.refusal("review_document", slug, args=[value], raises=raises, message=message, guard=guard, **kw)


def review_of(version, *steps):
    return put(make_review(version), *steps)


# What comes back is the canonical reading of the input, in each version.
rev("version-1", make_review(1))
rev("version-2", make_review(2))
rev("version-2-with-a-computation", review_of(2, "snapshot", "computation", COMPUTATION))
rev("version-1-verdicts-mixed", review_of(1, "verdicts", {"support": "pass", "source_suitability": "fail", "scope": "unknown", "time": "pass",
                                                          "units": "fail", "counterevidence": "unknown"}))
rev("version-1-rationale-at-4096", review_of(1, "rationale", "r" * 4096))
rev("version-1-observation-reasons-at-32", review_of(1, "observation", "reasons", [f"r{number}" for number in range(32)]))
rev("version-1-authentication-times-are-not-read", review_of(1, "generator", "authentication", {**AUTHENTICATION, "issued_at": "not a time",
                                                                                               "expires_at": "x" * 40}))
# The version-3 branch reads neither the rationale nor the time, and takes any reasons the contract allows.
rev("version-3-reads-no-rationale-no-time-and-any-allowed-reason", {**put(make_review3(), "observation", "reasons", [
    "strict_capture_insufficient", "strict_evidence_missing"]), "rationale": "   ", "reviewed_at": "not a time"})

# The version of the document decides what the reader is.
for slug, version in (("none", None), ("an-int", 1), ("policy-version", POLICY_V1_ID),
                      ("unknown-version", "evidence-strict-review/v4"), ("trailing-line-feed", REVIEW_V1_ID + "\n"), ("a-set", {"x"}),
                      ("version-3-with-a-trailing-line-feed", REVIEW_V3_ID + "\n")):
    rev_no(f"schema-is-{slug}", {**make_review(1), "schema_version": version}, UNSUPPORTED, REVIEW_SCHEMA_REQUIRE)
for slug, version in (("a-list", [REVIEW_V1_ID]), ("a-dict", {"a": 1})):
    rev_no(f"schema-is-{slug}-that-cannot-be-hashed", {**make_review(1), "schema_version": version},
           f"cannot use '{type(version).__name__}' as a set element (unhashable type: '{type(version).__name__}')", REVIEW_SCHEMA_REQUIRE,
           raises="builtins.TypeError", backstop=DOC_SET)
for slug, value in (("none", None), ("a-list", [make_review(1)]), ("empty", {})):
    rev_no(f"value-is-{slug}", value, UNSUPPORTED, REVIEW_SCHEMA_REQUIRE)

# The rationale, the time, and the bindings between the review and its observation and snapshot.
rev_no("rationale-is-blank", review_of(1, "rationale", "   "), "strict_text_invalid", REVIEW_RATIONALE)
for slug, stamp, message in (("without-a-zone", "2026-01-01T00:00:00", "timestamp_requires_explicit_timezone"),
                             ("with-a-space-for-the-t", "2026-01-01 00:00:00Z", "timestamp_requires_explicit_timezone"),
                             ("in-month-thirteen", "2026-13-01T00:00:00Z", "invalid_timestamp"),
                             ("at-minute-sixty", "2026-01-01T00:60:00Z", "invalid_timestamp")):
    rev_no(f"reviewed-{slug}", review_of(1, "reviewed_at", stamp), message, REVIEW_TIME)
rev_no("observation-binds-another-basis", review_of(1, "observation", "basis_id", OTHER), "strict_observation_binding_invalid", REVIEW_BASIS)
rev_no("observation-binds-another-claim", review_of(1, "observation", "claim_id", "other"), "strict_observation_binding_invalid", REVIEW_CLAIM)
rev_no("snapshot-holds-another-claim", review_of(1, "snapshot", "claim", make_claim(id="other")), "strict_snapshot_claim_mismatch", REVIEW_SNAPSHOT_CLAIM)
# The document is at the byte bound exactly, and is then refused for its snapshot claim: it was read in full.
rev_no("document-at-the-byte-bound-is-read-to-the-snapshot-claim", padded(put(make_review(2), "snapshot", "claim", make_claim(True, id="other")), MAX_BYTES),
       "strict_snapshot_claim_mismatch", REVIEW_SNAPSHOT_CLAIM)

# The order of the reader's own checks.
rev_no("rationale-is-seen-before-the-time", {**make_review(1), "rationale": " ", "reviewed_at": "2026-01-01"}, "strict_text_invalid", REVIEW_RATIONALE)
rev_no("time-is-seen-before-the-binding", {**make_review(1), "reviewed_at": "2026-01-01", "observation": {**make_review(1)["observation"], "basis_id": OTHER}},
       "timestamp_requires_explicit_timezone", REVIEW_TIME)
rev_no("rationale-is-seen-before-the-policy", {**make_review(1), "rationale": " ", "snapshot": {**make_review(1)["snapshot"], "policy": changed(claims_path="/abs")}},
       "strict_text_invalid", REVIEW_RATIONALE)
rev_no("binding-is-seen-before-the-policy", {**make_review(1), "observation": {**make_review(1)["observation"], "basis_id": OTHER},
                                             "snapshot": {**make_review(1)["snapshot"], "policy": changed(claims_path="/abs")}},
       "strict_observation_binding_invalid", REVIEW_BASIS)
rev_no("policy-is-seen-before-the-snapshot-claim", review_of(1, "snapshot", {**make_review(1)["snapshot"], "policy": changed(claims_path="/abs"),
                                                                              "claim": make_claim(id="other")}), UNSAFE_PATH, POLICY_CLAIMS_PATH)

# The policy inside the snapshot is read by the policy reader.
rev_no("snapshot-policy-claims-path-is-absolute", review_of(1, "snapshot", "policy", changed(claims_path="/claims.json")), UNSAFE_PATH,
       POLICY_CLAIMS_PATH)
rev_no("snapshot-policy-instruction-path-is-unsafe", review_of(1, "snapshot", "policy", changed(instructions={"../a.md": H})), UNSAFE_PATH,
       POLICY_INSTRUCTION_PATH)
rev_no("snapshot-policy-criterion-is-blank", review_of(1, "snapshot", "policy", changed(rubric=criteria(units="  "))), "strict_text_invalid", POLICY_CRITERION)
rev_no("snapshot-policy-is-version-2-in-a-version-1-review", review_of(1, "snapshot", "policy", POLICY_V2), "strict_schema_unknown_field", REVIEW_READ)
# What the shape refuses is refused before the reader's own rules apply.
rev_no("lacks-the-generator", drop(make_review(1), "generator"), "strict_schema_field_missing", REVIEW_READ)
rev_no("has-an-extra-field", {**make_review(1), "extra": 1}, "strict_schema_unknown_field", REVIEW_READ)
rev_no("version-1-snapshot-has-a-computation", review_of(1, "snapshot", "computation", None), "strict_schema_unknown_field", REVIEW_READ)
rev_no("version-2-snapshot-lacks-the-computation", drop(make_review(2), "snapshot", "computation"), "strict_schema_field_missing", REVIEW_READ)
rev_no("version-2-computation-is-not-a-result", review_of(2, "snapshot", "computation", {"status": "passed"}), "strict_schema_shape_invalid", REVIEW_READ)
rev_no("version-2-claim-lacks-the-calculations", review_of(2, "snapshot", "claim", make_claim()), "strict_schema_field_missing", REVIEW_READ)
rev_no("basis-is-short", review_of(1, "basis_id", "sha256:" + "1" * 63), "strict_schema_string_bound", REVIEW_READ)
rev_no("claim-id-is-not-an-identifier", review_of(1, "claim_id", "a b"), "strict_schema_pattern_invalid", REVIEW_READ)
rev_no("verdict-is-unknown", review_of(1, "verdicts", {**make_review(1)["verdicts"], "scope": "maybe"}), "strict_schema_enum_invalid", REVIEW_READ)
rev_no("verdict-is-missing", review_of(1, "verdicts", drop(make_review(1)["verdicts"], "time")), "strict_schema_field_missing", REVIEW_READ)
rev_no("rationale-is-empty", review_of(1, "rationale", ""), "strict_schema_string_bound", REVIEW_READ)
rev_no("reviewed-time-over-40-characters", review_of(1, "reviewed_at", "2026-01-01T00:00:00.123456+00:00" + "0" * 9), "strict_schema_string_bound", REVIEW_READ)
rev_no("authentication-role-is-not-the-generator", review_of(1, "generator", "authentication", {**AUTHENTICATION, "role": "evaluator"}),
       "strict_schema_constant_invalid", REVIEW_READ)
rev_no("authentication-signature-is-short", review_of(1, "generator", "authentication", {**AUTHENTICATION, "signature": "0" * 63}),
       "strict_schema_string_bound", REVIEW_READ)
rev_no("authentication-principal-over-256", review_of(1, "generator", "authentication", {**AUTHENTICATION, "principal": "p" * 257}),
       "strict_schema_string_bound", REVIEW_READ)
rev_no("generator-payload-names-another-version", review_of(1, "generator", "payload", "schema_version", "evidence-strict-authorship/v2"),
       "strict_schema_constant_invalid", REVIEW_READ)
rev_no("observation-reasons-over-32", review_of(1, "observation", "reasons", [f"r{number}" for number in range(33)]), "strict_schema_array_bound", REVIEW_READ)
rev_no("snapshot-metadata-is-a-list", review_of(1, "snapshot", "metadata", []), "strict_schema_type_invalid", REVIEW_READ)
rev_no("snapshot-claim-has-an-unknown-qualification", review_of(1, "snapshot", "claim", make_claim(qualification="probable")), "strict_schema_enum_invalid", REVIEW_READ)
rev_no("snapshot-holds-a-lone-surrogate", review_of(1, "snapshot", "metadata", {"a": "\ud800"}), interpreter_message("\ud800"), DOC_ENCODE,
       raises="builtins.UnicodeEncodeError")
# Version 3 is read by the dependency contract, in its own words, and then by the policy reader.
REVIEW3 = make_review3()
for slug, value, message in (("has-an-extra-field", {**REVIEW3, "extra": 1}, CONTRACT),
                             ("snapshot-claim-differs-from-the-material", put(REVIEW3, "snapshot", "claim", "id", "other"), "review_dependency_snapshot_invalid"),
                             ("basis-does-not-hash-to-its-id", put(REVIEW3, "dependency_basis", "target_claim_id", "other"), "review_dependency_basis_id_invalid"),
                             ("observation-names-an-unknown-reason", put(REVIEW3, "observation", "reasons", ["unknown_reason"]),
                              "review_dependency_observation_invalid"),
                             ("is-none", None, UNSUPPORTED)):
    rev_no(f"version-3-{slug}", value, message, REVIEW_SCHEMA_REQUIRE if value is None else DOC_DEPENDENCY,
           raises=INVALID if value is None else "builtins.ValueError")
rev_no("version-3-snapshot-policy-claims-path-is-absolute", put(REVIEW3, "snapshot", "policy", "claims_path", "/claims.json"), UNSAFE_PATH, POLICY_CLAIMS_PATH)


# ----------------------------------------------------------------------------- names without vectors
CASES.exclude("validate_shape", "defined-in: _core_shapes")
CASES.exclude("dependency_contract", "unencodable: returns the module object of a sibling script, which has no encoding")

# ----------------------------------------------------------------------------- ledger
# validate_shape moved to _core_shapes. Its vectors went with it, under the same ids.
MOVED = "moved to _core_shapes with the code it covers"
for vector_id in (
    'validate_shape:empty-schema-takes-none',
    'validate_shape:empty-schema-takes-true',
    'validate_shape:empty-schema-takes-zero',
    'validate_shape:empty-schema-takes-float',
    'validate_shape:empty-schema-takes-nan',
    'validate_shape:empty-schema-takes-bytes',
    'validate_shape:empty-schema-takes-tuple',
    'validate_shape:empty-schema-takes-set',
    'validate_shape:empty-schema-takes-empty-string',
    'validate_shape:empty-schema-takes-text',
    'validate_shape:empty-schema-takes-empty-list',
    'validate_shape:empty-schema-takes-empty-dict',
    'validate_shape:empty-schema-takes-nested',
    'validate_shape:schema-with-unknown-keywords-is-inert',
    'validate_shape:schema-key-order-is-not-significant',
    'validate_shape:properties-without-schema-version',
    'validate_shape:schema-version-without-a-constant',
    'validate_shape:schema-version-with-an-enum-is-no-dispatch',
    'validate_shape:schema-version-constant-of-an-unknown-contract',
    'validate_shape:schema-version-constant-set-is-looked-up-as-a-frozenset',
    'validate_shape:schema-version-constant-is-none',
    'validate_shape:schema-version-constant-of-a-contract-that-is-not-dispatched',
    'validate_shape:schema-is-list',
    'validate_shape:schema-is-none',
    'validate_shape:schema-is-text',
    'validate_shape:schema-is-int',
    'validate_shape:schema-is-tuple',
    'validate_shape:schema-is-set',
    'validate_shape:schema-is-bytes',
    'validate_shape:properties-is-none',
    'validate_shape:properties-is-list',
    'validate_shape:properties-is-text',
    'validate_shape:properties-is-int',
    'validate_shape:schema-version-is-none',
    'validate_shape:schema-version-is-list',
    'validate_shape:schema-version-is-text',
    'validate_shape:schema-version-is-int',
    'validate_shape:schema-version-is-true',
    'validate_shape:schema-version-constant-list-cannot-be-hashed',
    'validate_shape:schema-version-constant-dict-cannot-be-hashed',
    'validate_shape:schema-version-constant-bytearray-cannot-be-hashed',
    'validate_shape:dispatch-valid-inventory',
    'validate_shape:dispatch-valid-inventory-ignores-the-rest-of-the-schema',
    'validate_shape:producer-document-through-the-generic-walk',
    'validate_shape:producer-document-with-a-short-digest',
    'validate_shape:any-of-first-choice-matches',
    'validate_shape:any-of-second-choice-matches',
    'validate_shape:any-of-null-choice',
    'validate_shape:any-of-empty-schema-choice',
    'validate_shape:any-of-nested',
    'validate_shape:any-of-ignores-the-keywords-beside-it',
    'validate_shape:any-of-choice-by-bound',
    'validate_shape:any-of-first-match-wins-over-a-failing-later-choice',
    'validate_shape:any-of-choice-that-dispatches',
    'validate_shape:any-of-choice-after-a-dispatch-refusal',
    'validate_shape:any-of-choice-after-a-bound-refusal',
    'validate_shape:any-of-no-choice-matches',
    'validate_shape:any-of-empty',
    'validate_shape:any-of-bool-is-not-an-integer',
    'validate_shape:any-of-every-choice-has-a-different-reason',
    'validate_shape:any-of-dispatch-refusals-are-skipped',
    'validate_shape:any-of-in-a-property',
    'validate_shape:any-of-choice-is-none',
    'validate_shape:any-of-choice-has-an-unknown-type',
    'validate_shape:any-of-is-a-dict-so-its-keys-are-the-choices',
    'validate_shape:any-of-is-an-int',
    'validate_shape:any-of-choice-needs-an-unknown-type-after-an-earlier-refusal',
    'validate_shape:type-object-accepts-dict',
    'validate_shape:type-object-refuses-list',
    'validate_shape:type-object-refuses-string',
    'validate_shape:type-object-refuses-int',
    'validate_shape:type-object-refuses-true',
    'validate_shape:type-object-refuses-none',
    'validate_shape:type-array-refuses-dict',
    'validate_shape:type-array-accepts-list',
    'validate_shape:type-array-refuses-string',
    'validate_shape:type-array-refuses-int',
    'validate_shape:type-array-refuses-true',
    'validate_shape:type-array-refuses-none',
    'validate_shape:type-string-refuses-dict',
    'validate_shape:type-string-refuses-list',
    'validate_shape:type-string-accepts-string',
    'validate_shape:type-string-refuses-int',
    'validate_shape:type-string-refuses-true',
    'validate_shape:type-string-refuses-none',
    'validate_shape:type-integer-refuses-dict',
    'validate_shape:type-integer-refuses-list',
    'validate_shape:type-integer-refuses-string',
    'validate_shape:type-integer-accepts-int',
    'validate_shape:type-integer-refuses-true',
    'validate_shape:type-integer-refuses-float',
    'validate_shape:type-integer-refuses-none',
    'validate_shape:type-boolean-refuses-dict',
    'validate_shape:type-boolean-refuses-list',
    'validate_shape:type-boolean-refuses-string',
    'validate_shape:type-boolean-refuses-int',
    'validate_shape:type-boolean-accepts-true',
    'validate_shape:type-boolean-refuses-none',
    'validate_shape:type-null-refuses-dict',
    'validate_shape:type-null-refuses-list',
    'validate_shape:type-null-refuses-string',
    'validate_shape:type-null-refuses-int',
    'validate_shape:type-null-refuses-true',
    'validate_shape:type-null-accepts-none',
    'validate_shape:type-array-refuses-a-set',
    'validate_shape:type-object-refuses-a-list-of-pairs',
    'validate_shape:type-object-accepts-non-text-keys',
    'validate_shape:type-integer-accepts-a-huge-integer',
    'validate_shape:type-integer-accepts-a-negative-integer',
    'validate_shape:type-checked-before-the-constant',
    'validate_shape:type-checked-before-the-enum',
    'validate_shape:type-checked-before-the-constant-when-both-differ',
    'validate_shape:type-checked-before-the-enum-when-both-differ',
    'validate_shape:type-checked-before-the-bounds',
    'validate_shape:type-name-is-number',
    'validate_shape:type-name-is-float',
    'validate_shape:type-name-is-empty',
    'validate_shape:type-name-is-uppercase',
    'validate_shape:type-name-is-any',
    'validate_shape:type-name-is-trailing-space',
    'validate_shape:type-name-is-none',
    'validate_shape:type-name-is-true',
    'validate_shape:type-name-is-int',
    'validate_shape:type-name-is-a-list-that-cannot-be-hashed',
    'validate_shape:type-name-is-a-dict-that-cannot-be-hashed',
    'validate_shape:type-name-is-a-set-that-cannot-be-hashed',
    'validate_shape:type-is-looked-up-only-when-present',
    'validate_shape:const-equal-text',
    'validate_shape:const-equal-empty-text',
    'validate_shape:const-equal-int',
    'validate_shape:const-equal-float',
    'validate_shape:const-equal-true',
    'validate_shape:const-equal-false',
    'validate_shape:const-equal-none',
    'validate_shape:const-equal-list',
    'validate_shape:const-equal-dict',
    'validate_shape:const-equal-dict-in-other-order',
    'validate_shape:const-equal-bytes',
    'validate_shape:const-equal-decimal',
    'validate_shape:const-equal-lone-surrogate',
    'validate_shape:const-equal-set',
    'validate_shape:const-list-of-int-accepts-a-list-of-bool',
    'validate_shape:const-list-of-bool-accepts-a-list-of-int',
    'validate_shape:const-list-accepts-a-list-of-float',
    'validate_shape:const-dict-accepts-a-dict-of-bool',
    'validate_shape:const-negative-zero-float-accepts-zero-float',
    'validate_shape:const-tuple-accepts-only-a-tuple',
    'validate_shape:const-type-differs-true-for-one',
    'validate_shape:const-type-differs-one-for-true',
    'validate_shape:const-type-differs-false-for-zero',
    'validate_shape:const-type-differs-zero-for-false',
    'validate_shape:const-type-differs-float-for-int',
    'validate_shape:const-type-differs-decimal-for-int',
    'validate_shape:const-type-differs-int-for-decimal',
    'validate_shape:const-type-differs-set-for-frozenset',
    'validate_shape:const-type-differs-bytearray-for-bytes',
    'validate_shape:const-type-and-value-differ-text-for-int',
    'validate_shape:const-type-and-value-differ-int-for-text',
    'validate_shape:const-type-and-value-differ-none-for-false',
    'validate_shape:const-type-and-value-differ-false-for-none',
    'validate_shape:const-type-and-value-differ-dict-for-list',
    'validate_shape:const-type-and-value-differ-list-for-tuple',
    'validate_shape:const-value-differs-text',
    'validate_shape:const-value-differs-int',
    'validate_shape:const-value-differs-true-and-false',
    'validate_shape:const-value-differs-float-nan',
    'validate_shape:const-value-differs-list-length',
    'validate_shape:const-value-differs-dict-value',
    'validate_shape:const-value-differs-bytes',
    'validate_shape:const-value-differs-set',
    'validate_shape:const-checked-before-the-enum',
    'validate_shape:const-refused-though-the-enum-accepts',
    'validate_shape:const-checked-before-the-enum-when-both-differ',
    'validate_shape:const-checked-before-the-object-rules',
    'validate_shape:const-refused-though-the-bounds-accept',
    'validate_shape:const-in-a-property',
    'validate_shape:const-in-a-property-differs',
    'validate_shape:const-in-an-item-differs',
    'validate_shape:enum-has-text',
    'validate_shape:enum-has-none',
    'validate_shape:enum-has-list',
    'validate_shape:enum-has-dict',
    'validate_shape:enum-has-bytes',
    'validate_shape:enum-has-decimal',
    'validate_shape:enum-has-lone-surrogate',
    'validate_shape:enum-true-matches-one',
    'validate_shape:enum-one-matches-true',
    'validate_shape:enum-false-matches-zero',
    'validate_shape:enum-float-matches-int',
    'validate_shape:enum-int-matches-float',
    'validate_shape:enum-decimal-matches-int',
    'validate_shape:enum-negative-zero-matches-zero',
    'validate_shape:enum-text-is-searched-as-a-substring',
    'validate_shape:enum-text-matches-empty-text',
    'validate_shape:enum-tuple-of-options',
    'validate_shape:enum-list-matches-tuple-no',
    'validate_shape:enum-lacks-text',
    'validate_shape:enum-lacks-empty-options',
    'validate_shape:enum-lacks-case',
    'validate_shape:enum-lacks-tuple-for-list-option',
    'validate_shape:enum-lacks-nan',
    'validate_shape:enum-lacks-text-for-a-substring-enum',
    'validate_shape:enum-is-an-int',
    'validate_shape:enum-is-none',
    'validate_shape:enum-is-true',
    'validate_shape:enum-is-text-and-value-is-not',
    'validate_shape:enum-in-a-property',
    'validate_shape:enum-in-a-property-lacks',
    'validate_shape:enum-in-an-item-lacks',
    'validate_shape:enum-in-a-nullable-property',
    'validate_shape:enum-and-type-both-hold',
    'validate_shape:enum-refuses-after-the-type-holds',
    'validate_shape:enum-checked-before-the-object-rules',
    'validate_shape:enum-checked-before-the-string-rules',
    'validate_shape:required-all-present',
    'validate_shape:required-subset-of-the-keys',
    'validate_shape:required-empty-list',
    'validate_shape:required-absent',
    'validate_shape:required-as-a-set',
    'validate_shape:required-as-text-is-its-characters',
    'validate_shape:required-name-that-is-not-text',
    'validate_shape:required-many-fields',
    'validate_shape:required-one-missing',
    'validate_shape:required-other-key-present',
    'validate_shape:required-case-differs',
    'validate_shape:required-text-key-for-an-int-name',
    'validate_shape:required-last-of-many-missing',
    'validate_shape:required-checked-before-the-unknown-fields',
    'validate_shape:required-checked-before-the-bounds',
    'validate_shape:required-checked-before-the-property-schemas',
    'validate_shape:required-is-none',
    'validate_shape:required-holds-a-list',
    'validate_shape:properties-all-valid',
    'validate_shape:properties-some-absent',
    'validate_shape:properties-none-present',
    'validate_shape:properties-unknown-key-is-free-by-default',
    'validate_shape:properties-closed-and-known',
    'validate_shape:properties-closed-and-empty',
    'validate_shape:properties-open-explicitly',
    'validate_shape:properties-additional-is-zero-so-not-closed',
    'validate_shape:properties-additional-is-none-so-not-closed',
    'validate_shape:properties-additional-is-a-list-so-not-walked',
    'validate_shape:properties-additional-is-an-empty-dict',
    'validate_shape:properties-additional-schema-for-unknown-keys',
    'validate_shape:properties-additional-schema-is-not-used-for-known-keys',
    'validate_shape:properties-additional-schema-on-an-empty-object',
    'validate_shape:properties-additional-schema-for-hashed-values',
    'validate_shape:properties-non-text-keys-are-unknown-keys',
    'validate_shape:properties-property-schema-is-checked-only-for-present-keys',
    'validate_shape:properties-bool-key-is-the-int-key',
    'validate_shape:properties-nested-object',
    'validate_shape:properties-wrong-type',
    'validate_shape:properties-first-key-in-value-order-decides',
    'validate_shape:properties-first-key-in-value-order-decides-reversed',
    'validate_shape:properties-unknown-key-in-a-closed-object',
    'validate_shape:properties-case-differs-in-a-closed-object',
    'validate_shape:properties-non-text-key-in-a-closed-object',
    'validate_shape:properties-any-key-in-a-closed-object-without-properties',
    'validate_shape:properties-unknown-key-refused-before-known-keys-are-walked',
    'validate_shape:properties-additional-schema-refuses-an-unknown-key',
    'validate_shape:properties-additional-schema-refuses-a-short-digest',
    'validate_shape:properties-additional-schema-refuses-a-key-after-valid-ones',
    'validate_shape:properties-nested-wrong-type',
    'validate_shape:properties-nested-missing-field',
    'validate_shape:properties-missing-is-refused-before-an-unknown-key-is',
    'validate_shape:properties-property-schema-is-an-int',
    'validate_shape:properties-property-schema-is-none',
    'validate_shape:object-at-the-default-maximum',
    'validate_shape:object-one-over-the-default-maximum',
    'validate_shape:object-at-a-small-maximum',
    'validate_shape:object-one-over-a-small-maximum',
    'validate_shape:object-below-a-small-minimum',
    'validate_shape:object-empty-below-a-minimum-of-one',
    'validate_shape:object-at-a-small-minimum',
    'validate_shape:object-at-the-minimum-and-the-maximum',
    'validate_shape:object-minimum-above-maximum',
    'validate_shape:object-negative-maximum',
    'validate_shape:object-float-bounds',
    'validate_shape:object-float-maximum-below-the-size',
    'validate_shape:object-nan-maximum',
    'validate_shape:object-bound-checked-before-the-property-schemas',
    'validate_shape:object-bound-checked-after-the-unknown-fields',
    'validate_shape:object-maximum-is-text',
    'validate_shape:object-maximum-is-none',
    'validate_shape:object-minimum-is-text',
    'validate_shape:object-minimum-is-none',
    'validate_shape:array-empty',
    'validate_shape:array-at-the-default-maximum',
    'validate_shape:array-one-over-the-default-maximum',
    'validate_shape:array-at-a-small-maximum',
    'validate_shape:array-one-over-a-small-maximum',
    'validate_shape:array-at-a-small-minimum',
    'validate_shape:array-one-below-a-small-minimum',
    'validate_shape:array-at-the-minimum-and-the-maximum',
    'validate_shape:array-minimum-above-maximum',
    'validate_shape:array-negative-maximum',
    'validate_shape:array-float-bounds',
    'validate_shape:array-float-maximum-below-the-size',
    'validate_shape:array-nan-maximum',
    'validate_shape:array-a-tuple-is-not-walked-so-it-has-no-bound',
    'validate_shape:array-unique-items-is-ignored',
    'validate_shape:array-bound-checked-before-the-items',
    'validate_shape:array-nested-bound',
    'validate_shape:array-maximum-is-text',
    'validate_shape:array-maximum-is-none',
    'validate_shape:array-minimum-is-text',
    'validate_shape:items-all-valid',
    'validate_shape:items-empty-array-needs-no-valid-item',
    'validate_shape:items-any-schema-by-default',
    'validate_shape:items-nested-arrays',
    'validate_shape:items-objects',
    'validate_shape:items-dependency-contract-per-item',
    'validate_shape:items-with-an-any-of',
    'validate_shape:items-wrong-type',
    'validate_shape:items-first-bad-item-decides',
    'validate_shape:items-first-bad-item-decides-with-another-reason',
    'validate_shape:items-missing-field-in-the-second-item',
    'validate_shape:items-null-item',
    'validate_shape:items-nested-wrong-type',
    'validate_shape:items-bool-for-integer',
    'validate_shape:items-schema-is-none',
    'validate_shape:items-schema-is-a-list',
    'validate_shape:items-schema-is-not-read-for-an-empty-array',
    'validate_shape:string-empty',
    'validate_shape:string-at-the-default-maximum',
    'validate_shape:string-one-over-the-default-maximum',
    'validate_shape:string-at-a-small-maximum',
    'validate_shape:string-one-over-a-small-maximum',
    'validate_shape:string-length-counts-code-points-not-bytes',
    'validate_shape:string-length-counts-each-astral-character-once',
    'validate_shape:string-length-counts-combining-marks-separately',
    'validate_shape:string-length-counts-combining-marks-separately-over',
    'validate_shape:string-length-counts-a-crlf-as-two',
    'validate_shape:string-length-counts-a-crlf-as-two-over',
    'validate_shape:string-length-counts-a-lone-surrogate-once',
    'validate_shape:string-length-counts-a-lone-surrogate-once-over',
    'validate_shape:string-at-a-small-minimum',
    'validate_shape:string-one-below-a-small-minimum',
    'validate_shape:string-minimum-above-maximum',
    'validate_shape:string-negative-maximum',
    'validate_shape:string-float-bounds',
    'validate_shape:string-nan-maximum',
    'validate_shape:string-digest-one-short',
    'validate_shape:string-bounds-are-not-read-for-a-number',
    'validate_shape:string-bounds-are-not-read-for-bytes',
    'validate_shape:string-maximum-is-text',
    'validate_shape:string-maximum-is-none',
    'validate_shape:string-minimum-is-none',
    'validate_shape:pattern-unanchored-matches-inside',
    'validate_shape:pattern-anchored-both-ends',
    'validate_shape:pattern-empty-pattern-matches-anything',
    'validate_shape:pattern-anchored-dollar-accepts-a-trailing-lf',
    'validate_shape:pattern-strict-end-accepts-no-trailing-lf',
    'validate_shape:pattern-capital-z-accepts-no-trailing-lf',
    'validate_shape:pattern-lookahead-for-the-identity-shape',
    'validate_shape:pattern-inline-flag',
    'validate_shape:pattern-multiline-flag-matches-the-second-line',
    'validate_shape:pattern-dot-does-not-cross-a-line',
    'validate_shape:pattern-unicode-digit-class-matches-arabic-indic-digits',
    'validate_shape:pattern-ascii-flag-digit-class',
    'validate_shape:pattern-word-class-accepts-non-ascii-letters',
    'validate_shape:pattern-lone-surrogate-text',
    'validate_shape:pattern-is-not-read-for-a-number',
    'validate_shape:pattern-literal-does-not-occur',
    'validate_shape:pattern-anchored-both-ends-differs',
    'validate_shape:pattern-empty-text-for-a-plus',
    'validate_shape:pattern-strict-end-refuses-a-trailing-lf',
    'validate_shape:pattern-capital-z-refuses-a-trailing-lf',
    'validate_shape:pattern-trailing-cr-is-not-a-line-end',
    'validate_shape:pattern-digest-uppercase',
    'validate_shape:pattern-ascii-flag-refuses-arabic-indic-digits',
    'validate_shape:pattern-identity-leading-dot',
    'validate_shape:pattern-identity-embedded-space',
    'validate_shape:pattern-checked-after-the-length',
    'validate_shape:pattern-checked-after-the-enum',
    'validate_shape:pattern-in-a-property',
    'validate_shape:pattern-does-not-compile',
    'validate_shape:pattern-has-a-bad-repeat',
    'validate_shape:pattern-has-an-unknown-escape',
    'validate_shape:pattern-has-an-unbalanced-group',
    'validate_shape:pattern-is-an-int',
    'validate_shape:pattern-is-none',
    'validate_shape:integer-at-the-minimum',
    'validate_shape:integer-one-below-the-minimum',
    'validate_shape:integer-at-the-maximum',
    'validate_shape:integer-one-above-the-maximum',
    'validate_shape:integer-at-the-minimum-and-the-maximum',
    'validate_shape:integer-minimum-above-maximum',
    'validate_shape:integer-without-bounds',
    'validate_shape:integer-huge-within-huge-bounds',
    'validate_shape:integer-huge-above-huge-bounds',
    'validate_shape:integer-float-bounds',
    'validate_shape:integer-below-a-float-minimum',
    'validate_shape:integer-above-a-float-maximum',
    'validate_shape:integer-nan-minimum',
    'validate_shape:integer-infinite-bounds',
    'validate_shape:integer-above-an-infinite-negative-maximum',
    'validate_shape:bounds-are-not-read-for-true',
    'validate_shape:bounds-are-not-read-for-false',
    'validate_shape:bounds-are-not-read-for-a-float-below',
    'validate_shape:bounds-are-not-read-for-a-float-above',
    'validate_shape:bounds-are-not-read-for-nan',
    'validate_shape:bounds-are-not-read-for-a-decimal',
    'validate_shape:bounds-are-not-read-for-none',
    'validate_shape:bounds-are-not-read-for-text',
    'validate_shape:bounds-are-not-read-for-bytes',
    'validate_shape:bounds-that-are-not-numbers-are-not-read-for-a-float',
    'validate_shape:bounds-that-are-not-numbers-are-not-read-for-text',
    'validate_shape:bounds-that-are-not-numbers-are-not-read-for-a-bool',
    'validate_shape:integer-minimum-is-text',
    'validate_shape:integer-maximum-is-text',
    'validate_shape:integer-maximum-is-none',
    'validate_shape:integer-in-an-item-over',
    'validate_shape:integer-checked-after-the-enum',
    'validate_shape:integer-checked-after-the-constant',
    'validate_shape:nested-objects-twenty-deep',
    'validate_shape:nested-objects-twenty-deep-missing-field',
    'validate_shape:nested-objects-twenty-deep-unknown-field',
    'validate_shape:nested-arrays-50-deep',
    'validate_shape:nested-arrays-thirty-deep-bad-leaf',
    'validate_shape:nested-arrays-thirty-deep-over-a-bound',
    'validate_shape:nested-any-of-in-an-object-in-an-array',
    'validate_shape:policy-shape-accepts-a-policy',
    'validate_shape:policy-shape-lacks-a-field',
    'validate_shape:policy-shape-has-an-extra-field',
    'validate_shape:policy-shape-first-bad-field-in-document-order',
    'validate_shape:policy-shape-first-bad-field-in-document-order-reversed',
    'validate_shape:policy-shape-not-an-object',
):
    CASES.retire(vector_id, MOVED)
# When the dispatch moved, its call became _review_dependency_contract.validate(name, value), so these vectors name
# that line in _core_shapes. Each reason records the guard its line here named.
DISPATCHED = [["dependency_contract().validate(name, value)", None]]
for vector_id in (
    'validate_shape:dispatch-0-strict-policy-v2',
    'validate_shape:dispatch-1-strict-review-v3',
    'validate_shape:dispatch-2-strict-result-v3',
    'validate_shape:dispatch-3-strict-publication-v3',
    'validate_shape:dispatch-4-strict-review-status-v2',
    'validate_shape:dispatch-5-dependency-review-material-v1',
    'validate_shape:dispatch-6-review-dependency-basis-v1',
    'validate_shape:dispatch-7-review-producer-manifest-v1',
    'validate_shape:dispatch-8-review-producer-inventory-v1',
    'validate_shape:dispatch-inventory-unsorted-paths',
    'validate_shape:dispatch-inventory-extra-field',
    'validate_shape:dispatch-inventory-absolute-path',
    'validate_shape:dispatch-value-is-not-a-dict',
    'validate_shape:dispatch-value-none',
):
    CASES.retire(vector_id, f"{MOVED}; the guarded line changed in the move; guards were {json.dumps(DISPATCHED)}")


# document checks the shape twice, before and after reading the document back. With the checks inside validate_shape
# both were removed at once; with the first call removed the second refuses identically, so it is named as a backstop.
BACKSTOP_ADDED = {
    "document:object-with-129-keys-inside-a-second-version-review", "document:policy-field-has-the-wrong-type",
    "document:policy-assurance-is-unknown", "document:policy-identifier-is-too-long",
    "document:claims-evidence-quote-is-neither-text-nor-none", "document:claims-have-no-question",
    "document:claims-version-1-carry-a-version-2-field", "document:claims-version-2-lack-the-calculations",
    "document:review-version-2-lacks-the-computation",
}


def restate_moved_guards(why, table):
    """Restate vectors whose guard changed only because validate_shape moved; each reason records the old guard."""
    for (text, occurrence), vector_ids in table:
        for vector_id in vector_ids:
            backstops = "; backstops were []" if vector_id in BACKSTOP_ADDED else ""
            CASES.restate(vector_id, f"guards changed when code moved to _core_shapes: {why}; "
                                     f"guards were {json.dumps([[text, occurrence]])}{backstops}")


# A refusal that the shape checker raises for a reader named the checker's line, which is in _core_shapes now.
restate_moved_guards("the guard named a line that moved, and now names this stem's own expression on the refusal's path", (
    (('set(schema.get("required", [])) <= value.keys()', None), (
        'validate_document_shape:policy-lacks-a-field',
        'document:object-with-129-keys-in-a-second-version-review',
        'document:object-with-4096-keys-in-a-second-version-review',
        'document:policy-lacks-a-field',
        'document:claims-version-2-lack-the-calculations',
        'document:review-version-2-lacks-the-computation',
        'policy_document:lacks-a-field',
        'policy_document:rubric-lacks-a-criterion',
        'policy_document:rubric-lacks-its-identifier',
        'claims_document:lacks-the-questions',
        'claims_document:evidence-lacks-the-anchor',
        'claims_document:version-2-lacks-the-calculations',
        'review_document:lacks-the-generator',
        'review_document:version-2-snapshot-lacks-the-computation',
        'review_document:version-2-claim-lacks-the-calculations',
        'review_document:verdict-is-missing',
    )),
    (('not value.keys() - properties.keys()', None), (
        'validate_document_shape:policy-has-an-extra-field',
        'validate_document_shape:producer-extra-field',
        'document:policy-has-an-extra-field',
        'document:claims-version-1-carry-a-version-2-field',
        'policy_document:has-an-extra-field',
        'policy_document:rubric-has-an-extra-criterion',
        'policy_document:version-1-has-a-basis-mode',
        'claims_document:has-an-extra-field',
        'claims_document:version-1-has-calculations',
        'review_document:snapshot-policy-is-version-2-in-a-version-1-review',
        'review_document:has-an-extra-field',
        'review_document:version-1-snapshot-has-a-computation',
    )),
    (('re.search(schema["pattern"], value) is not None', None), (
        'validate_document_shape:policy-has-a-bad-identifier',
        'policy_document:policy-identifier-starts-with-a-dot',
        'policy_document:policy-identifier-ends-in-a-line-feed',
        'policy_document:instruction-digest-in-capitals',
        'claims_document:question-slug-is-not-an-identifier',
        'claims_document:evidence-digest-is-in-capitals',
        'claims_document:calculation-pointer-is-not-a-pointer',
        'review_document:claim-id-is-not-an-identifier',
    )),
    (('schema.get("minimum", value) <= value <= schema.get("maximum", value)', None), (
        'validate_document_shape:policy-age-over-the-bound',
        'policy_document:source-age-is-zero',
        'policy_document:source-age-is-one-over-a-year',
        'policy_document:review-age-is-one-over-a-year',
    )),
    (('value in schema["enum"]', None), (
        'validate_document_shape:policy-assurance-unknown',
        'document:policy-assurance-is-unknown',
        'policy_document:assurance-is-unknown',
        'claims_document:claim-qualification-is-unknown',
        'claims_document:evidence-capture-is-unknown',
        'claims_document:calculation-form-is-unknown',
        'review_document:verdict-is-unknown',
        'review_document:snapshot-claim-has-an-unknown-qualification',
    )),
    (('schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", 65536)', None), (
        'validate_document_shape:producer-digest-short',
        'document:policy-identifier-is-too-long',
        'document:shape-is-seen-before-the-canonical-bytes',
        'policy_document:policy-identifier-over-128',
        'policy_document:policy-identifier-empty',
        'policy_document:claims-path-empty',
        'policy_document:claims-path-over-1024',
        'policy_document:instruction-digest-too-short',
        'policy_document:criterion-empty',
        'policy_document:criterion-over-4096',
        'claims_document:question-text-is-empty',
        'claims_document:claim-id-is-empty',
        'claims_document:claim-text-is-empty',
        'claims_document:evidence-digest-is-short',
        'claims_document:evidence-source-over-256',
        'claims_document:evidence-time-over-40-characters',
        'review_document:basis-is-short',
        'review_document:rationale-is-empty',
        'review_document:reviewed-time-over-40-characters',
        'review_document:authentication-signature-is-short',
        'review_document:authentication-principal-over-256',
    )),
    (('dependency_contract().validate(name, value)', None), (
        'validate_document_shape:inventory-unsorted-paths',
        'validate_document_shape:inventory-empty-paths',
    )),
    (('value == schema["const"]', None), (
        'document:review-status-is-held-to-its-shape-first',
        'document:policy-has-another-version',
        'document:review-version-1-given-the-version-2-name',
        'review_document:authentication-role-is-not-the-generator',
        'review_document:generator-payload-names-another-version',
    )),
    (('schema.get("minProperties", 0) <= len(value) <= schema.get("maxProperties", 128)', None), (
        'document:object-with-129-keys-inside-a-second-version-review',
        'policy_document:no-instructions',
        'policy_document:seventeen-instructions',
    )),
    (('type(value) is kinds[schema["type"]]', None), (
        'document:policy-is-a-list',
        'document:policy-field-has-the-wrong-type',
        'policy_document:claims-path-is-not-text',
        'policy_document:instructions-is-a-list',
        'policy_document:criterion-is-not-text',
        'policy_document:human-review-is-an-int',
        'policy_document:source-age-is-a-float',
        'policy_document:review-age-is-true',
        'claims_document:calculation-rounded-is-an-int',
        'review_document:snapshot-metadata-is-a-list',
    )),
    (('require(False, "strict_schema_shape_invalid")', None), (
        'document:claims-evidence-quote-is-neither-text-nor-none',
        'claims_document:claim-with-an-empty-derivation-that-is-not-an-inference',
        'claims_document:evidence-with-an-empty-quote-and-no-anchor',
        'claims_document:evidence-anchored-with-an-empty-hint',
        'claims_document:claim-derivation-is-a-number',
        'claims_document:evidence-quote-is-a-number',
        'review_document:version-2-computation-is-not-a-result',
    )),
    (('schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", 4096)', None), (
        'document:claims-have-no-question',
        'claims_document:no-question',
        'claims_document:hundred-and-one-questions',
        'claims_document:hundred-and-one-claims',
        'claims_document:claim-limitations-are-seventeen',
        'claims_document:claim-premises-are-thirty-three',
        'claims_document:claim-evidence-is-seventeen',
        'claims_document:calculations-are-seventeen',
        'review_document:observation-reasons-over-32',
    )),
))
# The text guard occurred once more in validate_shape; with that gone it occurs once and has no occurrence number.
restate_moved_guards("the guard's text no longer occurs twice in the stem, so its occurrence number falls away", (
    (('isinstance(value, str)', 1), (
        'text:not-text-none',
        'text:not-text-int',
        'text:not-text-zero',
        'text:not-text-true',
        'text:not-text-float',
        'text:not-text-bytes',
        'text:not-text-bytearray',
        'text:not-text-list',
        'text:not-text-tuple',
        'text:not-text-dict',
        'text:not-text-set',
        'text:not-text-decimal',
        'text:not-text-path',
        'text:not-text-datetime',
        'text:not-text-empty-list',
        'identifier:not-text-none',
        'identifier:not-text-int',
        'identifier:not-text-true',
        'identifier:not-text-bytes',
        'identifier:not-text-list',
        'identifier:not-text-tuple',
        'identifier:not-text-dict',
        'identifier:not-text-float',
        'identifier:not-text-decimal',
        'identifier:not-text-path',
    )),
))
