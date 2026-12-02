# Conformance vectors

A conformance vector freezes one observable outcome of a public name in a workspace
script stem: the value it returns, or the exception it raises, plus any change it makes
to its receiver or arguments. Vectors are captured once from a commit on the default
branch and then checked, type for type, against every target. A test never recomputes
an expectation.

Everything a vector records is frozen, intended or not. If the basis returns an odd
value or lets a built-in error escape, that is the behaviour a refactor must keep; a
vector is not the place to correct it.

## Files per stem

| File | Written by | Holds |
| --- | --- | --- |
| `<stem>.cases.py` | a person | inputs; the intended outcome kind; for refusals the class reference, message and guards; exclusions; unreached lines; ledger entries. Never an expected value. |
| `<stem>.json` | `tests/_conformance_capture.py` only | the vectors. Never edit by hand. |
| `tests/test_core_conformance_<family>.py` | copied once per family | nothing but the call that defines the tests |

A stem's **family** is the first word of its name: `_computation_expression` and
`_computation_policy` are family `computation`; `_review_config` is family `review`.
The family module is `tests/test_core_conformance_<family>.py`, the header of the vector
file records it, and the tests refuse any other. Its whole body, after a docstring, is

```python
from tests import _conformance as conformance

conformance.define_tests(__file__, globals())
```

`define_tests` creates every test, so a family module cannot leave one out;
`tests/test_conformance_harness.py` fails when a family module contains anything else.

Script trees are `TARGETS` in `tests/_conformance.py`; adding a script tree is one
`ScriptTree(name, dir)` line. Another kind of target (a library facade, an installed
package) is an object with `name`, `load(stem)` and `source(stem)` (which may return
`None`) added to the same tuple.

## What a test run checks

| Test | Fails when |
| --- | --- |
| `test_this_module_owns_vector_files` | no vector file belongs to the family module |
| `test_vector_file_is_well_formed` | any format rule below is broken, or the Python major.minor differs from the capture |
| `test_vector_file_matches_its_cases` | ids, order, inputs, guards, surface, unreached lines or ledger differ from the cases file, or a stored outcome contradicts the declared kind, class or message |
| `test_vectors_on_the_default_branch_are_unchanged` | a vector line at the tip of `origin/main` changed or vanished without a ledger entry the capture tool wrote. Skipped, with the reason, when `origin/main` is not in the checkout. |
| `test_function_list_matches_stem` | see the function-list rules |
| `test_guards_and_executed_lines_match_the_basis` | while a target's stem is byte-for-byte the basis: a guard does not name one whole expression or statement, or the vectors do not execute the lines the header says. Skipped once the stem differs from the basis. |
| `test_vector` | the observed outcome differs; the message lists differing paths |

`tests/test_conformance_harness.py` also fails when a vector file at the tip of
`origin/main` is missing, when a cases file has no vector file, and when a family module
owns none.

### What no automated run protects yet

Hosted CI checks out a single commit and the local pre-PR gate tests a copy without
history, so `origin/main` is absent in both and the history test is skipped in every
automated gate. Without history:

- a refusal's class and message are still held, by the cases cross-check;
- what the stem does today is still held, by `test_vector`;
- **nothing holds a value expectation** against a change made consistently to the stem
  in both trees and to the vector file. Such a change is green.

The command under *Verifying* closes that gap: it compares every stored vector with what
the recorded basis commit does. Until a gate with history runs it, running it is a
required step of reviewing any pull request that touches this directory or a stem that
has vectors.

## Vector file format (version 3)

One JSON object, printable ASCII plus LF only, in exactly the layout the capture tool
writes: header keys one per line, the ledger one entry per line, then one vector per
line. The loader refuses any other byte (CR, tab, raw non-ASCII), duplicate keys, JSON
floats, `NaN`/`Infinity`, integers or nesting the JSON reader cannot handle, unknown or
missing fields, unknown tags and any other layout. `.gitattributes` (`* text=auto
eol=lf`) turns a CRLF checkout back into these exact bytes on commit; a CRLF file that
reaches the loader is refused, never repaired.

Header: `format`, `format_version`, `stem`, `module`, `capture` (`commit`, `tree`,
`python`, `implementation`, `source`, `source_sha256` of the basis), `coverage`
(`statements`, `executed`, `unreached`), `surface` (`covered`, `excluded`,
`refusal_only`), `ledger` and `vectors`.

Each vector has exactly these fields:

