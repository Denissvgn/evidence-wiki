"""``python -m evidence_wiki_core``, run from the built wheel: one JSON request in, one line of JSON out."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests import test_build_core as build
from tests.test_build_core import ROOT, TOOL, isolated

# The fixtures that build and unpack the wheel, once for this module.
artifacts, installed = build.artifacts, build.installed
README = (ROOT / TOOL.DISTRIBUTION / "README.md").read_text(encoding="utf-8")
LIMIT = 64 << 20
START = (
    "import runpy, sys\n"
    "sys.path.insert(0, sys.argv.pop(1))\n"
    "runpy.run_module('evidence_wiki_core', run_name='__main__', alter_sys=True)\n"
)

SOURCE = {"id": "s", "complete": True, "texts": ["Sales in the North rose by 12% in 2025. Sales in the South fell."]}
CLAIM = {
    "id": "c",
    "text": "Sales in the North rose by 21%.",
    "evidence": [{"source": "s", "quote": "Sales in the North rose by 12% in 2025.", "location": None, "absent_from": []}],
    "calculations": [],
}
FACTS = [{"id": "a", "text": "Sales rose by 12%."}, {"id": "b", "values": {"share_pct": "3.5", "open": True, "n": None}}]


def request(operation: str, **fields) -> dict:
    return {"schema_version": f"evidence-{operation.replace('_', '-')}-request/v1", **fields}


REQUESTS = {
    "check_claims": request("check_claims", sources=[SOURCE], claims=[CLAIM]),
    "check_numbers": request("check_numbers", sources=[SOURCE], statements=[{"id": "a", "text": "Up 12%.", "source_ids": ["s"]}]),
    "compare_rounds": request("compare_rounds", sources=[SOURCE], before=[CLAIM], after=[CLAIM | {"text": "Sales rose."}]),
    "number_facts": request("number_facts", facts=FACTS),
    "check_answer": request("check_answer", facts=FACTS, answer="Sales rose by 12% [1]. Café «ok» [2].", calculations=[]),
    "find_passages": request("find_passages", texts=["Sales rose.", "Ünrelated 東京."], query="sales 東京", width=128, count=2),
}
MODULES = {"check_claims": "claims", "check_numbers": "claims", "compare_rounds": "claims",
           "number_facts": "answers", "check_answer": "answers", "find_passages": "passages"}


def encoded(operation: str, value) -> bytes:
    return json.dumps({"operation": operation, "request": value}).encode("utf-8")


def command(installed: Path, data: bytes, *arguments: str, seed: str | None = None) -> subprocess.CompletedProcess:
    """Run the command of the unpacked wheel; with ``seed``, not isolated, so that the seed counts."""
    options = ["-I"] if seed is None else ["-P"]
    environment = None if seed is None else {"PYTHONHASHSEED": seed}
    return subprocess.run([sys.executable, *options, "-S", "-B", "-c", START, str(installed), *arguments], input=data,
                          capture_output=True, cwd=installed, env=environment, check=False)


def command_refusal(code: str, path: str = "", limit: int | None = None) -> dict:
    return {"schema_version": "evidence-command-refusal/v1", "refusal": {"code": code, "path": path, "limit": limit}}


def answered(completed: subprocess.CompletedProcess) -> tuple[int, dict]:
    """The exit code and the output, which is one line of canonical JSON and nothing on standard error."""
    assert completed.stderr == b"", completed.stderr.decode()
    output = json.loads(completed.stdout)
    canonical = json.dumps(output, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"
    assert completed.stdout == canonical.encode("utf-8")
    assert sorted(output) == ["identity", "result"]
    return completed.returncode, output["result"]


def in_package(installed: Path, code: str, tmp_path: Path, **inputs) -> object:
    """Run ``code`` with the unpacked wheel importable; it reads ``inputs`` and leaves its findings in ``found``."""
    (tmp_path / "inputs.json").write_text(json.dumps(inputs), encoding="utf-8")
    target = tmp_path / "found.json"
    isolated(installed, f"""
import json
from pathlib import Path
inputs = json.loads(Path({str(tmp_path / "inputs.json")!r}).read_text(encoding="utf-8"))
{code}
Path({str(target)!r}).write_text(json.dumps(found), encoding="utf-8")
""")
    return json.loads(target.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def described(installed) -> dict:
    code, result = answered(command(installed, encoded("describe", {})))
    assert code == 0
    return result


def test_each_operation_gives_what_its_function_returns(installed, tmp_path):
    returned = in_package(installed, """
