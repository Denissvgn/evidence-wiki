# Conformance vectors

A conformance vector freezes one observable outcome of a public name in a workspace
script stem: the value it returns, or the exception it raises. Vectors are captured
once from a named basis commit and then checked, type for type, against every shipped
copy of the scripts tree. A test never recomputes an expectation.

## Files per stem

| File | Written by | Purpose |
| --- | --- | --- |
| `<stem>.cases.py` | a person | inputs and the intended outcome kind; never expected values |
| `<stem>.json` | `tests/_conformance_capture.py` only | the vectors; never edit by hand |

The test module that runs a stem's vectors is named in the cases file
(`Cases("<stem>", module="tests/test_core_conformance_<family>.py")`) and copied into the
JSON header. That module only builds `SUITE = conformance.Suite.for_module(__file__)` and
defines four tests around it; copy `tests/test_core_conformance_computation.py`. The
target trees are `TARGETS` in `tests/_conformance.py`; adding a tree is one line there.

## Vector file format

One JSON object, pure printable ASCII plus LF, in exactly the layout the capture tool
writes (header keys one per line, then one vector per line). The loader refuses any other
byte (CR, tab, raw non-ASCII), duplicate keys, JSON floats, `NaN`/`Infinity` literals,
unknown or missing fields, unknown tags and any other layout. `.gitattributes`
(`* text=auto eol=lf`) turns a CRLF checkout back into these exact bytes on commit; a
CRLF file that reaches the loader is refused, never repaired.

Header: `format`, `format_version` (1), `stem`, `module`, `surface`, `capture` and
`vectors`. `capture` records `commit` and `tree` (the git objects the expectations came
from), `python` and `implementation`, the stem's `source` path and `source_sha256` at the
basis, and `cases_sha256` of the cases file. The test fails when the cases file no longer
matches `cases_sha256` (recapture) or when the running Python's major.minor differs.

Each vector has exactly these fields:

| Field | Content |
| --- | --- |
| `id` | `<target>:<lowercase-slug>`, unique and stable; never reuse an id for new inputs |
| `kind` | `call` (function or class), `method` (`Class.method`), `constant` (module attribute) |
| `target` | the public name |
| `receiver` | method only: `{"args": [...], "kwargs": {...}}` building the instance; `null` calls on the class |
| `args`, `kwargs` | encoded arguments (`[]`/`{}` for constants) |
| `expect` | `{"value": <encoded>}` or `{"refusal": {...}}`; a method with a receiver adds `"receiver_after"`, the instance's dataclass fields after the call |
| `guard` | refusal only: the source condition that must break for this vector to go red; `null` for values |

A refusal records `class`, `origin` (`stem` = the class the stem exposes under that name
in the same tree, `builtins`, or `module:<name>`), `mro` (class names from the class to
`BaseException`), `args` (encoded) and `message` (`str(exception)`). Every field must match.

## Encoding table

Comparison is of canonical JSON text, so `1`, `1.0` and `True` differ, as do `(1,)` and
`[1]`, `Decimal("1.0")` and `Decimal("1.00")`, `0.0` and `-0.0`, and dict key order.

| Python value | Encoding | Rule |
| --- | --- | --- |
| `None`, `bool`, `str` | JSON `null`, `true`/`false`, string | strings are stored with `\uXXXX` escapes, lone surrogates included |
| `int` | JSON integer | wider than 4,096 bits: `{"$int": "<signed lowercase hex>"}` |
| `float` | `{"$float": repr(x)}` | `"nan"`, `"inf"`, `"-0.0"` included; JSON floats are refused |
| `decimal.Decimal` | `{"$decimal": str(x)}` | exponent, sign of zero, `NaN`/`sNaN`/`Infinity` kept; only `str()`'s spelling is accepted |
| `bytes`, `bytearray` | `{"$bytes": hex}`, `{"$bytearray": hex}` | lowercase hex |
| `tuple`, `list` | `{"$tuple": [...]}`, JSON array | |
| `dict` | `{"$dict": [[key, value], ...]}` | insertion order; any encodable key |
| `set`, `frozenset` | `{"$set": [...]}`, `{"$frozenset": [...]}` | members sorted by canonical text |
| stem dataclass instance | `{"$object": ["Class", [["field", value], ...]]}` | every field, declaration order; class looked up in the target stem |
| `re.Pattern` | `{"$pattern": [pattern, flags]}` | results only |
| `ast.AST` | `{"$ast": ast.dump(node, include_attributes=True)}` | results only |
| raised exception | `expect.refusal` | see above |

Exact types only: a subclass (an `IntEnum`, a named tuple) has no encoding, and capture
stops with `Unencodable`. To support a new type, add one tag to `encode`, `check_value`
and `_decode` in `tests/_conformance.py` plus a round-trip and a refusal case in
`tests/test_conformance_harness.py`.

## Capturing

```
.venv/bin/python -m tests._conformance_capture --stem <stem> --basis <commit>
```

The stem is taken from `git archive <commit> workspace-template/scripts`, not from the
working tree. The tool refuses inside pytest, and writes nothing when a case's declared
intent differs from the basis, a case is nondeterministic, the function list is
incomplete, or an existing id would change inputs or expectation. It never has an
override: to change a frozen expectation, delete the case and add a new id. Never
recapture to turn a red vector green.

## Adding a stem

1. Read the stem and its existing tests.
2. Write `<stem>.cases.py` (copy `_computation_expression.cases.py`): `CASES.value(...)`,
   `CASES.refusal(..., raises=, message=, guard=)`, `CASES.constant(...)`,
   `CASES.exclude(name, reason)`. Use `obj("Class", **fields)` for stem dataclass
   arguments and `new(*args, **kwargs)` for a method's receiver.
3. Run the capture command against the basis commit; fix your declared intent until it
   writes the file. A mismatch means your reading of the stem was wrong, not the stem.
4. Name the family module in the cases file; create it if needed by copying
   `tests/test_core_conformance_computation.py`.
5. Run that module and `tests/test_conformance_harness.py`.

## Function-list rules

The public surface is computed from the stem's source in every target tree: module-level
functions, classes, the public methods of public classes and assigned constants whose
names do not start with `_` (definitions inside module-level `if`/`try`/`with` count;
imports do not). The test fails when a public name is neither covered nor excluded, a
listed (covered or excluded) name no longer exists, a covered name has zero vectors, or a
vector's kind does not fit its target. Exclude only with a reason a reviewer can check.

## Vector rules

- Cover every bound you can find: a value vector at the limit and a refusal one past it.
- Where a function takes text, include CR, LF, CRLF, tab, non-ASCII and a lone surrogate.
- Each refusal's `guard` names the condition that must break for it to go red. If
  breaking that line would leave the vector green (another check catches the same input),
  choose an input only that line refuses.

## Sizing

Hosted CI runs modules in fresh processes of 48 collected tests (`--group-size 48`) with
1,800 seconds each; a module is never split, so any conformance module forms one group of
its own. Group stems by family (one module per shared prefix, such as `_computation_*`)
and keep each module under about 20 stems, 10,000 collected tests and 60 seconds locally;
start a new family module beyond that. Measured: `_computation_expression` (256 vectors x
2 trees = 516 tests) runs as one group in about 1 second.
