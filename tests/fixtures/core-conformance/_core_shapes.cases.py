"""Conformance cases for ``_core_shapes``: inputs and the intended outcome of each.

``validate_shape`` is the generic checker of closed JSON shapes. It keeps its own rules, which
are not those of JSON Schema (``uniqueItems`` and ``$ref`` are ignored, an integer bound is
checked only for an ``int``, a pattern is searched and not matched), so every keyword it reads
has vectors at its limit and one past it. A schema whose ``schema_version`` constant names one
of nine dependency contracts is handed to the review dependency contract script, which refuses
or accepts it in its own words. The three schema names it dispatches by are the stem's
constants.

A value case names no value; capture stores what the basis returns. A refusal case names the
class reference and message it expects and, as ``guard``, the expression or statement of the
stem the exception comes from. The vectors of ``validate_shape`` were first captured from
``_strict_contract``, which defined it before it moved here; each keeps its id, and that stem's
ledger retires it there. Comments say why an input was chosen.
"""

from decimal import Decimal

from tests._conformance_cases import Cases

CASES = Cases("_core_shapes")
INVALID = "_evidence_authority.EvidenceInvalid"

# ----------------------------------------------------------------------------- constants
for name in ("POLICY_SCHEMA_V2", "REVIEW_SCHEMA_V3", "RESULT_SCHEMA_V3"):
    CASES.constant(name)

# ----------------------------------------------------------------------------- guards
PROPERTIES_GET = ('schema.get("properties", {})', 1)
VERSION_GET = 'schema.get("properties", {}).get("schema_version", {})'
CONST_GET = 'schema.get("properties", {}).get("schema_version", {}).get("const")'
DISPATCH_SET = ('name in {POLICY_SCHEMA_V2, REVIEW_SCHEMA_V3, RESULT_SCHEMA_V3,\n'
                '            "evidence-strict-publication/v3", "evidence-strict-review-status/v2",\n'
                '            "research-dependency-review-material/v1", "evidence-review-dependency-basis/v1",\n'
                '            "evidence-review-producer-manifest/v1", "evidence-review-producer-inventory/v1"}')
DISPATCH = "_review_dependency_contract.validate(name, value)"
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
for slug, item in (("none", None), ("true", True), ("zero", 0), ("float", 1.5), ("nan", float("nan")), ("bytes", b"\x00\xff"), ("tuple", (1, 2)), ("set", {1, 2})):
    ok(f"empty-schema-takes-{slug}", item, {})
ok("empty-schema-takes-empty-string", "", {})
ok("empty-schema-takes-text", "text\r\nwith\nline\rendings\tand é\U0001f600", {})
ok("empty-schema-takes-empty-list", [], {})
ok("empty-schema-takes-empty-dict", {}, {})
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
ok("schema-version-constant-is-none", {"schema_version": None}, {"properties": {"schema_version": {"const": None}}})
ok("schema-version-constant-of-a-contract-that-is-not-dispatched", {"schema_version": "evidence-review-producer/v1"},
   {"properties": {"schema_version": {"const": "evidence-review-producer/v1"}}})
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
ok("any-of-empty-schema-choice", 5, {"anyOf": [{"type": "string"}, {}]})
ok("any-of-nested", 5, {"anyOf": [{"anyOf": [{"type": "string"}, {"anyOf": [{"type": "boolean"}, {"type": "integer"}]}]}]})
ok("any-of-ignores-the-keywords-beside-it", 5, {"type": "string", "anyOf": [{"type": "integer"}]})
ok("any-of-choice-by-bound", "ab", {"anyOf": [{"type": "string", "maxLength": 1}, {"type": "string", "minLength": 2}]})
ok("any-of-first-match-wins-over-a-failing-later-choice", 1, {"anyOf": [{}, {"type": "string"}]})
ok("any-of-choice-that-dispatches", INVENTORY, {"anyOf": [{"type": "string"}, {"properties": {"schema_version": {"const": "evidence-review-producer-inventory/v1"}}}]})
ok("any-of-choice-after-a-dispatch-refusal", {}, {"anyOf": [{"properties": {"schema_version": {"const": "evidence-strict-policy/v2"}}}, {}]})
ok("any-of-choice-after-a-bound-refusal", "x" * 10, {"anyOf": [{"type": "string", "maxLength": 3}, {"type": "string", "maxLength": 10}]})
no("any-of-no-choice-matches", 1.5, {"anyOf": [{"type": "string"}, {"type": "integer"}]}, SHAPE_REASON, NO_CHOICE)
no("any-of-empty", 1, {"anyOf": []}, SHAPE_REASON, NO_CHOICE)
no("any-of-bool-is-not-an-integer", True, {"anyOf": [{"type": "integer"}, {"type": "string"}]}, SHAPE_REASON, NO_CHOICE)
no("any-of-every-choice-has-a-different-reason", {"a": 1}, {"anyOf": [{"type": "string"}, {"const": 1}, {"enum": [2]}, {"required": ["b"]},
                                                                    {"additionalProperties": False}, {"maxProperties": 0}]}, SHAPE_REASON, NO_CHOICE)
