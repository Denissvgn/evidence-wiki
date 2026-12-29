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
| `<stem>.cases.py` | a person | inputs; the intended outcome kind; for refusals the class reference, message, guards and setup lines; exclusions; unreached lines; ledger entries. Never an expected value. |
| `<stem>.json` | `tests/_conformance_capture.py` only | the vectors. Never edit by hand. |
| `tests/test_core_conformance_<family>.py` | copied once per family | nothing but the call that defines the tests |

A stem's **family** is the first word of its name: `_computation_expression` and
`_computation_policy` are family `computation`; `_review_config` is family `review`.
The family module is `tests/test_core_conformance_<family>.py`. Its whole body, after a
docstring, is

```python
from tests import _conformance as conformance

conformance.define_tests(__file__, globals())
```

`define_tests` creates every test, so a family module cannot leave one out;
`tests/test_conformance_harness.py` fails when a family module contains anything else.

## Adding a stem

1. Read the stem and its existing tests. Every public name gets vectors or an exclusion
   with one of the categories under *Names without vectors*.
2. If the stem's family has no module yet, create it with the body shown above.
3. Write `<stem>.cases.py` (copy `_computation_expression.cases.py`):
   - `CASES = Cases("<stem>")`
   - `CASES.value(target, slug, args=..., kwargs=..., receiver=...)` for a function, and
     for a public class: a class is covered by vectors that call its constructor
     (`CASES.value("Budget", "defaults")`), its public methods each by their own
     (`target="Budget.tick"`).
   - `CASES.constant(name)` for every public module-level constant;
     `CASES.constant(name, slug)` once its outcome was withdrawn, whose id cannot return.
   - `CASES.refusal(target, slug, ..., raises="stem.Error", message="...", guard=...)`;
     `raises=` is a full class reference (`stem.X`, `builtins.KeyError`).
   - `CASES.exclude(name, "<category>: <reason>")`, `CASES.refusal_only(name, reason)`,
     `CASES.unreached(fragment, "<category>: <reason>")`.
   - `obj("Class", **fields)` for a stem dataclass argument; `new(*args, **kwargs)` for a
     method's receiver, or `ON_CLASS` to call on the class. Paths, dates and built-in
     exception instances are written as themselves (`Path("a/b")`, `ValueError("x")`).
   - A receiver is an instance of a dataclass of the stem, or of a class that is no
     dataclass and that `UNRECORDED_RECEIVERS` in `tests/_conformance.py` lists by stem
     and class name (today `NumberIndex` of `_core_numbers` alone). Of a receiver of a
     listed class no state is recorded: only the result of the call, or its refusal, is
     frozen. List a class only when it is built from values alone and what a call changes
     in it is a cache of its answers. Any other class that is no dataclass is refused as
     a receiver.
   - `function("name")` for a module-level function of the stem passed as an argument,
     `function("name", script="_sibling")` for one of a script beside it, and
     `stub(returns(value))`, `stub(raises("builtins.ValueError", "text"))` or
     `stub(answers((call(...), returns(...)), ...))` for a callable that is nothing but
     that data (see *Callable arguments*).
   - `kwargs={...}` reaches the function in the order you write it, and that order is
     recorded: for a function that takes `**details`, the order is part of the vector.
     Any Python identifier is a valid name, non-ASCII ones included.
   - A slug is lowercase ASCII letters and digits in words joined by `-` and by nothing
     else (no `_`, no `.`, no capitals), at most 64 characters; `<target>:<slug>` is the
     vector's id, unique and never reused.
4. Capture (next section). It lists what is missing: public names that are neither
   covered nor excluded (said together with whatever it reports first), statement lines
   no vector executes, and each guard that breaks a rule. Add vectors until every
   statement line is executed, and fix each guard it names.
5. Run the family module and `tests/test_conformance_harness.py`.
6. Run the verify command.

**Declared outcomes are your reading of the source.** `raises=` and `message=` say what
you expect; a value case says only that you expect a value. When capture reports that
the basis does something else, go back to the stem and find out why before you change
the case: the mismatch report is not a source to copy messages from until you have
checked the message against the code that produces it. A message worded by the
interpreter (`object of type 'int' has no len()`, `Exceeds the limit (4300 digits)`)
is not in the stem at all; it is CPython's wording and frozen as such. The same holds
for a **value** a function returns: a result that carries `str(error)`, a list of
problems that quotes a parser's message, a report built from an exception are frozen
with that wording, although no `message=` in the cases file shows it.

**A function that takes a path.** A `Path` is a value like any other and is recorded by
its text; recording it touches no file. Cover the calls that only compute on the path
(joining, naming) with vectors.

**A function that checks its arguments and then reads or writes.** Do not exclude the
whole function: that would leave its argument checks without vectors. The rule is:

- if the function refuses some inputs before it reads anything outside its arguments,
  cover those refusals (`CASES.refusal_only(name, reason)` when no call returns
  without the outside read), declare the statements from the first outside read on
  `unreached` as `effectful`, and give each of those refusals `beyond="effectful: ..."`
  (see *What guard removal executes*);
- exclude the whole function as `effectful` only when its first statement already
  reads outside state.

**Loading a sibling script is not an outside read.** A function that loads another
script of the same directory, through the workspace loader or lazily on first use, and
calls into it stays inside what the basis freezes: capture reads the whole scripts
directory from the basis commit, the replay lets every path inside it through, and
the vectors run that code. Cover such a function. It is `effectful` only where the
sibling's code, or the stem's, goes on to read something outside the scripts directory.

**Keep the vector file small.** An input is written out in its vector, and again in
every result that carries it, so a 100,000-character argument costs 200 kB and five of
them a megabyte. Aim for a file under 1 MB: use the smallest input that reaches the
line (a bound of 65,536 bytes needs one vector at the bound and one over it, not a
megabyte "far over"), and one vector per behaviour, not per value. Capture prints a
warning with the five largest vectors when the file it wrote is over 1,000,000 bytes.
The figure is a guideline and not a limit. A stem whose own bounds are a mebibyte or
more goes over it with one vector at the bound and one past it, and that is the right
trade; the warning is there so that a large file is a choice and not an accident.

## Names without vectors

`CASES.exclude(name, "<category>: <reason>")`. The category is one of:

| Category | Use it for | Checked |
| --- | --- | --- |
| `effectful: reads <what>` | a function whose result depends on, or that changes, something outside its arguments: files, the environment, the clock, random numbers, the network, another process | its body is not counted for executed lines |
| `stateful: <what state>` | a function whose result depends on earlier calls in the same process (a counter, a registry, a cache whose content shows in the result, a `ContextVar` that an earlier call set: a scope "left open" by another function), so one call cannot be frozen | its body is not counted |
| `unencodable: <what value>` | a function that takes or returns a value with no encoding, or a constant that is one (see *Values that can be recorded*) | its body is not counted |
| `covered-through: <covered name> ...` | a name whose behaviour other covered names show in full | the reason names a covered target; its body still counts and must be executed through them |
| `defined-in: <stem>` | a function, class or constant the stem only passes on from a sibling script (`content_hash = _normalized_contract.content_hash`, `from _evidence_usage import CLAIM_KEYS`) | a function or class is defined in `<stem>.py` beside this stem; a constant is the very object that script holds under the same name, and this stem imports it or assigns it from a name, attribute or subscript without computing anything. The vectors of that stem freeze it; nothing here does, and nothing checks that that stem has vectors yet |
| `exception-class: <reason>` | an exception class of the stem | some vector raises or returns it (itself or a subclass), which records its attributes |
| `platform-dependent: <what it follows>` | a constant whose value follows the interpreter build or the platform and not the stem alone (`importlib.machinery.EXTENSION_SUFFIXES`, `sys.maxsize`, `os.sep`), so a vector captured on one machine would be wrong on the next | the name is a constant. A function is never this: one that reads the platform is `effectful`, and one that only uses such a constant is covered with inputs whose outcome does not depend on it |

