# Conformance vectors

A conformance vector freezes one observable outcome of a public name in a workspace
script stem: the value it returns, or the exception it raises, plus any change it makes
to its receiver or arguments. Vectors are captured once from a commit on the default
branch and then checked, type for type, against every target. A test never recomputes
an expectation, and every test run cross-checks the vectors against the cases that
declared them.

## Files per stem

| File | Written by | Holds |
| --- | --- | --- |
| `<stem>.cases.py` | a person | inputs; the intended outcome kind; for refusals the class reference, message and guard; exclusions; ledger entries. Never an expected value. |
| `<stem>.json` | `tests/_conformance_capture.py` only | the vectors. Never edit by hand. |

The cases file names its test module (`Cases("<stem>", module="tests/test_core_conformance_<family>.py")`).
That module builds `SUITE = conformance.Suite.for_module(__file__)` and defines the
tests around it; copy `tests/test_core_conformance_computation.py`. Script trees are
`TARGETS` in `tests/_conformance.py`; adding a script tree is one `ScriptTree(name, dir)`
line. Another kind of target (a library facade, an installed package) is an object with
`name`, `load(stem)` and `source(stem)` (which may return `None`) added to the same tuple.

## What a test run checks

| Test | Fails when |
| --- | --- |
| `test_vector_file_is_well_formed` | any format rule below is broken, or the Python major.minor differs from the capture |
| `test_vector_file_matches_its_cases` | ids, order, inputs, guards, surface or ledger differ from the cases file, or a stored outcome contradicts the declared kind, class or message |
| `test_committed_vectors_are_unchanged_or_in_the_ledger` | a vector line committed at the merge base of `HEAD` and `origin/main` (else `main`) changed or vanished without a ledger entry. Skipped, with the reason, when that history is not in the checkout (a shallow clone). |
| `test_function_list_matches_stem` | see the function-list rules |
| `test_refusal_guards_quote_the_basis_source` | a guard is not verbatim in the target's source; skipped when that source is no longer the basis (after a refactor guards describe the basis) |
| `test_vector` | the observed outcome differs; the message lists differing paths, never a line to paste back |

`tests/test_conformance_harness.py` also fails when a vector file present at the merge
base was deleted.

## Vector file format (version 2)

One JSON object, printable ASCII plus LF only, in exactly the layout the capture tool
writes: header keys one per line, then one vector per line. The loader refuses any other
byte (CR, tab, raw non-ASCII), duplicate keys, JSON floats, `NaN`/`Infinity`, integers or
nesting the JSON reader cannot handle, unknown or missing fields, unknown tags and any
other layout. `.gitattributes` (`* text=auto eol=lf`) turns a CRLF checkout back into
these exact bytes on commit; a CRLF file that reaches the loader is refused, never repaired.

Header: `format`, `format_version`, `stem`, `module`, `capture` (`commit`, `tree`,
`python`, `implementation`, `source`, `source_sha256` of the basis), `surface`
(`covered`, `excluded`, `refusal_only`), `ledger` and `vectors`.

Each vector has exactly these fields:

| Field | Content |
| --- | --- |
| `id` | `<target>:<slug>`; slug is lowercase letters and digits in words joined by `-`, at most 64 characters. Unique, stable, never reused. |
| `kind` | `call` (a function, or a class called as its constructor), `method` (`Class.method`, including a property, read without arguments), `constant` (a module attribute, no arguments) |
| `target` | the public name |
| `receiver` | method only: `{"args": [...], "kwargs": {...}}` building a dataclass instance, or `null` to call on the class (`ON_CLASS`) |
| `args`, `kwargs` | encoded arguments |
| `expect` | `{"value": ...}` or `{"refusal": ...}`, plus, only when the call changed them: `receiver_changes` (`[[field, value], ...]`, the receiver's changed dataclass fields in declaration order), `args_after` and `kwargs_after` (all arguments, re-encoded) |
| `guard` | refusal only: a fragment quoted verbatim from the basis source; `null` for values |

A refusal records `class` and `mro` as class references, `args` (encoded), `message`
(`str(exception)`), `cause` and `context` (class references of `__cause__` and
`__context__`, or `null`) and `suppress_context` (so `raise ... from None` is frozen).
A class reference is `builtins.X` (the builtin object itself), `stem.X` (the class the
stem exposes under its own name in the same tree), `stem-private.<qualname>` (defined in
the stem, not exposed) or `<module>.<qualname>`, with module names passed through
`MODULE_ALIASES` in `tests/_conformance.py` so a behaviour-preserving move keeps the
reference.

The ledger is a permanent list of `{"action": "retire" | "restate", "id", "reason",
"previous_sha256"}` entries, each naming the committed vector line it replaced. A retired
id never returns.

## Encoding table

Outcomes are compared as canonical JSON text, so `1`, `1.0` and `True` differ, as do
`(1,)` and `[1]`, `Decimal("1.0")` and `Decimal("1.00")`, `0.0` and `-0.0`, and dict key
order. Every vector runs under a fully spelled-out default decimal context.

| Python value | Encoding | Rule |
| --- | --- | --- |
| `None`, `bool`, `str` | JSON `null`, `true`/`false`, string | stored with `\uXXXX` escapes, lone surrogates included |
| `int` | JSON integer | wider than 4,096 bits: `{"$int": "<signed lowercase hex>"}` |
| `float` | `{"$float": repr(x)}` | `"nan"`, `"inf"`, `"-0.0"` included |
| `decimal.Decimal` | `{"$decimal": str(x)}` | exponent, signed zero, `NaN`/`sNaN`/`Infinity` kept; only `str()`'s spelling |
| `bytes`, `bytearray` | `{"$bytes": hex}`, `{"$bytearray": hex}` | lowercase hex |
| `tuple`, `list` | `{"$tuple": [...]}`, JSON array | |
| `dict` | `{"$dict": [[key, value], ...]}` | insertion order; keys must stay distinct in Python |
| `set`, `frozenset` | `{"$set": [...]}`, `{"$frozenset": [...]}` | sorted by canonical text; members distinct in Python |
| stem dataclass | `{"$object": ["Class", [["field", value], ...]]}` | every field in declaration order, `init=False` fields included |
| `re.Pattern` | `{"$pattern": [pattern, flags]}` | results only |
| `ast.AST` | `{"$ast": ast.dump(node, include_attributes=True)}` | results only |

These are `VALUE_TAGS` and `OUTPUT_ONLY_TAGS` in `tests/_conformance.py`. Exact types
only: a subclass (an `IntEnum`, a named tuple) has no encoding and capture stops with
`Unencodable`. To add a type, add one tag to `encode`, `check_value` and `_decode` plus a
round-trip and a refusal case in `tests/test_conformance_harness.py`, and bump
`FORMAT_VERSION` if existing files change.

## Capturing

```
.venv/bin/python -m tests._conformance_capture --stem <stem> --basis <commit> [--ref origin/main]
```

The basis must be a commit on the default branch (an ancestor of `--ref`): a branch
commit disappears after a squash merge. The stem comes from `git archive <basis>`, never
from the working tree. Capture refuses inside pytest, and writes nothing when a declared
intent differs from the basis, a refusal never entered the stem's source (a call error
such as a missing argument), a guard is not verbatim in the basis source, a case is
nondeterministic, a fresh load of the basis replayed in file order or in reverse
disagrees, the function list is incomplete, or a vector committed at the merge base with
`--ref` would change or disappear. The committed file is the baseline; deleting or
editing the working copy overrides nothing.