| Field | Content |
| --- | --- |
| `id` | `<target>:<slug>`; slug is lowercase letters and digits in words joined by `-`, at most 64 characters. Unique, stable, never reused. |
| `kind` | `call` (a function, or a class called as its constructor), `method` (`Class.method`, including a property, read without arguments), `constant` (a module attribute, no arguments) |
| `target` | the public name |
| `receiver` | method only: `{"args": [...], "kwargs": {...}}` building a dataclass instance, or `null` to call on the class (`ON_CLASS`) |
| `args`, `kwargs` | encoded arguments |
| `expect` | `{"value": ...}` or `{"refusal": ...}`, plus, only when the call changed them: `receiver_changes` (`[[field, value], ...]`, the receiver's changed dataclass fields in declaration order), `args_after` and `kwargs_after` (all arguments, re-encoded) |
| `guards` | refusal only: `[[fragment, occurrence], ...]`, see *Refusals and guards*; `[]` for values |

A refusal records `class` and `mro` as class references, `args` (encoded), `message`
(`str(exception)`), `attributes` (`vars(exception)` as `[[name, value], ...]` sorted by
name, so an `error_code` or `details` set in `__init__` is frozen), `notes` (the
`add_note` list, or `null`), `cause` and `context` (class references of `__cause__` and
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
only: a subclass (an `IntEnum`, a named tuple) has no encoding. Nor, so far, have
`datetime` and `date` values, `pathlib.Path`, exception instances, `complex`, `range`,
functions and classes. Capture stops at the first such value with `Unencodable`.

A missing encoding is fixed in the harness, never worked around in a cases file (no
converting the value to text, no wrapper). Add one tag to `encode`, `check_value` and
`_decode`, a round-trip and a refusal case in `tests/test_conformance_harness.py`, a row
above, and bump `FORMAT_VERSION` if existing files change. Until then exclude the name
as `unencodable: ...`.

## Refusals and guards

A refusal is any exception that leaves the stem after the stem started running: the
stem's own error classes, and equally a `KeyError`, `TypeError` or `UnicodeEncodeError`
the stem lets escape. An exception raised before the stem runs (a missing argument) is a
mistake in the case, and capture refuses it.

Each refusal case names its **guard**: the condition or statement of the stem that
refuses this input. The rule, checked mechanically at capture:

1. A guard is a fragment quoted verbatim from the basis source that is exactly **one
   whole expression** (`value.bit_length() <= 426`) or **one whole simple statement**
   alone on its line (`raise ComputationInvalid("computation_lookup_outside_bounds")`).
   Not a prefix, not an `if ...:` header (name its condition), not a comment.
2. The fragment occurs **once** in the file. If it occurs more often, write
   `guard=("fragment", n)` for its n-th occurrence, counting from 1.
3. The guard **runs while the vector is refused**: the statement is reached, or the
   expression is evaluated.
4. **Removed, the vector goes red.** Capture runs the vector against a copy of the basis
   stem in which a statement is skipped, an expression that took a value is replaced by
   the opposite truth value, and an expression that raised (a call that refuses, a
   lookup that fails) is replaced by `True` and then by `False`, red both times. If the
   vector is still refused identically, another check refuses the input the same way.

Name the condition that decides: when the refusal comes out of a helper the stem calls,
the condition inside the helper says more than the call does.

When rule 4 fails, first look for an input that only the guard refuses (leading zeros
pass a decimal digit bound but not a text digit bound). When the input really is refused
identically by more than one check, list them in the order they run:
`guard=["type(value) is dict", 'set(value) == {...}']`. Capture then requires the vector
to stay refused until the last one is removed, and each to refuse on its own. An
expression that raises is declared alone; in a list, name the statement it is in.

The same check runs by hand, against the basis the vector file records:

```
.venv/bin/python -m tests._conformance_capture --stem <stem> --check-guards
```

## Executed lines

Capture traces which lines of the basis stem the vectors execute. Every statement line
inside a function of the stem must be executed by at least one vector. Outside the count
are module-level and class-level lines, docstrings, and the bodies of names excluded as
`unencodable` or `stateful`. A private helper counts: it is executed through the public
names that call it.

A statement no vector can execute is declared in the cases file:

```python
CASES.unreached("<fragment>", "<category>: <reason>")
```

The fragment (unique, or `("fragment", n)`) must start a statement; the declaration
covers that statement and everything inside it, and capture refuses it if any of those
lines is in fact executed. Categories: `unreachable` (no input reaches it), `unencodable`
(reaching it needs a value with no encoding), `stateful` (reaching it needs state from an
earlier call or from outside the process), `excluded` (only an excluded name calls it).
The header's `coverage` records the counts and the declared lines.

## Capturing

```
.venv/bin/python -m tests._conformance_capture --stem <stem> --basis <commit>
```

The basis must be an ancestor of `origin/main` (a branch commit disappears after a
squash merge), and the stem must **hold its own source** there: every covered or
excluded name is defined in `<stem>.py` itself, which imports only the standard library
and its sibling scripts. The stem is read from `git archive <basis>` of the scripts
directory, never from the working tree. Once a stem's code has moved elsewhere and the
stem re-exports it, its vectors are still captured from the last commit on the default
branch before the move.

Capture writes nothing inside pytest, and nothing when: a declared intent differs from
the basis; a refusal never entered the stem; an outcome differs between two runs, in
reverse order on a fresh load, or in new processes under eight `PYTHONHASHSEED` values;
the function list is incomplete; a statement line is neither executed nor declared; a
guard breaks the guard rule; or a vector line at the tip of `origin/main` would change
or disappear. The committed file is the baseline, so deleting or editing the working
copy overrides nothing. `--ref` accepts `origin/main` only.

Run the capture command again after every edit of the cases file: the tests fail while
the two differ.

## Vectors already on the default branch

A vector line that is on `origin/main` is frozen. When a vector goes red after a change
to a stem, the change altered behaviour; fix the stem.

Two things do legitimately replace a frozen line, and each needs a ledger entry in the
cases file, kept there for good:

- `CASES.restate(id, reason)` -- the vector stays under its id and its line is captured
  again: a format version change, a capture under a new Python minor version, an input
  that was wrong from the start.
- `CASES.retire(id, reason)` -- the case is deleted; the id can never be used again.

Capture writes the entry's `previous_sha256` from the committed line and refuses an
entry for a vector that is not on the default branch, a restate whose line did not
change and a retire whose case still exists. An entry written into the vector file by
hand fails the history test and the verify command. Every ledger addition is a visible
line in the diff of both files; a reviewer reads the reason.

## Verifying

```
.venv/bin/python -m tests._conformance_capture --all --verify-against origin/main
```

Writes nothing, needs no network (only `origin/main` and the basis commits in the local
repository) and exits 0 or 1. For every stem with a cases file or a vector file here,
and every vector file at the tip of `origin/main`, it checks: the history and ledger
against that tip; that the recorded basis is an ancestor of `origin/main`; that
`capture.tree`, `capture.source_sha256` and the Python version line are those of the
basis and this interpreter; that every stored vector is what the basis does; and every
capture check again (cases, function list, executed lines, guard removal, hash seeds).

It checks vector files, not the stems in the working tree: the tests do that, so a gate
runs both. It trusts the local `origin/main` and needs that branch's history back to
each basis commit, so a gate fetches the ref itself and not as a shallow copy.

## Adding a stem

1. Read the stem and its existing tests. Exclude a public name that keeps state between
   calls (`stateful: ...`).
2. If the stem's family has no module yet, create
   `tests/test_core_conformance_<family>.py` with the body shown under *Files per stem*.
3. Write `<stem>.cases.py` (copy `_computation_expression.cases.py`):
   - `CASES = Cases("<stem>")`
   - `CASES.value(target, slug, args=..., kwargs=..., receiver=...)`
   - `CASES.refusal(target, slug, ..., raises="stem.Error", message="...", guard=...)`;
     `raises=` is a full class reference (`stem.X`, `builtins.KeyError`).
   - `CASES.constant(name)`, `CASES.exclude(name, "<category>: <reason>")`,
     `CASES.refusal_only(name, reason)`, `CASES.unreached(fragment, "<category>: <reason>")`.
   - `obj("Class", **fields)` for a stem dataclass argument; `new(*args, **kwargs)` for a
     method's receiver, or `ON_CLASS` to call on the class.
4. Run the capture command. It lists what is missing: add vectors until every statement
   line is executed, and fix each guard it names. A mismatch between a declared outcome
   and the basis means your reading of the stem was wrong, not the stem.
5. Run the family module and `tests/test_conformance_harness.py`.
6. Run the verify command.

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
12 characters. `exception-class` is accepted only for an exception class that some
refusal vector raises (itself or a subclass), because that vector is what records its
attributes.

## Vector rules

- Every bound you find: a value vector at the limit and a refusal one past it.
- Where a function takes text: CR, LF, CRLF, tab, non-ASCII and a lone surrogate.
- Every comparison: a vector on each side and one at equality.
- Flags and state that flow between steps (lineage, rounding, context flags) need a
  value vector each.
- Results built from a set or a dict: a vector with several members, so their order is
  seen.

## Known blind spots

A vector observes one call's return value or exception, the receiver's dataclass fields
and the arguments, all by value. It does not see:

- whether a result aliases an argument or shared state, or whether a dataclass is frozen
  (hashability is seen only by a vector that puts an instance into a set or a dict key);
- behaviour across a sequence of calls on one object, and changes to module globals;
- flags a call leaves on the ambient decimal context (each vector runs in a fresh one);
- subclass inputs (they have no encoding);
- the receiver's non-field attributes (such as `Evaluator.context`);
- class-level attributes, of exception classes and others, and attributes a built-in
  exception keeps outside `vars()` (`AttributeError.name`);
- output to files, logs or the environment.

Mutants that differ only there are equivalent for these vectors. The mechanical checks
have limits of their own: executed lines are counted per line, so a one-line
`if x: return y`, a conditional expression or a short-circuit counts once its line runs;
skipping a statement that binds a name turns a vector red through the missing name,
which shows the statement ran, not that it is the most specific guard; a result that
depends on hash order is caught only when one of the eight seeds orders it differently
(a two-member set escapes about one capture in 250); and messages worded by CPython can
change in a patch release.

## Sizing

Hosted CI runs modules in fresh processes of 48 collected tests (`--group-size 48`)
with 1,800 seconds each; a module is never split, so a conformance module forms one
group of its own. Keep a family module under about 20 stems, 10,000 collected tests and
60 seconds locally. Measured: `_computation_expression` has 303 vectors, so 606 vector
tests across two trees plus 8 others, and runs as one group in under a second; its
capture takes about a second and verifying it about the same.