no("any-of-dispatch-refusals-are-skipped", {}, {"anyOf": [{"properties": {"schema_version": {"const": "evidence-strict-policy/v2"}}},
                                                             {"properties": {"schema_version": {"const": "evidence-review-producer-inventory/v1"}}}]},
   SHAPE_REASON, NO_CHOICE)
no("any-of-in-a-property", {"a": 1.5}, {"properties": {"a": {"anyOf": [{"type": "string"}, {"type": "integer"}]}}}, SHAPE_REASON, NO_CHOICE)
# Only a refusal is skipped: a choice that is not a schema, or an input the checker cannot handle, escapes.
CASES.refusal("validate_shape", "any-of-choice-is-none", args=[1, {"anyOf": [None]}], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=PROPERTIES_GET)
CASES.refusal("validate_shape", "any-of-choice-has-an-unknown-type", args=[1, {"anyOf": [{"type": "number"}]}],
              raises="builtins.KeyError", message="'number'", guard=KINDS_LOOKUP)
CASES.refusal("validate_shape", "any-of-is-a-dict-so-its-keys-are-the-choices", args=[1, {"anyOf": {"type": "integer"}}],
              raises="builtins.AttributeError", message="'str' object has no attribute 'get'", guard=PROPERTIES_GET)
CASES.refusal("validate_shape", "any-of-is-an-int", args=[1, {"anyOf": 5}], raises="builtins.TypeError",
              message="'int' object is not iterable", guard=ANY_OF)
CASES.refusal("validate_shape", "any-of-choice-needs-an-unknown-type-after-an-earlier-refusal", args=[1, {"anyOf": [{"type": "string"}, {"type": "float"}]}],
              raises="builtins.KeyError", message="'float'", guard=KINDS_LOOKUP)

# ----------------------------------------------------------------------------- type
KINDS = {"object": {"a": 1}, "array": [1], "string": "a", "integer": 1, "boolean": True, "null": None}
SAMPLES = (("dict", {"a": 1}), ("list", [1]), ("tuple", (1,)), ("string", "a"), ("int", 1), ("true", True), ("float", 1.0), ("none", None),
           ("bytes", b"a"))
for kind, example in KINDS.items():
    for slug, item in SAMPLES:
        schema = {"type": kind}
        if type(item) is type(example) or (kind == "object" and type(item) is dict) or (kind == "array" and type(item) is list) \
                or (kind == "string" and type(item) is str) or (kind == "integer" and type(item) is int) \
                or (kind == "boolean" and type(item) is bool) or (kind == "null" and item is None):
            ok(f"type-{kind}-accepts-{slug}", item, schema)
        elif slug not in ("tuple", "bytes") and (slug != "float" or kind == "integer"):
            no(f"type-{kind}-refuses-{slug}", item, schema, TYPE_REASON, TYPE_OPERAND)
