#!/usr/bin/env python3
"""Closed JSON shape validation; dependency-bound schemas go to the review dependency contract."""

from __future__ import annotations

import re

import _review_dependency_contract
from _core_bounds import require

POLICY_SCHEMA_V2 = "evidence-strict-policy/v2"
REVIEW_SCHEMA_V3 = "evidence-strict-review/v3"
RESULT_SCHEMA_V3 = "evidence-strict-result/v3"


def validate_shape(value, schema):
    name = schema.get("properties", {}).get("schema_version", {}).get("const")
    if name in {POLICY_SCHEMA_V2, REVIEW_SCHEMA_V3, RESULT_SCHEMA_V3,
            "evidence-strict-publication/v3", "evidence-strict-review-status/v2",
            "research-dependency-review-material/v1", "evidence-review-dependency-basis/v1",
            "evidence-review-producer-manifest/v1", "evidence-review-producer-inventory/v1"}:
        _review_dependency_contract.validate(name, value)
        return
    if "anyOf" in schema:
        for choice in schema["anyOf"]:
            try:
                validate_shape(value, choice)
                return
            except ValueError:
                continue
        require(False, "strict_schema_shape_invalid")
    kinds = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool, "null": type(None)}
    require("type" not in schema or type(value) is kinds[schema["type"]], "strict_schema_type_invalid")
    require("const" not in schema or type(value) is type(schema["const"]) and value == schema["const"], "strict_schema_constant_invalid")
    require("enum" not in schema or value in schema["enum"], "strict_schema_enum_invalid")
    if isinstance(value, dict):
        require(set(schema.get("required", [])) <= value.keys(), "strict_schema_field_missing")
        properties = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        require(extra is not False or not value.keys() - properties.keys(), "strict_schema_unknown_field")
        require(schema.get("minProperties", 0) <= len(value) <= schema.get("maxProperties", 128), "strict_schema_object_bound")
        for key, part in value.items():
            if key in properties:
                validate_shape(part, properties[key])
            elif isinstance(extra, dict):
                validate_shape(part, extra)
    elif isinstance(value, list):
        require(schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", 4096), "strict_schema_array_bound")
        for part in value:
            validate_shape(part, schema.get("items", {}))
    elif isinstance(value, str):
        require(schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", 65536), "strict_schema_string_bound")
        require("pattern" not in schema or re.search(schema["pattern"], value) is not None, "strict_schema_pattern_invalid")
    elif type(value) is int:
        require(schema.get("minimum", value) <= value <= schema.get("maximum", value), "strict_schema_integer_bound")
