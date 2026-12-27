"""Run one check on a JSON request from standard input: ``python -m evidence_wiki_core``.

The input is one object, ``{"operation": ..., "request": ...}``, and the output one line of
canonical JSON, ``{"identity": ..., "result": ...}``. The operation ``describe``, with the
request ``{}``, gives the schemas of every other operation. A result of an operation has the
``schema_version`` of that operation; where the command itself refuses the input, it is
``evidence-command-refusal/v1``, and the path of the refusal points into the whole input.
The exit code is 0 for a result and 2 for a refusal. No file is opened, no environment
decides what is refused, and nothing about the outcome goes to standard error.
"""

from __future__ import annotations

import json
import re
import sys
from array import array
from collections.abc import Callable
from itertools import accumulate
from typing import Any

from . import answers, claims, identity, passages
from ._core_canonical import canonical_bytes
from ._core_claims import (
    _ABBREVIATIONS_OF_DIGITS,
    _ABBREVIATIONS_WITHIN,
    _GAPS,
    ABBREVIATIONS,
    NEGATIONS,
    REFUSALS,
)
from ._core_numbers import MONTHS, NUMBER_WORDS, OPEN_SCALES, PERCENT_WORDS, POINT_WORDS, SCALE_WORDS
from ._core_requests import (
    MAX_INTEGER,
    NULL,
    choice,
    described,
    document,
    either,
    explained,
    integer,
    record,
    refusal,
    shape_refusal,
    text,
)

MAX_INPUT_BYTES = 64 << 20
# The most digits of an integer of the input, whatever the environment of the interpreter says.
MAX_INTEGER_DIGITS = 4300
# The most objects and lists inside one another. The parser alone would stop where the stack of the machine ends.
MAX_NESTING = 1000
USAGE = "usage: python -m evidence_wiki_core, without arguments, with one JSON request on standard input"
# Why the command itself refuses, beside the reasons of the operations.
COMMAND_REFUSALS = {
    "input_too_large": "The input is longer than the limit input_bytes.",
    "not_json": "The input is not one JSON value in UTF-8 that can be read: NaN, Infinity, more than 1000 "
    "levels of nesting and integers of more than 4300 digits are refused.",
    "name_repeated": "An object of the input names a field twice.",
    "operation_unknown": "The command has no such operation.",
}

_OPERATIONS: dict[str, tuple[Callable[[Any], dict[str, Any]], dict[str, Any]]] = {
    name: (getattr(module, name), shapes)
    for module in (claims, answers, passages)
    for name, shapes in module.schemas().items()
}
# What the output holds as ``result`` where the command itself refuses the input.
_REFUSED_SCHEMA = document(
    described(
        record(
            schema_version=choice("evidence-command-refusal/v1"),
            refusal=record(
                code=choice(*COMMAND_REFUSALS, "field_missing", "field_unknown", "field_type"),
                path=described(text(), "A JSON pointer to the place in the input."),
                limit=described(either(integer(-MAX_INTEGER), NULL), "The limit that was broken, if the code has one."),
            ),
        ),
        "The result where the command itself refuses the input.",
    )
)
_OPERATION = explained(
    "What to do.",
    {name: f"the function {name}" for name in _OPERATIONS} | {"describe": "say what the command can do"},
)
_REQUEST = {"description": "The request of the operation, which judges it; for describe, an empty object."}
_INPUT_SCHEMA = document(
    described(record(operation=_OPERATION, request=_REQUEST), "What the command reads from standard input.")
)
# ``request`` may be any JSON value, so only its presence is asked for here.
_INPUT = record(operation=_OPERATION, request=NULL)


_TEXT = re.compile(rb'"(?:[^"\\]++|\\.)*+"?', re.DOTALL)
_STEPS = bytes.maketrans(b"[{]}", b"\x01\x01\xff\xff")
_NO_BRACKETS = bytes(set(range(256)) - set(b"[{]}"))