A function that reads a lazily filled module cache is neither stateful nor effectful
as long as its result does not depend on the cache: cover it.

**A private helper as a target.** A name that starts with `_` is not part of the
function list: it needs neither vectors nor an exclusion, and its lines are normally
executed through the public functions that call it. Name one as a target
(`CASES.value("_within", ...)`, `CASES.refusal("_failure", ...)`, `CASES.constant("_LIMIT")`)
only when no pure caller reaches it: a helper that computes on its arguments alone
while every function that calls it reads outside state and is excluded as `effectful`.
Its behaviour is then frozen by its own vectors instead of being declared unreached.
A private name is never excluded: `CASES.exclude("_helper", ...)` is refused at
capture, whatever the category, because an exclusion would take the helper's whole
body out of the lines the vectors must run on the strength of its name. Each line of a
private helper that no vector runs is declared with `CASES.unreached` (see *Executed
lines*), where the declaration is checked against what the vectors execute.
The helper must be defined in the stem itself, by `def`, `class` or assignment; a
private name the stem imports is refused like a public one. Once it is a target its
lines count like those of any covered function, and a function among such targets
needs a value vector or `refusal_only` like any covered callable. Where a public
function does reach the helper, cover that function: its vectors already hold the
helper's behaviour.

A name the stem imports is not a public definition and needs no entry. It may be listed
all the same, as `defined-in:` and in no other way, to say where its vectors belong.

Every vector starts with an empty `contextvars` context. A function that reads a
context variable therefore sees its default in every vector, and the calls that would
see anything else are `stateful`: declare their lines `unreached` as such.

## Capturing

```
.venv/bin/python -m tests._conformance_capture --stem <stem> --basis <commit>
```

`--basis` is a commit on `origin/main`. For a new stem pass `origin/main`: its tip. To
add vectors to a stem that already has a vector file, pass the commit that file records
as `capture.commit`, so the existing lines come out unchanged. Never a commit of your
own branch: it disappears in a squash merge, and capture refuses it.

The stem is read from `git archive <basis>` of the scripts directory, never from the
working tree. Run the capture command again after every edit of the cases file; the
tests fail while the two differ. Capture writes nothing inside pytest, and nothing when:

- a declared intent differs from the basis, or a refusal never entered the stem;
- an input cannot be built or an outcome has no encoding (reported under the case id);
- the stem lets a `RecursionError` or a `MemoryError` out, or an outcome quotes how
  much stack the interpreter had used (see *Values that can be recorded*);
- an outcome differs between two runs, in reverse order on a fresh load, or in new
  processes under eight `PYTHONHASHSEED` values;
- in those processes a vector's call reaches outside its arguments: it opens, lists
  or stats a path outside the scripts directory, asks for the working directory, or
  looks up or lists environment variables (see *Known blind spots* for what this
  tripwire cannot see). Time zones are the one exception: a zone is read from the
  installed `tzdata` package, which is allowed (see *Values that can be recorded*);
- a vector looks up a time zone and `tzdata` is not installed;
- the function list is incomplete (see *Function-list rules*);
- a statement line is neither executed nor declared (see *Executed lines*);
- a guard or setup line breaks its rule (see *Refusals and guards*);
- the stem does not define a listed name itself at the basis, or imports something
  other than the standard library, a sibling script or an installed dependency that
  `pyproject.toml` declares. A stem that imports `evidence_wiki` cannot be captured:
  only the scripts directory is read from the basis, so that package's behaviour would
  come from the checkout. What the stem and the siblings it loads actually import
  while the vectors run is taken from the replay processes and recorded as
  `capture.dependencies`: each distribution with its version and, where its build is
  known to matter, with that fact (for PyYAML whether the C parser is there:
  `["PyYAML", "6.0.3", {"with_libyaml": true}]`). A stem whose vectors look up a time
  zone gets `tzdata` and its version there in the same way;
- a vector line at the tip of `origin/main` would change or disappear, or `origin/main`
  has changed the vector file since your branch was cut (merge it, then capture).

Once a stem's code has moved elsewhere and the stem re-exports it, its vectors are still
captured from the last commit on the default branch before the move, until they move with
the code (next section).

## Vectors of code that moved into a core stem

Guards, guard removal and executed lines belong to one source file, so a stem whose code
moved into a `_core_*` stem cannot capture that code's vectors again. The vectors move with
the code:

- the core stem's cases file holds the moved cases unchanged: the same ids, inputs, guards,
  backstops, setup lines and messages, and the helpers they need copied beside them. It
  covers the rest of the core stem's surface like any other cases file;
- the old stem deletes those cases, lists each moved name as `defined-in: <core stem>`, and
  retires each moved vector with `CASES.retire(id, "moved to <core stem> with the code it
  covers")`. A vector that cannot move unchanged (its input is a class only the old stem
  has) is retired with a reason that does not start with `moved to`;
- a vector the old stem keeps whose guard named a line that moved, or whose guard's
  occurrence number changed because text moved out, is restated. Its new guard is the old
  stem's own expression on the refusal's path, the call into the core code or the call of
  the function that makes it, chosen so that removing it turns the vector red; where a
  second call refuses identically once the first is gone, that call is its backstop. The
  reason starts with `guards changed when code moved to <core stem>: ` and ends with
  `; guards were <JSON>`, the guards the line held, as stored, and, if the backstops changed
  too, `; backstops were <JSON>`;
- a moved vector whose guarded line itself changed in the move, or whose guard's occurrence
  number changed because text stayed behind, records its old guards the same way at the end
  of its retire reason;
- a moved refusal of a class the old stem has as a name and the core stem does not is named
  by the script the class is recorded under (`_evidence_authority.EvidenceInvalid`) instead
  of `stem.EvidenceInvalid`. Its retire reason ends with `; raises was "stem.X"`, the
  reference the line had. Nothing is imported into a core stem only to keep the reference;
- both stems are captured at the tip of `origin/main`. Every other line of the old stem
  comes out byte for byte as it was.

`tests/test_conformance_moved_vectors.py` reads two kinds of ledger entry. A retire entry is
a move when its reason starts with `moved to <core stem> with the code it covers`, where the
core stem is `_core_` followed by lowercase letters, digits and underscores, and that text is
the whole reason or is followed by `; `. A restate entry is a restated guard when its reason
starts with `guards changed when code moved to <core stem>: `. In either, `; guards were `
and, directly after its JSON, `; backstops were ` record the replaced line's fields, and a
move may record `; raises was ` last; nothing may follow them. For each such entry the check
takes the current line (from the core stem's file for a move, from the stem's own for a
restatement), puts back exactly the recorded guards, backstops and class reference and
nothing else, and fails unless the result hashes to the entry's `previous_sha256`. A class
reference is put back only where the line names a class of the same name that is neither the
stem's nor a builtin. A move that records nothing must be the retired line byte for byte; a
restatement must record what it replaced.

An entry is checked only while its line is the current one. Once the file that holds the
vector now has a later ledger entry for the same id (for a move, any restate or retire of
that id in the core stem's file; for a restatement, a restate or retire of that id after it
in the same file), that later entry answers for the line and the earlier one is skipped. If
the core stem had a vector of its own under the id of one that moves in, its vector is
restated to the moved line. That entry replaced another line, so a move that records nothing
stays checked until an entry of the core stem replaces the line that moved.