no("type-array-refuses-a-set", {1}, {"type": "array"}, TYPE_REASON, TYPE_OPERAND)
no("type-object-refuses-a-list-of-pairs", [("a", 1)], {"type": "object"}, TYPE_REASON, TYPE_OPERAND)
ok("type-object-accepts-non-text-keys", {1: "a", (2, 3): "b", None: "c"}, {"type": "object"})
ok("type-integer-accepts-a-huge-integer", 10**40, {"type": "integer"})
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
for slug, item, const in (("text", "a", "a"), ("empty-text", "", ""), ("int", 1, 1), 
                          ("float", 1.5, 1.5), ("true", True, True), ("false", False, False), ("none", None, None),
                          ("list", [1, 2], [1, 2]), ("dict", {"a": 1}, {"a": 1}),
                          ("dict-in-other-order", {"a": 1, "b": 2}, {"b": 2, "a": 1}), ("bytes", b"a", b"a"), ("decimal", Decimal("1.0"), Decimal("1.0")),
                          ("lone-surrogate", "\ud800", "\ud800"), ("set", {1, 2}, {2, 1})):
    ok(f"const-equal-{slug}", item, {"const": const})
# A container is compared by equality only, so the kinds inside it are not distinguished.
ok("const-list-of-int-accepts-a-list-of-bool", [True], {"const": [1]})
ok("const-list-of-bool-accepts-a-list-of-int", [1, 0], {"const": [True, False]})
ok("const-list-accepts-a-list-of-float", [1.0], {"const": [1]})
ok("const-dict-accepts-a-dict-of-bool", {"a": True}, {"const": {"a": 1}})
ok("const-negative-zero-float-accepts-zero-float", -0.0, {"const": 0.0})
ok("const-tuple-accepts-only-a-tuple", (1,), {"const": (1,)})
for slug, item, const in (("true-for-one", True, 1), ("one-for-true", 1, True), ("false-for-zero", False, 0), ("zero-for-false", 0, False),
                          ("float-for-int", 1.0, 1), ("decimal-for-int", Decimal("1"), 1), ("int-for-decimal", 1, Decimal("1")), ("set-for-frozenset", {1}, frozenset({1})),
                          ("bytearray-for-bytes", bytearray(b"a"), b"a")):
    no(f"const-type-differs-{slug}", item, {"const": const}, CONST_REASON, CONST_TYPE)
# The types differ and the values differ too: the type check refuses first, and the value check would refuse the same way.
for slug, item, const in (("text-for-int", "1", 1), ("int-for-text", 1, "1"), ("none-for-false", None, False), ("false-for-none", False, None),
                          ("dict-for-list", {}, []), ("list-for-tuple", [1], (1,))):
    no(f"const-type-and-value-differ-{slug}", item, {"const": const}, CONST_REASON, CONST_TYPE, backstop=CONST_VALUE)