import importlib
found = {name: getattr(importlib.import_module("evidence_wiki_core." + module), name)(inputs["requests"][name])
         for name, module in inputs["modules"].items()}
""", tmp_path, requests=REQUESTS, modules=MODULES)
    for operation, value in REQUESTS.items():
        code, result = answered(command(installed, encoded(operation, value)))
        assert (code, result) == (0, returned[operation]), operation
        assert result["refusal"] is None


def test_the_output_does_not_depend_on_the_process(installed):
    for operation, value in {**REQUESTS, "describe": {}}.items():
        first, second = (command(installed, encoded(operation, value), seed=seed) for seed in ("1", "2"))
        answered(first)
        assert first.stdout == second.stdout, operation


def test_the_identity_is_that_of_the_package(installed, tmp_path):
    expected = in_package(installed, "import evidence_wiki_core\nfound = evidence_wiki_core.identity()", tmp_path)
    for data in (encoded("describe", {}), b"no"):
        assert json.loads(command(installed, data).stdout)["identity"] == expected


def wrong_requests(operation: str) -> dict:
    """Requests that the function of ``operation`` refuses, each for another reason."""
    good = REQUESTS[operation]
    first = next(name for name in good if name != "schema_version")
    return {
        "no-object": [],
        "empty": {},
        "other-operation": {"schema_version": "evidence-other-request/v1"},
        "missing": {name: value for name, value in good.items() if name != first},
        "unknown": good | {"more": 1},
        "type": good | {first: 128.0},
        "surrogate": good | {first: "\ud800"},
    }


def test_the_command_refuses_a_request_as_its_function_does(installed, tmp_path):
    requests = {name: wrong_requests(name) for name in REQUESTS}
    returned = in_package(installed, """
import importlib
found = {name: {case: getattr(importlib.import_module("evidence_wiki_core." + module), name)(value)
                for case, value in inputs["requests"][name].items()}
         for name, module in inputs["modules"].items()}