So that no moved vector escapes the check, a retire entry is held to the move format when
its vector moved: its stem excludes the vector's target (the id before the first `:`) as
`defined-in: <core stem>`, where the core stem starts with `_core_`, and that core stem's
vector file holds the id. The reason must then be a move in the format above that names that
same core stem. A vector withdrawn without moving (its id is in no such file) keeps a reason
of its own, and an id that only coincides with one of a core file's, in a stem that does not
exclude its target as defined in that core stem, is not a move and is not held to the format.

## Refusals and guards

A refusal is any exception that leaves the stem after the stem started running: the
stem's own error classes, and equally a `KeyError`, `TypeError` or `UnicodeEncodeError`
the stem lets escape. An exception raised before the stem runs (a missing argument) is a
mistake in the case, and capture refuses it. A refusal records the exception's class and
MRO, its arguments and message, its instance attributes (from `vars()` and `__slots__`),
its notes, and what it was raised from.

Each refusal case names its **guard**: where in the stem this input is refused.

1. A guard is a fragment quoted verbatim from the basis source that is exactly **one
   whole expression** (`value.bit_length() <= 426`) or **one whole simple statement**
   alone on its line (`raise ComputationInvalid("computation_lookup_outside_bounds")`).
   Not a prefix, not an `if ...:` header (name its condition), not a comment, and
   nothing that contains `yield` or `await`.
2. The fragment occurs **once** in the file. If it occurs more often, write
   `guard=("fragment", n)` for its n-th occurrence, counting from 1. Occurrences are
   counted as plain text over the whole file, top to bottom, wherever the text stands:
   `parse(text)` occurs in `def parse(text):`, in a comment and in a docstring too, so
   the call in the function you mean may be the third. Capture lists the lines.
   A statement that spans several lines can be a guard: the fragment is then its exact
   text, line breaks and indentation included (`"raise Invalid(\n        code,\n    )"`).
3. The guard **runs in the refusing call**: when the vector is run as it is, the
   statement is reached or the expression is evaluated. A line that would only come
   into play if something else were different is not a guard.
4. The guard is **on the path the exception takes**: inside a statement that is on the
   exception's traceback (or on the traceback of an exception it replaced in an
   `except` block), or inside the condition of an `if` or `while` around such a
   statement.
5. **Removed, the vector goes red.** Capture runs the vector against a copy of the basis
   stem in which a statement is skipped, an expression that took a value is replaced by
   the opposite truth value, and an expression that raised is replaced by `True` and
   then by `False`, red both times. `True` or `False` can happen to be what the input
   itself is further on (a call on `documents=True` replaced by `True` fails in the
   next line as the call did), so before a raising guard is reported it is replaced
   once more, by an object of no known type; only if the vector is green then too does
   another check refuse the input. The limit of this: a stem that treats every unknown
   object exactly as it treats the input still looks like a second check.
6. **Red for a reason.** A skipped statement that binds a name (`number = parse(text)`)
   turns any vector red, through the unbound name alone. Capture refuses such a guard
   when that `NameError` or `UnboundLocalError` is what makes the vector red: name
   the expression that refuses (`parse(text)`), which is replaced and not skipped.

`guard=` may be a list when several fragments run and decide together (`if a and b:
raise`): each follows rules 1 to 4, and removing any one of them alone must turn the
vector red.

What to name:

| The refusal comes from | Guard |
| --- | --- |
| `if cond: raise Error(...)` | `cond` |
| `require(cond, "reason")` or `assert cond` | `cond`, or the one operand of it that fails |
| a helper in the same stem, which raises | the condition inside the helper |
| a function of a sibling script, which raises | the stem's own call of it, as an expression or statement. A guard is always source of this stem; the check itself is held by the sibling's vectors, if it has any |
| a built-in call or lookup that raises (`int(text)`, `row["upper"]`, `text.encode()`) | that expression |
| an assignment whose right-hand side raises (`number = parse(text)`) | the right-hand side, `parse(text)`; never the assignment (rule 6) |
| `try: ... except KeyError: raise Error(...)` | the `raise` statement, or the expression that raised inside the `try` |

**When another check would refuse the same input.** If rule 5 fails, the input is
refused identically by a second check once the guard is gone. First look for an input
that only the guard refuses (leading zeros pass a decimal digit bound but not a text
digit bound). When there is none -- `True` as a precision is not an int, and as the
number 1 it is also out of range -- name the second check as a backstop:

```python
CASES.refusal(..., guard='type(value["precision"]) is int', backstop='8 <= value["precision"] <= MAX_DIGITS')
```

Capture says where the identical refusal now comes from (`now at line 304 'value =
frontmatter.get(name)'`). A value of the wrong type is often refused by every lookup
that follows the first; each of them is then a backstop, listed in the order they run.

A backstop is not a guard: it does not have to run in the refusing call. Capture
removes the guard and requires the vector to stay refused identically, with the
backstop now running and on the path; then removes the backstop too and requires red.
`backstop=` takes one fragment or a list in the order they take over. A guard or a
backstop may be an expression that raises (two lookups in a row that fail the same way
on a wrong type: the first is the guard, the second its backstop); removed, it is
replaced by an object of no known type.

**A line the refusal depends on that is not on its path** -- a trap set when an object
is built, a flag cleared before the operation, an early `return` that was not taken -- is
no guard. Declare it beside the guard with the reason:

```python
CASES.refusal(..., guard="operation(*args)",
              setup=("self.context.clear_flags()", "without it an earlier flag names the reason"))
```

`setup=` takes one `(fragment, reason)` pair or a list of them; the fragment follows
rules 1 and 2. A setup line must run to completion before the refusal, must not be on
its path, and removed on its own must turn the vector red.

**What guard removal executes.** Removing a guard means running the vector again with
the check gone, so the stem carries on into whatever lies beyond it, for real, with
the vector's arguments: a loop over a count that was meant to be refused, a file
opened under a name that was meant to be rejected. Capture runs every removal in a
separate process with an empty directory as working directory, home and temp
directory, and stops a vector's removal after 20 seconds, reporting that vector. A
process that ends while a vector's guard is removed, with whatever exit status, is
reported under that vector as well, and the vectors after it are checked in a new
process: only a process that says it is done has checked them all. What the stem
prints there, with or without a line end, is never read as a result. That limits
accidents. It is not a sandbox: code that writes to an absolute path writes there.

So where the code beyond a guard reads or changes anything outside its arguments, the
guard is not removed at all. Declare that code unreached as `effectful` (it is, for
your vectors) and say so on each refusal of that function:

```python
CASES.refusal("capture_workspace", "attempts-zero", ..., guard="not 1 <= max_attempts <= MAX_ATTEMPTS",
              beyond="effectful: every count that passes goes on to read the directory tree")
CASES.unreached("for attempt in range(max_attempts):", "effectful: every attempt reads the tree from disk")
```

With `beyond=` rules 1 to 4 are checked on the unchanged call and rules 5 and 6 are
skipped; the guard is attributed by the traceback alone, and a backstop cannot be
declared. Capture enforces both directions before it removes anything: a refusal that
passes through a function with a line declared unreached as `effectful` must carry
`beyond=`, and `beyond=` on any other refusal is refused. This is deliberately
coarse: capture does not work out whether the effectful line comes after the guard.
Any such line in any function on the refusal's traceback rules removal out, also when
the guard is the last thing the function does, and the message says so. The price is
that rule 5 is not checked for those vectors.

