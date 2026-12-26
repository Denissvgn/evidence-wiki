#!/usr/bin/env python3
"""Requests as closed JSON schemas: what is wrong with one, by code and place, and the hashes a result names.

A request is refused, never answered with an exception, whatever JSON value it is. The schemas are plain
JSON Schema objects; the functions here build them and read back only what they build. Every field is
required and an unknown one is refused, so a forgotten or misspelt field cannot switch a check off.
"""

from __future__ import annotations

import hashlib
from typing import Any

from _core_canonical import canonical_bytes

NULL = {"type": "null"}
BOOLEAN = {"type": "boolean"}
# The integers that every JSON reader keeps exactly.
MAX_INTEGER = (1 << 53) - 1
_KINDS = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool, "null": type(None)}


def record(**fields: Any) -> dict[str, Any]:
    """The schema of an object with exactly these fields."""
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def mapping(shape: dict[str, Any], *, name: int, most: int, least: int = 0) -> dict[str, Any]:
    """The schema of an object whose field names the caller chooses, each of at most ``name`` characters."""
    names = {"type": "string", "minLength": 0, "maxLength": name}
    return {
        "type": "object",
        "propertyNames": names,
        "minProperties": least,
        "maxProperties": most,
        "additionalProperties": shape,
    }


def listing(items: dict[str, Any], most: int | None = None, least: int = 0) -> dict[str, Any]:
    return {"type": "array", "items": items, "minItems": least} | ({} if most is None else {"maxItems": most})


def text(most: int | None = None, least: int = 0) -> dict[str, Any]:
    return {"type": "string", "minLength": least} | ({} if most is None else {"maxLength": most})


def integer(least: int = 0, most: int = MAX_INTEGER) -> dict[str, Any]:
    return {"type": "integer", "minimum": least, "maximum": most}


def choice(*values: str) -> dict[str, Any]:
    return {"type": "string", "enum": list(values)}


def either(*shapes: dict[str, Any]) -> dict[str, Any]:
    """The schema of a value of one of several types, or of objects that differ in their fields."""
    return {"anyOf": list(shapes)}


def version(operation: str, part: str) -> str:
    """The value of ``schema_version`` in a request or a result: ``part`` is ``request`` or ``result``."""
    return f"evidence-{operation.replace('_', '-')}-{part}/v1"


def refusal(code: str, path: str, limit: int | None = None) -> dict[str, Any]:
    """Why a request is not answered: a code, a JSON pointer to the place, and the limit it breaks, if one."""
    return {"code": code, "path": path, "limit": limit}


def shape_refusal(value: Any, schema: dict[str, Any], path: str = "") -> dict[str, Any] | None:
    """The first way in which ``value`` does not fit ``schema``, or ``None``.

    Fields are gone through in the order of the schema and chosen names in sorted order, so that the answer does not
    depend on the order in which an object has them.
    """
    if "anyOf" in schema:
        shapes = [shape for shape in schema["anyOf"] if type(value) is _KINDS[shape["type"]]]
        if not shapes:
            return refusal("field_type", path)
        if type(value) is dict:  # the shape that knows most of the fields says what is wrong
            shapes.sort(key=lambda shape: -sum(name in value for name in shape["properties"]))
        return shape_refusal(value, shapes[0], path)
    if type(value) is not _KINDS[schema["type"]]:
        return refusal("field_type", path)
    if type(value) is dict:
        return _object_refusal(value, schema, path)
    if type(value) is list:
        if found := _size_refusal(len(value), schema, "Items", ("too_few", "too_many"), path):
            return found
        for index, item in enumerate(value):
            if found := shape_refusal(item, schema["items"], f"{path}/{index}"):
                return found
    elif type(value) is str:
        return _text_refusal(value, schema, path)
    elif type(value) is int:
        if value < schema["minimum"]:
            return refusal("out_of_range", path, schema["minimum"])
        if value > schema["maximum"]:
            return refusal("out_of_range", path, schema["maximum"])
    return None


def _size_refusal(
    size: int, schema: dict[str, Any], what: str, codes: tuple[str, str], path: str
) -> dict[str, Any] | None:
    if size < schema.get(f"min{what}", 0):
        return refusal(codes[0], path, schema[f"min{what}"])
    if size > schema.get(f"max{what}", size):
        return refusal(codes[1], path, schema[f"max{what}"])
    return None


def _text_refusal(value: str, schema: dict[str, Any], path: str) -> dict[str, Any] | None:
    if "enum" in schema:
        return None if value in schema["enum"] else refusal("value_not_allowed", path)
    if found := _size_refusal(len(value), schema, "Length", ("too_short", "too_long"), path):
        return found
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:  # half of a surrogate pair, which no hash and no output can hold
        return refusal("text_not_unicode", path)
    return None


def _object_refusal(value: dict[Any, Any], schema: dict[str, Any], path: str) -> dict[str, Any] | None:
    fields, other = schema.get("properties", {}), schema["additionalProperties"]
    for name in schema.get("required", ()):
        if name not in value:
            return refusal("field_missing", f"{path}/{name}")
    if found := _size_refusal(len(value), schema, "Properties", ("too_few", "too_many"), path):
        return found
    if other is False:
        if not value.keys() <= fields.keys():
            return refusal("field_unknown", path)
        for name, shape in fields.items():
            if found := shape_refusal(value[name], shape, f"{path}/{name}"):
                return found
        return None
    if not all(type(name) is str for name in value):
        return refusal("name_not_allowed", path)
    for name in sorted(value):
        if found := shape_refusal(name, schema["propertyNames"]):
            return refusal("name_not_allowed", path, found["limit"])
        if found := shape_refusal(value[name], other, f"{path}/{name.replace('~', '~0').replace('/', '~1')}"):
            return found
    return None


def repeated_id(items: list[dict[str, Any]], path: str) -> dict[str, Any] | None:
    """The refusal of the first item whose ``id`` an earlier one has, or ``None``."""
    seen: set[str] = set()
    for index, item in enumerate(items):
        if item["id"] in seen:
            return refusal("id_repeated", f"{path}/{index}/id")
        seen.add(item["id"])
    return None


def text_sha256(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


def record_sha256(value: Any) -> str:
    """The SHA-256 of a JSON value's canonical bytes."""
    return "sha256:" + hashlib.sha256(canonical_bytes(value)).hexdigest()


def result(operation: str, request: Any, refused: dict[str, Any] | None, **fields: Any) -> dict[str, Any]:
    """A result: its version, the refusal or ``None``, the hash of the request it answers, and its own fields."""
    return {
        "schema_version": version(operation, "result"),
        "refusal": refused,
        "request_sha256": None if refused else record_sha256(request),
        **fields,
    }