""", tmp_path, requests=requests, modules=MODULES)
    for operation, cases in requests.items():
        codes = set()
        for case, value in cases.items():
            status, result = answered(command(installed, encoded(operation, value)))
            assert (status, result) == (2, returned[operation][case]), (operation, case)
            assert result["schema_version"] == f"evidence-{operation.replace('_', '-')}-result/v1"
            codes.add(result["refusal"]["code"])
        assert {"field_type", "field_missing", "field_unknown", "value_not_allowed"} <= codes, operation


@pytest.mark.parametrize("isolated_interpreter", [True, False], ids=["isolated", "environment"])
def test_the_environment_decides_nothing(installed, isolated_interpreter):
    long_integer = b'{"operation":"describe","request":' + b"9" * 5000 + b"}"
    longest = b'{"operation":"describe","request":' + b"9" * 4300 + b"}"
    options = ["-I"] if isolated_interpreter else ["-P"]
    hostile = {"PYTHONINTMAXSTRDIGITS": "0", "PYTHONIOENCODING": "utf-16", "PYTHONUTF8": "0", "LC_ALL": "C"}
    for data in (long_integer, longest, encoded("check_answer", REQUESTS["check_answer"]), encoded("describe", {})):
        completed = subprocess.run([sys.executable, *options, "-S", "-B", "-c", START, str(installed)], input=data,
                                   capture_output=True, cwd=installed, env=hostile, check=False)
        answered(completed)
        assert (completed.returncode, completed.stdout) == (
            command(installed, data).returncode, command(installed, data).stdout)
    assert answered(command(installed, long_integer)) == (2, command_refusal("not_json"))
    assert answered(command(installed, longest))[1]["refusal"]["code"] == "field_type"


def test_a_closed_standard_input_is_no_input(installed):
    completed = subprocess.run(
        ["/bin/sh", "-c", 'exec "$@" <&-', "sh", sys.executable, "-I", "-S", "-B", "-c", START, str(installed)],
        capture_output=True, cwd=installed, check=False)
    assert answered(completed) == (2, command_refusal("not_json"))


def test_a_problem_is_a_result_and_a_refusal_of_a_function_is_not(installed):
    code, result = answered(command(installed, encoded("check_claims", REQUESTS["check_claims"])))
    assert (code, result["outcome"]) == (0, "problem")
    code, result = answered(command(installed, encoded("check_claims", REQUESTS["check_claims"] | {"sources": 1})))
    assert (code, result["refusal"]) == (2, {"code": "field_type", "path": "/sources", "limit": None})
    code, result = answered(command(installed, encoded("number_facts", None)))
    assert (code, result["refusal"]) == (2, {"code": "field_type", "path": "", "limit": None})


REFUSED = {
    "empty": (b"", "not_json", ""),
    "not-utf-8": (b'{"operation":"describe","request":"\xff"}', "not_json", ""),
    "utf-16": ('{"operation":"describe","request":{}}'.encode("utf-16"), "not_json", ""),
    "byte-order-mark": (b'\xef\xbb\xbf{"operation":"describe","request":{}}', "not_json", ""),
    "two-values": (b"{}{}", "not_json", ""),
    "nan": (b'{"operation":"describe","request":NaN}', "not_json", ""),
    "infinity": (b'{"operation":"describe","request":-Infinity}', "not_json", ""),
    "too-deep": (b"[" * 1001 + b"]" * 1001, "not_json", ""),
    "too-deep-for-a-small-stack": (b"[" * 100_000 + b"]" * 100_000, "not_json", ""),
    "too-deep-objects": (b'{"a":' * 1001 + b"1" + b"}" * 1001, "not_json", ""),
    "too-deep-beside-a-repeated-name": (b'{"a":1,"a":' + b"[" * 1000 + b"]" * 1000 + b"}", "not_json", ""),
    "too-deep-under-a-repeated-name": (b'{"a":' + b"[" * 1000 + b"]" * 1000 + b',"a":1}', "not_json", ""),
    "deep-enough": (b"[" * 1000 + b"]" * 1000, "field_type", ""),
    "deep-enough-with-a-repeated-name": (b'{"a":1,"a":' + b"[" * 999 + b"]" * 999 + b"}", "name_repeated", ""),
    "broken-behind-a-repeated-name": (b'{"a":1,"a":1', "not_json", ""),
    "brackets-in-a-text": (b'{"operation":"' + b"[" * 5000 + b'\\"[","request":{}}', "operation_unknown", "/operation"),
    "too-long-integer": (b'{"operation":"describe","request":' + b"9" * 5000 + b"}", "not_json", ""),
    "name-repeated": (b'{"operation":"describe","operation":"describe","request":{}}', "name_repeated", ""),
    "name-repeated-within": (b'{"operation":"describe","request":{"a":[{"b":1,"b":1}]}}', "name_repeated", ""),
    "not-an-object": (b"[]", "field_type", ""),
    "null": (b"null", "field_type", ""),
    "no-operation": (b'{"request":{}}', "field_missing", "/operation"),
    "no-request": (b'{"operation":"describe"}', "field_missing", "/request"),
    "unknown-field": (b'{"operation":"describe","request":{},"x":1}', "field_unknown", "/x"),
    "operation-not-text": (b'{"operation":1,"request":{}}', "field_type", "/operation"),
    "operation-unknown": (b'{"operation":"schemas","request":{}}', "operation_unknown", "/operation"),
    "operation-surrogate": (b'{"operation":"\\ud800","request":{}}', "operation_unknown", "/operation"),
}


@pytest.mark.parametrize("case", sorted(REFUSED))
def test_an_input_that_is_no_request_is_refused(installed, case):
    data, code, path = REFUSED[case]
    status, result = answered(command(installed, data))
    assert (status, result) == (2, command_refusal(code, path))


@pytest.mark.parametrize("value, code, path", [
    (None, "field_type", ""),
    ({"a": 1}, "field_unknown", "/a"),
], ids=["no-object", "a-field"])
def test_a_refused_describe_is_a_result_of_describe(installed, value, code, path):
    status, result = answered(command(installed, encoded("describe", value)))
    assert status == 2
    assert result == {"schema_version": "evidence-describe-result/v1",
                      "refusal": {"code": code, "path": path, "limit": None}}


def test_an_input_over_the_limit_is_refused_without_being_parsed(installed):
    status, result = answered(command(installed, b"x" * (LIMIT + 1)))
    assert (status, result) == (2, command_refusal("input_too_large", limit=LIMIT))


def test_the_command_reads_one_byte_beyond_its_limit_and_no_more(installed, tmp_path):
    found = in_package(installed, """
import io, sys, types
from evidence_wiki_core import __main__ as main
main.MAX_INPUT_BYTES = 37
found = []
for data in (inputs["request"].encode(), inputs["request"].encode() + b" " * 100):
    sys.stdin = types.SimpleNamespace(buffer=io.BytesIO(data))
    sys.stdout = types.SimpleNamespace(buffer=io.BytesIO())
    sys.argv = ["-"]
    status = main.main()
    found.append([status, sys.stdin.buffer.tell(), json.loads(sys.stdout.buffer.getvalue())["result"].get("refusal")])