def _nesting(data: bytes) -> int:
    """How many objects and lists stand inside one another at most: the brackets outside of texts, counted."""
    return max(accumulate(array("b", _TEXT.sub(b"", data).translate(_STEPS, _NO_BRACKETS))), default=0)


class _NameRepeated(Exception):
    pass


def _object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    found = dict(pairs)
    if len(found) < len(pairs):
        raise _NameRepeated
    return found


def _no_constant(name: str) -> None:
    raise ValueError(f"{name} is not JSON")


def _meanings(codes: dict[str, str]) -> dict[str, dict[str, str]]:
    return {code: {"meaning": meaning} for code, meaning in codes.items()}


def _describe(request: Any) -> dict[str, Any]:
    """Every operation with its schemas, and what their results and refusals can say."""
    version = "evidence-describe-result/v1"
    refused = shape_refusal(request, record())
    if refused:
        return {"schema_version": version, "refusal": refused}
    return {
        "schema_version": version,
        "refusal": None,
        "input": _INPUT_SCHEMA,
        "command_refusal": _REFUSED_SCHEMA,
        "operations": {
            name: {"description": shapes["request"]["description"], **shapes}
            for name, (_, shapes) in _OPERATIONS.items()
        },
        "findings": claims.FINDINGS,
        "refusals": _meanings(REFUSALS | COMMAND_REFUSALS),
        "not_checked": _meanings(_GAPS),
        "limits": {**claims.LIMITS, "input_bytes": MAX_INPUT_BYTES},
        # The words that decide something and belong to a language: they show which languages are covered.
        "word_lists": {
            "negations": list(NEGATIONS),  # regular expressions
            "abbreviations": sorted(ABBREVIATIONS | _ABBREVIATIONS_WITHIN | _ABBREVIATIONS_OF_DIGITS),
            "scale_words": SCALE_WORDS,  # each with its power of ten
            "open_scales": OPEN_SCALES,  # what can be a scale and can be something else
            "percent_words": list(PERCENT_WORDS),
            "point_words": list(POINT_WORDS),
            "months": [list(names) for names in MONTHS],
            "number_words": NUMBER_WORDS,
        },
    }


def _refused(code: str, path: str = "", limit: int | None = None) -> dict[str, Any]:
    """The result where the command itself refuses the input; ``path`` points into the input."""
    return {"schema_version": "evidence-command-refusal/v1", "refusal": refusal(code, path, limit)}


def _result(data: bytes) -> dict[str, Any]:
    """The answer to an input: what the operation returns, or why the input is refused."""
    if len(data) > MAX_INPUT_BYTES:
        return _refused("input_too_large", limit=MAX_INPUT_BYTES)
    if _nesting(data) > MAX_NESTING:
        return _refused("not_json")
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=_object, parse_constant=_no_constant)
    except _NameRepeated:
        return _refused("name_repeated")
    except ValueError, RecursionError:
        return _refused("not_json")
    checked = value
    if type(value) is dict and "request" in value:
        checked = {**value, "request": None}
    found = shape_refusal(checked, _INPUT)
    if found:
        if found["code"] == "value_not_allowed":
            return _refused("operation_unknown", "/operation")
        return _refused(**found)
    if value["operation"] == "describe":
        return _describe(value["request"])
    return _OPERATIONS[value["operation"]][0](value["request"])


def main() -> int:
    if sys.argv[1:]:
        print(USAGE, file=sys.stderr)
        return 2
    sys.set_int_max_str_digits(MAX_INTEGER_DIGITS)
    # A standard input that is closed is no input.
    result = _result(b"" if sys.stdin is None else sys.stdin.buffer.read(MAX_INPUT_BYTES + 1))
    sys.stdout.buffer.write(canonical_bytes({"identity": identity(), "result": result}))
    return 0 if result["refusal"] is None else 2


if __name__ == "__main__":
    raise SystemExit(main())