The only way to change or remove a committed vector is a ledger entry in the cases
file, kept there for good:

- `CASES.restate(id, reason)` -- the vector stays and its stored line may change once:
  a deliberately corrected input or expectation, a format version change, a capture
  under a new Python minor version.
- `CASES.retire(id, reason)` -- remove the case too; the id can never be used again.

Never restate to turn a red vector green after changing the stem: that is the behaviour
change the vectors exist to catch. Review checks a pull request with

```
.venv/bin/python -m tests._conformance_capture --stem <stem> --verify-against origin/main
```

which writes nothing: it checks history and the ledger against the ref, that the basis
is on the ref, that the cases file agrees, and recomputes every vector from the basis.

## Adding a stem

1. Read the stem and its existing tests. The stem must be stateless; exclude a public
   name that keeps state between calls (`stateful: ...`).
2. Write `<stem>.cases.py` (copy `_computation_expression.cases.py`):
   - `CASES.value(target, slug, args=..., kwargs=..., receiver=...)`
   - `CASES.refusal(target, slug, ..., raises="stem.Error", message="...", guard="<verbatim fragment>")`;
     `raises=` is a full class reference (`stem.X`, `builtins.KeyError`).
   - `CASES.constant(name)`, `CASES.exclude(name, "<category>: <reason>")`,
     `CASES.refusal_only(name, reason)`.
   - `obj("Class", **fields)` for a stem dataclass argument; `new(*args, **kwargs)` for a
     method's receiver, or `ON_CLASS` to call on the class.
3. Run the capture command. A mismatch means your reading of the stem was wrong, not the stem.
4. Name the family module in the cases file; create it if needed.
5. Run that module and `tests/test_conformance_harness.py`.

## Function-list rules

Public definitions are read from each target's source: module-level functions, classes,
the public methods of public classes and assigned constants whose names do not start
with `_` (definitions inside module-level `if`/`try`/`with` count; imports do not).
Listed names are checked against the loaded stem, so a name a stem imports or re-exports
still counts. The test fails when a public definition is neither covered nor excluded, a
listed name is not provided, a covered name has no vectors, a vector's kind does not fit
its target, or a covered callable has no value vector and is not declared
`refusal_only`. Exclusion reasons start with one of `exception-class`, `unencodable`,
`stateful`, `covered-through` (which must name a covered target), then `: ` and at least
12 characters.

## Vector rules

- Every bound you find: a value vector at the limit and a refusal one past it.
- Where a function takes text: CR, LF, CRLF, tab, non-ASCII and a lone surrogate.
- Each refusal's guard must be the fragment that refuses *that* input. If another check
  would also refuse it, choose an input only the guarded line refuses (leading zeros pass
  a decimal digit bound but not a text digit bound, for instance). Mutation-test it:
  replace the guarded condition and the vector must go red.
- Flags and state that flow between steps (lineage, rounding, context flags) need a
  value vector each.

## Known blind spots

A vector observes one call's return value or exception, the receiver's dataclass fields
and the arguments, all by value. It does not see: whether a result aliases an argument
or shared state; whether a dataclass is frozen or hashable; behaviour across a sequence
of calls on one object; subclass inputs (they have no encoding); the receiver's
non-field attributes (such as `Evaluator.context`); output to files, logs or the
environment. Mutants that differ only there are equivalent for these vectors.

## Sizing

Hosted CI runs modules in fresh processes of 48 collected tests (`--group-size 48`)
with 1,800 seconds each; a module is never split, so a conformance module forms one
group of its own. One module per stem family (shared prefix, such as `_computation_*`),
under about 20 stems, 10,000 collected tests and 60 seconds locally; start a new family
module beyond that. Measured: `_computation_expression` has 285 vectors, so 570 vector
tests across two trees plus 8 file, cases, history, surface and guard tests, and runs as
one group in about a second.
