"""A request is described by a schema and refused by code and place; no JSON value makes the check raise."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from tests._script_loader import load_isolated_module_uncached

SCRIPTS = Path(__file__).resolve().parents[1] / "workspace-template" / "scripts"
R = load_isolated_module_uncached("_core_requests_under_test", SCRIPTS / "_core_requests.py")

SCHEMA = R.record(
    name=R.text(5, 1),
    count=R.integer(1, 9),
    kind=R.choice("a", "b"),
    done=R.BOOLEAN,
    place=R.either(R.NULL, R.record(hint=R.text(3)), R.record(start=R.integer(), end=R.integer())),
    rows=R.listing(R.record(id=R.text(4)), 2, 1),
    values=R.mapping(R.integer(0, 3), name=4, most=2, least=1),
)
GOOD = {"name": "x", "count": 1, "kind": "a", "done": True, "place": None, "rows": [{"id": "1"}], "values": {"a/~": 0}}


def changed(**fields):
    return {**GOOD, **fields}


@pytest.mark.parametrize(
    "request_, code, path, limit",
    [
        (None, "field_type", "", None),
        ([], "field_type", "", None),
        ({}, "field_missing", "/name", None),
        ({key: value for key, value in GOOD.items() if key != "rows"}, "field_missing", "/rows", None),
        (changed(extra=1), "field_unknown", "/extra", None),
        (changed(name=1), "field_type", "/name", None),
        (changed(name=""), "too_short", "/name", 1),
        (changed(name="abcdef"), "too_long", "/name", 5),
        (changed(name="\ud800"), "text_not_unicode", "/name", None),
        (changed(count=0), "out_of_range", "/count", 1),
        (changed(count=10**30), "out_of_range", "/count", 9),
        (changed(count=True), "field_type", "/count", None),
        (changed(count=1.0), "field_type", "/count", None),
        (changed(done=1), "field_type", "/done", None),
        (changed(kind="c"), "value_not_allowed", "/kind", None),
        (changed(kind=None), "field_type", "/kind", None),
        (changed(place=5), "field_type", "/place", None),
        (changed(place={"hint": "abcd"}), "too_long", "/place/hint", 3),
        (changed(place={"start": 1}), "field_missing", "/place/end", None),
        (changed(place={"start": 1, "end": -1}), "out_of_range", "/place/end", 0),
        (changed(rows=[]), "too_few", "/rows", 1),
        (changed(rows=[{"id": "1"}] * 3), "too_many", "/rows", 2),
        (changed(rows=[{"id": "1"}, {"id": 2}]), "field_type", "/rows/1/id", None),
        (changed(values={}), "too_few", "/values", 1),
        (changed(values={"a": 1, "b": 1, "c": 1}), "too_many", "/values", 2),
        (changed(values={"abcde": 1}), "name_not_allowed", "/values", 4),
        (changed(values={"\ud800": 1}), "name_not_allowed", "/values", None),
        (changed(values={1: 1}), "name_not_allowed", "/values", None),
        (changed(values={"a/~": 4}), "out_of_range", "/values/a~1~0", 3),
    ],
)
def test_the_first_fault_is_named_by_code_place_and_limit(request_, code, path, limit):
    assert R.shape_refusal(request_, SCHEMA) == {"code": code, "path": path, "limit": limit}


@pytest.mark.parametrize(
    "extra, path",
    [
        ({"b": 1, "a": 2}, "/a"),
        ({"a/~": 1}, "/a~1~0"),
        ({"x" * 256: 1}, "/" + "x" * 256),
        ({"x" * 257: 1}, ""),
        ({"\ud800": 1}, ""),
        ({1: 1}, ""),
        ({1: 1, "z": 1}, "/z"),
    ],
    ids=["first-in-order", "escaped", "longest", "too-long", "surrogate", "no-text", "beside-no-text"],
)
def test_an_unknown_field_is_named_where_its_name_can_be(extra, path):
    for request_ in ({**GOOD, **extra}, {**dict(reversed(extra.items())), **GOOD}):
        assert R.shape_refusal(request_, SCHEMA) == {"code": "field_unknown", "path": path, "limit": None}


@pytest.mark.parametrize(
    "request_, code",
    [
        ({"schema_version": "other"}, "value_not_allowed"),
        ({"schema_version": "other", "more": 1}, "value_not_allowed"),
        ({"schema_version": 1, "name": 1}, "field_type"),
    ],
    ids=["missing-fields", "unknown-field", "no-text"],
)
def test_another_version_is_named_before_anything_else(request_, code):
    schema = R.record(name=R.text(), schema_version=R.choice("this"))
    assert R.shape_refusal(request_, schema) == {"code": code, "path": "/schema_version", "limit": None}


def test_a_description_changes_no_check():
    described = R.described(SCHEMA, "What it is.")
    assert described == {**SCHEMA, "description": "What it is."} and "description" not in SCHEMA
    for value in (GOOD, changed(count=0), None):
        assert R.shape_refusal(value, described) == R.shape_refusal(value, SCHEMA)


@pytest.mark.parametrize(
    "fields, code, path",
    [
        ({"name": 1, "count": 0}, "field_type", "/name"),
        ({"count": 0, "extra": 1}, "field_unknown", "/extra"),
        ({"values": {"b": 9, "a": "x"}}, "field_type", "/values/a"),
        ({"values": {"abcde": 1, "a": 9}}, "out_of_range", "/values/a"),
        ({"values": {1: 1, "a": 9}}, "name_not_allowed", "/values"),
    ],
)
def test_the_order_of_an_object_does_not_decide_which_fault_is_named(fields, code, path):
    turned = {name: dict(reversed(item.items())) if type(item) is dict else item for name, item in fields.items()}
    for request_ in (
        {**GOOD, **fields},
        {**dict(reversed(turned.items())), **{k: v for k, v in GOOD.items() if k not in fields}},
    ):
        refused = R.shape_refusal(request_, SCHEMA)
        assert (refused["code"], refused["path"]) == (code, path)


def test_a_request_of_the_right_shape_is_not_refused():
    assert R.shape_refusal(GOOD, SCHEMA) is None
    assert R.shape_refusal(changed(place={"start": 0, "end": 9}), SCHEMA) is None
    largest = changed(count=9, name="abcde", rows=[{"id": "1"}, {"id": "2"}], values={"abcd": 3, "": 0})
    assert R.shape_refusal(largest, SCHEMA) is None


def test_a_list_or_text_without_a_limit_has_none():
    schema = R.record(rows=R.listing(R.text()))
    assert schema["properties"]["rows"] == {"type": "array", "items": {"type": "string", "minLength": 0}, "minItems": 0}
    assert R.shape_refusal({"rows": ["x" * 100_000] * 10}, schema) is None


def test_an_object_with_chosen_names_can_be_one_of_several_shapes():
    schema = R.either(R.NULL, R.record(id=R.text(4)), R.mapping(R.integer(0, 3), name=4, most=1))
    assert R.shape_refusal({"id": "x"}, schema) is None and R.shape_refusal(None, schema) is None
    assert R.shape_refusal({"id": 1}, schema) == {"code": "field_type", "path": "/id", "limit": None}
    only = R.either(R.NULL, R.mapping(R.integer(0, 3), name=4, most=1))
    assert R.shape_refusal({}, only) is None and R.shape_refusal({"a": 1}, only) is None
    assert R.shape_refusal({"a": 4}, only) == {"code": "out_of_range", "path": "/a", "limit": 3}


def test_the_first_repeated_id_is_named():
    rows = [{"id": "a"}, {"id": "b"}, {"id": "a"}, {"id": "b"}]
    assert R.repeated_id(rows, "/rows") == {"code": "id_repeated", "path": "/rows/2/id", "limit": None}
    assert R.repeated_id(rows[:2], "/rows") is None


def test_hashes_do_not_depend_on_the_order_of_fields():
    assert R.record_sha256({"a": 1, "b": "é"}) == R.record_sha256({"b": "é", "a": 1})
    assert R.record_sha256({"a": 1}) == "sha256:" + hashlib.sha256(b'{"a":1}\n').hexdigest()
    assert R.text_sha256("é") == "sha256:" + hashlib.sha256("é".encode()).hexdigest()


def test_a_result_names_its_version_and_the_request_it_answers():
    refused = R.refusal("too_long", "/x", 5)
    assert R.version("check_claims", "request") == "evidence-check-claims-request/v1"
    assert R.result("check_claims", {"a": 1}, None, more=2) == {
        "schema_version": "evidence-check-claims-result/v1",
        "refusal": None,
        "request_sha256": R.record_sha256({"a": 1}),
        "more": 2,
    }
    # A refused request may hold what has no canonical form, so it is not hashed.
    assert R.result("check_claims", {"a": "\ud800"}, refused)["request_sha256"] is None


def test_the_schemas_are_json():
    assert json.loads(json.dumps(SCHEMA)) == SCHEMA