sys.stdout = sys.__stdout__
""", tmp_path, request='{"operation":"describe","request":{}}')
    assert found == [[0, 37, None], [2, 38, {"code": "input_too_large", "path": "", "limit": 37}]]


@pytest.mark.parametrize("arguments", [["--help"], ["check_claims"], [""]])
def test_an_argument_gets_the_usage_and_nothing_else(installed, arguments):
    completed = command(installed, encoded("describe", {}), *arguments)
    assert (completed.returncode, completed.stdout) == (2, b"")
    assert completed.stderr.decode().startswith("usage: ") and completed.stderr.count(b"\n") == 1


def test_no_request_ends_in_a_traceback(installed, tmp_path):
    """Every value of every request is replaced in turn by values that are hard to check or to write."""
    found = in_package(installed, """
from evidence_wiki_core import __main__ as main

def places(value, path=()):
    yield path
    items = value.items() if type(value) is dict else enumerate(value) if type(value) is list else ()
    for key, item in items:
        yield from places(item, (*path, key))

def replaced(value, path, raw):
    if not path:
        return raw
    copy = dict(value) if type(value) is dict else list(value)
    copy[path[0]] = replaced(copy[path[0]], path[1:], raw)
    return copy

hostile = ['null', 'true', '-1', '0', '1e999', '-1e999', '1.5', '1' + '0' * 4000, '""', '"\\\\ud800"', '"\\\\u0000"',
           '[]', '{}', '{"\\\\ud800": 1}', '{"a/~": "\\\\ud800"}', '[' * 200 + ']' * 200, '"' + '9' * 5000 + '"']
found = {"runs": 0, "codes": []}
codes = set()
for operation, request in inputs["requests"].items():
    for path in places(request):
        marked = json.dumps({"operation": operation, "request": replaced(request, path, "@")})
        for raw in hostile:
            result = main._result(marked.replace('"@"', raw).encode())
            main.canonical_bytes(result)
            found["runs"] += 1
            codes.add(result["refusal"]["code"] if result["refusal"] else "none")
found["codes"] = sorted(codes)
""", tmp_path, requests={**REQUESTS, "describe": {}})
    assert found["runs"] > 1000
    assert {"none", "field_type", "text_not_unicode", "out_of_range", "name_not_allowed"} <= set(found["codes"])


@pytest.mark.parametrize("data", [
    b'{"operation":"check_claims","request":{"schema_version":"\\ud800"}}',
    b'{"operation":"find_passages","request":' + b"[" * 999 + b"]" * 999 + b"}",
    b'{"operation":"number_facts","request":{"schema_version":1e999}}',
    b'{"operation":"check_answer","request":{"\\ud800":"\\udfff"}}',
], ids=["surrogate", "deep", "infinite", "surrogate-names"])
def test_a_hostile_request_is_answered_by_the_process(installed, data):
    status, result = answered(command(installed, data))
    assert status == 2 and result["refusal"]["code"]


def test_no_file_is_opened(installed, tmp_path):
    """Only the import system opens files: those of the package and of the standard library."""
    (tmp_path / "other").write_bytes(b"")
    wrapper = """
import runpy, sys, sysconfig
sys.path.insert(0, sys.argv.pop(1))
own = (sys.path[0], sysconfig.get_path("stdlib"), sysconfig.get_path("platstdlib"))
opened = []
sys.addaudithook(lambda event, args: event == "open" and not str(args[0]).startswith(own) and opened.append(str(args[0])))
if sys.argv[1:]:
    open(sys.argv.pop(1)).close()
try:
    runpy.run_module("evidence_wiki_core", run_name="__main__", alter_sys=True)
finally:
    print(opened, file=sys.stderr)