for slug, item, const in (("text", "a", "b"), 
                          ("int", 1, 2), ("true-and-false", True, False), ("float-nan", float("nan"), float("nan")),
                          ("list-length", [1], [1, 2]), ("dict-value", {"a": 1}, {"a": 2}), ("bytes", b"a", b"b"), ("set", {1}, {2})):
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
for slug, item, options in (("text", "a", ["a", "b"]), 
                            ("none", None, ["a", None]), ("list", [1], [[1], [2]]), ("dict", {"a": 1}, [{"a": 1}]),
                            ("bytes", b"a", [b"a"]), ("decimal", Decimal("1"), [Decimal("1")]),
                            ("lone-surrogate", "\ud800", ["\ud800"])):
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
ok("enum-tuple-of-options", "b", {"enum": ("a", "b")})
ok("enum-list-matches-tuple-no", [1], {"enum": [[1]]})
for slug, item, options in (("text", "c", ["a", "b"]), ("empty-options", "a", []), ("case", "A", ["a"]), 
                            ("tuple-for-list-option", (1,), [[1]]),
                            ("nan", float("nan"), [float("nan")]),
                            ("text-for-a-substring-enum", "xz", "xaby")):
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
ok("required-as-a-set", {"a": 1, "b": 2}, {"required": {"a", "b"}})
ok("required-as-text-is-its-characters", {"a": 1, "b": 2}, {"required": "ab"})
ok("required-name-that-is-not-text", {1: "a"}, {"required": [1]})
ok("required-many-fields", {f"k{number}": number for number in range(128)}, {"required": [f"k{number}" for number in range(128)]})
no("required-one-missing", {"a": 1}, {"required": ["a", "b"]}, MISSING_REASON, REQUIRED)
no("required-other-key-present", {"b": 1}, {"required": ["a"]}, MISSING_REASON, REQUIRED)
no("required-case-differs", {"A": 1}, {"required": ["a"]}, MISSING_REASON, REQUIRED)
no("required-text-key-for-an-int-name", {"1": "a"}, {"required": [1]}, MISSING_REASON, REQUIRED)
no("required-last-of-many-missing", {f"k{number}": number for number in range(127)}, {"required": [f"k{number}" for number in range(128)]},
   MISSING_REASON, REQUIRED)
no("required-checked-before-the-unknown-fields", {"x": 1}, {"required": ["a"], "additionalProperties": False}, MISSING_REASON, REQUIRED)
no("required-checked-before-the-bounds", {}, {"required": ["a"], "minProperties": 5}, MISSING_REASON, REQUIRED)
no("required-checked-before-the-property-schemas", {"a": "x"}, {"required": ["a", "b"], "properties": {"a": {"type": "integer"}}},
   MISSING_REASON, REQUIRED)
CASES.refusal("validate_shape", "required-is-none", args=[{"a": 1}, {"required": None}], raises="builtins.TypeError",
              message="'NoneType' object is not iterable", guard=REQUIRED)
CASES.refusal("validate_shape", "required-holds-a-list", args=[{"a": 1}, {"required": [["a"]]}], raises="builtins.TypeError",
              message="cannot use 'list' as a set element (unhashable type: 'list')", guard=REQUIRED)
# ----------------------------------------------------------------------------- objects: properties and unknown fields
PROPS = {"properties": {"a": {"type": "integer"}, "b": {"type": "string"}}}
ok("properties-all-valid", {"a": 1, "b": "x"}, PROPS)
ok("properties-some-absent", {"b": "x"}, PROPS)
ok("properties-none-present", {}, PROPS)
ok("properties-unknown-key-is-free-by-default", {"a": 1, "z": [1, {"y": None}]}, PROPS)
ok("properties-closed-and-known", {"a": 1, "b": "x"}, {**PROPS, "additionalProperties": False})
ok("properties-closed-and-empty", {}, {**PROPS, "additionalProperties": False})
ok("properties-open-explicitly", {"z": 1}, {**PROPS, "additionalProperties": True})
ok("properties-additional-is-zero-so-not-closed", {"z": 1}, {**PROPS, "additionalProperties": 0})
ok("properties-additional-is-none-so-not-closed", {"z": 1}, {**PROPS, "additionalProperties": None})
ok("properties-additional-is-a-list-so-not-walked", {"z": 1}, {**PROPS, "additionalProperties": [{"type": "string"}]})
ok("properties-additional-is-an-empty-dict", {"z": 1, "y": "a"}, {**PROPS, "additionalProperties": {}})
ok("properties-additional-schema-for-unknown-keys", {"a": 1, "z": 2, "y": 3}, {**PROPS, "additionalProperties": {"type": "integer"}})
ok("properties-additional-schema-is-not-used-for-known-keys", {"a": "text-not-an-integer-would-fail-additional"},
   {"properties": {"a": {"type": "string"}}, "additionalProperties": {"type": "integer"}})
