"""Conformance cases for ``_strict_contract``: inputs and the intended outcome of each.

The stem holds the closed contracts for evidence policies, claim sets and independent reviews. It
reads nothing but its arguments and its sibling scripts, so every function has value vectors and
refusal vectors, and the sibling script that owns the dependency contracts is loaded and called as
the code does.

* ``text`` and ``identifier`` are the two text rules every field goes through.
* ``validate_shape`` is the generic checker. It keeps its own rules, which are not those of JSON
  Schema (``uniqueItems`` and ``$ref`` are ignored, an integer bound is checked only for an ``int``,
  a pattern is searched and not matched), so every keyword it reads has vectors at its limit and one
  past it. A schema whose ``schema_version`` constant names one of nine dependency contracts is
  handed to the sibling contract script, which refuses or accepts it in its own words.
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

# ----------------------------------------------------------------------------- guards
PROPERTIES_GET = ('schema.get("properties", {})', 1)
VERSION_GET = 'schema.get("properties", {}).get("schema_version", {})'
CONST_GET = 'schema.get("properties", {}).get("schema_version", {}).get("const")'
DISPATCH_SET = ('name in {POLICY_SCHEMA_V2, REVIEW_SCHEMA_V3, RESULT_SCHEMA_V3,\n'
                '            "evidence-strict-publication/v3", "evidence-strict-review-status/v2",\n'
                '            "research-dependency-review-material/v1", "evidence-review-dependency-basis/v1",\n'
                '            "evidence-review-producer-manifest/v1", "evidence-review-producer-inventory/v1"}')
DISPATCH = "dependency_contract().validate(name, value)"
ANY_OF = 'schema["anyOf"]'
NO_CHOICE = 'require(False, "strict_schema_shape_invalid")'
TYPE_OPERAND = 'type(value) is kinds[schema["type"]]'
KINDS_LOOKUP = 'kinds[schema["type"]]'
CONST_TYPE = 'type(value) is type(schema["const"])'
CONST_VALUE = 'value == schema["const"]'
ENUM = 'value in schema["enum"]'
REQUIRED = 'set(schema.get("required", [])) <= value.keys()'
UNKNOWN = "not value.keys() - properties.keys()"
OBJECT_BOUND = 'schema.get("minProperties", 0) <= len(value) <= schema.get("maxProperties", 128)'
ARRAY_BOUND = 'schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", 4096)'
STRING_BOUND = 'schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", 65536)'
PATTERN = 're.search(schema["pattern"], value) is not None'
PATTERN_CALL = 're.search(schema["pattern"], value)'
INTEGER_BOUND = 'schema.get("minimum", value) <= value <= schema.get("maximum", value)'
ITEMS = 'schema.get("items", {})'
TYPE_REASON = "strict_schema_type_invalid"
CONST_REASON = "strict_schema_constant_invalid"
ENUM_REASON = "strict_schema_enum_invalid"
MISSING_REASON = "strict_schema_field_missing"
UNKNOWN_REASON = "strict_schema_unknown_field"
OBJECT_REASON = "strict_schema_object_bound"
ARRAY_REASON = "strict_schema_array_bound"
STRING_REASON = "strict_schema_string_bound"
PATTERN_REASON = "strict_schema_pattern_invalid"
INTEGER_REASON = "strict_schema_integer_bound"
SHAPE_REASON = "strict_schema_shape_invalid"


def ok(slug, value, schema):
    CASES.value("validate_shape", slug, args=[value, schema])


def no(slug, value, schema, reason, guard, **kw):
    CASES.refusal("validate_shape", slug, args=[value, schema], raises=INVALID, message=reason, guard=guard, **kw)


# ----------------------------------------------------------------------------- an empty schema
# Nothing is asked of a value of a kind the checker does not walk.
for slug, item in (("none", None), ("true", True), ("false", False), ("zero", 0), ("float", 1.5), ("negative-zero", -0.0),
                   ("nan", float("nan")), ("infinity", float("inf")), ("bytes", b"\x00\xff"), ("bytearray", bytearray(b"x")),
                   ("decimal", Decimal("1.50")), ("tuple", (1, 2)), ("empty-tuple", ()), ("set", {1, 2}),
                   ("frozenset", frozenset({"a"})), ("date", datetime(2026, 1, 2).date()),
                   ("datetime", datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)), ("path", Path("a/b"))):
    ok(f"empty-schema-takes-{slug}", item, {})
ok("empty-schema-takes-empty-string", "", {})
ok("empty-schema-takes-text", "text\r\nwith\nline\rendings\tand é\U0001f600", {})
ok("empty-schema-takes-lone-surrogate", "\ud800", {})
ok("empty-schema-takes-empty-list", [], {})
ok("empty-schema-takes-empty-dict", {}, {})
ok("empty-schema-takes-int", 7, {})
ok("empty-schema-takes-huge-int", 10**1300, {})
ok("empty-schema-takes-nested", {"a": [1, {"b": [None, "x"]}], "c": {"d": {}}}, {})
ok("schema-with-unknown-keywords-is-inert", {"a": 1}, {"uniqueItems": True, "$ref": "#/nowhere", "format": "date", "x": 1})
ok("schema-key-order-is-not-significant", {"a": 1}, {"required": ["a"], "type": "object"})

# ----------------------------------------------------------------------------- schema_version constant lookup
ok("properties-without-schema-version", {"a": 1}, {"properties": {"a": {"type": "integer"}}})
ok("schema-version-without-a-constant", {"schema_version": "x"}, {"properties": {"schema_version": {"type": "string"}}})
ok("schema-version-with-an-enum-is-no-dispatch", {"schema_version": "a"}, {"properties": {"schema_version": {"enum": ["a", "b"]}}})
ok("schema-version-constant-of-an-unknown-contract", {"schema_version": "x/v1"},
   {"properties": {"schema_version": {"const": "x/v1"}}})
ok("schema-version-constant-set-is-looked-up-as-a-frozenset", {"schema_version": {"a"}}, {"properties": {"schema_version": {"const": {"a"}}}})
ok("schema-version-constant-that-is-a-number", {"schema_version": 1}, {"properties": {"schema_version": {"const": 1}}})
ok("schema-version-constant-is-none", {"schema_version": None}, {"properties": {"schema_version": {"const": None}}})
ok("schema-version-constant-near-a-dispatch-name", {"schema_version": "evidence-strict-policy/v1"},
   {"properties": {"schema_version": {"const": "evidence-strict-policy/v1"}}})
ok("schema-version-constant-differs-by-case", {"schema_version": "EVIDENCE-STRICT-POLICY/V2"},
   {"properties": {"schema_version": {"const": "EVIDENCE-STRICT-POLICY/V2"}}})
ok("schema-version-constant-of-a-contract-that-is-not-dispatched", {"schema_version": "evidence-review-producer/v1"},
   {"properties": {"schema_version": {"const": "evidence-review-producer/v1"}}})
ok("schema-version-constant-with-trailing-lf", {"schema_version": "evidence-strict-policy/v2\n"},
   {"properties": {"schema_version": {"const": "evidence-strict-policy/v2\n"}}})
for slug, schema in (("list", [1]), ("none", None), ("text", "properties"), ("int", 1), ("tuple", ()),
                     ("set", {"a"}), ("bytes", b"x")):
    CASES.refusal("validate_shape", f"schema-is-{slug}", args=[{}, schema], raises="builtins.AttributeError",
                  message=f"'{type(schema).__name__}' object has no attribute 'get'" if schema is not None
                  else "'NoneType' object has no attribute 'get'", guard=PROPERTIES_GET)
for slug, props in (("none", None), ("list", ["schema_version"]), ("text", "schema_version"), ("int", 1)):
    CASES.refusal("validate_shape", f"properties-is-{slug}", args=[{}, {"properties": props}], raises="builtins.AttributeError",
                  message=f"'{type(props).__name__}' object has no attribute 'get'" if props is not None
                  else "'NoneType' object has no attribute 'get'", guard=VERSION_GET)
for slug, version in (("none", None), ("list", ["const"]), ("text", "const"), ("int", 1), ("true", True)):
    CASES.refusal("validate_shape", f"schema-version-is-{slug}", args=[{}, {"properties": {"schema_version": version}}],
                  raises="builtins.AttributeError",
                  message=f"'{type(version).__name__}' object has no attribute 'get'" if version is not None
                  else "'NoneType' object has no attribute 'get'", guard=CONST_GET)
# The constant is looked up in a set of names, so a constant that cannot be hashed is refused there.
for slug, const in (("list", ["evidence-strict-policy/v2"]), ("dict", {"a": 1}), ("bytearray", bytearray(b"a"))):
    CASES.refusal("validate_shape", f"schema-version-constant-{slug}-cannot-be-hashed", args=[{}, {"properties": {"schema_version": {"const": const}}}],
                  raises="builtins.TypeError", message=f"cannot use '{type(const).__name__}' as a set element (unhashable type: '{type(const).__name__}')",
                  guard=DISPATCH_SET)

# ----------------------------------------------------------------------------- the nine dependency contracts
DEPENDENCY_NAMES = ("evidence-strict-policy/v2", "evidence-strict-review/v3", "evidence-strict-result/v3",
                    "evidence-strict-publication/v3", "evidence-strict-review-status/v2",
                    "research-dependency-review-material/v1", "evidence-review-dependency-basis/v1",
                    "evidence-review-producer-manifest/v1", "evidence-review-producer-inventory/v1")
INVENTORY = {"schema_version": "evidence-review-producer-inventory/v1", "paths": ["scripts/a.py"]}
for number, version in enumerate(DEPENDENCY_NAMES):
    # An empty value is refused by the sibling contract; the same stub schema with a name that is not dispatched accepts it.
    CASES.refusal("validate_shape", f"dispatch-{number}-{version.split('/')[0][9:][:30]}-{version.split('/')[1]}",
                  args=[{}, {"properties": {"schema_version": {"const": version}}}], raises="builtins.ValueError",
                  message="review_dependency_contract_invalid", guard=DISPATCH)
ok("dispatch-valid-inventory", INVENTORY, {"properties": {"schema_version": {"const": "evidence-review-producer-inventory/v1"}}})
ok("dispatch-valid-inventory-ignores-the-rest-of-the-schema", INVENTORY,
   {"type": "string", "properties": {"schema_version": {"const": "evidence-review-producer-inventory/v1"}}, "anyOf": [], "enum": []})
CASES.refusal("validate_shape", "dispatch-inventory-unsorted-paths", args=[{**INVENTORY, "paths": ["b", "a"]},
              {"properties": {"schema_version": {"const": "evidence-review-producer-inventory/v1"}}}], raises="builtins.ValueError",
              message="review_dependency_members_invalid", guard=DISPATCH)
CASES.refusal("validate_shape", "dispatch-inventory-extra-field", args=[{**INVENTORY, "extra": 1},
              {"properties": {"schema_version": {"const": "evidence-review-producer-inventory/v1"}}}], raises="builtins.ValueError",
              message="review_dependency_contract_invalid", guard=DISPATCH)
CASES.refusal("validate_shape", "dispatch-inventory-absolute-path", args=[{**INVENTORY, "paths": ["/etc/passwd"]},
              {"properties": {"schema_version": {"const": "evidence-review-producer-inventory/v1"}}}], raises="builtins.ValueError",
              message="review_dependency_member_path_invalid", guard=DISPATCH)
CASES.refusal("validate_shape", "dispatch-value-is-not-a-dict", args=[[1], {"properties": {"schema_version": {"const": "evidence-review-producer-inventory/v1"}}}],
              raises="builtins.ValueError", message="review_dependency_contract_invalid", guard=DISPATCH)
CASES.refusal("validate_shape", "dispatch-value-none", args=[None, {"properties": {"schema_version": {"const": "evidence-strict-policy/v2"}}}],
              raises="builtins.ValueError", message="review_dependency_contract_invalid", guard=DISPATCH)
# Not dispatched: a contract of the same family that the generic checker walks like any other schema.
ok("producer-document-through-the-generic-walk", {"schema_version": "evidence-review-producer/v1", "manifest_id": "sha256:" + "a" * 64},
   {"type": "object", "additionalProperties": False, "required": ["schema_version", "manifest_id"],
    "properties": {"schema_version": {"const": "evidence-review-producer/v1"},
                   "manifest_id": {"type": "string", "pattern": "^sha256:[0-9a-f]{64}$", "minLength": 71, "maxLength": 71}}})
no("producer-document-with-a-short-digest", {"schema_version": "evidence-review-producer/v1", "manifest_id": "sha256:" + "a" * 63},
   {"type": "object", "additionalProperties": False, "required": ["schema_version", "manifest_id"],
    "properties": {"schema_version": {"const": "evidence-review-producer/v1"},
                   "manifest_id": {"type": "string", "pattern": "^sha256:[0-9a-f]{64}$", "minLength": 71, "maxLength": 71}}},
   STRING_REASON, STRING_BOUND)

# ----------------------------------------------------------------------------- anyOf
ok("any-of-first-choice-matches", "a", {"anyOf": [{"type": "string"}, {"type": "integer"}]})
ok("any-of-second-choice-matches", 5, {"anyOf": [{"type": "string"}, {"type": "integer"}]})
ok("any-of-null-choice", None, {"anyOf": [{"type": "string", "minLength": 1}, {"type": "null"}]})
ok("any-of-single-choice", {"a": 1}, {"anyOf": [{"type": "object"}]})
ok("any-of-empty-schema-choice", 5, {"anyOf": [{"type": "string"}, {}]})
ok("any-of-nested", 5, {"anyOf": [{"anyOf": [{"type": "string"}, {"anyOf": [{"type": "boolean"}, {"type": "integer"}]}]}]})
ok("any-of-ignores-the-keywords-beside-it", 5, {"type": "string", "anyOf": [{"type": "integer"}]})
ok("any-of-ignores-a-constant-beside-it", 5, {"const": "x", "enum": [], "required": ["a"], "anyOf": [{}]})
ok("any-of-choice-by-bound", "ab", {"anyOf": [{"type": "string", "maxLength": 1}, {"type": "string", "minLength": 2}]})
ok("any-of-choice-by-pattern", "b", {"anyOf": [{"type": "string", "pattern": "^a$"}, {"type": "string", "pattern": "^b$"}]})
ok("any-of-choice-by-constant", 2, {"anyOf": [{"const": 1}, {"const": 2}]})
ok("any-of-choice-by-enum", "z", {"anyOf": [{"enum": ["a"]}, {"enum": ["z"]}]})
ok("any-of-choice-by-required-field", {"b": 1}, {"anyOf": [{"required": ["a"]}, {"required": ["b"]}]})
ok("any-of-nullable-object", {"a": 1}, {"anyOf": [{"type": "object", "additionalProperties": False, "properties": {"a": {"type": "integer"}}}, {"type": "null"}]})
ok("any-of-first-match-wins-over-a-failing-later-choice", 1, {"anyOf": [{}, {"type": "string"}]})
ok("any-of-choice-that-dispatches", INVENTORY, {"anyOf": [{"type": "string"}, {"properties": {"schema_version": {"const": "evidence-review-producer-inventory/v1"}}}]})
ok("any-of-choice-after-a-dispatch-refusal", {}, {"anyOf": [{"properties": {"schema_version": {"const": "evidence-strict-policy/v2"}}}, {}]})
ok("any-of-choice-after-a-bound-refusal", "x" * 10, {"anyOf": [{"type": "string", "maxLength": 3}, {"type": "string", "maxLength": 10}]})
no("any-of-no-choice-matches", 1.5, {"anyOf": [{"type": "string"}, {"type": "integer"}]}, SHAPE_REASON, NO_CHOICE)
no("any-of-empty", 1, {"anyOf": []}, SHAPE_REASON, NO_CHOICE)
no("any-of-empty-with-a-matching-keyword-beside-it", 1, {"type": "integer", "anyOf": []}, SHAPE_REASON, NO_CHOICE)
no("any-of-single-failing-choice", "a", {"anyOf": [{"type": "integer"}]}, SHAPE_REASON, NO_CHOICE)
no("any-of-nested-failing", None, {"anyOf": [{"anyOf": [{"type": "string"}]}, {"anyOf": [{"type": "integer"}]}]}, SHAPE_REASON, NO_CHOICE)
no("any-of-bool-is-not-an-integer", True, {"anyOf": [{"type": "integer"}, {"type": "string"}]}, SHAPE_REASON, NO_CHOICE)
no("any-of-every-choice-has-a-different-reason", {"a": 1}, {"anyOf": [{"type": "string"}, {"const": 1}, {"enum": [2]}, {"required": ["b"]},
                                                                    {"additionalProperties": False}, {"maxProperties": 0}]}, SHAPE_REASON, NO_CHOICE)
no("any-of-dispatch-refusals-are-skipped", {}, {"anyOf": [{"properties": {"schema_version": {"const": "evidence-strict-policy/v2"}}},
                                                             {"properties": {"schema_version": {"const": "evidence-review-producer-inventory/v1"}}}]},
   SHAPE_REASON, NO_CHOICE)
no("any-of-in-a-property", {"a": 1.5}, {"properties": {"a": {"anyOf": [{"type": "string"}, {"type": "integer"}]}}}, SHAPE_REASON, NO_CHOICE)
no("any-of-in-an-item", [1, "a", None], {"items": {"anyOf": [{"type": "string"}, {"type": "integer"}]}}, SHAPE_REASON, NO_CHOICE)
# Only a refusal is skipped: a choice that is not a schema, or an input the checker cannot handle, escapes.
CASES.refusal("validate_shape", "any-of-choice-is-none", args=[1, {"anyOf": [None]}], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=PROPERTIES_GET)
CASES.refusal("validate_shape", "any-of-choice-is-a-list", args=[1, {"anyOf": [[]]}], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard=PROPERTIES_GET)
CASES.refusal("validate_shape", "any-of-choice-has-an-unknown-type", args=[1, {"anyOf": [{"type": "number"}]}],
              raises="builtins.KeyError", message="'number'", guard=KINDS_LOOKUP)
CASES.refusal("validate_shape", "any-of-is-a-dict-so-its-keys-are-the-choices", args=[1, {"anyOf": {"type": "integer"}}],
              raises="builtins.AttributeError", message="'str' object has no attribute 'get'", guard=PROPERTIES_GET)
CASES.refusal("validate_shape", "any-of-is-an-int", args=[1, {"anyOf": 5}], raises="builtins.TypeError",
              message="'int' object is not iterable", guard=ANY_OF)
CASES.refusal("validate_shape", "any-of-is-none", args=[1, {"anyOf": None}], raises="builtins.TypeError",
              message="'NoneType' object is not iterable", guard=ANY_OF)
CASES.refusal("validate_shape", "any-of-choice-needs-an-unknown-type-after-an-earlier-refusal", args=[1, {"anyOf": [{"type": "string"}, {"type": "float"}]}],
              raises="builtins.KeyError", message="'float'", guard=KINDS_LOOKUP)

# ----------------------------------------------------------------------------- type
KINDS = {"object": {"a": 1}, "array": [1], "string": "a", "integer": 1, "boolean": True, "null": None}
SAMPLES = (("dict", {"a": 1}), ("empty-dict", {}), ("list", [1]), ("empty-list", []), ("tuple", (1,)), ("string", "a"),
           ("empty-string", ""), ("int", 1), ("zero", 0), ("true", True), ("false", False), ("float", 1.0), ("none", None),
           ("bytes", b"a"), ("decimal", Decimal("1")), ("set", {1}))
for kind, example in KINDS.items():
    for slug, item in SAMPLES:
        schema = {"type": kind}
        if type(item) is type(example) or (kind == "object" and type(item) is dict) or (kind == "array" and type(item) is list) \
                or (kind == "string" and type(item) is str) or (kind == "integer" and type(item) is int) \
                or (kind == "boolean" and type(item) is bool) or (kind == "null" and item is None):
            ok(f"type-{kind}-accepts-{slug}", item, schema)
        else:
            no(f"type-{kind}-refuses-{slug}", item, schema, TYPE_REASON, TYPE_OPERAND)
no("type-integer-refuses-an-integral-float", 3.0, {"type": "integer"}, TYPE_REASON, TYPE_OPERAND)
no("type-integer-refuses-a-huge-float", 1e22, {"type": "integer"}, TYPE_REASON, TYPE_OPERAND)
no("type-boolean-refuses-one", 1, {"type": "boolean"}, TYPE_REASON, TYPE_OPERAND)
no("type-string-refuses-bytes-that-spell-text", b"abc", {"type": "string"}, TYPE_REASON, TYPE_OPERAND)
no("type-array-refuses-a-set", {1}, {"type": "array"}, TYPE_REASON, TYPE_OPERAND)
no("type-object-refuses-a-list-of-pairs", [("a", 1)], {"type": "object"}, TYPE_REASON, TYPE_OPERAND)
ok("type-object-accepts-non-text-keys", {1: "a", (2, 3): "b", None: "c"}, {"type": "object"})
ok("type-integer-accepts-a-huge-integer", 10**1300, {"type": "integer"})
ok("type-integer-accepts-a-negative-integer", -(10**30), {"type": "integer"})
no("type-checked-before-the-constant", "x", {"type": "integer", "const": "x"}, TYPE_REASON, TYPE_OPERAND)
no("type-checked-before-the-enum", "x", {"type": "integer", "enum": ["x"]}, TYPE_REASON, TYPE_OPERAND)
no("type-checked-before-the-constant-when-both-differ", "x", {"type": "integer", "const": "y"}, TYPE_REASON, TYPE_OPERAND)
no("type-checked-before-the-enum-when-both-differ", "x", {"type": "integer", "enum": ["y"]}, TYPE_REASON, TYPE_OPERAND)
no("type-checked-before-the-bounds", "x" * 10, {"type": "integer", "maxLength": 1}, TYPE_REASON, TYPE_OPERAND)
for slug, kind in (("number", "number"), ("float", "float"), ("empty", ""), ("uppercase", "String"), ("any", "any"),
                   ("trailing-space", "string "), ("none", None), ("true", True), ("int", 1)):
    CASES.refusal("validate_shape", f"type-name-is-{slug}", args=["a", {"type": kind}], raises="builtins.KeyError",
                  message=repr(kind), guard=KINDS_LOOKUP)
for slug, kind in (("list", ["string"]), ("dict", {"a": 1}), ("set", {"string"})):
    CASES.refusal("validate_shape", f"type-name-is-a-{slug}-that-cannot-be-hashed", args=["a", {"type": kind}],
                  raises="builtins.TypeError", message=f"cannot use '{type(kind).__name__}' as a dict key (unhashable type: '{type(kind).__name__}')",
                  guard=KINDS_LOOKUP)
ok("type-is-looked-up-only-when-present", "a", {"minLength": 1})

# ----------------------------------------------------------------------------- const
for slug, item, const in (("text", "a", "a"), ("empty-text", "", ""), ("int", 1, 1), ("zero", 0, 0), ("negative", -1, -1),
                          ("float", 1.5, 1.5), ("float-zero", 0.0, 0.0), ("true", True, True), ("false", False, False), ("none", None, None),
                          ("list", [1, 2], [1, 2]), ("empty-list", [], []), ("dict", {"a": 1}, {"a": 1}),
                          ("dict-in-other-order", {"a": 1, "b": 2}, {"b": 2, "a": 1}), ("empty-dict", {}, {}),
                          ("bytes", b"a", b"a"), ("tuple", (1, 2), (1, 2)), ("decimal", Decimal("1.0"), Decimal("1.0")),
                          ("text-with-line-endings", "a\r\nb\nc", "a\r\nb\nc"), ("non-ascii", "café\U0001f600", "café\U0001f600"),
                          ("lone-surrogate", "\ud800", "\ud800"), ("huge-int", 10**1300, 10**1300), ("nested", {"a": [1, {"b": None}]}, {"a": [1, {"b": None}]}),
                          ("set", {1, 2}, {2, 1}), ("frozenset", frozenset({1}), frozenset({1}))):
    ok(f"const-equal-{slug}", item, {"const": const})
# A container is compared by equality only, so the kinds inside it are not distinguished.
ok("const-list-of-int-accepts-a-list-of-bool", [True], {"const": [1]})
ok("const-list-of-bool-accepts-a-list-of-int", [1, 0], {"const": [True, False]})
ok("const-list-accepts-a-list-of-float", [1.0], {"const": [1]})
ok("const-dict-accepts-a-dict-of-bool", {"a": True}, {"const": {"a": 1}})
ok("const-negative-zero-float-accepts-zero-float", -0.0, {"const": 0.0})
ok("const-tuple-accepts-only-a-tuple", (1,), {"const": (1,)})
for slug, item, const in (("true-for-one", True, 1), ("one-for-true", 1, True), ("false-for-zero", False, 0), ("zero-for-false", 0, False),
                          ("float-for-int", 1.0, 1), ("int-for-float", 1, 1.0), ("zero-float-for-zero", 0.0, 0), ("zero-for-zero-float", 0, 0.0),
                          ("negative-zero-float-for-zero", -0.0, 0), ("decimal-for-int", Decimal("1"), 1), ("int-for-decimal", 1, Decimal("1")), ("decimal-for-float", Decimal("0.5"), 0.5),
                          ("set-for-frozenset", {1}, frozenset({1})),
                          ("frozenset-for-set", frozenset({1}), {1}), ("bytearray-for-bytes", bytearray(b"a"), b"a"),
                          ("bytes-for-bytearray", b"a", bytearray(b"a"))):
    no(f"const-type-differs-{slug}", item, {"const": const}, CONST_REASON, CONST_TYPE)
# The types differ and the values differ too: the type check refuses first, and the value check would refuse the same way.
for slug, item, const in (("text-for-int", "1", 1), ("int-for-text", 1, "1"), ("none-for-false", None, False), ("false-for-none", False, None),
                          ("none-for-zero", None, 0), ("text-for-none", "", None), ("dict-for-list", {}, []), ("list-for-dict", [], {}),
                          ("bytes-for-text", b"a", "a"), ("list-for-tuple", [1], (1,)), ("tuple-for-list", (1,), [1])):
    no(f"const-type-and-value-differ-{slug}", item, {"const": const}, CONST_REASON, CONST_TYPE, backstop=CONST_VALUE)
for slug, item, const in (("text", "a", "b"), ("text-case", "a", "A"), ("text-trailing-space", "a", "a "), ("text-trailing-lf", "a", "a\n"),
                          ("text-crlf", "a\r\n", "a\n"), ("text-empty", "", " "), ("text-composed-and-decomposed", "é", "é"),
                          ("text-lone-surrogate", "\ud800", "\udfff"), ("int", 1, 2), ("int-off-by-one", 10**30, 10**30 + 1), ("zero-and-one", 0, 1),
                          ("true-and-false", True, False), ("float", 1.5, 2.5), ("float-nan", float("nan"), float("nan")),
                          ("float-zero-signs", 0.0, 0.5), ("list-length", [1], [1, 2]), ("list-order", [1, 2], [2, 1]),
                          ("dict-value", {"a": 1}, {"a": 2}), ("dict-key", {"a": 1}, {"b": 1}), ("dict-extra-key", {"a": 1, "b": 2}, {"a": 1}),
                          ("list-nested", [[1]], [[2]]), ("bytes", b"a", b"b"), ("decimal-scale", Decimal("1.0"), Decimal("2.0")),
                          ("tuple", (1,), (2,)), ("set", {1}, {2}), ("empty-and-one-key", {}, {"a": 1})):
    no(f"const-value-differs-{slug}", item, {"const": const}, CONST_REASON, CONST_VALUE)
ok("const-checked-before-the-enum", "a", {"const": "a", "enum": ["a"]})
no("const-refused-though-the-enum-accepts", "a", {"const": "b", "enum": ["a"]}, CONST_REASON, CONST_VALUE)
no("const-checked-before-the-enum-when-both-differ", "a", {"const": "b", "enum": ["c"]}, CONST_REASON, CONST_VALUE)
no("const-checked-before-the-object-rules", {"a": 1}, {"const": {"a": 2}, "required": ["b"], "maxProperties": 0}, CONST_REASON, CONST_VALUE)
no("const-refused-though-the-bounds-accept", "a", {"const": "b", "maxLength": 5}, CONST_REASON, CONST_VALUE)
ok("const-in-a-property", {"a": "x"}, {"properties": {"a": {"const": "x"}}})
no("const-in-a-property-differs", {"a": "y"}, {"properties": {"a": {"const": "x"}}}, CONST_REASON, CONST_VALUE)
no("const-in-an-item-differs", ["x", "y"], {"items": {"const": "x"}}, CONST_REASON, CONST_VALUE)

# ----------------------------------------------------------------------------- enum
for slug, item, options in (("text", "a", ["a", "b"]), ("last", "b", ["a", "b"]), ("one-option", "a", ["a"]), ("int", 2, [1, 2, 3]),
                            ("none", None, ["a", None]), ("true", True, [False, True]), ("list", [1], [[1], [2]]), ("dict", {"a": 1}, [{"a": 1}]),
                            ("empty-text", "", [""]), ("float", 1.5, [1.5]), ("bytes", b"a", [b"a"]), ("decimal", Decimal("1"), [Decimal("1")]),
                            ("tuple-option", (1,), [(1,)]), ("set-in-a-set-option", {1}, [{1}]), ("lone-surrogate", "\ud800", ["\ud800"]),
                            ("non-ascii", "é", ["é"]), ("text-with-crlf", "a\r\nb", ["a\r\nb"]), ("huge-int", 10**1300, [10**1300])):
    ok(f"enum-has-{slug}", item, {"enum": options})
# Membership is by equality, so the kind of the value is not distinguished.
ok("enum-true-matches-one", True, {"enum": [1]})
ok("enum-one-matches-true", 1, {"enum": [True]})
ok("enum-false-matches-zero", False, {"enum": [0]})
ok("enum-float-matches-int", 1.0, {"enum": [1]})
ok("enum-int-matches-float", 2, {"enum": [2.0]})
ok("enum-decimal-matches-int", Decimal("3"), {"enum": [3]})
ok("enum-negative-zero-matches-zero", -0.0, {"enum": [0]})
ok("enum-text-is-searched-as-a-substring", "ab", {"enum": "xaby"})
ok("enum-text-matches-empty-text", "", {"enum": "abc"})
ok("enum-dict-enum-looks-at-its-keys", "a", {"enum": {"a": 1}})
ok("enum-tuple-of-options", "b", {"enum": ("a", "b")})
ok("enum-set-of-options", "b", {"enum": {"a", "b"}})
ok("enum-list-matches-tuple-no", [1], {"enum": [[1]]})
for slug, item, options in (("text", "c", ["a", "b"]), ("empty-options", "a", []), ("case", "A", ["a"]), ("trailing-space", "a ", ["a"]),
                            ("trailing-lf", "a\n", ["a"]), ("int", 4, [1, 2, 3]), ("none", None, ["a"]), ("false", False, [True, 2]),
                            ("list", [3], [[1], [2]]), ("dict", {"a": 2}, [{"a": 1}]), ("tuple-for-list-option", (1,), [[1]]),
                            ("list-for-tuple-option", [1], [(1,)]), ("empty-text", "", ["a"]), ("nan", float("nan"), [float("nan")]),
                            ("text-longer-than-the-option", "abc", ["ab"]), ("decimal-scale", Decimal("1.0"), [Decimal("2")]),
                            ("one-for-text-one", 1, ["1"]), ("bytes-for-text", b"a", ["a"]), ("lone-surrogate", "\ud800", ["\udfff"]),
                            ("set", {1}, [{2}]), ("text-for-a-substring-enum", "xz", "xaby"), ("none-for-text-enum", "q", "abc")):
    no(f"enum-lacks-{slug}", item, {"enum": options}, ENUM_REASON, ENUM)
CASES.refusal("validate_shape", "enum-is-an-int", args=["a", {"enum": 5}], raises="builtins.TypeError",
              message="argument of type 'int' is not a container or iterable", guard=ENUM)
CASES.refusal("validate_shape", "enum-is-none", args=["a", {"enum": None}], raises="builtins.TypeError",
              message="argument of type 'NoneType' is not a container or iterable", guard=ENUM)
CASES.refusal("validate_shape", "enum-is-true", args=["a", {"enum": True}], raises="builtins.TypeError",
              message="argument of type 'bool' is not a container or iterable", guard=ENUM)
CASES.refusal("validate_shape", "enum-is-text-and-value-is-not", args=[1, {"enum": "abc"}], raises="builtins.TypeError",
              message="'in <string>' requires string as left operand, not int", guard=ENUM)
ok("enum-in-a-property", {"a": "x"}, {"properties": {"a": {"enum": ["x", "y"]}}})
no("enum-in-a-property-lacks", {"a": "z"}, {"properties": {"a": {"enum": ["x", "y"]}}}, ENUM_REASON, ENUM)
no("enum-in-an-item-lacks", ["x", "z"], {"items": {"enum": ["x"]}}, ENUM_REASON, ENUM)
no("enum-in-a-nullable-property", {"a": None}, {"properties": {"a": {"enum": ["x"]}}}, ENUM_REASON, ENUM)
ok("enum-and-type-both-hold", "a", {"type": "string", "enum": ["a"]})
no("enum-refuses-after-the-type-holds", "b", {"type": "string", "enum": ["a"]}, ENUM_REASON, ENUM)
no("enum-checked-before-the-object-rules", {"a": 1}, {"enum": [{"a": 2}], "required": ["a"], "maxProperties": 5}, ENUM_REASON, ENUM)
no("enum-checked-before-the-string-rules", "abc", {"enum": ["xyz"], "maxLength": 1}, ENUM_REASON, ENUM)

# ----------------------------------------------------------------------------- objects: required fields
ok("required-all-present", {"a": 1, "b": 2}, {"required": ["a", "b"]})
ok("required-subset-of-the-keys", {"a": 1, "b": 2, "c": 3}, {"required": ["b"]})
ok("required-empty-list", {}, {"required": []})
ok("required-absent", {"a": 1}, {})
ok("required-as-a-tuple", {"a": 1}, {"required": ("a",)})
ok("required-as-a-set", {"a": 1, "b": 2}, {"required": {"a", "b"}})
ok("required-with-a-repeated-name", {"a": 1}, {"required": ["a", "a", "a"]})
ok("required-as-text-is-its-characters", {"a": 1, "b": 2}, {"required": "ab"})
ok("required-as-a-dict-is-its-keys", {"a": 1}, {"required": {"a": 0}})
ok("required-name-that-is-not-text", {1: "a"}, {"required": [1]})
ok("required-true-matches-key-one", {1: "a"}, {"required": [True]})
ok("required-non-ascii-names", {"é": 1, "\U0001f600": 2, "a\r\nb": 3}, {"required": ["é", "\U0001f600", "a\r\nb"]})
ok("required-lone-surrogate-name", {"\ud800": 1}, {"required": ["\ud800"]})
ok("required-many-fields", {f"k{number}": number for number in range(128)}, {"required": [f"k{number}" for number in range(128)]})
ok("required-field-with-a-null-value", {"a": None}, {"required": ["a"]})
no("required-one-missing", {"a": 1}, {"required": ["a", "b"]}, MISSING_REASON, REQUIRED)
no("required-all-missing", {}, {"required": ["a"]}, MISSING_REASON, REQUIRED)
no("required-other-key-present", {"b": 1}, {"required": ["a"]}, MISSING_REASON, REQUIRED)
no("required-case-differs", {"A": 1}, {"required": ["a"]}, MISSING_REASON, REQUIRED)
no("required-trailing-space-differs", {"a ": 1}, {"required": ["a"]}, MISSING_REASON, REQUIRED)
no("required-line-ending-differs", {"a\r\n": 1}, {"required": ["a"]}, MISSING_REASON, REQUIRED)
no("required-composed-and-decomposed-differ", {"é": 1}, {"required": ["é"]}, MISSING_REASON, REQUIRED)
no("required-text-key-for-an-int-name", {"1": "a"}, {"required": [1]}, MISSING_REASON, REQUIRED)
no("required-last-of-many-missing", {f"k{number}": number for number in range(127)}, {"required": [f"k{number}" for number in range(128)]},
   MISSING_REASON, REQUIRED)
no("required-checked-before-the-unknown-fields", {"x": 1}, {"required": ["a"], "additionalProperties": False}, MISSING_REASON, REQUIRED)
no("required-checked-before-the-bounds", {}, {"required": ["a"], "minProperties": 5}, MISSING_REASON, REQUIRED)
no("required-checked-before-the-property-schemas", {"a": "x"}, {"required": ["a", "b"], "properties": {"a": {"type": "integer"}}},
   MISSING_REASON, REQUIRED)
CASES.refusal("validate_shape", "required-is-none", args=[{"a": 1}, {"required": None}], raises="builtins.TypeError",
              message="'NoneType' object is not iterable", guard=REQUIRED)
CASES.refusal("validate_shape", "required-is-an-int", args=[{"a": 1}, {"required": 5}], raises="builtins.TypeError",
              message="'int' object is not iterable", guard=REQUIRED)
CASES.refusal("validate_shape", "required-holds-a-list", args=[{"a": 1}, {"required": [["a"]]}], raises="builtins.TypeError",
              message="cannot use 'list' as a set element (unhashable type: 'list')", guard=REQUIRED)
CASES.refusal("validate_shape", "required-holds-a-dict", args=[{"a": 1}, {"required": [{"a": 1}]}], raises="builtins.TypeError",
              message="cannot use 'dict' as a set element (unhashable type: 'dict')", guard=REQUIRED)

# ----------------------------------------------------------------------------- objects: properties and unknown fields
PROPS = {"properties": {"a": {"type": "integer"}, "b": {"type": "string"}}}
ok("properties-all-valid", {"a": 1, "b": "x"}, PROPS)
ok("properties-some-absent", {"b": "x"}, PROPS)
ok("properties-none-present", {}, PROPS)
ok("properties-unknown-key-is-free-by-default", {"a": 1, "z": [1, {"y": None}]}, PROPS)
ok("properties-closed-and-known", {"a": 1, "b": "x"}, {**PROPS, "additionalProperties": False})
ok("properties-closed-and-empty", {}, {**PROPS, "additionalProperties": False})
ok("properties-closed-with-no-properties-and-no-keys", {}, {"additionalProperties": False})
ok("properties-open-explicitly", {"z": 1}, {**PROPS, "additionalProperties": True})
ok("properties-additional-is-zero-so-not-closed", {"z": 1}, {**PROPS, "additionalProperties": 0})
ok("properties-additional-is-none-so-not-closed", {"z": 1}, {**PROPS, "additionalProperties": None})
ok("properties-additional-is-empty-text-so-not-closed", {"z": 1}, {**PROPS, "additionalProperties": ""})
ok("properties-additional-is-an-empty-list-so-not-closed", {"z": 1}, {**PROPS, "additionalProperties": []})
ok("properties-additional-is-a-list-so-not-walked", {"z": 1}, {**PROPS, "additionalProperties": [{"type": "string"}]})
ok("properties-additional-is-an-empty-dict", {"z": 1, "y": "a"}, {**PROPS, "additionalProperties": {}})
ok("properties-additional-schema-for-unknown-keys", {"a": 1, "z": 2, "y": 3}, {**PROPS, "additionalProperties": {"type": "integer"}})
ok("properties-additional-schema-is-not-used-for-known-keys", {"a": "text-not-an-integer-would-fail-additional"},
   {"properties": {"a": {"type": "string"}}, "additionalProperties": {"type": "integer"}})
ok("properties-additional-schema-on-an-empty-object", {}, {"additionalProperties": {"type": "integer"}})
ok("properties-additional-schema-for-hashed-values", {"x": "sha256:" + "a" * 64, "y": "sha256:" + "0" * 64},
   {"additionalProperties": {"type": "string", "pattern": "^sha256:[0-9a-f]{64}$", "minLength": 71, "maxLength": 71}})
ok("properties-non-text-keys-are-unknown-keys", {1: "a", None: "b", (1, 2): "c"}, {"properties": {"a": {}}})
ok("properties-key-with-a-property-schema-of-any-kind", {"a": [1, 2]}, {"properties": {"a": {}}})
ok("properties-property-schema-is-checked-only-for-present-keys", {"b": "x"}, {"properties": {"a": {"type": "integer"}, "b": {"type": "string"}}})
ok("properties-bool-key-is-the-int-key", {True: "a"}, {"properties": {1: {"type": "string"}}})
ok("properties-nested-object", {"a": {"b": {"c": 1}}}, {"properties": {"a": {"type": "object", "properties": {"b": {"type": "object", "properties": {"c": {"type": "integer"}}}}}}})
no("properties-wrong-type", {"a": "x"}, PROPS, TYPE_REASON, TYPE_OPERAND)
no("properties-second-wrong-type", {"a": 1, "b": 2}, PROPS, TYPE_REASON, TYPE_OPERAND)
no("properties-null-for-a-string", {"b": None}, PROPS, TYPE_REASON, TYPE_OPERAND)
no("properties-first-key-in-value-order-decides", {"b": "x", "a": "y"}, {"properties": {"a": {"enum": ["z"]}, "b": {"type": "integer"}}},
   TYPE_REASON, TYPE_OPERAND)
no("properties-first-key-in-value-order-decides-reversed", {"a": "y", "b": "x"}, {"properties": {"a": {"enum": ["z"]}, "b": {"type": "integer"}}},
   ENUM_REASON, ENUM)
no("properties-unknown-key-in-a-closed-object", {"a": 1, "z": 2}, {**PROPS, "additionalProperties": False}, UNKNOWN_REASON, UNKNOWN)
no("properties-only-unknown-key-in-a-closed-object", {"z": 2}, {**PROPS, "additionalProperties": False}, UNKNOWN_REASON, UNKNOWN)
no("properties-two-unknown-keys-in-a-closed-object", {"y": 1, "z": 2}, {**PROPS, "additionalProperties": False}, UNKNOWN_REASON, UNKNOWN)
no("properties-case-differs-in-a-closed-object", {"A": 1}, {**PROPS, "additionalProperties": False}, UNKNOWN_REASON, UNKNOWN)
no("properties-trailing-space-in-a-closed-object", {"a ": 1}, {**PROPS, "additionalProperties": False}, UNKNOWN_REASON, UNKNOWN)
no("properties-non-text-key-in-a-closed-object", {"a": 1, 2: 3}, {**PROPS, "additionalProperties": False}, UNKNOWN_REASON, UNKNOWN)
no("properties-lone-surrogate-key-in-a-closed-object", {"\ud800": 1}, {"additionalProperties": False}, UNKNOWN_REASON, UNKNOWN)
no("properties-any-key-in-a-closed-object-without-properties", {"a": 1}, {"additionalProperties": False}, UNKNOWN_REASON, UNKNOWN)
no("properties-unknown-key-refused-before-known-keys-are-walked", {"a": "x", "z": 1}, {**PROPS, "additionalProperties": False},
   UNKNOWN_REASON, UNKNOWN)
no("properties-additional-schema-refuses-an-unknown-key", {"a": 1, "z": "x"}, {**PROPS, "additionalProperties": {"type": "integer"}},
   TYPE_REASON, TYPE_OPERAND)
no("properties-additional-schema-refuses-a-short-digest", {"x": "sha256:" + "a" * 63},
   {"additionalProperties": {"type": "string", "pattern": "^sha256:[0-9a-f]{64}$", "minLength": 71, "maxLength": 71}},
   STRING_REASON, STRING_BOUND)
no("properties-additional-schema-refuses-a-key-after-valid-ones", {"x": 1, "y": 2, "z": "3"}, {"additionalProperties": {"type": "integer"}},
   TYPE_REASON, TYPE_OPERAND)
no("properties-nested-wrong-type", {"a": {"b": {"c": "x"}}},
   {"properties": {"a": {"type": "object", "properties": {"b": {"type": "object", "properties": {"c": {"type": "integer"}}}}}}},
   TYPE_REASON, TYPE_OPERAND)
no("properties-nested-missing-field", {"a": {"b": {}}},
   {"properties": {"a": {"properties": {"b": {"required": ["c"]}}}}}, MISSING_REASON, REQUIRED)
no("properties-missing-is-refused-before-an-unknown-key-is", {"z": 1}, {"required": ["a"], "additionalProperties": False}, MISSING_REASON, REQUIRED)
CASES.refusal("validate_shape", "properties-property-schema-is-an-int", args=[{"a": 1}, {"properties": {"a": 1}}],
              raises="builtins.AttributeError", message="'int' object has no attribute 'get'", guard=PROPERTIES_GET)
CASES.refusal("validate_shape", "properties-property-schema-is-none", args=[{"a": 1}, {"properties": {"a": None}}],
              raises="builtins.AttributeError", message="'NoneType' object has no attribute 'get'", guard=PROPERTIES_GET)
CASES.refusal("validate_shape", "properties-property-schema-is-a-list", args=[{"a": 1}, {"properties": {"a": [{"type": "integer"}]}}],
              raises="builtins.AttributeError", message="'list' object has no attribute 'get'", guard=PROPERTIES_GET)

# ----------------------------------------------------------------------------- objects: size
ok("object-at-the-default-maximum", {f"k{number}": number for number in range(128)}, {})
ok("object-at-the-default-maximum-with-text-keys", {f"é{number}": "x" for number in range(128)}, {"type": "object"})
no("object-one-over-the-default-maximum", {f"k{number}": number for number in range(129)}, {}, OBJECT_REASON, OBJECT_BOUND)
no("object-over-the-default-maximum-with-properties", {f"k{number}": number for number in range(129)}, {"properties": {"k0": {}}}, OBJECT_REASON,
   OBJECT_BOUND)
ok("object-above-the-default-with-a-larger-maximum", {f"k{number}": number for number in range(200)}, {"maxProperties": 200})
no("object-one-over-a-larger-maximum", {f"k{number}": number for number in range(201)}, {"maxProperties": 200}, OBJECT_REASON, OBJECT_BOUND)
ok("object-empty-at-a-maximum-of-zero", {}, {"maxProperties": 0})
no("object-one-key-over-a-maximum-of-zero", {"a": 1}, {"maxProperties": 0}, OBJECT_REASON, OBJECT_BOUND)
ok("object-at-a-small-maximum", {"a": 1, "b": 2}, {"maxProperties": 2})
no("object-one-over-a-small-maximum", {"a": 1, "b": 2, "c": 3}, {"maxProperties": 2}, OBJECT_REASON, OBJECT_BOUND)
no("object-below-a-small-minimum", {"a": 1}, {"minProperties": 2}, OBJECT_REASON, OBJECT_BOUND)
no("object-empty-below-a-minimum-of-one", {}, {"minProperties": 1}, OBJECT_REASON, OBJECT_BOUND)
ok("object-at-a-small-minimum", {"a": 1, "b": 2}, {"minProperties": 2})
ok("object-above-a-small-minimum", {"a": 1, "b": 2, "c": 3}, {"minProperties": 2})
ok("object-at-the-minimum-and-the-maximum", {"a": 1}, {"minProperties": 1, "maxProperties": 1})
no("object-below-the-minimum-of-a-range", {}, {"minProperties": 1, "maxProperties": 3}, OBJECT_REASON, OBJECT_BOUND)
no("object-above-the-maximum-of-a-range", {"a": 1, "b": 2, "c": 3, "d": 4}, {"minProperties": 1, "maxProperties": 3}, OBJECT_REASON, OBJECT_BOUND)
no("object-minimum-above-maximum", {"a": 1, "b": 2}, {"minProperties": 3, "maxProperties": 1}, OBJECT_REASON, OBJECT_BOUND)
no("object-minimum-above-maximum-at-the-minimum", {"a": 1}, {"minProperties": 1, "maxProperties": 0}, OBJECT_REASON, OBJECT_BOUND)
no("object-negative-maximum", {}, {"maxProperties": -1}, OBJECT_REASON, OBJECT_BOUND)
ok("object-negative-minimum", {}, {"minProperties": -5})
ok("object-float-bounds", {"a": 1, "b": 2}, {"minProperties": 1.5, "maxProperties": 2.5})
no("object-float-maximum-below-the-size", {"a": 1, "b": 2}, {"maxProperties": 1.5}, OBJECT_REASON, OBJECT_BOUND)
no("object-float-minimum-above-the-size", {"a": 1}, {"minProperties": 1.5}, OBJECT_REASON, OBJECT_BOUND)
ok("object-bool-bounds-count-as-integers", {"a": 1}, {"minProperties": True, "maxProperties": True})
ok("object-huge-maximum", {"a": 1}, {"maxProperties": 10**30})
no("object-nan-maximum", {"a": 1}, {"maxProperties": float("nan")}, OBJECT_REASON, OBJECT_BOUND)
no("object-bound-checked-before-the-property-schemas", {"a": "x", "b": "y"}, {"maxProperties": 1, "properties": {"a": {"type": "integer"}}},
   OBJECT_REASON, OBJECT_BOUND)
no("object-bound-checked-after-the-unknown-fields", {"a": 1, "z": 2}, {"maxProperties": 1, "properties": {"a": {}}, "additionalProperties": False},
   UNKNOWN_REASON, UNKNOWN)
CASES.refusal("validate_shape", "object-maximum-is-text", args=[{"a": 1}, {"maxProperties": "5"}], raises="builtins.TypeError",
              message="'<=' not supported between instances of 'int' and 'str'", guard=OBJECT_BOUND)
CASES.refusal("validate_shape", "object-maximum-is-none", args=[{"a": 1}, {"maxProperties": None}], raises="builtins.TypeError",
              message="'<=' not supported between instances of 'int' and 'NoneType'", guard=OBJECT_BOUND)
CASES.refusal("validate_shape", "object-minimum-is-text", args=[{"a": 1}, {"minProperties": "0"}], raises="builtins.TypeError",
              message="'<=' not supported between instances of 'str' and 'int'", guard=OBJECT_BOUND)
CASES.refusal("validate_shape", "object-minimum-is-none", args=[{}, {"minProperties": None}], raises="builtins.TypeError",
              message="'<=' not supported between instances of 'NoneType' and 'int'", guard=OBJECT_BOUND)

# ----------------------------------------------------------------------------- arrays
ok("array-empty", [], {"type": "array"})
ok("array-of-any-kind", [1, "a", None, [2], {"b": 3}, True, 1.5, b"x"], {"type": "array"})
ok("array-at-the-default-maximum", list(range(4096)), {})
no("array-one-over-the-default-maximum", list(range(4097)), {}, ARRAY_REASON, ARRAY_BOUND)
ok("array-above-the-default-with-a-larger-maximum", list(range(4097)), {"maxItems": 4097})
no("array-one-over-a-larger-maximum", list(range(4098)), {"maxItems": 4097}, ARRAY_REASON, ARRAY_BOUND)
ok("array-empty-at-a-maximum-of-zero", [], {"maxItems": 0})
no("array-one-over-a-maximum-of-zero", [1], {"maxItems": 0}, ARRAY_REASON, ARRAY_BOUND)
ok("array-at-a-small-maximum", [1, 2, 3], {"maxItems": 3})
no("array-one-over-a-small-maximum", [1, 2, 3, 4], {"maxItems": 3}, ARRAY_REASON, ARRAY_BOUND)
ok("array-at-a-small-minimum", [1, 2], {"minItems": 2})
ok("array-above-a-small-minimum", [1, 2, 3], {"minItems": 2})
no("array-one-below-a-small-minimum", [1], {"minItems": 2}, ARRAY_REASON, ARRAY_BOUND)
no("array-empty-below-a-minimum-of-one", [], {"minItems": 1}, ARRAY_REASON, ARRAY_BOUND)
ok("array-at-the-minimum-and-the-maximum", [1, 2], {"minItems": 2, "maxItems": 2})
no("array-minimum-above-maximum", [1, 2], {"minItems": 3, "maxItems": 1}, ARRAY_REASON, ARRAY_BOUND)
no("array-minimum-above-maximum-at-the-minimum", [1], {"minItems": 1, "maxItems": 0}, ARRAY_REASON, ARRAY_BOUND)
no("array-negative-maximum", [], {"maxItems": -1}, ARRAY_REASON, ARRAY_BOUND)
ok("array-negative-minimum", [], {"minItems": -1})
ok("array-float-bounds", [1, 2], {"minItems": 1.5, "maxItems": 2.5})
no("array-float-maximum-below-the-size", [1, 2], {"maxItems": 1.5}, ARRAY_REASON, ARRAY_BOUND)
no("array-float-minimum-above-the-size", [1], {"minItems": 1.5}, ARRAY_REASON, ARRAY_BOUND)
no("array-nan-maximum", [1], {"maxItems": float("nan")}, ARRAY_REASON, ARRAY_BOUND)
ok("array-huge-maximum", [1], {"maxItems": 10**30})
ok("array-a-tuple-is-not-walked-so-it-has-no-bound", (1, 2, 3), {"maxItems": 1})
ok("array-a-set-is-not-walked", {1, 2}, {"maxItems": 1})
ok("array-unique-items-is-ignored", [1, 1, 1], {"uniqueItems": True})
ok("array-prefix-items-are-ignored", [1, "a"], {"prefixItems": [{"type": "string"}]})
ok("array-contains-is-ignored", [1], {"contains": {"type": "string"}})
no("array-bound-checked-before-the-items", ["x", "y"], {"maxItems": 1, "items": {"type": "integer"}}, ARRAY_REASON, ARRAY_BOUND)
no("array-nested-bound", [[1, 2, 3]], {"items": {"maxItems": 2}}, ARRAY_REASON, ARRAY_BOUND)
CASES.refusal("validate_shape", "array-maximum-is-text", args=[[1], {"maxItems": "5"}], raises="builtins.TypeError",
              message="'<=' not supported between instances of 'int' and 'str'", guard=ARRAY_BOUND)
CASES.refusal("validate_shape", "array-maximum-is-none", args=[[1], {"maxItems": None}], raises="builtins.TypeError",
              message="'<=' not supported between instances of 'int' and 'NoneType'", guard=ARRAY_BOUND)
CASES.refusal("validate_shape", "array-minimum-is-text", args=[[1], {"minItems": "0"}], raises="builtins.TypeError",
              message="'<=' not supported between instances of 'str' and 'int'", guard=ARRAY_BOUND)
ok("items-all-valid", [1, 2, 3], {"items": {"type": "integer"}})
ok("items-empty-array-needs-no-valid-item", [], {"items": {"type": "integer"}})
ok("items-any-schema-by-default", [1, "a", None], {"items": {}})
ok("items-nested-arrays", [[1], [2, 3], []], {"items": {"type": "array", "items": {"type": "integer"}}})
ok("items-objects", [{"a": 1}, {"a": 2}], {"items": {"type": "object", "required": ["a"], "additionalProperties": False, "properties": {"a": {"type": "integer"}}}})
ok("items-dependency-contract-per-item", [INVENTORY, INVENTORY], {"items": {"properties": {"schema_version": {"const": "evidence-review-producer-inventory/v1"}}}})
ok("items-with-an-any-of", [1, "a"], {"items": {"anyOf": [{"type": "integer"}, {"type": "string"}]}})
no("items-wrong-type", [1, "2", 3], {"items": {"type": "integer"}}, TYPE_REASON, TYPE_OPERAND)
no("items-first-bad-item-decides", ["a", 1.5], {"items": {"type": "integer"}}, TYPE_REASON, TYPE_OPERAND)
no("items-first-bad-item-decides-with-another-reason", [{"a": "x"}, {}], {"items": {"required": ["a"], "properties": {"a": {"enum": ["y"]}}}},
   ENUM_REASON, ENUM)
no("items-missing-field-in-the-second-item", [{"a": 1}, {}], {"items": {"required": ["a"]}}, MISSING_REASON, REQUIRED)
no("items-null-item", [1, None], {"items": {"type": "integer"}}, TYPE_REASON, TYPE_OPERAND)
no("items-nested-wrong-type", [[1], [2, "x"]], {"items": {"type": "array", "items": {"type": "integer"}}}, TYPE_REASON, TYPE_OPERAND)
no("items-bool-for-integer", [1, True], {"items": {"type": "integer"}}, TYPE_REASON, TYPE_OPERAND)
no("items-last-of-many", [1] * 4095 + ["x"], {"items": {"type": "integer"}}, TYPE_REASON, TYPE_OPERAND)
CASES.refusal("validate_shape", "items-schema-is-none", args=[[1], {"items": None}], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=PROPERTIES_GET)
CASES.refusal("validate_shape", "items-schema-is-a-list", args=[[1], {"items": [{"type": "integer"}]}], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard=PROPERTIES_GET)
ok("items-schema-is-not-read-for-an-empty-array", [], {"items": None})

# ----------------------------------------------------------------------------- strings
ok("string-empty", "", {"type": "string"})
ok("string-at-the-default-maximum", "x" * 65536, {})
no("string-one-over-the-default-maximum", "x" * 65537, {}, STRING_REASON, STRING_BOUND)
ok("string-empty-at-a-maximum-of-zero", "", {"maxLength": 0})
no("string-one-over-a-maximum-of-zero", "x", {"maxLength": 0}, STRING_REASON, STRING_BOUND)
ok("string-at-a-small-maximum", "abc", {"maxLength": 3})
no("string-one-over-a-small-maximum", "abcd", {"maxLength": 3}, STRING_REASON, STRING_BOUND)
ok("string-length-counts-code-points-not-bytes", "ééé", {"maxLength": 3})
ok("string-length-counts-code-points-not-bytes-for-astral", "\U0001f600\U0001f600", {"maxLength": 2})
no("string-length-counts-each-astral-character-once", "\U0001f600\U0001f600\U0001f600", {"maxLength": 2}, STRING_REASON, STRING_BOUND)
ok("string-length-counts-combining-marks-separately", "é", {"maxLength": 2})
no("string-length-counts-combining-marks-separately-over", "é", {"maxLength": 1}, STRING_REASON, STRING_BOUND)
ok("string-length-counts-a-crlf-as-two", "\r\n", {"maxLength": 2})
no("string-length-counts-a-crlf-as-two-over", "\r\n", {"maxLength": 1}, STRING_REASON, STRING_BOUND)
ok("string-length-counts-a-lone-surrogate-once", "\ud800", {"maxLength": 1})
no("string-length-counts-a-lone-surrogate-once-over", "\udfff\ud800", {"maxLength": 1}, STRING_REASON, STRING_BOUND)
ok("string-at-a-small-minimum", "ab", {"minLength": 2})
ok("string-above-a-small-minimum", "abc", {"minLength": 2})
no("string-one-below-a-small-minimum", "a", {"minLength": 2}, STRING_REASON, STRING_BOUND)
no("string-empty-below-a-minimum-of-one", "", {"minLength": 1}, STRING_REASON, STRING_BOUND)
ok("string-whitespace-only-meets-a-minimum", "   ", {"minLength": 1})
ok("string-at-the-minimum-and-the-maximum", "ab", {"minLength": 2, "maxLength": 2})
no("string-minimum-above-maximum", "ab", {"minLength": 3, "maxLength": 1}, STRING_REASON, STRING_BOUND)
no("string-minimum-above-maximum-at-the-minimum", "a", {"minLength": 1, "maxLength": 0}, STRING_REASON, STRING_BOUND)
no("string-negative-maximum", "", {"maxLength": -1}, STRING_REASON, STRING_BOUND)
ok("string-negative-minimum", "", {"minLength": -1})
ok("string-float-bounds", "ab", {"minLength": 1.5, "maxLength": 2.5})
no("string-float-maximum-below-the-length", "ab", {"maxLength": 1.5}, STRING_REASON, STRING_BOUND)
no("string-float-minimum-above-the-length", "a", {"minLength": 1.5}, STRING_REASON, STRING_BOUND)
no("string-nan-maximum", "a", {"maxLength": float("nan")}, STRING_REASON, STRING_BOUND)
ok("string-bound-of-a-digest", "sha256:" + "a" * 64, {"minLength": 71, "maxLength": 71})
no("string-digest-one-short", "sha256:" + "a" * 63, {"minLength": 71, "maxLength": 71}, STRING_REASON, STRING_BOUND)
no("string-digest-one-long", "sha256:" + "a" * 65, {"minLength": 71, "maxLength": 71}, STRING_REASON, STRING_BOUND)
ok("string-bounds-are-not-read-for-a-number", 12345, {"maxLength": 1})
ok("string-bounds-are-not-read-for-bytes", b"abcdef", {"maxLength": 1})
ok("string-bounds-are-not-read-for-a-tuple", (1, 2, 3), {"maxLength": 1})
CASES.refusal("validate_shape", "string-maximum-is-text", args=["a", {"maxLength": "5"}], raises="builtins.TypeError",
              message="'<=' not supported between instances of 'int' and 'str'", guard=STRING_BOUND)
CASES.refusal("validate_shape", "string-maximum-is-none", args=["a", {"maxLength": None}], raises="builtins.TypeError",
              message="'<=' not supported between instances of 'int' and 'NoneType'", guard=STRING_BOUND)
CASES.refusal("validate_shape", "string-minimum-is-none", args=["a", {"minLength": None}], raises="builtins.TypeError",
              message="'<=' not supported between instances of 'NoneType' and 'int'", guard=STRING_BOUND)
# A pattern is searched for, not matched in full.
ok("pattern-unanchored-matches-inside", "xxabcxx", {"pattern": "abc"})
ok("pattern-anchored-both-ends", "abc", {"pattern": "^abc$"})
ok("pattern-empty-pattern-matches-anything", "anything", {"pattern": ""})
ok("pattern-empty-pattern-matches-empty-text", "", {"pattern": ""})
ok("pattern-class-and-repeat", "abc123", {"pattern": "^[a-z]+[0-9]+$"})
ok("pattern-digest", "sha256:" + "0123456789abcdef" * 4, {"pattern": "^sha256:[0-9a-f]{64}$"})
ok("pattern-anchored-dollar-accepts-a-trailing-lf", "abc\n", {"pattern": "^abc$"})
ok("pattern-anchored-dollar-accepts-a-trailing-lf-in-a-class", "abc\n", {"pattern": "^[a-z]+$"})
ok("pattern-strict-end-accepts-no-trailing-lf", "abc", {"pattern": "^[a-z]+$(?![\\s\\S])"})
ok("pattern-capital-z-accepts-no-trailing-lf", "abc", {"pattern": "^[a-z]+\\Z"})
ok("pattern-lookahead-for-the-identity-shape", "ab.c-d_1", {"pattern": "^[A-Za-z0-9][A-Za-z0-9._-]*$(?![\\s\\S])"})
ok("pattern-inline-flag", "ABC", {"pattern": "(?i)^abc$"})
ok("pattern-multiline-flag-matches-the-second-line", "x\nabc", {"pattern": "(?m)^abc$"})
ok("pattern-dot-does-not-cross-a-line", "a\nb", {"pattern": "a.?\\n"})
ok("pattern-non-ascii", "café", {"pattern": "café$"})
ok("pattern-astral", "x\U0001f600y", {"pattern": "\U0001f600"})
ok("pattern-unicode-digit-class-matches-arabic-indic-digits", "٢٣", {"pattern": "^\\d+$"})
ok("pattern-ascii-flag-digit-class", "23", {"pattern": "(?a)^\\d+$"})
ok("pattern-word-class-accepts-non-ascii-letters", "é", {"pattern": "^\\w$"})
ok("pattern-lone-surrogate-text", "a\ud800b", {"pattern": "a.b"})
ok("pattern-crlf", "a\r\nb", {"pattern": "a\\r\\nb"})
ok("pattern-against-the-empty-text-with-a-star", "", {"pattern": "^a*$"})
ok("pattern-alternation", "b", {"pattern": "^(a|b)$"})
ok("pattern-is-not-read-for-a-number", 5, {"pattern": "^x$"})
ok("pattern-is-not-read-for-bytes", b"a", {"pattern": "^x$"})
ok("pattern-is-not-read-for-a-list", ["a"], {"pattern": "^x$"})
ok("pattern-is-not-read-for-none", None, {"pattern": "^x$"})
no("pattern-literal-does-not-occur", "abd", {"pattern": "abc"}, PATTERN_REASON, PATTERN)
no("pattern-anchored-both-ends-differs", "xabc", {"pattern": "^abc$"}, PATTERN_REASON, PATTERN)
no("pattern-anchored-end-with-trailing-text", "abcx", {"pattern": "^abc$"}, PATTERN_REASON, PATTERN)
no("pattern-case-differs", "ABC", {"pattern": "^abc$"}, PATTERN_REASON, PATTERN)
no("pattern-empty-text-for-a-plus", "", {"pattern": "^a+$"}, PATTERN_REASON, PATTERN)
no("pattern-strict-end-refuses-a-trailing-lf", "abc\n", {"pattern": "^[a-z]+$(?![\\s\\S])"}, PATTERN_REASON, PATTERN)
no("pattern-capital-z-refuses-a-trailing-lf", "abc\n", {"pattern": "^[a-z]+\\Z"}, PATTERN_REASON, PATTERN)
no("pattern-trailing-cr-is-not-a-line-end", "abc\r", {"pattern": "^[a-z]+$"}, PATTERN_REASON, PATTERN)
no("pattern-trailing-crlf-is-refused", "abc\r\n", {"pattern": "^[a-z]+$"}, PATTERN_REASON, PATTERN)
no("pattern-trailing-space", "abc ", {"pattern": "^[a-z]+$"}, PATTERN_REASON, PATTERN)
no("pattern-leading-lf", "\nabc", {"pattern": "^abc$"}, PATTERN_REASON, PATTERN)
no("pattern-digest-uppercase", "sha256:" + "A" * 64, {"pattern": "^sha256:[0-9a-f]{64}$"}, PATTERN_REASON, PATTERN)
no("pattern-digest-short", "sha256:" + "a" * 63, {"pattern": "^sha256:[0-9a-f]{64}$"}, PATTERN_REASON, PATTERN)
no("pattern-digest-long", "sha256:" + "a" * 65, {"pattern": "^sha256:[0-9a-f]{64}$"}, PATTERN_REASON, PATTERN)
no("pattern-ascii-flag-refuses-arabic-indic-digits", "٢", {"pattern": "(?a)^\\d+$"}, PATTERN_REASON, PATTERN)
no("pattern-identity-leading-dot", ".a", {"pattern": "^[A-Za-z0-9][A-Za-z0-9._-]*$(?![\\s\\S])"}, PATTERN_REASON, PATTERN)
no("pattern-identity-empty", "", {"pattern": "^[A-Za-z0-9][A-Za-z0-9._-]*$(?![\\s\\S])"}, PATTERN_REASON, PATTERN)
no("pattern-identity-non-ascii", "café", {"pattern": "^[A-Za-z0-9][A-Za-z0-9._-]*$(?![\\s\\S])"}, PATTERN_REASON, PATTERN)
no("pattern-identity-lone-surrogate", "a\ud800", {"pattern": "^[A-Za-z0-9][A-Za-z0-9._-]*$(?![\\s\\S])"}, PATTERN_REASON, PATTERN)
no("pattern-identity-embedded-space", "a b", {"pattern": "^[A-Za-z0-9][A-Za-z0-9._-]*$(?![\\s\\S])"}, PATTERN_REASON, PATTERN)
no("pattern-lone-surrogate-needs-a-literal", "a\ud800b", {"pattern": "a\\ud800c"}, PATTERN_REASON, PATTERN)
no("pattern-checked-after-the-length", "abcd", {"pattern": "^zzz$", "maxLength": 3}, STRING_REASON, STRING_BOUND)
no("pattern-checked-after-the-enum", "abc", {"pattern": "^abc$", "enum": ["x"]}, ENUM_REASON, ENUM)
no("pattern-in-a-property", {"a": "x"}, {"properties": {"a": {"pattern": "^y$"}}}, PATTERN_REASON, PATTERN)
no("pattern-in-an-item", ["y", "x"], {"items": {"pattern": "^y$"}}, PATTERN_REASON, PATTERN)
CASES.refusal("validate_shape", "pattern-does-not-compile", args=["a", {"pattern": "["}], raises="re.PatternError",
              message="unterminated character set at position 0", guard=PATTERN_CALL)
CASES.refusal("validate_shape", "pattern-has-a-bad-repeat", args=["a", {"pattern": "*"}], raises="re.PatternError",
              message="nothing to repeat at position 0", guard=PATTERN_CALL)
CASES.refusal("validate_shape", "pattern-has-an-unknown-escape", args=["a", {"pattern": "\\q"}], raises="re.PatternError",
              message="bad escape \\q at position 0", guard=PATTERN_CALL)
CASES.refusal("validate_shape", "pattern-has-an-unbalanced-group", args=["a", {"pattern": "(a"}], raises="re.PatternError",
              message="missing ), unterminated subpattern at position 0", guard=PATTERN_CALL)
CASES.refusal("validate_shape", "pattern-is-an-int", args=["a", {"pattern": 5}], raises="builtins.TypeError",
              message="first argument must be string or compiled pattern", guard=PATTERN_CALL)
CASES.refusal("validate_shape", "pattern-is-none", args=["a", {"pattern": None}], raises="builtins.TypeError",
              message="first argument must be string or compiled pattern", guard=PATTERN_CALL)
CASES.refusal("validate_shape", "pattern-is-bytes", args=["a", {"pattern": b"a"}], raises="builtins.TypeError",
              message="cannot use a bytes pattern on a string-like object", guard=PATTERN_CALL)
CASES.refusal("validate_shape", "pattern-is-a-list", args=["a", {"pattern": ["a"]}], raises="builtins.TypeError",
              message="cannot use 'tuple' as a dict key (unhashable type: 'list')", guard=PATTERN_CALL)
ok("pattern-that-does-not-compile-is-not-read-for-a-number", 5, {"pattern": "["})

# ----------------------------------------------------------------------------- integers
ok("integer-at-the-minimum", 5, {"minimum": 5})
ok("integer-above-the-minimum", 6, {"minimum": 5})
no("integer-one-below-the-minimum", 4, {"minimum": 5}, INTEGER_REASON, INTEGER_BOUND)
ok("integer-at-the-maximum", 5, {"maximum": 5})
ok("integer-below-the-maximum", 4, {"maximum": 5})
no("integer-one-above-the-maximum", 6, {"maximum": 5}, INTEGER_REASON, INTEGER_BOUND)
ok("integer-at-the-minimum-and-the-maximum", 5, {"minimum": 5, "maximum": 5})
ok("integer-inside-a-range", 3, {"minimum": 1, "maximum": 5})
no("integer-below-a-range", 0, {"minimum": 1, "maximum": 5}, INTEGER_REASON, INTEGER_BOUND)
no("integer-above-a-range", 6, {"minimum": 1, "maximum": 5}, INTEGER_REASON, INTEGER_BOUND)
no("integer-minimum-above-maximum", 3, {"minimum": 5, "maximum": 1}, INTEGER_REASON, INTEGER_BOUND)
no("integer-minimum-above-maximum-at-the-minimum", 5, {"minimum": 5, "maximum": 1}, INTEGER_REASON, INTEGER_BOUND)
ok("integer-without-bounds", 10**30, {})
ok("integer-zero-in-a-range", 0, {"minimum": 0, "maximum": 0})
ok("integer-negative-in-a-range", -3, {"minimum": -5, "maximum": -1})
no("integer-negative-below-a-range", -6, {"minimum": -5, "maximum": -1}, INTEGER_REASON, INTEGER_BOUND)
no("integer-negative-above-a-range", 0, {"minimum": -5, "maximum": -1}, INTEGER_REASON, INTEGER_BOUND)
ok("integer-at-the-age-bound", 31_536_000, {"type": "integer", "minimum": 1, "maximum": 31_536_000})
no("integer-one-over-the-age-bound", 31_536_001, {"type": "integer", "minimum": 1, "maximum": 31_536_000}, INTEGER_REASON, INTEGER_BOUND)
no("integer-zero-below-the-age-bound", 0, {"type": "integer", "minimum": 1, "maximum": 31_536_000}, INTEGER_REASON, INTEGER_BOUND)
ok("integer-huge-within-huge-bounds", 10**1300, {"minimum": 10**1300, "maximum": 10**1300})
no("integer-huge-above-huge-bounds", 10**1300 + 1, {"minimum": 10**1300, "maximum": 10**1300}, INTEGER_REASON, INTEGER_BOUND)
ok("integer-float-bounds", 2, {"minimum": 1.5, "maximum": 2.5})
no("integer-below-a-float-minimum", 1, {"minimum": 1.5}, INTEGER_REASON, INTEGER_BOUND)
no("integer-above-a-float-maximum", 3, {"maximum": 2.5}, INTEGER_REASON, INTEGER_BOUND)
ok("integer-bool-bounds-count-as-integers", 1, {"minimum": True, "maximum": True})
ok("integer-decimal-bounds", 2, {"minimum": Decimal("2"), "maximum": Decimal("2")})
no("integer-below-a-decimal-minimum", 1, {"minimum": Decimal("1.5")}, INTEGER_REASON, INTEGER_BOUND)
no("integer-nan-minimum", 1, {"minimum": float("nan")}, INTEGER_REASON, INTEGER_BOUND)
no("integer-nan-maximum", 1, {"maximum": float("nan")}, INTEGER_REASON, INTEGER_BOUND)
ok("integer-infinite-bounds", 5, {"minimum": float("-inf"), "maximum": float("inf")})
no("integer-above-an-infinite-negative-maximum", 5, {"maximum": float("-inf")}, INTEGER_REASON, INTEGER_BOUND)
# Only an int is held to the bounds: a bool or a float is neither walked as an integer nor refused.
ok("bounds-are-not-read-for-true", True, {"minimum": 5})
ok("bounds-are-not-read-for-false", False, {"maximum": -5})
ok("bounds-are-not-read-for-a-float-below", 0.5, {"minimum": 5})
ok("bounds-are-not-read-for-a-float-above", 50.5, {"maximum": 5})
ok("bounds-are-not-read-for-nan", float("nan"), {"minimum": 5, "maximum": 1})
ok("bounds-are-not-read-for-a-decimal", Decimal("50"), {"maximum": 5})
ok("bounds-are-not-read-for-none", None, {"minimum": 5})
ok("bounds-are-not-read-for-text", "50", {"maximum": 5})
ok("bounds-are-not-read-for-bytes", b"50", {"maximum": 5})
ok("bounds-that-are-not-numbers-are-not-read-for-a-float", 1.5, {"minimum": "a", "maximum": None})
ok("bounds-that-are-not-numbers-are-not-read-for-text", "x", {"minimum": "a", "maximum": None})
ok("bounds-that-are-not-numbers-are-not-read-for-a-bool", True, {"minimum": "a"})
CASES.refusal("validate_shape", "integer-minimum-is-text", args=[5, {"minimum": "1"}], raises="builtins.TypeError",
              message="'<=' not supported between instances of 'str' and 'int'", guard=INTEGER_BOUND)
CASES.refusal("validate_shape", "integer-maximum-is-text", args=[5, {"maximum": "9"}], raises="builtins.TypeError",
              message="'<=' not supported between instances of 'int' and 'str'", guard=INTEGER_BOUND)
CASES.refusal("validate_shape", "integer-minimum-is-none", args=[5, {"minimum": None}], raises="builtins.TypeError",
              message="'<=' not supported between instances of 'NoneType' and 'int'", guard=INTEGER_BOUND)
CASES.refusal("validate_shape", "integer-maximum-is-none", args=[5, {"maximum": None}], raises="builtins.TypeError",
              message="'<=' not supported between instances of 'int' and 'NoneType'", guard=INTEGER_BOUND)
CASES.refusal("validate_shape", "integer-maximum-is-a-list", args=[5, {"maximum": [9]}], raises="builtins.TypeError",
              message="'<=' not supported between instances of 'int' and 'list'", guard=INTEGER_BOUND)
ok("integer-in-a-property", {"age": 31_536_000}, {"properties": {"age": {"type": "integer", "minimum": 1, "maximum": 31_536_000}}})
no("integer-in-a-property-over", {"age": 31_536_001}, {"properties": {"age": {"type": "integer", "minimum": 1, "maximum": 31_536_000}}},
   INTEGER_REASON, INTEGER_BOUND)
no("integer-in-an-item-over", [1, 2, 10], {"items": {"type": "integer", "maximum": 5}}, INTEGER_REASON, INTEGER_BOUND)
no("integer-checked-after-the-enum", 3, {"enum": [4], "minimum": 1}, ENUM_REASON, ENUM)
no("integer-checked-after-the-constant", 3, {"const": 4, "minimum": 1}, CONST_REASON, CONST_VALUE)

# ----------------------------------------------------------------------------- nesting
def chain(depth, leaf):
    """A schema nested ``depth`` objects deep, ending in ``leaf``."""
    result = leaf
    for _ in range(depth):
        result = {"type": "object", "required": ["k"], "properties": {"k": result}, "additionalProperties": False}
    return result


def nest(depth, leaf):
    result = leaf
    for _ in range(depth):
        result = {"k": result}
    return result


def lists(depth, leaf):
    schema, value = {"type": "integer"}, leaf
    for _ in range(depth):
        schema, value = {"type": "array", "items": schema, "maxItems": 1}, [value]
    return value, schema


ok("nested-objects-twenty-deep", nest(20, 1), chain(20, {"type": "integer"}))
ok("nested-objects-forty-deep", nest(40, "x"), chain(40, {"type": "string"}))
no("nested-objects-forty-deep-bad-leaf", nest(40, 1.5), chain(40, {"type": "string"}), TYPE_REASON, TYPE_OPERAND)
no("nested-objects-twenty-deep-missing-field", nest(19, {}), chain(20, {"type": "integer"}), MISSING_REASON, REQUIRED)
no("nested-objects-twenty-deep-unknown-field", nest(19, {"k": 1, "z": 1}), chain(20, {"type": "integer"}), UNKNOWN_REASON, UNKNOWN)
for depth in (1, 2, 50):
    value, schema = lists(depth, 5)
    ok(f"nested-arrays-{depth}-deep", value, schema)
value, schema = lists(30, "x")
no("nested-arrays-thirty-deep-bad-leaf", value, schema, TYPE_REASON, TYPE_OPERAND)
value, schema = lists(30, 5)
value[0] = [value[0][0], 7]
no("nested-arrays-thirty-deep-over-a-bound", value, schema, ARRAY_REASON, ARRAY_BOUND)
ok("nested-any-of-twenty-deep", 5, {"anyOf": [{"anyOf": [{"anyOf": [{"anyOf": [{"type": "integer"}]}]}]}]})
ok("nested-any-of-in-an-object-in-an-array", [{"a": 5}], {"items": {"properties": {"a": {"anyOf": [{"type": "string"}, {"type": "integer"}]}}}})

# ----------------------------------------------------------------------------- a closed document, as the stem uses the checker
def obj(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def string(maximum=4096):
    return {"type": "string", "minLength": 1, "maxLength": maximum}


def array(item, maximum=100, minimum=0):
    return {"type": "array", "items": item, "minItems": minimum, "maxItems": maximum}


IDENT = {**string(128), "pattern": r"^[A-Za-z0-9][A-Za-z0-9._-]*$(?![\s\S])"}
HASHED = {**string(71), "minLength": 71, "pattern": r"^sha256:[0-9a-f]{64}$"}
CHECK_NAMES = ("support", "source_suitability", "scope", "time", "units", "counterevidence")
POLICY_SHAPE = obj(schema_version={"const": "evidence-strict-policy/v1"}, policy_id=IDENT, revision=IDENT,
                   assurance={"enum": ["artifact_checked", "host_enforced"]}, claims_path=string(1024),
                   instructions={"type": "object", "minProperties": 1, "maxProperties": 16, "additionalProperties": HASHED},
                   rubric=obj(id=IDENT, revision=IDENT, criteria=obj(**dict.fromkeys(CHECK_NAMES, string()))),
                   human_review={"type": "boolean"},
                   max_source_age_seconds={"type": "integer", "minimum": 1, "maximum": 31536000},
                   max_review_age_seconds={"type": "integer", "minimum": 1, "maximum": 31536000})
POLICY = {"schema_version": "evidence-strict-policy/v1", "policy_id": "policy-1", "revision": "r1", "assurance": "host_enforced",
          "claims_path": "claims.json", "instructions": {"a.md": "sha256:" + "1" * 64},
          "rubric": {"id": "rubric", "revision": "1", "criteria": {name: f"{name} text" for name in CHECK_NAMES}},
          "human_review": False, "max_source_age_seconds": 100, "max_review_age_seconds": 100}


def changed(**changes):
    return {**POLICY, **changes}


def without(key):
    return {name: item for name, item in POLICY.items() if name != key}


ok("policy-shape-accepts-a-policy", POLICY, POLICY_SHAPE)
ok("policy-shape-accepts-the-largest-bounds", changed(max_source_age_seconds=31536000, max_review_age_seconds=1, policy_id="a" * 128,
                                                       revision="Z" + "." * 127, claims_path="c" * 1024,
                                                       instructions={f"i{number}.md": "sha256:" + "f" * 64 for number in range(16)}),
   POLICY_SHAPE)
ok("policy-shape-accepts-human-review", changed(human_review=True), POLICY_SHAPE)
no("policy-shape-lacks-a-field", without("revision"), POLICY_SHAPE, MISSING_REASON, REQUIRED)
no("policy-shape-has-an-extra-field", changed(extra=1), POLICY_SHAPE, UNKNOWN_REASON, UNKNOWN)
no("policy-shape-wrong-version", changed(schema_version="evidence-strict-policy/v9"), POLICY_SHAPE, CONST_REASON, CONST_VALUE)
no("policy-shape-unknown-assurance", changed(assurance="none"), POLICY_SHAPE, ENUM_REASON, ENUM)
no("policy-shape-trailing-lf-in-an-identifier", changed(policy_id="policy-1\n"), POLICY_SHAPE, PATTERN_REASON, PATTERN)
no("policy-shape-identifier-over-the-bound", changed(policy_id="a" * 129), POLICY_SHAPE, STRING_REASON, STRING_BOUND)
no("policy-shape-empty-identifier", changed(revision=""), POLICY_SHAPE, STRING_REASON, STRING_BOUND)
no("policy-shape-no-instructions", changed(instructions={}), POLICY_SHAPE, OBJECT_REASON, OBJECT_BOUND)
no("policy-shape-seventeen-instructions", changed(instructions={f"i{number}.md": "sha256:" + "f" * 64 for number in range(17)}), POLICY_SHAPE,
   OBJECT_REASON, OBJECT_BOUND)
no("policy-shape-short-instruction-digest", changed(instructions={"a.md": "sha256:" + "1" * 63}), POLICY_SHAPE, STRING_REASON, STRING_BOUND)
no("policy-shape-uppercase-instruction-digest", changed(instructions={"a.md": "sha256:" + "A" * 64}), POLICY_SHAPE, PATTERN_REASON, PATTERN)
no("policy-shape-missing-criterion", changed(rubric={**POLICY["rubric"], "criteria": {name: "t" for name in CHECK_NAMES[:-1]}}), POLICY_SHAPE,
   MISSING_REASON, REQUIRED)
no("policy-shape-extra-criterion", changed(rubric={**POLICY["rubric"], "criteria": {**{name: "t" for name in CHECK_NAMES}, "extra": "t"}}),
   POLICY_SHAPE, UNKNOWN_REASON, UNKNOWN)
no("policy-shape-human-review-is-an-int", changed(human_review=1), POLICY_SHAPE, TYPE_REASON, TYPE_OPERAND)
no("policy-shape-age-is-a-float", changed(max_source_age_seconds=1.0), POLICY_SHAPE, TYPE_REASON, TYPE_OPERAND)
no("policy-shape-age-is-a-bool", changed(max_review_age_seconds=True), POLICY_SHAPE, TYPE_REASON, TYPE_OPERAND)
no("policy-shape-age-is-zero", changed(max_source_age_seconds=0), POLICY_SHAPE, INTEGER_REASON, INTEGER_BOUND)
no("policy-shape-age-over-the-bound", changed(max_review_age_seconds=31536001), POLICY_SHAPE, INTEGER_REASON, INTEGER_BOUND)
no("policy-shape-claims-path-over-the-bound", changed(claims_path="c" * 1025), POLICY_SHAPE, STRING_REASON, STRING_BOUND)
no("policy-shape-first-bad-field-in-document-order", {**POLICY, "policy_id": "", "revision": 5}, POLICY_SHAPE, STRING_REASON, STRING_BOUND)
no("policy-shape-first-bad-field-in-document-order-reversed", {"revision": 5, **{k: v for k, v in POLICY.items() if k != "revision"}, "policy_id": ""},
   POLICY_SHAPE, TYPE_REASON, TYPE_OPERAND)
no("policy-shape-not-an-object", [POLICY], POLICY_SHAPE, TYPE_REASON, TYPE_OPERAND)
no("policy-shape-none", None, POLICY_SHAPE, TYPE_REASON, TYPE_OPERAND)

# ----------------------------------------------------------------------------- text
TEXT_SHAPE = ("isinstance(value, str)", 1)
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
                   ("one-letter-among-spaces", " " * 4095 + "a"), ("letter-after-whitespace-of-every-kind", " \t\r\n\x0b\x0c\x1c\x1d\x1e\x1f\x85\xa0      　a")):
    CASES.value("text", slug, args=[item])
CASES.value("text", "keyword-argument", kwargs={"value": "a"})
CASES.value("text", "maximum-by-keyword", args=["abc"], kwargs={"maximum": 3})
CASES.value("text", "maximum-given-positionally", args=["abc", 3])
CASES.value("text", "at-a-maximum-of-one", args=["a"], kwargs={"maximum": 1})
CASES.value("text", "at-a-larger-maximum", args=["x" * 4097], kwargs={"maximum": 4097})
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
CASES.refusal("text", "surrogate-in-text-at-a-larger-maximum", args=["x" * 4097 + "\ud800"], kwargs={"maximum": 4098}, raises=INVALID, message=UNICODE,
              guard=TEXT_SURROGATE)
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
              guard=REQUIRED)
CASES.refusal("validate_document_shape", "policy-has-an-extra-field", args=[changed(extra=1)], raises=INVALID, message=UNKNOWN_REASON, guard=UNKNOWN)
CASES.refusal("validate_document_shape", "policy-has-a-bad-identifier", args=[changed(policy_id="a\n")], raises=INVALID, message=PATTERN_REASON,
              guard=PATTERN)
CASES.refusal("validate_document_shape", "policy-age-over-the-bound", args=[changed(max_source_age_seconds=31536001)], raises=INVALID,
              message=INTEGER_REASON, guard=INTEGER_BOUND)
CASES.refusal("validate_document_shape", "policy-assurance-unknown", args=[changed(assurance="x")], raises=INVALID, message=ENUM_REASON, guard=ENUM)
CASES.refusal("validate_document_shape", "producer-digest-short", args=[{**PRODUCER, "manifest_id": "sha256:" + "a" * 63}], raises=INVALID,
              message=STRING_REASON, guard=STRING_BOUND)
CASES.refusal("validate_document_shape", "producer-extra-field", args=[{**PRODUCER, "extra": 1}], raises=INVALID, message=UNKNOWN_REASON,
              guard=UNKNOWN)
CASES.refusal("validate_document_shape", "inventory-unsorted-paths", args=[{**INVENTORY, "paths": ["b", "a"]}], raises="builtins.ValueError",
              message="review_dependency_members_invalid", guard=DISPATCH)
CASES.refusal("validate_document_shape", "inventory-empty-paths", args=[{**INVENTORY, "paths": []}], raises="builtins.ValueError",
              message="review_dependency_contract_invalid", guard=DISPATCH)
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
QUESTION = {"slug": "q1", "original_id": "o1", "question": "What is measured?"}
AUTHENTICATION = {"schema_version": "evidence-authentication/v1", "scheme": "hmac-sha256", "principal": "generator-1",
                  "key_id": "key-1", "role": "generator", "policy_id": "trust-1", "policy_revision": "1", "issued_at": STAMP,
                  "expires_at": "2026-01-02T00:00:00Z", "signature": "0" * 64}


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
    claim = {"id": "c1", "question_slug": "q1", "qualification": "supported", "text": "The claim.", "scope": "The scope.",
             "time": "The period.", "units": "The units.", "evidence": [], "premises": [], "derivation": None, "limitations": []}
    if v2:
        claim["calculations"] = []
    return {**claim, **changes}


def make_evidence(**changes):
    return {"source_id": "source-1", "record_sha256": H, "observed_at": STAMP, "capture": "primary", "quote": "A quote.",
            "location_hint": None, "anchor": None, **changes}


def make_anchored(**changes):
    return {**make_evidence(quote=None), "anchor": {"pointer": "/a/b", "expected": "42"}, **changes}


def make_calculation(**changes):
    return {"result_id": H, "pointer": "/graphs/g/outputs/o", "expected": "42", "form": "value", "unit": "m", "rounded": False, **changes}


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
            "verdicts": dict.fromkeys(CHECK_NAMES, "pass"), "rationale": "The evidence supports the claim.", "reviewed_at": STAMP,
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
                        "coordinate": "authority",
                        "kind": "authority",
                        "value": {
                            "content_hash": H,
                        },
                    },
                    {
                        "coordinate": "claims",
                        "kind": "claims_inventory",
                        "value": {
                            "ids": ["Sample"],
                            "schema_version": "evidence-strict-claims/v2",
                        },
                    },
                    {
                        "coordinate": "computation",
                        "kind": "computation",
                        "value": {
                            "definition": empty(),
                            "inputs": [
                                {
                                    "path": "sample.md",
                                    "sha256": H,
                                },
                            ],
                            "result": empty(),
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
                        "coordinate": "sample.md",
                        "kind": "instruction_bytes",
                        "value": {
                            "path": "sample.md",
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
                            "ids": ["Sample"],
                        },
                    },
                    {
                        "coordinate": "sample.md",
                        "kind": "source_bytes",
                        "value": {
                            "path": "sample.md",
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
                                    "normalized_path": "Sample",
                                    "provenance_paths": ["Sample"],
                                    "raw_paths": ["Sample"],
                                    "source_id": "source",
                                    "source_revision": H,
                                },
                            ],
                        },
                    },
                    {
                        "coordinate": "sample.md",
                        "kind": "source_record",
                        "value": {
                            "ancestry": [],
                            "grant": empty(),
                            "manifest_record": empty(),
                            "normalized_metadata": empty(),
                            "revision_descriptor": empty(),
                            "scrub": empty(),
                            "source_id": "source",
                            "source_revision": H,
                        },
                    },
                    {
                        "coordinate": "sample.md",
                        "kind": "workspace_material",
                        "value": {
                            "path": "sample.md",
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
                            "global_dependency_coordinates": [
                                {
                                    "coordinate": "authority",
                                    "kind": "authority",
                                },
                            ],
                            "role_names": ["critic"],
                        },
                        "truncated": False,
                    },
                    "computation": None,
                    "coverage": empty(),
                    "instructions": [
                        {
                            "path": "sample.md",
                            "sha256": H,
                            "text": "Sample",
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
                                    "path": "sample.txt",
                                    "size_bytes": 6,
                                    "sha256": H,
                                },
                            ],
                            "schema_version": "evidence-review-producer-manifest/v1",
                        },
                    },
                    "requirements": empty(),
                    "roles": [
                        {
                            "config_refs": ["Sample"],
                            "instructions": "Sample",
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
                "limitations": ["Sample"],
                "missing": [],
                "omitted": [],
                "scope_qualifiers": {
                    "claim_ids": ["Sample"],
                    "counter_question_slugs": ["Sample"],
                    "question_slugs": ["Sample"],
                    "source_ids": ["Sample"],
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
                    "claim_id": "claim",
                    "evidence": [],
                    "mechanical_result": "verified",
                    "original_id": "question",
                    "premises": [],
                    "qualification": "supported",
                    "question_slug": "question",
                    "scope": "Sample",
                    "semantic_approval": "not_evaluated",
                    "time": "Sample",
                    "units": "Sample",
                },
            ],
            "mechanical_reasons": [
                {
                    "claim_id": "claim",
                    "reasons": [],
                },
            ],
            "sources": [],
        },
        "producer_id": H,
        "questions": [
            {
                "body": "Sample",
                "canonical_mirrors": {
                    "answer_page": "sample.md",
                    "coverage_manifest": "sample.md",
                    "coverage_required": True,
                    "grounding": [],
                    "grounding_required": True,
                    "human_review_policies": [],
                    "human_review_required": False,
                    "source_ids": [],
                },
                "manifest_question": {
                    "original_id": "question",
                    "question": "Sample",
                    "slug": "question",
                },
                "path": "sample.md",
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
              "verdicts": dict.fromkeys(CHECK_NAMES, "pass"), "rationale": "The evidence supports the claim.",
              "reviewed_at": STAMP, "observation": {"basis_id": H, "claim_id": "claim", "producer_id": H, "reasons": []},
              "snapshot": {"policy": policy, "claim": deepcopy(material["claims"][0]),
                           "question": dict(material["questions"][0]["manifest_question"]), "metadata": empty(),
                           "question_body": "The question body.", "premises": [], "premise_questions": [],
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
    return {f"k{number}": 0 for number in range(count)}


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
doc("policy-version-1-at-its-largest-bounds", LARGEST_POLICY, POLICY_V1_ID)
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
doc("policy-version-2-at-its-largest-bounds", {**LARGEST_POLICY, "schema_version": POLICY_V2_ID, "review_basis_mode": "claim_dependencies_v1"},
    POLICY_V2_ID)
doc("policy-version-2-comes-back-with-sorted-keys", dict(reversed(list(POLICY_V2.items()))), POLICY_V2_ID)
doc("review-version-3-goes-through-the-dependency-contract", make_review3(), REVIEW_V3_ID)
CASES.value("document", "keyword-arguments", kwargs={"schema": POLICY_V1_ID, "value": POLICY})
CASES.value("document", "schema-before-value-by-keyword", kwargs={"schema": CLAIMS_V1_ID, "value": make_claims()})

# Schema names the stem does not know.
passes_the_tree("unknown-schema-name", {})
passes_the_tree("empty-schema-name", {}, "")
passes_the_tree("schema-name-none", {}, None)
passes_the_tree("schema-name-differs-by-case", POLICY, "Evidence-Strict-Policy/v1")
passes_the_tree("schema-name-with-a-trailing-line-feed", POLICY, POLICY_V1_ID + "\n")
passes_the_tree("schema-name-of-a-dependency-contract-the-legacy-set-lacks", POLICY, "evidence-strict-result/v3")
passes_the_tree("schema-name-is-an-int", {}, 1)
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
       "strict_schema_constant_invalid", CONST_VALUE)

# The tree walk. Depth counts the value as 1; a leaf inside n containers is at depth n + 1.
for depth in (1, 8, 15):
    passes_the_tree(f"depth-{depth + 1}-in-lists", nest_list(depth))
passes_the_tree("depth-16-in-objects", nest_dict(15))
passes_the_tree("depth-16-in-an-object-in-a-list", nest_list(7, nest_dict(8)))
doc_no("depth-17-in-lists", nest_list(16), "x", TREE, DOC_DEPTH)
doc_no("depth-17-in-objects", nest_dict(16), "x", TREE, DOC_DEPTH)
doc_no("depth-17-in-an-object-in-a-list", nest_list(8, nest_dict(8)), "x", TREE, DOC_DEPTH)
doc_no("depth-18-in-lists", nest_list(17), "x", TREE, DOC_DEPTH)
doc_no("depth-17-inside-a-review", put(make_review(1), "snapshot", "metadata", nest_dict(14)), REVIEW_V1_ID, TREE, DOC_DEPTH)
doc("depth-16-inside-a-review", put(make_review(1), "snapshot", "metadata", nest_dict(12)), REVIEW_V1_ID)
passes_the_tree("items-exactly-at-the-bound-counting-keys", flat_object(65536))
doc_no("items-one-over-the-bound-counting-keys", flat_object(65537), "x", TREE, DOC_NODES)

# Object size: 128 for every schema but the second review version, 4096 for that one.
passes_the_tree("object-with-128-keys", keys(128))
doc_no("object-with-129-keys", keys(129), "x", TREE_OBJECT, DOC_OBJECT)
doc_no("object-with-129-keys-in-a-first-version-review", keys(129), REVIEW_V1_ID, TREE_OBJECT, DOC_OBJECT)
doc_no("object-with-129-keys-in-a-second-version-review", keys(129), REVIEW_V2_ID, "strict_schema_field_missing", REQUIRED)
doc_no("object-with-4096-keys-in-a-second-version-review", keys(4096), REVIEW_V2_ID, "strict_schema_field_missing", REQUIRED)
doc_no("object-with-4097-keys-in-a-second-version-review", keys(4097), REVIEW_V2_ID, TREE_OBJECT, DOC_OBJECT)
doc_no("object-with-129-keys-inside-a-review", put(make_review(1), "snapshot", "metadata", keys(129)), REVIEW_V1_ID, TREE_OBJECT, DOC_OBJECT)
doc_no("object-with-129-keys-inside-a-second-version-review", put(make_review(2), "snapshot", "metadata", keys(129)), REVIEW_V2_ID,
       "strict_schema_object_bound", OBJECT_BOUND)
doc("object-with-128-keys-inside-a-review", put(make_review(1), "snapshot", "metadata", keys(128)), REVIEW_V1_ID)
doc_no("object-with-a-key-that-is-not-text", {1: "a"}, "x", TREE_OBJECT, DOC_KEYS)
doc_no("object-with-a-none-key", {None: "a"}, "x", TREE_OBJECT, DOC_KEYS)
doc_no("object-with-a-tuple-key", {(1, 2): "a"}, "x", TREE_OBJECT, DOC_KEYS)
doc_no("object-with-a-key-that-is-not-text-among-text-keys", {"a": 1, "b": 2, 3: 3}, "x", TREE_OBJECT, DOC_KEYS)
doc_no("object-with-a-key-that-is-not-text-deep-inside-a-list", [{"a": [{"a": {True: 1}}]}], "x", TREE_OBJECT, DOC_KEYS)

# Array size is 4096 everywhere; a tuple is not an array and is not counted.
passes_the_tree("array-with-4096-items", [0] * 4096)
doc_no("array-with-4097-items", [0] * 4097, "x", TREE_ARRAY, DOC_ARRAY)
doc_no("array-with-4097-items-inside-an-object", {"a": [0] * 4097}, "x", TREE_ARRAY, DOC_ARRAY)
doc_no("array-with-4097-items-inside-a-review", put(make_review(1), "snapshot", "metadata", {"a": [0] * 4097}), REVIEW_V1_ID, TREE_ARRAY,
       DOC_ARRAY)
doc("array-with-4096-items-inside-a-review", put(make_review(1), "snapshot", "metadata", {"a": [0] * 4096}), REVIEW_V1_ID)
passes_the_tree("tuple-with-4097-items-is-not-an-array", tuple([0] * 4097))

# String size: 65536 characters, keys included.
passes_the_tree("string-of-65536-characters", "x" * 65536)
doc_no("string-of-65537-characters", "x" * 65537, "x", TREE_STRING, DOC_STRING)
doc_no("object-key-of-65537-characters", {"x" * 65537: 0}, "x", TREE_STRING, DOC_STRING)
# The whole document, with its punctuation, against one mebibyte. (The strings alone are counted first and refused in the same
# words, so the same input is refused the same way whichever check runs.)
BIG = make_review(2)
doc_no("document-one-byte-over-the-byte-bound", padded(BIG, MAX_BYTES + 1), REVIEW_V2_ID, BYTES, DOC_BYTES)

# Past the tree walk the value is held to its schema; each kind of refusal of the shape checker reaches the reader.
doc_no("policy-lacks-a-field", without("revision"), POLICY_V1_ID, "strict_schema_field_missing", REQUIRED)
doc_no("policy-has-an-extra-field", changed(extra=1), POLICY_V1_ID, "strict_schema_unknown_field", UNKNOWN)
doc_no("policy-has-another-version", changed(schema_version="evidence-strict-policy/v9"), POLICY_V1_ID, "strict_schema_constant_invalid",
       CONST_VALUE)
doc_no("policy-is-a-list", [POLICY], POLICY_V1_ID, "strict_schema_type_invalid", TYPE_OPERAND)
doc_no("policy-is-none", None, POLICY_V1_ID, "strict_schema_type_invalid", TYPE_OPERAND)
doc_no("policy-field-has-the-wrong-type", changed(human_review=1), POLICY_V1_ID, "strict_schema_type_invalid", TYPE_OPERAND)
doc_no("policy-assurance-is-unknown", changed(assurance="none"), POLICY_V1_ID, "strict_schema_enum_invalid", ENUM)
doc_no("policy-identifier-is-too-long", changed(policy_id="a" * 129), POLICY_V1_ID, "strict_schema_string_bound", STRING_BOUND)
doc_no("policy-identifier-ends-in-a-line-feed", changed(policy_id="a\n"), POLICY_V1_ID, "strict_schema_pattern_invalid", PATTERN)
doc_no("policy-age-is-over-a-year", changed(max_source_age_seconds=31536001), POLICY_V1_ID, "strict_schema_integer_bound", INTEGER_BOUND)
doc_no("policy-has-no-instructions", changed(instructions={}), POLICY_V1_ID, "strict_schema_object_bound", OBJECT_BOUND)
doc_no("claims-evidence-quote-is-neither-text-nor-none", make_claims(make_claim(evidence=[make_evidence(quote=5)])), CLAIMS_V1_ID,
       "strict_schema_shape_invalid", NO_CHOICE)
doc_no("claims-have-no-question", make_claims(questions=[]), CLAIMS_V1_ID, "strict_schema_array_bound", ARRAY_BOUND)
doc_no("claims-version-1-carry-a-version-2-field", make_claims(make_claim(calculations=[])), CLAIMS_V1_ID, "strict_schema_unknown_field", UNKNOWN)
doc_no("claims-version-2-lack-the-calculations", make_claims(make_claim(), v2=True), CLAIMS_V2_ID, "strict_schema_field_missing", REQUIRED)
doc_no("review-version-2-lacks-the-computation", drop(make_review(2), "snapshot", "computation"), REVIEW_V2_ID, "strict_schema_field_missing",
       "set(schema.get(\"required\", [])) <= value.keys()")
doc_no("review-version-1-given-the-version-2-name", make_review(1), REVIEW_V2_ID, "strict_schema_constant_invalid", CONST_VALUE)

# A lone surrogate cannot be encoded: the tree walk, which measures the bytes of every string, meets it first.
# Not-a-number is met later, when the canonical bytes are made.
DOC_ENCODE = 'item.encode("utf-8")'
doc_no("metadata-holds-a-lone-surrogate", put(make_review(1), "snapshot", "metadata", {"a": "\ud800"}), REVIEW_V1_ID,
       interpreter_message("\ud800"), DOC_ENCODE, raises="builtins.UnicodeEncodeError")
doc_no("metadata-holds-a-lone-surrogate-as-a-key", put(make_review(1), "snapshot", "metadata", {"\udfff": 1}), REVIEW_V1_ID,
       interpreter_message("\udfff"), DOC_ENCODE, raises="builtins.UnicodeEncodeError")
doc_no("policy-text-holds-a-lone-surrogate", changed(claims_path="a\udc00b"), POLICY_V1_ID, interpreter_message("a\udc00b"),
       DOC_ENCODE, raises="builtins.UnicodeEncodeError")
NAN_REVIEW = put(make_review(1), "snapshot", "metadata", {"a": float("nan")})
doc_no("metadata-holds-nan", NAN_REVIEW, REVIEW_V1_ID, interpreter_message(NAN_REVIEW), DOC_CANONICAL, raises="builtins.ValueError")
doc_no("metadata-holds-infinity", put(make_review(1), "snapshot", "metadata", {"a": float("inf")}), REVIEW_V1_ID,
       interpreter_message(put(make_review(1), "snapshot", "metadata", {"a": float("inf")})), DOC_CANONICAL, raises="builtins.ValueError")
doc_no("metadata-holds-negative-infinity", put(make_review(1), "snapshot", "metadata", {"a": float("-inf")}), REVIEW_V1_ID,
       interpreter_message(put(make_review(1), "snapshot", "metadata", {"a": float("-inf")})), DOC_CANONICAL, raises="builtins.ValueError")

# The two versions that the dependency contract owns are refused by it, in its own words.
for slug, value in (("none", None), ("a-list", [POLICY_V2]), ("text", "policy"), ("an-int", 1), ("empty", {})):
    doc_no(f"policy-version-2-value-is-{slug}", value, POLICY_V2_ID, CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
doc_no("policy-version-2-lacks-the-basis-mode", drop(POLICY_V2, "review_basis_mode"), POLICY_V2_ID, CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
doc_no("policy-version-2-has-an-extra-field", {**POLICY_V2, "extra": 1}, POLICY_V2_ID, CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
doc_no("policy-version-2-has-the-version-1-name", {**POLICY_V2, "schema_version": POLICY_V1_ID}, POLICY_V2_ID, CONTRACT, DOC_DEPENDENCY,
       raises="builtins.ValueError")
doc_no("policy-version-2-has-no-instructions", {**POLICY_V2, "instructions": {}}, POLICY_V2_ID, CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
doc_no("policy-version-2-age-is-over-a-year", {**POLICY_V2, "max_review_age_seconds": 31536001}, POLICY_V2_ID, CONTRACT, DOC_DEPENDENCY,
       raises="builtins.ValueError")
doc_no("policy-version-2-human-review-is-an-int", {**POLICY_V2, "human_review": 1}, POLICY_V2_ID, CONTRACT, DOC_DEPENDENCY,
       raises="builtins.ValueError")
doc_no("policy-version-2-identifier-is-too-long", {**POLICY_V2, "policy_id": "a" * 129}, POLICY_V2_ID, CONTRACT, DOC_DEPENDENCY,
       raises="builtins.ValueError")
doc_no("policy-version-2-holds-a-lone-surrogate", {**POLICY_V2, "claims_path": "\ud800"}, POLICY_V2_ID, "review_dependency_value_invalid",
       DOC_DEPENDENCY, raises="builtins.ValueError")
REVIEW3 = make_review3()
doc_no("review-version-3-has-an-extra-field", {**REVIEW3, "extra": 1}, REVIEW_V3_ID, CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
doc_no("review-version-3-lacks-the-delivery", drop(REVIEW3, "delivery"), REVIEW_V3_ID, CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
doc_no("review-version-3-snapshot-claim-differs-from-the-material", put(REVIEW3, "snapshot", "claim", "id", "other"), REVIEW_V3_ID,
       "review_dependency_snapshot_invalid", DOC_DEPENDENCY, raises="builtins.ValueError")
doc_no("review-version-3-basis-does-not-hash-to-its-id", put(REVIEW3, "dependency_basis", "target_claim_id", "other"), REVIEW_V3_ID,
       "review_dependency_basis_id_invalid", DOC_DEPENDENCY, raises="builtins.ValueError")
doc_no("review-version-3-observation-names-an-unknown-reason", put(REVIEW3, "observation", "reasons", ["unknown_reason"]), REVIEW_V3_ID,
       "review_dependency_observation_invalid", DOC_DEPENDENCY, raises="builtins.ValueError")
doc_no("review-version-3-is-none", None, REVIEW_V3_ID, CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
# The shape is checked before the canonical bytes are made: a document that fails both is refused for its shape.
doc_no("shape-is-seen-before-the-canonical-bytes", put(NAN_REVIEW, "rationale", ""), REVIEW_V1_ID, "strict_schema_string_bound", STRING_BOUND)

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
    return {"id": "rubric", "revision": "1", "criteria": {**{name: f"{name} text" for name in CHECK_NAMES}, **changes}}


# Both versions are read the same way; what comes back is the canonical reading of the input.
pol("version-1", POLICY)
pol("version-2", POLICY_V2)
pol("version-1-at-its-largest-bounds", LARGEST_POLICY)
pol("version-2-at-its-largest-bounds", v2(LARGEST_POLICY))
pol("version-1-with-human-review", changed(human_review=True))
pol("version-1-artifact-checked", changed(assurance="artifact_checked"))
pol("version-2-with-human-review", v2(changed(human_review=True, assurance="artifact_checked")))
pol("version-1-keys-come-back-sorted", dict(reversed(list(POLICY.items()))))
pol("version-1-one-instruction", changed(instructions={"a.md": "sha256:" + "0" * 64}))
pol("version-2-sixteen-instructions", v2(changed(instructions={f"i/{number}.md": "sha256:" + "a" * 64 for number in range(16)})))
pol("version-1-ages-at-one", changed(max_source_age_seconds=1, max_review_age_seconds=1))
pol("version-1-ages-at-a-year", changed(max_source_age_seconds=31536000, max_review_age_seconds=31536000))
pol("version-2-ages-at-one", v2(changed(max_source_age_seconds=1, max_review_age_seconds=1)))
pol("version-2-ages-at-a-year", v2(changed(max_source_age_seconds=31536000, max_review_age_seconds=31536000)))
pol("version-1-source-age-largest-review-age-smallest", changed(max_source_age_seconds=31536000, max_review_age_seconds=1))
pol("version-1-source-age-smallest-review-age-largest", changed(max_source_age_seconds=1, max_review_age_seconds=31536000))
pol("version-1-identifiers-at-128", changed(policy_id="a" * 128, revision="9" * 128, rubric={**criteria(), "id": "b" * 128, "revision": "c" * 128}))
pol("version-1-identifier-with-every-allowed-punctuation", changed(policy_id="A.b_c-d", revision="0._-"))
pol("version-2-identifiers-at-128", v2(changed(policy_id="a" * 128, revision="9" * 128, rubric={**criteria(), "id": "b" * 128, "revision": "c" * 128})))
pol("version-1-criterion-at-4096", changed(rubric=criteria(units="u" * 4096)))
pol("version-1-criterion-of-one-character", changed(rubric=criteria(**dict.fromkeys(CHECK_NAMES, "x"))))
pol("version-1-criterion-with-inner-white-space", changed(rubric=criteria(time=" a\r\nb\t ")))
pol("version-1-criterion-with-non-ascii-text", changed(rubric=criteria(scope="é日本\U0001f600")))
pol("version-2-criterion-at-4096", v2(changed(rubric=criteria(counterevidence="c" * 4096))))
CASES.value("policy_document", "keyword-argument", kwargs={"value": POLICY})
for slug, path in (("one-name", "a"), ("two-names", "a/b"), ("with-dots-inside-names", "a.b/c.d.e"), ("with-dash-and-underscore", "a-b_c/d"),
                   ("with-a-space-inside-a-name", "a b/c"), ("with-a-leading-space-in-a-name", " a"), ("non-ascii", "é/日本.md"),
                   ("astral", "\U0001f600/a.md"), ("name-that-only-resembles-a-device", "com0"), ("device-name-with-more-letters", "console"),
                   ("device-name-as-a-parent-of-a-dotted-name", "x/auxiliary.md"), ("at-the-schema-bound", "c" * 1024),
                   ("name-with-a-dollar-and-an-at-sign", "$a/@b"), ("name-with-brackets", "[a]/{b}"), ("name-with-a-tilde", "~a/b~"),
                   ("name-ending-in-a-dash", "a-"), ("name-of-digits", "20260102")):
    pol(f"claims-path-{slug}", changed(claims_path=path))
pol("claims-path-version-2", v2(changed(claims_path="dir/claims.json")))
for slug, path in (("one-name", "a"), ("nested", "a/b/c.md"), ("non-ascii", "é.md"), ("of-4096-characters", "a" * 4096),
                   ("of-64-names", "/".join(["a"] * 64)), ("with-a-space", "a b.md")):
    pol(f"instruction-path-{slug}", changed(instructions={path: "sha256:" + "1" * 64}))
pol("instruction-paths-both-safe", changed(instructions={"b.md": "sha256:" + "1" * 64, "a.md": "sha256:" + "2" * 64}))

# The version of the document decides what the reader is.
for slug, version in (("none", None), ("an-int", 1), ("true", True), ("empty", ""), ("claims-version", CLAIMS_V1_ID),
                      ("review-version", REVIEW_V1_ID), ("unknown-version", "evidence-strict-policy/v3"), ("version-zero", "evidence-strict-policy/v0"),
                      ("upper-case", "EVIDENCE-STRICT-POLICY/V1"), ("trailing-line-feed", POLICY_V1_ID + "\n"), ("leading-space", " " + POLICY_V2_ID),
                      ("bytes", b"evidence-strict-policy/v1"), ("a-set", {"x"})):
    pol_no(f"schema-is-{slug}", changed(schema_version=version), UNSUPPORTED, POLICY_SCHEMA_REQUIRE)
for slug, version in (("a-list", ["evidence-strict-policy/v1"]), ("a-dict", {"a": 1})):
    pol_no(f"schema-is-{slug}-that-cannot-be-hashed", changed(schema_version=version),
           f"cannot use '{type(version).__name__}' as a set element (unhashable type: '{type(version).__name__}')", POLICY_SCHEMA_REQUIRE,
           raises="builtins.TypeError", backstop=DOC_SET)
pol_no("schema-is-missing", without("schema_version"), UNSUPPORTED, POLICY_SCHEMA_REQUIRE)
for slug, value in (("none", None), ("a-list-of-the-policy", [POLICY]), ("text", POLICY_V1_ID), ("an-int", 1), ("empty-list", []), ("a-tuple", (POLICY,)),
                    ("true", True), ("bytes", b"{}")):
    pol_no(f"value-is-{slug}", value, UNSUPPORTED, POLICY_SCHEMA_REQUIRE)
pol_no("value-is-empty", {}, UNSUPPORTED, POLICY_SCHEMA_REQUIRE)

# The claims path and every instruction path must be safe, relative, portable names.
for slug, path in (("absolute", "/claims.json"), ("parent", ".."), ("parent-inside", "a/../b"), ("hidden", ".claims"), ("hidden-inside", "a/.b"),
                   ("empty-name-inside", "a//b"), ("trailing-slash", "a/"), ("backslash", "a\\b"), ("colon", "a:b"), ("star", "a*b"),
                   ("question-mark", "a?b"), ("double-quote", 'a"b'), ("less-than", "a<b"), ("greater-than", "a>b"), ("pipe", "a|b"),
                   ("control-character", "a\x01b"), ("unit-separator", "a\x1fb"), ("delete", "a\x7fb"), ("trailing-line-feed", "claims.json\n"),
                   ("tab", "a\tb"), ("nul", "a\x00b"), ("trailing-space", "a "), ("trailing-dot", "a."), ("single-dot", "."),
                   ("device-con", "con"), ("device-con-in-capitals", "CON"), ("device-con-with-an-extension", "con.txt"),
                   ("device-in-a-directory", "a/nul"), ("device-prn", "prn"), ("device-aux", "aux.json"), ("device-com1", "COM1"),
                   ("device-com9-with-extension", "com9.x.y"), ("device-lpt1", "lpt1"), ("device-lpt9", "Lpt9.md"), ("device-nul", "NUL"),
                   ("name-ending-in-a-space-inside", "a /b"), ("name-ending-in-a-dot-inside", "a./b"), ("windows-drive", "C:/a"),
                   ("hidden-first-of-many", ".a/b/c"), ("unsafe-name-last-of-many", "a/b/c/..")):
    pol_no(f"claims-path-{slug}", changed(claims_path=path), UNSAFE_PATH, POLICY_CLAIMS_PATH)
for slug, path in (("absolute", "/a.md"), ("parent", "../a.md"), ("empty-name", "a//b.md"), ("hidden", ".a.md"), ("backslash", "a\\b.md"),
                   ("device", "con.md"), ("over-4096-characters", "a" * 4097), ("empty", ""), ("trailing-line-feed", "a.md\n"), ("trailing-dot", "a.")):
    pol_no(f"instruction-path-{slug}", changed(instructions={path: "sha256:" + "1" * 64}), UNSAFE_PATH, POLICY_INSTRUCTION_PATH)
pol_no("instruction-path-unsafe-among-safe-ones", changed(instructions={"a.md": "sha256:" + "1" * 64, "b.md": "sha256:" + "1" * 64, "c/..": "sha256:" + "1" * 64}),
       UNSAFE_PATH, POLICY_INSTRUCTION_PATH)
pol_no("claims-path-unsafe-version-2", v2(changed(claims_path="../claims.json")), UNSAFE_PATH, POLICY_CLAIMS_PATH)
pol_no("instruction-path-unsafe-version-2", v2(changed(instructions={"/a.md": "sha256:" + "1" * 64})), UNSAFE_PATH, POLICY_INSTRUCTION_PATH)
# A criterion the shape accepts (one character or more) can still be only white space.
for slug, name in (("support", "support"), ("source-suitability", "source_suitability"), ("scope", "scope"), ("time", "time"),
                   ("units", "units"), ("counterevidence", "counterevidence")):
    pol_no(f"criterion-{slug}-is-blank", changed(rubric=criteria(**{name: "   "})), "strict_text_invalid", POLICY_CRITERION)
for slug, blank in (("tab", "\t"), ("line-feed", "\n"), ("carriage-return-and-line-feed", "\r\n"), ("no-break-space", "\xa0"), ("ideographic-space", "　"),
                    ("next-line", "\x85"), ("form-feed", "\x0c")):
    pol_no(f"criterion-of-{slug}-only", changed(rubric=criteria(support=blank)), "strict_text_invalid", POLICY_CRITERION)
pol_no("criterion-blank-version-2", v2(changed(rubric=criteria(time=" "))), "strict_text_invalid", POLICY_CRITERION)
pol_no("two-criteria-blank", changed(rubric=criteria(support=" ", units=" ")), "strict_text_invalid", POLICY_CRITERION)

# What the shape or the dependency contract refuse is refused before the reader's own rules apply.
pol_no("lacks-a-field", without("claims_path"), "strict_schema_field_missing", REQUIRED)
pol_no("has-an-extra-field", changed(extra=1), "strict_schema_unknown_field", UNKNOWN)
pol_no("policy-identifier-over-128", changed(policy_id="a" * 129), "strict_schema_string_bound", STRING_BOUND)
pol_no("revision-over-128", changed(revision="a" * 129), "strict_schema_string_bound", STRING_BOUND)
pol_no("rubric-identifier-over-128", changed(rubric={**criteria(), "id": "a" * 129}), "strict_schema_string_bound", STRING_BOUND)
pol_no("rubric-revision-over-128", changed(rubric={**criteria(), "revision": "a" * 129}), "strict_schema_string_bound", STRING_BOUND)
pol_no("policy-identifier-empty", changed(policy_id=""), "strict_schema_string_bound", STRING_BOUND)
pol_no("policy-identifier-starts-with-a-dot", changed(policy_id=".a"), "strict_schema_pattern_invalid", PATTERN)
pol_no("policy-identifier-has-a-space", changed(policy_id="a b"), "strict_schema_pattern_invalid", PATTERN)
pol_no("policy-identifier-ends-in-a-line-feed", changed(policy_id="a\n"), "strict_schema_pattern_invalid", PATTERN)
pol_no("revision-is-not-ascii", changed(revision="é"), "strict_schema_pattern_invalid", PATTERN)
pol_no("claims-path-empty", changed(claims_path=""), "strict_schema_string_bound", STRING_BOUND)
pol_no("claims-path-over-1024", changed(claims_path="c" * 1025), "strict_schema_string_bound", STRING_BOUND)
pol_no("claims-path-is-not-text", changed(claims_path=5), "strict_schema_type_invalid", TYPE_OPERAND)
pol_no("assurance-is-unknown", changed(assurance="none"), "strict_schema_enum_invalid", ENUM)
pol_no("assurance-is-in-capitals", changed(assurance="HOST_ENFORCED"), "strict_schema_enum_invalid", ENUM)
pol_no("no-instructions", changed(instructions={}), "strict_schema_object_bound", OBJECT_BOUND)
pol_no("seventeen-instructions", changed(instructions={f"i{number}.md": "sha256:" + "f" * 64 for number in range(17)}), "strict_schema_object_bound", OBJECT_BOUND)
pol_no("instructions-is-a-list", changed(instructions=[]), "strict_schema_type_invalid", TYPE_OPERAND)
pol_no("instruction-digest-too-short", changed(instructions={"a.md": "sha256:" + "1" * 63}), "strict_schema_string_bound", STRING_BOUND)
pol_no("instruction-digest-too-long", changed(instructions={"a.md": "sha256:" + "1" * 65}), "strict_schema_string_bound", STRING_BOUND)
pol_no("instruction-digest-in-capitals", changed(instructions={"a.md": "sha256:" + "A" * 64}), "strict_schema_pattern_invalid", PATTERN)
pol_no("instruction-digest-without-the-prefix", changed(instructions={"a.md": "1" * 71}), "strict_schema_pattern_invalid", PATTERN)
pol_no("rubric-lacks-a-criterion", changed(rubric={"id": "r", "revision": "1", "criteria": {name: "t" for name in CHECK_NAMES[:-1]}}),
       "strict_schema_field_missing", REQUIRED)
pol_no("rubric-has-an-extra-criterion", changed(rubric={"id": "r", "revision": "1", "criteria": {**{name: "t" for name in CHECK_NAMES}, "x": "t"}}),
       "strict_schema_unknown_field", UNKNOWN)
pol_no("rubric-has-an-extra-field", changed(rubric={**criteria(), "x": 1}), "strict_schema_unknown_field", UNKNOWN)
pol_no("rubric-lacks-its-identifier", changed(rubric={"revision": "1", "criteria": criteria()["criteria"]}), "strict_schema_field_missing", REQUIRED)
pol_no("criterion-empty", changed(rubric=criteria(scope="")), "strict_schema_string_bound", STRING_BOUND)
pol_no("criterion-over-4096", changed(rubric=criteria(scope="s" * 4097)), "strict_schema_string_bound", STRING_BOUND)
pol_no("criterion-is-not-text", changed(rubric=criteria(scope=None)), "strict_schema_type_invalid", TYPE_OPERAND)
pol_no("human-review-is-an-int", changed(human_review=1), "strict_schema_type_invalid", TYPE_OPERAND)
pol_no("human-review-is-text", changed(human_review="false"), "strict_schema_type_invalid", TYPE_OPERAND)
for field in ("max_source_age_seconds", "max_review_age_seconds"):
    pol_no(f"{field.split('_')[1]}-age-is-zero", changed(**{field: 0}), "strict_schema_integer_bound", INTEGER_BOUND)
    pol_no(f"{field.split('_')[1]}-age-is-negative", changed(**{field: -1}), "strict_schema_integer_bound", INTEGER_BOUND)
    pol_no(f"{field.split('_')[1]}-age-is-one-over-a-year", changed(**{field: 31536001}), "strict_schema_integer_bound", INTEGER_BOUND)
    pol_no(f"{field.split('_')[1]}-age-is-a-float", changed(**{field: 1.0}), "strict_schema_type_invalid", TYPE_OPERAND)
    pol_no(f"{field.split('_')[1]}-age-is-true", changed(**{field: True}), "strict_schema_type_invalid", TYPE_OPERAND)
    pol_no(f"{field.split('_')[1]}-age-is-text", changed(**{field: "5"}), "strict_schema_type_invalid", TYPE_OPERAND)
pol_no("version-2-lacks-the-basis-mode", drop(v2(POLICY), "review_basis_mode"), CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
pol_no("version-2-has-another-basis-mode", {**v2(POLICY), "review_basis_mode": "other"}, CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
pol_no("version-1-has-a-basis-mode", {**POLICY, "review_basis_mode": "claim_dependencies_v1"}, "strict_schema_unknown_field", UNKNOWN)
pol_no("version-2-has-an-extra-field", {**v2(POLICY), "extra": 1}, CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
pol_no("version-2-assurance-is-unknown", v2(changed(assurance="none")), CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
pol_no("version-2-has-no-instructions", v2(changed(instructions={})), CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
pol_no("version-2-has-seventeen-instructions", v2(changed(instructions={f"i{number}.md": "sha256:" + "f" * 64 for number in range(17)})), CONTRACT,
       DOC_DEPENDENCY, raises="builtins.ValueError")
pol_no("version-2-age-is-zero", v2(changed(max_source_age_seconds=0)), CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
pol_no("version-2-age-is-over-a-year", v2(changed(max_review_age_seconds=31536001)), CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
pol_no("version-2-identifier-over-128", v2(changed(policy_id="a" * 129)), CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
pol_no("version-2-identifier-ends-in-a-line-feed", v2(changed(revision="1\n")), CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
pol_no("version-2-criterion-over-4096", v2(changed(rubric=criteria(time="t" * 4097))), CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
pol_no("version-2-lacks-a-criterion", v2(changed(rubric={"id": "r", "revision": "1", "criteria": {name: "t" for name in CHECK_NAMES[:-1]}})), CONTRACT,
       DOC_DEPENDENCY, raises="builtins.ValueError")
pol_no("version-2-human-review-is-an-int", v2(changed(human_review=1)), CONTRACT, DOC_DEPENDENCY, raises="builtins.ValueError")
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
    claims[0] = make_claim(True, id="c0", question_slug="q0", text="t" * 4096, scope="s" * 4096, time="m" * 4096, units="u" * 4096,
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
cla("version-2-no-claims", {"schema_version": CLAIMS_V2_ID, "questions": [dict(QUESTION)], "claims": []})
cla("version-1-keys-come-back-sorted", dict(reversed(list(make_claims().items()))))
cla("version-2-at-every-bound", at_limits())
CASES.value("claims_document", "keyword-argument", kwargs={"value": make_claims()})
for qualification in ("attributed", "supported", "contested", "insufficient_evidence"):
    cla(f"qualification-{qualification.replace('_', '-')}", make_claims(make_claim(qualification=qualification)))
cla("qualification-inference-with-a-premise", make_claims(make_claim(), inference()))
cla("inference-chain-of-three", make_claims(make_claim(), inference(), make_claim(id="c3", qualification="inference", premises=["c2", "c1"],
                                                                            derivation="From both.")))
cla("inference-premises-in-any-order", make_claims(make_claim(id="a"), make_claim(id="b"), make_claim(id="c", qualification="inference",
                                                                                                    premises=["b", "a"], derivation="x")))
cla("two-questions-two-claims", make_claims(make_claim(), make_claim(id="c2", question_slug="q2"), questions=[
    dict(QUESTION), {"slug": "q2", "original_id": "o1", "question": "Another?"}]))
cla("claim-ids-and-slugs-may-share-a-name", make_claims(make_claim(id="q1")))
cla("question-text-at-4096", make_claims(questions=[{**QUESTION, "question": "Q" * 4096}]))
cla("question-with-inner-white-space", make_claims(questions=[{**QUESTION, "question": " a\r\nb\t "}]))
cla("claim-text-with-non-ascii-and-line-ends", make_claims(make_claim(text="é日本\U0001f600\r\nb", scope="\n x \n", time="t u", units="\x00")))
cla("limitations-and-premises-listed", make_claims(make_claim(), make_claim(id="c2", limitations=["a", "b"]), make_claim(
    id="c3", qualification="inference", premises=["c1", "c2"], derivation="d", limitations=["c"])))
for slug, stamp in (("with-z", "2026-12-31T23:59:59Z"), ("with-a-positive-offset", "2026-01-01T00:00:00+14:00"),
                    ("with-a-negative-offset", "2026-01-01T00:00:00-08:00"), ("with-one-fraction-digit", "2026-01-01T00:00:00.1Z"),
                    ("with-six-fraction-digits", "2026-01-01T00:00:00.123456+00:00"), ("on-a-leap-day", "2024-02-29T12:00:00Z"),
                    ("at-the-longest-form", "2026-01-01T00:00:00.123456+00:00")):
    cla(f"evidence-observed-{slug}", make_claims(make_claim(evidence=[make_evidence(observed_at=stamp)])))
for capture in ("primary", "excerpt", "summary", "unknown"):
    cla(f"evidence-capture-{capture}", make_claims(make_claim(evidence=[make_evidence(capture=capture)])))
cla("evidence-quote-without-a-hint", make_claims(make_claim(evidence=[make_evidence()])))
cla("evidence-quote-with-a-hint", make_claims(make_claim(evidence=[make_evidence(location_hint="page 3")])))
cla("evidence-anchored", make_claims(make_claim(evidence=[make_anchored()])))
cla("evidence-quote-and-anchored-together-in-a-claim", make_claims(make_claim(evidence=[make_evidence(), make_anchored(source_id="s2")])))
cla("evidence-same-source-twice", make_claims(make_claim(evidence=[make_evidence(), make_evidence()])))
cla("version-2-calculation", make_claims(make_claim(True), inference(True, calculations=[make_calculation()]), v2=True))
cla("version-2-calculations-formatted-and-rounded", make_claims(make_claim(True), inference(True, calculations=[
    make_calculation(form="formatted", rounded=True, pointer="/aggregations/a/groups/0/metrics/m")]), v2=True))
cla("version-2-no-calculations-on-a-supported-claim", make_claims(make_claim(True, calculations=[]), v2=True))
cla("version-2-calculation-expected-at-512", make_claims(make_claim(True), inference(True, calculations=[make_calculation(expected="e" * 512)]), v2=True))
cla("version-2-calculation-unit-at-128", make_claims(make_claim(True), inference(True, calculations=[make_calculation(unit="u" * 128)]), v2=True))

# The version of the document decides what the reader is.
for slug, version in (("none", None), ("an-int", 1), ("empty", ""), ("policy-version", POLICY_V1_ID), ("unknown-version", "evidence-strict-claims/v3"),
                      ("version-zero", "evidence-strict-claims/v0"), ("upper-case", "EVIDENCE-STRICT-CLAIMS/V1"),
                      ("trailing-line-feed", CLAIMS_V1_ID + "\n"), ("a-set", {"x"})):
    cla_no(f"schema-is-{slug}", {**make_claims(), "schema_version": version}, UNSUPPORTED, CLAIMS_SCHEMA_REQUIRE)
for slug, version in (("a-list", [CLAIMS_V1_ID]), ("a-dict", {"a": 1})):
    cla_no(f"schema-is-{slug}-that-cannot-be-hashed", {**make_claims(), "schema_version": version},
           f"cannot use '{type(version).__name__}' as a set element (unhashable type: '{type(version).__name__}')", CLAIMS_SCHEMA_REQUIRE,
           raises="builtins.TypeError", backstop=DOC_SET)
for slug, value in (("none", None), ("a-list", [make_claims()]), ("text", CLAIMS_V1_ID), ("an-int", 1), ("empty", {}), ("a-tuple", (1,))):
    cla_no(f"value-is-{slug}", value, UNSUPPORTED, CLAIMS_SCHEMA_REQUIRE)

# Questions: a repeated name, and text that is only white space.
cla_no("question-slug-repeated", make_claims(questions=[dict(QUESTION), {**QUESTION, "original_id": "o2"}]), "strict_duplicate_question", CLAIMS_DUPLICATE_QUESTION)
cla_no("question-slug-repeated-after-another", make_claims(questions=[dict(QUESTION), {**QUESTION, "slug": "q2"}, {**QUESTION, "original_id": "o3"}]),
       "strict_duplicate_question", CLAIMS_DUPLICATE_QUESTION)
cla("question-slugs-differing-by-case-are-two", make_claims(make_claim(question_slug="Q1"), questions=[dict(QUESTION), {**QUESTION, "slug": "Q1"}]))
cla_no("question-is-blank", make_claims(questions=[{**QUESTION, "question": "   "}]), "strict_text_invalid", CLAIMS_QUESTION_TEXT)
cla_no("question-is-a-line-feed", make_claims(questions=[{**QUESTION, "question": "\n"}]), "strict_text_invalid", CLAIMS_QUESTION_TEXT)
cla_no("second-question-is-blank", make_claims(questions=[dict(QUESTION), {"slug": "q2", "original_id": "o2", "question": "\t"}]),
       "strict_text_invalid", CLAIMS_QUESTION_TEXT)
cla_no("first-question-blank-before-a-repeated-slug", make_claims(questions=[{**QUESTION, "question": " "}, dict(QUESTION)]), "strict_text_invalid",
       CLAIMS_QUESTION_TEXT)
cla_no("repeated-slug-is-seen-before-blank-text", make_claims(questions=[dict(QUESTION), {**QUESTION, "question": " "}]), "strict_duplicate_question",
       CLAIMS_DUPLICATE_QUESTION)

# Claims: names, the question each answers, and the four texts.
cla_no("claim-id-repeated", make_claims(make_claim(), make_claim()), "strict_duplicate_claim", CLAIMS_DUPLICATE_ID)
cla_no("claim-id-repeated-after-another", make_claims(make_claim(), make_claim(id="c2"), make_claim(id="c2")), "strict_duplicate_claim", CLAIMS_DUPLICATE_ID)
cla_no("claim-ids-differing-by-case-are-two-and-the-slug-is-unknown", make_claims(make_claim(), make_claim(id="C1", question_slug="Q1")),
       "strict_claim_scope_invalid", CLAIMS_SLUG_KNOWN)
cla_no("claim-names-an-unknown-question", make_claims(make_claim(question_slug="nope")), "strict_claim_scope_invalid", CLAIMS_SLUG_KNOWN)
cla_no("claim-names-a-question-by-another-case", make_claims(make_claim(question_slug="Q1")), "strict_claim_scope_invalid", CLAIMS_SLUG_KNOWN)
cla_no("second-claim-names-an-unknown-question", make_claims(make_claim(), make_claim(id="c2", question_slug="nope")), "strict_claim_scope_invalid",
       CLAIMS_SLUG_KNOWN)
for field in ("text", "scope", "time", "units"):
    cla_no(f"claim-{field}-is-blank", make_claims(make_claim(**{field: "   "})), "strict_text_invalid", CLAIMS_FIELD)
    cla_no(f"claim-{field}-is-white-space-of-every-kind", make_claims(make_claim(**{field: " \t\r\n\x0b\x0c 　"})), "strict_text_invalid", CLAIMS_FIELD)
cla_no("claim-fields-blank-in-the-last-claim", make_claims(make_claim(), make_claim(id="c2", units="\n")), "strict_text_invalid", CLAIMS_FIELD)
cla_no("claim-unknown-question-is-seen-before-blank-text", make_claims(make_claim(question_slug="nope", text=" ")), "strict_claim_scope_invalid", CLAIMS_SLUG_KNOWN)
cla_no("claim-repeated-id-is-seen-before-an-unknown-question", make_claims(make_claim(), make_claim(question_slug="nope")), "strict_duplicate_claim",
       CLAIMS_DUPLICATE_ID)
for note, slug in (("   ", "blank"), ("\n", "a-line-feed")):
    cla_no(f"limitation-is-{slug}", make_claims(make_claim(limitations=["fine", note])), "strict_text_invalid", CLAIMS_NOTE)
cla_no("limitation-is-blank-in-the-last-claim", make_claims(make_claim(), make_claim(id="c2", limitations=[" "])), "strict_text_invalid", CLAIMS_NOTE)

# Premises and derivation.
cla_no("premise-listed-twice", make_claims(make_claim(), make_claim(id="c2", qualification="inference", premises=["c1", "c1"], derivation="d")),
       "strict_duplicate_premise", CLAIMS_DUPLICATE_PREMISE)
cla_no("premise-listed-three-times-among-others", make_claims(make_claim(id="a"), make_claim(id="b"), make_claim(
    id="c", qualification="inference", premises=["a", "b", "a"], derivation="d")), "strict_duplicate_premise", CLAIMS_DUPLICATE_PREMISE)
cla_no("premise-listed-twice-on-a-claim-that-is-not-an-inference", make_claims(make_claim(), make_claim(id="c2", premises=["c1", "c1"])),
       "strict_duplicate_premise", CLAIMS_DUPLICATE_PREMISE)
cla_no("inference-without-premises", make_claims(make_claim(qualification="inference", derivation="d")), "strict_inference_premises_missing",
       CLAIMS_PREMISES_NEEDED)
cla_no("inference-without-premises-and-without-derivation", make_claims(make_claim(qualification="inference")), "strict_inference_premises_missing",
       CLAIMS_PREMISES_NEEDED)
cla_no("inference-without-a-derivation", make_claims(make_claim(), inference(derivation=None)), "strict_text_invalid", CLAIMS_DERIVATION)
cla_no("inference-with-a-blank-derivation", make_claims(make_claim(), inference(derivation="  ")), "strict_text_invalid", CLAIMS_DERIVATION)
cla_no("inference-with-a-line-feed-derivation", make_claims(make_claim(), inference(derivation="\n")), "strict_text_invalid", CLAIMS_DERIVATION)
for qualification in ("attributed", "supported", "contested", "insufficient_evidence"):
    name = qualification.replace("_", "-")
    cla_no(f"{name}-claim-with-a-premise", make_claims(make_claim(), make_claim(id="c2", qualification=qualification, premises=["c1"])),
           "strict_unexpected_derivation", CLAIMS_NO_DERIVATION)
    cla_no(f"{name}-claim-with-a-derivation", make_claims(make_claim(qualification=qualification, derivation="d")), "strict_unexpected_derivation",
           CLAIMS_NO_DERIVATION)
cla_no("claim-with-a-blank-derivation-that-is-not-an-inference", make_claims(make_claim(derivation=" ")), "strict_unexpected_derivation", CLAIMS_NO_DERIVATION)
cla_no("claim-with-an-empty-derivation-that-is-not-an-inference", make_claims(make_claim(derivation="")), "strict_schema_shape_invalid", NO_CHOICE)
cla_no("claim-with-a-premise-and-a-derivation-that-is-not-an-inference", make_claims(make_claim(), make_claim(id="c2", premises=["c1"], derivation="d")),
       "strict_unexpected_derivation", CLAIMS_NO_DERIVATION)
cla_no("premise-defined-later", make_claims(make_claim(id="c1", qualification="inference", premises=["c2"], derivation="d"), make_claim(id="c2")),
       "strict_premise_missing_or_cyclic", CLAIMS_RESOLVED)
cla_no("premise-is-the-claim-itself", make_claims(make_claim(qualification="inference", premises=["c1"], derivation="d")),
       "strict_premise_missing_or_cyclic", CLAIMS_RESOLVED)
cla_no("premise-is-nowhere", make_claims(make_claim(), make_claim(id="c2", qualification="inference", premises=["nowhere"], derivation="d")),
       "strict_premise_missing_or_cyclic", CLAIMS_RESOLVED)
cla_no("premise-is-nowhere-among-known-ones", make_claims(make_claim(), make_claim(id="c2", qualification="inference", premises=["c1", "nowhere"],
                                                                                   derivation="d")), "strict_premise_missing_or_cyclic", CLAIMS_RESOLVED)
cla_no("two-inferences-that-need-each-other", make_claims(
    make_claim(id="a", qualification="inference", premises=["b"], derivation="d"),
    make_claim(id="b", qualification="inference", premises=["a"], derivation="d")), "strict_premise_missing_or_cyclic", CLAIMS_RESOLVED)
cla_no("premise-differs-by-case", make_claims(make_claim(), make_claim(id="c2", qualification="inference", premises=["C1"], derivation="d")),
       "strict_premise_missing_or_cyclic", CLAIMS_RESOLVED)
cla_no("premise-of-a-later-claim-is-resolved-only-by-earlier-ones", make_claims(
    make_claim(id="a"), make_claim(id="b", qualification="inference", premises=["a", "c"], derivation="d"), make_claim(id="c")),
       "strict_premise_missing_or_cyclic", CLAIMS_RESOLVED)

# Evidence.
cla_no("evidence-source-is-blank", make_claims(make_claim(evidence=[make_evidence(source_id="  ")])), "strict_text_invalid", CLAIMS_SOURCE)
cla_no("evidence-source-is-a-tab", make_claims(make_claim(evidence=[make_evidence(source_id="\t")])), "strict_text_invalid", CLAIMS_SOURCE)
cla_no("evidence-second-source-is-blank", make_claims(make_claim(evidence=[make_evidence(), make_evidence(source_id=" ")])), "strict_text_invalid", CLAIMS_SOURCE)
for slug, stamp, message in (("without-a-zone", "2026-01-01T00:00:00", "timestamp_requires_explicit_timezone"),
                             ("date-only", "2026-01-01", "timestamp_requires_explicit_timezone"),
                             ("with-a-space-for-the-t", "2026-01-01 00:00:00Z", "timestamp_requires_explicit_timezone"),
                             ("with-a-lower-case-z", "2026-01-01T00:00:00z", "timestamp_requires_explicit_timezone"),
                             ("with-a-lower-case-t", "2026-01-01t00:00:00Z", "timestamp_requires_explicit_timezone"),
                             ("with-seven-fraction-digits", "2026-01-01T00:00:00.1234567Z", "timestamp_requires_explicit_timezone"),
                             ("with-an-empty-fraction", "2026-01-01T00:00:00.Z", "timestamp_requires_explicit_timezone"),
                             ("with-an-offset-without-a-colon", "2026-01-01T00:00:00+0000", "timestamp_requires_explicit_timezone"),
                             ("with-a-short-offset", "2026-01-01T00:00:00+00", "timestamp_requires_explicit_timezone"),
                             ("with-text-after-the-zone", "2026-01-01T00:00:00Z ", "timestamp_requires_explicit_timezone"),
                             ("with-a-trailing-line-feed", "2026-01-01T00:00:00Z\n", "timestamp_requires_explicit_timezone"),
                             ("with-arabic-indic-digits", "٢٠٢٦-01-01T00:00:00Z", "invalid_timestamp"),
                             ("with-a-single-digit-month", "2026-1-01T00:00:00Z", "timestamp_requires_explicit_timezone"),
                             ("in-month-thirteen", "2026-13-01T00:00:00Z", "invalid_timestamp"),
                             ("on-day-zero", "2026-01-00T00:00:00Z", "invalid_timestamp"),
                             ("on-february-thirtieth", "2026-02-30T00:00:00Z", "invalid_timestamp"),
                             ("on-a-leap-day-of-a-common-year", "2026-02-29T00:00:00Z", "invalid_timestamp"),
                             ("at-minute-sixty", "2026-01-01T00:60:00Z", "invalid_timestamp"),
                             ("at-second-sixty", "2026-01-01T00:00:60Z", "invalid_timestamp"),
                             ("with-an-offset-of-a-day", "2026-01-01T00:00:00+24:00", "invalid_timestamp")):
    cla_no(f"evidence-observed-{slug}", make_claims(make_claim(evidence=[make_evidence(observed_at=stamp)])), message, CLAIMS_OBSERVED)
cla_no("evidence-with-neither-quote-nor-anchor", make_claims(make_claim(evidence=[make_evidence(quote=None)])), "strict_grounding_form_invalid", CLAIMS_GROUNDING)
cla_no("evidence-with-both-quote-and-anchor", make_claims(make_claim(evidence=[make_evidence(anchor={"pointer": "/a", "expected": "1"})])),
       "strict_grounding_form_invalid", CLAIMS_GROUNDING)
cla_no("evidence-with-an-empty-quote-and-no-anchor", make_claims(make_claim(evidence=[make_evidence(quote="")])), "strict_schema_shape_invalid", NO_CHOICE)
cla_no("evidence-quote-is-blank", make_claims(make_claim(evidence=[make_evidence(quote="   ")])), "strict_text_invalid", CLAIMS_QUOTE)
cla_no("evidence-quote-is-a-line-feed", make_claims(make_claim(evidence=[make_evidence(quote="\r\n")])), "strict_text_invalid", CLAIMS_QUOTE)
cla_no("evidence-hint-is-blank", make_claims(make_claim(evidence=[make_evidence(location_hint=" ")])), "strict_text_invalid", CLAIMS_HINT)
cla_no("evidence-hint-is-a-tab", make_claims(make_claim(evidence=[make_evidence(location_hint="\t")])), "strict_text_invalid", CLAIMS_HINT)
cla_no("evidence-anchored-with-a-hint", make_claims(make_claim(evidence=[make_anchored(location_hint="page 3")])), "strict_anchor_location_invalid",
       CLAIMS_ANCHOR_HINT)
cla_no("evidence-anchored-with-a-blank-hint", make_claims(make_claim(evidence=[make_anchored(location_hint=" ")])), "strict_anchor_location_invalid",
       CLAIMS_ANCHOR_HINT)
cla_no("evidence-anchored-with-an-empty-hint", make_claims(make_claim(evidence=[make_anchored(location_hint="")])), "strict_schema_shape_invalid",
       NO_CHOICE)
cla_no("evidence-anchor-pointer-is-blank", make_claims(make_claim(evidence=[make_anchored(anchor={"pointer": "  ", "expected": "1"})])),
       "strict_text_invalid", CLAIMS_POINTER)
cla_no("evidence-anchor-expected-is-blank", make_claims(make_claim(evidence=[make_anchored(anchor={"pointer": "/a", "expected": "  "})])),
       "strict_text_invalid", CLAIMS_EXPECTED_ANCHOR)
cla_no("evidence-time-is-seen-before-the-grounding", make_claims(make_claim(evidence=[make_evidence(observed_at="2026-01-01", quote=None)])),
       "timestamp_requires_explicit_timezone", CLAIMS_OBSERVED)
cla_no("evidence-source-is-seen-before-the-time", make_claims(make_claim(evidence=[make_evidence(source_id=" ", observed_at="2026-01-01")])),
       "strict_text_invalid", CLAIMS_SOURCE)
cla_no("evidence-in-a-later-claim-is-refused", make_claims(make_claim(), make_claim(id="c2", evidence=[make_evidence(quote=None)])),
       "strict_grounding_form_invalid", CLAIMS_GROUNDING)

# Calculations of the second version.
cla_no("calculation-on-a-supported-claim", make_claims(make_claim(True, calculations=[make_calculation()]), v2=True),
       "strict_computation_requires_inference", CLAIMS_CALCULATION_KIND)
for qualification in ("attributed", "contested", "insufficient_evidence"):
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
cla_no("calculation-is-seen-before-the-repeated-id", make_claims(make_claim(True), make_claim(True, calculations=[make_calculation()]), v2=True),
       "strict_computation_requires_inference", CLAIMS_CALCULATION_KIND)

# What the shape refuses is refused before the reader's own rules apply.
cla_no("lacks-the-questions", drop(make_claims(), "questions"), "strict_schema_field_missing", REQUIRED)
cla_no("has-an-extra-field", {**make_claims(), "extra": 1}, "strict_schema_unknown_field", UNKNOWN)
cla_no("no-question", make_claims(questions=[]), "strict_schema_array_bound", ARRAY_BOUND)
cla_no("hundred-and-one-questions", make_claims(questions=[{"slug": f"q{number}", "original_id": "o", "question": "Q"} for number in range(101)]),
       "strict_schema_array_bound", ARRAY_BOUND)
cla_no("hundred-and-one-claims", make_claims(*[make_claim(id=f"c{number}") for number in range(101)]), "strict_schema_array_bound", ARRAY_BOUND)
cla_no("question-has-an-extra-field", make_claims(questions=[{**QUESTION, "x": 1}]), "strict_schema_unknown_field", UNKNOWN)
cla_no("question-slug-is-not-an-identifier", make_claims(questions=[{**QUESTION, "slug": "a b"}]), "strict_schema_pattern_invalid", PATTERN)
cla_no("question-slug-ends-in-a-line-feed", make_claims(questions=[{**QUESTION, "slug": "q\n"}]), "strict_schema_pattern_invalid", PATTERN)
cla_no("question-original-id-over-128", make_claims(questions=[{**QUESTION, "original_id": "o" * 129}]), "strict_schema_string_bound", STRING_BOUND)
cla_no("question-text-is-empty", make_claims(questions=[{**QUESTION, "question": ""}]), "strict_schema_string_bound", STRING_BOUND)
cla_no("question-text-over-4096", make_claims(questions=[{**QUESTION, "question": "Q" * 4097}]), "strict_schema_string_bound", STRING_BOUND)
cla_no("claim-id-is-empty", make_claims(make_claim(id="")), "strict_schema_string_bound", STRING_BOUND)
cla_no("claim-id-starts-with-a-dash", make_claims(make_claim(id="-a")), "strict_schema_pattern_invalid", PATTERN)
cla_no("claim-id-over-128", make_claims(make_claim(id="c" * 129)), "strict_schema_string_bound", STRING_BOUND)
cla_no("claim-qualification-is-unknown", make_claims(make_claim(qualification="probable")), "strict_schema_enum_invalid", ENUM)
cla_no("claim-qualification-differs-by-case", make_claims(make_claim(qualification="Supported")), "strict_schema_enum_invalid", ENUM)
cla_no("claim-text-is-empty", make_claims(make_claim(text="")), "strict_schema_string_bound", STRING_BOUND)
cla_no("claim-text-over-4096", make_claims(make_claim(text="t" * 4097)), "strict_schema_string_bound", STRING_BOUND)
cla_no("claim-lacks-the-scope", make_claims(drop(make_claim(), "scope")), "strict_schema_field_missing", REQUIRED)
cla_no("claim-has-an-extra-field", make_claims(make_claim(extra=1)), "strict_schema_unknown_field", UNKNOWN)
cla_no("claim-derivation-is-a-number", make_claims(make_claim(derivation=5)), "strict_schema_shape_invalid", NO_CHOICE)
cla_no("claim-limitations-are-seventeen", make_claims(make_claim(limitations=["a"] * 17)), "strict_schema_array_bound", ARRAY_BOUND)
cla_no("claim-limitation-is-empty", make_claims(make_claim(limitations=[""])), "strict_schema_string_bound", STRING_BOUND)
cla_no("claim-premises-are-thirty-three", make_claims(make_claim(premises=[f"p{number}" for number in range(33)])), "strict_schema_array_bound", ARRAY_BOUND)
cla_no("claim-premise-is-not-an-identifier", make_claims(make_claim(premises=["a b"])), "strict_schema_pattern_invalid", PATTERN)
cla_no("claim-evidence-is-seventeen", make_claims(make_claim(evidence=[make_evidence()] * 17)), "strict_schema_array_bound", ARRAY_BOUND)
cla_no("evidence-capture-is-unknown", make_claims(make_claim(evidence=[make_evidence(capture="full")])), "strict_schema_enum_invalid", ENUM)
cla_no("evidence-digest-is-short", make_claims(make_claim(evidence=[make_evidence(record_sha256="sha256:" + "1" * 63)])), "strict_schema_string_bound", STRING_BOUND)
cla_no("evidence-digest-is-in-capitals", make_claims(make_claim(evidence=[make_evidence(record_sha256="sha256:" + "A" * 64)])),
       "strict_schema_pattern_invalid", PATTERN)
cla_no("evidence-source-over-256", make_claims(make_claim(evidence=[make_evidence(source_id="s" * 257)])), "strict_schema_string_bound", STRING_BOUND)
cla_no("evidence-time-over-40-characters", make_claims(make_claim(evidence=[make_evidence(observed_at="2026-01-01T00:00:00.123456+00:00" + "0" * 9)])),
       "strict_schema_string_bound", STRING_BOUND)
cla_no("evidence-time-is-empty", make_claims(make_claim(evidence=[make_evidence(observed_at="")])), "strict_schema_string_bound", STRING_BOUND)
cla_no("evidence-hint-over-512", make_claims(make_claim(evidence=[make_evidence(location_hint="h" * 513)])), "strict_schema_shape_invalid", NO_CHOICE)
cla_no("evidence-quote-is-a-number", make_claims(make_claim(evidence=[make_evidence(quote=5)])), "strict_schema_shape_invalid", NO_CHOICE)
cla_no("evidence-anchor-pointer-over-512", make_claims(make_claim(evidence=[make_anchored(anchor={"pointer": "p" * 513, "expected": "1"})])),
       "strict_schema_shape_invalid", NO_CHOICE)
cla_no("evidence-anchor-lacks-the-expected-value", make_claims(make_claim(evidence=[make_anchored(anchor={"pointer": "/a"})])),
       "strict_schema_shape_invalid", NO_CHOICE)
cla_no("evidence-lacks-the-anchor", make_claims(make_claim(evidence=[drop(make_evidence(), "anchor")])), "strict_schema_field_missing", REQUIRED)
cla_no("version-2-lacks-the-calculations", make_claims(make_claim(), v2=True), "strict_schema_field_missing", REQUIRED)
cla_no("version-1-has-calculations", make_claims(make_claim(calculations=[])), "strict_schema_unknown_field", UNKNOWN)
cla_no("calculations-are-seventeen", make_claims(make_claim(True), inference(True, calculations=[make_calculation()] * 17), v2=True),
       "strict_schema_array_bound", ARRAY_BOUND)
cla_no("calculation-pointer-is-not-a-pointer", make_claims(make_claim(True), inference(True, calculations=[make_calculation(pointer="/x")]), v2=True),
       "strict_schema_pattern_invalid", PATTERN)
cla_no("calculation-form-is-unknown", make_claims(make_claim(True), inference(True, calculations=[make_calculation(form="raw")]), v2=True),
       "strict_schema_enum_invalid", ENUM)
cla_no("calculation-rounded-is-an-int", make_claims(make_claim(True), inference(True, calculations=[make_calculation(rounded=0)]), v2=True),
       "strict_schema_type_invalid", TYPE_OPERAND)
cla_no("calculation-expected-over-512", make_claims(make_claim(True), inference(True, calculations=[make_calculation(expected="e" * 513)]), v2=True),
       "strict_schema_string_bound", STRING_BOUND)
cla_no("calculation-unit-over-128", make_claims(make_claim(True), inference(True, calculations=[make_calculation(unit="u" * 129)]), v2=True),
       "strict_schema_string_bound", STRING_BOUND)
cla_no("calculation-result-id-is-short", make_claims(make_claim(True), inference(True, calculations=[make_calculation(result_id="sha256:" + "1" * 63)]),
                                                     v2=True), "strict_schema_string_bound", STRING_BOUND)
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
rev("version-3", make_review3())
rev("version-1-keys-come-back-sorted", dict(reversed(list(make_review(1).items()))))
rev("version-2-with-a-computation", review_of(2, "snapshot", "computation", COMPUTATION))
rev("version-1-verdicts-mixed", review_of(1, "verdicts", {"support": "pass", "source_suitability": "fail", "scope": "unknown", "time": "pass",
                                                          "units": "fail", "counterevidence": "unknown"}))
rev("version-2-verdicts-all-fail", review_of(2, "verdicts", dict.fromkeys(CHECK_NAMES, "fail")))
rev("version-1-verdicts-all-unknown", review_of(1, "verdicts", dict.fromkeys(CHECK_NAMES, "unknown")))
rev("version-1-rationale-at-4096", review_of(1, "rationale", "r" * 4096))
rev("version-1-rationale-of-one-character", review_of(1, "rationale", "r"))
rev("version-1-rationale-with-inner-white-space-and-non-ascii", review_of(1, "rationale", " é日本\U0001f600\r\nb\t "))
for slug, stamp in (("with-z", "2026-12-31T23:59:59Z"), ("with-a-positive-offset", "2026-01-01T00:00:00+14:00"),
                    ("with-a-negative-offset", "2026-01-01T00:00:00-08:00"), ("with-one-fraction-digit", "2026-01-01T00:00:00.1Z"),
                    ("with-six-fraction-digits", "2026-01-01T00:00:00.123456+00:00"), ("on-a-leap-day", "2024-02-29T12:00:00Z")):
    rev(f"version-2-reviewed-{slug}", review_of(2, "reviewed_at", stamp))
rev("version-1-observation-reasons-at-32", review_of(1, "observation", "reasons", [f"r{number}" for number in range(32)]))
rev("version-1-observation-reasons-are-any-identifiers", review_of(1, "observation", "reasons", ["z.b", "a_c", "9-x", "strict_evidence_missing", "z.b"]))
rev("version-1-observation-names-another-producer", review_of(1, "observation", "producer_id", OTHER))
rev("version-2-source-revisions-at-64", review_of(2, "snapshot", "source_revisions", {f"s{number}": H for number in range(64)}))
rev("version-1-premises-at-31", review_of(1, "snapshot", "premises", [make_claim(id=f"p{number}") for number in range(31)] + [make_claim(id="p31")]))
rev("version-2-premises-with-calculations", review_of(2, "snapshot", "premises", [make_claim(True, id="p1"), make_claim(True, id="p2", calculations=[make_calculation()])]))
rev("version-2-claim-with-evidence-and-calculations", review_of(2, "snapshot", "claim", make_claim(
    True, qualification="inference", premises=["p1"], derivation="d", evidence=[make_evidence(), make_anchored()], limitations=["l"],
    calculations=[make_calculation()])))
rev("version-1-metadata-is-free-form", review_of(1, "snapshot", "metadata", {"b": [1, 2.5, None, True, "é"], "a": {"deep": {"er": [[]]}}}))
rev("version-1-authentication-fields-at-256", review_of(1, "generator", "authentication", {**AUTHENTICATION, "principal": "p" * 256, "key_id": "k" * 256,
                                                                                         "policy_id": "i" * 256, "policy_revision": "r" * 256}))
rev("version-1-authentication-times-are-not-read", review_of(1, "generator", "authentication", {**AUTHENTICATION, "issued_at": "not a time",
                                                                                               "expires_at": "x" * 40}))
rev("version-1-authentication-signature-in-hex", review_of(1, "generator", "authentication", {**AUTHENTICATION, "signature": "0123456789abcdef" * 4}))
rev("version-1-snapshot-policy-at-its-largest-bounds", review_of(1, "snapshot", "policy", LARGEST_POLICY))
rev("version-2-snapshot-policy-with-human-review", review_of(2, "snapshot", "policy", changed(human_review=True, assurance="artifact_checked")))
rev("version-1-snapshot-question-is-not-checked-against-the-claim", review_of(1, "snapshot", "question", {"slug": "other", "original_id": "o", "question": "Q?"}))
rev("version-1-claim-and-observation-bind-a-different-name", {**make_review(1), "claim_id": "other", "observation": {
    **make_review(1)["observation"], "claim_id": "other"}, "snapshot": {**make_review(1)["snapshot"], "claim": make_claim(id="other")}})
rev("version-1-basis-and-observation-bind-another-digest", {**make_review(1), "basis_id": OTHER, "observation": {**make_review(1)["observation"], "basis_id": OTHER},
                                                         "generator": make_review(1)["generator"]})
# The version-3 branch reads neither the rationale nor the time, and takes any reasons the contract allows.
rev("version-3-reads-no-rationale-no-time-and-any-allowed-reason", {**put(make_review3(), "observation", "reasons", [
    "strict_capture_insufficient", "strict_evidence_missing"]), "rationale": "   ", "reviewed_at": "not a time"})
CASES.value("review_document", "keyword-argument", kwargs={"value": make_review(1)})

# The version of the document decides what the reader is.
for slug, version in (("none", None), ("an-int", 1), ("empty", ""), ("policy-version", POLICY_V1_ID), ("claims-version", CLAIMS_V1_ID),
                      ("unknown-version", "evidence-strict-review/v4"), ("version-zero", "evidence-strict-review/v0"),
                      ("upper-case", "EVIDENCE-STRICT-REVIEW/V1"), ("trailing-line-feed", REVIEW_V1_ID + "\n"), ("a-set", {"x"}),
                      ("version-3-with-a-trailing-line-feed", REVIEW_V3_ID + "\n")):
    rev_no(f"schema-is-{slug}", {**make_review(1), "schema_version": version}, UNSUPPORTED, REVIEW_SCHEMA_REQUIRE)
for slug, version in (("a-list", [REVIEW_V1_ID]), ("a-dict", {"a": 1})):
    rev_no(f"schema-is-{slug}-that-cannot-be-hashed", {**make_review(1), "schema_version": version},
           f"cannot use '{type(version).__name__}' as a set element (unhashable type: '{type(version).__name__}')", REVIEW_SCHEMA_REQUIRE,
           raises="builtins.TypeError", backstop=DOC_SET)
for slug, value in (("none", None), ("a-list", [make_review(1)]), ("text", REVIEW_V1_ID), ("an-int", 1), ("empty", {}), ("a-tuple", (1,))):
    rev_no(f"value-is-{slug}", value, UNSUPPORTED, REVIEW_SCHEMA_REQUIRE)

# The rationale, the time, and the bindings between the review and its observation and snapshot.
for version in (1, 2):
    rev_no(f"version-{version}-rationale-is-blank", review_of(version, "rationale", "   "), "strict_text_invalid", REVIEW_RATIONALE)
rev_no("rationale-is-a-line-feed", review_of(1, "rationale", "\n"), "strict_text_invalid", REVIEW_RATIONALE)
rev_no("rationale-is-white-space-of-every-kind", review_of(1, "rationale", " \t\r\n\x0b\x0c 　"), "strict_text_invalid", REVIEW_RATIONALE)
for slug, stamp, message in (("without-a-zone", "2026-01-01T00:00:00", "timestamp_requires_explicit_timezone"),
                             ("date-only", "2026-01-01", "timestamp_requires_explicit_timezone"),
                             ("with-a-space-for-the-t", "2026-01-01 00:00:00Z", "timestamp_requires_explicit_timezone"),
                             ("with-seven-fraction-digits", "2026-01-01T00:00:00.1234567Z", "timestamp_requires_explicit_timezone"),
                             ("with-a-trailing-line-feed", "2026-01-01T00:00:00Z\n", "timestamp_requires_explicit_timezone"),
                             ("in-month-thirteen", "2026-13-01T00:00:00Z", "invalid_timestamp"),
                             ("on-february-thirtieth", "2026-02-30T00:00:00Z", "invalid_timestamp"),
                             ("at-minute-sixty", "2026-01-01T00:60:00Z", "invalid_timestamp")):
    rev_no(f"reviewed-{slug}", review_of(1, "reviewed_at", stamp), message, REVIEW_TIME)
rev_no("reviewed-without-a-zone-version-2", review_of(2, "reviewed_at", "2026-01-01T00:00:00"), "timestamp_requires_explicit_timezone", REVIEW_TIME)
rev_no("observation-binds-another-basis", review_of(1, "observation", "basis_id", OTHER), "strict_observation_binding_invalid", REVIEW_BASIS)
rev_no("observation-binds-another-claim", review_of(1, "observation", "claim_id", "other"), "strict_observation_binding_invalid", REVIEW_CLAIM)
rev_no("observation-binds-another-claim-in-case", review_of(2, "observation", "claim_id", "C1"), "strict_observation_binding_invalid", REVIEW_CLAIM)
rev_no("snapshot-holds-another-claim", review_of(1, "snapshot", "claim", make_claim(id="other")), "strict_snapshot_claim_mismatch", REVIEW_SNAPSHOT_CLAIM)
rev_no("snapshot-holds-another-claim-version-2", review_of(2, "snapshot", "claim", make_claim(True, id="other")), "strict_snapshot_claim_mismatch",
       REVIEW_SNAPSHOT_CLAIM)
rev_no("snapshot-claim-differs-in-case", review_of(1, "snapshot", "claim", make_claim(id="C1")), "strict_snapshot_claim_mismatch", REVIEW_SNAPSHOT_CLAIM)
rev_no("snapshot-claim-differs-by-a-trailing-letter", review_of(1, "snapshot", "claim", make_claim(id="c1x")), "strict_snapshot_claim_mismatch",
       REVIEW_SNAPSHOT_CLAIM)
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
for version in (1, 2):
    rev_no(f"version-{version}-snapshot-policy-claims-path-is-absolute", review_of(version, "snapshot", "policy", changed(claims_path="/claims.json")),
           UNSAFE_PATH, POLICY_CLAIMS_PATH)
rev_no("snapshot-policy-claims-path-has-a-parent", review_of(1, "snapshot", "policy", changed(claims_path="a/../b")), UNSAFE_PATH, POLICY_CLAIMS_PATH)
rev_no("snapshot-policy-claims-path-is-a-device", review_of(1, "snapshot", "policy", changed(claims_path="aux")), UNSAFE_PATH, POLICY_CLAIMS_PATH)
rev_no("snapshot-policy-instruction-path-is-unsafe", review_of(1, "snapshot", "policy", changed(instructions={"../a.md": H})), UNSAFE_PATH,
       POLICY_INSTRUCTION_PATH)
rev_no("snapshot-policy-instruction-path-is-empty", review_of(2, "snapshot", "policy", changed(instructions={"": H})), UNSAFE_PATH, POLICY_INSTRUCTION_PATH)
rev_no("snapshot-policy-criterion-is-blank", review_of(1, "snapshot", "policy", changed(rubric=criteria(units="  "))), "strict_text_invalid", POLICY_CRITERION)
rev_no("snapshot-policy-criterion-is-blank-version-2", review_of(2, "snapshot", "policy", changed(rubric=criteria(support="\t"))), "strict_text_invalid",
       POLICY_CRITERION)
rev_no("snapshot-policy-is-version-2-in-a-version-1-review", review_of(1, "snapshot", "policy", POLICY_V2), "strict_schema_unknown_field", UNKNOWN)
rev_no("snapshot-policy-lacks-a-field", review_of(1, "snapshot", "policy", without("claims_path")), "strict_schema_field_missing", REQUIRED)
rev_no("snapshot-policy-has-an-extra-field", review_of(2, "snapshot", "policy", changed(extra=1)), "strict_schema_unknown_field", UNKNOWN)
rev_no("snapshot-policy-age-is-zero", review_of(1, "snapshot", "policy", changed(max_review_age_seconds=0)), "strict_schema_integer_bound", INTEGER_BOUND)

# What the shape refuses is refused before the reader's own rules apply.
rev_no("lacks-the-generator", drop(make_review(1), "generator"), "strict_schema_field_missing", REQUIRED)
rev_no("lacks-the-snapshot", drop(make_review(2), "snapshot"), "strict_schema_field_missing", REQUIRED)
rev_no("has-an-extra-field", {**make_review(1), "extra": 1}, "strict_schema_unknown_field", UNKNOWN)
rev_no("version-1-snapshot-has-a-computation", review_of(1, "snapshot", "computation", None), "strict_schema_unknown_field", UNKNOWN)
rev_no("version-2-snapshot-lacks-the-computation", drop(make_review(2), "snapshot", "computation"), "strict_schema_field_missing", REQUIRED)
rev_no("version-2-computation-is-not-a-result", review_of(2, "snapshot", "computation", {"status": "passed"}), "strict_schema_shape_invalid", NO_CHOICE)
rev_no("version-2-computation-status-is-unknown", review_of(2, "snapshot", "computation", {**COMPUTATION, "status": "ok"}), "strict_schema_shape_invalid", NO_CHOICE)
rev_no("version-2-claim-lacks-the-calculations", review_of(2, "snapshot", "claim", make_claim()), "strict_schema_field_missing", REQUIRED)
rev_no("version-1-claim-has-calculations", review_of(1, "snapshot", "claim", make_claim(True)), "strict_schema_unknown_field", UNKNOWN)
rev_no("basis-is-short", review_of(1, "basis_id", "sha256:" + "1" * 63), "strict_schema_string_bound", STRING_BOUND)
rev_no("basis-is-in-capitals", review_of(1, "basis_id", "sha256:" + "A" * 64), "strict_schema_pattern_invalid", PATTERN)
rev_no("claim-id-is-not-an-identifier", review_of(1, "claim_id", "a b"), "strict_schema_pattern_invalid", PATTERN)
rev_no("claim-id-over-128", review_of(1, "claim_id", "c" * 129), "strict_schema_string_bound", STRING_BOUND)
rev_no("verdict-is-unknown", review_of(1, "verdicts", {**make_review(1)["verdicts"], "scope": "maybe"}), "strict_schema_enum_invalid", ENUM)
rev_no("verdict-is-in-capitals", review_of(1, "verdicts", {**make_review(1)["verdicts"], "scope": "PASS"}), "strict_schema_enum_invalid", ENUM)
rev_no("verdict-is-true", review_of(1, "verdicts", {**make_review(1)["verdicts"], "scope": True}), "strict_schema_enum_invalid", ENUM)
rev_no("verdict-is-missing", review_of(1, "verdicts", drop(make_review(1)["verdicts"], "time")), "strict_schema_field_missing", REQUIRED)
rev_no("verdict-is-extra", review_of(1, "verdicts", {**make_review(1)["verdicts"], "extra": "pass"}), "strict_schema_unknown_field", UNKNOWN)
rev_no("rationale-is-empty", review_of(1, "rationale", ""), "strict_schema_string_bound", STRING_BOUND)
rev_no("rationale-over-4096", review_of(1, "rationale", "r" * 4097), "strict_schema_string_bound", STRING_BOUND)
rev_no("rationale-is-not-text", review_of(1, "rationale", None), "strict_schema_type_invalid", TYPE_OPERAND)
rev_no("reviewed-time-over-40-characters", review_of(1, "reviewed_at", "2026-01-01T00:00:00.123456+00:00" + "0" * 9), "strict_schema_string_bound", STRING_BOUND)
rev_no("reviewed-time-is-empty", review_of(1, "reviewed_at", ""), "strict_schema_string_bound", STRING_BOUND)
rev_no("authentication-role-is-not-the-generator", review_of(1, "generator", "authentication", {**AUTHENTICATION, "role": "evaluator"}),
       "strict_schema_constant_invalid", CONST_VALUE)
rev_no("authentication-scheme-is-unknown", review_of(1, "generator", "authentication", {**AUTHENTICATION, "scheme": "none"}),
       "strict_schema_constant_invalid", CONST_VALUE)
rev_no("authentication-signature-is-short", review_of(1, "generator", "authentication", {**AUTHENTICATION, "signature": "0" * 63}),
       "strict_schema_string_bound", STRING_BOUND)
rev_no("authentication-signature-is-in-capitals", review_of(1, "generator", "authentication", {**AUTHENTICATION, "signature": "A" * 64}),
       "strict_schema_pattern_invalid", PATTERN)
rev_no("authentication-principal-over-256", review_of(1, "generator", "authentication", {**AUTHENTICATION, "principal": "p" * 257}),
       "strict_schema_string_bound", STRING_BOUND)
rev_no("authentication-lacks-the-key", review_of(1, "generator", "authentication", drop(AUTHENTICATION, "key_id")), "strict_schema_field_missing", REQUIRED)
rev_no("generator-payload-names-another-version", review_of(1, "generator", "payload", "schema_version", "evidence-strict-authorship/v2"),
       "strict_schema_constant_invalid", CONST_VALUE)
rev_no("generator-payload-has-an-extra-field", review_of(1, "generator", "payload", "extra", 1), "strict_schema_unknown_field", UNKNOWN)
rev_no("observation-reasons-over-32", review_of(1, "observation", "reasons", [f"r{number}" for number in range(33)]), "strict_schema_array_bound", ARRAY_BOUND)
rev_no("observation-reason-is-not-an-identifier", review_of(1, "observation", "reasons", ["a b"]), "strict_schema_pattern_invalid", PATTERN)
rev_no("observation-lacks-the-producer", review_of(1, "observation", drop(make_review(1)["observation"], "producer_id")), "strict_schema_field_missing", REQUIRED)
rev_no("snapshot-premises-over-32", review_of(1, "snapshot", "premises", [make_claim(id=f"p{number}") for number in range(33)]), "strict_schema_array_bound",
       ARRAY_BOUND)
rev_no("snapshot-source-revisions-over-64", review_of(2, "snapshot", "source_revisions", {f"s{number}": H for number in range(65)}),
       "strict_schema_object_bound", OBJECT_BOUND)
rev_no("snapshot-source-revision-is-not-a-digest", review_of(2, "snapshot", "source_revisions", {"s": "x"}), "strict_schema_string_bound", STRING_BOUND)
rev_no("snapshot-metadata-is-a-list", review_of(1, "snapshot", "metadata", []), "strict_schema_type_invalid", TYPE_OPERAND)
rev_no("snapshot-question-lacks-the-text", review_of(1, "snapshot", "question", {"slug": "q1", "original_id": "o1"}), "strict_schema_field_missing", REQUIRED)
rev_no("snapshot-claim-has-an-unknown-qualification", review_of(1, "snapshot", "claim", make_claim(qualification="probable")), "strict_schema_enum_invalid", ENUM)
rev_no("snapshot-claim-premise-has-an-unknown-capture", review_of(1, "snapshot", "premises", [make_claim(id="p", evidence=[make_evidence(capture="x")])]),
       "strict_schema_enum_invalid", ENUM)
rev_no("snapshot-holds-a-lone-surrogate", review_of(1, "snapshot", "metadata", {"a": "\ud800"}), interpreter_message("\ud800"), DOC_ENCODE,
       raises="builtins.UnicodeEncodeError")
rev_no("rationale-holds-a-lone-surrogate", review_of(1, "rationale", "ok\udc00"), interpreter_message("ok\udc00"), DOC_ENCODE, raises="builtins.UnicodeEncodeError")

# Version 3 is read by the dependency contract, in its own words, and then by the policy reader.
REVIEW3 = make_review3()
for slug, value, message in (("has-an-extra-field", {**REVIEW3, "extra": 1}, CONTRACT), ("lacks-the-delivery", drop(REVIEW3, "delivery"), CONTRACT),
                             ("names-another-basis", put(REVIEW3, "basis_id", OTHER), CONTRACT),
                             ("snapshot-claim-differs-from-the-material", put(REVIEW3, "snapshot", "claim", "id", "other"), "review_dependency_snapshot_invalid"),
                             ("basis-does-not-hash-to-its-id", put(REVIEW3, "dependency_basis", "target_claim_id", "other"), "review_dependency_basis_id_invalid"),
                             ("observation-names-an-unknown-reason", put(REVIEW3, "observation", "reasons", ["unknown_reason"]),
                              "review_dependency_observation_invalid"),
                             ("observation-names-reasons-out-of-order", put(REVIEW3, "observation", "reasons", ["strict_evidence_missing", "strict_capture_insufficient"]),
                              "review_dependency_observation_invalid"),
                             ("generator-payload-differs", put(REVIEW3, "generator", "payload", "claim_id", "other"), CONTRACT),
                             ("delivery-names-another-material", put(REVIEW3, "delivery", "semantic_material_id", OTHER), CONTRACT),
                             ("metadata-is-not-a-typed-node", put(REVIEW3, "snapshot", "metadata", {}), CONTRACT),
                             ("snapshot-policy-is-version-1", put(REVIEW3, "snapshot", "policy", POLICY), CONTRACT),
                             ("snapshot-policy-has-no-basis-mode", put(REVIEW3, "snapshot", "policy", drop(REVIEW3["snapshot"]["policy"], "review_basis_mode")), CONTRACT),
                             ("snapshot-has-a-premise-the-material-lacks", put(REVIEW3, "snapshot", "premises", [make_claim(True, id="p")]), "review_dependency_snapshot_invalid"),
                             ("claim-schema-version-differs-from-the-basis", put(REVIEW3, "claim_schema_version", CLAIMS_V1_ID), CONTRACT),
                             ("is-none", None, UNSUPPORTED)):
    rev_no(f"version-3-{slug}", value, message, REVIEW_SCHEMA_REQUIRE if value is None else DOC_DEPENDENCY,
           raises=INVALID if value is None else "builtins.ValueError")
rev_no("version-3-snapshot-policy-claims-path-is-absolute", put(REVIEW3, "snapshot", "policy", "claims_path", "/claims.json"), UNSAFE_PATH, POLICY_CLAIMS_PATH)
rev_no("version-3-snapshot-policy-claims-path-has-a-parent", put(REVIEW3, "snapshot", "policy", "claims_path", "../claims.json"), UNSAFE_PATH, POLICY_CLAIMS_PATH)
rev_no("version-3-snapshot-policy-instruction-path-is-unsafe", put(REVIEW3, "snapshot", "policy", "instructions", {"../a.md": H}), UNSAFE_PATH,
       POLICY_INSTRUCTION_PATH)
rev_no("version-3-snapshot-policy-criterion-is-blank", put(REVIEW3, "snapshot", "policy", "rubric", "criteria", "time", "  "), "strict_text_invalid",
       POLICY_CRITERION)


# ----------------------------------------------------------------------------- names without vectors
CASES.exclude("dependency_contract", "unencodable: returns the module object of a sibling script, which has no encoding")