"""

    def opened(data, *arguments):
        completed = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", wrapper, str(installed), *arguments],
                                   input=data, capture_output=True, cwd=tmp_path, check=False)
        assert completed.returncode == 0, completed.stderr
        return completed.stderr.decode().strip()

    for operation, value in {**REQUESTS, "describe": {}}.items():
        assert opened(encoded(operation, value)) == "[]", operation
    assert opened(encoded("describe", {}), str(tmp_path / "other")) == str([str(tmp_path / "other")])


def test_the_example_of_the_readme_gives_what_it_says(installed):
    example = re.search(r"^python -I -m evidence_wiki_core <<'EOF'\n(.*?)\nEOF$", README, re.MULTILINE | re.DOTALL)
    status, result = answered(command(installed, example[1].encode("utf-8")))
    assert (status, result["outcome"]) == (0, "problem")
    assert [(finding["code"], finding["place"]["text"]) for finding in result["claims"][0]["findings"]] == [
        ("number_not_found", "21%")]


def test_the_examples_in_python_give_what_the_readme_says(installed, tmp_path):
    section = README.split("## Checking what a model wrote")[1].split("## Command")[0]
    blocks = re.findall(r"^```python\n(.*?)^```$", section, re.MULTILINE | re.DOTALL)
    assert len(blocks) == 3
    given = in_package(installed, "\n".join(blocks) + """
found = {"outcome": result["outcome"], "codes": [f["code"] for f in result["claims"][0]["findings"]],
         "location": location, "quoted": pages[1][location["start"]:location["end"]], "prompt": numbered["prompt_text"],
         "findings": [[f["code"], f["place"]["text"]] for f in checked["findings"]]}
""", tmp_path)
    assert (given["outcome"], given["codes"]) == ("note", ["number_from_calculation"])
    assert (given["location"]["text_index"], given["location"]["start"]) == (1, 0)
    assert given["quoted"].startswith("The second kiln opened in March 2025.") and not given["quoted"].endswith("burn")
    assert json.dumps(given["prompt"]) in section
    assert given["findings"] == [["number_not_found", "84"]]
    outcomes = re.findall(r"^\| `(\w+)` \|", section, re.MULTILINE)
    package = in_package(installed, "from evidence_wiki_core import claims\nfound = claims.schemas()['check_claims']['result']", tmp_path)
    assert outcomes == package["properties"]["outcome"]["enum"]


# ----------------------------------------------------------------------------- describe


def test_describe_lists_every_operation_finding_refusal_and_limit(installed, described, tmp_path):
    package = in_package(installed, """
from evidence_wiki_core import _core_claims, answers, claims, passages
found = {"findings": claims.FINDINGS, "refusals": _core_claims.REFUSALS, "limits": claims.LIMITS,
         "gaps": _core_claims._GAPS,
         "schemas": claims.schemas() | answers.schemas() | passages.schemas()}