ok("properties-additional-schema-on-an-empty-object", {}, {"additionalProperties": {"type": "integer"}})
ok("properties-additional-schema-for-hashed-values", {"x": "sha256:" + "a" * 64, "y": "sha256:" + "0" * 64},
   {"additionalProperties": {"type": "string", "pattern": "^sha256:[0-9a-f]{64}$", "minLength": 71, "maxLength": 71}})
ok("properties-non-text-keys-are-unknown-keys", {1: "a", None: "b", (1, 2): "c"}, {"properties": {"a": {}}})
ok("properties-property-schema-is-checked-only-for-present-keys", {"b": "x"}, {"properties": {"a": {"type": "integer"}, "b": {"type": "string"}}})
ok("properties-bool-key-is-the-int-key", {True: "a"}, {"properties": {1: {"type": "string"}}})
ok("properties-nested-object", {"a": {"b": {"c": 1}}}, {"properties": {"a": {"type": "object", "properties": {"b": {"type": "object", "properties": {"c": {"type": "integer"}}}}}}})
no("properties-wrong-type", {"a": "x"}, PROPS, TYPE_REASON, TYPE_OPERAND)
no("properties-first-key-in-value-order-decides", {"b": "x", "a": "y"}, {"properties": {"a": {"enum": ["z"]}, "b": {"type": "integer"}}},
   TYPE_REASON, TYPE_OPERAND)
no("properties-first-key-in-value-order-decides-reversed", {"a": "y", "b": "x"}, {"properties": {"a": {"enum": ["z"]}, "b": {"type": "integer"}}},
   ENUM_REASON, ENUM)
no("properties-unknown-key-in-a-closed-object", {"a": 1, "z": 2}, {**PROPS, "additionalProperties": False}, UNKNOWN_REASON, UNKNOWN)
no("properties-case-differs-in-a-closed-object", {"A": 1}, {**PROPS, "additionalProperties": False}, UNKNOWN_REASON, UNKNOWN)
no("properties-non-text-key-in-a-closed-object", {"a": 1, 2: 3}, {**PROPS, "additionalProperties": False}, UNKNOWN_REASON, UNKNOWN)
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
# ----------------------------------------------------------------------------- objects: size
ok("object-at-the-default-maximum", {f"k{number}": number for number in range(128)}, {})
no("object-one-over-the-default-maximum", {f"k{number}": number for number in range(129)}, {}, OBJECT_REASON, OBJECT_BOUND)
ok("object-at-a-small-maximum", {"a": 1, "b": 2}, {"maxProperties": 2})
no("object-one-over-a-small-maximum", {"a": 1, "b": 2, "c": 3}, {"maxProperties": 2}, OBJECT_REASON, OBJECT_BOUND)
no("object-below-a-small-minimum", {"a": 1}, {"minProperties": 2}, OBJECT_REASON, OBJECT_BOUND)
no("object-empty-below-a-minimum-of-one", {}, {"minProperties": 1}, OBJECT_REASON, OBJECT_BOUND)
ok("object-at-a-small-minimum", {"a": 1, "b": 2}, {"minProperties": 2})
ok("object-at-the-minimum-and-the-maximum", {"a": 1}, {"minProperties": 1, "maxProperties": 1})
no("object-minimum-above-maximum", {"a": 1, "b": 2}, {"minProperties": 3, "maxProperties": 1}, OBJECT_REASON, OBJECT_BOUND)
no("object-negative-maximum", {}, {"maxProperties": -1}, OBJECT_REASON, OBJECT_BOUND)
ok("object-float-bounds", {"a": 1, "b": 2}, {"minProperties": 1.5, "maxProperties": 2.5})
no("object-float-maximum-below-the-size", {"a": 1, "b": 2}, {"maxProperties": 1.5}, OBJECT_REASON, OBJECT_BOUND)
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
ok("array-at-the-default-maximum", list(range(4096)), {})
no("array-one-over-the-default-maximum", list(range(4097)), {}, ARRAY_REASON, ARRAY_BOUND)
ok("array-at-a-small-maximum", [1, 2, 3], {"maxItems": 3})
no("array-one-over-a-small-maximum", [1, 2, 3, 4], {"maxItems": 3}, ARRAY_REASON, ARRAY_BOUND)
ok("array-at-a-small-minimum", [1, 2], {"minItems": 2})
no("array-one-below-a-small-minimum", [1], {"minItems": 2}, ARRAY_REASON, ARRAY_BOUND)
ok("array-at-the-minimum-and-the-maximum", [1, 2], {"minItems": 2, "maxItems": 2})
no("array-minimum-above-maximum", [1, 2], {"minItems": 3, "maxItems": 1}, ARRAY_REASON, ARRAY_BOUND)
no("array-negative-maximum", [], {"maxItems": -1}, ARRAY_REASON, ARRAY_BOUND)
ok("array-float-bounds", [1, 2], {"minItems": 1.5, "maxItems": 2.5})
no("array-float-maximum-below-the-size", [1, 2], {"maxItems": 1.5}, ARRAY_REASON, ARRAY_BOUND)
no("array-nan-maximum", [1], {"maxItems": float("nan")}, ARRAY_REASON, ARRAY_BOUND)
ok("array-a-tuple-is-not-walked-so-it-has-no-bound", (1, 2, 3), {"maxItems": 1})
ok("array-unique-items-is-ignored", [1, 1, 1], {"uniqueItems": True})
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
CASES.refusal("validate_shape", "items-schema-is-none", args=[[1], {"items": None}], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=PROPERTIES_GET)
CASES.refusal("validate_shape", "items-schema-is-a-list", args=[[1], {"items": [{"type": "integer"}]}], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard=PROPERTIES_GET)
ok("items-schema-is-not-read-for-an-empty-array", [], {"items": None})