**What the check proves.** For every refusal vector: each guard ran in the refusing
call and lies on the path of the exception; unless `beyond=` is declared, removing it
changes the outcome; each backstop refuses identically once what comes before it is
removed; each setup line ran, lies off that path, and changes the outcome when removed.
It does not prove that the guard is the most specific fragment on that path (a whole
`raise` statement passes where its condition would say more). Nor does replacing a
raising guard always show anything: where the code around it fails at once on the
replacement in another way (the attribute `mapping.get`, replaced and then called), red
only says that the guard raised first. Name the whole call, `mapping.get("key")`, so
that the stem runs on and the next check is seen. A `setup=` line that
binds a name is needed in the trivial sense only; it records context, and the guard
carries the proof.

The same check runs by hand, against the basis the vector file records:

```
.venv/bin/python -m tests._conformance_capture --stem <stem> --check-guards
```

## Executed lines

Capture loads the basis stem afresh and records the lines that run while the vectors
do, in file order; the tests do exactly the same, so both always count the same lines.
The record does not depend on that order: a vector that exhausts the recursion limit
may come first. A line that fills a
module-level cache on first use is executed by the first vector that reaches it. Every
statement line inside a function of the stem must be executed by at least one vector,
and every lambda and every function written on one line
(`def pick(item): return item * 2`) must be called, since its line runs when it is
merely defined. Outside the count are module-level and class-level statements,
docstrings, and the bodies of names excluded as `effectful`, `stateful` or
`unencodable`. A private helper counts, whoever calls it.

What no vector can execute is declared in the cases file:

```python
CASES.unreached("<fragment>", "<category>: <reason>")
```

The fragment (unique, or `("fragment", n)`) names one of:

- a statement inside a function: the declaration covers it and everything inside it;
- the line of an uncalled lambda;
- a whole function or class, by the start of its definition (`"def _write_read_only("`,
  `"class _DirectoryPins"`): the declaration covers every statement line in it. This is
  how a private helper that no vector can reach is declared, in one line: one that only
  excluded names call, and equally a pure helper that a covered function calls only on
  lines declared unreached (`_check_fingerprint`, called after the manifest check has
  read a file). Its category is `excluded:` and its reason names a function that
  uses it.

Capture checks the claim: it refuses the declaration if any vector executes any of
those lines. The category is one of:

| Category | Use it for |
| --- | --- |
| `unreachable: <why>` | no input reaches the line |
| `unencodable: <what value>` | reaching it needs an argument or produces an outcome with no encoding |
| `effectful: <what it reads>` | reaching it needs a file, the environment, the clock or another effect |
| `stateful: <what state>` | reaching it needs state left by an earlier call |
| `excluded: <a function that uses it> ...` | a whole definition: every use of it in the stem lies inside a name excluded as `effectful`, `stateful` or `unencodable` or on a line declared unreached, and the reason names a function one of those uses is in. Capture checks every use (annotations aside) and refuses the declaration when one is on a line the vectors may run, or when nothing uses the definition (that is `unreachable:`). A single statement: only excluded names reach it, and the reason names one of them |

## Function-list rules

Public definitions are read from each target's source: module-level functions, classes,
the public methods of public classes and assigned constants whose names do not start
with `_` (definitions inside module-level `if`/`try`/`with` count; imports do not).
Listed names are checked against the loaded stem, so a name a stem imports or re-exports
still counts. The test fails when a public definition is neither covered nor excluded, a
listed name is not provided, a covered name has no vectors, a vector's kind does not fit
its target, or a covered callable has no value vector and is not declared
`refusal_only`. An exclusion carries one of the categories under *Names without
vectors*, then `: ` and the reason.

## Vector rules

- Every bound you find: a value vector at the limit and a refusal one past it.
- Where a function takes text: CR, LF, CRLF, tab, non-ASCII and a lone surrogate.
- Every comparison: a vector on each side and one at equality.
- Flags and state that flow between steps (lineage, rounding, context flags) need a
  value vector each.
- Results built from a set or a dict, or chosen among equal candidates: a vector with
  several members, so their order and the choice are seen.

## Vectors that need a distribution

Most vectors run wherever the project's own tests run. A few call into an installed
distribution that not every interpreter has: the packet validator of `llm-wiki-engine`,
which hosted CI installs and a development `.venv` may not. Such a vector says so:

```python
CASES.value("engine_identity", "installed-engine", needs="llm-wiki-engine")
CASES.refusal("validate_context_packet", "...", ..., needs="llm-wiki-engine")
```

`needs=` is a distribution name, or a list of them. What it changes:

- **The file.** Each such vector carries `"needs": [...]`; the header has `capture.optional`
  (`[distribution, version]`, like `capture.dependencies`) and `coverage.optional` (the
  statement lines that only these vectors execute). A file whose vectors need nothing has
  none of the three keys, and a file keeps every existing line byte for byte when one is
  added. `capture.dependencies` is what the vectors *without* `needs` import: that is what
  a test run needs wherever the distribution is missing.
- **The tests.** The vectors of one function that need a distribution form a group of their
  own, `test_vectors[<tree>/<stem>/<function> (needs <distribution>)]`. Where the
  distribution is not installed that group is skipped, saying why, and every other group
  of the file runs and passes as before. A different version of it is read as a different
  version of any dependency (see *What a test run checks*). The executed-lines check runs
  only the vectors that can run, takes `coverage.optional` as the lines that may stay
  unexecuted, and still fails when any other line is unexecuted, when a declared-unreached
  line runs, and when a line named optional is executed by a vector without `needs`.
- **The run.** Each such vector runs with the distribution's modules not yet imported, and
  the process gets the modules it had back afterwards. A distribution that keeps state in
  its modules, or that the stem marks (the packet validator binds its files to the package
  module on first import), would otherwise give a vector a different outcome, or a
  different set of executed lines, depending on which test ran before it.
- **Capture.** Capture runs where the distribution is installed and refuses otherwise. It
  replays the vectors without `needs` first, in both orders; that gives
  `capture.dependencies`. Then it replays all of them; the distributions that only the
  vectors with `needs` bring in must be exactly the ones the cases name, which become
  `capture.optional`. A vector with `needs` may read that distribution (its files as the
  installed metadata lists them, and the directories of `sys.path` as the import system
  looks through them to find it) and nothing else: reading only (opening a file for reading,
  looking at a path, listing a directory), never a write, removal or rename, and a RECORD
  entry that leaves the distribution (`..`, an absolute path) is not part of it. Any other
  outside read is refused as before. Capture also refuses a vector that declares `needs` and
  whose call imports nothing from that distribution. The distribution's own functions that read outside state are covered by such
  vectors instead of being excluded as `effectful`, and what only a damaged installation
  reaches (a missing, zipped, edited or other-version distribution) is declared unreached
  as `effectful`, because the harness runs vectors against the installation it has.