""", tmp_path)
    assert described["schema_version"] == "evidence-describe-result/v1" and described["refusal"] is None
    assert sorted(described["operations"]) == sorted(REQUESTS) == sorted(package["schemas"])
    for name, operation in described["operations"].items():
        assert operation == {"description": package["schemas"][name]["request"]["description"],
                             **package["schemas"][name]}
    assert described["findings"] == package["findings"]
    assert list(described["refusals"]) == sorted([*package["refusals"], "input_too_large", "not_json",
                                                  "name_repeated", "operation_unknown"])
    assert all(described["refusals"][code] == {"meaning": meaning} for code, meaning in package["refusals"].items())
    assert described["not_checked"] == {word: {"meaning": meaning} for word, meaning in package["gaps"].items()}
    for meaning in [*described["refusals"].values(), *described["not_checked"].values()]:
        assert meaning["meaning"].endswith(".") and len(meaning["meaning"]) > 20
    assert described["input"]["properties"]["operation"]["enum"] == [*REQUESTS, "describe"]
    refused = described["command_refusal"]["properties"]
    assert refused["schema_version"]["enum"] == ["evidence-command-refusal/v1"]
    codes = refused["refusal"]["properties"]["code"]["enum"]
    for given in (b"", b"[]", b'{"operation": 1}', b'{"operation": "x", "request": 1}', b'{"a": 1, "a": 1}',
                  b'{"operation": "describe", "request": {}, "more": 1}'):
        status, result = answered(command(installed, given))
        assert status == 2 and result["refusal"]["code"] in codes and set(result) == set(refused)
    assert sorted(described["input"]["required"]) == ["operation", "request"]
    assert described["limits"] == package["limits"] | {"input_bytes": LIMIT}
    assert sorted(described["word_lists"]) == ["abbreviations", "months", "negations", "number_words", "open_scales",
                                              "percent_words", "point_words", "scale_words"]
    assert all(described["word_lists"].values())


def shapes(schema: dict, path: str):
    """A schema and every schema inside it, with its place."""
    yield path, schema
    for name, shape in schema.get("properties", {}).items():
        yield from shapes(shape, f"{path}/{name}")
    for keyword in ("items", "additionalProperties", "propertyNames"):
        if isinstance(schema.get(keyword), dict):
            yield from shapes(schema[keyword], f"{path}/{keyword}")
    for index, shape in enumerate(schema.get("anyOf", ())):
        yield from shapes(shape, f"{path}/anyOf/{index}")


def test_every_request_and_every_field_of_it_is_described(described):
    for name, operation in described["operations"].items():
        request_schema = operation["request"]
        assert 2 <= len(re.findall(r"\.(?: |$)", request_schema["description"])) <= 4, name
        for path, shape in shapes(request_schema, name):
            for field, inner in shape.get("properties", {}).items():
                assert inner.get("description", "").strip(), f"{path}/{field}"
            for index, inner in enumerate(shape.get("anyOf", ())):
                if inner["type"] == "object" or path.endswith("/location"):
                    assert inner.get("description", "").strip(), f"{path}/anyOf/{index}"


def every_schema(described: dict):
    """The schema of the input, of every request and of every result, each with its name."""
    yield "input", described["input"]
    for name, operation in described["operations"].items():
        for part in ("request", "result"):
            yield f"{name}/{part}", operation[part]


def test_every_value_of_a_described_enum_is_named_in_its_description(described):
    found = 0
    for name, schema in every_schema(described):
        for path, shape in shapes(schema, name):
            if "enum" in shape and "description" in shape:
                found += 1
                for value in shape["enum"]:
                    assert re.search(rf"(?<![\w-]){re.escape(value)}(?![\w-])", shape["description"]), (path, value)
    assert found > 20


@pytest.mark.parametrize("field", [
    "outcome", "findings/items/level", "findings/items/rule", "findings/items/next_step", "findings/items/place",
    "findings/items/place/path", "findings/items/place/start", "findings/items/place/end", "findings/items/seen",
    "numbers/items/found", "checked", "not_checked", "evidence/items/match", "evidence/items/also_in_texts",
    "evidence/items/comparisons/items/status", "refusal", "request_sha256",
])
def test_the_fields_of_a_result_are_described(described, field):
    found = [shape for name, operation in described["operations"].items()
             for path, shape in shapes(operation["result"], name) if path.endswith("/" + field)]
    assert found and all(shape.get("description") for shape in found), field


@pytest.mark.parametrize("operation, field", [
    ("compare_rounds", "claims/items/state"), ("compare_rounds", "earlier/items/became"),
    ("find_passages", "whole"), ("find_passages", "matched_words"),
    ("check_answer", "units/items/kind"), ("check_answer", "units/items/cites"),
])
def test_the_fields_of_one_result_are_described(described, operation, field):
    found = [shape for path, shape in shapes(described["operations"][operation]["result"], operation)
             if path.endswith("/" + field)]
    assert found and all(shape.get("description") for shape in found)


def test_passages_of_texts_that_fit_together_come_back_whole(installed):
    value = REQUESTS["find_passages"] | {"texts": ["a " * 90, "b", "c"], "width": 128, "count": 2}
    result = answered(command(installed, encoded("find_passages", value)))[1]
    assert result["whole"] and [passage["text"] for passage in result["passages"]] == value["texts"]


def test_every_schema_is_json_schema(described):
    """What can be checked of JSON Schema 2020-12 without a validator: the keywords used and their values."""
    types = {"object", "array", "string", "integer", "boolean", "null"}
    counts = {"minItems", "maxItems", "minLength", "maxLength", "minProperties", "maxProperties"}
    inner = {"properties", "items", "additionalProperties", "propertyNames", "anyOf"}
    others = {"type", "required", "enum", "minimum", "maximum", "pattern", "description"}
    for name, schema in every_schema(described):
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema", name
        for path, shape in shapes(schema, name):
            assert set(shape) <= counts | inner | others | ({"$schema"} if path == name else set()), path
            if path != "input/request":  # any value
                assert ("type" in shape) != ("anyOf" in shape) and shape.get("type", "null") in types, path
            assert all(type(shape[key]) is int and shape[key] >= 0 for key in counts & set(shape)), path
            assert all(type(shape[key]) is int for key in ("minimum", "maximum") if key in shape), path
            assert isinstance(shape.get("description", ""), str), path
            assert set(shape.get("required", ())) <= set(shape.get("properties", ())), path
            for key in ("enum", "anyOf"):
                if key in shape:
                    assert shape[key] and len({json.dumps(item, sort_keys=True) for item in shape[key]}) == len(shape[key]), path
            re.compile(shape.get("pattern", ""))