# ----------------------------------------------------------------------------- strings
ok("string-empty", "", {"type": "string"})
ok("string-at-the-default-maximum", "x" * 65536, {})
no("string-one-over-the-default-maximum", "x" * 65537, {}, STRING_REASON, STRING_BOUND)
ok("string-at-a-small-maximum", "abc", {"maxLength": 3})
no("string-one-over-a-small-maximum", "abcd", {"maxLength": 3}, STRING_REASON, STRING_BOUND)
ok("string-length-counts-code-points-not-bytes", "ééé", {"maxLength": 3})
no("string-length-counts-each-astral-character-once", "\U0001f600\U0001f600\U0001f600", {"maxLength": 2}, STRING_REASON, STRING_BOUND)
ok("string-length-counts-combining-marks-separately", "é", {"maxLength": 2})
no("string-length-counts-combining-marks-separately-over", "é", {"maxLength": 1}, STRING_REASON, STRING_BOUND)
ok("string-length-counts-a-crlf-as-two", "\r\n", {"maxLength": 2})
no("string-length-counts-a-crlf-as-two-over", "\r\n", {"maxLength": 1}, STRING_REASON, STRING_BOUND)
ok("string-length-counts-a-lone-surrogate-once", "\ud800", {"maxLength": 1})
no("string-length-counts-a-lone-surrogate-once-over", "\udfff\ud800", {"maxLength": 1}, STRING_REASON, STRING_BOUND)
ok("string-at-a-small-minimum", "ab", {"minLength": 2})
no("string-one-below-a-small-minimum", "a", {"minLength": 2}, STRING_REASON, STRING_BOUND)
no("string-minimum-above-maximum", "ab", {"minLength": 3, "maxLength": 1}, STRING_REASON, STRING_BOUND)
no("string-negative-maximum", "", {"maxLength": -1}, STRING_REASON, STRING_BOUND)
ok("string-float-bounds", "ab", {"minLength": 1.5, "maxLength": 2.5})
no("string-nan-maximum", "a", {"maxLength": float("nan")}, STRING_REASON, STRING_BOUND)
no("string-digest-one-short", "sha256:" + "a" * 63, {"minLength": 71, "maxLength": 71}, STRING_REASON, STRING_BOUND)
ok("string-bounds-are-not-read-for-a-number", 12345, {"maxLength": 1})
ok("string-bounds-are-not-read-for-bytes", b"abcdef", {"maxLength": 1})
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
ok("pattern-anchored-dollar-accepts-a-trailing-lf", "abc\n", {"pattern": "^abc$"})
ok("pattern-strict-end-accepts-no-trailing-lf", "abc", {"pattern": "^[a-z]+$(?![\\s\\S])"})
ok("pattern-capital-z-accepts-no-trailing-lf", "abc", {"pattern": "^[a-z]+\\Z"})
ok("pattern-lookahead-for-the-identity-shape", "ab.c-d_1", {"pattern": "^[A-Za-z0-9][A-Za-z0-9._-]*$(?![\\s\\S])"})
ok("pattern-inline-flag", "ABC", {"pattern": "(?i)^abc$"})
ok("pattern-multiline-flag-matches-the-second-line", "x\nabc", {"pattern": "(?m)^abc$"})
ok("pattern-dot-does-not-cross-a-line", "a\nb", {"pattern": "a.?\\n"})
ok("pattern-unicode-digit-class-matches-arabic-indic-digits", "٢٣", {"pattern": "^\\d+$"})
ok("pattern-ascii-flag-digit-class", "23", {"pattern": "(?a)^\\d+$"})
ok("pattern-word-class-accepts-non-ascii-letters", "é", {"pattern": "^\\w$"})
ok("pattern-lone-surrogate-text", "a\ud800b", {"pattern": "a.b"})
ok("pattern-is-not-read-for-a-number", 5, {"pattern": "^x$"})
no("pattern-literal-does-not-occur", "abd", {"pattern": "abc"}, PATTERN_REASON, PATTERN)
no("pattern-anchored-both-ends-differs", "xabc", {"pattern": "^abc$"}, PATTERN_REASON, PATTERN)
no("pattern-empty-text-for-a-plus", "", {"pattern": "^a+$"}, PATTERN_REASON, PATTERN)
no("pattern-strict-end-refuses-a-trailing-lf", "abc\n", {"pattern": "^[a-z]+$(?![\\s\\S])"}, PATTERN_REASON, PATTERN)
no("pattern-capital-z-refuses-a-trailing-lf", "abc\n", {"pattern": "^[a-z]+\\Z"}, PATTERN_REASON, PATTERN)
no("pattern-trailing-cr-is-not-a-line-end", "abc\r", {"pattern": "^[a-z]+$"}, PATTERN_REASON, PATTERN)
no("pattern-digest-uppercase", "sha256:" + "A" * 64, {"pattern": "^sha256:[0-9a-f]{64}$"}, PATTERN_REASON, PATTERN)
no("pattern-ascii-flag-refuses-arabic-indic-digits", "٢", {"pattern": "(?a)^\\d+$"}, PATTERN_REASON, PATTERN)
no("pattern-identity-leading-dot", ".a", {"pattern": "^[A-Za-z0-9][A-Za-z0-9._-]*$(?![\\s\\S])"}, PATTERN_REASON, PATTERN)
no("pattern-identity-embedded-space", "a b", {"pattern": "^[A-Za-z0-9][A-Za-z0-9._-]*$(?![\\s\\S])"}, PATTERN_REASON, PATTERN)
no("pattern-checked-after-the-length", "abcd", {"pattern": "^zzz$", "maxLength": 3}, STRING_REASON, STRING_BOUND)
no("pattern-checked-after-the-enum", "abc", {"pattern": "^abc$", "enum": ["x"]}, ENUM_REASON, ENUM)
no("pattern-in-a-property", {"a": "x"}, {"properties": {"a": {"pattern": "^y$"}}}, PATTERN_REASON, PATTERN)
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
# ----------------------------------------------------------------------------- integers
ok("integer-at-the-minimum", 5, {"minimum": 5})
no("integer-one-below-the-minimum", 4, {"minimum": 5}, INTEGER_REASON, INTEGER_BOUND)
ok("integer-at-the-maximum", 5, {"maximum": 5})
no("integer-one-above-the-maximum", 6, {"maximum": 5}, INTEGER_REASON, INTEGER_BOUND)
ok("integer-at-the-minimum-and-the-maximum", 5, {"minimum": 5, "maximum": 5})
no("integer-minimum-above-maximum", 3, {"minimum": 5, "maximum": 1}, INTEGER_REASON, INTEGER_BOUND)
ok("integer-without-bounds", 10**30, {})
ok("integer-huge-within-huge-bounds", 10**40, {"minimum": 10**40, "maximum": 10**40})
no("integer-huge-above-huge-bounds", 10**40 + 1, {"minimum": 10**40, "maximum": 10**40}, INTEGER_REASON, INTEGER_BOUND)
ok("integer-float-bounds", 2, {"minimum": 1.5, "maximum": 2.5})
no("integer-below-a-float-minimum", 1, {"minimum": 1.5}, INTEGER_REASON, INTEGER_BOUND)
no("integer-above-a-float-maximum", 3, {"maximum": 2.5}, INTEGER_REASON, INTEGER_BOUND)
no("integer-nan-minimum", 1, {"minimum": float("nan")}, INTEGER_REASON, INTEGER_BOUND)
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
CASES.refusal("validate_shape", "integer-maximum-is-none", args=[5, {"maximum": None}], raises="builtins.TypeError",
              message="'<=' not supported between instances of 'int' and 'NoneType'", guard=INTEGER_BOUND)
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
no("nested-objects-twenty-deep-missing-field", nest(19, {}), chain(20, {"type": "integer"}), MISSING_REASON, REQUIRED)
no("nested-objects-twenty-deep-unknown-field", nest(19, {"k": 1, "z": 1}), chain(20, {"type": "integer"}), UNKNOWN_REASON, UNKNOWN)
for depth in (50,):
    value, schema = lists(depth, 5)
    ok(f"nested-arrays-{depth}-deep", value, schema)