- **Guards.** A refusal with `needs` is checked like any other where it runs.
- **Verify.** `--verify-against` and `--check-guards` fail (exit 1) when any vector of a file
  needs a distribution that is not installed in that interpreter, naming the stem, how
  many vectors were not run, the distribution, and that `coverage.optional` was not
  checked either: a file that was only partly run is not verified. Run them in an
  environment that has every optional distribution of the project (the hosted CI job
  that runs `--verify-against` installs the project's dependencies). Without
  one, `--allow-missing-optional` prints the same text as a `note:` per stem, runs and
  checks everything else, exits 0 and says `partly verified` on stdout instead of
  `verified`. What that leaves unchecked: every vector that needs the distribution (a
  changed expected value passes), the guards of its refusals, and `coverage.optional`
  (taken on trust; only a line that the other vectors run, or that is not a statement, is
  found). It is for working locally, never for the review step.

Qualified-context packets that cases use as inputs are read, by name, from
`tests/fixtures/qualified-context-packets/packets.json` through `tests/_packet_inputs.py`:
conformance documents of the validator itself, with their origin and licence in
`fixture-provenance.yml`. A case edits a copy and writes it with `packets.encode`.

Use `needs=` for a vector that calls an installed distribution whose behaviour the vector
freezes, never to make an unavailable vector pass: if the distribution is missing the vector
is not run, and nothing else answers for it.

## Values that can be recorded

Outcomes are compared as canonical JSON text, so `1`, `1.0` and `True` differ, as do
`(1,)` and `[1]`, `Decimal("1.0")` and `Decimal("1.00")`, `0.0` and `-0.0`, and dict key
order.

Recorded exactly, as arguments and as results:

- `None`, `bool`, `str` (any code point, lone surrogates included), `int` of any size,
  `float` (`nan`, `inf`, `-0.0`), `decimal.Decimal`, `bytes`, `bytearray`. A high
  surrogate directly followed by a low one stays two code points and is never read
  back as the astral character they would spell. In a cases file write such a pair as
  `"\ud83d" + "\ude00"`: the literal `"\ud83d\ude00"` is already the one character;
- `tuple`, `list`, `dict` (in insertion order), `set`, `frozenset`;
- instances of the stem's own dataclasses (every field);
- `pathlib.PurePosixPath`, `pathlib.Path` (a `PosixPath`) and `pathlib.PureWindowsPath`,
  by class and text. A path is a value: recording one reads no file system, and says
  nothing about whether the path exists;
- `datetime.date`, and `datetime.datetime` that is naive or carries a plain
  `datetime.timezone` offset;
- exception instances, with the same record as a refusal: class and MRO, arguments,
  message, attributes, notes. So a function that builds and returns an error is covered
  by a value vector. As an argument, a cases file can write an instance of a built-in
  class (`ValueError("x")`), without cause or context; there is no way yet to write an
  instance of one of the stem's own exception classes as an argument.

**Callable arguments.** A function takes a callable (`qualify_source=...`) in one of
two forms, both written out in the vector file, so the file alone says what the
callable did:

- *A reference*, `function("qualify", script="_snapshot_qualifications")`: a
  module-level function that the stem (no `script=`) or a script of the same directory
  has under the function's own name. Only that script and the name are recorded. Each
  tree the vectors run against looks the name up for itself: in the stem, or in the
  copy of the sibling the stem imported (as a module or through `from _sibling import
  name`), or, where the stem imports neither, in a copy of the sibling loaded once for
  that stem. The script is where the name is found, not where the function has to be
  written: a function of the stem that moves to a sibling, with the stem importing it
  under the same name, keeps its reference, as a class keeps `stem.X`. For the same
  reason there is one spelling: a function the stem itself has under its name is
  written without `script=`, also when a sibling defines it, and a returned function
  is recorded that way; `script=` is for a function the stem does not have by name.
  The function is real code of the scripts directory: its lines run, and the replay's
  tripwire refuses a vector in which it reads outside like any other. A lambda, a
  closure, a function defined inside another, a method, a function bound to another
  name than its own (`alias = qualify`), a built-in and a function from anywhere
  outside the scripts directory have no reference.
- *A stub*, `stub(...)`: a callable built from data. `returns(value)` hands that value
  back for any call, as a fresh copy each time; `raises("builtins.KeyError", "k")`
  raises a new instance of that class of builtins or of the stem (`"stem.X"`) with
  those arguments; `answers((call("a", strict=True), returns(1)), (call("b"),
  raises(...)))` answers the listed calls, matched on their recorded positional and
  keyword arguments, and nothing else. A call the table does not hold leaves the
  vector without an outcome: capture refuses the case, and a test run reports it as a
  difference, also where the stem would catch the exception.

A stub records the calls it receives, each with its arguments, and they are part of
the vector's outcome: after the call the stub is no longer what it was passed as, so
it shows under `args_after` or `kwargs_after` with its calls, in order. A stem that
stops calling the callable, calls it twice or passes it something else therefore turns
the vector red even when its result is unchanged. `stub(..., calls=False)` records
none; use it where the calls are beside the point or an argument the stem passes has
no encoding (with recording on, such a call leaves the vector without an outcome).

A stub among the arguments a method vector's receiver is made from (`receiver=new(stub(...))`)
records from before the receiver exists: what making the receiver did to its
arguments -- a call to the stub from `__post_init__`, an item appended to a list --
shows under `receiver_args_after` or `receiver_kwargs_after`, read once the receiver is
made and before the method is called. What the method call then changes shows in the
receiver's fields, under `receiver_changes`, as before.

As results only: a class, by its class reference (`decimal.InvalidOperation` carries
a list of signal classes in its arguments), and a class the stem provides by that
reference followed by those of its bases, since `stem.X` is whatever the stem has as
`X` -- its own class or `decimal.X` imported -- and only the bases tell which;
`re.Pattern`; `ast.AST`; typing aliases such as `Literal["a", "b"]`,
`dict[str, int]` or `int | None`, recorded by what they are built from and of what (so
a public constant that is one is covered with `CASES.constant`); and from PyYAML the
`Mark` objects it puts into its errors and the nodes `yaml.compose` returns.

A mark is recorded as name, index, line and column; the copy of the parsed text a
mark of the pure-Python parser points into is left out, since the input already holds
it. The mark LibYAML's parser makes (`CSafeLoader`) is another class, keeps no such
copy, and counts lines and columns in its own way; it is recorded as what it is and
never equals a mark of the Python parser, also at the same position.

A node (`ScalarNode`, `SequenceNode`, `MappingNode`) is recorded with its tag, its
value (text for a scalar, the nodes below for a sequence, pairs of key node and value
node for a mapping), its start and end marks, and its style: `style` for a scalar,
`flow_style` for a collection. A node that contains itself -- an alias inside the node
its anchor names, `&x [*x]` -- has no finite record and is refused. A node reached
twice without a cycle (`a: &x [1]` and `b: *x`) is written out at both places: that
the two are one object is not recorded.

**A vector captured with LibYAML on a build without it.** The marks, the wording of
errors and the plain scalar style (`""` from LibYAML, `None` from the Python parser)
are those of the parser that ran, and `capture.dependencies` records which build that
was (`{"with_libyaml": true}`). On a build without LibYAML a stem that asks for
`CSafeLoader` fails, and one that falls back on the Python parser gives other marks,
so such vectors differ there. That shows as the one failure of
`test_vector_file_is_well_formed`, which names the build difference and the first
differing vector (see *What a test run checks*); it is not a change in the stem. Run
the tests with the build the capture names.

Exact types only: a subclass (an `IntEnum`, a named tuple) has no encoding. Nor have
`datetime.time`, `timedelta`, a datetime with a named or `zoneinfo` zone or with
`fold=1` (their ISO text does not keep those), `os.stat_result`, modules, `complex`,
`range`, generators, context managers and functions. Capture names the case and the
value's type.

**Depth.** A recorded value nests at most 200 containers deep: a list in a dict in a
tuple is three, and so is an exception in a list in a set. This holds for arguments,
receivers and results alike, and it is this number, not what the interpreter's stack
happens to allow. A deeper input or result is refused under the case id. Deep *text*
(`"[" * 100_000` handed to a parser) is a string and has no such limit.

Every vector runs under the same interpreter settings, whatever the process was
started with: a fully spelled-out default decimal context, an integer-to-text limit of
4,300 digits (so `PYTHONINTMAXSTRDIGITS` decides nothing) and a recursion limit of
1,000. The file records the two limits as `capture.pinned`. The warnings filters are
those of an interpreter started without `-W` and `PYTHONWARNINGS`, so a warning the
stem gives is never turned into an exception by how the process was started, and a
stem that records warnings sees the same ones everywhere.

**Time zones come from `tzdata` alone.** For every vector the search path of `zoneinfo`
is empty and its cache of zones is emptied, before and after, so `zoneinfo.ZoneInfo(name)`
reads the installed `tzdata` distribution each time: never the zone database of the
machine, whatever `PYTHONTZPATH` says, and never a zone some earlier lookup in the
process made. Capture, the replay and guard-removal processes and the tests all do the
same, and afterwards the process has its own search path back. A name that is no zone
(`No/Such_Zone`, a directory such as `Europe`, `../x`, `/etc/localtime`) keeps the
`ZoneInfoNotFoundError` or `ValueError` it gets by nature. Where `tzdata` is not
installed, a vector that looks up a zone is refused, in capture and in the tests,
with a message that says so; it is not given the system's database instead.

Each vector also runs on a thread of its own, started for it: the stem is called with exactly three harness frames below
it, an empty `contextvars` context and a C stack of 16 MiB, whether pytest, the capture
tool or a bare interpreter runs it. So where a recursion limit is met depends on the
stem and its input, and not on who calls.

**Running out of stack or memory is not a behaviour to freeze.** How deep the stem
gets before a `RecursionError` depends on its own call depth, which a refactoring may
change by a frame, and for recursion in C code on the build of the interpreter (the
same 100,000 brackets overflow one CPython 3.14 build's JSON parser and not
another's). Capture therefore refuses a vector whose refusal is a `RecursionError` or
a `MemoryError`, and one whose outcome quotes the interpreter's `Stack overflow (used
N kB)`. A stem that catches the error and refuses or returns in its own words is
recorded like any other, cause included; choose inputs far beyond the limit, never
near it.

A missing encoding is fixed in the harness, never worked around in a cases file (no
converting the value to text, no wrapper): see *Harness internals*. Until then exclude
the name as `unencodable: ...`.

## What a test run checks

| Test | Fails when |
| --- | --- |
| `test_this_module_owns_vector_files` | no vector file belongs to the family module |
| `test_vector_file_is_well_formed` | the file is not exactly what the capture tool writes; the Python major.minor differs from the capture, or a distribution it names is not installed; or a distribution's version or recorded build differs (PyYAML with or without its C parser) **and** some vector's outcome differs under it. In that last case this one test runs every vector of the file and names the difference and the first vector; the file's `test_vectors` cases are skipped, so a different build shows as one failure and not as one for each function |
| `test_vector_file_matches_its_cases` | ids, order, inputs, guards, setup lines, surface, unreached lines or ledger differ from the cases file, or a stored outcome contradicts the declared kind, class or message |
| `test_vectors_on_the_default_branch_are_unchanged` | a vector line at the tip of `origin/main` changed or vanished here without a ledger entry that names it. Skipped, with the reason, when git or `origin/main` is not available. |
| `test_function_list_matches_stem` | see the function-list rules |
| `test_guards_and_executed_lines_match_the_basis` | while a target's stem is byte-for-byte the basis: a guard does not name one whole expression or statement, or the vectors do not execute the lines the header says. Skipped once the stem differs from the basis. |
| `test_vectors` (needs) | the same, for the vectors of one function that declare `needs`: skipped, with the reason, where the distribution is not installed |
| `test_vectors` | one test for each tree, stem and function (`test_vectors[workspace-template/_computation_expression/decimal_text]`). It runs every vector the file has for that function, each exactly as it would run alone, and does not stop at the first that fails: the message names every vector whose observed outcome differs, can no longer be recorded or could not be run, as `tree/stem/vector id`, with the differing paths |

**Running one function or one vector.** Select a function's test with `-k`, and narrow
it to one vector by its id with `CONFORMANCE_VECTOR`:

    .venv/bin/python -m pytest tests/test_core_conformance_computation.py -k "workspace-template and decimal_text"
    CONFORMANCE_VECTOR=decimal_text:negative-zero .venv/bin/python -m pytest tests/test_core_conformance_computation.py -k decimal_text

With `CONFORMANCE_VECTOR` set no `test_vectors` case passes: the one that holds the
vector fails if the vector does and is otherwise skipped, saying how many vectors it
left out, and every other is skipped. A run with the variable set is for looking at one
vector, never evidence that the vectors hold.

`tests/test_conformance_harness.py` also fails when this branch deleted a vector file
that is on `origin/main`, when a cases file has no vector file, and when a family module
owns none.

**A branch behind `origin/main`.** When `origin/main` has commits your branch lacks, a
vector your branch left exactly as it was when the branch was cut is read as
`origin/main` has it now. Vectors or stems that landed there in the meantime therefore
never fail these tests; they are skipped with a message that names them and says to
merge `origin/main`. What your branch itself changed in a frozen vector still fails.

### What the test runs do not protect

The history test needs `origin/main`. The hosted test shards check out a single commit:
on a pull request `origin/main` is absent and the test is skipped; on a push to `main`
it is the checked-out commit itself, so the comparison is with the same file. The local
pre-PR gate tests a copy without history. So in every test run:

- a refusal's class and message are still held, by the cases cross-check;
- what the stem does today is still held, by `test_vectors`;
- **nothing holds a value expectation** against a change made consistently to the stem
  in both trees and to the vector file. Such a change is green.

The verify command closes that gap: it compares every stored vector with what the
recorded basis commit does. Hosted CI runs it with full history on each pull request into
`main` that is not a draft (the `frozen-reference` job, outside `Required CI`), with the
dependency versions the vector files record. That job's result is part of reviewing any
pull request that touches this directory or a stem that has vectors; a local run is the
same step. The job runs the branch's own harness (`tests/_conformance*.py`) against the
vector files frozen on `main`, and on a pull request the job definition itself comes from
the merge commit: a change to the harness or to `.github/workflows/ci.yml` is not judged
by a copy on `main`, so its reviewer reads it. Only the job's core import guard step runs
`main`'s copy. A failing guard step prints each failure on its own line; an expected
failure for a change to the guard's own code does not make the other lines expected.
Re-running the job after `main` has moved compares the merge commit made when the pull
request event fired with the newer `main` (verify then says to merge); push again, or
merge `main`, for a fresh comparison. The step is complete only in an environment with every
optional distribution of the vector files installed: otherwise the command fails, and the
opt-out (`--allow-missing-optional`) leaves the vectors that need them unverified (see
*Verifying*).

## Vectors already on the default branch

A vector line that is on `origin/main` is frozen. When a vector goes red after a change
to a stem, the change altered behaviour; fix the stem.

Two things do legitimately replace a frozen line, and each needs a ledger entry in the
cases file, kept there for good:

- `CASES.restate(id, reason)` -- the vector stays under its id and its line is captured
  again: a format version change, a capture under a new Python minor version, an input
  that was wrong from the start.
- `CASES.retire(id, reason)` -- the case is deleted; the id can never be used again.

Capture writes the entry into the vector file with the sha256 of the line it replaces,
and refuses an entry for a vector that is not on the default branch, a restate whose
line did not change and a retire whose case still exists. The history test accepts a
changed line only with an entry that carries that sha256. That is a consistency check,
not a lock: an entry written by hand with the right sha256 passes it, and only the
verify command, which recomputes the vector from the basis, shows that the new line is
not what the basis does. Every ledger addition is a visible line in the diff of both
files; a reviewer reads the reason.

## Verifying

```
.venv/bin/python -m tests._conformance_capture --all --verify-against origin/main
```

Writes nothing, needs no network (only `origin/main` and the basis commits in the local
repository) and exits 0 or 1. For every stem with a cases file or a vector file here,
and every vector file at the tip of `origin/main`, it checks: the history and ledger
against that tip; that the recorded basis is an ancestor of `origin/main`; that
`capture.tree`, `capture.source_sha256`, the Python version line and the dependency
versions and builds are those of the basis and this environment (a file captured
before builds were recorded is told to capture again, which changes its capture line
and no vector); that every stored vector is what
the basis does; and every capture check again (cases, function list, executed lines,
guards, hash seeds). On a branch behind `origin/main` it exits 1 and says to merge.

Running it is complete only in an environment where every optional distribution of the
vector files is installed (`llm-wiki-engine` today): in any other the command exits 1
for each file with vectors that need one. The review step above is satisfied only by a run
without `--allow-missing-optional`, or by a run that names the opt-out and what it left
unchecked (see *Vectors that need a distribution*). The hosted job installs the project
with every distribution in `capture.dependencies` and `capture.optional` constrained to
the version the vector files record, not the newest one. It fails before installing when
two files record different versions of one distribution (names compared after PEP 503
normalisation), and before verifying when a recorded distribution is not installed at the
recorded version. A build fact such as PyYAML's C parser cannot be constrained that way;
the command itself refuses a build that differs.

It checks vector files, not the stems in the working tree: the tests do that, so a gate
runs both. It trusts the local `origin/main` and needs that branch's history back to
each basis commit, so a gate fetches the ref itself and not as a shallow copy.

## Known blind spots

A vector observes one call's return value or exception, the receiver's dataclass fields
and the arguments, all by value. It does not see:

- whether a result aliases an argument or shared state, or whether a dataclass is frozen
  (hashability is seen only by a vector that puts an instance into a set or a dict key);
- behaviour across a sequence of calls on one object, and changes to module globals;
- flags a call leaves on the ambient decimal context (each vector runs in a fresh one);
- subclass inputs (they have no encoding);
- that two places in a composed YAML node graph hold the same node object;
- the calls of a stub the call under test does not hold as an argument afterwards: one
  handed to a receiver's constructor and not kept in a dataclass field, or one placed
  inside an object without an encoding. Nor when a stub was called relative to other
  effects, or what the stem did with what it returned beyond the recorded outcome;
- for a referenced function of a sibling that the stem does not import itself: that
  sibling is loaded on its own, with its own copies of the scripts it imports, so an
  exception class it takes from a third script is not the class object the stem
  holds, and an `except` in the stem that names that class does not catch it;
- the receiver's non-field attributes (such as `Evaluator.context`), and any state of a
  receiver that is no dataclass (`UNRECORDED_RECEIVERS`);
- the exception a refusal was raised from or replaced: `cause` and `context` are
  recorded by class only, so its message, arguments and attributes, and anything
  further down the chain, can change unseen;
- which spelling a typing alias was written in, where two spellings give the same
  origin and arguments: `typing.List[int]` and `list[int]` are recorded identically, as
  are `typing.Dict[str, int]` and `dict[str, int]`, `typing.Optional[int]` and
  `int | None`, and other such pairs;
- class-level attributes, of exception classes and others, and attributes a built-in
  exception keeps outside `vars()` and `__slots__` (`AttributeError.name`);
- output to files, logs or the environment;
- anything that depends on the locale, the local time zone of the machine, the clock
  or random numbers. These are not pinned and nothing detects a vector that reads them;
- a zone object the stem made while it was loaded (`UTC = ZoneInfo("UTC")` at module
  level): it was read under the search path of the process, and it is not the object
  a lookup of the same key gives inside a vector, although in a running program the
  two are one;
- reads of the file system, the working directory and the environment are caught only
  by the replay's tripwire, and only so far as it sees: audited events (`open`,
  `os.listdir`, `os.scandir`, `os.mkdir`, `os.remove`, `subprocess.Popen`,
  `socket.connect` and their kin) and calls of `os.stat`, `os.lstat`, `os.access`,
  `os.readlink`, `os.statvfs`, `os.getcwd` and `os.getcwdb`, and lookups in and
  iteration over `os.environ`, when code of the scripts directory is on the stack and
  no module is being imported or executed. Only that counts as an import: a loader
  asked for a file's bytes (`pkgutil.get_data`, a loader's `get_data`) is seen like
  any other read. It lets every path inside the scripts directory through for reading (a write, removal or rename there is refused like any outside effect), and a
  `stat` of the directories above it (a loader resolving the directory's own path),
  and every path inside the installed `tzdata` package, for reading only (a read of the system's zone
  directories, or of a zone file anywhere else, is refused like any outside read),
  and, for a vector that declares `needs`, a read of any file of that distribution (never a write,
  removal or rename) and every look at or listing of a `sys.path` directory (so a vector with
  `needs` can list a directory that is not its distribution's, but cannot read a file in it),
  and it does not see what an extension module does without an audit event, `stat`
  results taken from a directory entry, `len(os.environ)`, the top-level code of a
  module or sibling that the call imports or loads, or reads through a file object
  handed in as an argument. It runs at capture and verify, not in the tests.

- **Executed, but not frozen, in a vector that needs a distribution.** Each such vector runs
  with the distribution's modules freshly imported, so what only shows across calls or
  across imports is run by the vectors and seen by none of them. In `_packet_engine`:
  the `setattr` that binds the verified files to the engine package on its first import,
  the `_check_loaded` and `_check_bound` calls after the import, and the comparison of each
  file's RECORD digest and size (a vector sees the same result whether the comparison is
  there or not, because the installation is intact). They count as executed lines
  (`coverage.optional`), but breaking them turns no vector red; `tests/test_packet_engine_identity.py`
  covers them with a damaged copy of the installation. The same holds for every line a vector
  runs only to reach its result: the executed-lines check says a line ran, never that the
  outcome depends on it.
- **The two `needs` vectors of `_snapshot_verifier`** run the real snapshot qualifier on a run
  that holds a packet and freeze one thing: that the qualifier's result is not the manifest's
  recorded (empty) qualification, so the snapshot is refused as
  `snapshot_packet_qualifications_mismatch`. No value derived by the engine is frozen there,
  and a different qualification would give the same refusal. What the engine derives from a
  packet is frozen where a vector returns it, in `_execution_evidence`.

Mutants that differ only there are equivalent for these vectors. The mechanical checks
have limits of their own: executed lines are counted per line, so a one-line
`if x: return y`, a conditional expression or a short-circuit counts once its line runs,
and two lambdas on one line count as called when either is; an `effectful:` label, on
an exclusion, an unreached line or `beyond=`, is the author's word, and nothing
verifies that the code it names reads or changes anything outside its arguments; a
result that depends on
hash order is caught only when one of the eight seeds orders it differently (a
two-member set escapes about one capture in 250); and messages worded by CPython or by
a dependency can change with a patch release.

## Harness internals

For whoever changes the harness; an author of cases does not need this section.

`tests/_conformance.py` holds the codec, the file format, history, the function list,
the runner and the tests; `_conformance_cases.py` the cases API; `_conformance_basis.py`
what needs the basis source (guards, executed lines, imports); `_conformance_capture.py`
git, capture and verify. `tests/test_conformance_harness.py` drives all of it with the
sample stem under `tests/fixtures/conformance-harness/`.

**Needs.** `conformance.vector_needs`, `installed`, `missing_needs` and `runnable` say
whether a vector can run here; `fresh_distributions` is the context manager each vector
with `needs` runs under (`IMPORTED_BY_NEEDS` tells the replay what it imported, since its
modules are taken out again); `VectorGroup` carries `needs`, and `Suite.vector_checks`
groups by function and needs. `basis.coverage_record(..., runnable, optional)` is the one
place the optional lines are worked out and checked. `capture.replay_modules` returns the
modules of the vectors without `needs` and of all of them; `capture.Tripwire` lets a vector
with `needs` read the files of that distribution and look at, and list, the directories of
`sys.path`. The self-tests are the `needs` section at the end of
`tests/test_conformance_harness.py`.

**Targets.** `TARGETS` in `tests/_conformance.py` lists what the vectors run against;
adding a script tree is one `ScriptTree(name, dir)` line. A tree's stem is loaded
once per process for all its vectors, and for them alone: never the module object that
other test modules share for the same script. Another kind of target (a
library facade, an installed package) is an object with `name`, `load(stem)` and
`fresh(stem)` (the stem loaded again from scratch, with empty caches) and `source(stem)`
(which may return `None`) added to the same tuple.

**File format (version 6).** One JSON object, printable ASCII plus LF only, in exactly
the layout `render_file` writes: header keys one per line, the ledger one entry per
line, one vector per line. `parse_document` refuses any other byte, duplicate keys, JSON
floats, unknown or missing fields, unknown tags and any other layout; it never repairs.
It counts the JSON brackets open at once from the bytes and refuses a file with more
than 1,600 (`MAX_JSON_NESTING`, eight for each of the 200 containers a value may nest)
before parsing it: how deep a document the JSON parser reads before it gives up differs
from one interpreter build to the next, and what a file is refused for does not.
`.gitattributes` (`* text=auto eol=lf`) keeps the bytes through a CRLF checkout. The
header has `format`, `format_version`, `stem`, `module`, `capture` (`commit`, `tree`,
`python`, `implementation`, `pinned`, `dependencies` (`[distribution, version]`, or
`[distribution, version, {fact: value}]` for a distribution in `BUILD_FACTS`), `source`,
`source_sha256`, and `optional` when some vector declares `needs`: the same list shape,
for the distributions only those vectors import), `coverage`
(`statements`, `executed`, `unreached`, and `optional`: the sorted statement lines only the
vectors with `needs` execute), `surface`, `ledger` and `vectors`. A vector has
`id`, `kind` (`call`, `method`, `constant`), `target`, `receiver`, `args`, `kwargs`
(`[[name, value], ...]` in call order), `guards` and `backstops` (`[[fragment,
occurrence], ...]`), `beyond` (`null` or `"effectful: ..."`), `setup` (`[[fragment,
occurrence, reason], ...]`) and `expect`: `{"value": ...}` or `{"refusal": ...}`, plus `receiver_changes`,
`args_after` and `kwargs_after` only when the call changed them, and `receiver_args_after`
and `receiver_kwargs_after` only when making the receiver changed its arguments. `needs` (the sorted names of
the distributions the vector cannot run without) is there only on a vector that declares
it, and every name in it is in `capture.optional`. A refusal has `class`,
`mro`, `args`, `message`, `attributes`, `notes`, `cause`, `context` and
`suppress_context`. A class reference is `builtins.X`, `stem.X` (exposed by the stem
under its own name), `stem-private.<qualname>` or `<module>.<qualname>`, with module
names passed through `MODULE_ALIASES` so a behaviour-preserving move keeps the reference.
A ledger entry is `{"action", "id", "reason", "previous_sha256"}`.

**Encodings.** `VALUE_TAGS` and `OUTPUT_ONLY_TAGS`: `{"$str": [piece, piece, ...]}` for a
string that holds a high surrogate directly before a low one, cut between the two (any
other string is plain JSON; a refusal's `message` and a path's text use the same form),
`{"$int": hex}` beyond 4,096 bits,
`{"$float": repr}`, `{"$decimal": str}`, `{"$bytes": hex}`, `{"$bytearray": hex}`,
`{"$tuple": [...]}`, `{"$dict": [[key, value], ...]}`, `{"$set": [...]}` and
`{"$frozenset": [...]}` (sorted by canonical text), `{"$object": ["Class", [[field,
value], ...]]}`, `{"$path": [class, text]}`, `{"$date": iso}`, `{"$datetime": iso}`,
`{"$exception": {refusal record}}`, `{"$function": [script, name]}` (the stem itself
as the script for every function it has under that name), `{"$stub":
[behaviour, calls]}` with behaviour `["returns", value]`, `["raises", class reference,
[argument, ...]]` or `["answers", [[args, kwargs, returns-or-raises], ...]]` and calls
`null` (not recorded) or `[[args, kwargs], ...]` (empty in an argument, filled where
the outcome repeats the argument), and for results `{"$pattern": [pattern, flags]}`,
`{"$ast": ast.dump(node, include_attributes=True)}`, `{"$typing": [origin, [argument,
...]]}` with an origin that is a class of the stem as its class reference, `{"$type":
class reference}` for a class, among those arguments or anywhere else, and `{"$type":
[class reference, base, ...]}` (its bases in method resolution order, without `object`)
where that reference is `stem.X` or `stem-private.X`, `{"$mark":
[name, index, line, column]}` for a mark of PyYAML's own parser and `{"$mark": [name,
index, line, column, "yaml._yaml.Mark"]}` for one of LibYAML's, and `{"$node": [kind,
tag, value, start mark, end mark, style]}` with kind `scalar`, `sequence` or `mapping`,
value a text, a list of nodes or a list of `[key node, value node]`, and a mark or a
style that is not set as `null`. To add a type: one tag in `encode`,
`check_value` and `_decode`, a round-trip and a refusal case in
`tests/test_conformance_harness.py`, a mention under *Values that can be recorded*, and
a new `FORMAT_VERSION` if existing files change. A container type also counts its
depth (`_deeper` in `encode`, `_inside` in `check_value`) and costs at most two call
frames per level there, three for an exception value, which is what lets `MAX_DEPTH`
be a fixed number.

**Running a vector.** `run_vector` hands the call to `on_fresh_stack`, which starts a
thread through `_thread` (no `threading.Thread` frames below the stem) with
`STACK_BYTES` of C stack and waits for it. The replay and guard-removal processes
hand their results to the capture tool through a file and a pipe of their own, never
through standard output. Executed lines are recorded through
`sys.monitoring` on a free tool id, for all threads, and each line once; a trace
function would be per thread and is switched off for good by the first
`RecursionError` raised while the interpreter calls it. Guard probes are ordinary calls
compiled into the instrumented copy and cannot be switched off. `BUILD_FACTS` maps a
distribution to a function that reads what else about its build decides outcomes.

**Size.** Hosted CI collects the whole of `tests/` within 180 seconds before it runs
anything, runs a module in its own process group with 1,800 seconds and never splits
one. What a vector file costs at collection is being read once, by its own family
module, and one test for each tree and function; the number of vectors adds no tests.
`_computation_expression` has 305 vectors for 24 functions: 48 `test_vectors` cases
over two trees plus 8 others, under a second; capture and verify take about a second
each.

**Why values are written out in full.** The format has no shorthand for a repeated
character or for content two vectors share, although long inputs at a bound are most
of the bytes. The files are almost all repetition, so Git stores them at about a
twentieth of their size (roughly 40 MB of vectors in about 2 MB of objects), and a
source archive compresses them the same way. A shorthand would shrink the working
tree and little else. It would also make an expected value something the loader
builds, where now it is the literal text a reader and `git diff` see, and it would
mean capturing every existing file again.

**When `FORMAT_VERSION` changes.** It changes when the loader would refuse, or read
differently, a vector file that is already on the default branch. Those files are then
captured again in the same change. A change to the format that is made before any file
of the older shape has reached the default branch needs no new version, because no
reader has ever had to tell the two apart.