value, schema = lists(30, "x")
no("nested-arrays-thirty-deep-bad-leaf", value, schema, TYPE_REASON, TYPE_OPERAND)
value, schema = lists(30, 5)
value[0] = [value[0][0], 7]
no("nested-arrays-thirty-deep-over-a-bound", value, schema, ARRAY_REASON, ARRAY_BOUND)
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
POLICY = {"schema_version": "evidence-strict-policy/v1", "policy_id": "p", "revision": "r", "assurance": "host_enforced",
          "claims_path": "c.md", "instructions": {"a.md": "sha256:" + "1" * 64},
          "rubric": {"id": "r", "revision": "1", "criteria": dict.fromkeys(CHECK_NAMES, "x")},
          "human_review": False, "max_source_age_seconds": 100, "max_review_age_seconds": 100}


def changed(**changes):
    return {**POLICY, **changes}


def without(key):
    return {name: item for name, item in POLICY.items() if name != key}


ok("policy-shape-accepts-a-policy", POLICY, POLICY_SHAPE)
no("policy-shape-lacks-a-field", without("revision"), POLICY_SHAPE, MISSING_REASON, REQUIRED)
no("policy-shape-has-an-extra-field", changed(extra=1), POLICY_SHAPE, UNKNOWN_REASON, UNKNOWN)
no("policy-shape-first-bad-field-in-document-order", {**POLICY, "policy_id": "", "revision": 5}, POLICY_SHAPE, STRING_REASON, STRING_BOUND)
no("policy-shape-first-bad-field-in-document-order-reversed", {"revision": 5, **{k: v for k, v in POLICY.items() if k != "revision"}, "policy_id": ""},
   POLICY_SHAPE, TYPE_REASON, TYPE_OPERAND)
no("policy-shape-not-an-object", [POLICY], POLICY_SHAPE, TYPE_REASON, TYPE_OPERAND)
